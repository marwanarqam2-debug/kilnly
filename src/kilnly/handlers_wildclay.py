"""CLI handlers for wild clay batches."""

from __future__ import annotations

import argparse
from typing import Any

from . import render, wildclay
from .store import Store

Result = tuple[Any, str]


def wildclay_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add":
        row = wildclay.add_batch(
            store,
            actor,
            code=args.code,
            source_name=args.source,
            collector_ref=args.collector,
            collected_on=args.on,
            permission_expires_on=args.permission_expires,
            raw_tenths_kg=args.raw_tenths_kg,
            location=args.location,
            raw_colour=args.colour,
            note=args.note,
        )
        return row, render.wildclay_line(row)
    if args.subcommand == "step":
        row = wildclay.record_step(
            store,
            actor,
            args.code,
            step=args.step,
            on=args.on,
            input_tenths_kg=args.input_tenths_kg,
            output_tenths_kg=args.output_tenths_kg,
            mesh=args.mesh,
            note=args.note,
        )
        return row, render.wildclay_step_line(row)
    if args.subcommand == "screen":
        row = wildclay.record_screen(store, actor, args.code, result=args.result)
        return row, render.wildclay_line(row)
    if args.subcommand == "test":
        row = wildclay.record_test(
            store,
            actor,
            args.code,
            cone=args.cone,
            shrinkage_tenths=args.shrinkage_tenths,
            absorption_tenths=args.absorption_tenths,
            fired_colour=args.colour,
            bloated=args.bloated,
            cracked=args.cracked,
            on=args.on,
        )
        return row, render.wildclay_test_line(row)
    if args.subcommand == "approve":
        row = wildclay.approve_batch(store, actor, args.code)
        return row, render.wildclay_line(row)
    if args.subcommand == "reject":
        row = wildclay.reject_batch(store, actor, args.code, reason=args.reason)
        return row, render.wildclay_line(row)
    if args.subcommand == "draw":
        row = wildclay.draw_clay(
            store,
            actor,
            args.code,
            member_ref=args.member,
            amount_tenths_kg=args.amount_tenths_kg,
            on=args.on,
            purpose=args.purpose,
        )
        return row, render.wildclay_draw_line(row)
    if args.subcommand == "show":
        row = wildclay.get_batch(store, args.code)
        return row, render.wildclay_line(row)
    if args.subcommand == "history":
        history = wildclay.batch_history(store, args.code)
        return history, render.wildclay_history_text(history)
    if args.subcommand == "list":
        rows = wildclay.list_batches(store, status=args.status)
        return rows, render.listing(
            [render.wildclay_line(row) for row in rows], "no wild clay batches"
        )
    if args.subcommand == "attention":
        rows = wildclay.wildclay_attention(store, on=args.on)
        return rows, render.listing(
            [render.wildclay_attention_line(row) for row in rows],
            "no wild clay attention needed",
        )
    if args.subcommand == "report":
        report = wildclay.wildclay_report(store)
        return report, render.wildclay_report_text(report)
    summary = wildclay.wildclay_summary(store, on=args.on)
    return summary, render.wildclay_summary_text(summary)
