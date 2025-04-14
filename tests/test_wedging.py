"""Wedging: moisture bands, cut checks, surface renewal gates."""

from __future__ import annotations

import pytest
from helpers import ACTOR, make_store, seed_member

from kilnly import wedging
from kilnly.cli import main
from kilnly.errors import ConflictError, NotFoundError, TransitionError, ValidationError
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store, "M1", name="Maya")
    wedging.add_station(
        store,
        ACTOR,
        code="WEDGE1",
        name="Canvas table",
        surface="canvas",
        renewal_interval_kg=10,
        installed_on="2026-01-10",
    )
    return store


def wedge(store: Store, **overrides) -> dict:  # type: ignore[no-untyped-def]
    fields = {
        "member_ref": "M1",
        "clay_name": "Stoneware",
        "method": "spiral",
        "purpose": "throwing",
        "input_grams": 5000,
        "output_grams": 4900,
        "moisture_before_tenths": 240,
        "moisture_after_tenths": 235,
        "cuts": 3,
        "air_pockets": 1,
        "minutes": 10,
        "on": "2026-03-01",
    }
    fields.update(overrides)
    return wedging.record_session(store, ACTOR, "WEDGE1", **fields)


def test_station_registration() -> None:
    store = seeded()
    station = wedging.get_station(store, "WEDGE1")
    assert station["status"] == "active"
    assert station["renewal_due"] is False
    with pytest.raises(ValidationError):
        wedging.add_station(store, ACTOR, code="X1", name="Bad", surface="marble")
    with pytest.raises(ConflictError, match="already exists"):
        wedging.add_station(store, ACTOR, code="WEDGE1", name="Again", surface="wood")
    with pytest.raises(NotFoundError):
        wedging.get_station(store, "NOPE")


def test_session_rules() -> None:
    store = seeded()
    with pytest.raises(ValidationError, match="outside its"):
        wedge(store, moisture_after_tenths=290)
    with pytest.raises(ValidationError, match="cannot weigh more"):
        wedge(store, output_grams=5100)
    with pytest.raises(ValidationError, match="ceiling"):
        wedge(store, output_grams=4500)
    with pytest.raises(ValidationError, match="not wedging"):
        wedge(store, minutes=1)
    row = wedge(store)
    assert row["ready"] is True
    failed = wedge(store, air_pockets=6, on="2026-03-02")
    assert failed["ready"] is False
    station = wedging.get_station(store, "WEDGE1")
    assert station["sessions"] == 2
    assert station["failed_checks"] == 1
    assert len(wedging.list_sessions(store, "WEDGE1", method="spiral")) == 2
    assert wedging.list_sessions(store, "WEDGE1", method="rams_head") == []


def test_plaster_and_wire_rules() -> None:
    store = seeded()
    wedging.add_station(
        store, ACTOR, code="PLASTER1", name="Plaster slab", surface="plaster"
    )
    with pytest.raises(ValidationError, match="saturated"):
        wedging.record_session(
            store,
            ACTOR,
            "PLASTER1",
            member_ref="M1",
            clay_name="Reclaim",
            method="cut_and_slam",
            purpose="throwing",
            input_grams=5000,
            output_grams=4700,
            moisture_before_tenths=250,
            moisture_after_tenths=260,
            cuts=2,
            air_pockets=0,
            minutes=10,
            on="2026-03-01",
        )
    wedging.add_station(
        store,
        ACTOR,
        code="NOWIRE",
        name="Bare bench",
        surface="wood",
        wire_cutter=False,
    )
    with pytest.raises(ValidationError, match="no cutting wire"):
        wedging.record_session(
            store,
            ACTOR,
            "NOWIRE",
            member_ref="M1",
            clay_name="Stoneware",
            method="rams_head",
            purpose="handbuilding",
            input_grams=3000,
            output_grams=2950,
            moisture_before_tenths=220,
            moisture_after_tenths=215,
            cuts=3,
            air_pockets=0,
            minutes=8,
            on="2026-03-01",
        )


def test_renewal_loading_and_change() -> None:
    store = seeded()
    wedge(store)
    wedge(store, on="2026-03-02")
    station = wedging.get_station(store, "WEDGE1")
    assert station["renewal_due"] is True
    with pytest.raises(TransitionError, match="renew the surface"):
        wedge(store, on="2026-03-03")
    attention = wedging.wedging_attention(store, on="2026-03-03")
    assert "surface_renewal_due" in attention[0]["reasons"]
    station = wedging.renew_surface(store, ACTOR, "WEDGE1", on="2026-03-03")
    assert station["grams_since_renewal"] == 0
    wedge(store, on="2026-03-04")


def test_status_attention_report_summary() -> None:
    store = seeded()
    wedge(store)
    report = wedging.wedging_report(store)
    assert report["stations"][0]["wedged_kg"] == 4.9
    assert report["methods"][0]["method"] == "spiral"
    assert report["clays"][0]["avg_moisture_pct"] == 23.5
    summary = wedging.wedging_summary(store, on="2026-03-02")
    assert summary["wedged_grams"] == 4900
    station = wedging.set_station_status(store, ACTOR, "WEDGE1", status="maintenance")
    assert station["status"] == "maintenance"
    with pytest.raises(TransitionError, match="active station"):
        wedge(store, on="2026-03-03")
    wedging.set_station_status(store, ACTOR, "WEDGE1", status="retired")
    with pytest.raises(TransitionError, match="retirement is final"):
        wedging.set_station_status(store, ACTOR, "WEDGE1", status="active")
    assert wedging.list_stations(store, status="retired")[0]["code"] == "WEDGE1"


def test_cli_round_trip(tmp_path) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "kilnly.db")
    base = ["--db", db, "--actor", "tester"]
    assert main(base + ["init"]) == 0
    assert main(base + ["member", "add", "M1", "--name", "Maya"]) == 0
    assert (
        main(
            base
            + [
                "wedging",
                "add-station",
                "WEDGE1",
                "--name",
                "Canvas table",
                "--surface",
                "canvas",
                "--renewal-interval-kg",
                "200",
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
                "wedging",
                "session",
                "WEDGE1",
                "--member",
                "M1",
                "--clay-name",
                "Stoneware",
                "--method",
                "spiral",
                "--purpose",
                "throwing",
                "--input-grams",
                "5000",
                "--output-grams",
                "4900",
                "--moisture-before-tenths",
                "240",
                "--moisture-after-tenths",
                "235",
                "--cuts",
                "3",
                "--air-pockets",
                "1",
                "--minutes",
                "10",
                "--on",
                "2026-03-01",
            ]
        )
        == 0
    )
    assert main(base + ["wedging", "renew", "WEDGE1", "--on", "2026-03-05"]) == 0
    for argv in (
        ["wedging", "show", "WEDGE1"],
        ["wedging", "sessions", "WEDGE1"],
        ["wedging", "list"],
        ["wedging", "attention", "--on", "2026-03-06"],
        ["wedging", "report"],
        ["wedging", "summary", "--on", "2026-03-06"],
    ):
        assert main(["--db", db] + argv) == 0
