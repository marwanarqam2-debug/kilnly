"""CLI handlers for firing logs."""

from __future__ import annotations

import argparse
from typing import Any

from . import firings, render
from .store import Store

Result = tuple[Any, str]


def firing_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "start":
        firing = firings.start_firing(
            store,
            actor,
            code=args.code,
            load_ref=args.load,
            operator=args.operator,
            started_on=args.on or None,
        )
        return firing, render.firing_text(firing)
    if args.subcommand == "cooling":
        firing = firings.begin_cooling(store, actor, args.ref)
        return firing, render.firing_text(firing)
    if args.subcommand == "complete":
        firing = firings.complete_firing(
            store,
            actor,
            args.ref,
            witness_cone=args.witness_cone,
            peak_c=args.peak if args.peak else None,
            finished_on=args.on or None,
            notes=args.note,
        )
        return firing, render.firing_text(firing)
    if args.subcommand in ("fail", "abort"):
        outcome = "failed" if args.subcommand == "fail" else "aborted"
        firing = firings.end_firing_early(
            store,
            actor,
            args.ref,
            outcome=outcome,
            finished_on=args.on or None,
            notes=args.note,
        )
        return firing, render.firing_text(firing)
    if args.subcommand == "add-fault":
        firing = firings.add_fault(
            store,
            actor,
            args.ref,
            kind=args.kind,
            severity=args.severity,
            piece_ref=args.piece or None,
            note=args.note,
            on=args.on or None,
        )
        return firing, render.firing_text(firing)
    if args.subcommand == "show":
        firing = firings.get_firing(store, args.ref)
        return firing, render.firing_text(firing)
    if args.subcommand == "list":
        rows = firings.list_firings(store, status=args.status, kiln_ref=args.kiln)
        return rows, render.listing(
            [render.firing_line(row) for row in rows], "no firings"
        )
    stats = firings.kiln_stats(store, args.kiln)
    return stats, render.kiln_stats_text(stats)
