"""CLI handlers for finished-ware quality grading."""

from __future__ import annotations

import argparse
from typing import Any

from . import grading, pieces, render
from .errors import NotFoundError
from .store import Store
from .values import parse_money

Result = tuple[Any, str]


def quality_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "inspect":
        row = grading.inspect_piece(
            store,
            actor,
            code=args.code,
            piece_ref=args.piece,
            flaws=[grading.parse_flaw(spec) for spec in args.flaw],
            inspector=args.inspector,
            base_price_cents=parse_money(args.base_price) if args.base_price else None,
            on=args.on or None,
            notes=args.notes,
        )
        return row, render.quality_text(row)
    if args.subcommand == "show":
        row = grading.get_inspection(store, args.ref)
        return row, render.quality_text(row)
    if args.subcommand == "list":
        rows = grading.list_inspections(
            store,
            grade=args.grade,
            disposition=args.disposition,
            piece_ref=args.piece,
            include_superseded=args.all,
        )
        return rows, render.listing(
            [render.quality_line(row) for row in rows], "no inspections"
        )
    if args.subcommand == "piece":
        piece = pieces.get_piece(store, args.ref)
        latest = grading.latest_for_piece(store, int(piece["id"]))
        if latest is None:
            raise NotFoundError(f"piece {piece['code']} has not been inspected")
        return latest, render.quality_text(latest)
    if args.subcommand == "disposition":
        row = grading.disposition(
            store,
            actor,
            args.ref,
            action=args.action,
            note=args.note,
            on=args.on or None,
        )
        return row, render.quality_line(row)
    if args.subcommand == "uninspected":
        rows = grading.uninspected_finished(store)
        return rows, render.listing(
            [render.piece_line(row) for row in rows],
            "every finished piece has been inspected",
        )
    if args.subcommand == "seconds":
        rows = grading.seconds_inventory(store)
        return rows, render.listing(
            [render.quality_line(row) for row in rows], "no seconds on the shelf"
        )
    if args.subcommand == "flaws":
        report = grading.flaw_report(store)
        return report, render.quality_flaw_text(report)
    summary = grading.grading_summary(store)
    return summary, render.quality_summary_text(summary)
