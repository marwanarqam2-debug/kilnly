"""External firing tests: intake assessment, queue, loads, storage."""

from __future__ import annotations

import pytest
from helpers import (
    ACTOR,
    make_store,
    seed_bisque_schedule,
    seed_clay,
    seed_drying_piece,
    seed_glaze,
    seed_kiln,
    seed_member,
    seed_schedule,
)

from kilnly import billing, firings, loads
from kilnly import external_firing as ext
from kilnly.cli import main
from kilnly.errors import (
    CompatibilityError,
    ConflictError,
    NotFoundError,
    TransitionError,
    ValidationError,
)


def seeded():
    store = make_store()
    seed_member(store)
    seed_clay(store)
    seed_glaze(store)
    seed_kiln(store)
    seed_schedule(store)
    seed_bisque_schedule(store)
    return store


def add_job(store, code="X1", **overrides):
    fields = {
        "customer_name": "Nora Walkin",
        "firing_type": "bisque",
        "target_cone": "04",
        "clay_name": "unknown stoneware",
        "clay_cone_min": "5",
        "clay_cone_max": "6",
        "piece_count": 4,
        "total_weight_grams": 2000,
        "footprint_mm2": 40000,
        "max_height_mm": 120,
        "max_diameter_mm": 150,
        "received_on": "2026-03-01",
    }
    fields.update(overrides)
    return ext.add_job(store, ACTOR, code=code, **fields)


def ready_job(store, code="X1", **overrides):
    add_job(store, code, **overrides)
    ext.queue_job(store, ACTOR, code, on="2026-03-01")
    ext.assign_standalone(store, ACTOR, code, kiln_ref="K1", on="2026-03-02")
    ext.mark_fired(store, ACTOR, code, on="2026-03-03")
    return ext.mark_ready(store, ACTOR, code, on="2026-03-04")


def test_intake_pricing_and_received():
    store = seeded()
    job = add_job(store)
    assert job["status"] == "received"
    # base 500 + 4*150 pieces + 40*6 space = 1340
    assert job["price_cents"] == 1340
    assert job["price_breakdown"]["space_cents"] == 240
    priced = ext.price_job(
        firing_type="glaze",
        target_cone="10",
        piece_count=2,
        footprint_mm2=20000,
        total_weight_grams=12000,
        rush=True,
    )
    # 750 + 450 + 180 space + 36 cone (4 over 6 at 5%) + 80 heavy = 1496, +50%
    assert priced["cone_surcharge_cents"] == 36
    assert priced["heavy_cents"] == 80
    assert priced["price_cents"] == 1496 + 748
    assert ext.storage_fee_cents(40000, 0) == 0
    assert ext.storage_fee_cents(40000, 3) == 150  # 50/day minimum
    assert ext.storage_fee_cents(200000, 2) == 400


def test_intake_validation():
    store = seeded()
    with pytest.raises(ValidationError, match="exactly one customer"):
        add_job(store, member_ref="M1")
    with pytest.raises(ValidationError, match="exactly one customer"):
        add_job(store, customer_name="")
    with pytest.raises(ValidationError, match="both clay cone"):
        add_job(store, clay_cone_max="")
    with pytest.raises(ValidationError, match="inverted"):
        add_job(store, clay_cone_min="6", clay_cone_max="5")
    with pytest.raises(ValidationError, match="piece count"):
        add_job(store, piece_count=0)
    with pytest.raises(ValidationError, match="positive"):
        add_job(store, footprint_mm2=0)
    with pytest.raises(ValidationError, match="positive"):
        add_job(store, max_height_mm=0)
    with pytest.raises(ValidationError, match="unknown cone"):
        add_job(store, target_cone="99")
    with pytest.raises(ValidationError, match="email"):
        add_job(store, contact="not-an-email@")
    add_job(store)
    with pytest.raises(ConflictError):
        add_job(store)
    with pytest.raises(NotFoundError):
        ext.get_job(store, "NOPE")
    member_job = add_job(store, "X2", customer_name="", member_ref="M1")
    assert member_job["customer"] == "M1"


