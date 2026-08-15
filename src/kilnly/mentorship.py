"""Apprenticeship and mentorship: learning the craft one to one.

Classes teach a room; mentorship pairs one apprentice with one
mentor for a term of months, with a fee, a skill checklist and
somebody accountable for both. The rules are the program's real
ones:

- A mentor must be an active member who is a teacher, holds a
  live instructor-level operator certificate, or has been a
  member for at least two years. An apprentice is an active
  member with no other live mentorship, and a mentor carries at
  most their stated capacity of apprentices at once.
- The monthly fee is invoiced to the apprentice exactly once per
  period, the way residencies bill: the first period at the
  start, each later period when the previous one closes, so a
  period can never be billed twice. The mentor's stipend is a
  stated share of every period fee, accrued as periods bill and
  paid out against that accrual, never ahead of it.
- Skill milestones are seeded at the start — core skills every
  apprentice must show, electives for depth — and only the
  apprentice's own mentor may sign one off. Safety comes before
  the kiln room: kiln loading and firing basics stay locked
  until studio safety is signed.
- Mentor hours are logged per session with a weekly cap, so the
  hours total behind a completion means steady contact rather
  than one heroic weekend backfilled at the end.
- A progress review is due every month; the overdue report names
  pairs whose last review (or start) is more than five weeks
  old. Completion requires every core milestone signed and the
  minimum mentor hours logged. Leaving early refunds the unused
  slice of the current period's fee and claws the stipend share
  of that slice back out of the accrual.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from typing import Any

from . import billing, certifications, members
from .errors import (
    ConflictError,
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .layaway import add_months
from .store import (
    Store,
    aggregates_by_parent,
    grouped_rows,
    lookup_code_or_id,
    rows_by_id,
)
from .values import (
    now_iso,
    parse_date,
    parse_tenths,
    require_choice,
    require_code,
    require_range,
    require_text,
)

STATUSES = ("active", "completed", "exited")
CORE_MILESTONES = (
    "studio_safety",
    "clay_prep",
    "centering",
    "throwing_forms",
    "trimming",
    "glazing",
    "kiln_loading",
    "firing_basics",
)
ELECTIVE_MILESTONES = (
    "surface_decoration",
    "glaze_chemistry",
    "large_forms",
    "production_throwing",
)
MILESTONES = CORE_MILESTONES + ELECTIVE_MILESTONES
# Milestones that stay locked until another is signed first.
PREREQUISITES = {
    "kiln_loading": "studio_safety",
    "firing_basics": "kiln_loading",
    "glaze_chemistry": "glazing",
    "production_throwing": "throwing_forms",
}
MENTOR_TENURE_DAYS = 730
DEFAULT_CAPACITY = 3
DEFAULT_STIPEND_TENTHS = 500  # 50.0% of the fee reaches the mentor
WEEKLY_HOURS_CAP_MINUTES = 600  # 10 mentor hours per pair per week
REVIEW_INTERVAL_DAYS = 30
REVIEW_OVERDUE_DAYS = 35
MIN_HOURS_PER_MONTH = 10


def _decorate_rows(store: Store, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Decorate mentorship rows, batch-fetching every child collection."""
    ids = [int(row["id"]) for row in rows]
    member_rows = rows_by_id(
        store,
        "members",
        [int(row["mentor_id"]) for row in rows]
        + [int(row["apprentice_id"]) for row in rows],
    )
    milestones_by_id = grouped_rows(
        store,
        "mentorship_milestones",
        "mentorship_id",
        ids,
        frozenset({"mentorship_id"}),
    )
    periods_by_id = grouped_rows(
        store,
        "mentorship_periods",
        "mentorship_id",
        ids,
        frozenset({"mentorship_id"}),
    )
    reviews_by_id = grouped_rows(
        store,
        "mentorship_reviews",
        "mentorship_id",
        ids,
        frozenset({"mentorship_id"}),
    )
    hours_by_id = aggregates_by_parent(
        store,
        "mentorship_hours",
        "mentorship_id",
        {"total": "COALESCE(SUM(minutes), 0)"},
        ids,
        allowed_columns=frozenset({"mentorship_id"}),
    )
    decorated = []
    for row in rows:
        # grouped_rows orders by id; restore each collection's order.
        milestones = sorted(
            milestones_by_id[int(row["id"])],
            key=lambda m: (-int(m["core"]), int(m["id"])),
        )
        periods = sorted(
            periods_by_id[int(row["id"])], key=lambda period: int(period["seq"])
        )
        reviews = sorted(
            reviews_by_id[int(row["id"])],
            key=lambda review: (str(review["reviewed_on"]), int(review["id"])),
        )
        core = [m for m in milestones if m["core"]]
        core_signed = [m for m in core if m["signed_on"]]
        hours = int((hours_by_id.get(int(row["id"])) or {}).get("total") or 0)
        stipend_accrued = sum(int(period["stipend_cents"]) for period in periods)
        decorated.append(
            {
                **row,
                "mentor_code": member_rows[int(row["mentor_id"])]["code"],
                "apprentice_code": member_rows[int(row["apprentice_id"])]["code"],
                "milestones": milestones,
                "periods": periods,
                "reviews": reviews,
                "core_signed": len(core_signed),
                "core_total": len(core),
                "elective_signed": len(
                    [m for m in milestones if not m["core"] and m["signed_on"]]
                ),
                "progress_tenths": (
                    len(core_signed) * 1000 // len(core) if core else 1000
                ),
                "hours_minutes": hours,
                "min_hours_minutes": int(row["min_hours"]) * 60,
                "fees_billed_cents": sum(
                    int(period["fee_cents"]) for period in periods
                ),
                "stipend_accrued_cents": stipend_accrued,
                "stipend_owed_cents": stipend_accrued - int(row["stipend_paid_cents"]),
                "current_period": next(
                    (period for period in periods if period["status"] == "open"),
                    None,
                ),
                "last_review_on": reviews[-1]["reviewed_on"] if reviews else None,
                "ready_to_complete": (
                    len(core_signed) == len(core)
                    and hours >= int(row["min_hours"]) * 60
                ),
            }
        )
    return decorated


