"""Quality grading tests: flaws, markdowns, food demotion, sale gates."""

from __future__ import annotations

import pytest
from helpers import (
    ACTOR,
    make_store,
    seed_clay,
    seed_glaze,
    seed_glazed_piece,
    seed_member,
    seed_piece,
)

from kilnly import grading, pieces, sales
from kilnly.cli import main
from kilnly.errors import (
    CompatibilityError,
    ConflictError,
    NotFoundError,
    TransitionError,
    ValidationError,
)
from kilnly.store import Store


def finished(store: Store, code: str, price_cents: int = 12000) -> dict:
    seed_glazed_piece(store, code=code)
    pieces.advance(store, ACTOR, code, "glaze-fire", on="2026-03-15")
    return pieces.advance(
        store, ACTOR, code, "finish", on="2026-03-16", price_cents=price_cents
    )


def seeded() -> Store:
    store = make_store()
    seed_member(store)
    seed_clay(store)
    seed_glaze(store)
    sales.add_venue(store, ACTOR, code="GAL", name="Riverside Gallery", commission=40.0)
    return store


def flaw(kind: str, severity: str = "minor", location: str = "outside") -> dict:
    return {"kind": kind, "severity": severity, "location": location}


def test_grade_thresholds_and_points() -> None:
    assert grading.grade_for([], food_ware=True)["grade"] == "first"
    # Minor outside = 1 point; minor on the foot still counts 1.
    second = grading.grade_for(
        [flaw("kiln_mark"), flaw("stilt_mark", location="foot")], food_ware=False
    )
    assert second["points"] == 2
    assert second["grade"] == "second"
    # Moderate inside (4) + moderate rim (4) = 8 -> third.
    third = grading.grade_for(
        [flaw("crazing", "moderate", "inside"), flaw("chip", "moderate", "rim")],
        food_ware=False,
    )
    assert third["points"] == 8
    assert third["grade"] == "third"
    # Two major glaze faults pass the third ceiling.
    reject = grading.grade_for(
        [flaw("crawling", "major", "inside"), flaw("blistering", "major")],
        food_ware=False,
    )
    assert reject["grade"] == "reject"
    # Major structural damage rejects on its own.
    structural = grading.grade_for([flaw("s_crack", "major", "base")], food_ware=False)
    assert structural["grade"] == "reject"
    assert "structural" in structural["reasons"][0]
    assert grading.adjusted_price_cents(12000, "second") == 9000
    assert grading.adjusted_price_cents(12000, "third") == 6000
    assert grading.adjusted_price_cents(12000, "reject") == 0
    with pytest.raises(ValidationError, match="flaw kind"):
        grading.parse_flaw("sparkles:minor:outside")
    with pytest.raises(ValidationError, match="flaw must look"):
        grading.parse_flaw("crazing:minor:inside:extra")
    assert grading.parse_flaw("crazing") == {
        "kind": "crazing",
        "severity": "minor",
        "location": "outside",
    }


def test_inspection_marks_down_and_demotes_food_ware() -> None:
    store = seeded()
    finished(store, "P1")
    row = grading.inspect_piece(
        store,
        ACTOR,
        code="Q1",
        piece_ref="P1",
        flaws=[flaw("crazing", "moderate", "inside")],
        inspector="Maya",
        on="2026-03-17",
    )
    assert row["grade"] == "second"
    assert row["base_price_cents"] == 12000
    assert row["adjusted_price_cents"] == 9000
    assert row["price_applied"] == 1
    assert row["food_safe_after"] == 0
    piece = pieces.get_piece(store, "P1")
    assert piece["price_cents"] == 9000
    assert piece["food_ware"] == 0
    # A second cannot be priced back up at the counter or the gallery.
    with pytest.raises(ConflictError, match="graded price caps"):
        sales.record_sale(
            store, ACTOR, piece_ref="P1", buyer="Walk-in", price_cents=12000
        )
    with pytest.raises(ConflictError, match="graded price caps"):
        sales.consign_piece(
            store, ACTOR, piece_ref="P1", venue_ref="GAL", asking_cents=10000
        )
    sale = sales.record_sale(
        store, ACTOR, piece_ref="P1", buyer="Walk-in", on="2026-03-20"
    )
    assert sale["list_cents"] == 9000


