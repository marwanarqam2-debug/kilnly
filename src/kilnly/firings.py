"""Firing logs: what actually happened inside the kiln.

A firing runs one ready load in its kiln. The load's schedule says
what was intended; the firing records what occurred: start and
finish dates, the observed peak temperature, and the witness cone
that actually bent. Witness cones are the ground truth of heat-work
— a thermocouple can drift, a cone cannot lie — so completion
compares the witness cone against the schedule target and reports
under-fired, on-target or over-fired by cone-rank difference.

Lifecycle: firing -> cooling -> completed, or firing/cooling ->
failed (element burnout, power cut) or aborted (operator stopped
it). Only a completed firing advances the ware: bisque loads move
drying pieces to bisque-fired, glaze loads move glazed pieces to
glaze-fired, luster loads finish glaze-fired pieces, and raku moves
bisque-fired or glazed pieces to glaze-fired. A failed or aborted
firing returns its load to ready so the ware can be re-fired, and
the failed attempt stays in the log — kiln history with the failures
edited out is how the same element burns out twice.

Faults (overfire, underfire, bloating, crawling, cracking,
pinholing, dunting, blistering) are recorded against the firing and,
when known, the specific piece. A fault marked ruined breaks the
piece through its normal lifecycle, so a ruined pot cannot later be
sold by accident. One kiln runs one firing at a time: starting a
second firing in a kiln that is already firing or cooling is
refused, as is firing in a kiln that has gone into maintenance
since the load was readied.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Any

from . import (
    certifications,
    elements,
    furniture,
    kilns,
    loads,
    members,
    pieces,
    safety,
    schedules,
)
from .errors import (
    ConflictError,
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .store import Store, lookup_code_or_id
from .values import (
    cone_rank,
    now_iso,
    parse_date,
    require_choice,
    require_code,
)

STATUSES = ("firing", "cooling", "completed", "failed", "aborted")
ACTIVE_STATUSES = ("firing", "cooling")
FAULT_KINDS = (
    "overfire",
    "underfire",
    "bloating",
    "crawling",
    "cracking",
    "pinholing",
    "dunting",
    "blistering",
    "other",
)
SEVERITIES = ("minor", "major", "ruined")
# Piece action applied to every load item when a firing completes,
# keyed by schedule kind and the piece's current status.
COMPLETION_ACTIONS: dict[str, dict[str, str]] = {
    "bisque": {"drying": "bisque"},
    "glaze": {"glazed": "glaze-fire"},
    "crystalline": {"glazed": "glaze-fire"},
    "luster": {"glaze_fired": "finish"},
    "raku": {"bisque_fired": "glaze-fire", "glazed": "glaze-fire"},
    "other": {
        "drying": "bisque",
        "glazed": "glaze-fire",
        "glaze_fired": "finish",
    },
}


def witness_assessment(target_cone: str, witness_cone: str | None) -> dict[str, Any]:
    """Compare the cone that bent against the cone that was aimed at."""
    if not witness_cone:
        return {"verdict": "unrecorded", "cone_difference": None}
    difference = cone_rank(witness_cone) - cone_rank(target_cone)
    if difference <= -2:
        verdict = "underfired"
    elif difference >= 2:
        verdict = "overfired"
    elif difference == 0:
        verdict = "on_target"
    else:
        verdict = "within_one_cone"
    return {"verdict": verdict, "cone_difference": difference}


def start_firing(
    store: Store,
    actor: str,
    *,
    code: str,
    load_ref: str | int,
    operator: str = "",
    operator_member: str = "",
    supervisor_member: str = "",
    started_on: str | date | None = None,
) -> dict[str, Any]:
    code = require_code(code, "firing code")
    started = parse_date(started_on, "start date") if started_on else date.today()
    try:
        with store.write(actor, "firing.start", "firing", detail={"code": code}):
            load = loads.get_load(store, load_ref)
            if load["status"] != "ready":
                raise TransitionError(
                    f"load {load['code']} is {load['status']}; only a"
                    " ready load can be fired"
                )
            kiln = kilns.require_active(store, int(load["kiln_id"]))
            schedule = schedules.get_schedule(store, int(load["schedule_id"]))
            # A named member operator must hold a live certificate
            # for this kiln's fuel and the schedule's target cone;
            # a trainee needs a supervising instructor. A free-text
            # operator that matches a member code is checked too.
            member_ref = operator_member.strip()
            if not member_ref and operator.strip():
                row = store.one(
                    "SELECT code FROM members WHERE code = ?",
                    (operator.strip(),),
                )
                if row is not None:
                    member_ref = str(row["code"])
            if member_ref:
                certifications.require_operator(
                    store,
                    member_ref,
                    fuel=str(kiln["fuel"]),
                    target_cone=str(schedule["target_cone"]),
                    on=started,
                    supervisor_ref=supervisor_member.strip(),
                )
                operator = members.get_member(store, member_ref)["code"]
            safety.require_ventilation_clearance(store, on=started)
            elements.require_kiln_elements_ok(store, int(kiln["id"]))
            busy = store.one(
                "SELECT code FROM firings WHERE kiln_id = ?"
                " AND status IN ('firing', 'cooling')",
                (kiln["id"],),
            )
            if busy is not None:
                raise ConflictError(
                    f"kiln {kiln['code']} is already running firing"
                    f" {busy['code']}; one firing at a time"
                )
            cursor = store.conn.execute(
                "INSERT INTO firings (code, load_id, kiln_id, schedule_id,"
                " status, operator, started_on, created_at)"
                " VALUES (?, ?, ?, ?, 'firing', ?, ?, ?)",
                (
                    code,
                    load["id"],
                    kiln["id"],
                    load["schedule_id"],
                    operator.strip(),
                    started.isoformat(),
                    now_iso(),
                ),
            )
            firing_id = int(cursor.lastrowid or 0)
            store.conn.execute(
                "UPDATE loads SET status = 'firing' WHERE id = ?", (load["id"],)
            )
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"firing code already exists: {code}"
        ) from exc
    return get_firing(store, firing_id)


def get_firing(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "firings", ref)
    if row is None:
        raise NotFoundError(f"firing not found: {ref}")
    load = loads.get_load(store, int(row["load_id"]))
    schedule = schedules.get_schedule(store, int(row["schedule_id"]))
    faults = store.all(
        "SELECT f.*, p.code AS piece_code FROM firing_faults f"
        " LEFT JOIN pieces p ON p.id = f.piece_id"
        " WHERE f.firing_id = ? ORDER BY f.id",
        (row["id"],),
    )
    return {
        **row,
        "load_code": load["code"],
        "kiln_code": load["kiln_code"],
        "schedule_code": schedule["code"],
        "schedule_kind": schedule["kind"],
        "target_cone": schedule["target_cone"],
        "piece_count": load["piece_count"],
        "faults": faults,
        "witness": witness_assessment(
            str(schedule["target_cone"]), row["witness_cone"]
        ),
    }


def list_firings(
    store: Store, *, status: str = "", kiln_ref: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, STATUSES, "firing status"))
    if kiln_ref:
        clauses.append("kiln_id = ?")
        params.append(kilns.get_kiln(store, kiln_ref)["id"])
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT id FROM firings{where} ORDER BY started_on, id",  # noqa: S608
        tuple(params),
    )
    return [get_firing(store, int(row["id"])) for row in rows]


def _require_active_firing(firing: dict[str, Any], action: str) -> None:
    if firing["status"] not in ACTIVE_STATUSES:
        raise TransitionError(f"cannot {action} a {firing['status']} firing")


def begin_cooling(store: Store, actor: str, ref: str | int) -> dict[str, Any]:
    with store.write(actor, "firing.cooling", "firing"):
        firing = get_firing(store, ref)
        if firing["status"] != "firing":
            raise TransitionError(
                f"only a firing kiln can begin cooling, not {firing['status']}"
            )
        store.conn.execute(
            "UPDATE firings SET status = 'cooling' WHERE id = ?", (firing["id"],)
        )
    return get_firing(store, firing["id"])


def complete_firing(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    witness_cone: str = "",
    peak_c: int | None = None,
    finished_on: str | date | None = None,
    notes: str = "",
) -> dict[str, Any]:
    """Finish a firing and advance every piece in its load.

    The witness cone is required: a firing with no cone evidence is
    a guess about heat-work, and the studio does not advance ware on
    a guess. Pieces whose stage does not match the schedule kind
    (possible in mixed raku/other loads) are left as they are and
    reported in ``advanced``/``skipped`` counts on the result.
    """
    if not witness_cone.strip():
        raise ValidationError(
            "completing a firing needs the witness cone that bent" " (--witness-cone)"
        )
    cone_rank(witness_cone)
    if peak_c is not None and not 0 <= peak_c <= 1600:
        raise ValidationError("peak temperature must be 0-1600C")
    finished = parse_date(finished_on, "finish date") if finished_on else date.today()
    with store.write(actor, "firing.complete", "firing"):
        firing = get_firing(store, ref)
        _require_active_firing(firing, "complete")
        if finished < parse_date(str(firing["started_on"])):
            raise ValidationError("finish date is before the start date")
        load = loads.get_load(store, int(firing["load_id"]))
        actions = COMPLETION_ACTIONS.get(str(firing["schedule_kind"]), {})
        advanced = 0
        skipped = 0
        for item in load["items"]:
            piece = pieces.get_piece(store, int(item["piece_id"]))
            action = actions.get(str(piece["status"]))
            if action is None:
                skipped += 1
                continue
            pieces.advance(
                store,
                actor,
                int(piece["id"]),
                action,
                on=finished,
                note=f"firing {firing['code']}",
            )
            advanced += 1
        store.conn.execute(
            "UPDATE firings SET status = 'completed', finished_on = ?,"
            " witness_cone = ?, peak_c = ?, notes = ? WHERE id = ?",
            (
                finished.isoformat(),
                witness_cone.strip(),
                peak_c,
                notes.strip(),
                firing["id"],
            ),
        )
        store.conn.execute(
            "UPDATE loads SET status = 'fired' WHERE id = ?", (load["id"],)
        )
        furniture.record_load_fired(store, int(load["id"]), on=finished)
    result = get_firing(store, firing["id"])
    result["advanced"] = advanced
    result["skipped"] = skipped
    return result


def end_firing_early(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    outcome: str,
    finished_on: str | date | None = None,
    notes: str = "",
) -> dict[str, Any]:
    """Fail or abort a firing; its load returns to ready for re-firing."""
    outcome = require_choice(outcome, ("failed", "aborted"), "firing outcome")
    finished = parse_date(finished_on, "finish date") if finished_on else date.today()
    with store.write(actor, f"firing.{outcome}", "firing"):
        firing = get_firing(store, ref)
        _require_active_firing(firing, outcome)
        if finished < parse_date(str(firing["started_on"])):
            raise ValidationError("finish date is before the start date")
        store.conn.execute(
            "UPDATE firings SET status = ?, finished_on = ?, notes = ?" " WHERE id = ?",
            (outcome, finished.isoformat(), notes.strip(), firing["id"]),
        )
        store.conn.execute(
            "UPDATE loads SET status = 'ready' WHERE id = ?", (firing["load_id"],)
        )
    return get_firing(store, firing["id"])


def add_fault(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    kind: str,
    severity: str = "minor",
    piece_ref: str | int | None = None,
    note: str = "",
    on: str | date | None = None,
) -> dict[str, Any]:
    kind = require_choice(kind, FAULT_KINDS, "fault kind")
    severity = require_choice(severity, SEVERITIES, "fault severity")
    when = parse_date(on, "fault date") if on else date.today()
    with store.write(actor, "firing.add_fault", "firing"):
        firing = get_firing(store, ref)
        if firing["status"] == "firing":
            raise TransitionError(
                "faults are recorded once the kiln is cooling or done;"
                " nobody inspects ware at peak temperature"
            )
        piece_id = None
        piece = None
        if piece_ref is not None and str(piece_ref) != "":
            piece = pieces.get_piece(store, piece_ref)
            load = loads.get_load(store, int(firing["load_id"]))
            if int(piece["id"]) not in {int(i["piece_id"]) for i in load["items"]}:
                raise ValidationError(
                    f"piece {piece['code']} was not in load {load['code']}"
                )
            piece_id = int(piece["id"])
        store.conn.execute(
            "INSERT INTO firing_faults (firing_id, piece_id, kind,"
            " severity, note, recorded_on, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                firing["id"],
                piece_id,
                kind,
                severity,
                note.strip(),
                when.isoformat(),
                now_iso(),
            ),
        )
        if severity == "ruined" and piece is not None:
            if piece["status"] not in pieces.TERMINAL:
                pieces.advance(
                    store,
                    actor,
                    int(piece["id"]),
                    "break",
                    on=when,
                    note=f"ruined in firing {firing['code']}: {kind}",
                )
    return get_firing(store, firing["id"])


def kiln_stats(store: Store, kiln_ref: str | int) -> dict[str, Any]:
    """Firing history summary for one kiln: outcomes and fault rate."""
    kiln = kilns.get_kiln(store, kiln_ref)
    firings = list_firings(store, kiln_ref=str(kiln["id"]))
    by_status: dict[str, int] = {}
    fault_count = 0
    ruined = 0
    witness_verdicts: dict[str, int] = {}
    for firing in firings:
        by_status[str(firing["status"])] = by_status.get(str(firing["status"]), 0) + 1
        fault_count += len(firing["faults"])
        ruined += sum(1 for f in firing["faults"] if f["severity"] == "ruined")
        verdict = str(firing["witness"]["verdict"])
        witness_verdicts[verdict] = witness_verdicts.get(verdict, 0) + 1
    completed = by_status.get("completed", 0)
    return {
        "kiln_code": kiln["code"],
        "kiln_status": kiln["status"],
        "firings": len(firings),
        "by_status": by_status,
        "completed": completed,
        "faults": fault_count,
        "ruined_pieces": ruined,
        "faults_per_completed": (
            round(fault_count / completed, 2) if completed else None
        ),
        "witness_verdicts": witness_verdicts,
        "service_due_on": kiln["service_due_on"],
    }
