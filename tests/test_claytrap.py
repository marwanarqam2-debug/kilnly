"""Clay trap: sizing rules, inspection honesty and cleaning gate."""

from __future__ import annotations

import pytest
from helpers import ACTOR, make_store, seed_member

from kilnly import claytrap
from kilnly.cli import main
from kilnly.errors import ConflictError, NotFoundError, TransitionError, ValidationError
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store, "M1", name="Maya")
    claytrap.add_claytrap(
        store,
        ACTOR,
        code="TRAP1",
        name="Sink room trap",
        capacity_litres=120,
        chambers=2,
        material="plastic",
        sinks_served=4,
        service_interval_inspections=3,
        acquired_on="2026-01-10",
    )
    return store


def inspect(store: Store, **overrides) -> dict:  # type: ignore[no-untyped-def]
    fields = {
        "member_ref": "M1",
        "sediment_pct": 40,
        "turbidity_ntu": 30,
        "ph_tenths": 72,
        "flow": "free",
        "outcome": "clear",
        "on": "2026-03-01",
    }
    fields.update(overrides)
    return claytrap.record_inspection(store, ACTOR, "TRAP1", **fields)


def test_claytrap_registration() -> None:
    store = seeded()
    row = claytrap.get_claytrap(store, "TRAP1")
    assert row["status"] == "active"
    assert row["cleaning_due"] is False
    assert row["last_sediment_pct"] == 0
    with pytest.raises(ValidationError, match="undersized"):
        claytrap.add_claytrap(
            store,
            ACTOR,
            code="SMALL",
            name="Small",
            capacity_litres=40,
            chambers=1,
            material="plastic",
            sinks_served=4,
        )
    with pytest.raises(ValidationError, match="partitions"):
        claytrap.add_claytrap(
            store,
            ACTOR,
            code="DIVIDED",
            name="Divided",
            capacity_litres=50,
            chambers=3,
            material="plastic",
            sinks_served=3,
        )
    with pytest.raises(ValidationError, match="cast sensibly"):
        claytrap.add_claytrap(
            store,
            ACTOR,
            code="CAST",
            name="Cast",
            capacity_litres=30,
            chambers=1,
            material="concrete",
            sinks_served=1,
        )
    with pytest.raises(ValidationError, match="corrosion"):
        claytrap.add_claytrap(
            store,
            ACTOR,
            code="RUSTY",
            name="Rusty",
            capacity_litres=400,
            chambers=3,
            material="steel",
            sinks_served=12,
        )
    with pytest.raises(ConflictError, match="already exists"):
        claytrap.add_claytrap(
            store,
            ACTOR,
            code="TRAP1",
            name="Again",
            capacity_litres=60,
            chambers=1,
            material="plastic",
            sinks_served=2,
        )
    with pytest.raises(NotFoundError):
        claytrap.get_claytrap(store, "NOPE")


def test_expected_capacity() -> None:
    expected = claytrap.expected_capacity(sinks_served=4, daily_litres=200)
    assert expected["minimum_capacity_litres"] == 100
    assert expected["capacity_per_sink_litres"] == 25.0
    assert expected["recommended_chambers"] == 2
    assert expected["cleanings_per_year"] == 5
    small = claytrap.expected_capacity(sinks_served=2, daily_litres=60)
    assert small["minimum_capacity_litres"] == 30
    assert small["recommended_chambers"] == 1
    large = claytrap.expected_capacity(sinks_served=6, daily_litres=400)
    assert large["minimum_capacity_litres"] == 200
    assert large["recommended_chambers"] == 3
    assert large["cleanings_per_year"] == 5


