"""Costing tests: build-up, finalising, pricing and margins."""

from __future__ import annotations

import pytest
from helpers import (
    ACTOR,
    make_store,
    seed_clay,
    seed_glaze,
    seed_member,
    seed_piece,
)

from kilnly import buckets, costing, pieces, sales
from kilnly.cli import main
from kilnly.errors import ConflictError, TransitionError, ValidationError


def seeded(store):
    seed_member(store)
    seed_clay(store)  # 240 cents/kg
    seed_glaze(store)
    return seed_piece(store)  # 350 g mug


def finished_piece(store, code="P1", price_cents=0):
    seed_piece(store, code=code)
    pieces.advance(store, ACTOR, code, "trim", on="2026-03-02")
    pieces.advance(store, ACTOR, code, "dry", on="2026-03-02")
    pieces.advance(store, ACTOR, code, "bisque", on="2026-03-10")
    pieces.advance(store, ACTOR, code, "glaze", glaze_ref="TENMOKU", on="2026-03-11")
    pieces.advance(store, ACTOR, code, "glaze-fire", on="2026-03-12")
    return pieces.advance(
        store, ACTOR, code, "finish", on="2026-03-13", price_cents=price_cents
    )


def test_cost_build_up_from_records():
    store = make_store()
    seeded(store)
    sheet = costing.add_cost_sheet(
        store,
        ACTOR,
        piece_ref="P1",
        labour_minutes=60,
        labour_rate_cents_per_hour=2000,
        wastage=10.0,
        overhead=15.0,
        markup=100.0,
        on="2026-03-05",
    )
    # clay: 350g * 240c/kg = 84c, +10% wastage = 92c
    assert sheet["clay_cents"] == 92
    assert sheet["labour_cents"] == 2000
    assert sheet["glaze_cents"] == 0  # not glazed yet
    assert sheet["firing_cents"] == 0
    subtotal = 92 + 2000
    assert sheet["overhead_cents"] == subtotal * 150 // 1000
    total = subtotal + sheet["overhead_cents"]
    assert sheet["total_cents"] == total
    assert sheet["suggested_cents"] % 50 == 0
    assert sheet["suggested_cents"] >= total * 2


def test_one_draft_per_piece_and_final_is_immutable():
    store = make_store()
    seeded(store)
    sheet = costing.add_cost_sheet(
        store,
        ACTOR,
        piece_ref="P1",
        labour_minutes=30,
        labour_rate_cents_per_hour=2000,
    )
    with pytest.raises(ConflictError):
        costing.add_cost_sheet(store, ACTOR, piece_ref="P1")
    costing.finalise_cost_sheet(store, ACTOR, sheet["id"])
    with pytest.raises(TransitionError):
        costing.discard_cost_sheet(store, ACTOR, sheet["id"])
    # a fresh sheet may supersede the final one
    again = costing.add_cost_sheet(
        store,
        ACTOR,
        piece_ref="P1",
        labour_minutes=45,
        labour_rate_cents_per_hour=2000,
    )
    assert again["status"] == "draft"
    costing.discard_cost_sheet(store, ACTOR, again["id"])
    assert costing.list_cost_sheets(store, piece_ref="P1")[0]["status"] == "final"


def test_zero_sheet_cannot_finalise_and_other_needs_note():
    store = make_store()
    seed_member(store)
    seed_clay(store, price_cents_per_kg=0)
    seed_piece(store, weight_grams=0)
    sheet = costing.add_cost_sheet(store, ACTOR, piece_ref="P1", wastage=0)
    assert sheet["total_cents"] == 0
    with pytest.raises(TransitionError):
        costing.finalise_cost_sheet(store, ACTOR, sheet["id"])
    with pytest.raises(ValidationError):
        costing.add_cost_sheet(store, ACTOR, piece_ref="P1", other_cents=500)


