"""Supplier deliveries, material lots and stocktake sessions.

Buying stock used to be a single purchase movement; a real delivery
is a document. A delivery is drafted against a supplier, lines are
added per material with the supplier's lot code, quantity, unit
cost and expiry, and receiving it posts every line into the stock
ledger at once — damaged grams are recorded but never stocked, so
the ledger only ever claims what actually reached the shelf. Each
stocked line becomes a material lot.

Lots answer the question the ledger alone cannot: how much of the
silica on the shelf is the bag that expires next month? Remaining
quantity per lot is replayed from the movement ledger first-in,
first-out — consumption draws the oldest pool first, unallocated
pre-lot stock included — so expiry reports and write-offs work
from the same numbers as stock itself. Writing off an expired lot
posts a waste movement pinned to that lot.

A stocktake session counts many materials under one code: each
count snapshots the expected grams, a variance needs a reason, and
closing the session posts one adjustment per variance, bringing
the ledger to the counted quantities. One session is open at a
time, because two counts of the same shelf cannot both be right.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from typing import Any

from . import materials
from .errors import (
    ConflictError,
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .store import (
    Store,
    aggregates_by_parent,
    grouped_rows,
    lookup_code_or_id,
    rows_by_id,
)
from .values import now_iso, parse_date, require_choice, require_code, require_text

DELIVERY_STATUSES = ("draft", "received", "rejected")
SESSION_STATUSES = ("open", "closed", "cancelled")
EXPIRY_WARNING_DAYS = 60


# -------------------------------------------------------------- deliveries
def add_delivery(
    store: Store,
    actor: str,
    *,
    code: str,
    supplier: str,
    reference: str = "",
    expected_on: str | date | None = None,
    notes: str = "",
) -> dict[str, Any]:
    code = require_code(code, "delivery code")
    supplier = require_text(supplier, "supplier")
    expected = parse_date(expected_on, "expected date") if expected_on else None
    try:
        with store.write(actor, "delivery.add", "delivery", detail={"code": code}):
            cursor = store.conn.execute(
                "INSERT INTO supplier_deliveries (code, supplier,"
                " reference, status, expected_on, notes, created_at)"
                " VALUES (?, ?, ?, 'draft', ?, ?, ?)",
                (
                    code,
                    supplier,
                    reference.strip(),
                    expected.isoformat() if expected else None,
                    notes.strip(),
                    now_iso(),
                ),
            )
            delivery_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"delivery code already exists: {code}"
        ) from exc
    return get_delivery(store, delivery_id)


def _decorate_delivery_rows(
    store: Store, rows: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Decorate delivery rows, batch-fetching lines and materials."""
    lines_by_delivery = grouped_rows(
        store,
        "delivery_lines",
        "delivery_id",
        [int(row["id"]) for row in rows],
        frozenset({"delivery_id"}),
    )
    material_rows = rows_by_id(
        store,
        "materials",
        [
            int(line["material_id"])
            for lines in lines_by_delivery.values()
            for line in lines
        ],
    )
    decorated = []
    for row in rows:
        lines = []
        for raw in lines_by_delivery[int(row["id"])]:
            stocked = int(raw["grams"]) - int(raw["damaged_grams"])
            lines.append(
                {
                    **raw,
                    "material_code": material_rows[int(raw["material_id"])]["code"],
                    "stocked_grams": stocked,
                    "line_cost_cents": stocked
                    * int(raw["unit_cost_cents_per_kg"])
                    // 1000,
                }
            )
        decorated.append(
            {
                **row,
                "lines": lines,
                "line_count": len(lines),
                "total_grams": sum(int(line["grams"]) for line in lines),
                "damaged_grams": sum(int(line["damaged_grams"]) for line in lines),
                "stocked_grams": sum(int(line["stocked_grams"]) for line in lines),
                "total_cost_cents": sum(int(line["line_cost_cents"]) for line in lines),
            }
        )
    return decorated


def get_delivery(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "supplier_deliveries", ref)
    if row is None:
        raise NotFoundError(f"delivery not found: {ref}")
    return _decorate_delivery_rows(store, [row])[0]


def list_deliveries(
    store: Store, *, status: str = "", supplier: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, DELIVERY_STATUSES, "delivery status"))
    if supplier:
        clauses.append("lower(supplier) = ?")
        params.append(supplier.strip().lower())
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM supplier_deliveries{where}"  # noqa: S608
        " ORDER BY COALESCE(received_on, expected_on, ''), code",
        tuple(params),
    )
    return _decorate_delivery_rows(store, rows)


