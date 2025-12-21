"""Load planner: best-fit shelf packing as a dry run."""

from __future__ import annotations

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

from kilnly import loads
from kilnly.cli import main
from kilnly.errors import ValidationError
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store)
    seed_member(store, code="M2", name="Omar Clay")
    seed_clay(store)
    seed_glaze(store)
    seed_kiln(store)
    seed_schedule(store)
    seed_bisque_schedule(store)
    return store


def test_plan_places_and_prices_without_writing() -> None:
    store = seeded()
    seed_drying_piece(store, code="P1")
    seed_drying_piece(store, code="P2", member_ref="M2")
    plan = loads.plan_load(
        store,
        kiln_ref="K1",
        schedule_ref="BISQUE04",
        piece_refs=["P1", "P2"],
        on="2026-03-06",
    )
    assert plan["piece_count"] == 2
    assert plan["rejected"] == []
    assert plan["total_fee_cents"] > 0
    assert {m["member_code"] for m in plan["members"]} == {"M1", "M2"}
    # A dry run writes nothing: no load exists afterwards.
    assert loads.list_loads(store) == []


def test_plan_refuses_wrong_stage_and_still_drying() -> None:
    store = seeded()
    seed_glazed_piece(store, code="G1")
    seed_drying_piece(store, code="P1")
    plan = loads.plan_load(
        store,
        kiln_ref="K1",
        schedule_ref="BISQUE04",
        piece_refs=["G1", "P1"],
        on="2026-03-03",
    )
    reasons = {r["piece_code"]: r["reason"] for r in plan["rejected"]}
    assert "glazed" in reasons["G1"]
    assert "still drying" in reasons["P1"]
    assert plan["piece_count"] == 0
    assert any("wait" in w for w in plan["warnings"])


def test_plan_overflow_waits_for_next_load() -> None:
    store = seeded()
    # One-shelf kiln, 300mm shelves: usable area holds about four
    # 120mm bowls; the rest must be refused, not crammed.
    seed_kiln(
        store,
        code="K2",
        shelf_count=1,
        shelf_diameter_mm=300,
        chamber_height_mm=300,
    )
    codes = []
    for i in range(8):
        seed_drying_piece(store, code=f"B{i}", diameter_mm=120, height_mm=60)
        codes.append(f"B{i}")
    plan = loads.plan_load(
        store,
        kiln_ref="K2",
        schedule_ref="BISQUE04",
        piece_refs=codes,
        on="2026-03-06",
    )
    assert 0 < plan["piece_count"] < 8
    assert len(plan["rejected"]) == 8 - plan["piece_count"]
    shelf = plan["shelves"][0]
    assert shelf["used_mm2"] <= shelf["usable_mm2"]


def test_plan_rejects_duplicates_and_empty() -> None:
    store = seeded()
    seed_drying_piece(store, code="P1")
    with pytest.raises(ValidationError, match="only once"):
        loads.plan_load(
            store,
            kiln_ref="K1",
            schedule_ref="BISQUE04",
            piece_refs=["P1", "P1"],
            on="2026-03-06",
        )
    with pytest.raises(ValidationError, match="at least one"):
        loads.plan_load(store, kiln_ref="K1", schedule_ref="BISQUE04", piece_refs=[])


def test_plan_cli_is_read_only(tmp_path) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "plan.db")
    assert main(["--db", db, "--actor", ACTOR, "init"]) == 0
    # No actor needed for a plan, but unknown pieces still error.
    code = main(
        [
            "--db",
            db,
            "load",
            "plan",
            "--kiln",
            "K1",
            "--schedule",
            "BISQUE04",
            "P1",
        ]
    )
    assert code != 0