def get_mentorship(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "mentorships", ref)
    if row is None:
        raise NotFoundError(f"mentorship not found: {ref}")
    return _decorate_rows(store, [row])[0]


def list_mentorships(
    store: Store,
    *,
    status: str = "",
    mentor_ref: str = "",
    apprentice_ref: str = "",
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, STATUSES, "mentorship status"))
    if mentor_ref:
        clauses.append("mentor_id = ?")
        params.append(int(members.get_member(store, mentor_ref)["id"]))
    if apprentice_ref:
        clauses.append("apprentice_id = ?")
        params.append(int(members.get_member(store, apprentice_ref)["id"]))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM mentorships{where} ORDER BY started_on, id",  # noqa: S608
        tuple(params),
    )
    return _decorate_rows(store, rows)


def mentor_eligible(store: Store, member: dict[str, Any], on: date) -> tuple[bool, str]:
    """Teacher, instructor certificate, or two years a member."""
    if member["kind"] == "teacher":
        return True, "teacher"
    certs = certifications.list_certs(
        store, status="active", member_ref=str(member["id"])
    )
    for cert in certs:
        if cert["level"] == "instructor" and parse_date(str(cert["expires_on"])) >= on:
            return True, "instructor certificate"
    tenure = (on - parse_date(str(member["joined_on"]))).days
    if tenure >= MENTOR_TENURE_DAYS:
        return True, f"member for {tenure} days"
    return False, (
        f"member for {tenure} days; a mentor is a teacher, holds an"
        f" instructor certificate, or has {MENTOR_TENURE_DAYS} days"
        " of membership"
    )


def _invoice_period(
    store: Store,
    actor: str,
    mentorship: dict[str, Any],
    period_id: int,
    seq: int,
    fee_cents: int,
    on: date,
) -> None:
    if fee_cents <= 0:
        return
    invoice = billing.create_invoice(
        store, actor, member_ref=int(mentorship["apprentice_id"])
    )
    billing.add_line(
        store,
        actor,
        invoice_id=int(invoice["id"]),
        description=(
            f"Mentorship {mentorship['code']} period {seq}"
            f" with {mentorship['mentor_code']}"
        ),
        amount_cents=fee_cents,
        source_type="mentorship_period",
        source_id=period_id,
    )
    billing.issue_invoice(store, actor, int(invoice["id"]), issued_on=on)
    store.conn.execute(
        "UPDATE mentorship_periods SET invoice_id = ? WHERE id = ?",
        (invoice["id"], period_id),
    )