def add_delivery_line(
    store: Store,
    actor: str,
    delivery_ref: str | int,
    *,
    material_ref: str | int,
    lot_code: str,
    grams: int,
    damaged_grams: int = 0,
    unit_cost_cents_per_kg: int = 0,
    expires_on: str | date | None = None,
) -> dict[str, Any]:
    lot_code = require_code(lot_code, "lot code")
    if grams <= 0:
        raise ValidationError("delivery line grams must be positive")
    if not 0 <= damaged_grams <= grams:
        raise ValidationError("damaged grams must be between zero and the line grams")
    if unit_cost_cents_per_kg < 0:
        raise ValidationError("unit cost must not be negative")
    expires = parse_date(expires_on, "lot expiry date") if expires_on else None
    try:
        with store.write(actor, "delivery.add_line", "delivery"):
            delivery = get_delivery(store, delivery_ref)
            if delivery["status"] != "draft":
                raise TransitionError(
                    f"delivery {delivery['code']} is {delivery['status']};"
                    " lines can only be added to a draft"
                )
            material = materials.get_material(store, material_ref)
            if material["status"] != "active":
                raise TransitionError(
                    f"material {material['code']} is discontinued;"
                    " it cannot be received"
                )
            existing = store.one(
                "SELECT id FROM material_lots WHERE material_id = ?"
                " AND lot_code = ?",
                (material["id"], lot_code),
            )
            if existing is not None:
                raise ConflictError(
                    f"lot {lot_code} already exists for {material['code']}"
                )
            cursor = store.conn.execute(
                "INSERT INTO delivery_lines (delivery_id, material_id,"
                " lot_code, grams, damaged_grams,"
                " unit_cost_cents_per_kg, expires_on, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    delivery["id"],
                    material["id"],
                    lot_code,
                    grams,
                    damaged_grams,
                    unit_cost_cents_per_kg,
                    expires.isoformat() if expires else None,
                    now_iso(),
                ),
            )
            line_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"lot {lot_code} is already on this delivery"
        ) from exc
    result = get_delivery(store, int(delivery["id"]))
    result["added_line_id"] = line_id
    return result


def receive_delivery(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    on: str | date | None = None,
) -> dict[str, Any]:
    """Post every line of a draft delivery into stock as lots."""
    received = parse_date(on, "received date") if on else date.today()
    with store.write(actor, "delivery.receive", "delivery"):
        delivery = get_delivery(store, ref)
        if delivery["status"] != "draft":
            raise TransitionError(
                f"delivery {delivery['code']} is {delivery['status']};"
                " only a draft can be received"
            )
        if not delivery["lines"]:
            raise TransitionError("a delivery with no lines cannot be received")
        for line in delivery["lines"]:
            if line["expires_on"] and parse_date(str(line["expires_on"])) <= received:
                raise ValidationError(
                    f"lot {line['lot_code']} expires {line['expires_on']},"
                    f" on or before receipt {received.isoformat()};"
                    " refuse it or correct the expiry"
                )
            material = materials.get_material(store, int(line["material_id"]))
            if material["status"] != "active":
                raise TransitionError(
                    f"material {material['code']} is discontinued;"
                    " it cannot be received"
                )
        for line in delivery["lines"]:
            stocked = int(line["stocked_grams"])
            lot_id = None
            movement_id = None
            if stocked > 0:
                cursor = store.conn.execute(
                    "INSERT INTO material_lots (material_id, lot_code,"
                    " received_on, expires_on, grams_received,"
                    " unit_cost_cents_per_kg, status, created_at)"
                    " VALUES (?, ?, ?, ?, ?, ?, 'open', ?)",
                    (
                        line["material_id"],
                        line["lot_code"],
                        received.isoformat(),
                        line["expires_on"],
                        stocked,
                        line["unit_cost_cents_per_kg"],
                        now_iso(),
                    ),
                )
                lot_id = int(cursor.lastrowid or 0)
                moved = materials.move_stock(
                    store,
                    actor,
                    int(line["material_id"]),
                    kind="purchase",
                    grams=stocked,
                    unit_cost_cents_per_kg=int(line["unit_cost_cents_per_kg"]),
                    reference=(f"delivery {delivery['code']} lot {line['lot_code']}"),
                    on=received,
                )
                movement_id = int(moved["movement_id"])
                store.conn.execute(
                    "UPDATE material_movements SET lot_id = ? WHERE id = ?",
                    (lot_id, movement_id),
                )
            store.conn.execute(
                "UPDATE delivery_lines SET lot_id = ?, movement_id = ?" " WHERE id = ?",
                (lot_id, movement_id, line["id"]),
            )
        store.conn.execute(
            "UPDATE supplier_deliveries SET status = 'received',"
            " received_on = ? WHERE id = ?",
            (received.isoformat(), delivery["id"]),
        )
    return get_delivery(store, int(delivery["id"]))


