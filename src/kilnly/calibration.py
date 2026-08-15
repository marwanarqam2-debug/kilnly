"""Thermocouple calibration: trusting the number on the controller.

A kiln controller is only as honest as its thermocouple, and
thermocouples drift -- usually reading low as the junction ages, so
the kiln quietly overfires cone after cone while the display says
all is well. Each sensor is registered to a kiln and a zone with a
calibration interval, and each calibration compares its reading
against a known reference: an ice point, boiling water, a
reference probe alongside it, or a witness cone whose bending
temperature is known.

The offset is reference minus reading. Within five degrees the
sensor passes as-is; within twenty-five it stays in service with
the correction applied to every reading taken through it; beyond
that it is marked for replacement and corrected readings are
refused, because extrapolating a failing junction is how ware
melts. Calibration dates run in order per sensor, a retired sensor
takes no new calibrations, and the due report surfaces sensors
never calibrated, overdue, or waiting on replacement. The drift
report compares first and latest offsets so a sensor sliding
toward the limit is visible before it crosses it.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from typing import Any

from . import kilns
from .errors import (
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .pyro import ZONES
from .store import Store, grouped_rows, lookup_code_or_id, rows_by_id, update_row
from .values import now_iso, parse_date, require_choice, require_code, require_range

SENSOR_TYPES = ("K", "S", "R", "N", "J")
STATUSES = ("active", "replace_due", "retired")
METHODS = ("ice_point", "boiling", "reference_probe", "cone_reference")
# Plausible reference temperature per method, degrees C.
REFERENCE_BANDS: dict[str, tuple[int, int]] = {
    "ice_point": (-2, 2),
    "boiling": (90, 101),
    "reference_probe": (0, 1400),
    "cone_reference": (900, 1350),
}
PASS_MAX_OFFSET_C = 5
ADJUST_MAX_OFFSET_C = 25
_SENSOR_COLUMNS = frozenset({"status", "retired_on"})


def _latest_calibration(store: Store, sensor_id: int) -> dict[str, Any] | None:
    return store.one(
        "SELECT * FROM calibrations WHERE sensor_id = ?"
        " ORDER BY calibrated_on DESC, id DESC LIMIT 1",
        (sensor_id,),
    )


def _decorate(
    row: dict[str, Any],
    kiln: dict[str, Any],
    latest: dict[str, Any] | None,
) -> dict[str, Any]:
    due_on = None
    if latest is not None:
        due_on = (
            parse_date(str(latest["calibrated_on"]))
            + timedelta(days=int(row["interval_days"]))
        ).isoformat()
    return {
        **row,
        "kiln_code": kiln["code"],
        "last_calibrated_on": latest["calibrated_on"] if latest else None,
        "last_offset_c": latest["offset_c"] if latest else None,
        "last_verdict": latest["verdict"] if latest else None,
        "calibration_due_on": due_on,
    }


def _decorate_rows(store: Store, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not rows:
        return []
    ids = [int(row["id"]) for row in rows]
    kiln_rows = rows_by_id(store, "kilns", [int(row["kiln_id"]) for row in rows])
    calibrations = grouped_rows(
        store, "calibrations", "sensor_id", ids, frozenset({"sensor_id"})
    )
    latest_by_sensor: dict[int, dict[str, Any] | None] = {}
    for sensor_id in ids:
        seen = calibrations[sensor_id]
        latest_by_sensor[sensor_id] = (
            max(seen, key=lambda c: (str(c["calibrated_on"]), int(c["id"])))
            if seen
            else None
        )
    return [
        _decorate(
            row,
            kiln_rows[int(row["kiln_id"])],
            latest_by_sensor[int(row["id"])],
        )
        for row in rows
    ]


def get_sensor(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "thermocouples", ref)
    if row is None:
        raise NotFoundError(f"thermocouple not found: {ref}")
    return _decorate_rows(store, [row])[0]


def list_sensors(
    store: Store, *, status: str = "", kiln_ref: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, STATUSES, "sensor status"))
    if kiln_ref:
        clauses.append("kiln_id = ?")
        params.append(kilns.get_kiln(store, kiln_ref)["id"])
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM thermocouples{where} ORDER BY kiln_id, zone, code",  # noqa: S608
        tuple(params),
    )
    return _decorate_rows(store, rows)


def add_sensor(
    store: Store,
    actor: str,
    *,
    code: str,
    kiln_ref: str | int,
    zone: str,
    sensor_type: str = "K",
    installed_on: str | date,
    interval_days: int = 180,
    note: str = "",
) -> dict[str, Any]:
    code = require_code(code, "sensor code")
    zone = require_choice(zone, ZONES, "zone")
    sensor_type = require_text_type(sensor_type)
    require_range(interval_days, 30, 730, "calibration interval days")
    installed = parse_date(installed_on, "installed on")
    try:
        with store.write(
            actor, "calibration.add_sensor", "thermocouple", detail={"code": code}
        ):
            kiln = kilns.get_kiln(store, kiln_ref)
            clash = store.one(
                "SELECT code FROM thermocouples WHERE kiln_id = ? AND zone = ?"
                " AND status != 'retired'",
                (kiln["id"], zone),
            )
            if clash is not None:
                raise ValidationError(
                    f"kiln {kiln['code']} already has a live {zone} sensor"
                    f" ({clash['code']}); retire it before fitting another"
                )
            cursor = store.conn.execute(
                "INSERT INTO thermocouples (code, kiln_id, zone, sensor_type,"
                " status, installed_on, interval_days, note, created_at)"
                " VALUES (?, ?, ?, ?, 'active', ?, ?, ?, ?)",
                (
                    code,
                    kiln["id"],
                    zone,
                    sensor_type,
                    installed.isoformat(),
                    interval_days,
                    note.strip(),
                    now_iso(),
                ),
            )
            sensor_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"sensor code already exists: {code}"
        ) from exc
    return get_sensor(store, sensor_id)


def require_text_type(sensor_type: str) -> str:
    text = (sensor_type or "").strip().upper()
    if text not in SENSOR_TYPES:
        raise ValidationError(
            f"sensor type must be one of {', '.join(SENSOR_TYPES)}: {sensor_type!r}"
        )
    return text


def calibrate(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    method: str,
    reference_c: int,
    reading_c: int,
    on: str | date,
    note: str = "",
) -> dict[str, Any]:
    method = require_choice(method, METHODS, "calibration method")
    low, high = REFERENCE_BANDS[method]
    if not low <= reference_c <= high:
        raise ValidationError(
            f"a {method} reference sits between {low} and {high} C,"
            f" not {reference_c} C"
        )
    require_range(reading_c, -50, 1500, "reading C")
    calibrated = parse_date(on, "calibrated on")
    offset = reference_c - reading_c
    if abs(offset) <= PASS_MAX_OFFSET_C:
        verdict = "pass"
    elif abs(offset) <= ADJUST_MAX_OFFSET_C:
        verdict = "adjust"
    else:
        verdict = "replace"
    try:
        with store.write(actor, "calibration.calibrate", "calibration"):
            sensor = get_sensor(store, ref)
            if sensor["status"] == "retired":
                raise TransitionError(
                    f"sensor {sensor['code']} is retired; it takes no"
                    " new calibrations"
                )
            if calibrated < parse_date(str(sensor["installed_on"])):
                raise ValidationError("calibration predates the sensor's fitting")
            latest = _latest_calibration(store, int(sensor["id"]))
            if latest is not None and calibrated < parse_date(
                str(latest["calibrated_on"])
            ):
                raise ValidationError(
                    "calibrations run in date order; the latest is"
                    f" {latest['calibrated_on']}"
                )
            cursor = store.conn.execute(
                "INSERT INTO calibrations (sensor_id, method, reference_c,"
                " reading_c, offset_c, verdict, calibrated_on, note, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    sensor["id"],
                    method,
                    reference_c,
                    reading_c,
                    offset,
                    verdict,
                    calibrated.isoformat(),
                    note.strip(),
                    now_iso(),
                ),
            )
            calibration_id = int(cursor.lastrowid or 0)
            new_status = "replace_due" if verdict == "replace" else "active"
            if new_status != sensor["status"]:
                update_row(
                    store,
                    "thermocouples",
                    int(sensor["id"]),
                    {"status": new_status},
                    _SENSOR_COLUMNS,
                )
    except sqlite3.IntegrityError as exc:  # pragma: no cover - no unique keys
        raise conflict_or_validation(exc, "calibration conflict") from exc
    row = store.one("SELECT * FROM calibrations WHERE id = ?", (calibration_id,))
    if row is None:  # pragma: no cover - just inserted
        raise NotFoundError("calibration vanished")
    sensor = get_sensor(store, ref)
    return {
        **row,
        "sensor_code": sensor["code"],
        "kiln_code": sensor["kiln_code"],
        "zone": sensor["zone"],
        "sensor_status": sensor["status"],
        "calibration_due_on": sensor["calibration_due_on"],
    }


def list_calibrations(store: Store, sensor_ref: str | int) -> list[dict[str, Any]]:
    sensor = get_sensor(store, sensor_ref)
    rows = store.all(
        "SELECT * FROM calibrations WHERE sensor_id = ?" " ORDER BY calibrated_on, id",
        (sensor["id"],),
    )
    return [{**row, "sensor_code": sensor["code"]} for row in rows]


def correct_reading(store: Store, ref: str | int, *, raw_c: int) -> dict[str, Any]:
    require_range(raw_c, -50, 1500, "raw reading C")
    sensor = get_sensor(store, ref)
    if sensor["status"] == "retired":
        raise TransitionError(f"sensor {sensor['code']} is retired")
    if sensor["status"] == "replace_due":
        raise ValidationError(
            f"sensor {sensor['code']} is marked for replacement"
            f" (offset {sensor['last_offset_c']} C); its readings"
            " cannot be corrected into trustworthiness"
        )
    offset = int(sensor["last_offset_c"] or 0)
    return {
        "sensor_code": sensor["code"],
        "kiln_code": sensor["kiln_code"],
        "zone": sensor["zone"],
        "raw_c": raw_c,
        "offset_c": offset,
        "corrected_c": raw_c + offset,
        "calibrated": sensor["last_calibrated_on"] is not None,
        "verdict": sensor["last_verdict"],
    }


def retire_sensor(
    store: Store, actor: str, ref: str | int, *, on: str | date
) -> dict[str, Any]:
    retired = parse_date(on, "retired on")
    with store.write(actor, "calibration.retire", "thermocouple"):
        sensor = get_sensor(store, ref)
        if sensor["status"] == "retired":
            raise TransitionError(f"sensor {sensor['code']} is already retired")
        if retired < parse_date(str(sensor["installed_on"])):
            raise ValidationError("retirement predates the sensor's fitting")
        update_row(
            store,
            "thermocouples",
            int(sensor["id"]),
            {"status": "retired", "retired_on": retired.isoformat()},
            _SENSOR_COLUMNS,
        )
    return get_sensor(store, ref)


def calibration_due(store: Store, *, on: str | date) -> list[dict[str, Any]]:
    today = parse_date(on, "on")
    due = []
    for sensor in list_sensors(store):
        if sensor["status"] == "retired":
            continue
        reason = None
        if sensor["status"] == "replace_due":
            reason = "replace"
        elif sensor["last_calibrated_on"] is None:
            reason = "never_calibrated"
        elif parse_date(str(sensor["calibration_due_on"])) <= today:
            reason = "overdue"
        if reason:
            due.append({**sensor, "reason": reason})
    return due


def drift_report(store: Store) -> dict[str, Any]:
    sensors = []
    for sensor in list_sensors(store):
        history = list_calibrations(store, str(sensor["code"]))
        entry: dict[str, Any] = {
            "sensor_code": sensor["code"],
            "kiln_code": sensor["kiln_code"],
            "zone": sensor["zone"],
            "status": sensor["status"],
            "calibrations": len(history),
            "first_offset_c": history[0]["offset_c"] if history else None,
            "latest_offset_c": history[-1]["offset_c"] if history else None,
            "drift_c": None,
            "drift_per_100_days_tenths": None,
        }
        if len(history) >= 2:
            drift = int(history[-1]["offset_c"]) - int(history[0]["offset_c"])
            days = (
                parse_date(str(history[-1]["calibrated_on"]))
                - parse_date(str(history[0]["calibrated_on"]))
            ).days
            entry["drift_c"] = drift
            if days:
                entry["drift_per_100_days_tenths"] = round(drift * 1000 / days)
        sensors.append(entry)
    warnings = [
        f"{s['sensor_code']} drifted {s['drift_c']} C across its"
        " calibrations; plan its replacement"
        for s in sensors
        if s["drift_c"] is not None and abs(int(s["drift_c"])) >= 15
    ]
    return {"sensors": sensors, "warnings": warnings}


def calibration_summary(store: Store, *, on: str | date) -> dict[str, Any]:
    sensors = list_sensors(store)
    by_status: dict[str, int] = {}
    for sensor in sensors:
        by_status[str(sensor["status"])] = by_status.get(str(sensor["status"]), 0) + 1
    due = calibration_due(store, on=on)
    return {
        "sensors": len(sensors),
        "by_status": by_status,
        "due": [str(s["code"]) for s in due],
        "replace_due": [
            str(s["code"]) for s in sensors if s["status"] == "replace_due"
        ],
        "never_calibrated": [
            str(s["code"])
            for s in sensors
            if s["status"] != "retired" and s["last_calibrated_on"] is None
        ],
    }