def _start_period(
    store: Store,
    actor: str,
    mentorship_id: int,
    *,
    seq: int,
    starts_on: date,
) -> int:
    row = store.one("SELECT * FROM mentorships WHERE id = ?", (mentorship_id,))
    if row is None:
        raise NotFoundError(f"mentorship not found: {mentorship_id}")
    ends_on = add_months(starts_on, 1) - timedelta(days=1)
    fee = int(row["monthly_fee_cents"])
    stipend = fee * int(row["stipend_tenths"]) // 1000
    cursor = store.conn.execute(
        "INSERT INTO mentorship_periods (mentorship_id, seq, starts_on,"
        " ends_on, fee_cents, stipend_cents, status, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, 'open', ?)",
        (
            mentorship_id,
            seq,
            starts_on.isoformat(),
            ends_on.isoformat(),
            fee,
            stipend,
            now_iso(),
        ),
    )
    period_id = int(cursor.lastrowid or 0)
    mentor_code = members.get_member(store, int(row["mentor_id"]))["code"]
    _invoice_period(
        store,
        actor,
        {**row, "mentor_code": mentor_code},
        period_id,
        seq,
        fee,
        starts_on,
    )
    return period_id


def start_mentorship(
    store: Store,
    actor: str,
    *,
    code: str,
    mentor_ref: str | int,
    apprentice_ref: str | int,
    monthly_fee_cents: int = 0,
    planned_months: int = 6,
    capacity: int = DEFAULT_CAPACITY,
    stipend: float | None = None,
    min_hours: int = 0,
    started_on: str | date | None = None,
    notes: str = "",
) -> dict[str, Any]:
    code = require_code(code, "mentorship code")
    if monthly_fee_cents < 0:
        raise ValidationError("monthly fee must not be negative")
    require_range(planned_months, 1, 36, "planned months")
    require_range(capacity, 1, 10, "mentor capacity")
    stipend_tenths = (
        DEFAULT_STIPEND_TENTHS
        if stipend is None
        else parse_tenths(stipend, "stipend share")
    )
    require_range(stipend_tenths, 0, 1000, "stipend share")
    if min_hours < 0:
        raise ValidationError("minimum hours must not be negative")
    min_hours = min_hours or planned_months * MIN_HOURS_PER_MONTH
    started = parse_date(started_on, "start date") if started_on else date.today()
    planned_end = add_months(started, planned_months) - timedelta(days=1)
    try:
        with store.write(
            actor, "mentorship.start", "mentorship", detail={"code": code}
        ):
            mentor = members.require_active(store, mentor_ref)
            apprentice = members.require_active(store, apprentice_ref)
            if int(mentor["id"]) == int(apprentice["id"]):
                raise ValidationError("a member cannot mentor themselves")
            eligible, why = mentor_eligible(store, mentor, started)
            if not eligible:
                raise TransitionError(f"{mentor['code']} cannot mentor yet: {why}")
            live_apprentice = store.one(
                "SELECT code FROM mentorships WHERE apprentice_id = ?"
                " AND status = 'active'",
                (apprentice["id"],),
            )
            if live_apprentice is not None:
                raise ConflictError(
                    f"{apprentice['code']} already has live mentorship"
                    f" {live_apprentice['code']}"
                )
            load = store.one(
                "SELECT COUNT(*) AS n FROM mentorships"
                " WHERE mentor_id = ? AND status = 'active'",
                (mentor["id"],),
            )
            if load is not None and int(load["n"]) >= capacity:
                raise ConflictError(
                    f"mentor {mentor['code']} is at capacity"
                    f" ({capacity} apprentices)"
                )
            cursor = store.conn.execute(
                "INSERT INTO mentorships (code, mentor_id, apprentice_id,"
                " status, monthly_fee_cents, planned_months, capacity,"
                " stipend_tenths, min_hours, started_on, planned_end_on,"
                " notes, created_at)"
                " VALUES (?, ?, ?, 'active', ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    code,
                    mentor["id"],
                    apprentice["id"],
                    monthly_fee_cents,
                    planned_months,
                    capacity,
                    stipend_tenths,
                    min_hours,
                    started.isoformat(),
                    planned_end.isoformat(),
                    notes.strip(),
                    now_iso(),
                ),
            )
            mentorship_id = int(cursor.lastrowid or 0)
            for name in MILESTONES:
                store.conn.execute(
                    "INSERT INTO mentorship_milestones (mentorship_id,"
                    " name, core) VALUES (?, ?, ?)",
                    (mentorship_id, name, int(name in CORE_MILESTONES)),
                )
            _start_period(store, actor, mentorship_id, seq=1, starts_on=started)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"mentorship code already exists: {code}"
        ) from exc
    return get_mentorship(store, mentorship_id)


