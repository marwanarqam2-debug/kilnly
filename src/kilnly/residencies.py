"""Studio residency program for resident artists.

A residency is a monthly term in the studio, richer than a plain
membership: the monthly fee buys an included allowance of shelf
units, wheel minutes and firing credit, and anything beyond the
allowance is billed as overage when the period closes.

- One live residency per member, and the studio caps how many
  residents it can hold at once; a paused residency still holds
  its spot, because the shelf is still full of their work.
- The deposit (at least one month's fee) and the first period's
  fee are invoiced exactly once at the start. Each later period
  is created and invoiced when the previous one closes, so a
  period can never be billed twice and a paused residency is
  never billed for time it did not use: pausing shifts the
  period end and the term end by the paused days.
- Usage is recorded against the open period. Shelf usage is a
  peak (the most units occupied at once), wheel minutes and
  firing cents accumulate. Closing a period prices the overage:
  extra shelf units at the unit rate, extra wheel time at the
  hourly rate pro-rata by minute, firing beyond the credit at
  face value.
- Damage is charged against the deposit as it happens, with a
  note. Ending early refunds the unused slice of the current
  period's fee; the deposit comes back minus damage, and damage
  beyond the deposit is invoiced once. A term that runs out
  completes (``expire_due``) on the same deposit terms, and a
  completed residency may renew within thirty days if a spot
  is free.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from typing import Any

from . import billing, members
from .errors import (
    ConflictError,
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .layaway import add_months
from .store import Store, grouped_rows, lookup_code_or_id, rows_by_id
from .values import now_iso, parse_date, require_code, require_range, require_text

STATUSES = ("active", "paused", "completed", "ended")
LIVE_STATUSES = ("active", "paused")
DEFAULT_CAPACITY = 8
MAX_PAUSE_DAYS = 60
RENEWAL_GRACE_DAYS = 30


def period_fee_cents(monthly_fee_cents: int, start: date, end: date) -> int:
    """Full fee for a whole month, pro-rata for a short final slice."""
    full_end = add_months(start, 1) - timedelta(days=1)
    if end >= full_end:
        return monthly_fee_cents
    days = (end - start).days + 1
    span = (full_end - start).days + 1
    return monthly_fee_cents * days // span


def overage_cents(residency: dict[str, Any], period: dict[str, Any]) -> dict[str, int]:
    """Price one period's usage beyond the included allowances."""
    shelf_extra = max(
        0, int(period["shelf_units_used"]) - int(residency["shelf_units"])
    )
    wheel_extra = max(
        0, int(period["wheel_minutes_used"]) - int(residency["wheel_minutes"])
    )
    firing_extra = max(
        0, int(period["firing_cents_used"]) - int(residency["firing_credit_cents"])
    )
    shelf = shelf_extra * int(residency["shelf_overage_cents"])
    wheel = wheel_extra * int(residency["wheel_overage_cents"]) // 60
    return {
        "shelf_extra_units": shelf_extra,
        "wheel_extra_minutes": wheel_extra,
        "firing_extra_cents": firing_extra,
        "shelf_cents": shelf,
        "wheel_cents": wheel,
        "firing_cents": firing_extra,
        "total_cents": shelf + wheel + firing_extra,
    }


def _decorate_residency(
    row: dict[str, Any],
    member_code: Any,
    periods: list[dict[str, Any]],
    damage: list[dict[str, Any]],
) -> dict[str, Any]:
    current = next((p for p in periods if p["status"] == "open"), None)
    damage_cents = sum(int(d["amount_cents"]) for d in damage)
    return {
        **row,
        "member_code": member_code,
        "periods": periods,
        "damage": damage,
        "damage_cents": damage_cents,
        "current_period": current,
        "deposit_at_risk_cents": max(0, int(row["deposit_cents"]) - damage_cents),
        "overage_cents": sum(int(p["overage_cents"]) for p in periods),
        "fees_cents": sum(int(p["fee_cents"]) for p in periods),
    }


