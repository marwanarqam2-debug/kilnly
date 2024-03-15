"""Repeat production series: tolerance verdicts and yield."""

from __future__ import annotations

import pytest
from helpers import ACTOR, make_store, seed_clay, seed_member, seed_piece

from kilnly import series
from kilnly.cli import main
from kilnly.errors import ConflictError, NotFoundError, TransitionError, ValidationError
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store, "M1", name="Maya")
    seed_member(store, "M2", name="Omar")
    seed_clay(store)  # shrinkage 12.5%
    return store


def plan(store: Store, code: str = "MUGS40", **kw: object) -> dict:
    fields: dict[str, object] = {
        "member_ref": "M1",
        "clay_ref": "STONE6",
        "form": "mug",
        "target_count": 3,
        "target_height_mm": 95,
        "target_diameter_mm": 85,
        "target_weight_grams": 350,
        "tolerance_pct": 5,
        "started_on": "2026-03-01",
        "due_on": "2026-03-20",
    }
    fields.update(kw)
    return series.add_run(store, ACTOR, code=code, **fields)  # type: ignore[arg-type]


def test_wet_size_derives_from_shrinkage() -> None:
    store = seeded()
    run = plan(store)
    # 95 / 0.875 = 108.57 -> 109; 85/0.875=97.1; 350/0.875=400.
    assert run["wet_height_mm"] == 109
    assert run["wet_diameter_mm"] == 97
    assert run["wet_weight_grams"] == 400
    assert run["status"] == "planned"


def test_run_validation() -> None:
    store = seeded()
    with pytest.raises(ValidationError, match="target count"):
        plan(store, target_count=1)
    with pytest.raises(ValidationError, match="tolerance"):
        plan(store, tolerance_pct=25)
    with pytest.raises(ValidationError, match="due before"):
        plan(store, due_on="2026-02-01")
    with pytest.raises(ValidationError, match="form"):
        plan(store, form="spaceship")
    plan(store)
    with pytest.raises(ConflictError, match="already exists"):
        plan(store)
    with pytest.raises(NotFoundError):
        series.get_run(store, "NOPE")


def test_piece_entry_rules() -> None:
    store = seeded()
    plan(store)
    seed_piece(store, code="P1")
    seed_piece(store, code="P2", member_ref="M2")
    seed_piece(store, code="P3", form="bowl")
    with pytest.raises(TransitionError, match="throwing or trimming"):
        series.add_piece_to_run(store, ACTOR, "MUGS40", piece_ref="P1")
    series.start_run(store, ACTOR, "MUGS40")
    with pytest.raises(ValidationError, match="belongs to"):
        series.add_piece_to_run(store, ACTOR, "MUGS40", piece_ref="P2")
    with pytest.raises(ValidationError, match="is a bowl"):
        series.add_piece_to_run(store, ACTOR, "MUGS40", piece_ref="P3")
    entry = series.add_piece_to_run(store, ACTOR, "MUGS40", piece_ref="P1")
    assert entry["verdict"] == "pending"
    plan(store, code="OTHER")
    series.start_run(store, ACTOR, "OTHER")
    with pytest.raises(ConflictError, match="another run"):
        series.add_piece_to_run(store, ACTOR, "OTHER", piece_ref="P1")


