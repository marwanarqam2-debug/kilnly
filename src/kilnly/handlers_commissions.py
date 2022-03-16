"""CLI handlers for commissions."""

from __future__ import annotations

import argparse
from typing import Any

from . import commissions, render
from .store import Store
from .values import parse_money

Result = tuple[Any, str]


def commission_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "add":
        commission = commissions.add_commission(
            store,
            actor,
            code=args.code,
            member_ref=args.member,
            client_name=args.client,
            client_email=args.client_email,
            description=args.description,
            clay_ref=args.clay,
            glaze_ref=args.glaze,
            form=args.form,
            quantity=args.quantity,
            quoted_cents=parse_money(args.quote),
            food_ware=args.food,
            due_on=args.due,
            quoted_on=args.on or None,
        )
        return commission, render.commission_text(commission)
    if args.subcommand == "show":
        commission = commissions.get_commission(store, args.ref)
        return commission, render.commission_text(commission)
    if args.subcommand == "list":
        rows = commissions.list_commissions(
            store, status=args.status, member_ref=args.member
        )
        return rows, render.listing(
            [render.commission_line(row) for row in rows], "no commissions"
        )
    if args.subcommand == "accept":
        commission = commissions.accept_commission(
            store, actor, args.ref, on=args.on or None
        )
        return commission, render.commission_text(commission)
    if args.subcommand == "start":
        commission = commissions.start_commission(
            store, actor, args.ref, on=args.on or None
        )
        return commission, render.commission_text(commission)
    if args.subcommand == "link-piece":
        commission = commissions.link_piece(
            store, actor, args.ref, piece_ref=args.piece, on=args.on or None
        )
        return commission, render.commission_text(commission)
    if args.subcommand == "unlink-piece":
        commission = commissions.unlink_piece(
            store, actor, args.ref, piece_ref=args.piece
        )
        return commission, render.commission_text(commission)
    if args.subcommand == "ready":
        commission = commissions.mark_ready(store, actor, args.ref, on=args.on or None)
        return commission, render.commission_text(commission)
    if args.subcommand == "deliver":
        commission = commissions.deliver_commission(
            store, actor, args.ref, on=args.on or None
        )
        return commission, render.commission_text(commission)
    if args.subcommand == "cancel":
        commission = commissions.cancel_commission(
            store, actor, args.ref, on=args.on or None
        )
        return commission, render.commission_text(commission)
    if args.subcommand == "overdue":
        rows = commissions.overdue_commissions(store, on=args.on or None)
        return rows, render.listing(
            [render.commission_line(row) for row in rows],
            "no overdue commissions",
        )
    if args.subcommand == "pipeline":
        report = commissions.pipeline(store, on=args.on or None)
        return report, render.pipeline_text(report)
    workload = commissions.maker_workload(store, args.member, on=args.on or None)
    return workload, render.workload_text(workload)