def reject_delivery(
    store: Store, actor: str, ref: str | int, *, note: str = ""
) -> dict[str, Any]:
    if not note.strip():
        raise ValidationError("rejecting a delivery needs a note saying why")
    with store.write(actor, "delivery.reject", "delivery"):
        delivery = get_delivery(store, ref)
        if delivery["status"] != "draft":
            raise TransitionError(
                f"delivery {delivery['code']} is {delivery['status']};"
                " only a draft can be rejected"
            )
        store.conn.execute(
            "UPDATE supplier_deliveries SET status = 'rejected',"
            " notes = ? WHERE id = ?",
            (note.strip(), delivery["id"]),
        )
    return get_delivery(store, int(delivery["id"]))


# -------------------------------------------------------------------- lots
def _remaining_from_movements(
    movements: list[dict[str, Any]],
) -> dict[int, int]:
    """Replay one material's ledger FIFO; remaining grams per lot id."""
    pools: list[list[Any]] = []  # [lot_id or None, remaining]
    for movement in movements:
        signed = int(movement["signed_grams"])
        if signed > 0:
            pools.append([movement["lot_id"], signed])
            continue
        to_draw = -signed
        if movement["lot_id"] is not None:
            # A pinned draw (lot write-off) empties its own lot first.
            pools.sort(key=lambda pool: pool[0] != movement["lot_id"])
        for pool in pools:
            if to_draw <= 0:
                break
            taken = min(int(pool[1]), to_draw)
            pool[1] = int(pool[1]) - taken
            to_draw -= taken
    remaining: dict[int, int] = {}
    for lot_id, grams in pools:
        if lot_id is not None:
            remaining[int(lot_id)] = remaining.get(int(lot_id), 0) + int(grams)
    return remaining


def _lot_remaining_by_material(
    store: Store, material_ids: list[int]
) -> dict[int, dict[int, int]]:
    """FIFO remaining grams per lot, for many materials in one query."""
    unique = sorted(set(material_ids))
    if not unique:
        return {}
    marks = ", ".join("?" for _ in unique)
    movements = store.all(
        "SELECT material_id, signed_grams, lot_id"  # noqa: S608
        " FROM material_movements"
        f" WHERE material_id IN ({marks}) ORDER BY material_id, on_date, id",
        tuple(unique),
    )
    by_material: dict[int, list[dict[str, Any]]] = {key: [] for key in unique}
    for movement in movements:
        by_material[int(movement["material_id"])].append(movement)
    return {
        material_id: _remaining_from_movements(rows)
        for material_id, rows in by_material.items()
    }


def _decorate_lot_rows(
    store: Store, rows: list[dict[str, Any]], when: date
) -> list[dict[str, Any]]:
    """Decorate lot rows as of ``when``, batch-fetching materials."""
    material_rows = rows_by_id(
        store, "materials", [int(row["material_id"]) for row in rows]
    )
    remaining_by_material = _lot_remaining_by_material(
        store, [int(row["material_id"]) for row in rows]
    )
    decorated = []
    for row in rows:
        material = material_rows.get(int(row["material_id"]))
        if material is None:
            raise NotFoundError(f"material lot not found: {row['id']}")
        remaining = remaining_by_material[int(row["material_id"])].get(
            int(row["id"]), 0
        )
        state = "open"
        if row["status"] == "written_off":
            state = "written_off"
        elif remaining <= 0:
            state = "exhausted"
        elif row["expires_on"] and parse_date(str(row["expires_on"])) < when:
            state = "expired"
        elif row["expires_on"] and parse_date(
            str(row["expires_on"])
        ) <= when + timedelta(days=EXPIRY_WARNING_DAYS):
            state = "expiring"
        decorated.append(
            {
                **row,
                "material_code": material["code"],
                "material_name": material["name"],
                "remaining_grams": remaining,
                "remaining_value_cents": remaining
                * int(row["unit_cost_cents_per_kg"])
                // 1000,
                "state": state,
            }
        )
    return decorated


