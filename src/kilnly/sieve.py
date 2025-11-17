"""Sieves: passing glaze, slip and clay through a known mesh.

Every glaze bucket, casting slip and reclaim batch ends its
preparation the same way: poured through a sieve, brushed
through with a kidney or a stiff brush, and judged by what
stays behind. The mesh number is the whole specification --
an 80-mesh sieve lets through particles near 180 microns, a
200-mesh sieve nearer 75 -- and using the wrong one is not a
matter of taste. Glaze sieved coarser than 60 mesh carries
lumps that crawl and pinhole in the firing; slip coarser
than 40 mesh leaves grit that tears a cast surface. This
module registers each sieve by mesh, diameter, mesh material
and frame, records every run, and tracks how many runs the
mesh has done since it was last inspected, tensioned and
cleaned down.

The rules are the arithmetic of sieving. Residue is weighed
against what went in, not declared: a clean run leaves two
percent or less behind, a blinded mesh leaves a tenth or
more, or takes four times as long as the mesh should need
because the apertures have filmed over. Throughput has a
ceiling set by the mesh band -- fine mesh passes material
slowly, and a run claiming kilograms per minute that an
80-mesh screen cannot physically pass is invented, however
tidy the outcome looks. Verdicts -- clean, slow, blinded --
are kept per run so a mesh stretching, tearing or filming
shows up in the report before a glaze fault does.
"""

from __future__ import annotations

import sqlite3
from datetime import date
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
    now_iso,
    parse_date,
    require_choice,
    require_code,
    require_range,
    require_text,
)

SIEVE_STATUSES = ("active", "maintenance", "retired")
MATERIALS = ("stainless", "nylon", "brass")
FRAMES = ("wood", "plastic", "steel")
KINDS = ("glaze", "slip", "clay")
OUTCOMES = ("clean", "slow", "blinded")
CLEAN_MAX_RESIDUE_TENTHS_PCT = 20
BLINDED_MIN_RESIDUE_TENTHS_PCT = 100
MAX_RESIDUE_TENTHS_PCT = 500
GLAZE_MIN_MESH = 60
SLIP_MIN_MESH = 40
# Working throughput by mesh band, hundredths of a kilogram
# per minute: coarse mesh pours, fine mesh creeps.
_RATE_BANDS = (
    (40, 200),
    (60, 150),
    (80, 100),
    (100, 70),
    (150, 45),
    (201, 30),
)
_SIEVE_COLUMNS = frozenset({"status", "runs_since_service", "last_service_on"})


def aperture_microns(mesh: int) -> int:
    """Approximate aperture: 15000/mesh microns is close enough
    to tell an 80 from a 200 without pretending to metrology."""
    return round(15000 / mesh)


def _rate_hundredths(mesh: int) -> int:
    for ceiling, rate in _RATE_BANDS:
        if mesh < ceiling:
            return rate
    return _RATE_BANDS[-1][1]  # pragma: no cover - mesh is ranged


def _stats(store: Store, sieve_ids: list[int]) -> dict[int, dict[str, Any]]:
    """Run aggregates for many sieves in one GROUP BY query."""
    if not sieve_ids:
        return {}
    marks = ", ".join("?" for _ in sieve_ids)
    rows = store.all(
        "SELECT sieve_id, COUNT(*) AS runs,"  # noqa: S608
        " COALESCE(SUM(input_kg_tenths), 0) AS input_kg,"
        " COALESCE(SUM(CASE WHEN outcome = 'clean' THEN 1 ELSE 0 END), 0)"
        f" AS clean FROM sieve_runs WHERE sieve_id IN ({marks})"  # noqa: S608
        " GROUP BY sieve_id",
        tuple(sieve_ids),
    )
    return {int(row["sieve_id"]): row for row in rows}


def _decorate(
    row: dict[str, Any], runs: dict[str, Any] | None = None
) -> dict[str, Any]:
    total = int((runs or {}).get("runs") or 0)
    clean = int((runs or {}).get("clean") or 0)
    return {
        **row,
        "aperture_microns": aperture_microns(int(row["mesh"])),
        "runs": total,
        "clean_runs": clean,
        "input_kg_tenths": int((runs or {}).get("input_kg") or 0),
        "success_pct": round(100 * clean / total) if total else None,
        "service_due": int(row["runs_since_service"])
        >= int(row["service_interval_runs"]),
    }


def get_sieve(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "sieves", ref)
    if row is None:
        raise NotFoundError(f"sieve not found: {ref}")
    return _decorate(row, _stats(store, [int(row["id"])]).get(int(row["id"])))


