"""CLI handlers for kiln operator certifications."""

from __future__ import annotations

import argparse
from typing import Any

from . import certifications, render
from .store import Store
from .values import parse_money, parse_tenths

Result = tuple[Any, str]


def cert_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "grant":
        row = certifications.grant_cert(
            store,
            actor,
            code=args.code,
            member_ref=args.member,
            fuel=args.fuel,
            level=args.level,
            max_cone=args.max_cone,
            assessor=args.assessor,
            fee_cents=parse_money(args.fee, "assessment fee") if args.fee else 0,
            valid_days=args.valid_days,
            on=args.on or None,
            notes=args.notes,
        )
        return row, render.cert_text(row)
    if args.subcommand == "show":
        row = certifications.get_cert(store, args.ref)
        return row, render.cert_text(row)
    if args.subcommand == "list":
        rows = certifications.list_certs(
            store, status=args.status, fuel=args.fuel, member_ref=args.member
        )
        return rows, render.listing(
            [render.cert_line(row) for row in rows], "no certificates"
        )
    if args.subcommand == "check":
        report = certifications.check_operator(
            store,
            args.member,
            fuel=args.fuel,
            target_cone=args.cone,
            on=args.on or None,
        )
        return report, render.cert_check_text(report)
    if args.subcommand == "practice":
        row = certifications.record_practice(
            store,
            actor,
            args.ref,
            hours_tenths=parse_tenths(args.hours, "practice hours"),
            supervisor_ref=args.supervisor,
            firing_ref=args.firing,
            on=args.on or None,
            note=args.note,
        )
        return row, render.cert_text(row)
    if args.subcommand == "assess":
        row = certifications.assess(
            store,
            actor,
            args.ref,
            assessor=args.assessor,
            passed=not args.failed,
            on=args.on or None,
            note=args.note,
        )
        return row, render.cert_text(row)
    if args.subcommand == "renew":
        row = certifications.renew_cert(
            store,
            actor,
            args.ref,
            valid_days=args.valid_days,
            fee_cents=parse_money(args.fee, "renewal fee") if args.fee else 0,
            on=args.on or None,
        )
        return row, render.cert_text(row)
    if args.subcommand in ("suspend", "reinstate", "revoke"):
        action = {
            "suspend": certifications.suspend_cert,
            "reinstate": certifications.reinstate_cert,
            "revoke": certifications.revoke_cert,
        }[args.subcommand]
        row = action(store, actor, args.ref, reason=args.reason, on=args.on or None)
        return row, render.cert_text(row)
    if args.subcommand == "expire":
        rows = certifications.expire_certs(store, actor, on=args.on or None)
        return rows, render.listing(
            [render.cert_line(row) for row in rows], "no certificates expired"
        )
    if args.subcommand == "expiring":
        rows = certifications.expiring(
            store, on=args.on or None, within_days=args.within
        )
        return rows, render.listing(
            [render.cert_expiring_line(row) for row in rows],
            "no certificates expiring soon",
        )
    if args.subcommand == "coverage":
        report = certifications.coverage(store, on=args.on or None)
        return report, render.cert_coverage_text(report)
    summary = certifications.cert_summary(store, on=args.on or None)
    return summary, render.cert_summary_text(summary)
