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

from . import billing, bookings, maintenance, materials, shelves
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


def studio_valuation(store: Store, *, on: str | date | None = None) -> dict[str, Any]:
    """What the studio holds, what it is owed, and what it owes.

    Assets are valued conservatively from the records themselves:
    materials at weighted-average purchase cost, finished ware at
    shelf price with its final cost-sheet total beside it (so the
    margin locked in unsold ware is visible, and unpriced pieces
    are counted rather than valued at a guess), work in progress
    at the clay value of its recorded weight, kiln furniture at
    replacement cost while it is still in service, and open
    invoice balances as receivables. Glaze buckets and reclaim are
    reported by volume and weight with contaminated buckets
    flagged as write-off risk instead of being priced. Against
    the assets stand gift-card balances, spendable firing credit
    and residency deposits — money the studio holds for other
    people. The net position is assets minus those liabilities.
    """
    when = parse_date(on, "report date") if on else date.today()
    stock = materials.stock_summary(store)
    finished_rows = store.all(
        "SELECT p.id, p.price_cents,"
        " (SELECT total_cents FROM cost_sheets c"
        "  WHERE c.piece_id = p.id AND c.status = 'final'"
        "  ORDER BY c.id DESC LIMIT 1) AS sheet_total_cents"
        " FROM pieces p WHERE p.status = 'finished'",
        (),
    )
    finished_price = sum(int(row["price_cents"]) for row in finished_rows)
    finished_cost = sum(
        int(row["sheet_total_cents"])
        for row in finished_rows
        if row["sheet_total_cents"] is not None
    )
    costed = sum(1 for row in finished_rows if row["sheet_total_cents"] is not None)
    unpriced = sum(1 for row in finished_rows if int(row["price_cents"]) <= 0)
    wip_rows = store.all(
        "SELECT p.status, COUNT(*) AS n,"
        " COALESCE(SUM(p.weight_grams * c.price_cents_per_kg / 1000), 0)"
        " AS clay_cents"
        " FROM pieces p JOIN clays c ON c.id = p.clay_id"
        " WHERE p.status IN ('thrown', 'trimmed', 'drying',"
        " 'bisque_fired', 'glazed', 'glaze_fired')"
        " GROUP BY p.status",
        (),
    )
    wip_by_status = {
        str(row["status"]): {
            "pieces": int(row["n"]),
            "clay_value_cents": int(row["clay_cents"]),
        }
        for row in wip_rows
    }
    wip_pieces = sum(int(v["pieces"]) for v in wip_by_status.values())
    wip_value = sum(int(v["clay_value_cents"]) for v in wip_by_status.values())
    furniture_rows = store.all(
        "SELECT status, COUNT(*) AS n,"
        " COALESCE(SUM(cost_cents), 0) AS total"
        " FROM furniture GROUP BY status",
        (),
    )
    furniture_by_status = {
        str(row["status"]): {
            "items": int(row["n"]),
            "replacement_cents": int(row["total"]),
        }
        for row in furniture_rows
    }
    furniture_value = sum(
        int(v["replacement_cents"])
        for status, v in furniture_by_status.items()
        if status != "retired"
    )
    bucket_rows = store.all(
        "SELECT status, COUNT(*) AS n,"
        " COALESCE(SUM(volume_ml), 0) AS volume_ml"
        " FROM glaze_buckets GROUP BY status",
        (),
    )
    buckets = {
        str(row["status"]): {
            "buckets": int(row["n"]),
            "volume_ml": int(row["volume_ml"]),
        }
        for row in bucket_rows
    }
    reclaim_rows = store.all(
        "SELECT status, COUNT(*) AS n,"
        " COALESCE(SUM(wet_grams), 0) AS wet_grams"
        " FROM reclaim_batches"
        " WHERE status NOT IN ('used_up', 'discarded') GROUP BY status",
        (),
    )
    reclaim = {
        str(row["status"]): {
            "batches": int(row["n"]),
            "wet_grams": int(row["wet_grams"]),
        }
        for row in reclaim_rows
    }
    receivables = _sum(
        store,
        "SELECT COALESCE(SUM(l.amount_cents), 0)"
        " - COALESCE((SELECT SUM(p.amount_cents) FROM payments p"
        "   JOIN invoices i2 ON i2.id = p.invoice_id"
        "   WHERE i2.status IN ('issued', 'part_paid')), 0) AS total"
        " FROM invoice_lines l JOIN invoices i ON i.id = l.invoice_id"
        " WHERE i.status IN ('issued', 'part_paid')",
        (),
    )
    gift_cards = _sum(
        store,
        "SELECT COALESCE(SUM(balance_cents), 0) AS total FROM gift_cards"
        " WHERE status = 'active'",
        (),
    )
    credit = sum(billing._spendable_credit_cents(store, when).values())
    deposits = _sum(
        store,
        "SELECT COALESCE(SUM(deposit_cents - deposit_refund_cents), 0)"
        " AS total FROM residencies WHERE status IN ('active', 'paused')",
        (),
    )
    assets = {
        "materials_cents": int(stock["total_value_cents"]),
        "finished_ware_cents": finished_price,
        "work_in_progress_cents": wip_value,
        "kiln_furniture_cents": furniture_value,
        "receivables_cents": receivables,
    }
    total_assets = sum(assets.values())
    liabilities = {
        "gift_cards_cents": gift_cards,
        "firing_credit_cents": credit,
        "residency_deposits_cents": deposits,
    }
    total_liabilities = sum(liabilities.values())
    warnings = []
    if unpriced:
        warnings.append(f"{unpriced} finished piece(s) have no shelf price")
    if finished_rows and costed < len(finished_rows):
        warnings.append(
            f"{len(finished_rows) - costed} finished piece(s)"
            " have no final cost sheet"
        )
    contaminated = buckets.get("contaminated", {}).get("buckets", 0)
    if contaminated:
        warnings.append(f"{contaminated} contaminated glaze bucket(s) at risk")
    if int(stock["below_reorder"]):
        warnings.append(f"{stock['below_reorder']} material(s) below reorder")
    return {
        "on_date": when.isoformat(),
        "assets": assets,
        "total_assets_cents": total_assets,
        "liabilities": liabilities,
        "total_liabilities_cents": total_liabilities,
        "net_position_cents": total_assets - total_liabilities,
        "finished_ware": {
            "pieces": len(finished_rows),
            "shelf_price_cents": finished_price,
            "cost_sheet_cents": finished_cost,
            "costed_pieces": costed,
            "unpriced_pieces": unpriced,
            "locked_margin_cents": finished_price - finished_cost,
        },
        "work_in_progress": {
            "pieces": wip_pieces,
            "clay_value_cents": wip_value,
            "by_status": wip_by_status,
        },
        "materials": stock,
        "kiln_furniture": furniture_by_status,
        "glaze_buckets": buckets,
        "reclaim": reclaim,
        "warnings": warnings,
        "verdict": (
            "net_positive"
            if total_assets > total_liabilities
            else "liabilities_exceed_assets"
            if total_liabilities > 0
            else "empty"
        ),
    }