def test_inspection_rules() -> None:
    store = seeded()
    row = inspect(store)
    assert row["outcome"] == "clear"
    assert row["sediment_litres_tenths"] == 480
    trap = claytrap.get_claytrap(store, "TRAP1")
    assert trap["inspections_since_cleaning"] == 1
    assert trap["last_sediment_pct"] == 40
    with pytest.raises(ValidationError, match="cloudy, whatever"):
        inspect(store, turbidity_ntu=80)
    with pytest.raises(ValidationError, match="not clearing"):
        inspect(store, sediment_pct=60)
    with pytest.raises(ValidationError, match="not a cloudy one"):
        inspect(store, sediment_pct=20, turbidity_ntu=20, outcome="cloudy")
    with pytest.raises(ValidationError, match="not overdue"):
        inspect(
            store,
            sediment_pct=60,
            turbidity_ntu=80,
            flow="slow",
            outcome="overdue",
        )
    with pytest.raises(ValidationError, match="overdue for"):
        inspect(store, sediment_pct=85, turbidity_ntu=200, flow="slow")
    with pytest.raises(ValidationError, match="overdue for"):
        inspect(
            store,
            sediment_pct=85,
            turbidity_ntu=200,
            flow="slow",
            outcome="cloudy",
        )
    with pytest.raises(ValidationError, match="discharge band"):
        inspect(store, ph_tenths=55)
    with pytest.raises(ValidationError, match="discharge band"):
        inspect(store, ph_tenths=95)
    with pytest.raises(ValidationError, match="check the pipes"):
        inspect(store, flow="blocked")
    with pytest.raises(ValidationError, match="not believable"):
        inspect(store, sediment_pct=95, turbidity_ntu=200, outcome="overdue")
    cloudy = inspect(
        store, sediment_pct=60, turbidity_ntu=80, flow="slow", outcome="cloudy"
    )
    assert cloudy["outcome"] == "cloudy"
    assert len(claytrap.list_inspections(store, "TRAP1")) == 2
    assert len(claytrap.list_inspections(store, "TRAP1", outcome="clear")) == 1
    assert claytrap.list_inspections(store, "TRAP1", outcome="overdue") == []


def test_cleaning_gate_and_status() -> None:
    store = seeded()
    with pytest.raises(ValidationError, match="pointless"):
        claytrap.clean_claytrap(
            store,
            ACTOR,
            "TRAP1",
            on="2026-03-01",
            sediment_kg_tenths=0,
            disposal="reclaim",
        )
    for _ in range(3):
        inspect(store)
    assert claytrap.get_claytrap(store, "TRAP1")["cleaning_due"] is True
    with pytest.raises(TransitionError, match="interval"):
        inspect(store)
    with pytest.raises(ValidationError, match="cannot come out"):
        claytrap.clean_claytrap(
            store,
            ACTOR,
            "TRAP1",
            on="2026-03-05",
            sediment_kg_tenths=2000,
            disposal="landfill",
        )
    with pytest.raises(ValidationError, match="disposal"):
        claytrap.clean_claytrap(
            store,
            ACTOR,
            "TRAP1",
            on="2026-03-05",
            sediment_kg_tenths=500,
            disposal="river",
        )
    cleaned = claytrap.clean_claytrap(
        store,
        ACTOR,
        "TRAP1",
        on="2026-03-05",
        sediment_kg_tenths=500,
        disposal="hazardous",
    )
    assert cleaned["inspections_since_cleaning"] == 0
    assert cleaned["last_cleaned_on"] == "2026-03-05"
    assert cleaned["last_sediment_pct"] == 0
    assert cleaned["cleanings"] == 1
    assert cleaned["sediment_removed_kg_tenths"] == 500
    inspect(store)
    claytrap.set_claytrap_status(store, ACTOR, "TRAP1", status="maintenance")
    with pytest.raises(TransitionError, match="maintenance"):
        inspect(store)
    claytrap.set_claytrap_status(store, ACTOR, "TRAP1", status="retired")
    with pytest.raises(TransitionError, match="retirement"):
        claytrap.set_claytrap_status(store, ACTOR, "TRAP1", status="active")
    with pytest.raises(TransitionError, match="retired"):
        claytrap.clean_claytrap(
            store,
            ACTOR,
            "TRAP1",
            on="2026-03-06",
            sediment_kg_tenths=100,
            disposal="reclaim",
        )


