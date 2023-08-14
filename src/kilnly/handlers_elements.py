"""CLI handlers for kiln element health."""

from __future__ import annotations

import argparse
from typing import Any

from . import elements, render
from .store import Store
from .values import parse_money

Result = tuple[Any, str]


def element_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add":
        row = elements.add_zone(
            store,
            actor,
            code=args.code,
            kiln_ref=args.kiln,
            zone_no=args.zone,
            baseline_milliohms=args.baseline,
            installed_on=args.on or None,
            rated_firings=args.rated_firings,
            label=args.label,
        )
        return row, render.element_zone_text(row)
    if args.subcommand == "show":
        row = elements.get_zone(store, args.ref)
        return row, render.element_zone_text(row)
    if args.subcommand == "list":
        rows = elements.list_zones(store, kiln_ref=args.kiln, status=args.status)
        return rows, render.listing(
            [render.element_zone_line(row) for row in rows], "no element zones"
        )
    if args.subcommand == "reading":
        row = elements.record_reading(
            store,
            actor,
            args.ref,
            resistance_milliohms=args.resistance,
            on=args.on or None,
            firing_ref=args.firing,
            note=args.note,
        )
        return row, render.element_zone_text(row)
    if args.subcommand == "replace":
        row = elements.replace_zone(
            store,
            actor,
            args.ref,
            new_code=args.new_code,
            baseline_milliohms=args.baseline,
            on=args.on or None,
            cost_cents=parse_money(args.cost, "replacement cost") if args.cost else 0,
            rated_firings=args.rated_firings,
        )
        return row, render.element_zone_text(row)
    if args.subcommand == "balance":
        result = elements.kiln_balance(store, args.kiln)
        return result, render.element_balance_text(result)
    if args.subcommand == "due":
        rows = elements.due_report(store, within_firings=args.within_firings)
        return rows, render.listing(
            [render.element_zone_line(row) for row in rows],
            "no elements due for attention",
        )
    summary = elements.element_summary(store)
    return summary, render.element_summary_text(summary)
