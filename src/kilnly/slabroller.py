"""Slab rollers and slab production: even thickness, honest waste.

Hand-building starts with a slab of even thickness. A slab roller
sets that thickness with a gap between roller and bed, and the
canvas either side stops the clay sticking -- a torn or stretched
canvas prints its damage into every slab. Each roller is registered
with its bed size, its thickness range and its drive, and it can be
put into maintenance by a gap check that finds the roller running
out of parallel, because a slab that is 6 mm at one edge and 9 mm
at the other warps as it dries.

A production run binds a roller, a member and a clay body. The
clay must sit in the slab moisture window, the slab must fit the
bed, and the thickness must be reached in passes that each take
off no more than the roller can bite without tearing: asking one
pass to halve a thick block is how slabs laminate. The run weighs
clay in and trim off, counts slabs and defects (warping, tearing,
sticking, air blisters), and predicts the fired slab size from the
clay body's shrinkage so tile and box work can be planned wet.

Gap checks and canvas changes are recorded as service events. A
check that finds more than a millimetre of error across the bed
takes the roller out of service until a calibration brings it
back inside half a millimetre.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Any

from . import clays, members
from .errors import (
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .store import Store, lookup_code_or_id, update_row
from .values import now_iso, parse_date, require_choice, require_code, require_range

DRIVES = ("manual", "motorised")
ROLLER_STATUSES = ("active", "maintenance", "retired")
DEFECTS = ("warping", "tearing", "sticking", "blistering", "none")
TEXTURES = ("smooth", "canvas", "lace", "woodgrain", "stamped")
SERVICE_KINDS = ("gap_check", "calibration", "canvas", "cleaning", "repair")
MOISTURE_MIN_TENTHS = 165
MOISTURE_MAX_TENTHS = 245
MAX_BITE_MM = 10
GAP_FAIL_TENTHS_MM = 10
GAP_PASS_TENTHS_MM = 5
CALIBRATION_DUE_DAYS = 180
_ROLLER_COLUMNS = frozenset({"status", "last_service_on", "canvas_changed_on"})

_RUN_SELECT = (
    "SELECT r.*, ro.code AS roller_code, m.code AS member_code,"
    " c.code AS clay_code, c.shrinkage_tenths AS clay_shrinkage_tenths"
    " FROM slab_runs r JOIN slab_rollers ro ON ro.id = r.roller_id"
    " JOIN members m ON m.id = r.member_id JOIN clays c ON c.id = r.clay_id"
)


def _decorate_run(row: dict[str, Any]) -> dict[str, Any]:
    shrinkage = int(row["clay_shrinkage_tenths"])
    factor = (1000 - shrinkage) / 1000
    return {
        **row,
        "good_slabs": int(row["slabs"]) - int(row["defect_count"]),
        "fired_width_mm": round(int(row["slab_width_mm"]) * factor),
        "fired_length_mm": round(int(row["slab_length_mm"]) * factor),
        "fired_thickness_mm": round(int(row["thickness_mm"]) * factor),
        "slab_area_cm2": round(
            int(row["slab_width_mm"]) * int(row["slab_length_mm"]) / 100
        ),
        "waste_pct": (
            round(100 * int(row["trim_tenths_kg"]) / int(row["clay_tenths_kg"]))
            if int(row["clay_tenths_kg"])
            else 0
        ),
        "clay_per_good_slab_grams": (
            round(
                (int(row["clay_tenths_kg"]) - int(row["trim_tenths_kg"]))
                * 100
                / max(1, int(row["slabs"]) - int(row["defect_count"]))
            )
        ),
    }


def _run_aggregates(store: Store, ids: list[int]) -> dict[int, dict[str, Any]]:
    """Run totals for many rollers in one GROUP BY query."""
    if not ids:
        return {}
    marks = ", ".join("?" for _ in ids)
    rows = store.all(
        "SELECT roller_id, COUNT(*) AS runs,"  # noqa: S608
        " COALESCE(SUM(slabs), 0) AS slabs,"
        " COALESCE(SUM(defect_count), 0) AS defects,"
        " COALESCE(SUM(clay_tenths_kg), 0) AS clay_tenths_kg,"
        " COALESCE(SUM(trim_tenths_kg), 0) AS trim_tenths_kg,"
        " MAX(run_on) AS last_run_on"
        f" FROM slab_runs WHERE roller_id IN ({marks})"
        " GROUP BY roller_id",
        tuple(ids),
    )
    return {int(row["roller_id"]): row for row in rows}


def _service_aggregates(store: Store, ids: list[int]) -> dict[int, dict[str, Any]]:
    """Service totals for many rollers in one GROUP BY query."""
    if not ids:
        return {}
    marks = ", ".join("?" for _ in ids)
    rows = store.all(
        "SELECT roller_id, COUNT(*) AS services, MAX(serviced_on) AS last_service"  # noqa: S608
        f" FROM slab_roller_services WHERE roller_id IN ({marks})"
        " GROUP BY roller_id",
        tuple(ids),
    )
    return {int(row["roller_id"]): row for row in rows}


_EMPTY_RUN_STATS: dict[str, Any] = {
    "runs": 0,
    "slabs": 0,
    "defects": 0,
    "clay_tenths_kg": 0,
    "trim_tenths_kg": 0,
    "last_run_on": None,
}
_EMPTY_SERVICE_STATS: dict[str, Any] = {"services": 0, "last_service": None}


def _decorate_roller(
    row: dict[str, Any],
    stats: dict[str, Any] | None,
    services: dict[str, Any] | None,
) -> dict[str, Any]:
    clean_stats = {k: v for k, v in (stats or {}).items() if k != "roller_id"}
    clean_services = {k: v for k, v in (services or {}).items() if k != "roller_id"}
    merged = {
        **row,
        **_EMPTY_RUN_STATS,
        **clean_stats,
        **_EMPTY_SERVICE_STATS,
        **clean_services,
    }
    slabs = int(merged.get("slabs") or 0)
    merged["defect_pct"] = (
        round(100 * int(merged.get("defects") or 0) / slabs) if slabs else None
    )
    return merged


def get_roller(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "slab_rollers", ref)
    if row is None:
        raise NotFoundError(f"slab roller not found: {ref}")
    row_id = int(row["id"])
    return _decorate_roller(
        row,
        _run_aggregates(store, [row_id]).get(row_id),
        _service_aggregates(store, [row_id]).get(row_id),
    )


def list_rollers(
    store: Store, *, status: str = "", drive: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, ROLLER_STATUSES, "roller status"))
    if drive:
        clauses.append("drive = ?")
        params.append(require_choice(drive, DRIVES, "roller drive"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM slab_rollers{where} ORDER BY drive, code",  # noqa: S608
        tuple(params),
    )
    ids = [int(row["id"]) for row in rows]
    stats = _run_aggregates(store, ids)
    services = _service_aggregates(store, ids)
    return [
        _decorate_roller(row, stats.get(int(row["id"])), services.get(int(row["id"])))
        for row in rows
    ]


def add_roller(
    store: Store,
    actor: str,
    *,
    code: str,
    drive: str = "manual",
    bed_width_mm: int,
    bed_length_mm: int,
    min_thickness_mm: int = 3,
    max_thickness_mm: int = 40,
    note: str = "",
) -> dict[str, Any]:
    code = require_code(code, "slab roller code")
    drive = require_choice(drive, DRIVES, "roller drive")
    require_range(bed_width_mm, 200, 2000, "bed width mm")
    require_range(bed_length_mm, 200, 3000, "bed length mm")
    require_range(min_thickness_mm, 1, 30, "minimum thickness mm")
    require_range(max_thickness_mm, 5, 80, "maximum thickness mm")
    if min_thickness_mm >= max_thickness_mm:
        raise ValidationError(
            "minimum thickness must be below maximum thickness:"
            f" {min_thickness_mm} mm is not below {max_thickness_mm} mm"
        )
    try:
        with store.write(
            actor, "slabroller.add_roller", "slab_roller", detail={"code": code}
        ):
            cursor = store.conn.execute(
                "INSERT INTO slab_rollers (code, drive, bed_width_mm,"
                " bed_length_mm, min_thickness_mm, max_thickness_mm, status,"
                " note, created_at) VALUES (?, ?, ?, ?, ?, ?, 'active', ?, ?)",
                (
                    code,
                    drive,
                    bed_width_mm,
                    bed_length_mm,
                    min_thickness_mm,
                    max_thickness_mm,
                    note.strip(),
                    now_iso(),
                ),
            )
            roller_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"slab roller code already exists: {code}"
        ) from exc
    return get_roller(store, roller_id)


def retire_roller(store: Store, actor: str, ref: str | int) -> dict[str, Any]:
    with store.write(actor, "slabroller.retire", "slab_roller"):
        roller = get_roller(store, ref)
        if roller["status"] == "retired":
            raise TransitionError(f"slab roller {roller['code']} is already retired")
        update_row(
            store,
            "slab_rollers",
            int(roller["id"]),
            {"status": "retired"},
            _ROLLER_COLUMNS,
        )
    return get_roller(store, ref)


def record_service(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    kind: str,
    on: str | date,
    gap_error_tenths_mm: int = 0,
    note: str = "",
) -> dict[str, Any]:
    """Record a gap check, calibration, canvas change, clean or repair.

    A gap check or calibration must report the measured error across
    the bed. Error beyond a millimetre takes the roller out of
    service; a calibration inside half a millimetre returns a roller
    in maintenance to work. Canvas and cleaning never change status.
    """
    kind = require_choice(kind, SERVICE_KINDS, "service kind")
    require_range(gap_error_tenths_mm, 0, 100, "gap error tenths of mm")
    if kind in ("gap_check", "calibration") and gap_error_tenths_mm == 0:
        raise ValidationError(
            f"a {kind} must report the measured gap error; use 1 tenth"
            " of a millimetre for a roller running true"
        )
    if kind not in ("gap_check", "calibration") and gap_error_tenths_mm:
        raise ValidationError(f"a {kind} does not measure the roller gap")
    serviced_on = parse_date(on, "serviced on")
    with store.write(actor, "slabroller.service", "slab_roller"):
        roller = get_roller(store, ref)
        if roller["status"] == "retired":
            raise TransitionError(f"slab roller {roller['code']} is retired")
        store.conn.execute(
            "INSERT INTO slab_roller_services (roller_id, kind, serviced_on,"
            " gap_error_tenths_mm, note, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (
                roller["id"],
                kind,
                serviced_on.isoformat(),
                gap_error_tenths_mm,
                note.strip(),
                now_iso(),
            ),
        )
        changes: dict[str, Any] = {"last_service_on": serviced_on.isoformat()}
        if kind == "canvas":
            changes["canvas_changed_on"] = serviced_on.isoformat()
        if kind in ("gap_check", "calibration"):
            if gap_error_tenths_mm > GAP_FAIL_TENTHS_MM:
                changes["status"] = "maintenance"
            elif (
                kind == "calibration"
                and gap_error_tenths_mm <= GAP_PASS_TENTHS_MM
                and roller["status"] == "maintenance"
            ):
                changes["status"] = "active"
        update_row(store, "slab_rollers", int(roller["id"]), changes, _ROLLER_COLUMNS)
    return get_roller(store, ref)


def list_services(store: Store, ref: str | int) -> list[dict[str, Any]]:
    roller = get_roller(store, ref)
    return store.all(
        "SELECT s.*, ro.code AS roller_code FROM slab_roller_services s"
        " JOIN slab_rollers ro ON ro.id = s.roller_id WHERE s.roller_id = ?"
        " ORDER BY s.serviced_on, s.id",
        (roller["id"],),
    )


def passes_needed(start_thickness_mm: int, thickness_mm: int) -> int:
    """Passes so no single pass bites more than MAX_BITE_MM."""
    drop = start_thickness_mm - thickness_mm
    if drop <= 0:
        return 1
    return max(1, -(-drop // MAX_BITE_MM))


def record_run(
    store: Store,
    actor: str,
    *,
    code: str,
    roller_ref: str | int,
    member_ref: str | int,
    clay_ref: str | int,
    on: str | date,
    moisture_tenths: int,
    start_thickness_mm: int,
    thickness_mm: int,
    passes: int,
    slab_width_mm: int,
    slab_length_mm: int,
    slabs: int,
    clay_tenths_kg: int,
    trim_tenths_kg: int = 0,
    texture: str = "smooth",
    defect: str = "none",
    defect_count: int = 0,
    note: str = "",
) -> dict[str, Any]:
    code = require_code(code, "slab run code")
    texture = require_choice(texture, TEXTURES, "slab texture")
    defect = require_choice(defect, DEFECTS, "slab defect")
    require_range(moisture_tenths, 50, 400, "moisture tenths of a percent")
    if not MOISTURE_MIN_TENTHS <= moisture_tenths <= MOISTURE_MAX_TENTHS:
        raise ValidationError(
            f"moisture {moisture_tenths} tenths % is outside the slab"
            f" window {MOISTURE_MIN_TENTHS}-{MOISTURE_MAX_TENTHS}:"
            " drier tears at the edges, wetter sticks to the canvas"
        )
    require_range(start_thickness_mm, 3, 120, "start thickness mm")
    require_range(thickness_mm, 1, 80, "slab thickness mm")
    if thickness_mm > start_thickness_mm:
        raise ValidationError(
            f"a roller only thins clay: {thickness_mm} mm out of a"
            f" {start_thickness_mm} mm block is not rolling, it is wishing"
        )
    require_range(passes, 1, 40, "passes")
    needed = passes_needed(start_thickness_mm, thickness_mm)
    if passes < needed:
        raise ValidationError(
            f"dropping {start_thickness_mm} mm to {thickness_mm} mm needs"
            f" at least {needed} passes at {MAX_BITE_MM} mm a bite;"
            f" {passes} passes would tear and laminate the slab"
        )
    require_range(slab_width_mm, 50, 2000, "slab width mm")
    require_range(slab_length_mm, 50, 3000, "slab length mm")
    require_range(slabs, 1, 500, "slabs")
    require_range(clay_tenths_kg, 1, 100000, "clay tenths of kg")
    require_range(trim_tenths_kg, 0, 100000, "trim tenths of kg")
    if trim_tenths_kg >= clay_tenths_kg:
        raise ValidationError("trim cannot weigh as much as the clay rolled")
    require_range(defect_count, 0, 500, "defect count")
    if defect == "none" and defect_count:
        raise ValidationError("defect count without a defect kind")
    if defect != "none" and defect_count == 0:
        raise ValidationError(f"a {defect} run must count its defective slabs")
    if defect_count > slabs:
        raise ValidationError("more defective slabs than slabs rolled")
    run_on = parse_date(on, "run on")
    try:
        with store.write(actor, "slabroller.run", "slab_run", detail={"code": code}):
            roller = get_roller(store, roller_ref)
            if roller["status"] != "active":
                raise TransitionError(
                    f"slab roller {roller['code']} is {roller['status']};"
                    " it rolls nothing until it is back in service"
                )
            if not (
                int(roller["min_thickness_mm"])
                <= thickness_mm
                <= int(roller["max_thickness_mm"])
            ):
                raise ValidationError(
                    f"roller {roller['code']} rolls"
                    f" {roller['min_thickness_mm']}-{roller['max_thickness_mm']}"
                    f" mm, not {thickness_mm} mm"
                )
            if slab_width_mm > int(roller["bed_width_mm"]):
                raise ValidationError(
                    f"a {slab_width_mm} mm slab does not fit the"
                    f" {roller['bed_width_mm']} mm bed of {roller['code']}"
                )
            if slab_length_mm > int(roller["bed_length_mm"]):
                raise ValidationError(
                    f"a {slab_length_mm} mm slab overhangs the"
                    f" {roller['bed_length_mm']} mm bed of {roller['code']}"
                )
            member = members.require_active(store, member_ref)
            clay = clays.get_clay(store, clay_ref)
            cursor = store.conn.execute(
                "INSERT INTO slab_runs (code, roller_id, member_id, clay_id,"
                " run_on, moisture_tenths, start_thickness_mm, thickness_mm,"
                " passes, slab_width_mm, slab_length_mm, slabs,"
                " clay_tenths_kg, trim_tenths_kg, texture, defect,"
                " defect_count, note, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,"
                " ?, ?)",
                (
                    code,
                    roller["id"],
                    member["id"],
                    clay["id"],
                    run_on.isoformat(),
                    moisture_tenths,
                    start_thickness_mm,
                    thickness_mm,
                    passes,
                    slab_width_mm,
                    slab_length_mm,
                    slabs,
                    clay_tenths_kg,
                    trim_tenths_kg,
                    texture,
                    defect,
                    defect_count,
                    note.strip(),
                    now_iso(),
                ),
            )
            run_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"slab run code already exists: {code}"
        ) from exc
    return get_run(store, run_id)


def get_run(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "slab_runs", ref)
    if row is None:
        raise NotFoundError(f"slab run not found: {ref}")
    joined = store.one(f"{_RUN_SELECT} WHERE r.id = ?", (row["id"],))
    if joined is None:  # pragma: no cover - row was just read
        raise NotFoundError(f"slab run not found: {ref}")
    return _decorate_run(joined)


def list_runs(
    store: Store, *, roller_ref: str = "", defect: str = "", texture: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if roller_ref:
        clauses.append("r.roller_id = ?")
        params.append(get_roller(store, roller_ref)["id"])
    if defect:
        clauses.append("r.defect = ?")
        params.append(require_choice(defect, DEFECTS, "slab defect"))
    if texture:
        clauses.append("r.texture = ?")
        params.append(require_choice(texture, TEXTURES, "slab texture"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(f"{_RUN_SELECT}{where} ORDER BY r.run_on, r.code", tuple(params))
    return [_decorate_run(row) for row in rows]


def slabroller_attention(store: Store, *, on: str | date) -> list[dict[str, Any]]:
    today = parse_date(on, "attention on")
    attention = []
    for roller in list_rollers(store):
        if roller["status"] == "retired":
            continue
        reasons = []
        if roller["status"] == "maintenance":
            reasons.append("in_maintenance_calibrate_to_return")
        if int(roller["runs"] or 0) == 0:
            reasons.append("never_used")
        if (
            roller["defect_pct"] is not None
            and int(roller["defect_pct"]) > 20
            and int(roller["runs"] or 0) >= 2
        ):
            reasons.append("defect_prone")
        last = roller.get("last_service_on") or roller.get("last_service")
        if not last:
            reasons.append("never_gap_checked")
        elif (today - parse_date(str(last))).days > CALIBRATION_DUE_DAYS:
            reasons.append("gap_check_overdue")
        if reasons:
            attention.append({**roller, "reasons": reasons})
    return attention


def slabroller_report(store: Store) -> dict[str, Any]:
    rows = store.all(
        "SELECT ro.code AS roller_code, ro.status, ro.drive,"
        " COUNT(r.id) AS runs, COALESCE(SUM(r.slabs), 0) AS slabs,"
        " COALESCE(SUM(r.defect_count), 0) AS defects,"
        " COALESCE(SUM(r.clay_tenths_kg), 0) AS clay_tenths_kg,"
        " COALESCE(SUM(r.trim_tenths_kg), 0) AS trim_tenths_kg,"
        " AVG(r.thickness_mm) AS mean_thickness_mm,"
        " AVG(r.moisture_tenths) AS mean_moisture_tenths"
        " FROM slab_rollers ro LEFT JOIN slab_runs r ON r.roller_id = ro.id"
        " GROUP BY ro.id ORDER BY ro.code"
    )
    rollers = []
    for row in rows:
        slabs = int(row["slabs"] or 0)
        clay = int(row["clay_tenths_kg"] or 0)
        rollers.append(
            {
                **row,
                "defect_pct": (
                    round(100 * int(row["defects"] or 0) / slabs) if slabs else None
                ),
                "waste_pct": (
                    round(100 * int(row["trim_tenths_kg"] or 0) / clay)
                    if clay
                    else None
                ),
                "mean_thickness_mm": (
                    round(float(row["mean_thickness_mm"]), 1)
                    if row["mean_thickness_mm"] is not None
                    else None
                ),
                "mean_moisture_tenths": (
                    round(float(row["mean_moisture_tenths"]))
                    if row["mean_moisture_tenths"] is not None
                    else None
                ),
            }
        )
    warnings = [
        f"{r['roller_code']} loses {r['defect_pct']}% of slabs to defects;"
        " check the gap and the canvas before blaming the clay"
        for r in rollers
        if r["defect_pct"] is not None and int(r["defect_pct"]) > 20 and r["runs"] >= 2
    ]
    warnings.extend(
        f"{r['roller_code']} trims away {r['waste_pct']}% of rolled clay;"
        " roll nearer the finished size"
        for r in rollers
        if r["waste_pct"] is not None and int(r["waste_pct"]) > 35 and r["runs"] >= 2
    )
    return {"rollers": rollers, "warnings": warnings}


def slabroller_summary(store: Store, *, on: str | date) -> dict[str, Any]:
    rollers = list_rollers(store)
    return {
        "rollers": len(rollers),
        "active": sum(1 for r in rollers if r["status"] == "active"),
        "maintenance": sum(1 for r in rollers if r["status"] == "maintenance"),
        "runs": sum(int(r["runs"] or 0) for r in rollers),
        "slabs": sum(int(r["slabs"] or 0) for r in rollers),
        "attention": [str(r["code"]) for r in slabroller_attention(store, on=on)],
    }
