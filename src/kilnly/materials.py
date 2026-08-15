"""Materials stock: clay, glaze ingredients and studio chemicals.

Stock is never a stored number that can drift: it is the sum of an
append-only movement ledger (purchases in, consumption and waste
out, signed stocktake adjustments). A movement that would take stock
below zero is refused inside the transaction, so the ledger can
never claim the studio used silica it did not have. Purchases carry
a unit cost; consumption is valued at the running weighted-average
cost of what was bought, which is how a glaze batch gets an honest
materials cost.

Mixing a glaze batch consumes stock for real: every recipe
ingredient must exist as a material (matched by name) with enough
grams on hand, checked for the whole batch before any movement is
written, so a batch never half-consumes and then fails. Hazardous
materials (silica-bearing, toxic colorants) require an explicit
safety acknowledgement to consume — the dust rules are part of the
workflow, not a poster nobody reads. A reorder report lists what is
at or below its reorder level with a suggested quantity and an
estimated cost at the last purchase price.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Any

from . import clays, glazes
from .errors import (
    ConflictError,
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .store import Store, aggregates_by_parent, lookup_code_or_id, rows_by_id
from .values import now_iso, parse_date, require_choice, require_code, require_text

KINDS = ("clay", "glaze_ingredient", "chemical", "other")
HAZARDS = ("none", "silica", "toxic", "corrosive")
STATUSES = ("active", "discontinued")
MOVEMENT_KINDS = ("purchase", "consume", "waste", "adjust")
_SIGNED = {"purchase": 1, "consume": -1, "waste": -1}


def _normalise(name: str) -> str:
    return " ".join(name.strip().lower().split())


def add_material(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str = "glaze_ingredient",
    hazard: str = "none",
    supplier: str = "",
    reorder_grams: int = 0,
    clay_ref: str = "",
) -> dict[str, Any]:
    code = require_code(code, "material code")
    name = require_text(name, "material name")
    kind = require_choice(kind, KINDS, "material kind")
    hazard = require_choice(hazard, HAZARDS, "material hazard")
    if reorder_grams < 0:
        raise ValidationError("reorder level must not be negative")
    try:
        with store.write(actor, "material.add", "material", detail={"code": code}):
            clash = store.one(
                "SELECT code FROM materials WHERE lower(name) = ?",
                (_normalise(name),),
            )
            if clash is not None:
                raise ConflictError(
                    f"material {name!r} already exists as {clash['code']}"
                )
            clay_id = None
            if clay_ref:
                clay_id = int(clays.get_clay(store, clay_ref)["id"])
            cursor = store.conn.execute(
                "INSERT INTO materials (code, name, kind, hazard, supplier,"
                " reorder_grams, clay_id, status, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, 'active', ?)",
                (
                    code,
                    name,
                    kind,
                    hazard,
                    supplier.strip(),
                    reorder_grams,
                    clay_id,
                    now_iso(),
                ),
            )
            material_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"material code already exists: {code}"
        ) from exc
    return get_material(store, material_id)


def _last_purchase_costs(store: Store, material_ids: list[int]) -> dict[int, int]:
    """Latest purchase cost per material in one query (date, then id)."""
    unique = sorted(set(material_ids))
    if not unique:
        return {}
    marks = ", ".join("?" for _ in unique)
    rows = store.all(
        "SELECT material_id, unit_cost_cents_per_kg"  # noqa: S608
        " FROM material_movements"
        f" WHERE material_id IN ({marks}) AND kind = 'purchase'"
        " ORDER BY material_id, on_date DESC, id DESC",
        tuple(unique),
    )
    costs: dict[int, int] = {}
    for row in rows:
        costs.setdefault(int(row["material_id"]), int(row["unit_cost_cents_per_kg"]))
    return costs


def _decorate_rows(store: Store, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Decorate material rows, batch-fetching clays and ledger sums."""
    ids = [int(row["id"]) for row in rows]
    clay_rows = rows_by_id(
        store,
        "clays",
        [int(row["clay_id"]) for row in rows if row["clay_id"] is not None],
    )
    movements = aggregates_by_parent(
        store,
        "material_movements",
        "material_id",
        {
            "stock_grams": "COALESCE(SUM(signed_grams), 0)",
            "purchase_grams": (
                "COALESCE(SUM(CASE WHEN kind = 'purchase'"
                " THEN signed_grams ELSE 0 END), 0)"
            ),
            "weighted_cost": (
                "COALESCE(SUM(CASE WHEN kind = 'purchase'"
                " THEN signed_grams * unit_cost_cents_per_kg ELSE 0 END), 0)"
            ),
        },
        ids,
        allowed_columns=frozenset({"material_id"}),
    )
    last_costs = _last_purchase_costs(store, ids)
    decorated = []
    for row in rows:
        totals = movements.get(int(row["id"])) or {}
        stock = int(totals.get("stock_grams") or 0)
        purchase_grams = int(totals.get("purchase_grams") or 0)
        # Weighted-average purchase cost; 0 when nothing was ever bought.
        average = (
            int(totals.get("weighted_cost") or 0) // purchase_grams
            if purchase_grams > 0
            else 0
        )
        clay_code = None
        if row["clay_id"] is not None:
            clay_code = clay_rows[int(row["clay_id"])]["code"]
        decorated.append(
            {
                **row,
                "clay_code": clay_code,
                "stock_grams": stock,
                "average_cost_cents_per_kg": average,
                "last_cost_cents_per_kg": last_costs.get(int(row["id"]), 0),
                "stock_value_cents": stock * average // 1000,
                "below_reorder": stock <= int(row["reorder_grams"]),
            }
        )
    return decorated


