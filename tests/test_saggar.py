"""Saggar: wall and cone rules, firing honesty and service gate."""

from __future__ import annotations

import pytest
from helpers import ACTOR, make_store, seed_member

from kilnly import saggar
from kilnly.cli import main
from kilnly.errors import ConflictError, NotFoundError, TransitionError, ValidationError
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store, "M1", name="Maya")
    saggar.add_saggar(
        store,
        ACTOR,
        code="SAG1",
        name="Salt firing saggar",
        diameter_cm=40,
        height_cm=30,
        wall_mm=12,
        clay_type="stoneware",
        max_cone=10,
        service_interval_firings=3,
        acquired_on="2026-01-10",
    )
    return store


def fire(store: Store, ref: str = "SAG1", **overrides) -> dict:  # type: ignore[no-untyped-def]
    fields = {
        "member_ref": "M1",
        "cone": 9,
        "atmosphere": "oxidation",
        "outcome": "sound",
        "pieces_protected": 6,
        "on": "2026-03-01",
    }
    fields.update(overrides)
    return saggar.record_firing(store, ACTOR, ref, **fields)


def test_saggar_registration() -> None:
    store = seeded()
    row = saggar.get_saggar(store, "SAG1")
    assert row["status"] == "active"
    assert row["service_due"] is False
    assert row["firings"] == 0
    assert row["success_pct"] is None
    with pytest.raises(ValidationError, match="wall"):
        saggar.add_saggar(
            store,
            ACTOR,
            code="THIN",
            name="Thin",
            diameter_cm=60,
            height_cm=30,
            wall_mm=5,
            clay_type="stoneware",
            max_cone=10,
        )
    with pytest.raises(ValidationError, match="slump"):
        saggar.add_saggar(
            store,
            ACTOR,
            code="FINE",
            name="Fine",
            diameter_cm=30,
            height_cm=20,
            wall_mm=10,
            clay_type="porcelain",
            max_cone=12,
        )
    with pytest.raises(ValidationError, match="unstable"):
        saggar.add_saggar(
            store,
            ACTOR,
            code="TALL",
            name="Tall",
            diameter_cm=20,
            height_cm=40,
            wall_mm=10,
            clay_type="stoneware",
            max_cone=10,
        )
    with pytest.raises(ValidationError, match="refractory"):
        saggar.add_saggar(
            store,
            ACTOR,
            code="HOT",
            name="Hot",
            diameter_cm=30,
            height_cm=20,
            wall_mm=10,
            clay_type="stoneware",
            max_cone=13,
        )
    hot = saggar.add_saggar(
        store,
        ACTOR,
        code="HOT",
        name="Hot",
        diameter_cm=30,
        height_cm=20,
        wall_mm=10,
        clay_type="refractory",
        max_cone=14,
    )
    assert hot["max_cone"] == 14
    with pytest.raises(ConflictError, match="already exists"):
        saggar.add_saggar(
            store,
            ACTOR,
            code="SAG1",
            name="Again",
            diameter_cm=30,
            height_cm=20,
            wall_mm=10,
            clay_type="stoneware",
            max_cone=10,
        )
    with pytest.raises(NotFoundError):
        saggar.get_saggar(store, "NOPE")


def test_expected_size() -> None:
    expected = saggar.expected_size(
        piece_diameter_cm=20, piece_height_cm=15, clearance_cm=3
    )
    assert expected["minimum_diameter_cm"] == 26
    assert expected["minimum_height_cm"] == 18
    assert expected["recommended_wall_mm"] == 8
    assert expected["volume_litres"] == 9.6
    large = saggar.expected_size(
        piece_diameter_cm=50, piece_height_cm=40, clearance_cm=5
    )
    assert large["minimum_diameter_cm"] == 60
    assert large["minimum_height_cm"] == 45
    assert large["recommended_wall_mm"] == 8
    assert large["volume_litres"] == 127.2
    widest = saggar.expected_size(
        piece_diameter_cm=70, piece_height_cm=50, clearance_cm=5
    )
    assert widest["minimum_diameter_cm"] == 80
    assert widest["recommended_wall_mm"] == 10
    assert widest["volume_litres"] == 276.5


