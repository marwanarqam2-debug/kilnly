"""CLI handlers for glaze blend experiments."""

from __future__ import annotations

import argparse
from typing import Any

from . import blends, render
from .store import Store

Result = tuple[Any, str]


def blend_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add":
        row = blends.add_experiment(
            store,
            actor,
            code=args.code,
            name=args.name,
            kind=args.kind,
            clay_ref=args.clay,
            cone=args.cone,
            material_a=args.material_a,
            material_b=args.material_b,
            material_c=args.material_c,
            base_glaze_ref=args.base_glaze,
            from_pct=args.from_pct or 0,
            to_pct=args.to_pct or 0,
            steps=args.steps,
            divisions=args.divisions,
            batch_grams=args.batch_grams,
        )
        return row, render.blend_experiment_text(row)
    if args.subcommand == "show":
        row = blends.get_experiment(store, args.ref)
        return row, render.blend_experiment_text(row)
    if args.subcommand == "list":
        rows = blends.list_experiments(store, status=args.status, kind=args.kind)
        return rows, render.listing(
            [render.blend_experiment_line(row) for row in rows],
            "no blend experiments",
        )
    if args.subcommand == "mix":
        row = blends.mark_mixed(store, actor, args.ref)
        return row, render.blend_experiment_line(row)
    if args.subcommand == "fire":
        row = blends.mark_fired(store, actor, args.ref, on=args.on or None)
        return row, render.blend_experiment_line(row)
    if args.subcommand == "abandon":
        row = blends.abandon(store, actor, args.ref)
        return row, render.blend_experiment_line(row)
    if args.subcommand == "assess":
        row = blends.assess_point(
            store,
            actor,
            args.ref,
            label=args.label,
            rating=args.rating,
            surface=args.surface,
            colour_note=args.colour_note,
            defects=args.defects,
            on=args.on or None,
        )
        return row, render.blend_experiment_text(row)
    if args.subcommand == "promote":
        row = blends.promote_point(
            store,
            actor,
            args.ref,
            label=args.label,
            glaze_code=args.glaze_code,
            glaze_name=args.glaze_name,
        )
        return row, render.blend_promoted_text(row)
    if args.subcommand == "report":
        result = blends.experiment_report(store, args.ref)
        return result, render.blend_report_text(result)
    summary = blends.blend_summary(store)
    return summary, render.blend_summary_text(summary)
