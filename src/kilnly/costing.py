"""Ware costing and pricing: what a piece actually cost to make.

Members price mugs by vibes and then wonder why the studio shelf
loses money. A cost sheet builds a piece's cost from the records
Kilnly already keeps, rather than from guesses typed twice:

- Clay: the piece's recorded weight at its clay body's price per
  kilogram, grossed up by a wastage allowance for trimming and
  reclaim loss.
- Glaze: the volume the piece actually carried out of glaze
  buckets (its recorded dips), or a surface estimate when no dip
  was logged, at a cost per litre.
- Firing: the firing fees the piece was actually charged in kiln
  loads, bisque and glaze together.
- Labour: minutes at an hourly rate, because throwing, trimming,
  glazing and finishing are the real cost of studio ware.
- Other: handles, decals, packaging — a manual line with a note.

Overhead is a percentage of the subtotal; markup is a percentage
on top of cost, and the suggested price rounds up to a clean price
point. A sheet is a draft until finalised; a final sheet is an
immutable snapshot (prices move, history must not), applying its
suggested price to an unsold piece is explicit, and a new sheet
can supersede it later. Margin reports compare final sheets
against what sold pieces actually fetched, and the underpriced
report lists finished ware priced below its own cost sheet — or
with no price at all.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Any

from . import buckets, clays, pieces
from .errors import (
    ConflictError,
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .store import Store, aggregates_by_parent, rows_by_id
from .values import now_iso, parse_date, parse_tenths, require_range

STATUSES = ("draft", "final")
PRICE_POINT_CENTS = 50
MAX_MARKUP_TENTHS = 5000  # 500%
MAX_OVERHEAD_TENTHS = 1000  # 100%


def _round_up_to_price_point(cents: int) -> int:
    if cents <= 0:
        return 0
    return ((cents + PRICE_POINT_CENTS - 1) // PRICE_POINT_CENTS) * (PRICE_POINT_CENTS)


def clay_cost_cents(
    piece: dict[str, Any], clay: dict[str, Any], wastage_tenths: int
) -> int:
    """Recorded weight at the clay's price, plus trimming wastage."""
    base = int(piece["weight_grams"]) * int(clay["price_cents_per_kg"]) // 1000
    return base + base * wastage_tenths // 1000


def glaze_volume_ml(store: Store, piece: dict[str, Any], coats: int) -> tuple[int, str]:
    """Actual dipped volume when logged, else a surface estimate."""
    row = store.one(
        "SELECT COALESCE(SUM(-volume_delta_ml), 0) AS ml, COUNT(*) AS n"
        " FROM bucket_events WHERE piece_id = ? AND kind = 'dip'",
        (piece["id"],),
    )
    if row and int(row["n"]) > 0:
        return int(row["ml"]), "recorded dips"
    if piece["glaze_id"] is None and piece["status"] in (
        "thrown",
        "trimmed",
        "drying",
        "bisque_fired",
    ):
        return 0, "not glazed yet"
    return buckets.dip_volume_ml(piece, coats), "surface estimate"


def firing_cost_cents(store: Store, piece_id: int) -> int:
    row = store.one(
        "SELECT COALESCE(SUM(fee_cents), 0) AS total FROM load_items"
        " WHERE piece_id = ?",
        (piece_id,),
    )
    return int(row["total"]) if row else 0


