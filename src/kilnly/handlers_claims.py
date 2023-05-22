"""CLI handlers for firing damage claims."""

from __future__ import annotations

import argparse
from typing import Any

from . import claims, render
from .store import Store
from .values import parse_money

Result = tuple[Any, str]


def claim_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "file":
        row = claims.file_claim(
            store,
            actor,
            code=args.code,
            piece_ref=args.piece,
            cause=args.cause,
            firing_ref=args.firing,
            fault_id=args.fault,
            declared_cents=(
                parse_money(args.declared, "declared value") if args.declared else 0
            ),
            description=args.description,
            on=args.on or None,
        )
        return row, render.claim_text(row)
    if args.subcommand == "show":
        row = claims.get_claim(store, args.ref)
        return row, render.claim_text(row)
    if args.subcommand == "list":
        rows = claims.list_claims(
            store,
            status=args.status,
            member_ref=args.member,
            cause=args.cause,
        )
        return rows, render.listing(
            [render.claim_line(row) for row in rows], "no damage claims"
        )
    if args.subcommand == "review":
        row = claims.review_claim(
            store, actor, args.ref, note=args.note, on=args.on or None
        )
        return row, render.claim_text(row)
    if args.subcommand == "approve":
        row = claims.approve_claim(
            store,
            actor,
            args.ref,
            assessed_cents=(
                parse_money(args.assessed, "assessed value") if args.assessed else 0
            ),
            deductible=float(args.deductible),
            cause=args.cause,
            note=args.note,
            on=args.on or None,
        )
        return row, render.claim_text(row)
    if args.subcommand == "deny":
        row = claims.deny_claim(
            store, actor, args.ref, reason=args.reason, on=args.on or None
        )
        return row, render.claim_text(row)
    if args.subcommand == "withdraw":
        row = claims.withdraw_claim(
            store, actor, args.ref, note=args.note, on=args.on or None
        )
        return row, render.claim_text(row)
    if args.subcommand == "settle":
        row = claims.settle_claim(
            store, actor, args.ref, method=args.method, on=args.on or None
        )
        return row, render.claim_text(row)
    if args.subcommand == "ageing":
        rows = claims.ageing(store, on=args.on or None)
        return rows, render.listing(
            [render.claim_ageing_line(row) for row in rows],
            "no claims past the decision target",
        )
    summary = claims.claim_summary(store, on=args.on or None)
    return summary, render.claim_summary_text(summary)
