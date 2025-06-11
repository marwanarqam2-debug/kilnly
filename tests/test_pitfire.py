"""Pit firing: clearance, load, weather, temperature and cleaning gates."""

from __future__ import annotations

import pytest
from helpers import ACTOR, make_store, seed_member

from kilnly import pitfire
from kilnly.cli import main
from kilnly.errors import ConflictError, NotFoundError, TransitionError, ValidationError
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store, "M1", name="Maya")
    pitfire.add_site(
        store,
        ACTOR,
        code="PIT1",
        name="Back field pit",
        kind="pit",
        lining="brick",
        diameter_mm=1200,
        depth_mm=600,
        clearance_m=12,
        capacity_pieces=10,
        cleaning_interval_firings=3,
        acquired_on="2026-01-10",
    )
    return store


def fire(store: Store, **overrides) -> dict:  # type: ignore[no-untyped-def]
    fields = {
        "member_ref": "M1",
        "fuel": "sawdust",
        "fuel_kg_tenths": 250,
        "pieces": 8,
        "ware_use": "decorative",
        "peak_temp_c": 850,
        "duration_hours": 14,
        "weather": "dry",
        "wind": "calm",
        "outcome": "flashed_smoked",
        "on": "2026-03-01",
    }
    fields.update(overrides)
    return pitfire.record_firing(store, ACTOR, "PIT1", **fields)


def test_site_registration() -> None:
    store = seeded()
    site = pitfire.get_site(store, "PIT1")
    assert site["status"] == "active"
    assert site["cleaning_due"] is False
    assert site["floor_capacity_pieces"] == 12
    with pytest.raises(ValidationError, match="clearance"):
        pitfire.add_site(
            store,
            ACTOR,
            code="NEAR",
            name="Too near",
            kind="pit",
            lining="sand",
            diameter_mm=1000,
            depth_mm=500,
            clearance_m=2,
            capacity_pieces=8,
        )
    with pytest.raises(ValidationError, match="steel"):
        pitfire.add_site(
            store,
            ACTOR,
            code="BAR1",
            name="Clay barrel",
            kind="barrel",
            lining="brick",
            diameter_mm=600,
            depth_mm=900,
            clearance_m=10,
            capacity_pieces=3,
        )
    with pytest.raises(ValidationError, match="starves of air"):
        pitfire.add_site(
            store,
            ACTOR,
            code="DEEP",
            name="Well",
            kind="pit",
            lining="none",
            diameter_mm=600,
            depth_mm=900,
            clearance_m=10,
            capacity_pieces=3,
        )
    with pytest.raises(ValidationError, match="floor holds"):
        pitfire.add_site(
            store,
            ACTOR,
            code="FULL",
            name="Overstated",
            kind="pit",
            lining="sand",
            diameter_mm=600,
            depth_mm=400,
            clearance_m=10,
            capacity_pieces=20,
        )
    with pytest.raises(ConflictError, match="already exists"):
        pitfire.add_site(
            store,
            ACTOR,
            code="PIT1",
            name="Again",
            kind="pit",
            lining="sand",
            diameter_mm=1000,
            depth_mm=500,
            clearance_m=10,
            capacity_pieces=8,
        )
    with pytest.raises(NotFoundError):
        pitfire.get_site(store, "NOPE")


def test_load_check() -> None:
    store = seeded()
    load = pitfire.load_check(store, "PIT1", pieces=8)
    assert load["fits"] is True
    assert load["capacity_pieces"] == 10
    assert load["fill_pct"] == 80
    assert pitfire.load_check(store, "PIT1", pieces=11)["fits"] is False


def test_firing_rules() -> None:
    store = seeded()
    row = fire(store)
    assert row["outcome"] == "flashed_smoked"
    assert pitfire.get_site(store, "PIT1")["firings_since_cleaning"] == 1
    with pytest.raises(ValidationError, match="food ware"):
        fire(store, ware_use="food")
    with pytest.raises(ValidationError, match="pit-firing band"):
        fire(store, peak_temp_c=450)
    with pytest.raises(ValidationError, match="pit-firing band"):
        fire(store, peak_temp_c=1250)
    with pytest.raises(ValidationError, match="not a"):
        fire(store, peak_temp_c=1000, duration_hours=3)
    with pytest.raises(ValidationError, match="half a kilo"):
        fire(store, fuel_kg_tenths=30)
    with pytest.raises(ValidationError, match="rain"):
        fire(store, weather="rain")
    with pytest.raises(ValidationError, match="strong wind"):
        fire(store, wind="strong")
    with pytest.raises(ValidationError, match="do not fit"):
        fire(store, pieces=11, fuel_kg_tenths=400)
    garden = fire(store, ware_use="garden", outcome="smoked")
    assert garden["ware_use"] == "garden"
    assert len(pitfire.list_firings(store, "PIT1")) == 2
    assert len(pitfire.list_firings(store, "PIT1", outcome="smoked")) == 1
    assert pitfire.list_firings(store, "PIT1", outcome="cracked") == []


