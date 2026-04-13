"""Kiln capacity planner: can the kilns clear the firing queue?

The queue module estimates one entry's wait from the footprints
ahead of it. This planner answers the studio-level question over a
horizon of weeks: how many firing slots each kiln really offers,
whether the waiting ware fits those slots, when each queued piece
is projected to fire, and which kiln is the bottleneck.

The model is deliberately physical, mirroring the load rules:

- A kiln only contributes slots while it is active, not blocked by
  element health, and not taken out by a what-if ``kiln_down``.
- One slot is one load. Its cycle is the firing schedule's own
  computed duration (rounded up to whole days, because a kiln that
  finishes at 03:00 is not unloaded until staff arrive) plus a
  turnaround for cooling, unloading and reloading. An extra shift
  works that turnaround the same day, shortening every cycle.
- Queued ware is projected first-in-first-out by queue date. A
  piece may only share a simulated load with ware of the same
  firing kind whose cone windows still share a common cone that an
  active schedule targets and the kiln can reach: glaze ware must
  land inside both its clay and glaze ranges, bisque ware must not
  be fired hotter than its clay matures. Shelf packing is checked
  per shelf by footprint, rim margin and layer height, exactly as
  real loads check it.
- Each entry joins the earliest load it fits, or opens a new load
  on whichever compatible kiln completes soonest. Entries that no
  kiln or schedule can fire are reported unprojected with the
  reason, never silently dropped.

Everything is read-only: planning never packs a real load, moves a
queue entry, or writes an audit row.
"""

from __future__ import annotations

import math
from datetime import date, timedelta
from typing import Any

from . import clays, elements, glazes, kilns, loads, pieces, schedules
from .errors import ValidationError
from .store import Store
from .values import cone_label, parse_date, require_range

DEFAULT_WEEKS = 4
DEFAULT_TURNAROUND_DAYS = 1
# Kinds whose ware is not yet queued but will need slots soon.
_PIPELINE = (("drying", "bisque"), ("glazed", "glaze"))


def _cycle_days(schedule: dict[str, Any], turnaround_days: int) -> int:
    firing_days = math.ceil(int(schedule["duration_minutes"]) / 1440)
    return max(1, firing_days) + turnaround_days


def _cone_window(
    store: Store, entry: dict[str, Any], piece: dict[str, Any]
) -> tuple[int, int]:
    """(low, high) cone ranks a firing for this entry may target.

    Bisque has no lower bound in the load rules (it must simply not
    exceed the clay's maturing range), so its low end is rank 0.
    Other kinds must land inside the clay range and, when the piece
    is glazed, inside the glaze range too.
    """
    clay = clays.get_clay(store, int(piece["clay_id"]))
    if entry["kind"] == "bisque":
        return 0, int(clay["cone_max_rank"])
    low = int(clay["cone_min_rank"])
    high = int(clay["cone_max_rank"])
    if piece["glaze_id"] is not None:
        glaze = glazes.get_glaze(store, int(piece["glaze_id"]))
        low = max(low, int(glaze["cone_min_rank"]))
        high = min(high, int(glaze["cone_max_rank"]))
    return low, high


def _window_label(kind: str, low: int, high: int) -> str:
    if kind == "bisque":
        return f"bisque <={cone_label(high)}"
    if low == high:
        return f"{kind} cone {cone_label(low)}"
    return f"{kind} cone {cone_label(low)}-{cone_label(high)}"


def _fits_kiln(piece: dict[str, Any], kiln: dict[str, Any]) -> bool:
    if int(piece["diameter_mm"]) > int(kiln["shelf_diameter_mm"]) - loads.RIM_MARGIN_MM:
        return False
    layer = loads.layer_height_mm(kiln)
    return int(piece["height_mm"]) <= layer - loads.POST_CLEARANCE_MM


def _best_schedule(
    active: list[dict[str, Any]],
    *,
    kind: str,
    low: int,
    high: int,
    kiln: dict[str, Any],
) -> dict[str, Any] | None:
    """Shortest active schedule of the kind the kiln can run in-window."""
    candidates = [
        schedule
        for schedule in active
        if schedule["kind"] == kind
        and low <= int(schedule["target_cone_rank"]) <= high
        and int(schedule["target_cone_rank"]) <= int(kiln["max_cone_rank"])
    ]
    if not candidates:
        return None
    return min(
        candidates,
        key=lambda s: (int(s["duration_minutes"]), str(s["code"])),
    )


