"""Kiln wash: recipe sums, alumina floor, coats, flaking retirement."""

from __future__ import annotations

import pytest
from helpers import ACTOR, make_store, seed_member

from kilnly import kilnwash
from kilnly.cli import main
from kilnly.errors import ConflictError, NotFoundError, TransitionError, ValidationError
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store, "M1", name="Maya")
    kilnwash.add_batch(
        store,
        ACTOR,
        code="WASH1",
        name="Cone 6 wash",
        alumina_tenths=500,
        kaolin_tenths=250,
        silica_tenths=250,
        cone="6",
        sg_hundredths=140,
        mixed_on="2026-01-10",
    )
    return store


def coat(store: Store, **overrides) -> dict:  # type: ignore[no-untyped-def]
    fields = {
        "member_ref": "M1",
        "shelf_code": "SHELF1",
        "coats": 3,
        "dry_hours": 24,
        "on": "2026-03-01",
    }
    fields.update(overrides)
    return kilnwash.apply_wash(store, ACTOR, "WASH1", **fields)


def test_batch_registration() -> None:
    store = seeded()
    batch = kilnwash.get_batch(store, "WASH1")
    assert batch["status"] == "active"
    with pytest.raises(ValidationError, match="not 100"):
        kilnwash.add_batch(
            store,
            ACTOR,
            code="BAD1",
            name="Short",
            alumina_tenths=500,
            kaolin_tenths=250,
            silica_tenths=200,
            cone="6",
            sg_hundredths=140,
            mixed_on="2026-01-10",
        )
    with pytest.raises(ValidationError, match="sinter"):
        kilnwash.add_batch(
            store,
            ACTOR,
            code="BAD2",
            name="Low alumina",
            alumina_tenths=300,
            kaolin_tenths=400,
            silica_tenths=300,
            cone="10",
            sg_hundredths=140,
            mixed_on="2026-01-10",
        )
    with pytest.raises(ValidationError, match="outside the"):
        kilnwash.add_batch(
            store,
            ACTOR,
            code="BAD3",
            name="Thick",
            alumina_tenths=500,
            kaolin_tenths=250,
            silica_tenths=250,
            cone="6",
            sg_hundredths=170,
            mixed_on="2026-01-10",
        )
    with pytest.raises(ConflictError, match="already exists"):
        kilnwash.add_batch(
            store,
            ACTOR,
            code="WASH1",
            name="Again",
            alumina_tenths=500,
            kaolin_tenths=250,
            silica_tenths=250,
            cone="6",
            sg_hundredths=140,
            mixed_on="2026-01-10",
        )
    with pytest.raises(NotFoundError):
        kilnwash.get_batch(store, "NOPE")


def test_application_rules() -> None:
    store = seeded()
    with pytest.raises(ValidationError, match="one thick coat"):
        coat(store, coats=1)
    with pytest.raises(ValidationError, match="crust"):
        coat(store, coats=6)
    with pytest.raises(ValidationError, match="steam"):
        coat(store, dry_hours=4)
    row = coat(store)
    assert row["shelf_code"] == "SHELF1"
    with pytest.raises(ValidationError, match="live wash coat"):
        coat(store, on="2026-03-02")
    batch = kilnwash.get_batch(store, "WASH1")
    assert batch["live_coats"] == 1
    assert len(kilnwash.list_applications(store, "WASH1", live_only=True)) == 1


def test_firing_and_inspection() -> None:
    store = seeded()
    coat(store)
    with pytest.raises(ValidationError, match="sinter"):
        kilnwash.record_firing(store, ACTOR, "SHELF1", cone="10", on="2026-03-05")
    row = kilnwash.record_firing(store, ACTOR, "SHELF1", cone="6", on="2026-03-05")
    assert row["firings"] == 1
    sound = kilnwash.inspect_coat(
        store, ACTOR, "SHELF1", result="sound", on="2026-03-06"
    )
    assert sound["retired"] is False
    flaking = kilnwash.inspect_coat(
        store, ACTOR, "SHELF1", result="flaking", on="2026-03-07"
    )
    assert flaking["retired"] is True
    with pytest.raises(NotFoundError):
        kilnwash.record_firing(store, ACTOR, "SHELF1", cone="6", on="2026-03-08")
    coat(store, on="2026-03-09")


def test_stale_and_contaminated() -> None:
    store = seeded()
    with pytest.raises(TransitionError, match="soured"):
        coat(store, on="2026-09-01")
    kilnwash.set_batch_status(store, ACTOR, "WASH1", status="contaminated")
    with pytest.raises(TransitionError, match="only an active"):
        coat(store, on="2026-03-01")
    attention = kilnwash.kilnwash_attention(store, on="2026-03-01")
    assert "contaminated" in attention[0]["reasons"]


def test_status_report_summary() -> None:
    store = seeded()
    coat(store)
    kilnwash.record_firing(store, ACTOR, "SHELF1", cone="6", on="2026-03-05")
    report = kilnwash.kilnwash_report(store)
    assert report["batches"][0]["live_coats"] == 1
    assert report["live_shelves"][0]["shelf_code"] == "SHELF1"
    summary = kilnwash.kilnwash_summary(store, on="2026-03-06")
    assert summary["live_coats"] == 1
    kilnwash.set_batch_status(store, ACTOR, "WASH1", status="retired")
    with pytest.raises(TransitionError, match="retirement is final"):
        kilnwash.set_batch_status(store, ACTOR, "WASH1", status="active")
    assert kilnwash.list_batches(store, status="retired")[0]["code"] == "WASH1"


def test_cli_round_trip(tmp_path) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "kilnly.db")
    base = ["--db", db, "--actor", "tester"]
    assert main(base + ["init"]) == 0
    assert main(base + ["member", "add", "M1", "--name", "Maya"]) == 0
    assert (
        main(
            base
            + [
                "kilnwash",
                "add-batch",
                "WASH1",
                "--name",
                "Cone 6 wash",
                "--alumina-tenths",
                "500",
                "--kaolin-tenths",
                "250",
                "--silica-tenths",
                "250",
                "--cone",
                "6",
                "--sg-hundredths",
                "140",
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
                "kilnwash",
                "apply",
                "WASH1",
                "--member",
                "M1",
                "--shelf",
                "SHELF1",
                "--coats",
                "3",
                "--dry-hours",
                "24",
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
                "kilnwash",
                "firing",
                "SHELF1",
                "--cone",
                "6",
                "--on",
                "2026-03-05",
            ]
        )
        == 0
    )
    assert (
        main(
            base
            + [
                "kilnwash",
                "inspect",
                "SHELF1",
                "--result",
                "sound",
                "--on",
                "2026-03-06",
            ]
        )
        == 0
    )
    for argv in (
        ["kilnwash", "show", "WASH1"],
        ["kilnwash", "applications", "WASH1"],
        ["kilnwash", "list"],
        ["kilnwash", "attention", "--on", "2026-03-06"],
        ["kilnwash", "report"],
        ["kilnwash", "summary", "--on", "2026-03-06"],
    ):
        assert main(["--db", db] + argv) == 0