def get_lot(
    store: Store, lot_id: int, *, on: str | date | None = None
) -> dict[str, Any]:
    row = store.one("SELECT * FROM material_lots WHERE id = ?", (lot_id,))
    if row is None:
        raise NotFoundError(f"material lot not found: {lot_id}")
    when = parse_date(on, "report date") if on else date.today()
    return _decorate_lot_rows(store, [row], when)[0]


def list_lots(
    store: Store,
    *,
    material_ref: str = "",
    state: str = "",
    on: str | date | None = None,
) -> list[dict[str, Any]]:
    clauses = ""
    params: list[Any] = []
    if material_ref:
        clauses = " WHERE material_id = ?"
        params.append(materials.get_material(store, material_ref)["id"])
    rows = store.all(
        f"SELECT * FROM material_lots{clauses}"  # noqa: S608
        " ORDER BY COALESCE(expires_on, '9999-12-31'), received_on, id",
        tuple(params),
    )
    # ``on`` was parsed per lot, so an empty list never validated it.
    lots: list[dict[str, Any]] = []
    if rows:
        when = parse_date(on, "report date") if on else date.today()
        lots = _decorate_lot_rows(store, rows, when)
    if state:
        wanted = require_choice(
            state,
            ("open", "expiring", "expired", "exhausted", "written_off"),
            "lot state",
        )
        lots = [lot for lot in lots if lot["state"] == wanted]
    return lots


def expiring_lots(
    store: Store,
    *,
    on: str | date | None = None,
    within_days: int = EXPIRY_WARNING_DAYS,
) -> list[dict[str, Any]]:
    if within_days < 0:
        raise ValidationError("within days must not be negative")
    when = parse_date(on, "report date") if on else date.today()
    report = []
    for lot in list_lots(store, on=when):
        if lot["remaining_grams"] <= 0 or not lot["expires_on"]:
            continue
        expires = parse_date(str(lot["expires_on"]))
        days_left = (expires - when).days
        if days_left <= within_days:
            report.append({**lot, "days_left": days_left})
    return report


def write_off_lot(
    store: Store,
    actor: str,
    lot_id: int,
    *,
    note: str = "",
    on: str | date | None = None,
) -> dict[str, Any]:
    """Waste whatever remains of a lot, pinned to that lot."""
    if not note.strip():
        raise ValidationError("writing off a lot needs a note saying why")
    when = parse_date(on, "write-off date") if on else date.today()
    with store.write(actor, "lot.write_off", "material_lot", lot_id):
        lot = get_lot(store, lot_id, on=when)
        if lot["status"] == "written_off":
            raise TransitionError(f"lot {lot['lot_code']} is already written off")
        remaining = int(lot["remaining_grams"])
        if remaining > 0:
            moved = materials.move_stock(
                store,
                actor,
                int(lot["material_id"]),
                kind="waste",
                grams=remaining,
                reference=f"lot {lot['lot_code']} write-off",
                note=note.strip(),
                on=when,
            )
            store.conn.execute(
                "UPDATE material_movements SET lot_id = ? WHERE id = ?",
                (lot_id, moved["movement_id"]),
            )
        store.conn.execute(
            "UPDATE material_lots SET status = 'written_off',"
            " writeoff_note = ? WHERE id = ?",
            (note.strip(), lot_id),
        )
    result = get_lot(store, lot_id, on=when)
    result["written_off_grams"] = remaining
    return result


# --------------------------------------------------------------- stocktake
def start_stocktake(
    store: Store,
    actor: str,
    *,
    code: str,
    on: str | date | None = None,
    notes: str = "",
) -> dict[str, Any]:
    code = require_code(code, "stocktake code")
    started = parse_date(on, "stocktake date") if on else date.today()
    try:
        with store.write(actor, "stocktake.start", "stocktake", detail={"code": code}):
            open_session = store.one(
                "SELECT code FROM stocktake_sessions WHERE status = 'open'"
            )
            if open_session is not None:
                raise ConflictError(
                    f"stocktake {open_session['code']} is still open;"
                    " close or cancel it before starting another"
                )
            cursor = store.conn.execute(
                "INSERT INTO stocktake_sessions (code, status, started_on,"
                " notes, created_at) VALUES (?, 'open', ?, ?, ?)",
                (code, started.isoformat(), notes.strip(), now_iso()),
            )
            session_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"stocktake code already exists: {code}"
        ) from exc
    return get_stocktake(store, session_id)


