"""The firing queue: fair access to kiln shelf space.

Shelf space is the studio's scarcest resource, and a whiteboard list
rewards whoever shouts loudest. The queue makes the order explicit
and defensible:

- A piece joins the queue for one firing kind (bisque, glaze, ...)
  only while it is actually in a loadable lifecycle stage for that
  kind, only by its owner, only once at a time, and never while it
  already sits in an open load. Bisque ware may queue while still
  drying; its ready date travels with the entry and promotion
  respects it.
- Priority is a published score, not a favour: membership tier
  (by plan price), member kind, days waited (capped, so a queue
  cannot be gamed by joining early for ware that does not exist),
  and a paid rush boost invoiced exactly once. Ties break by
  arrival. Position and an estimated wait derive from the score
  order, the footprints ahead of the piece, and the usable shelf
  area of kilns that are actually able to fire (a kiln blocked by
  element health contributes no capacity).
- Promotion packs a planned load from the head of its kind's queue:
  each entry is tried against the load's real packing rules (stage,
  drying, cone, shelf area) shelf by shelf; ware that cannot go in
  this load is skipped with its reason recorded, never silently
  dropped, and ware behind it still gets its chance. A single
  head-of-queue offer can instead be made with a two-day deadline;
  confirming packs the piece, letting it lapse returns the entry to
  the queue with a missed-offer strike, and three strikes drop it.
- Entries expire after thirty days unless promoted, so the queue
  never fills with ware whose makers have moved on; the sweep also
  lapses stale offers. Every move is an event on the entry.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from typing import Any

from . import billing, elements, kilns, loads, members, pieces
from .errors import (
    ConflictError,
    KilnlyError,
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .store import Store, grouped_rows, lookup_code_or_id, rows_by_id
from .values import now_iso, parse_date, require_choice, require_code

KINDS = tuple(loads.LOADABLE_STATUSES)
STATUSES = ("waiting", "offered", "loaded", "cancelled", "expired")
LIVE_STATUSES = ("waiting", "offered")
QUEUE_VALID_DAYS = 30
OFFER_DAYS = 2
MAX_MISSED_OFFERS = 3
WAIT_POINTS_CAP = 30
RUSH_POINTS = 25
DAYS_PER_CYCLE = 3
KIND_POINTS = {"teacher": 10, "member": 5, "student": 2, "guest": 0}
# (monthly plan cents at least, priority points), highest first.
TIER_POINTS = ((12000, 30), (6000, 20), (2500, 10))


def _event(store: Store, entry_id: int, kind: str, on: date, detail: str = "") -> None:
    store.conn.execute(
        "INSERT INTO queue_events (entry_id, kind, on_date, detail, created_at)"
        " VALUES (?, ?, ?, ?, ?)",
        (entry_id, kind, on.isoformat(), detail, now_iso()),
    )


def _live_memberships_by_member(
    store: Store, ids: list[int]
) -> dict[int, dict[str, Any]]:
    """Live membership (with plan fields) for many members, batched.

    Mirrors memberships.live_membership: the member's membership whose
    status is not 'ended', decorated with its plan code and price.
    """
    unique = sorted(set(ids))
    if not unique:
        return {}
    marks = ", ".join("?" for _ in unique)
    rows = store.all(
        "SELECT * FROM memberships"  # noqa: S608
        f" WHERE member_id IN ({marks}) AND status != 'ended' ORDER BY id",
        tuple(unique),
    )
    first: dict[int, dict[str, Any]] = {}
    for row in rows:
        first.setdefault(int(row["member_id"]), row)
    plans = rows_by_id(
        store, "membership_plans", [int(row["plan_id"]) for row in first.values()]
    )
    live: dict[int, dict[str, Any]] = {}
    for member_id, row in first.items():
        plan = plans.get(int(row["plan_id"]))
        if plan is None:
            raise NotFoundError(f"membership plan not found: {row['plan_id']}")
        live[member_id] = {
            **row,
            "plan_code": plan["code"],
            "monthly_cents": plan["monthly_cents"],
        }
    return live


def _priority_points(
    entry: dict[str, Any],
    member: dict[str, Any],
    live: dict[str, Any] | None,
    on: date,
) -> dict[str, Any]:
    kind_points = KIND_POINTS.get(str(member["kind"]), 0)
    tier_points = 0
    plan_code = ""
    if live is not None and live["status"] == "active":
        plan_code = str(live["plan_code"])
        for threshold, points in TIER_POINTS:
            if int(live["monthly_cents"]) >= threshold:
                tier_points = points
                break
    waited = max(0, (on - parse_date(str(entry["queued_on"]))).days)
    wait_points = min(waited, WAIT_POINTS_CAP)
    rush_points = RUSH_POINTS if entry["rush"] else 0
    return {
        "kind_points": kind_points,
        "tier_points": tier_points,
        "plan_code": plan_code,
        "wait_days": waited,
        "wait_points": wait_points,
        "rush_points": rush_points,
        "total": kind_points + tier_points + wait_points + rush_points,
    }


def priority_points(store: Store, entry: dict[str, Any], on: date) -> dict[str, Any]:
    """The published score breakdown for one entry on a given day."""
    member = members.get_member(store, int(entry["member_id"]))
    live = _live_memberships_by_member(store, [int(entry["member_id"])]).get(
        int(entry["member_id"])
    )
    return _priority_points(entry, member, live, on)


def _bisque_ready_on(piece: dict[str, Any]) -> str | None:
    """Same ready-date rule pieces.get_piece applies to a drying piece."""
    if piece["status"] == "drying" and piece["drying_since"]:
        since = parse_date(str(piece["drying_since"]))
        return (
            since
            + timedelta(days=pieces.drying_days_required(int(piece["thickness_mm"])))
        ).isoformat()
    return None


def _decorate(
    row: dict[str, Any],
    piece: dict[str, Any] | None,
    member: dict[str, Any] | None,
    live: dict[str, Any] | None,
    events: list[dict[str, Any]],
    on: date | None = None,
) -> dict[str, Any]:
    when = on or date.today()
    if piece is None:
        raise NotFoundError(f"piece not found: {row['piece_id']}")
    if member is None:
        raise NotFoundError(f"member not found: {row['member_id']}")
    return {
        **row,
        "piece_code": piece["code"],
        "piece_status": piece["status"],
        "member_code": member["code"],
        "footprint_mm2": loads.footprint_mm2(int(piece["diameter_mm"])),
        "bisque_ready_on": _bisque_ready_on(piece),
        "priority": _priority_points(row, member, live, when),
        "events": events,
    }


def _decorate_entries(
    store: Store, rows: list[dict[str, Any]], on: date | None = None
) -> list[dict[str, Any]]:
    """Decorate entries with batched piece/member/membership/event lookups."""
    piece_rows = rows_by_id(store, "pieces", [int(row["piece_id"]) for row in rows])
    member_rows = rows_by_id(store, "members", [int(row["member_id"]) for row in rows])
    live = _live_memberships_by_member(store, [int(row["member_id"]) for row in rows])
    events = grouped_rows(
        store,
        "queue_events",
        "entry_id",
        [int(row["id"]) for row in rows],
        frozenset({"entry_id"}),
    )
    return [
        _decorate(
            row,
            piece_rows.get(int(row["piece_id"])),
            member_rows.get(int(row["member_id"])),
            live.get(int(row["member_id"])),
            events.get(int(row["id"]), []),
            on,
        )
        for row in rows
    ]


def get_entry(
    store: Store, ref: str | int, *, on: str | date | None = None
) -> dict[str, Any]:
    row = lookup_code_or_id(store, "queue_entries", ref)
    if row is None:
        raise NotFoundError(f"queue entry not found: {ref}")
    when = parse_date(on, "report date") if on else None
    return _decorate_entries(store, [row], when)[0]


def _ordered(store: Store, kind: str, on: date) -> list[dict[str, Any]]:
    rows = store.all(
        "SELECT * FROM queue_entries WHERE kind = ?"
        " AND status IN ('waiting', 'offered') ORDER BY queued_on, id",
        (kind,),
    )
    entries = _decorate_entries(store, rows, on)
    entries.sort(
        key=lambda e: (
            -int(e["priority"]["total"]),
            str(e["queued_on"]),
            int(e["id"]),
        )
    )
    for position, entry in enumerate(entries, start=1):
        entry["position"] = position
    return entries


def join_queue(
    store: Store,
    actor: str,
    *,
    code: str,
    piece_ref: str | int,
    kind: str,
    on: str | date | None = None,
    valid_days: int = QUEUE_VALID_DAYS,
) -> dict[str, Any]:
    code = require_code(code, "queue entry code")
    kind = require_choice(kind, KINDS, "firing kind")
    if not 1 <= valid_days <= 90:
        raise ValidationError("queue validity must be 1-90 days")
    when = parse_date(on, "queue date") if on else date.today()
    try:
        with store.write(actor, "queue.join", "queue_entry", detail={"code": code}):
            piece = pieces.get_piece(store, piece_ref)
            owner = members.require_active(store, int(piece["member_id"]))
            loadable = loads.LOADABLE_STATUSES[kind]
            if piece["status"] not in loadable:
                raise TransitionError(
                    f"piece {piece['code']} is {piece['status']}; the"
                    f" {kind} queue takes {' or '.join(loadable)} ware"
                )
            live = store.one(
                "SELECT code FROM queue_entries WHERE piece_id = ?"
                " AND status IN ('waiting', 'offered')",
                (piece["id"],),
            )
            if live is not None:
                raise ConflictError(
                    f"piece {piece['code']} is already queued as {live['code']}"
                )
            packed = store.one(
                "SELECT l.code AS code FROM load_items li"
                " JOIN loads l ON l.id = li.load_id"
                " WHERE li.piece_id = ? AND l.status IN ('planned', 'ready')",
                (piece["id"],),
            )
            if packed is not None:
                raise ConflictError(
                    f"piece {piece['code']} is already packed in open"
                    f" load {packed['code']}"
                )
            cursor = store.conn.execute(
                "INSERT INTO queue_entries (code, piece_id, member_id,"
                " kind, status, queued_on, expires_on, created_at)"
                " VALUES (?, ?, ?, ?, 'waiting', ?, ?, ?)",
                (
                    code,
                    piece["id"],
                    owner["id"],
                    kind,
                    when.isoformat(),
                    (when + timedelta(days=valid_days)).isoformat(),
                    now_iso(),
                ),
            )
            entry_id = int(cursor.lastrowid or 0)
            _event(store, entry_id, "joined", when, f"{kind} queue")
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"queue entry code already exists: {code}"
        ) from exc
    return get_entry(store, entry_id, on=when)


def list_entries(
    store: Store,
    *,
    kind: str = "",
    status: str = "",
    member_ref: str = "",
    on: str | date | None = None,
) -> list[dict[str, Any]]:
    when = parse_date(on, "report date") if on else date.today()
    if kind and not status and not member_ref:
        return _ordered(store, require_choice(kind, KINDS, "firing kind"), when)
    clauses: list[str] = []
    params: list[Any] = []
    if kind:
        clauses.append("kind = ?")
        params.append(require_choice(kind, KINDS, "firing kind"))
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, STATUSES, "queue status"))
    if member_ref:
        clauses.append("member_id = ?")
        params.append(members.get_member(store, member_ref)["id"])
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM queue_entries{where} ORDER BY queued_on, id",  # noqa: S608
        tuple(params),
    )
    return _decorate_entries(store, rows, when)


def _capacity_mm2(store: Store) -> int:
    """Usable shelf area per firing cycle across fireable kilns."""
    total = 0
    for kiln in kilns.list_kilns(store, status="active"):
        if elements.blocking_zones(store, int(kiln["id"])):
            continue
        total += int(
            kilns.shelf_area_mm2(kiln)
            * loads.USABLE_SHELF_FRACTION
            * int(kiln["shelf_count"])
        )
    return total


def estimate_wait(
    store: Store, ref: str | int, *, on: str | date | None = None
) -> dict[str, Any]:
    """Position and estimated wait from footprints ahead and capacity."""
    when = parse_date(on, "report date") if on else date.today()
    entry = get_entry(store, ref, on=when)
    if entry["status"] not in LIVE_STATUSES:
        raise TransitionError(
            f"entry {entry['code']} is {entry['status']}; no wait to estimate"
        )
    ordered = _ordered(store, str(entry["kind"]), when)
    ahead = [
        e
        for e in ordered
        if int(e["position"])
        < int(next(o["position"] for o in ordered if o["id"] == entry["id"]))
    ]
    footprint_ahead = sum(int(e["footprint_mm2"]) for e in ahead)
    capacity = _capacity_mm2(store)
    if capacity > 0:
        cycles = max(
            1,
            -(-(footprint_ahead + int(entry["footprint_mm2"])) // capacity),
        )
        estimated_days: int | None = cycles * DAYS_PER_CYCLE
    else:
        cycles = 0
        estimated_days = None
    return {
        "entry_code": entry["code"],
        "kind": entry["kind"],
        "position": next(int(o["position"]) for o in ordered if o["id"] == entry["id"]),
        "queue_length": len(ordered),
        "pieces_ahead": len(ahead),
        "footprint_ahead_mm2": footprint_ahead,
        "capacity_mm2_per_cycle": capacity,
        "estimated_cycles": cycles,
        "estimated_days": estimated_days,
        "priority": entry["priority"],
        "expires_on": entry["expires_on"],
    }


def boost_entry(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    fee_cents: int,
    on: str | date | None = None,
) -> dict[str, Any]:
    """Paid rush boost, invoiced to the owner exactly once."""
    if fee_cents <= 0:
        raise ValidationError("rush fee must be positive")
    when = parse_date(on, "boost date") if on else date.today()
    with store.write(actor, "queue.boost", "queue_entry"):
        entry = get_entry(store, ref, on=when)
        if entry["status"] not in LIVE_STATUSES:
            raise TransitionError(f"cannot boost a {entry['status']} queue entry")
        if entry["rush"]:
            raise ConflictError(f"entry {entry['code']} is already rushed")
        invoice = billing.create_invoice(
            store, actor, member_ref=int(entry["member_id"])
        )
        billing.add_line(
            store,
            actor,
            invoice_id=int(invoice["id"]),
            description=(
                f"Rush boost for {entry['kind']} queue entry"
                f" {entry['code']} (piece {entry['piece_code']})"
            ),
            amount_cents=fee_cents,
            source_type="queue_rush",
            source_id=int(entry["id"]),
        )
        billing.issue_invoice(store, actor, int(invoice["id"]), issued_on=when)
        store.conn.execute(
            "UPDATE queue_entries SET rush = 1, rush_fee_cents = ?" " WHERE id = ?",
            (fee_cents, entry["id"]),
        )
        _event(store, int(entry["id"]), "boosted", when, f"fee {fee_cents} cents")
    result = get_entry(store, int(entry["id"]), on=when)
    result["invoice_id"] = int(invoice["id"])
    return result


def cancel_entry(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    on: str | date | None = None,
    reason: str = "",
) -> dict[str, Any]:
    when = parse_date(on, "cancel date") if on else date.today()
    with store.write(actor, "queue.cancel", "queue_entry"):
        entry = get_entry(store, ref, on=when)
        if entry["status"] not in LIVE_STATUSES:
            raise TransitionError(f"cannot cancel a {entry['status']} queue entry")
        store.conn.execute(
            "UPDATE queue_entries SET status = 'cancelled',"
            " closed_on = ? WHERE id = ?",
            (when.isoformat(), entry["id"]),
        )
        _event(store, int(entry["id"]), "cancelled", when, reason.strip())
    return get_entry(store, int(entry["id"]), on=when)


def _pack_entry(
    store: Store,
    actor: str,
    entry: dict[str, Any],
    load: dict[str, Any],
    when: date,
) -> int:
    """Try each shelf; return the shelf used or raise the last refusal."""
    kiln = kilns.get_kiln(store, int(load["kiln_id"]))
    last_error: KilnlyError | None = None
    for shelf_no in range(1, int(kiln["shelf_count"]) + 1):
        try:
            loads.add_piece(
                store,
                actor,
                int(load["id"]),
                piece_ref=int(entry["piece_id"]),
                shelf_no=shelf_no,
                on=when,
            )
            return shelf_no
        except KilnlyError as exc:
            last_error = exc
            # Only a full shelf is worth trying the next shelf for;
            # stage/cone/drying refusals are the same on every shelf.
            if "is full" not in exc.message:
                raise
    if last_error is None:  # pragma: no cover - kilns have shelves
        raise TransitionError("load has no shelves to pack")
    raise last_error


def promote_into_load(
    store: Store,
    actor: str,
    load_ref: str | int,
    *,
    on: str | date | None = None,
    limit: int = 0,
) -> dict[str, Any]:
    """Pack a planned load from its kind's queue, in priority order."""
    if limit < 0:
        raise ValidationError("promotion limit must not be negative")
    when = parse_date(on, "promotion date") if on else date.today()
    promoted: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    with store.write(actor, "queue.promote", "queue_entry"):
        load = loads.get_load(store, load_ref)
        if load["status"] != "planned":
            raise TransitionError(
                f"load {load['code']} is {load['status']}; only a planned"
                " load can be packed from the queue"
            )
        ordered = [
            e
            for e in _ordered(store, str(load["schedule_kind"]), when)
            if e["status"] == "waiting"
        ]
        for entry in ordered:
            if limit and len(promoted) >= limit:
                break
            try:
                shelf_no = _pack_entry(store, actor, entry, load, when)
            except KilnlyError as exc:
                skipped.append({"entry_code": entry["code"], "reason": exc.message})
                _event(
                    store,
                    int(entry["id"]),
                    "skipped",
                    when,
                    f"load {load['code']}: {exc.message}",
                )
                continue
            store.conn.execute(
                "UPDATE queue_entries SET status = 'loaded',"
                " loaded_load_id = ?, closed_on = ? WHERE id = ?",
                (load["id"], when.isoformat(), entry["id"]),
            )
            _event(
                store,
                int(entry["id"]),
                "promoted",
                when,
                f"load {load['code']} shelf {shelf_no}",
            )
            promoted.append(
                {
                    "entry_code": entry["code"],
                    "piece_code": entry["piece_code"],
                    "shelf_no": shelf_no,
                }
            )
    return {
        "load_code": load["code"],
        "kind": load["schedule_kind"],
        "promoted": promoted,
        "skipped": skipped,
        "remaining_waiting": len(
            [
                e
                for e in _ordered(store, str(load["schedule_kind"]), when)
                if e["status"] == "waiting"
            ]
        ),
    }


