"""CLI handlers for kiln furniture."""

from __future__ import annotations

import argparse
from typing import Any

from . import furniture, render
from .store import Store
from .values import parse_money

Result = tuple[Any, str]


def furniture_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add":
        item = furniture.add_furniture(
            store,
            actor,
            code=args.code,
            kind=args.kind,
            material=args.material,
            kiln_ref=args.kiln or None,
            diameter_mm=args.diameter,
            height_mm=args.height,
            max_cone=args.max_cone,
            wash_interval_firings=args.wash_interval,
            cost_cents=parse_money(args.cost, "cost") if args.cost else 0,
            purchased_on=args.on or None,
        )
        return item, render.furniture_line(item)
    if args.subcommand == "show":
        item = furniture.get_furniture(store, args.ref)
        return item, render.furniture_line(item)
    if args.subcommand == "list":
        rows = furniture.list_furniture(
            store,
            kind=args.kind,
            status=args.status,
            condition=args.condition,
            kiln_ref=args.kiln,
        )
        return rows, render.listing(
            [render.furniture_line(row) for row in rows], "no kiln furniture"
        )
    if args.subcommand == "wash":
        item = furniture.wash_furniture(store, actor, args.ref, on=args.on or None)
        return item, render.furniture_line(item)
    if args.subcommand == "condition":
        item = furniture.set_condition(
            store, actor, args.ref, condition=args.condition, note=args.note
        )
        return item, render.furniture_line(item)
    if args.subcommand == "retire":
        item = furniture.retire_furniture(store, actor, args.ref)
        return item, render.furniture_line(item)
    if args.subcommand == "assign":
        use = furniture.assign_furniture(
            store,
            actor,
            args.ref,
            load_ref=args.load,
            shelf_no=args.shelf,
            on=args.on or None,
            note=args.note,
        )
        return use, render.furniture_use_line(use)
    if args.subcommand == "return":
        use = furniture.return_furniture(store, actor, args.ref, on=args.on or None)
        return use, render.furniture_use_line(use)
    if args.subcommand == "load":
        rows = furniture.load_furniture(store, args.load)
        return rows, render.listing(
            [render.furniture_use_line(row) for row in rows],
            "no furniture assigned to this load",
        )
    if args.subcommand == "stack":
        report = furniture.stack_report(store, args.load)
        return report, render.stack_text(report)
    if args.subcommand == "wash-due":
        rows = furniture.wash_due_report(store)
        return rows, render.listing(
            [render.furniture_line(row) for row in rows],
            "no furniture due a rewash",
        )
    summary = furniture.furniture_summary(store)
    return summary, render.furniture_summary_text(summary)
