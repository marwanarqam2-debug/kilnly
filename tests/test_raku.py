"""Raku sessions: safety gates, hot pulls and reduction results."""

from __future__ import annotations

import pytest
from helpers import (
    ACTOR,
    make_store,
    seed_clay,
    seed_glaze,
    seed_kiln,
    seed_member,
    seed_piece,
)

from kilnly import pieces, raku
from kilnly.cli import main
from kilnly.errors import ConflictError, NotFoundError, TransitionError, ValidationError
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store, "M1", name="Maya")
    seed_member(store, "M2", name="Sam Safety")
    seed_clay(store)
    seed_glaze(store)
    seed_kiln(store, "GAS1", name="Raku gas", fuel="gas", power_watts=0)
    seed_kiln(store, "ELEC1", name="Electric")
    for code in ("V1", "V2", "V3"):
        seed_piece(store, code, form="vase", food_ware=False)
        pieces.advance(store, ACTOR, code, "dry", on="2026-03-02")
        pieces.advance(store, ACTOR, code, "bisque", on="2026-03-20")
    pieces.advance(store, ACTOR, "V1", "glaze", on="2026-03-21", glaze_ref="TENMOKU")
    pieces.advance(store, ACTOR, "V2", "glaze", on="2026-03-21", glaze_ref="TENMOKU")
    seed_piece(store, "MUG1")  # food ware, thrown
    return store


def add(store: Store, code: str = "R1", **kw: object) -> dict:
    fields: dict[str, object] = {
        "kiln_ref": "GAS1",
        "lead_ref": "M1",
        "safety_ref": "M2",
        "scheduled_on": "2026-04-04",
        "fee_cents_per_piece": 1500,
    }
    fields.update(kw)
    return raku.add_session(store, ACTOR, code=code, **fields)  # type: ignore[arg-type]


def test_session_safety_rules() -> None:
    store = seeded()
    with pytest.raises(ValidationError, match="electric"):
        add(store, kiln_ref="ELEC1")
    with pytest.raises(ValidationError, match="different member"):
        add(store, safety_ref="M1")
    with pytest.raises(ValidationError, match="target temperature"):
        add(store, target_temp_c=700)
    session = add(store)
    assert session["status"] == "planned"
    assert session["ppe_checked"] == 0
    with pytest.raises(ConflictError, match="already exists"):
        add(store)
    with pytest.raises(NotFoundError):
        raku.get_session(store, "NOPE")


def test_piece_entry_rules() -> None:
    store = seeded()
    add(store, bin_count=1)
    entry = raku.add_piece(store, ACTOR, "R1", piece_ref="V1")
    assert entry["technique"] == "crackle"
    with pytest.raises(ValidationError, match="food ware"):
        raku.add_piece(store, ACTOR, "R1", piece_ref="MUG1")
    with pytest.raises(ValidationError, match="needs glazed"):
        raku.add_piece(store, ACTOR, "R1", piece_ref="V3", technique="copper_matte")
    horse = raku.add_piece(store, ACTOR, "R1", piece_ref="V3", technique="horsehair")
    assert horse["piece_code"] == "V3"
    add(store, "R2")
    with pytest.raises(ValidationError, match="already in open"):
        raku.add_piece(store, ACTOR, "R2", piece_ref="V1")


