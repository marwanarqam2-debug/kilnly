"""Photography and catalogue listings for finished ware.

A finished pot on a shelf sells to whoever walks past; a finished
pot with honest photographs sells to everyone else. This module
keeps the shoot, the photographs and the listings together, with
the gates a real shop applies before a listing goes live:

- Photo shoots are planned, done or cancelled, with a photographer
  from the membership. Photographs belong to a piece (and usually
  a shoot), carry a shot type -- front, detail, base, scale,
  interior, lifestyle -- a filename that cannot be reused, pixel
  dimensions and alt text. Resolution is judged: a long edge of
  2000px prints, 1200px serves the web, below that the shot is
  too small to sell from. Only glaze-fired or finished ware is
  photographed for the catalogue; greenware colour is a promise.
- A listing is one piece on one channel (studio shop, online,
  gallery, market) with title, description and price. Publishing
  is gated: the piece must be finished and priced, the title and
  description written, and the photo checklist complete -- usable
  front, detail and scale shots, the front one carrying alt text
  and at least web resolution. One live listing per piece per
  channel; the same pot may sit in the shop window and online,
  but not twice in the same window.
- Price changes on a published listing are recorded as events, so
  a customer who saw yesterday's price can be answered honestly.
  When a piece sells or breaks, any listing still published is
  stale: the stale report finds them before a customer does, and
  marking a listing sold requires the piece to actually be sold.
- Completeness asks, for every finished piece, what stands
  between it and a published listing; the summary counts the
  catalogue by channel and status.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Any

from . import members, pieces
from .errors import (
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
    parse_money,
    require_choice,
    require_code,
    require_range,
    require_text,
)

SHOOT_STATUSES = ("planned", "done", "cancelled")
SHOT_TYPES = ("front", "detail", "base", "scale", "interior", "lifestyle")
PHOTO_STATUSES = ("usable", "rejected")
CHANNELS = ("studio_shop", "online", "gallery", "market")
LISTING_STATUSES = ("draft", "published", "paused", "sold", "withdrawn")
REQUIRED_SHOTS = ("front", "detail", "scale")
PHOTOGRAPHABLE = ("glaze_fired", "finished")
PRINT_MIN_PX = 2000
WEB_MIN_PX = 1200


def resolution_verdict(width_px: int, height_px: int) -> str:
    long_edge = max(width_px, height_px)
    if long_edge >= PRINT_MIN_PX:
        return "print_ready"
    if long_edge >= WEB_MIN_PX:
        return "web_ready"
    return "too_small"


# -- shoots ---------------------------------------------------------


def _decorate_shoot(store: Store, row: dict[str, Any]) -> dict[str, Any]:
    photographer = None
    if row["photographer_id"] is not None:
        photographer = members.get_member(store, int(row["photographer_id"]))["code"]
    count = store.one(
        "SELECT COUNT(*) AS n FROM catalogue_photos WHERE shoot_id = ?",
        (row["id"],),
    )
    return {
        **row,
        "photographer_code": photographer,
        "photo_count": int(count["n"]) if count else 0,
    }


def get_shoot(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "catalogue_shoots", ref)
    if row is None:
        raise NotFoundError(f"photo shoot not found: {ref}")
    return _decorate_shoot(store, row)


def add_shoot(
    store: Store,
    actor: str,
    *,
    code: str,
    on: str | date | None = None,
    photographer_ref: str | int = "",
    location: str = "",
) -> dict[str, Any]:
    code = require_code(code, "shoot code")
    when = parse_date(on, "shoot date") if on else date.today()
    try:
        with store.write(
            actor, "catalogue.shoot_add", "catalogue_shoot", detail={"code": code}
        ):
            photographer_id = None
            if photographer_ref != "":
                photographer_id = int(members.get_member(store, photographer_ref)["id"])
            cursor = store.conn.execute(
                "INSERT INTO catalogue_shoots (code, shoot_on,"
                " photographer_id, location, status, created_at)"
                " VALUES (?, ?, ?, ?, 'planned', ?)",
                (code, when.isoformat(), photographer_id, location.strip(), now_iso()),
            )
            shoot_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(exc, f"shoot code already exists: {code}") from exc
    return get_shoot(store, shoot_id)


def _shoot_transition(
    store: Store, actor: str, ref: str | int, target: str
) -> dict[str, Any]:
    with store.write(actor, f"catalogue.shoot_{target}", "catalogue_shoot"):
        shoot = get_shoot(store, ref)
        if shoot["status"] != "planned":
            raise TransitionError(
                f"shoot {shoot['code']} is {shoot['status']}, not planned"
            )
        store.conn.execute(
            "UPDATE catalogue_shoots SET status = ? WHERE id = ?",
            (target, shoot["id"]),
        )
    return get_shoot(store, ref)


def complete_shoot(store: Store, actor: str, ref: str | int) -> dict[str, Any]:
    return _shoot_transition(store, actor, ref, "done")


def cancel_shoot(store: Store, actor: str, ref: str | int) -> dict[str, Any]:
    return _shoot_transition(store, actor, ref, "cancelled")


# -- photos ---------------------------------------------------------


def _decorate_photo(
    row: dict[str, Any], piece_code: Any, shoot_code: Any
) -> dict[str, Any]:
    return {
        **row,
        "piece_code": piece_code,
        "shoot_code": shoot_code,
        "resolution": resolution_verdict(int(row["width_px"]), int(row["height_px"])),
    }


def _decorate_photos(store: Store, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Decorate many photos with two batch lookups, not one per photo."""
    piece_rows = rows_by_id(store, "pieces", [int(row["piece_id"]) for row in rows])
    shoot_rows = rows_by_id(
        store,
        "catalogue_shoots",
        [int(row["shoot_id"]) for row in rows if row["shoot_id"] is not None],
    )
    return [
        _decorate_photo(
            row,
            piece_rows[int(row["piece_id"])]["code"],
            shoot_rows[int(row["shoot_id"])]["code"]
            if row["shoot_id"] is not None
            else None,
        )
        for row in rows
    ]


