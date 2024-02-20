"""Kiln lining inspections and relining projects."""

from __future__ import annotations

import pytest
from helpers import ACTOR, make_store, seed_kiln, seed_member

from kilnly import kilns, relining
from kilnly.cli import main
from kilnly.errors import ConflictError, TransitionError, ValidationError
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store, "M1", name="Maya")
    seed_kiln(store)  # K1 electric, max cone 10 by helper default
    return store


def inspect(store: Store, code: str, **kw: object) -> dict:
    fields: dict[str, object] = {
        "kiln_ref": "K1",
        "on": "2026-03-01",
        "bricks_checked": 200,
    }
    fields.update(kw)
    return relining.record_inspection(store, ACTOR, code=code, **fields)  # type: ignore[arg-type]


def test_verdict_bands() -> None:
    assert relining.verdict_for(200, 2, 0, 0) == ("sound", 10)
    assert relining.verdict_for(200, 6, 0, 0)[0] == "monitor"
    assert relining.verdict_for(200, 12, 0, 0)[0] == "repair_soon"
    assert relining.verdict_for(200, 20, 0, 0)[0] == "reline_now"
    # Spalling alone at 5% forces a reline even under 10% damaged.
    assert relining.verdict_for(200, 0, 10, 0)[0] == "reline_now"
    # Mortar loss alone can raise the verdict.
    assert relining.verdict_for(200, 0, 0, 250)[0] == "monitor"
    assert relining.verdict_for(200, 0, 0, 450)[0] == "repair_soon"


def test_inspection_rules_and_due() -> None:
    store = seeded()
    seed_kiln(store, "K2")
    due = relining.inspection_due(store, on="2026-03-01")
    assert {row["reason"] for row in due} == {"never_inspected"}
    row = inspect(store, "I1", cracked=30, spalled=5, inspector_ref="M1")
    assert row["verdict"] == "reline_now"
    assert row["damaged_tenths"] == 175
    assert row["inspector_code"] == "M1"
    with pytest.raises(ValidationError, match="cannot exceed"):
        inspect(store, "I2", cracked=150, spalled=100)
    due = relining.inspection_due(store, on="2026-03-02")
    reasons = {row["kiln_code"]: row["reason"] for row in due}
    assert reasons == {"K1": "reline_now", "K2": "never_inspected"}
    # A sound inspection clears the kiln until the interval passes.
    inspect(store, "I3", kiln_ref="K2", cracked=1)
    due = relining.inspection_due(store, on="2026-03-02")
    assert [row["kiln_code"] for row in due] == ["K1"]
    due = relining.inspection_due(store, on="2026-10-01")
    assert {row["kiln_code"] for row in due} == {"K1", "K2"}


def test_full_reline_needs_evidence() -> None:
    store = seeded()
    with pytest.raises(ValidationError, match="full reline needs"):
        relining.add_project(
            store,
            ACTOR,
            code="R1",
            kiln_ref="K1",
            scope="full",
            planned_on="2026-03-10",
            bricks_planned=180,
        )
    inspect(store, "I1", cracked=25)
    row = relining.add_project(
        store,
        ACTOR,
        code="R1",
        kiln_ref="K1",
        scope="full",
        planned_on="2026-03-10",
        bricks_planned=180,
        budget_cents=200000,
        labour_rate_cents_per_hour=3000,
    )
    assert row["status"] == "planned"
    with pytest.raises(ConflictError, match="already has open"):
        relining.add_project(
            store,
            ACTOR,
            code="R2",
            kiln_ref="K1",
            planned_on="2026-03-11",
            bricks_planned=10,
        )


