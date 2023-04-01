"""Casting tests: mold wear/rest, slip gravity bands, timing, defects."""

from __future__ import annotations

import pytest
from helpers import ACTOR, make_store, seed_clay, seed_member, seed_piece

from kilnly import casting, pieces
from kilnly.cli import main
from kilnly.errors import (
    CompatibilityError,
    ConflictError,
    TransitionError,
    ValidationError,
)
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store)
    seed_clay(store)
    casting.add_mold(
        store,
        ACTOR,
        code="MUGMOLD",
        form="mug",
        parts=2,
        max_pours_before_recondition=2,
        lifetime_pours=5,
        rest_hours=12,
    )
    casting.add_slip(
        store,
        ACTOR,
        code="SLIP1",
        clay_ref="STONE6",
        gravity="1.75",
        viscosity_seconds=28,
        deflocculant=0.3,
        volume_litres=10,
        mixed_on="2026-03-01",
    )
    return store


def pour_one(store: Store, code: str = "POUR1", at: str = "2026-03-02T09:00") -> dict:
    return casting.pour(
        store,
        ACTOR,
        code=code,
        mold_ref="MUGMOLD",
        slip_ref="SLIP1",
        member_ref="M1",
        dwell_minutes=20,
        at=at,
    )


def demold_one(store: Store, code: str = "POUR1", **kwargs: object) -> dict:
    casting.drain(store, ACTOR, code, at="2026-03-02T09:25")
    return casting.demold(store, ACTOR, code, at="2026-03-02T11:00", **kwargs)


def test_mold_and_slip_creation() -> None:
    store = seeded()
    mold = casting.get_mold(store, "MUGMOLD")
    assert mold["status"] == "active"
    assert mold["lifetime_left"] == 5
    slip = casting.get_slip(store, "SLIP1")
    assert slip["gravity"] == "1.75"
    assert slip["volume_litres"] == 10.0
    with pytest.raises(ConflictError, match="already exists"):
        casting.add_mold(store, ACTOR, code="MUGMOLD")
    with pytest.raises(ValidationError, match="lifetime"):
        casting.add_mold(
            store,
            ACTOR,
            code="X1",
            max_pours_before_recondition=10,
            lifetime_pours=5,
        )
    with pytest.raises(ValidationError, match="two decimals"):
        casting.add_slip(store, ACTOR, code="X2", clay_ref="STONE6", gravity="1.755")
    assert casting.wall_tenths_mm(20) == 40
    assert casting.parse_gravity("1.72") == 172


def test_pour_rules_and_timing() -> None:
    store = seeded()
    row = pour_one(store)
    assert row["wall_mm"] == 4.0
    assert row["status"] == "poured"
    mold = casting.get_mold(store, "MUGMOLD")
    assert mold["status"] == "drying"
    assert mold["rest_until"] == "2026-03-02T21:00"
    assert casting.get_slip(store, "SLIP1")["volume_litres"] == 9.5
    # Mold still holds the cast.
    with pytest.raises(ConflictError, match="still holds"):
        pour_one(store, "POUR2", at="2026-03-02T10:00")
    # Drain before dwell elapses.
    with pytest.raises(TransitionError, match="dwells until"):
        casting.drain(store, ACTOR, "POUR1", at="2026-03-02T09:10")
    casting.drain(store, ACTOR, "POUR1", at="2026-03-02T09:25")
    # Demold before firming (2 parts = 60 minutes).
    with pytest.raises(TransitionError, match="firms until"):
        casting.demold(store, ACTOR, "POUR1", at="2026-03-02T10:00")
    result = casting.demold(
        store, ACTOR, "POUR1", at="2026-03-02T11:00", piece_code="CAST1"
    )
    assert result["piece_code"] == "CAST1"
    piece = pieces.get_piece(store, "CAST1")
    assert piece["status"] == "thrown"
    assert piece["form"] == "mug"
    assert piece["thickness_mm"] == 4
    assert piece["member_code"] == "M1"
    # Mold is resting: a same-evening pour is refused.
    with pytest.raises(TransitionError, match="still drying"):
        pour_one(store, "POUR2", at="2026-03-02T18:00")
    # Next morning it pours again.
    pour_one(store, "POUR2", at="2026-03-03T09:00")


