"""CLI handlers for the kiln capacity planner."""

from __future__ import annotations

import argparse
from typing import Any

from . import planner, render
from .store import Store

Result = tuple[Any, str]


def planner_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    plan = planner.capacity_plan(
        store,
        weeks=args.weeks,
        on=args.on or None,
        kiln_down=args.kiln_down,
        extra_shift=args.extra_shift,
        turnaround_days=args.turnaround_days,
    )
    return plan, render.planner_capacity_text(plan)
