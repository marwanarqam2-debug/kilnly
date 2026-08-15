"""Surface decoration: techniques bound to the ware's lifecycle stage.

Decoration is where a pot stops being a shape and starts being
somebody's work, and every technique has a stage where it is
physically possible and stages where it is a ruined pot:

- Slip trailing, sgraffito, mishima and stamping cut or press into
  leather-hard clay: thrown, trimmed or drying ware only. Once the
  piece is bisque-fired the surface will not take a line.
- Underglaze painting works on trimmed, drying or bisque ware, but
  not on a freshly thrown pot still weeping water, and not over a
  glaze coat.
- Wax resist belongs on bisque, before the glaze dip it protects
  against.
- Decals and lustres are overglaze work: glaze-fired or finished
  ware only, and they need a third, cool firing -- the refire cone
  is recorded and refused above cone 018, where the metallic film
  burns away. On food ware they additionally need materials
  declared food-safe, because traditional lustres carry lead.

A session binds a decorator to one piece under one technique, with
a named design so repeats across a set can be counted. One open
session per piece: two decorators cannot work the same surface at
once. The stage rule is checked when the session is planned and
again when it starts, because ware moves on while plans wait.

Steps are the actual work -- a slip line, a carved pass, a decal
placed -- each with its kind (only the kinds its technique uses),
colour where pigment is involved, coats, and minutes. Coats are
capped per technique: a fourth coat of underglaze is mud, not
colour. Completing needs at least one step and real minutes; the
session prices its labour at the decorator's rate plus materials,
which is what the decoration adds to the piece's value.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Any

from . import members, pieces
from .errors import (
    ConflictError,
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .store import Store, grouped_rows, lookup_code_or_id, rows_by_id
from .values import (
    cone_rank,
    now_iso,
    parse_date,
    require_choice,
    require_code,
    require_range,
)

TECHNIQUES = (
    "slip_trailing",
    "sgraffito",
    "mishima",
    "stamping",
    "underglaze",
    "wax_resist",
    "decal",
    "lustre",
)
TECHNIQUE_STAGES: dict[str, tuple[str, ...]] = {
    "slip_trailing": ("thrown", "trimmed", "drying"),
    "sgraffito": ("thrown", "trimmed", "drying"),
    "mishima": ("thrown", "trimmed", "drying"),
    "stamping": ("thrown", "trimmed", "drying"),
    "underglaze": ("trimmed", "drying", "bisque_fired"),
    "wax_resist": ("bisque_fired",),
    "decal": ("glaze_fired", "finished"),
    "lustre": ("glaze_fired", "finished"),
}
TECHNIQUE_STEPS: dict[str, tuple[str, ...]] = {
    "slip_trailing": ("slip_line", "slip_fill", "feathering"),
    "sgraffito": ("carve", "scrape", "detail"),
    "mishima": ("incise", "inlay", "scrape_back"),
    "stamping": ("stamp", "texture", "sprig"),
    "underglaze": ("wash", "paint", "line", "sponge"),
    "wax_resist": ("wax_paint", "wax_dip", "cleanup"),
    "decal": ("place", "squeegee", "trim_edge"),
    "lustre": ("brush", "second_coat", "cleanup"),
}
PIGMENT_STEPS = ("slip_line", "slip_fill", "wash", "paint", "line", "brush")
COAT_CAPS = {
    "slip_trailing": 3,
    "sgraffito": 1,
    "mishima": 2,
    "stamping": 1,
    "underglaze": 3,
    "wax_resist": 2,
    "decal": 1,
    "lustre": 2,
}
OVERGLAZE = ("decal", "lustre")
MAX_REFIRE_CONE = "018"
SESSION_STATUSES = ("planned", "in_progress", "completed", "abandoned")
OPEN_STATUSES = ("planned", "in_progress")


def _check_stage(technique: str, piece: dict[str, Any]) -> None:
    allowed = TECHNIQUE_STAGES[technique]
    if piece["status"] not in allowed:
        raise ValidationError(
            f"{technique} needs ware that is {'/'.join(allowed)};"
            f" piece {piece['code']} is {piece['status']}"
        )


def _decorate_session(
    row: dict[str, Any],
    piece: dict[str, Any],
    decorator_code: Any,
    steps: list[dict[str, Any]],
) -> dict[str, Any]:
    minutes = sum(int(s["minutes"]) for s in steps)
    labour = minutes * int(row["rate_cents_per_hour"]) // 60
    return {
        **row,
        "piece_code": piece["code"],
        "piece_status": piece["status"],
        "decorator_code": decorator_code,
        "steps": steps,
        "step_count": len(steps),
        "total_coats": sum(int(s["coats"]) for s in steps),
        "total_minutes": minutes,
        "labour_value_cents": labour,
        "value_added_cents": labour + int(row["materials_cost_cents"]),
    }


def _decorate_sessions(
    store: Store, rows: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Decorate many sessions with batch lookups, not one round-trip each."""
    piece_rows = rows_by_id(store, "pieces", [int(row["piece_id"]) for row in rows])
    decorator_rows = rows_by_id(
        store, "members", [int(row["decorator_id"]) for row in rows]
    )
    grouped = grouped_rows(
        store,
        "decoration_steps",
        "session_id",
        [int(row["id"]) for row in rows],
        frozenset({"session_id"}),
    )
    return [
        _decorate_session(
            row,
            piece_rows[int(row["piece_id"])],
            decorator_rows[int(row["decorator_id"])]["code"],
            sorted(grouped[int(row["id"])], key=lambda s: int(s["seq"])),
        )
        for row in rows
    ]


