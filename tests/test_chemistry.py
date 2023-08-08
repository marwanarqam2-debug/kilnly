"""Glaze chemistry: oxide profiles, UMF, limits, snapshots, what-if."""

from __future__ import annotations

import pytest
from helpers import ACTOR, make_store, seed_glaze, seed_member

from kilnly import chemistry, glazes
from kilnly.cli import main
from kilnly.errors import ConflictError, NotFoundError, TransitionError, ValidationError
from kilnly.store import Store


def seed_profiles(store: Store) -> None:
    chemistry.add_profile(
        store,
        ACTOR,
        code="PF",
        material="potash feldspar",
        oxides={
            "SiO2": 64.8,
            "Al2O3": 18.3,
            "K2O": 11.0,
            "Na2O": 2.8,
            "CaO": 0.5,
            "Fe2O3": 0.1,
        },
        loi=0.5,
    )
    chemistry.add_profile(
        store,
        ACTOR,
        code="SIL",
        material="silica",
        oxides={"SiO2": 99.5},
        loi=0.5,
    )
    chemistry.add_profile(
        store,
        ACTOR,
        code="WHI",
        material="whiting",
        oxides={"CaO": 55.5},
        loi=43.5,
    )
    chemistry.add_profile(
        store,
        ACTOR,
        code="RIO",
        material="red iron oxide",
        oxides={"Fe2O3": 95.0, "SiO2": 2.0},
        loi=2.0,
    )
    chemistry.add_profile(
        store,
        ACTOR,
        code="SF",
        material="soda feldspar",
        oxides={"SiO2": 68.5, "Al2O3": 19.5, "Na2O": 9.5, "K2O": 1.0, "CaO": 0.8},
        loi=0.5,
    )


def seeded() -> Store:
    store = make_store()
    seed_member(store)
    seed_glaze(store)
    seed_profiles(store)
    return store


def test_profile_validation() -> None:
    store = make_store()
    with pytest.raises(ValidationError, match="unknown oxide"):
        chemistry.add_profile(
            store,
            ACTOR,
            code="X1",
            material="mystery",
            oxides={"Unobtainium": 100.0},
        )
    with pytest.raises(ValidationError, match="account for the material"):
        chemistry.add_profile(
            store,
            ACTOR,
            code="X1",
            material="mystery",
            oxides={"SiO2": 40.0},
        )
    with pytest.raises(ValidationError, match="at least one oxide"):
        chemistry.add_profile(store, ACTOR, code="X1", material="mystery", oxides={})
    with pytest.raises(ValidationError, match="loss on ignition"):
        chemistry.add_profile(
            store,
            ACTOR,
            code="X1",
            material="mystery",
            oxides={"SiO2": 40.0},
            loi=99.0,
        )
    row = chemistry.add_profile(
        store,
        ACTOR,
        code="SIL",
        material="Silica",
        oxides={"SiO2": 99.5},
        loi=0.5,
        supplier="Quarry Co",
    )
    assert row["total_tenths"] == 1000
    with pytest.raises(ConflictError, match="already has active profile"):
        chemistry.add_profile(
            store,
            ACTOR,
            code="SIL2",
            material=" silica ",
            oxides={"SiO2": 99.0},
            loi=1.0,
        )
    with pytest.raises(ConflictError, match="already exists"):
        chemistry.add_profile(
            store,
            ACTOR,
            code="SIL",
            material="flint",
            oxides={"SiO2": 99.0},
            loi=1.0,
        )
    chemistry.retire_profile(store, ACTOR, "SIL")
    with pytest.raises(TransitionError, match="already retired"):
        chemistry.retire_profile(store, ACTOR, "SIL")
    # After retiring, a corrected analysis may take the material over.
    chemistry.add_profile(
        store,
        ACTOR,
        code="SIL2",
        material="silica",
        oxides={"SiO2": 98.0, "Al2O3": 1.0},
        loi=1.0,
    )
    assert len(chemistry.list_profiles(store, status="active")) == 1
    with pytest.raises(NotFoundError, match="not found"):
        chemistry.get_profile(store, "NOPE")


