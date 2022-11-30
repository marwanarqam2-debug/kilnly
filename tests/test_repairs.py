"""Repair tests: method compatibility, deposits, curing, warranty."""

from __future__ import annotations

import pytest
from helpers import (
    ACTOR,
    make_store,
    seed_clay,
    seed_glaze,
    seed_glazed_piece,
    seed_member,
)

from kilnly import billing, pieces, repairs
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
    return store


def add_job(store, code="R1", **overrides):
    fields = {
        "customer_name": "Nora Walkin",
        "description": "grandmother's teapot",
        "damage_type": "break",
        "severity": "moderate",
        "assessed_on": "2026-03-01",
    }
    fields.update(overrides)
    return repairs.add_job(store, ACTOR, code=code, **fields)


def approved_walkin(store, code="R1", method="kintsugi", **overrides):
    add_job(store, code, **overrides)
    repairs.quote_job(store, ACTOR, code, method=method, on="2026-03-01")
    return repairs.approve_job(store, ACTOR, code, on="2026-03-02")


def ready_walkin(store, code="R1", method="epoxy", **overrides):
    job = approved_walkin(store, code, method=method, **overrides)
    repairs.record_payment(
        store,
        ACTOR,
        code,
        amount_cents=int(job["deposit_cents"]),
        on="2026-03-02",
    )
    repairs.start_repair(store, ACTOR, code, on="2026-03-03")
    repairs.begin_curing(store, ACTOR, code, on="2026-03-04")
    cure_days = repairs.CURE_DAYS[method]
    return repairs.quality_check(
        store,
        ACTOR,
        code,
        passed=True,
        on=f"2026-03-{4 + cure_days:02d}",
    )


def test_method_compatibility_matrix():
    store = seeded()
    job = add_job(store)
    verdicts = job["method_verdicts"]
    assert verdicts["kintsugi"]["compatible"]
    assert verdicts["epoxy"]["compatible"]
    assert not verdicts["refire"]["compatible"]
    assert "not structure" in verdicts["refire"]["reasons"][0]
    with pytest.raises(CompatibilityError, match="cannot repair"):
        repairs.quote_job(store, ACTOR, "R1", method="reglaze")
    glaze_job = add_job(
        store,
        "R2",
        damage_type="glaze_crawl",
        severity="minor",
        clay_cone_max="6",
    )
    assert glaze_job["method_verdicts"]["refire"]["compatible"]
    assert glaze_job["method_verdicts"]["reglaze"]["compatible"]
    assert not glaze_job["method_verdicts"]["epoxy"]["compatible"]
    unknown_clay = add_job(store, "R3", damage_type="pinholing")
    assert not unknown_clay["method_verdicts"]["refire"]["compatible"]
    assert "top cone" in unknown_clay["method_verdicts"]["refire"]["reasons"][0]
    crazed = add_job(store, "R4", damage_type="crazing", clay_cone_max="6")
    assert not crazed["method_verdicts"]["refire"]["compatible"]
    assert crazed["method_verdicts"]["reglaze"]["compatible"]
    shattered = add_job(store, "R5", damage_type="shatter", severity="severe")
    assert not shattered["method_verdicts"]["epoxy"]["compatible"]
    assert not shattered["method_verdicts"]["kintsugi"]["compatible"]
    with pytest.raises(ValidationError, match="method"):
        repairs.quote_job(store, ACTOR, "R1", method="duct_tape")


def test_quote_pricing_and_promise():
    store = seeded()
    add_job(store)
    quoted = repairs.quote_job(store, ACTOR, "R1", method="kintsugi", on="2026-03-01")
    # 9000 base * 1.6 moderate = 14400, half deposit.
    assert quoted["quote_cents"] == 14400
    assert quoted["deposit_cents"] == 7200
    assert quoted["food_safe_after"] == 0
    # Bench 5 + cure 7 + 2 buffer.
    assert quoted["promised_on"] == "2026-03-15"
    requoted = repairs.quote_job(store, ACTOR, "R1", method="epoxy", on="2026-03-01")
    assert requoted["quote_cents"] == 5600
    priced = repairs.quote_for("refire", "severe")
    assert priced["quote_cents"] == 6250
    assert priced["food_safe_after"] is True


