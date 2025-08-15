"""CLI handlers for grog batches."""

from __future__ import annotations

import argparse
from typing import Any

from . import grog, render
from .store import Store

Result = tuple[Any, str]


def grog_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add-grog":
        row = grog.add_grog_batch(
            store,
            actor,
            code=args.code,
            name=args.name,
            source=args.source,
            fired_cone=args.fired_cone,
            input_kg_tenths=args.input_kg_tenths,
            crusher=args.crusher,
            food_safe=args.food_safe,
            acquired_on=args.on or None,
        )
        return row, render.grog_line(row)
    if args.subcommand == "grade":
        row = grog.record_grading(
            store,
            actor,
            args.code,
            member_ref=args.member,
            mesh=args.mesh,
            output_kg_tenths=args.output_kg_tenths,
            on=args.on,
            note=args.note,
        )
        return row, render.grog_grading_line(row)
    if args.subcommand == "issue":
        row = grog.issue_grog(
            store,
            actor,
            args.code,
            on=args.on,
            mesh=args.mesh,
            kg_tenths=args.kg_tenths,
            purpose=args.purpose,
            note=args.note,
        )
        return row, render.grog_issue_line(row)
    if args.subcommand == "expected":
        row = grog.expected_yield(
            input_kg_tenths=args.input_kg_tenths,
            source=args.source,
        )
        return row, render.grog_expected_line(row)
    if args.subcommand == "status":
        row = grog.set_grog_status(store, actor, args.code, status=args.status)
        return row, render.grog_line(row)
    if args.subcommand == "show":
        row = grog.get_grog(store, args.code)
        return row, render.grog_line(row)
    if args.subcommand == "gradings":
        rows = grog.list_gradings(store, args.code, mesh=args.mesh)
        return rows, render.listing(
            [render.grog_grading_line(row) for row in rows],
            "no gradings",
        )
    if args.subcommand == "issues":
        rows = grog.list_issues(store, args.code, purpose=args.purpose)
        return rows, render.listing(
            [render.grog_issue_line(row) for row in rows],
            "no issues",
        )
    if args.subcommand == "list":
        rows = grog.list_grog(store, status=args.status, source=args.source)
        return rows, render.listing(
            [render.grog_line(row) for row in rows], "no grog batches"
        )
    if args.subcommand == "attention":
        rows = grog.grog_attention(store, on=args.on)
        return rows, render.listing(
            [render.grog_attention_line(row) for row in rows],
            "no grog attention needed",
        )
    if args.subcommand == "report":
        report = grog.grog_report(store)
        return report, render.grog_report_text(report)
    summary = grog.grog_summary(store, on=args.on)
    return summary, render.grog_summary_text(summary)
