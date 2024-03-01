"""Surface decoration sessions bound to ware stage."""

from __future__ import annotations

import pytest
from helpers import ACTOR, make_store, seed_clay, seed_member, seed_piece

from kilnly import decoration, pieces
from kilnly.cli import main
from kilnly.errors import ConflictError, ValidationError
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store, "M1", name="Maya")
    seed_member(store, "M2", name="Omar")
    seed_clay(store)
    seed_piece(store, code="P1")  # thrown, food ware
    return store


def session(store: Store, code: str, technique: str, **kw: object) -> dict:
    fields: dict[str, object] = {
        "piece_ref": "P1",
        "decorator_ref": "M1",
        "technique": technique,
        "planned_on": "2026-03-03",
    }
    fields.update(kw)
    return decoration.add_session(store, ACTOR, code=code, **fields)  # type: ignore[arg-type]


def test_stage_rules() -> None:
    store = seeded()
    # Thrown ware takes sgraffito but not underglaze or lustre.
    session(store, "D1", "sgraffito", design_name="fern")
    with pytest.raises(ConflictError, match="already has open"):
        session(store, "D2", "stamping")
    decoration.abandon_session(store, ACTOR, "D1", on="2026-03-03")
    with pytest.raises(ValidationError, match="underglaze needs"):
        session(store, "D3", "underglaze")
    with pytest.raises(ValidationError, match="refire cone"):
        session(store, "D4", "lustre")
    pieces.advance(store, ACTOR, "P1", "trim", on="2026-03-04")
    session(store, "D5", "underglaze")
    decoration.abandon_session(store, ACTOR, "D5", on="2026-03-04")
    with pytest.raises(ValidationError, match="wax_resist needs"):
        session(store, "D6", "wax_resist")


def test_session_steps_coats_and_value() -> None:
    store = seeded()
    pieces.advance(store, ACTOR, "P1", "trim", on="2026-03-02")
    session(
        store,
        "D1",
        "underglaze",
        design_name="cobalt fern",
        rate_cents_per_hour=2400,
        materials_cost_cents=150,
    )
    decoration.start_session(store, ACTOR, "D1", on="2026-03-03")
    with pytest.raises(ValidationError, match="needs its colour"):
        decoration.add_step(
            store, ACTOR, "D1", kind="paint", on="2026-03-03", minutes=30
        )
    with pytest.raises(ValidationError, match="step kind"):
        decoration.add_step(
            store, ACTOR, "D1", kind="carve", on="2026-03-03", minutes=30
        )
    decoration.add_step(
        store,
        ACTOR,
        "D1",
        kind="wash",
        on="2026-03-03",
        colour="cobalt",
        coats=2,
        minutes=45,
    )
    with pytest.raises(ValidationError, match="at most 3 coats"):
        decoration.add_step(
            store,
            ACTOR,
            "D1",
            kind="paint",
            on="2026-03-03",
            colour="cobalt",
            coats=2,
            minutes=30,
        )
    decoration.add_step(
        store,
        ACTOR,
        "D1",
        kind="line",
        on="2026-03-03",
        colour="black",
        coats=1,
        minutes=45,
    )
    row = decoration.complete_session(store, ACTOR, "D1", on="2026-03-03")
    assert row["total_minutes"] == 90
    assert row["labour_value_cents"] == 3600
    assert row["value_added_cents"] == 3750
    history = decoration.piece_history(store, "P1")
    assert history["value_added_cents"] == 3750
    assert history["techniques"] == ["underglaze"]
    workload = decoration.decorator_workload(store)
    assert workload[0]["completed_sessions"] == 1


def test_start_rechecks_stage() -> None:
    store = seeded()
    session(store, "D1", "sgraffito")
    pieces.advance(store, ACTOR, "P1", "trim", on="2026-03-02")
    pieces.advance(store, ACTOR, "P1", "dry", on="2026-03-03")
    pieces.advance(store, ACTOR, "P1", "bisque", on="2026-03-10")
    with pytest.raises(ValidationError, match="sgraffito needs"):
        decoration.start_session(store, ACTOR, "D1", on="2026-03-11")


def test_overglaze_food_safety_and_refire_cone() -> None:
    store = seeded()
    for action, on in (
        ("trim", "2026-03-02"),
        ("dry", "2026-03-03"),
        ("bisque", "2026-03-10"),
        ("glaze", "2026-03-11"),
        ("glaze-fire", "2026-03-12"),
    ):
        kw = {"glaze_ref": ""} if action == "glaze" else {}
        try:
            pieces.advance(store, ACTOR, "P1", action, on=on, **kw)  # type: ignore[arg-type]
        except Exception:
            if action != "glaze":
                raise
            from helpers import seed_glaze

            seed_glaze(store)
            pieces.advance(store, ACTOR, "P1", "glaze", on=on, glaze_ref="TENMOKU")
    with pytest.raises(ValidationError, match="hotter than 018"):
        session(store, "D1", "lustre", refire_cone="06")
    with pytest.raises(ValidationError, match="food ware"):
        session(store, "D2", "lustre", refire_cone="018")
    row = session(
        store,
        "D3",
        "lustre",
        refire_cone="019",
        food_safe_materials=True,
        design_name="gold rim",
    )
    assert row["refire_cone"] == "019"
    summary = decoration.decoration_summary(store, on="2026-03-20")
    assert summary["overdue_planned"] == ["D3"]


def test_abandon_and_complete_guards() -> None:
    store = seeded()
    session(store, "D1", "stamping")
    decoration.start_session(store, ACTOR, "D1", on="2026-03-03")
    with pytest.raises(ValidationError, match="no steps"):
        decoration.complete_session(store, ACTOR, "D1", on="2026-03-03")
    decoration.add_step(store, ACTOR, "D1", kind="stamp", on="2026-03-03")
    with pytest.raises(ValidationError, match="minutes"):
        decoration.complete_session(store, ACTOR, "D1", on="2026-03-03")
    with pytest.raises(ValidationError, match="needs a reason"):
        decoration.abandon_session(store, ACTOR, "D1", on="2026-03-04")
    row = decoration.abandon_session(
        store, ACTOR, "D1", on="2026-03-04", reason="rim cracked under stamp"
    )
    assert row["status"] == "abandoned"


def test_cli_round_trip(tmp_path: object, capsys: object) -> None:
    db = str(tmp_path / "k.db")  # type: ignore[operator]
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
                "decoration",
                "session-add",
                "D1",
                "--piece",
                "P1",
                "--decorator",
                "M1",
                "--technique",
                "sgraffito",
                "--design",
                "fern",
                "--planned-on",
                "2026-03-03",
                "--rate",
                "24",
            ]
        )
        == 0
    )
    out = capsys.readouterr().out  # type: ignore[attr-defined]
    assert "sgraffito 'fern' on P1" in out
    assert main(["--db", db, "decoration", "history", "--piece", "P1"]) == 0
    assert main(["--db", db, "decoration", "summary", "--on", "2026-03-04"]) == 0
