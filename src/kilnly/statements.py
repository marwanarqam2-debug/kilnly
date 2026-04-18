"""Member annual statements and the studio tax summary.

Two read-only reports over the money tables that already exist:

- ``member_statement`` gathers one member's year across every
  stream that records them: invoices issued and paid (split cash
  vs gift-card / firing-credit settlement), the invoiced charge
  types behind those invoices (shelf rent, class fees, membership
  charges, commission deposits and balances, credit packs, gift
  cards, firing fees and the rest, grouped by the billing core's
  source type), firing-credit packs bought / redeemed / expired,
  gift cards bought and redeemed against their invoices, retail
  purchases where the sale's free-text buyer exactly matches the
  member's code or name, retail sales of ware they made (gross,
  studio cut, maker payout), commissions they are making, shelf
  rentals and course enrolments. A monthly breakdown and a
  year-over-year comparison ride along.
- ``tax_summary`` gathers the studio's gross receipts for a year
  or quarter by stream on a cash basis: cash invoice payments,
  retail sales net of refunds paid in the window, and wholesale
  payments. Gift-card and firing-credit settlements are reported
  separately and excluded from gross receipts, because that money
  was already counted when the card or pack was sold (and invoiced
  to its purchaser); counting the redemption too would double it.
  Consignment gross is a memo line for the same reason: the
  studio's share reaches the books as an invoiced commission to
  the maker, and the rest is the maker's payout, not studio
  receipts. Receivables, gift-card liability and firing-credit
  liability are replayed as of the window's last day, not read
  from today's balances.

No table in the schema records a sales-tax amount or rate, so the
tax summary reports ``sales_tax_collected_cents`` as ``None`` with
a note rather than inventing a rate. Amounts are integer cents
throughout, as everywhere in Kilnly.
"""

from __future__ import annotations

import calendar
from datetime import date
from typing import Any

from . import members
from .errors import ValidationError
from .store import Store
from .values import parse_date, require_range

CASH_METHODS = ("cash", "card", "transfer")
SOURCE_LABELS = {
    "manual": "manual lines",
    "load_item": "firing fees",
    "shelf_rental": "shelf rent",
    "course_enrollment": "class fees",
    "membership_charge": "membership charges",
    "commission_deposit": "commission deposits",
    "commission_balance": "commission balances",
    "credit_pack": "firing credit packs",
    "gift_card": "gift cards",
    "consignment_commission": "consignment commission",
    "queue_rush": "queue rush boosts",
    "booking": "bookings",
    "pass": "open-studio passes",
}


def _year_window(year: int) -> tuple[date, date]:
    require_range(year, 2000, 2100, "year")
    return date(year, 1, 1), date(year, 12, 31)


def _window(year: int, quarter: int) -> tuple[date, date]:
    require_range(quarter, 0, 4, "quarter")
    start, end = _year_window(year)
    if quarter == 0:
        return start, end
    first_month = (quarter - 1) * 3 + 1
    last_month = first_month + 2
    start = date(year, first_month, 1)
    end = date(year, last_month, calendar.monthrange(year, last_month)[1])
    return start, end


def _sum(store: Store, sql: str, params: tuple[Any, ...]) -> tuple[int, int]:
    row = store.one(sql, params)
    if row is None:
        return 0, 0
    return int(row["total"] or 0), int(row["n"] or 0)


def _receivables_cents(store: Store, ends: date, member_id: int | None = None) -> int:
    """Issued-but-unpaid member invoice balances as of ``ends``."""
    clause = " AND i.member_id = ?" if member_id is not None else ""
    params: tuple[Any, ...] = (ends.isoformat(), ends.isoformat())
    if member_id is not None:
        params = (*params, member_id)
    rows = store.all(
        "SELECT COALESCE((SELECT SUM(amount_cents) FROM invoice_lines"  # noqa: S608
        "  WHERE invoice_id = i.id), 0) AS total_cents,"
        " COALESCE((SELECT SUM(amount_cents) FROM payments"
        "  WHERE invoice_id = i.id AND paid_on <= ?), 0) AS paid_cents"
        " FROM invoices i"
        " WHERE i.issued_on IS NOT NULL AND i.issued_on <= ?"
        f" AND i.status != 'void'{clause}",
        params,
    )
    return sum(max(0, int(row["total_cents"]) - int(row["paid_cents"])) for row in rows)


