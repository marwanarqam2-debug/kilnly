"""CLI handlers for matched ware sets."""

from __future__ import annotations

import argparse
from typing import Any

from . import render, ware_sets
from .store import Store

Result = tuple[Any, str]


def set_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add":
        row = ware_sets.create_set(
            store,
            actor,
            code=args.code,
            name=args.name,
            member_ref=args.member,
            targets=args.target,
            bundle_discount=float(args.bundle_discount or 0),
            allow_mixed=args.allow_mixed,
            on=args.on or None,
            notes=args.notes,
        )
        return row, render.set_text(row)
    if args.subcommand == "show":
        row = ware_sets.get_set(store, args.ref)
        return row, render.set_text(row)
    if args.subcommand == "list":
        rows = ware_sets.list_sets(store, status=args.status, member_ref=args.member)
        return rows, render.listing(
            [render.set_line(row) for row in rows], "no ware sets"
        )
    if args.subcommand == "add-piece":
        row = ware_sets.add_piece(
            store, actor, args.ref, piece_ref=args.piece, on=args.on or None
        )
        return row, render.set_line(row)
    if args.subcommand == "remove-piece":
        row = ware_sets.remove_piece(
            store,
            actor,
            args.ref,
            piece_ref=args.piece,
            note=args.note,
            on=args.on or None,
        )
        return row, render.set_line(row)
    if args.subcommand == "replace":
        row = ware_sets.replace_piece(
            store,
            actor,
            args.ref,
            piece_ref=args.piece,
            replacement_ref=args.replacement,
            note=args.note,
            on=args.on or None,
        )
        return row, render.set_line(row)
    if args.subcommand == "sell":
        row = ware_sets.sell_set(
            store,
            actor,
            args.ref,
            buyer=args.buyer,
            method=args.method,
            on=args.on or None,
        )
        return row, render.set_text(row)
    if args.subcommand == "break-up":
        row = ware_sets.break_up(
            store, actor, args.ref, note=args.note, on=args.on or None
        )
        return row, render.set_line(row)
    summary = ware_sets.sets_summary(store)
    return summary, render.sets_summary_text(summary)
