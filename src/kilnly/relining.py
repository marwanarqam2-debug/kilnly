"""Kiln refractory lining: inspections and relining projects.

The soft brick lining is what stands between a cone-ten firing and
the steel jacket. It spalls, cracks and sheds mortar a firing at a
time, and a studio that never looks inside eventually pays for a
jacket, an element set, or a load. This module keeps the looking
honest:

- An inspection counts the bricks actually examined and how many
  are cracked or spalled, plus a mortar-loss estimate. The verdict
  is computed from those numbers, never typed in: under two percent
  damaged is sound, under five is monitor, under ten (or heavy
  mortar loss) is repair soon, and ten percent damaged -- or five
  percent spalled, the failure that drops brick into the load --
  means reline now. A retired kiln is not inspected.
- The due report names active kilns whose latest verdict demands
  work, whose last inspection is more than 180 days old, or which
  have never been inspected at all.
- A relining project is partial (patch the worst courses) or full
  (strip and rebuild). A full reline needs evidence: a latest
  verdict of repair-soon or reline-now, or a written justification.
  One open project per kiln; starting work puts the kiln into
  maintenance so it cannot be loaded mid-rebuild.
- Work records accumulate bricks laid, mortar used and labour
  minutes against the plan; bricks cannot run past 120% of plan
  without the plan being wrong on paper first. Fresh mortar must
  cure -- two days for a patch, seven for a full lining -- before
  a cure firing at a stated cone proves it. A failed cure firing
  sends the project back to work, counted, not hidden.
- Completion returns the kiln to active, stamps its service date,
  and prices the project: materials plus labour at the stated
  rate, against the budget set at planning.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from typing import Any

from . import kilns, members
from .errors import (
    ConflictError,
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .store import Store, grouped_rows, lookup_code_or_id, rows_by_id
from .values import (
    cone_rank,
    now_iso,
    parse_date,
    parse_tenths,
    require_choice,
    require_code,
    require_range,
)

VERDICTS = ("sound", "monitor", "repair_soon", "reline_now")
SCOPES = ("partial", "full")
PROJECT_STATUSES = (
    "planned",
    "in_progress",
    "curing",
    "cure_fired",
    "completed",
    "cancelled",
)
OPEN_STATUSES = ("planned", "in_progress", "curing", "cure_fired")
INSPECTION_INTERVAL_DAYS = 180
CURE_DAYS = {"partial": 2, "full": 7}
BRICK_OVERRUN_TENTHS = 1200  # 120.0% of plan


def verdict_for(
    bricks_checked: int, cracked: int, spalled: int, mortar_loss_tenths: int
) -> tuple[str, int]:
    """Verdict and damaged share (tenths of a percent) for an inspection."""
    damaged_tenths = (cracked + spalled) * 1000 // bricks_checked
    spalled_tenths = spalled * 1000 // bricks_checked
    if damaged_tenths >= 100 or spalled_tenths >= 50:
        return "reline_now", damaged_tenths
    if damaged_tenths >= 50 or mortar_loss_tenths >= 400:
        return "repair_soon", damaged_tenths
    if damaged_tenths >= 20 or mortar_loss_tenths >= 200:
        return "monitor", damaged_tenths
    return "sound", damaged_tenths


def _decorate_inspection_rows(
    store: Store, rows: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    kiln_rows = rows_by_id(store, "kilns", [int(row["kiln_id"]) for row in rows])
    inspector_rows = rows_by_id(
        store,
        "members",
        [int(row["inspector_id"]) for row in rows if row["inspector_id"] is not None],
    )
    return [
        {
            **row,
            "kiln_code": kiln_rows[int(row["kiln_id"])]["code"],
            "inspector_code": (
                inspector_rows[int(row["inspector_id"])]["code"]
                if row["inspector_id"] is not None
                else None
            ),
        }
        for row in rows
    ]


def get_inspection(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "lining_inspections", ref)
    if row is None:
        raise NotFoundError(f"lining inspection not found: {ref}")
    return _decorate_inspection_rows(store, [row])[0]


def record_inspection(
    store: Store,
    actor: str,
    *,
    code: str,
    kiln_ref: str | int,
    on: str | date,
    bricks_checked: int,
    cracked: int = 0,
    spalled: int = 0,
    mortar_loss: float | int | str = 0,
    inspector_ref: str = "",
    note: str = "",
) -> dict[str, Any]:
    code = require_code(code, "inspection code")
    when = parse_date(on, "inspection date")
    require_range(bricks_checked, 1, 100000, "bricks checked")
    require_range(cracked, 0, bricks_checked, "cracked bricks")
    require_range(spalled, 0, bricks_checked, "spalled bricks")
    if cracked + spalled > bricks_checked:
        raise ValidationError("cracked plus spalled cannot exceed bricks checked")
    mortar_tenths = parse_tenths(mortar_loss, "mortar loss")
    require_range(mortar_tenths, 0, 1000, "mortar loss percent")
    verdict, damaged_tenths = verdict_for(
        bricks_checked, cracked, spalled, mortar_tenths
    )
    try:
        with store.write(
            actor, "relining.inspect", "lining_inspection", detail={"code": code}
        ):
            kiln = kilns.get_kiln(store, kiln_ref)
            if kiln["status"] == "retired":
                raise TransitionError(f"kiln {kiln['code']} is retired")
            inspector_id = None
            if inspector_ref:
                inspector_id = members.require_active(store, inspector_ref)["id"]
            cursor = store.conn.execute(
                "INSERT INTO lining_inspections (code, kiln_id, inspector_id,"
                " on_date, bricks_checked, cracked, spalled,"
                " mortar_loss_tenths, damaged_tenths, verdict, note,"
                " created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    code,
                    kiln["id"],
                    inspector_id,
                    when.isoformat(),
                    bricks_checked,
                    cracked,
                    spalled,
                    mortar_tenths,
                    damaged_tenths,
                    verdict,
                    note.strip(),
                    now_iso(),
                ),
            )
            inspection_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"inspection code already exists: {code}"
        ) from exc
    return get_inspection(store, inspection_id)


def list_inspections(
    store: Store, *, kiln_ref: str = "", verdict: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if kiln_ref:
        clauses.append("kiln_id = ?")
        params.append(kilns.get_kiln(store, kiln_ref)["id"])
    if verdict:
        clauses.append("verdict = ?")
        params.append(require_choice(verdict, VERDICTS, "verdict"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM lining_inspections{where} ORDER BY on_date, code",  # noqa: S608
        tuple(params),
    )
    return _decorate_inspection_rows(store, rows)


def latest_inspection(store: Store, kiln_id: int) -> dict[str, Any] | None:
    row = store.one(
        "SELECT * FROM lining_inspections WHERE kiln_id = ?"
        " ORDER BY on_date DESC, id DESC LIMIT 1",
        (kiln_id,),
    )
    return _decorate_inspection_rows(store, [row])[0] if row else None


def inspection_due(
    store: Store, *, on: str | date | None = None
) -> list[dict[str, Any]]:
    when = parse_date(on, "report date") if on else date.today()
    due: list[dict[str, Any]] = []
    for kiln in kilns.list_kilns(store):
        if kiln["status"] == "retired":
            continue
        latest = latest_inspection(store, int(kiln["id"]))
        if latest is None:
            due.append(
                {
                    "kiln_code": kiln["code"],
                    "reason": "never_inspected",
                    "verdict": None,
                    "last_inspected_on": None,
                    "days_since": None,
                }
            )
            continue
        last_on = parse_date(str(latest["on_date"]))
        days = (when - last_on).days
        if latest["verdict"] in ("repair_soon", "reline_now"):
            reason = str(latest["verdict"])
        elif days > INSPECTION_INTERVAL_DAYS:
            reason = "inspection_overdue"
        else:
            continue
        due.append(
            {
                "kiln_code": kiln["code"],
                "reason": reason,
                "verdict": latest["verdict"],
                "last_inspected_on": latest["on_date"],
                "days_since": days,
            }
        )
    return due


def _decorate_project_rows(
    store: Store, rows: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Decorate project rows, batch-fetching kilns and events."""
    kiln_rows = rows_by_id(store, "kilns", [int(row["kiln_id"]) for row in rows])
    events_by_project = grouped_rows(
        store,
        "relining_events",
        "project_id",
        [int(row["id"]) for row in rows],
        frozenset({"project_id"}),
    )
    decorated = []
    for row in rows:
        kiln = kiln_rows[int(row["kiln_id"])]
        labour_cost = (
            int(row["labour_minutes"]) * int(row["labour_rate_cents_per_hour"]) // 60
        )
        total = int(row["material_cost_cents"]) + labour_cost
        cure_ready = None
        if row["curing_since"]:
            cure_ready = (
                parse_date(str(row["curing_since"]))
                + timedelta(days=CURE_DAYS[str(row["scope"])])
            ).isoformat()
        decorated.append(
            {
                **row,
                "kiln_code": kiln["code"],
                "kiln_status": kiln["status"],
                "labour_cost_cents": labour_cost,
                "total_cost_cents": total,
                "budget_variance_cents": int(row["budget_cents"]) - total,
                "cure_ready_on": cure_ready,
                "events": events_by_project[int(row["id"])],
            }
        )
    return decorated


