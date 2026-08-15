"""Firing damage claims: when the kiln eats somebody's work.

Ware breaks in kilns. Sometimes the studio is at fault (a shelf
collapsed, the firing overfired, a load was packed wrong),
sometimes the maker is (walls too thick to dry, a glaze known to
crawl), and often nobody can say for certain. A claim makes the
decision explicit instead of a corridor argument:

- A claim attaches to a piece that is actually broken, or to a
  major/ruined firing fault recorded against it, and may name
  the firing it happened in — which is checked: the piece must
  really have been in that firing's load, and a named fault
  must really belong to that piece and firing.
- Claims are filed inside thirty days of the firing finishing
  (or of the piece breaking), one live claim per piece, with a
  declared value that defaults to the piece's shelf price.
- Assessment caps at the declared value. The payout share
  follows the cause: studio and kiln faults pay in full,
  glaze and unknown causes are shared fifty-fifty, and a
  member's own fault pays nothing — approving one is refused,
  so the denial is recorded as a denial, not a zero payout.
  A deductible (ten percent by default, capped) comes off the
  studio's share, reported rather than hidden.
- Settlement is studio credit (a gift card issued to the
  member, never invoiced) or recorded cash. Settling twice is
  impossible: the status machine and the card code derived
  from the claim code both refuse it.
- Reports show open exposure (declared value still undecided),
  payout by cause, and claims ageing past the decision target.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from typing import Any

from . import giftcards, members, pieces
from .errors import (
    ConflictError,
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .store import Store, grouped_rows, lookup_code_or_id, rows_by_id
from .values import (
    now_iso,
    parse_date,
    parse_tenths,
    require_choice,
    require_code,
    require_text,
)

CAUSES = ("studio_fault", "kiln_fault", "glaze_fault", "member_fault", "unknown")
# Percent of the assessed value the studio carries, by cause.
CAUSE_SHARE_TENTHS = {
    "studio_fault": 1000,
    "kiln_fault": 1000,
    "glaze_fault": 500,
    "member_fault": 0,
    "unknown": 500,
}
STATUSES = ("filed", "under_review", "approved", "denied", "settled", "withdrawn")
LIVE_STATUSES = ("filed", "under_review", "approved")
SETTLEMENTS = ("credit", "cash")
CLAIM_WINDOW_DAYS = 30
DECISION_TARGET_DAYS = 14
MAX_DEDUCTIBLE_TENTHS = 250  # 25.0% at most


def payout_for(
    assessed_cents: int, cause: str, deductible_tenths: int
) -> dict[str, int]:
    """Studio share minus deductible, exact cents, deductible rounded up."""
    share = assessed_cents * CAUSE_SHARE_TENTHS[cause] // 1000
    deductible = -(-share * deductible_tenths // 1000)
    return {
        "share_cents": share,
        "deductible_cents": deductible,
        "payout_cents": share - deductible,
    }


def _decorate_claim(
    row: dict[str, Any],
    piece: dict[str, Any],
    member_code: Any,
    firing_code: Any,
    events: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        **row,
        "piece_code": piece["code"],
        "piece_status": piece["status"],
        "member_code": member_code,
        "firing_code": firing_code,
        "events": events,
    }


def _decorate_claims(store: Store, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Decorate many claims with batch lookups, not one round-trip each."""
    piece_rows = rows_by_id(store, "pieces", [int(row["piece_id"]) for row in rows])
    member_rows = rows_by_id(store, "members", [int(row["member_id"]) for row in rows])
    firing_rows = rows_by_id(
        store,
        "firings",
        [int(row["firing_id"]) for row in rows if row["firing_id"] is not None],
    )
    events = grouped_rows(
        store,
        "claim_events",
        "claim_id",
        [int(row["id"]) for row in rows],
        frozenset({"claim_id"}),
    )
    decorated = []
    for row in rows:
        firing = (
            firing_rows.get(int(row["firing_id"]))
            if row["firing_id"] is not None
            else None
        )
        decorated.append(
            _decorate_claim(
                row,
                piece_rows[int(row["piece_id"])],
                member_rows[int(row["member_id"])]["code"],
                firing["code"] if firing else None,
                events[int(row["id"])],
            )
        )
    return decorated


