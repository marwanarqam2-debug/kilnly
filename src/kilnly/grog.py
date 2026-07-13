"""Grog: crushed fired clay, graded by mesh and issued to bodies.

Grog is clay that has already been fired and then crushed back
down to grit. Mixed into a fresh body it does the quiet work:
it opens the clay so thick walls dry without cracking, cuts
shrinkage because it has already done its own shrinking, adds
strength and tooth, and in coarse grades gives sculpture and
raku ware the thermal-shock resistance to survive sudden heat.
A studio makes its own from bisque scrap, wasters and broken
glaze ware, or buys it graded by the bag; either way it is only
useful once it is sorted, because a body recipe that asks for
medium grog and gets dust has bought filler, not structure.

This module registers each batch by where it came from, the
cone it was fired to and how it was crushed, records the
grading of crushed material into mesh sizes, and issues graded
grog out to body blends, sculpture, raku and tile work. The
rules are mass balance and honesty about source. Graded output
can never exceed what went into the crusher. Dust is the
signature of over-crushing: past a share of the input the
batch is being ground away, not graded. Glaze scrap carries
whatever was in the glaze, so it never goes into grog marked
food-safe. Purchased grog arrives crushed and graded by the
supplier, so claiming a studio crusher for it, or no crusher
for scrap crushed in-house, is a record that does not describe
what happened. And raku takes coarse or medium grog only:
fine grog and dust cannot bridge the thermal shock that makes
raku raku.
"""

from __future__ import annotations

import sqlite3
from datetime import date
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
    now_iso,
    parse_date,
    require_choice,
    require_code,
    require_range,
    require_text,
)

GROG_STATUSES = ("active", "graded", "depleted", "retired")
SOURCES = ("bisque_scrap", "glaze_scrap", "purchased", "waster")
CRUSHERS = ("hammer", "jaw", "roller", "hand", "none")
MESHES = ("coarse", "medium", "fine", "dust")
PURPOSES = ("body_blend", "sculpture", "raku", "tiles")
# Usable share of the input once crushing and grading losses
# are counted. Purchased grog is already graded, so nearly all
# of it is usable; glaze scrap loses the glazed faces and the
# sorting-out of anything suspect.
YIELD_PCT = {
    "bisque_scrap": 85,
    "glaze_scrap": 75,
    "purchased": 98,
    "waster": 80,
}
DUST_MAX_PCT = 40
DUST_HEAVY_PCT = 30
FULLY_GRADED_PCT = 98
GRADED_STATUS_PCT = 95
HAND_CRUSH_MAX_KG_TENTHS = 500
LOW_STOCK_KG_TENTHS = 50
UNGRADED_ATTENTION_DAYS = 90
_GROG_COLUMNS = frozenset({"status", "graded_kg_tenths"})


def _mesh_totals(store: Store, table: str, grog_batch_id: int) -> dict[str, int]:
    return _mesh_totals_by_batch(store, table, [grog_batch_id])[grog_batch_id]


def _mesh_totals_by_batch(
    store: Store, table: str, ids: list[int]
) -> dict[int, dict[str, int]]:
    """Mesh totals for many batches in one GROUP BY query.

    ``table`` is one of the two closed literals at the call sites
    (grog_grades / grog_issues), as before.
    """
    totals = {key: {mesh: 0 for mesh in MESHES} for key in ids}
    if not ids:
        return totals
    marks = ", ".join("?" for _ in ids)
    rows = store.all(
        "SELECT grog_batch_id, mesh, COALESCE(SUM(kg_tenths), 0) AS kg"  # noqa: S608
        f" FROM {table} WHERE grog_batch_id IN ({marks})"
        " GROUP BY grog_batch_id, mesh",
        tuple(ids),
    )
    for row in rows:
        totals[int(row["grog_batch_id"])][str(row["mesh"])] = int(row["kg"])
    return totals


def _count_aggregates(store: Store, ids: list[int]) -> dict[int, dict[str, Any]]:
    """Grading/issue counts for many batches in two GROUP BY queries."""
    counts: dict[int, dict[str, Any]] = {
        key: {"gradings": 0, "issues": 0} for key in ids
    }
    if not ids:
        return counts
    marks = ", ".join("?" for _ in ids)
    for table, field in (("grog_grades", "gradings"), ("grog_issues", "issues")):
        rows = store.all(
            f"SELECT grog_batch_id, COUNT(*) AS n FROM {table}"  # noqa: S608
            f" WHERE grog_batch_id IN ({marks}) GROUP BY grog_batch_id",
            tuple(ids),
        )
        for row in rows:
            counts[int(row["grog_batch_id"])][field] = int(row["n"])
    return counts


