"""Wholesale tests: tiers, reservation locks, terms, returns."""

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

from kilnly import grading, pieces, sales, ware_sets, wholesale
from kilnly.cli import main
from kilnly.errors import (
    ConflictError,
    NotFoundError,
    TransitionError,
    ValidationError,
)
from kilnly.store import Store


def finished(
    store: Store, code: str, *, price_cents: int = 3000, form: str = "mug"
) -> dict:
    seed_glazed_piece(store, code=code, form=form)
    pieces.advance(store, ACTOR, code, "glaze-fire", on="2026-03-15")
    return pieces.advance(
        store, ACTOR, code, "finish", on="2026-03-16", price_cents=price_cents
    )


def seeded(min_pieces: int = 12, **account: object) -> Store:
    store = make_store()
    seed_member(store)
    seed_clay(store)
    seed_glaze(store)
    fields: dict = {
        "name": "Corner Cafe",
        "kind": "cafe",
        "base_discount": 20.0,
        "terms_days": 30,
        "min_pieces": min_pieces,
        "opened_on": "2026-01-05",
    }
    fields.update(account)
    wholesale.add_account(store, ACTOR, code="CAFE", **fields)
    return store


def draft_with(store: Store, count: int, *, price: int = 3000) -> dict:
    wholesale.create_order(
        store, ACTOR, code="WS1", account_ref="CAFE", placed_on="2026-03-17"
    )
    for index in range(count):
        finished(store, f"P{index}", price_cents=price)
        wholesale.add_piece(store, ACTOR, "WS1", piece_ref=f"P{index}")
    return wholesale.get_order(store, "WS1")


def test_discount_tiers_and_allocation() -> None:
    assert wholesale.discount_tenths(200, 10000, 5) == 200
    assert wholesale.discount_tenths(200, 50000, 5) == 300
    assert wholesale.discount_tenths(200, 10000, 24) == 300
    assert wholesale.discount_tenths(200, 150000, 5) == 400
    assert wholesale.discount_tenths(450, 10000, 5) == 450
    assert wholesale.discount_tenths(600, 999999, 500) == 500 + 100
    nets = wholesale.allocate_net([3333, 3333, 3334], 300)
    assert sum(nets) == 7000
    assert wholesale.allocate_net([], 300) == []
    assert wholesale.allocate_net([0, 0], 300) == [0, 0]


def test_order_lifecycle_terms_and_payment() -> None:
    store = seeded()
    order = draft_with(store, 24)
    # 24 x $30 = $720 gross; the 24-piece tier gives 30% off.
    assert order["gross_cents"] == 72000
    assert order["effective_discount_tenths"] == 300
    assert order["total_cents"] == 50400
    order = wholesale.confirm_order(store, ACTOR, "WS1", on="2026-03-18")
    assert order["status"] == "confirmed"
    assert order["discount_tenths"] == 300
    # Reserved ware cannot sell retail, consign or join a set.
    sales.add_venue(store, ACTOR, code="GAL", name="Gallery", commission=40.0)
    with pytest.raises(ConflictError, match="reserved for wholesale"):
        sales.record_sale(store, ACTOR, piece_ref="P0", buyer="Walk-in")
    with pytest.raises(ConflictError, match="reserved for wholesale"):
        sales.consign_piece(store, ACTOR, piece_ref="P0", venue_ref="GAL")
    ware_sets.create_set(
        store,
        ACTOR,
        code="SET1",
        name="Mugs",
        member_ref="M1",
        targets=["mug:2"],
        on="2026-03-18",
    )
    with pytest.raises(ConflictError, match="reserved for wholesale"):
        ware_sets.add_piece(store, ACTOR, "SET1", piece_ref="P0")
    fulfilled = wholesale.fulfil_order(store, ACTOR, "WS1", on="2026-03-20")
    assert fulfilled["status"] == "fulfilled"
    invoice = fulfilled["invoice"]
    assert invoice["code"] == "WS1-INV"
    assert invoice["total_cents"] == 50400
    assert invoice["due_on"] == "2026-04-19"
    assert pieces.get_piece(store, "P0")["status"] == "sold"
    assert pieces.get_piece(store, "P0")["sold_price_cents"] == 2100
    assert pieces.get_piece(store, "P0")["buyer"] == "Corner Cafe"
    with pytest.raises(ConflictError, match="exceeds the balance"):
        wholesale.record_payment(
            store, ACTOR, "WS1-INV", amount_cents=50401, on="2026-03-25"
        )
    paid = wholesale.record_payment(
        store, ACTOR, "WS1-INV", amount_cents=20000, on="2026-03-25"
    )
    assert paid["status"] == "part_paid"
    assert paid["balance_cents"] == 30400
    overdue = wholesale.overdue_invoices(store, on="2026-04-25")
    assert overdue[0]["days_overdue"] == 6
    statement = wholesale.statement(store, "CAFE", on="2026-04-25")
    assert statement["balance_cents"] == 30400
    assert statement["overdue_cents"] == 30400
    paid = wholesale.record_payment(
        store, ACTOR, "WS1-INV", amount_cents=30400, on="2026-04-26"
    )
    assert paid["status"] == "paid"
    with pytest.raises(TransitionError, match="no balance"):
        wholesale.record_payment(
            store, ACTOR, "WS1-INV", amount_cents=1, on="2026-04-27"
        )
    makers = wholesale.maker_payouts(store)
    assert makers[0]["retained_cents"] == 50400
    assert makers[0]["payout_cents"] == 50400 - 5040
    summary = wholesale.wholesale_summary(store, on="2026-04-27")
    assert summary["net_cents"] == 50400
    assert summary["balance_cents"] == 0


