"""Thermocouple calibration: offsets, verdicts and drift."""

from __future__ import annotations

import pytest
from helpers import ACTOR, make_store, seed_kiln, seed_member

from kilnly import calibration
from kilnly.cli import main
from kilnly.errors import NotFoundError, TransitionError, ValidationError
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store, "M1", name="Maya")
    seed_kiln(store)
    return store


def fit(store: Store, code: str = "TC1", **kw: object) -> dict:
    fields: dict[str, object] = {
        "kiln_ref": "K1",
        "zone": "top",
        "installed_on": "2026-01-10",
        "interval_days": 180,
    }
    fields.update(kw)
    return calibration.add_sensor(store, ACTOR, code=code, **fields)  # type: ignore[arg-type]


def test_fit_rules() -> None:
    store = seeded()
    sensor = fit(store)
    assert sensor["status"] == "active"
    assert sensor["last_calibrated_on"] is None
    with pytest.raises(ValidationError, match="live top sensor"):
        fit(store, code="TC2")
    with pytest.raises(ValidationError, match="zone"):
        fit(store, code="TC3", zone="roof")
    with pytest.raises(ValidationError, match="sensor type"):
        fit(store, code="TC4", zone="bottom", sensor_type="X")
    other = fit(store, code="TC5", zone="bottom", sensor_type="s")
    assert other["sensor_type"] == "S"
    with pytest.raises(NotFoundError):
        calibration.get_sensor(store, "NOPE")


def test_calibration_verdicts_and_correction() -> None:
    store = seeded()
    fit(store)
    ok = calibration.calibrate(
        store,
        ACTOR,
        "TC1",
        method="ice_point",
        reference_c=0,
        reading_c=-3,
        on="2026-01-12",
    )
    assert ok["offset_c"] == 3
    assert ok["verdict"] == "pass"
    assert ok["calibration_due_on"] == "2026-07-11"
    corrected = calibration.correct_reading(store, "TC1", raw_c=1220)
    assert corrected["corrected_c"] == 1223
    adjust = calibration.calibrate(
        store,
        ACTOR,
        "TC1",
        method="cone_reference",
        reference_c=1222,
        reading_c=1204,
        on="2026-07-01",
    )
    assert adjust["verdict"] == "adjust"
    assert adjust["offset_c"] == 18
    assert calibration.correct_reading(store, "TC1", raw_c=1204)["corrected_c"] == 1222
    replace = calibration.calibrate(
        store,
        ACTOR,
        "TC1",
        method="reference_probe",
        reference_c=1000,
        reading_c=955,
        on="2027-01-05",
    )
    assert replace["verdict"] == "replace"
    assert replace["sensor_status"] == "replace_due"
    with pytest.raises(ValidationError, match="marked for replacement"):
        calibration.correct_reading(store, "TC1", raw_c=1000)
    history = calibration.list_calibrations(store, "TC1")
    assert [h["verdict"] for h in history] == ["pass", "adjust", "replace"]


def test_calibration_validation() -> None:
    store = seeded()
    fit(store)
    with pytest.raises(ValidationError, match="ice_point reference"):
        calibration.calibrate(
            store,
            ACTOR,
            "TC1",
            method="ice_point",
            reference_c=50,
            reading_c=50,
            on="2026-02-01",
        )
    with pytest.raises(ValidationError, match="predates"):
        calibration.calibrate(
            store,
            ACTOR,
            "TC1",
            method="boiling",
            reference_c=100,
            reading_c=99,
            on="2026-01-01",
        )
    calibration.calibrate(
        store,
        ACTOR,
        "TC1",
        method="boiling",
        reference_c=100,
        reading_c=98,
        on="2026-03-01",
    )
    with pytest.raises(ValidationError, match="date order"):
        calibration.calibrate(
            store,
            ACTOR,
            "TC1",
            method="boiling",
            reference_c=100,
            reading_c=98,
            on="2026-02-01",
        )