def get_session(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "decoration_sessions", ref)
    if row is None:
        raise NotFoundError(f"decoration session not found: {ref}")
    return _decorate_sessions(store, [row])[0]


def add_session(
    store: Store,
    actor: str,
    *,
    code: str,
    piece_ref: str | int,
    decorator_ref: str | int,
    technique: str,
    design_name: str = "",
    planned_on: str | date,
    rate_cents_per_hour: int = 0,
    materials_cost_cents: int = 0,
    food_safe_materials: bool = False,
    refire_cone: str = "",
) -> dict[str, Any]:
    code = require_code(code, "session code")
    technique = require_choice(technique, TECHNIQUES, "technique")
    planned = parse_date(planned_on, "planned date")
    if rate_cents_per_hour < 0 or materials_cost_cents < 0:
        raise ValidationError("rate and materials cost must not be negative")
    if technique in OVERGLAZE:
        if not refire_cone.strip():
            raise ValidationError(
                f"{technique} is overglaze work and needs its refire cone"
            )
        if cone_rank(refire_cone) > cone_rank(MAX_REFIRE_CONE):
            raise ValidationError(
                f"refire cone {refire_cone} is hotter than {MAX_REFIRE_CONE};"
                " the overglaze film would burn away"
            )
    elif refire_cone.strip():
        raise ValidationError(f"{technique} needs no refire cone")
    try:
        with store.write(
            actor,
            "decoration.session_add",
            "decoration_session",
            detail={"code": code},
        ):
            piece = pieces.get_piece(store, piece_ref)
            decorator = members.require_active(store, decorator_ref)
            _check_stage(technique, piece)
            if (
                technique in OVERGLAZE
                and piece["food_ware"]
                and not food_safe_materials
            ):
                raise ValidationError(
                    f"piece {piece['code']} is food ware; {technique}"
                    " needs materials declared food-safe"
                )
            open_row = store.one(
                "SELECT code FROM decoration_sessions WHERE piece_id = ?"
                " AND status IN ('planned', 'in_progress')",
                (piece["id"],),
            )
            if open_row is not None:
                raise ConflictError(
                    f"piece {piece['code']} already has open decoration"
                    f" session {open_row['code']}"
                )
            cursor = store.conn.execute(
                "INSERT INTO decoration_sessions (code, piece_id,"
                " decorator_id, technique, design_name, status,"
                " planned_on, rate_cents_per_hour, materials_cost_cents,"
                " food_safe_materials, refire_cone, created_at)"
                " VALUES (?, ?, ?, ?, ?, 'planned', ?, ?, ?, ?, ?, ?)",
                (
                    code,
                    piece["id"],
                    decorator["id"],
                    technique,
                    design_name.strip(),
                    planned.isoformat(),
                    rate_cents_per_hour,
                    materials_cost_cents,
                    1 if food_safe_materials else 0,
                    refire_cone.strip() or None,
                    now_iso(),
                ),
            )
            session_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"session code already exists: {code}"
        ) from exc
    return get_session(store, session_id)