def _gift_liability_cents(store: Store, ends: date) -> int:
    """Unspent gift-card money as of ``ends``, replayed from events."""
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


def _member_core(
    store: Store, member_id: int, start: date, end: date
) -> dict[str, int]:
    invoiced, invoice_count = _sum(
        store,
        "SELECT COALESCE(SUM(l.amount_cents), 0) AS total,"
        " COUNT(DISTINCT i.id) AS n FROM invoices i"
        " JOIN invoice_lines l ON l.invoice_id = i.id"
        " WHERE i.member_id = ? AND i.issued_on BETWEEN ? AND ?"
        " AND i.status != 'void'",
        (member_id, start.isoformat(), end.isoformat()),
    )
    paid, payment_count = _sum(
        store,
        "SELECT COALESCE(SUM(p.amount_cents), 0) AS total, COUNT(*) AS n"
        " FROM payments p JOIN invoices i ON i.id = p.invoice_id"
        " WHERE i.member_id = ? AND p.paid_on BETWEEN ? AND ?"
        " AND i.status != 'void'",
        (member_id, start.isoformat(), end.isoformat()),
    )
    return {
        "invoiced_cents": invoiced,
        "invoice_count": invoice_count,
        "paid_cents": paid,
        "payment_count": payment_count,
        "outstanding_at_year_end_cents": _receivables_cents(store, end, member_id),
    }


def _delta(current: int, previous: int) -> dict[str, Any]:
    return {
        "current_cents": current,
        "previous_cents": previous,
        "delta_cents": current - previous,
        "delta_tenths_pct": (
            round(1000 * (current - previous) / previous) if previous else None
        ),
    }


