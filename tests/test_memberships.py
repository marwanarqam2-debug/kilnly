import os
import tempfile
import unittest

from helpers import ACTOR, make_store, seed_member

from kilnly import billing, bookings, cli, memberships
from kilnly.errors import TransitionError, ValidationError


class MembershipTests(unittest.TestCase):
    def setUp(self):
        self.store = make_store()
        seed_member(self.store)
        seed_member(self.store, code="M2", name="Omar Clay")
        memberships.add_plan(
            self.store,
            ACTOR,
            code="STUDIO",
            name="Studio member",
            monthly_cents=9000,
            included_minutes=600,
            shelf_discount=10.0,
            firing_discount=15.0,
            guest_passes=1,
        )
        memberships.add_plan(
            self.store,
            ACTOR,
            code="LIGHT",
            name="Light member",
            monthly_cents=4500,
            included_minutes=240,
        )

    def tearDown(self):
        self.store.close()

    def _enrol(self, member="M1", plan="STUDIO", on="2026-03-16"):
        return memberships.enrol(
            self.store, ACTOR, member_ref=member, plan_ref=plan, starts_on=on
        )

    def test_plan_validation_and_retire(self):
        with self.assertRaises(Exception) as ctx:
            memberships.add_plan(
                self.store, ACTOR, code="STUDIO", name="dup", monthly_cents=100
            )
        self.assertEqual(ctx.exception.exit_code, 1)
        with self.assertRaises(ValidationError):
            memberships.add_plan(
                self.store, ACTOR, code="X", name="x", monthly_cents=-1
            )
        with self.assertRaises(ValidationError):
            memberships.add_plan(
                self.store,
                ACTOR,
                code="X",
                name="x",
                monthly_cents=100,
                shelf_discount=95.0,
            )
        retired = memberships.retire_plan(self.store, ACTOR, "LIGHT")
        self.assertEqual(retired["status"], "retired")
        with self.assertRaises(TransitionError):
            memberships.retire_plan(self.store, ACTOR, "LIGHT")
        with self.assertRaises(TransitionError):
            self._enrol(plan="LIGHT")
        self.assertEqual(len(memberships.list_plans(self.store, status="active")), 1)

    def test_enrol_one_live_membership(self):
        membership = self._enrol()
        self.assertEqual(membership["status"], "active")
        self.assertEqual(membership["plan_code"], "STUDIO")
        with self.assertRaises(TransitionError):
            self._enrol(plan="LIGHT")
        live = memberships.live_membership(self.store, "M1")
        self.assertEqual(live["id"], membership["id"])
        self.assertIsNone(memberships.live_membership(self.store, "M2"))
        plan = memberships.get_plan(self.store, "STUDIO")
        self.assertEqual(plan["live_memberships"], 1)

    def test_prorated_charge_and_once_only(self):
        membership = self._enrol()  # starts 2026-03-16
        charge = memberships.generate_charge(
            self.store, ACTOR, membership["id"], period="2026-03"
        )
        self.assertEqual(charge["active_days"], 16)
        self.assertEqual(charge["days_in_month"], 31)
        self.assertEqual(charge["amount_cents"], 4645)
        self.assertEqual(charge["status"], "due")
        with self.assertRaises(Exception) as ctx:
            memberships.generate_charge(
                self.store, ACTOR, membership["id"], period="2026-03"
            )
        self.assertEqual(ctx.exception.exit_code, 1)
        with self.assertRaises(TransitionError):
            memberships.generate_charge(
                self.store, ACTOR, membership["id"], period="2026-02"
            )
        with self.assertRaises(ValidationError):
            memberships.generate_charge(
                self.store, ACTOR, membership["id"], period="2026-13"
            )
        invoiced = memberships.invoice_charge(self.store, ACTOR, charge["id"])
        self.assertEqual(invoiced["status"], "invoiced")
        invoice = billing.get_invoice(self.store, invoiced["invoice_id"])
        self.assertEqual(invoice["total_cents"], 4645)
        self.assertEqual(invoice["lines"][0]["source_type"], "membership_charge")
        with self.assertRaises(TransitionError):
            memberships.invoice_charge(self.store, ACTOR, charge["id"])
        with self.assertRaises(TransitionError):
            memberships.waive_charge(self.store, ACTOR, charge["id"], note="no")

    def test_freeze_prorates_and_fully_frozen_month_waives(self):
        membership = self._enrol(on="2026-03-01")
        with self.assertRaises(ValidationError):
            memberships.freeze_membership(
                self.store,
                ACTOR,
                membership["id"],
                from_on="2026-04-01",
                until_on="2026-08-01",
            )
        memberships.freeze_membership(
            self.store,
            ACTOR,
            membership["id"],
            from_on="2026-04-01",
            until_on="2026-04-16",
            reason="travel",
        )
        frozen = memberships.get_membership(self.store, membership["id"])
        self.assertEqual(frozen["status"], "frozen")
        with self.assertRaises(TransitionError):
            memberships.freeze_membership(
                self.store,
                ACTOR,
                membership["id"],
                from_on="2026-04-20",
                until_on="2026-04-27",
            )
        memberships.unfreeze_membership(
            self.store, ACTOR, membership["id"], on="2026-04-16"
        )
        april = memberships.generate_charge(
            self.store, ACTOR, membership["id"], period="2026-04"
        )
        # Frozen Apr 1-15 (dues resume Apr 16): 15 of 30 days.
        self.assertEqual(april["active_days"], 15)
        self.assertEqual(april["amount_cents"], 4500)
        # A whole frozen month yields a zero waived charge, on record.
        memberships.freeze_membership(
            self.store,
            ACTOR,
            membership["id"],
            from_on="2026-05-01",
            until_on="2026-06-01",
        )
        may = memberships.generate_charge(
            self.store, ACTOR, membership["id"], period="2026-05"
        )
        self.assertEqual(may["active_days"], 0)
        self.assertEqual(may["amount_cents"], 0)
        self.assertEqual(may["status"], "waived")
        # Coming back late does not extend the freeze past its plan.
        back = memberships.unfreeze_membership(
            self.store, ACTOR, membership["id"], on="2026-06-10"
        )
        self.assertEqual(back["status"], "active")
        june = memberships.generate_charge(
            self.store, ACTOR, membership["id"], period="2026-06"
        )
        self.assertEqual(june["active_days"], 30)

    def test_end_and_change_plan(self):
        membership = self._enrol(on="2026-03-01")
        memberships.generate_charge(
            self.store, ACTOR, membership["id"], period="2026-03"
        )
        # A due charge drops so dues regenerate at the new rate.
        changed = memberships.change_plan(
            self.store,
            ACTOR,
            membership["id"],
            plan_ref="LIGHT",
            on="2026-03-10",
        )
        self.assertEqual(changed["plan_code"], "LIGHT")
        regenerated = memberships.generate_charge(
            self.store, ACTOR, membership["id"], period="2026-03"
        )
        self.assertEqual(regenerated["amount_cents"], 4500)
        # Once invoiced, the plan cannot change inside that period.
        memberships.invoice_charge(self.store, ACTOR, regenerated["id"])
        with self.assertRaises(TransitionError):
            memberships.change_plan(
                self.store,
                ACTOR,
                membership["id"],
                plan_ref="STUDIO",
                on="2026-03-20",
            )
        ended = memberships.end_membership(
            self.store, ACTOR, membership["id"], on="2026-04-15"
        )
        self.assertEqual(ended["status"], "ended")
        april = memberships.generate_charge(
            self.store, ACTOR, membership["id"], period="2026-04"
        )
        self.assertEqual(april["active_days"], 15)
        with self.assertRaises(TransitionError):
            memberships.generate_charge(
                self.store, ACTOR, membership["id"], period="2026-05"
            )
        with self.assertRaises(TransitionError):
            memberships.end_membership(self.store, ACTOR, membership["id"])
        # After ending, the member may enrol again.
        again = self._enrol(on="2026-05-01")
        self.assertEqual(again["status"], "active")

    def test_generate_all_waive_arrears_statement(self):
        first = self._enrol(on="2026-03-01")
        memberships.enrol(
            self.store,
            ACTOR,
            member_ref="M2",
            plan_ref="LIGHT",
            starts_on="2026-03-01",
        )
        result = memberships.generate_all_charges(self.store, ACTOR, period="2026-03")
        self.assertEqual(result["created_count"], 2)
        self.assertEqual(result["total_cents"], 13500)
        again = memberships.generate_all_charges(self.store, ACTOR, period="2026-03")
        self.assertEqual(again["created_count"], 0)
        self.assertEqual(again["skipped"], 2)
        charges = memberships.list_charges(self.store, period="2026-03")
        self.assertEqual(len(charges), 2)
        # Waiving needs a reason and clears the arrears.
        mine = [c for c in charges if c["member_code"] == "M1"][0]
        with self.assertRaises(ValidationError):
            memberships.waive_charge(self.store, ACTOR, mine["id"], note="")
        memberships.waive_charge(self.store, ACTOR, mine["id"], note="kiln room closed")
        arrears = memberships.arrears_report(self.store, on="2026-04-01")
        self.assertEqual([a["member_code"] for a in arrears], ["M2"])
        self.assertEqual(arrears[0]["owed_cents"], 4500)
        statement = memberships.member_statement(self.store, "M1")
        self.assertEqual(statement["waived_cents"], 9000)
        self.assertEqual(statement["due_cents"], 0)
        summary = memberships.membership_summary(self.store)
        self.assertEqual(summary["monthly_recurring_cents"], 13500)
        self.assertEqual(summary["members_in_arrears"], 1)
        self.assertEqual(first["member_code"], "M1")

    def test_entitlements_against_bookings(self):
        self._enrol(on="2026-03-01")
        bookings.add_resource(
            self.store, ACTOR, code="W1", name="Wheel 1", hourly_rate_cents=1200
        )
        bookings.add_booking(
            self.store,
            ACTOR,
            member_ref="M1",
            resource_ref="W1",
            on="2026-03-10",
            start="10:00",
            end="13:00",
        )
        result = memberships.entitlements(self.store, "M1", period="2026-03")
        self.assertEqual(result["booked_minutes"], 180)
        self.assertEqual(result["remaining_minutes"], 420)
        self.assertEqual(result["overage_minutes"], 0)
        self.assertEqual(result["guest_passes"], 1)
        with self.assertRaises(TransitionError):
            memberships.entitlements(self.store, "M2", period="2026-03")

    def test_cli_plan_and_membership(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = os.path.join(tmp, "studio.db")
            base = ["--db", db, "--actor", "desk"]
            self.assertEqual(cli.main(base + ["init"]), 0)
            self.assertEqual(
                cli.main(
                    base
                    + [
                        "member",
                        "add",
                        "M1",
                        "--name",
                        "Maya Potter",
                        "--joined",
                        "2026-01-05",
                    ]
                ),
                0,
            )
            self.assertEqual(
                cli.main(
                    base
                    + [
                        "plan",
                        "add",
                        "STUDIO",
                        "--name",
                        "Studio",
                        "--monthly",
                        "90.00",
                        "--included-minutes",
                        "600",
                    ]
                ),
                0,
            )
            self.assertEqual(cli.main(base + ["plan", "list"]), 0)
            self.assertEqual(
                cli.main(
                    base
                    + [
                        "membership",
                        "enrol",
                        "--member",
                        "M1",
                        "--plan",
                        "STUDIO",
                        "--on",
                        "2026-03-01",
                    ]
                ),
                0,
            )
            self.assertEqual(
                cli.main(base + ["membership", "generate", "--period", "2026-03"]),
                0,
            )
            self.assertEqual(cli.main(base + ["membership", "charges"]), 0)
            self.assertEqual(
                cli.main(base + ["membership", "statement", "--member", "M1"]),
                0,
            )
            self.assertEqual(cli.main(base + ["--json", "membership", "summary"]), 0)
            self.assertEqual(cli.main(base + ["membership", "arrears"]), 0)


class MembershipCliCoverageTests(unittest.TestCase):
    """Exercise the remaining membership CLI paths end to end."""

    def test_full_cli_lifecycle(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = os.path.join(tmp, "studio.db")
            base = ["--db", db, "--actor", "desk"]
            self.assertEqual(cli.main(base + ["init"]), 0)
            self.assertEqual(
                cli.main(
                    base
                    + [
                        "member",
                        "add",
                        "M1",
                        "--name",
                        "Maya",
                        "--joined",
                        "2026-01-05",
                    ]
                ),
                0,
            )
            for code, monthly in (("STUDIO", "90.00"), ("LIGHT", "45.00")):
                self.assertEqual(
                    cli.main(
                        base
                        + ["plan", "add", code, "--name", code, "--monthly", monthly]
                    ),
                    0,
                )
            self.assertEqual(cli.main(base + ["plan", "show", "STUDIO"]), 0)
            self.assertEqual(
                cli.main(
                    base
                    + [
                        "membership",
                        "enrol",
                        "--member",
                        "M1",
                        "--plan",
                        "STUDIO",
                        "--on",
                        "2026-03-01",
                    ]
                ),
                0,
            )
            self.assertEqual(cli.main(base + ["membership", "list"]), 0)
            self.assertEqual(cli.main(base + ["membership", "show", "1"]), 0)
            self.assertEqual(
                cli.main(base + ["membership", "show", "--member", "M1"]),
                0,
            )
            self.assertEqual(
                cli.main(base + ["membership", "charge", "1", "--period", "2026-03"]),
                0,
            )
            self.assertEqual(cli.main(base + ["membership", "invoice-charge", "1"]), 0)
            self.assertEqual(
                cli.main(base + ["membership", "charge", "1", "--period", "2026-04"]),
                0,
            )
            self.assertEqual(
                cli.main(
                    base + ["membership", "waive-charge", "2", "--note", "goodwill"]
                ),
                0,
            )
            self.assertEqual(
                cli.main(
                    base
                    + [
                        "membership",
                        "freeze",
                        "1",
                        "--on",
                        "2026-05-01",
                        "--until",
                        "2026-05-20",
                        "--reason",
                        "travel",
                    ]
                ),
                0,
            )
            self.assertEqual(
                cli.main(base + ["membership", "unfreeze", "1", "--on", "2026-05-20"]),
                0,
            )
            self.assertEqual(
                cli.main(
                    base
                    + [
                        "membership",
                        "change-plan",
                        "1",
                        "--plan",
                        "LIGHT",
                        "--on",
                        "2026-06-01",
                    ]
                ),
                0,
            )
            self.assertEqual(
                cli.main(
                    base
                    + [
                        "membership",
                        "entitlements",
                        "--member",
                        "M1",
                        "--period",
                        "2026-06",
                    ]
                ),
                0,
            )
            self.assertEqual(
                cli.main(base + ["membership", "end", "1", "--on", "2026-06-30"]),
                0,
            )
            self.assertEqual(cli.main(base + ["plan", "retire", "LIGHT"]), 0)

    def test_arrears_counts_overdue_dues_invoice(self):
        store = make_store()
        try:
            seed_member(store)
            memberships.add_plan(
                store,
                ACTOR,
                code="STUDIO",
                name="Studio",
                monthly_cents=9000,
            )
            membership = memberships.enrol(
                store,
                ACTOR,
                member_ref="M1",
                plan_ref="STUDIO",
                starts_on="2026-03-01",
            )
            charge = memberships.generate_charge(
                store, ACTOR, membership["id"], period="2026-03"
            )
            invoiced = memberships.invoice_charge(store, ACTOR, charge["id"])
            billing.issue_invoice(
                store,
                ACTOR,
                invoiced["invoice_id"],
                issued_on="2026-03-01",
                terms_days=14,
            )
            # Not yet due: no arrears. Past due: the balance is owed.
            self.assertEqual(memberships.arrears_report(store, on="2026-03-10"), [])
            arrears = memberships.arrears_report(store, on="2026-04-01")
            self.assertEqual(arrears[0]["owed_cents"], 9000)
            self.assertEqual(arrears[0]["oldest_period"], "2026-03")
        finally:
            store.close()


if __name__ == "__main__":
    unittest.main()
