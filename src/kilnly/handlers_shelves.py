"""CLI handlers for shelves and shelf rentals."""

from __future__ import annotations

import argparse
from typing import Any

from . import render, shelves
from .store import Store
from .values import parse_money

Result = tuple[Any, str]


def shelf_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add":
        shelf = shelves.add_shelf(
            store,
            actor,
            code=args.code,
            location=args.location,
            size=args.size,
            capacity_pieces=args.capacity,
            monthly_rate_cents=parse_money(args.rate) if args.rate else 0,
        )
        return shelf, render.shelf_line(shelf)
    if args.subcommand == "show":
        shelf = shelves.get_shelf(store, args.ref)
        return shelf, render.shelf_line(shelf)
    if args.subcommand == "list":
        rows = shelves.list_shelves(store, status=args.status, size=args.size)
        return rows, render.listing(
            [render.shelf_line(row) for row in rows], "no shelves"
        )
    if args.subcommand == "occupancy":
        report = shelves.occupancy(store, on=args.on or None)
        return report, render.occupancy_text(report)
    if args.subcommand == "expiring":
        rows = shelves.expiring_rentals(
            store, on=args.on or None, within_days=args.within
        )
        return rows, render.listing(
            [render.rental_line(row) for row in rows], "no rentals expiring soon"
        )
    shelf = shelves.change_shelf_status(store, actor, args.ref, args.subcommand)
    return shelf, render.shelf_line(shelf)


def rental_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add":
        rental = shelves.add_rental(
            store,
            actor,
            shelf_ref=args.shelf,
            member_ref=args.member,
            starts_on=args.starts,
            ends_on=args.ends,
        )
        return rental, render.rental_text(rental)
    if args.subcommand == "show":
        rental = shelves.get_rental(store, args.rental_id)
        return rental, render.rental_text(rental)
    if args.subcommand == "list":
        rows = shelves.list_rentals(
            store, status=args.status, member_ref=args.member, shelf_ref=args.shelf
        )
        return rows, render.listing(
            [render.rental_line(row) for row in rows], "no shelf rentals"
        )
    if args.subcommand == "renew":
        rental = shelves.renew_rental(store, actor, args.rental_id, ends_on=args.ends)
        return rental, render.rental_text(rental)
    if args.subcommand == "end":
        rental = shelves.end_rental(store, actor, args.rental_id, on=args.on or None)
        return rental, render.rental_text(rental)
    if args.subcommand == "cancel":
        rental = shelves.cancel_rental(store, actor, args.rental_id, on=args.on or None)
        return rental, render.rental_text(rental)
    if args.subcommand == "invoice":
        invoice = shelves.invoice_rental(store, actor, args.rental_id)
        return invoice, render.invoice_text(invoice)
    if args.subcommand == "store-piece":
        rental = shelves.store_piece(
            store, actor, args.rental_id, piece_ref=args.piece, on=args.on or None
        )
        return rental, render.rental_text(rental)
    if args.subcommand == "remove-piece":
        rental = shelves.remove_piece(
            store, actor, args.rental_id, piece_ref=args.piece, on=args.on or None
        )
        return rental, render.rental_text(rental)
    summary = shelves.member_shelf_summary(store, args.member, on=args.on or None)
    return summary, render.member_shelf_text(summary)
