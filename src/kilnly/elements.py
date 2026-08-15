"""Kiln element health: resistance drift, prediction and load gating.

Electric kiln elements age by oxidising and thinning: their cold
resistance creeps up, the zone delivers less power at the same
voltage, firings stretch out and the top of the kiln stops keeping up
with the bottom. The trade rule is to replace a set when resistance
has risen about ten percent over its new baseline — past fifteen the
kiln may not reach cone at all with a full load.

Kilnly tracks each element zone of an electric kiln against its
installed baseline:

- Readings are cold resistance in milliohms, dated, optionally tied
  to the firing after which they were taken (which must be a firing
  of that kiln). A reading of zero is an open circuit: the zone has
  failed, not drifted. Readings never run backwards in time.
- Health derives from the latest drift: ok under 5%, watch from 5%,
  replace-due from 10%, critical from 15%. Crossing into replace-due
  (or failing) opens a maintenance repair task for the kiln exactly
  once per crossing, so the workshop list and the resistance log
  cannot disagree.
- Replacement prediction uses both clocks the element lives by:
  firings since installation against its rated firing life, and the
  observed drift rate per firing extrapolated to the 10% line. The
  smaller remaining count wins.
- A kiln with a failed or critical zone refuses to ready a load or
  start a firing: packing ware into a kiln that cannot reach cone
  wastes a day and a load of glaze. Watch/replace-due zones warn in
  reports but do not block — the studio may finish the week first.
- Zone balance compares drift across a kiln's zones; a spread over
  five points means uneven heating even if every zone is in limits.
  Replacing a zone supersedes it: the old zone keeps its readings,
  the new one starts from its own baseline in the same slot.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from typing import Any

from . import kilns, maintenance
from .errors import (
    ConflictError,
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .store import Store, grouped_rows, lookup_code_or_id, rows_by_id
from .values import now_iso, parse_date, require_choice, require_code, require_range

ZONE_STATUSES = ("active", "failed", "replaced")
HEALTHS = ("ok", "watch", "replace_due", "critical", "failed", "no_readings")
WATCH_TENTHS = 50  # 5.0% drift
REPLACE_TENTHS = 100  # 10.0%
CRITICAL_TENTHS = 150  # 15.0%
BALANCE_SPREAD_TENTHS = 50
TASK_DUE_DAYS = 7
DEFAULT_RATED_FIRINGS = 150


def drift_tenths(baseline_milliohms: int, resistance_milliohms: int) -> int:
    """Resistance rise over baseline, in tenths of a percent."""
    return round(
        (resistance_milliohms - baseline_milliohms) * 1000 / baseline_milliohms
    )


def health_for(status: str, drift: int | None) -> str:
    if status == "failed":
        return "failed"
    if drift is None:
        return "no_readings"
    if drift >= CRITICAL_TENTHS:
        return "critical"
    if drift >= REPLACE_TENTHS:
        return "replace_due"
    if drift >= WATCH_TENTHS:
        return "watch"
    return "ok"


def _decorate_zone(
    row: dict[str, Any],
    kiln_code: Any,
    readings: list[dict[str, Any]],
    firings: int,
) -> dict[str, Any]:
    latest = readings[-1] if readings else None
    drift = (
        drift_tenths(
            int(row["baseline_milliohms"]), int(latest["resistance_milliohms"])
        )
        if latest and int(latest["resistance_milliohms"]) > 0
        else None
    )
    rated_remaining = max(0, int(row["rated_firings"]) - firings)
    drift_remaining: int | None = None
    if drift is not None and drift > 0 and firings > 0:
        per_firing = drift / firings
        drift_remaining = max(0, round((REPLACE_TENTHS - drift) / per_firing))
    predicted = (
        min(rated_remaining, drift_remaining)
        if drift_remaining is not None
        else rated_remaining
    )
    return {
        **row,
        "kiln_code": kiln_code,
        "readings": readings,
        "latest_resistance_milliohms": (
            int(latest["resistance_milliohms"]) if latest else None
        ),
        "latest_read_on": latest["read_on"] if latest else None,
        "drift_tenths": drift,
        "health": health_for(str(row["status"]), drift),
        "firings_since_install": firings,
        "rated_firings_remaining": rated_remaining,
        "drift_firings_remaining": drift_remaining,
        "predicted_firings_remaining": predicted,
    }


def _decorate_zones(store: Store, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Decorate many zones with batch lookups, not one round-trip each.

    Firings since install depend on each zone's own installed_on, so
    the kilns' firings are fetched once grouped and counted in memory.
    """
    ids = [int(row["id"]) for row in rows]
    kiln_rows = rows_by_id(store, "kilns", [int(row["kiln_id"]) for row in rows])
    grouped = grouped_rows(
        store, "element_readings", "zone_id", ids, frozenset({"zone_id"})
    )
    firing_rows = rows_by_id(
        store,
        "firings",
        [
            int(reading["firing_id"])
            for group in grouped.values()
            for reading in group
            if reading["firing_id"] is not None
        ],
    )
    kiln_firings = grouped_rows(
        store,
        "firings",
        "kiln_id",
        [int(row["kiln_id"]) for row in rows],
        frozenset({"kiln_id"}),
    )
    decorated = []
    for row in rows:
        readings = [
            {
                **reading,
                "firing_code": (
                    firing_rows[int(reading["firing_id"])]["code"]
                    if reading["firing_id"] is not None
                    and int(reading["firing_id"]) in firing_rows
                    else None
                ),
            }
            for reading in sorted(
                grouped[int(row["id"])],
                key=lambda r: (str(r["read_on"]), int(r["id"])),
            )
        ]
        firings = sum(
            1
            for firing in kiln_firings[int(row["kiln_id"])]
            if str(firing["started_on"]) >= str(row["installed_on"])
            and firing["status"] in ("completed", "failed", "aborted")
        )
        decorated.append(
            _decorate_zone(
                row,
                kiln_rows[int(row["kiln_id"])]["code"],
                readings,
                firings,
            )
        )
    return decorated