def test_project_lifecycle_and_costs() -> None:
    store = seeded()
    inspect(store, "I1", cracked=25)
    relining.add_project(
        store,
        ACTOR,
        code="R1",
        kiln_ref="K1",
        scope="full",
        planned_on="2026-03-10",
        bricks_planned=100,
        budget_cents=200000,
        labour_rate_cents_per_hour=3000,
    )
    with pytest.raises(ValidationError, match="before the planned"):
        relining.start_project(store, ACTOR, "R1", on="2026-03-09")
    relining.start_project(store, ACTOR, "R1", on="2026-03-10")
    assert kilns.get_kiln(store, "K1")["status"] == "maintenance"
    with pytest.raises(ValidationError, match="120%"):
        relining.record_work(store, ACTOR, "R1", on="2026-03-11", bricks_laid=121)
    row = relining.record_work(
        store,
        ACTOR,
        "R1",
        on="2026-03-11",
        bricks_laid=110,
        mortar_kg=25.5,
        labour_minutes=600,
        material_cost_cents=90000,
    )
    assert row["labour_cost_cents"] == 30000
    assert row["total_cost_cents"] == 120000
    assert row["budget_variance_cents"] == 80000
    row = relining.begin_curing(store, ACTOR, "R1", on="2026-03-12")
    assert row["cure_ready_on"] == "2026-03-19"  # full lining: 7 days
    with pytest.raises(ValidationError, match="cures until"):
        relining.cure_fire(store, ACTOR, "R1", on="2026-03-15", cone="04", passed=True)
    with pytest.raises(ValidationError, match="needs a note"):
        relining.cure_fire(store, ACTOR, "R1", on="2026-03-19", cone="04", passed=False)
    row = relining.cure_fire(
        store,
        ACTOR,
        "R1",
        on="2026-03-19",
        cone="04",
        passed=False,
        note="mortar slumped on the door arch",
    )
    assert row["status"] == "in_progress"
    assert row["cure_failures"] == 1
    relining.record_work(store, ACTOR, "R1", on="2026-03-20", labour_minutes=120)
    relining.begin_curing(store, ACTOR, "R1", on="2026-03-20")
    relining.cure_fire(store, ACTOR, "R1", on="2026-03-27", cone="04", passed=True)
    row = relining.complete_project(store, ACTOR, "R1", on="2026-03-28")
    assert row["status"] == "completed"
    kiln = kilns.get_kiln(store, "K1")
    assert kiln["status"] == "active"
    assert kiln["last_serviced_on"] == "2026-03-28"
    summary = relining.relining_summary(store, on="2026-03-28")
    assert summary["cure_failures"] == 1
    assert summary["completed_cost_cents"] == row["total_cost_cents"]


def test_cancel_rules() -> None:
    store = seeded()
    relining.add_project(
        store,
        ACTOR,
        code="R1",
        kiln_ref="K1",
        planned_on="2026-03-10",
        bricks_planned=20,
    )
    row = relining.cancel_project(store, ACTOR, "R1", on="2026-03-09")
    assert row["status"] == "cancelled"
    assert kilns.get_kiln(store, "K1")["status"] == "active"
    relining.add_project(
        store,
        ACTOR,
        code="R2",
        kiln_ref="K1",
        planned_on="2026-03-10",
        bricks_planned=20,
    )
    relining.start_project(store, ACTOR, "R2", on="2026-03-10")
    with pytest.raises(ValidationError, match="needs a reason"):
        relining.cancel_project(store, ACTOR, "R2", on="2026-03-11")
    relining.cancel_project(
        store, ACTOR, "R2", on="2026-03-11", reason="brick shipment lost"
    )
    assert kilns.get_kiln(store, "K1")["status"] == "maintenance"
    with pytest.raises(TransitionError, match="cannot cancel"):
        relining.cancel_project(store, ACTOR, "R2", on="2026-03-12")


def test_cli_round_trip(tmp_path: object, capsys: object) -> None:
    db = str(tmp_path / "k.db")  # type: ignore[operator]
    base = ["--db", db, "--actor", "tester"]
    assert main(base + ["init"]) == 0
    assert (
        main(
            base
            + [
                "member",
                "add",
                "M1",
                "--name",
                "Maya",
                "--joined",
                "2026-01-05",
            ]
        )
        == 0
    )
    assert (
        main(
            base
            + [
                "kiln",
                "add",
                "K1",
                "--name",
                "Big Bertha",
                "--fuel",
                "electric",
                "--power-watts",
                "10000",
            ]
        )
        == 0
    )
    assert (
        main(
            base
            + [
                "relining",
                "inspect",
                "I1",
                "--kiln",
                "K1",
                "--on",
                "2026-03-01",
                "--bricks-checked",
                "200",
                "--cracked",
                "25",
                "--inspector",
                "M1",
            ]
        )
        == 0
    )
    out = capsys.readouterr().out  # type: ignore[attr-defined]
    assert "verdict reline_now" in out
    assert main(["--db", db, "relining", "due", "--on", "2026-03-02"]) == 0
    assert main(["--db", db, "relining", "summary", "--on", "2026-03-02"]) == 0
