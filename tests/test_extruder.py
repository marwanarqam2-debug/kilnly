"""Extruder dies and runs: moisture window, cuts and wear."""

from __future__ import annotations

import pytest
from helpers import ACTOR, make_store, seed_clay, seed_member

from kilnly import extruder
from kilnly.cli import main
from kilnly.errors import ConflictError, NotFoundError, TransitionError, ValidationError
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store, "M1", name="Maya")
    seed_clay(store)  # shrinkage 12.5%
    return store


def run(store: Store, code: str = "E1", **kw: object) -> dict:
    fields: dict[str, object] = {
        "die_ref": "COIL12",
        "member_ref": "M1",
        "clay_ref": "STONE6",
        "on": "2026-04-01",
        "moisture_tenths": 210,
        "input_tenths_kg": 200,
        "column_length_mm": 3000,
        "cut_length_mm": 400,
        "cuts": 7,
    }
    fields.update(kw)
    return extruder.record_run(store, ACTOR, code=code, **fields)  # type: ignore[arg-type]


def test_die_registration() -> None:
    store = seeded()
    die = extruder.add_die(store, ACTOR, code="COIL12", shape="coil", width_mm=12)
    assert die["height_mm"] == 12
    assert die["status"] == "active"
    with pytest.raises(ValidationError, match="needs its height"):
        extruder.add_die(store, ACTOR, code="TILE1", shape="tile", width_mm=100)
    with pytest.raises(ConflictError, match="already exists"):
        extruder.add_die(store, ACTOR, code="COIL12", shape="coil", width_mm=12)
    with pytest.raises(NotFoundError):
        extruder.get_die(store, "NOPE")


def test_run_rules_and_shrinkage() -> None:
    store = seeded()
    extruder.add_die(store, ACTOR, code="COIL12", shape="coil", width_mm=12)
    with pytest.raises(ValidationError, match="extrusion window"):
        run(store, moisture_tenths=150)
    with pytest.raises(ValidationError, match="need 3200 mm"):
        run(store, cuts=8)
    with pytest.raises(ValidationError, match="must count"):
        run(store, defect="tearing")
    row = run(store)
    assert row["offcut_mm"] == 200
    assert row["good_cuts"] == 7
    # 400 mm wet at 12.5% shrinkage fires to 350 mm.
    assert row["finished_cut_mm"] == 350
    assert row["die_wear_rating"] >= 1
    torn = run(store, "E2", defect="tearing", defect_count=2)
    assert torn["good_cuts"] == 5
    assert [r["code"] for r in extruder.list_runs(store, defect="tearing")] == ["E2"]


def test_wear_sharpen_retire() -> None:
    store = seeded()
    extruder.add_die(store, ACTOR, code="COIL12", shape="coil", width_mm=12)
    for index in range(4):
        run(store, f"E{index}", input_tenths_kg=4000)
    die = extruder.get_die(store, "COIL12")
    assert die["status"] == "worn"
    assert die["wear_rating"] >= 80
    attention = extruder.extruder_attention(store)
    assert "worn_sharpen_or_retire" in attention[0]["reasons"]
    sharpened = extruder.sharpen_die(store, ACTOR, "COIL12", on="2026-04-02")
    assert sharpened["wear_rating"] == 0
    assert sharpened["status"] == "active"
    extruder.retire_die(store, ACTOR, "COIL12")
    with pytest.raises(TransitionError, match="retired"):
        run(store, "E9")
    report = extruder.extruder_report(store)
    assert report["dies"][0]["runs"] == 4
    summary = extruder.extruder_summary(store)
    assert summary["cuts"] == 28


def test_extruder_cli(tmp_path) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "extruder.db")
    base = ["--db", db, "--actor", "tester"]
    assert main(base + ["init"]) == 0
    assert main(base + ["member", "add", "M1", "--name", "Maya"]) == 0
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
                "extruder",
                "add-die",
                "COIL12",
                "--shape",
                "coil",
                "--width-mm",
                "12",
            ]
        )
        == 0
    )
    assert (
        main(
            base
            + [
                "extruder",
                "run",
                "E1",
                "--die",
                "COIL12",
                "--member",
                "M1",
                "--clay",
                "STONE6",
                "--on",
                "2026-04-01",
                "--moisture-tenths",
                "210",
                "--input-tenths-kg",
                "200",
                "--column-mm",
                "3000",
                "--cut-mm",
                "400",
                "--cuts",
                "7",
            ]
        )
        == 0
    )
    assert main(["--db", db, "extruder", "show-die", "COIL12"]) == 0
    assert main(["--db", db, "extruder", "show-run", "E1"]) == 0
    assert main(["--db", db, "extruder", "dies"]) == 0
    assert main(["--db", db, "extruder", "runs"]) == 0
    assert main(["--db", db, "extruder", "attention"]) == 0
    assert main(["--db", db, "extruder", "report"]) == 0
    assert main(["--db", db, "extruder", "summary"]) == 0
