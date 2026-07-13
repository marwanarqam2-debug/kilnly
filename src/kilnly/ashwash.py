"""Wood ash for ash glazes: washing the lye out, batch by batch.

Wood ash is a glaze flux with a personality: species, soil and
burn all change it, and raw ash is full of soluble alkali -- lye --
that makes glazes crawl, buckets corrode and hands burn. Potters
wash ash before use, soaking and decanting repeatedly until the
wash water runs near neutral, then dry and sieve what remains.
Unwashed and washed ash from the same fire behave like different
materials, so the studio tracks each batch from collection to
draw-down.

A batch records its source wood, where it was burned, and the raw
weight collected. Washing is a sequence of soak-and-decant cycles,
each with water volume, soak hours and the pH of the decanted
water in tenths. pH must fall as washing proceeds -- a cycle that
comes back more alkaline than the last means the ash was stirred
up or contaminated, and the record says so rather than pretending
progress. A batch is ready when a cycle decants at or below the
studio threshold and at least three cycles have run, because one
lucky reading is not washed ash. Drying then weighs the yield:
washed ash is a fraction of the raw weight, and a yield above the
raw weight is a weighing error, not a miracle.

Ready batches are drawn down by members for glaze making, with
the draw refused past what remains. Test melts can be recorded
against a batch at a cone with a verdict, so the next ash glaze
starts from evidence about this ash, not folklore about ash in
general. Caustic handling is gated: washing requires a recorded
PPE check, because lye water in an eye is the classic ash injury.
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
    cone_rank,
    now_iso,
    parse_date,
    require_choice,
    require_code,
    require_range,
    require_text,
)

SPECIES = ("oak", "pine", "ash", "birch", "fruitwood", "mixed", "straw", "other")
BATCH_STATUSES = ("collected", "washing", "ready", "exhausted", "discarded")
MELT_VERDICTS = ("glossy", "matte", "dry", "crawled", "ran", "crystalline")
READY_PH_TENTHS = 85
MIN_WASH_CYCLES = 3
_BATCH_COLUMNS = frozenset(
    {"status", "remaining_grams", "dried_grams", "ready_on", "ppe_checked"}
)

_BATCH_SELECT = "SELECT * FROM ash_batches"


def _cycles(store: Store, batch_id: int) -> list[dict[str, Any]]:
    return store.all(
        "SELECT * FROM ash_wash_cycles WHERE batch_id = ? ORDER BY cycle_no",
        (batch_id,),
    )


def _cycles_by_batch(store: Store, ids: list[int]) -> dict[int, list[dict[str, Any]]]:
    """Wash cycles for many batches in one query, grouped."""
    grouped: dict[int, list[dict[str, Any]]] = {key: [] for key in ids}
    if not ids:
        return grouped
    marks = ", ".join("?" for _ in ids)
    rows = store.all(
        "SELECT * FROM ash_wash_cycles"  # noqa: S608
        f" WHERE batch_id IN ({marks}) ORDER BY batch_id, cycle_no",
        tuple(ids),
    )
    for row in rows:
        grouped[int(row["batch_id"])].append(row)
    return grouped


def _draw_aggregates(store: Store, ids: list[int]) -> dict[int, dict[str, Any]]:
    """Draw totals for many batches in one GROUP BY query."""
    if not ids:
        return {}
    marks = ", ".join("?" for _ in ids)
    rows = store.all(
        "SELECT batch_id, COUNT(*) AS draws, COALESCE(SUM(grams), 0) AS drawn_grams"  # noqa: S608
        f" FROM ash_draws WHERE batch_id IN ({marks})"
        " GROUP BY batch_id",
        tuple(ids),
    )
    return {int(row["batch_id"]): row for row in rows}


def _melt_aggregates(store: Store, ids: list[int]) -> dict[int, dict[str, Any]]:
    """Melt-test counts for many batches in one GROUP BY query."""
    if not ids:
        return {}
    marks = ", ".join("?" for _ in ids)
    rows = store.all(
        "SELECT batch_id, COUNT(*) AS melts"  # noqa: S608
        f" FROM ash_melt_tests WHERE batch_id IN ({marks})"
        " GROUP BY batch_id",
        tuple(ids),
    )
    return {int(row["batch_id"]): row for row in rows}


def _decorate(
    row: dict[str, Any],
    cycles: list[dict[str, Any]],
    draws: dict[str, Any] | None,
    melts: dict[str, Any] | None,
) -> dict[str, Any]:
    raw = int(row["raw_grams"])
    dried = row["dried_grams"]
    return {
        **row,
        "cycles": len(cycles),
        "last_ph_tenths": cycles[-1]["ph_tenths"] if cycles else None,
        "first_ph_tenths": cycles[0]["ph_tenths"] if cycles else None,
        "wash_water_litres": sum(int(c["water_litres"]) for c in cycles),
        "draws": int((draws or {}).get("draws") or 0),
        "drawn_grams": int((draws or {}).get("drawn_grams") or 0),
        "melts": int((melts or {}).get("melts") or 0),
        "yield_pct": (
            round(100 * int(dried) / raw) if dried is not None and raw else None
        ),
    }


def get_batch(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "ash_batches", ref)
    if row is None:
        raise NotFoundError(f"ash batch not found: {ref}")
    row_id = int(row["id"])
    return _decorate(
        row,
        _cycles_by_batch(store, [row_id]).get(row_id, []),
        _draw_aggregates(store, [row_id]).get(row_id),
        _melt_aggregates(store, [row_id]).get(row_id),
    )


def list_batches(
    store: Store, *, status: str = "", species: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, BATCH_STATUSES, "batch status"))
    if species:
        clauses.append("species = ?")
        params.append(require_choice(species, SPECIES, "wood species"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"{_BATCH_SELECT}{where} ORDER BY species, code",  # noqa: S608
        tuple(params),
    )
    ids = [int(row["id"]) for row in rows]
    cycles = _cycles_by_batch(store, ids)
    draws = _draw_aggregates(store, ids)
    melts = _melt_aggregates(store, ids)
    return [
        _decorate(
            row,
            cycles.get(int(row["id"]), []),
            draws.get(int(row["id"])),
            melts.get(int(row["id"])),
        )
        for row in rows
    ]


def add_batch(
    store: Store,
    actor: str,
    *,
    code: str,
    species: str,
    source: str,
    collected_on: str | date,
    raw_grams: int,
    charcoal_pct_tenths: int = 0,
    note: str = "",
) -> dict[str, Any]:
    code = require_code(code, "ash batch code")
    species = require_choice(species, SPECIES, "wood species")
    source = require_text(source, "ash source")
    require_range(raw_grams, 100, 500000, "raw ash grams")
    require_range(charcoal_pct_tenths, 0, 1000, "charcoal tenths of a percent")
    if charcoal_pct_tenths > 400:
        raise ValidationError(
            "more than 40% charcoal is a charcoal pile with ash in it;"
            " sieve or burn it further before registering it as ash"
        )
    collected = parse_date(collected_on, "collected on")
    try:
        with store.write(
            actor, "ashwash.add_batch", "ash_batch", detail={"code": code}
        ):
            cursor = store.conn.execute(
                "INSERT INTO ash_batches (code, species, source, collected_on,"
                " raw_grams, charcoal_pct_tenths, status, remaining_grams,"
                " ppe_checked, note, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, 'collected', 0, 0, ?, ?)",
                (
                    code,
                    species,
                    source,
                    collected.isoformat(),
                    raw_grams,
                    charcoal_pct_tenths,
                    note.strip(),
                    now_iso(),
                ),
            )
            batch_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"ash batch code already exists: {code}"
        ) from exc
    return get_batch(store, batch_id)


def check_ppe(store: Store, actor: str, ref: str | int) -> dict[str, Any]:
    """Record the caustic-handling PPE check that gates washing."""
    with store.write(actor, "ashwash.ppe", "ash_batch"):
        batch = get_batch(store, ref)
        if batch["status"] in ("exhausted", "discarded"):
            raise TransitionError(f"ash batch {batch['code']} is {batch['status']}")
        update_row(
            store, "ash_batches", int(batch["id"]), {"ppe_checked": 1}, _BATCH_COLUMNS
        )
    return get_batch(store, ref)


def record_cycle(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    on: str | date,
    water_litres: int,
    soak_hours: int,
    ph_tenths: int,
    note: str = "",
) -> dict[str, Any]:
    """One soak-and-decant wash cycle with its decant pH.

    pH is recorded in tenths (132 means pH 13.2, fresh lye water).
    A cycle more alkaline than the previous one is refused: washed
    ash does not get caustic again unless something contaminated it,
    and that belongs in an investigation, not a quiet record.
    """
    require_range(water_litres, 1, 1000, "water litres")
    require_range(soak_hours, 1, 336, "soak hours")
    require_range(ph_tenths, 40, 140, "pH tenths")
    washed_on = parse_date(on, "washed on")
    with store.write(actor, "ashwash.cycle", "ash_batch"):
        batch = get_batch(store, ref)
        if batch["status"] not in ("collected", "washing"):
            raise TransitionError(
                f"ash batch {batch['code']} is {batch['status']};"
                " washing happens before it is ready, not after"
            )
        if not batch["ppe_checked"]:
            raise TransitionError(
                f"batch {batch['code']} has no PPE check recorded;"
                " lye water demands gloves and eye protection first"
            )
        if washed_on < parse_date(str(batch["collected_on"])):
            raise ValidationError("ash cannot be washed before it was collected")
        last_ph = batch["last_ph_tenths"]
        if last_ph is not None and ph_tenths > int(last_ph):
            raise ValidationError(
                f"decant pH rose from {int(last_ph) / 10:.1f} to"
                f" {ph_tenths / 10:.1f}; washed ash does not turn caustic"
                " again -- check for contamination before recording more cycles"
            )
        cycle_no = int(batch["cycles"]) + 1
        store.conn.execute(
            "INSERT INTO ash_wash_cycles (batch_id, cycle_no, washed_on,"
            " water_litres, soak_hours, ph_tenths, note, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                batch["id"],
                cycle_no,
                washed_on.isoformat(),
                water_litres,
                soak_hours,
                ph_tenths,
                note.strip(),
                now_iso(),
            ),
        )
        update_row(
            store,
            "ash_batches",
            int(batch["id"]),
            {"status": "washing"},
            _BATCH_COLUMNS,
        )
    return get_batch(store, ref)


def list_cycles(store: Store, ref: str | int) -> list[dict[str, Any]]:
    batch = get_batch(store, ref)
    rows = _cycles(store, int(batch["id"]))
    return [{**row, "batch_code": batch["code"]} for row in rows]


def dry_batch(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    on: str | date,
    dried_grams: int,
) -> dict[str, Any]:
    """Dry and weigh a washed batch, making it ready to draw.

    Ready requires at least three cycles and a final decant at or
    below pH 8.5; drying early locks lye into the ash. The dried
    yield must be a fraction of the raw weight.
    """
    require_range(dried_grams, 10, 500000, "dried ash grams")
    ready_on = parse_date(on, "dried on")
    with store.write(actor, "ashwash.dry", "ash_batch"):
        batch = get_batch(store, ref)
        if batch["status"] != "washing":
            raise TransitionError(
                f"ash batch {batch['code']} is {batch['status']};"
                " only a washing batch can be dried ready"
            )
        if int(batch["cycles"]) < MIN_WASH_CYCLES:
            raise ValidationError(
                f"batch {batch['code']} has {batch['cycles']} wash cycles;"
                f" at least {MIN_WASH_CYCLES} are required before drying"
            )
        last_ph = batch["last_ph_tenths"]
        if last_ph is None or int(last_ph) > READY_PH_TENTHS:
            raise ValidationError(
                f"final decant pH {int(last_ph or 0) / 10:.1f} is above"
                f" {READY_PH_TENTHS / 10:.1f}; the ash still holds lye"
                " and would crawl in the glaze"
            )
        if dried_grams > int(batch["raw_grams"]):
            raise ValidationError(
                f"dried yield {dried_grams} g exceeds the"
                f" {batch['raw_grams']} g collected; reweigh -- washing"
                " removes mass, it does not create it"
            )
        update_row(
            store,
            "ash_batches",
            int(batch["id"]),
            {
                "status": "ready",
                "dried_grams": dried_grams,
                "remaining_grams": dried_grams,
                "ready_on": ready_on.isoformat(),
            },
            _BATCH_COLUMNS,
        )
    return get_batch(store, ref)


def draw_batch(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    member_ref: str | int,
    grams: int,
    on: str | date,
    purpose: str = "",
) -> dict[str, Any]:
    require_range(grams, 1, 500000, "draw grams")
    drawn_on = parse_date(on, "drawn on")
    with store.write(actor, "ashwash.draw", "ash_batch"):
        batch = get_batch(store, ref)
        if batch["status"] != "ready":
            raise TransitionError(
                f"ash batch {batch['code']} is {batch['status']};"
                " only ready washed ash goes into glaze"
            )
        if grams > int(batch["remaining_grams"]):
            raise ValidationError(
                f"draw of {grams} g exceeds the {batch['remaining_grams']} g"
                f" remaining in batch {batch['code']}"
            )
        member = members.require_active(store, member_ref)
        store.conn.execute(
            "INSERT INTO ash_draws (batch_id, member_id, grams, drawn_on,"
            " purpose, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (
                batch["id"],
                member["id"],
                grams,
                drawn_on.isoformat(),
                purpose.strip(),
                now_iso(),
            ),
        )
        remaining = int(batch["remaining_grams"]) - grams
        update_row(
            store,
            "ash_batches",
            int(batch["id"]),
            {
                "remaining_grams": remaining,
                "status": "exhausted" if remaining == 0 else "ready",
            },
            _BATCH_COLUMNS,
        )
    return get_batch(store, ref)


def record_melt(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    cone: str,
    verdict: str,
    on: str | date,
    ash_pct_tenths: int = 500,
    note: str = "",
) -> dict[str, Any]:
    """A test melt of this ash at a cone, with what it did."""
    verdict = require_choice(verdict, MELT_VERDICTS, "melt verdict")
    require_range(ash_pct_tenths, 10, 1000, "ash tenths of a percent")
    rank = cone_rank(cone)
    tested_on = parse_date(on, "tested on")
    with store.write(actor, "ashwash.melt", "ash_batch"):
        batch = get_batch(store, ref)
        if batch["status"] not in ("ready", "exhausted"):
            raise TransitionError(
                f"ash batch {batch['code']} is {batch['status']};"
                " melt tests use washed ready ash"
            )
        cursor = store.conn.execute(
            "INSERT INTO ash_melt_tests (batch_id, cone, cone_rank, verdict,"
            " ash_pct_tenths, tested_on, note, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                batch["id"],
                cone.strip(),
                rank,
                verdict,
                ash_pct_tenths,
                tested_on.isoformat(),
                note.strip(),
                now_iso(),
            ),
        )
        melt_id = int(cursor.lastrowid or 0)
    row = store.one(
        "SELECT t.*, b.code AS batch_code, b.species FROM ash_melt_tests t"
        " JOIN ash_batches b ON b.id = t.batch_id WHERE t.id = ?",
        (melt_id,),
    )
    if row is None:  # pragma: no cover - row was just written
        raise NotFoundError("melt test vanished")
    return row


def list_melts(store: Store, ref: str | int) -> list[dict[str, Any]]:
    batch = get_batch(store, ref)
    return store.all(
        "SELECT t.*, b.code AS batch_code, b.species FROM ash_melt_tests t"
        " JOIN ash_batches b ON b.id = t.batch_id WHERE t.batch_id = ?"
        " ORDER BY t.cone_rank, t.tested_on",
        (batch["id"],),
    )


def discard_batch(store: Store, actor: str, ref: str | int) -> dict[str, Any]:
    with store.write(actor, "ashwash.discard", "ash_batch"):
        batch = get_batch(store, ref)
        if batch["status"] in ("exhausted", "discarded"):
            raise TransitionError(
                f"ash batch {batch['code']} is already {batch['status']}"
            )
        update_row(
            store,
            "ash_batches",
            int(batch["id"]),
            {"status": "discarded", "remaining_grams": 0},
            _BATCH_COLUMNS,
        )
    return get_batch(store, ref)


def ashwash_attention(store: Store, *, on: str | date) -> list[dict[str, Any]]:
    today = parse_date(on, "attention on")
    attention = []
    for batch in list_batches(store):
        if batch["status"] in ("exhausted", "discarded"):
            continue
        reasons = []
        if batch["status"] == "collected" and not batch["ppe_checked"]:
            reasons.append("awaiting_ppe_check")
        if batch["status"] == "washing":
            last_ph = batch["last_ph_tenths"]
            if (
                int(batch["cycles"]) >= MIN_WASH_CYCLES
                and last_ph is not None
                and int(last_ph) <= READY_PH_TENTHS
            ):
                reasons.append("washed_ready_to_dry")
            elif int(batch["cycles"]) >= 6:
                reasons.append("many_cycles_still_alkaline")
            else:
                reasons.append("washing_in_progress")
        if batch["status"] == "ready":
            if int(batch["melts"]) == 0:
                reasons.append("ready_never_melt_tested")
            if batch["dried_grams"] and int(batch["remaining_grams"]) * 10 < int(
                batch["dried_grams"]
            ):
                reasons.append("nearly_exhausted")
            ready_on = batch.get("ready_on")
            if ready_on and (today - parse_date(str(ready_on))).days > 365:
                reasons.append("ready_over_a_year_use_or_retest")
        if reasons:
            attention.append({**batch, "reasons": reasons})
    return attention


def ashwash_report(store: Store) -> dict[str, Any]:
    rows = store.all(
        "SELECT species, COUNT(*) AS batches,"
        " COALESCE(SUM(raw_grams), 0) AS raw_grams,"
        " COALESCE(SUM(dried_grams), 0) AS dried_grams,"
        " COALESCE(SUM(remaining_grams), 0) AS remaining_grams"
        " FROM ash_batches GROUP BY species ORDER BY species"
    )
    species = [
        {
            **row,
            "yield_pct": (
                round(100 * int(row["dried_grams"]) / int(row["raw_grams"]))
                if int(row["raw_grams"]) and int(row["dried_grams"])
                else None
            ),
        }
        for row in rows
    ]
    melts = store.all(
        "SELECT verdict, COUNT(*) AS melts FROM ash_melt_tests"
        " GROUP BY verdict ORDER BY melts DESC, verdict"
    )
    warnings = [
        f"{s['species']} ash yields only {s['yield_pct']}% washed;"
        " collect more raw ash per glaze batch"
        for s in species
        if s["yield_pct"] is not None and int(s["yield_pct"]) < 25
    ]
    return {"species": species, "melts_by_verdict": melts, "warnings": warnings}


def ashwash_summary(store: Store, *, on: str | date) -> dict[str, Any]:
    batches = list_batches(store)
    return {
        "batches": len(batches),
        "ready": sum(1 for b in batches if b["status"] == "ready"),
        "washing": sum(1 for b in batches if b["status"] == "washing"),
        "remaining_grams": sum(int(b["remaining_grams"]) for b in batches),
        "attention": [str(b["code"]) for b in ashwash_attention(store, on=on)],
    }
