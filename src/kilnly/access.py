"""Studio access fobs: who is in the building, and where.

A shared studio runs on trust plus a door log. Each member holds
at most one live fob, granted per zone: the studio floor, the
glaze room, the kiln room and the chemical store are different
kinds of trust. Two zones carry extra gates beyond the grant
itself — the kiln room needs a live operator certificate (any
fuel; the firing itself checks the specific one), and the
chemical store is never open outside staffed hours, whatever
the fob says.

- Hours are policy, not preference: studio and glaze room
  06:00-22:00, kiln room around the clock for certificate
  holders (wood firings do not keep office hours), chemical
  store 09:00-17:00.
- Every tap is logged, allowed or denied, with the reason.
  A denied tap is evidence, not an error to swallow.
- Anti-passback: a fob already inside a zone cannot tap in
  again, and cannot tap out of a zone it never entered, so the
  occupancy list — who is in the building right now — means
  something when the fire alarm goes.
- A lost fob is killed immediately and its replacement fee
  invoiced once; the deposit invoices once at issue and is
  recorded as refunded or forfeited (with a reason) at return.
- Membership state is checked at the door: a suspended or
  ended member's fob stops working even before anyone collects
  it, and a frozen membership pauses access.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Any

from . import billing, certifications, members, memberships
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

ZONES = ("studio", "glaze_room", "kiln_room", "chemical_store")
# (opens, closes) in minutes from midnight; kiln room is 24h.
ZONE_HOURS = {
    "studio": (6 * 60, 22 * 60),
    "glaze_room": (6 * 60, 22 * 60),
    "kiln_room": (0, 24 * 60),
    "chemical_store": (9 * 60, 17 * 60),
}
STATUSES = ("active", "suspended", "lost", "returned")
OVERSTAY_MINUTES = 12 * 60


def _zones(store: Store, fob_id: int) -> list[str]:
    rows = store.all(
        "SELECT zone FROM fob_zones WHERE fob_id = ? ORDER BY zone",
        (fob_id,),
    )
    return [str(row["zone"]) for row in rows]


def _decorate_fobs(store: Store, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Decorate fobs with member, zones, occupancy and deposit.

    Four batch queries total however many fobs: members by id, zone
    grants, the latest allowed tap per (fob, zone), and deposit
    invoice lines. The per-fob version of this was an N+1 in every
    list view.
    """
    if not rows:
        return []
    fob_ids = [int(row["id"]) for row in rows]
    marks = ", ".join("?" for _ in fob_ids)
    member_rows = rows_by_id(store, "members", [int(row["member_id"]) for row in rows])
    zones: dict[int, list[str]] = {fid: [] for fid in fob_ids}
    for grant in store.all(
        f"SELECT fob_id, zone FROM fob_zones WHERE fob_id IN ({marks})"  # noqa: S608
        " ORDER BY zone",
        tuple(fob_ids),
    ):
        zones[int(grant["fob_id"])].append(str(grant["zone"]))
    inside: dict[int, list[str]] = {fid: [] for fid in fob_ids}
    for tap in store.all(
        "SELECT fob_id, zone, direction FROM access_events"  # noqa: S608
        f" WHERE fob_id IN ({marks}) AND allowed = 1"  # noqa: S608
        " AND id IN (SELECT MAX(id) FROM access_events"
        " WHERE allowed = 1 GROUP BY fob_id, zone)",
        tuple(fob_ids),
    ):
        if tap["direction"] == "in":
            inside[int(tap["fob_id"])].append(str(tap["zone"]))
    deposits: dict[int, dict[str, Any]] = {}
    for line in store.all(
        "SELECT il.source_id AS fob_id, i.id AS invoice_id,"  # noqa: S608
        " i.status AS status FROM invoice_lines il"
        " JOIN invoices i ON i.id = il.invoice_id"
        " WHERE il.source_type = 'access_fob_deposit'"
        f" AND il.source_id IN ({marks})",  # noqa: S608
        tuple(fob_ids),
    ):
        deposits[int(line["fob_id"])] = line
    decorated = []
    for row in rows:
        fid = int(row["id"])
        deposit = deposits.get(fid)
        decorated.append(
            {
                **row,
                "member_code": member_rows[int(row["member_id"])]["code"],
                "zones": zones[fid],
                "inside": [z for z in ZONES if z in inside[fid]],
                "deposit_invoice_id": (int(deposit["invoice_id"]) if deposit else None),
                "deposit_invoice_status": (deposit["status"] if deposit else None),
            }
        )
    return decorated