def test_food_ware_waiver_gate():
    store = seeded()
    add_job(store, food_ware=True, damage_type="chip", severity="minor")
    repairs.quote_job(store, ACTOR, "R1", method="epoxy", on="2026-03-01")
    with pytest.raises(CompatibilityError, match="waiver"):
        repairs.approve_job(store, ACTOR, "R1")
    approved = repairs.approve_job(store, ACTOR, "R1", food_waiver=True)
    assert approved["food_waiver"] == 1
    # Refire preserves food-safety, so no waiver is needed.
    add_job(store, "R2", food_ware=True, damage_type="underfired", clay_cone_max="6")
    repairs.quote_job(store, ACTOR, "R2", method="refire", on="2026-03-01")
    assert repairs.approve_job(store, ACTOR, "R2")["status"] == "approved"


def test_member_deposit_and_balance_invoiced_once():
    store = seeded()
    add_job(store, customer_name="", member_ref="M1")
    repairs.quote_job(store, ACTOR, "R1", method="kintsugi", on="2026-03-01")
    approved = repairs.approve_job(store, ACTOR, "R1", on="2026-03-02")
    assert approved["deposit_state"] == "invoiced"
    with pytest.raises(ConflictError, match="not settled"):
        repairs.start_repair(store, ACTOR, "R1", on="2026-03-03")
    deposit = billing.get_invoice(store, int(approved["deposit_invoice_id"]))
    assert deposit["total_cents"] == 7200
    billing.issue_invoice(store, ACTOR, int(deposit["id"]), issued_on="2026-03-02")
    billing.record_payment(
        store, ACTOR, int(deposit["id"]), amount_cents=7200, paid_on="2026-03-03"
    )
    repairs.start_repair(store, ACTOR, "R1", on="2026-03-03")
    repairs.add_material(
        store,
        ACTOR,
        "R1",
        material="gold powder",
        grams=2,
        cost_cents=1500,
        billable=True,
        on="2026-03-04",
    )
    repairs.add_material(
        store,
        ACTOR,
        "R1",
        material="urushi",
        grams=10,
        cost_cents=800,
        on="2026-03-04",
    )
    repairs.begin_curing(store, ACTOR, "R1", on="2026-03-05")
    with pytest.raises(TransitionError, match="cures until"):
        repairs.quality_check(store, ACTOR, "R1", passed=True, on="2026-03-08")
    ready = repairs.quality_check(store, ACTOR, "R1", passed=True, on="2026-03-12")
    assert ready["status"] == "ready"
    assert ready["final_cents"] == 14400 + 1500
    assert ready["balance_state"] == "invoiced"
    balance = billing.get_invoice(store, int(ready["balance_invoice_id"]))
    assert balance["total_cents"] == 15900 - 7200
    with pytest.raises(ConflictError, match="still owes"):
        repairs.collect_job(store, ACTOR, "R1", on="2026-03-13")
    billing.issue_invoice(store, ACTOR, int(balance["id"]), issued_on="2026-03-12")
    billing.record_payment(
        store,
        ACTOR,
        int(balance["id"]),
        amount_cents=int(balance["total_cents"]),
        paid_on="2026-03-13",
    )
    collected = repairs.collect_job(store, ACTOR, "R1", on="2026-03-13")
    assert collected["status"] == "collected"
    assert collected["warranty_until_on"] == "2026-09-09"


