"""CLI handlers for member retention and lifetime value."""

from __future__ import annotations

import argparse
from typing import Any

from . import render, retention
from .store import Store

Result = tuple[Any, str]


def retention_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    report = retention.retention_report(
        store,
        on=args.on or None,
        inactive_days=args.inactive_days,
    )
    return report, render.retention_report_text(report)
