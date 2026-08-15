"""Member shelf rentals: the ware-storage shelves members pay for.

A shelf is a physical storage unit with a size, a piece capacity and
a monthly rate. A rental binds an active member to one shelf for a
half-open date range [starts_on, ends_on); two live rentals of the
same shelf may never overlap, so a shelf promised to one member
cannot be promised to another for the same nights. The fee is
pro-rated by the day from the monthly rate (a month counts as thirty
days) and snapshotted at booking time, so a later rate change never
rewrites what an existing rental owes. Fees are invoiced exactly
once through the billing core; a cancelled rental is never charged.

Pieces may be stored on a rented shelf only while the rental is
live, only by the member who owns the piece, and only up to the
shelf's capacity; sold, broken or reclaimed ware does not belong on
a storage shelf. Ending a rental early reports the unused pro-rata
share as a refund figure, and a rental whose end date has passed
without being ended is reported overdue: the ware is still there,
still occupying the shelf, until someone vacates it.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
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
from .values import now_iso, parse_date, require_choice, require_code

SHELF_SIZES = ("small", "standard", "large")
SHELF_STATUSES = ("active", "maintenance", "retired")
RENTAL_STATUSES = ("active", "ended", "cancelled")
_SHELF_TRANSITIONS = {
    "maintenance": (("active",), "maintenance"),
    "activate": (("maintenance",), "active"),
    "retire": (("active", "maintenance"), "retired"),
}
MAX_RENTAL_DAYS = 366
MAX_RENTALS_PER_MEMBER = 4
DAYS_PER_BILLING_MONTH = 30


def rental_fee_cents(days: int, monthly_rate_cents: int) -> int:
    """Pro-rata fee for ``days`` at a monthly rate, rounded up."""
    if days <= 0:
        raise ValidationError("a rental needs at least one day")
    if monthly_rate_cents < 0:
        raise ValidationError("monthly rate must not be negative")
    numerator = days * monthly_rate_cents
    return -(-numerator // DAYS_PER_BILLING_MONTH)


# ------------------------------------------------------------------- shelves
def add_shelf(
    store: Store,
    actor: str,
    *,
    code: str,
    location: str = "",
    size: str = "standard",
    capacity_pieces: int = 20,
    monthly_rate_cents: int = 0,
) -> dict[str, Any]:
    code = require_code(code, "shelf code")
    size = require_choice(size, SHELF_SIZES, "shelf size")
    if not 1 <= capacity_pieces <= 500:
        raise ValidationError("shelf capacity must be between 1 and 500 pieces")
    if monthly_rate_cents < 0:
        raise ValidationError("monthly rate must not be negative")
    try:
        with store.write(actor, "shelf.add", "shelf", detail={"code": code}):
            cursor = store.conn.execute(
                "INSERT INTO shelves (code, location, size, capacity_pieces,"
                " monthly_rate_cents, status, created_at)"
                " VALUES (?, ?, ?, ?, ?, 'active', ?)",
                (
                    code,
                    location.strip(),
                    size,
                    capacity_pieces,
                    monthly_rate_cents,
                    now_iso(),
                ),
            )
            shelf_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(exc, f"shelf code already exists: {code}") from exc
    return get_shelf(store, shelf_id)


def _decorate_shelf(row: dict[str, Any], live: dict[str, Any] | None) -> dict[str, Any]:
    return {**row, "live_rentals": int(live["n"]) if live else 0}


def _decorate_shelf_rows(
    store: Store, rows: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    live = aggregates_by_parent(
        store,
        "shelf_rentals",
        "shelf_id",
        {"n": "COUNT(*)"},
        [int(row["id"]) for row in rows],
        allowed_columns=frozenset({"shelf_id"}),
        where="status = ?",
        params=("active",),
    )
    return [_decorate_shelf(row, live.get(int(row["id"]))) for row in rows]


def get_shelf(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "shelves", ref)
    if row is None:
        raise NotFoundError(f"shelf not found: {ref}")
    return _decorate_shelf_rows(store, [row])[0]


def list_shelves(
    store: Store, *, status: str = "", size: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, SHELF_STATUSES, "shelf status"))
    if size:
        clauses.append("size = ?")
        params.append(require_choice(size, SHELF_SIZES, "shelf size"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM shelves{where} ORDER BY location, code",  # noqa: S608
        tuple(params),
    )
    return _decorate_shelf_rows(store, rows)


def change_shelf_status(
    store: Store, actor: str, ref: str | int, action: str
) -> dict[str, Any]:
    if action not in _SHELF_TRANSITIONS:
        raise TransitionError(f"unknown shelf action: {action}")
    allowed_from, target = _SHELF_TRANSITIONS[action]
    with store.write(actor, f"shelf.{action}", "shelf"):
        shelf = get_shelf(store, ref)
        if shelf["status"] not in allowed_from:
            raise TransitionError(f"cannot move a {shelf['status']} shelf to {target}")
        if target != "active" and int(shelf["live_rentals"]) > 0:
            raise TransitionError(
                f"shelf {shelf['code']} still has a live rental;"
                " end it before taking the shelf out of service"
            )
        store.conn.execute(
            "UPDATE shelves SET status = ? WHERE id = ?", (target, shelf["id"])
        )
    return get_shelf(store, shelf["id"])


# ------------------------------------------------------------------- rentals
def _decorate_rental(
    row: dict[str, Any],
    shelf: dict[str, Any],
    member_code: Any,
    stored: list[dict[str, Any]],
) -> dict[str, Any]:
    starts = parse_date(str(row["starts_on"]))
    ends = parse_date(str(row["ends_on"]))
    return {
        **row,
        "shelf_code": shelf["code"],
        "member_code": member_code,
        "days": (ends - starts).days,
        "stored_pieces": stored,
        "stored_count": len(stored),
        "capacity_pieces": int(shelf["capacity_pieces"]),
    }


def _decorate_rental_rows(
    store: Store, rows: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    shelf_rows = rows_by_id(store, "shelves", [int(row["shelf_id"]) for row in rows])
    member_rows = rows_by_id(store, "members", [int(row["member_id"]) for row in rows])
    stored: dict[int, list[dict[str, Any]]] = {int(row["id"]): [] for row in rows}
    if rows:
        ids = [int(row["id"]) for row in rows]
        marks = ", ".join("?" for _ in ids)
        # Stored pieces read in piece-code order, as the per-rental
        # query did; grouping keeps that order within each rental.
        for entry in store.all(
            "SELECT sp.rental_id, sp.piece_id, p.code AS piece_code,"  # noqa: S608
            " sp.assigned_on FROM shelf_pieces sp"
            " JOIN pieces p ON p.id = sp.piece_id"
            f" WHERE sp.rental_id IN ({marks}) AND sp.removed_on IS NULL"
            " ORDER BY p.code",
            tuple(ids),
        ):
            rental_id = int(entry.pop("rental_id"))
            stored[rental_id].append(entry)
    return [
        _decorate_rental(
            row,
            shelf_rows[int(row["shelf_id"])],
            member_rows[int(row["member_id"])]["code"],
            stored[int(row["id"])],
        )
        for row in rows
    ]


def get_rental(store: Store, rental_id: int) -> dict[str, Any]:
    row = store.one("SELECT * FROM shelf_rentals WHERE id = ?", (rental_id,))
    if row is None:
        raise NotFoundError(f"shelf rental not found: {rental_id}")
    return _decorate_rental_rows(store, [row])[0]


def add_rental(
    store: Store,
    actor: str,
    *,
    shelf_ref: str | int,
    member_ref: str | int,
    starts_on: str | date,
    ends_on: str | date,
) -> dict[str, Any]:
    starts = parse_date(starts_on, "rental start")
    ends = parse_date(ends_on, "rental end")
    days = (ends - starts).days
    if days <= 0:
        raise ValidationError("rental end must be after its start")
    if days > MAX_RENTAL_DAYS:
        raise ValidationError(
            f"rentals run at most {MAX_RENTAL_DAYS} days; renew instead"
        )
    with store.write(actor, "shelf_rental.add", "shelf_rental"):
        member = members.require_active(store, member_ref)
        shelf = get_shelf(store, shelf_ref)
        if shelf["status"] != "active":
            raise TransitionError(
                f"shelf {shelf['code']} is {shelf['status']}; it cannot be rented"
            )
        clash = store.one(
            "SELECT r.id, m.code AS member_code FROM shelf_rentals r"
            " JOIN members m ON m.id = r.member_id"
            " WHERE r.shelf_id = ? AND r.status = 'active'"
            " AND r.starts_on < ? AND ? < r.ends_on",
            (shelf["id"], ends.isoformat(), starts.isoformat()),
        )
        if clash is not None:
            raise ConflictError(
                f"shelf {shelf['code']} is already rented then by"
                f" {clash['member_code']} (rental #{clash['id']})"
            )
        held = store.one(
            "SELECT COUNT(*) AS n FROM shelf_rentals"
            " WHERE member_id = ? AND status = 'active'"
            " AND starts_on < ? AND ? < ends_on",
            (member["id"], ends.isoformat(), starts.isoformat()),
        )
        if held is not None and int(held["n"]) >= MAX_RENTALS_PER_MEMBER:
            raise ConflictError(
                f"{member['code']} already holds {MAX_RENTALS_PER_MEMBER}"
                " shelves at once; that is the studio limit"
            )
        fee = rental_fee_cents(days, int(shelf["monthly_rate_cents"]))
        cursor = store.conn.execute(
            "INSERT INTO shelf_rentals (shelf_id, member_id, starts_on,"
            " ends_on, status, monthly_rate_cents, fee_cents, created_at)"
            " VALUES (?, ?, ?, ?, 'active', ?, ?, ?)",
            (
                shelf["id"],
                member["id"],
                starts.isoformat(),
                ends.isoformat(),
                int(shelf["monthly_rate_cents"]),
                fee,
                now_iso(),
            ),
        )
        rental_id = int(cursor.lastrowid or 0)
    return get_rental(store, rental_id)


def list_rentals(
    store: Store,
    *,
    status: str = "",
    member_ref: str = "",
    shelf_ref: str = "",
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, RENTAL_STATUSES, "rental status"))
    if member_ref:
        clauses.append("member_id = ?")
        params.append(members.get_member(store, member_ref)["id"])
    if shelf_ref:
        clauses.append("shelf_id = ?")
        params.append(get_shelf(store, shelf_ref)["id"])
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM shelf_rentals{where}"  # noqa: S608
        " ORDER BY starts_on, id",
        tuple(params),
    )
    return _decorate_rental_rows(store, rows)


def renew_rental(
    store: Store, actor: str, rental_id: int, *, ends_on: str | date
) -> dict[str, Any]:
    """Renew as a fresh contiguous rental starting at the old end.

    A new rental row (rather than stretching the old one) keeps the
    once-only invoicing of the original period intact.
    """
    with store.write(actor, "shelf_rental.renew", "shelf_rental", rental_id):
        rental = get_rental(store, rental_id)
        if rental["status"] != "active":
            raise TransitionError(f"cannot renew a {rental['status']} rental")
        shelf_code = str(rental["shelf_code"])
        member_code = str(rental["member_code"])
        starts_on = str(rental["ends_on"])
    return add_rental(
        store,
        actor,
        shelf_ref=shelf_code,
        member_ref=member_code,
        starts_on=starts_on,
        ends_on=ends_on,
    )


def end_rental(
    store: Store,
    actor: str,
    rental_id: int,
    *,
    on: str | date | None = None,
) -> dict[str, Any]:
    """Vacate a shelf; ware still stored on it blocks the ending."""
    when = parse_date(on, "end date") if on else date.today()
    with store.write(actor, "shelf_rental.end", "shelf_rental", rental_id):
        rental = get_rental(store, rental_id)
        if rental["status"] != "active":
            raise TransitionError(f"cannot end a {rental['status']} rental")
        if when < parse_date(str(rental["starts_on"])):
            raise TransitionError(
                f"rental starts {rental['starts_on']}; cancel it instead"
                " of ending it before it begins"
            )
        if int(rental["stored_count"]) > 0:
            codes = ", ".join(
                str(item["piece_code"]) for item in rental["stored_pieces"]
            )
            raise ConflictError(
                f"ware is still stored on shelf {rental['shelf_code']}:"
                f" {codes}; remove it before ending the rental"
            )
        ends = parse_date(str(rental["ends_on"]))
        unused_days = max(0, (ends - when).days)
        refund = (
            rental_fee_cents(unused_days, int(rental["monthly_rate_cents"]))
            if unused_days
            else 0
        )
        store.conn.execute(
            "UPDATE shelf_rentals SET status = 'ended', ended_on = ?,"
            " refund_cents = ? WHERE id = ?",
            (when.isoformat(), refund, rental_id),
        )
    return get_rental(store, rental_id)


def cancel_rental(
    store: Store,
    actor: str,
    rental_id: int,
    *,
    on: str | date | None = None,
) -> dict[str, Any]:
    """Cancel a rental that has not started yet; it is never charged."""
    when = parse_date(on, "cancel date") if on else date.today()
    with store.write(actor, "shelf_rental.cancel", "shelf_rental", rental_id):
        rental = get_rental(store, rental_id)
        if rental["status"] != "active":
            raise TransitionError(f"cannot cancel a {rental['status']} rental")
        if when >= parse_date(str(rental["starts_on"])):
            raise TransitionError(
                "the rental has already started; end it instead of cancelling"
            )
        store.conn.execute(
            "UPDATE shelf_rentals SET status = 'cancelled', ended_on = ?"
            " WHERE id = ?",
            (when.isoformat(), rental_id),
        )
    return get_rental(store, rental_id)


def invoice_rental(store: Store, actor: str, rental_id: int) -> dict[str, Any]:
    with store.write(actor, "shelf_rental.invoice", "shelf_rental", rental_id):
        rental = get_rental(store, rental_id)
        if rental["status"] == "cancelled":
            raise TransitionError("a cancelled rental is not charged")
        if int(rental["fee_cents"]) <= 0:
            raise TransitionError("this rental is free; nothing to invoice")
        invoice = billing.create_invoice(
            store, actor, member_ref=int(rental["member_id"])
        )
        invoice = billing.add_line(
            store,
            actor,
            invoice_id=int(invoice["id"]),
            description=(
                f"shelf {rental['shelf_code']} rental"
                f" {rental['starts_on']} to {rental['ends_on']}"
            ),
            amount_cents=int(rental["fee_cents"]),
            source_type="shelf_rental",
            source_id=rental_id,
        )
    return invoice


# -------------------------------------------------------------- stored pieces
def store_piece(
    store: Store,
    actor: str,
    rental_id: int,
    *,
    piece_ref: str | int,
    on: str | date | None = None,
) -> dict[str, Any]:
    when = parse_date(on, "stored date") if on else date.today()
    with store.write(actor, "shelf_rental.store_piece", "shelf_rental", rental_id):
        rental = get_rental(store, rental_id)
        if rental["status"] != "active":
            raise TransitionError(f"cannot store ware on a {rental['status']} rental")
        if not (
            parse_date(str(rental["starts_on"]))
            <= when
            < parse_date(str(rental["ends_on"]))
        ):
            raise TransitionError(
                f"rental runs {rental['starts_on']} to {rental['ends_on']};"
                f" {when.isoformat()} is outside it"
            )
        piece = pieces.get_piece(store, piece_ref)
        if int(piece["member_id"]) != int(rental["member_id"]):
            raise ConflictError(
                f"piece {piece['code']} belongs to {piece['member_code']},"
                f" not {rental['member_code']}"
            )
        if piece["status"] in pieces.TERMINAL:
            raise TransitionError(
                f"piece {piece['code']} is {piece['status']};"
                " it does not belong on a storage shelf"
            )
        elsewhere = store.one(
            "SELECT r.id, s.code AS shelf_code FROM shelf_pieces sp"
            " JOIN shelf_rentals r ON r.id = sp.rental_id"
            " JOIN shelves s ON s.id = r.shelf_id"
            " WHERE sp.piece_id = ? AND sp.removed_on IS NULL",
            (piece["id"],),
        )
        if elsewhere is not None:
            raise ConflictError(
                f"piece {piece['code']} is already stored on shelf"
                f" {elsewhere['shelf_code']} (rental #{elsewhere['id']})"
            )
        if int(rental["stored_count"]) >= int(rental["capacity_pieces"]):
            raise ConflictError(
                f"shelf {rental['shelf_code']} is full"
                f" ({rental['capacity_pieces']} pieces)"
            )
        store.conn.execute(
            "INSERT INTO shelf_pieces (rental_id, piece_id, assigned_on,"
            " created_at) VALUES (?, ?, ?, ?)",
            (rental_id, piece["id"], when.isoformat(), now_iso()),
        )
    return get_rental(store, rental_id)


def remove_piece(
    store: Store,
    actor: str,
    rental_id: int,
    *,
    piece_ref: str | int,
    on: str | date | None = None,
) -> dict[str, Any]:
    when = parse_date(on, "removed date") if on else date.today()
    with store.write(actor, "shelf_rental.remove_piece", "shelf_rental", rental_id):
        get_rental(store, rental_id)
        piece = pieces.get_piece(store, piece_ref)
        row = store.one(
            "SELECT id, assigned_on FROM shelf_pieces"
            " WHERE rental_id = ? AND piece_id = ? AND removed_on IS NULL",
            (rental_id, piece["id"]),
        )
        if row is None:
            raise NotFoundError(
                f"piece {piece['code']} is not stored on rental #{rental_id}"
            )
        if when < parse_date(str(row["assigned_on"])):
            raise ValidationError("removal date is before the piece was stored")
        store.conn.execute(
            "UPDATE shelf_pieces SET removed_on = ? WHERE id = ?",
            (when.isoformat(), row["id"]),
        )
    return get_rental(store, rental_id)


# ------------------------------------------------------------------- reports
def occupancy(store: Store, *, on: str | date | None = None) -> dict[str, Any]:
    """Which shelves are rented, free or overdue on one day."""
    when = parse_date(on, "report date") if on else date.today()
    shelves = []
    for shelf in list_shelves(store):
        rental = store.one(
            "SELECT r.id FROM shelf_rentals r WHERE r.shelf_id = ?"
            " AND r.status = 'active' AND r.starts_on <= ? AND ? < r.ends_on"
            " ORDER BY r.starts_on LIMIT 1",
            (shelf["id"], when.isoformat(), when.isoformat()),
        )
        overdue = store.one(
            "SELECT r.id FROM shelf_rentals r WHERE r.shelf_id = ?"
            " AND r.status = 'active' AND r.ends_on <= ?"
            " ORDER BY r.ends_on LIMIT 1",
            (shelf["id"], when.isoformat()),
        )
        entry: dict[str, Any] = {
            "shelf_code": shelf["code"],
            "location": shelf["location"],
            "size": shelf["size"],
            "status": shelf["status"],
            "capacity_pieces": int(shelf["capacity_pieces"]),
            "monthly_rate_cents": int(shelf["monthly_rate_cents"]),
            "rental": get_rental(store, int(rental["id"])) if rental else None,
            "overdue_rental": (
                get_rental(store, int(overdue["id"])) if overdue else None
            ),
        }
        shelves.append(entry)
    rented = sum(1 for entry in shelves if entry["rental"] is not None)
    overdue_count = sum(1 for entry in shelves if entry["overdue_rental"] is not None)
    return {
        "on_date": when.isoformat(),
        "shelves": shelves,
        "rented": rented,
        "free": len(shelves) - rented,
        "overdue": overdue_count,
    }


def expiring_rentals(
    store: Store, *, on: str | date | None = None, within_days: int = 14
) -> list[dict[str, Any]]:
    """Live rentals ending soon (or already overdue) with ware counts."""
    when = parse_date(on, "report date") if on else date.today()
    if within_days < 0:
        raise ValidationError("within days must not be negative")
    horizon = when + timedelta(days=within_days)
    report = []
    for rental in list_rentals(store, status="active"):
        ends = parse_date(str(rental["ends_on"]))
        if ends <= horizon:
            report.append(
                {
                    **rental,
                    "days_left": (ends - when).days,
                    "overdue": ends <= when,
                }
            )
    return sorted(report, key=lambda row: str(row["ends_on"]))


def member_shelf_summary(
    store: Store, member_ref: str | int, *, on: str | date | None = None
) -> dict[str, Any]:
    """One member's live shelves, stored ware and rental fees."""
    when = parse_date(on, "report date") if on else date.today()
    member = members.get_member(store, member_ref)
    live = [
        rental
        for rental in list_rentals(store, member_ref=str(member["id"]))
        if rental["status"] == "active" and parse_date(str(rental["starts_on"])) <= when
    ]
    return {
        "member_code": member["code"],
        "on_date": when.isoformat(),
        "rentals": live,
        "shelf_count": len(live),
        "stored_pieces": sum(int(r["stored_count"]) for r in live),
        "fee_cents": sum(int(r["fee_cents"]) for r in live),
        "overdue": sum(1 for r in live if parse_date(str(r["ends_on"])) <= when),
    }
