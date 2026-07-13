"""Filter presses: turning clay slurry back into plastic clay.

Every reclaim bucket and blunger eventually meets the filter
press: slurry pumped between cloth-covered plates, water
forced out through the cloths, and a cake of plastic clay
peeled off each plate when the press opens. It is the least
romantic machine in the studio and the one that decides
whether recycled clay is a pleasure or a sticky punishment.
This module registers each press by plate count, plate size,
pressure ceiling and cloth, records every pressing cycle,
and tracks how many cycles the cloths have done since they
were last washed or replaced.

The rules are the ones that make cake instead of soup.
Slurry solids must sit in the pumpable band: thinner and the
press spends its cycle moving water, thicker and the pump
stalls and the plates fill unevenly. Working pressure may
not pass the press ceiling, and a cycle too short for its
plate count has not dewatered anything, whatever the gauge
said. Cake moisture is judged against the plastic window,
and a cake recorded firm at soup moisture is refused as a
record nobody should trust. Mass balance is checked, not
assumed: the dry clay in the cake cannot exceed the dry clay
pumped in as slurry, and a cycle that recovers only a
fraction of its solids has been sending clay down the drain
with the filtrate. Outcomes -- firm, soft, cracked cake,
cloth blinded -- are kept per cycle so a press whose cloths
are blinding shows up in the report before the next reclaim
day turns into an argument.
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

PRESS_STATUSES = ("active", "maintenance", "retired")
CLOTHS = ("cotton", "polypropylene", "canvas")
OUTCOMES = ("firm", "soft", "cracked", "cloth_blinded")
SOLIDS_LOW_TENTHS = 300
SOLIDS_HIGH_TENTHS = 600
CAKE_MOISTURE_LOW_TENTHS = 180
CAKE_MOISTURE_HIGH_TENTHS = 300
FIRM_MAX_MOISTURE_TENTHS = 260
# Approximate slurry density factor: a litre of slurry at 100%
# solids would carry this many tenths of a kilogram of dry clay
# in the studio's mass-balance estimate.
DRY_KG_TENTHS_PER_LITRE_AT_FULL_SOLIDS = 16
MIN_RECOVERY_PCT = 70
_PRESS_COLUMNS = frozenset({"status", "cycles_since_service", "last_service_on"})


def _cycle_aggregates(store: Store, ids: list[int]) -> dict[int, dict[str, Any]]:
    """Cycle counts for many presses in one GROUP BY query."""
    if not ids:
        return {}
    marks = ", ".join("?" for _ in ids)
    rows = store.all(
        "SELECT press_id, COUNT(*) AS cycles,"  # noqa: S608
        " COALESCE(SUM(cake_kg_tenths), 0) AS cake,"
        " COALESCE(SUM(CASE WHEN outcome = 'firm' THEN 1 ELSE 0 END), 0)"
        " AS firm"
        f" FROM press_cycles WHERE press_id IN ({marks})"
        " GROUP BY press_id",
        tuple(ids),
    )
    return {int(row["press_id"]): row for row in rows}


def _decorate(row: dict[str, Any], cycles: dict[str, Any] | None) -> dict[str, Any]:
    total = int((cycles or {}).get("cycles") or 0)
    firm = int((cycles or {}).get("firm") or 0)
    return {
        **row,
        "cycles": total,
        "firm_cycles": firm,
        "cake_kg_tenths": int((cycles or {}).get("cake") or 0),
        "success_pct": round(100 * firm / total) if total else None,
        "service_due": int(row["cycles_since_service"])
        >= int(row["service_interval_cycles"]),
    }


def get_press(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "filter_presses", ref)
    if row is None:
        raise NotFoundError(f"filter press not found: {ref}")
    return _decorate(
        row, _cycle_aggregates(store, [int(row["id"])]).get(int(row["id"]))
    )


def list_presses(
    store: Store, *, status: str = "", cloth: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, PRESS_STATUSES, "press status"))
    if cloth:
        clauses.append("cloth = ?")
        params.append(require_choice(cloth, CLOTHS, "press cloth"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM filter_presses{where} ORDER BY code",  # noqa: S608
        tuple(params),
    )
    aggregates = _cycle_aggregates(store, [int(row["id"]) for row in rows])
    return [_decorate(row, aggregates.get(int(row["id"]))) for row in rows]


def add_press(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    plates: int,
    plate_mm: int,
    max_pressure_tenths: int,
    cloth: str,
    service_interval_cycles: int = 30,
    acquired_on: str | date | None = None,
) -> dict[str, Any]:
    """Register a press with plates, pressure ceiling and cloth."""
    code = require_code(code, "press code")
    name = require_text(name, "press name")
    require_range(plates, 4, 60, "plates")
    require_range(plate_mm, 200, 1200, "plate mm")
    require_range(max_pressure_tenths, 10, 400, "max pressure tenths")
    cloth = require_choice(cloth, CLOTHS, "press cloth")
    if plates > 30 and cloth == "cotton":
        raise ValidationError(
            f"{plates} plates of cotton cloth blind and rot under"
            " that duty; a press this size wants polypropylene"
        )
    require_range(service_interval_cycles, 2, 1000, "service interval cycles")
    acquired = (
        parse_date(acquired_on, "acquired on").isoformat() if acquired_on else None
    )
    try:
        with store.write(
            actor, "filterpress.add_press", "filter_press", detail={"code": code}
        ):
            cursor = store.conn.execute(
                "INSERT INTO filter_presses (code, name, plates,"
                " plate_mm, max_pressure_tenths, cloth,"
                " service_interval_cycles, cycles_since_service,"
                " status, acquired_on, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, 0, 'active', ?, ?)",
                (
                    code,
                    name,
                    plates,
                    plate_mm,
                    max_pressure_tenths,
                    cloth,
                    service_interval_cycles,
                    acquired,
                    now_iso(),
                ),
            )
            press_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"filter press code already exists: {code}"
        ) from exc
    return get_press(store, press_id)


def expected_cake(
    *,
    slurry_litres_tenths: int,
    solids_tenths: int,
    cake_moisture_tenths: int,
) -> dict[str, Any]:
    """Dry clay fed, and the wet cake it should make at a moisture."""
    require_range(slurry_litres_tenths, 10, 10000, "slurry litres tenths")
    require_range(solids_tenths, 50, 900, "solids tenths")
    require_range(cake_moisture_tenths, 50, 600, "cake moisture tenths")
    dry_tenths = (
        slurry_litres_tenths
        * solids_tenths
        * DRY_KG_TENTHS_PER_LITRE_AT_FULL_SOLIDS
        // 10000
    )
    cake_tenths = dry_tenths * 1000 // (1000 - cake_moisture_tenths)
    return {
        "slurry_litres": slurry_litres_tenths / 10,
        "solids_pct": solids_tenths / 10,
        "dry_clay_kg": dry_tenths / 10,
        "expected_cake_kg": cake_tenths / 10,
        "cake_moisture_pct": cake_moisture_tenths / 10,
    }


def record_cycle(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    member_ref: str | int,
    clay_name: str,
    slurry_litres_tenths: int,
    solids_tenths: int,
    pressure_tenths: int,
    minutes: int,
    cake_kg_tenths: int,
    cake_moisture_tenths: int,
    outcome: str,
    on: str | date,
    note: str = "",
) -> dict[str, Any]:
    """One pressing cycle, with solids, pressure and mass rules."""
    clay_name = require_text(clay_name, "clay name")
    require_range(slurry_litres_tenths, 10, 10000, "slurry litres tenths")
    require_range(solids_tenths, 50, 900, "solids tenths")
    if not SOLIDS_LOW_TENTHS <= solids_tenths <= SOLIDS_HIGH_TENTHS:
        raise ValidationError(
            f"slurry at {solids_tenths / 10:.1f}% solids is outside"
            f" the {SOLIDS_LOW_TENTHS / 10:.1f}-"
            f"{SOLIDS_HIGH_TENTHS / 10:.1f}% pumpable band; thinner"
            " moves water all cycle, thicker stalls the pump and"
            " fills the plates unevenly"
        )
    require_range(pressure_tenths, 1, 400, "pressure tenths")
    require_range(minutes, 1, 1440, "minutes")
    require_range(cake_kg_tenths, 1, 10000, "cake kg tenths")
    require_range(cake_moisture_tenths, 50, 600, "cake moisture tenths")
    if not (
        CAKE_MOISTURE_LOW_TENTHS <= cake_moisture_tenths <= CAKE_MOISTURE_HIGH_TENTHS
    ):
        raise ValidationError(
            f"cake at {cake_moisture_tenths / 10:.1f}% moisture is"
            f" outside the {CAKE_MOISTURE_LOW_TENTHS / 10:.1f}-"
            f"{CAKE_MOISTURE_HIGH_TENTHS / 10:.1f}% plastic window;"
            " wetter is soup with edges, drier will not wedge"
            " without cracking"
        )
    outcome = require_choice(outcome, OUTCOMES, "cycle outcome")
    if outcome == "firm" and cake_moisture_tenths > FIRM_MAX_MOISTURE_TENTHS:
        raise ValidationError(
            f"cake at {cake_moisture_tenths / 10:.1f}% moisture is"
            " soft, whatever the outcome says; firm cake comes off"
            f" the cloth at {FIRM_MAX_MOISTURE_TENTHS / 10:.1f}% or"
            " under"
        )
    expected = expected_cake(
        slurry_litres_tenths=slurry_litres_tenths,
        solids_tenths=solids_tenths,
        cake_moisture_tenths=cake_moisture_tenths,
    )
    dry_fed_tenths = int(round(float(expected["dry_clay_kg"]) * 10))
    dry_cake_tenths = cake_kg_tenths * (1000 - cake_moisture_tenths) // 1000
    if dry_cake_tenths > dry_fed_tenths * 105 // 100:
        raise ValidationError(
            f"the cake holds {dry_cake_tenths / 10:.1f} kg of dry"
            f" clay but only about {dry_fed_tenths / 10:.1f} kg was"
            " pumped in; the press does not create clay -- check"
            " the slurry volume and the scale"
        )
    recovery_pct = (
        round(100 * dry_cake_tenths / dry_fed_tenths) if dry_fed_tenths else 0
    )
    if recovery_pct < MIN_RECOVERY_PCT:
        raise ValidationError(
            f"only {recovery_pct}% of the pumped solids came back"
            " as cake; the rest went down the drain with the"
            " filtrate, which means a torn or blinded cloth"
        )
    pressed_on = parse_date(on, "pressed on")
    with store.write(actor, "filterpress.cycle", "filter_press"):
        press = get_press(store, ref)
        if press["status"] != "active":
            raise TransitionError(
                f"press {press['code']} is {press['status']};"
                " cycles need an active press"
            )
        if press["service_due"]:
            raise TransitionError(
                f"press {press['code']} has run"
                f" {press['cycles_since_service']} cycles of its"
                f" {press['service_interval_cycles']} interval;"
                " wash or replace the cloths before they blind"
            )
        if pressure_tenths > int(press["max_pressure_tenths"]):
            raise ValidationError(
                f"{pressure_tenths / 10:.1f} bar passes the"
                f" {int(press['max_pressure_tenths']) / 10:.1f} bar"
                f" ceiling of {press['code']}; plates and cloths"
                " are rated, not aspirational"
            )
        if minutes < int(press["plates"]) * 2:
            raise ValidationError(
                f"{minutes} minutes cannot dewater"
                f" {press['plates']} plates; allow at least two"
                " minutes a plate or the middle cakes stay soup"
            )
        member = members.require_active(store, member_ref)
        cursor = store.conn.execute(
            "INSERT INTO press_cycles (press_id, member_id, clay_name,"
            " slurry_litres_tenths, solids_tenths, pressure_tenths,"
            " minutes, cake_kg_tenths, cake_moisture_tenths,"
            " recovery_pct, outcome, pressed_on, note, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                press["id"],
                member["id"],
                clay_name,
                slurry_litres_tenths,
                solids_tenths,
                pressure_tenths,
                minutes,
                cake_kg_tenths,
                cake_moisture_tenths,
                recovery_pct,
                outcome,
                pressed_on.isoformat(),
                note.strip(),
                now_iso(),
            ),
        )
        cycle_id = int(cursor.lastrowid or 0)
        update_row(
            store,
            "filter_presses",
            int(press["id"]),
            {"cycles_since_service": int(press["cycles_since_service"]) + 1},
            _PRESS_COLUMNS,
        )
    row = store.one(
        "SELECT c.*, p.code AS press_code FROM press_cycles c"  # noqa: S608
        " JOIN filter_presses p ON p.id = c.press_id WHERE c.id = ?",
        (cycle_id,),
    )
    if row is None:  # pragma: no cover - row was just written
        raise NotFoundError("press cycle vanished")
    return row


def list_cycles(
    store: Store, ref: str | int, *, outcome: str = ""
) -> list[dict[str, Any]]:
    press = get_press(store, ref)
    clauses = ["c.press_id = ?"]
    params: list[Any] = [press["id"]]
    if outcome:
        clauses.append("c.outcome = ?")
        params.append(require_choice(outcome, OUTCOMES, "cycle outcome"))
    return store.all(
        "SELECT c.*, p.code AS press_code FROM press_cycles c"  # noqa: S608
        " JOIN filter_presses p ON p.id = c.press_id"
        f" WHERE {' AND '.join(clauses)} ORDER BY c.pressed_on, c.id",
        tuple(params),
    )


def service_press(
    store: Store, actor: str, ref: str | int, *, on: str | date, note: str = ""
) -> dict[str, Any]:
    """Wash or replace the cloths; resets the cycle counter."""
    serviced_on = parse_date(on, "serviced on")
    with store.write(actor, "filterpress.service", "filter_press"):
        press = get_press(store, ref)
        if press["status"] == "retired":
            raise TransitionError(f"press {press['code']} is retired")
        store.conn.execute(
            "INSERT INTO press_services (press_id, serviced_on,"
            " cycles_at_service, note, created_at) VALUES (?, ?, ?, ?, ?)",
            (
                press["id"],
                serviced_on.isoformat(),
                press["cycles_since_service"],
                note.strip(),
                now_iso(),
            ),
        )
        update_row(
            store,
            "filter_presses",
            int(press["id"]),
            {
                "cycles_since_service": 0,
                "last_service_on": serviced_on.isoformat(),
            },
            _PRESS_COLUMNS,
        )
    return get_press(store, ref)


def set_press_status(
    store: Store, actor: str, ref: str | int, *, status: str
) -> dict[str, Any]:
    status = require_choice(status, PRESS_STATUSES, "press status")
    with store.write(actor, "filterpress.status", "filter_press"):
        press = get_press(store, ref)
        if press["status"] == "retired" and status != "retired":
            raise TransitionError(
                f"press {press['code']} is retired; retirement is final"
            )
        update_row(
            store,
            "filter_presses",
            int(press["id"]),
            {"status": status},
            _PRESS_COLUMNS,
        )
    return get_press(store, ref)


def presses_attention(store: Store, *, on: str | date) -> list[dict[str, Any]]:
    today = parse_date(on, "attention on")
    attention = []
    for press in list_presses(store):
        if press["status"] == "retired":
            continue
        reasons = []
        if press["status"] == "maintenance":
            reasons.append("in_maintenance")
        if press["service_due"]:
            reasons.append("service_due")
        elif (
            int(press["cycles_since_service"]) * 5
            >= int(press["service_interval_cycles"]) * 4
        ):
            reasons.append("service_nearly_due")
        last = press.get("last_service_on") or press.get("acquired_on")
        if last and (today - parse_date(str(last))).days > 730:
            reasons.append("unserviced_over_two_years")
        if int(press["cycles"]) >= 5 and int(press["success_pct"] or 0) < 60:
            reasons.append("poor_cake_record")
        if int(press["cycles"]) == 0 and press["status"] == "active":
            reasons.append("never_used")
        if reasons:
            attention.append({**press, "reasons": reasons})
    return attention


def presses_report(store: Store) -> dict[str, Any]:
    presses = [
        {
            "code": p["code"],
            "plates": p["plates"],
            "cloth": p["cloth"],
            "cycles": p["cycles"],
            "success_pct": p["success_pct"],
            "cake_kg": int(p["cake_kg_tenths"]) / 10,
            "cycles_since_service": p["cycles_since_service"],
        }
        for p in list_presses(store)
    ]
    outcomes = store.all(
        "SELECT outcome, COUNT(*) AS cycles FROM press_cycles"
        " GROUP BY outcome ORDER BY cycles DESC, outcome"
    )
    warnings = [
        f"press {p['code']} makes firm cake only"
        f" {p['success_pct']}% of {p['cycles']} cycles; check"
        " cloth condition, slurry solids and cycle time"
        for p in presses
        if int(p["cycles"]) >= 5
        and p["success_pct"] is not None
        and int(p["success_pct"]) < 60
    ]
    return {"presses": presses, "outcomes": outcomes, "warnings": warnings}


def presses_summary(store: Store, *, on: str | date) -> dict[str, Any]:
    presses = list_presses(store)
    return {
        "presses": len(presses),
        "active": sum(1 for p in presses if p["status"] == "active"),
        "cycles": sum(int(p["cycles"]) for p in presses),
        "firm_cycles": sum(int(p["firm_cycles"]) for p in presses),
        "cake_kg": sum(int(p["cake_kg_tenths"]) for p in presses) / 10,
        "attention": [str(p["code"]) for p in presses_attention(store, on=on)],
    }
