"""Membership plans and monthly dues.

A plan is what the studio sells by the month: a price, included
wheel/bench minutes, shelf and firing discount rates, and guest
passes. A membership binds one member to one plan from a start
date; it may freeze (travel, injury, a kiln-room closure) for at
most a quarter, change plan, or end. Only one live membership per
member — two overlapping plans is how a member gets billed twice
for the same month and the studio argues about it for a year.

Dues are generated per calendar period (YYYY-MM) and prorated by
the days the membership was actually live and unfrozen in that
month, so joining mid-month, freezing for a trip or leaving early
all price honestly. A fully frozen month still gets a charge row,
waived at zero, so the statement shows the month was considered
rather than forgotten. Each period's charge exists exactly once
per membership and invoices exactly once through the billing
core's sourced lines; waiving a due charge needs a reason, because
free months are a decision, not an accident.
"""

from __future__ import annotations

import calendar
import re
import sqlite3
from datetime import date, timedelta
from typing import Any

from . import billing, members
from .errors import (
    KilnlyError,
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
    now_iso,
    parse_date,
    parse_tenths,
    require_choice,
    require_code,
    require_text,
)

PLAN_STATUSES = ("active", "retired")
MEMBERSHIP_STATUSES = ("active", "frozen", "ended")
CHARGE_STATUSES = ("due", "invoiced", "waived")
MAX_FREEZE_DAYS = 92
_PERIOD_RE = re.compile(r"^(\d{4})-(\d{2})$")


def parse_period(period: str) -> tuple[date, date]:
    """First and last day of a YYYY-MM billing period."""
    match = _PERIOD_RE.match((period or "").strip())
    if not match:
        raise ValidationError(f"period must be YYYY-MM: {period!r}")
    year, month = int(match.group(1)), int(match.group(2))
    if not 1 <= month <= 12:
        raise ValidationError(f"period month out of range: {period!r}")
    last = calendar.monthrange(year, month)[1]
    return date(year, month, 1), date(year, month, last)


def period_of(day: date) -> str:
    return f"{day.year:04d}-{day.month:02d}"


def add_plan(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    monthly_cents: int,
    included_minutes: int = 0,
    shelf_discount: float = 0.0,
    firing_discount: float = 0.0,
    guest_passes: int = 0,
) -> dict[str, Any]:
    code = require_code(code, "plan code")
    name = require_text(name, "plan name")
    if monthly_cents < 0:
        raise ValidationError("monthly price must not be negative")
    if included_minutes < 0:
        raise ValidationError("included minutes must not be negative")
    if guest_passes < 0:
        raise ValidationError("guest passes must not be negative")
    shelf_tenths = parse_tenths(shelf_discount, "shelf discount")
    firing_tenths = parse_tenths(firing_discount, "firing discount")
    for label, tenths in (
        ("shelf discount", shelf_tenths),
        ("firing discount", firing_tenths),
    ):
        if not 0 <= tenths <= 900:
            raise ValidationError(f"{label} must be 0-90%")
    try:
        with store.write(actor, "plan.add", "plan", detail={"code": code}):
            cursor = store.conn.execute(
                "INSERT INTO membership_plans (code, name, monthly_cents,"
                " included_minutes, shelf_discount_tenths,"
                " firing_discount_tenths, guest_passes, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    code,
                    name,
                    monthly_cents,
                    included_minutes,
                    shelf_tenths,
                    firing_tenths,
                    guest_passes,
                    now_iso(),
                ),
            )
            plan_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(exc, f"plan code already exists: {code}") from exc
    return get_plan(store, plan_id)


def _decorate_plan_rows(
    store: Store, rows: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    live = aggregates_by_parent(
        store,
        "memberships",
        "plan_id",
        {"live_memberships": "COUNT(*)"},
        [int(row["id"]) for row in rows],
        allowed_columns=frozenset({"plan_id"}),
        where="status != ?",
        params=("ended",),
    )
    return [
        {
            **row,
            "live_memberships": int(
                (live.get(int(row["id"])) or {}).get("live_memberships") or 0
            ),
        }
        for row in rows
    ]


def get_plan(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "membership_plans", ref)
    if row is None:
        raise NotFoundError(f"membership plan not found: {ref}")
    return _decorate_plan_rows(store, [row])[0]


def list_plans(store: Store, *, status: str = "") -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, PLAN_STATUSES, "plan status"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM membership_plans{where} ORDER BY monthly_cents, code",  # noqa: S608
        tuple(params),
    )
    return _decorate_plan_rows(store, rows)