def test_glaze_cost_uses_recorded_dips():
    store = make_store()
    seeded(store)
    buckets.add_bucket(
        store,
        ACTOR,
        code="B-TEN",
        glaze_ref="TENMOKU",
        capacity_ml=10000,
        volume_ml=8000,
        mixed_on="2026-03-01",
    )
    pieces.advance(store, ACTOR, "P1", "trim", on="2026-03-02")
    pieces.advance(store, ACTOR, "P1", "dry", on="2026-03-02")
    pieces.advance(store, ACTOR, "P1", "bisque", on="2026-03-10")
    dip = buckets.dip_piece(
        store, ACTOR, "B-TEN", piece_ref="P1", coats=2, on="2026-03-11"
    )
    sheet = costing.add_cost_sheet(
        store,
        ACTOR,
        piece_ref="P1",
        glaze_cost_cents_per_litre=3000,
        labour_minutes=30,
        labour_rate_cents_per_hour=2000,
    )
    assert sheet["glaze_volume_ml"] == dip["dip_volume_ml"]
    assert sheet["glaze_volume_source"] == "recorded dips"
    assert sheet["glaze_cents"] == dip["dip_volume_ml"] * 3000 // 1000


def test_apply_price_and_underpriced_report():
    store = make_store()
    seed_member(store)
    seed_clay(store)
    seed_glaze(store)
    finished_piece(store, price_cents=1000)
    rows = costing.underpriced_report(store)
    assert rows[0]["reason"] == "no final cost sheet"
    sheet = costing.add_cost_sheet(
        store,
        ACTOR,
        piece_ref="P1",
        labour_minutes=120,
        labour_rate_cents_per_hour=2500,
    )
    with pytest.raises(TransitionError):
        costing.apply_suggested_price(store, ACTOR, sheet["id"])
    costing.finalise_cost_sheet(store, ACTOR, sheet["id"])
    rows = costing.underpriced_report(store)
    assert rows[0]["shortfall_cents"] > 0
    costing.apply_suggested_price(store, ACTOR, sheet["id"])
    piece = pieces.get_piece(store, "P1")
    assert piece["price_cents"] == sheet["suggested_cents"]
    assert costing.underpriced_report(store) == []


def test_margin_report_against_actual_sale():
    store = make_store()
    seed_member(store)
    seed_clay(store)
    seed_glaze(store)
    finished_piece(store, price_cents=6000)
    sheet = costing.add_cost_sheet(
        store,
        ACTOR,
        piece_ref="P1",
        labour_minutes=60,
        labour_rate_cents_per_hour=2000,
    )
    costing.finalise_cost_sheet(store, ACTOR, sheet["id"])
    sales.record_sale(store, ACTOR, piece_ref="P1", buyer="Ana", on="2026-03-20")
    rows = costing.margin_report(store)
    assert len(rows) == 1
    assert rows[0]["fetched_cents"] == 6000
    assert rows[0]["margin_cents"] == 6000 - sheet["total_cents"]
    assert rows[0]["below_cost"] is False
    summary = costing.costing_summary(store)
    assert summary["sold_with_margin"] == 1
    assert summary["total_margin_cents"] == rows[0]["margin_cents"]
    with pytest.raises(ConflictError):
        costing.apply_suggested_price(store, ACTOR, sheet["id"])


def test_broken_piece_cannot_be_costed():
    store = make_store()
    seeded(store)
    pieces.advance(store, ACTOR, "P1", "break", on="2026-03-03")
    with pytest.raises(TransitionError):
        costing.add_cost_sheet(store, ACTOR, piece_ref="P1")


def test_costing_cli(tmp_path, capsys):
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
                "--weight",
                "350",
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
                "costing",
                "add",
                "--piece",
                "P1",
                "--labour-minutes",
                "60",
                "--labour-rate",
                "20.00",
            ]
        )
        == 0
    )
    assert main(base + ["costing", "finalise", "1"]) == 0
    assert main(base + ["costing", "summary"]) == 0
    out = capsys.readouterr().out
    assert "suggested" in out
    assert "cost sheets: 1" in out
