"""Gift card tests: issue, redemption, refunds, expiry, liability."""

from __future__ import annotations

import pytest
from helpers import ACTOR, make_store, seed_member

from kilnly import billing, giftcards
from kilnly.cli import main
from kilnly.errors import ConflictError, TransitionError, ValidationError


def issued_invoice(store, amount_cents=3000):
    invoice = billing.create_invoice(store, ACTOR, member_ref="M1")
    billing.add_line(
        store,
        ACTOR,
        invoice_id=invoice["id"],
        description="Firing fees",
        amount_cents=amount_cents,
    )
    return billing.issue_invoice(store, ACTOR, invoice["id"], issued_on="2026-03-10")


def test_issue_defaults_and_validation():
    store = make_store()
    seed_member(store)
    card = giftcards.issue_card(
        store,
        ACTOR,
        code="GC1",
        amount_cents=5000,
        purchaser_ref="M1",
        recipient="Ana",
        issued_on="2026-03-01",
    )
    assert card["balance_cents"] == 5000
    assert card["expires_on"] == "2027-03-01"
    with pytest.raises(ValidationError):
        giftcards.issue_card(store, ACTOR, code="GC2", amount_cents=0)
    with pytest.raises(ValidationError):
        giftcards.issue_card(
            store,
            ACTOR,
            code="GC2",
            amount_cents=100,
            issued_on="2026-03-01",
            expires_on="2026-03-01",
        )
    with pytest.raises(ConflictError):
        giftcards.issue_card(store, ACTOR, code="GC1", amount_cents=100)


def test_issue_invoices_purchaser_once():
    store = make_store()
    seed_member(store)
    card = giftcards.issue_card(
        store,
        ACTOR,
        code="GC1",
        amount_cents=5000,
        purchaser_ref="M1",
        issued_on="2026-03-01",
        invoice_purchaser=True,
    )
    invoice = billing.get_invoice(store, card["invoice_id"])
    assert invoice["status"] == "issued"
    assert invoice["total_cents"] == 5000
    assert invoice["lines"][0]["source_type"] == "gift_card"


def test_redeem_pays_invoice_and_exhausts():
    store = make_store()
    seed_member(store)
    giftcards.issue_card(
        store, ACTOR, code="GC1", amount_cents=5000, issued_on="2026-03-01"
    )
    invoice = issued_invoice(store, 3000)
    card = giftcards.redeem_card(
        store, ACTOR, "GC1", invoice_id=invoice["id"], on="2026-03-11"
    )
    assert card["redeemed_now_cents"] == 3000
    assert card["balance_cents"] == 2000
    paid = billing.get_invoice(store, invoice["id"])
    assert paid["status"] == "paid"
    assert paid["payments"][0]["method"] == "gift_card"
    invoice2 = issued_invoice(store, 2500)
    card = giftcards.redeem_card(
        store, ACTOR, "GC1", invoice_id=invoice2["id"], on="2026-03-12"
    )
    assert card["redeemed_now_cents"] == 2000
    assert card["status"] == "exhausted"
    assert billing.get_invoice(store, invoice2["id"])["status"] == "part_paid"


def test_redeem_refuses_over_balance_and_draft_invoice():
    store = make_store()
    seed_member(store)
    giftcards.issue_card(
        store, ACTOR, code="GC1", amount_cents=1000, issued_on="2026-03-01"
    )
    invoice = issued_invoice(store, 3000)
    with pytest.raises(ConflictError):
        giftcards.redeem_card(
            store,
            ACTOR,
            "GC1",
            invoice_id=invoice["id"],
            amount_cents=2000,
            on="2026-03-11",
        )
    draft = billing.create_invoice(store, ACTOR, member_ref="M1")
    with pytest.raises(TransitionError):
        giftcards.redeem_card(
            store, ACTOR, "GC1", invoice_id=draft["id"], on="2026-03-11"
        )


