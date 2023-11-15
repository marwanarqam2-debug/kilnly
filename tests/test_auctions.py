"""Auctions: proxy bidding, reserve, buy-now, settlement, default."""

from __future__ import annotations

import pytest
from helpers import (
    ACTOR,
    make_store,
    seed_clay,
    seed_drying_piece,
    seed_glaze,
    seed_glazed_piece,
    seed_member,
)

from kilnly import auctions, billing, pieces
from kilnly.cli import main
from kilnly.errors import ConflictError, TransitionError, ValidationError
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store, "M1", name="Maya")
    seed_member(store, "M2", name="Omar")
    seed_member(store, "M3", name="Lena")
    seed_clay(store)
    seed_glaze(store)
    return store


def finished(store: Store, code: str = "P1", member: str = "M1") -> dict:
    seed_glazed_piece(store, code=code, member_ref=member)
    pieces.advance(store, ACTOR, code, "glaze-fire", on="2026-03-14")
    return pieces.advance(
        store, ACTOR, code, "finish", on="2026-03-16", price_cents=8000
    )


def listed(store: Store, code: str = "AU1", piece: str = "P1", **kw: object) -> dict:
    fields: dict = {
        "start_cents": 1000,
        "reserve_cents": 5000,
        "buy_now_cents": 20000,
        "starts_on": "2026-04-01",
        "ends_on": "2026-04-08",
    }
    fields.update(kw)
    return auctions.create_auction(store, ACTOR, code=code, piece_ref=piece, **fields)


def test_listing_rules() -> None:
    store = seeded()
    seed_drying_piece(store, code="P1")
    with pytest.raises(TransitionError, match="only finished"):
        listed(store)
    finished(store, code="P2")
    with pytest.raises(ValidationError, match="reserve must be at least"):
        listed(store, piece="P2", reserve_cents=500)
    with pytest.raises(ValidationError, match="buy-now must exceed"):
        listed(store, piece="P2", buy_now_cents=5000)
    auction = listed(store, piece="P2")
    assert auction["status"] == "live"
    with pytest.raises(ConflictError, match="already in auction"):
        listed(store, code="AU2", piece="P2")


def test_proxy_bidding_and_reserve_jump() -> None:
    store = seeded()
    finished(store)
    listed(store)
    with pytest.raises(ConflictError, match="cannot bid on their own"):
        auctions.place_bid(
            store,
            ACTOR,
            "AU1",
            bidder_ref="M1",
            max_cents=9000,
            on="2026-04-02",
        )
    with pytest.raises(ValidationError, match="at least 1000"):
        auctions.place_bid(
            store,
            ACTOR,
            "AU1",
            bidder_ref="M2",
            max_cents=900,
            on="2026-04-02",
        )
    auction = auctions.place_bid(
        store, ACTOR, "AU1", bidder_ref="M2", max_cents=3000, on="2026-04-02"
    )
    # Lone bidder pays the start price, not their maximum.
    assert auction["current_price_cents"] == 1000
    assert auction["leader_code"] == "M2"
    assert not auction["reserve_met"]
    auction = auctions.place_bid(
        store, ACTOR, "AU1", bidder_ref="M3", max_cents=2500, on="2026-04-03"
    )
    # Runner-up maximum plus one increment, capped at leader maximum.
    assert auction["current_price_cents"] == 2750
    assert auction["leader_code"] == "M2"
    auction = auctions.place_bid(
        store, ACTOR, "AU1", bidder_ref="M3", max_cents=6000, on="2026-04-04"
    )
    # Leader maximum reaches the reserve: price jumps to the reserve.
    assert auction["current_price_cents"] == 5000
    assert auction["leader_code"] == "M3"
    assert auction["reserve_met"]
    # The leader raising their own maximum does not move the price.
    auction = auctions.place_bid(
        store, ACTOR, "AU1", bidder_ref="M3", max_cents=7000, on="2026-04-05"
    )
    assert auction["current_price_cents"] == 5000


def test_close_settle_and_commission() -> None:
    store = seeded()
    finished(store)
    listed(store)
    auctions.place_bid(
        store, ACTOR, "AU1", bidder_ref="M2", max_cents=6000, on="2026-04-02"
    )
    with pytest.raises(TransitionError, match="runs until"):
        auctions.close_auction(store, ACTOR, "AU1", on="2026-04-08")
    auction = auctions.close_auction(store, ACTOR, "AU1", on="2026-04-09")
    assert auction["status"] == "sold_pending"
    assert auction["hammer_cents"] == 5000
    with pytest.raises(TransitionError, match="waits for payment"):
        auctions.settle_auction(store, ACTOR, "AU1", on="2026-04-10")
    billing.record_payment(
        store,
        ACTOR,
        int(auction["invoice_id"]),
        amount_cents=5000,
        method="card",
        paid_on="2026-04-10",
    )
    auction = auctions.settle_auction(store, ACTOR, "AU1", on="2026-04-10")
    assert auction["status"] == "settled"
    assert auction["commission_cents"] == 500
    assert auction["seller_net_cents"] == 4500
    piece = pieces.get_piece(store, "P1")
    assert piece["status"] == "sold"
    assert piece["sold_price_cents"] == 5000
    assert piece["buyer"] == "M2"
    summary = auctions.auction_summary(store, on="2026-04-11")
    assert summary["hammer_total_cents"] == 5000
    assert summary["sell_through_tenths"] == 1000


