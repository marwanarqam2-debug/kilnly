"""CLI handlers for kilns and firing schedules."""

from __future__ import annotations

import argparse
from typing import Any

from . import kilns, render, schedules
from .store import Store

Result = tuple[Any, str]


def kiln_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add":
        kiln = kilns.add_kiln(
            store,
            actor,
            code=args.code,
            name=args.name,
            fuel=args.fuel,
            capacity_litres=args.capacity,
            max_cone=args.max_cone,
            shelf_count=args.shelves,
            shelf_diameter_mm=args.shelf_diameter,
            chamber_height_mm=args.chamber_height,
            power_watts=args.power_watts,
            installed_on=args.installed or None,
            service_interval_days=args.service_interval,
        )
        return kiln, render.kiln_line(kiln)
    if args.subcommand == "show":
        kiln = kilns.get_kiln(store, args.ref)
        return kiln, render.kiln_line(kiln)
    if args.subcommand == "list":
        rows = kilns.list_kilns(store, status=args.status, fuel=args.fuel)
        return rows, render.listing([render.kiln_line(row) for row in rows], "no kilns")
    if args.subcommand == "service":
        kiln = kilns.record_service(store, actor, args.ref, on=args.on or None)
        return kiln, render.kiln_line(kiln)
    if args.subcommand == "service-due":
        rows = kilns.service_due(store, on=args.on or None)
        return rows, render.listing(
            [render.service_due_line(row) for row in rows],
            "no kilns due for service",
        )
    kiln = kilns.change_status(store, actor, args.ref, args.subcommand)
    return kiln, render.kiln_line(kiln)


def schedule_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add":
        schedule = schedules.add_schedule(
            store,
            actor,
            code=args.code,
            name=args.name,
            target_cone=args.cone,
            kind=args.kind,
        )
        return schedule, render.schedule_text(schedule)
    if args.subcommand == "add-segment":
        schedule = schedules.add_segment(
            store,
            actor,
            args.ref,
            ramp_c_per_hour=args.ramp,
            target_c=args.target,
            hold_minutes=args.hold,
        )
        return schedule, render.schedule_text(schedule)
    if args.subcommand == "remove-segment":
        schedule = schedules.remove_last_segment(store, actor, args.ref)
        return schedule, render.schedule_text(schedule)
    if args.subcommand == "activate":
        schedule = schedules.activate_schedule(store, actor, args.ref)
        return schedule, render.schedule_text(schedule)
    if args.subcommand == "retire":
        schedule = schedules.retire_schedule(store, actor, args.ref)
        return schedule, render.schedule_text(schedule)
    if args.subcommand == "show":
        schedule = schedules.get_schedule(store, args.ref)
        return schedule, render.schedule_text(schedule)
    if args.subcommand == "list":
        rows = schedules.list_schedules(store, status=args.status, kind=args.kind)
        return rows, render.listing(
            [render.schedule_line(row) for row in rows], "no schedules"
        )
    estimate = schedules.energy_estimate(
        store, args.ref, args.kiln, rate_cents_per_kwh=args.rate
    )
    return estimate, render.energy_text(estimate)
