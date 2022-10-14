"""CLI handlers for the external firing service."""

from __future__ import annotations

import argparse
from typing import Any

from . import external_firing, render
from .store import Store
from .values import parse_money

Result = tuple[Any, str]


def _food_safe(args: argparse.Namespace) -> bool | None:
    if getattr(args, "food_safe", False):
        return True
    if getattr(args, "not_food_safe", False):
        return False
    return None


def external_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add":
        job = external_firing.add_job(
            store,
            actor,
            code=args.code,
            member_ref=args.member,
            customer_name=args.customer,
            contact=args.contact,
            firing_type=args.type,
            target_cone=args.cone,
            clay_name=args.clay,
            clay_cone_min=args.clay_cone_min,
            clay_cone_max=args.clay_cone_max,
            glaze_name=args.glaze,
            glaze_food_safe=_food_safe(args),
            food_ware=args.food_ware,
            dryness=args.dryness,
            piece_count=args.pieces,
            total_weight_grams=args.weight_grams,
            footprint_mm2=args.footprint_mm2,
            max_height_mm=args.height_mm,
            max_diameter_mm=args.diameter_mm,
            rush=args.rush,
            received_on=args.on or None,
            notes=args.notes,
        )
        return job, render.external_text(job)
    if args.subcommand == "show":
        job = external_firing.get_job(store, args.ref, on=args.on or None)
        return job, render.external_text(job)
    if args.subcommand == "list":
        rows = external_firing.list_jobs(
            store, status=args.status, firing_type=args.type
        )
        return rows, render.listing(
            [render.external_line(row) for row in rows], "no external firing jobs"
        )
    if args.subcommand == "queue":
        job = external_firing.queue_job(store, actor, args.ref, on=args.on or None)
        return job, render.external_line(job)
    if args.subcommand == "hold":
        job = external_firing.hold_job(
            store, actor, args.ref, note=args.note, on=args.on or None
        )
        return job, render.external_line(job)
    if args.subcommand == "release":
        job = external_firing.release_job(
            store,
            actor,
            args.ref,
            clay_cone_min=args.clay_cone_min,
            clay_cone_max=args.clay_cone_max,
            dryness=args.dryness,
            glaze_food_safe=_food_safe(args),
            on=args.on or None,
        )
        return job, render.external_text(job)
    if args.subcommand == "refuse":
        job = external_firing.refuse_job(
            store, actor, args.ref, note=args.note, on=args.on or None
        )
        return job, render.external_line(job)
    if args.subcommand == "assign-load":
        job = external_firing.assign_load(
            store,
            actor,
            args.ref,
            load_ref=args.load,
            shelf_no=args.shelf,
            on=args.on or None,
        )
        return job, render.external_line(job)
    if args.subcommand == "standalone":
        job = external_firing.assign_standalone(
            store, actor, args.ref, kiln_ref=args.kiln, on=args.on or None
        )
        return job, render.external_line(job)
    if args.subcommand == "fired":
        job = external_firing.mark_fired(
            store, actor, args.ref, firing_ref=args.firing, on=args.on or None
        )
        return job, render.external_line(job)
    if args.subcommand == "ready":
        job = external_firing.mark_ready(store, actor, args.ref, on=args.on or None)
        return job, render.external_line(job)
    if args.subcommand == "damage":
        job = external_firing.record_damage(
            store,
            actor,
            args.ref,
            kind=args.kind,
            pieces_affected=args.pieces,
            compensation_cents=(
                parse_money(args.compensation) if args.compensation else 0
            ),
            note=args.note,
            on=args.on or None,
        )
        return job, render.external_text(job)
    if args.subcommand == "invoice":
        invoice = external_firing.invoice_job(
            store, actor, args.ref, on=args.on or None
        )
        return invoice, render.invoice_text(invoice)
    if args.subcommand == "pay":
        job = external_firing.record_payment(
            store,
            actor,
            args.ref,
            amount_cents=parse_money(args.amount),
            on=args.on or None,
        )
        return job, render.external_line(job)
    if args.subcommand == "collect":
        job = external_firing.collect_job(store, actor, args.ref, on=args.on or None)
        return job, render.external_line(job)
    if args.subcommand == "queue-report":
        rows = external_firing.queue_report(store, on=args.on or None)
        return rows, render.listing(
            [render.external_queue_line(row) for row in rows], "queue is empty"
        )
    if args.subcommand == "overdue":
        rows = external_firing.overdue_pickups(store, on=args.on or None)
        return rows, render.listing(
            [render.external_overdue_line(row) for row in rows],
            "no overdue pickups",
        )
    summary = external_firing.revenue_summary(store, on=args.on or None)
    return summary, render.external_summary_text(summary)