def test_umf_analysis_flux_unity_and_limits() -> None:
    store = seeded()
    result = chemistry.analyze_glaze(store, "TENMOKU")
    assert result["band"] == "mid_fire"
    # Fluxes normalise to unity by construction.
    assert abs(result["flux_umf_milli"] - 1000) <= 2
    oxides = {o["oxide"]: o for o in result["oxides"]}
    assert oxides["SiO2"]["umf_milli"] == result["silica_umf_milli"]
    # Tenmoku-ish: silica a few times unity, alumina well under it.
    assert 2500 < result["silica_umf_milli"] < 5500
    assert 200 < result["alumina_umf_milli"] < 700
    assert result["silica_alumina_ratio_x100"] > 400
    assert 400 < result["expansion_x10"] < 1000
    assert result["verdict"] in ("pass", "warn")
    assert result["violations"] == []
    # Weight percent of fired oxides sums to ~100%.
    total = sum(o["weight_tenths"] for o in result["oxides"])
    assert 995 <= total <= 1005


def test_analysis_needs_profiles_and_complete_recipe() -> None:
    store = make_store()
    seed_member(store)
    seed_glaze(store)
    with pytest.raises(NotFoundError, match="no active oxide profile"):
        chemistry.analyze_glaze(store, "TENMOKU")
    glazes.add_glaze(
        store, ACTOR, code="DRAFT", name="Draft", cone_min="5", cone_max="6"
    )
    glazes.add_ingredient(store, ACTOR, "DRAFT", material="silica", pct=50)
    with pytest.raises(TransitionError, match="complete 100"):
        chemistry.analyze_glaze(store, "DRAFT")


def test_limit_failure_at_wrong_cone() -> None:
    store = seeded()
    # The same cone-6 formula checked as earthenware breaks the silica
    # limit: it carries far more silica than a cone-04 melt can dissolve.
    result = chemistry.analyze_glaze(store, "TENMOKU", cone="04")
    assert result["band"] == "earthenware"
    assert result["verdict"] == "fail"
    assert any("silica" in v for v in result["violations"])
    assert chemistry.firing_band("04") == "earthenware"
    assert chemistry.firing_band("6") == "mid_fire"
    assert chemistry.firing_band("10") == "high_fire"
    with pytest.raises(ValidationError, match="unknown cone"):
        chemistry.analyze_glaze(store, "TENMOKU", cone="99")


def test_record_snapshot_stale_and_compare() -> None:
    store = seeded()
    first = chemistry.record_analysis(store, ACTOR, "TENMOKU", on="2026-04-01")
    assert first["stale"] is False
    assert first["profile_codes"] == ["PF", "SIL", "WHI", "RIO"]
    second = chemistry.record_analysis(
        store, ACTOR, "TENMOKU", cone="10", on="2026-04-02", note="hotter"
    )
    assert second["band"] == "high_fire"
    rows = chemistry.list_analyses(store, glaze_ref="TENMOKU")
    assert [r["id"] for r in rows] == [first["id"], second["id"]]
    compared = chemistry.compare_analyses(store, first["id"], second["id"])
    assert compared["expansion_delta_x10"] == 0  # same recipe, same oxides
    assert all(d["delta_milli"] == 0 for d in compared["deltas"])
    chemistry.retire_profile(store, ACTOR, "WHI")
    assert chemistry.get_analysis(store, first["id"])["stale"] is True
    summary = chemistry.chemistry_summary(store)
    assert summary["analyses"] == 2
    assert summary["stale_analyses"] == 2
    assert summary["unanalysed_active_glazes"] == []
    with pytest.raises(NotFoundError, match="not found"):
        chemistry.get_analysis(store, 999)


def test_what_if_substitution_moves_expansion() -> None:
    store = seeded()
    result = chemistry.what_if(
        store,
        "TENMOKU",
        replace_material="potash feldspar",
        with_material="soda feldspar",
    )
    # Soda feldspar swaps K2O for Na2O: expansion climbs (crazing risk).
    assert result["expansion_delta_x10"] > 0
    assert result["silica_delta_milli"] != 0
    with pytest.raises(NotFoundError, match="not in glaze"):
        chemistry.what_if(
            store, "TENMOKU", replace_material="borax", with_material="silica"
        )
    with pytest.raises(NotFoundError, match="no active oxide profile"):
        chemistry.what_if(
            store,
            "TENMOKU",
            replace_material="silica",
            with_material="unprofiled stuff",
        )


