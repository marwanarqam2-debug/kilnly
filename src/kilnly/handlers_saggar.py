"""CLI handlers for saggars."""

from __future__ import annotations

import argparse
from typing import Any

from . import render, saggar
from .store import Store

Result = tuple[Any, str]


def saggar_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add-saggar":
        row = saggar.add_saggar(
            store,
            actor,
            code=args.code,
            name=args.name,
            diameter_cm=args.diameter_cm,
            height_cm=args.height_cm,
            wall_mm=args.wall_mm,
            clay_type=args.clay_type,
            max_cone=args.max_cone,
            service_interval_firings=args.service_interval_firings,
            acquired_on=args.on or None,
        )
        return row, render.saggar_line(row)
    if args.subcommand == "fire":
        row = saggar.record_firing(
            store,
            actor,
            args.code,
            member_ref=args.member,
            cone=args.cone,
            atmosphere=args.atmosphere,
            outcome=args.outcome,
            pieces_protected=args.pieces_protected,
            on=args.on,
            note=args.note,
        )
        return row, render.saggar_firing_line(row)
    if args.subcommand == "expected":
        row = saggar.expected_size(
            piece_diameter_cm=args.piece_diameter_cm,
            piece_height_cm=args.piece_height_cm,
            clearance_cm=args.clearance_cm,
        )
        return row, render.saggar_expected_line(row)
    if args.subcommand == "service":
        row = saggar.service_saggar(
            store,
            actor,
            args.code,
            on=args.on,
            kind=args.kind,
            material_kg_tenths=args.material_kg_tenths,
            note=args.note,
        )
        return row, render.saggar_line(row)
    if args.subcommand == "status":
        row = saggar.set_saggar_status(store, actor, args.code, status=args.status)
        return row, render.saggar_line(row)
    if args.subcommand == "show":
        row = saggar.get_saggar(store, args.code)
        return row, render.saggar_line(row)
    if args.subcommand == "firings":
        rows = saggar.list_firings(store, args.code, outcome=args.outcome)
        return rows, render.listing(
            [render.saggar_firing_line(row) for row in rows],
            "no firings",
        )
    if args.subcommand == "list":
        rows = saggar.list_saggars(store, status=args.status, clay_type=args.clay_type)
        return rows, render.listing(
            [render.saggar_line(row) for row in rows], "no saggars"
        )
    if args.subcommand == "attention":
        rows = saggar.saggars_attention(store, on=args.on)
        return rows, render.listing(
            [render.saggar_attention_line(row) for row in rows],
            "no saggar attention needed",
        )
    if args.subcommand == "report":
        report = saggar.saggars_report(store)
        return report, render.saggar_report_text(report)
    summary = saggar.saggars_summary(store, on=args.on)
    return summary, render.saggar_summary_text(summary)
