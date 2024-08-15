"""CLI handlers for extruder dies and runs."""

from __future__ import annotations

import argparse
from typing import Any

from . import extruder, render
from .store import Store

Result = tuple[Any, str]


def extruder_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add-die":
        row = extruder.add_die(
            store,
            actor,
            code=args.code,
            shape=args.shape,
            width_mm=args.width_mm,
            height_mm=args.height_mm,
            material=args.material,
            note=args.note,
        )
        return row, render.extruder_die_line(row)
    if args.subcommand == "sharpen":
        row = extruder.sharpen_die(store, actor, args.code, on=args.on)
        return row, render.extruder_die_line(row)
    if args.subcommand == "retire":
        row = extruder.retire_die(store, actor, args.code)
        return row, render.extruder_die_line(row)
    if args.subcommand == "run":
        row = extruder.record_run(
            store,
            actor,
            code=args.code,
            die_ref=args.die,
            member_ref=args.member,
            clay_ref=args.clay,
            on=args.on,
            moisture_tenths=args.moisture_tenths,
            input_tenths_kg=args.input_tenths_kg,
            column_length_mm=args.column_mm,
            cut_length_mm=args.cut_mm,
            cuts=args.cuts,
            defect=args.defect,
            defect_count=args.defect_count,
            note=args.note,
        )
        return row, render.extruder_run_line(row)
    if args.subcommand == "show-die":
        row = extruder.get_die(store, args.code)
        return row, render.extruder_die_line(row)
    if args.subcommand == "show-run":
        row = extruder.get_run(store, args.code)
        return row, render.extruder_run_line(row)
    if args.subcommand == "dies":
        rows = extruder.list_dies(store, status=args.status, shape=args.shape)
        return rows, render.listing(
            [render.extruder_die_line(row) for row in rows], "no extruder dies"
        )
    if args.subcommand == "runs":
        rows = extruder.list_runs(store, die_ref=args.die, defect=args.defect)
        return rows, render.listing(
            [render.extruder_run_line(row) for row in rows], "no extrusion runs"
        )
    if args.subcommand == "attention":
        rows = extruder.extruder_attention(store)
        return rows, render.listing(
            [render.extruder_attention_line(row) for row in rows],
            "no extruder attention needed",
        )
    if args.subcommand == "report":
        report = extruder.extruder_report(store)
        return report, render.extruder_report_text(report)
    summary = extruder.extruder_summary(store)
    return summary, render.extruder_summary_text(summary)