def test_walkin_lifecycle_and_qc_rework_loop():
    store = seeded()
    job = approved_walkin(store, method="epoxy", damage_type="chip", severity="minor")
    assert job["quote_cents"] == 3500
    with pytest.raises(ConflictError, match="exceeds the balance"):
        repairs.record_payment(store, ACTOR, "R1", amount_cents=3501)
    repairs.record_payment(store, ACTOR, "R1", amount_cents=1750)
    repairs.start_repair(store, ACTOR, "R1", on="2026-03-03")
    for attempt in range(3):
        repairs.begin_curing(store, ACTOR, "R1", on=f"2026-03-{4 + attempt * 3:02d}")
        with pytest.raises(ValidationError, match="note"):
            repairs.quality_check(
                store,
                ACTOR,
                "R1",
                passed=False,
                on=f"2026-03-{6 + attempt * 3:02d}",
            )
        failed = repairs.quality_check(
            store,
            ACTOR,
            "R1",
            passed=False,
            note="seam visible",
            on=f"2026-03-{6 + attempt * 3:02d}",
        )
        assert failed["status"] == "in_repair"
        assert failed["rework_count"] == attempt + 1
    repairs.begin_curing(store, ACTOR, "R1", on="2026-03-13")
    with pytest.raises(TransitionError, match="manager"):
        repairs.quality_check(
            store, ACTOR, "R1", passed=False, note="seam again", on="2026-03-15"
        )
    failed = repairs.quality_check(
        store,
        ACTOR,
        "R1",
        passed=False,
        note="manager reviewed: remake seam",
        on="2026-03-15",
    )
    assert failed["rework_count"] == 4
    repairs.begin_curing(store, ACTOR, "R1", on="2026-03-16")
    ready = repairs.quality_check(store, ACTOR, "R1", passed=True, on="2026-03-18")
    assert ready["balance_cents"] == 1750
    repairs.record_payment(store, ACTOR, "R1", amount_cents=1750, on="2026-03-18")
    assert repairs.collect_job(store, ACTOR, "R1", on="2026-03-18")["status"] == (
        "collected"
    )
    summary = repairs.repair_summary(store, on="2026-03-18")
    assert summary["revenue_cents"] == 3500
    assert summary["rework_total"] == 4


def test_warranty_claim_free_rework():
    store = seeded()
    ready = ready_walkin(store)
    repairs.record_payment(
        store,
        ACTOR,
        "R1",
        amount_cents=int(ready["balance_cents"]),
        on="2026-03-07",
    )
    repairs.collect_job(store, ACTOR, "R1", on="2026-03-07")
    report = repairs.warranty_report(store, on="2026-04-01")
    assert report[0]["code"] == "R1"
    assert report[0]["warranty_days_left"] > 0
    claimed = repairs.warranty_claim(
        store, ACTOR, "R1", note="seam reopened", on="2026-05-01"
    )
    assert claimed["status"] == "in_repair"
    assert claimed["in_warranty"] == 1
    assert claimed["balance_cents"] == 0
    with pytest.raises(ValidationError, match="warranty work is free"):
        repairs.add_material(
            store,
            ACTOR,
            "R1",
            material="epoxy",
            cost_cents=100,
            billable=True,
        )
    repairs.add_material(store, ACTOR, "R1", material="epoxy", grams=5, cost_cents=100)
    repairs.begin_curing(store, ACTOR, "R1", on="2026-05-02")
    repairs.quality_check(store, ACTOR, "R1", passed=True, on="2026-05-04")
    recollected = repairs.collect_job(store, ACTOR, "R1", on="2026-05-04")
    assert recollected["status"] == "collected"
    assert recollected["warranty_claims"] == 1
    with pytest.raises(TransitionError, match="warranty expired"):
        repairs.warranty_claim(store, ACTOR, "R1", note="again", on="2027-01-01")


def test_piece_linkage_restores_finished_and_drops_food_flag():
    store = seeded()
    seed_glazed_piece(store, code="P1")
    pieces.advance(store, ACTOR, "P1", "glaze-fire", on="2026-03-12")
    pieces.advance(store, ACTOR, "P1", "finish", on="2026-03-13", price_cents=4000)
    pieces.advance(store, ACTOR, "P1", "break", on="2026-03-14", note="dropped")
    job = add_job(
        store,
        customer_name="",
        member_ref="M1",
        piece_ref="P1",
        damage_type="break",
        severity="moderate",
    )
    # Clay cone and food-ware come from the piece itself.
    assert job["clay_cone_max"] == "6"
    assert job["food_ware"] == 1
    with pytest.raises(ConflictError, match="already in repair"):
        add_job(store, "R2", customer_name="", member_ref="M1", piece_ref="P1")
    repairs.quote_job(store, ACTOR, "R1", method="kintsugi", on="2026-03-15")
    approved = repairs.approve_job(
        store, ACTOR, "R1", food_waiver=True, on="2026-03-15"
    )
    deposit = billing.get_invoice(store, int(approved["deposit_invoice_id"]))
    billing.issue_invoice(store, ACTOR, int(deposit["id"]), issued_on="2026-03-15")
    billing.record_payment(
        store,
        ACTOR,
        int(deposit["id"]),
        amount_cents=int(deposit["total_cents"]),
        paid_on="2026-03-15",
    )
    repairs.start_repair(store, ACTOR, "R1", on="2026-03-16")
    repairs.begin_curing(store, ACTOR, "R1", on="2026-03-17")
    ready = repairs.quality_check(store, ACTOR, "R1", passed=True, on="2026-03-24")
    balance = billing.get_invoice(store, int(ready["balance_invoice_id"]))
    billing.issue_invoice(store, ACTOR, int(balance["id"]), issued_on="2026-03-24")
    billing.record_payment(
        store,
        ACTOR,
        int(balance["id"]),
        amount_cents=int(balance["total_cents"]),
        paid_on="2026-03-24",
    )
    repairs.collect_job(store, ACTOR, "R1", on="2026-03-25")
    piece = pieces.get_piece(store, "P1")
    assert piece["status"] == "finished"
    assert piece["food_ware"] == 0


