"""Waste tests: drum rules, segregation, manifests, safety gate."""

from __future__ import annotations

import pytest
from helpers import ACTOR, make_store, seed_glaze, seed_member

from kilnly import glazes, maintenance, safety, waste
from kilnly.cli import main
from kilnly.errors import (
    CompatibilityError,
    ConflictError,
    NotFoundError,
    TransitionError,
    ValidationError,
)
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store)
    seed_glaze(store)
    safety.add_chemical(
        store,
        ACTOR,
        code="LEAD",
        name="Lead bisilicate",
        hazard="toxic",
        ppe="mask, gloves",
        sds_filed_on="2026-01-01",
        sds_expires_on="2027-01-01",
    )
    safety.add_chemical(
        store,
        ACTOR,
        code="SILICA",
        name="Silica flour",
        hazard="silica",
        storage_area="glaze_room",
        ppe="mask",
    )
    safety.add_chemical(
        store,
        ACTOR,
        code="SOLVENT",
        name="Brush solvent",
        hazard="flammable",
        storage_area="studio",
        ppe="gloves",
        sds_filed_on="2026-01-01",
    )
    return store


def lead_drum(store: Store, code: str = "DRUM1", fill: float = 40.0) -> dict:
    waste.add_drum(
        store,
        ACTOR,
        code=code,
        hazard_class="lead_glaze",
        capacity_litres=60,
        opened_on="2026-01-02",
    )
    if fill:
        waste.add_waste(
            store,
            ACTOR,
            code,
            volume_litres=fill,
            chemical_ref="LEAD",
            member_ref="M1",
            on="2026-01-03",
        )
    return waste.get_drum(store, code)


def test_drum_additions_and_compatibility() -> None:
    store = seeded()
    with pytest.raises(ValidationError, match="chemical_store"):
        waste.add_drum(
            store, ACTOR, code="X1", hazard_class="lead_glaze", location="studio"
        )
    with pytest.raises(ValidationError, match="kiln_room"):
        waste.add_drum(
            store,
            ACTOR,
            code="X1",
            hazard_class="silica_slurry",
            location="kiln_room",
        )
    drum = lead_drum(store)
    assert drum["fill"] == "40.0L"
    assert drum["fill_percent_tenths"] == 666
    assert drum["pickup_deadline_on"] == "2026-04-03"
    assert drum["inspection_due_on"] == "2026-02-01"
    with pytest.raises(CompatibilityError, match="belongs in"):
        waste.add_waste(store, ACTOR, "DRUM1", volume_litres=1, chemical_ref="SILICA")
    with pytest.raises(CompatibilityError, match="never"):
        waste.add_waste(store, ACTOR, "DRUM1", volume_litres=1, chemical_ref="SOLVENT")
    with pytest.raises(ConflictError, match="does not fit"):
        waste.add_waste(
            store, ACTOR, "DRUM1", volume_litres=25, description="more sludge"
        )
    with pytest.raises(ValidationError, match="names its source"):
        waste.add_waste(store, ACTOR, "DRUM1", volume_litres=1)
    with pytest.raises(ValidationError, match="positive"):
        waste.add_waste(store, ACTOR, "DRUM1", volume_litres=0, description="nothing")
    # Non-food-safe glaze sludge does not go in the silica drum.
    glazes.add_glaze(
        store,
        ACTOR,
        code="RAKU",
        name="Raku copper",
        cone_min="06",
        cone_max="04",
        finish="matte",
        food_safe=False,
    )
    waste.add_drum(
        store,
        ACTOR,
        code="SIL1",
        hazard_class="silica_slurry",
        location="glaze_room",
        opened_on="2026-01-02",
    )
    with pytest.raises(CompatibilityError, match="not food-safe"):
        waste.add_waste(store, ACTOR, "SIL1", volume_litres=2, glaze_ref="RAKU")
    drum = waste.add_waste(
        store,
        ACTOR,
        "SIL1",
        volume_litres=55,
        chemical_ref="SILICA",
        on="2026-01-04",
    )
    assert drum["pickup_deadline_on"] == "2026-07-03"
    assert [d["code"] for d in waste.fill_alerts(store)] == ["SIL1"]
    with pytest.raises(ConflictError, match="already exists"):
        waste.add_drum(store, ACTOR, code="DRUM1", hazard_class="general")
    with pytest.raises(NotFoundError):
        waste.get_drum(store, "NOPE")


