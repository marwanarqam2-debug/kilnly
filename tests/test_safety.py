"""Safety register tests: chemicals, cleaning, ventilation gate."""

from __future__ import annotations

import pytest
from helpers import (
    ACTOR,
    make_store,
    seed_bisque_schedule,
    seed_clay,
    seed_drying_piece,
    seed_kiln,
    seed_member,
)

from kilnly import firings, loads, maintenance, materials, safety
from kilnly.cli import main
from kilnly.errors import ConflictError, NotFoundError, TransitionError, ValidationError


def test_chemical_storage_rules_and_requirements():
    store = make_store()
    with pytest.raises(ValidationError, match="chemical_store"):
        safety.add_chemical(
            store,
            ACTOR,
            code="COBALT",
            name="Cobalt carbonate",
            hazard="toxic",
            storage_area="glaze_room",
            ppe="mask",
            sds_filed_on="2026-01-01",
        )
    with pytest.raises(ValidationError, match="kiln_room"):
        safety.add_chemical(
            store,
            ACTOR,
            code="METHS",
            name="Methylated spirits",
            hazard="flammable",
            storage_area="kiln_room",
            ppe="gloves",
            sds_filed_on="2026-01-01",
        )
    with pytest.raises(ValidationError, match="PPE"):
        safety.add_chemical(
            store,
            ACTOR,
            code="SILICA",
            name="Silica",
            hazard="silica",
        )
    with pytest.raises(ValidationError, match="SDS"):
        safety.add_chemical(
            store,
            ACTOR,
            code="ASH",
            name="Soda ash",
            hazard="corrosive",
            ppe="gloves and goggles",
        )
    with pytest.raises(ValidationError, match="expiry"):
        safety.add_chemical(
            store,
            ACTOR,
            code="X1",
            name="X",
            sds_expires_on="2027-01-01",
        )
    with pytest.raises(ValidationError, match="after"):
        safety.add_chemical(
            store,
            ACTOR,
            code="X1",
            name="X",
            sds_filed_on="2026-01-01",
            sds_expires_on="2026-01-01",
        )
    with pytest.raises(ValidationError, match="negative"):
        safety.add_chemical(
            store,
            ACTOR,
            code="X1",
            name="X",
            max_quantity_grams=-1,
        )
    chem = safety.add_chemical(
        store,
        ACTOR,
        code="COBALT",
        name="Cobalt carbonate",
        hazard="toxic",
        ppe="respirator and gloves",
        sds_filed_on="2026-01-01",
        sds_expires_on="2027-01-01",
        max_quantity_grams=500,
    )
    assert chem["status"] == "active"
    assert chem["sds_state"] in ("current", "expiring", "expired")
    with pytest.raises(ConflictError):
        safety.add_chemical(store, ACTOR, code="COBALT", name="Again")
    with pytest.raises(NotFoundError):
        safety.get_chemical(store, "NOPE")


def test_chemical_linked_material_limit_and_hazard_match():
    store = make_store()
    materials.add_material(
        store,
        ACTOR,
        code="SIL",
        name="silica",
        hazard="silica",
        reorder_grams=1000,
    )
    materials.move_stock(
        store,
        ACTOR,
        "SIL",
        kind="purchase",
        grams=5000,
        unit_cost_cents_per_kg=200,
        on="2026-03-01",
    )
    with pytest.raises(ValidationError, match="registered as"):
        safety.add_chemical(
            store,
            ACTOR,
            code="SILC",
            name="Silica",
            hazard="toxic",
            material_ref="SIL",
            ppe="mask",
            sds_filed_on="2026-01-01",
        )
    chem = safety.add_chemical(
        store,
        ACTOR,
        code="SILC",
        name="Silica",
        hazard="silica",
        storage_area="glaze_room",
        material_ref="SIL",
        ppe="respirator",
        max_quantity_grams=3000,
    )
    assert chem["stock_grams"] == 5000
    assert chem["over_limit"] is True
    listed = safety.list_chemicals(store, hazard="silica", storage_area="glaze_room")
    assert [c["code"] for c in listed] == ["SILC"]
    assert safety.list_chemicals(store, status="quarantined") == []
    with pytest.raises(ValidationError):
        safety.list_chemicals(store, hazard="radioactive")


