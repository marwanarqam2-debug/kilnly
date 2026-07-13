"""Handbuilding forms: hump, slump and drape moulds for slabs.

A form is the quiet half of slab work: clay draped over a hump
or into a slump takes the form's curve and, if the timing is
right, keeps it. Forms are foam, wood, plaster or bisque, each
with its own release behaviour -- plaster drinks and releases
early, foam holds moisture against the clay and wants a release
agent and patience, bisque is in between. This module tracks
each form's shape, diameter and depth, how many drapes it has
done since its surface was last sealed or resurfaced, and every
session laid over it.

The rules are the ones that crack slabs. Slab thickness is
bounded against form depth: a thin slab over a deep hump tears
at the shoulder, a thick slab in a shallow slump never takes
the curve. Clay moisture must sit in the handbuilding band or
the slab either slumps off the form or cracks across it.
Release comes after a minimum dwell that depends on the form
material, because lifting early warps the rim and leaving foam
forms under clay for days grows mould and sticks. Shrinkage is
computed, not guessed: the finished diameter is the form
diameter less the clay's shrinkage, so a commission sized to a
shelf is checked before the slab is rolled, not after the
firing. Outcomes -- clean, cracked, warped, stuck -- are
recorded per session, so a form that keeps cracking slabs at
the shoulder is visible in the report instead of in folklore.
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

FORM_STATUSES = ("active", "maintenance", "retired")
FORM_KINDS = ("hump", "slump", "drape", "press")
FORM_MATERIALS = ("foam", "wood", "plaster", "bisque")
OUTCOMES = ("clean", "cracked", "warped", "stuck")
RELEASE_AGENTS = ("none", "cornstarch", "talc", "canvas", "plastic")
# Minimum dwell hours before release, per form material.
MIN_DWELL_HOURS = {"foam": 12, "wood": 8, "plaster": 4, "bisque": 6}
MAX_DWELL_HOURS = {"foam": 72, "wood": 120, "plaster": 168, "bisque": 120}
MOISTURE_LOW_TENTHS = 180
MOISTURE_HIGH_TENTHS = 250
_FORM_COLUMNS = frozenset({"status", "uses_since_service", "last_service_on"})


def _session_aggregates(store: Store, ids: list[int]) -> dict[int, dict[str, Any]]:
    """Session counts for many forms in one GROUP BY query."""
    if not ids:
        return {}
    marks = ", ".join("?" for _ in ids)
    rows = store.all(
        "SELECT form_id, COUNT(*) AS sessions,"  # noqa: S608
        " COALESCE(SUM(CASE WHEN outcome = 'clean' THEN 1 ELSE 0 END), 0)"
        " AS clean, COALESCE(SUM(CASE WHEN outcome != 'clean' THEN 1"
        " ELSE 0 END), 0) AS failed"
        f" FROM form_sessions WHERE form_id IN ({marks})"
        " GROUP BY form_id",
        tuple(ids),
    )
    return {int(row["form_id"]): row for row in rows}


def _decorate(row: dict[str, Any], sessions: dict[str, Any] | None) -> dict[str, Any]:
    total = int((sessions or {}).get("sessions") or 0)
    clean = int((sessions or {}).get("clean") or 0)
    return {
        **row,
        "sessions": total,
        "clean_sessions": clean,
        "failed_sessions": int((sessions or {}).get("failed") or 0),
        "success_pct": round(100 * clean / total) if total else None,
        "service_due": int(row["uses_since_service"])
        >= int(row["service_interval_uses"]),
    }


def get_form(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "hand_forms", ref)
    if row is None:
        raise NotFoundError(f"handbuilding form not found: {ref}")
    return _decorate(
        row, _session_aggregates(store, [int(row["id"])]).get(int(row["id"]))
    )


def list_forms(
    store: Store, *, status: str = "", kind: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, FORM_STATUSES, "form status"))
    if kind:
        clauses.append("kind = ?")
        params.append(require_choice(kind, FORM_KINDS, "form kind"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM hand_forms{where} ORDER BY code",  # noqa: S608
        tuple(params),
    )
    aggregates = _session_aggregates(store, [int(row["id"]) for row in rows])
    return [_decorate(row, aggregates.get(int(row["id"]))) for row in rows]


def add_form(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str,
    material: str,
    diameter_mm: int,
    depth_mm: int,
    service_interval_uses: int = 50,
    acquired_on: str | date | None = None,
) -> dict[str, Any]:
    """Register a form with its shape, size and service interval."""
    code = require_code(code, "form code")
    name = require_text(name, "form name")
    kind = require_choice(kind, FORM_KINDS, "form kind")
    material = require_choice(material, FORM_MATERIALS, "form material")
    require_range(diameter_mm, 50, 1200, "diameter mm")
    require_range(depth_mm, 10, 600, "depth mm")
    if depth_mm * 2 > diameter_mm and kind in ("hump", "slump"):
        raise ValidationError(
            f"a {kind} {depth_mm} mm deep on a {diameter_mm} mm"
            " diameter is a bucket, not a form; slabs tear at a"
            " shoulder that steep"
        )
    require_range(service_interval_uses, 2, 1000, "service interval uses")
    acquired = (
        parse_date(acquired_on, "acquired on").isoformat() if acquired_on else None
    )
    try:
        with store.write(actor, "forms.add_form", "hand_form", detail={"code": code}):
            cursor = store.conn.execute(
                "INSERT INTO hand_forms (code, name, kind, material,"
                " diameter_mm, depth_mm, service_interval_uses,"
                " uses_since_service, status, acquired_on, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, 0, 'active', ?, ?)",
                (
                    code,
                    name,
                    kind,
                    material,
                    diameter_mm,
                    depth_mm,
                    service_interval_uses,
                    acquired,
                    now_iso(),
                ),
            )
            form_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"handbuilding form code already exists: {code}"
        ) from exc
    return get_form(store, form_id)


def finished_size(
    store: Store, ref: str | int, *, shrinkage_tenths: int
) -> dict[str, Any]:
    """Finished diameter and depth after the clay shrinks off the form."""
    require_range(shrinkage_tenths, 0, 250, "shrinkage tenths")
    form = get_form(store, ref)
    factor = (1000 - shrinkage_tenths) / 1000
    return {
        "code": form["code"],
        "form_diameter_mm": form["diameter_mm"],
        "form_depth_mm": form["depth_mm"],
        "shrinkage_pct": shrinkage_tenths / 10,
        "finished_diameter_mm": round(int(form["diameter_mm"]) * factor),
        "finished_depth_mm": round(int(form["depth_mm"]) * factor),
    }


def record_session(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    member_ref: str | int,
    clay_name: str,
    slab_thickness_mm: int,
    moisture_tenths: int,
    shrinkage_tenths: int,
    release_agent: str,
    dwell_hours: int,
    outcome: str,
    on: str | date,
    note: str = "",
) -> dict[str, Any]:
    """One slab laid on the form, with thickness, dwell and outcome."""
    clay_name = require_text(clay_name, "clay name")
    require_range(slab_thickness_mm, 3, 40, "slab thickness mm")
    require_range(moisture_tenths, 50, 450, "moisture tenths")
    if not MOISTURE_LOW_TENTHS <= moisture_tenths <= MOISTURE_HIGH_TENTHS:
        raise ValidationError(
            f"slab clay at {moisture_tenths / 10:.1f}% moisture is"
            f" outside the {MOISTURE_LOW_TENTHS / 10:.1f}-"
            f"{MOISTURE_HIGH_TENTHS / 10:.1f}% handbuilding band;"
            " wetter slumps off the form, drier cracks across it"
        )
    require_range(shrinkage_tenths, 0, 250, "shrinkage tenths")
    release_agent = require_choice(release_agent, RELEASE_AGENTS, "release agent")
    require_range(dwell_hours, 1, 336, "dwell hours")
    outcome = require_choice(outcome, OUTCOMES, "session outcome")
    laid_on = parse_date(on, "laid on")
    with store.write(actor, "forms.session", "hand_form"):
        form = get_form(store, ref)
        if form["status"] != "active":
            raise TransitionError(
                f"form {form['code']} is {form['status']};"
                " sessions need an active form"
            )
        if form["service_due"]:
            raise TransitionError(
                f"form {form['code']} has done"
                f" {form['uses_since_service']} drapes of its"
                f" {form['service_interval_uses']} interval; seal or"
                " resurface it before the next slab sticks"
            )
        depth = int(form["depth_mm"])
        if slab_thickness_mm * 10 < depth and form["kind"] in ("hump", "slump"):
            raise ValidationError(
                f"a {slab_thickness_mm} mm slab over a {depth} mm deep"
                f" {form['kind']} tears at the shoulder; thicken the"
                " slab or choose a shallower form"
            )
        if slab_thickness_mm > depth and form["kind"] == "slump":
            raise ValidationError(
                f"a {slab_thickness_mm} mm slab in a {depth} mm slump"
                " never takes the curve; it bridges the rim"
            )
        material = str(form["material"])
        if dwell_hours < MIN_DWELL_HOURS[material]:
            raise ValidationError(
                f"{dwell_hours} h on a {material} form is lifted too"
                f" early; {material} wants at least"
                f" {MIN_DWELL_HOURS[material]} h before release or the"
                " rim warps"
            )
        if dwell_hours > MAX_DWELL_HOURS[material]:
            raise ValidationError(
                f"{dwell_hours} h on a {material} form is forgotten,"
                f" not drying; past {MAX_DWELL_HOURS[material]} h the"
                " clay sticks, moulds or cracks on the form"
            )
        if material == "foam" and release_agent == "none" and outcome == "clean":
            raise ValidationError(
                "bare foam holds clay fast; a clean release with no"
                " agent is not a session this studio believes --"
                " record the agent or the stuck outcome"
            )
        member = members.require_active(store, member_ref)
        finished = round(int(form["diameter_mm"]) * (1000 - shrinkage_tenths) / 1000)
        cursor = store.conn.execute(
            "INSERT INTO form_sessions (form_id, member_id, clay_name,"
            " slab_thickness_mm, moisture_tenths, shrinkage_tenths,"
            " finished_diameter_mm, release_agent, dwell_hours, outcome,"
            " laid_on, note, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                form["id"],
                member["id"],
                clay_name,
                slab_thickness_mm,
                moisture_tenths,
                shrinkage_tenths,
                finished,
                release_agent,
                dwell_hours,
                outcome,
                laid_on.isoformat(),
                note.strip(),
                now_iso(),
            ),
        )
        session_id = int(cursor.lastrowid or 0)
        update_row(
            store,
            "hand_forms",
            int(form["id"]),
            {"uses_since_service": int(form["uses_since_service"]) + 1},
            _FORM_COLUMNS,
        )
    row = store.one(
        "SELECT s.*, f.code AS form_code FROM form_sessions s"  # noqa: S608
        " JOIN hand_forms f ON f.id = s.form_id WHERE s.id = ?",
        (session_id,),
    )
    if row is None:  # pragma: no cover - row was just written
        raise NotFoundError("form session vanished")
    return row


def list_sessions(
    store: Store, ref: str | int, *, outcome: str = ""
) -> list[dict[str, Any]]:
    form = get_form(store, ref)
    clauses = ["s.form_id = ?"]
    params: list[Any] = [form["id"]]
    if outcome:
        clauses.append("s.outcome = ?")
        params.append(require_choice(outcome, OUTCOMES, "session outcome"))
    return store.all(
        "SELECT s.*, f.code AS form_code FROM form_sessions s"  # noqa: S608
        " JOIN hand_forms f ON f.id = s.form_id"
        f" WHERE {' AND '.join(clauses)} ORDER BY s.laid_on, s.id",
        tuple(params),
    )


def service_form(
    store: Store, actor: str, ref: str | int, *, on: str | date, note: str = ""
) -> dict[str, Any]:
    """Seal or resurface the form; resets its use counter."""
    serviced_on = parse_date(on, "serviced on")
    with store.write(actor, "forms.service", "hand_form"):
        form = get_form(store, ref)
        if form["status"] == "retired":
            raise TransitionError(f"form {form['code']} is retired")
        store.conn.execute(
            "INSERT INTO form_services (form_id, serviced_on, uses_at_service,"
            " note, created_at) VALUES (?, ?, ?, ?, ?)",
            (
                form["id"],
                serviced_on.isoformat(),
                form["uses_since_service"],
                note.strip(),
                now_iso(),
            ),
        )
        update_row(
            store,
            "hand_forms",
            int(form["id"]),
            {"uses_since_service": 0, "last_service_on": serviced_on.isoformat()},
            _FORM_COLUMNS,
        )
    return get_form(store, ref)


def set_form_status(
    store: Store, actor: str, ref: str | int, *, status: str
) -> dict[str, Any]:
    status = require_choice(status, FORM_STATUSES, "form status")
    with store.write(actor, "forms.status", "hand_form"):
        form = get_form(store, ref)
        if form["status"] == "retired" and status != "retired":
            raise TransitionError(
                f"form {form['code']} is retired; retirement is final"
            )
        update_row(
            store, "hand_forms", int(form["id"]), {"status": status}, _FORM_COLUMNS
        )
    return get_form(store, ref)


def forms_attention(store: Store, *, on: str | date) -> list[dict[str, Any]]:
    today = parse_date(on, "attention on")
    attention = []
    for form in list_forms(store):
        if form["status"] == "retired":
            continue
        reasons = []
        if form["status"] == "maintenance":
            reasons.append("in_maintenance")
        if form["service_due"]:
            reasons.append("service_due")
        elif (
            int(form["uses_since_service"]) * 5
            >= int(form["service_interval_uses"]) * 4
        ):
            reasons.append("service_nearly_due")
        last = form.get("last_service_on") or form.get("acquired_on")
        if last and (today - parse_date(str(last))).days > 730:
            reasons.append("unserviced_over_two_years")
        if int(form["sessions"]) >= 5 and int(form["success_pct"] or 0) < 60:
            reasons.append("poor_release_record")
        if int(form["sessions"]) == 0 and form["status"] == "active":
            reasons.append("never_used")
        if reasons:
            attention.append({**form, "reasons": reasons})
    return attention


def forms_report(store: Store) -> dict[str, Any]:
    forms = [
        {
            "code": f["code"],
            "kind": f["kind"],
            "material": f["material"],
            "sessions": f["sessions"],
            "success_pct": f["success_pct"],
            "uses_since_service": f["uses_since_service"],
        }
        for f in list_forms(store)
    ]
    outcomes = store.all(
        "SELECT outcome, COUNT(*) AS sessions FROM form_sessions"
        " GROUP BY outcome ORDER BY sessions DESC, outcome"
    )
    warnings = [
        f"form {f['code']} releases cleanly only {f['success_pct']}%"
        f" of {f['sessions']} drapes; check its surface and shoulder"
        for f in forms
        if int(f["sessions"]) >= 5
        and f["success_pct"] is not None
        and int(f["success_pct"]) < 60
    ]
    return {"forms": forms, "outcomes": outcomes, "warnings": warnings}


def forms_summary(store: Store, *, on: str | date) -> dict[str, Any]:
    forms = list_forms(store)
    return {
        "forms": len(forms),
        "active": sum(1 for f in forms if f["status"] == "active"),
        "sessions": sum(int(f["sessions"]) for f in forms),
        "clean_sessions": sum(int(f["clean_sessions"]) for f in forms),
        "attention": [str(f["code"]) for f in forms_attention(store, on=on)],
    }
