"""Catalogue: shoots, photos, listing gates, stale listings."""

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

from kilnly import catalogue, pieces
from kilnly.cli import main
from kilnly.errors import ConflictError, TransitionError, ValidationError
from kilnly.store import Store


def finished_piece(store: Store, code: str = "P1") -> dict:
    seed_glazed_piece(store, code, price_cents=4500)
    pieces.advance(store, ACTOR, code, "glaze-fire", on="2026-03-15")
    return pieces.advance(store, ACTOR, code, "finish", on="2026-03-16")


def seeded() -> Store:
    store = make_store()
    seed_member(store, "M1", name="Maya")
    seed_clay(store)
    seed_glaze(store)
    finished_piece(store, "P1")
    return store


def full_photos(store: Store, piece: str = "P1") -> None:
    catalogue.add_photo(
        store,
        ACTOR,
        code=f"{piece}-FRONT",
        piece_ref=piece,
        shot_type="front",
        filename=f"{piece.lower()}-front.jpg",
        width_px=3000,
        height_px=2000,
        alt_text="Tenmoku mug on oak",
    )
    catalogue.add_photo(
        store,
        ACTOR,
        code=f"{piece}-DETAIL",
        piece_ref=piece,
        shot_type="detail",
        filename=f"{piece.lower()}-detail.jpg",
        width_px=2400,
        height_px=1600,
    )
    catalogue.add_photo(
        store,
        ACTOR,
        code=f"{piece}-SCALE",
        piece_ref=piece,
        shot_type="scale",
        filename=f"{piece.lower()}-scale.jpg",
        width_px=1600,
        height_px=1200,
    )


def test_resolution_and_photo_rules() -> None:
    assert catalogue.resolution_verdict(3000, 100) == "print_ready"
    assert catalogue.resolution_verdict(1300, 900) == "web_ready"
    assert catalogue.resolution_verdict(800, 600) == "too_small"
    store = seeded()
    seed_piece(store, "GREEN")
    with pytest.raises(TransitionError, match="glaze-fired"):
        catalogue.add_photo(
            store,
            ACTOR,
            code="X1",
            piece_ref="GREEN",
            shot_type="front",
            filename="green.jpg",
            width_px=3000,
            height_px=2000,
        )
    full_photos(store)
    with pytest.raises(ConflictError, match="already exists"):
        catalogue.add_photo(
            store,
            ACTOR,
            code="X2",
            piece_ref="P1",
            shot_type="base",
            filename="p1-front.jpg",
            width_px=3000,
            height_px=2000,
        )
    checklist = catalogue.photo_checklist(store, "P1")
    assert checklist["complete"] is True
    catalogue.reject_photo(store, ACTOR, "P1-SCALE")
    checklist = catalogue.photo_checklist(store, "P1")
    assert checklist["missing"] == ["scale"]
    assert checklist["complete"] is False


def test_shoot_lifecycle() -> None:
    store = seeded()
    shoot = catalogue.add_shoot(
        store, ACTOR, code="SH1", on="2026-04-01", photographer_ref="M1"
    )
    assert shoot["photographer_code"] == "M1"
    catalogue.add_photo(
        store,
        ACTOR,
        code="PH1",
        piece_ref="P1",
        shot_type="front",
        filename="a.jpg",
        width_px=3000,
        height_px=2000,
        shoot_ref="SH1",
        alt_text="mug",
    )
    assert catalogue.get_shoot(store, "SH1")["photo_count"] == 1
    assert catalogue.complete_shoot(store, ACTOR, "SH1")["status"] == "done"
    with pytest.raises(TransitionError, match="not planned"):
        catalogue.cancel_shoot(store, ACTOR, "SH1")


