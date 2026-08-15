"""Volunteer program: studio help that earns studio credit.

Every studio runs partly on goodwill — kiln unloading, glaze-room
tidying, open-day door duty, market stalls. Kilnly makes that
goodwill legible and fair:

- A volunteer is an active member enrolled with stated skills.
  Kiln-adjacent roles (kiln loading, firing watch) additionally
  need a live operator certificate on the day of the shift, not
  just on the day they signed up; a lapsed certificate blocks
  the signup and the completion alike.
- Shifts are posted with a role, a window, a slot count and a
  credit rate per hour. Signups respect the slots, the skill,
  the volunteer's own calendar (no overlapping shifts) and a
  weekly hours cap, because volunteer burnout helps nobody.
- Attendance is recorded as actual minutes, never more than an
  hour past the posted window. Completed minutes earn studio
  credit at the shift rate into a ledger; the balance is always
  the ledger sum. Credit expires after six months — the expiry
  sweep lapses it oldest first — and redemption issues a gift
  card derived from the redemption, never twice.
- Reliability is tracked without drama: a no-show or a same-day
  cancellation is a strike, three strikes suspend the volunteer
  from new signups until reinstated, and cancelling more than a
  day ahead is always free. The unfilled-shift report names
  posted shifts still short of hands inside the next fortnight.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from typing import Any

from . import giftcards, members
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

ROLES = (
    "kiln_loading",
    "firing_watch",
    "glaze_room",
    "studio_tidy",
    "front_desk",
    "market_stall",
    "garden",
    "photography",
)
CERT_ROLES = ("kiln_loading", "firing_watch")
VOLUNTEER_STATUSES = ("active", "suspended", "left")
SHIFT_STATUSES = ("open", "completed", "cancelled")
SIGNUP_STATUSES = ("signed_up", "completed", "no_show", "cancelled")
WEEKLY_CAP_MINUTES = 12 * 60
MAX_STRIKES = 3
CREDIT_VALID_DAYS = 180
DEFAULT_RATE_CENTS = 1000  # $10 of studio credit per hour


def _decorate_volunteer(
    row: dict[str, Any],
    member_code: Any,
    signups: list[dict[str, Any]],
    ledger: list[dict[str, Any]],
    balance: dict[str, Any] | None,
) -> dict[str, Any]:
    completed = [s for s in signups if s["status"] == "completed"]
    return {
        **row,
        "member_code": member_code,
        "skills": [s for s in str(row["skills"]).split(",") if s],
        "signups": signups,
        "ledger": ledger,
        "credit_balance_cents": int((balance or {}).get("total") or 0),
        "hours_minutes": sum(int(s["actual_minutes"]) for s in completed),
        "shifts_completed": len(completed),
        "no_shows": sum(1 for s in signups if s["status"] == "no_show"),
    }


def _decorate_volunteers(
    store: Store, rows: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    ids = [int(row["id"]) for row in rows]
    member_rows = rows_by_id(store, "members", [int(r["member_id"]) for r in rows])
    signups: dict[int, list[dict[str, Any]]] = {key: [] for key in ids}
    if ids:
        marks = ", ".join("?" for _ in ids)
        for signup in store.all(
            "SELECT s.*, sh.code AS shift_code, sh.role, sh.shift_on,"  # noqa: S608
            " sh.start_minutes, sh.duration_minutes"
            " FROM volunteer_signups s"
            " JOIN volunteer_shifts sh ON sh.id = s.shift_id"
            f" WHERE s.volunteer_id IN ({marks})"
            " ORDER BY sh.shift_on, sh.start_minutes",
            tuple(ids),
        ):
            signups[int(signup["volunteer_id"])].append(signup)
    ledger = grouped_rows(
        store,
        "volunteer_credit_ledger",
        "volunteer_id",
        ids,
        frozenset({"volunteer_id"}),
    )
    balances = aggregates_by_parent(
        store,
        "volunteer_credit_ledger",
        "volunteer_id",
        {"total": "COALESCE(SUM(amount_cents), 0)"},
        ids,
        allowed_columns=frozenset({"volunteer_id"}),
    )
    return [
        _decorate_volunteer(
            row,
            member_rows[int(row["member_id"])]["code"],
            signups[int(row["id"])],
            ledger[int(row["id"])],
            balances.get(int(row["id"])),
        )
        for row in rows
    ]


def get_volunteer(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "volunteers", ref)
    if row is None:
        raise NotFoundError(f"volunteer not found: {ref}")
    return _decorate_volunteers(store, [row])[0]


def list_volunteers(store: Store, *, status: str = "") -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, VOLUNTEER_STATUSES, "volunteer status"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM volunteers{where} ORDER BY id",  # noqa: S608
        tuple(params),
    )
    return _decorate_volunteers(store, rows)


def _has_live_cert(store: Store, member_id: int, on: date) -> bool:
    row = store.one(
        "SELECT id FROM operator_certs WHERE member_id = ?"
        " AND status = 'active' AND issued_on <= ? AND expires_on >= ?"
        " AND level IN ('operator', 'instructor')",
        (member_id, on.isoformat(), on.isoformat()),
    )
    return row is not None


def enroll(
    store: Store,
    actor: str,
    *,
    code: str,
    member_ref: str | int,
    skills: str,
    on: str | date | None = None,
    notes: str = "",
) -> dict[str, Any]:
    code = require_code(code, "volunteer code")
    enrolled = parse_date(on, "enrol date") if on else date.today()
    skill_list = [s.strip().lower() for s in skills.split(",") if s.strip()]
    if not skill_list:
        raise ValidationError("a volunteer needs at least one skill")
    for skill in skill_list:
        require_choice(skill, ROLES, "volunteer skill")
    try:
        with store.write(actor, "volunteer.enroll", "volunteer", detail={"code": code}):
            member = members.require_active(store, member_ref)
            existing = store.one(
                "SELECT code, status FROM volunteers WHERE member_id = ?"
                " AND status != 'left'",
                (member["id"],),
            )
            if existing is not None:
                raise ConflictError(
                    f"{member['code']} is already volunteer"
                    f" {existing['code']} ({existing['status']})"
                )
            cursor = store.conn.execute(
                "INSERT INTO volunteers (code, member_id, skills, status,"
                " enrolled_on, notes, created_at) VALUES (?, ?, ?,"
                " 'active', ?, ?, ?)",
                (
                    code,
                    member["id"],
                    ",".join(sorted(set(skill_list))),
                    enrolled.isoformat(),
                    notes.strip(),
                    now_iso(),
                ),
            )
            volunteer_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"volunteer code already exists: {code}"
        ) from exc
    return get_volunteer(store, volunteer_id)


def change_status(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    action: str,
    on: str | date | None = None,
) -> dict[str, Any]:
    action = require_choice(
        action, ("suspend", "reinstate", "leave"), "volunteer action"
    )
    when = parse_date(on, "action date") if on else date.today()
    with store.write(actor, f"volunteer.{action}", "volunteer"):
        volunteer = get_volunteer(store, ref)
        allowed = {
            "suspend": ("active",),
            "reinstate": ("suspended",),
            "leave": ("active", "suspended"),
        }[action]
        if volunteer["status"] not in allowed:
            raise TransitionError(f"cannot {action} a {volunteer['status']} volunteer")
        target = {
            "suspend": "suspended",
            "reinstate": "active",
            "leave": "left",
        }[action]
        strikes = 0 if action == "reinstate" else int(volunteer["strikes"])
        store.conn.execute(
            "UPDATE volunteers SET status = ?, strikes = ?,"
            " status_on = ? WHERE id = ?",
            (target, strikes, when.isoformat(), volunteer["id"]),
        )
    return get_volunteer(store, ref)


def _decorate_shift(
    row: dict[str, Any], signups: list[dict[str, Any]]
) -> dict[str, Any]:
    live = [s for s in signups if s["status"] in ("signed_up", "completed")]
    return {
        **row,
        "starts_at": format_time(int(row["start_minutes"])),
        "ends_at": format_time(
            int(row["start_minutes"]) + int(row["duration_minutes"])
        ),
        "signups": signups,
        "filled": len(live),
        "open_slots": max(0, int(row["slots"]) - len(live)),
        "credit_earned_cents": sum(int(s["credit_cents"]) for s in signups),
    }


def _decorate_shifts(store: Store, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    ids = [int(row["id"]) for row in rows]
    signups: dict[int, list[dict[str, Any]]] = {key: [] for key in ids}
    if ids:
        marks = ", ".join("?" for _ in ids)
        for signup in store.all(
            "SELECT s.*, v.code AS volunteer_code"  # noqa: S608
            " FROM volunteer_signups s"
            " JOIN volunteers v ON v.id = s.volunteer_id"
            f" WHERE s.shift_id IN ({marks}) ORDER BY s.id",
            tuple(ids),
        ):
            signups[int(signup["shift_id"])].append(signup)
    return [_decorate_shift(row, signups[int(row["id"])]) for row in rows]


def get_shift(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "volunteer_shifts", ref)
    if row is None:
        raise NotFoundError(f"shift not found: {ref}")
    return _decorate_shifts(store, [row])[0]


def list_shifts(
    store: Store, *, status: str = "", role: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, SHIFT_STATUSES, "shift status"))
    if role:
        clauses.append("role = ?")
        params.append(require_choice(role, ROLES, "shift role"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM volunteer_shifts{where}"  # noqa: S608
        " ORDER BY shift_on, start_minutes",
        tuple(params),
    )
    return _decorate_shifts(store, rows)


def post_shift(
    store: Store,
    actor: str,
    *,
    code: str,
    role: str,
    shift_on: str | date,
    starts_at: str = "09:00",
    duration_minutes: int = 180,
    slots: int = 2,
    rate_cents_per_hour: int = DEFAULT_RATE_CENTS,
    posted_on: str | date | None = None,
    notes: str = "",
) -> dict[str, Any]:
    code = require_code(code, "shift code")
    role = require_choice(role, ROLES, "shift role")
    day = parse_date(shift_on, "shift date")
    posted = parse_date(posted_on, "posted date") if posted_on else date.today()
    if day < posted:
        raise ValidationError("cannot post a shift in the past")
    start = parse_time(starts_at, "start time")
    require_range(duration_minutes, 30, 720, "duration minutes")
    if start + duration_minutes > 24 * 60:
        raise ValidationError("a shift cannot run past midnight")
    require_range(slots, 1, 20, "slots")
    if rate_cents_per_hour < 0:
        raise ValidationError("credit rate must not be negative")
    try:
        with store.write(actor, "volunteer.shift_post", "shift"):
            cursor = store.conn.execute(
                "INSERT INTO volunteer_shifts (code, role, shift_on,"
                " start_minutes, duration_minutes, slots,"
                " rate_cents_per_hour, status, posted_on, notes,"
                " created_at) VALUES (?, ?, ?, ?, ?, ?, ?, 'open', ?,"
                " ?, ?)",
                (
                    code,
                    role,
                    day.isoformat(),
                    start,
                    duration_minutes,
                    slots,
                    rate_cents_per_hour,
                    posted.isoformat(),
                    notes.strip(),
                    now_iso(),
                ),
            )
            shift_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(exc, f"shift code already exists: {code}") from exc
    return get_shift(store, shift_id)


def _week_minutes(store: Store, volunteer_id: int, day: date) -> int:
    monday = day - timedelta(days=day.weekday())
    sunday = monday + timedelta(days=6)
    row = store.one(
        "SELECT COALESCE(SUM(sh.duration_minutes), 0) AS total"
        " FROM volunteer_signups s"
        " JOIN volunteer_shifts sh ON sh.id = s.shift_id"
        " WHERE s.volunteer_id = ? AND s.status IN"
        " ('signed_up', 'completed')"
        " AND sh.shift_on BETWEEN ? AND ?",
        (volunteer_id, monday.isoformat(), sunday.isoformat()),
    )
    return int(row["total"]) if row else 0


def sign_up(
    store: Store,
    actor: str,
    shift_ref: str | int,
    *,
    volunteer_ref: str | int,
    on: str | date | None = None,
) -> dict[str, Any]:
    signed = parse_date(on, "signup date") if on else date.today()
    try:
        with store.write(actor, "volunteer.signup", "shift"):
            shift = get_shift(store, shift_ref)
            volunteer = get_volunteer(store, volunteer_ref)
            if shift["status"] != "open":
                raise TransitionError(f"shift {shift['code']} is {shift['status']}")
            if volunteer["status"] != "active":
                raise TransitionError(
                    f"volunteer {volunteer['code']} is"
                    f" {volunteer['status']} and cannot sign up"
                )
            day = parse_date(str(shift["shift_on"]))
            if signed > day:
                raise ValidationError("cannot sign up after the shift day")
            if shift["role"] not in volunteer["skills"]:
                raise ValidationError(
                    f"{volunteer['code']} has no {shift['role']} skill"
                )
            if shift["role"] in CERT_ROLES and not _has_live_cert(
                store, int(volunteer["member_id"]), day
            ):
                raise TransitionError(
                    f"{shift['role']} needs a live operator certificate"
                    f" on {shift['shift_on']}"
                )
            if int(shift["open_slots"]) <= 0:
                raise ConflictError(f"shift {shift['code']} is full")
            start = int(shift["start_minutes"])
            end = start + int(shift["duration_minutes"])
            for other in volunteer["signups"]:
                if other["status"] not in ("signed_up", "completed"):
                    continue
                if other["shift_on"] != shift["shift_on"]:
                    continue
                other_start = int(other["start_minutes"])
                other_end = other_start + int(other["duration_minutes"])
                if start < other_end and other_start < end:
                    raise ConflictError(
                        f"{volunteer['code']} already works shift"
                        f" {other['shift_code']} at that time"
                    )
            if (
                _week_minutes(store, int(volunteer["id"]), day)
                + int(shift["duration_minutes"])
                > WEEKLY_CAP_MINUTES
            ):
                raise ValidationError(
                    f"weekly cap of {WEEKLY_CAP_MINUTES // 60} volunteer"
                    " hours would be exceeded"
                )
            store.conn.execute(
                "INSERT INTO volunteer_signups (shift_id, volunteer_id,"
                " status, signed_up_on, created_at) VALUES (?, ?,"
                " 'signed_up', ?, ?)",
                (shift["id"], volunteer["id"], signed.isoformat(), now_iso()),
            )
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, "that volunteer is already signed up for this shift"
        ) from exc
    return get_shift(store, shift_ref)


def _strike(store: Store, volunteer_id: int) -> int:
    row = store.one("SELECT strikes FROM volunteers WHERE id = ?", (volunteer_id,))
    strikes = int(row["strikes"]) + 1 if row else 1
    status = "suspended" if strikes >= MAX_STRIKES else None
    if status:
        store.conn.execute(
            "UPDATE volunteers SET strikes = ?, status = 'suspended'"
            " WHERE id = ? AND status = 'active'",
            (strikes, volunteer_id),
        )
    else:
        store.conn.execute(
            "UPDATE volunteers SET strikes = ? WHERE id = ?",
            (strikes, volunteer_id),
        )
    return strikes


def cancel_signup(
    store: Store,
    actor: str,
    shift_ref: str | int,
    *,
    volunteer_ref: str | int,
    on: str | date | None = None,
) -> dict[str, Any]:
    cancelled = parse_date(on, "cancel date") if on else date.today()
    with store.write(actor, "volunteer.signup_cancel", "shift"):
        shift = get_shift(store, shift_ref)
        volunteer = get_volunteer(store, volunteer_ref)
        signup = store.one(
            "SELECT * FROM volunteer_signups WHERE shift_id = ?"
            " AND volunteer_id = ? AND status = 'signed_up'",
            (shift["id"], volunteer["id"]),
        )
        if signup is None:
            raise NotFoundError(
                f"{volunteer['code']} is not signed up for {shift['code']}"
            )
        store.conn.execute(
            "UPDATE volunteer_signups SET status = 'cancelled'" " WHERE id = ?",
            (signup["id"],),
        )
        # Same-day (or later) cancellation is a strike; earlier is free.
        if cancelled >= parse_date(str(shift["shift_on"])):
            _strike(store, int(volunteer["id"]))
    return get_shift(store, shift_ref)


def record_attendance(
    store: Store,
    actor: str,
    shift_ref: str | int,
    *,
    volunteer_ref: str | int,
    outcome: str = "completed",
    actual_minutes: int = 0,
    on: str | date | None = None,
) -> dict[str, Any]:
    outcome = require_choice(outcome, ("completed", "no_show"), "attendance outcome")
    recorded = parse_date(on, "record date") if on else date.today()
    with store.write(actor, "volunteer.attendance", "shift"):
        shift = get_shift(store, shift_ref)
        volunteer = get_volunteer(store, volunteer_ref)
        signup = store.one(
            "SELECT * FROM volunteer_signups WHERE shift_id = ?"
            " AND volunteer_id = ? AND status = 'signed_up'",
            (shift["id"], volunteer["id"]),
        )
        if signup is None:
            raise NotFoundError(
                f"{volunteer['code']} has no live signup for" f" {shift['code']}"
            )
        day = parse_date(str(shift["shift_on"]))
        if recorded < day:
            raise ValidationError("attendance cannot predate the shift")
        if outcome == "no_show":
            if actual_minutes:
                raise ValidationError("a no-show worked no minutes")
            store.conn.execute(
                "UPDATE volunteer_signups SET status = 'no_show'" " WHERE id = ?",
                (signup["id"],),
            )
            _strike(store, int(volunteer["id"]))
        else:
            minutes = actual_minutes or int(shift["duration_minutes"])
            require_range(
                minutes,
                15,
                int(shift["duration_minutes"]) + 60,
                "actual minutes",
            )
            if shift["role"] in CERT_ROLES and not _has_live_cert(
                store, int(volunteer["member_id"]), day
            ):
                raise TransitionError(
                    f"{shift['role']} needs a live operator certificate"
                    f" on {shift['shift_on']}"
                )
            credit = minutes * int(shift["rate_cents_per_hour"]) // 60
            store.conn.execute(
                "UPDATE volunteer_signups SET status = 'completed',"
                " actual_minutes = ?, credit_cents = ? WHERE id = ?",
                (minutes, credit, signup["id"]),
            )
            if credit:
                store.conn.execute(
                    "INSERT INTO volunteer_credit_ledger (volunteer_id,"
                    " kind, amount_cents, shift_id, expires_on,"
                    " on_date, created_at) VALUES (?, 'earn', ?, ?, ?,"
                    " ?, ?)",
                    (
                        volunteer["id"],
                        credit,
                        shift["id"],
                        (day + timedelta(days=CREDIT_VALID_DAYS)).isoformat(),
                        day.isoformat(),
                        now_iso(),
                    ),
                )
        remaining = store.one(
            "SELECT COUNT(*) AS n FROM volunteer_signups"
            " WHERE shift_id = ? AND status = 'signed_up'",
            (shift["id"],),
        )
        if remaining is not None and int(remaining["n"]) == 0:
            store.conn.execute(
                "UPDATE volunteer_shifts SET status = 'completed'"
                " WHERE id = ? AND status = 'open'",
                (shift["id"],),
            )
    return get_shift(store, shift_ref)


def cancel_shift(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    reason: str,
    on: str | date | None = None,
) -> dict[str, Any]:
    reason = require_text(reason, "cancellation reason")
    cancelled = parse_date(on, "cancel date") if on else date.today()
    with store.write(actor, "volunteer.shift_cancel", "shift"):
        shift = get_shift(store, ref)
        if shift["status"] != "open":
            raise TransitionError(f"cannot cancel a {shift['status']} shift")
        if any(s["status"] == "completed" for s in shift["signups"]):
            raise TransitionError(
                "a shift with recorded attendance cannot be cancelled"
            )
        store.conn.execute(
            "UPDATE volunteer_signups SET status = 'cancelled'"
            " WHERE shift_id = ? AND status = 'signed_up'",
            (shift["id"],),
        )
        store.conn.execute(
            "UPDATE volunteer_shifts SET status = 'cancelled',"
            " cancel_reason = ?, cancelled_on = ? WHERE id = ?",
            (reason, cancelled.isoformat(), shift["id"]),
        )
    return get_shift(store, ref)


def redeem_credit(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    amount_cents: int,
    on: str | date | None = None,
) -> dict[str, Any]:
    if amount_cents <= 0:
        raise ValidationError("redemption must be positive")
    redeemed = parse_date(on, "redeem date") if on else date.today()
    with store.write(actor, "volunteer.redeem", "volunteer"):
        volunteer = get_volunteer(store, ref)
        if volunteer["status"] == "left":
            raise TransitionError("a volunteer who left cannot redeem")
        balance = int(volunteer["credit_balance_cents"])
        if amount_cents > balance:
            raise ValidationError(
                f"credit balance is {balance} cents;" f" cannot redeem {amount_cents}"
            )
        cursor = store.conn.execute(
            "INSERT INTO volunteer_credit_ledger (volunteer_id, kind,"
            " amount_cents, on_date, created_at) VALUES (?, 'redeem',"
            " ?, ?, ?)",
            (volunteer["id"], -amount_cents, redeemed.isoformat(), now_iso()),
        )
        ledger_id = int(cursor.lastrowid or 0)
        card = giftcards.issue_card(
            store,
            actor,
            code=f"VOL-{ledger_id:05d}",
            amount_cents=amount_cents,
            recipient=str(volunteer["member_code"]),
            issued_on=redeemed,
        )
        store.conn.execute(
            "UPDATE volunteer_credit_ledger SET gift_card_code = ?" " WHERE id = ?",
            (card["code"], ledger_id),
        )
    result = get_volunteer(store, ref)
    result["gift_card_code"] = f"VOL-{ledger_id:05d}"
    return result


def expire_credit(
    store: Store, actor: str, *, on: str | date | None = None
) -> dict[str, Any]:
    sweep = parse_date(on, "sweep date") if on else date.today()
    expired_cents = 0
    volunteers_touched = 0
    with store.write(actor, "volunteer.expire_credit", "volunteer"):
        for volunteer in list_volunteers(store):
            # FIFO: redemptions consume the oldest earnings first, so
            # what remains of an expired earning is what lapses.
            earns = [row for row in volunteer["ledger"] if row["kind"] == "earn"]
            spent = -sum(
                int(row["amount_cents"])
                for row in volunteer["ledger"]
                if row["kind"] in ("redeem", "expire")
            )
            lapsed = 0
            for earn in earns:
                amount = int(earn["amount_cents"])
                consumed = min(amount, spent)
                spent -= consumed
                remaining = amount - consumed
                if (
                    remaining > 0
                    and earn["expires_on"]
                    and parse_date(str(earn["expires_on"])) < sweep
                ):
                    lapsed += remaining
            if lapsed:
                store.conn.execute(
                    "INSERT INTO volunteer_credit_ledger (volunteer_id,"
                    " kind, amount_cents, on_date, created_at) VALUES"
                    " (?, 'expire', ?, ?, ?)",
                    (
                        volunteer["id"],
                        -lapsed,
                        sweep.isoformat(),
                        now_iso(),
                    ),
                )
                expired_cents += lapsed
                volunteers_touched += 1
    return {
        "expired_cents": expired_cents,
        "volunteers": volunteers_touched,
        "on": sweep.isoformat(),
    }


def unfilled_shifts(
    store: Store, *, on: str | date | None = None, days: int = 14
) -> list[dict[str, Any]]:
    start = parse_date(on, "report date") if on else date.today()
    require_range(days, 1, 90, "days")
    out = []
    for shift in list_shifts(store, status="open"):
        day = parse_date(str(shift["shift_on"]))
        if (
            start <= day <= start + timedelta(days=days)
            and int(shift["open_slots"]) > 0
        ):
            out.append({**shift, "days_until": (day - start).days})
    return out


def hours_by_role(store: Store) -> list[dict[str, Any]]:
    return store.all(
        "SELECT sh.role, COUNT(*) AS shifts,"
        " COALESCE(SUM(s.actual_minutes), 0) AS minutes,"
        " COALESCE(SUM(s.credit_cents), 0) AS credit_cents"
        " FROM volunteer_signups s"
        " JOIN volunteer_shifts sh ON sh.id = s.shift_id"
        " WHERE s.status = 'completed' GROUP BY sh.role"
        " ORDER BY minutes DESC"
    )


def volunteer_summary(store: Store, *, on: str | date | None = None) -> dict[str, Any]:
    report = parse_date(on, "report date") if on else date.today()
    volunteers = list_volunteers(store)
    by_status: dict[str, int] = {}
    for volunteer in volunteers:
        by_status[str(volunteer["status"])] = (
            by_status.get(str(volunteer["status"]), 0) + 1
        )
    shifts = list_shifts(store)
    return {
        "volunteers": len(volunteers),
        "by_status": by_status,
        "shifts": len(shifts),
        "open_shifts": sum(1 for s in shifts if s["status"] == "open"),
        "unfilled_14d": len(unfilled_shifts(store, on=report)),
        "hours_minutes": sum(int(v["hours_minutes"]) for v in volunteers),
        "credit_liability_cents": sum(
            int(v["credit_balance_cents"]) for v in volunteers
        ),
        "strikes": sum(int(v["strikes"]) for v in volunteers),
    }
