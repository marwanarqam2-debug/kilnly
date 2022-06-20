"""Studio digest: one honest page over a date window.

Each module already reports on itself; the digest is the page the
studio manager reads on Monday. It aggregates what happened in a
window — ware moving through its lifecycle, firings and their
faults, money taken over the counter, on consignment and through
commissions, wheel and bench utilisation against studio hours —
and what needs attention now: overdue maintenance, safety checks
out of compliance, materials at reorder level, and shelf rentals
and passes about to expire. Everything is computed from the same
tables the modules write, so the digest can never disagree with
the detail reports.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from . import bookings, maintenance, materials, shelves
from .errors import ValidationError
from .store import Store
from .values import parse_date

DEFAULT_WINDOW_DAYS = 30
RENTAL_HORIZON_DAYS = 14
PASS_HORIZON_DAYS = 30


def _count(store: Store, sql: str, params: tuple[Any, ...]) -> int:
    row = store.one(sql, params)
    return int(row["n"]) if row else 0


def _sum(store: Store, sql: str, params: tuple[Any, ...]) -> int:
    row = store.one(sql, params)
    return int(row["total"]) if row and row["total"] is not None else 0


def studio_digest(
    store: Store,
    *,
    since: str | date | None = None,
    until: str | date | None = None,
    on: str | date | None = None,
) -> dict[str, Any]:
    """Aggregate the studio over [since, until], attention as of `on`."""
    end = parse_date(until, "until date") if until else date.today()
    start = (
        parse_date(since, "since date")
        if since
        else end - timedelta(days=DEFAULT_WINDOW_DAYS - 1)
    )
    if end < start:
        raise ValidationError("until date is before since date")
    today = parse_date(on, "report date") if on else end
    window = (start.isoformat(), end.isoformat())
    days = (end - start).days + 1

    pieces_by_status = {
        str(row["status"]): int(row["n"])
        for row in store.all("SELECT status, COUNT(*) AS n FROM pieces GROUP BY status")
    }
    events = {
        str(row["to_status"]): int(row["n"])
        for row in store.all(
            "SELECT to_status, COUNT(*) AS n FROM piece_events"
            " WHERE on_date BETWEEN ? AND ? GROUP BY to_status",
            window,
        )
    }
    firings_by_status = {
        str(row["status"]): int(row["n"])
        for row in store.all(
            "SELECT status, COUNT(*) AS n FROM firings"
            " WHERE started_on BETWEEN ? AND ? GROUP BY status",
            window,
        )
    }
    faults = _count(
        store,
        "SELECT COUNT(*) AS n FROM firing_faults" " WHERE recorded_on BETWEEN ? AND ?",
        window,
    )
    retail_cents = _sum(
        store,
        "SELECT COALESCE(SUM(paid_cents), 0) AS total FROM retail_sales"
        " WHERE sold_on BETWEEN ? AND ? AND refunded_on IS NULL",
        window,
    )
    retail_sales = _count(
        store,
        "SELECT COUNT(*) AS n FROM retail_sales"
        " WHERE sold_on BETWEEN ? AND ? AND refunded_on IS NULL",
        window,
    )
    consignment_cents = _sum(
        store,
        "SELECT COALESCE(SUM(sold_cents), 0) AS total FROM consignments"
        " WHERE sold_on BETWEEN ? AND ?",
        window,
    )
    commission_delivered = _count(
        store,
        "SELECT COUNT(*) AS n FROM commissions" " WHERE delivered_on BETWEEN ? AND ?",
        window,
    )
    commission_cents = _sum(
        store,
        "SELECT COALESCE(SUM(quoted_cents), 0) AS total FROM commissions"
        " WHERE delivered_on BETWEEN ? AND ?",
        window,
    )
    open_commissions = _count(
        store,
        "SELECT COUNT(*) AS n FROM commissions"
        " WHERE status IN ('accepted', 'in_progress', 'ready')",
        (),
    )
    booked_minutes = _sum(
        store,
        "SELECT COALESCE(SUM(end_min - start_min), 0) AS total"
        " FROM bookings WHERE on_date BETWEEN ? AND ?"
        " AND status IN ('booked', 'completed')",
        window,
    )
    booking_count = _count(
        store,
        "SELECT COUNT(*) AS n FROM bookings"
        " WHERE on_date BETWEEN ? AND ?"
        " AND status IN ('booked', 'completed')",
        window,
    )
    active_resources = _count(
        store, "SELECT COUNT(*) AS n FROM resources WHERE status = 'active'", ()
    )
    studio_minutes = bookings.STUDIO_CLOSE_MIN - bookings.STUDIO_OPEN_MIN
    available_minutes = active_resources * days * studio_minutes
    utilisation_tenths = (
        booked_minutes * 1000 // available_minutes if available_minutes else 0
    )
    tiles_assessed = _count(
        store,
        "SELECT COUNT(*) AS n FROM test_tiles" " WHERE assessed_on BETWEEN ? AND ?",
        window,
    )
    entries = _count(
        store,
        "SELECT COUNT(*) AS n FROM exhibition_entries"
        " WHERE entered_on BETWEEN ? AND ?",
        window,
    )
    outstanding = _sum(
        store,
        "SELECT COALESCE(SUM(l.amount_cents), 0)"
        " - COALESCE((SELECT SUM(p.amount_cents) FROM payments p"
        "   JOIN invoices i2 ON i2.id = p.invoice_id"
        "   WHERE i2.status IN ('issued', 'part_paid')), 0) AS total"
        " FROM invoice_lines l JOIN invoices i ON i.id = l.invoice_id"
        " WHERE i.status IN ('issued', 'part_paid')",
        (),
    )
    overdue_tasks = maintenance.overdue_tasks(store, on=today)
    safety = maintenance.safety_summary(store, on=today)
    reorder = materials.reorder_report(store)
    expiring_rentals = shelves.expiring_rentals(
        store, on=today, within_days=RENTAL_HORIZON_DAYS
    )
    expiring_passes = bookings.expiring_passes(
        store, on=today, within_days=PASS_HORIZON_DAYS
    )
    return {
        "since": start.isoformat(),
        "until": end.isoformat(),
        "on_date": today.isoformat(),
        "days": days,
        "pieces_by_status": pieces_by_status,
        "pieces_total": sum(pieces_by_status.values()),
        "piece_events": events,
        "finished_in_window": events.get("finished", 0),
        "sold_in_window": events.get("sold", 0),
        "broken_in_window": events.get("broken", 0),
        "firings_by_status": firings_by_status,
        "firings_in_window": sum(firings_by_status.values()),
        "faults_in_window": faults,
        "retail_sales": retail_sales,
        "retail_cents": retail_cents,
        "consignment_cents": consignment_cents,
        "revenue_cents": retail_cents + consignment_cents,
        "commissions_delivered": commission_delivered,
        "commission_cents": commission_cents,
        "open_commissions": open_commissions,
        "bookings": booking_count,
        "booked_minutes": booked_minutes,
        "active_resources": active_resources,
        "utilisation_tenths": utilisation_tenths,
        "tiles_assessed": tiles_assessed,
        "exhibition_entries": entries,
        "outstanding_cents": outstanding,
        "attention": {
            "overdue_maintenance": len(
                [t for t in overdue_tasks if int(t["days_overdue"]) > 0]
            ),
            "maintenance_due": len(overdue_tasks),
            "safety_overdue": int(safety["overdue"]),
            "safety_never_done": int(safety["never_done"]),
            "safety_failed": int(safety["failed_latest"]),
            "low_stock": len(reorder),
            "low_stock_codes": [str(m["code"]) for m in reorder],
            "expiring_rentals": len(expiring_rentals),
            "expiring_passes": len(expiring_passes),
        },
    }
