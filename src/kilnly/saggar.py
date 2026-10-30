"""Saggars: refractory boxes that shield ware in harsh firings.

A saggar is a lidded clay box. Ware goes inside, the box goes
into the kiln, and the box takes the punishment instead of the
pots: ash and flame in a wood firing, sodium vapour in soda and
salt firings, drips and debris from the kiln above. The ware
comes out clean; the saggar comes out a little worse for wear
every time. Salt and soda vapour attack the wall itself,
glazing it, fluxing it and thinning it firing by firing, so a
saggar is a consumable with a memory: how many firings since it
was last washed or patched decides whether it can be trusted
with another load of somebody's work.

This module registers each saggar by size, wall and clay, and
records every firing it survives -- the cone reached, the
atmosphere it stood in, how many pieces it protected and how it
came out. The rules are the physics of a clay box at
temperature. A wide box needs a wall thick enough not to slump
or crack under its own span; porcelain, for all its virtues,
softens and sags well before stoneware does, so a porcelain
saggar has a lower cone ceiling; past cone 12 only a refractory
body keeps its shape. A tall narrow box is unstable in the
stack. Firings are judged honestly: salt or soda vapour at the
saggar's maximum cone always marks the wall, so a sound verdict
there is not believable, and damage without a note describing
it is not a record. Cracked and warped saggars go to
maintenance, failed ones are retired on the spot, and a saggar
that has used up its service interval does not fire again until
it has been washed or patched.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from decimal import Decimal
from typing import Any

from . import members
from .errors import (
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .store import Store, lookup_code_or_id, update_row
from .values import (
    PI,
    now_iso,
    parse_date,
    require_choice,
    require_code,
    require_range,
    require_text,
)

SAGGAR_STATUSES = ("active", "maintenance", "retired")
CLAY_TYPES = ("stoneware", "porcelain", "refractory")
ATMOSPHERES = ("oxidation", "reduction", "soda", "salt", "wood")
OUTCOMES = ("sound", "cracked", "warped", "failed")
SERVICE_KINDS = ("kiln_wash", "patch", "grind")
PORCELAIN_MAX_CONE = 10
REFRACTORY_ABOVE_CONE = 12
VAPOUR_ATMOSPHERES = ("soda", "salt")
DAMAGE_OUTCOMES = ("cracked", "warped", "failed")
_SAGGAR_COLUMNS = frozenset(
    {
        "status",
        "firings_since_service",
        "last_fired_on",
        "last_serviced_on",
    }
)


def _firing_aggregates(store: Store, ids: list[int]) -> dict[int, dict[str, Any]]:
    """Firing counts for many saggars in one GROUP BY query."""
    if not ids:
        return {}
    marks = ", ".join("?" for _ in ids)
    rows = store.all(
        "SELECT saggar_id, COUNT(*) AS firings,"  # noqa: S608
        " COALESCE(SUM(CASE WHEN outcome = 'sound' THEN 1 ELSE 0 END), 0)"
        " AS sound,"
        " COALESCE(SUM(pieces_protected), 0) AS pieces"
        f" FROM saggar_firings WHERE saggar_id IN ({marks})"
        " GROUP BY saggar_id",
        tuple(ids),
    )
    return {int(row["saggar_id"]): row for row in rows}


def _repair_aggregates(store: Store, ids: list[int]) -> dict[int, dict[str, Any]]:
    """Repair counts for many saggars in one GROUP BY query."""
    if not ids:
        return {}
    marks = ", ".join("?" for _ in ids)
    rows = store.all(
        "SELECT saggar_id, COUNT(*) AS repairs,"  # noqa: S608
        " COALESCE(SUM(material_kg_tenths), 0) AS material_kg"
        f" FROM saggar_repairs WHERE saggar_id IN ({marks})"
        " GROUP BY saggar_id",
        tuple(ids),
    )
    return {int(row["saggar_id"]): row for row in rows}


def _decorate(
    row: dict[str, Any],
    firings: dict[str, Any] | None,
    repairs: dict[str, Any] | None,
) -> dict[str, Any]:
    total = int((firings or {}).get("firings") or 0)
    sound = int((firings or {}).get("sound") or 0)
    return {
        **row,
        "firings": total,
        "sound_firings": sound,
        "pieces_protected": int((firings or {}).get("pieces") or 0),
        "repairs": int((repairs or {}).get("repairs") or 0),
        "material_used_kg_tenths": int((repairs or {}).get("material_kg") or 0),
        "success_pct": round(100 * sound / total) if total else None,
        "service_due": int(row["firings_since_service"])
        >= int(row["service_interval_firings"]),
    }


def get_saggar(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "saggars", ref)
    if row is None:
        raise NotFoundError(f"saggar not found: {ref}")
    row_id = int(row["id"])
    return _decorate(
        row,
        _firing_aggregates(store, [row_id]).get(row_id),
        _repair_aggregates(store, [row_id]).get(row_id),
    )


def list_saggars(
    store: Store, *, status: str = "", clay_type: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, SAGGAR_STATUSES, "saggar status"))
    if clay_type:
        clauses.append("clay_type = ?")
        params.append(require_choice(clay_type, CLAY_TYPES, "saggar clay type"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM saggars{where} ORDER BY code",  # noqa: S608
        tuple(params),
    )
    ids = [int(row["id"]) for row in rows]
    firings = _firing_aggregates(store, ids)
    repairs = _repair_aggregates(store, ids)
    return [
        _decorate(row, firings.get(int(row["id"])), repairs.get(int(row["id"])))
        for row in rows
    ]


def add_saggar(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    diameter_cm: int,
    height_cm: int,
    wall_mm: int,
    clay_type: str,
    max_cone: int,
    service_interval_firings: int = 10,
    acquired_on: str | date | None = None,
) -> dict[str, Any]:
    """Register a saggar with size, wall, clay and cone ceiling."""
    code = require_code(code, "saggar code")
    name = require_text(name, "saggar name")
    require_range(diameter_cm, 10, 80, "diameter cm")
    require_range(height_cm, 5, 60, "height cm")
    require_range(wall_mm, 5, 30, "wall mm")
    clay_type = require_choice(clay_type, CLAY_TYPES, "saggar clay type")
    require_range(max_cone, 1, 14, "max cone")
    if wall_mm * 10 < diameter_cm:
        raise ValidationError(
            f"a {wall_mm} mm wall cannot carry a {diameter_cm} cm"
            " saggar; the wall wants at least a tenth of the"
            f" diameter ({-(-diameter_cm // 10)} mm) or the box"
            " slumps and cracks under its own span at temperature"
        )
    if clay_type == "porcelain" and max_cone > PORCELAIN_MAX_CONE:
        raise ValidationError(
            f"a porcelain saggar rated to cone {max_cone} will"
            " slump; porcelain softens and sags well before"
            f" stoneware, so its ceiling is cone {PORCELAIN_MAX_CONE}"
            " -- past that, build it in stoneware or refractory"
        )
    if height_cm * 2 > diameter_cm * 3:
        raise ValidationError(
            f"a saggar {height_cm} cm tall on a {diameter_cm} cm"
            " foot is unstable in the stack; height past one and"
            " a half times the diameter topples, and a toppled"
            " saggar takes its ware with it"
        )
    if max_cone > REFRACTORY_ABOVE_CONE and clay_type != "refractory":
        raise ValidationError(
            f"cone {max_cone} wants a refractory saggar; above"
            f" cone {REFRACTORY_ABOVE_CONE} a {clay_type} body"
            " fluxes, bloats and loses its shape, and the box"
            " stops protecting anything"
        )
    require_range(service_interval_firings, 2, 100, "service interval firings")
    acquired = (
        parse_date(acquired_on, "acquired on").isoformat() if acquired_on else None
    )
    try:
        with store.write(actor, "saggar.add_saggar", "saggar", detail={"code": code}):
            cursor = store.conn.execute(
                "INSERT INTO saggars (code, name, diameter_cm,"
                " height_cm, wall_mm, clay_type, max_cone,"
                " service_interval_firings, firings_since_service,"
                " status, acquired_on, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, 'active', ?, ?)",
                (
                    code,
                    name,
                    diameter_cm,
                    height_cm,
                    wall_mm,
                    clay_type,
                    max_cone,
                    service_interval_firings,
                    acquired,
                    now_iso(),
                ),
            )
            saggar_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"saggar code already exists: {code}"
        ) from exc
    return get_saggar(store, saggar_id)


def expected_size(
    *, piece_diameter_cm: int, piece_height_cm: int, clearance_cm: int = 3
) -> dict[str, Any]:
    """Minimum saggar size, wall and volume for one piece."""
    require_range(piece_diameter_cm, 5, 70, "piece diameter cm")
    require_range(piece_height_cm, 3, 55, "piece height cm")
    require_range(clearance_cm, 1, 10, "clearance cm")
    # Clearance on every side so the ware never touches the wall
    # and vapour can still move around it; the lid wants the same
    # headroom above the rim. The wall follows the registration
    # rule -- a tenth of the diameter -- with a couple of
    # millimetres in hand and a floor no saggar goes under.
    minimum_diameter = piece_diameter_cm + 2 * clearance_cm
    minimum_height = piece_height_cm + clearance_cm
    recommended_wall = min(30, max(8, -(-minimum_diameter // 10) + 2))
    volume_litres = (
        PI * Decimal(minimum_diameter) ** 2 * Decimal(minimum_height) / Decimal(4000)
    )
    return {
        "piece_diameter_cm": piece_diameter_cm,
        "piece_height_cm": piece_height_cm,
        "clearance_cm": clearance_cm,
        "minimum_diameter_cm": minimum_diameter,
        "minimum_height_cm": minimum_height,
        "recommended_wall_mm": recommended_wall,
        "volume_litres": float(volume_litres.quantize(Decimal("0.1"))),
    }


def record_firing(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    member_ref: str | int,
    cone: int,
    atmosphere: str,
    outcome: str,
    pieces_protected: int,
    on: str | date,
    note: str = "",
) -> dict[str, Any]:
    """One firing survived, with cone, vapour and outcome rules."""
    require_range(cone, 1, 14, "cone")
    atmosphere = require_choice(atmosphere, ATMOSPHERES, "firing atmosphere")
    outcome = require_choice(outcome, OUTCOMES, "firing outcome")
    require_range(pieces_protected, 1, 50, "pieces protected")
    if outcome in DAMAGE_OUTCOMES and not note.strip():
        raise ValidationError(
            f"a {outcome} saggar needs a note describing the"
            " damage; where it cracked or how it warped is what"
            " decides whether a patch can save it"
        )
    fired_on = parse_date(on, "fired on")
    with store.write(actor, "saggar.firing", "saggar"):
        saggar = get_saggar(store, ref)
        if saggar["status"] != "active":
            raise TransitionError(
                f"saggar {saggar['code']} is {saggar['status']};"
                " firings need an active saggar"
            )
        if saggar["service_due"]:
            raise TransitionError(
                f"saggar {saggar['code']} has fired"
                f" {saggar['firings_since_service']} times of its"
                f" {saggar['service_interval_firings']} interval;"
                " wash or patch it before trusting it with ware"
                " again"
            )
        if cone > int(saggar["max_cone"]):
            raise ValidationError(
                f"cone {cone} exceeds saggar {saggar['code']}'s"
                f" max cone {saggar['max_cone']}; a {saggar['clay_type']}"
                " box taken past its ceiling slumps onto the ware"
                " it was meant to protect"
            )
        if (
            atmosphere in VAPOUR_ATMOSPHERES
            and cone == int(saggar["max_cone"])
            and outcome == "sound"
        ):
            raise ValidationError(
                f"{atmosphere} vapour at cone {cone}, the saggar's"
                " maximum, always marks the wall -- fluxed,"
                " glazed and thinned; a sound verdict after that"
                " firing is not honest, record the damage it took"
            )
        capacity = max(1, (int(saggar["diameter_cm"]) // 10) ** 2)
        if pieces_protected > capacity:
            raise ValidationError(
                f"a {saggar['diameter_cm']} cm saggar cannot protect"
                f" {pieces_protected} pieces; about {capacity} fit"
                " without touching the walls, and ware touching"
                " the wall is ware the saggar is not protecting"
            )
        member = members.require_active(store, member_ref)
        cursor = store.conn.execute(
            "INSERT INTO saggar_firings (saggar_id, member_id, cone,"
            " atmosphere, outcome, pieces_protected, fired_on, note,"
            " created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                saggar["id"],
                member["id"],
                cone,
                atmosphere,
                outcome,
                pieces_protected,
                fired_on.isoformat(),
                note.strip(),
                now_iso(),
            ),
        )
        firing_id = int(cursor.lastrowid or 0)
        status = (
            "retired"
            if outcome == "failed"
            else "maintenance"
            if outcome in ("cracked", "warped")
            else "active"
        )
        update_row(
            store,
            "saggars",
            int(saggar["id"]),
            {
                "status": status,
                "firings_since_service": int(saggar["firings_since_service"]) + 1,
                "last_fired_on": fired_on.isoformat(),
            },
            _SAGGAR_COLUMNS,
        )
    row = store.one(
        "SELECT f.*, s.code AS saggar_code FROM saggar_firings f"  # noqa: S608
        " JOIN saggars s ON s.id = f.saggar_id WHERE f.id = ?",
        (firing_id,),
    )
    if row is None:  # pragma: no cover - row was just written
        raise NotFoundError("saggar firing vanished")
    return row


def list_firings(
    store: Store, ref: str | int, *, outcome: str = ""
) -> list[dict[str, Any]]:
    saggar = get_saggar(store, ref)
    clauses = ["f.saggar_id = ?"]
    params: list[Any] = [saggar["id"]]
    if outcome:
        clauses.append("f.outcome = ?")
        params.append(require_choice(outcome, OUTCOMES, "firing outcome"))
    return store.all(
        "SELECT f.*, s.code AS saggar_code FROM saggar_firings f"  # noqa: S608
        " JOIN saggars s ON s.id = f.saggar_id"
        f" WHERE {' AND '.join(clauses)} ORDER BY f.fired_on, f.id",
        tuple(params),
    )


def service_saggar(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    on: str | date,
    kind: str,
    material_kg_tenths: int,
    note: str = "",
) -> dict[str, Any]:
    """Wash, patch or grind a saggar; wash and patch reset the count."""
    kind = require_choice(kind, SERVICE_KINDS, "service kind")
    require_range(material_kg_tenths, 0, 200, "material kg tenths")
    if kind in ("kiln_wash", "patch") and material_kg_tenths == 0:
        raise ValidationError(
            f"a {kind.replace('_', ' ')} with no material is not"
            " a service; wash and patch both put clay or wash"
            " back onto the wall the firings took off"
        )
    if kind == "grind" and material_kg_tenths > 0:
        raise ValidationError(
            "grinding takes material off a saggar, it does not"
            " add any; record the material under a patch or a"
            " kiln wash instead"
        )
    serviced_on = parse_date(on, "serviced on")
    with store.write(actor, "saggar.service", "saggar"):
        saggar = get_saggar(store, ref)
        if saggar["status"] == "retired":
            raise TransitionError(f"saggar {saggar['code']} is retired")
        if kind == "kiln_wash" and int(saggar["firings_since_service"]) == 0:
            raise ValidationError(
                f"saggar {saggar['code']} has not fired since its"
                " last service; washing a clean saggar is a"
                " pointless entry, not maintenance"
            )
        max_kg_tenths = int(saggar["diameter_cm"]) * 2
        if material_kg_tenths > max_kg_tenths:
            raise ValidationError(
                f"{material_kg_tenths / 10:.1f} kg of material"
                f" cannot go onto a {saggar['diameter_cm']} cm"
                f" saggar; about {max_kg_tenths / 10:.1f} kg of"
                " wash and patch is all its walls can carry"
            )
        store.conn.execute(
            "INSERT INTO saggar_repairs (saggar_id, serviced_on, kind,"
            " material_kg_tenths, firings_at_service, note, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                saggar["id"],
                serviced_on.isoformat(),
                kind,
                material_kg_tenths,
                saggar["firings_since_service"],
                note.strip(),
                now_iso(),
            ),
        )
        changes: dict[str, Any] = {"last_serviced_on": serviced_on.isoformat()}
        if kind in ("kiln_wash", "patch"):
            changes["firings_since_service"] = 0
        # A patch closes a crack and a grind trues a warped rim,
        # so either returns a saggar from maintenance; a wash
        # alone does not mend damage.
        if kind in ("patch", "grind") and saggar["status"] == "maintenance":
            changes["status"] = "active"
        update_row(store, "saggars", int(saggar["id"]), changes, _SAGGAR_COLUMNS)
    return get_saggar(store, ref)


def set_saggar_status(
    store: Store, actor: str, ref: str | int, *, status: str
) -> dict[str, Any]:
    status = require_choice(status, SAGGAR_STATUSES, "saggar status")
    with store.write(actor, "saggar.status", "saggar"):
        saggar = get_saggar(store, ref)
        if saggar["status"] == "retired" and status != "retired":
            raise TransitionError(
                f"saggar {saggar['code']} is retired; retirement" " is final"
            )
        update_row(
            store,
            "saggars",
            int(saggar["id"]),
            {"status": status},
            _SAGGAR_COLUMNS,
        )
    return get_saggar(store, ref)


def saggars_attention(store: Store, *, on: str | date) -> list[dict[str, Any]]:
    today = parse_date(on, "attention on")
    attention = []
    for saggar in list_saggars(store):
        if saggar["status"] == "retired":
            continue
        reasons = []
        if saggar["status"] == "maintenance":
            reasons.append("in_maintenance")
        if saggar["service_due"]:
            reasons.append("service_due")
        elif (
            int(saggar["firings_since_service"]) * 5
            >= int(saggar["service_interval_firings"]) * 4
        ):
            reasons.append("service_nearly_due")
        last = saggar.get("last_fired_on") or saggar.get("acquired_on")
        if last and (today - parse_date(str(last))).days > 180:
            reasons.append("not_fired_over_180_days")
        if int(saggar["firings"]) >= 5 and int(saggar["success_pct"] or 0) < 60:
            reasons.append("poor_firing_record")
        if int(saggar["firings"]) == 0 and saggar["status"] == "active":
            reasons.append("never_fired")
        if reasons:
            attention.append({**saggar, "reasons": reasons})
    return attention


def saggars_report(store: Store) -> dict[str, Any]:
    saggars = [
        {
            "code": s["code"],
            "diameter_cm": s["diameter_cm"],
            "height_cm": s["height_cm"],
            "wall_mm": s["wall_mm"],
            "clay_type": s["clay_type"],
            "max_cone": s["max_cone"],
            "firings": s["firings"],
            "success_pct": s["success_pct"],
            "pieces_protected": s["pieces_protected"],
            "material_used_kg": int(s["material_used_kg_tenths"]) / 10,
            "firings_since_service": s["firings_since_service"],
        }
        for s in list_saggars(store)
    ]
    outcomes = store.all(
        "SELECT outcome, COUNT(*) AS firings FROM saggar_firings"
        " GROUP BY outcome ORDER BY firings DESC, outcome"
    )
    warnings = [
        f"saggar {s['code']} comes out sound only"
        f" {s['success_pct']}% of {s['firings']} firings;"
        " check the wall, the clay and how close to its max cone"
        " it is being fired"
        for s in saggars
        if int(s["firings"]) >= 5
        and s["success_pct"] is not None
        and int(s["success_pct"]) < 60
    ]
    warnings.extend(
        f"saggar {s['code']} has fired"
        f" {s['firings_since_service']} times since service;"
        " wash or patch it before the next load of ware trusts it"
        for s in list_saggars(store)
        if s["service_due"] and s["status"] != "retired"
    )
    return {"saggars": saggars, "outcomes": outcomes, "warnings": warnings}


def saggars_summary(store: Store, *, on: str | date) -> dict[str, Any]:
    saggars = list_saggars(store)
    return {
        "saggars": len(saggars),
        "active": sum(1 for s in saggars if s["status"] == "active"),
        "firings": sum(int(s["firings"]) for s in saggars),
        "sound_firings": sum(int(s["sound_firings"]) for s in saggars),
        "pieces_protected": sum(int(s["pieces_protected"]) for s in saggars),
        "material_used_kg": sum(int(s["material_used_kg_tenths"]) for s in saggars)
        / 10,
        "attention": [str(s["code"]) for s in saggars_attention(store, on=on)],
    }
