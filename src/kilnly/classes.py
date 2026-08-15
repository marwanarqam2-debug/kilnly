"""Classes and workshops: courses, sessions, enrollment, attendance.

Teaching is a studio operation with its own physics of scarcity:
one instructor, one room, a fixed number of wheels. The rules:

- A course is taught by an active member whose kind is teacher or
  member (students and guests do not teach), at a level
  (beginner/intermediate/advanced), with a capacity, a price, a
  declared number of sessions, and whether clay and glaze are
  included in the fee.
- Sessions are scheduled one by one up to the declared count.
  A session cannot overlap another session of the same course,
  cannot double-book the instructor across courses, and cannot
  take a room another course is using at that time. Cancelling a
  session before it is held frees its slot for a replacement.
- Enrollment is for active members. Intermediate work expects a
  completed beginner course and advanced work a completed
  intermediate one, unless a waiver note records why this student
  is ready anyway. The instructor does not enroll in their own
  course. When the course is full, further enrollments waitlist
  in order; a cancellation promotes the first waiting member who
  is still active and qualified, in the same transaction.
- The enrollment fee is invoiced exactly once when a seat is
  actually taken (never for the waitlist), through the billing
  core's (source_type, source_id) uniqueness.
- Cancelling an enrollment refunds by notice before the first
  session: full at fourteen days, then three-quarters, half, a
  quarter, and nothing once the course has started. The refund is
  computed on what was actually paid; an unpaid invoice is voided
  instead of refunded. Cancelling the whole course refunds every
  paid enrollment in full.
- Attendance is marked per session (present/late/absent; late
  counts half). Completing the course requires every declared
  session to have been scheduled and held; students at or above
  75% attendance complete, the rest are recorded incomplete —
  which is what makes the prerequisite chain mean something.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Any

from . import billing, members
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
    format_time,
    now_iso,
    parse_date,
    parse_time,
    require_choice,
    require_code,
    require_range,
    require_text,
)

LEVELS = ("beginner", "intermediate", "advanced")
COURSE_STATUSES = ("open", "completed", "cancelled")
SESSION_STATUSES = ("scheduled", "held", "cancelled")
ENROLLMENT_STATUSES = (
    "enrolled",
    "waitlisted",
    "cancelled",
    "completed",
    "incomplete",
)
ATTENDANCE = ("present", "late", "absent")
TEACHER_KINDS = ("teacher", "member")
_PREREQUISITE = {"intermediate": "beginner", "advanced": "intermediate"}
COMPLETION_PERCENT = 75
# (minimum days before first session, refund percent of paid)
_REFUND_TIERS = ((14, 100), (7, 75), (3, 50), (1, 25), (0, 0))


def refund_percent(days_before_first: int) -> int:
    """Refund share of the paid fee by notice before session one."""
    for minimum, percent in _REFUND_TIERS:
        if days_before_first >= minimum:
            return percent
    return 0  # pragma: no cover - tiers end at 0


def _decorate_sessions(
    rows: list[dict[str, Any]], attendance: dict[int, dict[str, Any]]
) -> list[dict[str, Any]]:
    ordered = sorted(
        rows,
        key=lambda r: (str(r["session_date"]), int(r["start_min"]), int(r["id"])),
    )
    return [
        {
            **row,
            "starts": format_time(int(row["start_min"])),
            "ends": format_time(int(row["end_min"])),
            "attendance_marked": int(
                (attendance.get(int(row["id"])) or {}).get("n") or 0
            ),
        }
        for row in ordered
    ]


def _decorate_enrollments(
    rows: list[dict[str, Any]],
    member_rows: dict[int, dict[str, Any]],
    invoices: dict[int, dict[str, Any] | None],
    marks: dict[int, list[dict[str, Any]]],
    session_rows: dict[int, dict[str, Any]],
) -> list[dict[str, Any]]:
    decorated = []
    waitlist = 0
    for row in rows:
        invoice = invoices[int(row["id"])]
        live_marks = [
            mark
            for mark in marks[int(row["id"])]
            if session_rows[int(mark["session_id"])]["status"] != "cancelled"
        ]
        present = sum(1 for m in live_marks if m["mark"] == "present")
        late = sum(1 for m in live_marks if m["mark"] == "late")
        absent = sum(1 for m in live_marks if m["mark"] == "absent")
        if row["status"] == "waitlisted":
            waitlist += 1
            waitlist_position: int | None = waitlist
        else:
            waitlist_position = None
        decorated.append(
            {
                **row,
                "member_code": member_rows[int(row["member_id"])]["code"],
                "invoice_id": int(invoice["id"]) if invoice else None,
                "charge_state": billing.charge_state(invoice),
                "paid_cents": billing.charge_paid_cents(invoice),
                "present": present,
                "late": late,
                "absent": absent,
                # Attendance in half-sessions so late counts exactly half.
                "attendance_half_sessions": present * 2 + late,
                "waitlist_position": waitlist_position,
            }
        )
    return decorated


def _decorate_course(
    row: dict[str, Any],
    instructor_code: Any,
    sessions: list[dict[str, Any]],
    enrollments: list[dict[str, Any]],
) -> dict[str, Any]:
    live = [s for s in sessions if s["status"] != "cancelled"]
    seated = [e for e in enrollments if e["status"] in ("enrolled", "completed")]
    return {
        **row,
        "instructor_code": instructor_code,
        "sessions": sessions,
        "enrollments": enrollments,
        "sessions_scheduled": len(live),
        "sessions_held": sum(1 for s in live if s["status"] == "held"),
        "first_session_on": live[0]["session_date"] if live else None,
        "last_session_on": live[-1]["session_date"] if live else None,
        "enrolled": len(seated),
        "waitlisted": sum(1 for e in enrollments if e["status"] == "waitlisted"),
        "seats_left": max(0, int(row["capacity"]) - len(seated)),
        "fill_percent_tenths": (
            len(seated) * 1000 // int(row["capacity"]) if int(row["capacity"]) else 0
        ),
        "revenue_cents": sum(int(e["paid_cents"]) for e in enrollments),
        "refunded_cents": sum(int(e["refund_cents"]) for e in enrollments),
    }


def _decorate_courses(store: Store, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Decorate many courses with batch lookups, not one round-trip each."""
    ids = [int(row["id"]) for row in rows]
    sessions = grouped_rows(
        store, "course_sessions", "course_id", ids, frozenset({"course_id"})
    )
    enrollments = grouped_rows(
        store, "course_enrollments", "course_id", ids, frozenset({"course_id"})
    )
    all_sessions = [s for group in sessions.values() for s in group]
    all_enrollments = [e for group in enrollments.values() for e in group]
    attendance_counts = aggregates_by_parent(
        store,
        "course_attendance",
        "session_id",
        {"n": "COUNT(*)"},
        [int(s["id"]) for s in all_sessions],
        allowed_columns=frozenset({"session_id"}),
    )
    member_rows = rows_by_id(
        store,
        "members",
        [int(row["instructor_id"]) for row in rows]
        + [int(e["member_id"]) for e in all_enrollments],
    )
    invoices = billing.charge_invoices(
        store, "course_enrollment", [int(e["id"]) for e in all_enrollments]
    )
    marks = grouped_rows(
        store,
        "course_attendance",
        "enrollment_id",
        [int(e["id"]) for e in all_enrollments],
        frozenset({"enrollment_id"}),
    )
    session_rows = rows_by_id(
        store,
        "course_sessions",
        [int(mark["session_id"]) for group in marks.values() for mark in group],
    )
    return [
        _decorate_course(
            row,
            member_rows[int(row["instructor_id"])]["code"],
            _decorate_sessions(sessions[int(row["id"])], attendance_counts),
            _decorate_enrollments(
                enrollments[int(row["id"])],
                member_rows,
                invoices,
                marks,
                session_rows,
            ),
        )
        for row in rows
    ]


