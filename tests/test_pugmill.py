"""Pugmill: moisture shift, mass balance, vacuum and throughput gates."""

from __future__ import annotations

import pytest
from helpers import ACTOR, make_store, seed_member

from kilnly import pugmill
from kilnly.cli import main
from kilnly.errors import ConflictError, NotFoundError, TransitionError, ValidationError
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store, "M1", name="Maya")
    pugmill.add_mill(
        store,
        ACTOR,
        code="MILL1",
        name="Reclaim mill",
        barrel_mm=100,
        motor_kw_tenths=22,
        deairing=True,
        max_throughput_kg_h=300,
        service_interval_kg_tenths=1400,
        acquired_on="2026-01-10",
    )
    return store


def run(store: Store, **overrides) -> dict:  # type: ignore[no-untyped-def]
    fields = {
        "member_ref": "M1",
        "clay_name": "Stoneware reclaim",
        "input_kg_tenths": 500,
        "input_moisture_tenths": 260,
        "output_kg_tenths": 490,
        "output_moisture_tenths": 250,
        "vacuum_kpa_tenths": 800,
        "minutes": 30,
        "air_pockets": 0,
        "outcome": "smooth",
        "on": "2026-03-01",
    }
    fields.update(overrides)
    return pugmill.record_run(store, ACTOR, "MILL1", **fields)


def test_mill_registration() -> None:
    store = seeded()
    mill = pugmill.get_mill(store, "MILL1")
    assert mill["status"] == "active"
    assert mill["deairing"] is True
    assert mill["service_due"] is False
    with pytest.raises(ValidationError, match="vacuum chamber"):
        pugmill.add_mill(
            store,
            ACTOR,
            code="WEAK",
            name="Weak",
            barrel_mm=100,
            motor_kw_tenths=10,
            deairing=True,
            max_throughput_kg_h=200,
        )
    with pytest.raises(ValidationError, match="folds air"):
        pugmill.add_mill(
            store,
            ACTOR,
            code="BIG",
            name="Big plain",
            barrel_mm=250,
            motor_kw_tenths=40,
            deairing=False,
            max_throughput_kg_h=400,
        )
    with pytest.raises(ValidationError, match="faster than the auger"):
        pugmill.add_mill(
            store,
            ACTOR,
            code="FAST",
            name="Fast",
            barrel_mm=100,
            motor_kw_tenths=22,
            deairing=True,
            max_throughput_kg_h=900,
        )
    with pytest.raises(ConflictError, match="already exists"):
        pugmill.add_mill(
            store,
            ACTOR,
            code="MILL1",
            name="Again",
            barrel_mm=100,
            motor_kw_tenths=22,
            deairing=True,
            max_throughput_kg_h=300,
        )
    with pytest.raises(NotFoundError):
        pugmill.get_mill(store, "NOPE")


def test_expected_output() -> None:
    expected = pugmill.expected_output(
        input_kg_tenths=500,
        input_moisture_tenths=260,
        output_moisture_tenths=250,
    )
    assert expected["dry_clay_kg"] == 37.0
    assert expected["expected_output_kg"] == 49.3


def test_run_rules() -> None:
    store = seeded()
    row = run(store)
    assert row["outcome"] == "smooth"
    assert row["recovery_pct"] == 98
    assert row["throughput_kg_h"] == 98
    assert pugmill.get_mill(store, "MILL1")["kg_since_service_tenths"] == 490
    with pytest.raises(ValidationError, match="plastic window"):
        run(store, input_moisture_tenths=380, output_moisture_tenths=370)
    with pytest.raises(ValidationError, match="does not dry"):
        run(store, output_moisture_tenths=200)
    with pytest.raises(ValidationError, match="not smooth"):
        run(store, air_pockets=3)
    with pytest.raises(ValidationError, match="zero counted"):
        run(store, outcome="air_pockets")
    with pytest.raises(ValidationError, match="not too wet"):
        run(store, outcome="too_wet")
    with pytest.raises(ValidationError, match="not too dry"):
        run(store, outcome="too_dry")
    with pytest.raises(ValidationError, match="does not create clay"):
        run(store, output_kg_tenths=600)
    with pytest.raises(ValidationError, match="plastered inside"):
        run(store, output_kg_tenths=300)
    with pytest.raises(ValidationError, match="rating"):
        run(store, minutes=5)
    with pytest.raises(ValidationError, match="no working vacuum"):
        run(store, vacuum_kpa_tenths=300)
    with pytest.raises(ValidationError, match="luck, not de-airing"):
        run(store, vacuum_kpa_tenths=600)
    pocketed = run(store, outcome="air_pockets", air_pockets=4, vacuum_kpa_tenths=600)
    assert pocketed["outcome"] == "air_pockets"
    assert len(pugmill.list_runs(store, "MILL1")) == 2
    assert len(pugmill.list_runs(store, "MILL1", outcome="smooth")) == 1
    assert pugmill.list_runs(store, "MILL1", outcome="laminated") == []


