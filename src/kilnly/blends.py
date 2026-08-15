"""Glaze blend experiments: line blends and triaxial grids.

A new glaze rarely arrives by inspiration; it arrives by a grid of
test tiles. Two classic experiments cover most studio development:

- A *line blend* walks one additive (an oxide, an opacifier, a
  second glaze material) through a proven base glaze from a low
  percentage to a high one in equal steps, so the point where the
  colour breaks or the surface turns matte is visible on one shelf.
- A *triaxial blend* mixes three corner materials in every
  combination on a triangular grid -- divisions of four give the
  classic fifteen tiles -- so flux, glass-former and stiffener can
  be balanced against each other in a single firing.

The rules that keep an experiment honest:

- The base glaze of a line blend must be active, the clay must
  cover the firing cone, and a line blend's cone must sit inside
  the base glaze's range; tiles fired outside the range they claim
  to explore prove nothing.
- Every point's percentages sum to exactly 100.0% in integer
  tenths, generated at creation and immutable afterwards, so the
  tile labelled A60-B30-C10 is the recipe that was mixed.
- Points carry a planned batch weight and the exact gram split of
  their materials (largest-remainder, summing to the gram), because
  a 100 g test batch weighed to 97 g is a different experiment.
- Lifecycle is planned -> mixed -> fired -> assessed, with
  abandonment possible before assessment completes. A point can
  only be assessed after firing, with a 1-5 rating, a surface and
  optional defect notes; assessing the last point closes the
  experiment automatically.
- Promotion turns a winning point (rating four or five) into a
  real draft glaze recipe exactly once: a line point scales the
  base recipe down by the additive share and adds the additive,
  a triaxial point becomes its three corner materials. The draft
  is never food-safe by assumption -- that claim needs its own
  testing -- and it still has to be activated through the normal
  recipe gate.
- Reports rank assessed points, find the best region of a triaxial
  grid (the centroid of the top-rated points), and summarise how
  much of the studio's experiment shelf is still unassessed.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Any

from . import clays, glazes
from .errors import (
    ConflictError,
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .store import Store, grouped_rows, lookup_code_or_id, rows_by_id
from .values import (
    cone_rank,
    format_tenths,
    now_iso,
    parse_date,
    parse_tenths,
    require_choice,
    require_code,
    require_range,
    require_text,
)

KINDS = ("line", "triaxial")
STATUSES = ("planned", "mixed", "fired", "assessed", "abandoned")
SURFACES = ("gloss", "satin", "matte", "dry", "crawled", "blistered", "runny")
DEFECTS = ("crazing", "shivering", "pinholing", "crawling", "bloating", "running")
FULL_TENTHS = 1000
PROMOTE_MIN_RATING = 4


def line_points(from_tenths: int, to_tenths: int, steps: int) -> list[tuple[int, int]]:
    """(additive, base) tenths per line-blend point, evenly spaced.

    Spacing is computed in exact tenths with the remainder spread
    over the early steps, so the first point is exactly ``from``
    and the last exactly ``to``.
    """
    if steps < 2:
        raise ValidationError("a line blend needs at least two steps")
    points: list[tuple[int, int]] = []
    for index in range(steps):
        additive = from_tenths + round((to_tenths - from_tenths) * index / (steps - 1))
        points.append((additive, FULL_TENTHS - additive))
    return points


def triaxial_points(divisions: int) -> list[tuple[int, int, int]]:
    """(a, b, c) tenths for every point of a triangular grid.

    Divisions of four give fifteen points at 25% steps; every
    triple sums to exactly 100.0%.
    """
    if divisions < 1:
        raise ValidationError("a triaxial blend needs at least one division")
    points: list[tuple[int, int, int]] = []
    for a_steps in range(divisions, -1, -1):
        for b_steps in range(divisions - a_steps, -1, -1):
            a = round(FULL_TENTHS * a_steps / divisions)
            b = round(FULL_TENTHS * b_steps / divisions)
            points.append((a, b, FULL_TENTHS - a - b))
    return points


def gram_split(tenths: list[int], total_grams: int) -> list[int]:
    """Largest-remainder gram weights summing exactly to the batch."""
    if total_grams <= 0:
        raise ValidationError("batch weight must be positive")
    raw = [total_grams * share / FULL_TENTHS for share in tenths]
    grams = [int(value) for value in raw]
    shortfall = total_grams - sum(grams)
    order = sorted(range(len(tenths)), key=lambda i: raw[i] - grams[i], reverse=True)
    for index in order[:shortfall]:
        grams[index] += 1
    return grams


def _point_label(kind: str, index: int, shares: tuple[int, ...]) -> str:
    if kind == "line":
        return f"L{index + 1:02d}"
    a, b, c = shares
    return f"A{a // 10}-B{b // 10}-C{c // 10}"


def _decorate_point(row: dict[str, Any]) -> dict[str, Any]:
    shares = [int(row["a_tenths"]), int(row["b_tenths"]), int(row["c_tenths"])]
    return {
        **row,
        "shares_tenths": shares,
        "grams": gram_split(shares, int(row["batch_grams"])),
    }


def _decorate(
    row: dict[str, Any],
    points: list[dict[str, Any]],
    base_code: Any,
    clay_code: Any,
) -> dict[str, Any]:
    assessed = [p for p in points if p["rating"] is not None]
    best = None
    if assessed:
        best = max(assessed, key=lambda p: (int(p["rating"]), -int(p["id"])))
    return {
        **row,
        "base_glaze_code": base_code,
        "clay_code": clay_code,
        "points": points,
        "point_count": len(points),
        "assessed_count": len(assessed),
        "best_point": best["label"] if best else None,
        "best_rating": int(best["rating"]) if best else None,
    }


def _decorate_rows(store: Store, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not rows:
        return []
    ids = [int(row["id"]) for row in rows]
    point_rows = grouped_rows(
        store, "blend_points", "experiment_id", ids, frozenset({"experiment_id"})
    )
    glaze_rows = rows_by_id(
        store,
        "glazes",
        [int(row["base_glaze_id"]) for row in rows if row["base_glaze_id"] is not None],
    )
    clay_rows = rows_by_id(store, "clays", [int(row["clay_id"]) for row in rows])
    return [
        _decorate(
            row,
            [_decorate_point(p) for p in point_rows[int(row["id"])]],
            (
                glaze_rows[int(row["base_glaze_id"])]["code"]
                if row["base_glaze_id"] is not None
                else None
            ),
            clay_rows[int(row["clay_id"])]["code"],
        )
        for row in rows
    ]


def get_experiment(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "blend_experiments", ref)
    if row is None:
        raise NotFoundError(f"blend experiment not found: {ref}")
    return _decorate_rows(store, [row])[0]


def add_experiment(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str,
    clay_ref: str | int,
    cone: str,
    material_a: str,
    material_b: str = "",
    material_c: str = "",
    base_glaze_ref: str | int = "",
    from_pct: str | float = 0,
    to_pct: str | float = 0,
    steps: int = 11,
    divisions: int = 4,
    batch_grams: int = 100,
) -> dict[str, Any]:
    code = require_code(code, "blend experiment code")
    name = require_text(name, "experiment name")
    kind = require_choice(kind, KINDS, "blend kind")
    cone = require_text(cone, "cone")
    rank = cone_rank(cone)
    material_a = require_text(material_a, "material A")
    batch_grams = require_range(batch_grams, 10, 5000, "batch grams")
    from_tenths = to_tenths = 0
    shares: list[tuple[int, int, int]]
    if kind == "line":
        steps = require_range(steps, 2, 21, "line steps")
        from_tenths = require_range(
            parse_tenths(from_pct, "from percent"), 0, 999, "from percent"
        )
        to_tenths = require_range(
            parse_tenths(to_pct, "to percent"), 1, 1000, "to percent"
        )
        if from_tenths >= to_tenths:
            raise ValidationError(
                "line blend must walk upward:"
                f" {format_tenths(from_tenths)} to {format_tenths(to_tenths)}"
                " goes nowhere"
            )
        if base_glaze_ref == "":
            raise ValidationError("a line blend needs a base glaze")
        shares = [(a, b, 0) for a, b in line_points(from_tenths, to_tenths, steps)]
        material_b = material_c = ""
        divisions = 0
    else:
        divisions = require_range(divisions, 2, 10, "triaxial divisions")
        material_b = require_text(material_b, "material B")
        material_c = require_text(material_c, "material C")
        lowered = {material_a.lower(), material_b.lower(), material_c.lower()}
        if len(lowered) != 3:
            raise ValidationError("triaxial corners must be three materials")
        if base_glaze_ref != "":
            raise ValidationError(
                "a triaxial blend mixes three materials, not a base glaze"
            )
        shares = triaxial_points(divisions)
        steps = 0
    try:
        with store.write(actor, "blend.add", "blend_experiment", detail={"code": code}):
            clay = clays.get_clay(store, clay_ref)
            if clay["status"] != "active":
                raise TransitionError(f"clay {clay['code']} is discontinued")
            if not clays.covers_cone(clay, cone):
                raise ValidationError(
                    f"clay {clay['code']} matures at cone"
                    f" {clay['cone_min']}-{clay['cone_max']}, not cone {cone}"
                )
            base_id = None
            if kind == "line":
                base = glazes.require_active(store, base_glaze_ref)
                if not base["cone_min_rank"] <= rank <= base["cone_max_rank"]:
                    raise ValidationError(
                        f"base glaze {base['code']} fires cone"
                        f" {base['cone_min']}-{base['cone_max']}, not cone {cone}"
                    )
                if any(
                    str(i["material"]).lower() == material_a.lower()
                    for i in base["ingredients"]
                ):
                    raise ConflictError(
                        f"{material_a} is already in {base['code']};"
                        " a line blend varies something new"
                    )
                base_id = int(base["id"])
            cursor = store.conn.execute(
                "INSERT INTO blend_experiments (code, name, kind,"
                " base_glaze_id, clay_id, cone, cone_rank, material_a,"
                " material_b, material_c, from_tenths, to_tenths, steps,"
                " divisions, batch_grams, status, fired_on, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,"
                " 'planned', NULL, ?)",
                (
                    code,
                    name,
                    kind,
                    base_id,
                    clay["id"],
                    cone,
                    rank,
                    material_a,
                    material_b,
                    material_c,
                    from_tenths,
                    to_tenths,
                    steps,
                    divisions,
                    batch_grams,
                    now_iso(),
                ),
            )
            experiment_id = int(cursor.lastrowid or 0)
            for index, share in enumerate(shares):
                store.conn.execute(
                    "INSERT INTO blend_points (experiment_id, label,"
                    " a_tenths, b_tenths, c_tenths, batch_grams, rating,"
                    " surface, colour_note, defects, assessed_on,"
                    " promoted_glaze_id)"
                    " VALUES (?, ?, ?, ?, ?, ?, NULL, '', '', '', NULL, NULL)",
                    (
                        experiment_id,
                        _point_label(kind, index, share),
                        share[0],
                        share[1],
                        share[2],
                        batch_grams,
                    ),
                )
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"blend experiment code already exists: {code}"
        ) from exc
    return get_experiment(store, experiment_id)


def list_experiments(
    store: Store, *, status: str = "", kind: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, STATUSES, "experiment status"))
    if kind:
        clauses.append("kind = ?")
        params.append(require_choice(kind, KINDS, "blend kind"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM blend_experiments{where} ORDER BY code",  # noqa: S608
        tuple(params),
    )
    return _decorate_rows(store, rows)


def _transition(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    action: str,
    allowed: tuple[str, ...],
    target: str,
    fired_on: date | None = None,
) -> dict[str, Any]:
    with store.write(actor, f"blend.{action}", "blend_experiment"):
        experiment = get_experiment(store, ref)
        if experiment["status"] not in allowed:
            raise TransitionError(
                f"experiment {experiment['code']} is {experiment['status']};"
                f" cannot {action} it now"
            )
        if fired_on is not None:
            store.conn.execute(
                "UPDATE blend_experiments SET status = ?, fired_on = ?" " WHERE id = ?",
                (target, fired_on.isoformat(), experiment["id"]),
            )
        else:
            store.conn.execute(
                "UPDATE blend_experiments SET status = ? WHERE id = ?",
                (target, experiment["id"]),
            )
    return get_experiment(store, ref)


def mark_mixed(store: Store, actor: str, ref: str | int) -> dict[str, Any]:
    return _transition(
        store, actor, ref, action="mix", allowed=("planned",), target="mixed"
    )


def mark_fired(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    on: str | date | None = None,
) -> dict[str, Any]:
    when = parse_date(on, "fired date") if on else date.today()
    return _transition(
        store,
        actor,
        ref,
        action="fire",
        allowed=("mixed",),
        target="fired",
        fired_on=when,
    )


def abandon(store: Store, actor: str, ref: str | int) -> dict[str, Any]:
    return _transition(
        store,
        actor,
        ref,
        action="abandon",
        allowed=("planned", "mixed", "fired"),
        target="abandoned",
    )


def _get_point(experiment: dict[str, Any], label: str) -> dict[str, Any]:
    wanted = require_text(label, "point label").upper()
    points: list[dict[str, Any]] = experiment["points"]
    for point in points:
        if str(point["label"]).upper() == wanted:
            return point
    raise NotFoundError(f"experiment {experiment['code']} has no point {label}")


def assess_point(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    label: str,
    rating: int,
    surface: str,
    colour_note: str = "",
    defects: str = "",
    on: str | date | None = None,
) -> dict[str, Any]:
    rating = require_range(int(rating), 1, 5, "rating")
    surface = require_choice(surface, SURFACES, "surface")
    defect_list = [d.strip().lower() for d in defects.split(",") if d.strip()]
    for defect in defect_list:
        require_choice(defect, DEFECTS, "defect")
    when = parse_date(on, "assessed date") if on else date.today()
    with store.write(actor, "blend.assess", "blend_experiment"):
        experiment = get_experiment(store, ref)
        if experiment["status"] not in ("fired", "assessed"):
            raise TransitionError(
                f"experiment {experiment['code']} is {experiment['status']};"
                " points are assessed after firing"
            )
        point = _get_point(experiment, label)
        if point["rating"] is not None:
            raise ConflictError(
                f"point {point['label']} is already assessed;"
                " the first reading stands"
            )
        if experiment["fired_on"] and when < parse_date(
            str(experiment["fired_on"]), "fired date"
        ):
            raise ValidationError("a point cannot be assessed before firing")
        store.conn.execute(
            "UPDATE blend_points SET rating = ?, surface = ?,"
            " colour_note = ?, defects = ?, assessed_on = ? WHERE id = ?",
            (
                rating,
                surface,
                colour_note.strip(),
                ",".join(defect_list),
                when.isoformat(),
                point["id"],
            ),
        )
        remaining = store.one(
            "SELECT COUNT(*) AS n FROM blend_points"
            " WHERE experiment_id = ? AND rating IS NULL",
            (experiment["id"],),
        )
        if remaining is not None and int(remaining["n"]) == 0:
            store.conn.execute(
                "UPDATE blend_experiments SET status = 'assessed'" " WHERE id = ?",
                (experiment["id"],),
            )
    return get_experiment(store, ref)


def _scaled_recipe(
    experiment: dict[str, Any], point: dict[str, Any], store: Store
) -> list[tuple[str, int, str]]:
    """Ingredient (material, tenths, role) rows for a promoted point."""
    a, b, c = (int(point["a_tenths"]), int(point["b_tenths"]), int(point["c_tenths"]))
    if experiment["kind"] == "triaxial":
        corners = [
            (str(experiment["material_a"]), a, "base"),
            (str(experiment["material_b"]), b, "flux"),
            (str(experiment["material_c"]), c, "stiffener"),
        ]
        return [(m, t, r) for m, t, r in corners if t > 0]
    base = glazes.get_glaze(store, int(experiment["base_glaze_id"]))
    rows: list[list[Any]] = []
    scaled_total = 0
    for ingredient in base["ingredients"]:
        tenths = round(int(ingredient["pct_tenths"]) * b / FULL_TENTHS)
        if tenths > 0:
            rows.append([str(ingredient["material"]), tenths, str(ingredient["role"])])
            scaled_total += tenths
    # Rounding drift lands on the largest ingredient so the recipe
    # still sums to exactly the base share.
    drift = b - scaled_total
    if rows and drift:
        largest = max(rows, key=lambda row: row[1])
        largest[1] += drift
    result: list[tuple[str, int, str]] = [
        (str(m), int(t), str(r)) for m, t, r in rows if int(t) > 0
    ]
    if a > 0:
        result.append((str(experiment["material_a"]), a, "colorant"))
    return result


def promote_point(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    label: str,
    glaze_code: str,
    glaze_name: str = "",
) -> dict[str, Any]:
    glaze_code = require_code(glaze_code, "glaze code")
    with store.write(actor, "blend.promote", "blend_experiment"):
        experiment = get_experiment(store, ref)
        point = _get_point(experiment, label)
        if point["rating"] is None:
            raise TransitionError(
                f"point {point['label']} is unassessed; fire and rate it first"
            )
        if int(point["rating"]) < PROMOTE_MIN_RATING:
            raise TransitionError(
                f"point {point['label']} rated {point['rating']}/5;"
                f" promotion needs {PROMOTE_MIN_RATING} or better"
            )
        if point["promoted_glaze_id"] is not None:
            raise ConflictError(
                f"point {point['label']} was already promoted;"
                " a winner is promoted once"
            )
        recipe = _scaled_recipe(experiment, point, store)
        finish = str(point["surface"])
        if finish not in glazes.FINISHES:
            finish = "satin"
        glaze = glazes.add_glaze(
            store,
            actor,
            code=glaze_code,
            name=glaze_name or f"{experiment['name']} {point['label']}",
            cone_min=str(experiment["cone"]),
            cone_max=str(experiment["cone"]),
            finish=finish,
            food_safe=False,
            notes=(
                f"Promoted from blend {experiment['code']}"
                f" point {point['label']}; food safety untested."
            ),
        )
        for material, tenths, role in recipe:
            glazes.add_ingredient(
                store,
                actor,
                glaze_code,
                material=material,
                pct=tenths / 10,
                role=role,
            )
        store.conn.execute(
            "UPDATE blend_points SET promoted_glaze_id = ? WHERE id = ?",
            (glaze["id"], point["id"]),
        )
    return glazes.get_glaze(store, glaze_code)


def experiment_report(store: Store, ref: str | int) -> dict[str, Any]:
    experiment = get_experiment(store, ref)
    assessed = [p for p in experiment["points"] if p["rating"] is not None]
    ranked = sorted(assessed, key=lambda p: (-int(p["rating"]), str(p["label"])))
    centroid: list[float] | None = None
    if experiment["kind"] == "triaxial" and ranked:
        top = [p for p in ranked if int(p["rating"]) >= PROMOTE_MIN_RATING]
        pool = top or ranked[:3]
        centroid = [
            round(sum(int(p[key]) for p in pool) / len(pool) / 10, 1)
            for key in ("a_tenths", "b_tenths", "c_tenths")
        ]
    by_surface: dict[str, int] = {}
    for point in assessed:
        by_surface[str(point["surface"])] = by_surface.get(str(point["surface"]), 0) + 1
    return {
        "code": experiment["code"],
        "name": experiment["name"],
        "kind": experiment["kind"],
        "status": experiment["status"],
        "cone": experiment["cone"],
        "points": experiment["point_count"],
        "assessed": experiment["assessed_count"],
        "ranked_labels": [str(p["label"]) for p in ranked],
        "best_point": experiment["best_point"],
        "best_rating": experiment["best_rating"],
        "centroid_pct": centroid,
        "by_surface": by_surface,
        "promotable": [
            str(p["label"])
            for p in ranked
            if int(p["rating"]) >= PROMOTE_MIN_RATING and p["promoted_glaze_id"] is None
        ],
    }


def blend_summary(store: Store) -> dict[str, Any]:
    experiments = list_experiments(store)
    by_status: dict[str, int] = {}
    for experiment in experiments:
        by_status[str(experiment["status"])] = (
            by_status.get(str(experiment["status"]), 0) + 1
        )
    points = sum(int(e["point_count"]) for e in experiments)
    assessed = sum(int(e["assessed_count"]) for e in experiments)
    return {
        "experiments": len(experiments),
        "by_status": by_status,
        "points": points,
        "assessed_points": assessed,
        "assessed_rate_tenths": (
            round(FULL_TENTHS * assessed / points) if points else 0
        ),
    }
