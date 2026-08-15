"""Ware auctions: proxy bidding for finished pieces.

Studio sale nights and charity auctions move finished ware that a
shelf price cannot. The rules here are the ones a real auction
house runs, adapted to the studio's books:

- Only finished ware that is free to sell can be listed: not out on
  consignment, not reserved on layaway or a wholesale order, not
  part of a live ware set, not accepted into an exhibition, and
  not the subject of a live abandoned-ware case. One live auction
  per piece; the seller is the piece's maker.
- Bidding is proxy (maximum) bidding. A bidder states the most
  they will pay; the current price is the least amount that keeps
  the leader ahead -- the start price for a lone bidder, otherwise
  one increment over the runner-up's maximum, capped at the
  leader's maximum. Increments follow a published ladder by price
  band. The maker cannot bid on their own ware, and a leader
  raising their own maximum does not move the price against
  themselves. If the leader's maximum reaches the reserve, the
  price jumps straight to the reserve: the reserve is a real bid
  on the seller's behalf, not a secret to be nibbled at.
- A buy-now price, when set above the reserve, ends the auction
  immediately at that price. A bid placed on the closing day
  extends the close by one day (anti-sniping), at most three
  times, so a last-minute bid always leaves a day to answer.
- Closing after the end date: no bids, or a price under reserve,
  means unsold and the piece is free again. A sale invoices the
  winner exactly once for the hammer price; the piece only becomes
  sold -- at the hammer price, buyer recorded -- when that invoice
  is paid, and the studio's commission share and the maker's net
  are recorded at settlement. A winner who has not paid fourteen
  days after the close defaults: the auction can then make a
  second-chance offer to the runner-up at their own maximum,
  invoiced separately, or the piece simply goes free.
- An auction with no bids can be cancelled by the maker; once
  bidding starts it runs to its close.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from typing import Any

from . import billing, members, pieces
from .errors import (
    ConflictError,
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .store import Store, grouped_rows, lookup_code_or_id, rows_by_id
from .values import now_iso, parse_date, require_choice, require_code

STATUSES = (
    "live",
    "sold_pending",
    "second_chance_pending",
    "settled",
    "unsold",
    "defaulted",
    "cancelled",
)
LIVE_STATUSES = ("live", "sold_pending", "second_chance_pending")
MAX_DURATION_DAYS = 30
MAX_EXTENSIONS = 3
PAYMENT_DAYS = 14
MAX_COMMISSION_TENTHS = 500
# (price below this many cents, increment), highest band last.
INCREMENT_LADDER = ((1000, 100), (5000, 250), (20000, 500), (10**12, 1000))


def min_increment(price_cents: int) -> int:
    """The published increment ladder, by current price band."""
    for ceiling, increment in INCREMENT_LADDER:
        if price_cents < ceiling:
            return increment
    return INCREMENT_LADDER[-1][1]


def _event(
    store: Store, auction_id: int, kind: str, on: date, detail: str = ""
) -> None:
    store.conn.execute(
        "INSERT INTO auction_events (auction_id, kind, on_date, detail,"
        " created_at) VALUES (?, ?, ?, ?, ?)",
        (auction_id, kind, on.isoformat(), detail, now_iso()),
    )


def _bids(store: Store, auction_id: int) -> list[dict[str, Any]]:
    return store.all(
        "SELECT b.*, m.code AS bidder_code FROM auction_bids b"
        " JOIN members m ON m.id = b.bidder_id"
        " WHERE b.auction_id = ? ORDER BY b.id",
        (auction_id,),
    )


def _best_maxima(bids: list[dict[str, Any]]) -> list[tuple[int, int]]:
    """Each bidder's highest maximum, best first (earliest wins ties)."""
    best: dict[int, tuple[int, int]] = {}
    for bid in bids:
        bidder = int(bid["bidder_id"])
        maximum = int(bid["max_cents"])
        if bidder not in best or maximum > best[bidder][0]:
            best[bidder] = (maximum, int(bid["id"]))
    ranked = sorted(best.items(), key=lambda kv: (-kv[1][0], kv[1][1]))
    return [(bidder, maximum) for bidder, (maximum, _bid_id) in ranked]


