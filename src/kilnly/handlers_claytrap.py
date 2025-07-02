"""CLI handlers for clay traps."""

from __future__ import annotations

import argparse
from typing import Any

from . import claytrap, render
from .store import Store

Result = tuple[Any, str]


def claytrap_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add-claytrap":
        row = claytrap.add_claytrap(
            store,
            actor,
            code=args.code,
            name=args.name,
            capacity_litres=args.capacity_litres,
            chambers=args.chambers,
            material=args.material,
            sinks_served=args.sinks_served,
            service_interval_inspections=args.service_interval_inspections,
            acquired_on=args.on or None,
        )
        return row, render.claytrap_line(row)
    if args.subcommand == "inspect":
        row = claytrap.record_inspection(
            store,
            actor,
            args.code,
            member_ref=args.member,
            sediment_pct=args.sediment_pct,
            turbidity_ntu=args.turbidity_ntu,
            ph_tenths=args.ph_tenths,
            flow=args.flow,
            outcome=args.outcome,
            on=args.on,
            note=args.note,
        )
        return row, render.claytrap_inspection_line(row)
    if args.subcommand == "expected":
        row = claytrap.expected_capacity(
            sinks_served=args.sinks_served,
            daily_litres=args.daily_litres,
        )
        return row, render.claytrap_expected_line(row)
    if args.subcommand == "clean":
        row = claytrap.clean_claytrap(
            store,
            actor,
            args.code,
            on=args.on,
            sediment_kg_tenths=args.sediment_kg_tenths,
            disposal=args.disposal,
            note=args.note,
        )
        return row, render.claytrap_line(row)
    if args.subcommand == "status":
        row = claytrap.set_claytrap_status(store, actor, args.code, status=args.status)
        return row, render.claytrap_line(row)
    if args.subcommand == "show":
        row = claytrap.get_claytrap(store, args.code)
        return row, render.claytrap_line(row)
    if args.subcommand == "inspections":
        rows = claytrap.list_inspections(store, args.code, outcome=args.outcome)
        return rows, render.listing(
            [render.claytrap_inspection_line(row) for row in rows],
            "no inspections",
        )
    if args.subcommand == "list":
        rows = claytrap.list_claytraps(
            store, status=args.status, material=args.material
        )
        return rows, render.listing(
            [render.claytrap_line(row) for row in rows], "no clay traps"
        )
    if args.subcommand == "attention":
        rows = claytrap.claytraps_attention(store, on=args.on)
        return rows, render.listing(
            [render.claytrap_attention_line(row) for row in rows],
            "no clay trap attention needed",
        )
    if args.subcommand == "report":
        report = claytrap.claytraps_report(store)
        return report, render.claytrap_report_text(report)
    summary = claytrap.claytraps_summary(store, on=args.on)
    return summary, render.claytrap_summary_text(summary)
