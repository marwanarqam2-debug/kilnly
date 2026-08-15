"""Layaway and installment plans for finished ware.

A member falls for a piece they cannot pay for today. Layaway
reserves it while they pay it off, on terms that protect both
sides:

- The piece must be finished and genuinely available: not sold,
  not out on consignment, not in a live ware set, not promised
  to a wholesale order, not away at an exhibition, and not
  already on layaway. While a plan is active the reservation is
  enforced the other way too — retail sale, consignment, set
  membership and wholesale all refuse a layaway piece.
- The deposit is at least 20% of the price, paid at the start.
  The balance splits over 2-12 monthly installments in exact
  cents (largest remainder, earliest installments take the extra
  cents), due monthly from the start date. The deposit and every
  installment are invoiced exactly once on one billing invoice,
  and every layaway payment is mirrored onto that invoice, so
  the member's balance always tells the truth.
- Payments allocate to the oldest unpaid installment first;
  paying early or paying several at once is fine, overpaying
  the whole remaining balance is not. An installment paid after
  its grace days earns a late fee — a percent of the installment,
  capped — assessed once and invoiced on its own once-only line.
- Missing an installment by more than the default window
  defaults the plan: the deposit is forfeited, installment money
  paid is refunded, and the piece returns to the shelf. A member
  cancelling voluntarily forfeits half the deposit instead.
- Paying the last cent completes the plan and sells the piece
  through the ordinary retail path at the plan price, so maker
  payout and sale history look like any other sale.
"""

from __future__ import annotations

import calendar
import sqlite3
from datetime import date, timedelta
from typing import Any

from . import billing, exhibitions, grading, members, pieces, sales, wholesale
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
    require_range,
)

PLAN_STATUSES = ("active", "completed", "defaulted", "cancelled")
INSTALLMENT_STATUSES = ("pending", "partial", "paid")
MIN_DEPOSIT_TENTHS = 200  # 20.0%
DEFAULT_GRACE_DAYS = 7
DEFAULT_LATE_FEE = 5.0  # percent of the installment
DEFAULT_LATE_FEE_CAP_CENTS = 2500
DEFAULT_DEFAULT_AFTER_DAYS = 30


