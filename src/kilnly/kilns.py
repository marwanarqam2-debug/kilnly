"""Kilns: the studio's furnaces and their service state.

A kiln is registered by fuel (electric, gas or wood), chamber
capacity, the hottest cone it can reach, its shelf furniture and,
for electric kilns, element power. Status moves active ->
maintenance -> active, or to retired. A kiln in maintenance cannot
be loaded or fired; other modules check through ``require_active``.
Service falls due on a day interval from the last service (or
installation), because elements and thermocouples drift whether or
not anyone remembers to look.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from typing import Any

from .errors import (
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .store import Store, lookup_code_or_id
from .values import (
    cone_rank,
    now_iso,
    parse_date,
    require_choice,
    require_code,
    require_range,
    require_text,
)

FUELS = ("electric", "gas", "wood")
STATUSES = ("active", "maintenance", "retired")
_TRANSITIONS = {
    "maintenance": (("active",), "maintenance"),
    "activate": (("maintenance",), "active"),
    "retire": (("active", "maintenance"), "retired"),
}


def add_kiln(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    fuel: str = "electric",
    capacity_litres: int = 100,
    max_cone: str = "10",
    shelf_count: int = 4,
    shelf_diameter_mm: int = 500,
    chamber_height_mm: int = 600,
    power_watts: int = 0,
    installed_on: str | date | None = None,
    service_interval_days: int = 365,
) -> dict[str, Any]:
    code = require_code(code, "kiln code")
    name = require_text(name, "kiln name")
    fuel = require_choice(fuel, FUELS, "kiln fuel")
    if capacity_litres <= 0:
        raise ValidationError("capacity must be positive")
    max_rank = cone_rank(max_cone)
    require_range(shelf_count, 1, 20, "shelf count")
    if shelf_diameter_mm <= 0 or chamber_height_mm <= 0:
        raise ValidationError("chamber dimensions must be positive")
    if power_watts < 0:
        raise ValidationError("power must not be negative")
    if fuel == "electric" and power_watts == 0:
        raise ValidationError("an electric kiln needs its element power in watts")
    if fuel != "electric" and power_watts:
        raise ValidationError(f"a {fuel} kiln has no element power rating")
    if service_interval_days <= 0:
        raise ValidationError("service interval must be positive")
    installed = (
        parse_date(installed_on, "installed date").isoformat() if installed_on else None
    )
    try:
        with store.write(actor, "kiln.add", "kiln", detail={"code": code}):
            cursor = store.conn.execute(
                "INSERT INTO kilns (code, name, fuel, capacity_litres,"
                " max_cone, max_cone_rank, shelf_count, shelf_diameter_mm,"
                " chamber_height_mm, power_watts, status, installed_on,"
                " service_interval_days, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?)",
                (
                    code,
                    name,
                    fuel,
                    capacity_litres,
                    max_cone.strip(),
                    max_rank,
                    shelf_count,
                    shelf_diameter_mm,
                    chamber_height_mm,
                    power_watts,
                    installed,
                    service_interval_days,
                    now_iso(),
                ),
            )
            kiln_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(exc, f"kiln code already exists: {code}") from exc
    return get_kiln(store, kiln_id)


def get_kiln(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "kilns", ref)
    if row is None:
        raise NotFoundError(f"kiln not found: {ref}")
    return {**row, "service_due_on": _service_due(row)}


def _service_due(kiln: dict[str, Any]) -> str | None:
    base = kiln["last_serviced_on"] or kiln["installed_on"]
    if not base:
        return None
    due = parse_date(str(base)) + timedelta(days=int(kiln["service_interval_days"]))
    return due.isoformat()


def require_active(store: Store, ref: str | int) -> dict[str, Any]:
    kiln = get_kiln(store, ref)
    if kiln["status"] != "active":
        raise TransitionError(f"kiln {kiln['code']} is {kiln['status']}, not active")
    return kiln


def list_kilns(
    store: Store, *, status: str = "", fuel: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, STATUSES, "kiln status"))
    if fuel:
        clauses.append("fuel = ?")
        params.append(require_choice(fuel, FUELS, "kiln fuel"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM kilns{where} ORDER BY code",  # noqa: S608
        tuple(params),
    )
    return [{**row, "service_due_on": _service_due(row)} for row in rows]


def change_status(
    store: Store, actor: str, ref: str | int, action: str
) -> dict[str, Any]:
    if action not in _TRANSITIONS:
        raise TransitionError(f"unknown kiln action: {action}")
    allowed_from, target = _TRANSITIONS[action]
    with store.write(actor, f"kiln.{action}", "kiln"):
        kiln = get_kiln(store, ref)
        if kiln["status"] not in allowed_from:
            raise TransitionError(f"cannot move a {kiln['status']} kiln to {target}")
        store.conn.execute(
            "UPDATE kilns SET status = ? WHERE id = ?", (target, kiln["id"])
        )
    return get_kiln(store, kiln["id"])


def record_service(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    on: str | date | None = None,
) -> dict[str, Any]:
    when = parse_date(on, "service date") if on else date.today()
    with store.write(actor, "kiln.service", "kiln"):
        kiln = get_kiln(store, ref)
        if kiln["status"] == "retired":
            raise TransitionError("a retired kiln is not serviced")
        store.conn.execute(
            "UPDATE kilns SET last_serviced_on = ? WHERE id = ?",
            (when.isoformat(), kiln["id"]),
        )
    return get_kiln(store, kiln["id"])


def service_due(store: Store, *, on: str | date | None = None) -> list[dict[str, Any]]:
    """Kilns whose service date has arrived (or is unknown)."""
    when = parse_date(on, "report date") if on else date.today()
    due: list[dict[str, Any]] = []
    for kiln in list_kilns(store):
        if kiln["status"] == "retired":
            continue
        due_on = kiln["service_due_on"]
        if due_on is None or parse_date(str(due_on)) <= when:
            due.append(
                {
                    "code": kiln["code"],
                    "name": kiln["name"],
                    "status": kiln["status"],
                    "service_due_on": due_on,
                    "overdue_days": (
                        (when - parse_date(str(due_on))).days if due_on else None
                    ),
                }
            )
    return due


def shelf_area_mm2(kiln: dict[str, Any]) -> int:
    """Usable area of one round shelf, in square millimetres."""
    radius = int(kiln["shelf_diameter_mm"]) // 2
    return int(3.14159265 * radius * radius)