def test_unsold_under_reserve_and_cancel() -> None:
    store = seeded()
    finished(store)
    finished(store, code="P2", member="M2")
    listed(store)
    listed(store, code="AU2", piece="P2")
    auctions.place_bid(
        store, ACTOR, "AU1", bidder_ref="M2", max_cents=3000, on="2026-04-02"
    )
    with pytest.raises(TransitionError, match="bidding has started"):
        auctions.cancel_auction(store, ACTOR, "AU1", on="2026-04-03")
    auction = auctions.close_auction(store, ACTOR, "AU1", on="2026-04-09")
    assert auction["status"] == "unsold"
    assert pieces.get_piece(store, "P1")["status"] == "finished"
    auction = auctions.cancel_auction(store, ACTOR, "AU2", on="2026-04-03")
    assert auction["status"] == "cancelled"


def test_buy_now_and_anti_sniping() -> None:
    store = seeded()
    finished(store)
    listed(store)
    auction = auctions.place_bid(
        store, ACTOR, "AU1", bidder_ref="M2", max_cents=3000, on="2026-04-08"
    )
    assert auction["ends_on"] == "2026-04-09"
    assert auction["extensions"] == 1
    auction = auctions.place_bid(
        store, ACTOR, "AU1", bidder_ref="M3", max_cents=25000, on="2026-04-09"
    )
    assert auction["status"] == "sold_pending"
    assert auction["hammer_cents"] == 20000  # buy-now, not the maximum


def test_default_and_second_chance() -> None:
    store = seeded()
    finished(store)
    listed(store, reserve_cents=2500, buy_now_cents=0)
    auctions.place_bid(
        store, ACTOR, "AU1", bidder_ref="M2", max_cents=3000, on="2026-04-02"
    )
    auctions.place_bid(
        store, ACTOR, "AU1", bidder_ref="M3", max_cents=6000, on="2026-04-03"
    )
    auction = auctions.close_auction(store, ACTOR, "AU1", on="2026-04-09")
    assert auction["hammer_cents"] == 3250
    with pytest.raises(TransitionError, match="days to pay"):
        auctions.default_auction(store, ACTOR, "AU1", on="2026-04-20")
    auction = auctions.default_auction(store, ACTOR, "AU1", on="2026-04-23")
    assert auction["status"] == "defaulted"
    auction = auctions.second_chance(store, ACTOR, "AU1", on="2026-04-24")
    assert auction["status"] == "second_chance_pending"
    assert auction["hammer_cents"] == 3000  # runner-up maximum
    billing.record_payment(
        store,
        ACTOR,
        int(auction["second_chance_invoice_id"]),
        amount_cents=3000,
        method="card",
        paid_on="2026-04-25",
    )
    auction = auctions.settle_auction(store, ACTOR, "AU1", on="2026-04-25")
    assert auction["status"] == "settled"
    assert pieces.get_piece(store, "P1")["buyer"] == "M2"


def test_increment_ladder() -> None:
    assert auctions.min_increment(500) == 100
    assert auctions.min_increment(1000) == 250
    assert auctions.min_increment(4999) == 250
    assert auctions.min_increment(5000) == 500
    assert auctions.min_increment(20000) == 1000


def test_cli_lifecycle(tmp_path: object, capsys: pytest.CaptureFixture[str]) -> None:
    db = str(tmp_path / "kilnly.db")  # type: ignore[operator]
    store = Store(db)
    seed_member(store, "M1", name="Maya")
    seed_member(store, "M2", name="Omar")
    seed_clay(store)
    seed_glaze(store)
    finished(store)
    store.close()
    base = ["--db", db, "--actor", "tester"]
    assert (
        main(
            base
            + [
                "auction",
                "create",
                "AU1",
                "--piece",
                "P1",
                "--start",
                "10",
                "--reserve",
                "50",
                "--starts",
                "2026-04-01",
                "--ends",
                "2026-04-08",
            ]
        )
        == 0
    )
    assert (
        main(
            base
            + [
                "auction",
                "bid",
                "AU1",
                "--bidder",
                "M2",
                "--max",
                "60",
                "--on",
                "2026-04-02",
            ]
        )
        == 0
    )
    assert "price $50.00" in capsys.readouterr().out
    assert main(base + ["auction", "show", "AU1"]) == 0
    assert main(base + ["auction", "list", "--status", "live"]) == 0
    assert main(base + ["auction", "summary", "--on", "2026-04-07"]) == 0
    assert "ending soon: AU1" in capsys.readouterr().out
    assert main(base + ["--json", "auction", "show", "AU1"]) == 0