def get_photo(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "catalogue_photos", ref)
    if row is None:
        raise NotFoundError(f"photo not found: {ref}")
    return _decorate_photos(store, [row])[0]


def add_photo(
    store: Store,
    actor: str,
    *,
    code: str,
    piece_ref: str | int,
    shot_type: str,
    filename: str,
    width_px: int,
    height_px: int,
    shoot_ref: str | int = "",
    alt_text: str = "",
    colour_checked: bool = False,
) -> dict[str, Any]:
    code = require_code(code, "photo code")
    shot_type = require_choice(shot_type, SHOT_TYPES, "shot type")
    filename = require_text(filename, "filename")
    width_px = require_range(int(width_px), 1, 100000, "width px")
    height_px = require_range(int(height_px), 1, 100000, "height px")
    try:
        with store.write(
            actor, "catalogue.photo_add", "catalogue_photo", detail={"code": code}
        ):
            piece = pieces.get_piece(store, piece_ref)
            if piece["status"] not in PHOTOGRAPHABLE:
                raise TransitionError(
                    f"piece {piece['code']} is {piece['status']};"
                    " catalogue photos wait for glaze-fired ware"
                )
            shoot_id = None
            if shoot_ref != "":
                shoot = get_shoot(store, shoot_ref)
                if shoot["status"] == "cancelled":
                    raise TransitionError(f"shoot {shoot['code']} was cancelled")
                shoot_id = int(shoot["id"])
            cursor = store.conn.execute(
                "INSERT INTO catalogue_photos (code, piece_id, shoot_id,"
                " shot_type, filename, width_px, height_px, alt_text,"
                " colour_checked, status, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'usable', ?)",
                (
                    code,
                    piece["id"],
                    shoot_id,
                    shot_type,
                    filename,
                    width_px,
                    height_px,
                    alt_text.strip(),
                    int(colour_checked),
                    now_iso(),
                ),
            )
            photo_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"photo code or filename already exists: {code} / {filename}"
        ) from exc
    return get_photo(store, photo_id)


def reject_photo(store: Store, actor: str, ref: str | int) -> dict[str, Any]:
    with store.write(actor, "catalogue.photo_reject", "catalogue_photo"):
        photo = get_photo(store, ref)
        if photo["status"] != "usable":
            raise TransitionError(f"photo {photo['code']} is already rejected")
        store.conn.execute(
            "UPDATE catalogue_photos SET status = 'rejected' WHERE id = ?",
            (photo["id"],),
        )
    return get_photo(store, ref)