def test_measure_verdicts_and_completion() -> None:
    store = seeded()
    plan(store)
    series.start_run(store, ACTOR, "MUGS40")
    for i in range(1, 6):
        seed_piece(store, code=f"P{i}")
        series.add_piece_to_run(store, ACTOR, "MUGS40", piece_ref=f"P{i}")
    series.begin_trimming(store, ACTOR, "MUGS40")
    ok = series.measure_piece(
        store,
        ACTOR,
        "MUGS40",
        piece_ref="P1",
        height_mm=96,
        diameter_mm=84,
        weight_grams=355,
    )
    assert ok["verdict"] == "pass"
    over = series.measure_piece(
        store,
        ACTOR,
        "MUGS40",
        piece_ref="P2",
        height_mm=110,
        diameter_mm=85,
        weight_grams=350,
    )
    assert over["verdict"] == "oversize"
    under = series.measure_piece(
        store,
        ACTOR,
        "MUGS40",
        piece_ref="P3",
        height_mm=80,
        diameter_mm=85,
        weight_grams=350,
    )
    assert under["verdict"] == "undersize"
    mixed = series.measure_piece(
        store,
        ACTOR,
        "MUGS40",
        piece_ref="P4",
        height_mm=110,
        diameter_mm=70,
        weight_grams=350,
    )
    assert mixed["verdict"] == "mixed"
    with pytest.raises(ValidationError, match="still to make"):
        series.complete_run(store, ACTOR, "MUGS40", on="2026-03-10")
    series.measure_piece(
        store,
        ACTOR,
        "MUGS40",
        piece_ref="P5",
        height_mm=95,
        diameter_mm=85,
        weight_grams=350,
    )
    seed_piece(store, code="P6")
    series.add_piece_to_run(store, ACTOR, "MUGS40", piece_ref="P6")
    series.measure_piece(
        store,
        ACTOR,
        "MUGS40",
        piece_ref="P6",
        height_mm=94,
        diameter_mm=86,
        weight_grams=345,
    )
    report = series.complete_run(store, ACTOR, "MUGS40", on="2026-03-12")
    assert report["status"] == "complete"
    assert report["passing"] == 3
    assert report["yield_pct"] == 50
    assert report["remaining"] == 0
    with pytest.raises(TransitionError, match="measuring is closed"):
        series.measure_piece(
            store,
            ACTOR,
            "MUGS40",
            piece_ref="P1",
            height_mm=95,
            diameter_mm=85,
            weight_grams=350,
        )


def test_report_warnings_and_abandon() -> None:
    store = seeded()
    plan(store, due_on="2026-03-05")
    series.start_run(store, ACTOR, "MUGS40")
    for i in range(1, 6):
        seed_piece(store, code=f"P{i}")
        series.add_piece_to_run(store, ACTOR, "MUGS40", piece_ref=f"P{i}")
        series.measure_piece(
            store,
            ACTOR,
            "MUGS40",
            piece_ref=f"P{i}",
            height_mm=115,
            diameter_mm=85,
            weight_grams=350,
        )
    report = series.run_report(store, "MUGS40", on="2026-03-10")
    assert report["yield_pct"] == 0
    assert any("yield" in w for w in report["warnings"])
    assert any("oversize" in w for w in report["warnings"])
    assert any("past due" in w for w in report["warnings"])
    assert report["mean_height_deviation_mm"] == 20
    with pytest.raises(ValidationError, match="reason"):
        series.abandon_run(store, ACTOR, "MUGS40", on="2026-03-11", reason=" ")
    row = series.abandon_run(
        store, ACTOR, "MUGS40", on="2026-03-11", reason="cafe cancelled"
    )
    assert row["status"] == "abandoned"
    summary = series.series_summary(store)
    assert summary["runs"] == 1
    assert summary["pieces_entered"] == 5
    assert summary["open_runs"] == []
    assert series.list_runs(store, status="abandoned")[0]["code"] == "MUGS40"
    assert series.list_runs(store, member_ref="M1")


def test_trimming_needs_pieces() -> None:
    store = seeded()
    plan(store)
    series.start_run(store, ACTOR, "MUGS40")
    with pytest.raises(ValidationError, match="nothing thrown"):
        series.begin_trimming(store, ACTOR, "MUGS40")
    with pytest.raises(TransitionError, match="cannot start"):
        series.start_run(store, ACTOR, "MUGS40")


def test_series_cli(tmp_path) -> None:  # type: ignore[no-untyped-def]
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
                "series",
                "add",
                "MUGS",
                "--member",
                "M1",
                "--clay",
                "STONE6",
                "--form",
                "mug",
                "--target-count",
                "10",
                "--target-height-mm",
                "95",
                "--target-diameter-mm",
                "85",
                "--target-weight-grams",
                "350",
                "--started-on",
                "2026-03-01",
            ]
        )
        == 0
    )
    assert main(base + ["series", "start", "MUGS"]) == 0
    assert main(base + ["series", "show", "MUGS"]) == 0
    assert main(base + ["series", "list"]) == 0
    assert main(base + ["series", "report", "MUGS"]) == 0
    assert main(base + ["series", "summary"]) == 0
