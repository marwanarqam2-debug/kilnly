"""Shelf rentals: overlap, pro-rata fees, stored ware, reports."""

from __future__ import annotations

import pytest
from helpers import ACTOR, make_store, seed_clay, seed_member, seed_piece

from kilnly import members, shelves
from kilnly.cli import main
from kilnly.errors import ConflictError, NotFoundError, TransitionError, ValidationError
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store)
    seed_member(store, "M2", name="Omar Clay")
    seed_clay(store)
    shelves.add_shelf(
        store,
        ACTOR,
        code="A1",
        location="north wall",
        size="standard",
        capacity_pieces=2,
        monthly_rate_cents=3000,
    )
    shelves.add_shelf(
        store,
        ACTOR,
        code="A2",
        size="small",
        capacity_pieces=5,
        monthly_rate_cents=1500,
    )
    return store


def rent(store: Store, **overrides: object) -> dict:
    fields: dict = {
        "shelf_ref": "A1",
        "member_ref": "M1",
        "starts_on": "2026-03-01",
        "ends_on": "2026-03-31",
    }
    fields.update(overrides)
    return shelves.add_rental(store, ACTOR, **fields)


def test_fee_is_prorated_by_day() -> None:
    assert shelves.rental_fee_cents(30, 3000) == 3000
    assert shelves.rental_fee_cents(15, 3000) == 1500
    assert shelves.rental_fee_cents(1, 3000) == 100
    assert shelves.rental_fee_cents(7, 1000) == 234  # rounds up
    with pytest.raises(ValidationError):
        shelves.rental_fee_cents(0, 3000)
    with pytest.raises(ValidationError):
        shelves.rental_fee_cents(5, -1)


def test_rental_snapshots_rate_and_fee() -> None:
    store = seeded()
    rental = rent(store)
    assert rental["days"] == 30
    assert rental["fee_cents"] == 3000
    assert rental["shelf_code"] == "A1"
    assert rental["member_code"] == "M1"
    assert rental["stored_count"] == 0
    assert shelves.get_shelf(store, "A1")["live_rentals"] == 1


def test_overlap_refused_but_contiguous_allowed() -> None:
    store = seeded()
    rent(store)
    with pytest.raises(ConflictError, match="already rented"):
        rent(store, member_ref="M2", starts_on="2026-03-15", ends_on="2026-04-15")
    nxt = rent(store, member_ref="M2", starts_on="2026-03-31", ends_on="2026-04-30")
    assert nxt["member_code"] == "M2"
    before = rent(store, starts_on="2026-02-01", ends_on="2026-03-01")
    assert before["days"] == 28


def test_rental_validation() -> None:
    store = seeded()
    with pytest.raises(ValidationError, match="after its start"):
        rent(store, ends_on="2026-03-01")
    with pytest.raises(ValidationError, match="at most"):
        rent(store, ends_on="2027-04-01")
    with pytest.raises(NotFoundError):
        rent(store, shelf_ref="ZZ")
    members.change_status(store, ACTOR, "M2", "suspend")
    with pytest.raises(TransitionError, match="not active"):
        rent(store, member_ref="M2", shelf_ref="A2")


def test_shelf_status_blocks_renting_and_removal() -> None:
    store = seeded()
    shelves.change_shelf_status(store, ACTOR, "A2", "maintenance")
    with pytest.raises(TransitionError, match="cannot be rented"):
        rent(store, shelf_ref="A2")
    shelves.change_shelf_status(store, ACTOR, "A2", "activate")
    rent(store, shelf_ref="A2")
    with pytest.raises(TransitionError, match="live rental"):
        shelves.change_shelf_status(store, ACTOR, "A2", "retire")
    with pytest.raises(TransitionError, match="unknown shelf action"):
        shelves.change_shelf_status(store, ACTOR, "A2", "explode")


def test_member_rental_limit() -> None:
    store = seeded()
    for index in range(3, 7):
        shelves.add_shelf(store, ACTOR, code=f"B{index}", monthly_rate_cents=100)
    rent(store)
    for code in ("A2", "B3", "B4"):
        rent(store, shelf_ref=code)
    with pytest.raises(ConflictError, match="studio limit"):
        rent(store, shelf_ref="B5")


