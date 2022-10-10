"""Receiving tests: deliveries, lots, expiry, stocktake sessions."""

from __future__ import annotations

import pytest
from helpers import ACTOR, make_store

from kilnly import materials, receiving
from kilnly.cli import main
from kilnly.errors import ConflictError, NotFoundError, TransitionError, ValidationError


def seeded():
    store = make_store()
    materials.add_material(
        store,
        ACTOR,
        code="SIL",
        name="silica",
        hazard="silica",
        supplier="ClayCo",
        reorder_grams=2000,
    )
    materials.add_material(
        store,
        ACTOR,
        code="FELD",
        name="potash feldspar",
        reorder_grams=1000,
    )
    return store


def draft_with_line(store, code="D1", **line):
    receiving.add_delivery(
        store,
        ACTOR,
        code=code,
        supplier="ClayCo",
        reference="INV-9",
        expected_on="2026-03-05",
    )
    fields = {
        "material_ref": "SIL",
        "lot_code": "LOT-A",
        "grams": 10000,
        "unit_cost_cents_per_kg": 200,
        "expires_on": "2026-09-01",
    }
    fields.update(line)
    return receiving.add_delivery_line(store, ACTOR, code, **fields)


def test_delivery_receive_stocks_undamaged_as_lots():
    store = seeded()
    delivery = draft_with_line(store, damaged_grams=500)
    assert delivery["stocked_grams"] == 9500
    assert delivery["total_cost_cents"] == 1900
    receiving.add_delivery_line(
        store,
        ACTOR,
        "D1",
        material_ref="FELD",
        lot_code="LOT-F",
        grams=5000,
        unit_cost_cents_per_kg=300,
    )
    received = receiving.receive_delivery(store, ACTOR, "D1", on="2026-03-05")
    assert received["status"] == "received"
    assert materials.get_material(store, "SIL")["stock_grams"] == 9500
    assert materials.get_material(store, "FELD")["stock_grams"] == 5000
    lots = receiving.list_lots(store, on="2026-03-06")
    assert {lot["lot_code"] for lot in lots} == {"LOT-A", "LOT-F"}
    lot_a = next(lot for lot in lots if lot["lot_code"] == "LOT-A")
    assert lot_a["remaining_grams"] == 9500
    assert lot_a["state"] == "open"
    with pytest.raises(TransitionError):
        receiving.receive_delivery(store, ACTOR, "D1", on="2026-03-06")
    with pytest.raises(TransitionError):
        receiving.add_delivery_line(
            store,
            ACTOR,
            "D1",
            material_ref="SIL",
            lot_code="LOT-B",
            grams=100,
        )
    summary = receiving.receiving_summary(store, on="2026-03-06")
    assert summary["received_deliveries"] == 1
    assert summary["damaged_grams"] == 500
    assert summary["received_cost_cents"] == 1900 + 1500


def test_delivery_validation_and_rejection():
    store = seeded()
    with pytest.raises(ValidationError):
        receiving.add_delivery(store, ACTOR, code="D1", supplier=" ")
    receiving.add_delivery(store, ACTOR, code="D1", supplier="ClayCo")
    with pytest.raises(ConflictError):
        receiving.add_delivery(store, ACTOR, code="D1", supplier="ClayCo")
    with pytest.raises(TransitionError, match="no lines"):
        receiving.receive_delivery(store, ACTOR, "D1", on="2026-03-05")
    with pytest.raises(ValidationError, match="positive"):
        receiving.add_delivery_line(
            store, ACTOR, "D1", material_ref="SIL", lot_code="L1", grams=0
        )
    with pytest.raises(ValidationError, match="damaged"):
        receiving.add_delivery_line(
            store,
            ACTOR,
            "D1",
            material_ref="SIL",
            lot_code="L1",
            grams=100,
            damaged_grams=101,
        )
    receiving.add_delivery_line(
        store,
        ACTOR,
        "D1",
        material_ref="SIL",
        lot_code="L1",
        grams=100,
        expires_on="2026-03-01",
    )
    with pytest.raises(ConflictError, match="already on this delivery"):
        receiving.add_delivery_line(
            store, ACTOR, "D1", material_ref="SIL", lot_code="L1", grams=100
        )
    # Expired on arrival: receiving refuses the whole delivery.
    with pytest.raises(ValidationError, match="expires"):
        receiving.receive_delivery(store, ACTOR, "D1", on="2026-03-05")
    assert materials.get_material(store, "SIL")["stock_grams"] == 0
    with pytest.raises(ValidationError, match="note"):
        receiving.reject_delivery(store, ACTOR, "D1")
    rejected = receiving.reject_delivery(
        store, ACTOR, "D1", note="lot expired on arrival"
    )
    assert rejected["status"] == "rejected"
    with pytest.raises(NotFoundError):
        receiving.get_delivery(store, "NOPE")
    assert len(receiving.list_deliveries(store, supplier="clayco")) == 1
    assert receiving.list_deliveries(store, status="received") == []


