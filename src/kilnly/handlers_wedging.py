"""CLI handlers for wedging stations."""

from __future__ import annotations

import argparse
from typing import Any

from . import render, wedging
from .store import Store

Result = tuple[Any, str]


def wedging_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add-station":
        row = wedging.add_station(
            store,
            actor,
            code=args.code,
            name=args.name,
            surface=args.surface,
            renewal_interval_kg=args.renewal_interval_kg,
            wire_cutter=not args.no_wire,
            installed_on=args.on or None,
        )
        return row, render.wedging_station_line(row)
    if args.subcommand == "session":
        row = wedging.record_session(
            store,
            actor,
            args.code,
            member_ref=args.member,
            clay_name=args.clay_name,
            method=args.method,
            purpose=args.purpose,
            input_grams=args.input_grams,
            output_grams=args.output_grams,
            moisture_before_tenths=args.moisture_before_tenths,
            moisture_after_tenths=args.moisture_after_tenths,
            cuts=args.cuts,
            air_pockets=args.air_pockets,
            minutes=args.minutes,
            on=args.on,
            note=args.note,
        )
        return row, render.wedging_session_line(row)
    if args.subcommand == "renew":
        row = wedging.renew_surface(store, actor, args.code, on=args.on, note=args.note)
        return row, render.wedging_station_line(row)
    if args.subcommand == "status":
        row = wedging.set_station_status(store, actor, args.code, status=args.status)
        return row, render.wedging_station_line(row)
    if args.subcommand == "show":
        row = wedging.get_station(store, args.code)
        return row, render.wedging_station_line(row)
    if args.subcommand == "sessions":
        rows = wedging.list_sessions(store, args.code, method=args.method)
        return rows, render.listing(
            [render.wedging_session_line(row) for row in rows], "no sessions"
        )
    if args.subcommand == "list":
        rows = wedging.list_stations(store, status=args.status)
        return rows, render.listing(
            [render.wedging_station_line(row) for row in rows], "no wedging stations"
        )
    if args.subcommand == "attention":
        rows = wedging.wedging_attention(store, on=args.on)
        return rows, render.listing(
            [render.wedging_attention_line(row) for row in rows],
            "no wedging attention needed",
        )
    if args.subcommand == "report":
        report = wedging.wedging_report(store)
        return report, render.wedging_report_text(report)
    summary = wedging.wedging_summary(store, on=args.on)
    return summary, render.wedging_summary_text(summary)