def test_store_and_remove_pieces() -> None:
    store = seeded()
    rental = rent(store)
    seed_piece(store, "P1")
    seed_piece(store, "P2")
    seed_piece(store, "P3")
    seed_piece(store, "PX", member_ref="M2")
    stored = shelves.store_piece(
        store, ACTOR, rental["id"], piece_ref="P1", on="2026-03-02"
    )
    assert stored["stored_count"] == 1
    with pytest.raises(ConflictError, match="belongs to"):
        shelves.store_piece(store, ACTOR, rental["id"], piece_ref="PX", on="2026-03-02")
    with pytest.raises(ConflictError, match="already stored"):
        shelves.store_piece(store, ACTOR, rental["id"], piece_ref="P1", on="2026-03-03")
    shelves.store_piece(store, ACTOR, rental["id"], piece_ref="P2", on="2026-03-02")
    with pytest.raises(ConflictError, match="is full"):
        shelves.store_piece(store, ACTOR, rental["id"], piece_ref="P3", on="2026-03-02")
    with pytest.raises(TransitionError, match="outside it"):
        shelves.store_piece(store, ACTOR, rental["id"], piece_ref="P3", on="2026-04-05")
    removed = shelves.remove_piece(
        store, ACTOR, rental["id"], piece_ref="P1", on="2026-03-10"
    )
    assert removed["stored_count"] == 1
    with pytest.raises(NotFoundError, match="not stored"):
        shelves.remove_piece(
            store, ACTOR, rental["id"], piece_ref="P1", on="2026-03-11"
        )
    with pytest.raises(ValidationError, match="before"):
        shelves.remove_piece(
            store, ACTOR, rental["id"], piece_ref="P2", on="2026-03-01"
        )


def test_terminal_piece_cannot_be_stored() -> None:
    from kilnly import pieces

    store = seeded()
    rental = rent(store)
    seed_piece(store, "P1")
    pieces.advance(store, ACTOR, "P1", "break", on="2026-03-02")
    with pytest.raises(TransitionError, match="does not belong"):
        shelves.store_piece(store, ACTOR, rental["id"], piece_ref="P1", on="2026-03-03")


def test_end_rental_refund_and_stored_block() -> None:
    store = seeded()
    rental = rent(store)
    seed_piece(store, "P1")
    shelves.store_piece(store, ACTOR, rental["id"], piece_ref="P1", on="2026-03-02")
    with pytest.raises(ConflictError, match="still stored"):
        shelves.end_rental(store, ACTOR, rental["id"], on="2026-03-16")
    shelves.remove_piece(store, ACTOR, rental["id"], piece_ref="P1", on="2026-03-15")
    ended = shelves.end_rental(store, ACTOR, rental["id"], on="2026-03-16")
    assert ended["status"] == "ended"
    assert ended["refund_cents"] == 1500  # 15 unused days at $30/month
    with pytest.raises(TransitionError, match="cannot end"):
        shelves.end_rental(store, ACTOR, rental["id"], on="2026-03-17")


def test_end_before_start_and_cancel_rules() -> None:
    store = seeded()
    rental = rent(store, starts_on="2026-05-01", ends_on="2026-05-31")
    with pytest.raises(TransitionError, match="cancel it instead"):
        shelves.end_rental(store, ACTOR, rental["id"], on="2026-04-01")
    cancelled = shelves.cancel_rental(store, ACTOR, rental["id"], on="2026-04-01")
    assert cancelled["status"] == "cancelled"
    with pytest.raises(TransitionError, match="not charged"):
        shelves.invoice_rental(store, ACTOR, rental["id"])
    started = rent(store)
    with pytest.raises(TransitionError, match="already started"):
        shelves.cancel_rental(store, ACTOR, started["id"], on="2026-03-02")


def test_invoice_rental_once() -> None:
    store = seeded()
    rental = rent(store)
    invoice = shelves.invoice_rental(store, ACTOR, rental["id"])
    assert invoice["total_cents"] == 3000
    assert invoice["lines"][0]["source_type"] == "shelf_rental"
    with pytest.raises(ConflictError, match="already invoiced"):
        shelves.invoice_rental(store, ACTOR, rental["id"])


