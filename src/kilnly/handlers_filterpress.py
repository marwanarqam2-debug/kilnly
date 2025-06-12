"""CLI handlers for filter presses."""

from __future__ import annotations

import argparse
from typing import Any

from . import filterpress, render
from .store import Store

Result = tuple[Any, str]


def filterpress_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add-press":
        row = filterpress.add_press(
            store,
            actor,
            code=args.code,
            name=args.name,
            plates=args.plates,
            plate_mm=args.plate_mm,
            max_pressure_tenths=args.max_pressure_tenths,
            cloth=args.cloth,
            service_interval_cycles=args.service_interval_cycles,
            acquired_on=args.on or None,
        )
        return row, render.filterpress_press_line(row)
    if args.subcommand == "cycle":
        row = filterpress.record_cycle(
            store,
            actor,
            args.code,
            member_ref=args.member,
            clay_name=args.clay_name,
            slurry_litres_tenths=args.slurry_litres_tenths,
            solids_tenths=args.solids_tenths,
            pressure_tenths=args.pressure_tenths,
            minutes=args.minutes,
            cake_kg_tenths=args.cake_kg_tenths,
            cake_moisture_tenths=args.cake_moisture_tenths,
            outcome=args.outcome,
            on=args.on,
            note=args.note,
        )
        return row, render.filterpress_cycle_line(row)
    if args.subcommand == "expected":
        row = filterpress.expected_cake(
            slurry_litres_tenths=args.slurry_litres_tenths,
            solids_tenths=args.solids_tenths,
            cake_moisture_tenths=args.cake_moisture_tenths,
        )
        return row, render.filterpress_expected_line(row)
    if args.subcommand == "service":
        row = filterpress.service_press(
            store, actor, args.code, on=args.on, note=args.note
        )
        return row, render.filterpress_press_line(row)
    if args.subcommand == "status":
        row = filterpress.set_press_status(store, actor, args.code, status=args.status)
        return row, render.filterpress_press_line(row)
    if args.subcommand == "show":
        row = filterpress.get_press(store, args.code)
        return row, render.filterpress_press_line(row)
    if args.subcommand == "cycles":
        rows = filterpress.list_cycles(store, args.code, outcome=args.outcome)
        return rows, render.listing(
            [render.filterpress_cycle_line(row) for row in rows], "no cycles"
        )
    if args.subcommand == "list":
        rows = filterpress.list_presses(store, status=args.status, cloth=args.cloth)
        return rows, render.listing(
            [render.filterpress_press_line(row) for row in rows], "no presses"
        )
    if args.subcommand == "attention":
        rows = filterpress.presses_attention(store, on=args.on)
        return rows, render.listing(
            [render.filterpress_attention_line(row) for row in rows],
            "no press attention needed",
        )
    if args.subcommand == "report":
        report = filterpress.presses_report(store)
        return report, render.filterpress_report_text(report)
    summary = filterpress.presses_summary(store, on=args.on)
    return summary, render.filterpress_summary_text(summary)