def get_project(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "relining_projects", ref)
    if row is None:
        raise NotFoundError(f"relining project not found: {ref}")
    return _decorate_project_rows(store, [row])[0]


def _event(store: Store, project_id: int, kind: str, on: date, note: str = "") -> None:
    store.conn.execute(
        "INSERT INTO relining_events (project_id, kind, on_date, note,"
        " created_at) VALUES (?, ?, ?, ?, ?)",
        (project_id, kind, on.isoformat(), note.strip(), now_iso()),
    )


def add_project(
    store: Store,
    actor: str,
    *,
    code: str,
    kiln_ref: str | int,
    scope: str = "partial",
    planned_on: str | date,
    bricks_planned: int,
    budget_cents: int = 0,
    labour_rate_cents_per_hour: int = 0,
    justification: str = "",
) -> dict[str, Any]:
    code = require_code(code, "project code")
    scope = require_choice(scope, SCOPES, "relining scope")
    planned = parse_date(planned_on, "planned date")
    require_range(bricks_planned, 1, 100000, "bricks planned")
    if budget_cents < 0 or labour_rate_cents_per_hour < 0:
        raise ValidationError("budget and labour rate must not be negative")
    try:
        with store.write(
            actor, "relining.project_add", "relining_project", detail={"code": code}
        ):
            kiln = kilns.get_kiln(store, kiln_ref)
            if kiln["status"] == "retired":
                raise TransitionError(f"kiln {kiln['code']} is retired")
            open_row = store.one(
                "SELECT code FROM relining_projects WHERE kiln_id = ?"
                " AND status IN ('planned', 'in_progress', 'curing',"
                " 'cure_fired')",
                (kiln["id"],),
            )
            if open_row is not None:
                raise ConflictError(
                    f"kiln {kiln['code']} already has open relining"
                    f" project {open_row['code']}"
                )
            if scope == "full" and not justification.strip():
                latest = latest_inspection(store, int(kiln["id"]))
                if latest is None or latest["verdict"] not in (
                    "repair_soon",
                    "reline_now",
                ):
                    raise ValidationError(
                        "a full reline needs a repair-soon or reline-now"
                        " inspection, or a written justification"
                    )
            cursor = store.conn.execute(
                "INSERT INTO relining_projects (code, kiln_id, scope, status,"
                " planned_on, bricks_planned, budget_cents,"
                " labour_rate_cents_per_hour, justification, created_at)"
                " VALUES (?, ?, ?, 'planned', ?, ?, ?, ?, ?, ?)",
                (
                    code,
                    kiln["id"],
                    scope,
                    planned.isoformat(),
                    bricks_planned,
                    budget_cents,
                    labour_rate_cents_per_hour,
                    justification.strip(),
                    now_iso(),
                ),
            )
            project_id = int(cursor.lastrowid or 0)
            _event(store, project_id, "planned", planned, justification)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"project code already exists: {code}"
        ) from exc
    return get_project(store, project_id)


