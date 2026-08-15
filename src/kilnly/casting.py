"""Slip casting and plaster molds.

Casting is timing and plaster. A mold drinks water from the slip;
how long the slip dwells decides the wall, and the plaster then
needs rest before it can drink again. The rules:

- A plaster mold has a form, a part count, a plaster type, a
  reconditioning interval (pours before the surface must be
  refreshed), a lifetime pour limit, and a drying rest in hours
  between pours. Its status is active, drying (resting after a
  pour, a repair or a reconditioning), damaged or retired.
  Pouring a mold that is still resting, due reconditioning,
  damaged or retired is refused; reaching the lifetime limit
  retires it on the spot.
- A slip batch is mixed from one clay body with a measured
  specific gravity (stored in hundredths, so 1.72 is 172),
  a viscosity in seconds, a deflocculant share and a volume.
  Each form wants its gravity in a band — thin plates cast from
  lighter slip than chunky sculpture — and a pour outside the
  band is refused, because the cast would be weak or the mold
  would clog. Retesting updates the measurements; settled or
  contaminated slip does not pour.
- A pour records the mold, slip, owner and dwell minutes; wall
  thickness is derived from dwell, never asserted. Net slip
  consumption by form draws the batch down. Draining cannot
  happen before the dwell has elapsed, and demolding waits for
  firming time that grows with the mold's part count; leaving a
  cast in the mold past a day is flagged, since it shrinks onto
  the plaster and tears.
- Demolding can create the ware piece (thrown state, owned by
  the caster, the slip's clay, the mold's form, wall thickness
  from the dwell) or link an existing thrown piece of theirs,
  so the cast joins the ordinary ware lifecycle.
- Defects found after demolding (pinholes, tearing, warping,
  seam lines, air bubbles, cracking) are recorded per pour with
  severity; a major defect can scrap the linked piece. Defect
  rates per mold and per slip batch show which plaster or which
  mixing is failing.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta, timezone
from typing import Any

from . import clays, members, pieces
from .errors import (
    CompatibilityError,
    ConflictError,
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .store import (
    Store,
    aggregates_by_parent,
    grouped_rows,
    lookup_code_or_id,
    rows_by_id,
)
from .values import (
    now_iso,
    parse_tenths,
    require_choice,
    require_code,
    require_range,
)

PLASTER_TYPES = ("pottery", "hydrocal", "ultracal", "dental")
MOLD_STATUSES = ("active", "drying", "damaged", "retired")
SLIP_STATUSES = ("active", "settled", "contaminated", "exhausted")
POUR_STATUSES = ("poured", "drained", "demolded", "scrapped")
DEFECT_KINDS = (
    "pinholes",
    "tearing",
    "warping",
    "seam_lines",
    "air_bubbles",
    "cracking",
)
SEVERITIES = ("minor", "major")
# Specific-gravity band per form, in hundredths (172 means 1.72).
GRAVITY_BANDS = {
    "plate": (165, 175),
    "tile": (165, 175),
    "mug": (170, 180),
    "bowl": (168, 178),
    "vase": (170, 182),
    "teapot": (172, 182),
    "sculpture": (172, 185),
    "other": (165, 185),
}
# Net slip kept by the cast, tenths of a litre per pour.
SLIP_USE_TENTHS = {
    "plate": 4,
    "tile": 3,
    "mug": 5,
    "bowl": 6,
    "vase": 9,
    "teapot": 8,
    "sculpture": 12,
    "other": 6,
}
FIRMING_MINUTES_PER_PART = 30
LATE_DEMOLD_HOURS = 24


def parse_gravity(value: str | int | float) -> int:
    """Parse specific gravity like '1.72' into hundredths (172)."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValidationError(f"specific gravity must be a number: {value!r}") from None
    hundredths = round(number * 100)
    if abs(number * 100 - hundredths) > 1e-6:
        raise ValidationError("specific gravity allows at most two decimals")
    require_range(hundredths, 100, 220, "specific gravity")
    return hundredths


