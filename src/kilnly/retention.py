"""Member retention, lifetime value and at-risk analysis.

A studio's members are its revenue and its community, and both leak
quietly: a member stops booking, a pass expires unnoticed, a regular
drifts to half their old rhythm months before they formally leave.
This report reads the activity the studio already records -- wheel
and bench bookings, invoice payments, class enrollments and
attendance, and pieces thrown -- and answers three questions as of a
report date.

Retention: members are grouped into cohorts by join month, and each
cohort reports the share still active in the calendar month three,
six and twelve months after joining. A horizon only counts members
whose horizon month has fully elapsed by the report date; a cohort
too young for a horizon reports it as not yet measurable rather than
as zero, because calling new members churned is how studios panic
over nothing.

Lifetime value: per member, invoice payments received plus retail
ware bought (sales whose free-text buyer exactly matches the member
code or name, net of refunds, the same matching the annual statement
uses; a buyer text matching two members is left unattributed rather
than double-counted). Concentration reports what share of that value
the top decile of members carries, so the studio knows how much of
its income walks out if a handful of regulars leave.

At risk: active members with no recorded activity for at least the
inactive window, members whose booking rhythm has halved against
the prior quarter, and members whose membership or pass expires
within thirty days. Each row names its reasons, so the follow-up is
a conversation, not a mystery. Churned members (status left) and
median tenure complete the picture.
"""

from __future__ import annotations

import calendar
from collections import defaultdict
from datetime import date, timedelta
from typing import Any

from .errors import ValidationError
from .store import Store
from .values import parse_date

HORIZONS = (3, 6, 12)
EXPIRING_DAYS = 30
DECLINE_WINDOW_DAYS = 90
DECLINE_MIN_PRIOR_BOOKINGS = 4
TOP_MEMBERS = 20


def _month_key(day: date) -> str:
    return f"{day.year:04d}-{day.month:02d}"


def _add_months(year: int, month: int, months: int) -> tuple[int, int]:
    total = year * 12 + (month - 1) + months
    return total // 12, total % 12 + 1


def _month_end(year: int, month: int) -> date:
    return date(year, month, calendar.monthrange(year, month)[1])


def _median_tenths(values: list[int]) -> int | None:
    if not values:
        return None
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle] * 10
    return (ordered[middle - 1] + ordered[middle]) * 5


def _activity(store: Store, on: date) -> dict[int, list[tuple[date, str]]]:
    """Every recorded activity date per member, up to the report date."""
    activity: dict[int, list[tuple[date, str]]] = defaultdict(list)
    queries = (
        (
            "booking",
            "SELECT member_id, on_date AS day FROM bookings"
            " WHERE status IN ('booked', 'completed') AND on_date <= ?",
        ),
        (
            "payment",
            "SELECT i.member_id AS member_id, p.paid_on AS day"
            " FROM payments p JOIN invoices i ON i.id = p.invoice_id"
            " WHERE p.paid_on <= ?",
        ),
        (
            "class",
            "SELECT member_id, enrolled_on AS day FROM course_enrollments"
            " WHERE status != 'cancelled' AND enrolled_on <= ?",
        ),
        (
            "class",
            "SELECT e.member_id AS member_id, a.marked_on AS day"
            " FROM course_attendance a"
            " JOIN course_enrollments e ON e.id = a.enrollment_id"
            " WHERE a.mark IN ('present', 'late') AND a.marked_on <= ?",
        ),
        (
            "piece",
            "SELECT member_id, thrown_on AS day FROM pieces" " WHERE thrown_on <= ?",
        ),
    )
    for kind, sql in queries:
        for row in store.all(sql, (on.isoformat(),)):
            activity[int(row["member_id"])].append((parse_date(str(row["day"])), kind))
    for events in activity.values():
        events.sort()
    return activity


def _lifetime_values(
    store: Store, members: list[dict[str, Any]], on: date
) -> tuple[dict[int, dict[str, int]], int]:
    """Paid invoices plus net retail bought, per member id."""
    values: dict[int, dict[str, int]] = {
        int(member["id"]): {
            "paid_invoices_cents": 0,
            "retail_bought_cents": 0,
            "retail_bought_count": 0,
        }
        for member in members
    }
    for row in store.all(
        "SELECT i.member_id AS member_id,"
        " COALESCE(SUM(p.amount_cents), 0) AS total"
        " FROM payments p JOIN invoices i ON i.id = p.invoice_id"
        " WHERE p.paid_on <= ? GROUP BY i.member_id",
        (on.isoformat(),),
    ):
        if int(row["member_id"]) in values:
            values[int(row["member_id"])]["paid_invoices_cents"] = int(row["total"])
    # Retail buyer is free text; attribute only an unambiguous exact
    # match on member code or name, never a guess.
    by_buyer: dict[str, list[int]] = defaultdict(list)
    for member in members:
        for text in (str(member["code"]), str(member["name"])):
            by_buyer[text.strip().lower()].append(int(member["id"]))
    unattributed = 0
    for sale in store.all(
        "SELECT buyer, paid_cents, sold_on, refunded_on FROM retail_sales"
        " WHERE sold_on <= ?",
        (on.isoformat(),),
    ):
        matches = sorted(set(by_buyer.get(str(sale["buyer"]).strip().lower(), [])))
        if len(matches) != 1:
            unattributed += 1
            continue
        entry = values[matches[0]]
        entry["retail_bought_cents"] += int(sale["paid_cents"])
        entry["retail_bought_count"] += 1
        if sale["refunded_on"] and str(sale["refunded_on"]) <= on.isoformat():
            entry["retail_bought_cents"] -= int(sale["paid_cents"])
    return values, unattributed


