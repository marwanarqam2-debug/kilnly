"""Blend experiments: grids, lifecycle, assessment, promotion."""

from __future__ import annotations

import pytest
from helpers import ACTOR, make_store, seed_clay, seed_glaze, seed_member

from kilnly import blends, glazes
from kilnly.cli import main
from kilnly.errors import ConflictError, TransitionError, ValidationError
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store, "M1", name="Maya")
    seed_clay(store)
    seed_glaze(store)
    return store


def line_blend(store: Store, code: str = "COBALT-LINE") -> dict:
    return blends.add_experiment(
        store,
        ACTOR,
        code=code,
        name="Cobalt walk in tenmoku",
        kind="line",
        clay_ref="STONE6",
        cone="6",
        material_a="cobalt carbonate",
        base_glaze_ref="TENMOKU",
        from_pct=0,
        to_pct=5,
        steps=6,
        batch_grams=100,
    )


def triaxial(store: Store, code: str = "TRI-1") -> dict:
    return blends.add_experiment(
        store,
        ACTOR,
        code=code,
        name="Feldspar silica whiting",
        kind="triaxial",
        clay_ref="STONE6",
        cone="6",
        material_a="potash feldspar",
        material_b="silica",
        material_c="whiting",
        divisions=4,
        batch_grams=200,
    )


def fired(store: Store, code: str) -> dict:
    blends.mark_mixed(store, ACTOR, code)
    return blends.mark_fired(store, ACTOR, code, on="2026-04-10")


def test_grid_math() -> None:
    points = blends.line_points(0, 50, 6)
    assert points[0] == (0, 1000)
    assert points[-1] == (50, 950)
    assert all(a + b == 1000 for a, b in points)
    tri = blends.triaxial_points(4)
    assert len(tri) == 15
    assert all(sum(p) == 1000 for p in tri)
    assert (1000, 0, 0) in tri and (0, 0, 1000) in tri
    assert blends.gram_split([333, 333, 334], 100) == [33, 33, 34]
    assert sum(blends.gram_split([1, 1, 998], 37)) == 37
    with pytest.raises(ValidationError, match="at least two steps"):
        blends.line_points(0, 10, 1)


def test_line_blend_creation_and_validation() -> None:
    store = seeded()
    experiment = line_blend(store)
    assert experiment["point_count"] == 6
    assert experiment["points"][0]["label"] == "L01"
    assert experiment["points"][-1]["a_tenths"] == 50
    assert sum(experiment["points"][2]["grams"]) == 100
    with pytest.raises(ValidationError, match="walk upward"):
        blends.add_experiment(
            store,
            ACTOR,
            code="X1",
            name="x",
            kind="line",
            clay_ref="STONE6",
            cone="6",
            material_a="rutile",
            base_glaze_ref="TENMOKU",
            from_pct=5,
            to_pct=5,
        )
    with pytest.raises(ConflictError, match="already in"):
        blends.add_experiment(
            store,
            ACTOR,
            code="X2",
            name="x",
            kind="line",
            clay_ref="STONE6",
            cone="6",
            material_a="silica",
            base_glaze_ref="TENMOKU",
            from_pct=0,
            to_pct=5,
        )
    with pytest.raises(ValidationError, match="not cone 10"):
        blends.add_experiment(
            store,
            ACTOR,
            code="X3",
            name="x",
            kind="line",
            clay_ref="STONE6",
            cone="10",
            material_a="rutile",
            base_glaze_ref="TENMOKU",
            from_pct=0,
            to_pct=5,
        )
    with pytest.raises(ConflictError, match="already exists"):
        line_blend(store)


def test_triaxial_creation_and_validation() -> None:
    store = seeded()
    experiment = triaxial(store)
    assert experiment["point_count"] == 15
    labels = [p["label"] for p in experiment["points"]]
    assert "A100-B0-C0" in labels
    assert "A50-B25-C25" in labels
    with pytest.raises(ValidationError, match="three materials"):
        blends.add_experiment(
            store,
            ACTOR,
            code="X1",
            name="x",
            kind="triaxial",
            clay_ref="STONE6",
            cone="6",
            material_a="silica",
            material_b="Silica",
            material_c="whiting",
        )
    with pytest.raises(ValidationError, match="not a base glaze"):
        blends.add_experiment(
            store,
            ACTOR,
            code="X2",
            name="x",
            kind="triaxial",
            clay_ref="STONE6",
            cone="6",
            material_a="a",
            material_b="b",
            material_c="c",
            base_glaze_ref="TENMOKU",
        )


