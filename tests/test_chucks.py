"""Chucks: rim fit windows, leather-hard band, foot and service gates."""

from __future__ import annotations

import pytest
from helpers import ACTOR, make_store, seed_member

from kilnly import chucks
from kilnly.cli import main
from kilnly.errors import ConflictError, NotFoundError, TransitionError, ValidationError
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store, "M1", name="Maya")
    chucks.add_chuck(
        store,
        ACTOR,
        code="CYL1",
        name="Bowl cylinder",
        kind="cylinder",
        material="clay",
        diameter_mm=160,
        height_mm=120,
        service_interval_uses=3,
        acquired_on="2026-01-10",
    )
    return store


def trim(store: Store, **overrides) -> dict:  # type: ignore[no-untyped-def]
    fields = {
        "member_ref": "M1",
        "ware_form": "bowl",
        "rim_diameter_mm": 150,
        "moisture_tenths": 175,
        "tool": "loop",
        "foot": "foot_ring",
        "foot_depth_mm": 6,
        "shavings_grams": 120,
        "minutes": 8,
        "outcome": "clean",
        "on": "2026-03-01",
    }
    fields.update(overrides)
    return chucks.record_session(store, ACTOR, "CYL1", **fields)


def test_chuck_registration() -> None:
    store = seeded()
    chuck = chucks.get_chuck(store, "CYL1")
    assert chuck["status"] == "active"
    assert chuck["service_due"] is False
    with pytest.raises(ValidationError, match="pedestal"):
        chucks.add_chuck(
            store,
            ACTOR,
            code="PAD1",
            name="Tall pad",
            kind="pad",
            material="foam",
            diameter_mm=200,
            height_mm=90,
        )
    with pytest.raises(ValidationError, match="too shallow"):
        chucks.add_chuck(
            store,
            ACTOR,
            code="CONE1",
            name="Flat cone",
            kind="cone",
            material="wood",
            diameter_mm=180,
            height_mm=30,
        )
    with pytest.raises(ValidationError, match="does not"):
        chucks.add_chuck(
            store,
            ACTOR,
            code="GRIP1",
            name="Wood grip",
            kind="grip",
            material="wood",
            diameter_mm=150,
            height_mm=40,
        )
    with pytest.raises(ConflictError, match="already exists"):
        chucks.add_chuck(
            store,
            ACTOR,
            code="CYL1",
            name="Again",
            kind="pad",
            material="foam",
            diameter_mm=200,
            height_mm=30,
        )
    with pytest.raises(NotFoundError):
        chucks.get_chuck(store, "NOPE")


def test_fit_windows_by_kind() -> None:
    store = seeded()
    fit = chucks.fit_check(store, "CYL1", rim_diameter_mm=150)
    assert fit["fits"] is True
    assert fit["rim_pct_of_chuck"] == 94
    small = chucks.fit_check(store, "CYL1", rim_diameter_mm=80)
    assert small["fits"] is False
    chucks.add_chuck(
        store,
        ACTOR,
        code="PAD1",
        name="Dinner pad",
        kind="pad",
        material="foam",
        diameter_mm=300,
        height_mm=25,
    )
    # The same 150 mm rim that suits the cylinder sits on the pad
    # with margin, inside the pad window.
    assert chucks.fit_check(store, "PAD1", rim_diameter_mm=150)["fits"] is True
    assert chucks.fit_check(store, "PAD1", rim_diameter_mm=290)["fits"] is False


def test_session_rules() -> None:
    store = seeded()
    row = trim(store)
    assert row["outcome"] == "clean"
    assert chucks.get_chuck(store, "CYL1")["uses_since_service"] == 1
    with pytest.raises(ValidationError, match="leather-hard"):
        trim(store, moisture_tenths=240)
    with pytest.raises(ValidationError, match="leather-hard"):
        trim(store, moisture_tenths=110)
    with pytest.raises(ValidationError, match="outside its"):
        trim(store, rim_diameter_mm=90)
    with pytest.raises(ValidationError, match="scratch"):
        trim(store, foot_depth_mm=1)
    with pytest.raises(ValidationError, match="recessed"):
        trim(store, foot="flat", foot_depth_mm=5)
    with pytest.raises(ValidationError, match="no loop tool"):
        trim(store, shavings_grams=900, minutes=5)
    with pytest.raises(ValidationError, match="sponge"):
        trim(store, tool="sponge", shavings_grams=10)
    sponge = trim(store, tool="sponge", shavings_grams=0, foot="flat", foot_depth_mm=0)
    assert sponge["tool"] == "sponge"
    assert len(chucks.list_sessions(store, "CYL1")) == 2
    assert len(chucks.list_sessions(store, "CYL1", outcome="clean")) == 2
    assert chucks.list_sessions(store, "CYL1", outcome="cracked") == []


