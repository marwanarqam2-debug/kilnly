"""Energy metering tests: meter continuity, variance, allocation."""

from __future__ import annotations

import pytest
from helpers import (
    ACTOR,
    make_store,
    seed_bisque_schedule,
    seed_clay,
    seed_drying_piece,
    seed_glaze,
    seed_kiln,
    seed_member,
    seed_schedule,
)

from kilnly import billing, energy, firings, loads, schedules
from kilnly.cli import main
from kilnly.errors import (
    ConflictError,
    NotFoundError,
    TransitionError,
    ValidationError,
)
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store)
    seed_member(store, code="M2", name="Omar Clay")
    seed_clay(store)
    seed_glaze(store)
    seed_kiln(store)
    seed_schedule(store)
    seed_bisque_schedule(store)
    return store


def completed_firing(
    store: Store, code: str = "F1", load_code: str = "L1", pieces: int = 2
) -> dict:
    seed_drying_piece(store, code=f"{load_code}P1")
    loads.add_load(store, ACTOR, code=load_code, kiln_ref="K1", schedule_ref="BISQUE04")
    loads.add_piece(
        store, ACTOR, load_code, piece_ref=f"{load_code}P1", on="2026-03-06"
    )
    if pieces > 1:
        seed_drying_piece(
            store,
            code=f"{load_code}P2",
            member_ref="M2",
            height_mm=140,
            diameter_mm=160,
        )
        loads.add_piece(
            store,
            ACTOR,
            load_code,
            piece_ref=f"{load_code}P2",
            shelf_no=2,
            on="2026-03-06",
        )
    loads.mark_ready(store, ACTOR, load_code)
    firings.start_firing(
        store, ACTOR, code=code, load_ref=load_code, started_on="2026-03-07"
    )
    return firings.complete_firing(
        store, ACTOR, code, witness_cone="04", finished_on="2026-03-08"
    )


def test_reading_parsing_and_variance() -> None:
    assert energy.parse_reading("1234.5") == 1234500
    assert energy.parse_reading("0.001") == 1
    assert energy.parse_reading(7) == 7000
    with pytest.raises(ValidationError, match="three decimals"):
        energy.parse_reading("1.2345")
    with pytest.raises(ValidationError, match="three decimals"):
        energy.parse_reading("-5")
    assert energy.format_units(1234500, "kwh") == "1234.500 kwh"
    assert energy.variance_verdict(100000, None)["verdict"] == "unestimated"
    assert energy.variance_verdict(110000, 100000) == {
        "variance_tenths": 100,
        "verdict": "within",
    }
    assert energy.variance_verdict(120000, 100000)["verdict"] == "over"
    assert energy.variance_verdict(80000, 100000)["verdict"] == "under"


def test_record_allocate_and_invoice_once() -> None:
    store = seeded()
    completed_firing(store)
    estimate = schedules.energy_estimate(store, "BISQUE04", "K1")
    estimated_kwh = estimate["estimated_kwh_tenths"] / 10
    # Meter exactly the estimate at 30c/kWh.
    end = 1000 + estimated_kwh
    row = energy.record_energy(
        store,
        ACTOR,
        code="E1",
        firing_ref="F1",
        start_reading="1000",
        end_reading=f"{end:.3f}",
        rate_cents_per_unit=30,
        on="2026-03-08",
    )
    assert row["unit"] == "kwh"
    assert row["verdict"] == "within"
    assert row["cost_cents"] == round(estimated_kwh * 30)
    assert [r["kind"] for r in energy.meter_readings(store, "K1")] == [
        "firing_start",
        "firing_end",
    ]
    with pytest.raises(ConflictError, match="already metered"):
        energy.record_energy(
            store,
            ACTOR,
            code="E2",
            firing_ref="F1",
            start_reading="2000",
            end_reading="2100",
        )
    with pytest.raises(TransitionError, match="allocate before invoicing"):
        energy.invoice_energy(store, ACTOR, "E1")
    allocated = energy.allocate_energy(store, ACTOR, "E1")
    assert allocated["status"] == "allocated"
    assert allocated["allocated_cents"] == allocated["cost_cents"]
    assert len(allocated["allocations"]) == 2
    # The bigger piece (M2) carries the bigger share.
    by_member = {a["member_code"]: a for a in allocated["allocations"]}
    assert by_member["M2"]["allocated_cents"] > by_member["M1"]["allocated_cents"]
    with pytest.raises(TransitionError, match="only once"):
        energy.allocate_energy(store, ACTOR, "E1")
    with pytest.raises(TransitionError, match="before the cost is allocated"):
        energy.amend_energy(store, ACTOR, "E1", end_reading="3000", note="oops")
    invoiced = energy.invoice_energy(store, ACTOR, "E1", on="2026-03-09")
    assert invoiced["status"] == "invoiced"
    assert len(invoiced["invoice_ids"]) == 2
    total = sum(
        billing.get_invoice(store, i)["total_cents"] for i in invoiced["invoice_ids"]
    )
    assert total == row["cost_cents"]
    with pytest.raises(TransitionError, match="invoice only once"):
        energy.invoice_energy(store, ACTOR, "E1")
    totals = energy.member_energy_totals(store)
    assert sum(t["invoiced_cents"] for t in totals) == row["cost_cents"]
    summary = energy.energy_summary(store)
    assert summary["records"] == 1
    assert summary["unmetered_firings"] == 0