def get_course(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "courses", ref)
    if row is None:
        raise NotFoundError(f"course not found: {ref}")
    return _decorate_courses(store, [row])[0]


def list_courses(
    store: Store, *, status: str = "", level: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, COURSE_STATUSES, "course status"))
    if level:
        clauses.append("level = ?")
        params.append(require_choice(level, LEVELS, "course level"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM courses{where} ORDER BY code",  # noqa: S608
        tuple(params),
    )
    return _decorate_courses(store, rows)


def add_course(
    store: Store,
    actor: str,
    *,
    code: str,
    title: str,
    instructor_ref: str | int,
    level: str = "beginner",
    capacity: int = 8,
    price_cents: int = 0,
    sessions_count: int = 6,
    clay_included: bool = False,
    glaze_included: bool = False,
    notes: str = "",
) -> dict[str, Any]:
    code = require_code(code, "course code")
    title = require_text(title, "course title")
    level = require_choice(level, LEVELS, "course level")
    require_range(capacity, 1, 100, "capacity")
    require_range(sessions_count, 1, 52, "sessions count")
    if price_cents < 0:
        raise ValidationError("course price must not be negative")
    try:
        with store.write(actor, "class.add", "course", detail={"code": code}):
            instructor = members.require_active(store, instructor_ref)
            if instructor["kind"] not in TEACHER_KINDS:
                raise ValidationError(
                    f"{instructor['code']} is a {instructor['kind']};"
                    " courses are taught by teachers or members"
                )
            cursor = store.conn.execute(
                "INSERT INTO courses (code, title, level, instructor_id,"
                " capacity, price_cents, sessions_count, clay_included,"
                " glaze_included, status, notes, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'open', ?, ?)",
                (
                    code,
                    title,
                    level,
                    instructor["id"],
                    capacity,
                    price_cents,
                    sessions_count,
                    int(clay_included),
                    int(glaze_included),
                    notes.strip(),
                    now_iso(),
                ),
            )
            course_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"course code already exists: {code}"
        ) from exc
    return get_course(store, course_id)


