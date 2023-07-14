"""CLI handlers for apprenticeship and mentorship."""

from __future__ import annotations

import argparse
from typing import Any

from . import mentorship, render
from .store import Store
from .values import parse_money

Result = tuple[Any, str]


def mentorship_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "start":
        row = mentorship.start_mentorship(
            store,
            actor,
            code=args.code,
            mentor_ref=args.mentor,
            apprentice_ref=args.apprentice,
            monthly_fee_cents=(parse_money(args.fee, "monthly fee") if args.fee else 0),
            planned_months=args.months,
            capacity=args.capacity,
            stipend=(float(args.stipend) if args.stipend else None),
            min_hours=args.min_hours,
            started_on=args.on or None,
            notes=args.notes,
        )
        return row, render.mentorship_text(row)
    if args.subcommand == "show":
        row = mentorship.get_mentorship(store, args.ref)
        return row, render.mentorship_text(row)
    if args.subcommand == "list":
        rows = mentorship.list_mentorships(
            store,
            status=args.status,
            mentor_ref=args.mentor,
            apprentice_ref=args.apprentice,
        )
        return rows, render.listing(
            [render.mentorship_line(row) for row in rows], "no mentorships"
        )
    if args.subcommand == "sign":
        row = mentorship.sign_milestone(
            store,
            actor,
            args.ref,
            milestone=args.milestone,
            mentor_ref=args.mentor,
            on=args.on or None,
            note=args.note,
        )
        return row, render.mentorship_text(row)
    if args.subcommand == "hours":
        row = mentorship.log_hours(
            store,
            actor,
            args.ref,
            minutes=args.minutes,
            on=args.on or None,
            note=args.note,
        )
        return row, render.mentorship_text(row)
    if args.subcommand == "review":
        row = mentorship.record_review(
            store,
            actor,
            args.ref,
            mentor_ref=args.mentor,
            note=args.note,
            on=args.on or None,
        )
        return row, render.mentorship_text(row)
    if args.subcommand == "close-period":
        row = mentorship.close_period(store, actor, args.ref, on=args.on or None)
        return row, render.mentorship_text(row)
    if args.subcommand == "pay-stipend":
        row = mentorship.pay_stipend(
            store,
            actor,
            args.ref,
            amount_cents=parse_money(args.amount, "stipend amount"),
            on=args.on or None,
        )
        return row, render.mentorship_text(row)
    if args.subcommand == "complete":
        row = mentorship.complete_mentorship(
            store, actor, args.ref, on=args.on or None, note=args.note
        )
        return row, render.mentorship_text(row)
    if args.subcommand == "exit":
        row = mentorship.exit_mentorship(
            store, actor, args.ref, reason=args.reason, on=args.on or None
        )
        return row, render.mentorship_text(row)
    if args.subcommand == "overdue-reviews":
        rows = mentorship.overdue_reviews(store, on=args.on or None)
        return rows, render.listing(
            [render.overdue_review_line(row) for row in rows],
            "no overdue reviews",
        )
    if args.subcommand == "mentor-load":
        rows = mentorship.mentor_load(store)
        return rows, render.listing(
            [render.mentor_load_line(row) for row in rows], "no mentors"
        )
    if args.subcommand == "progress":
        rows = mentorship.progress_report(store)
        return rows, render.listing(
            [render.mentorship_progress_line(row) for row in rows],
            "no active mentorships",
        )
    summary = mentorship.mentorship_summary(store, on=args.on or None)
    return summary, render.mentorship_summary_text(summary)
