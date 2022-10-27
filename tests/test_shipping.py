"""Shipping tests: packing checklist, postage, tracking, claims."""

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

from kilnly import billing, pieces, sales, shipping
from kilnly.cli import main
from kilnly.errors import (
    ConflictError,
    NotFoundError,
    TransitionError,
    ValidationError,
)


def seeded():
    store = make_store()
    seed_member(store)
    seed_clay(store)
    seed_glaze(store)
    return store


def finished_piece(store, code="P1", price=4000, **overrides):
    seed_glazed_piece(store, code=code, **overrides)
    pieces.advance(store, ACTOR, code, "glaze-fire", on="2026-03-12")
    return pieces.advance(
        store, ACTOR, code, "finish", on="2026-03-13", price_cents=price
    )


def draft_shipment(store, code="S1", piece="P1", **overrides):
    fields = {
        "member_ref": "M1",
        "recipient": "Buyer One",
        "address": "1 Clay Street",
        "city": "Cairo",
        "created_on": "2026-03-14",
    }
    fields.update(overrides)
    shipping.create_shipment(store, ACTOR, code=code, **fields)
    if piece:
        shipping.add_piece(store, ACTOR, code, piece_ref=piece)
    return shipping.get_shipment(store, code)


def packed_shipment(store, code="S1", insured=4000):
    shipment = draft_shipment(store, code)
    shipping.set_parcel(
        store,
        ACTOR,
        code,
        parcel_weight_grams=900,
        length_mm=300,
        width_mm=300,
        height_mm=300,
        insured_value_cents=insured,
    )
    for item in shipment["packing"]:
        shipping.check_packing(
            store, ACTOR, code, material=item["material"], on="2026-03-14"
        )
    return shipping.mark_packed(store, ACTOR, code, on="2026-03-14")


def dispatched_shipment(store, code="S1"):
    packed_shipment(store, code)
    shipping.label_shipment(store, ACTOR, code, tracking_code="TRK1", on="2026-03-14")
    invoice = shipping.invoice_shipment(store, ACTOR, code)
    billing.issue_invoice(store, ACTOR, int(invoice["id"]), issued_on="2026-03-14")
    billing.record_payment(
        store,
        ACTOR,
        int(invoice["id"]),
        amount_cents=int(invoice["total_cents"]),
        paid_on="2026-03-14",
    )
    return shipping.dispatch_shipment(store, ACTOR, code, on="2026-03-15")


def test_packing_checklist_by_fragility():
    store = seeded()
    finished_piece(store, "P1", form="teapot")
    shipment = draft_shipment(store)
    materials = {p["material"] for p in shipment["packing"]}
    assert materials == {
        "bubble_wrap",
        "void_fill",
        "fragile_label",
        "double_box",
        "moisture_barrier",
    }
    assert shipment["pieces"][0]["fragility"] == "high"
    finished_piece(store, "P2", form="plate")
    shipment = shipping.add_piece(store, ACTOR, "S1", piece_ref="P2")
    materials = {p["material"] for p in shipment["packing"]}
    assert "corner_protectors" in materials
    assert "divider" in materials
    shipment = shipping.remove_piece(store, ACTOR, "S1", piece_ref="P2")
    materials = {p["material"] for p in shipment["packing"]}
    assert "divider" not in materials
    with pytest.raises(NotFoundError):
        shipping.remove_piece(store, ACTOR, "S1", piece_ref="P2")
    # Thin-walled medium ware counts as high fragility.
    thin = finished_piece(store, "P3", form="mug", thickness_mm=4)
    assert shipping.fragility_of(thin) == "high"
    assert shipping.required_packing([]) == []


def test_add_piece_rules():
    store = seeded()
    seed_glazed_piece(store, code="P1")
    shipping.create_shipment(
        store, ACTOR, code="S1", member_ref="M1", recipient="Buyer"
    )
    with pytest.raises(TransitionError, match="only finished"):
        shipping.add_piece(store, ACTOR, "S1", piece_ref="P1")
    pieces.advance(store, ACTOR, "P1", "glaze-fire", on="2026-03-12")
    pieces.advance(store, ACTOR, "P1", "finish", on="2026-03-13", price_cents=4000)
    shipping.add_piece(store, ACTOR, "S1", piece_ref="P1")
    with pytest.raises(ConflictError, match="already in this shipment"):
        shipping.add_piece(store, ACTOR, "S1", piece_ref="P1")
    shipping.create_shipment(
        store, ACTOR, code="S2", member_ref="M1", recipient="Other"
    )
    with pytest.raises(ConflictError, match="live shipment S1"):
        shipping.add_piece(store, ACTOR, "S2", piece_ref="P1")
    # Cancelling frees the piece.
    shipping.cancel_shipment(store, ACTOR, "S1", note="buyer changed mind")
    assert shipping.add_piece(store, ACTOR, "S2", piece_ref="P1")["piece_count"] == 1
    with pytest.raises(ValidationError, match="note"):
        shipping.cancel_shipment(store, ACTOR, "S2")
    with pytest.raises(NotFoundError):
        shipping.get_shipment(store, "NOPE")


