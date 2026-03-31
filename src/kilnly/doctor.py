"""Studio doctor: health, integrity and invariant checks.

Every module guards its own writes, but a database that has lived
for years -- restored from backup, copied between machines, edited
by hand in an emergency -- can drift away from the rules the code
believes it enforces. The doctor is the read-only audit that says
whether the records still agree with each other: SQLite's own
integrity and foreign-key checks, the schema version and table
inventory against this build, the database file's permissions, and
the cross-entity invariants no single module owns (an invoice
marked paid whose payments do not cover its lines, a gift card
worth more than it was issued for, two confirmed bookings on one
wheel at one time, a firing whose kiln is not its load's kiln).

Checks are severity-ranked. An *error* is a broken invariant: the
records contradict each other and a report built on them would lie.
A *warning* is staleness a manager should clear -- an expired pass
still marked active, a booking in the past never closed -- true
records, untidy studio. The doctor never writes; fixing is the
owning module's job, with its audit row. ``--strict`` turns errors
into a negative answer (exit 1) so a backup script or CI job can
gate on a healthy database.
"""

from __future__ import annotations

import json
import os
import stat
from datetime import date
from typing import Any

from .schema import SCHEMA_VERSION, TABLES
from .store import Store
from .values import parse_date

SAMPLE_LIMIT = 5
SEVERITIES = ("error", "warning")


def _check(
    name: str,
    severity: str,
    count: int,
    detail: str,
    samples: list[Any] | None = None,
) -> dict[str, Any]:
    return {
        "name": name,
        "severity": severity,
        "status": "fail" if count else "pass",
        "count": count,
        "detail": detail,
        "samples": (samples or [])[:SAMPLE_LIMIT],
    }


def _counted(
    store: Store,
    name: str,
    severity: str,
    detail: str,
    sql: str,
    params: tuple[Any, ...] = (),
) -> dict[str, Any]:
    """One check from a query whose rows are the offending records."""
    rows = store.all(sql, params)
    samples = [row[next(iter(row))] for row in rows]
    return _check(name, severity, len(rows), detail, samples)


def _structural_checks(store: Store) -> list[dict[str, Any]]:
    checks: list[dict[str, Any]] = []
    integrity = [
        str(row[0]) for row in store.conn.execute("PRAGMA integrity_check").fetchall()
    ]
    bad = [line for line in integrity if line != "ok"]
    checks.append(
        _check(
            "sqlite_integrity",
            "error",
            len(bad),
            "PRAGMA integrity_check reports the file structure sound"
            if not bad
            else "PRAGMA integrity_check found structural damage",
            bad,
        )
    )
    fk_rows = store.conn.execute("PRAGMA foreign_key_check").fetchall()
    checks.append(
        _check(
            "foreign_keys",
            "error",
            len(fk_rows),
            "every foreign key resolves to a parent row"
            if not fk_rows
            else "rows reference parents that no longer exist",
            [f"{row[0]}#{row[1]}" for row in fk_rows],
        )
    )
    version = store.schema_version
    checks.append(
        _check(
            "schema_version",
            "error",
            0 if version == SCHEMA_VERSION else 1,
            f"database schema v{version}, this Kilnly expects " f"v{SCHEMA_VERSION}",
        )
    )
    present = {
        str(row[0])
        for row in store.conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
            " AND name NOT LIKE 'sqlite_%'"
        ).fetchall()
    }
    missing = sorted(TABLES - present)
    extra = sorted(present - TABLES)
    checks.append(
        _check(
            "table_inventory",
            "error",
            len(missing) + len(extra),
            f"{len(present)} tables present, {len(TABLES)} expected"
            + (f"; missing {', '.join(missing)}" if missing else "")
            + (f"; unexpected {', '.join(extra)}" if extra else ""),
            missing + extra,
        )
    )
    if str(store.path) != ":memory:" and store.path.exists():
        mode = stat.S_IMODE(os.stat(store.path).st_mode)
        checks.append(
            _check(
                "database_permissions",
                "warning",
                0 if mode == 0o600 else 1,
                f"database file mode {oct(mode)}; member and finance"
                " records should be 0600",
            )
        )
    return checks