def _decorate_rows(store: Store, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    ids = [int(row["id"]) for row in rows]
    member_rows = rows_by_id(store, "members", [int(row["member_id"]) for row in rows])
    periods = grouped_rows(
        store, "residency_periods", "residency_id", ids, frozenset({"residency_id"})
    )
    damage = grouped_rows(
        store, "residency_damage", "residency_id", ids, frozenset({"residency_id"})
    )
    return [
        _decorate_residency(
            row,
            member_rows[int(row["member_id"])]["code"],
            # Periods read in seq order, as the per-residency query did.
            sorted(periods[int(row["id"])], key=lambda p: int(p["seq"])),
            damage[int(row["id"])],
        )
        for row in rows
    ]


def get_residency(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "residencies", ref)
    if row is None:
        raise NotFoundError(f"residency not found: {ref}")
    return _decorate_rows(store, [row])[0]


def list_residencies(
    store: Store, *, status: str = "", member_ref: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        if status not in STATUSES:
            raise ValidationError(
                f"residency status must be one of {', '.join(STATUSES)}"
            )
        clauses.append("status = ?")
        params.append(status)
    if member_ref:
        clauses.append("member_id = ?")
        params.append(int(members.get_member(store, member_ref)["id"]))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM residencies{where} ORDER BY started_on, id",  # noqa: S608
        tuple(params),
    )
    return _decorate_rows(store, rows)


def live_count(store: Store, *, exclude_id: int = 0) -> int:
    row = store.one(
        "SELECT COUNT(*) AS n FROM residencies"
        " WHERE status IN ('active', 'paused') AND id != ?",
        (exclude_id,),
    )
    return int(row["n"]) if row else 0


def _check_spot(store: Store, member_id: int, capacity: int, exclude_id: int) -> None:
    clash = store.one(
        "SELECT code FROM residencies WHERE member_id = ?"
        " AND status IN ('active', 'paused') AND id != ?",
        (member_id, exclude_id),
    )
    if clash is not None:
        raise ConflictError(
            f"member already holds live residency {clash['code']};"
            " one residency per artist"
        )
    if live_count(store, exclude_id=exclude_id) >= capacity:
        raise ConflictError(
            f"the studio is full: {capacity} residents is the cap and"
            " every spot (paused ones included) is taken"
        )


def _invoice_period(
    store: Store,
    actor: str,
    residency: dict[str, Any],
    period_id: int,
    fee_cents: int,
    on: date,
    *,
    include_deposit: bool = False,
) -> None:
    invoice = billing.create_invoice(
        store, actor, member_ref=int(residency["member_id"])
    )
    invoice_id = int(invoice["id"])
    if include_deposit and int(residency["deposit_cents"]):
        billing.add_line(
            store,
            actor,
            invoice_id=invoice_id,
            description=f"Residency {residency['code']} deposit",
            amount_cents=int(residency["deposit_cents"]),
            source_type="residency_deposit",
            source_id=int(residency["id"]),
        )
    billing.add_line(
        store,
        actor,
        invoice_id=invoice_id,
        description=(
            f"Residency {residency['code']} monthly fee,"
            f" period from {on.isoformat()}"
        ),
        amount_cents=fee_cents,
        source_type="residency_period",
        source_id=period_id,
    )
    billing.issue_invoice(store, actor, invoice_id, issued_on=on)


def _start_period(
    store: Store,
    actor: str,
    residency: dict[str, Any],
    *,
    seq: int,
    start: date,
    include_deposit: bool = False,
) -> dict[str, Any]:
    ends_on = parse_date(str(residency["ends_on"]))
    end = min(add_months(start, 1) - timedelta(days=1), ends_on)
    fee = period_fee_cents(int(residency["monthly_fee_cents"]), start, end)
    cursor = store.conn.execute(
        "INSERT INTO residency_periods (residency_id, seq, period_start,"
        " period_end, status, fee_cents, created_at)"
        " VALUES (?, ?, ?, ?, 'open', ?, ?)",
        (residency["id"], seq, start.isoformat(), end.isoformat(), fee, now_iso()),
    )
    period_id = int(cursor.lastrowid or 0)
    _invoice_period(
        store,
        actor,
        residency,
        period_id,
        fee,
        start,
        include_deposit=include_deposit,
    )
    row = store.one("SELECT * FROM residency_periods WHERE id = ?", (period_id,))
    assert row is not None  # noqa: S101 - just inserted
    return row


def create_residency(
    store: Store,
    actor: str,
    *,
    code: str,
    member_ref: str | int,
    monthly_fee_cents: int,
    deposit_cents: int,
    term_months: int = 3,
    shelf_units: int = 2,
    wheel_minutes: int = 1200,
    firing_credit_cents: int = 5000,
    shelf_overage_cents: int = 1500,
    wheel_overage_cents: int = 800,
    capacity: int = DEFAULT_CAPACITY,
    on: str | date | None = None,
    notes: str = "",
) -> dict[str, Any]:
    code = require_code(code, "residency code")
    require_range(term_months, 1, 24, "term months")
    require_range(shelf_units, 0, 50, "included shelf units")
    require_range(wheel_minutes, 0, 10080, "included wheel minutes")
    require_range(capacity, 1, 100, "studio capacity")
    if monthly_fee_cents <= 0:
        raise ValidationError("monthly fee must be positive")
    if deposit_cents < monthly_fee_cents:
        raise ValidationError(
            "deposit must cover at least one month's fee"
            f" ({monthly_fee_cents} cents)"
        )
    if firing_credit_cents < 0 or shelf_overage_cents < 0 or wheel_overage_cents < 0:
        raise ValidationError("allowances and overage rates must not be negative")
    start = parse_date(on, "residency start date") if on else date.today()
    ends = add_months(start, term_months) - timedelta(days=1)
    try:
        with store.write(actor, "residency.create", "residency", detail={"code": code}):
            member = members.require_active(store, member_ref)
            if member["kind"] == "guest":
                raise TransitionError(
                    "guests cannot hold a residency; register as a member first"
                )
            _check_spot(store, int(member["id"]), capacity, exclude_id=0)
            cursor = store.conn.execute(
                "INSERT INTO residencies (code, member_id, status,"
                " monthly_fee_cents, deposit_cents, shelf_units,"
                " wheel_minutes, firing_credit_cents, shelf_overage_cents,"
                " wheel_overage_cents, term_months, started_on, ends_on,"
                " notes, created_at) VALUES (?, ?, 'active', ?, ?, ?, ?,"
                " ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    code,
                    member["id"],
                    monthly_fee_cents,
                    deposit_cents,
                    shelf_units,
                    wheel_minutes,
                    firing_credit_cents,
                    shelf_overage_cents,
                    wheel_overage_cents,
                    term_months,
                    start.isoformat(),
                    ends.isoformat(),
                    notes.strip(),
                    now_iso(),
                ),
            )
            residency_id = int(cursor.lastrowid or 0)
            residency = get_residency(store, residency_id)
            _start_period(
                store, actor, residency, seq=1, start=start, include_deposit=True
            )
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"residency code already exists: {code}"
        ) from exc
    return get_residency(store, residency_id)


