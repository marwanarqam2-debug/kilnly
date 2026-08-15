"""Wholesale accounts: cafes and retailers buying ware in volume.

A cafe does not buy one mug over the counter; it buys two dozen,
expects a trade discount that deepens with the order, pays on
thirty-day terms, and sends back the shapes that did not move.
That is a different ledger from retail, so it is kept separately:

- A trade account carries a base discount, a credit limit, net
  terms and order minimums (pieces and gross value). Volume tiers
  deepen the discount as an order grows — by gross value or piece
  count, whichever the order reaches first — capped so a typo
  cannot give the shelf away.
- An order is drafted from finished ware only. A piece already
  consigned, in a live set, accepted into an exhibition or promised
  to another wholesale order cannot join; graded rejects cannot
  join at all and seconds join at their graded (already marked
  down) shelf price, never priced back up. Confirming re-checks
  every piece, enforces the account minimums and credit limit,
  and reserves the ware: a reserved piece cannot be sold retail,
  consigned or put into a set until the order is fulfilled or
  cancelled.
- Fulfilment sells each piece at its exact allocated share of the
  discounted total and raises one net-terms invoice for the order.
  Payments settle it (overpayment refused); the statement shows
  what is owed, what is overdue and any credit standing.
- Unsold ware returns inside the return window: saleable pieces
  restock to finished at full credit against the invoice, damaged
  returns credit half and are broken rather than resold as firsts.
  Maker payouts are the retained net less the studio cut, so a
  return reverses the maker's share with it.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from typing import Any

from . import exhibitions, grading, pieces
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
    now_iso,
    optional_email,
    parse_date,
    parse_tenths,
    require_choice,
    require_code,
    require_range,
    require_text,
)

ACCOUNT_KINDS = ("cafe", "restaurant", "retailer", "gallery", "hotel", "other")
ACCOUNT_STATUSES = ("active", "on_hold", "closed")
ORDER_STATUSES = (
    "draft",
    "confirmed",
    "fulfilled",
    "partially_returned",
    "returned",
    "cancelled",
)
ITEM_STATUSES = (
    "selected",
    "reserved",
    "fulfilled",
    "returned",
    "removed",
    "cancelled",
)
INVOICE_STATUSES = ("issued", "part_paid", "paid", "void")
PAYMENT_METHODS = ("cash", "card", "transfer")
RETURN_CONDITIONS = ("saleable", "damaged")
MAX_DISCOUNT_TENTHS = 600  # 60.0%
RETURN_WINDOW_DAYS = 60
STUDIO_CUT_TENTHS = 100  # 10.0%, as retail
# (gross cents, pieces, discount tenths) volume tiers, deepest last.
VOLUME_TIERS = (
    (50000, 24, 300),
    (150000, 50, 400),
    (300000, 100, 500),
)


def discount_tenths(base_tenths: int, gross_cents: int, piece_count: int) -> int:
    """Effective discount: the deeper of the account base and tier."""
    tier = 0
    for gross_at, pieces_at, tenths in VOLUME_TIERS:
        if gross_cents >= gross_at or piece_count >= pieces_at:
            tier = tenths
    return min(max(base_tenths, tier), MAX_DISCOUNT_TENTHS)


def allocate_net(list_cents: list[int], discount: int) -> list[int]:
    """Discounted total split back over pieces in exact cents."""
    gross = sum(list_cents)
    total = gross - gross * discount // 1000
    if not list_cents or gross == 0:
        return [0] * len(list_cents)
    shares = []
    allocated = 0
    for cents in list_cents:
        exact = total * cents / gross
        base = int(exact)
        shares.append((base, round((exact - base) * 1000000)))
        allocated += base
    amounts = [share[0] for share in shares]
    order = sorted(range(len(shares)), key=lambda i: -shares[i][1])
    for index in order[: total - allocated]:
        amounts[index] += 1
    return amounts


# ---------------------------------------------------------------- accounts


def _account_balances_many(
    store: Store, account_ids: list[int]
) -> dict[int, dict[str, int]]:
    """Invoice sums per account, via the batched invoice decoration."""
    balances = {
        account_id: {
            "invoiced_cents": 0,
            "paid_cents": 0,
            "credit_cents": 0,
            "balance_cents": 0,
            "open_invoices": 0,
        }
        for account_id in account_ids
    }
    if not account_ids:
        return balances
    marks = ", ".join("?" for _ in account_ids)
    rows = store.all(
        "SELECT * FROM wholesale_invoices"  # noqa: S608
        f" WHERE account_id IN ({marks}) AND status != 'void' ORDER BY id",
        tuple(account_ids),
    )
    for invoice in _decorate_invoices(store, rows):
        bucket = balances[int(invoice["account_id"])]
        bucket["invoiced_cents"] += int(invoice["total_cents"])
        bucket["paid_cents"] += int(invoice["paid_cents"])
        bucket["credit_cents"] += int(invoice["credit_cents"])
        bucket["balance_cents"] += int(invoice["balance_cents"])
        if int(invoice["balance_cents"]) > 0:
            bucket["open_invoices"] += 1
    return balances


def _decorate_account(
    row: dict[str, Any],
    orders: dict[str, Any] | None,
    balances: dict[str, int],
) -> dict[str, Any]:
    return {
        **row,
        "orders": int((orders or {}).get("orders") or 0),
        **balances,
    }


def _decorate_accounts(
    store: Store, rows: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    ids = [int(row["id"]) for row in rows]
    orders = aggregates_by_parent(
        store,
        "wholesale_orders",
        "account_id",
        {"orders": "COUNT(*)"},
        ids,
        allowed_columns=frozenset({"account_id"}),
        where="status != ?",
        params=("cancelled",),
    )
    balances = _account_balances_many(store, ids)
    return [
        _decorate_account(row, orders.get(int(row["id"])), balances[int(row["id"])])
        for row in rows
    ]


def get_account(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "wholesale_accounts", ref)
    if row is None:
        raise NotFoundError(f"wholesale account not found: {ref}")
    return _decorate_accounts(store, [row])[0]


def list_accounts(
    store: Store, *, status: str = "", kind: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, ACCOUNT_STATUSES, "account status"))
    if kind:
        clauses.append("kind = ?")
        params.append(require_choice(kind, ACCOUNT_KINDS, "account kind"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM wholesale_accounts{where} ORDER BY code",  # noqa: S608
        tuple(params),
    )
    return _decorate_accounts(store, rows)


def add_account(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str = "retailer",
    contact: str = "",
    email: str = "",
    base_discount: float = 20.0,
    credit_limit_cents: int = 0,
    terms_days: int = 30,
    min_pieces: int = 12,
    min_order_cents: int = 0,
    opened_on: str | date | None = None,
    notes: str = "",
) -> dict[str, Any]:
    code = require_code(code, "account code")
    name = require_text(name, "account name")
    kind = require_choice(kind, ACCOUNT_KINDS, "account kind")
    email = optional_email(email)
    base_tenths = parse_tenths(base_discount, "base discount")
    require_range(base_tenths, 0, MAX_DISCOUNT_TENTHS, "base discount")
    if credit_limit_cents < 0 or min_order_cents < 0:
        raise ValidationError("credit limit and minimum order must not be negative")
    if not 0 <= terms_days <= 90:
        raise ValidationError("terms days must be between 0 and 90")
    if min_pieces < 1:
        raise ValidationError("minimum pieces must be at least 1")
    opened = parse_date(opened_on, "opened date") if opened_on else date.today()
    try:
        with store.write(
            actor,
            "wholesale.account_add",
            "wholesale_account",
            detail={"code": code},
        ):
            cursor = store.conn.execute(
                "INSERT INTO wholesale_accounts (code, name, kind, contact,"
                " email, status, base_discount_tenths, credit_limit_cents,"
                " terms_days, min_pieces, min_order_cents, opened_on, notes,"
                " created_at) VALUES (?, ?, ?, ?, ?, 'active', ?, ?, ?, ?,"
                " ?, ?, ?, ?)",
                (
                    code,
                    name,
                    kind,
                    contact.strip(),
                    email,
                    base_tenths,
                    credit_limit_cents,
                    terms_days,
                    min_pieces,
                    min_order_cents,
                    opened.isoformat(),
                    notes.strip(),
                    now_iso(),
                ),
            )
            account_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"account code already exists: {code}"
        ) from exc
    return get_account(store, account_id)


def change_account_status(
    store: Store, actor: str, ref: str | int, action: str, *, note: str = ""
) -> dict[str, Any]:
    transitions = {
        "hold": (("active",), "on_hold"),
        "reactivate": (("on_hold",), "active"),
        "close": (("active", "on_hold"), "closed"),
    }
    if action not in transitions:
        raise TransitionError(f"unknown account action: {action}")
    allowed, target = transitions[action]
    with store.write(actor, f"wholesale.account_{action}", "wholesale_account"):
        account = get_account(store, ref)
        if account["status"] not in allowed:
            raise TransitionError(
                f"cannot {action} an account that is {account['status']}"
            )
        if action == "close":
            if int(account["balance_cents"]) != 0:
                raise TransitionError(
                    f"account {account['code']} still has a balance of"
                    f" {account['balance_cents']} cents; settle it first"
                )
            open_orders = store.one(
                "SELECT COUNT(*) AS n FROM wholesale_orders"
                " WHERE account_id = ? AND status IN ('draft', 'confirmed')",
                (account["id"],),
            )
            if open_orders and int(open_orders["n"]):
                raise TransitionError(
                    f"account {account['code']} has open orders;"
                    " fulfil or cancel them first"
                )
        store.conn.execute(
            "UPDATE wholesale_accounts SET status = ?, notes = ? WHERE id = ?",
            (target, note.strip() or str(account["notes"]), account["id"]),
        )
    return get_account(store, int(account["id"]))


# ------------------------------------------------------------------ orders


def _decorate_order(
    row: dict[str, Any],
    account: dict[str, Any],
    items: list[dict[str, Any]],
    invoice_id: int | None,
) -> dict[str, Any]:
    gross = sum(int(item["list_cents"]) for item in items)
    if row["discount_tenths"] is not None:
        effective = int(row["discount_tenths"])
    else:
        effective = discount_tenths(
            int(account["base_discount_tenths"]), gross, len(items)
        )
    nets = allocate_net([int(item["list_cents"]) for item in items], effective)
    for item, net in zip(items, nets, strict=True):
        if item["net_cents"] is None:
            item["net_cents"] = net
            item["retained_cents"] = net - int(item["credit_cents"])
    total = sum(int(item["net_cents"]) for item in items)
    return {
        **row,
        "account_code": account["code"],
        "account_name": account["name"],
        "items": items,
        "piece_count": len(items),
        "gross_cents": gross,
        "effective_discount_tenths": effective,
        "discount_cents": gross - total,
        "total_cents": total,
        "credit_cents": sum(int(i["credit_cents"]) for i in items),
        "invoice_id": invoice_id,
    }


def _decorate_orders(store: Store, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    ids = [int(row["id"]) for row in rows]
    account_rows = rows_by_id(
        store, "wholesale_accounts", [int(r["account_id"]) for r in rows]
    )
    raw_items = grouped_rows(
        store,
        "wholesale_order_items",
        "order_id",
        ids,
        frozenset({"order_id"}),
    )
    live_items = {
        order_id: [
            item for item in items if item["status"] not in ("removed", "cancelled")
        ]
        for order_id, items in raw_items.items()
    }
    piece_rows = rows_by_id(
        store,
        "pieces",
        [int(item["piece_id"]) for items in live_items.values() for item in items],
    )
    member_rows = rows_by_id(
        store,
        "members",
        [int(piece["member_id"]) for piece in piece_rows.values()],
    )

    def decorate_item(item: dict[str, Any]) -> dict[str, Any]:
        piece = piece_rows[int(item["piece_id"])]
        return {
            **item,
            "piece_code": piece["code"],
            "form": piece["form"],
            "piece_status": piece["status"],
            "maker_code": member_rows[int(piece["member_id"])]["code"],
            "retained_cents": int(item["net_cents"] or 0) - int(item["credit_cents"]),
        }

    invoice_ids: dict[int, int] = {}
    if ids:
        marks = ", ".join("?" for _ in ids)
        for invoice in store.all(
            "SELECT id, order_id FROM wholesale_invoices"  # noqa: S608
            f" WHERE order_id IN ({marks}) ORDER BY id",
            tuple(ids),
        ):
            invoice_ids.setdefault(int(invoice["order_id"]), int(invoice["id"]))
    return [
        _decorate_order(
            row,
            account_rows[int(row["account_id"])],
            [decorate_item(item) for item in live_items[int(row["id"])]],
            invoice_ids.get(int(row["id"])),
        )
        for row in rows
    ]


def get_order(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "wholesale_orders", ref)
    if row is None:
        raise NotFoundError(f"wholesale order not found: {ref}")
    return _decorate_orders(store, [row])[0]


def list_orders(
    store: Store, *, status: str = "", account_ref: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, ORDER_STATUSES, "order status"))
    if account_ref:
        clauses.append("account_id = ?")
        params.append(int(get_account(store, account_ref)["id"]))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM wholesale_orders{where} ORDER BY placed_on, id",  # noqa: S608
        tuple(params),
    )
    return _decorate_orders(store, rows)


def create_order(
    store: Store,
    actor: str,
    *,
    code: str,
    account_ref: str | int,
    placed_on: str | date | None = None,
    required_on: str | date | None = None,
    notes: str = "",
) -> dict[str, Any]:
    code = require_code(code, "order code")
    placed = parse_date(placed_on, "placed date") if placed_on else date.today()
    required = parse_date(required_on, "required date") if required_on else None
    if required is not None and required < placed:
        raise ValidationError("required date is before the placed date")
    try:
        with store.write(
            actor,
            "wholesale.order_create",
            "wholesale_order",
            detail={"code": code},
        ):
            account = get_account(store, account_ref)
            if account["status"] == "closed":
                raise TransitionError(f"account {account['code']} is closed")
            cursor = store.conn.execute(
                "INSERT INTO wholesale_orders (code, account_id, status,"
                " placed_on, required_on, notes, created_at)"
                " VALUES (?, ?, 'draft', ?, ?, ?, ?)",
                (
                    code,
                    account["id"],
                    placed.isoformat(),
                    required.isoformat() if required else None,
                    notes.strip(),
                    now_iso(),
                ),
            )
            order_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(exc, f"order code already exists: {code}") from exc
    return get_order(store, order_id)


def live_reservation_for_piece(store: Store, piece_id: int) -> dict[str, Any] | None:
    """The confirmed wholesale order holding a piece, if any."""
    row = store.one(
        "SELECT o.code AS order_code, a.code AS account_code"
        " FROM wholesale_order_items i"
        " JOIN wholesale_orders o ON o.id = i.order_id"
        " JOIN wholesale_accounts a ON a.id = o.account_id"
        " WHERE i.piece_id = ? AND i.status = 'reserved'"
        " AND o.status = 'confirmed' ORDER BY i.id LIMIT 1",
        (piece_id,),
    )
    return row


def _check_piece_available(
    store: Store, piece: dict[str, Any], *, exclude_order_id: int = 0
) -> None:
    if piece["status"] != "finished":
        raise TransitionError(
            f"piece {piece['code']} is {piece['status']}; only finished"
            " ware goes wholesale"
        )
    consigned = store.one(
        "SELECT id FROM consignments WHERE piece_id = ?" " AND status = 'consigned'",
        (piece["id"],),
    )
    if consigned is not None:
        raise ConflictError(
            f"piece {piece['code']} is out on consignment; it is not"
            " on the studio shelf to promise wholesale"
        )
    layaway_plan = store.one(
        "SELECT code FROM layaway_plans WHERE piece_id = ?" " AND status = 'active'",
        (piece["id"],),
    )
    if layaway_plan is not None:
        raise ConflictError(
            f"piece {piece['code']} is reserved on layaway plan"
            f" {layaway_plan['code']}; it is not available"
        )
    in_set = store.one(
        "SELECT s.code AS code FROM ware_set_items i"
        " JOIN ware_sets s ON s.id = i.set_id"
        " WHERE i.piece_id = ? AND i.status = 'in_set'"
        " AND s.status IN ('building', 'complete')",
        (piece["id"],),
    )
    if in_set is not None:
        raise ConflictError(
            f"piece {piece['code']} is in live set {in_set['code']};"
            " the set sells whole or is broken up first"
        )
    exhibited = exhibitions.live_entry_for_piece(store, int(piece["id"]))
    if exhibited is not None:
        raise ConflictError(
            f"piece {piece['code']} is {exhibited['status']} at"
            f" {exhibited['exhibition_code']}; it cannot go wholesale"
        )
    promised = store.one(
        "SELECT o.code AS code FROM wholesale_order_items i"
        " JOIN wholesale_orders o ON o.id = i.order_id"
        " WHERE i.piece_id = ? AND i.status IN ('selected', 'reserved')"
        " AND o.status IN ('draft', 'confirmed') AND o.id != ?",
        (piece["id"], exclude_order_id),
    )
    if promised is not None:
        raise ConflictError(
            f"piece {piece['code']} is already promised to wholesale"
            f" order {promised['code']}"
        )
    # Graded rejects never sell; seconds join at their graded price,
    # which is the shelf price the inspection already set. Checked
    # before the price, since a reject's shelf price is zeroed.
    grading.require_saleable(store, piece, int(piece["price_cents"]))
    if int(piece["price_cents"]) <= 0:
        raise ValidationError(
            f"piece {piece['code']} has no shelf price to discount from"
        )


def add_piece(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    piece_ref: str | int,
) -> dict[str, Any]:
    with store.write(actor, "wholesale.order_add_piece", "wholesale_order"):
        order = get_order(store, ref)
        if order["status"] != "draft":
            raise TransitionError(
                f"order {order['code']} is {order['status']}; pieces" " join a draft"
            )
        piece = pieces.get_piece(store, piece_ref)
        _check_piece_available(store, piece, exclude_order_id=int(order["id"]))
        existing = store.one(
            "SELECT id, status FROM wholesale_order_items"
            " WHERE order_id = ? AND piece_id = ?",
            (order["id"], piece["id"]),
        )
        if existing is not None and existing["status"] not in (
            "removed",
            "cancelled",
        ):
            raise ConflictError(
                f"piece {piece['code']} is already on order {order['code']}"
            )
        store.conn.execute(
            "INSERT INTO wholesale_order_items (order_id, piece_id, status,"
            " list_cents, created_at) VALUES (?, ?, 'selected', ?, ?)"
            " ON CONFLICT (order_id, piece_id) DO UPDATE SET"
            " status = 'selected', list_cents = excluded.list_cents,"
            " net_cents = NULL, credit_cents = 0, returned_on = NULL",
            (order["id"], piece["id"], piece["price_cents"], now_iso()),
        )
    return get_order(store, int(order["id"]))


def remove_piece(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    piece_ref: str | int,
    note: str = "",
) -> dict[str, Any]:
    with store.write(actor, "wholesale.order_remove_piece", "wholesale_order"):
        order = get_order(store, ref)
        if order["status"] != "draft":
            raise TransitionError(
                f"order {order['code']} is {order['status']}; only a"
                " draft sheds pieces (cancel a confirmed order instead)"
            )
        piece = pieces.get_piece(store, piece_ref)
        cursor = store.conn.execute(
            "UPDATE wholesale_order_items SET status = 'removed',"
            " return_note = ? WHERE order_id = ? AND piece_id = ?"
            " AND status = 'selected'",
            (note.strip(), order["id"], piece["id"]),
        )
        if cursor.rowcount == 0:
            raise NotFoundError(
                f"piece {piece['code']} is not on order {order['code']}"
            )
    return get_order(store, int(order["id"]))


def confirm_order(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    on: str | date | None = None,
) -> dict[str, Any]:
    when = parse_date(on, "confirmed date") if on else date.today()
    with store.write(actor, "wholesale.order_confirm", "wholesale_order"):
        order = get_order(store, ref)
        if order["status"] != "draft":
            raise TransitionError(f"order {order['code']} is {order['status']}")
        account = get_account(store, int(order["account_id"]))
        if account["status"] != "active":
            raise TransitionError(
                f"account {account['code']} is {account['status']};"
                " orders confirm only for active accounts"
            )
        if int(order["piece_count"]) < int(account["min_pieces"]):
            raise TransitionError(
                f"order {order['code']} has {order['piece_count']} pieces;"
                f" {account['code']} orders at least"
                f" {account['min_pieces']}"
            )
        if int(order["gross_cents"]) < int(account["min_order_cents"]):
            raise TransitionError(
                f"order {order['code']} grosses {order['gross_cents']}"
                f" cents; {account['code']} minimum is"
                f" {account['min_order_cents']} cents"
            )
        for item in order["items"]:
            piece = pieces.get_piece(store, int(item["piece_id"]))
            _check_piece_available(store, piece, exclude_order_id=int(order["id"]))
            if int(piece["price_cents"]) != int(item["list_cents"]):
                raise ConflictError(
                    f"piece {piece['code']} was repriced since selection"
                    f" ({item['list_cents']} -> {piece['price_cents']}"
                    " cents); re-draft the order at honest prices"
                )
        limit = int(account["credit_limit_cents"])
        if limit and int(account["balance_cents"]) + int(order["total_cents"]) > limit:
            raise ConflictError(
                f"order total {order['total_cents']} cents plus balance"
                f" {account['balance_cents']} cents exceeds"
                f" {account['code']}'s credit limit of {limit} cents"
            )
        store.conn.execute(
            "UPDATE wholesale_orders SET status = 'confirmed',"
            " confirmed_on = ?, discount_tenths = ? WHERE id = ?",
            (
                when.isoformat(),
                int(order["effective_discount_tenths"]),
                order["id"],
            ),
        )
        store.conn.execute(
            "UPDATE wholesale_order_items SET status = 'reserved'"
            " WHERE order_id = ? AND status = 'selected'",
            (order["id"],),
        )
    return get_order(store, int(order["id"]))


def cancel_order(
    store: Store, actor: str, ref: str | int, *, note: str = ""
) -> dict[str, Any]:
    if not note.strip():
        raise ValidationError("cancelling a wholesale order needs a note")
    with store.write(actor, "wholesale.order_cancel", "wholesale_order"):
        order = get_order(store, ref)
        if order["status"] not in ("draft", "confirmed"):
            raise TransitionError(
                f"order {order['code']} is {order['status']}; fulfilled"
                " ware comes back as returns, not cancellation"
            )
        store.conn.execute(
            "UPDATE wholesale_orders SET status = 'cancelled', notes = ?"
            " WHERE id = ?",
            (note.strip(), order["id"]),
        )
        store.conn.execute(
            "UPDATE wholesale_order_items SET status = 'cancelled'"
            " WHERE order_id = ? AND status IN ('selected', 'reserved')",
            (order["id"],),
        )
    return get_order(store, int(order["id"]))


def fulfil_order(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    on: str | date | None = None,
) -> dict[str, Any]:
    """Sell the reserved ware and raise the net-terms invoice."""
    when = parse_date(on, "fulfilled date") if on else date.today()
    with store.write(actor, "wholesale.order_fulfil", "wholesale_order"):
        order = get_order(store, ref)
        if order["status"] != "confirmed":
            raise TransitionError(
                f"order {order['code']} is {order['status']}; only a"
                " confirmed order fulfils"
            )
        account = get_account(store, int(order["account_id"]))
        if account["status"] != "active":
            raise TransitionError(
                f"account {account['code']} is {account['status']};"
                " ware does not ship to a held account"
            )
        for item in order["items"]:
            piece = pieces.get_piece(store, int(item["piece_id"]))
            if piece["status"] != "finished":
                raise TransitionError(
                    f"piece {piece['code']} is {piece['status']}; the"
                    " reserved ware is no longer on the shelf"
                )
            net = int(item["net_cents"])
            store.conn.execute(
                "UPDATE wholesale_order_items SET status = 'fulfilled',"
                " net_cents = ? WHERE id = ?",
                (net, item["id"]),
            )
            pieces.advance(
                store,
                actor,
                int(piece["id"]),
                "sell",
                on=when,
                price_cents=max(net, 1),
                buyer=str(account["name"]),
                note=f"wholesale order {order['code']}",
            )
        due = when + timedelta(days=int(account["terms_days"]))
        cursor = store.conn.execute(
            "INSERT INTO wholesale_invoices (code, account_id, order_id,"
            " status, total_cents, issued_on, due_on, created_at)"
            " VALUES (?, ?, ?, 'issued', ?, ?, ?, ?)",
            (
                f"{order['code']}-INV",
                account["id"],
                order["id"],
                int(order["total_cents"]),
                when.isoformat(),
                due.isoformat(),
                now_iso(),
            ),
        )
        invoice_id = int(cursor.lastrowid or 0)
        store.conn.execute(
            "UPDATE wholesale_orders SET status = 'fulfilled',"
            " fulfilled_on = ? WHERE id = ?",
            (when.isoformat(), order["id"]),
        )
    result = get_order(store, int(order["id"]))
    result["invoice"] = get_invoice(store, invoice_id)
    return result


# ---------------------------------------------------------------- invoices


def _decorate_invoice(
    row: dict[str, Any],
    account_code: Any,
    order_code: Any,
    payments: list[dict[str, Any]],
) -> dict[str, Any]:
    paid = sum(int(p["amount_cents"]) for p in payments)
    return {
        **row,
        "account_code": account_code,
        "order_code": order_code,
        "payments": payments,
        "paid_cents": paid,
        "balance_cents": int(row["total_cents"]) - int(row["credit_cents"]) - paid,
    }


def _decorate_invoices(
    store: Store, rows: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    payments = grouped_rows(
        store,
        "wholesale_payments",
        "invoice_id",
        [int(row["id"]) for row in rows],
        frozenset({"invoice_id"}),
    )
    account_rows = rows_by_id(
        store,
        "wholesale_accounts",
        [int(r["account_id"]) for r in rows if r["account_id"] is not None],
    )
    order_rows = rows_by_id(
        store,
        "wholesale_orders",
        [int(r["order_id"]) for r in rows if r["order_id"] is not None],
    )
    return [
        _decorate_invoice(
            row,
            (
                account_rows.get(int(row["account_id"]), {}).get("code", "")
                if row["account_id"] is not None
                else ""
            ),
            (
                order_rows.get(int(row["order_id"]), {}).get("code", "")
                if row["order_id"] is not None
                else ""
            ),
            payments[int(row["id"])],
        )
        for row in rows
    ]


def get_invoice(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "wholesale_invoices", ref)
    if row is None:
        raise NotFoundError(f"wholesale invoice not found: {ref}")
    return _decorate_invoices(store, [row])[0]


def list_invoices(
    store: Store, *, status: str = "", account_ref: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, INVOICE_STATUSES, "invoice status"))
    if account_ref:
        clauses.append("account_id = ?")
        params.append(int(get_account(store, account_ref)["id"]))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM wholesale_invoices{where} ORDER BY issued_on, id",  # noqa: S608
        tuple(params),
    )
    return _decorate_invoices(store, rows)


def _refresh_invoice_status(store: Store, invoice_id: int) -> None:
    invoice = get_invoice(store, invoice_id)
    if invoice["status"] == "void":
        return
    if int(invoice["balance_cents"]) <= 0:
        status = "paid"
    elif int(invoice["paid_cents"]) > 0 or int(invoice["credit_cents"]) > 0:
        status = "part_paid"
    else:
        status = "issued"
    store.conn.execute(
        "UPDATE wholesale_invoices SET status = ? WHERE id = ?",
        (status, invoice_id),
    )


def record_payment(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    amount_cents: int,
    method: str = "transfer",
    on: str | date | None = None,
) -> dict[str, Any]:
    method = require_choice(method, PAYMENT_METHODS, "payment method")
    if amount_cents <= 0:
        raise ValidationError("payment amount must be positive")
    when = parse_date(on, "paid date") if on else date.today()
    with store.write(actor, "wholesale.payment", "wholesale_invoice"):
        invoice = get_invoice(store, ref)
        if int(invoice["balance_cents"]) <= 0:
            raise TransitionError(f"invoice {invoice['code']} has no balance to pay")
        if amount_cents > int(invoice["balance_cents"]):
            raise ConflictError(
                f"payment exceeds the balance of"
                f" {invoice['balance_cents']} cents on {invoice['code']}"
            )
        store.conn.execute(
            "INSERT INTO wholesale_payments (invoice_id, amount_cents,"
            " method, paid_on, created_at) VALUES (?, ?, ?, ?, ?)",
            (invoice["id"], amount_cents, method, when.isoformat(), now_iso()),
        )
        _refresh_invoice_status(store, int(invoice["id"]))
    return get_invoice(store, int(invoice["id"]))


def return_piece(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    piece_ref: str | int,
    condition: str = "saleable",
    on: str | date | None = None,
    note: str = "",
) -> dict[str, Any]:
    """Take unsold ware back: full credit saleable, half damaged."""
    condition = require_choice(condition, RETURN_CONDITIONS, "return condition")
    if not note.strip():
        raise ValidationError("a wholesale return needs a note")
    when = parse_date(on, "return date") if on else date.today()
    with store.write(actor, "wholesale.return", "wholesale_order"):
        order = get_order(store, ref)
        if order["status"] not in ("fulfilled", "partially_returned"):
            raise TransitionError(
                f"order {order['code']} is {order['status']}; only"
                " fulfilled ware returns"
            )
        fulfilled_on = parse_date(str(order["fulfilled_on"]))
        age = (when - fulfilled_on).days
        if age < 0:
            raise ValidationError("return date is before fulfilment")
        if age > RETURN_WINDOW_DAYS:
            raise TransitionError(
                f"order {order['code']} fulfilled {age} days ago;"
                f" returns close after {RETURN_WINDOW_DAYS} days"
            )
        piece = pieces.get_piece(store, piece_ref)
        item = next(
            (
                i
                for i in order["items"]
                if int(i["piece_id"]) == int(piece["id"]) and i["status"] == "fulfilled"
            ),
            None,
        )
        if item is None:
            raise NotFoundError(
                f"piece {piece['code']} is not fulfilled ware on"
                f" order {order['code']}"
            )
        net = int(item["net_cents"])
        credit = net if condition == "saleable" else net // 2
        store.conn.execute(
            "UPDATE wholesale_order_items SET status = 'returned',"
            " return_condition = ?, credit_cents = ?, returned_on = ?,"
            " return_note = ? WHERE id = ?",
            (condition, credit, when.isoformat(), note.strip(), item["id"]),
        )
        if condition == "saleable":
            store.conn.execute(
                "UPDATE pieces SET status = 'finished', sold_on = NULL,"
                " sold_price_cents = NULL, buyer = '' WHERE id = ?",
                (piece["id"],),
            )
            pieces._record_event(  # noqa: SLF001 - same package
                store,
                int(piece["id"]),
                "sold",
                "finished",
                when,
                f"wholesale return from {order['account_code']}: {note.strip()}",
            )
        else:
            store.conn.execute(
                "UPDATE pieces SET status = 'broken' WHERE id = ?",
                (piece["id"],),
            )
            pieces._record_event(  # noqa: SLF001 - same package
                store,
                int(piece["id"]),
                "sold",
                "broken",
                when,
                f"damaged wholesale return: {note.strip()}",
            )
        if order["invoice_id"] is not None and credit:
            store.conn.execute(
                "UPDATE wholesale_invoices SET credit_cents ="
                " credit_cents + ? WHERE id = ?",
                (credit, order["invoice_id"]),
            )
            _refresh_invoice_status(store, int(order["invoice_id"]))
        remaining = store.one(
            "SELECT COUNT(*) AS n FROM wholesale_order_items"
            " WHERE order_id = ? AND status = 'fulfilled'",
            (order["id"],),
        )
        status = (
            "partially_returned" if remaining and int(remaining["n"]) else "returned"
        )
        store.conn.execute(
            "UPDATE wholesale_orders SET status = ? WHERE id = ?",
            (status, order["id"]),
        )
    return get_order(store, int(order["id"]))


# ----------------------------------------------------------------- reports


def statement(
    store: Store, account_ref: str | int, *, on: str | date | None = None
) -> dict[str, Any]:
    when = parse_date(on, "statement date") if on else date.today()
    account = get_account(store, account_ref)
    invoices = list_invoices(store, account_ref=str(account["id"]))
    for invoice in invoices:
        due = parse_date(str(invoice["due_on"]))
        invoice["days_overdue"] = (
            max(0, (when - due).days) if int(invoice["balance_cents"]) > 0 else 0
        )
    return {
        "account_code": account["code"],
        "account_name": account["name"],
        "status": account["status"],
        "terms_days": account["terms_days"],
        "credit_limit_cents": account["credit_limit_cents"],
        "invoices": invoices,
        "balance_cents": account["balance_cents"],
        "overdue_cents": sum(
            int(i["balance_cents"]) for i in invoices if i["days_overdue"]
        ),
        "credit_owed_cents": max(0, -int(account["balance_cents"])),
        "orders": list_orders(store, account_ref=str(account["id"])),
    }


def overdue_invoices(
    store: Store, *, on: str | date | None = None
) -> list[dict[str, Any]]:
    when = parse_date(on, "report date") if on else date.today()
    rows = []
    for invoice in list_invoices(store):
        if (
            int(invoice["balance_cents"]) > 0
            and parse_date(str(invoice["due_on"])) < when
        ):
            rows.append(
                {
                    **invoice,
                    "days_overdue": (when - parse_date(str(invoice["due_on"]))).days,
                }
            )
    return sorted(rows, key=lambda row: -int(row["days_overdue"]))


def maker_payouts(store: Store) -> list[dict[str, Any]]:
    """Retained wholesale net per maker, less the studio cut."""
    by_maker: dict[str, dict[str, Any]] = {}
    for order in list_orders(store):
        if order["status"] not in (
            "fulfilled",
            "partially_returned",
            "returned",
        ):
            continue
        for item in order["items"]:
            retained = int(item["retained_cents"])
            if retained <= 0:
                continue
            cut = retained * STUDIO_CUT_TENTHS // 1000
            bucket = by_maker.setdefault(
                str(item["maker_code"]),
                {
                    "maker_code": item["maker_code"],
                    "pieces": 0,
                    "retained_cents": 0,
                    "studio_cut_cents": 0,
                    "payout_cents": 0,
                },
            )
            bucket["pieces"] += 1
            bucket["retained_cents"] += retained
            bucket["studio_cut_cents"] += cut
            bucket["payout_cents"] += retained - cut
    return sorted(by_maker.values(), key=lambda row: str(row["maker_code"]))


def wholesale_summary(store: Store, *, on: str | date | None = None) -> dict[str, Any]:
    accounts = list_accounts(store)
    orders = list_orders(store)
    by_status: dict[str, int] = {}
    for order in orders:
        by_status[str(order["status"])] = by_status.get(str(order["status"]), 0) + 1
    fulfilled = [
        o
        for o in orders
        if o["status"] in ("fulfilled", "partially_returned", "returned")
    ]
    return {
        "accounts": len(accounts),
        "orders": len(orders),
        "by_status": by_status,
        "gross_cents": sum(int(o["gross_cents"]) for o in fulfilled),
        "net_cents": sum(int(o["total_cents"]) for o in fulfilled),
        "credits_cents": sum(int(o["credit_cents"]) for o in fulfilled),
        "balance_cents": sum(int(a["balance_cents"]) for a in accounts),
        "overdue_invoices": len(overdue_invoices(store, on=on)),
        "overdue_cents": sum(
            int(i["balance_cents"]) for i in overdue_invoices(store, on=on)
        ),
        "makers": maker_payouts(store),
    }
