"""Member annual statement and studio tax summary arithmetic."""

from __future__ import annotations

import json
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

from kilnly import (
    billing,
    commissions,
    credits,
    giftcards,
    pieces,
    sales,
    statements,
)
from kilnly.cli import main
from kilnly.errors import NotFoundError, ValidationError
from kilnly.store import Store


def invoice(store: Store, amount: int, issued_on: str) -> dict[str, Any]:
    row = billing.create_invoice(store, ACTOR, member_ref="M1")
    billing.add_line(
        store,
        ACTOR,
        invoice_id=int(row["id"]),
        description="studio fees",
        amount_cents=amount,
    )
    return billing.issue_invoice(store, ACTOR, int(row["id"]), issued_on=issued_on)


def pay(store: Store, invoice_id: int, amount: int, on: str) -> None:
    billing.record_payment(store, ACTOR, invoice_id, amount_cents=amount, paid_on=on)


def finished(store: Store, code: str, price: int) -> None:
    seed_glazed_piece(store, code=code)
    pieces.advance(store, ACTOR, code, "glaze-fire", on="2026-04-15")
    pieces.advance(store, ACTOR, code, "finish", on="2026-04-16", price_cents=price)


def seeded() -> Store:
    """2025 baseline plus a 2026 touching every stream.

    2026 invoiced 42000 (credit pack 18000 + gift card 5000 +
    manual 12000 + manual 7000), paid 32000 (cash 27000, gift card
    3000, firing credit 2000), outstanding at year end 10000.
    Retail gross 20000 with an 8000 refund, so retail net 12000
    and tax gross receipts 27000 + 12000 = 39000 -- the 5000 of
    gift/credit settlement must not be counted a second time.
    """
    store = make_store()
    seed_member(store)
    seed_clay(store)
    seed_glaze(store)
    prior = invoice(store, 10000, "2025-06-01")
    pay(store, int(prior["id"]), 10000, "2025-06-02")

    pack = credits.buy_pack(
        store,
        ACTOR,
        code="CP1",
        member_ref="M1",
        face_cents=20000,
        price_cents=18000,
        on="2026-01-10",
    )
    pack_invoice = billing.charge_invoice(store, "credit_pack", int(pack["id"]))
    assert pack_invoice is not None
    pay(store, int(pack_invoice["id"]), 18000, "2026-01-11")

    card = giftcards.issue_card(
        store,
        ACTOR,
        code="GC1",
        amount_cents=5000,
        purchaser_ref="M1",
        issued_on="2026-02-01",
        invoice_purchaser=True,
    )
    pay(store, int(card["invoice_id"]), 5000, "2026-02-02")

    march = invoice(store, 12000, "2026-03-05")
    pay(store, int(march["id"]), 4000, "2026-03-06")
    giftcards.redeem_card(
        store,
        ACTOR,
        "GC1",
        invoice_id=int(march["id"]),
        amount_cents=3000,
        on="2026-03-07",
    )
    credits.redeem(
        store,
        ACTOR,
        member_ref="M1",
        invoice_id=int(march["id"]),
        amount_cents=2000,
        on="2026-03-08",
    )
    invoice(store, 7000, "2026-04-01")

    finished(store, "P1", 12000)
    sales.record_sale(
        store,
        ACTOR,
        piece_ref="P1",
        buyer="Maya Potter",
        price_cents=12000,
        on="2026-05-01",
    )
    finished(store, "P2", 8000)
    refunded = sales.record_sale(
        store,
        ACTOR,
        piece_ref="P2",
        buyer="Walk-in",
        price_cents=8000,
        on="2026-05-02",
    )
    sales.refund_sale(
        store, ACTOR, int(refunded["id"]), on="2026-05-10", note="cracked foot"
    )

    commissions.add_commission(
        store,
        ACTOR,
        code="COM1",
        member_ref="M1",
        client_name="Cafe",
        description="Twelve mugs",
        clay_ref="STONE6",
        quantity=12,
        quoted_cents=30000,
        due_on="2026-09-01",
        quoted_on="2026-06-01",
    )
    commissions.accept_commission(store, ACTOR, "COM1", on="2026-06-02")
    return store


def test_member_statement_arithmetic() -> None:
    statement = statements.member_statement(seeded(), "M1", year=2026)
    assert statement["invoiced_cents"] == 42000
    assert statement["invoice_count"] == 4
    assert statement["paid_cents"] == 32000
    assert statement["paid_cash_cents"] == 27000
    assert statement["paid_gift_card_cents"] == 3000
    assert statement["paid_firing_credit_cents"] == 2000
    assert statement["outstanding_at_year_end_cents"] == 10000
    sources = {
        row["source_type"]: row["amount_cents"]
        for row in statement["invoiced_by_source"]
    }
    assert sources == {"manual": 19000, "credit_pack": 18000, "gift_card": 5000}
    # The commission deposit invoice is still a draft, so it is not
    # invoiced money yet even though the quote is on the statement.
    assert statement["commission_invoiced_cents"] == 0
    assert statement["commissions"]["quoted_cents"] == 30000

    credit = statement["firing_credit"]
    assert credit["face_bought_cents"] == 20000
    assert credit["price_paid_cents"] == 18000
    assert credit["redeemed_cents"] == 2000
    assert credit["balance_at_year_end_cents"] == 18000
    gift = statement["gift_cards"]
    assert gift["bought_cents"] == 5000
    assert gift["redeemed_against_member_invoices_cents"] == 3000

    bought = statement["retail_bought"]
    assert bought["gross_cents"] == 12000
    assert bought["net_cents"] == 12000
    made = statement["retail_made"]
    assert made["sales"] == 1  # refunded sale excluded
    assert made["gross_cents"] == 12000
    assert made["studio_cut_cents"] == 1200
    assert made["maker_payout_cents"] == 10800