def _shelf_for(
    load: dict[str, Any], piece: dict[str, Any], kiln: dict[str, Any]
) -> int | None:
    """First shelf of a simulated load with room for the piece."""
    usable = int(kilns.shelf_area_mm2(kiln) * loads.USABLE_SHELF_FRACTION)
    footprint = loads.footprint_mm2(int(piece["diameter_mm"]))
    for shelf_no in range(1, int(kiln["shelf_count"]) + 1):
        used = int(load["shelf_used_mm2"].get(shelf_no, 0))
        if used + footprint <= usable:
            return shelf_no
    return None


def _demand(store: Store, start: date) -> list[dict[str, Any]]:
    """Live queue entries in FIFO order, decorated for planning."""
    rows = store.all(
        "SELECT * FROM queue_entries WHERE status IN ('waiting', 'offered')"
        " ORDER BY queued_on, id"
    )
    demand: list[dict[str, Any]] = []
    for row in rows:
        piece = pieces.get_piece(store, int(row["piece_id"]))
        low, high = _cone_window(store, row, piece)
        ready = piece["bisque_ready_on"] if row["kind"] == "bisque" else None
        demand.append(
            {
                "entry_id": int(row["id"]),
                "entry_code": row["code"],
                "piece_code": piece["code"],
                "member_code": piece["member_code"],
                "kind": row["kind"],
                "status": row["status"],
                "queued_on": row["queued_on"],
                "expires_on": row["expires_on"],
                "wait_days": max(0, (start - parse_date(str(row["queued_on"]))).days),
                "overdue": parse_date(str(row["expires_on"])) < start,
                "ready_on": ready,
                "footprint_mm2": loads.footprint_mm2(int(piece["diameter_mm"])),
                "cone_low_rank": low,
                "cone_high_rank": high,
                "cone_group": _window_label(str(row["kind"]), low, high),
                "_piece": piece,
            }
        )
    return demand


