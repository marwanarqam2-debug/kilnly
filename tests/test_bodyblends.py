"""Clay body blends: recipes, computed properties, batches, draws."""

from __future__ import annotations

import pytest
from helpers import ACTOR, make_store, seed_clay, seed_member

from kilnly import bodyblends
from kilnly.cli import main
from kilnly.errors import ConflictError, TransitionError, ValidationError
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store, "M1", name="Maya")
    seed_clay(store)  # STONE6 cone 5-6, shrink 12.5, absorb 1.5, 240c/kg
    seed_clay(
        store,
        code="PORC6",
        name="Porcelain",
        shrinkage=14.0,
        absorption=0.5,
        grog=0,
        price_cents_per_kg=400,
    )
    seed_clay(
        store,
        code="EARTH04",
        name="Earthenware",
        cone_min="04",
        cone_max="04",
        shrinkage=8.0,
        absorption=12.0,
        price_cents_per_kg=120,
    )
    return store


def house_body(store: Store, code: str = "HOUSE") -> dict:
    bodyblends.add_blend(store, ACTOR, code=code, name="House stoneware", aging_days=14)
    bodyblends.add_component(store, ACTOR, code, clay_ref="STONE6", pct=70)
    bodyblends.add_component(store, ACTOR, code, clay_ref="PORC6", pct=30)
    return bodyblends.activate_blend(store, ACTOR, code)


def test_computed_properties() -> None:
    store = seeded()
    blend = house_body(store)
    assert blend["status"] == "active"
    assert blend["recipe_tenths"] == 1000
    # 0.7*12.5 + 0.3*14.0 = 12.95 -> 13.0 (tenths rounding)
    assert blend["shrinkage_tenths"] == 130
    assert blend["absorption_tenths"] == 12  # 0.7*1.5+0.3*0.5=1.2
    assert blend["price_cents_per_kg"] == 288  # 0.7*240+0.3*400
    assert blend["cone_min"] == "5"
    assert blend["cone_max"] == "6"
    assert blend["cone_overlap"] is True


def test_recipe_gates() -> None:
    store = seeded()
    bodyblends.add_blend(store, ACTOR, code="ONE", name="One clay")
    bodyblends.add_component(store, ACTOR, "ONE", clay_ref="STONE6", pct=90)
    with pytest.raises(TransitionError, match="at least 2 clays"):
        bodyblends.activate_blend(store, ACTOR, "ONE")
    bodyblends.add_component(store, ACTOR, "ONE", clay_ref="PORC6", pct=5)
    with pytest.raises(TransitionError, match="sum to 100"):
        bodyblends.activate_blend(store, ACTOR, "ONE")
    with pytest.raises(ValidationError, match="exceed 100"):
        bodyblends.add_component(store, ACTOR, "ONE", clay_ref="EARTH04", pct=10)
    with pytest.raises(ConflictError, match="already in blend"):
        bodyblends.add_component(store, ACTOR, "ONE", clay_ref="STONE6", pct=1)
    bodyblends.remove_component(store, ACTOR, "ONE", clay_ref="PORC6")
    assert bodyblends.get_blend(store, "ONE")["recipe_tenths"] == 900


def test_no_shared_cone_cannot_activate() -> None:
    store = seeded()
    bodyblends.add_blend(store, ACTOR, code="BAD", name="Impossible")
    bodyblends.add_component(store, ACTOR, "BAD", clay_ref="STONE6", pct=50)
    row = bodyblends.add_component(store, ACTOR, "BAD", clay_ref="EARTH04", pct=50)
    assert row["cone_overlap"] is False
    assert row["cone_min"] is None
    with pytest.raises(TransitionError, match="share no firing cone"):
        bodyblends.activate_blend(store, ACTOR, "BAD")


def test_batch_lifecycle_aging_and_draws() -> None:
    store = seeded()
    house_body(store)
    batch = bodyblends.add_batch(
        store, ACTOR, code="B1", blend_ref="HOUSE", total_grams=25000
    )
    assert batch["cost_cents"] == 288 * 25
    assert sum(p["grams"] for p in batch["split"]) == 25000
    split = {p["clay_code"]: p["grams"] for p in batch["split"]}
    assert split == {"STONE6": 17500, "PORC6": 7500}
    with pytest.raises(TransitionError, match="only aged"):
        bodyblends.draw_clay(store, ACTOR, "B1", member_ref="M1", grams=100)
    bodyblends.mix_batch(store, ACTOR, "B1", on="2026-04-01")
    with pytest.raises(TransitionError, match="still aging until 2026-04-15"):
        bodyblends.ready_batch(store, ACTOR, "B1", on="2026-04-10")
    row = bodyblends.ready_batch(store, ACTOR, "B1", on="2026-04-15")
    assert row["status"] == "ready"
    with pytest.raises(ValidationError, match="cannot draw"):
        bodyblends.draw_clay(store, ACTOR, "B1", member_ref="M1", grams=99999)
    row = bodyblends.draw_clay(
        store, ACTOR, "B1", member_ref="M1", grams=5000, purpose="mugs"
    )
    assert row["remaining_grams"] == 20000
    with pytest.raises(ConflictError, match="still has clay"):
        bodyblends.retire_blend(store, ACTOR, "HOUSE")
    row = bodyblends.draw_clay(store, ACTOR, "B1", member_ref="M1", grams=20000)
    assert row["status"] == "used_up"
    assert bodyblends.retire_blend(store, ACTOR, "HOUSE")["status"] == "retired"