def test_decline_abandon_and_queue_reports():
    store = seeded()
    add_job(store, "R1")
    with pytest.raises(ValidationError, match="note"):
        repairs.decline_job(store, ACTOR, "R1")
    declined = repairs.decline_job(
        store, ACTOR, "R1", note="customer wants a remake instead"
    )
    assert declined["status"] == "declined"
    ready = ready_walkin(store, "R2")
    assert ready["status"] == "ready"
    with pytest.raises(TransitionError, match="abandonment"):
        repairs.abandon_job(store, ACTOR, "R2", on="2026-04-01")
    abandoned = repairs.abandon_job(store, ACTOR, "R2", on="2026-06-15")
    assert abandoned["status"] == "abandoned"
    add_job(store, "R3", damage_type="chip", severity="minor")
    repairs.quote_job(store, ACTOR, "R3", method="epoxy", on="2026-03-01")
    queue = repairs.queue_report(store, on="2026-03-20")
    assert [row["code"] for row in queue] == ["R3"]
    assert queue[0]["overdue_days"] > 0
    assert len(repairs.overdue_report(store, on="2026-03-20")) == 1
    assert repairs.overdue_report(store, on="2026-03-02") == []
    assert len(repairs.list_jobs(store, method="epoxy")) == 2
    with pytest.raises(NotFoundError):
        repairs.get_job(store, "NOPE")


def test_intake_validation():
    store = seeded()
    with pytest.raises(ValidationError, match="exactly one customer"):
        add_job(store, member_ref="M1")
    with pytest.raises(ValidationError, match="description"):
        add_job(store, description=" ")
    with pytest.raises(ValidationError, match="damage type"):
        add_job(store, damage_type="melted")
    add_job(store)
    with pytest.raises(ConflictError):
        add_job(store)
    seed_glazed_piece(store, code="P1")
    with pytest.raises(TransitionError, match="fired ware"):
        add_job(store, "R2", piece_ref="P1")


def test_cli_repair(tmp_path, capsys):
    db = str(tmp_path / "studio.db")
    base = ["--db", db, "--actor", "desk"]
    assert main(base + ["init"]) == 0
    assert main(base + ["member", "add", "M1", "--name", "Maya"]) == 0
    assert (
        main(
            base
            + [
                "repair",
                "add",
                "R1",
                "--customer",
                "Nora",
                "--description",
                "teapot",
                "--damage",
                "break",
                "--severity",
                "moderate",
                "--on",
                "2026-03-01",
            ]
        )
        == 0
    )
    out = capsys.readouterr().out
    assert "assessed" in out and "kintsugi: possible" in out
    assert (
        main(
            base
            + ["repair", "quote", "R1", "--method", "kintsugi", "--on", "2026-03-01"]
        )
        == 0
    )
    assert "$144.00" in capsys.readouterr().out
    assert main(["--db", db, "--json", "repair", "queue", "--on", "2026-03-02"]) == 0
    assert '"R1"' in capsys.readouterr().out
    assert main(base + ["repair", "summary"]) == 0
    assert "repairs: 1 jobs" in capsys.readouterr().out
    assert main(["--db", db, "repair", "overdue", "--on", "2026-03-02"]) == 0
    assert "no overdue" in capsys.readouterr().out
    assert main(["--db", db, "repair", "approve", "R1"]) == 2
