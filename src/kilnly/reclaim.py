"""Reclaim clay: trimmings, failed greenware and slop, recycled.

Every studio throws clay away twice: once as trimmings and collapsed
pots, and again as money when it buys fresh bags to replace them.
Reclaim is the loop that stops the second loss. A batch collects
scrap of one clay body only — mixing bodies with different shrinkage
and cone ranges makes ware that cracks and bloats unpredictably — then
slakes down to slip, dries back on plaster to wedging moisture, and
returns to the shelf as usable clay.

Moisture is the number that decides readiness. Wet clay is workable
around 20-24% water by weight; slaked reclaim starts near 45% and
must lose the difference. The batch tracks measured moisture in exact
tenths of a percent, computes the dry solids and the water still to
remove, and refuses to be marked ready outside a tight band around
its target, so nobody wedges soup or bricks. Contributions of failed
pieces move those pieces to ``reclaimed`` in the same transaction, and
drawing clay from a ready batch records who took it and what the
studio saved against buying the body fresh.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Any

from . import clays, members, pieces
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
    lookup_code_or_id,
    rows_by_id,
)
from .values import (
    now_iso,
    parse_date,
    parse_tenths,
    require_choice,
    require_code,
    require_range,
)

SOURCES = ("trimmings", "failed_pieces", "slop", "mixed")
STATUSES = (
    "collecting",
    "slaking",
    "drying",
    "wedging",
    "ready",
    "used_up",
    "discarded",
)
TERMINAL = ("used_up", "discarded")
# Moisture band, in tenths of a percent, a batch must sit inside to be
# called ready: tight enough to wedge, loose enough to measure.
READY_BAND_TENTHS = 15
# Plaster drying removes roughly this much moisture per day.
DRYING_TENTHS_PER_DAY = 8
# A batch sitting in one stage longer than this wants attention.
STALE_DAYS = {"collecting": 30, "slaking": 14, "drying": 21, "wedging": 7}

_TRANSITIONS: dict[str, tuple[tuple[str, ...], str]] = {
    "slake": (("collecting",), "slaking"),
    "dry": (("slaking",), "drying"),
    "wedge": (("drying",), "wedging"),
    "ready": (("wedging",), "ready"),
    "discard": (("collecting", "slaking", "drying", "wedging", "ready"), "discarded"),
}


def dry_solids_grams(wet_grams: int, moisture_tenths: int) -> int:
    """Grams of actual clay in a wet batch at the given moisture."""
    return wet_grams * (1000 - moisture_tenths) // 1000


def water_to_remove_grams(
    wet_grams: int, moisture_tenths: int, target_tenths: int
) -> int:
    """Water that must leave for the batch to reach target moisture.

    Solids stay constant while water leaves, so the finished weight
    is solids / (1 - target); the difference from today's weight is
    the water to remove. Negative means the batch is too dry and
    needs water added (or longer slaking).
    """
    solids = dry_solids_grams(wet_grams, moisture_tenths)
    finished = solids * 1000 // (1000 - target_tenths)
    return wet_grams - finished


def add_batch(
    store: Store,
    actor: str,
    *,
    code: str,
    clay_ref: str,
    source: str = "mixed",
    target_moisture: float = 22.0,
    on: str | date | None = None,
) -> dict[str, Any]:
    code = require_code(code, "reclaim batch code")
    source = require_choice(source, SOURCES, "reclaim source")
    target_tenths = parse_tenths(target_moisture, "target moisture")
    require_range(target_tenths, 150, 300, "target moisture (tenths of a percent)")
    when = parse_date(on, "batch start date") if on else date.today()
    try:
        with store.write(actor, "reclaim.add", "reclaim_batch", detail={"code": code}):
            clay = clays.get_clay(store, clay_ref)
            if clay["status"] != "active":
                raise TransitionError(
                    f"clay {clay['code']} is discontinued; reclaiming it"
                    " would strand the batch with no matching body"
                )
            cursor = store.conn.execute(
                "INSERT INTO reclaim_batches (code, clay_id, source, status,"
                " target_moisture_tenths, started_on, stage_since, created_at)"
                " VALUES (?, ?, ?, 'collecting', ?, ?, ?, ?)",
                (
                    code,
                    clay["id"],
                    source,
                    target_tenths,
                    when.isoformat(),
                    when.isoformat(),
                    now_iso(),
                ),
            )
            batch_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"reclaim batch code already exists: {code}"
        ) from exc
    return get_batch(store, batch_id)


def _decorate_rows(store: Store, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Decorate batch rows, batch-fetching clays and gram totals."""
    ids = [int(row["id"]) for row in rows]
    clay_rows = rows_by_id(store, "clays", [int(row["clay_id"]) for row in rows])
    contributions = aggregates_by_parent(
        store,
        "reclaim_contributions",
        "batch_id",
        {"grams": "COALESCE(SUM(grams), 0)"},
        ids,
        allowed_columns=frozenset({"batch_id"}),
    )
    uses = aggregates_by_parent(
        store,
        "reclaim_uses",
        "batch_id",
        {"grams": "COALESCE(SUM(grams), 0)"},
        ids,
        allowed_columns=frozenset({"batch_id"}),
    )
    decorated = []
    for row in rows:
        clay = clay_rows[int(row["clay_id"])]
        contributed = int((contributions.get(int(row["id"])) or {}).get("grams") or 0)
        used = int((uses.get(int(row["id"])) or {}).get("grams") or 0)
        wet = int(row["wet_grams"]) if row["wet_grams"] is not None else contributed
        moisture = row["moisture_tenths"]
        target = int(row["target_moisture_tenths"])
        result: dict[str, Any] = {
            **row,
            "clay_code": clay["code"],
            "contributed_grams": contributed,
            "used_grams": used,
            "remaining_grams": max(wet - used, 0),
            "wet_grams": wet,
            "saved_cents": used * int(clay["price_cents_per_kg"]) // 1000,
        }
        if moisture is not None:
            moisture = int(moisture)
            result["dry_solids_grams"] = dry_solids_grams(wet, moisture)
            result["water_to_remove_grams"] = water_to_remove_grams(
                wet, moisture, target
            )
            excess = moisture - target
            result["estimated_drying_days"] = (
                (excess + DRYING_TENTHS_PER_DAY - 1) // DRYING_TENTHS_PER_DAY
                if excess > READY_BAND_TENTHS
                else 0
            )
            result["within_ready_band"] = abs(excess) <= READY_BAND_TENTHS
        else:
            result["dry_solids_grams"] = None
            result["water_to_remove_grams"] = None
            result["estimated_drying_days"] = None
            result["within_ready_band"] = False
        decorated.append(result)
    return decorated