def test_assessment_holds_and_refusals():
    store = seeded()
    unknown = add_job(store, "X1", clay_cone_min="", clay_cone_max="")
    assert unknown["status"] == "held"
    assert "unknown clay" in unknown["hold_reason"]
    wet = add_job(store, "X2", dryness="wet")
    assert wet["status"] == "held"
    leather = add_job(store, "X3", dryness="leather_hard")
    assert leather["status"] == "held"
    hot_bisque = add_job(store, "X4", target_cone="10")
    assert hot_bisque["status"] == "refused"
    glaze_outside = add_job(
        store,
        "X5",
        firing_type="glaze",
        target_cone="10",
        glaze_name="mystery",
        glaze_food_safe=True,
        food_ware=True,
    )
    assert glaze_outside["status"] == "refused"
    undeclared = add_job(
        store,
        "X6",
        firing_type="glaze",
        target_cone="6",
        glaze_name="mystery",
        food_ware=True,
    )
    assert undeclared["status"] == "held"
    toxic = add_job(
        store,
        "X7",
        firing_type="glaze",
        target_cone="6",
        glaze_name="lead red",
        glaze_food_safe=False,
        food_ware=True,
    )
    assert toxic["status"] == "refused"
    wet_glaze = add_job(
        store,
        "X8",
        firing_type="glaze",
        target_cone="6",
        dryness="wet",
        glaze_food_safe=True,
        food_ware=True,
    )
    assert wet_glaze["status"] == "held"
    # A held job releases once the declaration arrives.
    released = ext.release_job(
        store,
        ACTOR,
        "X1",
        clay_cone_min="5",
        clay_cone_max="6",
        on="2026-03-02",
    )
    assert released["status"] == "received"
    dried = ext.release_job(store, ACTOR, "X2", dryness="bone_dry", on="2026-03-05")
    assert dried["status"] == "received"
    still = ext.release_job(store, ACTOR, "X6", glaze_food_safe=False)
    assert still["status"] == "refused"
    with pytest.raises(TransitionError):
        ext.release_job(store, ACTOR, "X1")
    with pytest.raises(ValidationError, match="both clay cone"):
        ext.release_job(store, ACTOR, "X3", clay_cone_min="5")
    with pytest.raises(ValidationError, match="inverted"):
        ext.release_job(store, ACTOR, "X3", clay_cone_min="6", clay_cone_max="5")


def test_queue_hold_refuse_and_reports():
    store = seeded()
    add_job(store, "X1", received_on="2026-03-01")
    add_job(store, "X2", received_on="2026-03-02", rush=True)
    add_job(store, "X3", clay_cone_min="", clay_cone_max="")
    queue = ext.queue_report(store, on="2026-03-04")
    assert [row["code"] for row in queue] == ["X2", "X1", "X3"]
    assert queue[1]["waiting_days"] == 3
    ext.queue_job(store, ACTOR, "X1", on="2026-03-04")
    with pytest.raises(TransitionError):
        ext.queue_job(store, ACTOR, "X1")
    with pytest.raises(ValidationError, match="note"):
        ext.hold_job(store, ACTOR, "X1")
    held = ext.hold_job(store, ACTOR, "X1", note="customer travelling")
    assert held["status"] == "held"
    ext.release_job(store, ACTOR, "X1")
    with pytest.raises(ValidationError, match="note"):
        ext.refuse_job(store, ACTOR, "X1")
    refused = ext.refuse_job(store, ACTOR, "X1", note="shelf full all month")
    assert refused["status"] == "refused"
    assert [j["code"] for j in ext.list_jobs(store, status="refused")] == ["X1"]
    assert len(ext.list_jobs(store, firing_type="bisque")) == 3
    with pytest.raises(ValidationError):
        ext.list_jobs(store, status="bogus")


def test_assign_load_shares_shelf_space():
    store = seeded()
    seed_drying_piece(store, code="P1")
    loads.add_load(store, ACTOR, code="L1", kiln_ref="K1", schedule_ref="BISQUE04")
    loads.add_piece(store, ACTOR, "L1", piece_ref="P1", on="2026-03-06")
    add_job(store, "X1")
    ext.queue_job(store, ACTOR, "X1")
    loaded = ext.assign_load(store, ACTOR, "X1", load_ref="L1", shelf_no=1)
    assert loaded["status"] == "loaded"
    assert loaded["load_code"] == "L1"
    # A second huge job cannot share the shelf.
    add_job(store, "X2", footprint_mm2=200000)
    with pytest.raises(ConflictError, match="cannot take"):
        ext.assign_load(store, ACTOR, "X2", load_ref="L1", shelf_no=1)
    # Wrong kind and wrong cone are refused.
    loads.add_load(store, ACTOR, code="G1", kiln_ref="K1", schedule_ref="GLAZE6")
    with pytest.raises(CompatibilityError, match="glaze firing"):
        ext.assign_load(store, ACTOR, "X2", load_ref="G1")
    add_job(store, "X3", target_cone="06")
    with pytest.raises(CompatibilityError, match="fires to cone 04"):
        ext.assign_load(store, ACTOR, "X3", load_ref="L1")
    add_job(store, "X3B")
    with pytest.raises(ValidationError, match="shelf must be"):
        ext.assign_load(store, ACTOR, "X3B", load_ref="L1", shelf_no=9)
    loads.mark_ready(store, ACTOR, "L1")
    add_job(store, "X4")
    with pytest.raises(TransitionError, match="planned"):
        ext.assign_load(store, ACTOR, "X4", load_ref="L1")
    with pytest.raises(TransitionError):
        ext.assign_load(store, ACTOR, "X1", load_ref="G1")