def _money_checks(store: Store, on: date) -> list[dict[str, Any]]:
    iso = on.isoformat()
    return [
        _counted(
            store,
            "invoice_paid_arithmetic",
            "error",
            "invoices marked paid whose payments cover their lines",
            "SELECT i.id FROM invoices i WHERE i.status = 'paid' AND"
            " (SELECT COALESCE(SUM(amount_cents), 0) FROM payments"
            "   WHERE invoice_id = i.id)"
            " < (SELECT COALESCE(SUM(amount_cents), 0)"
            "     FROM invoice_lines WHERE invoice_id = i.id)",
        ),
        _counted(
            store,
            "invoice_overpaid",
            "error",
            "no invoice has taken more than it billed",
            "SELECT i.id FROM invoices i WHERE i.status != 'void' AND"
            " (SELECT COALESCE(SUM(amount_cents), 0) FROM payments"
            "   WHERE invoice_id = i.id)"
            " > (SELECT COALESCE(SUM(amount_cents), 0)"
            "     FROM invoice_lines WHERE invoice_id = i.id)",
        ),
        _counted(
            store,
            "invoice_void_with_payments",
            "error",
            "void invoices hold no payments",
            "SELECT i.id FROM invoices i WHERE i.status = 'void' AND"
            " EXISTS (SELECT 1 FROM payments WHERE invoice_id = i.id)",
        ),
        _counted(
            store,
            "invoice_issued_dates",
            "warning",
            "issued invoices carry issue and due dates",
            "SELECT id FROM invoices WHERE status IN"
            " ('issued', 'part_paid', 'paid')"
            " AND (issued_on IS NULL OR due_on IS NULL"
            "      OR due_on < issued_on)",
        ),
        _counted(
            store,
            "gift_card_balance",
            "error",
            "gift card balances sit between zero and face value",
            "SELECT id FROM gift_cards WHERE balance_cents < 0"
            " OR balance_cents > initial_cents",
        ),
        _counted(
            store,
            "gift_card_expired_active",
            "warning",
            "expired gift cards are closed, not still active",
            "SELECT id FROM gift_cards WHERE status = 'active'"
            " AND expires_on IS NOT NULL AND expires_on < ?",
            (iso,),
        ),
        _counted(
            store,
            "credit_pack_ledger",
            "error",
            "firing-credit packs never spend past their face value",
            "SELECT p.id FROM credit_packs p WHERE"
            " (SELECT COALESCE(SUM(amount_cents), 0) FROM credit_ledger"
            "   WHERE pack_id = p.id) > p.face_cents",
        ),
        _counted(
            store,
            "consignment_split",
            "error",
            "consignment commission plus payout equals the sale price",
            "SELECT id FROM consignments WHERE sold_cents IS NOT NULL"
            " AND COALESCE(commission_cents, 0)"
            "     + COALESCE(payout_cents, 0) != sold_cents",
        ),
        _counted(
            store,
            "retail_split",
            "error",
            "retail studio cut plus maker payout equals money taken",
            "SELECT id FROM retail_sales WHERE refunded_on IS NULL"
            " AND studio_cut_cents + maker_payout_cents != paid_cents",
        ),
        _counted(
            store,
            "commission_deposit",
            "error",
            "commission deposits never exceed the quoted price",
            "SELECT id FROM commissions" " WHERE deposit_cents > quoted_cents",
        ),
        _counted(
            store,
            "material_stock_negative",
            "error",
            "material stock never runs below zero",
            "SELECT material_id FROM material_movements"
            " GROUP BY material_id HAVING SUM(signed_grams) < 0",
        ),
    ]


def _studio_checks(store: Store, on: date) -> list[dict[str, Any]]:
    iso = on.isoformat()
    return [
        _counted(
            store,
            "booking_overlap",
            "error",
            "no resource is double-booked at one time",
            "SELECT a.id FROM bookings a JOIN bookings b"
            " ON a.resource_id = b.resource_id AND a.id < b.id"
            " AND a.on_date = b.on_date"
            " AND a.status = 'booked' AND b.status = 'booked'"
            " AND a.start_min < b.end_min AND b.start_min < a.end_min",
        ),
        _counted(
            store,
            "booking_stale",
            "warning",
            "past bookings are closed out, not left booked",
            "SELECT id FROM bookings WHERE status = 'booked'" " AND on_date < ?",
            (iso,),
        ),
        _counted(
            store,
            "shelf_rental_overlap",
            "error",
            "no shelf is rented to two members at once",
            "SELECT a.id FROM shelf_rentals a JOIN shelf_rentals b"
            " ON a.shelf_id = b.shelf_id AND a.id < b.id"
            " AND a.status = 'active' AND b.status = 'active'"
            " AND a.starts_on <= b.ends_on AND b.starts_on <= a.ends_on",
        ),
        _counted(
            store,
            "shelf_rental_expired_active",
            "warning",
            "shelf rentals past their end date are closed",
            "SELECT id FROM shelf_rentals WHERE status = 'active'" " AND ends_on < ?",
            (iso,),
        ),
        _counted(
            store,
            "pass_visits",
            "error",
            "passes never record more visits than they sold",
            "SELECT id FROM passes WHERE visits_used > visits_total"
            " OR visits_used < 0",
        ),
        _counted(
            store,
            "pass_expired_active",
            "warning",
            "expired passes are closed, not still active",
            "SELECT id FROM passes WHERE status = 'active'" " AND expires_on < ?",
            (iso,),
        ),
        _counted(
            store,
            "piece_sold_record",
            "error",
            "sold pieces carry a sale date and price",
            "SELECT id FROM pieces WHERE status = 'sold'"
            " AND (sold_on IS NULL OR sold_price_cents IS NULL)",
        ),
        _counted(
            store,
            "piece_future_dates",
            "warning",
            "piece lifecycle dates are not in the future",
            "SELECT id FROM pieces WHERE thrown_on > ?"
            " OR (drying_since IS NOT NULL AND drying_since > ?)",
            (iso, iso),
        ),
        _counted(
            store,
            "firing_dates",
            "error",
            "firings finish no earlier than they start",
            "SELECT id FROM firings WHERE finished_on IS NOT NULL"
            " AND started_on IS NOT NULL AND finished_on < started_on",
        ),
        _counted(
            store,
            "firing_load_kiln",
            "error",
            "a firing runs in the kiln its load was packed for",
            "SELECT f.id FROM firings f JOIN loads l ON l.id = f.load_id"
            " WHERE f.kiln_id != l.kiln_id",
        ),
        _counted(
            store,
            "commission_lifecycle",
            "warning",
            "delivered commissions were ready before delivery",
            "SELECT id FROM commissions WHERE status = 'delivered'"
            " AND (ready_on IS NULL OR delivered_on IS NULL"
            "      OR delivered_on < ready_on)",
        ),
    ]


