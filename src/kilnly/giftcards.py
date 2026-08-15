"""Gift cards and studio credit.

A gift card is money the studio owes someone in ware, firings or
shelf space. That makes it a liability with rules, not a coupon:

- A card is issued for a fixed amount with an expiry (a year by
  default), optionally invoiced to the purchasing member exactly
  once through the billing core, so the sale of the card and the
  liability it creates are both on the books.
- Redemption pays a real invoice: the amount may not exceed the
  card balance or the invoice balance, the payment is recorded
  with method ``gift_card`` so takings reports can tell card money
  from cash, and a card spent to zero is exhausted.
- A refund can be credited back to a card (a returned mug bought
  with one), but never above the card's issued amount — a card
  cannot quietly become a savings account.
- Voiding needs a reason and is refused once money has been spent
  from the card; expiry is an explicit sweep that releases the
  remaining liability with an event, never a silent disappearance.
- Every movement is an append-only event carrying the balance
  after it, so any card's history replays exactly.

The liability report is the number the studio must be able to
answer at any moment: how much unspent card money is outstanding,
and how much of it expires soon.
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
from .store import Store, grouped_rows, lookup_code_or_id, rows_by_id
from .values import now_iso, parse_date, require_choice, require_code, require_text

STATUSES = ("active", "exhausted", "expired", "void")
EVENT_KINDS = ("issue", "redeem", "refund", "void", "expire", "transfer")
DEFAULT_VALID_DAYS = 365
EXPIRING_SOON_DAYS = 30


def _event(
    store: Store,
    card_id: int,
    kind: str,
    *,
    amount_cents: int,
    balance_after_cents: int,
    on: date,
    invoice_id: int | None = None,
    note: str = "",
) -> None:
    store.conn.execute(
        "INSERT INTO gift_card_events (card_id, kind, amount_cents,"
        " balance_after_cents, invoice_id, note, on_date, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            card_id,
            kind,
            amount_cents,
            balance_after_cents,
            invoice_id,
            note,
            on.isoformat(),
            now_iso(),
        ),
    )


def issue_card(
    store: Store,
    actor: str,
    *,
    code: str,
    amount_cents: int,
    purchaser_ref: str | int | None = None,
    recipient: str = "",
    issued_on: str | date | None = None,
    valid_days: int = DEFAULT_VALID_DAYS,
    expires_on: str | date | None = None,
    invoice_purchaser: bool = False,
) -> dict[str, Any]:
    code = require_code(code, "gift card code")
    if amount_cents <= 0:
        raise ValidationError("gift card amount must be positive")
    if valid_days < 1:
        raise ValidationError("valid days must be at least one")
    issued = parse_date(issued_on, "issued date") if issued_on else date.today()
    expires = (
        parse_date(expires_on, "expiry date")
        if expires_on
        else issued + timedelta(days=valid_days)
    )
    if expires <= issued:
        raise ValidationError("expiry date must be after the issued date")
    if invoice_purchaser and not purchaser_ref:
        raise ValidationError("invoicing a card needs a purchasing member")
    try:
        with store.write(actor, "gift_card.issue", "gift_card", detail={"code": code}):
            purchaser_id = None
            if purchaser_ref:
                purchaser_id = int(members.get_member(store, purchaser_ref)["id"])
            cursor = store.conn.execute(
                "INSERT INTO gift_cards (code, purchaser_member_id, recipient,"
                " initial_cents, balance_cents, status, issued_on,"
                " expires_on, created_at)"
                " VALUES (?, ?, ?, ?, ?, 'active', ?, ?, ?)",
                (
                    code,
                    purchaser_id,
                    recipient.strip(),
                    amount_cents,
                    amount_cents,
                    issued.isoformat(),
                    expires.isoformat(),
                    now_iso(),
                ),
            )
            card_id = int(cursor.lastrowid or 0)
            _event(
                store,
                card_id,
                "issue",
                amount_cents=amount_cents,
                balance_after_cents=amount_cents,
                on=issued,
                note=f"for {recipient.strip()}" if recipient.strip() else "",
            )
            invoice_id = None
            if invoice_purchaser and purchaser_ref:
                invoice = billing.create_invoice(store, actor, member_ref=purchaser_ref)
                invoice_id = int(invoice["id"])
                billing.add_line(
                    store,
                    actor,
                    invoice_id=invoice_id,
                    description=f"Gift card {code}",
                    amount_cents=amount_cents,
                    source_type="gift_card",
                    source_id=card_id,
                )
                billing.issue_invoice(store, actor, invoice_id, issued_on=issued)
                store.conn.execute(
                    "UPDATE gift_cards SET invoice_id = ? WHERE id = ?",
                    (invoice_id, card_id),
                )
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"gift card code already exists: {code}"
        ) from exc
    return get_card(store, card_id)


def _decorate_card(
    row: dict[str, Any],
    purchaser_code: Any,
    events: list[dict[str, Any]],
    when: date,
) -> dict[str, Any]:
    expires = parse_date(str(row["expires_on"]))
    return {
        **row,
        "purchaser_code": purchaser_code,
        "redeemed_cents": int(row["initial_cents"]) - int(row["balance_cents"])
        if row["status"] in ("active", "exhausted")
        else sum(-int(e["amount_cents"]) for e in events if e["kind"] == "redeem"),
        "days_to_expiry": (expires - when).days,
        "past_expiry": row["status"] == "active" and when > expires,
        "events": events,
    }


def _decorate_rows(
    store: Store,
    rows: list[dict[str, Any]],
    on: str | date | None = None,
) -> list[dict[str, Any]]:
    if not rows:
        return []
    when = parse_date(on, "report date") if on else date.today()
    member_rows = rows_by_id(
        store,
        "members",
        [
            int(row["purchaser_member_id"])
            for row in rows
            if row["purchaser_member_id"] is not None
        ],
    )
    events = grouped_rows(
        store,
        "gift_card_events",
        "card_id",
        [int(row["id"]) for row in rows],
        frozenset({"card_id"}),
    )
    return [
        _decorate_card(
            row,
            (
                member_rows[int(row["purchaser_member_id"])]["code"]
                if row["purchaser_member_id"] is not None
                else None
            ),
            events[int(row["id"])],
            when,
        )
        for row in rows
    ]


def get_card(
    store: Store, ref: str | int, *, on: str | date | None = None
) -> dict[str, Any]:
    row = lookup_code_or_id(store, "gift_cards", ref)
    if row is None:
        raise NotFoundError(f"gift card not found: {ref}")
    return _decorate_rows(store, [row], on)[0]


def list_cards(
    store: Store,
    *,
    status: str = "",
    purchaser_ref: str = "",
    on: str | date | None = None,
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, STATUSES, "gift card status"))
    if purchaser_ref:
        clauses.append("purchaser_member_id = ?")
        params.append(members.get_member(store, purchaser_ref)["id"])
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM gift_cards{where} ORDER BY expires_on, code",  # noqa: S608
        tuple(params),
    )
    return _decorate_rows(store, rows, on)


def _require_spendable(card: dict[str, Any], when: date) -> None:
    if card["status"] != "active":
        raise TransitionError(
            f"gift card {card['code']} is {card['status']}; it cannot be spent"
        )
    if when > parse_date(str(card["expires_on"])):
        raise TransitionError(
            f"gift card {card['code']} expired on {card['expires_on']}"
        )
    if when < parse_date(str(card["issued_on"])):
        raise ValidationError("redemption date is before the card was issued")


def redeem_card(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    invoice_id: int,
    amount_cents: int | None = None,
    on: str | date | None = None,
    note: str = "",
) -> dict[str, Any]:
    """Pay (part of) an issued invoice from a card's balance."""
    when = parse_date(on, "redemption date") if on else date.today()
    if amount_cents is not None and amount_cents <= 0:
        raise ValidationError("redemption amount must be positive")
    with store.write(actor, "gift_card.redeem", "gift_card"):
        card = get_card(store, ref, on=when)
        _require_spendable(card, when)
        invoice = billing.get_invoice(store, invoice_id)
        if invoice["status"] not in ("issued", "part_paid"):
            raise TransitionError(
                f"invoice #{invoice_id} is {invoice['status']}; only an"
                " issued invoice can be paid by gift card"
            )
        amount = (
            amount_cents
            if amount_cents is not None
            else min(int(card["balance_cents"]), int(invoice["balance_cents"]))
        )
        if amount > int(card["balance_cents"]):
            raise ConflictError(
                f"gift card {card['code']} holds"
                f" {card['balance_cents']} cents; cannot redeem {amount}"
            )
        if amount > int(invoice["balance_cents"]):
            raise ConflictError(
                f"invoice #{invoice_id} balance is"
                f" {invoice['balance_cents']} cents; cannot redeem {amount}"
            )
        billing.record_payment(
            store,
            actor,
            invoice_id,
            amount_cents=amount,
            method="gift_card",
            paid_on=when,
        )
        new_balance = int(card["balance_cents"]) - amount
        store.conn.execute(
            "UPDATE gift_cards SET balance_cents = ?, status = ? WHERE id = ?",
            (
                new_balance,
                "exhausted" if new_balance == 0 else "active",
                card["id"],
            ),
        )
        _event(
            store,
            int(card["id"]),
            "redeem",
            amount_cents=-amount,
            balance_after_cents=new_balance,
            on=when,
            invoice_id=invoice_id,
            note=note.strip(),
        )
    result = get_card(store, card["id"], on=when)
    result["redeemed_now_cents"] = amount
    result["invoice_id_paid"] = invoice_id
    return result


