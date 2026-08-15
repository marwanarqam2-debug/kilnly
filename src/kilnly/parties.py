"""Private parties and group events: the studio after hours.

A birthday at the wheels, a team-building afternoon, a school
group handbuilding pinch pots: private events are how a studio
fills the calendar members do not. The rules are the booking
office's real ones:

- Capacity follows the format, not optimism. The studio has
  sixteen wheels, so a wheel party seats sixteen; mixed format
  rotates guests between wheels and benches up to twenty-four;
  handbuilding at the benches seats thirty-two. A quote beyond
  the format's seats is refused, not waitlisted.
- Staffing is a ratio, not a hope: one instructor per eight
  guests, one per six for school groups. Only teachers may be
  assigned, a teacher cannot staff two overlapping parties, and
  a party cannot confirm until its ratio is met.
- The studio is one room. Two confirmed parties may not overlap
  in time on the same day (a half-hour turnaround is built into
  every booking's window); quotes may overlap freely, because a
  quote is only a price, and the conflict is decided at confirm.
- Money: the quote is per guest with a stated minimum, plus
  add-ons (extra pieces, a return glaze session, catering space,
  photography, gift wrapping). Confirming invoices the deposit
  share exactly once. Completing settles against the guests who
  actually came — the minimum still applies — invoicing the
  balance once, or recording a refund due when the deposit
  covered more than the final total.
- Cancelling refunds the deposit on a published ladder: in full
  a fortnight out, half inside a fortnight, nothing inside a
  week, because the room and the teachers were held. Rescheduling
  is allowed twice; inside a week it carries a fee, invoiced
  once per move.
- Pieces made at a party are fired by the studio and held for
  pickup for thirty days. The unclaimed report names parties
  whose shelf deadline has passed with no pickup recorded, so
  the reclaim shelf does not silently fill with birthday mugs.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from typing import Any

from . import billing, members
from .errors import (
    ConflictError,
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .store import Store, grouped_rows, lookup_code_or_id, rows_by_id
from .values import (
    format_time,
    now_iso,
    parse_date,
    parse_tenths,
    parse_time,
    require_choice,
    require_code,
    require_range,
    require_text,
)

KINDS = ("celebration", "corporate", "school", "family", "private_group")
FORMATS = ("wheel", "mixed", "handbuilding")
FORMAT_CAPACITY = {"wheel": 16, "mixed": 24, "handbuilding": 32}
STATUSES = ("quoted", "confirmed", "completed", "cancelled")
ADDON_KINDS = (
    "extra_pieces",
    "glaze_session",
    "catering_space",
    "photography",
    "gift_wrapping",
)
STAFF_ROLES = ("lead", "assistant")
MIN_GUESTS = 4
TURNAROUND_MINUTES = 30
LEAD_DAYS = {"corporate": 7, "school": 7}
DEFAULT_LEAD_DAYS = 3
DEFAULT_DEPOSIT_TENTHS = 300  # 30.0% holds the room
MAX_RESCHEDULES = 2
RESCHEDULE_FEE_TENTHS = 100  # 10.0% of the total inside a week
PICKUP_WINDOW_DAYS = 30


def required_staff(kind: str, guests: int) -> int:
    """Instructors the ratio demands for a party of this size."""
    per = 6 if kind == "school" else 8
    return max(1, -(-guests // per))


def _total_cents(row: dict[str, Any], addons: list[dict[str, Any]]) -> int:
    guests = int(row["guests_actual"] or row["guests_expected"])
    billable = max(guests, int(row["min_guests"]))
    return billable * int(row["price_per_guest_cents"]) + sum(
        int(a["qty"]) * int(a["unit_cents"]) for a in addons
    )


def _decorate_rows(store: Store, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Decorate party rows, batch-fetching hosts, addons, staff, events."""
    ids = [int(row["id"]) for row in rows]
    host_rows = rows_by_id(store, "members", [int(row["host_id"]) for row in rows])
    addons_by_party = grouped_rows(
        store, "party_addons", "party_id", ids, frozenset({"party_id"})
    )
    staff_by_party = grouped_rows(
        store, "party_staff", "party_id", ids, frozenset({"party_id"})
    )
    events_by_party = grouped_rows(
        store, "party_events", "party_id", ids, frozenset({"party_id"})
    )
    staff_member_rows = rows_by_id(
        store,
        "members",
        [
            int(member["member_id"])
            for staff in staff_by_party.values()
            for member in staff
        ],
    )
    decorated = []
    for row in rows:
        addons = addons_by_party[int(row["id"])]
        # grouped_rows orders by id; staff were ordered role, then id.
        staff = [
            {
                **member,
                "member_code": staff_member_rows[int(member["member_id"])]["code"],
            }
            for member in sorted(
                staff_by_party[int(row["id"])],
                key=lambda member: (str(member["role"]), int(member["id"])),
            )
        ]
        total = _total_cents(row, addons)
        deposit = total * int(row["deposit_tenths"]) // 1000
        decorated.append(
            {
                **row,
                "host_code": host_rows[int(row["host_id"])]["code"],
                "starts_at": format_time(int(row["start_minutes"])),
                "ends_at": format_time(
                    int(row["start_minutes"]) + int(row["duration_minutes"])
                ),
                "capacity": FORMAT_CAPACITY[str(row["format"])],
                "required_staff": required_staff(
                    str(row["kind"]), int(row["guests_expected"])
                ),
                "staff": staff,
                "staff_assigned": len(staff),
                "addons": addons,
                "events": events_by_party[int(row["id"])],
                "addons_cents": sum(
                    int(a["qty"]) * int(a["unit_cents"]) for a in addons
                ),
                "total_cents": total,
                "deposit_cents": deposit,
                "balance_cents": max(0, total - deposit),
            }
        )
    return decorated