def test_lot_fifo_remaining_expiry_and_writeoff():
    store = seeded()
    # Pre-lot stock is the oldest pool and is drawn first.
    materials.move_stock(
        store,
        ACTOR,
        "SIL",
        kind="purchase",
        grams=1000,
        unit_cost_cents_per_kg=100,
        on="2026-02-01",
    )
    draft_with_line(store, grams=4000, expires_on="2026-04-01")
    receiving.receive_delivery(store, ACTOR, "D1", on="2026-03-01")
    draft_with_line(
        store,
        code="D2",
        lot_code="LOT-B",
        grams=4000,
        expires_on="2027-03-01",
    )
    receiving.receive_delivery(store, ACTOR, "D2", on="2026-03-02")
    materials.move_stock(
        store,
        ACTOR,
        "SIL",
        kind="consume",
        grams=3000,
        on="2026-03-03",
        safety_ack=True,
    )
    lots = {lot["lot_code"]: lot for lot in receiving.list_lots(store, on="2026-03-10")}
    # 1000 unallocated + 2000 of LOT-A drawn; LOT-B untouched.
    assert lots["LOT-A"]["remaining_grams"] == 2000
    assert lots["LOT-A"]["state"] == "expiring"
    assert lots["LOT-B"]["remaining_grams"] == 4000
    expiring = receiving.expiring_lots(store, on="2026-03-10", within_days=60)
    assert [lot["lot_code"] for lot in expiring] == ["LOT-A"]
    assert expiring[0]["days_left"] == 22
    with pytest.raises(ValidationError):
        receiving.expiring_lots(store, within_days=-1)
    # After expiry the remainder is written off, pinned to the lot.
    expired = receiving.list_lots(store, state="expired", on="2026-04-05")
    assert [lot["lot_code"] for lot in expired] == ["LOT-A"]
    with pytest.raises(ValidationError, match="note"):
        receiving.write_off_lot(store, ACTOR, expired[0]["id"], on="2026-04-05")
    written = receiving.write_off_lot(
        store,
        ACTOR,
        expired[0]["id"],
        note="past expiry, caked",
        on="2026-04-05",
    )
    assert written["written_off_grams"] == 2000
    assert written["remaining_grams"] == 0
    assert written["state"] == "written_off"
    # Stock drops by exactly the lot remainder; LOT-B survives FIFO.
    assert materials.get_material(store, "SIL")["stock_grams"] == 4000
    lots = {lot["lot_code"]: lot for lot in receiving.list_lots(store, on="2026-04-06")}
    assert lots["LOT-B"]["remaining_grams"] == 4000
    with pytest.raises(TransitionError):
        receiving.write_off_lot(
            store, ACTOR, expired[0]["id"], note="again", on="2026-04-06"
        )
    with pytest.raises(NotFoundError):
        receiving.get_lot(store, 999)


def test_reorder_report_counts_expired_lots_as_unusable():
    store = seeded()
    draft_with_line(store, grams=3000, expires_on="2026-04-01")
    receiving.receive_delivery(store, ACTOR, "D1", on="2026-03-01")
    # Stock 3000g is above the 2000g reorder level until it expires;
    # consume down to 2500 then let the lot lapse.
    materials.move_stock(
        store,
        ACTOR,
        "SIL",
        kind="consume",
        grams=500,
        on="2026-03-02",
        safety_ack=True,
    )
    materials.move_stock(
        store,
        ACTOR,
        "SIL",
        kind="consume",
        grams=1000,
        on="2026-03-03",
        safety_ack=True,
    )
    report = receiving.reorder_with_lots(store, on="2026-04-05")
    row = next(r for r in report if r["code"] == "SIL")
    assert row["stock_grams"] == 1500
    assert row["expired_lot_grams"] == 1500
    assert row["usable_grams"] == 0
    assert row["usable_shortfall_grams"] == 2000