# ---------------------------------------------------------------- sessions


def schedule_session(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    on: str | date,
    start: str | int,
    end: str | int,
    room: str = "studio",
) -> dict[str, Any]:
    when = parse_date(on, "session date")
    start_min = parse_time(start, "start time") if isinstance(start, str) else start
    end_min = parse_time(end, "end time") if isinstance(end, str) else end
    if not 0 <= start_min < end_min <= 24 * 60:
        raise ValidationError("session end must be after its start")
    room = require_text(room, "room")
    with store.write(actor, "class.session_add", "course"):
        course = get_course(store, ref)
        if course["status"] != "open":
            raise TransitionError(
                f"course {course['code']} is {course['status']};"
                " its timetable is closed"
            )
        if int(course["sessions_scheduled"]) >= int(course["sessions_count"]):
            raise ConflictError(
                f"course {course['code']} already has its"
                f" {course['sessions_count']} sessions scheduled"
            )
        clashes = store.all(
            "SELECT s.*, c.code AS course_code, c.instructor_id"
            " AS instructor_id FROM course_sessions s"
            " JOIN courses c ON c.id = s.course_id"
            " WHERE s.session_date = ? AND s.status != 'cancelled'"
            " AND s.start_min < ? AND ? < s.end_min",
            (when.isoformat(), end_min, start_min),
        )
        for clash in clashes:
            if int(clash["course_id"]) == int(course["id"]):
                raise ConflictError(
                    f"course {course['code']} already meets then"
                    f" (session {clash['session_no']})"
                )
            if int(clash["instructor_id"]) == int(course["instructor_id"]):
                raise ConflictError(
                    f"instructor {course['instructor_code']} is teaching"
                    f" {clash['course_code']} at that time"
                )
            if str(clash["room"]).lower() == room.lower():
                raise ConflictError(
                    f"room {room} is taken by {clash['course_code']}" " at that time"
                )
        session_no = (
            int(
                store.one(
                    "SELECT COALESCE(MAX(session_no), 0) AS n"
                    " FROM course_sessions WHERE course_id = ?",
                    (course["id"],),
                )["n"]  # type: ignore[index]
            )
            + 1
        )
        store.conn.execute(
            "INSERT INTO course_sessions (course_id, session_no,"
            " session_date, start_min, end_min, room, status, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, 'scheduled', ?)",
            (
                course["id"],
                session_no,
                when.isoformat(),
                start_min,
                end_min,
                room,
                now_iso(),
            ),
        )
    return get_course(store, int(course["id"]))


