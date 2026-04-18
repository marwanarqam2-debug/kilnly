"""CLI handlers for member statements and the tax summary."""

from __future__ import annotations

import argparse
from typing import Any

from . import render, statements
from .store import Store

Result = tuple[Any, str]


def statement_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "member":
        statement = statements.member_statement(store, args.ref, year=args.year)
        return statement, render.member_statement_text(statement)
    summary = statements.tax_summary(store, year=args.year, quarter=args.quarter)
    return summary, render.tax_summary_text(summary)