def get_batch(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "reclaim_batches", ref)
    if row is None:
        raise NotFoundError(f"reclaim batch not found: {ref}")
    return _decorate_rows(store, [row])[0]


def list_batches(
    store: Store, *, status: str = "", clay_ref: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, STATUSES, "reclaim status"))
    if clay_ref:
        clauses.append("clay_id = ?")
        params.append(int(clays.get_clay(store, clay_ref)["id"]))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM reclaim_batches{where} ORDER BY started_on, code",  # noqa: S608
        tuple(params),
    )
    return _decorate_rows(store, rows)


def contribute(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    grams: int = 0,
    piece_ref: str = "",
    note: str = "",
    on: str | date | None = None,
) -> dict[str, Any]:
    """Add scrap to a collecting batch, optionally a failed piece.

    A contributed piece must be the same clay body and still green
    (thrown, trimmed or drying — bisque ware does not slake); it is
    moved to ``reclaimed`` in the same transaction so the piece
    register and the bucket agree.
    """
    when = parse_date(on, "contribution date") if on else date.today()
    with store.write(actor, "reclaim.contribute", "reclaim_batch"):
        batch = get_batch(store, ref)
        if batch["status"] not in ("collecting", "slaking"):
            raise TransitionError(
                f"batch {batch['code']} is {batch['status']}; scrap can"
                " only join while collecting or slaking"
            )
        piece_id: int | None = None
        if piece_ref:
            piece = pieces.get_piece(store, piece_ref)
            if int(piece["clay_id"]) != int(batch["clay_id"]):
                raise ConflictError(
                    f"piece {piece['code']} is {piece['clay_code']}, batch"
                    f" {batch['code']} is {batch['clay_code']}; mixing"
                    " bodies ruins the reclaim"
                )
            if piece["status"] not in ("thrown", "trimmed", "drying"):
                raise TransitionError(
                    f"piece {piece['code']} is {piece['status']}; only"
                    " greenware slakes back into reclaim"
                )
            if grams <= 0:
                grams = int(piece["weight_grams"])
            piece_id = int(piece["id"])
            pieces.advance(
                store,
                actor,
                piece_id,
                "reclaim",
                on=when,
                note=f"into reclaim batch {batch['code']}",
            )
        if grams <= 0:
            raise ValidationError("contribution grams must be positive")
        store.conn.execute(
            "INSERT INTO reclaim_contributions"
            " (batch_id, piece_id, grams, note, on_date, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (batch["id"], piece_id, grams, note.strip(), when.isoformat(), now_iso()),
        )
    return get_batch(store, int(batch["id"]))


