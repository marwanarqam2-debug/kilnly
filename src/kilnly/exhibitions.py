"""Exhibitions and markets: juried events, distinct from consignment.

Consignment is ware left with a venue until it sells. An exhibition
or market is an event: a fixed run of dates, an entry deadline, a
fee, and a capacity the jury cannot exceed. Makers enter finished
pieces; the jury accepts, rejects or waitlists them; accepted
pieces are checked in and out; awards are recorded against work
that was actually there.

The rules protect the piece's whereabouts. A piece cannot be
accepted into two overlapping events, cannot be entered while it
is out on consignment, and while it is accepted or checked in it
cannot be sold over the counter or consigned elsewhere (the sales
module asks here). When an accepted piece withdraws, the earliest
waitlisted entry that does not clash is promoted automatically.
The entry fee is invoiced to the maker on acceptance — including
promotion from the waitlist — exactly once through the shared
invoicing core, and is not refunded on withdrawal, which is how
juried shows actually work.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Any

from . import billing, members, pieces
from .errors import (
    ConflictError,
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .store import Store, aggregates_by_parent, lookup_code_or_id, rows_by_id
from .values import now_iso, parse_date, require_choice, require_code, require_text

KINDS = ("exhibition", "market", "fair")
STATUSES = ("open", "closed", "cancelled")
ENTRY_STATUSES = (
    "entered",
    "accepted",
    "rejected",
    "waitlisted",
    "withdrawn",
    "checked_in",
    "checked_out",
)
DECISIONS = ("accepted", "rejected", "waitlisted")
# Statuses in which the piece is promised to, or present at, an event.
LIVE_ENTRY_STATUSES = ("accepted", "checked_in")


def add_exhibition(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    starts_on: str | date,
    ends_on: str | date,
    entry_deadline: str | date,
    kind: str = "exhibition",
    location: str = "",
    entry_fee_cents: int = 0,
    capacity: int = 50,
) -> dict[str, Any]:
    code = require_code(code, "exhibition code")
    name = require_text(name, "exhibition name")
    kind = require_choice(kind, KINDS, "exhibition kind")
    starts = parse_date(starts_on, "start date")
    ends = parse_date(ends_on, "end date")
    deadline = parse_date(entry_deadline, "entry deadline")
    if ends < starts:
        raise ValidationError("end date is before the start date")
    if deadline > starts:
        raise ValidationError("entry deadline is after the event starts")
    if entry_fee_cents < 0:
        raise ValidationError("entry fee must not be negative")
    if capacity <= 0:
        raise ValidationError("capacity must be positive")
    try:
        with store.write(actor, "exhibition.add", "exhibition", detail={"code": code}):
            cursor = store.conn.execute(
                "INSERT INTO exhibitions (code, name, kind, location,"
                " starts_on, ends_on, entry_deadline, entry_fee_cents,"
                " capacity, status, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'open', ?)",
                (
                    code,
                    name,
                    kind,
                    location.strip(),
                    starts.isoformat(),
                    ends.isoformat(),
                    deadline.isoformat(),
                    entry_fee_cents,
                    capacity,
                    now_iso(),
                ),
            )
            exhibition_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"exhibition code already exists: {code}"
        ) from exc
    return get_exhibition(store, exhibition_id)


def _decorate_exhibition(
    row: dict[str, Any], counts: dict[str, Any] | None
) -> dict[str, Any]:
    by_status = {
        status: int((counts or {}).get(status) or 0)
        for status in sorted(ENTRY_STATUSES)
        if int((counts or {}).get(status) or 0)
    }
    accepted = sum(by_status.get(s, 0) for s in (*LIVE_ENTRY_STATUSES, "checked_out"))
    return {
        **row,
        "entries_by_status": by_status,
        "entries": sum(by_status.values()),
        "accepted": accepted,
        "places_left": max(int(row["capacity"]) - accepted, 0),
    }


def _decorate_exhibition_rows(
    store: Store, rows: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    counts = aggregates_by_parent(
        store,
        "exhibition_entries",
        "exhibition_id",
        {
            status: (
                f"COALESCE(SUM(CASE WHEN status = '{status}'" " THEN 1 ELSE 0 END), 0)"
            )
            for status in ENTRY_STATUSES
        },
        [int(row["id"]) for row in rows],
        allowed_columns=frozenset({"exhibition_id"}),
    )
    return [_decorate_exhibition(row, counts.get(int(row["id"]))) for row in rows]


def get_exhibition(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "exhibitions", ref)
    if row is None:
        raise NotFoundError(f"exhibition not found: {ref}")
    return _decorate_exhibition_rows(store, [row])[0]


def list_exhibitions(
    store: Store, *, status: str = "", kind: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, STATUSES, "exhibition status"))
    if kind:
        clauses.append("kind = ?")
        params.append(require_choice(kind, KINDS, "exhibition kind"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM exhibitions{where} ORDER BY starts_on, code",  # noqa: S608
        tuple(params),
    )
    return _decorate_exhibition_rows(store, rows)


def _close_exhibition(
    store: Store, actor: str, ref: str | int, *, status: str
) -> dict[str, Any]:
    with store.write(actor, f"exhibition.{status}", "exhibition"):
        exhibition = get_exhibition(store, ref)
        if exhibition["status"] != "open":
            raise TransitionError(
                f"exhibition {exhibition['code']} is already" f" {exhibition['status']}"
            )
        checked_in = exhibition["entries_by_status"].get("checked_in", 0)
        if checked_in:
            raise TransitionError(
                f"{checked_in} pieces are still checked in at"
                f" {exhibition['code']}; check them out first"
            )
        store.conn.execute(
            "UPDATE exhibitions SET status = ? WHERE id = ?",
            (status, exhibition["id"]),
        )
    return get_exhibition(store, int(exhibition["id"]))


def close_exhibition(store: Store, actor: str, ref: str | int) -> dict[str, Any]:
    return _close_exhibition(store, actor, ref, status="closed")


def cancel_exhibition(store: Store, actor: str, ref: str | int) -> dict[str, Any]:
    return _close_exhibition(store, actor, ref, status="cancelled")


# ------------------------------------------------------------------ entries


def _decorate_entry(
    row: dict[str, Any],
    exhibition: dict[str, Any],
    piece: dict[str, Any],
    member: dict[str, Any],
) -> dict[str, Any]:
    return {
        **row,
        "exhibition_code": exhibition["code"],
        "starts_on": exhibition["starts_on"],
        "ends_on": exhibition["ends_on"],
        "piece_code": piece["code"],
        "form": piece["form"],
        "maker_code": member["code"],
    }


def _decorate_entry_rows(
    store: Store, rows: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    if not rows:
        return []
    exhibition_rows = rows_by_id(
        store, "exhibitions", [int(row["exhibition_id"]) for row in rows]
    )
    piece_rows = rows_by_id(store, "pieces", [int(row["piece_id"]) for row in rows])
    member_rows = rows_by_id(store, "members", [int(row["member_id"]) for row in rows])
    return [
        _decorate_entry(
            row,
            exhibition_rows[int(row["exhibition_id"])],
            piece_rows[int(row["piece_id"])],
            member_rows[int(row["member_id"])],
        )
        for row in rows
    ]


def get_entry(store: Store, entry_id: int) -> dict[str, Any]:
    row = store.one(
        "SELECT * FROM exhibition_entries WHERE id = ?",
        (entry_id,),
    )
    if row is None:
        raise NotFoundError(f"exhibition entry not found: {entry_id}")
    return _decorate_entry_rows(store, [row])[0]


def list_entries(
    store: Store,
    *,
    exhibition_ref: str = "",
    status: str = "",
    member_ref: str = "",
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if exhibition_ref:
        clauses.append("e.exhibition_id = ?")
        params.append(int(get_exhibition(store, exhibition_ref)["id"]))
    if status:
        clauses.append("e.status = ?")
        params.append(require_choice(status, ENTRY_STATUSES, "entry status"))
    if member_ref:
        clauses.append("e.member_id = ?")
        params.append(int(members.get_member(store, member_ref)["id"]))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        "SELECT e.* FROM exhibition_entries e"  # noqa: S608
        f"{where} ORDER BY e.entered_on, e.id",
        tuple(params),
    )
    return _decorate_entry_rows(store, rows)


def live_entry_for_piece(store: Store, piece_id: int) -> dict[str, Any] | None:
    """The accepted/checked-in entry holding a piece, if any."""
    placeholders = ", ".join("?" for _ in LIVE_ENTRY_STATUSES)
    row = store.one(
        "SELECT e.id FROM exhibition_entries e"  # noqa: S608
        f" WHERE e.piece_id = ? AND e.status IN ({placeholders})"  # noqa: S608
        " ORDER BY e.id LIMIT 1",
        (piece_id, *LIVE_ENTRY_STATUSES),
    )
    return get_entry(store, int(row["id"])) if row else None


def _overlapping_live_entry(
    store: Store, piece_id: int, starts: date, ends: date, exclude_id: int = 0
) -> dict[str, Any] | None:
    placeholders = ", ".join("?" for _ in LIVE_ENTRY_STATUSES)
    row = store.one(
        "SELECT e.id FROM exhibition_entries e"  # noqa: S608
        " JOIN exhibitions x ON x.id = e.exhibition_id"
        f" WHERE e.piece_id = ? AND e.status IN ({placeholders})"  # noqa: S608
        " AND e.id != ? AND x.starts_on <= ? AND ? <= x.ends_on"
        " ORDER BY e.id LIMIT 1",
        (
            piece_id,
            *LIVE_ENTRY_STATUSES,
            exclude_id,
            ends.isoformat(),
            starts.isoformat(),
        ),
    )
    return get_entry(store, int(row["id"])) if row else None


def enter_piece(
    store: Store,
    actor: str,
    *,
    exhibition_ref: str,
    piece_ref: str,
    member_ref: str = "",
    on: str | date | None = None,
) -> dict[str, Any]:
    when = parse_date(on, "entry date") if on else date.today()
    try:
        with store.write(actor, "exhibition.enter", "exhibition_entry"):
            exhibition = get_exhibition(store, exhibition_ref)
            if exhibition["status"] != "open":
                raise TransitionError(
                    f"exhibition {exhibition['code']} is"
                    f" {exhibition['status']}; entries are closed"
                )
            if when > parse_date(str(exhibition["entry_deadline"])):
                raise TransitionError(
                    f"entries for {exhibition['code']} closed on"
                    f" {exhibition['entry_deadline']}"
                )
            piece = pieces.get_piece(store, piece_ref)
            if member_ref:
                member = members.get_member(store, member_ref)
                if int(member["id"]) != int(piece["member_id"]):
                    raise ValidationError(
                        f"piece {piece['code']} belongs to"
                        f" {piece['member_code']}; only its maker"
                        " can enter it"
                    )
            if piece["status"] != "finished":
                raise TransitionError(
                    f"piece {piece['code']} is {piece['status']}; only"
                    " finished ware is entered"
                )
            consigned = store.one(
                "SELECT id FROM consignments WHERE piece_id = ?"
                " AND status = 'consigned'",
                (piece["id"],),
            )
            if consigned is not None:
                raise ConflictError(
                    f"piece {piece['code']} is out on consignment;"
                    " it cannot also be entered"
                )
            clash = _overlapping_live_entry(
                store,
                int(piece["id"]),
                parse_date(str(exhibition["starts_on"])),
                parse_date(str(exhibition["ends_on"])),
            )
            if clash is not None:
                raise ConflictError(
                    f"piece {piece['code']} is already accepted at"
                    f" {clash['exhibition_code']} over those dates"
                )
            cursor = store.conn.execute(
                "INSERT INTO exhibition_entries (exhibition_id,"
                " piece_id, member_id, status, entered_on, created_at)"
                " VALUES (?, ?, ?, 'entered', ?, ?)",
                (
                    exhibition["id"],
                    piece["id"],
                    piece["member_id"],
                    when.isoformat(),
                    now_iso(),
                ),
            )
            entry_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, "that piece is already entered in this exhibition"
        ) from exc
    return get_entry(store, entry_id)


def _invoice_entry_fee(
    store: Store,
    actor: str,
    entry: dict[str, Any],
    exhibition: dict[str, Any],
    when: date,
) -> int | None:
    """Charge the entry fee to the maker exactly once."""
    fee = int(exhibition["entry_fee_cents"])
    if fee <= 0 or entry["fee_invoice_id"] is not None:
        existing = entry["fee_invoice_id"]
        return int(existing) if existing is not None else None
    invoice = billing.create_invoice(store, actor, member_ref=int(entry["member_id"]))
    invoice_id = int(invoice["id"])
    billing.add_line(
        store,
        actor,
        invoice_id=invoice_id,
        description=(f"Entry fee {exhibition['code']} piece {entry['piece_code']}"),
        amount_cents=fee,
        source_type="exhibition_entry",
        source_id=int(entry["id"]),
    )
    billing.issue_invoice(store, actor, invoice_id, issued_on=when)
    store.conn.execute(
        "UPDATE exhibition_entries SET fee_invoice_id = ? WHERE id = ?",
        (invoice_id, entry["id"]),
    )
    return invoice_id


def _accept(
    store: Store,
    actor: str,
    entry: dict[str, Any],
    exhibition: dict[str, Any],
    when: date,
    note: str,
) -> None:
    clash = _overlapping_live_entry(
        store,
        int(entry["piece_id"]),
        parse_date(str(exhibition["starts_on"])),
        parse_date(str(exhibition["ends_on"])),
        exclude_id=int(entry["id"]),
    )
    if clash is not None:
        raise ConflictError(
            f"piece {entry['piece_code']} is already accepted at"
            f" {clash['exhibition_code']} over those dates"
        )
    store.conn.execute(
        "UPDATE exhibition_entries SET status = 'accepted',"
        " decided_on = ?, jury_note = ? WHERE id = ?",
        (when.isoformat(), note.strip(), entry["id"]),
    )
    _invoice_entry_fee(store, actor, entry, exhibition, when)


def decide_entry(
    store: Store,
    actor: str,
    entry_id: int,
    *,
    decision: str,
    note: str = "",
    on: str | date | None = None,
) -> dict[str, Any]:
    """Jury decision; accepting into a full event waitlists instead."""
    decision = require_choice(decision, DECISIONS, "jury decision")
    when = parse_date(on, "decision date") if on else date.today()
    with store.write(actor, "exhibition.decide", "exhibition_entry", entry_id):
        entry = get_entry(store, entry_id)
        if entry["status"] not in ("entered", "waitlisted"):
            raise TransitionError(
                f"entry #{entry_id} is {entry['status']}; the jury"
                " has already settled it"
            )
        exhibition = get_exhibition(store, int(entry["exhibition_id"]))
        if exhibition["status"] != "open":
            raise TransitionError(
                f"exhibition {exhibition['code']} is" f" {exhibition['status']}"
            )
        if decision == "accepted" and int(exhibition["places_left"]) <= 0:
            decision = "waitlisted"
            note = note or "event full; waitlisted"
        if decision == "accepted":
            _accept(store, actor, entry, exhibition, when, note)
        else:
            store.conn.execute(
                "UPDATE exhibition_entries SET status = ?,"
                " decided_on = ?, jury_note = ? WHERE id = ?",
                (decision, when.isoformat(), note.strip(), entry_id),
            )
    return get_entry(store, entry_id)


def _promote_waitlist(
    store: Store, actor: str, exhibition: dict[str, Any], when: date
) -> dict[str, Any] | None:
    """Promote the earliest waitlisted entry that does not clash."""
    if int(get_exhibition(store, int(exhibition["id"]))["places_left"]) <= 0:
        return None
    for entry in list_entries(
        store, exhibition_ref=str(exhibition["id"]), status="waitlisted"
    ):
        clash = _overlapping_live_entry(
            store,
            int(entry["piece_id"]),
            parse_date(str(exhibition["starts_on"])),
            parse_date(str(exhibition["ends_on"])),
            exclude_id=int(entry["id"]),
        )
        if clash is not None:
            continue
        _accept(store, actor, entry, exhibition, when, "promoted from waitlist")
        return get_entry(store, int(entry["id"]))
    return None


def withdraw_entry(
    store: Store,
    actor: str,
    entry_id: int,
    *,
    on: str | date | None = None,
) -> dict[str, Any]:
    """Withdraw an entry; a freed place promotes the waitlist."""
    when = parse_date(on, "withdrawal date") if on else date.today()
    promoted: dict[str, Any] | None = None
    with store.write(actor, "exhibition.withdraw", "exhibition_entry", entry_id):
        entry = get_entry(store, entry_id)
        if entry["status"] not in ("entered", "waitlisted", "accepted"):
            raise TransitionError(
                f"entry #{entry_id} is {entry['status']}; it cannot" " be withdrawn"
            )
        was_accepted = entry["status"] == "accepted"
        store.conn.execute(
            "UPDATE exhibition_entries SET status = 'withdrawn'" " WHERE id = ?",
            (entry_id,),
        )
        if was_accepted:
            exhibition = get_exhibition(store, int(entry["exhibition_id"]))
            promoted = _promote_waitlist(store, actor, exhibition, when)
    result = get_entry(store, entry_id)
    result["promoted_entry_id"] = int(promoted["id"]) if promoted else None
    return result


def check_in(
    store: Store,
    actor: str,
    entry_id: int,
    *,
    on: str | date | None = None,
) -> dict[str, Any]:
    when = parse_date(on, "check-in date") if on else date.today()
    with store.write(actor, "exhibition.check_in", "exhibition_entry", entry_id):
        entry = get_entry(store, entry_id)
        if entry["status"] != "accepted":
            raise TransitionError(
                f"entry #{entry_id} is {entry['status']}; only an"
                " accepted piece checks in"
            )
        exhibition = get_exhibition(store, int(entry["exhibition_id"]))
        if not (
            parse_date(str(exhibition["starts_on"]))
            <= when
            <= parse_date(str(exhibition["ends_on"]))
        ):
            raise TransitionError(
                f"{exhibition['code']} runs {exhibition['starts_on']}"
                f" to {exhibition['ends_on']}; check-in is outside it"
            )
        piece = pieces.get_piece(store, int(entry["piece_id"]))
        if piece["status"] != "finished":
            raise TransitionError(
                f"piece {piece['code']} is {piece['status']}; it" " cannot be exhibited"
            )
        store.conn.execute(
            "UPDATE exhibition_entries SET status = 'checked_in',"
            " checked_in_on = ? WHERE id = ?",
            (when.isoformat(), entry_id),
        )
    return get_entry(store, entry_id)


def check_out(
    store: Store,
    actor: str,
    entry_id: int,
    *,
    on: str | date | None = None,
) -> dict[str, Any]:
    when = parse_date(on, "check-out date") if on else date.today()
    with store.write(actor, "exhibition.check_out", "exhibition_entry", entry_id):
        entry = get_entry(store, entry_id)
        if entry["status"] != "checked_in":
            raise TransitionError(
                f"entry #{entry_id} is {entry['status']}; only a"
                " checked-in piece checks out"
            )
        if when < parse_date(str(entry["checked_in_on"])):
            raise ValidationError("check-out date is before check-in")
        store.conn.execute(
            "UPDATE exhibition_entries SET status = 'checked_out',"
            " checked_out_on = ? WHERE id = ?",
            (when.isoformat(), entry_id),
        )
    return get_entry(store, entry_id)


def award_entry(
    store: Store, actor: str, entry_id: int, *, award: str
) -> dict[str, Any]:
    award = require_text(award, "award")
    with store.write(actor, "exhibition.award", "exhibition_entry", entry_id):
        entry = get_entry(store, entry_id)
        if entry["status"] not in ("checked_in", "checked_out"):
            raise TransitionError(
                f"entry #{entry_id} is {entry['status']}; awards go"
                " to work that was at the event"
            )
        if entry["award"]:
            raise TransitionError(f"entry #{entry_id} already holds '{entry['award']}'")
        store.conn.execute(
            "UPDATE exhibition_entries SET award = ? WHERE id = ?",
            (award, entry_id),
        )
    return get_entry(store, entry_id)


def exhibition_report(store: Store, ref: str | int) -> dict[str, Any]:
    exhibition = get_exhibition(store, ref)
    entries = list_entries(store, exhibition_ref=str(exhibition["id"]))
    decided = [
        e
        for e in entries
        if e["status"]
        in ("accepted", "rejected", "waitlisted", "checked_in", "checked_out")
    ]
    accepted = int(exhibition["accepted"])
    fees_invoiced = 0
    fees_collected = 0
    for entry in entries:
        if entry["fee_invoice_id"] is not None:
            invoice = billing.get_invoice(store, int(entry["fee_invoice_id"]))
            fees_invoiced += int(invoice["total_cents"])
            fees_collected += int(invoice["paid_cents"])
    return {
        **exhibition,
        "acceptance_rate_tenths": (accepted * 1000 // len(decided) if decided else 0),
        "capacity_used_tenths": (accepted * 1000 // int(exhibition["capacity"])),
        "fees_invoiced_cents": fees_invoiced,
        "fees_collected_cents": fees_collected,
        "awards": [
            {
                "entry_id": int(e["id"]),
                "piece_code": e["piece_code"],
                "maker_code": e["maker_code"],
                "award": e["award"],
            }
            for e in entries
            if e["award"]
        ],
        "makers": len({str(e["maker_code"]) for e in entries}),
    }