def _decorate(
    row: dict[str, Any],
    graded_by_mesh: dict[str, int],
    issued_by_mesh: dict[str, int],
    counts: dict[str, Any] | None,
) -> dict[str, Any]:
    graded = sum(graded_by_mesh.values())
    issued = sum(issued_by_mesh.values())
    input_kg = int(row["input_kg_tenths"])
    dust = graded_by_mesh["dust"]
    return {
        **row,
        "food_safe": bool(row["food_safe"]),
        "gradings": int((counts or {}).get("gradings") or 0),
        "issues": int((counts or {}).get("issues") or 0),
        "graded_kg_tenths": graded,
        "issued_kg_tenths": issued,
        "stock_kg_tenths": graded - issued,
        "dust_kg_tenths": dust,
        "graded_pct": round(100 * graded / input_kg) if input_kg else 0,
        "dust_pct": round(100 * dust / input_kg) if input_kg else 0,
        "mesh_stock_kg_tenths": {
            mesh: graded_by_mesh[mesh] - issued_by_mesh[mesh] for mesh in MESHES
        },
    }


def get_grog(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "grog_batches", ref)
    if row is None:
        raise NotFoundError(f"grog batch not found: {ref}")
    row_id = int(row["id"])
    return _decorate(
        row,
        _mesh_totals_by_batch(store, "grog_grades", [row_id])[row_id],
        _mesh_totals_by_batch(store, "grog_issues", [row_id])[row_id],
        _count_aggregates(store, [row_id]).get(row_id),
    )


def list_grog(
    store: Store, *, status: str = "", source: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, GROG_STATUSES, "grog status"))
    if source:
        clauses.append("source = ?")
        params.append(require_choice(source, SOURCES, "grog source"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM grog_batches{where} ORDER BY code",  # noqa: S608
        tuple(params),
    )
    ids = [int(row["id"]) for row in rows]
    graded = _mesh_totals_by_batch(store, "grog_grades", ids)
    issued = _mesh_totals_by_batch(store, "grog_issues", ids)
    counts = _count_aggregates(store, ids)
    return [
        _decorate(
            row,
            graded[int(row["id"])],
            issued[int(row["id"])],
            counts.get(int(row["id"])),
        )
        for row in rows
    ]


def add_grog_batch(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    source: str,
    fired_cone: int,
    input_kg_tenths: int,
    crusher: str,
    food_safe: bool = False,
    acquired_on: str | date | None = None,
) -> dict[str, Any]:
    """Register a grog batch with source, cone and crusher."""
    code = require_code(code, "grog batch code")
    name = require_text(name, "grog batch name")
    source = require_choice(source, SOURCES, "grog source")
    require_range(fired_cone, 1, 14, "fired cone")
    require_range(input_kg_tenths, 10, 50000, "input kg tenths")
    crusher = require_choice(crusher, CRUSHERS, "grog crusher")
    if source == "glaze_scrap" and food_safe:
        raise ValidationError(
            "glaze scrap cannot be marked food-safe grog; the"
            " crushed faces carry whatever was in the glaze,"
            " and that material does not belong in a body that"
            " will hold food"
        )
    if source == "purchased" and crusher != "none":
        raise ValidationError(
            f"purchased grog arrives crushed and graded by the"
            f" supplier, so a {crusher} crusher on the record"
            " describes work the studio never did; purchased"
            " batches take crusher 'none'"
        )
    if source != "purchased" and crusher == "none":
        raise ValidationError(
            f"{source} does not crush itself; scrap crushed in"
            " the studio names the crusher that did it --"
            " hammer, jaw, roller or hand"
        )
    if crusher == "hand" and input_kg_tenths > HAND_CRUSH_MAX_KG_TENTHS:
        raise ValidationError(
            f"{input_kg_tenths / 10:.1f} kg crushed by hand is"
            f" past the {HAND_CRUSH_MAX_KG_TENTHS / 10:.0f} kg a"
            " person and a mallet honestly get through; a batch"
            " that size went through a machine"
        )
    acquired = (
        parse_date(acquired_on, "acquired on").isoformat() if acquired_on else None
    )
    try:
        with store.write(actor, "grog.add_grog_batch", "grog", detail={"code": code}):
            cursor = store.conn.execute(
                "INSERT INTO grog_batches (code, name, source,"
                " fired_cone, input_kg_tenths, crusher, food_safe,"
                " graded_kg_tenths, status, acquired_on, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, 0, 'active', ?, ?)",
                (
                    code,
                    name,
                    source,
                    fired_cone,
                    input_kg_tenths,
                    crusher,
                    1 if food_safe else 0,
                    acquired,
                    now_iso(),
                ),
            )
            grog_batch_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"grog batch code already exists: {code}"
        ) from exc
    return get_grog(store, grog_batch_id)