def _require_live(residency: dict[str, Any], action: str) -> None:
    if residency["status"] not in LIVE_STATUSES:
        raise TransitionError(
            f"residency {residency['code']} is {residency['status']};"
            f" it cannot {action}"
        )


def record_usage(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    shelf_units: int | None = None,
    wheel_minutes: int = 0,
    firing_cents: int = 0,
    on: str | date | None = None,
) -> dict[str, Any]:
    if wheel_minutes < 0 or firing_cents < 0:
        raise ValidationError("usage must not be negative")
    if shelf_units is not None:
        require_range(shelf_units, 0, 200, "shelf units used")
    when = parse_date(on, "usage date") if on else date.today()
    with store.write(actor, "residency.usage", "residency"):
        residency = get_residency(store, ref)
        if residency["status"] != "active":
            raise TransitionError(
                f"residency {residency['code']} is {residency['status']};"
                " usage only accrues while active"
            )
        period = residency["current_period"]
        if period is None:
            raise TransitionError(
                f"residency {residency['code']} has no open period;"
                " close the last period or renew"
            )
        if not (
            parse_date(str(period["period_start"]))
            <= when
            <= parse_date(str(period["period_end"]))
        ):
            raise ValidationError(
                f"usage date {when} is outside the open period"
                f" {period['period_start']}..{period['period_end']}"
            )
        peak = max(int(period["shelf_units_used"]), shelf_units or 0)
        store.conn.execute(
            "UPDATE residency_periods SET shelf_units_used = ?,"
            " wheel_minutes_used = wheel_minutes_used + ?,"
            " firing_cents_used = firing_cents_used + ? WHERE id = ?",
            (peak, wheel_minutes, firing_cents, period["id"]),
        )
    result = get_residency(store, int(residency["id"]))
    current = result["current_period"]
    result["allowance"] = {
        "shelf_units_left": int(result["shelf_units"])
        - int(current["shelf_units_used"])
        if current
        else 0,
        "wheel_minutes_left": int(result["wheel_minutes"])
        - int(current["wheel_minutes_used"])
        if current
        else 0,
        "firing_credit_left_cents": int(result["firing_credit_cents"])
        - int(current["firing_cents_used"])
        if current
        else 0,
    }
    return result