def test_standalone_fit_rules():
    store = seeded()
    add_job(store, "X1", max_diameter_mm=490)
    with pytest.raises(CompatibilityError, match="wide"):
        ext.assign_standalone(store, ACTOR, "X1", kiln_ref="K1")
    add_job(store, "X2", max_height_mm=200)
    with pytest.raises(CompatibilityError, match="tall"):
        ext.assign_standalone(store, ACTOR, "X2", kiln_ref="K1")
    add_job(
        store,
        "X3",
        firing_type="glaze",
        target_cone="14",
        clay_cone_min="10",
        clay_cone_max="14",
        glaze_food_safe=True,
    )
    with pytest.raises(CompatibilityError, match="at most"):
        ext.assign_standalone(store, ACTOR, "X3", kiln_ref="K1")
    add_job(store, "X4", footprint_mm2=900000)
    with pytest.raises(CompatibilityError, match="whole"):
        ext.assign_standalone(store, ACTOR, "X4", kiln_ref="K1")
    add_job(store, "X5")
    loaded = ext.assign_standalone(store, ACTOR, "X5", kiln_ref="K1")
    assert loaded["kiln_code"] == "K1"
    assert loaded["load_code"] is None


def test_fired_ready_damage_and_collect_walkin():
    store = seeded()
    ready = ready_job(store)
    assert ready["pickup_deadline_on"] == "2026-03-18"
    with pytest.raises(ConflictError, match="still owes"):
        ext.collect_job(store, ACTOR, "X1", on="2026-03-10")
    with pytest.raises(TransitionError, match="walk-in"):
        ext.invoice_job(store, ACTOR, "X1", on="2026-03-10")
    damaged = ext.record_damage(
        store,
        ACTOR,
        "X1",
        kind="bloating",
        pieces_affected=1,
        compensation_cents=340,
        note="kiln overfired; studio fault",
        on="2026-03-05",
    )
    assert damaged["balance_cents"] == 1000
    with pytest.raises(ValidationError, match="exceeds"):
        ext.record_damage(store, ACTOR, "X1", kind="cracking", pieces_affected=4)
    with pytest.raises(ValidationError, match="cannot exceed"):
        ext.record_damage(
            store,
            ACTOR,
            "X1",
            kind="cracking",
            pieces_affected=1,
            compensation_cents=2000,
            note="too much",
        )
    with pytest.raises(ValidationError, match="note"):
        ext.record_damage(
            store,
            ACTOR,
            "X1",
            kind="cracking",
            pieces_affected=1,
            compensation_cents=10,
        )
    with pytest.raises(ConflictError, match="exceeds the balance"):
        ext.record_payment(store, ACTOR, "X1", amount_cents=1001, on="2026-03-10")
    ext.record_payment(store, ACTOR, "X1", amount_cents=600, on="2026-03-10")
    # Collecting 4 days late adds 4*50 storage on top of the balance.
    late = ext.get_job(store, "X1", on="2026-03-22")
    assert late["days_late"] == 4
    assert late["storage_fee_cents"] == 200
    assert late["balance_cents"] == 600
    overdue = ext.overdue_pickups(store, on="2026-03-22")
    assert overdue[0]["code"] == "X1"
    ext.record_payment(store, ACTOR, "X1", amount_cents=600, on="2026-03-22")
    collected = ext.collect_job(store, ACTOR, "X1", on="2026-03-22")
    assert collected["status"] == "collected"
    assert collected["balance_cents"] == 0
    with pytest.raises(TransitionError):
        ext.collect_job(store, ACTOR, "X1")
    with pytest.raises(TransitionError):
        ext.record_payment(store, ACTOR, "X1", amount_cents=1)
    summary = ext.revenue_summary(store, on="2026-03-22")
    assert summary["collected_revenue_cents"] == 1200
    assert summary["compensation_cents"] == 340
    assert summary["damaged_pieces"] == 1


