"""Glaze bucket tests: gravity, sieving, dipping and contamination."""

from __future__ import annotations

import pytest
from helpers import ACTOR, make_store, seed_clay, seed_glaze, seed_member, seed_piece

from kilnly import buckets, pieces
from kilnly.cli import main
from kilnly.errors import (
    CompatibilityError,
    ConflictError,
    TransitionError,
    ValidationError,
)


def seeded_bucket(store, **overrides):
    seed_member(store)
    seed_clay(store)
    seed_glaze(store)
    fields = {
        "glaze_ref": "TENMOKU",
        "capacity_ml": 10000,
        "volume_ml": 8000,
        "target_sg": 1.45,
        "mixed_on": "2026-03-01",
    }
    fields.update(overrides)
    return buckets.add_bucket(store, ACTOR, code="B-TEN", **fields)


def bisque_piece(store, code="P1", **overrides):
    seed_piece(store, code=code, **overrides)
    pieces.advance(store, ACTOR, code, "trim", on="2026-03-02")
    pieces.advance(store, ACTOR, code, "dry", on="2026-03-02")
    return pieces.advance(store, ACTOR, code, "bisque", on="2026-03-10")


def test_mix_bucket_defaults_gravity_to_target():
    store = make_store()
    bucket = seeded_bucket(store)
    assert bucket["sg"] == "1.450"
    assert bucket["sg_verdict"] == "in_range"
    assert bucket["sieve_due_on"] == "2026-03-15"
    assert bucket["events"][0]["kind"] == "mix"


def test_bucket_needs_active_glaze_and_fitting_volume():
    store = make_store()
    seed_member(store)
    seed_clay(store)
    seed_glaze(store)
    with pytest.raises(ValidationError):
        buckets.add_bucket(
            store,
            ACTOR,
            code="B1",
            glaze_ref="TENMOKU",
            capacity_ml=1000,
            volume_ml=2000,
        )
    with pytest.raises(ValidationError):
        buckets.add_bucket(
            store,
            ACTOR,
            code="B1",
            glaze_ref="TENMOKU",
            capacity_ml=1000,
            volume_ml=500,
            target_sg=2.5,
        )


def test_parse_sg_accepts_scaled_and_decimal():
    assert buckets.parse_sg(1.45) == 1450
    assert buckets.parse_sg(1450) == 1450
    assert buckets.format_sg(1450) == "1.450"
    with pytest.raises(ValidationError):
        buckets.parse_sg("thick")


def test_dip_draws_volume_by_surface_and_coats():
    store = make_store()
    seeded_bucket(store)
    piece = bisque_piece(store)
    one = buckets.dip_volume_ml(piece, 1)
    assert buckets.dip_volume_ml(piece, 3) == pytest.approx(one * 3, abs=2)
    result = buckets.dip_piece(
        store, ACTOR, "B-TEN", piece_ref="P1", coats=2, on="2026-03-11"
    )
    assert result["dip_volume_ml"] > 0
    assert result["volume_ml"] == 8000 - result["dip_volume_ml"]
    assert result["dip_count"] == 1


def test_dip_refuses_unbisqued_and_overdue_and_thick():
    store = make_store()
    seeded_bucket(store)
    seed_piece(store, code="P2")
    with pytest.raises(TransitionError):
        buckets.dip_piece(store, ACTOR, "B-TEN", piece_ref="P2", on="2026-03-11")
    bisque_piece(store, code="P1")
    with pytest.raises(TransitionError):
        buckets.dip_piece(store, ACTOR, "B-TEN", piece_ref="P1", on="2026-04-01")
    buckets.sieve_bucket(store, ACTOR, "B-TEN", sg=1.60, on="2026-04-01")
    with pytest.raises(CompatibilityError):
        buckets.dip_piece(store, ACTOR, "B-TEN", piece_ref="P1", on="2026-04-02")


