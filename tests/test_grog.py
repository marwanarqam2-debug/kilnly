"""Grog: source honesty, grading mass balance and issue stock."""

from __future__ import annotations

import pytest
from helpers import ACTOR, make_store, seed_member

from kilnly import grog
from kilnly.cli import main
from kilnly.errors import ConflictError, NotFoundError, TransitionError, ValidationError
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store, "M1", name="Maya")
    grog.add_grog_batch(
        store,
        ACTOR,
        code="GROG1",
        name="Bisque scrap, jaw crushed",
        source="bisque_scrap",
        fired_cone=6,
        input_kg_tenths=1000,
        crusher="jaw",
        food_safe=True,
        acquired_on="2026-01-10",
    )
    return store


def grade(store: Store, **overrides) -> dict:  # type: ignore[no-untyped-def]
    fields = {
        "member_ref": "M1",
        "mesh": "medium",
        "output_kg_tenths": 400,
        "on": "2026-03-01",
    }
    fields.update(overrides)
    return grog.record_grading(store, ACTOR, "GROG1", **fields)


def issue(store: Store, **overrides) -> dict:  # type: ignore[no-untyped-def]
    fields = {
        "on": "2026-03-05",
        "mesh": "medium",
        "kg_tenths": 100,
        "purpose": "body_blend",
    }
    fields.update(overrides)
    return grog.issue_grog(store, ACTOR, "GROG1", **fields)


def test_grog_registration() -> None:
    store = seeded()
    row = grog.get_grog(store, "GROG1")
    assert row["status"] == "active"
    assert row["food_safe"] is True
    assert row["graded_kg_tenths"] == 0
    assert row["stock_kg_tenths"] == 0
    assert row["mesh_stock_kg_tenths"] == {
        "coarse": 0,
        "medium": 0,
        "fine": 0,
        "dust": 0,
    }
    with pytest.raises(ValidationError, match="food-safe"):
        grog.add_grog_batch(
            store,
            ACTOR,
            code="GLAZY",
            name="Glaze scrap",
            source="glaze_scrap",
            fired_cone=6,
            input_kg_tenths=500,
            crusher="hammer",
            food_safe=True,
        )
    with pytest.raises(ValidationError, match="arrives crushed"):
        grog.add_grog_batch(
            store,
            ACTOR,
            code="BOUGHT",
            name="Bought grog",
            source="purchased",
            fired_cone=10,
            input_kg_tenths=500,
            crusher="jaw",
        )
    with pytest.raises(ValidationError, match="does not crush itself"):
        grog.add_grog_batch(
            store,
            ACTOR,
            code="MAGIC",
            name="Self crushing",
            source="waster",
            fired_cone=6,
            input_kg_tenths=500,
            crusher="none",
        )
    with pytest.raises(ValidationError, match="crushed by hand"):
        grog.add_grog_batch(
            store,
            ACTOR,
            code="STRONG",
            name="Hand crushed mountain",
            source="bisque_scrap",
            fired_cone=6,
            input_kg_tenths=900,
            crusher="hand",
        )
    with pytest.raises(ValidationError, match="fired cone"):
        grog.add_grog_batch(
            store,
            ACTOR,
            code="HOT",
            name="Too hot",
            source="bisque_scrap",
            fired_cone=15,
            input_kg_tenths=500,
            crusher="jaw",
        )
    with pytest.raises(ValidationError, match="input kg tenths"):
        grog.add_grog_batch(
            store,
            ACTOR,
            code="TINY",
            name="Too small",
            source="bisque_scrap",
            fired_cone=6,
            input_kg_tenths=5,
            crusher="jaw",
        )
    bought = grog.add_grog_batch(
        store,
        ACTOR,
        code="BOUGHT",
        name="Bought grog",
        source="purchased",
        fired_cone=10,
        input_kg_tenths=500,
        crusher="none",
        food_safe=True,
    )
    assert bought["crusher"] == "none"
    with pytest.raises(ConflictError, match="already exists"):
        grog.add_grog_batch(
            store,
            ACTOR,
            code="GROG1",
            name="Again",
            source="bisque_scrap",
            fired_cone=6,
            input_kg_tenths=500,
            crusher="jaw",
        )
    with pytest.raises(NotFoundError):
        grog.get_grog(store, "NOPE")


