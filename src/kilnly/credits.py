"""Prepaid firing credit packs.

Members who fire every week would rather buy credit in bulk than
settle a dozen small firing-fee invoices. A pack is face value in
cents bought at a discount (never more than thirty percent off,
so the studio is not selling kiln time below cost), invoiced
exactly once, and spendable only once that invoice is paid —
credit is prepaid, not a tab.

- Redemption draws packs oldest-expiry first, so credit nearest
  to lapsing is spent before fresh credit. It pays a member's
  own issued invoice (load firing fees included) through the
  billing core as a ``firing_credit`` payment, so the invoice
  balance and the credit ledger can never disagree. Partial
  redemption is fine; over-redeeming the invoice or the balance
  is not.
- Every movement is a ledger row — purchase, redemption,
  expiry, refund — and the balance is always the ledger sum,
  never a stored number that can drift.
- Packs expire: an expiry sweep lapses whatever is left, and a
  pack past its date cannot be redeemed even before the sweep.
- When a member leaves (or their membership ends) unused credit
  refunds at a policy haircut, ten percent by default: the
  discount was for firing, not for cashing out. The haircut is
  reported, not hidden.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from typing import Any

from . import billing, loads, members, memberships
from .errors import (
    ConflictError,
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .store import Store, grouped_rows, lookup_code_or_id, rows_by_id
from .values import now_iso, parse_date, parse_tenths, require_code, require_range

STATUSES = ("active", "exhausted", "expired", "refunded")
LEDGER_KINDS = ("purchase", "redeem", "expire", "refund")
MAX_DISCOUNT_TENTHS = 300  # 30.0% off face value at most
DEFAULT_HAIRCUT = 10.0  # percent kept on refund
DEFAULT_VALID_DAYS = 365


def refund_split(balance_cents: int, haircut_tenths: int) -> tuple[int, int]:
    """(refund, haircut) for a balance, haircut rounded up."""
    haircut = -(-balance_cents * haircut_tenths // 1000)
    return balance_cents - haircut, haircut


def _decorate_pack(
    row: dict[str, Any],
    member_code: Any,
    ledger: list[dict[str, Any]],
    invoice: dict[str, Any] | None,
) -> dict[str, Any]:
    return {
        **row,
        "member_code": member_code,
        "ledger": ledger,
        "balance_cents": sum(int(entry["amount_cents"]) for entry in ledger),
        "invoice_id": int(invoice["id"]) if invoice else None,
        "invoice_status": invoice["status"] if invoice else None,
        "discount_cents": int(row["face_cents"]) - int(row["price_cents"]),
    }


def _decorate_packs(store: Store, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Decorate many packs with batch lookups, not one round-trip each."""
    ids = [int(row["id"]) for row in rows]
    member_rows = rows_by_id(store, "members", [int(row["member_id"]) for row in rows])
    ledger = grouped_rows(
        store, "credit_ledger", "pack_id", ids, frozenset({"pack_id"})
    )
    invoices = billing.charge_invoices(store, "credit_pack", ids)
    return [
        _decorate_pack(
            row,
            member_rows[int(row["member_id"])]["code"],
            ledger[int(row["id"])],
            invoices[int(row["id"])],
        )
        for row in rows
    ]


def get_pack(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "credit_packs", ref)
    if row is None:
        raise NotFoundError(f"credit pack not found: {ref}")
    return _decorate_packs(store, [row])[0]


def list_packs(
    store: Store, *, status: str = "", member_ref: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        if status not in STATUSES:
            raise ValidationError(f"pack status must be one of {', '.join(STATUSES)}")
        clauses.append("status = ?")
        params.append(status)
    if member_ref:
        clauses.append("member_id = ?")
        params.append(int(members.get_member(store, member_ref)["id"]))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM credit_packs{where} ORDER BY expires_on, id",  # noqa: S608
        tuple(params),
    )
    return _decorate_packs(store, rows)


