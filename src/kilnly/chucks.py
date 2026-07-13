"""Trimming chucks: the support that holds ware upside down.

Trimming is where a thrown pot gets its foot, and it happens
with the piece inverted on a chuck -- a clay cylinder thrown
for the purpose, a foam pad, a rubber grip ring, or a cone
that centres narrow necks. The chuck has to match the rim it
carries: too small and the rim overhangs and flexes under the
tool, too large and the wall bears on a hard edge and rings
chatter marks into the foot. This module registers each chuck
by kind, material and size, records every trimming session
laid on it, and tracks how many sessions it has done since
its surface was last trued, cleaned or re-padded.

The rules are the ones that ruin feet. Clay moisture must sit
in the leather-hard band: wetter and the rim slumps under its
own weight on the chuck, drier and the loop tool chatters and
tears instead of shaving. Rim diameter is checked against
chuck diameter with a window that depends on the kind, because
a cone centres by wedging inside the neck while a pad carries
the rim flat. A cut foot ring needs real depth, a flat foot
needs none, and shavings weight against minutes is sanity
checked so a session record cannot claim a kilogram of clay
came off in two minutes. Outcomes -- clean, chattered, cut
through the wall, off centre, cracked -- are kept per session
so a chuck that keeps throwing work off centre shows up in
the report instead of being blamed on whoever trimmed last.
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

CHUCK_STATUSES = ("active", "maintenance", "retired")
CHUCK_KINDS = ("cylinder", "cone", "pad", "grip")
CHUCK_MATERIALS = ("clay", "foam", "rubber", "wood")
TOOLS = ("loop", "wire", "knife", "sponge")
FEET = ("flat", "foot_ring", "bevel", "recessed")
OUTCOMES = ("clean", "chattered", "through_wall", "off_center", "cracked")
# Rim diameter as a percentage window of chuck diameter, per kind.
# A cone wedges inside a narrower neck; a pad must carry the rim
# with margin to spare; a cylinder is matched close to the rim.
RIM_WINDOW_PCT = {
    "cylinder": (80, 105),
    "cone": (40, 90),
    "pad": (30, 85),
    "grip": (70, 110),
}
MOISTURE_LOW_TENTHS = 140
MOISTURE_HIGH_TENTHS = 210
MAX_SHAVINGS_GRAMS_PER_MINUTE = 60
_CHUCK_COLUMNS = frozenset({"status", "uses_since_service", "last_service_on"})


def _session_aggregates(store: Store, ids: list[int]) -> dict[int, dict[str, Any]]:
    """Session counts for many chucks in one GROUP BY query."""
    if not ids:
        return {}
    marks = ", ".join("?" for _ in ids)
    rows = store.all(
        "SELECT chuck_id, COUNT(*) AS sessions,"  # noqa: S608
        " COALESCE(SUM(CASE WHEN outcome = 'clean' THEN 1 ELSE 0 END), 0)"
        " AS clean, COALESCE(SUM(shavings_grams), 0) AS shavings"
        f" FROM trim_sessions WHERE chuck_id IN ({marks})"
        " GROUP BY chuck_id",
        tuple(ids),
    )
    return {int(row["chuck_id"]): row for row in rows}


def _decorate(row: dict[str, Any], sessions: dict[str, Any] | None) -> dict[str, Any]:
    total = int((sessions or {}).get("sessions") or 0)
    clean = int((sessions or {}).get("clean") or 0)
    return {
        **row,
        "sessions": total,
        "clean_sessions": clean,
        "shavings_grams": int((sessions or {}).get("shavings") or 0),
        "success_pct": round(100 * clean / total) if total else None,
        "service_due": int(row["uses_since_service"])
        >= int(row["service_interval_uses"]),
    }


def get_chuck(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "trim_chucks", ref)
    if row is None:
        raise NotFoundError(f"trimming chuck not found: {ref}")
    return _decorate(
        row, _session_aggregates(store, [int(row["id"])]).get(int(row["id"]))
    )


def list_chucks(
    store: Store, *, status: str = "", kind: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, CHUCK_STATUSES, "chuck status"))
    if kind:
        clauses.append("kind = ?")
        params.append(require_choice(kind, CHUCK_KINDS, "chuck kind"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM trim_chucks{where} ORDER BY code",  # noqa: S608
        tuple(params),
    )
    aggregates = _session_aggregates(store, [int(row["id"]) for row in rows])
    return [_decorate(row, aggregates.get(int(row["id"]))) for row in rows]


def add_chuck(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str,
    material: str,
    diameter_mm: int,
    height_mm: int,
    service_interval_uses: int = 40,
    acquired_on: str | date | None = None,
) -> dict[str, Any]:
    """Register a chuck with its kind, material and size."""
    code = require_code(code, "chuck code")
    name = require_text(name, "chuck name")
    kind = require_choice(kind, CHUCK_KINDS, "chuck kind")
    material = require_choice(material, CHUCK_MATERIALS, "chuck material")
    require_range(diameter_mm, 30, 600, "diameter mm")
    require_range(height_mm, 5, 400, "height mm")
    if kind == "pad" and height_mm > 60:
        raise ValidationError(
            f"a pad {height_mm} mm tall is a pedestal, not a pad;"
            " ware balanced that high tips under the tool"
        )
    if kind == "cone" and height_mm < diameter_mm // 3:
        raise ValidationError(
            f"a cone {diameter_mm} mm across and only {height_mm} mm"
            " tall is too shallow to centre a neck; it wedges"
            " nothing and the piece walks"
        )
    if kind == "grip" and material not in ("rubber", "foam"):
        raise ValidationError(
            f"a grip chuck grips by friction; {material} does not"
            " grip, it slides -- grips are rubber or foam"
        )
    require_range(service_interval_uses, 2, 1000, "service interval uses")
    acquired = (
        parse_date(acquired_on, "acquired on").isoformat() if acquired_on else None
    )
    try:
        with store.write(
            actor, "chucks.add_chuck", "trim_chuck", detail={"code": code}
        ):
            cursor = store.conn.execute(
                "INSERT INTO trim_chucks (code, name, kind, material,"
                " diameter_mm, height_mm, service_interval_uses,"
                " uses_since_service, status, acquired_on, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, 0, 'active', ?, ?)",
                (
                    code,
                    name,
                    kind,
                    material,
                    diameter_mm,
                    height_mm,
                    service_interval_uses,
                    acquired,
                    now_iso(),
                ),
            )
            chuck_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"trimming chuck code already exists: {code}"
        ) from exc
    return get_chuck(store, chuck_id)


def fit_check(store: Store, ref: str | int, *, rim_diameter_mm: int) -> dict[str, Any]:
    """Whether a rim of this diameter sits safely on the chuck."""
    require_range(rim_diameter_mm, 20, 800, "rim diameter mm")
    chuck = get_chuck(store, ref)
    low, high = RIM_WINDOW_PCT[str(chuck["kind"])]
    pct = round(100 * rim_diameter_mm / int(chuck["diameter_mm"]))
    return {
        "code": chuck["code"],
        "kind": chuck["kind"],
        "chuck_diameter_mm": chuck["diameter_mm"],
        "rim_diameter_mm": rim_diameter_mm,
        "rim_pct_of_chuck": pct,
        "window_low_pct": low,
        "window_high_pct": high,
        "fits": low <= pct <= high,
    }


def record_session(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    member_ref: str | int,
    ware_form: str,
    rim_diameter_mm: int,
    moisture_tenths: int,
    tool: str,
    foot: str,
    foot_depth_mm: int,
    shavings_grams: int,
    minutes: int,
    outcome: str,
    on: str | date,
    note: str = "",
) -> dict[str, Any]:
    """One piece trimmed on the chuck, with fit and foot rules."""
    ware_form = require_text(ware_form, "ware form")
    require_range(rim_diameter_mm, 20, 800, "rim diameter mm")
    require_range(moisture_tenths, 50, 450, "moisture tenths")
    if not MOISTURE_LOW_TENTHS <= moisture_tenths <= MOISTURE_HIGH_TENTHS:
        raise ValidationError(
            f"ware at {moisture_tenths / 10:.1f}% moisture is outside"
            f" the {MOISTURE_LOW_TENTHS / 10:.1f}-"
            f"{MOISTURE_HIGH_TENTHS / 10:.1f}% leather-hard band;"
            " wetter slumps on the chuck, drier chatters and tears"
        )
    tool = require_choice(tool, TOOLS, "trimming tool")
    foot = require_choice(foot, FEET, "foot style")
    require_range(foot_depth_mm, 0, 30, "foot depth mm")
    if foot == "foot_ring" and foot_depth_mm < 3:
        raise ValidationError(
            f"a foot ring {foot_depth_mm} mm deep is a scratch, not"
            " a ring; cut at least 3 mm or call the foot flat"
        )
    if foot == "flat" and foot_depth_mm > 0:
        raise ValidationError(
            f"a flat foot has no depth; {foot_depth_mm} mm of depth"
            " is a recessed foot, record it as one"
        )
    require_range(shavings_grams, 0, 5000, "shavings grams")
    require_range(minutes, 1, 480, "minutes")
    if shavings_grams > MAX_SHAVINGS_GRAMS_PER_MINUTE * minutes:
        raise ValidationError(
            f"{shavings_grams} g of shavings in {minutes} minutes is"
            f" over {MAX_SHAVINGS_GRAMS_PER_MINUTE} g a minute; no"
            " loop tool removes clay that fast -- check the scale"
        )
    outcome = require_choice(outcome, OUTCOMES, "session outcome")
    if tool == "sponge" and shavings_grams > 0:
        raise ValidationError(
            "a sponge smooths, it does not shave; shavings with a"
            " sponge mean the tool or the weight is wrong"
        )
    trimmed_on = parse_date(on, "trimmed on")
    with store.write(actor, "chucks.session", "trim_chuck"):
        chuck = get_chuck(store, ref)
        if chuck["status"] != "active":
            raise TransitionError(
                f"chuck {chuck['code']} is {chuck['status']};"
                " sessions need an active chuck"
            )
        if chuck["service_due"]:
            raise TransitionError(
                f"chuck {chuck['code']} has trimmed"
                f" {chuck['uses_since_service']} pieces of its"
                f" {chuck['service_interval_uses']} interval; true"
                " or re-pad it before it throws work off centre"
            )
        fit = fit_check(store, ref, rim_diameter_mm=rim_diameter_mm)
        if not fit["fits"]:
            raise ValidationError(
                f"a {rim_diameter_mm} mm rim is"
                f" {fit['rim_pct_of_chuck']}% of the"
                f" {chuck['diameter_mm']} mm {chuck['kind']} chuck,"
                f" outside its {fit['window_low_pct']}-"
                f"{fit['window_high_pct']}% window; the rim will"
                " overhang, flex or bear on a hard edge"
            )
        member = members.require_active(store, member_ref)
        cursor = store.conn.execute(
            "INSERT INTO trim_sessions (chuck_id, member_id, ware_form,"
            " rim_diameter_mm, moisture_tenths, tool, foot,"
            " foot_depth_mm, shavings_grams, minutes, outcome,"
            " trimmed_on, note, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                chuck["id"],
                member["id"],
                ware_form,
                rim_diameter_mm,
                moisture_tenths,
                tool,
                foot,
                foot_depth_mm,
                shavings_grams,
                minutes,
                outcome,
                trimmed_on.isoformat(),
                note.strip(),
                now_iso(),
            ),
        )
        session_id = int(cursor.lastrowid or 0)
        update_row(
            store,
            "trim_chucks",
            int(chuck["id"]),
            {"uses_since_service": int(chuck["uses_since_service"]) + 1},
            _CHUCK_COLUMNS,
        )
    row = store.one(
        "SELECT s.*, c.code AS chuck_code FROM trim_sessions s"  # noqa: S608
        " JOIN trim_chucks c ON c.id = s.chuck_id WHERE s.id = ?",
        (session_id,),
    )
    if row is None:  # pragma: no cover - row was just written
        raise NotFoundError("trim session vanished")
    return row


def list_sessions(
    store: Store, ref: str | int, *, outcome: str = ""
) -> list[dict[str, Any]]:
    chuck = get_chuck(store, ref)
    clauses = ["s.chuck_id = ?"]
    params: list[Any] = [chuck["id"]]
    if outcome:
        clauses.append("s.outcome = ?")
        params.append(require_choice(outcome, OUTCOMES, "session outcome"))
    return store.all(
        "SELECT s.*, c.code AS chuck_code FROM trim_sessions s"  # noqa: S608
        " JOIN trim_chucks c ON c.id = s.chuck_id"
        f" WHERE {' AND '.join(clauses)} ORDER BY s.trimmed_on, s.id",
        tuple(params),
    )


def service_chuck(
    store: Store, actor: str, ref: str | int, *, on: str | date, note: str = ""
) -> dict[str, Any]:
    """True, clean or re-pad the chuck; resets its use counter."""
    serviced_on = parse_date(on, "serviced on")
    with store.write(actor, "chucks.service", "trim_chuck"):
        chuck = get_chuck(store, ref)
        if chuck["status"] == "retired":
            raise TransitionError(f"chuck {chuck['code']} is retired")
        store.conn.execute(
            "INSERT INTO trim_services (chuck_id, serviced_on,"
            " uses_at_service, note, created_at) VALUES (?, ?, ?, ?, ?)",
            (
                chuck["id"],
                serviced_on.isoformat(),
                chuck["uses_since_service"],
                note.strip(),
                now_iso(),
            ),
        )
        update_row(
            store,
            "trim_chucks",
            int(chuck["id"]),
            {"uses_since_service": 0, "last_service_on": serviced_on.isoformat()},
            _CHUCK_COLUMNS,
        )
    return get_chuck(store, ref)


def set_chuck_status(
    store: Store, actor: str, ref: str | int, *, status: str
) -> dict[str, Any]:
    status = require_choice(status, CHUCK_STATUSES, "chuck status")
    with store.write(actor, "chucks.status", "trim_chuck"):
        chuck = get_chuck(store, ref)
        if chuck["status"] == "retired" and status != "retired":
            raise TransitionError(
                f"chuck {chuck['code']} is retired; retirement is final"
            )
        update_row(
            store, "trim_chucks", int(chuck["id"]), {"status": status}, _CHUCK_COLUMNS
        )
    return get_chuck(store, ref)


def chucks_attention(store: Store, *, on: str | date) -> list[dict[str, Any]]:
    today = parse_date(on, "attention on")
    attention = []
    for chuck in list_chucks(store):
        if chuck["status"] == "retired":
            continue
        reasons = []
        if chuck["status"] == "maintenance":
            reasons.append("in_maintenance")
        if chuck["service_due"]:
            reasons.append("service_due")
        elif (
            int(chuck["uses_since_service"]) * 5
            >= int(chuck["service_interval_uses"]) * 4
        ):
            reasons.append("service_nearly_due")
        last = chuck.get("last_service_on") or chuck.get("acquired_on")
        if last and (today - parse_date(str(last))).days > 730:
            reasons.append("unserviced_over_two_years")
        if int(chuck["sessions"]) >= 5 and int(chuck["success_pct"] or 0) < 60:
            reasons.append("poor_trimming_record")
        if int(chuck["sessions"]) == 0 and chuck["status"] == "active":
            reasons.append("never_used")
        if reasons:
            attention.append({**chuck, "reasons": reasons})
    return attention


def chucks_report(store: Store) -> dict[str, Any]:
    chucks = [
        {
            "code": c["code"],
            "kind": c["kind"],
            "material": c["material"],
            "sessions": c["sessions"],
            "success_pct": c["success_pct"],
            "shavings_grams": c["shavings_grams"],
            "uses_since_service": c["uses_since_service"],
        }
        for c in list_chucks(store)
    ]
    outcomes = store.all(
        "SELECT outcome, COUNT(*) AS sessions FROM trim_sessions"
        " GROUP BY outcome ORDER BY sessions DESC, outcome"
    )
    warnings = [
        f"chuck {c['code']} trims cleanly only {c['success_pct']}%"
        f" of {c['sessions']} sessions; check it for wobble and"
        " a glazed, slippery surface"
        for c in chucks
        if int(c["sessions"]) >= 5
        and c["success_pct"] is not None
        and int(c["success_pct"]) < 60
    ]
    return {"chucks": chucks, "outcomes": outcomes, "warnings": warnings}


def chucks_summary(store: Store, *, on: str | date) -> dict[str, Any]:
    chucks = list_chucks(store)
    return {
        "chucks": len(chucks),
        "active": sum(1 for c in chucks if c["status"] == "active"),
        "sessions": sum(int(c["sessions"]) for c in chucks),
        "clean_sessions": sum(int(c["clean_sessions"]) for c in chucks),
        "shavings_grams": sum(int(c["shavings_grams"]) for c in chucks),
        "attention": [str(c["code"]) for c in chucks_attention(store, on=on)],
    }
