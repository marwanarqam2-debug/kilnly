"""Kiln wash: shelf coating batches, applications and flaking.

Kiln wash is the sacrificial layer between ware and shelf: a
slurry of alumina, kaolin and silica that a runny glaze can fuse
to without welding the pot to the board. Mixed wrong it fails
both ways -- too much kaolin and it vitrifies into the shelf, too
little and it powders off into the ware as white specks. This
module tracks the batch recipe in exact tenths that must sum to
a hundred, the cone the recipe is rated for, and every shelf it
coats, because wash is only protection while it is still there:
each application carries the firings it has survived, and an
inspection that finds flaking retires that coat before the next
glaze load trusts it.

Rules with teeth: a high-fire recipe (cone 6 and up) needs at
least forty percent alumina or the kaolin fraction sinters; the
slurry gravity sits in a band, thinner than glaze, or it either
runs off the shelf edge or lays on in ridges that print through
foot rings; coats are two to four thin ones, never one thick
one, which cracks as it dries; and a freshly washed shelf must
dry a stated number of hours before it goes back in a kiln,
because steam under a wash coat spalls it off in sheets. A batch
older than six months is stale -- the kaolin has settled and
soured -- and contaminated batches (glaze dripped back into the
bucket) are refused outright.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from typing import Any

from . import members
from .errors import (
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .store import Store, lookup_code_or_id, update_row
from .values import (
    cone_rank,
    now_iso,
    parse_date,
    require_choice,
    require_code,
    require_range,
    require_text,
)

BATCH_STATUSES = ("active", "contaminated", "retired")
INSPECTION_RESULTS = ("sound", "thin", "flaking", "glaze_fused")
SG_MIN_HUNDREDTHS = 125
SG_MAX_HUNDREDTHS = 155
BATCH_STALE_DAYS = 180
MIN_DRY_HOURS = 12
HIGH_FIRE_RANK = cone_rank("6")
_BATCH_COLUMNS = frozenset({"status"})
_APPLICATION_COLUMNS = frozenset({"firings", "retired_on"})


def _application_aggregates(store: Store, ids: list[int]) -> dict[int, dict[str, Any]]:
    """Application counts for many batches in one GROUP BY query."""
    if not ids:
        return {}
    marks = ", ".join("?" for _ in ids)
    rows = store.all(
        "SELECT batch_id, COUNT(*) AS applications,"  # noqa: S608
        " COALESCE(SUM(CASE WHEN retired_on IS NULL THEN 1 ELSE 0 END), 0)"
        " AS live_coats, COALESCE(SUM(firings), 0) AS firings"
        f" FROM wash_applications WHERE batch_id IN ({marks})"
        " GROUP BY batch_id",
        tuple(ids),
    )
    return {int(row["batch_id"]): row for row in rows}


def _decorate(row: dict[str, Any], apps: dict[str, Any] | None) -> dict[str, Any]:
    return {
        **row,
        "applications": int((apps or {}).get("applications") or 0),
        "live_coats": int((apps or {}).get("live_coats") or 0),
        "coat_firings": int((apps or {}).get("firings") or 0),
    }


def get_batch(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "wash_batches", ref)
    if row is None:
        raise NotFoundError(f"kiln wash batch not found: {ref}")
    return _decorate(
        row, _application_aggregates(store, [int(row["id"])]).get(int(row["id"]))
    )


def list_batches(store: Store, *, status: str = "") -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, BATCH_STATUSES, "batch status"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM wash_batches{where} ORDER BY code",  # noqa: S608
        tuple(params),
    )
    aggregates = _application_aggregates(store, [int(row["id"]) for row in rows])
    return [_decorate(row, aggregates.get(int(row["id"]))) for row in rows]


def add_batch(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    alumina_tenths: int,
    kaolin_tenths: int,
    silica_tenths: int,
    cone: str,
    sg_hundredths: int,
    mixed_on: str | date,
) -> dict[str, Any]:
    """Mix a wash batch; the recipe must sum and suit its cone."""
    code = require_code(code, "batch code")
    name = require_text(name, "batch name")
    for value, field in (
        (alumina_tenths, "alumina tenths"),
        (kaolin_tenths, "kaolin tenths"),
        (silica_tenths, "silica tenths"),
    ):
        require_range(value, 0, 1000, field)
    total = alumina_tenths + kaolin_tenths + silica_tenths
    if total != 1000:
        raise ValidationError(
            f"recipe sums to {total / 10:.1f}%, not 100.0%;"
            " wash proportions are the whole recipe, there is no filler"
        )
    rank = cone_rank(cone)
    if rank >= HIGH_FIRE_RANK and alumina_tenths < 400:
        raise ValidationError(
            f"cone {cone} wash with {alumina_tenths / 10:.1f}% alumina"
            " will sinter into the shelf; high-fire wash needs at"
            " least 40.0% alumina"
        )
    if kaolin_tenths < 100:
        raise ValidationError(
            "under 10.0% kaolin the wash has no binder and powders"
            " off into the ware as white specks"
        )
    require_range(sg_hundredths, 100, 200, "specific gravity hundredths")
    if not SG_MIN_HUNDREDTHS <= sg_hundredths <= SG_MAX_HUNDREDTHS:
        raise ValidationError(
            f"wash gravity {sg_hundredths / 100:.2f} is outside the"
            f" {SG_MIN_HUNDREDTHS / 100:.2f}-{SG_MAX_HUNDREDTHS / 100:.2f}"
            " band; thin wash runs off the edge, thick wash ridges"
        )
    mixed = parse_date(mixed_on, "mixed on")
    try:
        with store.write(
            actor, "kilnwash.add_batch", "wash_batch", detail={"code": code}
        ):
            cursor = store.conn.execute(
                "INSERT INTO wash_batches (code, name, alumina_tenths,"
                " kaolin_tenths, silica_tenths, cone, cone_rank,"
                " sg_hundredths, status, mixed_on, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?)",
                (
                    code,
                    name,
                    alumina_tenths,
                    kaolin_tenths,
                    silica_tenths,
                    cone,
                    rank,
                    sg_hundredths,
                    mixed.isoformat(),
                    now_iso(),
                ),
            )
            batch_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"kiln wash batch code already exists: {code}"
        ) from exc
    return get_batch(store, batch_id)


def apply_wash(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    member_ref: str | int,
    shelf_code: str,
    coats: int,
    dry_hours: int,
    on: str | date,
    note: str = "",
) -> dict[str, Any]:
    """Coat one shelf; thin coats, real drying, fresh batch only."""
    shelf_code = require_code(shelf_code, "shelf code")
    require_range(coats, 1, 8, "wash coats")
    if coats == 1:
        raise ValidationError(
            "one thick coat cracks as it dries and spalls in the"
            " first firing; wash goes on in two to four thin coats"
        )
    if coats > 4:
        raise ValidationError(
            f"{coats} coats builds a crust that flakes into ware;"
            " two to four thin coats is the working range"
        )
    require_range(dry_hours, 1, 720, "dry hours")
    if dry_hours < MIN_DRY_HOURS:
        raise ValidationError(
            f"{dry_hours} h drying is not enough; steam under a wash"
            f" coat spalls it off, allow at least {MIN_DRY_HOURS} h"
        )
    applied_on = parse_date(on, "applied on")
    with store.write(actor, "kilnwash.apply", "wash_batch"):
        batch = get_batch(store, ref)
        if batch["status"] != "active":
            raise TransitionError(
                f"wash batch {batch['code']} is {batch['status']};"
                " only an active batch coats shelves"
            )
        age = (applied_on - parse_date(str(batch["mixed_on"]))).days
        if age < 0:
            raise ValidationError("wash cannot be applied before it was mixed")
        if age > BATCH_STALE_DAYS:
            raise TransitionError(
                f"batch {batch['code']} was mixed {age} days ago;"
                f" past {BATCH_STALE_DAYS} days the kaolin has settled"
                " and soured, mix fresh wash"
            )
        live = store.one(
            "SELECT id FROM wash_applications WHERE shelf_code = ?"
            " AND retired_on IS NULL",
            (shelf_code,),
        )
        if live is not None:
            raise ValidationError(
                f"shelf {shelf_code} already carries a live wash coat;"
                " inspect and retire it before recoating, or the layers"
                " build into a crust"
            )
        member = members.require_active(store, member_ref)
        cursor = store.conn.execute(
            "INSERT INTO wash_applications (batch_id, member_id, shelf_code,"
            " coats, dry_hours, firings, applied_on, ready_on, note,"
            " created_at) VALUES (?, ?, ?, ?, ?, 0, ?, ?, ?, ?)",
            (
                batch["id"],
                member["id"],
                shelf_code,
                coats,
                dry_hours,
                applied_on.isoformat(),
                (applied_on + timedelta(days=1)).isoformat()
                if dry_hours > 24
                else applied_on.isoformat(),
                note.strip(),
                now_iso(),
            ),
        )
        application_id = int(cursor.lastrowid or 0)
    row = store.one(
        "SELECT a.*, b.code AS batch_code FROM wash_applications a"  # noqa: S608
        " JOIN wash_batches b ON b.id = a.batch_id WHERE a.id = ?",
        (application_id,),
    )
    if row is None:  # pragma: no cover - row was just written
        raise NotFoundError("wash application vanished")
    return row


def list_applications(
    store: Store, ref: str | int, *, live_only: bool = False
) -> list[dict[str, Any]]:
    batch = get_batch(store, ref)
    clauses = ["a.batch_id = ?"]
    params: list[Any] = [batch["id"]]
    if live_only:
        clauses.append("a.retired_on IS NULL")
    return store.all(
        "SELECT a.*, b.code AS batch_code FROM wash_applications a"  # noqa: S608
        " JOIN wash_batches b ON b.id = a.batch_id"
        f" WHERE {' AND '.join(clauses)} ORDER BY a.applied_on, a.id",
        tuple(params),
    )


def _get_application(store: Store, shelf_code: str) -> dict[str, Any]:
    row = store.one(
        "SELECT a.*, b.code AS batch_code FROM wash_applications a"
        " JOIN wash_batches b ON b.id = a.batch_id"
        " WHERE a.shelf_code = ? AND a.retired_on IS NULL",
        (require_code(shelf_code, "shelf code"),),
    )
    if row is None:
        raise NotFoundError(f"no live wash coat on shelf: {shelf_code}")
    return row


def record_firing(
    store: Store, actor: str, shelf_code: str, *, cone: str, on: str | date
) -> dict[str, Any]:
    """Count a firing against a shelf's coat, cone-checked."""
    fired_on = parse_date(on, "fired on")
    rank = cone_rank(cone)
    with store.write(actor, "kilnwash.firing", "wash_application"):
        application = _get_application(store, shelf_code)
        batch = get_batch(store, int(application["batch_id"]))
        if rank > int(batch["cone_rank"]):
            raise ValidationError(
                f"shelf {shelf_code} is washed for cone {batch['cone']}"
                f" but fired to cone {cone}; the wash will sinter"
                " into the shelf at that heat"
            )
        if fired_on < parse_date(str(application["applied_on"])):
            raise ValidationError("a coat cannot be fired before it was applied")
        update_row(
            store,
            "wash_applications",
            int(application["id"]),
            {"firings": int(application["firings"]) + 1},
            _APPLICATION_COLUMNS,
        )
    return _get_application(store, shelf_code)