def expected_yield(*, input_kg_tenths: int, source: str) -> dict[str, Any]:
    """Usable grog and dust loss expected from a batch input."""
    require_range(input_kg_tenths, 10, 50000, "input kg tenths")
    source = require_choice(source, SOURCES, "grog source")
    # What comes out usable is what the source survives: clean
    # bisque crushes kindly, glaze scrap loses its faces and
    # anything suspect sorted out, purchased grog is graded
    # already and only spills a little. The rest is dust and
    # fines too small to do a body's work.
    yield_pct = YIELD_PCT[source]
    usable = input_kg_tenths * yield_pct // 100
    dust = input_kg_tenths - usable
    return {
        "source": source,
        "input_kg": input_kg_tenths / 10,
        "yield_pct": yield_pct,
        "expected_usable_kg_tenths": usable,
        "expected_usable_kg": usable / 10,
        "dust_loss_kg_tenths": dust,
        "dust_loss_kg": dust / 10,
    }


def record_grading(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    member_ref: str | int,
    mesh: str,
    output_kg_tenths: int,
    on: str | date,
    note: str = "",
) -> dict[str, Any]:
    """Grade one mesh out of a batch, under mass balance."""
    mesh = require_choice(mesh, MESHES, "grog mesh")
    require_range(output_kg_tenths, 1, 50000, "output kg tenths")
    graded_on = parse_date(on, "graded on")
    with store.write(actor, "grog.grading", "grog"):
        batch = get_grog(store, ref)
        if batch["status"] in ("retired", "depleted"):
            raise TransitionError(
                f"grog batch {batch['code']} is {batch['status']};"
                " grading needs a live batch"
            )
        input_kg = int(batch["input_kg_tenths"])
        graded = int(batch["graded_kg_tenths"])
        if graded * 100 >= input_kg * FULLY_GRADED_PCT:
            raise TransitionError(
                f"grog batch {batch['code']} is already fully"
                f" graded at {graded / 10:.1f} kg of"
                f" {input_kg / 10:.1f} kg input; what is left is"
                " crusher dust and floor sweepings, not a grade"
            )
        if graded + output_kg_tenths > input_kg:
            raise ValidationError(
                f"grading {output_kg_tenths / 10:.1f} kg more"
                f" takes the batch to"
                f" {(graded + output_kg_tenths) / 10:.1f} kg out"
                f" of {input_kg / 10:.1f} kg in; graded output"
                " cannot exceed the input, mass does not appear"
                " in the crusher"
            )
        if mesh == "dust":
            dust = int(batch["dust_kg_tenths"]) + output_kg_tenths
            if dust * 100 > input_kg * DUST_MAX_PCT:
                raise ValidationError(
                    f"dust at {dust / 10:.1f} kg is over"
                    f" {DUST_MAX_PCT}% of the"
                    f" {input_kg / 10:.1f} kg input; that is"
                    " over-crushing, grinding the batch away"
                    " instead of grading it -- ease the crusher"
                    " and keep the grit"
                )
        member = members.require_active(store, member_ref)
        cursor = store.conn.execute(
            "INSERT INTO grog_grades (grog_batch_id, member_id,"
            " mesh, kg_tenths, graded_on, note, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                batch["id"],
                member["id"],
                mesh,
                output_kg_tenths,
                graded_on.isoformat(),
                note.strip(),
                now_iso(),
            ),
        )
        grading_id = int(cursor.lastrowid or 0)
        new_graded = graded + output_kg_tenths
        changes: dict[str, Any] = {"graded_kg_tenths": new_graded}
        if new_graded * 100 >= input_kg * GRADED_STATUS_PCT:
            changes["status"] = "graded"
        update_row(store, "grog_batches", int(batch["id"]), changes, _GROG_COLUMNS)
    row = store.one(
        "SELECT g.*, b.code AS grog_batch_code FROM grog_grades g"  # noqa: S608
        " JOIN grog_batches b ON b.id = g.grog_batch_id WHERE g.id = ?",
        (grading_id,),
    )
    if row is None:  # pragma: no cover - row was just written
        raise NotFoundError("grog grading vanished")
    return row


