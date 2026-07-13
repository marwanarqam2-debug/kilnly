"""Pugmills: de-airing and homogenising clay before it meets a wheel.

Filter-press cake and wedged reclaim both end up here. A
pugmill shreds clay with a rotating auger, folds it through a
vacuum chamber where the air is pulled out, and extrudes a
dense, even log through the nozzle. Done well, the log cuts
open with a wire to a clean face with no pockets and no
lamination; done badly, it hides air that blooms into cracks
on the wheel and blisters in the kiln. This module registers
each mill by barrel diameter, motor, de-airing chamber and
rated throughput, records every pugging run, and tracks how
many kilograms have passed through since the auger, seals and
vacuum pump were last serviced.

The rules follow the machine. A pugmill does not dry clay: it
can take off a little surface water and even out moisture,
but a run claiming the clay came out far drier than it went
in is a record nobody should trust, so input and output
moisture must sit close together inside the plastic window.
Mass is conserved the same way: more clay out than went in
means the scale or the logbook is wrong, and far less means
half the batch is still plastered inside the barrel. The
rated throughput is a ceiling, not a suggestion -- feeding
faster than the auger can fold is exactly how lamination and
air pockets get built in. Vacuum is judged honestly: a
de-airing mill must actually pull a working vacuum, a plain
mill must not claim one, and a run recorded smooth with air
pockets counted on the cut face, or at a weak vacuum, is
refused. Outcomes -- smooth, laminated, air pockets, too wet,
too dry -- are kept per run so a mill whose seals are leaking
shows up in the report before a member loses a kiln load.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Any

from . import members
from .errors import (
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .store import Store, lookup_code_or_id, update_row
from .values import (
    now_iso,
    parse_date,
    require_choice,
    require_code,
    require_range,
    require_text,
)

MILL_STATUSES = ("active", "maintenance", "retired")
OUTCOMES = ("smooth", "laminated", "air_pockets", "too_wet", "too_dry")
MOISTURE_LOW_TENTHS = 150
MOISTURE_HIGH_TENTHS = 350
MAX_MOISTURE_SHIFT_TENTHS = 30
MIN_VACUUM_KPA_TENTHS = 500
SMOOTH_MIN_VACUUM_KPA_TENTHS = 700
MIN_RECOVERY_PCT = 85
_MILL_COLUMNS = frozenset({"status", "kg_since_service_tenths", "last_service_on"})


def _run_aggregates(store: Store, ids: list[int]) -> dict[int, dict[str, Any]]:
    """Run counts for many mills in one GROUP BY query."""
    if not ids:
        return {}
    marks = ", ".join("?" for _ in ids)
    rows = store.all(
        "SELECT mill_id, COUNT(*) AS runs,"  # noqa: S608
        " COALESCE(SUM(output_kg_tenths), 0) AS output_kg,"
        " COALESCE(SUM(CASE WHEN outcome = 'smooth' THEN 1 ELSE 0 END), 0)"
        f" AS smooth FROM pug_runs WHERE mill_id IN ({marks})"
        " GROUP BY mill_id",
        tuple(ids),
    )
    return {int(row["mill_id"]): row for row in rows}


def _decorate(row: dict[str, Any], runs: dict[str, Any] | None) -> dict[str, Any]:
    total = int((runs or {}).get("runs") or 0)
    smooth = int((runs or {}).get("smooth") or 0)
    return {
        **row,
        "deairing": bool(row["deairing"]),
        "runs": total,
        "smooth_runs": smooth,
        "output_kg_tenths": int((runs or {}).get("output_kg") or 0),
        "success_pct": round(100 * smooth / total) if total else None,
        "service_due": int(row["kg_since_service_tenths"])
        >= int(row["service_interval_kg_tenths"]),
    }


def get_mill(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "pugmills", ref)
    if row is None:
        raise NotFoundError(f"pugmill not found: {ref}")
    return _decorate(row, _run_aggregates(store, [int(row["id"])]).get(int(row["id"])))


def list_mills(
    store: Store, *, status: str = "", deairing: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, MILL_STATUSES, "mill status"))
    if deairing:
        choice = require_choice(deairing, ("yes", "no"), "deairing")
        clauses.append("deairing = ?")
        params.append(1 if choice == "yes" else 0)
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM pugmills{where} ORDER BY code",  # noqa: S608
        tuple(params),
    )
    aggregates = _run_aggregates(store, [int(row["id"]) for row in rows])
    return [_decorate(row, aggregates.get(int(row["id"]))) for row in rows]


def add_mill(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    barrel_mm: int,
    motor_kw_tenths: int,
    deairing: bool,
    max_throughput_kg_h: int,
    service_interval_kg_tenths: int = 20000,
    acquired_on: str | date | None = None,
) -> dict[str, Any]:
    """Register a pugmill with barrel, motor and vacuum chamber."""
    code = require_code(code, "mill code")
    name = require_text(name, "mill name")
    require_range(barrel_mm, 75, 300, "barrel mm")
    require_range(motor_kw_tenths, 5, 150, "motor kw tenths")
    require_range(max_throughput_kg_h, 20, 2000, "max throughput kg/h")
    if deairing and motor_kw_tenths < 15:
        raise ValidationError(
            f"a {motor_kw_tenths / 10:.1f} kW motor cannot run the"
            " auger and hold a vacuum chamber down at the same"
            " time; de-airing mills start at 1.5 kW"
        )
    if barrel_mm > 200 and not deairing:
        raise ValidationError(
            f"a {barrel_mm} mm barrel without de-airing folds air"
            " into every log it makes; mills this size need a"
            " vacuum chamber"
        )
    if max_throughput_kg_h > barrel_mm * 4:
        raise ValidationError(
            f"{max_throughput_kg_h} kg/h through a {barrel_mm} mm"
            " barrel is feeding faster than the auger can fold;"
            " the rating tops out near four kilograms an hour per"
            " millimetre of barrel"
        )
    require_range(
        service_interval_kg_tenths, 1000, 1000000, "service interval kg tenths"
    )
    acquired = (
        parse_date(acquired_on, "acquired on").isoformat() if acquired_on else None
    )
    try:
        with store.write(actor, "pugmill.add_mill", "pugmill", detail={"code": code}):
            cursor = store.conn.execute(
                "INSERT INTO pugmills (code, name, barrel_mm,"
                " motor_kw_tenths, deairing, max_throughput_kg_h,"
                " service_interval_kg_tenths, kg_since_service_tenths,"
                " status, acquired_on, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, 0, 'active', ?, ?)",
                (
                    code,
                    name,
                    barrel_mm,
                    motor_kw_tenths,
                    1 if deairing else 0,
                    max_throughput_kg_h,
                    service_interval_kg_tenths,
                    acquired,
                    now_iso(),
                ),
            )
            mill_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"pugmill code already exists: {code}"
        ) from exc
    return get_mill(store, mill_id)


def expected_output(
    *,
    input_kg_tenths: int,
    input_moisture_tenths: int,
    output_moisture_tenths: int,
) -> dict[str, Any]:
    """Wet log out, if the dry clay is conserved at a moisture."""
    require_range(input_kg_tenths, 10, 100000, "input kg tenths")
    require_range(input_moisture_tenths, 50, 600, "input moisture tenths")
    require_range(output_moisture_tenths, 50, 600, "output moisture tenths")
    dry_tenths = input_kg_tenths * (1000 - input_moisture_tenths) // 1000
    output_tenths = dry_tenths * 1000 // (1000 - output_moisture_tenths)
    return {
        "input_kg": input_kg_tenths / 10,
        "input_moisture_pct": input_moisture_tenths / 10,
        "dry_clay_kg": dry_tenths / 10,
        "expected_output_kg": output_tenths / 10,
        "output_moisture_pct": output_moisture_tenths / 10,
    }


def record_run(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    member_ref: str | int,
    clay_name: str,
    input_kg_tenths: int,
    input_moisture_tenths: int,
    output_kg_tenths: int,
    output_moisture_tenths: int,
    vacuum_kpa_tenths: int,
    minutes: int,
    air_pockets: int,
    outcome: str,
    on: str | date,
    note: str = "",
) -> dict[str, Any]:
    """One pugging run, with moisture, mass and vacuum rules."""
    clay_name = require_text(clay_name, "clay name")
    require_range(input_kg_tenths, 10, 100000, "input kg tenths")
    require_range(output_kg_tenths, 10, 100000, "output kg tenths")
    require_range(input_moisture_tenths, 50, 600, "input moisture tenths")
    require_range(output_moisture_tenths, 50, 600, "output moisture tenths")
    for label, moisture in (
        ("in", input_moisture_tenths),
        ("out", output_moisture_tenths),
    ):
        if not MOISTURE_LOW_TENTHS <= moisture <= MOISTURE_HIGH_TENTHS:
            raise ValidationError(
                f"clay {label} at {moisture / 10:.1f}% moisture is"
                f" outside the {MOISTURE_LOW_TENTHS / 10:.1f}-"
                f"{MOISTURE_HIGH_TENTHS / 10:.1f}% plastic window;"
                " wetter smears through the auger, drier tears"
                " instead of folding"
            )
    if abs(output_moisture_tenths - input_moisture_tenths) > (
        MAX_MOISTURE_SHIFT_TENTHS
    ):
        raise ValidationError(
            f"moisture moved from {input_moisture_tenths / 10:.1f}%"
            f" to {output_moisture_tenths / 10:.1f}% in one pass;"
            " a pugmill evens clay out, it does not dry it --"
            " check the moisture readings"
        )
    require_range(vacuum_kpa_tenths, 0, 950, "vacuum kpa tenths")
    require_range(minutes, 1, 1440, "minutes")
    require_range(air_pockets, 0, 200, "air pockets")
    outcome = require_choice(outcome, OUTCOMES, "run outcome")
    if outcome == "smooth" and air_pockets > 0:
        raise ValidationError(
            f"the cut face showed {air_pockets} air pockets;"
            " that log is not smooth, whatever the outcome says"
        )
    if outcome == "air_pockets" and air_pockets == 0:
        raise ValidationError(
            "an air-pockets outcome needs pockets counted on the"
            " cut face; zero counted is a smooth log"
        )
    if outcome == "too_wet" and output_moisture_tenths < 280:
        raise ValidationError(
            f"clay out at {output_moisture_tenths / 10:.1f}%"
            " moisture is not too wet; that verdict starts at"
            " 28.0%"
        )
    if outcome == "too_dry" and output_moisture_tenths > 200:
        raise ValidationError(
            f"clay out at {output_moisture_tenths / 10:.1f}%"
            " moisture is not too dry; that verdict ends at"
            " 20.0%"
        )
    if output_kg_tenths > input_kg_tenths * 102 // 100:
        raise ValidationError(
            f"{output_kg_tenths / 10:.1f} kg came out of"
            f" {input_kg_tenths / 10:.1f} kg fed in; the mill"
            " does not create clay -- check the scale"
        )
    recovery_pct = round(100 * output_kg_tenths / input_kg_tenths)
    if recovery_pct < MIN_RECOVERY_PCT:
        raise ValidationError(
            f"only {recovery_pct}% of the clay came out as log;"
            " the rest is plastered inside the barrel, which"
            " means it was fed too wet or the nozzle blocked"
        )
    throughput_kg_h = round(output_kg_tenths * 6 / minutes)
    ran_on = parse_date(on, "ran on")
    with store.write(actor, "pugmill.run", "pugmill"):
        mill = get_mill(store, ref)
        if mill["status"] != "active":
            raise TransitionError(
                f"mill {mill['code']} is {mill['status']};" " runs need an active mill"
            )
        if mill["service_due"]:
            raise TransitionError(
                f"mill {mill['code']} has pugged"
                f" {int(mill['kg_since_service_tenths']) / 10:.1f} kg"
                " since its last service; check the auger, seals"
                " and vacuum pump before the next batch"
            )
        if throughput_kg_h > int(mill["max_throughput_kg_h"]):
            raise ValidationError(
                f"{throughput_kg_h} kg/h passes the"
                f" {mill['max_throughput_kg_h']} kg/h rating of"
                f" {mill['code']}; feeding faster than the auger"
                " folds is how lamination gets built in"
            )
        if mill["deairing"]:
            if vacuum_kpa_tenths < MIN_VACUUM_KPA_TENTHS:
                raise ValidationError(
                    f"vacuum at {vacuum_kpa_tenths / 10:.1f} kPa is"
                    " no working vacuum; a de-airing chamber must"
                    f" pull at least {MIN_VACUUM_KPA_TENTHS / 10:.1f}"
                    " kPa or the seals are leaking"
                )
            if outcome == "smooth" and vacuum_kpa_tenths < SMOOTH_MIN_VACUUM_KPA_TENTHS:
                raise ValidationError(
                    f"a smooth log at {vacuum_kpa_tenths / 10:.1f}"
                    " kPa vacuum is luck, not de-airing; smooth"
                    " takes "
                    f"{SMOOTH_MIN_VACUUM_KPA_TENTHS / 10:.1f} kPa"
                    " or better"
                )
        elif vacuum_kpa_tenths > 0:
            raise ValidationError(
                f"mill {mill['code']} has no vacuum chamber, so a"
                f" {vacuum_kpa_tenths / 10:.1f} kPa reading cannot"
                " have come from it"
            )
        member = members.require_active(store, member_ref)
        cursor = store.conn.execute(
            "INSERT INTO pug_runs (mill_id, member_id, clay_name,"
            " input_kg_tenths, input_moisture_tenths,"
            " output_kg_tenths, output_moisture_tenths,"
            " vacuum_kpa_tenths, minutes, air_pockets,"
            " recovery_pct, throughput_kg_h, outcome, ran_on,"
            " note, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                mill["id"],
                member["id"],
                clay_name,
                input_kg_tenths,
                input_moisture_tenths,
                output_kg_tenths,
                output_moisture_tenths,
                vacuum_kpa_tenths,
                minutes,
                air_pockets,
                recovery_pct,
                throughput_kg_h,
                outcome,
                ran_on.isoformat(),
                note.strip(),
                now_iso(),
            ),
        )
        run_id = int(cursor.lastrowid or 0)
        update_row(
            store,
            "pugmills",
            int(mill["id"]),
            {
                "kg_since_service_tenths": int(mill["kg_since_service_tenths"])
                + output_kg_tenths
            },
            _MILL_COLUMNS,
        )
    row = store.one(
        "SELECT r.*, m.code AS mill_code FROM pug_runs r"  # noqa: S608
        " JOIN pugmills m ON m.id = r.mill_id WHERE r.id = ?",
        (run_id,),
    )
    if row is None:  # pragma: no cover - row was just written
        raise NotFoundError("pug run vanished")
    return row


def list_runs(
    store: Store, ref: str | int, *, outcome: str = ""
) -> list[dict[str, Any]]:
    mill = get_mill(store, ref)
    clauses = ["r.mill_id = ?"]
    params: list[Any] = [mill["id"]]
    if outcome:
        clauses.append("r.outcome = ?")
        params.append(require_choice(outcome, OUTCOMES, "run outcome"))
    return store.all(
        "SELECT r.*, m.code AS mill_code FROM pug_runs r"  # noqa: S608
        " JOIN pugmills m ON m.id = r.mill_id"
        f" WHERE {' AND '.join(clauses)} ORDER BY r.ran_on, r.id",
        tuple(params),
    )


def service_mill(
    store: Store, actor: str, ref: str | int, *, on: str | date, note: str = ""
) -> dict[str, Any]:
    """Service auger, seals and pump; resets the kilogram counter."""
    serviced_on = parse_date(on, "serviced on")
    with store.write(actor, "pugmill.service", "pugmill"):
        mill = get_mill(store, ref)
        if mill["status"] == "retired":
            raise TransitionError(f"mill {mill['code']} is retired")
        store.conn.execute(
            "INSERT INTO pug_services (mill_id, serviced_on,"
            " kg_at_service_tenths, note, created_at)"
            " VALUES (?, ?, ?, ?, ?)",
            (
                mill["id"],
                serviced_on.isoformat(),
                mill["kg_since_service_tenths"],
                note.strip(),
                now_iso(),
            ),
        )
        update_row(
            store,
            "pugmills",
            int(mill["id"]),
            {"kg_since_service_tenths": 0, "last_service_on": serviced_on.isoformat()},
            _MILL_COLUMNS,
        )
    return get_mill(store, ref)


def set_mill_status(
    store: Store, actor: str, ref: str | int, *, status: str
) -> dict[str, Any]:
    status = require_choice(status, MILL_STATUSES, "mill status")
    with store.write(actor, "pugmill.status", "pugmill"):
        mill = get_mill(store, ref)
        if mill["status"] == "retired" and status != "retired":
            raise TransitionError(
                f"mill {mill['code']} is retired; retirement is final"
            )
        update_row(
            store, "pugmills", int(mill["id"]), {"status": status}, _MILL_COLUMNS
        )
    return get_mill(store, ref)


def mills_attention(store: Store, *, on: str | date) -> list[dict[str, Any]]:
    today = parse_date(on, "attention on")
    attention = []
    for mill in list_mills(store):
        if mill["status"] == "retired":
            continue
        reasons = []
        if mill["status"] == "maintenance":
            reasons.append("in_maintenance")
        if mill["service_due"]:
            reasons.append("service_due")
        elif (
            int(mill["kg_since_service_tenths"]) * 5
            >= int(mill["service_interval_kg_tenths"]) * 4
        ):
            reasons.append("service_nearly_due")
        last = mill.get("last_service_on") or mill.get("acquired_on")
        if last and (today - parse_date(str(last))).days > 730:
            reasons.append("unserviced_over_two_years")
        if int(mill["runs"]) >= 5 and int(mill["success_pct"] or 0) < 60:
            reasons.append("poor_log_record")
        if int(mill["runs"]) == 0 and mill["status"] == "active":
            reasons.append("never_used")
        if reasons:
            attention.append({**mill, "reasons": reasons})
    return attention


def mills_report(store: Store) -> dict[str, Any]:
    mills = [
        {
            "code": m["code"],
            "barrel_mm": m["barrel_mm"],
            "deairing": m["deairing"],
            "runs": m["runs"],
            "success_pct": m["success_pct"],
            "output_kg": int(m["output_kg_tenths"]) / 10,
            "kg_since_service": int(m["kg_since_service_tenths"]) / 10,
        }
        for m in list_mills(store)
    ]
    outcomes = store.all(
        "SELECT outcome, COUNT(*) AS runs FROM pug_runs"
        " GROUP BY outcome ORDER BY runs DESC, outcome"
    )
    warnings = [
        f"mill {m['code']} makes smooth logs only"
        f" {m['success_pct']}% of {m['runs']} runs; check vacuum"
        " seals, feed rate and clay moisture"
        for m in mills
        if int(m["runs"]) >= 5
        and m["success_pct"] is not None
        and int(m["success_pct"]) < 60
    ]
    return {"mills": mills, "outcomes": outcomes, "warnings": warnings}


def mills_summary(store: Store, *, on: str | date) -> dict[str, Any]:
    mills = list_mills(store)
    return {
        "mills": len(mills),
        "active": sum(1 for m in mills if m["status"] == "active"),
        "runs": sum(int(m["runs"]) for m in mills),
        "smooth_runs": sum(int(m["smooth_runs"]) for m in mills),
        "output_kg": sum(int(m["output_kg_tenths"]) for m in mills) / 10,
        "attention": [str(m["code"]) for m in mills_attention(store, on=on)],
    }
