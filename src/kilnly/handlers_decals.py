"""CLI handlers for overglaze decals."""

from __future__ import annotations

import argparse
from typing import Any

from . import decals, render
from .store import Store

Result = tuple[Any, str]


def decal_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add":
        row = decals.add_decal(
            store,
            actor,
            code=args.code,
            name=args.name,
            motifs_per_sheet=args.motifs_per_sheet,
            sheets_on_hand=args.sheets,
            fire_min_c=args.fire_min_c,
            fire_max_c=args.fire_max_c,
            food_safe=args.food_safe,
            supplier=args.supplier,
            note=args.note,
        )
        return row, render.decal_line(row)
    if args.subcommand == "restock":
        row = decals.restock(store, actor, args.code, sheets=args.sheets)
        return row, render.decal_line(row)
    if args.subcommand == "apply":
        row = decals.apply_decal(
            store,
            actor,
            args.code,
            piece_ref=args.piece,
            motifs_used=args.motifs,
            fired_c=args.fired_c,
            outcome=args.outcome,
            on=args.on,
            note=args.note,
        )
        return row, render.decal_application_line(row)
    if args.subcommand == "discontinue":
        row = decals.discontinue(store, actor, args.code)
        return row, render.decal_line(row)
    if args.subcommand == "show":
        row = decals.get_decal(store, args.code)
        return row, render.decal_line(row)
    if args.subcommand == "list":
        rows = decals.list_decals(
            store, status=args.status, food_safe_only=args.food_safe
        )
        return rows, render.listing(
            [render.decal_line(row) for row in rows], "no decals"
        )
    if args.subcommand == "history":
        rows = decals.list_applications(store, args.code)
        return rows, render.listing(
            [render.decal_application_line(row) for row in rows],
            "no applications",
        )
    if args.subcommand == "piece":
        rows = decals.piece_decals(store, args.piece)
        return rows, render.listing(
            [render.decal_application_line(row) for row in rows],
            "no decals on this piece",
        )
    if args.subcommand == "attention":
        rows = decals.decal_attention(store)
        return rows, render.listing(
            [render.decal_attention_line(row) for row in rows],
            "no decal attention needed",
        )
    if args.subcommand == "report":
        report = decals.decal_report(store)
        return report, render.decal_report_text(report)
    summary = decals.decal_summary(store)
    return summary, render.decal_summary_text(summary)
