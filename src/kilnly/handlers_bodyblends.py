"""CLI handlers for clay body blends."""

from __future__ import annotations

import argparse
from typing import Any

from . import bodyblends, render
from .store import Store

Result = tuple[Any, str]


def bodyblend_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add":
        row = bodyblends.add_blend(
            store,
            actor,
            code=args.code,
            name=args.name,
            aging_days=args.aging_days,
            notes=args.notes,
        )
        return row, render.bodyblend_line(row)
    if args.subcommand == "show":
        row = bodyblends.get_blend(store, args.ref)
        return row, render.bodyblend_text(row)
    if args.subcommand == "list":
        rows = bodyblends.list_blends(store, status=args.status)
        return rows, render.listing(
            [render.bodyblend_line(row) for row in rows], "no clay blends"
        )
    if args.subcommand == "component-add":
        row = bodyblends.add_component(
            store, actor, args.ref, clay_ref=args.clay, pct=args.pct
        )
        return row, render.bodyblend_text(row)
    if args.subcommand == "component-remove":
        row = bodyblends.remove_component(store, actor, args.ref, clay_ref=args.clay)
        return row, render.bodyblend_text(row)
    if args.subcommand == "activate":
        row = bodyblends.activate_blend(store, actor, args.ref)
        return row, render.bodyblend_text(row)
    if args.subcommand == "retire":
        row = bodyblends.retire_blend(store, actor, args.ref)
        return row, render.bodyblend_line(row)
    if args.subcommand == "batch-add":
        row = bodyblends.add_batch(
            store,
            actor,
            code=args.code,
            blend_ref=args.blend,
            total_grams=args.total_grams,
        )
        return row, render.bodyblend_batch_text(row)
    if args.subcommand == "batch-show":
        row = bodyblends.get_batch(store, args.ref)
        return row, render.bodyblend_batch_text(row)
    if args.subcommand == "batch-list":
        rows = bodyblends.list_batches(store, status=args.status, blend_ref=args.blend)
        return rows, render.listing(
            [render.bodyblend_batch_line(row) for row in rows],
            "no blend batches",
        )
    if args.subcommand == "batch-mix":
        row = bodyblends.mix_batch(store, actor, args.ref, on=args.on or None)
        return row, render.bodyblend_batch_line(row)
    if args.subcommand == "batch-ready":
        row = bodyblends.ready_batch(store, actor, args.ref, on=args.on or None)
        return row, render.bodyblend_batch_line(row)
    if args.subcommand == "batch-discard":
        row = bodyblends.discard_batch(store, actor, args.ref)
        return row, render.bodyblend_batch_line(row)
    if args.subcommand == "draw":
        row = bodyblends.draw_clay(
            store,
            actor,
            args.ref,
            member_ref=args.member,
            grams=args.grams,
            purpose=args.purpose,
            on=args.on or None,
        )
        return row, render.bodyblend_batch_text(row)
    if args.subcommand == "plan":
        result = bodyblends.plan_size(store, args.ref, fired_mm=args.fired_mm)
        return result, render.bodyblend_plan_text(result)
    if args.subcommand == "compare":
        result = bodyblends.compare_blends(store, args.first, args.second)
        return result, render.bodyblend_compare_text(result)
    summary = bodyblends.blend_summary(store)
    return summary, render.bodyblend_summary_text(summary)
