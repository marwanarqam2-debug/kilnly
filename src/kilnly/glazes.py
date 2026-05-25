"""Glazes: recipes, batch scaling and compatibility rules.

A glaze starts as a draft recipe. Ingredients are percentages in
tenths; the recipe may only be activated when they sum to exactly
100.0%, because a recipe that sums to 97% is a different glaze than
the one on the test tile. Active recipes are immutable — change one
by retiring it and drafting its successor, so ware already glazed
keeps pointing at the recipe it was actually fired with.

Compatibility is checked against clay bodies (cone overlap,
food-safety in practice) and across layered glazes (a common cone,
and a food-safe top layer for food ware). Batch scaling uses
largest-remainder rounding so ingredient weights always sum to the
requested batch weight to the gram.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from . import clays
from .errors import (
    CompatibilityError,
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .store import Store, lookup_code_or_id
from .values import (
    cone_label,
    cone_rank,
    format_tenths,
    now_iso,
    parse_tenths,
    require_choice,
    require_code,
    require_range,
    require_text,
)

FINISHES = ("gloss", "satin", "matte", "crystalline")
ROLES = ("base", "flux", "colorant", "opacifier", "stiffener")
STATUSES = ("draft", "active", "retired")
FULL_RECIPE_TENTHS = 1000
# Above this absorption a body stays porous enough that a food-safe
# glaze over it is not food-safe ware in practice.
FOOD_SAFE_ABSORPTION_TENTHS = 30


def add_glaze(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    cone_min: str,
    cone_max: str,
    finish: str = "gloss",
    food_safe: bool = False,
    notes: str = "",
) -> dict[str, Any]:
    code = require_code(code, "glaze code")
    name = require_text(name, "glaze name")
    min_rank = cone_rank(cone_min)
    max_rank = cone_rank(cone_max)
    if min_rank > max_rank:
        raise ValidationError(
            f"cone range is inverted: {cone_min} fires hotter than {cone_max}"
        )
    finish = require_choice(finish, FINISHES, "glaze finish")
    try:
        with store.write(actor, "glaze.add", "glaze", detail={"code": code}):
            cursor = store.conn.execute(
                "INSERT INTO glazes (code, name, cone_min, cone_max,"
                " cone_min_rank, cone_max_rank, finish, food_safe, status,"
                " notes, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'draft', ?, ?)",
                (
                    code,
                    name,
                    cone_min.strip(),
                    cone_max.strip(),
                    min_rank,
                    max_rank,
                    finish,
                    int(food_safe),
                    notes.strip(),
                    now_iso(),
                ),
            )
            glaze_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(exc, f"glaze code already exists: {code}") from exc
    return get_glaze(store, glaze_id)


def get_glaze(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "glazes", ref)
    if row is None:
        raise NotFoundError(f"glaze not found: {ref}")
    ingredients = store.all(
        "SELECT * FROM glaze_ingredients WHERE glaze_id = ?"
        " ORDER BY pct_tenths DESC, material",
        (row["id"],),
    )
    return _decorate(row, ingredients)


def _decorate(row: dict[str, Any], ingredients: list[dict[str, Any]]) -> dict[str, Any]:
    total = sum(int(i["pct_tenths"]) for i in ingredients)
    return {**row, "ingredients": ingredients, "recipe_tenths": total}


def list_glazes(
    store: Store, *, status: str = "", cone: str = "", food_safe: bool = False
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, STATUSES, "glaze status"))
    if cone:
        rank = cone_rank(cone)
        clauses.append("cone_min_rank <= ? AND cone_max_rank >= ?")
        params.extend([rank, rank])
    if food_safe:
        clauses.append("food_safe = 1")
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM glazes{where} ORDER BY cone_min_rank, code",  # noqa: S608
        tuple(params),
    )
    ingredients: dict[int, list[dict[str, Any]]] = {}
    if rows:
        marks = ", ".join("?" for _ in rows)
        for ingredient in store.all(
            "SELECT * FROM glaze_ingredients"  # noqa: S608
            f" WHERE glaze_id IN ({marks})"
            " ORDER BY pct_tenths DESC, material",
            tuple(int(row["id"]) for row in rows),
        ):
            ingredients.setdefault(int(ingredient["glaze_id"]), []).append(ingredient)
    return [_decorate(row, ingredients.get(int(row["id"]), [])) for row in rows]


def _require_draft(glaze: dict[str, Any], action: str) -> None:
    if glaze["status"] != "draft":
        raise TransitionError(
            f"cannot {action} a {glaze['status']} glaze recipe;"
            " retire it and draft a successor"
        )


def add_ingredient(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    material: str,
    pct: str | float,
    role: str = "base",
) -> dict[str, Any]:
    material = require_text(material, "ingredient material")
    pct_tenths = require_range(
        parse_tenths(pct, "ingredient percent"), 1, 1000, "ingredient percent"
    )
    role = require_choice(role, ROLES, "ingredient role")
    try:
        with store.write(actor, "glaze.add_ingredient", "glaze"):
            glaze = get_glaze(store, ref)
            _require_draft(glaze, "edit")
            if glaze["recipe_tenths"] + pct_tenths > FULL_RECIPE_TENTHS:
                raise ValidationError(
                    "recipe would exceed 100.0% (currently"
                    f" {format_tenths(int(glaze['recipe_tenths']))})"
                )
            store.conn.execute(
                "INSERT INTO glaze_ingredients"
                " (glaze_id, material, pct_tenths, role) VALUES (?, ?, ?, ?)",
                (glaze["id"], material, pct_tenths, role),
            )
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"ingredient already in recipe: {material}"
        ) from exc
    return get_glaze(store, glaze["id"])


def remove_ingredient(
    store: Store, actor: str, ref: str | int, *, material: str
) -> dict[str, Any]:
    material = require_text(material, "ingredient material")
    with store.write(actor, "glaze.remove_ingredient", "glaze"):
        glaze = get_glaze(store, ref)
        _require_draft(glaze, "edit")
        cursor = store.conn.execute(
            "DELETE FROM glaze_ingredients WHERE glaze_id = ? AND material = ?",
            (glaze["id"], material),
        )
        if cursor.rowcount == 0:
            raise NotFoundError(f"ingredient not in {glaze['code']}: {material}")
    return get_glaze(store, glaze["id"])


def activate_glaze(store: Store, actor: str, ref: str | int) -> dict[str, Any]:
    with store.write(actor, "glaze.activate", "glaze"):
        glaze = get_glaze(store, ref)
        _require_draft(glaze, "activate")
        if glaze["recipe_tenths"] != FULL_RECIPE_TENTHS:
            raise TransitionError(
                "recipe must sum to 100.0% before activation (currently"
                f" {format_tenths(int(glaze['recipe_tenths']))})"
            )
        store.conn.execute(
            "UPDATE glazes SET status = 'active' WHERE id = ?", (glaze["id"],)
        )
    return get_glaze(store, glaze["id"])


def retire_glaze(store: Store, actor: str, ref: str | int) -> dict[str, Any]:
    with store.write(actor, "glaze.retire", "glaze"):
        glaze = get_glaze(store, ref)
        if glaze["status"] == "retired":
            raise TransitionError(f"glaze {glaze['code']} is already retired")
        store.conn.execute(
            "UPDATE glazes SET status = 'retired' WHERE id = ?", (glaze["id"],)
        )
    return get_glaze(store, glaze["id"])


def require_active(store: Store, ref: str | int) -> dict[str, Any]:
    glaze = get_glaze(store, ref)
    if glaze["status"] != "active":
        raise TransitionError(f"glaze {glaze['code']} is {glaze['status']}, not active")
    return glaze


def scale_batch(store: Store, ref: str | int, *, total_grams: int) -> dict[str, Any]:
    """Ingredient weights for a batch, summing exactly to total_grams."""
    if total_grams <= 0:
        raise ValidationError("batch weight must be positive")
    glaze = get_glaze(store, ref)
    if glaze["recipe_tenths"] != FULL_RECIPE_TENTHS:
        raise TransitionError(
            "only a complete 100.0% recipe can be scaled (currently"
            f" {format_tenths(int(glaze['recipe_tenths']))})"
        )
    exact = [
        (ingredient, total_grams * int(ingredient["pct_tenths"]) / 1000.0)
        for ingredient in glaze["ingredients"]
    ]
    weights = {int(i["id"]): int(value) for i, value in exact}
    remainder = total_grams - sum(weights.values())
    by_fraction = sorted(exact, key=lambda pair: pair[1] - int(pair[1]), reverse=True)
    for ingredient, _ in by_fraction[:remainder]:
        weights[int(ingredient["id"])] += 1
    lines = [
        {
            "material": ingredient["material"],
            "role": ingredient["role"],
            "pct_tenths": ingredient["pct_tenths"],
            "grams": weights[int(ingredient["id"])],
        }
        for ingredient in glaze["ingredients"]
    ]
    return {
        "glaze_code": glaze["code"],
        "total_grams": total_grams,
        "lines": lines,
    }


def check_against_clay(
    store: Store, glaze_ref: str | int, clay_ref: str | int
) -> dict[str, Any]:
    """Cone and food-safety verdict for a glaze over a clay body."""
    glaze = get_glaze(store, glaze_ref)
    clay = clays.get_clay(store, clay_ref)
    overlap_low = max(int(glaze["cone_min_rank"]), int(clay["cone_min_rank"]))
    overlap_high = min(int(glaze["cone_max_rank"]), int(clay["cone_max_rank"]))
    warnings: list[str] = []
    compatible = overlap_low <= overlap_high
    if not compatible:
        warnings.append(
            f"no common cone: glaze matures {glaze['cone_min']}-"
            f"{glaze['cone_max']}, clay matures {clay['cone_min']}-"
            f"{clay['cone_max']}"
        )
    else:
        if int(glaze["cone_max_rank"]) > int(clay["cone_max_rank"]):
            warnings.append(
                "glaze range runs hotter than the clay; firing to the"
                " top of the glaze range risks bloating the body"
            )
        if int(glaze["cone_min_rank"]) < int(clay["cone_min_rank"]):
            warnings.append(
                "glaze melts below the clay's range; underfired ware"
                " will stay porous under a sealed surface"
            )
    food_safe_in_practice = bool(glaze["food_safe"]) and (
        int(clay["absorption_tenths"]) <= FOOD_SAFE_ABSORPTION_TENTHS
    )
    if glaze["food_safe"] and not food_safe_in_practice:
        warnings.append(
            "glaze is food-safe but the body absorbs"
            f" {format_tenths(int(clay['absorption_tenths']))}; ware is"
            " not food-safe in practice"
        )
    return {
        "glaze_code": glaze["code"],
        "clay_code": clay["code"],
        "compatible": compatible,
        "common_cone_min": cone_label(overlap_low) if compatible else None,
        "common_cone_max": cone_label(overlap_high) if compatible else None,
        "food_safe_in_practice": food_safe_in_practice,
        "warnings": warnings,
    }


def check_layers(
    store: Store,
    refs: list[str],
    *,
    cone: str = "",
    food_ware: bool = False,
) -> dict[str, Any]:
    """Validate a stack of layered glazes, bottom layer first."""
    if len(refs) < 2:
        raise ValidationError("layering needs at least two glazes")
    layers = [require_active(store, ref) for ref in refs]
    low = max(int(layer["cone_min_rank"]) for layer in layers)
    high = min(int(layer["cone_max_rank"]) for layer in layers)
    warnings: list[str] = []
    compatible = low <= high
    if not compatible:
        warnings.append("layers share no common cone")
    if cone:
        rank = cone_rank(cone)
        if compatible and not low <= rank <= high:
            compatible = False
            warnings.append(
                f"cone {cone} is outside the layers' common range"
                f" {cone_label(low)}-{cone_label(high)}"
            )
    top = layers[-1]
    if food_ware and not top["food_safe"]:
        compatible = False
        warnings.append(
            f"top layer {top['code']} is not food-safe; food ware needs"
            " a food-safe surface layer"
        )
    finishes = [str(layer["finish"]) for layer in layers]
    if finishes.count("crystalline") > 1:
        warnings.append(
            "more than one crystalline layer usually muddies crystal growth"
        )
    return {
        "layers": [str(layer["code"]) for layer in layers],
        "compatible": compatible,
        "common_cone_min": cone_label(low) if low <= high else None,
        "common_cone_max": cone_label(high) if low <= high else None,
        "warnings": warnings,
    }


def require_compatible(
    store: Store, glaze_ref: str | int, clay_ref: str | int
) -> dict[str, Any]:
    verdict = check_against_clay(store, glaze_ref, clay_ref)
    if not verdict["compatible"]:
        raise CompatibilityError(
            f"glaze {verdict['glaze_code']} cannot mature on clay"
            f" {verdict['clay_code']}: {verdict['warnings'][0]}"
        )
    return verdict
