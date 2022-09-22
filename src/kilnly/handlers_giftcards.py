"""CLI handlers for gift cards."""

from __future__ import annotations

import argparse
from typing import Any

from . import giftcards, render
from .store import Store
from .values import parse_money

Result = tuple[Any, str]


def gift_card_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "issue":
        card = giftcards.issue_card(
            store,
            actor,
            code=args.code,
            amount_cents=parse_money(args.amount, "gift card amount"),
            purchaser_ref=args.purchaser or None,
            recipient=args.recipient,
            issued_on=args.on or None,
            valid_days=args.valid_days,
            expires_on=args.expires or None,
            invoice_purchaser=args.invoice,
        )
        return card, render.gift_card_line(card)
    if args.subcommand == "show":
        card = giftcards.get_card(store, args.ref, on=args.on or None)
        return card, render.gift_card_text(card)
    if args.subcommand == "list":
        rows = giftcards.list_cards(
            store,
            status=args.status,
            purchaser_ref=args.purchaser,
            on=args.on or None,
        )
        return rows, render.listing(
            [render.gift_card_line(row) for row in rows], "no gift cards"
        )
    if args.subcommand == "redeem":
        card = giftcards.redeem_card(
            store,
            actor,
            args.ref,
            invoice_id=args.invoice,
            amount_cents=(
                parse_money(args.amount, "redemption amount") if args.amount else None
            ),
            on=args.on or None,
            note=args.note,
        )
        return card, render.redeem_line(card)
    if args.subcommand == "refund":
        card = giftcards.refund_to_card(
            store,
            actor,
            args.ref,
            amount_cents=parse_money(args.amount, "refund amount"),
            note=args.note,
            on=args.on or None,
        )
        return card, render.gift_card_line(card)
    if args.subcommand == "transfer":
        card = giftcards.transfer_card(
            store,
            actor,
            args.ref,
            recipient=args.recipient,
            on=args.on or None,
        )
        return card, render.gift_card_line(card)
    if args.subcommand == "void":
        card = giftcards.void_card(
            store, actor, args.ref, note=args.note, on=args.on or None
        )
        return card, render.gift_card_line(card)
    if args.subcommand == "expire":
        result = giftcards.expire_cards(store, actor, on=args.on or None)
        return result, render.expire_text(result)
    report = giftcards.liability_report(store, on=args.on or None)
    return report, render.liability_text(report)
