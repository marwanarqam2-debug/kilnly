"""CLI handlers for provenance and certificates."""

from __future__ import annotations

import argparse
from typing import Any

from . import provenance, render
from .store import Store
from .values import parse_money

Result = tuple[Any, str]


def provenance_handler(store: Store, actor: str, args: argparse.Namespace) -> Result:
    if args.subcommand == "open":
        row = provenance.open_record(
            store,
            actor,
            code=args.code,
            piece_ref=args.piece,
            title=args.title,
            technique=args.technique,
            makers_mark=args.mark,
            series_code=args.series,
            edition_number=args.edition_number,
            edition_size=args.edition_size,
            photos=args.photos,
            on=args.on or None,
            notes=args.notes,
        )
        return row, render.provenance_text(row)
    if args.subcommand == "show":
        row = provenance.get_record(store, args.ref)
        return row, render.provenance_text(row)
    if args.subcommand == "list":
        rows = provenance.list_records(
            store, status=args.status, maker_ref=args.maker, owner=args.owner
        )
        return rows, render.listing(
            [render.provenance_line(row) for row in rows],
            "no provenance records",
        )
    if args.subcommand == "photos":
        row = provenance.add_photos(store, actor, args.ref, count=args.count)
        return row, render.provenance_text(row)
    if args.subcommand == "issue":
        row = provenance.issue_certificate(
            store, actor, args.ref, makers_mark=args.mark, on=args.on or None
        )
        return row, render.provenance_text(row)
    if args.subcommand == "transfer":
        row = provenance.transfer(
            store,
            actor,
            args.ref,
            kind=args.kind,
            to_owner=args.to,
            from_owner=args.from_owner,
            price_cents=parse_money(args.price, "transfer price") if args.price else 0,
            owner_member_ref=args.owner_member,
            on=args.on or None,
            detail=args.detail,
        )
        return row, render.provenance_text(row)
    if args.subcommand == "loan":
        row = provenance.loan_out(
            store,
            actor,
            args.ref,
            venue=args.venue,
            due_on=args.due_on,
            on=args.on or None,
            detail=args.detail,
        )
        return row, render.provenance_text(row)
    if args.subcommand == "return":
        row = provenance.loan_return(
            store,
            actor,
            args.ref,
            condition=args.condition,
            on=args.on or None,
            detail=args.detail,
        )
        return row, render.provenance_text(row)
    if args.subcommand == "appraise":
        row = provenance.appraise(
            store,
            actor,
            args.ref,
            appraiser=args.appraiser,
            value_cents=parse_money(args.value, "appraisal value"),
            on=args.on or None,
            note=args.note,
        )
        return row, render.provenance_text(row)
    if args.subcommand == "condition":
        row = provenance.record_condition(
            store,
            actor,
            args.ref,
            kind=args.kind,
            condition=args.condition,
            on=args.on or None,
            detail=args.detail,
        )
        return row, render.provenance_text(row)
    if args.subcommand == "reissue":
        row = provenance.reissue(
            store, actor, args.ref, reason=args.reason, on=args.on or None
        )
        return row, render.provenance_text(row)
    if args.subcommand == "revoke":
        row = provenance.revoke(
            store,
            actor,
            args.ref,
            reason=args.reason,
            on=args.on or None,
            detail=args.detail,
        )
        return row, render.provenance_text(row)
    if args.subcommand == "verify":
        verdict = provenance.verify(store, args.cert_number)
        return verdict, render.verify_text(verdict)
    if args.subcommand == "overdue-loans":
        rows = provenance.overdue_loans(store, on=args.on or None)
        return rows, render.listing(
            [render.overdue_loan_line(row) for row in rows],
            "no overdue loans",
        )
    if args.subcommand == "by-maker":
        rows = provenance.by_maker(store)
        return rows, render.listing(
            [render.maker_provenance_line(row) for row in rows],
            "no provenance records",
        )
    summary = provenance.provenance_summary(store, on=args.on or None)
    return summary, render.provenance_summary_text(summary)
