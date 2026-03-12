"""CLI handlers for firing logs."""

from __future__ import annotations

import argparse
from typing import Any

from . import firings, pyro, render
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
            operator_member=args.operator_member,
            supervisor_member=args.supervisor_member,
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
    if args.subcommand == "add-reading":
        reading = pyro.add_reading(
            store,
            actor,
            args.ref,
            elapsed_minutes=args.elapsed,
            temp_c=args.temp,
            zone=args.zone,
            source=args.source,
            note=args.note,
        )
        return reading, render.reading_line(reading)
    if args.subcommand == "readings":
        rows = pyro.list_readings(store, args.ref, zone=args.zone)
        return rows, render.listing(
            [render.reading_line(row) for row in rows], "no readings recorded"
        )
    if args.subcommand == "curve":
        report = pyro.curve_report(store, args.ref)
        return report, render.curve_text(report)
    if args.subcommand == "add-cone-pack":
        pack = pyro.add_cone_pack(
            store,
            actor,
            args.ref,
            shelf_no=args.shelf,
            target_cone=args.cone,
            note=args.note,
        )
        return pack, render.cone_pack_line(pack)
    if args.subcommand == "record-cone-pack":
        pack = pyro.record_cone_pack(
            store,
            actor,
            args.ref,
            shelf_no=args.shelf,
            guide_state=args.guide,
            target_state=args.target,
            guard_state=args.guard,
            on=args.on or None,
            note=args.note,
        )
        return pack, render.cone_pack_line(pack)
    if args.subcommand == "cone-packs":
        rows = pyro.list_cone_packs(store, args.ref)
        return rows, render.listing(
            [render.cone_pack_line(row) for row in rows], "no cone packs placed"
        )
    if args.subcommand == "uniformity":
        report = pyro.uniformity_report(store, args.ref)
        return report, render.uniformity_text(report)
    if args.subcommand == "yield":
        report = firings.yield_report(
            store, since=args.since or None, until=args.until or None
        )
        return report, render.yield_text(report)
    stats = firings.kiln_stats(store, args.kiln)
    return stats, render.kiln_stats_text(stats)
