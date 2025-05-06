"""CLI handlers for handbuilding forms."""

from __future__ import annotations

import argparse
from typing import Any

from . import forms, render
from .store import Store

Result = tuple[Any, str]


def forms_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add-form":
        row = forms.add_form(
            store,
            actor,
            code=args.code,
            name=args.name,
            kind=args.kind,
            material=args.material,
            diameter_mm=args.diameter_mm,
            depth_mm=args.depth_mm,
            service_interval_uses=args.service_interval_uses,
            acquired_on=args.on or None,
        )
        return row, render.forms_form_line(row)
    if args.subcommand == "session":
        row = forms.record_session(
            store,
            actor,
            args.code,
            member_ref=args.member,
            clay_name=args.clay_name,
            slab_thickness_mm=args.slab_thickness_mm,
            moisture_tenths=args.moisture_tenths,
            shrinkage_tenths=args.shrinkage_tenths,
            release_agent=args.release_agent,
            dwell_hours=args.dwell_hours,
            outcome=args.outcome,
            on=args.on,
            note=args.note,
        )
        return row, render.forms_session_line(row)
    if args.subcommand == "size":
        row = forms.finished_size(
            store, args.code, shrinkage_tenths=args.shrinkage_tenths
        )
        return row, render.forms_size_line(row)
    if args.subcommand == "service":
        row = forms.service_form(store, actor, args.code, on=args.on, note=args.note)
        return row, render.forms_form_line(row)
    if args.subcommand == "status":
        row = forms.set_form_status(store, actor, args.code, status=args.status)
        return row, render.forms_form_line(row)
    if args.subcommand == "show":
        row = forms.get_form(store, args.code)
        return row, render.forms_form_line(row)
    if args.subcommand == "sessions":
        rows = forms.list_sessions(store, args.code, outcome=args.outcome)
        return rows, render.listing(
            [render.forms_session_line(row) for row in rows], "no sessions"
        )
    if args.subcommand == "list":
        rows = forms.list_forms(store, status=args.status, kind=args.kind)
        return rows, render.listing(
            [render.forms_form_line(row) for row in rows], "no forms"
        )
    if args.subcommand == "attention":
        rows = forms.forms_attention(store, on=args.on)
        return rows, render.listing(
            [render.forms_attention_line(row) for row in rows],
            "no form attention needed",
        )
    if args.subcommand == "report":
        report = forms.forms_report(store)
        return report, render.forms_report_text(report)
    summary = forms.forms_summary(store, on=args.on)
    return summary, render.forms_summary_text(summary)
