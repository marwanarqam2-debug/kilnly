"""Sieve: mesh rules, residue arithmetic, pace and verdict gates."""

from __future__ import annotations

import pytest
from helpers import ACTOR, make_store, seed_member

from kilnly import sieve
from kilnly.cli import main
from kilnly.errors import ConflictError, NotFoundError, TransitionError, ValidationError
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store, "M1", name="Maya")
    sieve.add_sieve(
        store,
        ACTOR,
        code="SIEVE80",
        name="Glaze sieve",
        mesh=80,
        diameter_cm=30,
        material="stainless",
        frame="wood",
        service_interval_runs=3,
        acquired_on="2026-01-10",
    )
    return store


def run(store: Store, code: str = "SIEVE80", **overrides) -> dict:  # type: ignore[no-untyped-def]
    # 10 kg of glaze through 80 mesh at 0.70 kg/min expects
    # about 14 minutes; 50 g residue is 0.5%.
    fields = {
        "member_ref": "M1",
        "material_name": "Tenmoku glaze",
        "kind": "glaze",
        "input_kg_tenths": 100,
        "residue_g": 50,
        "minutes": 20,
        "passes": 2,
        "outcome": "clean",
        "on": "2026-03-01",
    }
    fields.update(overrides)
    return sieve.record_run(store, ACTOR, code, **fields)


def test_sieve_registration() -> None:
    store = seeded()
    row = sieve.get_sieve(store, "SIEVE80")
    assert row["status"] == "active"
    assert row["aperture_microns"] == 188
    assert row["service_due"] is False
    with pytest.raises(ValidationError, match="stretches and tears"):
        sieve.add_sieve(
            store,
            ACTOR,
            code="FINE",
            name="Fine nylon",
            mesh=150,
            diameter_cm=30,
            material="nylon",
            frame="plastic",
        )
    with pytest.raises(ValidationError, match="flexes"):
        sieve.add_sieve(
            store,
            ACTOR,
            code="WIDE",
            name="Wide wood",
            mesh=60,
            diameter_cm=50,
            material="stainless",
            frame="wood",
        )
    with pytest.raises(ValidationError, match="work-hardens"):
        sieve.add_sieve(
            store,
            ACTOR,
            code="COARSE",
            name="Coarse brass",
            mesh=30,
            diameter_cm=30,
            material="brass",
            frame="wood",
        )
    with pytest.raises(ValidationError, match="mesh"):
        sieve.add_sieve(
            store,
            ACTOR,
            code="TOOFINE",
            name="Too fine",
            mesh=250,
            diameter_cm=30,
            material="stainless",
            frame="steel",
        )
    with pytest.raises(ValidationError, match="diameter"):
        sieve.add_sieve(
            store,
            ACTOR,
            code="HUGE",
            name="Huge",
            mesh=60,
            diameter_cm=70,
            material="stainless",
            frame="steel",
        )
    with pytest.raises(ConflictError, match="already exists"):
        sieve.add_sieve(
            store,
            ACTOR,
            code="SIEVE80",
            name="Again",
            mesh=80,
            diameter_cm=30,
            material="stainless",
            frame="wood",
        )
    with pytest.raises(NotFoundError):
        sieve.get_sieve(store, "NOPE")


def test_expected_sieving() -> None:
    expected = sieve.expected_sieving(mesh=80, kg_tenths=100)
    assert expected["aperture_microns"] == 188
    assert expected["rate_kg_per_min"] == 0.7
    assert expected["estimated_minutes"] == 15
    assert expected["residue_allowance_g"] == 200
    coarse = sieve.expected_sieving(mesh=30, kg_tenths=100)
    assert coarse["aperture_microns"] == 500
    assert coarse["estimated_minutes"] == 5


def test_run_rules() -> None:
    store = seeded()
    row = run(store)
    assert row["outcome"] == "clean"
    assert row["residue_tenths_pct"] == 5
    assert sieve.get_sieve(store, "SIEVE80")["runs_since_service"] == 1
    with pytest.raises(ValidationError, match="faster than"):
        run(store, minutes=10)
    with pytest.raises(ValidationError, match="not sieving"):
        run(store, residue_g=6000, outcome="blinded")
    with pytest.raises(ValidationError, match="slow run"):
        run(store, residue_g=300)
    with pytest.raises(ValidationError, match="clean run"):
        run(store, outcome="slow")
    with pytest.raises(ValidationError, match="blinded run"):
        run(store, residue_g=1500, outcome="slow")
    with pytest.raises(ValidationError, match="slow run"):
        run(store, minutes=30)
    with pytest.raises(ValidationError, match="passes"):
        run(store, passes=6)
    slow = run(store, outcome="slow", residue_g=300)
    assert slow["residue_tenths_pct"] == 30
    blinded = run(store, outcome="blinded", minutes=60)
    assert blinded["outcome"] == "blinded"
    assert len(sieve.list_runs(store, "SIEVE80")) == 3
    assert len(sieve.list_runs(store, "SIEVE80", outcome="clean")) == 1
    assert sieve.list_runs(store, "SIEVE80", outcome="slow")[0]["outcome"] == "slow"