def add_cost_sheet(
    store: Store,
    actor: str,
    *,
    piece_ref: str | int,
    labour_minutes: int = 0,
    labour_rate_cents_per_hour: int = 0,
    glaze_cost_cents_per_litre: int = 0,
    coats: int = 2,
    wastage: float = 10.0,
    other_cents: int = 0,
    other_note: str = "",
    overhead: float = 15.0,
    markup: float = 100.0,
    on: str | date | None = None,
) -> dict[str, Any]:
    if labour_minutes < 0 or labour_rate_cents_per_hour < 0:
        raise ValidationError("labour minutes and rate must not be negative")
    if glaze_cost_cents_per_litre < 0 or other_cents < 0:
        raise ValidationError("glaze and other costs must not be negative")
    if other_cents and not other_note.strip():
        raise ValidationError("an 'other' cost needs a note saying what it is")
    require_range(coats, 1, 5, "coats")
    wastage_tenths = parse_tenths(wastage, "wastage")
    require_range(wastage_tenths, 0, 1000, "wastage")
    overhead_tenths = parse_tenths(overhead, "overhead")
    require_range(overhead_tenths, 0, MAX_OVERHEAD_TENTHS, "overhead")
    markup_tenths = parse_tenths(markup, "markup")
    require_range(markup_tenths, 0, MAX_MARKUP_TENTHS, "markup")
    when = parse_date(on, "costing date") if on else date.today()
    try:
        with store.write(actor, "costing.add", "cost_sheet"):
            piece = pieces.get_piece(store, piece_ref)
            if piece["status"] in ("broken", "reclaimed"):
                raise TransitionError(
                    f"piece {piece['code']} is {piece['status']}; there"
                    " is nothing left to price"
                )
            clay = clays.get_clay(store, int(piece["clay_id"]))
            clay_cents = clay_cost_cents(piece, clay, wastage_tenths)
            volume_ml, _source = glaze_volume_ml(store, piece, coats)
            glaze_cents = volume_ml * glaze_cost_cents_per_litre // 1000
            firing_cents = firing_cost_cents(store, int(piece["id"]))
            labour_cents = labour_minutes * labour_rate_cents_per_hour // 60
            subtotal = (
                clay_cents + glaze_cents + firing_cents + labour_cents + other_cents
            )
            overhead_cents = subtotal * overhead_tenths // 1000
            total = subtotal + overhead_cents
            suggested = _round_up_to_price_point(total + total * markup_tenths // 1000)
            cursor = store.conn.execute(
                "INSERT INTO cost_sheets (piece_id, status, labour_minutes,"
                " labour_rate_cents_per_hour, glaze_cost_cents_per_litre,"
                " glaze_volume_ml, wastage_tenths, clay_cents, glaze_cents,"
                " firing_cents, labour_cents, other_cents, other_note,"
                " overhead_tenths, overhead_cents, total_cents,"
                " markup_tenths, suggested_cents, costed_on, created_at)"
                " VALUES (?, 'draft', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,"
                " ?, ?, ?, ?, ?, ?)",
                (
                    piece["id"],
                    labour_minutes,
                    labour_rate_cents_per_hour,
                    glaze_cost_cents_per_litre,
                    volume_ml,
                    wastage_tenths,
                    clay_cents,
                    glaze_cents,
                    firing_cents,
                    labour_cents,
                    other_cents,
                    other_note.strip(),
                    overhead_tenths,
                    overhead_cents,
                    total,
                    markup_tenths,
                    suggested,
                    when.isoformat(),
                    now_iso(),
                ),
            )
            sheet_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc,
            "piece already has a draft cost sheet; finalise or discard it",
        ) from exc
    return get_cost_sheet(store, sheet_id)


def _decorate_cost_sheet(
    row: dict[str, Any],
    piece: dict[str, Any],
    member_code: Any,
    glaze_volume_source: str,
) -> dict[str, Any]:
    return {
        **row,
        "piece_code": piece["code"],
        "member_code": member_code,
        "form": piece["form"],
        "piece_status": piece["status"],
        "piece_price_cents": piece["price_cents"],
        "glaze_volume_source": glaze_volume_source,
        "subtotal_cents": int(row["total_cents"]) - int(row["overhead_cents"]),
    }


