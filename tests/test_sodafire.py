"""Soda vapour firing: electric refusal, gates, charge, corrosion."""

from __future__ import annotations

import pytest
from helpers import ACTOR, make_store, seed_kiln, seed_member

from kilnly import sodafire
from kilnly.cli import main
from kilnly.errors import ConflictError, NotFoundError, TransitionError, ValidationError
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store, "M1", name="Maya")
    seed_kiln(
        store,
        "GAS1",
        name="Soda gas kiln",
        fuel="gas",
        power_watts=0,
        capacity_litres=300,
        max_cone="10",
    )
    seed_kiln(store, "ELEC1", name="Electric kiln")
    sodafire.add_session(
        store,
        ACTOR,
        code="SODA1",
        kiln_ref="GAS1",
        agent="soda_ash",
        target_cone="10",
        planned_charge_grams=600,
        planned_on="2026-03-10",
    )
    return store


def fired(store: Store) -> dict:
    sodafire.check_gates(store, ACTOR, "SODA1", wadding=True, ventilation=True)
    sodafire.record_introduction(
        store,
        ACTOR,
        "SODA1",
        method="spray",
        grams=300,
        temp_c=1250,
        port="front spy",
    )
    sodafire.record_introduction(
        store,
        ACTOR,
        "SODA1",
        method="burrito",
        grams=300,
        temp_c=1280,
    )
    return sodafire.finish_firing(store, ACTOR, "SODA1", on="2026-03-10")


def test_electric_kiln_and_charge_rules() -> None:
    store = seeded()
    session = sodafire.get_session(store, "SODA1")
    assert session["status"] == "planned"
    assert session["planned_g_per_litre_tenths"] == 20
    with pytest.raises(ValidationError, match="electric"):
        sodafire.add_session(
            store,
            ACTOR,
            code="BAD1",
            kiln_ref="ELEC1",
            agent="salt",
            target_cone="10",
            planned_charge_grams=300,
            planned_on="2026-03-10",
        )
    with pytest.raises(ValidationError, match="too low"):
        sodafire.add_session(
            store,
            ACTOR,
            code="BAD2",
            kiln_ref="GAS1",
            agent="salt",
            target_cone="6",
            planned_charge_grams=300,
            planned_on="2026-03-10",
        )
    with pytest.raises(ValidationError, match="drowns"):
        sodafire.add_session(
            store,
            ACTOR,
            code="BAD3",
            kiln_ref="GAS1",
            agent="salt",
            target_cone="10",
            planned_charge_grams=2000,
            planned_on="2026-03-10",
        )
    with pytest.raises(ConflictError, match="already exists"):
        sodafire.add_session(
            store,
            ACTOR,
            code="SODA1",
            kiln_ref="GAS1",
            agent="salt",
            target_cone="10",
            planned_charge_grams=300,
            planned_on="2026-03-10",
        )
    with pytest.raises(NotFoundError):
        sodafire.get_session(store, "NOPE")


def test_gates_and_introductions() -> None:
    store = seeded()
    with pytest.raises(TransitionError, match="unchecked gates"):
        sodafire.record_introduction(
            store,
            ACTOR,
            "SODA1",
            method="burrito",
            grams=100,
            temp_c=1250,
        )
    with pytest.raises(ValidationError, match="at least one gate"):
        sodafire.check_gates(store, ACTOR, "SODA1")
    sodafire.check_gates(store, ACTOR, "SODA1", wadding=True, ventilation=True)
    with pytest.raises(ValidationError, match="wastes agent"):
        sodafire.record_introduction(
            store,
            ACTOR,
            "SODA1",
            method="burrito",
            grams=100,
            temp_c=1000,
        )
    with pytest.raises(ValidationError, match="named port"):
        sodafire.record_introduction(
            store,
            ACTOR,
            "SODA1",
            method="spray",
            grams=100,
            temp_c=1250,
        )
    sodafire.record_introduction(
        store,
        ACTOR,
        "SODA1",
        method="spray",
        grams=500,
        temp_c=1250,
        port="front spy",
    )
    with pytest.raises(ValidationError, match="beyond the planned"):
        sodafire.record_introduction(
            store,
            ACTOR,
            "SODA1",
            method="burrito",
            grams=300,
            temp_c=1280,
        )
    rows = sodafire.list_introductions(store, "SODA1")
    assert len(rows) == 1
    assert sodafire.get_session(store, "SODA1")["status"] == "firing"


def test_finish_requires_real_charge() -> None:
    store = seeded()
    with pytest.raises(TransitionError, match="only a firing"):
        sodafire.finish_firing(store, ACTOR, "SODA1", on="2026-03-10")
    sodafire.check_gates(store, ACTOR, "SODA1", wadding=True, ventilation=True)
    sodafire.record_introduction(
        store,
        ACTOR,
        "SODA1",
        method="cup",
        grams=100,
        temp_c=1250,
    )
    with pytest.raises(ValidationError, match="abandoned charge"):
        sodafire.finish_firing(store, ACTOR, "SODA1", on="2026-03-10")