def test_cleaning_gate_and_status() -> None:
    store = seeded()
    for _ in range(3):
        fire(store)
    assert pitfire.get_site(store, "PIT1")["cleaning_due"] is True
    with pytest.raises(TransitionError, match="interval"):
        fire(store)
    cleaned = pitfire.clean_site(store, ACTOR, "PIT1", on="2026-03-05")
    assert cleaned["firings_since_cleaning"] == 0
    assert cleaned["last_cleaned_on"] == "2026-03-05"
    fire(store)
    pitfire.set_site_status(store, ACTOR, "PIT1", status="maintenance")
    with pytest.raises(TransitionError, match="maintenance"):
        fire(store)
    pitfire.set_site_status(store, ACTOR, "PIT1", status="retired")
    with pytest.raises(TransitionError, match="retirement is final"):
        pitfire.set_site_status(store, ACTOR, "PIT1", status="active")
    with pytest.raises(TransitionError, match="retired"):
        pitfire.clean_site(store, ACTOR, "PIT1", on="2026-03-06")


def test_attention_report_summary() -> None:
    store = seeded()
    pitfire.add_site(
        store,
        ACTOR,
        code="BAR1",
        name="Old barrel",
        kind="barrel",
        lining="steel",
        diameter_mm=600,
        depth_mm=900,
        clearance_m=10,
        capacity_pieces=3,
        acquired_on="2024-01-01",
    )
    for _ in range(3):
        fire(store, outcome="cracked")
    pitfire.clean_site(store, ACTOR, "PIT1", on="2026-03-02")
    fire(store, outcome="underfired")
    attention = pitfire.sites_attention(store, on="2026-03-10")
    by_code = {row["code"]: row["reasons"] for row in attention}
    assert "poor_firing_record" in by_code["PIT1"]
    assert "never_fired" in by_code["BAR1"]
    assert "uncleaned_over_a_year" in by_code["BAR1"]
    report = pitfire.sites_report(store)
    assert report["warnings"]
    assert {row["outcome"] for row in report["outcomes"]} == {
        "cracked",
        "underfired",
    }
    summary = pitfire.sites_summary(store, on="2026-03-10")
    assert summary["sites"] == 2
    assert summary["firings"] == 4
    assert summary["pieces_fired"] == 32
    assert set(summary["attention"]) == {"PIT1", "BAR1"}
    assert [row["code"] for row in pitfire.list_sites(store, kind="barrel")] == ["BAR1"]
    assert pitfire.list_sites(store, status="retired") == []


def test_pitfire_cli(tmp_path, capsys) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "kilnly.db")
    base = ["--db", db, "--actor", "tester"]
    assert main(base + ["init"]) == 0
    assert main(base + ["member", "add", "M1", "--name", "Maya"]) == 0
    assert (
        main(
            base
            + [
                "pitfire",
                "add-site",
                "PIT1",
                "--name",
                "Back field pit",
                "--kind",
                "pit",
                "--lining",
                "brick",
                "--diameter-mm",
                "1200",
                "--depth-mm",
                "600",
                "--clearance-m",
                "12",
                "--capacity-pieces",
                "10",
            ]
        )
        == 0
    )
    assert (
        main(
            base
            + [
                "pitfire",
                "firing",
                "PIT1",
                "--member",
                "M1",
                "--fuel",
                "sawdust",
                "--fuel-kg-tenths",
                "250",
                "--pieces",
                "8",
                "--ware-use",
                "decorative",
                "--peak-temp-c",
                "850",
                "--duration-hours",
                "14",
                "--weather",
                "dry",
                "--wind",
                "calm",
                "--outcome",
                "flashed_smoked",
                "--on",
                "2026-03-01",
            ]
        )
        == 0
    )
    for argv in (
        ["pitfire", "show", "PIT1"],
        ["pitfire", "load", "PIT1", "--pieces", "8"],
        ["pitfire", "firings", "PIT1"],
        ["pitfire", "list"],
        ["pitfire", "attention", "--on", "2026-03-10"],
        ["pitfire", "report"],
        ["pitfire", "summary", "--on", "2026-03-10"],
        ["pitfire", "clean", "PIT1", "--on", "2026-03-11"],
        ["pitfire", "status", "PIT1", "--status", "maintenance"],
    ):
        assert main(base + argv) == 0, argv
    out = capsys.readouterr().out
    assert "PIT1" in out
    assert "fits" in out
