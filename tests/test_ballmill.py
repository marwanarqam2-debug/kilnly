"""Ball mills: charge fill, iron contamination, residue and media wear."""

from __future__ import annotations

import pytest
from helpers import ACTOR, make_store, seed_glaze, seed_member

from kilnly import ballmill
from kilnly.cli import main
from kilnly.errors import (
    CompatibilityError,
    ConflictError,
    NotFoundError,
    TransitionError,
    ValidationError,
)
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store, "M1", name="Maya")
    seed_glaze(store)  # TENMOKU, active
    # 10 litre jar, 8 kg alumina media: bare media fills 20%.
    ballmill.add_mill(store, ACTOR, code="BM1", jar_volume_ml=10000, media_grams=8000)
    return store


def run(store: Store, code: str = "G1", **kw: object) -> dict:
    fields: dict[str, object] = {
        "mill_ref": "BM1",
        "member_ref": "M1",
        "glaze_ref": "TENMOKU",
        "on": "2026-04-01",
        "dry_grams": 3000,
        "water_ml": 1500,
        "duration_minutes": 240,
        "residue_tenths_pct": 3,
    }
    fields.update(kw)
    return ballmill.record_run(store, ACTOR, code=code, **fields)  # type: ignore[arg-type]


def test_mill_registration_and_fill_arithmetic() -> None:
    store = seeded()
    mill = ballmill.get_mill(store, "BM1")
    assert mill["status"] == "active"
    assert mill["media_charge_pct"] == 100
    # 1500 water + 1800 dry + 2000 media = 5300 of 10000 ml.
    assert (
        ballmill.charge_fill_pct(
            jar_volume_ml=10000, dry_grams=3000, water_ml=1500, media_grams=8000
        )
        == 53
    )
    assert ballmill.residue_verdict(5) == "fine"
    assert ballmill.residue_verdict(20) == "acceptable"
    assert ballmill.residue_verdict(21) == "coarse"
    with pytest.raises(ValidationError, match="never cascade"):
        ballmill.add_mill(
            store, ACTOR, code="BM2", jar_volume_ml=5000, media_grams=20000
        )
    with pytest.raises(ConflictError, match="already exists"):
        ballmill.add_mill(
            store, ACTOR, code="BM1", jar_volume_ml=10000, media_grams=8000
        )
    with pytest.raises(NotFoundError):
        ballmill.get_mill(store, "NOPE")


def test_run_rules() -> None:
    store = seeded()
    with pytest.raises(ValidationError, match="past 67%"):
        run(store, dry_grams=9000, water_ml=4000)
    with pytest.raises(ValidationError, match="under 33%"):
        run(store, dry_grams=200, water_ml=100)
    with pytest.raises(ValidationError, match="dust, not slurry"):
        run(store, water_ml=0)
    row = run(store)
    assert row["fill_pct"] == 53
    assert row["verdict"] == "fine"
    assert row["water_ratio_pct"] == 50
    assert row["media_wear_grams"] >= 1
    coarse = run(store, "G2", residue_tenths_pct=45)
    assert coarse["verdict"] == "coarse"
    assert "coarse_residue_mill_longer_or_sieve" in coarse["warnings"]
    assert [r["code"] for r in ballmill.list_runs(store, verdict="coarse")] == ["G2"]
    assert ballmill.get_run(store, "G1")["glaze_code"] == "TENMOKU"


def test_iron_sensitive_glaze_refused_in_steel() -> None:
    store = seeded()
    ballmill.add_mill(
        store,
        ACTOR,
        code="BMSTEEL",
        jar_volume_ml=10000,
        jar_material="steel",
        media_type="steel",
        media_grams=8000,
    )
    with pytest.raises(CompatibilityError, match="sheds iron"):
        run(store, mill_ref="BMSTEEL", iron_sensitive=True)
    # The same mill is fine for an iron-rich glaze.
    row = run(store, mill_ref="BMSTEEL")
    assert row["mill_code"] == "BMSTEEL"