def get_claim(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "damage_claims", ref)
    if row is None:
        raise NotFoundError(f"damage claim not found: {ref}")
    return _decorate_claims(store, [row])[0]


def list_claims(
    store: Store, *, status: str = "", member_ref: str = "", cause: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, STATUSES, "claim status"))
    if cause:
        clauses.append("cause = ?")
        params.append(require_choice(cause, CAUSES, "claim cause"))
    if member_ref:
        clauses.append("member_id = ?")
        params.append(int(members.get_member(store, member_ref)["id"]))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM damage_claims{where} ORDER BY filed_on, id",  # noqa: S608
        tuple(params),
    )
    return _decorate_claims(store, rows)


def _event(store: Store, claim_id: int, kind: str, note: str, on: date) -> None:
    store.conn.execute(
        "INSERT INTO claim_events (claim_id, kind, note, recorded_on,"
        " created_at) VALUES (?, ?, ?, ?, ?)",
        (claim_id, kind, note.strip(), on.isoformat(), now_iso()),
    )


def file_claim(
    store: Store,
    actor: str,
    *,
    code: str,
    piece_ref: str | int,
    cause: str = "unknown",
    firing_ref: str | int = "",
    fault_id: int = 0,
    declared_cents: int = 0,
    description: str = "",
    on: str | date | None = None,
) -> dict[str, Any]:
    code = require_code(code, "claim code")
    cause = require_choice(cause, CAUSES, "claim cause")
    description = require_text(description, "description")
    filed = parse_date(on, "filed date") if on else date.today()
    try:
        with store.write(actor, "claim.file", "damage_claim", detail={"code": code}):
            piece = pieces.get_piece(store, piece_ref)
            firing_id: int | None = None
            anchor: date | None = None
            if firing_ref != "":
                firing = lookup_code_or_id(store, "firings", firing_ref)
                if firing is None:
                    raise NotFoundError(f"firing not found: {firing_ref}")
                in_load = store.one(
                    "SELECT id FROM load_items WHERE load_id = ?" " AND piece_id = ?",
                    (firing["load_id"], piece["id"]),
                )
                if in_load is None:
                    raise ConflictError(
                        f"piece {piece['code']} was not in firing"
                        f" {firing['code']}'s load"
                    )
                firing_id = int(firing["id"])
                if firing["finished_on"]:
                    anchor = parse_date(str(firing["finished_on"]))
            fault_row = None
            if fault_id:
                fault_row = store.one(
                    "SELECT * FROM firing_faults WHERE id = ?", (fault_id,)
                )
                if fault_row is None:
                    raise NotFoundError(f"firing fault not found: {fault_id}")
                if int(fault_row["piece_id"] or 0) != int(piece["id"]):
                    raise ConflictError(
                        f"fault #{fault_id} is not recorded against"
                        f" piece {piece['code']}"
                    )
                if firing_id is not None and int(fault_row["firing_id"]) != firing_id:
                    raise ConflictError(
                        f"fault #{fault_id} belongs to a different firing"
                    )
                firing_id = int(fault_row["firing_id"])
            damaged = piece["status"] == "broken" or (
                fault_row is not None and fault_row["severity"] in ("major", "ruined")
            )
            if not damaged:
                raise TransitionError(
                    f"piece {piece['code']} is {piece['status']}; a claim"
                    " needs a broken piece or a major/ruined fault"
                    " recorded against it"
                )
            if anchor is None:
                broken = store.one(
                    "SELECT MAX(on_date) AS d FROM piece_events"
                    " WHERE piece_id = ? AND to_status = 'broken'",
                    (piece["id"],),
                )
                if broken is not None and broken["d"]:
                    anchor = parse_date(str(broken["d"]))
            if anchor is not None and filed > anchor + timedelta(
                days=CLAIM_WINDOW_DAYS
            ):
                raise TransitionError(
                    f"claims close {CLAIM_WINDOW_DAYS} days after the"
                    f" damage ({anchor.isoformat()}); filed"
                    f" {filed.isoformat()} is too late"
                )
            if anchor is not None and filed < anchor:
                raise ValidationError("claim filed before the damage")
            live = store.one(
                "SELECT code FROM damage_claims WHERE piece_id = ?"
                " AND status IN ('filed', 'under_review', 'approved')",
                (piece["id"],),
            )
            if live is not None:
                raise ConflictError(
                    f"piece {piece['code']} already has live claim" f" {live['code']}"
                )
            declared = declared_cents or int(piece["price_cents"])
            if declared <= 0:
                raise ValidationError(
                    "declared value must be positive (the piece has no"
                    " shelf price to default to)"
                )
            cursor = store.conn.execute(
                "INSERT INTO damage_claims (code, piece_id, member_id,"
                " firing_id, fault_id, cause, status, declared_cents,"
                " description, filed_on, created_at) VALUES"
                " (?, ?, ?, ?, ?, ?, 'filed', ?, ?, ?, ?)",
                (
                    code,
                    piece["id"],
                    piece["member_id"],
                    firing_id,
                    fault_id or None,
                    cause,
                    declared,
                    description,
                    filed.isoformat(),
                    now_iso(),
                ),
            )
            claim_id = int(cursor.lastrowid or 0)
            _event(store, claim_id, "filed", description, filed)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(exc, f"claim code already exists: {code}") from exc
    return get_claim(store, claim_id)


