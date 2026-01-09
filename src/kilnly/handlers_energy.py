"""CLI handlers for firing energy metering."""

from __future__ import annotations

import argparse
from typing import Any

from . import energy, render
from .store import Store
from .values import parse_money

Result = tuple[Any, str]


def energy_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "record":
        row = energy.record_energy(
            store,
            actor,
            code=args.code,
            firing_ref=args.firing,
            start_reading=args.start,
            end_reading=args.end,
            rate_cents_per_unit=parse_money(args.rate) if args.rate else 0,
            meter_replaced=args.meter_replaced,
            on=args.on or None,
            notes=args.notes,
        )
        return row, render.firing_energy_text(row)
    if args.subcommand == "show":
        row = energy.get_energy(store, args.ref)
        return row, render.firing_energy_text(row)
    if args.subcommand == "list":
        rows = energy.list_energy(
            store, status=args.status, kiln_ref=args.kiln, verdict=args.verdict
        )
        return rows, render.listing(
            [render.firing_energy_line(row) for row in rows], "no energy records"
        )
    if args.subcommand == "amend":
        row = energy.amend_energy(
            store,
            actor,
            args.ref,
            end_reading=args.end,
            note=args.note,
            on=args.on or None,
        )
        return row, render.firing_energy_line(row)
    if args.subcommand == "allocate":
        row = energy.allocate_energy(store, actor, args.ref)
        return row, render.firing_energy_text(row)
    if args.subcommand == "invoice":
        row = energy.invoice_energy(store, actor, args.ref, on=args.on or None)
        return row, render.firing_energy_line(row)
    if args.subcommand == "readings":
        rows = energy.meter_readings(store, args.kiln)
        return rows, render.listing(
            [render.meter_reading_line(row) for row in rows], "no meter readings"
        )
    if args.subcommand == "unmetered":
        rows = energy.unmetered_firings(store)
        return rows, render.listing(
            [render.firing_line(row) for row in rows],
            "every finished firing is metered",
        )
    if args.subcommand == "variance":
        rows = energy.variance_report(store)
        return rows, render.listing(
            [render.energy_variance_line(row) for row in rows],
            "no metered firings yet",
        )
    if args.subcommand == "members":
        rows = energy.member_energy_totals(store)
        return rows, render.listing(
            [render.energy_member_line(row) for row in rows],
            "no allocated energy costs",
        )
    if args.subcommand == "recovery":
        rows = energy.cost_recovery(store, kiln_ref=args.kiln)
        return rows, render.listing(
            [render.cost_recovery_line(row) for row in rows],
            "no metered firings yet",
        )
    summary = energy.energy_summary(store)
    return summary, render.energy_summary_text(summary)
