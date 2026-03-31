"""Members, clays, invoices, digest, data and audit commands."""

from __future__ import annotations

import argparse


def register(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    member = commands.add_parser("member", help="studio members")
    member_sub = member.add_subparsers(dest="subcommand", required=True)
    add = member_sub.add_parser("add", help="register a member")
    add.add_argument("code")
    add.add_argument("--name", required=True)
    add.add_argument("--email", default="")
    add.add_argument(
        "--kind",
        default="member",
        choices=["member", "student", "teacher", "guest"],
    )
    add.add_argument("--joined", default="", help="ISO date joined")
    show = member_sub.add_parser("show", help="show one member")
    show.add_argument("ref", help="member code or id")
    listing = member_sub.add_parser("list", help="list members")
    listing.add_argument("--status", default="")
    listing.add_argument("--kind", default="")
    for action in ("suspend", "reactivate", "leave"):
        sub = member_sub.add_parser(action, help=f"{action} a member")
        sub.add_argument("ref", help="member code or id")

    clay = commands.add_parser("clay", help="clay bodies")
    clay_sub = clay.add_subparsers(dest="subcommand", required=True)
    add = clay_sub.add_parser("add", help="register a clay body")
    add.add_argument("code")
    add.add_argument("--name", required=True)
    add.add_argument("--cone-min", required=True, help="coolest cone, e.g. 04")
    add.add_argument("--cone-max", required=True, help="hottest cone, e.g. 6")
    add.add_argument("--shrinkage", required=True, help="percent, e.g. 12.5")
    add.add_argument("--absorption", required=True, help="percent, e.g. 1.5")
    add.add_argument("--supplier", default="")
    add.add_argument("--grog", default="0", help="grog percent")
    add.add_argument("--color", default="")
    add.add_argument("--price-per-kg", default="", help="dollars per kg")
    show = clay_sub.add_parser("show", help="show one clay body")
    show.add_argument("ref", help="clay code or id")
    listing = clay_sub.add_parser("list", help="list clay bodies")
    listing.add_argument("--status", default="")
    listing.add_argument("--cone", default="", help="only bodies covering cone")
    sub = clay_sub.add_parser("discontinue", help="discontinue a clay body")
    sub.add_argument("ref", help="clay code or id")

    invoice = commands.add_parser("invoice", help="member invoices")
    invoice_sub = invoice.add_subparsers(dest="subcommand", required=True)
    create = invoice_sub.add_parser("create", help="open a draft invoice")
    create.add_argument("member", help="member code or id")
    line = invoice_sub.add_parser("add-line", help="add a manual line")
    line.add_argument("invoice_id", type=int)
    line.add_argument("--description", required=True)
    line.add_argument("--amount", required=True, help="dollars, e.g. 25.00")
    issue = invoice_sub.add_parser("issue", help="issue a draft invoice")
    issue.add_argument("invoice_id", type=int)
    issue.add_argument("--on", default="", help="ISO issue date")
    issue.add_argument("--terms-days", type=int, default=14)
    pay = invoice_sub.add_parser("pay", help="record a payment")
    pay.add_argument("invoice_id", type=int)
    pay.add_argument("--amount", required=True, help="dollars, e.g. 25.00")
    pay.add_argument("--method", default="cash", choices=["cash", "card", "transfer"])
    pay.add_argument("--on", default="", help="ISO payment date")
    void = invoice_sub.add_parser("void", help="void an unpaid invoice")
    void.add_argument("invoice_id", type=int)
    show = invoice_sub.add_parser("show", help="show one invoice")
    show.add_argument("invoice_id", type=int)
    listing = invoice_sub.add_parser("list", help="list invoices")
    listing.add_argument("--status", default="")
    listing.add_argument("--member", default="")
    balance = invoice_sub.add_parser("balance", help="member open balance")
    balance.add_argument("member", help="member code or id")
    forecast = invoice_sub.add_parser(
        "forecast", help="cashflow forecast by week against liabilities"
    )
    forecast.add_argument("--on", default="", help="ISO report date")
    forecast.add_argument("--weeks", type=int, default=8, help="horizon weeks")
    aging = invoice_sub.add_parser("aging", help="arrears aging statement per member")
    aging.add_argument("--on", default="", help="ISO report date")
    aging.add_argument("--member", default="", help="only this member")

    digest_cmd = commands.add_parser("digest", help="studio digest report")
    digest_cmd.add_argument("--since", default="", help="ISO window start")
    digest_cmd.add_argument("--until", default="", help="ISO window end")
    digest_cmd.add_argument("--on", default="", help="ISO attention date")
    valuation_cmd = commands.add_parser(
        "valuation", help="studio assets, liabilities and net position"
    )
    valuation_cmd.add_argument("--on", default="", help="ISO report date")
    doctor_cmd = commands.add_parser(
        "doctor", help="health, integrity and invariant checks"
    )
    doctor_cmd.add_argument("--on", default="", help="ISO report date")
    doctor_cmd.add_argument(
        "--strict",
        action="store_true",
        help="exit 1 when any error-severity check fails",
    )

    data = commands.add_parser("data", help="export, backup and verify")
    data_sub = data.add_subparsers(dest="subcommand", required=True)
    sub = data_sub.add_parser("export", help="export all tables as JSON")
    sub.add_argument("path", help="output JSON path (written 0600)")
    sub = data_sub.add_parser("backup", help="back up the database")
    sub.add_argument("path", help="backup path (written 0600)")
    sub = data_sub.add_parser("verify", help="verify a backup is restorable")
    sub.add_argument("path", help="backup path to check")

    audit = commands.add_parser("audit", help="audit trail")
    audit.add_argument("--entity", default="")
    audit.add_argument("--limit", type=int, default=50)
