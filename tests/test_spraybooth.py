"""Spray booth: fan floor, pressure windows, gravity band, filters."""

from __future__ import annotations

import pytest
from helpers import ACTOR, make_store, seed_member

from kilnly import spraybooth
from kilnly.cli import main
from kilnly.errors import ConflictError, NotFoundError, TransitionError, ValidationError
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store, "M1", name="Maya")
    spraybooth.add_booth(
        store,
        ACTOR,
        code="BOOTH1",
        name="Glaze room booth",
        filter_type="pleated",
        fan_cfm=800,
        filter_interval_hours=10,
        installed_on="2026-01-10",
    )
    return store


def spray(store: Store, **overrides) -> dict:  # type: ignore[no-untyped-def]
    fields = {
        "member_ref": "M1",
        "glaze_name": "Tenmoku",
        "gun": "hvlp",
        "pressure_bar_tenths": 10,
        "sg_hundredths": 145,
        "coats": 3,
        "pieces": 12,
        "minutes": 60,
        "glaze_used_grams": 900,
        "reclaim_grams": 200,
        "respirator_checked": True,
        "on": "2026-03-01",
    }
    fields.update(overrides)
    return spraybooth.record_session(store, ACTOR, "BOOTH1", **fields)


def test_booth_registration() -> None:
    store = seeded()
    booth = spraybooth.get_booth(store, "BOOTH1")
    assert booth["status"] == "active"
    assert booth["filter_due"] is False
    with pytest.raises(ValidationError, match="stirs"):
        spraybooth.add_booth(
            store,
            ACTOR,
            code="WEAK",
            name="Weak booth",
            filter_type="baffle",
            fan_cfm=200,
        )
    with pytest.raises(ConflictError, match="already exists"):
        spraybooth.add_booth(
            store,
            ACTOR,
            code="BOOTH1",
            name="Again",
            filter_type="baffle",
            fan_cfm=500,
        )
    with pytest.raises(NotFoundError):
        spraybooth.get_booth(store, "NOPE")


def test_session_rules() -> None:
    store = seeded()
    with pytest.raises(ValidationError, match="respirator"):
        spray(store, respirator_checked=False)
    with pytest.raises(ValidationError, match="working window"):
        spray(store, pressure_bar_tenths=40)
    with pytest.raises(ValidationError, match="spraying band"):
        spray(store, sg_hundredths=175)
    with pytest.raises(ValidationError, match="cannot exceed"):
        spray(store, reclaim_grams=1000)
    row = spray(store)
    assert row["booth_code"] == "BOOTH1"
    booth = spraybooth.get_booth(store, "BOOTH1")
    assert booth["sessions"] == 1
    assert booth["pieces_sprayed"] == 12
    assert booth["reclaim_pct"] == 22
    assert booth["filter_minutes"] == 60
    assert len(spraybooth.list_sessions(store, "BOOTH1", gun="hvlp")) == 1
    assert spraybooth.list_sessions(store, "BOOTH1", gun="airbrush") == []


def test_filter_loading_and_change() -> None:
    store = seeded()
    for day in range(1, 11):
        spray(store, minutes=60, on=f"2026-03-{day:02d}")
    booth = spraybooth.get_booth(store, "BOOTH1")
    assert booth["filter_due"] is True
    with pytest.raises(TransitionError, match="change the filter"):
        spray(store, on="2026-03-11")
    attention = spraybooth.spraybooth_attention(store, on="2026-03-11")
    assert "filter_change_due" in attention[0]["reasons"]
    booth = spraybooth.change_filter(store, ACTOR, "BOOTH1", on="2026-03-11")
    assert booth["filter_minutes"] == 0
    assert booth["last_filter_on"] == "2026-03-11"
    spray(store, on="2026-03-12")


def test_status_attention_report_summary() -> None:
    store = seeded()
    spray(store)
    report = spraybooth.spraybooth_report(store)
    assert report["booths"][0]["reclaim_pct"] == 22
    assert report["guns"][0]["gun"] == "hvlp"
    summary = spraybooth.spraybooth_summary(store, on="2026-03-02")
    assert summary["pieces_sprayed"] == 12
    booth = spraybooth.set_booth_status(store, ACTOR, "BOOTH1", status="maintenance")
    assert booth["status"] == "maintenance"
    with pytest.raises(TransitionError, match="active booth"):
        spray(store, on="2026-03-03")
    spraybooth.set_booth_status(store, ACTOR, "BOOTH1", status="retired")
    with pytest.raises(TransitionError, match="retirement is final"):
        spraybooth.set_booth_status(store, ACTOR, "BOOTH1", status="active")
    assert spraybooth.list_booths(store, status="retired")[0]["code"] == "BOOTH1"


def test_cli_round_trip(tmp_path) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "kilnly.db")
    base = ["--db", db, "--actor", "tester"]
    assert main(base + ["init"]) == 0
    assert main(base + ["member", "add", "M1", "--name", "Maya"]) == 0
    assert (
        main(
            base
            + [
                "spraybooth",
                "add-booth",
                "BOOTH1",
                "--name",
                "Glaze booth",
                "--filter-type",
                "pleated",
                "--fan-cfm",
                "800",
                "--filter-interval-hours",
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
                "spraybooth",
                "session",
                "BOOTH1",
                "--member",
                "M1",
                "--glaze-name",
                "Tenmoku",
                "--gun",
                "hvlp",
                "--pressure-bar-tenths",
                "10",
                "--sg-hundredths",
                "145",
                "--coats",
                "3",
                "--pieces",
                "12",
                "--minutes",
                "60",
                "--glaze-used-grams",
                "900",
                "--reclaim-grams",
                "200",
                "--respirator",
                "--on",
                "2026-03-01",
            ]
        )
        == 0
    )
    assert (
        main(
            base
            + [
                "spraybooth",
                "filter",
                "BOOTH1",
                "--on",
                "2026-03-05",
            ]
        )
        == 0
    )
    for argv in (
        ["spraybooth", "show", "BOOTH1"],
        ["spraybooth", "sessions", "BOOTH1"],
        ["spraybooth", "list"],
        ["spraybooth", "attention", "--on", "2026-03-06"],
        ["spraybooth", "report"],
        ["spraybooth", "summary", "--on", "2026-03-06"],
    ):
        assert main(["--db", db] + argv) == 0
