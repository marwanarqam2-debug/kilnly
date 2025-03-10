"""CLI handlers for soda and salt vapour firing sessions."""

from __future__ import annotations

import argparse
from typing import Any

from . import render, sodafire
from .store import Store

Result = tuple[Any, str]


def sodafire_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add-session":
        row = sodafire.add_session(
            store,
            actor,
            code=args.code,
            kiln_ref=args.kiln,
            agent=args.agent,
            target_cone=args.cone,
            planned_charge_grams=args.charge_grams,
            planned_on=args.on,
            note=args.note,
        )
        return row, render.sodafire_session_line(row)
    if args.subcommand == "gates":
        row = sodafire.check_gates(
            store,
            actor,
            args.code,
            wadding=args.wadding,
            ventilation=args.ventilation,
        )
        return row, render.sodafire_session_line(row)
    if args.subcommand == "introduce":
        row = sodafire.record_introduction(
            store,
            actor,
            args.code,
            method=args.method,
            grams=args.grams,
            temp_c=args.temp_c,
            port=args.port,
            note=args.note,
        )
        return row, render.sodafire_session_line(row)
    if args.subcommand == "finish":
        row = sodafire.finish_firing(store, actor, args.code, on=args.on)
        return row, render.sodafire_session_line(row)
    if args.subcommand == "result":
        row = sodafire.record_result(
            store,
            actor,
            args.code,
            piece_label=args.piece,
            surface=args.surface,
            member_ref=args.member or None,
            position=args.position,
            note=args.note,
        )
        return row, render.sodafire_result_line(row)
    if args.subcommand == "inspect":
        row = sodafire.inspect_kiln(
            store,
            actor,
            args.code,
            corrosion_rating=args.corrosion,
            wash_applied=args.wash,
            on=args.on,
            note=args.note,
        )
        return row, render.sodafire_session_line(row)
    if args.subcommand == "cancel":
        row = sodafire.cancel_session(store, actor, args.code)
        return row, render.sodafire_session_line(row)
    if args.subcommand == "show":
        row = sodafire.get_session(store, args.code)
        return row, render.sodafire_session_line(row)
    if args.subcommand == "introductions":
        rows = sodafire.list_introductions(store, args.code)
        return rows, render.listing(
            [render.sodafire_intro_line(row) for row in rows], "no introductions"
        )
    if args.subcommand == "results":
        rows = sodafire.list_results(store, args.code)
        return rows, render.listing(
            [render.sodafire_result_line(row) for row in rows], "no results"
        )
    if args.subcommand == "list":
        rows = sodafire.list_sessions(store, status=args.status, agent=args.agent)
        return rows, render.listing(
            [render.sodafire_session_line(row) for row in rows], "no soda sessions"
        )
    if args.subcommand == "attention":
        rows = sodafire.sodafire_attention(store, on=args.on)
        return rows, render.listing(
            [render.sodafire_attention_line(row) for row in rows],
            "no soda attention needed",
        )
    if args.subcommand == "report":
        report = sodafire.sodafire_report(store)
        return report, render.sodafire_report_text(report)
    summary = sodafire.sodafire_summary(store, on=args.on)
    return summary, render.sodafire_summary_text(summary)
