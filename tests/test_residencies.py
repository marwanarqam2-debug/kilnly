"""Residency tests: allowances, overage, pause, deposit, capacity."""

from __future__ import annotations

from datetime import date

import pytest
from helpers import ACTOR, make_store, seed_member

from kilnly import billing, members, residencies
from kilnly.cli import main
from kilnly.errors import ConflictError, TransitionError, ValidationError
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store)
    seed_member(store, "M2", name="Second Artist")
    seed_member(store, "G1", name="Guest", kind="guest")
    return store


def start(store: Store, code: str = "RES1", **overrides: object) -> dict:
    fields: dict = {
        "member_ref": "M1",
        "monthly_fee_cents": 30000,
        "deposit_cents": 30000,
        "term_months": 3,
        "on": "2026-04-01",
    }
    fields.update(overrides)
    return residencies.create_residency(store, ACTOR, code=code, **fields)


def test_period_fee_and_overage_math() -> None:
    assert (
        residencies.period_fee_cents(30000, date(2026, 4, 1), date(2026, 4, 30))
        == 30000
    )
    assert (
        residencies.period_fee_cents(30000, date(2026, 4, 1), date(2026, 4, 15))
        == 15000
    )
    over = residencies.overage_cents(
        {
            "shelf_units": 2,
            "wheel_minutes": 1200,
            "firing_credit_cents": 5000,
            "shelf_overage_cents": 1500,
            "wheel_overage_cents": 800,
        },
        {"shelf_units_used": 4, "wheel_minutes_used": 1500, "firing_cents_used": 7200},
    )
    # 2 shelf units, 5 wheel hours, firing at face value.
    assert over["shelf_cents"] == 3000
    assert over["wheel_cents"] == 4000
    assert over["firing_cents"] == 2200
    assert over["total_cents"] == 9200


def test_create_invoices_deposit_and_first_fee_once() -> None:
    store = seeded()
    with pytest.raises(ValidationError, match="at least one month"):
        start(store, deposit_cents=29999)
    with pytest.raises(TransitionError, match="guests"):
        start(store, member_ref="G1")
    row = start(store)
    assert row["ends_on"] == "2026-06-30"
    assert len(row["periods"]) == 1
    assert row["current_period"]["period_end"] == "2026-04-30"
    invoice = billing.charge_invoice(store, "residency_period", row["periods"][0]["id"])
    assert invoice is not None
    assert invoice["total_cents"] == 60000  # deposit + first fee
    assert invoice["status"] == "issued"
    with pytest.raises(ConflictError, match="one residency per artist"):
        start(store, code="RES2")


def test_capacity_counts_paused_spots() -> None:
    store = seeded()
    start(store, capacity=1)
    residencies.pause_residency(store, ACTOR, "RES1", on="2026-04-10")
    with pytest.raises(ConflictError, match="studio is full"):
        start(store, code="RES2", member_ref="M2", capacity=1)
    report = residencies.occupancy(store, capacity=1)
    assert report["paused"] == 1
    assert report["spots_free"] == 0
    assert report["deposits_held_cents"] == 30000


def test_usage_peak_and_period_close_overage() -> None:
    store = seeded()
    start(store)
    with pytest.raises(ValidationError, match="outside the open period"):
        residencies.record_usage(
            store, ACTOR, "RES1", wheel_minutes=60, on="2026-05-02"
        )
    residencies.record_usage(
        store,
        ACTOR,
        "RES1",
        shelf_units=4,
        wheel_minutes=900,
        firing_cents=4000,
        on="2026-04-05",
    )
    row = residencies.record_usage(
        store,
        ACTOR,
        "RES1",
        shelf_units=3,
        wheel_minutes=600,
        firing_cents=3200,
        on="2026-04-20",
    )
    assert row["current_period"]["shelf_units_used"] == 4  # peak, not latest
    assert row["allowance"]["wheel_minutes_left"] == -300
    with pytest.raises(TransitionError, match="cannot close"):
        residencies.close_period(store, ACTOR, "RES1", on="2026-04-29")
    row = residencies.close_period(store, ACTOR, "RES1", on="2026-04-30")
    assert row["periods"][0]["overage_cents"] == 9200
    overage_invoice = billing.charge_invoice(
        store, "residency_overage", row["periods"][0]["id"]
    )
    assert overage_invoice is not None
    assert overage_invoice["total_cents"] == 9200
    # Next period opened and invoiced exactly once.
    assert row["current_period"]["seq"] == 2
    assert row["current_period"]["period_start"] == "2026-05-01"
    fee_invoice = billing.charge_invoice(
        store, "residency_period", row["current_period"]["id"]
    )
    assert fee_invoice is not None
    assert fee_invoice["total_cents"] == 30000


