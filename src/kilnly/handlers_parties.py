"""CLI handlers for private parties and group events."""

from __future__ import annotations

import argparse
from typing import Any

from . import parties, render
from .store import Store
from .values import parse_money

Result = tuple[Any, str]


def party_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "quote":
        row = parties.quote_party(
            store,
            actor,
            code=args.code,
            host_ref=args.host,
            kind=args.kind,
            format=args.format,
            event_on=args.event_on,
            starts_at=args.starts_at,
            duration_minutes=args.duration,
            guests=args.guests,
            price_per_guest_cents=(
                parse_money(args.price, "price per guest") if args.price else 0
            ),
            min_guests=args.min_guests,
            pieces_per_guest=args.pieces,
            deposit=(float(args.deposit) if args.deposit else None),
            booked_on=args.on or None,
            notes=args.notes,
        )
        return row, render.party_text(row)
    if args.subcommand == "show":
        row = parties.get_party(store, args.ref)
        return row, render.party_text(row)
    if args.subcommand == "list":
        rows = parties.list_parties(
            store, status=args.status, kind=args.kind, host_ref=args.host
        )
        return rows, render.listing(
            [render.party_line(row) for row in rows], "no parties"
        )
    if args.subcommand == "addon":
        row = parties.add_addon(
            store,
            actor,
            args.ref,
            kind=args.kind,
            qty=args.qty,
            unit_cents=parse_money(args.price, "add-on price") if args.price else 0,
            note=args.note,
        )
        return row, render.party_text(row)
    if args.subcommand == "staff":
        row = parties.assign_staff(
            store, actor, args.ref, member_ref=args.member, role=args.role
        )
        return row, render.party_text(row)
    if args.subcommand == "confirm":
        row = parties.confirm_party(store, actor, args.ref, on=args.on or None)
        return row, render.party_text(row)
    if args.subcommand == "reschedule":
        row = parties.reschedule_party(
            store,
            actor,
            args.ref,
            event_on=args.event_on,
            starts_at=args.starts_at,
            on=args.on or None,
            reason=args.reason,
        )
        return row, render.party_text(row)
    if args.subcommand == "cancel":
        row = parties.cancel_party(
            store, actor, args.ref, reason=args.reason, on=args.on or None
        )
        return row, render.party_text(row)
    if args.subcommand == "complete":
        row = parties.complete_party(
            store,
            actor,
            args.ref,
            guests_actual=args.guests,
            pieces_made=args.pieces_made,
            pieces_broken=args.pieces_broken,
            on=args.on or None,
        )
        return row, render.party_text(row)
    if args.subcommand == "pickup":
        row = parties.record_pickup(
            store, actor, args.ref, on=args.on or None, note=args.note
        )
        return row, render.party_text(row)
    if args.subcommand == "upcoming":
        rows = parties.upcoming_parties(store, on=args.on or None, days=args.days)
        return rows, render.listing(
            [render.upcoming_party_line(row) for row in rows],
            "no upcoming parties",
        )
    if args.subcommand == "unclaimed":
        rows = parties.unclaimed_parties(store, on=args.on or None)
        return rows, render.listing(
            [render.unclaimed_party_line(row) for row in rows],
            "no unclaimed party pieces",
        )
    if args.subcommand == "revenue":
        rows = parties.revenue_by_kind(store)
        return rows, render.listing(
            [render.party_revenue_line(row) for row in rows],
            "no completed parties",
        )
    summary = parties.party_summary(store, on=args.on or None)
    return summary, render.party_summary_text(summary)
