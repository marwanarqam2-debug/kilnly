"""CLI handlers for pugmills."""

from __future__ import annotations

import argparse
from typing import Any

from . import pugmill, render
from .store import Store

Result = tuple[Any, str]


def pugmill_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add-mill":
        row = pugmill.add_mill(
            store,
            actor,
            code=args.code,
            name=args.name,
            barrel_mm=args.barrel_mm,
            motor_kw_tenths=args.motor_kw_tenths,
            deairing=args.deairing == "yes",
            max_throughput_kg_h=args.max_throughput_kg_h,
            service_interval_kg_tenths=args.service_interval_kg_tenths,
            acquired_on=args.on or None,
        )
        return row, render.pugmill_mill_line(row)
    if args.subcommand == "run":
        row = pugmill.record_run(
            store,
            actor,
            args.code,
            member_ref=args.member,
            clay_name=args.clay_name,
            input_kg_tenths=args.input_kg_tenths,
            input_moisture_tenths=args.input_moisture_tenths,
            output_kg_tenths=args.output_kg_tenths,
            output_moisture_tenths=args.output_moisture_tenths,
            vacuum_kpa_tenths=args.vacuum_kpa_tenths,
            minutes=args.minutes,
            air_pockets=args.air_pockets,
            outcome=args.outcome,
            on=args.on,
            note=args.note,
        )
        return row, render.pugmill_run_line(row)
    if args.subcommand == "expected":
        row = pugmill.expected_output(
            input_kg_tenths=args.input_kg_tenths,
            input_moisture_tenths=args.input_moisture_tenths,
            output_moisture_tenths=args.output_moisture_tenths,
        )
        return row, render.pugmill_expected_line(row)
    if args.subcommand == "service":
        row = pugmill.service_mill(store, actor, args.code, on=args.on, note=args.note)
        return row, render.pugmill_mill_line(row)
    if args.subcommand == "status":
        row = pugmill.set_mill_status(store, actor, args.code, status=args.status)
        return row, render.pugmill_mill_line(row)
    if args.subcommand == "show":
        row = pugmill.get_mill(store, args.code)
        return row, render.pugmill_mill_line(row)
    if args.subcommand == "runs":
        rows = pugmill.list_runs(store, args.code, outcome=args.outcome)
        return rows, render.listing(
            [render.pugmill_run_line(row) for row in rows], "no runs"
        )
    if args.subcommand == "list":
        rows = pugmill.list_mills(store, status=args.status, deairing=args.deairing)
        return rows, render.listing(
            [render.pugmill_mill_line(row) for row in rows], "no mills"
        )
    if args.subcommand == "attention":
        rows = pugmill.mills_attention(store, on=args.on)
        return rows, render.listing(
            [render.pugmill_attention_line(row) for row in rows],
            "no mill attention needed",
        )
    if args.subcommand == "report":
        report = pugmill.mills_report(store)
        return report, render.pugmill_report_text(report)
    summary = pugmill.mills_summary(store, on=args.on)
    return summary, render.pugmill_summary_text(summary)
