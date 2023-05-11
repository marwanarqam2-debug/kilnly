"""CLI handlers for ware pieces and their lifecycle."""

from __future__ import annotations

import argparse
from typing import Any

from . import pieces, render
from .store import Store
from .values import parse_money

Result = tuple[Any, str]
ACTIONS = (
    "trim",
    "dry",
    "bisque",
    "glaze",
    "glaze-fire",
    "finish",
    "sell",
    "break",
    "reclaim",
)


def piece_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add":
        piece = pieces.add_piece(
            store,
            actor,
            code=args.code,
            member_ref=args.member,
            clay_ref=args.clay,
            form=args.form,
            thickness_mm=args.thickness,
            height_mm=args.height,
            diameter_mm=args.diameter,
            weight_grams=args.weight,
            food_ware=args.food,
            price_cents=(parse_money(args.price) if args.price else 0),
            thrown_on=args.on or None,
            batch_ref=args.batch,
        )
        return piece, render.piece_line(piece)
    if args.subcommand == "show":
        piece = pieces.get_piece(store, args.ref)
        return piece, render.piece_line(piece)
    if args.subcommand == "list":
        rows = pieces.list_pieces(
            store,
            status=args.status,
            member_ref=args.member,
            clay_ref=args.clay,
        )
        return rows, render.listing(
            [render.piece_line(row) for row in rows], "no pieces"
        )
    if args.subcommand == "history":
        rows = pieces.piece_history(store, args.ref)
        return rows, render.listing(
            [render.piece_event_line(row) for row in rows], "no history"
        )
    if args.subcommand == "drying":
        rows = pieces.drying_report(store, on=args.on or None)
        return rows, render.listing(
            [render.drying_line(row) for row in rows],
            "nothing drying or awaiting trimming",
        )
    piece = pieces.advance(
        store,
        actor,
        args.ref,
        args.subcommand,
        on=args.on or None,
        glaze_ref=getattr(args, "glaze", ""),
        price_cents=(parse_money(args.price) if getattr(args, "price", "") else None),
        buyer=getattr(args, "buyer", ""),
        note=args.note,
    )
    return piece, render.piece_line(piece)