def _close_open_period(
    store: Store, actor: str, residency: dict[str, Any], when: date
) -> int:
    """Close the open period, invoicing overage once. Returns overage."""
    period = residency["current_period"]
    if period is None:
        return 0
    overage = overage_cents(residency, period)["total_cents"]
    store.conn.execute(
        "UPDATE residency_periods SET status = 'closed', overage_cents = ?,"
        " closed_on = ? WHERE id = ?",
        (overage, when.isoformat(), period["id"]),
    )
    if overage:
        invoice = billing.create_invoice(
            store, actor, member_ref=int(residency["member_id"])
        )
        billing.add_line(
            store,
            actor,
            invoice_id=int(invoice["id"]),
            description=(
                f"Residency {residency['code']} overage,"
                f" period {period['period_start']}..{period['period_end']}"
            ),
            amount_cents=overage,
            source_type="residency_overage",
            source_id=int(period["id"]),
        )
        billing.issue_invoice(store, actor, int(invoice["id"]), issued_on=when)
    return overage


def close_period(
    store: Store, actor: str, ref: str | int, *, on: str | date | None = None
) -> dict[str, Any]:
    """Close a finished period and open (and invoice) the next one."""
    when = parse_date(on, "period close date") if on else date.today()
    with store.write(actor, "residency.close_period", "residency"):
        residency = get_residency(store, ref)
        if residency["status"] != "active":
            raise TransitionError(
                f"residency {residency['code']} is {residency['status']}"
            )
        period = residency["current_period"]
        if period is None:
            raise TransitionError(
                f"residency {residency['code']} has no open period to close"
            )
        period_end = parse_date(str(period["period_end"]))
        if when < period_end:
            raise TransitionError(
                f"period runs to {period_end}; it cannot close on {when}"
            )
        _close_open_period(store, actor, residency, when)
        next_start = period_end + timedelta(days=1)
        if next_start <= parse_date(str(residency["ends_on"])):
            _start_period(
                store,
                actor,
                residency,
                seq=int(period["seq"]) + 1,
                start=next_start,
            )
    return get_residency(store, int(residency["id"]))


def pause_residency(
    store: Store, actor: str, ref: str | int, *, on: str | date | None = None
) -> dict[str, Any]:
    when = parse_date(on, "pause date") if on else date.today()
    with store.write(actor, "residency.pause", "residency"):
        residency = get_residency(store, ref)
        if residency["status"] != "active":
            raise TransitionError(
                f"residency {residency['code']} is {residency['status']};"
                " only an active residency pauses"
            )
        if when > parse_date(str(residency["ends_on"])):
            raise ValidationError("pause date is after the term ends")
        store.conn.execute(
            "UPDATE residencies SET status = 'paused', paused_on = ?" " WHERE id = ?",
            (when.isoformat(), residency["id"]),
        )
    return get_residency(store, int(residency["id"]))


def resume_residency(
    store: Store, actor: str, ref: str | int, *, on: str | date | None = None
) -> dict[str, Any]:
    """Resume, shifting period and term ends by the paused days."""
    when = parse_date(on, "resume date") if on else date.today()
    with store.write(actor, "residency.resume", "residency"):
        residency = get_residency(store, ref)
        if residency["status"] != "paused":
            raise TransitionError(
                f"residency {residency['code']} is {residency['status']};"
                " only a paused residency resumes"
            )
        paused_on = parse_date(str(residency["paused_on"]))
        paused_days = (when - paused_on).days
        if paused_days < 0:
            raise ValidationError("resume date is before the pause started")
        if paused_days > MAX_PAUSE_DAYS:
            raise TransitionError(
                f"paused {paused_days} days; a pause may last at most"
                f" {MAX_PAUSE_DAYS} days — end the residency instead"
            )
        shift = timedelta(days=paused_days)
        store.conn.execute(
            "UPDATE residencies SET status = 'active', paused_on = NULL,"
            " ends_on = ? WHERE id = ?",
            (
                (parse_date(str(residency["ends_on"])) + shift).isoformat(),
                residency["id"],
            ),
        )
        period = residency["current_period"]
        if period is not None:
            store.conn.execute(
                "UPDATE residency_periods SET period_end = ? WHERE id = ?",
                (
                    (parse_date(str(period["period_end"])) + shift).isoformat(),
                    period["id"],
                ),
            )
    result = get_residency(store, int(residency["id"]))
    result["paused_days"] = paused_days
    return result


