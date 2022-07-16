"""CLI handlers for membership plans and dues."""

from __future__ import annotations

import argparse
from typing import Any

from . import memberships, render
from .store import Store
from .values import parse_money

Result = tuple[Any, str]


def plan_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add":
        plan = memberships.add_plan(
            store,
            actor,
            code=args.code,
            name=args.name,
            monthly_cents=parse_money(args.monthly, "monthly price"),
            included_minutes=args.included_minutes,
            shelf_discount=args.shelf_discount,
            firing_discount=args.firing_discount,
            guest_passes=args.guest_passes,
        )
        return plan, render.plan_line(plan)
    if args.subcommand == "show":
        plan = memberships.get_plan(store, args.ref)
        return plan, render.plan_line(plan)
    if args.subcommand == "list":
        rows = memberships.list_plans(store, status=args.status)
        return rows, render.listing(
            [render.plan_line(row) for row in rows], "no membership plans"
        )
    plan = memberships.retire_plan(store, actor, args.ref)
    return plan, render.plan_line(plan)


def membership_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "enrol":
        membership = memberships.enrol(
            store,
            actor,
            member_ref=args.member,
            plan_ref=args.plan,
            starts_on=args.on or None,
        )
        return membership, render.membership_line(membership)
    if args.subcommand == "show":
        if args.member:
            live = memberships.live_membership(store, args.member)
            if live is None:
                return None, f"member {args.member} has no live membership"
            membership = live
        else:
            membership = memberships.get_membership(store, args.id)
        return membership, render.membership_line(membership)
    if args.subcommand == "list":
        rows = memberships.list_memberships(
            store, status=args.status, plan_ref=args.plan
        )
        return rows, render.listing(
            [render.membership_line(row) for row in rows], "no memberships"
        )
    if args.subcommand == "freeze":
        membership = memberships.freeze_membership(
            store,
            actor,
            args.id,
            from_on=args.on or None,
            until_on=args.until,
            reason=args.reason,
        )
        return membership, render.membership_line(membership)
    if args.subcommand == "unfreeze":
        membership = memberships.unfreeze_membership(
            store, actor, args.id, on=args.on or None
        )
        return membership, render.membership_line(membership)
    if args.subcommand == "end":
        membership = memberships.end_membership(
            store, actor, args.id, on=args.on or None
        )
        return membership, render.membership_line(membership)
    if args.subcommand == "change-plan":
        membership = memberships.change_plan(
            store, actor, args.id, plan_ref=args.plan, on=args.on or None
        )
        return membership, render.membership_line(membership)
    if args.subcommand == "charge":
        charge = memberships.generate_charge(store, actor, args.id, period=args.period)
        return charge, render.charge_line(charge)
    if args.subcommand == "generate":
        result = memberships.generate_all_charges(store, actor, period=args.period)
        return result, render.generate_text(result)
    if args.subcommand == "charges":
        rows = memberships.list_charges(store, status=args.status, period=args.period)
        return rows, render.listing(
            [render.charge_line(row) for row in rows], "no dues charges"
        )
    if args.subcommand == "invoice-charge":
        charge = memberships.invoice_charge(store, actor, args.id)
        return charge, render.charge_line(charge)
    if args.subcommand == "waive-charge":
        charge = memberships.waive_charge(store, actor, args.id, note=args.note)
        return charge, render.charge_line(charge)
    if args.subcommand == "arrears":
        rows = memberships.arrears_report(store, on=args.on or None)
        return rows, render.listing(
            [render.arrears_line(row) for row in rows], "no members in arrears"
        )
    if args.subcommand == "statement":
        statement = memberships.member_statement(store, args.member)
        return statement, render.statement_text(statement)
    if args.subcommand == "entitlements":
        result = memberships.entitlements(store, args.member, period=args.period)
        return result, render.entitlements_text(result)
    summary = memberships.membership_summary(store)
    return summary, render.membership_summary_text(summary)
