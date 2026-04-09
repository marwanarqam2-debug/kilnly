"""Accounting periods: close snapshots, billing guards, reopen variance."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

import pytest
from helpers import (
    ACTOR,
    make_store,
    seed_clay,
    seed_glaze,
    seed_glazed_piece,
    seed_member,
)

from kilnly import billing, giftcards, periods, pieces, sales
from kilnly.cli import main
from kilnly.errors import ConflictError, NotFoundError, TransitionError, ValidationError
from kilnly.schema import MIGRATIONS, SCHEMA_VERSION
from kilnly.store import Store


def invoice(
    store: Store, amount_cents: int, issued_on: str, description: str = "fees"
) -> dict[str, Any]:
    row = billing.create_invoice(store, ACTOR, member_ref="M1")
    billing.add_line(
        store,
        ACTOR,
        invoice_id=int(row["id"]),
        description=description,
        amount_cents=amount_cents,
    )
    return billing.issue_invoice(store, ACTOR, int(row["id"]), issued_on=issued_on)


def finished(store: Store, code: str, price_cents: int = 12000) -> None:
    seed_glazed_piece(store, code=code)
    pieces.advance(store, ACTOR, code, "glaze-fire", on="2026-03-15")
    pieces.advance(
        store, ACTOR, code, "finish", on="2026-03-16", price_cents=price_cents
    )


def seeded_march() -> tuple[Store, dict[str, Any]]:
    """March 2026 with money on both sides of every boundary.

    Invoiced in March 15000, collected in March 11000 (4000 of it
    against a February invoice), retail 12000, gift-card liability
    at 31 March 6000, receivables at 31 March 11000.
    """
    store = make_store()
    seed_member(store)
    seed_clay(store)
    seed_glaze(store)
    february = invoice(store, 7000, "2026-02-10")
    billing.record_payment(
        store, ACTOR, int(february["id"]), amount_cents=7000, paid_on="2026-03-03"
    )
    march = invoice(store, 10000, "2026-03-05")
    billing.record_payment(
        store, ACTOR, int(march["id"]), amount_cents=4000, paid_on="2026-03-10"
    )
    billing.record_payment(
        store, ACTOR, int(march["id"]), amount_cents=6000, paid_on="2026-04-02"
    )
    unpaid = invoice(store, 5000, "2026-03-20")
    finished(store, "P1")
    sales.record_sale(
        store,
        ACTOR,
        piece_ref="P1",
        buyer="Walk-in",
        price_cents=12000,
        on="2026-03-18",
    )
    finished(store, "P2")
    refunded = sales.record_sale(
        store,
        ACTOR,
        piece_ref="P2",
        buyer="Walk-in",
        price_cents=8000,
        on="2026-03-19",
    )
    sales.refund_sale(
        store, ACTOR, int(refunded["id"]), note="cracked", on="2026-03-25"
    )
    giftcards.issue_card(
        store,
        ACTOR,
        code="GC1",
        amount_cents=5000,
        issued_on="2026-02-01",
        expires_on="2027-02-01",
    )
    # Redeemed in April: still a full liability at the March close.
    giftcards.redeem_card(
        store,
        ACTOR,
        "GC1",
        invoice_id=int(unpaid["id"]),
        amount_cents=2000,
        on="2026-04-05",
    )
    giftcards.issue_card(
        store,
        ACTOR,
        code="GC2",
        amount_cents=3000,
        issued_on="2026-03-10",
        expires_on="2026-03-25",
    )
    giftcards.issue_card(
        store,
        ACTOR,
        code="GC3",
        amount_cents=9000,
        issued_on="2026-04-01",
        expires_on="2027-04-01",
    )
    giftcards.issue_card(
        store,
        ACTOR,
        code="GC4",
        amount_cents=1000,
        issued_on="2026-03-01",
        expires_on="2026-04-15",
    )
    draft = billing.create_invoice(store, ACTOR, member_ref="M1")
    store.conn.execute(
        "UPDATE invoices SET created_at = '2026-03-15T09:00:00' WHERE id = ?",
        (draft["id"],),
    )
    period = periods.create_period(
        store,
        ACTOR,
        code="2026-03",
        starts_on="2026-03-01",
        ends_on="2026-03-31",
        note="March books",
    )
    return store, period


def test_create_overlap_and_validation() -> None:
    store = make_store()
    period = periods.create_period(
        store, ACTOR, code="2026-03", starts_on="2026-03-01", ends_on="2026-03-31"
    )
    assert period["status"] == "open"
    assert period["days"] == 31
    assert period["snapshot"] is None
    with pytest.raises(ConflictError, match="overlaps 2026-03"):
        periods.create_period(
            store, ACTOR, code="Q1", starts_on="2026-03-15", ends_on="2026-04-15"
        )
    with pytest.raises(ConflictError, match="already exists"):
        periods.create_period(
            store, ACTOR, code="2026-03", starts_on="2026-05-01", ends_on="2026-05-31"
        )
    with pytest.raises(ValidationError, match="period code"):
        periods.create_period(
            store, ACTOR, code="2026/03", starts_on="2026-05-01", ends_on="2026-05-31"
        )
    with pytest.raises(ValidationError, match="must not be before"):
        periods.create_period(
            store, ACTOR, code="BAD", starts_on="2026-05-31", ends_on="2026-05-01"
        )
    periods.create_period(
        store, ACTOR, code="2026-04", starts_on="2026-04-01", ends_on="2026-04-30"
    )
    assert [row["code"] for row in periods.list_periods(store)] == [
        "2026-03",
        "2026-04",
    ]
    assert periods.list_periods(store, status="closed") == []
    with pytest.raises(ValidationError, match="period status"):
        periods.list_periods(store, status="sealed")
    with pytest.raises(NotFoundError, match="not found"):
        periods.get_period(store, "1999-01")
    assert periods.period_for_date(store, "2026-03-15")["code"] == "2026-03"  # type: ignore[index]
    assert periods.period_for_date(store, "2026-06-15") is None


def test_close_snapshot_arithmetic_and_warnings() -> None:
    store, _period = seeded_march()
    closed = periods.close_period(store, ACTOR, "2026-03", on="2026-04-01")
    assert closed["status"] == "closed"
    assert closed["closed_on"] == "2026-04-01"
    assert closed["closed_by"] == ACTOR
    snapshot = closed["snapshot"]
    assert snapshot["invoiced_cents"] == 15000
    assert snapshot["collected_cents"] == 11000
    assert snapshot["retail_cents"] == 12000
    assert snapshot["gift_card_liability_cents"] == 6000
    assert snapshot["receivables_cents"] == 11000
    assert snapshot["invoice_count"] == 2
    assert snapshot["payment_count"] == 2
    assert snapshot["retail_count"] == 1
    assert snapshot["warnings_count"] == 3
    warnings = " ".join(closed["warnings"])
    assert "draft invoice" in warnings
    assert "still unpaid" in warnings
    assert "expire within 30 days" in warnings
    report = periods.period_report(store, "2026-03")
    assert report["has_variance"] is False
    assert report["variance"] == {
        "invoiced_cents": 0,
        "collected_cents": 0,
        "retail_cents": 0,
        "gift_card_liability_cents": 0,
        "receivables_cents": 0,
    }
    with pytest.raises(TransitionError, match="already closed"):
        periods.close_period(store, ACTOR, "2026-03", on="2026-04-02")


def test_close_refuses_future_period_and_blockers() -> None:
    store = make_store()
    seed_member(store)
    periods.create_period(
        store, ACTOR, code="2026-03", starts_on="2026-03-01", ends_on="2026-03-31"
    )
    with pytest.raises(TransitionError, match="before it has ended"):
        periods.close_period(store, ACTOR, "2026-03", on="2026-03-15")
    # A payment against a void invoice can only exist by hand edit;
    # the close must refuse to freeze it into the books.
    row = invoice(store, 1000, "2026-03-05")
    store.conn.execute("UPDATE invoices SET status = 'void' WHERE id = ?", (row["id"],))
    store.conn.execute(
        "INSERT INTO payments (invoice_id, amount_cents, method, paid_on,"
        " created_at) VALUES (?, 1000, 'cash', '2026-03-06', '2026-03-06')",
        (row["id"],),
    )
    report = periods.period_report(store, "2026-03")
    assert any("void invoice" in blocker for blocker in report["blockers"])
    with pytest.raises(ConflictError, match="cannot close"):
        periods.close_period(store, ACTOR, "2026-03", on="2026-04-01")
    assert periods.get_period(store, "2026-03")["status"] == "open"


def test_guard_blocks_backdated_billing_only_when_closed() -> None:
    store, _period = seeded_march()
    # Open period: backdating inside it is still allowed.
    periods.require_open(store, "2026-03-15", "issue an invoice")
    periods.close_period(store, ACTOR, "2026-03", on="2026-04-01")
    with pytest.raises(TransitionError, match="2026-03 .* is closed"):
        periods.require_open(store, "2026-03-15", "issue an invoice")
    periods.require_open(store, "2026-04-15", "issue an invoice")

    draft = billing.create_invoice(store, ACTOR, member_ref="M1")
    billing.add_line(
        store,
        ACTOR,
        invoice_id=int(draft["id"]),
        description="late fees",
        amount_cents=1000,
    )
    with pytest.raises(TransitionError, match="cannot issue an invoice"):
        billing.issue_invoice(store, ACTOR, int(draft["id"]), issued_on="2026-03-15")
    assert billing.get_invoice(store, int(draft["id"]))["status"] == "draft"
    issued = billing.issue_invoice(
        store, ACTOR, int(draft["id"]), issued_on="2026-04-15"
    )
    with pytest.raises(TransitionError, match="cannot record a payment"):
        billing.record_payment(
            store,
            ACTOR,
            int(issued["id"]),
            amount_cents=1000,
            paid_on="2026-03-20",
        )
    paid = billing.record_payment(
        store, ACTOR, int(issued["id"]), amount_cents=1000, paid_on="2026-04-20"
    )
    assert paid["status"] == "paid"


def test_reopen_reason_variance_and_reclose() -> None:
    store, _period = seeded_march()
    periods.close_period(store, ACTOR, "2026-03", on="2026-04-01")
    with pytest.raises(ValidationError, match="reopen reason"):
        periods.reopen_period(store, ACTOR, "2026-03", reason="  ")
    reopened = periods.reopen_period(
        store, ACTOR, "2026-03", reason="missed a March payment", on="2026-04-06"
    )
    assert reopened["status"] == "open"
    assert reopened["closed_on"] is None
    assert reopened["reopen_count"] == 1
    assert reopened["last_reopen_reason"] == "missed a March payment"
    assert reopened["snapshot_count"] == 1
    with pytest.raises(TransitionError, match="only a closed period"):
        periods.reopen_period(store, ACTOR, "2026-03", reason="again")

    unpaid = billing.list_invoices(store, status="part_paid")[0]
    billing.record_payment(
        store, ACTOR, int(unpaid["id"]), amount_cents=1000, paid_on="2026-03-28"
    )
    report = periods.period_report(store, "2026-03")
    assert report["has_variance"] is True
    assert report["variance"]["collected_cents"] == 1000
    assert report["variance"]["receivables_cents"] == -1000
    assert report["variance"]["invoiced_cents"] == 0

    reclosed = periods.close_period(store, ACTOR, "2026-03", on="2026-04-07")
    assert reclosed["snapshot_count"] == 2
    assert reclosed["snapshot"]["collected_cents"] == 12000
    assert periods.period_report(store, "2026-03")["has_variance"] is False


def test_reopen_must_go_in_reverse_order() -> None:
    store = make_store()
    for code, starts, ends in (
        ("2026-02", "2026-02-01", "2026-02-28"),
        ("2026-03", "2026-03-01", "2026-03-31"),
    ):
        periods.create_period(store, ACTOR, code=code, starts_on=starts, ends_on=ends)
        periods.close_period(store, ACTOR, code, on="2026-04-01")
    with pytest.raises(ConflictError, match="reopen the later period first"):
        periods.reopen_period(store, ACTOR, "2026-02", reason="fix February")
    periods.reopen_period(store, ACTOR, "2026-03", reason="fix March")
    reopened = periods.reopen_period(store, ACTOR, "2026-02", reason="fix February")
    assert reopened["status"] == "open"


def test_migration_from_previous_schema_version(tmp_path: Path) -> None:
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    for migration in MIGRATIONS[:-1]:
        for statement in migration:
            conn.execute(statement)
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION - 1}")
    conn.commit()
    conn.close()
    with Store(path) as store:
        assert store.schema_version == SCHEMA_VERSION
        period = periods.create_period(
            store,
            ACTOR,
            code="2026-03",
            starts_on="2026-03-01",
            ends_on="2026-03-31",
        )
        assert period["code"] == "2026-03"
        closed = periods.close_period(store, ACTOR, "2026-03", on="2026-04-01")
        assert closed["snapshot"]["invoiced_cents"] == 0


def test_cli_end_to_end(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = str(tmp_path / "cli.db")

    def run(*argv: str) -> int:
        return main(["--db", db, "--actor", ACTOR, *argv])

    assert run("member", "add", "M1", "--name", "Maya") == 0
    capsys.readouterr()
    assert run("invoice", "create", "M1") == 0
    assert (
        run(
            "invoice",
            "add-line",
            "1",
            "--description",
            "Shelf",
            "--amount",
            "25.00",
        )
        == 0
    )
    assert run("invoice", "issue", "1", "--on", "2026-03-05") == 0
    assert (
        run(
            "period",
            "add",
            "2026-03",
            "--starts",
            "2026-03-01",
            "--ends",
            "2026-03-31",
        )
        == 0
    )
    out = capsys.readouterr().out
    assert "2026-03" in out and "open" in out
    assert run("period", "close", "2026-03", "--on", "2026-04-01") == 0
    out = capsys.readouterr().out
    assert "closed 2026-04-01" in out
    assert "invoiced $25.00" in out
    assert "receivables $25.00" in out
    assert "still unpaid" in out
    # Backdated payment into the closed period is a negative answer.
    assert run("invoice", "pay", "1", "--amount", "25", "--on", "2026-03-20") == 1
    assert "is closed" in capsys.readouterr().err
    assert run("period", "list", "--status", "closed") == 0
    assert "2026-03" in capsys.readouterr().out
    assert run("period", "show", "2026-03") == 0
    assert "snapshot #1" in capsys.readouterr().out
    assert run("period", "report", "2026-03") == 0
    out = capsys.readouterr().out
    assert "live:" in out and "variance: none" in out
    assert main(["--db", db, "--json", "period", "report", "2026-03"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["code"] == "2026-03"
    assert payload["live"]["invoiced_cents"] == 2500
    assert payload["has_variance"] is False
    assert (
        run(
            "period",
            "reopen",
            "2026-03",
            "--reason",
            "late payment found",
            "--on",
            "2026-04-02",
        )
        == 0
    )
    out = capsys.readouterr().out
    assert "reopened x1" in out and "late payment found" in out
    assert run("invoice", "pay", "1", "--amount", "25", "--on", "2026-03-20") == 0
    capsys.readouterr()
    assert run("period", "report", "2026-03") == 0
    out = capsys.readouterr().out
    assert "variance (live - snapshot)" in out
    assert "collected $25.00" in out
