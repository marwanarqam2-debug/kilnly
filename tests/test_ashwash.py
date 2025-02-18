"""Wood ash washing: PPE gate, falling pH, yield and draw-down."""

from __future__ import annotations

import pytest
from helpers import ACTOR, make_store, seed_member

from kilnly import ashwash
from kilnly.cli import main
from kilnly.errors import ConflictError, NotFoundError, TransitionError, ValidationError
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store, "M1", name="Maya")
    ashwash.add_batch(
        store,
        ACTOR,
        code="OAK1",
        species="oak",
        source="studio wood kiln ash pit",
        collected_on="2026-03-01",
        raw_grams=8000,
        charcoal_pct_tenths=80,
    )
    return store


def wash(store: Store, phs: tuple[int, ...] = (132, 118, 101, 84)) -> dict:
    ashwash.check_ppe(store, ACTOR, "OAK1")
    row = {}
    for index, ph in enumerate(phs):
        row = ashwash.record_cycle(
            store,
            ACTOR,
            "OAK1",
            on=f"2026-03-{2 + index:02d}",
            water_litres=20,
            soak_hours=24,
            ph_tenths=ph,
        )
    return row


def test_batch_registration() -> None:
    store = seeded()
    batch = ashwash.get_batch(store, "OAK1")
    assert batch["status"] == "collected"
    assert batch["cycles"] == 0
    with pytest.raises(ValidationError, match="charcoal pile"):
        ashwash.add_batch(
            store,
            ACTOR,
            code="OAK2",
            species="oak",
            source="fireplace",
            collected_on="2026-03-01",
            raw_grams=2000,
            charcoal_pct_tenths=500,
        )
    with pytest.raises(ConflictError, match="already exists"):
        ashwash.add_batch(
            store,
            ACTOR,
            code="OAK1",
            species="oak",
            source="fireplace",
            collected_on="2026-03-01",
            raw_grams=2000,
        )
    with pytest.raises(NotFoundError):
        ashwash.get_batch(store, "NOPE")


def test_ppe_gate_and_falling_ph() -> None:
    store = seeded()
    with pytest.raises(TransitionError, match="PPE check"):
        ashwash.record_cycle(
            store,
            ACTOR,
            "OAK1",
            on="2026-03-02",
            water_litres=20,
            soak_hours=24,
            ph_tenths=132,
        )
    row = wash(store, (132, 118))
    assert row["status"] == "washing"
    assert row["last_ph_tenths"] == 118
    with pytest.raises(ValidationError, match="turn caustic"):
        ashwash.record_cycle(
            store,
            ACTOR,
            "OAK1",
            on="2026-03-05",
            water_litres=20,
            soak_hours=24,
            ph_tenths=125,
        )
    with pytest.raises(ValidationError, match="at least 3"):
        ashwash.dry_batch(store, ACTOR, "OAK1", on="2026-03-06", dried_grams=3000)
    ashwash.record_cycle(
        store,
        ACTOR,
        "OAK1",
        on="2026-03-06",
        water_litres=20,
        soak_hours=24,
        ph_tenths=99,
    )
    with pytest.raises(ValidationError, match="still holds lye"):
        ashwash.dry_batch(store, ACTOR, "OAK1", on="2026-03-07", dried_grams=3000)
    assert len(ashwash.list_cycles(store, "OAK1")) == 3


def test_dry_draw_melt_and_exhaustion() -> None:
    store = seeded()
    wash(store)
    with pytest.raises(ValidationError, match="reweigh"):
        ashwash.dry_batch(store, ACTOR, "OAK1", on="2026-03-10", dried_grams=9000)
    ready = ashwash.dry_batch(store, ACTOR, "OAK1", on="2026-03-10", dried_grams=3200)
    assert ready["status"] == "ready"
    assert ready["yield_pct"] == 40
    assert ready["remaining_grams"] == 3200
    attention = ashwash.ashwash_attention(store, on="2026-03-11")
    assert "ready_never_melt_tested" in attention[0]["reasons"]
    melt = ashwash.record_melt(
        store, ACTOR, "OAK1", cone="10", verdict="glossy", on="2026-03-15"
    )
    assert melt["batch_code"] == "OAK1"
    assert len(ashwash.list_melts(store, "OAK1")) == 1
    with pytest.raises(ValidationError, match="exceeds"):
        ashwash.draw_batch(
            store, ACTOR, "OAK1", member_ref="M1", grams=4000, on="2026-03-16"
        )
    drawn = ashwash.draw_batch(
        store,
        ACTOR,
        "OAK1",
        member_ref="M1",
        grams=3200,
        on="2026-03-16",
        purpose="nuka glaze",
    )
    assert drawn["status"] == "exhausted"
    assert drawn["remaining_grams"] == 0
    with pytest.raises(TransitionError, match="only ready"):
        ashwash.draw_batch(
            store, ACTOR, "OAK1", member_ref="M1", grams=10, on="2026-03-17"
        )
    report = ashwash.ashwash_report(store)
    assert report["species"][0]["yield_pct"] == 40
    summary = ashwash.ashwash_summary(store, on="2026-03-20")
    assert summary["batches"] == 1


def test_ashwash_cli(tmp_path) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "ash.db")
    base = ["--db", db, "--actor", "tester"]
    assert main(base + ["init"]) == 0
    assert main(base + ["member", "add", "M1", "--name", "Maya"]) == 0
    assert (
        main(
            base
            + [
                "ashwash",
                "add-batch",
                "OAK1",
                "--species",
                "oak",
                "--source",
                "wood kiln ash pit",
                "--on",
                "2026-03-01",
                "--raw-grams",
                "8000",
            ]
        )
        == 0
    )
    assert main(base + ["ashwash", "ppe", "OAK1"]) == 0
    for index, ph in enumerate((132, 110, 84)):
        assert (
            main(
                base
                + [
                    "ashwash",
                    "cycle",
                    "OAK1",
                    "--on",
                    f"2026-03-0{2 + index}",
                    "--water-litres",
                    "20",
                    "--soak-hours",
                    "24",
                    "--ph-tenths",
                    str(ph),
                ]
            )
            == 0
        )
    assert (
        main(
            base
            + [
                "ashwash",
                "dry",
                "OAK1",
                "--on",
                "2026-03-10",
                "--dried-grams",
                "3200",
            ]
        )
        == 0
    )
    assert (
        main(
            base
            + [
                "ashwash",
                "melt",
                "OAK1",
                "--cone",
                "10",
                "--verdict",
                "glossy",
                "--on",
                "2026-03-15",
            ]
        )
        == 0
    )
    assert (
        main(
            base
            + [
                "ashwash",
                "draw",
                "OAK1",
                "--member",
                "M1",
                "--grams",
                "500",
                "--on",
                "2026-03-16",
            ]
        )
        == 0
    )
    for argv in (
        ["ashwash", "show", "OAK1"],
        ["ashwash", "cycles", "OAK1"],
        ["ashwash", "melts", "OAK1"],
        ["ashwash", "list"],
        ["ashwash", "attention", "--on", "2026-03-20"],
        ["ashwash", "report"],
        ["ashwash", "summary", "--on", "2026-03-20"],
    ):
        assert main(["--db", db] + argv) == 0
