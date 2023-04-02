"""Layaway tests: reservation guards, schedule, late fees, default."""

from __future__ import annotations

from datetime import date

import pytest
from helpers import (
    ACTOR,
    make_store,
    seed_clay,
    seed_glaze,
    seed_glazed_piece,
    seed_member,
)

from kilnly import billing, layaway, pieces, sales, ware_sets, wholesale
from kilnly.cli import main
from kilnly.errors import ConflictError, TransitionError, ValidationError
from kilnly.store import Store


def finished(store: Store, code: str, price_cents: int = 10000) -> dict:
    seed_glazed_piece(store, code=code)
    pieces.advance(store, ACTOR, code, "glaze-fire", on="2026-03-15")
    return pieces.advance(
        store, ACTOR, code, "finish", on="2026-03-16", price_cents=price_cents
    )


def seeded() -> Store:
    store = make_store()
    seed_member(store)  # M1 the maker
    seed_member(store, "M2", name="Buyer Two")
    seed_clay(store)
    seed_glaze(store)
    return store


def plan(store: Store, code: str = "LAY1", **overrides: object) -> dict:
    fields: dict = {
        "piece_ref": "P1",
        "member_ref": "M2",
        "deposit_cents": 2000,
        "term_months": 4,
        "on": "2026-04-01",
    }
    fields.update(overrides)
    return layaway.create_plan(store, ACTOR, code=code, **fields)


def test_schedule_math() -> None:
    assert layaway.split_installments(8000, 4) == [2000, 2000, 2000, 2000]
    assert layaway.split_installments(10001, 3) == [3334, 3334, 3333]
    assert sum(layaway.split_installments(9999, 7)) == 9999
    assert layaway.minimum_deposit_cents(10001) == 2001
    assert layaway.add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)
    assert layaway.add_months(date(2026, 1, 31), 2) == date(2026, 3, 31)


def test_create_plan_and_invoice() -> None:
    store = seeded()
    finished(store, "P1")
    with pytest.raises(ValidationError, match="at least 20%"):
        plan(store, deposit_cents=1999)
    with pytest.raises(ValidationError, match="whole price"):
        plan(store, deposit_cents=10000)
    with pytest.raises(ValidationError, match="term months"):
        plan(store, term_months=13)
    row = plan(store)
    assert row["status"] == "active"
    assert [i["amount_cents"] for i in row["installments"]] == [2000] * 4
    assert [i["due_on"] for i in row["installments"]] == [
        "2026-05-01",
        "2026-06-01",
        "2026-07-01",
        "2026-08-01",
    ]
    assert row["paid_cents"] == 2000
    assert row["remaining_cents"] == 8000
    invoice = billing.get_invoice(store, int(row["invoice_id"]))
    assert invoice["total_cents"] == 10000
    assert invoice["paid_cents"] == 2000
    assert invoice["balance_cents"] == 8000
    assert len(invoice["lines"]) == 5  # deposit + 4 installments, once each
    with pytest.raises(ConflictError, match="already on layaway"):
        plan(store, "LAY2")


def test_reservation_blocks_other_channels() -> None:
    store = seeded()
    finished(store, "P1")
    plan(store)
    with pytest.raises(ConflictError, match="reserved on layaway"):
        sales.record_sale(store, ACTOR, piece_ref="P1", buyer="Walk-in")
    sales.add_venue(store, ACTOR, code="GAL", name="Gallery", commission=40.0)
    with pytest.raises(ConflictError, match="reserved on layaway"):
        sales.consign_piece(store, ACTOR, piece_ref="P1", venue_ref="GAL")
    ware_sets.create_set(
        store,
        ACTOR,
        code="SET1",
        name="Mugs",
        member_ref="M1",
        targets=[("mug", 2)],
    )
    with pytest.raises(ConflictError, match="reserved on layaway"):
        ware_sets.add_piece(store, ACTOR, "SET1", piece_ref="P1")
    wholesale.add_account(store, ACTOR, code="CAFE", name="Cafe")
    wholesale.create_order(store, ACTOR, code="ORD1", account_ref="CAFE")
    with pytest.raises(ConflictError, match="reserved on layaway"):
        wholesale.add_piece(store, ACTOR, "ORD1", piece_ref="P1")


def test_unavailable_pieces_refused() -> None:
    store = seeded()
    finished(store, "P1")
    finished(store, "P2")
    sales.add_venue(store, ACTOR, code="GAL", name="Gallery", commission=40.0)
    sales.consign_piece(store, ACTOR, piece_ref="P1", venue_ref="GAL")
    with pytest.raises(ConflictError, match="out on consignment"):
        plan(store)
    sales.record_sale(store, ACTOR, piece_ref="P2", buyer="Walk-in")
    with pytest.raises(TransitionError, match="only finished"):
        plan(store, "LAY2", piece_ref="P2")


