"""Tool lending tests: checkout gates, fines, damage, maintenance."""

from __future__ import annotations

from datetime import date

import pytest
from helpers import ACTOR, make_store, seed_member

from kilnly import billing, members, tools
from kilnly.cli import main
from kilnly.errors import (
    ConflictError,
    NotFoundError,
    TransitionError,
    ValidationError,
)
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store)
    seed_member(store, code="M2", name="Omar Clay")
    tools.add_tool(
        store,
        ACTOR,
        code="BW1",
        name="Banding wheel",
        kind="banding_wheel",
        replacement_cents=8000,
        loan_days=7,
        daily_fine_cents=100,
        acquired_on="2026-01-10",
        service_interval_days=90,
    )
    tools.add_tool(
        store,
        ACTOR,
        code="CAL1",
        name="Calipers",
        kind="calipers",
        replacement_cents=2000,
        loan_days=3,
        daily_fine_cents=50,
        acquired_on="2026-01-10",
    )
    return store


def test_checkout_return_clean() -> None:
    store = seeded()
    loan = tools.checkout_tool(
        store, ACTOR, code="L1", tool_ref="BW1", member_ref="M1", on="2026-03-01"
    )
    assert loan["due_on"] == "2026-03-08"
    assert loan["condition_out"] == "good"
    assert tools.get_tool(store, "BW1")["status"] == "on_loan"
    assert tools.get_tool(store, "BW1")["borrower_code"] == "M1"
    with pytest.raises(TransitionError, match="on_loan"):
        tools.checkout_tool(
            store, ACTOR, code="L2", tool_ref="BW1", member_ref="M2", on="2026-03-02"
        )
    row = tools.return_tool(store, ACTOR, "L1", on="2026-03-05")
    assert row["status"] == "returned"
    assert row["charge_cents"] == 0
    assert tools.get_tool(store, "BW1")["status"] == "available"
    with pytest.raises(TransitionError, match="no charge"):
        tools.invoice_loan(store, ACTOR, "L1")
    with pytest.raises(TransitionError, match="returned"):
        tools.return_tool(store, ACTOR, "L1", on="2026-03-06")


def test_overdue_fine_damage_and_invoice_once() -> None:
    store = seeded()
    tools.checkout_tool(
        store, ACTOR, code="L1", tool_ref="BW1", member_ref="M1", on="2026-03-01"
    )
    overdue = tools.overdue_loans(store, on="2026-03-12")
    assert overdue[0]["days_overdue"] == 4
    assert overdue[0]["fine_so_far_cents"] == 400
    # An overdue borrower cannot take another tool.
    with pytest.raises(ConflictError, match="overdue loan"):
        tools.checkout_tool(
            store, ACTOR, code="L2", tool_ref="CAL1", member_ref="M1", on="2026-03-12"
        )
    with pytest.raises(TransitionError, match="already overdue"):
        tools.renew_loan(store, ACTOR, "L1", on="2026-03-12")
    # Damage without a note is refused; with one it is priced:
    # good -> poor is two steps at 15% of $80 = $24, plus 4 x $1 fine.
    with pytest.raises(ValidationError, match="needs a note"):
        tools.return_tool(store, ACTOR, "L1", condition_in="poor", on="2026-03-12")
    row = tools.return_tool(
        store,
        ACTOR,
        "L1",
        condition_in="poor",
        on="2026-03-12",
        note="dropped on concrete",
    )
    assert row["overdue_days"] == 4
    assert row["fine_cents"] == 400
    assert row["damage_cents"] == 2400
    assert row["charge_cents"] == 2800
    # A poor return goes to maintenance, not back on the shelf.
    assert tools.get_tool(store, "BW1")["status"] == "maintenance"
    invoiced = tools.invoice_loan(store, ACTOR, "L1", on="2026-03-13")
    assert invoiced["charge_state"] == "invoiced"
    invoice = billing.get_invoice(store, int(invoiced["invoice_id"]))
    assert invoice["total_cents"] == 2800
    assert invoice["due_on"] == "2026-03-27"
    with pytest.raises(ConflictError, match="already invoiced"):
        tools.invoice_loan(store, ACTOR, "L1")


def test_fine_capped_at_replacement() -> None:
    days, fine = tools.overdue_fine_cents(date(2026, 3, 1), date(2026, 6, 1), 100, 2000)
    assert days == 92
    assert fine == 2000
    assert tools.damage_charge_cents(8000, "fair", "good") == 0
    assert tools.damage_charge_cents(8000, "good", "damaged") == 3600
    with pytest.raises(ValidationError):
        tools.damage_charge_cents(8000, "shiny", "good")