def add_months(start: date, months: int) -> date:
    """Monthly anniversary, clamped to the month's last day."""
    month = start.month - 1 + months
    year = start.year + month // 12
    month = month % 12 + 1
    day = min(start.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def split_installments(balance_cents: int, term_months: int) -> list[int]:
    """Exact-cent split; earliest installments take remainder cents."""
    base, remainder = divmod(balance_cents, term_months)
    return [base + (1 if index < remainder else 0) for index in range(term_months)]


def minimum_deposit_cents(price_cents: int) -> int:
    return -(-price_cents * MIN_DEPOSIT_TENTHS // 1000)


def live_plan_for_piece(store: Store, piece_id: int) -> dict[str, Any] | None:
    return store.one(
        "SELECT * FROM layaway_plans WHERE piece_id = ?"
        " AND status = 'active' ORDER BY id LIMIT 1",
        (piece_id,),
    )


def _decorate_plan(
    row: dict[str, Any],
    piece_code: Any,
    member_code: Any,
    installments: list[dict[str, Any]],
    payments: list[dict[str, Any]],
    invoice: dict[str, Any] | None,
) -> dict[str, Any]:
    paid_installments = sum(int(i["paid_cents"]) for i in installments)
    fees_paid = sum(int(i["late_fee_paid_cents"]) for i in installments)
    return {
        **row,
        "piece_code": piece_code,
        "member_code": member_code,
        "installments": installments,
        "payments": payments,
        "invoice_id": int(invoice["id"]) if invoice else None,
        "paid_cents": int(row["deposit_cents"]) + paid_installments + fees_paid,
        "installments_paid_cents": paid_installments,
        "late_fees_cents": sum(int(i["late_fee_cents"]) for i in installments),
        "remaining_cents": sum(
            int(i["remaining_cents"]) + int(i["late_fee_remaining_cents"])
            for i in installments
        ),
        "next_due_on": next(
            (i["due_on"] for i in installments if i["status"] != "paid"),
            None,
        ),
    }


def _decorate_rows(store: Store, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not rows:
        return []
    piece_rows = rows_by_id(store, "pieces", [int(row["piece_id"]) for row in rows])
    member_rows = rows_by_id(store, "members", [int(row["member_id"]) for row in rows])
    installments = grouped_rows(
        store,
        "layaway_installments",
        "plan_id",
        [int(row["id"]) for row in rows],
        frozenset({"plan_id"}),
    )
    for group in installments.values():
        group.sort(key=lambda i: int(i["seq"]))
        for installment in group:
            installment["remaining_cents"] = int(installment["amount_cents"]) - int(
                installment["paid_cents"]
            )
            installment["late_fee_remaining_cents"] = int(
                installment["late_fee_cents"]
            ) - int(installment["late_fee_paid_cents"])
    payments = grouped_rows(
        store,
        "layaway_payments",
        "plan_id",
        [int(row["id"]) for row in rows],
        frozenset({"plan_id"}),
    )
    invoices = billing.charge_invoices(
        store, "layaway_deposit", [int(row["id"]) for row in rows]
    )
    return [
        _decorate_plan(
            row,
            piece_rows[int(row["piece_id"])]["code"],
            member_rows[int(row["member_id"])]["code"],
            installments[int(row["id"])],
            payments[int(row["id"])],
            invoices[int(row["id"])],
        )
        for row in rows
    ]


def get_plan(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "layaway_plans", ref)
    if row is None:
        raise NotFoundError(f"layaway plan not found: {ref}")
    return _decorate_rows(store, [row])[0]


def list_plans(
    store: Store, *, status: str = "", member_ref: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, PLAN_STATUSES, "plan status"))
    if member_ref:
        clauses.append("member_id = ?")
        params.append(int(members.get_member(store, member_ref)["id"]))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM layaway_plans{where} ORDER BY started_on, id",  # noqa: S608
        tuple(params),
    )
    return _decorate_rows(store, rows)


def _check_piece_available(store: Store, piece: dict[str, Any]) -> None:
    if piece["status"] != "finished":
        raise TransitionError(
            f"piece {piece['code']} is {piece['status']}; only finished"
            " ware goes on layaway"
        )
    consigned = store.one(
        "SELECT id FROM consignments WHERE piece_id = ?" " AND status = 'consigned'",
        (piece["id"],),
    )
    if consigned is not None:
        raise ConflictError(
            f"piece {piece['code']} is out on consignment; it is not"
            " on the studio shelf to reserve"
        )
    in_set = store.one(
        "SELECT s.code AS code FROM ware_set_items i"
        " JOIN ware_sets s ON s.id = i.set_id"
        " WHERE i.piece_id = ? AND i.status = 'in_set'"
        " AND s.status IN ('building', 'complete')",
        (piece["id"],),
    )
    if in_set is not None:
        raise ConflictError(
            f"piece {piece['code']} is in live set {in_set['code']};"
            " the set sells whole or is broken up first"
        )
    exhibited = exhibitions.live_entry_for_piece(store, int(piece["id"]))
    if exhibited is not None:
        raise ConflictError(
            f"piece {piece['code']} is {exhibited['status']} at"
            f" {exhibited['exhibition_code']}; it cannot be reserved"
        )
    reserved = wholesale.live_reservation_for_piece(store, int(piece["id"]))
    promised = store.one(
        "SELECT o.code AS code FROM wholesale_order_items i"
        " JOIN wholesale_orders o ON o.id = i.order_id"
        " WHERE i.piece_id = ? AND i.status IN ('selected', 'reserved')"
        " AND o.status IN ('draft', 'confirmed') LIMIT 1",
        (piece["id"],),
    )
    if reserved is not None or promised is not None:
        code = (
            str(reserved["order_code"])
            if reserved is not None
            else str(promised["code"])  # type: ignore[index]
        )
        raise ConflictError(
            f"piece {piece['code']} is promised to wholesale order"
            f" {code}; it cannot be reserved"
        )
    live = live_plan_for_piece(store, int(piece["id"]))
    if live is not None:
        raise ConflictError(
            f"piece {piece['code']} is already on layaway plan" f" {live['code']}"
        )


def create_plan(
    store: Store,
    actor: str,
    *,
    code: str,
    piece_ref: str | int,
    member_ref: str | int,
    deposit_cents: int,
    term_months: int = 6,
    price_cents: int = 0,
    method: str = "card",
    grace_days: int = DEFAULT_GRACE_DAYS,
    late_fee: float = DEFAULT_LATE_FEE,
    late_fee_cap_cents: int = DEFAULT_LATE_FEE_CAP_CENTS,
    default_after_days: int = DEFAULT_DEFAULT_AFTER_DAYS,
    on: str | date | None = None,
    notes: str = "",
) -> dict[str, Any]:
    code = require_code(code, "plan code")
    method = require_choice(method, billing.PAYMENT_METHODS, "payment method")
    require_range(term_months, 2, 12, "term months")
    require_range(grace_days, 0, 60, "grace days")
    require_range(default_after_days, 1, 180, "default after days")
    late_fee_tenths = parse_tenths(late_fee, "late fee")
    require_range(late_fee_tenths, 0, 250, "late fee percent")
    if late_fee_cap_cents < 0:
        raise ValidationError("late fee cap must not be negative")
    if deposit_cents <= 0:
        raise ValidationError("deposit must be positive")
    when = parse_date(on, "plan start date") if on else date.today()
    try:
        with store.write(
            actor, "layaway.create", "layaway_plan", detail={"code": code}
        ):
            piece = pieces.get_piece(store, piece_ref)
            member = members.require_active(store, member_ref)
            _check_piece_available(store, piece)
            price = price_cents or int(piece["price_cents"])
            if price <= 0:
                raise ValidationError(
                    "layaway needs a price (set one at finish or pass" " --price)"
                )
            grading.require_saleable(store, piece, price)
            minimum = minimum_deposit_cents(price)
            if deposit_cents < minimum:
                raise ValidationError(
                    f"deposit must be at least 20% of the price"
                    f" ({minimum} cents); {deposit_cents} is short"
                )
            if deposit_cents >= price:
                raise ValidationError(
                    "deposit covers the whole price; that is a sale," " not layaway"
                )
            cursor = store.conn.execute(
                "INSERT INTO layaway_plans (code, piece_id, member_id,"
                " status, price_cents, deposit_cents, term_months,"
                " grace_days, late_fee_tenths, late_fee_cap_cents,"
                " default_after_days, started_on, notes, created_at)"
                " VALUES (?, ?, ?, 'active', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    code,
                    piece["id"],
                    member["id"],
                    price,
                    deposit_cents,
                    term_months,
                    grace_days,
                    late_fee_tenths,
                    late_fee_cap_cents,
                    default_after_days,
                    when.isoformat(),
                    notes.strip(),
                    now_iso(),
                ),
            )
            plan_id = int(cursor.lastrowid or 0)
            amounts = split_installments(price - deposit_cents, term_months)
            installment_ids = []
            for index, amount in enumerate(amounts, start=1):
                due = add_months(when, index)
                cursor = store.conn.execute(
                    "INSERT INTO layaway_installments (plan_id, seq,"
                    " due_on, amount_cents, status, created_at)"
                    " VALUES (?, ?, ?, ?, 'pending', ?)",
                    (plan_id, index, due.isoformat(), amount, now_iso()),
                )
                installment_ids.append((int(cursor.lastrowid or 0), amount, due))
            invoice = billing.create_invoice(store, actor, member_ref=int(member["id"]))
            invoice_id = int(invoice["id"])
            billing.add_line(
                store,
                actor,
                invoice_id=invoice_id,
                description=f"Layaway {code} deposit, piece {piece['code']}",
                amount_cents=deposit_cents,
                source_type="layaway_deposit",
                source_id=plan_id,
            )
            for seq, (installment_id, amount, due) in enumerate(
                installment_ids, start=1
            ):
                billing.add_line(
                    store,
                    actor,
                    invoice_id=invoice_id,
                    description=(
                        f"Layaway {code} installment {seq}/{term_months}"
                        f" due {due.isoformat()}"
                    ),
                    amount_cents=amount,
                    source_type="layaway_installment",
                    source_id=installment_id,
                )
            billing.issue_invoice(store, actor, invoice_id, issued_on=when)
            billing.record_payment(
                store,
                actor,
                invoice_id,
                amount_cents=deposit_cents,
                method=method,
                paid_on=when,
            )
            store.conn.execute(
                "INSERT INTO layaway_payments (plan_id, amount_cents,"
                " method, paid_on, note, created_at)"
                " VALUES (?, ?, ?, ?, 'deposit', ?)",
                (plan_id, deposit_cents, method, when.isoformat(), now_iso()),
            )
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(exc, f"plan code already exists: {code}") from exc
    return get_plan(store, plan_id)