def charge_damage(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    amount_cents: int,
    note: str,
    on: str | date | None = None,
) -> dict[str, Any]:
    note = require_text(note, "damage note")
    if amount_cents <= 0:
        raise ValidationError("damage amount must be positive")
    when = parse_date(on, "damage date") if on else date.today()
    with store.write(actor, "residency.damage", "residency"):
        residency = get_residency(store, ref)
        _require_live(residency, "take damage charges")
        store.conn.execute(
            "INSERT INTO residency_damage (residency_id, amount_cents, note,"
            " recorded_on, created_at) VALUES (?, ?, ?, ?, ?)",
            (residency["id"], amount_cents, note, when.isoformat(), now_iso()),
        )
    return get_residency(store, int(residency["id"]))


def renew_residency(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    months: int = 1,
    capacity: int = DEFAULT_CAPACITY,
    on: str | date | None = None,
) -> dict[str, Any]:
    require_range(months, 1, 24, "renewal months")
    require_range(capacity, 1, 100, "studio capacity")
    when = parse_date(on, "renewal date") if on else date.today()
    with store.write(actor, "residency.renew", "residency"):
        residency = get_residency(store, ref)
        ends_on = parse_date(str(residency["ends_on"]))
        if residency["status"] == "active":
            new_end = add_months(ends_on + timedelta(days=1), months) - timedelta(
                days=1
            )
            store.conn.execute(
                "UPDATE residencies SET ends_on = ?,"
                " term_months = term_months + ? WHERE id = ?",
                (new_end.isoformat(), months, residency["id"]),
            )
        elif residency["status"] == "completed":
            if when > ends_on + timedelta(days=RENEWAL_GRACE_DAYS):
                raise TransitionError(
                    f"residency {residency['code']} completed on {ends_on};"
                    f" renewal grace is {RENEWAL_GRACE_DAYS} days"
                )
            _check_spot(
                store,
                int(residency["member_id"]),
                capacity,
                exclude_id=int(residency["id"]),
            )
            new_end = add_months(when, months) - timedelta(days=1)
            store.conn.execute(
                "UPDATE residencies SET status = 'active', ends_on = ?,"
                " closed_on = NULL, term_months = term_months + ?,"
                " deposit_refund_cents = 0, fee_refund_cents = 0"
                " WHERE id = ?",
                (new_end.isoformat(), months, residency["id"]),
            )
            refreshed = get_residency(store, int(residency["id"]))
            seq = max((int(p["seq"]) for p in refreshed["periods"]), default=0) + 1
            _start_period(store, actor, refreshed, seq=seq, start=when)
        else:
            raise TransitionError(
                f"residency {residency['code']} is {residency['status']};"
                " it cannot renew"
            )
    return get_residency(store, int(residency["id"]))


def _close_residency(
    store: Store,
    actor: str,
    residency: dict[str, Any],
    *,
    status: str,
    when: date,
    note: str,
) -> dict[str, Any]:
    period = residency["current_period"]
    fee_refund = 0
    if status == "ended" and period is not None:
        start = parse_date(str(period["period_start"]))
        end = parse_date(str(period["period_end"]))
        if start <= when < end:
            unused_days = (end - when).days
            period_days = (end - start).days + 1
            fee_refund = int(period["fee_cents"]) * unused_days // period_days
    _close_open_period(store, actor, residency, when)
    damage = int(residency["damage_cents"])
    deposit = int(residency["deposit_cents"])
    deposit_refund = max(0, deposit - damage)
    excess = max(0, damage - deposit)
    if excess:
        invoice = billing.create_invoice(
            store, actor, member_ref=int(residency["member_id"])
        )
        billing.add_line(
            store,
            actor,
            invoice_id=int(invoice["id"]),
            description=(f"Residency {residency['code']} damage beyond deposit"),
            amount_cents=excess,
            source_type="residency_damage_excess",
            source_id=int(residency["id"]),
        )
        billing.issue_invoice(store, actor, int(invoice["id"]), issued_on=when)
    store.conn.execute(
        "UPDATE residencies SET status = ?, closed_on = ?, paused_on = NULL,"
        " deposit_refund_cents = ?, fee_refund_cents = ?, notes = ?"
        " WHERE id = ?",
        (
            status,
            when.isoformat(),
            deposit_refund,
            fee_refund,
            note or str(residency["notes"]),
            residency["id"],
        ),
    )
    result = get_residency(store, int(residency["id"]))
    result["refund_total_cents"] = deposit_refund + fee_refund
    result["damage_excess_cents"] = excess
    return result


