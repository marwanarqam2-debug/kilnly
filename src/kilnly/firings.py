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
from .store import (
    Store,
    aggregates_by_parent,
    grouped_rows,
    lookup_code_or_id,
    rows_by_id,
)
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


def _decorate_firing(
    row: dict[str, Any],
    load: dict[str, Any],
    kiln: dict[str, Any],
    schedule: dict[str, Any],
    piece_count: int,
    faults: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        **row,
        "load_code": load["code"],
        "kiln_code": kiln["code"],
        "schedule_code": schedule["code"],
        "schedule_kind": schedule["kind"],
        "target_cone": schedule["target_cone"],
        "piece_count": piece_count,
        "faults": faults,
        "witness": witness_assessment(
            str(schedule["target_cone"]), row["witness_cone"]
        ),
    }


def _decorate_rows(store: Store, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not rows:
        return []
    load_rows = rows_by_id(store, "loads", [int(row["load_id"]) for row in rows])
    kiln_rows = rows_by_id(
        store, "kilns", [int(load["kiln_id"]) for load in load_rows.values()]
    )
    schedule_rows = rows_by_id(
        store, "schedules", [int(row["schedule_id"]) for row in rows]
    )
    piece_counts = aggregates_by_parent(
        store,
        "load_items",
        "load_id",
        {"piece_count": "COUNT(*)"},
        [int(row["load_id"]) for row in rows],
        allowed_columns=frozenset({"load_id"}),
    )
    faults = grouped_rows(
        store,
        "firing_faults",
        "firing_id",
        [int(row["id"]) for row in rows],
        frozenset({"firing_id"}),
    )
    piece_rows = rows_by_id(
        store,
        "pieces",
        [
            int(fault["piece_id"])
            for group in faults.values()
            for fault in group
            if fault["piece_id"] is not None
        ],
    )
    for group in faults.values():
        for fault in group:
            fault["piece_code"] = (
                piece_rows[int(fault["piece_id"])]["code"]
                if fault["piece_id"] is not None
                else None
            )
    decorated = []
    for row in rows:
        load = load_rows[int(row["load_id"])]
        count = piece_counts.get(int(row["load_id"]))
        decorated.append(
            _decorate_firing(
                row,
                load,
                kiln_rows[int(load["kiln_id"])],
                schedule_rows[int(row["schedule_id"])],
                int(count["piece_count"]) if count else 0,
                faults[int(row["id"])],
            )
        )
    return decorated


def get_firing(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "firings", ref)
    if row is None:
        raise NotFoundError(f"firing not found: {ref}")
    return _decorate_rows(store, [row])[0]


def list_firings_by_ids(store: Store, firing_ids: list[int]) -> list[dict[str, Any]]:
    """Decorated firings for the given ids, in the given order."""
    rows = rows_by_id(store, "firings", firing_ids)
    return _decorate_rows(store, [rows[firing_id] for firing_id in firing_ids])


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
        f"SELECT * FROM firings{where} ORDER BY started_on, id",  # noqa: S608
        tuple(params),
    )
    return _decorate_rows(store, rows)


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


# Severity weights for the yield report: a ruined piece is not a
# pinhole, and the ranking must not pretend otherwise.
SEVERITY_WEIGHT = {"minor": 1, "major": 3, "ruined": 10}
SMALL_SAMPLE_FIRINGS = 3


def _yield_group() -> dict[str, Any]:
    return {
        "firings": 0,
        "pieces": 0,
        "faults": 0,
        "weighted_faults": 0,
        "ruined": 0,
        "kinds": {},
    }