def test_seal_and_inspection_quarantine() -> None:
    store = seeded()
    lead_drum(store, fill=20.0)
    with pytest.raises(ValidationError, match="less than half full"):
        waste.seal_drum(store, ACTOR, "DRUM1", on="2026-02-01")
    with pytest.raises(ValidationError, match="needs a note"):
        waste.inspect_drum(store, ACTOR, "DRUM1", result="fail", on="2026-02-01")
    drum = waste.inspect_drum(
        store,
        ACTOR,
        "DRUM1",
        result="fail",
        on="2026-02-01",
        note="lid seal cracked",
    )
    assert drum["status"] == "quarantined"
    with pytest.raises(TransitionError, match="quarantined"):
        waste.add_waste(store, ACTOR, "DRUM1", volume_litres=1, description="sludge")
    with pytest.raises(TransitionError, match="quarantined"):
        waste.seal_drum(store, ACTOR, "DRUM1", note="x")
    assert [d["code"] for d in waste.inspection_due(store, on="2026-02-02")] == [
        "DRUM1"
    ]
    drum = waste.inspect_drum(store, ACTOR, "DRUM1", result="pass", on="2026-02-03")
    assert drum["status"] == "filling"
    assert drum["inspection_due_on"] == "2026-03-05"
    drum = waste.seal_drum(
        store, ACTOR, "DRUM1", on="2026-02-04", note="hauler already booked"
    )
    assert drum["status"] == "sealed"
    # A sealed drum that fails inspection returns to sealed on a pass.
    waste.inspect_drum(
        store, ACTOR, "DRUM1", result="fail", on="2026-02-05", note="leak"
    )
    drum = waste.inspect_drum(store, ACTOR, "DRUM1", result="pass", on="2026-02-06")
    assert drum["status"] == "sealed"
    waste.add_drum(store, ACTOR, code="EMPTY", hazard_class="general")
    with pytest.raises(TransitionError, match="empty"):
        waste.seal_drum(store, ACTOR, "EMPTY", note="x")


def sealed_pair(store: Store) -> None:
    lead_drum(store, code="DRUM1", fill=40.0)
    waste.seal_drum(store, ACTOR, "DRUM1", on="2026-02-01")
    waste.add_drum(
        store,
        ACTOR,
        code="DRUM2",
        hazard_class="toxic_glaze",
        capacity_litres=60,
        opened_on="2026-01-02",
    )
    waste.add_waste(
        store,
        ACTOR,
        "DRUM2",
        volume_litres=20,
        description="glaze washings",
        on="2026-01-05",
    )
    waste.seal_drum(store, ACTOR, "DRUM2", on="2026-02-01", note="combined pickup")


