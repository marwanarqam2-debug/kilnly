"""Ware pieces and their lifecycle state machine.

A piece moves thrown -> trimmed -> drying -> bisque_fired ->
glazed -> glaze_fired -> finished -> sold, with broken reachable
from anywhere and reclaimed reachable while the clay is still wet.
The rules are the studio's real ones:

- Trimming happens at leather-hard: more than ten days after
  throwing, the piece is too dry to trim and must go straight to
  drying (or be reclaimed).
- Bisque firing waits for drying time that grows with wall
  thickness; a thick base fired damp steam-spalls in the kiln.
- Glazing requires an active glaze that can mature on the piece's
  clay, and food ware requires food-safety in practice, not just
  on the glaze label.
- Every transition is recorded in piece_events with its date, so a
  fault found after firing can be traced back through the piece's
  whole history.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from typing import Any

from . import clays, glazes, members
from .errors import (
    CompatibilityError,
    ConflictError,
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .store import Store, lookup_code_or_id, rows_by_id, update_row
from .values import (
    now_iso,
    parse_date,
    require_choice,
    require_code,
    require_range,
    require_text,
)

FORMS = ("mug", "bowl", "plate", "vase", "teapot", "tile", "sculpture", "other")
STATUSES = (
    "thrown",
    "trimmed",
    "drying",
    "bisque_fired",
    "glazed",
    "glaze_fired",
    "finished",
    "sold",
    "broken",
    "reclaimed",
)
TERMINAL = ("sold", "broken", "reclaimed")
TRIM_WINDOW_DAYS = 10

_TRANSITIONS: dict[str, tuple[tuple[str, ...], str]] = {
    "trim": (("thrown",), "trimmed"),
    "dry": (("thrown", "trimmed"), "drying"),
    "bisque": (("drying",), "bisque_fired"),
    "glaze": (("bisque_fired",), "glazed"),
    "glaze-fire": (("glazed",), "glaze_fired"),
    "finish": (("glaze_fired",), "finished"),
    "sell": (("finished",), "sold"),
    "break": (
        (
            "thrown",
            "trimmed",
            "drying",
            "bisque_fired",
            "glazed",
            "glaze_fired",
            "finished",
        ),
        "broken",
    ),
    "reclaim": (("thrown", "trimmed", "drying"), "reclaimed"),
}


def drying_days_required(thickness_mm: int) -> int:
    """Minimum drying days before bisque, by wall thickness."""
    return 2 + thickness_mm // 5


def add_piece(
    store: Store,
    actor: str,
    *,
    code: str,
    member_ref: str | int,
    clay_ref: str | int,
    form: str = "mug",
    thickness_mm: int = 6,
    height_mm: int = 100,
    diameter_mm: int = 90,
    weight_grams: int = 0,
    food_ware: bool = False,
    price_cents: int = 0,
    thrown_on: str | date | None = None,
    batch_ref: str | int = "",
) -> dict[str, Any]:
    code = require_code(code, "piece code")
    form = require_choice(form, FORMS, "piece form")
    require_range(thickness_mm, 2, 40, "thickness mm")
    if height_mm <= 0 or diameter_mm <= 0:
        raise ValidationError("piece dimensions must be positive")
    if weight_grams < 0 or price_cents < 0:
        raise ValidationError("weight and price must not be negative")
    thrown = parse_date(thrown_on, "thrown date") if thrown_on else date.today()
    try:
        with store.write(actor, "piece.add", "piece", detail={"code": code}):
            member = members.require_active(store, member_ref)
            clay = clays.get_clay(store, clay_ref)
            if clay["status"] != "active":
                raise TransitionError(
                    f"clay {clay['code']} is discontinued; no new ware"
                )
            batch_id = None
            if batch_ref != "":
                batch = lookup_code_or_id(store, "clay_batches", batch_ref)
                if batch is None:
                    raise NotFoundError(f"clay batch not found: {batch_ref}")
                if int(batch["clay_id"]) != int(clay["id"]):
                    raise ConflictError(
                        f"batch {batch['code']} is a different clay body"
                        " than this piece is thrown from"
                    )
                if batch["status"] != "accepted":
                    raise TransitionError(
                        f"batch {batch['code']} is {batch['status']};"
                        " only lab-accepted clay goes on the wheel"
                    )
                batch_id = int(batch["id"])
            cursor = store.conn.execute(
                "INSERT INTO pieces (code, member_id, clay_id, form, status,"
                " thickness_mm, height_mm, diameter_mm, weight_grams,"
                " food_ware, price_cents, thrown_on, clay_batch_id,"
                " created_at)"
                " VALUES (?, ?, ?, ?, 'thrown', ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    code,
                    member["id"],
                    clay["id"],
                    form,
                    thickness_mm,
                    height_mm,
                    diameter_mm,
                    weight_grams,
                    int(food_ware),
                    price_cents,
                    thrown.isoformat(),
                    batch_id,
                    now_iso(),
                ),
            )
            piece_id = int(cursor.lastrowid or 0)
            _record_event(store, piece_id, "", "thrown", thrown, "")
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(exc, f"piece code already exists: {code}") from exc
    return get_piece(store, piece_id)


def _record_event(
    store: Store,
    piece_id: int,
    from_status: str,
    to_status: str,
    on: date,
    note: str,
) -> None:
    store.conn.execute(
        "INSERT INTO piece_events (piece_id, from_status, to_status,"
        " on_date, note, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (piece_id, from_status, to_status, on.isoformat(), note, now_iso()),
    )


def get_piece(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "pieces", ref)
    if row is None:
        raise NotFoundError(f"piece not found: {ref}")
    member = members.get_member(store, int(row["member_id"]))
    clay = clays.get_clay(store, int(row["clay_id"]))
    glaze_code = None
    if row["glaze_id"] is not None:
        glaze_code = glazes.get_glaze(store, int(row["glaze_id"]))["code"]
    return _decorate(row, member["code"], clay["code"], glaze_code)


def _decorate(
    row: dict[str, Any],
    member_code: Any,
    clay_code: Any,
    glaze_code: Any,
) -> dict[str, Any]:
    ready_on = None
    if row["status"] == "drying" and row["drying_since"]:
        since = parse_date(str(row["drying_since"]))
        ready_on = (
            since + timedelta(days=drying_days_required(int(row["thickness_mm"])))
        ).isoformat()
    return {
        **row,
        "member_code": member_code,
        "clay_code": clay_code,
        "glaze_code": glaze_code,
        "bisque_ready_on": ready_on,
    }


def list_pieces(
    store: Store,
    *,
    status: str = "",
    member_ref: str = "",
    clay_ref: str = "",
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, STATUSES, "piece status"))
    if member_ref:
        clauses.append("member_id = ?")
        params.append(members.get_member(store, member_ref)["id"])
    if clay_ref:
        clauses.append("clay_id = ?")
        params.append(clays.get_clay(store, clay_ref)["id"])
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM pieces{where} ORDER BY thrown_on, code",  # noqa: S608
        tuple(params),
    )
    member_rows = rows_by_id(store, "members", [int(row["member_id"]) for row in rows])
    clay_rows = rows_by_id(store, "clays", [int(row["clay_id"]) for row in rows])
    glaze_rows = rows_by_id(
        store,
        "glazes",
        [int(row["glaze_id"]) for row in rows if row["glaze_id"] is not None],
    )
    return [
        _decorate(
            row,
            member_rows[int(row["member_id"])]["code"],
            clay_rows[int(row["clay_id"])]["code"],
            (
                glaze_rows[int(row["glaze_id"])]["code"]
                if row["glaze_id"] is not None
                else None
            ),
        )
        for row in rows
    ]


def piece_history(store: Store, ref: str | int) -> list[dict[str, Any]]:
    piece = get_piece(store, ref)
    return store.all(
        "SELECT * FROM piece_events WHERE piece_id = ? ORDER BY id",
        (piece["id"],),
    )


def advance(
    store: Store,
    actor: str,
    ref: str | int,
    action: str,
    *,
    on: str | date | None = None,
    glaze_ref: str = "",
    price_cents: int | None = None,
    buyer: str = "",
    note: str = "",
) -> dict[str, Any]:
    """Move a piece along its lifecycle, enforcing the studio rules."""
    if action not in _TRANSITIONS:
        raise TransitionError(f"unknown piece action: {action}")
    allowed_from, target = _TRANSITIONS[action]
    when = parse_date(on, "action date") if on else date.today()
    with store.write(actor, f"piece.{action}", "piece"):
        piece = get_piece(store, ref)
        if piece["status"] not in allowed_from:
            raise TransitionError(
                f"cannot {action} a piece that is {piece['status']}"
                f" (needs {' or '.join(allowed_from)})"
            )
        updates: dict[str, Any] = {"status": target}
        if action == "trim":
            thrown = parse_date(str(piece["thrown_on"]))
            if (when - thrown).days > TRIM_WINDOW_DAYS:
                raise TransitionError(
                    f"piece is {(when - thrown).days} days old; past the"
                    f" {TRIM_WINDOW_DAYS}-day leather-hard trimming window"
                )
            if when < thrown:
                raise ValidationError("trim date is before the thrown date")
        elif action == "dry":
            updates["drying_since"] = when.isoformat()
        elif action == "bisque":
            ready = piece["bisque_ready_on"]
            if ready and when < parse_date(str(ready)):
                raise TransitionError(
                    f"piece is still drying; bisque-ready on {ready}"
                    f" ({drying_days_required(int(piece['thickness_mm']))}"
                    f" days for {piece['thickness_mm']}mm walls)"
                )
        elif action == "glaze":
            if not glaze_ref:
                raise ValidationError("glazing needs a glaze (--glaze)")
            glaze = glazes.require_active(store, glaze_ref)
            verdict = glazes.require_compatible(
                store, glaze["id"], int(piece["clay_id"])
            )
            if piece["food_ware"] and not verdict["food_safe_in_practice"]:
                raise CompatibilityError(
                    f"{piece['code']} is food ware but glaze"
                    f" {glaze['code']} on clay {piece['clay_code']} is not"
                    " food-safe in practice"
                )
            updates["glaze_id"] = glaze["id"]
        elif action == "finish":
            if price_cents is not None:
                if price_cents < 0:
                    raise ValidationError("price must not be negative")
                updates["price_cents"] = price_cents
        elif action == "sell":
            sold_price = (
                price_cents if price_cents is not None else int(piece["price_cents"])
            )
            if sold_price <= 0:
                raise ValidationError(
                    "selling needs a price (set one at finish or pass" " --price)"
                )
            updates["sold_on"] = when.isoformat()
            updates["sold_price_cents"] = sold_price
            updates["buyer"] = require_text(buyer, "buyer") if buyer else ""
        update_row(
            store,
            "pieces",
            int(piece["id"]),
            updates,
            frozenset(
                {
                    "status",
                    "glaze_id",
                    "drying_since",
                    "price_cents",
                    "sold_on",
                    "sold_price_cents",
                    "buyer",
                }
            ),
        )
        _record_event(store, int(piece["id"]), str(piece["status"]), target, when, note)
    return get_piece(store, piece["id"])


def drying_report(
    store: Store, *, on: str | date | None = None
) -> list[dict[str, Any]]:
    """Drying pieces with ready dates, plus trimming-window warnings."""
    when = parse_date(on, "report date") if on else date.today()
    report: list[dict[str, Any]] = []
    for piece in list_pieces(store, status="drying"):
        ready = parse_date(str(piece["bisque_ready_on"]))
        report.append(
            {
                "code": piece["code"],
                "member_code": piece["member_code"],
                "form": piece["form"],
                "thickness_mm": piece["thickness_mm"],
                "drying_since": piece["drying_since"],
                "bisque_ready_on": piece["bisque_ready_on"],
                "ready": when >= ready,
                "days_waiting": (when - parse_date(str(piece["drying_since"]))).days,
            }
        )
    for piece in list_pieces(store, status="thrown"):
        age = (when - parse_date(str(piece["thrown_on"]))).days
        if age >= TRIM_WINDOW_DAYS - 2:
            report.append(
                {
                    "code": piece["code"],
                    "member_code": piece["member_code"],
                    "form": piece["form"],
                    "thickness_mm": piece["thickness_mm"],
                    "drying_since": None,
                    "bisque_ready_on": None,
                    "ready": False,
                    "days_waiting": age,
                    "warning": (
                        f"untrimmed for {age} days; trimming window"
                        f" closes at {TRIM_WINDOW_DAYS}"
                    ),
                }
            )
    return report
