"""Overglaze decals: printed transfers and their third firing.

Decals go on after the glaze firing and need a low third firing
to fuse the enamel into the glaze surface. Each decal design is
registered with its sheet stock, motifs per sheet, firing
temperature band, and whether its pigments are food-safe -- the
bright reds and oranges that carry cadmium or lead are not, and
must never land on food ware.

Applying a decal consumes motifs from stock, so a design cannot
be applied more times than its sheets allow. The piece must be
glaze-fired or finished (a decal on bisque or wet glaze is
ruined), the firing temperature must sit inside the design's
band, and a food-ware piece refuses a non-food-safe design
outright. Applications are recorded per piece with their firing
outcome, and the report shows which designs actually get used,
which sit in the drawer, and which are about to run out.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Any

from . import pieces
from .errors import (
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .store import Store, aggregates_by_parent, lookup_code_or_id, update_row
from .values import now_iso, parse_date, require_choice, require_code, require_range

STATUSES = ("active", "discontinued")
OUTCOMES = ("fired_ok", "faded", "blistered", "peeled")
APPLICABLE_PIECE_STATUSES = ("glaze_fired", "finished")
LOW_STOCK_MOTIFS = 12
_DECAL_COLUMNS = frozenset({"status", "sheets_on_hand"})


def _applications(store: Store, decal_id: int) -> list[dict[str, Any]]:
    return store.all(
        "SELECT * FROM decal_applications WHERE decal_id = ?"
        " ORDER BY applied_on, id",
        (decal_id,),
    )


def _decorate(
    row: dict[str, Any], applications: dict[str, Any] | None
) -> dict[str, Any]:
    used = int((applications or {}).get("used") or 0)
    capacity = int(row["sheets_on_hand"]) * int(row["motifs_per_sheet"])
    return {
        **row,
        "motifs_capacity": capacity,
        "motifs_used": used,
        "motifs_remaining": capacity - used,
        "applications": int((applications or {}).get("applications") or 0),
        "last_applied_on": (applications or {}).get("last_applied_on"),
    }


def _decorate_decals(store: Store, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Decorate many decals with one grouped application aggregate."""
    aggregates = aggregates_by_parent(
        store,
        "decal_applications",
        "decal_id",
        {
            "applications": "COUNT(*)",
            "used": "COALESCE(SUM(motifs_used), 0)",
            "last_applied_on": "MAX(applied_on)",
        },
        [int(row["id"]) for row in rows],
        allowed_columns=frozenset({"decal_id"}),
    )
    return [_decorate(row, aggregates.get(int(row["id"]))) for row in rows]


def get_decal(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "decals", ref)
    if row is None:
        raise NotFoundError(f"decal not found: {ref}")
    return _decorate_decals(store, [row])[0]


def list_decals(
    store: Store, *, status: str = "", food_safe_only: bool = False
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, STATUSES, "decal status"))
    if food_safe_only:
        clauses.append("food_safe = 1")
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM decals{where} ORDER BY name, code",  # noqa: S608
        tuple(params),
    )
    return _decorate_decals(store, rows)


def add_decal(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    motifs_per_sheet: int,
    sheets_on_hand: int = 0,
    fire_min_c: int = 750,
    fire_max_c: int = 850,
    food_safe: bool = False,
    supplier: str = "",
    note: str = "",
) -> dict[str, Any]:
    code = require_code(code, "decal code")
    if not name.strip():
        raise ValidationError("decal name is required")
    require_range(motifs_per_sheet, 1, 200, "motifs per sheet")
    require_range(sheets_on_hand, 0, 10000, "sheets on hand")
    require_range(fire_min_c, 500, 1100, "firing minimum C")
    require_range(fire_max_c, 500, 1100, "firing maximum C")
    if fire_max_c < fire_min_c:
        raise ValidationError("firing maximum is below the minimum")
    try:
        with store.write(actor, "decal.add", "decal", detail={"code": code}):
            cursor = store.conn.execute(
                "INSERT INTO decals (code, name, motifs_per_sheet,"
                " sheets_on_hand, fire_min_c, fire_max_c, food_safe,"
                " supplier, status, note, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?)",
                (
                    code,
                    name.strip(),
                    motifs_per_sheet,
                    sheets_on_hand,
                    fire_min_c,
                    fire_max_c,
                    1 if food_safe else 0,
                    supplier.strip(),
                    note.strip(),
                    now_iso(),
                ),
            )
            decal_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(exc, f"decal code already exists: {code}") from exc
    return get_decal(store, decal_id)


def restock(store: Store, actor: str, ref: str | int, *, sheets: int) -> dict[str, Any]:
    require_range(sheets, 1, 10000, "sheets")
    with store.write(actor, "decal.restock", "decal"):
        decal = get_decal(store, ref)
        if decal["status"] == "discontinued":
            raise TransitionError(
                f"decal {decal['code']} is discontinued; it cannot be restocked"
            )
        update_row(
            store,
            "decals",
            int(decal["id"]),
            {"sheets_on_hand": int(decal["sheets_on_hand"]) + sheets},
            _DECAL_COLUMNS,
        )
    return get_decal(store, ref)


def discontinue(store: Store, actor: str, ref: str | int) -> dict[str, Any]:
    with store.write(actor, "decal.discontinue", "decal"):
        decal = get_decal(store, ref)
        if decal["status"] == "discontinued":
            raise TransitionError(f"decal {decal['code']} is already discontinued")
        update_row(
            store,
            "decals",
            int(decal["id"]),
            {"status": "discontinued"},
            _DECAL_COLUMNS,
        )
    return get_decal(store, ref)


