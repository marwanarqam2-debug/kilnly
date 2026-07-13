"""Terra sigillata: levigated clay slip, fraction by fraction.

Terra sigillata is not slip and not engobe: it is the finest
fraction of a clay, separated by levigation. Clay is blunged with
water and a deflocculant, left to settle, and the still-cloudy
upper layer -- particles fine enough to stay suspended while sand
and silt drop out -- is siphoned off. Burnished on bone-dry ware
and fired low, it gives the satin sheen no glaze imitates.

The batch record follows the physics. The mix ratio matters: too
little water and nothing separates, too much and the yield is
homeopathic. Settling is timed, because siphoning early pulls
coarse material that will never burnish, while a bucket forgotten
for weeks grows mould and starts to smell like a swamp. Each
siphon records which layer came off, how much, and the specific
gravity of what was taken: sig above about 1.25 goes on too thick
and cracks or peels, below about 1.10 it is coloured water that
will not build a surface however many coats are brushed on.

A batch is ready only after at least two siphons whose combined
yield is a plausible fraction of the suspension, and it is drawn
down by the millilitre for burnishing sessions. Burnish tests --
coats, sheen, firing cone, verdict -- are recorded against the
batch so the next bucket starts from evidence about this clay,
not from a recipe copied off the internet.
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

DEFLOCCULANTS = ("soda_ash", "sodium_silicate", "darvan", "calgon", "none")
BATCH_STATUSES = ("mixed", "settling", "ready", "exhausted", "spoiled", "discarded")
LAYERS = ("top", "middle")
SHEEN_VERDICTS = ("mirror", "satin", "matte", "patchy", "cracked", "peeled", "dull")
MIN_SETTLE_HOURS = 12
MIN_SIPHONS = 2
SG_MIN_HUNDREDTHS = 105
SG_MAX_HUNDREDTHS = 135
SG_READY_LOW = 110
SG_READY_HIGH = 125
_BATCH_COLUMNS = frozenset(
    {"status", "remaining_ml", "yield_ml", "ready_on", "diluted_ml"}
)


def _siphons(store: Store, batch_id: int) -> list[dict[str, Any]]:
    return store.all(
        "SELECT * FROM sig_siphons WHERE batch_id = ? ORDER BY siphon_no",
        (batch_id,),
    )


def _siphons_by_batch(store: Store, ids: list[int]) -> dict[int, list[dict[str, Any]]]:
    """Siphons for many batches in one query, grouped."""
    grouped: dict[int, list[dict[str, Any]]] = {key: [] for key in ids}
    if not ids:
        return grouped
    marks = ", ".join("?" for _ in ids)
    rows = store.all(
        "SELECT * FROM sig_siphons"  # noqa: S608
        f" WHERE batch_id IN ({marks}) ORDER BY batch_id, siphon_no",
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
        "SELECT batch_id, COUNT(*) AS draws, COALESCE(SUM(ml), 0) AS drawn_ml"  # noqa: S608
        f" FROM sig_draws WHERE batch_id IN ({marks})"
        " GROUP BY batch_id",
        tuple(ids),
    )
    return {int(row["batch_id"]): row for row in rows}


def _test_aggregates(store: Store, ids: list[int]) -> dict[int, dict[str, Any]]:
    """Burnish-test totals for many batches in one GROUP BY query."""
    if not ids:
        return {}
    marks = ", ".join("?" for _ in ids)
    rows = store.all(
        "SELECT batch_id, COUNT(*) AS tests, COALESCE(MAX(sheen), 0) AS best_sheen"  # noqa: S608
        f" FROM sig_burnish_tests WHERE batch_id IN ({marks})"
        " GROUP BY batch_id",
        tuple(ids),
    )
    return {int(row["batch_id"]): row for row in rows}


def _decorate(
    row: dict[str, Any],
    siphons: list[dict[str, Any]],
    draws: dict[str, Any] | None,
    tests: dict[str, Any] | None,
) -> dict[str, Any]:
    suspension_ml = int(row["water_ml"]) + int(row["diluted_ml"])
    yield_ml = int(row["yield_ml"])
    return {
        **row,
        "siphons": len(siphons),
        "siphoned_ml": sum(int(s["volume_ml"]) for s in siphons),
        "last_sg_hundredths": siphons[-1]["sg_hundredths"] if siphons else None,
        "layers_taken": [str(s["layer"]) for s in siphons],
        "suspension_ml": suspension_ml,
        "yield_pct": round(100 * yield_ml / suspension_ml) if yield_ml else None,
        "draws": int((draws or {}).get("draws") or 0),
        "drawn_ml": int((draws or {}).get("drawn_ml") or 0),
        "tests": int((tests or {}).get("tests") or 0),
        "best_sheen": int((tests or {}).get("best_sheen") or 0),
    }


def get_batch(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "sig_batches", ref)
    if row is None:
        raise NotFoundError(f"terra sig batch not found: {ref}")
    row_id = int(row["id"])
    return _decorate(
        row,
        _siphons_by_batch(store, [row_id]).get(row_id, []),
        _draw_aggregates(store, [row_id]).get(row_id),
        _test_aggregates(store, [row_id]).get(row_id),
    )


def list_batches(
    store: Store, *, status: str = "", deflocculant: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, BATCH_STATUSES, "batch status"))
    if deflocculant:
        clauses.append("deflocculant = ?")
        params.append(require_choice(deflocculant, DEFLOCCULANTS, "deflocculant"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM sig_batches{where} ORDER BY clay_name, code",  # noqa: S608
        tuple(params),
    )
    ids = [int(row["id"]) for row in rows]
    siphons = _siphons_by_batch(store, ids)
    draws = _draw_aggregates(store, ids)
    tests = _test_aggregates(store, ids)
    return [
        _decorate(
            row,
            siphons.get(int(row["id"]), []),
            draws.get(int(row["id"])),
            tests.get(int(row["id"])),
        )
        for row in rows
    ]


def add_batch(
    store: Store,
    actor: str,
    *,
    code: str,
    clay_name: str,
    colour: str,
    clay_grams: int,
    water_ml: int,
    deflocculant: str,
    defloc_grams_tenths: int = 0,
    mixed_on: str | date,
    note: str = "",
) -> dict[str, Any]:
    """Register a freshly blunged sig suspension.

    The water-to-clay ratio is checked because levigation only
    separates inside a window: under about 1.5 ml per gram the
    coarse fraction cannot fall clear, over about 5 ml per gram
    the fine fraction is too dilute to recover.
    """
    code = require_code(code, "sig batch code")
    clay_name = require_text(clay_name, "clay name")
    colour = require_text(colour, "sig colour")
    deflocculant = require_choice(deflocculant, DEFLOCCULANTS, "deflocculant")
    require_range(clay_grams, 100, 100000, "clay grams")
    require_range(water_ml, 500, 500000, "water millilitres")
    require_range(defloc_grams_tenths, 0, 10000, "deflocculant tenths of a gram")
    if deflocculant == "none" and defloc_grams_tenths:
        raise ValidationError(
            "a batch with no deflocculant cannot also record a dose of one"
        )
    if deflocculant != "none" and not defloc_grams_tenths:
        raise ValidationError(
            f"{deflocculant} is named but no dose recorded; the dose is"
            " what makes the next batch repeatable"
        )
    ratio_tenths = round(10 * water_ml / clay_grams)
    if ratio_tenths < 15:
        raise ValidationError(
            f"water-to-clay ratio {ratio_tenths / 10:.1f} ml/g is too thick"
            " to levigate; the coarse fraction has nowhere to fall"
        )
    if ratio_tenths > 50:
        raise ValidationError(
            f"water-to-clay ratio {ratio_tenths / 10:.1f} ml/g is too thin;"
            " the fine fraction will not recover in usable strength"
        )
    dose_pct_tenths = round(1000 * defloc_grams_tenths / (10 * clay_grams))
    if dose_pct_tenths > 20:
        raise ValidationError(
            "deflocculant above 2% of clay weight over-deflocculates:"
            " the sig gels, crawls and will not burnish"
        )
    mixed = parse_date(mixed_on, "mixed on")
    try:
        with store.write(
            actor, "terrasig.add_batch", "sig_batch", detail={"code": code}
        ):
            cursor = store.conn.execute(
                "INSERT INTO sig_batches (code, clay_name, colour, clay_grams,"
                " water_ml, deflocculant, defloc_grams_tenths, status,"
                " yield_ml, remaining_ml, diluted_ml, mixed_on, note,"
                " created_at) VALUES (?, ?, ?, ?, ?, ?, ?, 'mixed', 0, 0, 0,"
                " ?, ?, ?)",
                (
                    code,
                    clay_name,
                    colour,
                    clay_grams,
                    water_ml,
                    deflocculant,
                    defloc_grams_tenths,
                    mixed.isoformat(),
                    note.strip(),
                    now_iso(),
                ),
            )
            batch_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"sig batch code already exists: {code}"
        ) from exc
    return get_batch(store, batch_id)


def record_siphon(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    layer: str,
    volume_ml: int,
    sg_hundredths: int,
    settle_hours: int,
    on: str | date,
    note: str = "",
) -> dict[str, Any]:
    """Siphon one settled layer off the suspension.

    Layers come off in order -- top first, then middle; reaching
    for the middle while the top is still there just stirs the
    coarse sediment back into what was meant to be the fine cut.
    """
    layer = require_choice(layer, LAYERS, "siphon layer")
    require_range(volume_ml, 50, 500000, "siphon millilitres")
    require_range(
        sg_hundredths,
        SG_MIN_HUNDREDTHS,
        SG_MAX_HUNDREDTHS,
        "specific gravity hundredths",
    )
    require_range(settle_hours, 1, 720, "settle hours")
    if settle_hours < MIN_SETTLE_HOURS:
        raise ValidationError(
            f"settled only {settle_hours} h; under {MIN_SETTLE_HOURS} h the"
            " coarse fraction is still falling through the layer being taken"
        )
    siphoned_on = parse_date(on, "siphoned on")
    with store.write(actor, "terrasig.siphon", "sig_batch"):
        batch = get_batch(store, ref)
        if batch["status"] not in ("mixed", "settling"):
            raise TransitionError(
                f"sig batch {batch['code']} is {batch['status']};"
                " siphoning happens while it settles, not after"
            )
        if siphoned_on < parse_date(str(batch["mixed_on"])):
            raise ValidationError("sig cannot be siphoned before it was mixed")
        taken = list(batch["layers_taken"])
        if layer == "middle" and "top" not in taken:
            raise ValidationError(
                "the top layer comes off first; siphoning the middle"
                " through it stirs sediment into the fine fraction"
            )
        if layer in taken:
            raise ValidationError(
                f"the {layer} layer of batch {batch['code']} was already"
                " siphoned; a second pass at the same layer is sediment"
            )
        if int(batch["siphoned_ml"]) + volume_ml > int(batch["suspension_ml"]):
            raise ValidationError(
                f"siphoning {volume_ml} ml would take more than the"
                f" {batch['suspension_ml']} ml suspension that exists"
            )
        store.conn.execute(
            "INSERT INTO sig_siphons (batch_id, siphon_no, layer, volume_ml,"
            " sg_hundredths, settle_hours, siphoned_on, note, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                batch["id"],
                int(batch["siphons"]) + 1,
                layer,
                volume_ml,
                sg_hundredths,
                settle_hours,
                siphoned_on.isoformat(),
                note.strip(),
                now_iso(),
            ),
        )
        update_row(
            store,
            "sig_batches",
            int(batch["id"]),
            {"status": "settling"},
            _BATCH_COLUMNS,
        )
    return get_batch(store, ref)


def list_siphons(store: Store, ref: str | int) -> list[dict[str, Any]]:
    batch = get_batch(store, ref)
    return [
        {**row, "batch_code": batch["code"]}
        for row in _siphons(store, int(batch["id"]))
    ]


def dilute_batch(
    store: Store, actor: str, ref: str | int, *, water_ml: int, on: str | date
) -> dict[str, Any]:
    """Add water to a too-strong batch before it is declared ready."""
    require_range(water_ml, 50, 100000, "dilution millilitres")
    parse_date(on, "diluted on")
    with store.write(actor, "terrasig.dilute", "sig_batch"):
        batch = get_batch(store, ref)
        if batch["status"] not in ("mixed", "settling"):
            raise TransitionError(
                f"sig batch {batch['code']} is {batch['status']};"
                " dilution belongs before it is ready, not after"
            )
        update_row(
            store,
            "sig_batches",
            int(batch["id"]),
            {"diluted_ml": int(batch["diluted_ml"]) + water_ml},
            _BATCH_COLUMNS,
        )
    return get_batch(store, ref)


def finish_batch(
    store: Store, actor: str, ref: str | int, *, on: str | date
) -> dict[str, Any]:
    """Declare a siphoned batch ready to burnish with.

    Ready needs both layers taken and the last specific gravity
    inside the working window: too heavy cracks, too light will
    not build a surface. A heavy batch can be diluted and
    re-siphoned; a light one needs evaporation time, not hope.
    """
    ready_on = parse_date(on, "ready on")
    with store.write(actor, "terrasig.finish", "sig_batch"):
        batch = get_batch(store, ref)
        if batch["status"] != "settling":
            raise TransitionError(
                f"sig batch {batch['code']} is {batch['status']};"
                " only a settling batch can be finished"
            )
        if int(batch["siphons"]) < MIN_SIPHONS:
            raise ValidationError(
                f"batch {batch['code']} has {batch['siphons']} siphon(s);"
                f" both layers ({MIN_SIPHONS} siphons) make a batch"
            )
        last_sg = batch["last_sg_hundredths"]
        if last_sg is None or int(last_sg) > SG_READY_HIGH:
            raise ValidationError(
                f"last specific gravity {int(last_sg or 0) / 100:.2f} is above"
                f" {SG_READY_HIGH / 100:.2f}; sig this heavy goes on thick"
                " and cracks -- dilute and settle again"
            )
        if int(last_sg) < SG_READY_LOW:
            raise ValidationError(
                f"last specific gravity {int(last_sg) / 100:.2f} is below"
                f" {SG_READY_LOW / 100:.2f}; this is coloured water and"
                " will not build a burnished surface"
            )
        yield_ml = int(batch["siphoned_ml"])
        update_row(
            store,
            "sig_batches",
            int(batch["id"]),
            {
                "status": "ready",
                "yield_ml": yield_ml,
                "remaining_ml": yield_ml,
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
    ml: int,
    on: str | date,
    purpose: str = "",
) -> dict[str, Any]:
    require_range(ml, 10, 100000, "draw millilitres")
    drawn_on = parse_date(on, "drawn on")
    with store.write(actor, "terrasig.draw", "sig_batch"):
        batch = get_batch(store, ref)
        if batch["status"] != "ready":
            raise TransitionError(
                f"sig batch {batch['code']} is {batch['status']};"
                " only ready sig goes on ware"
            )
        if ml > int(batch["remaining_ml"]):
            raise ValidationError(
                f"draw of {ml} ml exceeds the {batch['remaining_ml']} ml"
                f" remaining in batch {batch['code']}"
            )
        member = members.require_active(store, member_ref)
        store.conn.execute(
            "INSERT INTO sig_draws (batch_id, member_id, ml, drawn_on,"
            " purpose, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (
                batch["id"],
                member["id"],
                ml,
                drawn_on.isoformat(),
                purpose.strip(),
                now_iso(),
            ),
        )
        remaining = int(batch["remaining_ml"]) - ml
        update_row(
            store,
            "sig_batches",
            int(batch["id"]),
            {
                "remaining_ml": remaining,
                "status": "exhausted" if remaining == 0 else "ready",
            },
            _BATCH_COLUMNS,
        )
    return get_batch(store, ref)


def record_burnish_test(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    coats: int,
    sheen: int,
    cone: str,
    verdict: str,
    on: str | date,
    note: str = "",
) -> dict[str, Any]:
    """A burnished test tile: coats, sheen score, cone, verdict."""
    verdict = require_choice(verdict, SHEEN_VERDICTS, "sheen verdict")
    require_range(coats, 1, 12, "burnish coats")
    require_range(sheen, 0, 10, "sheen score")
    if verdict == "mirror" and sheen < 8:
        raise ValidationError(
            "a mirror verdict with a sheen score under 8 contradicts"
            " itself; score what the tile actually shows"
        )
    if verdict in ("cracked", "peeled") and coats < 2:
        raise ValidationError(
            "one thin coat does not crack or peel from thickness;"
            " check whether the tile was burnished too dry instead"
        )
    rank = cone_rank(cone)
    tested_on = parse_date(on, "tested on")
    with store.write(actor, "terrasig.burnish", "sig_batch"):
        batch = get_batch(store, ref)
        if batch["status"] not in ("ready", "exhausted"):
            raise TransitionError(
                f"sig batch {batch['code']} is {batch['status']};"
                " burnish tests use ready sig"
            )
        cursor = store.conn.execute(
            "INSERT INTO sig_burnish_tests (batch_id, coats, sheen, cone,"
            " cone_rank, verdict, tested_on, note, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                batch["id"],
                coats,
                sheen,
                cone.strip(),
                rank,
                verdict,
                tested_on.isoformat(),
                note.strip(),
                now_iso(),
            ),
        )
        test_id = int(cursor.lastrowid or 0)
    row = store.one(
        "SELECT t.*, b.code AS batch_code, b.colour FROM sig_burnish_tests t"
        " JOIN sig_batches b ON b.id = t.batch_id WHERE t.id = ?",
        (test_id,),
    )
    if row is None:  # pragma: no cover - row was just written
        raise NotFoundError("burnish test vanished")
    return row


def list_burnish_tests(store: Store, ref: str | int) -> list[dict[str, Any]]:
    batch = get_batch(store, ref)
    return store.all(
        "SELECT t.*, b.code AS batch_code, b.colour FROM sig_burnish_tests t"
        " JOIN sig_batches b ON b.id = t.batch_id WHERE t.batch_id = ?"
        " ORDER BY t.sheen DESC, t.tested_on",
        (batch["id"],),
    )


def spoil_batch(
    store: Store, actor: str, ref: str | int, *, reason: str = ""
) -> dict[str, Any]:
    """Mark a batch spoiled (mould, contamination) or discarded."""
    with store.write(actor, "terrasig.spoil", "sig_batch"):
        batch = get_batch(store, ref)
        if batch["status"] in ("exhausted", "spoiled", "discarded"):
            raise TransitionError(
                f"sig batch {batch['code']} is already {batch['status']}"
            )
        status = "spoiled" if reason.strip() else "discarded"
        update_row(
            store,
            "sig_batches",
            int(batch["id"]),
            {"status": status, "remaining_ml": 0},
            _BATCH_COLUMNS,
        )
    return get_batch(store, ref)


def terrasig_attention(store: Store, *, on: str | date) -> list[dict[str, Any]]:
    today = parse_date(on, "attention on")
    attention = []
    for batch in list_batches(store):
        if batch["status"] in ("exhausted", "spoiled", "discarded"):
            continue
        reasons = []
        age_days = (today - parse_date(str(batch["mixed_on"]))).days
        if batch["status"] == "mixed" and age_days > 2:
            reasons.append("mixed_not_yet_siphoned")
        if batch["status"] == "settling":
            if age_days > 14:
                reasons.append("settling_over_two_weeks_mould_risk")
            elif int(batch["siphons"]) >= MIN_SIPHONS:
                reasons.append("both_layers_taken_ready_to_finish")
            else:
                reasons.append("settling_in_progress")
        if batch["status"] == "ready":
            if int(batch["tests"]) == 0:
                reasons.append("ready_never_burnish_tested")
            if batch["yield_ml"] and int(batch["remaining_ml"]) * 10 < int(
                batch["yield_ml"]
            ):
                reasons.append("nearly_exhausted")
            ready_on = batch.get("ready_on")
            if ready_on and (today - parse_date(str(ready_on))).days > 180:
                reasons.append("ready_over_six_months_stir_and_retest")
        if reasons:
            attention.append({**batch, "reasons": reasons})
    return attention


def terrasig_report(store: Store) -> dict[str, Any]:
    rows = store.all(
        "SELECT clay_name, colour, COUNT(*) AS batches,"
        " COALESCE(SUM(yield_ml), 0) AS yield_ml,"
        " COALESCE(SUM(remaining_ml), 0) AS remaining_ml,"
        " COALESCE(SUM(water_ml + diluted_ml), 0) AS suspension_ml"
        " FROM sig_batches GROUP BY clay_name, colour"
        " ORDER BY clay_name, colour"
    )
    clays = [
        {
            **row,
            "yield_pct": (
                round(100 * int(row["yield_ml"]) / int(row["suspension_ml"]))
                if int(row["suspension_ml"]) and int(row["yield_ml"])
                else None
            ),
        }
        for row in rows
    ]
    verdicts = store.all(
        "SELECT verdict, COUNT(*) AS tests, ROUND(AVG(sheen), 1) AS avg_sheen"
        " FROM sig_burnish_tests GROUP BY verdict ORDER BY tests DESC, verdict"
    )
    warnings = [
        f"{c['clay_name']} ({c['colour']}) yields only {c['yield_pct']}% sig;"
        " mix a larger bucket or accept a thinner cut"
        for c in clays
        if c["yield_pct"] is not None and int(c["yield_pct"]) < 20
    ]
    return {"clays": clays, "verdicts": verdicts, "warnings": warnings}


def terrasig_summary(store: Store, *, on: str | date) -> dict[str, Any]:
    batches = list_batches(store)
    return {
        "batches": len(batches),
        "ready": sum(1 for b in batches if b["status"] == "ready"),
        "settling": sum(1 for b in batches if b["status"] == "settling"),
        "remaining_ml": sum(int(b["remaining_ml"]) for b in batches),
        "attention": [str(b["code"]) for b in terrasig_attention(store, on=on)],
    }