def test_service_media_and_maintenance() -> None:
    store = seeded()
    for index in range(3):
        run(store, f"G{index}", dry_grams=4000, water_ml=1500, duration_minutes=1400)
    mill = ballmill.get_mill(store, "BM1")
    assert mill["media_grams"] < 8000
    topped = ballmill.record_service(
        store,
        ACTOR,
        "BM1",
        kind="media_topup",
        on="2026-04-05",
        media_added_grams=500,
    )
    assert topped["media_grams"] == mill["media_grams"] + 500
    with pytest.raises(ValidationError, match="must say how much"):
        ballmill.record_service(
            store, ACTOR, "BM1", kind="media_topup", on="2026-04-06"
        )
    down = ballmill.record_service(store, ACTOR, "BM1", kind="lining", on="2026-04-07")
    assert down["status"] == "maintenance"
    with pytest.raises(TransitionError, match="maintenance"):
        run(store, "G9")
    back = ballmill.record_service(store, ACTOR, "BM1", kind="repair", on="2026-04-09")
    assert back["status"] == "active"
    assert len(ballmill.list_services(store, "BM1")) == 3
    report = ballmill.ballmill_report(store)
    assert report["mills"][0]["runs"] == 3
    summary = ballmill.ballmill_summary(store)
    assert summary["dry_grams"] == 12000
    ballmill.retire_mill(store, ACTOR, "BM1")
    with pytest.raises(TransitionError, match="retired"):
        run(store, "G10")


def test_ballmill_cli(tmp_path) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "mill.db")
    base = ["--db", db, "--actor", "tester"]
    assert main(base + ["init"]) == 0
    assert main(base + ["member", "add", "M1", "--name", "Maya"]) == 0
    assert (
        main(
            base
            + [
                "glaze",
                "add",
                "TENMOKU",
                "--name",
                "Tenmoku",
                "--cone-min",
                "5",
                "--cone-max",
                "6",
            ]
        )
        == 0
    )
    for material, pct, role in (
        ("potash feldspar", "45", "flux"),
        ("silica", "30", "base"),
        ("whiting", "15", "flux"),
        ("red iron oxide", "10", "colorant"),
    ):
        assert (
            main(
                base
                + [
                    "glaze",
                    "add-ingredient",
                    "TENMOKU",
                    "--material",
                    material,
                    "--pct",
                    pct,
                    "--role",
                    role,
                ]
            )
            == 0
        )
    assert main(base + ["glaze", "activate", "TENMOKU"]) == 0
    assert (
        main(
            base
            + [
                "ballmill",
                "add-mill",
                "BM1",
                "--jar-volume-ml",
                "10000",
                "--media-grams",
                "8000",
            ]
        )
        == 0
    )
    assert (
        main(
            base
            + [
                "ballmill",
                "run",
                "G1",
                "--mill",
                "BM1",
                "--member",
                "M1",
                "--glaze",
                "TENMOKU",
                "--on",
                "2026-04-01",
                "--dry-grams",
                "3000",
                "--water-ml",
                "1500",
                "--duration-minutes",
                "240",
                "--residue-tenths-pct",
                "3",
            ]
        )
        == 0
    )
    assert (
        main(
            base
            + [
                "ballmill",
                "service",
                "BM1",
                "--kind",
                "cleaning",
                "--on",
                "2026-04-02",
            ]
        )
        == 0
    )
    for argv in (
        ["ballmill", "show-mill", "BM1"],
        ["ballmill", "show-run", "G1"],
        ["ballmill", "history", "BM1"],
        ["ballmill", "mills"],
        ["ballmill", "runs"],
        ["ballmill", "attention"],
        ["ballmill", "report"],
        ["ballmill", "summary"],
    ):
        assert main(["--db", db] + argv) == 0