def test_kind_mesh_gates() -> None:
    store = seeded()
    sieve.add_sieve(
        store,
        ACTOR,
        code="SIEVE30",
        name="Reclaim sieve",
        mesh=30,
        diameter_cm=40,
        material="nylon",
        frame="plastic",
    )
    with pytest.raises(ValidationError, match="glaze wants"):
        run(store, "SIEVE30", minutes=6)
    with pytest.raises(ValidationError, match="slip wants"):
        run(store, "SIEVE30", kind="slip", minutes=6)
    clay = run(store, "SIEVE30", kind="clay", material_name="Reclaim", minutes=6)
    assert clay["outcome"] == "clean"


def test_service_gate_and_status() -> None:
    store = seeded()
    for _ in range(3):
        run(store)
    assert sieve.get_sieve(store, "SIEVE80")["service_due"] is True
    with pytest.raises(TransitionError, match="interval"):
        run(store)
    serviced = sieve.service_sieve(store, ACTOR, "SIEVE80", on="2026-03-05")
    assert serviced["runs_since_service"] == 0
    assert serviced["last_service_on"] == "2026-03-05"
    run(store)
    sieve.set_sieve_status(store, ACTOR, "SIEVE80", status="maintenance")
    with pytest.raises(TransitionError, match="maintenance"):
        run(store)
    sieve.set_sieve_status(store, ACTOR, "SIEVE80", status="retired")
    with pytest.raises(TransitionError, match="retirement"):
        sieve.set_sieve_status(store, ACTOR, "SIEVE80", status="active")
    with pytest.raises(TransitionError, match="retired"):
        sieve.service_sieve(store, ACTOR, "SIEVE80", on="2026-03-06")


def test_attention_report_summary() -> None:
    store = seeded()
    sieve.add_sieve(
        store,
        ACTOR,
        code="SIEVE60",
        name="Idle sieve",
        mesh=60,
        diameter_cm=30,
        material="nylon",
        frame="plastic",
        acquired_on="2023-01-01",
    )
    for _ in range(3):
        run(store, outcome="slow", residue_g=300)
    attention = sieve.sieves_attention(store, on="2026-03-10")
    by_code = {row["code"]: row["reasons"] for row in attention}
    assert "service_due" in by_code["SIEVE80"]
    sieve.service_sieve(store, ACTOR, "SIEVE80", on="2026-03-02")
    run(store, outcome="blinded", residue_g=1500)
    run(store, outcome="slow", minutes=30)
    sieve.add_sieve(
        store,
        ACTOR,
        code="SIEVE100",
        name="Fine sieve",
        mesh=100,
        diameter_cm=25,
        material="stainless",
        frame="steel",
        service_interval_runs=5,
    )
    for _ in range(4):
        run(store, "SIEVE100", minutes=25)
    attention = sieve.sieves_attention(store, on="2026-03-10")
    by_code = {row["code"]: row["reasons"] for row in attention}
    assert "poor_run_record" in by_code["SIEVE80"]
    assert "service_nearly_due" in by_code["SIEVE100"]
    assert "never_used" in by_code["SIEVE60"]
    assert "unserviced_over_two_years" in by_code["SIEVE60"]
    report = sieve.sieves_report(store)
    assert report["warnings"]
    assert {row["outcome"] for row in report["outcomes"]} == {
        "clean",
        "slow",
        "blinded",
    }
    summary = sieve.sieves_summary(store, on="2026-03-10")
    assert summary["sieves"] == 3
    assert summary["runs"] == 9
    assert summary["clean_runs"] == 4
    assert summary["input_kg"] == 90.0
    assert set(summary["attention"]) == {"SIEVE80", "SIEVE60", "SIEVE100"}
    assert [row["code"] for row in sieve.list_sieves(store, material="nylon")] == [
        "SIEVE60"
    ]
    assert sieve.list_sieves(store, status="retired") == []


def test_sieve_cli(tmp_path, capsys) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "kilnly.db")
    base = ["--db", db, "--actor", "tester"]
    assert main(base + ["init"]) == 0
    assert main(base + ["member", "add", "M1", "--name", "Maya"]) == 0
    assert (
        main(
            base
            + [
                "sieve",
                "add-sieve",
                "SIEVE80",
                "--name",
                "Glaze sieve",
                "--mesh",
                "80",
                "--diameter-cm",
                "30",
                "--material",
                "stainless",
                "--frame",
                "wood",
            ]
        )
        == 0
    )
    assert (
        main(
            base
            + [
                "sieve",
                "run",
                "SIEVE80",
                "--member",
                "M1",
                "--material-name",
                "Tenmoku glaze",
                "--kind",
                "glaze",
                "--input-kg-tenths",
                "100",
                "--residue-g",
                "50",
                "--minutes",
                "20",
                "--passes",
                "2",
                "--outcome",
                "clean",
                "--on",
                "2026-03-01",
            ]
        )
        == 0
    )
    for argv in (
        ["sieve", "show", "SIEVE80"],
        ["sieve", "expected", "--mesh", "80", "--kg-tenths", "100"],
        ["sieve", "runs", "SIEVE80"],
        ["sieve", "list"],
        ["sieve", "attention", "--on", "2026-03-10"],
        ["sieve", "report"],
        ["sieve", "summary", "--on", "2026-03-10"],
        ["sieve", "service", "SIEVE80", "--on", "2026-03-11"],
        ["sieve", "status", "SIEVE80", "--status", "maintenance"],
    ):
        assert main(base + argv) == 0, argv
    out = capsys.readouterr().out
    assert "SIEVE80" in out
    assert "expected" in out
