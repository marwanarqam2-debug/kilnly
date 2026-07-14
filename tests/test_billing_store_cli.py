import json
import os
import stat
import tempfile
import unittest
from pathlib import Path

from helpers import ACTOR, make_store, seed_member

from kilnly import billing
from kilnly.cli import main
from kilnly.errors import ConflictError, TransitionError, ValidationError
from kilnly.schema import SCHEMA_VERSION
from kilnly.store import Store


class BillingTests(unittest.TestCase):
    def setUp(self):
        self.store = make_store()
        seed_member(self.store)

    def tearDown(self):
        self.store.close()

    def _issued(self):
        invoice = billing.create_invoice(self.store, ACTOR, member_ref="M1")
        billing.add_line(
            self.store,
            ACTOR,
            invoice_id=invoice["id"],
            description="Shelf rental",
            amount_cents=2500,
        )
        billing.add_line(
            self.store,
            ACTOR,
            invoice_id=invoice["id"],
            description="Firing fee",
            amount_cents=1200,
            source_type="firing",
            source_id=7,
        )
        return billing.issue_invoice(
            self.store, ACTOR, invoice["id"], issued_on="2026-02-01"
        )

    def test_full_lifecycle(self):
        invoice = self._issued()
        self.assertEqual(invoice["total_cents"], 3700)
        self.assertEqual(invoice["due_on"], "2026-02-15")
        invoice = billing.record_payment(
            self.store,
            ACTOR,
            invoice["id"],
            amount_cents=1000,
            method="card",
            paid_on="2026-02-03",
        )
        self.assertEqual(invoice["status"], "part_paid")
        self.assertEqual(invoice["balance_cents"], 2700)
        balance = billing.member_balance(self.store, "M1")
        self.assertEqual(balance["balance_cents"], 2700)
        invoice = billing.record_payment(
            self.store, ACTOR, invoice["id"], amount_cents=2700
        )
        self.assertEqual(invoice["status"], "paid")
        self.assertEqual(billing.member_balance(self.store, "M1")["balance_cents"], 0)

    def test_once_only_source_lines(self):
        self._issued()
        other = billing.create_invoice(self.store, ACTOR, member_ref="M1")
        with self.assertRaises(ConflictError):
            billing.add_line(
                self.store,
                ACTOR,
                invoice_id=other["id"],
                description="Firing fee again",
                amount_cents=1200,
                source_type="firing",
                source_id=7,
            )

    def test_illegal_transitions(self):
        invoice = billing.create_invoice(self.store, ACTOR, member_ref="M1")
        with self.assertRaises(TransitionError):
            billing.issue_invoice(self.store, ACTOR, invoice["id"])
        with self.assertRaises(TransitionError):
            billing.record_payment(self.store, ACTOR, invoice["id"], amount_cents=100)
        billing.add_line(
            self.store,
            ACTOR,
            invoice_id=invoice["id"],
            description="Clay",
            amount_cents=500,
        )
        billing.issue_invoice(self.store, ACTOR, invoice["id"])
        with self.assertRaises(TransitionError):
            billing.add_line(
                self.store,
                ACTOR,
                invoice_id=invoice["id"],
                description="Late",
                amount_cents=100,
            )
        with self.assertRaises(ConflictError):
            billing.record_payment(self.store, ACTOR, invoice["id"], amount_cents=501)
        with self.assertRaises(ValidationError):
            billing.record_payment(self.store, ACTOR, invoice["id"], amount_cents=0)
        billing.record_payment(self.store, ACTOR, invoice["id"], amount_cents=500)
        with self.assertRaises(TransitionError):
            billing.void_invoice(self.store, ACTOR, invoice["id"])

    def test_void_unpaid_and_listing(self):
        invoice = self._issued()
        billing.void_invoice(self.store, ACTOR, invoice["id"])
        self.assertEqual(len(billing.list_invoices(self.store, status="void")), 1)
        self.assertEqual(len(billing.list_invoices(self.store, member_ref="M1")), 1)