def refund_to_card(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    amount_cents: int,
    note: str,
    on: str | date | None = None,
) -> dict[str, Any]:
    """Credit a refund back to a card, capped at its issued amount."""
    note = require_text(note, "refund note")
    if amount_cents <= 0:
        raise ValidationError("refund amount must be positive")
    when = parse_date(on, "refund date") if on else date.today()
    with store.write(actor, "gift_card.refund", "gift_card"):
        card = get_card(store, ref, on=when)
        if card["status"] not in ("active", "exhausted"):
            raise TransitionError(
                f"gift card {card['code']} is {card['status']}; refunds"
                " go to a live card"
            )
        if when > parse_date(str(card["expires_on"])):
            raise TransitionError(
                f"gift card {card['code']} expired on {card['expires_on']}"
            )
        new_balance = int(card["balance_cents"]) + amount_cents
        if new_balance > int(card["initial_cents"]):
            raise ConflictError(
                f"refund would take card {card['code']} to {new_balance}"
                f" cents, above its issued {card['initial_cents']}"
            )
        store.conn.execute(
            "UPDATE gift_cards SET balance_cents = ?, status = 'active'"
            " WHERE id = ?",
            (new_balance, card["id"]),
        )
        _event(
            store,
            int(card["id"]),
            "refund",
            amount_cents=amount_cents,
            balance_after_cents=new_balance,
            on=when,
            note=note,
        )
    return get_card(store, card["id"], on=when)


