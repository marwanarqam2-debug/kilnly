"""Kiln loads: packing ware onto shelves for one firing.

A load binds one kiln to one active firing schedule and collects the
pieces that will share that firing. Everything in a load experiences
the same heat-work, so the packing rules are physical, not clerical:

- The schedule kind decides which lifecycle stage may be loaded:
  bisque loads take drying ware that has finished drying, glaze and
  crystalline loads take glazed ware, luster loads take glaze-fired
  ware, and raku loads take bisque-fired or glazed ware.
- Cone compatibility is checked per piece. A bisque firing runs
  cooler than the clay's maturing range by design, but it must not
  run hotter than that range; a glaze firing must land inside both
  the clay's and the glaze's cone ranges, or the ware in that load
  will be under- or over-fired while its neighbours are fine.
- Shelf packing uses footprint area: each piece occupies a circle of
  its diameter, a shelf is usable to 85% of its disc area (ware
  needs gaps for heat circulation and cannot touch), a piece wider
  than the shelf minus a rim margin does not fit at all, and a piece
  taller than one shelf layer (chamber height divided by shelf
  count, minus post clearance) cannot be stacked in that kiln.
- A piece may sit in only one open (planned or ready) load at a
  time; double-booking ware into two firings is how pieces vanish.

Firing fees are computed per piece from its bounding-cylinder volume
and the schedule kind, stored on the load item, and invoiced to the
piece's owner exactly once through the billing core's sourced lines.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Any

from . import billing, clays, elements, glazes, kilns, pieces, schedules
from .errors import (
    CompatibilityError,
    ConflictError,
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .store import Store, lookup_code_or_id
from .values import now_iso, parse_date, require_choice, require_code

STATUSES = ("planned", "ready", "firing", "fired", "cancelled")
OPEN_STATUSES = ("planned", "ready")
USABLE_SHELF_FRACTION = 0.85
RIM_MARGIN_MM = 20
POST_CLEARANCE_MM = 10
# Base fee per piece by schedule kind, plus a per-litre volume rate.
BASE_FEE_CENTS = {
    "bisque": 300,
    "glaze": 450,
    "luster": 350,
    "raku": 600,
    "crystalline": 700,
    "other": 400,
}
VOLUME_RATE_CENTS_PER_LITRE = 120
# Which piece statuses each schedule kind may load.
LOADABLE_STATUSES: dict[str, tuple[str, ...]] = {
    "bisque": ("drying",),
    "glaze": ("glazed",),
    "crystalline": ("glazed",),
    "luster": ("glaze_fired",),
    "raku": ("bisque_fired", "glazed"),
    "other": ("drying", "bisque_fired", "glazed", "glaze_fired"),
}


def footprint_mm2(diameter_mm: int) -> int:
    radius = diameter_mm / 2.0
    return int(3.14159265 * radius * radius)


def piece_volume_litres(piece: dict[str, Any]) -> float:
    """Bounding-cylinder volume; the studio prices shelf space by it."""
    radius_cm = int(piece["diameter_mm"]) / 20.0
    height_cm = int(piece["height_mm"]) / 10.0
    return 3.14159265 * radius_cm * radius_cm * height_cm / 1000.0


def firing_fee_cents(piece: dict[str, Any], kind: str) -> int:
    base = BASE_FEE_CENTS.get(kind, BASE_FEE_CENTS["other"])
    volume = piece_volume_litres(piece)
    return base + round(volume * VOLUME_RATE_CENTS_PER_LITRE)


def layer_height_mm(kiln: dict[str, Any]) -> int:
    return int(kiln["chamber_height_mm"]) // int(kiln["shelf_count"])


def add_load(
    store: Store,
    actor: str,
    *,
    code: str,
    kiln_ref: str | int,
    schedule_ref: str | int,
    planned_on: str | date | None = None,
) -> dict[str, Any]:
    code = require_code(code, "load code")
    planned = parse_date(planned_on, "planned date").isoformat() if planned_on else None
    try:
        with store.write(actor, "load.add", "load", detail={"code": code}):
            pair = schedules.check_kiln_can_run(store, schedule_ref, kiln_ref)
            kiln, schedule = pair["kiln"], pair["schedule"]
            cursor = store.conn.execute(
                "INSERT INTO loads (code, kiln_id, schedule_id, status,"
                " planned_on, created_at)"
                " VALUES (?, ?, ?, 'planned', ?, ?)",
                (code, kiln["id"], schedule["id"], planned, now_iso()),
            )
            load_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(exc, f"load code already exists: {code}") from exc
    return get_load(store, load_id)


def _items(store: Store, load_id: int) -> list[dict[str, Any]]:
    rows = store.all(
        "SELECT * FROM load_items WHERE load_id = ? ORDER BY shelf_no, id",
        (load_id,),
    )
    items = []
    for row in rows:
        piece = pieces.get_piece(store, int(row["piece_id"]))
        items.append(
            {
                **row,
                "piece_code": piece["code"],
                "member_code": piece["member_code"],
                "member_id": piece["member_id"],
                "form": piece["form"],
                "piece_status": piece["status"],
                "height_mm": piece["height_mm"],
                "diameter_mm": piece["diameter_mm"],
                "footprint_mm2": footprint_mm2(int(piece["diameter_mm"])),
            }
        )
    return items


def get_load(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "loads", ref)
    if row is None:
        raise NotFoundError(f"load not found: {ref}")
    kiln = kilns.get_kiln(store, int(row["kiln_id"]))
    schedule = schedules.get_schedule(store, int(row["schedule_id"]))
    items = _items(store, int(row["id"]))
    return {
        **row,
        "kiln_code": kiln["code"],
        "schedule_code": schedule["code"],
        "schedule_kind": schedule["kind"],
        "target_cone": schedule["target_cone"],
        "items": items,
        "piece_count": len(items),
        "total_fee_cents": sum(int(i["fee_cents"]) for i in items),
    }


def list_loads(
    store: Store, *, status: str = "", kiln_ref: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, STATUSES, "load status"))
    if kiln_ref:
        clauses.append("kiln_id = ?")
        params.append(kilns.get_kiln(store, kiln_ref)["id"])
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT id FROM loads{where} ORDER BY id",  # noqa: S608
        tuple(params),
    )
    return [get_load(store, int(row["id"])) for row in rows]


def _require_planned(load: dict[str, Any], action: str) -> None:
    if load["status"] != "planned":
        raise TransitionError(
            f"cannot {action} a {load['status']} load; only a planned"
            " load can still be packed"
        )


def _check_piece_fits(
    store: Store,
    load: dict[str, Any],
    piece: dict[str, Any],
    shelf_no: int,
    on: date,
) -> None:
    kiln = kilns.get_kiln(store, int(load["kiln_id"]))
    schedule = schedules.get_schedule(store, int(load["schedule_id"]))
    kind = str(schedule["kind"])
    loadable = LOADABLE_STATUSES[kind]
    if piece["status"] not in loadable:
        raise TransitionError(
            f"piece {piece['code']} is {piece['status']}; a {kind} load"
            f" takes {' or '.join(loadable)} ware"
        )
    if kind == "bisque" and piece["bisque_ready_on"]:
        if on < parse_date(str(piece["bisque_ready_on"])):
            raise TransitionError(
                f"piece {piece['code']} is still drying;"
                f" bisque-ready on {piece['bisque_ready_on']}"
            )
    target_rank = int(schedule["target_cone_rank"])
    clay = clays.get_clay(store, int(piece["clay_id"]))
    if kind == "bisque":
        if target_rank > int(clay["cone_max_rank"]):
            raise CompatibilityError(
                f"bisque schedule {schedule['code']} targets cone"
                f" {schedule['target_cone']}, hotter than clay"
                f" {clay['code']} matures ({clay['cone_max']})"
            )
    else:
        if not int(clay["cone_min_rank"]) <= target_rank <= int(clay["cone_max_rank"]):
            raise CompatibilityError(
                f"load fires to cone {schedule['target_cone']} but clay"
                f" {clay['code']} matures at cone"
                f" {clay['cone_min']}-{clay['cone_max']}"
            )
        if piece["glaze_id"] is not None:
            glaze = glazes.get_glaze(store, int(piece["glaze_id"]))
            if not (
                int(glaze["cone_min_rank"])
                <= target_rank
                <= int(glaze["cone_max_rank"])
            ):
                raise CompatibilityError(
                    f"load fires to cone {schedule['target_cone']} but"
                    f" glaze {glaze['code']} matures at cone"
                    f" {glaze['cone_min']}-{glaze['cone_max']}"
                )
    if not 1 <= shelf_no <= int(kiln["shelf_count"]):
        raise ValidationError(
            f"shelf must be 1-{kiln['shelf_count']} for kiln {kiln['code']}"
        )
    if int(piece["diameter_mm"]) > int(kiln["shelf_diameter_mm"]) - RIM_MARGIN_MM:
        raise CompatibilityError(
            f"piece {piece['code']} is {piece['diameter_mm']}mm wide;"
            f" shelf is {kiln['shelf_diameter_mm']}mm with a"
            f" {RIM_MARGIN_MM}mm rim margin"
        )
    layer = layer_height_mm(kiln)
    if int(piece["height_mm"]) > layer - POST_CLEARANCE_MM:
        raise CompatibilityError(
            f"piece {piece['code']} is {piece['height_mm']}mm tall; one"
            f" shelf layer in {kiln['code']} clears"
            f" {layer - POST_CLEARANCE_MM}mm"
        )
    usable = int(kilns.shelf_area_mm2(kiln) * USABLE_SHELF_FRACTION)
    used = sum(
        int(item["footprint_mm2"])
        for item in load["items"]
        if int(item["shelf_no"]) == shelf_no
    )
    if used + footprint_mm2(int(piece["diameter_mm"])) > usable:
        raise ConflictError(
            f"shelf {shelf_no} of load {load['code']} is full"
            f" ({used} of {usable} usable mm2 already packed)"
        )
    open_elsewhere = store.one(
        "SELECT l.code AS code FROM load_items li"
        " JOIN loads l ON l.id = li.load_id"
        " WHERE li.piece_id = ? AND l.id != ?"
        " AND l.status IN ('planned', 'ready')",
        (piece["id"], load["id"]),
    )
    if open_elsewhere is not None:
        raise ConflictError(
            f"piece {piece['code']} is already packed in open load"
            f" {open_elsewhere['code']}"
        )


def add_piece(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    piece_ref: str | int,
    shelf_no: int = 1,
    on: str | date | None = None,
) -> dict[str, Any]:
    when = parse_date(on, "packing date") if on else date.today()
    try:
        with store.write(actor, "load.add_piece", "load"):
            load = get_load(store, ref)
            _require_planned(load, "pack")
            piece = pieces.get_piece(store, piece_ref)
            _check_piece_fits(store, load, piece, shelf_no, when)
            fee = firing_fee_cents(piece, str(load["schedule_kind"]))
            store.conn.execute(
                "INSERT INTO load_items (load_id, piece_id, shelf_no,"
                " fee_cents, created_at) VALUES (?, ?, ?, ?, ?)",
                (load["id"], piece["id"], shelf_no, fee, now_iso()),
            )
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"piece already in load {ref}: {piece_ref}"
        ) from exc
    return get_load(store, load["id"])


def remove_piece(
    store: Store, actor: str, ref: str | int, *, piece_ref: str | int
) -> dict[str, Any]:
    with store.write(actor, "load.remove_piece", "load"):
        load = get_load(store, ref)
        _require_planned(load, "unpack")
        piece = pieces.get_piece(store, piece_ref)
        cursor = store.conn.execute(
            "DELETE FROM load_items WHERE load_id = ? AND piece_id = ?",
            (load["id"], piece["id"]),
        )
        if cursor.rowcount == 0:
            raise NotFoundError(f"piece {piece['code']} is not in load {load['code']}")
    return get_load(store, load["id"])


def mark_ready(store: Store, actor: str, ref: str | int) -> dict[str, Any]:
    with store.write(actor, "load.ready", "load"):
        load = get_load(store, ref)
        _require_planned(load, "ready")
        if not load["items"]:
            raise TransitionError("an empty load cannot be readied for firing")
        kilns.require_active(store, int(load["kiln_id"]))
        elements.require_kiln_elements_ok(store, int(load["kiln_id"]))
        store.conn.execute(
            "UPDATE loads SET status = 'ready' WHERE id = ?", (load["id"],)
        )
    return get_load(store, load["id"])


def cancel_load(store: Store, actor: str, ref: str | int) -> dict[str, Any]:
    with store.write(actor, "load.cancel", "load"):
        load = get_load(store, ref)
        if load["status"] not in OPEN_STATUSES:
            raise TransitionError(f"cannot cancel a {load['status']} load")
        store.conn.execute(
            "UPDATE loads SET status = 'cancelled' WHERE id = ?", (load["id"],)
        )
    return get_load(store, load["id"])


def packing_report(store: Store, ref: str | int) -> dict[str, Any]:
    """Per-shelf utilisation, member fee totals and packing warnings."""
    load = get_load(store, ref)
    kiln = kilns.get_kiln(store, int(load["kiln_id"]))
    usable = int(kilns.shelf_area_mm2(kiln) * USABLE_SHELF_FRACTION)
    shelves = []
    warnings: list[str] = []
    for shelf_no in range(1, int(kiln["shelf_count"]) + 1):
        items = [i for i in load["items"] if int(i["shelf_no"]) == shelf_no]
        used = sum(int(i["footprint_mm2"]) for i in items)
        pct = round(used * 100 / usable) if usable else 0
        shelves.append(
            {
                "shelf_no": shelf_no,
                "piece_count": len(items),
                "used_mm2": used,
                "usable_mm2": usable,
                "utilisation_pct": pct,
                "tallest_mm": max((int(i["height_mm"]) for i in items), default=0),
            }
        )
        if items and pct > 75:
            warnings.append(
                f"shelf {shelf_no} is {pct}% packed; heat circulation" " will be uneven"
            )
        if not items and load["items"]:
            warnings.append(f"shelf {shelf_no} is empty in a packed load")
    by_member: dict[str, dict[str, Any]] = {}
    for item in load["items"]:
        entry = by_member.setdefault(
            str(item["member_code"]),
            {"member_code": item["member_code"], "pieces": 0, "fee_cents": 0},
        )
        entry["pieces"] += 1
        entry["fee_cents"] += int(item["fee_cents"])
    return {
        "load_code": load["code"],
        "kiln_code": load["kiln_code"],
        "schedule_code": load["schedule_code"],
        "status": load["status"],
        "piece_count": load["piece_count"],
        "total_fee_cents": load["total_fee_cents"],
        "shelves": shelves,
        "members": sorted(by_member.values(), key=lambda e: str(e["member_code"])),
        "warnings": warnings,
    }


def invoice_fees(store: Store, actor: str, ref: str | int) -> list[dict[str, Any]]:
    """Invoice each owner's firing fees once, one draft per member."""
    load = get_load(store, ref)
    if load["status"] not in ("ready", "firing", "fired"):
        raise TransitionError(
            f"firing fees are invoiced once a load is ready, not {load['status']}"
        )
    by_member: dict[int, list[dict[str, Any]]] = {}
    for item in load["items"]:
        by_member.setdefault(int(item["member_id"]), []).append(item)
    invoices = []
    # One outer transaction: a double-invoice attempt must not leave
    # orphan draft invoices behind when the sourced line conflicts.
    with store.write(actor, "load.invoice_fees", "load", int(load["id"])):
        invoices = _invoice_fees_inner(store, actor, load, by_member)
    return invoices


def _invoice_fees_inner(
    store: Store,
    actor: str,
    load: dict[str, Any],
    by_member: dict[int, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    invoices = []
    for member_id, items in sorted(by_member.items()):
        invoice = billing.create_invoice(store, actor, member_ref=member_id)
        for item in items:
            invoice = billing.add_line(
                store,
                actor,
                invoice_id=int(invoice["id"]),
                description=(
                    f"Firing fee {item['piece_code']} in load {load['code']}"
                    f" ({load['schedule_kind']} to cone {load['target_cone']})"
                ),
                amount_cents=int(item["fee_cents"]),
                source_type="load_item",
                source_id=int(item["id"]),
            )
        invoices.append(invoice)
    return invoices
