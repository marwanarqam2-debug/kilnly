"""CLI handler for the studio doctor."""

from __future__ import annotations

import argparse
from typing import Any

from . import doctor, render
from .errors import ConflictError
from .store import Store

Result = tuple[Any, str]


def doctor_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    report = doctor.run_doctor(store, on=args.on or None)
    if args.strict and not report["ok"]:
        failed = [
            check["name"]
            for check in report["checks"]
            if check["status"] == "fail" and check["severity"] == "error"
        ]
        raise ConflictError(
            f"doctor found {report['errors']} errors"
            f" ({', '.join(failed)}); run without --strict for detail"
        )
    return report, render.doctor_text(report)
