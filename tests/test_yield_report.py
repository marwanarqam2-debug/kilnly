"""Yield report: severity-weighted fault rates by kiln/clay/glaze."""

from __future__ import annotations

import pytest
from helpers import (
    ACTOR,
    make_store,
    seed_bisque_schedule,
    seed_clay,
    seed_drying_piece,
    seed_glaze,
    seed_kiln,
    seed_member,
    seed_schedule,
)

from kilnly import firings, loads
from kilnly.errors import ValidationError
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store)
    seed_clay(store)
    seed_glaze(store)
    seed_kiln(store)
    seed_schedule(store)
    seed_bisque_schedule(store)
    return store


def fired(store: Store, index: int, *, witness: str = "04") -> None:
    seed_drying_piece(store, code=f"P{index}")
    loads.add_load(
        store, ACTOR, code=f"L{index}", kiln_ref="K1", schedule_ref="BISQUE04"
    )
    loads.add_piece(store, ACTOR, f"L{index}", piece_ref=f"P{index}", on="2026-03-06")
    loads.mark_ready(store, ACTOR, f"L{index}")
    firings.start_firing(
        store, ACTOR, code=f"F{index}", load_ref=f"L{index}", started_on="2026-03-07"
    )
    firings.complete_firing(
        store, ACTOR, f"F{index}", witness_cone=witness, finished_on="2026-03-08"
    )


def test_yield_weighting_and_attribution() -> None:
    store = seeded()
    for index in range(3):
        fired(store, index, witness="03")
    firings.add_fault(
        store,
        ACTOR,
        "F0",
        kind="cracking",
        severity="ruined",
        piece_ref="P0",
        on="2026-03-08",
    )
    firings.add_fault(
        store, ACTOR, "F1", kind="pinholing", severity="minor", on="2026-03-08"
    )
    report = firings.yield_report(store)
    assert report["firings"] == 3
    assert report["pieces"] == 3
    assert report["faults"] == 2
    assert report["weighted_faults"] == 11
    assert report["ruined"] == 1
    assert report["verdict"] == "losses_to_investigate"
    kiln = report["by_kiln"][0]
    assert kiln["name"] == "K1"
    assert kiln["small_sample"] is False
    assert kiln["mean_cone_difference_tenths"] == 10
    assert kiln["drift"] == "running_hot"
    assert report["worst_kiln"] == "K1"
    clay = report["by_clay"][0]
    # Only the piece-named fault is clay evidence.
    assert clay["faults"] == 1
    assert clay["ruined"] == 1
    assert report["by_glaze"] == []  # bisque ware carries no glaze yet


def test_yield_window_and_empty() -> None:
    store = seeded()
    report = firings.yield_report(store)
    assert report["verdict"] == "no_firings_in_window"
    assert report["weighted_per_100_tenths"] is None
    fired(store, 0)
    assert firings.yield_report(store, since="2026-04-01")["firings"] == 0
    assert firings.yield_report(store, until="2026-03-07")["firings"] == 1
    with pytest.raises(ValidationError, match="until"):
        firings.yield_report(store, since="2026-04-02", until="2026-04-01")
