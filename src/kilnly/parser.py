"""Argument parser construction.

Global options (--db, --actor, --json) may appear before the command;
each subcommand carries only its own options. Mutations require an
actor, from --actor or the KILNLY_ACTOR environment variable, so the
audit trail always names who made a change.
"""

from __future__ import annotations

import argparse


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="kilnly",
        description=(
            "Pottery studio and kiln firing operations: clay bodies,"
            " glazes, ware, kilns, firings, members and billing."
        ),
    )
    parser.add_argument(
        "--db",
        default="",
        help="database path (default: $KILNLY_DB or kilnly.db)",
    )
    parser.add_argument(
        "--actor",
        default="",
        help="who is making changes (or $KILNLY_ACTOR); required to mutate",
    )
    parser.add_argument("--json", action="store_true", help="emit JSON instead of text")
    commands = parser.add_subparsers(dest="command", required=True)

    commands.add_parser("init", help="create or migrate the database")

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

    glaze = commands.add_parser("glaze", help="glazes and recipes")
    glaze_sub = glaze.add_subparsers(dest="subcommand", required=True)
    add = glaze_sub.add_parser("add", help="draft a glaze recipe")
    add.add_argument("code")
    add.add_argument("--name", required=True)
    add.add_argument("--cone-min", required=True)
    add.add_argument("--cone-max", required=True)
    add.add_argument(
        "--finish",
        default="gloss",
        choices=["gloss", "satin", "matte", "crystalline"],
    )
    add.add_argument("--food-safe", action="store_true")
    add.add_argument("--notes", default="")
    ingredient = glaze_sub.add_parser(
        "add-ingredient", help="add a recipe ingredient (percent)"
    )
    ingredient.add_argument("ref", help="glaze code or id")
    ingredient.add_argument("--material", required=True)
    ingredient.add_argument("--pct", required=True, help="percent, e.g. 40.5")
    ingredient.add_argument(
        "--role",
        default="base",
        choices=["base", "flux", "colorant", "opacifier", "stiffener"],
    )
    ingredient = glaze_sub.add_parser(
        "remove-ingredient", help="remove a recipe ingredient"
    )
    ingredient.add_argument("ref", help="glaze code or id")
    ingredient.add_argument("--material", required=True)
    for action in ("activate", "retire", "show"):
        sub = glaze_sub.add_parser(action, help=f"{action} a glaze")
        sub.add_argument("ref", help="glaze code or id")
    listing = glaze_sub.add_parser("list", help="list glazes")
    listing.add_argument("--status", default="")
    listing.add_argument("--cone", default="")
    listing.add_argument("--food-safe", action="store_true")
    scale = glaze_sub.add_parser("scale", help="scale a recipe to a batch")
    scale.add_argument("ref", help="glaze code or id")
    scale.add_argument("--grams", type=int, required=True)
    check = glaze_sub.add_parser("check", help="check glaze against a clay")
    check.add_argument("ref", help="glaze code or id")
    check.add_argument("--clay", required=True, help="clay code or id")
    layers = glaze_sub.add_parser("layers", help="validate layered glazes")
    layers.add_argument("refs", nargs="+", help="glaze codes, bottom first")
    layers.add_argument("--cone", default="")
    layers.add_argument("--food", action="store_true", help="food ware")

    piece = commands.add_parser("piece", help="ware pieces")
    piece_sub = piece.add_subparsers(dest="subcommand", required=True)
    add = piece_sub.add_parser("add", help="register a thrown piece")
    add.add_argument("code", help="ware tag code")
    add.add_argument("--member", required=True)
    add.add_argument("--clay", required=True)
    add.add_argument("--batch", default="", help="accepted clay batch code")
    add.add_argument(
        "--form",
        default="mug",
        choices=[
            "mug",
            "bowl",
            "plate",
            "vase",
            "teapot",
            "tile",
            "sculpture",
            "other",
        ],
    )
    add.add_argument("--thickness", type=int, default=6, help="wall mm")
    add.add_argument("--height", type=int, default=100, help="mm")
    add.add_argument("--diameter", type=int, default=90, help="mm")
    add.add_argument("--weight", type=int, default=0, help="grams")
    add.add_argument("--food", action="store_true", help="food ware")
    add.add_argument("--price", default="", help="dollars")
    add.add_argument("--on", default="", help="ISO thrown date")
    show = piece_sub.add_parser("show", help="show one piece")
    show.add_argument("ref", help="piece code or id")
    listing = piece_sub.add_parser("list", help="list pieces")
    listing.add_argument("--status", default="")
    listing.add_argument("--member", default="")
    listing.add_argument("--clay", default="")
    history = piece_sub.add_parser("history", help="piece lifecycle history")
    history.add_argument("ref", help="piece code or id")
    drying = piece_sub.add_parser("drying", help="drying and trimming-window report")
    drying.add_argument("--on", default="", help="ISO report date")
    for action in ("trim", "dry", "bisque", "glaze-fire", "break", "reclaim"):
        sub = piece_sub.add_parser(action, help=f"{action} a piece")
        sub.add_argument("ref", help="piece code or id")
        sub.add_argument("--on", default="", help="ISO date")
        sub.add_argument("--note", default="")
    sub = piece_sub.add_parser("glaze", help="glaze a bisque-fired piece")
    sub.add_argument("ref", help="piece code or id")
    sub.add_argument("--glaze", required=True, help="glaze code or id")
    sub.add_argument("--on", default="", help="ISO date")
    sub.add_argument("--note", default="")
    sub = piece_sub.add_parser("finish", help="finish a glaze-fired piece")
    sub.add_argument("ref", help="piece code or id")
    sub.add_argument("--price", default="", help="dollars")
    sub.add_argument("--on", default="", help="ISO date")
    sub.add_argument("--note", default="")
    sub = piece_sub.add_parser("sell", help="sell a finished piece")
    sub.add_argument("ref", help="piece code or id")
    sub.add_argument("--price", default="", help="dollars")
    sub.add_argument("--buyer", default="")
    sub.add_argument("--on", default="", help="ISO date")
    sub.add_argument("--note", default="")

    kiln = commands.add_parser("kiln", help="kilns")
    kiln_sub = kiln.add_subparsers(dest="subcommand", required=True)
    add = kiln_sub.add_parser("add", help="register a kiln")
    add.add_argument("code")
    add.add_argument("--name", required=True)
    add.add_argument("--fuel", default="electric", choices=["electric", "gas", "wood"])
    add.add_argument("--capacity", type=int, default=100, help="litres")
    add.add_argument("--max-cone", default="10")
    add.add_argument("--shelves", type=int, default=4)
    add.add_argument("--shelf-diameter", type=int, default=500, help="mm")
    add.add_argument("--chamber-height", type=int, default=600, help="mm")
    add.add_argument("--power-watts", type=int, default=0)
    add.add_argument("--installed", default="", help="ISO date")
    add.add_argument("--service-interval", type=int, default=365, help="days")
    show = kiln_sub.add_parser("show", help="show one kiln")
    show.add_argument("ref", help="kiln code or id")
    listing = kiln_sub.add_parser("list", help="list kilns")
    listing.add_argument("--status", default="")
    listing.add_argument("--fuel", default="")
    for action in ("maintenance", "activate", "retire"):
        sub = kiln_sub.add_parser(action, help=f"move kiln to {action}")
        sub.add_argument("ref", help="kiln code or id")
    sub = kiln_sub.add_parser("service", help="record a service")
    sub.add_argument("ref", help="kiln code or id")
    sub.add_argument("--on", default="", help="ISO date")
    sub = kiln_sub.add_parser("service-due", help="kilns due for service")
    sub.add_argument("--on", default="", help="ISO report date")

    schedule = commands.add_parser("schedule", help="firing schedules")
    schedule_sub = schedule.add_subparsers(dest="subcommand", required=True)
    add = schedule_sub.add_parser("add", help="draft a firing schedule")
    add.add_argument("code")
    add.add_argument("--name", required=True)
    add.add_argument("--cone", required=True, help="target cone")
    add.add_argument(
        "--kind",
        default="glaze",
        choices=["bisque", "glaze", "luster", "raku", "crystalline", "other"],
    )
    segment = schedule_sub.add_parser("add-segment", help="append a segment")
    segment.add_argument("ref", help="schedule code or id")
    segment.add_argument("--ramp", type=int, required=True, help="C/hour, signed")
    segment.add_argument("--target", type=int, required=True, help="target C")
    segment.add_argument("--hold", type=int, default=0, help="hold minutes")
    for action in ("remove-segment", "activate", "retire", "show"):
        sub = schedule_sub.add_parser(action, help=f"{action} a schedule")
        sub.add_argument("ref", help="schedule code or id")
    listing = schedule_sub.add_parser("list", help="list schedules")
    listing.add_argument("--status", default="")
    listing.add_argument("--kind", default="")
    energy = schedule_sub.add_parser(
        "energy", help="estimate energy for a schedule in a kiln"
    )
    energy.add_argument("ref", help="schedule code or id")
    energy.add_argument("--kiln", required=True, help="kiln code or id")
    energy.add_argument("--rate", type=int, default=0, help="cents per kWh")

    load = commands.add_parser("load", help="kiln loads")
    load_sub = load.add_subparsers(dest="subcommand", required=True)
    add = load_sub.add_parser("add", help="plan a kiln load")
    add.add_argument("code")
    add.add_argument("--kiln", required=True, help="kiln code or id")
    add.add_argument("--schedule", required=True, help="schedule code or id")
    add.add_argument("--on", default="", help="ISO planned date")
    sub = load_sub.add_parser("add-piece", help="pack a piece into a load")
    sub.add_argument("ref", help="load code or id")
    sub.add_argument("--piece", required=True, help="piece code or id")
    sub.add_argument("--shelf", type=int, default=1)
    sub.add_argument("--on", default="", help="ISO packing date")
    sub = load_sub.add_parser("remove-piece", help="unpack a piece")
    sub.add_argument("ref", help="load code or id")
    sub.add_argument("--piece", required=True, help="piece code or id")
    for action in ("show", "ready", "cancel", "packing", "invoice-fees"):
        sub = load_sub.add_parser(action, help=f"{action} a load")
        sub.add_argument("ref", help="load code or id")
    listing = load_sub.add_parser("list", help="list loads")
    listing.add_argument("--status", default="")
    listing.add_argument("--kiln", default="")

    firing = commands.add_parser("firing", help="firing logs")
    firing_sub = firing.add_subparsers(dest="subcommand", required=True)
    sub = firing_sub.add_parser("start", help="start firing a ready load")
    sub.add_argument("code")
    sub.add_argument("--load", required=True, help="load code or id")
    sub.add_argument("--operator", default="")
    sub.add_argument(
        "--operator-member",
        default="",
        help="member code; must hold a live operator certificate",
    )
    sub.add_argument(
        "--supervisor-member",
        default="",
        help="instructor member code supervising a trainee",
    )
    sub.add_argument("--on", default="", help="ISO start date")
    sub = firing_sub.add_parser("cooling", help="mark a firing as cooling")
    sub.add_argument("ref", help="firing code or id")
    sub = firing_sub.add_parser("complete", help="complete a firing")
    sub.add_argument("ref", help="firing code or id")
    sub.add_argument("--witness-cone", required=True, help="cone that bent")
    sub.add_argument("--peak", type=int, default=0, help="observed peak C")
    sub.add_argument("--on", default="", help="ISO finish date")
    sub.add_argument("--note", default="")
    for action in ("fail", "abort"):
        sub = firing_sub.add_parser(action, help=f"{action} a firing early")
        sub.add_argument("ref", help="firing code or id")
        sub.add_argument("--on", default="", help="ISO finish date")
        sub.add_argument("--note", default="")
    sub = firing_sub.add_parser("add-fault", help="record a firing fault")
    sub.add_argument("ref", help="firing code or id")
    sub.add_argument(
        "--kind",
        required=True,
        choices=[
            "overfire",
            "underfire",
            "bloating",
            "crawling",
            "cracking",
            "pinholing",
            "dunting",
            "blistering",
            "other",
        ],
    )
    sub.add_argument(
        "--severity", default="minor", choices=["minor", "major", "ruined"]
    )
    sub.add_argument("--piece", default="", help="piece code or id")
    sub.add_argument("--note", default="")
    sub.add_argument("--on", default="", help="ISO date")
    sub = firing_sub.add_parser("show", help="show one firing")
    sub.add_argument("ref", help="firing code or id")
    listing = firing_sub.add_parser("list", help="list firings")
    listing.add_argument("--status", default="")
    listing.add_argument("--kiln", default="")
    sub = firing_sub.add_parser("stats", help="kiln firing statistics")
    sub.add_argument("--kiln", required=True, help="kiln code or id")
    sub = firing_sub.add_parser("add-reading", help="record a pyrometer reading")
    sub.add_argument("ref", help="firing code or id")
    sub.add_argument("--elapsed", type=int, required=True, help="minutes from start")
    sub.add_argument("--temp", type=int, required=True, help="temperature C")
    sub.add_argument(
        "--zone",
        default="middle",
        choices=["top", "middle", "bottom", "door", "flue"],
    )
    sub.add_argument(
        "--source",
        default="pyrometer",
        choices=["pyrometer", "controller", "manual"],
    )
    sub.add_argument("--note", default="")
    sub = firing_sub.add_parser("readings", help="list pyrometer readings")
    sub.add_argument("ref", help="firing code or id")
    sub.add_argument(
        "--zone",
        default="",
        choices=["", "top", "middle", "bottom", "door", "flue"],
    )
    sub = firing_sub.add_parser("curve", help="actual curve vs schedule")
    sub.add_argument("ref", help="firing code or id")
    sub = firing_sub.add_parser("add-cone-pack", help="place a cone pack on a shelf")
    sub.add_argument("ref", help="firing code or id")
    sub.add_argument("--shelf", type=int, required=True)
    sub.add_argument("--cone", default="", help="target cone (default: schedule)")
    sub.add_argument("--note", default="")
    sub = firing_sub.add_parser("record-cone-pack", help="read a shelf's cone pack")
    sub.add_argument("ref", help="firing code or id")
    sub.add_argument("--shelf", type=int, required=True)
    for slot in ("guide", "target", "guard"):
        sub.add_argument(
            f"--{slot}",
            required=True,
            choices=["standing", "tipping", "touching", "melted"],
            help=f"{slot} cone state",
        )
    sub.add_argument("--note", default="")
    sub.add_argument("--on", default="", help="ISO date")
    sub = firing_sub.add_parser("cone-packs", help="list cone packs")
    sub.add_argument("ref", help="firing code or id")
    sub = firing_sub.add_parser("uniformity", help="shelf uniformity from cone packs")
    sub.add_argument("ref", help="firing code or id")

    resource = commands.add_parser("resource", help="studio resources")
    resource_sub = resource.add_subparsers(dest="subcommand", required=True)
    add = resource_sub.add_parser("add", help="register a resource")
    add.add_argument("code")
    add.add_argument("--name", required=True)
    add.add_argument(
        "--kind",
        default="wheel",
        choices=["wheel", "bench", "glaze_booth", "kiln_room", "other"],
    )
    add.add_argument("--rate", default="", help="dollars per hour")
    sub = resource_sub.add_parser("show", help="show one resource")
    sub.add_argument("ref", help="resource code or id")
    listing = resource_sub.add_parser("list", help="list resources")
    listing.add_argument("--status", default="")
    listing.add_argument("--kind", default="")
    for action in ("maintenance", "activate", "retire"):
        sub = resource_sub.add_parser(action, help=f"move resource to {action}")
        sub.add_argument("ref", help="resource code or id")

    booking = commands.add_parser("booking", help="resource bookings")
    booking_sub = booking.add_subparsers(dest="subcommand", required=True)
    add = booking_sub.add_parser("add", help="book a resource")
    add.add_argument("--member", required=True)
    add.add_argument("--resource", required=True)
    add.add_argument("--on", required=True, help="ISO date")
    add.add_argument("--start", required=True, help="HH:MM")
    add.add_argument("--end", required=True, help="HH:MM")
    add.add_argument("--purpose", default="")
    for action in ("show", "invoice"):
        sub = booking_sub.add_parser(action, help=f"{action} a booking")
        sub.add_argument("booking_id", type=int)
    sub = booking_sub.add_parser("cancel", help="cancel a booking")
    sub.add_argument("booking_id", type=int)
    sub.add_argument("--on", default="", help="ISO cancellation date")
    sub.add_argument("--at", default="", help="HH:MM cancellation time")
    sub.add_argument("--waive-fee", action="store_true")
    sub.add_argument("--note", default="")
    sub.add_argument(
        "--invoice-fee", action="store_true", help="invoice the fee at once"
    )
    sub = booking_sub.add_parser(
        "cancellation-invoice", help="invoice a cancellation fee once"
    )
    sub.add_argument("booking_id", type=int)
    for action in ("complete", "no-show"):
        sub = booking_sub.add_parser(action, help=f"mark a booking {action}")
        sub.add_argument("booking_id", type=int)
        sub.add_argument("--on", default="", help="ISO date")
    listing = booking_sub.add_parser("list", help="list bookings")
    listing.add_argument("--status", default="")
    listing.add_argument("--member", default="")
    listing.add_argument("--resource", default="")
    listing.add_argument("--on", default="")
    sub = booking_sub.add_parser("availability", help="free slots on a day")
    sub.add_argument("--resource", required=True)
    sub.add_argument("--on", required=True, help="ISO date")

    waitlist = commands.add_parser("waitlist", help="booking waitlist")
    wait_sub = waitlist.add_subparsers(dest="subcommand", required=True)
    add = wait_sub.add_parser("join", help="queue for a taken slot")
    add.add_argument("--member", required=True)
    add.add_argument("--resource", required=True)
    add.add_argument("--on", required=True, help="ISO date of the slot")
    add.add_argument("--start", required=True, help="HH:MM")
    add.add_argument("--end", required=True, help="HH:MM")
    add.add_argument("--purpose", default="")
    add.add_argument("--joined", default="", help="ISO joined date")
    sub = wait_sub.add_parser("show", help="show one waitlist entry")
    sub.add_argument("entry_id", type=int)
    listing = wait_sub.add_parser("list", help="list waitlist entries")
    listing.add_argument("--status", default="")
    listing.add_argument("--member", default="")
    listing.add_argument("--resource", default="")
    listing.add_argument("--on", default="")
    for action in ("withdraw", "promote"):
        sub = wait_sub.add_parser(action, help=f"{action} a waitlist entry")
        sub.add_argument("entry_id", type=int)
        sub.add_argument("--on", default="", help="ISO date")
    sub = wait_sub.add_parser("expire", help="expire entries for past days")
    sub.add_argument("--on", default="", help="ISO sweep date")
    sub = wait_sub.add_parser("summary", help="waitlist and cancellation summary")
    sub.add_argument("--on", default="", help="ISO report date")

    studio_pass = commands.add_parser("pass", help="open-studio passes")
    pass_sub = studio_pass.add_subparsers(dest="subcommand", required=True)
    add = pass_sub.add_parser("add", help="sell a pass")
    add.add_argument("code")
    add.add_argument("--member", required=True)
    add.add_argument(
        "--kind",
        default="open_studio",
        choices=["open_studio", "class_pack", "guest"],
    )
    add.add_argument("--visits", type=int, default=10)
    add.add_argument("--expires", required=True, help="ISO expiry date")
    add.add_argument("--price", default="", help="dollars")
    for action in ("show", "invoice"):
        sub = pass_sub.add_parser(action, help=f"{action} a pass")
        sub.add_argument("ref", help="pass code or id")
    sub = pass_sub.add_parser("redeem", help="redeem one visit")
    sub.add_argument("ref", help="pass code or id")
    sub.add_argument("--on", default="", help="ISO visit date")
    listing = pass_sub.add_parser("list", help="list passes")
    listing.add_argument("--member", default="")
    listing.add_argument("--status", default="")
    sub = pass_sub.add_parser("expiring", help="passes expiring soon")
    sub.add_argument("--on", default="", help="ISO report date")
    sub.add_argument("--within", type=int, default=30, help="days")

    shelf = commands.add_parser("shelf", help="member storage shelves")
    shelf_sub = shelf.add_subparsers(dest="subcommand", required=True)
    add = shelf_sub.add_parser("add", help="register a storage shelf")
    add.add_argument("code")
    add.add_argument("--location", default="")
    add.add_argument(
        "--size", default="standard", choices=["small", "standard", "large"]
    )
    add.add_argument("--capacity", type=int, default=20, help="pieces it holds")
    add.add_argument("--rate", default="", help="dollars per month")
    sub = shelf_sub.add_parser("show", help="show one shelf")
    sub.add_argument("ref", help="shelf code or id")
    listing = shelf_sub.add_parser("list", help="list shelves")
    listing.add_argument("--status", default="")
    listing.add_argument("--size", default="")
    for action in ("maintenance", "activate", "retire"):
        sub = shelf_sub.add_parser(action, help=f"move shelf to {action}")
        sub.add_argument("ref", help="shelf code or id")
    sub = shelf_sub.add_parser("occupancy", help="rented/free/overdue shelves")
    sub.add_argument("--on", default="", help="ISO report date")
    sub = shelf_sub.add_parser("expiring", help="rentals ending soon")
    sub.add_argument("--on", default="", help="ISO report date")
    sub.add_argument("--within", type=int, default=14, help="days")

    rental = commands.add_parser("rental", help="shelf rentals")
    rental_sub = rental.add_subparsers(dest="subcommand", required=True)
    add = rental_sub.add_parser("add", help="rent a shelf to a member")
    add.add_argument("--shelf", required=True, help="shelf code or id")
    add.add_argument("--member", required=True, help="member code or id")
    add.add_argument("--starts", required=True, help="ISO start date")
    add.add_argument("--ends", required=True, help="ISO end date (exclusive)")
    sub = rental_sub.add_parser("show", help="show one rental")
    sub.add_argument("rental_id", type=int)
    listing = rental_sub.add_parser("list", help="list rentals")
    listing.add_argument("--status", default="")
    listing.add_argument("--member", default="")
    listing.add_argument("--shelf", default="")
    sub = rental_sub.add_parser("renew", help="renew from the current end date")
    sub.add_argument("rental_id", type=int)
    sub.add_argument("--ends", required=True, help="ISO new end date")
    for action in ("end", "cancel"):
        sub = rental_sub.add_parser(action, help=f"{action} a rental")
        sub.add_argument("rental_id", type=int)
        sub.add_argument("--on", default="", help="ISO date")
    sub = rental_sub.add_parser("invoice", help="invoice the rental fee once")
    sub.add_argument("rental_id", type=int)
    for action in ("store-piece", "remove-piece"):
        sub = rental_sub.add_parser(action, help=f"{action} on a rented shelf")
        sub.add_argument("rental_id", type=int)
        sub.add_argument("--piece", required=True, help="piece code or id")
        sub.add_argument("--on", default="", help="ISO date")
    sub = rental_sub.add_parser("member-summary", help="a member's shelves")
    sub.add_argument("--member", required=True, help="member code or id")
    sub.add_argument("--on", default="", help="ISO report date")

    commission = commands.add_parser("commission", help="custom ware commissions")
    commission_sub = commission.add_subparsers(dest="subcommand", required=True)
    add = commission_sub.add_parser("add", help="quote a commission")
    add.add_argument("code")
    add.add_argument("--member", required=True, help="maker code or id")
    add.add_argument("--client", required=True, help="client name")
    add.add_argument("--client-email", default="")
    add.add_argument("--description", required=True)
    add.add_argument("--clay", required=True, help="clay code or id")
    add.add_argument("--glaze", default="", help="glaze code or id")
    add.add_argument(
        "--form",
        default="mug",
        choices=[
            "mug",
            "bowl",
            "plate",
            "vase",
            "teapot",
            "tile",
            "sculpture",
            "other",
        ],
    )
    add.add_argument("--quantity", type=int, default=1)
    add.add_argument("--quote", required=True, help="dollars")
    add.add_argument("--food", action="store_true", help="food ware")
    add.add_argument("--due", required=True, help="ISO due date")
    add.add_argument("--on", default="", help="ISO quoted date")
    sub = commission_sub.add_parser("show", help="show one commission")
    sub.add_argument("ref", help="commission code or id")
    listing = commission_sub.add_parser("list", help="list commissions")
    listing.add_argument("--status", default="")
    listing.add_argument("--member", default="")
    for action in ("accept", "start", "ready", "deliver", "cancel"):
        sub = commission_sub.add_parser(action, help=f"{action} a commission")
        sub.add_argument("ref", help="commission code or id")
        sub.add_argument("--on", default="", help="ISO date")
    sub = commission_sub.add_parser("link-piece", help="link made ware")
    sub.add_argument("ref", help="commission code or id")
    sub.add_argument("--piece", required=True, help="piece code or id")
    sub.add_argument("--on", default="", help="ISO date")
    sub = commission_sub.add_parser("unlink-piece", help="unlink ware")
    sub.add_argument("ref", help="commission code or id")
    sub.add_argument("--piece", required=True, help="piece code or id")
    sub = commission_sub.add_parser("overdue", help="live commissions past due")
    sub.add_argument("--on", default="", help="ISO report date")
    sub = commission_sub.add_parser("pipeline", help="order-book summary")
    sub.add_argument("--on", default="", help="ISO report date")
    sub = commission_sub.add_parser("workload", help="a maker's live work")
    sub.add_argument("--member", required=True, help="member code or id")
    sub.add_argument("--on", default="", help="ISO report date")

    material = commands.add_parser("material", help="materials stock")
    material_sub = material.add_subparsers(dest="subcommand", required=True)
    add = material_sub.add_parser("add", help="register a material")
    add.add_argument("code")
    add.add_argument("--name", required=True)
    add.add_argument(
        "--kind",
        default="glaze_ingredient",
        choices=["clay", "glaze_ingredient", "chemical", "other"],
    )
    add.add_argument(
        "--hazard",
        default="none",
        choices=["none", "silica", "toxic", "corrosive"],
    )
    add.add_argument("--supplier", default="")
    add.add_argument("--reorder", type=int, default=0, help="grams")
    add.add_argument("--clay", default="", help="linked clay code or id")
    sub = material_sub.add_parser("show", help="show one material")
    sub.add_argument("ref", help="material code or id")
    listing = material_sub.add_parser("list", help="list materials")
    listing.add_argument("--kind", default="")
    listing.add_argument("--status", default="")
    listing.add_argument("--hazard", default="")
    sub = material_sub.add_parser("discontinue", help="discontinue a material")
    sub.add_argument("ref", help="material code or id")
    for action in ("purchase", "consume", "waste", "adjust"):
        sub = material_sub.add_parser(action, help=f"{action} stock")
        sub.add_argument("ref", help="material code or id")
        sub.add_argument("--grams", type=int, required=True)
        sub.add_argument("--cost-per-kg", default="", help="dollars per kg")
        sub.add_argument("--reference", default="")
        sub.add_argument("--note", default="")
        sub.add_argument("--on", default="", help="ISO date")
        sub.add_argument(
            "--safety-ack",
            action="store_true",
            help="acknowledge hazard handling rules",
        )
    sub = material_sub.add_parser("stocktake", help="reconcile to a count")
    sub.add_argument("ref", help="material code or id")
    sub.add_argument("--counted", type=int, required=True, help="grams counted")
    sub.add_argument("--note", default="")
    sub.add_argument("--on", default="", help="ISO date")
    sub = material_sub.add_parser("movements", help="stock movement ledger")
    sub.add_argument("ref", help="material code or id")
    sub.add_argument("--limit", type=int, default=50)
    sub = material_sub.add_parser("mix-glaze", help="mix a glaze batch from stock")
    sub.add_argument("--glaze", required=True, help="glaze code or id")
    sub.add_argument("--grams", type=int, required=True)
    sub.add_argument("--on", default="", help="ISO date")
    sub.add_argument("--safety-ack", action="store_true")
    sub = material_sub.add_parser("reorder", help="materials to reorder")
    sub.add_argument("--on", default="", help="ISO report date")
    material_sub.add_parser("summary", help="stock value summary")

    reclaim = commands.add_parser("reclaim", help="reclaim clay batches")
    reclaim_sub = reclaim.add_subparsers(dest="subcommand", required=True)
    add = reclaim_sub.add_parser("add", help="start a reclaim batch")
    add.add_argument("code")
    add.add_argument("--clay", required=True, help="clay code or id")
    add.add_argument(
        "--source",
        default="mixed",
        choices=["trimmings", "failed_pieces", "slop", "mixed"],
    )
    add.add_argument("--target-moisture", type=float, default=22.0)
    add.add_argument("--on", default="", help="ISO date")
    sub = reclaim_sub.add_parser("show", help="show one batch")
    sub.add_argument("ref", help="batch code or id")
    listing = reclaim_sub.add_parser("list", help="list batches")
    listing.add_argument("--status", default="")
    listing.add_argument("--clay", default="")
    sub = reclaim_sub.add_parser("contribute", help="add scrap to a batch")
    sub.add_argument("ref", help="batch code or id")
    sub.add_argument("--grams", type=int, default=0)
    sub.add_argument("--piece", default="", help="failed piece code or id")
    sub.add_argument("--note", default="")
    sub.add_argument("--on", default="", help="ISO date")
    sub = reclaim_sub.add_parser("moisture", help="record a moisture reading")
    sub.add_argument("ref", help="batch code or id")
    sub.add_argument("--moisture", type=float, required=True)
    sub.add_argument("--wet-grams", type=int, default=0)
    sub.add_argument("--on", default="", help="ISO date")
    for action in ("slake", "dry", "wedge", "ready", "discard"):
        sub = reclaim_sub.add_parser(action, help=f"{action} a batch")
        sub.add_argument("ref", help="batch code or id")
        sub.add_argument("--note", default="")
        sub.add_argument("--on", default="", help="ISO date")
    sub = reclaim_sub.add_parser("use", help="draw ready reclaim")
    sub.add_argument("ref", help="batch code or id")
    sub.add_argument("--member", required=True)
    sub.add_argument("--grams", type=int, required=True)
    sub.add_argument("--purpose", default="")
    sub.add_argument("--on", default="", help="ISO date")
    sub = reclaim_sub.add_parser("contributions", help="batch contributions")
    sub.add_argument("ref", help="batch code or id")
    sub = reclaim_sub.add_parser("blend", help="check blending two batches")
    sub.add_argument("ref", help="batch code or id")
    sub.add_argument("--other", required=True, help="other batch code or id")
    sub = reclaim_sub.add_parser("stale", help="batches stuck in a stage")
    sub.add_argument("--on", default="", help="ISO report date")
    reclaim_sub.add_parser("summary", help="reclaim summary")

    maintenance = commands.add_parser("maintenance", help="maintenance tasks")
    maint_sub = maintenance.add_subparsers(dest="subcommand", required=True)
    add = maint_sub.add_parser("add", help="schedule a task")
    add.add_argument("code")
    add.add_argument("--title", required=True)
    add.add_argument(
        "--target-kind",
        default="studio",
        choices=["kiln", "resource", "shelf", "studio"],
    )
    add.add_argument("--target", default="", help="target code")
    add.add_argument(
        "--kind",
        default="preventive",
        choices=["preventive", "repair", "inspection"],
    )
    add.add_argument("--due", default="", help="ISO due date")
    add.add_argument("--interval-days", type=int, default=0)
    add.add_argument("--downtime", action="store_true")
    add.add_argument("--notes", default="")
    add.add_argument("--on", default="", help="ISO date")
    sub = maint_sub.add_parser("show", help="show one task")
    sub.add_argument("ref", help="task code or id")
    listing = maint_sub.add_parser("list", help="list tasks")
    listing.add_argument("--status", default="")
    listing.add_argument("--target-kind", default="")
    listing.add_argument("--target", default="")
    listing.add_argument("--kind", default="")
    sub = maint_sub.add_parser("start", help="start a task")
    sub.add_argument("ref", help="task code or id")
    sub.add_argument("--on", default="", help="ISO date")
    sub = maint_sub.add_parser("complete", help="complete a task")
    sub.add_argument("ref", help="task code or id")
    sub.add_argument("--cost", default="", help="dollars spent")
    sub.add_argument("--notes", default="")
    sub.add_argument("--on", default="", help="ISO date")
    sub = maint_sub.add_parser("cancel", help="cancel a task")
    sub.add_argument("ref", help="task code or id")
    sub.add_argument("--note", required=True)
    sub = maint_sub.add_parser("overdue", help="overdue and upcoming tasks")
    sub.add_argument("--within-days", type=int, default=0)
    sub.add_argument("--on", default="", help="ISO report date")
    maint_sub.add_parser("summary", help="maintenance summary")

    safety = commands.add_parser("safety", help="studio safety checks")
    safety_sub = safety.add_subparsers(dest="subcommand", required=True)
    sub = safety_sub.add_parser("record", help="record a safety check")
    sub.add_argument(
        "--area",
        required=True,
        choices=["kiln_room", "glaze_room", "studio", "chemical_store"],
    )
    sub.add_argument(
        "--kind",
        required=True,
        choices=[
            "ventilation",
            "dust_control",
            "respirator",
            "chemical_storage",
            "fire_extinguisher",
            "eyewash",
        ],
    )
    sub.add_argument("--result", required=True, choices=["pass", "fail"])
    sub.add_argument("--notes", default="")
    sub.add_argument("--on", default="", help="ISO date")
    listing = safety_sub.add_parser("list", help="list safety checks")
    listing.add_argument("--area", default="")
    listing.add_argument("--kind", default="")
    listing.add_argument("--result", default="")
    sub = safety_sub.add_parser("compliance", help="overdue safety checks")
    sub.add_argument("--all", action="store_true", help="show every pair")
    sub.add_argument("--on", default="", help="ISO report date")
    sub = safety_sub.add_parser("summary", help="safety summary")
    sub.add_argument("--on", default="", help="ISO report date")
    sub = safety_sub.add_parser("chemical-add", help="register a chemical")
    sub.add_argument("code")
    sub.add_argument("--name", required=True)
    sub.add_argument(
        "--hazard",
        default="none",
        choices=["silica", "toxic", "corrosive", "flammable", "oxidizer", "none"],
    )
    sub.add_argument(
        "--area",
        default="chemical_store",
        choices=["kiln_room", "glaze_room", "studio", "chemical_store"],
    )
    sub.add_argument("--material", default="", help="linked material code or id")
    sub.add_argument("--ppe", default="", help="protective equipment required")
    sub.add_argument("--max-grams", type=int, default=0, help="holding limit")
    sub.add_argument("--sds-filed", default="", help="ISO SDS filed date")
    sub.add_argument("--sds-expires", default="", help="ISO SDS expiry date")
    sub.add_argument("--notes", default="")
    sub = safety_sub.add_parser("chemical-show", help="show one chemical")
    sub.add_argument("ref", help="chemical code or id")
    sub.add_argument("--on", default="", help="ISO report date")
    listing = safety_sub.add_parser("chemical-list", help="list chemicals")
    listing.add_argument("--status", default="")
    listing.add_argument("--hazard", default="")
    listing.add_argument("--area", default="")
    listing.add_argument("--on", default="", help="ISO report date")
    for action in ("chemical-quarantine", "chemical-reactivate", "chemical-retire"):
        sub = safety_sub.add_parser(action, help=f"{action} a chemical")
        sub.add_argument("ref", help="chemical code or id")
        sub.add_argument("--note", required=True)
    sub = safety_sub.add_parser("chemical-sds", help="renew a chemical SDS")
    sub.add_argument("ref", help="chemical code or id")
    sub.add_argument("--filed", required=True, help="ISO filed date")
    sub.add_argument("--expires", default="", help="ISO expiry date")
    sub = safety_sub.add_parser("cleaning-record", help="log silica cleaning")
    sub.add_argument(
        "--area",
        required=True,
        choices=["kiln_room", "glaze_room", "studio", "chemical_store"],
    )
    sub.add_argument(
        "--method",
        default="wet_mop",
        choices=["wet_wipe", "wet_mop", "hepa_vacuum", "dry_sweep"],
    )
    sub.add_argument("--minutes", type=int, default=0)
    sub.add_argument("--notes", default="")
    sub.add_argument("--on", default="", help="ISO date")
    listing = safety_sub.add_parser("cleaning-list", help="cleaning log")
    listing.add_argument("--area", default="")
    listing.add_argument("--limit", type=int, default=50)
    sub = safety_sub.add_parser("cleaning-status", help="cleaning due per area")
    sub.add_argument("--on", default="", help="ISO report date")
    sub = safety_sub.add_parser("clearance", help="kiln-room ventilation clearance")
    sub.add_argument("--on", default="", help="ISO report date")
    sub = safety_sub.add_parser("attention", help="safety attention report")
    sub.add_argument("--on", default="", help="ISO report date")

    venue = commands.add_parser("venue", help="consignment venues")
    venue_sub = venue.add_subparsers(dest="subcommand", required=True)
    add = venue_sub.add_parser("add", help="register a venue")
    add.add_argument("code")
    add.add_argument("--name", required=True)
    add.add_argument(
        "--kind",
        default="gallery",
        choices=["gallery", "market", "shop", "exhibition"],
    )
    add.add_argument("--commission", type=float, default=40.0)
    add.add_argument("--contact", default="")
    sub = venue_sub.add_parser("show", help="show one venue")
    sub.add_argument("ref", help="venue code or id")
    listing = venue_sub.add_parser("list", help="list venues")
    listing.add_argument("--kind", default="")
    sub = venue_sub.add_parser("close", help="close a venue")
    sub.add_argument("ref", help="venue code or id")

    consignment = commands.add_parser("consignment", help="consigned ware")
    cons_sub = consignment.add_subparsers(dest="subcommand", required=True)
    sub = cons_sub.add_parser("add", help="consign a finished piece")
    sub.add_argument("--piece", required=True)
    sub.add_argument("--venue", required=True)
    sub.add_argument("--asking", default="", help="dollars")
    sub.add_argument("--on", default="", help="ISO date")
    sub = cons_sub.add_parser("show", help="show one consignment")
    sub.add_argument("id", type=int)
    listing = cons_sub.add_parser("list", help="list consignments")
    listing.add_argument("--status", default="")
    listing.add_argument("--venue", default="")
    listing.add_argument("--member", default="")
    sub = cons_sub.add_parser("sell", help="record a venue sale")
    sub.add_argument("id", type=int)
    sub.add_argument("--price", default="", help="dollars")
    sub.add_argument("--on", default="", help="ISO date")
    for action in ("return", "lost"):
        sub = cons_sub.add_parser(action, help=f"{action} a consignment")
        sub.add_argument("id", type=int)
        sub.add_argument("--note", default="")
        sub.add_argument("--on", default="", help="ISO date")
    sub = cons_sub.add_parser("settle", help="settle a sold consignment")
    sub.add_argument("id", type=int)
    sub.add_argument("--on", default="", help="ISO date")
    sub = cons_sub.add_parser("rotation", help="consignments due rotation")
    sub.add_argument("--on", default="", help="ISO report date")
    cons_sub.add_parser("payouts", help="payouts owed to makers")

    sale = commands.add_parser("sale", help="retail sales")
    sale_sub = sale.add_subparsers(dest="subcommand", required=True)
    sub = sale_sub.add_parser("record", help="record a retail sale")
    sub.add_argument("--piece", required=True)
    sub.add_argument("--buyer", required=True)
    sub.add_argument("--price", default="", help="dollars")
    sub.add_argument("--discount", type=float, default=0.0)
    sub.add_argument("--method", default="card", choices=["cash", "card", "transfer"])
    sub.add_argument("--on", default="", help="ISO date")
    sub = sale_sub.add_parser("show", help="show one sale")
    sub.add_argument("id", type=int)
    listing = sale_sub.add_parser("list", help="list retail sales")
    listing.add_argument("--member", default="")
    sub = sale_sub.add_parser("refund", help="refund a retail sale")
    sub.add_argument("id", type=int)
    sub.add_argument("--note", required=True)
    sub.add_argument("--on", default="", help="ISO date")
    sub = sale_sub.add_parser("summary", help="sales summary")
    sub.add_argument("--since", default="", help="ISO date")
    sub.add_argument("--until", default="", help="ISO date")

    tile = commands.add_parser("tile", help="glaze test tiles")
    tile_sub = tile.add_subparsers(dest="subcommand", required=True)
    add = tile_sub.add_parser("add", help="make a test tile")
    add.add_argument("code")
    add.add_argument("--glaze", required=True)
    add.add_argument("--clay", required=True)
    add.add_argument("--piece", default="")
    add.add_argument("--coats", type=int, default=2)
    add.add_argument(
        "--method",
        default="dip",
        choices=["dip", "pour", "brush", "spray"],
    )
    add.add_argument("--cone", default="", help="target cone, e.g. 6")
    add.add_argument(
        "--atmosphere",
        default="oxidation",
        choices=["oxidation", "reduction", "neutral"],
    )
    add.add_argument("--notes", default="")
    add.add_argument("--on", default="", help="ISO date made")
    sub = tile_sub.add_parser("show", help="show one tile")
    sub.add_argument("ref", help="tile code or id")
    listing = tile_sub.add_parser("list", help="list test tiles")
    listing.add_argument("--status", default="")
    listing.add_argument("--glaze", default="")
    listing.add_argument("--clay", default="")
    sub = tile_sub.add_parser("bisque", help="bisque-fire a tile")
    sub.add_argument("ref", help="tile code or id")
    sub.add_argument("--on", default="", help="ISO date")
    sub = tile_sub.add_parser("glaze", help="apply glaze to a tile")
    sub.add_argument("ref", help="tile code or id")
    sub.add_argument("--coats", type=int, default=0)
    sub.add_argument(
        "--method", default="", choices=["", "dip", "pour", "brush", "spray"]
    )
    sub.add_argument("--on", default="", help="ISO date")
    sub = tile_sub.add_parser("fire", help="glaze-fire a tile")
    sub.add_argument("ref", help="tile code or id")
    sub.add_argument("--firing", default="", help="firing code or id")
    sub.add_argument(
        "--atmosphere",
        default="",
        choices=["", "oxidation", "reduction", "neutral"],
    )
    sub.add_argument("--on", default="", help="ISO date")
    sub = tile_sub.add_parser("assess", help="assess a fired tile")
    sub.add_argument("ref", help="tile code or id")
    sub.add_argument("--rating", type=int, required=True, help="1-10")
    sub.add_argument("--colour", default="")
    sub.add_argument(
        "--surface",
        default="",
        choices=["", "gloss", "satin", "matte", "crystalline", "dry"],
    )
    sub.add_argument(
        "--food-safety",
        default="untested",
        choices=["pass", "fail", "untested"],
    )
    sub.add_argument(
        "--defect",
        action="append",
        default=[],
        help="kind[:severity], repeatable, e.g. crawling:major",
    )
    sub.add_argument("--notes", default="")
    sub.add_argument("--on", default="", help="ISO date")
    sub = tile_sub.add_parser("discard", help="discard a tile")
    sub.add_argument("ref", help="tile code or id")
    sub.add_argument("--note", required=True)
    sub.add_argument("--on", default="", help="ISO date")
    sub = tile_sub.add_parser("compare", help="compare tiles for a glaze")
    sub.add_argument("--glaze", required=True)
    sub = tile_sub.add_parser("best", help="best passing tile for a glaze")
    sub.add_argument("--glaze", required=True)
    sub.add_argument("--clay", default="")
    tile_sub.add_parser("untested", help="glazes with no passing tile")
    sub = tile_sub.add_parser("defects", help="defect rates")
    sub.add_argument("--glaze", default="")
    sub = tile_sub.add_parser("approval", help="glaze approval verdict")
    sub.add_argument("ref", help="glaze code or id")

    exhibition = commands.add_parser("exhibition", help="exhibitions and markets")
    exh_sub = exhibition.add_subparsers(dest="subcommand", required=True)
    add = exh_sub.add_parser("add", help="schedule an event")
    add.add_argument("code")
    add.add_argument("--name", required=True)
    add.add_argument(
        "--kind", default="exhibition", choices=["exhibition", "market", "fair"]
    )
    add.add_argument("--location", default="")
    add.add_argument("--starts", required=True, help="ISO start date")
    add.add_argument("--ends", required=True, help="ISO end date")
    add.add_argument("--deadline", required=True, help="ISO entry deadline")
    add.add_argument("--fee", default="", help="entry fee in dollars")
    add.add_argument("--capacity", type=int, default=50)
    sub = exh_sub.add_parser("show", help="show one event")
    sub.add_argument("ref", help="exhibition code or id")
    listing = exh_sub.add_parser("list", help="list events")
    listing.add_argument("--status", default="")
    listing.add_argument("--kind", default="")
    for action in ("close", "cancel"):
        sub = exh_sub.add_parser(action, help=f"{action} an event")
        sub.add_argument("ref", help="exhibition code or id")
    sub = exh_sub.add_parser("report", help="event report")
    sub.add_argument("ref", help="exhibition code or id")

    entry = commands.add_parser("entry", help="exhibition entries")
    entry_sub = entry.add_subparsers(dest="subcommand", required=True)
    sub = entry_sub.add_parser("enter", help="enter a finished piece")
    sub.add_argument("--exhibition", required=True)
    sub.add_argument("--piece", required=True)
    sub.add_argument("--member", default="", help="maker (must own the piece)")
    sub.add_argument("--on", default="", help="ISO date")
    sub = entry_sub.add_parser("show", help="show one entry")
    sub.add_argument("id", type=int)
    listing = entry_sub.add_parser("list", help="list entries")
    listing.add_argument("--exhibition", default="")
    listing.add_argument("--status", default="")
    listing.add_argument("--member", default="")
    sub = entry_sub.add_parser("decide", help="jury decision on an entry")
    sub.add_argument("id", type=int)
    sub.add_argument(
        "--decision",
        required=True,
        choices=["accepted", "rejected", "waitlisted"],
    )
    sub.add_argument("--note", default="")
    sub.add_argument("--on", default="", help="ISO date")
    for action in ("withdraw", "check-in", "check-out"):
        sub = entry_sub.add_parser(action, help=f"{action} an entry")
        sub.add_argument("id", type=int)
        sub.add_argument("--on", default="", help="ISO date")
    sub = entry_sub.add_parser("award", help="award an exhibited piece")
    sub.add_argument("id", type=int)
    sub.add_argument("--award", required=True)

    furniture_cmd = commands.add_parser("furniture", help="kiln furniture")
    furn_sub = furniture_cmd.add_subparsers(dest="subcommand", required=True)
    add = furn_sub.add_parser("add", help="register kiln furniture")
    add.add_argument("code")
    add.add_argument(
        "--kind",
        default="shelf",
        choices=["shelf", "post", "stilt", "cookie", "saggar", "setter"],
    )
    add.add_argument(
        "--material",
        default="cordierite",
        choices=["cordierite", "silicon_carbide", "alumina", "mullite"],
    )
    add.add_argument("--kiln", default="", help="dedicated kiln code or id")
    add.add_argument("--diameter", type=int, default=0, help="mm (boards)")
    add.add_argument("--height", type=int, default=15, help="thickness/post mm")
    add.add_argument("--max-cone", default="10")
    add.add_argument("--wash-interval", type=int, default=10, help="firings")
    add.add_argument("--cost", default="", help="dollars")
    add.add_argument("--on", default="", help="ISO purchased date")
    sub = furn_sub.add_parser("show", help="show one item")
    sub.add_argument("ref", help="furniture code or id")
    listing = furn_sub.add_parser("list", help="list furniture")
    listing.add_argument("--kind", default="")
    listing.add_argument("--status", default="")
    listing.add_argument("--condition", default="")
    listing.add_argument("--kiln", default="")
    sub = furn_sub.add_parser("wash", help="apply a kiln-wash coat")
    sub.add_argument("ref", help="furniture code or id")
    sub.add_argument("--on", default="", help="ISO date")
    sub = furn_sub.add_parser("condition", help="record condition/damage")
    sub.add_argument("ref", help="furniture code or id")
    sub.add_argument(
        "--condition",
        required=True,
        choices=["good", "warped", "cracked", "glaze_drip"],
    )
    sub.add_argument("--note", default="")
    sub = furn_sub.add_parser("retire", help="retire furniture")
    sub.add_argument("ref", help="furniture code or id")
    sub = furn_sub.add_parser("assign", help="assign to a load shelf")
    sub.add_argument("ref", help="furniture code or id")
    sub.add_argument("--load", required=True, help="load code or id")
    sub.add_argument("--shelf", type=int, default=1)
    sub.add_argument("--note", default="")
    sub.add_argument("--on", default="", help="ISO date")
    sub = furn_sub.add_parser("return", help="return to the rack")
    sub.add_argument("ref", help="furniture code or id")
    sub.add_argument("--on", default="", help="ISO date")
    sub = furn_sub.add_parser("load", help="furniture assigned to a load")
    sub.add_argument("--load", required=True, help="load code or id")
    sub = furn_sub.add_parser("stack", help="stack height report for a load")
    sub.add_argument("--load", required=True, help="load code or id")
    furn_sub.add_parser("wash-due", help="furniture due a rewash")
    furn_sub.add_parser("summary", help="furniture summary")

    plan = commands.add_parser("plan", help="membership plans")
    plan_sub = plan.add_subparsers(dest="subcommand", required=True)
    add = plan_sub.add_parser("add", help="create a membership plan")
    add.add_argument("code")
    add.add_argument("--name", required=True)
    add.add_argument("--monthly", required=True, help="dollars per month")
    add.add_argument("--included-minutes", type=int, default=0)
    add.add_argument("--shelf-discount", type=float, default=0.0, help="percent")
    add.add_argument("--firing-discount", type=float, default=0.0, help="percent")
    add.add_argument("--guest-passes", type=int, default=0)
    sub = plan_sub.add_parser("show", help="show one plan")
    sub.add_argument("ref", help="plan code or id")
    listing = plan_sub.add_parser("list", help="list plans")
    listing.add_argument("--status", default="")
    sub = plan_sub.add_parser("retire", help="retire a plan for new enrolments")
    sub.add_argument("ref", help="plan code or id")

    membership = commands.add_parser("membership", help="memberships and dues")
    mem_sub = membership.add_subparsers(dest="subcommand", required=True)
    sub = mem_sub.add_parser("enrol", help="enrol a member on a plan")
    sub.add_argument("--member", required=True)
    sub.add_argument("--plan", required=True)
    sub.add_argument("--on", default="", help="ISO start date")
    sub = mem_sub.add_parser("show", help="show a membership")
    sub.add_argument("id", type=int, nargs="?", default=0)
    sub.add_argument("--member", default="", help="live membership of a member")
    listing = mem_sub.add_parser("list", help="list memberships")
    listing.add_argument("--status", default="")
    listing.add_argument("--plan", default="")
    sub = mem_sub.add_parser("freeze", help="freeze a membership")
    sub.add_argument("id", type=int)
    sub.add_argument("--until", required=True, help="ISO date dues resume")
    sub.add_argument("--on", default="", help="ISO freeze start")
    sub.add_argument("--reason", default="")
    for action in ("unfreeze", "end"):
        sub = mem_sub.add_parser(action, help=f"{action} a membership")
        sub.add_argument("id", type=int)
        sub.add_argument("--on", default="", help="ISO date")
    sub = mem_sub.add_parser("change-plan", help="move to another plan")
    sub.add_argument("id", type=int)
    sub.add_argument("--plan", required=True)
    sub.add_argument("--on", default="", help="ISO date")
    sub = mem_sub.add_parser("charge", help="generate one period's dues")
    sub.add_argument("id", type=int)
    sub.add_argument("--period", required=True, help="YYYY-MM")
    sub = mem_sub.add_parser("generate", help="generate dues for everyone")
    sub.add_argument("--period", required=True, help="YYYY-MM")
    listing = mem_sub.add_parser("charges", help="list dues charges")
    listing.add_argument("--status", default="")
    listing.add_argument("--period", default="")
    sub = mem_sub.add_parser("invoice-charge", help="invoice a due charge")
    sub.add_argument("id", type=int)
    sub = mem_sub.add_parser("waive-charge", help="waive a due charge")
    sub.add_argument("id", type=int)
    sub.add_argument("--note", required=True, help="waive reason")
    sub = mem_sub.add_parser("arrears", help="members owing dues")
    sub.add_argument("--on", default="", help="ISO report date")
    sub = mem_sub.add_parser("statement", help="a member's dues statement")
    sub.add_argument("--member", required=True)
    sub = mem_sub.add_parser("entitlements", help="plan use in a period")
    sub.add_argument("--member", required=True)
    sub.add_argument("--period", required=True, help="YYYY-MM")
    mem_sub.add_parser("summary", help="membership summary")

    bucket = commands.add_parser("bucket", help="glaze buckets")
    bucket_sub = bucket.add_subparsers(dest="subcommand", required=True)
    add = bucket_sub.add_parser("add", help="mix a glaze bucket")
    add.add_argument("code")
    add.add_argument("--glaze", required=True)
    add.add_argument("--capacity-ml", type=int, required=True)
    add.add_argument("--volume-ml", type=int, required=True)
    add.add_argument("--target-sg", type=float, default=1.45)
    add.add_argument("--sg", type=float, default=0.0)
    add.add_argument("--sieve-days", type=int, default=14)
    add.add_argument("--on", default="", help="ISO mixed date")
    add.add_argument("--notes", default="")
    sub = bucket_sub.add_parser("show", help="show one bucket and its events")
    sub.add_argument("ref", help="bucket code or id")
    sub.add_argument("--on", default="", help="ISO report date")
    listing = bucket_sub.add_parser("list", help="list buckets")
    listing.add_argument("--status", default="")
    listing.add_argument("--glaze", default="")
    listing.add_argument("--on", default="", help="ISO report date")
    sub = bucket_sub.add_parser("sieve", help="sieve a bucket")
    sub.add_argument("ref")
    sub.add_argument("--sg", type=float, default=0.0)
    sub.add_argument("--on", default="")
    sub.add_argument("--note", default="")
    sub = bucket_sub.add_parser("adjust", help="thin or flocculate a bucket")
    sub.add_argument("ref")
    sub.add_argument("--kind", required=True, choices=["water", "flocculant"])
    sub.add_argument("--sg", type=float, required=True)
    sub.add_argument("--water-ml", type=int, default=0)
    sub.add_argument("--on", default="")
    sub.add_argument("--note", default="")
    sub = bucket_sub.add_parser("top-up", help="mix fresh glaze in")
    sub.add_argument("ref")
    sub.add_argument("--volume-ml", type=int, required=True)
    sub.add_argument("--sg", type=float, default=0.0)
    sub.add_argument("--on", default="")
    sub.add_argument("--note", default="")
    sub = bucket_sub.add_parser("dip", help="dip a bisque-fired piece")
    sub.add_argument("ref")
    sub.add_argument("--piece", required=True)
    sub.add_argument("--coats", type=int, default=1)
    sub.add_argument("--on", default="")
    sub.add_argument("--note", default="")
    for action, help_text in (
        ("contaminate", "take a bucket out of service"),
        ("clear", "return a contaminated bucket to service"),
        ("retire", "retire a bucket"),
    ):
        sub = bucket_sub.add_parser(action, help=help_text)
        sub.add_argument("ref")
        sub.add_argument(
            "--note",
            default="" if action == "retire" else None,
            required=action != "retire",
        )
        sub.add_argument("--on", default="")
    sub = bucket_sub.add_parser("attention", help="buckets needing work")
    sub.add_argument("--on", default="", help="ISO report date")
    sub = bucket_sub.add_parser("summary", help="bucket summary")
    sub.add_argument("--on", default="", help="ISO report date")

    costing_cmd = commands.add_parser("costing", help="ware costing and pricing")
    cost_sub = costing_cmd.add_subparsers(dest="subcommand", required=True)
    add = cost_sub.add_parser("add", help="draft a cost sheet for a piece")
    add.add_argument("--piece", required=True)
    add.add_argument("--labour-minutes", type=int, default=0)
    add.add_argument("--labour-rate", default="0", help="dollars per hour")
    add.add_argument("--glaze-cost", default="0", help="dollars per litre")
    add.add_argument("--coats", type=int, default=2)
    add.add_argument("--wastage", type=float, default=10.0, help="percent")
    add.add_argument("--other", default="0", help="dollars")
    add.add_argument("--other-note", default="")
    add.add_argument("--overhead", type=float, default=15.0, help="percent")
    add.add_argument("--markup", type=float, default=100.0, help="percent")
    add.add_argument("--on", default="", help="ISO costing date")
    sub = cost_sub.add_parser("show", help="show one cost sheet")
    sub.add_argument("id", type=int)
    listing = cost_sub.add_parser("list", help="list cost sheets")
    listing.add_argument("--status", default="")
    listing.add_argument("--piece", default="")
    listing.add_argument("--member", default="")
    for action, help_text in (
        ("finalise", "lock a draft cost sheet"),
        ("discard", "discard a draft cost sheet"),
        ("apply-price", "set the piece price from a final sheet"),
    ):
        sub = cost_sub.add_parser(action, help=help_text)
        sub.add_argument("id", type=int)
    cost_sub.add_parser("underpriced", help="finished ware priced too low")
    cost_sub.add_parser("margins", help="sold ware margin against cost")
    cost_sub.add_parser("summary", help="costing summary")

    gift = commands.add_parser("gift-card", help="gift cards and studio credit")
    gift_sub = gift.add_subparsers(dest="subcommand", required=True)
    add = gift_sub.add_parser("issue", help="issue a gift card")
    add.add_argument("code")
    add.add_argument("--amount", required=True, help="dollars")
    add.add_argument("--purchaser", default="", help="member code or id")
    add.add_argument("--recipient", default="")
    add.add_argument("--on", default="", help="ISO issued date")
    add.add_argument("--valid-days", type=int, default=365)
    add.add_argument("--expires", default="", help="ISO expiry date")
    add.add_argument("--invoice", action="store_true", help="invoice the purchaser")
    sub = gift_sub.add_parser("show", help="show one card and its events")
    sub.add_argument("ref", help="card code or id")
    sub.add_argument("--on", default="", help="ISO report date")
    listing = gift_sub.add_parser("list", help="list gift cards")
    listing.add_argument("--status", default="")
    listing.add_argument("--purchaser", default="")
    listing.add_argument("--on", default="", help="ISO report date")
    sub = gift_sub.add_parser("redeem", help="pay an invoice from a card")
    sub.add_argument("ref")
    sub.add_argument("--invoice", type=int, required=True)
    sub.add_argument("--amount", default="", help="dollars (default: lesser balance)")
    sub.add_argument("--on", default="")
    sub.add_argument("--note", default="")
    sub = gift_sub.add_parser("refund", help="credit a refund back to a card")
    sub.add_argument("ref")
    sub.add_argument("--amount", required=True, help="dollars")
    sub.add_argument("--note", required=True)
    sub.add_argument("--on", default="")
    sub = gift_sub.add_parser("transfer", help="transfer a card to someone")
    sub.add_argument("ref")
    sub.add_argument("--recipient", required=True)
    sub.add_argument("--on", default="")
    sub = gift_sub.add_parser("void", help="void an unspent card")
    sub.add_argument("ref")
    sub.add_argument("--note", required=True)
    sub.add_argument("--on", default="")
    sub = gift_sub.add_parser("expire", help="sweep cards past expiry")
    sub.add_argument("--on", default="", help="ISO sweep date")
    sub = gift_sub.add_parser("liability", help="outstanding card liability")
    sub.add_argument("--on", default="", help="ISO report date")

    delivery = commands.add_parser("delivery", help="supplier deliveries")
    del_sub = delivery.add_subparsers(dest="subcommand", required=True)
    add = del_sub.add_parser("add", help="draft a supplier delivery")
    add.add_argument("code")
    add.add_argument("--supplier", required=True)
    add.add_argument("--reference", default="", help="invoice/order reference")
    add.add_argument("--expected", default="", help="ISO expected date")
    add.add_argument("--notes", default="")
    sub = del_sub.add_parser("add-line", help="add a lot line to a draft")
    sub.add_argument("ref", help="delivery code or id")
    sub.add_argument("--material", required=True, help="material code or id")
    sub.add_argument("--lot", required=True, help="supplier lot code")
    sub.add_argument("--grams", type=int, required=True)
    sub.add_argument("--damaged", type=int, default=0, help="damaged grams")
    sub.add_argument("--cost-per-kg", default="", help="dollars per kg")
    sub.add_argument("--expires", default="", help="ISO lot expiry date")
    sub = del_sub.add_parser("show", help="show one delivery")
    sub.add_argument("ref", help="delivery code or id")
    listing = del_sub.add_parser("list", help="list deliveries")
    listing.add_argument("--status", default="")
    listing.add_argument("--supplier", default="")
    sub = del_sub.add_parser("receive", help="receive a draft into stock")
    sub.add_argument("ref", help="delivery code or id")
    sub.add_argument("--on", default="", help="ISO received date")
    sub = del_sub.add_parser("reject", help="reject a draft delivery")
    sub.add_argument("ref", help="delivery code or id")
    sub.add_argument("--note", required=True)
    sub = del_sub.add_parser("summary", help="receiving and lot summary")
    sub.add_argument("--on", default="", help="ISO report date")

    lot = commands.add_parser("lot", help="material lots and expiry")
    lot_sub = lot.add_subparsers(dest="subcommand", required=True)
    listing = lot_sub.add_parser("list", help="list material lots")
    listing.add_argument("--material", default="")
    listing.add_argument("--state", default="")
    listing.add_argument("--on", default="", help="ISO report date")
    sub = lot_sub.add_parser("expiring", help="lots expiring soon")
    sub.add_argument("--within", type=int, default=60, help="days")
    sub.add_argument("--on", default="", help="ISO report date")
    sub = lot_sub.add_parser("write-off", help="waste the rest of a lot")
    sub.add_argument("lot_id", type=int)
    sub.add_argument("--note", required=True)
    sub.add_argument("--on", default="", help="ISO date")

    stocktake = commands.add_parser("stocktake", help="stocktake sessions")
    st_sub = stocktake.add_subparsers(dest="subcommand", required=True)
    add = st_sub.add_parser("start", help="open a stocktake session")
    add.add_argument("code")
    add.add_argument("--on", default="", help="ISO start date")
    add.add_argument("--notes", default="")
    sub = st_sub.add_parser("count", help="count one material")
    sub.add_argument("ref", help="stocktake code or id")
    sub.add_argument("--material", required=True, help="material code or id")
    sub.add_argument("--counted", type=int, required=True, help="grams counted")
    sub.add_argument("--reason", default="", help="required for a variance")
    sub.add_argument("--on", default="", help="ISO count date")
    sub = st_sub.add_parser("show", help="show one stocktake")
    sub.add_argument("ref", help="stocktake code or id")
    listing = st_sub.add_parser("list", help="list stocktakes")
    listing.add_argument("--status", default="")
    sub = st_sub.add_parser("close", help="post variances and close")
    sub.add_argument("ref", help="stocktake code or id")
    sub.add_argument("--on", default="", help="ISO closing date")
    sub = st_sub.add_parser("cancel", help="cancel an open stocktake")
    sub.add_argument("ref", help="stocktake code or id")
    sub.add_argument("--note", required=True)

    repair = commands.add_parser("repair", help="ware repair and restoration")
    rep_sub = repair.add_subparsers(dest="subcommand", required=True)
    add = rep_sub.add_parser("add", help="assess broken or flawed ware")
    add.add_argument("code")
    add.add_argument("--member", default="", help="member code or id")
    add.add_argument("--customer", default="", help="walk-in customer name")
    add.add_argument("--contact", default="", help="phone or email")
    add.add_argument("--piece", default="", help="studio piece code or id")
    add.add_argument("--description", required=True)
    add.add_argument(
        "--damage",
        required=True,
        choices=[
            "chip",
            "crack",
            "break",
            "shatter",
            "glaze_crawl",
            "pinholing",
            "crazing",
            "underfired",
        ],
    )
    add.add_argument(
        "--severity",
        default="minor",
        choices=["minor", "moderate", "severe"],
    )
    add.add_argument("--food-ware", action="store_true")
    add.add_argument("--clay-cone-max", default="", help="declared clay top cone")
    add.add_argument("--on", default="", help="ISO assessed date")
    add.add_argument("--notes", default="")
    sub = rep_sub.add_parser("show", help="show one repair job")
    sub.add_argument("ref", help="repair code or id")
    sub.add_argument("--on", default="", help="ISO report date")
    listing = rep_sub.add_parser("list", help="list repair jobs")
    listing.add_argument("--status", default="")
    listing.add_argument("--method", default="")
    sub = rep_sub.add_parser("quote", help="quote a compatible method")
    sub.add_argument("ref", help="repair code or id")
    sub.add_argument(
        "--method",
        required=True,
        choices=["kintsugi", "epoxy", "refire", "reglaze"],
    )
    sub.add_argument("--on", default="", help="ISO quote date")
    sub = rep_sub.add_parser("approve", help="accept quote; invoice deposit")
    sub.add_argument("ref", help="repair code or id")
    sub.add_argument(
        "--food-waiver",
        action="store_true",
        help="customer accepts ware is not food-safe after repair",
    )
    sub.add_argument("--on", default="", help="ISO date")
    for action, help_text in (
        ("start", "start bench work (deposit settled)"),
        ("cure", "begin curing"),
        ("collect", "hand settled repair back; warranty starts"),
        ("abandon", "ready ware uncollected 90 days"),
    ):
        sub = rep_sub.add_parser(action, help=help_text)
        sub.add_argument("ref", help="repair code or id")
        sub.add_argument("--on", default="", help="ISO date")
    sub = rep_sub.add_parser("decline", help="decline before approval")
    sub.add_argument("ref", help="repair code or id")
    sub.add_argument("--note", required=True)
    sub.add_argument("--on", default="", help="ISO date")
    sub = rep_sub.add_parser("pay", help="take a counter payment")
    sub.add_argument("ref", help="repair code or id")
    sub.add_argument("--amount", required=True, help="dollars")
    sub.add_argument("--on", default="", help="ISO date")
    sub = rep_sub.add_parser("material", help="record material used")
    sub.add_argument("ref", help="repair code or id")
    sub.add_argument("--material", required=True)
    sub.add_argument("--grams", type=int, default=0)
    sub.add_argument("--cost", default="", help="dollars")
    sub.add_argument("--billable", action="store_true")
    sub.add_argument("--on", default="", help="ISO date")
    sub = rep_sub.add_parser("qc", help="quality-check cured work")
    sub.add_argument("ref", help="repair code or id")
    qc_group = sub.add_mutually_exclusive_group(required=True)
    qc_group.add_argument("--pass", dest="passed", action="store_true")
    qc_group.add_argument("--fail", dest="passed", action="store_false")
    sub.add_argument("--note", default="")
    sub.add_argument("--on", default="", help="ISO date")
    sub = rep_sub.add_parser("warranty", help="open a warranty claim")
    sub.add_argument("ref", help="repair code or id")
    sub.add_argument("--note", required=True)
    sub.add_argument("--on", default="", help="ISO date")
    for action, help_text in (
        ("queue", "workshop queue by promise date"),
        ("overdue", "repairs past their promise"),
        ("warranty-report", "repairs under warranty and claims"),
        ("summary", "repair summary"),
    ):
        sub = rep_sub.add_parser(action, help=help_text)
        sub.add_argument("--on", default="", help="ISO report date")

    shipment = commands.add_parser("shipment", help="packing and shipping ware")
    ship_sub = shipment.add_subparsers(dest="subcommand", required=True)
    add = ship_sub.add_parser("add", help="draft a shipment")
    add.add_argument("code")
    add.add_argument("--member", required=True, help="paying member code or id")
    add.add_argument("--recipient", required=True)
    add.add_argument("--address", default="")
    add.add_argument("--city", default="")
    add.add_argument("--postcode", default="")
    add.add_argument("--country", default="")
    add.add_argument(
        "--zone",
        default="domestic",
        choices=["domestic", "regional", "international"],
    )
    add.add_argument(
        "--carrier",
        default="post",
        choices=["post", "courier", "freight", "pickup"],
    )
    add.add_argument(
        "--service",
        default="standard",
        choices=["standard", "express", "overnight"],
    )
    add.add_argument("--commission", default="", help="commission code or id")
    add.add_argument("--on", default="", help="ISO created date")
    add.add_argument("--notes", default="")
    sub = ship_sub.add_parser("show", help="show one shipment")
    sub.add_argument("ref", help="shipment code or id")
    sub.add_argument("--on", default="", help="ISO report date")
    listing = ship_sub.add_parser("list", help="list shipments")
    listing.add_argument("--status", default="")
    listing.add_argument("--carrier", default="")
    for action in ("add-piece", "remove-piece"):
        sub = ship_sub.add_parser(action, help=f"{action} on a draft")
        sub.add_argument("ref", help="shipment code or id")
        sub.add_argument("--piece", required=True, help="piece code or id")
    sub = ship_sub.add_parser("parcel", help="weigh, measure and price parcel")
    sub.add_argument("ref", help="shipment code or id")
    sub.add_argument("--weight-grams", type=int, required=True)
    sub.add_argument("--length-mm", type=int, required=True)
    sub.add_argument("--width-mm", type=int, required=True)
    sub.add_argument("--height-mm", type=int, required=True)
    sub.add_argument("--insured", default="", help="insured value in dollars")
    sub = ship_sub.add_parser("check", help="check off a packing material")
    sub.add_argument("ref", help="shipment code or id")
    sub.add_argument("--material", required=True)
    sub.add_argument("--on", default="", help="ISO date")
    for action, help_text in (
        ("pack", "mark packed (checklist complete)"),
        ("invoice", "invoice shipping once"),
        ("dispatch", "hand settled parcel to carrier"),
    ):
        sub = ship_sub.add_parser(action, help=help_text)
        sub.add_argument("ref", help="shipment code or id")
        sub.add_argument("--on", default="", help="ISO date")
    sub = ship_sub.add_parser("label", help="label with a tracking code")
    sub.add_argument("ref", help="shipment code or id")
    sub.add_argument("--tracking", required=True)
    sub.add_argument("--on", default="", help="ISO date")
    sub = ship_sub.add_parser("pay", help="take a counter payment")
    sub.add_argument("ref", help="shipment code or id")
    sub.add_argument("--amount", required=True, help="dollars")
    sub.add_argument("--on", default="", help="ISO date")
    sub = ship_sub.add_parser("tracking", help="record a carrier scan")
    sub.add_argument("ref", help="shipment code or id")
    sub.add_argument("--location", required=True)
    sub.add_argument("--note", default="")
    sub.add_argument("--on", default="", help="ISO date")
    sub = ship_sub.add_parser("deliver", help="record signed delivery")
    sub.add_argument("ref", help="shipment code or id")
    sub.add_argument("--signed-by", required=True)
    sub.add_argument("--on", default="", help="ISO date")
    sub = ship_sub.add_parser("return", help="parcel came back; restock ware")
    sub.add_argument("ref", help="shipment code or id")
    sub.add_argument("--reason", required=True)
    sub.add_argument("--on", default="", help="ISO date")
    sub = ship_sub.add_parser("damage", help="open a transit damage claim")
    sub.add_argument("ref", help="shipment code or id")
    sub.add_argument("--claim", required=True, help="claim in dollars")
    sub.add_argument("--note", required=True)
    sub.add_argument("--ruined", default="", help="ruined piece code or id")
    sub.add_argument("--on", default="", help="ISO date")
    sub = ship_sub.add_parser("claim", help="approve, pay or deny a claim")
    sub.add_argument("ref", help="shipment code or id")
    sub.add_argument("--outcome", required=True, choices=["approved", "paid", "denied"])
    sub.add_argument("--on", default="", help="ISO date")
    sub = ship_sub.add_parser("cancel", help="cancel before dispatch")
    sub.add_argument("ref", help="shipment code or id")
    sub.add_argument("--note", required=True)
    sub.add_argument("--on", default="", help="ISO date")
    for action, help_text in (
        ("in-transit", "parcels on the road"),
        ("overdue", "parcels past expected delivery"),
        ("summary", "shipping summary"),
    ):
        sub = ship_sub.add_parser(action, help=help_text)
        sub.add_argument("--on", default="", help="ISO report date")
    ship_sub.add_parser("claims", help="damage claims report")

    external = commands.add_parser(
        "external-firing", help="outside potters' firing service"
    )
    ext_sub = external.add_subparsers(dest="subcommand", required=True)
    add = ext_sub.add_parser("add", help="intake outside ware")
    add.add_argument("code")
    add.add_argument("--member", default="", help="member code or id")
    add.add_argument("--customer", default="", help="walk-in customer name")
    add.add_argument("--contact", default="", help="phone or email")
    add.add_argument("--type", default="bisque", choices=["bisque", "glaze", "luster"])
    add.add_argument("--cone", required=True, help="target cone, e.g. 04 or 6")
    add.add_argument("--clay", default="", help="declared clay name")
    add.add_argument("--clay-cone-min", default="", help="declared clay cone min")
    add.add_argument("--clay-cone-max", default="", help="declared clay cone max")
    add.add_argument("--glaze", default="", help="declared glaze name")
    add.add_argument("--food-safe", action="store_true", help="glaze is food-safe")
    add.add_argument(
        "--not-food-safe", action="store_true", help="glaze is not food-safe"
    )
    add.add_argument("--food-ware", action="store_true")
    add.add_argument(
        "--dryness",
        default="bone_dry",
        choices=["bone_dry", "leather_hard", "wet"],
    )
    add.add_argument("--pieces", type=int, required=True)
    add.add_argument("--weight-grams", type=int, required=True)
    add.add_argument("--footprint-mm2", type=int, required=True, help="shelf mm2")
    add.add_argument("--height-mm", type=int, required=True, help="tallest piece")
    add.add_argument("--diameter-mm", type=int, required=True, help="widest piece")
    add.add_argument("--rush", action="store_true")
    add.add_argument("--on", default="", help="ISO received date")
    add.add_argument("--notes", default="")
    sub = ext_sub.add_parser("show", help="show one job")
    sub.add_argument("ref", help="job code or id")
    sub.add_argument("--on", default="", help="ISO report date")
    listing = ext_sub.add_parser("list", help="list jobs")
    listing.add_argument("--status", default="")
    listing.add_argument("--type", default="")
    for action, help_text in (
        ("queue", "queue a received job"),
        ("ready", "mark fired ware ready for pickup"),
        ("collect", "hand settled ware back"),
        ("invoice", "invoice a member's job once"),
    ):
        sub = ext_sub.add_parser(action, help=help_text)
        sub.add_argument("ref", help="job code or id")
        sub.add_argument("--on", default="", help="ISO date")
    for action in ("hold", "refuse"):
        sub = ext_sub.add_parser(action, help=f"{action} a job with a note")
        sub.add_argument("ref", help="job code or id")
        sub.add_argument("--note", required=True)
        sub.add_argument("--on", default="", help="ISO date")
    sub = ext_sub.add_parser("release", help="re-assess a held job")
    sub.add_argument("ref", help="job code or id")
    sub.add_argument("--clay-cone-min", default="")
    sub.add_argument("--clay-cone-max", default="")
    sub.add_argument("--dryness", default="")
    sub.add_argument("--food-safe", action="store_true")
    sub.add_argument("--not-food-safe", action="store_true")
    sub.add_argument("--on", default="", help="ISO date")
    sub = ext_sub.add_parser("assign-load", help="pack onto a planned load")
    sub.add_argument("ref", help="job code or id")
    sub.add_argument("--load", required=True, help="load code or id")
    sub.add_argument("--shelf", type=int, default=1)
    sub.add_argument("--on", default="", help="ISO date")
    sub = ext_sub.add_parser("standalone", help="fire alone in a kiln")
    sub.add_argument("ref", help="job code or id")
    sub.add_argument("--kiln", required=True, help="kiln code or id")
    sub.add_argument("--on", default="", help="ISO date")
    sub = ext_sub.add_parser("fired", help="record the firing")
    sub.add_argument("ref", help="job code or id")
    sub.add_argument("--firing", default="", help="completed firing code or id")
    sub.add_argument("--on", default="", help="ISO fired date")
    sub = ext_sub.add_parser("damage", help="record post-firing damage")
    sub.add_argument("ref", help="job code or id")
    sub.add_argument("--kind", required=True, help="fault kind, e.g. bloating")
    sub.add_argument("--pieces", type=int, required=True, help="pieces affected")
    sub.add_argument("--compensation", default="", help="dollars credited")
    sub.add_argument("--note", default="")
    sub.add_argument("--on", default="", help="ISO date")
    sub = ext_sub.add_parser("pay", help="take a counter payment")
    sub.add_argument("ref", help="job code or id")
    sub.add_argument("--amount", required=True, help="dollars")
    sub.add_argument("--on", default="", help="ISO date")
    for action, help_text in (
        ("queue-report", "waiting work in firing order"),
        ("overdue", "ready ware past its pickup deadline"),
        ("summary", "external firing revenue summary"),
    ):
        sub = ext_sub.add_parser(action, help=help_text)
        sub.add_argument("--on", default="", help="ISO report date")

    quality = commands.add_parser("quality", help="finished-ware grading")
    quality_sub = quality.add_subparsers(dest="subcommand", required=True)
    add = quality_sub.add_parser("inspect", help="inspect and grade a piece")
    add.add_argument("code", help="inspection code")
    add.add_argument("--piece", required=True, help="piece code or id")
    add.add_argument(
        "--flaw",
        action="append",
        default=[],
        help="kind:severity:location, repeatable",
    )
    add.add_argument("--inspector", default="")
    add.add_argument("--base-price", default="", help="undiscounted dollars")
    add.add_argument("--on", default="", help="ISO inspection date")
    add.add_argument("--notes", default="")
    sub = quality_sub.add_parser("show", help="show one inspection")
    sub.add_argument("ref", help="inspection code or id")
    listing = quality_sub.add_parser("list", help="list inspections")
    listing.add_argument("--grade", default="")
    listing.add_argument("--disposition", default="")
    listing.add_argument("--piece", default="")
    listing.add_argument("--all", action="store_true", help="include superseded")
    sub = quality_sub.add_parser("piece", help="latest grade for a piece")
    sub.add_argument("ref", help="piece code or id")
    sub = quality_sub.add_parser("disposition", help="accept, refire or break")
    sub.add_argument("ref", help="inspection code or id")
    sub.add_argument("--action", required=True, choices=["accept", "refire", "break"])
    sub.add_argument("--note", default="")
    sub.add_argument("--on", default="", help="ISO date")
    for action, help_text in (
        ("uninspected", "finished ware with no grade"),
        ("seconds", "seconds and thirds on the shelf"),
        ("flaws", "flaw report by kind, glaze and clay"),
        ("summary", "grading summary"),
    ):
        quality_sub.add_parser(action, help=help_text)

    energy_cmd = commands.add_parser("energy", help="firing energy metering")
    energy_sub = energy_cmd.add_subparsers(dest="subcommand", required=True)
    add = energy_sub.add_parser("record", help="meter a finished firing")
    add.add_argument("code", help="energy record code")
    add.add_argument("--firing", required=True, help="firing code or id")
    add.add_argument("--start", required=True, help="meter reading before")
    add.add_argument("--end", required=True, help="meter reading after")
    add.add_argument("--rate", default="", help="tariff dollars per unit")
    add.add_argument("--meter-replaced", action="store_true")
    add.add_argument("--on", default="", help="ISO recorded date")
    add.add_argument("--notes", default="")
    sub = energy_sub.add_parser("show", help="show one energy record")
    sub.add_argument("ref", help="energy code or id")
    listing = energy_sub.add_parser("list", help="list energy records")
    listing.add_argument("--status", default="")
    listing.add_argument("--kiln", default="")
    listing.add_argument("--verdict", default="")
    sub = energy_sub.add_parser("amend", help="correct the end reading")
    sub.add_argument("ref", help="energy code or id")
    sub.add_argument("--end", required=True, help="corrected end reading")
    sub.add_argument("--note", required=True)
    sub.add_argument("--on", default="", help="ISO date")
    sub = energy_sub.add_parser("allocate", help="split cost over the load")
    sub.add_argument("ref", help="energy code or id")
    sub = energy_sub.add_parser("invoice", help="invoice owners once")
    sub.add_argument("ref", help="energy code or id")
    sub.add_argument("--on", default="", help="ISO invoice date")
    sub = energy_sub.add_parser("readings", help="kiln meter readings")
    sub.add_argument("--kiln", required=True, help="kiln code or id")
    for action, help_text in (
        ("unmetered", "finished firings with no meter record"),
        ("variance", "actual vs estimate trend per kiln"),
        ("members", "allocated energy cost per member"),
        ("summary", "energy summary"),
    ):
        energy_sub.add_parser(action, help=help_text)

    ware_set = commands.add_parser("set", help="matched ware sets")
    set_sub = ware_set.add_subparsers(dest="subcommand", required=True)
    add = set_sub.add_parser("add", help="declare a set and its composition")
    add.add_argument("code", help="set code")
    add.add_argument("--name", required=True)
    add.add_argument("--member", required=True, help="maker code or id")
    add.add_argument(
        "--target",
        action="append",
        required=True,
        help="form:quantity, repeatable",
    )
    add.add_argument("--bundle-discount", default="", help="percent, max 30")
    add.add_argument("--allow-mixed", action="store_true")
    add.add_argument("--on", default="", help="ISO created date")
    add.add_argument("--notes", default="")
    sub = set_sub.add_parser("show", help="show one set")
    sub.add_argument("ref", help="set code or id")
    listing = set_sub.add_parser("list", help="list sets")
    listing.add_argument("--status", default="")
    listing.add_argument("--member", default="")
    for action, help_text in (
        ("add-piece", "add a matching finished piece"),
        ("remove-piece", "take a piece out of a live set"),
    ):
        sub = set_sub.add_parser(action, help=help_text)
        sub.add_argument("ref", help="set code or id")
        sub.add_argument("--piece", required=True, help="piece code or id")
        sub.add_argument("--note", default="")
        sub.add_argument("--on", default="", help="ISO date")
    sub = set_sub.add_parser("replace", help="swap a piece for a matching one")
    sub.add_argument("ref", help="set code or id")
    sub.add_argument("--piece", required=True, help="piece leaving")
    sub.add_argument("--replacement", required=True, help="piece joining")
    sub.add_argument("--note", default="")
    sub.add_argument("--on", default="", help="ISO date")
    sub = set_sub.add_parser("sell", help="sell a complete set whole")
    sub.add_argument("ref", help="set code or id")
    sub.add_argument("--buyer", required=True)
    sub.add_argument("--method", default="card", choices=["cash", "card", "transfer"])
    sub.add_argument("--on", default="", help="ISO sale date")
    sub = set_sub.add_parser("break-up", help="dissolve a live set")
    sub.add_argument("ref", help="set code or id")
    sub.add_argument("--note", required=True)
    sub.add_argument("--on", default="", help="ISO date")
    set_sub.add_parser("summary", help="sets summary")

    tool_cmd = commands.add_parser("tool", help="tool lending library")
    tool_sub = tool_cmd.add_subparsers(dest="subcommand", required=True)
    add = tool_sub.add_parser("add", help="register a studio tool")
    add.add_argument("code", help="tool code")
    add.add_argument("--name", required=True)
    add.add_argument("--kind", default="other")
    add.add_argument("--condition", default="good")
    add.add_argument("--replacement", default="", help="replacement dollars")
    add.add_argument("--loan-days", type=int, default=7)
    add.add_argument("--daily-fine", default="", help="overdue dollars per day")
    add.add_argument("--acquired", default="", help="ISO acquired date")
    add.add_argument("--last-serviced", default="", help="ISO serviced date")
    add.add_argument("--service-interval-days", type=int, default=0)
    add.add_argument("--notes", default="")
    sub = tool_sub.add_parser("show", help="show one tool")
    sub.add_argument("ref", help="tool code or id")
    listing = tool_sub.add_parser("list", help="list tools")
    listing.add_argument("--status", default="")
    listing.add_argument("--kind", default="")
    listing.add_argument("--condition", default="")
    sub = tool_sub.add_parser("checkout", help="check a tool out to a member")
    sub.add_argument("code", help="loan code")
    sub.add_argument("--tool", required=True, help="tool code or id")
    sub.add_argument("--member", required=True, help="member code or id")
    sub.add_argument("--on", default="", help="ISO checkout date")
    sub.add_argument("--notes", default="")
    sub = tool_sub.add_parser("loan-show", help="show one tool loan")
    sub.add_argument("ref", help="loan code or id")
    listing = tool_sub.add_parser("loans", help="list tool loans")
    listing.add_argument("--status", default="")
    listing.add_argument("--member", default="")
    listing.add_argument("--tool", default="")
    for action, help_text in (
        ("renew", "renew an open loan"),
        ("invoice", "invoice a closed loan's charge once"),
    ):
        sub = tool_sub.add_parser(action, help=help_text)
        sub.add_argument("ref", help="loan code or id")
        sub.add_argument("--on", default="", help="ISO date")
    sub = tool_sub.add_parser("return", help="return a tool")
    sub.add_argument("ref", help="loan code or id")
    sub.add_argument("--condition", default="", help="condition returned in")
    sub.add_argument("--on", default="", help="ISO return date")
    sub.add_argument("--note", default="")
    sub = tool_sub.add_parser("lost", help="mark a loaned tool lost")
    sub.add_argument("ref", help="loan code or id")
    sub.add_argument("--on", default="", help="ISO date")
    sub.add_argument("--note", required=True)
    sub = tool_sub.add_parser("maintenance-start", help="send a tool for service")
    sub.add_argument("ref", help="tool code or id")
    sub.add_argument("--note", required=True)
    sub = tool_sub.add_parser(
        "maintenance-complete", help="return a serviced tool to the shelf"
    )
    sub.add_argument("ref", help="tool code or id")
    sub.add_argument("--condition", default="good")
    sub.add_argument("--on", default="", help="ISO serviced date")
    sub.add_argument("--note", default="")
    sub = tool_sub.add_parser("retire", help="retire a tool")
    sub.add_argument("ref", help="tool code or id")
    sub.add_argument("--note", required=True)
    for action, help_text in (
        ("overdue", "overdue tool loans"),
        ("maintenance-due", "tools due or in maintenance"),
        ("summary", "tool library summary"),
    ):
        sub = tool_sub.add_parser(action, help=help_text)
        sub.add_argument("--on", default="", help="ISO report date")

    wholesale_cmd = commands.add_parser("wholesale", help="wholesale accounts")
    ws_sub = wholesale_cmd.add_subparsers(dest="subcommand", required=True)
    add = ws_sub.add_parser("account-add", help="open a trade account")
    add.add_argument("code", help="account code")
    add.add_argument("--name", required=True)
    add.add_argument("--kind", default="retailer")
    add.add_argument("--contact", default="")
    add.add_argument("--email", default="")
    add.add_argument("--base-discount", default="", help="percent off shelf")
    add.add_argument("--credit-limit", default="", help="dollars")
    add.add_argument("--terms-days", type=int, default=30)
    add.add_argument("--min-pieces", type=int, default=12)
    add.add_argument("--min-order", default="", help="minimum gross dollars")
    add.add_argument("--opened", default="", help="ISO opened date")
    add.add_argument("--notes", default="")
    sub = ws_sub.add_parser("account-show", help="show one account")
    sub.add_argument("ref", help="account code or id")
    listing = ws_sub.add_parser("account-list", help="list accounts")
    listing.add_argument("--status", default="")
    listing.add_argument("--kind", default="")
    for action in ("account-hold", "account-reactivate", "account-close"):
        sub = ws_sub.add_parser(action, help=f"{action} an account")
        sub.add_argument("ref", help="account code or id")
        sub.add_argument("--note", default="")
    add = ws_sub.add_parser("order-create", help="draft a wholesale order")
    add.add_argument("code", help="order code")
    add.add_argument("--account", required=True, help="account code or id")
    add.add_argument("--on", default="", help="ISO placed date")
    add.add_argument("--required", default="", help="ISO required date")
    add.add_argument("--notes", default="")
    sub = ws_sub.add_parser("order-show", help="show one order")
    sub.add_argument("ref", help="order code or id")
    listing = ws_sub.add_parser("order-list", help="list orders")
    listing.add_argument("--status", default="")
    listing.add_argument("--account", default="")
    for action, help_text in (
        ("order-add-piece", "add finished ware to a draft"),
        ("order-remove-piece", "remove ware from a draft"),
    ):
        sub = ws_sub.add_parser(action, help=help_text)
        sub.add_argument("ref", help="order code or id")
        sub.add_argument("--piece", required=True, help="piece code or id")
        if action == "order-remove-piece":
            sub.add_argument("--note", default="")
    for action, help_text in (
        ("order-confirm", "confirm and reserve the ware"),
        ("order-fulfil", "sell the ware, raise the terms invoice"),
    ):
        sub = ws_sub.add_parser(action, help=help_text)
        sub.add_argument("ref", help="order code or id")
        sub.add_argument("--on", default="", help="ISO date")
    sub = ws_sub.add_parser("order-cancel", help="cancel a draft/confirmed order")
    sub.add_argument("ref", help="order code or id")
    sub.add_argument("--note", required=True)
    sub = ws_sub.add_parser("order-return", help="return unsold ware")
    sub.add_argument("ref", help="order code or id")
    sub.add_argument("--piece", required=True, help="piece code or id")
    sub.add_argument("--condition", default="saleable")
    sub.add_argument("--on", default="", help="ISO return date")
    sub.add_argument("--note", required=True)
    sub = ws_sub.add_parser("invoice-show", help="show one wholesale invoice")
    sub.add_argument("ref", help="invoice code or id")
    listing = ws_sub.add_parser("invoice-list", help="list wholesale invoices")
    listing.add_argument("--status", default="")
    listing.add_argument("--account", default="")
    sub = ws_sub.add_parser("invoice-pay", help="pay a wholesale invoice")
    sub.add_argument("ref", help="invoice code or id")
    sub.add_argument("--amount", required=True, help="dollars")
    sub.add_argument("--method", default="transfer")
    sub.add_argument("--on", default="", help="ISO paid date")
    sub = ws_sub.add_parser("statement", help="account statement")
    sub.add_argument("ref", help="account code or id")
    sub.add_argument("--on", default="", help="ISO statement date")
    for action, help_text in (
        ("overdue", "overdue wholesale invoices"),
        ("makers", "maker payouts on retained ware"),
        ("summary", "wholesale summary"),
    ):
        sub = ws_sub.add_parser(action, help=help_text)
        if action != "makers":
            sub.add_argument("--on", default="", help="ISO report date")

    waste_cmd = commands.add_parser("waste", help="glaze waste disposal")
    waste_sub = waste_cmd.add_subparsers(dest="subcommand", required=True)
    add = waste_sub.add_parser("drum-add", help="open a waste drum")
    add.add_argument("code", help="drum code")
    add.add_argument("--hazard", required=True, help="hazard class")
    add.add_argument("--capacity", default="60", help="litres")
    add.add_argument("--location", default="chemical_store")
    add.add_argument("--opened", default="", help="ISO opened date")
    add.add_argument("--inspection-interval-days", type=int, default=30)
    add.add_argument("--notes", default="")
    sub = waste_sub.add_parser("drum-show", help="show one drum")
    sub.add_argument("ref", help="drum code or id")
    listing = waste_sub.add_parser("drum-list", help="list drums")
    listing.add_argument("--status", default="")
    listing.add_argument("--hazard", default="")
    sub = waste_sub.add_parser("add", help="add waste to a drum")
    sub.add_argument("ref", help="drum code or id")
    sub.add_argument("--volume", required=True, help="litres")
    sub.add_argument("--description", default="")
    sub.add_argument("--chemical", default="", help="chemical code or id")
    sub.add_argument("--glaze", default="", help="glaze code or id")
    sub.add_argument("--member", default="", help="contributing member")
    sub.add_argument("--on", default="", help="ISO added date")
    sub = waste_sub.add_parser("inspect", help="inspect a drum")
    sub.add_argument("ref", help="drum code or id")
    sub.add_argument("--result", default="pass", choices=["pass", "fail"])
    sub.add_argument("--on", default="", help="ISO inspection date")
    sub.add_argument("--note", default="")
    sub = waste_sub.add_parser("seal", help="seal a drum for pickup")
    sub.add_argument("ref", help="drum code or id")
    sub.add_argument("--on", default="", help="ISO sealed date")
    sub.add_argument("--note", default="")
    add = waste_sub.add_parser("manifest-create", help="draft a pickup manifest")
    add.add_argument("code", help="manifest code")
    add.add_argument("--hauler", required=True)
    add.add_argument("--licence", required=True, help="hauler licence number")
    add.add_argument("--scheduled", default="", help="ISO scheduled date")
    add.add_argument("--cost", default="", help="dollars")
    add.add_argument("--notes", default="")
    sub = waste_sub.add_parser("manifest-show", help="show one manifest")
    sub.add_argument("ref", help="manifest code or id")
    listing = waste_sub.add_parser("manifest-list", help="list manifests")
    listing.add_argument("--status", default="")
    sub = waste_sub.add_parser("manifest-add-drum", help="load a sealed drum")
    sub.add_argument("ref", help="manifest code or id")
    sub.add_argument("--drum", required=True, help="drum code or id")
    sub = waste_sub.add_parser("manifest-schedule", help="schedule the pickup")
    sub.add_argument("ref", help="manifest code or id")
    sub.add_argument("--scheduled", default="", help="ISO scheduled date")
    sub.add_argument("--cost", default="", help="dollars")
    sub = waste_sub.add_parser("manifest-collect", help="hauler collects")
    sub.add_argument("ref", help="manifest code or id")
    sub.add_argument("--on", default="", help="ISO collected date")
    sub = waste_sub.add_parser("manifest-dispose", help="record disposal")
    sub.add_argument("ref", help="manifest code or id")
    sub.add_argument("--certificate", required=True)
    sub.add_argument("--on", default="", help="ISO disposed date")
    sub = waste_sub.add_parser("manifest-cancel", help="cancel a manifest")
    sub.add_argument("ref", help="manifest code or id")
    sub.add_argument("--note", required=True)
    for action, help_text in (
        ("overdue", "drums past their pickup deadline"),
        ("inspection-due", "drums due inspection or quarantined"),
        ("summary", "waste compliance summary"),
    ):
        sub = waste_sub.add_parser(action, help=help_text)
        sub.add_argument("--on", default="", help="ISO report date")
    waste_sub.add_parser("fill-alerts", help="nearly-full filling drums")
    waste_sub.add_parser("allocations", help="disposal cost by contributor")

    class_cmd = commands.add_parser("class", help="classes and workshops")
    class_sub = class_cmd.add_subparsers(dest="subcommand", required=True)
    add = class_sub.add_parser("add", help="create a course")
    add.add_argument("code", help="course code")
    add.add_argument("--title", required=True)
    add.add_argument("--instructor", required=True, help="member code or id")
    add.add_argument(
        "--level",
        default="beginner",
        choices=["beginner", "intermediate", "advanced"],
    )
    add.add_argument("--capacity", type=int, default=8)
    add.add_argument("--price", default="", help="dollars")
    add.add_argument("--sessions", type=int, default=6)
    add.add_argument("--clay-included", action="store_true")
    add.add_argument("--glaze-included", action="store_true")
    add.add_argument("--notes", default="")
    sub = class_sub.add_parser("show", help="show one course")
    sub.add_argument("ref", help="course code or id")
    listing = class_sub.add_parser("list", help="list courses")
    listing.add_argument("--status", default="")
    listing.add_argument("--level", default="")
    sub = class_sub.add_parser("session-add", help="schedule a session")
    sub.add_argument("ref", help="course code or id")
    sub.add_argument("--on", required=True, help="ISO session date")
    sub.add_argument("--start", required=True, help="HH:MM")
    sub.add_argument("--end", required=True, help="HH:MM")
    sub.add_argument("--room", default="studio")
    sub = class_sub.add_parser("session-cancel", help="cancel a session")
    sub.add_argument("ref", help="course code or id")
    sub.add_argument("--session", type=int, required=True)
    sub.add_argument("--note", required=True)
    sub = class_sub.add_parser("enroll", help="enroll a member")
    sub.add_argument("ref", help="course code or id")
    sub.add_argument("--member", required=True)
    sub.add_argument("--waiver", default="", help="prerequisite waiver note")
    sub.add_argument("--on", default="", help="ISO enrollment date")
    sub = class_sub.add_parser("enrollment-cancel", help="cancel enrollment")
    sub.add_argument("ref", help="course code or id")
    sub.add_argument("--member", required=True)
    sub.add_argument("--on", default="", help="ISO cancellation date")
    sub.add_argument("--note", default="")
    sub = class_sub.add_parser("attendance", help="mark attendance")
    sub.add_argument("ref", help="course code or id")
    sub.add_argument("--session", type=int, required=True)
    sub.add_argument("--member", required=True)
    sub.add_argument("--mark", default="present", choices=["present", "late", "absent"])
    sub.add_argument("--on", default="", help="ISO marking date")
    sub = class_sub.add_parser("complete", help="complete the course")
    sub.add_argument("ref", help="course code or id")
    sub.add_argument("--on", default="", help="ISO completion date")
    sub = class_sub.add_parser("cancel", help="cancel the whole course")
    sub.add_argument("ref", help="course code or id")
    sub.add_argument("--on", default="", help="ISO cancellation date")
    sub.add_argument("--note", required=True)
    sub = class_sub.add_parser("roster", help="course roster and attendance")
    sub.add_argument("ref", help="course code or id")
    class_sub.add_parser("fill", help="fill rate by course")
    sub = class_sub.add_parser("instructor", help="instructor schedule")
    sub.add_argument("ref", help="instructor member code or id")
    sub.add_argument("--on", default="", help="ISO from date")
    class_sub.add_parser("revenue", help="revenue by course")
    class_sub.add_parser("summary", help="classes summary")

    mold_cmd = commands.add_parser("mold", help="plaster molds")
    mold_sub = mold_cmd.add_subparsers(dest="subcommand", required=True)
    add = mold_sub.add_parser("add", help="register a plaster mold")
    add.add_argument("code", help="mold code")
    add.add_argument("--form", default="mug")
    add.add_argument("--parts", type=int, default=2)
    add.add_argument("--plaster", default="pottery")
    add.add_argument("--recondition-after", type=int, default=20)
    add.add_argument("--lifetime", type=int, default=100)
    add.add_argument("--rest-hours", type=int, default=12)
    add.add_argument("--notes", default="")
    sub = mold_sub.add_parser("show", help="show one mold")
    sub.add_argument("ref", help="mold code or id")
    listing = mold_sub.add_parser("list", help="list molds")
    listing.add_argument("--status", default="")
    listing.add_argument("--form", default="")
    for action, help_text in (
        ("damage", "mark a mold damaged"),
        ("repair", "repair a damaged mold (then it dries)"),
        ("recondition", "refresh the plaster surface"),
        ("retire", "retire a mold"),
    ):
        sub = mold_sub.add_parser(action, help=help_text)
        sub.add_argument("ref", help="mold code or id")
        sub.add_argument("--note", required=True)
        if action in ("repair", "recondition"):
            sub.add_argument("--at", default="", help="ISO datetime")

    slip_cmd = commands.add_parser("slip", help="casting slip batches")
    slip_sub = slip_cmd.add_subparsers(dest="subcommand", required=True)
    add = slip_sub.add_parser("add", help="mix a slip batch")
    add.add_argument("code", help="slip code")
    add.add_argument("--clay", required=True, help="clay code or id")
    add.add_argument("--gravity", required=True, help="specific gravity, e.g. 1.72")
    add.add_argument("--viscosity", type=int, default=30, help="seconds")
    add.add_argument("--deflocculant", default="0", help="percent")
    add.add_argument("--volume", default="20", help="litres")
    add.add_argument("--mixed", default="", help="ISO mixed date")
    add.add_argument("--notes", default="")
    sub = slip_sub.add_parser("show", help="show one slip batch")
    sub.add_argument("ref", help="slip code or id")
    listing = slip_sub.add_parser("list", help="list slip batches")
    listing.add_argument("--status", default="")
    sub = slip_sub.add_parser("test", help="record gravity/viscosity")
    sub.add_argument("ref", help="slip code or id")
    sub.add_argument("--gravity", default="")
    sub.add_argument("--viscosity", type=int, default=None)
    for action in ("settled", "contaminated"):
        sub = slip_sub.add_parser(action, help=f"mark slip {action}")
        sub.add_argument("ref", help="slip code or id")
        sub.add_argument("--note", required=True)

    casting_cmd = commands.add_parser("casting", help="slip casting pours")
    casting_sub = casting_cmd.add_subparsers(dest="subcommand", required=True)
    add = casting_sub.add_parser("pour", help="pour slip into a mold")
    add.add_argument("code", help="pour code")
    add.add_argument("--mold", required=True)
    add.add_argument("--slip", required=True)
    add.add_argument("--member", required=True)
    add.add_argument("--dwell", type=int, default=20, help="dwell minutes")
    add.add_argument("--at", default="", help="ISO datetime")
    sub = casting_sub.add_parser("show", help="show one pour")
    sub.add_argument("ref", help="pour code or id")
    listing = casting_sub.add_parser("list", help="list pours")
    listing.add_argument("--status", default="")
    listing.add_argument("--mold", default="")
    sub = casting_sub.add_parser("drain", help="drain a pour")
    sub.add_argument("ref", help="pour code or id")
    sub.add_argument("--at", default="", help="ISO datetime")
    sub = casting_sub.add_parser("demold", help="demold a cast")
    sub.add_argument("ref", help="pour code or id")
    sub.add_argument("--at", default="", help="ISO datetime")
    sub.add_argument("--piece-code", default="", help="create this ware piece")
    sub.add_argument("--link-piece", default="", help="link a thrown piece")
    sub = casting_sub.add_parser("defect", help="record a casting defect")
    sub.add_argument("ref", help="pour code or id")
    sub.add_argument("--kind", required=True)
    sub.add_argument("--severity", default="minor", choices=["minor", "major"])
    sub.add_argument("--note", default="")
    sub.add_argument("--scrap", action="store_true", help="scrap the piece")
    sub.add_argument("--on", default="", help="ISO date")
    casting_sub.add_parser("wear", help="molds due reconditioning")
    casting_sub.add_parser("defects", help="defect rates by mold and slip")
    casting_sub.add_parser("summary", help="casting summary")

    layaway_cmd = commands.add_parser("layaway", help="layaway plans")
    layaway_sub = layaway_cmd.add_subparsers(dest="subcommand", required=True)
    add = layaway_sub.add_parser("add", help="reserve a piece on layaway")
    add.add_argument("code", help="plan code")
    add.add_argument("--piece", required=True)
    add.add_argument("--member", required=True)
    add.add_argument("--deposit", required=True, help="dollars, at least 20%")
    add.add_argument("--term", type=int, default=6, help="months, 2-12")
    add.add_argument("--price", default="", help="dollars (default shelf price)")
    add.add_argument("--method", default="card")
    add.add_argument("--grace-days", type=int, default=7)
    add.add_argument("--late-fee", default="5", help="percent of installment")
    add.add_argument("--late-fee-cap", default="", help="dollars")
    add.add_argument("--default-after", type=int, default=30, help="days overdue")
    add.add_argument("--on", default="", help="ISO start date")
    add.add_argument("--notes", default="")
    sub = layaway_sub.add_parser("show", help="show one plan")
    sub.add_argument("ref", help="plan code or id")
    listing = layaway_sub.add_parser("list", help="list plans")
    listing.add_argument("--status", default="")
    listing.add_argument("--member", default="")
    sub = layaway_sub.add_parser("pay", help="record a payment")
    sub.add_argument("ref", help="plan code or id")
    sub.add_argument("--amount", required=True, help="dollars")
    sub.add_argument("--method", default="card")
    sub.add_argument("--on", default="", help="ISO paid date")
    sub = layaway_sub.add_parser("cancel", help="cancel a plan")
    sub.add_argument("ref", help="plan code or id")
    sub.add_argument("--on", default="", help="ISO date")
    sub.add_argument("--note", required=True)
    sub = layaway_sub.add_parser("default", help="mark a plan defaulted")
    sub.add_argument("ref", help="plan code or id")
    sub.add_argument("--on", default="", help="ISO date")
    sub.add_argument("--note", default="")
    sub = layaway_sub.add_parser("due", help="installments due soon")
    sub.add_argument("--on", default="", help="ISO report date")
    sub.add_argument("--within", type=int, default=14)
    sub = layaway_sub.add_parser("overdue", help="overdue installments")
    sub.add_argument("--on", default="", help="ISO report date")
    sub = layaway_sub.add_parser("summary", help="layaway summary")
    sub.add_argument("--on", default="", help="ISO report date")

    residency_cmd = commands.add_parser("residency", help="studio residencies")
    residency_sub = residency_cmd.add_subparsers(dest="subcommand", required=True)
    add = residency_sub.add_parser("add", help="start a residency")
    add.add_argument("code", help="residency code")
    add.add_argument("--member", required=True)
    add.add_argument("--fee", required=True, help="monthly fee, dollars")
    add.add_argument("--deposit", required=True, help="dollars, at least one fee")
    add.add_argument("--term", type=int, default=3, help="months, 1-24")
    add.add_argument("--shelf-units", type=int, default=2, help="included")
    add.add_argument("--wheel-minutes", type=int, default=1200, help="included")
    add.add_argument("--firing-credit", default="50", help="dollars included")
    add.add_argument("--shelf-overage", default="15", help="dollars per unit")
    add.add_argument("--wheel-overage", default="8", help="dollars per hour")
    add.add_argument("--capacity", type=int, default=8, help="studio cap")
    add.add_argument("--on", default="", help="ISO start date")
    add.add_argument("--notes", default="")
    sub = residency_sub.add_parser("show", help="show one residency")
    sub.add_argument("ref", help="residency code or id")
    listing = residency_sub.add_parser("list", help="list residencies")
    listing.add_argument("--status", default="")
    listing.add_argument("--member", default="")
    sub = residency_sub.add_parser("usage", help="record period usage")
    sub.add_argument("ref", help="residency code or id")
    sub.add_argument("--shelf-units", type=int, default=None, help="peak units")
    sub.add_argument("--wheel-minutes", type=int, default=0)
    sub.add_argument("--firing", default="", help="dollars of firing fees")
    sub.add_argument("--on", default="", help="ISO usage date")
    sub = residency_sub.add_parser("close-period", help="close period, bill overage")
    sub.add_argument("ref", help="residency code or id")
    sub.add_argument("--on", default="", help="ISO close date")
    for action in ("pause", "resume", "end"):
        sub = residency_sub.add_parser(action, help=f"{action} a residency")
        sub.add_argument("ref", help="residency code or id")
        sub.add_argument("--on", default="", help="ISO date")
        if action == "end":
            sub.add_argument("--note", default="")
    sub = residency_sub.add_parser("damage", help="charge damage to the deposit")
    sub.add_argument("ref", help="residency code or id")
    sub.add_argument("--amount", required=True, help="dollars")
    sub.add_argument("--note", required=True)
    sub.add_argument("--on", default="", help="ISO date")
    sub = residency_sub.add_parser("renew", help="extend the term")
    sub.add_argument("ref", help="residency code or id")
    sub.add_argument("--months", type=int, default=1)
    sub.add_argument("--capacity", type=int, default=8)
    sub.add_argument("--on", default="", help="ISO renewal date")
    sub = residency_sub.add_parser("expire", help="complete terms that ran out")
    sub.add_argument("--on", default="", help="ISO date")
    sub = residency_sub.add_parser("renewal-due", help="terms ending soon")
    sub.add_argument("--on", default="", help="ISO report date")
    sub.add_argument("--within", type=int, default=30)
    sub = residency_sub.add_parser("occupancy", help="resident spots and deposits")
    sub.add_argument("--capacity", type=int, default=8)
    sub = residency_sub.add_parser("summary", help="residency summary")
    sub.add_argument("--on", default="", help="ISO report date")

    lab_cmd = commands.add_parser("lab", help="clay lab tests and batches")
    lab_sub = lab_cmd.add_subparsers(dest="subcommand", required=True)
    add = lab_sub.add_parser("batch-add", help="register a clay batch")
    add.add_argument("code", help="batch code")
    add.add_argument("--clay", required=True)
    add.add_argument("--lot", default="", help="supplier lot")
    add.add_argument("--kg", default="0", help="kilograms received")
    add.add_argument("--on", default="", help="ISO received date")
    add.add_argument("--notes", default="")
    sub = lab_sub.add_parser("batch-show", help="show one batch")
    sub.add_argument("ref", help="batch code or id")
    listing = lab_sub.add_parser("batch-list", help="list batches")
    listing.add_argument("--status", default="")
    listing.add_argument("--clay", default="")
    sub = lab_sub.add_parser("accept", help="accept a batch on its latest bar")
    sub.add_argument("ref", help="batch code or id")
    sub.add_argument("--on", default="", help="ISO decision date")
    sub = lab_sub.add_parser("reject", help="reject a batch for good")
    sub.add_argument("ref", help="batch code or id")
    sub.add_argument("--note", required=True)
    sub.add_argument("--on", default="", help="ISO decision date")
    add = lab_sub.add_parser("test-add", help="record a shrinkage/absorption bar")
    add.add_argument("code", help="test code")
    add.add_argument("--batch", required=True)
    add.add_argument("--tester", required=True, help="member code")
    add.add_argument("--cone", required=True, help="firing cone label")
    add.add_argument("--wet-mm", required=True, help="wet bar length, mm")
    add.add_argument("--dry-mm", required=True, help="dry bar length, mm")
    add.add_argument("--fired-mm", required=True, help="fired bar length, mm")
    add.add_argument("--dry-g", required=True, help="dry fired weight, grams")
    add.add_argument("--saturated-g", required=True, help="soaked weight, grams")
    add.add_argument("--shrinkage-tolerance", default="1", help="percent points")
    add.add_argument("--absorption-tolerance", default="0.5", help="percent points")
    add.add_argument("--on", default="", help="ISO test date")
    add.add_argument("--notes", default="")
    sub = lab_sub.add_parser("test-show", help="show one test bar")
    sub.add_argument("ref", help="test code or id")
    listing = lab_sub.add_parser("test-list", help="list test bars")
    listing.add_argument("--clay", default="")
    listing.add_argument("--batch", default="")
    listing.add_argument("--verdict", default="")
    sub = lab_sub.add_parser("trend", help="shrinkage/absorption trend per clay")
    sub.add_argument("--clay", required=True)
    sub = lab_sub.add_parser("pending", help="batches awaiting a decision")
    sub.add_argument("--on", default="", help="ISO report date")
    lab_sub.add_parser("flagged", help="clays with quarantined/rejected batches")
    sub = lab_sub.add_parser("summary", help="lab summary")
    sub.add_argument("--on", default="", help="ISO report date")

    credits_cmd = commands.add_parser("credits", help="firing credit packs")
    credits_sub = credits_cmd.add_subparsers(dest="subcommand", required=True)
    add = credits_sub.add_parser("buy", help="buy a prepaid credit pack")
    add.add_argument("code", help="pack code")
    add.add_argument("--member", required=True)
    add.add_argument("--face", required=True, help="face value, dollars")
    add.add_argument("--price", default="", help="dollars (default face value)")
    add.add_argument("--valid-days", type=int, default=365)
    add.add_argument("--on", default="", help="ISO purchase date")
    add.add_argument("--notes", default="")
    sub = credits_sub.add_parser("show", help="show one pack and its ledger")
    sub.add_argument("ref", help="pack code or id")
    listing = credits_sub.add_parser("list", help="list packs")
    listing.add_argument("--status", default="")
    listing.add_argument("--member", default="")
    sub = credits_sub.add_parser("balance", help="a member's spendable credit")
    sub.add_argument("--member", required=True)
    sub.add_argument("--on", default="", help="ISO balance date")
    sub = credits_sub.add_parser("redeem", help="pay an invoice from credit")
    sub.add_argument("--member", required=True)
    sub.add_argument("--invoice", type=int, required=True)
    sub.add_argument("--amount", required=True, help="dollars")
    sub.add_argument("--on", default="", help="ISO redemption date")
    sub = credits_sub.add_parser("redeem-load", help="pay load firing fees")
    sub.add_argument("--member", required=True)
    sub.add_argument("--load", required=True, help="load code or id")
    sub.add_argument("--amount", default="", help="dollars (default max possible)")
    sub.add_argument("--on", default="", help="ISO redemption date")
    sub = credits_sub.add_parser("expire", help="lapse packs past expiry")
    sub.add_argument("--on", default="", help="ISO date")
    sub = credits_sub.add_parser("refund", help="refund unused credit, haircut")
    sub.add_argument("--member", required=True)
    sub.add_argument("--haircut", default="10", help="percent kept")
    sub.add_argument("--on", default="", help="ISO refund date")
    sub = credits_sub.add_parser("low", help="members low on credit")
    sub.add_argument("--threshold", default="10", help="dollars")
    sub.add_argument("--on", default="", help="ISO report date")
    sub = credits_sub.add_parser("expiring", help="credit expiring soon")
    sub.add_argument("--within", type=int, default=30)
    sub.add_argument("--on", default="", help="ISO report date")
    sub = credits_sub.add_parser("summary", help="credit liability summary")
    sub.add_argument("--on", default="", help="ISO report date")

    cert_cmd = commands.add_parser("cert", help="kiln operator certifications")
    cert_sub = cert_cmd.add_subparsers(dest="subcommand", required=True)
    add = cert_sub.add_parser("grant", help="grant a certificate")
    add.add_argument("code", help="certificate code")
    add.add_argument("--member", required=True)
    add.add_argument("--fuel", required=True, choices=("electric", "gas", "wood"))
    add.add_argument(
        "--level",
        default="operator",
        choices=("trainee", "operator", "instructor"),
    )
    add.add_argument("--max-cone", default="6")
    add.add_argument("--assessor", required=True)
    add.add_argument("--fee", default="", help="assessment fee, dollars")
    add.add_argument("--valid-days", type=int, default=365)
    add.add_argument("--on", default="", help="ISO issue date")
    add.add_argument("--notes", default="")
    sub = cert_sub.add_parser("show", help="show one certificate")
    sub.add_argument("ref", help="certificate code or id")
    listing = cert_sub.add_parser("list", help="list certificates")
    listing.add_argument("--status", default="")
    listing.add_argument("--fuel", default="")
    listing.add_argument("--member", default="")
    sub = cert_sub.add_parser("check", help="may this member start this firing?")
    sub.add_argument("--member", required=True)
    sub.add_argument("--fuel", required=True, choices=("electric", "gas", "wood"))
    sub.add_argument("--cone", required=True)
    sub.add_argument("--on", default="", help="ISO check date")
    sub = cert_sub.add_parser("practice", help="log practice hours")
    sub.add_argument("ref", help="certificate code or id")
    sub.add_argument("--hours", required=True, help="hours, one decimal")
    sub.add_argument("--supervisor", default="", help="instructor member")
    sub.add_argument("--firing", default="", help="firing code or id")
    sub.add_argument("--on", default="", help="ISO practice date")
    sub.add_argument("--note", default="")
    sub = cert_sub.add_parser("assess", help="record an assessment")
    sub.add_argument("ref", help="certificate code or id")
    sub.add_argument("--assessor", required=True)
    sub.add_argument("--failed", action="store_true")
    sub.add_argument("--on", default="", help="ISO assessment date")
    sub.add_argument("--note", default="")
    sub = cert_sub.add_parser("renew", help="renew a certificate")
    sub.add_argument("ref", help="certificate code or id")
    sub.add_argument("--valid-days", type=int, default=365)
    sub.add_argument("--fee", default="", help="renewal fee, dollars")
    sub.add_argument("--on", default="", help="ISO renewal date")
    for action in ("suspend", "reinstate", "revoke"):
        sub = cert_sub.add_parser(action, help=f"{action} a certificate")
        sub.add_argument("ref", help="certificate code or id")
        sub.add_argument("--reason", required=True)
        sub.add_argument("--on", default="", help="ISO date")
    sub = cert_sub.add_parser("expire", help="lapse certificates past expiry")
    sub.add_argument("--on", default="", help="ISO date")
    sub = cert_sub.add_parser("expiring", help="certificates expiring soon")
    sub.add_argument("--within", type=int, default=30)
    sub.add_argument("--on", default="", help="ISO report date")
    sub = cert_sub.add_parser("coverage", help="operator cover per fuel")
    sub.add_argument("--on", default="", help="ISO report date")
    sub = cert_sub.add_parser("summary", help="certification summary")
    sub.add_argument("--on", default="", help="ISO report date")

    claim_cmd = commands.add_parser("claim", help="firing damage claims")
    claim_sub = claim_cmd.add_subparsers(dest="subcommand", required=True)
    add = claim_sub.add_parser("file", help="file a damage claim")
    add.add_argument("code", help="claim code")
    add.add_argument("--piece", required=True)
    add.add_argument(
        "--cause",
        default="unknown",
        choices=(
            "studio_fault",
            "kiln_fault",
            "glaze_fault",
            "member_fault",
            "unknown",
        ),
    )
    add.add_argument("--firing", default="", help="firing code or id")
    add.add_argument("--fault", type=int, default=0, help="fault id")
    add.add_argument("--declared", default="", help="declared value, dollars")
    add.add_argument("--description", required=True)
    add.add_argument("--on", default="", help="ISO filed date")
    sub = claim_sub.add_parser("show", help="show one claim")
    sub.add_argument("ref", help="claim code or id")
    listing = claim_sub.add_parser("list", help="list claims")
    listing.add_argument("--status", default="")
    listing.add_argument("--member", default="")
    listing.add_argument("--cause", default="")
    sub = claim_sub.add_parser("review", help="mark under review")
    sub.add_argument("ref", help="claim code or id")
    sub.add_argument("--note", default="")
    sub.add_argument("--on", default="", help="ISO date")
    sub = claim_sub.add_parser("approve", help="assess and approve")
    sub.add_argument("ref", help="claim code or id")
    sub.add_argument("--assessed", default="", help="assessed value, dollars")
    sub.add_argument("--deductible", default="10", help="percent")
    sub.add_argument("--cause", default="", help="corrected cause")
    sub.add_argument("--note", default="")
    sub.add_argument("--on", default="", help="ISO decision date")
    sub = claim_sub.add_parser("deny", help="deny a claim")
    sub.add_argument("ref", help="claim code or id")
    sub.add_argument("--reason", required=True)
    sub.add_argument("--on", default="", help="ISO decision date")
    sub = claim_sub.add_parser("withdraw", help="withdraw a claim")
    sub.add_argument("ref", help="claim code or id")
    sub.add_argument("--note", default="")
    sub.add_argument("--on", default="", help="ISO date")
    sub = claim_sub.add_parser("settle", help="settle an approved claim")
    sub.add_argument("ref", help="claim code or id")
    sub.add_argument("--method", default="credit", choices=("credit", "cash"))
    sub.add_argument("--on", default="", help="ISO settlement date")
    sub = claim_sub.add_parser("ageing", help="claims past decision target")
    sub.add_argument("--on", default="", help="ISO report date")
    sub = claim_sub.add_parser("summary", help="claims summary")
    sub.add_argument("--on", default="", help="ISO report date")

    access_cmd = commands.add_parser("access", help="studio access fobs")
    access_sub = access_cmd.add_subparsers(dest="subcommand", required=True)
    add = access_sub.add_parser("issue", help="issue a fob")
    add.add_argument("code", help="fob code")
    add.add_argument("--member", required=True)
    add.add_argument(
        "--zones",
        default="studio",
        help="comma list: studio,glaze_room,kiln_room,chemical_store",
    )
    add.add_argument("--deposit", default="", help="deposit, dollars")
    add.add_argument("--on", default="", help="ISO issue date")
    add.add_argument("--notes", default="")
    sub = access_sub.add_parser("show", help="show one fob")
    sub.add_argument("ref", help="fob code or id")
    listing = access_sub.add_parser("list", help="list fobs")
    listing.add_argument("--status", default="")
    listing.add_argument("--member", default="")
    for action in ("grant-zone", "revoke-zone"):
        sub = access_sub.add_parser(action, help=f"{action} on a fob")
        sub.add_argument("ref", help="fob code or id")
        sub.add_argument("--zone", required=True)
    sub = access_sub.add_parser("tap", help="record a door tap")
    sub.add_argument("ref", help="fob code or id")
    sub.add_argument("--zone", required=True)
    sub.add_argument("--direction", default="in", choices=("in", "out"))
    sub.add_argument("--on", default="", help="ISO tap date")
    sub.add_argument("--at", default="", help="HH:MM tap time")
    sub = access_sub.add_parser("suspend", help="suspend a fob")
    sub.add_argument("ref", help="fob code or id")
    sub.add_argument("--reason", required=True)
    sub.add_argument("--on", default="", help="ISO date")
    sub = access_sub.add_parser("reinstate", help="reinstate a fob")
    sub.add_argument("ref", help="fob code or id")
    sub.add_argument("--reason", default="")
    sub.add_argument("--on", default="", help="ISO date")
    sub = access_sub.add_parser("lost", help="report a fob lost")
    sub.add_argument("ref", help="fob code or id")
    sub.add_argument("--fee", default="", help="replacement fee, dollars")
    sub.add_argument("--on", default="", help="ISO date")
    sub = access_sub.add_parser("return", help="return a fob")
    sub.add_argument("ref", help="fob code or id")
    sub.add_argument(
        "--forfeit", action="store_true", help="forfeit the deposit (needs --reason)"
    )
    sub.add_argument("--reason", default="")
    sub.add_argument("--on", default="", help="ISO date")
    access_sub.add_parser("occupancy", help="who is inside now")
    sub = access_sub.add_parser("denied", help="denied tap log")
    sub.add_argument("--since", default="", help="ISO date")
    access_sub.add_parser("summary", help="access summary")

    return_cmd = commands.add_parser(
        "return", help="retail returns, exchanges and warranty"
    )
    return_sub = return_cmd.add_subparsers(dest="subcommand", required=True)
    add = return_sub.add_parser("open", help="open a return on a sale")
    add.add_argument("code", help="return code")
    add.add_argument("--sale", type=int, required=True, help="retail sale id")
    add.add_argument(
        "--kind", default="refund", choices=("refund", "exchange", "warranty")
    )
    add.add_argument("--reason", default="changed_mind")
    add.add_argument("--restocking", default="", help="restocking fee percent")
    add.add_argument("--buyer-member", default="", help="buyer member code")
    add.add_argument("--on", default="", help="ISO return date")
    add.add_argument("--notes", default="")
    sub = return_sub.add_parser("show", help="show one return")
    sub.add_argument("ref", help="return code or id")
    listing = return_sub.add_parser("list", help="list returns")
    listing.add_argument("--status", default="")
    listing.add_argument("--kind", default="")
    listing.add_argument("--reason", default="")
    listing.add_argument("--piece", default="")
    sub = return_sub.add_parser("assess", help="assess returned condition")
    sub.add_argument("ref", help="return code or id")
    sub.add_argument(
        "--condition",
        required=True,
        choices=("resalable", "seconds", "damaged"),
    )
    sub.add_argument("--note", default="")
    sub = return_sub.add_parser("settle", help="settle an assessed return")
    sub.add_argument("ref", help="return code or id")
    sub.add_argument(
        "--method",
        default="original",
        choices=("original", "gift_card", "studio_credit"),
    )
    sub.add_argument("--gift-card", default="", help="gift card code")
    sub.add_argument("--piece", default="", help="exchange/replacement piece")
    sub.add_argument(
        "--outcome", default="", choices=("", "repair", "replace", "refund")
    )
    sub.add_argument("--repair-cost", default="", help="repair cost, dollars")
    sub.add_argument("--on", default="", help="ISO settlement date")
    sub = return_sub.add_parser("reject", help="reject a return")
    sub.add_argument("ref", help="return code or id")
    sub.add_argument("--reason", required=True)
    sub.add_argument("--on", default="", help="ISO date")
    sub = return_sub.add_parser("withdraw", help="withdraw a return")
    sub.add_argument("ref", help="return code or id")
    sub.add_argument("--note", default="")
    sub.add_argument("--on", default="", help="ISO date")
    sub = return_sub.add_parser("liability", help="open returns liability")
    sub.add_argument("--on", default="", help="ISO report date")
    return_sub.add_parser("by-reason", help="settled returns by reason")
    return_sub.add_parser("warranty", help="warranty outcomes by defect")
    sub = return_sub.add_parser("summary", help="returns summary")
    sub.add_argument("--on", default="", help="ISO report date")

    digest_cmd = commands.add_parser("digest", help="studio digest report")
    digest_cmd.add_argument("--since", default="", help="ISO window start")
    digest_cmd.add_argument("--until", default="", help="ISO window end")
    digest_cmd.add_argument("--on", default="", help="ISO attention date")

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

    return parser