def _require_active(row: dict[str, Any], action: str) -> None:
    if row["status"] != "active":
        raise TransitionError(
            f"mentorship {row['code']} is {row['status']}; it cannot" f" {action}"
        )


def _require_mentor(
    store: Store, row: dict[str, Any], mentor_ref: str | int
) -> dict[str, Any]:
    signer = members.get_member(store, mentor_ref)
    if int(signer["id"]) != int(row["mentor_id"]):
        raise ConflictError(
            f"only mentor {row['mentor_code']} may sign off"
            f" {row['code']}; {signer['code']} is not the mentor"
        )
    return signer


def sign_milestone(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    milestone: str,
    mentor_ref: str | int,
    on: str | date | None = None,
    note: str = "",
) -> dict[str, Any]:
    """The pair's own mentor signs a skill off, prerequisites first."""
    milestone = require_choice(milestone, MILESTONES, "milestone")
    when = parse_date(on, "sign-off date") if on else date.today()
    with store.write(actor, "mentorship.sign", "mentorship"):
        row = get_mentorship(store, ref)
        _require_active(row, "sign milestones")
        _require_mentor(store, row, mentor_ref)
        if when < parse_date(str(row["started_on"])):
            raise ValidationError("sign-off date is before the start")
        entry = next(m for m in row["milestones"] if m["name"] == milestone)
        if entry["signed_on"]:
            raise ConflictError(
                f"{milestone} was already signed on {entry['signed_on']}"
            )
        prerequisite = PREREQUISITES.get(milestone)
        if prerequisite:
            needed = next(m for m in row["milestones"] if m["name"] == prerequisite)
            if not needed["signed_on"]:
                raise TransitionError(f"{milestone} needs {prerequisite} signed first")
        store.conn.execute(
            "UPDATE mentorship_milestones SET signed_on = ?,"
            " signed_by = ?, note = ? WHERE id = ?",
            (when.isoformat(), row["mentor_code"], note.strip(), entry["id"]),
        )
    return get_mentorship(store, int(row["id"]))


def log_hours(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    minutes: int,
    on: str | date | None = None,
    note: str = "",
) -> dict[str, Any]:
    """Log a mentor session; the pair's week is capped at ten hours."""
    require_range(minutes, 15, 480, "session minutes")
    when = parse_date(on, "session date") if on else date.today()
    with store.write(actor, "mentorship.hours", "mentorship"):
        row = get_mentorship(store, ref)
        _require_active(row, "log hours")
        if when < parse_date(str(row["started_on"])):
            raise ValidationError("session date is before the start")
        week_start = when - timedelta(days=when.weekday())
        week_end = week_start + timedelta(days=6)
        used = store.one(
            "SELECT COALESCE(SUM(minutes), 0) AS total"
            " FROM mentorship_hours WHERE mentorship_id = ?"
            " AND logged_on BETWEEN ? AND ?",
            (row["id"], week_start.isoformat(), week_end.isoformat()),
        )
        already = int(used["total"]) if used else 0
        if already + minutes > WEEKLY_HOURS_CAP_MINUTES:
            raise ConflictError(
                f"weekly mentor cap is {WEEKLY_HOURS_CAP_MINUTES}"
                f" minutes; {already} already logged that week"
            )
        store.conn.execute(
            "INSERT INTO mentorship_hours (mentorship_id, logged_on,"
            " minutes, note, created_at) VALUES (?, ?, ?, ?, ?)",
            (row["id"], when.isoformat(), minutes, note.strip(), now_iso()),
        )
    return get_mentorship(store, int(row["id"]))


def record_review(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    mentor_ref: str | int,
    note: str,
    on: str | date | None = None,
) -> dict[str, Any]:
    note = require_text(note, "review note")
    when = parse_date(on, "review date") if on else date.today()
    with store.write(actor, "mentorship.review", "mentorship"):
        row = get_mentorship(store, ref)
        _require_active(row, "record reviews")
        _require_mentor(store, row, mentor_ref)
        if when < parse_date(str(row["started_on"])):
            raise ValidationError("review date is before the start")
        store.conn.execute(
            "INSERT INTO mentorship_reviews (mentorship_id, reviewed_on,"
            " note, core_signed, hours_minutes, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (
                row["id"],
                when.isoformat(),
                note,
                row["core_signed"],
                row["hours_minutes"],
                now_iso(),
            ),
        )
    return get_mentorship(store, int(row["id"]))


