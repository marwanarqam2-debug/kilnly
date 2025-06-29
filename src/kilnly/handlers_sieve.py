"""CLI handlers for sieves."""

from __future__ import annotations

import argparse
from typing import Any

from . import render, sieve
from .store import Store

Result = tuple[Any, str]


def sieve_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add-sieve":
        row = sieve.add_sieve(
            store,
            actor,
            code=args.code,
            name=args.name,
            mesh=args.mesh,
            diameter_cm=args.diameter_cm,
            material=args.material,
            frame=args.frame,
            service_interval_runs=args.service_interval_runs,
            acquired_on=args.on or None,
        )
        return row, render.sieve_line(row)
    if args.subcommand == "run":
        row = sieve.record_run(
            store,
            actor,
            args.code,
            member_ref=args.member,
            material_name=args.material_name,
            kind=args.kind,
            input_kg_tenths=args.input_kg_tenths,
            residue_g=args.residue_g,
            minutes=args.minutes,
            passes=args.passes,
            outcome=args.outcome,
            on=args.on,
            note=args.note,
        )
        return row, render.sieve_run_line(row)
    if args.subcommand == "expected":
        row = sieve.expected_sieving(mesh=args.mesh, kg_tenths=args.kg_tenths)
        return row, render.sieve_expected_line(row)
    if args.subcommand == "service":
        row = sieve.service_sieve(store, actor, args.code, on=args.on, note=args.note)
        return row, render.sieve_line(row)
    if args.subcommand == "status":
        row = sieve.set_sieve_status(store, actor, args.code, status=args.status)
        return row, render.sieve_line(row)
    if args.subcommand == "show":
        row = sieve.get_sieve(store, args.code)
        return row, render.sieve_line(row)
    if args.subcommand == "runs":
        rows = sieve.list_runs(store, args.code, outcome=args.outcome)
        return rows, render.listing(
            [render.sieve_run_line(row) for row in rows], "no runs"
        )
    if args.subcommand == "list":
        rows = sieve.list_sieves(store, status=args.status, material=args.material)
        return rows, render.listing(
            [render.sieve_line(row) for row in rows], "no sieves"
        )
    if args.subcommand == "attention":
        rows = sieve.sieves_attention(store, on=args.on)
        return rows, render.listing(
            [render.sieve_attention_line(row) for row in rows],
            "no sieve attention needed",
        )
    if args.subcommand == "report":
        report = sieve.sieves_report(store)
        return report, render.sieve_report_text(report)
    summary = sieve.sieves_summary(store, on=args.on)
    return summary, render.sieve_summary_text(summary)
