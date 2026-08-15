"""Propane tanks: the gas kiln's fuel, measured before it runs out.

A gas firing that dies at cone 8 because nobody checked the tank
is a studio legend nobody wants to star in. Each propane tank is
registered against the gas kiln it feeds (electric and wood kilns
have no use for one), with its capacity, current level in tenths
of a kilogram, supplier and hydrostatic test interval.

Deliveries cannot overfill the tank, readings cannot claim more
than capacity, and both run in date order. A reading below the
previous level is consumption; a reading above it without a
delivery in between is flagged, because either the gauge or the
logbook is lying. Leak checks ride along with readings. The
attention list surfaces low tanks, overdue hydro tests and failed
leak checks, and the burn report turns consumption between
readings into a daily rate and days of supply, so the next
delivery is ordered before the firing that needs it.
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
from .store import Store, grouped_rows, lookup_code_or_id, rows_by_id, update_row
from .values import now_iso, parse_date, require_choice, require_code, require_range

STATUSES = ("in_service", "empty", "retired")
LOW_LEVEL_PCT = 20
_TANK_COLUMNS = frozenset({"status", "level_tenths_kg", "last_hydro_on", "retired_on"})


def _events(store: Store, tank_id: int) -> list[dict[str, Any]]:
    return store.all(
        "SELECT * FROM fuel_events WHERE tank_id = ? ORDER BY event_on, id",
        (tank_id,),
    )


def _decorate(
    row: dict[str, Any], kiln_code: Any, events: list[dict[str, Any]]
) -> dict[str, Any]:
    capacity = int(row["capacity_tenths_kg"])
    level = int(row["level_tenths_kg"])
    readings = [e for e in events if e["kind"] == "reading"]
    hydro_due = None
    if row["last_hydro_on"]:
        hydro_due = (
            parse_date(str(row["last_hydro_on"]))
            + timedelta(days=int(row["hydro_interval_days"]))
        ).isoformat()
    return {
        **row,
        "kiln_code": kiln_code,
        "level_pct": round(100 * level / capacity) if capacity else 0,
        "hydro_due_on": hydro_due,
        "last_event_on": events[-1]["event_on"] if events else None,
        "last_leak_check_ok": readings[-1]["leak_check_ok"] if readings else None,
        "deliveries": sum(1 for e in events if e["kind"] == "delivery"),
    }


def _decorate_rows(store: Store, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not rows:
        return []
    kiln_rows = rows_by_id(store, "kilns", [int(row["kiln_id"]) for row in rows])
    events = grouped_rows(
        store,
        "fuel_events",
        "tank_id",
        [int(row["id"]) for row in rows],
        frozenset({"tank_id"}),
    )
    for group in events.values():
        group.sort(key=lambda e: (str(e["event_on"]), int(e["id"])))
    return [
        _decorate(
            row,
            kiln_rows[int(row["kiln_id"])]["code"],
            events[int(row["id"])],
        )
        for row in rows
    ]


def get_tank(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "fuel_tanks", ref)
    if row is None:
        raise NotFoundError(f"fuel tank not found: {ref}")
    return _decorate_rows(store, [row])[0]


def list_tanks(
    store: Store, *, status: str = "", kiln_ref: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, STATUSES, "tank status"))
    if kiln_ref:
        clauses.append("kiln_id = ?")
        params.append(kilns.get_kiln(store, kiln_ref)["id"])
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM fuel_tanks{where} ORDER BY kiln_id, code",  # noqa: S608
        tuple(params),
    )
    return _decorate_rows(store, rows)


def add_tank(
    store: Store,
    actor: str,
    *,
    code: str,
    kiln_ref: str | int,
    capacity_tenths_kg: int,
    level_tenths_kg: int = 0,
    supplier: str = "",
    installed_on: str | date,
    last_hydro_on: str | date | None = None,
    hydro_interval_days: int = 1825,
    note: str = "",
) -> dict[str, Any]:
    code = require_code(code, "tank code")
    require_range(capacity_tenths_kg, 50, 50000, "capacity tenths of kg")
    require_range(level_tenths_kg, 0, capacity_tenths_kg, "level tenths of kg")
    require_range(hydro_interval_days, 365, 3650, "hydro interval days")
    installed = parse_date(installed_on, "installed on")
    hydro = (
        parse_date(last_hydro_on, "last hydro on").isoformat()
        if last_hydro_on
        else None
    )
    try:
        with store.write(actor, "fuel.add_tank", "fuel_tank", detail={"code": code}):
            kiln = kilns.get_kiln(store, kiln_ref)
            if kiln["fuel"] != "gas":
                raise ValidationError(
                    f"kiln {kiln['code']} is {kiln['fuel']}-fired;"
                    " a propane tank feeds a gas kiln"
                )
            status = "empty" if level_tenths_kg == 0 else "in_service"
            cursor = store.conn.execute(
                "INSERT INTO fuel_tanks (code, kiln_id, capacity_tenths_kg,"
                " level_tenths_kg, supplier, status, installed_on,"
                " last_hydro_on, hydro_interval_days, note, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    code,
                    kiln["id"],
                    capacity_tenths_kg,
                    level_tenths_kg,
                    supplier.strip(),
                    status,
                    installed.isoformat(),
                    hydro,
                    hydro_interval_days,
                    note.strip(),
                    now_iso(),
                ),
            )
            tank_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(exc, f"tank code already exists: {code}") from exc
    return get_tank(store, tank_id)


def _record_event(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    kind: str,
    on: str | date,
    amount_tenths_kg: int,
    level_after_tenths_kg: int,
    price_cents: int = 0,
    leak_check_ok: bool | None = None,
    note: str = "",
) -> dict[str, Any]:
    event_on = parse_date(on, "on")
    try:
        with store.write(actor, f"fuel.{kind}", "fuel_event"):
            tank = get_tank(store, ref)
            if tank["status"] == "retired":
                raise TransitionError(f"tank {tank['code']} is retired")
            if event_on < parse_date(str(tank["installed_on"])):
                raise ValidationError("event predates the tank's installation")
            events = _events(store, int(tank["id"]))
            if events and event_on < parse_date(str(events[-1]["event_on"])):
                raise ValidationError(
                    "fuel events run in date order; the latest is"
                    f" {events[-1]['event_on']}"
                )
            cursor = store.conn.execute(
                "INSERT INTO fuel_events (tank_id, kind, amount_tenths_kg,"
                " level_after_tenths_kg, price_cents, leak_check_ok,"
                " event_on, note, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    tank["id"],
                    kind,
                    amount_tenths_kg,
                    level_after_tenths_kg,
                    price_cents,
                    None if leak_check_ok is None else (1 if leak_check_ok else 0),
                    event_on.isoformat(),
                    note.strip(),
                    now_iso(),
                ),
            )
            event_id = int(cursor.lastrowid or 0)
            update_row(
                store,
                "fuel_tanks",
                int(tank["id"]),
                {
                    "level_tenths_kg": level_after_tenths_kg,
                    "status": "empty" if level_after_tenths_kg == 0 else "in_service",
                },
                _TANK_COLUMNS,
            )
    except sqlite3.IntegrityError as exc:  # pragma: no cover - no unique keys
        raise conflict_or_validation(exc, "fuel event conflict") from exc
    row = store.one("SELECT * FROM fuel_events WHERE id = ?", (event_id,))
    if row is None:  # pragma: no cover - just inserted
        raise NotFoundError("fuel event vanished")
    tank = get_tank(store, ref)
    return {
        **row,
        "tank_code": tank["code"],
        "kiln_code": tank["kiln_code"],
        "level_pct": tank["level_pct"],
        "tank_status": tank["status"],
    }


def deliver(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    amount_tenths_kg: int,
    price_cents: int = 0,
    on: str | date,
    note: str = "",
) -> dict[str, Any]:
    require_range(amount_tenths_kg, 1, 50000, "delivery tenths of kg")
    require_range(price_cents, 0, 10_000_000, "price cents")
    tank = get_tank(store, ref)
    level_after = int(tank["level_tenths_kg"]) + amount_tenths_kg
    if level_after > int(tank["capacity_tenths_kg"]):
        raise ValidationError(
            f"delivery of {amount_tenths_kg} tenths overfills tank"
            f" {tank['code']}: level {tank['level_tenths_kg']} of"
            f" {tank['capacity_tenths_kg']} tenths capacity"
        )
    return _record_event(
        store,
        actor,
        ref,
        kind="delivery",
        on=on,
        amount_tenths_kg=amount_tenths_kg,
        level_after_tenths_kg=level_after,
        price_cents=price_cents,
        note=note,
    )


def record_reading(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    level_tenths_kg: int,
    leak_check_ok: bool = True,
    on: str | date,
    note: str = "",
) -> dict[str, Any]:
    tank = get_tank(store, ref)
    require_range(
        level_tenths_kg, 0, int(tank["capacity_tenths_kg"]), "level tenths of kg"
    )
    consumed = int(tank["level_tenths_kg"]) - level_tenths_kg
    row = _record_event(
        store,
        actor,
        ref,
        kind="reading",
        on=on,
        amount_tenths_kg=consumed,
        level_after_tenths_kg=level_tenths_kg,
        leak_check_ok=leak_check_ok,
        note=note,
    )
    row["consumed_tenths_kg"] = consumed
    row["unexplained_gain"] = consumed < 0
    return row


def record_hydro(
    store: Store, actor: str, ref: str | int, *, on: str | date
) -> dict[str, Any]:
    hydro = parse_date(on, "hydro on")
    with store.write(actor, "fuel.hydro", "fuel_tank"):
        tank = get_tank(store, ref)
        if tank["status"] == "retired":
            raise TransitionError(f"tank {tank['code']} is retired")
        if tank["last_hydro_on"] and hydro < parse_date(str(tank["last_hydro_on"])):
            raise ValidationError("hydro test predates the previous one")
        update_row(
            store,
            "fuel_tanks",
            int(tank["id"]),
            {"last_hydro_on": hydro.isoformat()},
            _TANK_COLUMNS,
        )
    return get_tank(store, ref)


def retire_tank(
    store: Store, actor: str, ref: str | int, *, on: str | date
) -> dict[str, Any]:
    retired = parse_date(on, "retired on")
    with store.write(actor, "fuel.retire", "fuel_tank"):
        tank = get_tank(store, ref)
        if tank["status"] == "retired":
            raise TransitionError(f"tank {tank['code']} is already retired")
        if int(tank["level_tenths_kg"]) > 0:
            raise ValidationError(
                f"tank {tank['code']} still holds"
                f" {tank['level_tenths_kg']} tenths of a kg;"
                " burn or drain it before retiring"
            )
        update_row(
            store,
            "fuel_tanks",
            int(tank["id"]),
            {"status": "retired", "retired_on": retired.isoformat()},
            _TANK_COLUMNS,
        )
    return get_tank(store, ref)


def list_events(store: Store, ref: str | int) -> list[dict[str, Any]]:
    tank = get_tank(store, ref)
    return [
        {**row, "tank_code": tank["code"]} for row in _events(store, int(tank["id"]))
    ]


def fuel_attention(store: Store, *, on: str | date) -> list[dict[str, Any]]:
    today = parse_date(on, "on")
    attention = []
    for tank in list_tanks(store):
        if tank["status"] == "retired":
            continue
        reasons = []
        if tank["status"] == "empty":
            reasons.append("empty")
        elif int(tank["level_pct"]) < LOW_LEVEL_PCT:
            reasons.append("low_level")
        if tank["last_hydro_on"] is None:
            reasons.append("never_hydro_tested")
        elif parse_date(str(tank["hydro_due_on"])) <= today:
            reasons.append("hydro_overdue")
        if tank["last_leak_check_ok"] == 0:
            reasons.append("leak_check_failed")
        if reasons:
            attention.append({**tank, "reasons": reasons})
    return attention


def burn_report(store: Store) -> dict[str, Any]:
    tanks = []
    listed = list_tanks(store)
    grouped = grouped_rows(
        store,
        "fuel_events",
        "tank_id",
        [int(tank["id"]) for tank in listed],
        frozenset({"tank_id"}),
    )
    for group in grouped.values():
        group.sort(key=lambda e: (str(e["event_on"]), int(e["id"])))
    for tank in listed:
        events = grouped[int(tank["id"])]
        readings = [e for e in events if e["kind"] == "reading"]
        deliveries = [e for e in events if e["kind"] == "delivery"]
        consumed = sum(max(0, int(e["amount_tenths_kg"])) for e in readings)
        span_days = 0
        if len(events) >= 2:
            span_days = (
                parse_date(str(events[-1]["event_on"]))
                - parse_date(str(events[0]["event_on"]))
            ).days
        daily_tenths = round(consumed / span_days) if span_days else None
        days_of_supply = None
        if daily_tenths:
            days_of_supply = int(tank["level_tenths_kg"]) // daily_tenths
        delivered = sum(int(e["amount_tenths_kg"]) for e in deliveries)
        spent = sum(int(e["price_cents"]) for e in deliveries)
        tanks.append(
            {
                "tank_code": tank["code"],
                "kiln_code": tank["kiln_code"],
                "status": tank["status"],
                "level_tenths_kg": tank["level_tenths_kg"],
                "level_pct": tank["level_pct"],
                "consumed_tenths_kg": consumed,
                "span_days": span_days,
                "daily_tenths_kg": daily_tenths,
                "days_of_supply": days_of_supply,
                "delivered_tenths_kg": delivered,
                "spent_cents": spent,
                "cents_per_kg": round(10 * spent / delivered) if delivered else None,
            }
        )
    warnings = [
        f"{t['tank_code']} has about {t['days_of_supply']} days of gas"
        " at the recent burn rate; order a delivery"
        for t in tanks
        if t["days_of_supply"] is not None
        and int(t["days_of_supply"]) < 14
        and t["status"] != "retired"
    ]
    return {"tanks": tanks, "warnings": warnings}


def fuel_summary(store: Store, *, on: str | date) -> dict[str, Any]:
    tanks = list_tanks(store)
    by_status: dict[str, int] = {}
    for tank in tanks:
        by_status[str(tank["status"])] = by_status.get(str(tank["status"]), 0) + 1
    return {
        "tanks": len(tanks),
        "by_status": by_status,
        "total_level_tenths_kg": sum(
            int(t["level_tenths_kg"]) for t in tanks if t["status"] != "retired"
        ),
        "attention": [str(t["code"]) for t in fuel_attention(store, on=on)],
    }
