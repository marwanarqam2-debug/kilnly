"""Clay traps: keeping studio solids out of the drains.

Every sink in a pottery studio washes clay, glaze and plaster
toward the drain, and drains answer by silting up and then
blocking at the worst possible moment. A clay trap (a sediment
trap, a solids interceptor) sits under the sink: waste water
enters one chamber, slows, drops its solids, and leaves
clearer than it arrived. The trap only works while it has
room: once sediment fills most of the volume the water rushes
through carrying everything with it, and the trap becomes a
pipe with delusions. This module registers each trap by
capacity, chambers and the sinks it serves, records
inspections of what has settled, and tracks how many
inspections have passed since it was last cleaned out.

The rules are the arithmetic of settling. A trap needs enough
capacity per sink or the flow passes too fast for anything to
drop; three chambers in a small box are partitions, not
settling stages. Inspections are judged honestly: clear means
the outflow really is clear and the sediment is not yet half
the trap, cloudy means it visibly is not, and at eighty
percent full the only honest verdict is overdue, whatever the
water looks like today. The pH of the outflow must sit in the
discharge band, because glaze washings can carry it out of
that band. Flow tells its own story: a blocked sink over a
nearly empty trap is blocked somewhere else, and free flow
through a trap that is ninety percent sediment is not
believable. Cleaning records what came out and where it went,
and resets the inspection counter.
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

CLAYTRAP_STATUSES = ("active", "maintenance", "retired")
MATERIALS = ("plastic", "steel", "concrete")
FLOWS = ("free", "slow", "blocked")
OUTCOMES = ("clear", "cloudy", "overdue")
DISPOSALS = ("reclaim", "landfill", "hazardous")
MIN_LITRES_PER_SINK = 15
CLEAR_MAX_TURBIDITY_NTU = 50
CLOUDY_MIN_SEDIMENT_PCT = 50
OVERDUE_MIN_SEDIMENT_PCT = 80
PH_LOW_TENTHS = 60
PH_HIGH_TENTHS = 90
BLOCKED_MIN_SEDIMENT_PCT = 60
FREE_FLOW_MAX_SEDIMENT_PCT = 90
MAX_SEDIMENT_KG_TENTHS_PER_LITRE = 16
_CLAYTRAP_COLUMNS = frozenset(
    {
        "status",
        "inspections_since_cleaning",
        "last_cleaned_on",
        "last_sediment_pct",
    }
)


def _trap_aggregates(
    store: Store, ids: list[int]
) -> tuple[dict[int, dict[str, Any]], dict[int, dict[str, Any]]]:
    """Inspection and cleaning counts for many traps, two queries."""
    if not ids:
        return {}, {}
    marks = ", ".join("?" for _ in ids)
    inspections = store.all(
        "SELECT clay_trap_id, COUNT(*) AS inspections,"  # noqa: S608
        " COALESCE(SUM(CASE WHEN outcome = 'clear' THEN 1 ELSE 0 END), 0)"
        f" AS clear FROM trap_inspections WHERE clay_trap_id IN ({marks})"
        " GROUP BY clay_trap_id",
        tuple(ids),
    )
    cleanings = store.all(
        "SELECT clay_trap_id, COUNT(*) AS cleanings,"  # noqa: S608
        " COALESCE(SUM(sediment_kg_tenths), 0) AS sediment_kg"
        f" FROM trap_cleanings WHERE clay_trap_id IN ({marks})"
        " GROUP BY clay_trap_id",
        tuple(ids),
    )
    return (
        {int(row["clay_trap_id"]): row for row in inspections},
        {int(row["clay_trap_id"]): row for row in cleanings},
    )


def _decorate(
    row: dict[str, Any],
    inspections: dict[str, Any] | None,
    cleanings: dict[str, Any] | None,
) -> dict[str, Any]:
    total = int((inspections or {}).get("inspections") or 0)
    clear = int((inspections or {}).get("clear") or 0)
    return {
        **row,
        "inspections": total,
        "clear_inspections": clear,
        "cleanings": int((cleanings or {}).get("cleanings") or 0),
        "sediment_removed_kg_tenths": int((cleanings or {}).get("sediment_kg") or 0),
        "success_pct": round(100 * clear / total) if total else None,
        "cleaning_due": int(row["inspections_since_cleaning"])
        >= int(row["service_interval_inspections"]),
    }


def get_claytrap(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "clay_traps", ref)
    if row is None:
        raise NotFoundError(f"clay trap not found: {ref}")
    inspections, cleanings = _trap_aggregates(store, [int(row["id"])])
    return _decorate(
        row,
        inspections.get(int(row["id"])),
        cleanings.get(int(row["id"])),
    )


def list_claytraps(
    store: Store, *, status: str = "", material: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, CLAYTRAP_STATUSES, "clay trap status"))
    if material:
        clauses.append("material = ?")
        params.append(require_choice(material, MATERIALS, "clay trap material"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM clay_traps{where} ORDER BY code",  # noqa: S608
        tuple(params),
    )
    inspections, cleanings = _trap_aggregates(store, [int(row["id"]) for row in rows])
    return [
        _decorate(
            row,
            inspections.get(int(row["id"])),
            cleanings.get(int(row["id"])),
        )
        for row in rows
    ]


def add_claytrap(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    capacity_litres: int,
    chambers: int,
    material: str,
    sinks_served: int,
    service_interval_inspections: int = 12,
    acquired_on: str | date | None = None,
) -> dict[str, Any]:
    """Register a clay trap with capacity, chambers and sinks."""
    code = require_code(code, "clay trap code")
    name = require_text(name, "clay trap name")
    require_range(capacity_litres, 20, 500, "capacity litres")
    require_range(chambers, 1, 3, "chambers")
    material = require_choice(material, MATERIALS, "clay trap material")
    require_range(sinks_served, 1, 12, "sinks served")
    if capacity_litres < sinks_served * MIN_LITRES_PER_SINK:
        raise ValidationError(
            f"{capacity_litres} litres for {sinks_served} sinks is"
            f" under {MIN_LITRES_PER_SINK} litres a sink; an"
            " undersized trap passes solids straight through"
            " because the water never slows enough to drop them"
        )
    if chambers == 3 and capacity_litres < 60:
        raise ValidationError(
            f"three chambers in {capacity_litres} litres are"
            " partitions, not settling stages; a three-chamber"
            " trap wants at least 60 litres so each chamber can"
            " actually slow the flow"
        )
    if material == "concrete" and capacity_litres < 40:
        raise ValidationError(
            f"a {capacity_litres} litre concrete trap is too"
            " small to cast sensibly; the walls would be most of"
            " the volume and the weight all of the problem --"
            " plastic serves under 40 litres"
        )
    if material == "steel" and capacity_litres > 300:
        raise ValidationError(
            f"a {capacity_litres} litre steel trap is a corrosion"
            " and handling problem waiting under the sinks;"
            " past 300 litres, concrete carries the volume"
            " without rusting through"
        )
    require_range(service_interval_inspections, 2, 100, "service interval inspections")
    acquired = (
        parse_date(acquired_on, "acquired on").isoformat() if acquired_on else None
    )
    try:
        with store.write(
            actor, "claytrap.add_claytrap", "claytrap", detail={"code": code}
        ):
            cursor = store.conn.execute(
                "INSERT INTO clay_traps (code, name, capacity_litres,"
                " chambers, material, sinks_served,"
                " service_interval_inspections,"
                " inspections_since_cleaning, last_sediment_pct,"
                " status, acquired_on, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, 0, 0, 'active', ?, ?)",
                (
                    code,
                    name,
                    capacity_litres,
                    chambers,
                    material,
                    sinks_served,
                    service_interval_inspections,
                    acquired,
                    now_iso(),
                ),
            )
            clay_trap_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"clay trap code already exists: {code}"
        ) from exc
    return get_claytrap(store, clay_trap_id)


def expected_capacity(*, sinks_served: int, daily_litres: int) -> dict[str, Any]:
    """Minimum trap capacity, chambers and cleaning rhythm."""
    require_range(sinks_served, 1, 12, "sinks served")
    require_range(daily_litres, 5, 2000, "daily litres")
    # Two floors: fifteen litres a sink so the flow slows, and
    # half a day's wash water so a busy morning does not flush
    # yesterday's sediment onward. Round up to a size a
    # catalogue actually sells.
    raw = max(sinks_served * MIN_LITRES_PER_SINK, (daily_litres + 1) // 2)
    minimum = ((raw + 9) // 10) * 10
    chambers = 1 if minimum < 60 else 2 if minimum < 180 else 3
    # Roughly half a percent of wash water stays behind as
    # sediment over a 250-day studio year; clean at half full.
    sediment_litres_year = daily_litres * 250 * 5 // 1000
    usable = max(1, minimum // 2)
    cleanings = -(-sediment_litres_year // usable)
    return {
        "sinks_served": sinks_served,
        "daily_litres": daily_litres,
        "minimum_capacity_litres": minimum,
        "capacity_per_sink_litres": round(minimum / sinks_served, 1),
        "recommended_chambers": chambers,
        "cleanings_per_year": max(1, cleanings),
    }


def record_inspection(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    member_ref: str | int,
    sediment_pct: int,
    turbidity_ntu: int,
    ph_tenths: int,
    flow: str,
    outcome: str,
    on: str | date,
    note: str = "",
) -> dict[str, Any]:
    """One trap inspection, with verdict and discharge rules."""
    require_range(sediment_pct, 0, 100, "sediment pct")
    require_range(turbidity_ntu, 0, 1000, "turbidity ntu")
    require_range(ph_tenths, 0, 140, "ph tenths")
    flow = require_choice(flow, FLOWS, "trap flow")
    outcome = require_choice(outcome, OUTCOMES, "inspection outcome")
    if not PH_LOW_TENTHS <= ph_tenths <= PH_HIGH_TENTHS:
        raise ValidationError(
            f"outflow at pH {ph_tenths / 10:.1f} is outside the"
            f" {PH_LOW_TENTHS / 10:.1f}-{PH_HIGH_TENTHS / 10:.1f}"
            " discharge band; glaze washings have carried it"
            " there, and that water does not go to the drain"
            " until the cause is found"
        )
    if sediment_pct >= OVERDUE_MIN_SEDIMENT_PCT and outcome != "overdue":
        raise ValidationError(
            f"at {sediment_pct}% full the trap is overdue for"
            f" cleaning, whatever the outflow looks like; a"
            f" {outcome} verdict at"
            f" {OVERDUE_MIN_SEDIMENT_PCT}% or more sediment is"
            " not honest"
        )
    if outcome == "clear" and turbidity_ntu > CLEAR_MAX_TURBIDITY_NTU:
        raise ValidationError(
            f"outflow at {turbidity_ntu} NTU is cloudy, whatever"
            " the outcome says -- clear reads"
            f" {CLEAR_MAX_TURBIDITY_NTU} NTU or less"
        )
    if outcome == "clear" and sediment_pct >= CLOUDY_MIN_SEDIMENT_PCT:
        raise ValidationError(
            f"a trap {sediment_pct}% full is not clearing"
            " properly even on a good day; clear takes under"
            f" {CLOUDY_MIN_SEDIMENT_PCT}% sediment"
        )
    if (
        outcome == "cloudy"
        and turbidity_ntu <= CLEAR_MAX_TURBIDITY_NTU
        and sediment_pct < CLOUDY_MIN_SEDIMENT_PCT
    ):
        raise ValidationError(
            f"outflow at {turbidity_ntu} NTU over"
            f" {sediment_pct}% sediment is a clear inspection,"
            " not a cloudy one"
        )
    if outcome == "overdue" and sediment_pct < OVERDUE_MIN_SEDIMENT_PCT:
        raise ValidationError(
            f"at {sediment_pct}% full the trap is not overdue"
            f" yet; that verdict starts at"
            f" {OVERDUE_MIN_SEDIMENT_PCT}% sediment"
        )
    if flow == "blocked" and sediment_pct < BLOCKED_MIN_SEDIMENT_PCT:
        raise ValidationError(
            f"a blocked sink over a trap only {sediment_pct}%"
            " full is blocked somewhere else; check the pipes"
            " before blaming the trap"
        )
    if flow == "free" and sediment_pct >= FREE_FLOW_MAX_SEDIMENT_PCT:
        raise ValidationError(
            f"free flow through a trap {sediment_pct}% full of"
            " sediment is not believable; the water has almost"
            " nowhere left to go"
        )
    inspected_on = parse_date(on, "inspected on")
    with store.write(actor, "claytrap.inspection", "claytrap"):
        trap = get_claytrap(store, ref)
        if trap["status"] != "active":
            raise TransitionError(
                f"clay trap {trap['code']} is {trap['status']};"
                " inspections need an active trap"
            )
        if trap["cleaning_due"]:
            raise TransitionError(
                f"clay trap {trap['code']} has had"
                f" {trap['inspections_since_cleaning']} inspections"
                f" of its {trap['service_interval_inspections']}"
                " interval; clean it out before inspecting again"
            )
        member = members.require_active(store, member_ref)
        sediment_litres_tenths = int(trap["capacity_litres"]) * sediment_pct // 10
        cursor = store.conn.execute(
            "INSERT INTO trap_inspections (clay_trap_id, member_id,"
            " sediment_pct, sediment_litres_tenths, turbidity_ntu,"
            " ph_tenths, flow, outcome, inspected_on, note,"
            " created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                trap["id"],
                member["id"],
                sediment_pct,
                sediment_litres_tenths,
                turbidity_ntu,
                ph_tenths,
                flow,
                outcome,
                inspected_on.isoformat(),
                note.strip(),
                now_iso(),
            ),
        )
        inspection_id = int(cursor.lastrowid or 0)
        update_row(
            store,
            "clay_traps",
            int(trap["id"]),
            {
                "inspections_since_cleaning": int(trap["inspections_since_cleaning"])
                + 1,
                "last_sediment_pct": sediment_pct,
            },
            _CLAYTRAP_COLUMNS,
        )
    row = store.one(
        "SELECT i.*, t.code AS clay_trap_code FROM trap_inspections i"  # noqa: S608
        " JOIN clay_traps t ON t.id = i.clay_trap_id WHERE i.id = ?",
        (inspection_id,),
    )
    if row is None:  # pragma: no cover - row was just written
        raise NotFoundError("trap inspection vanished")
    return row


def list_inspections(
    store: Store, ref: str | int, *, outcome: str = ""
) -> list[dict[str, Any]]:
    trap = get_claytrap(store, ref)
    clauses = ["i.clay_trap_id = ?"]
    params: list[Any] = [trap["id"]]
    if outcome:
        clauses.append("i.outcome = ?")
        params.append(require_choice(outcome, OUTCOMES, "inspection outcome"))
    return store.all(
        "SELECT i.*, t.code AS clay_trap_code FROM trap_inspections i"  # noqa: S608
        " JOIN clay_traps t ON t.id = i.clay_trap_id"
        f" WHERE {' AND '.join(clauses)} ORDER BY i.inspected_on, i.id",
        tuple(params),
    )


def clean_claytrap(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    on: str | date,
    sediment_kg_tenths: int,
    disposal: str,
    note: str = "",
) -> dict[str, Any]:
    """Clean out the sediment; resets the inspection counter."""
    require_range(sediment_kg_tenths, 0, 100000, "sediment kg tenths")
    disposal = require_choice(disposal, DISPOSALS, "sediment disposal")
    cleaned_on = parse_date(on, "cleaned on")
    with store.write(actor, "claytrap.clean", "claytrap"):
        trap = get_claytrap(store, ref)
        if trap["status"] == "retired":
            raise TransitionError(f"clay trap {trap['code']} is retired")
        max_kg_tenths = int(trap["capacity_litres"]) * MAX_SEDIMENT_KG_TENTHS_PER_LITRE
        if sediment_kg_tenths > max_kg_tenths:
            raise ValidationError(
                f"{sediment_kg_tenths / 10:.1f} kg of sediment"
                f" cannot come out of a {trap['capacity_litres']}"
                " litre trap; even solid wet clay runs about"
                f" {max_kg_tenths / 10:.1f} kg at that volume"
            )
        if int(trap["last_sediment_pct"]) == 0 and sediment_kg_tenths == 0:
            raise ValidationError(
                f"clay trap {trap['code']} last read no sediment"
                " and nothing came out; cleaning an empty trap"
                " is a pointless entry, not maintenance"
            )
        store.conn.execute(
            "INSERT INTO trap_cleanings (clay_trap_id, cleaned_on,"
            " sediment_kg_tenths, disposal, inspections_at_cleaning,"
            " note, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                trap["id"],
                cleaned_on.isoformat(),
                sediment_kg_tenths,
                disposal,
                trap["inspections_since_cleaning"],
                note.strip(),
                now_iso(),
            ),
        )
        update_row(
            store,
            "clay_traps",
            int(trap["id"]),
            {
                "inspections_since_cleaning": 0,
                "last_cleaned_on": cleaned_on.isoformat(),
                "last_sediment_pct": 0,
            },
            _CLAYTRAP_COLUMNS,
        )
    return get_claytrap(store, ref)


def set_claytrap_status(
    store: Store, actor: str, ref: str | int, *, status: str
) -> dict[str, Any]:
    status = require_choice(status, CLAYTRAP_STATUSES, "clay trap status")
    with store.write(actor, "claytrap.status", "claytrap"):
        trap = get_claytrap(store, ref)
        if trap["status"] == "retired" and status != "retired":
            raise TransitionError(
                f"clay trap {trap['code']} is retired; retirement" " is final"
            )
        update_row(
            store,
            "clay_traps",
            int(trap["id"]),
            {"status": status},
            _CLAYTRAP_COLUMNS,
        )
    return get_claytrap(store, ref)


def claytraps_attention(store: Store, *, on: str | date) -> list[dict[str, Any]]:
    today = parse_date(on, "attention on")
    attention = []
    for trap in list_claytraps(store):
        if trap["status"] == "retired":
            continue
        reasons = []
        if trap["status"] == "maintenance":
            reasons.append("in_maintenance")
        if trap["cleaning_due"]:
            reasons.append("cleaning_due")
        elif (
            int(trap["inspections_since_cleaning"]) * 5
            >= int(trap["service_interval_inspections"]) * 4
        ):
            reasons.append("cleaning_nearly_due")
        last = trap.get("last_cleaned_on") or trap.get("acquired_on")
        if last and (today - parse_date(str(last))).days > 180:
            reasons.append("not_cleaned_over_180_days")
        if int(trap["last_sediment_pct"]) >= OVERDUE_MIN_SEDIMENT_PCT:
            reasons.append("sediment_overdue")
        if int(trap["inspections"]) >= 5 and int(trap["success_pct"] or 0) < 60:
            reasons.append("poor_inspection_record")
        if int(trap["inspections"]) == 0 and trap["status"] == "active":
            reasons.append("never_inspected")
        if reasons:
            attention.append({**trap, "reasons": reasons})
    return attention


def claytraps_report(store: Store) -> dict[str, Any]:
    traps = [
        {
            "code": t["code"],
            "capacity_litres": t["capacity_litres"],
            "chambers": t["chambers"],
            "material": t["material"],
            "sinks_served": t["sinks_served"],
            "inspections": t["inspections"],
            "success_pct": t["success_pct"],
            "last_sediment_pct": t["last_sediment_pct"],
            "sediment_removed_kg": int(t["sediment_removed_kg_tenths"]) / 10,
            "inspections_since_cleaning": t["inspections_since_cleaning"],
        }
        for t in list_claytraps(store)
    ]
    outcomes = store.all(
        "SELECT outcome, COUNT(*) AS inspections FROM trap_inspections"
        " GROUP BY outcome ORDER BY inspections DESC, outcome"
    )
    warnings = [
        f"clay trap {t['code']} inspects clear only"
        f" {t['success_pct']}% of {t['inspections']} inspections;"
        " check capacity per sink, chamber baffles and how often"
        " it is actually cleaned"
        for t in traps
        if int(t["inspections"]) >= 5
        and t["success_pct"] is not None
        and int(t["success_pct"]) < 60
    ]
    warnings.extend(
        f"clay trap {t['code']} last read {t['last_sediment_pct']}%"
        " sediment; clean it before solids start passing to"
        " the drain"
        for t in traps
        if int(t["last_sediment_pct"]) >= OVERDUE_MIN_SEDIMENT_PCT
    )
    return {"clay_traps": traps, "outcomes": outcomes, "warnings": warnings}


def claytraps_summary(store: Store, *, on: str | date) -> dict[str, Any]:
    traps = list_claytraps(store)
    return {
        "clay_traps": len(traps),
        "active": sum(1 for t in traps if t["status"] == "active"),
        "inspections": sum(int(t["inspections"]) for t in traps),
        "clear_inspections": sum(int(t["clear_inspections"]) for t in traps),
        "sediment_removed_kg": sum(int(t["sediment_removed_kg_tenths"]) for t in traps)
        / 10,
        "attention": [str(t["code"]) for t in claytraps_attention(store, on=on)],
    }
