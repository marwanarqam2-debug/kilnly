"""CLI handlers for ball mills and glaze milling."""

from __future__ import annotations

import argparse
from typing import Any

from . import ballmill, render
from .store import Store

Result = tuple[Any, str]


def ballmill_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add-mill":
        row = ballmill.add_mill(
            store,
            actor,
            code=args.code,
            jar_volume_ml=args.jar_volume_ml,
            jar_material=args.jar_material,
            media_type=args.media_type,
            media_grams=args.media_grams,
            note=args.note,
        )
        return row, render.ballmill_mill_line(row)
    if args.subcommand == "service":
        row = ballmill.record_service(
            store,
            actor,
            args.code,
            kind=args.kind,
            on=args.on,
            media_added_grams=args.media_added_grams,
            note=args.note,
        )
        return row, render.ballmill_mill_line(row)
    if args.subcommand == "retire":
        row = ballmill.retire_mill(store, actor, args.code)
        return row, render.ballmill_mill_line(row)
    if args.subcommand == "run":
        row = ballmill.record_run(
            store,
            actor,
            code=args.code,
            mill_ref=args.mill,
            member_ref=args.member,
            glaze_ref=args.glaze,
            on=args.on,
            dry_grams=args.dry_grams,
            water_ml=args.water_ml,
            duration_minutes=args.duration_minutes,
            residue_tenths_pct=args.residue_tenths_pct,
            sieve_mesh=args.sieve_mesh,
            iron_sensitive=args.iron_sensitive,
            note=args.note,
        )
        return row, render.ballmill_run_line(row)
    if args.subcommand == "show-mill":
        row = ballmill.get_mill(store, args.code)
        return row, render.ballmill_mill_line(row)
    if args.subcommand == "show-run":
        row = ballmill.get_run(store, args.code)
        return row, render.ballmill_run_line(row)
    if args.subcommand == "history":
        rows = ballmill.list_services(store, args.code)
        return rows, render.listing(
            [render.ballmill_service_line(row) for row in rows],
            "no ball mill services",
        )
    if args.subcommand == "mills":
        rows = ballmill.list_mills(
            store, status=args.status, media_type=args.media_type
        )
        return rows, render.listing(
            [render.ballmill_mill_line(row) for row in rows], "no ball mills"
        )
    if args.subcommand == "runs":
        rows = ballmill.list_runs(store, mill_ref=args.mill, verdict=args.verdict)
        return rows, render.listing(
            [render.ballmill_run_line(row) for row in rows], "no milling runs"
        )
    if args.subcommand == "attention":
        rows = ballmill.ballmill_attention(store)
        return rows, render.listing(
            [render.ballmill_attention_line(row) for row in rows],
            "no ball mill attention needed",
        )
    if args.subcommand == "report":
        report = ballmill.ballmill_report(store)
        return report, render.ballmill_report_text(report)
    summary = ballmill.ballmill_summary(store)
    return summary, render.ballmill_summary_text(summary)
