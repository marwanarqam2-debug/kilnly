"""Firing cost recovery: fees + invoiced energy vs metered cost + wear."""

from __future__ import annotations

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

from kilnly import billing, energy, firings, furniture, loads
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


def fired_load(store: Store, *, with_furniture: bool = False) -> dict:
    seed_drying_piece(store, code="L1P1")
    seed_drying_piece(
        store, code="L1P2", member_ref="M2", height_mm=140, diameter_mm=160
    )
    loads.add_load(store, ACTOR, code="L1", kiln_ref="K1", schedule_ref="BISQUE04")
    loads.add_piece(store, ACTOR, "L1", piece_ref="L1P1", on="2026-03-06")
    loads.add_piece(store, ACTOR, "L1", piece_ref="L1P2", shelf_no=2, on="2026-03-06")
    if with_furniture:
        furniture.add_furniture(
            store,
            ACTOR,
            code="SHELF1",
            kind="shelf",
            material="cordierite",
            kiln_ref="K1",
            diameter_mm=480,
            cost_cents=10000,
        )
        furniture.assign_furniture(
            store, ACTOR, "SHELF1", load_ref="L1", shelf_no=1, on="2026-03-06"
        )
    loads.mark_ready(store, ACTOR, "L1")
    firings.start_firing(
        store, ACTOR, code="F1", load_ref="L1", started_on="2026-03-07"
    )
    firings.complete_firing(
        store, ACTOR, "F1", witness_cone="04", finished_on="2026-03-08"
    )
    return loads.get_load(store, "L1")


def meter(store: Store, kwh: str, rate: int) -> dict:
    return energy.record_energy(
        store,
        ACTOR,
        code="E1",
        firing_ref="F1",
        start_reading="1000",
        end_reading=str(1000 + float(kwh)),
        rate_cents_per_unit=rate,
        on="2026-03-08",
    )


def test_under_recovered_when_energy_dwarfs_fees() -> None:
    store = seeded()
    load = fired_load(store, with_furniture=True)
    row = meter(store, "100", 50)  # 100 kWh at 50c = 5000c
    assert row["cost_cents"] == 5000
    report = energy.cost_recovery(store)
    assert len(report) == 1
    entry = report[0]
    fees = int(load["total_fee_cents"])
    # Cordierite shelf: 10000c over 100 firings = 100c wear.
    assert entry["wear_cents"] == 100
    assert entry["furniture_items"] == 1
    assert entry["total_cost_cents"] == 5100
    assert entry["fee_cents"] == fees
    assert entry["energy_invoiced_cents"] == 0
    assert entry["charged_cents"] == fees
    assert entry["verdict"] == "under_recovered"
    assert entry["shortfall_cents"] == 5100 - fees
    assert entry["recovery_tenths"] == round(fees * 1000 / 5100)
    assert entry["uplift_per_piece_cents"] == -(-(5100 - fees) // 2)
    assert entry["fee_uplift_tenths"] == round((5100 - fees) * 1000 / fees)
    assert {m["member_code"] for m in entry["members"]} == {"M1", "M2"}
    assert sum(m["cost_share_cents"] for m in entry["members"]) in (
        5099,
        5100,
        5101,
    )


def test_invoicing_energy_and_collecting_fees_recovers_cost() -> None:
    store = seeded()
    load = fired_load(store)
    meter(store, "10", 30)  # 300c energy
    energy.allocate_energy(store, ACTOR, "E1")
    # Allocated but not invoiced: not yet charged to anyone.
    entry = energy.cost_recovery(store)[0]
    assert entry["energy_allocated_cents"] == 300
    assert entry["energy_invoiced_cents"] == 0
    assert entry["charged_cents"] == int(load["total_fee_cents"])
    assert entry["furniture_items"] == 0
    assert entry["wear_cents"] == 0
    result = energy.invoice_energy(store, ACTOR, "E1", on="2026-03-09")
    entry = energy.cost_recovery(store)[0]
    assert entry["energy_invoiced_cents"] == 300
    assert entry["charged_cents"] == int(load["total_fee_cents"]) + 300
    assert entry["margin_cents"] == int(load["total_fee_cents"])
    assert entry["verdict"] == "healthy"
    assert entry["collected_cents"] == 0
    # Pay one energy invoice in full: only that share is collected.
    invoice_id = result["invoice_ids"][0]
    invoice = billing.get_invoice(store, invoice_id)
    billing.record_payment(
        store,
        ACTOR,
        invoice_id,
        amount_cents=int(invoice["total_cents"]),
        paid_on="2026-03-10",
    )
    entry = energy.cost_recovery(store)[0]
    assert entry["collected_cents"] == int(invoice["total_cents"])
    assert entry["outstanding_cents"] == (
        entry["charged_cents"] - entry["collected_cents"]
    )


def test_fee_invoices_count_toward_collection() -> None:
    store = seeded()
    fired_load(store)
    meter(store, "10", 30)
    invoices = loads.invoice_fees(store, ACTOR, "L1")
    assert len(invoices) == 2
    first = invoices[0]
    billing.issue_invoice(store, ACTOR, first["id"], issued_on="2026-03-09")
    billing.record_payment(
        store,
        ACTOR,
        first["id"],
        amount_cents=int(first["total_cents"]) // 2,
        paid_on="2026-03-10",
    )
    entry = energy.cost_recovery(store)[0]
    assert entry["collected_cents"] == int(first["total_cents"]) // 2


def test_no_metered_firings_no_report_and_kiln_filter() -> None:
    store = seeded()
    assert energy.cost_recovery(store) == []
    fired_load(store)
    meter(store, "10", 30)
    assert len(energy.cost_recovery(store, kiln_ref="K1")) == 1
    seed_kiln(store, code="K2", name="Spare")
    assert energy.cost_recovery(store, kiln_ref="K2") == []