def test_due_drift_and_retire() -> None:
    store = seeded()
    fit(store, code="TC1", zone="top")
    fit(store, code="TC2", zone="bottom")
    calibration.calibrate(
        store,
        ACTOR,
        "TC1",
        method="ice_point",
        reference_c=0,
        reading_c=0,
        on="2026-01-12",
    )
    calibration.calibrate(
        store,
        ACTOR,
        "TC1",
        method="cone_reference",
        reference_c=1222,
        reading_c=1202,
        on="2026-07-12",
    )
    due = calibration.calibration_due(store, on="2026-08-01")
    reasons = {d["code"]: d["reason"] for d in due}
    assert reasons == {"TC2": "never_calibrated"}
    due_later = calibration.calibration_due(store, on="2027-02-01")
    assert {d["code"]: d["reason"] for d in due_later}["TC1"] == "overdue"
    drift = calibration.drift_report(store)
    tc1 = next(s for s in drift["sensors"] if s["sensor_code"] == "TC1")
    assert tc1["drift_c"] == 20
    assert tc1["drift_per_100_days_tenths"] is not None
    assert any("drifted 20" in w for w in drift["warnings"])
    summary = calibration.calibration_summary(store, on="2026-08-01")
    assert summary["sensors"] == 2
    assert summary["never_calibrated"] == ["TC2"]
    retired = calibration.retire_sensor(store, ACTOR, "TC2", on="2026-08-02")
    assert retired["status"] == "retired"
    with pytest.raises(TransitionError, match="already retired"):
        calibration.retire_sensor(store, ACTOR, "TC2", on="2026-08-03")
    with pytest.raises(TransitionError, match="retired"):
        calibration.calibrate(
            store,
            ACTOR,
            "TC2",
            method="ice_point",
            reference_c=0,
            reading_c=0,
            on="2026-08-04",
        )
    # Retiring frees the zone for a replacement sensor.
    fit(store, code="TC3", zone="bottom", installed_on="2026-08-05")
    assert len(calibration.list_sensors(store, kiln_ref="K1")) == 3
    assert len(calibration.list_sensors(store, status="active")) == 2


def test_uncalibrated_correction_is_identity() -> None:
    store = seeded()
    fit(store)
    result = calibration.correct_reading(store, "TC1", raw_c=900)
    assert result["corrected_c"] == 900
    assert result["calibrated"] is False


def test_thermocouple_cli(tmp_path) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "k.db")
    base = ["--db", db, "--actor", "maya"]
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
                "K1",
                "--name",
                "Main",
                "--fuel",
                "electric",
                "--capacity",
                "140",
                "--max-cone",
                "10",
                "--shelves",
                "4",
                "--shelf-diameter",
                "500",
                "--chamber-height",
                "650",
                "--power-watts",
                "7000",
                "--installed",
                "2025-06-01",
            ]
        )
        == 0
    )
    assert (
        main(
            base
            + [
                "thermocouple",
                "add",
                "TC1",
                "--kiln",
                "K1",
                "--zone",
                "top",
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
                "thermocouple",
                "calibrate",
                "TC1",
                "--method",
                "ice_point",
                "--reference-c",
                "0",
                "--reading-c",
                "-2",
                "--on",
                "2026-01-12",
            ]
        )
        == 0
    )
    assert main(base + ["thermocouple", "correct", "TC1", "--raw-c", "1220"]) == 0
    assert main(base + ["thermocouple", "show", "TC1"]) == 0
    assert main(base + ["thermocouple", "list"]) == 0
    assert main(base + ["thermocouple", "history", "TC1"]) == 0
    assert main(base + ["thermocouple", "due", "--on", "2027-01-01"]) == 0
    assert main(base + ["thermocouple", "drift"]) == 0
    assert main(base + ["thermocouple", "summary", "--on", "2026-06-01"]) == 0