def test_plan_compare_summary() -> None:
    store = seeded()
    house_body(store)
    bodyblends.add_blend(store, ACTOR, code="SOFT", name="Soft body")
    bodyblends.add_component(store, ACTOR, "SOFT", clay_ref="STONE6", pct=50)
    bodyblends.add_component(store, ACTOR, "SOFT", clay_ref="EARTH04", pct=50)
    plan = bodyblends.plan_size(store, "HOUSE", fired_mm=100)
    assert plan["wet_mm"] == pytest.approx(114.9, abs=0.1)
    assert plan["food_ware_ok"] is True
    soft_plan = bodyblends.plan_size(store, "SOFT", fired_mm=100)
    assert soft_plan["food_ware_ok"] is False  # absorption 6.8%
    comparison = bodyblends.compare_blends(store, "HOUSE", "SOFT")
    assert comparison["differences"]["absorption_tenths"] == 68 - 12
    bodyblends.add_batch(store, ACTOR, code="B1", blend_ref="HOUSE", total_grams=10000)
    bodyblends.mix_batch(store, ACTOR, "B1", on="2026-04-01")
    bodyblends.ready_batch(store, ACTOR, "B1", on="2026-04-20")
    summary = bodyblends.blend_summary(store)
    assert summary["active_blends"] == 1
    assert summary["ready_grams"] == 10000
    assert summary["shelf_value_cents"] == 2880
    assert len(bodyblends.list_batches(store, status="ready")) == 1
    assert len(bodyblends.list_blends(store, status="draft")) == 1


def test_discard_and_draft_batch_refusal() -> None:
    store = seeded()
    bodyblends.add_blend(store, ACTOR, code="DRAFT", name="Draft")
    with pytest.raises(TransitionError, match="active recipes"):
        bodyblends.add_batch(
            store, ACTOR, code="B1", blend_ref="DRAFT", total_grams=5000
        )
    house_body(store)
    bodyblends.add_batch(store, ACTOR, code="B2", blend_ref="HOUSE", total_grams=5000)
    assert bodyblends.discard_batch(store, ACTOR, "B2")["status"] == "discarded"
    with pytest.raises(TransitionError, match="already discarded"):
        bodyblends.discard_batch(store, ACTOR, "B2")


def test_cli_round_trip(tmp_path) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "kilnly.db")
    store = Store(db)
    seed_member(store, "M1", name="Maya")
    seed_clay(store)
    seed_clay(
        store,
        code="PORC6",
        name="Porcelain",
        shrinkage=14.0,
        absorption=0.5,
        price_cents_per_kg=400,
    )
    store.close()
    base = ["--db", db, "--actor", "maya"]
    assert main(base + ["bodyblend", "add", "HOUSE", "--name", "House"]) == 0
    assert (
        main(
            base
            + ["bodyblend", "component-add", "HOUSE", "--clay", "STONE6", "--pct", "70"]
        )
        == 0
    )
    assert (
        main(
            base
            + ["bodyblend", "component-add", "HOUSE", "--clay", "PORC6", "--pct", "30"]
        )
        == 0
    )
    assert main(base + ["bodyblend", "activate", "HOUSE"]) == 0
    assert (
        main(
            base
            + [
                "bodyblend",
                "batch-add",
                "B1",
                "--blend",
                "HOUSE",
                "--total-grams",
                "10000",
            ]
        )
        == 0
    )
    assert main(base + ["bodyblend", "batch-mix", "B1", "--on", "2026-04-01"]) == 0
    assert main(base + ["bodyblend", "batch-ready", "B1", "--on", "2026-04-20"]) == 0
    assert (
        main(base + ["bodyblend", "draw", "B1", "--member", "M1", "--grams", "2000"])
        == 0
    )
    assert (
        main(base + ["--json", "bodyblend", "plan", "HOUSE", "--fired-mm", "100"]) == 0
    )
    assert main(base + ["bodyblend", "summary"]) == 0
    assert main(base + ["bodyblend", "show", "NOPE"]) == 2