def cancel_session(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    session_no: int,
    note: str = "",
) -> dict[str, Any]:
    if not note.strip():
        raise ValidationError("cancelling a session needs a note")
    with store.write(actor, "class.session_cancel", "course"):
        course = get_course(store, ref)
        session = next(
            (s for s in course["sessions"] if int(s["session_no"]) == session_no),
            None,
        )
        if session is None:
            raise NotFoundError(f"course {course['code']} has no session {session_no}")
        if session["status"] != "scheduled" or int(session["attendance_marked"]):
            raise TransitionError(
                f"session {session_no} is {session['status']}; only an"
                " unheld session with no attendance cancels"
            )
        store.conn.execute(
            "UPDATE course_sessions SET status = 'cancelled', note = ?" " WHERE id = ?",
            (note.strip(), session["id"]),
        )
    return get_course(store, int(course["id"]))


# -------------------------------------------------------------- enrollment


def _qualified(store: Store, member_id: int, level: str, waiver_note: str) -> None:
    needed = _PREREQUISITE.get(level)
    if needed is None or waiver_note.strip():
        return
    done = store.one(
        "SELECT e.id FROM course_enrollments e"
        " JOIN courses c ON c.id = e.course_id"
        " WHERE e.member_id = ? AND e.status = 'completed'"
        " AND c.level = ? LIMIT 1",
        (member_id, needed),
    )
    if done is None:
        raise TransitionError(
            f"a {level} course needs a completed {needed} course"
            " first, or a waiver note from the instructor"
        )


def _invoice_enrollment(
    store: Store,
    actor: str,
    course: dict[str, Any],
    enrollment_id: int,
    when: date,
) -> None:
    if int(course["price_cents"]) <= 0:
        return
    if billing.charge_invoice(store, "course_enrollment", enrollment_id):
        return
    member_row = store.one(
        "SELECT member_id FROM course_enrollments WHERE id = ?",
        (enrollment_id,),
    )
    invoice = billing.create_invoice(
        store,
        actor,
        member_ref=int(member_row["member_id"]),  # type: ignore[index]
    )
    included = [
        name
        for name, flag in (
            ("clay", course["clay_included"]),
            ("glaze", course["glaze_included"]),
        )
        if flag
    ]
    billing.add_line(
        store,
        actor,
        invoice_id=int(invoice["id"]),
        description=(
            f"Course {course['code']} {course['title']}"
            + (f" ({' and '.join(included)} included)" if included else "")
        ),
        amount_cents=int(course["price_cents"]),
        source_type="course_enrollment",
        source_id=enrollment_id,
    )
    billing.issue_invoice(store, actor, int(invoice["id"]), issued_on=when)


def enroll(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    member_ref: str | int,
    waiver_note: str = "",
    on: str | date | None = None,
) -> dict[str, Any]:
    when = parse_date(on, "enrollment date") if on else date.today()
    with store.write(actor, "class.enroll", "course"):
        course = get_course(store, ref)
        if course["status"] != "open":
            raise TransitionError(
                f"course {course['code']} is {course['status']};"
                " enrollment is closed"
            )
        member = members.require_active(store, member_ref)
        if int(member["id"]) == int(course["instructor_id"]):
            raise ValidationError("the instructor does not enroll in their course")
        _qualified(store, int(member["id"]), str(course["level"]), waiver_note)
        live = store.one(
            "SELECT id, status FROM course_enrollments"
            " WHERE course_id = ? AND member_id = ?"
            " AND status IN ('enrolled', 'waitlisted')",
            (course["id"], member["id"]),
        )
        if live is not None:
            raise ConflictError(
                f"{member['code']} is already {live['status']}" f" in {course['code']}"
            )
        status = "enrolled" if int(course["seats_left"]) > 0 else "waitlisted"
        cursor = store.conn.execute(
            "INSERT INTO course_enrollments (course_id, member_id, status,"
            " enrolled_on, waiver_note, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (
                course["id"],
                member["id"],
                status,
                when.isoformat(),
                waiver_note.strip(),
                now_iso(),
            ),
        )
        enrollment_id = int(cursor.lastrowid or 0)
        if status == "enrolled":
            _invoice_enrollment(store, actor, course, enrollment_id, when)
    result = get_course(store, int(course["id"]))
    result["enrollment_id"] = enrollment_id
    result["enrollment_status"] = status
    return result


