"""CLI handlers for studio access fobs."""

from __future__ import annotations

import argparse
from typing import Any

from . import access, render
from .store import Store
from .values import parse_money

Result = tuple[Any, str]


def access_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "issue":
        row = access.issue_fob(
            store,
            actor,
            code=args.code,
            member_ref=args.member,
            zones=[z.strip() for z in args.zones.split(",") if z.strip()],
            deposit_cents=(parse_money(args.deposit, "deposit") if args.deposit else 0),
            on=args.on or None,
            notes=args.notes,
        )
        return row, render.fob_text(row)
    if args.subcommand == "show":
        row = access.get_fob(store, args.ref)
        return row, render.fob_text(row)
    if args.subcommand == "list":
        rows = access.list_fobs(store, status=args.status, member_ref=args.member)
        return rows, render.listing(
            [render.fob_line(row) for row in rows], "no access fobs"
        )
    if args.subcommand == "grant-zone":
        row = access.grant_zone(store, actor, args.ref, zone=args.zone)
        return row, render.fob_text(row)
    if args.subcommand == "revoke-zone":
        row = access.revoke_zone(store, actor, args.ref, zone=args.zone)
        return row, render.fob_text(row)
    if args.subcommand == "tap":
        result = access.tap(
            store,
            actor,
            args.ref,
            zone=args.zone,
            direction=args.direction,
            on=args.on or None,
            at=args.at,
        )
        return result, render.tap_text(result)
    if args.subcommand == "suspend":
        row = access.suspend_fob(
            store, actor, args.ref, reason=args.reason, on=args.on or None
        )
        return row, render.fob_text(row)
    if args.subcommand == "reinstate":
        row = access.reinstate_fob(
            store, actor, args.ref, reason=args.reason, on=args.on or None
        )
        return row, render.fob_text(row)
    if args.subcommand == "lost":
        row = access.report_lost(
            store,
            actor,
            args.ref,
            replacement_fee_cents=(
                parse_money(args.fee, "replacement fee") if args.fee else 0
            ),
            on=args.on or None,
        )
        return row, render.fob_text(row)
    if args.subcommand == "return":
        row = access.return_fob(
            store,
            actor,
            args.ref,
            deposit_refunded=not args.forfeit,
            reason=args.reason,
            on=args.on or None,
        )
        return row, render.fob_text(row)
    if args.subcommand == "occupancy":
        rows = access.occupancy(store)
        return rows, render.listing(
            [render.occupancy_line(row) for row in rows],
            "nobody inside",
        )
    if args.subcommand == "denied":
        rows = access.denied_taps(store, since=args.since or None)
        return rows, render.listing(
            [render.denied_line(row) for row in rows], "no denied taps"
        )
    summary = access.access_summary(store)
    return summary, render.access_summary_text(summary)
