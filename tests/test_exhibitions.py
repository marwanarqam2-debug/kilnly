"""Exhibitions: jury, capacity, promotion, fees and piece whereabouts."""

from __future__ import annotations

import pytest
from helpers import (
    ACTOR,
    make_store,
    seed_clay,
    seed_glaze,
    seed_glazed_piece,
    seed_member,
    seed_piece,
)

from kilnly import billing, exhibitions, pieces, sales
from kilnly.cli import main
from kilnly.errors import ConflictError, TransitionError, ValidationError
from kilnly.store import Store


def finished(store: Store, code: str, price_cents: int = 12000) -> dict:
    seed_glazed_piece(store, code=code)
    pieces.advance(store, ACTOR, code, "glaze-fire", on="2026-03-15")
    return pieces.advance(
        store, ACTOR, code, "finish", on="2026-03-16", price_cents=price_cents
    )


def seeded(capacity: int = 2, fee_cents: int = 2500) -> Store:
    store = make_store()
    seed_member(store)
    seed_clay(store)
    seed_glaze(store)
    exhibitions.add_exhibition(
        store,
        ACTOR,
        code="SPRING",
        name="Spring Show",
        starts_on="2026-05-01",
        ends_on="2026-05-10",
        entry_deadline="2026-04-15",
        entry_fee_cents=fee_cents,
        capacity=capacity,
    )
    return store


def enter(store: Store, piece: str, event: str = "SPRING") -> dict:
    return exhibitions.enter_piece(
        store, ACTOR, exhibition_ref=event, piece_ref=piece, on="2026-04-01"
    )


def test_jury_capacity_waitlist_and_promotion() -> None:
    store = seeded(capacity=1)
    for code in ("P1", "P2"):
        finished(store, code)
    first = enter(store, "P1")
    second = enter(store, "P2")
    accepted = exhibitions.decide_entry(
        store, ACTOR, first["id"], decision="accepted", on="2026-04-20"
    )
    assert accepted["status"] == "accepted"
    invoice = billing.get_invoice(store, accepted["fee_invoice_id"])
    assert invoice["total_cents"] == 2500
    assert invoice["status"] == "issued"
    # Full event: an accept decision waitlists instead of overfilling.
    waitlisted = exhibitions.decide_entry(
        store, ACTOR, second["id"], decision="accepted", on="2026-04-20"
    )
    assert waitlisted["status"] == "waitlisted"
    assert waitlisted["fee_invoice_id"] is None
    withdrawn = exhibitions.withdraw_entry(store, ACTOR, first["id"], on="2026-04-25")
    assert withdrawn["promoted_entry_id"] == second["id"]
    promoted = exhibitions.get_entry(store, second["id"])
    assert promoted["status"] == "accepted"
    assert promoted["fee_invoice_id"] is not None
    report = exhibitions.exhibition_report(store, "SPRING")
    assert report["fees_invoiced_cents"] == 5000
    assert report["capacity_used_tenths"] == 1000


def test_entry_rules_deadline_maker_and_state() -> None:
    store = seeded()
    seed_member(store, code="M2", name="Other Maker")
    finished(store, "P1")
    seed_piece(store, code="P9")
    with pytest.raises(TransitionError, match="only finished"):
        enter(store, "P9")
    with pytest.raises(ValidationError, match="only its maker"):
        exhibitions.enter_piece(
            store,
            ACTOR,
            exhibition_ref="SPRING",
            piece_ref="P1",
            member_ref="M2",
            on="2026-04-01",
        )
    with pytest.raises(TransitionError, match="entries for SPRING closed"):
        exhibitions.enter_piece(
            store,
            ACTOR,
            exhibition_ref="SPRING",
            piece_ref="P1",
            on="2026-04-16",
        )
    entry = enter(store, "P1")
    with pytest.raises(ConflictError, match="already entered"):
        enter(store, "P1")
    rejected = exhibitions.decide_entry(
        store, ACTOR, entry["id"], decision="rejected", note="off theme"
    )
    assert rejected["status"] == "rejected"
    with pytest.raises(TransitionError, match="already settled"):
        exhibitions.decide_entry(store, ACTOR, entry["id"], decision="accepted")
    with pytest.raises(ValidationError, match="deadline is after"):
        exhibitions.add_exhibition(
            store,
            ACTOR,
            code="BAD",
            name="Bad",
            starts_on="2026-06-01",
            ends_on="2026-06-02",
            entry_deadline="2026-06-05",
        )


