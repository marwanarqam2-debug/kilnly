"""Credit pack tests: discount cap, FIFO redemption, expiry, refund."""

from __future__ import annotations

import pytest
from helpers import (
    ACTOR,
    make_store,
    seed_bisque_schedule,
    seed_clay,
    seed_drying_piece,
    seed_glaze,
    seed_kiln,
    seed_member,
)

from kilnly import billing, credits, loads, members, memberships
from kilnly.cli import main
from kilnly.errors import ConflictError, TransitionError, ValidationError
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store)
    seed_member(store, "M2", name="Second Member")
    return store


def buy(store: Store, code: str = "PACK1", **overrides: object) -> dict:
    fields: dict = {
        "member_ref": "M1",
        "face_cents": 10000,
        "price_cents": 9000,
        "on": "2026-04-01",
    }
    fields.update(overrides)
    return credits.buy_pack(store, ACTOR, code=code, **fields)


def pay_pack(store: Store, pack: dict) -> None:
    billing.record_payment(
        store,
        ACTOR,
        pack["invoice_id"],
        amount_cents=pack["price_cents"],
        method="card",
        paid_on="2026-04-01",
    )


def fee_invoice(store: Store, amount_cents: int, member: str = "M1") -> dict:
    invoice = billing.create_invoice(store, ACTOR, member_ref=member)
    billing.add_line(
        store,
        ACTOR,
        invoice_id=invoice["id"],
        description="Firing fees",
        amount_cents=amount_cents,
    )
    return billing.issue_invoice(store, ACTOR, invoice["id"], issued_on="2026-04-02")


def test_discount_cap_and_invoice_once() -> None:
    store = seeded()
    with pytest.raises(ValidationError, match="capped at 30%"):
        buy(store, price_cents=6999)
    with pytest.raises(ValidationError, match="no more than face"):
        buy(store, price_cents=10001)
    pack = buy(store)
    assert pack["balance_cents"] == 10000
    assert pack["discount_cents"] == 1000
    assert pack["expires_on"] == "2027-04-01"
    invoice = billing.charge_invoice(store, "credit_pack", pack["id"])
    assert invoice is not None
    assert invoice["total_cents"] == 9000


def test_unpaid_pack_is_locked() -> None:
    store = seeded()
    pack = buy(store)
    balance = credits.member_balance(store, "M1", on="2026-04-02")
    assert balance["balance_cents"] == 0
    assert balance["locked_cents"] == 10000
    invoice = fee_invoice(store, 3000)
    with pytest.raises(ConflictError, match="spendable firing credit"):
        credits.redeem(
            store,
            ACTOR,
            member_ref="M1",
            invoice_id=invoice["id"],
            amount_cents=1000,
            on="2026-04-02",
        )
    pay_pack(store, pack)
    assert (
        credits.member_balance(store, "M1", on="2026-04-02")["balance_cents"] == 10000
    )


def test_redeem_fifo_by_expiry_and_mirrors_invoice() -> None:
    store = seeded()
    later = buy(store, code="LATER", valid_days=365)
    sooner = buy(store, code="SOONER", face_cents=4000, price_cents=4000, valid_days=60)
    pay_pack(store, later)
    pay_pack(store, sooner)
    invoice = fee_invoice(store, 6500)
    with pytest.raises(ConflictError, match="exceeds the invoice balance"):
        credits.redeem(
            store,
            ACTOR,
            member_ref="M1",
            invoice_id=invoice["id"],
            amount_cents=6501,
            on="2026-04-10",
        )
    result = credits.redeem(
        store,
        ACTOR,
        member_ref="M1",
        invoice_id=invoice["id"],
        amount_cents=6500,
        on="2026-04-10",
    )
    assert result["allocations"] == [
        {"pack_code": "SOONER", "amount_cents": 4000},
        {"pack_code": "LATER", "amount_cents": 2500},
    ]
    assert result["invoice"]["status"] == "paid"
    assert result["invoice"]["payments"][0]["method"] == "firing_credit"
    assert credits.get_pack(store, "SOONER")["status"] == "exhausted"
    assert result["balance"]["balance_cents"] == 7500


def test_redeem_guards_other_member_and_draft() -> None:
    store = seeded()
    pay_pack(store, buy(store))
    other = fee_invoice(store, 1000, member="M2")
    with pytest.raises(ConflictError, match="only pays its owner's"):
        credits.redeem(
            store,
            ACTOR,
            member_ref="M1",
            invoice_id=other["id"],
            amount_cents=500,
            on="2026-04-10",
        )
    draft = billing.create_invoice(store, ACTOR, member_ref="M1")
    with pytest.raises(TransitionError, match="credit pays issued"):
        credits.redeem(
            store,
            ACTOR,
            member_ref="M1",
            invoice_id=draft["id"],
            amount_cents=500,
            on="2026-04-10",
        )


