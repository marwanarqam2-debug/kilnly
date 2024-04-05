"""Joining and assembly: moisture, clay match and slow drying."""

from __future__ import annotations

import pytest
from helpers import ACTOR, make_store, seed_clay, seed_member, seed_piece

from kilnly import assembly, pieces
from kilnly.cli import main
from kilnly.errors import ConflictError, NotFoundError, TransitionError, ValidationError
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store, "M1", name="Maya")
    seed_clay(store)
    seed_clay(store, code="PORC", name="Porcelain")
    seed_piece(store, code="P1")  # thrown, thickness 6
    return store


def plan(store: Store, code: str = "J1", **kw: object) -> dict:
    fields: dict[str, object] = {
        "piece_ref": "P1",
        "part_kind": "handle",
        "part_clay_ref": "STONE6",
        "body_moisture": 18.5,
        "part_moisture": 17.0,
        "planned_on": "2026-03-02",
    }
    fields.update(kw)
    return assembly.plan_job(store, ACTOR, code=code, **fields)  # type: ignore[arg-type]


def test_plan_rules() -> None:
    store = seeded()
    job = plan(store)
    assert job["moisture_gap_tenths"] == 15
    assert job["wrap_days_required"] == 2  # 1 + 6//6
    with pytest.raises(ConflictError, match="open handle"):
        plan(store, code="J2")
    with pytest.raises(ValidationError, match="shrink at different rates"):
        plan(store, code="J3", part_kind="spout", part_clay_ref="PORC")
    with pytest.raises(ValidationError, match="over 3.0%"):
        plan(store, code="J4", part_kind="spout", part_moisture=14.0)
    with pytest.raises(ValidationError, match="slip alone"):
        plan(store, code="J5", part_kind="spout", method="slip_only")
    ok = plan(
        store, code="J6", part_kind="spout", method="slip_only", part_moisture=18.0
    )
    assert ok["method"] == "slip_only"
    with pytest.raises(ValidationError, match="part kind"):
        plan(store, code="J7", part_kind="wing")
    with pytest.raises(NotFoundError):
        assembly.get_job(store, "NOPE")


def test_leather_hard_gate() -> None:
    store = seeded()
    pieces.advance(store, ACTOR, "P1", "dry", on="2026-03-03")
    with pytest.raises(ValidationError, match="leather-hard"):
        plan(store)


def test_join_wrap_inspect_sound() -> None:
    store = seeded()
    plan(store)
    with pytest.raises(ValidationError, match="predate"):
        assembly.join_job(store, ACTOR, "J1", on="2026-03-01")
    assembly.join_job(store, ACTOR, "J1", on="2026-03-02")
    with pytest.raises(TransitionError, match="cannot join"):
        assembly.join_job(store, ACTOR, "J1", on="2026-03-02")
    wrapped = assembly.wrap_job(store, ACTOR, "J1", on="2026-03-02")
    assert wrapped["unwrap_on"] == "2026-03-04"
    assert assembly.due_unwraps(store, on="2026-03-03") == []
    assert len(assembly.due_unwraps(store, on="2026-03-04")) == 1
    with pytest.raises(ValidationError, match="unwrap no earlier"):
        assembly.inspect_job(store, ACTOR, "J1", on="2026-03-03")
    done = assembly.inspect_job(store, ACTOR, "J1", on="2026-03-04", crack_mm=0)
    assert done["status"] == "complete"
    assert done["outcome"] == "sound"
    state = assembly.piece_assembly(store, "P1")
    assert state["ready_to_dry"] is True
    assert state["open_jobs"] == []


def test_hairline_and_cracked_outcomes() -> None:
    store = seeded()
    plan(store, code="J1", part_kind="handle")
    plan(store, code="J2", part_kind="foot", part_moisture=15.6)
    for code in ("J1", "J2"):
        assembly.join_job(store, ACTOR, code, on="2026-03-02")
        assembly.wrap_job(store, ACTOR, code, on="2026-03-02")
    hair = assembly.inspect_job(store, ACTOR, "J1", on="2026-03-05", crack_mm=6)
    assert hair["outcome"] == "hairline"
    assert hair["status"] == "complete"
    bad = assembly.inspect_job(store, ACTOR, "J2", on="2026-03-05", crack_mm=40)
    assert bad["outcome"] == "cracked"
    assert bad["status"] == "failed"
    report = assembly.assembly_report(store)
    assert report["overall"]["inspected"] == 2
    assert report["overall"]["failed"] == 1
    assert report["hairlines"] == 1
    assert report["by_part_kind"]["foot"]["failure_pct"] == 100
    assert report["mean_gap_failed_tenths"] == 29
    state = assembly.piece_assembly(store, "P1")
    assert state["failed_jobs"] == ["J2"]


def test_cancel_and_lists() -> None:
    store = seeded()
    plan(store)
    with pytest.raises(ValidationError, match="reason"):
        assembly.cancel_job(store, ACTOR, "J1", reason="")
    row = assembly.cancel_job(store, ACTOR, "J1", reason="handle pulled too thin")
    assert row["status"] == "cancelled"
    # A cancelled job frees the part kind for a fresh plan.
    plan(store, code="J2")
    assert len(assembly.list_jobs(store, status="planned")) == 1
    assert len(assembly.list_jobs(store, piece_ref="P1")) == 2
    assert len(assembly.list_jobs(store, part_kind="handle")) == 2
    with pytest.raises(TransitionError, match="inspection"):
        assembly.inspect_job(store, ACTOR, "J2", on="2026-03-09")


def test_assembly_cli(tmp_path) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "k.db")
    base = ["--db", db, "--actor", "maya"]
    assert (
        main(base + ["member", "add", "M1", "--name", "Maya", "--joined", "2026-01-05"])
        == 0
    )
    assert (
        main(
            base
            + [
                "clay",
                "add",
                "STONE6",
                "--name",
                "Stoneware",
                "--cone-min",
                "5",
                "--cone-max",
                "6",
                "--shrinkage",
                "12.5",
                "--absorption",
                "1.5",
            ]
        )
        == 0
    )
    assert (
        main(
            base
            + [
                "piece",
                "add",
                "P1",
                "--member",
                "M1",
                "--clay",
                "STONE6",
                "--form",
                "mug",
                "--on",
                "2026-03-01",
            ]
        )
        == 0
    )
    assert (
        main(
            base
            + [
                "assembly",
                "plan",
                "J1",
                "--piece",
                "P1",
                "--part-kind",
                "handle",
                "--part-clay",
                "STONE6",
                "--body-moisture",
                "18.5",
                "--part-moisture",
                "17.0",
                "--planned-on",
                "2026-03-02",
            ]
        )
        == 0
    )
    assert main(base + ["assembly", "join", "J1", "--on", "2026-03-02"]) == 0
    assert main(base + ["assembly", "wrap", "J1", "--on", "2026-03-02"]) == 0
    assert main(base + ["assembly", "due", "--on", "2026-03-10"]) == 0
    assert main(base + ["assembly", "inspect", "J1", "--on", "2026-03-10"]) == 0
    assert main(base + ["assembly", "piece", "--piece", "P1"]) == 0
    assert main(base + ["assembly", "list"]) == 0
    assert main(base + ["assembly", "report"]) == 0
