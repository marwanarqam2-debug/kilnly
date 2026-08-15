"""Retail returns, exchanges and the ware warranty.

A sale is not the end of a piece's story. Within thirty days a
buyer may bring finished ware back for a refund or an exchange;
within a year a latent defect — crazing that only shows after
weeks of tea, a dunting crack, glaze peeling off the foot — is a
warranty claim, not bad luck. The three paths share one register
because they share the hard rules:

- The piece must really have been sold here: the return hangs off
  a live retail sale, the piece is still ``sold``, and only one
  return per sale may be live at a time. A settled refund marks
  the sale refunded, so the same mug cannot be refunded twice
  through the plain refund path either.
- Condition is assessed before money moves. Resalable ware goes
  back to ``finished`` at its shelf price, seconds go back at a
  markdown, damaged ware is broken on the register rather than
  quietly reshelved.
- A restocking fee (10% by default, capped at 50%) applies to
  change-of-mind refunds and exchanges; it is waived for defects
  and warranty work. A refund never exceeds what was paid.
- Refunds go to the original payment method, onto an existing
  gift card (capped at that card's issued amount, as all card
  refunds are), or as studio credit issued as a fresh gift card
  so the liability is spendable and on the books.
- An exchange sells the replacement through the ordinary retail
  path, so consigned, exhibited, layaway, set and wholesale
  reservations all block it exactly as they block a sale. The
  price difference is settled once: invoiced to the buyer when
  they are a member, recorded as counter charge or credit
  otherwise.
- Warranty outcomes are repair (the piece goes home, the studio
  bears the recorded repair cost), replace (a like sale at the
  original amount, revenue-neutral) or refund in full.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Any

from . import billing, giftcards, members, pieces, sales
from .errors import (
    ConflictError,
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .store import Store, lookup_code_or_id, rows_by_id
from .values import (
    now_iso,
    parse_date,
    parse_tenths,
    require_choice,
    require_code,
    require_range,
    require_text,
)

KINDS = ("refund", "exchange", "warranty")
STATUSES = ("open", "settled", "rejected", "withdrawn")
CONDITIONS = ("resalable", "seconds", "damaged")
REFUND_METHODS = ("original", "gift_card", "studio_credit")
WARRANTY_OUTCOMES = ("repair", "replace", "refund")
RETURN_REASONS = ("changed_mind", "wrong_size", "gift", "duplicate", "defect")
WARRANTY_REASONS = ("crazing", "dunting", "glaze_peeling", "other_defect")
REASONS = RETURN_REASONS + WARRANTY_REASONS
RETURN_WINDOW_DAYS = 30
WARRANTY_WINDOW_DAYS = 365
DEFAULT_RESTOCKING_TENTHS = 100  # 10.0%
MAX_RESTOCKING_TENTHS = 500  # 50.0%
SECONDS_MARKDOWN_TENTHS = 400  # seconds reshelve at 60% of list
OPEN_AGEING_DAYS = 14


def _window_days(kind: str) -> int:
    return WARRANTY_WINDOW_DAYS if kind == "warranty" else RETURN_WINDOW_DAYS


def _decorate_return(
    row: dict[str, Any],
    sale: dict[str, Any],
    piece: dict[str, Any],
    maker_code: Any,
    exchange_code: Any,
    card_code: Any,
    buyer_member_code: Any,
) -> dict[str, Any]:
    return {
        **row,
        "piece_code": piece["code"],
        "piece_status": piece["status"],
        "maker_code": maker_code,
        "buyer": sale["buyer"],
        "sold_on": sale["sold_on"],
        "paid_cents": int(sale["paid_cents"]),
        "list_cents": int(sale["list_cents"]),
        "sale_method": sale["method"],
        "exchange_piece_code": exchange_code,
        "gift_card_code": card_code,
        "buyer_member_code": buyer_member_code,
        "expected_refund_cents": expected_refund_cents(row, int(sale["paid_cents"])),
    }


def _decorate_rows(store: Store, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    sale_rows = rows_by_id(store, "retail_sales", [int(row["sale_id"]) for row in rows])
    piece_ids = [int(row["piece_id"]) for row in rows]
    piece_ids += [
        int(row["exchange_piece_id"])
        for row in rows
        if row["exchange_piece_id"] is not None
    ]
    # The maker is the member who made the sold piece.
    piece_ids += [int(sale["piece_id"]) for sale in sale_rows.values()]
    piece_rows = rows_by_id(store, "pieces", piece_ids)
    member_ids = [
        int(row["buyer_member_id"])
        for row in rows
        if row["buyer_member_id"] is not None
    ]
    member_ids += [
        int(piece_rows[int(sale["piece_id"])]["member_id"])
        for sale in sale_rows.values()
    ]
    member_rows = rows_by_id(store, "members", member_ids)
    card_rows = rows_by_id(
        store,
        "gift_cards",
        [int(row["gift_card_id"]) for row in rows if row["gift_card_id"] is not None],
    )
    return [
        _decorate_return(
            row,
            sale_rows[int(row["sale_id"])],
            piece_rows[int(row["piece_id"])],
            member_rows[
                int(
                    piece_rows[int(sale_rows[int(row["sale_id"])]["piece_id"])][
                        "member_id"
                    ]
                )
            ]["code"],
            (
                piece_rows[int(row["exchange_piece_id"])]["code"]
                if row["exchange_piece_id"] is not None
                else None
            ),
            (
                card_rows[int(row["gift_card_id"])]["code"]
                if row["gift_card_id"] is not None
                else None
            ),
            (
                member_rows[int(row["buyer_member_id"])]["code"]
                if row["buyer_member_id"] is not None
                else None
            ),
        )
        for row in rows
    ]


def get_return(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "ware_returns", ref)
    if row is None:
        raise NotFoundError(f"return not found: {ref}")
    return _decorate_rows(store, [row])[0]


def expected_refund_cents(row: dict[str, Any], paid_cents: int) -> int:
    """What an open return would pay back, fee deducted, never negative."""
    if row["status"] == "settled":
        return int(row["refund_cents"])
    fee = paid_cents * int(row["restocking_tenths"]) // 1000
    return max(0, paid_cents - fee)


def list_returns(
    store: Store,
    *,
    status: str = "",
    kind: str = "",
    reason: str = "",
    piece_ref: str = "",
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, STATUSES, "return status"))
    if kind:
        clauses.append("kind = ?")
        params.append(require_choice(kind, KINDS, "return kind"))
    if reason:
        clauses.append("reason = ?")
        params.append(require_choice(reason, REASONS, "return reason"))
    if piece_ref:
        clauses.append("piece_id = ?")
        params.append(int(pieces.get_piece(store, piece_ref)["id"]))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM ware_returns{where} ORDER BY opened_on, id",  # noqa: S608
        tuple(params),
    )
    return _decorate_rows(store, rows)


def open_return(
    store: Store,
    actor: str,
    *,
    code: str,
    sale_id: int,
    kind: str = "refund",
    reason: str = "changed_mind",
    restocking: float | None = None,
    buyer_member_ref: str | int = "",
    on: str | date | None = None,
    notes: str = "",
) -> dict[str, Any]:
    """Open a return against a live retail sale, inside its window."""
    code = require_code(code, "return code")
    kind = require_choice(kind, KINDS, "return kind")
    allowed_reasons = WARRANTY_REASONS if kind == "warranty" else RETURN_REASONS
    reason = require_choice(reason, allowed_reasons, f"{kind} reason")
    if restocking is None:
        restocking_tenths = (
            0 if kind == "warranty" or reason == "defect" else DEFAULT_RESTOCKING_TENTHS
        )
    else:
        restocking_tenths = parse_tenths(restocking, "restocking fee")
        require_range(restocking_tenths, 0, MAX_RESTOCKING_TENTHS, "restocking fee")
        if kind == "warranty" and restocking_tenths:
            raise ValidationError("warranty work carries no restocking fee")
    when = parse_date(on, "return date") if on else date.today()
    try:
        with store.write(actor, "return.open", "ware_return", detail={"code": code}):
            sale = sales.get_sale(store, sale_id)
            if sale["refunded_on"]:
                raise TransitionError(
                    f"sale #{sale_id} was already refunded on"
                    f" {sale['refunded_on']}; nothing to return against it"
                )
            piece = pieces.get_piece(store, int(sale["piece_id"]))
            if piece["status"] != "sold":
                raise TransitionError(
                    f"piece {piece['code']} is {piece['status']}, not sold;"
                    " only sold ware comes back"
                )
            age = (when - parse_date(str(sale["sold_on"]))).days
            if age < 0:
                raise ValidationError("return date is before the sale date")
            window = _window_days(kind)
            if age > window:
                raise TransitionError(
                    f"sale #{sale_id} is {age} days old; the {kind}"
                    f" window closes after {window} days"
                )
            live = store.one(
                "SELECT code FROM ware_returns WHERE sale_id = ?"
                " AND status = 'open'",
                (sale_id,),
            )
            if live is not None:
                raise ConflictError(
                    f"sale #{sale_id} already has live return"
                    f" {live['code']}; settle or withdraw it first"
                )
            buyer_member_id = None
            if buyer_member_ref != "":
                buyer_member_id = int(members.get_member(store, buyer_member_ref)["id"])
            cursor = store.conn.execute(
                "INSERT INTO ware_returns (code, sale_id, piece_id, kind,"
                " reason, status, restocking_tenths, buyer_member_id,"
                " opened_on, notes, created_at)"
                " VALUES (?, ?, ?, ?, ?, 'open', ?, ?, ?, ?, ?)",
                (
                    code,
                    sale_id,
                    piece["id"],
                    kind,
                    reason,
                    restocking_tenths,
                    buyer_member_id,
                    when.isoformat(),
                    notes.strip(),
                    now_iso(),
                ),
            )
            return_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"return code already exists: {code}"
        ) from exc
    return get_return(store, return_id)


def assess_return(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    condition: str,
    note: str = "",
) -> dict[str, Any]:
    """Record the bench assessment that routes the piece at settlement."""
    condition = require_choice(condition, CONDITIONS, "condition")
    with store.write(actor, "return.assess", "ware_return"):
        row = get_return(store, ref)
        if row["status"] != "open":
            raise TransitionError(
                f"return {row['code']} is {row['status']}; only an open"
                " return is assessed"
            )
        store.conn.execute(
            "UPDATE ware_returns SET condition = ?, assessment_note = ?"
            " WHERE id = ?",
            (condition, note.strip(), row["id"]),
        )
    return get_return(store, int(row["id"]))


def _route_piece(store: Store, row: dict[str, Any], when: date, note: str) -> str:
    """Send the returned piece where its condition says it belongs."""
    condition = str(row["condition"])
    piece = pieces.get_piece(store, int(row["piece_id"]))
    if condition == "damaged":
        target = "broken"
        price = int(piece["price_cents"])
    elif condition == "seconds":
        target = "finished"
        price = int(row["list_cents"]) * (1000 - SECONDS_MARKDOWN_TENTHS) // 1000
    else:
        target = "finished"
        price = int(row["list_cents"])
    store.conn.execute(
        "UPDATE pieces SET status = ?, price_cents = ?, sold_on = NULL,"
        " sold_price_cents = NULL, buyer = '' WHERE id = ?",
        (target, price, piece["id"]),
    )
    pieces._record_event(  # noqa: SLF001 - same package, return routing
        store, int(piece["id"]), "sold", target, when, note
    )
    return target


def _mark_sale_refunded(
    store: Store, row: dict[str, Any], when: date, note: str
) -> None:
    store.conn.execute(
        "UPDATE retail_sales SET refunded_on = ?, refund_note = ? WHERE id = ?",
        (when.isoformat(), note, row["sale_id"]),
    )


def _pay_refund(
    store: Store,
    actor: str,
    row: dict[str, Any],
    *,
    amount_cents: int,
    method: str,
    gift_card_ref: str,
    when: date,
) -> int | None:
    """Pay a refund by the chosen route; returns any gift card id."""
    if amount_cents <= 0:
        return None
    if method == "original":
        return None
    if method == "gift_card":
        if not gift_card_ref:
            raise ValidationError(
                "refunding to a gift card needs the card (--gift-card)"
            )
        card = giftcards.refund_to_card(
            store,
            actor,
            gift_card_ref,
            amount_cents=amount_cents,
            note=f"return {row['code']} piece {row['piece_code']}",
            on=when,
        )
        return int(card["id"])
    # Studio credit is issued as a fresh gift card so it is
    # spendable against invoices and counted in card liability.
    card_code = gift_card_ref or f"RET-{row['code']}"
    card = giftcards.issue_card(
        store,
        actor,
        code=card_code,
        amount_cents=amount_cents,
        recipient=str(row["buyer"]),
        issued_on=when,
    )
    return int(card["id"])


def settle_return(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    refund_method: str = "original",
    gift_card_ref: str = "",
    exchange_piece_ref: str = "",
    outcome: str = "",
    repair_cost_cents: int = 0,
    on: str | date | None = None,
) -> dict[str, Any]:
    """Settle an assessed return: money, piece routing, once only."""
    refund_method = require_choice(refund_method, REFUND_METHODS, "refund method")
    if repair_cost_cents < 0:
        raise ValidationError("repair cost must not be negative")
    when = parse_date(on, "settlement date") if on else date.today()
    with store.write(actor, "return.settle", "ware_return"):
        row = get_return(store, ref)
        if row["status"] != "open":
            raise TransitionError(
                f"return {row['code']} is {row['status']}; it cannot settle"
            )
        if not row["condition"]:
            raise TransitionError(
                f"return {row['code']} has no condition assessment;"
                " assess it before settling"
            )
        if when < parse_date(str(row["opened_on"])):
            raise ValidationError("settlement date is before the return opened")
        paid = int(row["paid_cents"])
        fee = paid * int(row["restocking_tenths"]) // 1000
        refund_cents = 0
        difference_cents = 0
        credit_cents = 0
        invoice_id: int | None = None
        gift_card_id: int | None = None
        exchange_piece_id: int | None = None
        exchange_sale_id: int | None = None
        warranty_outcome = ""
        kind = str(row["kind"])
        if kind == "refund":
            refund_cents = max(0, paid - fee)
            gift_card_id = _pay_refund(
                store,
                actor,
                row,
                amount_cents=refund_cents,
                method=refund_method,
                gift_card_ref=gift_card_ref,
                when=when,
            )
            _mark_sale_refunded(
                store, row, when, f"return {row['code']}: {row['reason']}"
            )
            _route_piece(
                store, row, when, f"returned {row['code']} ({row['condition']})"
            )
        elif kind == "exchange":
            if not exchange_piece_ref:
                raise ValidationError(
                    "an exchange needs the replacement piece (--piece)"
                )
            replacement = pieces.get_piece(store, exchange_piece_ref)
            if int(replacement["id"]) == int(row["piece_id"]):
                raise ValidationError("a piece cannot be exchanged for itself")
            # The ordinary retail path enforces every availability
            # rule (consignment, exhibition, layaway, set, wholesale,
            # grading cap) on the replacement.
            new_sale = sales.record_sale(
                store,
                actor,
                piece_ref=str(replacement["code"]),
                buyer=str(row["buyer"]),
                method=str(row["sale_method"]),
                on=when,
            )
            exchange_piece_id = int(replacement["id"])
            exchange_sale_id = int(new_sale["id"])
            value_back = max(0, paid - fee)
            difference_cents = int(new_sale["paid_cents"]) - value_back
            if difference_cents > 0 and row["buyer_member_id"] is not None:
                invoice = billing.create_invoice(
                    store, actor, member_ref=int(row["buyer_member_id"])
                )
                invoice_id = int(invoice["id"])
                billing.add_line(
                    store,
                    actor,
                    invoice_id=invoice_id,
                    description=(
                        f"Exchange difference return {row['code']}"
                        f" {row['piece_code']} for {replacement['code']}"
                    ),
                    amount_cents=difference_cents,
                    source_type="return_exchange_difference",
                    source_id=int(row["id"]),
                )
                billing.issue_invoice(store, actor, invoice_id, issued_on=when)
            elif difference_cents < 0:
                credit_cents = -difference_cents
                gift_card_id = _pay_refund(
                    store,
                    actor,
                    row,
                    amount_cents=credit_cents,
                    method=refund_method,
                    gift_card_ref=gift_card_ref,
                    when=when,
                )
            _mark_sale_refunded(
                store, row, when, f"exchange {row['code']} for {replacement['code']}"
            )
            _route_piece(
                store, row, when, f"exchanged {row['code']} ({row['condition']})"
            )
        else:  # warranty
            warranty_outcome = require_choice(
                outcome, WARRANTY_OUTCOMES, "warranty outcome"
            )
            fee = 0
            if warranty_outcome == "repair":
                if repair_cost_cents <= 0:
                    raise ValidationError(
                        "a warranty repair records its cost (--repair-cost)"
                    )
                pieces._record_event(  # noqa: SLF001 - same package
                    store,
                    int(row["piece_id"]),
                    "sold",
                    "sold",
                    when,
                    f"warranty repair {row['code']}: {row['reason']}",
                )
            elif warranty_outcome == "replace":
                if not exchange_piece_ref:
                    raise ValidationError(
                        "a warranty replacement needs the piece (--piece)"
                    )
                replacement = pieces.get_piece(store, exchange_piece_ref)
                if int(replacement["id"]) == int(row["piece_id"]):
                    raise ValidationError("a piece cannot be replaced with itself")
                # Sold at the original amount: with the first sale
                # marked refunded below, revenue is unchanged.
                new_sale = sales.record_sale(
                    store,
                    actor,
                    piece_ref=str(replacement["code"]),
                    buyer=str(row["buyer"]),
                    price_cents=paid,
                    method=str(row["sale_method"]),
                    on=when,
                )
                exchange_piece_id = int(replacement["id"])
                exchange_sale_id = int(new_sale["id"])
                _mark_sale_refunded(
                    store,
                    row,
                    when,
                    f"warranty replacement {row['code']}" f" for {replacement['code']}",
                )
                _route_piece(
                    store,
                    row,
                    when,
                    f"warranty return {row['code']} ({row['condition']})",
                )
            else:  # warranty refund, in full
                refund_cents = paid
                gift_card_id = _pay_refund(
                    store,
                    actor,
                    row,
                    amount_cents=refund_cents,
                    method=refund_method,
                    gift_card_ref=gift_card_ref,
                    when=when,
                )
                _mark_sale_refunded(store, row, when, f"warranty refund {row['code']}")
                _route_piece(
                    store,
                    row,
                    when,
                    f"warranty return {row['code']} ({row['condition']})",
                )
        if refund_cents > paid:
            raise ConflictError("refund exceeds the amount paid")
        store.conn.execute(
            "UPDATE ware_returns SET status = 'settled', settled_on = ?,"
            " refund_method = ?, refund_cents = ?, fee_cents = ?,"
            " difference_cents = ?, credit_cents = ?, invoice_id = ?,"
            " gift_card_id = ?, exchange_piece_id = ?,"
            " exchange_sale_id = ?, warranty_outcome = ?,"
            " repair_cost_cents = ? WHERE id = ?",
            (
                when.isoformat(),
                refund_method,
                refund_cents,
                fee,
                difference_cents,
                credit_cents,
                invoice_id,
                gift_card_id,
                exchange_piece_id,
                exchange_sale_id,
                warranty_outcome,
                repair_cost_cents if warranty_outcome == "repair" else 0,
                row["id"],
            ),
        )
    return get_return(store, int(row["id"]))


def _close_return(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    status: str,
    reason: str,
    on: str | date | None,
) -> dict[str, Any]:
    when = parse_date(on, "date") if on else date.today()
    with store.write(actor, f"return.{status}", "ware_return"):
        row = get_return(store, ref)
        if row["status"] != "open":
            raise TransitionError(
                f"return {row['code']} is {row['status']}; only an open"
                f" return can be {status}"
            )
        store.conn.execute(
            "UPDATE ware_returns SET status = ?, settled_on = ?,"
            " decision_reason = ? WHERE id = ?",
            (status, when.isoformat(), reason.strip(), row["id"]),
        )
    return get_return(store, int(row["id"]))


def reject_return(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    reason: str,
    on: str | date | None = None,
) -> dict[str, Any]:
    """Refuse a return (misuse, not our ware); the sale stands."""
    return _close_return(
        store,
        actor,
        ref,
        status="rejected",
        reason=require_text(reason, "rejection reason"),
        on=on,
    )


def withdraw_return(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    note: str = "",
    on: str | date | None = None,
) -> dict[str, Any]:
    return _close_return(store, actor, ref, status="withdrawn", reason=note, on=on)


def open_liability(
    store: Store, *, on: str | date | None = None
) -> list[dict[str, Any]]:
    """Open returns with the refund each would pay and its age."""
    when = parse_date(on, "report date") if on else date.today()
    rows = []
    for row in list_returns(store, status="open"):
        age = (when - parse_date(str(row["opened_on"]))).days
        rows.append(
            {
                **row,
                "days_open": age,
                "ageing": age > OPEN_AGEING_DAYS,
            }
        )
    return sorted(rows, key=lambda r: -int(r["days_open"]))


def returns_by_reason(store: Store) -> list[dict[str, Any]]:
    """Settled returns grouped by reason, with money paid back."""
    buckets: dict[str, dict[str, Any]] = {}
    for row in list_returns(store, status="settled"):
        bucket = buckets.setdefault(
            str(row["reason"]),
            {
                "reason": row["reason"],
                "returns": 0,
                "refund_cents": 0,
                "fee_cents": 0,
                "credit_cents": 0,
            },
        )
        bucket["returns"] += 1
        bucket["refund_cents"] += int(row["refund_cents"])
        bucket["fee_cents"] += int(row["fee_cents"])
        bucket["credit_cents"] += int(row["credit_cents"])
    return sorted(buckets.values(), key=lambda b: str(b["reason"]))


def warranty_outcomes(store: Store) -> list[dict[str, Any]]:
    """Settled warranty claims grouped by defect and outcome."""
    buckets: dict[tuple[str, str], dict[str, Any]] = {}
    for row in list_returns(store, status="settled", kind="warranty"):
        key = (str(row["reason"]), str(row["warranty_outcome"]))
        bucket = buckets.setdefault(
            key,
            {
                "reason": key[0],
                "outcome": key[1],
                "claims": 0,
                "refund_cents": 0,
                "repair_cost_cents": 0,
            },
        )
        bucket["claims"] += 1
        bucket["refund_cents"] += int(row["refund_cents"])
        bucket["repair_cost_cents"] += int(row["repair_cost_cents"])
    return sorted(buckets.values(), key=lambda b: (str(b["reason"]), str(b["outcome"])))


def returns_summary(store: Store, *, on: str | date | None = None) -> dict[str, Any]:
    rows = list_returns(store)
    by_status: dict[str, int] = {}
    by_kind: dict[str, int] = {}
    for row in rows:
        by_status[str(row["status"])] = by_status.get(str(row["status"]), 0) + 1
        by_kind[str(row["kind"])] = by_kind.get(str(row["kind"]), 0) + 1
    settled = [row for row in rows if row["status"] == "settled"]
    liability = open_liability(store, on=on)
    return {
        "returns": len(rows),
        "by_status": by_status,
        "by_kind": by_kind,
        "refunded_cents": sum(int(r["refund_cents"]) for r in settled),
        "restocking_fees_cents": sum(int(r["fee_cents"]) for r in settled),
        "exchange_credit_cents": sum(int(r["credit_cents"]) for r in settled),
        "exchange_charged_cents": sum(
            max(0, int(r["difference_cents"])) for r in settled
        ),
        "warranty_repair_cost_cents": sum(int(r["repair_cost_cents"]) for r in settled),
        "open_returns": len(liability),
        "open_liability_cents": sum(int(r["expected_refund_cents"]) for r in liability),
        "ageing_open": sum(1 for r in liability if r["ageing"]),
        "by_reason": returns_by_reason(store),
        "warranty_outcomes": warranty_outcomes(store),
    }