def format_gravity(hundredths: int) -> str:
    return f"{hundredths // 100}.{hundredths % 100:02d}"


def wall_tenths_mm(dwell_minutes: int) -> int:
    """Derived wall thickness: a skin at once, then steady build."""
    return 15 + dwell_minutes * 5 // 4


def parse_moment(value: str | datetime | None, field: str) -> datetime:
    if value is None:
        return datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
    if isinstance(value, datetime):
        return value.replace(tzinfo=None, microsecond=0)
    text = str(value).strip().replace(" ", "T")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        raise ValidationError(
            f"{field} must be an ISO datetime (YYYY-MM-DDTHH:MM): {value!r}"
        ) from None
    return parsed.replace(tzinfo=None, microsecond=0)


def _moment_text(moment: datetime) -> str:
    return moment.isoformat(timespec="minutes")


def _defective_pours(store: Store, column: str, ids: list[int]) -> dict[int, int]:
    """Distinct defective pours per mold/slip in one grouped query.

    The join puts this beyond aggregates_by_parent (one table), so
    it is a single GROUP BY here; ``column`` is a closed literal
    (mold_id or slip_id) at the two call sites. Parents with no
    defective pours are absent.
    """
    unique = sorted(set(ids))
    if not unique:
        return {}
    marks = ", ".join("?" for _ in unique)
    rows = store.all(
        f"SELECT p.{column} AS parent_id,"  # noqa: S608
        " COUNT(DISTINCT d.pour_id) AS n FROM casting_defects d"
        " JOIN casting_pours p ON p.id = d.pour_id"
        f" WHERE p.{column} IN ({marks}) GROUP BY p.{column}",
        tuple(unique),
    )
    return {int(row["parent_id"]): int(row["n"]) for row in rows}


_DEMOLDED = (
    "COALESCE(SUM(CASE WHEN status IN ('demolded', 'scrapped')"
    " THEN 1 ELSE 0 END), 0)"
)


# ------------------------------------------------------------------- molds


def _decorate_mold(
    row: dict[str, Any], demolded: int, defective: int
) -> dict[str, Any]:
    rest_until = None
    if row["rest_until"]:
        rest_until = parse_moment(str(row["rest_until"]), "rest until")
    return {
        **row,
        "rest_until": _moment_text(rest_until) if rest_until else None,
        "recondition_due": int(row["pours_since_recondition"])
        >= int(row["max_pours_before_recondition"]),
        "pours_left_before_recondition": max(
            0,
            int(row["max_pours_before_recondition"])
            - int(row["pours_since_recondition"]),
        ),
        "lifetime_left": max(0, int(row["lifetime_pours"]) - int(row["total_pours"])),
        "demolded": demolded,
        "defective_pours": defective,
        "defect_rate_tenths": defective * 1000 // demolded if demolded else 0,
    }