def _assess_late_fees(
    store: Store, actor: str, plan: dict[str, Any], when: date
) -> None:
    """Assess (once) the late fee on installments paid past grace.

    Only installments the incoming payment will reach need fees,
    but assessing every overdue one keeps the balance honest;
    each fee is invoiced once-only on its own invoice because
    the plan invoice is already issued.
    """
    for installment in plan["installments"]:
        if installment["status"] == "paid" or int(installment["late_fee_cents"]):
            continue
        due = parse_date(str(installment["due_on"]))
        if when <= due + timedelta(days=int(plan["grace_days"])):
            continue
        fee = min(
            int(installment["amount_cents"]) * int(plan["late_fee_tenths"]) // 1000,
            int(plan["late_fee_cap_cents"]),
        )
        if fee <= 0:
            continue
        store.conn.execute(
            "UPDATE layaway_installments SET late_fee_cents = ? WHERE id = ?",
            (fee, installment["id"]),
        )
        invoice = billing.create_invoice(
            store, actor, member_ref=int(plan["member_id"])
        )
        billing.add_line(
            store,
            actor,
            invoice_id=int(invoice["id"]),
            description=(
                f"Layaway {plan['code']} late fee, installment"
                f" {installment['seq']} due {installment['due_on']}"
            ),
            amount_cents=fee,
            source_type="layaway_late_fee",
            source_id=int(installment["id"]),
        )
        billing.issue_invoice(store, actor, int(invoice["id"]), issued_on=when)


