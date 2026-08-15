"""Studio resources, bookings and open-studio passes.

Wheels, benches and the glaze booth are shared, finite and argued
over. A resource carries an hourly rate and a status; a resource in
maintenance cannot be booked, which is how a wheel with a dead motor
stops collecting reservations. A booking binds an active member to a
resource for a slice of one day inside studio hours, and conflicts
are checked both ways: the resource cannot be double-booked, and the
member cannot be in two places at once. Fees are charged per started
half hour, computed at booking time from the resource's rate, and
invoiced exactly once; a no-show still pays, and a cancellation
pays by notice given (free at two days, rising to the full fee
inside four hours), invoiced exactly once like any other charge.

A full slot has a waitlist: members queue for a taken wheel or
bench, and when the booking holding it cancels, the first waiting
member who can actually take the slot (still active, not booked
elsewhere then) is promoted into a real booking at once. Entries
for slots that have passed expire in a sweep rather than lingering.

Open-studio passes are prepaid visit bundles with an expiry date.
Redeeming a visit decrements the bundle; an expired or exhausted
pass refuses, and the member must still be active — a pass does not
resurrect a membership that has left.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, time, timedelta
from typing import Any

from . import billing, members
from .errors import (
    ConflictError,
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .store import Store, lookup_code_or_id, rows_by_id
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
    return _decorate_booking(row, member, resource)


def _decorate_booking(
    row: dict[str, Any],
    member: dict[str, Any],
    resource: dict[str, Any],
) -> dict[str, Any]:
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
        f"SELECT * FROM bookings{where}"  # noqa: S608
        " ORDER BY on_date, start_min, id",
        tuple(params),
    )
    member_rows = rows_by_id(store, "members", [int(row["member_id"]) for row in rows])
    resource_rows = rows_by_id(
        store, "resources", [int(row["resource_id"]) for row in rows]
    )
    return [
        _decorate_booking(
            row,
            member_rows[int(row["member_id"])],
            resource_rows[int(row["resource_id"])],
        )
        for row in rows
    ]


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


def cancellation_fee_cents(fee_cents: int, *, notice_minutes: int) -> tuple[int, int]:
    """(fee, percent) for cancelling with this much notice.

    Two days or more is free; inside four hours (or after the slot
    has started) the whole fee stands, because the wheel will sit
    empty. Percentages round up to the cent in the studio's favour
    only by the sub-cent remainder.
    """
    if notice_minutes >= 48 * 60:
        percent = 0
    elif notice_minutes >= 24 * 60:
        percent = 25
    elif notice_minutes >= 4 * 60:
        percent = 50
    else:
        percent = 100
    return -(-fee_cents * percent // 100), percent


def cancel_booking(
    store: Store,
    actor: str,
    booking_id: int,
    *,
    on: str | date | None = None,
    at: str = "",
    waive_fee: bool = False,
    note: str = "",
    invoice_fee: bool = False,
) -> dict[str, Any]:
    """Cancel a booking, price the notice, promote the waitlist.

    The cancellation fee follows :func:`cancellation_fee_cents` and
    can be waived only with a note (illness, studio closure) or
    invoiced immediately; either way it is recorded on the booking
    and can be invoiced exactly once afterwards.
    """
    if waive_fee and not note.strip():
        raise ValidationError("waiving a cancellation fee needs a note")
    if on is not None:
        cancel_day = parse_date(on, "cancellation date")
        cancel_min = parse_time(at, "cancellation time") if at else 0
        cancelled_at = datetime.combine(cancel_day, time()) + timedelta(
            minutes=cancel_min
        )
    elif at:
        raise ValidationError("a cancellation time needs its date")
    else:
        cancelled_at = datetime.now()
        cancel_day = cancelled_at.date()
    promoted: dict[str, Any] | None = None
    invoice: dict[str, Any] | None = None
    with store.write(actor, "booking.cancelled", "booking", booking_id):
        booking = get_booking(store, booking_id)
        if booking["status"] != "booked":
            raise TransitionError(
                f"cannot mark a {booking['status']} booking cancelled"
            )
        slot_start = datetime.combine(
            parse_date(str(booking["on_date"])), time()
        ) + timedelta(minutes=int(booking["start_min"]))
        notice = int((slot_start - cancelled_at).total_seconds() // 60)
        fee, percent = cancellation_fee_cents(
            int(booking["fee_cents"]), notice_minutes=notice
        )
        if waive_fee:
            fee = 0
        store.conn.execute(
            "UPDATE bookings SET status = 'cancelled', cancelled_on = ?,"
            " cancellation_fee_cents = ?, cancellation_note = ?"
            " WHERE id = ?",
            (cancel_day.isoformat(), fee, note.strip(), booking_id),
        )
        if invoice_fee and fee > 0:
            invoice = invoice_cancellation_fee(store, actor, booking_id)
        promoted = _promote_waitlist(store, actor, booking, on=cancel_day)
    result = get_booking(store, booking_id)
    result["notice_minutes"] = notice
    result["cancellation_percent"] = 0 if waive_fee else percent
    result["fee_waived"] = waive_fee
    result["promoted_booking"] = promoted
    result["cancellation_invoice"] = invoice
    return result


def invoice_cancellation_fee(
    store: Store, actor: str, booking_id: int
) -> dict[str, Any]:
    """Invoice a recorded cancellation fee exactly once."""
    with store.write(actor, "booking.cancellation_invoice", "booking", booking_id):
        booking = get_booking(store, booking_id)
        if booking["status"] != "cancelled":
            raise TransitionError("only a cancelled booking has a cancellation fee")
        fee = int(booking["cancellation_fee_cents"])
        if fee <= 0:
            raise TransitionError("this cancellation is free; nothing to invoice")
        invoice = billing.create_invoice(
            store, actor, member_ref=int(booking["member_id"])
        )
        invoice = billing.add_line(
            store,
            actor,
            invoice_id=int(invoice["id"]),
            description=(
                f"{booking['resource_code']} late cancellation"
                f" {booking['on_date']} {booking['start']}-{booking['end']}"
            ),
            amount_cents=fee,
            source_type="booking_cancellation",
            source_id=booking_id,
        )
    return invoice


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
    return _decorate_pass(row, member)


def _decorate_pass(row: dict[str, Any], member: dict[str, Any]) -> dict[str, Any]:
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
        f"SELECT * FROM passes{where} ORDER BY expires_on, code",  # noqa: S608
        tuple(params),
    )
    member_rows = rows_by_id(store, "members", [int(row["member_id"]) for row in rows])
    return [_decorate_pass(row, member_rows[int(row["member_id"])]) for row in rows]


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


# ----------------------------------------------------------------- waitlist
WAITLIST_STATUSES = ("waiting", "promoted", "withdrawn", "expired")


def _validate_slot(day: date, start_min: int, end_min: int) -> None:
    if end_min <= start_min:
        raise ValidationError("waitlist end must be after its start")
    duration = end_min - start_min
    if not MIN_BOOKING_MINUTES <= duration <= MAX_BOOKING_MINUTES:
        raise ValidationError(
            f"waitlist slots run {MIN_BOOKING_MINUTES} minutes to"
            f" {MAX_BOOKING_MINUTES // 60} hours, not {duration} minutes"
        )
    if start_min < STUDIO_OPEN_MIN or end_min > STUDIO_CLOSE_MIN:
        raise ValidationError(
            f"studio hours are {format_time(STUDIO_OPEN_MIN)}-"
            f"{format_time(STUDIO_CLOSE_MIN)}"
        )


def join_waitlist(
    store: Store,
    actor: str,
    *,
    member_ref: str | int,
    resource_ref: str | int,
    on: str | date,
    start: str,
    end: str,
    purpose: str = "",
    joined_on: str | date | None = None,
) -> dict[str, Any]:
    """Queue for a taken slot; a free slot should just be booked."""
    day = parse_date(on, "waitlist date")
    start_min = parse_time(start, "start time")
    end_min = parse_time(end, "end time")
    _validate_slot(day, start_min, end_min)
    joined = parse_date(joined_on, "joined date") if joined_on else date.today()
    if day < joined:
        raise ValidationError("cannot waitlist for a day that has passed")
    with store.write(actor, "waitlist.join", "waitlist_entry"):
        member = members.require_active(store, member_ref)
        resource = get_resource(store, resource_ref)
        if resource["status"] != "active":
            raise TransitionError(
                f"resource {resource['code']} is {resource['status']};"
                " it cannot be waitlisted"
            )
        holder = store.one(
            "SELECT id FROM bookings WHERE resource_id = ? AND on_date = ?"
            " AND status = 'booked' AND start_min < ? AND ? < end_min",
            (resource["id"], day.isoformat(), end_min, start_min),
        )
        if holder is None:
            raise TransitionError(
                f"{resource['code']} is free then; book it directly"
                " instead of waitlisting"
            )
        own = store.one(
            "SELECT id FROM bookings WHERE member_id = ? AND on_date = ?"
            " AND status = 'booked' AND start_min < ? AND ? < end_min",
            (member["id"], day.isoformat(), end_min, start_min),
        )
        if own is not None:
            raise ConflictError(
                f"{member['code']} already has a booking then"
                f" (booking #{own['id']})"
            )
        duplicate = store.one(
            "SELECT id FROM waitlist_entries WHERE member_id = ?"
            " AND resource_id = ? AND on_date = ? AND status = 'waiting'"
            " AND start_min < ? AND ? < end_min",
            (member["id"], resource["id"], day.isoformat(), end_min, start_min),
        )
        if duplicate is not None:
            raise ConflictError(
                f"{member['code']} is already waitlisted then"
                f" (entry #{duplicate['id']})"
            )
        cursor = store.conn.execute(
            "INSERT INTO waitlist_entries (member_id, resource_id,"
            " on_date, start_min, end_min, status, purpose, joined_on,"
            " created_at) VALUES (?, ?, ?, ?, ?, 'waiting', ?, ?, ?)",
            (
                member["id"],
                resource["id"],
                day.isoformat(),
                start_min,
                end_min,
                purpose.strip(),
                joined.isoformat(),
                now_iso(),
            ),
        )
        entry_id = int(cursor.lastrowid or 0)
    return get_waitlist_entry(store, entry_id)


def _decorate_waitlist_entry(
    row: dict[str, Any],
    member: dict[str, Any],
    resource: dict[str, Any],
    position: int | None,
) -> dict[str, Any]:
    return {
        **row,
        "member_code": member["code"],
        "resource_code": resource["code"],
        "start": format_time(int(row["start_min"])),
        "end": format_time(int(row["end_min"])),
        "position": position,
    }


def _decorate_waitlist_rows(
    store: Store, rows: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    if not rows:
        return []
    member_rows = rows_by_id(store, "members", [int(row["member_id"]) for row in rows])
    resource_rows = rows_by_id(
        store, "resources", [int(row["resource_id"]) for row in rows]
    )
    # Position counts every earlier overlapping waiting entry for the
    # resource and date, not just the listed ones, so fetch the
    # waiting entries for the listed resources once and count in
    # memory with the same overlap test the per-entry query used.
    waiting: list[dict[str, Any]] = []
    if any(row["status"] == "waiting" for row in rows):
        resource_ids = sorted({int(row["resource_id"]) for row in rows})
        marks = ", ".join("?" for _ in resource_ids)
        waiting = store.all(
            "SELECT * FROM waitlist_entries"  # noqa: S608
            f" WHERE status = 'waiting' AND resource_id IN ({marks})",
            tuple(resource_ids),
        )

    def position(row: dict[str, Any]) -> int | None:
        if row["status"] != "waiting":
            return None
        ahead = sum(
            1
            for other in waiting
            if int(other["resource_id"]) == int(row["resource_id"])
            and other["on_date"] == row["on_date"]
            and int(other["start_min"]) < int(row["end_min"])
            and int(row["start_min"]) < int(other["end_min"])
            and int(other["id"]) < int(row["id"])
        )
        return ahead + 1

    return [
        _decorate_waitlist_entry(
            row,
            member_rows[int(row["member_id"])],
            resource_rows[int(row["resource_id"])],
            position(row),
        )
        for row in rows
    ]


def get_waitlist_entry(store: Store, entry_id: int) -> dict[str, Any]:
    row = store.one("SELECT * FROM waitlist_entries WHERE id = ?", (entry_id,))
    if row is None:
        raise NotFoundError(f"waitlist entry not found: {entry_id}")
    return _decorate_waitlist_rows(store, [row])[0]


def list_waitlist(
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
        params.append(require_choice(status, WAITLIST_STATUSES, "waitlist status"))
    if member_ref:
        clauses.append("member_id = ?")
        params.append(members.get_member(store, member_ref)["id"])
    if resource_ref:
        clauses.append("resource_id = ?")
        params.append(get_resource(store, resource_ref)["id"])
    if on:
        clauses.append("on_date = ?")
        params.append(parse_date(on, "waitlist date").isoformat())
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM waitlist_entries{where}"  # noqa: S608
        " ORDER BY on_date, start_min, id",
        tuple(params),
    )
    return _decorate_waitlist_rows(store, rows)


def withdraw_waitlist(
    store: Store,
    actor: str,
    entry_id: int,
    *,
    on: str | date | None = None,
) -> dict[str, Any]:
    when = parse_date(on, "withdrawal date") if on else date.today()
    with store.write(actor, "waitlist.withdraw", "waitlist_entry", entry_id):
        entry = get_waitlist_entry(store, entry_id)
        if entry["status"] != "waiting":
            raise TransitionError(
                f"waitlist entry #{entry_id} is {entry['status']};"
                " only a waiting entry can withdraw"
            )
        store.conn.execute(
            "UPDATE waitlist_entries SET status = 'withdrawn',"
            " resolved_on = ? WHERE id = ?",
            (when.isoformat(), entry_id),
        )
    return get_waitlist_entry(store, entry_id)


def _try_promote(
    store: Store, actor: str, entry: dict[str, Any], *, on: date
) -> dict[str, Any] | None:
    """Promote one entry if its slot is free and member can take it."""
    member = members.get_member(store, int(entry["member_id"]))
    if member["status"] != "active":
        return None
    resource = get_resource(store, int(entry["resource_id"]))
    if resource["status"] != "active":
        return None
    clash = store.one(
        "SELECT id FROM bookings WHERE on_date = ? AND status = 'booked'"
        " AND (resource_id = ? OR member_id = ?)"
        " AND start_min < ? AND ? < end_min",
        (
            entry["on_date"],
            entry["resource_id"],
            entry["member_id"],
            entry["end_min"],
            entry["start_min"],
        ),
    )
    if clash is not None:
        return None
    booking = add_booking(
        store,
        actor,
        member_ref=int(entry["member_id"]),
        resource_ref=int(entry["resource_id"]),
        on=str(entry["on_date"]),
        start=str(entry["start"]),
        end=str(entry["end"]),
        purpose=str(entry["purpose"]),
    )
    store.conn.execute(
        "UPDATE waitlist_entries SET status = 'promoted',"
        " promoted_booking_id = ?, resolved_on = ? WHERE id = ?",
        (booking["id"], on.isoformat(), entry["id"]),
    )
    return booking


def _promote_waitlist(
    store: Store, actor: str, freed: dict[str, Any], *, on: date
) -> dict[str, Any] | None:
    """Offer a just-freed slot to the queue, first taker wins."""
    rows = store.all(
        "SELECT id FROM waitlist_entries WHERE resource_id = ?"
        " AND on_date = ? AND status = 'waiting'"
        " AND start_min < ? AND ? < end_min ORDER BY id",
        (
            freed["resource_id"],
            freed["on_date"],
            freed["end_min"],
            freed["start_min"],
        ),
    )
    for row in rows:
        entry = get_waitlist_entry(store, int(row["id"]))
        booking = _try_promote(store, actor, entry, on=on)
        if booking is not None:
            return {**booking, "waitlist_entry_id": entry["id"]}
    return None


def promote_waitlist(
    store: Store,
    actor: str,
    entry_id: int,
    *,
    on: str | date | None = None,
) -> dict[str, Any]:
    """Manually promote an entry whose slot has come free."""
    when = parse_date(on, "promotion date") if on else date.today()
    with store.write(actor, "waitlist.promote", "waitlist_entry", entry_id):
        entry = get_waitlist_entry(store, entry_id)
        if entry["status"] != "waiting":
            raise TransitionError(
                f"waitlist entry #{entry_id} is {entry['status']};"
                " only a waiting entry can be promoted"
            )
        if parse_date(str(entry["on_date"])) < when:
            raise TransitionError(f"the slot was on {entry['on_date']}; it has passed")
        booking = _try_promote(store, actor, entry, on=when)
        if booking is None:
            raise ConflictError(
                "the slot is still taken, or the member/resource" " cannot take it now"
            )
    result = get_waitlist_entry(store, entry_id)
    result["promoted_booking"] = booking
    return result


def expire_waitlist(
    store: Store, actor: str, *, on: str | date | None = None
) -> dict[str, Any]:
    """Expire waiting entries whose day has passed."""
    when = parse_date(on, "sweep date") if on else date.today()
    expired: list[dict[str, Any]] = []
    with store.write(actor, "waitlist.expire", "waitlist_entry"):
        rows = store.all(
            "SELECT id FROM waitlist_entries WHERE status = 'waiting'"
            " AND on_date < ? ORDER BY id",
            (when.isoformat(),),
        )
        for row in rows:
            store.conn.execute(
                "UPDATE waitlist_entries SET status = 'expired',"
                " resolved_on = ? WHERE id = ?",
                (when.isoformat(), row["id"]),
            )
            expired.append(get_waitlist_entry(store, int(row["id"])))
    return {"on": when.isoformat(), "expired_count": len(expired), "expired": expired}


def waitlist_summary(store: Store, *, on: str | date | None = None) -> dict[str, Any]:
    when = parse_date(on, "report date") if on else date.today()
    entries = list_waitlist(store)
    by_status: dict[str, int] = {}
    for entry in entries:
        by_status[str(entry["status"])] = by_status.get(str(entry["status"]), 0) + 1
    waiting = [e for e in entries if e["status"] == "waiting"]
    cancelled = list_bookings(store, status="cancelled")
    return {
        "entries": len(entries),
        "by_status": by_status,
        "waiting": len(waiting),
        "waiting_past": sum(1 for e in waiting if parse_date(str(e["on_date"])) < when),
        "promoted": by_status.get("promoted", 0),
        "cancellation_fees_cents": sum(
            int(b["cancellation_fee_cents"]) for b in cancelled
        ),
        "cancellations": len(cancelled),
    }