def test_meter_continuity_and_replacement() -> None:
    store = seeded()
    completed_firing(store, code="F1", load_code="L1", pieces=1)
    energy.record_energy(
        store,
        ACTOR,
        code="E1",
        firing_ref="F1",
        start_reading="1000",
        end_reading="1050",
        rate_cents_per_unit=30,
        on="2026-03-08",
    )
    completed_firing(store, code="F2", load_code="L2", pieces=1)
    # Start below the last recorded reading: refused.
    with pytest.raises(ConflictError, match="only runs forward"):
        energy.record_energy(
            store,
            ACTOR,
            code="E2",
            firing_ref="F2",
            start_reading="900",
            end_reading="950",
        )
    # A replaced meter restarts the dial, but needs a note.
    with pytest.raises(ValidationError, match="needs a note"):
        energy.record_energy(
            store,
            ACTOR,
            code="E2",
            firing_ref="F2",
            start_reading="0",
            end_reading="48",
            meter_replaced=True,
        )
    row = energy.record_energy(
        store,
        ACTOR,
        code="E2",
        firing_ref="F2",
        start_reading="0",
        end_reading="48",
        rate_cents_per_unit=30,
        meter_replaced=True,
        notes="meter swapped by utility",
        on="2026-03-15",
    )
    assert row["used_milliunits"] == 48000
    kinds = [r["kind"] for r in energy.meter_readings(store, "K1")]
    assert "replacement" in kinds


def test_amend_before_allocation_and_unmetered() -> None:
    store = seeded()
    completed_firing(store)
    assert [f["code"] for f in energy.unmetered_firings(store)] == ["F1"]
    row = energy.record_energy(
        store,
        ACTOR,
        code="E1",
        firing_ref="F1",
        start_reading="1000",
        end_reading="1100",
        rate_cents_per_unit=10,
        on="2026-03-08",
    )
    assert row["cost_cents"] == 1000
    amended = energy.amend_energy(
        store, ACTOR, "E1", end_reading="1050", note="misread the dial", on="2026-03-09"
    )
    assert amended["used_milliunits"] == 50000
    assert amended["cost_cents"] == 500
    with pytest.raises(ValidationError, match="needs a note"):
        energy.amend_energy(store, ACTOR, "E1", end_reading="1060", note="")
    with pytest.raises(ValidationError, match="above the start"):
        energy.amend_energy(store, ACTOR, "E1", end_reading="999", note="x")
    assert energy.unmetered_firings(store) == []


