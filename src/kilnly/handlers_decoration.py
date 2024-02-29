"""CLI handlers for surface decoration sessions."""

from __future__ import annotations

import argparse
from typing import Any

from . import decoration, render
from .store import Store
from .values import parse_money

Result = tuple[Any, str]


def decoration_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "session-add":
        row = decoration.add_session(
            store,
            actor,
            code=args.code,
            piece_ref=args.piece,
            decorator_ref=args.decorator,
            technique=args.technique,
            design_name=args.design,
            planned_on=args.planned_on,
            rate_cents_per_hour=(parse_money(args.rate, "rate") if args.rate else 0),
            materials_cost_cents=(
                parse_money(args.materials_cost, "materials cost")
                if args.materials_cost
                else 0
            ),
            food_safe_materials=args.food_safe_materials,
            refire_cone=args.refire_cone,
        )
        return row, render.decoration_session_line(row)
    if args.subcommand == "session-list":
        rows = decoration.list_sessions(
            store,
            piece_ref=args.piece,
            decorator_ref=args.decorator,
            technique=args.technique,
            status=args.status,
        )
        return rows, render.listing(
            [render.decoration_session_line(row) for row in rows],
            "no decoration sessions",
        )
    if args.subcommand == "session-show":
        row = decoration.get_session(store, args.ref)
        return row, render.decoration_session_text(row)
    if args.subcommand == "start":
        row = decoration.start_session(store, actor, args.ref, on=args.on)
        return row, render.decoration_session_line(row)
    if args.subcommand == "step":
        row = decoration.add_step(
            store,
            actor,
            args.ref,
            kind=args.kind,
            on=args.on,
            colour=args.colour,
            coats=args.coats,
            minutes=args.minutes,
            note=args.note,
        )
        return row, render.decoration_step_text(row)
    if args.subcommand == "complete":
        row = decoration.complete_session(store, actor, args.ref, on=args.on)
        return row, render.decoration_session_text(row)
    if args.subcommand == "abandon":
        row = decoration.abandon_session(
            store, actor, args.ref, on=args.on, reason=args.reason
        )
        return row, render.decoration_session_line(row)
    if args.subcommand == "history":
        result = decoration.piece_history(store, args.piece)
        return result, render.decoration_history_text(result)
    if args.subcommand == "workload":
        rows = decoration.decorator_workload(store)
        return rows, render.decoration_workload_text(rows)
    summary = decoration.decoration_summary(store, on=args.on or None)
    return summary, render.decoration_summary_text(summary)