def list_sessions(
    store: Store,
    *,
    piece_ref: str = "",
    decorator_ref: str = "",
    technique: str = "",
    status: str = "",
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if piece_ref:
        clauses.append("piece_id = ?")
        params.append(pieces.get_piece(store, piece_ref)["id"])
    if decorator_ref:
        clauses.append("decorator_id = ?")
        params.append(members.get_member(store, decorator_ref)["id"])
    if technique:
        clauses.append("technique = ?")
        params.append(require_choice(technique, TECHNIQUES, "technique"))
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, SESSION_STATUSES, "session status"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM decoration_sessions{where}"  # noqa: S608
        " ORDER BY planned_on, code",
        tuple(params),
    )
    return _decorate_sessions(store, rows)


def _require_status(
    session: dict[str, Any], allowed: tuple[str, ...], action: str
) -> None:
    if session["status"] not in allowed:
        raise TransitionError(
            f"session {session['code']} is {session['status']};"
            f" cannot {action} it now"
        )


def start_session(
    store: Store, actor: str, ref: str | int, *, on: str | date
) -> dict[str, Any]:
    when = parse_date(on, "start date")
    with store.write(actor, "decoration.start", "decoration_session"):
        session = get_session(store, ref)
        _require_status(session, ("planned",), "start")
        piece = pieces.get_piece(store, int(session["piece_id"]))
        _check_stage(str(session["technique"]), piece)
        store.conn.execute(
            "UPDATE decoration_sessions SET status = 'in_progress',"
            " started_on = ? WHERE id = ?",
            (when.isoformat(), session["id"]),
        )
    return get_session(store, ref)


def add_step(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    kind: str,
    on: str | date,
    colour: str = "",
    coats: int = 1,
    minutes: int = 0,
    note: str = "",
) -> dict[str, Any]:
    when = parse_date(on, "step date")
    require_range(coats, 1, 10, "coats")
    require_range(minutes, 0, 100000, "minutes")
    with store.write(actor, "decoration.step", "decoration_session"):
        session = get_session(store, ref)
        _require_status(session, ("in_progress",), "add steps to")
        technique = str(session["technique"])
        kind = require_choice(kind, TECHNIQUE_STEPS[technique], "step kind")
        if kind in PIGMENT_STEPS and not colour.strip():
            raise ValidationError(f"a {kind} step needs its colour recorded")
        cap = COAT_CAPS[technique]
        if int(session["total_coats"]) + coats > cap:
            raise ValidationError(
                f"{technique} takes at most {cap} coats in total;"
                f" session {session['code']} already has"
                f" {session['total_coats']}"
            )
        if session["started_on"] and when < parse_date(str(session["started_on"])):
            raise ValidationError("a step cannot predate the session start")
        seq = int(session["step_count"]) + 1
        cursor = store.conn.execute(
            "INSERT INTO decoration_steps (session_id, seq, kind, colour,"
            " coats, minutes, on_date, note, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                session["id"],
                seq,
                kind,
                colour.strip(),
                coats,
                minutes,
                when.isoformat(),
                note.strip(),
                now_iso(),
            ),
        )
        step_id = int(cursor.lastrowid or 0)
    row = store.one("SELECT * FROM decoration_steps WHERE id = ?", (step_id,))
    if row is None:
        raise NotFoundError("step vanished")
    return {**row, "session_code": session["code"]}


