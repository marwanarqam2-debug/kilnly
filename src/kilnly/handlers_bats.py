"""CLI handlers for ware bats."""

from __future__ import annotations

import argparse
from typing import Any

from . import bats, render
from .store import Store

Result = tuple[Any, str]


def bat_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add":
        row = bats.add_bat(
            store,
            actor,
            code=args.code,
            material=args.material,
            diameter_mm=args.diameter_mm,
            pin_spacing_mm=args.pin_spacing_mm,
            thickness_mm=args.thickness_mm,
            acquired_on=args.acquired_on,
            note=args.note,
        )
        return row, render.bat_line(row)
    if args.subcommand == "inspect":
        row = bats.inspect_bat(
            store,
            actor,
            args.code,
            deviation_tenths=args.deviation_tenths,
            cracked=args.cracked,
            on=args.on,
            note=args.note,
        )
        return row, render.bat_inspection_line(row)
    if args.subcommand == "assign":
        row = bats.assign_bat(store, actor, args.code, piece_ref=args.piece, on=args.on)
        return row, render.bat_assignment_line(row)
    if args.subcommand == "release":
        row = bats.release_bat(store, actor, args.code, on=args.on, reason=args.reason)
        return row, render.bat_release_line(row)
    if args.subcommand == "retire":
        row = bats.retire_bat(store, actor, args.code, on=args.on)
        return row, render.bat_line(row)
    if args.subcommand == "show":
        row = bats.get_bat(store, args.code)
        return row, render.bat_line(row)
    if args.subcommand == "list":
        rows = bats.list_bats(store, status=args.status, material=args.material)
        return rows, render.listing([render.bat_line(row) for row in rows], "no bats")
    if args.subcommand == "history":
        rows = bats.list_inspections(store, args.code)
        return rows, render.listing(
            [render.bat_inspection_line(row) for row in rows], "no inspections"
        )
    if args.subcommand == "attention":
        rows = bats.bat_attention(store, on=args.on)
        return rows, render.listing(
            [render.bat_attention_line(row) for row in rows],
            "no bat attention needed",
        )
    if args.subcommand == "report":
        report = bats.material_report(store)
        return report, render.bat_report_text(report)
    summary = bats.bat_summary(store, on=args.on)
    return summary, render.bat_summary_text(summary)
