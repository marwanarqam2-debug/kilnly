"""Glaze chemistry: oxide analysis and the Unity Molecular Formula.

A recipe in percentages says what to weigh; it does not say what the
glaze *is*. Two recipes with nothing in common on paper can fire
identically, and a one-line substitution (soda feldspar for potash,
dolomite for whiting) can quietly move a glaze out of the range where
it melts glossy and fits the clay. This module keeps the chemistry
legible:

- Each raw material gets an oxide profile: the supplier's analysis in
  percent (SiO2, Al2O3, the fluxes, colourants) plus loss on ignition.
  Oxides plus LOI must account for the material (95-105% — real
  analyses are never exact), and LOI is excluded from the fired
  analysis because it burns away: carbonates and hydrates do not
  survive the kiln, only their oxides do.
- Analysing a glaze converts its recipe to oxide weight percent,
  then to moles, then to the Seger / Unity Molecular Formula: flux
  oxides (RO and R2O) normalised to sum to exactly 1.00, alumina and
  silica expressed against that unity. The silica:alumina ratio, the
  alkaline-earth to alkali balance and a calculated thermal-expansion
  estimate (Appen factors, mole-fraction weighted) come with it.
- The UMF is checked against limit formulas for the firing band
  (earthenware, mid-fire, high-fire): silica or alumina outside the
  band for the cone is a glaze that will not mature as labelled, and
  expansion far from a typical body range warns of crazing (glaze
  contracts more than the clay) or shivering (the reverse).
- Analyses are recorded as immutable snapshots tied to the glaze and
  the profile codes used, so a later profile correction never
  rewrites what a fired batch actually was; a snapshot whose profiles
  have since been retired is reported stale. A what-if substitution
  recomputes the formula with one material swapped for another at
  the same percentage before anyone commits a bucket to it.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Any

from . import glazes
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
    now_iso,
    parse_date,
    parse_tenths,
    require_choice,
    require_code,
    require_text,
)

# oxide -> (molar mass g/mol, group, Appen expansion factor x10^-7/C)
OXIDES: dict[str, tuple[float, str, float]] = {
    "Li2O": (29.88, "flux", 270.0),
    "Na2O": (61.98, "flux", 395.0),
    "K2O": (94.20, "flux", 300.0),
    "CaO": (56.08, "flux", 130.0),
    "MgO": (40.30, "flux", 45.0),
    "BaO": (153.33, "flux", 200.0),
    "SrO": (103.62, "flux", 160.0),
    "ZnO": (81.38, "flux", 50.0),
    "Al2O3": (101.96, "amphoteric", -30.0),
    "B2O3": (69.62, "amphoteric", -50.0),
    "Fe2O3": (159.69, "amphoteric", 55.0),
    "SiO2": (60.08, "glassformer", 38.0),
    "TiO2": (79.87, "other", 30.0),
    "ZrO2": (123.22, "other", -60.0),
    "P2O5": (141.94, "other", 140.0),
    "CuO": (79.55, "colourant", 30.0),
    "CoO": (74.93, "colourant", 50.0),
    "MnO": (70.94, "colourant", 105.0),
    "Cr2O3": (151.99, "colourant", 35.0),
    "NiO": (74.69, "colourant", 45.0),
}
ALKALI = ("Li2O", "Na2O", "K2O")
ALKALINE_EARTH = ("CaO", "MgO", "BaO", "SrO")
PROFILE_STATUSES = ("active", "retired")
VERDICTS = ("pass", "warn", "fail")
# Limit formulas by firing band: (SiO2 UMF range, Al2O3 UMF range).
LIMITS = {
    "earthenware": ((1.5, 3.5), (0.20, 0.55)),
    "mid_fire": ((2.5, 5.0), (0.30, 0.65)),
    "high_fire": ((3.5, 6.5), (0.35, 0.80)),
}
# Calculated expansion (x10^-7/C) a typical stoneware body tolerates.
EXPANSION_LOW = 55.0
EXPANSION_HIGH = 85.0


def firing_band(cone: str) -> str:
    """Earthenware up to cone 04, mid-fire to cone 7, then high-fire."""
    rank = cone_rank(cone)
    if rank <= cone_rank("04"):
        return "earthenware"
    if rank <= cone_rank("7"):
        return "mid_fire"
    return "high_fire"


def _normalise_material(material: str) -> str:
    return " ".join(require_text(material, "material").lower().split())


def add_profile(
    store: Store,
    actor: str,
    *,
    code: str,
    material: str,
    oxides: dict[str, float],
    loi: float = 0.0,
    supplier: str = "",
    notes: str = "",
) -> dict[str, Any]:
    """Register a raw material's oxide analysis."""
    code = require_code(code, "profile code")
    material_key = _normalise_material(material)
    if not oxides:
        raise ValidationError("an oxide profile needs at least one oxide")
    parsed: dict[str, int] = {}
    for oxide, pct in oxides.items():
        name = oxide.strip()
        if name not in OXIDES:
            raise ValidationError(
                f"unknown oxide {oxide!r}; expected one of {', '.join(sorted(OXIDES))}"
            )
        tenths = parse_tenths(pct, f"{name} percent")
        if not 0 < tenths <= 1000:
            raise ValidationError(f"{name} percent must be above 0 and at most 100")
        if name in parsed:
            raise ValidationError(f"oxide listed twice: {name}")
        parsed[name] = tenths
    loi_tenths = parse_tenths(loi, "loss on ignition")
    if not 0 <= loi_tenths <= 600:
        raise ValidationError("loss on ignition must be between 0 and 60%")
    total = sum(parsed.values()) + loi_tenths
    if not 950 <= total <= 1050:
        raise ValidationError(
            "oxides plus loss on ignition must account for the material"
            f" (95-105%); this analysis totals {total / 10:.1f}%"
        )
    if "SiO2" not in parsed and not any(OXIDES[o][1] == "flux" for o in parsed):
        raise ValidationError(
            "a profile with neither silica nor flux cannot enter a glaze formula"
        )
    try:
        with store.write(
            actor, "chemistry.profile_add", "oxide_profile", detail={"code": code}
        ):
            clash = store.one(
                "SELECT code FROM oxide_profiles WHERE material_key = ?"
                " AND status = 'active'",
                (material_key,),
            )
            if clash is not None:
                raise ConflictError(
                    f"material {material!r} already has active profile"
                    f" {clash['code']}; retire it before replacing the analysis"
                )
            cursor = store.conn.execute(
                "INSERT INTO oxide_profiles (code, material, material_key,"
                " loi_tenths, supplier, status, notes, created_at)"
                " VALUES (?, ?, ?, ?, ?, 'active', ?, ?)",
                (
                    code,
                    material.strip(),
                    material_key,
                    loi_tenths,
                    supplier.strip(),
                    notes.strip(),
                    now_iso(),
                ),
            )
            profile_id = int(cursor.lastrowid or 0)
            for oxide, tenths in sorted(parsed.items()):
                store.conn.execute(
                    "INSERT INTO oxide_profile_oxides"
                    " (profile_id, oxide, pct_tenths) VALUES (?, ?, ?)",
                    (profile_id, oxide, tenths),
                )
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"profile code already exists: {code}"
        ) from exc
    return get_profile(store, profile_id)


