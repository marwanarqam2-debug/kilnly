"""CLI handlers for glazes, recipes and compatibility checks."""

from __future__ import annotations

import argparse
from typing import Any

from . import glazes, render
from .store import Store

Result = tuple[Any, str]


def glaze_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add":
        glaze = glazes.add_glaze(
            store,
            actor,
            code=args.code,
            name=args.name,
            cone_min=args.cone_min,
            cone_max=args.cone_max,
            finish=args.finish,
            food_safe=args.food_safe,
            notes=args.notes,
        )
        return glaze, render.glaze_text(glaze)
    if args.subcommand == "add-ingredient":
        glaze = glazes.add_ingredient(
            store,
            actor,
            args.ref,
            material=args.material,
            pct=args.pct,
            role=args.role,
        )
        return glaze, render.glaze_text(glaze)
    if args.subcommand == "remove-ingredient":
        glaze = glazes.remove_ingredient(store, actor, args.ref, material=args.material)
        return glaze, render.glaze_text(glaze)
    if args.subcommand == "activate":
        glaze = glazes.activate_glaze(store, actor, args.ref)
        return glaze, render.glaze_text(glaze)
    if args.subcommand == "retire":
        glaze = glazes.retire_glaze(store, actor, args.ref)
        return glaze, render.glaze_text(glaze)
    if args.subcommand == "show":
        glaze = glazes.get_glaze(store, args.ref)
        return glaze, render.glaze_text(glaze)
    if args.subcommand == "list":
        rows = glazes.list_glazes(
            store,
            status=args.status,
            cone=args.cone,
            food_safe=args.food_safe,
        )
        return rows, render.listing(
            [render.glaze_line(row) for row in rows], "no glazes"
        )
    if args.subcommand == "scale":
        batch = glazes.scale_batch(store, args.ref, total_grams=args.grams)
        return batch, render.batch_text(batch)
    if args.subcommand == "check":
        verdict = glazes.check_against_clay(store, args.ref, args.clay)
        return verdict, render.verdict_text(verdict)
    verdict = glazes.check_layers(store, args.refs, cone=args.cone, food_ware=args.food)
    return verdict, render.verdict_text(verdict)
