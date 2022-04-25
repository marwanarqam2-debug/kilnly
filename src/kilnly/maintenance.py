"""Maintenance tasks and studio safety checks.

A kiln element does not fail politely between firings; it fails at
cone 9 with a load of somebody's commissions inside. Maintenance is
how the studio stays ahead of that: preventive tasks on a recurrence
(element inspection, thermocouple check, wheel belt, pugmill clean,
ventilation filter), repairs when something breaks, and inspections
that must happen whether or not anything looks wrong.

A task names its target — a kiln, a bookable resource, a shelf, or
the studio itself. A downtime task takes its target out of service
when work starts (the kiln refuses firings, the wheel refuses
bookings) and returns it when the work completes, so the booking
calendar and the maintenance list can never disagree. Recurring
tasks spawn their next occurrence on completion, dated from the day
the work was actually done, not the day it was due.

Safety checks are the other half: kiln-room ventilation, silica dust
control, respirator fit, chemical storage, fire extinguisher and
eyewash, each on its own statutory-feeling interval. A failed check
is not a note in a drawer — it opens a repair task due within the
week, and the compliance report names every check that is overdue or
has never been done at all.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import date, timedelta
from typing import Any

from . import bookings, kilns, shelves
from .errors import (
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .store import Store, lookup_code_or_id
from .values import now_iso, parse_date, require_choice, require_code, require_text

TARGET_KINDS = ("kiln", "resource", "shelf", "studio")
TASK_KINDS = ("preventive", "repair", "inspection")
TASK_STATUSES = ("scheduled", "in_progress", "done", "cancelled")
AREAS = ("kiln_room", "glaze_room", "studio", "chemical_store")
CHECK_KINDS = (
    "ventilation",
    "dust_control",
    "respirator",
    "chemical_storage",
    "fire_extinguisher",
    "eyewash",
)
# Days between checks, by kind: ventilation and dust are the silica
# controls and run monthly; extinguishers and eyewash quarterly.
CHECK_INTERVAL_DAYS = {
    "ventilation": 30,
    "dust_control": 30,
    "respirator": 90,
    "chemical_storage": 90,
    "fire_extinguisher": 90,
    "eyewash": 90,
}
FAIL_TASK_DUE_DAYS = 7


def _resolve_target(store: Store, target_kind: str, target_ref: str) -> str:
    """Validate a task target and return its canonical code."""
    if target_kind == "studio":
        return target_ref.strip() or "studio"
    if not target_ref.strip():
        raise ValidationError(f"a {target_kind} task needs a target code")
    if target_kind == "kiln":
        return str(kilns.get_kiln(store, target_ref)["code"])
    if target_kind == "resource":
        return str(bookings.get_resource(store, target_ref)["code"])
    return str(shelves.get_shelf(store, target_ref)["code"])


def _set_target_downtime(
    store: Store, actor: str, task: dict[str, Any], *, down: bool
) -> None:
    """Take a task's target out of service, or return it."""
    kind, ref = str(task["target_kind"]), str(task["target_ref"])
    if kind == "studio":
        return
    action = "maintenance" if down else "activate"
    try:
        if kind == "kiln":
            kilns.change_status(store, actor, ref, action)
        elif kind == "resource":
            bookings.change_resource_status(store, actor, ref, action)
        else:
            shelves.change_shelf_status(store, actor, ref, action)
    except TransitionError:
        if down:
            raise
        # Returning a target somebody already reactivated by hand is
        # not an error worth blocking completion over.