def get_party(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "private_parties", ref)
    if row is None:
        raise NotFoundError(f"party not found: {ref}")
    return _decorate_rows(store, [row])[0]


def list_parties(
    store: Store,
    *,
    status: str = "",
    kind: str = "",
    host_ref: str = "",
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, STATUSES, "party status"))
    if kind:
        clauses.append("kind = ?")
        params.append(require_choice(kind, KINDS, "party kind"))
    if host_ref:
        clauses.append("host_id = ?")
        params.append(members.get_member(store, host_ref)["id"])
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM private_parties{where} ORDER BY event_on, start_minutes",  # noqa: S608
        tuple(params),
    )
    return _decorate_rows(store, rows)


def _check_lead(kind: str, booked: date, event: date) -> None:
    lead = LEAD_DAYS.get(kind, DEFAULT_LEAD_DAYS)
    if event < booked:
        raise ValidationError("the party date is before the booking date")
    if (event - booked).days < lead:
        raise ValidationError(
            f"a {kind} party needs {lead} days of lead time;"
            f" {event.isoformat()} is too soon"
        )


def _window(row: dict[str, Any]) -> tuple[int, int]:
    start = int(row["start_minutes"])
    return start, start + int(row["duration_minutes"]) + TURNAROUND_MINUTES


def _check_room_free(
    store: Store,
    *,
    party_id: int,
    event_on: str,
    start_minutes: int,
    duration_minutes: int,
) -> None:
    start, end = start_minutes, start_minutes + duration_minutes + TURNAROUND_MINUTES
    rows = store.all(
        "SELECT * FROM private_parties WHERE event_on = ?"
        " AND status IN ('confirmed', 'completed') AND id != ?",
        (event_on, party_id),
    )
    for other in rows:
        other_start, other_end = _window(other)
        if start < other_end and other_start < end:
            raise ConflictError(
                f"the studio is already booked by party {other['code']}"
                f" on {event_on} (turnaround included)"
            )