def transfer_card(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    recipient: str,
    on: str | date | None = None,
) -> dict[str, Any]:
    recipient = require_text(recipient, "recipient")
    when = parse_date(on, "transfer date") if on else date.today()
    with store.write(actor, "gift_card.transfer", "gift_card"):
        card = get_card(store, ref, on=when)
        if card["status"] != "active":
            raise TransitionError(f"gift card {card['code']} is {card['status']}")
        store.conn.execute(
            "UPDATE gift_cards SET recipient = ? WHERE id = ?",
            (recipient, card["id"]),
        )
        _event(
            store,
            int(card["id"]),
            "transfer",
            amount_cents=0,
            balance_after_cents=int(card["balance_cents"]),
            on=when,
            note=f"transferred to {recipient}",
        )
    return get_card(store, card["id"], on=when)


def void_card(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    note: str,
    on: str | date | None = None,
) -> dict[str, Any]:
    note = require_text(note, "void reason")
    when = parse_date(on, "void date") if on else date.today()
    with store.write(actor, "gift_card.void", "gift_card"):
        card = get_card(store, ref, on=when)
        if card["status"] != "active":
            raise TransitionError(f"gift card {card['code']} is {card['status']}")
        if int(card["balance_cents"]) != int(card["initial_cents"]):
            raise ConflictError(
                f"gift card {card['code']} has been partly spent;"
                " a spent card cannot be voided"
            )
        store.conn.execute(
            "UPDATE gift_cards SET status = 'void', balance_cents = 0" " WHERE id = ?",
            (card["id"],),
        )
        _event(
            store,
            int(card["id"]),
            "void",
            amount_cents=-int(card["balance_cents"]),
            balance_after_cents=0,
            on=when,
            note=note,
        )
    return get_card(store, card["id"], on=when)