def buy_pack(
    store: Store,
    actor: str,
    *,
    code: str,
    member_ref: str | int,
    face_cents: int,
    price_cents: int = 0,
    valid_days: int = DEFAULT_VALID_DAYS,
    on: str | date | None = None,
    notes: str = "",
) -> dict[str, Any]:
    code = require_code(code, "pack code")
    require_range(valid_days, 30, 730, "valid days")
    if face_cents <= 0:
        raise ValidationError("face value must be positive")
    price = price_cents or face_cents
    if price <= 0 or price > face_cents:
        raise ValidationError("price must be positive and no more than face value")
    minimum_price = face_cents * (1000 - MAX_DISCOUNT_TENTHS) // 1000
    if price < minimum_price:
        raise ValidationError(
            "discount is capped at 30% of face value"
            f" (minimum price {minimum_price} cents)"
        )
    purchased = parse_date(on, "purchase date") if on else date.today()
    expires = purchased + timedelta(days=valid_days)
    try:
        with store.write(actor, "credits.buy", "credit_pack", detail={"code": code}):
            member = members.require_active(store, member_ref)
            cursor = store.conn.execute(
                "INSERT INTO credit_packs (code, member_id, status, face_cents,"
                " price_cents, purchased_on, expires_on, notes, created_at)"
                " VALUES (?, ?, 'active', ?, ?, ?, ?, ?, ?)",
                (
                    code,
                    member["id"],
                    face_cents,
                    price,
                    purchased.isoformat(),
                    expires.isoformat(),
                    notes.strip(),
                    now_iso(),
                ),
            )
            pack_id = int(cursor.lastrowid or 0)
            store.conn.execute(
                "INSERT INTO credit_ledger (pack_id, kind, amount_cents,"
                " invoice_id, note, recorded_on, created_at)"
                " VALUES (?, 'purchase', ?, NULL, '', ?, ?)",
                (pack_id, face_cents, purchased.isoformat(), now_iso()),
            )
            invoice = billing.create_invoice(store, actor, member_ref=int(member["id"]))
            billing.add_line(
                store,
                actor,
                invoice_id=int(invoice["id"]),
                description=(
                    f"Firing credit pack {code} (face {face_cents} cents,"
                    f" expires {expires.isoformat()})"
                ),
                amount_cents=price,
                source_type="credit_pack",
                source_id=pack_id,
            )
            billing.issue_invoice(store, actor, int(invoice["id"]), issued_on=purchased)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(exc, f"pack code already exists: {code}") from exc
    return get_pack(store, pack_id)


def member_balance(
    store: Store, member_ref: str | int, *, on: str | date | None = None
) -> dict[str, Any]:
    """Spendable balance: paid-for, unexpired, active packs only."""
    when = parse_date(on, "balance date") if on else date.today()
    member = members.get_member(store, member_ref)
    packs = list_packs(store, member_ref=str(member["id"]))
    spendable = 0
    locked = 0
    for pack in packs:
        if pack["status"] != "active" or int(pack["balance_cents"]) <= 0:
            continue
        if billing.pack_is_spendable(pack, when):
            spendable += int(pack["balance_cents"])
        else:
            locked += int(pack["balance_cents"])
    return {
        "member_code": member["code"],
        "balance_cents": spendable,
        "locked_cents": locked,
        "packs": [
            {
                "code": pack["code"],
                "status": pack["status"],
                "balance_cents": pack["balance_cents"],
                "expires_on": pack["expires_on"],
                "invoice_status": pack["invoice_status"],
            }
            for pack in packs
        ],
    }


def _spendable_packs(store: Store, member_id: int, when: date) -> list[dict[str, Any]]:
    packs = [
        pack
        for pack in list_packs(store, member_ref=str(member_id))
        if billing.pack_is_spendable(pack, when)
    ]
    return sorted(packs, key=lambda pack: (str(pack["expires_on"]), int(pack["id"])))


def _draw(
    store: Store,
    actor: str,
    *,
    member_id: int,
    invoice_id: int,
    amount_cents: int,
    when: date,
    note: str,
) -> list[dict[str, Any]]:
    """Draw credit FIFO-by-expiry and mirror it onto the invoice."""
    packs = _spendable_packs(store, member_id, when)
    available = sum(int(pack["balance_cents"]) for pack in packs)
    if amount_cents > available:
        raise ConflictError(
            f"redemption exceeds spendable firing credit"
            f" ({available} cents; unpaid or expired packs do not count)"
        )
    allocations = []
    left = amount_cents
    for pack in packs:
        if left <= 0:
            break
        take = min(left, int(pack["balance_cents"]))
        store.conn.execute(
            "INSERT INTO credit_ledger (pack_id, kind, amount_cents,"
            " invoice_id, note, recorded_on, created_at)"
            " VALUES (?, 'redeem', ?, ?, ?, ?, ?)",
            (pack["id"], -take, invoice_id, note, when.isoformat(), now_iso()),
        )
        if take == int(pack["balance_cents"]):
            store.conn.execute(
                "UPDATE credit_packs SET status = 'exhausted' WHERE id = ?",
                (pack["id"],),
            )
        allocations.append({"pack_code": pack["code"], "amount_cents": take})
        left -= take
    billing.record_payment(
        store,
        actor,
        invoice_id,
        amount_cents=amount_cents,
        method="firing_credit",
        paid_on=when,
    )
    return allocations