def review_claim(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    note: str = "",
    on: str | date | None = None,
) -> dict[str, Any]:
    when = parse_date(on, "date") if on else date.today()
    with store.write(actor, "claim.review", "damage_claim"):
        claim = get_claim(store, ref)
        if claim["status"] != "filed":
            raise TransitionError(f"cannot review a {claim['status']} claim")
        store.conn.execute(
            "UPDATE damage_claims SET status = 'under_review' WHERE id = ?",
            (claim["id"],),
        )
        _event(store, int(claim["id"]), "under_review", note, when)
    return get_claim(store, int(claim["id"]))


def approve_claim(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    assessed_cents: int = 0,
    deductible: float = 10.0,
    cause: str = "",
    note: str = "",
    on: str | date | None = None,
) -> dict[str, Any]:
    """Assess and approve; the cause may be corrected on evidence."""
    deductible_tenths = parse_tenths(deductible, "deductible percent")
    if not 0 <= deductible_tenths <= MAX_DEDUCTIBLE_TENTHS:
        raise ValidationError("deductible is capped at 25%")
    when = parse_date(on, "decision date") if on else date.today()
    with store.write(actor, "claim.approve", "damage_claim"):
        claim = get_claim(store, ref)
        if claim["status"] not in ("filed", "under_review"):
            raise TransitionError(f"cannot approve a {claim['status']} claim")
        final_cause = (
            require_choice(cause, CAUSES, "claim cause")
            if cause
            else str(claim["cause"])
        )
        if final_cause == "member_fault":
            raise ConflictError(
                "a member-fault claim pays nothing; deny it so the"
                " decision is recorded as a denial"
            )
        assessed = assessed_cents or int(claim["declared_cents"])
        if assessed <= 0 or assessed > int(claim["declared_cents"]):
            raise ValidationError(
                "assessed value must be positive and no more than"
                f" the declared {claim['declared_cents']} cents"
            )
        money = payout_for(assessed, final_cause, deductible_tenths)
        store.conn.execute(
            "UPDATE damage_claims SET status = 'approved', cause = ?,"
            " assessed_cents = ?, deductible_tenths = ?,"
            " payout_cents = ?, decided_on = ?, decision_note = ?"
            " WHERE id = ?",
            (
                final_cause,
                assessed,
                deductible_tenths,
                money["payout_cents"],
                when.isoformat(),
                note.strip(),
                claim["id"],
            ),
        )
        _event(
            store,
            int(claim["id"]),
            "approved",
            f"assessed {assessed} cents, {final_cause},"
            f" payout {money['payout_cents']} cents"
            + (f": {note.strip()}" if note.strip() else ""),
            when,
        )
    return get_claim(store, int(claim["id"]))