def add_task(
    store: Store,
    actor: str,
    *,
    code: str,
    title: str,
    target_kind: str = "studio",
    target_ref: str = "",
    kind: str = "preventive",
    due_on: str | date | None = None,
    interval_days: int = 0,
    downtime: bool = False,
    notes: str = "",
    on: str | date | None = None,
) -> dict[str, Any]:
    code = require_code(code, "maintenance task code")
    title = require_text(title, "task title")
    target_kind = require_choice(target_kind, TARGET_KINDS, "target kind")
    kind = require_choice(kind, TASK_KINDS, "task kind")
    if interval_days < 0:
        raise ValidationError("interval days must not be negative")
    if interval_days and kind == "repair":
        raise ValidationError("repairs do not recur; use preventive")
    created = parse_date(on, "task date") if on else date.today()
    due = parse_date(due_on, "due date") if due_on else created
    try:
        with store.write(
            actor, "maintenance.add", "maintenance_task", detail={"code": code}
        ):
            canonical = _resolve_target(store, target_kind, target_ref)
            cursor = store.conn.execute(
                "INSERT INTO maintenance_tasks (code, title, target_kind,"
                " target_ref, kind, status, due_on, interval_days,"
                " downtime, notes, created_at)"
                " VALUES (?, ?, ?, ?, ?, 'scheduled', ?, ?, ?, ?, ?)",
                (
                    code,
                    title,
                    target_kind,
                    canonical,
                    kind,
                    due.isoformat(),
                    interval_days or None,
                    1 if downtime else 0,
                    notes.strip(),
                    now_iso(),
                ),
            )
            task_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"maintenance task code already exists: {code}"
        ) from exc
    return get_task(store, task_id)


def get_task(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "maintenance_tasks", ref)
    if row is None:
        raise NotFoundError(f"maintenance task not found: {ref}")
    return row


