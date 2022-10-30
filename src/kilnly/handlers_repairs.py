"""CLI handlers for ware repair and restoration."""

from __future__ import annotations

import argparse
from typing import Any

from . import render, repairs
from .store import Store
from .values import parse_money

Result = tuple[Any, str]


def repair_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add":
        job = repairs.add_job(
            store,
            actor,
            code=args.code,
            member_ref=args.member,
            customer_name=args.customer,
            contact=args.contact,
            piece_ref=args.piece,
            description=args.description,
            damage_type=args.damage,
            severity=args.severity,
            food_ware=args.food_ware,
            clay_cone_max=args.clay_cone_max,
            assessed_on=args.on or None,
            notes=args.notes,
        )
        return job, render.repair_text(job)
    if args.subcommand == "show":
        job = repairs.get_job(store, args.ref, on=args.on or None)
        return job, render.repair_text(job)
    if args.subcommand == "list":
        rows = repairs.list_jobs(store, status=args.status, method=args.method)
        return rows, render.listing(
            [render.repair_line(row) for row in rows], "no repair jobs"
        )
    if args.subcommand == "quote":
        job = repairs.quote_job(
            store, actor, args.ref, method=args.method, on=args.on or None
        )
        return job, render.repair_text(job)
    if args.subcommand == "approve":
        job = repairs.approve_job(
            store,
            actor,
            args.ref,
            food_waiver=args.food_waiver,
            on=args.on or None,
        )
        return job, render.repair_line(job)
    if args.subcommand == "decline":
        job = repairs.decline_job(
            store, actor, args.ref, note=args.note, on=args.on or None
        )
        return job, render.repair_line(job)
    if args.subcommand == "pay":
        job = repairs.record_payment(
            store,
            actor,
            args.ref,
            amount_cents=parse_money(args.amount),
            on=args.on or None,
        )
        return job, render.repair_line(job)
    if args.subcommand == "start":
        job = repairs.start_repair(store, actor, args.ref, on=args.on or None)
        return job, render.repair_line(job)
    if args.subcommand == "material":
        job = repairs.add_material(
            store,
            actor,
            args.ref,
            material=args.material,
            grams=args.grams,
            cost_cents=parse_money(args.cost) if args.cost else 0,
            billable=args.billable,
            on=args.on or None,
        )
        return job, render.repair_text(job)
    if args.subcommand == "cure":
        job = repairs.begin_curing(store, actor, args.ref, on=args.on or None)
        return job, render.repair_line(job)
    if args.subcommand == "qc":
        job = repairs.quality_check(
            store,
            actor,
            args.ref,
            passed=args.passed,
            note=args.note,
            on=args.on or None,
        )
        return job, render.repair_line(job)
    if args.subcommand == "collect":
        job = repairs.collect_job(store, actor, args.ref, on=args.on or None)
        return job, render.repair_line(job)
    if args.subcommand == "abandon":
        job = repairs.abandon_job(store, actor, args.ref, on=args.on or None)
        return job, render.repair_line(job)
    if args.subcommand == "warranty":
        job = repairs.warranty_claim(
            store, actor, args.ref, note=args.note, on=args.on or None
        )
        return job, render.repair_line(job)
    if args.subcommand == "queue":
        rows = repairs.queue_report(store, on=args.on or None)
        return rows, render.listing(
            [render.repair_queue_line(row) for row in rows], "workshop queue empty"
        )
    if args.subcommand == "overdue":
        rows = repairs.overdue_report(store, on=args.on or None)
        return rows, render.listing(
            [render.repair_queue_line(row) for row in rows], "no overdue repairs"
        )
    if args.subcommand == "warranty-report":
        rows = repairs.warranty_report(store, on=args.on or None)
        return rows, render.listing(
            [render.repair_warranty_line(row) for row in rows],
            "no repairs under warranty",
        )
    summary = repairs.repair_summary(store, on=args.on or None)
    return summary, render.repair_summary_text(summary)
