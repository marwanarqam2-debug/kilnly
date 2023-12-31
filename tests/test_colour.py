"""Colour lab: CIEDE2000, targets, readings, consistency, approval."""

from __future__ import annotations

import pytest
from helpers import (
    ACTOR,
    make_store,
    seed_clay,
    seed_drying_piece,
    seed_glaze,
    seed_member,
)

from kilnly import colour, tiles
from kilnly.cli import main
from kilnly.errors import ConflictError, TransitionError, ValidationError
from kilnly.store import Store

TENMOKU_LAB = (28.5, 12.25, 18.75)


def seeded() -> Store:
    store = make_store()
    seed_member(store, "M1", name="Maya")
    seed_clay(store)
    seed_glaze(store)
    seed_glaze(store, code="CELADON", name="Celadon")
    colour.add_target(
        store,
        ACTOR,
        code="TENMOKU-BROWN",
        name="Approved tenmoku brown",
        lightness=TENMOKU_LAB[0],
        a_axis=TENMOKU_LAB[1],
        b_axis=TENMOKU_LAB[2],
        glaze_ref="TENMOKU",
        tolerance=2.0,
    )
    return store


def reading(
    store: Store, code: str, lab: tuple[float, float, float], **kw: object
) -> dict:
    fields: dict = {
        "glaze_ref": "TENMOKU",
        "lightness": lab[0],
        "a_axis": lab[1],
        "b_axis": lab[2],
        "target_ref": "TENMOKU-BROWN",
        "on": "2026-04-01",
    }
    fields.update(kw)
    return colour.add_reading(store, ACTOR, code=code, **fields)


def test_delta_e_2000_reference_values() -> None:
    # Sharma/Wu/Dalal CIEDE2000 test pairs.
    assert colour.delta_e_2000(
        (50.0, 2.6772, -79.7751), (50.0, 0.0, -82.7485)
    ) == pytest.approx(2.0425, abs=0.0001)
    assert colour.delta_e_2000(
        (50.0, 3.1571, -77.2803), (50.0, 0.0, -82.7485)
    ) == pytest.approx(2.8615, abs=0.0001)
    assert colour.delta_e_2000((50.0, 2.5, 0.0), (50.0, 0.0, -2.5)) == pytest.approx(
        4.3065, abs=0.0001
    )
    assert colour.delta_e_2000(TENMOKU_LAB, TENMOKU_LAB) == 0.0
    assert colour.delta_e_2000((0.0, 0.0, 0.0), (100.0, 0.0, 0.0)) == pytest.approx(
        100.0
    )
    assert colour.delta_e_76((50.0, 0.0, 0.0), (53.0, 4.0, 0.0)) == 5.0


def test_target_validation() -> None:
    store = seeded()
    with pytest.raises(ValidationError, match=r"L\* must be between"):
        colour.add_target(
            store,
            ACTOR,
            code="X1",
            name="x",
            lightness=120,
            a_axis=0,
            b_axis=0,
        )
    with pytest.raises(ValidationError, match="two decimal places"):
        colour.add_target(
            store,
            ACTOR,
            code="X1",
            name="x",
            lightness=50.123,
            a_axis=0,
            b_axis=0,
        )
    with pytest.raises(ConflictError, match="already exists"):
        colour.add_target(
            store,
            ACTOR,
            code="TENMOKU-BROWN",
            name="x",
            lightness=50,
            a_axis=0,
            b_axis=0,
        )
    target = colour.get_target(store, "TENMOKU-BROWN")
    assert target["lab"] == TENMOKU_LAB
    assert target["tolerance_hundredths"] == 200


def test_reading_verdicts() -> None:
    store = seeded()
    exact = reading(store, "R1", TENMOKU_LAB)
    assert exact["delta_e_hundredths"] == 0
    assert exact["verdict"] == "pass"
    near = reading(store, "R2", (29.5, 12.25, 18.75))
    assert near["verdict"] == "pass"
    far = reading(store, "R3", (45.0, -20.0, -30.0))
    assert far["verdict"] == "fail"
    assert far["delta_e_hundredths"] > 300
    unrated = colour.add_reading(
        store,
        ACTOR,
        code="R4",
        glaze_ref="CELADON",
        lightness=70,
        a_axis=-8,
        b_axis=4,
    )
    assert unrated["verdict"] == "unrated"
    assert unrated["delta_e_hundredths"] is None
    assert [r["code"] for r in colour.list_readings(store, verdict="pass")] == [
        "R1",
        "R2",
    ]