def test_attention_report_summary() -> None:
    store = seeded()
    claytrap.add_claytrap(
        store,
        ACTOR,
        code="TRAP2",
        name="Glaze room trap",
        capacity_litres=60,
        chambers=2,
        material="steel",
        sinks_served=2,
        acquired_on="2025-01-01",
    )
    for _ in range(3):
        inspect(store, sediment_pct=60, turbidity_ntu=80, flow="slow", outcome="cloudy")
    claytrap.clean_claytrap(
        store,
        ACTOR,
        "TRAP1",
        on="2026-03-02",
        sediment_kg_tenths=600,
        disposal="reclaim",
    )
    inspect(store, sediment_pct=60, turbidity_ntu=80, flow="slow", outcome="cloudy")
    inspect(store, sediment_pct=85, turbidity_ntu=200, flow="slow", outcome="overdue")
    inspect(store)
    attention = claytrap.claytraps_attention(store, on="2026-03-10")
    by_code = {row["code"]: row["reasons"] for row in attention}
    assert "poor_inspection_record" in by_code["TRAP1"]
    assert "cleaning_due" in by_code["TRAP1"]
    assert "never_inspected" in by_code["TRAP2"]
    assert "not_cleaned_over_180_days" in by_code["TRAP2"]
    report = claytrap.claytraps_report(store)
    assert report["warnings"]
    assert {row["outcome"] for row in report["outcomes"]} == {
        "clear",
        "cloudy",
        "overdue",
    }
    summary = claytrap.claytraps_summary(store, on="2026-03-10")
    assert summary["clay_traps"] == 2
    assert summary["inspections"] == 6
    assert summary["clear_inspections"] == 1
    assert summary["sediment_removed_kg"] == 60.0
    assert set(summary["attention"]) == {"TRAP1", "TRAP2"}
    assert [
        row["code"] for row in claytrap.list_claytraps(store, material="steel")
    ] == ["TRAP2"]
    assert claytrap.list_claytraps(store, status="retired") == []


def test_claytrap_cli(tmp_path, capsys) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "kilnly.db")
    base = ["--db", db, "--actor", "tester"]
    assert main(base + ["init"]) == 0
    assert main(base + ["member", "add", "M1", "--name", "Maya"]) == 0
    assert (
        main(
            base
            + [
                "claytrap",
                "add-claytrap",
                "TRAP1",
                "--name",
                "Sink room trap",
                "--capacity-litres",
                "120",
                "--chambers",
                "2",
                "--material",
                "plastic",
                "--sinks-served",
                "4",
            ]
        )
        == 0
    )
    assert (
        main(
            base
            + [
                "claytrap",
                "inspect",
                "TRAP1",
                "--member",
                "M1",
                "--sediment-pct",
                "40",
                "--turbidity-ntu",
                "30",
                "--ph-tenths",
                "72",
                "--flow",
                "free",
                "--outcome",
                "clear",
                "--on",
                "2026-03-01",
            ]
        )
        == 0
    )
    for argv in (
        ["claytrap", "show", "TRAP1"],
        ["claytrap", "expected", "--sinks-served", "4", "--daily-litres", "200"],
        ["claytrap", "inspections", "TRAP1"],
        ["claytrap", "list"],
        ["claytrap", "attention", "--on", "2026-03-10"],
        ["claytrap", "report"],
        ["claytrap", "summary", "--on", "2026-03-10"],
        [
            "claytrap",
            "clean",
            "TRAP1",
            "--on",
            "2026-03-11",
            "--sediment-kg-tenths",
            "500",
            "--disposal",
            "reclaim",
        ],
        ["claytrap", "status", "TRAP1", "--status", "maintenance"],
    ):
        assert main(base + argv) == 0, argv
    out = capsys.readouterr().out
    assert "TRAP1" in out
    assert "expected" in out