def test_chemical_quarantine_reactivate_retire_and_sds():
    store = make_store()
    safety.add_chemical(
        store,
        ACTOR,
        code="BORAX",
        name="Borax",
        hazard="toxic",
        ppe="gloves",
        sds_filed_on="2025-01-01",
        sds_expires_on="2026-03-20",
    )
    chem = safety.get_chemical(store, "BORAX", on="2026-03-01")
    assert chem["sds_state"] == "expiring"
    assert (
        safety.get_chemical(store, "BORAX", on="2026-04-01")["sds_state"] == "expired"
    )
    with pytest.raises(ValidationError, match="note"):
        safety.quarantine_chemical(store, ACTOR, "BORAX")
    chem = safety.quarantine_chemical(
        store, ACTOR, "BORAX", note="container split, bagged"
    )
    assert chem["status"] == "quarantined"
    with pytest.raises(TransitionError):
        safety.quarantine_chemical(store, ACTOR, "BORAX", note="again")
    chem = safety.reactivate_chemical(
        store, ACTOR, "BORAX", note="rebottled and relabelled"
    )
    assert chem["status"] == "active"
    with pytest.raises(ValidationError, match="after"):
        safety.renew_sds(
            store,
            ACTOR,
            "BORAX",
            filed_on="2026-03-02",
            expires_on="2026-03-02",
        )
    chem = safety.renew_sds(
        store,
        ACTOR,
        "BORAX",
        filed_on="2026-03-02",
        expires_on="2029-03-02",
    )
    assert chem["sds_state"] == "current"
    chem = safety.retire_chemical(store, ACTOR, "BORAX", note="used up")
    assert chem["status"] == "retired"
    with pytest.raises(TransitionError):
        safety.renew_sds(store, ACTOR, "BORAX", filed_on="2026-03-03")
    with pytest.raises(TransitionError):
        safety.retire_chemical(store, ACTOR, "BORAX", note="again")


def test_cleaning_refuses_dry_sweep_and_tracks_intervals():
    store = make_store()
    with pytest.raises(ValidationError, match="silica"):
        safety.record_cleaning(
            store,
            ACTOR,
            area="glaze_room",
            method="dry_sweep",
            on="2026-03-01",
        )
    row = safety.record_cleaning(
        store,
        ACTOR,
        area="chemical_store",
        method="dry_sweep",
        on="2026-03-01",
    )
    assert row["next_due_on"] == "2026-03-31"
    row = safety.record_cleaning(
        store,
        ACTOR,
        area="glaze_room",
        method="wet_mop",
        minutes=45,
        on="2026-03-01",
        notes="around the glaze bins",
    )
    assert row["next_due_on"] == "2026-03-08"
    with pytest.raises(ValidationError):
        safety.record_cleaning(store, ACTOR, area="glaze_room", minutes=-1)
    with pytest.raises(ValidationError):
        safety.record_cleaning(store, ACTOR, area="roof")
    with pytest.raises(ValidationError):
        safety.list_cleaning(store, limit=0)
    assert len(safety.list_cleaning(store, area="glaze_room")) == 1
    status = {r["area"]: r for r in safety.cleaning_status(store, on="2026-03-10")}
    assert status["glaze_room"]["overdue"] is True
    assert status["glaze_room"]["days_overdue"] == 2
    assert status["kiln_room"]["cleaned_on"] is None
    assert status["chemical_store"]["overdue"] is False


def _ready_load(store):
    seed_member(store)
    seed_clay(store)
    seed_kiln(store)
    seed_bisque_schedule(store)
    seed_drying_piece(store)
    loads.add_load(store, ACTOR, code="L1", kiln_ref="K1", schedule_ref="BISQUE04")
    loads.add_piece(store, ACTOR, "L1", piece_ref="P1", on="2026-03-06")
    loads.mark_ready(store, ACTOR, "L1")


