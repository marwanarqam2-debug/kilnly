"""Stoking and atmosphere log for wood and gas firings."""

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

from kilnly import firings, loads, stoking
from kilnly.cli import main
from kilnly.errors import TransitionError, ValidationError
from kilnly.store import Store


def seeded(fuel: str = "wood") -> Store:
    store = make_store()
    seed_member(store, "M1", name="Maya")
    seed_member(store, "M2", name="Omar")
    seed_clay(store)
    seed_kiln(store, fuel=fuel, power_watts=0 if fuel != "electric" else 7000)
    seed_bisque_schedule(store)
    seed_drying_piece(store, code="P1")
    loads.add_load(store, ACTOR, code="L1", kiln_ref="K1", schedule_ref="BISQUE04")
    loads.add_piece(store, ACTOR, "L1", piece_ref="P1", on="2026-03-06")
    loads.mark_ready(store, ACTOR, "L1")
    firings.start_firing(
        store, ACTOR, code="F1", load_ref="L1", started_on="2026-03-07"
    )
    return store


def log(store: Store, code: str, kind: str, at: str, **kw: object) -> dict:
    fields: dict[str, object] = {
        "firing_ref": "F1",
        "member_ref": "M1",
        "kind": kind,
        "at": at,
    }
    fields.update(kw)
    return stoking.log_event(store, ACTOR, code=code, **fields)  # type: ignore[arg-type]


def test_wood_log_and_report() -> None:
    store = seeded("wood")
    log(store, "E1", "stoke", "2026-03-07T08:00", fuel_kg=12.5, temperature_c=600)
    log(store, "E2", "stoke", "2026-03-07T08:40", fuel_kg=10, temperature_c=800)
    log(store, "E3", "damper", "2026-03-07T09:00", setting_pct=40)
    log(store, "E4", "reduction_start", "2026-03-07T09:10", temperature_c=950)
    with pytest.raises(TransitionError, match="already running"):
        log(store, "E5", "reduction_start", "2026-03-07T09:20")
    log(store, "E6", "stoke", "2026-03-07T11:00", fuel_kg=15, temperature_c=1150)
    log(store, "E7", "salt_soda", "2026-03-07T11:10", temperature_c=1180)
    log(store, "E8", "reduction_end", "2026-03-07T11:40", member_ref="M2")
    report = stoking.atmosphere_report(store, "F1")
    assert report["stokes"] == 3
    assert report["fuel_kg_tenths"] == 375
    assert report["reduction_minutes"] == 150
    assert report["reduction_open"] is False
    assert report["longest_stoke_gap_minutes"] == 140
    assert report["peak_temperature_c"] == 1180
    assert report["crew"] == ["M1", "M2"]
    assert any("stall" in w for w in report["warnings"])
    summary = stoking.stoking_summary(store)
    assert summary["events"] == 7
    assert summary["fuel_kg_tenths"] == 375


def test_event_rules() -> None:
    store = seeded("wood")
    with pytest.raises(ValidationError, match="by weight"):
        log(store, "E1", "stoke", "2026-03-07T08:00")
    with pytest.raises(ValidationError, match="no burner"):
        log(store, "E2", "burner", "2026-03-07T08:00", setting_pct=50)
    with pytest.raises(ValidationError, match="records the new setting"):
        log(store, "E3", "damper", "2026-03-07T08:00")
    with pytest.raises(ValidationError, match="at least 1000"):
        log(store, "E4", "salt_soda", "2026-03-07T08:00", temperature_c=900)
    with pytest.raises(TransitionError, match="not running"):
        log(store, "E5", "reduction_end", "2026-03-07T08:00")
    log(store, "E6", "stoke", "2026-03-07T09:00", fuel_kg=5)
    with pytest.raises(ValidationError, match="time order"):
        log(store, "E7", "stoke", "2026-03-07T08:30", fuel_kg=5)


def test_gas_and_electric() -> None:
    store = seeded("gas")
    log(store, "E1", "burner", "2026-03-07T08:00", setting_pct=60)
    with pytest.raises(ValidationError, match="no stoke"):
        log(store, "E2", "stoke", "2026-03-07T08:10", fuel_kg=5)
    report = stoking.atmosphere_report(store, "F1")
    assert report["burner_moves"] == 1

    store = seeded("electric")
    with pytest.raises(ValidationError, match="electric"):
        log(store, "E1", "damper", "2026-03-07T08:00", setting_pct=50)


def test_open_reduction_warning_and_phase_gate() -> None:
    store = seeded("wood")
    log(store, "E1", "reduction_start", "2026-03-07T08:00", temperature_c=950)
    report = stoking.atmosphere_report(store, "F1")
    assert report["reduction_open"] is True
    assert any("still open" in w for w in report["warnings"])
    firings.begin_cooling(store, ACTOR, "F1")
    with pytest.raises(TransitionError, match="firing phase"):
        log(store, "E2", "stoke", "2026-03-07T12:00", fuel_kg=5)


def test_cli_round_trip(tmp_path: object, capsys: object) -> None:
    # Build the firing through the domain API on a file store, then
    # drive the stoking CLI against the same database.
    db = str(tmp_path / "k.db")  # type: ignore[operator]
    store = Store(db)
    seed_member(store, "M1", name="Maya")
    seed_clay(store)
    seed_kiln(store, fuel="wood", power_watts=0)
    seed_bisque_schedule(store)
    seed_drying_piece(store, code="P1")
    loads.add_load(store, ACTOR, code="L1", kiln_ref="K1", schedule_ref="BISQUE04")
    loads.add_piece(store, ACTOR, "L1", piece_ref="P1", on="2026-03-06")
    loads.mark_ready(store, ACTOR, "L1")
    firings.start_firing(
        store, ACTOR, code="F1", load_ref="L1", started_on="2026-03-07"
    )
    store.close()
    base = ["--db", db, "--actor", "tester"]
    assert (
        main(
            base
            + [
                "stoking",
                "log",
                "E1",
                "--firing",
                "F1",
                "--member",
                "M1",
                "--kind",
                "stoke",
                "--at",
                "2026-03-07T08:00",
                "--fuel-kg",
                "12.5",
                "--temperature-c",
                "600",
            ]
        )
        == 0
    )
    out = capsys.readouterr().out  # type: ignore[attr-defined]
    assert "stoke (12.5 kg, 600 C)" in out
    assert main(["--db", db, "stoking", "report", "--firing", "F1"]) == 0
    assert main(["--db", db, "stoking", "summary"]) == 0
