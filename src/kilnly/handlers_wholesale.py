"""CLI handlers for wholesale accounts and orders."""

from __future__ import annotations

import argparse
from typing import Any

from . import render, wholesale
from .store import Store
from .values import parse_money

Result = tuple[Any, str]


def wholesale_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "account-add":
        row = wholesale.add_account(
            store,
            actor,
            code=args.code,
            name=args.name,
            kind=args.kind,
            contact=args.contact,
            email=args.email,
            base_discount=float(args.base_discount) if args.base_discount else 20.0,
            credit_limit_cents=(
                parse_money(args.credit_limit) if args.credit_limit else 0
            ),
            terms_days=args.terms_days,
            min_pieces=args.min_pieces,
            min_order_cents=parse_money(args.min_order) if args.min_order else 0,
            opened_on=args.opened or None,
            notes=args.notes,
        )
        return row, render.wholesale_account_line(row)
    if args.subcommand == "account-show":
        row = wholesale.get_account(store, args.ref)
        return row, render.wholesale_account_line(row)
    if args.subcommand == "account-list":
        rows = wholesale.list_accounts(store, status=args.status, kind=args.kind)
        return rows, render.listing(
            [render.wholesale_account_line(row) for row in rows],
            "no wholesale accounts",
        )
    if args.subcommand in ("account-hold", "account-reactivate", "account-close"):
        action = args.subcommand.removeprefix("account-")
        row = wholesale.change_account_status(
            store, actor, args.ref, action, note=args.note
        )
        return row, render.wholesale_account_line(row)
    if args.subcommand == "order-create":
        row = wholesale.create_order(
            store,
            actor,
            code=args.code,
            account_ref=args.account,
            placed_on=args.on or None,
            required_on=args.required or None,
            notes=args.notes,
        )
        return row, render.wholesale_order_text(row)
    if args.subcommand == "order-show":
        row = wholesale.get_order(store, args.ref)
        return row, render.wholesale_order_text(row)
    if args.subcommand == "order-list":
        rows = wholesale.list_orders(
            store, status=args.status, account_ref=args.account
        )
        return rows, render.listing(
            [render.wholesale_order_line(row) for row in rows],
            "no wholesale orders",
        )
    if args.subcommand == "order-add-piece":
        row = wholesale.add_piece(store, actor, args.ref, piece_ref=args.piece)
        return row, render.wholesale_order_line(row)
    if args.subcommand == "order-remove-piece":
        row = wholesale.remove_piece(
            store, actor, args.ref, piece_ref=args.piece, note=args.note
        )
        return row, render.wholesale_order_line(row)
    if args.subcommand == "order-confirm":
        row = wholesale.confirm_order(store, actor, args.ref, on=args.on or None)
        return row, render.wholesale_order_text(row)
    if args.subcommand == "order-cancel":
        row = wholesale.cancel_order(store, actor, args.ref, note=args.note)
        return row, render.wholesale_order_line(row)
    if args.subcommand == "order-fulfil":
        row = wholesale.fulfil_order(store, actor, args.ref, on=args.on or None)
        return row, render.wholesale_order_text(row)
    if args.subcommand == "order-return":
        row = wholesale.return_piece(
            store,
            actor,
            args.ref,
            piece_ref=args.piece,
            condition=args.condition,
            on=args.on or None,
            note=args.note,
        )
        return row, render.wholesale_order_text(row)
    if args.subcommand == "invoice-show":
        row = wholesale.get_invoice(store, args.ref)
        return row, render.wholesale_invoice_line(row)
    if args.subcommand == "invoice-list":
        rows = wholesale.list_invoices(
            store, status=args.status, account_ref=args.account
        )
        return rows, render.listing(
            [render.wholesale_invoice_line(row) for row in rows],
            "no wholesale invoices",
        )
    if args.subcommand == "invoice-pay":
        row = wholesale.record_payment(
            store,
            actor,
            args.ref,
            amount_cents=parse_money(args.amount),
            method=args.method,
            on=args.on or None,
        )
        return row, render.wholesale_invoice_line(row)
    if args.subcommand == "statement":
        row = wholesale.statement(store, args.ref, on=args.on or None)
        return row, render.wholesale_statement_text(row)
    if args.subcommand == "overdue":
        rows = wholesale.overdue_invoices(store, on=args.on or None)
        return rows, render.listing(
            [render.wholesale_invoice_line(row) for row in rows],
            "no overdue wholesale invoices",
        )
    if args.subcommand == "makers":
        rows = wholesale.maker_payouts(store)
        return rows, render.listing(
            [render.wholesale_maker_line(row) for row in rows],
            "no wholesale maker payouts",
        )
    summary = wholesale.wholesale_summary(store, on=args.on or None)
    return summary, render.wholesale_summary_text(summary)