def test_lifecycle_and_assessment() -> None:
    store = seeded()
    line_blend(store)
    with pytest.raises(TransitionError, match="assessed after firing"):
        blends.assess_point(
            store,
            ACTOR,
            "COBALT-LINE",
            label="L01",
            rating=3,
            surface="gloss",
        )
    with pytest.raises(TransitionError, match="cannot fire"):
        blends.mark_fired(store, ACTOR, "COBALT-LINE")
    fired(store, "COBALT-LINE")
    with pytest.raises(ValidationError, match="before firing"):
        blends.assess_point(
            store,
            ACTOR,
            "COBALT-LINE",
            label="L01",
            rating=3,
            surface="gloss",
            on="2026-04-01",
        )
    row = blends.assess_point(
        store,
        ACTOR,
        "COBALT-LINE",
        label="L04",
        rating=5,
        surface="gloss",
        colour_note="deep blue",
        on="2026-04-12",
    )
    assert row["assessed_count"] == 1
    assert row["best_point"] == "L04"
    with pytest.raises(ConflictError, match="already assessed"):
        blends.assess_point(
            store,
            ACTOR,
            "COBALT-LINE",
            label="L04",
            rating=1,
            surface="dry",
        )
    for label in ("L01", "L02", "L03", "L05", "L06"):
        row = blends.assess_point(
            store,
            ACTOR,
            "COBALT-LINE",
            label=label,
            rating=2,
            surface="satin",
            defects="pinholing",
        )
    assert row["status"] == "assessed"
    with pytest.raises(TransitionError, match="cannot abandon"):
        blends.abandon(store, ACTOR, "COBALT-LINE")


def test_promote_line_point() -> None:
    store = seeded()
    line_blend(store)
    fired(store, "COBALT-LINE")
    blends.assess_point(
        store, ACTOR, "COBALT-LINE", label="L04", rating=5, surface="gloss"
    )
    blends.assess_point(
        store, ACTOR, "COBALT-LINE", label="L01", rating=2, surface="satin"
    )
    with pytest.raises(TransitionError, match="promotion needs"):
        blends.promote_point(
            store, ACTOR, "COBALT-LINE", label="L01", glaze_code="WEAK"
        )
    glaze = blends.promote_point(
        store, ACTOR, "COBALT-LINE", label="L04", glaze_code="COBALT-BLUE"
    )
    assert glaze["status"] == "draft"
    assert glaze["food_safe"] == 0
    assert glaze["recipe_tenths"] == 1000
    materials = {i["material"]: i["pct_tenths"] for i in glaze["ingredients"]}
    assert materials["cobalt carbonate"] == 30
    assert glazes.activate_glaze(store, ACTOR, "COBALT-BLUE")["status"] == "active"
    with pytest.raises(ConflictError, match="already promoted"):
        blends.promote_point(
            store, ACTOR, "COBALT-LINE", label="L04", glaze_code="AGAIN"
        )


def test_promote_triaxial_and_report() -> None:
    store = seeded()
    triaxial(store)
    fired(store, "TRI-1")
    blends.assess_point(
        store,
        ACTOR,
        "TRI-1",
        label="A50-B25-C25",
        rating=4,
        surface="matte",
    )
    blends.assess_point(
        store,
        ACTOR,
        "TRI-1",
        label="A25-B50-C25",
        rating=5,
        surface="satin",
    )
    report = blends.experiment_report(store, "TRI-1")
    assert report["best_point"] == "A25-B50-C25"
    assert report["centroid_pct"] == [37.5, 37.5, 25.0]
    assert set(report["promotable"]) == {"A50-B25-C25", "A25-B50-C25"}
    glaze = blends.promote_point(
        store, ACTOR, "TRI-1", label="A50-B25-C25", glaze_code="TRI-GLAZE"
    )
    assert glaze["recipe_tenths"] == 1000
    assert glaze["finish"] == "matte"
    summary = blends.blend_summary(store)
    assert summary["experiments"] == 1
    assert summary["assessed_points"] == 2
    assert len(blends.list_experiments(store, kind="triaxial")) == 1
    assert blends.list_experiments(store, status="planned") == []


def test_cli_round_trip(tmp_path) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "kilnly.db")
    store = Store(db)
    seed_member(store, "M1", name="Maya")
    seed_clay(store)
    store.close()
    base = ["--db", db, "--actor", "maya"]
    assert (
        main(
            base
            + [
                "blend",
                "add",
                "TRI-1",
                "--name",
                "Tri",
                "--kind",
                "triaxial",
                "--clay",
                "STONE6",
                "--cone",
                "6",
                "--material-a",
                "feldspar",
                "--material-b",
                "silica",
                "--material-c",
                "whiting",
            ]
        )
        == 0
    )
    assert main(base + ["blend", "mix", "TRI-1"]) == 0
    assert main(base + ["blend", "fire", "TRI-1", "--on", "2026-04-10"]) == 0
    assert (
        main(
            base
            + [
                "blend",
                "assess",
                "TRI-1",
                "--label",
                "A50-B25-C25",
                "--rating",
                "5",
                "--surface",
                "gloss",
            ]
        )
        == 0
    )
    assert (
        main(
            base
            + [
                "blend",
                "promote",
                "TRI-1",
                "--label",
                "A50-B25-C25",
                "--glaze-code",
                "TRI-GLAZE",
            ]
        )
        == 0
    )
    assert main(base + ["--json", "blend", "report", "TRI-1"]) == 0
    assert main(base + ["blend", "summary"]) == 0
    assert main(base + ["blend", "show", "NOPE"]) == 2
