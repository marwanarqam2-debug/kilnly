"""Ball mills and glaze milling: fine enough, not ground to death.

A ball mill grinds a glaze batch in a rotating jar with hard media.
Under-milled glaze stays gritty and settles hard in the bucket;
over-milled glaze loses its character, thins strangely and can
crawl. The studio therefore records each milling run against the
glaze it ground: dry batch, water, media charge, jar fill, time,
and the sieve residue that proves the result.

Charge arithmetic matters. A jar filled past two thirds cannot
cascade -- the media slides instead of falling and nothing grinds --
while a jar under a third wastes the mill and wears the lining.
The fill estimate here counts water at face value, dry glaze at
six tenths of its weight in millilitres and media at a quarter,
which matches how a charged jar actually looks. Steel jars and
steel media shed iron, so they are refused for glazes the studio
marks iron-sensitive in the run note flag: a white glaze milled in
steel comes out grey-green and no firing fixes it.

Media wear is tracked per mill: every run costs the charge a
little mass, and when the charge falls below eighty percent of its
registered weight the mill is flagged for topping up. Residue
verdicts are fine at half a percent, acceptable to two percent and
coarse beyond that; a coarse run warns rather than silently
passing grit into the glaze bucket.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Any

from . import glazes, members
from .errors import (
    CompatibilityError,
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .store import Store, lookup_code_or_id, update_row
from .values import now_iso, parse_date, require_choice, require_code, require_range

JAR_MATERIALS = ("porcelain", "rubber", "steel", "polyurethane")
MEDIA_TYPES = ("alumina", "flint", "steel", "zirconia")
MILL_STATUSES = ("active", "maintenance", "retired")
SERVICE_KINDS = ("media_topup", "lining", "belt", "cleaning", "repair")
FILL_MIN_PCT = 33
FILL_MAX_PCT = 67
RESIDUE_FINE_TENTHS = 5
RESIDUE_ACCEPTABLE_TENTHS = 20
MEDIA_WORN_PCT = 80
OVERMILL_MINUTES = 480
_MILL_COLUMNS = frozenset({"status", "media_grams", "last_service_on"})

_RUN_SELECT = (
    "SELECT r.*, mi.code AS mill_code, mi.media_type AS media_type,"
    " m.code AS member_code,"
    " g.code AS glaze_code, g.finish AS glaze_finish"
    " FROM milling_runs r JOIN ball_mills mi ON mi.id = r.mill_id"
    " JOIN members m ON m.id = r.member_id JOIN glazes g ON g.id = r.glaze_id"
)


def charge_fill_pct(
    *, jar_volume_ml: int, dry_grams: int, water_ml: int, media_grams: int
) -> int:
    """Estimated jar fill: water whole, dry 0.6 ml/g, media 0.25 ml/g."""
    charge_ml = water_ml + dry_grams * 6 // 10 + media_grams // 4
    return round(100 * charge_ml / jar_volume_ml)


def residue_verdict(residue_tenths_pct: int) -> str:
    if residue_tenths_pct <= RESIDUE_FINE_TENTHS:
        return "fine"
    if residue_tenths_pct <= RESIDUE_ACCEPTABLE_TENTHS:
        return "acceptable"
    return "coarse"


def _decorate_run(row: dict[str, Any]) -> dict[str, Any]:
    warnings = []
    if row["verdict"] == "coarse":
        warnings.append("coarse_residue_mill_longer_or_sieve")
    if int(row["duration_minutes"]) > OVERMILL_MINUTES:
        warnings.append("long_mill_check_for_overgrinding")
    if int(row["media_wear_grams"]) > 0 and row["media_type"] == "steel":
        warnings.append("steel_media_sheds_iron")
    return {
        **row,
        "water_ratio_pct": round(100 * int(row["water_ml"]) / int(row["dry_grams"])),
        "media_ratio_pct": round(100 * int(row["media_grams"]) / int(row["dry_grams"])),
        "warnings": warnings,
    }


def _run_aggregates(store: Store, ids: list[int]) -> dict[int, dict[str, Any]]:
    """Run totals for many mills in one GROUP BY query."""
    if not ids:
        return {}
    marks = ", ".join("?" for _ in ids)
    rows = store.all(
        "SELECT mill_id, COUNT(*) AS runs,"  # noqa: S608
        " COALESCE(SUM(dry_grams), 0) AS dry_grams,"
        " COALESCE(SUM(duration_minutes), 0) AS minutes,"
        " COALESCE(SUM(media_wear_grams), 0) AS wear_grams,"
        " AVG(residue_tenths_pct) AS mean_residue_tenths,"
        " SUM(CASE WHEN verdict = 'coarse' THEN 1 ELSE 0 END) AS coarse_runs,"
        " MAX(run_on) AS last_run_on"
        f" FROM milling_runs WHERE mill_id IN ({marks})"
        " GROUP BY mill_id",
        tuple(ids),
    )
    return {int(row["mill_id"]): row for row in rows}


_EMPTY_RUN_STATS: dict[str, Any] = {
    "runs": 0,
    "dry_grams": 0,
    "minutes": 0,
    "wear_grams": 0,
    "mean_residue_tenths": None,
    "coarse_runs": None,
    "last_run_on": None,
}


def _decorate_mill(row: dict[str, Any], stats: dict[str, Any] | None) -> dict[str, Any]:
    clean = {k: v for k, v in (stats or {}).items() if k != "mill_id"}
    merged = {**row, **_EMPTY_RUN_STATS, **clean}
    registered = int(merged["registered_media_grams"])
    merged["media_charge_pct"] = (
        round(100 * int(merged["media_grams"]) / registered) if registered else 100
    )
    merged["mean_residue_tenths"] = (
        round(float(merged["mean_residue_tenths"]))
        if merged.get("mean_residue_tenths") is not None
        else None
    )
    return merged


def get_mill(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "ball_mills", ref)
    if row is None:
        raise NotFoundError(f"ball mill not found: {ref}")
    return _decorate_mill(
        row, _run_aggregates(store, [int(row["id"])]).get(int(row["id"]))
    )


def list_mills(
    store: Store, *, status: str = "", media_type: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, MILL_STATUSES, "mill status"))
    if media_type:
        clauses.append("media_type = ?")
        params.append(require_choice(media_type, MEDIA_TYPES, "media type"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM ball_mills{where} ORDER BY media_type, code",  # noqa: S608
        tuple(params),
    )
    aggregates = _run_aggregates(store, [int(row["id"]) for row in rows])
    return [_decorate_mill(row, aggregates.get(int(row["id"]))) for row in rows]


def add_mill(
    store: Store,
    actor: str,
    *,
    code: str,
    jar_volume_ml: int,
    jar_material: str = "porcelain",
    media_type: str = "alumina",
    media_grams: int,
    note: str = "",
) -> dict[str, Any]:
    code = require_code(code, "ball mill code")
    jar_material = require_choice(jar_material, JAR_MATERIALS, "jar material")
    media_type = require_choice(media_type, MEDIA_TYPES, "media type")
    require_range(jar_volume_ml, 500, 200000, "jar volume ml")
    require_range(media_grams, 100, 500000, "media grams")
    # The bare media charge alone must leave room to cascade.
    if (
        charge_fill_pct(
            jar_volume_ml=jar_volume_ml,
            dry_grams=0,
            water_ml=0,
            media_grams=media_grams,
        )
        > FILL_MAX_PCT
    ):
        raise ValidationError(
            f"{media_grams} g of media alone fills the {jar_volume_ml} ml"
            " jar past two thirds; the charge could never cascade"
        )
    try:
        with store.write(
            actor, "ballmill.add_mill", "ball_mill", detail={"code": code}
        ):
            cursor = store.conn.execute(
                "INSERT INTO ball_mills (code, jar_volume_ml, jar_material,"
                " media_type, media_grams, registered_media_grams, status,"
                " note, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, 'active', ?, ?)",
                (
                    code,
                    jar_volume_ml,
                    jar_material,
                    media_type,
                    media_grams,
                    media_grams,
                    note.strip(),
                    now_iso(),
                ),
            )
            mill_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"ball mill code already exists: {code}"
        ) from exc
    return get_mill(store, mill_id)


def record_service(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    kind: str,
    on: str | date,
    media_added_grams: int = 0,
    note: str = "",
) -> dict[str, Any]:
    """Media top-up, lining, belt, cleaning or repair.

    A top-up restores the media charge and clears the worn flag;
    lining and belt work take the mill out of service until a
    repair or cleaning returns it, so a mill mid-relining cannot
    quietly be booked for a white glaze.
    """
    kind = require_choice(kind, SERVICE_KINDS, "service kind")
    require_range(media_added_grams, 0, 500000, "media added grams")
    if kind == "media_topup" and media_added_grams == 0:
        raise ValidationError("a media top-up must say how much media went in")
    if kind != "media_topup" and media_added_grams:
        raise ValidationError(f"a {kind} does not add media")
    serviced_on = parse_date(on, "serviced on")
    with store.write(actor, "ballmill.service", "ball_mill"):
        mill = get_mill(store, ref)
        if mill["status"] == "retired":
            raise TransitionError(f"ball mill {mill['code']} is retired")
        store.conn.execute(
            "INSERT INTO ball_mill_services (mill_id, kind, serviced_on,"
            " media_added_grams, note, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (
                mill["id"],
                kind,
                serviced_on.isoformat(),
                media_added_grams,
                note.strip(),
                now_iso(),
            ),
        )
        changes: dict[str, Any] = {"last_service_on": serviced_on.isoformat()}
        if kind == "media_topup":
            changes["media_grams"] = int(mill["media_grams"]) + media_added_grams
        if kind in ("lining", "belt"):
            changes["status"] = "maintenance"
        elif kind in ("repair", "cleaning") and mill["status"] == "maintenance":
            changes["status"] = "active"
        update_row(store, "ball_mills", int(mill["id"]), changes, _MILL_COLUMNS)
    return get_mill(store, ref)


def retire_mill(store: Store, actor: str, ref: str | int) -> dict[str, Any]:
    with store.write(actor, "ballmill.retire", "ball_mill"):
        mill = get_mill(store, ref)
        if mill["status"] == "retired":
            raise TransitionError(f"ball mill {mill['code']} is already retired")
        update_row(
            store, "ball_mills", int(mill["id"]), {"status": "retired"}, _MILL_COLUMNS
        )
    return get_mill(store, ref)


def list_services(store: Store, ref: str | int) -> list[dict[str, Any]]:
    mill = get_mill(store, ref)
    return store.all(
        "SELECT s.*, mi.code AS mill_code FROM ball_mill_services s"
        " JOIN ball_mills mi ON mi.id = s.mill_id WHERE s.mill_id = ?"
        " ORDER BY s.serviced_on, s.id",
        (mill["id"],),
    )


def record_run(
    store: Store,
    actor: str,
    *,
    code: str,
    mill_ref: str | int,
    member_ref: str | int,
    glaze_ref: str | int,
    on: str | date,
    dry_grams: int,
    water_ml: int,
    duration_minutes: int,
    residue_tenths_pct: int,
    sieve_mesh: int = 100,
    iron_sensitive: bool = False,
    note: str = "",
) -> dict[str, Any]:
    code = require_code(code, "milling run code")
    require_range(dry_grams, 50, 200000, "dry glaze grams")
    require_range(water_ml, 0, 200000, "water ml")
    require_range(duration_minutes, 5, 2880, "duration minutes")
    require_range(residue_tenths_pct, 0, 1000, "residue tenths of a percent")
    require_range(sieve_mesh, 30, 400, "sieve mesh")
    if water_ml == 0:
        raise ValidationError(
            "dry milling a glaze makes dust, not slurry; add the water"
        )
    run_on = parse_date(on, "run on")
    try:
        with store.write(actor, "ballmill.run", "milling_run", detail={"code": code}):
            mill = get_mill(store, mill_ref)
            if mill["status"] != "active":
                raise TransitionError(
                    f"ball mill {mill['code']} is {mill['status']};"
                    " it grinds nothing until it is back in service"
                )
            if iron_sensitive and (
                mill["jar_material"] == "steel" or mill["media_type"] == "steel"
            ):
                raise CompatibilityError(
                    f"mill {mill['code']} has steel"
                    f" {'jar' if mill['jar_material'] == 'steel' else 'media'}"
                    " and sheds iron; an iron-sensitive glaze would fire"
                    " grey-green out of it"
                )
            fill_pct = charge_fill_pct(
                jar_volume_ml=int(mill["jar_volume_ml"]),
                dry_grams=dry_grams,
                water_ml=water_ml,
                media_grams=int(mill["media_grams"]),
            )
            if fill_pct > FILL_MAX_PCT:
                raise ValidationError(
                    f"charge fills {fill_pct}% of the jar; past {FILL_MAX_PCT}%"
                    " the media slides instead of cascading and nothing grinds"
                )
            if fill_pct < FILL_MIN_PCT:
                raise ValidationError(
                    f"charge fills only {fill_pct}% of the jar; under"
                    f" {FILL_MIN_PCT}% the media wears the lining, not the glaze"
                )
            member = members.require_active(store, member_ref)
            glaze = glazes.require_active(store, glaze_ref)
            # Media wear: roughly a gram per kilo-hour of dry glaze,
            # at least a gram a run so the charge visibly ages.
            wear = max(1, dry_grams * duration_minutes // 60000)
            cursor = store.conn.execute(
                "INSERT INTO milling_runs (code, mill_id, member_id, glaze_id,"
                " run_on, dry_grams, water_ml, media_grams, fill_pct,"
                " duration_minutes, sieve_mesh, residue_tenths_pct, verdict,"
                " iron_sensitive, media_wear_grams, note, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    code,
                    mill["id"],
                    member["id"],
                    glaze["id"],
                    run_on.isoformat(),
                    dry_grams,
                    water_ml,
                    mill["media_grams"],
                    fill_pct,
                    duration_minutes,
                    sieve_mesh,
                    residue_tenths_pct,
                    residue_verdict(residue_tenths_pct),
                    int(iron_sensitive),
                    wear,
                    note.strip(),
                    now_iso(),
                ),
            )
            run_id = int(cursor.lastrowid or 0)
            update_row(
                store,
                "ball_mills",
                int(mill["id"]),
                {"media_grams": max(0, int(mill["media_grams"]) - wear)},
                _MILL_COLUMNS,
            )
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"milling run code already exists: {code}"
        ) from exc
    return get_run(store, run_id)


def get_run(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "milling_runs", ref)
    if row is None:
        raise NotFoundError(f"milling run not found: {ref}")
    joined = store.one(f"{_RUN_SELECT} WHERE r.id = ?", (row["id"],))
    if joined is None:  # pragma: no cover - row was just read
        raise NotFoundError(f"milling run not found: {ref}")
    mill = get_mill(store, int(row["mill_id"]))
    return {**_decorate_run(joined), "media_type": mill["media_type"]}


def list_runs(
    store: Store, *, mill_ref: str = "", verdict: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if mill_ref:
        clauses.append("r.mill_id = ?")
        params.append(get_mill(store, mill_ref)["id"])
    if verdict:
        clauses.append("r.verdict = ?")
        params.append(
            require_choice(verdict, ("fine", "acceptable", "coarse"), "verdict")
        )
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(f"{_RUN_SELECT}{where} ORDER BY r.run_on, r.code", tuple(params))
    media = {int(m["id"]): m["media_type"] for m in list_mills(store)}
    return [
        {**_decorate_run(row), "media_type": media.get(int(row["mill_id"]), "")}
        for row in rows
    ]


def ballmill_attention(store: Store) -> list[dict[str, Any]]:
    attention = []
    for mill in list_mills(store):
        if mill["status"] == "retired":
            continue
        reasons = []
        if mill["status"] == "maintenance":
            reasons.append("in_maintenance")
        if int(mill["runs"] or 0) == 0:
            reasons.append("never_used")
        if int(mill["media_charge_pct"]) < MEDIA_WORN_PCT:
            reasons.append("media_charge_worn_top_up")
        if int(mill["coarse_runs"] or 0) >= 2:
            reasons.append("repeated_coarse_residue")
        if reasons:
            attention.append({**mill, "reasons": reasons})
    return attention


def ballmill_report(store: Store) -> dict[str, Any]:
    rows = store.all(
        "SELECT mi.code AS mill_code, mi.status, mi.media_type,"
        " mi.jar_material, COUNT(r.id) AS runs,"
        " COALESCE(SUM(r.dry_grams), 0) AS dry_grams,"
        " COALESCE(SUM(r.duration_minutes), 0) AS minutes,"
        " AVG(r.residue_tenths_pct) AS mean_residue_tenths,"
        " AVG(r.fill_pct) AS mean_fill_pct,"
        " SUM(CASE WHEN r.verdict = 'coarse' THEN 1 ELSE 0 END) AS coarse_runs"
        " FROM ball_mills mi LEFT JOIN milling_runs r ON r.mill_id = mi.id"
        " GROUP BY mi.id ORDER BY mi.code"
    )
    mills = [
        {
            **row,
            "mean_residue_tenths": (
                round(float(row["mean_residue_tenths"]))
                if row["mean_residue_tenths"] is not None
                else None
            ),
            "mean_fill_pct": (
                round(float(row["mean_fill_pct"]))
                if row["mean_fill_pct"] is not None
                else None
            ),
            "kg_per_hour": (
                round(int(row["dry_grams"]) * 60 / int(row["minutes"]) / 1000, 2)
                if int(row["minutes"] or 0)
                else None
            ),
        }
        for row in rows
    ]
    warnings = [
        f"{m['mill_code']} left coarse residue on {m['coarse_runs']} runs;"
        " mill longer, check the media charge, or sieve finer"
        for m in mills
        if int(m["coarse_runs"] or 0) >= 2
    ]
    return {"mills": mills, "warnings": warnings}


def ballmill_summary(store: Store) -> dict[str, Any]:
    mills = list_mills(store)
    return {
        "mills": len(mills),
        "active": sum(1 for m in mills if m["status"] == "active"),
        "maintenance": sum(1 for m in mills if m["status"] == "maintenance"),
        "runs": sum(int(m["runs"] or 0) for m in mills),
        "dry_grams": sum(int(m["dry_grams"] or 0) for m in mills),
        "attention": [str(m["code"]) for m in ballmill_attention(store)],
    }