def list_photos(
    store: Store, *, piece_ref: str = "", shot_type: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if piece_ref:
        clauses.append("piece_id = ?")
        params.append(pieces.get_piece(store, piece_ref)["id"])
    if shot_type:
        clauses.append("shot_type = ?")
        params.append(require_choice(shot_type, SHOT_TYPES, "shot type"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM catalogue_photos{where} ORDER BY code",  # noqa: S608
        tuple(params),
    )
    return _decorate_photos(store, rows)


def photo_checklist(store: Store, piece_ref: str | int) -> dict[str, Any]:
    piece = pieces.get_piece(store, piece_ref)
    photos = [
        p
        for p in list_photos(store, piece_ref=str(piece["code"]))
        if p["status"] == "usable"
    ]
    by_type: dict[str, list[dict[str, Any]]] = {}
    for photo in photos:
        by_type.setdefault(str(photo["shot_type"]), []).append(photo)
    missing = [shot for shot in REQUIRED_SHOTS if shot not in by_type]
    problems: list[str] = []
    for shot in missing:
        problems.append(f"missing {shot} shot")
    fronts = by_type.get("front", [])
    if fronts:
        if not any(str(p["alt_text"]).strip() for p in fronts):
            problems.append("front shot has no alt text")
        if all(p["resolution"] == "too_small" for p in fronts):
            problems.append("front shot is below web resolution")
    return {
        "piece_code": piece["code"],
        "piece_status": piece["status"],
        "shots": {k: len(v) for k, v in sorted(by_type.items())},
        "missing": missing,
        "problems": problems,
        "complete": not problems,
    }


# -- listings -------------------------------------------------------


def _decorate_listing(
    row: dict[str, Any],
    piece: dict[str, Any],
    events: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        **row,
        "piece_code": piece["code"],
        "piece_status": piece["status"],
        "events": events,
        "stale": row["status"] == "published"
        and piece["status"] in ("sold", "broken", "reclaimed"),
    }


def _decorate_listings(
    store: Store, rows: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Decorate many listings with two batch lookups, not one per listing."""
    piece_rows = rows_by_id(store, "pieces", [int(row["piece_id"]) for row in rows])
    events = grouped_rows(
        store,
        "catalogue_listing_events",
        "listing_id",
        [int(row["id"]) for row in rows],
        frozenset({"listing_id"}),
    )
    return [
        _decorate_listing(row, piece_rows[int(row["piece_id"])], events[int(row["id"])])
        for row in rows
    ]


def get_listing(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "catalogue_listings", ref)
    if row is None:
        raise NotFoundError(f"listing not found: {ref}")
    return _decorate_listings(store, [row])[0]


def _listing_event(store: Store, listing_id: int, event: str, detail: str) -> None:
    store.conn.execute(
        "INSERT INTO catalogue_listing_events (listing_id, event, detail,"
        " created_at) VALUES (?, ?, ?, ?)",
        (listing_id, event, detail, now_iso()),
    )


def add_listing(
    store: Store,
    actor: str,
    *,
    code: str,
    piece_ref: str | int,
    channel: str,
    title: str = "",
    description: str = "",
    price: str | int = "",
) -> dict[str, Any]:
    code = require_code(code, "listing code")
    channel = require_choice(channel, CHANNELS, "channel")
    try:
        with store.write(
            actor, "catalogue.listing_add", "catalogue_listing", detail={"code": code}
        ):
            piece = pieces.get_piece(store, piece_ref)
            price_cents = (
                parse_money(price, "price")
                if price != ""
                else int(piece["price_cents"])
            )
            if price_cents < 0:
                raise ValidationError("price must not be negative")
            cursor = store.conn.execute(
                "INSERT INTO catalogue_listings (code, piece_id, channel,"
                " title, description, price_cents, status, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, 'draft', ?)",
                (
                    code,
                    piece["id"],
                    channel,
                    title.strip(),
                    description.strip(),
                    price_cents,
                    now_iso(),
                ),
            )
            listing_id = int(cursor.lastrowid or 0)
            _listing_event(store, listing_id, "created", channel)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"listing code already exists: {code}"
        ) from exc
    return get_listing(store, listing_id)


def list_listings(
    store: Store, *, status: str = "", channel: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, LISTING_STATUSES, "listing status"))
    if channel:
        clauses.append("channel = ?")
        params.append(require_choice(channel, CHANNELS, "channel"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM catalogue_listings{where} ORDER BY code",  # noqa: S608
        tuple(params),
    )
    return _decorate_listings(store, rows)


def publish_listing(store: Store, actor: str, ref: str | int) -> dict[str, Any]:
    with store.write(actor, "catalogue.listing_publish", "catalogue_listing"):
        listing = get_listing(store, ref)
        if listing["status"] not in ("draft", "paused"):
            raise TransitionError(
                f"listing {listing['code']} is {listing['status']};"
                " only a draft or paused listing publishes"
            )
        piece = pieces.get_piece(store, int(listing["piece_id"]))
        if piece["status"] != "finished":
            raise TransitionError(
                f"piece {piece['code']} is {piece['status']};"
                " only finished ware is listed for sale"
            )
        if int(listing["price_cents"]) <= 0:
            raise ValidationError("a published listing needs a price")
        if not str(listing["title"]).strip():
            raise ValidationError("a published listing needs a title")
        if not str(listing["description"]).strip():
            raise ValidationError("a published listing needs a description")
        checklist = photo_checklist(store, str(piece["code"]))
        if not checklist["complete"]:
            raise TransitionError(
                "photo checklist incomplete: " + "; ".join(checklist["problems"])
            )
        clash = store.one(
            "SELECT code FROM catalogue_listings WHERE piece_id = ?"
            " AND channel = ? AND status = 'published' AND id != ?",
            (piece["id"], listing["channel"], listing["id"]),
        )
        if clash is not None:
            raise ConflictError(
                f"piece {piece['code']} is already published on"
                f" {listing['channel']} as {clash['code']}"
            )
        store.conn.execute(
            "UPDATE catalogue_listings SET status = 'published' WHERE id = ?",
            (listing["id"],),
        )
        _listing_event(store, int(listing["id"]), "published", str(listing["channel"]))
    return get_listing(store, ref)


def _listing_transition(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    action: str,
    allowed: tuple[str, ...],
    target: str,
) -> dict[str, Any]:
    with store.write(actor, f"catalogue.listing_{action}", "catalogue_listing"):
        listing = get_listing(store, ref)
        if listing["status"] not in allowed:
            raise TransitionError(
                f"listing {listing['code']} is {listing['status']};"
                f" cannot {action} it now"
            )
        if target == "sold" and listing["piece_status"] != "sold":
            raise TransitionError(
                f"piece {listing['piece_code']} is"
                f" {listing['piece_status']}, not sold;"
                " a listing follows the piece"
            )
        store.conn.execute(
            "UPDATE catalogue_listings SET status = ? WHERE id = ?",
            (target, listing["id"]),
        )
        _listing_event(store, int(listing["id"]), target, "")
    return get_listing(store, ref)


def pause_listing(store: Store, actor: str, ref: str | int) -> dict[str, Any]:
    return _listing_transition(
        store,
        actor,
        ref,
        action="pause",
        allowed=("published",),
        target="paused",
    )


def withdraw_listing(store: Store, actor: str, ref: str | int) -> dict[str, Any]:
    return _listing_transition(
        store,
        actor,
        ref,
        action="withdraw",
        allowed=("draft", "published", "paused"),
        target="withdrawn",
    )


def mark_listing_sold(store: Store, actor: str, ref: str | int) -> dict[str, Any]:
    return _listing_transition(
        store,
        actor,
        ref,
        action="mark sold",
        allowed=("published", "paused"),
        target="sold",
    )


def change_price(
    store: Store, actor: str, ref: str | int, *, price: str | int
) -> dict[str, Any]:
    price_cents = parse_money(price, "price")
    if price_cents <= 0:
        raise ValidationError("price must be positive")
    with store.write(actor, "catalogue.listing_price", "catalogue_listing"):
        listing = get_listing(store, ref)
        if listing["status"] in ("sold", "withdrawn"):
            raise TransitionError(
                f"listing {listing['code']} is {listing['status']};"
                " its price is history"
            )
        store.conn.execute(
            "UPDATE catalogue_listings SET price_cents = ? WHERE id = ?",
            (price_cents, listing["id"]),
        )
        _listing_event(
            store,
            int(listing["id"]),
            "price",
            f"{listing['price_cents']} -> {price_cents}",
        )
    return get_listing(store, ref)


def stale_listings(store: Store) -> list[dict[str, Any]]:
    return [row for row in list_listings(store, status="published") if row["stale"]]


def completeness_report(store: Store) -> dict[str, Any]:
    finished = pieces.list_pieces(store, status="finished")
    rows = []
    for piece in finished:
        checklist = photo_checklist(store, str(piece["code"]))
        published = [
            row
            for row in list_listings(store, status="published")
            if int(row["piece_id"]) == int(piece["id"])
        ]
        rows.append(
            {
                "piece_code": piece["code"],
                "photo_complete": checklist["complete"],
                "problems": checklist["problems"],
                "published_channels": [str(r["channel"]) for r in published],
                "priced": int(piece["price_cents"]) > 0,
            }
        )
    return {
        "finished_pieces": len(rows),
        "photo_complete": sum(1 for r in rows if r["photo_complete"]),
        "published_somewhere": sum(1 for r in rows if r["published_channels"]),
        "rows": rows,
    }


def catalogue_summary(store: Store) -> dict[str, Any]:
    listings = list_listings(store)
    by_status: dict[str, int] = {}
    by_channel: dict[str, int] = {}
    for listing in listings:
        by_status[str(listing["status"])] = by_status.get(str(listing["status"]), 0) + 1
        if listing["status"] == "published":
            by_channel[str(listing["channel"])] = (
                by_channel.get(str(listing["channel"]), 0) + 1
            )
    photos = list_photos(store)
    return {
        "listings": len(listings),
        "by_status": by_status,
        "published_by_channel": by_channel,
        "photos": len(photos),
        "print_ready_photos": sum(
            1 for p in photos if p["resolution"] == "print_ready"
        ),
        "stale_listings": len(stale_listings(store)),
        "published_value_cents": sum(
            int(row["price_cents"]) for row in listings if row["status"] == "published"
        ),
    }
