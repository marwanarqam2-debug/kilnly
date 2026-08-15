"""Glaze colour lab: measured colour against targets.

"That blue" is not a specification. When a cafe commissions two
hundred mugs in the studio's tenmoku, or a glaze batch is mixed
from a new lot of iron oxide, the question is whether the fired
colour matches the approved one -- and eyes adapt, lighting lies,
and memory is hopeless. This module keeps the measured answer:

- Colour targets are CIELAB coordinates (L* lightness, a*
  green-red, b* blue-yellow) with a tolerance in delta-E units and
  a stated illuminant, optionally tied to the glaze they approve.
  Coordinates are stored as integer hundredths so arithmetic and
  storage stay exact; inputs allow at most two decimal places.
- Readings are spectrophotometer measurements taken on fired test
  tiles or glaze-fired/finished ware (never on greenware, whose
  colour is a promise, not a result), recorded against the glaze
  actually measured -- a reading linked to a tile must name that
  tile's glaze. A reading against a target must share its
  illuminant: D65 and tungsten numbers are not comparable.
- Distance is CIEDE2000, the current standard colour-difference
  formula, which weights lightness, chroma and hue differences the
  way human vision does (plain Euclidean delta-E 1976 is kept for
  reference). Verdicts: within tolerance passes, within one and a
  half tolerances is marginal, beyond that fails.
- Consistency asks whether a glaze fires the same colour twice:
  over all its readings, the mean colour, per-channel spread, the
  worst pair of readings, and drift between the first and second
  half of the record. A glaze whose worst pair exceeds twice the
  usual tolerance is flagged inconsistent however good its average.
- A target report gathers its readings into a recommendation:
  approve needs at least three readings, none failing, and a mean
  distance inside tolerance -- one lucky tile approves nothing.
- Matching ranks active targets by distance from a measured
  colour, for the unlabelled bucket problem: which approved colour
  is this, actually?
"""

from __future__ import annotations

import math
import sqlite3
import statistics
from datetime import date
from typing import Any

from . import glazes, pieces, tiles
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
from .values import now_iso, parse_date, require_choice, require_code, require_text

ILLUMINANTS = ("d65", "d50", "a")
TARGET_STATUSES = ("active", "retired")
VERDICTS = ("pass", "marginal", "fail", "unrated")
DEFAULT_TOLERANCE_HUNDREDTHS = 200
MEASURABLE_PIECE_STATUSES = ("glaze_fired", "finished", "sold")
MEASURABLE_TILE_STATUSES = ("fired", "assessed")
CONSISTENCY_LIMIT_HUNDREDTHS = 400

Lab = tuple[float, float, float]


def delta_e_76(first: Lab, second: Lab) -> float:
    """Plain Euclidean CIELAB distance (CIE 1976)."""
    return math.dist(first, second)


def delta_e_2000(first: Lab, second: Lab) -> float:
    """CIEDE2000 colour difference, kL=kC=kH=1."""
    l1, a1, b1 = first
    l2, a2, b2 = second
    c1 = math.hypot(a1, b1)
    c2 = math.hypot(a2, b2)
    c_bar = (c1 + c2) / 2
    g = 0.5 * (1 - math.sqrt(c_bar**7 / (c_bar**7 + 25**7)))
    a1p = a1 * (1 + g)
    a2p = a2 * (1 + g)
    c1p = math.hypot(a1p, b1)
    c2p = math.hypot(a2p, b2)

    def hue(ap: float, b: float) -> float:
        if ap == 0 and b == 0:
            return 0.0
        angle = math.degrees(math.atan2(b, ap))
        return angle + 360 if angle < 0 else angle

    h1p = hue(a1p, b1)
    h2p = hue(a2p, b2)
    d_lp = l2 - l1
    d_cp = c2p - c1p
    if c1p * c2p == 0:
        d_hp = 0.0
    elif abs(h2p - h1p) <= 180:
        d_hp = h2p - h1p
    elif h2p - h1p > 180:
        d_hp = h2p - h1p - 360
    else:
        d_hp = h2p - h1p + 360
    d_hp_big = 2 * math.sqrt(c1p * c2p) * math.sin(math.radians(d_hp) / 2)
    l_bar = (l1 + l2) / 2
    c_bar_p = (c1p + c2p) / 2
    if c1p * c2p == 0:
        h_bar = h1p + h2p
    elif abs(h1p - h2p) <= 180:
        h_bar = (h1p + h2p) / 2
    elif h1p + h2p < 360:
        h_bar = (h1p + h2p + 360) / 2
    else:
        h_bar = (h1p + h2p - 360) / 2
    t = (
        1
        - 0.17 * math.cos(math.radians(h_bar - 30))
        + 0.24 * math.cos(math.radians(2 * h_bar))
        + 0.32 * math.cos(math.radians(3 * h_bar + 6))
        - 0.20 * math.cos(math.radians(4 * h_bar - 63))
    )
    d_theta = 30 * math.exp(-(((h_bar - 275) / 25) ** 2))
    r_c = 2 * math.sqrt(c_bar_p**7 / (c_bar_p**7 + 25**7))
    s_l = 1 + (0.015 * (l_bar - 50) ** 2) / math.sqrt(20 + (l_bar - 50) ** 2)
    s_c = 1 + 0.045 * c_bar_p
    s_h = 1 + 0.015 * c_bar_p * t
    r_t = -math.sin(math.radians(2 * d_theta)) * r_c
    return math.sqrt(
        (d_lp / s_l) ** 2
        + (d_cp / s_c) ** 2
        + (d_hp_big / s_h) ** 2
        + r_t * (d_cp / s_c) * (d_hp_big / s_h)
    )


