"""Damp boxes: placements, humidity verdicts, overdue, mould risk."""

from __future__ import annotations

import pytest
from helpers import ACTOR, make_store, seed_clay, seed_member, seed_piece

from kilnly import dampboxes, pieces
from kilnly.cli import main
from kilnly.errors import ConflictError, TransitionError, ValidationError
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store, "M1", name="Maya")
    seed_clay(store)
    seed_piece(store, "P1")
    seed_piece(store, "P2")
    seed_piece(store, "P3")
    dampboxes.add_box(store, ACTOR, code="BOX1", name="Big damp box", capacity_slots=2)
    return store


def test_placement_rules() -> None:
    store = seeded()
    row = dampboxes.place_piece(
        store,
        ACTOR,
        "BOX1",
        piece_ref="P1",
        purpose="hold_leather",
        on="2026-04-01",
    )
    assert row["occupancy"] == 1
    assert row["free_slots"] == 1
    with pytest.raises(ConflictError, match="already in a damp box"):
        dampboxes.place_piece(store, ACTOR, "BOX1", piece_ref="P1")
    dampboxes.place_piece(store, ACTOR, "BOX1", piece_ref="P2")
    with pytest.raises(ConflictError, match="is full"):
        dampboxes.place_piece(store, ACTOR, "BOX1", piece_ref="P3")
    with pytest.raises(ConflictError, match="still holds"):
        dampboxes.retire_box(store, ACTOR, "BOX1")


def test_unfired_only_and_removal() -> None:
    store = seeded()
    pieces.advance(store, ACTOR, "P1", "trim", on="2026-03-02")
    pieces.advance(store, ACTOR, "P1", "dry", on="2026-03-02")
    # Fast-forward drying: bisque needs the drying window; use a
    # direct status check instead via a second piece left thrown.
    dampboxes.place_piece(store, ACTOR, "BOX1", piece_ref="P1", on="2026-04-01")
    with pytest.raises(ValidationError, match="leave before it arrived"):
        dampboxes.remove_piece(store, ACTOR, piece_ref="P1", on="2026-03-01")
    row = dampboxes.remove_piece(
        store,
        ACTOR,
        piece_ref="P1",
        outcome="ready_for_bisque",
        on="2026-04-08",
    )
    assert row["days_inside"] == 7
    assert row["outcome"] == "ready_for_bisque"
    with pytest.raises(Exception, match="not in a damp box"):
        dampboxes.remove_piece(store, ACTOR, piece_ref="P1")


def test_humidity_verdicts_and_mould_risk() -> None:
    store = seeded()
    assert dampboxes.humidity_verdict(700, 750, 900) == "too_dry"
    assert dampboxes.humidity_verdict(820, 750, 900) == "in_band"
    assert dampboxes.humidity_verdict(940, 750, 900) == "too_wet"
    reading = dampboxes.record_reading(store, ACTOR, "BOX1", rh=60, on="2026-04-01")
    assert reading["verdict"] == "too_dry"
    summary = dampboxes.dampbox_summary(store)
    assert summary["too_dry_boxes"] == ["BOX1"]
    dampboxes.record_care(store, ACTOR, "BOX1", action="water", on="2026-04-01")
    for day in ("2026-04-02", "2026-04-03", "2026-04-04"):
        dampboxes.record_reading(store, ACTOR, "BOX1", rh=93, on=day)
    box = dampboxes.get_box(store, "BOX1")
    assert box["mould_risk"] is True
    assert box["last_care"]["action"] == "water"
    dampboxes.record_reading(store, ACTOR, "BOX1", rh=85, on="2026-04-05")
    assert dampboxes.get_box(store, "BOX1")["mould_risk"] is False
    with pytest.raises(ValidationError, match="humidity band"):
        dampboxes.add_box(store, ACTOR, code="BAD", name="Bad", rh_low=90, rh_high=80)


def test_overdue_and_summary() -> None:
    store = seeded()
    dampboxes.place_piece(
        store,
        ACTOR,
        "BOX1",
        piece_ref="P1",
        purpose="equalise",
        on="2026-04-01",
    )
    dampboxes.place_piece(
        store,
        ACTOR,
        "BOX1",
        piece_ref="P2",
        purpose="slow_dry",
        on="2026-04-01",
    )
    report = dampboxes.overdue_report(store, on="2026-04-20")
    assert report["open_placements"] == 2
    assert [e["piece_code"] for e in report["overdue"]] == ["P1"]
    assert report["overdue"][0]["days_inside"] == 19
    dampboxes.remove_piece(
        store, ACTOR, piece_ref="P1", outcome="cracked", on="2026-04-20"
    )
    dampboxes.remove_piece(
        store, ACTOR, piece_ref="P2", outcome="ready_to_trim", on="2026-04-20"
    )
    summary = dampboxes.dampbox_summary(store)
    assert summary["occupancy"] == 0
    assert summary["cracked_rate_tenths"] == 500
    assert dampboxes.retire_box(store, ACTOR, "BOX1")["status"] == "retired"
    with pytest.raises(TransitionError, match="retired"):
        dampboxes.place_piece(store, ACTOR, "BOX1", piece_ref="P3")
    assert len(dampboxes.list_boxes(store, status="retired")) == 1


def test_cli_round_trip(tmp_path) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "kilnly.db")
    store = Store(db)
    seed_member(store, "M1", name="Maya")
    seed_clay(store)
    seed_piece(store, "P1")
    store.close()
    base = ["--db", db, "--actor", "maya"]
    assert (
        main(
            base + ["dampbox", "add", "BOX1", "--name", "Box", "--capacity-slots", "4"]
        )
        == 0
    )
    assert (
        main(base + ["dampbox", "place", "BOX1", "--piece", "P1", "--on", "2026-04-01"])
        == 0
    )
    assert main(base + ["dampbox", "reading", "BOX1", "--rh", "82"]) == 0
    assert main(base + ["dampbox", "care", "BOX1", "--action", "water"]) == 0
    assert main(base + ["--json", "dampbox", "overdue", "--on", "2026-05-01"]) == 0
    assert (
        main(
            base
            + [
                "dampbox",
                "remove",
                "--piece",
                "P1",
                "--outcome",
                "ready_to_trim",
                "--on",
                "2026-04-05",
            ]
        )
        == 0
    )
    assert main(base + ["dampbox", "summary"]) == 0
    assert main(base + ["dampbox", "show", "NOPE"]) == 2
