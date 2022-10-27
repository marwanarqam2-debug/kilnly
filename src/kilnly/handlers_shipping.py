"""CLI handlers for packing and shipping."""

from __future__ import annotations

import argparse
from typing import Any

from . import render, shipping
from .store import Store
from .values import parse_money

Result = tuple[Any, str]


def shipment_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add":
        shipment = shipping.create_shipment(
            store,
            actor,
            code=args.code,
            member_ref=args.member,
            recipient=args.recipient,
            address=args.address,
            city=args.city,
            postcode=args.postcode,
            country=args.country,
            zone=args.zone,
            carrier=args.carrier,
            service=args.service,
            commission_ref=args.commission,
            created_on=args.on or None,
            notes=args.notes,
        )
        return shipment, render.shipment_line(shipment)
    if args.subcommand == "show":
        shipment = shipping.get_shipment(store, args.ref, on=args.on or None)
        return shipment, render.shipment_text(shipment)
    if args.subcommand == "list":
        rows = shipping.list_shipments(store, status=args.status, carrier=args.carrier)
        return rows, render.listing(
            [render.shipment_line(row) for row in rows], "no shipments"
        )
    if args.subcommand == "add-piece":
        shipment = shipping.add_piece(store, actor, args.ref, piece_ref=args.piece)
        return shipment, render.shipment_text(shipment)
    if args.subcommand == "remove-piece":
        shipment = shipping.remove_piece(store, actor, args.ref, piece_ref=args.piece)
        return shipment, render.shipment_text(shipment)
    if args.subcommand == "parcel":
        shipment = shipping.set_parcel(
            store,
            actor,
            args.ref,
            parcel_weight_grams=args.weight_grams,
            length_mm=args.length_mm,
            width_mm=args.width_mm,
            height_mm=args.height_mm,
            insured_value_cents=(parse_money(args.insured) if args.insured else 0),
        )
        return shipment, render.shipment_text(shipment)
    if args.subcommand == "check":
        shipment = shipping.check_packing(
            store, actor, args.ref, material=args.material, on=args.on or None
        )
        return shipment, render.shipment_text(shipment)
    if args.subcommand == "pack":
        shipment = shipping.mark_packed(store, actor, args.ref, on=args.on or None)
        return shipment, render.shipment_line(shipment)
    if args.subcommand == "label":
        shipment = shipping.label_shipment(
            store,
            actor,
            args.ref,
            tracking_code=args.tracking,
            on=args.on or None,
        )
        return shipment, render.shipment_line(shipment)
    if args.subcommand == "invoice":
        invoice = shipping.invoice_shipment(store, actor, args.ref)
        return invoice, render.invoice_text(invoice)
    if args.subcommand == "pay":
        shipment = shipping.record_payment(
            store,
            actor,
            args.ref,
            amount_cents=parse_money(args.amount),
            on=args.on or None,
        )
        return shipment, render.shipment_line(shipment)
    if args.subcommand == "dispatch":
        shipment = shipping.dispatch_shipment(
            store, actor, args.ref, on=args.on or None
        )
        return shipment, render.shipment_line(shipment)
    if args.subcommand == "tracking":
        shipment = shipping.add_tracking(
            store,
            actor,
            args.ref,
            location=args.location,
            note=args.note,
            on=args.on or None,
        )
        return shipment, render.shipment_line(shipment)
    if args.subcommand == "deliver":
        shipment = shipping.deliver_shipment(
            store, actor, args.ref, signed_by=args.signed_by, on=args.on or None
        )
        return shipment, render.shipment_line(shipment)
    if args.subcommand == "return":
        shipment = shipping.return_shipment(
            store, actor, args.ref, reason=args.reason, on=args.on or None
        )
        return shipment, render.shipment_text(shipment)
    if args.subcommand == "damage":
        shipment = shipping.mark_damaged(
            store,
            actor,
            args.ref,
            claim_cents=parse_money(args.claim),
            note=args.note,
            ruined_piece_ref=args.ruined,
            on=args.on or None,
        )
        return shipment, render.shipment_text(shipment)
    if args.subcommand == "claim":
        shipment = shipping.decide_claim(
            store, actor, args.ref, outcome=args.outcome, on=args.on or None
        )
        return shipment, render.shipment_line(shipment)
    if args.subcommand == "cancel":
        shipment = shipping.cancel_shipment(
            store, actor, args.ref, note=args.note, on=args.on or None
        )
        return shipment, render.shipment_line(shipment)
    if args.subcommand == "in-transit":
        rows = shipping.in_transit_report(store, on=args.on or None)
        return rows, render.listing(
            [render.shipment_transit_line(row) for row in rows],
            "nothing in transit",
        )
    if args.subcommand == "overdue":
        rows = shipping.overdue_report(store, on=args.on or None)
        return rows, render.listing(
            [render.shipment_transit_line(row) for row in rows],
            "no overdue shipments",
        )
    if args.subcommand == "claims":
        rows = shipping.claims_report(store)
        return rows, render.listing(
            [render.shipment_claim_line(row) for row in rows], "no damage claims"
        )
    summary = shipping.shipping_summary(store, on=args.on or None)
    return summary, render.shipping_summary_text(summary)