def _price_and_leader(
    auction: dict[str, Any], bids: list[dict[str, Any]]
) -> tuple[int, int | None]:
    """Proxy price: least amount that keeps the leader ahead."""
    maxima = _best_maxima(bids)
    if not maxima:
        return 0, None
    leader, leader_max = maxima[0]
    if len(maxima) == 1:
        price = int(auction["start_cents"])
    else:
        runner_up = maxima[1][1]
        price = min(leader_max, runner_up + min_increment(runner_up))
    reserve = int(auction["reserve_cents"])
    if reserve and leader_max >= reserve:
        price = max(price, reserve)
    return min(price, leader_max), leader


def _decorate(
    row: dict[str, Any],
    piece: dict[str, Any],
    seller: dict[str, Any],
    bids: list[dict[str, Any]],
    member_rows: dict[int, dict[str, Any]],
    invoice: dict[str, Any] | None,
    second: dict[str, Any] | None,
    events: list[dict[str, Any]],
) -> dict[str, Any]:
    price, leader = _price_and_leader(row, bids)
    leader_code = member_rows[leader]["code"] if leader is not None else None
    return {
        **row,
        "piece_code": piece["code"],
        "piece_status": piece["status"],
        "seller_code": seller["code"],
        "bids": bids,
        "bid_count": len(bids),
        "current_price_cents": price,
        "leader_code": leader_code,
        "reserve_met": bool(price and price >= int(row["reserve_cents"])),
        "invoice_id": invoice["id"] if invoice else None,
        "invoice_state": billing.charge_state(invoice),
        "second_chance_invoice_id": second["id"] if second else None,
        "second_chance_state": billing.charge_state(second),
        "events": events,
    }


