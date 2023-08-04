"""CLI handlers for the volunteer program."""

from __future__ import annotations

import argparse
from typing import Any

from . import render, volunteers
from .store import Store
from .values import parse_money

Result = tuple[Any, str]


def volunteer_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "enroll":
        row = volunteers.enroll(
            store,
            actor,
            code=args.code,
            member_ref=args.member,
            skills=args.skills,
            on=args.on or None,
            notes=args.notes,
        )
        return row, render.volunteer_text(row)
    if args.subcommand == "show":
        row = volunteers.get_volunteer(store, args.ref)
        return row, render.volunteer_text(row)
    if args.subcommand == "list":
        rows = volunteers.list_volunteers(store, status=args.status)
        return rows, render.listing(
            [render.volunteer_line(row) for row in rows], "no volunteers"
        )
    if args.subcommand in ("suspend", "reinstate", "leave"):
        row = volunteers.change_status(
            store, actor, args.ref, action=args.subcommand, on=args.on or None
        )
        return row, render.volunteer_text(row)
    if args.subcommand == "redeem":
        row = volunteers.redeem_credit(
            store,
            actor,
            args.ref,
            amount_cents=parse_money(args.amount, "redemption amount"),
            on=args.on or None,
        )
        return row, render.volunteer_text(row)
    if args.subcommand == "expire-credit":
        result = volunteers.expire_credit(store, actor, on=args.on or None)
        return result, render.expire_credit_text(result)
    if args.subcommand == "unfilled":
        rows = volunteers.unfilled_shifts(store, on=args.on or None, days=args.days)
        return rows, render.listing(
            [render.unfilled_shift_line(row) for row in rows],
            "no unfilled shifts",
        )
    if args.subcommand == "hours":
        rows = volunteers.hours_by_role(store)
        return rows, render.listing(
            [render.volunteer_hours_line(row) for row in rows],
            "no completed shifts",
        )
    summary = volunteers.volunteer_summary(store, on=args.on or None)
    return summary, render.volunteer_summary_text(summary)


def shift_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "post":
        row = volunteers.post_shift(
            store,
            actor,
            code=args.code,
            role=args.role,
            shift_on=args.shift_on,
            starts_at=args.starts_at,
            duration_minutes=args.duration,
            slots=args.slots,
            rate_cents_per_hour=(
                parse_money(args.rate, "credit rate per hour")
                if args.rate
                else volunteers.DEFAULT_RATE_CENTS
            ),
            posted_on=args.on or None,
            notes=args.notes,
        )
        return row, render.shift_text(row)
    if args.subcommand == "show":
        row = volunteers.get_shift(store, args.ref)
        return row, render.shift_text(row)
    if args.subcommand == "list":
        rows = volunteers.list_shifts(store, status=args.status, role=args.role)
        return rows, render.listing(
            [render.shift_line(row) for row in rows], "no shifts"
        )
    if args.subcommand == "signup":
        row = volunteers.sign_up(
            store,
            actor,
            args.ref,
            volunteer_ref=args.volunteer,
            on=args.on or None,
        )
        return row, render.shift_text(row)
    if args.subcommand == "cancel-signup":
        row = volunteers.cancel_signup(
            store,
            actor,
            args.ref,
            volunteer_ref=args.volunteer,
            on=args.on or None,
        )
        return row, render.shift_text(row)
    if args.subcommand == "attendance":
        row = volunteers.record_attendance(
            store,
            actor,
            args.ref,
            volunteer_ref=args.volunteer,
            outcome=args.outcome,
            actual_minutes=args.minutes,
            on=args.on or None,
        )
        return row, render.shift_text(row)
    row = volunteers.cancel_shift(
        store, actor, args.ref, reason=args.reason, on=args.on or None
    )
    return row, render.shift_text(row)
