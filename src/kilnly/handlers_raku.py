"""CLI handlers for raku firing sessions."""

from __future__ import annotations

import argparse
from typing import Any

from . import raku, render
from .store import Store

Result = tuple[Any, str]


def raku_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add":
        row = raku.add_session(
            store,
            actor,
            code=args.code,
            kiln_ref=args.kiln,
            lead_ref=args.lead,
            safety_ref=args.safety,
            scheduled_on=args.on,
            target_temp_c=args.target_temp_c,
            reduction_material=args.material,
            bin_count=args.bins,
            fee_cents_per_piece=args.fee_cents,
            note=args.note,
        )
        return row, render.raku_line(row)
    if args.subcommand == "add-piece":
        row = raku.add_piece(
            store,
            actor,
            args.code,
            piece_ref=args.piece,
            technique=args.technique,
        )
        return row, render.raku_entry_line(row)
    if args.subcommand == "check-ppe":
        row = raku.check_ppe(store, actor, args.code)
        return row, render.raku_line(row)
    if args.subcommand == "start":
        row = raku.start_firing(store, actor, args.code, on=args.on)
        return row, render.raku_line(row)
    if args.subcommand == "pull":
        row = raku.pull_piece(
            store,
            actor,
            args.code,
            piece_ref=args.piece,
            pull_temp_c=args.temp_c,
        )
        return row, render.raku_entry_line(row)
    if args.subcommand == "reduce":
        row = raku.begin_reduction(store, actor, args.code)
        return row, render.raku_line(row)
    if args.subcommand == "result":
        row = raku.record_result(
            store,
            actor,
            args.code,
            piece_ref=args.piece,
            outcome=args.outcome,
            reduction_minutes=args.reduction_minutes,
            crackle_rating=args.crackle_rating,
            note=args.note,
        )
        return row, render.raku_entry_line(row)
    if args.subcommand == "cool":
        row = raku.begin_cooling(store, actor, args.code)
        return row, render.raku_line(row)
    if args.subcommand == "complete":
        row = raku.complete_session(store, actor, args.code, on=args.on)
        return row, render.raku_line(row)
    if args.subcommand == "cancel":
        row = raku.cancel_session(store, actor, args.code, reason=args.reason)
        return row, render.raku_line(row)
    if args.subcommand == "show":
        row = raku.get_session(store, args.code)
        return row, render.raku_line(row)
    if args.subcommand == "list":
        rows = raku.list_sessions(store, status=args.status, kiln_ref=args.kiln)
        return rows, render.listing(
            [render.raku_line(row) for row in rows], "no raku sessions"
        )
    if args.subcommand == "pieces":
        rows = raku.session_pieces(store, args.code)
        return rows, render.listing(
            [render.raku_entry_line(row) for row in rows], "no pieces"
        )
    if args.subcommand == "attention":
        rows = raku.raku_attention(store, on=args.on)
        return rows, render.listing(
            [render.raku_attention_line(row) for row in rows],
            "no raku attention needed",
        )
    if args.subcommand == "report":
        report = raku.raku_report(store)
        return report, render.raku_report_text(report)
    summary = raku.raku_summary(store, on=args.on)
    return summary, render.raku_summary_text(summary)