def test_expected_yield() -> None:
    expected = grog.expected_yield(input_kg_tenths=1000, source="bisque_scrap")
    assert expected["yield_pct"] == 85
    assert expected["expected_usable_kg"] == 85.0
    assert expected["dust_loss_kg"] == 15.0
    glaze = grog.expected_yield(input_kg_tenths=1000, source="glaze_scrap")
    assert glaze["expected_usable_kg_tenths"] == 750
    bought = grog.expected_yield(input_kg_tenths=500, source="purchased")
    assert bought["yield_pct"] == 98
    assert bought["dust_loss_kg_tenths"] == 10
    waster = grog.expected_yield(input_kg_tenths=1000, source="waster")
    assert waster["expected_usable_kg"] == 80.0
    with pytest.raises(ValidationError, match="grog source"):
        grog.expected_yield(input_kg_tenths=1000, source="floor_sweepings")


def test_grading_mass_balance() -> None:
    store = seeded()
    row = grade(store)
    assert row["mesh"] == "medium"
    assert row["kg_tenths"] == 400
    batch = grog.get_grog(store, "GROG1")
    assert batch["graded_kg_tenths"] == 400
    assert batch["graded_pct"] == 40
    assert batch["status"] == "active"
    with pytest.raises(ValidationError, match="cannot exceed"):
        grade(store, mesh="coarse", output_kg_tenths=700)
    with pytest.raises(ValidationError, match="over-crushing"):
        grade(store, mesh="dust", output_kg_tenths=450)
    grade(store, mesh="dust", output_kg_tenths=350)
    assert grog.get_grog(store, "GROG1")["dust_pct"] == 35
    with pytest.raises(ValidationError, match="over-crushing"):
        grade(store, mesh="dust", output_kg_tenths=100)
    grade(store, mesh="coarse", output_kg_tenths=200)
    batch = grog.get_grog(store, "GROG1")
    assert batch["graded_kg_tenths"] == 950
    assert batch["status"] == "graded"
    grade(store, mesh="fine", output_kg_tenths=40)
    assert grog.get_grog(store, "GROG1")["graded_pct"] == 99
    with pytest.raises(TransitionError, match="fully"):
        grade(store, mesh="fine", output_kg_tenths=10)
    assert len(grog.list_gradings(store, "GROG1")) == 4
    assert len(grog.list_gradings(store, "GROG1", mesh="dust")) == 1
    assert grog.list_gradings(store, "GROG1", mesh="fine")[0]["kg_tenths"] == 40


def test_issue_stock_rules() -> None:
    store = seeded()
    grade(store, mesh="coarse", output_kg_tenths=300)
    grade(store, mesh="medium", output_kg_tenths=300)
    grade(store, mesh="fine", output_kg_tenths=200)
    with pytest.raises(ValidationError, match="exceeds"):
        issue(store, mesh="coarse", kg_tenths=400)
    with pytest.raises(ValidationError, match="thermal shock"):
        issue(store, mesh="fine", kg_tenths=50, purpose="raku")
    with pytest.raises(ValidationError, match="thermal shock"):
        issue(store, mesh="dust", kg_tenths=50, purpose="raku")
    row = issue(store, mesh="coarse", kg_tenths=100, purpose="raku")
    assert row["purpose"] == "raku"
    batch = grog.get_grog(store, "GROG1")
    assert batch["issued_kg_tenths"] == 100
    assert batch["stock_kg_tenths"] == 700
    assert batch["mesh_stock_kg_tenths"]["coarse"] == 200
    issue(store, mesh="coarse", kg_tenths=200, purpose="sculpture")
    issue(store, mesh="medium", kg_tenths=300)
    issue(store, mesh="fine", kg_tenths=200, purpose="tiles")
    batch = grog.get_grog(store, "GROG1")
    assert batch["status"] == "depleted"
    assert batch["stock_kg_tenths"] == 0
    with pytest.raises(TransitionError, match="depleted"):
        issue(store, kg_tenths=10)
    with pytest.raises(TransitionError, match="depleted"):
        grade(store, mesh="fine", output_kg_tenths=10)
    assert len(grog.list_issues(store, "GROG1")) == 4
    assert len(grog.list_issues(store, "GROG1", purpose="raku")) == 1


