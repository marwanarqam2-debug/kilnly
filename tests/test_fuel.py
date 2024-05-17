"""Propane tanks: deliveries, readings, burn rate and attention."""

from __future__ import annotations

import pytest
from helpers import ACTOR, make_store, seed_kiln, seed_member

from kilnly import fuel
from kilnly.cli import main
from kilnly.errors import ConflictError, NotFoundError, TransitionError, ValidationError
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store, "M1", name="Maya")
    seed_kiln(store, "G1", name="Gas kiln", fuel="gas", power_watts=0)
    seed_kiln(store, "E1")
    return store


def add(store: Store, code: str = "T1", **kw: object) -> dict:
    fields: dict[str, object] = {
        "kiln_ref": "G1",
        "capacity_tenths_kg": 1000,
        "level_tenths_kg": 800,
        "installed_on": "2026-01-10",
        "last_hydro_on": "2025-06-01",
    }
    fields.update(kw)
    return fuel.add_tank(store, ACTOR, code=code, **fields)  # type: ignore[arg-type]


def test_register_rules() -> None:
    store = seeded()
    tank = add(store)
    assert tank["level_pct"] == 80
    assert tank["status"] == "in_service"
    with pytest.raises(ValidationError, match="propane tank feeds a gas kiln"):
        add(store, "T2", kiln_ref="E1")
    with pytest.raises(ValidationError, match="level"):
        add(store, "T3", level_tenths_kg=2000)
    empty = add(store, "T4", level_tenths_kg=0, last_hydro_on=None)
    assert empty["status"] == "empty"
    assert empty["hydro_due_on"] is None
    with pytest.raises(ConflictError, match="already exists"):
        add(store)
    with pytest.raises(NotFoundError):
        fuel.get_tank(store, "NOPE")
    assert [t["code"] for t in fuel.list_tanks(store, kiln_ref="G1")] == ["T1", "T4"]


def test_delivery_and_reading_rules() -> None:
    store = seeded()
    add(store)
    with pytest.raises(ValidationError, match="overfills"):
        fuel.deliver(store, ACTOR, "T1", amount_tenths_kg=300, on="2026-01-12")
    row = fuel.deliver(
        store, ACTOR, "T1", amount_tenths_kg=200, price_cents=9000, on="2026-01-12"
    )
    assert row["level_after_tenths_kg"] == 1000
    reading = fuel.record_reading(
        store, ACTOR, "T1", level_tenths_kg=700, on="2026-01-22"
    )
    assert reading["consumed_tenths_kg"] == 300
    assert reading["unexplained_gain"] is False
    gain = fuel.record_reading(store, ACTOR, "T1", level_tenths_kg=750, on="2026-01-23")
    assert gain["unexplained_gain"] is True
    with pytest.raises(ValidationError, match="date order"):
        fuel.record_reading(store, ACTOR, "T1", level_tenths_kg=700, on="2026-01-15")
    with pytest.raises(ValidationError, match="level"):
        fuel.record_reading(store, ACTOR, "T1", level_tenths_kg=5000, on="2026-01-24")
    assert len(fuel.list_events(store, "T1")) == 3


def test_hydro_retire_and_attention() -> None:
    store = seeded()
    add(store, level_tenths_kg=100, hydro_interval_days=365)
    attention = fuel.fuel_attention(store, on="2026-07-01")
    assert attention[0]["code"] == "T1"
    assert "low_level" in attention[0]["reasons"]
    assert "hydro_overdue" in attention[0]["reasons"]
    fuel.record_reading(
        store, ACTOR, "T1", level_tenths_kg=90, leak_check_ok=False, on="2026-07-02"
    )
    attention = fuel.fuel_attention(store, on="2026-07-03")
    assert "leak_check_failed" in attention[0]["reasons"]
    tank = fuel.record_hydro(store, ACTOR, "T1", on="2026-07-04")
    assert tank["hydro_due_on"] == "2027-07-04"
    with pytest.raises(ValidationError, match="still holds"):
        fuel.retire_tank(store, ACTOR, "T1", on="2026-07-05")
    fuel.record_reading(store, ACTOR, "T1", level_tenths_kg=0, on="2026-07-06")
    assert fuel.get_tank(store, "T1")["status"] == "empty"
    retired = fuel.retire_tank(store, ACTOR, "T1", on="2026-07-07")
    assert retired["status"] == "retired"
    with pytest.raises(TransitionError, match="already retired"):
        fuel.retire_tank(store, ACTOR, "T1", on="2026-07-08")
    with pytest.raises(TransitionError, match="is retired"):
        fuel.deliver(store, ACTOR, "T1", amount_tenths_kg=10, on="2026-07-09")


def test_burn_report_and_summary() -> None:
    store = seeded()
    add(store)
    fuel.deliver(
        store, ACTOR, "T1", amount_tenths_kg=200, price_cents=10000, on="2026-01-10"
    )
    fuel.record_reading(store, ACTOR, "T1", level_tenths_kg=500, on="2026-01-20")
    report = fuel.burn_report(store)
    tank = report["tanks"][0]
    assert tank["consumed_tenths_kg"] == 500
    assert tank["daily_tenths_kg"] == 50
    assert tank["days_of_supply"] == 10
    assert tank["cents_per_kg"] == 500
    assert report["warnings"]
    summary = fuel.fuel_summary(store, on="2026-01-21")
    assert summary["total_level_tenths_kg"] == 500


def test_cli_round_trip(tmp_path, capsys) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "kilnly.db")
    base = ["--db", db, "--actor", ACTOR]
    assert (
        main(base + ["member", "add", "M1", "--name", "Maya", "--joined", "2026-01-05"])
        == 0
    )
    assert (
        main(
            base
            + [
                "kiln",
                "add",
                "G1",
                "--name",
                "Gas",
                "--fuel",
                "gas",
            ]
        )
        == 0
    )
    assert (
        main(
            base
            + [
                "fuel",
                "add",
                "T1",
                "--kiln",
                "G1",
                "--capacity-tenths-kg",
                "1000",
                "--level-tenths-kg",
                "800",
                "--installed-on",
                "2026-01-10",
            ]
        )
        == 0
    )
    assert (
        main(
            base
            + [
                "fuel",
                "reading",
                "T1",
                "--level-tenths-kg",
                "700",
                "--on",
                "2026-01-20",
            ]
        )
        == 0
    )
    assert (
        main(
            base
            + [
                "fuel",
                "deliver",
                "T1",
                "--amount-tenths-kg",
                "100",
                "--price-cents",
                "5000",
                "--on",
                "2026-01-21",
            ]
        )
        == 0
    )
    assert main(base + ["fuel", "list"]) == 0
    assert main(base + ["fuel", "show", "T1"]) == 0
    assert main(base + ["fuel", "history", "T1"]) == 0
    assert main(base + ["fuel", "attention", "--on", "2026-02-01"]) == 0
    assert main(base + ["fuel", "report"]) == 0
    assert main(base + ["fuel", "summary", "--on", "2026-02-01"]) == 0
    assert "T1" in capsys.readouterr().out
    assert main(base + ["--json", "fuel", "show", "T1"]) == 0