def test_redeem_load_fees() -> None:
    store = seeded()
    seed_clay(store)
    seed_glaze(store)
    seed_kiln(store)
    seed_bisque_schedule(store)
    seed_drying_piece(store, code="P1")
    loads.add_load(store, ACTOR, code="L1", kiln_ref="K1", schedule_ref="BISQUE04")
    loads.add_piece(store, ACTOR, "L1", piece_ref="P1", shelf_no=1, on="2026-03-06")
    loads.mark_ready(store, ACTOR, "L1")
    with pytest.raises(TransitionError, match="invoice the fees first"):
        credits.redeem_load_fees(store, ACTOR, member_ref="M1", load_ref="L1")
    invoices = loads.invoice_fees(store, ACTOR, "L1")
    fee_total = invoices[0]["total_cents"]
    billing.issue_invoice(store, ACTOR, invoices[0]["id"], issued_on="2026-04-02")
    pay_pack(store, buy(store))
    result = credits.redeem_load_fees(
        store, ACTOR, member_ref="M1", load_ref="L1", on="2026-04-10"
    )
    assert result["redeemed_cents"] == fee_total
    assert result["invoice"]["status"] == "paid"
    assert result["load_code"] == "L1"


def test_expiry_sweep_and_expired_pack_locked() -> None:
    store = seeded()
    pack = buy(store, valid_days=30)
    pay_pack(store, pack)
    expiring = credits.expiring(store, on="2026-04-20", within_days=30)
    assert expiring[0]["days_left"] == 11
    # Past expiry it cannot be spent even before the sweep.
    invoice = fee_invoice(store, 1000)
    with pytest.raises(ConflictError, match="spendable"):
        credits.redeem(
            store,
            ACTOR,
            member_ref="M1",
            invoice_id=invoice["id"],
            amount_cents=1000,
            on="2026-05-05",
        )
    expired = credits.expire_packs(store, ACTOR, on="2026-05-05")
    assert expired[0]["status"] == "expired"
    assert expired[0]["expired_cents"] == 10000
    assert expired[0]["balance_cents"] == 0
    assert credits.expire_packs(store, ACTOR, on="2026-05-06") == []


def test_refund_on_membership_end_with_haircut() -> None:
    store = seeded()
    pay_pack(store, buy(store))
    assert credits.refund_split(10001, 100) == (9000, 1001)
    # Active member with a live membership cannot cash out.
    memberships.add_plan(store, ACTOR, code="STD", name="Standard", monthly_cents=5000)
    memberships.enrol(
        store, ACTOR, member_ref="M1", plan_ref="STD", starts_on="2026-04-01"
    )
    with pytest.raises(TransitionError, match="live membership"):
        credits.refund_member(store, ACTOR, "M1", on="2026-04-15")
    members.change_status(store, ACTOR, "M1", "leave")
    result = credits.refund_member(store, ACTOR, "M1", on="2026-04-15")
    assert result["refund_cents"] == 9000
    assert result["haircut_cents"] == 1000
    assert credits.get_pack(store, "PACK1")["status"] == "refunded"
    with pytest.raises(TransitionError, match="no unused"):
        credits.refund_member(store, ACTOR, "M1", on="2026-04-16")


def test_low_balance_and_summary() -> None:
    store = seeded()
    pay_pack(store, buy(store, face_cents=500, price_cents=500))
    low = credits.low_balance(store, threshold_cents=1000, on="2026-04-10")
    assert low[0]["member_code"] == "M1"
    assert low[0]["balance_cents"] == 500
    summary = credits.credit_summary(store, on="2026-04-10")
    assert summary["liability_cents"] == 500
    assert summary["face_sold_cents"] == 500
    assert summary["low_balance_members"] == 1


def test_cli_round_trip(tmp_path, capsys) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "studio.db")
    base = ["--db", db, "--actor", "front-desk"]
    assert main([*base, "init"]) == 0
    assert main([*base, "member", "add", "M1", "--name", "Maya"]) == 0
    assert (
        main(
            [
                *base,
                "credits",
                "buy",
                "PACK1",
                "--member",
                "M1",
                "--face",
                "100",
                "--price",
                "90",
                "--on",
                "2026-04-01",
            ]
        )
        == 0
    )
    # Pay the pack invoice (invoice 1), then a fee invoice (invoice 2).
    assert (
        main(
            [
                *base,
                "invoice",
                "pay",
                "1",
                "--amount",
                "90",
                "--method",
                "card",
            ]
        )
        == 0
    )
    assert main([*base, "invoice", "create", "M1"]) == 0
    assert (
        main(
            [
                *base,
                "invoice",
                "add-line",
                "2",
                "--description",
                "Firing fees",
                "--amount",
                "25",
            ]
        )
        == 0
    )
    assert main([*base, "invoice", "issue", "2"]) == 0
    assert (
        main(
            [
                *base,
                "credits",
                "redeem",
                "--member",
                "M1",
                "--invoice",
                "2",
                "--amount",
                "25",
                "--on",
                "2026-04-10",
            ]
        )
        == 0
    )
    capsys.readouterr()
    assert main(["--db", db, "credits", "balance", "--member", "M1"]) == 0
    assert "$75.00 spendable" in capsys.readouterr().out
    assert main(["--db", db, "credits", "show", "PACK1"]) == 0
    assert "redeem" in capsys.readouterr().out
    assert main(["--db", db, "--json", "credits", "summary"]) == 0
