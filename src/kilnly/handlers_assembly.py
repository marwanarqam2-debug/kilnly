"""CLI handlers for joining and assembly jobs."""

from __future__ import annotations

import argparse
from typing import Any

from . import assembly, render
from .store import Store

Result = tuple[Any, str]


def assembly_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "plan":
        row = assembly.plan_job(
            store,
            actor,
            code=args.code,
            piece_ref=args.piece,
            part_kind=args.part_kind,
            part_clay_ref=args.part_clay,
            method=args.method,
            parts_count=args.parts_count,
            body_moisture=args.body_moisture,
            part_moisture=args.part_moisture,
            planned_on=args.planned_on,
            note=args.note,
        )
        return row, render.assembly_job_line(row)
    if args.subcommand == "join":
        row = assembly.join_job(store, actor, args.code, on=args.on)
        return row, render.assembly_job_line(row)
    if args.subcommand == "wrap":
        row = assembly.wrap_job(store, actor, args.code, on=args.on)
        return row, render.assembly_job_line(row)
    if args.subcommand == "inspect":
        row = assembly.inspect_job(
            store, actor, args.code, on=args.on, crack_mm=args.crack_mm
        )
        return row, render.assembly_job_line(row)
    if args.subcommand == "cancel":
        row = assembly.cancel_job(store, actor, args.code, reason=args.reason)
        return row, render.assembly_job_line(row)
    if args.subcommand == "show":
        row = assembly.get_job(store, args.code)
        return row, render.assembly_job_line(row)
    if args.subcommand == "list":
        rows = assembly.list_jobs(
            store, status=args.status, piece_ref=args.piece, part_kind=args.part_kind
        )
        return rows, render.listing(
            [render.assembly_job_line(row) for row in rows], "no assembly jobs"
        )
    if args.subcommand == "due":
        rows = assembly.due_unwraps(store, on=args.on)
        return rows, render.listing(
            [render.assembly_job_line(row) for row in rows], "nothing to unwrap"
        )
    if args.subcommand == "piece":
        result = assembly.piece_assembly(store, args.piece)
        return result, render.assembly_piece_text(result)
    report = assembly.assembly_report(store)
    return report, render.assembly_report_text(report)
