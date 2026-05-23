"""Kiln, schedule, load, firing, energy and furniture commands."""

from __future__ import annotations

import argparse


def register(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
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
    sub = load_sub.add_parser("plan", help="dry-run shelf packing for candidate pieces")
    sub.add_argument("--kiln", required=True, help="kiln code or id")
    sub.add_argument("--schedule", required=True, help="schedule code or id")
    sub.add_argument("--on", default="", help="ISO planned date")
    sub.add_argument("pieces", nargs="+", help="piece codes or ids")
    calendar = load_sub.add_parser(
        "calendar", help="per-kiln firing outlook with clashes"
    )
    calendar.add_argument("--on", default="", help="ISO report date")
    calendar.add_argument("--days", type=int, default=14, help="window days")
    calendar.add_argument("--kiln", default="", help="only this kiln")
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
    yield_cmd = firing_sub.add_parser(
        "yield", help="severity-weighted fault rates by kiln/clay/glaze"
    )
    yield_cmd.add_argument("--since", default="", help="ISO window start")
    yield_cmd.add_argument("--until", default="", help="ISO window end")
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
    recovery = energy_sub.add_parser(
        "recovery", help="did each metered firing cover its cost"
    )
    recovery.add_argument("--kiln", default="", help="only this kiln")

    element_cmd = commands.add_parser(
        "element", help="kiln element zones and resistance health"
    )
    element_sub = element_cmd.add_subparsers(dest="subcommand", required=True)
    add = element_sub.add_parser("add", help="register an element zone")
    add.add_argument("code", help="zone code")
    add.add_argument("--kiln", required=True)
    add.add_argument("--zone", type=int, required=True)
    add.add_argument(
        "--baseline", type=int, required=True, help="new-element resistance, milliohms"
    )
    add.add_argument("--rated-firings", type=int, default=150)
    add.add_argument("--label", default="")
    add.add_argument("--on", default="", help="ISO installed date")
    sub = element_sub.add_parser("show", help="show one element zone")
    sub.add_argument("ref", help="zone code or id")
    listing = element_sub.add_parser("list", help="list element zones")
    listing.add_argument("--kiln", default="")
    listing.add_argument("--status", default="")
    sub = element_sub.add_parser("reading", help="record a resistance reading")
    sub.add_argument("ref", help="zone code or id")
    sub.add_argument(
        "--resistance",
        type=int,
        required=True,
        help="cold resistance, milliohms (0 = open circuit)",
    )
    sub.add_argument("--firing", default="", help="firing it was read after")
    sub.add_argument("--note", default="")
    sub.add_argument("--on", default="", help="ISO reading date")
    sub = element_sub.add_parser("replace", help="replace an element zone")
    sub.add_argument("ref", help="zone code or id")
    sub.add_argument("--new-code", required=True)
    sub.add_argument("--baseline", type=int, required=True)
    sub.add_argument("--cost", default="", help="replacement cost, dollars")
    sub.add_argument("--rated-firings", type=int, default=150)
    sub.add_argument("--on", default="", help="ISO replacement date")
    sub = element_sub.add_parser("balance", help="zone drift balance per kiln")
    sub.add_argument("kiln", help="kiln code or id")
    sub = element_sub.add_parser("due", help="elements due for attention")
    sub.add_argument("--within-firings", type=int, default=20)
    element_sub.add_parser("summary", help="element health summary")

    queue_cmd = commands.add_parser("queue", help="firing queue for kiln shelf space")
    queue_sub = queue_cmd.add_subparsers(dest="subcommand", required=True)
    add = queue_sub.add_parser("join", help="queue a piece for firing")
    add.add_argument("code", help="queue entry code")
    add.add_argument("--piece", required=True)
    add.add_argument("--kind", required=True, help="bisque, glaze, ...")
    add.add_argument("--valid-days", type=int, default=30)
    add.add_argument("--on", default="", help="ISO queue date")
    sub = queue_sub.add_parser("show", help="show one queue entry")
    sub.add_argument("ref", help="entry code or id")
    sub.add_argument("--on", default="", help="ISO report date")
    listing = queue_sub.add_parser("list", help="list queue entries")
    listing.add_argument("--kind", default="")
    listing.add_argument("--status", default="")
    listing.add_argument("--member", default="")
    listing.add_argument("--on", default="", help="ISO report date")
    sub = queue_sub.add_parser("estimate", help="position and wait estimate")
    sub.add_argument("ref", help="entry code or id")
    sub.add_argument("--on", default="", help="ISO report date")
    sub = queue_sub.add_parser("boost", help="paid rush boost")
    sub.add_argument("ref", help="entry code or id")
    sub.add_argument("--fee", required=True, help="rush fee, dollars")
    sub.add_argument("--on", default="", help="ISO boost date")
    sub = queue_sub.add_parser("cancel", help="cancel a queue entry")
    sub.add_argument("ref", help="entry code or id")
    sub.add_argument("--reason", default="")
    sub.add_argument("--on", default="", help="ISO cancel date")
    sub = queue_sub.add_parser("promote", help="pack a load from the queue")
    sub.add_argument("load", help="planned load code or id")
    sub.add_argument("--limit", type=int, default=0)
    sub.add_argument("--on", default="", help="ISO promotion date")
    sub = queue_sub.add_parser("offer", help="offer a slot to the queue head")
    sub.add_argument("ref", help="entry code or id")
    sub.add_argument("--load", required=True)
    sub.add_argument("--on", default="", help="ISO offer date")
    sub = queue_sub.add_parser("confirm", help="confirm an offered slot")
    sub.add_argument("ref", help="entry code or id")
    sub.add_argument("--on", default="", help="ISO confirm date")
    sub = queue_sub.add_parser("sweep", help="lapse offers and expire entries")
    sub.add_argument("--on", default="", help="ISO sweep date")
    sub = queue_sub.add_parser("summary", help="firing queue summary")
    sub.add_argument("--on", default="", help="ISO report date")

    watch_cmd = commands.add_parser("watch", help="firing watch roster")
    watch_sub = watch_cmd.add_subparsers(dest="subcommand", required=True)
    add = watch_sub.add_parser("shift-add", help="roster an attendant")
    add.add_argument("code", help="shift code")
    add.add_argument("--firing", required=True)
    add.add_argument("--member", required=True)
    add.add_argument("--starts-at", required=True, help="ISO datetime")
    add.add_argument("--ends-at", required=True, help="ISO datetime")
    add.add_argument("--role", default="relief")
    listing = watch_sub.add_parser("shift-list", help="list shifts")
    listing.add_argument("--firing", default="")
    listing.add_argument("--status", default="")
    for verb, help_text in (
        ("start", "start a shift"),
        ("no-show", "record a no-show"),
        ("cancel", "cancel a shift"),
    ):
        sub = watch_sub.add_parser(verb, help=help_text)
        sub.add_argument("ref", help="shift code or id")
    sub = watch_sub.add_parser("complete", help="complete a shift")
    sub.add_argument("ref", help="shift code or id")
    sub.add_argument("--handover-note", default="")
    sub = watch_sub.add_parser("check-in", help="record an observation")
    sub.add_argument("ref", help="shift code or id")
    sub.add_argument("--at", required=True, help="ISO datetime")
    sub.add_argument("--observation", default="normal")
    sub.add_argument("--note", default="")
    sub = watch_sub.add_parser("coverage", help="watch coverage report")
    sub.add_argument("--firing", required=True)
    sub.add_argument("--at", default="", help="ISO datetime")
    sub = watch_sub.add_parser("overdue", help="overdue check-ins")
    sub.add_argument("--at", required=True, help="ISO datetime")
    watch_sub.add_parser("summary", help="watch summary")

    relining_cmd = commands.add_parser(
        "relining", help="kiln lining inspections and relining"
    )
    relining_sub = relining_cmd.add_subparsers(dest="subcommand", required=True)
    add = relining_sub.add_parser("inspect", help="record a lining inspection")
    add.add_argument("code", help="inspection code")
    add.add_argument("--kiln", required=True)
    add.add_argument("--on", required=True, help="ISO date")
    add.add_argument("--bricks-checked", type=int, required=True)
    add.add_argument("--cracked", type=int, default=0)
    add.add_argument("--spalled", type=int, default=0)
    add.add_argument("--mortar-loss", default="0", help="percent, one decimal")
    add.add_argument("--inspector", default="")
    add.add_argument("--note", default="")
    listing = relining_sub.add_parser("inspection-list", help="list inspections")
    listing.add_argument("--kiln", default="")
    listing.add_argument("--verdict", default="")
    sub = relining_sub.add_parser("due", help="kilns due a lining inspection")
    sub.add_argument("--on", default="", help="ISO date")
    add = relining_sub.add_parser("project-add", help="plan a relining project")
    add.add_argument("code", help="project code")
    add.add_argument("--kiln", required=True)
    add.add_argument("--scope", default="partial")
    add.add_argument("--planned-on", required=True, help="ISO date")
    add.add_argument("--bricks-planned", type=int, required=True)
    add.add_argument("--budget", default="", help="dollar amount")
    add.add_argument("--labour-rate", default="", help="dollars per hour")
    add.add_argument("--justification", default="")
    listing = relining_sub.add_parser("project-list", help="list projects")
    listing.add_argument("--kiln", default="")
    listing.add_argument("--status", default="")
    sub = relining_sub.add_parser("project-show", help="show a project")
    sub.add_argument("ref", help="project code or id")
    for verb, help_text in (
        ("start", "start relining work"),
        ("cure", "begin mortar curing"),
        ("complete", "complete a cure-fired project"),
    ):
        sub = relining_sub.add_parser(verb, help=help_text)
        sub.add_argument("ref", help="project code or id")
        sub.add_argument("--on", required=True, help="ISO date")
    sub = relining_sub.add_parser("work", help="record bricks, mortar, labour")
    sub.add_argument("ref", help="project code or id")
    sub.add_argument("--on", required=True, help="ISO date")
    sub.add_argument("--bricks-laid", type=int, default=0)
    sub.add_argument("--mortar-kg", default="0")
    sub.add_argument("--labour-minutes", type=int, default=0)
    sub.add_argument("--material-cost", default="", help="dollar amount")
    sub.add_argument("--note", default="")
    sub = relining_sub.add_parser("cure-fire", help="record the cure firing")
    sub.add_argument("ref", help="project code or id")
    sub.add_argument("--on", required=True, help="ISO date")
    sub.add_argument("--cone", required=True)
    sub.add_argument("--passed", action="store_true")
    sub.add_argument("--note", default="")
    sub = relining_sub.add_parser("cancel", help="cancel a project")
    sub.add_argument("ref", help="project code or id")
    sub.add_argument("--on", required=True, help="ISO date")
    sub.add_argument("--reason", default="")
    sub = relining_sub.add_parser("summary", help="relining summary")
    sub.add_argument("--on", default="", help="ISO date")

    stoking_cmd = commands.add_parser(
        "stoking", help="wood/gas stoking and atmosphere log"
    )
    stoking_sub = stoking_cmd.add_subparsers(dest="subcommand", required=True)
    add = stoking_sub.add_parser("log", help="log an atmosphere event")
    add.add_argument("code", help="event code")
    add.add_argument("--firing", required=True)
    add.add_argument("--member", required=True)
    add.add_argument("--kind", required=True)
    add.add_argument("--at", required=True, help="ISO datetime")
    add.add_argument("--fuel-kg", default="0")
    add.add_argument("--setting-pct", type=int, default=None)
    add.add_argument("--temperature-c", type=int, default=None)
    add.add_argument("--note", default="")
    listing = stoking_sub.add_parser("list", help="list atmosphere events")
    listing.add_argument("--firing", default="")
    listing.add_argument("--kind", default="")
    sub = stoking_sub.add_parser("report", help="atmosphere report")
    sub.add_argument("--firing", required=True)
    stoking_sub.add_parser("summary", help="stoking summary")

    thermo_cmd = commands.add_parser("thermocouple", help="thermocouple calibration")
    thermo_sub = thermo_cmd.add_subparsers(dest="subcommand", required=True)
    add = thermo_sub.add_parser("add", help="fit a thermocouple")
    add.add_argument("code", help="sensor code")
    add.add_argument("--kiln", required=True)
    add.add_argument("--zone", required=True)
    add.add_argument("--sensor-type", default="K")
    add.add_argument("--installed-on", required=True, help="ISO date")
    add.add_argument("--interval-days", type=int, default=180)
    add.add_argument("--note", default="")
    sub = thermo_sub.add_parser("calibrate", help="calibrate against a reference")
    sub.add_argument("code")
    sub.add_argument("--method", required=True)
    sub.add_argument("--reference-c", type=int, required=True)
    sub.add_argument("--reading-c", type=int, required=True)
    sub.add_argument("--on", required=True, help="ISO date")
    sub.add_argument("--note", default="")
    sub = thermo_sub.add_parser("correct", help="correct a raw reading")
    sub.add_argument("code")
    sub.add_argument("--raw-c", type=int, required=True)
    sub = thermo_sub.add_parser("retire", help="retire a sensor")
    sub.add_argument("code")
    sub.add_argument("--on", required=True, help="ISO date")
    for name, help_text in (
        ("show", "show a sensor"),
        ("history", "calibration history"),
    ):
        sub = thermo_sub.add_parser(name, help=help_text)
        sub.add_argument("code")
    listing = thermo_sub.add_parser("list", help="list thermocouples")
    listing.add_argument("--status", default="")
    listing.add_argument("--kiln", default="")
    sub = thermo_sub.add_parser("due", help="calibration attention list")
    sub.add_argument("--on", required=True, help="ISO date")
    thermo_sub.add_parser("drift", help="offset drift report")
    sub = thermo_sub.add_parser("summary", help="calibration summary")
    sub.add_argument("--on", required=True, help="ISO date")

    fuel_cmd = commands.add_parser("fuel", help="propane tanks for gas kilns")
    fuel_sub = fuel_cmd.add_subparsers(dest="subcommand", required=True)
    add = fuel_sub.add_parser("add", help="register a propane tank")
    add.add_argument("code", help="tank code")
    add.add_argument("--kiln", required=True)
    add.add_argument("--capacity-tenths-kg", type=int, required=True)
    add.add_argument("--level-tenths-kg", type=int, default=0)
    add.add_argument("--supplier", default="")
    add.add_argument("--installed-on", required=True, help="ISO date")
    add.add_argument("--last-hydro-on", default="", help="ISO date")
    add.add_argument("--hydro-interval-days", type=int, default=1825)
    add.add_argument("--note", default="")
    sub = fuel_sub.add_parser("deliver", help="record a gas delivery")
    sub.add_argument("code")
    sub.add_argument("--amount-tenths-kg", type=int, required=True)
    sub.add_argument("--price-cents", type=int, default=0)
    sub.add_argument("--on", required=True, help="ISO date")
    sub.add_argument("--note", default="")
    sub = fuel_sub.add_parser("reading", help="record a level reading")
    sub.add_argument("code")
    sub.add_argument("--level-tenths-kg", type=int, required=True)
    sub.add_argument("--leak-failed", action="store_true")
    sub.add_argument("--on", required=True, help="ISO date")
    sub.add_argument("--note", default="")
    for name, help_text in (
        ("hydro", "record a hydrostatic test"),
        ("retire", "retire an empty tank"),
    ):
        sub = fuel_sub.add_parser(name, help=help_text)
        sub.add_argument("code")
        sub.add_argument("--on", required=True, help="ISO date")
    for name, help_text in (("show", "show a tank"), ("history", "fuel events")):
        sub = fuel_sub.add_parser(name, help=help_text)
        sub.add_argument("code")
    listing = fuel_sub.add_parser("list", help="list fuel tanks")
    listing.add_argument("--status", default="")
    listing.add_argument("--kiln", default="")
    sub = fuel_sub.add_parser("attention", help="tanks needing attention")
    sub.add_argument("--on", required=True, help="ISO date")
    fuel_sub.add_parser("report", help="burn rate report")
    sub = fuel_sub.add_parser("summary", help="fuel summary")
    sub.add_argument("--on", required=True, help="ISO date")

    raku_cmd = commands.add_parser("raku", help="raku firing sessions")
    raku_sub = raku_cmd.add_subparsers(dest="subcommand", required=True)
    add = raku_sub.add_parser("add", help="plan a raku session")
    add.add_argument("code", help="session code")
    add.add_argument("--kiln", required=True)
    add.add_argument("--lead", required=True)
    add.add_argument("--safety", required=True)
    add.add_argument("--on", required=True, help="ISO date")
    add.add_argument("--target-temp-c", type=int, default=950)
    add.add_argument("--material", default="sawdust")
    add.add_argument("--bins", type=int, default=1)
    add.add_argument("--fee-cents", type=int, default=0)
    add.add_argument("--note", default="")
    sub = raku_sub.add_parser("add-piece", help="enter a piece")
    sub.add_argument("code")
    sub.add_argument("--piece", required=True)
    sub.add_argument("--technique", default="crackle")
    for name, help_text in (
        ("check-ppe", "record the PPE check"),
        ("reduce", "begin reduction"),
        ("cool", "begin cooling"),
        ("show", "show a session"),
        ("pieces", "pieces in a session"),
    ):
        sub = raku_sub.add_parser(name, help=help_text)
        sub.add_argument("code")
    for name, help_text in (
        ("start", "start firing"),
        ("complete", "complete the session"),
    ):
        sub = raku_sub.add_parser(name, help=help_text)
        sub.add_argument("code")
        sub.add_argument("--on", required=True, help="ISO date")
    sub = raku_sub.add_parser("pull", help="pull a piece hot")
    sub.add_argument("code")
    sub.add_argument("--piece", required=True)
    sub.add_argument("--temp-c", type=int, required=True)
    sub = raku_sub.add_parser("result", help="record a piece result")
    sub.add_argument("code")
    sub.add_argument("--piece", required=True)
    sub.add_argument("--outcome", required=True)
    sub.add_argument("--reduction-minutes", type=int, default=0)
    sub.add_argument("--crackle-rating", type=int, default=None)
    sub.add_argument("--note", default="")
    sub = raku_sub.add_parser("cancel", help="cancel a planned session")
    sub.add_argument("code")
    sub.add_argument("--reason", required=True)
    listing = raku_sub.add_parser("list", help="list raku sessions")
    listing.add_argument("--status", default="")
    listing.add_argument("--kiln", default="")
    sub = raku_sub.add_parser("attention", help="sessions needing attention")
    sub.add_argument("--on", required=True, help="ISO date")
    raku_sub.add_parser("report", help="raku technique report")
    sub = raku_sub.add_parser("summary", help="raku summary")
    sub.add_argument("--on", required=True, help="ISO date")

    pit_cmd = commands.add_parser("pitfire", help="pit firing sites")
    pit_sub = pit_cmd.add_subparsers(dest="subcommand", required=True)
    add = pit_sub.add_parser("add-site", help="register a pit firing site")
    add.add_argument("code", help="site code")
    add.add_argument("--name", required=True)
    add.add_argument("--kind", required=True)
    add.add_argument("--lining", required=True)
    add.add_argument("--diameter-mm", type=int, required=True)
    add.add_argument("--depth-mm", type=int, required=True)
    add.add_argument("--clearance-m", type=int, required=True)
    add.add_argument("--capacity-pieces", type=int, required=True)
    add.add_argument("--cleaning-interval-firings", type=int, default=6)
    add.add_argument("--on", default="", help="ISO acquired date")
    sub = pit_sub.add_parser("firing", help="record a pit firing")
    sub.add_argument("code")
    sub.add_argument("--member", required=True)
    sub.add_argument("--fuel", required=True)
    sub.add_argument("--fuel-kg-tenths", type=int, required=True)
    sub.add_argument("--pieces", type=int, required=True)
    sub.add_argument("--ware-use", required=True)
    sub.add_argument("--peak-temp-c", type=int, required=True)
    sub.add_argument("--duration-hours", type=int, required=True)
    sub.add_argument("--weather", required=True)
    sub.add_argument("--wind", required=True)
    sub.add_argument("--outcome", required=True)
    sub.add_argument("--on", required=True, help="ISO date")
    sub.add_argument("--note", default="")
    sub = pit_sub.add_parser("load", help="load check for a site")
    sub.add_argument("code")
    sub.add_argument("--pieces", type=int, required=True)
    sub = pit_sub.add_parser("clean", help="dig out a site")
    sub.add_argument("code")
    sub.add_argument("--on", required=True, help="ISO date")
    sub.add_argument("--note", default="")
    sub = pit_sub.add_parser("status", help="set site status")
    sub.add_argument("code")
    sub.add_argument("--status", required=True)
    for name, help_text in (
        ("show", "show a site"),
        ("firings", "site firing history"),
    ):
        sub = pit_sub.add_parser(name, help=help_text)
        sub.add_argument("code")
        if name == "firings":
            sub.add_argument("--outcome", default="")
    listing = pit_sub.add_parser("list", help="list sites")
    listing.add_argument("--status", default="")
    listing.add_argument("--kind", default="")
    sub = pit_sub.add_parser("attention", help="sites needing attention")
    sub.add_argument("--on", required=True, help="ISO date")
    pit_sub.add_parser("report", help="pit firing report")
    sub = pit_sub.add_parser("summary", help="pit firing summary")
    sub.add_argument("--on", required=True, help="ISO date")

    saggar_cmd = commands.add_parser("saggar", help="saggars")
    saggar_sub = saggar_cmd.add_subparsers(dest="subcommand", required=True)
    add = saggar_sub.add_parser("add-saggar", help="register a saggar")
    add.add_argument("code", help="saggar code")
    add.add_argument("--name", required=True)
    add.add_argument("--diameter-cm", type=int, required=True)
    add.add_argument("--height-cm", type=int, required=True)
    add.add_argument("--wall-mm", type=int, required=True)
    add.add_argument("--clay-type", required=True)
    add.add_argument("--max-cone", type=int, required=True)
    add.add_argument("--service-interval-firings", type=int, default=10)
    add.add_argument("--on", default="", help="ISO acquired date")
    sub = saggar_sub.add_parser("fire", help="record a saggar firing")
    sub.add_argument("code")
    sub.add_argument("--member", required=True)
    sub.add_argument("--cone", type=int, required=True)
    sub.add_argument("--atmosphere", required=True)
    sub.add_argument("--outcome", required=True)
    sub.add_argument("--pieces-protected", type=int, required=True)
    sub.add_argument("--on", required=True, help="ISO date")
    sub.add_argument("--note", default="")
    sub = saggar_sub.add_parser("expected", help="expected saggar size")
    sub.add_argument("--piece-diameter-cm", type=int, required=True)
    sub.add_argument("--piece-height-cm", type=int, required=True)
    sub.add_argument("--clearance-cm", type=int, default=3)
    sub = saggar_sub.add_parser("service", help="wash, patch or grind a saggar")
    sub.add_argument("code")
    sub.add_argument("--on", required=True, help="ISO date")
    sub.add_argument("--kind", required=True)
    sub.add_argument("--material-kg-tenths", type=int, required=True)
    sub.add_argument("--note", default="")
    sub = saggar_sub.add_parser("status", help="set saggar status")
    sub.add_argument("code")
    sub.add_argument("--status", required=True)
    for name, help_text in (
        ("show", "show a saggar"),
        ("firings", "saggar firing history"),
    ):
        sub = saggar_sub.add_parser(name, help=help_text)
        sub.add_argument("code")
        if name == "firings":
            sub.add_argument("--outcome", default="")
    listing = saggar_sub.add_parser("list", help="list saggars")
    listing.add_argument("--status", default="")
    listing.add_argument("--clay-type", default="")
    sub = saggar_sub.add_parser("attention", help="saggars needing attention")
    sub.add_argument("--on", required=True, help="ISO date")
    saggar_sub.add_parser("report", help="saggar report")
    sub = saggar_sub.add_parser("summary", help="saggar summary")
    sub.add_argument("--on", required=True, help="ISO date")

    grog_cmd = commands.add_parser("grog", help="grog batches")
    grog_sub = grog_cmd.add_subparsers(dest="subcommand", required=True)
    add = grog_sub.add_parser("add-grog", help="register a grog batch")
    add.add_argument("code", help="grog batch code")
    add.add_argument("--name", required=True)
    add.add_argument("--source", required=True)
    add.add_argument("--fired-cone", type=int, required=True)
    add.add_argument("--input-kg-tenths", type=int, required=True)
    add.add_argument("--crusher", required=True)
    add.add_argument("--food-safe", action="store_true")
    add.add_argument("--on", default="", help="ISO acquired date")
    sub = grog_sub.add_parser("grade", help="grade one mesh out of a batch")
    sub.add_argument("code")
    sub.add_argument("--member", required=True)
    sub.add_argument("--mesh", required=True)
    sub.add_argument("--output-kg-tenths", type=int, required=True)
    sub.add_argument("--on", required=True, help="ISO date")
    sub.add_argument("--note", default="")
    sub = grog_sub.add_parser("issue", help="issue graded grog")
    sub.add_argument("code")
    sub.add_argument("--mesh", required=True)
    sub.add_argument("--kg-tenths", type=int, required=True)
    sub.add_argument("--purpose", required=True)
    sub.add_argument("--on", required=True, help="ISO date")
    sub.add_argument("--note", default="")
    sub = grog_sub.add_parser("expected", help="expected grog yield")
    sub.add_argument("--input-kg-tenths", type=int, required=True)
    sub.add_argument("--source", required=True)
    sub = grog_sub.add_parser("status", help="set grog batch status")
    sub.add_argument("code")
    sub.add_argument("--status", required=True)
    for name, help_text in (
        ("show", "show a grog batch"),
        ("gradings", "grog grading history"),
        ("issues", "grog issue history"),
    ):
        sub = grog_sub.add_parser(name, help=help_text)
        sub.add_argument("code")
        if name == "gradings":
            sub.add_argument("--mesh", default="")
        if name == "issues":
            sub.add_argument("--purpose", default="")
    listing = grog_sub.add_parser("list", help="list grog batches")
    listing.add_argument("--status", default="")
    listing.add_argument("--source", default="")
    sub = grog_sub.add_parser("attention", help="grog batches needing attention")
    sub.add_argument("--on", required=True, help="ISO date")
    grog_sub.add_parser("report", help="grog report")
    sub = grog_sub.add_parser("summary", help="grog summary")
    sub.add_argument("--on", required=True, help="ISO date")

    planner = commands.add_parser(
        "planner", help="kiln capacity planning over a horizon"
    )
    planner_sub = planner.add_subparsers(dest="subcommand", required=True)
    capacity = planner_sub.add_parser(
        "capacity", help="project the firing queue against kiln slots"
    )
    capacity.add_argument("--weeks", type=int, default=4, help="horizon weeks")
    capacity.add_argument("--on", default="", help="ISO plan start date")
    capacity.add_argument("--kiln-down", default="", help="simulate losing this kiln")
    capacity.add_argument(
        "--extra-shift",
        action="store_true",
        help="extra shift works the turnaround the same day",
    )
    capacity.add_argument(
        "--turnaround-days",
        type=int,
        default=1,
        help="cooling/unload/reload days between firings",
    )

    faults = commands.add_parser("faults", help="firing fault root-cause analysis")
    faults_sub = faults.add_subparsers(dest="subcommand", required=True)
    report = faults_sub.add_parser(
        "report", help="fault rates, lift and findings over a window"
    )
    report.add_argument("--since", default="", help="ISO start date")
    report.add_argument("--until", default="", help="ISO end date")
    report.add_argument(
        "--min-sample",
        type=int,
        default=5,
        help="minimum firings before a group counts as evidence",
    )