def record_moisture(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    moisture: float,
    wet_grams: int = 0,
    on: str | date | None = None,
) -> dict[str, Any]:
    """Record a measured moisture (and optionally a fresh weighing)."""
    tenths = parse_tenths(moisture, "moisture")
    require_range(tenths, 50, 700, "moisture (tenths of a percent)")
    if wet_grams < 0:
        raise ValidationError("wet grams must not be negative")
    when = parse_date(on, "measurement date") if on else date.today()
    with store.write(actor, "reclaim.moisture", "reclaim_batch"):
        batch = get_batch(store, ref)
        if batch["status"] in TERMINAL or batch["status"] == "collecting":
            raise TransitionError(
                f"batch {batch['code']} is {batch['status']}; moisture"
                " is measured once slaking starts"
            )
        if wet_grams:
            store.conn.execute(
                "UPDATE reclaim_batches SET moisture_tenths = ?,"
                " wet_grams = ?, moisture_on = ? WHERE id = ?",
                (tenths, wet_grams, when.isoformat(), batch["id"]),
            )
        else:
            store.conn.execute(
                "UPDATE reclaim_batches SET moisture_tenths = ?,"
                " moisture_on = ? WHERE id = ?",
                (tenths, when.isoformat(), batch["id"]),
            )
    return get_batch(store, int(batch["id"]))


def advance_batch(
    store: Store,
    actor: str,
    ref: str | int,
    action: str,
    *,
    on: str | date | None = None,
    note: str = "",
) -> dict[str, Any]:
    """Move a batch slaking -> drying -> wedging -> ready (or discard)."""
    if action not in _TRANSITIONS:
        raise TransitionError(f"unknown reclaim action: {action}")
    allowed_from, target = _TRANSITIONS[action]
    when = parse_date(on, "action date") if on else date.today()
    with store.write(actor, f"reclaim.{action}", "reclaim_batch"):
        batch = get_batch(store, ref)
        if batch["status"] not in allowed_from:
            raise TransitionError(
                f"cannot {action} a batch that is {batch['status']}"
                f" (needs {' or '.join(allowed_from)})"
            )
        if action == "slake" and int(batch["contributed_grams"]) <= 0:
            raise TransitionError(
                f"batch {batch['code']} is empty; add scrap before slaking"
            )
        if action == "wedge":
            moisture = batch["moisture_tenths"]
            if moisture is None:
                raise TransitionError("record a moisture measurement before wedging")
            if int(moisture) > int(batch["target_moisture_tenths"]) + 50:
                raise TransitionError(
                    f"batch is still at {int(moisture) / 10:.1f}% moisture;"
                    " too wet to wedge, keep drying"
                )
        if action == "ready":
            if batch["moisture_tenths"] is None:
                raise TransitionError(
                    "record a moisture measurement before marking ready"
                )
            if not batch["within_ready_band"]:
                raise TransitionError(
                    f"moisture {int(batch['moisture_tenths']) / 10:.1f}% is"
                    f" outside the ready band around"
                    f" {int(batch['target_moisture_tenths']) / 10:.1f}%"
                    f" ({batch['water_to_remove_grams']}g of water to"
                    " remove; negative means add water)"
                )
        if action == "discard" and not note.strip():
            raise ValidationError("discarding a batch needs a note saying why")
        updates: dict[str, Any] = {
            "status": target,
            "stage_since": when.isoformat(),
        }
        if action == "ready":
            updates["ready_on"] = when.isoformat()
        if action == "discard":
            updates["discard_note"] = note.strip()
        assignments = ", ".join(f"{column} = ?" for column in updates)
        store.conn.execute(
            f"UPDATE reclaim_batches SET {assignments} WHERE id = ?",  # noqa: S608
            (*updates.values(), batch["id"]),
        )
    return get_batch(store, int(batch["id"]))


def use_batch(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    member_ref: str,
    grams: int,
    purpose: str = "",
    on: str | date | None = None,
) -> dict[str, Any]:
    """Draw ready reclaim for a member; empties the batch to used_up."""
    if grams <= 0:
        raise ValidationError("grams drawn must be positive")
    when = parse_date(on, "use date") if on else date.today()
    with store.write(actor, "reclaim.use", "reclaim_batch"):
        batch = get_batch(store, ref)
        if batch["status"] != "ready":
            raise TransitionError(
                f"batch {batch['code']} is {batch['status']}; only ready"
                " reclaim can be drawn"
            )
        member = members.require_active(store, member_ref)
        if grams > int(batch["remaining_grams"]):
            raise ConflictError(
                f"batch {batch['code']} has {batch['remaining_grams']}g"
                f" left; cannot draw {grams}g"
            )
        store.conn.execute(
            "INSERT INTO reclaim_uses"
            " (batch_id, member_id, grams, purpose, on_date, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (
                batch["id"],
                member["id"],
                grams,
                purpose.strip(),
                when.isoformat(),
                now_iso(),
            ),
        )
        if grams == int(batch["remaining_grams"]):
            store.conn.execute(
                "UPDATE reclaim_batches SET status = 'used_up',"
                " stage_since = ? WHERE id = ?",
                (when.isoformat(), batch["id"]),
            )
    result = get_batch(store, int(batch["id"]))
    clay = clays.get_clay(store, int(result["clay_id"]))
    result["drawn_grams"] = grams
    result["drawn_saved_cents"] = grams * int(clay["price_cents_per_kg"]) // 1000
    return result