def list_projects(
    store: Store, *, kiln_ref: str = "", status: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if kiln_ref:
        clauses.append("kiln_id = ?")
        params.append(kilns.get_kiln(store, kiln_ref)["id"])
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, PROJECT_STATUSES, "project status"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM relining_projects{where} ORDER BY planned_on, code",  # noqa: S608
        tuple(params),
    )
    return _decorate_project_rows(store, rows)


def _require_status(
    project: dict[str, Any], allowed: tuple[str, ...], action: str
) -> None:
    if project["status"] not in allowed:
        raise TransitionError(
            f"project {project['code']} is {project['status']};"
            f" cannot {action} it now"
        )


def start_project(
    store: Store, actor: str, ref: str | int, *, on: str | date
) -> dict[str, Any]:
    when = parse_date(on, "start date")
    with store.write(actor, "relining.start", "relining_project"):
        project = get_project(store, ref)
        _require_status(project, ("planned",), "start")
        if when < parse_date(str(project["planned_on"])):
            raise ValidationError("work cannot start before the planned date")
        store.conn.execute(
            "UPDATE relining_projects SET status = 'in_progress',"
            " started_on = ? WHERE id = ?",
            (when.isoformat(), project["id"]),
        )
        if project["kiln_status"] == "active":
            store.conn.execute(
                "UPDATE kilns SET status = 'maintenance' WHERE id = ?",
                (project["kiln_id"],),
            )
        _event(store, int(project["id"]), "started", when)
    return get_project(store, ref)