def record_payment(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    amount_cents: int,
    method: str = "card",
    on: str | date | None = None,
) -> dict[str, Any]:
    method = require_choice(method, billing.PAYMENT_METHODS, "payment method")
    if amount_cents <= 0:
        raise ValidationError("payment amount must be positive")
    when = parse_date(on, "payment date") if on else date.today()
    with store.write(actor, "layaway.payment", "layaway_plan"):
        plan = get_plan(store, ref)
        if plan["status"] != "active":
            raise TransitionError(
                f"plan {plan['code']} is {plan['status']}; it takes" " no more payments"
            )
        if when < parse_date(str(plan["started_on"])):
            raise ValidationError("payment date is before the plan started")
        _assess_late_fees(store, actor, plan, when)
        plan = get_plan(store, int(plan["id"]))
        if amount_cents > int(plan["remaining_cents"]):
            raise ConflictError(
                f"payment exceeds the remaining balance"
                f" ({plan['remaining_cents']} cents)"
            )
        left = amount_cents
        principal_paid = 0
        fees_paid: list[tuple[int, int]] = []  # (installment id, cents)
        for installment in plan["installments"]:
            if left <= 0:
                break
            fee_due = int(installment["late_fee_remaining_cents"])
            if fee_due:
                take = min(left, fee_due)
                fees_paid.append((int(installment["id"]), take))
                store.conn.execute(
                    "UPDATE layaway_installments"
                    " SET late_fee_paid_cents = late_fee_paid_cents + ?"
                    " WHERE id = ?",
                    (take, installment["id"]),
                )
                left -= take
            if left <= 0:
                break
            principal_due = int(installment["remaining_cents"])
            if principal_due:
                take = min(left, principal_due)
                principal_paid += take
                new_paid = int(installment["paid_cents"]) + take
                status = (
                    "paid"
                    if new_paid >= int(installment["amount_cents"])
                    else "partial"
                )
                store.conn.execute(
                    "UPDATE layaway_installments SET paid_cents = ?,"
                    " status = ?, paid_on = CASE WHEN ? = 'paid'"
                    " THEN ? ELSE paid_on END WHERE id = ?",
                    (new_paid, status, status, when.isoformat(), installment["id"]),
                )
                left -= take
        store.conn.execute(
            "INSERT INTO layaway_payments (plan_id, amount_cents, method,"
            " paid_on, note, created_at) VALUES (?, ?, ?, ?, '', ?)",
            (plan["id"], amount_cents, method, when.isoformat(), now_iso()),
        )
        if principal_paid:
            billing.record_payment(
                store,
                actor,
                int(plan["invoice_id"]),
                amount_cents=principal_paid,
                method=method,
                paid_on=when,
            )
        for installment_id, take in fees_paid:
            fee_invoice = billing.charge_invoice(
                store, "layaway_late_fee", installment_id
            )
            billing.record_payment(
                store,
                actor,
                int(fee_invoice["id"]),  # type: ignore[index]
                amount_cents=take,
                method=method,
                paid_on=when,
            )
        plan = get_plan(store, int(plan["id"]))
        completed = int(plan["remaining_cents"]) == 0
        if completed:
            member = members.get_member(store, int(plan["member_id"]))
            sales.record_sale(
                store,
                actor,
                piece_ref=str(plan["piece_code"]),
                buyer=str(member["name"]),
                price_cents=int(plan["price_cents"]),
                method=method if method in sales.PAYMENT_METHODS else "card",
                on=when,
                via_layaway=True,
            )
            store.conn.execute(
                "UPDATE layaway_plans SET status = 'completed',"
                " completed_on = ? WHERE id = ?",
                (when.isoformat(), plan["id"]),
            )
    result = get_plan(store, int(plan["id"]))
    result["completed_now"] = completed
    return result