def _decorate_cost_sheets(
    store: Store, rows: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Decorate many sheets with batch lookups, not one round-trip each.

    The glaze-volume source mirrors glaze_volume_ml's verdict (recorded
    dips, not glazed yet, surface estimate) from one grouped dip count.
    """
    piece_rows = rows_by_id(store, "pieces", [int(row["piece_id"]) for row in rows])
    member_rows = rows_by_id(
        store,
        "members",
        [int(piece["member_id"]) for piece in piece_rows.values()],
    )
    dips = aggregates_by_parent(
        store,
        "bucket_events",
        "piece_id",
        {"n": "COUNT(*)"},
        [int(row["piece_id"]) for row in rows],
        allowed_columns=frozenset({"piece_id"}),
        where="kind = ?",
        params=("dip",),
    )
    decorated = []
    for row in rows:
        piece = piece_rows[int(row["piece_id"])]
        if int((dips.get(int(piece["id"])) or {}).get("n") or 0) > 0:
            source = "recorded dips"
        elif piece["glaze_id"] is None and piece["status"] in (
            "thrown",
            "trimmed",
            "drying",
            "bisque_fired",
        ):
            source = "not glazed yet"
        else:
            source = "surface estimate"
        decorated.append(
            _decorate_cost_sheet(
                row,
                piece,
                member_rows[int(piece["member_id"])]["code"],
                source,
            )
        )
    return decorated


def get_cost_sheet(store: Store, sheet_id: int) -> dict[str, Any]:
    row = store.one("SELECT * FROM cost_sheets WHERE id = ?", (sheet_id,))
    if row is None:
        raise NotFoundError(f"cost sheet not found: {sheet_id}")
    return _decorate_cost_sheets(store, [row])[0]


def list_cost_sheets(
    store: Store, *, status: str = "", piece_ref: str = "", member_ref: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        if status not in STATUSES:
            raise ValidationError(
                f"cost sheet status must be one of {', '.join(STATUSES)}"
            )
        clauses.append("c.status = ?")
        params.append(status)
    if piece_ref:
        clauses.append("c.piece_id = ?")
        params.append(pieces.get_piece(store, piece_ref)["id"])
    if member_ref:
        from . import members

        clauses.append("p.member_id = ?")
        params.append(members.get_member(store, member_ref)["id"])
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        "SELECT c.* FROM cost_sheets c JOIN pieces p ON p.id = c.piece_id"  # noqa: S608
        f"{where} ORDER BY c.id",
        tuple(params),
    )
    return _decorate_cost_sheets(store, rows)


def _require_draft(sheet: dict[str, Any], action: str) -> None:
    if sheet["status"] != "draft":
        raise TransitionError(
            f"cost sheet #{sheet['id']} is final; it cannot {action}."
            " Start a new sheet to re-cost"
        )


def finalise_cost_sheet(store: Store, actor: str, sheet_id: int) -> dict[str, Any]:
    with store.write(actor, "costing.finalise", "cost_sheet", sheet_id):
        sheet = get_cost_sheet(store, sheet_id)
        _require_draft(sheet, "be finalised again")
        if int(sheet["total_cents"]) <= 0:
            raise TransitionError(
                "a cost sheet totalling zero cannot be finalised;"
                " record labour, materials or firing first"
            )
        store.conn.execute(
            "UPDATE cost_sheets SET status = 'final', finalised_at = ?" " WHERE id = ?",
            (now_iso(), sheet_id),
        )
    return get_cost_sheet(store, sheet_id)


def discard_cost_sheet(store: Store, actor: str, sheet_id: int) -> dict[str, Any]:
    with store.write(actor, "costing.discard", "cost_sheet", sheet_id):
        sheet = get_cost_sheet(store, sheet_id)
        _require_draft(sheet, "be discarded")
        store.conn.execute("DELETE FROM cost_sheets WHERE id = ?", (sheet_id,))
    return {**sheet, "status": "discarded"}


def apply_suggested_price(store: Store, actor: str, sheet_id: int) -> dict[str, Any]:
    """Set an unsold piece's shelf price from a final cost sheet."""
    with store.write(actor, "costing.apply_price", "cost_sheet", sheet_id):
        sheet = get_cost_sheet(store, sheet_id)
        if sheet["status"] != "final":
            raise TransitionError(
                "only a final cost sheet sets a price; finalise it first"
            )
        piece = pieces.get_piece(store, int(sheet["piece_id"]))
        if piece["status"] == "sold":
            raise ConflictError(
                f"piece {piece['code']} is already sold; its price is history"
            )
        if piece["status"] in ("broken", "reclaimed"):
            raise TransitionError(f"piece {piece['code']} is {piece['status']}")
        store.conn.execute(
            "UPDATE pieces SET price_cents = ? WHERE id = ?",
            (sheet["suggested_cents"], piece["id"]),
        )
    return get_cost_sheet(store, sheet_id)