def quote_party(
    store: Store,
    actor: str,
    *,
    code: str,
    host_ref: str | int,
    kind: str = "celebration",
    format: str = "wheel",
    event_on: str | date,
    starts_at: str = "18:00",
    duration_minutes: int = 120,
    guests: int = 8,
    price_per_guest_cents: int = 0,
    min_guests: int = 0,
    pieces_per_guest: int = 2,
    deposit: float | None = None,
    booked_on: str | date | None = None,
    notes: str = "",
) -> dict[str, Any]:
    code = require_code(code, "party code")
    kind = require_choice(kind, KINDS, "party kind")
    format = require_choice(format, FORMATS, "party format")
    event = parse_date(event_on, "party date")
    booked = parse_date(booked_on, "booking date") if booked_on else date.today()
    _check_lead(kind, booked, event)
    start_minutes = parse_time(starts_at, "start time")
    require_range(duration_minutes, 60, 480, "duration minutes")
    if start_minutes + duration_minutes > 23 * 60:
        raise ValidationError("a party must end by 23:00")
    require_range(guests, MIN_GUESTS, 64, "guests")
    capacity = FORMAT_CAPACITY[format]
    if guests > capacity:
        raise ValidationError(
            f"a {format} party seats {capacity}; {guests} guests"
            " need a larger format"
        )
    if price_per_guest_cents < 0:
        raise ValidationError("price per guest must not be negative")
    if min_guests < 0 or min_guests > guests:
        raise ValidationError("minimum guests must not exceed expected guests")
    require_range(pieces_per_guest, 1, 6, "pieces per guest")
    deposit_tenths = (
        parse_tenths(deposit, "deposit percent")
        if deposit is not None
        else DEFAULT_DEPOSIT_TENTHS
    )
    require_range(deposit_tenths, 0, 1000, "deposit percent")
    try:
        with store.write(actor, "party.quote", "party", detail={"code": code}):
            host = members.require_active(store, host_ref)
            cursor = store.conn.execute(
                "INSERT INTO private_parties (code, host_id, kind, format,"
                " status, event_on, start_minutes, duration_minutes,"
                " guests_expected, price_per_guest_cents, min_guests,"
                " pieces_per_guest, deposit_tenths, booked_on, notes,"
                " created_at) VALUES (?, ?, ?, ?, 'quoted', ?, ?, ?, ?, ?,"
                " ?, ?, ?, ?, ?, ?)",
                (
                    code,
                    host["id"],
                    kind,
                    format,
                    event.isoformat(),
                    start_minutes,
                    duration_minutes,
                    guests,
                    price_per_guest_cents,
                    min_guests or guests,
                    pieces_per_guest,
                    deposit_tenths,
                    booked.isoformat(),
                    notes.strip(),
                    now_iso(),
                ),
            )
            party_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(exc, f"party code already exists: {code}") from exc
    return get_party(store, party_id)


def add_addon(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    kind: str,
    qty: int = 1,
    unit_cents: int = 0,
    note: str = "",
) -> dict[str, Any]:
    kind = require_choice(kind, ADDON_KINDS, "add-on kind")
    require_range(qty, 1, 200, "add-on quantity")
    if unit_cents < 0:
        raise ValidationError("add-on price must not be negative")
    with store.write(actor, "party.addon", "party"):
        party = get_party(store, ref)
        if party["status"] not in ("quoted", "confirmed"):
            raise TransitionError(f"cannot add extras to a {party['status']} party")
        if kind == "extra_pieces" and qty > int(party["guests_expected"]) * 4:
            raise ValidationError(
                "extra pieces beyond four per guest belong in a commission"
            )
        store.conn.execute(
            "INSERT INTO party_addons (party_id, kind, qty, unit_cents,"
            " note, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (party["id"], kind, qty, unit_cents, note.strip(), now_iso()),
        )
    return get_party(store, ref)


def assign_staff(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    member_ref: str | int,
    role: str = "assistant",
) -> dict[str, Any]:
    role = require_choice(role, STAFF_ROLES, "staff role")
    try:
        with store.write(actor, "party.staff", "party"):
            party = get_party(store, ref)
            if party["status"] not in ("quoted", "confirmed"):
                raise TransitionError(f"cannot staff a {party['status']} party")
            teacher = members.require_active(store, member_ref)
            if teacher["kind"] != "teacher":
                raise ValidationError(
                    f"{teacher['code']} is a {teacher['kind']};"
                    " only teachers staff parties"
                )
            if int(teacher["id"]) == int(party["host_id"]):
                raise ValidationError("the host cannot also staff their party")
            start, end = _window(party)
            clashes = store.all(
                "SELECT p.code, p.start_minutes, p.duration_minutes"
                " FROM party_staff s JOIN private_parties p"
                " ON p.id = s.party_id"
                " WHERE s.member_id = ? AND p.event_on = ?"
                " AND p.status IN ('quoted', 'confirmed') AND p.id != ?",
                (teacher["id"], party["event_on"], party["id"]),
            )
            for other in clashes:
                other_start, other_end = _window(other)
                if start < other_end and other_start < end:
                    raise ConflictError(
                        f"{teacher['code']} already staffs party"
                        f" {other['code']} at that time"
                    )
            store.conn.execute(
                "INSERT INTO party_staff (party_id, member_id, role,"
                " created_at) VALUES (?, ?, ?, ?)",
                (party["id"], teacher["id"], role, now_iso()),
            )
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, "that teacher is already assigned to this party"
        ) from exc
    return get_party(store, ref)


