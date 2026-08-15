"""Joining and assembly: handles, spouts, lids and feet on wet ware.

Most cracks in a studio are born at a join. A handle pulled drier
than the mug it lands on shrinks away from the wall; a spout in a
different clay body shrinks at a different rate and tears; a join
unwrapped too soon dries at the seam first and splits. This module
makes those three rules explicit:

- The part must be the same clay body as the piece. Shrinkage is a
  property of the body, and two bodies rarely agree.
- Body and part moisture must be close. Within one percent, slip
  alone can weld them; beyond that the surfaces must be scored so
  the slip has something to key into; beyond three percent the
  join is refused outright -- re-wet or remake the part.
- Assembly happens at leather-hard (thrown or trimmed ware), and
  the joined piece then dries slowly under wrap for a number of
  days that grows with wall thickness before it may be unwrapped
  and inspected. Inspection records crack length: sound, a
  hairline that can be filled, or a failure that sends the piece
  back to be remade or reclaimed.

Reports gather failure rate by part kind and joining method, and
the moisture gap on failed joins against sound ones, so the studio
learns its own numbers instead of repeating its own mistakes.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from typing import Any

from . import clays, members, pieces
from .errors import (
    ConflictError,
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .store import Store, lookup_code_or_id, rows_by_id, update_row
from .values import (
    now_iso,
    parse_date,
    parse_tenths,
    require_choice,
    require_code,
    require_range,
)

PART_KINDS = ("handle", "spout", "lid", "foot", "knob", "lug", "other")
METHODS = ("score_slip", "slip_only", "coil_join", "sprig")
STATUSES = ("planned", "joined", "wrapped", "complete", "failed", "cancelled")
OPEN_STATUSES = ("planned", "joined", "wrapped")
LEATHER_HARD = ("thrown", "trimmed")
SLIP_ONLY_MAX_GAP_TENTHS = 10  # 1.0% moisture
MAX_GAP_TENTHS = 30  # 3.0% moisture
HAIRLINE_MAX_MM = 10
_JOB_COLUMNS = frozenset(
    {
        "status",
        "joined_on",
        "wrapped_on",
        "unwrap_on",
        "inspected_on",
        "crack_mm",
        "outcome",
        "note",
    }
)


def wrap_days_required(thickness_mm: int) -> int:
    """Slow-drying days under wrap after joining, by wall thickness."""
    return 1 + thickness_mm // 6


def _decorate(
    row: dict[str, Any],
    piece: dict[str, Any],
    member_code: Any,
    clay_code: Any,
) -> dict[str, Any]:
    return {
        **row,
        "piece_code": piece["code"],
        "piece_status": piece["status"],
        "member_code": member_code,
        "clay_code": clay_code,
        "moisture_gap_tenths": abs(
            int(row["body_moisture_tenths"]) - int(row["part_moisture_tenths"])
        ),
        "wrap_days_required": wrap_days_required(int(piece["thickness_mm"])),
    }


def _decorate_rows(store: Store, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not rows:
        return []
    piece_rows = rows_by_id(store, "pieces", [int(row["piece_id"]) for row in rows])
    member_rows = rows_by_id(
        store, "members", [int(p["member_id"]) for p in piece_rows.values()]
    )
    clay_rows = rows_by_id(
        store, "clays", [int(p["clay_id"]) for p in piece_rows.values()]
    )
    return [
        _decorate(
            row,
            piece_rows[int(row["piece_id"])],
            member_rows[int(piece_rows[int(row["piece_id"])]["member_id"])]["code"],
            clay_rows[int(piece_rows[int(row["piece_id"])]["clay_id"])]["code"],
        )
        for row in rows
    ]


def get_job(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "assembly_jobs", ref)
    if row is None:
        raise NotFoundError(f"assembly job not found: {ref}")
    return _decorate_rows(store, [row])[0]


def list_jobs(
    store: Store,
    *,
    status: str = "",
    piece_ref: str = "",
    part_kind: str = "",
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, STATUSES, "job status"))
    if piece_ref:
        clauses.append("piece_id = ?")
        params.append(pieces.get_piece(store, piece_ref)["id"])
    if part_kind:
        clauses.append("part_kind = ?")
        params.append(require_choice(part_kind, PART_KINDS, "part kind"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM assembly_jobs{where} ORDER BY planned_on, code",  # noqa: S608
        tuple(params),
    )
    return _decorate_rows(store, rows)


def plan_job(
    store: Store,
    actor: str,
    *,
    code: str,
    piece_ref: str | int,
    part_kind: str,
    part_clay_ref: str | int,
    method: str = "score_slip",
    parts_count: int = 1,
    body_moisture: float | int | str,
    part_moisture: float | int | str,
    planned_on: str | date,
    note: str = "",
) -> dict[str, Any]:
    code = require_code(code, "job code")
    part_kind = require_choice(part_kind, PART_KINDS, "part kind")
    method = require_choice(method, METHODS, "joining method")
    require_range(parts_count, 1, 12, "parts count")
    body_tenths = parse_tenths(body_moisture, "body moisture percent")
    part_tenths = parse_tenths(part_moisture, "part moisture percent")
    require_range(body_tenths, 50, 400, "body moisture percent")
    require_range(part_tenths, 50, 400, "part moisture percent")
    gap = abs(body_tenths - part_tenths)
    if gap > MAX_GAP_TENTHS:
        raise ValidationError(
            f"moisture gap {gap / 10:.1f}% is over 3.0%; the part will"
            " shrink away from the body -- re-wet or remake it"
        )
    if method == "slip_only" and gap > SLIP_ONLY_MAX_GAP_TENTHS:
        raise ValidationError(
            "slip alone only welds within 1.0% moisture; score both"
            " surfaces or close the gap"
        )
    planned = parse_date(planned_on, "planned on")
    try:
        with store.write(actor, "assembly.plan", "assembly_job", detail={"code": code}):
            piece = pieces.get_piece(store, piece_ref)
            members.require_active(store, str(piece["member_code"]))
            if piece["status"] not in LEATHER_HARD:
                raise ValidationError(
                    f"piece {piece['code']} is {piece['status']}; joins"
                    " happen at leather-hard, before drying"
                )
            part_clay = clays.get_clay(store, part_clay_ref)
            if int(part_clay["id"]) != int(piece["clay_id"]):
                raise ValidationError(
                    f"part clay {part_clay['code']} differs from the"
                    f" piece's {piece['clay_code']}; different bodies"
                    " shrink at different rates and tear the join"
                )
            open_same = store.one(
                "SELECT code FROM assembly_jobs WHERE piece_id = ?"
                " AND part_kind = ? AND status IN ('planned', 'joined', 'wrapped')",
                (piece["id"], part_kind),
            )
            if open_same is not None:
                raise ConflictError(
                    f"piece {piece['code']} already has an open {part_kind}"
                    f" job ({open_same['code']})"
                )
            cursor = store.conn.execute(
                "INSERT INTO assembly_jobs (code, piece_id, part_kind, method,"
                " parts_count, body_moisture_tenths, part_moisture_tenths,"
                " status, planned_on, note, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, 'planned', ?, ?, ?)",
                (
                    code,
                    piece["id"],
                    part_kind,
                    method,
                    parts_count,
                    body_tenths,
                    part_tenths,
                    planned.isoformat(),
                    note.strip(),
                    now_iso(),
                ),
            )
            job_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(exc, f"job code already exists: {code}") from exc
    return get_job(store, job_id)


def join_job(
    store: Store, actor: str, ref: str | int, *, on: str | date
) -> dict[str, Any]:
    joined = parse_date(on, "joined on")
    with store.write(actor, "assembly.join", "assembly_job"):
        job = get_job(store, ref)
        if job["status"] != "planned":
            raise TransitionError(f"job {job['code']} is {job['status']}; cannot join")
        if joined < parse_date(str(job["planned_on"])):
            raise ValidationError("a join cannot predate its plan")
        piece = pieces.get_piece(store, int(job["piece_id"]))
        if piece["status"] not in LEATHER_HARD:
            raise ValidationError(
                f"piece {piece['code']} is now {piece['status']}; too"
                " dry to join without cracking"
            )
        update_row(
            store,
            "assembly_jobs",
            int(job["id"]),
            {"status": "joined", "joined_on": joined.isoformat()},
            _JOB_COLUMNS,
        )
    return get_job(store, ref)


def wrap_job(
    store: Store, actor: str, ref: str | int, *, on: str | date
) -> dict[str, Any]:
    wrapped = parse_date(on, "wrapped on")
    with store.write(actor, "assembly.wrap", "assembly_job"):
        job = get_job(store, ref)
        if job["status"] != "joined":
            raise TransitionError(
                f"job {job['code']} is {job['status']}; wrap follows joining"
            )
        if wrapped < parse_date(str(job["joined_on"])):
            raise ValidationError("wrapping cannot predate the join")
        unwrap = wrapped + timedelta(days=int(job["wrap_days_required"]))
        update_row(
            store,
            "assembly_jobs",
            int(job["id"]),
            {
                "status": "wrapped",
                "wrapped_on": wrapped.isoformat(),
                "unwrap_on": unwrap.isoformat(),
            },
            _JOB_COLUMNS,
        )
    return get_job(store, ref)


def inspect_job(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    on: str | date,
    crack_mm: int = 0,
) -> dict[str, Any]:
    require_range(crack_mm, 0, 500, "crack length mm")
    inspected = parse_date(on, "inspected on")
    with store.write(actor, "assembly.inspect", "assembly_job"):
        job = get_job(store, ref)
        if job["status"] != "wrapped":
            raise TransitionError(
                f"job {job['code']} is {job['status']}; inspection"
                " follows slow drying under wrap"
            )
        if inspected < parse_date(str(job["unwrap_on"])):
            raise ValidationError(
                f"unwrap no earlier than {job['unwrap_on']}; the seam"
                " dries first and splits if hurried"
            )
        if crack_mm == 0:
            outcome, status = "sound", "complete"
        elif crack_mm <= HAIRLINE_MAX_MM:
            outcome, status = "hairline", "complete"
        else:
            outcome, status = "cracked", "failed"
        update_row(
            store,
            "assembly_jobs",
            int(job["id"]),
            {
                "status": status,
                "inspected_on": inspected.isoformat(),
                "crack_mm": crack_mm,
                "outcome": outcome,
            },
            _JOB_COLUMNS,
        )
    return get_job(store, ref)


def cancel_job(
    store: Store, actor: str, ref: str | int, *, reason: str
) -> dict[str, Any]:
    if not reason.strip():
        raise ValidationError("cancelling an assembly job needs a reason")
    with store.write(actor, "assembly.cancel", "assembly_job"):
        job = get_job(store, ref)
        if job["status"] not in ("planned", "joined"):
            raise TransitionError(
                f"job {job['code']} is {job['status']}; it cannot be cancelled"
            )
        update_row(
            store,
            "assembly_jobs",
            int(job["id"]),
            {"status": "cancelled", "note": reason.strip()},
            _JOB_COLUMNS,
        )
    return get_job(store, ref)


def due_unwraps(store: Store, *, on: str | date) -> list[dict[str, Any]]:
    today = parse_date(on, "on")
    return [
        job
        for job in list_jobs(store, status="wrapped")
        if parse_date(str(job["unwrap_on"])) <= today
    ]


def piece_assembly(store: Store, piece_ref: str | int) -> dict[str, Any]:
    piece = pieces.get_piece(store, piece_ref)
    jobs = list_jobs(store, piece_ref=str(piece["code"]))
    return {
        "piece_code": piece["code"],
        "piece_status": piece["status"],
        "jobs": jobs,
        "open_jobs": [j["code"] for j in jobs if j["status"] in OPEN_STATUSES],
        "failed_jobs": [j["code"] for j in jobs if j["status"] == "failed"],
        "ready_to_dry": not any(j["status"] in OPEN_STATUSES for j in jobs),
    }


def assembly_report(store: Store) -> dict[str, Any]:
    jobs = list_jobs(store)
    inspected = [j for j in jobs if j["outcome"]]

    def rate(group: list[dict[str, Any]]) -> dict[str, Any]:
        done = [j for j in group if j["outcome"]]
        failed = [j for j in done if j["status"] == "failed"]
        return {
            "inspected": len(done),
            "failed": len(failed),
            "failure_pct": (len(failed) * 100 // len(done)) if done else None,
        }

    by_part = {
        kind: rate([j for j in jobs if j["part_kind"] == kind])
        for kind in PART_KINDS
        if any(j["part_kind"] == kind for j in jobs)
    }
    by_method = {
        method: rate([j for j in jobs if j["method"] == method])
        for method in METHODS
        if any(j["method"] == method for j in jobs)
    }

    def mean_gap(group: list[dict[str, Any]]) -> int | None:
        if not group:
            return None
        return round(sum(int(j["moisture_gap_tenths"]) for j in group) / len(group))

    sound = [j for j in inspected if j["status"] == "complete"]
    failed = [j for j in inspected if j["status"] == "failed"]
    warnings: list[str] = []
    overall = rate(jobs)
    if (
        overall["failure_pct"] is not None
        and int(overall["inspected"]) >= 5
        and int(overall["failure_pct"]) > 25
    ):
        warnings.append(
            f"join failure rate {overall['failure_pct']}% is high;"
            " check moisture matching and wrap time"
        )
    return {
        "jobs": len(jobs),
        "by_status": {
            status: sum(1 for j in jobs if j["status"] == status)
            for status in STATUSES
            if any(j["status"] == status for j in jobs)
        },
        "overall": overall,
        "by_part_kind": by_part,
        "by_method": by_method,
        "mean_gap_sound_tenths": mean_gap(sound),
        "mean_gap_failed_tenths": mean_gap(failed),
        "hairlines": sum(1 for j in inspected if j["outcome"] == "hairline"),
        "warnings": warnings,
    }
