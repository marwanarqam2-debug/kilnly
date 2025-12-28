"""Arrears aging: buckets by due date, credit netting, next actions."""

from __future__ import annotations

import pytest
from helpers import ACTOR, make_store, seed_member

from kilnly import billing, credits
from kilnly.errors import NotFoundError
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store)
    seed_member(store, "M2", name="Omar Clay")
    return store


def invoice(
    store: Store,
    member: str,
    cents: int,
    *,
    issued_on: str = "2026-01-01",
    terms_days: int = 14,
    pay_cents: int = 0,
) -> dict:
    row = billing.create_invoice(store, ACTOR, member_ref=member)
    billing.add_line(
        store,
        ACTOR,
        invoice_id=row["id"],
        description="Firing fees",
        amount_cents=cents,
    )
    billing.issue_invoice(
        store, ACTOR, row["id"], issued_on=issued_on, terms_days=terms_days
    )
    if pay_cents:
        billing.record_payment(
            store, ACTOR, row["id"], amount_cents=pay_cents, paid_on=issued_on
        )
    return billing.get_invoice(store, row["id"])


def test_buckets_age_by_due_date_and_part_payment_nets() -> None:
    store = seeded()
    # Due 2026-01-15: 106 days overdue on 2026-05-01 -> over_90.
    invoice(store, "M1", 10000, pay_cents=4000)
    # Due 2026-04-24: 7 days overdue -> days_1_30.
    invoice(store, "M1", 2000, issued_on="2026-04-10")
    # Due 2026-05-20: not yet due -> current.
    invoice(store, "M1", 3000, issued_on="2026-04-20", terms_days=30)
    rows = billing.arrears_aging(store, on="2026-05-01")
    assert len(rows) == 1
    row = rows[0]
    assert row["member_code"] == "M1"
    assert row["open_invoices"] == 3
    assert row["balance_cents"] == 11000
    assert row["overdue_cents"] == 8000
    assert row["buckets"] == {
        "current": 3000,
        "days_1_30": 2000,
        "days_31_60": 0,
        "days_61_90": 0,
        "over_90": 6000,
    }
    assert row["max_days_overdue"] == 106
    assert row["oldest_due_on"] == "2026-01-15"
    assert row["severity"] == "critical"
    assert "suspend" in row["next_action"]
    by_bucket = {inv["bucket"]: inv for inv in row["invoices"]}
    assert by_bucket["over_90"]["balance_cents"] == 6000
    assert by_bucket["over_90"]["days_overdue"] == 106


def test_drafts_are_unbilled_not_overdue() -> None:
    store = seeded()
    draft = billing.create_invoice(store, ACTOR, member_ref="M2")
    billing.add_line(
        store,
        ACTOR,
        invoice_id=draft["id"],
        description="Shelf rental",
        amount_cents=4500,
    )
    rows = billing.arrears_aging(store, on="2026-05-01")
    assert len(rows) == 1
    assert rows[0]["unbilled_cents"] == 4500
    assert rows[0]["balance_cents"] == 0
    assert rows[0]["overdue_cents"] == 0
    assert rows[0]["next_action"] == "issue the draft invoice(s)"


def test_spendable_credit_nets_and_covers_arrears_first() -> None:
    store = seeded()
    invoice(store, "M1", 5000, issued_on="2026-03-01")  # due 2026-03-15
    pack = credits.buy_pack(
        store,
        ACTOR,
        code="PACK1",
        member_ref="M1",
        face_cents=8000,
        price_cents=8000,
        on="2026-04-01",
    )
    # Unpaid pack invoice is itself arrears and its credit is locked.
    rows = billing.arrears_aging(store, on="2026-05-01", member_ref="M1")
    assert rows[0]["spendable_credit_cents"] == 0
    assert rows[0]["balance_cents"] == 13000
    billing.record_payment(
        store, ACTOR, pack["invoice_id"], amount_cents=8000, paid_on="2026-04-02"
    )
    rows = billing.arrears_aging(store, on="2026-05-01", member_ref="M1")
    row = rows[0]
    assert row["spendable_credit_cents"] == 8000
    assert row["balance_cents"] == 5000
    assert row["net_due_cents"] == -3000
    assert row["next_action"] == "apply firing credit to the overdue balance"


def test_member_in_credit_only_still_gets_a_statement() -> None:
    store = seeded()
    pack = credits.buy_pack(
        store,
        ACTOR,
        code="PACK1",
        member_ref="M2",
        face_cents=6000,
        price_cents=6000,
        on="2026-04-01",
    )
    billing.record_payment(
        store, ACTOR, pack["invoice_id"], amount_cents=6000, paid_on="2026-04-01"
    )
    rows = billing.arrears_aging(store, on="2026-05-01")
    assert len(rows) == 1
    assert rows[0]["member_code"] == "M2"
    assert rows[0]["net_due_cents"] == -6000
    assert rows[0]["severity"] == "ok"


def test_worst_arrears_first_and_unknown_member_refused() -> None:
    store = seeded()
    invoice(store, "M1", 1000, issued_on="2026-04-10")
    invoice(store, "M2", 9000, issued_on="2026-01-01")
    rows = billing.arrears_aging(store, on="2026-05-01")
    assert [row["member_code"] for row in rows] == ["M2", "M1"]
    with pytest.raises(NotFoundError):
        billing.arrears_aging(store, on="2026-05-01", member_ref="NOPE")


def test_paid_and_void_invoices_are_omitted() -> None:
    store = seeded()
    paid = invoice(store, "M1", 1000, pay_cents=1000)
    assert paid["status"] == "paid"
    void = invoice(store, "M1", 2000)
    billing.void_invoice(store, ACTOR, void["id"])
    assert billing.arrears_aging(store, on="2026-05-01") == []
