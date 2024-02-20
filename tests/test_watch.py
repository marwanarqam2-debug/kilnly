"""Firing watch: shifts, check-ins, handovers, coverage gaps."""

from __future__ import annotations

import pytest
from helpers import (
    ACTOR,
    make_store,
    seed_bisque_schedule,
    seed_clay,
    seed_drying_piece,
    seed_kiln,
    seed_member,
)

from kilnly import firings, loads, watch
from kilnly.cli import main
from kilnly.errors import ConflictError, TransitionError, ValidationError
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store, "M1", name="Maya")
    seed_member(store, "M2", name="Omar")
    seed_clay(store)
    seed_kiln(store)
    seed_bisque_schedule(store)
    seed_drying_piece(store, code="P1")
    loads.add_load(store, ACTOR, code="L1", kiln_ref="K1", schedule_ref="BISQUE04")
    loads.add_piece(store, ACTOR, "L1", piece_ref="P1", on="2026-03-06")
    loads.mark_ready(store, ACTOR, "L1")
    firings.start_firing(
        store, ACTOR, code="F1", load_ref="L1", started_on="2026-03-07"
    )
    return store


def shift(
    store: Store,
    code: str,
    member: str,
    start: str,
    end: str,
    role: str = "relief",
) -> dict:
    return watch.add_shift(
        store,
        ACTOR,
        code=code,
        firing_ref="F1",
        member_ref=member,
        starts_at=start,
        ends_at=end,
        role=role,
    )


def test_shift_rules() -> None:
    store = seeded()
    row = shift(store, "S1", "M1", "2026-03-07T08:00", "2026-03-07T14:00", role="lead")
    assert row["minutes"] == 360
    with pytest.raises(ConflictError, match="already rostered"):
        shift(store, "S2", "M1", "2026-03-07T13:00", "2026-03-07T18:00")
    with pytest.raises(ValidationError, match="at most 12 hours"):
        shift(store, "S3", "M2", "2026-03-07T08:00", "2026-03-07T21:00")
    with pytest.raises(ValidationError, match="end after it starts"):
        shift(store, "S4", "M2", "2026-03-07T14:00", "2026-03-07T14:00")
    # Back-to-back relief for the same member is fine.
    shift(store, "S5", "M1", "2026-03-07T14:00", "2026-03-07T18:00")


def test_checkins_and_handover() -> None:
    store = seeded()
    shift(store, "S1", "M1", "2026-03-07T08:00", "2026-03-07T14:00", role="lead")
    with pytest.raises(TransitionError, match="on duty"):
        watch.check_in(store, ACTOR, "S1", at="2026-03-07T09:00")
    watch.start_shift(store, ACTOR, "S1")
    row = watch.check_in(
        store, ACTOR, "S1", at="2026-03-07T09:00", note="ramping clean"
    )
    assert row["observation"] == "normal"
    watch.check_in(
        store,
        ACTOR,
        "S1",
        at="2026-03-07T11:00",
        observation="alarm",
        note="vent fan rattling",
    )
    with pytest.raises(ValidationError, match="outside shift"):
        watch.check_in(store, ACTOR, "S1", at="2026-03-07T15:00")
    with pytest.raises(ValidationError, match="handover note"):
        watch.complete_shift(store, ACTOR, "S1")
    row = watch.complete_shift(
        store,
        ACTOR,
        "S1",
        handover_note="cone 08 tipping, vent fan rattles, watch it",
    )
    assert row["status"] == "completed"
    assert row["alarm_count"] == 1


def test_coverage_gaps_and_no_show() -> None:
    store = seeded()
    shift(store, "S1", "M1", "2026-03-07T08:00", "2026-03-07T14:00", role="lead")
    shift(store, "S2", "M2", "2026-03-07T18:00", "2026-03-07T23:00")
    shift(store, "S3", "M1", "2026-03-07T23:00", "2026-03-08T03:00")
    watch.mark_no_show(store, ACTOR, "S3")
    report = watch.coverage_report(store, "F1", at="2026-03-07T20:00")
    assert report["covered_minutes"] == 360 + 300
    assert report["longest_gap_minutes"] == 240
    assert report["gaps"][0]["from"] == "2026-03-07T14:00:00"
    assert report["on_duty"] == ["M2"]
    assert report["no_shows"] == 1


def test_overdue_checkins() -> None:
    store = seeded()
    shift(store, "S1", "M1", "2026-03-07T08:00", "2026-03-07T16:00", role="lead")
    watch.start_shift(store, ACTOR, "S1")
    watch.check_in(store, ACTOR, "S1", at="2026-03-07T09:00")
    assert watch.overdue_checkins(store, at="2026-03-07T11:30") == []
    overdue = watch.overdue_checkins(store, at="2026-03-07T13:00")
    assert len(overdue) == 1
    assert overdue[0]["minutes_since"] == 240
    summary = watch.watch_summary(store)
    assert summary["checkins"] == 1
    assert summary["by_status"] == {"on_duty": 1}


def test_cli_round_trip(tmp_path) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "kilnly.db")
    store = Store(db)
    seed_member(store, "M1", name="Maya")
    seed_clay(store)
    seed_kiln(store)
    seed_bisque_schedule(store)
    seed_drying_piece(store, code="P1")
    loads.add_load(store, ACTOR, code="L1", kiln_ref="K1", schedule_ref="BISQUE04")
    loads.add_piece(store, ACTOR, "L1", piece_ref="P1", on="2026-03-06")
    loads.mark_ready(store, ACTOR, "L1")
    firings.start_firing(
        store, ACTOR, code="F1", load_ref="L1", started_on="2026-03-07"
    )
    store.close()
    base = ["--db", db, "--actor", "maya"]
    assert (
        main(
            base
            + [
                "watch",
                "shift-add",
                "S1",
                "--firing",
                "F1",
                "--member",
                "M1",
                "--starts-at",
                "2026-03-07T08:00",
                "--ends-at",
                "2026-03-07T14:00",
                "--role",
                "lead",
            ]
        )
        == 0
    )
    assert main(base + ["watch", "start", "S1"]) == 0
    assert main(base + ["watch", "check-in", "S1", "--at", "2026-03-07T09:00"]) == 0
    assert (
        main(
            base
            + [
                "--json",
                "watch",
                "coverage",
                "--firing",
                "F1",
                "--at",
                "2026-03-07T10:00",
            ]
        )
        == 0
    )
    assert main(base + ["watch", "complete", "S1", "--handover-note", "all quiet"]) == 0
    assert main(base + ["watch", "summary"]) == 0