def get_fob(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "access_fobs", ref)
    if row is None:
        raise NotFoundError(f"access fob not found: {ref}")
    return _decorate_fobs(store, [row])[0]


def list_fobs(
    store: Store, *, status: str = "", member_ref: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, STATUSES, "fob status"))
    if member_ref:
        clauses.append("member_id = ?")
        params.append(int(members.get_member(store, member_ref)["id"]))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM access_fobs{where} ORDER BY issued_on, id",  # noqa: S608
        tuple(params),
    )
    return _decorate_fobs(store, rows)


def inside_zones(store: Store, fob_id: int) -> list[str]:
    """Zones the fob is currently inside, from its latest taps."""
    inside: list[str] = []
    for zone in ZONES:
        row = store.one(
            "SELECT direction FROM access_events WHERE fob_id = ?"
            " AND zone = ? AND allowed = 1 ORDER BY id DESC LIMIT 1",
            (fob_id, zone),
        )
        if row is not None and row["direction"] == "in":
            inside.append(zone)
    return inside


def issue_fob(
    store: Store,
    actor: str,
    *,
    code: str,
    member_ref: str | int,
    zones: list[str] | tuple[str, ...] = ("studio",),
    deposit_cents: int = 0,
    on: str | date | None = None,
    notes: str = "",
) -> dict[str, Any]:
    code = require_code(code, "fob code")
    granted = sorted({require_choice(z, ZONES, "zone") for z in zones})
    if not granted:
        raise ValidationError("a fob needs at least one zone")
    if deposit_cents < 0:
        raise ValidationError("deposit must not be negative")
    issued = parse_date(on, "issue date") if on else date.today()
    try:
        with store.write(actor, "access.issue", "access_fob", detail={"code": code}):
            member = members.require_active(store, member_ref)
            live = store.one(
                "SELECT code FROM access_fobs WHERE member_id = ?"
                " AND status IN ('active', 'suspended')",
                (member["id"],),
            )
            if live is not None:
                raise ConflictError(
                    f"member {member['code']} already holds live fob"
                    f" {live['code']}; one fob per member"
                )
            cursor = store.conn.execute(
                "INSERT INTO access_fobs (code, member_id, status,"
                " deposit_cents, issued_on, notes, created_at)"
                " VALUES (?, ?, 'active', ?, ?, ?, ?)",
                (
                    code,
                    member["id"],
                    deposit_cents,
                    issued.isoformat(),
                    notes.strip(),
                    now_iso(),
                ),
            )
            fob_id = int(cursor.lastrowid or 0)
            for zone in granted:
                store.conn.execute(
                    "INSERT INTO fob_zones (fob_id, zone) VALUES (?, ?)",
                    (fob_id, zone),
                )
            if deposit_cents > 0:
                invoice = billing.create_invoice(
                    store, actor, member_ref=int(member["id"])
                )
                billing.add_line(
                    store,
                    actor,
                    invoice_id=int(invoice["id"]),
                    description=f"Access fob deposit {code}",
                    amount_cents=deposit_cents,
                    source_type="access_fob_deposit",
                    source_id=fob_id,
                )
                billing.issue_invoice(
                    store, actor, int(invoice["id"]), issued_on=issued
                )
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(exc, f"fob code already exists: {code}") from exc
    return get_fob(store, fob_id)


def grant_zone(
    store: Store, actor: str, ref: str | int, *, zone: str
) -> dict[str, Any]:
    zone = require_choice(zone, ZONES, "zone")
    with store.write(actor, "access.grant_zone", "access_fob"):
        fob = get_fob(store, ref)
        if fob["status"] not in ("active", "suspended"):
            raise TransitionError(f"cannot change zones on a {fob['status']} fob")
        if zone in fob["zones"]:
            raise ConflictError(f"fob {fob['code']} already opens {zone}")
        store.conn.execute(
            "INSERT INTO fob_zones (fob_id, zone) VALUES (?, ?)",
            (fob["id"], zone),
        )
    return get_fob(store, int(fob["id"]))


def revoke_zone(
    store: Store, actor: str, ref: str | int, *, zone: str
) -> dict[str, Any]:
    zone = require_choice(zone, ZONES, "zone")
    with store.write(actor, "access.revoke_zone", "access_fob"):
        fob = get_fob(store, ref)
        if zone not in fob["zones"]:
            raise ConflictError(f"fob {fob['code']} does not open {zone}")
        if len(fob["zones"]) == 1:
            raise ValidationError(
                "a fob needs at least one zone; suspend or return it" " instead"
            )
        store.conn.execute(
            "DELETE FROM fob_zones WHERE fob_id = ? AND zone = ?",
            (fob["id"], zone),
        )
    return get_fob(store, int(fob["id"]))


