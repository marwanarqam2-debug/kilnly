"""CLI handlers for reclaim clay batches."""

from __future__ import annotations

import argparse
from typing import Any

from . import reclaim, render
from .store import Store

Result = tuple[Any, str]


def reclaim_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add":
        batch = reclaim.add_batch(
            store,
            actor,
            code=args.code,
            clay_ref=args.clay,
            source=args.source,
            target_moisture=args.target_moisture,
            on=args.on or None,
        )
        return batch, render.reclaim_line(batch)
    if args.subcommand == "show":
        batch = reclaim.get_batch(store, args.ref)
        return batch, render.reclaim_line(batch)
    if args.subcommand == "list":
        rows = reclaim.list_batches(store, status=args.status, clay_ref=args.clay)
        return rows, render.listing(
            [render.reclaim_line(row) for row in rows], "no reclaim batches"
        )
    if args.subcommand == "contribute":
        batch = reclaim.contribute(
            store,
            actor,
            args.ref,
            grams=args.grams,
            piece_ref=args.piece,
            note=args.note,
            on=args.on or None,
        )
        return batch, render.reclaim_line(batch)
    if args.subcommand == "moisture":
        batch = reclaim.record_moisture(
            store,
            actor,
            args.ref,
            moisture=args.moisture,
            wet_grams=args.wet_grams,
            on=args.on or None,
        )
        return batch, render.reclaim_line(batch)
    if args.subcommand in ("slake", "dry", "wedge", "ready", "discard"):
        batch = reclaim.advance_batch(
            store,
            actor,
            args.ref,
            args.subcommand,
            on=args.on or None,
            note=args.note,
        )
        return batch, render.reclaim_line(batch)
    if args.subcommand == "use":
        batch = reclaim.use_batch(
            store,
            actor,
            args.ref,
            member_ref=args.member,
            grams=args.grams,
            purpose=args.purpose,
            on=args.on or None,
        )
        return batch, render.reclaim_line(batch)
    if args.subcommand == "contributions":
        rows = reclaim.contributions(store, args.ref)
        return rows, render.listing(
            [render.contribution_line(row) for row in rows], "no contributions"
        )
    if args.subcommand == "blend":
        verdict = reclaim.blend_check(store, args.ref, args.other)
        return verdict, render.blend_text(verdict)
    if args.subcommand == "stale":
        rows = reclaim.stale_batches(store, on=args.on or None)
        return rows, render.listing(
            [render.stale_reclaim_line(row) for row in rows],
            "no stale reclaim batches",
        )
    summary = reclaim.reclaim_summary(store)
    return summary, render.reclaim_summary_text(summary)
