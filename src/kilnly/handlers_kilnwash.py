"""CLI handlers for kiln wash."""

from __future__ import annotations

import argparse
from typing import Any

from . import kilnwash, render
from .store import Store

Result = tuple[Any, str]


def kilnwash_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add-batch":
        row = kilnwash.add_batch(
            store,
            actor,
            code=args.code,
            name=args.name,
            alumina_tenths=args.alumina_tenths,
            kaolin_tenths=args.kaolin_tenths,
            silica_tenths=args.silica_tenths,
            cone=args.cone,
            sg_hundredths=args.sg_hundredths,
            mixed_on=args.on,
        )
        return row, render.kilnwash_batch_line(row)
    if args.subcommand == "apply":
        row = kilnwash.apply_wash(
            store,
            actor,
            args.code,
            member_ref=args.member,
            shelf_code=args.shelf,
            coats=args.coats,
            dry_hours=args.dry_hours,
            on=args.on,
            note=args.note,
        )
        return row, render.kilnwash_application_line(row)
    if args.subcommand == "firing":
        row = kilnwash.record_firing(
            store, actor, args.shelf, cone=args.cone, on=args.on
        )
        return row, render.kilnwash_application_line(row)
    if args.subcommand == "inspect":
        row = kilnwash.inspect_coat(
            store, actor, args.shelf, result=args.result, on=args.on, note=args.note
        )
        return row, render.kilnwash_inspection_line(row)
    if args.subcommand == "status":
        row = kilnwash.set_batch_status(store, actor, args.code, status=args.status)
        return row, render.kilnwash_batch_line(row)
    if args.subcommand == "show":
        row = kilnwash.get_batch(store, args.code)
        return row, render.kilnwash_batch_line(row)
    if args.subcommand == "applications":
        rows = kilnwash.list_applications(store, args.code, live_only=args.live)
        return rows, render.listing(
            [render.kilnwash_application_line(row) for row in rows], "no applications"
        )
    if args.subcommand == "list":
        rows = kilnwash.list_batches(store, status=args.status)
        return rows, render.listing(
            [render.kilnwash_batch_line(row) for row in rows], "no wash batches"
        )
    if args.subcommand == "attention":
        rows = kilnwash.kilnwash_attention(store, on=args.on)
        return rows, render.listing(
            [render.kilnwash_attention_line(row) for row in rows],
            "no kiln wash attention needed",
        )
    if args.subcommand == "report":
        report = kilnwash.kilnwash_report(store)
        return report, render.kilnwash_report_text(report)
    summary = kilnwash.kilnwash_summary(store, on=args.on)
    return summary, render.kilnwash_summary_text(summary)