def _door_decision(
    store: Store,
    fob: dict[str, Any],
    *,
    zone: str,
    direction: str,
    when: date,
    minutes: int,
) -> tuple[bool, str]:
    if direction == "out":
        # Leaving is always allowed from a zone you are inside,
        # whatever changed since you entered.
        if zone in fob["inside"]:
            return True, ""
        return False, f"fob is not inside {zone}"
    member = members.get_member(store, int(fob["member_id"]))
    if fob["status"] != "active":
        return False, f"fob is {fob['status']}"
    if member["status"] != "active":
        return False, f"member is {member['status']}"
    membership = memberships.live_membership(store, int(member["id"]))
    if membership is not None and membership["status"] == "frozen":
        return False, "membership is frozen"
    if zone not in fob["zones"]:
        return False, f"fob does not open {zone}"
    opens, closes = ZONE_HOURS[zone]
    if not opens <= minutes < closes:
        return False, (f"{zone} is open {format_time(opens)}-{format_time(closes)}")
    if zone in fob["inside"]:
        return False, f"fob is already inside {zone} (anti-passback)"
    if zone == "kiln_room":
        certs = [
            cert
            for cert in certifications.list_certs(
                store, status="active", member_ref=str(member["id"])
            )
            if parse_date(str(cert["expires_on"])) >= when
            and cert["level"] in ("operator", "instructor")
        ]
        if not certs:
            return False, ("kiln room needs a live operator certificate")
    return True, ""


def tap(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    zone: str,
    direction: str = "in",
    on: str | date | None = None,
    at: str = "",
) -> dict[str, Any]:
    """Record a door tap; denied taps are logged with the reason."""
    zone = require_choice(zone, ZONES, "zone")
    direction = require_choice(direction, ("in", "out"), "direction")
    when = parse_date(on, "tap date") if on else date.today()
    minutes = parse_time(at, "tap time") if at else 12 * 60
    with store.write(actor, "access.tap", "access_fob"):
        fob = get_fob(store, ref)
        allowed, reason = _door_decision(
            store,
            fob,
            zone=zone,
            direction=direction,
            when=when,
            minutes=minutes,
        )
        cursor = store.conn.execute(
            "INSERT INTO access_events (fob_id, zone, direction,"
            " allowed, reason, recorded_on, recorded_minutes,"
            " created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                fob["id"],
                zone,
                direction,
                int(allowed),
                reason,
                when.isoformat(),
                minutes,
                now_iso(),
            ),
        )
        event_id = int(cursor.lastrowid or 0)
    return {
        "event_id": event_id,
        "fob_code": fob["code"],
        "member_code": fob["member_code"],
        "zone": zone,
        "direction": direction,
        "allowed": allowed,
        "reason": reason,
        "on": when.isoformat(),
        "at": format_time(minutes),
        "inside": inside_zones(store, int(fob["id"])),
    }


def _transition(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    to_status: str,
    from_statuses: tuple[str, ...],
    reason: str = "",
    on: str | date | None = None,
) -> dict[str, Any]:
    when = parse_date(on, "date") if on else date.today()
    with store.write(actor, f"access.{to_status}", "access_fob"):
        fob = get_fob(store, ref)
        if fob["status"] not in from_statuses:
            raise TransitionError(f"cannot mark a {fob['status']} fob {to_status}")
        store.conn.execute(
            "UPDATE access_fobs SET status = ?, status_reason = ?,"
            " status_on = ? WHERE id = ?",
            (to_status, reason.strip(), when.isoformat(), fob["id"]),
        )
    return get_fob(store, int(fob["id"]))


def suspend_fob(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    reason: str,
    on: str | date | None = None,
) -> dict[str, Any]:
    return _transition(
        store,
        actor,
        ref,
        to_status="suspended",
        from_statuses=("active",),
        reason=require_text(reason, "reason"),
        on=on,
    )


def reinstate_fob(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    reason: str = "",
    on: str | date | None = None,
) -> dict[str, Any]:
    return _transition(
        store,
        actor,
        ref,
        to_status="active",
        from_statuses=("suspended",),
        reason=reason,
        on=on,
    )


