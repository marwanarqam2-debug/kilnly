"""Blunger: solids arithmetic, gravity check, dose and sieve gates."""

from __future__ import annotations

import pytest
from helpers import ACTOR, make_store, seed_member

from kilnly import blunger
from kilnly.cli import main
from kilnly.errors import ConflictError, NotFoundError, TransitionError, ValidationError
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store, "M1", name="Maya")
    blunger.add_blunger(
        store,
        ACTOR,
        code="BLUNG1",
        name="Reclaim blunger",
        tank_litres=400,
        blade="propeller",
        motor_kw_tenths=22,
        max_solids_tenths=550,
        service_interval_batches=3,
        acquired_on="2026-01-10",
    )
    return store


def batch(store: Store, **overrides) -> dict:  # type: ignore[no-untyped-def]
    # 90 kg dry in 110 litres water = 45.0% solids, SG near 1.27,
    # 90 g deflocculant = 1.0 g/kg.
    fields = {
        "member_ref": "M1",
        "clay_name": "Stoneware reclaim",
        "dry_kg_tenths": 900,
        "water_litres_tenths": 1100,
        "deflocculant_g": 90,
        "minutes": 45,
        "specific_gravity_hundredths": 127,
        "sieve_residue_tenths": 10,
        "outcome": "smooth",
        "on": "2026-03-01",
    }
    fields.update(overrides)
    return blunger.record_batch(store, ACTOR, "BLUNG1", **fields)


def test_blunger_registration() -> None:
    store = seeded()
    row = blunger.get_blunger(store, "BLUNG1")
    assert row["status"] == "active"
    assert row["service_due"] is False
    with pytest.raises(ValidationError, match="paddle"):
        blunger.add_blunger(
            store,
            ACTOR,
            code="HUGE",
            name="Huge",
            tank_litres=1200,
            blade="propeller",
            motor_kw_tenths=75,
            max_solids_tenths=500,
        )
    with pytest.raises(ValidationError, match="stalls above"):
        blunger.add_blunger(
            store,
            ACTOR,
            code="THICK",
            name="Thick",
            tank_litres=400,
            blade="propeller",
            motor_kw_tenths=22,
            max_solids_tenths=650,
        )
    with pytest.raises(ValidationError, match="half a kilowatt"):
        blunger.add_blunger(
            store,
            ACTOR,
            code="WEAK",
            name="Weak",
            tank_litres=800,
            blade="paddle",
            motor_kw_tenths=11,
            max_solids_tenths=500,
        )
    with pytest.raises(ConflictError, match="already exists"):
        blunger.add_blunger(
            store,
            ACTOR,
            code="BLUNG1",
            name="Again",
            tank_litres=200,
            blade="propeller",
            motor_kw_tenths=11,
            max_solids_tenths=500,
        )
    with pytest.raises(NotFoundError):
        blunger.get_blunger(store, "NOPE")


def test_expected_slurry() -> None:
    expected = blunger.expected_slurry(dry_kg_tenths=900, solids_tenths=450)
    assert expected["water_litres"] == 110.0
    assert expected["expected_specific_gravity"] == 1.27


def test_batch_rules() -> None:
    store = seeded()
    row = batch(store)
    assert row["outcome"] == "smooth"
    assert row["solids_tenths"] == 450
    assert row["dose_g_per_kg_tenths"] == 10
    assert blunger.get_blunger(store, "BLUNG1")["batches_since_service"] == 1
    with pytest.raises(ValidationError, match="outside the"):
        batch(store, water_litres_tenths=4000, specific_gravity_hundredths=110)
    with pytest.raises(ValidationError, match="does not match"):
        batch(store, specific_gravity_hundredths=150)
    with pytest.raises(ValidationError, match="gels the batch"):
        batch(store, deflocculant_g=900)
    with pytest.raises(ValidationError, match="lumpy, whatever"):
        batch(store, sieve_residue_tenths=80)
    with pytest.raises(ValidationError, match="not a lumpy one"):
        batch(store, outcome="lumpy", sieve_residue_tenths=5)
    with pytest.raises(ValidationError, match="not.*over-deflocculated"):
        batch(store, outcome="over_deflocculated")
    with pytest.raises(ValidationError, match="gel waiting"):
        batch(store, deflocculant_g=360)
    with pytest.raises(ValidationError, match="does not settle"):
        batch(store, outcome="settled")
    with pytest.raises(ValidationError, match="ceiling"):
        # 130 kg in 100 litres = 56.5% solids, SG near 1.34.
        batch(
            store,
            dry_kg_tenths=1300,
            water_litres_tenths=1000,
            specific_gravity_hundredths=134,
            deflocculant_g=130,
        )
    with pytest.raises(ValidationError, match="spill"):
        # 180 kg in 220 litres = 45% solids but 400 litres is the
        # whole tank; go past it.
        batch(store, dry_kg_tenths=2000, water_litres_tenths=2400, deflocculant_g=200)
    with pytest.raises(ValidationError, match="dry cores"):
        batch(store, minutes=5)
    lumpy = batch(store, outcome="lumpy", sieve_residue_tenths=60)
    assert lumpy["outcome"] == "lumpy"
    assert len(blunger.list_batches(store, "BLUNG1")) == 2
    assert len(blunger.list_batches(store, "BLUNG1", outcome="smooth")) == 1
    assert blunger.list_batches(store, "BLUNG1", outcome="settled") == []