def _decorate_rows(store: Store, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not rows:
        return []
    ids = [int(row["id"]) for row in rows]
    piece_rows = rows_by_id(store, "pieces", [int(row["piece_id"]) for row in rows])
    bid_rows = grouped_rows(
        store, "auction_bids", "auction_id", ids, frozenset({"auction_id"})
    )
    member_rows = rows_by_id(
        store,
        "members",
        [int(row["seller_id"]) for row in rows]
        + [int(bid["bidder_id"]) for bids in bid_rows.values() for bid in bids],
    )
    bids_by_auction = {
        auction_id: [
            {**bid, "bidder_code": member_rows[int(bid["bidder_id"])]["code"]}
            for bid in bids
        ]
        for auction_id, bids in bid_rows.items()
    }
    events = grouped_rows(
        store, "auction_events", "auction_id", ids, frozenset({"auction_id"})
    )
    invoices = billing.charge_invoices(store, "auction", ids)
    second_chances = billing.charge_invoices(store, "auction_second_chance", ids)
    return [
        _decorate(
            row,
            piece_rows[int(row["piece_id"])],
            member_rows[int(row["seller_id"])],
            bids_by_auction[int(row["id"])],
            member_rows,
            invoices[int(row["id"])],
            second_chances[int(row["id"])],
            events[int(row["id"])],
        )
        for row in rows
    ]


def get_auction(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "auctions", ref)
    if row is None:
        raise NotFoundError(f"auction not found: {ref}")
    return _decorate_rows(store, [row])[0]


def _unavailable_reason(store: Store, piece_id: int) -> str:
    checks = (
        (
            "SELECT id FROM consignments WHERE piece_id = ?"
            " AND status = 'consigned'",
            "out on consignment",
        ),
        (
            "SELECT id FROM layaway_plans WHERE piece_id = ?" " AND status = 'active'",
            "reserved on a layaway plan",
        ),
        (
            "SELECT i.id FROM ware_set_items i"
            " JOIN ware_sets s ON s.id = i.set_id"
            " WHERE i.piece_id = ? AND i.status = 'in_set'"
            " AND s.status IN ('building', 'complete')",
            "part of a live ware set",
        ),
        (
            "SELECT i.id FROM wholesale_order_items i"
            " JOIN wholesale_orders o ON o.id = i.order_id"
            " WHERE i.piece_id = ? AND i.status IN ('selected', 'reserved')"
            " AND o.status IN ('draft', 'confirmed')",
            "reserved for a wholesale order",
        ),
        (
            "SELECT id FROM exhibition_entries WHERE piece_id = ?"
            " AND status IN ('accepted', 'checked_in')",
            "accepted into an exhibition",
        ),
        (
            "SELECT id FROM abandoned_cases WHERE piece_id = ?"
            " AND status IN ('open', 'claim_pending')",
            "subject of an abandoned-ware case",
        ),
    )
    for sql, reason in checks:
        if store.one(sql, (piece_id,)) is not None:
            return reason
    return ""


def create_auction(
    store: Store,
    actor: str,
    *,
    code: str,
    piece_ref: str | int,
    start_cents: int,
    reserve_cents: int = 0,
    buy_now_cents: int = 0,
    commission_tenths: int = 100,
    starts_on: str | date | None = None,
    ends_on: str | date | None = None,
) -> dict[str, Any]:
    code = require_code(code, "auction code")
    if start_cents <= 0:
        raise ValidationError("start price must be positive")
    if reserve_cents and reserve_cents < start_cents:
        raise ValidationError("reserve must be at least the start price")
    if buy_now_cents and buy_now_cents <= max(reserve_cents, start_cents):
        raise ValidationError("buy-now must exceed the reserve and start price")
    if not 0 <= commission_tenths <= MAX_COMMISSION_TENTHS:
        raise ValidationError("commission must be 0-50.0%")
    starts = parse_date(starts_on, "start date") if starts_on else date.today()
    ends = parse_date(ends_on, "end date") if ends_on else starts + timedelta(days=7)
    if ends < starts:
        raise ValidationError("auction cannot end before it starts")
    if (ends - starts).days > MAX_DURATION_DAYS:
        raise ValidationError(f"auctions run at most {MAX_DURATION_DAYS} days")
    try:
        with store.write(actor, "auction.create", "auction", detail={"code": code}):
            piece = pieces.get_piece(store, piece_ref)
            if piece["status"] != "finished":
                raise TransitionError(
                    f"piece {piece['code']} is {piece['status']};"
                    " only finished ware goes to auction"
                )
            live = store.one(
                "SELECT code FROM auctions WHERE piece_id = ?"
                " AND status IN ('live', 'sold_pending',"
                " 'second_chance_pending')",
                (piece["id"],),
            )
            if live is not None:
                raise ConflictError(
                    f"piece {piece['code']} is already in auction" f" {live['code']}"
                )
            reason = _unavailable_reason(store, int(piece["id"]))
            if reason:
                raise ConflictError(
                    f"piece {piece['code']} is {reason}; it cannot" " be auctioned"
                )
            cursor = store.conn.execute(
                "INSERT INTO auctions (code, piece_id, seller_id, status,"
                " start_cents, reserve_cents, buy_now_cents,"
                " commission_tenths, starts_on, ends_on, created_at)"
                " VALUES (?, ?, ?, 'live', ?, ?, ?, ?, ?, ?, ?)",
                (
                    code,
                    piece["id"],
                    piece["member_id"],
                    start_cents,
                    reserve_cents,
                    buy_now_cents,
                    commission_tenths,
                    starts.isoformat(),
                    ends.isoformat(),
                    now_iso(),
                ),
            )
            auction_id = int(cursor.lastrowid or 0)
            _event(store, auction_id, "listed", starts, f"piece {piece['code']}")
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"auction code already exists: {code}"
        ) from exc
    return get_auction(store, auction_id)


def list_auctions(
    store: Store, *, status: str = "", seller_ref: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, STATUSES, "auction status"))
    if seller_ref:
        clauses.append("seller_id = ?")
        params.append(members.get_member(store, seller_ref)["id"])
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM auctions{where} ORDER BY ends_on, code",  # noqa: S608
        tuple(params),
    )
    return _decorate_rows(store, rows)


