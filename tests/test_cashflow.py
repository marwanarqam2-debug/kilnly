"""Cashflow forecast: due money by week, haircut by age, vs liabilities."""

from __future__ import annotations

import pytest
from helpers import (
    ACTOR,
    make_store,
    seed_clay,
    seed_glaze,
    seed_glazed_piece,
    seed_member,
)

from kilnly import billing, commissions, giftcards, layaway, pieces
from kilnly.cli import main
from kilnly.errors import ValidationError
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store)
    seed_member(store, "M2", name="Buyer Two")
    seed_clay(store)
    seed_glaze(store)
    return store


def issued_invoice(store: Store, cents: int, *, issued: str, terms: int) -> int:
    invoice = billing.create_invoice(store, ACTOR, member_ref="M1")
    billing.add_line(
        store,
        ACTOR,
        invoice_id=int(invoice["id"]),
        description="studio fees",
        amount_cents=cents,
    )
    billing.issue_invoice(
        store, ACTOR, int(invoice["id"]), issued_on=issued, terms_days=terms
    )
    return int(invoice["id"])


def test_forecast_buckets_and_haircut() -> None:
    store = seeded()
    # Due 2026-04-10 (inside week 0 from 2026-04-06), at face value.
    issued_invoice(store, 10000, issued="2026-03-27", terms=14)
    # Due 2026-05-01: week 3 (22-28 days out).
    issued_invoice(store, 7000, issued="2026-04-17", terms=14)
    # Long overdue: due 2025-12-01, over 90 days before 2026-04-06.
    issued_invoice(store, 8000, issued="2025-11-17", terms=14)
    # Draft invoices are not forecast: the member was never billed.
    draft = billing.create_invoice(store, ACTOR, member_ref="M1")
    billing.add_line(
        store,
        ACTOR,
        invoice_id=int(draft["id"]),
        description="unbilled",
        amount_cents=99900,
    )
    report = billing.cashflow_forecast(store, on="2026-04-06", weeks=8)
    buckets = report["buckets"]
    assert buckets[0]["member_invoices_cents"] == 18000
    assert buckets[0]["expected_cents"] == 10000 + 8000 * 250 // 1000
    assert buckets[3]["member_invoices_cents"] == 7000
    assert report["horizon_face_cents"] == 25000
    assert report["horizon_expected_cents"] == 10000 + 2000 + 7000
    assert report["due_now_cents"] == 18000
    assert report["verdict"] == "covered"
    assert buckets[-1]["cumulative_expected_cents"] == 19000


def test_layaway_counted_once_at_installment_dates() -> None:
    store = seeded()
    seed_glazed_piece(store, code="P1")
    pieces.advance(store, ACTOR, "P1", "glaze-fire", on="2026-03-15")
    pieces.advance(store, ACTOR, "P1", "finish", on="2026-03-16", price_cents=10000)
    layaway.create_plan(
        store,
        ACTOR,
        code="LAY1",
        piece_ref="P1",
        member_ref="M2",
        deposit_cents=2000,
        term_months=4,
        on="2026-04-01",
    )
    report = billing.cashflow_forecast(store, on="2026-04-06", weeks=8)
    # The plan invoice is excluded; installments land monthly.
    assert sum(b["member_invoices_cents"] for b in report["buckets"]) == 0
    assert sum(b["layaway_cents"] for b in report["buckets"]) == 8000
    # 2026-05-01 and 2026-06-01 inside 8 weeks; Jul/Aug beyond.
    assert report["horizon_face_cents"] == 4000
    assert report["beyond_horizon_cents"] == 4000


def test_commission_balance_and_gift_card_liability() -> None:
    store = seeded()
    commission = commissions.add_commission(
        store,
        ACTOR,
        code="COM1",
        member_ref="M1",
        client_name="Hotel",
        description="12 mugs",
        clay_ref="STONE6",
        quoted_cents=60000,
        due_on="2026-04-20",
        quoted_on="2026-04-01",
    )
    commissions.accept_commission(store, ACTOR, "COM1", on="2026-04-02")
    giftcards.issue_card(
        store,
        ACTOR,
        code="GC1",
        amount_cents=15000,
        issued_on="2026-04-01",
        expires_on="2027-04-01",
    )
    report = billing.cashflow_forecast(store, on="2026-04-06", weeks=8)
    assert sum(b["commissions_cents"] for b in report["buckets"]) == 30000
    # The deposit invoice is still a draft, so it is not forecast
    # as a member invoice until the studio issues it.
    assert sum(b["member_invoices_cents"] for b in report["buckets"]) == 0
    assert report["liabilities"]["gift_cards_cents"] == 15000
    assert report["liabilities"]["total_cents"] == 15000
    assert report["coverage_tenths"] is not None
    assert commission["code"] == "COM1"


def test_empty_and_invalid() -> None:
    store = seeded()
    report = billing.cashflow_forecast(store, on="2026-04-06")
    assert report["horizon_face_cents"] == 0
    assert report["verdict"] == "no_inflow_forecast"
    assert report["coverage_tenths"] is None
    with pytest.raises(ValidationError, match="weeks"):
        billing.cashflow_forecast(store, on="2026-04-06", weeks=0)
    with pytest.raises(ValidationError, match="weeks"):
        billing.cashflow_forecast(store, on="2026-04-06", weeks=27)


def test_cli_forecast(tmp_path, capsys) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "k.db")
    assert (
        main(
            [
                "--db",
                db,
                "--actor",
                "tester",
                "member",
                "add",
                "M1",
                "--name",
                "Maya",
                "--joined",
                "2026-01-05",
            ]
        )
        == 0
    )
    capsys.readouterr()
    assert main(["--db", db, "invoice", "forecast", "--on", "2026-04-06"]) == 0
    out = capsys.readouterr().out
    assert "cashflow" in out.lower()
