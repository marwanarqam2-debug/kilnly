"""CLI handlers for kiln loads."""

from __future__ import annotations

import argparse
from typing import Any

from . import loads, render
from .store import Store

Result = tuple[Any, str]


def load_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add":
        load = loads.add_load(
            store,
            actor,
            code=args.code,
            kiln_ref=args.kiln,
            schedule_ref=args.schedule,
            planned_on=args.on or None,
        )
        return load, render.load_text(load)
    if args.subcommand == "add-piece":
        load = loads.add_piece(
            store,
            actor,
            args.ref,
            piece_ref=args.piece,
            shelf_no=args.shelf,
            on=args.on or None,
        )
        return load, render.load_text(load)
    if args.subcommand == "remove-piece":
        load = loads.remove_piece(store, actor, args.ref, piece_ref=args.piece)
        return load, render.load_text(load)
    if args.subcommand == "show":
        load = loads.get_load(store, args.ref)
        return load, render.load_text(load)
    if args.subcommand == "list":
        rows = loads.list_loads(store, status=args.status, kiln_ref=args.kiln)
        return rows, render.listing([render.load_line(row) for row in rows], "no loads")
    if args.subcommand == "ready":
        load = loads.mark_ready(store, actor, args.ref)
        return load, render.load_text(load)
    if args.subcommand == "cancel":
        load = loads.cancel_load(store, actor, args.ref)
        return load, render.load_text(load)
    if args.subcommand == "calendar":
        rows = loads.firing_calendar(
            store, on=args.on or None, days=args.days, kiln_ref=args.kiln
        )
        return rows, render.listing(
            [render.calendar_line(row) for row in rows], "no kilns"
        )
    if args.subcommand == "plan":
        plan = loads.plan_load(
            store,
            kiln_ref=args.kiln,
            schedule_ref=args.schedule,
            piece_refs=args.pieces,
            on=args.on or None,
        )
        return plan, render.load_plan_text(plan)
    if args.subcommand == "packing":
        report = loads.packing_report(store, args.ref)
        return report, render.packing_text(report)
    invoices = loads.invoice_fees(store, actor, args.ref)
    return invoices, render.listing(
        [render.invoice_line(invoice) for invoice in invoices],
        "no firing fees to invoice",
    )
