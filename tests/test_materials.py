"""Materials: ledger stock, average cost, glaze batch consumption."""

from __future__ import annotations

import pytest
from helpers import ACTOR, make_store, seed_clay, seed_glaze, seed_member

from kilnly import materials
from kilnly.cli import main
from kilnly.errors import ConflictError, NotFoundError, TransitionError, ValidationError
from kilnly.store import Store

INGREDIENTS = (
    ("FELD", "potash feldspar", "none"),
    ("SILICA", "silica", "silica"),
    ("WHITING", "whiting", "none"),
    ("IRON", "red iron oxide", "toxic"),
)


def seeded(stock_grams: int = 10000) -> Store:
    store = make_store()
    seed_member(store)
    seed_clay(store)
    seed_glaze(store)
    for code, name, hazard in INGREDIENTS:
        materials.add_material(
            store,
            ACTOR,
            code=code,
            name=name,
            hazard=hazard,
            reorder_grams=1000,
        )
        materials.move_stock(
            store,
            ACTOR,
            code,
            kind="purchase",
            grams=stock_grams,
            unit_cost_cents_per_kg=200,
            on="2026-03-01",
        )
    return store


def test_purchase_consume_and_average_cost() -> None:
    store = seeded()
    material = materials.get_material(store, "SILICA")
    assert material["stock_grams"] == 10000
    assert material["average_cost_cents_per_kg"] == 200
    assert material["stock_value_cents"] == 2000
    materials.move_stock(
        store,
        ACTOR,
        "SILICA",
        kind="purchase",
        grams=10000,
        unit_cost_cents_per_kg=400,
        on="2026-03-02",
    )
    material = materials.get_material(store, "SILICA")
    assert material["average_cost_cents_per_kg"] == 300
    assert material["last_cost_cents_per_kg"] == 400
    used = materials.move_stock(
        store,
        ACTOR,
        "SILICA",
        kind="consume",
        grams=5000,
        on="2026-03-03",
        safety_ack=True,
    )
    assert used["stock_grams"] == 15000
    assert used["movement_value_cents"] == 1500


def test_stock_never_goes_negative() -> None:
    store = seeded()
    with pytest.raises(ConflictError, match="only 10000g"):
        materials.move_stock(store, ACTOR, "WHITING", kind="consume", grams=10001)
    with pytest.raises(ConflictError, match="only 10000g"):
        materials.move_stock(store, ACTOR, "WHITING", kind="waste", grams=20000)
    with pytest.raises(ValidationError, match="positive"):
        materials.move_stock(store, ACTOR, "WHITING", kind="purchase", grams=0)


def test_hazard_needs_safety_ack() -> None:
    store = seeded()
    with pytest.raises(TransitionError, match="safety acknowledgement"):
        materials.move_stock(store, ACTOR, "IRON", kind="consume", grams=10)
    ok = materials.move_stock(
        store, ACTOR, "IRON", kind="consume", grams=10, safety_ack=True
    )
    assert ok["stock_grams"] == 9990
    # Waste of a hazard is disposal, not handling for use: allowed.
    materials.move_stock(store, ACTOR, "IRON", kind="waste", grams=10)


def test_adjust_and_stocktake() -> None:
    store = seeded()
    with pytest.raises(ValidationError, match="needs a note"):
        materials.move_stock(store, ACTOR, "WHITING", kind="adjust", grams=-5)
    with pytest.raises(ValidationError, match="zero grams"):
        materials.move_stock(store, ACTOR, "WHITING", kind="adjust", grams=0, note="x")
    counted = materials.stocktake(
        store, ACTOR, "WHITING", counted_grams=9400, on="2026-03-10"
    )
    assert counted["stock_grams"] == 9400
    assert counted["movement_grams"] == -600
    same = materials.stocktake(store, ACTOR, "WHITING", counted_grams=9400)
    assert same["movement_id"] is None
    with pytest.raises(ValidationError, match="must not be negative"):
        materials.stocktake(store, ACTOR, "WHITING", counted_grams=-1)
    ledger = materials.movements(store, "WHITING")
    assert ledger[0]["kind"] == "adjust"