def offer_entry(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    load_ref: str | int,
    on: str | date | None = None,
) -> dict[str, Any]:
    """Offer a load slot to the head of the queue, with a deadline."""
    when = parse_date(on, "offer date") if on else date.today()
    with store.write(actor, "queue.offer", "queue_entry"):
        entry = get_entry(store, ref, on=when)
        if entry["status"] != "waiting":
            raise TransitionError(f"cannot offer a {entry['status']} queue entry")
        load = loads.get_load(store, load_ref)
        if load["status"] != "planned":
            raise TransitionError(f"load {load['code']} is {load['status']}")
        if load["schedule_kind"] != entry["kind"]:
            raise ConflictError(
                f"load {load['code']} is a {load['schedule_kind']} load;"
                f" entry {entry['code']} queued for {entry['kind']}"
            )
        ordered = _ordered(store, str(entry["kind"]), when)
        head = next((e for e in ordered if e["status"] == "waiting"), None)
        if head is None or int(head["id"]) != int(entry["id"]):
            raise ConflictError(
                f"entry {entry['code']} is not head of the {entry['kind']}"
                f" queue ({head['code'] if head else 'nobody'} is);"
                " offers go in priority order"
            )
        deadline = when + timedelta(days=OFFER_DAYS)
        store.conn.execute(
            "UPDATE queue_entries SET status = 'offered',"
            " offered_load_id = ?, offer_deadline = ? WHERE id = ?",
            (load["id"], deadline.isoformat(), entry["id"]),
        )
        _event(
            store,
            int(entry["id"]),
            "offered",
            when,
            f"load {load['code']}, confirm by {deadline.isoformat()}",
        )
    return get_entry(store, int(entry["id"]), on=when)


