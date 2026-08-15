"""Packing and shipping: sold and commission ware out the door.

Ceramics break in transit when packing is improvised, so a shipment
is built around a checklist derived from what is actually in the
box. Each piece carries a fragility class from its form (a teapot's
spout and handle are not a tile), the checklist is generated from
the most fragile piece and the piece count — bubble wrap and void
fill always, double-boxing and fragile labels for high fragility,
corner protectors for plates and tiles, dividers when pieces share
a box — and the parcel cannot be marked packed until every item is
checked off by name.

Only finished or sold ware ships, a piece sits in at most one live
shipment, and insured value is capped at what the ware actually
sold (or is priced) for: insuring a $40 mug for $400 is fraud with
extra steps. Postage is estimated from billable weight — the
greater of scale weight and dimensional weight — by service and
zone, plus insurance premium and packing materials, and invoiced
to the member exactly once; dispatch waits until the charge is
settled. Tracking events move the parcel through dispatched and
in-transit to a signed delivery; returns restock undamaged ware to
finished, damage opens a claim capped at the insured value, and
the reports name what is in transit, what is overdue, and what
claims are still open.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from typing import Any

from . import billing, commissions, members, pieces
from .errors import (
    ConflictError,
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .store import Store, grouped_rows, lookup_code_or_id, rows_by_id
from .values import (
    now_iso,
    parse_date,
    require_choice,
    require_code,
    require_text,
)

ZONES = ("domestic", "regional", "international")
CARRIERS = ("post", "courier", "freight", "pickup")
SERVICES = ("standard", "express", "overnight")
STATUSES = (
    "draft",
    "packed",
    "labelled",
    "dispatched",
    "in_transit",
    "delivered",
    "returned",
    "damaged",
    "cancelled",
)
LIVE_STATUSES = ("draft", "packed", "labelled", "dispatched", "in_transit")
FRAGILITY_BY_FORM = {
    "teapot": "high",
    "vase": "high",
    "sculpture": "high",
    "plate": "medium",
    "bowl": "medium",
    "mug": "medium",
    "tile": "low",
    "other": "medium",
}
FRAGILITY_RANK = {"low": 0, "medium": 1, "high": 2}
PACKING_MATERIALS = (
    "bubble_wrap",
    "void_fill",
    "double_box",
    "fragile_label",
    "corner_protectors",
    "moisture_barrier",
    "divider",
)
# Postage: base plus per-billable-kg, by service; zone multiplies.
SERVICE_BASE_CENTS = {"standard": 600, "express": 1400, "overnight": 2600}
SERVICE_PER_KG_CENTS = {"standard": 180, "express": 420, "overnight": 800}
ZONE_MULTIPLIER_TENTHS = {"domestic": 10, "regional": 16, "international": 28}
TRANSIT_DAYS = {
    ("standard", "domestic"): 4,
    ("standard", "regional"): 7,
    ("standard", "international"): 14,
    ("express", "domestic"): 2,
    ("express", "regional"): 4,
    ("express", "international"): 7,
    ("overnight", "domestic"): 1,
    ("overnight", "regional"): 2,
    ("overnight", "international"): 4,
}
PACKING_CENTS = {
    "bubble_wrap": 60,
    "void_fill": 40,
    "double_box": 250,
    "fragile_label": 20,
    "corner_protectors": 80,
    "moisture_barrier": 50,
    "divider": 90,
}
INSURANCE_TENTHS = 20  # 2.0% of insured value
INSURANCE_MIN_CENTS = 100
MAX_PARCEL_GRAMS = 70_000


def fragility_of(piece: dict[str, Any]) -> str:
    fragility = FRAGILITY_BY_FORM.get(str(piece["form"]), "medium")
    # Thin walls break however sturdy the form looks.
    if int(piece["thickness_mm"]) <= 4 and fragility == "medium":
        fragility = "high"
    return fragility


def required_packing(linked: list[dict[str, Any]]) -> list[str]:
    """Checklist materials for the ware actually in the box."""
    if not linked:
        return []
    worst = max(FRAGILITY_RANK[str(p["fragility"])] for p in linked)
    materials = ["bubble_wrap", "void_fill"]
    if worst >= 1:
        materials.append("fragile_label")
    if worst == 2:
        materials.extend(["double_box", "moisture_barrier"])
    if any(p["form"] in ("plate", "tile") for p in linked):
        materials.append("corner_protectors")
    if len(linked) > 1:
        materials.append("divider")
    return materials


def dimensional_grams(length_mm: int, width_mm: int, height_mm: int) -> int:
    """Carrier dimensional weight: volume (cm3) / 5, in grams."""
    return length_mm * width_mm * height_mm // 5000


def postage_estimate(
    *,
    service: str,
    zone: str,
    parcel_weight_grams: int,
    length_mm: int,
    width_mm: int,
    height_mm: int,
    insured_value_cents: int,
    packing_materials: list[str],
) -> dict[str, Any]:
    service = require_choice(service, SERVICES, "service")
    zone = require_choice(zone, ZONES, "zone")
    dim = dimensional_grams(length_mm, width_mm, height_mm)
    billable = max(parcel_weight_grams, dim)
    kg = -(-billable // 1000)
    raw = SERVICE_BASE_CENTS[service] + kg * SERVICE_PER_KG_CENTS[service]
    postage = raw * ZONE_MULTIPLIER_TENTHS[zone] // 10
    insurance = 0
    if insured_value_cents > 0:
        insurance = max(
            insured_value_cents * INSURANCE_TENTHS // 1000, INSURANCE_MIN_CENTS
        )
    packing = sum(PACKING_CENTS[m] for m in packing_materials)
    return {
        "dimensional_grams": dim,
        "billable_grams": billable,
        "billable_kg": kg,
        "postage_cents": postage,
        "insurance_cents": insurance,
        "packing_cents": packing,
        "total_cents": postage + insurance + packing,
    }


def _event(
    store: Store,
    shipment_id: int,
    kind: str,
    from_status: str,
    to_status: str,
    note: str,
    on: date,
    location: str = "",
    amount_cents: int = 0,
) -> None:
    store.conn.execute(
        "INSERT INTO shipment_events (shipment_id, kind, from_status,"
        " to_status, location, note, amount_cents, on_date, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            shipment_id,
            kind,
            from_status,
            to_status,
            location,
            note,
            amount_cents,
            on.isoformat(),
            now_iso(),
        ),
    )


def _sync_packing(store: Store, shipment_id: int) -> None:
    """Regenerate unchecked checklist rows to match the box contents."""
    linked = _linked(store, shipment_id)
    wanted = required_packing(linked)
    existing = {
        str(row["material"]): row
        for row in store.all(
            "SELECT * FROM shipment_packing WHERE shipment_id = ?", (shipment_id,)
        )
    }
    for material, row in existing.items():
        if material not in wanted and not row["checked_on"]:
            store.conn.execute(
                "DELETE FROM shipment_packing WHERE id = ?", (row["id"],)
            )
    for material in wanted:
        if material not in existing:
            store.conn.execute(
                "INSERT INTO shipment_packing (shipment_id, material,"
                " created_at) VALUES (?, ?, ?)",
                (shipment_id, material, now_iso()),
            )


def _linked(store: Store, shipment_id: int) -> list[dict[str, Any]]:
    rows = store.all(
        "SELECT sp.*, p.code AS piece_code, p.form, p.status AS piece_status,"
        " p.weight_grams FROM shipment_pieces sp"
        " JOIN pieces p ON p.id = sp.piece_id"
        " WHERE sp.shipment_id = ? ORDER BY p.code",
        (shipment_id,),
    )
    return rows


def create_shipment(
    store: Store,
    actor: str,
    *,
    code: str,
    member_ref: str | int,
    recipient: str,
    address: str = "",
    city: str = "",
    postcode: str = "",
    country: str = "",
    zone: str = "domestic",
    carrier: str = "post",
    service: str = "standard",
    commission_ref: str | int = "",
    created_on: str | date | None = None,
    notes: str = "",
) -> dict[str, Any]:
    code = require_code(code, "shipment code")
    recipient = require_text(recipient, "recipient")
    zone = require_choice(zone, ZONES, "zone")
    carrier = require_choice(carrier, CARRIERS, "carrier")
    service = require_choice(service, SERVICES, "service")
    if carrier == "pickup" and service != "standard":
        raise ValidationError("pickup shipments have no express service")
    created = parse_date(created_on, "created date") if created_on else date.today()
    try:
        with store.write(actor, "shipment.create", "shipment", detail={"code": code}):
            member = members.require_active(store, member_ref)
            commission_id = None
            if commission_ref:
                commission = commissions.get_commission(store, commission_ref)
                if commission["status"] not in ("ready", "delivered", "in_progress"):
                    raise TransitionError(
                        f"commission {commission['code']} is"
                        f" {commission['status']}; its ware is not shippable yet"
                    )
                commission_id = int(commission["id"])
            cursor = store.conn.execute(
                "INSERT INTO shipments (code, member_id, commission_id,"
                " recipient, address, city, postcode, country, zone,"
                " carrier, service, status, created_on, notes, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'draft', ?, ?, ?)",
                (
                    code,
                    member["id"],
                    commission_id,
                    recipient,
                    address.strip(),
                    city.strip(),
                    postcode.strip(),
                    country.strip(),
                    zone,
                    carrier,
                    service,
                    created.isoformat(),
                    notes.strip(),
                    now_iso(),
                ),
            )
            shipment_id = int(cursor.lastrowid or 0)
            _event(store, shipment_id, "created", "", "draft", "", created)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"shipment code already exists: {code}"
        ) from exc
    return get_shipment(store, shipment_id)


def _decorate_shipment(
    row: dict[str, Any],
    member_code: Any,
    commission_code: Any,
    linked: list[dict[str, Any]],
    packing: list[dict[str, Any]],
    events: list[dict[str, Any]],
    invoice: dict[str, Any] | None,
    when: date,
) -> dict[str, Any]:
    total = (
        int(row["postage_cents"])
        + int(row["insurance_cents"])
        + int(row["packing_cents"])
    )
    settled = int(row["counter_paid_cents"]) + billing.charge_paid_cents(invoice)
    overdue_days = 0
    if row["expected_on"] and row["status"] in ("dispatched", "in_transit"):
        overdue_days = max((when - parse_date(str(row["expected_on"]))).days, 0)
    return {
        **row,
        "member_code": member_code,
        "commission_code": commission_code,
        "pieces": linked,
        "piece_count": len(linked),
        "ware_value_cents": sum(int(p["value_cents"]) for p in linked),
        "ware_weight_grams": sum(int(p["weight_grams"]) for p in linked),
        "packing": packing,
        "packing_checked": sum(1 for p in packing if p["checked_on"]),
        "packing_required": len(packing),
        "events": events,
        "total_cents": total,
        "settled_cents": settled,
        "balance_cents": max(total - settled, 0),
        "invoice_id": int(invoice["id"]) if invoice else None,
        "invoice_state": billing.charge_state(invoice),
        "overdue_days": overdue_days,
    }


def _decorate_rows(
    store: Store, rows: list[dict[str, Any]], when: date
) -> list[dict[str, Any]]:
    ids = [int(row["id"]) for row in rows]
    member_rows = rows_by_id(store, "members", [int(row["member_id"]) for row in rows])
    commission_rows = rows_by_id(
        store,
        "commissions",
        [int(row["commission_id"]) for row in rows if row["commission_id"] is not None],
    )
    linked: dict[int, list[dict[str, Any]]] = {key: [] for key in ids}
    if ids:
        marks = ", ".join("?" for _ in ids)
        # Linked pieces read in piece-code order, as _linked does;
        # grouping keeps that order within each shipment.
        for entry in store.all(
            "SELECT sp.*, p.code AS piece_code, p.form,"  # noqa: S608
            " p.status AS piece_status, p.weight_grams"
            " FROM shipment_pieces sp JOIN pieces p ON p.id = sp.piece_id"
            f" WHERE sp.shipment_id IN ({marks}) ORDER BY p.code",
            tuple(ids),
        ):
            linked[int(entry["shipment_id"])].append(entry)
    packing = grouped_rows(
        store, "shipment_packing", "shipment_id", ids, frozenset({"shipment_id"})
    )
    events = grouped_rows(
        store, "shipment_events", "shipment_id", ids, frozenset({"shipment_id"})
    )
    invoices = billing.charge_invoices(store, "shipment", ids)
    return [
        _decorate_shipment(
            row,
            member_rows[int(row["member_id"])]["code"],
            (
                commission_rows[int(row["commission_id"])]["code"]
                if row["commission_id"] is not None
                else None
            ),
            linked[int(row["id"])],
            packing[int(row["id"])],
            events[int(row["id"])],
            invoices[int(row["id"])],
            when,
        )
        for row in rows
    ]


def get_shipment(
    store: Store, ref: str | int, *, on: str | date | None = None
) -> dict[str, Any]:
    row = lookup_code_or_id(store, "shipments", ref)
    if row is None:
        raise NotFoundError(f"shipment not found: {ref}")
    when = parse_date(on, "report date") if on else date.today()
    return _decorate_rows(store, [row], when)[0]


def list_shipments(
    store: Store, *, status: str = "", carrier: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, STATUSES, "shipment status"))
    if carrier:
        clauses.append("carrier = ?")
        params.append(require_choice(carrier, CARRIERS, "carrier"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM shipments{where} ORDER BY created_on, id",  # noqa: S608
        tuple(params),
    )
    return _decorate_rows(store, rows, date.today())


def add_piece(
    store: Store, actor: str, ref: str | int, *, piece_ref: str | int
) -> dict[str, Any]:
    """Put finished/sold ware in the box; one live shipment per piece."""
    with store.write(actor, "shipment.add_piece", "shipment"):
        shipment = get_shipment(store, ref)
        if shipment["status"] != "draft":
            raise TransitionError(
                f"ware is added to a draft shipment, not {shipment['status']}"
            )
        piece = pieces.get_piece(store, piece_ref)
        if piece["status"] not in ("finished", "sold"):
            raise TransitionError(
                f"piece {piece['code']} is {piece['status']}; only finished"
                " or sold ware ships"
            )
        live = store.one(
            "SELECT s.code AS code FROM shipment_pieces sp"
            " JOIN shipments s ON s.id = sp.shipment_id"
            " WHERE sp.piece_id = ? AND s.id != ?"
            " AND s.status IN ('draft', 'packed', 'labelled', 'dispatched',"
            " 'in_transit')",
            (piece["id"], shipment["id"]),
        )
        if live is not None:
            raise ConflictError(
                f"piece {piece['code']} is already in live shipment" f" {live['code']}"
            )
        value = int(piece["sold_price_cents"] or piece["price_cents"])
        try:
            store.conn.execute(
                "INSERT INTO shipment_pieces (shipment_id, piece_id,"
                " value_cents, fragility, created_at) VALUES (?, ?, ?, ?, ?)",
                (shipment["id"], piece["id"], value, fragility_of(piece), now_iso()),
            )
        except sqlite3.IntegrityError as exc:
            raise conflict_or_validation(
                exc, f"piece {piece['code']} is already in this shipment"
            ) from exc
        _sync_packing(store, int(shipment["id"]))
    return get_shipment(store, int(shipment["id"]))


def remove_piece(
    store: Store, actor: str, ref: str | int, *, piece_ref: str | int
) -> dict[str, Any]:
    with store.write(actor, "shipment.remove_piece", "shipment"):
        shipment = get_shipment(store, ref)
        if shipment["status"] != "draft":
            raise TransitionError(
                f"ware is removed from a draft shipment, not {shipment['status']}"
            )
        piece = pieces.get_piece(store, piece_ref)
        cursor = store.conn.execute(
            "DELETE FROM shipment_pieces WHERE shipment_id = ? AND piece_id = ?",
            (shipment["id"], piece["id"]),
        )
        if cursor.rowcount == 0:
            raise NotFoundError(
                f"piece {piece['code']} is not in shipment {shipment['code']}"
            )
        _sync_packing(store, int(shipment["id"]))
    return get_shipment(store, int(shipment["id"]))


def set_parcel(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    parcel_weight_grams: int,
    length_mm: int,
    width_mm: int,
    height_mm: int,
    insured_value_cents: int = 0,
) -> dict[str, Any]:
    """Weigh and measure the parcel; price postage, insurance, packing."""
    if parcel_weight_grams <= 0:
        raise ValidationError("parcel weight must be positive")
    if parcel_weight_grams > MAX_PARCEL_GRAMS:
        raise ValidationError(
            f"parcel is over the {MAX_PARCEL_GRAMS}g carrier limit; split it"
        )
    if min(length_mm, width_mm, height_mm) <= 0:
        raise ValidationError("parcel dimensions must be positive")
    if insured_value_cents < 0:
        raise ValidationError("insured value must not be negative")
    with store.write(actor, "shipment.set_parcel", "shipment"):
        shipment = get_shipment(store, ref)
        if shipment["status"] not in ("draft", "packed"):
            raise TransitionError(
                f"a {shipment['status']} parcel cannot be re-measured"
            )
        if not shipment["pieces"]:
            raise TransitionError("an empty shipment has no parcel to weigh")
        if parcel_weight_grams < int(shipment["ware_weight_grams"]):
            raise ValidationError(
                f"parcel weighs {parcel_weight_grams}g but the ware alone"
                f" is {shipment['ware_weight_grams']}g; the scale or the"
                " box contents are wrong"
            )
        if insured_value_cents > int(shipment["ware_value_cents"]):
            raise ValidationError(
                f"insured value {insured_value_cents} exceeds the ware"
                f" value {shipment['ware_value_cents']} cents; insurance"
                " covers what the ware sold for, no more"
            )
        estimate = postage_estimate(
            service=str(shipment["service"]),
            zone=str(shipment["zone"]),
            parcel_weight_grams=parcel_weight_grams,
            length_mm=length_mm,
            width_mm=width_mm,
            height_mm=height_mm,
            insured_value_cents=insured_value_cents,
            packing_materials=[str(p["material"]) for p in shipment["packing"]],
        )
        store.conn.execute(
            "UPDATE shipments SET parcel_weight_grams = ?, length_mm = ?,"
            " width_mm = ?, height_mm = ?, insured_value_cents = ?,"
            " postage_cents = ?, insurance_cents = ?, packing_cents = ?"
            " WHERE id = ?",
            (
                parcel_weight_grams,
                length_mm,
                width_mm,
                height_mm,
                insured_value_cents,
                estimate["postage_cents"],
                estimate["insurance_cents"],
                estimate["packing_cents"],
                shipment["id"],
            ),
        )
    result = get_shipment(store, int(shipment["id"]))
    result["estimate"] = estimate
    return result


def check_packing(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    material: str,
    on: str | date | None = None,
) -> dict[str, Any]:
    material = require_choice(material, PACKING_MATERIALS, "packing material")
    when = parse_date(on, "packing date") if on else date.today()
    with store.write(actor, "shipment.check_packing", "shipment"):
        shipment = get_shipment(store, ref)
        if shipment["status"] != "draft":
            raise TransitionError(
                f"packing is checked on a draft shipment, not {shipment['status']}"
            )
        row = store.one(
            "SELECT * FROM shipment_packing WHERE shipment_id = ?" " AND material = ?",
            (shipment["id"], material),
        )
        if row is None:
            raise ValidationError(
                f"{material} is not on this shipment's checklist"
                f" ({', '.join(p['material'] for p in shipment['packing'])})"
            )
        if row["checked_on"]:
            raise ConflictError(f"{material} was already checked off")
        store.conn.execute(
            "UPDATE shipment_packing SET checked_on = ?, checked_by = ?"
            " WHERE id = ?",
            (when.isoformat(), actor, row["id"]),
        )
    return get_shipment(store, int(shipment["id"]))


def _transition(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    action: str,
    allowed: tuple[str, ...],
    target: str,
    on: date,
    note: str = "",
    location: str = "",
    updates: dict[str, Any] | None = None,
) -> dict[str, Any]:
    with store.write(actor, f"shipment.{action}", "shipment"):
        shipment = get_shipment(store, ref, on=on)
        if shipment["status"] not in allowed:
            raise TransitionError(
                f"cannot {action} a {shipment['status']} shipment"
                f" (needs {' or '.join(allowed)})"
            )
        fields = {"status": target, **(updates or {})}
        assignments = ", ".join(f"{column} = ?" for column in fields)
        store.conn.execute(
            f"UPDATE shipments SET {assignments} WHERE id = ?",  # noqa: S608
            (*fields.values(), shipment["id"]),
        )
        _event(
            store,
            int(shipment["id"]),
            action,
            str(shipment["status"]),
            target,
            note,
            on,
            location=location,
        )
    return get_shipment(store, int(shipment["id"]), on=on)


def mark_packed(
    store: Store, actor: str, ref: str | int, *, on: str | date | None = None
) -> dict[str, Any]:
    """Packed only when the checklist is complete and parcel priced."""
    when = parse_date(on, "packed date") if on else date.today()
    with store.write(actor, "shipment.packed", "shipment"):
        shipment = get_shipment(store, ref)
        if shipment["status"] != "draft":
            raise TransitionError(
                f"only a draft shipment is packed, not {shipment['status']}"
            )
        if not shipment["pieces"]:
            raise TransitionError("an empty shipment cannot be packed")
        unchecked = [
            str(p["material"]) for p in shipment["packing"] if not p["checked_on"]
        ]
        if unchecked:
            raise TransitionError(
                "packing checklist incomplete: " + ", ".join(unchecked)
            )
        if not shipment["parcel_weight_grams"]:
            raise TransitionError("weigh and measure the parcel before packing it shut")
        store.conn.execute(
            "UPDATE shipments SET status = 'packed' WHERE id = ?",
            (shipment["id"],),
        )
        _event(store, int(shipment["id"]), "packed", "draft", "packed", "", when)
    return get_shipment(store, int(shipment["id"]))


def label_shipment(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    tracking_code: str,
    on: str | date | None = None,
) -> dict[str, Any]:
    tracking_code = require_code(tracking_code, "tracking code")
    when = parse_date(on, "label date") if on else date.today()
    try:
        return _transition(
            store,
            actor,
            ref,
            action="labelled",
            allowed=("packed",),
            target="labelled",
            on=when,
            note=f"tracking {tracking_code}",
            updates={"tracking_code": tracking_code},
        )
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"tracking code already in use: {tracking_code}"
        ) from exc


def invoice_shipment(store: Store, actor: str, ref: str | int) -> dict[str, Any]:
    """Invoice postage, insurance and packing exactly once."""
    with store.write(actor, "shipment.invoice", "shipment"):
        shipment = get_shipment(store, ref)
        if shipment["status"] not in (
            "packed",
            "labelled",
            "dispatched",
            "in_transit",
            "delivered",
        ):
            raise TransitionError(
                f"a {shipment['status']} shipment is not invoiced; pack"
                " and price it first"
            )
        if shipment["invoice_id"] is not None:
            raise ConflictError(
                f"shipment {shipment['code']} is already invoiced on"
                f" invoice #{shipment['invoice_id']}"
            )
        invoice = billing.create_invoice(
            store, actor, member_ref=int(shipment["member_id"])
        )
        invoice = billing.add_line(
            store,
            actor,
            invoice_id=int(invoice["id"]),
            description=(
                f"Shipping {shipment['code']} to {shipment['recipient']}"
                f" ({shipment['carrier']} {shipment['service']},"
                f" {shipment['zone']})"
            ),
            amount_cents=int(shipment["total_cents"]),
            source_type="shipment",
            source_id=int(shipment["id"]),
        )
    return invoice


def record_payment(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    amount_cents: int,
    on: str | date | None = None,
) -> dict[str, Any]:
    if amount_cents <= 0:
        raise ValidationError("payment amount must be positive")
    when = parse_date(on, "payment date") if on else date.today()
    with store.write(actor, "shipment.payment", "shipment"):
        shipment = get_shipment(store, ref)
        if shipment["status"] in ("cancelled",):
            raise TransitionError("cannot take payment on a cancelled shipment")
        if amount_cents > int(shipment["balance_cents"]):
            raise ConflictError(
                f"payment exceeds the balance ({shipment['balance_cents']} cents)"
            )
        store.conn.execute(
            "UPDATE shipments SET counter_paid_cents ="
            " counter_paid_cents + ? WHERE id = ?",
            (amount_cents, shipment["id"]),
        )
        _event(
            store,
            int(shipment["id"]),
            "payment",
            str(shipment["status"]),
            str(shipment["status"]),
            "counter payment",
            when,
            amount_cents=amount_cents,
        )
    return get_shipment(store, int(shipment["id"]))


def dispatch_shipment(
    store: Store, actor: str, ref: str | int, *, on: str | date | None = None
) -> dict[str, Any]:
    """Hand to the carrier once the shipping charge is settled."""
    when = parse_date(on, "dispatch date") if on else date.today()
    with store.write(actor, "shipment.dispatched", "shipment"):
        shipment = get_shipment(store, ref)
        if shipment["status"] != "labelled":
            raise TransitionError(
                f"only a labelled shipment dispatches, not {shipment['status']}"
            )
        if int(shipment["balance_cents"]) > 0:
            raise ConflictError(
                f"shipment {shipment['code']} still owes"
                f" {shipment['balance_cents']} cents of shipping;"
                " settle it before the parcel leaves"
            )
        expected = when + timedelta(
            days=TRANSIT_DAYS[(str(shipment["service"]), str(shipment["zone"]))]
        )
        store.conn.execute(
            "UPDATE shipments SET status = 'dispatched', dispatched_on = ?,"
            " expected_on = ? WHERE id = ?",
            (when.isoformat(), expected.isoformat(), shipment["id"]),
        )
        _event(
            store,
            int(shipment["id"]),
            "dispatched",
            "labelled",
            "dispatched",
            f"expected {expected.isoformat()}",
            when,
        )
    return get_shipment(store, int(shipment["id"]), on=when)


def add_tracking(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    location: str,
    note: str = "",
    on: str | date | None = None,
) -> dict[str, Any]:
    """A carrier scan; the first one puts the parcel in transit."""
    location = require_text(location, "tracking location")
    when = parse_date(on, "tracking date") if on else date.today()
    with store.write(actor, "shipment.tracking", "shipment"):
        shipment = get_shipment(store, ref)
        if shipment["status"] not in ("dispatched", "in_transit"):
            raise TransitionError(
                f"tracking scans arrive on a dispatched parcel,"
                f" not {shipment['status']}"
            )
        if shipment["dispatched_on"] and when < parse_date(
            str(shipment["dispatched_on"])
        ):
            raise ValidationError("tracking date is before dispatch")
        store.conn.execute(
            "UPDATE shipments SET status = 'in_transit' WHERE id = ?",
            (shipment["id"],),
        )
        _event(
            store,
            int(shipment["id"]),
            "tracking",
            str(shipment["status"]),
            "in_transit",
            note.strip(),
            when,
            location=location,
        )
    return get_shipment(store, int(shipment["id"]), on=when)


def deliver_shipment(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    signed_by: str,
    on: str | date | None = None,
) -> dict[str, Any]:
    signed_by = require_text(signed_by, "signed by")
    when = parse_date(on, "delivery date") if on else date.today()
    with store.write(actor, "shipment.delivered", "shipment"):
        shipment = get_shipment(store, ref)
        if shipment["status"] not in ("dispatched", "in_transit"):
            raise TransitionError(
                f"only a dispatched parcel is delivered, not {shipment['status']}"
            )
        if shipment["dispatched_on"] and when < parse_date(
            str(shipment["dispatched_on"])
        ):
            raise ValidationError("delivery date is before dispatch")
        store.conn.execute(
            "UPDATE shipments SET status = 'delivered', delivered_on = ?,"
            " signed_by = ? WHERE id = ?",
            (when.isoformat(), signed_by, shipment["id"]),
        )
        _event(
            store,
            int(shipment["id"]),
            "delivered",
            str(shipment["status"]),
            "delivered",
            f"signed by {signed_by}",
            when,
        )
    return get_shipment(store, int(shipment["id"]), on=when)


def return_shipment(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    reason: str,
    on: str | date | None = None,
) -> dict[str, Any]:
    """Parcel came back; undamaged ware restocks to finished."""
    reason = require_text(reason, "return reason")
    when = parse_date(on, "return date") if on else date.today()
    with store.write(actor, "shipment.returned", "shipment"):
        shipment = get_shipment(store, ref)
        if shipment["status"] not in ("dispatched", "in_transit", "delivered"):
            raise TransitionError(f"a {shipment['status']} shipment cannot come back")
        store.conn.execute(
            "UPDATE shipments SET status = 'returned', returned_on = ?,"
            " return_reason = ? WHERE id = ?",
            (when.isoformat(), reason, shipment["id"]),
        )
        _event(
            store,
            int(shipment["id"]),
            "returned",
            str(shipment["status"]),
            "returned",
            reason,
            when,
        )
        _restock(store, actor, shipment, when, reason)
    return get_shipment(store, int(shipment["id"]), on=when)


def _restock(
    store: Store,
    actor: str,
    shipment: dict[str, Any],
    when: date,
    reason: str,
) -> None:
    for linked in shipment["pieces"]:
        piece = pieces.get_piece(store, int(linked["piece_id"]))
        if piece["status"] == "sold":
            store.conn.execute(
                "UPDATE pieces SET status = 'finished', sold_on = NULL,"
                " sold_price_cents = NULL, buyer = '' WHERE id = ?",
                (piece["id"],),
            )
            pieces._record_event(  # noqa: SLF001 - same package, restock event
                store,
                int(piece["id"]),
                "sold",
                "finished",
                when,
                f"shipment {shipment['code']} returned: {reason}",
            )
        store.conn.execute(
            "UPDATE shipment_pieces SET restocked = 1 WHERE id = ?",
            (linked["id"],),
        )
    _event(
        store,
        int(shipment["id"]),
        "restock",
        "returned",
        "returned",
        f"{shipment['piece_count']} pieces restocked",
        when,
    )


def mark_damaged(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    claim_cents: int,
    note: str = "",
    ruined_piece_ref: str | int = "",
    on: str | date | None = None,
) -> dict[str, Any]:
    """Transit damage: open a claim capped at the insured value."""
    if claim_cents <= 0:
        raise ValidationError("claim amount must be positive")
    if not note.strip():
        raise ValidationError("a damage claim needs a note describing it")
    when = parse_date(on, "damage date") if on else date.today()
    with store.write(actor, "shipment.damaged", "shipment"):
        shipment = get_shipment(store, ref)
        if shipment["status"] not in ("in_transit", "delivered", "returned", "damaged"):
            raise TransitionError(
                f"transit damage is found on a travelling or delivered"
                f" parcel, not {shipment['status']}"
            )
        if shipment["claim_status"] not in ("none", "denied"):
            raise ConflictError(
                f"shipment {shipment['code']} already has a"
                f" {shipment['claim_status']} claim"
            )
        cap = int(shipment["insured_value_cents"])
        if claim_cents > cap:
            raise ValidationError(
                f"claim {claim_cents} exceeds the insured value {cap} cents"
            )
        store.conn.execute(
            "UPDATE shipments SET status = 'damaged', claim_status = 'filed',"
            " claim_cents = ?, claim_note = ? WHERE id = ?",
            (claim_cents, note.strip(), shipment["id"]),
        )
        _event(
            store,
            int(shipment["id"]),
            "damaged",
            str(shipment["status"]),
            "damaged",
            note.strip(),
            when,
            amount_cents=claim_cents,
        )
        if ruined_piece_ref:
            piece = pieces.get_piece(store, ruined_piece_ref)
            if int(piece["id"]) not in {int(p["piece_id"]) for p in shipment["pieces"]}:
                raise ValidationError(
                    f"piece {piece['code']} was not in shipment" f" {shipment['code']}"
                )
            if piece["status"] not in pieces.TERMINAL:
                pieces.advance(
                    store,
                    actor,
                    int(piece["id"]),
                    "break",
                    on=when,
                    note=f"ruined in shipment {shipment['code']}",
                )
            else:
                # Sold ware ruined in transit: it is broken, not sold.
                store.conn.execute(
                    "UPDATE pieces SET status = 'broken' WHERE id = ?",
                    (piece["id"],),
                )
                pieces._record_event(  # noqa: SLF001 - same package
                    store,
                    int(piece["id"]),
                    str(piece["status"]),
                    "broken",
                    when,
                    f"ruined in shipment {shipment['code']}",
                )
    return get_shipment(store, int(shipment["id"]), on=when)


def decide_claim(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    outcome: str,
    on: str | date | None = None,
) -> dict[str, Any]:
    """Approve, pay or deny a filed claim, in that order."""
    outcome = require_choice(outcome, ("approved", "paid", "denied"), "claim outcome")
    when = parse_date(on, "claim date") if on else date.today()
    with store.write(actor, "shipment.claim", "shipment"):
        shipment = get_shipment(store, ref)
        current = str(shipment["claim_status"])
        allowed = {
            "approved": ("filed",),
            "denied": ("filed", "approved"),
            "paid": ("approved",),
        }[outcome]
        if current not in allowed:
            raise TransitionError(
                f"a {current} claim cannot become {outcome}"
                f" (needs {' or '.join(allowed)})"
            )
        store.conn.execute(
            "UPDATE shipments SET claim_status = ? WHERE id = ?",
            (outcome, shipment["id"]),
        )
        _event(
            store,
            int(shipment["id"]),
            "claim",
            str(shipment["status"]),
            str(shipment["status"]),
            f"claim {outcome}",
            when,
            amount_cents=int(shipment["claim_cents"]),
        )
    return get_shipment(store, int(shipment["id"]), on=when)


def cancel_shipment(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    note: str = "",
    on: str | date | None = None,
) -> dict[str, Any]:
    if not note.strip():
        raise ValidationError("cancelling a shipment needs a note saying why")
    when = parse_date(on, "cancel date") if on else date.today()
    return _transition(
        store,
        actor,
        ref,
        action="cancelled",
        allowed=("draft", "packed", "labelled"),
        target="cancelled",
        on=when,
        note=note.strip(),
    )


def in_transit_report(
    store: Store, *, on: str | date | None = None
) -> list[dict[str, Any]]:
    when = parse_date(on, "report date") if on else date.today()
    report = []
    for status in ("dispatched", "in_transit"):
        for shipment in list_shipments(store, status=status):
            current = get_shipment(store, int(shipment["id"]), on=when)
            last = current["events"][-1] if current["events"] else {}
            report.append(
                {
                    "code": current["code"],
                    "recipient": current["recipient"],
                    "carrier": current["carrier"],
                    "service": current["service"],
                    "status": current["status"],
                    "tracking_code": current["tracking_code"],
                    "dispatched_on": current["dispatched_on"],
                    "expected_on": current["expected_on"],
                    "overdue_days": current["overdue_days"],
                    "piece_count": current["piece_count"],
                    "last_location": last.get("location", ""),
                }
            )
    report.sort(key=lambda row: (-int(row["overdue_days"]), str(row["code"])))
    return report


def overdue_report(
    store: Store, *, on: str | date | None = None
) -> list[dict[str, Any]]:
    return [
        row for row in in_transit_report(store, on=on) if int(row["overdue_days"]) > 0
    ]


def claims_report(store: Store) -> list[dict[str, Any]]:
    report = []
    for shipment in list_shipments(store):
        if shipment["claim_status"] == "none":
            continue
        report.append(
            {
                "code": shipment["code"],
                "recipient": shipment["recipient"],
                "claim_status": shipment["claim_status"],
                "claim_cents": shipment["claim_cents"],
                "insured_value_cents": shipment["insured_value_cents"],
                "claim_note": shipment["claim_note"],
                "status": shipment["status"],
            }
        )
    return report


def shipping_summary(store: Store, *, on: str | date | None = None) -> dict[str, Any]:
    when = parse_date(on, "report date") if on else date.today()
    shipments = list_shipments(store)
    by_status: dict[str, int] = {}
    by_carrier: dict[str, dict[str, int]] = {}
    for shipment in shipments:
        by_status[str(shipment["status"])] = (
            by_status.get(str(shipment["status"]), 0) + 1
        )
        bucket = by_carrier.setdefault(
            str(shipment["carrier"]), {"shipments": 0, "total_cents": 0}
        )
        bucket["shipments"] += 1
        if shipment["status"] != "cancelled":
            bucket["total_cents"] += int(shipment["total_cents"])
    claims = claims_report(store)
    return {
        "shipments": len(shipments),
        "by_status": by_status,
        "by_carrier": by_carrier,
        "in_transit": by_status.get("dispatched", 0) + by_status.get("in_transit", 0),
        "overdue": len(overdue_report(store, on=when)),
        "delivered": by_status.get("delivered", 0),
        "returned": by_status.get("returned", 0),
        "shipping_charged_cents": sum(
            int(s["total_cents"]) for s in shipments if s["status"] != "cancelled"
        ),
        "shipping_settled_cents": sum(int(s["settled_cents"]) for s in shipments),
        "open_claims": sum(
            1 for c in claims if c["claim_status"] in ("filed", "approved")
        ),
        "claims_paid_cents": sum(
            int(c["claim_cents"]) for c in claims if c["claim_status"] == "paid"
        ),
    }
