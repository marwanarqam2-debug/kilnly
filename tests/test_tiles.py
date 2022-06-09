"""Test tiles: lifecycle, assessment rules and glaze reports."""

from __future__ import annotations

import pytest
from helpers import (
    ACTOR,
    make_store,
    seed_clay,
    seed_glaze,
    seed_member,
    seed_piece,
)

from kilnly import glazes, tiles
from kilnly.cli import main
from kilnly.errors import CompatibilityError, TransitionError, ValidationError
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store)
    seed_clay(store)
    seed_clay(
        store,
        code="PORC6",
        name="Porcelain",
        cone_min="5",
        cone_max="6",
        shrinkage=14.0,
        absorption=0.5,
    )
    seed_glaze(store)
    return store


def fired_tile(store: Store, code: str, clay: str = "STONE6") -> dict:
    tiles.add_tile(
        store, ACTOR, code=code, glaze_ref="TENMOKU", clay_ref=clay, on="2026-03-01"
    )
    tiles.bisque_tile(store, ACTOR, code, on="2026-03-05")
    tiles.glaze_tile(store, ACTOR, code, coats=3, on="2026-03-06")
    return tiles.fire_tile(store, ACTOR, code, on="2026-03-08")


def test_tile_lifecycle_and_passing_assessment() -> None:
    store = seeded()
    tile = tiles.add_tile(
        store,
        ACTOR,
        code="T1",
        glaze_ref="TENMOKU",
        clay_ref="STONE6",
        on="2026-03-01",
    )
    assert tile["status"] == "made"
    assert tile["target_cone"] == "6"
    with pytest.raises(TransitionError, match="only possible after firing"):
        tiles.assess_tile(store, ACTOR, "T1", rating=8)
    with pytest.raises(TransitionError, match="cannot glaze"):
        tiles.glaze_tile(store, ACTOR, "T1")
    tiles.bisque_tile(store, ACTOR, "T1", on="2026-03-05")
    glazed = tiles.glaze_tile(
        store, ACTOR, "T1", coats=3, application="pour", on="2026-03-06"
    )
    assert glazed["coats"] == 3
    assert glazed["application"] == "pour"
    tiles.fire_tile(store, ACTOR, "T1", atmosphere="reduction", on="2026-03-08")
    assessed = tiles.assess_tile(
        store,
        ACTOR,
        "T1",
        rating=9,
        colour="oil-spot black",
        surface="gloss",
        food_safety="pass",
        defects=[("pinholing", "minor")],
        on="2026-03-09",
    )
    assert assessed["passed"] is True
    assert assessed["defects"][0]["kind"] == "pinholing"
    approval = tiles.glaze_approval(store, "TENMOKU")
    assert approval["approved"] is True
    assert tiles.best_tile(store, "TENMOKU")["code"] == "T1"
    assert tiles.untested_glazes(store) == []


def test_tile_cone_and_piece_compatibility() -> None:
    store = seeded()
    seed_piece(store, code="P1")
    with pytest.raises(CompatibilityError, match="outside the glaze/clay overlap"):
        tiles.add_tile(
            store,
            ACTOR,
            code="TBAD",
            glaze_ref="TENMOKU",
            clay_ref="STONE6",
            target_cone="10",
        )
    with pytest.raises(CompatibilityError, match="would not represent"):
        tiles.add_tile(
            store,
            ACTOR,
            code="TBAD2",
            glaze_ref="TENMOKU",
            clay_ref="PORC6",
            piece_ref="P1",
        )
    linked = tiles.add_tile(
        store,
        ACTOR,
        code="T9",
        glaze_ref="TENMOKU",
        clay_ref="STONE6",
        piece_ref="P1",
    )
    assert linked["piece_code"] == "P1"
    glazes.retire_glaze(store, ACTOR, "TENMOKU")
    with pytest.raises(TransitionError, match="retired"):
        tiles.add_tile(store, ACTOR, code="T10", glaze_ref="TENMOKU", clay_ref="STONE6")


