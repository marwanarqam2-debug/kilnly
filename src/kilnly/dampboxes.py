"""Damp boxes and drying cabinets: controlled slow drying.

More ware is lost to uneven drying than to the kiln. A damp box --
a lidded box with a plaster base kept wet -- holds thrown work at
leather-hard for days so handles can be attached, rims equalise
with bases, and thick sculpture dries without cracking. A drying
cabinet does the same at shelf scale. This module tracks the
boxes, what is inside them, and whether the air inside is doing
what the potter thinks it is:

- Each box has a kind, a slot capacity and a target relative
  humidity band. Readings (RH and temperature, in exact tenths)
  are judged against the band: below it the box is drying out
  and wants watering, above it ware sits wet and mould moves in.
- Placements put a piece in a box for a stated purpose -- slow
  drying, holding at leather-hard, or equalising moisture before
  trimming -- each with its own sensible limit in days. Only
  unfired ware (thrown, trimmed, drying) belongs in a damp box;
  a piece sits in one box at a time and a full box refuses more.
- Overdue placements are reported, not silently kept: work
  forgotten in a damp box goes mouldy or slumps, and a piece that
  has moved on to bisque while its placement is still open is a
  stale record the report calls out.
- Care events log watering the plaster, venting, and cleaning.
  A box whose recent readings stay above ninety percent RH is
  flagged a mould risk until a reading brings it back down;
  retiring a box with ware still inside is refused.
- Removal records the outcome -- ready to trim, ready for bisque,
  returned to the shelf, or cracked -- so the studio can see
  whether slow drying is actually saving ware.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Any

from . import pieces
from .errors import (
    ConflictError,
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .store import Store, lookup_code_or_id, rows_by_id
from .values import (
    now_iso,
    parse_date,
    parse_tenths,
    require_choice,
    require_code,
    require_range,
    require_text,
)

KINDS = ("damp_box", "drying_cabinet", "ware_cart")
STATUSES = ("active", "retired")
PURPOSES = ("slow_dry", "hold_leather", "equalise")
PURPOSE_LIMIT_DAYS = {"slow_dry": 21, "hold_leather": 14, "equalise": 7}
OUTCOMES = ("ready_to_trim", "ready_for_bisque", "returned", "cracked")
CARE_ACTIONS = ("water", "vent", "clean", "replaster")
UNFIRED_STATUSES = ("thrown", "trimmed", "drying")
MOULD_RH_TENTHS = 900


def humidity_verdict(rh_tenths: int, low_tenths: int, high_tenths: int) -> str:
    if rh_tenths < low_tenths:
        return "too_dry"
    if rh_tenths > high_tenths:
        return "too_wet"
    return "in_band"


def _decorate_placement(
    row: dict[str, Any],
    piece: dict[str, Any] | None,
    box: dict[str, Any] | None,
) -> dict[str, Any]:
    if piece is None:
        raise NotFoundError(f"piece not found: {row['piece_id']}")
    return {
        **row,
        "piece_code": piece["code"],
        "piece_status": piece["status"],
        "box_code": box["code"] if box else None,
        "limit_days": PURPOSE_LIMIT_DAYS[str(row["purpose"])],
    }


def _decorate_placements(
    store: Store, rows: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Decorate placements with batched piece/box lookups."""
    piece_rows = rows_by_id(store, "pieces", [int(row["piece_id"]) for row in rows])
    box_rows = rows_by_id(store, "damp_boxes", [int(row["box_id"]) for row in rows])
    return [
        _decorate_placement(
            row,
            piece_rows.get(int(row["piece_id"])),
            box_rows.get(int(row["box_id"])),
        )
        for row in rows
    ]


def _open_placements_by_box(
    store: Store, ids: list[int]
) -> dict[int, list[dict[str, Any]]]:
    """Open placements for many boxes in one query, grouped and decorated."""
    grouped: dict[int, list[dict[str, Any]]] = {key: [] for key in ids}
    if not ids:
        return grouped
    marks = ", ".join("?" for _ in ids)
    rows = store.all(
        "SELECT * FROM damp_placements"  # noqa: S608
        f" WHERE box_id IN ({marks}) AND removed_on IS NULL"
        " ORDER BY box_id, placed_on, id",
        tuple(ids),
    )
    for placement in _decorate_placements(store, rows):
        grouped[int(placement["box_id"])].append(placement)
    return grouped