def member_statement(
    store: Store, member_ref: str | int, *, year: int
) -> dict[str, Any]:
    """One member's annual statement across every money stream."""
    member = members.get_member(store, member_ref)
    member_id = int(member["id"])
    start, end = _year_window(year)
    window = (start.isoformat(), end.isoformat())
    core = _member_core(store, member_id, start, end)

    paid_by_method = {
        str(row["method"]): int(row["total"])
        for row in store.all(
            "SELECT p.method AS method, SUM(p.amount_cents) AS total"
            " FROM payments p JOIN invoices i ON i.id = p.invoice_id"
            " WHERE i.member_id = ? AND p.paid_on BETWEEN ? AND ?"
            " AND i.status != 'void' GROUP BY p.method",
            (member_id, *window),
        )
    }
    paid_cash = sum(paid_by_method.get(method, 0) for method in CASH_METHODS)

    by_source: list[dict[str, Any]] = [
        {
            "source_type": str(row["source_type"]),
            "label": SOURCE_LABELS.get(
                str(row["source_type"]), str(row["source_type"]).replace("_", " ")
            ),
            "lines": int(row["n"]),
            "amount_cents": int(row["total"]),
        }
        for row in store.all(
            "SELECT l.source_type AS source_type, COUNT(*) AS n,"
            " SUM(l.amount_cents) AS total FROM invoices i"
            " JOIN invoice_lines l ON l.invoice_id = i.id"
            " WHERE i.member_id = ? AND i.issued_on BETWEEN ? AND ?"
            " AND i.status != 'void' GROUP BY l.source_type"
            " ORDER BY total DESC, l.source_type",
            (member_id, *window),
        )
    ]
    source_total: dict[str, int] = {
        str(row["source_type"]): int(row["amount_cents"]) for row in by_source
    }

    credit_bought_face, credit_packs = _sum(
        store,
        "SELECT COALESCE(SUM(face_cents), 0) AS total, COUNT(*) AS n"
        " FROM credit_packs WHERE member_id = ?"
        " AND purchased_on BETWEEN ? AND ?",
        (member_id, *window),
    )
    credit_bought_price, _ = _sum(
        store,
        "SELECT COALESCE(SUM(price_cents), 0) AS total, COUNT(*) AS n"
        " FROM credit_packs WHERE member_id = ?"
        " AND purchased_on BETWEEN ? AND ?",
        (member_id, *window),
    )
    credit_ledger: dict[str, int] = {}
    for kind in ("redeem", "expire", "refund"):
        amount, _ = _sum(
            store,
            "SELECT COALESCE(SUM(-l.amount_cents), 0) AS total, COUNT(*) AS n"
            " FROM credit_ledger l JOIN credit_packs p ON p.id = l.pack_id"
            " WHERE p.member_id = ? AND l.kind = ?"
            " AND l.recorded_on BETWEEN ? AND ?",
            (member_id, kind, *window),
        )
        credit_ledger[kind] = amount
    credit_balance_end, _ = _sum(
        store,
        "SELECT COALESCE(SUM(l.amount_cents), 0) AS total, COUNT(*) AS n"
        " FROM credit_ledger l JOIN credit_packs p ON p.id = l.pack_id"
        " WHERE p.member_id = ? AND l.recorded_on <= ?",
        (member_id, end.isoformat()),
    )

    gift_bought, gift_cards_bought = _sum(
        store,
        "SELECT COALESCE(SUM(initial_cents), 0) AS total, COUNT(*) AS n"
        " FROM gift_cards WHERE purchaser_member_id = ?"
        " AND issued_on BETWEEN ? AND ?",
        (member_id, *window),
    )
    gift_redeemed, _ = _sum(
        store,
        "SELECT COALESCE(SUM(-e.amount_cents), 0) AS total, COUNT(*) AS n"
        " FROM gift_card_events e JOIN invoices i ON i.id = e.invoice_id"
        " WHERE i.member_id = ? AND e.kind = 'redeem'"
        " AND e.on_date BETWEEN ? AND ?",
        (member_id, *window),
    )
    gift_refunded, _ = _sum(
        store,
        "SELECT COALESCE(SUM(e.amount_cents), 0) AS total, COUNT(*) AS n"
        " FROM gift_card_events e JOIN gift_cards c ON c.id = e.card_id"
        " WHERE c.purchaser_member_id = ? AND e.kind = 'refund'"
        " AND e.on_date BETWEEN ? AND ?",
        (member_id, *window),
    )

    buyer_names = (str(member["code"]).lower(), str(member["name"]).lower())
    retail_bought_gross, retail_bought_count = _sum(
        store,
        "SELECT COALESCE(SUM(paid_cents), 0) AS total, COUNT(*) AS n"
        " FROM retail_sales WHERE LOWER(buyer) IN (?, ?)"
        " AND sold_on BETWEEN ? AND ?",
        (*buyer_names, *window),
    )
    retail_bought_refunded, _ = _sum(
        store,
        "SELECT COALESCE(SUM(paid_cents), 0) AS total, COUNT(*) AS n"
        " FROM retail_sales WHERE LOWER(buyer) IN (?, ?)"
        " AND refunded_on BETWEEN ? AND ?",
        (*buyer_names, *window),
    )
    maker_gross, maker_sales = _sum(
        store,
        "SELECT COALESCE(SUM(s.paid_cents), 0) AS total, COUNT(*) AS n"
        " FROM retail_sales s JOIN pieces p ON p.id = s.piece_id"
        " WHERE p.member_id = ? AND s.sold_on BETWEEN ? AND ?"
        " AND (s.refunded_on IS NULL OR s.refunded_on > ?)",
        (member_id, *window, end.isoformat()),
    )
    maker_payout, _ = _sum(
        store,
        "SELECT COALESCE(SUM(s.maker_payout_cents), 0) AS total, COUNT(*) AS n"
        " FROM retail_sales s JOIN pieces p ON p.id = s.piece_id"
        " WHERE p.member_id = ? AND s.sold_on BETWEEN ? AND ?"
        " AND (s.refunded_on IS NULL OR s.refunded_on > ?)",
        (member_id, *window, end.isoformat()),
    )
    maker_studio_cut, _ = _sum(
        store,
        "SELECT COALESCE(SUM(s.studio_cut_cents), 0) AS total, COUNT(*) AS n"
        " FROM retail_sales s JOIN pieces p ON p.id = s.piece_id"
        " WHERE p.member_id = ? AND s.sold_on BETWEEN ? AND ?"
        " AND (s.refunded_on IS NULL OR s.refunded_on > ?)",
        (member_id, *window, end.isoformat()),
    )

    commissions_quoted, commission_count = _sum(
        store,
        "SELECT COALESCE(SUM(quoted_cents), 0) AS total, COUNT(*) AS n"
        " FROM commissions WHERE member_id = ?"
        " AND quoted_on BETWEEN ? AND ?",
        (member_id, *window),
    )
    commissions_delivered, delivered_count = _sum(
        store,
        "SELECT COALESCE(SUM(quoted_cents), 0) AS total, COUNT(*) AS n"
        " FROM commissions WHERE member_id = ?"
        " AND delivered_on BETWEEN ? AND ?",
        (member_id, *window),
    )
    commission_refunds, _ = _sum(
        store,
        "SELECT COALESCE(SUM(refund_cents), 0) AS total, COUNT(*) AS n"
        " FROM commissions WHERE member_id = ?"
        " AND cancelled_on BETWEEN ? AND ?",
        (member_id, *window),
    )

    shelf_fees, shelf_rentals = _sum(
        store,
        "SELECT COALESCE(SUM(fee_cents), 0) AS total, COUNT(*) AS n"
        " FROM shelf_rentals WHERE member_id = ?"
        " AND starts_on <= ? AND ends_on >= ? AND status != 'cancelled'",
        (member_id, end.isoformat(), start.isoformat()),
    )
    shelf_refunds, _ = _sum(
        store,
        "SELECT COALESCE(SUM(refund_cents), 0) AS total, COUNT(*) AS n"
        " FROM shelf_rentals WHERE member_id = ?"
        " AND ended_on BETWEEN ? AND ?",
        (member_id, *window),
    )
    enrolments, enrolment_count = _sum(
        store,
        "SELECT COALESCE(SUM(c.price_cents), 0) AS total, COUNT(*) AS n"
        " FROM course_enrollments e JOIN courses c ON c.id = e.course_id"
        " WHERE e.member_id = ? AND e.enrolled_on BETWEEN ? AND ?"
        " AND e.status != 'cancelled'",
        (member_id, *window),
    )
    class_refunds, _ = _sum(
        store,
        "SELECT COALESCE(SUM(refund_cents), 0) AS total, COUNT(*) AS n"
        " FROM course_enrollments WHERE member_id = ?"
        " AND cancelled_on BETWEEN ? AND ?",
        (member_id, *window),
    )
    membership_charges: dict[str, int] = {}
    for status in ("invoiced", "due", "waived"):
        amount, _ = _sum(
            store,
            "SELECT COALESCE(SUM(mc.amount_cents), 0) AS total, COUNT(*) AS n"
            " FROM membership_charges mc"
            " JOIN memberships m ON m.id = mc.membership_id"
            " WHERE m.member_id = ? AND mc.status = ?"
            " AND mc.period LIKE ?",
            (member_id, status, f"{year}-%"),
        )
        membership_charges[status] = amount

    monthly: list[dict[str, Any]] = []
    for month in range(1, 13):
        prefix = f"{year}-{month:02d}"
        invoiced_m, _ = _sum(
            store,
            "SELECT COALESCE(SUM(l.amount_cents), 0) AS total, COUNT(*) AS n"
            " FROM invoices i JOIN invoice_lines l ON l.invoice_id = i.id"
            " WHERE i.member_id = ? AND substr(i.issued_on, 1, 7) = ?"
            " AND i.status != 'void'",
            (member_id, prefix),
        )
        paid_m, _ = _sum(
            store,
            "SELECT COALESCE(SUM(p.amount_cents), 0) AS total, COUNT(*) AS n"
            " FROM payments p JOIN invoices i ON i.id = p.invoice_id"
            " WHERE i.member_id = ? AND substr(p.paid_on, 1, 7) = ?"
            " AND i.status != 'void'",
            (member_id, prefix),
        )
        retail_m, _ = _sum(
            store,
            "SELECT COALESCE(SUM(paid_cents), 0) AS total, COUNT(*) AS n"
            " FROM retail_sales WHERE LOWER(buyer) IN (?, ?)"
            " AND substr(sold_on, 1, 7) = ?"
            " AND (refunded_on IS NULL OR substr(refunded_on, 1, 7) > ?)",
            (*buyer_names, prefix, prefix),
        )
        monthly.append(
            {
                "month": prefix,
                "invoiced_cents": invoiced_m,
                "paid_cents": paid_m,
                "retail_bought_cents": retail_m,
            }
        )

    prev_start, prev_end = _year_window(year - 1)
    previous = _member_core(store, member_id, prev_start, prev_end)

    return {
        "member_code": member["code"],
        "member_name": member["name"],
        "member_kind": member["kind"],
        "year": year,
        **core,
        "paid_cash_cents": paid_cash,
        "paid_gift_card_cents": paid_by_method.get("gift_card", 0),
        "paid_firing_credit_cents": paid_by_method.get("firing_credit", 0),
        "paid_by_method": paid_by_method,
        "invoiced_by_source": by_source,
        "shelf_rent_invoiced_cents": source_total.get("shelf_rental", 0),
        "class_fees_invoiced_cents": source_total.get("course_enrollment", 0),
        "membership_invoiced_cents": source_total.get("membership_charge", 0),
        "commission_invoiced_cents": source_total.get("commission_deposit", 0)
        + source_total.get("commission_balance", 0),
        "firing_fees_invoiced_cents": source_total.get("load_item", 0),
        "firing_credit": {
            "packs_bought": credit_packs,
            "face_bought_cents": credit_bought_face,
            "price_paid_cents": credit_bought_price,
            "redeemed_cents": credit_ledger["redeem"],
            "expired_cents": credit_ledger["expire"],
            "refunded_cents": credit_ledger["refund"],
            "balance_at_year_end_cents": credit_balance_end,
        },
        "gift_cards": {
            "cards_bought": gift_cards_bought,
            "bought_cents": gift_bought,
            "redeemed_against_member_invoices_cents": gift_redeemed,
            "refunded_to_cards_cents": gift_refunded,
        },
        "retail_bought": {
            "purchases": retail_bought_count,
            "gross_cents": retail_bought_gross,
            "refunded_cents": retail_bought_refunded,
            "net_cents": retail_bought_gross - retail_bought_refunded,
            "buyer_match": "exact member code or name (case-insensitive)",
        },
        "retail_made": {
            "sales": maker_sales,
            "gross_cents": maker_gross,
            "studio_cut_cents": maker_studio_cut,
            "maker_payout_cents": maker_payout,
        },
        "commissions": {
            "quoted": commission_count,
            "quoted_cents": commissions_quoted,
            "delivered": delivered_count,
            "delivered_cents": commissions_delivered,
            "refund_cents": commission_refunds,
        },
        "shelf_rentals": {
            "rentals_overlapping_year": shelf_rentals,
            "fees_cents": shelf_fees,
            "refund_cents": shelf_refunds,
        },
        "classes": {
            "enrolments": enrolment_count,
            "course_price_cents": enrolments,
            "refund_cents": class_refunds,
        },
        "membership_charges_cents": membership_charges,
        "monthly": monthly,
        "year_over_year": {
            "previous_year": year - 1,
            "invoiced": _delta(core["invoiced_cents"], previous["invoiced_cents"]),
            "paid": _delta(core["paid_cents"], previous["paid_cents"]),
            "outstanding_at_year_end": _delta(
                core["outstanding_at_year_end_cents"],
                previous["outstanding_at_year_end_cents"],
            ),
        },
        "notes": [
            "Gift-card and firing-credit payments settle invoices"
            " without new cash; that money was counted when the card"
            " or pack was bought.",
            "Retail purchases match the sale buyer text exactly to"
            " the member code or name; other spellings are not"
            " attributed.",
        ],
    }