def _finish_yield_groups(
    groups: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    rows = []
    for name, group in groups.items():
        pieces = int(group["pieces"])
        weighted = int(group["weighted_faults"])
        rows.append(
            {
                "name": name,
                "firings": int(group["firings"]),
                "pieces": pieces,
                "faults": int(group["faults"]),
                "weighted_faults": weighted,
                "ruined": int(group["ruined"]),
                "kinds": group["kinds"],
                # Weighted faults per 100 pieces fired, in tenths.
                "weighted_per_100_tenths": (
                    weighted * 1000 // pieces if pieces else None
                ),
                "ruined_tenths": (
                    int(group["ruined"]) * 1000 // pieces if pieces else None
                ),
                "small_sample": int(group["firings"]) < SMALL_SAMPLE_FIRINGS,
            }
        )
    return sorted(
        rows,
        key=lambda row: (
            row["small_sample"],
            -int(row["weighted_per_100_tenths"] or 0),
            str(row["name"]),
        ),
    )


def yield_report(
    store: Store,
    *,
    since: str | date | None = None,
    until: str | date | None = None,
) -> dict[str, Any]:
    """Where ware is lost: fault rates by kiln, schedule, clay, glaze.

    Every completed or failed firing in the window contributes its
    load's pieces as the denominator. Faults are weighted by
    severity and attributed to the kiln and schedule always, and to
    the piece's clay and glaze when the fault names a piece — a
    fault with no piece is kiln evidence, not glaze evidence, and
    the report keeps that distinction. Witness-cone deviation is
    averaged per kiln so a kiln drifting hot shows up before the
    faults do. Groups under three firings are flagged small-sample
    and ranked after established groups, never presented as fact.
    """
    start = parse_date(since, "since date") if since else None
    end = parse_date(until, "until date") if until else None
    if start and end and end < start:
        raise ValidationError("until date is before since date")
    clauses = ["f.status IN ('completed', 'failed')"]
    params: list[Any] = []
    if start:
        clauses.append("f.started_on >= ?")
        params.append(start.isoformat())
    if end:
        clauses.append("f.started_on <= ?")
        params.append(end.isoformat())
    firing_rows = store.all(
        "SELECT f.id, f.code, f.status, f.witness_cone,"  # noqa: S608
        " k.code AS kiln_code, s.code AS schedule_code,"
        " s.target_cone AS target_cone, f.load_id"
        " FROM firings f JOIN kilns k ON k.id = f.kiln_id"
        " JOIN schedules s ON s.id = f.schedule_id"
        f" WHERE {' AND '.join(clauses)} ORDER BY f.started_on, f.id",
        tuple(params),
    )
    by_kiln: dict[str, dict[str, Any]] = {}
    by_schedule: dict[str, dict[str, Any]] = {}
    by_clay: dict[str, dict[str, Any]] = {}
    by_glaze: dict[str, dict[str, Any]] = {}
    witness: dict[str, list[int]] = {}
    total_pieces = 0
    total_faults = 0
    total_weighted = 0
    total_ruined = 0
    for firing in firing_rows:
        items = store.all(
            "SELECT p.id, c.code AS clay_code, g.code AS glaze_code"
            " FROM load_items li JOIN pieces p ON p.id = li.piece_id"
            " JOIN clays c ON c.id = p.clay_id"
            " LEFT JOIN glazes g ON g.id = p.glaze_id"
            " WHERE li.load_id = ?",
            (firing["load_id"],),
        )
        kiln_group = by_kiln.setdefault(str(firing["kiln_code"]), _yield_group())
        sched_group = by_schedule.setdefault(
            str(firing["schedule_code"]), _yield_group()
        )
        for group in (kiln_group, sched_group):
            group["firings"] = int(group["firings"]) + 1
            group["pieces"] = int(group["pieces"]) + len(items)
        clay_firings: set[str] = set()
        glaze_firings: set[str] = set()
        piece_groups: dict[int, list[dict[str, Any]]] = {}
        for item in items:
            clay_group = by_clay.setdefault(str(item["clay_code"]), _yield_group())
            clay_group["pieces"] = int(clay_group["pieces"]) + 1
            if str(item["clay_code"]) not in clay_firings:
                clay_group["firings"] = int(clay_group["firings"]) + 1
                clay_firings.add(str(item["clay_code"]))
            groups = [clay_group]
            if item["glaze_code"]:
                glaze_group = by_glaze.setdefault(
                    str(item["glaze_code"]), _yield_group()
                )
                glaze_group["pieces"] = int(glaze_group["pieces"]) + 1
                if str(item["glaze_code"]) not in glaze_firings:
                    glaze_group["firings"] = int(glaze_group["firings"]) + 1
                    glaze_firings.add(str(item["glaze_code"]))
                groups.append(glaze_group)
            piece_groups[int(item["id"])] = groups
        total_pieces += len(items)
        if firing["witness_cone"]:
            diff = cone_rank(str(firing["witness_cone"])) - cone_rank(
                str(firing["target_cone"])
            )
            witness.setdefault(str(firing["kiln_code"]), []).append(diff)
        faults = store.all(
            "SELECT piece_id, kind, severity FROM firing_faults" " WHERE firing_id = ?",
            (firing["id"],),
        )
        for fault in faults:
            weight = SEVERITY_WEIGHT.get(str(fault["severity"]), 1)
            total_faults += 1
            total_weighted += weight
            if fault["severity"] == "ruined":
                total_ruined += 1
            targets = [kiln_group, sched_group]
            if fault["piece_id"] is not None:
                targets += piece_groups.get(int(fault["piece_id"]), [])
            for group in targets:
                group["faults"] = int(group["faults"]) + 1
                group["weighted_faults"] = int(group["weighted_faults"]) + weight
                if fault["severity"] == "ruined":
                    group["ruined"] = int(group["ruined"]) + 1
                kinds: dict[str, int] = group["kinds"]
                kinds[str(fault["kind"])] = kinds.get(str(fault["kind"]), 0) + 1
    kiln_rows = _finish_yield_groups(by_kiln)
    for row in kiln_rows:
        diffs = witness.get(str(row["name"]), [])
        row["witness_readings"] = len(diffs)
        row["mean_cone_difference_tenths"] = (
            round(sum(diffs) * 10 / len(diffs)) if diffs else None
        )
        mean = row["mean_cone_difference_tenths"]
        row["drift"] = (
            "unrecorded"
            if mean is None
            else "running_hot"
            if int(mean) >= 10
            else "running_cool"
            if int(mean) <= -10
            else "on_target"
        )
    worst = next(
        (row for row in kiln_rows if not row["small_sample"] and row["faults"]),
        None,
    )
    return {
        "since": start.isoformat() if start else None,
        "until": end.isoformat() if end else None,
        "firings": len(firing_rows),
        "pieces": total_pieces,
        "faults": total_faults,
        "weighted_faults": total_weighted,
        "ruined": total_ruined,
        "weighted_per_100_tenths": (
            total_weighted * 1000 // total_pieces if total_pieces else None
        ),
        "by_kiln": kiln_rows,
        "by_schedule": _finish_yield_groups(by_schedule),
        "by_clay": _finish_yield_groups(by_clay),
        "by_glaze": _finish_yield_groups(by_glaze),
        "worst_kiln": worst["name"] if worst else None,
        "verdict": (
            "no_firings_in_window"
            if not firing_rows
            else "losses_to_investigate"
            if total_ruined
            else "faults_present"
            if total_faults
            else "clean"
        ),
    }