def _kiln_states(
    store: Store,
    *,
    down_code: str,
    start: date,
    horizon_end: date,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Every kiln with its availability verdict for the horizon."""
    states: list[dict[str, Any]] = []
    warnings: list[str] = []
    for kiln in kilns.list_kilns(store):
        blocked = elements.blocking_zones(store, int(kiln["id"]))
        if kiln["code"] == down_code:
            available, reason = False, "simulated down (--kiln-down)"
        elif kiln["status"] != "active":
            available, reason = False, f"kiln is {kiln['status']}"
        elif blocked:
            zones = ", ".join(str(zone["code"]) for zone in blocked)
            available, reason = False, f"element health blocks firing ({zones})"
        else:
            available, reason = True, ""
        if not available:
            warnings.append(f"kiln {kiln['code']} contributes no slots: {reason}")
        due = kiln["service_due_on"]
        if available and due and start <= parse_date(str(due)) <= horizon_end:
            warnings.append(
                f"kiln {kiln['code']} service falls due {due} inside the horizon"
            )
        states.append(
            {
                "kiln": kiln,
                "available": available,
                "unavailable_reason": reason,
                "next_available": start,
                "assigned_loads": 0,
                "assigned_pieces": 0,
                "assigned_within_horizon": 0,
            }
        )
    return states, warnings


def _slots_in_horizon(
    state: dict[str, Any],
    active: list[dict[str, Any]],
    *,
    horizon_days: int,
    turnaround_days: int,
) -> tuple[int, int | None]:
    """(slots, typical cycle days) if the kiln ran back-to-back.

    The typical cycle uses the shortest active schedule the kiln
    can reach, which is the most generous honest slot count; the
    FIFO simulation below may use fewer when ware needs longer
    schedules or incompatible cones.
    """
    if not state["available"]:
        return 0, None
    kiln = state["kiln"]
    runnable = [
        schedule
        for schedule in active
        if int(schedule["target_cone_rank"]) <= int(kiln["max_cone_rank"])
    ]
    if not runnable:
        return 0, None
    cycle = min(_cycle_days(schedule, turnaround_days) for schedule in runnable)
    slots = (horizon_days - 1) // cycle + 1
    return slots, cycle


def capacity_plan(
    store: Store,
    *,
    weeks: int = DEFAULT_WEEKS,
    on: str | date | None = None,
    kiln_down: str = "",
    extra_shift: bool = False,
    turnaround_days: int = DEFAULT_TURNAROUND_DAYS,
) -> dict[str, Any]:
    """Project the firing queue against kiln slots over a horizon."""
    require_range(weeks, 1, 26, "horizon weeks")
    require_range(turnaround_days, 0, 7, "turnaround days")
    start = parse_date(on, "plan start date") if on else date.today()
    horizon_days = weeks * 7
    horizon_end = start + timedelta(days=horizon_days - 1)
    down_code = ""
    if kiln_down:
        down_code = str(kilns.get_kiln(store, kiln_down)["code"])
    effective_turnaround = (
        max(0, turnaround_days - 1) if extra_shift else turnaround_days
    )
    active = schedules.list_schedules(store, status="active")
    states, warnings = _kiln_states(
        store, down_code=down_code, start=start, horizon_end=horizon_end
    )
    if down_code and not any(s["kiln"]["code"] == down_code for s in states):
        raise ValidationError(f"kiln not found: {kiln_down}")
    demand = _demand(store, start)

    simulated: list[dict[str, Any]] = []
    projections: list[dict[str, Any]] = []
    for entry in demand:
        piece = entry["_piece"]
        ready = parse_date(str(entry["ready_on"])) if entry["ready_on"] else start
        earliest = max(start, ready)
        # Option 1: join a simulated load that still shares a cone.
        join: tuple[date, int, dict[str, Any], int, int, int] | None = None
        for load in simulated:
            if load["kind"] != entry["kind"] or load["starts_on"] < earliest:
                continue
            low = max(int(load["cone_low_rank"]), int(entry["cone_low_rank"]))
            high = min(int(load["cone_high_rank"]), int(entry["cone_high_rank"]))
            if low > high:
                continue
            state = load["_state"]
            kiln = state["kiln"]
            if not _fits_kiln(piece, kiln):
                continue
            schedule = _best_schedule(
                active,
                kind=str(entry["kind"]),
                low=low,
                high=high,
                kiln=kiln,
            )
            if schedule is None:
                continue
            shelf = _shelf_for(load, piece, kiln)
            if shelf is None:
                continue
            candidate = (
                load["starts_on"],
                int(load["load_no"]),
                load,
                shelf,
                low,
                high,
            )
            if join is None or candidate[:2] < join[:2]:
                join = candidate
        # Option 2: open a new load on the soonest compatible kiln.
        opening: tuple[date, str, dict[str, Any], dict[str, Any]] | None = None
        any_schedule = any(s["kind"] == entry["kind"] for s in active)
        fits_somewhere = False
        for state in states:
            if not state["available"]:
                continue
            kiln = state["kiln"]
            if not _fits_kiln(piece, kiln):
                continue
            fits_somewhere = True
            schedule = _best_schedule(
                active,
                kind=str(entry["kind"]),
                low=int(entry["cone_low_rank"]),
                high=int(entry["cone_high_rank"]),
                kiln=kiln,
            )
            if schedule is None:
                continue
            starts = max(state["next_available"], earliest)
            opening_candidate = (starts, str(kiln["code"]), state, schedule)
            if opening is None or opening_candidate[:2] < opening[:2]:
                opening = opening_candidate
        projection: dict[str, Any] = {
            key: value for key, value in entry.items() if not key.startswith("_")
        }
        if join is not None and (opening is None or join[0] <= opening[0]):
            load = join[2]
            load["cone_low_rank"], load["cone_high_rank"] = join[4], join[5]
            shelf_no = join[3]
            load["shelf_used_mm2"][shelf_no] = int(
                load["shelf_used_mm2"].get(shelf_no, 0)
            ) + int(entry["footprint_mm2"])
            load["pieces"].append(entry["piece_code"])
            state = load["_state"]
            state["assigned_pieces"] += 1
            projection.update(
                projected_on=load["starts_on"].isoformat(),
                kiln_code=load["kiln_code"],
                schedule_code=load["schedule_code"],
                target_cone=load["target_cone"],
                load_no=load["load_no"],
                shelf_no=shelf_no,
                unprojected_reason="",
            )
        elif opening is not None:
            starts, _code, state, schedule = opening
            kiln = state["kiln"]
            cycle = _cycle_days(schedule, effective_turnaround)
            load = {
                "load_no": len(simulated) + 1,
                "kind": entry["kind"],
                "kiln_code": kiln["code"],
                "schedule_code": schedule["code"],
                "target_cone": schedule["target_cone"],
                "starts_on": starts,
                "cycle_days": cycle,
                "cone_low_rank": entry["cone_low_rank"],
                "cone_high_rank": entry["cone_high_rank"],
                "shelf_used_mm2": {1: int(entry["footprint_mm2"])},
                "pieces": [entry["piece_code"]],
                "_state": state,
            }
            simulated.append(load)
            state["next_available"] = starts + timedelta(days=cycle)
            state["assigned_loads"] += 1
            state["assigned_pieces"] += 1
            if starts <= horizon_end:
                state["assigned_within_horizon"] += 1
            projection.update(
                projected_on=starts.isoformat(),
                kiln_code=kiln["code"],
                schedule_code=schedule["code"],
                target_cone=schedule["target_cone"],
                load_no=load["load_no"],
                shelf_no=1,
                unprojected_reason="",
            )
        else:
            if not any_schedule:
                reason = f"no active {entry['kind']} schedule"
            elif not fits_somewhere:
                reason = "piece fits no available kiln (shelf or layer size)"
            else:
                reason = (
                    f"no available kiln can fire {entry['cone_group']}"
                    " on an active schedule"
                )
            projection.update(
                projected_on=None,
                kiln_code="",
                schedule_code="",
                target_cone="",
                load_no=None,
                shelf_no=None,
                unprojected_reason=reason,
            )
        projected = projection["projected_on"]
        projection["within_horizon"] = bool(
            projected and parse_date(str(projected)) <= horizon_end
        )
        projection["expires_before_projection"] = bool(
            projected
            and parse_date(str(entry["expires_on"])) < parse_date(str(projected))
        )
        projections.append(projection)

    kiln_rows: list[dict[str, Any]] = []
    for state in states:
        kiln = state["kiln"]
        slots, typical_cycle = _slots_in_horizon(
            state,
            active,
            horizon_days=horizon_days,
            turnaround_days=effective_turnaround,
        )
        usable = int(
            kilns.shelf_area_mm2(kiln)
            * loads.USABLE_SHELF_FRACTION
            * int(kiln["shelf_count"])
        )
        utilisation = (
            round(1000 * int(state["assigned_within_horizon"]) / slots) if slots else 0
        )
        kiln_rows.append(
            {
                "code": kiln["code"],
                "name": kiln["name"],
                "fuel": kiln["fuel"],
                "status": kiln["status"],
                "max_cone": kiln["max_cone"],
                "available": state["available"],
                "unavailable_reason": state["unavailable_reason"],
                "shelf_count": kiln["shelf_count"],
                "usable_area_mm2_per_load": usable,
                "typical_cycle_days": typical_cycle,
                "slots_in_horizon": slots,
                "assigned_loads": state["assigned_loads"],
                "assigned_pieces": state["assigned_pieces"],
                "assigned_within_horizon": state["assigned_within_horizon"],
                "utilisation_tenths_pct": utilisation,
                "next_available_on": state["next_available"].isoformat(),
            }
        )

    groups: dict[str, dict[str, Any]] = {}
    for entry in demand:
        group = groups.setdefault(
            str(entry["cone_group"]),
            {
                "cone_group": entry["cone_group"],
                "kind": entry["kind"],
                "pieces": 0,
                "footprint_mm2": 0,
                "overdue": 0,
            },
        )
        group["pieces"] += 1
        group["footprint_mm2"] += int(entry["footprint_mm2"])
        group["overdue"] += 1 if entry["overdue"] else 0
    demand_by_group = sorted(
        groups.values(), key=lambda g: (str(g["kind"]), str(g["cone_group"]))
    )

    projected_dates = [
        parse_date(str(p["projected_on"])) for p in projections if p["projected_on"]
    ]
    unprojected = [p for p in projections if not p["projected_on"]]
    beyond = [p for p in projections if p["projected_on"] and not p["within_horizon"]]
    backlog_weeks: int | None
    clears_on: str | None
    if projected_dates and not unprojected:
        backlog_weeks = math.ceil(((max(projected_dates) - start).days + 1) / 7)
        clears_on = max(projected_dates).isoformat()
    elif projected_dates:
        backlog_weeks = None
        clears_on = None
    else:
        backlog_weeks = 0 if not demand else None
        clears_on = None
    bottleneck = None
    busy = [row for row in kiln_rows if row["assigned_loads"]]
    if busy:
        bottleneck = max(
            busy,
            key=lambda r: (
                int(r["utilisation_tenths_pct"]),
                int(r["assigned_loads"]),
                str(r["next_available_on"]),
            ),
        )["code"]

    overdue = [p for p in projections if p["overdue"]]
    if overdue:
        codes = ", ".join(str(p["entry_code"]) for p in overdue)
        warnings.append(f"{len(overdue)} queue entr(ies) already expired: {codes}")
    expiring = [p for p in projections if p["expires_before_projection"]]
    if expiring:
        codes = ", ".join(str(p["entry_code"]) for p in expiring)
        warnings.append(
            f"{len(expiring)} entr(ies) expire before their projected"
            f" firing: {codes}"
        )
    for group in demand_by_group:
        stuck = [p for p in unprojected if p["cone_group"] == group["cone_group"]]
        if stuck:
            warnings.append(
                f"{group['cone_group']}: {len(stuck)} piece(s) have no"
                f" compatible kiln/schedule ({stuck[0]['unprojected_reason']})"
            )
    if beyond:
        warnings.append(
            f"{len(beyond)} piece(s) project beyond the {weeks}-week horizon"
        )
    if demand and not any(row["available"] for row in kiln_rows):
        warnings.append("no kiln is available; the queue cannot move")

    pipeline: list[dict[str, Any]] = []
    queued_piece_ids = {
        int(row["piece_id"])
        for row in store.all(
            "SELECT piece_id FROM queue_entries"
            " WHERE status IN ('waiting', 'offered')"
        )
    }
    for status, kind in _PIPELINE:
        waiting = [
            piece
            for piece in pieces.list_pieces(store, status=status)
            if int(piece["id"]) not in queued_piece_ids
        ]
        pipeline.append(
            {
                "piece_status": status,
                "next_kind": kind,
                "pieces": len(waiting),
                "footprint_mm2": sum(
                    loads.footprint_mm2(int(p["diameter_mm"])) for p in waiting
                ),
            }
        )

    total_footprint = sum(int(e["footprint_mm2"]) for e in demand)
    shelf_fill = []
    for load in simulated:
        state = load["_state"]
        kiln = state["kiln"]
        usable = int(
            kilns.shelf_area_mm2(kiln)
            * loads.USABLE_SHELF_FRACTION
            * int(kiln["shelf_count"])
        )
        used = sum(int(v) for v in load["shelf_used_mm2"].values())
        shelf_fill.append(round(1000 * used / usable) if usable else 0)

    return {
        "starts_on": start.isoformat(),
        "horizon_weeks": weeks,
        "horizon_ends_on": horizon_end.isoformat(),
        "turnaround_days": turnaround_days,
        "effective_turnaround_days": effective_turnaround,
        "extra_shift": extra_shift,
        "kiln_down": down_code,
        "kilns": kiln_rows,
        "total_slots_in_horizon": sum(
            int(row["slots_in_horizon"]) for row in kiln_rows
        ),
        "demand_pieces": len(demand),
        "demand_footprint_mm2": total_footprint,
        "demand_by_cone_group": demand_by_group,
        "pipeline_not_queued": pipeline,
        "simulated_loads": len(simulated),
        "average_shelf_fill_tenths_pct": (
            round(sum(shelf_fill) / len(shelf_fill)) if shelf_fill else 0
        ),
        "projections": projections,
        "projected_pieces": len(projected_dates),
        "unprojected_pieces": len(unprojected),
        "beyond_horizon_pieces": len(beyond),
        "backlog_weeks": backlog_weeks,
        "queue_clears_on": clears_on,
        "bottleneck_kiln": bottleneck,
        "warnings": warnings,
    }