def test_free_rental_not_invoiced() -> None:
    store = seeded()
    shelves.add_shelf(store, ACTOR, code="FREE", monthly_rate_cents=0)
    rental = rent(store, shelf_ref="FREE")
    with pytest.raises(TransitionError, match="free"):
        shelves.invoice_rental(store, ACTOR, rental["id"])


def test_renew_creates_contiguous_rental() -> None:
    store = seeded()
    rental = rent(store)
    renewed = shelves.renew_rental(store, ACTOR, rental["id"], ends_on="2026-04-30")
    assert renewed["starts_on"] == "2026-03-31"
    assert renewed["id"] != rental["id"]
    shelves.end_rental(store, ACTOR, rental["id"], on="2026-03-31")
    with pytest.raises(TransitionError, match="cannot renew"):
        shelves.renew_rental(store, ACTOR, rental["id"], ends_on="2026-05-31")


def test_occupancy_and_expiring_reports() -> None:
    store = seeded()
    rental = rent(store)
    seed_piece(store, "P1")
    shelves.store_piece(store, ACTOR, rental["id"], piece_ref="P1", on="2026-03-02")
    report = shelves.occupancy(store, on="2026-03-10")
    assert report["rented"] == 1
    assert report["free"] == 1
    assert report["overdue"] == 0
    late = shelves.occupancy(store, on="2026-04-05")
    assert late["rented"] == 0
    assert late["overdue"] == 1
    expiring = shelves.expiring_rentals(store, on="2026-03-25", within_days=14)
    assert [row["id"] for row in expiring] == [rental["id"]]
    assert expiring[0]["days_left"] == 6
    overdue = shelves.expiring_rentals(store, on="2026-04-05", within_days=0)
    assert overdue[0]["overdue"] is True
    with pytest.raises(ValidationError):
        shelves.expiring_rentals(store, within_days=-1)


def test_member_summary_and_lists() -> None:
    store = seeded()
    rent(store)
    rent(store, shelf_ref="A2")
    summary = shelves.member_shelf_summary(store, "M1", on="2026-03-10")
    assert summary["shelf_count"] == 2
    assert summary["fee_cents"] == 3000 + 1500
    assert len(shelves.list_rentals(store, member_ref="M1")) == 2
    assert len(shelves.list_rentals(store, shelf_ref="A1", status="active")) == 1
    assert len(shelves.list_shelves(store, size="small")) == 1
    with pytest.raises(ValidationError):
        shelves.list_rentals(store, status="bogus")
    with pytest.raises(ConflictError, match="already exists"):
        shelves.add_shelf(store, ACTOR, code="A1")
    with pytest.raises(ValidationError, match="capacity"):
        shelves.add_shelf(store, ACTOR, code="A9", capacity_pieces=0)


def test_shelf_cli(tmp_path, capsys) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "studio.db")
    base = ["--db", db, "--actor", "desk"]
    assert main(base + ["init"]) == 0
    assert main(base + ["member", "add", "M1", "--name", "Maya"]) == 0
    assert (
        main(
            base
            + [
                "shelf",
                "add",
                "A1",
                "--location",
                "north",
                "--rate",
                "30.00",
                "--capacity",
                "10",
            ]
        )
        == 0
    )
    assert (
        main(
            base
            + [
                "rental",
                "add",
                "--shelf",
                "A1",
                "--member",
                "M1",
                "--starts",
                "2026-03-01",
                "--ends",
                "2026-03-31",
            ]
        )
        == 0
    )
    assert main(base + ["rental", "list", "--member", "M1"]) == 0
    assert main(base + ["shelf", "occupancy", "--on", "2026-03-10"]) == 0
    assert main(base + ["shelf", "expiring", "--on", "2026-03-25"]) == 0
    assert (
        main(
            base + ["rental", "member-summary", "--member", "M1", "--on", "2026-03-10"]
        )
        == 0
    )
    assert main(base + ["rental", "invoice", "1"]) == 0
    assert main(base + ["rental", "renew", "1", "--ends", "2026-04-30"]) == 0
    assert main(base + ["rental", "end", "1", "--on", "2026-03-31"]) == 0
    out = capsys.readouterr().out
    assert "shelf A1" in out
    assert "rented" in out