def test_firing_rules() -> None:
    store = seeded()
    row = fire(store)
    assert row["outcome"] == "sound"
    assert row["saggar_code"] == "SAG1"
    box = saggar.get_saggar(store, "SAG1")
    assert box["firings_since_service"] == 1
    assert box["last_fired_on"] == "2026-03-01"
    assert box["pieces_protected"] == 6
    with pytest.raises(ValidationError, match="exceeds"):
        fire(store, cone=11)
    with pytest.raises(ValidationError, match="vapour"):
        fire(store, cone=10, atmosphere="salt")
    with pytest.raises(ValidationError, match="vapour"):
        fire(store, cone=10, atmosphere="soda")
    with pytest.raises(ValidationError, match="note describing"):
        fire(store, outcome="cracked")
    with pytest.raises(ValidationError, match="cannot protect"):
        fire(store, pieces_protected=40)
    salt = fire(
        store,
        cone=10,
        atmosphere="salt",
        outcome="cracked",
        note="hairline crack down the south wall",
    )
    assert salt["outcome"] == "cracked"
    box = saggar.get_saggar(store, "SAG1")
    assert box["status"] == "maintenance"
    assert box["success_pct"] == 50
    with pytest.raises(TransitionError, match="maintenance"):
        fire(store)
    assert len(saggar.list_firings(store, "SAG1")) == 2
    assert len(saggar.list_firings(store, "SAG1", outcome="sound")) == 1
    assert saggar.list_firings(store, "SAG1", outcome="failed") == []


def test_service_gate_and_status() -> None:
    store = seeded()
    with pytest.raises(ValidationError, match="pointless"):
        saggar.service_saggar(
            store,
            ACTOR,
            "SAG1",
            on="2026-03-01",
            kind="kiln_wash",
            material_kg_tenths=10,
        )
    fire(store)
    with pytest.raises(ValidationError, match="no material"):
        saggar.service_saggar(
            store,
            ACTOR,
            "SAG1",
            on="2026-03-02",
            kind="kiln_wash",
            material_kg_tenths=0,
        )
    with pytest.raises(ValidationError, match="takes material off"):
        saggar.service_saggar(
            store,
            ACTOR,
            "SAG1",
            on="2026-03-02",
            kind="grind",
            material_kg_tenths=5,
        )
    ground = saggar.service_saggar(
        store,
        ACTOR,
        "SAG1",
        on="2026-03-02",
        kind="grind",
        material_kg_tenths=0,
    )
    assert ground["firings_since_service"] == 1
    fire(store)
    fire(store)
    assert saggar.get_saggar(store, "SAG1")["service_due"] is True
    with pytest.raises(TransitionError, match="interval"):
        fire(store)
    with pytest.raises(ValidationError, match="cannot go onto"):
        saggar.service_saggar(
            store,
            ACTOR,
            "SAG1",
            on="2026-03-05",
            kind="patch",
            material_kg_tenths=200,
        )
    washed = saggar.service_saggar(
        store,
        ACTOR,
        "SAG1",
        on="2026-03-05",
        kind="kiln_wash",
        material_kg_tenths=15,
    )
    assert washed["firings_since_service"] == 0
    assert washed["last_serviced_on"] == "2026-03-05"
    assert washed["repairs"] == 2
    assert washed["material_used_kg_tenths"] == 15
    fire(store, outcome="cracked", note="rim crack")
    assert saggar.get_saggar(store, "SAG1")["status"] == "maintenance"
    washed = saggar.service_saggar(
        store,
        ACTOR,
        "SAG1",
        on="2026-03-06",
        kind="kiln_wash",
        material_kg_tenths=10,
    )
    assert washed["status"] == "maintenance"
    patched = saggar.service_saggar(
        store,
        ACTOR,
        "SAG1",
        on="2026-03-06",
        kind="patch",
        material_kg_tenths=8,
    )
    assert patched["status"] == "active"
    fire(store, outcome="failed", note="wall collapsed onto the ware")
    assert saggar.get_saggar(store, "SAG1")["status"] == "retired"
    with pytest.raises(TransitionError, match="retired"):
        saggar.service_saggar(
            store,
            ACTOR,
            "SAG1",
            on="2026-03-07",
            kind="patch",
            material_kg_tenths=8,
        )
    with pytest.raises(TransitionError, match="retirement"):
        saggar.set_saggar_status(store, ACTOR, "SAG1", status="active")


