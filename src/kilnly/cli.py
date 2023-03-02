"""Command-line entry point.

Exit codes: 0 answered, 1 negative answer about valid input
(conflict, illegal transition, incompatibility), 2 unusable input
or environment. Errors print ``error [code]: message`` to stderr,
or a JSON object with --json.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Callable
from typing import Any

from . import (
    __version__,
    handlers_bookings,
    handlers_buckets,
    handlers_classes,
    handlers_commissions,
    handlers_core,
    handlers_costing,
    handlers_digest,
    handlers_energy,
    handlers_exhibitions,
    handlers_external,
    handlers_firings,
    handlers_furniture,
    handlers_giftcards,
    handlers_glazes,
    handlers_grading,
    handlers_kilns,
    handlers_loads,
    handlers_maintenance,
    handlers_materials,
    handlers_memberships,
    handlers_pieces,
    handlers_receiving,
    handlers_reclaim,
    handlers_repairs,
    handlers_sales,
    handlers_sets,
    handlers_shelves,
    handlers_shipping,
    handlers_tiles,
    handlers_tools,
    handlers_waste,
    handlers_wholesale,
)
from .errors import KilnlyError, ValidationError
from .parser import build_parser
from .store import SCHEMA_VERSION, Store

Handler = Callable[[Store, str, argparse.Namespace], tuple[Any, str]]

HANDLERS: dict[str, Handler] = {
    "member": handlers_core.member_handler,
    "clay": handlers_core.clay_handler,
    "invoice": handlers_core.invoice_handler,
    "audit": handlers_core.audit_handler,
    "glaze": handlers_glazes.glaze_handler,
    "piece": handlers_pieces.piece_handler,
    "kiln": handlers_kilns.kiln_handler,
    "schedule": handlers_kilns.schedule_handler,
    "load": handlers_loads.load_handler,
    "firing": handlers_firings.firing_handler,
    "resource": handlers_bookings.resource_handler,
    "booking": handlers_bookings.booking_handler,
    "waitlist": handlers_bookings.waitlist_handler,
    "pass": handlers_bookings.pass_handler,
    "shelf": handlers_shelves.shelf_handler,
    "rental": handlers_shelves.rental_handler,
    "commission": handlers_commissions.commission_handler,
    "material": handlers_materials.material_handler,
    "reclaim": handlers_reclaim.reclaim_handler,
    "maintenance": handlers_maintenance.maintenance_handler,
    "safety": handlers_maintenance.safety_handler,
    "venue": handlers_sales.venue_handler,
    "consignment": handlers_sales.consignment_handler,
    "sale": handlers_sales.sale_handler,
    "tile": handlers_tiles.tile_handler,
    "exhibition": handlers_exhibitions.exhibition_handler,
    "entry": handlers_exhibitions.entry_handler,
    "furniture": handlers_furniture.furniture_handler,
    "plan": handlers_memberships.plan_handler,
    "membership": handlers_memberships.membership_handler,
    "bucket": handlers_buckets.bucket_handler,
    "costing": handlers_costing.costing_handler,
    "gift-card": handlers_giftcards.gift_card_handler,
    "delivery": handlers_receiving.delivery_handler,
    "lot": handlers_receiving.lot_handler,
    "stocktake": handlers_receiving.stocktake_handler,
    "external-firing": handlers_external.external_handler,
    "shipment": handlers_shipping.shipment_handler,
    "repair": handlers_repairs.repair_handler,
    "quality": handlers_grading.quality_handler,
    "energy": handlers_energy.energy_handler,
    "set": handlers_sets.set_handler,
    "tool": handlers_tools.tool_handler,
    "wholesale": handlers_wholesale.wholesale_handler,
    "waste": handlers_waste.waste_handler,
    "class": handlers_classes.class_handler,
    "digest": handlers_digest.digest_handler,
    "data": handlers_digest.data_handler,
}

READ_ONLY = {
    ("member", "show"),
    ("member", "list"),
    ("clay", "show"),
    ("clay", "list"),
    ("invoice", "show"),
    ("invoice", "list"),
    ("invoice", "balance"),
    ("audit", ""),
    ("glaze", "show"),
    ("glaze", "list"),
    ("glaze", "scale"),
    ("glaze", "check"),
    ("glaze", "layers"),
    ("piece", "show"),
    ("piece", "list"),
    ("piece", "history"),
    ("piece", "drying"),
    ("kiln", "show"),
    ("kiln", "list"),
    ("kiln", "service-due"),
    ("schedule", "show"),
    ("schedule", "list"),
    ("schedule", "energy"),
    ("load", "show"),
    ("load", "list"),
    ("load", "packing"),
    ("firing", "show"),
    ("firing", "list"),
    ("firing", "stats"),
    ("firing", "readings"),
    ("firing", "curve"),
    ("firing", "cone-packs"),
    ("firing", "uniformity"),
    ("resource", "show"),
    ("resource", "list"),
    ("booking", "show"),
    ("booking", "list"),
    ("booking", "availability"),
    ("waitlist", "show"),
    ("waitlist", "list"),
    ("waitlist", "summary"),
    ("pass", "show"),
    ("pass", "list"),
    ("pass", "expiring"),
    ("shelf", "show"),
    ("shelf", "list"),
    ("shelf", "occupancy"),
    ("shelf", "expiring"),
    ("rental", "show"),
    ("rental", "list"),
    ("rental", "member-summary"),
    ("commission", "show"),
    ("commission", "list"),
    ("commission", "overdue"),
    ("commission", "pipeline"),
    ("commission", "workload"),
    ("material", "show"),
    ("material", "list"),
    ("material", "movements"),
    ("material", "reorder"),
    ("material", "summary"),
    ("reclaim", "show"),
    ("reclaim", "list"),
    ("reclaim", "contributions"),
    ("reclaim", "blend"),
    ("reclaim", "stale"),
    ("reclaim", "summary"),
    ("maintenance", "show"),
    ("maintenance", "list"),
    ("maintenance", "overdue"),
    ("maintenance", "summary"),
    ("safety", "list"),
    ("safety", "compliance"),
    ("safety", "summary"),
    ("safety", "chemical-show"),
    ("safety", "chemical-list"),
    ("safety", "cleaning-list"),
    ("safety", "cleaning-status"),
    ("safety", "clearance"),
    ("safety", "attention"),
    ("venue", "show"),
    ("venue", "list"),
    ("consignment", "show"),
    ("consignment", "list"),
    ("consignment", "rotation"),
    ("consignment", "payouts"),
    ("sale", "show"),
    ("sale", "list"),
    ("sale", "summary"),
    ("tile", "show"),
    ("tile", "list"),
    ("tile", "compare"),
    ("tile", "best"),
    ("tile", "untested"),
    ("tile", "defects"),
    ("tile", "approval"),
    ("exhibition", "show"),
    ("exhibition", "list"),
    ("exhibition", "report"),
    ("entry", "show"),
    ("entry", "list"),
    ("furniture", "show"),
    ("furniture", "list"),
    ("furniture", "load"),
    ("furniture", "stack"),
    ("furniture", "wash-due"),
    ("furniture", "summary"),
    ("plan", "show"),
    ("plan", "list"),
    ("membership", "show"),
    ("membership", "list"),
    ("membership", "charges"),
    ("membership", "arrears"),
    ("membership", "statement"),
    ("membership", "entitlements"),
    ("membership", "summary"),
    ("bucket", "show"),
    ("bucket", "list"),
    ("bucket", "attention"),
    ("bucket", "summary"),
    ("costing", "show"),
    ("costing", "list"),
    ("costing", "underpriced"),
    ("costing", "margins"),
    ("costing", "summary"),
    ("gift-card", "show"),
    ("gift-card", "list"),
    ("gift-card", "liability"),
    ("delivery", "show"),
    ("delivery", "list"),
    ("delivery", "summary"),
    ("lot", "list"),
    ("lot", "expiring"),
    ("stocktake", "show"),
    ("stocktake", "list"),
    ("external-firing", "show"),
    ("external-firing", "list"),
    ("external-firing", "queue-report"),
    ("external-firing", "overdue"),
    ("external-firing", "summary"),
    ("shipment", "show"),
    ("shipment", "list"),
    ("shipment", "in-transit"),
    ("shipment", "overdue"),
    ("shipment", "claims"),
    ("shipment", "summary"),
    ("repair", "show"),
    ("repair", "list"),
    ("repair", "queue"),
    ("repair", "overdue"),
    ("repair", "warranty-report"),
    ("repair", "summary"),
    ("quality", "show"),
    ("quality", "list"),
    ("quality", "piece"),
    ("quality", "uninspected"),
    ("quality", "seconds"),
    ("quality", "flaws"),
    ("quality", "summary"),
    ("energy", "show"),
    ("energy", "list"),
    ("energy", "readings"),
    ("energy", "unmetered"),
    ("energy", "variance"),
    ("energy", "members"),
    ("energy", "summary"),
    ("set", "show"),
    ("set", "list"),
    ("set", "summary"),
    ("tool", "show"),
    ("tool", "list"),
    ("tool", "loan-show"),
    ("tool", "loans"),
    ("tool", "overdue"),
    ("tool", "maintenance-due"),
    ("tool", "summary"),
    ("wholesale", "account-show"),
    ("wholesale", "account-list"),
    ("wholesale", "order-show"),
    ("wholesale", "order-list"),
    ("wholesale", "invoice-show"),
    ("wholesale", "invoice-list"),
    ("wholesale", "statement"),
    ("wholesale", "overdue"),
    ("wholesale", "makers"),
    ("wholesale", "summary"),
    ("waste", "drum-show"),
    ("waste", "drum-list"),
    ("waste", "manifest-show"),
    ("waste", "manifest-list"),
    ("waste", "overdue"),
    ("waste", "inspection-due"),
    ("waste", "fill-alerts"),
    ("waste", "allocations"),
    ("waste", "summary"),
    ("class", "show"),
    ("class", "list"),
    ("class", "roster"),
    ("class", "fill"),
    ("class", "instructor"),
    ("class", "revenue"),
    ("class", "summary"),
    ("digest", ""),
    ("data", "verify"),
}


def _is_read_only(args: argparse.Namespace) -> bool:
    return (args.command, getattr(args, "subcommand", "") or "") in READ_ONLY


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    db_path = args.db or os.environ.get("KILNLY_DB") or "kilnly.db"
    actor = args.actor or os.environ.get("KILNLY_ACTOR") or ""
    try:
        if args.command != "init" and not _is_read_only(args) and not actor:
            raise ValidationError(
                "an actor is required to make changes"
                " (pass --actor or set KILNLY_ACTOR)"
            )
        with Store(db_path) as store:
            if args.command == "init":
                data: Any = {
                    "db": db_path,
                    "schema_version": SCHEMA_VERSION,
                    "version": __version__,
                }
                text = (
                    f"kilnly {__version__} database ready at {db_path}"
                    f" (schema v{SCHEMA_VERSION})"
                )
            else:
                data, text = HANDLERS[args.command](store, actor, args)
    except KilnlyError as exc:
        if args.json:
            print(
                json.dumps({"error": exc.code, "message": exc.message}, indent=2),
                file=sys.stderr,
            )
        else:
            print(f"error [{exc.code}]: {exc.message}", file=sys.stderr)
        return exc.exit_code
    if args.json:
        print(json.dumps(data, indent=2, default=str))
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
