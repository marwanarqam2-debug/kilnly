"""CLI handlers for the firing watch roster."""

from __future__ import annotations

import argparse
from typing import Any

from . import render, watch
from .store import Store

Result = tuple[Any, str]


def watch_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "shift-add":
        row = watch.add_shift(
            store,
            actor,
            code=args.code,
            firing_ref=args.firing,
            member_ref=args.member,
            starts_at=args.starts_at,
            ends_at=args.ends_at,
            role=args.role,
        )
        return row, render.watch_shift_line(row)
    if args.subcommand == "shift-list":
        rows = watch.list_shifts(store, firing_ref=args.firing, status=args.status)
        return rows, render.listing(
            [render.watch_shift_line(row) for row in rows], "no watch shifts"
        )
    if args.subcommand == "start":
        row = watch.start_shift(store, actor, args.ref)
        return row, render.watch_shift_line(row)
    if args.subcommand == "complete":
        row = watch.complete_shift(
            store, actor, args.ref, handover_note=args.handover_note
        )
        return row, render.watch_shift_line(row)
    if args.subcommand == "no-show":
        row = watch.mark_no_show(store, actor, args.ref)
        return row, render.watch_shift_line(row)
    if args.subcommand == "cancel":
        row = watch.cancel_shift(store, actor, args.ref)
        return row, render.watch_shift_line(row)
    if args.subcommand == "check-in":
        row = watch.check_in(
            store,
            actor,
            args.ref,
            at=args.at,
            observation=args.observation,
            note=args.note,
        )
        return row, render.watch_checkin_text(row)
    if args.subcommand == "coverage":
        result = watch.coverage_report(store, args.firing, at=args.at or None)
        return result, render.watch_coverage_text(result)
    if args.subcommand == "overdue":
        rows = watch.overdue_checkins(store, at=args.at)
        return rows, render.watch_overdue_text(rows)
    summary = watch.watch_summary(store)
    return summary, render.watch_summary_text(summary)