def _decorate_profile(
    row: dict[str, Any], oxides: list[dict[str, Any]]
) -> dict[str, Any]:
    return {
        **row,
        "oxides": oxides,
        "total_tenths": sum(int(o["pct_tenths"]) for o in oxides)
        + int(row["loi_tenths"]),
    }


def _decorate_profiles(
    store: Store, rows: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Decorate many profiles with one grouped oxide lookup."""
    grouped = grouped_rows(
        store,
        "oxide_profile_oxides",
        "profile_id",
        [int(row["id"]) for row in rows],
        frozenset({"profile_id"}),
    )
    decorated = []
    for row in rows:
        oxides = sorted(
            (
                {"oxide": o["oxide"], "pct_tenths": o["pct_tenths"]}
                for o in grouped[int(row["id"])]
            ),
            key=lambda o: (-int(o["pct_tenths"]), str(o["oxide"])),
        )
        decorated.append(_decorate_profile(row, oxides))
    return decorated


def get_profile(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "oxide_profiles", ref)
    if row is None:
        raise NotFoundError(f"oxide profile not found: {ref}")
    return _decorate_profiles(store, [row])[0]


def list_profiles(store: Store, *, status: str = "") -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, PROFILE_STATUSES, "profile status"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM oxide_profiles{where} ORDER BY material_key",  # noqa: S608
        tuple(params),
    )
    return _decorate_profiles(store, rows)


def retire_profile(store: Store, actor: str, ref: str | int) -> dict[str, Any]:
    with store.write(actor, "chemistry.profile_retire", "oxide_profile"):
        profile = get_profile(store, ref)
        if profile["status"] == "retired":
            raise TransitionError(f"profile {profile['code']} is already retired")
        store.conn.execute(
            "UPDATE oxide_profiles SET status = 'retired' WHERE id = ?",
            (profile["id"],),
        )
    return get_profile(store, int(profile["id"]))


def _profile_for_material(store: Store, material: str) -> dict[str, Any]:
    row = store.one(
        "SELECT id FROM oxide_profiles WHERE material_key = ?" " AND status = 'active'",
        (_normalise_material(material),),
    )
    if row is None:
        raise NotFoundError(
            f"no active oxide profile for material {material!r};"
            " register its analysis first"
        )
    return get_profile(store, int(row["id"]))


def _compute(lines: list[tuple[str, int, dict[str, Any]]], cone: str) -> dict[str, Any]:
    """UMF arithmetic over (material, recipe tenths, profile) lines."""
    weight: dict[str, float] = {}
    for _material, recipe_tenths, profile in lines:
        share = recipe_tenths / 1000.0
        for oxide_row in profile["oxides"]:
            oxide = str(oxide_row["oxide"])
            weight[oxide] = weight.get(oxide, 0.0) + share * (
                int(oxide_row["pct_tenths"]) / 10.0
            )
    fired_total = sum(weight.values())
    if fired_total <= 0:
        raise ValidationError("recipe contributes no fired oxides")
    weight_pct = {oxide: value / fired_total * 100.0 for oxide, value in weight.items()}
    moles = {oxide: pct / OXIDES[oxide][0] for oxide, pct in weight_pct.items()}
    flux_moles = sum(
        amount for oxide, amount in moles.items() if OXIDES[oxide][1] == "flux"
    )
    if flux_moles <= 0:
        raise ValidationError(
            "recipe has no flux oxides; a glaze without flux never melts"
        )
    umf = {oxide: amount / flux_moles for oxide, amount in moles.items()}
    silica = umf.get("SiO2", 0.0)
    alumina = umf.get("Al2O3", 0.0)
    ratio = silica / alumina if alumina > 0 else 0.0
    alkali = sum(umf.get(oxide, 0.0) for oxide in ALKALI)
    earth = sum(umf.get(oxide, 0.0) for oxide in ALKALINE_EARTH)
    total_moles = sum(moles.values())
    expansion = sum(moles[oxide] / total_moles * OXIDES[oxide][2] for oxide in moles)
    band = firing_band(cone)
    (si_low, si_high), (al_low, al_high) = LIMITS[band]
    violations: list[str] = []
    warnings: list[str] = []
    if not si_low <= silica <= si_high:
        violations.append(
            f"silica UMF {silica:.2f} is outside the {band} limit"
            f" {si_low:.1f}-{si_high:.1f} for cone {cone}"
        )
    if not al_low <= alumina <= al_high:
        violations.append(
            f"alumina UMF {alumina:.2f} is outside the {band} limit"
            f" {al_low:.2f}-{al_high:.2f} for cone {cone}"
        )
    if alumina == 0:
        warnings.append("no alumina: the melt will run and devitrify unpredictably")
    elif ratio < 5.0:
        warnings.append(
            f"silica:alumina {ratio:.1f}:1 is low; expect a matte,"
            " possibly underfired surface"
        )
    elif ratio > 12.0:
        warnings.append(
            f"silica:alumina {ratio:.1f}:1 is high; expect a glossy,"
            " possibly crazed surface"
        )
    if expansion > EXPANSION_HIGH:
        warnings.append(
            f"calculated expansion {expansion:.0f} is high; the glaze will"
            " contract more than most bodies and craze"
        )
    elif expansion < EXPANSION_LOW:
        warnings.append(
            f"calculated expansion {expansion:.0f} is low; the glaze may"
            " shiver off rims and edges"
        )
    if alkali > 0.65:
        warnings.append(
            f"alkali fluxes are {alkali:.2f} of unity; high-alkali glazes"
            " craze and leach more readily"
        )
    if umf.get("B2O3", 0.0) > 0.5 and band != "earthenware":
        warnings.append(
            "boron above 0.50 UMF at this cone risks bubbling and pinholing"
        )
    verdict = "fail" if violations else ("warn" if warnings else "pass")
    oxides = [
        {
            "oxide": oxide,
            "group": OXIDES[oxide][1],
            "weight_tenths": round(weight_pct[oxide] * 10),
            "umf_milli": round(umf[oxide] * 1000),
        }
        for oxide in sorted(umf, key=lambda o: -umf[o])
    ]
    return {
        "cone": cone,
        "band": band,
        "oxides": oxides,
        "flux_umf_milli": round(
            sum(v for o, v in umf.items() if OXIDES[o][1] == "flux") * 1000
        ),
        "silica_umf_milli": round(silica * 1000),
        "alumina_umf_milli": round(alumina * 1000),
        "silica_alumina_ratio_x100": round(ratio * 100),
        "alkali_umf_milli": round(alkali * 1000),
        "alkaline_earth_umf_milli": round(earth * 1000),
        "expansion_x10": round(expansion * 10),
        "violations": violations,
        "warnings": warnings,
        "verdict": verdict,
    }


def _recipe_lines(
    store: Store, glaze: dict[str, Any]
) -> list[tuple[str, int, dict[str, Any]]]:
    if int(glaze["recipe_tenths"]) != glazes.FULL_RECIPE_TENTHS:
        raise TransitionError(
            "only a complete 100.0% recipe can be analysed (currently"
            f" {int(glaze['recipe_tenths']) / 10:.1f}%)"
        )
    return [
        (
            str(ingredient["material"]),
            int(ingredient["pct_tenths"]),
            _profile_for_material(store, str(ingredient["material"])),
        )
        for ingredient in glaze["ingredients"]
    ]


def analyze_glaze(
    store: Store, glaze_ref: str | int, *, cone: str = ""
) -> dict[str, Any]:
    """Live UMF analysis of a glaze recipe; nothing is recorded."""
    glaze = glazes.get_glaze(store, glaze_ref)
    target = cone.strip() or str(glaze["cone_max"])
    cone_rank(target)
    lines = _recipe_lines(store, glaze)
    result = _compute(lines, target)
    return {
        "glaze_code": glaze["code"],
        "glaze_status": glaze["status"],
        "profiles": [
            {"material": material, "profile_code": profile["code"]}
            for material, _tenths, profile in lines
        ],
        **result,
    }


def what_if(
    store: Store,
    glaze_ref: str | int,
    *,
    replace_material: str,
    with_material: str,
    cone: str = "",
) -> dict[str, Any]:
    """Recompute the formula swapping one material for another."""
    glaze = glazes.get_glaze(store, glaze_ref)
    target = cone.strip() or str(glaze["cone_max"])
    cone_rank(target)
    lines = _recipe_lines(store, glaze)
    before = _compute(lines, target)
    replacement = _profile_for_material(store, with_material)
    swapped: list[tuple[str, int, dict[str, Any]]] = []
    found = False
    for material, tenths, profile in lines:
        if _normalise_material(material) == _normalise_material(replace_material):
            swapped.append((with_material.strip(), tenths, replacement))
            found = True
        else:
            swapped.append((material, tenths, profile))
    if not found:
        raise NotFoundError(
            f"material {replace_material!r} is not in glaze {glaze['code']}"
        )
    after = _compute(swapped, target)
    return {
        "glaze_code": glaze["code"],
        "replaced": replace_material.strip(),
        "with_material": with_material.strip(),
        "before": before,
        "after": after,
        "silica_delta_milli": after["silica_umf_milli"] - before["silica_umf_milli"],
        "alumina_delta_milli": after["alumina_umf_milli"] - before["alumina_umf_milli"],
        "expansion_delta_x10": after["expansion_x10"] - before["expansion_x10"],
    }


def record_analysis(
    store: Store,
    actor: str,
    glaze_ref: str | int,
    *,
    cone: str = "",
    on: str | date | None = None,
    note: str = "",
) -> dict[str, Any]:
    """Snapshot the current analysis against the glaze, immutably."""
    when = parse_date(on, "analysis date") if on else date.today()
    with store.write(actor, "chemistry.record_analysis", "glaze_analysis"):
        glaze = glazes.get_glaze(store, glaze_ref)
        result = analyze_glaze(store, glaze["id"], cone=cone)
        cursor = store.conn.execute(
            "INSERT INTO glaze_analyses (glaze_id, cone, band, verdict,"
            " silica_umf_milli, alumina_umf_milli,"
            " silica_alumina_ratio_x100, alkali_umf_milli,"
            " alkaline_earth_umf_milli, expansion_x10, violations,"
            " warnings, profile_codes, analysed_on, note, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                glaze["id"],
                result["cone"],
                result["band"],
                result["verdict"],
                result["silica_umf_milli"],
                result["alumina_umf_milli"],
                result["silica_alumina_ratio_x100"],
                result["alkali_umf_milli"],
                result["alkaline_earth_umf_milli"],
                result["expansion_x10"],
                "\n".join(result["violations"]),
                "\n".join(result["warnings"]),
                ",".join(p["profile_code"] for p in result["profiles"]),
                when.isoformat(),
                note.strip(),
                now_iso(),
            ),
        )
        analysis_id = int(cursor.lastrowid or 0)
        for oxide in result["oxides"]:
            store.conn.execute(
                "INSERT INTO glaze_analysis_oxides (analysis_id, oxide,"
                " weight_tenths, umf_milli) VALUES (?, ?, ?, ?)",
                (
                    analysis_id,
                    oxide["oxide"],
                    oxide["weight_tenths"],
                    oxide["umf_milli"],
                ),
            )
    return get_analysis(store, analysis_id)


def _decorate_analysis(
    row: dict[str, Any],
    glaze_code: Any,
    oxides: list[dict[str, Any]],
    stale: bool,
) -> dict[str, Any]:
    return {
        **row,
        "glaze_code": glaze_code,
        "oxides": [{**o, "group": OXIDES[str(o["oxide"])][1]} for o in oxides],
        "violations": [v for v in str(row["violations"]).split("\n") if v],
        "warnings": [w for w in str(row["warnings"]).split("\n") if w],
        "profile_codes": [c for c in str(row["profile_codes"]).split(",") if c],
        "stale": stale,
    }


def _decorate_analyses(
    store: Store, rows: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Decorate many analyses with batch lookups, not one round-trip each."""
    glaze_rows = rows_by_id(store, "glazes", [int(row["glaze_id"]) for row in rows])
    grouped = grouped_rows(
        store,
        "glaze_analysis_oxides",
        "analysis_id",
        [int(row["id"]) for row in rows],
        frozenset({"analysis_id"}),
    )
    codes = sorted(
        {c for row in rows for c in str(row["profile_codes"]).split(",") if c}
    )
    profiles: dict[str, dict[str, Any]] = {}
    if codes:
        marks = ", ".join("?" for _ in codes)
        profiles = {
            str(profile["code"]): profile
            for profile in store.all(
                "SELECT code, status FROM oxide_profiles"  # noqa: S608
                f" WHERE code IN ({marks})",
                tuple(codes),
            )
        }
        # lookup_code_or_id fell back to the id for a numeric code with
        # no code match; keep that reachability in the batch path.
        numeric = [c for c in codes if c not in profiles and c.isdigit()]
        by_id = rows_by_id(store, "oxide_profiles", [int(c) for c in numeric])
        for c in numeric:
            if int(c) in by_id:
                profiles[c] = by_id[int(c)]
    decorated = []
    for row in rows:
        oxides = sorted(
            (
                {
                    "oxide": o["oxide"],
                    "weight_tenths": o["weight_tenths"],
                    "umf_milli": o["umf_milli"],
                }
                for o in grouped[int(row["id"])]
            ),
            key=lambda o: -int(o["umf_milli"]),
        )
        stale = any(
            profiles.get(c) is None or profiles[c]["status"] != "active"
            for c in str(row["profile_codes"]).split(",")
            if c
        )
        decorated.append(
            _decorate_analysis(
                row, glaze_rows[int(row["glaze_id"])]["code"], oxides, stale
            )
        )
    return decorated


def get_analysis(store: Store, analysis_id: int) -> dict[str, Any]:
    row = store.one("SELECT * FROM glaze_analyses WHERE id = ?", (analysis_id,))
    if row is None:
        raise NotFoundError(f"glaze analysis not found: {analysis_id}")
    return _decorate_analyses(store, [row])[0]


def list_analyses(
    store: Store, *, glaze_ref: str = "", verdict: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if glaze_ref:
        clauses.append("glaze_id = ?")
        params.append(glazes.get_glaze(store, glaze_ref)["id"])
    if verdict:
        clauses.append("verdict = ?")
        params.append(require_choice(verdict, VERDICTS, "analysis verdict"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM glaze_analyses{where} ORDER BY id",  # noqa: S608
        tuple(params),
    )
    return _decorate_analyses(store, rows)


def compare_analyses(store: Store, first_id: int, second_id: int) -> dict[str, Any]:
    """Oxide-by-oxide UMF movement between two recorded analyses."""
    first = get_analysis(store, first_id)
    second = get_analysis(store, second_id)
    first_umf = {str(o["oxide"]): int(o["umf_milli"]) for o in first["oxides"]}
    second_umf = {str(o["oxide"]): int(o["umf_milli"]) for o in second["oxides"]}
    deltas: list[dict[str, Any]] = [
        {
            "oxide": oxide,
            "first_umf_milli": first_umf.get(oxide, 0),
            "second_umf_milli": second_umf.get(oxide, 0),
            "delta_milli": second_umf.get(oxide, 0) - first_umf.get(oxide, 0),
        }
        for oxide in sorted(set(first_umf) | set(second_umf))
    ]
    deltas.sort(key=lambda row: -abs(int(row["delta_milli"])))
    return {
        "first_id": first_id,
        "second_id": second_id,
        "first_glaze": first["glaze_code"],
        "second_glaze": second["glaze_code"],
        "deltas": deltas,
        "expansion_delta_x10": int(second["expansion_x10"])
        - int(first["expansion_x10"]),
        "ratio_delta_x100": int(second["silica_alumina_ratio_x100"])
        - int(first["silica_alumina_ratio_x100"]),
    }


def chemistry_summary(store: Store) -> dict[str, Any]:
    profiles = list_profiles(store)
    analyses = list_analyses(store)
    by_verdict: dict[str, int] = {}
    for analysis in analyses:
        key = str(analysis["verdict"])
        by_verdict[key] = by_verdict.get(key, 0) + 1
    analysed = {str(a["glaze_code"]) for a in analyses}
    active_glazes = glazes.list_glazes(store, status="active")
    return {
        "profiles": len(profiles),
        "active_profiles": sum(1 for p in profiles if p["status"] == "active"),
        "analyses": len(analyses),
        "by_verdict": by_verdict,
        "stale_analyses": sum(1 for a in analyses if a["stale"]),
        "active_glazes": len(active_glazes),
        "unanalysed_active_glazes": [
            str(g["code"]) for g in active_glazes if str(g["code"]) not in analysed
        ],
    }