def _invoice_once(
    store: Store,
    actor: str,
    party: dict[str, Any],
    *,
    source_type: str,
    source_id: int,
    description: str,
    amount_cents: int,
    on: date,
) -> int | None:
    if amount_cents <= 0:
        return None
    if billing.charge_invoice(store, source_type, source_id) is not None:
        return None
    invoice = billing.create_invoice(store, actor, member_ref=int(party["host_id"]))
    billing.add_line(
        store,
        actor,
        invoice_id=int(invoice["id"]),
        description=description,
        amount_cents=amount_cents,
        source_type=source_type,
        source_id=source_id,
    )
    billing.issue_invoice(store, actor, int(invoice["id"]), issued_on=on)
    return int(invoice["id"])


def confirm_party(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    on: str | date | None = None,
) -> dict[str, Any]:
    confirmed = parse_date(on, "confirm date") if on else date.today()
    with store.write(actor, "party.confirm", "party"):
        party = get_party(store, ref)
        if party["status"] != "quoted":
            raise TransitionError(
                f"only a quoted party confirms; this one is {party['status']}"
            )
        if confirmed > parse_date(str(party["event_on"])):
            raise ValidationError("cannot confirm a party after its date")
        if int(party["staff_assigned"]) < int(party["required_staff"]):
            raise TransitionError(
                f"a {party['kind']} party of {party['guests_expected']}"
                f" needs {party['required_staff']} instructors;"
                f" {party['staff_assigned']} assigned"
            )
        _check_room_free(
            store,
            party_id=int(party["id"]),
            event_on=str(party["event_on"]),
            start_minutes=int(party["start_minutes"]),
            duration_minutes=int(party["duration_minutes"]),
        )
        invoice_id = _invoice_once(
            store,
            actor,
            party,
            source_type="party_deposit",
            source_id=int(party["id"]),
            description=(f"Party {party['code']} deposit for {party['event_on']}"),
            amount_cents=int(party["deposit_cents"]),
            on=confirmed,
        )
        store.conn.execute(
            "UPDATE private_parties SET status = 'confirmed',"
            " confirmed_on = ?, deposit_invoice_id = ? WHERE id = ?",
            (confirmed.isoformat(), invoice_id, party["id"]),
        )
    return get_party(store, ref)


def reschedule_party(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    event_on: str | date,
    starts_at: str = "",
    on: str | date | None = None,
    reason: str = "",
) -> dict[str, Any]:
    moved_on = parse_date(on, "reschedule date") if on else date.today()
    new_event = parse_date(event_on, "new party date")
    with store.write(actor, "party.reschedule", "party"):
        party = get_party(store, ref)
        if party["status"] not in ("quoted", "confirmed"):
            raise TransitionError(f"cannot reschedule a {party['status']} party")
        if int(party["reschedules"]) >= MAX_RESCHEDULES:
            raise TransitionError(
                f"party {party['code']} has already moved" f" {MAX_RESCHEDULES} times"
            )
        _check_lead(str(party["kind"]), moved_on, new_event)
        start_minutes = (
            parse_time(starts_at, "start time")
            if starts_at
            else int(party["start_minutes"])
        )
        if start_minutes + int(party["duration_minutes"]) > 23 * 60:
            raise ValidationError("a party must end by 23:00")
        if party["status"] == "confirmed":
            _check_room_free(
                store,
                party_id=int(party["id"]),
                event_on=new_event.isoformat(),
                start_minutes=start_minutes,
                duration_minutes=int(party["duration_minutes"]),
            )
        days_before = (parse_date(str(party["event_on"])) - moved_on).days
        fee = 0
        if party["status"] == "confirmed" and days_before < 7:
            fee = int(party["total_cents"]) * RESCHEDULE_FEE_TENTHS // 1000
        cursor = store.conn.execute(
            "INSERT INTO party_events (party_id, kind, on_date, detail,"
            " amount_cents, created_at) VALUES (?, 'rescheduled', ?, ?,"
            " ?, ?)",
            (
                party["id"],
                moved_on.isoformat(),
                reason.strip() or f"{party['event_on']} -> {new_event.isoformat()}",
                fee,
                now_iso(),
            ),
        )
        _invoice_once(
            store,
            actor,
            party,
            source_type="party_reschedule",
            source_id=int(cursor.lastrowid or 0),
            description=f"Party {party['code']} late reschedule fee",
            amount_cents=fee,
            on=moved_on,
        )
        store.conn.execute(
            "UPDATE private_parties SET event_on = ?, start_minutes = ?,"
            " reschedules = reschedules + 1 WHERE id = ?",
            (new_event.isoformat(), start_minutes, party["id"]),
        )
    return get_party(store, ref)


