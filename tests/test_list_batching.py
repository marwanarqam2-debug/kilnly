"""List functions batch their lookups instead of querying per row.

The grade review flagged N+1 decoration in the list paths; these
tests count SELECT statements so the batching cannot regress
silently as rows grow.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from helpers import ACTOR, make_store, seed_clay, seed_glaze, seed_member

from kilnly import glazes, kilns, pieces, schedules
from kilnly.store import Store


def count_selects(store: Store, call: Callable[[], Any]) -> tuple[Any, int]:
    statements: list[str] = []
    store.conn.set_trace_callback(statements.append)
    try:
        result = call()
    finally:
        store.conn.set_trace_callback(None)
    selects = [s for s in statements if s.lstrip().upper().startswith("SELECT")]
    return result, len(selects)


def test_list_pieces_batches_member_clay_and_glaze_lookups() -> None:
    store = make_store()
    seed_member(store)
    seed_clay(store)
    seed_glaze(store)
    for index in range(12):
        pieces.add_piece(
            store,
            ACTOR,
            code=f"P{index}",
            member_ref="M1",
            clay_ref="STONE6",
            form="mug",
            thickness_mm=6,
            height_mm=95,
            diameter_mm=85,
            weight_grams=350,
            thrown_on="2026-03-01",
        )
    rows, selects = count_selects(store, lambda: pieces.list_pieces(store))
    assert len(rows) == 12
    assert rows[0]["member_code"] == "M1"
    assert rows[0]["clay_code"] == "STONE6"
    # One query for the pieces plus one batched lookup per relation,
    # independent of how many pieces exist.
    assert selects <= 4


def test_list_glazes_batches_ingredients() -> None:
    store = make_store()
    for index in range(8):
        seed_glaze(store, code=f"G{index}")
    rows, selects = count_selects(store, lambda: glazes.list_glazes(store))
    assert len(rows) == 8
    assert all(len(row["ingredients"]) == 4 for row in rows)
    assert all(row["recipe_tenths"] == 1000 for row in rows)
    assert selects <= 2


def test_list_schedules_batches_segments() -> None:
    store = make_store()
    for index in range(8):
        schedules.add_schedule(
            store,
            ACTOR,
            code=f"S{index}",
            name=f"Schedule {index}",
            kind="glaze",
            target_cone="6",
        )
        schedules.add_segment(
            store,
            ACTOR,
            f"S{index}",
            ramp_c_per_hour=150,
            target_c=1220,
            hold_minutes=10,
        )
    rows, selects = count_selects(store, lambda: schedules.list_schedules(store))
    assert len(rows) == 8
    assert all(len(row["segments"]) == 1 for row in rows)
    assert selects <= 2


def test_list_kilns_is_a_single_query() -> None:
    store = make_store()
    for index in range(8):
        kilns.add_kiln(
            store,
            ACTOR,
            code=f"K{index}",
            name=f"Kiln {index}",
            fuel="electric",
            capacity_litres=200,
            power_watts=7000,
            max_cone="10",
        )
    rows, selects = count_selects(store, lambda: kilns.list_kilns(store))
    assert len(rows) == 8
    assert all("service_due_on" in row for row in rows)
    assert selects == 1