def test_ventilation_gate_blocks_failed_and_overdue():
    store = make_store()
    _ready_load(store)
    clearance = safety.ventilation_clearance(store, on="2026-03-07")
    assert clearance["state"] == "never_checked"
    assert clearance["cleared"] is True
    maintenance.record_safety_check(
        store,
        ACTOR,
        area="kiln_room",
        kind="ventilation",
        result="fail",
        on="2026-03-05",
        notes="extractor belt snapped",
    )
    clearance = safety.ventilation_clearance(store, on="2026-03-07")
    assert clearance["state"] == "failed"
    with pytest.raises(TransitionError, match="ventilation"):
        firings.start_firing(
            store, ACTOR, code="F1", load_ref="L1", started_on="2026-03-07"
        )
    maintenance.record_safety_check(
        store,
        ACTOR,
        area="kiln_room",
        kind="ventilation",
        result="pass",
        on="2026-03-06",
    )
    firing = firings.start_firing(
        store, ACTOR, code="F1", load_ref="L1", started_on="2026-03-07"
    )
    assert firing["status"] == "firing"
    # A pass lapses after its 30-day interval.
    clearance = safety.ventilation_clearance(store, on="2026-04-20")
    assert clearance["state"] == "overdue"
    assert clearance["days_overdue"] == 15
    with pytest.raises(TransitionError):
        safety.require_ventilation_clearance(store, on="2026-04-20")


def test_safety_attention_report():
    store = make_store()
    safety.add_chemical(
        store,
        ACTOR,
        code="BORAX",
        name="Borax",
        hazard="toxic",
        ppe="gloves",
        sds_filed_on="2025-01-01",
        sds_expires_on="2026-02-01",
    )
    safety.quarantine_chemical(store, ACTOR, "BORAX", note="suspect label")
    safety.record_cleaning(
        store, ACTOR, area="studio", method="hepa_vacuum", on="2026-02-01"
    )
    report = safety.safety_attention(store, on="2026-03-01")
    assert report["chemicals_registered"] == 1
    assert [c["code"] for c in report["chemicals_quarantined"]] == ["BORAX"]
    assert [c["code"] for c in report["sds_expired"]] == ["BORAX"]
    overdue_areas = {r["area"] for r in report["cleaning_overdue"]}
    assert "studio" in overdue_areas and "kiln_room" in overdue_areas
    assert report["ventilation"]["state"] == "never_checked"


def test_safety_cli_round_trip(tmp_path, capsys):
    db = str(tmp_path / "studio.db")
    base = ["--db", db, "--actor", "front-desk"]
    assert main(base + ["init"]) == 0
    assert (
        main(
            base
            + [
                "safety",
                "chemical-add",
                "BORAX",
                "--name",
                "Borax",
                "--hazard",
                "toxic",
                "--ppe",
                "gloves",
                "--sds-filed",
                "2026-01-01",
                "--sds-expires",
                "2029-01-01",
            ]
        )
        == 0
    )
    assert main(base + ["safety", "chemical-list"]) == 0
    assert main(base + ["safety", "chemical-show", "BORAX"]) == 0
    assert (
        main(
            base
            + [
                "safety",
                "cleaning-record",
                "--area",
                "glaze_room",
                "--method",
                "wet_mop",
                "--minutes",
                "30",
                "--on",
                "2026-03-01",
            ]
        )
        == 0
    )
    # Dry sweeping the glaze room is unusable input: exit 2.
    assert (
        main(
            base
            + [
                "safety",
                "cleaning-record",
                "--area",
                "glaze_room",
                "--method",
                "dry_sweep",
                "--on",
                "2026-03-01",
            ]
        )
        == 2
    )
    assert main(base + ["safety", "cleaning-list"]) == 0
    assert main(base + ["safety", "cleaning-status", "--on", "2026-03-05"]) == 0
    assert main(base + ["safety", "clearance", "--on", "2026-03-05"]) == 0
    assert main(base + ["safety", "attention", "--on", "2026-03-05"]) == 0
    assert (
        main(
            base
            + [
                "safety",
                "chemical-quarantine",
                "BORAX",
                "--note",
                "split bag",
            ]
        )
        == 0
    )
    assert (
        main(
            base
            + [
                "safety",
                "chemical-reactivate",
                "BORAX",
                "--note",
                "rebottled",
            ]
        )
        == 0
    )
    assert (
        main(
            base
            + [
                "safety",
                "chemical-sds",
                "BORAX",
                "--filed",
                "2026-03-02",
                "--expires",
                "2029-03-02",
            ]
        )
        == 0
    )
    assert (
        main(
            base
            + [
                "safety",
                "chemical-retire",
                "BORAX",
                "--note",
                "used up",
            ]
        )
        == 0
    )
    out = capsys.readouterr().out
    assert "BORAX" in out