def _open_placements(store: Store, box_id: int) -> list[dict[str, Any]]:
    return _open_placements_by_box(store, [box_id]).get(box_id, [])


def _recent_readings_by_box(
    store: Store, ids: list[int]
) -> dict[int, list[dict[str, Any]]]:
    """Latest five readings per box in one windowed query, grouped."""
    grouped: dict[int, list[dict[str, Any]]] = {key: [] for key in ids}
    if not ids:
        return grouped
    marks = ", ".join("?" for _ in ids)
    rows = store.all(
        "SELECT * FROM ("  # noqa: S608
        " SELECT *, ROW_NUMBER() OVER ("
        "  PARTITION BY box_id ORDER BY taken_on DESC, id DESC"
        " ) AS _rn FROM damp_readings"
        f" WHERE box_id IN ({marks})"
        ") WHERE _rn <= 5 ORDER BY box_id, taken_on DESC, id DESC",
        tuple(ids),
    )
    for row in rows:
        clean = {k: v for k, v in row.items() if k != "_rn"}
        grouped[int(clean["box_id"])].append(clean)
    return grouped


def _last_care_by_box(store: Store, ids: list[int]) -> dict[int, dict[str, Any]]:
    """Latest care event for many boxes in one query."""
    if not ids:
        return {}
    marks = ", ".join("?" for _ in ids)
    rows = store.all(
        "SELECT * FROM damp_events WHERE id IN ("  # noqa: S608
        " SELECT MAX(id) FROM damp_events"
        f" WHERE box_id IN ({marks}) GROUP BY box_id)",
        tuple(ids),
    )
    return {int(row["box_id"]): row for row in rows}


def _decorate(
    row: dict[str, Any],
    placements: list[dict[str, Any]],
    readings: list[dict[str, Any]],
    last_care: dict[str, Any] | None,
) -> dict[str, Any]:
    latest = readings[0] if readings else None
    mould_risk = bool(
        readings
        and len(readings) >= 3
        and all(int(r["rh_tenths"]) > MOULD_RH_TENTHS for r in readings[:3])
    ) or bool(latest and int(latest["rh_tenths"]) > 950)
    return {
        **row,
        "placements": placements,
        "occupancy": len(placements),
        "free_slots": int(row["capacity_slots"]) - len(placements),
        "latest_rh_tenths": int(latest["rh_tenths"]) if latest else None,
        "latest_verdict": latest["verdict"] if latest else None,
        "mould_risk": mould_risk,
        "last_care": last_care,
    }


def get_box(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "damp_boxes", ref)
    if row is None:
        raise NotFoundError(f"damp box not found: {ref}")
    row_id = int(row["id"])
    return _decorate(
        row,
        _open_placements_by_box(store, [row_id]).get(row_id, []),
        _recent_readings_by_box(store, [row_id]).get(row_id, []),
        _last_care_by_box(store, [row_id]).get(row_id),
    )


def add_box(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str = "damp_box",
    capacity_slots: int = 12,
    rh_low: str | float = 75,
    rh_high: str | float = 90,
    location: str = "",
) -> dict[str, Any]:
    code = require_code(code, "damp box code")
    name = require_text(name, "box name")
    kind = require_choice(kind, KINDS, "box kind")
    capacity_slots = require_range(int(capacity_slots), 1, 500, "capacity slots")
    low = require_range(parse_tenths(rh_low, "RH low"), 100, 1000, "RH low")
    high = require_range(parse_tenths(rh_high, "RH high"), 100, 1000, "RH high")
    if low >= high:
        raise ValidationError("humidity band must have room in it: low < high")
    try:
        with store.write(actor, "dampbox.add", "damp_box", detail={"code": code}):
            cursor = store.conn.execute(
                "INSERT INTO damp_boxes (code, name, kind, capacity_slots,"
                " rh_low_tenths, rh_high_tenths, location, status, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, 'active', ?)",
                (
                    code,
                    name,
                    kind,
                    capacity_slots,
                    low,
                    high,
                    location.strip(),
                    now_iso(),
                ),
            )
            box_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"damp box code already exists: {code}"
        ) from exc
    return get_box(store, box_id)