class StoreTests(unittest.TestCase):
    def test_migration_audit_and_permissions(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "studio.db"
            with Store(path) as store:
                self.assertEqual(store.schema_version, SCHEMA_VERSION)
                seed_member(store)
                trail = store.audit_trail(entity="member")
                self.assertEqual(len(trail), 1)
                self.assertEqual(trail[0]["actor"], ACTOR)
                with self.assertRaises(ValidationError):
                    store.audit_trail(limit=0)
            mode = stat.S_IMODE(os.stat(path).st_mode)
            self.assertEqual(mode, 0o600)
            # Reopening migrates nothing and keeps data.
            with Store(path) as store:
                self.assertEqual(store.schema_version, SCHEMA_VERSION)

    def test_actor_required_and_rollback(self):
        store = make_store()
        with self.assertRaises(ValidationError):
            with store.write("", "x", "y"):
                pass
        with self.assertRaises(RuntimeError):
            with store.write(ACTOR, "member.add", "member"):
                seed_member(store)
                raise RuntimeError("boom")
        self.assertEqual(store.all("SELECT * FROM members"), [])
        store.close()


class CliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = str(Path(self.tmp.name) / "cli.db")

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, *argv):
        return main(["--db", self.db, "--actor", ACTOR, *argv])

    def test_end_to_end(self):
        self.assertEqual(self.run_cli("init"), 0)
        self.assertEqual(self.run_cli("member", "add", "M1", "--name", "Maya"), 0)
        self.assertEqual(
            self.run_cli(
                "clay",
                "add",
                "STONE6",
                "--name",
                "Stoneware",
                "--cone-min",
                "5",
                "--cone-max",
                "6",
                "--shrinkage",
                "12.5",
                "--absorption",
                "1.5",
            ),
            0,
        )
        self.assertEqual(self.run_cli("member", "list"), 0)
        self.assertEqual(self.run_cli("clay", "list", "--cone", "6"), 0)
        self.assertEqual(self.run_cli("invoice", "create", "M1"), 0)
        self.assertEqual(
            self.run_cli(
                "invoice",
                "add-line",
                "1",
                "--description",
                "Shelf",
                "--amount",
                "25.00",
            ),
            0,
        )
        self.assertEqual(self.run_cli("invoice", "issue", "1"), 0)
        self.assertEqual(self.run_cli("invoice", "pay", "1", "--amount", "25"), 0)
        self.assertEqual(self.run_cli("invoice", "show", "1"), 0)
        self.assertEqual(self.run_cli("invoice", "balance", "M1"), 0)
        self.assertEqual(self.run_cli("audit", "--limit", "5"), 0)

    def test_exit_codes(self):
        self.run_cli("member", "add", "M1", "--name", "Maya")
        # Duplicate code: negative answer, exit 1.
        self.assertEqual(self.run_cli("member", "add", "M1", "--name", "Again"), 1)
        # Unknown member: unusable input, exit 2.
        self.assertEqual(self.run_cli("member", "show", "GHOST"), 2)
        # Mutation without actor: exit 2.
        self.assertEqual(
            main(["--db", self.db, "member", "add", "M2", "--name", "No"]), 2
        )

    def test_json_output(self, capsys=None):
        self.run_cli("member", "add", "M1", "--name", "Maya")
        import contextlib
        import io

        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = main(["--db", self.db, "--json", "member", "show", "M1"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(buffer.getvalue())["code"], "M1")


class StoreThreadSharingTest(unittest.TestCase):
    def test_one_store_shared_between_threads(self) -> None:
        # store.py documents a Store as safe to share between threads
        # of one process; concurrent invoice creation must neither
        # raise sqlite3.ProgrammingError nor lose audit rows.
        import threading

        store = make_store()
        seed_member(store)
        errors: list[BaseException] = []

        def create() -> None:
            try:
                for _ in range(5):
                    billing.create_invoice(store, ACTOR, member_ref="M1")
            except BaseException as exc:  # noqa: BLE001 - reported below
                errors.append(exc)

        threads = [threading.Thread(target=create) for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(errors, [])
        self.assertEqual(len(billing.list_invoices(store)), 20)
        created = [
            row
            for row in store.audit_trail("invoice", limit=100)
            if row["action"] == "invoice.create"
        ]
        self.assertEqual(len(created), 20)
        store.close()


if __name__ == "__main__":
    unittest.main()
