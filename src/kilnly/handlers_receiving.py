"""CLI handlers for deliveries, lots and stocktake sessions."""

from __future__ import annotations

import argparse
from typing import Any

from . import receiving, render
from .store import Store
from .values import parse_money

Result = tuple[Any, str]


def delivery_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add":
        delivery = receiving.add_delivery(
            store,
            actor,
            code=args.code,
            supplier=args.supplier,
            reference=args.reference,
            expected_on=args.expected or None,
            notes=args.notes,
        )
        return delivery, render.delivery_line(delivery)
    if args.subcommand == "add-line":
        delivery = receiving.add_delivery_line(
            store,
            actor,
            args.ref,
            material_ref=args.material,
            lot_code=args.lot,
            grams=args.grams,
            damaged_grams=args.damaged,
            unit_cost_cents_per_kg=(
                parse_money(args.cost_per_kg) if args.cost_per_kg else 0
            ),
            expires_on=args.expires or None,
        )
        return delivery, render.delivery_text(delivery)
    if args.subcommand == "show":
        delivery = receiving.get_delivery(store, args.ref)
        return delivery, render.delivery_text(delivery)
    if args.subcommand == "list":
        rows = receiving.list_deliveries(
            store, status=args.status, supplier=args.supplier
        )
        return rows, render.listing(
            [render.delivery_line(row) for row in rows], "no deliveries"
        )
    if args.subcommand == "receive":
        delivery = receiving.receive_delivery(
            store, actor, args.ref, on=args.on or None
        )
        return delivery, render.delivery_text(delivery)
    if args.subcommand == "summary":
        summary = receiving.receiving_summary(store, on=args.on or None)
        return summary, render.receiving_summary_text(summary)
    delivery = receiving.reject_delivery(store, actor, args.ref, note=args.note)
    return delivery, render.delivery_line(delivery)


def lot_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "list":
        rows = receiving.list_lots(
            store, material_ref=args.material, state=args.state, on=args.on or None
        )
        return rows, render.listing(
            [render.lot_line(row) for row in rows], "no material lots"
        )
    if args.subcommand == "expiring":
        rows = receiving.expiring_lots(
            store, on=args.on or None, within_days=args.within
        )
        return rows, render.listing(
            [render.lot_line(row) for row in rows], "no lots expiring soon"
        )
    lot = receiving.write_off_lot(
        store, actor, args.lot_id, note=args.note, on=args.on or None
    )
    return lot, render.lot_line(lot)


def stocktake_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "start":
        session = receiving.start_stocktake(
            store, actor, code=args.code, on=args.on or None, notes=args.notes
        )
        return session, render.stocktake_line(session)
    if args.subcommand == "count":
        session = receiving.count_stocktake(
            store,
            actor,
            args.ref,
            material_ref=args.material,
            counted_grams=args.counted,
            reason=args.reason,
            on=args.on or None,
        )
        return session, render.stocktake_text(session)
    if args.subcommand == "show":
        session = receiving.get_stocktake(store, args.ref)
        return session, render.stocktake_text(session)
    if args.subcommand == "list":
        rows = receiving.list_stocktakes(store, status=args.status)
        return rows, render.listing(
            [render.stocktake_line(row) for row in rows], "no stocktakes"
        )
    if args.subcommand == "close":
        session = receiving.close_stocktake(store, actor, args.ref, on=args.on or None)
        return session, render.stocktake_text(session)
    session = receiving.cancel_stocktake(store, actor, args.ref, note=args.note)
    return session, render.stocktake_line(session)
