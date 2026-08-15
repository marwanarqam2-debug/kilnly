"""Clay body blends: house bodies mixed from bought clays.

Studios rarely throw exactly what the supplier bags. A house body
is a blend -- stoneware for strength, porcelain for whiteness, a
little grogged sculpture clay for tooth -- and the blend, not any
single bag, is what the ware is actually made of. This module
keeps the recipe and the production batches honest:

- A blend recipe is two to four active clay bodies in exact
  tenths of a percent summing to 100.0% before activation, like a
  glaze recipe. Drafts are editable; active recipes are immutable
  (retire and draft a successor), so a batch mixed last spring
  still points at the proportions it was mixed from.
- Computed properties are weighted by share: shrinkage,
  absorption, grog and price per kilogram. The firing range is
  the *intersection* of the component ranges -- a blend matures
  only where every component matures -- and a recipe whose
  components share no cone can never activate, however good it
  looks on paper.
- Production batches record the exact gram split of each
  component for the batch weight (largest-remainder, summing to
  the gram) and the batch cost at component prices. Mixed clay
  must age: a batch is planned, then mixed, then ready only after
  the blend's aging days have passed, because freshly mixed clay
  is short and tears on the wheel.
- Draws take clay out of a ready batch for a member, never more
  than remains; a batch drawn to zero is used up. The remaining
  weight, the draw history and the cost of what was taken are
  always answerable, so the clay shelf reconciles with the books.
- Planning helpers answer the questions a blend is mixed for:
  the wet size to throw for a fired target under the blend's
  shrinkage, whether the fired body is vitrified enough for food
  ware, and a comparison of two blends property by property.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from typing import Any

from . import clays, members
from .blends import gram_split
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
from .values import (
    cone_label,
    format_tenths,
    now_iso,
    parse_date,
    parse_tenths,
    require_choice,
    require_code,
    require_range,
    require_text,
)

STATUSES = ("draft", "active", "retired")
BATCH_STATUSES = ("planned", "mixed", "ready", "used_up", "discarded")
FULL_TENTHS = 1000
MIN_COMPONENTS = 2
MAX_COMPONENTS = 4
# Same vitrification line the glaze compatibility check uses.
FOOD_SAFE_ABSORPTION_TENTHS = 30


def _components_by_blend(
    store: Store, blend_ids: list[int]
) -> dict[int, list[dict[str, Any]]]:
    """Components for many blends, each in recipe order.

    grouped_rows orders by id; the recipe order _components used
    (pct_tenths DESC, clay_id) is restored per blend in memory.
    """
    grouped = grouped_rows(
        store,
        "clay_blend_components",
        "blend_id",
        blend_ids,
        frozenset({"blend_id"}),
    )
    clay_rows = rows_by_id(
        store,
        "clays",
        [
            int(component["clay_id"])
            for components in grouped.values()
            for component in components
        ],
    )
    result: dict[int, list[dict[str, Any]]] = {}
    for blend_id, components in grouped.items():
        ordered = sorted(
            components,
            key=lambda c: (-int(c["pct_tenths"]), int(c["clay_id"])),
        )
        result[blend_id] = [
            {
                **component,
                "clay_code": clay_rows[int(component["clay_id"])]["code"],
                "clay": clay_rows[int(component["clay_id"])],
            }
            for component in ordered
        ]
    return result


def _computed(components: list[dict[str, Any]]) -> dict[str, Any]:
    total = sum(int(c["pct_tenths"]) for c in components)
    if not components or total == 0:
        return {
            "recipe_tenths": total,
            "shrinkage_tenths": None,
            "absorption_tenths": None,
            "grog_tenths": None,
            "price_cents_per_kg": None,
            "cone_min": None,
            "cone_max": None,
            "cone_overlap": False,
        }

    def weighted(field: str) -> int:
        return round(
            sum(int(c["pct_tenths"]) * int(c["clay"][field]) for c in components)
            / total
        )

    min_rank = max(int(c["clay"]["cone_min_rank"]) for c in components)
    max_rank = min(int(c["clay"]["cone_max_rank"]) for c in components)
    overlap = min_rank <= max_rank
    return {
        "recipe_tenths": total,
        "shrinkage_tenths": weighted("shrinkage_tenths"),
        "absorption_tenths": weighted("absorption_tenths"),
        "grog_tenths": weighted("grog_tenths"),
        "price_cents_per_kg": weighted("price_cents_per_kg"),
        "cone_min": cone_label(min_rank) if overlap else None,
        "cone_max": cone_label(max_rank) if overlap else None,
        "cone_overlap": overlap,
    }


def _decorate(
    row: dict[str, Any],
    components: list[dict[str, Any]],
    batch_count: int,
) -> dict[str, Any]:
    return {
        **row,
        "components": [{k: v for k, v in c.items() if k != "clay"} for c in components],
        **_computed(components),
        "batch_count": batch_count,
    }


def _decorate_rows(store: Store, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not rows:
        return []
    ids = [int(row["id"]) for row in rows]
    components = _components_by_blend(store, ids)
    batches = aggregates_by_parent(
        store,
        "clay_blend_batches",
        "blend_id",
        {"n": "COUNT(*)"},
        ids,
        allowed_columns=frozenset({"blend_id"}),
    )
    return [
        _decorate(
            row,
            components[int(row["id"])],
            int((batches.get(int(row["id"])) or {}).get("n") or 0),
        )
        for row in rows
    ]


def get_blend(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "clay_blends", ref)
    if row is None:
        raise NotFoundError(f"clay blend not found: {ref}")
    return _decorate_rows(store, [row])[0]


def add_blend(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    aging_days: int = 14,
    notes: str = "",
) -> dict[str, Any]:
    code = require_code(code, "clay blend code")
    name = require_text(name, "blend name")
    aging_days = require_range(int(aging_days), 0, 365, "aging days")
    try:
        with store.write(actor, "bodyblend.add", "clay_blend", detail={"code": code}):
            cursor = store.conn.execute(
                "INSERT INTO clay_blends (code, name, aging_days, status,"
                " notes, created_at) VALUES (?, ?, ?, 'draft', ?, ?)",
                (code, name, aging_days, notes.strip(), now_iso()),
            )
            blend_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"clay blend code already exists: {code}"
        ) from exc
    return get_blend(store, blend_id)


def list_blends(store: Store, *, status: str = "") -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, STATUSES, "blend status"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM clay_blends{where} ORDER BY code",  # noqa: S608
        tuple(params),
    )
    return _decorate_rows(store, rows)


def _require_draft(blend: dict[str, Any], action: str) -> None:
    if blend["status"] != "draft":
        raise TransitionError(
            f"cannot {action} a {blend['status']} clay blend recipe;"
            " retire it and draft a successor"
        )


def add_component(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    clay_ref: str | int,
    pct: str | float,
) -> dict[str, Any]:
    pct_tenths = require_range(
        parse_tenths(pct, "component percent"), 1, 999, "component percent"
    )
    try:
        with store.write(actor, "bodyblend.add_component", "clay_blend"):
            blend = get_blend(store, ref)
            _require_draft(blend, "edit")
            if len(blend["components"]) >= MAX_COMPONENTS:
                raise ValidationError(
                    f"a house body blends at most {MAX_COMPONENTS} clays"
                )
            clay = clays.get_clay(store, clay_ref)
            if clay["status"] != "active":
                raise TransitionError(f"clay {clay['code']} is discontinued")
            if int(blend["recipe_tenths"]) + pct_tenths > FULL_TENTHS:
                raise ValidationError(
                    "recipe would exceed 100.0% (currently"
                    f" {format_tenths(int(blend['recipe_tenths']))})"
                )
            store.conn.execute(
                "INSERT INTO clay_blend_components"
                " (blend_id, clay_id, pct_tenths) VALUES (?, ?, ?)",
                (blend["id"], clay["id"], pct_tenths),
            )
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(exc, f"clay already in blend: {clay_ref}") from exc
    return get_blend(store, ref)


def remove_component(
    store: Store, actor: str, ref: str | int, *, clay_ref: str | int
) -> dict[str, Any]:
    with store.write(actor, "bodyblend.remove_component", "clay_blend"):
        blend = get_blend(store, ref)
        _require_draft(blend, "edit")
        clay = clays.get_clay(store, clay_ref)
        cursor = store.conn.execute(
            "DELETE FROM clay_blend_components" " WHERE blend_id = ? AND clay_id = ?",
            (blend["id"], clay["id"]),
        )
        if cursor.rowcount == 0:
            raise NotFoundError(f"clay {clay['code']} is not in blend {blend['code']}")
    return get_blend(store, ref)


def activate_blend(store: Store, actor: str, ref: str | int) -> dict[str, Any]:
    with store.write(actor, "bodyblend.activate", "clay_blend"):
        blend = get_blend(store, ref)
        _require_draft(blend, "activate")
        if len(blend["components"]) < MIN_COMPONENTS:
            raise TransitionError(
                f"a blend needs at least {MIN_COMPONENTS} clays;"
                " one clay is just the bag it came in"
            )
        if int(blend["recipe_tenths"]) != FULL_TENTHS:
            raise TransitionError(
                "recipe must sum to 100.0% before activation (currently"
                f" {format_tenths(int(blend['recipe_tenths']))})"
            )
        if not blend["cone_overlap"]:
            raise TransitionError(
                "components share no firing cone; the blend can never"
                " mature as one body"
            )
        store.conn.execute(
            "UPDATE clay_blends SET status = 'active' WHERE id = ?",
            (blend["id"],),
        )
    return get_blend(store, ref)


def retire_blend(store: Store, actor: str, ref: str | int) -> dict[str, Any]:
    with store.write(actor, "bodyblend.retire", "clay_blend"):
        blend = get_blend(store, ref)
        if blend["status"] == "retired":
            raise TransitionError(f"clay blend {blend['code']} is already retired")
        open_batches = store.one(
            "SELECT COUNT(*) AS n FROM clay_blend_batches"
            " WHERE blend_id = ? AND status IN ('planned', 'mixed', 'ready')",
            (blend["id"],),
        )
        if open_batches is not None and int(open_batches["n"]) > 0:
            raise ConflictError(
                f"blend {blend['code']} still has clay on the shelf;"
                " use it up or discard it before retiring"
            )
        store.conn.execute(
            "UPDATE clay_blends SET status = 'retired' WHERE id = ?",
            (blend["id"],),
        )
    return get_blend(store, ref)


def _decorate_batch(
    row: dict[str, Any],
    blend: dict[str, Any],
    components: list[dict[str, Any]],
    draws: list[dict[str, Any]],
) -> dict[str, Any]:
    shares = [int(c["pct_tenths"]) for c in components]
    grams = gram_split(shares, int(row["total_grams"]))
    split = [
        {
            "clay_code": c["clay_code"],
            "pct_tenths": int(c["pct_tenths"]),
            "grams": gram,
        }
        for c, gram in zip(components, grams, strict=True)
    ]
    drawn = sum(int(d["grams"]) for d in draws)
    ready_on = None
    if row["mixed_on"]:
        ready_on = (
            parse_date(str(row["mixed_on"]), "mixed date")
            + timedelta(days=int(blend["aging_days"]))
        ).isoformat()
    return {
        **row,
        "blend_code": blend["code"],
        "split": split,
        "drawn_grams": drawn,
        "remaining_grams": int(row["total_grams"]) - drawn,
        "ready_on": ready_on,
        "draws": draws,
    }


def _decorate_batch_rows(
    store: Store, rows: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    if not rows:
        return []
    blend_ids = [int(row["blend_id"]) for row in rows]
    blend_rows = rows_by_id(store, "clay_blends", blend_ids)
    components = _components_by_blend(store, blend_ids)
    draws = grouped_rows(
        store,
        "clay_blend_draws",
        "batch_id",
        [int(row["id"]) for row in rows],
        frozenset({"batch_id"}),
    )
    return [
        _decorate_batch(
            row,
            blend_rows[int(row["blend_id"])],
            components[int(row["blend_id"])],
            draws[int(row["id"])],
        )
        for row in rows
    ]


def get_batch(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "clay_blend_batches", ref)
    if row is None:
        raise NotFoundError(f"clay blend batch not found: {ref}")
    return _decorate_batch_rows(store, [row])[0]


def add_batch(
    store: Store,
    actor: str,
    *,
    code: str,
    blend_ref: str | int,
    total_grams: int,
) -> dict[str, Any]:
    code = require_code(code, "batch code")
    total_grams = require_range(int(total_grams), 1000, 2_000_000, "batch grams")
    try:
        with store.write(
            actor, "bodyblend.batch_add", "clay_blend_batch", detail={"code": code}
        ):
            blend = get_blend(store, blend_ref)
            if blend["status"] != "active":
                raise TransitionError(
                    f"blend {blend['code']} is {blend['status']};"
                    " batches are mixed from active recipes"
                )
            cost = round(int(blend["price_cents_per_kg"]) * total_grams / 1000)
            cursor = store.conn.execute(
                "INSERT INTO clay_blend_batches (code, blend_id,"
                " total_grams, cost_cents, status, mixed_on, created_at)"
                " VALUES (?, ?, ?, ?, 'planned', NULL, ?)",
                (code, blend["id"], total_grams, cost, now_iso()),
            )
            batch_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(exc, f"batch code already exists: {code}") from exc
    return get_batch(store, batch_id)


def list_batches(
    store: Store, *, status: str = "", blend_ref: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, BATCH_STATUSES, "batch status"))
    if blend_ref:
        clauses.append("blend_id = ?")
        params.append(get_blend(store, blend_ref)["id"])
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM clay_blend_batches{where} ORDER BY code",  # noqa: S608
        tuple(params),
    )
    return _decorate_batch_rows(store, rows)


def mix_batch(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    on: str | date | None = None,
) -> dict[str, Any]:
    when = parse_date(on, "mixed date") if on else date.today()
    with store.write(actor, "bodyblend.batch_mix", "clay_blend_batch"):
        batch = get_batch(store, ref)
        if batch["status"] != "planned":
            raise TransitionError(
                f"batch {batch['code']} is {batch['status']}, not planned"
            )
        store.conn.execute(
            "UPDATE clay_blend_batches SET status = 'mixed', mixed_on = ?"
            " WHERE id = ?",
            (when.isoformat(), batch["id"]),
        )
    return get_batch(store, ref)


def ready_batch(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    on: str | date | None = None,
) -> dict[str, Any]:
    when = parse_date(on, "ready date") if on else date.today()
    with store.write(actor, "bodyblend.batch_ready", "clay_blend_batch"):
        batch = get_batch(store, ref)
        if batch["status"] != "mixed":
            raise TransitionError(
                f"batch {batch['code']} is {batch['status']}, not mixed"
            )
        if batch["ready_on"] and when < parse_date(
            str(batch["ready_on"]), "ready date"
        ):
            raise TransitionError(
                f"batch {batch['code']} is still aging until"
                f" {batch['ready_on']}; short clay tears"
            )
        store.conn.execute(
            "UPDATE clay_blend_batches SET status = 'ready' WHERE id = ?",
            (batch["id"],),
        )
    return get_batch(store, ref)


def discard_batch(store: Store, actor: str, ref: str | int) -> dict[str, Any]:
    with store.write(actor, "bodyblend.batch_discard", "clay_blend_batch"):
        batch = get_batch(store, ref)
        if batch["status"] in ("used_up", "discarded"):
            raise TransitionError(f"batch {batch['code']} is already {batch['status']}")
        store.conn.execute(
            "UPDATE clay_blend_batches SET status = 'discarded' WHERE id = ?",
            (batch["id"],),
        )
    return get_batch(store, ref)


def draw_clay(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    member_ref: str | int,
    grams: int,
    purpose: str = "",
    on: str | date | None = None,
) -> dict[str, Any]:
    grams = require_range(int(grams), 1, 2_000_000, "draw grams")
    when = parse_date(on, "draw date") if on else date.today()
    with store.write(actor, "bodyblend.draw", "clay_blend_batch"):
        batch = get_batch(store, ref)
        if batch["status"] != "ready":
            raise TransitionError(
                f"batch {batch['code']} is {batch['status']};"
                " only aged, ready clay goes on the wheel"
            )
        member = members.require_active(store, member_ref)
        if grams > int(batch["remaining_grams"]):
            raise ValidationError(
                f"batch {batch['code']} has {batch['remaining_grams']} g"
                f" left; cannot draw {grams} g"
            )
        store.conn.execute(
            "INSERT INTO clay_blend_draws (batch_id, member_id, grams,"
            " purpose, drawn_on, created_at) VALUES (?, ?, ?, ?, ?, ?)",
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
                "UPDATE clay_blend_batches SET status = 'used_up'" " WHERE id = ?",
                (batch["id"],),
            )
    return get_batch(store, ref)


def plan_size(store: Store, ref: str | int, *, fired_mm: float) -> dict[str, Any]:
    if fired_mm <= 0:
        raise ValidationError("fired size must be positive")
    blend = get_blend(store, ref)
    if blend["shrinkage_tenths"] is None:
        raise TransitionError(f"blend {blend['code']} has no components yet")
    shrinkage = int(blend["shrinkage_tenths"]) / 1000.0
    absorption = int(blend["absorption_tenths"])
    return {
        "code": blend["code"],
        "fired_mm": fired_mm,
        "wet_mm": round(fired_mm / (1.0 - shrinkage), 1),
        "shrinkage_tenths": int(blend["shrinkage_tenths"]),
        "absorption_tenths": absorption,
        "food_ware_ok": absorption <= FOOD_SAFE_ABSORPTION_TENTHS,
        "cone_min": blend["cone_min"],
        "cone_max": blend["cone_max"],
        "price_cents_per_kg": blend["price_cents_per_kg"],
    }


def compare_blends(
    store: Store, first_ref: str | int, second_ref: str | int
) -> dict[str, Any]:
    first = get_blend(store, first_ref)
    second = get_blend(store, second_ref)
    fields = (
        "shrinkage_tenths",
        "absorption_tenths",
        "grog_tenths",
        "price_cents_per_kg",
    )
    differences = {}
    for field in fields:
        if first[field] is not None and second[field] is not None:
            differences[field] = int(second[field]) - int(first[field])
    return {
        "first": first["code"],
        "second": second["code"],
        "differences": differences,
        "first_cone": [first["cone_min"], first["cone_max"]],
        "second_cone": [second["cone_min"], second["cone_max"]],
    }


def blend_summary(store: Store) -> dict[str, Any]:
    blends = list_blends(store)
    batches = list_batches(store)
    by_status: dict[str, int] = {}
    for batch in batches:
        by_status[str(batch["status"])] = by_status.get(str(batch["status"]), 0) + 1
    ready_grams = sum(
        int(b["remaining_grams"]) for b in batches if b["status"] == "ready"
    )
    return {
        "blends": len(blends),
        "active_blends": sum(1 for b in blends if b["status"] == "active"),
        "batches": len(batches),
        "batches_by_status": by_status,
        "ready_grams": ready_grams,
        "shelf_value_cents": sum(
            round(
                int(b["cost_cents"]) * int(b["remaining_grams"]) / int(b["total_grams"])
            )
            for b in batches
            if b["status"] in ("mixed", "ready")
        ),
    }