def test_duplicate_name_and_discontinue_rules() -> None:
    store = seeded()
    with pytest.raises(ConflictError, match="already exists"):
        materials.add_material(store, ACTOR, code="SIL2", name="Silica")
    with pytest.raises(ConflictError, match="already exists"):
        materials.add_material(store, ACTOR, code="SILICA", name="quartz")
    with pytest.raises(TransitionError, match="still has"):
        materials.discontinue_material(store, ACTOR, "WHITING")
    materials.move_stock(store, ACTOR, "WHITING", kind="waste", grams=10000)
    gone = materials.discontinue_material(store, ACTOR, "WHITING")
    assert gone["status"] == "discontinued"
    with pytest.raises(TransitionError, match="cannot be purchased"):
        materials.move_stock(store, ACTOR, "WHITING", kind="purchase", grams=100)


def test_mix_glaze_consumes_whole_batch() -> None:
    store = seeded()
    batch = materials.consume_glaze_batch(
        store,
        ACTOR,
        "TENMOKU",
        total_grams=2000,
        on="2026-03-05",
        safety_ack=True,
    )
    by_code = {line["material_code"]: line for line in batch["lines"]}
    assert by_code["FELD"]["grams"] == 900
    assert by_code["SILICA"]["grams"] == 600
    assert by_code["IRON"]["grams"] == 200
    assert batch["materials_cost_cents"] == 400
    assert materials.get_material(store, "FELD")["stock_grams"] == 9100


def test_mix_glaze_refuses_atomically() -> None:
    store = seeded(stock_grams=500)
    with pytest.raises(ConflictError, match="batch needs"):
        materials.consume_glaze_batch(
            store, ACTOR, "TENMOKU", total_grams=2000, safety_ack=True
        )
    # Nothing was consumed by the refused batch.
    assert materials.get_material(store, "FELD")["stock_grams"] == 500
    with pytest.raises(TransitionError, match="safety acknowledgement"):
        materials.consume_glaze_batch(store, ACTOR, "TENMOKU", total_grams=100)


def test_mix_glaze_missing_material() -> None:
    store = make_store()
    seed_member(store)
    seed_clay(store)
    seed_glaze(store)
    with pytest.raises(NotFoundError, match="no material registered"):
        materials.consume_glaze_batch(
            store, ACTOR, "TENMOKU", total_grams=100, safety_ack=True
        )


def test_reorder_and_summary() -> None:
    store = seeded()
    materials.move_stock(
        store, ACTOR, "WHITING", kind="consume", grams=9500, on="2026-03-05"
    )
    report = materials.reorder_report(store)
    assert [row["code"] for row in report] == ["WHITING"]
    assert report[0]["suggested_grams"] == 1500
    assert report[0]["estimated_cost_cents"] == 300
    summary = materials.stock_summary(store)
    assert summary["below_reorder"] == 1
    assert summary["hazardous"] == 2
    assert summary["by_kind"]["glaze_ingredient"]["materials"] == 4
    assert len(materials.list_materials(store, hazard="toxic")) == 1
    with pytest.raises(ValidationError):
        materials.list_materials(store, kind="bogus")


def test_clay_material_link() -> None:
    store = seeded()
    material = materials.add_material(
        store,
        ACTOR,
        code="STONE6-BAG",
        name="speckled stoneware bags",
        kind="clay",
        clay_ref="STONE6",
        reorder_grams=25000,
    )
    assert material["clay_code"] == "STONE6"
    assert material["below_reorder"] is True


def test_material_cli(tmp_path, capsys) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "studio.db")
    base = ["--db", db, "--actor", "desk"]
    assert main(base + ["init"]) == 0
    assert (
        main(
            base
            + [
                "material",
                "add",
                "SILICA",
                "--name",
                "silica",
                "--hazard",
                "silica",
                "--reorder",
                "1000",
            ]
        )
        == 0
    )
    assert (
        main(
            base
            + [
                "material",
                "purchase",
                "SILICA",
                "--grams",
                "5000",
                "--cost-per-kg",
                "2.00",
                "--on",
                "2026-03-01",
            ]
        )
        == 0
    )
    assert (
        main(base + ["material", "consume", "SILICA", "--grams", "500", "--safety-ack"])
        == 0
    )
    assert main(base + ["material", "list"]) == 0
    assert main(base + ["material", "movements", "SILICA"]) == 0
    assert main(base + ["material", "reorder"]) == 0
    assert main(base + ["material", "summary"]) == 0
    assert main(base + ["material", "stocktake", "SILICA", "--counted", "4400"]) == 0
    out = capsys.readouterr().out
    assert "silica" in out
    assert "stock value" in out
