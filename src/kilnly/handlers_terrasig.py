"""CLI handlers for terra sigillata batches."""

from __future__ import annotations

import argparse
from typing import Any

from . import render, terrasig
from .store import Store

Result = tuple[Any, str]


def terrasig_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add-batch":
        row = terrasig.add_batch(
            store,
            actor,
            code=args.code,
            clay_name=args.clay_name,
            colour=args.colour,
            clay_grams=args.clay_grams,
            water_ml=args.water_ml,
            deflocculant=args.deflocculant,
            defloc_grams_tenths=args.defloc_grams_tenths,
            mixed_on=args.on,
            note=args.note,
        )
        return row, render.terrasig_batch_line(row)
    if args.subcommand == "siphon":
        row = terrasig.record_siphon(
            store,
            actor,
            args.code,
            layer=args.layer,
            volume_ml=args.volume_ml,
            sg_hundredths=args.sg_hundredths,
            settle_hours=args.settle_hours,
            on=args.on,
            note=args.note,
        )
        return row, render.terrasig_batch_line(row)
    if args.subcommand == "dilute":
        row = terrasig.dilute_batch(
            store, actor, args.code, water_ml=args.water_ml, on=args.on
        )
        return row, render.terrasig_batch_line(row)
    if args.subcommand == "finish":
        row = terrasig.finish_batch(store, actor, args.code, on=args.on)
        return row, render.terrasig_batch_line(row)
    if args.subcommand == "draw":
        row = terrasig.draw_batch(
            store,
            actor,
            args.code,
            member_ref=args.member,
            ml=args.ml,
            on=args.on,
            purpose=args.purpose,
        )
        return row, render.terrasig_batch_line(row)
    if args.subcommand == "burnish":
        row = terrasig.record_burnish_test(
            store,
            actor,
            args.code,
            coats=args.coats,
            sheen=args.sheen,
            cone=args.cone,
            verdict=args.verdict,
            on=args.on,
            note=args.note,
        )
        return row, render.terrasig_burnish_line(row)
    if args.subcommand == "spoil":
        row = terrasig.spoil_batch(store, actor, args.code, reason=args.reason)
        return row, render.terrasig_batch_line(row)
    if args.subcommand == "show":
        row = terrasig.get_batch(store, args.code)
        return row, render.terrasig_batch_line(row)
    if args.subcommand == "siphons":
        rows = terrasig.list_siphons(store, args.code)
        return rows, render.listing(
            [render.terrasig_siphon_line(row) for row in rows], "no siphons"
        )
    if args.subcommand == "tests":
        rows = terrasig.list_burnish_tests(store, args.code)
        return rows, render.listing(
            [render.terrasig_burnish_line(row) for row in rows], "no burnish tests"
        )
    if args.subcommand == "list":
        rows = terrasig.list_batches(
            store, status=args.status, deflocculant=args.deflocculant
        )
        return rows, render.listing(
            [render.terrasig_batch_line(row) for row in rows], "no sig batches"
        )
    if args.subcommand == "attention":
        rows = terrasig.terrasig_attention(store, on=args.on)
        return rows, render.listing(
            [render.terrasig_attention_line(row) for row in rows],
            "no sig attention needed",
        )
    if args.subcommand == "report":
        report = terrasig.terrasig_report(store)
        return report, render.terrasig_report_text(report)
    summary = terrasig.terrasig_summary(store, on=args.on)
    return summary, render.terrasig_summary_text(summary)
