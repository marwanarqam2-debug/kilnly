"""CLI handlers for glaze waste and disposal compliance."""

from __future__ import annotations

import argparse
from typing import Any

from . import render, waste
from .store import Store
from .values import parse_money

Result = tuple[Any, str]


def waste_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "drum-add":
        row = waste.add_drum(
            store,
            actor,
            code=args.code,
            hazard_class=args.hazard,
            capacity_litres=args.capacity,
            location=args.location,
            opened_on=args.opened or None,
            inspection_interval_days=args.inspection_interval_days,
            notes=args.notes,
        )
        return row, render.waste_drum_line(row)
    if args.subcommand == "drum-show":
        row = waste.get_drum(store, args.ref)
        return row, render.waste_drum_text(row)
    if args.subcommand == "drum-list":
        rows = waste.list_drums(store, status=args.status, hazard_class=args.hazard)
        return rows, render.listing(
            [render.waste_drum_line(row) for row in rows], "no waste drums"
        )
    if args.subcommand == "add":
        row = waste.add_waste(
            store,
            actor,
            args.ref,
            volume_litres=args.volume,
            description=args.description,
            chemical_ref=args.chemical,
            glaze_ref=args.glaze,
            member_ref=args.member,
            on=args.on or None,
        )
        return row, render.waste_drum_line(row)
    if args.subcommand == "inspect":
        row = waste.inspect_drum(
            store,
            actor,
            args.ref,
            result=args.result,
            on=args.on or None,
            note=args.note,
        )
        return row, render.waste_drum_line(row)
    if args.subcommand == "seal":
        row = waste.seal_drum(
            store, actor, args.ref, on=args.on or None, note=args.note
        )
        return row, render.waste_drum_line(row)
    if args.subcommand == "manifest-create":
        row = waste.create_manifest(
            store,
            actor,
            code=args.code,
            hauler=args.hauler,
            licence=args.licence,
            scheduled_on=args.scheduled or None,
            cost_cents=parse_money(args.cost) if args.cost else 0,
            notes=args.notes,
        )
        return row, render.waste_manifest_line(row)
    if args.subcommand == "manifest-show":
        row = waste.get_manifest(store, args.ref)
        return row, render.waste_manifest_text(row)
    if args.subcommand == "manifest-list":
        rows = waste.list_manifests(store, status=args.status)
        return rows, render.listing(
            [render.waste_manifest_line(row) for row in rows],
            "no waste manifests",
        )
    if args.subcommand == "manifest-add-drum":
        row = waste.add_drum_to_manifest(store, actor, args.ref, drum_ref=args.drum)
        return row, render.waste_manifest_text(row)
    if args.subcommand == "manifest-schedule":
        row = waste.schedule_manifest(
            store,
            actor,
            args.ref,
            scheduled_on=args.scheduled or None,
            cost_cents=parse_money(args.cost) if args.cost else None,
        )
        return row, render.waste_manifest_line(row)
    if args.subcommand == "manifest-collect":
        row = waste.collect_manifest(store, actor, args.ref, on=args.on or None)
        return row, render.waste_manifest_text(row)
    if args.subcommand == "manifest-dispose":
        row = waste.dispose_manifest(
            store,
            actor,
            args.ref,
            certificate=args.certificate,
            on=args.on or None,
        )
        return row, render.waste_manifest_line(row)
    if args.subcommand == "manifest-cancel":
        row = waste.cancel_manifest(store, actor, args.ref, note=args.note)
        return row, render.waste_manifest_line(row)
    if args.subcommand == "overdue":
        rows = waste.overdue_drums(store, on=args.on or None)
        return rows, render.listing(
            [render.waste_drum_line(row) for row in rows],
            "no drums past their pickup deadline",
        )
    if args.subcommand == "inspection-due":
        rows = waste.inspection_due(store, on=args.on or None)
        return rows, render.listing(
            [render.waste_drum_line(row) for row in rows],
            "no drum inspections due",
        )
    if args.subcommand == "fill-alerts":
        rows = waste.fill_alerts(store)
        return rows, render.listing(
            [render.waste_drum_line(row) for row in rows], "no nearly-full drums"
        )
    if args.subcommand == "allocations":
        rows = waste.cost_allocations(store)
        return rows, render.listing(
            [render.waste_allocation_line(row) for row in rows],
            "no disposal costs allocated",
        )
    summary = waste.waste_summary(store, on=args.on or None)
    return summary, render.waste_summary_text(summary)
