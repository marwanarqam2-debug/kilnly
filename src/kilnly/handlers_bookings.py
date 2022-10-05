"""CLI handlers for resources, bookings and passes."""

from __future__ import annotations

import argparse
from typing import Any

from . import bookings, render
from .store import Store
from .values import parse_money

Result = tuple[Any, str]


def resource_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add":
        resource = bookings.add_resource(
            store,
            actor,
            code=args.code,
            name=args.name,
            kind=args.kind,
            hourly_rate_cents=parse_money(args.rate) if args.rate else 0,
        )
        return resource, render.resource_line(resource)
    if args.subcommand == "show":
        resource = bookings.get_resource(store, args.ref)
        return resource, render.resource_line(resource)
    if args.subcommand == "list":
        rows = bookings.list_resources(store, status=args.status, kind=args.kind)
        return rows, render.listing(
            [render.resource_line(row) for row in rows], "no resources"
        )
    resource = bookings.change_resource_status(store, actor, args.ref, args.subcommand)
    return resource, render.resource_line(resource)


def booking_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add":
        booking = bookings.add_booking(
            store,
            actor,
            member_ref=args.member,
            resource_ref=args.resource,
            on=args.on,
            start=args.start,
            end=args.end,
            purpose=args.purpose,
        )
        return booking, render.booking_line(booking)
    if args.subcommand == "show":
        booking = bookings.get_booking(store, args.booking_id)
        return booking, render.booking_line(booking)
    if args.subcommand == "list":
        rows = bookings.list_bookings(
            store,
            status=args.status,
            member_ref=args.member,
            resource_ref=args.resource,
            on=args.on,
        )
        return rows, render.listing(
            [render.booking_line(row) for row in rows], "no bookings"
        )
    if args.subcommand == "cancel":
        booking = bookings.cancel_booking(
            store,
            actor,
            args.booking_id,
            on=args.on or None,
            at=args.at,
            waive_fee=args.waive_fee,
            note=args.note,
            invoice_fee=args.invoice_fee,
        )
        return booking, render.cancellation_line(booking)
    if args.subcommand == "cancellation-invoice":
        invoice = bookings.invoice_cancellation_fee(store, actor, args.booking_id)
        return invoice, render.invoice_text(invoice)
    if args.subcommand == "complete":
        booking = bookings.complete_booking(
            store, actor, args.booking_id, on=args.on or None
        )
        return booking, render.booking_line(booking)
    if args.subcommand == "no-show":
        booking = bookings.no_show_booking(
            store, actor, args.booking_id, on=args.on or None
        )
        return booking, render.booking_line(booking)
    if args.subcommand == "invoice":
        invoice = bookings.invoice_booking(store, actor, args.booking_id)
        return invoice, render.invoice_text(invoice)
    report = bookings.availability(store, args.resource, on=args.on)
    return report, render.availability_text(report)


def pass_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add":
        studio_pass = bookings.add_pass(
            store,
            actor,
            code=args.code,
            member_ref=args.member,
            kind=args.kind,
            visits=args.visits,
            expires_on=args.expires,
            price_cents=parse_money(args.price) if args.price else 0,
        )
        return studio_pass, render.pass_line(studio_pass)
    if args.subcommand == "show":
        studio_pass = bookings.get_pass(store, args.ref)
        return studio_pass, render.pass_line(studio_pass)
    if args.subcommand == "list":
        rows = bookings.list_passes(store, member_ref=args.member, status=args.status)
        return rows, render.listing(
            [render.pass_line(row) for row in rows], "no passes"
        )
    if args.subcommand == "redeem":
        studio_pass = bookings.redeem_pass(store, actor, args.ref, on=args.on or None)
        return studio_pass, render.pass_line(studio_pass)
    if args.subcommand == "expiring":
        rows = bookings.expiring_passes(
            store, on=args.on or None, within_days=args.within
        )
        return rows, render.listing(
            [render.pass_line(row) for row in rows], "no passes expiring soon"
        )
    invoice = bookings.invoice_pass(store, actor, args.ref)
    return invoice, render.invoice_text(invoice)


def waitlist_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "join":
        entry = bookings.join_waitlist(
            store,
            actor,
            member_ref=args.member,
            resource_ref=args.resource,
            on=args.on,
            start=args.start,
            end=args.end,
            purpose=args.purpose,
            joined_on=args.joined or None,
        )
        return entry, render.waitlist_line(entry)
    if args.subcommand == "show":
        entry = bookings.get_waitlist_entry(store, args.entry_id)
        return entry, render.waitlist_line(entry)
    if args.subcommand == "list":
        rows = bookings.list_waitlist(
            store,
            status=args.status,
            member_ref=args.member,
            resource_ref=args.resource,
            on=args.on,
        )
        return rows, render.listing(
            [render.waitlist_line(row) for row in rows], "no waitlist entries"
        )
    if args.subcommand == "withdraw":
        entry = bookings.withdraw_waitlist(
            store, actor, args.entry_id, on=args.on or None
        )
        return entry, render.waitlist_line(entry)
    if args.subcommand == "promote":
        entry = bookings.promote_waitlist(
            store, actor, args.entry_id, on=args.on or None
        )
        return entry, render.waitlist_line(entry)
    if args.subcommand == "expire":
        result = bookings.expire_waitlist(store, actor, on=args.on or None)
        return result, render.waitlist_expire_text(result)
    summary = bookings.waitlist_summary(store, on=args.on or None)
    return summary, render.waitlist_summary_text(summary)
