"""Wedging stations: clay preparation, moisture and air pockets.

Wedging is where clay becomes throwable: it evens the moisture,
aligns the platelets and works the air out before the air can
expand in the kiln and take a wall with it. Each station is a
surface -- canvas over a board, a plaster slab that actively
pulls water out of wet reclaim, bare wood, or concrete -- with a
cutting wire or not, and a surface-renewal interval measured in
kilograms wedged, because canvas loads with dry clay dust until
it stops gripping and starts contaminating, and plaster glazes
over until it stops drinking.

A session records the method (spiral, ram's head, or cut-and-slam
for stiff reclaim), the clay, weights in and out, moisture before
and after in exact tenths of a percent, the number of wire cuts
made to check the interior, and the air pockets those cuts found.
The verdict is derived, never asserted: more than two pockets in
the cut faces means the clay goes back for more work, whatever
the potter hoped. Moisture after wedging must land in the band
the purpose wants -- throwing clay wetter than handbuilding clay,
which must hold an edge -- and weight loss is bounded, wider on
plaster, which is supposed to drink, than on canvas, which is
not. A station whose surface is due for renewal refuses sessions
until the canvas is changed or the plaster resurfaced, because
wedging on a loaded surface folds dry crumbs into every lump.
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

STATION_STATUSES = ("active", "maintenance", "retired")
SURFACES = ("canvas", "plaster", "wood", "concrete")
METHODS = ("spiral", "rams_head", "cut_and_slam")
PURPOSES = ("throwing", "handbuilding", "slab")
# Moisture-after bands in tenths of a percent, per purpose.
MOISTURE_BANDS = {
    "throwing": (200, 270),
    "handbuilding": (180, 240),
    "slab": (190, 250),
}
# Weight loss ceiling in percent of input, per surface.
LOSS_CEILING_PCT = {"canvas": 5, "plaster": 12, "wood": 6, "concrete": 6}
MAX_POCKETS_READY = 2
_STATION_COLUMNS = frozenset({"status", "grams_since_renewal", "last_renewal_on"})


def _session_aggregates(store: Store, ids: list[int]) -> dict[int, dict[str, Any]]:
    """Session totals for many stations in one GROUP BY query."""
    if not ids:
        return {}
    marks = ", ".join("?" for _ in ids)
    rows = store.all(
        "SELECT station_id, COUNT(*) AS sessions,"  # noqa: S608
        " COALESCE(SUM(output_grams), 0) AS grams,"
        " COALESCE(SUM(minutes), 0) AS minutes,"
        " COALESCE(SUM(CASE WHEN air_pockets > ? THEN 1 ELSE 0 END), 0)"
        " AS failed_checks"
        f" FROM wedge_sessions WHERE station_id IN ({marks})"
        " GROUP BY station_id",
        ((MAX_POCKETS_READY,) + tuple(ids)),
    )
    return {int(row["station_id"]): row for row in rows}


def _decorate(row: dict[str, Any], sessions: dict[str, Any] | None) -> dict[str, Any]:
    return {
        **row,
        "sessions": int((sessions or {}).get("sessions") or 0),
        "wedged_grams": int((sessions or {}).get("grams") or 0),
        "session_minutes": int((sessions or {}).get("minutes") or 0),
        "failed_checks": int((sessions or {}).get("failed_checks") or 0),
        "renewal_due": int(row["grams_since_renewal"])
        >= int(row["renewal_interval_grams"]),
    }


def get_station(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "wedge_stations", ref)
    if row is None:
        raise NotFoundError(f"wedging station not found: {ref}")
    return _decorate(
        row, _session_aggregates(store, [int(row["id"])]).get(int(row["id"]))
    )


def list_stations(store: Store, *, status: str = "") -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, STATION_STATUSES, "station status"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM wedge_stations{where} ORDER BY code",  # noqa: S608
        tuple(params),
    )
    aggregates = _session_aggregates(store, [int(row["id"]) for row in rows])
    return [_decorate(row, aggregates.get(int(row["id"]))) for row in rows]


def add_station(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    surface: str,
    renewal_interval_kg: int = 200,
    wire_cutter: bool = True,
    installed_on: str | date | None = None,
) -> dict[str, Any]:
    """Register a wedging station with its surface and renewal load."""
    code = require_code(code, "station code")
    name = require_text(name, "station name")
    surface = require_choice(surface, SURFACES, "wedging surface")
    require_range(renewal_interval_kg, 10, 5000, "renewal interval kg")
    installed = (
        parse_date(installed_on, "installed on").isoformat() if installed_on else None
    )
    try:
        with store.write(
            actor, "wedging.add_station", "wedge_station", detail={"code": code}
        ):
            cursor = store.conn.execute(
                "INSERT INTO wedge_stations (code, name, surface,"
                " renewal_interval_grams, grams_since_renewal, wire_cutter,"
                " status, installed_on, created_at)"
                " VALUES (?, ?, ?, ?, 0, ?, 'active', ?, ?)",
                (
                    code,
                    name,
                    surface,
                    renewal_interval_kg * 1000,
                    1 if wire_cutter else 0,
                    installed,
                    now_iso(),
                ),
            )
            station_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"wedging station code already exists: {code}"
        ) from exc
    return get_station(store, station_id)


def record_session(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    member_ref: str | int,
    clay_name: str,
    method: str,
    purpose: str,
    input_grams: int,
    output_grams: int,
    moisture_before_tenths: int,
    moisture_after_tenths: int,
    cuts: int,
    air_pockets: int,
    minutes: int,
    on: str | date,
    note: str = "",
) -> dict[str, Any]:
    """One wedging session, judged by its cut faces and moisture.

    The purpose band, the surface's weight-loss ceiling and the
    renewal gate are enforced here; the air-pocket verdict is
    derived and returned, so clay that failed its cut check is
    recorded as failed rather than quietly re-wedged off the books.
    """
    clay_name = require_text(clay_name, "clay name")
    method = require_choice(method, METHODS, "wedging method")
    purpose = require_choice(purpose, PURPOSES, "wedging purpose")
    require_range(input_grams, 200, 50000, "input grams")
    require_range(output_grams, 100, 50000, "output grams")
    if output_grams > input_grams:
        raise ValidationError(
            "wedged clay cannot weigh more than the clay that went in;"
            " check the scale or the bucket tare"
        )
    require_range(moisture_before_tenths, 50, 450, "moisture before tenths")
    require_range(moisture_after_tenths, 50, 450, "moisture after tenths")
    low, high = MOISTURE_BANDS[purpose]
    if not low <= moisture_after_tenths <= high:
        raise ValidationError(
            f"{purpose} clay at {moisture_after_tenths / 10:.1f}% moisture"
            f" is outside its {low / 10:.1f}-{high / 10:.1f}% band;"
            " too wet slumps on the wheel, too dry tears"
        )
    require_range(cuts, 1, 50, "wire cuts")
    require_range(air_pockets, 0, 200, "air pockets")
    require_range(minutes, 1, 240, "session minutes")
    if minutes * 4000 < input_grams:
        raise ValidationError(
            f"{input_grams} g in {minutes} min is not wedging, it is"
            " waving at the clay; allow at least a minute per 4 kg"
        )
    wedged_on = parse_date(on, "wedged on")
    with store.write(actor, "wedging.session", "wedge_station"):
        station = get_station(store, ref)
        if station["status"] != "active":
            raise TransitionError(
                f"wedging station {station['code']} is {station['status']};"
                " sessions need an active station"
            )
        if station["renewal_due"]:
            raise TransitionError(
                f"station {station['code']} {station['surface']} has wedged"
                f" {int(station['grams_since_renewal']) // 1000} kg of its"
                f" {int(station['renewal_interval_grams']) // 1000} kg"
                " interval; renew the surface before wedging again"
            )
        if cuts > 1 and not station["wire_cutter"]:
            raise ValidationError(
                f"station {station['code']} has no cutting wire, so"
                f" {cuts} check cuts cannot have been made there"
            )
        loss_pct = 100 * (input_grams - output_grams) / input_grams
        ceiling = LOSS_CEILING_PCT[str(station["surface"])]
        if loss_pct > ceiling:
            raise ValidationError(
                f"lost {loss_pct:.1f}% of the clay on a"
                f" {station['surface']} surface, over its {ceiling}%"
                " ceiling; that is drying or spillage, not wedging"
            )
        if station["surface"] == "plaster" and (
            moisture_after_tenths > moisture_before_tenths
        ):
            raise ValidationError(
                "plaster pulls water out of clay; moisture rising on a"
                " plaster slab means the slab is saturated or the"
                " readings are swapped"
            )
        member = members.require_active(store, member_ref)
        cursor = store.conn.execute(
            "INSERT INTO wedge_sessions (station_id, member_id, clay_name,"
            " method, purpose, input_grams, output_grams,"
            " moisture_before_tenths, moisture_after_tenths, cuts,"
            " air_pockets, minutes, wedged_on, note, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                station["id"],
                member["id"],
                clay_name,
                method,
                purpose,
                input_grams,
                output_grams,
                moisture_before_tenths,
                moisture_after_tenths,
                cuts,
                air_pockets,
                minutes,
                wedged_on.isoformat(),
                note.strip(),
                now_iso(),
            ),
        )
        session_id = int(cursor.lastrowid or 0)
        update_row(
            store,
            "wedge_stations",
            int(station["id"]),
            {"grams_since_renewal": int(station["grams_since_renewal"]) + input_grams},
            _STATION_COLUMNS,
        )
    row = store.one(
        "SELECT s.*, st.code AS station_code FROM wedge_sessions s"  # noqa: S608
        " JOIN wedge_stations st ON st.id = s.station_id WHERE s.id = ?",
        (session_id,),
    )
    if row is None:  # pragma: no cover - row was just written
        raise NotFoundError("wedge session vanished")
    return {**row, "ready": int(row["air_pockets"]) <= MAX_POCKETS_READY}


def list_sessions(
    store: Store, ref: str | int, *, method: str = ""
) -> list[dict[str, Any]]:
    station = get_station(store, ref)
    clauses = ["s.station_id = ?"]
    params: list[Any] = [station["id"]]
    if method:
        clauses.append("s.method = ?")
        params.append(require_choice(method, METHODS, "wedging method"))
    rows = store.all(
        "SELECT s.*, st.code AS station_code FROM wedge_sessions s"  # noqa: S608
        " JOIN wedge_stations st ON st.id = s.station_id"
        f" WHERE {' AND '.join(clauses)} ORDER BY s.wedged_on, s.id",
        tuple(params),
    )
    return [
        {**row, "ready": int(row["air_pockets"]) <= MAX_POCKETS_READY} for row in rows
    ]


def renew_surface(
    store: Store, actor: str, ref: str | int, *, on: str | date, note: str = ""
) -> dict[str, Any]:
    """Change the canvas or resurface the plaster; resets the load."""
    renewed_on = parse_date(on, "renewed on")
    with store.write(actor, "wedging.renew", "wedge_station"):
        station = get_station(store, ref)
        if station["status"] == "retired":
            raise TransitionError(f"wedging station {station['code']} is retired")
        store.conn.execute(
            "INSERT INTO wedge_surface_renewals (station_id, renewed_on,"
            " loaded_grams, note, created_at) VALUES (?, ?, ?, ?, ?)",
            (
                station["id"],
                renewed_on.isoformat(),
                station["grams_since_renewal"],
                note.strip(),
                now_iso(),
            ),
        )
        update_row(
            store,
            "wedge_stations",
            int(station["id"]),
            {"grams_since_renewal": 0, "last_renewal_on": renewed_on.isoformat()},
            _STATION_COLUMNS,
        )
    return get_station(store, ref)


def set_station_status(
    store: Store, actor: str, ref: str | int, *, status: str
) -> dict[str, Any]:
    status = require_choice(status, STATION_STATUSES, "station status")
    with store.write(actor, "wedging.status", "wedge_station"):
        station = get_station(store, ref)
        if station["status"] == "retired" and status != "retired":
            raise TransitionError(
                f"wedging station {station['code']} is retired;" " retirement is final"
            )
        update_row(
            store,
            "wedge_stations",
            int(station["id"]),
            {"status": status},
            _STATION_COLUMNS,
        )
    return get_station(store, ref)


def wedging_attention(store: Store, *, on: str | date) -> list[dict[str, Any]]:
    today = parse_date(on, "attention on")
    attention = []
    for station in list_stations(store):
        if station["status"] == "retired":
            continue
        reasons = []
        if station["status"] == "maintenance":
            reasons.append("in_maintenance")
        if station["renewal_due"]:
            reasons.append("surface_renewal_due")
        elif (
            int(station["grams_since_renewal"]) * 5
            >= int(station["renewal_interval_grams"]) * 4
        ):
            reasons.append("surface_nearly_due")
        last = station.get("last_renewal_on") or station.get("installed_on")
        if last and (today - parse_date(str(last))).days > 365:
            reasons.append("surface_over_a_year_old")
        if int(station["sessions"]) >= 5 and int(station["failed_checks"]) * 3 >= int(
            station["sessions"]
        ):
            reasons.append("frequent_air_pocket_failures")
        if int(station["sessions"]) == 0 and station["status"] == "active":
            reasons.append("never_used")
        if reasons:
            attention.append({**station, "reasons": reasons})
    return attention


def wedging_report(store: Store) -> dict[str, Any]:
    stations = [
        {
            "code": s["code"],
            "surface": s["surface"],
            "sessions": s["sessions"],
            "wedged_kg": round(int(s["wedged_grams"]) / 1000, 1),
            "failed_checks": s["failed_checks"],
            "since_renewal_kg": round(int(s["grams_since_renewal"]) / 1000, 1),
        }
        for s in list_stations(store)
    ]
    methods = store.all(
        "SELECT method, COUNT(*) AS sessions,"
        " COALESCE(SUM(output_grams), 0) AS grams,"
        " COALESCE(SUM(air_pockets), 0) AS pockets"
        " FROM wedge_sessions GROUP BY method ORDER BY sessions DESC, method"
    )
    clays = store.all(
        "SELECT clay_name, COUNT(*) AS sessions,"
        " ROUND(AVG(moisture_after_tenths) / 10.0, 1) AS avg_moisture_pct"
        " FROM wedge_sessions GROUP BY clay_name"
        " ORDER BY sessions DESC, clay_name"
    )
    warnings = [
        f"station {s['code']} failed {s['failed_checks']} of"
        f" {s['sessions']} cut checks; teach the spiral again or"
        " check the reclaim going in"
        for s in stations
        if int(s["sessions"]) >= 5 and int(s["failed_checks"]) * 3 >= int(s["sessions"])
    ]
    return {
        "stations": stations,
        "methods": methods,
        "clays": clays,
        "warnings": warnings,
    }


def wedging_summary(store: Store, *, on: str | date) -> dict[str, Any]:
    stations = list_stations(store)
    return {
        "stations": len(stations),
        "active": sum(1 for s in stations if s["status"] == "active"),
        "sessions": sum(int(s["sessions"]) for s in stations),
        "wedged_grams": sum(int(s["wedged_grams"]) for s in stations),
        "failed_checks": sum(int(s["failed_checks"]) for s in stations),
        "attention": [str(s["code"]) for s in wedging_attention(store, on=on)],
    }