def deny_claim(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    reason: str,
    on: str | date | None = None,
) -> dict[str, Any]:
    reason = require_text(reason, "denial reason")
    when = parse_date(on, "decision date") if on else date.today()
    with store.write(actor, "claim.deny", "damage_claim"):
        claim = get_claim(store, ref)
        if claim["status"] not in ("filed", "under_review"):
            raise TransitionError(f"cannot deny a {claim['status']} claim")
        store.conn.execute(
            "UPDATE damage_claims SET status = 'denied', decided_on = ?,"
            " decision_note = ? WHERE id = ?",
            (when.isoformat(), reason, claim["id"]),
        )
        _event(store, int(claim["id"]), "denied", reason, when)
    return get_claim(store, int(claim["id"]))


def withdraw_claim(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    note: str = "",
    on: str | date | None = None,
) -> dict[str, Any]:
    when = parse_date(on, "date") if on else date.today()
    with store.write(actor, "claim.withdraw", "damage_claim"):
        claim = get_claim(store, ref)
        if claim["status"] not in ("filed", "under_review"):
            raise TransitionError(f"cannot withdraw a {claim['status']} claim")
        store.conn.execute(
            "UPDATE damage_claims SET status = 'withdrawn' WHERE id = ?",
            (claim["id"],),
        )
        _event(store, int(claim["id"]), "withdrawn", note, when)
    return get_claim(store, int(claim["id"]))


def settle_claim(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    method: str = "credit",
    on: str | date | None = None,
) -> dict[str, Any]:
    method = require_choice(method, SETTLEMENTS, "settlement method")
    when = parse_date(on, "settlement date") if on else date.today()
    with store.write(actor, "claim.settle", "damage_claim"):
        claim = get_claim(store, ref)
        if claim["status"] != "approved":
            raise TransitionError(
                f"cannot settle a {claim['status']} claim; approve first"
            )
        payout = int(claim["payout_cents"] or 0)
        card_code = ""
        if method == "credit" and payout > 0:
            card_code = f"CLAIM-{claim['code']}"
            giftcards.issue_card(
                store,
                actor,
                code=card_code,
                amount_cents=payout,
                purchaser_ref=int(claim["member_id"]),
                recipient=str(claim["member_code"]),
                issued_on=when,
                invoice_purchaser=False,
            )
        store.conn.execute(
            "UPDATE damage_claims SET status = 'settled',"
            " settlement = ?, settled_on = ?, credit_card_code = ?"
            " WHERE id = ?",
            (method, when.isoformat(), card_code, claim["id"]),
        )
        _event(
            store,
            int(claim["id"]),
            "settled",
            f"{payout} cents by {method}"
            + (f" as card {card_code}" if card_code else ""),
            when,
        )
    return get_claim(store, int(claim["id"]))


def ageing(store: Store, *, on: str | date | None = None) -> list[dict[str, Any]]:
    """Undecided claims past the decision target, oldest first."""
    when = parse_date(on, "report date") if on else date.today()
    rows = []
    for claim in list_claims(store):
        if claim["status"] not in ("filed", "under_review"):
            continue
        age = (when - parse_date(str(claim["filed_on"]))).days
        if age > DECISION_TARGET_DAYS:
            rows.append({**claim, "age_days": age})
    return sorted(rows, key=lambda row: -int(row["age_days"]))


def claim_summary(store: Store, *, on: str | date | None = None) -> dict[str, Any]:
    when = parse_date(on, "report date") if on else date.today()
    claims = list_claims(store)
    by_status: dict[str, int] = {}
    payout_by_cause: dict[str, int] = {}
    open_exposure = 0
    approved_unsettled = 0
    settled_total = 0
    for claim in claims:
        by_status[str(claim["status"])] = by_status.get(str(claim["status"]), 0) + 1
        if claim["status"] in ("filed", "under_review"):
            open_exposure += int(claim["declared_cents"])
        if claim["status"] == "approved":
            approved_unsettled += int(claim["payout_cents"] or 0)
        if claim["status"] == "settled":
            settled_total += int(claim["payout_cents"] or 0)
            cause = str(claim["cause"])
            payout_by_cause[cause] = payout_by_cause.get(cause, 0) + int(
                claim["payout_cents"] or 0
            )
    return {
        "claims": len(claims),
        "by_status": by_status,
        "open_exposure_cents": open_exposure,
        "approved_unsettled_cents": approved_unsettled,
        "settled_cents": settled_total,
        "payout_by_cause": payout_by_cause,
        "ageing": len(ageing(store, on=when)),
    }