def test_status_rules() -> None:
    store = seeded()
    with pytest.raises(TransitionError, match="graded status starts"):
        grog.set_grog_status(store, ACTOR, "GROG1", status="graded")
    grade(store, output_kg_tenths=600)
    with pytest.raises(TransitionError, match="bin is empty"):
        grog.set_grog_status(store, ACTOR, "GROG1", status="depleted")
    grog.set_grog_status(store, ACTOR, "GROG1", status="retired")
    with pytest.raises(TransitionError, match="retirement"):
        grog.set_grog_status(store, ACTOR, "GROG1", status="active")
    with pytest.raises(TransitionError, match="retired"):
        grade(store, output_kg_tenths=100)
    with pytest.raises(TransitionError, match="retired"):
        issue(store, kg_tenths=100)


def test_attention_report_summary() -> None:
    store = seeded()
    grog.add_grog_batch(
        store,
        ACTOR,
        code="GROG2",
        name="Old waster pile",
        source="waster",
        fired_cone=6,
        input_kg_tenths=800,
        crusher="roller",
        acquired_on="2025-01-01",
    )
    grog.add_grog_batch(
        store,
        ACTOR,
        code="GROG3",
        name="Dusty glaze scrap",
        source="glaze_scrap",
        fired_cone=6,
        input_kg_tenths=1000,
        crusher="hammer",
        acquired_on="2026-02-01",
    )
    grade(store, mesh="medium", output_kg_tenths=500)
    issue(store, kg_tenths=480)
    grog.record_grading(
        store,
        ACTOR,
        "GROG3",
        member_ref="M1",
        mesh="dust",
        output_kg_tenths=350,
        on="2026-03-01",
    )
    attention = grog.grog_attention(store, on="2026-03-10")
    by_code = {row["code"]: row["reasons"] for row in attention}
    assert "nearly_depleted" in by_code["GROG1"]
    assert "low_stock" in by_code["GROG1"]
    assert "never_graded" in by_code["GROG2"]
    assert "ungraded_over_90_days" in by_code["GROG2"]
    assert "dust_heavy" in by_code["GROG3"]
    report = grog.grog_report(store)
    assert report["warnings"]
    assert {row["source"] for row in report["sources"]} == {
        "bisque_scrap",
        "waster",
        "glaze_scrap",
    }
    grog1 = next(b for b in report["grog_batches"] if b["code"] == "GROG1")
    assert grog1["stock_kg"] == 2.0
    assert grog1["mesh_stock_kg"]["medium"] == 2.0
    summary = grog.grog_summary(store, on="2026-03-10")
    assert summary["grog_batches"] == 3
    assert summary["graded_kg"] == 85.0
    assert summary["issued_kg"] == 48.0
    assert summary["stock_kg"] == 37.0
    assert set(summary["attention"]) == {"GROG1", "GROG2", "GROG3"}
    assert [row["code"] for row in grog.list_grog(store, source="waster")] == ["GROG2"]
    assert grog.list_grog(store, status="retired") == []


def test_grog_cli(tmp_path, capsys) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "kilnly.db")
    base = ["--db", db, "--actor", "tester"]
    assert main(base + ["init"]) == 0
    assert main(base + ["member", "add", "M1", "--name", "Maya"]) == 0
    assert (
        main(
            base
            + [
                "grog",
                "add-grog",
                "GROG1",
                "--name",
                "Bisque scrap",
                "--source",
                "bisque_scrap",
                "--fired-cone",
                "6",
                "--input-kg-tenths",
                "1000",
                "--crusher",
                "jaw",
                "--food-safe",
            ]
        )
        == 0
    )
    assert (
        main(
            base
            + [
                "grog",
                "grade",
                "GROG1",
                "--member",
                "M1",
                "--mesh",
                "medium",
                "--output-kg-tenths",
                "600",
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
                "grog",
                "issue",
                "GROG1",
                "--mesh",
                "medium",
                "--kg-tenths",
                "100",
                "--purpose",
                "body_blend",
                "--on",
                "2026-03-05",
            ]
        )
        == 0
    )
    for argv in (
        ["grog", "show", "GROG1"],
        [
            "grog",
            "expected",
            "--input-kg-tenths",
            "1000",
            "--source",
            "bisque_scrap",
        ],
        ["grog", "gradings", "GROG1"],
        ["grog", "issues", "GROG1"],
        ["grog", "list"],
        ["grog", "attention", "--on", "2026-03-10"],
        ["grog", "report"],
        ["grog", "summary", "--on", "2026-03-10"],
        ["grog", "status", "GROG1", "--status", "retired"],
    ):
        assert main(base + argv) == 0, argv
    out = capsys.readouterr().out
    assert "GROG1" in out
    assert "expected" in out