def test_manifest_lifecycle_and_cost_allocation() -> None:
    store = seeded()
    sealed_pair(store)
    with pytest.raises(ValidationError, match="licence"):
        waste.create_manifest(store, ACTOR, code="MAN1", hauler="CleanHaul", licence="")
    waste.create_manifest(
        store,
        ACTOR,
        code="MAN1",
        hauler="CleanHaul",
        licence="LIC-123",
        scheduled_on="2026-02-10",
        cost_cents=9000,
    )
    with pytest.raises(TransitionError, match="carries no drums"):
        waste.schedule_manifest(store, ACTOR, "MAN1")
    waste.add_drum_to_manifest(store, ACTOR, "MAN1", drum_ref="DRUM1")
    manifest = waste.add_drum_to_manifest(store, ACTOR, "MAN1", drum_ref="DRUM2")
    assert manifest["drum_count"] == 2
    waste.create_manifest(store, ACTOR, code="MAN2", hauler="Other", licence="LIC-9")
    with pytest.raises(ConflictError, match="already on manifest"):
        waste.add_drum_to_manifest(store, ACTOR, "MAN2", drum_ref="DRUM1")
    with pytest.raises(TransitionError, match="schedule it"):
        waste.collect_manifest(store, ACTOR, "MAN1", on="2026-02-10")
    waste.schedule_manifest(store, ACTOR, "MAN1")
    manifest = waste.collect_manifest(store, ACTOR, "MAN1", on="2026-02-10")
    assert manifest["status"] == "collected"
    # $90 over 40L + 20L allocates $60 / $30 in exact cents.
    allocated = {d["code"]: d["allocated_cents"] for d in manifest["drums"]}
    assert allocated == {"DRUM1": 6000, "DRUM2": 3000}
    assert waste.get_drum(store, "DRUM1")["status"] == "collected"
    allocations = waste.cost_allocations(store)
    by_member = {row["member_code"]: row["allocated_cents"] for row in allocations}
    assert by_member == {"M1": 6000, "studio": 3000}
    with pytest.raises(ValidationError, match="before collection"):
        waste.dispose_manifest(
            store, ACTOR, "MAN1", certificate="CERT-1", on="2026-02-09"
        )
    manifest = waste.dispose_manifest(
        store, ACTOR, "MAN1", certificate="CERT-1", on="2026-02-20"
    )
    assert manifest["status"] == "disposed"
    assert waste.get_drum(store, "DRUM2")["status"] == "disposed"
    with pytest.raises(TransitionError, match="left the studio"):
        waste.inspect_drum(store, ACTOR, "DRUM1", result="pass")
    summary = waste.waste_summary(store, on="2026-02-21")
    assert summary["disposal_cost_cents"] == 9000
    assert summary["by_status"]["disposed"] == 2


def test_manifest_segregation_and_cancel() -> None:
    store = seeded()
    lead_drum(store, fill=40.0)
    waste.seal_drum(store, ACTOR, "DRUM1", on="2026-02-01")
    waste.add_drum(
        store,
        ACTOR,
        code="ACID1",
        hazard_class="corrosive",
        opened_on="2026-01-02",
    )
    waste.add_waste(
        store,
        ACTOR,
        "ACID1",
        volume_litres=35,
        description="acid washings",
        on="2026-01-06",
    )
    waste.seal_drum(store, ACTOR, "ACID1", on="2026-02-01")
    waste.create_manifest(
        store, ACTOR, code="MAN1", hauler="CleanHaul", licence="LIC-1"
    )
    waste.add_drum_to_manifest(store, ACTOR, "MAN1", drum_ref="DRUM1")
    with pytest.raises(CompatibilityError, match="does not travel"):
        waste.add_drum_to_manifest(store, ACTOR, "MAN1", drum_ref="ACID1")
    waste.add_drum(store, ACTOR, code="FILL1", hazard_class="general")
    with pytest.raises(TransitionError, match="only sealed"):
        waste.add_drum_to_manifest(store, ACTOR, "MAN1", drum_ref="FILL1")
    cancelled = waste.cancel_manifest(
        store, ACTOR, "MAN1", note="hauler lost the licence"
    )
    assert cancelled["status"] == "cancelled"
    # A cancelled manifest releases its drums.
    waste.create_manifest(store, ACTOR, code="MAN2", hauler="NewHaul", licence="LIC-2")
    manifest = waste.add_drum_to_manifest(store, ACTOR, "MAN2", drum_ref="DRUM1")
    assert manifest["drum_count"] == 1
    with pytest.raises(NotFoundError):
        waste.get_manifest(store, "NOPE")


