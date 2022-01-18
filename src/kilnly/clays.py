"""Clay bodies: what the studio throws with.

Each body carries the properties a potter actually plans around:
the cone range it matures in, shrinkage from wet to fired,
absorption after firing (a proxy for vitrification), grog content
and price per kilogram. A body fired below its range stays porous;
above it, it bloats or slumps. ``covers_cone`` is the single rule
every firing, glaze and load check shares.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from .errors import (
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .store import Store, lookup_code_or_id
from .values import (
    cone_rank,
    now_iso,
    parse_tenths,
    require_choice,
    require_code,
    require_range,
    require_text,
)

STATUSES = ("active", "discontinued")


def add_clay(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    cone_min: str,
    cone_max: str,
    shrinkage: str | float,
    absorption: str | float,
    supplier: str = "",
    grog: str | float = 0,
    color: str = "",
    price_cents_per_kg: int = 0,
) -> dict[str, Any]:
    code = require_code(code, "clay code")
    name = require_text(name, "clay name")
    min_rank = cone_rank(cone_min)
    max_rank = cone_rank(cone_max)
    if min_rank > max_rank:
        raise ValidationError(
            f"cone range is inverted: {cone_min} fires hotter than {cone_max}"
        )
    shrinkage_tenths = require_range(
        parse_tenths(shrinkage, "shrinkage"), 0, 300, "shrinkage"
    )
    absorption_tenths = require_range(
        parse_tenths(absorption, "absorption"), 0, 300, "absorption"
    )
    grog_tenths = require_range(parse_tenths(grog, "grog"), 0, 1000, "grog")
    if price_cents_per_kg < 0:
        raise ValidationError("price per kg must not be negative")
    try:
        with store.write(actor, "clay.add", "clay", detail={"code": code}):
            cursor = store.conn.execute(
                "INSERT INTO clays (code, name, supplier, cone_min, cone_max,"
                " cone_min_rank, cone_max_rank, shrinkage_tenths,"
                " absorption_tenths, grog_tenths, color,"
                " price_cents_per_kg, status, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?)",
                (
                    code,
                    name,
                    supplier.strip(),
                    cone_min.strip(),
                    cone_max.strip(),
                    min_rank,
                    max_rank,
                    shrinkage_tenths,
                    absorption_tenths,
                    grog_tenths,
                    color.strip(),
                    price_cents_per_kg,
                    now_iso(),
                ),
            )
            clay_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(exc, f"clay code already exists: {code}") from exc
    return get_clay(store, clay_id)


def get_clay(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "clays", ref)
    if row is None:
        raise NotFoundError(f"clay body not found: {ref}")
    return row


def covers_cone(clay: dict[str, Any], cone: str) -> bool:
    rank = cone_rank(cone)
    return bool(clay["cone_min_rank"] <= rank <= clay["cone_max_rank"])


def list_clays(
    store: Store, *, status: str = "", cone: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, STATUSES, "clay status"))
    if cone:
        rank = cone_rank(cone)
        clauses.append("cone_min_rank <= ? AND cone_max_rank >= ?")
        params.extend([rank, rank])
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    return store.all(
        f"SELECT * FROM clays{where} ORDER BY cone_min_rank, code",  # noqa: S608
        tuple(params),
    )


def discontinue_clay(store: Store, actor: str, ref: str | int) -> dict[str, Any]:
    with store.write(actor, "clay.discontinue", "clay"):
        clay = get_clay(store, ref)
        if clay["status"] != "active":
            raise TransitionError(f"clay {clay['code']} is already discontinued")
        store.conn.execute(
            "UPDATE clays SET status = 'discontinued' WHERE id = ?",
            (clay["id"],),
        )
    return get_clay(store, clay["id"])


def wet_size_for_fired(clay: dict[str, Any], fired_mm: float) -> float:
    """Wet dimension needed so the piece fires to ``fired_mm``."""
    if fired_mm <= 0:
        raise ValidationError("fired size must be positive")
    shrinkage = clay["shrinkage_tenths"] / 1000.0
    return float(fired_mm / (1.0 - shrinkage))