def cancel_party(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    reason: str,
    on: str | date | None = None,
) -> dict[str, Any]:
    reason = require_text(reason, "cancellation reason")
    cancelled = parse_date(on, "cancel date") if on else date.today()
    with store.write(actor, "party.cancel", "party"):
        party = get_party(store, ref)
        if party["status"] not in ("quoted", "confirmed"):
            raise TransitionError(f"cannot cancel a {party['status']} party")
        refund = 0
        if party["status"] == "confirmed":
            days_before = (parse_date(str(party["event_on"])) - cancelled).days
            if days_before >= 14:
                refund = int(party["deposit_cents"])
            elif days_before >= 7:
                refund = int(party["deposit_cents"]) // 2
        store.conn.execute(
            "INSERT INTO party_events (party_id, kind, on_date, detail,"
            " amount_cents, created_at) VALUES (?, 'cancelled', ?, ?,"
            " ?, ?)",
            (party["id"], cancelled.isoformat(), reason, refund, now_iso()),
        )
        store.conn.execute(
            "UPDATE private_parties SET status = 'cancelled',"
            " cancelled_on = ?, cancel_reason = ?, refund_cents = ?"
            " WHERE id = ?",
            (cancelled.isoformat(), reason, refund, party["id"]),
        )
    return get_party(store, ref)


def complete_party(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    guests_actual: int,
    pieces_made: int = 0,
    pieces_broken: int = 0,
    on: str | date | None = None,
) -> dict[str, Any]:
    completed = parse_date(on, "completion date") if on else date.today()
    require_range(guests_actual, 1, 64, "actual guests")
    if pieces_made < 0 or pieces_broken < 0:
        raise ValidationError("piece counts must not be negative")
    if pieces_broken > pieces_made:
        raise ValidationError("broken pieces cannot exceed pieces made")
    with store.write(actor, "party.complete", "party"):
        party = get_party(store, ref)
        if party["status"] != "confirmed":
            raise TransitionError(
                f"only a confirmed party completes; this one is" f" {party['status']}"
            )
        if completed < parse_date(str(party["event_on"])):
            raise ValidationError("cannot complete a party before its date")
        if guests_actual > int(party["capacity"]):
            raise ValidationError(
                f"{guests_actual} guests exceed the {party['format']}"
                f" capacity of {party['capacity']}"
            )
        allowance = guests_actual * int(party["pieces_per_guest"]) + sum(
            int(a["qty"]) for a in party["addons"] if a["kind"] == "extra_pieces"
        )
        if pieces_made > allowance:
            raise ValidationError(
                f"{pieces_made} pieces exceed the allowance of"
                f" {allowance} for {guests_actual} guests"
            )
        store.conn.execute(
            "UPDATE private_parties SET guests_actual = ? WHERE id = ?",
            (guests_actual, party["id"]),
        )
        settled = get_party(store, int(party["id"]))
        deposit = int(party["deposit_cents"])
        total = int(settled["total_cents"])
        balance = total - deposit
        refund = max(0, -balance)
        invoice_id = _invoice_once(
            store,
            actor,
            settled,
            source_type="party_balance",
            source_id=int(party["id"]),
            description=(f"Party {party['code']} balance for {guests_actual} guests"),
            amount_cents=max(0, balance),
            on=completed,
        )
        pickup_by = completed + timedelta(days=PICKUP_WINDOW_DAYS)
        store.conn.execute(
            "UPDATE private_parties SET status = 'completed',"
            " completed_on = ?, pieces_made = ?, pieces_broken = ?,"
            " final_total_cents = ?, refund_cents = ?,"
            " balance_invoice_id = ?, pickup_by = ? WHERE id = ?",
            (
                completed.isoformat(),
                pieces_made,
                pieces_broken,
                total,
                refund,
                invoice_id,
                pickup_by.isoformat(),
                party["id"],
            ),
        )
    return get_party(store, ref)