def test_renewal_limit_and_member_limit() -> None:
    store = seeded()
    tools.checkout_tool(
        store, ACTOR, code="L1", tool_ref="CAL1", member_ref="M1", on="2026-03-01"
    )
    row = tools.renew_loan(store, ACTOR, "L1", on="2026-03-03")
    assert row["due_on"] == "2026-03-07"
    row = tools.renew_loan(store, ACTOR, "L1", on="2026-03-06")
    assert row["due_on"] == "2026-03-10"
    with pytest.raises(TransitionError, match="renewed 2 times"):
        tools.renew_loan(store, ACTOR, "L1", on="2026-03-09")
    for index in range(tools.MAX_LOANS_PER_MEMBER):
        tools.add_tool(
            store,
            ACTOR,
            code=f"RIB{index}",
            name="Rib",
            kind="rib",
            acquired_on="2026-01-10",
        )
    for index in range(4):
        tools.checkout_tool(
            store,
            ACTOR,
            code=f"LR{index}",
            tool_ref=f"RIB{index}",
            member_ref="M1",
            on="2026-03-02",
        )
    with pytest.raises(ConflictError, match="limit is 5"):
        tools.checkout_tool(
            store,
            ACTOR,
            code="LRX",
            tool_ref="RIB4",
            member_ref="M1",
            on="2026-03-02",
        )


def test_maintenance_blocks_and_service_interval() -> None:
    store = seeded()
    # BW1 serviced 2026-01-10, interval 90 days: due 2026-04-10.
    due = tools.maintenance_due(store, on="2026-04-15")
    assert [row["code"] for row in due] == ["BW1"]
    assert due[0]["days_overdue"] == 5
    with pytest.raises(TransitionError, match="due for service"):
        tools.checkout_tool(
            store,
            ACTOR,
            code="L1",
            tool_ref="BW1",
            member_ref="M1",
            on="2026-04-15",
        )
    with pytest.raises(ValidationError, match="needs a note"):
        tools.start_maintenance(store, ACTOR, "BW1")
    tools.start_maintenance(store, ACTOR, "BW1", note="bearing noisy")
    with pytest.raises(TransitionError, match="maintenance"):
        tools.checkout_tool(
            store,
            ACTOR,
            code="L1",
            tool_ref="BW1",
            member_ref="M1",
            on="2026-04-15",
        )
    with pytest.raises(ValidationError, match="not complete"):
        tools.complete_maintenance(
            store, ACTOR, "BW1", condition="poor", on="2026-04-16"
        )
    row = tools.complete_maintenance(
        store, ACTOR, "BW1", condition="fair", on="2026-04-16", note="new bearing"
    )
    assert row["status"] == "available"
    assert row["service_due_on"] == "2026-07-15"
    loan = tools.checkout_tool(
        store, ACTOR, code="L1", tool_ref="BW1", member_ref="M1", on="2026-04-17"
    )
    assert loan["condition_out"] == "fair"
    with pytest.raises(TransitionError, match="on_loan"):
        tools.start_maintenance(store, ACTOR, "BW1", note="x")
    with pytest.raises(TransitionError, match="cannot be retired"):
        tools.retire_tool(store, ACTOR, "BW1", note="x")
    with pytest.raises(TransitionError, match="not in maintenance"):
        tools.complete_maintenance(store, ACTOR, "CAL1")


def test_lost_tool_charges_replacement() -> None:
    store = seeded()
    tools.checkout_tool(
        store, ACTOR, code="L1", tool_ref="CAL1", member_ref="M2", on="2026-03-01"
    )
    with pytest.raises(ValidationError, match="needs a note"):
        tools.mark_lost(store, ACTOR, "L1", on="2026-03-06")
    with pytest.raises(ValidationError, match="before the checkout"):
        tools.mark_lost(store, ACTOR, "L1", on="2026-02-01", note="gone")
    row = tools.mark_lost(
        store, ACTOR, "L1", on="2026-03-06", note="left at a market stall"
    )
    # Due 2026-03-04, two days late at 50c, plus $20 replacement.
    assert row["status"] == "lost"
    assert row["fine_cents"] == 100
    assert row["damage_cents"] == 2000
    assert row["charge_cents"] == 2100
    assert tools.get_tool(store, "CAL1")["status"] == "lost"
    tools.invoice_loan(store, ACTOR, "L1", on="2026-03-07")
    summary = tools.tools_summary(store, on="2026-03-07")
    assert summary["charges_cents"] == 2100
    assert summary["uninvoiced_charges_cents"] == 0
    assert summary["by_status"]["lost"] == 1
    retired = tools.retire_tool(store, ACTOR, "CAL1", note="written off")
    assert retired["status"] == "retired"