def test_reject_cannot_sell_and_break_disposition() -> None:
    store = seeded()
    finished(store, "P1")
    row = grading.inspect_piece(
        store,
        ACTOR,
        code="Q1",
        piece_ref="P1",
        flaws=[flaw("dunting", "major", "whole")],
        on="2026-03-17",
    )
    assert row["grade"] == "reject"
    assert pieces.get_piece(store, "P1")["price_cents"] == 0
    with pytest.raises(ConflictError, match="rejects are refired or broken"):
        sales.record_sale(
            store, ACTOR, piece_ref="P1", buyer="Walk-in", price_cents=100
        )
    with pytest.raises(TransitionError, match="cannot be accepted"):
        grading.disposition(store, ACTOR, "Q1", action="accept")
    with pytest.raises(CompatibilityError, match="cannot"):
        grading.disposition(store, ACTOR, "Q1", action="refire")
    with pytest.raises(ValidationError, match="needs a note"):
        grading.disposition(store, ACTOR, "Q1", action="break")
    broken = grading.disposition(
        store, ACTOR, "Q1", action="break", note="dunted through", on="2026-03-18"
    )
    assert broken["disposition"] == "broken"
    assert pieces.get_piece(store, "P1")["status"] == "broken"
    with pytest.raises(TransitionError, match="already broken"):
        grading.disposition(store, ACTOR, "Q1", action="accept")


def test_refire_disposition_and_reinspection_restores_price() -> None:
    store = seeded()
    finished(store, "P1")
    row = grading.inspect_piece(
        store,
        ACTOR,
        code="Q1",
        piece_ref="P1",
        flaws=[flaw("crawling", "moderate", "outside")],
        on="2026-03-17",
    )
    assert row["grade"] == "second"
    assert row["refireable"] == 1
    refired = grading.disposition(store, ACTOR, "Q1", action="refire", on="2026-03-18")
    assert refired["disposition"] == "refire"
    piece = pieces.get_piece(store, "P1")
    assert piece["status"] == "glazed"
    assert piece["price_cents"] == 12000
    pieces.advance(store, ACTOR, "P1", "glaze-fire", on="2026-03-25")
    pieces.advance(store, ACTOR, "P1", "finish", on="2026-03-26")
    clean = grading.inspect_piece(
        store, ACTOR, code="Q2", piece_ref="P1", on="2026-03-27"
    )
    assert clean["grade"] == "first"
    assert clean["base_price_cents"] == 12000
    assert pieces.get_piece(store, "P1")["price_cents"] == 12000
    accepted = grading.disposition(store, ACTOR, "Q2", action="accept", on="2026-03-27")
    assert accepted["disposition"] == "accepted"
    history = grading.list_inspections(store, piece_ref="P1", include_superseded=True)
    assert [r["code"] for r in history] == ["Q1", "Q2"]


def test_reinspection_supersedes_and_reports() -> None:
    store = seeded()
    finished(store, "P1")
    finished(store, "P2")
    finished(store, "P3")
    grading.inspect_piece(
        store,
        ACTOR,
        code="Q1",
        piece_ref="P1",
        flaws=[flaw("kiln_mark")],
        on="2026-03-17",
    )
    again = grading.inspect_piece(
        store, ACTOR, code="Q2", piece_ref="P1", on="2026-03-18"
    )
    assert again["grade"] == "first"
    # Base price survives the earlier markdown.
    assert again["base_price_cents"] == 12000
    assert grading.get_inspection(store, "Q1")["disposition"] == "superseded"
    grading.inspect_piece(
        store,
        ACTOR,
        code="Q3",
        piece_ref="P2",
        flaws=[flaw("pinholing", "moderate", "inside")],
        on="2026-03-18",
    )
    assert [p["code"] for p in grading.uninspected_finished(store)] == ["P3"]
    seconds = grading.seconds_inventory(store)
    assert [r["piece_code"] for r in seconds] == ["P2"]
    report = grading.flaw_report(store)
    assert report["by_kind"]["pinholing"]["flaws"] == 1
    assert report["by_glaze"]["TENMOKU"]["flaws"] == 1
    assert report["by_clay"]["STONE6"]["inspections_with_flaws"] == 1
    summary = grading.grading_summary(store)
    assert summary["by_grade"] == {"first": 1, "second": 1}
    assert summary["seconds_value_cents"] == 9000
    assert summary["uninspected_finished"] == 1
    assert summary["food_ware_demoted"] == 1
    assert (
        grading.latest_for_piece(store, int(pieces.get_piece(store, "P3")["id"]))
        is None
    )


