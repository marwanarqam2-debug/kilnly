"""CLI handlers for venues, consignment and retail sales."""

from __future__ import annotations

import argparse
from typing import Any

from . import render, sales
from .store import Store
from .values import parse_money

Result = tuple[Any, str]


def venue_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add":
        venue = sales.add_venue(
            store,
            actor,
            code=args.code,
            name=args.name,
            kind=args.kind,
            commission=args.commission,
            contact=args.contact,
        )
        return venue, render.venue_line(venue)
    if args.subcommand == "show":
        venue = sales.get_venue(store, args.ref)
        return venue, render.venue_line(venue)
    if args.subcommand == "list":
        rows = sales.list_venues(store, kind=args.kind)
        return rows, render.listing(
            [render.venue_line(row) for row in rows], "no venues"
        )
    venue = sales.close_venue(store, actor, args.ref)
    return venue, render.venue_line(venue)


def consignment_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add":
        row = sales.consign_piece(
            store,
            actor,
            piece_ref=args.piece,
            venue_ref=args.venue,
            asking_cents=parse_money(args.asking) if args.asking else 0,
            on=args.on or None,
        )
        return row, render.consignment_line(row)
    if args.subcommand == "show":
        row = sales.get_consignment(store, args.id)
        return row, render.consignment_line(row)
    if args.subcommand == "list":
        rows = sales.list_consignments(
            store, status=args.status, venue_ref=args.venue, member_ref=args.member
        )
        return rows, render.listing(
            [render.consignment_line(row) for row in rows], "no consignments"
        )
    if args.subcommand == "sell":
        row = sales.sell_consigned(
            store,
            actor,
            args.id,
            price_cents=parse_money(args.price) if args.price else 0,
            on=args.on or None,
        )
        return row, render.consignment_line(row)
    if args.subcommand == "return":
        row = sales.return_consigned(
            store, actor, args.id, on=args.on or None, note=args.note
        )
        return row, render.consignment_line(row)
    if args.subcommand == "lost":
        row = sales.lose_consigned(
            store, actor, args.id, on=args.on or None, note=args.note
        )
        return row, render.consignment_line(row)
    if args.subcommand == "settle":
        row = sales.settle_consignment(store, actor, args.id, on=args.on or None)
        return row, render.consignment_line(row)
    if args.subcommand == "rotation":
        rows = sales.rotation_report(store, on=args.on or None)
        return rows, render.listing(
            [render.rotation_line(row) for row in rows],
            "nothing due for rotation",
        )
    rows = sales.payouts_owed(store)
    return rows, render.listing(
        [render.payout_line(row) for row in rows], "no payouts owed"
    )


def sale_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "record":
        sale = sales.record_sale(
            store,
            actor,
            piece_ref=args.piece,
            buyer=args.buyer,
            price_cents=parse_money(args.price) if args.price else 0,
            discount=args.discount,
            method=args.method,
            on=args.on or None,
        )
        return sale, render.sale_line(sale)
    if args.subcommand == "show":
        sale = sales.get_sale(store, args.id)
        return sale, render.sale_line(sale)
    if args.subcommand == "list":
        rows = sales.list_sales(store, member_ref=args.member)
        return rows, render.listing(
            [render.sale_line(row) for row in rows], "no retail sales"
        )
    if args.subcommand == "refund":
        sale = sales.refund_sale(
            store, actor, args.id, on=args.on or None, note=args.note
        )
        return sale, render.sale_line(sale)
    summary = sales.sales_summary(
        store, since=args.since or None, until=args.until or None
    )
    return summary, render.sales_summary_text(summary)
