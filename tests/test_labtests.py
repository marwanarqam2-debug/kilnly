"""Lab tests: shrinkage/absorption math, verdicts, batch acceptance."""

from __future__ import annotations

import pytest
from helpers import ACTOR, make_store, seed_clay, seed_member

from kilnly import labtests, pieces
from kilnly.cli import main
from kilnly.errors import ConflictError, TransitionError, ValidationError
from kilnly.store import Store

PASS_BAR: dict = {
    "cone": "6",
    "wet_tenths_mm": 1000,
    "dry_tenths_mm": 940,
    "fired_tenths_mm": 875,
    "dry_weight_tenths_g": 500,
    "saturated_weight_tenths_g": 508,
}


def seeded() -> Store:
    store = make_store()
    seed_member(store)
    seed_clay(store)  # STONE6: cone 5-6, shrinkage 12.5, absorption 1.5
    seed_clay(store, "PORC6", name="Porcelain", shrinkage=15.0, absorption=0.5)
    return store


def batch(store: Store, code: str = "B1", **overrides: object) -> dict:
    fields: dict = {"clay_ref": "STONE6", "quantity_kg_tenths": 500, "on": "2026-03-01"}
    fields.update(overrides)
    return labtests.add_batch(store, ACTOR, code=code, **fields)


def bar(
    store: Store, code: str = "T1", batch_ref: str = "B1", **overrides: object
) -> dict:
    fields = dict(PASS_BAR)
    fields.update(overrides)
    return labtests.record_test(
        store,
        ACTOR,
        code=code,
        batch_ref=batch_ref,
        tester_ref="M1",
        on="2026-03-05",
        **fields,
    )


def test_shrinkage_and_absorption_math() -> None:
    shrink = labtests.shrinkage_tenths(1000, 940, 875)
    assert shrink == {"drying": 60, "firing": 69, "total": 125}
    assert labtests.absorption_tenths(500, 508) == 16
    assert labtests.percent_tenths(1, 3) == 333
    with pytest.raises(ValidationError, match="positive"):
        labtests.percent_tenths(1, 0)


def test_passing_bar_and_acceptance_gate_for_pieces() -> None:
    store = seeded()
    batch(store)
    with pytest.raises(TransitionError, match="no test bar"):
        labtests.accept_batch(store, ACTOR, "B1")
    with pytest.raises(TransitionError, match="only lab-accepted"):
        pieces.add_piece(
            store,
            ACTOR,
            code="P1",
            member_ref="M1",
            clay_ref="STONE6",
            batch_ref="B1",
            thrown_on="2026-03-06",
        )
    row = bar(store)
    assert row["verdict"] == "pass"
    assert row["total_shrinkage_tenths"] == 125
    assert row["absorption_tenths"] == 16
    assert row["batch_status"] == "pending"
    accepted = labtests.accept_batch(store, ACTOR, "B1", on="2026-03-06")
    assert accepted["usable"] is True
    piece = pieces.add_piece(
        store,
        ACTOR,
        code="P1",
        member_ref="M1",
        clay_ref="STONE6",
        batch_ref="B1",
        thrown_on="2026-03-06",
    )
    assert piece["clay_batch_id"] == accepted["id"]
    assert labtests.get_batch(store, "B1")["pieces_thrown"] == 1
    with pytest.raises(TransitionError, match="already accepted"):
        labtests.accept_batch(store, ACTOR, "B1")


def test_failing_bar_quarantines_and_blocks() -> None:
    store = seeded()
    batch(store)
    row = bar(store, saturated_weight_tenths_g=520)  # 4.0% absorption
    assert row["verdict"] == "fail"
    assert row["reasons_list"] == ["absorption_high"]
    assert row["batch_status"] == "quarantined"
    with pytest.raises(ConflictError, match="passing retest"):
        labtests.accept_batch(store, ACTOR, "B1")
    with pytest.raises(TransitionError, match="only lab-accepted"):
        pieces.add_piece(
            store,
            ACTOR,
            code="P1",
            member_ref="M1",
            clay_ref="STONE6",
            batch_ref="B1",
            thrown_on="2026-03-06",
        )
    flagged = labtests.flagged_clays(store)
    assert flagged[0]["quarantined_batches"] == ["B1"]
    # A passing retest returns it to pending, then acceptance works.
    row = bar(store, code="T2")
    assert row["batch_status"] == "pending"
    assert labtests.accept_batch(store, ACTOR, "B1")["status"] == "accepted"


def test_shrinkage_and_cone_failures() -> None:
    store = seeded()
    batch(store)
    row = bar(store, fired_tenths_mm=840)  # 16.0% total vs 12.5 spec
    assert row["reasons_list"] == ["shrinkage_out_of_spec"]
    row = bar(store, code="T2", cone="04")
    assert "cone_outside_clay_range" in row["reasons_list"]
    # Wider tolerance rescues a borderline bar.
    row = bar(
        store,
        code="T3",
        fired_tenths_mm=860,  # 14.0% total
        shrinkage_tolerance_tenths=20,
    )
    assert row["verdict"] == "pass"