def _invoice_winner(
    store: Store,
    actor: str,
    auction: dict[str, Any],
    *,
    winner_id: int,
    hammer_cents: int,
    source_type: str,
    on: date,
) -> None:
    invoice = billing.create_invoice(store, actor, member_ref=winner_id)
    billing.add_line(
        store,
        actor,
        invoice_id=int(invoice["id"]),
        description=(
            f"Auction {auction['code']} piece {auction['piece_code']}" " hammer price"
        ),
        amount_cents=hammer_cents,
        source_type=source_type,
        source_id=int(auction["id"]),
    )
    billing.issue_invoice(
        store, actor, int(invoice["id"]), issued_on=on, terms_days=PAYMENT_DAYS
    )


def _mark_sold_pending(
    store: Store,
    actor: str,
    auction: dict[str, Any],
    *,
    winner_id: int,
    hammer_cents: int,
    on: date,
    how: str,
) -> None:
    _invoice_winner(
        store,
        actor,
        auction,
        winner_id=winner_id,
        hammer_cents=hammer_cents,
        source_type="auction",
        on=on,
    )
    store.conn.execute(
        "UPDATE auctions SET status = 'sold_pending', winner_id = ?,"
        " hammer_cents = ?, closed_on = ? WHERE id = ?",
        (winner_id, hammer_cents, on.isoformat(), auction["id"]),
    )
    _event(store, int(auction["id"]), "sold_pending", on, how)


def place_bid(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    bidder_ref: str | int,
    max_cents: int,
    on: str | date | None = None,
) -> dict[str, Any]:
    """Place a proxy (maximum) bid; buy-now ends the auction at once."""
    if max_cents <= 0:
        raise ValidationError("bid must be positive")
    when = parse_date(on, "bid date") if on else date.today()
    with store.write(actor, "auction.bid", "auction"):
        auction = get_auction(store, ref)
        if auction["status"] != "live":
            raise TransitionError(
                f"auction {auction['code']} is {auction['status']};"
                " bidding is closed"
            )
        if when < parse_date(str(auction["starts_on"])):
            raise TransitionError(f"bidding opens {auction['starts_on']}")
        if when > parse_date(str(auction["ends_on"])):
            raise TransitionError(
                f"bidding closed {auction['ends_on']}; close the auction"
            )
        bidder = members.require_active(store, bidder_ref)
        if int(bidder["id"]) == int(auction["seller_id"]):
            raise ConflictError("the maker cannot bid on their own ware")
        price = int(auction["current_price_cents"])
        leader_code = auction["leader_code"]
        if not auction["bid_count"]:
            minimum = int(auction["start_cents"])
        elif leader_code == bidder["code"]:
            minimum = price + 1
        else:
            minimum = price + min_increment(price)
        if max_cents < minimum:
            raise ValidationError(
                f"bid must be at least {minimum} cents" f" (current price {price})"
            )
        store.conn.execute(
            "INSERT INTO auction_bids (auction_id, bidder_id, max_cents,"
            " bid_on, created_at) VALUES (?, ?, ?, ?, ?)",
            (auction["id"], bidder["id"], max_cents, when.isoformat(), now_iso()),
        )
        _event(
            store,
            int(auction["id"]),
            "bid",
            when,
            f"{bidder['code']} max {max_cents}c",
        )
        buy_now = int(auction["buy_now_cents"])
        if buy_now and max_cents >= buy_now:
            _mark_sold_pending(
                store,
                actor,
                auction,
                winner_id=int(bidder["id"]),
                hammer_cents=buy_now,
                on=when,
                how=f"buy-now by {bidder['code']}",
            )
            return get_auction(store, ref)
        # Anti-sniping: a bid on the closing day extends the close.
        if (
            when == parse_date(str(auction["ends_on"]))
            and int(auction["extensions"]) < MAX_EXTENSIONS
        ):
            new_end = when + timedelta(days=1)
            store.conn.execute(
                "UPDATE auctions SET ends_on = ?, extensions = extensions + 1"
                " WHERE id = ?",
                (new_end.isoformat(), auction["id"]),
            )
            _event(
                store,
                int(auction["id"]),
                "extended",
                when,
                f"closing-day bid; now ends {new_end.isoformat()}",
            )
    return get_auction(store, ref)


