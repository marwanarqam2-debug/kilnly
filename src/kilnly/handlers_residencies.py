"""CLI handlers for the studio residency program."""

from __future__ import annotations

import argparse
from typing import Any

from . import render, residencies
from .store import Store
from .values import parse_money

Result = tuple[Any, str]


def residency_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add":
        row = residencies.create_residency(
            store,
            actor,
            code=args.code,
            member_ref=args.member,
            monthly_fee_cents=parse_money(args.fee, "monthly fee"),
            deposit_cents=parse_money(args.deposit, "deposit"),
            term_months=args.term,
            shelf_units=args.shelf_units,
            wheel_minutes=args.wheel_minutes,
            firing_credit_cents=parse_money(args.firing_credit, "firing credit"),
            shelf_overage_cents=parse_money(args.shelf_overage, "shelf overage"),
            wheel_overage_cents=parse_money(args.wheel_overage, "wheel overage"),
            capacity=args.capacity,
            on=args.on or None,
            notes=args.notes,
        )
        return row, render.residency_text(row)
    if args.subcommand == "show":
        row = residencies.get_residency(store, args.ref)
        return row, render.residency_text(row)
    if args.subcommand == "list":
        rows = residencies.list_residencies(
            store, status=args.status, member_ref=args.member
        )
        return rows, render.listing(
            [render.residency_line(row) for row in rows], "no residencies"
        )
    if args.subcommand == "usage":
        row = residencies.record_usage(
            store,
            actor,
            args.ref,
            shelf_units=args.shelf_units,
            wheel_minutes=args.wheel_minutes,
            firing_cents=parse_money(args.firing, "firing") if args.firing else 0,
            on=args.on or None,
        )
        return row, render.residency_text(row)
    if args.subcommand == "close-period":
        row = residencies.close_period(store, actor, args.ref, on=args.on or None)
        return row, render.residency_text(row)
    if args.subcommand == "pause":
        row = residencies.pause_residency(store, actor, args.ref, on=args.on or None)
        return row, render.residency_text(row)
    if args.subcommand == "resume":
        row = residencies.resume_residency(store, actor, args.ref, on=args.on or None)
        return row, render.residency_text(row)
    if args.subcommand == "damage":
        row = residencies.charge_damage(
            store,
            actor,
            args.ref,
            amount_cents=parse_money(args.amount, "damage amount"),
            note=args.note,
            on=args.on or None,
        )
        return row, render.residency_text(row)
    if args.subcommand == "renew":
        row = residencies.renew_residency(
            store,
            actor,
            args.ref,
            months=args.months,
            capacity=args.capacity,
            on=args.on or None,
        )
        return row, render.residency_text(row)
    if args.subcommand == "end":
        row = residencies.end_residency(
            store, actor, args.ref, on=args.on or None, note=args.note
        )
        return row, render.residency_text(row)
    if args.subcommand == "expire":
        rows = residencies.expire_due(store, actor, on=args.on or None)
        return rows, render.listing(
            [render.residency_line(row) for row in rows],
            "no residencies completed",
        )
    if args.subcommand == "renewal-due":
        rows = residencies.renewal_due(
            store, on=args.on or None, within_days=args.within
        )
        return rows, render.listing(
            [render.residency_renewal_line(row) for row in rows],
            "no residencies ending soon",
        )
    if args.subcommand == "occupancy":
        report = residencies.occupancy(store, capacity=args.capacity)
        return report, render.residency_occupancy_text(report)
    summary = residencies.residency_summary(store, on=args.on or None)
    return summary, render.residency_summary_text(summary)