def get_material(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "materials", ref)
    if row is None:
        raise NotFoundError(f"material not found: {ref}")
    return _decorate_rows(store, [row])[0]


def find_material_by_name(store: Store, name: str) -> dict[str, Any] | None:
    row = store.one(
        "SELECT * FROM materials WHERE lower(name) = ?", (_normalise(name),)
    )
    return _decorate_rows(store, [row])[0] if row else None


def list_materials(
    store: Store, *, kind: str = "", status: str = "", hazard: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if kind:
        clauses.append("kind = ?")
        params.append(require_choice(kind, KINDS, "material kind"))
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, STATUSES, "material status"))
    if hazard:
        clauses.append("hazard = ?")
        params.append(require_choice(hazard, HAZARDS, "material hazard"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM materials{where} ORDER BY kind, name",  # noqa: S608
        tuple(params),
    )
    return _decorate_rows(store, rows)


def discontinue_material(store: Store, actor: str, ref: str | int) -> dict[str, Any]:
    with store.write(actor, "material.discontinue", "material"):
        material = get_material(store, ref)
        if material["status"] != "active":
            raise TransitionError(
                f"material {material['code']} is already" " discontinued"
            )
        if int(material["stock_grams"]) > 0:
            raise TransitionError(
                f"{material['code']} still has {material['stock_grams']}g"
                " in stock; use or write it off before discontinuing"
            )
        store.conn.execute(
            "UPDATE materials SET status = 'discontinued' WHERE id = ?",
            (material["id"],),
        )
    return get_material(store, int(material["id"]))


def _record_movement(
    store: Store,
    material: dict[str, Any],
    *,
    kind: str,
    signed_grams: int,
    unit_cost_cents_per_kg: int,
    reference: str,
    note: str,
    on: date,
) -> int:
    cursor = store.conn.execute(
        "INSERT INTO material_movements (material_id, kind, signed_grams,"
        " unit_cost_cents_per_kg, reference, note, on_date, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            material["id"],
            kind,
            signed_grams,
            unit_cost_cents_per_kg,
            reference.strip(),
            note.strip(),
            on.isoformat(),
            now_iso(),
        ),
    )
    return int(cursor.lastrowid or 0)


def move_stock(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    kind: str,
    grams: int,
    unit_cost_cents_per_kg: int = 0,
    reference: str = "",
    note: str = "",
    on: str | date | None = None,
    safety_ack: bool = False,
) -> dict[str, Any]:
    """Record one stock movement; stock may never go negative.

    ``grams`` is a positive quantity for purchase/consume/waste and a
    signed delta for adjust (which needs a note explaining itself).
    """
    kind = require_choice(kind, MOVEMENT_KINDS, "movement kind")
    when = parse_date(on, "movement date") if on else date.today()
    if unit_cost_cents_per_kg < 0:
        raise ValidationError("unit cost must not be negative")
    with store.write(actor, f"material.{kind}", "material"):
        material = get_material(store, ref)
        if kind == "adjust":
            if grams == 0:
                raise ValidationError("an adjustment of zero grams says nothing")
            if not note.strip():
                raise ValidationError("a stock adjustment needs a note")
            signed = grams
        else:
            if grams <= 0:
                raise ValidationError("movement grams must be positive")
            signed = _SIGNED[kind] * grams
        if kind == "purchase" and material["status"] != "active":
            raise TransitionError(
                f"material {material['code']} is discontinued;"
                " it cannot be purchased"
            )
        if kind == "consume" and material["hazard"] != "none" and not safety_ack:
            raise TransitionError(
                f"{material['code']} is a {material['hazard']} hazard;"
                " consuming it needs a safety acknowledgement"
                " (ventilation on, mask on)"
            )
        stock = int(material["stock_grams"])
        if stock + signed < 0:
            raise ConflictError(
                f"only {stock}g of {material['code']} in stock;"
                f" cannot {kind} {abs(signed)}g"
            )
        cost = unit_cost_cents_per_kg
        if kind in ("consume", "waste") and cost == 0:
            cost = int(material["average_cost_cents_per_kg"])
        movement_id = _record_movement(
            store,
            material,
            kind=kind,
            signed_grams=signed,
            unit_cost_cents_per_kg=cost,
            reference=reference,
            note=note,
            on=when,
        )
    result = get_material(store, int(material["id"]))
    result["movement_id"] = movement_id
    result["movement_grams"] = signed
    result["movement_value_cents"] = abs(signed) * cost // 1000
    return result


