"""Maintenance and safety: downtime, recurrence, failed checks."""

from __future__ import annotations

import pytest
from helpers import ACTOR, make_store, seed_kiln, seed_member

from kilnly import bookings, kilns, maintenance, shelves
from kilnly.cli import main
from kilnly.errors import NotFoundError, TransitionError, ValidationError
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store)
    seed_kiln(store)
    bookings.add_resource(store, ACTOR, code="W1", name="Wheel 1")
    shelves.add_shelf(store, ACTOR, code="S1", location="north wall")
    return store


def test_downtime_task_takes_kiln_out_and_back() -> None:
    store = seeded()
    task = maintenance.add_task(
        store,
        ACTOR,
        code="K1-ELEM",
        title="Replace elements",
        target_kind="kiln",
        target_ref="K1",
        kind="repair",
        due_on="2026-03-10",
        downtime=True,
    )
    assert task["status"] == "scheduled"
    assert kilns.get_kiln(store, "K1")["status"] == "active"
    maintenance.start_task(store, ACTOR, "K1-ELEM", on="2026-03-10")
    assert kilns.get_kiln(store, "K1")["status"] == "maintenance"
    done = maintenance.complete_task(
        store, ACTOR, "K1-ELEM", cost_cents=18000, on="2026-03-11"
    )
    assert done["status"] == "done"
    assert kilns.get_kiln(store, "K1")["status"] == "active"
    with pytest.raises(TransitionError, match="cannot be completed"):
        maintenance.complete_task(store, ACTOR, "K1-ELEM")


def test_recurring_task_spawns_next_from_completion() -> None:
    store = seeded()
    maintenance.add_task(
        store,
        ACTOR,
        code="K1-TC",
        title="Thermocouple check",
        target_kind="kiln",
        target_ref="K1",
        due_on="2026-03-01",
        interval_days=90,
    )
    done = maintenance.complete_task(store, ACTOR, "K1-TC", on="2026-03-15")
    assert done["next_task_code"] == "K1-TC-2"
    assert done["next_due_on"] == "2026-06-13"
    nxt = maintenance.get_task(store, "K1-TC-2")
    assert nxt["status"] == "scheduled"
    assert nxt["interval_days"] == 90
    done2 = maintenance.complete_task(store, ACTOR, "K1-TC-2", on="2026-06-13")
    assert done2["next_task_code"] == "K1-TC-3"


def test_task_validation_and_cancel_restores_resource() -> None:
    store = seeded()
    with pytest.raises(NotFoundError):
        maintenance.add_task(
            store,
            ACTOR,
            code="X1",
            title="Fix",
            target_kind="kiln",
            target_ref="NOPE",
        )
    with pytest.raises(ValidationError, match="repairs do not recur"):
        maintenance.add_task(
            store,
            ACTOR,
            code="X2",
            title="Fix",
            kind="repair",
            interval_days=30,
        )
    maintenance.add_task(
        store,
        ACTOR,
        code="W1-BELT",
        title="Wheel belt",
        target_kind="resource",
        target_ref="W1",
        kind="repair",
        downtime=True,
        due_on="2026-03-05",
    )
    maintenance.start_task(store, ACTOR, "W1-BELT", on="2026-03-05")
    assert bookings.get_resource(store, "W1")["status"] == "maintenance"
    with pytest.raises(ValidationError, match="needs a note"):
        maintenance.cancel_task(store, ACTOR, "W1-BELT")
    cancelled = maintenance.cancel_task(
        store, ACTOR, "W1-BELT", note="belt was fine, noise was the pedal"
    )
    assert cancelled["status"] == "cancelled"
    assert bookings.get_resource(store, "W1")["status"] == "active"