def end_residency(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    on: str | date | None = None,
    note: str = "",
) -> dict[str, Any]:
    """End early: unused fee slice and deposit minus damage refund."""
    when = parse_date(on, "end date") if on else date.today()
    with store.write(actor, "residency.end", "residency"):
        residency = get_residency(store, ref)
        _require_live(residency, "end")
        if when < parse_date(str(residency["started_on"])):
            raise ValidationError("end date is before the residency started")
        return _close_residency(
            store, actor, residency, status="ended", when=when, note=note.strip()
        )


def expire_due(
    store: Store, actor: str, *, on: str | date | None = None
) -> list[dict[str, Any]]:
    """Complete active residencies whose term has run out."""
    when = parse_date(on, "expiry date") if on else date.today()
    results = []
    with store.write(actor, "residency.expire", "residency"):
        for residency in list_residencies(store, status="active"):
            if parse_date(str(residency["ends_on"])) < when:
                results.append(
                    _close_residency(
                        store,
                        actor,
                        residency,
                        status="completed",
                        when=parse_date(str(residency["ends_on"])),
                        note="",
                    )
                )
    return results


# ----------------------------------------------------------------- reports


def renewal_due(
    store: Store, *, on: str | date | None = None, within_days: int = 30
) -> list[dict[str, Any]]:
    when = parse_date(on, "report date") if on else date.today()
    require_range(within_days, 0, 365, "within days")
    rows = []
    for residency in list_residencies(store):
        if residency["status"] not in LIVE_STATUSES:
            continue
        ends = parse_date(str(residency["ends_on"]))
        if ends <= when + timedelta(days=within_days):
            rows.append(
                {
                    "residency_code": residency["code"],
                    "member_code": residency["member_code"],
                    "status": residency["status"],
                    "ends_on": residency["ends_on"],
                    "days_left": (ends - when).days,
                    "monthly_fee_cents": residency["monthly_fee_cents"],
                    "overdue": ends < when,
                }
            )
    return sorted(rows, key=lambda row: str(row["ends_on"]))


def occupancy(store: Store, *, capacity: int = DEFAULT_CAPACITY) -> dict[str, Any]:
    require_range(capacity, 1, 100, "studio capacity")
    live = [r for r in list_residencies(store) if r["status"] in LIVE_STATUSES]
    return {
        "capacity": capacity,
        "residents": len(live),
        "active": sum(1 for r in live if r["status"] == "active"),
        "paused": sum(1 for r in live if r["status"] == "paused"),
        "spots_free": max(0, capacity - len(live)),
        "shelf_units_committed": sum(int(r["shelf_units"]) for r in live),
        "monthly_fees_cents": sum(int(r["monthly_fee_cents"]) for r in live),
        "deposits_held_cents": sum(int(r["deposit_at_risk_cents"]) for r in live),
    }


def residency_summary(store: Store, *, on: str | date | None = None) -> dict[str, Any]:
    residencies = list_residencies(store)
    by_status: dict[str, int] = {}
    for residency in residencies:
        status = str(residency["status"])
        by_status[status] = by_status.get(status, 0) + 1
    return {
        "residencies": len(residencies),
        "by_status": by_status,
        "fees_cents": sum(int(r["fees_cents"]) for r in residencies),
        "overage_cents": sum(int(r["overage_cents"]) for r in residencies),
        "damage_cents": sum(int(r["damage_cents"]) for r in residencies),
        "deposits_refunded_cents": sum(
            int(r["deposit_refund_cents"]) for r in residencies
        ),
        "renewal_due": len(renewal_due(store, on=on)),
        "occupancy": occupancy(store),
    }