def record_work(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    on: str | date,
    bricks_laid: int = 0,
    mortar_kg: float | int | str = 0,
    labour_minutes: int = 0,
    material_cost_cents: int = 0,
    note: str = "",
) -> dict[str, Any]:
    when = parse_date(on, "work date")
    require_range(bricks_laid, 0, 100000, "bricks laid")
    require_range(labour_minutes, 0, 100000, "labour minutes")
    if material_cost_cents < 0:
        raise ValidationError("material cost must not be negative")
    mortar_tenths = parse_tenths(mortar_kg, "mortar kg")
    require_range(mortar_tenths, 0, 100000, "mortar kg")
    if not (bricks_laid or mortar_tenths or labour_minutes or material_cost_cents):
        raise ValidationError("a work record must record something")
    with store.write(actor, "relining.work", "relining_project"):
        project = get_project(store, ref)
        _require_status(project, ("in_progress",), "record work on")
        if when < parse_date(str(project["started_on"])):
            raise ValidationError("work cannot predate the project start")
        bricks_used = int(project["bricks_used"]) + bricks_laid
        cap = int(project["bricks_planned"]) * BRICK_OVERRUN_TENTHS // 1000
        if bricks_used > cap:
            raise ValidationError(
                f"bricks used {bricks_used} would pass 120% of the"
                f" {project['bricks_planned']} planned; replan first"
            )
        store.conn.execute(
            "UPDATE relining_projects SET bricks_used = ?,"
            " mortar_kg_tenths = mortar_kg_tenths + ?,"
            " labour_minutes = labour_minutes + ?,"
            " material_cost_cents = material_cost_cents + ? WHERE id = ?",
            (
                bricks_used,
                mortar_tenths,
                labour_minutes,
                material_cost_cents,
                project["id"],
            ),
        )
        _event(
            store,
            int(project["id"]),
            "work",
            when,
            note or f"{bricks_laid} bricks, {labour_minutes} labour minutes",
        )
    return get_project(store, ref)


def begin_curing(
    store: Store, actor: str, ref: str | int, *, on: str | date
) -> dict[str, Any]:
    when = parse_date(on, "curing date")
    with store.write(actor, "relining.cure", "relining_project"):
        project = get_project(store, ref)
        _require_status(project, ("in_progress",), "cure")
        if int(project["bricks_used"]) == 0:
            raise ValidationError("no bricks laid yet; nothing to cure")
        store.conn.execute(
            "UPDATE relining_projects SET status = 'curing',"
            " curing_since = ? WHERE id = ?",
            (when.isoformat(), project["id"]),
        )
        _event(store, int(project["id"]), "curing", when)
    return get_project(store, ref)


