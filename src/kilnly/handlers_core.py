"""CLI handlers for members, clays, invoices and the audit trail.

A handler returns (data, text): data is JSON-serialisable for --json,
text is the human rendering. Mutating handlers take the actor from
the parsed arguments; the CLI guarantees it is present.
"""

from __future__ import annotations

import argparse
from typing import Any

from . import billing, clays, members, render
from .store import Store
from .values import format_money, parse_money

Result = tuple[Any, str]


def member_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add":
        member = members.add_member(
            store,
            actor,
            code=args.code,
            name=args.name,
            email=args.email,
            kind=args.kind,
            joined_on=args.joined or None,
        )
        return member, render.member_line(member)
    if args.subcommand == "show":
        member = members.get_member(store, args.ref)
        return member, render.member_line(member)
    if args.subcommand == "list":
        rows = members.list_members(store, status=args.status, kind=args.kind)
        return rows, render.listing(
            [render.member_line(row) for row in rows], "no members"
        )
    member = members.change_status(store, actor, args.ref, args.subcommand)
    return member, render.member_line(member)


def clay_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add":
        price = parse_money(args.price_per_kg) if args.price_per_kg else 0
        clay = clays.add_clay(
            store,
            actor,
            code=args.code,
            name=args.name,
            cone_min=args.cone_min,
            cone_max=args.cone_max,
            shrinkage=args.shrinkage,
            absorption=args.absorption,
            supplier=args.supplier,
            grog=args.grog,
            color=args.color,
            price_cents_per_kg=price,
        )
        return clay, render.clay_line(clay)
    if args.subcommand == "show":
        clay = clays.get_clay(store, args.ref)
        return clay, render.clay_line(clay)
    if args.subcommand == "list":
        rows = clays.list_clays(store, status=args.status, cone=args.cone)
        return rows, render.listing(
            [render.clay_line(row) for row in rows], "no clay bodies"
        )
    clay = clays.discontinue_clay(store, actor, args.ref)
    return clay, render.clay_line(clay)


def invoice_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "create":
        invoice = billing.create_invoice(store, actor, member_ref=args.member)
        return invoice, render.invoice_text(invoice)
    if args.subcommand == "add-line":
        invoice = billing.add_line(
            store,
            actor,
            invoice_id=args.invoice_id,
            description=args.description,
            amount_cents=parse_money(args.amount),
        )
        return invoice, render.invoice_text(invoice)
    if args.subcommand == "issue":
        invoice = billing.issue_invoice(
            store,
            actor,
            args.invoice_id,
            issued_on=args.on or None,
            terms_days=args.terms_days,
        )
        return invoice, render.invoice_text(invoice)
    if args.subcommand == "pay":
        invoice = billing.record_payment(
            store,
            actor,
            args.invoice_id,
            amount_cents=parse_money(args.amount),
            method=args.method,
            paid_on=args.on or None,
        )
        return invoice, render.invoice_text(invoice)
    if args.subcommand == "void":
        invoice = billing.void_invoice(store, actor, args.invoice_id)
        return invoice, render.invoice_text(invoice)
    if args.subcommand == "show":
        invoice = billing.get_invoice(store, args.invoice_id)
        return invoice, render.invoice_text(invoice)
    if args.subcommand == "list":
        rows = billing.list_invoices(store, status=args.status, member_ref=args.member)
        return rows, render.listing(
            [render.invoice_line(row) for row in rows], "no invoices"
        )
    if args.subcommand == "forecast":
        report = billing.cashflow_forecast(store, on=args.on or None, weeks=args.weeks)
        return report, render.cashflow_text(report)
    if args.subcommand == "aging":
        rows = billing.arrears_aging(store, on=args.on or None, member_ref=args.member)
        return rows, render.listing(
            [render.aging_line(row) for row in rows],
            "no member balances outstanding",
        )
    balance = billing.member_balance(store, args.member)
    text = (
        f"{balance['member_code']}: {balance['open_invoices']} open"
        f" invoice(s), balance {format_money(int(balance['balance_cents']))}"
    )
    return balance, text


def audit_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    rows = store.audit_trail(entity=args.entity, limit=args.limit)
    return rows, render.listing(
        [render.audit_line(row) for row in rows], "no audit entries"
    )