def test_plain_mill_vacuum_and_service_gate() -> None:
    store = seeded()
    pugmill.add_mill(
        store,
        ACTOR,
        code="PLAIN",
        name="Plain mill",
        barrel_mm=75,
        motor_kw_tenths=11,
        deairing=False,
        max_throughput_kg_h=200,
    )
    with pytest.raises(ValidationError, match="no vacuum chamber"):
        pugmill.record_run(
            store,
            ACTOR,
            "PLAIN",
            member_ref="M1",
            clay_name="Earthenware",
            input_kg_tenths=300,
            input_moisture_tenths=250,
            output_kg_tenths=290,
            output_moisture_tenths=245,
            vacuum_kpa_tenths=800,
            minutes=30,
            air_pockets=0,
            outcome="smooth",
            on="2026-03-01",
        )
    for _ in range(3):
        run(store)
    assert pugmill.get_mill(store, "MILL1")["service_due"] is True
    with pytest.raises(TransitionError, match="since its last service"):
        run(store)
    serviced = pugmill.service_mill(store, ACTOR, "MILL1", on="2026-03-05")
    assert serviced["kg_since_service_tenths"] == 0
    assert serviced["last_service_on"] == "2026-03-05"
    run(store)
    pugmill.set_mill_status(store, ACTOR, "MILL1", status="maintenance")
    with pytest.raises(TransitionError, match="maintenance"):
        run(store)
    pugmill.set_mill_status(store, ACTOR, "MILL1", status="retired")
    with pytest.raises(TransitionError, match="retirement is final"):
        pugmill.set_mill_status(store, ACTOR, "MILL1", status="active")
    with pytest.raises(TransitionError, match="retired"):
        pugmill.service_mill(store, ACTOR, "MILL1", on="2026-03-06")


def test_attention_report_summary() -> None:
    store = seeded()
    pugmill.add_mill(
        store,
        ACTOR,
        code="MILL2",
        name="Idle mill",
        barrel_mm=75,
        motor_kw_tenths=11,
        deairing=False,
        max_throughput_kg_h=200,
        acquired_on="2023-01-01",
    )
    for _ in range(3):
        run(store, outcome="laminated", vacuum_kpa_tenths=600)
    pugmill.service_mill(store, ACTOR, "MILL1", on="2026-03-02")
    run(store, outcome="air_pockets", air_pockets=2, vacuum_kpa_tenths=600)
    run(
        store,
        outcome="too_wet",
        input_moisture_tenths=320,
        output_moisture_tenths=310,
        vacuum_kpa_tenths=600,
    )
    attention = pugmill.mills_attention(store, on="2026-03-10")
    by_code = {row["code"]: row["reasons"] for row in attention}
    assert "poor_log_record" in by_code["MILL1"]
    assert "never_used" in by_code["MILL2"]
    assert "unserviced_over_two_years" in by_code["MILL2"]
    report = pugmill.mills_report(store)
    assert report["warnings"]
    assert {row["outcome"] for row in report["outcomes"]} == {
        "laminated",
        "air_pockets",
        "too_wet",
    }
    summary = pugmill.mills_summary(store, on="2026-03-10")
    assert summary["mills"] == 2
    assert summary["runs"] == 5
    assert summary["smooth_runs"] == 0
    assert set(summary["attention"]) == {"MILL1", "MILL2"}
    assert [row["code"] for row in pugmill.list_mills(store, deairing="no")] == [
        "MILL2"
    ]
    assert pugmill.list_mills(store, status="retired") == []


def test_pugmill_cli(tmp_path, capsys) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "kilnly.db")
    base = ["--db", db, "--actor", "tester"]
    assert main(base + ["init"]) == 0
    assert main(base + ["member", "add", "M1", "--name", "Maya"]) == 0
    assert (
        main(
            base
            + [
                "pugmill",
                "add-mill",
                "MILL1",
                "--name",
                "Reclaim mill",
                "--barrel-mm",
                "100",
                "--motor-kw-tenths",
                "22",
                "--deairing",
                "yes",
                "--max-throughput-kg-h",
                "300",
            ]
        )
        == 0
    )
    assert (
        main(
            base
            + [
                "pugmill",
                "run",
                "MILL1",
                "--member",
                "M1",
                "--clay-name",
                "Stoneware reclaim",
                "--input-kg-tenths",
                "500",
                "--input-moisture-tenths",
                "260",
                "--output-kg-tenths",
                "490",
                "--output-moisture-tenths",
                "250",
                "--vacuum-kpa-tenths",
                "800",
                "--minutes",
                "30",
                "--air-pockets",
                "0",
                "--outcome",
                "smooth",
                "--on",
                "2026-03-01",
            ]
        )
        == 0
    )
    for argv in (
        ["pugmill", "show", "MILL1"],
        [
            "pugmill",
            "expected",
            "--input-kg-tenths",
            "500",
            "--input-moisture-tenths",
            "260",
            "--output-moisture-tenths",
            "250",
        ],
        ["pugmill", "runs", "MILL1"],
        ["pugmill", "list"],
        ["pugmill", "attention", "--on", "2026-03-10"],
        ["pugmill", "report"],
        ["pugmill", "summary", "--on", "2026-03-10"],
        ["pugmill", "service", "MILL1", "--on", "2026-03-11"],
        ["pugmill", "status", "MILL1", "--status", "maintenance"],
    ):
        assert main(base + argv) == 0, argv
    out = capsys.readouterr().out
    assert "MILL1" in out
    assert "expected" in out
