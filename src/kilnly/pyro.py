"""Pyrometer readings and witness cone packs for a firing.

The schedule says what the kiln was told to do; this module records
what the kiln actually did. Readings are elapsed minutes from the
firing start plus a temperature, taken per zone (top, middle,
bottom, door, flue) because a kiln is never one temperature: the
top shelf can be a cone hotter than the bottom, and ware knows it
even when the controller does not. The curve report replays the
schedule's ramp/hold segments to the temperature the kiln should
have shown at each reading and reports the deviation, so a drifting
thermocouple, a tired element or a stalled ramp shows up as numbers
instead of as ruined glaze.

Cone packs are the ground truth per shelf. Each pack carries a
guide cone one rank cooler than the target, the target itself and
a guard one rank hotter. After the firing the operator records how
far each cone bent (standing, tipping, touching, melted); states
must be physically consistent — a guard cannot melt while its
target stands — and the pack verdict (under, on, over) plus the
spread across shelves say whether the load fired evenly.

Readings are only accepted while the firing is live (firing or
cooling): a temperature typed in after completion is a memory, not
a measurement. Cone packs are placed while the firing is live and
read once the kiln can be opened (cooling or any terminal state).
"""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Any

from . import firings, kilns, schedules
from .errors import (
    CompatibilityError,
    KilnlyError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .store import Store
from .values import cone_label, cone_rank, now_iso, parse_date, require_choice

ZONES = ("top", "middle", "bottom", "door", "flue")
SOURCES = ("pyrometer", "controller", "manual")
CONE_STATES = ("unrecorded", "standing", "tipping", "touching", "melted")
# How far each cone has bent, for consistency checks and verdicts.
_STATE_RANK = {state: rank for rank, state in enumerate(CONE_STATES)}
# No kiln in the studio changes temperature faster than this; a
# reading that implies more is a typo or a failed thermocouple.
MAX_RATE_C_PER_HOUR = 600
# A reading hotter than the kiln's rated cone by more than this is
# refused as a sensor fault rather than stored as fact.
OVERSHOOT_TOLERANCE_C = 80
# Mean deviation beyond this many degrees is running hot or cold.
DEVIATION_BAND_C = 40


def expected_temp_c(segments: list[dict[str, Any]], elapsed_minutes: int) -> int:
    """Temperature a schedule prescribes at an elapsed minute.

    Walks the ramp/hold segments from ambient, interpolating inside
    a ramp. Past the end of the schedule the kiln is assumed to be
    cooling naturally, so the last target is held as the reference
    and deviations there read as cooling, which the report labels.
    """
    if elapsed_minutes < 0:
        raise ValidationError("elapsed minutes must not be negative")
    current = float(schedules.AMBIENT_C)
    remaining = float(elapsed_minutes)
    for segment in segments:
        target = float(segment["target_c"])
        rate = abs(float(segment["ramp_c_per_hour"]))
        ramp_minutes = abs(target - current) / rate * 60.0
        if remaining <= ramp_minutes:
            direction = 1.0 if target >= current else -1.0
            return round(current + direction * rate * remaining / 60.0)
        remaining -= ramp_minutes
        current = target
        hold = float(segment["hold_minutes"])
        if remaining <= hold:
            return round(current)
        remaining -= hold
    return round(current)


def _live_firing(store: Store, ref: str | int, action: str) -> dict[str, Any]:
    firing = firings.get_firing(store, ref)
    if firing["status"] not in firings.ACTIVE_STATUSES:
        raise TransitionError(
            f"cannot {action} on a {firing['status']} firing;"
            " readings belong to a live kiln"
        )
    return firing


def add_reading(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    elapsed_minutes: int,
    temp_c: int,
    zone: str = "middle",
    source: str = "pyrometer",
    note: str = "",
) -> dict[str, Any]:
    """Record one temperature reading on a live firing.

    The reading must be plausible for this kiln (not beyond its
    rated cone by more than the overshoot tolerance) and reachable
    from the neighbouring readings in the same zone at a physical
    rate of change, so a transposed digit is refused at entry
    instead of poisoning the curve report.
    """
    zone = require_choice(zone, ZONES, "reading zone")
    source = require_choice(source, SOURCES, "reading source")
    if elapsed_minutes < 0:
        raise ValidationError("elapsed minutes must not be negative")
    if not 0 <= temp_c <= 1600:
        raise ValidationError("temperature must be 0-1600C")
    try:
        with store.write(actor, "firing.add_reading", "firing"):
            firing = _live_firing(store, ref, "add a reading")
            kiln = kilns.get_kiln(store, int(firing["kiln_id"]))
            ceiling = (
                schedules.cone_temp_c(str(kiln["max_cone"])) + OVERSHOOT_TOLERANCE_C
            )
            if temp_c > ceiling:
                raise CompatibilityError(
                    f"{temp_c}C is beyond kiln {kiln['code']}'s rated cone"
                    f" {kiln['max_cone']} (~{ceiling - OVERSHOOT_TOLERANCE_C}C);"
                    " check the thermocouple before trusting it"
                )
            neighbours = store.all(
                "SELECT elapsed_minutes, temp_c FROM firing_readings"
                " WHERE firing_id = ? AND zone = ?"
                " ORDER BY elapsed_minutes",
                (firing["id"], zone),
            )
            for other in neighbours:
                gap = abs(elapsed_minutes - int(other["elapsed_minutes"]))
                if gap == 0:
                    continue  # the UNIQUE constraint reports the clash
                rate = abs(temp_c - int(other["temp_c"])) / gap * 60.0
                if rate > MAX_RATE_C_PER_HOUR:
                    raise CompatibilityError(
                        f"{temp_c}C at {elapsed_minutes}min implies"
                        f" {round(rate)}C/hour from the {zone} reading at"
                        f" {other['elapsed_minutes']}min"
                        f" ({other['temp_c']}C); no kiln moves that fast"
                    )
            cursor = store.conn.execute(
                "INSERT INTO firing_readings (firing_id, elapsed_minutes,"
                " temp_c, zone, source, note, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    firing["id"],
                    elapsed_minutes,
                    temp_c,
                    zone,
                    source,
                    note.strip(),
                    now_iso(),
                ),
            )
            reading_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc,
            f"a {zone} reading at {elapsed_minutes}min already exists"
            " for this firing",
        ) from exc
    row = store.one("SELECT * FROM firing_readings WHERE id = ?", (reading_id,))
    if row is None:  # pragma: no cover - the row was just inserted
        raise KilnlyError("reading vanished after insert")
    return {**row, "firing_code": firing["code"]}


