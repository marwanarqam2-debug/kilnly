"""Command-line entry point.

Exit codes: 0 answered, 1 negative answer about valid input
(conflict, illegal transition, incompatibility), 2 unusable input
or environment. Errors print ``error [code]: message`` to stderr,
or a JSON object with --json.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from collections.abc import Callable
from typing import Any

from . import (
    __version__,
    handlers_abandoned,
    handlers_access,
    handlers_ashwash,
    handlers_assembly,
    handlers_auctions,
    handlers_ballmill,
    handlers_bats,
    handlers_blends,
    handlers_blunger,
    handlers_bodyblends,
    handlers_bookings,
    handlers_buckets,
    handlers_calibration,
    handlers_casting,
    handlers_catalogue,
    handlers_certs,
    handlers_chemistry,
    handlers_chucks,
    handlers_claims,
    handlers_classes,
    handlers_claytrap,
    handlers_colour,
    handlers_commissions,
    handlers_core,
    handlers_costing,
    handlers_credits,
    handlers_dampboxes,
    handlers_decals,
    handlers_decoration,
    handlers_digest,
    handlers_doctor,
    handlers_elements,
    handlers_energy,
    handlers_exhibitions,
    handlers_external,
    handlers_extruder,
    handlers_faults,
    handlers_filterpress,
    handlers_firings,
    handlers_forms,
    handlers_fuel,
    handlers_furniture,
    handlers_giftcards,
    handlers_glazes,
    handlers_grading,
    handlers_grog,
    handlers_kilns,
    handlers_kilnwash,
    handlers_lab,
    handlers_layaway,
    handlers_loads,
    handlers_maintenance,
    handlers_materials,
    handlers_memberships,
    handlers_mentorship,
    handlers_parties,
    handlers_periods,
    handlers_pieces,
    handlers_pitfire,
    handlers_planner,
    handlers_provenance,
    handlers_pugmill,
    handlers_queue,
    handlers_raku,
    handlers_receiving,
    handlers_reclaim,
    handlers_relining,
    handlers_repairs,
    handlers_residencies,
    handlers_retention,
    handlers_returns,
    handlers_saggar,
    handlers_sales,
    handlers_series,
    handlers_sets,
    handlers_shelves,
    handlers_shipping,
    handlers_sieve,
    handlers_slabroller,
    handlers_sodafire,
    handlers_spraybooth,
    handlers_statements,
    handlers_stoking,
    handlers_terrasig,
    handlers_tiles,
    handlers_tools,
    handlers_volunteers,
    handlers_waste,
    handlers_watch,
    handlers_wedging,
    handlers_wholesale,
    handlers_wildclay,
)
from .errors import KilnlyError, ValidationError
from .observability import configure_logging
from .parser import build_parser
from .readonly import READ_ONLY
from .store import SCHEMA_VERSION, Store

Handler = Callable[[Store, str, argparse.Namespace], tuple[Any, str]]

logger = logging.getLogger("kilnly")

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
    "mold": handlers_casting.mold_handler,
    "slip": handlers_casting.slip_handler,
    "casting": handlers_casting.casting_handler,
    "layaway": handlers_layaway.layaway_handler,
    "residency": handlers_residencies.residency_handler,
    "lab": handlers_lab.lab_handler,
    "credits": handlers_credits.credits_handler,
    "cert": handlers_certs.cert_handler,
    "claim": handlers_claims.claim_handler,
    "access": handlers_access.access_handler,
    "return": handlers_returns.return_handler,
    "mentorship": handlers_mentorship.mentorship_handler,
    "party": handlers_parties.party_handler,
    "provenance": handlers_provenance.provenance_handler,
    "volunteer": handlers_volunteers.volunteer_handler,
    "shift": handlers_volunteers.shift_handler,
    "chemistry": handlers_chemistry.chemistry_handler,
    "element": handlers_elements.element_handler,
    "queue": handlers_queue.queue_handler,
    "abandoned": handlers_abandoned.abandoned_handler,
    "auction": handlers_auctions.auction_handler,
    "colour": handlers_colour.colour_handler,
    "blend": handlers_blends.blend_handler,
    "bodyblend": handlers_bodyblends.bodyblend_handler,
    "dampbox": handlers_dampboxes.dampbox_handler,
    "catalogue": handlers_catalogue.catalogue_handler,
    "watch": handlers_watch.watch_handler,
    "relining": handlers_relining.relining_handler,
    "decoration": handlers_decoration.decoration_handler,
    "stoking": handlers_stoking.stoking_handler,
    "series": handlers_series.series_handler,
    "assembly": handlers_assembly.assembly_handler,
    "thermocouple": handlers_calibration.calibration_handler,
    "decal": handlers_decals.decal_handler,
    "raku": handlers_raku.raku_handler,
    "wildclay": handlers_wildclay.wildclay_handler,
    "extruder": handlers_extruder.extruder_handler,
    "slabroller": handlers_slabroller.slabroller_handler,
    "ballmill": handlers_ballmill.ballmill_handler,
    "ashwash": handlers_ashwash.ashwash_handler,
    "terrasig": handlers_terrasig.terrasig_handler,
    "sodafire": handlers_sodafire.sodafire_handler,
    "spraybooth": handlers_spraybooth.spraybooth_handler,
    "wedging": handlers_wedging.wedging_handler,
    "kilnwash": handlers_kilnwash.kilnwash_handler,
    "form": handlers_forms.forms_handler,
    "chuck": handlers_chucks.chucks_handler,
    "pitfire": handlers_pitfire.pitfire_handler,
    "filterpress": handlers_filterpress.filterpress_handler,
    "pugmill": handlers_pugmill.pugmill_handler,
    "blunger": handlers_blunger.blunger_handler,
    "sieve": handlers_sieve.sieve_handler,
    "claytrap": handlers_claytrap.claytrap_handler,
    "grog": handlers_grog.grog_handler,
    "saggar": handlers_saggar.saggar_handler,
    "fuel": handlers_fuel.fuel_handler,
    "bat": handlers_bats.bat_handler,
    "digest": handlers_digest.digest_handler,
    "valuation": handlers_digest.valuation_handler,
    "doctor": handlers_doctor.doctor_handler,
    "period": handlers_periods.period_handler,
    "planner": handlers_planner.planner_handler,
    "statement": handlers_statements.statement_handler,
    "faults": handlers_faults.faults_handler,
    "retention": handlers_retention.retention_handler,
    "data": handlers_digest.data_handler,
}


def _is_read_only(args: argparse.Namespace) -> bool:
    return (args.command, getattr(args, "subcommand", "") or "") in READ_ONLY


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        configure_logging(verbose=args.verbose)
    except KilnlyError as exc:
        print(f"error [{exc.code}]: {exc.message}", file=sys.stderr)
        return exc.exit_code
    logger.info(
        "command %s %s actor=%s",
        args.command,
        getattr(args, "subcommand", "") or "-",
        args.actor or os.environ.get("KILNLY_ACTOR") or "-",
    )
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
        logger.warning("command failed [%s]: %s", exc.code, exc.message)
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