def _decorate_mold_rows(
    store: Store, rows: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    if not rows:
        return []
    ids = [int(row["id"]) for row in rows]
    pours = aggregates_by_parent(
        store,
        "casting_pours",
        "mold_id",
        {"demolded": _DEMOLDED},
        ids,
        allowed_columns=frozenset({"mold_id"}),
    )
    defective = _defective_pours(store, "mold_id", ids)
    return [
        _decorate_mold(
            row,
            int((pours.get(int(row["id"])) or {}).get("demolded") or 0),
            defective.get(int(row["id"]), 0),
        )
        for row in rows
    ]


def get_mold(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "plaster_molds", ref)
    if row is None:
        raise NotFoundError(f"plaster mold not found: {ref}")
    return _decorate_mold_rows(store, [row])[0]


def list_molds(
    store: Store, *, status: str = "", form: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, MOLD_STATUSES, "mold status"))
    if form:
        clauses.append("form = ?")
        params.append(require_choice(form, pieces.FORMS, "mold form"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM plaster_molds{where} ORDER BY code",  # noqa: S608
        tuple(params),
    )
    return _decorate_mold_rows(store, rows)


def add_mold(
    store: Store,
    actor: str,
    *,
    code: str,
    form: str = "mug",
    parts: int = 2,
    plaster_type: str = "pottery",
    max_pours_before_recondition: int = 20,
    lifetime_pours: int = 100,
    rest_hours: int = 12,
    notes: str = "",
) -> dict[str, Any]:
    code = require_code(code, "mold code")
    form = require_choice(form, pieces.FORMS, "mold form")
    plaster_type = require_choice(plaster_type, PLASTER_TYPES, "plaster type")
    require_range(parts, 1, 8, "mold parts")
    require_range(max_pours_before_recondition, 1, 500, "pours before recondition")
    require_range(lifetime_pours, 1, 5000, "lifetime pours")
    require_range(rest_hours, 0, 168, "rest hours")
    if lifetime_pours < max_pours_before_recondition:
        raise ValidationError("lifetime pours cannot be below the recondition interval")
    try:
        with store.write(actor, "mold.add", "plaster_mold", detail={"code": code}):
            cursor = store.conn.execute(
                "INSERT INTO plaster_molds (code, form, parts, plaster_type,"
                " max_pours_before_recondition, lifetime_pours, rest_hours,"
                " status, notes, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, 'active', ?, ?)",
                (
                    code,
                    form,
                    parts,
                    plaster_type,
                    max_pours_before_recondition,
                    lifetime_pours,
                    rest_hours,
                    notes.strip(),
                    now_iso(),
                ),
            )
            mold_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(exc, f"mold code already exists: {code}") from exc
    return get_mold(store, mold_id)


def _mold_transition(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    action: str,
    allowed: tuple[str, ...],
    target: str,
    note: str,
    at: str | datetime | None = None,
    reset_wear: bool = False,
) -> dict[str, Any]:
    if not note.strip():
        raise ValidationError(f"{action} a mold needs a note")
    moment = parse_moment(at, f"{action} time")
    with store.write(actor, f"mold.{action}", "plaster_mold"):
        mold = get_mold(store, ref)
        if mold["status"] not in allowed:
            raise TransitionError(
                f"mold {mold['code']} is {mold['status']};"
                f" {action} is not possible from there"
            )
        rest_until = None
        if target == "drying":
            rest_until = _moment_text(moment + timedelta(hours=int(mold["rest_hours"])))
        store.conn.execute(
            "UPDATE plaster_molds SET status = ?, rest_until = ?,"
            " pours_since_recondition = CASE WHEN ? THEN 0"
            " ELSE pours_since_recondition END,"
            " reconditions = reconditions + ?, notes = ? WHERE id = ?",
            (
                target,
                rest_until,
                int(reset_wear),
                int(reset_wear),
                note.strip(),
                mold["id"],
            ),
        )
    return get_mold(store, int(mold["id"]))


def damage_mold(
    store: Store, actor: str, ref: str | int, *, note: str = ""
) -> dict[str, Any]:
    return _mold_transition(
        store,
        actor,
        ref,
        action="damage",
        allowed=("active", "drying"),
        target="damaged",
        note=note,
    )


def repair_mold(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    note: str = "",
    at: str | datetime | None = None,
) -> dict[str, Any]:
    """A repaired mold dries for its rest period before pouring."""
    return _mold_transition(
        store,
        actor,
        ref,
        action="repair",
        allowed=("damaged",),
        target="drying",
        note=note,
        at=at,
    )


def recondition_mold(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    note: str = "",
    at: str | datetime | None = None,
) -> dict[str, Any]:
    """Refresh the plaster surface; wear resets, then it dries."""
    return _mold_transition(
        store,
        actor,
        ref,
        action="recondition",
        allowed=("active", "drying"),
        target="drying",
        note=note,
        at=at,
        reset_wear=True,
    )


def retire_mold(
    store: Store, actor: str, ref: str | int, *, note: str = ""
) -> dict[str, Any]:
    return _mold_transition(
        store,
        actor,
        ref,
        action="retire",
        allowed=("active", "drying", "damaged"),
        target="retired",
        note=note,
    )


# -------------------------------------------------------------------- slip


def _decorate_slip(
    row: dict[str, Any],
    clay_code: Any,
    pours: int,
    demolded: int,
    defective: int,
) -> dict[str, Any]:
    return {
        **row,
        "clay_code": clay_code,
        "gravity": format_gravity(int(row["gravity_hundredths"])),
        "volume_litres": int(row["volume_tenths"]) / 10,
        "pours": pours,
        "demolded": demolded,
        "defective_pours": defective,
        "defect_rate_tenths": defective * 1000 // demolded if demolded else 0,
    }


def _decorate_slip_rows(
    store: Store, rows: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    if not rows:
        return []
    ids = [int(row["id"]) for row in rows]
    clay_rows = rows_by_id(store, "clays", [int(row["clay_id"]) for row in rows])
    pours = aggregates_by_parent(
        store,
        "casting_pours",
        "slip_id",
        {"pours": "COUNT(*)", "demolded": _DEMOLDED},
        ids,
        allowed_columns=frozenset({"slip_id"}),
    )
    defective = _defective_pours(store, "slip_id", ids)
    return [
        _decorate_slip(
            row,
            clay_rows[int(row["clay_id"])]["code"],
            int((pours.get(int(row["id"])) or {}).get("pours") or 0),
            int((pours.get(int(row["id"])) or {}).get("demolded") or 0),
            defective.get(int(row["id"]), 0),
        )
        for row in rows
    ]


def get_slip(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "slip_batches", ref)
    if row is None:
        raise NotFoundError(f"slip batch not found: {ref}")
    return _decorate_slip_rows(store, [row])[0]


def list_slips(store: Store, *, status: str = "") -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, SLIP_STATUSES, "slip status"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM slip_batches{where} ORDER BY code",  # noqa: S608
        tuple(params),
    )
    return _decorate_slip_rows(store, rows)


def add_slip(
    store: Store,
    actor: str,
    *,
    code: str,
    clay_ref: str | int,
    gravity: str | int | float,
    viscosity_seconds: int = 30,
    deflocculant: str | int | float = 0,
    volume_litres: str | int | float = 20,
    mixed_on: str | date | None = None,
    notes: str = "",
) -> dict[str, Any]:
    code = require_code(code, "slip code")
    gravity_hundredths = parse_gravity(gravity)
    require_range(viscosity_seconds, 1, 600, "viscosity seconds")
    deflocculant_tenths = parse_tenths(deflocculant, "deflocculant")
    require_range(deflocculant_tenths, 0, 50, "deflocculant percent")
    volume_tenths = round(float(volume_litres) * 10)
    if abs(float(volume_litres) * 10 - volume_tenths) > 1e-6:
        raise ValidationError("slip volume allows at most one decimal place")
    if volume_tenths <= 0:
        raise ValidationError("slip volume must be positive")
    from .values import parse_date

    mixed = parse_date(mixed_on, "mixed date") if mixed_on else date.today()
    try:
        with store.write(actor, "slip.add", "slip_batch", detail={"code": code}):
            clay = clays.get_clay(store, clay_ref)
            if clay["status"] != "active":
                raise TransitionError(
                    f"clay {clay['code']} is discontinued; no new slip"
                )
            cursor = store.conn.execute(
                "INSERT INTO slip_batches (code, clay_id,"
                " gravity_hundredths, viscosity_seconds,"
                " deflocculant_tenths, volume_tenths, status, mixed_on,"
                " notes, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, 'active', ?, ?, ?)",
                (
                    code,
                    clay["id"],
                    gravity_hundredths,
                    viscosity_seconds,
                    deflocculant_tenths,
                    volume_tenths,
                    mixed.isoformat(),
                    notes.strip(),
                    now_iso(),
                ),
            )
            slip_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(exc, f"slip code already exists: {code}") from exc
    return get_slip(store, slip_id)


def test_slip(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    gravity: str | int | float | None = None,
    viscosity_seconds: int | None = None,
) -> dict[str, Any]:
    """Record a fresh gravity/viscosity measurement."""
    if gravity is None and viscosity_seconds is None:
        raise ValidationError("a slip test measures gravity or viscosity")
    with store.write(actor, "slip.test", "slip_batch"):
        slip = get_slip(store, ref)
        if slip["status"] in ("contaminated", "exhausted"):
            raise TransitionError(
                f"slip {slip['code']} is {slip['status']}; it is done"
            )
        new_gravity = (
            parse_gravity(gravity)
            if gravity is not None
            else int(slip["gravity_hundredths"])
        )
        new_viscosity = (
            require_range(viscosity_seconds, 1, 600, "viscosity seconds")
            if viscosity_seconds is not None
            else int(slip["viscosity_seconds"])
        )
        store.conn.execute(
            "UPDATE slip_batches SET gravity_hundredths = ?,"
            " viscosity_seconds = ?, status = 'active' WHERE id = ?",
            (new_gravity, new_viscosity, slip["id"]),
        )
    return get_slip(store, int(slip["id"]))


def set_slip_status(
    store: Store, actor: str, ref: str | int, *, status: str, note: str = ""
) -> dict[str, Any]:
    status = require_choice(status, ("settled", "contaminated"), "slip status")
    if not note.strip():
        raise ValidationError(f"marking slip {status} needs a note")
    with store.write(actor, f"slip.{status}", "slip_batch"):
        slip = get_slip(store, ref)
        if slip["status"] in ("contaminated", "exhausted"):
            raise TransitionError(f"slip {slip['code']} is {slip['status']}")
        store.conn.execute(
            "UPDATE slip_batches SET status = ?, notes = ? WHERE id = ?",
            (status, note.strip(), slip["id"]),
        )
    return get_slip(store, int(slip["id"]))


# ------------------------------------------------------------------- pours


def _decorate_pour(
    row: dict[str, Any],
    mold_code: Any,
    slip_code: Any,
    member_code: Any,
    piece_code: Any,
    defects: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        **row,
        "mold_code": mold_code,
        "slip_code": slip_code,
        "member_code": member_code,
        "piece_code": piece_code,
        "wall_mm": int(row["wall_tenths_mm"]) / 10,
        "defects": defects,
    }


def _decorate_pour_rows(
    store: Store, rows: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    if not rows:
        return []
    mold_rows = rows_by_id(
        store, "plaster_molds", [int(row["mold_id"]) for row in rows]
    )
    slip_rows = rows_by_id(store, "slip_batches", [int(row["slip_id"]) for row in rows])
    member_rows = rows_by_id(store, "members", [int(row["member_id"]) for row in rows])
    piece_rows = rows_by_id(
        store,
        "pieces",
        [int(row["piece_id"]) for row in rows if row["piece_id"] is not None],
    )
    defects = grouped_rows(
        store,
        "casting_defects",
        "pour_id",
        [int(row["id"]) for row in rows],
        frozenset({"pour_id"}),
    )
    return [
        _decorate_pour(
            row,
            mold_rows[int(row["mold_id"])]["code"],
            slip_rows[int(row["slip_id"])]["code"],
            member_rows[int(row["member_id"])]["code"],
            (
                piece_rows[int(row["piece_id"])]["code"]
                if row["piece_id"] is not None
                else None
            ),
            defects[int(row["id"])],
        )
        for row in rows
    ]


def get_pour(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "casting_pours", ref)
    if row is None:
        raise NotFoundError(f"casting pour not found: {ref}")
    return _decorate_pour_rows(store, [row])[0]


def list_pours(
    store: Store, *, status: str = "", mold_ref: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, POUR_STATUSES, "pour status"))
    if mold_ref:
        clauses.append("mold_id = ?")
        params.append(int(get_mold(store, mold_ref)["id"]))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM casting_pours{where} ORDER BY poured_at, id",  # noqa: S608
        tuple(params),
    )
    return _decorate_pour_rows(store, rows)