def close_auction(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    on: str | date | None = None,
) -> dict[str, Any]:
    when = parse_date(on, "close date") if on else date.today()
    with store.write(actor, "auction.close", "auction"):
        auction = get_auction(store, ref)
        if auction["status"] != "live":
            raise TransitionError(
                f"auction {auction['code']} is {auction['status']};"
                " it cannot be closed"
            )
        if when <= parse_date(str(auction["ends_on"])):
            raise TransitionError(
                f"auction {auction['code']} runs until"
                f" {auction['ends_on']}; it closes after that day"
            )
        price = int(auction["current_price_cents"])
        reserve = int(auction["reserve_cents"])
        if not auction["bid_count"] or price < reserve:
            store.conn.execute(
                "UPDATE auctions SET status = 'unsold', closed_on = ?" " WHERE id = ?",
                (when.isoformat(), auction["id"]),
            )
            reason = "no bids" if not auction["bid_count"] else "reserve not met"
            _event(store, int(auction["id"]), "unsold", when, reason)
            return get_auction(store, ref)
        maxima = _best_maxima(_bids(store, int(auction["id"])))
        _mark_sold_pending(
            store,
            actor,
            auction,
            winner_id=maxima[0][0],
            hammer_cents=price,
            on=when,
            how=f"hammer {price}c to {auction['leader_code']}",
        )
    return get_auction(store, ref)


def cancel_auction(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    on: str | date | None = None,
    reason: str = "",
) -> dict[str, Any]:
    when = parse_date(on, "cancel date") if on else date.today()
    with store.write(actor, "auction.cancel", "auction"):
        auction = get_auction(store, ref)
        if auction["status"] != "live":
            raise TransitionError(f"auction {auction['code']} is {auction['status']}")
        if auction["bid_count"]:
            raise TransitionError("bidding has started; the auction runs to its close")
        store.conn.execute(
            "UPDATE auctions SET status = 'cancelled', closed_on = ?" " WHERE id = ?",
            (when.isoformat(), auction["id"]),
        )
        _event(store, int(auction["id"]), "cancelled", when, reason.strip())
    return get_auction(store, ref)


def settle_auction(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    on: str | date | None = None,
) -> dict[str, Any]:
    """Paid hammer invoice: the piece is sold and proceeds split."""
    when = parse_date(on, "settlement date") if on else date.today()
    with store.write(actor, "auction.settle", "auction"):
        auction = get_auction(store, ref)
        if auction["status"] == "sold_pending":
            state, winner = auction["invoice_state"], auction["winner_id"]
        elif auction["status"] == "second_chance_pending":
            state = auction["second_chance_state"]
            winner = auction["second_chance_bidder_id"]
        else:
            raise TransitionError(
                f"auction {auction['code']} is {auction['status']};"
                " there is no sale to settle"
            )
        if state != "paid":
            raise TransitionError(
                f"the hammer invoice is {state}; settlement waits" " for payment"
            )
        hammer = int(auction["hammer_cents"])
        commission = hammer * int(auction["commission_tenths"]) // 1000
        winner_member = members.get_member(store, int(winner))
        piece = pieces.get_piece(store, int(auction["piece_id"]))
        if piece["status"] != "finished":
            raise ConflictError(
                f"piece {piece['code']} is {piece['status']}, not"
                " finished; it cannot be settled as sold"
            )
        store.conn.execute(
            "UPDATE pieces SET status = 'sold', sold_on = ?,"
            " sold_price_cents = ?, buyer = ? WHERE id = ?",
            (when.isoformat(), hammer, winner_member["code"], piece["id"]),
        )
        store.conn.execute(
            "INSERT INTO piece_events (piece_id, from_status, to_status,"
            " on_date, note, created_at) VALUES (?, 'finished', 'sold',"
            " ?, ?, ?)",
            (
                piece["id"],
                when.isoformat(),
                f"auction {auction['code']}",
                now_iso(),
            ),
        )
        store.conn.execute(
            "UPDATE auctions SET status = 'settled', winner_id = ?,"
            " commission_cents = ?, seller_net_cents = ?, settled_on = ?"
            " WHERE id = ?",
            (
                winner,
                commission,
                hammer - commission,
                when.isoformat(),
                auction["id"],
            ),
        )
        _event(
            store,
            int(auction["id"]),
            "settled",
            when,
            f"hammer {hammer}c, commission {commission}c",
        )
    return get_auction(store, ref)


