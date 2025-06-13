"""CLI handlers for blungers."""

from __future__ import annotations

import argparse
from typing import Any

from . import blunger, render
from .store import Store

Result = tuple[Any, str]


def blunger_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add-blunger":
        row = blunger.add_blunger(
            store,
            actor,
            code=args.code,
            name=args.name,
            tank_litres=args.tank_litres,
            blade=args.blade,
            motor_kw_tenths=args.motor_kw_tenths,
            max_solids_tenths=args.max_solids_tenths,
            service_interval_batches=args.service_interval_batches,
            acquired_on=args.on or None,
        )
        return row, render.blunger_line(row)
    if args.subcommand == "batch":
        row = blunger.record_batch(
            store,
            actor,
            args.code,
            member_ref=args.member,
            clay_name=args.clay_name,
            dry_kg_tenths=args.dry_kg_tenths,
            water_litres_tenths=args.water_litres_tenths,
            deflocculant_g=args.deflocculant_g,
            minutes=args.minutes,
            specific_gravity_hundredths=args.specific_gravity_hundredths,
            sieve_residue_tenths=args.sieve_residue_tenths,
            outcome=args.outcome,
            on=args.on,
            note=args.note,
        )
        return row, render.blunger_batch_line(row)
    if args.subcommand == "expected":
        row = blunger.expected_slurry(
            dry_kg_tenths=args.dry_kg_tenths,
            solids_tenths=args.solids_tenths,
        )
        return row, render.blunger_expected_line(row)
    if args.subcommand == "service":
        row = blunger.service_blunger(
            store, actor, args.code, on=args.on, note=args.note
        )
        return row, render.blunger_line(row)
    if args.subcommand == "status":
        row = blunger.set_blunger_status(store, actor, args.code, status=args.status)
        return row, render.blunger_line(row)
    if args.subcommand == "show":
        row = blunger.get_blunger(store, args.code)
        return row, render.blunger_line(row)
    if args.subcommand == "batches":
        rows = blunger.list_batches(store, args.code, outcome=args.outcome)
        return rows, render.listing(
            [render.blunger_batch_line(row) for row in rows], "no batches"
        )
    if args.subcommand == "list":
        rows = blunger.list_blungers(store, status=args.status, blade=args.blade)
        return rows, render.listing(
            [render.blunger_line(row) for row in rows], "no blungers"
        )
    if args.subcommand == "attention":
        rows = blunger.blungers_attention(store, on=args.on)
        return rows, render.listing(
            [render.blunger_attention_line(row) for row in rows],
            "no blunger attention needed",
        )
    if args.subcommand == "report":
        report = blunger.blungers_report(store)
        return report, render.blunger_report_text(report)
    summary = blunger.blungers_summary(store, on=args.on)
    return summary, render.blunger_summary_text(summary)