def test_water_thins_and_flocculant_thickens_only():
    store = make_store()
    seeded_bucket(store, sg=1.55)
    with pytest.raises(CompatibilityError):
        buckets.adjust_bucket(
            store, ACTOR, "B-TEN", kind="water", sg=1.60, water_ml=100
        )
    thinned = buckets.adjust_bucket(
        store,
        ACTOR,
        "B-TEN",
        kind="water",
        sg=1.47,
        water_ml=500,
        on="2026-03-05",
    )
    assert thinned["volume_ml"] == 8500
    assert thinned["sg"] == "1.470"
    with pytest.raises(CompatibilityError):
        buckets.adjust_bucket(store, ACTOR, "B-TEN", kind="flocculant", sg=1.40)
    with pytest.raises(ValidationError):
        buckets.adjust_bucket(
            store, ACTOR, "B-TEN", kind="flocculant", sg=1.50, water_ml=10
        )


def test_top_up_blends_gravity_and_refuses_overflow():
    store = make_store()
    seeded_bucket(store, volume_ml=5000, sg=1.55)
    topped = buckets.top_up_bucket(
        store, ACTOR, "B-TEN", volume_ml=5000, sg=1.35, on="2026-03-06"
    )
    assert topped["volume_ml"] == 10000
    assert topped["sg"] == "1.450"
    with pytest.raises(ConflictError):
        buckets.top_up_bucket(store, ACTOR, "B-TEN", volume_ml=1)


def test_contamination_cycle_and_retire():
    store = make_store()
    seeded_bucket(store)
    bisque_piece(store)
    buckets.contaminate_bucket(
        store, ACTOR, "B-TEN", note="kiln wash flakes", on="2026-03-11"
    )
    with pytest.raises(TransitionError):
        buckets.dip_piece(store, ACTOR, "B-TEN", piece_ref="P1", on="2026-03-11")
    cleared = buckets.clear_bucket(
        store, ACTOR, "B-TEN", note="sieved twice", on="2026-03-12"
    )
    assert cleared["status"] == "active"
    assert cleared["last_sieved_on"] == "2026-03-12"
    buckets.retire_bucket(store, ACTOR, "B-TEN", note="spent", on="2026-03-13")
    with pytest.raises(TransitionError):
        buckets.sieve_bucket(store, ACTOR, "B-TEN", on="2026-03-14")


def test_attention_and_summary():
    store = make_store()
    seeded_bucket(store, volume_ml=1000, sg=1.60)
    rows = buckets.bucket_attention(store, on="2026-04-01")
    assert len(rows) == 1
    assert len(rows[0]["reasons"]) == 3
    summary = buckets.bucket_summary(store, on="2026-04-01")
    assert summary["buckets"] == 1
    assert summary["needing_attention"] == 1
    assert summary["active_volume_ml"] == 1000


def test_bucket_cli_round_trip(tmp_path, capsys):
    db = str(tmp_path / "studio.db")
    base = ["--db", db, "--actor", "front-desk"]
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
            ]
        )
        == 0
    )
    for material, pct in (("feldspar", "60"), ("silica", "40")):
        assert (
            main(
                base
                + [
                    "glaze",
                    "add-ingredient",
                    "TENMOKU",
                    "--material",
                    material,
                    "--pct",
                    pct,
                ]
            )
            == 0
        )
    assert main(base + ["glaze", "activate", "TENMOKU"]) == 0
    assert (
        main(
            base
            + [
                "bucket",
                "add",
                "B-TEN",
                "--glaze",
                "TENMOKU",
                "--capacity-ml",
                "10000",
                "--volume-ml",
                "8000",
                "--on",
                "2026-03-01",
            ]
        )
        == 0
    )
    assert main(base + ["bucket", "list", "--on", "2026-03-02"]) == 0
    assert main(base + ["bucket", "summary", "--on", "2026-03-02"]) == 0
    out = capsys.readouterr().out
    assert "B-TEN" in out
    assert "glaze buckets: 1" in out