def list_readings(
    store: Store, ref: str | int, *, zone: str = ""
) -> list[dict[str, Any]]:
    firing = firings.get_firing(store, ref)
    clauses = ["firing_id = ?"]
    params: list[Any] = [firing["id"]]
    if zone:
        clauses.append("zone = ?")
        params.append(require_choice(zone, ZONES, "reading zone"))
    rows = store.all(
        "SELECT * FROM firing_readings WHERE "  # noqa: S608
        + " AND ".join(clauses)
        + " ORDER BY elapsed_minutes, zone",
        tuple(params),
    )
    return [{**row, "firing_code": firing["code"]} for row in rows]


def curve_report(store: Store, ref: str | int) -> dict[str, Any]:
    """Actual curve against the schedule, per zone and overall.

    Deviation is actual minus prescribed at the same elapsed minute.
    The verdict is on_schedule when every zone's mean deviation sits
    inside the band, running_hot / running_cold when the overall
    mean leaves it, and uneven when zones disagree with each other
    by more than the band even if the mean looks fine — the classic
    hot-top kiln that averages out on paper.
    """
    firing = firings.get_firing(store, ref)
    schedule = schedules.get_schedule(store, int(firing["schedule_id"]))
    segments = schedule["segments"]
    readings = list_readings(store, firing["id"])
    enriched: list[dict[str, Any]] = []
    for reading in readings:
        expected = expected_temp_c(segments, int(reading["elapsed_minutes"]))
        enriched.append(
            {
                **reading,
                "expected_c": expected,
                "deviation_c": int(reading["temp_c"]) - expected,
            }
        )
    zones: dict[str, dict[str, Any]] = {}
    for zone in ZONES:
        rows = [r for r in enriched if r["zone"] == zone]
        if not rows:
            continue
        deviations = [int(r["deviation_c"]) for r in rows]
        peak = max(rows, key=lambda r: int(r["temp_c"]))
        fastest = 0.0
        stalls = 0
        for earlier, later in zip(rows, rows[1:], strict=False):
            gap = int(later["elapsed_minutes"]) - int(earlier["elapsed_minutes"])
            if gap <= 0:
                continue
            change = int(later["temp_c"]) - int(earlier["temp_c"])
            fastest = max(fastest, abs(change) / gap * 60.0)
            # Cooling while the schedule still prescribes a climb is
            # a stall: element, relay or power trouble mid-ramp.
            prescribed_rise = int(later["expected_c"]) - int(earlier["expected_c"])
            if change < -10 and prescribed_rise > 10:
                stalls += 1
        zones[zone] = {
            "readings": len(rows),
            "peak_c": int(peak["temp_c"]),
            "peak_at_minutes": int(peak["elapsed_minutes"]),
            "mean_deviation_c": round(sum(deviations) / len(deviations), 1),
            "max_abs_deviation_c": max(abs(d) for d in deviations),
            "fastest_rate_c_per_hour": round(fastest),
            "stalls": stalls,
        }
    if not enriched:
        verdict = "no_readings"
        mean_deviation: float | None = None
        zone_spread: float | None = None
    else:
        all_deviations = [int(r["deviation_c"]) for r in enriched]
        mean_deviation = round(sum(all_deviations) / len(all_deviations), 1)
        zone_means = [float(z["mean_deviation_c"]) for z in zones.values()]
        zone_spread = round(max(zone_means) - min(zone_means), 1)
        if len(zones) > 1 and zone_spread > DEVIATION_BAND_C:
            verdict = "uneven"
        elif mean_deviation > DEVIATION_BAND_C:
            verdict = "running_hot"
        elif mean_deviation < -DEVIATION_BAND_C:
            verdict = "running_cold"
        else:
            verdict = "on_schedule"
    peak_reading = max(enriched, key=lambda r: int(r["temp_c"])) if enriched else None
    return {
        "firing_code": firing["code"],
        "firing_status": firing["status"],
        "schedule_code": schedule["code"],
        "target_cone": schedule["target_cone"],
        "schedule_peak_c": schedule["peak_c"],
        "schedule_duration_minutes": schedule["duration_minutes"],
        "readings": enriched,
        "zones": zones,
        "mean_deviation_c": mean_deviation,
        "zone_spread_c": zone_spread,
        "peak_c": int(peak_reading["temp_c"]) if peak_reading else None,
        "peak_zone": peak_reading["zone"] if peak_reading else None,
        "verdict": verdict,
    }


