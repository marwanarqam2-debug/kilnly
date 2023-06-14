"""CLI handlers for retail returns, exchanges and warranty."""

from __future__ import annotations

import argparse
from typing import Any

from . import render, returns
from .store import Store
from .values import parse_money

Result = tuple[Any, str]


def return_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "open":
        row = returns.open_return(
            store,
            actor,
            code=args.code,
            sale_id=args.sale,
            kind=args.kind,
            reason=args.reason,
            restocking=(float(args.restocking) if args.restocking else None),
            buyer_member_ref=args.buyer_member,
            on=args.on or None,
            notes=args.notes,
        )
        return row, render.return_text(row)
    if args.subcommand == "show":
        row = returns.get_return(store, args.ref)
        return row, render.return_text(row)
    if args.subcommand == "list":
        rows = returns.list_returns(
            store,
            status=args.status,
            kind=args.kind,
            reason=args.reason,
            piece_ref=args.piece,
        )
        return rows, render.listing(
            [render.return_line(row) for row in rows], "no returns"
        )
    if args.subcommand == "assess":
        row = returns.assess_return(
            store, actor, args.ref, condition=args.condition, note=args.note
        )
        return row, render.return_text(row)
    if args.subcommand == "settle":
        row = returns.settle_return(
            store,
            actor,
            args.ref,
            refund_method=args.method,
            gift_card_ref=args.gift_card,
            exchange_piece_ref=args.piece,
            outcome=args.outcome,
            repair_cost_cents=(
                parse_money(args.repair_cost, "repair cost") if args.repair_cost else 0
            ),
            on=args.on or None,
        )
        return row, render.return_text(row)
    if args.subcommand == "reject":
        row = returns.reject_return(
            store, actor, args.ref, reason=args.reason, on=args.on or None
        )
        return row, render.return_text(row)
    if args.subcommand == "withdraw":
        row = returns.withdraw_return(
            store, actor, args.ref, note=args.note, on=args.on or None
        )
        return row, render.return_text(row)
    if args.subcommand == "liability":
        rows = returns.open_liability(store, on=args.on or None)
        return rows, render.listing(
            [render.return_liability_line(row) for row in rows],
            "no open returns",
        )
    if args.subcommand == "by-reason":
        rows = returns.returns_by_reason(store)
        return rows, render.listing(
            [render.return_reason_line(row) for row in rows],
            "no settled returns",
        )
    if args.subcommand == "warranty":
        rows = returns.warranty_outcomes(store)
        return rows, render.listing(
            [render.warranty_outcome_line(row) for row in rows],
            "no settled warranty claims",
        )
    summary = returns.returns_summary(store, on=args.on or None)
    return summary, render.returns_summary_text(summary)
