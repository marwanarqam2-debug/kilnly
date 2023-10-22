"""CLI handlers for ware auctions."""

from __future__ import annotations

import argparse
from typing import Any

from . import auctions, render
from .store import Store
from .values import parse_money, parse_tenths

Result = tuple[Any, str]


def _money(value: str, field: str) -> int:
    return parse_money(value, field) if value else 0


def auction_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "create":
        row = auctions.create_auction(
            store,
            actor,
            code=args.code,
            piece_ref=args.piece,
            start_cents=parse_money(args.start, "start price"),
            reserve_cents=_money(args.reserve, "reserve"),
            buy_now_cents=_money(args.buy_now, "buy-now price"),
            commission_tenths=parse_tenths(args.commission, "commission")
            if args.commission
            else 100,
            starts_on=args.starts or None,
            ends_on=args.ends or None,
        )
        return row, render.auction_text(row)
    if args.subcommand == "show":
        row = auctions.get_auction(store, args.ref)
        return row, render.auction_text(row)
    if args.subcommand == "list":
        rows = auctions.list_auctions(store, status=args.status, seller_ref=args.seller)
        return rows, render.listing(
            [render.auction_line(row) for row in rows], "no auctions"
        )
    if args.subcommand == "bid":
        row = auctions.place_bid(
            store,
            actor,
            args.ref,
            bidder_ref=args.bidder,
            max_cents=parse_money(args.max, "maximum bid"),
            on=args.on or None,
        )
        return row, render.auction_text(row)
    if args.subcommand == "close":
        row = auctions.close_auction(store, actor, args.ref, on=args.on or None)
        return row, render.auction_text(row)
    if args.subcommand == "cancel":
        row = auctions.cancel_auction(
            store, actor, args.ref, on=args.on or None, reason=args.reason
        )
        return row, render.auction_text(row)
    if args.subcommand == "settle":
        row = auctions.settle_auction(store, actor, args.ref, on=args.on or None)
        return row, render.auction_text(row)
    if args.subcommand == "default":
        row = auctions.default_auction(store, actor, args.ref, on=args.on or None)
        return row, render.auction_text(row)
    if args.subcommand == "second-chance":
        row = auctions.second_chance(store, actor, args.ref, on=args.on or None)
        return row, render.auction_text(row)
    summary = auctions.auction_summary(store, on=args.on or None)
    return summary, render.auction_summary_text(summary)