def test_attention_report_summary() -> None:
    store = seeded()
    saggar.add_saggar(
        store,
        ACTOR,
        code="SAG2",
        name="Wood firing saggar",
        diameter_cm=40,
        height_cm=30,
        wall_mm=12,
        clay_type="stoneware",
        max_cone=10,
        service_interval_firings=10,
        acquired_on="2026-01-10",
    )
    saggar.add_saggar(
        store,
        ACTOR,
        code="SAG3",
        name="Shelf saggar",
        diameter_cm=30,
        height_cm=20,
        wall_mm=10,
        clay_type="refractory",
        max_cone=13,
        acquired_on="2025-01-01",
    )
    for _ in range(3):
        fire(store)
    fire(store, "SAG2")
    fire(store, "SAG2", outcome="cracked", note="base crack")
    saggar.service_saggar(
        store, ACTOR, "SAG2", on="2026-03-02", kind="patch", material_kg_tenths=8
    )
    fire(store, "SAG2", outcome="warped", note="rim oval by a centimetre")
    saggar.service_saggar(
        store, ACTOR, "SAG2", on="2026-03-03", kind="grind", material_kg_tenths=0
    )
    fire(store, "SAG2")
    fire(store, "SAG2", outcome="cracked", note="wall crack again")
    attention = saggar.saggars_attention(store, on="2026-03-10")
    by_code = {row["code"]: row["reasons"] for row in attention}
    assert "service_due" in by_code["SAG1"]
    assert "poor_firing_record" in by_code["SAG2"]
    assert "in_maintenance" in by_code["SAG2"]
    assert "never_fired" in by_code["SAG3"]
    assert "not_fired_over_180_days" in by_code["SAG3"]
    report = saggar.saggars_report(store)
    assert report["warnings"]
    assert {row["outcome"] for row in report["outcomes"]} == {
        "sound",
        "cracked",
        "warped",
    }
    summary = saggar.saggars_summary(store, on="2026-03-10")
    assert summary["saggars"] == 3
    assert summary["firings"] == 8
    assert summary["sound_firings"] == 5
    assert summary["pieces_protected"] == 48
    assert set(summary["attention"]) == {"SAG1", "SAG2", "SAG3"}
    assert [
        row["code"] for row in saggar.list_saggars(store, clay_type="refractory")
    ] == ["SAG3"]
    assert saggar.list_saggars(store, status="retired") == []


def test_saggar_cli(tmp_path, capsys) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "kilnly.db")
    base = ["--db", db, "--actor", "tester"]
    assert main(base + ["init"]) == 0
    assert main(base + ["member", "add", "M1", "--name", "Maya"]) == 0
    assert (
        main(
            base
            + [
                "saggar",
                "add-saggar",
                "SAG1",
                "--name",
                "Salt firing saggar",
                "--diameter-cm",
                "40",
                "--height-cm",
                "30",
                "--wall-mm",
                "12",
                "--clay-type",
                "stoneware",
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
                "saggar",
                "fire",
                "SAG1",
                "--member",
                "M1",
                "--cone",
                "9",
                "--atmosphere",
                "salt",
                "--outcome",
                "sound",
                "--pieces-protected",
                "6",
                "--on",
                "2026-03-01",
            ]
        )
        == 0
    )
    for argv in (
        ["saggar", "show", "SAG1"],
        [
            "saggar",
            "expected",
            "--piece-diameter-cm",
            "20",
            "--piece-height-cm",
            "15",
            "--clearance-cm",
            "3",
        ],
        ["saggar", "firings", "SAG1"],
        ["saggar", "list"],
        ["saggar", "attention", "--on", "2026-03-10"],
        ["saggar", "report"],
        ["saggar", "summary", "--on", "2026-03-10"],
        [
            "saggar",
            "service",
            "SAG1",
            "--on",
            "2026-03-11",
            "--kind",
            "kiln_wash",
            "--material-kg-tenths",
            "15",
        ],
        ["saggar", "status", "SAG1", "--status", "maintenance"],
    ):
        assert main(base + argv) == 0, argv
    out = capsys.readouterr().out
    assert "SAG1" in out
    assert "expected" in out
