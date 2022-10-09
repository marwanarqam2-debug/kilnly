"""CLI handlers for materials stock."""

from __future__ import annotations

import argparse
from typing import Any

from . import materials, receiving, render
from .store import Store
from .values import parse_money

Result = tuple[Any, str]


def material_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add":
        material = materials.add_material(
            store,
            actor,
            code=args.code,
            name=args.name,
            kind=args.kind,
            hazard=args.hazard,
            supplier=args.supplier,
            reorder_grams=args.reorder,
            clay_ref=args.clay,
        )
        return material, render.material_line(material)
    if args.subcommand == "show":
        material = materials.get_material(store, args.ref)
        return material, render.material_line(material)
    if args.subcommand == "list":
        rows = materials.list_materials(
            store, kind=args.kind, status=args.status, hazard=args.hazard
        )
        return rows, render.listing(
            [render.material_line(row) for row in rows], "no materials"
        )
    if args.subcommand == "discontinue":
        material = materials.discontinue_material(store, actor, args.ref)
        return material, render.material_line(material)
    if args.subcommand in ("purchase", "consume", "waste", "adjust"):
        material = materials.move_stock(
            store,
            actor,
            args.ref,
            kind=args.subcommand,
            grams=args.grams,
            unit_cost_cents_per_kg=(
                parse_money(args.cost_per_kg) if args.cost_per_kg else 0
            ),
            reference=args.reference,
            note=args.note,
            on=args.on or None,
            safety_ack=args.safety_ack,
        )
        return material, render.material_line(material)
    if args.subcommand == "stocktake":
        material = materials.stocktake(
            store,
            actor,
            args.ref,
            counted_grams=args.counted,
            note=args.note,
            on=args.on or None,
        )
        return material, render.material_line(material)
    if args.subcommand == "movements":
        rows = materials.movements(store, args.ref, limit=args.limit)
        return rows, render.listing(
            [render.movement_line(row) for row in rows], "no movements"
        )
    if args.subcommand == "mix-glaze":
        batch = materials.consume_glaze_batch(
            store,
            actor,
            args.glaze,
            total_grams=args.grams,
            on=args.on or None,
            safety_ack=args.safety_ack,
        )
        return batch, render.glaze_batch_text(batch)
    if args.subcommand == "reorder":
        rows = receiving.reorder_with_lots(store, on=args.on or None)
        return rows, render.listing(
            [render.reorder_line(row) for row in rows], "nothing to reorder"
        )
    summary = materials.stock_summary(store)
    return summary, render.stock_summary_text(summary)
