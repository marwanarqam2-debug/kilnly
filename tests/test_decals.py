"""Overglaze decals: stock, firing band and food safety."""

from __future__ import annotations

import pytest
from helpers import (
    ACTOR,
    make_store,
    seed_clay,
    seed_glaze,
    seed_member,
    seed_piece,
)

from kilnly import decals, pieces
from kilnly.cli import main
from kilnly.errors import ConflictError, NotFoundError, TransitionError, ValidationError
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store, "M1", name="Maya")
    seed_clay(store)
    seed_glaze(store)
    seed_piece(store, "P1")
    seed_piece(store, "V1", form="vase", food_ware=False)
    for code in ("P1", "V1"):
        pieces.advance(store, ACTOR, code, "dry", on="2026-03-02")
        pieces.advance(store, ACTOR, code, "bisque", on="2026-03-20")
        pieces.advance(
            store, ACTOR, code, "glaze", on="2026-03-21", glaze_ref="TENMOKU"
        )
        pieces.advance(store, ACTOR, code, "glaze-fire", on="2026-03-25")
    return store


def add(store: Store, code: str = "D1", **kw: object) -> dict:
    fields: dict[str, object] = {
        "name": "Blue floral",
        "motifs_per_sheet": 12,
        "sheets_on_hand": 2,
        "food_safe": True,
    }
    fields.update(kw)
    return decals.add_decal(store, ACTOR, code=code, **fields)  # type: ignore[arg-type]


def test_register_and_stock() -> None:
    store = seeded()
    decal = add(store)
    assert decal["motifs_remaining"] == 24
    with pytest.raises(ValidationError, match="below the minimum"):
        add(store, "D2", fire_min_c=900, fire_max_c=800)
    with pytest.raises(ConflictError, match="already exists"):
        add(store)
    with pytest.raises(NotFoundError):
        decals.get_decal(store, "NOPE")
    restocked = decals.restock(store, ACTOR, "D1", sheets=1)
    assert restocked["motifs_remaining"] == 36
    assert [d["code"] for d in decals.list_decals(store, food_safe_only=True)] == ["D1"]


def test_application_rules() -> None:
    store = seeded()
    add(store)
    add(store, "RED", name="Cadmium red", food_safe=False, sheets_on_hand=1)
    row = decals.apply_decal(
        store,
        ACTOR,
        "D1",
        piece_ref="P1",
        motifs_used=3,
        fired_c=800,
        on="2026-03-27",
    )
    assert row["motifs_remaining"] == 21
    with pytest.raises(ValidationError, match="not food-safe"):
        decals.apply_decal(
            store, ACTOR, "RED", piece_ref="P1", fired_c=800, on="2026-03-27"
        )
    ok = decals.apply_decal(
        store, ACTOR, "RED", piece_ref="V1", fired_c=800, on="2026-03-27"
    )
    assert ok["piece_code"] == "V1"
    with pytest.raises(ValidationError, match="fires between"):
        decals.apply_decal(
            store, ACTOR, "D1", piece_ref="P1", fired_c=950, on="2026-03-28"
        )
    with pytest.raises(ValidationError, match="motifs left"):
        decals.apply_decal(
            store,
            ACTOR,
            "D1",
            piece_ref="P1",
            motifs_used=99,
            fired_c=800,
            on="2026-03-28",
        )
    seed_piece(store, "WET")
    with pytest.raises(ValidationError, match="glaze-fired or finished"):
        decals.apply_decal(
            store, ACTOR, "D1", piece_ref="WET", fired_c=800, on="2026-03-28"
        )
    assert len(decals.list_applications(store, "D1")) == 1
    assert len(decals.piece_decals(store, "P1")) == 1


def test_discontinue_attention_report() -> None:
    store = seeded()
    add(store, sheets_on_hand=1)
    add(store, "D2", name="Unused", sheets_on_hand=5)
    for outcome in ("faded", "blistered", "peeled"):
        decals.apply_decal(
            store,
            ACTOR,
            "D1",
            piece_ref="P1",
            fired_c=800,
            outcome=outcome,
            on="2026-03-27",
        )
    report = decals.decal_report(store)
    design = [d for d in report["designs"] if d["decal_code"] == "D1"][0]
    assert design["success_pct"] == 0
    assert report["warnings"]
    attention = {d["code"]: d["reasons"] for d in decals.decal_attention(store)}
    assert "low_stock" in attention["D1"]
    assert "never_used" in attention["D2"]
    decals.discontinue(store, ACTOR, "D2")
    with pytest.raises(TransitionError, match="already discontinued"):
        decals.discontinue(store, ACTOR, "D2")
    with pytest.raises(TransitionError, match="cannot be restocked"):
        decals.restock(store, ACTOR, "D2", sheets=1)
    summary = decals.decal_summary(store)
    assert summary["designs"] == 2
    assert summary["food_safe"] == 2


def test_cli_round_trip(tmp_path, capsys) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "kilnly.db")
    base = ["--db", db, "--actor", ACTOR]
    assert (
        main(base + ["member", "add", "M1", "--name", "Maya", "--joined", "2026-01-05"])
        == 0
    )
    assert (
        main(
            base
            + [
                "decal",
                "add",
                "D1",
                "--name",
                "Blue floral",
                "--motifs-per-sheet",
                "12",
                "--sheets",
                "2",
                "--food-safe",
            ]
        )
        == 0
    )
    assert main(base + ["decal", "list"]) == 0
    assert main(base + ["decal", "show", "D1"]) == 0
    assert main(base + ["decal", "history", "D1"]) == 0
    assert main(base + ["decal", "attention"]) == 0
    assert main(base + ["decal", "report"]) == 0
    assert main(base + ["decal", "summary"]) == 0
    assert "D1" in capsys.readouterr().out
    assert main(base + ["--json", "decal", "show", "D1"]) == 0