def close_period(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    on: str | date | None = None,
) -> dict[str, Any]:
    """Close the open period and bill the next, if the term has one."""
    when = parse_date(on, "close date") if on else date.today()
    with store.write(actor, "mentorship.close_period", "mentorship"):
        row = get_mentorship(store, ref)
        _require_active(row, "close periods")
        current = row["current_period"]
        if current is None:
            raise TransitionError(f"mentorship {row['code']} has no open period")
        if when < parse_date(str(current["ends_on"])):
            raise TransitionError(
                f"period {current['seq']} runs to {current['ends_on']};"
                " it cannot close early"
            )
        store.conn.execute(
            "UPDATE mentorship_periods SET status = 'closed',"
            " closed_on = ? WHERE id = ?",
            (when.isoformat(), current["id"]),
        )
        if int(current["seq"]) < int(row["planned_months"]):
            _start_period(
                store,
                actor,
                int(row["id"]),
                seq=int(current["seq"]) + 1,
                starts_on=parse_date(str(current["ends_on"])) + timedelta(days=1),
            )
    return get_mentorship(store, int(row["id"]))


def pay_stipend(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    amount_cents: int,
    on: str | date | None = None,
) -> dict[str, Any]:
    """Pay the mentor against stipend already accrued, never ahead."""
    if amount_cents <= 0:
        raise ValidationError("stipend payment must be positive")
    when = parse_date(on, "payment date") if on else date.today()
    with store.write(actor, "mentorship.stipend", "mentorship"):
        row = get_mentorship(store, ref)
        if amount_cents > int(row["stipend_owed_cents"]):
            raise ConflictError(
                f"stipend owed on {row['code']} is"
                f" {row['stipend_owed_cents']} cents; cannot pay ahead"
                " of accrual"
            )
        store.conn.execute(
            "UPDATE mentorships SET stipend_paid_cents ="
            " stipend_paid_cents + ? WHERE id = ?",
            (amount_cents, row["id"]),
        )
        _ = when
    return get_mentorship(store, int(row["id"]))


def complete_mentorship(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    on: str | date | None = None,
    note: str = "",
) -> dict[str, Any]:
    """Complete once every core skill is signed and hours are met."""
    when = parse_date(on, "completion date") if on else date.today()
    with store.write(actor, "mentorship.complete", "mentorship"):
        row = get_mentorship(store, ref)
        _require_active(row, "complete")
        unsigned = [
            m["name"] for m in row["milestones"] if m["core"] and not m["signed_on"]
        ]
        if unsigned:
            raise TransitionError("core milestones unsigned: " + ", ".join(unsigned))
        if int(row["hours_minutes"]) < int(row["min_hours_minutes"]):
            raise TransitionError(
                f"mentor hours {row['hours_minutes']} of"
                f" {row['min_hours_minutes']} minutes minimum"
            )
        if row["current_period"] is not None:
            store.conn.execute(
                "UPDATE mentorship_periods SET status = 'closed',"
                " closed_on = ? WHERE id = ?",
                (when.isoformat(), row["current_period"]["id"]),
            )
        store.conn.execute(
            "UPDATE mentorships SET status = 'completed',"
            " ended_on = ?, end_note = ? WHERE id = ?",
            (when.isoformat(), note.strip(), row["id"]),
        )
    return get_mentorship(store, int(row["id"]))


