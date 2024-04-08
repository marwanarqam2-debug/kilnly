"""CLI handlers for thermocouple calibration."""

from __future__ import annotations

import argparse
from typing import Any

from . import calibration, render
from .store import Store

Result = tuple[Any, str]


def calibration_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add":
        row = calibration.add_sensor(
            store,
            actor,
            code=args.code,
            kiln_ref=args.kiln,
            zone=args.zone,
            sensor_type=args.sensor_type,
            installed_on=args.installed_on,
            interval_days=args.interval_days,
            note=args.note,
        )
        return row, render.sensor_line(row)
    if args.subcommand == "calibrate":
        row = calibration.calibrate(
            store,
            actor,
            args.code,
            method=args.method,
            reference_c=args.reference_c,
            reading_c=args.reading_c,
            on=args.on,
            note=args.note,
        )
        return row, render.calibration_line(row)
    if args.subcommand == "correct":
        result = calibration.correct_reading(store, args.code, raw_c=args.raw_c)
        return result, render.corrected_reading_text(result)
    if args.subcommand == "retire":
        row = calibration.retire_sensor(store, actor, args.code, on=args.on)
        return row, render.sensor_line(row)
    if args.subcommand == "show":
        row = calibration.get_sensor(store, args.code)
        return row, render.sensor_line(row)
    if args.subcommand == "list":
        rows = calibration.list_sensors(store, status=args.status, kiln_ref=args.kiln)
        return rows, render.listing(
            [render.sensor_line(row) for row in rows], "no thermocouples"
        )
    if args.subcommand == "history":
        rows = calibration.list_calibrations(store, args.code)
        return rows, render.listing(
            [render.calibration_line(row) for row in rows], "no calibrations"
        )
    if args.subcommand == "due":
        rows = calibration.calibration_due(store, on=args.on)
        return rows, render.listing(
            [render.sensor_due_line(row) for row in rows],
            "no calibration attention needed",
        )
    if args.subcommand == "drift":
        report = calibration.drift_report(store)
        return report, render.drift_report_text(report)
    summary = calibration.calibration_summary(store, on=args.on)
    return summary, render.calibration_summary_text(summary)