def test_member_invoicing_once_only_with_storage():
    store = seeded()
    ready_job(store, customer_name="", member_ref="M1")
    invoice = ext.invoice_job(store, ACTOR, "X1", on="2026-03-20")
    # Fee 1340 plus 2 days storage at 50 = 1440 over two sourced lines.
    assert invoice["total_cents"] == 1440
    assert {line["source_type"] for line in invoice["lines"]} == {
        "external_firing",
        "external_firing_storage",
    }
    with pytest.raises(ConflictError, match="already invoiced"):
        ext.invoice_job(store, ACTOR, "X1", on="2026-03-20")
    job = ext.get_job(store, "X1", on="2026-03-20")
    assert job["invoice_state"] == "invoiced"
    billing.issue_invoice(store, ACTOR, int(invoice["id"]), issued_on="2026-03-20")
    billing.record_payment(
        store, ACTOR, int(invoice["id"]), amount_cents=1440, paid_on="2026-03-20"
    )
    # One more day of storage accrues after invoicing; settle at counter.
    with pytest.raises(ConflictError, match="still owes 50"):
        ext.collect_job(store, ACTOR, "X1", on="2026-03-21")
    ext.record_payment(store, ACTOR, "X1", amount_cents=50, on="2026-03-21")
    assert ext.collect_job(store, ACTOR, "X1", on="2026-03-21")["status"] == "collected"
    add_job(store, "X2", customer_name="", member_ref="M1")
    with pytest.raises(TransitionError, match="not invoiced"):
        ext.invoice_job(store, ACTOR, "X2")


def test_mark_fired_links_completed_firing():
    store = seeded()
    seed_drying_piece(store, code="P1")
    loads.add_load(store, ACTOR, code="L1", kiln_ref="K1", schedule_ref="BISQUE04")
    loads.add_piece(store, ACTOR, "L1", piece_ref="P1", on="2026-03-06")
    add_job(store, "X1")
    ext.assign_load(store, ACTOR, "X1", load_ref="L1")
    loads.mark_ready(store, ACTOR, "L1")
    firings.start_firing(
        store, ACTOR, code="F1", load_ref="L1", started_on="2026-03-07"
    )
    with pytest.raises(TransitionError, match="completes"):
        ext.mark_fired(store, ACTOR, "X1", firing_ref="F1", on="2026-03-07")
    firings.complete_firing(
        store, ACTOR, "F1", witness_cone="04", finished_on="2026-03-08"
    )
    fired = ext.mark_fired(store, ACTOR, "X1", firing_ref="F1", on="2026-03-08")
    assert fired["firing_code"] == "F1"
    damaged = ext.record_damage(
        store, ACTOR, "X1", kind="cracking", pieces_affected=2, on="2026-03-08"
    )
    assert "firing F1" in damaged["events"][-1]["note"]
    # A firing from another load cannot be claimed.
    seed_drying_piece(store, code="P2")
    loads.add_load(store, ACTOR, code="L2", kiln_ref="K1", schedule_ref="BISQUE04")
    loads.add_piece(store, ACTOR, "L2", piece_ref="P2", on="2026-03-09")
    add_job(store, "X2")
    ext.assign_load(store, ACTOR, "X2", load_ref="L2")
    with pytest.raises(ValidationError, match="not this job"):
        ext.mark_fired(store, ACTOR, "X2", firing_ref="F1", on="2026-03-09")
    with pytest.raises(TransitionError):
        ext.mark_ready(store, ACTOR, "X2")
    with pytest.raises(TransitionError, match="fired ware"):
        ext.record_damage(store, ACTOR, "X2", kind="cracking", pieces_affected=1)


def test_cli_external_firing(tmp_path, capsys):
    db = str(tmp_path / "studio.db")
    base = ["--db", db, "--actor", "desk"]
    assert main(base + ["init"]) == 0
    assert main(base + ["member", "add", "M1", "--name", "Maya"]) == 0
    assert (
        main(
            base
            + [
                "external-firing",
                "add",
                "X1",
                "--customer",
                "Nora",
                "--cone",
                "04",
                "--clay-cone-min",
                "5",
                "--clay-cone-max",
                "6",
                "--pieces",
                "4",
                "--weight-grams",
                "2000",
                "--footprint-mm2",
                "40000",
                "--height-mm",
                "120",
                "--diameter-mm",
                "150",
                "--on",
                "2026-03-01",
            ]
        )
        == 0
    )
    out = capsys.readouterr().out
    assert "received" in out and "$13.40" in out
    assert (
        main(
            [
                "--db",
                db,
                "--json",
                "external-firing",
                "queue-report",
                "--on",
                "2026-03-02",
            ]
        )
        == 0
    )
    assert '"X1"' in capsys.readouterr().out
    assert main(base + ["external-firing", "queue", "X1"]) == 0
    assert main(base + ["external-firing", "list", "--status", "queued"]) == 0
    assert "X1" in capsys.readouterr().out
    assert main(base + ["external-firing", "summary"]) == 0
    assert "external firing: 1 jobs" in capsys.readouterr().out
    assert main(["--db", db, "external-firing", "overdue"]) == 0
    assert "no overdue" in capsys.readouterr().out
    # Mutations without an actor are refused with exit 2.
    assert main(["--db", db, "external-firing", "queue", "X1"]) == 2