def latest_final_sheet(store: Store, piece_id: int) -> dict[str, Any] | None:
    row = store.one(
        "SELECT id FROM cost_sheets WHERE piece_id = ? AND status = 'final'"
        " ORDER BY id DESC LIMIT 1",
        (piece_id,),
    )
    return get_cost_sheet(store, int(row["id"])) if row else None


def underpriced_report(store: Store) -> list[dict[str, Any]]:
    """Finished ware priced below its final sheet, or not priced at all."""
    rows: list[dict[str, Any]] = []
    for piece in pieces.list_pieces(store, status="finished"):
        sheet = latest_final_sheet(store, int(piece["id"]))
        price = int(piece["price_cents"])
        if sheet is None:
            rows.append(
                {
                    "piece_code": piece["code"],
                    "member_code": piece["member_code"],
                    "form": piece["form"],
                    "price_cents": price,
                    "suggested_cents": None,
                    "shortfall_cents": None,
                    "reason": "no final cost sheet",
                }
            )
        elif price < int(sheet["suggested_cents"]):
            rows.append(
                {
                    "piece_code": piece["code"],
                    "member_code": piece["member_code"],
                    "form": piece["form"],
                    "price_cents": price,
                    "suggested_cents": int(sheet["suggested_cents"]),
                    "shortfall_cents": int(sheet["suggested_cents"]) - price,
                    "reason": "priced below cost sheet",
                }
            )
    return rows


def margin_report(store: Store) -> list[dict[str, Any]]:
    """Sold pieces with a final sheet: fetched price against cost."""
    rows: list[dict[str, Any]] = []
    for piece in pieces.list_pieces(store, status="sold"):
        sheet = latest_final_sheet(store, int(piece["id"]))
        if sheet is None:
            continue
        fetched = int(piece["sold_price_cents"] or 0)
        cost = int(sheet["total_cents"])
        margin = fetched - cost
        rows.append(
            {
                "piece_code": piece["code"],
                "member_code": piece["member_code"],
                "form": piece["form"],
                "cost_cents": cost,
                "suggested_cents": int(sheet["suggested_cents"]),
                "fetched_cents": fetched,
                "margin_cents": margin,
                "margin_tenths": (margin * 1000 // fetched) if fetched else 0,
                "below_cost": margin < 0,
            }
        )
    rows.sort(key=lambda row: int(row["margin_cents"]))
    return rows


def costing_summary(store: Store) -> dict[str, Any]:
    sheets = list_cost_sheets(store)
    final = [s for s in sheets if s["status"] == "final"]
    margins = margin_report(store)
    return {
        "sheets": len(sheets),
        "draft_sheets": len(sheets) - len(final),
        "final_sheets": len(final),
        "pieces_costed": len({s["piece_id"] for s in final}),
        "average_total_cents": (
            sum(int(s["total_cents"]) for s in final) // len(final) if final else 0
        ),
        "average_suggested_cents": (
            sum(int(s["suggested_cents"]) for s in final) // len(final) if final else 0
        ),
        "underpriced_finished": len(underpriced_report(store)),
        "sold_with_margin": len(margins),
        "sold_below_cost": sum(1 for row in margins if row["below_cost"]),
        "total_margin_cents": sum(int(row["margin_cents"]) for row in margins),
    }
