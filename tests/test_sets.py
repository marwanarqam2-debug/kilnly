"""Ware set tests: composition, matching, whole-set sale allocation."""

from __future__ import annotations

import pytest
from helpers import (
    ACTOR,
    make_store,
    seed_clay,
    seed_glaze,
    seed_glazed_piece,
    seed_member,
)

from kilnly import grading, pieces, sales, ware_sets
from kilnly.cli import main
from kilnly.errors import (
    CompatibilityError,
    ConflictError,
    NotFoundError,
    TransitionError,
    ValidationError,
)
from kilnly.store import Store


def finished(
    store: Store,
    code: str,
    *,
    form: str = "plate",
    price_cents: int = 6000,
    member_ref: str = "M1",
    clay_ref: str = "STONE6",
) -> dict:
    seed_glazed_piece(
        store, code=code, form=form, member_ref=member_ref, clay_ref=clay_ref
    )
    pieces.advance(store, ACTOR, code, "glaze-fire", on="2026-03-15")
    return pieces.advance(
        store, ACTOR, code, "finish", on="2026-03-16", price_cents=price_cents
    )


def seeded() -> Store:
    store = make_store()
    seed_member(store)
    seed_member(store, code="M2", name="Omar Clay")
    seed_clay(store)
    seed_clay(store, code="PORC", name="Porcelain", cone_min="5", cone_max="6")
    seed_glaze(store)
    sales.add_venue(store, ACTOR, code="GAL", name="Gallery", commission=40.0)
    return store


def dinner_set(store: Store, code: str = "DINNER") -> dict:
    return ware_sets.create_set(
        store,
        ACTOR,
        code=code,
        name="Dinner service for two",
        member_ref="M1",
        targets=["plate:2", "bowl:2"],
        bundle_discount=10.0,
        on="2026-03-17",
    )


def complete_set(store: Store) -> dict:
    dinner_set(store)
    finished(store, "PL1", price_cents=6000)
    finished(store, "PL2", price_cents=6000)
    finished(store, "BW1", form="bowl", price_cents=4000)
    finished(store, "BW2", form="bowl", price_cents=4000)
    for code in ("PL1", "PL2", "BW1", "BW2"):
        ware_sets.add_piece(store, ACTOR, "DINNER", piece_ref=code, on="2026-03-18")
    return ware_sets.get_set(store, "DINNER")


def test_composition_and_completion() -> None:
    store = seeded()
    row = dinner_set(store)
    assert row["status"] == "building"
    assert row["target_count"] == 4
    assert not row["complete"]
    finished(store, "PL1")
    row = ware_sets.add_piece(store, ACTOR, "DINNER", piece_ref="PL1")
    assert row["piece_count"] == 1
    assert row["composition"][0] == {
        "form": "plate",
        "target": 2,
        "have": 1,
        "missing": 1,
    }
    # A mug is not in the composition; a third plate is one too many.
    finished(store, "MG1", form="mug")
    with pytest.raises(CompatibilityError, match="no mug"):
        ware_sets.add_piece(store, ACTOR, "DINNER", piece_ref="MG1")
    finished(store, "PL2")
    finished(store, "PL3")
    ware_sets.add_piece(store, ACTOR, "DINNER", piece_ref="PL2")
    with pytest.raises(ConflictError, match="already has its 2"):
        ware_sets.add_piece(store, ACTOR, "DINNER", piece_ref="PL3")
    with pytest.raises(TransitionError, match="still missing 2 bowl"):
        ware_sets.sell_set(store, ACTOR, "DINNER", buyer="Collector")
    finished(store, "BW1", form="bowl", price_cents=4000)
    finished(store, "BW2", form="bowl", price_cents=4000)
    ware_sets.add_piece(store, ACTOR, "DINNER", piece_ref="BW1")
    row = ware_sets.add_piece(store, ACTOR, "DINNER", piece_ref="BW2")
    assert row["status"] == "complete"
    assert row["complete"]
    # 2x6000 + 2x4000 = 20000, less 10% bundle = 18000.
    assert row["pieces_value_cents"] == 20000
    assert row["set_price_cents"] == 18000


