"""Commissions: custom ware ordered from a studio maker.

A commission binds a maker (an active member), a client, a clay body
and an optional glaze to a quoted price for a quantity of pieces.
The money moves in two once-only charges through the billing core:
a deposit (half the quote, rounded up) invoiced when the quote is
accepted, and the balance invoiced when the ware is ready. Work may
not start until the deposit invoice is actually paid — a promise to
pay is not a deposit — and delivery requires the balance paid too,
so finished ware never walks out of the studio still owed for.

Pieces are linked to a commission as they are made. A linked piece
must belong to the maker, be of the commissioned clay, not be
terminal, and not already promised to another live commission. A
commission can only be marked ready when at least the commissioned
quantity of linked pieces is finished, which ties the order book to
the real state of the ware instead of to optimism. Cancelling after
the deposit is paid but before work starts reports the deposit as
refundable; once work has started the deposit is earned.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Any

from . import billing, clays, glazes, members, pieces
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
    optional_email,
    parse_date,
    require_choice,
    require_code,
    require_text,
)

STATUSES = (
    "quoted",
    "accepted",
    "in_progress",
    "ready",
    "delivered",
    "cancelled",
)
LIVE_STATUSES = ("quoted", "accepted", "in_progress", "ready")
DEPOSIT_NUMERATOR = 1
DEPOSIT_DENOMINATOR = 2
MAX_QUANTITY = 200


def deposit_for(quoted_cents: int) -> int:
    """Half the quote, rounded up so the studio is never short."""
    if quoted_cents <= 0:
        raise ValidationError("a commission quote must be positive")
    return -(-quoted_cents * DEPOSIT_NUMERATOR // DEPOSIT_DENOMINATOR)


def _charge_invoice(store: Store, source_type: str, commission_id: int) -> Any:
    row = store.one(
        "SELECT invoice_id FROM invoice_lines"
        " WHERE source_type = ? AND source_id = ?",
        (source_type, commission_id),
    )
    if row is None:
        return None
    return billing.get_invoice(store, int(row["invoice_id"]))


def _charge_state(invoice: dict[str, Any] | None) -> str:
    if invoice is None:
        return "not_invoiced"
    if invoice["status"] == "paid":
        return "paid"
    if invoice["status"] == "void":
        return "void"
    return "invoiced"


def get_commission(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "commissions", ref)
    if row is None:
        raise NotFoundError(f"commission not found: {ref}")
    maker = members.get_member(store, int(row["member_id"]))
    clay = clays.get_clay(store, int(row["clay_id"]))
    glaze_code = None
    if row["glaze_id"] is not None:
        glaze_code = glazes.get_glaze(store, int(row["glaze_id"]))["code"]
    linked = store.all(
        "SELECT cp.piece_id, p.code AS piece_code, p.status AS piece_status,"
        " cp.added_on FROM commission_pieces cp"
        " JOIN pieces p ON p.id = cp.piece_id"
        " WHERE cp.commission_id = ? ORDER BY p.code",
        (row["id"],),
    )
    deposit_invoice = _charge_invoice(store, "commission_deposit", int(row["id"]))
    balance_invoice = _charge_invoice(store, "commission_balance", int(row["id"]))
    return _decorate(
        row,
        str(maker["code"]),
        str(clay["code"]),
        glaze_code,
        linked,
        deposit_invoice,
        balance_invoice,
    )


def _decorate(
    row: dict[str, Any],
    member_code: str,
    clay_code: str,
    glaze_code: Any,
    linked: list[dict[str, Any]],
    deposit_invoice: dict[str, Any] | None,
    balance_invoice: dict[str, Any] | None,
) -> dict[str, Any]:
    finished = sum(1 for item in linked if item["piece_status"] == "finished")
    return {
        **row,
        "member_code": member_code,
        "clay_code": clay_code,
        "glaze_code": glaze_code,
        "balance_cents": int(row["quoted_cents"]) - int(row["deposit_cents"]),
        "per_piece_cents": int(row["quoted_cents"]) // int(row["quantity"]),
        "pieces": linked,
        "linked_count": len(linked),
        "finished_count": finished,
        "deposit_state": _charge_state(deposit_invoice),
        "balance_state": _charge_state(balance_invoice),
        "deposit_invoice_id": (int(deposit_invoice["id"]) if deposit_invoice else None),
        "balance_invoice_id": (int(balance_invoice["id"]) if balance_invoice else None),
    }


def add_commission(
    store: Store,
    actor: str,
    *,
    code: str,
    member_ref: str | int,
    client_name: str,
    description: str,
    clay_ref: str | int,
    glaze_ref: str = "",
    form: str = "mug",
    quantity: int = 1,
    quoted_cents: int,
    food_ware: bool = False,
    due_on: str | date,
    quoted_on: str | date | None = None,
    client_email: str = "",
) -> dict[str, Any]:
    code = require_code(code, "commission code")
    client_name = require_text(client_name, "client name")
    description = require_text(description, "commission description")
    client_email = optional_email(client_email)
    form = require_choice(form, pieces.FORMS, "piece form")
    if not 1 <= quantity <= MAX_QUANTITY:
        raise ValidationError(f"quantity must be between 1 and {MAX_QUANTITY}")
    deposit = deposit_for(quoted_cents)
    due = parse_date(due_on, "due date")
    quoted = parse_date(quoted_on, "quoted date") if quoted_on else date.today()
    if due < quoted:
        raise ValidationError("due date is before the quote date")
    try:
        with store.write(actor, "commission.add", "commission", detail={"code": code}):
            maker = members.require_active(store, member_ref)
            clay = clays.get_clay(store, clay_ref)
            if clay["status"] != "active":
                raise TransitionError(
                    f"clay {clay['code']} is discontinued; it cannot be commissioned"
                )
            glaze_id = None
            if glaze_ref:
                glaze = glazes.require_active(store, glaze_ref)
                glaze_id = int(glaze["id"])
                if food_ware and not glaze["food_safe"]:
                    raise TransitionError(
                        f"glaze {glaze['code']} is not food-safe;"
                        " it cannot be commissioned for food ware"
                    )
                verdict = glazes.check_against_clay(
                    store, str(glaze["code"]), str(clay["code"])
                )
                if not verdict["compatible"]:
                    raise TransitionError(
                        f"glaze {glaze['code']} is incompatible with"
                        f" clay {clay['code']}: " + "; ".join(verdict["warnings"])
                    )
            cursor = store.conn.execute(
                "INSERT INTO commissions (code, member_id, client_name,"
                " client_email, description, clay_id, glaze_id, form,"
                " quantity, food_ware, quoted_cents, deposit_cents, status,"
                " quoted_on, due_on, created_at) VALUES (?, ?, ?, ?, ?, ?,"
                " ?, ?, ?, ?, ?, ?, 'quoted', ?, ?, ?)",
                (
                    code,
                    maker["id"],
                    client_name,
                    client_email,
                    description,
                    clay["id"],
                    glaze_id,
                    form,
                    quantity,
                    int(food_ware),
                    quoted_cents,
                    deposit,
                    quoted.isoformat(),
                    due.isoformat(),
                    now_iso(),
                ),
            )
            commission_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"commission code already exists: {code}"
        ) from exc
    return get_commission(store, commission_id)


def list_commissions(
    store: Store, *, status: str = "", member_ref: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, STATUSES, "commission status"))
    if member_ref:
        clauses.append("member_id = ?")
        params.append(members.get_member(store, member_ref)["id"])
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM commissions{where} ORDER BY due_on, code",  # noqa: S608
        tuple(params),
    )
    ids = [int(row["id"]) for row in rows]
    member_rows = rows_by_id(store, "members", [int(row["member_id"]) for row in rows])
    clay_rows = rows_by_id(store, "clays", [int(row["clay_id"]) for row in rows])
    glaze_rows = rows_by_id(
        store,
        "glazes",
        [int(row["glaze_id"]) for row in rows if row["glaze_id"] is not None],
    )
    links = grouped_rows(
        store,
        "commission_pieces",
        "commission_id",
        ids,
        frozenset({"commission_id"}),
    )
    piece_rows = rows_by_id(
        store,
        "pieces",
        [int(link["piece_id"]) for group in links.values() for link in group],
    )
    marks = ", ".join("?" for _ in ids) or "NULL"
    charge_lines = store.all(
        "SELECT source_type, source_id, invoice_id FROM invoice_lines"  # noqa: S608
        " WHERE source_type IN ('commission_deposit', 'commission_balance')"
        f" AND source_id IN ({marks})",
        tuple(ids),
    )
    invoice_rows = rows_by_id(
        store, "invoices", [int(line["invoice_id"]) for line in charge_lines]
    )
    charges = {
        (str(line["source_type"]), int(line["source_id"])): invoice_rows[
            int(line["invoice_id"])
        ]
        for line in charge_lines
    }
    decorated = []
    for row in rows:
        linked = sorted(
            (
                {
                    "piece_id": link["piece_id"],
                    "piece_code": piece_rows[int(link["piece_id"])]["code"],
                    "piece_status": piece_rows[int(link["piece_id"])]["status"],
                    "added_on": link["added_on"],
                }
                for link in links[int(row["id"])]
            ),
            key=lambda item: str(item["piece_code"]),
        )
        decorated.append(
            _decorate(
                row,
                str(member_rows[int(row["member_id"])]["code"]),
                str(clay_rows[int(row["clay_id"])]["code"]),
                (
                    glaze_rows[int(row["glaze_id"])]["code"]
                    if row["glaze_id"] is not None
                    else None
                ),
                linked,
                charges.get(("commission_deposit", int(row["id"]))),
                charges.get(("commission_balance", int(row["id"]))),
            )
        )
    return decorated


def _invoice_charge(
    store: Store,
    actor: str,
    commission: dict[str, Any],
    *,
    source_type: str,
    amount_cents: int,
    label: str,
) -> dict[str, Any]:
    invoice = billing.create_invoice(
        store, actor, member_ref=int(commission["member_id"])
    )
    return billing.add_line(
        store,
        actor,
        invoice_id=int(invoice["id"]),
        description=(
            f"commission {commission['code']} {label}"
            f" for {commission['client_name']}"
        ),
        amount_cents=amount_cents,
        source_type=source_type,
        source_id=int(commission["id"]),
    )


def accept_commission(
    store: Store, actor: str, ref: str | int, *, on: str | date | None = None
) -> dict[str, Any]:
    """Accept a quote and invoice the deposit in the same step."""
    when = parse_date(on, "accepted date") if on else date.today()
    with store.write(actor, "commission.accept", "commission"):
        commission = get_commission(store, ref)
        if commission["status"] != "quoted":
            raise TransitionError(f"cannot accept a {commission['status']} commission")
        members.require_active(store, int(commission["member_id"]))
        store.conn.execute(
            "UPDATE commissions SET status = 'accepted', accepted_on = ?"
            " WHERE id = ?",
            (when.isoformat(), commission["id"]),
        )
        _invoice_charge(
            store,
            actor,
            commission,
            source_type="commission_deposit",
            amount_cents=int(commission["deposit_cents"]),
            label="deposit",
        )
    return get_commission(store, int(commission["id"]))


def start_commission(
    store: Store, actor: str, ref: str | int, *, on: str | date | None = None
) -> dict[str, Any]:
    when = parse_date(on, "started date") if on else date.today()
    with store.write(actor, "commission.start", "commission"):
        commission = get_commission(store, ref)
        if commission["status"] != "accepted":
            raise TransitionError(f"cannot start a {commission['status']} commission")
        if commission["deposit_state"] != "paid":
            raise TransitionError(
                f"deposit for {commission['code']} is"
                f" {commission['deposit_state']}; work starts when it is paid"
            )
        store.conn.execute(
            "UPDATE commissions SET status = 'in_progress', started_on = ?"
            " WHERE id = ?",
            (when.isoformat(), commission["id"]),
        )
    return get_commission(store, int(commission["id"]))


def link_piece(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    piece_ref: str | int,
    on: str | date | None = None,
) -> dict[str, Any]:
    when = parse_date(on, "linked date") if on else date.today()
    with store.write(actor, "commission.link_piece", "commission"):
        commission = get_commission(store, ref)
        if commission["status"] not in ("accepted", "in_progress"):
            raise TransitionError(
                f"cannot link ware to a {commission['status']} commission"
            )
        piece = pieces.get_piece(store, piece_ref)
        if int(piece["member_id"]) != int(commission["member_id"]):
            raise ConflictError(
                f"piece {piece['code']} belongs to {piece['member_code']},"
                f" not maker {commission['member_code']}"
            )
        if int(piece["clay_id"]) != int(commission["clay_id"]):
            raise ConflictError(
                f"piece {piece['code']} is {piece['clay_code']};"
                f" the commission is for {commission['clay_code']}"
            )
        if piece["status"] in pieces.TERMINAL:
            raise TransitionError(
                f"piece {piece['code']} is {piece['status']};"
                " it cannot fulfil a commission"
            )
        promised = store.one(
            "SELECT c.code FROM commission_pieces cp"
            " JOIN commissions c ON c.id = cp.commission_id"
            " WHERE cp.piece_id = ? AND c.status IN"
            " ('quoted', 'accepted', 'in_progress', 'ready')",
            (piece["id"],),
        )
        if promised is not None:
            raise ConflictError(
                f"piece {piece['code']} is already promised to"
                f" commission {promised['code']}"
            )
        store.conn.execute(
            "INSERT INTO commission_pieces (commission_id, piece_id, added_on,"
            " created_at) VALUES (?, ?, ?, ?)",
            (commission["id"], piece["id"], when.isoformat(), now_iso()),
        )
    return get_commission(store, int(commission["id"]))


def unlink_piece(
    store: Store, actor: str, ref: str | int, *, piece_ref: str | int
) -> dict[str, Any]:
    with store.write(actor, "commission.unlink_piece", "commission"):
        commission = get_commission(store, ref)
        if commission["status"] not in ("accepted", "in_progress"):
            raise TransitionError(
                f"cannot unlink ware from a {commission['status']} commission"
            )
        piece = pieces.get_piece(store, piece_ref)
        cursor = store.conn.execute(
            "DELETE FROM commission_pieces" " WHERE commission_id = ? AND piece_id = ?",
            (commission["id"], piece["id"]),
        )
        if cursor.rowcount == 0:
            raise NotFoundError(
                f"piece {piece['code']} is not linked to {commission['code']}"
            )
    return get_commission(store, int(commission["id"]))


def mark_ready(
    store: Store, actor: str, ref: str | int, *, on: str | date | None = None
) -> dict[str, Any]:
    """Ready requires the full quantity finished; invoices the balance."""
    when = parse_date(on, "ready date") if on else date.today()
    with store.write(actor, "commission.ready", "commission"):
        commission = get_commission(store, ref)
        if commission["status"] != "in_progress":
            raise TransitionError(
                f"cannot mark a {commission['status']} commission ready"
            )
        if int(commission["finished_count"]) < int(commission["quantity"]):
            raise TransitionError(
                f"{commission['code']} needs {commission['quantity']} finished"
                f" pieces; {commission['finished_count']} are finished"
            )
        store.conn.execute(
            "UPDATE commissions SET status = 'ready', ready_on = ? WHERE id = ?",
            (when.isoformat(), commission["id"]),
        )
        if int(commission["balance_cents"]) > 0:
            _invoice_charge(
                store,
                actor,
                commission,
                source_type="commission_balance",
                amount_cents=int(commission["balance_cents"]),
                label="balance",
            )
    return get_commission(store, int(commission["id"]))


def deliver_commission(
    store: Store, actor: str, ref: str | int, *, on: str | date | None = None
) -> dict[str, Any]:
    when = parse_date(on, "delivered date") if on else date.today()
    with store.write(actor, "commission.deliver", "commission"):
        commission = get_commission(store, ref)
        if commission["status"] != "ready":
            raise TransitionError(f"cannot deliver a {commission['status']} commission")
        if int(commission["balance_cents"]) > 0 and (
            commission["balance_state"] != "paid"
        ):
            raise TransitionError(
                f"balance for {commission['code']} is"
                f" {commission['balance_state']}; delivery waits for payment"
            )
        store.conn.execute(
            "UPDATE commissions SET status = 'delivered', delivered_on = ?"
            " WHERE id = ?",
            (when.isoformat(), commission["id"]),
        )
    return get_commission(store, int(commission["id"]))


def cancel_commission(
    store: Store, actor: str, ref: str | int, *, on: str | date | None = None
) -> dict[str, Any]:
    """Cancel; a paid deposit is refundable only before work starts."""
    when = parse_date(on, "cancelled date") if on else date.today()
    with store.write(actor, "commission.cancel", "commission"):
        commission = get_commission(store, ref)
        if commission["status"] not in ("quoted", "accepted", "in_progress"):
            raise TransitionError(f"cannot cancel a {commission['status']} commission")
        refund = 0
        if commission["status"] == "accepted" and commission["deposit_state"] == "paid":
            refund = int(commission["deposit_cents"])
        store.conn.execute(
            "UPDATE commissions SET status = 'cancelled', cancelled_on = ?,"
            " refund_cents = ? WHERE id = ?",
            (when.isoformat(), refund, commission["id"]),
        )
    return get_commission(store, int(commission["id"]))


# ------------------------------------------------------------------- reports
def overdue_commissions(
    store: Store, *, on: str | date | None = None
) -> list[dict[str, Any]]:
    """Live commissions past their due date, most overdue first."""
    when = parse_date(on, "report date") if on else date.today()
    report = []
    for commission in list_commissions(store):
        if commission["status"] in LIVE_STATUSES:
            due = parse_date(str(commission["due_on"]))
            if due < when:
                report.append({**commission, "days_overdue": (when - due).days})
    return sorted(report, key=lambda row: -int(row["days_overdue"]))


def pipeline(store: Store, *, on: str | date | None = None) -> dict[str, Any]:
    """Order-book summary: counts and money by status, deposits owed."""
    when = parse_date(on, "report date") if on else date.today()
    by_status: dict[str, dict[str, int]] = {}
    deposits_unpaid = 0
    balances_unpaid = 0
    for commission in list_commissions(store):
        bucket = by_status.setdefault(
            str(commission["status"]), {"count": 0, "quoted_cents": 0}
        )
        bucket["count"] += 1
        bucket["quoted_cents"] += int(commission["quoted_cents"])
        if commission["status"] == "accepted" and (
            commission["deposit_state"] != "paid"
        ):
            deposits_unpaid += int(commission["deposit_cents"])
        if commission["status"] == "ready" and (commission["balance_state"] != "paid"):
            balances_unpaid += int(commission["balance_cents"])
    return {
        "on_date": when.isoformat(),
        "by_status": by_status,
        "live": sum(
            bucket["count"]
            for status, bucket in by_status.items()
            if status in LIVE_STATUSES
        ),
        "deposits_unpaid_cents": deposits_unpaid,
        "balances_unpaid_cents": balances_unpaid,
        "overdue": len(overdue_commissions(store, on=when)),
    }


def maker_workload(
    store: Store, member_ref: str | int, *, on: str | date | None = None
) -> dict[str, Any]:
    """One maker's live commissions and the pieces still owed."""
    when = parse_date(on, "report date") if on else date.today()
    maker = members.get_member(store, member_ref)
    live = [
        commission
        for commission in list_commissions(store, member_ref=str(maker["id"]))
        if commission["status"] in LIVE_STATUSES
    ]
    return {
        "member_code": maker["code"],
        "on_date": when.isoformat(),
        "commissions": live,
        "live_count": len(live),
        "pieces_owed": sum(
            max(
                0,
                int(commission["quantity"]) - int(commission["finished_count"]),
            )
            for commission in live
            if commission["status"] in ("accepted", "in_progress")
        ),
        "quoted_cents": sum(int(c["quoted_cents"]) for c in live),
        "next_due_on": min((str(c["due_on"]) for c in live), default=None),
    }