def get_zone(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "kiln_element_zones", ref)
    if row is None:
        raise NotFoundError(f"element zone not found: {ref}")
    return _decorate_zones(store, [row])[0]


def add_zone(
    store: Store,
    actor: str,
    *,
    code: str,
    kiln_ref: str | int,
    zone_no: int,
    baseline_milliohms: int,
    installed_on: str | date | None = None,
    rated_firings: int = DEFAULT_RATED_FIRINGS,
    label: str = "",
) -> dict[str, Any]:
    code = require_code(code, "element zone code")
    require_range(zone_no, 1, 8, "zone number")
    if baseline_milliohms <= 0:
        raise ValidationError("baseline resistance must be positive milliohms")
    if rated_firings <= 0:
        raise ValidationError("rated firings must be positive")
    installed = (
        parse_date(installed_on, "installed date") if installed_on else date.today()
    )
    try:
        with store.write(
            actor, "element.add_zone", "kiln_element_zone", detail={"code": code}
        ):
            kiln = kilns.get_kiln(store, kiln_ref)
            if kiln["fuel"] != "electric":
                raise ValidationError(
                    f"kiln {kiln['code']} is {kiln['fuel']}; only electric"
                    " kilns have element zones"
                )
            if kiln["status"] == "retired":
                raise TransitionError(f"kiln {kiln['code']} is retired")
            clash = store.one(
                "SELECT code FROM kiln_element_zones WHERE kiln_id = ?"
                " AND zone_no = ? AND status IN ('active', 'failed')",
                (kiln["id"], zone_no),
            )
            if clash is not None:
                raise ConflictError(
                    f"kiln {kiln['code']} zone {zone_no} already has"
                    f" element {clash['code']}; replace it instead"
                )
            cursor = store.conn.execute(
                "INSERT INTO kiln_element_zones (code, kiln_id, zone_no,"
                " label, baseline_milliohms, installed_on, rated_firings,"
                " status, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, 'active', ?)",
                (
                    code,
                    kiln["id"],
                    zone_no,
                    label.strip(),
                    baseline_milliohms,
                    installed.isoformat(),
                    rated_firings,
                    now_iso(),
                ),
            )
            zone_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"element zone code already exists: {code}"
        ) from exc
    return get_zone(store, zone_id)


def list_zones(
    store: Store, *, kiln_ref: str = "", status: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if kiln_ref:
        clauses.append("kiln_id = ?")
        params.append(kilns.get_kiln(store, kiln_ref)["id"])
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, ZONE_STATUSES, "zone status"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM kiln_element_zones{where}"  # noqa: S608
        " ORDER BY kiln_id, zone_no, id",
        tuple(params),
    )
    return _decorate_zones(store, rows)