def pour(
    store: Store,
    actor: str,
    *,
    code: str,
    mold_ref: str | int,
    slip_ref: str | int,
    member_ref: str | int,
    dwell_minutes: int = 20,
    at: str | datetime | None = None,
) -> dict[str, Any]:
    code = require_code(code, "pour code")
    require_range(dwell_minutes, 5, 90, "dwell minutes")
    moment = parse_moment(at, "pour time")
    try:
        with store.write(actor, "casting.pour", "casting_pour", detail={"code": code}):
            mold = get_mold(store, mold_ref)
            slip = get_slip(store, slip_ref)
            member = members.require_active(store, member_ref)
            if mold["status"] in ("damaged", "retired"):
                raise TransitionError(
                    f"mold {mold['code']} is {mold['status']}; it cannot pour"
                )
            if mold["recondition_due"]:
                raise TransitionError(
                    f"mold {mold['code']} has"
                    f" {mold['pours_since_recondition']} pours since"
                    " reconditioning; refresh the plaster first"
                )
            busy = store.one(
                "SELECT code FROM casting_pours WHERE mold_id = ?"
                " AND status IN ('poured', 'drained') LIMIT 1",
                (mold["id"],),
            )
            if busy is not None:
                raise ConflictError(
                    f"mold {mold['code']} still holds pour {busy['code']}"
                )
            if mold["rest_until"] and moment < parse_moment(
                str(mold["rest_until"]), "rest until"
            ):
                raise TransitionError(
                    f"mold {mold['code']} is still drying until"
                    f" {mold['rest_until']}; wet plaster will not cast"
                )
            if slip["status"] != "active":
                raise TransitionError(
                    f"slip {slip['code']} is {slip['status']};"
                    " stir and retest it before pouring"
                )
            low, high = GRAVITY_BANDS[str(mold["form"])]
            gravity = int(slip["gravity_hundredths"])
            if not low <= gravity <= high:
                raise CompatibilityError(
                    f"slip {slip['code']} at {format_gravity(gravity)}"
                    f" is outside the {format_gravity(low)}-"
                    f"{format_gravity(high)} band for a {mold['form']} mold"
                )
            use = SLIP_USE_TENTHS[str(mold["form"])]
            if int(slip["volume_tenths"]) < use:
                raise ConflictError(
                    f"slip {slip['code']} has {slip['volume_litres']}L left;"
                    f" a {mold['form']} cast keeps {use / 10}L"
                )
            cursor = store.conn.execute(
                "INSERT INTO casting_pours (code, mold_id, slip_id,"
                " member_id, status, dwell_minutes, wall_tenths_mm,"
                " slip_used_tenths, poured_at, created_at)"
                " VALUES (?, ?, ?, ?, 'poured', ?, ?, ?, ?, ?)",
                (
                    code,
                    mold["id"],
                    slip["id"],
                    member["id"],
                    dwell_minutes,
                    wall_tenths_mm(dwell_minutes),
                    use,
                    _moment_text(moment),
                    now_iso(),
                ),
            )
            pour_id = int(cursor.lastrowid or 0)
            remaining = int(slip["volume_tenths"]) - use
            store.conn.execute(
                "UPDATE slip_batches SET volume_tenths = ?,"
                " status = CASE WHEN ? = 0 THEN 'exhausted'"
                " ELSE status END WHERE id = ?",
                (remaining, remaining, slip["id"]),
            )
            total = int(mold["total_pours"]) + 1
            store.conn.execute(
                "UPDATE plaster_molds SET total_pours = ?,"
                " pours_since_recondition = pours_since_recondition + 1,"
                " last_poured_at = ?, status = 'drying', rest_until = ?"
                " WHERE id = ?",
                (
                    total,
                    _moment_text(moment),
                    _moment_text(moment + timedelta(hours=int(mold["rest_hours"]))),
                    mold["id"],
                ),
            )
            if total >= int(mold["lifetime_pours"]):
                store.conn.execute(
                    "UPDATE plaster_molds SET status = 'retired',"
                    " rest_until = NULL,"
                    " notes = 'lifetime pour limit reached' WHERE id = ?",
                    (mold["id"],),
                )
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(exc, f"pour code already exists: {code}") from exc
    return get_pour(store, pour_id)