def retire_plan(store: Store, actor: str, ref: str | int) -> dict[str, Any]:
    """Retire a plan for new enrolments; live members keep their terms."""
    with store.write(actor, "plan.retire", "plan"):
        plan = get_plan(store, ref)
        if plan["status"] == "retired":
            raise TransitionError(f"plan {plan['code']} is already retired")
        store.conn.execute(
            "UPDATE membership_plans SET status = 'retired' WHERE id = ?",
            (plan["id"],),
        )
    return get_plan(store, plan["id"])


def _decorate_rows(store: Store, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Decorate membership rows, batch-fetching members, plans, freezes."""
    member_rows = rows_by_id(store, "members", [int(row["member_id"]) for row in rows])
    plan_rows = rows_by_id(
        store, "membership_plans", [int(row["plan_id"]) for row in rows]
    )
    freezes = grouped_rows(
        store,
        "membership_freezes",
        "membership_id",
        [int(row["id"]) for row in rows],
        frozenset({"membership_id"}),
    )
    return [
        {
            **row,
            "member_code": member_rows[int(row["member_id"])]["code"],
            "plan_code": plan_rows[int(row["plan_id"])]["code"],
            "monthly_cents": plan_rows[int(row["plan_id"])]["monthly_cents"],
            "freezes": freezes[int(row["id"])],
        }
        for row in rows
    ]


def get_membership(store: Store, membership_id: int) -> dict[str, Any]:
    row = store.one("SELECT * FROM memberships WHERE id = ?", (membership_id,))
    if row is None:
        raise NotFoundError(f"membership not found: {membership_id}")
    return _decorate_rows(store, [row])[0]


def live_membership(store: Store, member_ref: str | int) -> dict[str, Any] | None:
    member = members.get_member(store, member_ref)
    row = store.one(
        "SELECT * FROM memberships WHERE member_id = ? AND status != 'ended'",
        (member["id"],),
    )
    return _decorate_rows(store, [row])[0] if row else None


def list_memberships(
    store: Store, *, status: str = "", plan_ref: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, MEMBERSHIP_STATUSES, "status"))
    if plan_ref:
        clauses.append("plan_id = ?")
        params.append(get_plan(store, plan_ref)["id"])
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM memberships{where} ORDER BY id",  # noqa: S608
        tuple(params),
    )
    return _decorate_rows(store, rows)


def enrol(
    store: Store,
    actor: str,
    *,
    member_ref: str | int,
    plan_ref: str | int,
    starts_on: str | date | None = None,
) -> dict[str, Any]:
    starts = parse_date(starts_on, "start date") if starts_on else date.today()
    try:
        with store.write(actor, "membership.enrol", "membership"):
            member = members.require_active(store, member_ref)
            plan = get_plan(store, plan_ref)
            if plan["status"] != "active":
                raise TransitionError(
                    f"plan {plan['code']} is retired; no new enrolments"
                )
            existing = live_membership(store, int(member["id"]))
            if existing is not None:
                raise TransitionError(
                    f"member {member['code']} already has a live"
                    f" membership (#{existing['id']}, plan"
                    f" {existing['plan_code']}); end or change it first"
                )
            cursor = store.conn.execute(
                "INSERT INTO memberships (member_id, plan_id, status,"
                " starts_on, created_at) VALUES (?, ?, 'active', ?, ?)",
                (member["id"], plan["id"], starts.isoformat(), now_iso()),
            )
            membership_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, "member already has a live membership"
        ) from exc
    return get_membership(store, membership_id)


def freeze_membership(
    store: Store,
    actor: str,
    membership_id: int,
    *,
    from_on: str | date | None = None,
    until_on: str | date,
    reason: str = "",
) -> dict[str, Any]:
    """Freeze dues and entitlements for a bounded window."""
    starts = parse_date(from_on, "freeze start") if from_on else date.today()
    until = parse_date(until_on, "freeze end")
    if until <= starts:
        raise ValidationError("freeze end must be after the freeze start")
    if (until - starts).days > MAX_FREEZE_DAYS:
        raise ValidationError(
            f"a freeze may last at most {MAX_FREEZE_DAYS} days;"
            " end the membership for a longer break"
        )
    with store.write(actor, "membership.freeze", "membership", membership_id):
        membership = get_membership(store, membership_id)
        if membership["status"] != "active":
            raise TransitionError(
                f"only an active membership can freeze, not" f" {membership['status']}"
            )
        if starts < parse_date(str(membership["starts_on"])):
            raise ValidationError("freeze starts before the membership does")
        store.conn.execute(
            "INSERT INTO membership_freezes (membership_id, from_on,"
            " planned_until_on, reason, created_at) VALUES (?, ?, ?, ?, ?)",
            (
                membership_id,
                starts.isoformat(),
                until.isoformat(),
                reason.strip(),
                now_iso(),
            ),
        )
        store.conn.execute(
            "UPDATE memberships SET status = 'frozen' WHERE id = ?",
            (membership_id,),
        )
    return get_membership(store, membership_id)


def unfreeze_membership(
    store: Store,
    actor: str,
    membership_id: int,
    *,
    on: str | date | None = None,
) -> dict[str, Any]:
    """Return from a freeze, early or at the planned end."""
    when = parse_date(on, "unfreeze date") if on else date.today()
    with store.write(actor, "membership.unfreeze", "membership", membership_id):
        membership = get_membership(store, membership_id)
        if membership["status"] != "frozen":
            raise TransitionError(f"membership is {membership['status']}, not frozen")
        open_freeze = [f for f in membership["freezes"] if f["actual_until_on"] is None]
        if not open_freeze:  # pragma: no cover - status implies a freeze
            raise KilnlyError("frozen membership has no open freeze")
        freeze = open_freeze[-1]
        if when <= parse_date(str(freeze["from_on"])):
            raise ValidationError("unfreeze date must be after the freeze start")
        # Coming back late does not extend the freeze past its plan:
        # dues resume from the planned end either way.
        actual_until = min(when, parse_date(str(freeze["planned_until_on"])))
        store.conn.execute(
            "UPDATE membership_freezes SET actual_until_on = ? WHERE id = ?",
            (actual_until.isoformat(), freeze["id"]),
        )
        store.conn.execute(
            "UPDATE memberships SET status = 'active' WHERE id = ?",
            (membership_id,),
        )
    return get_membership(store, membership_id)


def end_membership(
    store: Store,
    actor: str,
    membership_id: int,
    *,
    on: str | date | None = None,
) -> dict[str, Any]:
    when = parse_date(on, "end date") if on else date.today()
    with store.write(actor, "membership.end", "membership", membership_id):
        membership = get_membership(store, membership_id)
        if membership["status"] == "ended":
            raise TransitionError("membership has already ended")
        if when < parse_date(str(membership["starts_on"])):
            raise ValidationError("end date is before the start date")
        for freeze in membership["freezes"]:
            if freeze["actual_until_on"] is None:
                actual = max(
                    parse_date(str(freeze["from_on"])) + timedelta(days=1),
                    min(when, parse_date(str(freeze["planned_until_on"]))),
                )
                store.conn.execute(
                    "UPDATE membership_freezes SET actual_until_on = ?" " WHERE id = ?",
                    (actual.isoformat(), freeze["id"]),
                )
        store.conn.execute(
            "UPDATE memberships SET status = 'ended', ends_on = ?" " WHERE id = ?",
            (when.isoformat(), membership_id),
        )
    return get_membership(store, membership_id)


def change_plan(
    store: Store,
    actor: str,
    membership_id: int,
    *,
    plan_ref: str | int,
    on: str | date | None = None,
) -> dict[str, Any]:
    """Move a live membership to another active plan.

    A due (uninvoiced) charge for the current period is dropped so
    it regenerates at the new rate; an invoiced charge blocks the
    change until the next period, because billed dues are not
    rewritten by a plan change.
    """
    when = parse_date(on, "change date") if on else date.today()
    with store.write(actor, "membership.change_plan", "membership", membership_id):
        membership = get_membership(store, membership_id)
        if membership["status"] == "ended":
            raise TransitionError("an ended membership cannot change plan")
        plan = get_plan(store, plan_ref)
        if plan["status"] != "active":
            raise TransitionError(f"plan {plan['code']} is retired")
        if int(plan["id"]) == int(membership["plan_id"]):
            raise TransitionError(f"membership is already on plan {plan['code']}")
        period = period_of(when)
        charge = store.one(
            "SELECT * FROM membership_charges WHERE membership_id = ?"
            " AND period = ?",
            (membership_id, period),
        )
        if charge is not None and charge["status"] == "invoiced":
            raise TransitionError(
                f"{period} dues are already invoiced; the plan change"
                " takes effect next period"
            )
        if charge is not None and charge["status"] == "due":
            store.conn.execute(
                "DELETE FROM membership_charges WHERE id = ?", (charge["id"],)
            )
        store.conn.execute(
            "UPDATE memberships SET plan_id = ? WHERE id = ?",
            (plan["id"], membership_id),
        )
    return get_membership(store, membership_id)


def _active_days(membership: dict[str, Any], first: date, last: date) -> int:
    """Live, unfrozen days of a membership inside [first, last]."""
    starts = max(first, parse_date(str(membership["starts_on"])))
    ends = last
    if membership["ends_on"]:
        ends = min(ends, parse_date(str(membership["ends_on"])))
    if ends < starts:
        return 0
    days = (ends - starts).days + 1
    for freeze in membership["freezes"]:
        frozen_from = max(starts, parse_date(str(freeze["from_on"])))
        freeze_end = freeze["actual_until_on"] or freeze["planned_until_on"]
        # Frozen days are [from_on, until_on): dues resume on until_on.
        frozen_until = min(ends + timedelta(days=1), parse_date(str(freeze_end)))
        if frozen_until > frozen_from:
            days -= (frozen_until - frozen_from).days
    return max(days, 0)


def _decorate_charge_rows(
    store: Store, rows: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Decorate charge rows, batch-fetching memberships and invoices.

    Invoice balance is lines minus payments, exactly as
    billing.get_invoice computes it, but summed for every invoice
    in two GROUP BY queries instead of one get_invoice per charge.
    """
    membership_rows = rows_by_id(
        store, "memberships", [int(row["membership_id"]) for row in rows]
    )
    member_rows = rows_by_id(
        store,
        "members",
        [int(row["member_id"]) for row in membership_rows.values()],
    )
    plan_rows = rows_by_id(
        store,
        "membership_plans",
        [int(row["plan_id"]) for row in membership_rows.values()],
    )
    invoice_ids = [
        int(row["invoice_id"]) for row in rows if row["invoice_id"] is not None
    ]
    invoice_rows = rows_by_id(store, "invoices", invoice_ids)
    line_totals = aggregates_by_parent(
        store,
        "invoice_lines",
        "invoice_id",
        {"total_cents": "COALESCE(SUM(amount_cents), 0)"},
        invoice_ids,
        allowed_columns=frozenset({"invoice_id"}),
    )
    payment_totals = aggregates_by_parent(
        store,
        "payments",
        "invoice_id",
        {"paid_cents": "COALESCE(SUM(amount_cents), 0)"},
        invoice_ids,
        allowed_columns=frozenset({"invoice_id"}),
    )
    decorated = []
    for row in rows:
        membership = membership_rows[int(row["membership_id"])]
        invoice_status = None
        invoice_balance = None
        if row["invoice_id"] is not None:
            invoice_id = int(row["invoice_id"])
            invoice_status = invoice_rows[invoice_id]["status"]
            invoice_balance = int(
                (line_totals.get(invoice_id) or {}).get("total_cents") or 0
            ) - int((payment_totals.get(invoice_id) or {}).get("paid_cents") or 0)
        decorated.append(
            {
                **row,
                "member_code": member_rows[int(membership["member_id"])]["code"],
                "plan_code": plan_rows[int(membership["plan_id"])]["code"],
                "invoice_status": invoice_status,
                "invoice_balance_cents": invoice_balance,
            }
        )
    return decorated


def get_charge(store: Store, charge_id: int) -> dict[str, Any]:
    row = store.one("SELECT * FROM membership_charges WHERE id = ?", (charge_id,))
    if row is None:
        raise NotFoundError(f"membership charge not found: {charge_id}")
    return _decorate_charge_rows(store, [row])[0]


def generate_charge(
    store: Store, actor: str, membership_id: int, *, period: str
) -> dict[str, Any]:
    """Create one period's prorated dues charge, exactly once."""
    first, last = parse_period(period)
    days_in_month = (last - first).days + 1
    try:
        with store.write(actor, "membership.charge", "membership", membership_id):
            membership = get_membership(store, membership_id)
            if parse_date(str(membership["starts_on"])) > last:
                raise TransitionError(
                    f"membership starts {membership['starts_on']},"
                    f" after period {period}"
                )
            if membership["ends_on"] and parse_date(str(membership["ends_on"])) < first:
                raise TransitionError(
                    f"membership ended {membership['ends_on']},"
                    f" before period {period}"
                )
            active_days = _active_days(membership, first, last)
            amount = round(
                int(membership["monthly_cents"]) * active_days / days_in_month
            )
            status = "due" if amount > 0 else "waived"
            cursor = store.conn.execute(
                "INSERT INTO membership_charges (membership_id, period,"
                " active_days, days_in_month, amount_cents, status,"
                " waive_note, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    membership_id,
                    period,
                    active_days,
                    days_in_month,
                    amount,
                    status,
                    "no live unfrozen days in period" if amount == 0 else "",
                    now_iso(),
                ),
            )
            charge_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"dues for {period} already exist for this membership"
        ) from exc
    return get_charge(store, charge_id)