def parse_lab_channel(
    value: str | float | int, field: str, low: float, high: float
) -> int:
    """Parse a Lab channel into exact integer hundredths."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValidationError(f"{field} must be a number: {value!r}") from None
    hundredths = round(number * 100)
    if abs(number * 100 - hundredths) > 1e-6:
        raise ValidationError(f"{field} allows at most two decimal places")
    if not low <= number <= high:
        raise ValidationError(f"{field} must be between {low} and {high}")
    return hundredths


def _lab(row: dict[str, Any]) -> Lab:
    return (
        int(row["l_hundredths"]) / 100,
        int(row["a_hundredths"]) / 100,
        int(row["b_hundredths"]) / 100,
    )


def verdict_for(delta_hundredths: int, tolerance_hundredths: int) -> str:
    if delta_hundredths <= tolerance_hundredths:
        return "pass"
    if delta_hundredths * 2 <= tolerance_hundredths * 3:
        return "marginal"
    return "fail"


def _decorate_target(
    row: dict[str, Any], glaze_code: Any, reading_count: int
) -> dict[str, Any]:
    return {
        **row,
        "glaze_code": glaze_code,
        "lab": _lab(row),
        "reading_count": reading_count,
    }


def _decorate_targets(store: Store, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Decorate many targets with batch lookups, not one round-trip each."""
    glaze_rows = rows_by_id(
        store,
        "glazes",
        [int(row["glaze_id"]) for row in rows if row["glaze_id"] is not None],
    )
    counts = aggregates_by_parent(
        store,
        "colour_readings",
        "target_id",
        {"n": "COUNT(*)"},
        [int(row["id"]) for row in rows],
        allowed_columns=frozenset({"target_id"}),
    )
    return [
        _decorate_target(
            row,
            glaze_rows[int(row["glaze_id"])]["code"]
            if row["glaze_id"] is not None
            else None,
            int((counts.get(int(row["id"])) or {}).get("n") or 0),
        )
        for row in rows
    ]


def get_target(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "colour_targets", ref)
    if row is None:
        raise NotFoundError(f"colour target not found: {ref}")
    return _decorate_targets(store, [row])[0]


