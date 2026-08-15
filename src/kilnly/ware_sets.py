"""Matched ware sets: dinner services, tea sets, place settings.

A set is not a pile of pots with a shared label. It is a promise
about composition — six dinner plates, six side plates, six bowls,
all the same clay under the same glaze — and the studio's rules
follow from that promise:

- A set declares its target composition by form. Pieces join only
  if they are finished, belong to the set's maker, match a form the
  set still needs, and match the clay and glaze of the ware already
  in the set (unless the set was declared mixed from the start).
  One warped plate in a different glaze is how a dinner service
  becomes a seconds-bin assortment.
- A piece in a live set cannot be sold or consigned on its own;
  the set sells whole or is broken up first, with a note. Selling
  the one perfect plate out of a service strands the other
  seventeen pieces.
- The set price is the sum of its pieces less a bundle discount
  (capped, so a typo cannot give a service away). Selling allocates
  that price back across the pieces in exact cents by largest
  remainder and records a real retail sale per piece, so maker
  payouts, refunds and sales reports all see ordinary sales.
- A broken or rejected piece can be replaced by a matching finished
  piece in one operation, keeping the set complete; completeness
  is always derived from the targets, never asserted.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Any

from . import grading, members, pieces, sales, wholesale
from .errors import (
    CompatibilityError,
    ConflictError,
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .store import Store, grouped_rows, lookup_code_or_id, rows_by_id
from .values import (
    now_iso,
    parse_date,
    parse_tenths,
    require_choice,
    require_code,
    require_range,
    require_text,
)

STATUSES = ("building", "complete", "sold", "broken_up")
LIVE_STATUSES = ("building", "complete")
MAX_BUNDLE_DISCOUNT_TENTHS = 300  # 30.0%


def parse_target(spec: str) -> tuple[str, int]:
    """Parse 'plate:6' into (form, quantity)."""
    parts = str(spec).split(":")
    if len(parts) != 2:
        raise ValidationError(f"target must look like form:quantity: {spec!r}")
    form = require_choice(parts[0].strip(), pieces.FORMS, "piece form")
    try:
        quantity = int(parts[1])
    except ValueError:
        raise ValidationError(
            f"target quantity must be a whole number: {spec!r}"
        ) from None
    if not 1 <= quantity <= 100:
        raise ValidationError("target quantity must be between 1 and 100")
    return form, quantity


def _decorate_set(
    row: dict[str, Any],
    member_code: Any,
    targets: list[dict[str, Any]],
    items: list[dict[str, Any]],
) -> dict[str, Any]:
    have: dict[str, int] = {}
    for item in items:
        if item["status"] == "in_set":
            have[str(item["form"])] = have.get(str(item["form"]), 0) + 1
    composition = [
        {
            "form": target["form"],
            "target": int(target["quantity"]),
            "have": have.get(str(target["form"]), 0),
            "missing": max(
                0, int(target["quantity"]) - have.get(str(target["form"]), 0)
            ),
        }
        for target in targets
    ]
    pieces_value = sum(
        int(item["price_cents"]) for item in items if item["status"] == "in_set"
    )
    discount = pieces_value * int(row["bundle_discount_tenths"]) // 1000
    return {
        **row,
        "member_code": member_code,
        "targets": targets,
        "items": items,
        "composition": composition,
        "piece_count": sum(1 for i in items if i["status"] == "in_set"),
        "target_count": sum(int(t["quantity"]) for t in targets),
        "complete": all(entry["missing"] == 0 for entry in composition)
        and bool(composition),
        "pieces_value_cents": pieces_value,
        "bundle_discount_cents": discount,
        "set_price_cents": pieces_value - discount,
    }


def _decorate_sets(store: Store, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    ids = [int(row["id"]) for row in rows]
    member_rows = rows_by_id(store, "members", [int(r["member_id"]) for r in rows])
    targets = grouped_rows(
        store, "ware_set_targets", "set_id", ids, frozenset({"set_id"})
    )
    raw_items = grouped_rows(
        store, "ware_set_items", "set_id", ids, frozenset({"set_id"})
    )
    live_items = {
        set_id: [item for item in items if item["status"] != "removed"]
        for set_id, items in raw_items.items()
    }
    piece_rows = rows_by_id(
        store,
        "pieces",
        [int(item["piece_id"]) for items in live_items.values() for item in items],
    )
    clay_rows = rows_by_id(
        store, "clays", [int(piece["clay_id"]) for piece in piece_rows.values()]
    )
    glaze_rows = rows_by_id(
        store,
        "glazes",
        [
            int(piece["glaze_id"])
            for piece in piece_rows.values()
            if piece["glaze_id"] is not None
        ],
    )

    def decorate_item(item: dict[str, Any]) -> dict[str, Any]:
        piece = piece_rows[int(item["piece_id"])]
        return {
            **item,
            "piece_code": piece["code"],
            "form": piece["form"],
            "piece_status": piece["status"],
            "clay_code": clay_rows[int(piece["clay_id"])]["code"],
            "glaze_code": (
                glaze_rows[int(piece["glaze_id"])]["code"]
                if piece["glaze_id"] is not None
                else None
            ),
            "price_cents": piece["price_cents"],
        }

    return [
        _decorate_set(
            row,
            member_rows[int(row["member_id"])]["code"],
            targets[int(row["id"])],
            [decorate_item(item) for item in live_items[int(row["id"])]],
        )
        for row in rows
    ]


def get_set(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "ware_sets", ref)
    if row is None:
        raise NotFoundError(f"ware set not found: {ref}")
    return _decorate_sets(store, [row])[0]


def list_sets(
    store: Store, *, status: str = "", member_ref: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, STATUSES, "set status"))
    if member_ref:
        clauses.append("member_id = ?")
        params.append(int(members.get_member(store, member_ref)["id"]))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM ware_sets{where} ORDER BY id",  # noqa: S608
        tuple(params),
    )
    return _decorate_sets(store, rows)


def create_set(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    member_ref: str | int,
    targets: list[tuple[str, int]] | list[str],
    bundle_discount: float = 0.0,
    allow_mixed: bool = False,
    on: str | date | None = None,
    notes: str = "",
) -> dict[str, Any]:
    code = require_code(code, "set code")
    name = require_text(name, "set name")
    discount_tenths = parse_tenths(bundle_discount, "bundle discount")
    require_range(discount_tenths, 0, MAX_BUNDLE_DISCOUNT_TENTHS, "bundle discount")
    parsed: dict[str, int] = {}
    for target in targets:
        form, quantity = parse_target(target) if isinstance(target, str) else target
        form = require_choice(form, pieces.FORMS, "piece form")
        if form in parsed:
            raise ValidationError(f"duplicate target form: {form}")
        if not 1 <= quantity <= 100:
            raise ValidationError("target quantity must be between 1 and 100")
        parsed[form] = quantity
    if not parsed:
        raise ValidationError("a set needs at least one target form")
    if sum(parsed.values()) < 2:
        raise ValidationError("a set of one piece is just a piece")
    when = parse_date(on, "created date") if on else date.today()
    try:
        with store.write(actor, "set.create", "ware_set", detail={"code": code}):
            member = members.require_active(store, member_ref)
            cursor = store.conn.execute(
                "INSERT INTO ware_sets (code, name, member_id, status,"
                " bundle_discount_tenths, allow_mixed, created_on, notes,"
                " created_at) VALUES (?, ?, ?, 'building', ?, ?, ?, ?, ?)",
                (
                    code,
                    name,
                    member["id"],
                    discount_tenths,
                    int(allow_mixed),
                    when.isoformat(),
                    notes.strip(),
                    now_iso(),
                ),
            )
            set_id = int(cursor.lastrowid or 0)
            for form, quantity in parsed.items():
                store.conn.execute(
                    "INSERT INTO ware_set_targets (set_id, form, quantity)"
                    " VALUES (?, ?, ?)",
                    (set_id, form, quantity),
                )
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(exc, f"set code already exists: {code}") from exc
    return get_set(store, set_id)


def _live_set_for_piece(store: Store, piece_id: int) -> dict[str, Any] | None:
    row = store.one(
        "SELECT s.id FROM ware_set_items i JOIN ware_sets s ON s.id = i.set_id"
        " WHERE i.piece_id = ? AND i.status = 'in_set'"
        " AND s.status IN ('building', 'complete')",
        (piece_id,),
    )
    return get_set(store, int(row["id"])) if row else None


def _refresh_status(store: Store, set_id: int) -> dict[str, Any]:
    row = get_set(store, set_id)
    if row["status"] in LIVE_STATUSES:
        target = "complete" if row["complete"] else "building"
        if target != row["status"]:
            store.conn.execute(
                "UPDATE ware_sets SET status = ? WHERE id = ?", (target, set_id)
            )
            row = get_set(store, set_id)
    return row


def _check_piece_joins(
    store: Store, ware_set: dict[str, Any], piece: dict[str, Any]
) -> None:
    if piece["status"] != "finished":
        raise TransitionError(
            f"piece {piece['code']} is {piece['status']}; only finished"
            " ware joins a set"
        )
    if int(piece["member_id"]) != int(ware_set["member_id"]):
        raise CompatibilityError(
            f"piece {piece['code']} belongs to {piece['member_code']};"
            f" set {ware_set['code']} is {ware_set['member_code']}'s ware"
        )
    composition = {entry["form"]: entry for entry in ware_set["composition"]}
    entry = composition.get(str(piece["form"]))
    if entry is None:
        raise CompatibilityError(
            f"set {ware_set['code']} has no {piece['form']} in its" " composition"
        )
    if entry["missing"] <= 0:
        raise ConflictError(
            f"set {ware_set['code']} already has its {entry['target']}"
            f" {piece['form']}(s)"
        )
    live = _live_set_for_piece(store, int(piece["id"]))
    if live is not None:
        raise ConflictError(
            f"piece {piece['code']} is already in live set {live['code']}"
        )
    consigned = store.one(
        "SELECT id FROM consignments WHERE piece_id = ?" " AND status = 'consigned'",
        (piece["id"],),
    )
    if consigned is not None:
        raise ConflictError(
            f"piece {piece['code']} is out on consignment; it cannot"
            " join a set on the studio shelf"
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
    reserved = wholesale.live_reservation_for_piece(store, int(piece["id"]))
    if reserved is not None:
        raise ConflictError(
            f"piece {piece['code']} is reserved for wholesale order"
            f" {reserved['order_code']}; it cannot join a set"
        )
    latest = grading.latest_for_piece(store, int(piece["id"]))
    if latest is not None and latest["grade"] == "reject":
        raise CompatibilityError(
            f"piece {piece['code']} graded reject; a set is not a way"
            " to hide a reject among firsts"
        )
    if not ware_set["allow_mixed"]:
        for item in ware_set["items"]:
            if item["status"] != "in_set":
                continue
            if item["clay_code"] != piece["clay_code"] or (
                item["glaze_code"] or None
            ) != (piece["glaze_code"] or None):
                raise CompatibilityError(
                    f"piece {piece['code']} is {piece['clay_code']}/"
                    f"{piece['glaze_code'] or 'unglazed'} but set"
                    f" {ware_set['code']} is {item['clay_code']}/"
                    f"{item['glaze_code'] or 'unglazed'}; matched sets"
                    " match, or declare the set mixed"
                )
            break


def add_piece(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    piece_ref: str | int,
    on: str | date | None = None,
) -> dict[str, Any]:
    when = parse_date(on, "added date") if on else date.today()
    with store.write(actor, "set.add_piece", "ware_set"):
        ware_set = get_set(store, ref)
        if ware_set["status"] not in LIVE_STATUSES:
            raise TransitionError(
                f"set {ware_set['code']} is {ware_set['status']}; its"
                " composition is closed"
            )
        piece = pieces.get_piece(store, piece_ref)
        _check_piece_joins(store, ware_set, piece)
        store.conn.execute(
            "INSERT INTO ware_set_items (set_id, piece_id, status, added_on,"
            " created_at) VALUES (?, ?, 'in_set', ?, ?)"
            " ON CONFLICT (set_id, piece_id) DO UPDATE SET"
            " status = 'in_set', added_on = excluded.added_on,"
            " allocated_price_cents = NULL",
            (ware_set["id"], piece["id"], when.isoformat(), now_iso()),
        )
        result = _refresh_status(store, int(ware_set["id"]))
    return result


def remove_piece(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    piece_ref: str | int,
    note: str = "",
    on: str | date | None = None,
) -> dict[str, Any]:
    when = parse_date(on, "removed date") if on else date.today()
    with store.write(actor, "set.remove_piece", "ware_set"):
        ware_set = get_set(store, ref)
        if ware_set["status"] not in LIVE_STATUSES:
            raise TransitionError(
                f"set {ware_set['code']} is {ware_set['status']}; pieces"
                " no longer come out of it"
            )
        piece = pieces.get_piece(store, piece_ref)
        item = store.one(
            "SELECT * FROM ware_set_items WHERE set_id = ? AND piece_id = ?"
            " AND status = 'in_set'",
            (ware_set["id"], piece["id"]),
        )
        if item is None:
            raise NotFoundError(
                f"piece {piece['code']} is not in set {ware_set['code']}"
            )
        store.conn.execute(
            "UPDATE ware_set_items SET status = 'removed', removed_on = ?,"
            " remove_note = ? WHERE id = ?",
            (when.isoformat(), note.strip(), item["id"]),
        )
        result = _refresh_status(store, int(ware_set["id"]))
    return result


def replace_piece(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    piece_ref: str | int,
    replacement_ref: str | int,
    note: str = "",
    on: str | date | None = None,
) -> dict[str, Any]:
    """Swap a piece for a matching one, keeping the set's shape."""
    when = parse_date(on, "replaced date") if on else date.today()
    with store.write(actor, "set.replace_piece", "ware_set"):
        ware_set = get_set(store, ref)
        if ware_set["status"] not in LIVE_STATUSES:
            raise TransitionError(
                f"set {ware_set['code']} is {ware_set['status']}; it"
                " cannot be re-composed"
            )
        old = pieces.get_piece(store, piece_ref)
        new = pieces.get_piece(store, replacement_ref)
        if old["form"] != new["form"]:
            raise CompatibilityError(
                f"replacement {new['code']} is a {new['form']}; the set"
                f" needs a {old['form']} in that place"
            )
        remove_piece(
            store,
            actor,
            int(ware_set["id"]),
            piece_ref=int(old["id"]),
            note=note or "replaced",
            on=when,
        )
        result = add_piece(
            store, actor, int(ware_set["id"]), piece_ref=int(new["id"]), on=when
        )
    return result