def list_gradings(
    store: Store, ref: str | int, *, mesh: str = ""
) -> list[dict[str, Any]]:
    batch = get_grog(store, ref)
    clauses = ["g.grog_batch_id = ?"]
    params: list[Any] = [batch["id"]]
    if mesh:
        clauses.append("g.mesh = ?")
        params.append(require_choice(mesh, MESHES, "grog mesh"))
    return store.all(
        "SELECT g.*, b.code AS grog_batch_code FROM grog_grades g"  # noqa: S608
        " JOIN grog_batches b ON b.id = g.grog_batch_id"
        f" WHERE {' AND '.join(clauses)} ORDER BY g.graded_on, g.id",
        tuple(params),
    )


def issue_grog(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    on: str | date,
    mesh: str,
    kg_tenths: int,
    purpose: str,
    note: str = "",
) -> dict[str, Any]:
    """Issue graded grog of one mesh to a purpose."""
    mesh = require_choice(mesh, MESHES, "grog mesh")
    require_range(kg_tenths, 1, 50000, "kg tenths")
    purpose = require_choice(purpose, PURPOSES, "grog purpose")
    if purpose == "raku" and mesh in ("fine", "dust"):
        raise ValidationError(
            f"{mesh} grog cannot do raku's work; thermal shock"
            " is bridged by coarse or medium grit opening the"
            " body, and fine grog or dust only fills it"
        )
    issued_on = parse_date(on, "issued on")
    with store.write(actor, "grog.issue", "grog"):
        batch = get_grog(store, ref)
        if batch["status"] in ("retired", "depleted"):
            raise TransitionError(
                f"grog batch {batch['code']} is {batch['status']};"
                " nothing issues from it"
            )
        stock = int(batch["mesh_stock_kg_tenths"][mesh])
        if kg_tenths > stock:
            raise ValidationError(
                f"issuing {kg_tenths / 10:.1f} kg of {mesh} grog"
                f" from batch {batch['code']} exceeds the"
                f" {stock / 10:.1f} kg of {mesh} graded and not"
                " yet issued; grade more of that mesh or issue"
                " what is actually in the bin"
            )
        cursor = store.conn.execute(
            "INSERT INTO grog_issues (grog_batch_id, mesh,"
            " kg_tenths, purpose, issued_on, note, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                batch["id"],
                mesh,
                kg_tenths,
                purpose,
                issued_on.isoformat(),
                note.strip(),
                now_iso(),
            ),
        )
        issue_id = int(cursor.lastrowid or 0)
        issued = int(batch["issued_kg_tenths"]) + kg_tenths
        if issued >= int(batch["graded_kg_tenths"]):
            update_row(
                store,
                "grog_batches",
                int(batch["id"]),
                {"status": "depleted"},
                _GROG_COLUMNS,
            )
    row = store.one(
        "SELECT i.*, b.code AS grog_batch_code FROM grog_issues i"  # noqa: S608
        " JOIN grog_batches b ON b.id = i.grog_batch_id WHERE i.id = ?",
        (issue_id,),
    )
    if row is None:  # pragma: no cover - row was just written
        raise NotFoundError("grog issue vanished")
    return row


def list_issues(
    store: Store, ref: str | int, *, purpose: str = ""
) -> list[dict[str, Any]]:
    batch = get_grog(store, ref)
    clauses = ["i.grog_batch_id = ?"]
    params: list[Any] = [batch["id"]]
    if purpose:
        clauses.append("i.purpose = ?")
        params.append(require_choice(purpose, PURPOSES, "grog purpose"))
    return store.all(
        "SELECT i.*, b.code AS grog_batch_code FROM grog_issues i"  # noqa: S608
        " JOIN grog_batches b ON b.id = i.grog_batch_id"
        f" WHERE {' AND '.join(clauses)} ORDER BY i.issued_on, i.id",
        tuple(params),
    )


