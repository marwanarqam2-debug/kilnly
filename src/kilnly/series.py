"""Repeat production series: throwing the same form to a tolerance.

A dinner service, a cafe order of forty mugs, a market stall of
bowls: series work is judged on sameness, not on any single pot.
A run declares the fired size it must land on -- height, diameter
and weight -- and the tolerance band around it. The wet size the
thrower actually aims at is derived from the clay body's total
shrinkage, because a mug thrown to its fired height comes out of
the kiln a size too small.

Pieces join a run only if they are the run's own work: same maker,
same clay, same form, still wet enough to be part of the throwing
session, and not already counted in another run -- a pot cannot
fill two orders. Each piece is measured once it is trimmed; the
verdict is pass only when every dimension sits inside the band,
and the report names which way the failures lean, because a run
drifting tall is a throwing habit to correct, not bad luck.

A run completes only when the target count of passing pieces
exists; spares beyond the target are allowed, since kilns take
their tax later. Yield, pace and the remaining count are reported
so a maker can see, mid-run, whether the order is still makeable.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Any

from . import clays, members, pieces
from .errors import (
    ConflictError,
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .store import Store, lookup_code_or_id, rows_by_id, update_row
from .values import now_iso, parse_date, require_choice, require_code, require_range

STATUSES = ("planned", "throwing", "trimming", "complete", "abandoned")
VERDICTS = ("pending", "pass", "undersize", "oversize", "mixed")
WET_STATUSES = ("thrown", "trimmed", "drying")
LOW_YIELD_PCT = 70
_RUN_COLUMNS = frozenset({"status", "completed_on", "note"})


def _decorate(
    row: dict[str, Any], member_code: Any, clay: dict[str, Any]
) -> dict[str, Any]:
    shrinkage = int(clay["shrinkage_tenths"])  # tenths of a percent
    # Wet size = fired size / (1 - shrinkage), rounded to whole mm/g.
    divisor = 1000 - shrinkage
    return {
        **row,
        "member_code": member_code,
        "clay_code": clay["code"],
        "shrinkage_tenths": shrinkage,
        "wet_height_mm": round(int(row["target_height_mm"]) * 1000 / divisor),
        "wet_diameter_mm": round(int(row["target_diameter_mm"]) * 1000 / divisor),
        "wet_weight_grams": round(int(row["target_weight_grams"]) * 1000 / divisor),
    }


def _decorate_rows(store: Store, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    member_rows = rows_by_id(store, "members", [int(row["member_id"]) for row in rows])
    clay_rows = rows_by_id(store, "clays", [int(row["clay_id"]) for row in rows])
    return [
        _decorate(
            row,
            member_rows[int(row["member_id"])]["code"],
            clay_rows[int(row["clay_id"])],
        )
        for row in rows
    ]


def get_run(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "production_runs", ref)
    if row is None:
        raise NotFoundError(f"production run not found: {ref}")
    return _decorate_rows(store, [row])[0]


def list_runs(
    store: Store, *, status: str = "", member_ref: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, STATUSES, "run status"))
    if member_ref:
        clauses.append("member_id = ?")
        params.append(members.get_member(store, member_ref)["id"])
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM production_runs{where} ORDER BY started_on, code",  # noqa: S608
        tuple(params),
    )
    return _decorate_rows(store, rows)


def add_run(
    store: Store,
    actor: str,
    *,
    code: str,
    member_ref: str | int,
    clay_ref: str | int,
    form: str,
    target_count: int,
    target_height_mm: int,
    target_diameter_mm: int,
    target_weight_grams: int,
    tolerance_pct: int = 5,
    started_on: str | date,
    due_on: str | date | None = None,
    note: str = "",
) -> dict[str, Any]:
    code = require_code(code, "run code")
    form = require_choice(form, pieces.FORMS, "form")
    require_range(target_count, 2, 500, "target count")
    require_range(target_height_mm, 10, 1000, "target height mm")
    require_range(target_diameter_mm, 10, 1000, "target diameter mm")
    require_range(target_weight_grams, 10, 50000, "target weight grams")
    require_range(tolerance_pct, 1, 20, "tolerance percent")
    started = parse_date(started_on, "started on")
    due = parse_date(due_on, "due on") if due_on else None
    if due is not None and due < started:
        raise ValidationError("a run cannot be due before it starts")
    try:
        with store.write(actor, "series.add", "production_run", detail={"code": code}):
            member = members.require_active(store, member_ref)
            clay = clays.get_clay(store, clay_ref)
            if clay["status"] != "active":
                raise ValidationError(f"clay {clay['code']} is {clay['status']}")
            cursor = store.conn.execute(
                "INSERT INTO production_runs (code, member_id, clay_id, form,"
                " target_count, target_height_mm, target_diameter_mm,"
                " target_weight_grams, tolerance_pct, status, started_on,"
                " due_on, note, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'planned', ?, ?, ?, ?)",
                (
                    code,
                    member["id"],
                    clay["id"],
                    form,
                    target_count,
                    target_height_mm,
                    target_diameter_mm,
                    target_weight_grams,
                    tolerance_pct,
                    started.isoformat(),
                    due.isoformat() if due else None,
                    note.strip(),
                    now_iso(),
                ),
            )
            run_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(exc, f"run code already exists: {code}") from exc
    return get_run(store, run_id)


def _transition(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    action: str,
    allowed: tuple[str, ...],
    target: str,
    on: str | date | None = None,
    note: str = "",
) -> dict[str, Any]:
    with store.write(actor, f"series.{action}", "production_run"):
        run = get_run(store, ref)
        if run["status"] not in allowed:
            raise TransitionError(
                f"run {run['code']} is {run['status']}; cannot {action}"
            )
        updates: dict[str, Any] = {"status": target}
        if target in ("complete", "abandoned"):
            updates["completed_on"] = parse_date(on or date.today()).isoformat()
        if note.strip():
            updates["note"] = note.strip()
        update_row(store, "production_runs", int(run["id"]), updates, _RUN_COLUMNS)
    return get_run(store, ref)


def start_run(store: Store, actor: str, ref: str | int) -> dict[str, Any]:
    return _transition(
        store, actor, ref, action="start", allowed=("planned",), target="throwing"
    )


def begin_trimming(store: Store, actor: str, ref: str | int) -> dict[str, Any]:
    with store.write(actor, "series.trimming", "production_run"):
        run = get_run(store, ref)
        if run["status"] != "throwing":
            raise TransitionError(
                f"run {run['code']} is {run['status']}; trimming follows throwing"
            )
        if not _entries(store, int(run["id"])):
            raise ValidationError("nothing thrown yet; there is nothing to trim")
        update_row(
            store,
            "production_runs",
            int(run["id"]),
            {"status": "trimming"},
            _RUN_COLUMNS,
        )
    return get_run(store, ref)


def abandon_run(
    store: Store, actor: str, ref: str | int, *, on: str | date, reason: str
) -> dict[str, Any]:
    if not reason.strip():
        raise ValidationError("abandoning a run needs a reason")
    return _transition(
        store,
        actor,
        ref,
        action="abandon",
        allowed=("planned", "throwing", "trimming"),
        target="abandoned",
        on=on,
        note=reason,
    )


def _entries(store: Store, run_id: int) -> list[dict[str, Any]]:
    rows = store.all(
        "SELECT * FROM production_entries WHERE run_id = ? ORDER BY id", (run_id,)
    )
    result = []
    for row in rows:
        piece = pieces.get_piece(store, int(row["piece_id"]))
        result.append(
            {**row, "piece_code": piece["code"], "piece_status": piece["status"]}
        )
    return result


def _verdict(run: dict[str, Any], height: int, diameter: int, weight: int) -> str:
    tol = int(run["tolerance_pct"])
    directions = set()
    for measured, target in (
        (height, int(run["target_height_mm"])),
        (diameter, int(run["target_diameter_mm"])),
        (weight, int(run["target_weight_grams"])),
    ):
        deviation_pct = abs(measured - target) * 100
        if deviation_pct > tol * target:
            directions.add("over" if measured > target else "under")
    if not directions:
        return "pass"
    if directions == {"over"}:
        return "oversize"
    if directions == {"under"}:
        return "undersize"
    return "mixed"


def add_piece_to_run(
    store: Store, actor: str, ref: str | int, *, piece_ref: str | int
) -> dict[str, Any]:
    with store.write(actor, "series.add_piece", "production_entry"):
        run = get_run(store, ref)
        if run["status"] not in ("throwing", "trimming"):
            raise TransitionError(
                f"run {run['code']} is {run['status']}; pieces join while"
                " throwing or trimming"
            )
        piece = pieces.get_piece(store, piece_ref)
        if int(piece["member_id"]) != int(run["member_id"]):
            raise ValidationError(
                f"piece {piece['code']} belongs to {piece['member_code']},"
                f" not {run['member_code']}"
            )
        if int(piece["clay_id"]) != int(run["clay_id"]):
            raise ValidationError(
                f"piece {piece['code']} is {piece['clay_code']},"
                f" the run throws {run['clay_code']}"
            )
        if piece["form"] != run["form"]:
            raise ValidationError(
                f"piece {piece['code']} is a {piece['form']},"
                f" the run throws {run['form']}s"
            )
        if piece["status"] not in WET_STATUSES:
            raise ValidationError(
                f"piece {piece['code']} is {piece['status']}; a series is"
                " assembled from wet ware"
            )
        existing = store.one(
            "SELECT run_id FROM production_entries WHERE piece_id = ?",
            (piece["id"],),
        )
        if existing is not None:
            raise ConflictError(f"piece {piece['code']} already counts in another run")
        cursor = store.conn.execute(
            "INSERT INTO production_entries (run_id, piece_id, verdict, created_at)"
            " VALUES (?, ?, 'pending', ?)",
            (run["id"], piece["id"], now_iso()),
        )
        entry_id = int(cursor.lastrowid or 0)
    row = store.one("SELECT * FROM production_entries WHERE id = ?", (entry_id,))
    if row is None:  # pragma: no cover - just inserted
        raise NotFoundError("production entry vanished")
    return {**row, "run_code": run["code"], "piece_code": piece["code"]}


def measure_piece(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    piece_ref: str | int,
    height_mm: int,
    diameter_mm: int,
    weight_grams: int,
) -> dict[str, Any]:
    require_range(height_mm, 5, 1200, "height mm")
    require_range(diameter_mm, 5, 1200, "diameter mm")
    require_range(weight_grams, 5, 60000, "weight grams")
    with store.write(actor, "series.measure", "production_entry"):
        run = get_run(store, ref)
        if run["status"] not in ("throwing", "trimming"):
            raise TransitionError(
                f"run {run['code']} is {run['status']}; measuring is closed"
            )
        piece = pieces.get_piece(store, piece_ref)
        entry = store.one(
            "SELECT * FROM production_entries WHERE run_id = ? AND piece_id = ?",
            (run["id"], piece["id"]),
        )
        if entry is None:
            raise NotFoundError(f"piece {piece['code']} is not in run {run['code']}")
        verdict = _verdict(run, height_mm, diameter_mm, weight_grams)
        store.conn.execute(
            "UPDATE production_entries SET height_mm = ?, diameter_mm = ?,"
            " weight_grams = ?, verdict = ? WHERE id = ?",
            (height_mm, diameter_mm, weight_grams, verdict, entry["id"]),
        )
    return {
        "run_code": run["code"],
        "piece_code": piece["code"],
        "height_mm": height_mm,
        "diameter_mm": diameter_mm,
        "weight_grams": weight_grams,
        "verdict": verdict,
    }


def run_report(
    store: Store, ref: str | int, *, on: str | date | None = None
) -> dict[str, Any]:
    run = get_run(store, ref)
    entries = _entries(store, int(run["id"]))
    measured = [e for e in entries if e["verdict"] != "pending"]
    passing = [e for e in entries if e["verdict"] == "pass"]
    by_verdict: dict[str, int] = {}
    for entry in entries:
        by_verdict[str(entry["verdict"])] = by_verdict.get(str(entry["verdict"]), 0) + 1

    def mean_deviation(key: str, target_key: str) -> int | None:
        if not measured:
            return None
        total = sum(int(e[key]) - int(run[target_key]) for e in measured)
        return round(total / len(measured))

    today = parse_date(on) if on else date.today()
    started = parse_date(str(run["started_on"]))
    elapsed = max(0, (today - started).days)
    yield_pct = (len(passing) * 100 // len(measured)) if measured else None
    remaining = max(0, int(run["target_count"]) - len(passing))
    warnings: list[str] = []
    if yield_pct is not None and len(measured) >= 5 and yield_pct < LOW_YIELD_PCT:
        warnings.append(
            f"yield {yield_pct}% is under {LOW_YIELD_PCT}%; check the"
            " wet size against the clay shrinkage"
        )
    if by_verdict.get("oversize", 0) >= 3 and not by_verdict.get("undersize"):
        warnings.append("failures all lean oversize; throw smaller or trim more")
    if by_verdict.get("undersize", 0) >= 3 and not by_verdict.get("oversize"):
        warnings.append("failures all lean undersize; throw bigger")
    if (
        run["due_on"]
        and run["status"] in ("planned", "throwing", "trimming")
        and today > parse_date(str(run["due_on"]))
        and remaining
    ):
        warnings.append(f"past due {run['due_on']} with {remaining} still to pass")
    return {
        "run_code": run["code"],
        "status": run["status"],
        "form": run["form"],
        "member_code": run["member_code"],
        "clay_code": run["clay_code"],
        "target_count": run["target_count"],
        "entered": len(entries),
        "measured": len(measured),
        "passing": len(passing),
        "remaining": remaining,
        "yield_pct": yield_pct,
        "by_verdict": by_verdict,
        "mean_height_deviation_mm": mean_deviation("height_mm", "target_height_mm"),
        "mean_diameter_deviation_mm": mean_deviation(
            "diameter_mm", "target_diameter_mm"
        ),
        "mean_weight_deviation_grams": mean_deviation(
            "weight_grams", "target_weight_grams"
        ),
        "wet_height_mm": run["wet_height_mm"],
        "wet_diameter_mm": run["wet_diameter_mm"],
        "wet_weight_grams": run["wet_weight_grams"],
        "elapsed_days": elapsed,
        "pieces_per_day_tenths": (len(entries) * 10 // elapsed if elapsed else None),
        "warnings": warnings,
    }


def complete_run(
    store: Store, actor: str, ref: str | int, *, on: str | date
) -> dict[str, Any]:
    with store.write(actor, "series.complete", "production_run"):
        run = get_run(store, ref)
        if run["status"] not in ("throwing", "trimming"):
            raise TransitionError(
                f"run {run['code']} is {run['status']}; it cannot complete"
            )
        report = run_report(store, ref, on=on)
        if int(report["passing"]) < int(run["target_count"]):
            raise ValidationError(
                f"{report['passing']} passing of {run['target_count']} needed;"
                f" {report['remaining']} still to make"
            )
        update_row(
            store,
            "production_runs",
            int(run["id"]),
            {"status": "complete", "completed_on": parse_date(on).isoformat()},
            _RUN_COLUMNS,
        )
    return run_report(store, ref, on=on)


def series_summary(store: Store) -> dict[str, Any]:
    runs = list_runs(store)
    by_status: dict[str, int] = {}
    for run in runs:
        by_status[str(run["status"])] = by_status.get(str(run["status"]), 0) + 1
    entries = store.all("SELECT verdict FROM production_entries")
    passing = sum(1 for e in entries if e["verdict"] == "pass")
    measured = sum(1 for e in entries if e["verdict"] != "pending")
    return {
        "runs": len(runs),
        "by_status": by_status,
        "pieces_entered": len(entries),
        "pieces_passing": passing,
        "yield_pct": (passing * 100 // measured) if measured else None,
        "open_runs": [
            str(r["code"]) for r in runs if r["status"] in ("throwing", "trimming")
        ],
    }