def test_safety_check_gates_collection() -> None:
    store = seeded()
    sealed_pair(store)
    waste.create_manifest(
        store,
        ACTOR,
        code="MAN1",
        hauler="CleanHaul",
        licence="LIC-1",
        scheduled_on="2026-02-10",
    )
    waste.add_drum_to_manifest(store, ACTOR, "MAN1", drum_ref="DRUM1")
    waste.schedule_manifest(store, ACTOR, "MAN1")
    maintenance.record_safety_check(
        store,
        ACTOR,
        area="chemical_store",
        kind="chemical_storage",
        result="fail",
        on="2026-02-05",
        notes="drums unlabelled",
    )
    with pytest.raises(TransitionError, match="failed"):
        waste.collect_manifest(store, ACTOR, "MAN1", on="2026-02-10")
    maintenance.record_safety_check(
        store,
        ACTOR,
        area="chemical_store",
        kind="chemical_storage",
        result="pass",
        on="2026-02-08",
    )
    # The passing check runs ninety days; collection after that is
    # blocked until the check is renewed.
    with pytest.raises(TransitionError, match="was due"):
        waste.collect_manifest(store, ACTOR, "MAN1", on="2026-06-01")
    manifest = waste.collect_manifest(store, ACTOR, "MAN1", on="2026-02-10")
    assert manifest["status"] == "collected"
    summary = waste.waste_summary(store, on="2026-02-11")
    assert summary["chemical_store_check"]["result"] == "pass"


def test_overdue_and_inspection_reports() -> None:
    store = seeded()
    lead_drum(store, fill=10.0)
    overdue = waste.overdue_drums(store, on="2026-04-10")
    assert overdue[0]["code"] == "DRUM1"
    assert overdue[0]["days_overdue"] == 7
    due = waste.inspection_due(store, on="2026-02-15")
    assert due[0]["days_overdue"] == 14
    assert waste.overdue_drums(store, on="2026-03-01") == []
    assert len(waste.list_drums(store, hazard_class="lead_glaze")) == 1
    assert waste.parse_litres("12.5") == 125
    with pytest.raises(ValidationError, match="one decimal"):
        waste.parse_litres("12.55")
    with pytest.raises(ValidationError, match="number of litres"):
        waste.parse_litres("lots")


def test_waste_cli(tmp_path, capsys) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "studio.db")
    base = ["--db", db, "--actor", "desk"]
    assert main([*base, "init"]) == 0
    assert (
        main(
            [
                *base,
                "waste",
                "drum-add",
                "DRUM1",
                "--hazard",
                "lead_glaze",
                "--capacity",
                "60",
                "--opened",
                "2026-01-02",
            ]
        )
        == 0
    )
    assert (
        main(
            [
                *base,
                "waste",
                "add",
                "DRUM1",
                "--volume",
                "40",
                "--description",
                "lead glaze sludge",
                "--on",
                "2026-01-03",
            ]
        )
        == 0
    )
    assert main([*base, "waste", "seal", "DRUM1", "--on", "2026-02-01"]) == 0
    assert (
        main(
            [
                *base,
                "waste",
                "manifest-create",
                "MAN1",
                "--hauler",
                "CleanHaul",
                "--licence",
                "LIC-1",
                "--cost",
                "90.00",
                "--scheduled",
                "2026-02-10",
            ]
        )
        == 0
    )
    assert main([*base, "waste", "manifest-add-drum", "MAN1", "--drum", "DRUM1"]) == 0
    assert main([*base, "waste", "manifest-schedule", "MAN1"]) == 0
    assert (
        main(
            [*base, "--json", "waste", "manifest-collect", "MAN1", "--on", "2026-02-10"]
        )
        == 0
    )
    out = capsys.readouterr().out
    assert '"allocated_cents": 9000' in out
    assert (
        main(
            [
                *base,
                "waste",
                "manifest-dispose",
                "MAN1",
                "--certificate",
                "CERT-1",
                "--on",
                "2026-02-20",
            ]
        )
        == 0
    )
    assert main([*base, "waste", "drum-list"]) == 0
    assert main([*base, "waste", "manifest-list"]) == 0
    assert main([*base, "waste", "summary", "--on", "2026-02-21"]) == 0
    assert main([*base, "waste", "allocations"]) == 0
    assert main([*base, "waste", "overdue", "--on", "2026-02-21"]) == 0
    assert main(["--db", db, "waste", "drum-show", "DRUM1"]) == 0
    assert main(["--db", db, "waste", "manifest-show", "MAN1"]) == 0
