"""Abandoned ware and lost property: the shelf-clearing process.

Every studio accumulates ware whose makers drift away: greenware
never bisqued, bisque never glazed, finished pots never collected.
Throwing it out on a whim is how studios lose members and, in some
jurisdictions, break bailment law. The process here is deliberately
procedural so the studio can show its working:

- A case opens only on ware that is still physically in the studio
  (thrown through finished; never sold, broken or reclaimed) and
  has genuinely sat idle: the piece's last lifecycle event must be
  at least ``idle_days`` before the case opens. Ware that is packed
  in an open kiln load, out on consignment or waiting in the firing
  queue is not abandoned, it is in use, and cannot be cased. One
  live case per piece.
- The owner is notified in stages: at most three notices, at least
  fourteen days apart, each with its channel recorded. The third
  notice is the final one and pushes the disposal deadline out to
  at least twenty-one days after it, whatever the original grace
  period said.
- The owner can claim the piece back at any point before disposal.
  Storage from the day the case opened is charged at the case's
  daily rate, capped so a forgotten mug never accrues a mortgage,
  and invoiced exactly once; the piece is only released once that
  invoice is paid (or the fee is zero). A claim that is never paid
  can be withdrawn after fourteen days, returning the case to open
  with its notices intact.
- Disposal needs both the deadline passed *and* at least two
  notices sent, and the method must fit the ware: unfired pieces
  are reclaimed into the clay bin, bisque and finished ware can be
  donated, finished ware can go to a studio sale with the proceeds
  recorded as owed to the owner, and anything can be destroyed.
  The piece's lifecycle is closed to match (reclaimed / sold /
  broken) with the case cited in its history. Donated ware keeps
  its finished status but is flagged on the case; it leaves the
  studio's books through the case record, not a fake sale.
- Staff can withdraw a case opened in error, with a reason, any
  time before a claim is pending. A candidate scan lists idle ware
  with no live case so the shelf-clearing round starts from data,
  not from memory.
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
from .store import Store, grouped_rows, lookup_code_or_id, rows_by_id
from .values import now_iso, parse_date, require_choice, require_code, require_text

STATUSES = ("open", "claim_pending", "claimed", "disposed", "withdrawn")
LIVE_STATUSES = ("open", "claim_pending")
CHANNELS = ("email", "phone", "letter", "in_person", "message")
METHODS = ("reclaim", "donate", "studio_sale", "destroy")
ELIGIBLE_STATUSES = (
    "thrown",
    "trimmed",
    "drying",
    "bisque_fired",
    "glazed",
    "glaze_fired",
    "finished",
)
UNFIRED_STATUSES = ("thrown", "trimmed", "drying")
DONATABLE_STATUSES = ("bisque_fired", "glaze_fired", "finished")
DEFAULT_IDLE_DAYS = 45
DEFAULT_GRACE_DAYS = 90
DEFAULT_DAILY_FEE_CENTS = 50
MAX_STORAGE_FEE_CENTS = 2500
NOTICE_GAP_DAYS = 14
MAX_NOTICES = 3
FINAL_NOTICE_DAYS = 21
MIN_NOTICES_TO_DISPOSE = 2
CLAIM_PAYMENT_DAYS = 14


def _event(store: Store, case_id: int, kind: str, on: date, detail: str = "") -> None:
    store.conn.execute(
        "INSERT INTO abandoned_events (case_id, kind, on_date, detail,"
        " created_at) VALUES (?, ?, ?, ?, ?)",
        (case_id, kind, on.isoformat(), detail, now_iso()),
    )


def _last_activity(store: Store, piece_id: int) -> date | None:
    row = store.one(
        "SELECT MAX(on_date) AS last_on FROM piece_events WHERE piece_id = ?",
        (piece_id,),
    )
    if row is None or row["last_on"] is None:
        return None
    return parse_date(str(row["last_on"]))


def storage_fee_cents(case: dict[str, Any], on: date) -> int:
    """Storage owed if the owner claims on ``on``: daily, capped."""
    opened = parse_date(str(case["opened_on"]))
    days = max(0, (on - opened).days)
    return min(days * int(case["daily_fee_cents"]), MAX_STORAGE_FEE_CENTS)


def _decorate(
    row: dict[str, Any],
    piece: dict[str, Any],
    member: dict[str, Any],
    events: list[dict[str, Any]],
    invoice: dict[str, Any] | None,
) -> dict[str, Any]:
    return {
        **row,
        "piece_code": piece["code"],
        "piece_status": piece["status"],
        "piece_form": piece["form"],
        "member_code": member["code"],
        "member_status": member["status"],
        "events": events,
        "invoice_id": invoice["id"] if invoice else None,
        "invoice_state": billing.charge_state(invoice),
        "storage_fee_today_cents": storage_fee_cents(row, date.today()),
    }


def _decorate_rows(store: Store, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not rows:
        return []
    ids = [int(row["id"]) for row in rows]
    piece_rows = rows_by_id(store, "pieces", [int(row["piece_id"]) for row in rows])
    member_rows = rows_by_id(store, "members", [int(row["member_id"]) for row in rows])
    events = grouped_rows(
        store, "abandoned_events", "case_id", ids, frozenset({"case_id"})
    )
    invoices = billing.charge_invoices(store, "abandoned_case", ids)
    return [
        _decorate(
            row,
            piece_rows[int(row["piece_id"])],
            member_rows[int(row["member_id"])],
            events[int(row["id"])],
            invoices[int(row["id"])],
        )
        for row in rows
    ]


def get_case(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "abandoned_cases", ref)
    if row is None:
        raise NotFoundError(f"abandoned case not found: {ref}")
    return _decorate_rows(store, [row])[0]


def _live_case_for_piece(store: Store, piece_id: int) -> dict[str, Any] | None:
    return store.one(
        "SELECT * FROM abandoned_cases WHERE piece_id = ?"
        " AND status IN ('open', 'claim_pending')",
        (piece_id,),
    )


def _in_use_reason(store: Store, piece_id: int) -> str:
    packed = store.one(
        "SELECT l.code AS code FROM load_items li"
        " JOIN loads l ON l.id = li.load_id"
        " WHERE li.piece_id = ? AND l.status IN ('planned', 'ready')",
        (piece_id,),
    )
    if packed is not None:
        return f"packed in open load {packed['code']}"
    consigned = store.one(
        "SELECT id FROM consignments WHERE piece_id = ?" " AND status = 'consigned'",
        (piece_id,),
    )
    if consigned is not None:
        return "out on consignment"
    queued = store.one(
        "SELECT code FROM queue_entries WHERE piece_id = ?"
        " AND status IN ('waiting', 'offered')",
        (piece_id,),
    )
    if queued is not None:
        return f"waiting in the firing queue as {queued['code']}"
    return ""


def open_case(
    store: Store,
    actor: str,
    *,
    code: str,
    piece_ref: str | int,
    on: str | date | None = None,
    idle_days: int = DEFAULT_IDLE_DAYS,
    grace_days: int = DEFAULT_GRACE_DAYS,
    daily_fee_cents: int = DEFAULT_DAILY_FEE_CENTS,
    note: str = "",
) -> dict[str, Any]:
    code = require_code(code, "abandoned case code")
    if not 7 <= idle_days <= 365:
        raise ValidationError("idle days must be 7-365")
    if not 30 <= grace_days <= 365:
        raise ValidationError("grace days must be 30-365")
    if not 0 <= daily_fee_cents <= 500:
        raise ValidationError("daily storage fee must be 0-500 cents")
    when = parse_date(on, "case date") if on else date.today()
    try:
        with store.write(
            actor, "abandoned.open", "abandoned_case", detail={"code": code}
        ):
            piece = pieces.get_piece(store, piece_ref)
            if piece["status"] not in ELIGIBLE_STATUSES:
                raise TransitionError(
                    f"piece {piece['code']} is {piece['status']}; only ware"
                    " still in the studio can be an abandoned case"
                )
            live = _live_case_for_piece(store, int(piece["id"]))
            if live is not None:
                raise ConflictError(
                    f"piece {piece['code']} already has live case" f" {live['code']}"
                )
            in_use = _in_use_reason(store, int(piece["id"]))
            if in_use:
                raise ConflictError(
                    f"piece {piece['code']} is {in_use}; it is in use," " not abandoned"
                )
            last = _last_activity(store, int(piece["id"]))
            if last is not None and (when - last).days < idle_days:
                raise TransitionError(
                    f"piece {piece['code']} was last touched {last}; it"
                    f" must sit idle {idle_days} days before a case opens"
                    f" (ready {(last + timedelta(days=idle_days)).isoformat()})"
                )
            cursor = store.conn.execute(
                "INSERT INTO abandoned_cases (code, piece_id, member_id,"
                " status, opened_on, last_activity_on, deadline_on,"
                " daily_fee_cents, note, created_at)"
                " VALUES (?, ?, ?, 'open', ?, ?, ?, ?, ?, ?)",
                (
                    code,
                    piece["id"],
                    piece["member_id"],
                    when.isoformat(),
                    last.isoformat() if last else None,
                    (when + timedelta(days=grace_days)).isoformat(),
                    daily_fee_cents,
                    note.strip(),
                    now_iso(),
                ),
            )
            case_id = int(cursor.lastrowid or 0)
            _event(store, case_id, "opened", when, note.strip())
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"abandoned case code already exists: {code}"
        ) from exc
    return get_case(store, case_id)


def list_cases(
    store: Store,
    *,
    status: str = "",
    member_ref: str = "",
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, STATUSES, "case status"))
    if member_ref:
        clauses.append("member_id = ?")
        params.append(members.get_member(store, member_ref)["id"])
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM abandoned_cases{where} ORDER BY deadline_on, code",  # noqa: S608
        tuple(params),
    )
    return _decorate_rows(store, rows)


def candidates(
    store: Store,
    *,
    on: str | date | None = None,
    idle_days: int = DEFAULT_IDLE_DAYS,
) -> list[dict[str, Any]]:
    """Idle in-studio ware with no live case: the shelf-clearing list."""
    if not 7 <= idle_days <= 365:
        raise ValidationError("idle days must be 7-365")
    when = parse_date(on, "report date") if on else date.today()
    placeholders = ", ".join("?" for _ in ELIGIBLE_STATUSES)
    rows = store.all(
        "SELECT p.id AS piece_id, MAX(pe.on_date) AS last_on FROM pieces p"  # noqa: S608
        " LEFT JOIN piece_events pe ON pe.piece_id = p.id"
        f" WHERE p.status IN ({placeholders})"
        " GROUP BY p.id ORDER BY last_on, p.code",
        ELIGIBLE_STATUSES,
    )
    found: list[dict[str, Any]] = []
    for row in rows:
        piece_id = int(row["piece_id"])
        if _live_case_for_piece(store, piece_id) is not None:
            continue
        if _in_use_reason(store, piece_id):
            continue
        last = parse_date(str(row["last_on"])) if row["last_on"] else None
        idle = (when - last).days if last else None
        if idle is not None and idle < idle_days:
            continue
        piece = pieces.get_piece(store, piece_id)
        found.append(
            {
                "piece_code": piece["code"],
                "piece_status": piece["status"],
                "member_code": piece["member_code"],
                "last_activity_on": last.isoformat() if last else None,
                "idle_days": idle,
            }
        )
    return found


def _require_open(case: dict[str, Any], action: str) -> None:
    if case["status"] != "open":
        raise TransitionError(f"cannot {action} a case that is {case['status']}")


def _check_date(case: dict[str, Any], when: date, field: str) -> None:
    if when < parse_date(str(case["opened_on"])):
        raise ValidationError(f"{field} cannot be before the case opened")


def send_notice(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    channel: str = "email",
    on: str | date | None = None,
    detail: str = "",
) -> dict[str, Any]:
    channel = require_choice(channel, CHANNELS, "notice channel")
    when = parse_date(on, "notice date") if on else date.today()
    with store.write(actor, "abandoned.notice", "abandoned_case"):
        case = get_case(store, ref)
        _require_open(case, "send a notice on")
        _check_date(case, when, "notice date")
        sent = int(case["notices_sent"])
        if sent >= MAX_NOTICES:
            raise TransitionError(
                f"case {case['code']} has had all {MAX_NOTICES} notices;"
                " the next step is claim or disposal"
            )
        if case["last_notice_on"]:
            last = parse_date(str(case["last_notice_on"]))
            if (when - last).days < NOTICE_GAP_DAYS:
                nxt = (last + timedelta(days=NOTICE_GAP_DAYS)).isoformat()
                raise TransitionError(
                    f"notices are at least {NOTICE_GAP_DAYS} days apart;"
                    f" the next can go {nxt}"
                )
        sent += 1
        deadline = parse_date(str(case["deadline_on"]))
        if sent == MAX_NOTICES:
            deadline = max(deadline, when + timedelta(days=FINAL_NOTICE_DAYS))
        store.conn.execute(
            "UPDATE abandoned_cases SET notices_sent = ?,"
            " last_notice_on = ?, deadline_on = ? WHERE id = ?",
            (sent, when.isoformat(), deadline.isoformat(), case["id"]),
        )
        label = "final notice" if sent == MAX_NOTICES else f"notice {sent}"
        _event(
            store,
            int(case["id"]),
            "notice",
            when,
            f"{label} by {channel}" + (f": {detail.strip()}" if detail.strip() else ""),
        )
    return get_case(store, ref)


def claim_case(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    member_ref: str | int,
    on: str | date | None = None,
) -> dict[str, Any]:
    """The owner claims the piece; storage is invoiced exactly once."""
    when = parse_date(on, "claim date") if on else date.today()
    with store.write(actor, "abandoned.claim", "abandoned_case"):
        case = get_case(store, ref)
        _require_open(case, "claim")
        _check_date(case, when, "claim date")
        member = members.get_member(store, member_ref)
        if int(member["id"]) != int(case["member_id"]):
            raise ConflictError(
                f"piece {case['piece_code']} belongs to"
                f" {case['member_code']}; only the owner can claim it"
            )
        fee = storage_fee_cents(case, when)
        existing = billing.charge_invoice(store, "abandoned_case", int(case["id"]))
        if existing is not None:
            # A lapsed claim already invoiced storage once; the fee
            # the owner owes is that invoice, not a recomputed one.
            fee = int(existing["total_cents"])
        if fee > 0 and existing is None:
            invoice = billing.create_invoice(
                store, actor, member_ref=int(case["member_id"])
            )
            billing.add_line(
                store,
                actor,
                invoice_id=int(invoice["id"]),
                description=(
                    f"Storage for abandoned piece {case['piece_code']}"
                    f" (case {case['code']})"
                ),
                amount_cents=fee,
                source_type="abandoned_case",
                source_id=int(case["id"]),
            )
            billing.issue_invoice(store, actor, int(invoice["id"]), issued_on=when)
        store.conn.execute(
            "UPDATE abandoned_cases SET status = 'claim_pending',"
            " claimed_on = ?, storage_fee_cents = ? WHERE id = ?",
            (when.isoformat(), fee, case["id"]),
        )
        _event(store, int(case["id"]), "claimed", when, f"storage fee {fee}c")
    return get_case(store, ref)


def collect_case(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    on: str | date | None = None,
) -> dict[str, Any]:
    """Release the piece once the storage invoice is settled."""
    when = parse_date(on, "collection date") if on else date.today()
    with store.write(actor, "abandoned.collect", "abandoned_case"):
        case = get_case(store, ref)
        if case["status"] != "claim_pending":
            raise TransitionError(
                f"cannot collect a case that is {case['status']};"
                " the owner must claim it first"
            )
        _check_date(case, when, "collection date")
        if int(case["storage_fee_cents"]) > 0 and case["invoice_state"] != "paid":
            raise TransitionError(
                f"storage invoice #{case['invoice_id']} is"
                f" {case['invoice_state']}; the piece is released"
                " when it is paid"
            )
        store.conn.execute(
            "UPDATE abandoned_cases SET status = 'claimed', closed_on = ?"
            " WHERE id = ?",
            (when.isoformat(), case["id"]),
        )
        _event(store, int(case["id"]), "collected", when)
    return get_case(store, ref)


def withdraw_claim(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    on: str | date | None = None,
    reason: str = "",
) -> dict[str, Any]:
    """An unpaid claim lapses back to open after the payment window."""
    when = parse_date(on, "withdrawal date") if on else date.today()
    with store.write(actor, "abandoned.withdraw_claim", "abandoned_case"):
        case = get_case(store, ref)
        if case["status"] != "claim_pending":
            raise TransitionError(
                f"cannot withdraw a claim on a case that is {case['status']}"
            )
        claimed = parse_date(str(case["claimed_on"]))
        if (when - claimed).days < CLAIM_PAYMENT_DAYS:
            raise TransitionError(
                f"the owner has {CLAIM_PAYMENT_DAYS} days to pay;"
                f" the claim can lapse from"
                f" {(claimed + timedelta(days=CLAIM_PAYMENT_DAYS)).isoformat()}"
            )
        if case["invoice_state"] == "paid":
            raise TransitionError(
                "the storage invoice is paid; collect the piece instead"
            )
        store.conn.execute(
            "UPDATE abandoned_cases SET status = 'open', claimed_on = NULL"
            " WHERE id = ?",
            (case["id"],),
        )
        _event(store, int(case["id"]), "claim_withdrawn", when, reason.strip())
    return get_case(store, ref)


def _close_piece(store: Store, case: dict[str, Any], method: str, on: date) -> str:
    """Move the piece lifecycle to match the disposal; return new status."""
    piece = pieces.get_piece(store, int(case["piece_id"]))
    target = {
        "reclaim": "reclaimed",
        "studio_sale": "sold",
        "destroy": "broken",
        "donate": str(piece["status"]),
    }[method]
    if target != piece["status"]:
        store.conn.execute(
            "UPDATE pieces SET status = ? WHERE id = ?",
            (target, piece["id"]),
        )
        store.conn.execute(
            "INSERT INTO piece_events (piece_id, from_status, to_status,"
            " on_date, note, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (
                piece["id"],
                piece["status"],
                target,
                on.isoformat(),
                f"abandoned case {case['code']}: {method}",
                now_iso(),
            ),
        )
    return target


def dispose_case(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    method: str,
    on: str | date | None = None,
    proceeds_cents: int = 0,
    detail: str = "",
) -> dict[str, Any]:
    method = require_choice(method, METHODS, "disposal method")
    if proceeds_cents < 0:
        raise ValidationError("proceeds must not be negative")
    if method != "studio_sale" and proceeds_cents:
        raise ValidationError("only a studio sale records proceeds")
    when = parse_date(on, "disposal date") if on else date.today()
    with store.write(actor, "abandoned.dispose", "abandoned_case"):
        case = get_case(store, ref)
        _require_open(case, "dispose of")
        _check_date(case, when, "disposal date")
        if int(case["notices_sent"]) < MIN_NOTICES_TO_DISPOSE:
            raise TransitionError(
                f"case {case['code']} has had {case['notices_sent']}"
                f" notice(s); disposal needs at least"
                f" {MIN_NOTICES_TO_DISPOSE}"
            )
        deadline = parse_date(str(case["deadline_on"]))
        if when <= deadline:
            raise TransitionError(
                f"the owner has until {deadline.isoformat()} to claim"
                f" piece {case['piece_code']}"
            )
        status = str(case["piece_status"])
        if method == "reclaim" and status not in UNFIRED_STATUSES:
            raise TransitionError(
                f"a {status} piece cannot be reclaimed; only unfired"
                " ware goes back in the clay bin"
            )
        if method == "donate" and status not in DONATABLE_STATUSES:
            raise TransitionError(
                f"a {status} piece cannot be donated; donate bisque" " or finished ware"
            )
        if method == "studio_sale" and status != "finished":
            raise TransitionError(
                f"only finished ware goes to a studio sale, not {status}"
            )
        _close_piece(store, case, method, when)
        store.conn.execute(
            "UPDATE abandoned_cases SET status = 'disposed',"
            " disposal_method = ?, proceeds_cents = ?, closed_on = ?"
            " WHERE id = ?",
            (method, proceeds_cents, when.isoformat(), case["id"]),
        )
        _event(
            store,
            int(case["id"]),
            "disposed",
            when,
            f"{method}" + (f": {detail.strip()}" if detail.strip() else ""),
        )
    return get_case(store, ref)


def withdraw_case(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    reason: str,
    on: str | date | None = None,
) -> dict[str, Any]:
    reason = require_text(reason, "withdrawal reason")
    when = parse_date(on, "withdrawal date") if on else date.today()
    with store.write(actor, "abandoned.withdraw", "abandoned_case"):
        case = get_case(store, ref)
        _require_open(case, "withdraw")
        store.conn.execute(
            "UPDATE abandoned_cases SET status = 'withdrawn', closed_on = ?"
            " WHERE id = ?",
            (when.isoformat(), case["id"]),
        )
        _event(store, int(case["id"]), "withdrawn", when, reason)
    return get_case(store, ref)


def abandoned_summary(store: Store, *, on: str | date | None = None) -> dict[str, Any]:
    when = parse_date(on, "report date") if on else date.today()
    cases = list_cases(store)
    by_status: dict[str, int] = {}
    for case in cases:
        by_status[str(case["status"])] = by_status.get(str(case["status"]), 0) + 1
    due_notice: list[str] = []
    ready_dispose: list[str] = []
    for case in cases:
        if case["status"] != "open":
            continue
        sent = int(case["notices_sent"])
        last = case["last_notice_on"]
        if sent < MAX_NOTICES and (
            last is None or (when - parse_date(str(last))).days >= NOTICE_GAP_DAYS
        ):
            due_notice.append(str(case["code"]))
        if sent >= MIN_NOTICES_TO_DISPOSE and when > parse_date(
            str(case["deadline_on"])
        ):
            ready_dispose.append(str(case["code"]))
    return {
        "on": when.isoformat(),
        "cases": len(cases),
        "by_status": by_status,
        "due_notice": due_notice,
        "ready_to_dispose": ready_dispose,
        "storage_fees_cents": sum(int(c["storage_fee_cents"]) for c in cases),
        "proceeds_owed_cents": sum(
            int(c["proceeds_cents"]) for c in cases if c["status"] == "disposed"
        ),
        "candidates": len(candidates(store, on=when)),
    }
