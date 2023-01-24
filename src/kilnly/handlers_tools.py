"""CLI handlers for the tool lending library."""

from __future__ import annotations

import argparse
from typing import Any

from . import render, tools
from .store import Store
from .values import parse_money

Result = tuple[Any, str]


def tool_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add":
        row = tools.add_tool(
            store,
            actor,
            code=args.code,
            name=args.name,
            kind=args.kind,
            condition=args.condition,
            replacement_cents=(
                parse_money(args.replacement) if args.replacement else 0
            ),
            loan_days=args.loan_days,
            daily_fine_cents=parse_money(args.daily_fine) if args.daily_fine else 0,
            acquired_on=args.acquired or None,
            last_serviced_on=args.last_serviced or None,
            service_interval_days=args.service_interval_days,
            notes=args.notes,
        )
        return row, render.tool_line(row)
    if args.subcommand == "show":
        row = tools.get_tool(store, args.ref)
        return row, render.tool_line(row)
    if args.subcommand == "list":
        rows = tools.list_tools(
            store, status=args.status, kind=args.kind, condition=args.condition
        )
        return rows, render.listing(
            [render.tool_line(row) for row in rows], "no tools registered"
        )
    if args.subcommand == "checkout":
        row = tools.checkout_tool(
            store,
            actor,
            code=args.code,
            tool_ref=args.tool,
            member_ref=args.member,
            on=args.on or None,
            notes=args.notes,
        )
        return row, render.tool_loan_line(row)
    if args.subcommand == "loan-show":
        row = tools.get_loan(store, args.ref)
        return row, render.tool_loan_line(row)
    if args.subcommand == "loans":
        rows = tools.list_loans(
            store, status=args.status, member_ref=args.member, tool_ref=args.tool
        )
        return rows, render.listing(
            [render.tool_loan_line(row) for row in rows], "no tool loans"
        )
    if args.subcommand == "renew":
        row = tools.renew_loan(store, actor, args.ref, on=args.on or None)
        return row, render.tool_loan_line(row)
    if args.subcommand == "return":
        row = tools.return_tool(
            store,
            actor,
            args.ref,
            condition_in=args.condition,
            on=args.on or None,
            note=args.note,
        )
        return row, render.tool_loan_line(row)
    if args.subcommand == "lost":
        row = tools.mark_lost(
            store, actor, args.ref, on=args.on or None, note=args.note
        )
        return row, render.tool_loan_line(row)
    if args.subcommand == "invoice":
        row = tools.invoice_loan(store, actor, args.ref, on=args.on or None)
        return row, render.tool_loan_line(row)
    if args.subcommand == "maintenance-start":
        row = tools.start_maintenance(store, actor, args.ref, note=args.note)
        return row, render.tool_line(row)
    if args.subcommand == "maintenance-complete":
        row = tools.complete_maintenance(
            store,
            actor,
            args.ref,
            condition=args.condition,
            on=args.on or None,
            note=args.note,
        )
        return row, render.tool_line(row)
    if args.subcommand == "retire":
        row = tools.retire_tool(store, actor, args.ref, note=args.note)
        return row, render.tool_line(row)
    if args.subcommand == "overdue":
        rows = tools.overdue_loans(store, on=args.on or None)
        return rows, render.listing(
            [render.tool_overdue_line(row) for row in rows], "no overdue tool loans"
        )
    if args.subcommand == "maintenance-due":
        rows = tools.maintenance_due(store, on=args.on or None)
        return rows, render.listing(
            [render.tool_line(row) for row in rows], "no tools due for maintenance"
        )
    summary = tools.tools_summary(store, on=args.on or None)
    return summary, render.tools_summary_text(summary)