def add_target(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    lightness: str | float,
    a_axis: str | float,
    b_axis: str | float,
    glaze_ref: str | int = "",
    tolerance: str | float = 2.0,
    illuminant: str = "d65",
) -> dict[str, Any]:
    code = require_code(code, "colour target code")
    name = require_text(name, "colour name")
    illuminant = require_choice(illuminant, ILLUMINANTS, "illuminant")
    l_h = parse_lab_channel(lightness, "L*", 0, 100)
    a_h = parse_lab_channel(a_axis, "a*", -128, 127)
    b_h = parse_lab_channel(b_axis, "b*", -128, 127)
    tol_h = parse_lab_channel(tolerance, "tolerance", 0.1, 20)
    try:
        with store.write(
            actor, "colour.target_add", "colour_target", detail={"code": code}
        ):
            glaze_id = None
            if glaze_ref != "":
                glaze_id = int(glazes.get_glaze(store, glaze_ref)["id"])
            cursor = store.conn.execute(
                "INSERT INTO colour_targets (code, name, glaze_id,"
                " l_hundredths, a_hundredths, b_hundredths,"
                " tolerance_hundredths, illuminant, status, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'active', ?)",
                (code, name, glaze_id, l_h, a_h, b_h, tol_h, illuminant, now_iso()),
            )
            target_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"colour target code already exists: {code}"
        ) from exc
    return get_target(store, target_id)


def list_targets(
    store: Store, *, status: str = "", glaze_ref: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, TARGET_STATUSES, "target status"))
    if glaze_ref:
        clauses.append("glaze_id = ?")
        params.append(glazes.get_glaze(store, glaze_ref)["id"])
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM colour_targets{where} ORDER BY code",  # noqa: S608
        tuple(params),
    )
    return _decorate_targets(store, rows)


def retire_target(store: Store, actor: str, ref: str | int) -> dict[str, Any]:
    with store.write(actor, "colour.target_retire", "colour_target"):
        target = get_target(store, ref)
        if target["status"] != "active":
            raise TransitionError(f"colour target {target['code']} is already retired")
        store.conn.execute(
            "UPDATE colour_targets SET status = 'retired' WHERE id = ?",
            (target["id"],),
        )
    return get_target(store, ref)


def _decorate_reading(
    row: dict[str, Any],
    glaze_code: Any,
    target_code: Any,
    tile_code: Any,
    piece_code: Any,
) -> dict[str, Any]:
    return {
        **row,
        "glaze_code": glaze_code,
        "target_code": target_code,
        "tile_code": tile_code,
        "piece_code": piece_code,
        "lab": _lab(row),
    }


