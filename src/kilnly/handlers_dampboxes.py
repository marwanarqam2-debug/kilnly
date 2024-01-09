"""CLI handlers for damp boxes and drying cabinets."""

from __future__ import annotations

import argparse
from typing import Any

from . import dampboxes, render
from .store import Store

Result = tuple[Any, str]


def dampbox_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add":
        row = dampboxes.add_box(
            store,
            actor,
            code=args.code,
            name=args.name,
            kind=args.kind,
            capacity_slots=args.capacity_slots,
            rh_low=args.rh_low or 75,
            rh_high=args.rh_high or 90,
            location=args.location,
        )
        return row, render.dampbox_line(row)
    if args.subcommand == "show":
        row = dampboxes.get_box(store, args.ref)
        return row, render.dampbox_text(row)
    if args.subcommand == "list":
        rows = dampboxes.list_boxes(store, status=args.status)
        return rows, render.listing(
            [render.dampbox_line(row) for row in rows], "no damp boxes"
        )
    if args.subcommand == "retire":
        row = dampboxes.retire_box(store, actor, args.ref)
        return row, render.dampbox_line(row)
    if args.subcommand == "place":
        row = dampboxes.place_piece(
            store,
            actor,
            args.ref,
            piece_ref=args.piece,
            purpose=args.purpose,
            on=args.on or None,
        )
        return row, render.dampbox_text(row)
    if args.subcommand == "remove":
        row = dampboxes.remove_piece(
            store,
            actor,
            piece_ref=args.piece,
            outcome=args.outcome,
            on=args.on or None,
        )
        return row, render.dampbox_removal_text(row)
    if args.subcommand == "reading":
        row = dampboxes.record_reading(
            store,
            actor,
            args.ref,
            rh=args.rh,
            temp_c=args.temp_c or 20,
            on=args.on or None,
        )
        return row, render.dampbox_reading_text(row)
    if args.subcommand == "care":
        row = dampboxes.record_care(
            store,
            actor,
            args.ref,
            action=args.action,
            note=args.note,
            on=args.on or None,
        )
        return row, render.dampbox_care_text(row)
    if args.subcommand == "overdue":
        result = dampboxes.overdue_report(store, on=args.on or None)
        return result, render.dampbox_overdue_text(result)
    summary = dampboxes.dampbox_summary(store)
    return summary, render.dampbox_summary_text(summary)