def test_assessment_rating_caps_and_food_safety() -> None:
    store = seeded()
    fired_tile(store, "T1")
    with pytest.raises(ValidationError, match="ruined defect caps"):
        tiles.assess_tile(
            store, ACTOR, "T1", rating=8, defects=[("crawling", "ruined")]
        )
    with pytest.raises(ValidationError, match="major defect caps"):
        tiles.assess_tile(store, ACTOR, "T1", rating=9, defects=[("crazing", "major")])
    with pytest.raises(ValidationError, match="listed twice"):
        tiles.assess_tile(
            store,
            ACTOR,
            "T1",
            rating=5,
            defects=[("crazing", "minor"), ("crazing", "major")],
        )
    assessed = tiles.assess_tile(
        store,
        ACTOR,
        "T1",
        rating=6,
        food_safety="fail",
        defects=[("crazing", "major")],
        on="2026-03-09",
    )
    assert assessed["passed"] is False
    # A non-food-safe glaze cannot be passed for food use.
    glazes.add_glaze(
        store,
        ACTOR,
        code="ASH",
        name="Wood ash",
        cone_min="5",
        cone_max="6",
        food_safe=False,
    )
    tiles.add_tile(store, ACTOR, code="T2", glaze_ref="ASH", clay_ref="STONE6")
    tiles.bisque_tile(store, ACTOR, "T2")
    tiles.glaze_tile(store, ACTOR, "T2")
    tiles.fire_tile(store, ACTOR, "T2")
    with pytest.raises(CompatibilityError, match="not food-safe"):
        tiles.assess_tile(store, ACTOR, "T2", rating=8, food_safety="pass")
    untested = {row["glaze_code"] for row in tiles.untested_glazes(store)}
    assert untested == {"TENMOKU", "ASH"}


def test_compare_defect_rates_and_discard() -> None:
    store = seeded()
    fired_tile(store, "T1")
    tiles.assess_tile(
        store,
        ACTOR,
        "T1",
        rating=9,
        food_safety="pass",
        defects=[("pinholing", "minor")],
        on="2026-03-09",
    )
    fired_tile(store, "T2", clay="PORC6")
    tiles.assess_tile(
        store,
        ACTOR,
        "T2",
        rating=5,
        food_safety="pass",
        defects=[("pinholing", "major"), ("running", "minor")],
        on="2026-03-09",
    )
    comparison = tiles.compare_tiles(store, "TENMOKU")
    assert comparison["assessed"] == 2
    assert comparison["passed"] == 1
    assert comparison["by_clay"]["STONE6"]["average_rating"] == 9.0
    assert comparison["tiles"][0]["code"] == "T1"
    rates = {row["kind"]: row for row in tiles.defect_rates(store)}
    assert rates["pinholing"]["tiles"] == 2
    assert rates["pinholing"]["rate_tenths"] == 1000
    assert rates["running"]["major_or_worse"] == 0
    assert tiles.best_tile(store, "TENMOKU", clay_ref="PORC6") is None
    with pytest.raises(ValidationError, match="needs a note"):
        tiles.discard_tile(store, ACTOR, "T2", note="")
    discarded = tiles.discard_tile(store, ACTOR, "T2", note="kept photos only")
    assert discarded["status"] == "discarded"
    assert len(tiles.list_tiles(store, status="assessed")) == 1


def test_tile_cli_round_trip(tmp_path, capsys) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "studio.db")
    base = ["--db", db, "--actor", "front-desk"]
    assert main(base + ["init"]) == 0
    assert (
        main(
            base
            + [
                "clay",
                "add",
                "STONE6",
                "--name",
                "Stoneware",
                "--cone-min",
                "5",
                "--cone-max",
                "6",
                "--shrinkage",
                "12.5",
                "--absorption",
                "1.5",
            ]
        )
        == 0
    )
    assert (
        main(
            base
            + [
                "glaze",
                "add",
                "TENMOKU",
                "--name",
                "Tenmoku",
                "--cone-min",
                "5",
                "--cone-max",
                "6",
                "--food-safe",
            ]
        )
        == 0
    )
    assert (
        main(
            base
            + [
                "tile",
                "add",
                "T1",
                "--glaze",
                "TENMOKU",
                "--clay",
                "STONE6",
                "--on",
                "2026-03-01",
            ]
        )
        == 0
    )
    for step in ("bisque", "glaze", "fire"):
        assert main(base + ["tile", step, "T1"]) == 0
    assert (
        main(
            base
            + [
                "tile",
                "assess",
                "T1",
                "--rating",
                "9",
                "--colour",
                "black",
                "--surface",
                "gloss",
                "--food-safety",
                "pass",
                "--defect",
                "pinholing:minor",
            ]
        )
        == 0
    )
    assert "PASS" in capsys.readouterr().out
    assert main(["--db", db, "tile", "approval", "TENMOKU"]) == 0
    assert "APPROVED" in capsys.readouterr().out
    assert main(["--db", db, "tile", "compare", "--glaze", "TENMOKU"]) == 0
    assert main(["--db", db, "tile", "untested"]) == 0
    assert "every glaze has a passing tile" in capsys.readouterr().out