def _pack_verdict(pack: dict[str, Any]) -> str:
    """Heat-work verdict from how far the three cones bent."""
    if pack["target_state"] == "unrecorded":
        return "unrecorded"
    if _STATE_RANK[str(pack["guard_state"])] >= _STATE_RANK["touching"]:
        return "over"
    if _STATE_RANK[str(pack["target_state"])] >= _STATE_RANK["touching"]:
        return "on"
    if pack["target_state"] == "tipping":
        return "nearly"
    return "under"


def _decorate_pack(pack: dict[str, Any], firing_code: Any) -> dict[str, Any]:
    return {
        **pack,
        "firing_code": firing_code,
        "verdict": _pack_verdict(pack),
    }


def add_cone_pack(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    shelf_no: int,
    target_cone: str = "",
    note: str = "",
) -> dict[str, Any]:
    """Place a guide/target/guard cone pack on one shelf of a load.

    The target defaults to the schedule cone and may sit at most one
    cone away from it (a pack aimed two cones off the schedule tells
    the studio nothing about this firing). Guide and guard are
    derived, never typed, so a pack cannot be assembled backwards.
    """
    try:
        with store.write(actor, "firing.add_cone_pack", "firing"):
            firing = _live_firing(store, ref, "place a cone pack")
            kiln = kilns.get_kiln(store, int(firing["kiln_id"]))
            if not 1 <= shelf_no <= int(kiln["shelf_count"]):
                raise ValidationError(
                    f"shelf must be 1-{kiln['shelf_count']} for kiln" f" {kiln['code']}"
                )
            schedule = schedules.get_schedule(store, int(firing["schedule_id"]))
            target = target_cone.strip() or str(schedule["target_cone"])
            target_rank = cone_rank(target)
            if abs(target_rank - int(schedule["target_cone_rank"])) > 1:
                raise CompatibilityError(
                    f"cone pack target {target} is more than one cone from"
                    f" the schedule target {schedule['target_cone']}"
                )
            try:
                guide = cone_label(target_rank - 1)
                guard = cone_label(target_rank + 1)
            except ValidationError:
                raise ValidationError(
                    f"no guide/guard pair exists for cone {target}"
                ) from None
            cursor = store.conn.execute(
                "INSERT INTO cone_packs (firing_id, shelf_no, guide_cone,"
                " target_cone, guard_cone, note, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (firing["id"], shelf_no, guide, target, guard, note.strip(), now_iso()),
            )
            pack_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"shelf {shelf_no} already has a cone pack in this firing"
        ) from exc
    row = store.one("SELECT * FROM cone_packs WHERE id = ?", (pack_id,))
    if row is None:  # pragma: no cover - the row was just written
        raise KilnlyError("cone pack vanished after write")
    firing = firings.get_firing(store, int(row["firing_id"]))
    return _decorate_pack(row, firing["code"])