def redeem(
    store: Store,
    actor: str,
    *,
    member_ref: str | int,
    invoice_id: int,
    amount_cents: int,
    on: str | date | None = None,
) -> dict[str, Any]:
    if amount_cents <= 0:
        raise ValidationError("redemption amount must be positive")
    when = parse_date(on, "redemption date") if on else date.today()
    with store.write(actor, "credits.redeem", "credit_pack"):
        member = members.get_member(store, member_ref)
        invoice = billing.get_invoice(store, invoice_id)
        if int(invoice["member_id"]) != int(member["id"]):
            raise ConflictError(
                "firing credit only pays its owner's invoices"
                f" (invoice {invoice_id} belongs to {invoice['member_code']})"
            )
        if invoice["status"] not in ("issued", "part_paid"):
            raise TransitionError(
                f"invoice {invoice_id} is {invoice['status']};"
                " credit pays issued invoices"
            )
        if amount_cents > int(invoice["balance_cents"]):
            raise ConflictError(
                "redemption exceeds the invoice balance"
                f" ({invoice['balance_cents']} cents)"
            )
        allocations = _draw(
            store,
            actor,
            member_id=int(member["id"]),
            invoice_id=invoice_id,
            amount_cents=amount_cents,
            when=when,
            note="invoice redemption",
        )
    return {
        "member_code": member["code"],
        "invoice_id": invoice_id,
        "redeemed_cents": amount_cents,
        "allocations": allocations,
        "invoice": billing.get_invoice(store, invoice_id),
        "balance": member_balance(store, int(member["id"]), on=when),
    }


def redeem_load_fees(
    store: Store,
    actor: str,
    *,
    member_ref: str | int,
    load_ref: str | int,
    amount_cents: int = 0,
    on: str | date | None = None,
) -> dict[str, Any]:
    """Pay a member's firing fees for one load from credit.

    Load fees invoice per owner with sourced ``load_item`` lines;
    this finds that invoice and redeems against it, defaulting
    to the smaller of the invoice balance and the credit balance.
    """
    when = parse_date(on, "redemption date") if on else date.today()
    member = members.get_member(store, member_ref)
    load = loads.get_load(store, load_ref)
    row = store.one(
        "SELECT DISTINCT i.id AS id FROM invoices i"
        " JOIN invoice_lines l ON l.invoice_id = i.id"
        " JOIN load_items li ON li.id = l.source_id"
        " WHERE l.source_type = 'load_item' AND li.load_id = ?"
        " AND i.member_id = ? AND i.status IN ('issued', 'part_paid')"
        " ORDER BY i.id LIMIT 1",
        (load["id"], member["id"]),
    )
    if row is None:
        raise TransitionError(
            f"no open firing-fee invoice for {member['code']}"
            f" on load {load['code']}; invoice the fees first"
        )
    invoice = billing.get_invoice(store, int(row["id"]))
    balance = member_balance(store, int(member["id"]), on=when)
    amount = amount_cents or min(
        int(invoice["balance_cents"]), int(balance["balance_cents"])
    )
    if amount <= 0:
        raise ConflictError(
            f"{member['code']} has no spendable firing credit for"
            f" load {load['code']}"
        )
    result = redeem(
        store,
        actor,
        member_ref=int(member["id"]),
        invoice_id=int(row["id"]),
        amount_cents=amount,
        on=when,
    )
    result["load_code"] = load["code"]
    return result


def expire_packs(
    store: Store, actor: str, *, on: str | date | None = None
) -> list[dict[str, Any]]:
    """Lapse active packs past their expiry, ledgering the loss."""
    when = parse_date(on, "expiry date") if on else date.today()
    results = []
    with store.write(actor, "credits.expire", "credit_pack"):
        for pack in list_packs(store, status="active"):
            if parse_date(str(pack["expires_on"])) >= when:
                continue
            balance = int(pack["balance_cents"])
            if balance:
                store.conn.execute(
                    "INSERT INTO credit_ledger (pack_id, kind, amount_cents,"
                    " invoice_id, note, recorded_on, created_at)"
                    " VALUES (?, 'expire', ?, NULL, '', ?, ?)",
                    (pack["id"], -balance, when.isoformat(), now_iso()),
                )
            store.conn.execute(
                "UPDATE credit_packs SET status = 'expired' WHERE id = ?",
                (pack["id"],),
            )
            result = get_pack(store, int(pack["id"]))
            result["expired_cents"] = balance
            results.append(result)
    return results


