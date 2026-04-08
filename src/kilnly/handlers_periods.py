"""CLI handlers for accounting periods."""

from __future__ import annotations

import argparse
from typing import Any

from . import periods, render
from .store import Store

Result = tuple[Any, str]


def period_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add":
        period = periods.create_period(
            store,
            actor,
            code=args.code,
            starts_on=args.starts,
            ends_on=args.ends,
            note=args.note,
        )
        return period, render.period_text(period)
    if args.subcommand == "list":
        rows = periods.list_periods(store, status=args.status)
        return rows, render.listing(
            [render.period_line(row) for row in rows],
            "no accounting periods",
        )
    if args.subcommand == "show":
        period = periods.get_period(store, args.ref)
        return period, render.period_text(period)
    if args.subcommand == "close":
        period = periods.close_period(store, actor, args.ref, on=args.on or None)
        return period, render.period_text(period)
    if args.subcommand == "reopen":
        period = periods.reopen_period(
            store, actor, args.ref, reason=args.reason, on=args.on or None
        )
        return period, render.period_text(period)
    report = periods.period_report(store, args.ref)
    return report, render.period_report_text(report)