def test_reading_gates() -> None:
    store = seeded()
    with pytest.raises(ValidationError, match="not comparable"):
        reading(store, "R1", TENMOKU_LAB, illuminant="a")
    with pytest.raises(ConflictError, match="approves glaze"):
        reading(store, "R1", TENMOKU_LAB, glaze_ref="CELADON")
    tiles.add_tile(
        store,
        ACTOR,
        code="T1",
        glaze_ref="TENMOKU",
        clay_ref="STONE6",
        on="2026-03-20",
    )
    with pytest.raises(TransitionError, match="after firing"):
        reading(store, "R1", TENMOKU_LAB, tile_ref="T1")
    seed_drying_piece(store, code="P1")
    with pytest.raises(TransitionError, match="glaze-fired ware"):
        reading(store, "R1", TENMOKU_LAB, piece_ref="P1")
    colour.retire_target(store, ACTOR, "TENMOKU-BROWN")
    with pytest.raises(TransitionError, match="retired"):
        reading(store, "R1", TENMOKU_LAB)


def test_match_ranks_targets() -> None:
    store = seeded()
    colour.add_target(
        store,
        ACTOR,
        code="CELADON-GREEN",
        name="Celadon green",
        lightness=68,
        a_axis=-9,
        b_axis=5,
        glaze_ref="CELADON",
    )
    colour.add_target(
        store,
        ACTOR,
        code="D50-ONLY",
        name="Under D50",
        lightness=28.5,
        a_axis=12.25,
        b_axis=18.75,
        illuminant="d50",
    )
    ranked = colour.match_colour(store, lightness=29, a_axis=12, b_axis=19)
    assert [r["target_code"] for r in ranked] == [
        "TENMOKU-BROWN",
        "CELADON-GREEN",
    ]
    assert ranked[0]["verdict"] == "pass"
    assert ranked[1]["verdict"] == "fail"


def test_consistency_and_drift() -> None:
    store = seeded()
    assert colour.consistency(store, "TENMOKU")["verdict"] == "unmeasured"
    reading(store, "R1", TENMOKU_LAB)
    assert colour.consistency(store, "TENMOKU")["verdict"] == "too few readings"
    reading(store, "R2", (28.9, 12.0, 18.5))
    reading(store, "R3", (28.1, 12.5, 19.0))
    result = colour.consistency(store, "TENMOKU")
    assert result["verdict"] == "consistent"
    assert result["worst_pair_delta_e_hundredths"] <= 400
    reading(store, "R4", (60.0, -30.0, -40.0))
    result = colour.consistency(store, "TENMOKU")
    assert result["verdict"] == "inconsistent"
    assert result["drift_delta_e_hundredths"] > 400


def test_target_report_recommendation() -> None:
    store = seeded()
    reading(store, "R1", TENMOKU_LAB)
    report = colour.target_report(store, "TENMOKU-BROWN")
    assert "keep measuring" in report["recommendation"]
    reading(store, "R2", (29.0, 12.0, 18.5))
    reading(store, "R3", (28.0, 12.5, 19.0))
    report = colour.target_report(store, "TENMOKU-BROWN")
    assert report["recommendation"] == "approve"
    assert report["by_verdict"] == {"pass": 3}
    reading(store, "R4", (45.0, -20.0, -30.0))
    report = colour.target_report(store, "TENMOKU-BROWN")
    assert "do not approve" in report["recommendation"]
    summary = colour.colour_summary(store)
    assert summary["readings"] == 4
    assert summary["pass_rate_tenths"] == 750


def test_cli_lifecycle(tmp_path: object, capsys: pytest.CaptureFixture[str]) -> None:
    db = str(tmp_path / "kilnly.db")  # type: ignore[operator]
    store = Store(db)
    seed_member(store, "M1", name="Maya")
    seed_clay(store)
    seed_glaze(store)
    store.close()
    base = ["--db", db, "--actor", "tester"]
    assert (
        main(
            base
            + [
                "colour",
                "target-add",
                "BROWN",
                "--name",
                "Brown",
                "--l",
                "28.5",
                "--a",
                "12.25",
                "--b",
                "18.75",
                "--glaze",
                "TENMOKU",
            ]
        )
        == 0
    )
    assert (
        main(
            base
            + [
                "colour",
                "reading-add",
                "R1",
                "--glaze",
                "TENMOKU",
                "--l",
                "28.5",
                "--a",
                "12.25",
                "--b",
                "18.75",
                "--target",
                "BROWN",
            ]
        )
        == 0
    )
    assert "dE 0.00 | pass" in capsys.readouterr().out
    assert main(base + ["colour", "target-list"]) == 0
    assert main(base + ["colour", "reading-list", "--verdict", "pass"]) == 0
    assert main(base + ["colour", "match", "--l", "29", "--a", "12", "--b", "19"]) == 0
    assert "BROWN" in capsys.readouterr().out
    assert main(base + ["colour", "consistency", "--glaze", "TENMOKU"]) == 0
    assert main(base + ["colour", "report", "BROWN"]) == 0
    assert main(base + ["colour", "summary"]) == 0
    assert main(base + ["--json", "colour", "target-show", "BROWN"]) == 0