def confirm_offer(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    on: str | date | None = None,
) -> dict[str, Any]:
    """Confirm an offer: pack the piece into the offered load."""
    when = parse_date(on, "confirm date") if on else date.today()
    with store.write(actor, "queue.confirm", "queue_entry"):
        entry = get_entry(store, ref, on=when)
        if entry["status"] != "offered":
            raise TransitionError(
                f"entry {entry['code']} is {entry['status']}; no offer to confirm"
            )
        if when > parse_date(str(entry["offer_deadline"])):
            raise TransitionError(
                f"offer for {entry['code']} lapsed on"
                f" {entry['offer_deadline']}; run the sweep to requeue it"
            )
        load = loads.get_load(store, int(entry["offered_load_id"]))
        shelf_no = _pack_entry(store, actor, entry, load, when)
        store.conn.execute(
            "UPDATE queue_entries SET status = 'loaded',"
            " loaded_load_id = ?, closed_on = ? WHERE id = ?",
            (load["id"], when.isoformat(), entry["id"]),
        )
        _event(
            store,
            int(entry["id"]),
            "confirmed",
            when,
            f"load {load['code']} shelf {shelf_no}",
        )
    result = get_entry(store, int(entry["id"]), on=when)
    result["shelf_no"] = shelf_no
    return result