def record_cone_pack(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    shelf_no: int,
    guide_state: str,
    target_state: str,
    guard_state: str,
    on: str | date | None = None,
    note: str = "",
) -> dict[str, Any]:
    """Record how far a shelf's cones bent, once the kiln opens.

    Bending is ordered: the guide (coolest) bends first, then the
    target, then the guard. A record that breaks the order is a
    misread pack or cones loaded in the wrong slots, and is refused
    rather than averaged into the uniformity report.
    """
    guide_state = require_choice(guide_state, CONE_STATES[1:], "guide cone state")
    target_state = require_choice(target_state, CONE_STATES[1:], "target cone state")
    guard_state = require_choice(guard_state, CONE_STATES[1:], "guard cone state")
    if not (
        _STATE_RANK[guide_state]
        >= _STATE_RANK[target_state]
        >= _STATE_RANK[guard_state]
    ):
        raise CompatibilityError(
            "cone states must bend in order guide >= target >= guard;"
            f" got guide {guide_state}, target {target_state},"
            f" guard {guard_state} — check the pack was read in slot order"
        )
    recorded = parse_date(on, "recorded date") if on else date.today()
    with store.write(actor, "firing.record_cone_pack", "firing"):
        firing = firings.get_firing(store, ref)
        if firing["status"] == "firing":
            raise TransitionError(
                "cone packs are read once the kiln is cooling or done;"
                " nobody opens a kiln at peak to peek at cones"
            )
        pack = store.one(
            "SELECT * FROM cone_packs WHERE firing_id = ? AND shelf_no = ?",
            (firing["id"], shelf_no),
        )
        if pack is None:
            raise ValidationError(
                f"firing {firing['code']} has no cone pack on shelf {shelf_no}"
            )
        if pack["recorded_on"]:
            raise TransitionError(
                f"shelf {shelf_no}'s cone pack was already recorded on"
                f" {pack['recorded_on']}; cone evidence is not rewritten"
            )
        store.conn.execute(
            "UPDATE cone_packs SET guide_state = ?, target_state = ?,"
            " guard_state = ?, recorded_on = ?,"
            " note = CASE WHEN ? != '' THEN ? ELSE note END WHERE id = ?",
            (
                guide_state,
                target_state,
                guard_state,
                recorded.isoformat(),
                note.strip(),
                note.strip(),
                pack["id"],
            ),
        )
        pack_id = int(pack["id"])
    row = store.one("SELECT * FROM cone_packs WHERE id = ?", (pack_id,))
    if row is None:  # pragma: no cover - the row was just written
        raise KilnlyError("cone pack vanished after write")
    firing = firings.get_firing(store, int(row["firing_id"]))
    return _decorate_pack(row, firing["code"])


def list_cone_packs(store: Store, ref: str | int) -> list[dict[str, Any]]:
    firing = firings.get_firing(store, ref)
    rows = store.all(
        "SELECT * FROM cone_packs WHERE firing_id = ? ORDER BY shelf_no",
        (firing["id"],),
    )
    return [_decorate_pack(row, firing["code"]) for row in rows]


_VERDICT_RANK = {"under": 0, "nearly": 1, "on": 2, "over": 3}


def uniformity_report(store: Store, ref: str | int) -> dict[str, Any]:
    """How evenly the load fired, shelf by shelf, from cone packs."""
    firing = firings.get_firing(store, ref)
    packs = list_cone_packs(store, firing["id"])
    recorded = [p for p in packs if p["verdict"] != "unrecorded"]
    if not recorded:
        return {
            "firing_code": firing["code"],
            "packs": packs,
            "recorded": 0,
            "verdict": "unrecorded",
            "hottest_shelf": None,
            "coldest_shelf": None,
            "spread": None,
            "recommendation": "place and read cone packs to judge uniformity",
        }
    ranks = {int(p["shelf_no"]): _VERDICT_RANK[str(p["verdict"])] for p in recorded}
    hottest = max(ranks, key=lambda shelf: ranks[shelf])
    coldest = min(ranks, key=lambda shelf: ranks[shelf])
    spread = ranks[hottest] - ranks[coldest]
    if spread == 0:
        verdict = "even"
        recommendation = "shelves agree; keep the current loading pattern"
    elif spread == 1:
        verdict = "acceptable"
        recommendation = (
            f"shelf {hottest} runs hotter than shelf {coldest};"
            " put thicker ware on the hot shelf next load"
        )
    else:
        verdict = "uneven"
        recommendation = (
            f"shelf {hottest} is far hotter than shelf {coldest};"
            " check element balance, shelf spacing and ware density"
            " before the next glaze firing"
        )
    return {
        "firing_code": firing["code"],
        "packs": packs,
        "recorded": len(recorded),
        "verdict": verdict,
        "hottest_shelf": hottest,
        "coldest_shelf": coldest,
        "spread": spread,
        "recommendation": recommendation,
    }