def _settle_cancellation(store: Store, enrollment: dict[str, Any], percent: int) -> int:
    """Void an unpaid fee invoice; refund percent of what was paid."""
    invoice = billing.charge_invoice(store, "course_enrollment", int(enrollment["id"]))
    if invoice is None:
        return 0
    if int(invoice["paid_cents"]) == 0 and invoice["status"] in (
        "draft",
        "issued",
    ):
        store.conn.execute(
            "UPDATE invoices SET status = 'void' WHERE id = ?",
            (invoice["id"],),
        )
        return 0
    return int(invoice["paid_cents"]) * percent // 100


def _promote_waitlist(
    store: Store, actor: str, course: dict[str, Any], when: date
) -> int | None:
    """Seat the first waiting member still active and qualified."""
    fresh = get_course(store, int(course["id"]))
    if int(fresh["seats_left"]) <= 0 or fresh["status"] != "open":
        return None
    for waiting in fresh["enrollments"]:
        if waiting["status"] != "waitlisted":
            continue
        member = members.get_member(store, int(waiting["member_id"]))
        if member["status"] != "active":
            continue
        try:
            _qualified(
                store,
                int(member["id"]),
                str(fresh["level"]),
                str(waiting["waiver_note"]),
            )
        except TransitionError:
            continue
        store.conn.execute(
            "UPDATE course_enrollments SET status = 'enrolled' WHERE id = ?",
            (waiting["id"],),
        )
        _invoice_enrollment(store, actor, fresh, int(waiting["id"]), when)
        return int(waiting["id"])
    return None


def cancel_enrollment(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    member_ref: str | int,
    on: str | date | None = None,
    note: str = "",
) -> dict[str, Any]:
    when = parse_date(on, "cancellation date") if on else date.today()
    with store.write(actor, "class.enrollment_cancel", "course"):
        course = get_course(store, ref)
        member = members.get_member(store, member_ref)
        enrollment = next(
            (
                e
                for e in course["enrollments"]
                if int(e["member_id"]) == int(member["id"])
                and e["status"] in ("enrolled", "waitlisted")
            ),
            None,
        )
        if enrollment is None:
            raise NotFoundError(
                f"{member['code']} holds no live enrollment" f" in {course['code']}"
            )
        was_seated = enrollment["status"] == "enrolled"
        refund = 0
        if was_seated:
            if course["first_session_on"]:
                days = (parse_date(str(course["first_session_on"])) - when).days
            else:
                days = 14  # unscheduled: full-notice tier
            refund = _settle_cancellation(store, enrollment, refund_percent(days))
        store.conn.execute(
            "UPDATE course_enrollments SET status = 'cancelled',"
            " cancelled_on = ?, refund_cents = ?, cancel_note = ?"
            " WHERE id = ?",
            (when.isoformat(), refund, note.strip(), enrollment["id"]),
        )
        promoted = _promote_waitlist(store, actor, course, when) if was_seated else None
    result = get_course(store, int(course["id"]))
    result["refund_cents"] = refund
    result["promoted_enrollment_id"] = promoted
    return result


def cancel_course(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    on: str | date | None = None,
    note: str = "",
) -> dict[str, Any]:
    if not note.strip():
        raise ValidationError("cancelling a course needs a note")
    when = parse_date(on, "cancellation date") if on else date.today()
    with store.write(actor, "class.cancel", "course"):
        course = get_course(store, ref)
        if course["status"] != "open":
            raise TransitionError(f"course {course['code']} is {course['status']}")
        refunded = 0
        for enrollment in course["enrollments"]:
            if enrollment["status"] not in ("enrolled", "waitlisted"):
                continue
            refund = (
                _settle_cancellation(store, enrollment, 100)
                if enrollment["status"] == "enrolled"
                else 0
            )
            refunded += refund
            store.conn.execute(
                "UPDATE course_enrollments SET status = 'cancelled',"
                " cancelled_on = ?, refund_cents = ?, cancel_note = ?"
                " WHERE id = ?",
                (when.isoformat(), refund, note.strip(), enrollment["id"]),
            )
        store.conn.execute(
            "UPDATE course_sessions SET status = 'cancelled', note = ?"
            " WHERE course_id = ? AND status = 'scheduled'",
            (note.strip(), course["id"]),
        )
        store.conn.execute(
            "UPDATE courses SET status = 'cancelled', notes = ? WHERE id = ?",
            (note.strip(), course["id"]),
        )
    result = get_course(store, int(course["id"]))
    result["refunded_cents"] = refunded
    return result