def drain(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    at: str | datetime | None = None,
) -> dict[str, Any]:
    moment = parse_moment(at, "drain time")
    with store.write(actor, "casting.drain", "casting_pour"):
        row = get_pour(store, ref)
        if row["status"] != "poured":
            raise TransitionError(
                f"pour {row['code']} is {row['status']}; only a fresh" " pour drains"
            )
        earliest = parse_moment(str(row["poured_at"]), "poured at") + timedelta(
            minutes=int(row["dwell_minutes"])
        )
        if moment < earliest:
            raise TransitionError(
                f"pour {row['code']} dwells until {_moment_text(earliest)}"
                f" for its {row['wall_mm']}mm wall; draining early"
                " leaves it thin"
            )
        store.conn.execute(
            "UPDATE casting_pours SET status = 'drained', drained_at = ?"
            " WHERE id = ?",
            (_moment_text(moment), row["id"]),
        )
    return get_pour(store, int(row["id"]))


def demold(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    at: str | datetime | None = None,
    piece_code: str = "",
    link_piece_ref: str = "",
) -> dict[str, Any]:
    if piece_code and link_piece_ref:
        raise ValidationError("create a piece or link one, not both")
    moment = parse_moment(at, "demold time")
    with store.write(actor, "casting.demold", "casting_pour"):
        row = get_pour(store, ref)
        if row["status"] != "drained":
            raise TransitionError(
                f"pour {row['code']} is {row['status']}; drain it first"
            )
        mold = get_mold(store, int(row["mold_id"]))
        firming = FIRMING_MINUTES_PER_PART * int(mold["parts"])
        earliest = parse_moment(str(row["drained_at"]), "drained at") + timedelta(
            minutes=firming
        )
        if moment < earliest:
            raise TransitionError(
                f"pour {row['code']} firms until {_moment_text(earliest)}"
                f" ({firming} minutes for a {mold['parts']}-part mold);"
                " demolding early tears the cast"
            )
        poured_at = parse_moment(str(row["poured_at"]), "poured at")
        late = moment > poured_at + timedelta(hours=LATE_DEMOLD_HOURS)
        piece_id: int | None = None
        if piece_code:
            slip = get_slip(store, int(row["slip_id"]))
            piece = pieces.add_piece(
                store,
                actor,
                code=piece_code,
                member_ref=int(row["member_id"]),
                clay_ref=int(slip["clay_id"]),
                form=str(mold["form"]),
                thickness_mm=max(2, round(int(row["wall_tenths_mm"]) / 10)),
                thrown_on=moment.date(),
            )
            piece_id = int(piece["id"])
        elif link_piece_ref:
            piece = pieces.get_piece(store, link_piece_ref)
            if piece["status"] != "thrown":
                raise TransitionError(
                    f"piece {piece['code']} is {piece['status']}; only a"
                    " thrown-state piece links to a cast"
                )
            if int(piece["member_id"]) != int(row["member_id"]):
                raise ValidationError(
                    f"piece {piece['code']} belongs to"
                    f" {piece['member_code']}, not {row['member_code']}"
                )
            piece_id = int(piece["id"])
        store.conn.execute(
            "UPDATE casting_pours SET status = 'demolded',"
            " demolded_at = ?, late_demold = ?, piece_id = ? WHERE id = ?",
            (_moment_text(moment), int(late), piece_id, row["id"]),
        )
    result = get_pour(store, int(row["id"]))
    result["late_demold"] = bool(result["late_demold"])
    return result


