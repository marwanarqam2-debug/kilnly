"""CLI handlers for classes and workshops."""

from __future__ import annotations

import argparse
from typing import Any

from . import classes, render
from .store import Store
from .values import parse_money

Result = tuple[Any, str]


def class_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add":
        row = classes.add_course(
            store,
            actor,
            code=args.code,
            title=args.title,
            instructor_ref=args.instructor,
            level=args.level,
            capacity=args.capacity,
            price_cents=parse_money(args.price) if args.price else 0,
            sessions_count=args.sessions,
            clay_included=args.clay_included,
            glaze_included=args.glaze_included,
            notes=args.notes,
        )
        return row, render.course_line(row)
    if args.subcommand == "show":
        row = classes.get_course(store, args.ref)
        return row, render.course_text(row)
    if args.subcommand == "list":
        rows = classes.list_courses(store, status=args.status, level=args.level)
        return rows, render.listing(
            [render.course_line(row) for row in rows], "no courses"
        )
    if args.subcommand == "session-add":
        row = classes.schedule_session(
            store,
            actor,
            args.ref,
            on=args.on,
            start=args.start,
            end=args.end,
            room=args.room,
        )
        return row, render.course_text(row)
    if args.subcommand == "session-cancel":
        row = classes.cancel_session(
            store, actor, args.ref, session_no=args.session, note=args.note
        )
        return row, render.course_text(row)
    if args.subcommand == "enroll":
        row = classes.enroll(
            store,
            actor,
            args.ref,
            member_ref=args.member,
            waiver_note=args.waiver,
            on=args.on or None,
        )
        return row, render.course_text(row)
    if args.subcommand == "enrollment-cancel":
        row = classes.cancel_enrollment(
            store,
            actor,
            args.ref,
            member_ref=args.member,
            on=args.on or None,
            note=args.note,
        )
        return row, render.course_text(row)
    if args.subcommand == "attendance":
        row = classes.mark_attendance(
            store,
            actor,
            args.ref,
            session_no=args.session,
            member_ref=args.member,
            mark=args.mark,
            on=args.on or None,
        )
        return row, render.course_text(row)
    if args.subcommand == "complete":
        row = classes.complete_course(store, actor, args.ref, on=args.on or None)
        return row, render.course_text(row)
    if args.subcommand == "cancel":
        row = classes.cancel_course(
            store, actor, args.ref, on=args.on or None, note=args.note
        )
        return row, render.course_text(row)
    if args.subcommand == "roster":
        row = classes.roster(store, args.ref)
        return row, render.course_text(row)
    if args.subcommand == "fill":
        rows = classes.fill_report(store)
        return rows, render.listing(
            [render.course_fill_line(row) for row in rows], "no courses"
        )
    if args.subcommand == "instructor":
        rows = classes.instructor_schedule(store, args.ref, on=args.on or None)
        return rows, render.listing(
            [render.instructor_session_line(row) for row in rows],
            "no upcoming sessions",
        )
    if args.subcommand == "revenue":
        rows = classes.revenue_summary(store)
        return rows, render.listing(
            [render.course_revenue_line(row) for row in rows], "no courses"
        )
    summary = classes.classes_summary(store)
    return summary, render.classes_summary_text(summary)