def test_overdue_and_summary() -> None:
    store = seeded()
    maintenance.add_task(
        store, ACTOR, code="OLD", title="Vent filter", due_on="2026-02-01"
    )
    maintenance.add_task(
        store, ACTOR, code="SOON", title="Pugmill clean", due_on="2026-03-20"
    )
    maintenance.add_task(
        store,
        ACTOR,
        code="DONE1",
        title="Shelf repair",
        target_kind="shelf",
        target_ref="S1",
        kind="repair",
        due_on="2026-02-15",
    )
    maintenance.complete_task(store, ACTOR, "DONE1", cost_cents=4500, on="2026-02-16")
    overdue = maintenance.overdue_tasks(store, on="2026-03-15")
    assert [row["code"] for row in overdue] == ["OLD"]
    assert overdue[0]["days_overdue"] == 42
    upcoming = maintenance.overdue_tasks(store, on="2026-03-15", within_days=7)
    assert [row["code"] for row in upcoming] == ["OLD", "SOON"]
    summary = maintenance.maintenance_summary(store)
    assert summary["open"] == 2
    assert summary["done"] == 1
    assert summary["total_cost_cents"] == 4500
    assert summary["by_target"]["shelf:S1"]["cost_cents"] == 4500


def test_failed_safety_check_opens_repair_task() -> None:
    store = seeded()
    with pytest.raises(ValidationError, match="needs notes"):
        maintenance.record_safety_check(
            store,
            ACTOR,
            area="kiln_room",
            kind="ventilation",
            result="fail",
            on="2026-03-01",
        )
    check = maintenance.record_safety_check(
        store,
        ACTOR,
        area="kiln_room",
        kind="ventilation",
        result="fail",
        on="2026-03-01",
        notes="extractor fan seized",
    )
    assert check["next_due_on"] == "2026-03-31"
    assert check["task_code"] is not None
    task = maintenance.get_task(store, check["task_code"])
    assert task["kind"] == "repair"
    assert task["due_on"] == "2026-03-08"
    passed = maintenance.record_safety_check(
        store,
        ACTOR,
        area="glaze_room",
        kind="eyewash",
        result="pass",
        on="2026-03-01",
    )
    assert passed["next_due_on"] == "2026-05-30"
    assert passed["task_code"] is None


def test_safety_compliance_never_done_and_overdue() -> None:
    store = seeded()
    maintenance.record_safety_check(
        store,
        ACTOR,
        area="kiln_room",
        kind="ventilation",
        result="pass",
        on="2026-01-01",
    )
    compliance = maintenance.safety_compliance(store, on="2026-03-15")
    assert len(compliance) == 24
    vent = next(
        row
        for row in compliance
        if row["area"] == "kiln_room" and row["kind"] == "ventilation"
    )
    assert vent["overdue"]
    assert vent["days_overdue"] == 43
    summary = maintenance.safety_summary(store, on="2026-03-15")
    assert summary["never_done"] == 23
    assert summary["overdue"] == 1
    assert summary["compliant"] == 0
    fresh = maintenance.safety_summary(store, on="2026-01-15")
    assert fresh["compliant"] == 1


def test_maintenance_and_safety_cli(tmp_path, capsys) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "studio.db")
    base = ["--db", db, "--actor", "front-desk"]
    assert main(base + ["init"]) == 0
    assert (
        main(
            base
            + [
                "maintenance",
                "add",
                "VENT",
                "--title",
                "Vent filter",
                "--due",
                "2026-03-01",
                "--interval-days",
                "30",
            ]
        )
        == 0
    )
    assert (
        main(
            base
            + [
                "maintenance",
                "complete",
                "VENT",
                "--cost",
                "12.50",
                "--on",
                "2026-03-02",
            ]
        )
        == 0
    )
    out = capsys.readouterr().out
    assert "next VENT-2 due 2026-04-01" in out
    assert (
        main(
            base
            + [
                "safety",
                "record",
                "--area",
                "kiln_room",
                "--kind",
                "ventilation",
                "--result",
                "fail",
                "--notes",
                "fan seized",
                "--on",
                "2026-03-02",
            ]
        )
        == 0
    )
    assert "repair task SAFE-KILN-ROOM-VENTILATION" in capsys.readouterr().out
    assert main(["--db", db, "safety", "summary", "--on", "2026-03-03"]) == 0
    assert "never done" in capsys.readouterr().out
    assert main(["--db", db, "maintenance", "overdue", "--on", "2026-03-10"]) == 0
    assert "SAFE-KILN-ROOM-VENTILATION" in capsys.readouterr().out
