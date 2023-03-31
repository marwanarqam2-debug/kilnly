"""CLI handlers for slip casting and plaster molds."""

from __future__ import annotations

import argparse
from typing import Any

from . import casting, render
from .store import Store

Result = tuple[Any, str]


def mold_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add":
        row = casting.add_mold(
            store,
            actor,
            code=args.code,
            form=args.form,
            parts=args.parts,
            plaster_type=args.plaster,
            max_pours_before_recondition=args.recondition_after,
            lifetime_pours=args.lifetime,
            rest_hours=args.rest_hours,
            notes=args.notes,
        )
        return row, render.mold_line(row)
    if args.subcommand == "show":
        row = casting.get_mold(store, args.ref)
        return row, render.mold_line(row)
    if args.subcommand == "list":
        rows = casting.list_molds(store, status=args.status, form=args.form)
        return rows, render.listing(
            [render.mold_line(row) for row in rows], "no plaster molds"
        )
    if args.subcommand == "damage":
        row = casting.damage_mold(store, actor, args.ref, note=args.note)
        return row, render.mold_line(row)
    if args.subcommand == "repair":
        row = casting.repair_mold(
            store, actor, args.ref, note=args.note, at=args.at or None
        )
        return row, render.mold_line(row)
    if args.subcommand == "recondition":
        row = casting.recondition_mold(
            store, actor, args.ref, note=args.note, at=args.at or None
        )
        return row, render.mold_line(row)
    row = casting.retire_mold(store, actor, args.ref, note=args.note)
    return row, render.mold_line(row)


def slip_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add":
        row = casting.add_slip(
            store,
            actor,
            code=args.code,
            clay_ref=args.clay,
            gravity=args.gravity,
            viscosity_seconds=args.viscosity,
            deflocculant=args.deflocculant,
            volume_litres=args.volume,
            mixed_on=args.mixed or None,
            notes=args.notes,
        )
        return row, render.slip_line(row)
    if args.subcommand == "show":
        row = casting.get_slip(store, args.ref)
        return row, render.slip_line(row)
    if args.subcommand == "list":
        rows = casting.list_slips(store, status=args.status)
        return rows, render.listing(
            [render.slip_line(row) for row in rows], "no slip batches"
        )
    if args.subcommand == "test":
        row = casting.test_slip(
            store,
            actor,
            args.ref,
            gravity=args.gravity or None,
            viscosity_seconds=args.viscosity,
        )
        return row, render.slip_line(row)
    row = casting.set_slip_status(
        store, actor, args.ref, status=args.subcommand, note=args.note
    )
    return row, render.slip_line(row)


def casting_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "pour":
        row = casting.pour(
            store,
            actor,
            code=args.code,
            mold_ref=args.mold,
            slip_ref=args.slip,
            member_ref=args.member,
            dwell_minutes=args.dwell,
            at=args.at or None,
        )
        return row, render.pour_line(row)
    if args.subcommand == "show":
        row = casting.get_pour(store, args.ref)
        return row, render.pour_text(row)
    if args.subcommand == "list":
        rows = casting.list_pours(store, status=args.status, mold_ref=args.mold)
        return rows, render.listing(
            [render.pour_line(row) for row in rows], "no casting pours"
        )
    if args.subcommand == "drain":
        row = casting.drain(store, actor, args.ref, at=args.at or None)
        return row, render.pour_line(row)
    if args.subcommand == "demold":
        row = casting.demold(
            store,
            actor,
            args.ref,
            at=args.at or None,
            piece_code=args.piece_code,
            link_piece_ref=args.link_piece,
        )
        return row, render.pour_text(row)
    if args.subcommand == "defect":
        row = casting.record_defect(
            store,
            actor,
            args.ref,
            kind=args.kind,
            severity=args.severity,
            note=args.note,
            scrap_piece=args.scrap,
            on=args.on or None,
        )
        return row, render.pour_text(row)
    if args.subcommand == "wear":
        rows = casting.wear_due(store)
        return rows, render.listing(
            [render.mold_line(row) for row in rows],
            "no molds due reconditioning",
        )
    if args.subcommand == "defects":
        report = casting.defect_rates(store)
        return report, render.defect_rates_text(report)
    summary = casting.casting_summary(store)
    return summary, render.casting_summary_text(summary)
