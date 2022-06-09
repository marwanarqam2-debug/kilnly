"""CLI handlers for glaze test tiles."""

from __future__ import annotations

import argparse
from typing import Any

from . import render, tiles
from .errors import ValidationError
from .store import Store

Result = tuple[Any, str]


def _parse_defects(values: list[str]) -> list[tuple[str, str]]:
    parsed: list[tuple[str, str]] = []
    for value in values:
        kind, _, severity = value.partition(":")
        if not kind:
            raise ValidationError(f"defect must be kind[:severity]: {value!r}")
        parsed.append((kind, severity or "minor"))
    return parsed


def tile_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add":
        tile = tiles.add_tile(
            store,
            actor,
            code=args.code,
            glaze_ref=args.glaze,
            clay_ref=args.clay,
            piece_ref=args.piece,
            coats=args.coats,
            application=args.method,
            target_cone=args.cone,
            atmosphere=args.atmosphere,
            on=args.on or None,
            notes=args.notes,
        )
        return tile, render.tile_line(tile)
    if args.subcommand == "show":
        tile = tiles.get_tile(store, args.ref)
        return tile, render.tile_line(tile)
    if args.subcommand == "list":
        rows = tiles.list_tiles(
            store, status=args.status, glaze_ref=args.glaze, clay_ref=args.clay
        )
        return rows, render.listing(
            [render.tile_line(row) for row in rows], "no test tiles"
        )
    if args.subcommand == "bisque":
        tile = tiles.bisque_tile(store, actor, args.ref, on=args.on or None)
        return tile, render.tile_line(tile)
    if args.subcommand == "glaze":
        tile = tiles.glaze_tile(
            store,
            actor,
            args.ref,
            coats=args.coats,
            application=args.method,
            on=args.on or None,
        )
        return tile, render.tile_line(tile)
    if args.subcommand == "fire":
        tile = tiles.fire_tile(
            store,
            actor,
            args.ref,
            firing_ref=args.firing,
            atmosphere=args.atmosphere,
            on=args.on or None,
        )
        return tile, render.tile_line(tile)
    if args.subcommand == "assess":
        tile = tiles.assess_tile(
            store,
            actor,
            args.ref,
            rating=args.rating,
            colour=args.colour,
            surface=args.surface,
            food_safety=args.food_safety,
            defects=_parse_defects(args.defect),
            on=args.on or None,
            notes=args.notes,
        )
        return tile, render.tile_line(tile)
    if args.subcommand == "discard":
        tile = tiles.discard_tile(
            store, actor, args.ref, note=args.note, on=args.on or None
        )
        return tile, render.tile_line(tile)
    if args.subcommand == "compare":
        comparison = tiles.compare_tiles(store, args.glaze)
        return comparison, render.tile_compare_text(comparison)
    if args.subcommand == "best":
        best = tiles.best_tile(store, args.glaze, clay_ref=args.clay)
        if best is None:
            return None, f"no passing tile for {args.glaze} yet"
        return best, render.tile_line(best)
    if args.subcommand == "untested":
        rows = tiles.untested_glazes(store)
        return rows, render.listing(
            [render.untested_line(row) for row in rows],
            "every glaze has a passing tile",
        )
    if args.subcommand == "defects":
        rows = tiles.defect_rates(store, glaze_ref=args.glaze)
        return rows, render.listing(
            [render.defect_rate_line(row) for row in rows], "no defects recorded"
        )
    approval = tiles.glaze_approval(store, args.ref)
    return approval, render.approval_text(approval)
