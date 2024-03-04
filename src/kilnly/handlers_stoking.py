"""CLI handlers for the stoking and atmosphere log."""

from __future__ import annotations

import argparse
from typing import Any

from . import render, stoking
from .store import Store

Result = tuple[Any, str]


def stoking_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "log":
        row = stoking.log_event(
            store,
            actor,
            code=args.code,
            firing_ref=args.firing,
            member_ref=args.member,
            kind=args.kind,
            at=args.at,
            fuel_kg=args.fuel_kg,
            setting_pct=args.setting_pct,
            temperature_c=args.temperature_c,
            note=args.note,
        )
        return row, render.stoke_event_line(row)
    if args.subcommand == "list":
        rows = stoking.list_events(store, firing_ref=args.firing, kind=args.kind)
        return rows, render.listing(
            [render.stoke_event_line(row) for row in rows],
            "no atmosphere events",
        )
    if args.subcommand == "report":
        result = stoking.atmosphere_report(store, args.firing)
        return result, render.atmosphere_report_text(result)
    summary = stoking.stoking_summary(store)
    return summary, render.stoking_summary_text(summary)