def expire_cards(
    store: Store, actor: str, *, on: str | date | None = None
) -> dict[str, Any]:
    """Sweep active cards past expiry, releasing their liability."""
    when = parse_date(on, "expiry sweep date") if on else date.today()
    expired: list[dict[str, Any]] = []
    expired_ids: list[int] = []
    with store.write(actor, "gift_card.expire_sweep", "gift_card"):
        for card in list_cards(store, status="active", on=when):
            if when <= parse_date(str(card["expires_on"])):
                continue
            balance = int(card["balance_cents"])
            store.conn.execute(
                "UPDATE gift_cards SET status = 'expired',"
                " balance_cents = 0 WHERE id = ?",
                (card["id"],),
            )
            _event(
                store,
                int(card["id"]),
                "expire",
                amount_cents=-balance,
                balance_after_cents=0,
                on=when,
                note=f"expired {card['expires_on']}",
            )
            expired_ids.append(int(card["id"]))
        expired_rows = rows_by_id(store, "gift_cards", expired_ids)
        expired = _decorate_rows(
            store, [expired_rows[card_id] for card_id in expired_ids], when
        )
    return {
        "on": when.isoformat(),
        "expired_count": len(expired),
        "released_cents": sum(
            -int(e["amount_cents"])
            for card in expired
            for e in card["events"]
            if e["kind"] == "expire"
        ),
        "expired": expired,
    }


def liability_report(store: Store, *, on: str | date | None = None) -> dict[str, Any]:
    when = parse_date(on, "report date") if on else date.today()
    cards = list_cards(store, on=when)
    active = [c for c in cards if c["status"] == "active"]
    expiring_soon = [
        c for c in active if 0 <= int(c["days_to_expiry"]) <= EXPIRING_SOON_DAYS
    ]
    past_expiry = [c for c in active if c["past_expiry"]]
    by_status: dict[str, int] = {}
    for card in cards:
        by_status[str(card["status"])] = by_status.get(str(card["status"]), 0) + 1
    return {
        "on": when.isoformat(),
        "cards": len(cards),
        "by_status": by_status,
        "issued_cents": sum(int(c["initial_cents"]) for c in cards),
        "outstanding_cents": sum(int(c["balance_cents"]) for c in active),
        "active_cards": len(active),
        "expiring_soon_cents": sum(int(c["balance_cents"]) for c in expiring_soon),
        "expiring_soon_cards": len(expiring_soon),
        "past_expiry_cents": sum(int(c["balance_cents"]) for c in past_expiry),
        "past_expiry_cards": len(past_expiry),
    }
