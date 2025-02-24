"""Terra sigillata: levigation ratio, layer order, SG window, draws."""

from __future__ import annotations

import pytest
from helpers import ACTOR, make_store, seed_member

from kilnly import terrasig
from kilnly.cli import main
from kilnly.errors import ConflictError, NotFoundError, TransitionError, ValidationError
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store, "M1", name="Maya")
    terrasig.add_batch(
        store,
        ACTOR,
        code="RED1",
        clay_name="Redart",
        colour="brick red",
        clay_grams=1000,
        water_ml=3000,
        deflocculant="sodium_silicate",
        defloc_grams_tenths=50,
        mixed_on="2026-03-01",
    )
    return store


def siphon_both(store: Store, sg: int = 118) -> dict:
    terrasig.record_siphon(
        store,
        ACTOR,
        "RED1",
        layer="top",
        volume_ml=900,
        sg_hundredths=112,
        settle_hours=24,
        on="2026-03-02",
    )
    return terrasig.record_siphon(
        store,
        ACTOR,
        "RED1",
        layer="middle",
        volume_ml=700,
        sg_hundredths=sg,
        settle_hours=24,
        on="2026-03-03",
    )


def ready(store: Store) -> dict:
    siphon_both(store)
    return terrasig.finish_batch(store, ACTOR, "RED1", on="2026-03-04")


def test_batch_registration_and_ratio() -> None:
    store = seeded()
    batch = terrasig.get_batch(store, "RED1")
    assert batch["status"] == "mixed"
    assert batch["siphons"] == 0
    with pytest.raises(ValidationError, match="too thick"):
        terrasig.add_batch(
            store,
            ACTOR,
            code="THICK",
            clay_name="Redart",
            colour="red",
            clay_grams=1000,
            water_ml=1000,
            deflocculant="none",
            mixed_on="2026-03-01",
        )
    with pytest.raises(ValidationError, match="too thin"):
        terrasig.add_batch(
            store,
            ACTOR,
            code="THIN",
            clay_name="Redart",
            colour="red",
            clay_grams=500,
            water_ml=4000,
            deflocculant="none",
            mixed_on="2026-03-01",
        )
    with pytest.raises(ValidationError, match="no dose"):
        terrasig.add_batch(
            store,
            ACTOR,
            code="NODOSE",
            clay_name="Redart",
            colour="red",
            clay_grams=1000,
            water_ml=3000,
            deflocculant="darvan",
            mixed_on="2026-03-01",
        )
    with pytest.raises(ValidationError, match="over-deflocculates"):
        terrasig.add_batch(
            store,
            ACTOR,
            code="OVER",
            clay_name="Redart",
            colour="red",
            clay_grams=1000,
            water_ml=3000,
            deflocculant="soda_ash",
            defloc_grams_tenths=300,
            mixed_on="2026-03-01",
        )
    with pytest.raises(ConflictError, match="already exists"):
        terrasig.add_batch(
            store,
            ACTOR,
            code="RED1",
            clay_name="Redart",
            colour="red",
            clay_grams=1000,
            water_ml=3000,
            deflocculant="none",
            mixed_on="2026-03-01",
        )
    with pytest.raises(NotFoundError):
        terrasig.get_batch(store, "NOPE")


def test_layer_order_and_settle_time() -> None:
    store = seeded()
    with pytest.raises(ValidationError, match="top layer comes off first"):
        terrasig.record_siphon(
            store,
            ACTOR,
            "RED1",
            layer="middle",
            volume_ml=500,
            sg_hundredths=115,
            settle_hours=24,
            on="2026-03-02",
        )
    with pytest.raises(ValidationError, match="coarse fraction is still falling"):
        terrasig.record_siphon(
            store,
            ACTOR,
            "RED1",
            layer="top",
            volume_ml=500,
            sg_hundredths=115,
            settle_hours=4,
            on="2026-03-02",
        )
    terrasig.record_siphon(
        store,
        ACTOR,
        "RED1",
        layer="top",
        volume_ml=900,
        sg_hundredths=112,
        settle_hours=24,
        on="2026-03-02",
    )
    with pytest.raises(ValidationError, match="already"):
        terrasig.record_siphon(
            store,
            ACTOR,
            "RED1",
            layer="top",
            volume_ml=100,
            sg_hundredths=112,
            settle_hours=24,
            on="2026-03-03",
        )
    with pytest.raises(ValidationError, match="more than the"):
        terrasig.record_siphon(
            store,
            ACTOR,
            "RED1",
            layer="middle",
            volume_ml=2500,
            sg_hundredths=118,
            settle_hours=24,
            on="2026-03-03",
        )
    rows = terrasig.list_siphons(store, "RED1")
    assert [r["layer"] for r in rows] == ["top"]


def test_finish_sg_window() -> None:
    store = seeded()
    with pytest.raises(TransitionError, match="only a settling"):
        terrasig.finish_batch(store, ACTOR, "RED1", on="2026-03-02")
    terrasig.record_siphon(
        store,
        ACTOR,
        "RED1",
        layer="top",
        volume_ml=900,
        sg_hundredths=112,
        settle_hours=24,
        on="2026-03-02",
    )
    with pytest.raises(ValidationError, match="both layers"):
        terrasig.finish_batch(store, ACTOR, "RED1", on="2026-03-03")

    heavy = seeded()
    siphon_both(heavy, sg=132)
    with pytest.raises(ValidationError, match="cracks"):
        terrasig.finish_batch(heavy, ACTOR, "RED1", on="2026-03-04")
    diluted = terrasig.dilute_batch(heavy, ACTOR, "RED1", water_ml=500, on="2026-03-04")
    assert diluted["diluted_ml"] == 500

    light = seeded()
    siphon_both(light, sg=106)
    with pytest.raises(ValidationError, match="coloured water"):
        terrasig.finish_batch(light, ACTOR, "RED1", on="2026-03-04")


