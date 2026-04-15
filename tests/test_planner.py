"""Kiln capacity planner: slots, cone grouping, FIFO, what-ifs."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from helpers import (
    ACTOR,
    make_store,
    seed_bisque_schedule,
    seed_clay,
    seed_drying_piece,
    seed_glaze,
    seed_glazed_piece,
    seed_kiln,
    seed_member,
    seed_schedule,
)

from kilnly import firing_queue, kilns, planner
from kilnly.cli import main
from kilnly.errors import NotFoundError, ValidationError
from kilnly.store import Store

START = "2026-03-06"


def seeded(kiln_count: int = 1) -> Store:
    store = make_store()
    seed_member(store)
    seed_clay(store)
    seed_glaze(store)
    seed_kiln(store, code="K1")
    if kiln_count > 1:
        seed_kiln(store, code="K2", name="Second electric")
    seed_schedule(store)
    seed_bisque_schedule(store)
    return store


def queue_glazed(
    store: Store, code: str, queued_on: str = "2026-03-05", **kw: object
) -> None:
    seed_glazed_piece(store, code=code, **kw)  # type: ignore[arg-type]
    firing_queue.join_queue(
        store, ACTOR, code=f"Q-{code}", piece_ref=code, kind="glaze", on=queued_on
    )


def test_slot_arithmetic_and_extra_shift() -> None:
    store = seeded()
    plan = planner.capacity_plan(store, weeks=4, on=START)
    kiln = plan["kilns"][0]
    # Shortest schedule is under a day; +1 turnaround day = 2d cycle,
    # so load starts on days 0,2,...,26 of a 28-day horizon: 14 slots.
    assert kiln["typical_cycle_days"] == 2
    assert kiln["slots_in_horizon"] == 14
    assert plan["total_slots_in_horizon"] == 14
    assert plan["demand_pieces"] == 0
    assert plan["backlog_weeks"] == 0
    assert plan["bottleneck_kiln"] is None
    shifted = planner.capacity_plan(store, weeks=4, on=START, extra_shift=True)
    assert shifted["effective_turnaround_days"] == 0
    assert shifted["kilns"][0]["typical_cycle_days"] == 1
    assert shifted["kilns"][0]["slots_in_horizon"] == 28
    slow = planner.capacity_plan(store, weeks=1, on=START, turnaround_days=3)
    assert slow["kilns"][0]["slots_in_horizon"] == 2  # days 0 and 4


def test_fifo_projection_packing_and_bottleneck() -> None:
    store = seeded()
    # 400mm ware: one piece per shelf, four shelves per load.
    for index in range(1, 6):
        queue_glazed(store, f"P{index}", diameter_mm=400)
    plan = planner.capacity_plan(store, weeks=4, on=START)
    projections = plan["projections"]
    assert [p["piece_code"] for p in projections] == [
        "P1",
        "P2",
        "P3",
        "P4",
        "P5",
    ]
    assert [p["projected_on"] for p in projections[:4]] == [START] * 4
    assert [p["shelf_no"] for p in projections[:4]] == [1, 2, 3, 4]
    # Fifth piece opens the next load one 2-day cycle later.
    assert projections[4]["projected_on"] == "2026-03-08"
    assert projections[4]["load_no"] == 2
    assert plan["simulated_loads"] == 2
    assert plan["queue_clears_on"] == "2026-03-08"
    assert plan["backlog_weeks"] == 1
    assert plan["bottleneck_kiln"] == "K1"
    kiln = plan["kilns"][0]
    assert kiln["assigned_loads"] == 2
    assert kiln["assigned_pieces"] == 5
    assert kiln["utilisation_tenths_pct"] == round(1000 * 2 / 14)
    assert plan["demand_by_cone_group"] == [
        {
            "cone_group": "glaze cone 5-6",
            "kind": "glaze",
            "pieces": 5,
            "footprint_mm2": 5 * projections[0]["footprint_mm2"],
            "overdue": 0,
        }
    ]


def test_bisque_waits_for_drying_and_groups_separately() -> None:
    store = seeded()
    seed_drying_piece(store, code="D1")
    firing_queue.join_queue(
        store, ACTOR, code="Q-D1", piece_ref="D1", kind="bisque", on="2026-03-03"
    )
    queue_glazed(store, "G1")
    plan = planner.capacity_plan(store, weeks=2, on="2026-03-04")
    by_piece = {p["piece_code"]: p for p in plan["projections"]}
    # Drying since 2026-03-02, 6mm walls need 3 days: ready 03-05,
    # so the bisque load cannot start on the 03-04 plan date.
    assert by_piece["D1"]["ready_on"] == "2026-03-05"
    assert by_piece["D1"]["projected_on"] == "2026-03-05"
    assert by_piece["D1"]["schedule_code"] == "BISQUE04"
    # Glaze ware never shares the bisque load. FIFO: D1 queued
    # first and reserves K1 for its 03-05 bisque cycle, so G1's
    # glaze load follows one cycle later.
    assert by_piece["G1"]["projected_on"] == "2026-03-07"
    assert by_piece["G1"]["load_no"] != by_piece["D1"]["load_no"]
    groups = {g["cone_group"] for g in plan["demand_by_cone_group"]}
    assert groups == {"bisque <=6", "glaze cone 5-6"}


def test_cone_incompatible_ware_never_shares_a_load() -> None:
    store = seeded()
    seed_clay(store, code="PORC10", cone_min="9", cone_max="10")
    seed_glaze(store, code="CELADON", cone_min="9", cone_max="10")
    queue_glazed(store, "P1")
    # Cone-10 piece: no active schedule targets its window.
    from kilnly import pieces

    seed_drying_piece(store, code="PX", clay_ref="PORC10")
    pieces.advance(store, ACTOR, "PX", "bisque", on="2026-03-10")
    pieces.advance(store, ACTOR, "PX", "glaze", glaze_ref="CELADON", on="2026-03-11")
    firing_queue.join_queue(
        store, ACTOR, code="Q-PX", piece_ref="PX", kind="glaze", on="2026-03-05"
    )
    plan = planner.capacity_plan(store, weeks=4, on=START)
    by_piece = {p["piece_code"]: p for p in plan["projections"]}
    assert by_piece["P1"]["projected_on"] == START
    assert by_piece["PX"]["projected_on"] is None
    assert (
        "no available kiln can fire glaze cone 9-10"
        in (by_piece["PX"]["unprojected_reason"])
    )
    assert plan["unprojected_pieces"] == 1
    assert plan["backlog_weeks"] is None
    assert any("glaze cone 9-10" in w for w in plan["warnings"])


def test_kiln_down_what_if_worsens_backlog() -> None:
    store = seeded(kiln_count=2)
    for index in range(1, 6):
        queue_glazed(store, f"P{index}", diameter_mm=400)
    base = planner.capacity_plan(store, weeks=4, on=START)
    # Two kilns: P5 opens a same-day load on K2.
    assert base["queue_clears_on"] == START
    down = planner.capacity_plan(store, weeks=4, on=START, kiln_down="K2")
    assert down["queue_clears_on"] == "2026-03-08"
    assert down["total_slots_in_horizon"] == base["total_slots_in_horizon"] - 14
    assert any("simulated down" in w for w in down["warnings"])
    shifted = planner.capacity_plan(
        store, weeks=4, on=START, kiln_down="K2", extra_shift=True
    )
    assert shifted["queue_clears_on"] == "2026-03-07"


def test_maintenance_overdue_and_pipeline_warnings() -> None:
    store = seeded()
    kilns.change_status(store, ACTOR, "K1", "maintenance")
    seed_drying_piece(store, code="D1")
    firing_queue.join_queue(
        store,
        ACTOR,
        code="Q-OLD",
        piece_ref="D1",
        kind="bisque",
        on="2026-01-20",
        valid_days=30,
    )
    seed_glazed_piece(store, code="G1")  # glazed but not queued: pipeline
    plan = planner.capacity_plan(store, weeks=2, on=START)
    assert plan["total_slots_in_horizon"] == 0
    assert plan["unprojected_pieces"] == 1
    assert any("maintenance" in w for w in plan["warnings"])
    assert any("already expired: Q-OLD" in w for w in plan["warnings"])
    assert any("no kiln is available" in w for w in plan["warnings"])
    pipeline = {p["next_kind"]: p["pieces"] for p in plan["pipeline_not_queued"]}
    assert pipeline == {"bisque": 0, "glaze": 1}


def test_validation() -> None:
    store = seeded()
    with pytest.raises(ValidationError):
        planner.capacity_plan(store, weeks=0, on=START)
    with pytest.raises(ValidationError):
        planner.capacity_plan(store, weeks=27, on=START)
    with pytest.raises(ValidationError):
        planner.capacity_plan(store, weeks=2, on=START, turnaround_days=9)
    with pytest.raises(NotFoundError):
        planner.capacity_plan(store, weeks=2, on=START, kiln_down="NOPE")


def test_cli_capacity_text_and_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = str(tmp_path / "cli.db")

    def run(*argv: str) -> int:
        return main(["--db", db, "--actor", ACTOR, *argv])

    assert run("member", "add", "M1", "--name", "Maya") == 0
    assert (
        run(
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
        )
        == 0
    )
    assert (
        run(
            "kiln",
            "add",
            "K1",
            "--name",
            "Main",
            "--power-watts",
            "7000",
            "--shelves",
            "4",
            "--shelf-diameter",
            "500",
            "--chamber-height",
            "650",
        )
        == 0
    )
    capsys.readouterr()
    # Read-only: no actor needed.
    assert main(["--db", db, "planner", "capacity", "--weeks", "2", "--on", START]) == 0
    out = capsys.readouterr().out
    assert "capacity plan" in out and "kiln K1" in out
    assert "no active" not in out  # no demand, so no such warning
    assert (
        main(
            [
                "--db",
                db,
                "--json",
                "planner",
                "capacity",
                "--weeks",
                "2",
                "--on",
                START,
                "--kiln-down",
                "K1",
                "--extra-shift",
            ]
        )
        == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["kiln_down"] == "K1"
    assert payload["extra_shift"] is True
    assert payload["total_slots_in_horizon"] == 0
    assert payload["horizon_weeks"] == 2
