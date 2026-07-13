"""Kiln furniture: shelves, posts, stilts, cookies and saggars.

Furniture is the refractory hardware ware stands on inside the kiln.
It wears in ways that ruin ware: a shelf warps and rocks, glaze
drips fuse the next load to the board, kiln wash burns off coat by
coat until a runny glaze welds a mug down permanently. This module
tracks each piece of furniture by code, its material and cone
rating, its condition, and how many firings it has done since its
last wash — and refuses assignments that would put ware at risk:
cracked furniture never goes in, warped boards and glaze-dripped
or wash-overdue furniture stay out of glaze firings (they may still
serve a bisque, where nothing melts), furniture rated below the
schedule cone stays out entirely, and a board wider than the kiln's
shelf or a post taller than a shelf layer does not fit no matter
how much the operator wants it to.

Assignment binds furniture to one shelf of one planned or ready
load. Completing that load's firing counts the firing against
every assigned item's wash interval and returns it to the rack;
a failed or aborted firing leaves the furniture assigned, because
the load goes back to ready and the stack is still standing.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Any

from . import kilns, loads, schedules
from .errors import (
    CompatibilityError,
    KilnlyError,
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .store import Store, lookup_code_or_id, rows_by_id
from .values import (
    cone_rank,
    now_iso,
    parse_date,
    require_choice,
    require_code,
)

KINDS = ("shelf", "post", "stilt", "cookie", "saggar", "setter")
MATERIALS = ("cordierite", "silicon_carbide", "alumina", "mullite")
CONDITIONS = ("good", "warped", "cracked", "glaze_drip")
STATUSES = ("active", "maintenance", "retired")
# Schedule kinds where glaze melts: furniture faults become ware faults.
MELTING_KINDS = ("glaze", "crystalline", "luster")
# Kinds that are flat boards and must declare a diameter.
BOARDS = ("shelf", "cookie", "setter")


def _live_uses(store: Store, ids: list[int]) -> dict[int, dict[str, Any]]:
    """The unreturned use of many furniture pieces in one query."""
    if not ids:
        return {}
    marks = ", ".join("?" for _ in ids)
    rows = store.all(
        "SELECT u.*, l.code AS load_code FROM furniture_uses u"  # noqa: S608
        " JOIN loads l ON l.id = u.load_id"
        f" WHERE u.furniture_id IN ({marks}) AND u.returned_on IS NULL",
        tuple(ids),
    )
    return {int(row["furniture_id"]): row for row in rows}


def _decorate(
    row: dict[str, Any],
    kiln_code: Any,
    live: dict[str, Any] | None,
) -> dict[str, Any]:
    return {
        **row,
        "kiln_code": kiln_code,
        "wash_due": int(row["firings_since_wash"]) >= int(row["wash_interval_firings"]),
        "assigned_load_code": live["load_code"] if live else None,
        "assigned_shelf_no": live["shelf_no"] if live else None,
    }


def add_furniture(
    store: Store,
    actor: str,
    *,
    code: str,
    kind: str = "shelf",
    material: str = "cordierite",
    kiln_ref: str | int | None = None,
    diameter_mm: int = 0,
    height_mm: int = 15,
    max_cone: str = "10",
    wash_interval_firings: int = 10,
    cost_cents: int = 0,
    purchased_on: str | date | None = None,
) -> dict[str, Any]:
    code = require_code(code, "furniture code")
    kind = require_choice(kind, KINDS, "furniture kind")
    material = require_choice(material, MATERIALS, "furniture material")
    rank = cone_rank(max_cone)
    if kind in BOARDS and diameter_mm <= 0:
        raise ValidationError(f"a {kind} needs its diameter in mm")
    if diameter_mm < 0:
        raise ValidationError("diameter must not be negative")
    if height_mm <= 0:
        raise ValidationError("height/thickness must be positive")
    if wash_interval_firings <= 0:
        raise ValidationError("wash interval must be at least one firing")
    if cost_cents < 0:
        raise ValidationError("cost must not be negative")
    purchased = (
        parse_date(purchased_on, "purchased date").isoformat() if purchased_on else None
    )
    try:
        with store.write(actor, "furniture.add", "furniture", detail={"code": code}):
            kiln_id = None
            if kiln_ref is not None and str(kiln_ref) != "":
                kiln_id = int(kilns.get_kiln(store, kiln_ref)["id"])
            cursor = store.conn.execute(
                "INSERT INTO furniture (code, kind, material, kiln_id,"
                " diameter_mm, height_mm, max_cone, max_cone_rank,"
                " wash_interval_firings, cost_cents, purchased_on,"
                " created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    code,
                    kind,
                    material,
                    kiln_id,
                    diameter_mm,
                    height_mm,
                    max_cone.strip(),
                    rank,
                    wash_interval_firings,
                    cost_cents,
                    purchased,
                    now_iso(),
                ),
            )
            furniture_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"furniture code already exists: {code}"
        ) from exc
    return get_furniture(store, furniture_id)


def get_furniture(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "furniture", ref)
    if row is None:
        raise NotFoundError(f"furniture not found: {ref}")
    kiln_code = None
    if row["kiln_id"] is not None:
        kiln_code = kilns.get_kiln(store, int(row["kiln_id"]))["code"]
    live = _live_uses(store, [int(row["id"])]).get(int(row["id"]))
    return _decorate(row, kiln_code, live)


def list_furniture(
    store: Store,
    *,
    kind: str = "",
    status: str = "",
    condition: str = "",
    kiln_ref: str = "",
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if kind:
        clauses.append("kind = ?")
        params.append(require_choice(kind, KINDS, "furniture kind"))
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, STATUSES, "furniture status"))
    if condition:
        clauses.append("condition = ?")
        params.append(require_choice(condition, CONDITIONS, "furniture condition"))
    if kiln_ref:
        clauses.append("kiln_id = ?")
        params.append(kilns.get_kiln(store, kiln_ref)["id"])
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM furniture{where} ORDER BY kind, code",  # noqa: S608
        tuple(params),
    )
    kiln_rows = rows_by_id(
        store,
        "kilns",
        [int(row["kiln_id"]) for row in rows if row["kiln_id"] is not None],
    )
    live = _live_uses(store, [int(row["id"]) for row in rows])
    return [
        _decorate(
            row,
            (
                kiln_rows[int(row["kiln_id"])]["code"]
                if row["kiln_id"] is not None
                else None
            ),
            live.get(int(row["id"])),
        )
        for row in rows
    ]


def wash_furniture(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    on: str | date | None = None,
) -> dict[str, Any]:
    """Apply a fresh kiln-wash coat and reset the firing counter.

    Washing clears glaze drips (they are ground off first) and
    returns wash-maintenance furniture to service; it does not
    un-warp or un-crack anything, and furniture standing in a load
    cannot be washed until it comes back to the rack.
    """
    when = parse_date(on, "wash date") if on else date.today()
    with store.write(actor, "furniture.wash", "furniture"):
        item = get_furniture(store, ref)
        if item["status"] == "retired":
            raise TransitionError(f"furniture {item['code']} is retired")
        if item["assigned_load_code"]:
            raise TransitionError(
                f"furniture {item['code']} is assigned to load"
                f" {item['assigned_load_code']}; return it before washing"
            )
        condition = "good" if item["condition"] == "glaze_drip" else item["condition"]
        status = item["status"]
        if status == "maintenance" and condition == "good":
            status = "active"
        store.conn.execute(
            "UPDATE furniture SET wash_coats = wash_coats + 1,"
            " firings_since_wash = 0, last_washed_on = ?, condition = ?,"
            " status = ? WHERE id = ?",
            (when.isoformat(), condition, status, item["id"]),
        )
    return get_furniture(store, item["id"])


def set_condition(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    condition: str,
    note: str = "",
) -> dict[str, Any]:
    """Record damage or wear found on inspection.

    A crack takes the item out of service immediately; glaze drips
    and warping are recorded but leave the assignment rules to
    decide which firings it may still serve.
    """
    condition = require_choice(condition, CONDITIONS, "furniture condition")
    with store.write(
        actor, "furniture.condition", "furniture", detail={"note": note.strip()}
    ):
        item = get_furniture(store, ref)
        if item["status"] == "retired":
            raise TransitionError(f"furniture {item['code']} is retired")
        status = "maintenance" if condition == "cracked" else item["status"]
        store.conn.execute(
            "UPDATE furniture SET condition = ?, status = ? WHERE id = ?",
            (condition, status, item["id"]),
        )
    return get_furniture(store, item["id"])


def retire_furniture(store: Store, actor: str, ref: str | int) -> dict[str, Any]:
    with store.write(actor, "furniture.retire", "furniture"):
        item = get_furniture(store, ref)
        if item["status"] == "retired":
            raise TransitionError(f"furniture {item['code']} is already retired")
        if item["assigned_load_code"]:
            raise TransitionError(
                f"furniture {item['code']} is assigned to load"
                f" {item['assigned_load_code']}; return it before retiring"
            )
        store.conn.execute(
            "UPDATE furniture SET status = 'retired' WHERE id = ?",
            (item["id"],),
        )
    return get_furniture(store, item["id"])


def assign_furniture(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    load_ref: str | int,
    shelf_no: int = 1,
    on: str | date | None = None,
    note: str = "",
) -> dict[str, Any]:
    """Assign furniture to one shelf of a planned or ready load."""
    when = parse_date(on, "assigned date") if on else date.today()
    try:
        with store.write(actor, "furniture.assign", "furniture"):
            item = get_furniture(store, ref)
            load = loads.get_load(store, load_ref)
            if load["status"] not in ("planned", "ready"):
                raise TransitionError(
                    f"load {load['code']} is {load['status']}; furniture"
                    " is assigned while a load is planned or ready"
                )
            if item["status"] != "active":
                raise TransitionError(
                    f"furniture {item['code']} is {item['status']}, not active"
                )
            if item["assigned_load_code"]:
                raise TransitionError(
                    f"furniture {item['code']} is already assigned to load"
                    f" {item['assigned_load_code']}"
                )
            kiln = kilns.get_kiln(store, int(load["kiln_id"]))
            schedule = schedules.get_schedule(store, int(load["schedule_id"]))
            if not 1 <= shelf_no <= int(kiln["shelf_count"]):
                raise ValidationError(
                    f"shelf must be 1-{kiln['shelf_count']} for kiln" f" {kiln['code']}"
                )
            if item["kiln_id"] is not None and int(item["kiln_id"]) != int(kiln["id"]):
                raise CompatibilityError(
                    f"furniture {item['code']} belongs to kiln"
                    f" {item['kiln_code']}, not {kiln['code']}"
                )
            if int(item["max_cone_rank"]) < int(schedule["target_cone_rank"]):
                raise CompatibilityError(
                    f"furniture {item['code']} is rated to cone"
                    f" {item['max_cone']} but schedule {schedule['code']}"
                    f" targets cone {schedule['target_cone']}"
                )
            if item["kind"] in BOARDS and int(item["diameter_mm"]) > int(
                kiln["shelf_diameter_mm"]
            ):
                raise CompatibilityError(
                    f"{item['code']} is {item['diameter_mm']}mm across;"
                    f" kiln {kiln['code']}'s shelf is"
                    f" {kiln['shelf_diameter_mm']}mm"
                )
            if item["kind"] == "post" and int(item["height_mm"]) > (
                loads.layer_height_mm(kiln)
            ):
                raise CompatibilityError(
                    f"post {item['code']} is {item['height_mm']}mm tall;"
                    f" one shelf layer in {kiln['code']} clears"
                    f" {loads.layer_height_mm(kiln)}mm"
                )
            melting = schedule["kind"] in MELTING_KINDS
            if item["condition"] == "cracked":
                raise CompatibilityError(
                    f"furniture {item['code']} is cracked and never goes" " in a kiln"
                )
            if melting and item["condition"] == "warped":
                raise CompatibilityError(
                    f"warped {item['code']} rocks ware in a"
                    f" {schedule['kind']} firing; keep it for bisque"
                )
            if melting and item["condition"] == "glaze_drip":
                raise CompatibilityError(
                    f"{item['code']} has glaze drips; grind and wash it"
                    " before a glaze firing or ware will fuse to it"
                )
            if melting and item["wash_due"]:
                raise CompatibilityError(
                    f"{item['code']} has done"
                    f" {item['firings_since_wash']} firings since its last"
                    f" wash (interval {item['wash_interval_firings']});"
                    " rewash before a glaze firing"
                )
            cursor = store.conn.execute(
                "INSERT INTO furniture_uses (furniture_id, load_id,"
                " shelf_no, assigned_on, note, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (
                    item["id"],
                    load["id"],
                    shelf_no,
                    when.isoformat(),
                    note.strip(),
                    now_iso(),
                ),
            )
            use_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"furniture {ref} is already assigned to a load"
        ) from exc
    row = store.one("SELECT * FROM furniture_uses WHERE id = ?", (use_id,))
    if row is None:  # pragma: no cover - the row was just inserted
        raise KilnlyError("furniture assignment vanished after insert")
    return {
        **row,
        "furniture_code": item["code"],
        "load_code": load["code"],
    }


def return_furniture(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    on: str | date | None = None,
) -> dict[str, Any]:
    """Take furniture back to the rack (not mid-firing)."""
    when = parse_date(on, "returned date") if on else date.today()
    with store.write(actor, "furniture.return", "furniture"):
        item = get_furniture(store, ref)
        live = store.one(
            "SELECT u.*, l.code AS load_code, l.status AS load_status"
            " FROM furniture_uses u JOIN loads l ON l.id = u.load_id"
            " WHERE u.furniture_id = ? AND u.returned_on IS NULL",
            (item["id"],),
        )
        if live is None:
            raise TransitionError(
                f"furniture {item['code']} is not assigned to any load"
            )
        if live["load_status"] == "firing":
            raise TransitionError(
                f"load {live['load_code']} is firing; furniture comes"
                " out when the kiln opens"
            )
        if when < parse_date(str(live["assigned_on"])):
            raise ValidationError("return date is before the assignment date")
        store.conn.execute(
            "UPDATE furniture_uses SET returned_on = ? WHERE id = ?",
            (when.isoformat(), live["id"]),
        )
        use_id = int(live["id"])
    row = store.one("SELECT * FROM furniture_uses WHERE id = ?", (use_id,))
    if row is None:  # pragma: no cover - the row was just updated
        raise KilnlyError("furniture assignment vanished after return")
    return {**row, "furniture_code": item["code"], "load_code": live["load_code"]}


def record_load_fired(
    store: Store, load_id: int, *, on: str | date | None = None
) -> int:
    """Count a completed firing against assigned furniture and rack it.

    Called by the firing completion path inside its transaction, so
    ware advancement, wash counters and returns commit together.
    Returns how many items were counted.
    """
    when = parse_date(on, "fired date") if on else date.today()
    uses = store.all(
        "SELECT * FROM furniture_uses WHERE load_id = ?" " AND returned_on IS NULL",
        (load_id,),
    )
    for use in uses:
        store.conn.execute(
            "UPDATE furniture SET firings_since_wash ="
            " firings_since_wash + 1 WHERE id = ?",
            (use["furniture_id"],),
        )
        store.conn.execute(
            "UPDATE furniture_uses SET returned_on = ? WHERE id = ?",
            (when.isoformat(), use["id"]),
        )
    return len(uses)


def load_furniture(store: Store, load_ref: str | int) -> list[dict[str, Any]]:
    load = loads.get_load(store, load_ref)
    rows = store.all(
        "SELECT u.*, f.code AS furniture_code, f.kind, f.condition,"
        " f.height_mm, f.diameter_mm, f.firings_since_wash,"
        " f.wash_interval_firings FROM furniture_uses u"
        " JOIN furniture f ON f.id = u.furniture_id"
        " WHERE u.load_id = ? AND u.returned_on IS NULL"
        " ORDER BY u.shelf_no, f.kind, f.code",
        (load["id"],),
    )
    return [{**row, "load_code": load["code"]} for row in rows]


def stack_report(store: Store, load_ref: str | int) -> dict[str, Any]:
    """Estimated stack height of a load against the chamber height.

    Each shelf layer contributes its tallest post, its board
    thickness and its tallest piece. The estimate is deliberately
    conservative — a stack that only fits on paper does not fit
    with ware on it — and warns about shelves carrying ware with
    no board assigned and upper shelves with no posts under them.
    """
    load = loads.get_load(store, load_ref)
    kiln = kilns.get_kiln(store, int(load["kiln_id"]))
    assigned = load_furniture(store, load["id"])
    layers: list[dict[str, Any]] = []
    warnings: list[str] = []
    total = 0
    for shelf_no in range(1, int(kiln["shelf_count"]) + 1):
        items = [i for i in load["items"] if int(i["shelf_no"]) == shelf_no]
        gear = [g for g in assigned if int(g["shelf_no"]) == shelf_no]
        boards = [g for g in gear if g["kind"] in BOARDS]
        posts = [g for g in gear if g["kind"] == "post"]
        board_mm = max((int(g["height_mm"]) for g in boards), default=0)
        post_mm = max((int(g["height_mm"]) for g in posts), default=0)
        piece_mm = max((int(i["height_mm"]) for i in items), default=0)
        layer_mm = board_mm + post_mm + piece_mm
        total += layer_mm
        if items and not boards:
            warnings.append(f"shelf {shelf_no} carries ware but no board")
        if shelf_no > 1 and boards and not posts:
            warnings.append(f"shelf {shelf_no} board has no posts under it")
        for gear_item in gear:
            if int(gear_item["firings_since_wash"]) >= int(
                gear_item["wash_interval_firings"]
            ):
                warnings.append(f"{gear_item['furniture_code']} is due a rewash")
        layers.append(
            {
                "shelf_no": shelf_no,
                "pieces": len(items),
                "board_mm": board_mm,
                "post_mm": post_mm,
                "tallest_piece_mm": piece_mm,
                "layer_mm": layer_mm,
                "furniture": [g["furniture_code"] for g in gear],
            }
        )
    chamber = int(kiln["chamber_height_mm"])
    return {
        "load_code": load["code"],
        "kiln_code": kiln["code"],
        "chamber_height_mm": chamber,
        "stack_height_mm": total,
        "clearance_mm": chamber - total,
        "fits": total <= chamber,
        "layers": layers,
        "warnings": warnings,
    }


def wash_due_report(store: Store) -> list[dict[str, Any]]:
    """Active furniture due (or overdue) a kiln-wash coat."""
    rows = [
        item
        for item in list_furniture(store, status="active")
        if item["wash_due"] or item["condition"] == "glaze_drip"
    ]
    rows.sort(
        key=lambda item: (
            int(item["firings_since_wash"]) - int(item["wash_interval_firings"])
        ),
        reverse=True,
    )
    return rows


def furniture_summary(store: Store) -> dict[str, Any]:
    items = list_furniture(store)
    by_kind: dict[str, int] = {}
    by_condition: dict[str, int] = {}
    by_status: dict[str, int] = {}
    for item in items:
        by_kind[str(item["kind"])] = by_kind.get(str(item["kind"]), 0) + 1
        by_condition[str(item["condition"])] = (
            by_condition.get(str(item["condition"]), 0) + 1
        )
        by_status[str(item["status"])] = by_status.get(str(item["status"]), 0) + 1
    live = [i for i in items if i["status"] != "retired"]
    return {
        "items": len(items),
        "by_kind": by_kind,
        "by_condition": by_condition,
        "by_status": by_status,
        "assigned": sum(1 for i in items if i["assigned_load_code"]),
        "wash_due": len(wash_due_report(store)),
        "replacement_value_cents": sum(int(i["cost_cents"]) for i in live),
    }
