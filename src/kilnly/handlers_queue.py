"""CLI handlers for the firing queue."""

from __future__ import annotations

import argparse
from typing import Any

from . import firing_queue, render
from .store import Store
from .values import parse_money

Result = tuple[Any, str]


def queue_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "join":
        row = firing_queue.join_queue(
            store,
            actor,
            code=args.code,
            piece_ref=args.piece,
            kind=args.kind,
            on=args.on or None,
            valid_days=args.valid_days,
        )
        return row, render.queue_entry_text(row)
    if args.subcommand == "show":
        row = firing_queue.get_entry(store, args.ref, on=args.on or None)
        return row, render.queue_entry_text(row)
    if args.subcommand == "list":
        rows = firing_queue.list_entries(
            store,
            kind=args.kind,
            status=args.status,
            member_ref=args.member,
            on=args.on or None,
        )
        return rows, render.listing(
            [render.queue_entry_line(row) for row in rows], "queue is empty"
        )
    if args.subcommand == "estimate":
        result = firing_queue.estimate_wait(store, args.ref, on=args.on or None)
        return result, render.queue_estimate_text(result)
    if args.subcommand == "boost":
        row = firing_queue.boost_entry(
            store,
            actor,
            args.ref,
            fee_cents=parse_money(args.fee, "rush fee"),
            on=args.on or None,
        )
        return row, render.queue_entry_text(row)
    if args.subcommand == "cancel":
        row = firing_queue.cancel_entry(
            store, actor, args.ref, on=args.on or None, reason=args.reason
        )
        return row, render.queue_entry_text(row)
    if args.subcommand == "promote":
        result = firing_queue.promote_into_load(
            store, actor, args.load, on=args.on or None, limit=args.limit
        )
        return result, render.queue_promote_text(result)
    if args.subcommand == "offer":
        row = firing_queue.offer_entry(
            store, actor, args.ref, load_ref=args.load, on=args.on or None
        )
        return row, render.queue_entry_text(row)
    if args.subcommand == "confirm":
        row = firing_queue.confirm_offer(store, actor, args.ref, on=args.on or None)
        return row, render.queue_entry_text(row)
    if args.subcommand == "sweep":
        result = firing_queue.sweep_queue(store, actor, on=args.on or None)
        return result, render.queue_sweep_text(result)
    summary = firing_queue.queue_summary(store, on=args.on or None)
    return summary, render.queue_summary_text(summary)