def test_gravity_band_and_slip_state() -> None:
    store = seeded()
    casting.add_mold(store, ACTOR, code="PLATE1", form="plate", parts=1)
    # 1.75 is at the top of the plate band; heavier slip is refused.
    casting.add_slip(store, ACTOR, code="HEAVY", clay_ref="STONE6", gravity="1.80")
    with pytest.raises(CompatibilityError, match="outside the 1.65-1.75 band"):
        casting.pour(
            store,
            ACTOR,
            code="PX",
            mold_ref="PLATE1",
            slip_ref="HEAVY",
            member_ref="M1",
            at="2026-03-02T09:00",
        )
    casting.set_slip_status(
        store, ACTOR, "SLIP1", status="settled", note="stood over weekend"
    )
    with pytest.raises(TransitionError, match="settled"):
        pour_one(store)
    # Retesting brings it back, with the new gravity.
    slip = casting.test_slip(store, ACTOR, "SLIP1", gravity="1.73")
    assert slip["status"] == "active"
    assert slip["gravity"] == "1.73"
    with pytest.raises(ValidationError, match="measures"):
        casting.test_slip(store, ACTOR, "SLIP1")
    casting.set_slip_status(
        store, ACTOR, "SLIP1", status="contaminated", note="glaze dripped in"
    )
    with pytest.raises(TransitionError, match="contaminated"):
        casting.test_slip(store, ACTOR, "SLIP1", gravity="1.73")


def test_wear_recondition_and_lifetime() -> None:
    store = seeded()
    pour_one(store, "POUR1", at="2026-03-02T09:00")
    demold_one(store, "POUR1")
    pour_one(store, "POUR2", at="2026-03-03T09:00")
    casting.drain(store, ACTOR, "POUR2", at="2026-03-03T09:25")
    casting.demold(store, ACTOR, "POUR2", at="2026-03-03T11:00")
    mold = casting.get_mold(store, "MUGMOLD")
    assert mold["recondition_due"] is True
    assert [m["code"] for m in casting.wear_due(store)] == ["MUGMOLD"]
    with pytest.raises(TransitionError, match="reconditioning"):
        pour_one(store, "POUR3", at="2026-03-04T09:00")
    mold = casting.recondition_mold(
        store,
        ACTOR,
        "MUGMOLD",
        note="sanded and washed",
        at="2026-03-04T09:00",
    )
    assert mold["pours_since_recondition"] == 0
    assert mold["reconditions"] == 1
    assert mold["status"] == "drying"
    # Still resting after reconditioning.
    with pytest.raises(TransitionError, match="still drying"):
        pour_one(store, "POUR3", at="2026-03-04T12:00")
    pour_one(store, "POUR3", at="2026-03-05T09:00")


def test_damage_repair_retire() -> None:
    store = seeded()
    with pytest.raises(ValidationError, match="note"):
        casting.damage_mold(store, ACTOR, "MUGMOLD", note="")
    mold = casting.damage_mold(store, ACTOR, "MUGMOLD", note="chipped rim")
    assert mold["status"] == "damaged"
    with pytest.raises(TransitionError, match="cannot pour"):
        pour_one(store)
    mold = casting.repair_mold(
        store, ACTOR, "MUGMOLD", note="patched", at="2026-03-02T09:00"
    )
    assert mold["status"] == "drying"
    assert mold["rest_until"] == "2026-03-02T21:00"
    mold = casting.retire_mold(store, ACTOR, "MUGMOLD", note="worn out")
    assert mold["status"] == "retired"
    with pytest.raises(TransitionError, match="not possible"):
        casting.retire_mold(store, ACTOR, "MUGMOLD", note="again")


def test_lifetime_auto_retire() -> None:
    store = make_store()
    seed_member(store)
    seed_clay(store)
    casting.add_mold(
        store,
        ACTOR,
        code="SHORT",
        form="tile",
        parts=1,
        max_pours_before_recondition=10,
        lifetime_pours=10,
        rest_hours=0,
    )
    # Lifetime equals recondition interval; shrink via direct pours is
    # slow, so use a one-pour mold instead.
    casting.add_mold(
        store,
        ACTOR,
        code="ONE",
        form="tile",
        parts=1,
        max_pours_before_recondition=1,
        lifetime_pours=1,
        rest_hours=0,
    )
    casting.add_slip(store, ACTOR, code="S1", clay_ref="STONE6", gravity="1.70")
    casting.pour(
        store,
        ACTOR,
        code="ONLY",
        mold_ref="ONE",
        slip_ref="S1",
        member_ref="M1",
        at="2026-03-02T09:00",
    )
    mold = casting.get_mold(store, "ONE")
    assert mold["status"] == "retired"
    assert "lifetime" in mold["notes"]


