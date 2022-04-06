"""Reclaim: batch lifecycle, moisture gates, piece contributions."""

from __future__ import annotations

import pytest
from helpers import ACTOR, make_store, seed_clay, seed_member, seed_piece

from kilnly import pieces, reclaim
from kilnly.cli import main
from kilnly.errors import ConflictError, NotFoundError, TransitionError, ValidationError
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store)
    seed_clay(store)
    seed_clay(store, code="PORC", name="Porcelain")
    return store


def ready_batch(store: Store, code: str = "R1", grams: int = 10000) -> dict:
    reclaim.add_batch(store, ACTOR, code=code, clay_ref="STONE6", on="2026-03-01")
    reclaim.contribute(store, ACTOR, code, grams=grams, on="2026-03-01")
    reclaim.advance_batch(store, ACTOR, code, "slake", on="2026-03-02")
    reclaim.record_moisture(store, ACTOR, code, moisture=45.0, on="2026-03-03")
    reclaim.advance_batch(store, ACTOR, code, "dry", on="2026-03-03")
    reclaim.record_moisture(
        store, ACTOR, code, moisture=24.0, wet_grams=grams, on="2026-03-10"
    )
    reclaim.advance_batch(store, ACTOR, code, "wedge", on="2026-03-10")
    reclaim.record_moisture(store, ACTOR, code, moisture=22.5, on="2026-03-11")
    return reclaim.advance_batch(store, ACTOR, code, "ready", on="2026-03-11")


def test_batch_lifecycle_and_moisture_math() -> None:
    store = seeded()
    batch = reclaim.add_batch(
        store,
        ACTOR,
        code="R1",
        clay_ref="STONE6",
        source="trimmings",
        on="2026-03-01",
    )
    assert batch["status"] == "collecting"
    assert batch["target_moisture_tenths"] == 220
    with pytest.raises(TransitionError, match="empty"):
        reclaim.advance_batch(store, ACTOR, "R1", "slake")
    reclaim.contribute(store, ACTOR, "R1", grams=10000, on="2026-03-01")
    reclaim.advance_batch(store, ACTOR, "R1", "slake", on="2026-03-02")
    wet = reclaim.record_moisture(store, ACTOR, "R1", moisture=45.0)
    assert wet["dry_solids_grams"] == 5500
    # 5500g solids at 22% moisture finishes at 7051g: 2949g to remove.
    assert wet["water_to_remove_grams"] == 2949
    assert wet["estimated_drying_days"] == 29
    assert not wet["within_ready_band"]
    reclaim.advance_batch(store, ACTOR, "R1", "dry", on="2026-03-03")
    with pytest.raises(TransitionError, match="too wet to wedge"):
        reclaim.advance_batch(store, ACTOR, "R1", "wedge")
    reclaim.record_moisture(store, ACTOR, "R1", moisture=26.0, wet_grams=8000)
    reclaim.advance_batch(store, ACTOR, "R1", "wedge", on="2026-03-09")
    with pytest.raises(TransitionError, match="outside the ready band"):
        reclaim.advance_batch(store, ACTOR, "R1", "ready")
    reclaim.record_moisture(store, ACTOR, "R1", moisture=21.0, wet_grams=7600)
    ready = reclaim.advance_batch(store, ACTOR, "R1", "ready", on="2026-03-11")
    assert ready["status"] == "ready"
    assert ready["ready_on"] == "2026-03-11"
    with pytest.raises(TransitionError, match="only join"):
        reclaim.contribute(store, ACTOR, "R1", grams=100)


def test_piece_contribution_moves_piece_and_checks_body() -> None:
    store = seeded()
    seed_piece(store, code="P1")
    seed_piece(store, code="P2", clay_ref="PORC")
    reclaim.add_batch(store, ACTOR, code="R1", clay_ref="STONE6")
    with pytest.raises(ConflictError, match="mixing bodies"):
        reclaim.contribute(store, ACTOR, "R1", piece_ref="P2")
    batch = reclaim.contribute(store, ACTOR, "R1", piece_ref="P1", on="2026-03-05")
    assert batch["contributed_grams"] == 350
    assert pieces.get_piece(store, "P1")["status"] == "reclaimed"
    rows = reclaim.contributions(store, "R1")
    assert rows[0]["piece_code"] == "P1"
    with pytest.raises(TransitionError, match="only greenware"):
        reclaim.contribute(store, ACTOR, "R1", piece_ref="P1")
    with pytest.raises(ValidationError, match="positive"):
        reclaim.contribute(store, ACTOR, "R1", grams=0)