def test_minimums_credit_limit_and_hold() -> None:
    store = seeded(min_pieces=12, min_order_cents=50000, credit_limit_cents=10000)
    draft_with(store, 5)
    with pytest.raises(TransitionError, match="at least 12"):
        wholesale.confirm_order(store, ACTOR, "WS1")
    for index in range(5, 12):
        finished(store, f"P{index}")
        wholesale.add_piece(store, ACTOR, "WS1", piece_ref=f"P{index}")
    # 12 x $30 = $360 gross, under the $500 minimum.
    with pytest.raises(TransitionError, match="minimum is 50000"):
        wholesale.confirm_order(store, ACTOR, "WS1")
    for index in range(12, 24):
        finished(store, f"P{index}", price_cents=5000)
        wholesale.add_piece(store, ACTOR, "WS1", piece_ref=f"P{index}")
    # Gross now $960, net at 30% tier $672 > $100 credit limit.
    with pytest.raises(ConflictError, match="credit limit"):
        wholesale.confirm_order(store, ACTOR, "WS1")
    wholesale.change_account_status(store, ACTOR, "CAFE", "hold")
    with pytest.raises(TransitionError, match="on_hold"):
        wholesale.confirm_order(store, ACTOR, "WS1")
    wholesale.change_account_status(store, ACTOR, "CAFE", "reactivate")
    cancelled = wholesale.cancel_order(
        store, ACTOR, "WS1", note="cafe changed its mind"
    )
    assert cancelled["status"] == "cancelled"
    # Cancellation releases the ware for retail.
    sale = sales.record_sale(store, ACTOR, piece_ref="P0", buyer="Walk-in")
    assert sale["paid_cents"] == 3000
    with pytest.raises(ValidationError, match="needs a note"):
        wholesale.cancel_order(store, ACTOR, "WS1")