def test_matching_rules() -> None:
    store = seeded()
    dinner_set(store)
    finished(store, "PL1")
    ware_sets.add_piece(store, ACTOR, "DINNER", piece_ref="PL1")
    # Another maker's plate does not join.
    finished(store, "PL2", member_ref="M2")
    with pytest.raises(CompatibilityError, match="belongs to M2"):
        ware_sets.add_piece(store, ACTOR, "DINNER", piece_ref="PL2")
    # A different clay does not match.
    finished(store, "PL3", clay_ref="PORC")
    with pytest.raises(CompatibilityError, match="matched sets match"):
        ware_sets.add_piece(store, ACTOR, "DINNER", piece_ref="PL3")
    # A graded reject cannot hide in a set.
    finished(store, "BW1", form="bowl")
    grading.inspect_piece(
        store,
        ACTOR,
        code="Q1",
        piece_ref="BW1",
        flaws=[{"kind": "s_crack", "severity": "major", "location": "base"}],
    )
    with pytest.raises(CompatibilityError, match="graded reject"):
        ware_sets.add_piece(store, ACTOR, "DINNER", piece_ref="BW1")
    # A piece in one live set cannot join another.
    ware_sets.create_set(
        store, ACTOR, code="OTHER", name="Other", member_ref="M1", targets=["plate:2"]
    )
    with pytest.raises(ConflictError, match="already in live set DINNER"):
        ware_sets.add_piece(store, ACTOR, "OTHER", piece_ref="PL1")
    # Mixed sets accept the porcelain plate.
    ware_sets.create_set(
        store,
        ACTOR,
        code="MIXED",
        name="Mixed",
        member_ref="M1",
        targets=["plate:2"],
        allow_mixed=True,
    )
    finished(store, "PL4")
    ware_sets.add_piece(store, ACTOR, "MIXED", piece_ref="PL4")
    row = ware_sets.add_piece(store, ACTOR, "MIXED", piece_ref="PL3")
    assert row["status"] == "complete"


def test_live_set_piece_cannot_sell_alone() -> None:
    store = seeded()
    complete_set(store)
    with pytest.raises(ConflictError, match="in live set DINNER"):
        sales.record_sale(store, ACTOR, piece_ref="PL1", buyer="Walk-in")
    with pytest.raises(ConflictError, match="in live set DINNER"):
        sales.consign_piece(store, ACTOR, piece_ref="PL1", venue_ref="GAL")
    # Breaking up frees the pieces, with a note.
    with pytest.raises(ValidationError, match="needs a note"):
        ware_sets.break_up(store, ACTOR, "DINNER", note="")
    row = ware_sets.break_up(
        store, ACTOR, "DINNER", note="buyer only wanted plates", on="2026-03-20"
    )
    assert row["status"] == "broken_up"
    assert row["piece_count"] == 0
    sale = sales.record_sale(
        store, ACTOR, piece_ref="PL1", buyer="Walk-in", on="2026-03-21"
    )
    assert sale["list_cents"] == 6000
    with pytest.raises(TransitionError, match="only a live set"):
        ware_sets.break_up(store, ACTOR, "DINNER", note="again")


def test_sell_set_allocates_exactly() -> None:
    store = seeded()
    complete_set(store)
    sold = ware_sets.sell_set(
        store, ACTOR, "DINNER", buyer="Collector", on="2026-03-25"
    )
    assert sold["status"] == "sold"
    assert sold["sold_price_cents"] == 18000
    assert len(sold["sale_ids"]) == 4
    allocated = {
        item["piece_code"]: item["allocated_price_cents"] for item in sold["items"]
    }
    # 10% bundle off each: plates 5400, bowls 3600.
    assert allocated == {"PL1": 5400, "PL2": 5400, "BW1": 3600, "BW2": 3600}
    assert sum(allocated.values()) == 18000
    for code in ("PL1", "PL2", "BW1", "BW2"):
        assert pieces.get_piece(store, code)["status"] == "sold"
    summary = sales.sales_summary(store)
    assert summary["paid_cents"] == 18000
    with pytest.raises(TransitionError, match="only a complete set"):
        ware_sets.sell_set(store, ACTOR, "DINNER", buyer="Again")
    sets = ware_sets.sets_summary(store)
    assert sets["sold_value_cents"] == 18000
    assert sets["by_status"] == {"sold": 1}