# -------------------------------------------------------------- attendance


def mark_attendance(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    session_no: int,
    member_ref: str | int,
    mark: str = "present",
    on: str | date | None = None,
) -> dict[str, Any]:
    mark = require_choice(mark, ATTENDANCE, "attendance mark")
    with store.write(actor, "class.attendance", "course"):
        course = get_course(store, ref)
        if course["status"] != "open":
            raise TransitionError(f"course {course['code']} is {course['status']}")
        session = next(
            (s for s in course["sessions"] if int(s["session_no"]) == session_no),
            None,
        )
        if session is None:
            raise NotFoundError(f"course {course['code']} has no session {session_no}")
        if session["status"] == "cancelled":
            raise TransitionError(f"session {session_no} was cancelled")
        when = parse_date(on, "attendance date") if on else date.today()
        if when < parse_date(str(session["session_date"])):
            raise ValidationError("attendance cannot be marked before the session date")
        member = members.get_member(store, member_ref)
        enrollment = next(
            (
                e
                for e in course["enrollments"]
                if int(e["member_id"]) == int(member["id"])
                and e["status"] == "enrolled"
            ),
            None,
        )
        if enrollment is None:
            raise TransitionError(
                f"{member['code']} is not enrolled in {course['code']};"
                " only seated students are marked"
            )
        store.conn.execute(
            "INSERT INTO course_attendance (session_id, enrollment_id,"
            " mark, marked_on, created_at) VALUES (?, ?, ?, ?, ?)"
            " ON CONFLICT (session_id, enrollment_id)"
            " DO UPDATE SET mark = excluded.mark,"
            " marked_on = excluded.marked_on",
            (session["id"], enrollment["id"], mark, when.isoformat(), now_iso()),
        )
        store.conn.execute(
            "UPDATE course_sessions SET status = 'held' WHERE id = ?",
            (session["id"],),
        )
    return get_course(store, int(course["id"]))


def attendance_percent_tenths(enrollment: dict[str, Any], sessions_count: int) -> int:
    if sessions_count <= 0:
        return 0
    return int(enrollment["attendance_half_sessions"]) * 1000 // (sessions_count * 2)


def complete_course(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    on: str | date | None = None,
) -> dict[str, Any]:
    when = parse_date(on, "completion date") if on else date.today()
    with store.write(actor, "class.complete", "course"):
        course = get_course(store, ref)
        if course["status"] != "open":
            raise TransitionError(f"course {course['code']} is {course['status']}")
        if int(course["sessions_scheduled"]) < int(course["sessions_count"]):
            raise TransitionError(
                f"course {course['code']} has"
                f" {course['sessions_scheduled']} of"
                f" {course['sessions_count']} sessions scheduled;"
                " schedule the rest (or cancel the course) first"
            )
        if course["last_session_on"] and when < parse_date(
            str(course["last_session_on"])
        ):
            raise TransitionError(
                f"course {course['code']} runs until"
                f" {course['last_session_on']}; it cannot complete before"
            )
        completed = incomplete = 0
        for enrollment in course["enrollments"]:
            if enrollment["status"] == "waitlisted":
                store.conn.execute(
                    "UPDATE course_enrollments SET status = 'cancelled',"
                    " cancelled_on = ?, cancel_note = ? WHERE id = ?",
                    (
                        when.isoformat(),
                        "course completed; seat never opened",
                        enrollment["id"],
                    ),
                )
                continue
            if enrollment["status"] != "enrolled":
                continue
            percent = attendance_percent_tenths(
                enrollment, int(course["sessions_count"])
            )
            status = "completed" if percent >= COMPLETION_PERCENT * 10 else "incomplete"
            if status == "completed":
                completed += 1
            else:
                incomplete += 1
            store.conn.execute(
                "UPDATE course_enrollments SET status = ? WHERE id = ?",
                (status, enrollment["id"]),
            )
        store.conn.execute(
            "UPDATE course_sessions SET status = 'held'"
            " WHERE course_id = ? AND status = 'scheduled'",
            (course["id"],),
        )
        store.conn.execute(
            "UPDATE courses SET status = 'completed' WHERE id = ?",
            (course["id"],),
        )
    result = get_course(store, int(course["id"]))
    result["completed_count"] = completed
    result["incomplete_count"] = incomplete
    return result