def apply_decal(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    piece_ref: str | int,
    motifs_used: int = 1,
    fired_c: int,
    outcome: str = "fired_ok",
    on: str | date,
    note: str = "",
) -> dict[str, Any]:
    require_range(motifs_used, 1, 200, "motifs used")
    outcome = require_choice(outcome, OUTCOMES, "firing outcome")
    applied = parse_date(on, "applied on")
    try:
        with store.write(actor, "decal.apply", "decal_application"):
            decal = get_decal(store, ref)
            if (
                decal["status"] == "discontinued"
                and int(decal["motifs_remaining"]) < motifs_used
            ):
                raise ValidationError(
                    f"decal {decal['code']} is discontinued and out of motifs"
                )
            if motifs_used > int(decal["motifs_remaining"]):
                raise ValidationError(
                    f"decal {decal['code']} has {decal['motifs_remaining']}"
                    f" motifs left; {motifs_used} requested"
                )
            if not int(decal["fire_min_c"]) <= fired_c <= int(decal["fire_max_c"]):
                raise ValidationError(
                    f"decal {decal['code']} fires between"
                    f" {decal['fire_min_c']} and {decal['fire_max_c']} C,"
                    f" not {fired_c} C"
                )
            piece = pieces.get_piece(store, piece_ref)
            if piece["status"] not in APPLICABLE_PIECE_STATUSES:
                raise ValidationError(
                    f"piece {piece['code']} is {piece['status']}; decals go"
                    " on glaze-fired or finished ware"
                )
            if piece["food_ware"] and not decal["food_safe"]:
                raise ValidationError(
                    f"decal {decal['code']} is not food-safe; it must not"
                    f" go on food ware piece {piece['code']}"
                )
            cursor = store.conn.execute(
                "INSERT INTO decal_applications (decal_id, piece_id,"
                " motifs_used, fired_c, outcome, applied_on, note,"
                " created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    decal["id"],
                    piece["id"],
                    motifs_used,
                    fired_c,
                    outcome,
                    applied.isoformat(),
                    note.strip(),
                    now_iso(),
                ),
            )
            application_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:  # pragma: no cover - no unique keys
        raise conflict_or_validation(exc, "application conflict") from exc
    row = store.one("SELECT * FROM decal_applications WHERE id = ?", (application_id,))
    if row is None:  # pragma: no cover - just inserted
        raise NotFoundError("application vanished")
    decal = get_decal(store, ref)
    return {
        **row,
        "decal_code": decal["code"],
        "piece_code": piece["code"],
        "motifs_remaining": decal["motifs_remaining"],
    }


def list_applications(store: Store, ref: str | int) -> list[dict[str, Any]]:
    decal = get_decal(store, ref)
    rows = []
    for row in _applications(store, int(decal["id"])):
        piece = pieces.get_piece(store, int(row["piece_id"]))
        rows.append({**row, "decal_code": decal["code"], "piece_code": piece["code"]})
    return rows


def piece_decals(store: Store, piece_ref: str | int) -> list[dict[str, Any]]:
    piece = pieces.get_piece(store, piece_ref)
    rows = store.all(
        "SELECT a.*, d.code AS decal_code, d.food_safe AS food_safe"
        " FROM decal_applications a JOIN decals d ON d.id = a.decal_id"
        " WHERE a.piece_id = ? ORDER BY a.applied_on, a.id",
        (piece["id"],),
    )
    return [{**row, "piece_code": piece["code"]} for row in rows]


def decal_attention(store: Store) -> list[dict[str, Any]]:
    attention = []
    for decal in list_decals(store):
        reasons = []
        if decal["status"] == "active" and int(decal["motifs_remaining"]) == 0:
            reasons.append("out_of_stock")
        elif (
            decal["status"] == "active"
            and int(decal["motifs_remaining"]) <= LOW_STOCK_MOTIFS
        ):
            reasons.append("low_stock")
        if decal["status"] == "active" and decal["applications"] == 0:
            reasons.append("never_used")
        if reasons:
            attention.append({**decal, "reasons": reasons})
    return attention


def decal_report(store: Store) -> dict[str, Any]:
    designs = []
    for decal in list_decals(store):
        apps = _applications(store, int(decal["id"]))
        outcomes: dict[str, int] = {}
        for app in apps:
            outcomes[str(app["outcome"])] = outcomes.get(str(app["outcome"]), 0) + 1
        total = len(apps)
        designs.append(
            {
                "decal_code": decal["code"],
                "name": decal["name"],
                "status": decal["status"],
                "food_safe": bool(decal["food_safe"]),
                "applications": total,
                "motifs_used": decal["motifs_used"],
                "motifs_remaining": decal["motifs_remaining"],
                "outcomes": outcomes,
                "success_pct": (
                    round(100 * outcomes.get("fired_ok", 0) / total) if total else None
                ),
            }
        )
    warnings = [
        f"{d['decal_code']} succeeds only {d['success_pct']}% of the"
        " time; check its firing band and application technique"
        for d in designs
        if d["success_pct"] is not None
        and int(d["success_pct"]) < 70
        and int(d["applications"]) >= 3
    ]
    return {"designs": designs, "warnings": warnings}


def decal_summary(store: Store) -> dict[str, Any]:
    decals = list_decals(store)
    return {
        "designs": len(decals),
        "active": sum(1 for d in decals if d["status"] == "active"),
        "food_safe": sum(1 for d in decals if d["food_safe"]),
        "motifs_remaining": sum(int(d["motifs_remaining"]) for d in decals),
        "attention": [str(d["code"]) for d in decal_attention(store)],
    }
