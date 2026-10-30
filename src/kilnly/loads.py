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
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from . import billing, clays, elements, glazes, kilns, pieces, schedules
from .errors import (
    CompatibilityError,
    ConflictError,
    KilnlyError,
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .store import Store, grouped_rows, lookup_code_or_id, rows_by_id
from .values import (
    circle_area_mm2,
    cylinder_volume_litres,
    now_iso,
    parse_date,
    require_choice,
    require_code,
    round_half_up_cents,
)

STATUSES = ("planned", "ready", "firing", "fired", "cancelled")
OPEN_STATUSES = ("planned", "ready")
USABLE_SHELF_FRACTION = Decimal("0.85")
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
    return circle_area_mm2(diameter_mm)


def piece_volume_litres(piece: dict[str, Any]) -> Decimal:
    """Bounding-cylinder volume; the studio prices shelf space by it."""
    return cylinder_volume_litres(int(piece["diameter_mm"]), int(piece["height_mm"]))


def firing_fee_cents(piece: dict[str, Any], kind: str) -> int:
    base = BASE_FEE_CENTS.get(kind, BASE_FEE_CENTS["other"])
    volume_charge = piece_volume_litres(piece) * VOLUME_RATE_CENTS_PER_LITRE
    return base + round_half_up_cents(volume_charge)


def usable_shelf_area_mm2(kiln: dict[str, Any]) -> int:
    """Shelf disc area usable for ware (85%, heat-circulation gaps)."""
    return int(Decimal(kilns.shelf_area_mm2(kiln)) * USABLE_SHELF_FRACTION)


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


def _decorate_rows(store: Store, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Decorate load rows, batch-fetching kilns, schedules and items."""
    kiln_rows = rows_by_id(store, "kilns", [int(row["kiln_id"]) for row in rows])
    schedule_rows = rows_by_id(
        store, "schedules", [int(row["schedule_id"]) for row in rows]
    )
    items_by_load = grouped_rows(
        store,
        "load_items",
        "load_id",
        [int(row["id"]) for row in rows],
        frozenset({"load_id"}),
    )
    piece_rows = rows_by_id(
        store,
        "pieces",
        [int(item["piece_id"]) for items in items_by_load.values() for item in items],
    )
    member_rows = rows_by_id(
        store,
        "members",
        [int(piece["member_id"]) for piece in piece_rows.values()],
    )
    decorated = []
    for row in rows:
        kiln = kiln_rows[int(row["kiln_id"])]
        schedule = schedule_rows[int(row["schedule_id"])]
        # grouped_rows orders by id; items were ordered shelf, then id.
        raw_items = sorted(
            items_by_load[int(row["id"])],
            key=lambda item: (int(item["shelf_no"]), int(item["id"])),
        )
        items = []
        for item in raw_items:
            piece = piece_rows[int(item["piece_id"])]
            items.append(
                {
                    **item,
                    "piece_code": piece["code"],
                    "member_id": piece["member_id"],
                    "form": piece["form"],
                    "piece_status": piece["status"],
                    "height_mm": piece["height_mm"],
                    "diameter_mm": piece["diameter_mm"],
                    "member_code": member_rows[int(piece["member_id"])]["code"],
                    "footprint_mm2": footprint_mm2(int(piece["diameter_mm"])),
                }
            )
        decorated.append(
            {
                **row,
                "kiln_code": kiln["code"],
                "schedule_code": schedule["code"],
                "schedule_kind": schedule["kind"],
                "target_cone": schedule["target_cone"],
                "items": items,
                "piece_count": len(items),
                "total_fee_cents": sum(int(i["fee_cents"]) for i in items),
            }
        )
    return decorated


def get_load(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "loads", ref)
    if row is None:
        raise NotFoundError(f"load not found: {ref}")
    return _decorate_rows(store, [row])[0]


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
        f"SELECT * FROM loads{where} ORDER BY id",  # noqa: S608
        tuple(params),
    )
    return _decorate_rows(store, rows)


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
    usable = usable_shelf_area_mm2(kiln)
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
    usable = usable_shelf_area_mm2(kiln)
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


def plan_load(
    store: Store,
    *,
    kiln_ref: str | int,
    schedule_ref: str | int,
    piece_refs: list[str],
    on: str | date | None = None,
) -> dict[str, Any]:
    """Dry-run packing plan: which pieces fit where, and what is refused.

    Nothing is written. Candidates are placed largest-footprint first
    (first-fit decreasing) onto the shelf whose remaining usable area
    fits them most snugly (best-fit), so big ware is never stranded
    by a shelf nibbled full of mugs. Every placement runs the same
    compatibility checks as packing a real load — lifecycle stage,
    drying readiness, clay and glaze cone ranges, rim and layer
    clearances, shelf area, and not already packed in an open load —
    so a plan that says "fits" can be packed as drawn. Pieces that
    cannot go in are reported with the exact refusal reason instead
    of failing the whole plan, because the useful answer at the kiln
    is usually "these nine go in, that platter waits".
    """
    if not piece_refs:
        raise ValidationError("a load plan needs at least one piece")
    if len(set(piece_refs)) != len(piece_refs):
        raise ValidationError("a piece may appear only once in a load plan")
    kiln = kilns.get_kiln(store, kiln_ref)
    schedule = schedules.get_schedule(store, schedule_ref)
    plan_date = parse_date(on) if on else date.today()
    candidates = [pieces.get_piece(store, ref) for ref in piece_refs]
    candidates.sort(
        key=lambda piece: footprint_mm2(int(piece["diameter_mm"])),
        reverse=True,
    )
    usable = usable_shelf_area_mm2(kiln)
    shelf_count = int(kiln["shelf_count"])
    placed: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    synthetic: dict[str, Any] = {
        "id": -1,
        "code": "PLAN",
        "kiln_id": kiln["id"],
        "schedule_id": schedule["id"],
        "items": placed,
    }
    for piece in candidates:
        footprint = footprint_mm2(int(piece["diameter_mm"]))
        used_by_shelf = {
            shelf_no: sum(
                int(item["footprint_mm2"])
                for item in placed
                if int(item["shelf_no"]) == shelf_no
            )
            for shelf_no in range(1, shelf_count + 1)
        }
        # Best-fit order: tightest shelf that could still hold it first.
        shelf_order = sorted(
            range(1, shelf_count + 1),
            key=lambda shelf_no: usable - used_by_shelf[shelf_no],
        )
        refusal: str | None = None
        for shelf_no in shelf_order:
            if used_by_shelf[shelf_no] + footprint > usable:
                continue
            try:
                _check_piece_fits(store, synthetic, piece, shelf_no, plan_date)
            except KilnlyError as exc:
                refusal = exc.message
                break
            placed.append(
                {
                    "piece_code": piece["code"],
                    "member_code": piece["member_code"],
                    "shelf_no": shelf_no,
                    "footprint_mm2": footprint,
                    "height_mm": int(piece["height_mm"]),
                    "diameter_mm": int(piece["diameter_mm"]),
                    "fee_cents": firing_fee_cents(piece, str(schedule["kind"])),
                }
            )
            refusal = None
            break
        else:
            refusal = refusal or (
                f"no shelf in {kiln['code']} has {footprint}mm2 of usable"
                " area left for this piece"
            )
        if refusal is not None:
            rejected.append({"piece_code": piece["code"], "reason": refusal})
    shelves: list[dict[str, Any]] = []
    for shelf_no in range(1, shelf_count + 1):
        items = [item for item in placed if int(item["shelf_no"]) == shelf_no]
        used = sum(int(item["footprint_mm2"]) for item in items)
        shelves.append(
            {
                "shelf_no": shelf_no,
                "piece_count": len(items),
                "used_mm2": used,
                "usable_mm2": usable,
                "utilisation_pct": round(used * 100 / usable) if usable else 0,
                "tallest_mm": max(
                    (int(item["height_mm"]) for item in items), default=0
                ),
                "pieces": [str(item["piece_code"]) for item in items],
            }
        )
    by_member: dict[str, dict[str, Any]] = {}
    for item in placed:
        entry = by_member.setdefault(
            str(item["member_code"]),
            {"member_code": item["member_code"], "pieces": 0, "fee_cents": 0},
        )
        entry["pieces"] += 1
        entry["fee_cents"] += int(item["fee_cents"])
    warnings = [
        f"shelf {shelf['shelf_no']} is {shelf['utilisation_pct']}% packed;"
        " heat circulation will be uneven"
        for shelf in shelves
        if shelf["piece_count"] and int(shelf["utilisation_pct"]) > 75
    ]
    if rejected:
        warnings.append(
            f"{len(rejected)} piece(s) do not fit this plan and wait"
            " for the next load"
        )
    return {
        "kiln_code": kiln["code"],
        "schedule_code": schedule["code"],
        "schedule_kind": schedule["kind"],
        "target_cone": schedule["target_cone"],
        "planned_on": plan_date.isoformat(),
        "placed": placed,
        "rejected": rejected,
        "shelves": shelves,
        "members": sorted(by_member.values(), key=lambda e: str(e["member_code"])),
        "piece_count": len(placed),
        "total_fee_cents": sum(int(item["fee_cents"]) for item in placed),
        "warnings": warnings,
    }


# Cooling allowance after the schedule ends before the kiln can be
# unloaded and reloaded, by fuel: wood kilns hold heat longest.
COOLING_MINUTES = {"electric": 480, "gas": 600, "wood": 1440}
TURNAROUND_MINUTES = 120


def firing_calendar(
    store: Store,
    *,
    on: str | date | None = None,
    days: int = 14,
    kiln_ref: str = "",
) -> list[dict[str, Any]]:
    """Per-kiln firing outlook: planned loads, clashes and free days.

    A planned or ready load occupies its kiln from its planned date
    for the schedule duration plus cooling and turnaround; two loads
    whose occupied windows overlap on one kiln cannot both fire as
    planned, and the later one is flagged with the earliest date it
    could actually start. Loads with no planned date are counted as
    unscheduled rather than silently dropped, and a kiln that is
    out of service, or falls due service inside the window, is
    flagged so nobody plans a firing into a service week.
    """
    when = parse_date(on, "report date") if on else date.today()
    if days < 1 or days > 90:
        raise ValidationError("days must be between 1 and 90")
    horizon_end = when + timedelta(days=days)
    kiln_rows = kilns.list_kilns(store)
    if kiln_ref:
        wanted = kilns.get_kiln(store, kiln_ref)
        kiln_rows = [k for k in kiln_rows if int(k["id"]) == int(wanted["id"])]
    report = []
    for kiln in kiln_rows:
        loads_here = [
            load
            for load in list_loads(store, kiln_ref=str(kiln["id"]))
            if load["status"] in ("planned", "ready")
        ]
        scheduled = []
        unscheduled = 0
        for load in loads_here:
            if not load["planned_on"]:
                unscheduled += 1
                continue
            schedule = schedules.get_schedule(store, int(load["schedule_id"]))
            occupied = (
                int(schedule["duration_minutes"])
                + COOLING_MINUTES.get(str(kiln["fuel"]), 480)
                + TURNAROUND_MINUTES
            )
            start = parse_date(str(load["planned_on"]))
            scheduled.append(
                {
                    "load_code": load["code"],
                    "status": load["status"],
                    "schedule_code": load["schedule_code"],
                    "kind": load["schedule_kind"],
                    "target_cone": load["target_cone"],
                    "pieces": int(load["piece_count"]),
                    "fee_cents": int(load["total_fee_cents"]),
                    "planned_on": start.isoformat(),
                    "duration_minutes": int(schedule["duration_minutes"]),
                    "occupied_minutes": occupied,
                    "occupied_days": -(-occupied // 1440),
                    "free_on": (start + timedelta(minutes=occupied)).isoformat(),
                    "in_window": when <= start < horizon_end,
                    "overdue": start < when,
                    "clashes_with": None,
                    "earliest_start_on": None,
                }
            )
        scheduled.sort(key=lambda row: (str(row["planned_on"]), str(row["load_code"])))
        busy_until: date | None = None
        busy_code: str | None = None
        for entry in scheduled:
            start = parse_date(str(entry["planned_on"]))
            if busy_until is not None and start < busy_until:
                entry["clashes_with"] = busy_code
                entry["earliest_start_on"] = busy_until.isoformat()
            # Occupancy is counted in whole days from the planned
            # date: a kiln freed mid-day is planned again next day.
            free_day = start + timedelta(days=int(entry["occupied_days"]))
            if busy_until is None or free_day > busy_until:
                busy_until = free_day
                busy_code = str(entry["load_code"])
            entry["free_on"] = free_day.isoformat()
        in_window = [e for e in scheduled if e["in_window"]]
        occupied_days = sum(
            int(e["occupied_days"]) for e in in_window if not e["clashes_with"]
        )
        service_due = kiln["service_due_on"]
        warnings = []
        if kiln["status"] != "active":
            warnings.append(f"kiln is {kiln['status']}")
        if service_due and parse_date(str(service_due)) < horizon_end:
            warnings.append(f"service due {service_due}")
        if unscheduled:
            warnings.append(f"{unscheduled} load(s) have no planned date")
        clashes = [e for e in scheduled if e["clashes_with"]]
        if clashes:
            warnings.append(f"{len(clashes)} planned load(s) clash")
        report.append(
            {
                "kiln_code": kiln["code"],
                "fuel": kiln["fuel"],
                "status": kiln["status"],
                "service_due_on": service_due,
                "on_date": when.isoformat(),
                "days": days,
                "loads": scheduled,
                "unscheduled_loads": unscheduled,
                "clashes": len(clashes),
                "occupied_days_in_window": min(occupied_days, days),
                "free_days_in_window": max(0, days - occupied_days),
                "utilisation_tenths": min(1000, occupied_days * 1000 // days),
                "warnings": warnings,
                "verdict": (
                    "blocked"
                    if kiln["status"] != "active" and scheduled
                    else "clashes"
                    if clashes
                    else "busy"
                    if occupied_days >= days
                    else "has_space"
                ),
            }
        )
    return report
