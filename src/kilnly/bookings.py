"""Studio resources, bookings and open-studio passes.

Wheels, benches and the glaze booth are shared, finite and argued
over. A resource carries an hourly rate and a status; a resource in
maintenance cannot be booked, which is how a wheel with a dead motor
stops collecting reservations. A booking binds an active member to a
resource for a slice of one day inside studio hours, and conflicts
are checked both ways: the resource cannot be double-booked, and the
member cannot be in two places at once. Fees are charged per started
half hour, computed at booking time from the resource's rate, and
invoiced exactly once; a no-show still pays, a cancellation does
not.

Open-studio passes are prepaid visit bundles with an expiry date.
Redeeming a visit decrements the bundle; an expired or exhausted
pass refuses, and the member must still be active — a pass does not
resurrect a membership that has left.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Any

from . import billing, members
from .errors import (
    ConflictError,
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .store import Store, lookup_code_or_id
from .values import (
    format_time,
    now_iso,
    parse_date,
    parse_time,
    require_choice,
    require_code,
    require_text,
)

RESOURCE_KINDS = ("wheel", "bench", "glaze_booth", "kiln_room", "other")
RESOURCE_STATUSES = ("active", "maintenance", "retired")
_RESOURCE_TRANSITIONS = {
    "maintenance": (("active",), "maintenance"),
    "activate": (("maintenance",), "active"),
    "retire": (("active", "maintenance"), "retired"),
}
BOOKING_STATUSES = ("booked", "cancelled", "completed", "no_show")
PASS_KINDS = ("open_studio", "class_pack", "guest")
STUDIO_OPEN_MIN = 7 * 60
STUDIO_CLOSE_MIN = 22 * 60
MIN_BOOKING_MINUTES = 30
MAX_BOOKING_MINUTES = 8 * 60


# ---------------------------------------------------------------- resources
def add_resource(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str = "wheel",
    hourly_rate_cents: int = 0,
) -> dict[str, Any]:
    code = require_code(code, "resource code")
    name = require_text(name, "resource name")
    kind = require_choice(kind, RESOURCE_KINDS, "resource kind")
    if hourly_rate_cents < 0:
        raise ValidationError("hourly rate must not be negative")
    try:
        with store.write(actor, "resource.add", "resource", detail={"code": code}):
            cursor = store.conn.execute(
                "INSERT INTO resources (code, name, kind, status,"
                " hourly_rate_cents, created_at)"
                " VALUES (?, ?, ?, 'active', ?, ?)",
                (code, name, kind, hourly_rate_cents, now_iso()),
            )
            resource_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"resource code already exists: {code}"
        ) from exc
    return get_resource(store, resource_id)


def get_resource(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "resources", ref)
    if row is None:
        raise NotFoundError(f"resource not found: {ref}")
    return row


def list_resources(
    store: Store, *, status: str = "", kind: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, RESOURCE_STATUSES, "resource status"))
    if kind:
        clauses.append("kind = ?")
        params.append(require_choice(kind, RESOURCE_KINDS, "resource kind"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    return store.all(
        f"SELECT * FROM resources{where} ORDER BY kind, code",  # noqa: S608
        tuple(params),
    )


def change_resource_status(
    store: Store, actor: str, ref: str | int, action: str
) -> dict[str, Any]:
    if action not in _RESOURCE_TRANSITIONS:
        raise TransitionError(f"unknown resource action: {action}")
    allowed_from, target = _RESOURCE_TRANSITIONS[action]
    with store.write(actor, f"resource.{action}", "resource"):
        resource = get_resource(store, ref)
        if resource["status"] not in allowed_from:
            raise TransitionError(
                f"cannot move a {resource['status']} resource to {target}"
            )
        store.conn.execute(
            "UPDATE resources SET status = ? WHERE id = ?", (target, resource["id"])
        )
    return get_resource(store, resource["id"])


# ----------------------------------------------------------------- bookings
def booking_fee_cents(duration_minutes: int, hourly_rate_cents: int) -> int:
    """Per started half hour, rounded up to the cent."""
    half_hours = -(-duration_minutes // 30)
    return (half_hours * hourly_rate_cents + 1) // 2


def add_booking(
    store: Store,
    actor: str,
    *,
    member_ref: str | int,
    resource_ref: str | int,
    on: str | date,
    start: str,
    end: str,
    purpose: str = "",
) -> dict[str, Any]:
    day = parse_date(on, "booking date")
    start_min = parse_time(start, "start time")
    end_min = parse_time(end, "end time")
    if end_min <= start_min:
        raise ValidationError("booking end must be after its start")
    duration = end_min - start_min
    if not MIN_BOOKING_MINUTES <= duration <= MAX_BOOKING_MINUTES:
        raise ValidationError(
            f"bookings run {MIN_BOOKING_MINUTES} minutes to"
            f" {MAX_BOOKING_MINUTES // 60} hours, not {duration} minutes"
        )
    if start_min < STUDIO_OPEN_MIN or end_min > STUDIO_CLOSE_MIN:
        raise ValidationError(
            f"studio hours are {format_time(STUDIO_OPEN_MIN)}-"
            f"{format_time(STUDIO_CLOSE_MIN)}"
        )
    with store.write(actor, "booking.add", "booking"):
        member = members.require_active(store, member_ref)
        resource = get_resource(store, resource_ref)
        if resource["status"] != "active":
            raise TransitionError(
                f"resource {resource['code']} is {resource['status']};"
                " it cannot be booked"
            )
        clash = store.one(
            "SELECT b.id, m.code AS member_code FROM bookings b"
            " JOIN members m ON m.id = b.member_id"
            " WHERE b.resource_id = ? AND b.on_date = ?"
            " AND b.status = 'booked'"
            " AND b.start_min < ? AND ? < b.end_min",
            (resource["id"], day.isoformat(), end_min, start_min),
        )
        if clash is not None:
            raise ConflictError(
                f"{resource['code']} is already booked then by"
                f" {clash['member_code']} (booking #{clash['id']})"
            )
        own_clash = store.one(
            "SELECT b.id, r.code AS resource_code FROM bookings b"
            " JOIN resources r ON r.id = b.resource_id"
            " WHERE b.member_id = ? AND b.on_date = ?"
            " AND b.status = 'booked'"
            " AND b.start_min < ? AND ? < b.end_min",
            (member["id"], day.isoformat(), end_min, start_min),
        )
        if own_clash is not None:
            raise ConflictError(
                f"{member['code']} already has {own_clash['resource_code']}"
                f" booked then (booking #{own_clash['id']}); one member,"
                " one place at a time"
            )
        fee = booking_fee_cents(duration, int(resource["hourly_rate_cents"]))
        cursor = store.conn.execute(
            "INSERT INTO bookings (member_id, resource_id, on_date,"
            " start_min, end_min, status, purpose, fee_cents, created_at)"
            " VALUES (?, ?, ?, ?, ?, 'booked', ?, ?, ?)",
            (
                member["id"],
                resource["id"],
                day.isoformat(),
                start_min,
                end_min,
                purpose.strip(),
                fee,
                now_iso(),
            ),
        )
        booking_id = int(cursor.lastrowid or 0)
    return get_booking(store, booking_id)


def get_booking(store: Store, booking_id: int) -> dict[str, Any]:
    row = store.one("SELECT * FROM bookings WHERE id = ?", (booking_id,))
    if row is None:
        raise NotFoundError(f"booking not found: {booking_id}")
    member = members.get_member(store, int(row["member_id"]))
    resource = get_resource(store, int(row["resource_id"]))
    return {
        **row,
        "member_code": member["code"],
        "resource_code": resource["code"],
        "resource_kind": resource["kind"],
        "start": format_time(int(row["start_min"])),
        "end": format_time(int(row["end_min"])),
        "duration_minutes": int(row["end_min"]) - int(row["start_min"]),
    }


def list_bookings(
    store: Store,
    *,
    status: str = "",
    member_ref: str = "",
    resource_ref: str = "",
    on: str = "",
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, BOOKING_STATUSES, "booking status"))
    if member_ref:
        clauses.append("member_id = ?")
        params.append(members.get_member(store, member_ref)["id"])
    if resource_ref:
        clauses.append("resource_id = ?")
        params.append(get_resource(store, resource_ref)["id"])
    if on:
        clauses.append("on_date = ?")
        params.append(parse_date(on, "booking date").isoformat())
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT id FROM bookings{where}"  # noqa: S608
        " ORDER BY on_date, start_min, id",
        tuple(params),
    )
    return [get_booking(store, int(row["id"])) for row in rows]


def _change_booking(
    store: Store,
    actor: str,
    booking_id: int,
    target: str,
    *,
    on: str | date | None = None,
) -> dict[str, Any]:
    with store.write(actor, f"booking.{target}", "booking", booking_id):
        booking = get_booking(store, booking_id)
        if booking["status"] != "booked":
            raise TransitionError(f"cannot mark a {booking['status']} booking {target}")
        if target in ("completed", "no_show"):
            when = parse_date(on, "date") if on else date.today()
            if when < parse_date(str(booking["on_date"])):
                raise TransitionError(
                    f"booking is on {booking['on_date']}; it cannot be"
                    f" {target} before then"
                )
        store.conn.execute(
            "UPDATE bookings SET status = ? WHERE id = ?", (target, booking_id)
        )
    return get_booking(store, booking_id)


def cancel_booking(store: Store, actor: str, booking_id: int) -> dict[str, Any]:
    return _change_booking(store, actor, booking_id, "cancelled")


def complete_booking(
    store: Store, actor: str, booking_id: int, *, on: str | date | None = None
) -> dict[str, Any]:
    return _change_booking(store, actor, booking_id, "completed", on=on)


def no_show_booking(
    store: Store, actor: str, booking_id: int, *, on: str | date | None = None
) -> dict[str, Any]:
    return _change_booking(store, actor, booking_id, "no_show", on=on)


def invoice_booking(store: Store, actor: str, booking_id: int) -> dict[str, Any]:
    """Invoice a booking fee once; cancellations are never charged."""
    with store.write(actor, "booking.invoice", "booking", booking_id):
        booking = get_booking(store, booking_id)
        if booking["status"] == "cancelled":
            raise TransitionError("a cancelled booking is not charged")
        if int(booking["fee_cents"]) <= 0:
            raise TransitionError("this booking is free; nothing to invoice")
        invoice = billing.create_invoice(
            store, actor, member_ref=int(booking["member_id"])
        )
        invoice = billing.add_line(
            store,
            actor,
            invoice_id=int(invoice["id"]),
            description=(
                f"{booking['resource_code']} booking {booking['on_date']}"
                f" {booking['start']}-{booking['end']}"
            ),
            amount_cents=int(booking["fee_cents"]),
            source_type="booking",
            source_id=booking_id,
        )
    return invoice


def availability(
    store: Store, resource_ref: str | int, *, on: str | date
) -> dict[str, Any]:
    """Free intervals of a resource on one day, within studio hours."""
    resource = get_resource(store, resource_ref)
    day = parse_date(on, "date")
    booked = [
        b
        for b in list_bookings(
            store, resource_ref=str(resource["id"]), on=day.isoformat()
        )
        if b["status"] == "booked"
    ]
    free: list[dict[str, Any]] = []
    cursor = STUDIO_OPEN_MIN
    for booking in booked:
        if int(booking["start_min"]) > cursor:
            free.append(
                {
                    "start": format_time(cursor),
                    "end": format_time(int(booking["start_min"])),
                    "minutes": int(booking["start_min"]) - cursor,
                }
            )
        cursor = max(cursor, int(booking["end_min"]))
    if cursor < STUDIO_CLOSE_MIN:
        free.append(
            {
                "start": format_time(cursor),
                "end": format_time(STUDIO_CLOSE_MIN),
                "minutes": STUDIO_CLOSE_MIN - cursor,
            }
        )
    return {
        "resource_code": resource["code"],
        "resource_status": resource["status"],
        "on_date": day.isoformat(),
        "bookings": booked,
        "free": free,
    }


# ------------------------------------------------------------------- passes
def add_pass(
    store: Store,
    actor: str,
    *,
    code: str,
    member_ref: str | int,
    kind: str = "open_studio",
    visits: int = 10,
    expires_on: str | date,
    price_cents: int = 0,
) -> dict[str, Any]:
    code = require_code(code, "pass code")
    kind = require_choice(kind, PASS_KINDS, "pass kind")
    if visits <= 0:
        raise ValidationError("a pass needs at least one visit")
    if price_cents < 0:
        raise ValidationError("pass price must not be negative")
    expires = parse_date(expires_on, "expiry date")
    try:
        with store.write(actor, "pass.add", "pass", detail={"code": code}):
            member = members.require_active(store, member_ref)
            cursor = store.conn.execute(
                "INSERT INTO passes (code, member_id, kind, visits_total,"
                " visits_used, expires_on, price_cents, status, created_at)"
                " VALUES (?, ?, ?, ?, 0, ?, ?, 'active', ?)",
                (
                    code,
                    member["id"],
                    kind,
                    visits,
                    expires.isoformat(),
                    price_cents,
                    now_iso(),
                ),
            )
            pass_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(exc, f"pass code already exists: {code}") from exc
    return get_pass(store, pass_id)


def get_pass(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "passes", ref)
    if row is None:
        raise NotFoundError(f"pass not found: {ref}")
    member = members.get_member(store, int(row["member_id"]))
    return {
        **row,
        "member_code": member["code"],
        "visits_remaining": int(row["visits_total"]) - int(row["visits_used"]),
    }


def list_passes(
    store: Store, *, member_ref: str = "", status: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if member_ref:
        clauses.append("member_id = ?")
        params.append(members.get_member(store, member_ref)["id"])
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, ("active", "exhausted"), "pass status"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT id FROM passes{where} ORDER BY expires_on, code",  # noqa: S608
        tuple(params),
    )
    return [get_pass(store, int(row["id"])) for row in rows]


def redeem_pass(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    on: str | date | None = None,
) -> dict[str, Any]:
    when = parse_date(on, "visit date") if on else date.today()
    with store.write(actor, "pass.redeem", "pass"):
        studio_pass = get_pass(store, ref)
        members.require_active(store, int(studio_pass["member_id"]))
        if studio_pass["status"] != "active":
            raise TransitionError(
                f"pass {studio_pass['code']} is {studio_pass['status']}"
            )
        if when > parse_date(str(studio_pass["expires_on"])):
            raise TransitionError(
                f"pass {studio_pass['code']} expired on" f" {studio_pass['expires_on']}"
            )
        used = int(studio_pass["visits_used"]) + 1
        status = "exhausted" if used >= int(studio_pass["visits_total"]) else "active"
        store.conn.execute(
            "UPDATE passes SET visits_used = ?, status = ? WHERE id = ?",
            (used, status, studio_pass["id"]),
        )
    return get_pass(store, studio_pass["id"])


def invoice_pass(store: Store, actor: str, ref: str | int) -> dict[str, Any]:
    with store.write(actor, "pass.invoice", "pass"):
        studio_pass = get_pass(store, ref)
        if int(studio_pass["price_cents"]) <= 0:
            raise TransitionError("this pass is free; nothing to invoice")
        invoice = billing.create_invoice(
            store, actor, member_ref=int(studio_pass["member_id"])
        )
        invoice = billing.add_line(
            store,
            actor,
            invoice_id=int(invoice["id"]),
            description=(
                f"{studio_pass['kind']} pass {studio_pass['code']}"
                f" ({studio_pass['visits_total']} visits)"
            ),
            amount_cents=int(studio_pass["price_cents"]),
            source_type="pass",
            source_id=int(studio_pass["id"]),
        )
    return invoice


def expiring_passes(
    store: Store, *, on: str | date | None = None, within_days: int = 30
) -> list[dict[str, Any]]:
    """Active passes expiring soon with visits still on them."""
    when = parse_date(on, "report date") if on else date.today()
    if within_days < 0:
        raise ValidationError("within days must not be negative")
    report = []
    for studio_pass in list_passes(store, status="active"):
        expires = parse_date(str(studio_pass["expires_on"]))
        days_left = (expires - when).days
        if days_left <= within_days and int(studio_pass["visits_remaining"]) > 0:
            report.append({**studio_pass, "days_left": days_left})
    return report