def cure_fire(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    on: str | date,
    cone: str,
    passed: bool,
    note: str = "",
) -> dict[str, Any]:
    when = parse_date(on, "cure firing date")
    rank = cone_rank(cone)
    with store.write(actor, "relining.cure_fire", "relining_project"):
        project = get_project(store, ref)
        _require_status(project, ("curing",), "cure-fire")
        ready = parse_date(str(project["cure_ready_on"]))
        if when < ready:
            raise ValidationError(
                f"mortar cures until {ready.isoformat()};"
                " a cure firing before then proves nothing"
            )
        kiln = kilns.get_kiln(store, int(project["kiln_id"]))
        if rank > int(kiln["max_cone_rank"]):
            raise ValidationError(
                f"cure cone {cone} exceeds kiln {kiln['code']}"
                f" maximum cone {kiln['max_cone']}"
            )
        if passed:
            store.conn.execute(
                "UPDATE relining_projects SET status = 'cure_fired',"
                " cure_cone = ?, cure_fired_on = ? WHERE id = ?",
                (cone.strip(), when.isoformat(), project["id"]),
            )
            _event(store, int(project["id"]), "cure_passed", when, note)
        else:
            if not note.strip():
                raise ValidationError(
                    "a failed cure firing needs a note saying what failed"
                )
            store.conn.execute(
                "UPDATE relining_projects SET status = 'in_progress',"
                " curing_since = NULL, cure_failures = cure_failures + 1"
                " WHERE id = ?",
                (project["id"],),
            )
            _event(store, int(project["id"]), "cure_failed", when, note)
    return get_project(store, ref)


def complete_project(
    store: Store, actor: str, ref: str | int, *, on: str | date
) -> dict[str, Any]:
    when = parse_date(on, "completion date")
    with store.write(actor, "relining.complete", "relining_project"):
        project = get_project(store, ref)
        _require_status(project, ("cure_fired",), "complete")
        store.conn.execute(
            "UPDATE relining_projects SET status = 'completed',"
            " completed_on = ? WHERE id = ?",
            (when.isoformat(), project["id"]),
        )
        store.conn.execute(
            "UPDATE kilns SET status = 'active', last_serviced_on = ?"
            " WHERE id = ? AND status = 'maintenance'",
            (when.isoformat(), project["kiln_id"]),
        )
        _event(store, int(project["id"]), "completed", when)
    return get_project(store, ref)


def cancel_project(
    store: Store, actor: str, ref: str | int, *, on: str | date, reason: str = ""
) -> dict[str, Any]:
    when = parse_date(on, "cancel date")
    with store.write(actor, "relining.cancel", "relining_project"):
        project = get_project(store, ref)
        _require_status(project, OPEN_STATUSES, "cancel")
        if project["status"] != "planned" and not reason.strip():
            raise ValidationError(
                "cancelling started work needs a reason; the kiln"
                " stays in maintenance until someone finishes it"
            )
        store.conn.execute(
            "UPDATE relining_projects SET status = 'cancelled' WHERE id = ?",
            (project["id"],),
        )
        _event(store, int(project["id"]), "cancelled", when, reason)
    return get_project(store, ref)


def relining_summary(store: Store, *, on: str | date | None = None) -> dict[str, Any]:
    when = parse_date(on, "report date") if on else date.today()
    projects = list_projects(store)
    by_status: dict[str, int] = {}
    for project in projects:
        by_status[str(project["status"])] = by_status.get(str(project["status"]), 0) + 1
    stalled = [
        str(p["code"])
        for p in projects
        if p["status"] == "in_progress"
        and p["started_on"]
        and (when - parse_date(str(p["started_on"]))).days > 30
    ]
    return {
        "inspections": len(list_inspections(store)),
        "kilns_due": inspection_due(store, on=when),
        "projects": len(projects),
        "by_status": by_status,
        "stalled_projects": stalled,
        "completed_cost_cents": sum(
            int(p["total_cost_cents"]) for p in projects if p["status"] == "completed"
        ),
        "cure_failures": sum(int(p["cure_failures"]) for p in projects),
    }