def test_service_gate_and_status() -> None:
    store = seeded()
    for _ in range(3):
        trim(store)
    assert chucks.get_chuck(store, "CYL1")["service_due"] is True
    with pytest.raises(TransitionError, match="interval"):
        trim(store)
    serviced = chucks.service_chuck(store, ACTOR, "CYL1", on="2026-03-05")
    assert serviced["uses_since_service"] == 0
    assert serviced["last_service_on"] == "2026-03-05"
    trim(store)
    chucks.set_chuck_status(store, ACTOR, "CYL1", status="maintenance")
    with pytest.raises(TransitionError, match="maintenance"):
        trim(store)
    chucks.set_chuck_status(store, ACTOR, "CYL1", status="retired")
    with pytest.raises(TransitionError, match="retirement is final"):
        chucks.set_chuck_status(store, ACTOR, "CYL1", status="active")
    with pytest.raises(TransitionError, match="retired"):
        chucks.service_chuck(store, ACTOR, "CYL1", on="2026-03-06")


def test_attention_report_summary() -> None:
    store = seeded()
    chucks.add_chuck(
        store,
        ACTOR,
        code="PAD1",
        name="Unused pad",
        kind="pad",
        material="foam",
        diameter_mm=300,
        height_mm=25,
        acquired_on="2023-01-01",
    )
    for _ in range(3):
        trim(store, outcome="chattered")
    # Service resets the gate so two more poor sessions can land.
    chucks.service_chuck(store, ACTOR, "CYL1", on="2026-03-02")
    trim(store, outcome="off_center")
    trim(store, outcome="cracked")
    attention = chucks.chucks_attention(store, on="2026-03-10")
    by_code = {row["code"]: row["reasons"] for row in attention}
    assert "poor_trimming_record" in by_code["CYL1"]
    assert "never_used" in by_code["PAD1"]
    assert "unserviced_over_two_years" in by_code["PAD1"]
    report = chucks.chucks_report(store)
    assert report["warnings"]
    assert {row["outcome"] for row in report["outcomes"]} == {
        "chattered",
        "off_center",
        "cracked",
    }
    summary = chucks.chucks_summary(store, on="2026-03-10")
    assert summary["chucks"] == 2
    assert summary["sessions"] == 5
    assert summary["clean_sessions"] == 0
    assert summary["shavings_grams"] == 600
    assert set(summary["attention"]) == {"CYL1", "PAD1"}
    listed = chucks.list_chucks(store, kind="pad")
    assert [row["code"] for row in listed] == ["PAD1"]
    assert chucks.list_chucks(store, status="retired") == []


def test_chuck_cli(tmp_path, capsys) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "kilnly.db")
    base = ["--db", db, "--actor", "tester"]
    assert main(base + ["init"]) == 0
    assert main(base + ["member", "add", "M1", "--name", "Maya"]) == 0
    assert (
        main(
            base
            + [
                "chuck",
                "add-chuck",
                "CYL1",
                "--name",
                "Bowl cylinder",
                "--kind",
                "cylinder",
                "--material",
                "clay",
                "--diameter-mm",
                "160",
                "--height-mm",
                "120",
            ]
        )
        == 0
    )
    assert (
        main(
            base
            + [
                "chuck",
                "session",
                "CYL1",
                "--member",
                "M1",
                "--ware-form",
                "bowl",
                "--rim-diameter-mm",
                "150",
                "--moisture-tenths",
                "175",
                "--tool",
                "loop",
                "--foot",
                "foot_ring",
                "--foot-depth-mm",
                "6",
                "--shavings-grams",
                "120",
                "--minutes",
                "8",
                "--outcome",
                "clean",
                "--on",
                "2026-03-01",
            ]
        )
        == 0
    )
    for argv in (
        ["chuck", "show", "CYL1"],
        ["chuck", "fit", "CYL1", "--rim-diameter-mm", "150"],
        ["chuck", "sessions", "CYL1"],
        ["chuck", "list"],
        ["chuck", "attention", "--on", "2026-03-10"],
        ["chuck", "report"],
        ["chuck", "summary", "--on", "2026-03-10"],
        ["chuck", "service", "CYL1", "--on", "2026-03-11"],
        ["chuck", "status", "CYL1", "--status", "maintenance"],
    ):
        assert main(base + argv) == 0, argv
    out = capsys.readouterr().out
    assert "CYL1" in out
    assert "fits" in out