def test_use_batch_draws_down_and_values_savings() -> None:
    store = seeded()
    ready_batch(store)
    with pytest.raises(ConflictError, match="cannot draw"):
        reclaim.use_batch(store, ACTOR, "R1", member_ref="M1", grams=10001)
    drawn = reclaim.use_batch(
        store, ACTOR, "R1", member_ref="M1", grams=4000, purpose="mugs"
    )
    assert drawn["remaining_grams"] == 6000
    # STONE6 costs 240c/kg: 4kg of reclaim saves 960c.
    assert drawn["drawn_saved_cents"] == 960
    assert drawn["saved_cents"] == 960
    done = reclaim.use_batch(store, ACTOR, "R1", member_ref="M1", grams=6000)
    assert done["status"] == "used_up"
    with pytest.raises(TransitionError, match="only ready"):
        reclaim.use_batch(store, ACTOR, "R1", member_ref="M1", grams=1)


def test_discard_needs_note_and_blocks_moisture() -> None:
    store = seeded()
    reclaim.add_batch(store, ACTOR, code="R1", clay_ref="STONE6")
    with pytest.raises(ValidationError, match="needs a note"):
        reclaim.advance_batch(store, ACTOR, "R1", "discard")
    gone = reclaim.advance_batch(
        store, ACTOR, "R1", "discard", note="mould through the bucket"
    )
    assert gone["status"] == "discarded"
    with pytest.raises(TransitionError, match="moisture is measured"):
        reclaim.record_moisture(store, ACTOR, "R1", moisture=30.0)
    with pytest.raises(NotFoundError):
        reclaim.get_batch(store, "NOPE")
    with pytest.raises(ConflictError, match="already exists"):
        reclaim.add_batch(store, ACTOR, code="R1", clay_ref="STONE6")
    with pytest.raises(ValidationError, match="target moisture"):
        reclaim.add_batch(
            store, ACTOR, code="R2", clay_ref="STONE6", target_moisture=40.0
        )


def test_blend_check_weighted_moisture() -> None:
    store = seeded()
    for code, moisture in (("WET", 30.0), ("DRY", 14.0)):
        reclaim.add_batch(store, ACTOR, code=code, clay_ref="STONE6")
        reclaim.contribute(store, ACTOR, code, grams=5000)
        reclaim.advance_batch(store, ACTOR, code, "slake")
        reclaim.record_moisture(store, ACTOR, code, moisture=moisture)
    verdict = reclaim.blend_check(store, "WET", "DRY")
    assert verdict["blended_moisture_tenths"] == 220
    assert verdict["within_ready_band"]
    reclaim.add_batch(store, ACTOR, code="P1", clay_ref="PORC")
    reclaim.contribute(store, ACTOR, "P1", grams=1000)
    reclaim.advance_batch(store, ACTOR, "P1", "slake")
    reclaim.record_moisture(store, ACTOR, "P1", moisture=22.0)
    with pytest.raises(ConflictError, match="do not blend"):
        reclaim.blend_check(store, "WET", "P1")


def test_stale_and_summary_reports() -> None:
    store = seeded()
    reclaim.add_batch(store, ACTOR, code="OLD", clay_ref="STONE6", on="2026-01-01")
    ready_batch(store, code="R1")
    reclaim.use_batch(store, ACTOR, "R1", member_ref="M1", grams=2500)
    stale = reclaim.stale_batches(store, on="2026-03-15")
    assert [row["code"] for row in stale] == ["OLD"]
    assert stale[0]["days_in_stage"] == 73
    summary = reclaim.reclaim_summary(store)
    assert summary["ready_grams"] == 7500
    assert summary["recovered_grams"] == 2500
    assert summary["saved_cents"] == 600
    assert summary["by_clay"]["STONE6"]["batches"] == 2
    assert [b["code"] for b in reclaim.list_batches(store, status="ready")] == ["R1"]


def test_reclaim_cli_round_trip(tmp_path, capsys) -> None:  # type: ignore[no-untyped-def]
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
                "--price-per-kg",
                "2.40",
            ]
        )
        == 0
    )
    assert main(base + ["reclaim", "add", "R1", "--clay", "STONE6"]) == 0
    assert main(base + ["reclaim", "contribute", "R1", "--grams", "8000"]) == 0
    assert main(base + ["reclaim", "slake", "R1"]) == 0
    assert main(base + ["reclaim", "moisture", "R1", "--moisture", "22.0"]) == 0
    assert main(base + ["reclaim", "dry", "R1"]) == 0
    assert main(base + ["reclaim", "wedge", "R1"]) == 0
    assert main(base + ["reclaim", "ready", "R1"]) == 0
    assert (
        main(
            base
            + [
                "reclaim",
                "use",
                "R1",
                "--member",
                "M1",
                "--grams",
                "3000",
            ]
        )
        == 0
    )
    assert main(["--db", db, "reclaim", "summary"]) == 0
    out = capsys.readouterr().out
    assert "ready 5000g" in out
    assert main(["--db", db, "--json", "reclaim", "show", "R1"]) == 0
    assert '"clay_code": "STONE6"' in capsys.readouterr().out
