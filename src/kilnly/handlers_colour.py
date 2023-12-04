"""CLI handlers for the glaze colour lab."""

from __future__ import annotations

import argparse
from typing import Any

from . import colour, render
from .store import Store

Result = tuple[Any, str]


def colour_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "target-add":
        row = colour.add_target(
            store,
            actor,
            code=args.code,
            name=args.name,
            lightness=args.lightness,
            a_axis=args.a_axis,
            b_axis=args.b_axis,
            glaze_ref=args.glaze,
            tolerance=args.tolerance or 2.0,
            illuminant=args.illuminant,
        )
        return row, render.colour_target_text(row)
    if args.subcommand == "target-show":
        row = colour.get_target(store, args.ref)
        return row, render.colour_target_text(row)
    if args.subcommand == "target-list":
        rows = colour.list_targets(store, status=args.status, glaze_ref=args.glaze)
        return rows, render.listing(
            [render.colour_target_line(row) for row in rows],
            "no colour targets",
        )
    if args.subcommand == "target-retire":
        row = colour.retire_target(store, actor, args.ref)
        return row, render.colour_target_text(row)
    if args.subcommand == "reading-add":
        row = colour.add_reading(
            store,
            actor,
            code=args.code,
            glaze_ref=args.glaze,
            lightness=args.lightness,
            a_axis=args.a_axis,
            b_axis=args.b_axis,
            target_ref=args.target,
            tile_ref=args.tile,
            piece_ref=args.piece,
            illuminant=args.illuminant,
            instrument=args.instrument,
            on=args.on or None,
        )
        return row, render.colour_reading_text(row)
    if args.subcommand == "reading-list":
        rows = colour.list_readings(
            store,
            glaze_ref=args.glaze,
            target_ref=args.target,
            verdict=args.verdict,
        )
        return rows, render.listing(
            [render.colour_reading_line(row) for row in rows],
            "no colour readings",
        )
    if args.subcommand == "match":
        rows = colour.match_colour(
            store,
            lightness=args.lightness,
            a_axis=args.a_axis,
            b_axis=args.b_axis,
            illuminant=args.illuminant,
            limit=args.limit,
        )
        return rows, render.listing(
            [render.colour_match_line(row) for row in rows],
            "no active targets under that illuminant",
        )
    if args.subcommand == "consistency":
        result = colour.consistency(store, args.glaze)
        return result, render.colour_consistency_text(result)
    if args.subcommand == "report":
        result = colour.target_report(store, args.ref)
        return result, render.colour_report_text(result)
    summary = colour.colour_summary(store)
    return summary, render.colour_summary_text(summary)
