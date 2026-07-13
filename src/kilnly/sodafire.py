"""Soda and salt vapour firing: charge, introduction, corrosion.

In a soda firing the glaze arrives through the atmosphere. Soda
ash, bicarbonate or salt introduced at temperature volatilises,
travels with the flame path and fluxes the surface of everything
it touches -- flashing where it kisses, orange-peel where it
settles, dry and grey where the vapour never reached. It is the
most kiln-dependent firing a studio runs: the same charge in a
different kiln, or introduced an hour earlier, is a different
result, and the vapour that glazes the ware also attacks the
kiln. Soda in an electric kiln eats the elements; soda anywhere
eats soft brick, shelves and thermocouples a little every firing.

The session record therefore starts with the kiln and refuses
electric ones outright. Wadding and ventilation are gates, not
suggestions: unwadded ware welds itself to the shelf with soda
glaze, and the fumes off a salt charge are hydrochloric acid's
close relatives. Introductions are logged one by one -- method,
grams, temperature, port -- because total charge against kiln
volume is the number that predicts whether the firing flashes or
drowns, and because spraying solution through a port at cone 10
is a different act from tossing burritos onto the floor.

Afterwards each piece's surface is recorded against the session
and the kiln is inspected for corrosion before it fires again,
so the studio can see what the vapour cost the kiln as clearly
as what it gave the ware.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Any

from . import kilns, members
from .errors import (
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .store import Store, lookup_code_or_id, update_row
from .values import (
    cone_rank,
    now_iso,
    parse_date,
    require_choice,
    require_code,
    require_range,
    require_text,
)

AGENTS = ("soda_ash", "sodium_bicarbonate", "salt", "soda_salt_mix")
SESSION_STATUSES = ("planned", "firing", "fired", "inspected", "cancelled")
METHODS = ("spray", "burrito", "boat", "cup", "toss")
SURFACES = (
    "flashing",
    "orange_peel",
    "glossy",
    "matte",
    "dry_grey",
    "runny",
    "blistered",
)
MIN_INTRO_TEMP_C = 1100
MAX_CHARGE_G_PER_LITRE_TENTHS = 30  # 3.0 g of agent per litre of chamber
_SESSION_COLUMNS = frozenset(
    {"status", "wadding_checked", "ventilation_checked", "fired_on", "inspected_on"}
)


def _introductions(store: Store, session_id: int) -> list[dict[str, Any]]:
    return store.all(
        "SELECT * FROM soda_introductions WHERE session_id = ?" " ORDER BY intro_no",
        (session_id,),
    )


def _introductions_by_session(
    store: Store, ids: list[int]
) -> dict[int, list[dict[str, Any]]]:
    """Introductions for many sessions in one query, grouped."""
    grouped: dict[int, list[dict[str, Any]]] = {key: [] for key in ids}
    if not ids:
        return grouped
    marks = ", ".join("?" for _ in ids)
    rows = store.all(
        "SELECT * FROM soda_introductions"  # noqa: S608
        f" WHERE session_id IN ({marks}) ORDER BY session_id, intro_no",
        tuple(ids),
    )
    for row in rows:
        grouped[int(row["session_id"])].append(row)
    return grouped


def _result_aggregates(store: Store, ids: list[int]) -> dict[int, dict[str, Any]]:
    """Result counts for many sessions in one GROUP BY query."""
    if not ids:
        return {}
    marks = ", ".join("?" for _ in ids)
    rows = store.all(
        "SELECT session_id, COUNT(*) AS results"  # noqa: S608
        f" FROM soda_results WHERE session_id IN ({marks})"
        " GROUP BY session_id",
        tuple(ids),
    )
    return {int(row["session_id"]): row for row in rows}


def _latest_inspections(store: Store, ids: list[int]) -> dict[int, dict[str, Any]]:
    """Latest inspection for many sessions in one query."""
    if not ids:
        return {}
    marks = ", ".join("?" for _ in ids)
    rows = store.all(
        "SELECT * FROM soda_inspections WHERE id IN ("  # noqa: S608
        " SELECT MAX(id) FROM soda_inspections"
        f" WHERE session_id IN ({marks}) GROUP BY session_id)",
        tuple(ids),
    )
    return {int(row["session_id"]): row for row in rows}


def _decorate(
    row: dict[str, Any],
    intros: list[dict[str, Any]],
    results: dict[str, Any] | None,
    inspection: dict[str, Any] | None,
) -> dict[str, Any]:
    introduced = sum(int(i["grams"]) for i in intros)
    capacity = int(row["capacity_litres"])
    return {
        **row,
        "introductions": len(intros),
        "introduced_grams": introduced,
        "charge_g_per_litre_tenths": (
            round(10 * introduced / capacity) if capacity else 0
        ),
        "planned_g_per_litre_tenths": (
            round(10 * int(row["planned_charge_grams"]) / capacity) if capacity else 0
        ),
        "first_intro_temp_c": intros[0]["temp_c"] if intros else None,
        "results": int((results or {}).get("results") or 0),
        "corrosion_rating": inspection["corrosion_rating"] if inspection else None,
    }


def _session_select() -> str:
    return (
        "SELECT s.*, k.code AS kiln_code, k.fuel AS kiln_fuel,"
        " k.capacity_litres FROM soda_sessions s"
        " JOIN kilns k ON k.id = s.kiln_id"
    )


def get_session(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "soda_sessions", ref)
    if row is None:
        raise NotFoundError(f"soda session not found: {ref}")
    full = store.one(f"{_session_select()} WHERE s.id = ?", (row["id"],))
    if full is None:  # pragma: no cover - join on existing kiln
        raise NotFoundError(f"soda session not found: {ref}")
    row_id = int(full["id"])
    return _decorate(
        full,
        _introductions_by_session(store, [row_id]).get(row_id, []),
        _result_aggregates(store, [row_id]).get(row_id),
        _latest_inspections(store, [row_id]).get(row_id),
    )


def list_sessions(
    store: Store, *, status: str = "", agent: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("s.status = ?")
        params.append(require_choice(status, SESSION_STATUSES, "session status"))
    if agent:
        clauses.append("s.agent = ?")
        params.append(require_choice(agent, AGENTS, "vapour agent"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"{_session_select()}{where} ORDER BY s.planned_on, s.code",  # noqa: S608
        tuple(params),
    )
    ids = [int(row["id"]) for row in rows]
    intros = _introductions_by_session(store, ids)
    results = _result_aggregates(store, ids)
    inspections = _latest_inspections(store, ids)
    return [
        _decorate(
            row,
            intros.get(int(row["id"]), []),
            results.get(int(row["id"])),
            inspections.get(int(row["id"])),
        )
        for row in rows
    ]


def add_session(
    store: Store,
    actor: str,
    *,
    code: str,
    kiln_ref: str | int,
    agent: str,
    target_cone: str,
    planned_charge_grams: int,
    planned_on: str | date,
    note: str = "",
) -> dict[str, Any]:
    """Plan a vapour firing in a specific kiln.

    Electric kilns are refused: soda vapour destroys element wire
    and the kiln with it. The planned charge is checked against
    chamber volume, because grams-per-litre is what separates a
    flashing firing from a kiln full of runny, blistered ware.
    """
    code = require_code(code, "soda session code")
    agent = require_choice(agent, AGENTS, "vapour agent")
    require_range(planned_charge_grams, 50, 100000, "planned charge grams")
    rank = cone_rank(target_cone)
    if rank < cone_rank("8"):
        raise ValidationError(
            f"target cone {target_cone} is too low for vapour firing;"
            " soda does not volatilise usefully below cone 8"
        )
    planned = parse_date(planned_on, "planned on")
    with store.write(
        actor, "sodafire.add_session", "soda_session", detail={"code": code}
    ):
        kiln = kilns.require_active(store, kiln_ref)
        if kiln["fuel"] == "electric":
            raise ValidationError(
                f"kiln {kiln['code']} is electric; soda vapour eats"
                " element wire -- vapour firing belongs in a gas or"
                " wood kiln the studio can afford to corrode"
            )
        if rank > int(kiln["max_cone_rank"]):
            raise ValidationError(
                f"target cone {target_cone} exceeds kiln {kiln['code']}"
                f" maximum cone {kiln['max_cone']}"
            )
        per_litre_tenths = round(
            10 * planned_charge_grams / int(kiln["capacity_litres"])
        )
        if per_litre_tenths > MAX_CHARGE_G_PER_LITRE_TENTHS:
            raise ValidationError(
                f"planned charge is {per_litre_tenths / 10:.1f} g per litre"
                f" of chamber; over {MAX_CHARGE_G_PER_LITRE_TENTHS / 10:.1f}"
                " drowns ware and strips the kiln lining"
            )
        try:
            cursor = store.conn.execute(
                "INSERT INTO soda_sessions (code, kiln_id, agent, target_cone,"
                " target_cone_rank, planned_charge_grams, status,"
                " wadding_checked, ventilation_checked, planned_on, note,"
                " created_at) VALUES (?, ?, ?, ?, ?, ?, 'planned', 0, 0, ?,"
                " ?, ?)",
                (
                    code,
                    kiln["id"],
                    agent,
                    target_cone.strip(),
                    rank,
                    planned_charge_grams,
                    planned.isoformat(),
                    note.strip(),
                    now_iso(),
                ),
            )
        except sqlite3.IntegrityError as exc:
            raise conflict_or_validation(
                exc, f"soda session code already exists: {code}"
            ) from exc
        session_id = int(cursor.lastrowid or 0)
    return get_session(store, session_id)


def check_gates(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    wadding: bool = False,
    ventilation: bool = False,
) -> dict[str, Any]:
    """Record the wadding and ventilation gates before firing."""
    if not wadding and not ventilation:
        raise ValidationError("name at least one gate to check: wadding or ventilation")
    with store.write(actor, "sodafire.gates", "soda_session"):
        session = get_session(store, ref)
        if session["status"] != "planned":
            raise TransitionError(
                f"soda session {session['code']} is {session['status']};"
                " gates are checked while it is still planned"
            )
        updates: dict[str, Any] = {}
        if wadding:
            updates["wadding_checked"] = 1
        if ventilation:
            updates["ventilation_checked"] = 1
        update_row(
            store, "soda_sessions", int(session["id"]), updates, _SESSION_COLUMNS
        )
    return get_session(store, ref)


def record_introduction(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    method: str,
    grams: int,
    temp_c: int,
    port: str = "",
    note: str = "",
) -> dict[str, Any]:
    """One introduction of agent into the hot kiln.

    Introductions below about 1100 C waste agent on the kiln
    floor; the running total may not exceed the planned charge
    by more than a fifth, because mid-firing enthusiasm is how
    shelves get glazed to the posts.
    """
    method = require_choice(method, METHODS, "introduction method")
    require_range(grams, 10, 50000, "introduction grams")
    require_range(temp_c, 800, 1500, "introduction temperature C")
    if temp_c < MIN_INTRO_TEMP_C:
        raise ValidationError(
            f"introducing at {temp_c} C wastes agent; below"
            f" {MIN_INTRO_TEMP_C} C soda sits on the floor instead of"
            " volatilising onto the ware"
        )
    if method == "spray" and not port.strip():
        raise ValidationError(
            "spraying needs a named port; which port the solution"
            " entered decides where the vapour travelled"
        )
    with store.write(actor, "sodafire.introduce", "soda_session"):
        session = get_session(store, ref)
        if session["status"] not in ("planned", "firing"):
            raise TransitionError(
                f"soda session {session['code']} is {session['status']};"
                " introductions happen during the firing"
            )
        if not session["wadding_checked"] or not session["ventilation_checked"]:
            raise TransitionError(
                f"session {session['code']} has unchecked gates;"
                " wadding and ventilation come before the first charge"
            )
        total = int(session["introduced_grams"]) + grams
        if total * 5 > int(session["planned_charge_grams"]) * 6:
            raise ValidationError(
                f"introducing {grams} g takes the charge to {total} g,"
                f" over a fifth beyond the planned"
                f" {session['planned_charge_grams']} g"
            )
        store.conn.execute(
            "INSERT INTO soda_introductions (session_id, intro_no, method,"
            " grams, temp_c, port, note, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                session["id"],
                int(session["introductions"]) + 1,
                method,
                grams,
                temp_c,
                port.strip(),
                note.strip(),
                now_iso(),
            ),
        )
        update_row(
            store,
            "soda_sessions",
            int(session["id"]),
            {"status": "firing"},
            _SESSION_COLUMNS,
        )
    return get_session(store, ref)


def list_introductions(store: Store, ref: str | int) -> list[dict[str, Any]]:
    session = get_session(store, ref)
    return [
        {**row, "session_code": session["code"]}
        for row in _introductions(store, int(session["id"]))
    ]


def finish_firing(
    store: Store, actor: str, ref: str | int, *, on: str | date
) -> dict[str, Any]:
    fired_on = parse_date(on, "fired on")
    with store.write(actor, "sodafire.finish", "soda_session"):
        session = get_session(store, ref)
        if session["status"] != "firing":
            raise TransitionError(
                f"soda session {session['code']} is {session['status']};"
                " only a firing session can be finished"
            )
        if int(session["introduced_grams"]) * 2 < int(session["planned_charge_grams"]):
            raise ValidationError(
                f"only {session['introduced_grams']} g of the planned"
                f" {session['planned_charge_grams']} g was introduced;"
                " that is an abandoned charge, not a finished firing --"
                " record what actually went in first"
            )
        update_row(
            store,
            "soda_sessions",
            int(session["id"]),
            {"status": "fired", "fired_on": fired_on.isoformat()},
            _SESSION_COLUMNS,
        )
    return get_session(store, ref)


def record_result(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    piece_label: str,
    surface: str,
    member_ref: str | int | None = None,
    position: str = "",
    note: str = "",
) -> dict[str, Any]:
    """The surface one piece came out with, and where it sat."""
    surface = require_choice(surface, SURFACES, "surface result")
    piece_label = require_text(piece_label, "piece label")
    with store.write(actor, "sodafire.result", "soda_session"):
        session = get_session(store, ref)
        if session["status"] not in ("fired", "inspected"):
            raise TransitionError(
                f"soda session {session['code']} is {session['status']};"
                " surfaces are recorded after the firing"
            )
        member_id = None
        if member_ref is not None:
            member_id = members.require_active(store, member_ref)["id"]
        cursor = store.conn.execute(
            "INSERT INTO soda_results (session_id, member_id, piece_label,"
            " surface, position, note, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                session["id"],
                member_id,
                piece_label,
                surface,
                position.strip(),
                note.strip(),
                now_iso(),
            ),
        )
        result_id = int(cursor.lastrowid or 0)
    row = store.one(
        "SELECT r.*, s.code AS session_code, s.agent FROM soda_results r"
        " JOIN soda_sessions s ON s.id = r.session_id WHERE r.id = ?",
        (result_id,),
    )
    if row is None:  # pragma: no cover - row was just written
        raise NotFoundError("soda result vanished")
    return row


def list_results(store: Store, ref: str | int) -> list[dict[str, Any]]:
    session = get_session(store, ref)
    return store.all(
        "SELECT r.*, s.code AS session_code, s.agent FROM soda_results r"
        " JOIN soda_sessions s ON s.id = r.session_id"
        " WHERE r.session_id = ? ORDER BY r.surface, r.piece_label",
        (session["id"],),
    )


def inspect_kiln(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    corrosion_rating: int,
    wash_applied: bool = False,
    on: str | date,
    note: str = "",
) -> dict[str, Any]:
    """Post-firing kiln inspection: what the vapour cost the kiln.

    A corrosion rating of 4 or 5 without a protective wash
    recorded is refused as a completed inspection: noting severe
    attack and doing nothing is how a kiln dies one firing at a
    time while the paperwork stays tidy.
    """
    require_range(corrosion_rating, 0, 5, "corrosion rating")
    inspected_on = parse_date(on, "inspected on")
    with store.write(actor, "sodafire.inspect", "soda_session"):
        session = get_session(store, ref)
        if session["status"] != "fired":
            raise TransitionError(
                f"soda session {session['code']} is {session['status']};"
                " inspection follows a finished firing"
            )
        if corrosion_rating >= 4 and not wash_applied:
            raise ValidationError(
                f"corrosion rating {corrosion_rating}/5 with no protective"
                " wash applied; wash the chamber before signing this off"
            )
        store.conn.execute(
            "INSERT INTO soda_inspections (session_id, corrosion_rating,"
            " wash_applied, inspected_on, note, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (
                session["id"],
                corrosion_rating,
                1 if wash_applied else 0,
                inspected_on.isoformat(),
                note.strip(),
                now_iso(),
            ),
        )
        update_row(
            store,
            "soda_sessions",
            int(session["id"]),
            {"status": "inspected", "inspected_on": inspected_on.isoformat()},
            _SESSION_COLUMNS,
        )
    return get_session(store, ref)


def cancel_session(store: Store, actor: str, ref: str | int) -> dict[str, Any]:
    with store.write(actor, "sodafire.cancel", "soda_session"):
        session = get_session(store, ref)
        if session["status"] != "planned":
            raise TransitionError(
                f"soda session {session['code']} is {session['status']};"
                " only a planned session can be cancelled"
            )
        update_row(
            store,
            "soda_sessions",
            int(session["id"]),
            {"status": "cancelled"},
            _SESSION_COLUMNS,
        )
    return get_session(store, ref)


def sodafire_attention(store: Store, *, on: str | date) -> list[dict[str, Any]]:
    today = parse_date(on, "attention on")
    attention = []
    for session in list_sessions(store):
        if session["status"] in ("inspected", "cancelled"):
            continue
        reasons = []
        if session["status"] == "planned":
            if not session["wadding_checked"]:
                reasons.append("wadding_unchecked")
            if not session["ventilation_checked"]:
                reasons.append("ventilation_unchecked")
            if parse_date(str(session["planned_on"])) < today:
                reasons.append("planned_date_passed")
        if session["status"] == "firing":
            reasons.append("firing_in_progress")
        if session["status"] == "fired":
            reasons.append("awaiting_kiln_inspection")
            if int(session["results"]) == 0:
                reasons.append("no_surfaces_recorded")
        if reasons:
            attention.append({**session, "reasons": reasons})
    return attention


def sodafire_report(store: Store) -> dict[str, Any]:
    rows = store.all(
        "SELECT agent, COUNT(*) AS sessions,"
        " COALESCE(SUM(planned_charge_grams), 0) AS planned_grams"
        " FROM soda_sessions GROUP BY agent ORDER BY agent"
    )
    surfaces = store.all(
        "SELECT surface, COUNT(*) AS pieces FROM soda_results"
        " GROUP BY surface ORDER BY pieces DESC, surface"
    )
    corrosion = store.all(
        "SELECT k.code AS kiln_code, COUNT(*) AS inspections,"
        " ROUND(AVG(i.corrosion_rating), 1) AS avg_corrosion,"
        " MAX(i.corrosion_rating) AS worst_corrosion"
        " FROM soda_inspections i"
        " JOIN soda_sessions s ON s.id = i.session_id"
        " JOIN kilns k ON k.id = s.kiln_id"
        " GROUP BY k.code ORDER BY worst_corrosion DESC, k.code"
    )
    warnings = [
        f"kiln {c['kiln_code']} averages corrosion {c['avg_corrosion']}/5"
        " across vapour firings; budget for relining or rest it"
        for c in corrosion
        if float(c["avg_corrosion"] or 0) >= 3
    ]
    return {
        "agents": rows,
        "surfaces": surfaces,
        "corrosion": corrosion,
        "warnings": warnings,
    }


def sodafire_summary(store: Store, *, on: str | date) -> dict[str, Any]:
    sessions = list_sessions(store)
    return {
        "sessions": len(sessions),
        "planned": sum(1 for s in sessions if s["status"] == "planned"),
        "fired": sum(1 for s in sessions if s["status"] in ("fired", "inspected")),
        "introduced_grams": sum(int(s["introduced_grams"]) for s in sessions),
        "attention": [str(s["code"]) for s in sodafire_attention(store, on=on)],
    }