def test_measurement_validation() -> None:
    store = seeded()
    batch(store)
    with pytest.raises(ValidationError, match="wet >= dry >= fired"):
        bar(store, dry_tenths_mm=1010)
    with pytest.raises(ValidationError, match="saturated weight"):
        bar(store, saturated_weight_tenths_g=499)
    with pytest.raises(ValidationError, match="unknown cone"):
        bar(store, cone="99")


def test_rejection_is_final_and_recall_of_accepted() -> None:
    store = seeded()
    batch(store)
    bar(store)
    labtests.accept_batch(store, ACTOR, "B1")
    with pytest.raises(TransitionError, match="failing retest quarantines"):
        labtests.reject_batch(store, ACTOR, "B1", note="changed my mind")
    # A failing retest recalls accepted clay, then rejection lands.
    bar(store, code="T2", saturated_weight_tenths_g=530)
    assert labtests.get_batch(store, "B1")["status"] == "quarantined"
    rejected = labtests.reject_batch(
        store, ACTOR, "B1", note="supplier reformulated", on="2026-03-10"
    )
    assert rejected["status"] == "rejected"
    with pytest.raises(TransitionError, match="rejection is final"):
        labtests.accept_batch(store, ACTOR, "B1")
    with pytest.raises(TransitionError, match="no more bars"):
        bar(store, code="T3")


def test_batch_clay_mismatch_for_pieces() -> None:
    store = seeded()
    batch(store, code="BP", clay_ref="PORC6")
    bar(store, batch_ref="BP", fired_tenths_mm=850, saturated_weight_tenths_g=503)
    labtests.accept_batch(store, ACTOR, "BP")
    with pytest.raises(ConflictError, match="different clay body"):
        pieces.add_piece(
            store,
            ACTOR,
            code="P1",
            member_ref="M1",
            clay_ref="STONE6",
            batch_ref="BP",
            thrown_on="2026-03-06",
        )


def test_trend_pending_and_summary() -> None:
    store = seeded()
    batch(store, on="2026-03-01")
    batch(store, code="B2", on="2026-03-20")
    bar(store)  # 12.5 total, pass
    bar(store, code="T2", batch_ref="B2", fired_tenths_mm=865)  # 13.5, pass at tol
    trend = labtests.trend(store, "STONE6")
    assert trend["tests"] == 2
    assert trend["pass_rate_tenths"] == 1000
    assert trend["avg_total_shrinkage_tenths"] == 130
    assert trend["shrinkage_drift_tenths"] == 10
    assert trend["batches_by_status"] == {"pending": 2}
    pending = labtests.pending_decisions(store, on="2026-03-25")
    assert [row["batch_code"] for row in pending] == ["B1", "B2"]
    assert pending[0]["age_days"] == 24
    labtests.accept_batch(store, ACTOR, "B1")
    summary = labtests.lab_summary(store, on="2026-03-25")
    assert summary["batches_by_status"] == {"accepted": 1, "pending": 1}
    assert summary["accepted_kg_tenths"] == 500
    assert labtests.trend(store, "PORC6")["tests"] == 0


def test_cli_round_trip(tmp_path, capsys) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "studio.db")
    base = ["--db", db, "--actor", "front-desk"]
    assert main([*base, "init"]) == 0
    assert main([*base, "member", "add", "M1", "--name", "Maya"]) == 0
    assert (
        main(
            [
                *base,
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
            [
                *base,
                "lab",
                "batch-add",
                "B1",
                "--clay",
                "STONE6",
                "--kg",
                "50",
                "--on",
                "2026-03-01",
            ]
        )
        == 0
    )
    assert (
        main(
            [
                *base,
                "lab",
                "test-add",
                "T1",
                "--batch",
                "B1",
                "--tester",
                "M1",
                "--cone",
                "6",
                "--wet-mm",
                "100",
                "--dry-mm",
                "94",
                "--fired-mm",
                "87.5",
                "--dry-g",
                "50",
                "--saturated-g",
                "50.8",
                "--on",
                "2026-03-05",
            ]
        )
        == 0
    )
    assert main([*base, "lab", "accept", "B1"]) == 0
    assert (
        main(
            [
                *base,
                "piece",
                "add",
                "P1",
                "--member",
                "M1",
                "--clay",
                "STONE6",
                "--batch",
                "B1",
            ]
        )
        == 0
    )
    capsys.readouterr()
    assert main(["--db", db, "lab", "trend", "--clay", "STONE6"]) == 0
    out = capsys.readouterr().out
    assert "pass rate 100.0%" in out
    assert main(["--db", db, "lab", "batch-show", "B1"]) == 0
    assert "accepted" in capsys.readouterr().out
    assert main(["--db", db, "--json", "lab", "summary"]) == 0
