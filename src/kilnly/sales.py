"""Retail sales and consignment: finished ware leaving the studio.

Finished ware sells two ways. Over the studio counter it is a retail
sale: a price, an optional discount, a buyer, and the studio's cut
for running the shop, with the rest owed to the maker. Through a
gallery, market stall or exhibition it is consignment: the piece
leaves the building still owned by its maker, the venue takes a
commission percentage when (and only when) it sells, and unsold work
comes back — or, occasionally, does not, and is recorded lost rather
than quietly vanishing from the register.

The rules keep the money honest. Only finished pieces sell or
consign; a piece can be in exactly one place (one live consignment,
never also on the studio shelf for retail); discounts are capped so
a typo cannot give ware away; commission and payout are computed in
exact cents at sale time and snapshotted, so renegotiating a venue's
percentage never rewrites history. Settling a consignment invoices
the venue commission to the maker exactly once through the shared
invoicing core, and the payout report is simply what the studio
still owes its makers. Retail refunds inside thirty days return the
piece to finished; after that the sale stands.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Any

from . import billing, exhibitions, grading, members, pieces, wholesale
from .errors import (
    ConflictError,
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .store import Store, aggregates_by_parent, lookup_code_or_id, rows_by_id
from .values import (
    now_iso,
    parse_date,
    parse_tenths,
    require_choice,
    require_code,
    require_range,
    require_text,
)

VENUE_KINDS = ("gallery", "market", "shop", "exhibition")
CONSIGNMENT_STATUSES = ("consigned", "sold", "returned", "lost")
PAYMENT_METHODS = ("cash", "card", "transfer")
STUDIO_CUT_TENTHS = 100  # 10.0% of a retail sale stays with the studio
MAX_DISCOUNT_TENTHS = 500  # 50.0%
REFUND_WINDOW_DAYS = 30
ROTATION_DAYS = 90


def _split(price_cents: int, commission_tenths: int) -> tuple[int, int]:
    """(commission, payout) in exact cents; payout takes the remainder."""
    commission = price_cents * commission_tenths // 1000
    return commission, price_cents - commission


def _live_consignment(store: Store, piece_id: int) -> dict[str, Any] | None:
    return store.one(
        "SELECT * FROM consignments WHERE piece_id = ? AND status = 'consigned'",
        (piece_id,),
    )


def _live_set_code(store: Store, piece_id: int) -> str | None:
    row = store.one(
        "SELECT s.code AS code FROM ware_set_items i"
        " JOIN ware_sets s ON s.id = i.set_id"
        " WHERE i.piece_id = ? AND i.status = 'in_set'"
        " AND s.status IN ('building', 'complete')",
        (piece_id,),
    )
    return str(row["code"]) if row else None


def _live_layaway_code(store: Store, piece_id: int) -> str | None:
    row = store.one(
        "SELECT code FROM layaway_plans WHERE piece_id = ?" " AND status = 'active'",
        (piece_id,),
    )
    return str(row["code"]) if row else None


# ----------------------------------------------------------------- venues


def add_venue(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str = "gallery",
    commission: float = 40.0,
    contact: str = "",
) -> dict[str, Any]:
    code = require_code(code, "venue code")
    name = require_text(name, "venue name")
    kind = require_choice(kind, VENUE_KINDS, "venue kind")
    commission_tenths = parse_tenths(commission, "commission")
    require_range(commission_tenths, 0, 900, "commission (tenths of a percent)")
    try:
        with store.write(actor, "venue.add", "venue", detail={"code": code}):
            cursor = store.conn.execute(
                "INSERT INTO venues (code, name, kind, commission_tenths,"
                " contact, status, created_at)"
                " VALUES (?, ?, ?, ?, ?, 'active', ?)",
                (code, name, kind, commission_tenths, contact.strip(), now_iso()),
            )
            venue_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(exc, f"venue code already exists: {code}") from exc
    return get_venue(store, venue_id)


def _decorate_venue(
    row: dict[str, Any],
    live: dict[str, Any] | None,
    sold: dict[str, Any] | None,
) -> dict[str, Any]:
    return {
        **row,
        "live_pieces": int(live["n"]) if live else 0,
        "live_value_cents": int(live["value"]) if live else 0,
        "sold_pieces": int(sold["n"]) if sold else 0,
        "sold_gross_cents": int(sold["gross"]) if sold else 0,
        "commission_earned_cents": int(sold["commission"]) if sold else 0,
    }


def _decorate_venue_rows(
    store: Store, rows: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    ids = [int(row["id"]) for row in rows]
    live = aggregates_by_parent(
        store,
        "consignments",
        "venue_id",
        {"n": "COUNT(*)", "value": "COALESCE(SUM(asking_cents), 0)"},
        ids,
        allowed_columns=frozenset({"venue_id"}),
        where="status = ?",
        params=("consigned",),
    )
    sold = aggregates_by_parent(
        store,
        "consignments",
        "venue_id",
        {
            "n": "COUNT(*)",
            "gross": "COALESCE(SUM(sold_cents), 0)",
            "commission": "COALESCE(SUM(commission_cents), 0)",
        },
        ids,
        allowed_columns=frozenset({"venue_id"}),
        where="status = ?",
        params=("sold",),
    )
    return [
        _decorate_venue(row, live.get(int(row["id"])), sold.get(int(row["id"])))
        for row in rows
    ]


def get_venue(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "venues", ref)
    if row is None:
        raise NotFoundError(f"venue not found: {ref}")
    return _decorate_venue_rows(store, [row])[0]


def list_venues(store: Store, *, kind: str = "") -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if kind:
        clauses.append("kind = ?")
        params.append(require_choice(kind, VENUE_KINDS, "venue kind"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM venues{where} ORDER BY name",  # noqa: S608
        tuple(params),
    )
    return _decorate_venue_rows(store, rows)


def close_venue(store: Store, actor: str, ref: str | int) -> dict[str, Any]:
    """Close a venue once no live consignment is still sitting there."""
    with store.write(actor, "venue.close", "venue"):
        venue = get_venue(store, ref)
        if venue["status"] != "active":
            raise TransitionError(f"venue {venue['code']} is already closed")
        if int(venue["live_pieces"]) > 0:
            raise TransitionError(
                f"{venue['live_pieces']} pieces are still consigned at"
                f" {venue['code']}; return or sell them first"
            )
        store.conn.execute(
            "UPDATE venues SET status = 'closed' WHERE id = ?", (venue["id"],)
        )
    return get_venue(store, int(venue["id"]))


# ------------------------------------------------------------ consignment


def consign_piece(
    store: Store,
    actor: str,
    *,
    piece_ref: str,
    venue_ref: str,
    asking_cents: int = 0,
    on: str | date | None = None,
) -> dict[str, Any]:
    when = parse_date(on, "consignment date") if on else date.today()
    if asking_cents < 0:
        raise ValidationError("asking price must not be negative")
    with store.write(actor, "consignment.add", "consignment"):
        piece = pieces.get_piece(store, piece_ref)
        venue = get_venue(store, venue_ref)
        if venue["status"] != "active":
            raise TransitionError(f"venue {venue['code']} is closed")
        if piece["status"] != "finished":
            raise TransitionError(
                f"piece {piece['code']} is {piece['status']}; only"
                " finished ware consigns"
            )
        if _live_consignment(store, int(piece["id"])) is not None:
            raise ConflictError(f"piece {piece['code']} is already consigned elsewhere")
        exhibited = exhibitions.live_entry_for_piece(store, int(piece["id"]))
        if exhibited is not None:
            raise ConflictError(
                f"piece {piece['code']} is {exhibited['status']} at"
                f" {exhibited['exhibition_code']}; it cannot be consigned"
            )
        set_code = _live_set_code(store, int(piece["id"]))
        if set_code is not None:
            raise ConflictError(
                f"piece {piece['code']} is in live set {set_code}; the"
                " set sells whole or is broken up first"
            )
        reserved = wholesale.live_reservation_for_piece(store, int(piece["id"]))
        if reserved is not None:
            raise ConflictError(
                f"piece {piece['code']} is reserved for wholesale order"
                f" {reserved['order_code']}; it cannot be consigned"
            )
        layaway_code = _live_layaway_code(store, int(piece["id"]))
        if layaway_code is not None:
            raise ConflictError(
                f"piece {piece['code']} is reserved on layaway plan"
                f" {layaway_code}; it cannot be consigned"
            )
        asking = asking_cents or int(piece["price_cents"])
        grading.require_saleable(store, piece, asking)
        if asking <= 0:
            raise ValidationError(
                "consigning needs an asking price (set one at finish"
                " or pass --asking)"
            )
        cursor = store.conn.execute(
            "INSERT INTO consignments (piece_id, venue_id, status,"
            " asking_cents, consigned_on, created_at)"
            " VALUES (?, ?, 'consigned', ?, ?, ?)",
            (piece["id"], venue["id"], asking, when.isoformat(), now_iso()),
        )
        consignment_id = int(cursor.lastrowid or 0)
    return get_consignment(store, consignment_id)


def _decorate_consignment_rows(
    store: Store, rows: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    venue_rows = rows_by_id(store, "venues", [int(row["venue_id"]) for row in rows])
    member_rows = rows_by_id(store, "members", [int(row["maker_id"]) for row in rows])
    return [
        {
            **row,
            "venue_code": venue_rows[int(row["venue_id"])]["code"],
            "maker_code": member_rows[int(row["maker_id"])]["code"],
        }
        for row in rows
    ]


def get_consignment(store: Store, consignment_id: int) -> dict[str, Any]:
    row = store.one(
        "SELECT c.*, p.code AS piece_code, p.member_id AS maker_id,"
        " v.code AS venue_code FROM consignments c"
        " JOIN pieces p ON p.id = c.piece_id"
        " JOIN venues v ON v.id = c.venue_id WHERE c.id = ?",
        (consignment_id,),
    )
    if row is None:
        raise NotFoundError(f"consignment not found: {consignment_id}")
    return _decorate_consignment_rows(store, [row])[0]


def list_consignments(
    store: Store, *, status: str = "", venue_ref: str = "", member_ref: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("c.status = ?")
        params.append(require_choice(status, CONSIGNMENT_STATUSES, "status"))
    if venue_ref:
        clauses.append("c.venue_id = ?")
        params.append(int(get_venue(store, venue_ref)["id"]))
    if member_ref:
        clauses.append("p.member_id = ?")
        params.append(int(members.get_member(store, member_ref)["id"]))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        "SELECT c.*, p.code AS piece_code, p.member_id AS maker_id"  # noqa: S608
        " FROM consignments c JOIN pieces p ON p.id = c.piece_id"
        f"{where} ORDER BY c.consigned_on, c.id",
        tuple(params),
    )
    return _decorate_consignment_rows(store, rows)


def sell_consigned(
    store: Store,
    actor: str,
    consignment_id: int,
    *,
    price_cents: int = 0,
    on: str | date | None = None,
) -> dict[str, Any]:
    """Record a venue sale; commission and payout snapshot now."""
    when = parse_date(on, "sale date") if on else date.today()
    if price_cents < 0:
        raise ValidationError("sale price must not be negative")
    with store.write(actor, "consignment.sell", "consignment", consignment_id):
        consignment = get_consignment(store, consignment_id)
        if consignment["status"] != "consigned":
            raise TransitionError(
                f"consignment #{consignment_id} is"
                f" {consignment['status']}; it cannot sell"
            )
        if when < parse_date(str(consignment["consigned_on"])):
            raise ValidationError("sale date is before the consignment date")
        venue = get_venue(store, int(consignment["venue_id"]))
        price = price_cents or int(consignment["asking_cents"])
        grading.require_saleable(
            store, pieces.get_piece(store, int(consignment["piece_id"])), price
        )
        commission, payout = _split(price, int(venue["commission_tenths"]))
        store.conn.execute(
            "UPDATE consignments SET status = 'sold', sold_on = ?,"
            " sold_cents = ?, commission_cents = ?, payout_cents = ?"
            " WHERE id = ?",
            (when.isoformat(), price, commission, payout, consignment_id),
        )
        pieces.advance(
            store,
            actor,
            int(consignment["piece_id"]),
            "sell",
            on=when,
            price_cents=price,
            buyer=str(venue["name"]),
            note=f"sold on consignment at {venue['code']}",
        )
    return get_consignment(store, consignment_id)


def _close_consignment(
    store: Store,
    actor: str,
    consignment_id: int,
    *,
    status: str,
    on: str | date | None,
    note: str,
) -> dict[str, Any]:
    when = parse_date(on, "date") if on else date.today()
    with store.write(actor, f"consignment.{status}", "consignment", consignment_id):
        consignment = get_consignment(store, consignment_id)
        if consignment["status"] != "consigned":
            raise TransitionError(
                f"consignment #{consignment_id} is"
                f" {consignment['status']}; only a live consignment"
                f" can be {status}"
            )
        if status == "lost" and not note.strip():
            raise ValidationError("recording a piece lost needs a note")
        store.conn.execute(
            "UPDATE consignments SET status = ?, closed_on = ?,"
            " close_note = ? WHERE id = ?",
            (status, when.isoformat(), note.strip(), consignment_id),
        )
        if status == "lost":
            pieces.advance(
                store,
                actor,
                int(consignment["piece_id"]),
                "break",
                on=when,
                note=f"lost on consignment: {note.strip()}",
            )
    return get_consignment(store, consignment_id)


def return_consigned(
    store: Store,
    actor: str,
    consignment_id: int,
    *,
    on: str | date | None = None,
    note: str = "",
) -> dict[str, Any]:
    return _close_consignment(
        store, actor, consignment_id, status="returned", on=on, note=note
    )


def lose_consigned(
    store: Store,
    actor: str,
    consignment_id: int,
    *,
    on: str | date | None = None,
    note: str = "",
) -> dict[str, Any]:
    return _close_consignment(
        store, actor, consignment_id, status="lost", on=on, note=note
    )


def settle_consignment(
    store: Store,
    actor: str,
    consignment_id: int,
    *,
    on: str | date | None = None,
) -> dict[str, Any]:
    """Pay the maker out and invoice the commission exactly once."""
    when = parse_date(on, "settlement date") if on else date.today()
    with store.write(actor, "consignment.settle", "consignment", consignment_id):
        consignment = get_consignment(store, consignment_id)
        if consignment["status"] != "sold":
            raise TransitionError(
                f"consignment #{consignment_id} is"
                f" {consignment['status']}; only a sold consignment settles"
            )
        if consignment["settled_on"]:
            raise TransitionError(
                f"consignment #{consignment_id} was already settled"
                f" on {consignment['settled_on']}"
            )
        invoice_id: int | None = None
        if int(consignment["commission_cents"]) > 0:
            invoice = billing.create_invoice(
                store, actor, member_ref=int(consignment["maker_id"])
            )
            invoice_id = int(invoice["id"])
            billing.add_line(
                store,
                actor,
                invoice_id=invoice_id,
                description=(
                    f"Consignment commission {consignment['venue_code']}"
                    f" piece {consignment['piece_code']}"
                ),
                amount_cents=int(consignment["commission_cents"]),
                source_type="consignment_commission",
                source_id=consignment_id,
            )
            billing.issue_invoice(store, actor, invoice_id, issued_on=when)
        store.conn.execute(
            "UPDATE consignments SET settled_on = ?, invoice_id = ?" " WHERE id = ?",
            (when.isoformat(), invoice_id, consignment_id),
        )
    result = get_consignment(store, consignment_id)
    result["invoice_id"] = invoice_id
    return result


def rotation_report(
    store: Store, *, on: str | date | None = None
) -> list[dict[str, Any]]:
    """Live consignments sitting past the rotation horizon."""
    when = parse_date(on, "report date") if on else date.today()
    report = []
    for consignment in list_consignments(store, status="consigned"):
        days = (when - parse_date(str(consignment["consigned_on"]))).days
        if days > ROTATION_DAYS:
            report.append({**consignment, "days_consigned": days})
    return sorted(report, key=lambda row: -int(row["days_consigned"]))


def payouts_owed(store: Store) -> list[dict[str, Any]]:
    """Unsettled consignment payouts grouped by maker."""
    by_maker: dict[str, dict[str, Any]] = {}
    for consignment in list_consignments(store, status="sold"):
        if consignment["settled_on"]:
            continue
        bucket = by_maker.setdefault(
            str(consignment["maker_code"]),
            {
                "maker_code": consignment["maker_code"],
                "pieces": 0,
                "payout_cents": 0,
                "commission_cents": 0,
            },
        )
        bucket["pieces"] += 1
        bucket["payout_cents"] += int(consignment["payout_cents"])
        bucket["commission_cents"] += int(consignment["commission_cents"])
    return sorted(by_maker.values(), key=lambda row: str(row["maker_code"]))


# ------------------------------------------------------------------ retail


def record_sale(
    store: Store,
    actor: str,
    *,
    piece_ref: str,
    buyer: str,
    price_cents: int = 0,
    discount: float = 0.0,
    method: str = "card",
    on: str | date | None = None,
    via_set: bool = False,
    via_layaway: bool = False,
) -> dict[str, Any]:
    """Sell a finished piece over the studio counter."""
    buyer = require_text(buyer, "buyer")
    method = require_choice(method, PAYMENT_METHODS, "payment method")
    discount_tenths = parse_tenths(discount, "discount")
    require_range(discount_tenths, 0, MAX_DISCOUNT_TENTHS, "discount")
    if price_cents < 0:
        raise ValidationError("sale price must not be negative")
    when = parse_date(on, "sale date") if on else date.today()
    with store.write(actor, "sale.record", "retail_sale"):
        piece = pieces.get_piece(store, piece_ref)
        if piece["status"] != "finished":
            raise TransitionError(
                f"piece {piece['code']} is {piece['status']}; only"
                " finished ware sells"
            )
        if _live_consignment(store, int(piece["id"])) is not None:
            raise ConflictError(
                f"piece {piece['code']} is out on consignment; it is"
                " not on the studio shelf"
            )
        exhibited = exhibitions.live_entry_for_piece(store, int(piece["id"]))
        if exhibited is not None:
            raise ConflictError(
                f"piece {piece['code']} is {exhibited['status']} at"
                f" {exhibited['exhibition_code']}; it cannot be sold"
                " from the studio shelf"
            )
        if not via_set:
            set_code = _live_set_code(store, int(piece["id"]))
            if set_code is not None:
                raise ConflictError(
                    f"piece {piece['code']} is in live set {set_code};"
                    " the set sells whole or is broken up first"
                )
        if not via_layaway:
            layaway_code = _live_layaway_code(store, int(piece["id"]))
            if layaway_code is not None:
                raise ConflictError(
                    f"piece {piece['code']} is reserved on layaway plan"
                    f" {layaway_code}; it is not for retail sale"
                )
        reserved = wholesale.live_reservation_for_piece(store, int(piece["id"]))
        if reserved is not None:
            raise ConflictError(
                f"piece {piece['code']} is reserved for wholesale order"
                f" {reserved['order_code']} ({reserved['account_code']});"
                " it is not for retail sale"
            )
        list_price = price_cents or int(piece["price_cents"])
        grading.require_saleable(store, piece, list_price)
        if list_price <= 0:
            raise ValidationError(
                "selling needs a price (set one at finish or pass --price)"
            )
        discount_cents = list_price * discount_tenths // 1000
        paid = list_price - discount_cents
        studio_cut, maker_payout = _split(paid, STUDIO_CUT_TENTHS)
        cursor = store.conn.execute(
            "INSERT INTO retail_sales (piece_id, buyer, list_cents,"
            " discount_tenths, paid_cents, studio_cut_cents,"
            " maker_payout_cents, method, sold_on, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                piece["id"],
                buyer,
                list_price,
                discount_tenths,
                paid,
                studio_cut,
                maker_payout,
                method,
                when.isoformat(),
                now_iso(),
            ),
        )
        sale_id = int(cursor.lastrowid or 0)
        pieces.advance(
            store,
            actor,
            int(piece["id"]),
            "sell",
            on=when,
            price_cents=paid,
            buyer=buyer,
            note="studio retail sale",
        )
    return get_sale(store, sale_id)


def _decorate_sale_rows(
    store: Store, rows: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    member_rows = rows_by_id(store, "members", [int(row["maker_id"]) for row in rows])
    return [
        {**row, "maker_code": member_rows[int(row["maker_id"])]["code"]} for row in rows
    ]


def get_sale(store: Store, sale_id: int) -> dict[str, Any]:
    row = store.one(
        "SELECT s.*, p.code AS piece_code, p.member_id AS maker_id,"
        " p.form AS form FROM retail_sales s"
        " JOIN pieces p ON p.id = s.piece_id WHERE s.id = ?",
        (sale_id,),
    )
    if row is None:
        raise NotFoundError(f"retail sale not found: {sale_id}")
    return _decorate_sale_rows(store, [row])[0]


def list_sales(
    store: Store, *, member_ref: str = "", include_refunded: bool = True
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if member_ref:
        clauses.append("p.member_id = ?")
        params.append(int(members.get_member(store, member_ref)["id"]))
    if not include_refunded:
        clauses.append("s.refunded_on IS NULL")
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        "SELECT s.*, p.code AS piece_code, p.member_id AS maker_id,"  # noqa: S608
        " p.form AS form FROM retail_sales s"
        " JOIN pieces p ON p.id = s.piece_id"
        f"{where} ORDER BY s.sold_on, s.id",
        tuple(params),
    )
    return _decorate_sale_rows(store, rows)


def refund_sale(
    store: Store,
    actor: str,
    sale_id: int,
    *,
    on: str | date | None = None,
    note: str = "",
) -> dict[str, Any]:
    """Refund inside the window; the piece returns to finished."""
    when = parse_date(on, "refund date") if on else date.today()
    if not note.strip():
        raise ValidationError("a refund needs a note saying why")
    with store.write(actor, "sale.refund", "retail_sale", sale_id):
        sale = get_sale(store, sale_id)
        if sale["refunded_on"]:
            raise TransitionError(f"sale #{sale_id} was already refunded")
        live_return = store.one(
            "SELECT code FROM ware_returns WHERE sale_id = ?" " AND status = 'open'",
            (sale_id,),
        )
        if live_return is not None:
            raise ConflictError(
                f"sale #{sale_id} has live return {live_return['code']};"
                " settle it there instead of refunding directly"
            )
        age = (when - parse_date(str(sale["sold_on"]))).days
        if age < 0:
            raise ValidationError("refund date is before the sale date")
        if age > REFUND_WINDOW_DAYS:
            raise TransitionError(
                f"sale #{sale_id} is {age} days old; refunds close"
                f" after {REFUND_WINDOW_DAYS} days"
            )
        store.conn.execute(
            "UPDATE retail_sales SET refunded_on = ?, refund_note = ?" " WHERE id = ?",
            (when.isoformat(), note.strip(), sale_id),
        )
        store.conn.execute(
            "UPDATE pieces SET status = 'finished', sold_on = NULL,"
            " sold_price_cents = NULL, buyer = '' WHERE id = ?",
            (sale["piece_id"],),
        )
        pieces._record_event(  # noqa: SLF001 - same package, refund event
            store,
            int(sale["piece_id"]),
            "sold",
            "finished",
            when,
            f"retail refund: {note.strip()}",
        )
    return get_sale(store, sale_id)


def sales_summary(
    store: Store,
    *,
    since: str | date | None = None,
    until: str | date | None = None,
) -> dict[str, Any]:
    """Retail takings by form and maker, refunds excluded."""
    start = parse_date(since, "since date") if since else date.min
    end = parse_date(until, "until date") if until else date.max
    if end < start:
        raise ValidationError("until date is before since date")
    by_form: dict[str, dict[str, int]] = {}
    by_maker: dict[str, dict[str, int]] = {}
    totals = {
        "sales": 0,
        "paid_cents": 0,
        "studio_cut_cents": 0,
        "maker_payout_cents": 0,
        "refunded": 0,
    }
    for sale in list_sales(store):
        sold_on = parse_date(str(sale["sold_on"]))
        if not start <= sold_on <= end:
            continue
        if sale["refunded_on"]:
            totals["refunded"] += 1
            continue
        totals["sales"] += 1
        totals["paid_cents"] += int(sale["paid_cents"])
        totals["studio_cut_cents"] += int(sale["studio_cut_cents"])
        totals["maker_payout_cents"] += int(sale["maker_payout_cents"])
        for bucket_map, key in (
            (by_form, str(sale["form"])),
            (by_maker, str(sale["maker_code"])),
        ):
            bucket = bucket_map.setdefault(
                key, {"sales": 0, "paid_cents": 0, "maker_payout_cents": 0}
            )
            bucket["sales"] += 1
            bucket["paid_cents"] += int(sale["paid_cents"])
            bucket["maker_payout_cents"] += int(sale["maker_payout_cents"])
    consigned_live = list_consignments(store, status="consigned")
    return {
        **totals,
        "by_form": by_form,
        "by_maker": by_maker,
        "consigned_live": len(consigned_live),
        "consigned_value_cents": sum(
            int(row["asking_cents"]) for row in consigned_live
        ),
        "payouts_owed_cents": sum(
            int(row["payout_cents"]) for row in payouts_owed(store)
        ),
        "rotation_due": len(rotation_report(store)),
    }
