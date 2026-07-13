"""Glaze spray booth: guns, pressure, filters and overspray.

Spraying glaze is the one application method that puts the glaze
into the air on purpose. A booth with a fan and filters, a gun
matched to the glaze's specific gravity, and a respirator are not
accessories; they are the difference between an even coat and a
studio full of silica-bearing dust settling on everything,
including lungs. Sprayed coats also behave differently from
dipped ones -- thinner, drier, built in passes -- so the session
record keeps the numbers that make a surface repeatable: gun,
pressure, gravity, coats, pieces, minutes.

Each gun type has a pressure window it actually works in: an
airbrush at venturi pressures atomises glaze into fog that never
lands, a venturi gun starved of pressure spits. Glaze gravity
for spraying sits in its own band, thinner than dipping gravity,
and a session outside it is refused rather than recorded as a
mystery failure. Filters load with every session minute; when a
booth's filter hours pass its interval the booth stops accepting
sessions until the filter is changed, because a loaded filter
means the fan is moving air around the booth instead of through
it. Overspray reclaimed from the booth walls and floor is
weighed back, so the studio can see what spraying costs against
dipping -- and reclaim contaminated with floor grit is marked
as such instead of quietly returning to the bucket.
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

BOOTH_STATUSES = ("active", "maintenance", "retired")
FILTER_TYPES = ("pleated", "baffle", "water_wash", "hepa")
GUNS = ("hvlp", "venturi", "airbrush", "pressure_pot")
# Working pressure windows in tenths of a bar, per gun type.
PRESSURE_WINDOWS = {
    "hvlp": (5, 15),
    "venturi": (25, 60),
    "airbrush": (10, 30),
    "pressure_pot": (10, 35),
}
SG_MIN_HUNDREDTHS = 130
SG_MAX_HUNDREDTHS = 160
_BOOTH_COLUMNS = frozenset({"status", "filter_minutes", "last_filter_on"})


def _session_aggregates(store: Store, ids: list[int]) -> dict[int, dict[str, Any]]:
    """Session totals for many booths in one GROUP BY query."""
    if not ids:
        return {}
    marks = ", ".join("?" for _ in ids)
    rows = store.all(
        "SELECT booth_id, COUNT(*) AS sessions,"  # noqa: S608
        " COALESCE(SUM(pieces), 0) AS pieces,"
        " COALESCE(SUM(minutes), 0) AS minutes,"
        " COALESCE(SUM(reclaim_grams), 0) AS reclaim_grams,"
        " COALESCE(SUM(glaze_used_grams), 0) AS glaze_used_grams"
        f" FROM spray_sessions WHERE booth_id IN ({marks})"
        " GROUP BY booth_id",
        tuple(ids),
    )
    return {int(row["booth_id"]): row for row in rows}


def _decorate(row: dict[str, Any], sessions: dict[str, Any] | None) -> dict[str, Any]:
    used = int((sessions or {}).get("glaze_used_grams") or 0)
    reclaim = int((sessions or {}).get("reclaim_grams") or 0)
    return {
        **row,
        "sessions": int((sessions or {}).get("sessions") or 0),
        "pieces_sprayed": int((sessions or {}).get("pieces") or 0),
        "session_minutes": int((sessions or {}).get("minutes") or 0),
        "reclaim_grams": reclaim,
        "glaze_used_grams": used,
        "reclaim_pct": round(100 * reclaim / used) if used else None,
        "filter_due": int(row["filter_minutes"]) >= int(row["filter_interval_minutes"]),
    }


def get_booth(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "spray_booths", ref)
    if row is None:
        raise NotFoundError(f"spray booth not found: {ref}")
    return _decorate(
        row, _session_aggregates(store, [int(row["id"])]).get(int(row["id"]))
    )


def list_booths(store: Store, *, status: str = "") -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, BOOTH_STATUSES, "booth status"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM spray_booths{where} ORDER BY code",  # noqa: S608
        tuple(params),
    )
    aggregates = _session_aggregates(store, [int(row["id"]) for row in rows])
    return [_decorate(row, aggregates.get(int(row["id"]))) for row in rows]


def add_booth(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    filter_type: str,
    fan_cfm: int,
    filter_interval_hours: int = 40,
    installed_on: str | date | None = None,
) -> dict[str, Any]:
    """Register a spray booth with its fan and filter interval.

    Fan capacity is checked against a floor: a booth moving under
    about 300 cfm does not capture overspray at the face, it
    merely stirs it, and registering it as a booth would let
    sessions pretend otherwise.
    """
    code = require_code(code, "booth code")
    name = require_text(name, "booth name")
    filter_type = require_choice(filter_type, FILTER_TYPES, "filter type")
    require_range(fan_cfm, 100, 10000, "fan cfm")
    if fan_cfm < 300:
        raise ValidationError(
            f"fan moves {fan_cfm} cfm; under 300 cfm the booth stirs"
            " overspray instead of capturing it at the face"
        )
    require_range(filter_interval_hours, 5, 500, "filter interval hours")
    installed = (
        parse_date(installed_on, "installed on").isoformat() if installed_on else None
    )
    try:
        with store.write(
            actor, "spraybooth.add_booth", "spray_booth", detail={"code": code}
        ):
            cursor = store.conn.execute(
                "INSERT INTO spray_booths (code, name, filter_type, fan_cfm,"
                " filter_interval_minutes, filter_minutes, status,"
                " installed_on, created_at)"
                " VALUES (?, ?, ?, ?, ?, 0, 'active', ?, ?)",
                (
                    code,
                    name,
                    filter_type,
                    fan_cfm,
                    filter_interval_hours * 60,
                    installed,
                    now_iso(),
                ),
            )
            booth_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"spray booth code already exists: {code}"
        ) from exc
    return get_booth(store, booth_id)


def record_session(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    member_ref: str | int,
    glaze_name: str,
    gun: str,
    pressure_bar_tenths: int,
    sg_hundredths: int,
    coats: int,
    pieces: int,
    minutes: int,
    glaze_used_grams: int,
    reclaim_grams: int = 0,
    respirator_checked: bool = False,
    on: str | date,
    note: str = "",
) -> dict[str, Any]:
    """One spraying session, with the numbers that repeat it.

    The respirator gate, the gun's pressure window and the
    spraying gravity band are all enforced here, and the session
    minutes load the booth's filter whether or not anyone
    remembers to think about filters.
    """
    glaze_name = require_text(glaze_name, "glaze name")
    gun = require_choice(gun, GUNS, "spray gun")
    require_range(pressure_bar_tenths, 1, 100, "pressure tenths of a bar")
    low, high = PRESSURE_WINDOWS[gun]
    if not low <= pressure_bar_tenths <= high:
        raise ValidationError(
            f"{gun} at {pressure_bar_tenths / 10:.1f} bar is outside its"
            f" {low / 10:.1f}-{high / 10:.1f} bar working window;"
            " it will fog or spit instead of laying a coat"
        )
    require_range(sg_hundredths, 100, 200, "specific gravity hundredths")
    if not SG_MIN_HUNDREDTHS <= sg_hundredths <= SG_MAX_HUNDREDTHS:
        raise ValidationError(
            f"glaze gravity {sg_hundredths / 100:.2f} is outside the"
            f" {SG_MIN_HUNDREDTHS / 100:.2f}-{SG_MAX_HUNDREDTHS / 100:.2f}"
            " spraying band; dipping gravity clogs a gun and thin"
            " gravity runs off vertical ware"
        )
    require_range(coats, 1, 10, "spray coats")
    require_range(pieces, 1, 500, "pieces sprayed")
    require_range(minutes, 5, 600, "session minutes")
    require_range(glaze_used_grams, 10, 100000, "glaze used grams")
    require_range(reclaim_grams, 0, 100000, "reclaim grams")
    if reclaim_grams > glaze_used_grams:
        raise ValidationError(
            "reclaimed overspray cannot exceed the glaze that was sprayed"
        )
    if not respirator_checked:
        raise ValidationError(
            "no respirator check recorded; spraying glaze without one"
            " is not a session this studio runs"
        )
    sprayed_on = parse_date(on, "sprayed on")
    with store.write(actor, "spraybooth.session", "spray_booth"):
        booth = get_booth(store, ref)
        if booth["status"] != "active":
            raise TransitionError(
                f"spray booth {booth['code']} is {booth['status']};"
                " sessions need an active booth"
            )
        if booth["filter_due"]:
            raise TransitionError(
                f"booth {booth['code']} filter is at"
                f" {int(booth['filter_minutes']) // 60} h of its"
                f" {int(booth['filter_interval_minutes']) // 60} h interval;"
                " change the filter before spraying again"
            )
        member = members.require_active(store, member_ref)
        cursor = store.conn.execute(
            "INSERT INTO spray_sessions (booth_id, member_id, glaze_name,"
            " gun, pressure_bar_tenths, sg_hundredths, coats, pieces,"
            " minutes, glaze_used_grams, reclaim_grams,"
            " respirator_checked, sprayed_on, note, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?)",
            (
                booth["id"],
                member["id"],
                glaze_name,
                gun,
                pressure_bar_tenths,
                sg_hundredths,
                coats,
                pieces,
                minutes,
                glaze_used_grams,
                reclaim_grams,
                sprayed_on.isoformat(),
                note.strip(),
                now_iso(),
            ),
        )
        session_id = int(cursor.lastrowid or 0)
        update_row(
            store,
            "spray_booths",
            int(booth["id"]),
            {"filter_minutes": int(booth["filter_minutes"]) + minutes},
            _BOOTH_COLUMNS,
        )
    row = store.one(
        "SELECT s.*, b.code AS booth_code FROM spray_sessions s"  # noqa: S608
        " JOIN spray_booths b ON b.id = s.booth_id WHERE s.id = ?",
        (session_id,),
    )
    if row is None:  # pragma: no cover - row was just written
        raise NotFoundError("spray session vanished")
    return row


def list_sessions(
    store: Store, ref: str | int, *, gun: str = ""
) -> list[dict[str, Any]]:
    booth = get_booth(store, ref)
    clauses = ["s.booth_id = ?"]
    params: list[Any] = [booth["id"]]
    if gun:
        clauses.append("s.gun = ?")
        params.append(require_choice(gun, GUNS, "spray gun"))
    return store.all(
        "SELECT s.*, b.code AS booth_code FROM spray_sessions s"  # noqa: S608
        " JOIN spray_booths b ON b.id = s.booth_id"
        f" WHERE {' AND '.join(clauses)} ORDER BY s.sprayed_on, s.id",
        tuple(params),
    )


def change_filter(
    store: Store, actor: str, ref: str | int, *, on: str | date, note: str = ""
) -> dict[str, Any]:
    changed_on = parse_date(on, "filter changed on")
    with store.write(actor, "spraybooth.filter", "spray_booth"):
        booth = get_booth(store, ref)
        if booth["status"] == "retired":
            raise TransitionError(f"spray booth {booth['code']} is retired")
        store.conn.execute(
            "INSERT INTO spray_filter_changes (booth_id, changed_on,"
            " loaded_minutes, note, created_at) VALUES (?, ?, ?, ?, ?)",
            (
                booth["id"],
                changed_on.isoformat(),
                booth["filter_minutes"],
                note.strip(),
                now_iso(),
            ),
        )
        update_row(
            store,
            "spray_booths",
            int(booth["id"]),
            {"filter_minutes": 0, "last_filter_on": changed_on.isoformat()},
            _BOOTH_COLUMNS,
        )
    return get_booth(store, ref)


def set_booth_status(
    store: Store, actor: str, ref: str | int, *, status: str
) -> dict[str, Any]:
    status = require_choice(status, BOOTH_STATUSES, "booth status")
    with store.write(actor, "spraybooth.status", "spray_booth"):
        booth = get_booth(store, ref)
        if booth["status"] == "retired" and status != "retired":
            raise TransitionError(
                f"spray booth {booth['code']} is retired; retirement is final"
            )
        update_row(
            store, "spray_booths", int(booth["id"]), {"status": status}, _BOOTH_COLUMNS
        )
    return get_booth(store, ref)


def spraybooth_attention(store: Store, *, on: str | date) -> list[dict[str, Any]]:
    today = parse_date(on, "attention on")
    attention = []
    for booth in list_booths(store):
        if booth["status"] == "retired":
            continue
        reasons = []
        if booth["status"] == "maintenance":
            reasons.append("in_maintenance")
        if booth["filter_due"]:
            reasons.append("filter_change_due")
        elif (
            int(booth["filter_minutes"]) * 5
            >= int(booth["filter_interval_minutes"]) * 4
        ):
            reasons.append("filter_nearly_due")
        last = booth.get("last_filter_on") or booth.get("installed_on")
        if last and (today - parse_date(str(last))).days > 365:
            reasons.append("filter_over_a_year_old")
        if int(booth["sessions"]) == 0 and booth["status"] == "active":
            reasons.append("never_used")
        if reasons:
            attention.append({**booth, "reasons": reasons})
    return attention


def spraybooth_report(store: Store) -> dict[str, Any]:
    booths = [
        {
            "code": b["code"],
            "sessions": b["sessions"],
            "pieces_sprayed": b["pieces_sprayed"],
            "glaze_used_grams": b["glaze_used_grams"],
            "reclaim_grams": b["reclaim_grams"],
            "reclaim_pct": b["reclaim_pct"],
            "filter_hours": round(int(b["filter_minutes"]) / 60, 1),
        }
        for b in list_booths(store)
    ]
    guns = store.all(
        "SELECT gun, COUNT(*) AS sessions, COALESCE(SUM(pieces), 0) AS pieces"
        " FROM spray_sessions GROUP BY gun ORDER BY sessions DESC, gun"
    )
    warnings = [
        f"booth {b['code']} reclaims only {b['reclaim_pct']}% of sprayed"
        " glaze; check gun pressure and distance before blaming the glaze"
        for b in booths
        if b["reclaim_pct"] is not None
        and int(b["reclaim_pct"]) < 10
        and int(b["sessions"]) >= 3
    ]
    return {"booths": booths, "guns": guns, "warnings": warnings}


def spraybooth_summary(store: Store, *, on: str | date) -> dict[str, Any]:
    booths = list_booths(store)
    return {
        "booths": len(booths),
        "active": sum(1 for b in booths if b["status"] == "active"),
        "sessions": sum(int(b["sessions"]) for b in booths),
        "pieces_sprayed": sum(int(b["pieces_sprayed"]) for b in booths),
        "attention": [str(b["code"]) for b in spraybooth_attention(store, on=on)],
    }