def complete_session(
    store: Store, actor: str, ref: str | int, *, on: str | date
) -> dict[str, Any]:
    when = parse_date(on, "completion date")
    with store.write(actor, "decoration.complete", "decoration_session"):
        session = get_session(store, ref)
        _require_status(session, ("in_progress",), "complete")
        if int(session["step_count"]) == 0:
            raise ValidationError("a session with no steps decorates nothing")
        if int(session["total_minutes"]) == 0:
            raise ValidationError(
                "record the minutes worked before completing;"
                " decoration time is the value"
            )
        store.conn.execute(
            "UPDATE decoration_sessions SET status = 'completed',"
            " completed_on = ? WHERE id = ?",
            (when.isoformat(), session["id"]),
        )
    return get_session(store, ref)


def abandon_session(
    store: Store, actor: str, ref: str | int, *, on: str | date, reason: str = ""
) -> dict[str, Any]:
    when = parse_date(on, "abandon date")
    with store.write(actor, "decoration.abandon", "decoration_session"):
        session = get_session(store, ref)
        _require_status(session, OPEN_STATUSES, "abandon")
        if session["status"] == "in_progress" and not reason.strip():
            raise ValidationError(
                "abandoning started decoration needs a reason;"
                " the surface is already changed"
            )
        store.conn.execute(
            "UPDATE decoration_sessions SET status = 'abandoned',"
            " completed_on = ?, abandon_reason = ? WHERE id = ?",
            (when.isoformat(), reason.strip(), session["id"]),
        )
    return get_session(store, ref)


def piece_history(store: Store, piece_ref: str | int) -> dict[str, Any]:
    piece = pieces.get_piece(store, piece_ref)
    sessions = list_sessions(store, piece_ref=str(piece["code"]))
    return {
        "piece_code": piece["code"],
        "piece_status": piece["status"],
        "sessions": sessions,
        "total_minutes": sum(int(s["total_minutes"]) for s in sessions),
        "value_added_cents": sum(
            int(s["value_added_cents"]) for s in sessions if s["status"] == "completed"
        ),
        "techniques": sorted({str(s["technique"]) for s in sessions}),
    }


def decorator_workload(store: Store) -> list[dict[str, Any]]:
    workload: dict[str, dict[str, Any]] = {}
    for session in list_sessions(store):
        entry = workload.setdefault(
            str(session["decorator_code"]),
            {
                "decorator_code": session["decorator_code"],
                "open_sessions": 0,
                "completed_sessions": 0,
                "total_minutes": 0,
                "value_added_cents": 0,
            },
        )
        if session["status"] in OPEN_STATUSES:
            entry["open_sessions"] += 1
        if session["status"] == "completed":
            entry["completed_sessions"] += 1
            entry["value_added_cents"] += int(session["value_added_cents"])
        entry["total_minutes"] += int(session["total_minutes"])
    return [workload[key] for key in sorted(workload)]


def decoration_summary(store: Store, *, on: str | date | None = None) -> dict[str, Any]:
    when = parse_date(on, "report date") if on else date.today()
    sessions = list_sessions(store)
    by_status: dict[str, int] = {}
    by_technique: dict[str, int] = {}
    designs: dict[str, int] = {}
    for session in sessions:
        by_status[str(session["status"])] = by_status.get(str(session["status"]), 0) + 1
        by_technique[str(session["technique"])] = (
            by_technique.get(str(session["technique"]), 0) + 1
        )
        if session["design_name"]:
            designs[str(session["design_name"])] = (
                designs.get(str(session["design_name"]), 0) + 1
            )
    overdue = [
        str(s["code"])
        for s in sessions
        if s["status"] == "planned" and parse_date(str(s["planned_on"])) < when
    ]
    return {
        "sessions": len(sessions),
        "by_status": by_status,
        "by_technique": by_technique,
        "overdue_planned": overdue,
        "repeated_designs": {
            name: count for name, count in sorted(designs.items()) if count > 1
        },
        "completed_value_cents": sum(
            int(s["value_added_cents"]) for s in sessions if s["status"] == "completed"
        ),
        "total_minutes": sum(int(s["total_minutes"]) for s in sessions),
    }
