"""Firing schedules: ramp/hold segments with computed duration.

A schedule is an ordered list of segments. Each segment ramps at a
signed rate (degrees C per hour; negative for controlled cooling)
to a target temperature, then holds. Duration is computed from the
segments, never typed in. A schedule may only be activated when its
hottest segment lands near the temperature its target cone implies
— a "cone 6" schedule peaking at 1000C is a mislabelled bisque —
and when at least one segment actually climbs.

Energy for an electric kiln is estimated from element power,
duration and an average duty cycle; it is an estimate for pricing
firing fees, labelled as such, not a meter reading.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from . import kilns
from .errors import (
    CompatibilityError,
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .store import Store, lookup_code_or_id
from .values import (
    cone_rank,
    now_iso,
    require_choice,
    require_code,
    require_text,
)

KINDS = ("bisque", "glaze", "luster", "raku", "crystalline", "other")
STATUSES = ("draft", "active", "retired")
AMBIENT_C = 25
PEAK_TOLERANCE_C = 45
AVERAGE_DUTY = 0.65

# Approximate temperature (C) at which each cone bends at a
# 60C/hour final ramp, the usual reference condition.
CONE_TEMP_C: dict[str, int] = {
    "022": 600,
    "021": 620,
    "020": 635,
    "019": 680,
    "018": 715,
    "017": 745,
    "016": 770,
    "015": 800,
    "014": 850,
    "013": 875,
    "012": 890,
    "011": 915,
    "010": 935,
    "09": 950,
    "08": 970,
    "07": 985,
    "06": 1000,
    "05": 1020,
    "04": 1060,
    "03": 1100,
    "02": 1120,
    "01": 1137,
    "1": 1154,
    "2": 1162,
    "3": 1170,
    "4": 1186,
    "5": 1196,
    "6": 1222,
    "7": 1240,
    "8": 1263,
    "9": 1280,
    "10": 1305,
    "11": 1315,
    "12": 1326,
    "13": 1346,
    "14": 1365,
}


def cone_temp_c(cone: str) -> int:
    cone_rank(cone)  # validates the label
    return CONE_TEMP_C[cone.strip()]


def add_schedule(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    target_cone: str,
    kind: str = "glaze",
) -> dict[str, Any]:
    code = require_code(code, "schedule code")
    name = require_text(name, "schedule name")
    rank = cone_rank(target_cone)
    kind = require_choice(kind, KINDS, "schedule kind")
    try:
        with store.write(actor, "schedule.add", "schedule", detail={"code": code}):
            cursor = store.conn.execute(
                "INSERT INTO schedules (code, name, kind, target_cone,"
                " target_cone_rank, status, created_at)"
                " VALUES (?, ?, ?, ?, ?, 'draft', ?)",
                (code, name, kind, target_cone.strip(), rank, now_iso()),
            )
            schedule_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"schedule code already exists: {code}"
        ) from exc
    return get_schedule(store, schedule_id)


def get_schedule(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "schedules", ref)
    if row is None:
        raise NotFoundError(f"schedule not found: {ref}")
    segments = store.all(
        "SELECT * FROM schedule_segments WHERE schedule_id = ?" " ORDER BY position",
        (row["id"],),
    )
    return _decorate(row, segments)


def _decorate(row: dict[str, Any], segments: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        **row,
        "segments": segments,
        "duration_minutes": _duration_minutes(segments),
        "peak_c": max((int(s["target_c"]) for s in segments), default=None),
    }


def _duration_minutes(segments: list[dict[str, Any]]) -> int:
    minutes = 0.0
    current = AMBIENT_C
    for segment in segments:
        target = int(segment["target_c"])
        rate = int(segment["ramp_c_per_hour"])
        minutes += abs(target - current) / abs(rate) * 60.0
        minutes += int(segment["hold_minutes"])
        current = target
    return round(minutes)


def list_schedules(
    store: Store, *, status: str = "", kind: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, STATUSES, "schedule status"))
    if kind:
        clauses.append("kind = ?")
        params.append(require_choice(kind, KINDS, "schedule kind"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM schedules{where} ORDER BY target_cone_rank, code",  # noqa: S608
        tuple(params),
    )
    segments: dict[int, list[dict[str, Any]]] = {}
    if rows:
        marks = ", ".join("?" for _ in rows)
        for segment in store.all(
            "SELECT * FROM schedule_segments"  # noqa: S608
            f" WHERE schedule_id IN ({marks}) ORDER BY position",
            tuple(int(row["id"]) for row in rows),
        ):
            segments.setdefault(int(segment["schedule_id"]), []).append(segment)
    return [_decorate(row, segments.get(int(row["id"]), [])) for row in rows]


def _require_draft(schedule: dict[str, Any], action: str) -> None:
    if schedule["status"] != "draft":
        raise TransitionError(
            f"cannot {action} a {schedule['status']} schedule;"
            " retire it and draft a successor"
        )


def add_segment(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    ramp_c_per_hour: int,
    target_c: int,
    hold_minutes: int = 0,
) -> dict[str, Any]:
    if ramp_c_per_hour == 0:
        raise ValidationError("ramp rate must not be zero")
    if not 0 <= target_c <= 1600:
        raise ValidationError("target temperature must be 0-1600C")
    if not 0 <= hold_minutes <= 1440:
        raise ValidationError("hold must be 0-1440 minutes")
    with store.write(actor, "schedule.add_segment", "schedule"):
        schedule = get_schedule(store, ref)
        _require_draft(schedule, "edit")
        segments = schedule["segments"]
        current = int(segments[-1]["target_c"]) if segments else AMBIENT_C
        if target_c > current and ramp_c_per_hour < 0:
            raise ValidationError("a cooling ramp cannot reach a hotter target")
        if target_c < current and ramp_c_per_hour > 0:
            raise ValidationError(
                "a heating ramp cannot reach a cooler target;"
                " use a negative rate for controlled cooling"
            )
        if target_c == current and hold_minutes == 0:
            raise ValidationError("a segment to the current temperature needs a hold")
        store.conn.execute(
            "INSERT INTO schedule_segments (schedule_id, position,"
            " ramp_c_per_hour, target_c, hold_minutes)"
            " VALUES (?, ?, ?, ?, ?)",
            (
                schedule["id"],
                len(segments) + 1,
                ramp_c_per_hour,
                target_c,
                hold_minutes,
            ),
        )
    return get_schedule(store, schedule["id"])


def remove_last_segment(store: Store, actor: str, ref: str | int) -> dict[str, Any]:
    with store.write(actor, "schedule.remove_segment", "schedule"):
        schedule = get_schedule(store, ref)
        _require_draft(schedule, "edit")
        if not schedule["segments"]:
            raise TransitionError("schedule has no segments to remove")
        last = schedule["segments"][-1]
        store.conn.execute("DELETE FROM schedule_segments WHERE id = ?", (last["id"],))
    return get_schedule(store, schedule["id"])


def activate_schedule(store: Store, actor: str, ref: str | int) -> dict[str, Any]:
    with store.write(actor, "schedule.activate", "schedule"):
        schedule = get_schedule(store, ref)
        _require_draft(schedule, "activate")
        if not schedule["segments"]:
            raise TransitionError("a schedule needs at least one segment")
        if not any(int(s["ramp_c_per_hour"]) > 0 for s in schedule["segments"]):
            raise TransitionError("a schedule must climb at some point")
        expected = cone_temp_c(str(schedule["target_cone"]))
        peak = int(schedule["peak_c"])
        if abs(peak - expected) > PEAK_TOLERANCE_C:
            raise TransitionError(
                f"peak {peak}C does not match cone"
                f" {schedule['target_cone']} (~{expected}C); fix the"
                " segments or the target cone"
            )
        store.conn.execute(
            "UPDATE schedules SET status = 'active' WHERE id = ?",
            (schedule["id"],),
        )
    return get_schedule(store, schedule["id"])


def retire_schedule(store: Store, actor: str, ref: str | int) -> dict[str, Any]:
    with store.write(actor, "schedule.retire", "schedule"):
        schedule = get_schedule(store, ref)
        if schedule["status"] == "retired":
            raise TransitionError(f"schedule {schedule['code']} is already retired")
        store.conn.execute(
            "UPDATE schedules SET status = 'retired' WHERE id = ?",
            (schedule["id"],),
        )
    return get_schedule(store, schedule["id"])


def require_active(store: Store, ref: str | int) -> dict[str, Any]:
    schedule = get_schedule(store, ref)
    if schedule["status"] != "active":
        raise TransitionError(
            f"schedule {schedule['code']} is {schedule['status']}," " not active"
        )
    return schedule


def check_kiln_can_run(
    store: Store, schedule_ref: str | int, kiln_ref: str | int
) -> dict[str, Any]:
    schedule = require_active(store, schedule_ref)
    kiln = kilns.require_active(store, kiln_ref)
    if int(schedule["target_cone_rank"]) > int(kiln["max_cone_rank"]):
        raise CompatibilityError(
            f"schedule {schedule['code']} targets cone"
            f" {schedule['target_cone']} but kiln {kiln['code']} tops"
            f" out at cone {kiln['max_cone']}"
        )
    return {"schedule": schedule, "kiln": kiln}


def energy_estimate(
    store: Store,
    schedule_ref: str | int,
    kiln_ref: str | int,
    *,
    rate_cents_per_kwh: int = 0,
) -> dict[str, Any]:
    """Estimated kWh (and cost) for running a schedule in a kiln."""
    if rate_cents_per_kwh < 0:
        raise ValidationError("electricity rate must not be negative")
    pair = check_kiln_can_run(store, schedule_ref, kiln_ref)
    schedule, kiln = pair["schedule"], pair["kiln"]
    if kiln["fuel"] != "electric":
        raise ValidationError(
            f"energy estimate needs an electric kiln; {kiln['code']}"
            f" burns {kiln['fuel']}"
        )
    hours = int(schedule["duration_minutes"]) / 60.0
    kwh = int(kiln["power_watts"]) / 1000.0 * hours * AVERAGE_DUTY
    return {
        "schedule_code": schedule["code"],
        "kiln_code": kiln["code"],
        "duration_minutes": schedule["duration_minutes"],
        "estimated_kwh_tenths": round(kwh * 10),
        "estimated_cost_cents": round(kwh * rate_cents_per_kwh),
        "rate_cents_per_kwh": rate_cents_per_kwh,
    }