def test_full_session_flow() -> None:
    store = seeded()
    add(store)
    raku.add_piece(store, ACTOR, "R1", piece_ref="V1")
    raku.add_piece(store, ACTOR, "R1", piece_ref="V3", technique="horsehair")
    with pytest.raises(ValidationError, match="PPE check"):
        raku.start_firing(store, ACTOR, "R1", on="2026-04-04")
    raku.check_ppe(store, ACTOR, "R1")
    with pytest.raises(ValidationError, match="cannot start earlier"):
        raku.start_firing(store, ACTOR, "R1", on="2026-04-03")
    started = raku.start_firing(store, ACTOR, "R1", on="2026-04-04")
    assert started["status"] == "firing"
    assert started["fees_cents"] == 3000
    with pytest.raises(TransitionError, match="only while planned"):
        raku.add_piece(store, ACTOR, "R1", piece_ref="V2")
    with pytest.raises(ValidationError, match="more than 75"):
        raku.pull_piece(store, ACTOR, "R1", piece_ref="V1", pull_temp_c=800)
    pulled = raku.pull_piece(store, ACTOR, "R1", piece_ref="V1", pull_temp_c=960)
    assert pulled["pull_temp_c"] == 960
    with pytest.raises(ValidationError, match="still in the kiln"):
        raku.begin_reduction(store, ACTOR, "R1")
    raku.pull_piece(store, ACTOR, "R1", piece_ref="V3", pull_temp_c=940)
    raku.begin_reduction(store, ACTOR, "R1")
    with pytest.raises(ValidationError, match="crackle rating"):
        raku.record_result(
            store,
            ACTOR,
            "R1",
            piece_ref="V1",
            outcome="success",
            reduction_minutes=20,
        )
    raku.record_result(
        store,
        ACTOR,
        "R1",
        piece_ref="V1",
        outcome="success",
        reduction_minutes=20,
        crackle_rating=4,
    )
    raku.begin_cooling(store, ACTOR, "R1")
    with pytest.raises(ValidationError, match="still pending"):
        raku.complete_session(store, ACTOR, "R1", on="2026-04-04")
    raku.record_result(store, ACTOR, "R1", piece_ref="V3", outcome="cracked")
    done = raku.complete_session(store, ACTOR, "R1", on="2026-04-04")
    assert done["status"] == "completed"
    assert done["successes"] == 1
    report = raku.raku_report(store)
    crackle = [t for t in report["techniques"] if t["technique"] == "crackle"][0]
    assert crackle["success_pct"] == 100
    assert crackle["mean_crackle"] == 4.0
    assert report["fees_cents"] == 3000


def test_cancel_attention_and_summary() -> None:
    store = seeded()
    add(store)
    attention = raku.raku_attention(store, on="2026-04-05")
    assert attention[0]["reasons"] == [
        "past_scheduled_date",
        "ppe_not_checked",
        "no_pieces",
    ]
    with pytest.raises(ValidationError, match="reason is required"):
        raku.cancel_session(store, ACTOR, "R1", reason=" ")
    cancelled = raku.cancel_session(store, ACTOR, "R1", reason="wind too high")
    assert cancelled["status"] == "cancelled"
    summary = raku.raku_summary(store, on="2026-04-05")
    assert summary["by_status"] == {"cancelled": 1}
    assert summary["attention"] == []
    assert [s["code"] for s in raku.list_sessions(store, kiln_ref="GAS1")] == ["R1"]


def test_raku_cli(tmp_path) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "raku.db")
    base = ["--db", db, "--actor", "tester"]
    assert main(base + ["init"]) == 0
    assert (
        main(
            base
            + ["member", "add", "M1", "--name", "Maya", "--joined", "2026-01-05"]
        )
        == 0
    )
    assert (
        main(
            base + ["member", "add", "M2", "--name", "Sam", "--joined", "2026-01-05"]
        )
        == 0
    )
    assert (
        main(base + ["kiln", "add", "GAS1", "--name", "Raku gas", "--fuel", "gas"]) == 0
    )
    assert (
        main(
            base
            + [
                "raku",
                "add",
                "R1",
                "--kiln",
                "GAS1",
                "--lead",
                "M1",
                "--safety",
                "M2",
                "--on",
                "2026-04-04",
            ]
        )
        == 0
    )
    assert main(["--db", db, "raku", "show", "R1"]) == 0
    assert main(["--db", db, "raku", "list"]) == 0
    assert main(["--db", db, "raku", "attention", "--on", "2026-04-05"]) == 0
    assert main(["--db", db, "raku", "report"]) == 0
    assert main(["--db", db, "raku", "summary", "--on", "2026-04-05"]) == 0
    assert main(["--db", db, "raku", "pieces", "R1"]) == 0
