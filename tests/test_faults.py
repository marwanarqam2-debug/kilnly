"""Firing fault root-cause analysis: rates, lift, guards, findings.

Seeded window: ten firings, two pieces each. Kiln K1 runs six of them
(operator OP-A, witness cone 8 against a cone-6 target, peak 1260C
against a programmed 1222C) and every one records a major crawling
fault on its bottom-shelf piece. Kiln K2 runs four clean firings
(OP-B, witness on target, peak as programmed). Baseline is therefore
6 faults / 10 firings = 0.6 per firing and 6 / 20 pieces = 30.0 per
100 pieces; K1 faults at 1.0 per firing, lift 1.6x, excess +2.4.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from helpers import (
    make_store,
    seed_clay,
    seed_glaze,
    seed_kiln,
    seed_member,
    seed_schedule,
)

from kilnly import faults
from kilnly.cli import main
from kilnly.errors import ValidationError
from kilnly.store import Store

NOW = "2026-01-01T00:00:00"


def _piece(store: Store, code: str, member_id: int, clay_id: int, glaze_id: int) -> int:
    cursor = store.conn.execute(
        "INSERT INTO pieces (code, member_id, clay_id, glaze_id, form, status,"
        " thickness_mm, height_mm, diameter_mm, weight_grams, food_ware,"
        " price_cents, thrown_on, created_at)"
        " VALUES (?, ?, ?, ?, 'mug', 'glaze_fired', 6, 95, 85, 350, 1, 0,"
        " '2026-01-01', ?)",
        (code, member_id, clay_id, glaze_id, NOW),
    )
    return int(cursor.lastrowid or 0)


def _firing(
    store: Store,
    *,
    seq: int,
    kiln_id: int,
    schedule_id: int,
    member_id: int,
    clay_id: int,
    glaze_id: int,
    operator: str,
    started_on: str,
    witness_cone: str,
    peak_c: int,
    fault: bool,
) -> None:
    cursor = store.conn.execute(
        "INSERT INTO loads (code, kiln_id, schedule_id, status, planned_on,"
        " created_at) VALUES (?, ?, ?, 'fired', ?, ?)",
        (f"L{seq}", kiln_id, schedule_id, started_on, NOW),
    )
    load_id = int(cursor.lastrowid or 0)
    piece_ids = []
    for shelf in (1, 4):
        piece_id = _piece(store, f"P{seq}-{shelf}", member_id, clay_id, glaze_id)
        piece_ids.append(piece_id)
        store.conn.execute(
            "INSERT INTO load_items (load_id, piece_id, shelf_no, fee_cents,"
            " created_at) VALUES (?, ?, ?, 0, ?)",
            (load_id, piece_id, shelf, NOW),
        )
    cursor = store.conn.execute(
        "INSERT INTO firings (code, load_id, kiln_id, schedule_id, status,"
        " operator, started_on, finished_on, witness_cone, peak_c, notes,"
        " created_at) VALUES (?, ?, ?, ?, 'completed', ?, ?, ?, ?, ?, '', ?)",
        (
            f"F{seq}",
            load_id,
            kiln_id,
            schedule_id,
            operator,
            started_on,
            started_on,
            witness_cone,
            peak_c,
            NOW,
        ),
    )
    if fault:
        store.conn.execute(
            "INSERT INTO firing_faults (firing_id, piece_id, kind, severity,"
            " note, recorded_on, created_at)"
            " VALUES (?, ?, 'crawling', 'major', '', ?, ?)",
            (int(cursor.lastrowid or 0), piece_ids[0], started_on, NOW),
        )


def _seed_into(store: Store) -> None:
    member = seed_member(store)
    clay = seed_clay(store)
    glaze = seed_glaze(store)
    kiln_hot = seed_kiln(store, code="K1")
    kiln_clean = seed_kiln(store, code="K2", name="Second electric")
    schedule = seed_schedule(store)
    seq = 0
    for month, hot, clean in (("2026-01", 3, 2), ("2026-02", 3, 2)):
        for day in range(1, hot + 1):
            seq += 1
            _firing(
                store,
                seq=seq,
                kiln_id=int(kiln_hot["id"]),
                schedule_id=int(schedule["id"]),
                member_id=int(member["id"]),
                clay_id=int(clay["id"]),
                glaze_id=int(glaze["id"]),
                operator="OP-A",
                started_on=f"{month}-{day:02d}",
                witness_cone="8",
                peak_c=1260,
                fault=True,
            )
        for day in range(10, 10 + clean):
            seq += 1
            _firing(
                store,
                seq=seq,
                kiln_id=int(kiln_clean["id"]),
                schedule_id=int(schedule["id"]),
                member_id=int(member["id"]),
                clay_id=int(clay["id"]),
                glaze_id=int(glaze["id"]),
                operator="OP-B",
                started_on=f"{month}-{day:02d}",
                witness_cone="6",
                peak_c=1222,
                fault=False,
            )
    store.conn.commit()


def seeded() -> Store:
    store = make_store()
    _seed_into(store)
    return store


def _row(report: dict[str, Any], dimension: str, name: str) -> dict[str, Any]:
    return next(row for row in report["dimensions"][dimension] if row["name"] == name)


def test_baseline_rates_and_kind_breakdown() -> None:
    report = faults.fault_report(seeded())
    assert report["firings"] == 10
    assert report["pieces"] == 20
    assert report["faults"] == 6
    assert report["piece_linked_faults"] == 6
    assert report["unlinked_faults"] == 0
    assert report["weighted_faults"] == 18  # major weighs 3
    assert report["faulted_firings"] == 6
    assert report["faulted_firing_share_tenths_pct"] == 600
    assert report["faults_per_firing_tenths"] == 6
    assert report["faults_per_100_pieces_tenths"] == 300
    assert report["by_kind"] == [
        {
            "kind": "crawling",
            "faults": 6,
            "weighted_faults": 18,
            "ruined": 0,
            "share_tenths_pct": 1000,
            "faults_per_100_pieces_tenths": 300,
        }
    ]
    assert report["by_severity"] == {"minor": 0, "major": 6, "ruined": 0}
    assert report["verdict"] == "root_causes_flagged"


def test_lift_excess_and_sample_guard() -> None:
    report = faults.fault_report(seeded())
    hot = _row(report, "kiln", "K1")
    assert hot["firings"] == 6 and hot["pieces"] == 12 and hot["faults"] == 6
    assert hot["lift_tenths"] == 16  # 1.0 per firing vs 0.6 baseline
    assert hot["expected_faults_tenths"] == 36
    assert hot["excess_faults_tenths"] == 24
    assert hot["insufficient_sample"] is False
    clean = _row(report, "kiln", "K2")
    assert clean["firings"] == 4 and clean["faults"] == 0
    assert clean["insufficient_sample"] is True  # under the n=5 guard
    # Piece-level attribution: only the bottom shelf faulted.
    bottom = _row(report, "shelf_position", "bottom_shelf")
    assert bottom["pieces"] == 10 and bottom["faults"] == 6
    assert bottom["lift_tenths"] == 20  # 0.6/piece vs 0.3 baseline
    assert bottom["excess_faults_tenths"] == 30
    top = _row(report, "shelf_position", "top_shelf")
    assert top["faults"] == 0 and top["lift_tenths"] == 0
    # The one glaze and clay span everything, so lift is exactly 1.0x.
    assert _row(report, "glaze", "TENMOKU")["lift_tenths"] == 10
    assert _row(report, "clay", "STONE6")["lift_tenths"] == 10
    assert _row(report, "witness_band", "over_by_2plus_cones")["faults"] == 6
    assert _row(report, "peak_deviation_band", "over_by_30c_plus")["faults"] == 6
    assert _row(report, "operator", "OP-A")["lift_tenths"] == 16
    assert _row(report, "target_cone", "6")["lift_tenths"] == 10


def test_findings_only_from_guarded_dimensions() -> None:
    report = faults.fault_report(seeded())
    flagged = {(f["dimension"], f["name"]) for f in report["findings"]}
    assert ("kiln", "K1") in flagged
    assert ("shelf_position", "bottom_shelf") in flagged
    assert ("witness_band", "over_by_2plus_cones") in flagged
    assert ("glaze", "TENMOKU") not in flagged  # lift 1.0x
    assert ("kiln", "K2") not in flagged
    kiln_finding = next(f for f in report["findings"] if f["dimension"] == "kiln")
    assert "1.6x the window baseline" in kiln_finding["message"]
    assert "crawling (6)" in kiln_finding["message"]
    # Raising the guard past K1's six firings silences the kiln finding
    # even though its rate is unchanged.
    guarded = faults.fault_report(seeded(), min_sample=7)
    assert _row(guarded, "kiln", "K1")["insufficient_sample"] is True
    assert all(f["dimension"] != "kiln" for f in guarded["findings"])


def test_trend_window_and_combinations() -> None:
    report = faults.fault_report(seeded())
    assert report["trend_by_month"] == [
        {
            "month": "2026-01",
            "firings": 5,
            "pieces": 10,
            "faults": 3,
            "ruined": 0,
            "faulted_firings": 3,
            "faults_per_100_pieces_tenths": 300,
            "faults_per_firing_tenths": 6,
        },
        {
            "month": "2026-02",
            "firings": 5,
            "pieces": 10,
            "faults": 3,
            "ruined": 0,
            "faulted_firings": 3,
            "faults_per_100_pieces_tenths": 300,
            "faults_per_firing_tenths": 6,
        },
    ]
    worst = report["worst_combinations"]
    assert worst[0]["combination"] == "kiln_glaze"
    assert worst[0]["name"] == "K1 + TENMOKU"
    assert worst[0]["excess_faults_tenths"] == 24
    february = faults.fault_report(seeded(), since="2026-02-01", until="2026-02-28")
    assert february["firings"] == 5 and february["faults"] == 3
    empty = faults.fault_report(seeded(), since="2027-01-01")
    assert empty["verdict"] == "no_firings_in_window"
    assert empty["findings"] == [] and empty["faults_per_firing_tenths"] is None


def test_band_helpers_and_validation() -> None:
    assert faults.witness_band("6", None) == "unrecorded"
    assert faults.witness_band("6", "5") == "under_by_1_cone"
    assert faults.witness_band("6", "4") == "under_by_2plus_cones"
    assert faults.witness_band("6", "6") == "on_target"
    assert faults.witness_band("6", "7") == "over_by_1_cone"
    assert faults.peak_deviation_band(None, 1222) == "unrecorded"
    assert faults.peak_deviation_band(1222, None) == "unrecorded"
    assert faults.peak_deviation_band(1180, 1222) == "under_by_30c_plus"
    assert faults.peak_deviation_band(1210, 1222) == "under_by_10_29c"
    assert faults.peak_deviation_band(1230, 1222) == "within_9c"
    assert faults.peak_deviation_band(1240, 1222) == "over_by_10_29c"
    assert faults.shelf_position(1, 1) == "only_shelf"
    assert faults.shelf_position(2, 4) == "middle_shelf"
    assert faults.shelf_position(4, 4) == "top_shelf"
    store = seeded()
    with pytest.raises(ValidationError):
        faults.fault_report(store, min_sample=0)
    with pytest.raises(ValidationError):
        faults.fault_report(store, since="2026-02-01", until="2026-01-01")


def test_faults_cli_text_and_json(tmp_path: Path, capsys: Any) -> None:
    db = str(tmp_path / "kilnly.db")
    with Store(db) as store:
        _seed_into(store)
    # Read-only: no actor needed.
    assert main(["--db", db, "faults", "report"]) == 0
    out = capsys.readouterr().out
    assert "fault root-cause [root_causes_flagged]: 10 firing(s)" in out
    assert "by kind: crawling x6 (100.0%)" in out
    assert "K1: 6 firing(s), 12 piece(s), 6 fault(s)" in out
    assert "lift 1.6x" in out
    assert "[insufficient sample]" in out
    assert "findings:" in out
    assert main(["--db", db, "--json", "faults", "report", "--min-sample", "7"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["min_sample"] == 7
    assert payload["faults"] == 6
    assert payload["dimensions"]["kiln"][0]["name"] in ("K1", "K2")
