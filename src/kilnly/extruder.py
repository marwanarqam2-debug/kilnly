"""Extruder dies and extrusion runs: coils, hollow forms and tile.

A pugmill extruder pushes clay through a die: solid coils for
hand-building, hollow sections for tubes and teapot spouts, flat
tile, handle stock. Each die is registered with its shape, its
opening dimensions and a wear rating; a worn die tears the clay
surface and a retired die is refused outright. Runs bind a die,
a member and a clay body, and the clay moisture must sit in the
extrusion window -- too dry and the column tears, too wet and
it slumps as it leaves the die.

A run weighs clay in, measures the column out, and cuts it into
lengths: cuts times cut length may not exceed the column, the
offcut is waste, and the finished length after firing is
predicted from the clay body's shrinkage. Defects (tearing,
lamination, air pockets, slumping) are counted per run, die
wear grows with throughput, and the report shows which dies and
moisture bands produce clean extrusions.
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
from .store import (
    Store,
    aggregates_by_parent,
    grouped_rows,
    lookup_code_or_id,
    rows_by_id,
    update_row,
)
from .values import now_iso, parse_date, require_choice, require_code, require_range

SHAPES = ("coil", "hollow", "tile", "handle", "square", "hex")
DIE_STATUSES = ("active", "worn", "retired")
DEFECTS = ("tearing", "lamination", "air_pockets", "slumping", "none")
MOISTURE_MIN_TENTHS = 170
MOISTURE_MAX_TENTHS = 260
WORN_WEAR = 80
_DIE_COLUMNS = frozenset({"status", "wear_rating", "last_sharpened_on"})


def _decorate_die(row: dict[str, Any], runs: dict[str, Any] | None) -> dict[str, Any]:
    return {
        **row,
        "runs": int((runs or {}).get("runs") or 0),
        "total_input_tenths_kg": int((runs or {}).get("total_input") or 0),
        "total_cuts": int((runs or {}).get("total_cuts") or 0),
        "defect_runs": int((runs or {}).get("defect_runs") or 0),
        "last_run_on": (runs or {}).get("last_run_on"),
    }


def _decorate_die_rows(
    store: Store, rows: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    aggregates = aggregates_by_parent(
        store,
        "extrusion_runs",
        "die_id",
        {
            "runs": "COUNT(*)",
            "total_input": "COALESCE(SUM(input_tenths_kg), 0)",
            "total_cuts": "COALESCE(SUM(cuts), 0)",
            "defect_runs": (
                "COALESCE(SUM(CASE WHEN defect != 'none'" " THEN 1 ELSE 0 END), 0)"
            ),
            "last_run_on": "MAX(run_on)",
        },
        [int(row["id"]) for row in rows],
        allowed_columns=frozenset({"die_id"}),
    )
    return [_decorate_die(row, aggregates.get(int(row["id"]))) for row in rows]


def get_die(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "extruder_dies", ref)
    if row is None:
        raise NotFoundError(f"extruder die not found: {ref}")
    return _decorate_die_rows(store, [row])[0]


def list_dies(
    store: Store, *, status: str = "", shape: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, DIE_STATUSES, "die status"))
    if shape:
        clauses.append("shape = ?")
        params.append(require_choice(shape, SHAPES, "die shape"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM extruder_dies{where} ORDER BY shape, code",  # noqa: S608
        tuple(params),
    )
    return _decorate_die_rows(store, rows)


def add_die(
    store: Store,
    actor: str,
    *,
    code: str,
    shape: str,
    width_mm: int,
    height_mm: int = 0,
    material: str = "steel",
    note: str = "",
) -> dict[str, Any]:
    code = require_code(code, "die code")
    shape = require_choice(shape, SHAPES, "die shape")
    require_range(width_mm, 3, 300, "die width mm")
    require_range(height_mm, 0, 300, "die height mm")
    if shape in ("tile", "square", "hex") and height_mm == 0:
        raise ValidationError(f"a {shape} die needs its height as well as width")
    if shape == "coil" and height_mm not in (0, width_mm):
        raise ValidationError("a coil die is round: height equals width or is omitted")
    try:
        with store.write(
            actor, "extruder.add_die", "extruder_die", detail={"code": code}
        ):
            cursor = store.conn.execute(
                "INSERT INTO extruder_dies (code, shape, width_mm, height_mm,"
                " material, status, wear_rating, note, created_at)"
                " VALUES (?, ?, ?, ?, ?, 'active', 0, ?, ?)",
                (
                    code,
                    shape,
                    width_mm,
                    height_mm or width_mm,
                    material.strip() or "steel",
                    note.strip(),
                    now_iso(),
                ),
            )
            die_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(exc, f"die code already exists: {code}") from exc
    return get_die(store, die_id)


def sharpen_die(
    store: Store, actor: str, ref: str | int, *, on: str | date
) -> dict[str, Any]:
    sharpened = parse_date(on, "sharpened on")
    with store.write(actor, "extruder.sharpen", "extruder_die"):
        die = get_die(store, ref)
        if die["status"] == "retired":
            raise TransitionError(f"die {die['code']} is retired")
        update_row(
            store,
            "extruder_dies",
            int(die["id"]),
            {
                "wear_rating": 0,
                "status": "active",
                "last_sharpened_on": sharpened.isoformat(),
            },
            _DIE_COLUMNS,
        )
    return get_die(store, ref)


def retire_die(store: Store, actor: str, ref: str | int) -> dict[str, Any]:
    with store.write(actor, "extruder.retire", "extruder_die"):
        die = get_die(store, ref)
        if die["status"] == "retired":
            raise TransitionError(f"die {die['code']} is already retired")
        update_row(
            store,
            "extruder_dies",
            int(die["id"]),
            {"status": "retired"},
            _DIE_COLUMNS,
        )
    return get_die(store, ref)


def record_run(
    store: Store,
    actor: str,
    *,
    code: str,
    die_ref: str | int,
    member_ref: str | int,
    clay_ref: str | int,
    on: str | date,
    moisture_tenths: int,
    input_tenths_kg: int,
    column_length_mm: int,
    cut_length_mm: int,
    cuts: int,
    defect: str = "none",
    defect_count: int = 0,
    note: str = "",
) -> dict[str, Any]:
    code = require_code(code, "extrusion run code")
    defect = require_choice(defect, DEFECTS, "extrusion defect")
    require_range(moisture_tenths, 50, 400, "moisture tenths of a percent")
    if not MOISTURE_MIN_TENTHS <= moisture_tenths <= MOISTURE_MAX_TENTHS:
        raise ValidationError(
            f"moisture {moisture_tenths} tenths % is outside the"
            f" extrusion window {MOISTURE_MIN_TENTHS}-{MOISTURE_MAX_TENTHS}:"
            " drier tears, wetter slumps"
        )
    require_range(input_tenths_kg, 1, 100000, "input tenths of kg")
    require_range(column_length_mm, 10, 100000, "column length mm")
    require_range(cut_length_mm, 10, 10000, "cut length mm")
    require_range(cuts, 1, 10000, "cuts")
    require_range(defect_count, 0, 10000, "defect count")
    if cuts * cut_length_mm > column_length_mm:
        raise ValidationError(
            f"{cuts} cuts of {cut_length_mm} mm need"
            f" {cuts * cut_length_mm} mm of column; only"
            f" {column_length_mm} mm was extruded"
        )
    if defect == "none" and defect_count:
        raise ValidationError("defect count without a defect kind")
    if defect != "none" and defect_count == 0:
        raise ValidationError(f"a {defect} run must count its defective cuts")
    if defect_count > cuts:
        raise ValidationError("more defective cuts than cuts made")
    run_on = parse_date(on, "run on")
    try:
        with store.write(actor, "extruder.run", "extrusion_run", detail={"code": code}):
            die = get_die(store, die_ref)
            if die["status"] == "retired":
                raise TransitionError(
                    f"die {die['code']} is retired; it extrudes no more"
                )
            member = members.require_active(store, member_ref)
            clay = clays.get_clay(store, clay_ref)
            shrinkage_tenths = int(clay["shrinkage_tenths"])
            finished_cut_mm = round(cut_length_mm * (1000 - shrinkage_tenths) / 1000)
            cursor = store.conn.execute(
                "INSERT INTO extrusion_runs (code, die_id, member_id, clay_id,"
                " run_on, moisture_tenths, input_tenths_kg, column_length_mm,"
                " cut_length_mm, cuts, finished_cut_mm, defect, defect_count,"
                " note, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    code,
                    die["id"],
                    member["id"],
                    clay["id"],
                    run_on.isoformat(),
                    moisture_tenths,
                    input_tenths_kg,
                    column_length_mm,
                    cut_length_mm,
                    cuts,
                    finished_cut_mm,
                    defect,
                    defect_count,
                    note.strip(),
                    now_iso(),
                ),
            )
            run_id = int(cursor.lastrowid or 0)
            wear = min(100, int(die["wear_rating"]) + max(1, input_tenths_kg // 200))
            update_row(
                store,
                "extruder_dies",
                int(die["id"]),
                {
                    "wear_rating": wear,
                    "status": "worn" if wear >= WORN_WEAR else die["status"],
                },
                _DIE_COLUMNS,
            )
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"extrusion run code already exists: {code}"
        ) from exc
    return get_run(store, run_id)


def _decorate_run(
    row: dict[str, Any],
    die: dict[str, Any],
    member: dict[str, Any],
    clay: dict[str, Any],
) -> dict[str, Any]:
    usable_mm = int(row["cuts"]) * int(row["cut_length_mm"])
    return {
        **row,
        "die_code": die["code"],
        "member_code": member["code"],
        "clay_code": clay["code"],
        "offcut_mm": int(row["column_length_mm"]) - usable_mm,
        "good_cuts": int(row["cuts"]) - int(row["defect_count"]),
        "die_wear_rating": die["wear_rating"],
    }


def _decorate_run_rows(
    store: Store, rows: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    if not rows:
        return []
    die_rows = rows_by_id(store, "extruder_dies", [int(row["die_id"]) for row in rows])
    member_rows = rows_by_id(store, "members", [int(row["member_id"]) for row in rows])
    clay_rows = rows_by_id(store, "clays", [int(row["clay_id"]) for row in rows])
    return [
        _decorate_run(
            row,
            die_rows[int(row["die_id"])],
            member_rows[int(row["member_id"])],
            clay_rows[int(row["clay_id"])],
        )
        for row in rows
    ]


def get_run(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "extrusion_runs", ref)
    if row is None:
        raise NotFoundError(f"extrusion run not found: {ref}")
    return _decorate_run_rows(store, [row])[0]


def list_runs(
    store: Store, *, die_ref: str = "", defect: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if die_ref:
        clauses.append("die_id = ?")
        params.append(get_die(store, die_ref)["id"])
    if defect:
        clauses.append("defect = ?")
        params.append(require_choice(defect, DEFECTS, "extrusion defect"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM extrusion_runs{where} ORDER BY run_on, code",  # noqa: S608
        tuple(params),
    )
    return _decorate_run_rows(store, rows)


def extruder_attention(store: Store) -> list[dict[str, Any]]:
    attention = []
    for die in list_dies(store):
        reasons = []
        if die["status"] == "worn":
            reasons.append("worn_sharpen_or_retire")
        if die["status"] == "active" and die["runs"] == 0:
            reasons.append("never_used")
        if die["runs"] >= 3 and int(die["defect_runs"]) * 2 > int(die["runs"]):
            reasons.append("defect_prone")
        if reasons:
            attention.append({**die, "reasons": reasons})
    return attention


def extruder_report(store: Store) -> dict[str, Any]:
    dies = []
    listed = list_dies(store)
    grouped = grouped_rows(
        store,
        "extrusion_runs",
        "die_id",
        [int(die["id"]) for die in listed],
        frozenset({"die_id"}),
    )
    for die in listed:
        runs = grouped[int(die["id"])]
        cuts = sum(int(r["cuts"]) for r in runs)
        defects = sum(int(r["defect_count"]) for r in runs)
        dies.append(
            {
                "die_code": die["code"],
                "shape": die["shape"],
                "status": die["status"],
                "wear_rating": die["wear_rating"],
                "runs": len(runs),
                "cuts": cuts,
                "defect_pct": round(100 * defects / cuts) if cuts else None,
                "mean_moisture_tenths": (
                    round(sum(int(r["moisture_tenths"]) for r in runs) / len(runs))
                    if runs
                    else None
                ),
            }
        )
    warnings = [
        f"{d['die_code']} loses {d['defect_pct']}% of cuts to defects;"
        " sharpen it or check clay moisture"
        for d in dies
        if d["defect_pct"] is not None and int(d["defect_pct"]) > 20 and d["runs"] >= 2
    ]
    return {"dies": dies, "warnings": warnings}


def extruder_summary(store: Store) -> dict[str, Any]:
    dies = list_dies(store)
    return {
        "dies": len(dies),
        "active": sum(1 for d in dies if d["status"] == "active"),
        "worn": sum(1 for d in dies if d["status"] == "worn"),
        "runs": sum(int(d["runs"]) for d in dies),
        "cuts": sum(int(d["total_cuts"]) for d in dies),
        "attention": [str(d["code"]) for d in extruder_attention(store)],
    }