def test_tool_validation_and_listing() -> None:
    store = seeded()
    with pytest.raises(ConflictError, match="already exists"):
        tools.add_tool(store, ACTOR, code="BW1", name="Copy")
    with pytest.raises(ValidationError, match="loan days"):
        tools.add_tool(store, ACTOR, code="X1", name="X", loan_days=0)
    with pytest.raises(ValidationError, match="must not be negative"):
        tools.add_tool(store, ACTOR, code="X1", name="X", replacement_cents=-1)
    with pytest.raises(ValidationError, match="before the acquired"):
        tools.add_tool(
            store,
            ACTOR,
            code="X1",
            name="X",
            acquired_on="2026-02-01",
            last_serviced_on="2026-01-01",
        )
    damaged = tools.add_tool(
        store,
        ACTOR,
        code="DIE1",
        name="Extruder die",
        kind="extruder_die",
        condition="damaged",
        acquired_on="2026-01-10",
    )
    assert damaged["status"] == "maintenance"
    assert [t["code"] for t in tools.list_tools(store, kind="calipers")] == ["CAL1"]
    assert len(tools.list_tools(store, status="available")) == 2
    with pytest.raises(NotFoundError):
        tools.get_tool(store, "NOPE")
    with pytest.raises(NotFoundError):
        tools.get_loan(store, "NOPE")
    members.change_status(store, ACTOR, "M2", "suspend")
    with pytest.raises(TransitionError, match="not active"):
        tools.checkout_tool(
            store,
            ACTOR,
            code="L9",
            tool_ref="CAL1",
            member_ref="M2",
            on="2026-03-01",
        )
    tools.checkout_tool(
        store, ACTOR, code="L1", tool_ref="CAL1", member_ref="M1", on="2026-03-01"
    )
    with pytest.raises(ValidationError, match="before the checkout"):
        tools.return_tool(store, ACTOR, "L1", on="2026-02-01")
    with pytest.raises(TransitionError, match="still out"):
        tools.invoice_loan(store, ACTOR, "L1")
    assert len(tools.list_loans(store, member_ref="M1", status="out")) == 1
    assert tools.overdue_loans(store, on="2026-03-02") == []


def test_tool_cli(tmp_path, capsys) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "studio.db")
    base = ["--db", db, "--actor", "desk"]
    assert main([*base, "init"]) == 0
    assert main([*base, "member", "add", "M1", "--name", "Maya"]) == 0
    assert (
        main(
            [
                *base,
                "tool",
                "add",
                "BW1",
                "--name",
                "Banding wheel",
                "--kind",
                "banding_wheel",
                "--replacement",
                "80.00",
                "--daily-fine",
                "1.00",
                "--acquired",
                "2026-01-10",
            ]
        )
        == 0
    )
    assert (
        main(
            [
                *base,
                "tool",
                "checkout",
                "L1",
                "--tool",
                "BW1",
                "--member",
                "M1",
                "--on",
                "2026-03-01",
            ]
        )
        == 0
    )
    assert main([*base, "tool", "overdue", "--on", "2026-03-20"]) == 0
    out = capsys.readouterr().out
    assert "fine so far $12.00" in out
    assert (
        main(
            [
                *base,
                "--json",
                "tool",
                "return",
                "L1",
                "--condition",
                "fair",
                "--on",
                "2026-03-20",
                "--note",
                "scratched",
            ]
        )
        == 0
    )
    out = capsys.readouterr().out
    assert '"charge_cents": 2400' in out
    assert main([*base, "tool", "invoice", "L1", "--on", "2026-03-21"]) == 0
    assert main([*base, "tool", "list"]) == 0
    assert main([*base, "tool", "loans", "--member", "M1"]) == 0
    assert main([*base, "tool", "summary", "--on", "2026-03-21"]) == 0
    assert main([*base, "tool", "maintenance-due", "--on", "2026-03-21"]) == 0
    # Read-only commands need no actor.
    assert main(["--db", db, "tool", "show", "BW1"]) == 0
    assert main(["--db", db, "tool", "loan-show", "L1"]) == 0
