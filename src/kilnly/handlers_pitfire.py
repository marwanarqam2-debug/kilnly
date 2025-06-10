"""CLI handlers for pit firing sites."""

from __future__ import annotations

import argparse
from typing import Any

from . import pitfire, render
from .store import Store

Result = tuple[Any, str]


def pitfire_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add-site":
        row = pitfire.add_site(
            store,
            actor,
            code=args.code,
            name=args.name,
            kind=args.kind,
            lining=args.lining,
            diameter_mm=args.diameter_mm,
            depth_mm=args.depth_mm,
            clearance_m=args.clearance_m,
            capacity_pieces=args.capacity_pieces,
            cleaning_interval_firings=args.cleaning_interval_firings,
            acquired_on=args.on or None,
        )
        return row, render.pitfire_site_line(row)
    if args.subcommand == "firing":
        row = pitfire.record_firing(
            store,
            actor,
            args.code,
            member_ref=args.member,
            fuel=args.fuel,
            fuel_kg_tenths=args.fuel_kg_tenths,
            pieces=args.pieces,
            ware_use=args.ware_use,
            peak_temp_c=args.peak_temp_c,
            duration_hours=args.duration_hours,
            weather=args.weather,
            wind=args.wind,
            outcome=args.outcome,
            on=args.on,
            note=args.note,
        )
        return row, render.pitfire_firing_line(row)
    if args.subcommand == "load":
        row = pitfire.load_check(store, args.code, pieces=args.pieces)
        return row, render.pitfire_load_line(row)
    if args.subcommand == "clean":
        row = pitfire.clean_site(store, actor, args.code, on=args.on, note=args.note)
        return row, render.pitfire_site_line(row)
    if args.subcommand == "status":
        row = pitfire.set_site_status(store, actor, args.code, status=args.status)
        return row, render.pitfire_site_line(row)
    if args.subcommand == "show":
        row = pitfire.get_site(store, args.code)
        return row, render.pitfire_site_line(row)
    if args.subcommand == "firings":
        rows = pitfire.list_firings(store, args.code, outcome=args.outcome)
        return rows, render.listing(
            [render.pitfire_firing_line(row) for row in rows], "no firings"
        )
    if args.subcommand == "list":
        rows = pitfire.list_sites(store, status=args.status, kind=args.kind)
        return rows, render.listing(
            [render.pitfire_site_line(row) for row in rows], "no sites"
        )
    if args.subcommand == "attention":
        rows = pitfire.sites_attention(store, on=args.on)
        return rows, render.listing(
            [render.pitfire_attention_line(row) for row in rows],
            "no site attention needed",
        )
    if args.subcommand == "report":
        report = pitfire.sites_report(store)
        return report, render.pitfire_report_text(report)
    summary = pitfire.sites_summary(store, on=args.on)
    return summary, render.pitfire_summary_text(summary)