def test_inspection_guards() -> None:
    store = seeded()
    seed_piece(store, code="GREEN")
    with pytest.raises(TransitionError, match="only glaze-fired or finished"):
        grading.inspect_piece(store, ACTOR, code="Q1", piece_ref="GREEN")
    finished(store, "P1")
    grading.inspect_piece(store, ACTOR, code="Q1", piece_ref="P1")
    with pytest.raises(ConflictError, match="already exists"):
        grading.inspect_piece(store, ACTOR, code="Q1", piece_ref="P1")
    with pytest.raises(NotFoundError, match="not found"):
        grading.get_inspection(store, "NOPE")
    with pytest.raises(ValidationError, match="base price"):
        grading.inspect_piece(
            store, ACTOR, code="Q2", piece_ref="P1", base_price_cents=-5
        )
    with pytest.raises(ValidationError, match="grade"):
        grading.list_inspections(store, grade="perfect")


def test_quality_cli(tmp_path, capsys) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "kilnly.db")
    base = ["--db", db, "--actor", "tester"]
    assert main(base + ["init"]) == 0
    assert main(base + ["member", "add", "M1", "--name", "Maya"]) == 0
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
                "--food",
                "--on",
                "2026-03-01",
            ]
        )
        == 0
    )
    # Unglazed greenware cannot be graded: exit 1, typed error.
    assert main(base + ["quality", "inspect", "Q1", "--piece", "P1"]) == 1
    capsys.readouterr()
    assert main(base + ["quality", "summary"]) == 0
    assert "0 inspections" in capsys.readouterr().out
    assert main(base + ["--json", "quality", "uninspected"]) == 0
    assert "[]" in capsys.readouterr().out


def test_quality_cli_full_flow(tmp_path, capsys) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "kilnly.db")
    with Store(db) as store:
        seed_member(store)
        seed_clay(store)
        seed_glaze(store)
        finished(store, "P1")
        finished(store, "P2")
    base = ["--db", db, "--actor", "tester"]
    assert (
        main(
            base
            + [
                "quality",
                "inspect",
                "Q1",
                "--piece",
                "P1",
                "--flaw",
                "crazing:moderate:inside",
                "--on",
                "2026-03-17",
            ]
        )
        == 0
    )
    out = capsys.readouterr().out
    assert "second" in out and "not food ware" in out
    assert main(base + ["quality", "show", "Q1"]) == 0
    assert main(base + ["quality", "list", "--grade", "second"]) == 0
    assert main(base + ["quality", "piece", "P1"]) == 0
    assert main(base + ["quality", "piece", "P2"]) == 2  # not inspected yet
    capsys.readouterr()
    assert main(base + ["quality", "seconds"]) == 0
    assert "P1" in capsys.readouterr().out
    assert main(base + ["quality", "uninspected"]) == 0
    assert "P2" in capsys.readouterr().out
    assert main(base + ["quality", "flaws"]) == 0
    assert "crazing" in capsys.readouterr().out
    assert main(base + ["quality", "disposition", "Q1", "--action", "accept"]) == 0
    assert main(base + ["--json", "quality", "summary"]) == 0
    assert '"seconds_on_shelf": 1' in capsys.readouterr().out
