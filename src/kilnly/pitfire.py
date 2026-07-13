"""Pit firing: open-air firing in a pit, trench or barrel.

Pit firing is the oldest kiln there is: bisqued ware buried in
sawdust, straw and wood in a shallow pit or a steel barrel,
lit, covered, and left to smoulder while flame, smoke and
whatever combustibles were tucked against each piece -- copper
wire, banana peel, salt, seaweed -- paint the surface. There
is no controller and no cone pack that means much; what the
studio can control is the site, the load, the weather and the
record. This module registers each pit, trench or barrel with
its size, lining and clearance from buildings, records every
firing laid in it, and tracks how many firings have passed
since the ash and charcoal were cleaned out.

The rules are the safety and honesty ones. A site needs real
clearance from buildings and fences, because an open fire is
an open fire however artistic the intent. A barrel is steel
or it is a bonfire in a tube; a pit dug too deep for its width
starves of air and never gets past smoking. Load size is
checked against both the site's stated capacity and the floor
area the pieces actually have to sit in. Peak temperature must
sit in the pit-firing band -- below it the ware is merely
dirty, above it the pit is being run as a kiln it is not --
and a high peak claimed after a short smoulder is refused.
Strong wind and rain stop a firing outright. Pit-fired ware
is porous and smoke-sealed at best, so food ware is refused:
nothing that will hold soup goes in the pit. Outcomes --
flashed, smoked, flashed and smoked, cracked, underfired --
are kept per firing so a site that keeps cracking ware in a
cold corner shows up in the report.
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

SITE_STATUSES = ("active", "maintenance", "retired")
SITE_KINDS = ("pit", "trench", "barrel")
LININGS = ("none", "brick", "sand", "steel")
FUELS = ("wood", "sawdust", "straw", "charcoal", "mixed")
WEATHERS = ("dry", "damp", "rain")
WINDS = ("calm", "light", "strong")
WARE_USES = ("decorative", "garden", "food")
OUTCOMES = ("flashed", "smoked", "flashed_smoked", "cracked", "underfired")
MIN_CLEARANCE_M = 5
PEAK_LOW_C = 600
PEAK_HIGH_C = 1100
# Floor area each piece needs, square millimetres of pit floor.
AREA_PER_PIECE_MM2 = 90_000
_SITE_COLUMNS = frozenset({"status", "firings_since_cleaning", "last_cleaned_on"})


def _floor_capacity(diameter_mm: int) -> int:
    radius = diameter_mm // 2
    return max(1, (314 * radius * radius // 100) // AREA_PER_PIECE_MM2)


def _firing_aggregates(store: Store, ids: list[int]) -> dict[int, dict[str, Any]]:
    """Firing counts for many sites in one GROUP BY query."""
    if not ids:
        return {}
    marks = ", ".join("?" for _ in ids)
    rows = store.all(
        "SELECT site_id, COUNT(*) AS firings,"  # noqa: S608
        " COALESCE(SUM(pieces), 0) AS pieces,"
        " COALESCE(SUM(CASE WHEN outcome IN ('flashed', 'smoked',"
        " 'flashed_smoked') THEN pieces ELSE 0 END), 0) AS good_pieces"
        f" FROM pit_firings WHERE site_id IN ({marks})"
        " GROUP BY site_id",
        tuple(ids),
    )
    return {int(row["site_id"]): row for row in rows}


def _decorate(row: dict[str, Any], firings: dict[str, Any] | None) -> dict[str, Any]:
    pieces = int((firings or {}).get("pieces") or 0)
    good = int((firings or {}).get("good_pieces") or 0)
    return {
        **row,
        "firings": int((firings or {}).get("firings") or 0),
        "pieces_fired": pieces,
        "success_pct": round(100 * good / pieces) if pieces else None,
        "floor_capacity_pieces": _floor_capacity(int(row["diameter_mm"])),
        "cleaning_due": int(row["firings_since_cleaning"])
        >= int(row["cleaning_interval_firings"]),
    }


def get_site(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "pit_sites", ref)
    if row is None:
        raise NotFoundError(f"pit firing site not found: {ref}")
    return _decorate(
        row, _firing_aggregates(store, [int(row["id"])]).get(int(row["id"]))
    )


def list_sites(
    store: Store, *, status: str = "", kind: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, SITE_STATUSES, "site status"))
    if kind:
        clauses.append("kind = ?")
        params.append(require_choice(kind, SITE_KINDS, "site kind"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM pit_sites{where} ORDER BY code",  # noqa: S608
        tuple(params),
    )
    aggregates = _firing_aggregates(store, [int(row["id"]) for row in rows])
    return [_decorate(row, aggregates.get(int(row["id"]))) for row in rows]


def add_site(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str,
    lining: str,
    diameter_mm: int,
    depth_mm: int,
    clearance_m: int,
    capacity_pieces: int,
    cleaning_interval_firings: int = 6,
    acquired_on: str | date | None = None,
) -> dict[str, Any]:
    """Register a pit, trench or barrel with size and clearance."""
    code = require_code(code, "site code")
    name = require_text(name, "site name")
    kind = require_choice(kind, SITE_KINDS, "site kind")
    lining = require_choice(lining, LININGS, "site lining")
    require_range(diameter_mm, 300, 4000, "diameter mm")
    require_range(depth_mm, 150, 1500, "depth mm")
    require_range(clearance_m, 0, 500, "clearance m")
    if clearance_m < MIN_CLEARANCE_M:
        raise ValidationError(
            f"{clearance_m} m of clearance is not a firing site, it"
            f" is a fire next to a building; open firing wants at"
            f" least {MIN_CLEARANCE_M} m clear of structures"
        )
    if kind == "barrel" and lining != "steel":
        raise ValidationError(
            f"a barrel lined with {lining} is not a barrel kiln;"
            " barrels are steel, and the steel is the structure"
        )
    if kind in ("pit", "trench") and depth_mm > diameter_mm:
        raise ValidationError(
            f"a {kind} {depth_mm} mm deep and {diameter_mm} mm"
            " across starves of air; it smokes at the top and"
            " never fires at the bottom"
        )
    require_range(capacity_pieces, 1, 500, "capacity pieces")
    floor = _floor_capacity(diameter_mm)
    if capacity_pieces > floor:
        raise ValidationError(
            f"{capacity_pieces} pieces cannot sit in a"
            f" {diameter_mm} mm {kind}; the floor holds about"
            f" {floor} with combustibles between them"
        )
    require_range(cleaning_interval_firings, 1, 100, "cleaning interval firings")
    acquired = (
        parse_date(acquired_on, "acquired on").isoformat() if acquired_on else None
    )
    try:
        with store.write(actor, "pitfire.add_site", "pit_site", detail={"code": code}):
            cursor = store.conn.execute(
                "INSERT INTO pit_sites (code, name, kind, lining,"
                " diameter_mm, depth_mm, clearance_m, capacity_pieces,"
                " cleaning_interval_firings, firings_since_cleaning,"
                " status, acquired_on, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 'active', ?, ?)",
                (
                    code,
                    name,
                    kind,
                    lining,
                    diameter_mm,
                    depth_mm,
                    clearance_m,
                    capacity_pieces,
                    cleaning_interval_firings,
                    acquired,
                    now_iso(),
                ),
            )
            site_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"pit firing site code already exists: {code}"
        ) from exc
    return get_site(store, site_id)


def load_check(store: Store, ref: str | int, *, pieces: int) -> dict[str, Any]:
    """Whether this many pieces fit the site, and how full it is."""
    require_range(pieces, 1, 500, "pieces")
    site = get_site(store, ref)
    capacity = min(int(site["capacity_pieces"]), int(site["floor_capacity_pieces"]))
    return {
        "code": site["code"],
        "kind": site["kind"],
        "pieces": pieces,
        "capacity_pieces": capacity,
        "fill_pct": round(100 * pieces / capacity),
        "fits": pieces <= capacity,
    }


def record_firing(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    member_ref: str | int,
    fuel: str,
    fuel_kg_tenths: int,
    pieces: int,
    ware_use: str,
    peak_temp_c: int,
    duration_hours: int,
    weather: str,
    wind: str,
    outcome: str,
    on: str | date,
    note: str = "",
) -> dict[str, Any]:
    """One pit firing, with weather, load and temperature rules."""
    fuel = require_choice(fuel, FUELS, "fuel")
    require_range(fuel_kg_tenths, 10, 5000, "fuel kg tenths")
    require_range(pieces, 1, 500, "pieces")
    ware_use = require_choice(ware_use, WARE_USES, "ware use")
    if ware_use == "food":
        raise ValidationError(
            "pit-fired ware is porous and smoke-sealed at best;"
            " food ware does not go in the pit, however good the"
            " flashing looks on a soup bowl"
        )
    require_range(peak_temp_c, 100, 1400, "peak temp c")
    if not PEAK_LOW_C <= peak_temp_c <= PEAK_HIGH_C:
        raise ValidationError(
            f"a peak of {peak_temp_c} C is outside the"
            f" {PEAK_LOW_C}-{PEAK_HIGH_C} C pit-firing band; below"
            " it the ware is dirty rather than fired, above it the"
            " pit is being claimed as a kiln it is not"
        )
    require_range(duration_hours, 1, 96, "duration hours")
    if peak_temp_c >= 950 and duration_hours < 6:
        raise ValidationError(
            f"{peak_temp_c} C in {duration_hours} hours is not a"
            " smoulder, it is a claim; a pit needs at least six"
            " hours of burn to soak ware near a thousand degrees"
        )
    if fuel_kg_tenths < pieces * 5:
        raise ValidationError(
            f"{fuel_kg_tenths / 10:.1f} kg of {fuel} for {pieces}"
            " pieces is under half a kilo a piece; the fire dies"
            " before the ware takes colour"
        )
    weather = require_choice(weather, WEATHERS, "weather")
    if weather == "rain":
        raise ValidationError(
            "rain on a pit firing cracks hot ware and turns the"
            " pit to soup; the firing waits for dry weather"
        )
    wind = require_choice(wind, WINDS, "wind")
    if wind == "strong":
        raise ValidationError(
            "strong wind carries sparks out of an open pit and"
            " fans one side white-hot while the other smokes;"
            " the firing waits for calm"
        )
    outcome = require_choice(outcome, OUTCOMES, "firing outcome")
    fired_on = parse_date(on, "fired on")
    with store.write(actor, "pitfire.firing", "pit_site"):
        site = get_site(store, ref)
        if site["status"] != "active":
            raise TransitionError(
                f"site {site['code']} is {site['status']};"
                " firings need an active site"
            )
        if site["cleaning_due"]:
            raise TransitionError(
                f"site {site['code']} has fired"
                f" {site['firings_since_cleaning']} times of its"
                f" {site['cleaning_interval_firings']} interval;"
                " dig out the ash and charcoal before the next load"
                " sits in last month's fire"
            )
        load = load_check(store, ref, pieces=pieces)
        if not load["fits"]:
            raise ValidationError(
                f"{pieces} pieces do not fit {site['code']}; it"
                f" holds {load['capacity_pieces']} with fuel and"
                " combustibles between them"
            )
        member = members.require_active(store, member_ref)
        cursor = store.conn.execute(
            "INSERT INTO pit_firings (site_id, member_id, fuel,"
            " fuel_kg_tenths, pieces, ware_use, peak_temp_c,"
            " duration_hours, weather, wind, outcome, fired_on,"
            " note, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                site["id"],
                member["id"],
                fuel,
                fuel_kg_tenths,
                pieces,
                ware_use,
                peak_temp_c,
                duration_hours,
                weather,
                wind,
                outcome,
                fired_on.isoformat(),
                note.strip(),
                now_iso(),
            ),
        )
        firing_id = int(cursor.lastrowid or 0)
        update_row(
            store,
            "pit_sites",
            int(site["id"]),
            {"firings_since_cleaning": int(site["firings_since_cleaning"]) + 1},
            _SITE_COLUMNS,
        )
    row = store.one(
        "SELECT f.*, s.code AS site_code FROM pit_firings f"  # noqa: S608
        " JOIN pit_sites s ON s.id = f.site_id WHERE f.id = ?",
        (firing_id,),
    )
    if row is None:  # pragma: no cover - row was just written
        raise NotFoundError("pit firing vanished")
    return row


def list_firings(
    store: Store, ref: str | int, *, outcome: str = ""
) -> list[dict[str, Any]]:
    site = get_site(store, ref)
    clauses = ["f.site_id = ?"]
    params: list[Any] = [site["id"]]
    if outcome:
        clauses.append("f.outcome = ?")
        params.append(require_choice(outcome, OUTCOMES, "firing outcome"))
    return store.all(
        "SELECT f.*, s.code AS site_code FROM pit_firings f"  # noqa: S608
        " JOIN pit_sites s ON s.id = f.site_id"
        f" WHERE {' AND '.join(clauses)} ORDER BY f.fired_on, f.id",
        tuple(params),
    )


def clean_site(
    store: Store, actor: str, ref: str | int, *, on: str | date, note: str = ""
) -> dict[str, Any]:
    """Dig out ash and charcoal; resets the firing counter."""
    cleaned_on = parse_date(on, "cleaned on")
    with store.write(actor, "pitfire.clean", "pit_site"):
        site = get_site(store, ref)
        if site["status"] == "retired":
            raise TransitionError(f"site {site['code']} is retired")
        store.conn.execute(
            "INSERT INTO pit_cleanings (site_id, cleaned_on,"
            " firings_at_cleaning, note, created_at)"
            " VALUES (?, ?, ?, ?, ?)",
            (
                site["id"],
                cleaned_on.isoformat(),
                site["firings_since_cleaning"],
                note.strip(),
                now_iso(),
            ),
        )
        update_row(
            store,
            "pit_sites",
            int(site["id"]),
            {
                "firings_since_cleaning": 0,
                "last_cleaned_on": cleaned_on.isoformat(),
            },
            _SITE_COLUMNS,
        )
    return get_site(store, ref)


def set_site_status(
    store: Store, actor: str, ref: str | int, *, status: str
) -> dict[str, Any]:
    status = require_choice(status, SITE_STATUSES, "site status")
    with store.write(actor, "pitfire.status", "pit_site"):
        site = get_site(store, ref)
        if site["status"] == "retired" and status != "retired":
            raise TransitionError(
                f"site {site['code']} is retired; retirement is final"
            )
        update_row(
            store, "pit_sites", int(site["id"]), {"status": status}, _SITE_COLUMNS
        )
    return get_site(store, ref)


def sites_attention(store: Store, *, on: str | date) -> list[dict[str, Any]]:
    today = parse_date(on, "attention on")
    attention = []
    for site in list_sites(store):
        if site["status"] == "retired":
            continue
        reasons = []
        if site["status"] == "maintenance":
            reasons.append("in_maintenance")
        if site["cleaning_due"]:
            reasons.append("cleaning_due")
        elif (
            int(site["firings_since_cleaning"]) * 5
            >= int(site["cleaning_interval_firings"]) * 4
        ):
            reasons.append("cleaning_nearly_due")
        last = site.get("last_cleaned_on") or site.get("acquired_on")
        if last and (today - parse_date(str(last))).days > 365:
            reasons.append("uncleaned_over_a_year")
        if int(site["pieces_fired"]) >= 20 and int(site["success_pct"] or 0) < 60:
            reasons.append("poor_firing_record")
        if int(site["firings"]) == 0 and site["status"] == "active":
            reasons.append("never_fired")
        if reasons:
            attention.append({**site, "reasons": reasons})
    return attention


def sites_report(store: Store) -> dict[str, Any]:
    sites = [
        {
            "code": s["code"],
            "kind": s["kind"],
            "lining": s["lining"],
            "firings": s["firings"],
            "pieces_fired": s["pieces_fired"],
            "success_pct": s["success_pct"],
            "firings_since_cleaning": s["firings_since_cleaning"],
        }
        for s in list_sites(store)
    ]
    outcomes = store.all(
        "SELECT outcome, COUNT(*) AS firings, SUM(pieces) AS pieces"
        " FROM pit_firings GROUP BY outcome ORDER BY firings DESC, outcome"
    )
    warnings = [
        f"site {s['code']} fires well only {s['success_pct']}% of"
        f" {s['pieces_fired']} pieces; check for a cold corner,"
        " damp fuel or ware packed too tight to breathe"
        for s in sites
        if int(s["pieces_fired"]) >= 20
        and s["success_pct"] is not None
        and int(s["success_pct"]) < 60
    ]
    return {"sites": sites, "outcomes": outcomes, "warnings": warnings}


def sites_summary(store: Store, *, on: str | date) -> dict[str, Any]:
    sites = list_sites(store)
    return {
        "sites": len(sites),
        "active": sum(1 for s in sites if s["status"] == "active"),
        "firings": sum(int(s["firings"]) for s in sites),
        "pieces_fired": sum(int(s["pieces_fired"]) for s in sites),
        "attention": [str(s["code"]) for s in sites_attention(store, on=on)],
    }
