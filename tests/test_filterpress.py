"""Filter press: solids band, pressure ceiling, mass balance, cloth gate."""

from __future__ import annotations

import pytest
from helpers import ACTOR, make_store, seed_member

from kilnly import filterpress
from kilnly.cli import main
from kilnly.errors import ConflictError, NotFoundError, TransitionError, ValidationError
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store, "M1", name="Maya")
    filterpress.add_press(
        store,
        ACTOR,
        code="PRESS1",
        name="Reclaim press",
        plates=20,
        plate_mm=500,
        max_pressure_tenths=160,
        cloth="polypropylene",
        service_interval_cycles=3,
        acquired_on="2026-01-10",
    )
    return store


def cycle(store: Store, **overrides) -> dict:  # type: ignore[no-untyped-def]
    fields = {
        "member_ref": "M1",
        "clay_name": "Stoneware reclaim",
        "slurry_litres_tenths": 2000,
        "solids_tenths": 450,
        "pressure_tenths": 120,
        "minutes": 90,
        "cake_kg_tenths": 1800,
        "cake_moisture_tenths": 240,
        "outcome": "firm",
        "on": "2026-03-01",
    }
    fields.update(overrides)
    return filterpress.record_cycle(store, ACTOR, "PRESS1", **fields)


def test_press_registration() -> None:
    store = seeded()
    press = filterpress.get_press(store, "PRESS1")
    assert press["status"] == "active"
    assert press["service_due"] is False
    with pytest.raises(ValidationError, match="polypropylene"):
        filterpress.add_press(
            store,
            ACTOR,
            code="BIG",
            name="Cotton giant",
            plates=40,
            plate_mm=800,
            max_pressure_tenths=200,
            cloth="cotton",
        )
    with pytest.raises(ConflictError, match="already exists"):
        filterpress.add_press(
            store,
            ACTOR,
            code="PRESS1",
            name="Again",
            plates=10,
            plate_mm=400,
            max_pressure_tenths=120,
            cloth="canvas",
        )
    with pytest.raises(NotFoundError):
        filterpress.get_press(store, "NOPE")


def test_expected_cake() -> None:
    expected = filterpress.expected_cake(
        slurry_litres_tenths=2000,
        solids_tenths=450,
        cake_moisture_tenths=240,
    )
    assert expected["dry_clay_kg"] == 144.0
    assert expected["expected_cake_kg"] == 189.4


def test_cycle_rules() -> None:
    store = seeded()
    row = cycle(store)
    assert row["outcome"] == "firm"
    assert row["recovery_pct"] == 95
    assert filterpress.get_press(store, "PRESS1")["cycles_since_service"] == 1
    with pytest.raises(ValidationError, match="pumpable band"):
        cycle(store, solids_tenths=200)
    with pytest.raises(ValidationError, match="pumpable band"):
        cycle(store, solids_tenths=700)
    with pytest.raises(ValidationError, match="plastic window"):
        cycle(store, cake_moisture_tenths=340, outcome="soft")
    with pytest.raises(ValidationError, match="soft, whatever"):
        cycle(store, cake_moisture_tenths=285)
    with pytest.raises(ValidationError, match="does not create clay"):
        cycle(store, cake_kg_tenths=2600)
    with pytest.raises(ValidationError, match="down the drain"):
        cycle(store, cake_kg_tenths=900)
    with pytest.raises(ValidationError, match="ceiling"):
        cycle(store, pressure_tenths=200)
    with pytest.raises(ValidationError, match="two"):
        cycle(store, minutes=20)
    soft = cycle(store, cake_moisture_tenths=285, outcome="soft", cake_kg_tenths=1900)
    assert soft["outcome"] == "soft"
    assert len(filterpress.list_cycles(store, "PRESS1")) == 2
    assert len(filterpress.list_cycles(store, "PRESS1", outcome="firm")) == 1
    assert filterpress.list_cycles(store, "PRESS1", outcome="cracked") == []