def _audit_checks(store: Store, on: date) -> list[dict[str, Any]]:
    checks = [
        _counted(
            store,
            "audit_actor",
            "error",
            "every audit row names its actor",
            "SELECT id FROM audit_log WHERE TRIM(actor) = ''",
        ),
        _counted(
            store,
            "audit_future",
            "warning",
            "audit timestamps are not in the future",
            "SELECT id FROM audit_log WHERE substr(created_at, 1, 10) > ?",
            (on.isoformat(),),
        ),
    ]
    malformed: list[int] = []
    for row in store.all("SELECT id, detail FROM audit_log"):
        try:
            json.loads(str(row["detail"]))
        except (ValueError, TypeError):
            malformed.append(int(row["id"]))
    checks.append(
        _check(
            "audit_detail_json",
            "warning",
            len(malformed),
            "audit detail payloads are valid JSON",
            malformed,
        )
    )
    return checks


def _metrics(store: Store, on: date) -> dict[str, Any]:
    """Cheap operational metrics beside the verdict.

    Row counts come from the TABLES allowlist only, so the dynamic
    identifiers here are as closed as everywhere else in Kilnly.
    """
    counts: dict[str, int] = {}
    for table in sorted(TABLES):
        row = store.one(f"SELECT COUNT(*) AS n FROM {table}")  # noqa: S608
        counts[table] = int(row["n"]) if row else 0
    busiest = sorted(counts.items(), key=lambda item: -item[1])[:10]
    page_count = int(store.conn.execute("PRAGMA page_count").fetchone()[0])
    page_size = int(store.conn.execute("PRAGMA page_size").fetchone()[0])
    recent = store.one(
        "SELECT COUNT(*) AS n, COUNT(DISTINCT actor) AS actors"
        " FROM audit_log WHERE substr(created_at, 1, 10) >="
        " date(?, '-30 days')",
        (on.isoformat(),),
    )
    return {
        "tables": len(counts),
        "rows_total": sum(counts.values()),
        "busiest_tables": [
            {"table": name, "rows": rows} for name, rows in busiest if rows
        ],
        "database_bytes": page_count * page_size,
        "audit_entries_30d": int(recent["n"]) if recent else 0,
        "audit_actors_30d": int(recent["actors"]) if recent else 0,
    }


def run_doctor(store: Store, *, on: str | date | None = None) -> dict[str, Any]:
    """Run every health check and return the ranked report."""
    day = parse_date(on, "doctor date") if on else date.today()
    checks = (
        _structural_checks(store)
        + _money_checks(store, day)
        + _studio_checks(store, day)
        + _audit_checks(store, day)
    )
    errors = sum(c["count"] for c in checks if c["severity"] == "error")
    warnings = sum(c["count"] for c in checks if c["severity"] == "warning")
    failed = [c for c in checks if c["status"] == "fail"]
    return {
        "on_date": day.isoformat(),
        "ok": errors == 0,
        "verdict": (
            "healthy" if not failed else "attention" if not errors else "unhealthy"
        ),
        "checks_run": len(checks),
        "checks_failed": len(failed),
        "errors": errors,
        "warnings": warnings,
        "checks": checks,
        "metrics": _metrics(store, day),
    }
