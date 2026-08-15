"""Chemical register, silica cleaning log and ventilation clearance.

The periodic safety checks in :mod:`kilnly.maintenance` say whether
the kiln room was inspected; this module covers the day-to-day
controls behind them. Every glaze chemical on the shelf is
registered with its hazard class, where it may be stored, the
protective equipment handling it needs, a maximum quantity the
studio is willing to hold, and the safety data sheet (SDS) on file
with its review expiry. Storage rules are physical, not paperwork:
toxic and corrosive chemicals live in the chemical store, and
nothing flammable is stored in the kiln room. A chemical can be
quarantined (spill, damaged container, suspect label) and then
cannot be reactivated without a note saying what changed.

Silica is the studio's chronic hazard, and dry sweeping is how it
gets airborne, so the cleaning log refuses dry methods in the
areas where clay and glaze dust settles and tracks a wet-cleaning
interval per area instead.

Finally, ventilation clearance turns the kiln-room ventilation
check into a gate: once a studio records ventilation checks, a
failed or overdue latest check blocks starting a firing. A studio
that has never recorded one is flagged in the attention report
rather than silently locked out on upgrade.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from typing import Any

from . import materials
from .errors import (
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .maintenance import AREAS
from .store import Store, aggregates_by_parent, lookup_code_or_id, rows_by_id
from .values import now_iso, parse_date, require_choice, require_code, require_text

HAZARDS = ("silica", "toxic", "corrosive", "flammable", "oxidizer", "none")
CHEMICAL_STATUSES = ("active", "quarantined", "retired")
CLEANING_METHODS = ("wet_wipe", "wet_mop", "hepa_vacuum", "dry_sweep")
# Wet-cleaning interval per area: glaze and kiln rooms shed the most
# silica-bearing dust, so they are cleaned weekly.
CLEANING_INTERVAL_DAYS = {
    "kiln_room": 7,
    "glaze_room": 7,
    "studio": 14,
    "chemical_store": 30,
}
# Areas where dry sweeping would put settled silica back in the air.
NO_DRY_SWEEP_AREAS = ("kiln_room", "glaze_room", "studio")
SDS_EXPIRY_WARNING_DAYS = 30


def _check_storage(hazard: str, area: str) -> None:
    if hazard in ("toxic", "corrosive") and area != "chemical_store":
        raise ValidationError(
            f"a {hazard} chemical must be stored in the chemical_store, not {area}"
        )
    if hazard == "flammable" and area == "kiln_room":
        raise ValidationError("flammable chemicals are never stored in the kiln_room")
    if hazard == "oxidizer" and area == "kiln_room":
        raise ValidationError("oxidizers are never stored in the kiln_room")


# ------------------------------------------------------------ chemicals
def add_chemical(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    hazard: str = "none",
    storage_area: str = "chemical_store",
    material_ref: str = "",
    ppe: str = "",
    max_quantity_grams: int = 0,
    sds_filed_on: str | date | None = None,
    sds_expires_on: str | date | None = None,
    notes: str = "",
) -> dict[str, Any]:
    code = require_code(code, "chemical code")
    name = require_text(name, "chemical name")
    hazard = require_choice(hazard, HAZARDS, "chemical hazard")
    storage_area = require_choice(storage_area, AREAS, "storage area")
    _check_storage(hazard, storage_area)
    if max_quantity_grams < 0:
        raise ValidationError("maximum quantity must not be negative")
    if hazard != "none" and not ppe.strip():
        raise ValidationError(
            f"a {hazard} chemical needs its PPE recorded (mask, gloves, ...)"
        )
    filed = parse_date(sds_filed_on, "SDS filed date") if sds_filed_on else None
    expires = parse_date(sds_expires_on, "SDS expiry date") if sds_expires_on else None
    if expires is not None and filed is None:
        raise ValidationError("an SDS expiry needs the date the sheet was filed")
    if filed is not None and expires is not None and expires <= filed:
        raise ValidationError("SDS expiry must be after the filed date")
    if hazard in ("toxic", "corrosive", "flammable") and filed is None:
        raise ValidationError(f"a {hazard} chemical needs an SDS on file")
    try:
        with store.write(actor, "chemical.add", "chemical", detail={"code": code}):
            material_id = None
            if material_ref:
                material = materials.get_material(store, material_ref)
                material_id = int(material["id"])
                if hazard != "none" and material["hazard"] not in (hazard, "none"):
                    raise ValidationError(
                        f"material {material['code']} is registered as a"
                        f" {material['hazard']} hazard, not {hazard}"
                    )
            cursor = store.conn.execute(
                "INSERT INTO chemical_register (code, name, material_id,"
                " hazard, storage_area, ppe, max_quantity_grams,"
                " sds_filed_on, sds_expires_on, status, notes, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?)",
                (
                    code,
                    name,
                    material_id,
                    hazard,
                    storage_area,
                    ppe.strip(),
                    max_quantity_grams,
                    filed.isoformat() if filed else None,
                    expires.isoformat() if expires else None,
                    notes.strip(),
                    now_iso(),
                ),
            )
            chemical_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"chemical code already exists: {code}"
        ) from exc
    return get_chemical(store, chemical_id)


def _decorate_chemical(
    row: dict[str, Any], material_code: Any, stock: int | None, when: date
) -> dict[str, Any]:
    sds_state = "none"
    if row["sds_expires_on"]:
        expires = parse_date(str(row["sds_expires_on"]))
        if expires < when:
            sds_state = "expired"
        elif expires <= when + timedelta(days=SDS_EXPIRY_WARNING_DAYS):
            sds_state = "expiring"
        else:
            sds_state = "current"
    elif row["sds_filed_on"]:
        sds_state = "filed_no_expiry"
    return {
        **row,
        "material_code": material_code,
        "stock_grams": stock,
        "over_limit": bool(
            stock is not None
            and int(row["max_quantity_grams"]) > 0
            and stock > int(row["max_quantity_grams"])
        ),
        "sds_state": sds_state,
    }


def _decorate_rows(
    store: Store, rows: list[dict[str, Any]], when: date
) -> list[dict[str, Any]]:
    material_ids = [
        int(row["material_id"]) for row in rows if row["material_id"] is not None
    ]
    material_rows = rows_by_id(store, "materials", material_ids)
    # Stock is the signed sum of a material's movements, as
    # materials.get_material computes it.
    stock = aggregates_by_parent(
        store,
        "material_movements",
        "material_id",
        {"stock_grams": "COALESCE(SUM(signed_grams), 0)"},
        material_ids,
        allowed_columns=frozenset({"material_id"}),
    )
    return [
        _decorate_chemical(
            row,
            (
                material_rows[int(row["material_id"])]["code"]
                if row["material_id"] is not None
                else None
            ),
            (
                int((stock.get(int(row["material_id"])) or {}).get("stock_grams") or 0)
                if row["material_id"] is not None
                else None
            ),
            when,
        )
        for row in rows
    ]


def get_chemical(
    store: Store, ref: str | int, *, on: str | date | None = None
) -> dict[str, Any]:
    row = lookup_code_or_id(store, "chemical_register", ref)
    if row is None:
        raise NotFoundError(f"chemical not found: {ref}")
    when = parse_date(on, "report date") if on else date.today()
    return _decorate_rows(store, [row], when)[0]


def list_chemicals(
    store: Store,
    *,
    status: str = "",
    hazard: str = "",
    storage_area: str = "",
    on: str | date | None = None,
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, CHEMICAL_STATUSES, "chemical status"))
    if hazard:
        clauses.append("hazard = ?")
        params.append(require_choice(hazard, HAZARDS, "chemical hazard"))
    if storage_area:
        clauses.append("storage_area = ?")
        params.append(require_choice(storage_area, AREAS, "storage area"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM chemical_register{where} ORDER BY hazard, code",  # noqa: S608
        tuple(params),
    )
    if not rows:
        return []
    when = parse_date(on, "report date") if on else date.today()
    return _decorate_rows(store, rows, when)


def _change_chemical(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    action: str,
    allowed_from: tuple[str, ...],
    target: str,
    note: str,
) -> dict[str, Any]:
    if not note.strip():
        raise ValidationError(f"{action} needs a note saying why")
    with store.write(actor, f"chemical.{action}", "chemical"):
        chemical = get_chemical(store, ref)
        if chemical["status"] not in allowed_from:
            raise TransitionError(
                f"chemical {chemical['code']} is {chemical['status']};"
                f" it cannot be {target}"
            )
        store.conn.execute(
            "UPDATE chemical_register SET status = ?, notes = ? WHERE id = ?",
            (target, note.strip(), chemical["id"]),
        )
    return get_chemical(store, int(chemical["id"]))


def quarantine_chemical(
    store: Store, actor: str, ref: str | int, *, note: str = ""
) -> dict[str, Any]:
    return _change_chemical(
        store,
        actor,
        ref,
        action="quarantine",
        allowed_from=("active",),
        target="quarantined",
        note=note,
    )


def reactivate_chemical(
    store: Store, actor: str, ref: str | int, *, note: str = ""
) -> dict[str, Any]:
    return _change_chemical(
        store,
        actor,
        ref,
        action="reactivate",
        allowed_from=("quarantined",),
        target="active",
        note=note,
    )


def retire_chemical(
    store: Store, actor: str, ref: str | int, *, note: str = ""
) -> dict[str, Any]:
    return _change_chemical(
        store,
        actor,
        ref,
        action="retire",
        allowed_from=("active", "quarantined"),
        target="retired",
        note=note,
    )


def renew_sds(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    filed_on: str | date,
    expires_on: str | date | None = None,
) -> dict[str, Any]:
    filed = parse_date(filed_on, "SDS filed date")
    expires = parse_date(expires_on, "SDS expiry date") if expires_on else None
    if expires is not None and expires <= filed:
        raise ValidationError("SDS expiry must be after the filed date")
    with store.write(actor, "chemical.sds_renew", "chemical"):
        chemical = get_chemical(store, ref)
        if chemical["status"] == "retired":
            raise TransitionError(
                f"chemical {chemical['code']} is retired; its SDS needs no renewal"
            )
        store.conn.execute(
            "UPDATE chemical_register SET sds_filed_on = ?,"
            " sds_expires_on = ? WHERE id = ?",
            (
                filed.isoformat(),
                expires.isoformat() if expires else None,
                chemical["id"],
            ),
        )
    return get_chemical(store, int(chemical["id"]), on=filed)


# -------------------------------------------------------------- cleaning
def record_cleaning(
    store: Store,
    actor: str,
    *,
    area: str,
    method: str = "wet_mop",
    minutes: int = 0,
    on: str | date | None = None,
    notes: str = "",
) -> dict[str, Any]:
    area = require_choice(area, AREAS, "cleaning area")
    method = require_choice(method, CLEANING_METHODS, "cleaning method")
    if minutes < 0:
        raise ValidationError("cleaning minutes must not be negative")
    if method == "dry_sweep" and area in NO_DRY_SWEEP_AREAS:
        raise ValidationError(
            f"dry sweeping in the {area} puts silica back in the air;"
            " wet-wipe, wet-mop or HEPA-vacuum instead"
        )
    when = parse_date(on, "cleaning date") if on else date.today()
    next_due = when + timedelta(days=CLEANING_INTERVAL_DAYS[area])
    with store.write(actor, "cleaning.record", "cleaning_log", detail={"area": area}):
        cursor = store.conn.execute(
            "INSERT INTO cleaning_logs (area, method, minutes, cleaned_on,"
            " next_due_on, notes, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                area,
                method,
                minutes,
                when.isoformat(),
                next_due.isoformat(),
                notes.strip(),
                now_iso(),
            ),
        )
        log_id = int(cursor.lastrowid or 0)
    row = store.one("SELECT * FROM cleaning_logs WHERE id = ?", (log_id,))
    if row is None:  # pragma: no cover - just inserted above
        raise NotFoundError(f"cleaning log not found: {log_id}")
    return row


def list_cleaning(
    store: Store, *, area: str = "", limit: int = 50
) -> list[dict[str, Any]]:
    if limit < 1:
        raise ValidationError("limit must be at least 1")
    clauses = ""
    params: list[Any] = []
    if area:
        clauses = " WHERE area = ?"
        params.append(require_choice(area, AREAS, "cleaning area"))
    params.append(limit)
    return store.all(
        f"SELECT * FROM cleaning_logs{clauses}"  # noqa: S608
        " ORDER BY cleaned_on DESC, id DESC LIMIT ?",
        tuple(params),
    )


def cleaning_status(
    store: Store, *, on: str | date | None = None
) -> list[dict[str, Any]]:
    """Latest wet-cleaning state per area, overdue first."""
    when = parse_date(on, "report date") if on else date.today()
    latest: dict[str, dict[str, Any]] = {}
    for row in list_cleaning(store, limit=10000):
        latest.setdefault(str(row["area"]), row)
    report: list[dict[str, Any]] = []
    for area in AREAS:
        found = latest.get(area)
        if found is None:
            report.append(
                {
                    "area": area,
                    "method": None,
                    "cleaned_on": None,
                    "next_due_on": None,
                    "days_overdue": None,
                    "overdue": True,
                }
            )
        else:
            due = parse_date(str(found["next_due_on"]))
            report.append(
                {
                    "area": area,
                    "method": found["method"],
                    "cleaned_on": found["cleaned_on"],
                    "next_due_on": found["next_due_on"],
                    "days_overdue": max((when - due).days, 0),
                    "overdue": when > due,
                }
            )
    return sorted(
        report,
        key=lambda row: (
            not row["overdue"],
            -(row["days_overdue"] or 9999),
            str(row["area"]),
        ),
    )


# ------------------------------------------------------------ ventilation
def ventilation_clearance(
    store: Store, *, on: str | date | None = None
) -> dict[str, Any]:
    """Whether the kiln room may be fired in, from ventilation checks.

    The latest kiln-room ventilation check at or before the date
    decides: a pass inside its interval clears the room, a failure
    or a lapsed interval blocks it. No check at all is reported as
    ``never_checked`` and does not block (see module docstring).
    """
    when = parse_date(on, "clearance date") if on else date.today()
    row = store.one(
        "SELECT * FROM safety_checks WHERE area = 'kiln_room'"
        " AND kind = 'ventilation' AND checked_on <= ?"
        " ORDER BY checked_on DESC, id DESC LIMIT 1",
        (when.isoformat(),),
    )
    if row is None:
        return {
            "state": "never_checked",
            "cleared": True,
            "checked_on": None,
            "next_due_on": None,
            "result": None,
            "days_overdue": None,
        }
    due = parse_date(str(row["next_due_on"]))
    if row["result"] == "fail":
        state = "failed"
    elif when > due:
        state = "overdue"
    else:
        state = "cleared"
    return {
        "state": state,
        "cleared": state == "cleared",
        "checked_on": row["checked_on"],
        "next_due_on": row["next_due_on"],
        "result": row["result"],
        "days_overdue": max((when - due).days, 0),
    }


def require_ventilation_clearance(
    store: Store, *, on: str | date | None = None
) -> dict[str, Any]:
    clearance = ventilation_clearance(store, on=on)
    if not clearance["cleared"]:
        raise TransitionError(
            "kiln-room ventilation check "
            f"{clearance['state']} (checked {clearance['checked_on']},"
            f" next due {clearance['next_due_on']}); record a passing"
            " ventilation check before firing"
        )
    return clearance


# -------------------------------------------------------------- attention
def safety_attention(store: Store, *, on: str | date | None = None) -> dict[str, Any]:
    """Everything safety-shaped that wants a human, in one report."""
    when = parse_date(on, "report date") if on else date.today()
    chemicals = [
        chemical
        for chemical in list_chemicals(store, on=when)
        if chemical["status"] != "retired"
    ]
    cleaning = cleaning_status(store, on=when)
    clearance = ventilation_clearance(store, on=when)
    return {
        "on": when.isoformat(),
        "ventilation": clearance,
        "cleaning_overdue": [row for row in cleaning if row["overdue"]],
        "chemicals_quarantined": [c for c in chemicals if c["status"] == "quarantined"],
        "chemicals_over_limit": [c for c in chemicals if c["over_limit"]],
        "sds_expired": [c for c in chemicals if c["sds_state"] == "expired"],
        "sds_expiring": [c for c in chemicals if c["sds_state"] == "expiring"],
        "chemicals_registered": len(chemicals),
    }
