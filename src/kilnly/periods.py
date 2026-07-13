"""Accounting periods: month-end close, snapshots and date guards.

The studio's money records are dated (an invoice is issued on a
day, a payment is paid on a day), so the books can be closed for a
window: an accounting period names that window, and closing it
freezes a snapshot of what the window contained -- invoiced,
collected and retail totals inside the window, plus the two
balances the studio carried out of it (gift-card liability and
receivables outstanding as of the period's last day).

Closing is a real state transition, not a label:

- Periods never overlap, so every date belongs to at most one
  period and the guard below is unambiguous.
- A period cannot close while its records contradict themselves
  (a payment dated inside it against a void invoice, a payment
  dated before its invoice was issued, an issued invoice with no
  lines). Drafts left unissued and invoices still unpaid are
  warnings, carried on the snapshot, not blockers: a studio may
  legitimately close a month with money still owed.
- Once closed, ``require_open`` refuses new billing dated inside
  the period. The billing core calls it when issuing an invoice
  and when recording a payment, so backdating into closed books
  is impossible through the API; when no periods exist (or the
  date falls in an open one) behaviour is exactly as before.
- Reopening needs a reason, is counted, and must happen in
  reverse order: a later closed period has to reopen first,
  because its snapshot was taken on top of this one. Snapshots
  are append-only -- reopening keeps them, reclosing adds a new
  one -- so the report can show live totals against the last
  snapshot and flag any variance a reopen let in.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from typing import Any

from .errors import (
    ConflictError,
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .store import Store, grouped_rows, lookup_code_or_id
from .values import now_iso, parse_date, require_choice, require_code, require_text

STATUSES = ("open", "closed")
TOTAL_FIELDS = (
    "invoiced_cents",
    "collected_cents",
    "retail_cents",
    "gift_card_liability_cents",
    "receivables_cents",
)
EXPIRING_SOON_DAYS = 30


def _decorate(row: dict[str, Any], snapshots: list[dict[str, Any]]) -> dict[str, Any]:
    starts = parse_date(str(row["starts_on"]))
    ends = parse_date(str(row["ends_on"]))
    return {
        **row,
        "days": (ends - starts).days + 1,
        "snapshot": snapshots[-1] if snapshots else None,
        "snapshot_count": len(snapshots),
    }


def _snapshots(store: Store, ids: list[int]) -> dict[int, list[dict[str, Any]]]:
    return grouped_rows(
        store, "period_snapshots", "period_id", ids, frozenset({"period_id"})
    )


def get_period(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "accounting_periods", ref)
    if row is None:
        raise NotFoundError(f"accounting period not found: {ref}")
    snapshots = _snapshots(store, [int(row["id"])])
    return _decorate(row, snapshots[int(row["id"])])


def list_periods(store: Store, *, status: str = "") -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, STATUSES, "period status"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM accounting_periods{where}"  # noqa: S608
        " ORDER BY starts_on, id",
        tuple(params),
    )
    snapshots = _snapshots(store, [int(row["id"]) for row in rows])
    return [_decorate(row, snapshots[int(row["id"])]) for row in rows]


def create_period(
    store: Store,
    actor: str,
    *,
    code: str,
    starts_on: str | date,
    ends_on: str | date,
    note: str = "",
) -> dict[str, Any]:
    code = require_code(code, "period code")
    starts = parse_date(starts_on, "period start")
    ends = parse_date(ends_on, "period end")
    if ends < starts:
        raise ValidationError("period end must not be before its start")
    try:
        with store.write(
            actor, "period.create", "accounting_period", detail={"code": code}
        ):
            overlap = store.one(
                "SELECT code, starts_on, ends_on FROM accounting_periods"
                " WHERE starts_on <= ? AND ends_on >= ? ORDER BY starts_on",
                (ends.isoformat(), starts.isoformat()),
            )
            if overlap is not None:
                raise ConflictError(
                    f"period {code} overlaps {overlap['code']}"
                    f" ({overlap['starts_on']}..{overlap['ends_on']})"
                )
            cursor = store.conn.execute(
                "INSERT INTO accounting_periods (code, starts_on, ends_on,"
                " status, note, created_at) VALUES (?, ?, ?, 'open', ?, ?)",
                (code, starts.isoformat(), ends.isoformat(), note.strip(), now_iso()),
            )
            period_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"accounting period already exists: {code}"
        ) from exc
    return get_period(store, period_id)


def period_for_date(store: Store, day: str | date) -> dict[str, Any] | None:
    when = parse_date(day, "date")
    row = store.one(
        "SELECT * FROM accounting_periods"
        " WHERE starts_on <= ? AND ends_on >= ? ORDER BY starts_on LIMIT 1",
        (when.isoformat(), when.isoformat()),
    )
    if row is None:
        return None
    snapshots = _snapshots(store, [int(row["id"])])
    return _decorate(row, snapshots[int(row["id"])])


def require_open(store: Store, day: str | date, what: str) -> None:
    """Refuse billing dated inside a closed period.

    ``what`` completes "cannot <what> on <date>": the billing core
    passes "issue an invoice" / "record a payment". Dates outside
    every period, and dates in an open period, pass untouched.
    """
    when = parse_date(day, "date")
    row = store.one(
        "SELECT code, starts_on, ends_on FROM accounting_periods"
        " WHERE status = 'closed' AND starts_on <= ? AND ends_on >= ?"
        " ORDER BY starts_on LIMIT 1",
        (when.isoformat(), when.isoformat()),
    )
    if row is not None:
        raise TransitionError(
            f"cannot {what} on {when.isoformat()}: accounting period"
            f" {row['code']} ({row['starts_on']}..{row['ends_on']}) is closed;"
            " reopen it first or use a date in an open period"
        )


def _sum(store: Store, sql: str, params: tuple[Any, ...]) -> tuple[int, int]:
    row = store.one(sql, params)
    if row is None:
        return 0, 0
    return int(row["total"] or 0), int(row["n"] or 0)


def _gift_card_liability_cents(store: Store, ends: date) -> int:
    """Unspent card money as of the period's last day.

    Replayed from the append-only event log (the latest event on
    or before ``ends`` carries the balance then), not read from
    today's balance column: a card redeemed next month was still
    a liability at this close. A card already past its expiry on
    ``ends`` no longer counts, sweep or no sweep.
    """
    rows = store.all(
        "SELECT c.expires_on AS expires_on,"
        " (SELECT e.balance_after_cents FROM gift_card_events e"
        "   WHERE e.card_id = c.id AND e.on_date <= ?"
        "   ORDER BY e.on_date DESC, e.id DESC LIMIT 1) AS balance_cents"
        " FROM gift_cards c WHERE c.issued_on <= ?",
        (ends.isoformat(), ends.isoformat()),
    )
    total = 0
    for row in rows:
        if row["balance_cents"] is None:
            continue
        if parse_date(str(row["expires_on"])) < ends:
            continue
        total += int(row["balance_cents"])
    return total


def _receivables_cents(store: Store, ends: date) -> int:
    """Issued-but-unpaid invoice balances as of the last day.

    Lines billed on or before ``ends`` minus payments paid on or
    before ``ends``, per invoice, floored at zero: a payment that
    lands next month does not shrink this close's receivables.
    """
    rows = store.all(
        "SELECT COALESCE((SELECT SUM(amount_cents) FROM invoice_lines"
        "  WHERE invoice_id = i.id), 0) AS total_cents,"
        " COALESCE((SELECT SUM(amount_cents) FROM payments"
        "  WHERE invoice_id = i.id AND paid_on <= ?), 0) AS paid_cents"
        " FROM invoices i"
        " WHERE i.issued_on IS NOT NULL AND i.issued_on <= ?"
        " AND i.status != 'void'",
        (ends.isoformat(), ends.isoformat()),
    )
    return sum(max(0, int(row["total_cents"]) - int(row["paid_cents"])) for row in rows)


def live_totals(store: Store, period: dict[str, Any]) -> dict[str, int]:
    """The period's totals recomputed from today's records."""
    starts = str(period["starts_on"])
    ends = parse_date(str(period["ends_on"]))
    invoiced, invoice_count = _sum(
        store,
        "SELECT COALESCE(SUM(l.amount_cents), 0) AS total,"
        " COUNT(DISTINCT i.id) AS n FROM invoices i"
        " JOIN invoice_lines l ON l.invoice_id = i.id"
        " WHERE i.issued_on BETWEEN ? AND ? AND i.status != 'void'",
        (starts, ends.isoformat()),
    )
    collected, payment_count = _sum(
        store,
        "SELECT COALESCE(SUM(p.amount_cents), 0) AS total,"
        " COUNT(*) AS n FROM payments p"
        " JOIN invoices i ON i.id = p.invoice_id"
        " WHERE p.paid_on BETWEEN ? AND ? AND i.status != 'void'",
        (starts, ends.isoformat()),
    )
    # A sale refunded after the period ended was still retail
    # money at the close; one refunded inside it was not.
    retail, retail_count = _sum(
        store,
        "SELECT COALESCE(SUM(paid_cents), 0) AS total, COUNT(*) AS n"
        " FROM retail_sales WHERE sold_on BETWEEN ? AND ?"
        " AND (refunded_on IS NULL OR refunded_on > ?)",
        (starts, ends.isoformat(), ends.isoformat()),
    )
    return {
        "invoiced_cents": invoiced,
        "collected_cents": collected,
        "retail_cents": retail,
        "gift_card_liability_cents": _gift_card_liability_cents(store, ends),
        "receivables_cents": _receivables_cents(store, ends),
        "invoice_count": invoice_count,
        "payment_count": payment_count,
        "retail_count": retail_count,
    }


def _blockers(store: Store, period: dict[str, Any]) -> list[str]:
    starts, ends = str(period["starts_on"]), str(period["ends_on"])
    blockers: list[str] = []
    void_paid = store.all(
        "SELECT p.id AS payment_id, p.invoice_id AS invoice_id"
        " FROM payments p JOIN invoices i ON i.id = p.invoice_id"
        " WHERE p.paid_on BETWEEN ? AND ? AND i.status = 'void'"
        " ORDER BY p.id",
        (starts, ends),
    )
    for row in void_paid:
        blockers.append(
            f"payment #{row['payment_id']} dated in the period sits on"
            f" void invoice #{row['invoice_id']}"
        )
    early = store.all(
        "SELECT p.id AS payment_id, p.paid_on AS paid_on,"
        " i.issued_on AS issued_on FROM payments p"
        " JOIN invoices i ON i.id = p.invoice_id"
        " WHERE p.paid_on BETWEEN ? AND ? AND i.issued_on IS NOT NULL"
        " AND p.paid_on < i.issued_on ORDER BY p.id",
        (starts, ends),
    )
    for row in early:
        blockers.append(
            f"payment #{row['payment_id']} paid {row['paid_on']} before"
            f" its invoice was issued {row['issued_on']}"
        )
    empty = store.all(
        "SELECT i.id AS invoice_id FROM invoices i"
        " WHERE i.issued_on BETWEEN ? AND ? AND i.status != 'void'"
        " AND NOT EXISTS (SELECT 1 FROM invoice_lines l"
        "  WHERE l.invoice_id = i.id) ORDER BY i.id",
        (starts, ends),
    )
    for row in empty:
        blockers.append(
            f"invoice #{row['invoice_id']} was issued in the period" " with no lines"
        )
    return blockers


def _warnings(store: Store, period: dict[str, Any]) -> list[str]:
    starts, ends = str(period["starts_on"]), str(period["ends_on"])
    warnings: list[str] = []
    drafts = store.all(
        "SELECT id FROM invoices WHERE status = 'draft'"
        " AND substr(created_at, 1, 10) BETWEEN ? AND ? ORDER BY id",
        (starts, ends),
    )
    if drafts:
        ids = ", ".join(f"#{row['id']}" for row in drafts)
        warnings.append(
            f"{len(drafts)} draft invoice(s) created in the period"
            f" are still unissued ({ids})"
        )
    unpaid = store.one(
        "SELECT COUNT(*) AS n FROM invoices"
        " WHERE issued_on BETWEEN ? AND ?"
        " AND status IN ('issued', 'part_paid')",
        (starts, ends),
    )
    if unpaid and int(unpaid["n"]):
        warnings.append(
            f"{int(unpaid['n'])} invoice(s) issued in the period are"
            " still unpaid at the close"
        )
    horizon = (parse_date(ends) + timedelta(days=EXPIRING_SOON_DAYS)).isoformat()
    expiring = store.one(
        "SELECT COUNT(*) AS n,"
        " COALESCE(SUM(balance_cents), 0) AS total FROM gift_cards"
        " WHERE status = 'active' AND balance_cents > 0"
        " AND expires_on > ? AND expires_on <= ?",
        (ends, horizon),
    )
    if expiring and int(expiring["n"]):
        warnings.append(
            f"{int(expiring['n'])} gift card(s) holding"
            f" {int(expiring['total'])} cents expire within"
            f" {EXPIRING_SOON_DAYS} days of the period end"
        )
    return warnings


def close_period(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    on: str | date | None = None,
) -> dict[str, Any]:
    """Close an open period and freeze its snapshot.

    Refused while blockers stand, and for a period that has not
    ended yet: closing the future would guard dates that have not
    happened. Warnings ride along on the result and their count
    is stored on the snapshot.
    """
    closed_on = parse_date(on, "close date") if on else date.today()
    with store.write(actor, "period.close", "accounting_period"):
        period = get_period(store, ref)
        if period["status"] != "open":
            raise TransitionError(
                f"period {period['code']} is already closed"
                f" (closed {period['closed_on']} by {period['closed_by']})"
            )
        if parse_date(str(period["ends_on"])) > closed_on:
            raise TransitionError(
                f"period {period['code']} ends {period['ends_on']};"
                f" it cannot close on {closed_on.isoformat()}"
                " before it has ended"
            )
        blockers = _blockers(store, period)
        if blockers:
            raise ConflictError(
                f"period {period['code']} cannot close:" f" {'; '.join(blockers)}"
            )
        warnings = _warnings(store, period)
        totals = live_totals(store, period)
        cursor = store.conn.execute(
            "INSERT INTO period_snapshots (period_id, invoiced_cents,"
            " collected_cents, retail_cents, gift_card_liability_cents,"
            " receivables_cents, invoice_count, payment_count,"
            " retail_count, warnings_count, captured_on, captured_by,"
            " created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                period["id"],
                totals["invoiced_cents"],
                totals["collected_cents"],
                totals["retail_cents"],
                totals["gift_card_liability_cents"],
                totals["receivables_cents"],
                totals["invoice_count"],
                totals["payment_count"],
                totals["retail_count"],
                len(warnings),
                closed_on.isoformat(),
                require_text(actor, "actor"),
                now_iso(),
            ),
        )
        snapshot_id = int(cursor.lastrowid or 0)
        store.conn.execute(
            "UPDATE accounting_periods SET status = 'closed',"
            " closed_on = ?, closed_by = ? WHERE id = ?",
            (closed_on.isoformat(), require_text(actor, "actor"), period["id"]),
        )
    result = get_period(store, int(period["id"]))
    result["snapshot_id"] = snapshot_id
    result["warnings"] = warnings
    result["blockers"] = []
    return result


def reopen_period(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    reason: str,
    on: str | date | None = None,
) -> dict[str, Any]:
    """Reopen a closed period, with a reason, in reverse order.

    The snapshot history is kept: the next report shows what the
    reopen changed, and reclosing appends a fresh snapshot rather
    than overwriting the one the books were closed with.
    """
    reason = require_text(reason, "reopen reason")
    reopened_on = parse_date(on, "reopen date") if on else date.today()
    with store.write(
        actor,
        "period.reopen",
        "accounting_period",
        detail={"reason": reason},
    ):
        period = get_period(store, ref)
        if period["status"] != "closed":
            raise TransitionError(
                f"period {period['code']} is {period['status']};"
                " only a closed period reopens"
            )
        later = store.one(
            "SELECT code FROM accounting_periods"
            " WHERE status = 'closed' AND starts_on > ?"
            " ORDER BY starts_on LIMIT 1",
            (period["ends_on"],),
        )
        if later is not None:
            raise ConflictError(
                f"period {later['code']} closed after {period['code']};"
                " reopen the later period first"
            )
        store.conn.execute(
            "UPDATE accounting_periods SET status = 'open',"
            " closed_on = NULL, closed_by = '',"
            " reopen_count = reopen_count + 1, last_reopened_on = ?,"
            " last_reopen_reason = ? WHERE id = ?",
            (reopened_on.isoformat(), reason, period["id"]),
        )
    return get_period(store, int(period["id"]))


def period_report(store: Store, ref: str | int) -> dict[str, Any]:
    """Live totals against the last close snapshot, with variance.

    Variance is live minus snapshot per total: zero on a period
    nobody touched after closing, non-zero exactly where a reopen
    (or a hand edit) let the records move. An open, never-closed
    period reports live totals with no snapshot to vary from.
    """
    period = get_period(store, ref)
    live = live_totals(store, period)
    snapshot = period["snapshot"]
    variance: dict[str, int] | None = None
    if snapshot is not None:
        variance = {field: live[field] - int(snapshot[field]) for field in TOTAL_FIELDS}
    return {
        "period": period,
        "code": period["code"],
        "status": period["status"],
        "starts_on": period["starts_on"],
        "ends_on": period["ends_on"],
        "live": live,
        "snapshot": snapshot,
        "snapshot_count": period["snapshot_count"],
        "variance": variance,
        "has_variance": bool(variance and any(variance.values())),
        "blockers": _blockers(store, period),
        "warnings": _warnings(store, period),
    }