def tax_summary(store: Store, *, year: int, quarter: int = 0) -> dict[str, Any]:
    """Studio gross receipts by stream for a year or quarter."""
    start, end = _window(year, quarter)
    window = (start.isoformat(), end.isoformat())

    invoiced, invoice_count = _sum(
        store,
        "SELECT COALESCE(SUM(l.amount_cents), 0) AS total,"
        " COUNT(DISTINCT i.id) AS n FROM invoices i"
        " JOIN invoice_lines l ON l.invoice_id = i.id"
        " WHERE i.issued_on BETWEEN ? AND ? AND i.status != 'void'",
        window,
    )
    paid_by_method = {
        str(row["method"]): int(row["total"])
        for row in store.all(
            "SELECT p.method AS method, SUM(p.amount_cents) AS total"
            " FROM payments p JOIN invoices i ON i.id = p.invoice_id"
            " WHERE p.paid_on BETWEEN ? AND ? AND i.status != 'void'"
            " GROUP BY p.method",
            window,
        )
    }
    invoice_cash = sum(paid_by_method.get(m, 0) for m in CASH_METHODS)
    invoiced_by_source: list[dict[str, Any]] = [
        {
            "source_type": str(row["source_type"]),
            "label": SOURCE_LABELS.get(
                str(row["source_type"]), str(row["source_type"]).replace("_", " ")
            ),
            "amount_cents": int(row["total"]),
        }
        for row in store.all(
            "SELECT l.source_type AS source_type,"
            " SUM(l.amount_cents) AS total FROM invoices i"
            " JOIN invoice_lines l ON l.invoice_id = i.id"
            " WHERE i.issued_on BETWEEN ? AND ? AND i.status != 'void'"
            " GROUP BY l.source_type ORDER BY total DESC, l.source_type",
            window,
        )
    ]

    retail_gross, retail_count = _sum(
        store,
        "SELECT COALESCE(SUM(paid_cents), 0) AS total, COUNT(*) AS n"
        " FROM retail_sales WHERE sold_on BETWEEN ? AND ?",
        window,
    )
    retail_refunds, refund_count = _sum(
        store,
        "SELECT COALESCE(SUM(paid_cents), 0) AS total, COUNT(*) AS n"
        " FROM retail_sales WHERE refunded_on BETWEEN ? AND ?",
        window,
    )
    retail_studio_cut, _ = _sum(
        store,
        "SELECT COALESCE(SUM(studio_cut_cents), 0) AS total, COUNT(*) AS n"
        " FROM retail_sales WHERE sold_on BETWEEN ? AND ?"
        " AND (refunded_on IS NULL OR refunded_on > ?)",
        (*window, end.isoformat()),
    )
    retail_maker_payout, _ = _sum(
        store,
        "SELECT COALESCE(SUM(maker_payout_cents), 0) AS total, COUNT(*) AS n"
        " FROM retail_sales WHERE sold_on BETWEEN ? AND ?"
        " AND (refunded_on IS NULL OR refunded_on > ?)",
        (*window, end.isoformat()),
    )

    wholesale_invoiced, wholesale_invoice_count = _sum(
        store,
        "SELECT COALESCE(SUM(total_cents - credit_cents), 0) AS total,"
        " COUNT(*) AS n FROM wholesale_invoices"
        " WHERE issued_on BETWEEN ? AND ? AND status != 'void'",
        window,
    )
    wholesale_paid, _ = _sum(
        store,
        "SELECT COALESCE(SUM(p.amount_cents), 0) AS total, COUNT(*) AS n"
        " FROM wholesale_payments p"
        " JOIN wholesale_invoices i ON i.id = p.invoice_id"
        " WHERE p.paid_on BETWEEN ? AND ? AND i.status != 'void'",
        window,
    )
    wholesale_rows = store.all(
        "SELECT COALESCE((SELECT SUM(amount_cents) FROM wholesale_payments"
        "  WHERE invoice_id = i.id AND paid_on <= ?), 0) AS paid_cents,"
        " i.total_cents AS total_cents, i.credit_cents AS credit_cents"
        " FROM wholesale_invoices i"
        " WHERE i.issued_on <= ? AND i.status != 'void'",
        (end.isoformat(), end.isoformat()),
    )
    wholesale_receivables = sum(
        max(
            0,
            int(row["total_cents"]) - int(row["credit_cents"]) - int(row["paid_cents"]),
        )
        for row in wholesale_rows
    )

    gift_sold, gift_cards_sold = _sum(
        store,
        "SELECT COALESCE(SUM(initial_cents), 0) AS total, COUNT(*) AS n"
        " FROM gift_cards WHERE issued_on BETWEEN ? AND ?",
        window,
    )
    gift_invoiced, _ = _sum(
        store,
        "SELECT COALESCE(SUM(initial_cents), 0) AS total, COUNT(*) AS n"
        " FROM gift_cards WHERE issued_on BETWEEN ? AND ?"
        " AND invoice_id IS NOT NULL",
        window,
    )
    gift_redeemed, _ = _sum(
        store,
        "SELECT COALESCE(SUM(-amount_cents), 0) AS total, COUNT(*) AS n"
        " FROM gift_card_events WHERE kind = 'redeem'"
        " AND on_date BETWEEN ? AND ?",
        window,
    )
    gift_expired, _ = _sum(
        store,
        "SELECT COALESCE(SUM(-amount_cents), 0) AS total, COUNT(*) AS n"
        " FROM gift_card_events WHERE kind = 'expire'"
        " AND on_date BETWEEN ? AND ?",
        window,
    )

    credit_face, credit_packs = _sum(
        store,
        "SELECT COALESCE(SUM(face_cents), 0) AS total, COUNT(*) AS n"
        " FROM credit_packs WHERE purchased_on BETWEEN ? AND ?",
        window,
    )
    credit_price, _ = _sum(
        store,
        "SELECT COALESCE(SUM(price_cents), 0) AS total, COUNT(*) AS n"
        " FROM credit_packs WHERE purchased_on BETWEEN ? AND ?",
        window,
    )
    credit_redeemed, _ = _sum(
        store,
        "SELECT COALESCE(SUM(-amount_cents), 0) AS total, COUNT(*) AS n"
        " FROM credit_ledger WHERE kind = 'redeem'"
        " AND recorded_on BETWEEN ? AND ?",
        window,
    )
    credit_expired, _ = _sum(
        store,
        "SELECT COALESCE(SUM(-amount_cents), 0) AS total, COUNT(*) AS n"
        " FROM credit_ledger WHERE kind = 'expire'"
        " AND recorded_on BETWEEN ? AND ?",
        window,
    )
    credit_liability, _ = _sum(
        store,
        "SELECT COALESCE(SUM(amount_cents), 0) AS total, COUNT(*) AS n"
        " FROM credit_ledger WHERE recorded_on <= ?",
        (end.isoformat(),),
    )

    consignment_gross, consignment_sales = _sum(
        store,
        "SELECT COALESCE(SUM(sold_cents), 0) AS total, COUNT(*) AS n"
        " FROM consignments WHERE sold_on BETWEEN ? AND ?",
        window,
    )
    consignment_commission, _ = _sum(
        store,
        "SELECT COALESCE(SUM(commission_cents), 0) AS total, COUNT(*) AS n"
        " FROM consignments WHERE sold_on BETWEEN ? AND ?",
        window,
    )
    layaway_paid, _ = _sum(
        store,
        "SELECT COALESCE(SUM(amount_cents), 0) AS total, COUNT(*) AS n"
        " FROM layaway_payments WHERE paid_on BETWEEN ? AND ?",
        window,
    )
    commission_refunds, _ = _sum(
        store,
        "SELECT COALESCE(SUM(refund_cents), 0) AS total, COUNT(*) AS n"
        " FROM commissions WHERE cancelled_on BETWEEN ? AND ?",
        window,
    )
    class_refunds, _ = _sum(
        store,
        "SELECT COALESCE(SUM(refund_cents), 0) AS total, COUNT(*) AS n"
        " FROM course_enrollments WHERE cancelled_on BETWEEN ? AND ?",
        window,
    )
    shelf_refunds, _ = _sum(
        store,
        "SELECT COALESCE(SUM(refund_cents), 0) AS total, COUNT(*) AS n"
        " FROM shelf_rentals WHERE ended_on BETWEEN ? AND ?",
        window,
    )

    retail_net = retail_gross - retail_refunds
    gross_receipts = invoice_cash + retail_net + wholesale_paid
    member_receivables = _receivables_cents(store, end)

    return {
        "year": year,
        "quarter": quarter or None,
        "starts_on": start.isoformat(),
        "ends_on": end.isoformat(),
        "basis": "cash receipts; accrual invoiced totals shown separately",
        "gross_receipts_cents": gross_receipts,
        "streams_cents": {
            "invoice_cash_payments": invoice_cash,
            "retail_net": retail_net,
            "wholesale_payments": wholesale_paid,
        },
        "invoices": {
            "invoiced_cents": invoiced,
            "invoice_count": invoice_count,
            "cash_paid_cents": invoice_cash,
            "gift_card_settled_cents": paid_by_method.get("gift_card", 0),
            "firing_credit_settled_cents": paid_by_method.get("firing_credit", 0),
            "paid_by_method": paid_by_method,
            "invoiced_by_source": invoiced_by_source,
        },
        "retail": {
            "sales": retail_count,
            "gross_cents": retail_gross,
            "refunds_cents": retail_refunds,
            "refund_count": refund_count,
            "net_cents": retail_net,
            "studio_cut_cents": retail_studio_cut,
            "maker_payout_cents": retail_maker_payout,
        },
        "wholesale": {
            "invoiced_cents": wholesale_invoiced,
            "invoice_count": wholesale_invoice_count,
            "paid_cents": wholesale_paid,
            "receivables_at_period_end_cents": wholesale_receivables,
        },
        "gift_cards": {
            "cards_sold": gift_cards_sold,
            "sold_cents": gift_sold,
            "sold_invoiced_to_purchaser_cents": gift_invoiced,
            "redeemed_cents": gift_redeemed,
            "expired_cents": gift_expired,
            "liability_at_period_end_cents": _gift_liability_cents(store, end),
            "counted_in_gross_receipts": (
                "only when sold and paid through an invoice;"
                " redemptions excluded to avoid double counting"
            ),
        },
        "firing_credit": {
            "packs_sold": credit_packs,
            "face_sold_cents": credit_face,
            "price_sold_cents": credit_price,
            "redeemed_cents": credit_redeemed,
            "expired_cents": credit_expired,
            "liability_at_period_end_cents": credit_liability,
            "counted_in_gross_receipts": (
                "only when the pack invoice is paid in cash;"
                " redemptions excluded to avoid double counting"
            ),
        },
        "memo_excluded_from_gross_cents": {
            "consignment_gross": consignment_gross,
            "consignment_commission": consignment_commission,
            "layaway_payments": layaway_paid,
        },
        "consignment_sales": consignment_sales,
        "refunds_cents": retail_refunds,
        "other_refunds_memo_cents": {
            "commissions_cancelled": commission_refunds,
            "classes_cancelled": class_refunds,
            "shelf_rentals_ended": shelf_refunds,
        },
        "receivables_at_period_end_cents": member_receivables + wholesale_receivables,
        "member_receivables_at_period_end_cents": member_receivables,
        "sales_tax_collected_cents": None,
        "sales_tax_note": (
            "no sales-tax amount or rate is recorded in the schema;"
            " nothing is estimated"
        ),
        "notes": [
            "Gross receipts are cash invoice payments plus retail"
            " net of refunds paid in the window plus wholesale"
            " payments.",
            "Gift-card and firing-credit redemptions settle"
            " invoices without new cash and are excluded; the cash"
            " was counted when the card or pack was sold.",
            "Consignment gross is excluded: the studio share is"
            " invoiced to the maker as commission and the rest is"
            " the maker's payout.",
        ],
    }


def validate_year_quarter(year: int, quarter: int) -> None:
    """Raise for a year/quarter the reports cannot cover."""
    _window(year, quarter)
    if quarter and not 1 <= quarter <= 4:
        raise ValidationError("quarter must be 1-4")