def exit_mentorship(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    reason: str,
    on: str | date | None = None,
) -> dict[str, Any]:
    """Leave early: refund the unused slice of the current period."""
    reason = require_text(reason, "exit reason")
    when = parse_date(on, "exit date") if on else date.today()
    with store.write(actor, "mentorship.exit", "mentorship"):
        row = get_mentorship(store, ref)
        _require_active(row, "exit")
        if when < parse_date(str(row["started_on"])):
            raise ValidationError("exit date is before the start")
        refund_cents = 0
        current = row["current_period"]
        if current is not None:
            starts = parse_date(str(current["starts_on"]))
            ends = parse_date(str(current["ends_on"]))
            if when < ends:
                span = (ends - starts).days + 1
                unused = (ends - max(when, starts)).days
                refund_cents = int(current["fee_cents"]) * unused // span
                clawback = refund_cents * int(row["stipend_tenths"]) // 1000
                store.conn.execute(
                    "UPDATE mentorship_periods SET stipend_cents ="
                    " stipend_cents - ? WHERE id = ?",
                    (clawback, current["id"]),
                )
            store.conn.execute(
                "UPDATE mentorship_periods SET status = 'closed',"
                " closed_on = ? WHERE id = ?",
                (when.isoformat(), current["id"]),
            )
        store.conn.execute(
            "UPDATE mentorships SET status = 'exited', ended_on = ?,"
            " end_note = ?, refund_cents = ? WHERE id = ?",
            (when.isoformat(), reason, refund_cents, row["id"]),
        )
    return get_mentorship(store, int(row["id"]))


def overdue_reviews(
    store: Store, *, on: str | date | None = None
) -> list[dict[str, Any]]:
    """Active pairs whose last review (or start) is over five weeks old."""
    when = parse_date(on, "report date") if on else date.today()
    rows = []
    for row in list_mentorships(store, status="active"):
        anchor = parse_date(str(row["last_review_on"] or row["started_on"]))
        days = (when - anchor).days
        if days > REVIEW_OVERDUE_DAYS:
            rows.append(
                {
                    "code": row["code"],
                    "mentor_code": row["mentor_code"],
                    "apprentice_code": row["apprentice_code"],
                    "last_review_on": row["last_review_on"],
                    "days_since_review": days,
                    "next_review_due_on": (
                        anchor + timedelta(days=REVIEW_INTERVAL_DAYS)
                    ).isoformat(),
                }
            )
    return sorted(rows, key=lambda r: -int(r["days_since_review"]))


def mentor_load(store: Store) -> list[dict[str, Any]]:
    """Per-mentor apprentice count, hours and stipend owed."""
    buckets: dict[str, dict[str, Any]] = {}
    for row in list_mentorships(store):
        bucket = buckets.setdefault(
            str(row["mentor_code"]),
            {
                "mentor_code": row["mentor_code"],
                "active_apprentices": 0,
                "completed": 0,
                "exited": 0,
                "hours_minutes": 0,
                "stipend_owed_cents": 0,
            },
        )
        if row["status"] == "active":
            bucket["active_apprentices"] += 1
        elif row["status"] == "completed":
            bucket["completed"] += 1
        else:
            bucket["exited"] += 1
        bucket["hours_minutes"] += int(row["hours_minutes"])
        bucket["stipend_owed_cents"] += int(row["stipend_owed_cents"])
    return sorted(buckets.values(), key=lambda b: str(b["mentor_code"]))


def progress_report(store: Store) -> list[dict[str, Any]]:
    """Milestone and hours progress for every active pair."""
    rows = []
    for row in list_mentorships(store, status="active"):
        rows.append(
            {
                "code": row["code"],
                "mentor_code": row["mentor_code"],
                "apprentice_code": row["apprentice_code"],
                "core_signed": row["core_signed"],
                "core_total": row["core_total"],
                "elective_signed": row["elective_signed"],
                "progress_tenths": row["progress_tenths"],
                "hours_minutes": row["hours_minutes"],
                "min_hours_minutes": row["min_hours_minutes"],
                "planned_end_on": row["planned_end_on"],
                "ready_to_complete": row["ready_to_complete"],
            }
        )
    return rows


def mentorship_summary(store: Store, *, on: str | date | None = None) -> dict[str, Any]:
    rows = list_mentorships(store)
    by_status: dict[str, int] = {}
    for row in rows:
        by_status[str(row["status"])] = by_status.get(str(row["status"]), 0) + 1
    return {
        "mentorships": len(rows),
        "by_status": by_status,
        "active_pairs": by_status.get("active", 0),
        "fees_billed_cents": sum(int(r["fees_billed_cents"]) for r in rows),
        "stipend_owed_cents": sum(int(r["stipend_owed_cents"]) for r in rows),
        "refunded_cents": sum(int(r["refund_cents"]) for r in rows),
        "hours_minutes": sum(int(r["hours_minutes"]) for r in rows),
        "overdue_reviews": len(overdue_reviews(store, on=on)),
        "mentors": len(mentor_load(store)),
    }