def test_results_and_inspection() -> None:
    store = seeded()
    with pytest.raises(TransitionError, match="after the firing"):
        sodafire.record_result(
            store,
            ACTOR,
            "SODA1",
            piece_label="vase",
            surface="flashing",
        )
    session = fired(store)
    assert session["introduced_grams"] == 600
    assert session["charge_g_per_litre_tenths"] == 20
    row = sodafire.record_result(
        store,
        ACTOR,
        "SODA1",
        piece_label="Maya vase",
        surface="orange_peel",
        member_ref="M1",
        position="top shelf front",
    )
    assert row["session_code"] == "SODA1"
    sodafire.record_result(
        store,
        ACTOR,
        "SODA1",
        piece_label="tea bowl",
        surface="flashing",
    )
    assert len(sodafire.list_results(store, "SODA1")) == 2
    with pytest.raises(ValidationError, match="protective"):
        sodafire.inspect_kiln(
            store,
            ACTOR,
            "SODA1",
            corrosion_rating=4,
            on="2026-03-12",
        )
    session = sodafire.inspect_kiln(
        store,
        ACTOR,
        "SODA1",
        corrosion_rating=4,
        wash_applied=True,
        on="2026-03-12",
    )
    assert session["status"] == "inspected"
    assert session["corrosion_rating"] == 4


def test_attention_report_summary_cancel() -> None:
    store = seeded()
    attention = sodafire.sodafire_attention(store, on="2026-03-11")
    assert "wadding_unchecked" in attention[0]["reasons"]
    assert "planned_date_passed" in attention[0]["reasons"]
    fired(store)
    attention = sodafire.sodafire_attention(store, on="2026-03-11")
    assert "awaiting_kiln_inspection" in attention[0]["reasons"]
    report = sodafire.sodafire_report(store)
    assert report["agents"][0]["agent"] == "soda_ash"
    summary = sodafire.sodafire_summary(store, on="2026-03-11")
    assert summary["introduced_grams"] == 600
    with pytest.raises(TransitionError, match="only a planned"):
        sodafire.cancel_session(store, ACTOR, "SODA1")
    sodafire.add_session(
        store,
        ACTOR,
        code="SODA2",
        kiln_ref="GAS1",
        agent="salt",
        target_cone="9",
        planned_charge_grams=300,
        planned_on="2026-03-20",
    )
    assert sodafire.cancel_session(store, ACTOR, "SODA2")["status"] == "cancelled"
    assert sodafire.list_sessions(store, agent="salt")[0]["code"] == "SODA2"


def test_cli_round_trip(tmp_path) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "kilnly.db")
    base = ["--db", db, "--actor", "tester"]
    assert main(base + ["init"]) == 0
    assert main(base + ["member", "add", "M1", "--name", "Maya"]) == 0
    assert (
        main(
            base
            + [
                "kiln",
                "add",
                "GAS1",
                "--name",
                "Soda gas",
                "--fuel",
                "gas",
                "--capacity",
                "300",
                "--max-cone",
                "10",
            ]
        )
        == 0
    )
    assert (
        main(
            base
            + [
                "sodafire",
                "add-session",
                "SODA1",
                "--kiln",
                "GAS1",
                "--agent",
                "soda_ash",
                "--cone",
                "10",
                "--charge-grams",
                "600",
                "--on",
                "2026-03-10",
            ]
        )
        == 0
    )
    assert (
        main(
            base
            + [
                "sodafire",
                "gates",
                "SODA1",
                "--wadding",
                "--ventilation",
            ]
        )
        == 0
    )
    assert (
        main(
            base
            + [
                "sodafire",
                "introduce",
                "SODA1",
                "--method",
                "spray",
                "--grams",
                "600",
                "--temp-c",
                "1260",
                "--port",
                "front spy",
            ]
        )
        == 0
    )
    assert main(base + ["sodafire", "finish", "SODA1", "--on", "2026-03-10"]) == 0
    assert (
        main(
            base
            + [
                "sodafire",
                "result",
                "SODA1",
                "--piece",
                "vase",
                "--surface",
                "flashing",
                "--member",
                "M1",
            ]
        )
        == 0
    )
    assert (
        main(
            base
            + [
                "sodafire",
                "inspect",
                "SODA1",
                "--corrosion",
                "2",
                "--on",
                "2026-03-12",
            ]
        )
        == 0
    )
    for argv in (
        ["sodafire", "show", "SODA1"],
        ["sodafire", "introductions", "SODA1"],
        ["sodafire", "results", "SODA1"],
        ["sodafire", "list"],
        ["sodafire", "attention", "--on", "2026-03-13"],
        ["sodafire", "report"],
        ["sodafire", "summary", "--on", "2026-03-13"],
    ):
        assert main(["--db", db] + argv) == 0