def test_create_validation():
    store = seeded()
    with pytest.raises(ValidationError, match="recipient"):
        shipping.create_shipment(
            store, ACTOR, code="S1", member_ref="M1", recipient=" "
        )
    with pytest.raises(ValidationError, match="pickup"):
        shipping.create_shipment(
            store,
            ACTOR,
            code="S1",
            member_ref="M1",
            recipient="B",
            carrier="pickup",
            service="express",
        )
    shipping.create_shipment(store, ACTOR, code="S1", member_ref="M1", recipient="B")
    with pytest.raises(ConflictError):
        shipping.create_shipment(
            store, ACTOR, code="S1", member_ref="M1", recipient="B"
        )
    assert len(shipping.list_shipments(store, status="draft")) == 1
    with pytest.raises(ValidationError):
        shipping.list_shipments(store, status="bogus")


def test_parcel_pricing_and_insurance_cap():
    store = seeded()
    finished_piece(store, "P1", price=4000)
    draft_shipment(store)
    with pytest.raises(ValidationError, match="exceeds the ware value"):
        shipping.set_parcel(
            store,
            ACTOR,
            "S1",
            parcel_weight_grams=900,
            length_mm=300,
            width_mm=300,
            height_mm=300,
            insured_value_cents=4001,
        )
    with pytest.raises(ValidationError, match="ware alone"):
        shipping.set_parcel(
            store,
            ACTOR,
            "S1",
            parcel_weight_grams=100,
            length_mm=300,
            width_mm=300,
            height_mm=300,
        )
    with pytest.raises(ValidationError, match="carrier limit"):
        shipping.set_parcel(
            store,
            ACTOR,
            "S1",
            parcel_weight_grams=71000,
            length_mm=300,
            width_mm=300,
            height_mm=300,
        )
    with pytest.raises(ValidationError, match="dimensions"):
        shipping.set_parcel(
            store,
            ACTOR,
            "S1",
            parcel_weight_grams=900,
            length_mm=0,
            width_mm=300,
            height_mm=300,
        )
    priced = shipping.set_parcel(
        store,
        ACTOR,
        "S1",
        parcel_weight_grams=900,
        length_mm=300,
        width_mm=300,
        height_mm=300,
        insured_value_cents=4000,
    )
    # Dimensional weight 27,000,000/5000 = 5400g -> 6kg billable.
    assert priced["estimate"]["dimensional_grams"] == 5400
    assert priced["estimate"]["billable_kg"] == 6
    # Standard domestic: 600 + 6*180 = 1680; insurance 2% of 4000 = 80 -> min 100.
    assert priced["postage_cents"] == 1680
    assert priced["insurance_cents"] == 100
    # Mug checklist: bubble 60 + void 40 + label 20 = 120.
    assert priced["packing_cents"] == 120
    assert priced["total_cents"] == 1900
    estimate = shipping.postage_estimate(
        service="express",
        zone="international",
        parcel_weight_grams=2000,
        length_mm=100,
        width_mm=100,
        height_mm=100,
        insured_value_cents=0,
        packing_materials=[],
    )
    assert estimate["postage_cents"] == (1400 + 2 * 420) * 28 // 10
    assert estimate["insurance_cents"] == 0


