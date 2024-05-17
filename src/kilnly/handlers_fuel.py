"""CLI handlers for propane fuel tanks."""

from __future__ import annotations

import argparse
from typing import Any

from . import fuel, render
from .store import Store

Result = tuple[Any, str]


def fuel_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add":
        row = fuel.add_tank(
            store,
            actor,
            code=args.code,
            kiln_ref=args.kiln,
            capacity_tenths_kg=args.capacity_tenths_kg,
            level_tenths_kg=args.level_tenths_kg,
            supplier=args.supplier,
            installed_on=args.installed_on,
            last_hydro_on=args.last_hydro_on or None,
            hydro_interval_days=args.hydro_interval_days,
            note=args.note,
        )
        return row, render.tank_line(row)
    if args.subcommand == "deliver":
        row = fuel.deliver(
            store,
            actor,
            args.code,
            amount_tenths_kg=args.amount_tenths_kg,
            price_cents=args.price_cents,
            on=args.on,
            note=args.note,
        )
        return row, render.fuel_event_line(row)
    if args.subcommand == "reading":
        row = fuel.record_reading(
            store,
            actor,
            args.code,
            level_tenths_kg=args.level_tenths_kg,
            leak_check_ok=not args.leak_failed,
            on=args.on,
            note=args.note,
        )
        return row, render.fuel_reading_line(row)
    if args.subcommand == "hydro":
        row = fuel.record_hydro(store, actor, args.code, on=args.on)
        return row, render.tank_line(row)
    if args.subcommand == "retire":
        row = fuel.retire_tank(store, actor, args.code, on=args.on)
        return row, render.tank_line(row)
    if args.subcommand == "show":
        row = fuel.get_tank(store, args.code)
        return row, render.tank_line(row)
    if args.subcommand == "list":
        rows = fuel.list_tanks(store, status=args.status, kiln_ref=args.kiln)
        return rows, render.listing(
            [render.tank_line(row) for row in rows], "no fuel tanks"
        )
    if args.subcommand == "history":
        rows = fuel.list_events(store, args.code)
        return rows, render.listing(
            [render.fuel_event_line(row) for row in rows], "no fuel events"
        )
    if args.subcommand == "attention":
        rows = fuel.fuel_attention(store, on=args.on)
        return rows, render.listing(
            [render.tank_attention_line(row) for row in rows],
            "no fuel attention needed",
        )
    if args.subcommand == "report":
        report = fuel.burn_report(store)
        return report, render.burn_report_text(report)
    summary = fuel.fuel_summary(store, on=args.on)
    return summary, render.fuel_summary_text(summary)