def default_auction(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    on: str | date | None = None,
) -> dict[str, Any]:
    """An unpaid winner defaults after the payment window."""
    when = parse_date(on, "default date") if on else date.today()
    with store.write(actor, "auction.default", "auction"):
        auction = get_auction(store, ref)
        if auction["status"] not in ("sold_pending", "second_chance_pending"):
            raise TransitionError(
                f"auction {auction['code']} is {auction['status']};"
                " no winner can default"
            )
        state = (
            auction["invoice_state"]
            if auction["status"] == "sold_pending"
            else auction["second_chance_state"]
        )
        if state == "paid":
            raise TransitionError("the hammer invoice is paid; settle instead")
        closed = parse_date(str(auction["closed_on"]))
        if (when - closed).days < PAYMENT_DAYS:
            raise TransitionError(
                f"the winner has {PAYMENT_DAYS} days to pay; default"
                f" from {(closed + timedelta(days=PAYMENT_DAYS)).isoformat()}"
            )
        store.conn.execute(
            "UPDATE auctions SET status = 'defaulted', closed_on = ?" " WHERE id = ?",
            (when.isoformat(), auction["id"]),
        )
        _event(store, int(auction["id"]), "defaulted", when)
    return get_auction(store, ref)


def second_chance(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    on: str | date | None = None,
) -> dict[str, Any]:
    """Offer a defaulted lot to the runner-up at their own maximum."""
    when = parse_date(on, "offer date") if on else date.today()
    with store.write(actor, "auction.second_chance", "auction"):
        auction = get_auction(store, ref)
        if auction["status"] != "defaulted":
            raise TransitionError(
                f"auction {auction['code']} is {auction['status']};"
                " second chance follows a default"
            )
        if auction["second_chance_bidder_id"] is not None:
            raise TransitionError("a second-chance offer was already made")
        maxima = _best_maxima(_bids(store, int(auction["id"])))
        runner_up = [
            (bidder, maximum)
            for bidder, maximum in maxima
            if bidder != int(auction["winner_id"] or 0)
        ]
        if not runner_up:
            raise TransitionError("there is no runner-up to offer to")
        bidder, maximum = runner_up[0]
        reserve = int(auction["reserve_cents"])
        if maximum < reserve:
            raise TransitionError("the runner-up maximum is under the reserve")
        _invoice_winner(
            store,
            actor,
            auction,
            winner_id=bidder,
            hammer_cents=maximum,
            source_type="auction_second_chance",
            on=when,
        )
        store.conn.execute(
            "UPDATE auctions SET status = 'second_chance_pending',"
            " second_chance_bidder_id = ?, hammer_cents = ?,"
            " closed_on = ? WHERE id = ?",
            (bidder, maximum, when.isoformat(), auction["id"]),
        )
        _event(
            store,
            int(auction["id"]),
            "second_chance",
            when,
            f"offered at {maximum}c",
        )
    return get_auction(store, ref)


def auction_summary(store: Store, *, on: str | date | None = None) -> dict[str, Any]:
    when = parse_date(on, "report date") if on else date.today()
    auctions = list_auctions(store)
    by_status: dict[str, int] = {}
    for auction in auctions:
        by_status[str(auction["status"])] = by_status.get(str(auction["status"]), 0) + 1
    settled = [a for a in auctions if a["status"] == "settled"]
    closed = [a for a in auctions if a["status"] in ("settled", "unsold", "defaulted")]
    return {
        "on": when.isoformat(),
        "auctions": len(auctions),
        "by_status": by_status,
        "ending_soon": [
            str(a["code"])
            for a in auctions
            if a["status"] == "live"
            and parse_date(str(a["ends_on"])) <= when + timedelta(days=2)
        ],
        "hammer_total_cents": sum(int(a["hammer_cents"]) for a in settled),
        "commission_total_cents": sum(int(a["commission_cents"]) for a in settled),
        "sell_through_tenths": (len(settled) * 1000 // len(closed) if closed else 0),
    }
