"""CLI handlers for kiln lining inspections and relining projects."""

from __future__ import annotations

import argparse
from typing import Any

from . import relining, render
from .store import Store
from .values import parse_money

Result = tuple[Any, str]


def relining_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "inspect":
        row = relining.record_inspection(
            store,
            actor,
            code=args.code,
            kiln_ref=args.kiln,
            on=args.on,
            bricks_checked=args.bricks_checked,
            cracked=args.cracked,
            spalled=args.spalled,
            mortar_loss=args.mortar_loss,
            inspector_ref=args.inspector,
            note=args.note,
        )
        return row, render.lining_inspection_line(row)
    if args.subcommand == "inspection-list":
        rows = relining.list_inspections(
            store, kiln_ref=args.kiln, verdict=args.verdict
        )
        return rows, render.listing(
            [render.lining_inspection_line(row) for row in rows],
            "no lining inspections",
        )
    if args.subcommand == "due":
        rows = relining.inspection_due(store, on=args.on or None)
        return rows, render.lining_due_text(rows)
    if args.subcommand == "project-add":
        row = relining.add_project(
            store,
            actor,
            code=args.code,
            kiln_ref=args.kiln,
            scope=args.scope,
            planned_on=args.planned_on,
            bricks_planned=args.bricks_planned,
            budget_cents=parse_money(args.budget, "budget") if args.budget else 0,
            labour_rate_cents_per_hour=(
                parse_money(args.labour_rate, "labour rate") if args.labour_rate else 0
            ),
            justification=args.justification,
        )
        return row, render.relining_project_line(row)
    if args.subcommand == "project-list":
        rows = relining.list_projects(store, kiln_ref=args.kiln, status=args.status)
        return rows, render.listing(
            [render.relining_project_line(row) for row in rows],
            "no relining projects",
        )
    if args.subcommand == "project-show":
        row = relining.get_project(store, args.ref)
        return row, render.relining_project_text(row)
    if args.subcommand == "start":
        row = relining.start_project(store, actor, args.ref, on=args.on)
        return row, render.relining_project_line(row)
    if args.subcommand == "work":
        row = relining.record_work(
            store,
            actor,
            args.ref,
            on=args.on,
            bricks_laid=args.bricks_laid,
            mortar_kg=args.mortar_kg,
            labour_minutes=args.labour_minutes,
            material_cost_cents=(
                parse_money(args.material_cost, "material cost")
                if args.material_cost
                else 0
            ),
            note=args.note,
        )
        return row, render.relining_project_line(row)
    if args.subcommand == "cure":
        row = relining.begin_curing(store, actor, args.ref, on=args.on)
        return row, render.relining_project_line(row)
    if args.subcommand == "cure-fire":
        row = relining.cure_fire(
            store,
            actor,
            args.ref,
            on=args.on,
            cone=args.cone,
            passed=args.passed,
            note=args.note,
        )
        return row, render.relining_project_line(row)
    if args.subcommand == "complete":
        row = relining.complete_project(store, actor, args.ref, on=args.on)
        return row, render.relining_project_text(row)
    if args.subcommand == "cancel":
        row = relining.cancel_project(
            store, actor, args.ref, on=args.on, reason=args.reason
        )
        return row, render.relining_project_line(row)
    summary = relining.relining_summary(store, on=args.on or None)
    return summary, render.relining_summary_text(summary)