def test_record_guards_and_gas_kiln_unestimated() -> None:
    store = seeded()
    seed_drying_piece(store, code="P1")
    loads.add_load(store, ACTOR, code="L1", kiln_ref="K1", schedule_ref="BISQUE04")
    loads.add_piece(store, ACTOR, "L1", piece_ref="P1", on="2026-03-06")
    loads.mark_ready(store, ACTOR, "L1")
    firings.start_firing(
        store, ACTOR, code="F1", load_ref="L1", started_on="2026-03-07"
    )
    with pytest.raises(TransitionError, match="once it has finished"):
        energy.record_energy(
            store,
            ACTOR,
            code="E1",
            firing_ref="F1",
            start_reading="0",
            end_reading="10",
        )
    firings.end_firing_early(
        store,
        ACTOR,
        "F1",
        outcome="failed",
        finished_on="2026-03-07",
        notes="element blew",
    )
    with pytest.raises(ValidationError, match="used no energy"):
        energy.record_energy(
            store,
            ACTOR,
            code="E1",
            firing_ref="F1",
            start_reading="10",
            end_reading="10",
        )
    with pytest.raises(ValidationError, match="tariff"):
        energy.record_energy(
            store,
            ACTOR,
            code="E1",
            firing_ref="F1",
            start_reading="0",
            end_reading="10",
            rate_cents_per_unit=-1,
        )
    row = energy.record_energy(
        store,
        ACTOR,
        code="E1",
        firing_ref="F1",
        start_reading="0",
        end_reading="12.5",
        rate_cents_per_unit=30,
    )
    assert row["firing_status"] == "failed"
    with pytest.raises(NotFoundError, match="not found"):
        energy.get_energy(store, "NOPE")
    with pytest.raises(ConflictError, match="already exists"):
        completed_firing(store, code="F2", load_code="L2", pieces=1)
        energy.record_energy(
            store,
            ACTOR,
            code="E1",
            firing_ref="F2",
            start_reading="100",
            end_reading="150",
        )


def test_variance_report_ageing_warning() -> None:
    store = seeded()
    estimate = schedules.energy_estimate(store, "BISQUE04", "K1")
    estimated = estimate["estimated_kwh_tenths"] / 10
    reading = 0.0
    for index, factor in enumerate((1.0, 1.1, 1.3)):
        completed_firing(store, code=f"F{index}", load_code=f"L{index}", pieces=1)
        used = estimated * factor
        energy.record_energy(
            store,
            ACTOR,
            code=f"E{index}",
            firing_ref=f"F{index}",
            start_reading=f"{reading:.3f}",
            end_reading=f"{reading + used:.3f}",
            rate_cents_per_unit=30,
            on=f"2026-03-{8 + index:02d}",
        )
        reading += used
    report = energy.variance_report(store)
    assert len(report) == 1
    assert report[0]["firings"] == 3
    assert report[0]["over"] == 1
    assert report[0]["ageing_warning"] is True
    listed = energy.list_energy(store, verdict="over")
    assert [r["code"] for r in listed] == ["E2"]


def test_energy_cli(tmp_path, capsys) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "kilnly.db")
    with Store(db) as store:
        seed_member(store)
        seed_member(store, code="M2", name="Omar Clay")
        seed_clay(store)
        seed_glaze(store)
        seed_kiln(store)
        seed_schedule(store)
        seed_bisque_schedule(store)
        completed_firing(store)
    base = ["--db", db, "--actor", "tester"]
    assert main(base + ["energy", "unmetered"]) == 0
    assert "F1" in capsys.readouterr().out
    assert (
        main(
            base
            + [
                "energy",
                "record",
                "E1",
                "--firing",
                "F1",
                "--start",
                "1000",
                "--end",
                "1050",
                "--rate",
                "0.30",
                "--on",
                "2026-03-08",
            ]
        )
        == 0
    )
    assert "50.000 kwh" in capsys.readouterr().out
    assert main(base + ["energy", "show", "E1"]) == 0
    assert main(base + ["energy", "list", "--kiln", "K1"]) == 0
    assert main(base + ["energy", "readings", "--kiln", "K1"]) == 0
    capsys.readouterr()
    assert main(base + ["energy", "allocate", "E1"]) == 0
    assert "L1P1" in capsys.readouterr().out
    assert main(base + ["energy", "invoice", "E1"]) == 0
    assert main(base + ["energy", "variance"]) == 0
    assert "kiln K1" in capsys.readouterr().out
    assert main(base + ["energy", "members"]) == 0
    assert main(base + ["--json", "energy", "summary"]) == 0
    assert '"records": 1' in capsys.readouterr().out
