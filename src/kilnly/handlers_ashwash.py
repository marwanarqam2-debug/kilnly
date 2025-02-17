"""CLI handlers for wood ash washing batches."""

from __future__ import annotations

import argparse
from typing import Any

from . import ashwash, render
from .store import Store

Result = tuple[Any, str]


def ashwash_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add-batch":
        row = ashwash.add_batch(
            store,
            actor,
            code=args.code,
            species=args.species,
            source=args.source,
            collected_on=args.on,
            raw_grams=args.raw_grams,
            charcoal_pct_tenths=args.charcoal_pct_tenths,
            note=args.note,
        )
        return row, render.ashwash_batch_line(row)
    if args.subcommand == "ppe":
        row = ashwash.check_ppe(store, actor, args.code)
        return row, render.ashwash_batch_line(row)
    if args.subcommand == "cycle":
        row = ashwash.record_cycle(
            store,
            actor,
            args.code,
            on=args.on,
            water_litres=args.water_litres,
            soak_hours=args.soak_hours,
            ph_tenths=args.ph_tenths,
            note=args.note,
        )
        return row, render.ashwash_batch_line(row)
    if args.subcommand == "dry":
        row = ashwash.dry_batch(
            store, actor, args.code, on=args.on, dried_grams=args.dried_grams
        )
        return row, render.ashwash_batch_line(row)
    if args.subcommand == "draw":
        row = ashwash.draw_batch(
            store,
            actor,
            args.code,
            member_ref=args.member,
            grams=args.grams,
            on=args.on,
            purpose=args.purpose,
        )
        return row, render.ashwash_batch_line(row)
    if args.subcommand == "melt":
        row = ashwash.record_melt(
            store,
            actor,
            args.code,
            cone=args.cone,
            verdict=args.verdict,
            on=args.on,
            ash_pct_tenths=args.ash_pct_tenths,
            note=args.note,
        )
        return row, render.ashwash_melt_line(row)
    if args.subcommand == "discard":
        row = ashwash.discard_batch(store, actor, args.code)
        return row, render.ashwash_batch_line(row)
    if args.subcommand == "show":
        row = ashwash.get_batch(store, args.code)
        return row, render.ashwash_batch_line(row)
    if args.subcommand == "cycles":
        rows = ashwash.list_cycles(store, args.code)
        return rows, render.listing(
            [render.ashwash_cycle_line(row) for row in rows], "no wash cycles"
        )
    if args.subcommand == "melts":
        rows = ashwash.list_melts(store, args.code)
        return rows, render.listing(
            [render.ashwash_melt_line(row) for row in rows], "no melt tests"
        )
    if args.subcommand == "list":
        rows = ashwash.list_batches(store, status=args.status, species=args.species)
        return rows, render.listing(
            [render.ashwash_batch_line(row) for row in rows], "no ash batches"
        )
    if args.subcommand == "attention":
        rows = ashwash.ashwash_attention(store, on=args.on)
        return rows, render.listing(
            [render.ashwash_attention_line(row) for row in rows],
            "no ash attention needed",
        )
    if args.subcommand == "report":
        report = ashwash.ashwash_report(store)
        return report, render.ashwash_report_text(report)
    summary = ashwash.ashwash_summary(store, on=args.on)
    return summary, render.ashwash_summary_text(summary)
