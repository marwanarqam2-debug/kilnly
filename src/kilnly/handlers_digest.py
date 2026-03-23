"""CLI handlers for the studio digest and data operations."""

from __future__ import annotations

import argparse
from typing import Any

from . import dataops, digest, render
from .errors import KilnlyError
from .store import Store

Result = tuple[Any, str]


def digest_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    report = digest.studio_digest(
        store,
        since=args.since or None,
        until=args.until or None,
        on=args.on or None,
    )
    return report, render.digest_text(report)


def data_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "export":
        result = dataops.export_json(store, actor, args.path)
        return result, render.data_result_line("exported", result)
    if args.subcommand == "backup":
        result = dataops.backup_database(store, actor, args.path)
        return result, render.data_result_line("backed up", result)
    verdict = dataops.verify_backup(args.path)
    if not verdict["ok"]:
        raise KilnlyError(
            f"backup {args.path} is not restorable:"
            f" {'; '.join(verdict['problems'])}"
        )
    return verdict, render.verify_line(verdict)


def valuation_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    report = digest.studio_valuation(store, on=args.on or None)
    return report, render.valuation_text(report)
