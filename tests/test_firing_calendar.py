"""Firing calendar: occupancy windows, clashes, unscheduled loads."""

from __future__ import annotations

import pytest
from helpers import (
    ACTOR,
    make_store,
    seed_bisque_schedule,
    seed_clay,
    seed_glaze,
    seed_kiln,
    seed_member,
    seed_schedule,
)

from kilnly import loads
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


def test_calendar_clash_and_free_days() -> None:
    store = seeded()
    loads.add_load(
        store,
        ACTOR,
        code="L1",
        kiln_ref="K1",
        schedule_ref="BISQUE04",
        planned_on="2026-04-07",
    )
    loads.add_load(
        store,
        ACTOR,
        code="L2",
        kiln_ref="K1",
        schedule_ref="BISQUE04",
        planned_on="2026-04-07",
    )
    loads.add_load(
        store,
        ACTOR,
        code="L3",
        kiln_ref="K1",
        schedule_ref="BISQUE04",
        planned_on="2026-04-20",
    )
    loads.add_load(store, ACTOR, code="L4", kiln_ref="K1", schedule_ref="BISQUE04")
    report = loads.firing_calendar(store, on="2026-04-06", days=14)
    assert len(report) == 1
    kiln = report[0]
    assert kiln["kiln_code"] == "K1"
    assert kiln["unscheduled_loads"] == 1
    assert kiln["clashes"] == 1
    by_code = {row["load_code"]: row for row in kiln["loads"]}
    assert by_code["L1"]["clashes_with"] is None
    assert by_code["L2"]["clashes_with"] == "L1"
    assert by_code["L2"]["earliest_start_on"] == by_code["L1"]["free_on"]
    assert by_code["L3"]["in_window"] is False  # 2026-04-20 is day 14
    assert kiln["verdict"] == "clashes"
    assert kiln["free_days_in_window"] == 14 - kiln["occupied_days_in_window"]
    assert any("no planned date" in w for w in kiln["warnings"])


def test_calendar_empty_and_invalid() -> None:
    store = seeded()
    report = loads.firing_calendar(store, on="2026-04-06", days=7)
    assert report[0]["loads"] == []
    assert report[0]["verdict"] == "has_space"
    assert report[0]["free_days_in_window"] == 7
    with pytest.raises(ValidationError, match="days"):
        loads.firing_calendar(store, on="2026-04-06", days=0)
    with pytest.raises(ValidationError, match="days"):
        loads.firing_calendar(store, on="2026-04-06", days=91)
    only = loads.firing_calendar(store, on="2026-04-06", kiln_ref="K1")
    assert [row["kiln_code"] for row in only] == ["K1"]
