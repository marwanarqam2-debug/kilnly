"""CLI handlers for slab rollers and slab production."""

from __future__ import annotations

import argparse
from typing import Any

from . import render, slabroller
from .store import Store

Result = tuple[Any, str]


def slabroller_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add-roller":
        row = slabroller.add_roller(
            store,
            actor,
            code=args.code,
            drive=args.drive,
            bed_width_mm=args.bed_width_mm,
            bed_length_mm=args.bed_length_mm,
            min_thickness_mm=args.min_thickness_mm,
            max_thickness_mm=args.max_thickness_mm,
            note=args.note,
        )
        return row, render.slabroller_roller_line(row)
    if args.subcommand == "service":
        row = slabroller.record_service(
            store,
            actor,
            args.code,
            kind=args.kind,
            on=args.on,
            gap_error_tenths_mm=args.gap_error_tenths_mm,
            note=args.note,
        )
        return row, render.slabroller_roller_line(row)
    if args.subcommand == "retire":
        row = slabroller.retire_roller(store, actor, args.code)
        return row, render.slabroller_roller_line(row)
    if args.subcommand == "run":
        row = slabroller.record_run(
            store,
            actor,
            code=args.code,
            roller_ref=args.roller,
            member_ref=args.member,
            clay_ref=args.clay,
            on=args.on,
            moisture_tenths=args.moisture_tenths,
            start_thickness_mm=args.start_mm,
            thickness_mm=args.thickness_mm,
            passes=args.passes,
            slab_width_mm=args.width_mm,
            slab_length_mm=args.length_mm,
            slabs=args.slabs,
            clay_tenths_kg=args.clay_tenths_kg,
            trim_tenths_kg=args.trim_tenths_kg,
            texture=args.texture,
            defect=args.defect,
            defect_count=args.defect_count,
            note=args.note,
        )
        return row, render.slabroller_run_line(row)
    if args.subcommand == "show-roller":
        row = slabroller.get_roller(store, args.code)
        return row, render.slabroller_roller_line(row)
    if args.subcommand == "show-run":
        row = slabroller.get_run(store, args.code)
        return row, render.slabroller_run_line(row)
    if args.subcommand == "history":
        rows = slabroller.list_services(store, args.code)
        return rows, render.listing(
            [render.slabroller_service_line(row) for row in rows],
            "no slab roller services",
        )
    if args.subcommand == "rollers":
        rows = slabroller.list_rollers(store, status=args.status, drive=args.drive)
        return rows, render.listing(
            [render.slabroller_roller_line(row) for row in rows],
            "no slab rollers",
        )
    if args.subcommand == "runs":
        rows = slabroller.list_runs(
            store, roller_ref=args.roller, defect=args.defect, texture=args.texture
        )
        return rows, render.listing(
            [render.slabroller_run_line(row) for row in rows], "no slab runs"
        )
    if args.subcommand == "attention":
        rows = slabroller.slabroller_attention(store, on=args.on)
        return rows, render.listing(
            [render.slabroller_attention_line(row) for row in rows],
            "no slab roller attention needed",
        )
    if args.subcommand == "report":
        report = slabroller.slabroller_report(store)
        return report, render.slabroller_report_text(report)
    summary = slabroller.slabroller_summary(store, on=args.on)
    return summary, render.slabroller_summary_text(summary)
