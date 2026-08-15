"""Clay lab tests: shrinkage and absorption bars per clay batch.

Clay arrives in batches, and a batch is not the clay body on the
label until a test bar proves it. Each batch sits ``pending``
until the lab decides; ware may only be thrown from an
``accepted`` batch (enforced in ``pieces.add_piece``).

- A test bar is measured wet, dry and fired. Drying shrinkage is
  wet-to-dry, firing shrinkage dry-to-fired, total wet-to-fired,
  each as exact tenths of a percent. Absorption is the fired
  bar's weight gain after soaking over its dry weight — the
  vitrification check.
- The verdict compares total shrinkage against the clay body's
  spec within a tolerance (default one percentage point) and
  absorption against spec plus tolerance (default half a point;
  lower absorption is more vitrified, never a failure). A bar
  fired outside the clay's cone range fails on that alone: the
  numbers describe a firing the studio will not repeat.
- A failing bar quarantines its batch on the spot — including a
  batch already accepted, which is how a bad retest recalls clay
  mid-bag. A passing retest returns a quarantined batch to
  ``pending``; acceptance always needs the latest bar to pass,
  rejection needs a note and is final.
- Trend reports average shrinkage and absorption per clay over
  time and measure drift from the first bar, so a supplier
  quietly changing a body shows up before the ware does.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Any

from . import clays, members
from .errors import (
    ConflictError,
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .store import (
    Store,
    aggregates_by_parent,
    grouped_rows,
    lookup_code_or_id,
    rows_by_id,
)
from .values import (
    cone_rank,
    now_iso,
    parse_date,
    require_code,
    require_range,
    require_text,
)

BATCH_STATUSES = ("pending", "quarantined", "accepted", "rejected")
VERDICTS = ("pass", "fail")
DEFAULT_SHRINKAGE_TOLERANCE_TENTHS = 10  # 1.0 percentage point
DEFAULT_ABSORPTION_TOLERANCE_TENTHS = 5  # 0.5 percentage point


def percent_tenths(part: int, base: int) -> int:
    """Exact tenths of a percent, rounded half up."""
    if base <= 0:
        raise ValidationError("measurement base must be positive")
    return (part * 1000 + base // 2) // base


def shrinkage_tenths(wet: int, dry: int, fired: int) -> dict[str, int]:
    return {
        "drying": percent_tenths(wet - dry, wet),
        "firing": percent_tenths(dry - fired, dry),
        "total": percent_tenths(wet - fired, wet),
    }


def absorption_tenths(dry_weight: int, saturated_weight: int) -> int:
    return percent_tenths(saturated_weight - dry_weight, dry_weight)


def verdict_for(
    clay: dict[str, Any],
    *,
    cone: str,
    total_shrinkage_tenths: int,
    absorption: int,
    shrinkage_tolerance_tenths: int = DEFAULT_SHRINKAGE_TOLERANCE_TENTHS,
    absorption_tolerance_tenths: int = DEFAULT_ABSORPTION_TOLERANCE_TENTHS,
) -> tuple[str, list[str]]:
    reasons: list[str] = []
    if not clays.covers_cone(clay, cone):
        reasons.append("cone_outside_clay_range")
    spec = int(clay["shrinkage_tenths"])
    if abs(total_shrinkage_tenths - spec) > shrinkage_tolerance_tenths:
        reasons.append("shrinkage_out_of_spec")
    if absorption > int(clay["absorption_tenths"]) + absorption_tolerance_tenths:
        reasons.append("absorption_high")
    return ("fail" if reasons else "pass"), reasons


def _decorate_batch(
    row: dict[str, Any],
    clay_code: Any,
    tests: list[dict[str, Any]],
    pieces_thrown: int,
) -> dict[str, Any]:
    return {
        **row,
        "clay_code": clay_code,
        "tests": tests,
        "latest_verdict": tests[-1]["verdict"] if tests else None,
        "usable": row["status"] == "accepted",
        "pieces_thrown": pieces_thrown,
    }


def _decorate_batch_rows(
    store: Store, rows: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    if not rows:
        return []
    clay_rows = rows_by_id(store, "clays", [int(row["clay_id"]) for row in rows])
    tests = grouped_rows(
        store,
        "lab_tests",
        "batch_id",
        [int(row["id"]) for row in rows],
        frozenset({"batch_id"}),
    )
    for group in tests.values():
        group.sort(key=lambda t: (str(t["tested_on"]), int(t["id"])))
    thrown = aggregates_by_parent(
        store,
        "pieces",
        "clay_batch_id",
        {"n": "COUNT(*)"},
        [int(row["id"]) for row in rows],
        allowed_columns=frozenset({"clay_batch_id"}),
    )
    return [
        _decorate_batch(
            row,
            clay_rows[int(row["clay_id"])]["code"],
            tests[int(row["id"])],
            int(thrown[int(row["id"])]["n"]) if int(row["id"]) in thrown else 0,
        )
        for row in rows
    ]


def get_batch(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "clay_batches", ref)
    if row is None:
        raise NotFoundError(f"clay batch not found: {ref}")
    return _decorate_batch_rows(store, [row])[0]


def list_batches(
    store: Store, *, status: str = "", clay_ref: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        if status not in BATCH_STATUSES:
            raise ValidationError(
                f"batch status must be one of {', '.join(BATCH_STATUSES)}"
            )
        clauses.append("status = ?")
        params.append(status)
    if clay_ref:
        clauses.append("clay_id = ?")
        params.append(int(clays.get_clay(store, clay_ref)["id"]))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM clay_batches{where} ORDER BY received_on, id",  # noqa: S608
        tuple(params),
    )
    return _decorate_batch_rows(store, rows)


def add_batch(
    store: Store,
    actor: str,
    *,
    code: str,
    clay_ref: str | int,
    supplier_lot: str = "",
    quantity_kg_tenths: int = 0,
    on: str | date | None = None,
    notes: str = "",
) -> dict[str, Any]:
    code = require_code(code, "batch code")
    if quantity_kg_tenths < 0:
        raise ValidationError("quantity must not be negative")
    received = parse_date(on, "received date") if on else date.today()
    try:
        with store.write(actor, "lab.batch_add", "clay_batch", detail={"code": code}):
            clay = clays.get_clay(store, clay_ref)
            if clay["status"] != "active":
                raise TransitionError(
                    f"clay {clay['code']} is discontinued; no new batches"
                )
            cursor = store.conn.execute(
                "INSERT INTO clay_batches (code, clay_id, supplier_lot,"
                " quantity_kg_tenths, status, received_on, notes, created_at)"
                " VALUES (?, ?, ?, ?, 'pending', ?, ?, ?)",
                (
                    code,
                    clay["id"],
                    supplier_lot.strip(),
                    quantity_kg_tenths,
                    received.isoformat(),
                    notes.strip(),
                    now_iso(),
                ),
            )
            batch_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(exc, f"batch code already exists: {code}") from exc
    return get_batch(store, batch_id)


def _decorate_test(
    row: dict[str, Any], batch: dict[str, Any], clay: dict[str, Any]
) -> dict[str, Any]:
    return {
        **row,
        "batch_code": batch["code"],
        "clay_code": clay["code"],
        "spec_shrinkage_tenths": clay["shrinkage_tenths"],
        "spec_absorption_tenths": clay["absorption_tenths"],
        "reasons_list": [r for r in str(row["reasons"]).split(",") if r],
    }


def _decorate_test_rows(
    store: Store, rows: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    if not rows:
        return []
    batch_rows = rows_by_id(
        store, "clay_batches", [int(row["batch_id"]) for row in rows]
    )
    clay_rows = rows_by_id(store, "clays", [int(row["clay_id"]) for row in rows])
    return [
        _decorate_test(
            row,
            batch_rows[int(row["batch_id"])],
            clay_rows[int(row["clay_id"])],
        )
        for row in rows
    ]


def get_test(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "lab_tests", ref)
    if row is None:
        raise NotFoundError(f"lab test not found: {ref}")
    return _decorate_test_rows(store, [row])[0]


def list_tests(
    store: Store, *, clay_ref: str = "", batch_ref: str = "", verdict: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if clay_ref:
        clauses.append("clay_id = ?")
        params.append(int(clays.get_clay(store, clay_ref)["id"]))
    if batch_ref:
        clauses.append("batch_id = ?")
        params.append(int(get_batch(store, batch_ref)["id"]))
    if verdict:
        if verdict not in VERDICTS:
            raise ValidationError(f"verdict must be one of {', '.join(VERDICTS)}")
        clauses.append("verdict = ?")
        params.append(verdict)
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM lab_tests{where} ORDER BY tested_on, id",  # noqa: S608
        tuple(params),
    )
    return _decorate_test_rows(store, rows)


def record_test(
    store: Store,
    actor: str,
    *,
    code: str,
    batch_ref: str | int,
    tester_ref: str | int,
    cone: str,
    wet_tenths_mm: int,
    dry_tenths_mm: int,
    fired_tenths_mm: int,
    dry_weight_tenths_g: int,
    saturated_weight_tenths_g: int,
    shrinkage_tolerance_tenths: int = DEFAULT_SHRINKAGE_TOLERANCE_TENTHS,
    absorption_tolerance_tenths: int = DEFAULT_ABSORPTION_TOLERANCE_TENTHS,
    on: str | date | None = None,
    notes: str = "",
) -> dict[str, Any]:
    code = require_code(code, "test code")
    rank = cone_rank(cone)
    require_range(shrinkage_tolerance_tenths, 0, 100, "shrinkage tolerance")
    require_range(absorption_tolerance_tenths, 0, 100, "absorption tolerance")
    if not (wet_tenths_mm >= dry_tenths_mm >= fired_tenths_mm > 0):
        raise ValidationError(
            "bar lengths must shrink wet >= dry >= fired, all positive"
        )
    if dry_weight_tenths_g <= 0 or saturated_weight_tenths_g < dry_weight_tenths_g:
        raise ValidationError(
            "saturated weight must be at least the dry weight, both positive"
        )
    tested = parse_date(on, "test date") if on else date.today()
    shrink = shrinkage_tenths(wet_tenths_mm, dry_tenths_mm, fired_tenths_mm)
    absorption = absorption_tenths(dry_weight_tenths_g, saturated_weight_tenths_g)
    try:
        with store.write(actor, "lab.test", "lab_test", detail={"code": code}):
            batch = get_batch(store, batch_ref)
            if batch["status"] == "rejected":
                raise TransitionError(
                    f"batch {batch['code']} is rejected; it takes no more bars"
                )
            tester = members.require_active(store, tester_ref)
            clay = clays.get_clay(store, int(batch["clay_id"]))
            verdict, reasons = verdict_for(
                clay,
                cone=cone,
                total_shrinkage_tenths=shrink["total"],
                absorption=absorption,
                shrinkage_tolerance_tenths=shrinkage_tolerance_tenths,
                absorption_tolerance_tenths=absorption_tolerance_tenths,
            )
            cursor = store.conn.execute(
                "INSERT INTO lab_tests (code, batch_id, clay_id, tester_id,"
                " cone, cone_rank, wet_tenths_mm, dry_tenths_mm,"
                " fired_tenths_mm, dry_weight_tenths_g,"
                " saturated_weight_tenths_g, drying_shrinkage_tenths,"
                " firing_shrinkage_tenths, total_shrinkage_tenths,"
                " absorption_tenths, shrinkage_tolerance_tenths,"
                " absorption_tolerance_tenths, verdict, reasons, tested_on,"
                " notes, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?,"
                " ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    code,
                    batch["id"],
                    clay["id"],
                    tester["id"],
                    cone.strip(),
                    rank,
                    wet_tenths_mm,
                    dry_tenths_mm,
                    fired_tenths_mm,
                    dry_weight_tenths_g,
                    saturated_weight_tenths_g,
                    shrink["drying"],
                    shrink["firing"],
                    shrink["total"],
                    absorption,
                    shrinkage_tolerance_tenths,
                    absorption_tolerance_tenths,
                    verdict,
                    ",".join(reasons),
                    tested.isoformat(),
                    notes.strip(),
                    now_iso(),
                ),
            )
            test_id = int(cursor.lastrowid or 0)
            if verdict == "fail" and batch["status"] != "quarantined":
                store.conn.execute(
                    "UPDATE clay_batches SET status = 'quarantined' WHERE id = ?",
                    (batch["id"],),
                )
            elif verdict == "pass" and batch["status"] == "quarantined":
                store.conn.execute(
                    "UPDATE clay_batches SET status = 'pending' WHERE id = ?",
                    (batch["id"],),
                )
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(exc, f"test code already exists: {code}") from exc
    result = get_test(store, test_id)
    result["batch_status"] = get_batch(store, int(batch["id"]))["status"]
    return result


def accept_batch(
    store: Store, actor: str, ref: str | int, *, on: str | date | None = None
) -> dict[str, Any]:
    when = parse_date(on, "decision date") if on else date.today()
    with store.write(actor, "lab.accept", "clay_batch"):
        batch = get_batch(store, ref)
        if batch["status"] == "accepted":
            raise TransitionError(f"batch {batch['code']} is already accepted")
        if batch["status"] == "rejected":
            raise TransitionError(
                f"batch {batch['code']} is rejected; rejection is final"
            )
        if not batch["tests"]:
            raise TransitionError(
                f"batch {batch['code']} has no test bar; the lab decides"
                " on measurements, not labels"
            )
        if batch["latest_verdict"] != "pass":
            raise ConflictError(
                f"latest bar for batch {batch['code']} failed;"
                " a passing retest comes before acceptance"
            )
        store.conn.execute(
            "UPDATE clay_batches SET status = 'accepted', decided_on = ?"
            " WHERE id = ?",
            (when.isoformat(), batch["id"]),
        )
    return get_batch(store, int(batch["id"]))


def reject_batch(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    note: str,
    on: str | date | None = None,
) -> dict[str, Any]:
    note = require_text(note, "rejection note")
    when = parse_date(on, "decision date") if on else date.today()
    with store.write(actor, "lab.reject", "clay_batch"):
        batch = get_batch(store, ref)
        if batch["status"] == "rejected":
            raise TransitionError(f"batch {batch['code']} is already rejected")
        if batch["status"] == "accepted" and batch["latest_verdict"] == "pass":
            raise TransitionError(
                f"batch {batch['code']} is accepted on a passing bar;"
                " a failing retest quarantines it before rejection"
            )
        store.conn.execute(
            "UPDATE clay_batches SET status = 'rejected', decided_on = ?,"
            " decision_note = ? WHERE id = ?",
            (when.isoformat(), note, batch["id"]),
        )
    return get_batch(store, int(batch["id"]))


def require_usable_batch(
    store: Store, batch_ref: str | int, clay_id: int
) -> dict[str, Any]:
    """Gate for throwing ware: accepted batch of the right clay."""
    batch = get_batch(store, batch_ref)
    if int(batch["clay_id"]) != clay_id:
        raise ConflictError(
            f"batch {batch['code']} is {batch['clay_code']},"
            " not the clay this piece is thrown from"
        )
    if batch["status"] != "accepted":
        raise TransitionError(
            f"batch {batch['code']} is {batch['status']};"
            " only accepted clay goes on the wheel"
        )
    return batch


# ----------------------------------------------------------------- reports


def pending_decisions(
    store: Store, *, on: str | date | None = None
) -> list[dict[str, Any]]:
    when = parse_date(on, "report date") if on else date.today()
    rows = []
    for batch in list_batches(store):
        if batch["status"] not in ("pending", "quarantined"):
            continue
        rows.append(
            {
                "batch_code": batch["code"],
                "clay_code": batch["clay_code"],
                "status": batch["status"],
                "received_on": batch["received_on"],
                "age_days": (when - parse_date(str(batch["received_on"]))).days,
                "tests": len(batch["tests"]),
                "latest_verdict": batch["latest_verdict"],
                "quantity_kg_tenths": batch["quantity_kg_tenths"],
            }
        )
    return sorted(rows, key=lambda row: -int(row["age_days"]))


def flagged_clays(store: Store) -> list[dict[str, Any]]:
    """Clays with quarantined or rejected batches still on site."""
    rows = []
    for clay in clays.list_clays(store):
        batches = list_batches(store, clay_ref=str(clay["code"]))
        quarantined = [b for b in batches if b["status"] == "quarantined"]
        rejected = [b for b in batches if b["status"] == "rejected"]
        if quarantined or rejected:
            rows.append(
                {
                    "clay_code": clay["code"],
                    "quarantined_batches": [b["code"] for b in quarantined],
                    "rejected_batches": [b["code"] for b in rejected],
                    "accepted_batches": sum(
                        1 for b in batches if b["status"] == "accepted"
                    ),
                }
            )
    return rows


def trend(store: Store, clay_ref: str | int) -> dict[str, Any]:
    clay = clays.get_clay(store, clay_ref)
    tests = list_tests(store, clay_ref=str(clay["code"]))
    batches = list_batches(store, clay_ref=str(clay["code"]))
    by_status: dict[str, int] = {}
    for batch in batches:
        by_status[str(batch["status"])] = by_status.get(str(batch["status"]), 0) + 1
    if not tests:
        return {
            "clay_code": clay["code"],
            "tests": 0,
            "spec_shrinkage_tenths": clay["shrinkage_tenths"],
            "spec_absorption_tenths": clay["absorption_tenths"],
            "batches_by_status": by_status,
            "series": [],
        }
    totals = [int(t["total_shrinkage_tenths"]) for t in tests]
    absorptions = [int(t["absorption_tenths"]) for t in tests]
    passes = sum(1 for t in tests if t["verdict"] == "pass")
    return {
        "clay_code": clay["code"],
        "tests": len(tests),
        "passes": passes,
        "pass_rate_tenths": percent_tenths(passes, len(tests)),
        "spec_shrinkage_tenths": clay["shrinkage_tenths"],
        "spec_absorption_tenths": clay["absorption_tenths"],
        "avg_total_shrinkage_tenths": sum(totals) // len(totals),
        "avg_absorption_tenths": sum(absorptions) // len(absorptions),
        "shrinkage_drift_tenths": totals[-1] - totals[0],
        "absorption_drift_tenths": absorptions[-1] - absorptions[0],
        "latest_verdict": tests[-1]["verdict"],
        "batches_by_status": by_status,
        "series": [
            {
                "test_code": t["code"],
                "batch_code": t["batch_code"],
                "tested_on": t["tested_on"],
                "cone": t["cone"],
                "total_shrinkage_tenths": t["total_shrinkage_tenths"],
                "absorption_tenths": t["absorption_tenths"],
                "verdict": t["verdict"],
            }
            for t in tests
        ],
    }


def lab_summary(store: Store, *, on: str | date | None = None) -> dict[str, Any]:
    batches = list_batches(store)
    tests = list_tests(store)
    by_status: dict[str, int] = {}
    for batch in batches:
        by_status[str(batch["status"])] = by_status.get(str(batch["status"]), 0) + 1
    passes = sum(1 for t in tests if t["verdict"] == "pass")
    return {
        "batches": len(batches),
        "batches_by_status": by_status,
        "tests": len(tests),
        "passes": passes,
        "fails": len(tests) - passes,
        "pass_rate_tenths": percent_tenths(passes, len(tests)) if tests else 0,
        "pending_decisions": len(pending_decisions(store, on=on)),
        "flagged_clays": len(flagged_clays(store)),
        "accepted_kg_tenths": sum(
            int(b["quantity_kg_tenths"]) for b in batches if b["status"] == "accepted"
        ),
    }