def list_boxes(store: Store, *, status: str = "") -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, STATUSES, "box status"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM damp_boxes{where} ORDER BY code",  # noqa: S608
        tuple(params),
    )
    ids = [int(row["id"]) for row in rows]
    placements = _open_placements_by_box(store, ids)
    readings = _recent_readings_by_box(store, ids)
    last_care = _last_care_by_box(store, ids)
    return [
        _decorate(
            row,
            placements.get(int(row["id"]), []),
            readings.get(int(row["id"]), []),
            last_care.get(int(row["id"])),
        )
        for row in rows
    ]


def retire_box(store: Store, actor: str, ref: str | int) -> dict[str, Any]:
    with store.write(actor, "dampbox.retire", "damp_box"):
        box = get_box(store, ref)
        if box["status"] != "active":
            raise TransitionError(f"damp box {box['code']} is already retired")
        if box["occupancy"] > 0:
            raise ConflictError(
                f"damp box {box['code']} still holds {box['occupancy']}"
                " piece(s); empty it before retiring"
            )
        store.conn.execute(
            "UPDATE damp_boxes SET status = 'retired' WHERE id = ?",
            (box["id"],),
        )
    return get_box(store, ref)


def place_piece(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    piece_ref: str | int,
    purpose: str = "slow_dry",
    on: str | date | None = None,
) -> dict[str, Any]:
    purpose = require_choice(purpose, PURPOSES, "placement purpose")
    when = parse_date(on, "placed date") if on else date.today()
    with store.write(actor, "dampbox.place", "damp_box"):
        box = get_box(store, ref)
        if box["status"] != "active":
            raise TransitionError(f"damp box {box['code']} is retired")
        if box["free_slots"] <= 0:
            raise ConflictError(
                f"damp box {box['code']} is full" f" ({box['capacity_slots']} slots)"
            )
        piece = pieces.get_piece(store, piece_ref)
        if piece["status"] not in UNFIRED_STATUSES:
            raise TransitionError(
                f"piece {piece['code']} is {piece['status']};"
                " damp boxes are for unfired ware"
            )
        existing = store.one(
            "SELECT id FROM damp_placements WHERE piece_id = ?"
            " AND removed_on IS NULL",
            (piece["id"],),
        )
        if existing is not None:
            raise ConflictError(f"piece {piece['code']} is already in a damp box")
        store.conn.execute(
            "INSERT INTO damp_placements (box_id, piece_id, purpose,"
            " placed_on, removed_on, outcome, created_at)"
            " VALUES (?, ?, ?, ?, NULL, '', ?)",
            (box["id"], piece["id"], purpose, when.isoformat(), now_iso()),
        )
    return get_box(store, ref)


def remove_piece(
    store: Store,
    actor: str,
    *,
    piece_ref: str | int,
    outcome: str = "returned",
    on: str | date | None = None,
) -> dict[str, Any]:
    outcome = require_choice(outcome, OUTCOMES, "removal outcome")
    when = parse_date(on, "removed date") if on else date.today()
    with store.write(actor, "dampbox.remove", "damp_box"):
        piece = pieces.get_piece(store, piece_ref)
        row = store.one(
            "SELECT * FROM damp_placements WHERE piece_id = ?"
            " AND removed_on IS NULL",
            (piece["id"],),
        )
        if row is None:
            raise NotFoundError(f"piece {piece['code']} is not in a damp box")
        if when < parse_date(str(row["placed_on"]), "placed date"):
            raise ValidationError("a piece cannot leave before it arrived")
        store.conn.execute(
            "UPDATE damp_placements SET removed_on = ?, outcome = ?" " WHERE id = ?",
            (when.isoformat(), outcome, row["id"]),
        )
        placement_id = int(row["id"])
    stored = store.one("SELECT * FROM damp_placements WHERE id = ?", (placement_id,))
    if stored is None:
        raise NotFoundError("placement vanished")
    result = _decorate_placements(store, [stored])[0]
    result["days_inside"] = (
        parse_date(str(stored["removed_on"]), "removed date")
        - parse_date(str(stored["placed_on"]), "placed date")
    ).days
    return result