def list_sieves(
    store: Store, *, status: str = "", material: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, SIEVE_STATUSES, "sieve status"))
    if material:
        clauses.append("material = ?")
        params.append(require_choice(material, MATERIALS, "sieve material"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM sieves{where} ORDER BY code",  # noqa: S608
        tuple(params),
    )
    stats = _stats(store, [int(row["id"]) for row in rows])
    return [_decorate(row, stats.get(int(row["id"]))) for row in rows]


def add_sieve(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    mesh: int,
    diameter_cm: int,
    material: str,
    frame: str,
    service_interval_runs: int = 60,
    acquired_on: str | date | None = None,
) -> dict[str, Any]:
    """Register a sieve with mesh, diameter, material and frame."""
    code = require_code(code, "sieve code")
    name = require_text(name, "sieve name")
    require_range(mesh, 20, 200, "mesh")
    require_range(diameter_cm, 15, 60, "diameter cm")
    material = require_choice(material, MATERIALS, "sieve material")
    frame = require_choice(frame, FRAMES, "sieve frame")
    if mesh > 100 and material != "stainless":
        raise ValidationError(
            f"{mesh} mesh in {material} stretches and tears under"
            " the brush; mesh finer than 100 is stainless work"
        )
    if diameter_cm > 45 and frame != "steel":
        raise ValidationError(
            f"a {diameter_cm} cm sieve in a {frame} frame flexes"
            " under a full load and spills down the bucket side;"
            " diameters over 45 cm want a steel frame"
        )
    if material == "brass" and mesh < 40:
        raise ValidationError(
            f"coarse {mesh} mesh brass work-hardens where the"
            " brush bends it and snaps strand by strand; coarse"
            " sieves are stainless or nylon in this studio"
        )
    require_range(service_interval_runs, 2, 1000, "service interval runs")
    acquired = (
        parse_date(acquired_on, "acquired on").isoformat() if acquired_on else None
    )
    try:
        with store.write(actor, "sieve.add_sieve", "sieve", detail={"code": code}):
            cursor = store.conn.execute(
                "INSERT INTO sieves (code, name, mesh, diameter_cm,"
                " material, frame, service_interval_runs,"
                " runs_since_service, status, acquired_on, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, 0, 'active', ?, ?)",
                (
                    code,
                    name,
                    mesh,
                    diameter_cm,
                    material,
                    frame,
                    service_interval_runs,
                    acquired,
                    now_iso(),
                ),
            )
            sieve_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(exc, f"sieve code already exists: {code}") from exc
    return get_sieve(store, sieve_id)


def expected_sieving(*, mesh: int, kg_tenths: int) -> dict[str, Any]:
    """Aperture, working rate and minutes to expect for a load."""
    require_range(mesh, 20, 200, "mesh")
    require_range(kg_tenths, 5, 5000, "kg tenths")
    rate = _rate_hundredths(mesh)
    # Minutes = kg / (kg per minute); in tenths and hundredths
    # that is kg_tenths * 10 / rate, rounded up to whole minutes.
    minutes = -(-kg_tenths * 10 // rate)
    return {
        "mesh": mesh,
        "aperture_microns": aperture_microns(mesh),
        "input_kg": kg_tenths / 10,
        "rate_kg_per_min": rate / 100,
        "estimated_minutes": minutes,
        # A clean run leaves at most 2.0% behind.
        "residue_allowance_g": kg_tenths * 2,
    }


def record_run(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    member_ref: str | int,
    material_name: str,
    kind: str,
    input_kg_tenths: int,
    residue_g: int,
    minutes: int,
    passes: int,
    outcome: str,
    on: str | date,
    note: str = "",
) -> dict[str, Any]:
    """One sieving run, with residue, pace and verdict rules."""
    material_name = require_text(material_name, "material name")
    kind = require_choice(kind, KINDS, "material kind")
    require_range(input_kg_tenths, 5, 5000, "input kg tenths")
    require_range(residue_g, 0, 250000, "residue g")
    require_range(minutes, 1, 1440, "minutes")
    require_range(passes, 1, 5, "passes")
    residue_tenths_pct = round(residue_g * 10 / input_kg_tenths)
    if residue_tenths_pct > MAX_RESIDUE_TENTHS_PCT:
        raise ValidationError(
            f"{residue_g} g stayed on the mesh out of"
            f" {input_kg_tenths / 10:.1f} kg in --"
            f" {residue_tenths_pct / 10:.1f}% residue is not"
            " sieving, it is a blocked screen or a wrong weight"
        )
    outcome = require_choice(outcome, OUTCOMES, "run outcome")
    ran_on = parse_date(on, "ran on")
    with store.write(actor, "sieve.run", "sieve"):
        sieve = get_sieve(store, ref)
        if sieve["status"] != "active":
            raise TransitionError(
                f"sieve {sieve['code']} is {sieve['status']};"
                " runs need an active sieve"
            )
        if sieve["service_due"]:
            raise TransitionError(
                f"sieve {sieve['code']} has run"
                f" {sieve['runs_since_service']} runs of its"
                f" {sieve['service_interval_runs']} interval;"
                " inspect, tension and clean the mesh first"
            )
        mesh = int(sieve["mesh"])
        if kind == "glaze" and mesh < GLAZE_MIN_MESH:
            raise ValidationError(
                f"glaze through {mesh} mesh carries lumps that"
                f" crawl in the firing; glaze wants"
                f" {GLAZE_MIN_MESH} mesh or finer"
            )
        if kind == "slip" and mesh < SLIP_MIN_MESH:
            raise ValidationError(
                f"slip through {mesh} mesh leaves grit that tears"
                f" a cast surface; slip wants {SLIP_MIN_MESH} mesh"
                " or finer"
            )
        rate = _rate_hundredths(mesh)
        # Pace against the mesh band: minutes * rate compared
        # with input_kg_tenths * 10 is minutes against the
        # expected minutes, without floating point.
        pace = minutes * rate
        expected = input_kg_tenths * 10
        if pace < expected:
            raise ValidationError(
                f"{input_kg_tenths / 10:.1f} kg through {mesh}"
                f" mesh in {minutes} minutes is faster than the"
                f" {rate / 100:.2f} kg per minute the mesh can"
                " pass; one of the numbers was not measured"
            )
        blinded = residue_tenths_pct > BLINDED_MIN_RESIDUE_TENTHS_PCT or (
            pace >= 4 * expected
        )
        slow = not blinded and (
            residue_tenths_pct > CLEAN_MAX_RESIDUE_TENTHS_PCT or pace >= 2 * expected
        )
        derived = "blinded" if blinded else "slow" if slow else "clean"
        if outcome != derived:
            raise ValidationError(
                f"{residue_tenths_pct / 10:.1f}% residue in"
                f" {minutes} minutes through {mesh} mesh is a"
                f" {derived} run, whatever the outcome says --"
                f" clean leaves {CLEAN_MAX_RESIDUE_TENTHS_PCT / 10:.1f}%"
                " or less at a working pace, blinded leaves over"
                f" {BLINDED_MIN_RESIDUE_TENTHS_PCT / 10:.1f}% or"
                " takes four times the expected minutes"
            )
        member = members.require_active(store, member_ref)
        cursor = store.conn.execute(
            "INSERT INTO sieve_runs (sieve_id, member_id,"
            " material_name, kind, input_kg_tenths, residue_g,"
            " residue_tenths_pct, minutes, passes, outcome,"
            " ran_on, note, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                sieve["id"],
                member["id"],
                material_name,
                kind,
                input_kg_tenths,
                residue_g,
                residue_tenths_pct,
                minutes,
                passes,
                outcome,
                ran_on.isoformat(),
                note.strip(),
                now_iso(),
            ),
        )
        run_id = int(cursor.lastrowid or 0)
        update_row(
            store,
            "sieves",
            int(sieve["id"]),
            {"runs_since_service": int(sieve["runs_since_service"]) + 1},
            _SIEVE_COLUMNS,
        )
    row = store.one(
        "SELECT r.*, s.code AS sieve_code FROM sieve_runs r"  # noqa: S608
        " JOIN sieves s ON s.id = r.sieve_id WHERE r.id = ?",
        (run_id,),
    )
    if row is None:  # pragma: no cover - row was just written
        raise NotFoundError("sieve run vanished")
    return row


def list_runs(
    store: Store, ref: str | int, *, outcome: str = ""
) -> list[dict[str, Any]]:
    sieve = get_sieve(store, ref)
    clauses = ["r.sieve_id = ?"]
    params: list[Any] = [sieve["id"]]
    if outcome:
        clauses.append("r.outcome = ?")
        params.append(require_choice(outcome, OUTCOMES, "run outcome"))
    return store.all(
        "SELECT r.*, s.code AS sieve_code FROM sieve_runs r"  # noqa: S608
        " JOIN sieves s ON s.id = r.sieve_id"
        f" WHERE {' AND '.join(clauses)} ORDER BY r.ran_on, r.id",
        tuple(params),
    )


def service_sieve(
    store: Store, actor: str, ref: str | int, *, on: str | date, note: str = ""
) -> dict[str, Any]:
    """Inspect, tension and clean the mesh; resets the counter."""
    serviced_on = parse_date(on, "serviced on")
    with store.write(actor, "sieve.service", "sieve"):
        sieve = get_sieve(store, ref)
        if sieve["status"] == "retired":
            raise TransitionError(f"sieve {sieve['code']} is retired")
        store.conn.execute(
            "INSERT INTO sieve_services (sieve_id, serviced_on,"
            " runs_at_service, note, created_at)"
            " VALUES (?, ?, ?, ?, ?)",
            (
                sieve["id"],
                serviced_on.isoformat(),
                sieve["runs_since_service"],
                note.strip(),
                now_iso(),
            ),
        )
        update_row(
            store,
            "sieves",
            int(sieve["id"]),
            {"runs_since_service": 0, "last_service_on": serviced_on.isoformat()},
            _SIEVE_COLUMNS,
        )
    return get_sieve(store, ref)


def set_sieve_status(
    store: Store, actor: str, ref: str | int, *, status: str
) -> dict[str, Any]:
    status = require_choice(status, SIEVE_STATUSES, "sieve status")
    with store.write(actor, "sieve.status", "sieve"):
        sieve = get_sieve(store, ref)
        if sieve["status"] == "retired" and status != "retired":
            raise TransitionError(
                f"sieve {sieve['code']} is retired; retirement is final"
            )
        update_row(
            store,
            "sieves",
            int(sieve["id"]),
            {"status": status},
            _SIEVE_COLUMNS,
        )
    return get_sieve(store, ref)


def sieves_attention(store: Store, *, on: str | date) -> list[dict[str, Any]]:
    today = parse_date(on, "attention on")
    attention = []
    for sieve in list_sieves(store):
        if sieve["status"] == "retired":
            continue
        reasons = []
        if sieve["status"] == "maintenance":
            reasons.append("in_maintenance")
        if sieve["service_due"]:
            reasons.append("service_due")
        elif (
            int(sieve["runs_since_service"]) * 5
            >= int(sieve["service_interval_runs"]) * 4
        ):
            reasons.append("service_nearly_due")
        last = sieve.get("last_service_on") or sieve.get("acquired_on")
        if last and (today - parse_date(str(last))).days > 730:
            reasons.append("unserviced_over_two_years")
        if int(sieve["runs"]) >= 5 and int(sieve["success_pct"] or 0) < 60:
            reasons.append("poor_run_record")
        if int(sieve["runs"]) == 0 and sieve["status"] == "active":
            reasons.append("never_used")
        if reasons:
            attention.append({**sieve, "reasons": reasons})
    return attention


def sieves_report(store: Store) -> dict[str, Any]:
    sieves = [
        {
            "code": s["code"],
            "mesh": s["mesh"],
            "aperture_microns": s["aperture_microns"],
            "material": s["material"],
            "diameter_cm": s["diameter_cm"],
            "runs": s["runs"],
            "success_pct": s["success_pct"],
            "input_kg": int(s["input_kg_tenths"]) / 10,
            "runs_since_service": s["runs_since_service"],
        }
        for s in list_sieves(store)
    ]
    outcomes = store.all(
        "SELECT outcome, COUNT(*) AS runs FROM sieve_runs"
        " GROUP BY outcome ORDER BY runs DESC, outcome"
    )
    warnings = [
        f"sieve {s['code']} runs clean only"
        f" {s['success_pct']}% of {s['runs']} runs; check for a"
        " stretched, torn or filmed mesh"
        for s in sieves
        if int(s["runs"]) >= 5
        and s["success_pct"] is not None
        and int(s["success_pct"]) < 60
    ]
    return {"sieves": sieves, "outcomes": outcomes, "warnings": warnings}


def sieves_summary(store: Store, *, on: str | date) -> dict[str, Any]:
    sieves = list_sieves(store)
    return {
        "sieves": len(sieves),
        "active": sum(1 for s in sieves if s["status"] == "active"),
        "runs": sum(int(s["runs"]) for s in sieves),
        "clean_runs": sum(int(s["clean_runs"]) for s in sieves),
        "input_kg": sum(int(s["input_kg_tenths"]) for s in sieves) / 10,
        "attention": [str(s["code"]) for s in sieves_attention(store, on=on)],
    }