def test_defects_and_rates() -> None:
    store = seeded()
    seed_piece(store, "LINK1")
    pour_one(store, "POUR1", at="2026-03-02T09:00")
    with pytest.raises(TransitionError, match="after demolding"):
        casting.record_defect(store, ACTOR, "POUR1", kind="pinholes")
    demold_one(store, "POUR1", link_piece_ref="LINK1")
    row = casting.record_defect(
        store, ACTOR, "POUR1", kind="pinholes", note="slip too thick"
    )
    assert len(row["defects"]) == 1
    with pytest.raises(ValidationError, match="major"):
        casting.record_defect(store, ACTOR, "POUR1", kind="warping", scrap_piece=True)
    row = casting.record_defect(
        store,
        ACTOR,
        "POUR1",
        kind="cracking",
        severity="major",
        scrap_piece=True,
        on="2026-03-03",
    )
    assert row["status"] == "scrapped"
    assert pieces.get_piece(store, "LINK1")["status"] == "broken"
    rates = casting.defect_rates(store)
    assert rates["by_mold"][0]["defect_rate_tenths"] == 1000
    assert rates["by_slip"][0]["defective_pours"] == 1
    assert rates["by_kind"] == {"cracking": 1, "pinholes": 1}
    summary = casting.casting_summary(store)
    assert summary["scrapped"] == 1
    assert summary["defect_rate_tenths"] == 1000


def test_late_demold_flag() -> None:
    store = seeded()
    pour_one(store, "POUR1", at="2026-03-02T09:00")
    casting.drain(store, ACTOR, "POUR1", at="2026-03-02T09:25")
    result = casting.demold(store, ACTOR, "POUR1", at="2026-03-04T09:00")
    assert result["late_demold"] is True
    assert casting.casting_summary(store)["late_demolds"] == 1


def test_cli(tmp_path: object, capsys: pytest.CaptureFixture) -> None:
    db = str(tmp_path / "kilnly.db")  # type: ignore[operator]
    assert main(["--db", db, "init"]) == 0
    assert (
        main(["--db", db, "--actor", "tester", "member", "add", "M1", "--name", "Maya"])
        == 0
    )
    assert (
        main(
            [
                "--db",
                db,
                "--actor",
                "tester",
                "clay",
                "add",
                "STONE6",
                "--name",
                "Stoneware",
                "--cone-min",
                "5",
                "--cone-max",
                "6",
                "--shrinkage",
                "12.5",
                "--absorption",
                "1.5",
            ]
        )
        == 0
    )
    assert (
        main(
            [
                "--db",
                db,
                "--actor",
                "tester",
                "mold",
                "add",
                "MUGMOLD",
                "--form",
                "mug",
                "--rest-hours",
                "12",
            ]
        )
        == 0
    )
    assert (
        main(
            [
                "--db",
                db,
                "--actor",
                "tester",
                "slip",
                "add",
                "SLIP1",
                "--clay",
                "STONE6",
                "--gravity",
                "1.75",
            ]
        )
        == 0
    )
    assert (
        main(
            [
                "--db",
                db,
                "--actor",
                "tester",
                "casting",
                "pour",
                "POUR1",
                "--mold",
                "MUGMOLD",
                "--slip",
                "SLIP1",
                "--member",
                "M1",
                "--at",
                "2026-03-02T09:00",
            ]
        )
        == 0
    )
    assert (
        main(
            [
                "--db",
                db,
                "--actor",
                "tester",
                "casting",
                "drain",
                "POUR1",
                "--at",
                "2026-03-02T09:30",
            ]
        )
        == 0
    )
    assert (
        main(
            [
                "--db",
                db,
                "--actor",
                "tester",
                "casting",
                "demold",
                "POUR1",
                "--at",
                "2026-03-02T11:00",
                "--piece-code",
                "CAST1",
            ]
        )
        == 0
    )
    assert main(["--db", db, "--json", "casting", "show", "POUR1"]) == 0
    assert main(["--db", db, "casting", "defects"]) == 0
    assert main(["--db", db, "casting", "summary"]) == 0
    assert main(["--db", db, "mold", "list"]) == 0
    assert "CAST1" in capsys.readouterr().out