def inspect_coat(
    store: Store,
    actor: str,
    shelf_code: str,
    *,
    result: str,
    on: str | date,
    note: str = "",
) -> dict[str, Any]:
    """Inspect a live coat; flaking or fused glaze retires it."""
    result = require_choice(result, INSPECTION_RESULTS, "inspection result")
    inspected_on = parse_date(on, "inspected on")
    with store.write(actor, "kilnwash.inspect", "wash_application"):
        application = _get_application(store, shelf_code)
        store.conn.execute(
            "INSERT INTO wash_inspections (application_id, result,"
            " firings_at_inspection, inspected_on, note, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (
                application["id"],
                result,
                application["firings"],
                inspected_on.isoformat(),
                note.strip(),
                now_iso(),
            ),
        )
        if result in ("flaking", "glaze_fused"):
            update_row(
                store,
                "wash_applications",
                int(application["id"]),
                {"retired_on": inspected_on.isoformat()},
                _APPLICATION_COLUMNS,
            )
            return {**application, "result": result, "retired": True}
    return {**_get_application(store, shelf_code), "result": result, "retired": False}


def set_batch_status(
    store: Store, actor: str, ref: str | int, *, status: str
) -> dict[str, Any]:
    status = require_choice(status, BATCH_STATUSES, "batch status")
    with store.write(actor, "kilnwash.status", "wash_batch"):
        batch = get_batch(store, ref)
        if batch["status"] == "retired" and status != "retired":
            raise TransitionError(
                f"wash batch {batch['code']} is retired; retirement is final"
            )
        update_row(
            store, "wash_batches", int(batch["id"]), {"status": status}, _BATCH_COLUMNS
        )
    return get_batch(store, ref)