def test_service_gate_and_status() -> None:
    store = seeded()
    for _ in range(3):
        batch(store)
    assert blunger.get_blunger(store, "BLUNG1")["service_due"] is True
    with pytest.raises(TransitionError, match="interval"):
        batch(store)
    serviced = blunger.service_blunger(store, ACTOR, "BLUNG1", on="2026-03-05")
    assert serviced["batches_since_service"] == 0
    assert serviced["last_service_on"] == "2026-03-05"
    batch(store)
    blunger.set_blunger_status(store, ACTOR, "BLUNG1", status="maintenance")
    with pytest.raises(TransitionError, match="maintenance"):
        batch(store)
    blunger.set_blunger_status(store, ACTOR, "BLUNG1", status="retired")
    with pytest.raises(TransitionError, match="retirement"):
        blunger.set_blunger_status(store, ACTOR, "BLUNG1", status="active")
    with pytest.raises(TransitionError, match="retired"):
        blunger.service_blunger(store, ACTOR, "BLUNG1", on="2026-03-06")


def test_attention_report_summary() -> None:
    store = seeded()
    blunger.add_blunger(
        store,
        ACTOR,
        code="BLUNG2",
        name="Idle blunger",
        tank_litres=200,
        blade="paddle",
        motor_kw_tenths=11,
        max_solids_tenths=600,
        acquired_on="2023-01-01",
    )
    for _ in range(3):
        batch(store, outcome="lumpy", sieve_residue_tenths=60)
    blunger.service_blunger(store, ACTOR, "BLUNG1", on="2026-03-02")
    batch(store, outcome="over_deflocculated", deflocculant_g=360)
    batch(store, outcome="settled", deflocculant_g=0)
    attention = blunger.blungers_attention(store, on="2026-03-10")
    by_code = {row["code"]: row["reasons"] for row in attention}
    assert "poor_batch_record" in by_code["BLUNG1"]
    assert "never_used" in by_code["BLUNG2"]
    assert "unserviced_over_two_years" in by_code["BLUNG2"]
    report = blunger.blungers_report(store)
    assert report["warnings"]
    assert {row["outcome"] for row in report["outcomes"]} == {
        "lumpy",
        "over_deflocculated",
        "settled",
    }
    summary = blunger.blungers_summary(store, on="2026-03-10")
    assert summary["blungers"] == 2
    assert summary["batches"] == 5
    assert summary["smooth_batches"] == 0
    assert set(summary["attention"]) == {"BLUNG1", "BLUNG2"}
    assert [row["code"] for row in blunger.list_blungers(store, blade="paddle")] == [
        "BLUNG2"
    ]
    assert blunger.list_blungers(store, status="retired") == []


def test_blunger_cli(tmp_path, capsys) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "kilnly.db")
    base = ["--db", db, "--actor", "tester"]
    assert main(base + ["init"]) == 0
    assert main(base + ["member", "add", "M1", "--name", "Maya"]) == 0
    assert (
        main(
            base
            + [
                "blunger",
                "add-blunger",
                "BLUNG1",
                "--name",
                "Reclaim blunger",
                "--tank-litres",
                "400",
                "--blade",
                "propeller",
                "--motor-kw-tenths",
                "22",
                "--max-solids-tenths",
                "550",
            ]
        )
        == 0
    )
    assert (
        main(
            base
            + [
                "blunger",
                "batch",
                "BLUNG1",
                "--member",
                "M1",
                "--clay-name",
                "Stoneware reclaim",
                "--dry-kg-tenths",
                "900",
                "--water-litres-tenths",
                "1100",
                "--deflocculant-g",
                "90",
                "--minutes",
                "45",
                "--specific-gravity-hundredths",
                "127",
                "--sieve-residue-tenths",
                "10",
                "--outcome",
                "smooth",
                "--on",
                "2026-03-01",
            ]
        )
        == 0
    )
    for argv in (
        ["blunger", "show", "BLUNG1"],
        ["blunger", "expected", "--dry-kg-tenths", "900", "--solids-tenths", "450"],
        ["blunger", "batches", "BLUNG1"],
        ["blunger", "list"],
        ["blunger", "attention", "--on", "2026-03-10"],
        ["blunger", "report"],
        ["blunger", "summary", "--on", "2026-03-10"],
        ["blunger", "service", "BLUNG1", "--on", "2026-03-11"],
        ["blunger", "status", "BLUNG1", "--status", "maintenance"],
    ):
        assert main(base + argv) == 0, argv
    out = capsys.readouterr().out
    assert "BLUNG1" in out
    assert "expected" in out