def set_grog_status(
    store: Store, actor: str, ref: str | int, *, status: str
) -> dict[str, Any]:
    status = require_choice(status, GROG_STATUSES, "grog status")
    with store.write(actor, "grog.status", "grog"):
        batch = get_grog(store, ref)
        if batch["status"] == "retired" and status != "retired":
            raise TransitionError(
                f"grog batch {batch['code']} is retired; retirement" " is final"
            )
        if status == "graded" and int(batch["graded_pct"]) < GRADED_STATUS_PCT:
            raise TransitionError(
                f"grog batch {batch['code']} is only"
                f" {batch['graded_pct']}% graded; the graded"
                f" status starts at {GRADED_STATUS_PCT}% of the"
                " input sorted into meshes"
            )
        if status == "depleted" and int(batch["stock_kg_tenths"]) > 0:
            raise TransitionError(
                f"grog batch {batch['code']} still holds"
                f" {int(batch['stock_kg_tenths']) / 10:.1f} kg of"
                " graded grog; depleted means the bin is empty,"
                " not merely unfashionable"
            )
        update_row(
            store,
            "grog_batches",
            int(batch["id"]),
            {"status": status},
            _GROG_COLUMNS,
        )
    return get_grog(store, ref)


def grog_attention(store: Store, *, on: str | date) -> list[dict[str, Any]]:
    today = parse_date(on, "attention on")
    attention = []
    for batch in list_grog(store):
        if batch["status"] in ("retired", "depleted"):
            continue
        reasons = []
        graded = int(batch["graded_kg_tenths"])
        stock = int(batch["stock_kg_tenths"])
        if graded == 0:
            reasons.append("never_graded")
            since = batch.get("acquired_on") or str(batch["created_at"])[:10]
            if (today - parse_date(str(since))).days > UNGRADED_ATTENTION_DAYS:
                reasons.append("ungraded_over_90_days")
        if int(batch["dust_pct"]) > DUST_HEAVY_PCT:
            reasons.append("dust_heavy")
        if graded > 0 and 0 < stock * 10 <= graded:
            reasons.append("nearly_depleted")
        if graded > 0 and 0 < stock < LOW_STOCK_KG_TENTHS:
            reasons.append("low_stock")
        if reasons:
            attention.append({**batch, "reasons": reasons})
    return attention


def grog_report(store: Store) -> dict[str, Any]:
    batches = [
        {
            "code": b["code"],
            "source": b["source"],
            "fired_cone": b["fired_cone"],
            "crusher": b["crusher"],
            "food_safe": b["food_safe"],
            "status": b["status"],
            "input_kg": int(b["input_kg_tenths"]) / 10,
            "graded_kg": int(b["graded_kg_tenths"]) / 10,
            "issued_kg": int(b["issued_kg_tenths"]) / 10,
            "stock_kg": int(b["stock_kg_tenths"]) / 10,
            "dust_pct": b["dust_pct"],
            "mesh_stock_kg": {
                mesh: int(kg) / 10 for mesh, kg in b["mesh_stock_kg_tenths"].items()
            },
        }
        for b in list_grog(store)
    ]
    sources = store.all(
        "SELECT source, COUNT(*) AS batches,"
        " COALESCE(SUM(input_kg_tenths), 0) AS input_kg_tenths"
        " FROM grog_batches GROUP BY source"
        " ORDER BY batches DESC, source"
    )
    warnings = [
        f"grog batch {b['code']} graded {b['dust_pct']}% dust;"
        " the crusher is grinding rather than grading, and dust"
        " fills a body instead of opening it"
        for b in batches
        if int(b["dust_pct"]) > DUST_HEAVY_PCT
    ]
    warnings.extend(
        f"grog batch {b['code']} is down to {b['stock_kg']} kg"
        " in stock; crush and grade the next batch before a"
        " body blend comes up short"
        for b in batches
        if b["status"] in ("active", "graded")
        and 0 < float(b["stock_kg"]) * 10 < LOW_STOCK_KG_TENTHS
    )
    warnings.extend(
        f"grog batch {b['code']} has never been graded; ungraded"
        " scrap is a pile, not an ingredient"
        for b in batches
        if b["status"] == "active" and float(b["graded_kg"]) == 0
    )
    return {"grog_batches": batches, "sources": sources, "warnings": warnings}


def grog_summary(store: Store, *, on: str | date) -> dict[str, Any]:
    batches = list_grog(store)
    return {
        "grog_batches": len(batches),
        "active": sum(1 for b in batches if b["status"] == "active"),
        "graded_kg": sum(int(b["graded_kg_tenths"]) for b in batches) / 10,
        "issued_kg": sum(int(b["issued_kg_tenths"]) for b in batches) / 10,
        "stock_kg": sum(int(b["stock_kg_tenths"]) for b in batches) / 10,
        "attention": [str(b["code"]) for b in grog_attention(store, on=on)],
    }
