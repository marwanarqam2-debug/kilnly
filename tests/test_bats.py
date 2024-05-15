"""Ware bats: flatness verdicts, assignments and attention."""

from __future__ import annotations

import pytest
from helpers import ACTOR, make_store, seed_clay, seed_member, seed_piece

from kilnly import bats
from kilnly.cli import main
from kilnly.errors import ConflictError, NotFoundError, TransitionError, ValidationError
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store, "M1", name="Maya")
    seed_clay(store)
    seed_piece(store, "P1")
    return store


def add(store: Store, code: str = "B1", **kw: object) -> dict:
    fields: dict[str, object] = {
        "material": "plaster",
        "diameter_mm": 300,
        "acquired_on": "2026-01-10",
    }
    fields.update(kw)
    return bats.add_bat(store, ACTOR, code=code, **fields)  # type: ignore[arg-type]


def test_register_rules() -> None:
    store = seeded()
    bat = add(store)
    assert bat["status"] == "active"
    assert bat["current_piece_code"] is None
    with pytest.raises(ValidationError, match="material"):
        add(store, "B2", material="marble")
    with pytest.raises(ValidationError, match="pin spacing"):
        add(store, "B3", pin_spacing_mm=200)
    with pytest.raises(ValidationError, match="canvas board has no pin"):
        add(store, "B4", material="canvas_board")
    with pytest.raises(ValidationError, match="narrower"):
        add(store, "B5", diameter_mm=200, pin_spacing_mm=254)
    canvas = add(store, "B6", material="canvas_board", pin_spacing_mm=0)
    assert canvas["pin_spacing_mm"] == 0
    with pytest.raises(ConflictError, match="already exists"):
        add(store)
    with pytest.raises(NotFoundError):
        bats.get_bat(store, "NOPE")
    assert [b["code"] for b in bats.list_bats(store, material="plaster")] == ["B1"]


def test_inspection_verdicts() -> None:
    store = seeded()
    add(store)
    ok = bats.inspect_bat(store, ACTOR, "B1", deviation_tenths=6, on="2026-01-12")
    assert ok["verdict"] == "pass"
    watch = bats.inspect_bat(store, ACTOR, "B1", deviation_tenths=20, on="2026-02-12")
    assert watch["verdict"] == "watch"
    assert bats.get_bat(store, "B1")["status"] == "active"
    warped = bats.inspect_bat(store, ACTOR, "B1", deviation_tenths=40, on="2026-03-12")
    assert warped["verdict"] == "warped"
    assert bats.get_bat(store, "B1")["status"] == "warped"
    with pytest.raises(TransitionError, match="takes no new work"):
        bats.assign_bat(store, ACTOR, "B1", piece_ref="P1", on="2026-03-13")
    fixed = bats.inspect_bat(store, ACTOR, "B1", deviation_tenths=4, on="2026-03-20")
    assert fixed["bat_status"] == "active"
    with pytest.raises(ValidationError, match="date order"):
        bats.inspect_bat(store, ACTOR, "B1", deviation_tenths=4, on="2026-03-01")
    cracked = bats.inspect_bat(
        store, ACTOR, "B1", deviation_tenths=4, cracked=True, on="2026-04-01"
    )
    assert cracked["verdict"] == "damaged"
    assert len(bats.list_inspections(store, "B1")) == 5


def test_assignment_rules_and_release() -> None:
    store = seeded()
    add(store)
    add(store, "B2", diameter_mm=100, pin_spacing_mm=0)
    with pytest.raises(ValidationError, match="margin"):
        bats.assign_bat(store, ACTOR, "B2", piece_ref="P1", on="2026-03-01")
    row = bats.assign_bat(store, ACTOR, "B1", piece_ref="P1", on="2026-03-01")
    assert row["piece_code"] == "P1"
    add(store, "B3")
    with pytest.raises(ValidationError, match="already sits on bat B1"):
        bats.assign_bat(store, ACTOR, "B3", piece_ref="P1", on="2026-03-02")
    seed_piece(store, "P2")
    with pytest.raises(ValidationError, match="already carries P1"):
        bats.assign_bat(store, ACTOR, "B1", piece_ref="P2", on="2026-03-02")
    with pytest.raises(ValidationError, match="still carries"):
        bats.retire_bat(store, ACTOR, "B1", on="2026-03-03")
    released = bats.release_bat(store, ACTOR, "B1", on="2026-03-08")
    assert released["held_days"] == 7
    with pytest.raises(TransitionError, match="carries nothing"):
        bats.release_bat(store, ACTOR, "B1", on="2026-03-09")
    retired = bats.retire_bat(store, ACTOR, "B1", on="2026-03-10")
    assert retired["status"] == "retired"
    with pytest.raises(TransitionError, match="already retired"):
        bats.retire_bat(store, ACTOR, "B1", on="2026-03-11")


def test_canvas_and_piece_status_rules() -> None:
    store = seeded()
    add(store, "C1", material="canvas_board", pin_spacing_mm=0, diameter_mm=400)
    with pytest.raises(ValidationError, match="flat work"):
        bats.assign_bat(store, ACTOR, "C1", piece_ref="P1", on="2026-03-01")
    seed_piece(store, "PL1", form="plate", diameter_mm=240)
    row = bats.assign_bat(store, ACTOR, "C1", piece_ref="PL1", on="2026-03-01")
    assert row["piece_form"] == "plate"


def test_attention_report_summary() -> None:
    store = seeded()
    add(store)
    add(store, "B2", material="wood")
    bats.inspect_bat(store, ACTOR, "B2", deviation_tenths=90, on="2026-01-12")
    bats.assign_bat(store, ACTOR, "B1", piece_ref="P1", on="2026-03-01")
    attention = bats.bat_attention(store, on="2026-03-20")
    by_code = {b["code"]: b["reasons"] for b in attention}
    assert "never_inspected" in by_code["B1"]
    assert "held_too_long" in by_code["B1"]
    assert "warped" in by_code["B2"]
    report = bats.material_report(store)
    wood = [m for m in report["materials"] if m["material"] == "wood"][0]
    assert wood["mean_deviation_tenths"] == 90
    assert report["warnings"]
    summary = bats.bat_summary(store, on="2026-03-20")
    assert summary["carrying"] == ["B1:P1"]
    assert summary["free"] == []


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
                "bat",
                "add",
                "B1",
                "--material",
                "plaster",
                "--diameter-mm",
                "300",
                "--acquired-on",
                "2026-01-10",
            ]
        )
        == 0
    )
    assert (
        main(
            base
            + ["bat", "inspect", "B1", "--deviation-tenths", "6", "--on", "2026-01-12"]
        )
        == 0
    )
    assert main(base + ["bat", "list"]) == 0
    assert main(base + ["bat", "show", "B1"]) == 0
    assert main(base + ["bat", "history", "B1"]) == 0
    assert main(base + ["bat", "attention", "--on", "2026-06-01"]) == 0
    assert main(base + ["bat", "report"]) == 0
    assert main(base + ["bat", "summary", "--on", "2026-06-01"]) == 0
    out = capsys.readouterr().out
    assert "B1" in out
    assert main(base + ["--json", "bat", "show", "B1"]) == 0