def sweep_queue(
    store: Store, actor: str, *, on: str | date | None = None
) -> dict[str, Any]:
    """Lapse stale offers (with strikes) and expire old entries."""
    when = parse_date(on, "sweep date") if on else date.today()
    requeued: list[str] = []
    dropped: list[str] = []
    expired: list[str] = []
    with store.write(actor, "queue.sweep", "queue_entry"):
        rows = store.all(
            "SELECT * FROM queue_entries"
            " WHERE status IN ('waiting', 'offered') ORDER BY id"
        )
        for row in rows:
            if row["status"] == "offered" and when > parse_date(
                str(row["offer_deadline"])
            ):
                missed = int(row["offers_missed"]) + 1
                if missed >= MAX_MISSED_OFFERS:
                    store.conn.execute(
                        "UPDATE queue_entries SET status = 'expired',"
                        " offers_missed = ?, closed_on = ? WHERE id = ?",
                        (missed, when.isoformat(), row["id"]),
                    )
                    _event(
                        store,
                        int(row["id"]),
                        "dropped",
                        when,
                        f"{missed} missed offers",
                    )
                    dropped.append(str(row["code"]))
                else:
                    store.conn.execute(
                        "UPDATE queue_entries SET status = 'waiting',"
                        " offers_missed = ?, offered_load_id = NULL,"
                        " offer_deadline = NULL WHERE id = ?",
                        (missed, row["id"]),
                    )
                    _event(
                        store,
                        int(row["id"]),
                        "offer_lapsed",
                        when,
                        f"missed offer {missed} of {MAX_MISSED_OFFERS}",
                    )
                    requeued.append(str(row["code"]))
            elif when > parse_date(str(row["expires_on"])):
                store.conn.execute(
                    "UPDATE queue_entries SET status = 'expired',"
                    " closed_on = ? WHERE id = ?",
                    (when.isoformat(), row["id"]),
                )
                _event(store, int(row["id"]), "expired", when, "queue validity ended")
                expired.append(str(row["code"]))
    return {
        "on": when.isoformat(),
        "requeued": requeued,
        "dropped": dropped,
        "expired": expired,
    }


def queue_summary(store: Store, *, on: str | date | None = None) -> dict[str, Any]:
    when = parse_date(on, "report date") if on else date.today()
    rows = store.all("SELECT * FROM queue_entries ORDER BY id")
    by_status: dict[str, int] = {}
    by_kind: dict[str, int] = {}
    stale: list[str] = []
    for row in rows:
        by_status[str(row["status"])] = by_status.get(str(row["status"]), 0) + 1
        if row["status"] in LIVE_STATUSES:
            by_kind[str(row["kind"])] = by_kind.get(str(row["kind"]), 0) + 1
            if (when - parse_date(str(row["queued_on"]))).days > 14:
                stale.append(str(row["code"]))
    return {
        "entries": len(rows),
        "by_status": by_status,
        "live_by_kind": by_kind,
        "stale_waiting": stale,
        "rush_fees_cents": sum(int(r["rush_fee_cents"]) for r in rows),
        "capacity_mm2_per_cycle": _capacity_mm2(store),
    }