def report_lost(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    replacement_fee_cents: int = 0,
    on: str | date | None = None,
) -> dict[str, Any]:
    """Kill a lost fob at once; replacement fee invoices once."""
    if replacement_fee_cents < 0:
        raise ValidationError("replacement fee must not be negative")
    when = parse_date(on, "date") if on else date.today()
    with store.write(actor, "access.lost", "access_fob"):
        fob = get_fob(store, ref)
        if fob["status"] not in ("active", "suspended"):
            raise TransitionError(f"cannot report a {fob['status']} fob lost")
        store.conn.execute(
            "UPDATE access_fobs SET status = 'lost', status_on = ?" " WHERE id = ?",
            (when.isoformat(), fob["id"]),
        )
        if replacement_fee_cents > 0:
            invoice = billing.create_invoice(
                store, actor, member_ref=int(fob["member_id"])
            )
            billing.add_line(
                store,
                actor,
                invoice_id=int(invoice["id"]),
                description=f"Lost access fob replacement {fob['code']}",
                amount_cents=replacement_fee_cents,
                source_type="access_fob_replacement",
                source_id=int(fob["id"]),
            )
            billing.issue_invoice(store, actor, int(invoice["id"]), issued_on=when)
    return get_fob(store, int(fob["id"]))


def return_fob(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    deposit_refunded: bool = True,
    reason: str = "",
    on: str | date | None = None,
) -> dict[str, Any]:
    when = parse_date(on, "date") if on else date.today()
    with store.write(actor, "access.return", "access_fob"):
        fob = get_fob(store, ref)
        if fob["status"] not in ("active", "suspended"):
            raise TransitionError(f"cannot return a {fob['status']} fob")
        if fob["inside"]:
            raise ConflictError(
                f"fob {fob['code']} is still inside"
                f" {', '.join(fob['inside'])}; tap out first"
            )
        if int(fob["deposit_cents"]) > 0 and not deposit_refunded:
            require_text(reason, "forfeiture reason")
        store.conn.execute(
            "UPDATE access_fobs SET status = 'returned',"
            " deposit_refunded = ?, status_reason = ?, status_on = ?"
            " WHERE id = ?",
            (
                int(deposit_refunded),
                reason.strip(),
                when.isoformat(),
                fob["id"],
            ),
        )
    return get_fob(store, int(fob["id"]))


def occupancy(store: Store) -> list[dict[str, Any]]:
    """Who is inside which zone right now, and since when."""
    rows: list[dict[str, Any]] = []
    for fob in list_fobs(store):
        for zone in fob["inside"]:
            row = store.one(
                "SELECT recorded_on, recorded_minutes FROM access_events"
                " WHERE fob_id = ? AND zone = ? AND allowed = 1"
                " AND direction = 'in' ORDER BY id DESC LIMIT 1",
                (fob["id"], zone),
            )
            rows.append(
                {
                    "fob_code": fob["code"],
                    "member_code": fob["member_code"],
                    "zone": zone,
                    "since_on": row["recorded_on"] if row else None,
                    "since_at": (
                        format_time(int(row["recorded_minutes"])) if row else None
                    ),
                }
            )
    return sorted(rows, key=lambda r: (str(r["zone"]), str(r["member_code"])))


def denied_taps(
    store: Store, *, since: str | date | None = None, limit: int = 50
) -> list[dict[str, Any]]:
    since_iso = parse_date(since, "since date").isoformat() if since else "0000-01-01"
    rows = store.all(
        "SELECT e.*, f.code AS fob_code FROM access_events e"
        " JOIN access_fobs f ON f.id = e.fob_id"
        " WHERE e.allowed = 0 AND e.recorded_on >= ?"
        " ORDER BY e.id DESC LIMIT ?",
        (since_iso, limit),
    )
    return [{**row, "at": format_time(int(row["recorded_minutes"]))} for row in rows]


def access_summary(store: Store) -> dict[str, Any]:
    fobs = list_fobs(store)
    by_status: dict[str, int] = {}
    deposits_held = 0
    for fob in fobs:
        by_status[str(fob["status"])] = by_status.get(str(fob["status"]), 0) + 1
        if fob["status"] in ("active", "suspended"):
            deposits_held += int(fob["deposit_cents"])
    inside = occupancy(store)
    return {
        "fobs": len(fobs),
        "by_status": by_status,
        "deposits_held_cents": deposits_held,
        "inside_now": len(inside),
        "denied_taps": len(denied_taps(store, limit=100000)),
    }