def test_stocktake_session_variances_and_close():
    store = seeded()
    materials.move_stock(
        store,
        ACTOR,
        "SIL",
        kind="purchase",
        grams=5000,
        unit_cost_cents_per_kg=200,
        on="2026-03-01",
    )
    materials.move_stock(
        store,
        ACTOR,
        "FELD",
        kind="purchase",
        grams=3000,
        unit_cost_cents_per_kg=300,
        on="2026-03-01",
    )
    session = receiving.start_stocktake(store, ACTOR, code="ST1", on="2026-03-10")
    assert session["status"] == "open"
    with pytest.raises(ConflictError, match="still open"):
        receiving.start_stocktake(store, ACTOR, code="ST2", on="2026-03-10")
    with pytest.raises(ValidationError, match="reason"):
        receiving.count_stocktake(
            store,
            ACTOR,
            "ST1",
            material_ref="SIL",
            counted_grams=4600,
            on="2026-03-10",
        )
    session = receiving.count_stocktake(
        store,
        ACTOR,
        "ST1",
        material_ref="SIL",
        counted_grams=4600,
        reason="spill by the glaze bins",
        on="2026-03-10",
    )
    assert session["net_variance_grams"] == -400
    assert session["net_variance_value_cents"] == -80
    assert session["shortage_grams"] == 400
    # Recount replaces the line rather than duplicating it.
    session = receiving.count_stocktake(
        store,
        ACTOR,
        "ST1",
        material_ref="SIL",
        counted_grams=4700,
        reason="found a part bag",
        on="2026-03-10",
    )
    assert session["counted_materials"] == 1
    assert session["net_variance_grams"] == -300
    session = receiving.count_stocktake(
        store,
        ACTOR,
        "ST1",
        material_ref="FELD",
        counted_grams=3000,
        on="2026-03-10",
    )
    assert session["variance_lines"] == 1
    closed = receiving.close_stocktake(store, ACTOR, "ST1", on="2026-03-11")
    assert closed["status"] == "closed"
    assert materials.get_material(store, "SIL")["stock_grams"] == 4700
    assert materials.get_material(store, "FELD")["stock_grams"] == 3000
    with pytest.raises(TransitionError):
        receiving.close_stocktake(store, ACTOR, "ST1", on="2026-03-12")
    with pytest.raises(TransitionError):
        receiving.count_stocktake(
            store, ACTOR, "ST1", material_ref="SIL", counted_grams=4700
        )
    assert len(receiving.list_stocktakes(store, status="closed")) == 1


def test_stocktake_cancel_and_empty_close():
    store = seeded()
    receiving.start_stocktake(store, ACTOR, code="ST1", on="2026-03-10")
    with pytest.raises(TransitionError, match="no counts"):
        receiving.close_stocktake(store, ACTOR, "ST1", on="2026-03-10")
    with pytest.raises(ValidationError, match="note"):
        receiving.cancel_stocktake(store, ACTOR, "ST1")
    cancelled = receiving.cancel_stocktake(
        store, ACTOR, "ST1", note="studio closed for kiln repair"
    )
    assert cancelled["status"] == "cancelled"
    with pytest.raises(TransitionError):
        receiving.cancel_stocktake(store, ACTOR, "ST1", note="again")
    with pytest.raises(NotFoundError):
        receiving.get_stocktake(store, "NOPE")
    summary = receiving.receiving_summary(store, on="2026-03-10")
    assert summary["open_stocktake"] is None


def test_receiving_cli_round_trip(tmp_path, capsys):
    db = str(tmp_path / "studio.db")
    base = ["--db", db, "--actor", "front-desk"]
    assert main(base + ["init"]) == 0
    assert (
        main(
            base
            + [
                "material",
                "add",
                "SIL",
                "--name",
                "silica",
                "--hazard",
                "silica",
                "--reorder",
                "2000",
            ]
        )
        == 0
    )
    assert (
        main(
            base
            + [
                "delivery",
                "add",
                "D1",
                "--supplier",
                "ClayCo",
                "--reference",
                "INV-9",
                "--expected",
                "2026-03-05",
            ]
        )
        == 0
    )
    assert (
        main(
            base
            + [
                "delivery",
                "add-line",
                "D1",
                "--material",
                "SIL",
                "--lot",
                "LOT-A",
                "--grams",
                "10000",
                "--damaged",
                "500",
                "--cost-per-kg",
                "2.00",
                "--expires",
                "2026-09-01",
            ]
        )
        == 0
    )
    assert main(base + ["delivery", "show", "D1"]) == 0
    assert main(base + ["delivery", "list", "--status", "draft"]) == 0
    assert main(base + ["delivery", "receive", "D1", "--on", "2026-03-05"]) == 0
    assert main(base + ["lot", "list", "--on", "2026-03-06"]) == 0
    assert main(base + ["lot", "expiring", "--on", "2026-08-15"]) == 0
    assert main(base + ["delivery", "summary", "--on", "2026-03-06"]) == 0
    assert main(base + ["stocktake", "start", "ST1", "--on", "2026-03-10"]) == 0
    assert (
        main(
            base
            + [
                "stocktake",
                "count",
                "ST1",
                "--material",
                "SIL",
                "--counted",
                "9000",
                "--reason",
                "spill",
                "--on",
                "2026-03-10",
            ]
        )
        == 0
    )
    assert main(base + ["stocktake", "show", "ST1"]) == 0
    assert main(base + ["stocktake", "list", "--status", "open"]) == 0
    assert main(base + ["stocktake", "close", "ST1", "--on", "2026-03-11"]) == 0
    assert main(base + ["material", "reorder", "--on", "2026-03-11"]) == 0
    assert (
        main(
            base
            + [
                "lot",
                "write-off",
                "1",
                "--note",
                "contaminated",
                "--on",
                "2026-03-12",
            ]
        )
        == 0
    )
    out = capsys.readouterr().out
    assert "LOT-A" in out
    assert "ST1" in out