def test_overlap_consignment_and_sale_guards() -> None:
    store = seeded()
    exhibitions.add_exhibition(
        store,
        ACTOR,
        code="MARKET",
        name="May Market",
        kind="market",
        starts_on="2026-05-05",
        ends_on="2026-05-06",
        entry_deadline="2026-04-20",
        capacity=10,
    )
    finished(store, "P1")
    finished(store, "P2")
    entry = enter(store, "P1")
    exhibitions.decide_entry(store, ACTOR, entry["id"], decision="accepted")
    # Accepted into SPRING (1-10 May): cannot enter overlapping MARKET.
    with pytest.raises(ConflictError, match="already accepted at SPRING"):
        exhibitions.enter_piece(
            store,
            ACTOR,
            exhibition_ref="MARKET",
            piece_ref="P1",
            on="2026-04-10",
        )
    # Nor sold or consigned from the studio while promised.
    sales.add_venue(store, ACTOR, code="GAL", name="Gallery")
    with pytest.raises(ConflictError, match="cannot be sold"):
        sales.record_sale(store, ACTOR, piece_ref="P1", buyer="Ana")
    with pytest.raises(ConflictError, match="cannot be consigned"):
        sales.consign_piece(store, ACTOR, piece_ref="P1", venue_ref="GAL")
    # Consigned ware cannot be entered either.
    sales.consign_piece(store, ACTOR, piece_ref="P2", venue_ref="GAL")
    with pytest.raises(ConflictError, match="out on consignment"):
        enter(store, "P2")


def test_check_in_out_awards_and_close() -> None:
    store = seeded()
    finished(store, "P1")
    entry = enter(store, "P1")
    with pytest.raises(TransitionError, match="only an accepted"):
        exhibitions.check_in(store, ACTOR, entry["id"], on="2026-05-01")
    exhibitions.decide_entry(store, ACTOR, entry["id"], decision="accepted")
    with pytest.raises(TransitionError, match="outside it"):
        exhibitions.check_in(store, ACTOR, entry["id"], on="2026-04-30")
    checked = exhibitions.check_in(store, ACTOR, entry["id"], on="2026-05-01")
    assert checked["status"] == "checked_in"
    with pytest.raises(TransitionError, match="still checked in"):
        exhibitions.close_exhibition(store, ACTOR, "SPRING")
    awarded = exhibitions.award_entry(store, ACTOR, entry["id"], award="Best in show")
    assert awarded["award"] == "Best in show"
    with pytest.raises(TransitionError, match="already holds"):
        exhibitions.award_entry(store, ACTOR, entry["id"], award="Second")
    exhibitions.check_out(store, ACTOR, entry["id"], on="2026-05-10")
    closed = exhibitions.close_exhibition(store, ACTOR, "SPRING")
    assert closed["status"] == "closed"
    report = exhibitions.exhibition_report(store, "SPRING")
    assert report["awards"][0]["award"] == "Best in show"
    assert report["acceptance_rate_tenths"] == 1000
    # After check-out the piece can sell again.
    sale = sales.record_sale(store, ACTOR, piece_ref="P1", buyer="Ana", on="2026-05-12")
    assert sale["paid_cents"] == 12000


def test_exhibition_cli_round_trip(tmp_path, capsys) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "studio.db")
    base = ["--db", db, "--actor", "front-desk"]
    assert main(base + ["init"]) == 0
    assert (
        main(
            base
            + [
                "exhibition",
                "add",
                "SPRING",
                "--name",
                "Spring Show",
                "--starts",
                "2026-05-01",
                "--ends",
                "2026-05-10",
                "--deadline",
                "2026-04-15",
                "--fee",
                "25.00",
                "--capacity",
                "20",
            ]
        )
        == 0
    )
    assert main(["--db", db, "exhibition", "list"]) == 0
    assert "0/20 accepted" in capsys.readouterr().out
    assert main(["--db", db, "exhibition", "report", "SPRING"]) == 0
    assert "fees invoiced $0.00" in capsys.readouterr().out
    assert main(["--db", db, "entry", "list"]) == 0
    assert "no entries" in capsys.readouterr().out