def test_publish_gates() -> None:
    store = seeded()
    catalogue.add_listing(
        store,
        ACTOR,
        code="L1",
        piece_ref="P1",
        channel="online",
        title="Tenmoku mug",
        description="Wood-fired look, 350 ml.",
    )
    with pytest.raises(TransitionError, match="photo checklist"):
        catalogue.publish_listing(store, ACTOR, "L1")
    full_photos(store)
    row = catalogue.publish_listing(store, ACTOR, "L1")
    assert row["status"] == "published"
    assert row["price_cents"] == 4500  # inherited from the piece
    catalogue.add_listing(
        store,
        ACTOR,
        code="L2",
        piece_ref="P1",
        channel="online",
        title="Same mug again",
        description="Duplicate window.",
    )
    with pytest.raises(ConflictError, match="already published"):
        catalogue.publish_listing(store, ACTOR, "L2")
    catalogue.add_listing(
        store,
        ACTOR,
        code="L3",
        piece_ref="P1",
        channel="studio_shop",
        title="Tenmoku mug",
        description="In the shop window.",
    )
    assert catalogue.publish_listing(store, ACTOR, "L3")["status"] == "published"


def test_price_events_pause_and_stale() -> None:
    store = seeded()
    full_photos(store)
    catalogue.add_listing(
        store,
        ACTOR,
        code="L1",
        piece_ref="P1",
        channel="online",
        title="Tenmoku mug",
        description="350 ml.",
        price="45.00",
    )
    catalogue.publish_listing(store, ACTOR, "L1")
    row = catalogue.change_price(store, ACTOR, "L1", price="52.50")
    assert row["price_cents"] == 5250
    assert any(e["event"] == "price" for e in row["events"])
    with pytest.raises(ValidationError, match="positive"):
        catalogue.change_price(store, ACTOR, "L1", price="0")
    with pytest.raises(TransitionError, match="not sold"):
        catalogue.mark_listing_sold(store, ACTOR, "L1")
    pieces.advance(store, ACTOR, "P1", "sell", on="2026-04-02")
    stale = catalogue.stale_listings(store)
    assert [row["code"] for row in stale] == ["L1"]
    assert catalogue.mark_listing_sold(store, ACTOR, "L1")["status"] == "sold"
    assert catalogue.stale_listings(store) == []
    summary = catalogue.catalogue_summary(store)
    assert summary["by_status"] == {"sold": 1}
    assert summary["print_ready_photos"] == 2


def test_completeness_report() -> None:
    store = seeded()
    finished_piece(store, "P2")
    full_photos(store, "P1")
    catalogue.add_listing(
        store,
        ACTOR,
        code="L1",
        piece_ref="P1",
        channel="online",
        title="Mug",
        description="A mug.",
    )
    catalogue.publish_listing(store, ACTOR, "L1")
    report = catalogue.completeness_report(store)
    assert report["finished_pieces"] == 2
    assert report["photo_complete"] == 1
    assert report["published_somewhere"] == 1
    p2 = [r for r in report["rows"] if r["piece_code"] == "P2"][0]
    assert "missing front shot" in p2["problems"]


def test_cli_round_trip(tmp_path) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "kilnly.db")
    store = Store(db)
    seed_member(store, "M1", name="Maya")
    seed_clay(store)
    seed_glaze(store)
    finished_piece(store, "P1")
    full_photos(store)
    store.close()
    base = ["--db", db, "--actor", "maya"]
    assert main(base + ["catalogue", "checklist", "--piece", "P1"]) == 0
    assert (
        main(
            base
            + [
                "catalogue",
                "listing-add",
                "L1",
                "--piece",
                "P1",
                "--channel",
                "online",
                "--title",
                "Mug",
                "--description",
                "A tenmoku mug.",
            ]
        )
        == 0
    )
    assert main(base + ["catalogue", "publish", "L1"]) == 0
    assert main(base + ["catalogue", "price", "L1", "--price", "50"]) == 0
    assert main(base + ["--json", "catalogue", "summary"]) == 0
    assert main(base + ["catalogue", "listing-show", "NOPE"]) == 2