def test_ready_draw_and_exhaust() -> None:
    store = seeded()
    with pytest.raises(TransitionError, match="only ready"):
        terrasig.draw_batch(
            store, ACTOR, "RED1", member_ref="M1", ml=100, on="2026-03-02"
        )
    batch = ready(store)
    assert batch["status"] == "ready"
    assert batch["yield_ml"] == 1600
    assert batch["yield_pct"] == 53
    with pytest.raises(ValidationError, match="exceeds"):
        terrasig.draw_batch(
            store, ACTOR, "RED1", member_ref="M1", ml=2000, on="2026-03-05"
        )
    batch = terrasig.draw_batch(
        store,
        ACTOR,
        "RED1",
        member_ref="M1",
        ml=1600,
        on="2026-03-05",
        purpose="burnishing session",
    )
    assert batch["status"] == "exhausted"
    assert batch["remaining_ml"] == 0
    assert batch["drawn_ml"] == 1600


def test_burnish_tests() -> None:
    store = seeded()
    with pytest.raises(TransitionError, match="ready sig"):
        terrasig.record_burnish_test(
            store,
            ACTOR,
            "RED1",
            coats=3,
            sheen=8,
            cone="06",
            verdict="satin",
            on="2026-03-02",
        )
    ready(store)
    with pytest.raises(ValidationError, match="contradicts"):
        terrasig.record_burnish_test(
            store,
            ACTOR,
            "RED1",
            coats=3,
            sheen=5,
            cone="06",
            verdict="mirror",
            on="2026-03-06",
        )
    row = terrasig.record_burnish_test(
        store,
        ACTOR,
        "RED1",
        coats=4,
        sheen=9,
        cone="06",
        verdict="mirror",
        on="2026-03-06",
    )
    assert row["batch_code"] == "RED1"
    tests = terrasig.list_burnish_tests(store, "RED1")
    assert len(tests) == 1
    assert terrasig.get_batch(store, "RED1")["best_sheen"] == 9


def test_spoil_attention_report_summary() -> None:
    store = seeded()
    attention = terrasig.terrasig_attention(store, on="2026-03-10")
    assert attention[0]["reasons"] == ["mixed_not_yet_siphoned"]
    ready(store)
    attention = terrasig.terrasig_attention(store, on="2026-03-10")
    assert "ready_never_burnish_tested" in attention[0]["reasons"]
    report = terrasig.terrasig_report(store)
    assert report["clays"][0]["yield_pct"] == 53
    summary = terrasig.terrasig_summary(store, on="2026-03-10")
    assert summary["ready"] == 1
    assert summary["remaining_ml"] == 1600
    spoiled = terrasig.spoil_batch(store, ACTOR, "RED1", reason="mould")
    assert spoiled["status"] == "spoiled"
    with pytest.raises(TransitionError, match="already spoiled"):
        terrasig.spoil_batch(store, ACTOR, "RED1", reason="mould")
    assert terrasig.list_batches(store, status="spoiled")[0]["code"] == "RED1"
    assert terrasig.list_batches(store, deflocculant="sodium_silicate")


def test_cli_round_trip(tmp_path) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "kilnly.db")
    base = ["--db", db, "--actor", "tester"]
    assert main(base + ["init"]) == 0
    assert main(base + ["member", "add", "M1", "--name", "Maya"]) == 0
    assert (
        main(
            base
            + [
                "terrasig",
                "add-batch",
                "RED1",
                "--clay-name",
                "Redart",
                "--colour",
                "brick red",
                "--clay-grams",
                "1000",
                "--water-ml",
                "3000",
                "--deflocculant",
                "sodium_silicate",
                "--defloc-grams-tenths",
                "50",
                "--on",
                "2026-03-01",
            ]
        )
        == 0
    )
    for layer, volume, sg, on in (
        ("top", "900", "112", "2026-03-02"),
        ("middle", "700", "118", "2026-03-03"),
    ):
        assert (
            main(
                base
                + [
                    "terrasig",
                    "siphon",
                    "RED1",
                    "--layer",
                    layer,
                    "--volume-ml",
                    volume,
                    "--sg-hundredths",
                    sg,
                    "--settle-hours",
                    "24",
                    "--on",
                    on,
                ]
            )
            == 0
        )
    assert main(base + ["terrasig", "finish", "RED1", "--on", "2026-03-04"]) == 0
    assert (
        main(
            base
            + [
                "terrasig",
                "burnish",
                "RED1",
                "--coats",
                "4",
                "--sheen",
                "9",
                "--cone",
                "06",
                "--verdict",
                "mirror",
                "--on",
                "2026-03-06",
            ]
        )
        == 0
    )
    assert (
        main(
            base
            + [
                "terrasig",
                "draw",
                "RED1",
                "--member",
                "M1",
                "--ml",
                "300",
                "--on",
                "2026-03-07",
            ]
        )
        == 0
    )
    for argv in (
        ["terrasig", "show", "RED1"],
        ["terrasig", "siphons", "RED1"],
        ["terrasig", "tests", "RED1"],
        ["terrasig", "list"],
        ["terrasig", "attention", "--on", "2026-03-10"],
        ["terrasig", "report"],
        ["terrasig", "summary", "--on", "2026-03-10"],
    ):
        assert main(["--db", db] + argv) == 0