def test_pause_shifts_period_and_term() -> None:
    store = seeded()
    start(store)
    with pytest.raises(TransitionError, match="only a paused"):
        residencies.resume_residency(store, ACTOR, "RES1", on="2026-04-05")
    residencies.pause_residency(store, ACTOR, "RES1", on="2026-04-10")
    with pytest.raises(TransitionError, match="usage only accrues"):
        residencies.record_usage(
            store, ACTOR, "RES1", wheel_minutes=30, on="2026-04-11"
        )
    with pytest.raises(TransitionError, match="at most 60 days"):
        residencies.resume_residency(store, ACTOR, "RES1", on="2026-07-01")
    row = residencies.resume_residency(store, ACTOR, "RES1", on="2026-04-25")
    assert row["paused_days"] == 15
    assert row["ends_on"] == "2026-07-15"
    assert row["current_period"]["period_end"] == "2026-05-15"


def test_damage_and_early_end_refunds() -> None:
    store = seeded()
    start(store)
    with pytest.raises(ValidationError, match="damage note"):
        residencies.charge_damage(store, ACTOR, "RES1", amount_cents=100, note=" ")
    residencies.charge_damage(
        store,
        ACTOR,
        "RES1",
        amount_cents=4500,
        note="glaze spill on shelf",
        on="2026-04-12",
    )
    # End halfway through April: half the fee back, deposit minus damage.
    row = residencies.end_residency(
        store, ACTOR, "RES1", on="2026-04-15", note="moving"
    )
    assert row["status"] == "ended"
    assert row["fee_refund_cents"] == 15000
    assert row["deposit_refund_cents"] == 25500
    assert row["refund_total_cents"] == 40500
    with pytest.raises(TransitionError, match="cannot end"):
        residencies.end_residency(store, ACTOR, "RES1", on="2026-04-16")


def test_damage_beyond_deposit_invoiced_once() -> None:
    store = seeded()
    start(store)
    residencies.charge_damage(
        store,
        ACTOR,
        "RES1",
        amount_cents=38000,
        note="kiln shelf stack dropped",
        on="2026-04-12",
    )
    row = residencies.end_residency(store, ACTOR, "RES1", on="2026-04-30")
    assert row["deposit_refund_cents"] == 0
    assert row["damage_excess_cents"] == 8000
    invoice = billing.charge_invoice(store, "residency_damage_excess", row["id"])
    assert invoice is not None
    assert invoice["total_cents"] == 8000


def test_expire_and_renew_within_grace() -> None:
    store = seeded()
    start(store, term_months=1)
    assert residencies.expire_due(store, ACTOR, on="2026-04-30") == []
    due = residencies.renewal_due(store, on="2026-04-15", within_days=30)
    assert due[0]["days_left"] == 15
    done = residencies.expire_due(store, ACTOR, on="2026-05-01")
    assert done[0]["status"] == "completed"
    assert done[0]["deposit_refund_cents"] == 30000
    row = residencies.renew_residency(store, ACTOR, "RES1", months=2, on="2026-05-20")
    assert row["status"] == "active"
    assert row["ends_on"] == "2026-07-19"
    assert row["current_period"]["period_start"] == "2026-05-20"
    # Active renewal extends from the current end.
    row = residencies.renew_residency(store, ACTOR, "RES1", months=1, on="2026-06-01")
    assert row["ends_on"] == "2026-08-19"


def test_renewal_grace_expires_and_summary() -> None:
    store = seeded()
    start(store, term_months=1)
    residencies.expire_due(store, ACTOR, on="2026-05-01")
    with pytest.raises(TransitionError, match="renewal grace"):
        residencies.renew_residency(store, ACTOR, "RES1", months=1, on="2026-06-15")
    summary = residencies.residency_summary(store, on="2026-05-01")
    assert summary["by_status"] == {"completed": 1}
    assert summary["fees_cents"] == 30000
    assert summary["deposits_refunded_cents"] == 30000
    members.change_status(store, ACTOR, "M1", "suspend")
    with pytest.raises(TransitionError, match="not active"):
        start(store, code="RES9")


def test_cli_round_trip(tmp_path, capsys) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "studio.db")
    base = ["--db", db, "--actor", "front-desk"]
    assert main([*base, "init"]) == 0
    assert main([*base, "member", "add", "M1", "--name", "Maya"]) == 0
    assert (
        main(
            [
                *base,
                "residency",
                "add",
                "RES1",
                "--member",
                "M1",
                "--fee",
                "300",
                "--deposit",
                "300",
                "--term",
                "2",
                "--on",
                "2026-04-01",
            ]
        )
        == 0
    )
    assert (
        main(
            [
                *base,
                "residency",
                "usage",
                "RES1",
                "--shelf-units",
                "3",
                "--wheel-minutes",
                "1300",
                "--on",
                "2026-04-10",
            ]
        )
        == 0
    )
    assert main([*base, "residency", "close-period", "RES1", "--on", "2026-04-30"]) == 0
    capsys.readouterr()
    assert main(["--db", db, "residency", "show", "RES1"]) == 0
    out = capsys.readouterr().out
    assert "RES1" in out
    assert "overage" in out
    assert main(["--db", db, "residency", "occupancy"]) == 0
    assert "1/8 spots" in capsys.readouterr().out
    assert main(["--db", db, "--json", "residency", "summary"]) == 0