def break_up(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    note: str,
    on: str | date | None = None,
) -> dict[str, Any]:
    """Dissolve a live set; its pieces return to individual sale."""
    if not note.strip():
        raise ValidationError("breaking up a set needs a note")
    when = parse_date(on, "broken-up date") if on else date.today()
    with store.write(actor, "set.break_up", "ware_set"):
        ware_set = get_set(store, ref)
        if ware_set["status"] not in LIVE_STATUSES:
            raise TransitionError(
                f"set {ware_set['code']} is {ware_set['status']}; only a"
                " live set breaks up"
            )
        store.conn.execute(
            "UPDATE ware_set_items SET status = 'removed', removed_on = ?,"
            " remove_note = ? WHERE set_id = ? AND status = 'in_set'",
            (when.isoformat(), note.strip(), ware_set["id"]),
        )
        store.conn.execute(
            "UPDATE ware_sets SET status = 'broken_up', closed_on = ?,"
            " notes = ? WHERE id = ?",
            (when.isoformat(), note.strip(), ware_set["id"]),
        )
    return get_set(store, int(ware_set["id"]))


def sell_set(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    buyer: str,
    method: str = "card",
    on: str | date | None = None,
) -> dict[str, Any]:
    """Sell a complete set whole, allocating its price over the pieces."""
    buyer = require_text(buyer, "buyer")
    when = parse_date(on, "sale date") if on else date.today()
    with store.write(actor, "set.sell", "ware_set"):
        ware_set = get_set(store, ref)
        if ware_set["status"] != "complete":
            missing = ", ".join(
                f"{entry['missing']} {entry['form']}"
                for entry in ware_set["composition"]
                if entry["missing"]
            )
            raise TransitionError(
                f"set {ware_set['code']} is {ware_set['status']}"
                + (f", still missing {missing}" if missing else "")
                + "; only a complete set sells whole"
            )
        items = [i for i in ware_set["items"] if i["status"] == "in_set"]
        set_price = int(ware_set["set_price_cents"])
        if set_price < len(items):
            raise ValidationError(
                "set price is too low to allocate across its pieces;"
                " price the ware first"
            )
        total_value = int(ware_set["pieces_value_cents"])
        shares: list[tuple[int, int, dict[str, Any]]] = []
        allocated = 0
        for item in items:
            exact = (
                set_price * int(item["price_cents"]) / total_value
                if total_value
                else set_price / len(items)
            )
            base = max(1, int(exact))
            shares.append((base, round((exact - int(exact)) * 1000000), item))
            allocated += base
        # Reconcile to the exact set price, largest remainders first.
        order = sorted(range(len(shares)), key=lambda i: -shares[i][1])
        amounts = [share[0] for share in shares]
        diff = set_price - allocated
        index = 0
        while diff != 0:
            target = order[index % len(order)]
            if diff > 0:
                amounts[target] += 1
                diff -= 1
            elif amounts[target] > 1:
                amounts[target] -= 1
                diff += 1
            index += 1
            if index > 10000:  # pragma: no cover - arithmetic guard
                raise ValidationError("could not allocate the set price")
        sale_ids: list[int] = []
        for amount, (_base, _frac, item) in zip(amounts, shares, strict=True):
            sale = sales.record_sale(
                store,
                actor,
                piece_ref=str(item["piece_code"]),
                buyer=buyer,
                price_cents=amount,
                method=method,
                on=when,
                via_set=True,
            )
            sale_ids.append(int(sale["id"]))
            store.conn.execute(
                "UPDATE ware_set_items SET status = 'sold',"
                " allocated_price_cents = ? WHERE id = ?",
                (amount, item["id"]),
            )
        store.conn.execute(
            "UPDATE ware_sets SET status = 'sold', sold_on = ?, buyer = ?,"
            " sold_price_cents = ? WHERE id = ?",
            (when.isoformat(), buyer, set_price, ware_set["id"]),
        )
    result = get_set(store, int(ware_set["id"]))
    result["sale_ids"] = sale_ids
    return result


def sets_summary(store: Store) -> dict[str, Any]:
    rows = list_sets(store)
    by_status: dict[str, int] = {}
    for row in rows:
        by_status[str(row["status"])] = by_status.get(str(row["status"]), 0) + 1
    live = [row for row in rows if row["status"] in LIVE_STATUSES]
    return {
        "sets": len(rows),
        "by_status": by_status,
        "live_value_cents": sum(int(row["set_price_cents"]) for row in live),
        "pieces_in_sets": sum(int(row["piece_count"]) for row in live),
        "sold_value_cents": sum(int(row["sold_price_cents"] or 0) for row in rows),
        "incomplete": [
            {
                "code": row["code"],
                "missing": [entry for entry in row["composition"] if entry["missing"]],
            }
            for row in live
            if not row["complete"]
        ],
    }