def kilnwash_attention(store: Store, *, on: str | date) -> list[dict[str, Any]]:
    today = parse_date(on, "attention on")
    attention = []
    for batch in list_batches(store):
        if batch["status"] == "retired":
            continue
        reasons = []
        if batch["status"] == "contaminated":
            reasons.append("contaminated")
        age = (today - parse_date(str(batch["mixed_on"]))).days
        if age > BATCH_STALE_DAYS:
            reasons.append("stale_batch")
        elif age > BATCH_STALE_DAYS - 30:
            reasons.append("nearly_stale")
        if int(batch["applications"]) == 0 and batch["status"] == "active":
            reasons.append("never_applied")
        if reasons:
            attention.append({**batch, "reasons": reasons})
    worn = store.all(
        "SELECT a.shelf_code, a.firings, b.code AS batch_code"
        " FROM wash_applications a JOIN wash_batches b ON b.id = a.batch_id"
        " WHERE a.retired_on IS NULL AND a.firings >= 10"
        " ORDER BY a.firings DESC, a.shelf_code"
    )
    for coat in worn:
        attention.append({**coat, "code": coat["shelf_code"], "reasons": ["coat_worn"]})
    return attention


def kilnwash_report(store: Store) -> dict[str, Any]:
    batches = [
        {
            "code": b["code"],
            "cone": b["cone"],
            "applications": b["applications"],
            "live_coats": b["live_coats"],
            "coat_firings": b["coat_firings"],
        }
        for b in list_batches(store)
    ]
    results = store.all(
        "SELECT result, COUNT(*) AS inspections FROM wash_inspections"
        " GROUP BY result ORDER BY inspections DESC, result"
    )
    shelves = store.all(
        "SELECT shelf_code, firings, applied_on FROM wash_applications"
        " WHERE retired_on IS NULL ORDER BY firings DESC, shelf_code"
    )
    warnings = [
        f"shelf {s['shelf_code']} coat has survived {s['firings']}"
        " firings; inspect it before the next glaze load trusts it"
        for s in shelves
        if int(s["firings"]) >= 10
    ]
    return {
        "batches": batches,
        "inspections": results,
        "live_shelves": shelves,
        "warnings": warnings,
    }


def kilnwash_summary(store: Store, *, on: str | date) -> dict[str, Any]:
    batches = list_batches(store)
    return {
        "batches": len(batches),
        "active": sum(1 for b in batches if b["status"] == "active"),
        "applications": sum(int(b["applications"]) for b in batches),
        "live_coats": sum(int(b["live_coats"]) for b in batches),
        "attention": [str(b["code"]) for b in kilnwash_attention(store, on=on)],
    }