def test_refund_back_capped_at_issued():
    store = make_store()
    seed_member(store)
    giftcards.issue_card(
        store, ACTOR, code="GC1", amount_cents=5000, issued_on="2026-03-01"
    )
    invoice = issued_invoice(store, 5000)
    giftcards.redeem_card(
        store, ACTOR, "GC1", invoice_id=invoice["id"], on="2026-03-11"
    )
    card = giftcards.refund_to_card(
        store,
        ACTOR,
        "GC1",
        amount_cents=2000,
        note="returned mug",
        on="2026-03-15",
    )
    assert card["status"] == "active"
    assert card["balance_cents"] == 2000
    with pytest.raises(ConflictError):
        giftcards.refund_to_card(
            store,
            ACTOR,
            "GC1",
            amount_cents=4000,
            note="too much",
            on="2026-03-16",
        )


def test_void_only_unspent_and_transfer():
    store = make_store()
    seed_member(store)
    giftcards.issue_card(
        store, ACTOR, code="GC1", amount_cents=5000, issued_on="2026-03-01"
    )
    card = giftcards.transfer_card(
        store, ACTOR, "GC1", recipient="Bea", on="2026-03-05"
    )
    assert card["recipient"] == "Bea"
    invoice = issued_invoice(store, 1000)
    giftcards.redeem_card(
        store, ACTOR, "GC1", invoice_id=invoice["id"], on="2026-03-11"
    )
    with pytest.raises(ConflictError):
        giftcards.void_card(store, ACTOR, "GC1", note="lost", on="2026-03-12")
    giftcards.issue_card(
        store, ACTOR, code="GC2", amount_cents=1000, issued_on="2026-03-01"
    )
    voided = giftcards.void_card(
        store, ACTOR, "GC2", note="printed twice", on="2026-03-12"
    )
    assert voided["status"] == "void"
    assert voided["balance_cents"] == 0


def test_expiry_sweep_and_liability():
    store = make_store()
    seed_member(store)
    giftcards.issue_card(
        store,
        ACTOR,
        code="GC1",
        amount_cents=5000,
        issued_on="2025-03-01",
        valid_days=365,
    )
    giftcards.issue_card(
        store,
        ACTOR,
        code="GC2",
        amount_cents=3000,
        issued_on="2026-03-01",
        valid_days=20,
    )
    report = giftcards.liability_report(store, on="2026-03-10")
    assert report["outstanding_cents"] == 8000
    assert report["past_expiry_cards"] == 1
    assert report["expiring_soon_cards"] == 1
    result = giftcards.expire_cards(store, ACTOR, on="2026-03-10")
    assert result["expired_count"] == 1
    assert result["released_cents"] == 5000
    report = giftcards.liability_report(store, on="2026-03-10")
    assert report["outstanding_cents"] == 3000
    invoice = issued_invoice(store, 1000)
    with pytest.raises(TransitionError):
        giftcards.redeem_card(
            store, ACTOR, "GC1", invoice_id=invoice["id"], on="2026-03-11"
        )


def test_gift_card_cli(tmp_path, capsys):
    db = str(tmp_path / "studio.db")
    base = ["--db", db, "--actor", "front-desk"]
    assert main(base + ["init"]) == 0
    assert main(base + ["member", "add", "M1", "--name", "Maya"]) == 0
    assert (
        main(
            base
            + [
                "gift-card",
                "issue",
                "GC1",
                "--amount",
                "50.00",
                "--purchaser",
                "M1",
                "--recipient",
                "Ana",
                "--invoice",
                "--on",
                "2026-03-01",
            ]
        )
        == 0
    )
    assert main(base + ["gift-card", "liability", "--on", "2026-03-02"]) == 0
    assert main(base + ["gift-card", "show", "GC1", "--on", "2026-03-02"]) == 0
    out = capsys.readouterr().out
    assert "outstanding liability $50.00" in out
    assert "issue:" in out
