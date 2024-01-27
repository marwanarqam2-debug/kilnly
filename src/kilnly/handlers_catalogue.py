"""CLI handlers for photography and catalogue listings."""

from __future__ import annotations

import argparse
from typing import Any

from . import catalogue, render
from .store import Store

Result = tuple[Any, str]


def catalogue_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "shoot-add":
        row = catalogue.add_shoot(
            store,
            actor,
            code=args.code,
            on=args.on or None,
            photographer_ref=args.photographer,
            location=args.location,
        )
        return row, render.catalogue_shoot_line(row)
    if args.subcommand == "shoot-done":
        row = catalogue.complete_shoot(store, actor, args.ref)
        return row, render.catalogue_shoot_line(row)
    if args.subcommand == "shoot-cancel":
        row = catalogue.cancel_shoot(store, actor, args.ref)
        return row, render.catalogue_shoot_line(row)
    if args.subcommand == "photo-add":
        row = catalogue.add_photo(
            store,
            actor,
            code=args.code,
            piece_ref=args.piece,
            shot_type=args.shot_type,
            filename=args.filename,
            width_px=args.width_px,
            height_px=args.height_px,
            shoot_ref=args.shoot,
            alt_text=args.alt_text,
            colour_checked=args.colour_checked,
        )
        return row, render.catalogue_photo_line(row)
    if args.subcommand == "photo-reject":
        row = catalogue.reject_photo(store, actor, args.ref)
        return row, render.catalogue_photo_line(row)
    if args.subcommand == "photo-list":
        rows = catalogue.list_photos(
            store, piece_ref=args.piece, shot_type=args.shot_type
        )
        return rows, render.listing(
            [render.catalogue_photo_line(row) for row in rows], "no photos"
        )
    if args.subcommand == "checklist":
        result = catalogue.photo_checklist(store, args.piece)
        return result, render.catalogue_checklist_text(result)
    if args.subcommand == "listing-add":
        row = catalogue.add_listing(
            store,
            actor,
            code=args.code,
            piece_ref=args.piece,
            channel=args.channel,
            title=args.title,
            description=args.description,
            price=args.price,
        )
        return row, render.catalogue_listing_line(row)
    if args.subcommand == "listing-show":
        row = catalogue.get_listing(store, args.ref)
        return row, render.catalogue_listing_text(row)
    if args.subcommand == "listing-list":
        rows = catalogue.list_listings(store, status=args.status, channel=args.channel)
        return rows, render.listing(
            [render.catalogue_listing_line(row) for row in rows],
            "no listings",
        )
    if args.subcommand == "publish":
        row = catalogue.publish_listing(store, actor, args.ref)
        return row, render.catalogue_listing_line(row)
    if args.subcommand == "pause":
        row = catalogue.pause_listing(store, actor, args.ref)
        return row, render.catalogue_listing_line(row)
    if args.subcommand == "withdraw":
        row = catalogue.withdraw_listing(store, actor, args.ref)
        return row, render.catalogue_listing_line(row)
    if args.subcommand == "mark-sold":
        row = catalogue.mark_listing_sold(store, actor, args.ref)
        return row, render.catalogue_listing_line(row)
    if args.subcommand == "price":
        row = catalogue.change_price(store, actor, args.ref, price=args.price)
        return row, render.catalogue_listing_line(row)
    if args.subcommand == "stale":
        rows = catalogue.stale_listings(store)
        return rows, render.listing(
            [render.catalogue_listing_line(row) for row in rows],
            "no stale listings",
        )
    if args.subcommand == "completeness":
        result = catalogue.completeness_report(store)
        return result, render.catalogue_completeness_text(result)
    summary = catalogue.catalogue_summary(store)
    return summary, render.catalogue_summary_text(summary)
