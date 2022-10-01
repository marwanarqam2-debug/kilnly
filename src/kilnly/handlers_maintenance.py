"""CLI handlers for maintenance, safety checks and chemicals."""

from __future__ import annotations

import argparse
from typing import Any

from . import maintenance, render, safety
from .store import Store
from .values import parse_money

Result = tuple[Any, str]


def maintenance_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add":
        task = maintenance.add_task(
            store,
            actor,
            code=args.code,
            title=args.title,
            target_kind=args.target_kind,
            target_ref=args.target,
            kind=args.kind,
            due_on=args.due or None,
            interval_days=args.interval_days,
            downtime=args.downtime,
            notes=args.notes,
            on=args.on or None,
        )
        return task, render.task_line(task)
    if args.subcommand == "show":
        task = maintenance.get_task(store, args.ref)
        return task, render.task_line(task)
    if args.subcommand == "list":
        rows = maintenance.list_tasks(
            store,
            status=args.status,
            target_kind=args.target_kind,
            target_ref=args.target,
            kind=args.kind,
        )
        return rows, render.listing(
            [render.task_line(row) for row in rows], "no maintenance tasks"
        )
    if args.subcommand == "start":
        task = maintenance.start_task(store, actor, args.ref, on=args.on or None)
        return task, render.task_line(task)
    if args.subcommand == "complete":
        task = maintenance.complete_task(
            store,
            actor,
            args.ref,
            cost_cents=parse_money(args.cost) if args.cost else 0,
            on=args.on or None,
            notes=args.notes,
        )
        return task, render.task_line(task)
    if args.subcommand == "cancel":
        task = maintenance.cancel_task(store, actor, args.ref, note=args.note)
        return task, render.task_line(task)
    if args.subcommand == "overdue":
        rows = maintenance.overdue_tasks(
            store, on=args.on or None, within_days=args.within_days
        )
        return rows, render.listing(
            [render.overdue_task_line(row) for row in rows],
            "no overdue maintenance",
        )
    summary = maintenance.maintenance_summary(store)
    return summary, render.maintenance_summary_text(summary)


def safety_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "record":
        check = maintenance.record_safety_check(
            store,
            actor,
            area=args.area,
            kind=args.kind,
            result=args.result,
            on=args.on or None,
            notes=args.notes,
        )
        return check, render.safety_line(check)
    if args.subcommand == "list":
        rows = maintenance.list_safety_checks(
            store, area=args.area, kind=args.kind, result=args.result
        )
        return rows, render.listing(
            [render.safety_line(row) for row in rows], "no safety checks"
        )
    if args.subcommand == "compliance":
        rows = maintenance.safety_compliance(store, on=args.on or None)
        if not args.all:
            rows = [row for row in rows if row["overdue"]]
        return rows, render.listing(
            [render.compliance_line(row) for row in rows],
            "all safety checks compliant",
        )
    if args.subcommand == "summary":
        summary = maintenance.safety_summary(store, on=args.on or None)
        return summary, render.safety_summary_text(summary)
    if args.subcommand == "chemical-add":
        chemical = safety.add_chemical(
            store,
            actor,
            code=args.code,
            name=args.name,
            hazard=args.hazard,
            storage_area=args.area,
            material_ref=args.material,
            ppe=args.ppe,
            max_quantity_grams=args.max_grams,
            sds_filed_on=args.sds_filed or None,
            sds_expires_on=args.sds_expires or None,
            notes=args.notes,
        )
        return chemical, render.chemical_line(chemical)
    if args.subcommand == "chemical-show":
        chemical = safety.get_chemical(store, args.ref, on=args.on or None)
        return chemical, render.chemical_line(chemical)
    if args.subcommand == "chemical-list":
        rows = safety.list_chemicals(
            store,
            status=args.status,
            hazard=args.hazard,
            storage_area=args.area,
            on=args.on or None,
        )
        return rows, render.listing(
            [render.chemical_line(row) for row in rows], "no chemicals registered"
        )
    if args.subcommand in (
        "chemical-quarantine",
        "chemical-reactivate",
        "chemical-retire",
    ):
        action = {
            "chemical-quarantine": safety.quarantine_chemical,
            "chemical-reactivate": safety.reactivate_chemical,
            "chemical-retire": safety.retire_chemical,
        }[args.subcommand]
        chemical = action(store, actor, args.ref, note=args.note)
        return chemical, render.chemical_line(chemical)
    if args.subcommand == "chemical-sds":
        chemical = safety.renew_sds(
            store,
            actor,
            args.ref,
            filed_on=args.filed,
            expires_on=args.expires or None,
        )
        return chemical, render.chemical_line(chemical)
    if args.subcommand == "cleaning-record":
        row = safety.record_cleaning(
            store,
            actor,
            area=args.area,
            method=args.method,
            minutes=args.minutes,
            on=args.on or None,
            notes=args.notes,
        )
        return row, render.cleaning_line(row)
    if args.subcommand == "cleaning-list":
        rows = safety.list_cleaning(store, area=args.area, limit=args.limit)
        return rows, render.listing(
            [render.cleaning_line(row) for row in rows], "no cleaning logged"
        )
    if args.subcommand == "cleaning-status":
        rows = safety.cleaning_status(store, on=args.on or None)
        return rows, render.listing(
            [render.cleaning_status_line(row) for row in rows], "no areas"
        )
    if args.subcommand == "clearance":
        clearance = safety.ventilation_clearance(store, on=args.on or None)
        return clearance, render.clearance_text(clearance)
    report = safety.safety_attention(store, on=args.on or None)
    return report, render.safety_attention_text(report)