def generate_all_charges(store: Store, actor: str, *, period: str) -> dict[str, Any]:
    """Generate a period's dues for every overlapping membership."""
    first, last = parse_period(period)
    created: list[dict[str, Any]] = []
    skipped = 0
    with store.write(actor, "membership.charge_all", "membership"):
        for membership in list_memberships(store):
            if parse_date(str(membership["starts_on"])) > last:
                skipped += 1
                continue
            if membership["ends_on"] and parse_date(str(membership["ends_on"])) < first:
                skipped += 1
                continue
            existing = store.one(
                "SELECT id FROM membership_charges WHERE membership_id = ?"
                " AND period = ?",
                (membership["id"], period),
            )
            if existing is not None:
                skipped += 1
                continue
            created.append(
                generate_charge(store, actor, int(membership["id"]), period=period)
            )
    return {
        "period": period,
        "created": created,
        "created_count": len(created),
        "skipped": skipped,
        "total_cents": sum(int(c["amount_cents"]) for c in created),
    }


def invoice_charge(store: Store, actor: str, charge_id: int) -> dict[str, Any]:
    """Invoice a due charge once through the billing core."""
    with store.write(actor, "membership.invoice_charge", "membership"):
        charge = get_charge(store, charge_id)
        if charge["status"] != "due":
            raise TransitionError(
                f"charge is {charge['status']}; only due charges invoice"
            )
        membership = get_membership(store, int(charge["membership_id"]))
        invoice = billing.create_invoice(
            store, actor, member_ref=int(membership["member_id"])
        )
        invoice = billing.add_line(
            store,
            actor,
            invoice_id=int(invoice["id"]),
            description=(
                f"{charge['plan_code']} membership dues {charge['period']}"
                f" ({charge['active_days']}/{charge['days_in_month']} days)"
            ),
            amount_cents=int(charge["amount_cents"]),
            source_type="membership_charge",
            source_id=charge_id,
        )
        store.conn.execute(
            "UPDATE membership_charges SET status = 'invoiced',"
            " invoice_id = ? WHERE id = ?",
            (invoice["id"], charge_id),
        )
    return get_charge(store, charge_id)