def test_remove_and_replace() -> None:
    store = seeded()
    complete_set(store)
    finished(store, "PL9")
    # Wrong form cannot replace a plate.
    finished(store, "BW9", form="bowl")
    with pytest.raises(CompatibilityError, match="needs a plate"):
        ware_sets.replace_piece(
            store, ACTOR, "DINNER", piece_ref="PL1", replacement_ref="BW9"
        )
    row = ware_sets.replace_piece(
        store,
        ACTOR,
        "DINNER",
        piece_ref="PL1",
        replacement_ref="PL9",
        note="PL1 chipped",
        on="2026-03-19",
    )
    assert row["status"] == "complete"
    codes = {i["piece_code"] for i in row["items"] if i["status"] == "in_set"}
    assert codes == {"PL9", "PL2", "BW1", "BW2"}
    row = ware_sets.remove_piece(
        store, ACTOR, "DINNER", piece_ref="BW1", note="glaze fault", on="2026-03-20"
    )
    assert row["status"] == "building"
    with pytest.raises(NotFoundError, match="not in set"):
        ware_sets.remove_piece(store, ACTOR, "DINNER", piece_ref="BW1")
    summary = ware_sets.sets_summary(store)
    assert summary["incomplete"][0]["code"] == "DINNER"
    assert summary["pieces_in_sets"] == 3


def test_create_guards() -> None:
    store = seeded()
    with pytest.raises(ValidationError, match="at least one target"):
        ware_sets.create_set(
            store, ACTOR, code="X1", name="X", member_ref="M1", targets=[]
        )
    with pytest.raises(ValidationError, match="just a piece"):
        ware_sets.create_set(
            store, ACTOR, code="X1", name="X", member_ref="M1", targets=["plate:1"]
        )
    with pytest.raises(ValidationError, match="duplicate target"):
        ware_sets.create_set(
            store,
            ACTOR,
            code="X1",
            name="X",
            member_ref="M1",
            targets=["plate:2", "plate:3"],
        )
    with pytest.raises(ValidationError, match="bundle discount"):
        ware_sets.create_set(
            store,
            ACTOR,
            code="X1",
            name="X",
            member_ref="M1",
            targets=["plate:2"],
            bundle_discount=40.0,
        )
    with pytest.raises(ValidationError, match="form:quantity"):
        ware_sets.parse_target("plate")
    dinner_set(store)
    with pytest.raises(ConflictError, match="already exists"):
        dinner_set(store)
    with pytest.raises(NotFoundError, match="not found"):
        ware_sets.get_set(store, "NOPE")


def test_set_cli(tmp_path, capsys) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "kilnly.db")
    with Store(db) as store:
        seed_member(store)
        seed_clay(store)
        seed_glaze(store)
        finished(store, "PL1")
        finished(store, "PL2")
    base = ["--db", db, "--actor", "tester"]
    assert (
        main(
            base
            + [
                "set",
                "add",
                "PAIR",
                "--name",
                "Plate pair",
                "--member",
                "M1",
                "--target",
                "plate:2",
                "--bundle-discount",
                "10",
            ]
        )
        == 0
    )
    assert "0/2 plate" in capsys.readouterr().out
    assert main(base + ["set", "add-piece", "PAIR", "--piece", "PL1"]) == 0
    assert main(base + ["set", "add-piece", "PAIR", "--piece", "PL2"]) == 0
    assert "complete" in capsys.readouterr().out
    assert main(base + ["set", "show", "PAIR"]) == 0
    assert main(base + ["set", "list", "--status", "complete"]) == 0
    capsys.readouterr()
    assert main(base + ["set", "sell", "PAIR", "--buyer", "Collector"]) == 0
    out = capsys.readouterr().out
    assert "sold to Collector" in out
    assert main(base + ["--json", "set", "summary"]) == 0
    assert '"sold_value_cents": 10800' in capsys.readouterr().out