def test_payments_early_partial_and_completion() -> None:
    store = seeded()
    finished(store, "P1")
    plan(store)
    with pytest.raises(ConflictError, match="exceeds the remaining"):
        layaway.record_payment(store, ACTOR, "LAY1", amount_cents=8001, on="2026-04-15")
    # Early partial payment allocates to installment one.
    row = layaway.record_payment(
        store, ACTOR, "LAY1", amount_cents=1500, on="2026-04-15"
    )
    assert row["installments"][0]["status"] == "partial"
    assert row["remaining_cents"] == 6500
    invoice = billing.get_invoice(store, int(row["invoice_id"]))
    assert invoice["balance_cents"] == 6500
    row = layaway.record_payment(
        store, ACTOR, "LAY1", amount_cents=6500, on="2026-05-08"
    )
    assert row["status"] == "completed"
    assert row["completed_now"] is True
    assert row["remaining_cents"] == 0
    piece = pieces.get_piece(store, "P1")
    assert piece["status"] == "sold"
    assert piece["sold_price_cents"] == 10000
    assert piece["buyer"] == "Buyer Two"
    sale = sales.list_sales(store)[0]
    assert sale["paid_cents"] == 10000
    assert sale["maker_payout_cents"] == 9000
    with pytest.raises(TransitionError, match="no more payments"):
        layaway.record_payment(store, ACTOR, "LAY1", amount_cents=100)


def test_late_fee_assessed_once_and_capped() -> None:
    store = seeded()
    finished(store, "P1")
    plan(store)  # installment 1 due 2026-05-01, grace 7d, fee 5% cap $25
    # Paid on the last grace day: no fee.
    row = layaway.record_payment(
        store, ACTOR, "LAY1", amount_cents=2000, on="2026-05-08"
    )
    assert row["late_fees_cents"] == 0
    # Installment 2 due 2026-06-01, paid 2026-06-20: 5% of 2000 = 100.
    row = layaway.record_payment(
        store, ACTOR, "LAY1", amount_cents=2100, on="2026-06-20"
    )
    assert row["late_fees_cents"] == 100
    assert row["installments"][1]["status"] == "paid"
    assert row["installments"][1]["late_fee_paid_cents"] == 100
    fee_invoice = billing.charge_invoice(
        store, "layaway_late_fee", int(row["installments"][1]["id"])
    )
    assert fee_invoice is not None
    assert fee_invoice["status"] == "paid"
    # A later payment does not re-assess the settled installment.
    row = layaway.record_payment(
        store, ACTOR, "LAY1", amount_cents=2000, on="2026-07-01"
    )
    assert row["late_fees_cents"] == 100


def test_default_forfeits_deposit_and_releases() -> None:
    store = seeded()
    finished(store, "P1")
    plan(store)
    layaway.record_payment(store, ACTOR, "LAY1", amount_cents=2000, on="2026-05-01")
    with pytest.raises(TransitionError, match="not in default"):
        layaway.mark_default(store, ACTOR, "LAY1", on="2026-06-15")
    overdue = layaway.overdue_report(store, on="2026-06-15")
    assert overdue[0]["days_overdue"] == 14
    assert overdue[0]["in_default"] is False
    # Installment 2 due 2026-06-01; 31 days later it defaults.
    row = layaway.mark_default(store, ACTOR, "LAY1", on="2026-07-02")
    assert row["status"] == "defaulted"
    assert row["forfeited_cents"] == 2000
    assert row["refund_cents"] == 2000  # installment money back
    # Piece is back on the shelf.
    sale = sales.record_sale(store, ACTOR, piece_ref="P1", buyer="Walk-in")
    assert sale["paid_cents"] == 10000


def test_cancel_forfeits_half_deposit() -> None:
    store = seeded()
    finished(store, "P1")
    plan(store)
    layaway.record_payment(store, ACTOR, "LAY1", amount_cents=2000, on="2026-05-01")
    with pytest.raises(ValidationError, match="note"):
        layaway.cancel_plan(store, ACTOR, "LAY1", note="")
    row = layaway.cancel_plan(
        store, ACTOR, "LAY1", on="2026-05-10", note="changed mind"
    )
    assert row["status"] == "cancelled"
    assert row["forfeited_cents"] == 1000
    assert row["refund_cents"] == 3000
    # A new plan can reserve the released piece.
    assert plan(store, "LAY2", on="2026-05-11")["status"] == "active"


def test_reports_and_cli(tmp_path: object, capsys: pytest.CaptureFixture) -> None:
    store = seeded()
    finished(store, "P1")
    plan(store)
    due = layaway.due_soon(store, on="2026-04-25", within_days=14)
    assert due[0]["plan_code"] == "LAY1"
    assert due[0]["days_until_due"] == 6
    summary = layaway.layaway_summary(store, on="2026-04-25")
    assert summary["reserved_value_cents"] == 10000
    assert summary["outstanding_cents"] == 8000

    db = str(tmp_path / "kilnly.db")  # type: ignore[operator]
    assert main(["--db", db, "init"]) == 0
    for args in (
        ["member", "add", "M1", "--name", "Maker"],
        ["member", "add", "M2", "--name", "Buyer"],
        [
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
        ],
    ):
        assert main(["--db", db, "--actor", "tester", *args]) == 0
    # Seed a finished piece directly through the domain API.
    with Store(db) as cli_store:
        seed_glaze(cli_store)
        finished(cli_store, "P1")
    assert (
        main(
            [
                "--db",
                db,
                "--actor",
                "tester",
                "layaway",
                "add",
                "LAY1",
                "--piece",
                "P1",
                "--member",
                "M2",
                "--deposit",
                "20",
                "--term",
                "4",
                "--on",
                "2026-04-01",
            ]
        )
        == 0
    )
    assert (
        main(
            [
                "--db",
                db,
                "--actor",
                "tester",
                "layaway",
                "pay",
                "LAY1",
                "--amount",
                "80",
                "--on",
                "2026-05-01",
            ]
        )
        == 0
    )
    assert main(["--db", db, "--json", "layaway", "show", "LAY1"]) == 0
    assert main(["--db", db, "layaway", "summary"]) == 0
    assert "completed" in capsys.readouterr().out