def waive_charge(
    store: Store, actor: str, charge_id: int, *, note: str
) -> dict[str, Any]:
    note = require_text(note, "waive reason")
    with store.write(actor, "membership.waive_charge", "membership"):
        charge = get_charge(store, charge_id)
        if charge["status"] != "due":
            raise TransitionError(
                f"charge is {charge['status']}; only due charges waive"
            )
        store.conn.execute(
            "UPDATE membership_charges SET status = 'waived',"
            " waive_note = ? WHERE id = ?",
            (note, charge_id),
        )
    return get_charge(store, charge_id)


def list_charges(
    store: Store, *, status: str = "", period: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, CHARGE_STATUSES, "charge status"))
    if period:
        parse_period(period)
        clauses.append("period = ?")
        params.append(period)
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM membership_charges{where} ORDER BY period, id",  # noqa: S608
        tuple(params),
    )
    return _decorate_charge_rows(store, rows)


def arrears_report(
    store: Store, *, on: str | date | None = None
) -> list[dict[str, Any]]:
    """Members owing dues: uninvoiced charges and overdue invoices."""
    when = parse_date(on, "report date") if on else date.today()
    by_member: dict[str, dict[str, Any]] = {}
    charges = list_charges(store)
    # Charge decoration already carries invoice status and balance;
    # only the due date needs the invoice rows, fetched once.
    invoice_rows = rows_by_id(
        store,
        "invoices",
        [
            int(charge["invoice_id"])
            for charge in charges
            if charge["status"] == "invoiced" and charge["invoice_id"]
        ],
    )
    for charge in charges:
        owed = 0
        if charge["status"] == "due":
            owed = int(charge["amount_cents"])
        elif charge["status"] == "invoiced" and charge["invoice_id"]:
            invoice = invoice_rows[int(charge["invoice_id"])]
            if (
                charge["invoice_status"] in ("issued", "part_paid")
                and invoice["due_on"]
                and parse_date(str(invoice["due_on"])) < when
            ):
                owed = int(charge["invoice_balance_cents"])
        if owed <= 0:
            continue
        entry = by_member.setdefault(
            str(charge["member_code"]),
            {
                "member_code": charge["member_code"],
                "charges": 0,
                "owed_cents": 0,
                "oldest_period": charge["period"],
            },
        )
        entry["charges"] += 1
        entry["owed_cents"] += owed
        entry["oldest_period"] = min(entry["oldest_period"], charge["period"])
    return sorted(by_member.values(), key=lambda e: -int(e["owed_cents"]))


