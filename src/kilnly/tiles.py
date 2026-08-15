"""Glaze test tiles: proving a recipe before it touches ware.

A glaze recipe on paper is a hypothesis. A test tile is the
experiment: one clay body, a counted number of coats applied one
way, fired to a named cone in a named atmosphere, then assessed
honestly — colour, surface, defects with severities, a food-safety
verdict and a rating. Tiles may be tied to the piece they were
testing for and to the firing they rode in, so a result can always
be traced back to the conditions that produced it.

The rules keep the experiment meaningful. The target cone must lie
in the overlap of the glaze and clay ranges, otherwise the tile
tests a firing neither material was made for. Assessment is only
possible after firing, a ruined defect cannot carry a glowing
rating, and a food-safety pass cannot be claimed for a glaze that
is not food-safe. A tile passes when it rates at least seven with
no major or ruined defect and, for a food-safe glaze, a passing
food-safety verdict. Approval of a glaze for studio use is a
report over its tiles — at least one passing tile, and no
unresolved pattern of major defects — rather than a hard gate on
activation, because drafting and testing a recipe is exactly how
a glaze earns activation in the first place.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Any, cast

from . import clays, firings, glazes, pieces
from .errors import (
    CompatibilityError,
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .store import Store, grouped_rows, lookup_code_or_id, rows_by_id
from .values import (
    cone_rank,
    now_iso,
    parse_date,
    require_choice,
    require_code,
    require_range,
)

STATUSES = ("made", "bisque", "glazed", "fired", "assessed", "discarded")
APPLICATIONS = ("dip", "pour", "brush", "spray")
ATMOSPHERES = ("oxidation", "reduction", "neutral")
SURFACES = ("gloss", "satin", "matte", "crystalline", "dry")
DEFECT_KINDS = (
    "crawling",
    "pinholing",
    "crazing",
    "blistering",
    "running",
    "shivering",
    "underfired",
    "overfired",
    "other",
)
SEVERITIES = ("minor", "major", "ruined")
FOOD_SAFETY = ("pass", "fail", "untested")
PASS_RATING = 7
# A ruined surface cannot honestly rate above this, nor a major
# defect above the pass line.
RUINED_RATING_CAP = 3
MAJOR_RATING_CAP = 6


def _passed(tile: dict[str, Any]) -> bool:
    if tile["status"] != "assessed" or tile["rating"] is None:
        return False
    if int(tile["rating"]) < PASS_RATING:
        return False
    if any(d["severity"] in ("major", "ruined") for d in tile["defects"]):
        return False
    if tile["glaze_food_safe"] and tile["food_safety"] != "pass":
        return False
    return True


def add_tile(
    store: Store,
    actor: str,
    *,
    code: str,
    glaze_ref: str,
    clay_ref: str,
    piece_ref: str = "",
    coats: int = 2,
    application: str = "dip",
    target_cone: str = "",
    atmosphere: str = "oxidation",
    on: str | date | None = None,
    notes: str = "",
) -> dict[str, Any]:
    code = require_code(code, "tile code")
    coats = require_range(coats, 1, 10, "coats")
    application = require_choice(application, APPLICATIONS, "application")
    atmosphere = require_choice(atmosphere, ATMOSPHERES, "atmosphere")
    when = parse_date(on, "made date") if on else date.today()
    try:
        with store.write(actor, "tile.add", "test_tile", detail={"code": code}):
            glaze = glazes.get_glaze(store, glaze_ref)
            if glaze["status"] == "retired":
                raise TransitionError(
                    f"glaze {glaze['code']} is retired; test its successor"
                )
            clay = clays.get_clay(store, clay_ref)
            verdict = glazes.check_against_clay(store, glaze["id"], clay["id"])
            if not verdict["compatible"]:
                raise CompatibilityError(
                    f"glaze {glaze['code']} cannot mature on clay"
                    f" {clay['code']}: {verdict['warnings'][0]}"
                )
            cone = target_cone.strip() or str(verdict["common_cone_max"])
            rank = cone_rank(cone)
            low = max(int(glaze["cone_min_rank"]), int(clay["cone_min_rank"]))
            high = min(int(glaze["cone_max_rank"]), int(clay["cone_max_rank"]))
            if not low <= rank <= high:
                raise CompatibilityError(
                    f"cone {cone} is outside the glaze/clay overlap"
                    f" {verdict['common_cone_min']}-{verdict['common_cone_max']}"
                )
            piece_id: int | None = None
            if piece_ref:
                piece = pieces.get_piece(store, piece_ref)
                if int(piece["clay_id"]) != int(clay["id"]):
                    raise CompatibilityError(
                        f"piece {piece['code']} is {piece['clay_code']},"
                        f" not {clay['code']}; the tile would not"
                        " represent it"
                    )
                if piece["glaze_id"] is not None and int(piece["glaze_id"]) != int(
                    glaze["id"]
                ):
                    raise CompatibilityError(
                        f"piece {piece['code']} is glazed with"
                        f" {piece['glaze_code']}, not {glaze['code']}"
                    )
                piece_id = int(piece["id"])
            cursor = store.conn.execute(
                "INSERT INTO test_tiles (code, glaze_id, clay_id,"
                " piece_id, status, coats, application, target_cone,"
                " target_cone_rank, atmosphere, made_on, notes,"
                " created_at) VALUES (?, ?, ?, ?, 'made', ?, ?, ?, ?,"
                " ?, ?, ?, ?)",
                (
                    code,
                    glaze["id"],
                    clay["id"],
                    piece_id,
                    coats,
                    application,
                    cone,
                    rank,
                    atmosphere,
                    when.isoformat(),
                    notes.strip(),
                    now_iso(),
                ),
            )
            tile_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(exc, f"tile code already exists: {code}") from exc
    return get_tile(store, tile_id)


def _decorate_tile(
    row: dict[str, Any],
    glaze: dict[str, Any],
    clay_code: Any,
    piece_code: Any,
    firing_code: Any,
    defects: list[dict[str, Any]],
) -> dict[str, Any]:
    tile = {
        **row,
        "glaze_code": glaze["code"],
        "glaze_food_safe": bool(glaze["food_safe"]),
        "clay_code": clay_code,
        "piece_code": piece_code,
        "firing_code": firing_code,
        "defects": defects,
    }
    tile["passed"] = _passed(tile)
    return tile


def _decorate_rows(store: Store, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    glaze_rows = rows_by_id(store, "glazes", [int(row["glaze_id"]) for row in rows])
    clay_rows = rows_by_id(store, "clays", [int(row["clay_id"]) for row in rows])
    piece_rows = rows_by_id(
        store,
        "pieces",
        [int(row["piece_id"]) for row in rows if row["piece_id"] is not None],
    )
    firing_rows = rows_by_id(
        store,
        "firings",
        [int(row["firing_id"]) for row in rows if row["firing_id"] is not None],
    )
    defects = grouped_rows(
        store,
        "tile_defects",
        "tile_id",
        [int(row["id"]) for row in rows],
        frozenset({"tile_id"}),
    )
    return [
        _decorate_tile(
            row,
            glaze_rows[int(row["glaze_id"])],
            clay_rows[int(row["clay_id"])]["code"],
            (
                piece_rows[int(row["piece_id"])]["code"]
                if row["piece_id"] is not None
                else None
            ),
            (
                firing_rows[int(row["firing_id"])]["code"]
                if row["firing_id"] is not None
                else None
            ),
            # Defects read in kind order, as the per-tile query did.
            sorted(defects[int(row["id"])], key=lambda d: str(d["kind"])),
        )
        for row in rows
    ]


def get_tile(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "test_tiles", ref)
    if row is None:
        raise NotFoundError(f"test tile not found: {ref}")
    return _decorate_rows(store, [row])[0]


def list_tiles(
    store: Store,
    *,
    status: str = "",
    glaze_ref: str = "",
    clay_ref: str = "",
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, STATUSES, "tile status"))
    if glaze_ref:
        clauses.append("glaze_id = ?")
        params.append(int(glazes.get_glaze(store, glaze_ref)["id"]))
    if clay_ref:
        clauses.append("clay_id = ?")
        params.append(int(clays.get_clay(store, clay_ref)["id"]))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM test_tiles{where} ORDER BY made_on, id",  # noqa: S608
        tuple(params),
    )
    return _decorate_rows(store, rows)


def _advance(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    action: str,
    allowed: tuple[str, ...],
    target: str,
    date_column: str,
    on: str | date | None,
    extra_sql: str = "",
    extra_params: tuple[Any, ...] = (),
) -> dict[str, Any]:
    when = parse_date(on, "date") if on else date.today()
    with store.write(actor, f"tile.{action}", "test_tile"):
        tile = get_tile(store, ref)
        if tile["status"] not in allowed:
            raise TransitionError(
                f"cannot {action} a tile that is {tile['status']}"
                f" (needs {' or '.join(allowed)})"
            )
        made = parse_date(str(tile["made_on"]))
        if when < made:
            raise ValidationError(f"{action} date is before the tile was made")
        store.conn.execute(
            f"UPDATE test_tiles SET status = ?, {date_column} = ?"  # noqa: S608
            f"{extra_sql} WHERE id = ?",
            (target, when.isoformat(), *extra_params, tile["id"]),
        )
    return get_tile(store, int(tile["id"]))


def bisque_tile(
    store: Store, actor: str, ref: str | int, *, on: str | date | None = None
) -> dict[str, Any]:
    return _advance(
        store,
        actor,
        ref,
        action="bisque",
        allowed=("made",),
        target="bisque",
        date_column="bisque_on",
        on=on,
    )


def glaze_tile(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    coats: int = 0,
    application: str = "",
    on: str | date | None = None,
) -> dict[str, Any]:
    """Apply the glaze; coat count and method may be corrected here."""
    extra_sql = ""
    extra_params: tuple[Any, ...] = ()
    if coats:
        extra_sql += ", coats = ?"
        extra_params += (require_range(coats, 1, 10, "coats"),)
    if application:
        extra_sql += ", application = ?"
        extra_params += (require_choice(application, APPLICATIONS, "application"),)
    return _advance(
        store,
        actor,
        ref,
        action="glaze",
        allowed=("bisque",),
        target="glazed",
        date_column="glazed_on",
        on=on,
        extra_sql=extra_sql,
        extra_params=extra_params,
    )


def fire_tile(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    firing_ref: str = "",
    atmosphere: str = "",
    on: str | date | None = None,
) -> dict[str, Any]:
    extra_sql = ""
    extra_params: tuple[Any, ...] = ()
    if atmosphere:
        extra_sql += ", atmosphere = ?"
        extra_params += (require_choice(atmosphere, ATMOSPHERES, "atmosphere"),)
    if firing_ref:
        firing = firings.get_firing(store, firing_ref)
        if firing["status"] in ("failed", "aborted"):
            raise TransitionError(
                f"firing {firing['code']} {firing['status']}; a tile"
                " cannot be recorded as fired in it"
            )
        extra_sql += ", firing_id = ?"
        extra_params += (int(firing["id"]),)
    return _advance(
        store,
        actor,
        ref,
        action="fire",
        allowed=("glazed",),
        target="fired",
        date_column="fired_on",
        on=on,
        extra_sql=extra_sql,
        extra_params=extra_params,
    )


def assess_tile(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    rating: int,
    colour: str = "",
    surface: str = "",
    food_safety: str = "untested",
    defects: list[tuple[str, str]] | None = None,
    on: str | date | None = None,
    notes: str = "",
) -> dict[str, Any]:
    """Record the verdict on a fired tile, defects and all."""
    rating = require_range(rating, 1, 10, "rating")
    food_safety = require_choice(food_safety, FOOD_SAFETY, "food safety")
    if surface:
        surface = require_choice(surface, SURFACES, "surface")
    parsed: list[tuple[str, str]] = []
    seen: set[str] = set()
    for kind, severity in defects or []:
        kind = require_choice(kind, DEFECT_KINDS, "defect kind")
        severity = require_choice(severity, SEVERITIES, "defect severity")
        if kind in seen:
            raise ValidationError(f"defect listed twice: {kind}")
        seen.add(kind)
        parsed.append((kind, severity))
    severities = {severity for _, severity in parsed}
    if "ruined" in severities and rating > RUINED_RATING_CAP:
        raise ValidationError(f"a ruined defect caps the rating at {RUINED_RATING_CAP}")
    if "major" in severities and rating > MAJOR_RATING_CAP:
        raise ValidationError(f"a major defect caps the rating at {MAJOR_RATING_CAP}")
    when = parse_date(on, "assessment date") if on else date.today()
    with store.write(actor, "tile.assess", "test_tile"):
        tile = get_tile(store, ref)
        if tile["status"] != "fired":
            raise TransitionError(
                f"tile {tile['code']} is {tile['status']}; assessment"
                " is only possible after firing"
            )
        if when < parse_date(str(tile["fired_on"])):
            raise ValidationError("assessment date is before the firing date")
        if food_safety == "pass" and not tile["glaze_food_safe"]:
            raise CompatibilityError(
                f"glaze {tile['glaze_code']} is not food-safe; a tile"
                " cannot pass it for food use"
            )
        for kind, severity in parsed:
            store.conn.execute(
                "INSERT INTO tile_defects (tile_id, kind, severity,"
                " created_at) VALUES (?, ?, ?, ?)",
                (tile["id"], kind, severity, now_iso()),
            )
        store.conn.execute(
            "UPDATE test_tiles SET status = 'assessed', assessed_on = ?,"
            " colour = ?, surface = ?, food_safety = ?, rating = ?,"
            " notes = CASE WHEN ? = '' THEN notes ELSE ? END"
            " WHERE id = ?",
            (
                when.isoformat(),
                colour.strip(),
                surface,
                food_safety,
                rating,
                notes.strip(),
                notes.strip(),
                tile["id"],
            ),
        )
    return get_tile(store, int(tile["id"]))


def discard_tile(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    note: str,
    on: str | date | None = None,
) -> dict[str, Any]:
    if not note.strip():
        raise ValidationError("discarding a tile needs a note saying why")
    return _advance(
        store,
        actor,
        ref,
        action="discard",
        allowed=("made", "bisque", "glazed", "fired", "assessed"),
        target="discarded",
        date_column="discarded_on",
        on=on,
        extra_sql=", discard_note = ?",
        extra_params=(note.strip(),),
    )


# ---------------------------------------------------------------- reports


def compare_tiles(store: Store, glaze_ref: str) -> dict[str, Any]:
    """Every assessed tile for a glaze, best first, grouped by clay."""
    glaze = glazes.get_glaze(store, glaze_ref)
    assessed = [
        tile
        for tile in list_tiles(store, glaze_ref=str(glaze["id"]))
        if tile["status"] == "assessed"
    ]
    assessed.sort(key=lambda t: (-int(t["rating"]), str(t["code"])))
    by_clay: dict[str, dict[str, Any]] = {}
    by_cone: dict[str, dict[str, Any]] = {}
    for tile in assessed:
        for bucket_map, key in (
            (by_clay, str(tile["clay_code"])),
            (by_cone, str(tile["target_cone"])),
        ):
            bucket = bucket_map.setdefault(
                key, {"tiles": 0, "passed": 0, "rating_total": 0}
            )
            bucket["tiles"] += 1
            bucket["passed"] += int(bool(tile["passed"]))
            bucket["rating_total"] += int(tile["rating"])
    for bucket_map in (by_clay, by_cone):
        for bucket in bucket_map.values():
            bucket["average_rating"] = round(
                bucket["rating_total"] / bucket["tiles"], 2
            )
            del bucket["rating_total"]
    return {
        "glaze_code": glaze["code"],
        "assessed": len(assessed),
        "passed": sum(1 for tile in assessed if tile["passed"]),
        "tiles": assessed,
        "by_clay": by_clay,
        "by_cone": by_cone,
    }


def best_tile(
    store: Store, glaze_ref: str, *, clay_ref: str = ""
) -> dict[str, Any] | None:
    """The highest-rated passing tile, optionally on one clay body."""
    comparison = compare_tiles(store, glaze_ref)
    clay_code = clays.get_clay(store, clay_ref)["code"] if clay_ref else ""
    for tile in comparison["tiles"]:
        if tile["passed"] and (not clay_code or tile["clay_code"] == clay_code):
            return cast(dict[str, Any], tile)
    return None


def untested_glazes(store: Store) -> list[dict[str, Any]]:
    """Draft/active glazes with no passing tile behind them yet."""
    report = []
    for glaze in glazes.list_glazes(store):
        if glaze["status"] == "retired":
            continue
        tiles = list_tiles(store, glaze_ref=str(glaze["id"]))
        assessed = [t for t in tiles if t["status"] == "assessed"]
        if any(t["passed"] for t in assessed):
            continue
        report.append(
            {
                "glaze_code": glaze["code"],
                "status": glaze["status"],
                "food_safe": bool(glaze["food_safe"]),
                "tiles": len(tiles),
                "assessed": len(assessed),
                "best_rating": max((int(t["rating"]) for t in assessed), default=None),
            }
        )
    return report


def defect_rates(store: Store, *, glaze_ref: str = "") -> list[dict[str, Any]]:
    """How often each defect appears among assessed tiles."""
    assessed = [
        tile
        for tile in list_tiles(store, glaze_ref=glaze_ref)
        if tile["status"] == "assessed"
    ]
    total = len(assessed)
    report = []
    for kind in DEFECT_KINDS:
        hits = [
            defect
            for tile in assessed
            for defect in tile["defects"]
            if defect["kind"] == kind
        ]
        if not hits:
            continue
        report.append(
            {
                "kind": kind,
                "tiles": len(hits),
                "assessed": total,
                "rate_tenths": len(hits) * 1000 // total if total else 0,
                "major_or_worse": sum(
                    1 for d in hits if d["severity"] in ("major", "ruined")
                ),
            }
        )
    return sorted(report, key=lambda row: (-int(row["tiles"]), str(row["kind"])))


def glaze_approval(store: Store, glaze_ref: str) -> dict[str, Any]:
    """Recommendation: is this glaze proven enough for studio ware?"""
    glaze = glazes.get_glaze(store, glaze_ref)
    comparison = compare_tiles(store, str(glaze["id"]))
    reasons: list[str] = []
    approved = comparison["passed"] > 0
    if not comparison["assessed"]:
        reasons.append("no assessed test tile yet")
    elif not approved:
        reasons.append(
            "no passing tile (rating 7+, no major defect"
            + (", food-safety pass" if glaze["food_safe"] else "")
            + ")"
        )
    rates = defect_rates(store, glaze_ref=str(glaze["id"]))
    for rate in rates:
        if int(rate["major_or_worse"]) and int(rate["rate_tenths"]) >= 500:
            approved = False
            reasons.append(
                f"{rate['kind']} is major on at least half the" " assessed tiles"
            )
    if approved:
        best = best_tile(store, str(glaze["id"]))
        reasons.append(
            f"proven by tile {best['code'] if best else '?'}"
            f" on {best['clay_code'] if best else '?'}"
            f" at cone {best['target_cone'] if best else '?'}"
        )
    return {
        "glaze_code": glaze["code"],
        "status": glaze["status"],
        "approved": approved,
        "assessed": comparison["assessed"],
        "passed": comparison["passed"],
        "reasons": reasons,
    }