def _close_plan(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    status: str,
    forfeit_cents: int,
    when: date,
    note: str,
) -> dict[str, Any]:
    plan = get_plan(store, ref)
    refund = max(
        0,
        int(plan["paid_cents"])
        - sum(int(i["late_fee_paid_cents"]) for i in plan["installments"])
        - forfeit_cents,
    )
    store.conn.execute(
        "UPDATE layaway_plans SET status = ?, closed_on = ?,"
        " forfeited_cents = ?, refund_cents = ?, notes = ? WHERE id = ?",
        (status, when.isoformat(), forfeit_cents, refund, note, plan["id"]),
    )
    result = get_plan(store, int(plan["id"]))
    result["refund_cents"] = refund
    result["forfeited_cents"] = forfeit_cents
    return result


def cancel_plan(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    on: str | date | None = None,
    note: str = "",
) -> dict[str, Any]:
    """Member walks away: half the deposit is forfeited."""
    if not note.strip():
        raise ValidationError("cancelling a layaway plan needs a note")
    when = parse_date(on, "cancellation date") if on else date.today()
    with store.write(actor, "layaway.cancel", "layaway_plan"):
        plan = get_plan(store, ref)
        if plan["status"] != "active":
            raise TransitionError(f"plan {plan['code']} is {plan['status']}")
        return _close_plan(
            store,
            actor,
            int(plan["id"]),
            status="cancelled",
            forfeit_cents=int(plan["deposit_cents"]) // 2,
            when=when,
            note=note.strip(),
        )