# ----------------------------------------------------------------- reports


def roster(store: Store, ref: str | int) -> dict[str, Any]:
    course = get_course(store, ref)
    for enrollment in course["enrollments"]:
        enrollment["attendance_percent_tenths"] = attendance_percent_tenths(
            enrollment, int(course["sessions_count"])
        )
    return course


def fill_report(store: Store) -> list[dict[str, Any]]:
    return [
        {
            "code": course["code"],
            "title": course["title"],
            "level": course["level"],
            "status": course["status"],
            "capacity": course["capacity"],
            "enrolled": course["enrolled"],
            "waitlisted": course["waitlisted"],
            "seats_left": course["seats_left"],
            "fill_percent_tenths": course["fill_percent_tenths"],
            "first_session_on": course["first_session_on"],
        }
        for course in list_courses(store)
    ]


def instructor_schedule(
    store: Store,
    instructor_ref: str | int,
    *,
    on: str | date | None = None,
) -> list[dict[str, Any]]:
    instructor = members.get_member(store, instructor_ref)
    when = parse_date(on, "report date") if on else date.today()
    rows = store.all(
        "SELECT s.*, c.code AS course_code, c.title AS title"
        " FROM course_sessions s JOIN courses c ON c.id = s.course_id"
        " WHERE c.instructor_id = ? AND s.status = 'scheduled'"
        " AND s.session_date >= ?"
        " ORDER BY s.session_date, s.start_min",
        (instructor["id"], when.isoformat()),
    )
    for row in rows:
        row["instructor_code"] = instructor["code"]
        row["starts"] = format_time(int(row["start_min"]))
        row["ends"] = format_time(int(row["end_min"]))
    return rows


def revenue_summary(store: Store) -> list[dict[str, Any]]:
    rows = []
    for course in list_courses(store):
        invoiced = sum(
            int(course["price_cents"])
            for e in course["enrollments"]
            if e["invoice_id"] is not None
        )
        rows.append(
            {
                "code": course["code"],
                "status": course["status"],
                "enrolled": course["enrolled"],
                "invoiced_cents": invoiced,
                "revenue_cents": course["revenue_cents"],
                "refunded_cents": course["refunded_cents"],
                "net_cents": int(course["revenue_cents"])
                - int(course["refunded_cents"]),
            }
        )
    return rows


def classes_summary(store: Store) -> dict[str, Any]:
    courses = list_courses(store)
    by_status: dict[str, int] = {}
    by_level: dict[str, int] = {}
    for course in courses:
        by_status[str(course["status"])] = by_status.get(str(course["status"]), 0) + 1
        by_level[str(course["level"])] = by_level.get(str(course["level"]), 0) + 1
    revenue = revenue_summary(store)
    return {
        "courses": len(courses),
        "by_status": by_status,
        "by_level": by_level,
        "enrolled": sum(int(c["enrolled"]) for c in courses),
        "waitlisted": sum(int(c["waitlisted"]) for c in courses),
        "completed_students": sum(
            1 for c in courses for e in c["enrollments"] if e["status"] == "completed"
        ),
        "revenue_cents": sum(int(r["revenue_cents"]) for r in revenue),
        "refunded_cents": sum(int(r["refunded_cents"]) for r in revenue),
        "net_cents": sum(int(r["net_cents"]) for r in revenue),
    }
