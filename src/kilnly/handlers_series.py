"""CLI handlers for repeat production series."""

from __future__ import annotations

import argparse
from typing import Any

from . import render, series
from .store import Store

Result = tuple[Any, str]


def series_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add":
        row = series.add_run(
            store,
            actor,
            code=args.code,
            member_ref=args.member,
            clay_ref=args.clay,
            form=args.form,
            target_count=args.target_count,
            target_height_mm=args.target_height_mm,
            target_diameter_mm=args.target_diameter_mm,
            target_weight_grams=args.target_weight_grams,
            tolerance_pct=args.tolerance_pct,
            started_on=args.started_on,
            due_on=args.due_on or None,
            note=args.note,
        )
        return row, render.series_run_line(row)
    if args.subcommand == "start":
        row = series.start_run(store, actor, args.code)
        return row, render.series_run_line(row)
    if args.subcommand == "trimming":
        row = series.begin_trimming(store, actor, args.code)
        return row, render.series_run_line(row)
    if args.subcommand == "add-piece":
        row = series.add_piece_to_run(store, actor, args.code, piece_ref=args.piece)
        return row, f"{row['piece_code']} joined run {row['run_code']} (pending)"
    if args.subcommand == "measure":
        row = series.measure_piece(
            store,
            actor,
            args.code,
            piece_ref=args.piece,
            height_mm=args.height_mm,
            diameter_mm=args.diameter_mm,
            weight_grams=args.weight_grams,
        )
        return row, render.series_measure_line(row)
    if args.subcommand == "complete":
        result = series.complete_run(store, actor, args.code, on=args.on)
        return result, render.series_report_text(result)
    if args.subcommand == "abandon":
        row = series.abandon_run(
            store, actor, args.code, on=args.on, reason=args.reason
        )
        return row, render.series_run_line(row)
    if args.subcommand == "show":
        row = series.get_run(store, args.code)
        return row, render.series_run_line(row)
    if args.subcommand == "list":
        rows = series.list_runs(store, status=args.status, member_ref=args.member)
        return rows, render.listing(
            [render.series_run_line(row) for row in rows], "no production runs"
        )
    if args.subcommand == "report":
        result = series.run_report(store, args.code, on=args.on or None)
        return result, render.series_report_text(result)
    summary = series.series_summary(store)
    return summary, render.series_summary_text(summary)