def record_defect(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    kind: str,
    severity: str = "minor",
    note: str = "",
    scrap_piece: bool = False,
    on: str | date | None = None,
) -> dict[str, Any]:
    kind = require_choice(kind, DEFECT_KINDS, "defect kind")
    severity = require_choice(severity, SEVERITIES, "defect severity")
    if scrap_piece and severity != "major":
        raise ValidationError("only a major defect scraps the piece")
    from .values import parse_date

    when = parse_date(on, "defect date") if on else date.today()
    with store.write(actor, "casting.defect", "casting_pour"):
        row = get_pour(store, ref)
        if row["status"] not in ("demolded", "scrapped"):
            raise TransitionError(
                f"pour {row['code']} is {row['status']}; defects are"
                " found after demolding"
            )
        store.conn.execute(
            "INSERT INTO casting_defects (pour_id, kind, severity, note,"
            " recorded_on, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (row["id"], kind, severity, note.strip(), when.isoformat(), now_iso()),
        )
        if scrap_piece:
            store.conn.execute(
                "UPDATE casting_pours SET status = 'scrapped' WHERE id = ?",
                (row["id"],),
            )
            if row["piece_id"] is not None:
                piece = pieces.get_piece(store, int(row["piece_id"]))
                if piece["status"] not in pieces.TERMINAL:
                    pieces.advance(
                        store,
                        actor,
                        int(row["piece_id"]),
                        "break",
                        on=when,
                        note=f"casting defect: {kind}",
                    )
    return get_pour(store, int(row["id"]))