def _open_task(
    store: Store, actor: str, zone: dict[str, Any], when: date, reason: str
) -> str:
    code = f"ELM-{zone['code']}-{when.isoformat()}"
    existing = store.one("SELECT code FROM maintenance_tasks WHERE code = ?", (code,))
    if existing is not None:
        return code
    task = maintenance.add_task(
        store,
        actor,
        code=code,
        title=(
            f"Replace element zone {zone['zone_no']} ({zone['code']})"
            f" on kiln {zone['kiln_code']}: {reason}"
        ),
        target_kind="kiln",
        target_ref=str(zone["kiln_code"]),
        kind="repair",
        due_on=when + timedelta(days=TASK_DUE_DAYS),
        notes=f"opened automatically from element reading on {when.isoformat()}",
        on=when,
    )
    return str(task["code"])


def record_reading(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    resistance_milliohms: int,
    on: str | date | None = None,
    firing_ref: str = "",
    note: str = "",
) -> dict[str, Any]:
    """Record a cold-resistance reading; 0 milliohms means open circuit."""
    if resistance_milliohms < 0:
        raise ValidationError("resistance must not be negative")
    when = parse_date(on, "reading date") if on else date.today()
    task_code = ""
    with store.write(actor, "element.reading", "kiln_element_zone"):
        zone = get_zone(store, ref)
        if zone["status"] == "replaced":
            raise TransitionError(
                f"element {zone['code']} was replaced; read its successor"
            )
        if zone["status"] == "failed" and resistance_milliohms > 0:
            raise TransitionError(
                f"element {zone['code']} failed open-circuit; a live"
                " reading means the zone was replaced, not repaired"
            )
        if when < parse_date(str(zone["installed_on"])):
            raise ValidationError("reading predates the element's installation")
        if zone["latest_read_on"] and when < parse_date(str(zone["latest_read_on"])):
            raise ValidationError("readings must not run backwards in time")
        firing_id = None
        if firing_ref.strip():
            firing = lookup_code_or_id(store, "firings", firing_ref.strip())
            if firing is None:
                raise NotFoundError(f"firing not found: {firing_ref}")
            if int(firing["kiln_id"]) != int(zone["kiln_id"]):
                raise ConflictError(
                    f"firing {firing['code']} ran on a different kiln"
                    f" than element {zone['code']}"
                )
            firing_id = int(firing["id"])
        previous_drift = zone["drift_tenths"]
        store.conn.execute(
            "INSERT INTO element_readings (zone_id, firing_id, read_on,"
            " resistance_milliohms, note, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (
                zone["id"],
                firing_id,
                when.isoformat(),
                resistance_milliohms,
                note.strip(),
                now_iso(),
            ),
        )
        if resistance_milliohms == 0:
            store.conn.execute(
                "UPDATE kiln_element_zones SET status = 'failed',"
                " failed_on = ? WHERE id = ?",
                (when.isoformat(), zone["id"]),
            )
            if zone["status"] != "failed":
                task_code = _open_task(
                    store, actor, zone, when, "open circuit (0 ohms)"
                )
        else:
            drift = drift_tenths(int(zone["baseline_milliohms"]), resistance_milliohms)
            crossed = drift >= REPLACE_TENTHS and (
                previous_drift is None or int(previous_drift) < REPLACE_TENTHS
            )
            if crossed:
                task_code = _open_task(
                    store,
                    actor,
                    zone,
                    when,
                    f"resistance drift {drift / 10:.1f}% over baseline",
                )
    result = get_zone(store, int(zone["id"]))
    result["maintenance_task_code"] = task_code
    return result


def replace_zone(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    new_code: str,
    baseline_milliohms: int,
    on: str | date | None = None,
    cost_cents: int = 0,
    rated_firings: int = DEFAULT_RATED_FIRINGS,
) -> dict[str, Any]:
    """Supersede a zone with a fresh element in the same slot."""
    new_code = require_code(new_code, "element zone code")
    if baseline_milliohms <= 0:
        raise ValidationError("baseline resistance must be positive milliohms")
    if cost_cents < 0:
        raise ValidationError("replacement cost must not be negative")
    if rated_firings <= 0:
        raise ValidationError("rated firings must be positive")
    when = parse_date(on, "replacement date") if on else date.today()
    try:
        with store.write(
            actor,
            "element.replace",
            "kiln_element_zone",
            detail={"new_code": new_code},
        ):
            zone = get_zone(store, ref)
            if zone["status"] == "replaced":
                raise TransitionError(f"element {zone['code']} was already replaced")
            if when < parse_date(str(zone["installed_on"])):
                raise ValidationError("replacement predates the element's installation")
            store.conn.execute(
                "UPDATE kiln_element_zones SET status = 'replaced',"
                " replaced_on = ?, replacement_cost_cents = ? WHERE id = ?",
                (when.isoformat(), cost_cents, zone["id"]),
            )
            cursor = store.conn.execute(
                "INSERT INTO kiln_element_zones (code, kiln_id, zone_no,"
                " label, baseline_milliohms, installed_on, rated_firings,"
                " status, supersedes_id, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, 'active', ?, ?)",
                (
                    new_code,
                    zone["kiln_id"],
                    zone["zone_no"],
                    zone["label"],
                    baseline_milliohms,
                    when.isoformat(),
                    rated_firings,
                    zone["id"],
                    now_iso(),
                ),
            )
            new_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"element zone code already exists: {new_code}"
        ) from exc
    result = get_zone(store, new_id)
    result["replaced_code"] = zone["code"]
    return result


