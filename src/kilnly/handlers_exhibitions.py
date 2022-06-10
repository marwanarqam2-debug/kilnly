"""CLI handlers for exhibitions, markets and juried entries."""

from __future__ import annotations

import argparse
from typing import Any

from . import exhibitions, render
from .store import Store
from .values import parse_money

Result = tuple[Any, str]


def exhibition_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add":
        exhibition = exhibitions.add_exhibition(
            store,
            actor,
            code=args.code,
            name=args.name,
            kind=args.kind,
            location=args.location,
            starts_on=args.starts,
            ends_on=args.ends,
            entry_deadline=args.deadline,
            entry_fee_cents=parse_money(args.fee) if args.fee else 0,
            capacity=args.capacity,
        )
        return exhibition, render.exhibition_line(exhibition)
    if args.subcommand == "show":
        exhibition = exhibitions.get_exhibition(store, args.ref)
        return exhibition, render.exhibition_line(exhibition)
    if args.subcommand == "list":
        rows = exhibitions.list_exhibitions(store, status=args.status, kind=args.kind)
        return rows, render.listing(
            [render.exhibition_line(row) for row in rows], "no exhibitions"
        )
    if args.subcommand == "close":
        exhibition = exhibitions.close_exhibition(store, actor, args.ref)
        return exhibition, render.exhibition_line(exhibition)
    if args.subcommand == "cancel":
        exhibition = exhibitions.cancel_exhibition(store, actor, args.ref)
        return exhibition, render.exhibition_line(exhibition)
    report = exhibitions.exhibition_report(store, args.ref)
    return report, render.exhibition_report_text(report)


def entry_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "enter":
        entry = exhibitions.enter_piece(
            store,
            actor,
            exhibition_ref=args.exhibition,
            piece_ref=args.piece,
            member_ref=args.member,
            on=args.on or None,
        )
        return entry, render.entry_line(entry)
    if args.subcommand == "show":
        entry = exhibitions.get_entry(store, args.id)
        return entry, render.entry_line(entry)
    if args.subcommand == "list":
        rows = exhibitions.list_entries(
            store,
            exhibition_ref=args.exhibition,
            status=args.status,
            member_ref=args.member,
        )
        return rows, render.listing(
            [render.entry_line(row) for row in rows], "no entries"
        )
    if args.subcommand == "decide":
        entry = exhibitions.decide_entry(
            store,
            actor,
            args.id,
            decision=args.decision,
            note=args.note,
            on=args.on or None,
        )
        return entry, render.entry_line(entry)
    if args.subcommand == "withdraw":
        entry = exhibitions.withdraw_entry(store, actor, args.id, on=args.on or None)
        return entry, render.entry_line(entry)
    if args.subcommand == "check-in":
        entry = exhibitions.check_in(store, actor, args.id, on=args.on or None)
        return entry, render.entry_line(entry)
    if args.subcommand == "check-out":
        entry = exhibitions.check_out(store, actor, args.id, on=args.on or None)
        return entry, render.entry_line(entry)
    entry = exhibitions.award_entry(store, actor, args.id, award=args.award)
    return entry, render.entry_line(entry)