def _decorate_readings(
    store: Store, rows: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Decorate many readings with batch lookups, not one round-trip each."""
    glaze_rows = rows_by_id(store, "glazes", [int(row["glaze_id"]) for row in rows])
    target_rows = rows_by_id(
        store,
        "colour_targets",
        [int(row["target_id"]) for row in rows if row["target_id"] is not None],
    )
    tile_rows = rows_by_id(
        store,
        "test_tiles",
        [int(row["tile_id"]) for row in rows if row["tile_id"] is not None],
    )
    piece_rows = rows_by_id(
        store,
        "pieces",
        [int(row["piece_id"]) for row in rows if row["piece_id"] is not None],
    )
    return [
        _decorate_reading(
            row,
            glaze_rows[int(row["glaze_id"])]["code"],
            target_rows[int(row["target_id"])]["code"]
            if row["target_id"] is not None
            else None,
            tile_rows[int(row["tile_id"])]["code"]
            if row["tile_id"] is not None
            else None,
            piece_rows[int(row["piece_id"])]["code"]
            if row["piece_id"] is not None
            else None,
        )
        for row in rows
    ]


def get_reading(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "colour_readings", ref)
    if row is None:
        raise NotFoundError(f"colour reading not found: {ref}")
    return _decorate_readings(store, [row])[0]


def add_reading(
    store: Store,
    actor: str,
    *,
    code: str,
    glaze_ref: str | int,
    lightness: str | float,
    a_axis: str | float,
    b_axis: str | float,
    target_ref: str | int = "",
    tile_ref: str | int = "",
    piece_ref: str | int = "",
    illuminant: str = "d65",
    instrument: str = "",
    on: str | date | None = None,
) -> dict[str, Any]:
    code = require_code(code, "colour reading code")
    illuminant = require_choice(illuminant, ILLUMINANTS, "illuminant")
    l_h = parse_lab_channel(lightness, "L*", 0, 100)
    a_h = parse_lab_channel(a_axis, "a*", -128, 127)
    b_h = parse_lab_channel(b_axis, "b*", -128, 127)
    when = parse_date(on, "measurement date") if on else date.today()
    try:
        with store.write(
            actor, "colour.reading_add", "colour_reading", detail={"code": code}
        ):
            glaze = glazes.get_glaze(store, glaze_ref)
            target = None
            delta_h: int | None = None
            verdict = "unrated"
            if target_ref != "":
                target = get_target(store, target_ref)
                if target["status"] != "active":
                    raise TransitionError(
                        f"colour target {target['code']} is retired;"
                        " readings go against live targets"
                    )
                if target["illuminant"] != illuminant:
                    raise ValidationError(
                        f"target {target['code']} is measured under"
                        f" {target['illuminant']}; a {illuminant} reading"
                        " is not comparable"
                    )
                if target["glaze_id"] is not None and int(target["glaze_id"]) != int(
                    glaze["id"]
                ):
                    raise ConflictError(
                        f"target {target['code']} approves glaze"
                        f" {target['glaze_code']}, not {glaze['code']}"
                    )
                delta = delta_e_2000((l_h / 100, a_h / 100, b_h / 100), _lab(target))
                delta_h = round(delta * 100)
                verdict = verdict_for(delta_h, int(target["tolerance_hundredths"]))
            tile_id = None
            if tile_ref != "":
                tile = tiles.get_tile(store, tile_ref)
                if tile["status"] not in MEASURABLE_TILE_STATUSES:
                    raise TransitionError(
                        f"tile {tile['code']} is {tile['status']};"
                        " colour is measured after firing"
                    )
                if int(tile["glaze_id"]) != int(glaze["id"]):
                    raise ConflictError(
                        f"tile {tile['code']} carries glaze"
                        f" {tile['glaze_code']}, not {glaze['code']}"
                    )
                tile_id = int(tile["id"])
            piece_id = None
            if piece_ref != "":
                piece = pieces.get_piece(store, piece_ref)
                if piece["status"] not in MEASURABLE_PIECE_STATUSES:
                    raise TransitionError(
                        f"piece {piece['code']} is {piece['status']};"
                        " colour is measured on glaze-fired ware"
                    )
                piece_id = int(piece["id"])
            cursor = store.conn.execute(
                "INSERT INTO colour_readings (code, target_id, glaze_id,"
                " tile_id, piece_id, l_hundredths, a_hundredths,"
                " b_hundredths, illuminant, instrument, delta_e_hundredths,"
                " verdict, measured_on, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    code,
                    target["id"] if target else None,
                    glaze["id"],
                    tile_id,
                    piece_id,
                    l_h,
                    a_h,
                    b_h,
                    illuminant,
                    instrument.strip(),
                    delta_h,
                    verdict,
                    when.isoformat(),
                    now_iso(),
                ),
            )
            reading_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"colour reading code already exists: {code}"
        ) from exc
    return get_reading(store, reading_id)


def list_readings(
    store: Store,
    *,
    glaze_ref: str = "",
    target_ref: str = "",
    verdict: str = "",
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if glaze_ref:
        clauses.append("glaze_id = ?")
        params.append(glazes.get_glaze(store, glaze_ref)["id"])
    if target_ref:
        clauses.append("target_id = ?")
        params.append(get_target(store, target_ref)["id"])
    if verdict:
        clauses.append("verdict = ?")
        params.append(require_choice(verdict, VERDICTS, "verdict"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM colour_readings{where}"  # noqa: S608
        " ORDER BY measured_on, code",
        tuple(params),
    )
    return _decorate_readings(store, rows)


def match_colour(
    store: Store,
    *,
    lightness: str | float,
    a_axis: str | float,
    b_axis: str | float,
    illuminant: str = "d65",
    limit: int = 5,
) -> list[dict[str, Any]]:
    """Rank active targets by CIEDE2000 distance from a measurement."""
    illuminant = require_choice(illuminant, ILLUMINANTS, "illuminant")
    if not 1 <= limit <= 50:
        raise ValidationError("match limit must be 1-50")
    measured: Lab = (
        parse_lab_channel(lightness, "L*", 0, 100) / 100,
        parse_lab_channel(a_axis, "a*", -128, 127) / 100,
        parse_lab_channel(b_axis, "b*", -128, 127) / 100,
    )
    ranked: list[dict[str, Any]] = []
    for target in list_targets(store, status="active"):
        if target["illuminant"] != illuminant:
            continue
        delta_h = round(delta_e_2000(measured, _lab(target)) * 100)
        ranked.append(
            {
                "target_code": target["code"],
                "name": target["name"],
                "glaze_code": target["glaze_code"],
                "delta_e_hundredths": delta_h,
                "verdict": verdict_for(delta_h, int(target["tolerance_hundredths"])),
            }
        )
    ranked.sort(key=lambda r: (int(r["delta_e_hundredths"]), str(r["target_code"])))
    return ranked[:limit]


def consistency(store: Store, glaze_ref: str | int) -> dict[str, Any]:
    """Does this glaze fire the same colour twice?"""
    glaze = glazes.get_glaze(store, glaze_ref)
    readings = list_readings(store, glaze_ref=str(glaze["id"]))
    if not readings:
        return {
            "glaze_code": glaze["code"],
            "readings": 0,
            "verdict": "unmeasured",
        }
    labs = [_lab(r) for r in readings]
    mean_lab = tuple(
        round(statistics.fmean(channel), 2) for channel in zip(*labs, strict=False)
    )
    spread = tuple(
        round(statistics.pstdev(channel), 2) if len(labs) > 1 else 0.0
        for channel in zip(*labs, strict=False)
    )
    worst = 0
    for i, first in enumerate(labs):
        for second in labs[i + 1 :]:
            worst = max(worst, round(delta_e_2000(first, second) * 100))
    drift = 0
    if len(labs) >= 4:
        half = len(labs) // 2
        early = tuple(statistics.fmean(c) for c in zip(*labs[:half], strict=False))
        late = tuple(statistics.fmean(c) for c in zip(*labs[half:], strict=False))
        drift = round(delta_e_2000(early, late) * 100)  # type: ignore[arg-type]
    if len(labs) < 3:
        verdict = "too few readings"
    elif worst <= CONSISTENCY_LIMIT_HUNDREDTHS:
        verdict = "consistent"
    else:
        verdict = "inconsistent"
    return {
        "glaze_code": glaze["code"],
        "readings": len(readings),
        "mean_lab": mean_lab,
        "spread_lab": spread,
        "worst_pair_delta_e_hundredths": worst,
        "drift_delta_e_hundredths": drift,
        "verdict": verdict,
    }


def target_report(store: Store, ref: str | int) -> dict[str, Any]:
    target = get_target(store, ref)
    readings = list_readings(store, target_ref=str(target["id"]))
    rated = [r for r in readings if r["delta_e_hundredths"] is not None]
    deltas = [int(r["delta_e_hundredths"]) for r in rated]
    by_verdict: dict[str, int] = {}
    for reading in rated:
        by_verdict[str(reading["verdict"])] = (
            by_verdict.get(str(reading["verdict"]), 0) + 1
        )
    mean_delta = round(statistics.fmean(deltas)) if deltas else None
    tolerance = int(target["tolerance_hundredths"])
    if len(rated) < 3:
        recommendation = "keep measuring: approval needs three readings"
    elif by_verdict.get("fail"):
        recommendation = "do not approve: failing readings present"
    elif mean_delta is not None and mean_delta <= tolerance:
        recommendation = "approve"
    else:
        recommendation = "do not approve: mean distance over tolerance"
    return {
        "target_code": target["code"],
        "name": target["name"],
        "glaze_code": target["glaze_code"],
        "status": target["status"],
        "tolerance_hundredths": tolerance,
        "readings": len(rated),
        "by_verdict": by_verdict,
        "mean_delta_e_hundredths": mean_delta,
        "worst_delta_e_hundredths": max(deltas) if deltas else None,
        "recommendation": recommendation,
    }


def colour_summary(store: Store) -> dict[str, Any]:
    targets = list_targets(store)
    readings = list_readings(store)
    by_verdict: dict[str, int] = {}
    for reading in readings:
        by_verdict[str(reading["verdict"])] = (
            by_verdict.get(str(reading["verdict"]), 0) + 1
        )
    rated = (
        by_verdict.get("pass", 0)
        + by_verdict.get("marginal", 0)
        + by_verdict.get("fail", 0)
    )
    return {
        "targets": len(targets),
        "active_targets": sum(1 for t in targets if t["status"] == "active"),
        "readings": len(readings),
        "by_verdict": by_verdict,
        "pass_rate_tenths": (by_verdict.get("pass", 0) * 1000 // rated if rated else 0),
    }