def retention_report(
    store: Store,
    *,
    on: str | date | None = None,
    inactive_days: int = 60,
    expiring_days: int = EXPIRING_DAYS,
) -> dict[str, Any]:
    """Cohorts, lifetime value, concentration and at-risk members."""
    if inactive_days < 1:
        raise ValidationError("inactive days must be at least 1")
    if expiring_days < 0:
        raise ValidationError("expiring days must not be negative")
    report_on = parse_date(on, "report date") if on else date.today()
    members = store.all(
        "SELECT * FROM members WHERE joined_on <= ? ORDER BY joined_on, code",
        (report_on.isoformat(),),
    )
    activity = _activity(store, report_on)
    values, unattributed_sales = _lifetime_values(store, members, report_on)

    member_rows: list[dict[str, Any]] = []
    for member in members:
        member_id = int(member["id"])
        joined = parse_date(str(member["joined_on"]))
        events = activity.get(member_id, [])
        last_activity = events[-1][0] if events else None
        entry = values[member_id]
        ltv = entry["paid_invoices_cents"] + entry["retail_bought_cents"]
        member_rows.append(
            {
                "member_id": member_id,
                "member_code": member["code"],
                "member_name": member["name"],
                "kind": member["kind"],
                "status": member["status"],
                "joined_on": member["joined_on"],
                "tenure_days": (report_on - joined).days,
                "activity_count": len(events),
                "last_activity_on": (
                    last_activity.isoformat() if last_activity else None
                ),
                "days_since_activity": (
                    (report_on - last_activity).days if last_activity else None
                ),
                "paid_invoices_cents": entry["paid_invoices_cents"],
                "retail_bought_cents": entry["retail_bought_cents"],
                "retail_bought_count": entry["retail_bought_count"],
                "lifetime_value_cents": ltv,
                "_joined": joined,
                "_events": events,
            }
        )

    # --- cohorts -----------------------------------------------------
    cohorts: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in member_rows:
        cohorts[_month_key(row["_joined"])].append(row)
    cohort_rows: list[dict[str, Any]] = []
    for cohort in sorted(cohorts):
        rows = cohorts[cohort]
        year, month = int(cohort[:4]), int(cohort[5:7])
        horizons: dict[str, dict[str, Any]] = {}
        for horizon in HORIZONS:
            horizon_year, horizon_month = _add_months(year, month, horizon)
            horizon_key = f"{horizon_year:04d}-{horizon_month:02d}"
            elapsed = _month_end(horizon_year, horizon_month) <= report_on
            eligible = len(rows) if elapsed else 0
            retained = (
                sum(
                    1
                    for row in rows
                    if any(
                        _month_key(day) == horizon_key for day, _kind in row["_events"]
                    )
                )
                if elapsed
                else 0
            )
            horizons[str(horizon)] = {
                "month": horizon_key,
                "eligible": eligible,
                "retained": retained,
                "retention_tenths_pct": (
                    retained * 1000 // eligible if eligible else None
                ),
            }
        cohort_rows.append(
            {
                "cohort": cohort,
                "members": len(rows),
                "still_active": sum(1 for row in rows if row["status"] == "active"),
                "left": sum(1 for row in rows if row["status"] == "left"),
                "horizons": horizons,
            }
        )

    # --- lifetime value and concentration ---------------------------
    ranked = sorted(
        member_rows,
        key=lambda row: (-int(row["lifetime_value_cents"]), str(row["member_code"])),
    )
    total_ltv = sum(int(row["lifetime_value_cents"]) for row in member_rows)
    decile_size = (len(member_rows) + 9) // 10 if member_rows else 0
    decile_ltv = sum(int(row["lifetime_value_cents"]) for row in ranked[:decile_size])
    top_members = [
        {key: value for key, value in row.items() if not key.startswith("_")}
        for row in ranked[:TOP_MEMBERS]
    ]

    # --- at risk ------------------------------------------------------
    expiring_until = report_on + timedelta(days=expiring_days)
    expiring_memberships: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for row in store.all(
        "SELECT member_id, ends_on FROM memberships"
        " WHERE status != 'ended' AND ends_on IS NOT NULL"
        " AND ends_on >= ? AND ends_on <= ? ORDER BY ends_on",
        (report_on.isoformat(), expiring_until.isoformat()),
    ):
        expiring_memberships[int(row["member_id"])].append({"ends_on": row["ends_on"]})
    expiring_passes: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for row in store.all(
        "SELECT code, member_id, expires_on, visits_total, visits_used"
        " FROM passes WHERE status = 'active' AND expires_on >= ?"
        " AND expires_on <= ? ORDER BY expires_on, code",
        (report_on.isoformat(), expiring_until.isoformat()),
    ):
        expiring_passes[int(row["member_id"])].append(
            {
                "code": row["code"],
                "expires_on": row["expires_on"],
                "visits_remaining": int(row["visits_total"]) - int(row["visits_used"]),
            }
        )
    recent_start = report_on - timedelta(days=DECLINE_WINDOW_DAYS - 1)
    prior_start = recent_start - timedelta(days=DECLINE_WINDOW_DAYS)
    at_risk: list[dict[str, Any]] = []
    for row in member_rows:
        if row["status"] != "active":
            continue
        member_id = int(row["member_id"])
        reasons: list[str] = []
        days_since = row["days_since_activity"]
        if days_since is None or int(days_since) >= inactive_days:
            reasons.append("inactive")
        booking_days = [day for day, kind in row["_events"] if kind == "booking"]
        recent_bookings = sum(1 for day in booking_days if day >= recent_start)
        prior_bookings = sum(
            1 for day in booking_days if prior_start <= day < recent_start
        )
        if (
            prior_bookings >= DECLINE_MIN_PRIOR_BOOKINGS
            and recent_bookings * 2 <= prior_bookings
        ):
            reasons.append("declining_bookings")
        memberships_expiring = expiring_memberships.get(member_id, [])
        passes_expiring = expiring_passes.get(member_id, [])
        if memberships_expiring:
            reasons.append("membership_expiring")
        if passes_expiring:
            reasons.append("pass_expiring")
        if not reasons:
            continue
        at_risk.append(
            {
                "member_code": row["member_code"],
                "member_name": row["member_name"],
                "kind": row["kind"],
                "joined_on": row["joined_on"],
                "tenure_days": row["tenure_days"],
                "last_activity_on": row["last_activity_on"],
                "days_since_activity": days_since,
                "bookings_recent_90d": recent_bookings,
                "bookings_prior_90d": prior_bookings,
                "lifetime_value_cents": row["lifetime_value_cents"],
                "reasons": reasons,
                "expiring_memberships": memberships_expiring,
                "expiring_passes": passes_expiring,
            }
        )
    at_risk.sort(
        key=lambda row: (
            row["days_since_activity"] is not None,
            -int(row["days_since_activity"] or 0),
            -int(row["lifetime_value_cents"]),
            str(row["member_code"]),
        )
    )

    by_status: dict[str, int] = defaultdict(int)
    by_kind: dict[str, int] = defaultdict(int)
    activity_by_kind: dict[str, int] = defaultdict(int)
    for row in member_rows:
        by_status[str(row["status"])] += 1
        by_kind[str(row["kind"])] += 1
        for _day, kind in row["_events"]:
            activity_by_kind[kind] += 1
    active_rows = [row for row in member_rows if row["status"] == "active"]
    return {
        "on": report_on.isoformat(),
        "inactive_days": inactive_days,
        "expiring_days": expiring_days,
        "members": len(member_rows),
        "by_status": dict(by_status),
        "by_kind": dict(by_kind),
        "active_members": len(active_rows),
        "churned_members": by_status.get("left", 0),
        "suspended_members": by_status.get("suspended", 0),
        "median_tenure_tenths_days": _median_tenths(
            [int(row["tenure_days"]) for row in member_rows]
        ),
        "median_active_tenure_tenths_days": _median_tenths(
            [int(row["tenure_days"]) for row in active_rows]
        ),
        "activity_by_kind": dict(activity_by_kind),
        "cohorts": cohort_rows,
        "total_lifetime_value_cents": total_ltv,
        "mean_lifetime_value_cents": (
            total_ltv // len(member_rows) if member_rows else None
        ),
        "members_with_value": sum(
            1 for row in member_rows if int(row["lifetime_value_cents"]) > 0
        ),
        "unattributed_retail_sales": unattributed_sales,
        "top_decile": {
            "members": decile_size,
            "lifetime_value_cents": decile_ltv,
            "share_tenths_pct": (
                decile_ltv * 1000 // total_ltv if total_ltv > 0 else None
            ),
        },
        "top_members": top_members,
        "at_risk": at_risk,
        "at_risk_count": len(at_risk),
        "verdict": (
            "no_members"
            if not member_rows
            else "members_at_risk"
            if at_risk
            else "healthy"
        ),
    }
