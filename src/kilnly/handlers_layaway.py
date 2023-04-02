"""CLI handlers for layaway and installment plans."""

from __future__ import annotations

import argparse
from typing import Any

from . import layaway, render
from .store import Store
from .values import parse_money

Result = tuple[Any, str]


def layaway_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add":
        row = layaway.create_plan(
            store,
            actor,
            code=args.code,
            piece_ref=args.piece,
            member_ref=args.member,
            deposit_cents=parse_money(args.deposit, "deposit"),
            term_months=args.term,
            price_cents=parse_money(args.price) if args.price else 0,
            method=args.method,
            grace_days=args.grace_days,
            late_fee=float(args.late_fee),
            late_fee_cap_cents=(
                parse_money(args.late_fee_cap) if args.late_fee_cap else 2500
            ),
            default_after_days=args.default_after,
            on=args.on or None,
            notes=args.notes,
        )
        return row, render.layaway_plan_text(row)
    if args.subcommand == "show":
        row = layaway.get_plan(store, args.ref)
        return row, render.layaway_plan_text(row)
    if args.subcommand == "list":
        rows = layaway.list_plans(store, status=args.status, member_ref=args.member)
        return rows, render.listing(
            [render.layaway_plan_line(row) for row in rows],
            "no layaway plans",
        )
    if args.subcommand == "pay":
        row = layaway.record_payment(
            store,
            actor,
            args.ref,
            amount_cents=parse_money(args.amount, "payment amount"),
            method=args.method,
            on=args.on or None,
        )
        return row, render.layaway_plan_text(row)
    if args.subcommand == "cancel":
        row = layaway.cancel_plan(
            store, actor, args.ref, on=args.on or None, note=args.note
        )
        return row, render.layaway_plan_text(row)
    if args.subcommand == "default":
        row = layaway.mark_default(
            store, actor, args.ref, on=args.on or None, note=args.note
        )
        return row, render.layaway_plan_text(row)
    if args.subcommand == "due":
        rows = layaway.due_soon(store, on=args.on or None, within_days=args.within)
        return rows, render.listing(
            [render.layaway_due_line(row) for row in rows],
            "no installments due soon",
        )
    if args.subcommand == "overdue":
        rows = layaway.overdue_report(store, on=args.on or None)
        return rows, render.listing(
            [render.layaway_overdue_line(row) for row in rows],
            "no overdue installments",
        )
    summary = layaway.layaway_summary(store, on=args.on or None)
    return summary, render.layaway_summary_text(summary)
