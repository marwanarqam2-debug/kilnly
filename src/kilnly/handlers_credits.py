"""CLI handlers for prepaid firing credit packs."""

from __future__ import annotations

import argparse
from typing import Any

from . import credits, render
from .store import Store
from .values import parse_money

Result = tuple[Any, str]


def credits_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "buy":
        row = credits.buy_pack(
            store,
            actor,
            code=args.code,
            member_ref=args.member,
            face_cents=parse_money(args.face, "face value"),
            price_cents=parse_money(args.price, "price") if args.price else 0,
            valid_days=args.valid_days,
            on=args.on or None,
            notes=args.notes,
        )
        return row, render.credit_pack_text(row)
    if args.subcommand == "show":
        row = credits.get_pack(store, args.ref)
        return row, render.credit_pack_text(row)
    if args.subcommand == "list":
        rows = credits.list_packs(store, status=args.status, member_ref=args.member)
        return rows, render.listing(
            [render.credit_pack_line(row) for row in rows], "no credit packs"
        )
    if args.subcommand == "balance":
        report = credits.member_balance(store, args.member, on=args.on or None)
        return report, render.credit_balance_text(report)
    if args.subcommand == "redeem":
        result = credits.redeem(
            store,
            actor,
            member_ref=args.member,
            invoice_id=args.invoice,
            amount_cents=parse_money(args.amount, "redemption amount"),
            on=args.on or None,
        )
        return result, render.credit_redeem_text(result)
    if args.subcommand == "redeem-load":
        result = credits.redeem_load_fees(
            store,
            actor,
            member_ref=args.member,
            load_ref=args.load,
            amount_cents=parse_money(args.amount, "amount") if args.amount else 0,
            on=args.on or None,
        )
        return result, render.credit_redeem_text(result)
    if args.subcommand == "expire":
        rows = credits.expire_packs(store, actor, on=args.on or None)
        return rows, render.listing(
            [render.credit_pack_line(row) for row in rows], "no packs expired"
        )
    if args.subcommand == "refund":
        result = credits.refund_member(
            store,
            actor,
            args.member,
            haircut=float(args.haircut),
            on=args.on or None,
        )
        return result, render.credit_refund_text(result)
    if args.subcommand == "low":
        rows = credits.low_balance(
            store,
            threshold_cents=parse_money(args.threshold, "threshold"),
            on=args.on or None,
        )
        return rows, render.listing(
            [render.credit_low_line(row) for row in rows],
            "no members low on credit",
        )
    if args.subcommand == "expiring":
        rows = credits.expiring(store, on=args.on or None, within_days=args.within)
        return rows, render.listing(
            [render.credit_expiring_line(row) for row in rows],
            "no credit expiring soon",
        )
    summary = credits.credit_summary(store, on=args.on or None)
    return summary, render.credit_summary_text(summary)
