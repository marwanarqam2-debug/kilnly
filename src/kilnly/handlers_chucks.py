"""CLI handlers for trimming chucks."""

from __future__ import annotations

import argparse
from typing import Any

from . import chucks, render
from .store import Store

Result = tuple[Any, str]


def chucks_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add-chuck":
        row = chucks.add_chuck(
            store,
            actor,
            code=args.code,
            name=args.name,
            kind=args.kind,
            material=args.material,
            diameter_mm=args.diameter_mm,
            height_mm=args.height_mm,
            service_interval_uses=args.service_interval_uses,
            acquired_on=args.on or None,
        )
        return row, render.chucks_chuck_line(row)
    if args.subcommand == "session":
        row = chucks.record_session(
            store,
            actor,
            args.code,
            member_ref=args.member,
            ware_form=args.ware_form,
            rim_diameter_mm=args.rim_diameter_mm,
            moisture_tenths=args.moisture_tenths,
            tool=args.tool,
            foot=args.foot,
            foot_depth_mm=args.foot_depth_mm,
            shavings_grams=args.shavings_grams,
            minutes=args.minutes,
            outcome=args.outcome,
            on=args.on,
            note=args.note,
        )
        return row, render.chucks_session_line(row)
    if args.subcommand == "fit":
        row = chucks.fit_check(store, args.code, rim_diameter_mm=args.rim_diameter_mm)
        return row, render.chucks_fit_line(row)
    if args.subcommand == "service":
        row = chucks.service_chuck(store, actor, args.code, on=args.on, note=args.note)
        return row, render.chucks_chuck_line(row)
    if args.subcommand == "status":
        row = chucks.set_chuck_status(store, actor, args.code, status=args.status)
        return row, render.chucks_chuck_line(row)
    if args.subcommand == "show":
        row = chucks.get_chuck(store, args.code)
        return row, render.chucks_chuck_line(row)
    if args.subcommand == "sessions":
        rows = chucks.list_sessions(store, args.code, outcome=args.outcome)
        return rows, render.listing(
            [render.chucks_session_line(row) for row in rows], "no sessions"
        )
    if args.subcommand == "list":
        rows = chucks.list_chucks(store, status=args.status, kind=args.kind)
        return rows, render.listing(
            [render.chucks_chuck_line(row) for row in rows], "no chucks"
        )
    if args.subcommand == "attention":
        rows = chucks.chucks_attention(store, on=args.on)
        return rows, render.listing(
            [render.chucks_attention_line(row) for row in rows],
            "no chuck attention needed",
        )
    if args.subcommand == "report":
        report = chucks.chucks_report(store)
        return report, render.chucks_report_text(report)
    summary = chucks.chucks_summary(store, on=args.on)
    return summary, render.chucks_summary_text(summary)
