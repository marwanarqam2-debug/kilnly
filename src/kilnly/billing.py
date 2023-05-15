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

from . import members
from .errors import (
    ConflictError,
    NotFoundError,
    TransitionError,
    ValidationError,
)
from .store import Store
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
    total = sum(int(line["amount_cents"]) for line in lines)
    paid = sum(int(payment["amount_cents"]) for payment in payments)
    member = members.get_member(store, int(row["member_id"]))
    return {
        **row,
        "member_code": member["code"],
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
        "SELECT i.id FROM invoices i"  # noqa: S608
        f"{where} ORDER BY i.id",
        tuple(params),
    )
    return [get_invoice(store, int(row["id"])) for row in rows]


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