def record_pickup(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    on: str | date | None = None,
    note: str = "",
) -> dict[str, Any]:
    picked = parse_date(on, "pickup date") if on else date.today()
    with store.write(actor, "party.pickup", "party"):
        party = get_party(store, ref)
        if party["status"] != "completed":
            raise TransitionError("only a completed party has pieces to collect")
        if party["picked_up_on"]:
            raise TransitionError(
                f"party {party['code']} pieces were already collected"
                f" on {party['picked_up_on']}"
            )
        if picked < parse_date(str(party["completed_on"])):
            raise ValidationError("pickup cannot predate the party")
        store.conn.execute(
            "INSERT INTO party_events (party_id, kind, on_date, detail,"
            " amount_cents, created_at) VALUES (?, 'picked_up', ?, ?, 0, ?)",
            (party["id"], picked.isoformat(), note.strip(), now_iso()),
        )
        store.conn.execute(
            "UPDATE private_parties SET picked_up_on = ? WHERE id = ?",
            (picked.isoformat(), party["id"]),
        )
    return get_party(store, ref)


def upcoming_parties(
    store: Store, *, on: str | date | None = None, days: int = 30
) -> list[dict[str, Any]]:
    start = parse_date(on, "report date") if on else date.today()
    require_range(days, 1, 365, "days")
    rows = list_parties(store, status="confirmed")
    out = []
    for party in rows:
        event = parse_date(str(party["event_on"]))
        if start <= event <= start + timedelta(days=days):
            out.append(
                {
                    **party,
                    "days_until": (event - start).days,
                    "staff_shortfall": max(
                        0,
                        int(party["required_staff"]) - int(party["staff_assigned"]),
                    ),
                }
            )
    return out


def unclaimed_parties(
    store: Store, *, on: str | date | None = None
) -> list[dict[str, Any]]:
    report = parse_date(on, "report date") if on else date.today()
    out = []
    for party in list_parties(store, status="completed"):
        if party["picked_up_on"] or not party["pickup_by"]:
            continue
        deadline = parse_date(str(party["pickup_by"]))
        if deadline < report:
            out.append(
                {
                    **party,
                    "days_overdue": (report - deadline).days,
                    "pieces_waiting": int(party["pieces_made"])
                    - int(party["pieces_broken"]),
                }
            )
    return out


def revenue_by_kind(store: Store) -> list[dict[str, Any]]:
    rows = store.all(
        "SELECT kind, COUNT(*) AS parties,"
        " COALESCE(SUM(final_total_cents), 0) AS revenue_cents,"
        " COALESCE(SUM(guests_actual), 0) AS guests,"
        " COALESCE(SUM(pieces_made), 0) AS pieces_made,"
        " COALESCE(SUM(pieces_broken), 0) AS pieces_broken"
        " FROM private_parties WHERE status = 'completed'"
        " GROUP BY kind ORDER BY revenue_cents DESC"
    )
    return rows


def party_summary(store: Store, *, on: str | date | None = None) -> dict[str, Any]:
    report = parse_date(on, "report date") if on else date.today()
    parties = list_parties(store)
    by_status: dict[str, int] = {}
    for party in parties:
        by_status[str(party["status"])] = by_status.get(str(party["status"]), 0) + 1
    completed = [p for p in parties if p["status"] == "completed"]
    return {
        "parties": len(parties),
        "by_status": by_status,
        "upcoming_30d": len(upcoming_parties(store, on=report)),
        "unclaimed": len(unclaimed_parties(store, on=report)),
        "completed_revenue_cents": sum(int(p["final_total_cents"]) for p in completed),
        "deposits_held_cents": sum(
            int(p["deposit_cents"]) for p in parties if p["status"] == "confirmed"
        ),
        "refunds_due_cents": sum(int(p["refund_cents"]) for p in parties),
        "guests_hosted": sum(int(p["guests_actual"] or 0) for p in completed),
    }
