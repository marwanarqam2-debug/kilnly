"""CLI handlers for ware costing and pricing."""

from __future__ import annotations

import argparse
from typing import Any

from . import costing, render
from .store import Store
from .values import parse_money

Result = tuple[Any, str]


def costing_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add":
        sheet = costing.add_cost_sheet(
            store,
            actor,
            piece_ref=args.piece,
            labour_minutes=args.labour_minutes,
            labour_rate_cents_per_hour=parse_money(args.labour_rate, "labour rate"),
            glaze_cost_cents_per_litre=parse_money(
                args.glaze_cost, "glaze cost per litre"
            ),
            coats=args.coats,
            wastage=args.wastage,
            other_cents=parse_money(args.other, "other cost"),
            other_note=args.other_note,
            overhead=args.overhead,
            markup=args.markup,
            on=args.on or None,
        )
        return sheet, render.cost_sheet_text(sheet)
    if args.subcommand == "show":
        sheet = costing.get_cost_sheet(store, args.id)
        return sheet, render.cost_sheet_text(sheet)
    if args.subcommand == "list":
        rows = costing.list_cost_sheets(
            store,
            status=args.status,
            piece_ref=args.piece,
            member_ref=args.member,
        )
        return rows, render.listing(
            [render.cost_sheet_line(row) for row in rows], "no cost sheets"
        )
    if args.subcommand == "finalise":
        sheet = costing.finalise_cost_sheet(store, actor, args.id)
        return sheet, render.cost_sheet_line(sheet)
    if args.subcommand == "discard":
        sheet = costing.discard_cost_sheet(store, actor, args.id)
        return sheet, render.cost_sheet_line(sheet)
    if args.subcommand == "apply-price":
        sheet = costing.apply_suggested_price(store, actor, args.id)
        return sheet, render.cost_sheet_line(sheet)
    if args.subcommand == "underpriced":
        rows = costing.underpriced_report(store)
        return rows, render.listing(
            [render.underpriced_line(row) for row in rows],
            "no finished ware is underpriced",
        )
    if args.subcommand == "margins":
        rows = costing.margin_report(store)
        return rows, render.listing(
            [render.margin_line(row) for row in rows],
            "no sold ware has a final cost sheet",
        )
    summary = costing.costing_summary(store)
    return summary, render.costing_summary_text(summary)