def test_service_gate_and_status() -> None:
    store = seeded()
    for _ in range(3):
        cycle(store)
    assert filterpress.get_press(store, "PRESS1")["service_due"] is True
    with pytest.raises(TransitionError, match="interval"):
        cycle(store)
    serviced = filterpress.service_press(store, ACTOR, "PRESS1", on="2026-03-05")
    assert serviced["cycles_since_service"] == 0
    assert serviced["last_service_on"] == "2026-03-05"
    cycle(store)
    filterpress.set_press_status(store, ACTOR, "PRESS1", status="maintenance")
    with pytest.raises(TransitionError, match="maintenance"):
        cycle(store)
    filterpress.set_press_status(store, ACTOR, "PRESS1", status="retired")
    with pytest.raises(TransitionError, match="retirement is final"):
        filterpress.set_press_status(store, ACTOR, "PRESS1", status="active")
    with pytest.raises(TransitionError, match="retired"):
        filterpress.service_press(store, ACTOR, "PRESS1", on="2026-03-06")


def test_attention_report_summary() -> None:
    store = seeded()
    filterpress.add_press(
        store,
        ACTOR,
        code="PRESS2",
        name="Idle press",
        plates=10,
        plate_mm=400,
        max_pressure_tenths=120,
        cloth="canvas",
        acquired_on="2023-01-01",
    )
    for _ in range(3):
        cycle(store, outcome="cloth_blinded")
    filterpress.service_press(store, ACTOR, "PRESS1", on="2026-03-02")
    cycle(store, outcome="cracked")
    cycle(store, outcome="soft", cake_moisture_tenths=285, cake_kg_tenths=1900)
    attention = filterpress.presses_attention(store, on="2026-03-10")
    by_code = {row["code"]: row["reasons"] for row in attention}
    assert "poor_cake_record" in by_code["PRESS1"]
    assert "never_used" in by_code["PRESS2"]
    assert "unserviced_over_two_years" in by_code["PRESS2"]
    report = filterpress.presses_report(store)
    assert report["warnings"]
    assert {row["outcome"] for row in report["outcomes"]} == {
        "cloth_blinded",
        "cracked",
        "soft",
    }
    summary = filterpress.presses_summary(store, on="2026-03-10")
    assert summary["presses"] == 2
    assert summary["cycles"] == 5
    assert summary["firm_cycles"] == 0
    assert set(summary["attention"]) == {"PRESS1", "PRESS2"}
    assert [row["code"] for row in filterpress.list_presses(store, cloth="canvas")] == [
        "PRESS2"
    ]
    assert filterpress.list_presses(store, status="retired") == []


def test_filterpress_cli(tmp_path, capsys) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "kilnly.db")
    base = ["--db", db, "--actor", "tester"]
    assert main(base + ["init"]) == 0
    assert main(base + ["member", "add", "M1", "--name", "Maya"]) == 0
    assert (
        main(
            base
            + [
                "filterpress",
                "add-press",
                "PRESS1",
                "--name",
                "Reclaim press",
                "--plates",
                "20",
                "--plate-mm",
                "500",
                "--max-pressure-tenths",
                "160",
                "--cloth",
                "polypropylene",
            ]
        )
        == 0
    )
    assert (
        main(
            base
            + [
                "filterpress",
                "cycle",
                "PRESS1",
                "--member",
                "M1",
                "--clay-name",
                "Stoneware reclaim",
                "--slurry-litres-tenths",
                "2000",
                "--solids-tenths",
                "450",
                "--pressure-tenths",
                "120",
                "--minutes",
                "90",
                "--cake-kg-tenths",
                "1800",
                "--cake-moisture-tenths",
                "240",
                "--outcome",
                "firm",
                "--on",
                "2026-03-01",
            ]
        )
        == 0
    )
    for argv in (
        ["filterpress", "show", "PRESS1"],
        [
            "filterpress",
            "expected",
            "--slurry-litres-tenths",
            "2000",
            "--solids-tenths",
            "450",
            "--cake-moisture-tenths",
            "240",
        ],
        ["filterpress", "cycles", "PRESS1"],
        ["filterpress", "list"],
        ["filterpress", "attention", "--on", "2026-03-10"],
        ["filterpress", "report"],
        ["filterpress", "summary", "--on", "2026-03-10"],
        ["filterpress", "service", "PRESS1", "--on", "2026-03-11"],
        ["filterpress", "status", "PRESS1", "--status", "maintenance"],
    ):
        assert main(base + argv) == 0, argv
    out = capsys.readouterr().out
    assert "PRESS1" in out
    assert "expected" in out
