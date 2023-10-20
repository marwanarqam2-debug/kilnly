"""CLI handlers for abandoned ware cases."""

from __future__ import annotations

import argparse
from typing import Any

from . import abandoned, render
from .store import Store
from .values import parse_money

Result = tuple[Any, str]


def abandoned_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "open":
        row = abandoned.open_case(
            store,
            actor,
            code=args.code,
            piece_ref=args.piece,
            on=args.on or None,
            idle_days=args.idle_days,
            grace_days=args.grace_days,
            daily_fee_cents=parse_money(args.daily_fee, "daily fee")
            if args.daily_fee
            else abandoned.DEFAULT_DAILY_FEE_CENTS,
            note=args.note,
        )
        return row, render.abandoned_case_text(row)
    if args.subcommand == "show":
        row = abandoned.get_case(store, args.ref)
        return row, render.abandoned_case_text(row)
    if args.subcommand == "list":
        rows = abandoned.list_cases(store, status=args.status, member_ref=args.member)
        return rows, render.listing(
            [render.abandoned_case_line(row) for row in rows],
            "no abandoned cases",
        )
    if args.subcommand == "candidates":
        rows = abandoned.candidates(store, on=args.on or None, idle_days=args.idle_days)
        return rows, render.listing(
            [render.abandoned_candidate_line(row) for row in rows],
            "no idle ware",
        )
    if args.subcommand == "notice":
        row = abandoned.send_notice(
            store,
            actor,
            args.ref,
            channel=args.channel,
            on=args.on or None,
            detail=args.detail,
        )
        return row, render.abandoned_case_text(row)
    if args.subcommand == "claim":
        row = abandoned.claim_case(
            store, actor, args.ref, member_ref=args.member, on=args.on or None
        )
        return row, render.abandoned_case_text(row)
    if args.subcommand == "collect":
        row = abandoned.collect_case(store, actor, args.ref, on=args.on or None)
        return row, render.abandoned_case_text(row)
    if args.subcommand == "withdraw-claim":
        row = abandoned.withdraw_claim(
            store, actor, args.ref, on=args.on or None, reason=args.reason
        )
        return row, render.abandoned_case_text(row)
    if args.subcommand == "dispose":
        row = abandoned.dispose_case(
            store,
            actor,
            args.ref,
            method=args.method,
            on=args.on or None,
            proceeds_cents=parse_money(args.proceeds, "proceeds")
            if args.proceeds
            else 0,
            detail=args.detail,
        )
        return row, render.abandoned_case_text(row)
    if args.subcommand == "withdraw":
        row = abandoned.withdraw_case(
            store, actor, args.ref, reason=args.reason, on=args.on or None
        )
        return row, render.abandoned_case_text(row)
    summary = abandoned.abandoned_summary(store, on=args.on or None)
    return summary, render.abandoned_summary_text(summary)