# ----------------------------------------------------------------- reports


def wear_due(store: Store) -> list[dict[str, Any]]:
    """Molds due reconditioning or near their lifetime limit."""
    rows = []
    for mold in list_molds(store):
        if mold["status"] == "retired":
            continue
        if mold["recondition_due"] or int(mold["lifetime_left"]) <= 5:
            rows.append(mold)
    return sorted(
        rows, key=lambda m: (not m["recondition_due"], int(m["lifetime_left"]))
    )


def defect_rates(store: Store) -> dict[str, Any]:
    by_kind: dict[str, int] = {}
    for defect in store.all("SELECT kind FROM casting_defects"):
        by_kind[str(defect["kind"])] = by_kind.get(str(defect["kind"]), 0) + 1
    return {
        "by_mold": [
            {
                "code": mold["code"],
                "form": mold["form"],
                "demolded": mold["demolded"],
                "defective_pours": mold["defective_pours"],
                "defect_rate_tenths": mold["defect_rate_tenths"],
            }
            for mold in list_molds(store)
            if int(mold["demolded"]) > 0
        ],
        "by_slip": [
            {
                "code": slip["code"],
                "clay_code": slip["clay_code"],
                "demolded": slip["demolded"],
                "defective_pours": slip["defective_pours"],
                "defect_rate_tenths": slip["defect_rate_tenths"],
            }
            for slip in list_slips(store)
            if int(slip["demolded"]) > 0
        ],
        "by_kind": dict(sorted(by_kind.items())),
    }


def casting_summary(store: Store) -> dict[str, Any]:
    molds = list_molds(store)
    slips = list_slips(store)
    pours = list_pours(store)
    by_status: dict[str, int] = {}
    for mold in molds:
        by_status[str(mold["status"])] = by_status.get(str(mold["status"]), 0) + 1
    demolded = [p for p in pours if p["status"] in ("demolded", "scrapped")]
    defective = sum(1 for p in demolded if p["defects"])
    return {
        "molds": len(molds),
        "molds_by_status": by_status,
        "recondition_due": sum(1 for m in molds if m["recondition_due"]),
        "slip_batches": len(slips),
        "slip_volume_tenths": sum(
            int(s["volume_tenths"]) for s in slips if s["status"] == "active"
        ),
        "pours": len(pours),
        "demolded": len(demolded),
        "scrapped": sum(1 for p in pours if p["status"] == "scrapped"),
        "defect_rate_tenths": defective * 1000 // len(demolded) if demolded else 0,
        "late_demolds": sum(1 for p in pours if p["late_demold"]),
    }