def test_pack_label_invoice_dispatch_gates():
    store = seeded()
    finished_piece(store, "P1")
    shipment = draft_shipment(store)
    with pytest.raises(TransitionError, match="checklist incomplete"):
        shipping.mark_packed(store, ACTOR, "S1")
    with pytest.raises(ValidationError, match="not on this shipment"):
        shipping.check_packing(store, ACTOR, "S1", material="double_box")
    for item in shipment["packing"]:
        shipping.check_packing(store, ACTOR, "S1", material=item["material"])
    with pytest.raises(ConflictError, match="already checked"):
        shipping.check_packing(store, ACTOR, "S1", material="bubble_wrap")
    with pytest.raises(TransitionError, match="weigh and measure"):
        shipping.mark_packed(store, ACTOR, "S1")
    with pytest.raises(TransitionError, match="not invoiced"):
        shipping.invoice_shipment(store, ACTOR, "S1")
    shipping.set_parcel(
        store,
        ACTOR,
        "S1",
        parcel_weight_grams=900,
        length_mm=300,
        width_mm=300,
        height_mm=300,
        insured_value_cents=4000,
    )
    shipping.mark_packed(store, ACTOR, "S1", on="2026-03-14")
    with pytest.raises(TransitionError, match="draft"):
        shipping.add_piece(store, ACTOR, "S1", piece_ref="P1")
    invoice = shipping.invoice_shipment(store, ACTOR, "S1")
    assert invoice["total_cents"] == 1900
    with pytest.raises(ConflictError, match="already invoiced"):
        shipping.invoice_shipment(store, ACTOR, "S1")
    with pytest.raises(TransitionError, match="labelled"):
        shipping.dispatch_shipment(store, ACTOR, "S1")
    shipping.label_shipment(store, ACTOR, "S1", tracking_code="TRK1")
    with pytest.raises(ConflictError, match="still owes"):
        shipping.dispatch_shipment(store, ACTOR, "S1", on="2026-03-15")
    with pytest.raises(ConflictError, match="exceeds the balance"):
        shipping.record_payment(store, ACTOR, "S1", amount_cents=1901)
    shipping.record_payment(store, ACTOR, "S1", amount_cents=1900)
    dispatched = shipping.dispatch_shipment(store, ACTOR, "S1", on="2026-03-15")
    assert dispatched["expected_on"] == "2026-03-19"
    # Tracking codes are unique across shipments.
    finished_piece(store, "P2")
    draft_shipment(store, "S2", piece="P2")
    shipping.set_parcel(
        store,
        ACTOR,
        "S2",
        parcel_weight_grams=900,
        length_mm=200,
        width_mm=200,
        height_mm=200,
    )
    for item in shipping.get_shipment(store, "S2")["packing"]:
        shipping.check_packing(store, ACTOR, "S2", material=item["material"])
    shipping.mark_packed(store, ACTOR, "S2")
    with pytest.raises(ConflictError, match="tracking code"):
        shipping.label_shipment(store, ACTOR, "S2", tracking_code="TRK1")


def test_tracking_delivery_and_overdue():
    store = seeded()
    finished_piece(store, "P1")
    dispatched = dispatched_shipment(store)
    assert dispatched["status"] == "dispatched"
    with pytest.raises(ValidationError, match="before dispatch"):
        shipping.add_tracking(store, ACTOR, "S1", location="Depot", on="2026-03-14")
    tracked = shipping.add_tracking(
        store,
        ACTOR,
        "S1",
        location="Giza depot",
        note="sorted",
        on="2026-03-16",
    )
    assert tracked["status"] == "in_transit"
    report = shipping.in_transit_report(store, on="2026-03-21")
    assert report[0]["overdue_days"] == 2
    assert report[0]["last_location"] == "Giza depot"
    assert shipping.overdue_report(store, on="2026-03-18") == []
    assert len(shipping.overdue_report(store, on="2026-03-21")) == 1
    with pytest.raises(ValidationError, match="signed by"):
        shipping.deliver_shipment(store, ACTOR, "S1", signed_by=" ")
    delivered = shipping.deliver_shipment(
        store, ACTOR, "S1", signed_by="Buyer One", on="2026-03-21"
    )
    assert delivered["status"] == "delivered"
    with pytest.raises(TransitionError):
        shipping.add_tracking(store, ACTOR, "S1", location="Depot")
    summary = shipping.shipping_summary(store, on="2026-03-21")
    assert summary["delivered"] == 1
    assert summary["shipping_settled_cents"] == summary["shipping_charged_cents"]


def test_return_restocks_sold_ware():
    store = seeded()
    finished_piece(store, "P1", price=4000)
    sales.record_sale(store, ACTOR, piece_ref="P1", buyer="Buyer One", on="2026-03-14")
    assert pieces.get_piece(store, "P1")["status"] == "sold"
    dispatched_shipment(store)
    with pytest.raises(ValidationError, match="return reason"):
        shipping.return_shipment(store, ACTOR, "S1", reason=" ")
    returned = shipping.return_shipment(
        store, ACTOR, "S1", reason="wrong colour", on="2026-03-20"
    )
    assert returned["status"] == "returned"
    assert returned["pieces"][0]["restocked"] == 1
    piece = pieces.get_piece(store, "P1")
    assert piece["status"] == "finished"
    assert piece["sold_price_cents"] is None
    history = pieces.piece_history(store, "P1")
    assert "returned" in history[-1]["note"]
    # Restocked ware can ship again.
    draft_shipment(store, "S2", piece="P1")
    assert shipping.get_shipment(store, "S2")["piece_count"] == 1