def record_reading(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    rh: str | float,
    temp_c: str | float = 20,
    on: str | date | None = None,
) -> dict[str, Any]:
    rh_tenths = require_range(parse_tenths(rh, "relative humidity"), 0, 1000, "RH")
    temp_tenths = require_range(
        parse_tenths(temp_c, "temperature"), -100, 600, "temperature"
    )
    when = parse_date(on, "reading date") if on else date.today()
    with store.write(actor, "dampbox.reading", "damp_box"):
        box = get_box(store, ref)
        if box["status"] != "active":
            raise TransitionError(f"damp box {box['code']} is retired")
        verdict = humidity_verdict(
            rh_tenths, int(box["rh_low_tenths"]), int(box["rh_high_tenths"])
        )
        cursor = store.conn.execute(
            "INSERT INTO damp_readings (box_id, rh_tenths, temp_tenths,"
            " verdict, taken_on, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (box["id"], rh_tenths, temp_tenths, verdict, when.isoformat(), now_iso()),
        )
        reading_id = int(cursor.lastrowid or 0)
    row = store.one("SELECT * FROM damp_readings WHERE id = ?", (reading_id,))
    if row is None:
        raise NotFoundError("reading vanished")
    return {**row, "box_code": box["code"]}


def record_care(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    action: str,
    note: str = "",
    on: str | date | None = None,
) -> dict[str, Any]:
    action = require_choice(action, CARE_ACTIONS, "care action")
    when = parse_date(on, "care date") if on else date.today()
    with store.write(actor, "dampbox.care", "damp_box"):
        box = get_box(store, ref)
        if box["status"] != "active":
            raise TransitionError(f"damp box {box['code']} is retired")
        cursor = store.conn.execute(
            "INSERT INTO damp_events (box_id, action, note, done_on, created_at)"
            " VALUES (?, ?, ?, ?, ?)",
            (box["id"], action, note.strip(), when.isoformat(), now_iso()),
        )
        event_id = int(cursor.lastrowid or 0)
    row = store.one("SELECT * FROM damp_events WHERE id = ?", (event_id,))
    if row is None:
        raise NotFoundError("care event vanished")
    return {**row, "box_code": box["code"]}


def overdue_report(store: Store, *, on: str | date | None = None) -> dict[str, Any]:
    when = parse_date(on, "report date") if on else date.today()
    rows = store.all(
        "SELECT * FROM damp_placements WHERE removed_on IS NULL"
        " ORDER BY placed_on, id"
    )
    overdue: list[dict[str, Any]] = []
    stale: list[dict[str, Any]] = []
    for row, placement in zip(rows, _decorate_placements(store, rows), strict=True):
        days = (when - parse_date(str(row["placed_on"]), "placed date")).days
        entry = {**placement, "days_inside": days}
        if days > int(placement["limit_days"]):
            overdue.append(entry)
        if placement["piece_status"] not in UNFIRED_STATUSES:
            stale.append(entry)
    return {
        "on": when.isoformat(),
        "open_placements": len(rows),
        "overdue": overdue,
        "stale": stale,
    }


def dampbox_summary(store: Store) -> dict[str, Any]:
    boxes = list_boxes(store)
    active = [b for b in boxes if b["status"] == "active"]
    outcomes = store.all(
        "SELECT outcome, COUNT(*) AS n FROM damp_placements"
        " WHERE removed_on IS NOT NULL GROUP BY outcome"
    )
    by_outcome = {str(r["outcome"]): int(r["n"]) for r in outcomes}
    removed = sum(by_outcome.values())
    cracked = by_outcome.get("cracked", 0)
    return {
        "boxes": len(boxes),
        "active_boxes": len(active),
        "occupancy": sum(int(b["occupancy"]) for b in active),
        "capacity": sum(int(b["capacity_slots"]) for b in active),
        "mould_risk_boxes": [str(b["code"]) for b in active if b["mould_risk"]],
        "too_dry_boxes": [
            str(b["code"]) for b in active if b["latest_verdict"] == "too_dry"
        ],
        "by_outcome": by_outcome,
        "cracked_rate_tenths": round(1000 * cracked / removed) if removed else 0,
    }
