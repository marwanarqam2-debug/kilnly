"""Blungers: mixing clay and water into an even slurry.

Before the filter press, before casting, before a glaze bucket
is topped up, dry clay meets water in the blunger: a tank, a
motor, and a propeller or paddle that keeps the whole volume
moving until every lump has slaked and dispersed. A good
batch pours like single cream at a known specific gravity,
passes the sieve with almost nothing left behind, and settles
slowly because a whisper of deflocculant keeps the particles
apart. A bad batch hides dry cores that survive to the press,
or carries so much deflocculant it turns thixotropic and
refuses to drain. This module registers each blunger by tank
size, blade and motor, records every batch, and tracks how
many batches the blade, seals and motor have done since they
were last serviced.

The rules are the arithmetic of slurry. Solids content is
computed from the dry clay and water actually weighed in, not
declared: it must sit in the band that pours and pumps, and
under the ceiling the blade can keep moving. Specific gravity
is checked against that solids content, because a hydrometer
reading far from what the recipe implies means one of the two
numbers is invented. Deflocculant is dosed per kilogram of
dry clay, and the dose is judged: none at all in a thick
slurry settles overnight, and a heavy hand makes the batch
gel -- an over-deflocculated verdict at a timid dose, or a
smooth verdict at a heavy one, is refused. Mixing time
scales with tank volume, and the sieve residue decides the
verdicts: smooth means almost nothing stayed on the mesh,
lumpy means something did. Outcomes -- smooth, lumpy,
over-deflocculated, settled -- are kept per batch so a blade
wearing thin shows up in the report before reclaim day does.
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

BLUNGER_STATUSES = ("active", "maintenance", "retired")
BLADES = ("propeller", "paddle")
OUTCOMES = ("smooth", "lumpy", "over_deflocculated", "settled")
SOLIDS_LOW_TENTHS = 250
SOLIDS_HIGH_TENTHS = 650
SMOOTH_MAX_RESIDUE_TENTHS = 20
LUMPY_MIN_RESIDUE_TENTHS = 10
MAX_DEFLOCCULANT_G_PER_KG_TENTHS = 50
OVER_DEFLOCCULATED_MIN_G_PER_KG_TENTHS = 30
SMOOTH_MAX_G_PER_KG_TENTHS = 30
SG_TOLERANCE_HUNDREDTHS = 8
_BLUNGER_COLUMNS = frozenset({"status", "batches_since_service", "last_service_on"})


def _batch_aggregates(store: Store, ids: list[int]) -> dict[int, dict[str, Any]]:
    """Batch counts for many blungers in one GROUP BY query."""
    if not ids:
        return {}
    marks = ", ".join("?" for _ in ids)
    rows = store.all(
        "SELECT blunger_id, COUNT(*) AS batches,"  # noqa: S608
        " COALESCE(SUM(dry_kg_tenths), 0) AS dry_kg,"
        " COALESCE(SUM(CASE WHEN outcome = 'smooth' THEN 1 ELSE 0 END), 0)"
        f" AS smooth FROM blunge_batches WHERE blunger_id IN ({marks})"
        " GROUP BY blunger_id",
        tuple(ids),
    )
    return {int(row["blunger_id"]): row for row in rows}


def _decorate(row: dict[str, Any], batches: dict[str, Any] | None) -> dict[str, Any]:
    total = int((batches or {}).get("batches") or 0)
    smooth = int((batches or {}).get("smooth") or 0)
    return {
        **row,
        "batches": total,
        "smooth_batches": smooth,
        "dry_kg_tenths": int((batches or {}).get("dry_kg") or 0),
        "success_pct": round(100 * smooth / total) if total else None,
        "service_due": int(row["batches_since_service"])
        >= int(row["service_interval_batches"]),
    }


def get_blunger(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "blungers", ref)
    if row is None:
        raise NotFoundError(f"blunger not found: {ref}")
    return _decorate(
        row, _batch_aggregates(store, [int(row["id"])]).get(int(row["id"]))
    )


def list_blungers(
    store: Store, *, status: str = "", blade: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, BLUNGER_STATUSES, "blunger status"))
    if blade:
        clauses.append("blade = ?")
        params.append(require_choice(blade, BLADES, "blunger blade"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM blungers{where} ORDER BY code",  # noqa: S608
        tuple(params),
    )
    aggregates = _batch_aggregates(store, [int(row["id"]) for row in rows])
    return [_decorate(row, aggregates.get(int(row["id"]))) for row in rows]


def add_blunger(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    tank_litres: int,
    blade: str,
    motor_kw_tenths: int,
    max_solids_tenths: int,
    service_interval_batches: int = 100,
    acquired_on: str | date | None = None,
) -> dict[str, Any]:
    """Register a blunger with tank, blade and solids ceiling."""
    code = require_code(code, "blunger code")
    name = require_text(name, "blunger name")
    require_range(tank_litres, 50, 2000, "tank litres")
    blade = require_choice(blade, BLADES, "blunger blade")
    require_range(motor_kw_tenths, 3, 100, "motor kw tenths")
    require_range(max_solids_tenths, 300, 700, "max solids tenths")
    if tank_litres > 800 and blade == "propeller":
        raise ValidationError(
            f"a propeller cannot keep {tank_litres} litres turning"
            " over; tanks this size want a paddle that sweeps"
            " the whole volume"
        )
    if blade == "propeller" and max_solids_tenths > 600:
        raise ValidationError(
            f"a propeller stalls above 60.0% solids, so a"
            f" {max_solids_tenths / 10:.1f}% ceiling is a promise"
            " the blade cannot keep"
        )
    if motor_kw_tenths * 20 < tank_litres:
        raise ValidationError(
            f"a {motor_kw_tenths / 10:.1f} kW motor on a"
            f" {tank_litres} litre tank will not keep slurry"
            " moving; allow at least half a kilowatt per hundred"
            " litres"
        )
    require_range(service_interval_batches, 2, 1000, "service interval batches")
    acquired = (
        parse_date(acquired_on, "acquired on").isoformat() if acquired_on else None
    )
    try:
        with store.write(
            actor, "blunger.add_blunger", "blunger", detail={"code": code}
        ):
            cursor = store.conn.execute(
                "INSERT INTO blungers (code, name, tank_litres, blade,"
                " motor_kw_tenths, max_solids_tenths,"
                " service_interval_batches, batches_since_service,"
                " status, acquired_on, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, 0, 'active', ?, ?)",
                (
                    code,
                    name,
                    tank_litres,
                    blade,
                    motor_kw_tenths,
                    max_solids_tenths,
                    service_interval_batches,
                    acquired,
                    now_iso(),
                ),
            )
            blunger_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"blunger code already exists: {code}"
        ) from exc
    return get_blunger(store, blunger_id)


def expected_slurry(*, dry_kg_tenths: int, solids_tenths: int) -> dict[str, Any]:
    """Water to add, and the specific gravity to expect."""
    require_range(dry_kg_tenths, 10, 100000, "dry kg tenths")
    require_range(solids_tenths, 100, 800, "solids tenths")
    water_tenths = dry_kg_tenths * (1000 - solids_tenths) // solids_tenths
    # Clay minerals run near 2.6 specific gravity, so a slurry's
    # density climbs roughly six hundredths per ten points of
    # solids -- close enough to catch an invented hydrometer
    # reading without pretending to be a laboratory.
    sg_hundredths = 100 + solids_tenths * 6 // 100
    return {
        "dry_kg": dry_kg_tenths / 10,
        "solids_pct": solids_tenths / 10,
        "water_litres": water_tenths / 10,
        "slurry_litres": (dry_kg_tenths + water_tenths) / 10,
        "expected_specific_gravity": sg_hundredths / 100,
    }


def record_batch(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    member_ref: str | int,
    clay_name: str,
    dry_kg_tenths: int,
    water_litres_tenths: int,
    deflocculant_g: int,
    minutes: int,
    specific_gravity_hundredths: int,
    sieve_residue_tenths: int,
    outcome: str,
    on: str | date,
    note: str = "",
) -> dict[str, Any]:
    """One blunged batch, with solids, gravity and dose rules."""
    clay_name = require_text(clay_name, "clay name")
    require_range(dry_kg_tenths, 10, 100000, "dry kg tenths")
    require_range(water_litres_tenths, 10, 100000, "water litres tenths")
    require_range(deflocculant_g, 0, 10000, "deflocculant g")
    require_range(minutes, 1, 1440, "minutes")
    require_range(specific_gravity_hundredths, 100, 200, "specific gravity hundredths")
    require_range(sieve_residue_tenths, 0, 500, "sieve residue tenths")
    solids_tenths = round(1000 * dry_kg_tenths / (dry_kg_tenths + water_litres_tenths))
    if not SOLIDS_LOW_TENTHS <= solids_tenths <= SOLIDS_HIGH_TENTHS:
        raise ValidationError(
            f"{dry_kg_tenths / 10:.1f} kg of dry clay in"
            f" {water_litres_tenths / 10:.1f} litres of water is"
            f" {solids_tenths / 10:.1f}% solids, outside the"
            f" {SOLIDS_LOW_TENTHS / 10:.1f}-"
            f"{SOLIDS_HIGH_TENTHS / 10:.1f}% band that pours and"
            " pumps; thinner wastes press cycles, thicker will"
            " not disperse"
        )
    expected = expected_slurry(dry_kg_tenths=dry_kg_tenths, solids_tenths=solids_tenths)
    expected_sg = round(float(expected["expected_specific_gravity"]) * 100)
    if abs(specific_gravity_hundredths - expected_sg) > SG_TOLERANCE_HUNDREDTHS:
        raise ValidationError(
            f"specific gravity {specific_gravity_hundredths / 100:.2f}"
            f" does not match {solids_tenths / 10:.1f}% solids,"
            f" which reads near {expected_sg / 100:.2f}; one of"
            " the two numbers was not measured"
        )
    dose_tenths = round(deflocculant_g * 100 / dry_kg_tenths)
    if dose_tenths > MAX_DEFLOCCULANT_G_PER_KG_TENTHS:
        raise ValidationError(
            f"{dose_tenths / 10:.1f} g of deflocculant per kilogram"
            " of dry clay gels the batch solid; the working"
            " ceiling is"
            f" {MAX_DEFLOCCULANT_G_PER_KG_TENTHS / 10:.1f} g/kg"
        )
    outcome = require_choice(outcome, OUTCOMES, "batch outcome")
    if outcome == "smooth" and sieve_residue_tenths > SMOOTH_MAX_RESIDUE_TENTHS:
        raise ValidationError(
            f"{sieve_residue_tenths / 10:.1f}% stayed on the sieve;"
            " that batch is lumpy, whatever the outcome says --"
            " smooth leaves"
            f" {SMOOTH_MAX_RESIDUE_TENTHS / 10:.1f}% or less"
        )
    if outcome == "lumpy" and sieve_residue_tenths < LUMPY_MIN_RESIDUE_TENTHS:
        raise ValidationError(
            f"only {sieve_residue_tenths / 10:.1f}% stayed on the"
            " sieve; that is a smooth batch, not a lumpy one"
        )
    if (
        outcome == "over_deflocculated"
        and dose_tenths < OVER_DEFLOCCULATED_MIN_G_PER_KG_TENTHS
    ):
        raise ValidationError(
            f"at {dose_tenths / 10:.1f} g/kg the batch is not"
            " over-deflocculated; that verdict starts at"
            f" {OVER_DEFLOCCULATED_MIN_G_PER_KG_TENTHS / 10:.1f}"
            " g/kg"
        )
    if outcome == "smooth" and dose_tenths > SMOOTH_MAX_G_PER_KG_TENTHS:
        raise ValidationError(
            f"a smooth verdict at {dose_tenths / 10:.1f} g/kg is"
            " a gel waiting to happen; smooth takes"
            f" {SMOOTH_MAX_G_PER_KG_TENTHS / 10:.1f} g/kg or less"
        )
    if outcome == "settled" and deflocculant_g > 0:
        raise ValidationError(
            "a deflocculated batch does not settle overnight;"
            " if it settled, either the dose or the verdict is"
            " wrong"
        )
    batched_on = parse_date(on, "batched on")
    with store.write(actor, "blunger.batch", "blunger"):
        blunger = get_blunger(store, ref)
        if blunger["status"] != "active":
            raise TransitionError(
                f"blunger {blunger['code']} is {blunger['status']};"
                " batches need an active blunger"
            )
        if blunger["service_due"]:
            raise TransitionError(
                f"blunger {blunger['code']} has run"
                f" {blunger['batches_since_service']} batches of"
                f" its {blunger['service_interval_batches']}"
                " interval; service the blade and seals first"
            )
        if solids_tenths > int(blunger["max_solids_tenths"]):
            raise ValidationError(
                f"{solids_tenths / 10:.1f}% solids passes the"
                f" {int(blunger['max_solids_tenths']) / 10:.1f}%"
                f" ceiling of {blunger['code']}; the blade would"
                " stall in its own slurry"
            )
        volume_tenths = dry_kg_tenths + water_litres_tenths
        if volume_tenths > int(blunger["tank_litres"]) * 10:
            raise ValidationError(
                f"about {volume_tenths / 10:.1f} litres of slurry"
                f" in a {blunger['tank_litres']} litre tank is a"
                " spill with a motor attached"
            )
        min_minutes = max(10, int(blunger["tank_litres"]) // 20)
        if minutes < min_minutes:
            raise ValidationError(
                f"{minutes} minutes cannot disperse a"
                f" {blunger['tank_litres']} litre tank; allow at"
                f" least {min_minutes} minutes or dry cores"
                " survive to the press"
            )
        member = members.require_active(store, member_ref)
        cursor = store.conn.execute(
            "INSERT INTO blunge_batches (blunger_id, member_id,"
            " clay_name, dry_kg_tenths, water_litres_tenths,"
            " deflocculant_g, minutes,"
            " specific_gravity_hundredths, sieve_residue_tenths,"
            " solids_tenths, dose_g_per_kg_tenths, outcome,"
            " batched_on, note, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                blunger["id"],
                member["id"],
                clay_name,
                dry_kg_tenths,
                water_litres_tenths,
                deflocculant_g,
                minutes,
                specific_gravity_hundredths,
                sieve_residue_tenths,
                solids_tenths,
                dose_tenths,
                outcome,
                batched_on.isoformat(),
                note.strip(),
                now_iso(),
            ),
        )
        batch_id = int(cursor.lastrowid or 0)
        update_row(
            store,
            "blungers",
            int(blunger["id"]),
            {"batches_since_service": int(blunger["batches_since_service"]) + 1},
            _BLUNGER_COLUMNS,
        )
    row = store.one(
        "SELECT b.*, t.code AS blunger_code FROM blunge_batches b"  # noqa: S608
        " JOIN blungers t ON t.id = b.blunger_id WHERE b.id = ?",
        (batch_id,),
    )
    if row is None:  # pragma: no cover - row was just written
        raise NotFoundError("blunge batch vanished")
    return row


def list_batches(
    store: Store, ref: str | int, *, outcome: str = ""
) -> list[dict[str, Any]]:
    blunger = get_blunger(store, ref)
    clauses = ["b.blunger_id = ?"]
    params: list[Any] = [blunger["id"]]
    if outcome:
        clauses.append("b.outcome = ?")
        params.append(require_choice(outcome, OUTCOMES, "batch outcome"))
    return store.all(
        "SELECT b.*, t.code AS blunger_code FROM blunge_batches b"  # noqa: S608
        " JOIN blungers t ON t.id = b.blunger_id"
        f" WHERE {' AND '.join(clauses)} ORDER BY b.batched_on, b.id",
        tuple(params),
    )


def service_blunger(
    store: Store, actor: str, ref: str | int, *, on: str | date, note: str = ""
) -> dict[str, Any]:
    """Service blade, seals and motor; resets the batch counter."""
    serviced_on = parse_date(on, "serviced on")
    with store.write(actor, "blunger.service", "blunger"):
        blunger = get_blunger(store, ref)
        if blunger["status"] == "retired":
            raise TransitionError(f"blunger {blunger['code']} is retired")
        store.conn.execute(
            "INSERT INTO blunger_services (blunger_id, serviced_on,"
            " batches_at_service, note, created_at)"
            " VALUES (?, ?, ?, ?, ?)",
            (
                blunger["id"],
                serviced_on.isoformat(),
                blunger["batches_since_service"],
                note.strip(),
                now_iso(),
            ),
        )
        update_row(
            store,
            "blungers",
            int(blunger["id"]),
            {"batches_since_service": 0, "last_service_on": serviced_on.isoformat()},
            _BLUNGER_COLUMNS,
        )
    return get_blunger(store, ref)


def set_blunger_status(
    store: Store, actor: str, ref: str | int, *, status: str
) -> dict[str, Any]:
    status = require_choice(status, BLUNGER_STATUSES, "blunger status")
    with store.write(actor, "blunger.status", "blunger"):
        blunger = get_blunger(store, ref)
        if blunger["status"] == "retired" and status != "retired":
            raise TransitionError(
                f"blunger {blunger['code']} is retired; retirement" " is final"
            )
        update_row(
            store,
            "blungers",
            int(blunger["id"]),
            {"status": status},
            _BLUNGER_COLUMNS,
        )
    return get_blunger(store, ref)


def blungers_attention(store: Store, *, on: str | date) -> list[dict[str, Any]]:
    today = parse_date(on, "attention on")
    attention = []
    for blunger in list_blungers(store):
        if blunger["status"] == "retired":
            continue
        reasons = []
        if blunger["status"] == "maintenance":
            reasons.append("in_maintenance")
        if blunger["service_due"]:
            reasons.append("service_due")
        elif (
            int(blunger["batches_since_service"]) * 5
            >= int(blunger["service_interval_batches"]) * 4
        ):
            reasons.append("service_nearly_due")
        last = blunger.get("last_service_on") or blunger.get("acquired_on")
        if last and (today - parse_date(str(last))).days > 730:
            reasons.append("unserviced_over_two_years")
        if int(blunger["batches"]) >= 5 and int(blunger["success_pct"] or 0) < 60:
            reasons.append("poor_batch_record")
        if int(blunger["batches"]) == 0 and blunger["status"] == "active":
            reasons.append("never_used")
        if reasons:
            attention.append({**blunger, "reasons": reasons})
    return attention


def blungers_report(store: Store) -> dict[str, Any]:
    blungers = [
        {
            "code": b["code"],
            "tank_litres": b["tank_litres"],
            "blade": b["blade"],
            "batches": b["batches"],
            "success_pct": b["success_pct"],
            "dry_kg": int(b["dry_kg_tenths"]) / 10,
            "batches_since_service": b["batches_since_service"],
        }
        for b in list_blungers(store)
    ]
    outcomes = store.all(
        "SELECT outcome, COUNT(*) AS batches FROM blunge_batches"
        " GROUP BY outcome ORDER BY batches DESC, outcome"
    )
    warnings = [
        f"blunger {b['code']} makes smooth slurry only"
        f" {b['success_pct']}% of {b['batches']} batches; check"
        " blade wear, mixing time and deflocculant dose"
        for b in blungers
        if int(b["batches"]) >= 5
        and b["success_pct"] is not None
        and int(b["success_pct"]) < 60
    ]
    return {"blungers": blungers, "outcomes": outcomes, "warnings": warnings}


def blungers_summary(store: Store, *, on: str | date) -> dict[str, Any]:
    blungers = list_blungers(store)
    return {
        "blungers": len(blungers),
        "active": sum(1 for b in blungers if b["status"] == "active"),
        "batches": sum(int(b["batches"]) for b in blungers),
        "smooth_batches": sum(int(b["smooth_batches"]) for b in blungers),
        "dry_kg": sum(int(b["dry_kg_tenths"]) for b in blungers) / 10,
        "attention": [str(b["code"]) for b in blungers_attention(store, on=on)],
    }