def refund_member(
    store: Store,
    actor: str,
    member_ref: str | int,
    *,
    haircut: float = DEFAULT_HAIRCUT,
    on: str | date | None = None,
) -> dict[str, Any]:
    """Refund unused credit when membership ends, minus the haircut."""
    haircut_tenths = require_range(
        parse_tenths(haircut, "haircut"), 0, 500, "haircut percent"
    )
    when = parse_date(on, "refund date") if on else date.today()
    with store.write(actor, "credits.refund", "credit_pack"):
        member = members.get_member(store, member_ref)
        if member["status"] == "active" and (
            memberships.live_membership(store, int(member["id"])) is not None
        ):
            raise TransitionError(
                f"{member['code']} still holds a live membership;"
                " credit refunds when membership ends"
            )
        packs = [
            pack
            for pack in list_packs(store, member_ref=str(member["id"]))
            if pack["status"] == "active" and int(pack["balance_cents"]) > 0
        ]
        if not packs:
            raise TransitionError(
                f"{member['code']} has no unused firing credit to refund"
            )
        total_balance = sum(int(pack["balance_cents"]) for pack in packs)
        refund, kept = refund_split(total_balance, haircut_tenths)
        for pack in packs:
            store.conn.execute(
                "INSERT INTO credit_ledger (pack_id, kind, amount_cents,"
                " invoice_id, note, recorded_on, created_at)"
                " VALUES (?, 'refund', ?, NULL, ?, ?, ?)",
                (
                    pack["id"],
                    -int(pack["balance_cents"]),
                    f"membership-end refund, haircut {haircut_tenths / 10}%",
                    when.isoformat(),
                    now_iso(),
                ),
            )
            store.conn.execute(
                "UPDATE credit_packs SET status = 'refunded' WHERE id = ?",
                (pack["id"],),
            )
    return {
        "member_code": member["code"],
        "packs_refunded": [pack["code"] for pack in packs],
        "balance_cents": total_balance,
        "refund_cents": refund,
        "haircut_cents": kept,
        "haircut_tenths": haircut_tenths,
    }


# ----------------------------------------------------------------- reports


def low_balance(
    store: Store,
    *,
    threshold_cents: int = 1000,
    on: str | date | None = None,
) -> list[dict[str, Any]]:
    if threshold_cents < 0:
        raise ValidationError("threshold must not be negative")
    when = parse_date(on, "report date") if on else date.today()
    member_ids = {int(pack["member_id"]) for pack in list_packs(store, status="active")}
    rows = []
    for member_id in sorted(member_ids):
        balance = member_balance(store, member_id, on=when)
        if int(balance["balance_cents"]) < threshold_cents:
            rows.append(
                {
                    "member_code": balance["member_code"],
                    "balance_cents": balance["balance_cents"],
                    "locked_cents": balance["locked_cents"],
                    "threshold_cents": threshold_cents,
                }
            )
    return sorted(rows, key=lambda row: int(row["balance_cents"]))


def expiring(
    store: Store, *, on: str | date | None = None, within_days: int = 30
) -> list[dict[str, Any]]:
    when = parse_date(on, "report date") if on else date.today()
    require_range(within_days, 0, 365, "within days")
    rows = []
    for pack in list_packs(store, status="active"):
        expires = parse_date(str(pack["expires_on"]))
        if int(pack["balance_cents"]) > 0 and expires <= when + timedelta(
            days=within_days
        ):
            rows.append(
                {
                    "pack_code": pack["code"],
                    "member_code": pack["member_code"],
                    "balance_cents": pack["balance_cents"],
                    "expires_on": pack["expires_on"],
                    "days_left": (expires - when).days,
                    "overdue": expires < when,
                }
            )
    return sorted(rows, key=lambda row: str(row["expires_on"]))


def credit_summary(store: Store, *, on: str | date | None = None) -> dict[str, Any]:
    packs = list_packs(store)
    by_status: dict[str, int] = {}
    for pack in packs:
        by_status[str(pack["status"])] = by_status.get(str(pack["status"]), 0) + 1
    ledger = store.all("SELECT kind, amount_cents FROM credit_ledger")
    totals: dict[str, int] = {}
    for entry in ledger:
        kind = str(entry["kind"])
        totals[kind] = totals.get(kind, 0) + abs(int(entry["amount_cents"]))
    return {
        "packs": len(packs),
        "by_status": by_status,
        "face_sold_cents": sum(int(p["face_cents"]) for p in packs),
        "discount_cents": sum(int(p["discount_cents"]) for p in packs),
        "liability_cents": sum(
            int(p["balance_cents"]) for p in packs if p["status"] == "active"
        ),
        "redeemed_cents": totals.get("redeem", 0),
        "expired_cents": totals.get("expire", 0),
        "refunded_balance_cents": totals.get("refund", 0),
        "expiring_soon": len(expiring(store, on=on)),
        "low_balance_members": len(low_balance(store, on=on)),
    }