def test_member_statement_monthly_and_year_over_year() -> None:
    statement = statements.member_statement(seeded(), "M1", year=2026)
    monthly = {row["month"]: row for row in statement["monthly"]}
    assert len(monthly) == 12
    assert monthly["2026-01"]["invoiced_cents"] == 18000
    assert monthly["2026-01"]["paid_cents"] == 18000
    assert monthly["2026-03"]["invoiced_cents"] == 12000
    assert monthly["2026-03"]["paid_cents"] == 9000
    assert monthly["2026-05"]["retail_bought_cents"] == 12000
    assert sum(r["invoiced_cents"] for r in monthly.values()) == 42000
    assert sum(r["paid_cents"] for r in monthly.values()) == 32000
    yoy = statement["year_over_year"]
    assert yoy["previous_year"] == 2025
    assert yoy["invoiced"]["previous_cents"] == 10000
    assert yoy["invoiced"]["delta_cents"] == 32000
    assert yoy["invoiced"]["delta_tenths_pct"] == 3200
    assert yoy["outstanding_at_year_end"]["previous_cents"] == 0
    assert yoy["outstanding_at_year_end"]["delta_tenths_pct"] is None


def test_tax_summary_no_double_counting() -> None:
    summary = statements.tax_summary(seeded(), year=2026)
    assert summary["gross_receipts_cents"] == 39000
    assert summary["streams_cents"] == {
        "invoice_cash_payments": 27000,
        "retail_net": 12000,
        "wholesale_payments": 0,
    }
    invoices = summary["invoices"]
    assert invoices["invoiced_cents"] == 42000
    assert invoices["gift_card_settled_cents"] == 3000
    assert invoices["firing_credit_settled_cents"] == 2000
    retail = summary["retail"]
    assert retail["gross_cents"] == 20000
    assert retail["refunds_cents"] == 8000
    assert retail["net_cents"] == 12000
    gift = summary["gift_cards"]
    assert gift["sold_cents"] == 5000
    assert gift["redeemed_cents"] == 3000
    assert gift["liability_at_period_end_cents"] == 2000
    credit = summary["firing_credit"]
    assert credit["price_sold_cents"] == 18000
    assert credit["redeemed_cents"] == 2000
    assert credit["liability_at_period_end_cents"] == 18000
    assert summary["receivables_at_period_end_cents"] == 10000
    assert summary["sales_tax_collected_cents"] is None
    assert "not recorded" in summary["sales_tax_note"] or (
        "no sales-tax" in summary["sales_tax_note"]
    )


def test_tax_summary_quarters() -> None:
    store = seeded()
    q1 = statements.tax_summary(store, year=2026, quarter=1)
    assert q1["starts_on"] == "2026-01-01"
    assert q1["ends_on"] == "2026-03-31"
    assert q1["gross_receipts_cents"] == 27000
    assert q1["receivables_at_period_end_cents"] == 3000
    q2 = statements.tax_summary(store, year=2026, quarter=2)
    assert q2["starts_on"] == "2026-04-01"
    assert q2["ends_on"] == "2026-06-30"
    assert q2["gross_receipts_cents"] == 12000
    assert q2["receivables_at_period_end_cents"] == 10000
    q4 = statements.tax_summary(store, year=2026, quarter=4)
    assert q4["ends_on"] == "2026-12-31"
    assert q4["gross_receipts_cents"] == 0


def test_statement_validation() -> None:
    store = seeded()
    with pytest.raises(NotFoundError):
        statements.member_statement(store, "NOPE", year=2026)
    with pytest.raises(ValidationError):
        statements.member_statement(store, "M1", year=1999)
    with pytest.raises(ValidationError):
        statements.tax_summary(store, year=2026, quarter=5)


def test_cli_statement_and_tax(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = str(tmp_path / "cli.db")

    def run(*argv: str) -> int:
        return main(["--db", db, "--actor", ACTOR, *argv])

    assert run("member", "add", "M1", "--name", "Maya Potter") == 0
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
    assert run("invoice", "pay", "1", "--amount", "25", "--on", "2026-03-06") == 0
    capsys.readouterr()
    # Read-only: no actor needed.
    assert main(["--db", db, "statement", "member", "M1", "--year", "2026"]) == 0
    out = capsys.readouterr().out
    assert "statement M1 Maya Potter" in out
    assert "invoiced $25.00" in out and "paid $25.00" in out
    assert main(["--db", db, "statement", "tax", "--year", "2026"]) == 0
    out = capsys.readouterr().out
    assert "tax summary 2026" in out
    assert "gross receipts $25.00" in out
    assert "sales tax collected: not recorded" in out
    assert (
        main(
            [
                "--db",
                db,
                "--json",
                "statement",
                "tax",
                "--year",
                "2026",
                "--quarter",
                "1",
            ]
        )
        == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["quarter"] == 1
    assert payload["gross_receipts_cents"] == 2500
    assert payload["sales_tax_collected_cents"] is None
    assert (
        main(["--db", db, "--json", "statement", "member", "M1", "--year", "2026"]) == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["invoiced_cents"] == 2500
    assert len(payload["monthly"]) == 12