def test_cli_chemistry_lifecycle(tmp_path, capsys) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "studio.db")
    base = ["--db", db, "--actor", "front-desk"]

    def run(*argv: str) -> str:
        assert main([*base, *argv]) == 0
        return capsys.readouterr().out

    run("init")
    run("member", "add", "M1", "--name", "Maya")
    run(
        "glaze",
        "add",
        "TENMOKU",
        "--name",
        "Tenmoku",
        "--cone-min",
        "5",
        "--cone-max",
        "6",
        "--food-safe",
    )
    for material, pct, role in (
        ("potash feldspar", "45", "flux"),
        ("silica", "30", "base"),
        ("whiting", "15", "flux"),
        ("red iron oxide", "10", "colorant"),
    ):
        run(
            "glaze",
            "add-ingredient",
            "TENMOKU",
            "--material",
            material,
            "--pct",
            pct,
            "--role",
            role,
        )
    run("glaze", "activate", "TENMOKU")
    out = run(
        "chemistry",
        "profile-add",
        "PF",
        "--material",
        "potash feldspar",
        "--oxide",
        "SiO2=64.8",
        "--oxide",
        "Al2O3=18.3",
        "--oxide",
        "K2O=11.0",
        "--oxide",
        "Na2O=2.8",
        "--oxide",
        "CaO=0.5",
        "--oxide",
        "Fe2O3=0.1",
        "--loi",
        "0.5",
    )
    assert "potash feldspar" in out
    run(
        "chemistry",
        "profile-add",
        "SIL",
        "--material",
        "silica",
        "--oxide",
        "SiO2=99.5",
        "--loi",
        "0.5",
    )
    run(
        "chemistry",
        "profile-add",
        "WHI",
        "--material",
        "whiting",
        "--oxide",
        "CaO=55.5",
        "--loi",
        "43.5",
    )
    run(
        "chemistry",
        "profile-add",
        "RIO",
        "--material",
        "red iron oxide",
        "--oxide",
        "Fe2O3=95.0",
        "--oxide",
        "SiO2=2.0",
        "--loi",
        "2.0",
    )
    run(
        "chemistry",
        "profile-add",
        "SF",
        "--material",
        "soda feldspar",
        "--oxide",
        "SiO2=68.5",
        "--oxide",
        "Al2O3=19.5",
        "--oxide",
        "Na2O=9.5",
        "--oxide",
        "K2O=1.0",
        "--oxide",
        "CaO=0.8",
        "--loi",
        "0.5",
    )
    assert "PF" in run("chemistry", "profile-list")
    assert "potash" in run("chemistry", "profile-show", "PF")
    out = run("chemistry", "analyze", "TENMOKU")
    assert "UMF" in out and "SiO2" in out
    out = run(
        "chemistry",
        "what-if",
        "TENMOKU",
        "--replace",
        "potash feldspar",
        "--with-material",
        "soda feldspar",
    )
    assert "expansion" in out
    out = run("chemistry", "record", "TENMOKU", "--on", "2026-04-01")
    assert "analysis #1" in out
    run("chemistry", "record", "TENMOKU", "--cone", "10", "--on", "2026-04-02")
    assert "analysis #1" in run("chemistry", "analysis-show", "1")
    assert "TENMOKU" in run("chemistry", "analysis-list", "--glaze", "TENMOKU")
    assert "analysis #1" in run("chemistry", "compare", "1", "2")
    assert "chemistry:" in run("chemistry", "summary")
    assert "retired" in run("chemistry", "profile-retire", "SF")
    # JSON mode and read-only access without an actor.
    assert main(["--db", db, "--json", "chemistry", "analyze", "TENMOKU"]) == 0
    assert '"verdict"' in capsys.readouterr().out