def blocking_zones(store: Store, kiln_id: int) -> list[dict[str, Any]]:
    """Live zones whose state should stop a load being fired."""
    return [
        zone
        for zone in list_zones(store, kiln_ref=str(kiln_id))
        if zone["status"] in ("active", "failed")
        and zone["health"] in ("critical", "failed")
    ]


def require_kiln_elements_ok(store: Store, kiln_id: int) -> None:
    """Gate used by load-ready and firing-start."""
    blockers = blocking_zones(store, kiln_id)
    if blockers:
        names = ", ".join(
            f"zone {z['zone_no']} ({z['code']}, {z['health']})" for z in blockers
        )
        raise TransitionError(
            f"kiln element health blocks firing: {names};"
            " replace the element before loading ware"
        )


def kiln_balance(store: Store, kiln_ref: str | int) -> dict[str, Any]:
    """Drift spread across a kiln's live zones (uneven-heating check)."""
    kiln = kilns.get_kiln(store, kiln_ref)
    zones = [
        zone
        for zone in list_zones(store, kiln_ref=str(kiln["id"]))
        if zone["status"] in ("active", "failed")
    ]
    drifts = [int(z["drift_tenths"]) for z in zones if z["drift_tenths"] is not None]
    spread = max(drifts) - min(drifts) if len(drifts) > 1 else 0
    warnings: list[str] = []
    if spread > BALANCE_SPREAD_TENTHS:
        warnings.append(
            f"zone drift spread is {spread / 10:.1f} points; the kiln"
            " will heat unevenly top to bottom"
        )
    for zone in zones:
        if zone["health"] in ("replace_due", "critical", "failed"):
            warnings.append(
                f"zone {zone['zone_no']} ({zone['code']}) is {zone['health']}"
            )
        if zone["health"] == "no_readings":
            warnings.append(
                f"zone {zone['zone_no']} ({zone['code']}) has no readings yet"
            )
    return {
        "kiln_code": kiln["code"],
        "fuel": kiln["fuel"],
        "zones": zones,
        "drift_spread_tenths": spread,
        "balanced": spread <= BALANCE_SPREAD_TENTHS,
        "warnings": warnings,
    }


def due_report(store: Store, *, within_firings: int = 20) -> list[dict[str, Any]]:
    """Zones needing attention now or within the firing horizon."""
    if within_firings < 0:
        raise ValidationError("firing horizon must not be negative")
    due = []
    for zone in list_zones(store):
        if zone["status"] == "replaced":
            continue
        if zone["health"] in ("watch", "replace_due", "critical", "failed") or (
            zone["health"] == "ok"
            and int(zone["predicted_firings_remaining"]) <= within_firings
        ):
            due.append(zone)
    severity = {"failed": 0, "critical": 1, "replace_due": 2, "watch": 3, "ok": 4}
    due.sort(
        key=lambda z: (
            severity.get(str(z["health"]), 9),
            int(z["predicted_firings_remaining"]),
        )
    )
    return due


def element_summary(store: Store) -> dict[str, Any]:
    zones = list_zones(store)
    live = [z for z in zones if z["status"] in ("active", "failed")]
    by_health: dict[str, int] = {}
    for zone in live:
        key = str(zone["health"])
        by_health[key] = by_health.get(key, 0) + 1
    return {
        "zones": len(zones),
        "live_zones": len(live),
        "by_health": by_health,
        "replacements": sum(1 for z in zones if z["status"] == "replaced"),
        "replacement_cost_cents": sum(
            int(z["replacement_cost_cents"] or 0) for z in zones
        ),
        "blocking_kilns": sorted(
            {str(z["kiln_code"]) for z in live if z["health"] in ("critical", "failed")}
        ),
    }
