"""Invoicing core shared by every chargeable studio event.

An invoice belongs to a member and moves draft -> issued ->
part_paid -> paid, or draft/issued -> void when nothing has been
paid. Lines are added while draft; a line sourced from a domain
event (a firing fee, a shelf rental, a commission deposit) carries
its (source_type, source_id) and the UNIQUE constraint makes
double-charging the same event impossible even under retries.
Totals are always computed from lines and payments, never stored,
so they cannot drift.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from typing import Any

from . import members, periods
from .errors import (
    ConflictError,
    NotFoundError,
    TransitionError,
    ValidationError,
)
from .store import Store, grouped_rows, rows_by_id
from .values import now_iso, parse_date, require_choice, require_text

PAYMENT_METHODS = ("cash", "card", "transfer", "gift_card", "firing_credit")
STATUSES = ("draft", "issued", "part_paid", "paid", "void")


def create_invoice(
    store: Store, actor: str, *, member_ref: str | int
) -> dict[str, Any]:
    with store.write(actor, "invoice.create", "invoice"):
        member = members.get_member(store, member_ref)
        cursor = store.conn.execute(
            "INSERT INTO invoices (member_id, status, created_at)"
            " VALUES (?, 'draft', ?)",
            (member["id"], now_iso()),
        )
        invoice_id = int(cursor.lastrowid or 0)
    return get_invoice(store, invoice_id)


def get_invoice(store: Store, invoice_id: int) -> dict[str, Any]:
    row = store.one("SELECT * FROM invoices WHERE id = ?", (invoice_id,))
    if row is None:
        raise NotFoundError(f"invoice not found: {invoice_id}")
    lines = store.all(
        "SELECT * FROM invoice_lines WHERE invoice_id = ? ORDER BY id",
        (invoice_id,),
    )
    payments = store.all(
        "SELECT * FROM payments WHERE invoice_id = ? ORDER BY id",
        (invoice_id,),
    )
    member = members.get_member(store, int(row["member_id"]))
    return _decorate(row, str(member["code"]), lines, payments)


def _decorate(
    row: dict[str, Any],
    member_code: str,
    lines: list[dict[str, Any]],
    payments: list[dict[str, Any]],
) -> dict[str, Any]:
    total = sum(int(line["amount_cents"]) for line in lines)
    paid = sum(int(payment["amount_cents"]) for payment in payments)
    return {
        **row,
        "member_code": member_code,
        "lines": lines,
        "payments": payments,
        "total_cents": total,
        "paid_cents": paid,
        "balance_cents": total - paid,
    }


def list_invoices(
    store: Store, *, status: str = "", member_ref: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("i.status = ?")
        params.append(require_choice(status, STATUSES, "invoice status"))
    if member_ref:
        member = members.get_member(store, member_ref)
        clauses.append("i.member_id = ?")
        params.append(member["id"])
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        "SELECT i.* FROM invoices i"  # noqa: S608
        f"{where} ORDER BY i.id",
        tuple(params),
    )
    ids = [int(row["id"]) for row in rows]
    lines = grouped_rows(
        store, "invoice_lines", "invoice_id", ids, frozenset({"invoice_id"})
    )
    payments = grouped_rows(
        store, "payments", "invoice_id", ids, frozenset({"invoice_id"})
    )
    member_rows = rows_by_id(store, "members", [int(row["member_id"]) for row in rows])
    return [
        _decorate(
            row,
            str(member_rows[int(row["member_id"])]["code"]),
            lines[int(row["id"])],
            payments[int(row["id"])],
        )
        for row in rows
    ]


def add_line(
    store: Store,
    actor: str,
    *,
    invoice_id: int,
    description: str,
    amount_cents: int,
    source_type: str = "manual",
    source_id: int | None = None,
) -> dict[str, Any]:
    description = require_text(description, "line description")
    source_type = require_text(source_type, "source type")
    if amount_cents < 0:
        raise ValidationError("line amount must not be negative")
    try:
        with store.write(
            actor,
            "invoice.add_line",
            "invoice",
            invoice_id,
            {"source_type": source_type, "source_id": source_id},
        ):
            invoice = get_invoice(store, invoice_id)
            if invoice["status"] != "draft":
                raise TransitionError(
                    f"cannot add lines to a {invoice['status']} invoice"
                )
            store.conn.execute(
                "INSERT INTO invoice_lines (invoice_id, source_type,"
                " source_id, description, amount_cents)"
                " VALUES (?, ?, ?, ?, ?)",
                (invoice_id, source_type, source_id, description, amount_cents),
            )
    except sqlite3.IntegrityError as exc:
        if "UNIQUE constraint failed" in str(exc):
            raise ConflictError(
                f"{source_type} #{source_id} is already invoiced"
            ) from exc
        raise ValidationError(f"constraint violated: {exc}") from exc
    return get_invoice(store, invoice_id)


def issue_invoice(
    store: Store,
    actor: str,
    invoice_id: int,
    *,
    issued_on: str | date | None = None,
    terms_days: int = 14,
) -> dict[str, Any]:
    if terms_days < 0:
        raise ValidationError("terms days must not be negative")
    issued = parse_date(issued_on, "issued date") if issued_on else date.today()
    with store.write(actor, "invoice.issue", "invoice", invoice_id):
        invoice = get_invoice(store, invoice_id)
        if invoice["status"] != "draft":
            raise TransitionError(f"cannot issue a {invoice['status']} invoice")
        if not invoice["lines"]:
            raise TransitionError("cannot issue an invoice with no lines")
        periods.require_open(store, issued, "issue an invoice")
        due = issued + timedelta(days=terms_days)
        store.conn.execute(
            "UPDATE invoices SET status = 'issued', issued_on = ?,"
            " due_on = ? WHERE id = ?",
            (issued.isoformat(), due.isoformat(), invoice_id),
        )
    return get_invoice(store, invoice_id)


def record_payment(
    store: Store,
    actor: str,
    invoice_id: int,
    *,
    amount_cents: int,
    method: str = "cash",
    paid_on: str | date | None = None,
) -> dict[str, Any]:
    method = require_choice(method, PAYMENT_METHODS, "payment method")
    if amount_cents <= 0:
        raise ValidationError("payment amount must be positive")
    paid_date = parse_date(paid_on, "paid date") if paid_on else date.today()
    with store.write(
        actor,
        "invoice.pay",
        "invoice",
        invoice_id,
        {"amount_cents": amount_cents, "method": method},
    ):
        invoice = get_invoice(store, invoice_id)
        if invoice["status"] not in ("issued", "part_paid"):
            raise TransitionError(f"cannot pay a {invoice['status']} invoice")
        periods.require_open(store, paid_date, "record a payment")
        if amount_cents > invoice["balance_cents"]:
            raise ConflictError(
                "payment exceeds the outstanding balance"
                f" ({invoice['balance_cents']} cents)"
            )
        store.conn.execute(
            "INSERT INTO payments (invoice_id, amount_cents, method,"
            " paid_on, created_at) VALUES (?, ?, ?, ?, ?)",
            (invoice_id, amount_cents, method, paid_date.isoformat(), now_iso()),
        )
        settled = amount_cents == invoice["balance_cents"]
        store.conn.execute(
            "UPDATE invoices SET status = ? WHERE id = ?",
            ("paid" if settled else "part_paid", invoice_id),
        )
    return get_invoice(store, invoice_id)


def void_invoice(store: Store, actor: str, invoice_id: int) -> dict[str, Any]:
    with store.write(actor, "invoice.void", "invoice", invoice_id):
        invoice = get_invoice(store, invoice_id)
        if invoice["status"] not in ("draft", "issued"):
            raise TransitionError(f"cannot void a {invoice['status']} invoice")
        if invoice["payments"]:
            raise TransitionError("cannot void an invoice with payments")
        store.conn.execute(
            "UPDATE invoices SET status = 'void' WHERE id = ?", (invoice_id,)
        )
    return get_invoice(store, invoice_id)


def member_balance(store: Store, member_ref: str | int) -> dict[str, Any]:
    member = members.get_member(store, member_ref)
    invoices = [
        invoice
        for invoice in list_invoices(store, member_ref=str(member["id"]))
        if invoice["status"] in ("issued", "part_paid")
    ]
    return {
        "member_code": member["code"],
        "open_invoices": len(invoices),
        "balance_cents": sum(int(i["balance_cents"]) for i in invoices),
    }


def charge_invoice(
    store: Store, source_type: str, source_id: int
) -> dict[str, Any] | None:
    """The invoice carrying a sourced charge, if it was invoiced yet.

    Domain modules use this to answer "was this event charged, and
    has it been paid?" without each re-implementing the lookup; the
    UNIQUE (source_type, source_id) constraint guarantees at most one.
    """
    row = store.one(
        "SELECT invoice_id FROM invoice_lines"
        " WHERE source_type = ? AND source_id = ?",
        (source_type, source_id),
    )
    if row is None:
        return None
    return get_invoice(store, int(row["invoice_id"]))


def charge_invoices(
    store: Store, source_type: str, source_ids: list[int]
) -> dict[int, dict[str, Any] | None]:
    """charge_invoice for many sources at once, keyed by source id.

    List views decorate every row with its charge invoice; resolving
    those one row at a time (line lookup plus a full get_invoice each)
    is the N+1 this replaces. Every requested id is present in the
    result, mapped to the same dict charge_invoice would return, or
    None when that source was never invoiced.
    """
    unique = sorted(set(source_ids))
    result: dict[int, dict[str, Any] | None] = {key: None for key in unique}
    if not unique:
        return result
    marks = ", ".join("?" for _ in unique)
    links = store.all(
        "SELECT source_id, invoice_id FROM invoice_lines"  # noqa: S608
        f" WHERE source_type = ? AND source_id IN ({marks})",
        (source_type, *unique),
    )
    if not links:
        return result
    invoice_ids = [int(link["invoice_id"]) for link in links]
    invoice_rows = rows_by_id(store, "invoices", invoice_ids)
    lines = grouped_rows(
        store, "invoice_lines", "invoice_id", invoice_ids, frozenset({"invoice_id"})
    )
    payments = grouped_rows(
        store, "payments", "invoice_id", invoice_ids, frozenset({"invoice_id"})
    )
    member_rows = rows_by_id(
        store,
        "members",
        [int(row["member_id"]) for row in invoice_rows.values()],
    )
    decorated = {
        invoice_id: _decorate(
            row,
            str(member_rows[int(row["member_id"])]["code"]),
            lines[invoice_id],
            payments[invoice_id],
        )
        for invoice_id, row in invoice_rows.items()
    }
    for link in links:
        result[int(link["source_id"])] = decorated[int(link["invoice_id"])]
    return result


def charge_state(invoice: dict[str, Any] | None) -> str:
    """not_invoiced / invoiced / paid / void for a sourced charge."""
    if invoice is None:
        return "not_invoiced"
    if invoice["status"] == "paid":
        return "paid"
    if invoice["status"] == "void":
        return "void"
    return "invoiced"


def charge_paid_cents(invoice: dict[str, Any] | None) -> int:
    """Cents actually paid against a sourced charge's invoice.

    Domain modules raise one invoice per chargeable job (its firing
    fee and storage fee lines together), so the invoice's paid total
    is what has been settled toward that job.
    """
    if invoice is None or invoice["status"] == "void":
        return 0
    total = int(invoice["total_cents"])
    if total <= 0:
        return 0
    return int(invoice["paid_cents"])


# Aging buckets by days past due_on; "current" is not yet due.
AGING_BUCKETS = ("current", "days_1_30", "days_31_60", "days_61_90", "over_90")


def _aging_bucket(days_overdue: int) -> str:
    if days_overdue <= 0:
        return "current"
    if days_overdue <= 30:
        return "days_1_30"
    if days_overdue <= 60:
        return "days_31_60"
    if days_overdue <= 90:
        return "days_61_90"
    return "over_90"


def pack_is_spendable(pack: dict[str, Any], when: date) -> bool:
    """The one spendable-credit rule: active, paid for, unexpired.

    It lives in billing, the lower layer, because credits imports
    billing to invoice packs; credits.member_balance and the FIFO
    draw both call this predicate, and spendable_credit_cents below
    is its set-based form for every member at once. One rule, two
    shapes, no copy to drift.
    """
    return (
        pack["status"] == "active"
        and int(pack["balance_cents"]) > 0
        and pack["invoice_status"] == "paid"
        and parse_date(str(pack["expires_on"])) >= when
    )


def spendable_credit_cents(store: Store, when: date) -> dict[int, int]:
    """Firing credit each member could spend today, by member id.

    The set-based form of pack_is_spendable (active, unexpired, pack
    invoice paid) for every member in one query.
    """
    rows = store.all(
        "SELECT p.member_id AS member_id,"
        " COALESCE(SUM(l.amount_cents), 0) AS balance_cents"
        " FROM credit_packs p"
        " JOIN credit_ledger l ON l.pack_id = p.id"
        " JOIN invoice_lines il ON il.source_type = 'credit_pack'"
        "  AND il.source_id = p.id"
        " JOIN invoices i ON i.id = il.invoice_id AND i.status = 'paid'"
        " WHERE p.status = 'active' AND p.expires_on >= ?"
        " GROUP BY p.member_id",
        (when.isoformat(),),
    )
    return {int(row["member_id"]): max(0, int(row["balance_cents"])) for row in rows}


def arrears_aging(
    store: Store,
    *,
    on: str | date | None = None,
    member_ref: str = "",
) -> list[dict[str, Any]]:
    """Consolidated member statement: what is owed, how stale, next step.

    Open invoices (issued or part-paid) are aged by days past their
    due date into current / 1-30 / 31-60 / 61-90 / over-90 buckets;
    draft invoices are reported separately as unbilled, because the
    member cannot pay a bill the studio has not sent. Spendable
    firing credit is netted against the balance so the statement
    shows the member's true position, and the next action follows
    the oldest bucket: credit that covers the arrears is applied
    before anyone is chased for cash. Members with nothing open,
    unbilled or in credit are omitted. Worst arrears first.
    """
    when = parse_date(on, "report date") if on else date.today()
    clauses = ["i.status IN ('draft', 'issued', 'part_paid')"]
    params: list[Any] = []
    if member_ref:
        clauses.append("i.member_id = ?")
        params.append(int(members.get_member(store, member_ref)["id"]))
    rows = store.all(
        "SELECT i.id, i.member_id, i.status, i.issued_on, i.due_on,"  # noqa: S608
        " m.code AS member_code, m.name AS member_name,"
        " COALESCE((SELECT SUM(amount_cents) FROM invoice_lines"
        "  WHERE invoice_id = i.id), 0) AS total_cents,"
        " COALESCE((SELECT SUM(amount_cents) FROM payments"
        "  WHERE invoice_id = i.id), 0) AS paid_cents"
        " FROM invoices i JOIN members m ON m.id = i.member_id"
        f" WHERE {' AND '.join(clauses)} ORDER BY i.due_on, i.id",
        tuple(params),
    )
    credit = spendable_credit_cents(store, when)
    by_member: dict[int, dict[str, Any]] = {}
    for row in rows:
        balance = int(row["total_cents"]) - int(row["paid_cents"])
        if row["status"] != "draft" and balance <= 0:
            continue
        entry = by_member.setdefault(
            int(row["member_id"]),
            {
                "member_code": row["member_code"],
                "member_name": row["member_name"],
                "on_date": when.isoformat(),
                "open_invoices": 0,
                "draft_invoices": 0,
                "unbilled_cents": 0,
                "balance_cents": 0,
                "overdue_cents": 0,
                "buckets": {bucket: 0 for bucket in AGING_BUCKETS},
                "oldest_due_on": None,
                "max_days_overdue": 0,
                "invoices": [],
            },
        )
        if row["status"] == "draft":
            entry["draft_invoices"] += 1
            entry["unbilled_cents"] += int(row["total_cents"])
            bucket = "draft"
            days_overdue = 0
        else:
            due = parse_date(str(row["due_on"])) if row["due_on"] else when
            days_overdue = (when - due).days
            bucket = _aging_bucket(days_overdue)
            entry["open_invoices"] += 1
            entry["balance_cents"] += balance
            entry["buckets"][bucket] += balance
            if days_overdue > 0:
                entry["overdue_cents"] += balance
                entry["max_days_overdue"] = max(
                    int(entry["max_days_overdue"]), days_overdue
                )
            if entry["oldest_due_on"] is None or str(row["due_on"]) < str(
                entry["oldest_due_on"]
            ):
                entry["oldest_due_on"] = row["due_on"]
        entry["invoices"].append(
            {
                "invoice_id": int(row["id"]),
                "status": row["status"],
                "issued_on": row["issued_on"],
                "due_on": row["due_on"],
                "total_cents": int(row["total_cents"]),
                "paid_cents": int(row["paid_cents"]),
                "balance_cents": balance,
                "bucket": bucket,
                "days_overdue": max(0, days_overdue),
            }
        )
    # Members holding spendable credit but owing nothing still get a
    # statement line: the studio owes them firings.
    if not member_ref:
        for member_id, cents in credit.items():
            if cents > 0 and member_id not in by_member:
                member = members.get_member(store, member_id)
                by_member[member_id] = {
                    "member_code": member["code"],
                    "member_name": member["name"],
                    "on_date": when.isoformat(),
                    "open_invoices": 0,
                    "draft_invoices": 0,
                    "unbilled_cents": 0,
                    "balance_cents": 0,
                    "overdue_cents": 0,
                    "buckets": {bucket: 0 for bucket in AGING_BUCKETS},
                    "oldest_due_on": None,
                    "max_days_overdue": 0,
                    "invoices": [],
                }
    statements = []
    for member_id, entry in by_member.items():
        spendable = credit.get(member_id, 0)
        entry["spendable_credit_cents"] = spendable
        entry["net_due_cents"] = int(entry["balance_cents"]) - spendable
        buckets: dict[str, int] = entry["buckets"]
        overdue = int(entry["overdue_cents"])
        if overdue > 0 and spendable >= overdue:
            action = "apply firing credit to the overdue balance"
            severity = "watch"
        elif buckets["over_90"] > 0:
            action = "escalate: suspend firing privileges until settled"
            severity = "critical"
        elif buckets["days_61_90"] > 0:
            action = "final reminder before suspending privileges"
            severity = "high"
        elif buckets["days_31_60"] > 0:
            action = "chase payment; oldest invoice over a month late"
            severity = "high"
        elif buckets["days_1_30"] > 0:
            action = "send a payment reminder"
            severity = "watch"
        elif int(entry["balance_cents"]) > 0:
            action = "await due date"
            severity = "ok"
        elif int(entry["unbilled_cents"]) > 0:
            action = "issue the draft invoice(s)"
            severity = "watch"
        else:
            action = "in credit; no action"
            severity = "ok"
        entry["next_action"] = action
        entry["severity"] = severity
        statements.append(entry)
    return sorted(
        statements,
        key=lambda row: (
            -int(row["overdue_cents"]),
            -int(row["balance_cents"]),
            str(row["member_code"]),
        ),
    )


def _sum_cents(store: Store, sql: str) -> int:
    row = store.one(sql, ())
    return int(row["total"]) if row and row["total"] is not None else 0


# Expected collection share by invoice age, in tenths of face value:
# money already overdue is worth less than money not yet due, and the
# forecast says so instead of promising the full ledger.
COLLECTION_TENTHS = {
    "current": 1000,
    "days_1_30": 900,
    "days_31_60": 750,
    "days_61_90": 500,
    "over_90": 250,
}


def _week_index(when: date, due: date, weeks: int) -> int:
    """0 = overdue or due this week; weeks = beyond the horizon."""
    days = (due - when).days
    if days <= 0:
        return 0
    return min(weeks, (days - 1) // 7) if days > 7 else 0


def cashflow_forecast(
    store: Store,
    *,
    on: str | date | None = None,
    weeks: int = 8,
) -> dict[str, Any]:
    """What cash should arrive, week by week, and what is owed back.

    Inflows are everything already earned or contracted but not yet
    collected: open member invoices and wholesale invoices at their
    due dates, layaway installments still unpaid (with unpaid late
    fees), commission balances not yet invoiced at the commission
    due date, and membership charges raised but not yet invoiced.
    Anything already invoiced is counted once, as an invoice, never
    again as its underlying event. Overdue money lands in week 0
    but is haircut by age — a 90-day debt is not forecast at face
    value. Against the inflows stand the studio's own liabilities:
    gift-card balances, spendable firing credit and residency
    deposits held. The verdict compares expected inflow inside the
    horizon with those liabilities.
    """
    when = parse_date(on, "report date") if on else date.today()
    if weeks < 1 or weeks > 26:
        raise ValidationError("weeks must be between 1 and 26")
    buckets: list[dict[str, Any]] = []
    for index in range(weeks + 1):
        start = when + timedelta(days=7 * index)
        buckets.append(
            {
                "week": index,
                "starts_on": start.isoformat(),
                "member_invoices_cents": 0,
                "wholesale_cents": 0,
                "layaway_cents": 0,
                "commissions_cents": 0,
                "membership_cents": 0,
                "face_cents": 0,
                "expected_cents": 0,
                "items": 0,
            }
        )

    def add(due: date, field: str, cents: int, expected: int) -> None:
        if cents <= 0:
            return
        bucket = buckets[_week_index(when, due, weeks)]
        bucket[field] = int(bucket[field]) + cents
        bucket["face_cents"] = int(bucket["face_cents"]) + cents
        bucket["expected_cents"] = int(bucket["expected_cents"]) + expected
        bucket["items"] = int(bucket["items"]) + 1

    def expected_for(due: date, cents: int) -> int:
        bucket = _aging_bucket((when - due).days)
        return cents * COLLECTION_TENTHS[bucket] // 1000

    invoice_rows = store.all(
        "SELECT i.due_on AS due_on,"
        " COALESCE((SELECT SUM(amount_cents) FROM invoice_lines"
        "  WHERE invoice_id = i.id), 0)"
        " - COALESCE((SELECT SUM(amount_cents) FROM payments"
        "  WHERE invoice_id = i.id), 0) AS balance_cents"
        " FROM invoices i WHERE i.status IN ('issued', 'part_paid')"
        " AND NOT EXISTS (SELECT 1 FROM invoice_lines l"
        "  WHERE l.invoice_id = i.id"
        "  AND l.source_type = 'layaway_installment')",
        (),
    )
    for row in invoice_rows:
        due = parse_date(str(row["due_on"])) if row["due_on"] else when
        cents = int(row["balance_cents"])
        add(due, "member_invoices_cents", cents, expected_for(due, cents))

    wholesale_rows = store.all(
        "SELECT w.due_on AS due_on, w.total_cents - w.credit_cents"
        " - COALESCE((SELECT SUM(amount_cents) FROM wholesale_payments"
        "  WHERE invoice_id = w.id), 0) AS balance_cents"
        " FROM wholesale_invoices w"
        " WHERE w.status IN ('issued', 'part_paid')",
        (),
    )
    for row in wholesale_rows:
        due = parse_date(str(row["due_on"]))
        cents = int(row["balance_cents"])
        add(due, "wholesale_cents", cents, expected_for(due, cents))

    layaway_rows = store.all(
        "SELECT i.due_on AS due_on,"
        " i.amount_cents - i.paid_cents"
        " + i.late_fee_cents - i.late_fee_paid_cents AS balance_cents"
        " FROM layaway_installments i"
        " JOIN layaway_plans p ON p.id = i.plan_id"
        " WHERE p.status = 'active' AND i.status != 'paid'",
        (),
    )
    for row in layaway_rows:
        due = parse_date(str(row["due_on"]))
        cents = int(row["balance_cents"])
        add(due, "layaway_cents", cents, expected_for(due, cents))

    commission_rows = store.all(
        "SELECT c.due_on AS due_on,"
        " c.quoted_cents - c.deposit_cents AS balance_cents"
        " FROM commissions c"
        " WHERE c.status IN ('accepted', 'in_progress', 'ready')"
        " AND NOT EXISTS (SELECT 1 FROM invoice_lines l"
        "  WHERE l.source_type = 'commission_balance'"
        "  AND l.source_id = c.id)",
        (),
    )
    for row in commission_rows:
        due = parse_date(str(row["due_on"]))
        cents = int(row["balance_cents"])
        # Not yet invoiced, so the studio still has to deliver and
        # bill it: forecast at the current-invoice rate only once
        # the due date is inside the horizon.
        add(due, "commissions_cents", cents, expected_for(due, cents))

    membership_rows = store.all(
        "SELECT period, amount_cents FROM membership_charges" " WHERE status = 'due'",
        (),
    )
    for row in membership_rows:
        period = str(row["period"])
        try:
            due = date(int(period[:4]), int(period[5:7]), 1)
        except (ValueError, IndexError):
            due = when
        cents = int(row["amount_cents"])
        add(due, "membership_cents", cents, expected_for(due, cents))

    gift_card_cents = _sum_cents(
        store,
        "SELECT COALESCE(SUM(balance_cents), 0) AS total FROM gift_cards"
        " WHERE status = 'active'",
    )
    credit_cents = sum(spendable_credit_cents(store, when).values())
    deposit_cents = _sum_cents(
        store,
        "SELECT COALESCE(SUM(deposit_cents - deposit_refund_cents), 0)"
        " AS total FROM residencies WHERE status IN ('active', 'paused')",
    )
    liabilities = gift_card_cents + credit_cents + deposit_cents
    horizon = buckets[:weeks]
    face = sum(int(b["face_cents"]) for b in horizon)
    expected = sum(int(b["expected_cents"]) for b in horizon)
    overdue_face = int(buckets[0]["face_cents"])
    if expected >= liabilities and expected > 0:
        verdict = "covered"
    elif expected > 0:
        verdict = "tight"
    else:
        verdict = "no_inflow_forecast"
    cumulative = 0
    for bucket in buckets:
        cumulative += int(bucket["expected_cents"])
        bucket["cumulative_expected_cents"] = cumulative
    return {
        "on_date": when.isoformat(),
        "weeks": weeks,
        "buckets": buckets,
        "horizon_face_cents": face,
        "horizon_expected_cents": expected,
        "beyond_horizon_cents": int(buckets[weeks]["face_cents"]),
        "due_now_cents": overdue_face,
        "liabilities": {
            "gift_cards_cents": gift_card_cents,
            "firing_credit_cents": credit_cents,
            "residency_deposits_cents": deposit_cents,
            "total_cents": liabilities,
        },
        "coverage_tenths": (
            expected * 1000 // liabilities if liabilities > 0 else None
        ),
        "verdict": verdict,
    }