def stocktake(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    counted_grams: int,
    note: str = "",
    on: str | date | None = None,
) -> dict[str, Any]:
    """Reconcile the ledger to a physical count via an adjustment."""
    if counted_grams < 0:
        raise ValidationError("counted grams must not be negative")
    material = get_material(store, ref)
    delta = counted_grams - int(material["stock_grams"])
    if delta == 0:
        return {**material, "movement_id": None, "movement_grams": 0}
    return move_stock(
        store,
        actor,
        ref,
        kind="adjust",
        grams=delta,
        note=note or f"stocktake counted {counted_grams}g",
        on=on,
    )


def movements(store: Store, ref: str | int, *, limit: int = 50) -> list[dict[str, Any]]:
    if limit < 1:
        raise ValidationError("limit must be at least 1")
    material = get_material(store, ref)
    return store.all(
        "SELECT * FROM material_movements WHERE material_id = ?"
        " ORDER BY on_date DESC, id DESC LIMIT ?",
        (material["id"], limit),
    )


def consume_glaze_batch(
    store: Store,
    actor: str,
    glaze_ref: str | int,
    *,
    total_grams: int,
    on: str | date | None = None,
    safety_ack: bool = False,
) -> dict[str, Any]:
    """Mix a glaze batch, consuming every ingredient from stock.

    The whole batch is checked before anything is written: a missing
    material, short stock or an unacknowledged hazard refuses the
    batch with nothing consumed.
    """
    when = parse_date(on, "batch date") if on else date.today()
    batch = glazes.scale_batch(store, glaze_ref, total_grams=total_grams)
    with store.write(actor, "material.glaze_batch", "glaze"):
        plan: list[tuple[dict[str, Any], dict[str, Any]]] = []
        for line in batch["lines"]:
            material = find_material_by_name(store, str(line["material"]))
            if material is None:
                raise NotFoundError(
                    f"no material registered for ingredient"
                    f" {line['material']!r}; register and stock it first"
                )
            if material["status"] != "active":
                raise TransitionError(f"material {material['code']} is discontinued")
            if (
                material["hazard"] != "none"
                and int(line["grams"]) > 0
                and not safety_ack
            ):
                raise TransitionError(
                    f"{material['code']} is a {material['hazard']} hazard;"
                    " mixing needs a safety acknowledgement"
                )
            if int(line["grams"]) > int(material["stock_grams"]):
                raise ConflictError(
                    f"batch needs {line['grams']}g of {material['code']};"
                    f" only {material['stock_grams']}g in stock"
                )
            plan.append((material, line))
        lines = []
        total_cost = 0
        for material, line in plan:
            grams = int(line["grams"])
            cost = int(material["average_cost_cents_per_kg"])
            value = grams * cost // 1000
            total_cost += value
            if grams > 0:
                _record_movement(
                    store,
                    material,
                    kind="consume",
                    signed_grams=-grams,
                    unit_cost_cents_per_kg=cost,
                    reference=f"glaze {batch['glaze_code']} batch",
                    note="",
                    on=when,
                )
            lines.append(
                {
                    "material_code": material["code"],
                    "material": line["material"],
                    "grams": grams,
                    "remaining_grams": int(material["stock_grams"]) - grams,
                    "value_cents": value,
                }
            )
    return {
        "glaze_code": batch["glaze_code"],
        "total_grams": total_grams,
        "on_date": when.isoformat(),
        "lines": lines,
        "materials_cost_cents": total_cost,
    }


def reorder_report(store: Store) -> list[dict[str, Any]]:
    """Active materials at/below reorder level, with suggested orders."""
    report = []
    for material in list_materials(store, status="active"):
        stock = int(material["stock_grams"])
        level = int(material["reorder_grams"])
        if stock <= level:
            suggested = max(level * 2 - stock, level, 1000)
            unit = int(material["last_cost_cents_per_kg"]) or int(
                material["average_cost_cents_per_kg"]
            )
            report.append(
                {
                    **material,
                    "suggested_grams": suggested,
                    "estimated_cost_cents": suggested * unit // 1000,
                }
            )
    return sorted(report, key=lambda row: str(row["code"]))


def stock_summary(store: Store) -> dict[str, Any]:
    """Stock value and counts by kind and hazard."""
    by_kind: dict[str, dict[str, int]] = {}
    total_value = 0
    below = 0
    for material in list_materials(store, status="active"):
        bucket = by_kind.setdefault(
            str(material["kind"]),
            {"materials": 0, "stock_grams": 0, "value_cents": 0},
        )
        bucket["materials"] += 1
        bucket["stock_grams"] += int(material["stock_grams"])
        bucket["value_cents"] += int(material["stock_value_cents"])
        total_value += int(material["stock_value_cents"])
        if material["below_reorder"]:
            below += 1
    return {
        "by_kind": by_kind,
        "total_value_cents": total_value,
        "below_reorder": below,
        "hazardous": len(
            [
                material
                for material in list_materials(store, status="active")
                if material["hazard"] != "none"
            ]
        ),
    }