def test_damage_claim_lifecycle():
    store = seeded()
    finished_piece(store, "P1", price=4000)
    dispatched_shipment(store)
    shipping.add_tracking(store, ACTOR, "S1", location="Depot", on="2026-03-16")
    with pytest.raises(ValidationError, match="exceeds the insured"):
        shipping.mark_damaged(store, ACTOR, "S1", claim_cents=4001, note="smashed")
    with pytest.raises(ValidationError, match="note"):
        shipping.mark_damaged(store, ACTOR, "S1", claim_cents=100, note="")
    damaged = shipping.mark_damaged(
        store,
        ACTOR,
        "S1",
        claim_cents=4000,
        note="mug arrived in shards",
        ruined_piece_ref="P1",
        on="2026-03-17",
    )
    assert damaged["claim_status"] == "filed"
    assert pieces.get_piece(store, "P1")["status"] == "broken"
    with pytest.raises(TransitionError, match="cannot become paid"):
        shipping.decide_claim(store, ACTOR, "S1", outcome="paid")
    shipping.decide_claim(store, ACTOR, "S1", outcome="approved")
    paid = shipping.decide_claim(store, ACTOR, "S1", outcome="paid")
    assert paid["claim_status"] == "paid"
    claims = shipping.claims_report(store)
    assert claims[0]["claim_cents"] == 4000
    summary = shipping.shipping_summary(store)
    assert summary["claims_paid_cents"] == 4000
    assert summary["open_claims"] == 0
    with pytest.raises(ConflictError, match="already has"):
        shipping.mark_damaged(store, ACTOR, "S1", claim_cents=10, note="again")


def test_denied_claim_can_refile_and_empty_shipment():
    store = seeded()
    finished_piece(store, "P1", price=4000)
    dispatched_shipment(store)
    shipping.deliver_shipment(store, ACTOR, "S1", signed_by="B", on="2026-03-18")
    shipping.mark_damaged(
        store, ACTOR, "S1", claim_cents=500, note="chip on rim", on="2026-03-18"
    )
    shipping.decide_claim(store, ACTOR, "S1", outcome="denied")
    refiled = shipping.mark_damaged(
        store,
        ACTOR,
        "S1",
        claim_cents=400,
        note="photos attached",
        on="2026-03-19",
    )
    assert refiled["claim_status"] == "filed"
    shipping.create_shipment(
        store, ACTOR, code="S9", member_ref="M1", recipient="Nobody"
    )
    with pytest.raises(TransitionError, match="empty"):
        shipping.mark_packed(store, ACTOR, "S9")
    with pytest.raises(TransitionError, match="empty"):
        shipping.set_parcel(
            store,
            ACTOR,
            "S9",
            parcel_weight_grams=100,
            length_mm=100,
            width_mm=100,
            height_mm=100,
        )


def test_cli_shipment(tmp_path, capsys):
    db = str(tmp_path / "studio.db")
    base = ["--db", db, "--actor", "desk"]
    assert main(base + ["init"]) == 0
    assert main(base + ["member", "add", "M1", "--name", "Maya"]) == 0
    assert (
        main(
            base
            + [
                "shipment",
                "add",
                "S1",
                "--member",
                "M1",
                "--recipient",
                "Buyer",
                "--city",
                "Cairo",
            ]
        )
        == 0
    )
    out = capsys.readouterr().out
    assert "draft" in out
    assert main(["--db", db, "--json", "shipment", "list"]) == 0
    assert '"S1"' in capsys.readouterr().out
    assert main(["--db", db, "shipment", "in-transit"]) == 0
    assert "nothing in transit" in capsys.readouterr().out
    assert main(["--db", db, "shipment", "claims"]) == 0
    assert "no damage claims" in capsys.readouterr().out
    assert main(base + ["shipment", "summary"]) == 0
    assert "shipping: 1 shipments" in capsys.readouterr().out
    assert main(["--db", db, "shipment", "pack", "S1"]) == 2
