"""Forms: slab thickness, dwell windows, shrinkage, service gates."""

from __future__ import annotations

import pytest
from helpers import ACTOR, make_store, seed_member

from kilnly import forms
from kilnly.cli import main
from kilnly.errors import ConflictError, NotFoundError, TransitionError, ValidationError
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store, "M1", name="Maya")
    forms.add_form(
        store,
        ACTOR,
        code="HUMP1",
        name="Dinner plate hump",
        kind="hump",
        material="foam",
        diameter_mm=280,
        depth_mm=40,
        service_interval_uses=3,
        acquired_on="2026-01-10",
    )
    return store


def drape(store: Store, **overrides) -> dict:  # type: ignore[no-untyped-def]
    fields = {
        "member_ref": "M1",
        "clay_name": "Stoneware",
        "slab_thickness_mm": 8,
        "moisture_tenths": 220,
        "shrinkage_tenths": 120,
        "release_agent": "cornstarch",
        "dwell_hours": 24,
        "outcome": "clean",
        "on": "2026-03-01",
    }
    fields.update(overrides)
    return forms.record_session(store, ACTOR, "HUMP1", **fields)


def test_form_registration() -> None:
    store = seeded()
    form = forms.get_form(store, "HUMP1")
    assert form["status"] == "active"
    assert form["service_due"] is False
    with pytest.raises(ValidationError, match="bucket"):
        forms.add_form(
            store,
            ACTOR,
            code="DEEP",
            name="Too deep",
            kind="slump",
            material="plaster",
            diameter_mm=200,
            depth_mm=150,
        )
    with pytest.raises(ConflictError, match="already exists"):
        forms.add_form(
            store,
            ACTOR,
            code="HUMP1",
            name="Again",
            kind="hump",
            material="wood",
            diameter_mm=200,
            depth_mm=30,
        )
    with pytest.raises(NotFoundError):
        forms.get_form(store, "NOPE")


def test_session_rules() -> None:
    store = seeded()
    with pytest.raises(ValidationError, match="handbuilding band"):
        drape(store, moisture_tenths=300)
    with pytest.raises(ValidationError, match="tears at the shoulder"):
        drape(store, slab_thickness_mm=3)
    with pytest.raises(ValidationError, match="lifted too"):
        drape(store, dwell_hours=4)
    with pytest.raises(ValidationError, match="forgotten"):
        drape(store, dwell_hours=200)
    with pytest.raises(ValidationError, match="bare foam"):
        drape(store, release_agent="none")
    row = drape(store)
    assert row["finished_diameter_mm"] == 246
    size = forms.finished_size(store, "HUMP1", shrinkage_tenths=120)
    assert size["finished_diameter_mm"] == 246
    assert size["finished_depth_mm"] == 35
    form = forms.get_form(store, "HUMP1")
    assert form["success_pct"] == 100
    assert len(forms.list_sessions(store, "HUMP1", outcome="clean")) == 1
    assert forms.list_sessions(store, "HUMP1", outcome="cracked") == []


def test_service_gate() -> None:
    store = seeded()
    for day in (1, 2, 3):
        drape(store, on=f"2026-03-{day:02d}")
    form = forms.get_form(store, "HUMP1")
    assert form["service_due"] is True
    with pytest.raises(TransitionError, match="resurface"):
        drape(store, on="2026-03-04")
    attention = forms.forms_attention(store, on="2026-03-04")
    assert "service_due" in attention[0]["reasons"]
    form = forms.service_form(store, ACTOR, "HUMP1", on="2026-03-04")
    assert form["uses_since_service"] == 0
    drape(store, on="2026-03-05")


def test_status_report_summary() -> None:
    store = seeded()
    drape(store)
    drape(store, outcome="cracked", on="2026-03-02")
    report = forms.forms_report(store)
    assert report["forms"][0]["success_pct"] == 50
    assert report["outcomes"][0]["sessions"] == 1
    summary = forms.forms_summary(store, on="2026-03-03")
    assert summary["clean_sessions"] == 1
    forms.set_form_status(store, ACTOR, "HUMP1", status="maintenance")
    with pytest.raises(TransitionError, match="active form"):
        drape(store, on="2026-03-04")
    forms.set_form_status(store, ACTOR, "HUMP1", status="retired")
    with pytest.raises(TransitionError, match="retirement is final"):
        forms.set_form_status(store, ACTOR, "HUMP1", status="active")
    assert forms.list_forms(store, status="retired")[0]["code"] == "HUMP1"
    assert len(forms.list_forms(store, kind="hump")) == 1


def test_cli_round_trip(tmp_path) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "kilnly.db")
    base = ["--db", db, "--actor", "tester"]
    assert main(base + ["init"]) == 0
    assert main(base + ["member", "add", "M1", "--name", "Maya"]) == 0
    assert (
        main(
            base
            + [
                "form",
                "add-form",
                "HUMP1",
                "--name",
                "Plate hump",
                "--kind",
                "hump",
                "--material",
                "foam",
                "--diameter-mm",
                "280",
                "--depth-mm",
                "40",
                "--on",
                "2026-01-10",
            ]
        )
        == 0
    )
    assert (
        main(
            base
            + [
                "form",
                "session",
                "HUMP1",
                "--member",
                "M1",
                "--clay-name",
                "Stoneware",
                "--slab-thickness-mm",
                "8",
                "--moisture-tenths",
                "220",
                "--shrinkage-tenths",
                "120",
                "--release-agent",
                "cornstarch",
                "--dwell-hours",
                "24",
                "--outcome",
                "clean",
                "--on",
                "2026-03-01",
            ]
        )
        == 0
    )
    assert main(base + ["form", "service", "HUMP1", "--on", "2026-03-05"]) == 0
    for argv in (
        ["form", "show", "HUMP1"],
        ["form", "sessions", "HUMP1"],
        ["form", "size", "HUMP1", "--shrinkage-tenths", "120"],
        ["form", "list"],
        ["form", "attention", "--on", "2026-03-06"],
        ["form", "report"],
        ["form", "summary", "--on", "2026-03-06"],
    ):
        assert main(["--db", db] + argv) == 0
