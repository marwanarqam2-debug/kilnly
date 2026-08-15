"""Firing watch: attendance shifts, check-ins and handovers.

A kiln at cone six is a 1200-degree appliance running for hours,
often overnight. Studios that fire safely do not rely on someone
remembering to look in; they roster a watch. This module keeps
that roster against each firing:

- Shifts bind an active member to a firing for a stated window,
  as lead or relief. A shift runs at most twelve hours -- a tired
  attendant is not an attendant -- and a member cannot be rostered
  on two overlapping shifts, here or on another kiln.
- Check-ins are timestamped observations during a shift (normal,
  concern, alarm) with a note. A check-in outside its shift window
  is refused: the record says who was actually there, not who
  meant to be. An alarm check-in stays visible in every report
  until the shift completes with a handover that mentions it.
- Completing a shift while the firing is still live requires a
  handover note, so the relief knows the cone state, the smell of
  the room and the thing that rattled at 3 a.m. No-shows and
  cancellations are recorded, not deleted, because the gap they
  left is the point.
- The coverage report replays a firing's shifts into attended and
  unattended spans: total covered minutes, every gap with its
  length, the longest gap, and whether anyone is on duty at a
  given moment. A firing with a four-hour hole in its watch is a
  finding, not a footnote.
- The overdue check finds on-duty shifts whose last check-in (or
  shift start) is more than three hours old at a given moment --
  the quiet kiln nobody has looked at since lunch.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta
from typing import Any

from . import firings, members
from .errors import (
    ConflictError,
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .store import Store, grouped_rows, lookup_code_or_id, rows_by_id
from .values import now_iso, require_choice, require_code

ROLES = ("lead", "relief")
SHIFT_STATUSES = ("scheduled", "on_duty", "completed", "no_show", "cancelled")
OBSERVATIONS = ("normal", "concern", "alarm")
MAX_SHIFT_HOURS = 12
CHECKIN_CADENCE_HOURS = 3


def parse_moment(value: str | datetime, field: str = "time") -> datetime:
    if isinstance(value, datetime):
        moment = value
    else:
        try:
            moment = datetime.fromisoformat(str(value).strip())
        except ValueError:
            raise ValidationError(
                f"{field} must be an ISO datetime" f" (YYYY-MM-DDTHH:MM): {value!r}"
            ) from None
    return moment.replace(tzinfo=None, second=0, microsecond=0)


def _decorate_shift(
    row: dict[str, Any],
    member_code: Any,
    firing_code: Any,
    firing_status: Any,
    checkins: list[dict[str, Any]],
) -> dict[str, Any]:
    start = parse_moment(str(row["starts_at"]))
    end = parse_moment(str(row["ends_at"]))
    return {
        **row,
        "member_code": member_code,
        "firing_code": firing_code,
        "firing_status": firing_status,
        "minutes": int((end - start).total_seconds() // 60),
        "checkins": checkins,
        "alarm_count": sum(1 for c in checkins if c["observation"] == "alarm"),
    }


def _decorate_shifts(store: Store, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    member_rows = rows_by_id(store, "members", [int(r["member_id"]) for r in rows])
    firing_rows = rows_by_id(store, "firings", [int(r["firing_id"]) for r in rows])
    checkins = grouped_rows(
        store,
        "watch_checkins",
        "shift_id",
        [int(row["id"]) for row in rows],
        frozenset({"shift_id"}),
    )
    return [
        _decorate_shift(
            row,
            member_rows[int(row["member_id"])]["code"],
            firing_rows[int(row["firing_id"])]["code"],
            firing_rows[int(row["firing_id"])]["status"],
            checkins[int(row["id"])],
        )
        for row in rows
    ]


def get_shift(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "watch_shifts", ref)
    if row is None:
        raise NotFoundError(f"watch shift not found: {ref}")
    return _decorate_shifts(store, [row])[0]


def add_shift(
    store: Store,
    actor: str,
    *,
    code: str,
    firing_ref: str | int,
    member_ref: str | int,
    starts_at: str | datetime,
    ends_at: str | datetime,
    role: str = "relief",
) -> dict[str, Any]:
    code = require_code(code, "shift code")
    role = require_choice(role, ROLES, "shift role")
    start = parse_moment(starts_at, "shift start")
    end = parse_moment(ends_at, "shift end")
    if end <= start:
        raise ValidationError("a shift must end after it starts")
    if end - start > timedelta(hours=MAX_SHIFT_HOURS):
        raise ValidationError(
            f"a watch shift runs at most {MAX_SHIFT_HOURS} hours;" " roster a relief"
        )
    try:
        with store.write(
            actor, "watch.shift_add", "watch_shift", detail={"code": code}
        ):
            firing = firings.get_firing(store, firing_ref)
            member = members.require_active(store, member_ref)
            clash = store.one(
                "SELECT code FROM watch_shifts WHERE member_id = ?"
                " AND status IN ('scheduled', 'on_duty')"
                " AND starts_at < ? AND ends_at > ?",
                (member["id"], end.isoformat(), start.isoformat()),
            )
            if clash is not None:
                raise ConflictError(
                    f"member {member['code']} is already rostered on"
                    f" shift {clash['code']} at that time"
                )
            cursor = store.conn.execute(
                "INSERT INTO watch_shifts (code, firing_id, member_id,"
                " role, starts_at, ends_at, status, handover_note,"
                " created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, 'scheduled', '', ?)",
                (
                    code,
                    firing["id"],
                    member["id"],
                    role,
                    start.isoformat(),
                    end.isoformat(),
                    now_iso(),
                ),
            )
            shift_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(exc, f"shift code already exists: {code}") from exc
    return get_shift(store, shift_id)


def list_shifts(
    store: Store, *, firing_ref: str = "", status: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if firing_ref:
        clauses.append("firing_id = ?")
        params.append(firings.get_firing(store, firing_ref)["id"])
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, SHIFT_STATUSES, "shift status"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM watch_shifts{where} ORDER BY starts_at, code",  # noqa: S608
        tuple(params),
    )
    return _decorate_shifts(store, rows)


def _transition(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    action: str,
    allowed: tuple[str, ...],
    target: str,
    handover_note: str = "",
) -> dict[str, Any]:
    with store.write(actor, f"watch.{action}", "watch_shift"):
        shift = get_shift(store, ref)
        if shift["status"] not in allowed:
            raise TransitionError(
                f"shift {shift['code']} is {shift['status']};"
                f" cannot {action} it now"
            )
        if target == "completed":
            if (
                shift["firing_status"] in firings.ACTIVE_STATUSES
                and not handover_note.strip()
            ):
                raise ValidationError(
                    "the firing is still live; completing a shift"
                    " needs a handover note for the relief"
                )
            store.conn.execute(
                "UPDATE watch_shifts SET status = ?, handover_note = ?" " WHERE id = ?",
                (target, handover_note.strip(), shift["id"]),
            )
        else:
            store.conn.execute(
                "UPDATE watch_shifts SET status = ? WHERE id = ?",
                (target, shift["id"]),
            )
    return get_shift(store, ref)


def start_shift(store: Store, actor: str, ref: str | int) -> dict[str, Any]:
    return _transition(
        store,
        actor,
        ref,
        action="start",
        allowed=("scheduled",),
        target="on_duty",
    )


def complete_shift(
    store: Store, actor: str, ref: str | int, *, handover_note: str = ""
) -> dict[str, Any]:
    return _transition(
        store,
        actor,
        ref,
        action="complete",
        allowed=("on_duty",),
        target="completed",
        handover_note=handover_note,
    )


def mark_no_show(store: Store, actor: str, ref: str | int) -> dict[str, Any]:
    return _transition(
        store,
        actor,
        ref,
        action="no_show",
        allowed=("scheduled",),
        target="no_show",
    )


def cancel_shift(store: Store, actor: str, ref: str | int) -> dict[str, Any]:
    return _transition(
        store,
        actor,
        ref,
        action="cancel",
        allowed=("scheduled",),
        target="cancelled",
    )


def check_in(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    at: str | datetime,
    observation: str = "normal",
    note: str = "",
) -> dict[str, Any]:
    observation = require_choice(observation, OBSERVATIONS, "observation")
    moment = parse_moment(at, "check-in time")
    with store.write(actor, "watch.check_in", "watch_shift"):
        shift = get_shift(store, ref)
        if shift["status"] != "on_duty":
            raise TransitionError(
                f"shift {shift['code']} is {shift['status']};"
                " check-ins belong to the attendant on duty"
            )
        start = parse_moment(str(shift["starts_at"]))
        end = parse_moment(str(shift["ends_at"]))
        if not start <= moment <= end:
            raise ValidationError(
                f"check-in {moment.isoformat()} is outside shift"
                f" {shift['code']} ({shift['starts_at']} to"
                f" {shift['ends_at']})"
            )
        cursor = store.conn.execute(
            "INSERT INTO watch_checkins (shift_id, at, observation, note,"
            " created_at) VALUES (?, ?, ?, ?, ?)",
            (shift["id"], moment.isoformat(), observation, note.strip(), now_iso()),
        )
        checkin_id = int(cursor.lastrowid or 0)
    row = store.one("SELECT * FROM watch_checkins WHERE id = ?", (checkin_id,))
    if row is None:
        raise NotFoundError("check-in vanished")
    return {**row, "shift_code": shift["code"]}


def coverage_report(
    store: Store,
    firing_ref: str | int,
    *,
    at: str | datetime | None = None,
) -> dict[str, Any]:
    firing = firings.get_firing(store, firing_ref)
    shifts = [
        s
        for s in list_shifts(store, firing_ref=str(firing["code"]))
        if s["status"] in ("scheduled", "on_duty", "completed")
    ]
    spans = sorted(
        (
            parse_moment(str(s["starts_at"])),
            parse_moment(str(s["ends_at"])),
        )
        for s in shifts
    )
    gaps: list[dict[str, Any]] = []
    covered = 0
    cursor: datetime | None = None
    for start, end in spans:
        if cursor is None:
            cursor = end
            covered += int((end - start).total_seconds() // 60)
            continue
        if start > cursor:
            gaps.append(
                {
                    "from": cursor.isoformat(),
                    "to": start.isoformat(),
                    "minutes": int((start - cursor).total_seconds() // 60),
                }
            )
            covered += int((end - start).total_seconds() // 60)
            cursor = end
        elif end > cursor:
            covered += int((end - cursor).total_seconds() // 60)
            cursor = end
    on_duty: list[str] = []
    if at is not None:
        moment = parse_moment(at, "report time")
        on_duty = [
            str(s["member_code"])
            for s in shifts
            if parse_moment(str(s["starts_at"]))
            <= moment
            < parse_moment(str(s["ends_at"]))
            and s["status"] in ("scheduled", "on_duty")
        ]
    return {
        "firing_code": firing["code"],
        "firing_status": firing["status"],
        "shifts": len(shifts),
        "covered_minutes": covered,
        "gaps": gaps,
        "longest_gap_minutes": max((g["minutes"] for g in gaps), default=0),
        "on_duty": on_duty,
        "alarms": sum(int(s["alarm_count"]) for s in shifts),
        "no_shows": len(
            [
                s
                for s in list_shifts(
                    store, firing_ref=str(firing["code"]), status="no_show"
                )
            ]
        ),
    }


def overdue_checkins(store: Store, *, at: str | datetime) -> list[dict[str, Any]]:
    moment = parse_moment(at, "report time")
    overdue = []
    for shift in list_shifts(store, status="on_duty"):
        last = parse_moment(str(shift["starts_at"]))
        for checkin in shift["checkins"]:
            seen = parse_moment(str(checkin["at"]))
            if seen > last:
                last = seen
        age = moment - last
        if age > timedelta(hours=CHECKIN_CADENCE_HOURS):
            overdue.append(
                {
                    "shift_code": shift["code"],
                    "member_code": shift["member_code"],
                    "firing_code": shift["firing_code"],
                    "last_seen": last.isoformat(),
                    "minutes_since": int(age.total_seconds() // 60),
                }
            )
    return overdue


def watch_summary(store: Store) -> dict[str, Any]:
    shifts = list_shifts(store)
    by_status: dict[str, int] = {}
    for shift in shifts:
        by_status[str(shift["status"])] = by_status.get(str(shift["status"]), 0) + 1
    attended = sum(int(s["minutes"]) for s in shifts if s["status"] == "completed")
    return {
        "shifts": len(shifts),
        "by_status": by_status,
        "attended_minutes": attended,
        "alarms": sum(int(s["alarm_count"]) for s in shifts),
        "checkins": sum(len(s["checkins"]) for s in shifts),
    }