def _decorate_stocktake_rows(
    store: Store, rows: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Decorate stocktake rows, batch-fetching lines and average costs.

    Variance value uses each material's weighted-average purchase
    cost (as materials.get_material computes it), summed for every
    counted material in one GROUP BY instead of one lookup per line.
    """
    lines_by_session = grouped_rows(
        store,
        "stocktake_lines",
        "session_id",
        [int(row["id"]) for row in rows],
        frozenset({"session_id"}),
    )
    material_ids = [
        int(line["material_id"])
        for lines in lines_by_session.values()
        for line in lines
    ]
    material_rows = rows_by_id(store, "materials", material_ids)
    purchases = aggregates_by_parent(
        store,
        "material_movements",
        "material_id",
        {
            "grams": "COALESCE(SUM(signed_grams), 0)",
            "weighted": ("COALESCE(SUM(signed_grams * unit_cost_cents_per_kg), 0)"),
        },
        material_ids,
        allowed_columns=frozenset({"material_id"}),
        where="kind = ?",
        params=("purchase",),
    )

    def average_cost(material_id: int) -> int:
        totals = purchases.get(material_id) or {}
        grams = int(totals.get("grams") or 0)
        if grams <= 0:
            return 0
        return int(totals.get("weighted") or 0) // grams

    decorated = []
    for row in rows:
        # grouped_rows orders by id; lines were ordered by material code.
        raw_lines = sorted(
            lines_by_session[int(row["id"])],
            key=lambda line: str(material_rows[int(line["material_id"])]["code"]),
        )
        lines = []
        for raw in raw_lines:
            variance = int(raw["counted_grams"]) - int(raw["expected_grams"])
            lines.append(
                {
                    **raw,
                    "material_code": material_rows[int(raw["material_id"])]["code"],
                    "variance_grams": variance,
                    "variance_value_cents": variance
                    * average_cost(int(raw["material_id"]))
                    // 1000,
                }
            )
        variances = [line for line in lines if line["variance_grams"] != 0]
        decorated.append(
            {
                **row,
                "lines": lines,
                "counted_materials": len(lines),
                "variance_lines": len(variances),
                "net_variance_grams": sum(
                    int(line["variance_grams"]) for line in lines
                ),
                "net_variance_value_cents": sum(
                    int(line["variance_value_cents"]) for line in lines
                ),
                "shortage_grams": sum(
                    -int(line["variance_grams"])
                    for line in lines
                    if line["variance_grams"] < 0
                ),
            }
        )
    return decorated


def get_stocktake(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "stocktake_sessions", ref)
    if row is None:
        raise NotFoundError(f"stocktake not found: {ref}")
    return _decorate_stocktake_rows(store, [row])[0]


def list_stocktakes(store: Store, *, status: str = "") -> list[dict[str, Any]]:
    clauses = ""
    params: list[Any] = []
    if status:
        clauses = " WHERE status = ?"
        params.append(require_choice(status, SESSION_STATUSES, "stocktake status"))
    rows = store.all(
        f"SELECT * FROM stocktake_sessions{clauses} ORDER BY started_on, code",  # noqa: S608
        tuple(params),
    )
    return _decorate_stocktake_rows(store, rows)


def count_stocktake(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    material_ref: str | int,
    counted_grams: int,
    reason: str = "",
    on: str | date | None = None,
) -> dict[str, Any]:
    """Count one material in an open session; recounts replace."""
    if counted_grams < 0:
        raise ValidationError("counted grams must not be negative")
    when = parse_date(on, "count date") if on else date.today()
    with store.write(actor, "stocktake.count", "stocktake"):
        session = get_stocktake(store, ref)
        if session["status"] != "open":
            raise TransitionError(
                f"stocktake {session['code']} is {session['status']};"
                " only an open session can be counted"
            )
        material = materials.get_material(store, material_ref)
        expected = int(material["stock_grams"])
        if counted_grams != expected and not reason.strip():
            raise ValidationError(
                f"counted {counted_grams}g against {expected}g expected"
                f" for {material['code']}; a variance needs a reason"
            )
        store.conn.execute(
            "INSERT INTO stocktake_lines (session_id, material_id,"
            " expected_grams, counted_grams, reason, counted_on,"
            " created_at) VALUES (?, ?, ?, ?, ?, ?, ?)"
            " ON CONFLICT (session_id, material_id) DO UPDATE SET"
            " expected_grams = excluded.expected_grams,"
            " counted_grams = excluded.counted_grams,"
            " reason = excluded.reason,"
            " counted_on = excluded.counted_on",
            (
                session["id"],
                material["id"],
                expected,
                counted_grams,
                reason.strip(),
                when.isoformat(),
                now_iso(),
            ),
        )
    return get_stocktake(store, int(session["id"]))


def close_stocktake(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    on: str | date | None = None,
) -> dict[str, Any]:
    """Post one adjustment per variance, bringing stock to counted."""
    when = parse_date(on, "closing date") if on else date.today()
    with store.write(actor, "stocktake.close", "stocktake"):
        session = get_stocktake(store, ref)
        if session["status"] != "open":
            raise TransitionError(
                f"stocktake {session['code']} is {session['status']};"
                " only an open session can close"
            )
        if not session["lines"]:
            raise TransitionError("a stocktake with no counts cannot close")
        for line in session["lines"]:
            material = materials.get_material(store, int(line["material_id"]))
            delta = int(line["counted_grams"]) - int(material["stock_grams"])
            if delta == 0:
                continue
            moved = materials.move_stock(
                store,
                actor,
                int(line["material_id"]),
                kind="adjust",
                grams=delta,
                reference=f"stocktake {session['code']}",
                note=str(line["reason"]) or "stocktake variance",
                on=when,
            )
            store.conn.execute(
                "UPDATE stocktake_lines SET movement_id = ? WHERE id = ?",
                (moved["movement_id"], line["id"]),
            )
        store.conn.execute(
            "UPDATE stocktake_sessions SET status = 'closed',"
            " closed_on = ? WHERE id = ?",
            (when.isoformat(), session["id"]),
        )
    return get_stocktake(store, int(session["id"]))


def cancel_stocktake(
    store: Store, actor: str, ref: str | int, *, note: str = ""
) -> dict[str, Any]:
    if not note.strip():
        raise ValidationError("cancelling a stocktake needs a note saying why")
    with store.write(actor, "stocktake.cancel", "stocktake"):
        session = get_stocktake(store, ref)
        if session["status"] != "open":
            raise TransitionError(
                f"stocktake {session['code']} is {session['status']};"
                " only an open session can be cancelled"
            )
        store.conn.execute(
            "UPDATE stocktake_sessions SET status = 'cancelled',"
            " notes = ? WHERE id = ?",
            (note.strip(), session["id"]),
        )
    return get_stocktake(store, int(session["id"]))


def receiving_summary(store: Store, *, on: str | date | None = None) -> dict[str, Any]:
    when = parse_date(on, "report date") if on else date.today()
    deliveries = list_deliveries(store)
    lots = list_lots(store, on=when)
    return {
        "deliveries": len(deliveries),
        "draft_deliveries": sum(1 for d in deliveries if d["status"] == "draft"),
        "received_deliveries": sum(1 for d in deliveries if d["status"] == "received"),
        "received_cost_cents": sum(
            int(d["total_cost_cents"]) for d in deliveries if d["status"] == "received"
        ),
        "damaged_grams": sum(int(d["damaged_grams"]) for d in deliveries),
        "lots": len(lots),
        "lots_expiring": sum(1 for lot in lots if lot["state"] == "expiring"),
        "lots_expired": sum(1 for lot in lots if lot["state"] == "expired"),
        "expired_value_cents": sum(
            int(lot["remaining_value_cents"])
            for lot in lots
            if lot["state"] == "expired"
        ),
        "open_stocktake": next(
            (s["code"] for s in list_stocktakes(store, status="open")), None
        ),
    }


def reorder_with_lots(
    store: Store, *, on: str | date | None = None
) -> list[dict[str, Any]]:
    """Reorder report annotated with stock about to expire.

    Grams in expired lots are not usable stock however the ledger
    counts them, so the usable figure and the shortfall against the
    reorder level are reported alongside the plain suggestion.
    """
    when = parse_date(on, "report date") if on else date.today()
    report = []
    for row in materials.reorder_report(store):
        lots = list_lots(store, material_ref=str(row["id"]), on=when)
        expired = sum(
            int(lot["remaining_grams"]) for lot in lots if lot["state"] == "expired"
        )
        expiring = sum(
            int(lot["remaining_grams"]) for lot in lots if lot["state"] == "expiring"
        )
        usable = max(int(row["stock_grams"]) - expired, 0)
        report.append(
            {
                **row,
                "expired_lot_grams": expired,
                "expiring_lot_grams": expiring,
                "usable_grams": usable,
                "usable_shortfall_grams": max(int(row["reorder_grams"]) - usable, 0),
            }
        )
    return report
