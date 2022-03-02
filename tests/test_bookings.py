import unittest

from helpers import ACTOR, make_store, seed_member

from kilnly import bookings, cli, members
from kilnly.errors import ConflictError, TransitionError, ValidationError
from kilnly.values import format_time, parse_time


class BookingTests(unittest.TestCase):
    def setUp(self):
        self.store = make_store()
        seed_member(self.store)
        seed_member(self.store, code="M2", name="Omar Clay")
        bookings.add_resource(
            self.store,
            ACTOR,
            code="W1",
            name="Wheel 1",
            kind="wheel",
            hourly_rate_cents=800,
        )
        bookings.add_resource(
            self.store,
            ACTOR,
            code="W2",
            name="Wheel 2",
            kind="wheel",
            hourly_rate_cents=800,
        )
        bookings.add_resource(
            self.store, ACTOR, code="B1", name="Bench 1", kind="bench"
        )

    def tearDown(self):
        self.store.close()

    def test_time_helpers(self):
        self.assertEqual(parse_time("09:30"), 570)
        self.assertEqual(format_time(570), "09:30")
        self.assertEqual(format_time(22 * 60), "22:00")
        with self.assertRaises(ValidationError):
            parse_time("9am")
        with self.assertRaises(ValidationError):
            parse_time("24:00")

    def test_booking_fee_and_conflicts(self):
        booking = bookings.add_booking(
            self.store,
            ACTOR,
            member_ref="M1",
            resource_ref="W1",
            on="2026-03-10",
            start="09:00",
            end="10:30",
            purpose="throwing mugs",
        )
        # 90 minutes at $8/hour = $12.00.
        self.assertEqual(booking["fee_cents"], 1200)
        self.assertEqual(booking["duration_minutes"], 90)
        # Same wheel, overlapping, another member.
        with self.assertRaises(ConflictError):
            bookings.add_booking(
                self.store,
                ACTOR,
                member_ref="M2",
                resource_ref="W1",
                on="2026-03-10",
                start="10:00",
                end="11:00",
            )
        # Same member, different wheel, overlapping.
        with self.assertRaises(ConflictError):
            bookings.add_booking(
                self.store,
                ACTOR,
                member_ref="M1",
                resource_ref="W2",
                on="2026-03-10",
                start="10:00",
                end="11:00",
            )
        # Back-to-back is fine.
        bookings.add_booking(
            self.store,
            ACTOR,
            member_ref="M2",
            resource_ref="W1",
            on="2026-03-10",
            start="10:30",
            end="11:30",
        )
        report = bookings.availability(self.store, "W1", on="2026-03-10")
        self.assertEqual(report["free"][0]["start"], "07:00")
        self.assertEqual(report["free"][0]["end"], "09:00")
        self.assertEqual(len(report["bookings"]), 2)

    def test_booking_rules(self):
        with self.assertRaises(ValidationError):
            bookings.add_booking(
                self.store,
                ACTOR,
                member_ref="M1",
                resource_ref="W1",
                on="2026-03-10",
                start="06:00",
                end="07:00",
            )
        with self.assertRaises(ValidationError):
            bookings.add_booking(
                self.store,
                ACTOR,
                member_ref="M1",
                resource_ref="W1",
                on="2026-03-10",
                start="09:00",
                end="09:15",
            )
        with self.assertRaises(ValidationError):
            bookings.add_booking(
                self.store,
                ACTOR,
                member_ref="M1",
                resource_ref="W1",
                on="2026-03-10",
                start="10:00",
                end="09:00",
            )
        bookings.change_resource_status(self.store, ACTOR, "W1", "maintenance")
        with self.assertRaises(TransitionError):
            bookings.add_booking(
                self.store,
                ACTOR,
                member_ref="M1",
                resource_ref="W1",
                on="2026-03-10",
                start="09:00",
                end="10:00",
            )
        bookings.change_resource_status(self.store, ACTOR, "W1", "activate")
        members.change_status(self.store, ACTOR, "M2", "suspend")
        with self.assertRaises(TransitionError):
            bookings.add_booking(
                self.store,
                ACTOR,
                member_ref="M2",
                resource_ref="W1",
                on="2026-03-10",
                start="09:00",
                end="10:00",
            )

    def test_booking_lifecycle_and_invoice(self):
        booking = bookings.add_booking(
            self.store,
            ACTOR,
            member_ref="M1",
            resource_ref="W1",
            on="2026-03-10",
            start="09:00",
            end="10:00",
        )
        with self.assertRaises(TransitionError):
            bookings.complete_booking(self.store, ACTOR, booking["id"], on="2026-03-09")
        invoice = bookings.invoice_booking(self.store, ACTOR, booking["id"])
        self.assertEqual(invoice["total_cents"], 800)
        with self.assertRaises(ConflictError):
            bookings.invoice_booking(self.store, ACTOR, booking["id"])
        done = bookings.complete_booking(
            self.store, ACTOR, booking["id"], on="2026-03-10"
        )
        self.assertEqual(done["status"], "completed")
        with self.assertRaises(TransitionError):
            bookings.cancel_booking(self.store, ACTOR, booking["id"])

        other = bookings.add_booking(
            self.store,
            ACTOR,
            member_ref="M1",
            resource_ref="B1",
            on="2026-03-11",
            start="09:00",
            end="10:00",
        )
        self.assertEqual(other["fee_cents"], 0)
        with self.assertRaises(TransitionError):
            bookings.invoice_booking(self.store, ACTOR, other["id"])
        bookings.cancel_booking(self.store, ACTOR, other["id"])
        with self.assertRaises(TransitionError):
            bookings.invoice_booking(self.store, ACTOR, other["id"])
        # Cancelled slot can be rebooked.
        bookings.add_booking(
            self.store,
            ACTOR,
            member_ref="M1",
            resource_ref="B1",
            on="2026-03-11",
            start="09:00",
            end="10:00",
        )
        no_show = bookings.add_booking(
            self.store,
            ACTOR,
            member_ref="M1",
            resource_ref="W1",
            on="2026-03-12",
            start="09:00",
            end="10:00",
        )
        bookings.no_show_booking(self.store, ACTOR, no_show["id"], on="2026-03-12")
        invoice = bookings.invoice_booking(self.store, ACTOR, no_show["id"])
        self.assertEqual(invoice["total_cents"], 800)
        self.assertEqual(len(bookings.list_bookings(self.store, member_ref="M1")), 4)

    def test_passes(self):
        studio_pass = bookings.add_pass(
            self.store,
            ACTOR,
            code="P10",
            member_ref="M1",
            visits=2,
            expires_on="2026-04-01",
            price_cents=9000,
        )
        self.assertEqual(studio_pass["visits_remaining"], 2)
        invoice = bookings.invoice_pass(self.store, ACTOR, "P10")
        self.assertEqual(invoice["total_cents"], 9000)
        with self.assertRaises(ConflictError):
            bookings.invoice_pass(self.store, ACTOR, "P10")
        studio_pass = bookings.redeem_pass(self.store, ACTOR, "P10", on="2026-03-10")
        self.assertEqual(studio_pass["visits_remaining"], 1)
        expiring = bookings.expiring_passes(self.store, on="2026-03-10")
        self.assertEqual([p["code"] for p in expiring], ["P10"])
        studio_pass = bookings.redeem_pass(self.store, ACTOR, "P10", on="2026-03-11")
        self.assertEqual(studio_pass["status"], "exhausted")
        with self.assertRaises(TransitionError):
            bookings.redeem_pass(self.store, ACTOR, "P10", on="2026-03-12")
        bookings.add_pass(
            self.store,
            ACTOR,
            code="POLD",
            member_ref="M1",
            visits=5,
            expires_on="2026-02-01",
        )
        with self.assertRaises(TransitionError):
            bookings.redeem_pass(self.store, ACTOR, "POLD", on="2026-03-12")
        self.assertEqual(len(bookings.list_passes(self.store, member_ref="M1")), 2)

    def test_booking_cli(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            db = str(Path(tmp) / "studio.db")
            base = ["--db", db, "--actor", "desk"]
            for argv in (
                ["init"],
                ["member", "add", "M1", "--name", "Maya"],
                [
                    "resource",
                    "add",
                    "W1",
                    "--name",
                    "Wheel 1",
                    "--kind",
                    "wheel",
                    "--rate",
                    "8.00",
                ],
                [
                    "booking",
                    "add",
                    "--member",
                    "M1",
                    "--resource",
                    "W1",
                    "--on",
                    "2026-03-10",
                    "--start",
                    "09:00",
                    "--end",
                    "10:30",
                ],
                [
                    "pass",
                    "add",
                    "P10",
                    "--member",
                    "M1",
                    "--visits",
                    "10",
                    "--expires",
                    "2026-06-01",
                    "--price",
                    "90.00",
                ],
                ["pass", "redeem", "P10", "--on", "2026-03-10"],
                ["pass", "invoice", "P10"],
                ["booking", "invoice", "1"],
                ["booking", "complete", "1", "--on", "2026-03-10"],
            ):
                self.assertEqual(cli.main(base + argv), 0, argv)
            self.assertEqual(cli.main(["--db", db, "resource", "list"]), 0)
            self.assertEqual(cli.main(["--db", db, "booking", "list"]), 0)
            self.assertEqual(
                cli.main(
                    [
                        "--db",
                        db,
                        "booking",
                        "availability",
                        "--resource",
                        "W1",
                        "--on",
                        "2026-03-10",
                    ]
                ),
                0,
            )
            self.assertEqual(cli.main(["--db", db, "pass", "show", "P10"]), 0)
            self.assertEqual(
                cli.main(["--db", db, "pass", "expiring", "--on", "2026-05-15"]),
                0,
            )


if __name__ == "__main__":
    unittest.main()