def list_tasks(
    store: Store,
    *,
    status: str = "",
    target_kind: str = "",
    target_ref: str = "",
    kind: str = "",
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, TASK_STATUSES, "task status"))
    if target_kind:
        clauses.append("target_kind = ?")
        params.append(require_choice(target_kind, TARGET_KINDS, "target kind"))
    if target_ref:
        clauses.append("target_ref = ?")
        params.append(target_ref.strip())
    if kind:
        clauses.append("kind = ?")
        params.append(require_choice(kind, TASK_KINDS, "task kind"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    return store.all(
        f"SELECT * FROM maintenance_tasks{where} ORDER BY due_on, code",  # noqa: S608
        tuple(params),
    )


def start_task(
    store: Store, actor: str, ref: str | int, *, on: str | date | None = None
) -> dict[str, Any]:
    when = parse_date(on, "start date") if on else date.today()
    with store.write(actor, "maintenance.start", "maintenance_task"):
        task = get_task(store, ref)
        if task["status"] != "scheduled":
            raise TransitionError(
                f"task {task['code']} is {task['status']}; only a"
                " scheduled task can start"
            )
        if task["downtime"]:
            _set_target_downtime(store, actor, task, down=True)
        store.conn.execute(
            "UPDATE maintenance_tasks SET status = 'in_progress',"
            " started_on = ? WHERE id = ?",
            (when.isoformat(), task["id"]),
        )
    return get_task(store, int(task["id"]))


def complete_task(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    cost_cents: int = 0,
    on: str | date | None = None,
    notes: str = "",
) -> dict[str, Any]:
    """Finish a task, restore downtime, spawn the next recurrence."""
    if cost_cents < 0:
        raise ValidationError("task cost must not be negative")
    when = parse_date(on, "completion date") if on else date.today()
    next_task: dict[str, Any] | None = None
    with store.write(actor, "maintenance.complete", "maintenance_task"):
        task = get_task(store, ref)
        if task["status"] not in ("scheduled", "in_progress"):
            raise TransitionError(
                f"task {task['code']} is {task['status']}; it cannot" " be completed"
            )
        if task["started_on"] and when < parse_date(str(task["started_on"])):
            raise ValidationError("completion is before the task started")
        store.conn.execute(
            "UPDATE maintenance_tasks SET status = 'done',"
            " completed_on = ?, cost_cents = ?, notes = ? WHERE id = ?",
            (
                when.isoformat(),
                cost_cents,
                notes.strip() or str(task["notes"]),
                task["id"],
            ),
        )
        if task["downtime"] and task["status"] == "in_progress":
            _set_target_downtime(store, actor, task, down=False)
        if task["interval_days"]:
            # Next occurrence counts from completion, with a fresh
            # code derived from the original (K1-ELEM, K1-ELEM-2, ...).
            base = re.sub(r"-\d+$", "", str(task["code"]))
            suffix = 2
            candidate = f"{base}-{suffix}"
            while lookup_code_or_id(store, "maintenance_tasks", candidate):
                suffix += 1
                candidate = f"{base}-{suffix}"
            next_task = add_task(
                store,
                actor,
                code=candidate,
                title=str(task["title"]),
                target_kind=str(task["target_kind"]),
                target_ref=str(task["target_ref"]),
                kind=str(task["kind"]),
                due_on=when + timedelta(days=int(task["interval_days"])),
                interval_days=int(task["interval_days"]),
                downtime=bool(task["downtime"]),
                notes=str(task["notes"]),
                on=when,
            )
    result = get_task(store, int(task["id"]))
    result["next_task_code"] = next_task["code"] if next_task else None
    result["next_due_on"] = next_task["due_on"] if next_task else None
    return result


def cancel_task(
    store: Store, actor: str, ref: str | int, *, note: str = ""
) -> dict[str, Any]:
    if not note.strip():
        raise ValidationError("cancelling a task needs a note saying why")
    with store.write(actor, "maintenance.cancel", "maintenance_task"):
        task = get_task(store, ref)
        if task["status"] not in ("scheduled", "in_progress"):
            raise TransitionError(
                f"task {task['code']} is {task['status']}; it cannot" " be cancelled"
            )
        if task["downtime"] and task["status"] == "in_progress":
            _set_target_downtime(store, actor, task, down=False)
        store.conn.execute(
            "UPDATE maintenance_tasks SET status = 'cancelled',"
            " notes = ? WHERE id = ?",
            (note.strip(), task["id"]),
        )
    return get_task(store, int(task["id"]))


def overdue_tasks(
    store: Store, *, on: str | date | None = None, within_days: int = 0
) -> list[dict[str, Any]]:
    """Open tasks due by the report date (or within the horizon)."""
    when = parse_date(on, "report date") if on else date.today()
    horizon = when + timedelta(days=max(within_days, 0))
    report = []
    for task in list_tasks(store):
        if task["status"] not in ("scheduled", "in_progress"):
            continue
        due = parse_date(str(task["due_on"]))
        if due <= horizon:
            report.append(
                {
                    **task,
                    "days_overdue": max((when - due).days, 0),
                    "days_until_due": (due - when).days,
                }
            )
    return sorted(report, key=lambda row: -int(row["days_overdue"]))


def maintenance_summary(store: Store) -> dict[str, Any]:
    """Open work, overdue count and spend by target and kind."""
    by_kind: dict[str, dict[str, int]] = {}
    by_target: dict[str, dict[str, int]] = {}
    total_cost = 0
    done = 0
    for task in list_tasks(store):
        if task["status"] == "done":
            done += 1
            total_cost += int(task["cost_cents"])
            for bucket_map, key in (
                (by_kind, str(task["kind"])),
                (by_target, f"{task['target_kind']}:{task['target_ref']}"),
            ):
                bucket = bucket_map.setdefault(key, {"tasks": 0, "cost_cents": 0})
                bucket["tasks"] += 1
                bucket["cost_cents"] += int(task["cost_cents"])
    open_tasks = [
        task
        for task in list_tasks(store)
        if task["status"] in ("scheduled", "in_progress")
    ]
    return {
        "open": len(open_tasks),
        "in_progress": sum(1 for task in open_tasks if task["status"] == "in_progress"),
        "overdue": len(overdue_tasks(store)),
        "done": done,
        "total_cost_cents": total_cost,
        "by_kind": by_kind,
        "by_target": by_target,
    }


# ---------------------------------------------------------------- safety


def record_safety_check(
    store: Store,
    actor: str,
    *,
    area: str,
    kind: str,
    result: str,
    on: str | date | None = None,
    notes: str = "",
) -> dict[str, Any]:
    """Record a safety check; a failure opens a repair task at once."""
    area = require_choice(area, AREAS, "safety area")
    kind = require_choice(kind, CHECK_KINDS, "safety check kind")
    result = require_choice(result, ("pass", "fail"), "check result")
    when = parse_date(on, "check date") if on else date.today()
    if result == "fail" and not notes.strip():
        raise ValidationError("a failed safety check needs notes saying what is wrong")
    interval = CHECK_INTERVAL_DAYS[kind]
    next_due = when + timedelta(days=interval)
    task_code: str | None = None
    with store.write(actor, "safety.record", "safety_check"):
        cursor = store.conn.execute(
            "INSERT INTO safety_checks (area, kind, result, checked_on,"
            " next_due_on, notes, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                area,
                kind,
                result,
                when.isoformat(),
                next_due.isoformat(),
                notes.strip(),
                now_iso(),
            ),
        )
        check_id = int(cursor.lastrowid or 0)
        if result == "fail":
            base = f"SAFE-{area}-{kind}".upper().replace("_", "-")
            candidate = f"{base}-{check_id}"
            task = add_task(
                store,
                actor,
                code=candidate,
                title=f"Fix failed {kind} check in {area}: {notes.strip()}",
                target_kind="studio",
                target_ref=area,
                kind="repair",
                due_on=when + timedelta(days=FAIL_TASK_DUE_DAYS),
                on=when,
            )
            task_code = str(task["code"])
            store.conn.execute(
                "UPDATE safety_checks SET task_id = ? WHERE id = ?",
                (task["id"], check_id),
            )
    row = store.one("SELECT * FROM safety_checks WHERE id = ?", (check_id,))
    if row is None:  # pragma: no cover - just inserted above
        raise NotFoundError(f"safety check not found: {check_id}")
    row["task_code"] = task_code
    return row


def list_safety_checks(
    store: Store, *, area: str = "", kind: str = "", result: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if area:
        clauses.append("area = ?")
        params.append(require_choice(area, AREAS, "safety area"))
    if kind:
        clauses.append("kind = ?")
        params.append(require_choice(kind, CHECK_KINDS, "safety check kind"))
    if result:
        clauses.append("result = ?")
        params.append(require_choice(result, ("pass", "fail"), "check result"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    return store.all(
        f"SELECT * FROM safety_checks{where}"  # noqa: S608
        " ORDER BY checked_on DESC, id DESC",
        tuple(params),
    )


def safety_compliance(
    store: Store, *, on: str | date | None = None
) -> list[dict[str, Any]]:
    """Latest state of every area/check pair, overdue first.

    A pair that has never been checked is reported as never done —
    silence is not compliance.
    """
    when = parse_date(on, "report date") if on else date.today()
    latest: dict[tuple[str, str], dict[str, Any]] = {}
    for check in list_safety_checks(store):
        key = (str(check["area"]), str(check["kind"]))
        if key not in latest:
            latest[key] = check
    report: list[dict[str, Any]] = []
    for area in AREAS:
        for kind in CHECK_KINDS:
            found = latest.get((area, kind))
            if found is None:
                report.append(
                    {
                        "area": area,
                        "kind": kind,
                        "result": "never",
                        "checked_on": None,
                        "next_due_on": None,
                        "days_overdue": None,
                        "overdue": True,
                    }
                )
            else:
                due = parse_date(str(found["next_due_on"]))
                report.append(
                    {
                        "area": area,
                        "kind": kind,
                        "result": found["result"],
                        "checked_on": found["checked_on"],
                        "next_due_on": found["next_due_on"],
                        "days_overdue": max((when - due).days, 0),
                        "overdue": when > due or found["result"] == "fail",
                    }
                )
    return sorted(
        report,
        key=lambda row: (
            not row["overdue"],
            -(row["days_overdue"] or 9999),
            str(row["area"]),
            str(row["kind"]),
        ),
    )


def safety_summary(store: Store, *, on: str | date | None = None) -> dict[str, Any]:
    compliance = safety_compliance(store, on=on)
    return {
        "pairs": len(compliance),
        "compliant": sum(1 for row in compliance if not row["overdue"]),
        "overdue": sum(
            1 for row in compliance if row["overdue"] and row["result"] != "never"
        ),
        "never_done": sum(1 for row in compliance if row["result"] == "never"),
        "failed_latest": sum(1 for row in compliance if row["result"] == "fail"),
        "open_safety_tasks": len(
            [
                task
                for task in list_tasks(store, kind="repair")
                if task["status"] in ("scheduled", "in_progress")
                and str(task["code"]).startswith("SAFE-")
            ]
        ),
    }
