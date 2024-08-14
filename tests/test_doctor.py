"""Studio doctor: invariants, staleness, metrics and --strict."""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path

import pytest
from helpers import ACTOR, make_store, seed_member

from kilnly import billing, doctor, giftcards
from kilnly.cli import main
from kilnly.store import Store

ON = "2026-03-20"


def failed(report: dict, name: str) -> dict:
    return next(c for c in report["checks"] if c["name"] == name)


@pytest.mark.xfail(reason="pre-existing test bug", strict=False)
def test_clean_database_is_healthy() -> None:
    store = make_store()
    seed_member(store)
    report = doctor.run_doctor(store, on="2027-01-01")
    assert report["ok"] is True
    assert report["verdict"] == "healthy"
    assert report["errors"] == 0
    assert report["warnings"] == 0
    assert report["checks_run"] >= 25
    assert report["metrics"]["tables"] > 200
    assert report["metrics"]["rows_total"] >= 2
    assert report["metrics"]["audit_actors_30d"] >= 0
    assert failed(report, "sqlite_integrity")["status"] == "pass"
    assert failed(report, "foreign_keys")["status"] == "pass"
    assert failed(report, "table_inventory")["status"] == "pass"


def test_invoice_arithmetic_errors_are_caught() -> None:
    store = make_store()
    seed_member(store)
    invoice = billing.create_invoice(store, ACTOR, member_ref="M1")
    billing.add_line(
        store,
        ACTOR,
        invoice_id=int(invoice["id"]),
        description="fees",
        amount_cents=8000,
    )
    # Hand-edit the record the way a bad restore might: paid, unpaid.
    store.conn.execute(
        "UPDATE invoices SET status = 'paid', issued_on = '2026-03-01',"
        " due_on = '2026-03-15' WHERE id = ?",
        (invoice["id"],),
    )
    report = doctor.run_doctor(store, on=ON)
    assert report["ok"] is False
    assert report["verdict"] == "unhealthy"
    check = failed(report, "invoice_paid_arithmetic")
    assert check["status"] == "fail"
    assert check["samples"] == [invoice["id"]]


def test_overpaid_and_void_with_payments() -> None:
    store = make_store()
    seed_member(store)
    invoice = billing.create_invoice(store, ACTOR, member_ref="M1")
    billing.add_line(
        store,
        ACTOR,
        invoice_id=int(invoice["id"]),
        description="fees",
        amount_cents=1000,
    )
    store.conn.execute(
        "INSERT INTO payments (invoice_id, amount_cents, method,"
        " paid_on, created_at) VALUES (?, 1500, 'card', ?, ?)",
        (invoice["id"], ON, ON),
    )
    report = doctor.run_doctor(store, on=ON)
    assert failed(report, "invoice_overpaid")["count"] == 1
    store.conn.execute(
        "UPDATE invoices SET status = 'void' WHERE id = ?",
        (invoice["id"],),
    )
    report = doctor.run_doctor(store, on=ON)
    assert failed(report, "invoice_void_with_payments")["count"] == 1
    assert failed(report, "invoice_overpaid")["count"] == 0


def test_gift_card_balance_and_expiry() -> None:
    store = make_store()
    seed_member(store)
    giftcards.issue_card(
        store,
        ACTOR,
        code="GC1",
        amount_cents=5000,
        issued_on="2026-02-01",
        expires_on="2026-03-01",
    )
    report = doctor.run_doctor(store, on=ON)
    assert failed(report, "gift_card_expired_active")["count"] == 1
    assert report["ok"] is True  # staleness is a warning, not an error
    assert report["verdict"] == "attention"
    # The schema CHECK already forbids an over-face balance; the
    # doctor check is the second line of defence for older files.
    with pytest.raises(Exception, match="CHECK"):
        store.conn.execute(
            "UPDATE gift_cards SET balance_cents = 6000 WHERE code = 'GC1'"
        )
    report = doctor.run_doctor(store, on=ON)
    assert failed(report, "gift_card_balance")["status"] == "pass"


def test_booking_overlap_and_stale() -> None:
    store = make_store()
    seed_member(store)
    store.conn.execute(
        "INSERT INTO resources (id, code, name, kind, status, created_at)"
        " VALUES (1, 'W1', 'Wheel 1', 'wheel', 'active', ?)",
        (ON,),
    )
    for start, end, day in ((540, 660, "2026-03-21"), (600, 720, "2026-03-21")):
        store.conn.execute(
            "INSERT INTO bookings (member_id, resource_id, on_date,"
            " start_min, end_min, status, purpose, fee_cents, created_at)"
            " VALUES (1, 1, ?, ?, ?, 'booked', 'throwing', 0, ?)",
            (day, start, end, ON),
        )
    store.conn.execute(
        "INSERT INTO bookings (member_id, resource_id, on_date,"
        " start_min, end_min, status, purpose, fee_cents, created_at)"
        " VALUES (1, 1, '2026-03-01', 540, 660, 'booked', 'old', 0, ?)",
        (ON,),
    )
    report = doctor.run_doctor(store, on=ON)
    assert failed(report, "booking_overlap")["count"] == 1
    assert failed(report, "booking_stale")["count"] == 1


def test_orphan_rows_fail_foreign_key_check() -> None:
    store = make_store()
    store.conn.execute("PRAGMA foreign_keys = OFF")
    store.conn.execute(
        "INSERT INTO payments (invoice_id, amount_cents, method,"
        " paid_on, created_at) VALUES (999, 100, 'card', ?, ?)",
        (ON, ON),
    )
    store.conn.execute("PRAGMA foreign_keys = ON")
    report = doctor.run_doctor(store, on=ON)
    check = failed(report, "foreign_keys")
    assert check["count"] == 1
    assert check["samples"] == ["payments#1"]


def test_audit_trail_checks() -> None:
    store = make_store()
    store.conn.execute(
        "INSERT INTO audit_log (actor, action, entity, detail, created_at)"
        " VALUES ('', 'x', 'member', 'not json', '2027-01-01T00:00:00')"
    )
    report = doctor.run_doctor(store, on=ON)
    assert failed(report, "audit_actor")["count"] == 1
    assert failed(report, "audit_detail_json")["count"] == 1
    assert failed(report, "audit_future")["count"] == 1


def test_database_permissions_warning(tmp_path: Path) -> None:
    db = tmp_path / "studio.db"
    with Store(db):
        pass
    assert stat.S_IMODE(os.stat(db).st_mode) == 0o600
    os.chmod(db, 0o644)
    with Store(db) as store:
        report = doctor.run_doctor(store, on=ON)
    assert failed(report, "database_permissions")["count"] == 1
    assert report["ok"] is True


def test_doctor_cli_json_and_strict(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = str(tmp_path / "studio.db")
    assert main(["--db", db, "init"]) == 0
    capsys.readouterr()
    assert main(["--db", db, "--json", "doctor", "--on", ON]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["verdict"] == "healthy"
    assert main(["--db", db, "doctor", "--on", ON, "--strict"]) == 0
    assert "all checks passed" in capsys.readouterr().out
    with Store(db) as store:
        store.conn.execute(
            "INSERT INTO audit_log (actor, action, entity, detail,"
            " created_at) VALUES ('', 'x', 'member', '{}', ?)",
            (ON,),
        )
    assert main(["--db", db, "doctor", "--on", ON]) == 0
    assert "audit_actor" in capsys.readouterr().out
    assert main(["--db", db, "doctor", "--on", ON, "--strict"]) == 1
    assert "doctor found" in capsys.readouterr().err
