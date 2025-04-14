"""CLI handlers for the glaze spray booth."""

from __future__ import annotations

import argparse
from typing import Any

from . import render, spraybooth
from .store import Store

Result = tuple[Any, str]


def spraybooth_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add-booth":
        row = spraybooth.add_booth(
            store,
            actor,
            code=args.code,
            name=args.name,
            filter_type=args.filter_type,
            fan_cfm=args.fan_cfm,
            filter_interval_hours=args.filter_interval_hours,
            installed_on=args.on or None,
        )
        return row, render.spraybooth_booth_line(row)
    if args.subcommand == "session":
        row = spraybooth.record_session(
            store,
            actor,
            args.code,
            member_ref=args.member,
            glaze_name=args.glaze_name,
            gun=args.gun,
            pressure_bar_tenths=args.pressure_bar_tenths,
            sg_hundredths=args.sg_hundredths,
            coats=args.coats,
            pieces=args.pieces,
            minutes=args.minutes,
            glaze_used_grams=args.glaze_used_grams,
            reclaim_grams=args.reclaim_grams,
            respirator_checked=args.respirator,
            on=args.on,
            note=args.note,
        )
        return row, render.spraybooth_session_line(row)
    if args.subcommand == "filter":
        row = spraybooth.change_filter(
            store, actor, args.code, on=args.on, note=args.note
        )
        return row, render.spraybooth_booth_line(row)
    if args.subcommand == "status":
        row = spraybooth.set_booth_status(store, actor, args.code, status=args.status)
        return row, render.spraybooth_booth_line(row)
    if args.subcommand == "show":
        row = spraybooth.get_booth(store, args.code)
        return row, render.spraybooth_booth_line(row)
    if args.subcommand == "sessions":
        rows = spraybooth.list_sessions(store, args.code, gun=args.gun)
        return rows, render.listing(
            [render.spraybooth_session_line(row) for row in rows], "no sessions"
        )
    if args.subcommand == "list":
        rows = spraybooth.list_booths(store, status=args.status)
        return rows, render.listing(
            [render.spraybooth_booth_line(row) for row in rows], "no spray booths"
        )
    if args.subcommand == "attention":
        rows = spraybooth.spraybooth_attention(store, on=args.on)
        return rows, render.listing(
            [render.spraybooth_attention_line(row) for row in rows],
            "no spray booth attention needed",
        )
    if args.subcommand == "report":
        report = spraybooth.spraybooth_report(store)
        return report, render.spraybooth_report_text(report)
    summary = spraybooth.spraybooth_summary(store, on=args.on)
    return summary, render.spraybooth_summary_text(summary)
