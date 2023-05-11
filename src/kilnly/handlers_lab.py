"""CLI handlers for clay lab tests and batch acceptance."""

from __future__ import annotations

import argparse
from typing import Any

from . import labtests, render
from .store import Store
from .values import parse_tenths

Result = tuple[Any, str]


def lab_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "batch-add":
        row = labtests.add_batch(
            store,
            actor,
            code=args.code,
            clay_ref=args.clay,
            supplier_lot=args.lot,
            quantity_kg_tenths=parse_tenths(args.kg, "kilograms"),
            on=args.on or None,
            notes=args.notes,
        )
        return row, render.lab_batch_text(row)
    if args.subcommand == "batch-show":
        row = labtests.get_batch(store, args.ref)
        return row, render.lab_batch_text(row)
    if args.subcommand == "batch-list":
        rows = labtests.list_batches(store, status=args.status, clay_ref=args.clay)
        return rows, render.listing(
            [render.lab_batch_line(row) for row in rows], "no clay batches"
        )
    if args.subcommand == "accept":
        row = labtests.accept_batch(store, actor, args.ref, on=args.on or None)
        return row, render.lab_batch_text(row)
    if args.subcommand == "reject":
        row = labtests.reject_batch(
            store, actor, args.ref, note=args.note, on=args.on or None
        )
        return row, render.lab_batch_text(row)
    if args.subcommand == "test-add":
        row = labtests.record_test(
            store,
            actor,
            code=args.code,
            batch_ref=args.batch,
            tester_ref=args.tester,
            cone=args.cone,
            wet_tenths_mm=parse_tenths(args.wet_mm, "wet length"),
            dry_tenths_mm=parse_tenths(args.dry_mm, "dry length"),
            fired_tenths_mm=parse_tenths(args.fired_mm, "fired length"),
            dry_weight_tenths_g=parse_tenths(args.dry_g, "dry weight"),
            saturated_weight_tenths_g=parse_tenths(
                args.saturated_g, "saturated weight"
            ),
            shrinkage_tolerance_tenths=parse_tenths(
                args.shrinkage_tolerance, "shrinkage tolerance"
            ),
            absorption_tolerance_tenths=parse_tenths(
                args.absorption_tolerance, "absorption tolerance"
            ),
            on=args.on or None,
            notes=args.notes,
        )
        return row, render.lab_test_text(row)
    if args.subcommand == "test-show":
        row = labtests.get_test(store, args.ref)
        return row, render.lab_test_text(row)
    if args.subcommand == "test-list":
        rows = labtests.list_tests(
            store, clay_ref=args.clay, batch_ref=args.batch, verdict=args.verdict
        )
        return rows, render.listing(
            [render.lab_test_line(row) for row in rows], "no lab tests"
        )
    if args.subcommand == "trend":
        report = labtests.trend(store, args.clay)
        return report, render.lab_trend_text(report)
    if args.subcommand == "pending":
        rows = labtests.pending_decisions(store, on=args.on or None)
        return rows, render.listing(
            [render.lab_pending_line(row) for row in rows],
            "no batches awaiting a decision",
        )
    if args.subcommand == "flagged":
        rows = labtests.flagged_clays(store)
        return rows, render.listing(
            [render.lab_flagged_line(row) for row in rows], "no flagged clays"
        )
    summary = labtests.lab_summary(store, on=args.on or None)
    return summary, render.lab_summary_text(summary)