def mark_default(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    on: str | date | None = None,
    note: str = "",
) -> dict[str, Any]:
    """Default once an installment is past the default window.

    The whole deposit is forfeited, installment money is
    refunded, and the piece returns to the shelf.
    """
    when = parse_date(on, "default date") if on else date.today()
    with store.write(actor, "layaway.default", "layaway_plan"):
        plan = get_plan(store, ref)
        if plan["status"] != "active":
            raise TransitionError(f"plan {plan['code']} is {plan['status']}")
        overdue = [
            i
            for i in plan["installments"]
            if i["status"] != "paid"
            and parse_date(str(i["due_on"]))
            + timedelta(days=int(plan["default_after_days"]))
            < when
        ]
        if not overdue:
            raise TransitionError(
                f"plan {plan['code']} is not in default: no installment"
                f" is more than {plan['default_after_days']} days overdue"
            )
        return _close_plan(
            store,
            actor,
            int(plan["id"]),
            status="defaulted",
            forfeit_cents=int(plan["deposit_cents"]),
            when=when,
            note=note.strip()
            or f"installment {overdue[0]['seq']} unpaid since"
            f" {overdue[0]['due_on']}",
        )


# ----------------------------------------------------------------- reports


def due_soon(
    store: Store, *, on: str | date | None = None, within_days: int = 14
) -> list[dict[str, Any]]:
    when = parse_date(on, "report date") if on else date.today()
    require_range(within_days, 0, 365, "within days")
    rows = []
    for plan in list_plans(store, status="active"):
        for installment in plan["installments"]:
            if installment["status"] == "paid":
                continue
            due = parse_date(str(installment["due_on"]))
            if when <= due <= when + timedelta(days=within_days):
                rows.append(
                    {
                        "plan_code": plan["code"],
                        "member_code": plan["member_code"],
                        "piece_code": plan["piece_code"],
                        "seq": installment["seq"],
                        "due_on": installment["due_on"],
                        "remaining_cents": installment["remaining_cents"],
                        "days_until_due": (due - when).days,
                    }
                )
            break  # only the next unpaid installment per plan
    return sorted(rows, key=lambda row: str(row["due_on"]))


def overdue_report(
    store: Store, *, on: str | date | None = None
) -> list[dict[str, Any]]:
    """Overdue installments with days to default, worst first."""
    when = parse_date(on, "report date") if on else date.today()
    rows = []
    for plan in list_plans(store, status="active"):
        for installment in plan["installments"]:
            if installment["status"] == "paid":
                continue
            due = parse_date(str(installment["due_on"]))
            if due < when:
                rows.append(
                    {
                        "plan_code": plan["code"],
                        "member_code": plan["member_code"],
                        "piece_code": plan["piece_code"],
                        "seq": installment["seq"],
                        "due_on": installment["due_on"],
                        "remaining_cents": installment["remaining_cents"],
                        "days_overdue": (when - due).days,
                        "days_to_default": int(plan["default_after_days"])
                        - (when - due).days,
                        "in_default": (when - due).days
                        > int(plan["default_after_days"]),
                    }
                )
            break
    return sorted(rows, key=lambda row: -int(row["days_overdue"]))


def layaway_summary(store: Store, *, on: str | date | None = None) -> dict[str, Any]:
    plans = list_plans(store)
    by_status: dict[str, int] = {}
    for plan in plans:
        by_status[str(plan["status"])] = by_status.get(str(plan["status"]), 0) + 1
    active = [p for p in plans if p["status"] == "active"]
    return {
        "plans": len(plans),
        "by_status": by_status,
        "reserved_value_cents": sum(int(p["price_cents"]) for p in active),
        "outstanding_cents": sum(int(p["remaining_cents"]) for p in active),
        "collected_cents": sum(int(p["paid_cents"]) for p in plans),
        "late_fees_cents": sum(int(p["late_fees_cents"]) for p in plans),
        "forfeited_cents": sum(int(p["forfeited_cents"]) for p in plans),
        "refunded_cents": sum(int(p["refund_cents"]) for p in plans),
        "overdue": len(overdue_report(store, on=on)),
        "in_default": sum(
            1 for row in overdue_report(store, on=on) if row["in_default"]
        ),
    }
