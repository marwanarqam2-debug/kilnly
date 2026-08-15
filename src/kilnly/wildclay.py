"""Wild clay: dug batches from permission to approved studio clay.

A dug clay is not a clay body until it has been processed and
proved. Each batch records where it came from, who dug it, and
the landowner permission it was dug under -- collection after
the permission expires is refused at registration. Processing
walks soak -> levigate -> sieve -> dry -> wedge, each step
weighing what went in and what came out so the yield (and where
the stones, roots and sand went) is arithmetic, not memory.
Sieving names its mesh; a coarse mesh leaves a gritty body.

Proof is test bars: shrinkage, absorption and the cone they were
fired to, with bloating and cracking flags. A batch can be
approved for studio use only after sieving and drying, with at
least two test bars at different cones, a passing bar (shrinkage
at most 15%, absorption 0.5-8%, no bloating or cracking), and a
passed contaminant screen -- dug clay near roads or old industry
can carry lead. Approved clay is drawn down by weight until the
batch is exhausted; rejected batches keep their evidence.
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
from .store import (
    Store,
    aggregates_by_parent,
    grouped_rows,
    lookup_code_or_id,
    rows_by_id,
    update_row,
)
from .values import (
    cone_rank,
    now_iso,
    parse_date,
    require_choice,
    require_code,
    require_range,
)

STATUSES = ("collected", "processing", "testing", "approved", "rejected", "exhausted")
STEPS = ("soak", "levigate", "sieve", "dry", "wedge")
STEP_ORDER = {step: index for index, step in enumerate(STEPS)}
SCREENS = ("not_done", "passed", "failed")
MAX_SHRINKAGE_TENTHS = 150
MIN_ABSORPTION_TENTHS = 5
MAX_ABSORPTION_TENTHS = 80
_BATCH_COLUMNS = frozenset({"status", "contaminant_screen", "reject_reason"})


def _steps(store: Store, batch_id: int) -> list[dict[str, Any]]:
    return store.all(
        "SELECT * FROM wild_clay_steps WHERE batch_id = ? ORDER BY id",
        (batch_id,),
    )


def _tests(store: Store, batch_id: int) -> list[dict[str, Any]]:
    return store.all(
        "SELECT * FROM wild_clay_tests WHERE batch_id = ? ORDER BY cone_rank, id",
        (batch_id,),
    )


def _draws(store: Store, batch_id: int) -> list[dict[str, Any]]:
    return store.all(
        "SELECT d.*, m.code AS member_code FROM wild_clay_draws d"
        " JOIN members m ON m.id = d.member_id"
        " WHERE d.batch_id = ? ORDER BY d.drawn_on, d.id",
        (batch_id,),
    )


def _passing(test: dict[str, Any]) -> bool:
    return (
        int(test["shrinkage_tenths"]) <= MAX_SHRINKAGE_TENTHS
        and MIN_ABSORPTION_TENTHS
        <= int(test["absorption_tenths"])
        <= MAX_ABSORPTION_TENTHS
        and not test["bloated"]
        and not test["cracked"]
    )


def _decorate(
    row: dict[str, Any],
    collector_code: Any,
    steps: list[dict[str, Any]],
    tests: list[dict[str, Any]],
    drawn: dict[str, Any] | None,
) -> dict[str, Any]:
    processed = int(steps[-1]["output_tenths_kg"]) if steps else 0
    drawn_tenths = int((drawn or {}).get("drawn") or 0)
    return {
        **row,
        "collector_code": collector_code,
        "steps_done": [str(s["step"]) for s in steps],
        "processed_tenths_kg": processed,
        "yield_pct": (
            round(100 * processed / int(row["raw_tenths_kg"])) if processed else None
        ),
        "tests": len(tests),
        "passing_tests": sum(1 for t in tests if _passing(t)),
        "drawn_tenths_kg": drawn_tenths,
        "available_tenths_kg": max(processed - drawn_tenths, 0),
    }


def _decorate_rows(store: Store, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    ids = [int(row["id"]) for row in rows]
    member_rows = rows_by_id(
        store, "members", [int(r["collector_member_id"]) for r in rows]
    )
    steps = grouped_rows(
        store, "wild_clay_steps", "batch_id", ids, frozenset({"batch_id"})
    )
    raw_tests = grouped_rows(
        store, "wild_clay_tests", "batch_id", ids, frozenset({"batch_id"})
    )
    # _tests orders by cone_rank, id; grouped_rows orders by id.
    tests = {
        batch_id: sorted(batch_tests, key=lambda t: (int(t["cone_rank"]), int(t["id"])))
        for batch_id, batch_tests in raw_tests.items()
    }
    drawn = aggregates_by_parent(
        store,
        "wild_clay_draws",
        "batch_id",
        {"drawn": "COALESCE(SUM(amount_tenths_kg), 0)"},
        ids,
        allowed_columns=frozenset({"batch_id"}),
    )
    return [
        _decorate(
            row,
            member_rows[int(row["collector_member_id"])]["code"],
            steps[int(row["id"])],
            tests[int(row["id"])],
            drawn.get(int(row["id"])),
        )
        for row in rows
    ]


def get_batch(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "wild_clay_batches", ref)
    if row is None:
        raise NotFoundError(f"wild clay batch not found: {ref}")
    return _decorate_rows(store, [row])[0]


def list_batches(store: Store, *, status: str = "") -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, STATUSES, "wild clay status"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM wild_clay_batches{where} ORDER BY collected_on, code",  # noqa: S608
        tuple(params),
    )
    return _decorate_rows(store, rows)


def add_batch(
    store: Store,
    actor: str,
    *,
    code: str,
    source_name: str,
    collector_ref: str | int,
    collected_on: str | date,
    permission_expires_on: str | date,
    raw_tenths_kg: int,
    location: str = "",
    raw_colour: str = "",
    note: str = "",
) -> dict[str, Any]:
    code = require_code(code, "wild clay batch code")
    if not source_name.strip():
        raise ValidationError("source name is required")
    require_range(raw_tenths_kg, 1, 100000, "raw tenths of kg")
    collected = parse_date(collected_on, "collected on")
    permission = parse_date(permission_expires_on, "permission expires on")
    if collected > permission:
        raise ValidationError(
            f"collected {collected.isoformat()} after the digging"
            f" permission expired {permission.isoformat()}"
        )
    try:
        with store.write(
            actor, "wildclay.add", "wild_clay_batch", detail={"code": code}
        ):
            collector = members.require_active(store, collector_ref)
            cursor = store.conn.execute(
                "INSERT INTO wild_clay_batches (code, source_name, location,"
                " collector_member_id, collected_on, permission_expires_on,"
                " raw_tenths_kg, raw_colour, status, contaminant_screen,"
                " note, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?,"
                " 'collected', 'not_done', ?, ?)",
                (
                    code,
                    source_name.strip(),
                    location.strip(),
                    collector["id"],
                    collected.isoformat(),
                    permission.isoformat(),
                    raw_tenths_kg,
                    raw_colour.strip(),
                    note.strip(),
                    now_iso(),
                ),
            )
            batch_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"wild clay batch code already exists: {code}"
        ) from exc
    return get_batch(store, batch_id)


def record_step(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    step: str,
    on: str | date,
    input_tenths_kg: int,
    output_tenths_kg: int,
    mesh: int | None = None,
    note: str = "",
) -> dict[str, Any]:
    step = require_choice(step, STEPS, "processing step")
    require_range(input_tenths_kg, 1, 100000, "input tenths of kg")
    require_range(output_tenths_kg, 0, 100000, "output tenths of kg")
    if output_tenths_kg > input_tenths_kg:
        raise ValidationError("a processing step cannot create clay")
    if step == "sieve":
        if mesh is None:
            raise ValidationError("sieving must name its mesh")
        require_range(mesh, 20, 200, "sieve mesh")
    elif mesh is not None:
        raise ValidationError("only the sieve step takes a mesh")
    stepped = parse_date(on, "step on")
    with store.write(actor, "wildclay.step", "wild_clay_step"):
        batch = get_batch(store, ref)
        if batch["status"] not in ("collected", "processing"):
            raise TransitionError(
                f"batch {batch['code']} is {batch['status']};"
                " processing steps are closed"
            )
        if stepped.isoformat() < str(batch["collected_on"]):
            raise ValidationError("a step cannot predate collection")
        done = [str(s) for s in batch["steps_done"]]
        if done and STEP_ORDER[step] < STEP_ORDER[done[-1]]:
            raise ValidationError(
                f"steps run soak -> levigate -> sieve -> dry -> wedge;"
                f" {step} after {done[-1]} goes backwards"
            )
        if not done and step != "soak":
            raise ValidationError("processing starts with soaking the dug clay")
        if step in ("dry", "wedge") and "sieve" not in done:
            raise ValidationError(f"{step} before sieving leaves the grit in")
        if done and input_tenths_kg > int(batch["processed_tenths_kg"]):
            raise ValidationError(
                f"input {input_tenths_kg} exceeds the"
                f" {batch['processed_tenths_kg']} tenths kg the last"
                " step produced"
            )
        cursor = store.conn.execute(
            "INSERT INTO wild_clay_steps (batch_id, step, step_on,"
            " input_tenths_kg, output_tenths_kg, mesh, note, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                batch["id"],
                step,
                stepped.isoformat(),
                input_tenths_kg,
                output_tenths_kg,
                mesh,
                note.strip(),
                now_iso(),
            ),
        )
        step_id = int(cursor.lastrowid or 0)
        new_status = "testing" if step == "wedge" else "processing"
        update_row(
            store,
            "wild_clay_batches",
            int(batch["id"]),
            {"status": new_status},
            _BATCH_COLUMNS,
        )
    row = store.one("SELECT * FROM wild_clay_steps WHERE id = ?", (step_id,))
    if row is None:  # pragma: no cover - just inserted
        raise NotFoundError("step vanished")
    return {**row, "batch_code": batch["code"]}


def record_screen(
    store: Store, actor: str, ref: str | int, *, result: str
) -> dict[str, Any]:
    result = require_choice(result, SCREENS[1:], "contaminant screen")
    with store.write(actor, "wildclay.screen", "wild_clay_batch"):
        batch = get_batch(store, ref)
        if batch["status"] in ("approved", "rejected", "exhausted"):
            raise TransitionError(
                f"batch {batch['code']} is {batch['status']};"
                " its screen result is settled"
            )
        update_row(
            store,
            "wild_clay_batches",
            int(batch["id"]),
            {"contaminant_screen": result},
            _BATCH_COLUMNS,
        )
    return get_batch(store, ref)


def record_test(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    cone: str,
    shrinkage_tenths: int,
    absorption_tenths: int,
    fired_colour: str = "",
    bloated: bool = False,
    cracked: bool = False,
    on: str | date,
) -> dict[str, Any]:
    rank = cone_rank(cone)
    require_range(shrinkage_tenths, 0, 400, "shrinkage tenths of a percent")
    require_range(absorption_tenths, 0, 400, "absorption tenths of a percent")
    tested = parse_date(on, "tested on")
    with store.write(actor, "wildclay.test", "wild_clay_test"):
        batch = get_batch(store, ref)
        if batch["status"] not in ("processing", "testing"):
            raise TransitionError(
                f"batch {batch['code']} is {batch['status']}; test bars"
                " come from processed clay"
            )
        if "sieve" not in batch["steps_done"]:
            raise ValidationError(
                "test bars from unsieved clay prove nothing about the" " processed body"
            )
        cursor = store.conn.execute(
            "INSERT INTO wild_clay_tests (batch_id, cone, cone_rank,"
            " shrinkage_tenths, absorption_tenths, fired_colour, bloated,"
            " cracked, tested_on, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                batch["id"],
                cone.strip(),
                rank,
                shrinkage_tenths,
                absorption_tenths,
                fired_colour.strip(),
                1 if bloated else 0,
                1 if cracked else 0,
                tested.isoformat(),
                now_iso(),
            ),
        )
        test_id = int(cursor.lastrowid or 0)
    row = store.one("SELECT * FROM wild_clay_tests WHERE id = ?", (test_id,))
    if row is None:  # pragma: no cover - just inserted
        raise NotFoundError("test vanished")
    return {**row, "batch_code": batch["code"], "passing": _passing(row)}


def approve_batch(store: Store, actor: str, ref: str | int) -> dict[str, Any]:
    with store.write(actor, "wildclay.approve", "wild_clay_batch"):
        batch = get_batch(store, ref)
        if batch["status"] != "testing":
            raise TransitionError(
                f"batch {batch['code']} is {batch['status']}; approval"
                " follows wedging into the testing stage"
            )
        if batch["contaminant_screen"] != "passed":
            raise ValidationError(
                "contaminant screen has not passed; dug clay can carry"
                " lead and must be screened before studio use"
            )
        tests = _tests(store, int(batch["id"]))
        cones = {int(t["cone_rank"]) for t in tests}
        if len(cones) < 2:
            raise ValidationError("approval needs test bars at two different cones")
        if not any(_passing(t) for t in tests):
            raise ValidationError(
                "no passing test bar: shrinkage at most 15%, absorption"
                " 0.5-8%, no bloating or cracking"
            )
        update_row(
            store,
            "wild_clay_batches",
            int(batch["id"]),
            {"status": "approved"},
            _BATCH_COLUMNS,
        )
    return get_batch(store, ref)


def reject_batch(
    store: Store, actor: str, ref: str | int, *, reason: str
) -> dict[str, Any]:
    if not reason.strip():
        raise ValidationError("a rejection reason is required")
    with store.write(actor, "wildclay.reject", "wild_clay_batch"):
        batch = get_batch(store, ref)
        if batch["status"] in ("approved", "rejected", "exhausted"):
            raise TransitionError(
                f"batch {batch['code']} is {batch['status']};"
                " it cannot be rejected now"
            )
        update_row(
            store,
            "wild_clay_batches",
            int(batch["id"]),
            {"status": "rejected", "reject_reason": reason.strip()},
            _BATCH_COLUMNS,
        )
    return get_batch(store, ref)


def draw_clay(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    member_ref: str | int,
    amount_tenths_kg: int,
    on: str | date,
    purpose: str = "",
) -> dict[str, Any]:
    require_range(amount_tenths_kg, 1, 100000, "draw tenths of kg")
    drawn_on = parse_date(on, "drawn on")
    with store.write(actor, "wildclay.draw", "wild_clay_draw"):
        batch = get_batch(store, ref)
        if batch["status"] != "approved":
            raise TransitionError(
                f"batch {batch['code']} is {batch['status']}; only"
                " approved wild clay is drawn for use"
            )
        member = members.require_active(store, member_ref)
        if amount_tenths_kg > int(batch["available_tenths_kg"]):
            raise ValidationError(
                f"batch {batch['code']} has"
                f" {batch['available_tenths_kg']} tenths kg available;"
                f" {amount_tenths_kg} requested"
            )
        cursor = store.conn.execute(
            "INSERT INTO wild_clay_draws (batch_id, member_id,"
            " amount_tenths_kg, drawn_on, purpose, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (
                batch["id"],
                member["id"],
                amount_tenths_kg,
                drawn_on.isoformat(),
                purpose.strip(),
                now_iso(),
            ),
        )
        draw_id = int(cursor.lastrowid or 0)
        if amount_tenths_kg == int(batch["available_tenths_kg"]):
            update_row(
                store,
                "wild_clay_batches",
                int(batch["id"]),
                {"status": "exhausted"},
                _BATCH_COLUMNS,
            )
    row = store.one("SELECT * FROM wild_clay_draws WHERE id = ?", (draw_id,))
    if row is None:  # pragma: no cover - just inserted
        raise NotFoundError("draw vanished")
    return {
        **row,
        "batch_code": batch["code"],
        "member_code": member["code"],
        "available_tenths_kg": get_batch(store, ref)["available_tenths_kg"],
    }


def batch_history(store: Store, ref: str | int) -> dict[str, Any]:
    batch = get_batch(store, ref)
    return {
        "batch": batch,
        "steps": _steps(store, int(batch["id"])),
        "tests": [
            {**t, "passing": _passing(t)} for t in _tests(store, int(batch["id"]))
        ],
        "draws": _draws(store, int(batch["id"])),
    }


def wildclay_attention(store: Store, *, on: str | date) -> list[dict[str, Any]]:
    today = parse_date(on, "attention on")
    attention = []
    for batch in list_batches(store):
        reasons = []
        if batch["status"] in ("collected", "processing"):
            collected = parse_date(str(batch["collected_on"]))
            if (today - collected).days > 60:
                reasons.append("stuck_processing")
        if batch["status"] == "testing":
            if batch["contaminant_screen"] == "not_done":
                reasons.append("screen_not_done")
            if batch["contaminant_screen"] == "failed":
                reasons.append("screen_failed")
            if int(batch["tests"]) < 2:
                reasons.append("needs_test_bars")
        if batch["status"] == "approved" and int(batch["available_tenths_kg"]) <= 50:
            reasons.append("low_stock")
        if reasons:
            attention.append({**batch, "reasons": reasons})
    return attention


def wildclay_report(store: Store) -> dict[str, Any]:
    batches = list_batches(store)
    raw_tests = grouped_rows(
        store,
        "wild_clay_tests",
        "batch_id",
        [int(batch["id"]) for batch in batches],
        frozenset({"batch_id"}),
    )
    sources = []
    for batch in batches:
        tests = sorted(
            raw_tests[int(batch["id"])],
            key=lambda t: (int(t["cone_rank"]), int(t["id"])),
        )
        sources.append(
            {
                "batch_code": batch["code"],
                "source_name": batch["source_name"],
                "status": batch["status"],
                "raw_tenths_kg": batch["raw_tenths_kg"],
                "processed_tenths_kg": batch["processed_tenths_kg"],
                "yield_pct": batch["yield_pct"],
                "tests": len(tests),
                "passing_tests": sum(1 for t in tests if _passing(t)),
                "mean_shrinkage_tenths": (
                    round(sum(int(t["shrinkage_tenths"]) for t in tests) / len(tests))
                    if tests
                    else None
                ),
                "available_tenths_kg": batch["available_tenths_kg"],
            }
        )
    warnings = [
        f"{s['batch_code']} yielded only {s['yield_pct']}% usable clay;"
        " the dig site is mostly stone and root"
        for s in sources
        if s["yield_pct"] is not None and int(s["yield_pct"]) < 40
    ]
    return {"batches": sources, "warnings": warnings}


def wildclay_summary(store: Store, *, on: str | date) -> dict[str, Any]:
    batches = list_batches(store)
    by_status = {
        status: sum(1 for b in batches if b["status"] == status)
        for status in STATUSES
        if any(b["status"] == status for b in batches)
    }
    return {
        "batches": len(batches),
        "by_status": by_status,
        "available_tenths_kg": sum(
            int(b["available_tenths_kg"]) for b in batches if b["status"] == "approved"
        ),
        "attention": [str(b["code"]) for b in wildclay_attention(store, on=on)],
    }