def test_piece_eligibility_locks_and_grading() -> None:
    store = seeded(min_pieces=2)
    wholesale.create_order(store, ACTOR, code="WS1", account_ref="CAFE")
    seed_glazed_piece(store, code="GREEN")
    with pytest.raises(TransitionError, match="only finished"):
        wholesale.add_piece(store, ACTOR, "WS1", piece_ref="GREEN")
    finished(store, "CONS")
    sales.add_venue(store, ACTOR, code="GAL", name="Gallery", commission=40.0)
    sales.consign_piece(store, ACTOR, piece_ref="CONS", venue_ref="GAL")
    with pytest.raises(ConflictError, match="consignment"):
        wholesale.add_piece(store, ACTOR, "WS1", piece_ref="CONS")
    finished(store, "SETP", form="plate", price_cents=6000)
    finished(store, "SETQ", form="plate", price_cents=6000)
    ware_sets.create_set(
        store,
        ACTOR,
        code="SET1",
        name="Plates",
        member_ref="M1",
        targets=["plate:2"],
    )
    ware_sets.add_piece(store, ACTOR, "SET1", piece_ref="SETP")
    with pytest.raises(ConflictError, match="live set"):
        wholesale.add_piece(store, ACTOR, "WS1", piece_ref="SETP")
    # A graded reject cannot go wholesale; a second joins at its
    # marked-down shelf price.
    finished(store, "REJ", price_cents=4000)
    grading.inspect_piece(
        store,
        ACTOR,
        code="Q1",
        piece_ref="REJ",
        flaws=[{"kind": "dunting", "severity": "major", "location": "whole"}],
        on="2026-03-17",
    )
    with pytest.raises(ConflictError, match="reject"):
        wholesale.add_piece(store, ACTOR, "WS1", piece_ref="REJ")
    finished(store, "SEC", price_cents=4000)
    grading.inspect_piece(
        store,
        ACTOR,
        code="Q2",
        piece_ref="SEC",
        flaws=[{"kind": "crawling", "severity": "moderate", "location": "outside"}],
        on="2026-03-17",
    )
    assert pieces.get_piece(store, "SEC")["price_cents"] == 3000
    order = wholesale.add_piece(store, ACTOR, "WS1", piece_ref="SEC")
    assert order["items"][0]["list_cents"] == 3000
    with pytest.raises(ConflictError, match="already on order"):
        wholesale.add_piece(store, ACTOR, "WS1", piece_ref="SEC")
    wholesale.create_order(store, ACTOR, code="WS2", account_ref="CAFE")
    with pytest.raises(ConflictError, match="already promised"):
        wholesale.add_piece(store, ACTOR, "WS2", piece_ref="SEC")
    order = wholesale.remove_piece(store, ACTOR, "WS1", piece_ref="SEC")
    assert order["piece_count"] == 0
    with pytest.raises(NotFoundError, match="not on order"):
        wholesale.remove_piece(store, ACTOR, "WS1", piece_ref="SEC")
    # Unpriced ware has nothing to discount from.
    finished(store, "FREE", price_cents=0)
    with pytest.raises(ValidationError, match="no shelf price"):
        wholesale.add_piece(store, ACTOR, "WS1", piece_ref="FREE")


def test_returns_credit_and_restock() -> None:
    store = seeded(min_pieces=2)
    draft_with(store, 4)
    wholesale.confirm_order(store, ACTOR, "WS1", on="2026-03-18")
    wholesale.fulfil_order(store, ACTOR, "WS1", on="2026-03-20")
    # 4 x $30 at base 20% = $96 net, $24 a mug.
    wholesale.record_payment(
        store, ACTOR, "WS1-INV", amount_cents=9600, on="2026-03-25"
    )
    with pytest.raises(ValidationError, match="needs a note"):
        wholesale.return_piece(store, ACTOR, "WS1", piece_ref="P0", on="2026-04-01")
    order = wholesale.return_piece(
        store,
        ACTOR,
        "WS1",
        piece_ref="P0",
        condition="saleable",
        on="2026-04-01",
        note="did not move",
    )
    assert order["status"] == "partially_returned"
    assert order["credit_cents"] == 2400
    assert pieces.get_piece(store, "P0")["status"] == "finished"
    invoice = wholesale.get_invoice(store, "WS1-INV")
    assert invoice["credit_cents"] == 2400
    assert invoice["balance_cents"] == -2400
    statement = wholesale.statement(store, "CAFE", on="2026-04-02")
    assert statement["credit_owed_cents"] == 2400
    order = wholesale.return_piece(
        store,
        ACTOR,
        "WS1",
        piece_ref="P1",
        condition="damaged",
        on="2026-04-02",
        note="chipped rim in the cafe",
    )
    assert order["credit_cents"] == 2400 + 1200
    assert pieces.get_piece(store, "P1")["status"] == "broken"
    # Retained net is now two mugs plus half of the damaged one.
    makers = wholesale.maker_payouts(store)
    assert makers[0]["retained_cents"] == 2400 * 2 + 1200
    with pytest.raises(TransitionError, match="returns close"):
        wholesale.return_piece(
            store,
            ACTOR,
            "WS1",
            piece_ref="P2",
            on="2026-06-01",
            note="too late",
        )
    with pytest.raises(NotFoundError, match="not fulfilled ware"):
        wholesale.return_piece(
            store,
            ACTOR,
            "WS1",
            piece_ref="P0",
            on="2026-04-03",
            note="again",
        )


