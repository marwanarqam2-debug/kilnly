"""Slab rollers: bed fit, pass bites, gap checks and shrinkage."""

from __future__ import annotations

import pytest
from helpers import ACTOR, make_store, seed_clay, seed_member

from kilnly import slabroller
from kilnly.cli import main
from kilnly.errors import ConflictError, NotFoundError, TransitionError, ValidationError
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store, "M1", name="Maya")
    seed_clay(store)  # shrinkage 12.5%
    slabroller.add_roller(
        store,
        ACTOR,
        code="SR1",
        drive="motorised",
        bed_width_mm=600,
        bed_length_mm=900,
        min_thickness_mm=3,
        max_thickness_mm=40,
    )
    return store


def run(store: Store, code: str = "S1", **kw: object) -> dict:
    fields: dict[str, object] = {
        "roller_ref": "SR1",
        "member_ref": "M1",
        "clay_ref": "STONE6",
        "on": "2026-04-01",
        "moisture_tenths": 205,
        "start_thickness_mm": 30,
        "thickness_mm": 8,
        "passes": 3,
        "slab_width_mm": 400,
        "slab_length_mm": 400,
        "slabs": 6,
        "clay_tenths_kg": 120,
        "trim_tenths_kg": 20,
    }
    fields.update(kw)
    return slabroller.record_run(store, ACTOR, code=code, **fields)  # type: ignore[arg-type]


def test_roller_registration() -> None:
    store = seeded()
    roller = slabroller.get_roller(store, "SR1")
    assert roller["status"] == "active"
    assert roller["runs"] == 0
    with pytest.raises(ValidationError, match="below maximum"):
        slabroller.add_roller(
            store,
            ACTOR,
            code="SR2",
            bed_width_mm=600,
            bed_length_mm=900,
            min_thickness_mm=30,
            max_thickness_mm=30,
        )
    with pytest.raises(ConflictError, match="already exists"):
        slabroller.add_roller(
            store, ACTOR, code="SR1", bed_width_mm=600, bed_length_mm=900
        )
    with pytest.raises(NotFoundError):
        slabroller.get_roller(store, "NOPE")
    assert slabroller.passes_needed(30, 8) == 3
    assert slabroller.passes_needed(8, 8) == 1


def test_run_rules_and_shrinkage() -> None:
    store = seeded()
    with pytest.raises(ValidationError, match="slab window"):
        run(store, moisture_tenths=140)
    with pytest.raises(ValidationError, match="at least 3 passes"):
        run(store, passes=2)
    with pytest.raises(ValidationError, match="does not fit"):
        run(store, slab_width_mm=700)
    with pytest.raises(ValidationError, match="overhangs"):
        run(store, slab_length_mm=1000)
    with pytest.raises(ValidationError, match="rolls 3-40"):
        run(store, thickness_mm=45, start_thickness_mm=60, passes=2)
    with pytest.raises(ValidationError, match="trim cannot"):
        run(store, trim_tenths_kg=120)
    row = run(store, texture="lace", defect="warping", defect_count=1)
    assert row["good_slabs"] == 5
    # 400 mm wet at 12.5% shrinkage fires to 350 mm.
    assert row["fired_width_mm"] == 350
    assert row["waste_pct"] == 17
    assert [r["code"] for r in slabroller.list_runs(store, texture="lace")] == ["S1"]
    assert slabroller.get_run(store, "S1")["roller_code"] == "SR1"


def test_gap_check_takes_roller_out_and_calibration_returns_it() -> None:
    store = seeded()
    run(store)
    checked = slabroller.record_service(
        store,
        ACTOR,
        "SR1",
        kind="gap_check",
        on="2026-04-02",
        gap_error_tenths_mm=14,
    )
    assert checked["status"] == "maintenance"
    with pytest.raises(TransitionError, match="maintenance"):
        run(store, "S2")
    # A calibration still outside half a millimetre does not return it.
    still = slabroller.record_service(
        store,
        ACTOR,
        "SR1",
        kind="calibration",
        on="2026-04-03",
        gap_error_tenths_mm=8,
    )
    assert still["status"] == "maintenance"
    back = slabroller.record_service(
        store,
        ACTOR,
        "SR1",
        kind="calibration",
        on="2026-04-04",
        gap_error_tenths_mm=3,
    )
    assert back["status"] == "active"
    with pytest.raises(ValidationError, match="must report"):
        slabroller.record_service(
            store, ACTOR, "SR1", kind="gap_check", on="2026-04-05"
        )
    canvas = slabroller.record_service(
        store, ACTOR, "SR1", kind="canvas", on="2026-04-06"
    )
    assert canvas["canvas_changed_on"] == "2026-04-06"
    assert len(slabroller.list_services(store, "SR1")) == 4
    attention = slabroller.slabroller_attention(store, on="2026-12-01")
    assert "gap_check_overdue" in attention[0]["reasons"]
    report = slabroller.slabroller_report(store)
    assert report["rollers"][0]["slabs"] == 6
    summary = slabroller.slabroller_summary(store, on="2026-04-10")
    assert summary["slabs"] == 6
    slabroller.retire_roller(store, ACTOR, "SR1")
    with pytest.raises(TransitionError, match="retired"):
        run(store, "S3")


def test_slabroller_cli(tmp_path) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "slab.db")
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
                "slabroller",
                "add-roller",
                "SR1",
                "--bed-width-mm",
                "600",
                "--bed-length-mm",
                "900",
            ]
        )
        == 0
    )
    assert (
        main(
            base
            + [
                "slabroller",
                "run",
                "S1",
                "--roller",
                "SR1",
                "--member",
                "M1",
                "--clay",
                "STONE6",
                "--on",
                "2026-04-01",
                "--moisture-tenths",
                "205",
                "--start-mm",
                "30",
                "--thickness-mm",
                "8",
                "--passes",
                "3",
                "--width-mm",
                "400",
                "--length-mm",
                "400",
                "--slabs",
                "6",
                "--clay-tenths-kg",
                "120",
            ]
        )
        == 0
    )
    assert (
        main(
            base
            + [
                "slabroller",
                "service",
                "SR1",
                "--kind",
                "gap_check",
                "--on",
                "2026-04-02",
                "--gap-error-tenths-mm",
                "2",
            ]
        )
        == 0
    )
    for argv in (
        ["slabroller", "show-roller", "SR1"],
        ["slabroller", "show-run", "S1"],
        ["slabroller", "history", "SR1"],
        ["slabroller", "rollers"],
        ["slabroller", "runs"],
        ["slabroller", "attention", "--on", "2026-04-10"],
        ["slabroller", "report"],
        ["slabroller", "summary", "--on", "2026-04-10"],
    ):
        assert main(["--db", db] + argv) == 0
