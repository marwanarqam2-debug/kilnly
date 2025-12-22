"""CLI handlers for glaze buckets."""

from __future__ import annotations

import argparse
from typing import Any

from . import buckets, render
from .store import Store

Result = tuple[Any, str]


def bucket_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add":
        bucket = buckets.add_bucket(
            store,
            actor,
            code=args.code,
            glaze_ref=args.glaze,
            capacity_ml=args.capacity_ml,
            volume_ml=args.volume_ml,
            target_sg=args.target_sg,
            sg=args.sg or None,
            sieve_interval_days=args.sieve_days,
            mixed_on=args.on or None,
            notes=args.notes,
        )
        return bucket, render.bucket_line(bucket)
    if args.subcommand == "show":
        bucket = buckets.get_bucket(store, args.ref, on=args.on or None)
        return bucket, render.bucket_text(bucket)
    if args.subcommand == "list":
        rows = buckets.list_buckets(
            store, status=args.status, glaze_ref=args.glaze, on=args.on or None
        )
        return rows, render.listing(
            [render.bucket_line(row) for row in rows], "no glaze buckets"
        )
    if args.subcommand == "sieve":
        bucket = buckets.sieve_bucket(
            store,
            actor,
            args.ref,
            sg=args.sg or None,
            on=args.on or None,
            note=args.note,
        )
        return bucket, render.bucket_line(bucket)
    if args.subcommand == "adjust":
        bucket = buckets.adjust_bucket(
            store,
            actor,
            args.ref,
            kind=args.kind,
            sg=args.sg,
            water_ml=args.water_ml,
            on=args.on or None,
            note=args.note,
        )
        return bucket, render.bucket_line(bucket)
    if args.subcommand == "top-up":
        bucket = buckets.top_up_bucket(
            store,
            actor,
            args.ref,
            volume_ml=args.volume_ml,
            sg=args.sg or None,
            on=args.on or None,
            note=args.note,
        )
        return bucket, render.bucket_line(bucket)
    if args.subcommand == "dip":
        bucket = buckets.dip_piece(
            store,
            actor,
            args.ref,
            piece_ref=args.piece,
            coats=args.coats,
            on=args.on or None,
            note=args.note,
        )
        return bucket, render.dip_line(bucket)
    if args.subcommand == "contaminate":
        bucket = buckets.contaminate_bucket(
            store, actor, args.ref, note=args.note, on=args.on or None
        )
        return bucket, render.bucket_line(bucket)
    if args.subcommand == "clear":
        bucket = buckets.clear_bucket(
            store, actor, args.ref, note=args.note, on=args.on or None
        )
        return bucket, render.bucket_line(bucket)
    if args.subcommand == "retire":
        bucket = buckets.retire_bucket(
            store, actor, args.ref, note=args.note, on=args.on or None
        )
        return bucket, render.bucket_line(bucket)
    if args.subcommand == "attention":
        rows = buckets.bucket_attention(store, on=args.on or None)
        return rows, render.listing(
            [render.bucket_attention_line(row) for row in rows],
            "no buckets need attention",
        )
    if args.subcommand == "forecast":
        rows = buckets.bucket_forecast(
            store, on=args.on or None, window_days=args.window_days
        )
        return rows, render.listing(
            [render.bucket_forecast_line(row) for row in rows],
            "no active buckets",
        )
    summary = buckets.bucket_summary(store, on=args.on or None)
    return summary, render.bucket_summary_text(summary)