def test_account_validation_and_close() -> None:
    store = seeded(min_pieces=2)
    with pytest.raises(ConflictError, match="already exists"):
        wholesale.add_account(store, ACTOR, code="CAFE", name="Copy")
    with pytest.raises(ValidationError, match="base discount"):
        wholesale.add_account(store, ACTOR, code="X1", name="X", base_discount=70.0)
    with pytest.raises(ValidationError, match="terms days"):
        wholesale.add_account(store, ACTOR, code="X1", name="X", terms_days=120)
    with pytest.raises(NotFoundError):
        wholesale.get_account(store, "NOPE")
    with pytest.raises(NotFoundError):
        wholesale.get_order(store, "NOPE")
    draft_with(store, 2)
    with pytest.raises(TransitionError, match="open orders"):
        wholesale.change_account_status(store, ACTOR, "CAFE", "close")
    wholesale.confirm_order(store, ACTOR, "WS1", on="2026-03-18")
    with pytest.raises(TransitionError, match="only a draft sheds"):
        wholesale.remove_piece(store, ACTOR, "WS1", piece_ref="P0")
    wholesale.fulfil_order(store, ACTOR, "WS1", on="2026-03-20")
    with pytest.raises(TransitionError, match="still has a balance"):
        wholesale.change_account_status(store, ACTOR, "CAFE", "close")
    invoice = wholesale.list_invoices(store, account_ref="CAFE")[0]
    wholesale.record_payment(
        store, ACTOR, invoice["code"], amount_cents=invoice["balance_cents"]
    )
    closed = wholesale.change_account_status(store, ACTOR, "CAFE", "close")
    assert closed["status"] == "closed"
    with pytest.raises(TransitionError, match="closed"):
        wholesale.create_order(store, ACTOR, code="WS9", account_ref="CAFE")
    assert len(wholesale.list_accounts(store, kind="cafe")) == 1
    assert len(wholesale.list_orders(store, status="fulfilled")) == 1


def test_wholesale_cli(tmp_path, capsys) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "studio.db")
    base = ["--db", db, "--actor", "desk"]
    assert main([*base, "init"]) == 0
    assert (
        main(
            [
                *base,
                "wholesale",
                "account-add",
                "CAFE",
                "--name",
                "Corner Cafe",
                "--kind",
                "cafe",
                "--min-pieces",
                "2",
                "--credit-limit",
                "1000.00",
            ]
        )
        == 0
    )
    assert main([*base, "wholesale", "account-list"]) == 0
    assert (
        main(
            [
                *base,
                "wholesale",
                "order-create",
                "WS1",
                "--account",
                "CAFE",
                "--on",
                "2026-03-17",
            ]
        )
        == 0
    )
    assert main([*base, "wholesale", "order-list"]) == 0
    assert main([*base, "wholesale", "statement", "CAFE"]) == 0
    assert main([*base, "wholesale", "summary"]) == 0
    assert main([*base, "wholesale", "makers"]) == 0
    assert main([*base, "wholesale", "overdue"]) == 0
    out = capsys.readouterr().out
    assert "Corner Cafe" in out
    assert main(["--db", db, "wholesale", "account-show", "CAFE"]) == 0
    assert main(["--db", db, "wholesale", "order-show", "WS1"]) == 0