def contributions(store: Store, ref: str | int) -> list[dict[str, Any]]:
    batch = get_batch(store, ref)
    rows = store.all(
        "SELECT c.*, p.code AS piece_code FROM reclaim_contributions c"
        " LEFT JOIN pieces p ON p.id = c.piece_id"
        " WHERE c.batch_id = ? ORDER BY c.on_date, c.id",
        (batch["id"],),
    )
    return rows


def stale_batches(
    store: Store, *, on: str | date | None = None
) -> list[dict[str, Any]]:
    """Live batches stuck in one stage past its stale threshold."""
    when = parse_date(on, "report date") if on else date.today()
    report = []
    for batch in list_batches(store):
        threshold = STALE_DAYS.get(str(batch["status"]))
        if threshold is None:
            continue
        days = (when - parse_date(str(batch["stage_since"]))).days
        if days > threshold:
            report.append(
                {
                    **batch,
                    "days_in_stage": days,
                    "stale_after_days": threshold,
                }
            )
    return report


def reclaim_summary(store: Store) -> dict[str, Any]:
    """Batches, grams and money saved, by status and clay body."""
    by_status: dict[str, dict[str, int]] = {}
    by_clay: dict[str, dict[str, int]] = {}
    total_saved = 0
    total_recovered = 0
    for batch in list_batches(store):
        bucket = by_status.setdefault(
            str(batch["status"]),
            {"batches": 0, "contributed_grams": 0, "remaining_grams": 0},
        )
        bucket["batches"] += 1
        bucket["contributed_grams"] += int(batch["contributed_grams"])
        bucket["remaining_grams"] += int(batch["remaining_grams"])
        clay_bucket = by_clay.setdefault(
            str(batch["clay_code"]),
            {"batches": 0, "used_grams": 0, "saved_cents": 0},
        )
        clay_bucket["batches"] += 1
        clay_bucket["used_grams"] += int(batch["used_grams"])
        clay_bucket["saved_cents"] += int(batch["saved_cents"])
        total_saved += int(batch["saved_cents"])
        total_recovered += int(batch["used_grams"])
    ready_grams = sum(
        int(batch["remaining_grams"]) for batch in list_batches(store, status="ready")
    )
    return {
        "by_status": by_status,
        "by_clay": by_clay,
        "ready_grams": ready_grams,
        "recovered_grams": total_recovered,
        "saved_cents": total_saved,
        "stale": len(stale_batches(store)),
    }


def blend_check(store: Store, ref_a: str | int, ref_b: str | int) -> dict[str, Any]:
    """Would two batches blend into workable clay?

    Same body only, both measured: the blended moisture is the
    weight-weighted mean, which is how a too-wet and a too-dry batch
    rescue each other instead of one being discarded.
    """
    first = get_batch(store, ref_a)
    second = get_batch(store, ref_b)
    if int(first["clay_id"]) != int(second["clay_id"]):
        raise ConflictError(
            f"{first['code']} is {first['clay_code']} and {second['code']}"
            f" is {second['clay_code']}; different bodies do not blend"
        )
    for batch in (first, second):
        if batch["moisture_tenths"] is None:
            raise TransitionError(
                f"batch {batch['code']} has no moisture measurement yet"
            )
        if batch["status"] in TERMINAL:
            raise TransitionError(f"batch {batch['code']} is {batch['status']}")
    wet_a, wet_b = int(first["wet_grams"]), int(second["wet_grams"])
    total = wet_a + wet_b
    if total <= 0:
        raise ValidationError("both batches are empty; nothing to blend")
    blended = (
        wet_a * int(first["moisture_tenths"]) + wet_b * int(second["moisture_tenths"])
    ) // total
    target = int(first["target_moisture_tenths"])
    return {
        "batch_a": first["code"],
        "batch_b": second["code"],
        "clay_code": first["clay_code"],
        "total_grams": total,
        "blended_moisture_tenths": blended,
        "target_moisture_tenths": target,
        "within_ready_band": abs(blended - target) <= READY_BAND_TENTHS,
        "water_to_remove_grams": water_to_remove_grams(total, blended, target),
    }