def member_statement(store: Store, member_ref: str | int) -> dict[str, Any]:
    member = members.get_member(store, member_ref)
    membership = live_membership(store, int(member["id"]))
    charges: list[dict[str, Any]] = []
    if membership is not None:
        rows = store.all(
            "SELECT * FROM membership_charges WHERE membership_id = ?"
            " ORDER BY period",
            (membership["id"],),
        )
        charges = _decorate_charge_rows(store, rows)
    return {
        "member_code": member["code"],
        "membership": membership,
        "charges": charges,
        "due_cents": sum(
            int(c["amount_cents"]) for c in charges if c["status"] == "due"
        ),
        "invoiced_cents": sum(
            int(c["amount_cents"]) for c in charges if c["status"] == "invoiced"
        ),
        "waived_cents": sum(
            int(c["amount_cents"]) for c in charges if c["status"] == "waived"
        ),
    }


def entitlements(store: Store, member_ref: str | int, *, period: str) -> dict[str, Any]:
    """Plan entitlements against actual bookings in a period."""
    first, last = parse_period(period)
    membership = live_membership(store, member_ref)
    if membership is None:
        member = members.get_member(store, member_ref)
        raise TransitionError(f"member {member['code']} has no live membership")
    plan = get_plan(store, int(membership["plan_id"]))
    row = store.one(
        "SELECT COALESCE(SUM(end_min - start_min), 0) AS minutes,"
        " COUNT(*) AS bookings FROM bookings WHERE member_id = ?"
        " AND status IN ('booked', 'completed')"
        " AND on_date BETWEEN ? AND ?",
        (membership["member_id"], first.isoformat(), last.isoformat()),
    )
    booked = int(row["minutes"]) if row else 0
    included = int(plan["included_minutes"])
    return {
        "member_code": membership["member_code"],
        "plan_code": plan["code"],
        "period": period,
        "membership_status": membership["status"],
        "included_minutes": included,
        "booked_minutes": booked,
        "bookings": int(row["bookings"]) if row else 0,
        "overage_minutes": max(booked - included, 0),
        "remaining_minutes": max(included - booked, 0),
        "guest_passes": plan["guest_passes"],
        "shelf_discount_tenths": plan["shelf_discount_tenths"],
        "firing_discount_tenths": plan["firing_discount_tenths"],
    }


def membership_summary(store: Store) -> dict[str, Any]:
    memberships = list_memberships(store)
    by_status: dict[str, int] = {}
    for membership in memberships:
        by_status[str(membership["status"])] = (
            by_status.get(str(membership["status"]), 0) + 1
        )
    mrr = sum(int(m["monthly_cents"]) for m in memberships if m["status"] == "active")
    due = list_charges(store, status="due")
    return {
        "plans": len(list_plans(store)),
        "memberships": len(memberships),
        "by_status": by_status,
        "monthly_recurring_cents": mrr,
        "due_charges": len(due),
        "due_cents": sum(int(c["amount_cents"]) for c in due),
        "members_in_arrears": len(arrears_report(store)),
    }
