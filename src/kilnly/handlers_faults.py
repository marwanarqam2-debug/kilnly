"""CLI handlers for firing fault root-cause analysis."""

from __future__ import annotations

import argparse
from typing import Any

from . import faults, render
from .store import Store

Result = tuple[Any, str]


def faults_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    report = faults.fault_report(
        store,
        since=args.since or None,
        until=args.until or None,
        min_sample=args.min_sample,
    )
    return report, render.fault_report_text(report)
