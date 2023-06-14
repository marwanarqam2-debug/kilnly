"""Returns: windows, condition routing, exchanges, warranty."""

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

from kilnly import billing, giftcards, pieces, returns, sales
from kilnly.cli import main
from kilnly.errors import ConflictError, TransitionError, ValidationError
from kilnly.store import Store


def finished(store: Store, code: str, price_cents: int = 10000) -> dict:
    seed_glazed_piece(store, code=code)
    pieces.advance(store, ACTOR, code, "glaze-fire", on="2026-03-15")
    return pieces.advance(
        store, ACTOR, code, "finish", on="2026-03-16", price_cents=price_cents
    )


def seeded() -> Store:
    store = make_store()
    seed_member(store)
    seed_member(store, "M2", name="Buyer Member")
    seed_clay(store)
    seed_glaze(store)
    sales.add_venue(store, ACTOR, code="GAL", name="Riverside Gallery", commission=40.0)
    return store


def sold(store: Store, code: str = "P1", price: int = 10000, **kw: object) -> dict:
    finished(store, code, price_cents=price)
    fields: dict = {"piece_ref": code, "buyer": "Walk-in", "on": "2026-03-20"}
    fields.update(kw)
    return sales.record_sale(store, ACTOR, **fields)


def open_ret(store: Store, sale: dict, code: str = "R1", **kw: object) -> dict:
    fields: dict = {"sale_id": sale["id"], "on": "2026-03-27"}
    fields.update(kw)
    return returns.open_return(store, ACTOR, code=code, **fields)


def test_refund_window_fee_and_reshelve() -> None:
    store = seeded()
    sale = sold(store)
    row = open_ret(store, sale)
    assert row["restocking_tenths"] == 100
    assert row["expected_refund_cents"] == 9000
    with pytest.raises(ConflictError, match="live return"):
        open_ret(store, sale, "R2")
    with pytest.raises(ConflictError, match="live return"):
        sales.refund_sale(store, ACTOR, sale["id"], note="direct")
    with pytest.raises(TransitionError, match="no condition"):
        returns.settle_return(store, ACTOR, "R1", on="2026-03-28")
    returns.assess_return(store, ACTOR, "R1", condition="resalable")
    settled = returns.settle_return(store, ACTOR, "R1", on="2026-03-28")
    assert settled["refund_cents"] == 9000
    assert settled["fee_cents"] == 1000
    piece = pieces.get_piece(store, "P1")
    assert piece["status"] == "finished"
    assert piece["price_cents"] == 10000
    assert sales.get_sale(store, sale["id"])["refunded_on"] == "2026-03-28"
    with pytest.raises(TransitionError, match="already refunded"):
        open_ret(store, sale, "R3")
    with pytest.raises(TransitionError, match="cannot settle"):
        returns.settle_return(store, ACTOR, "R1")


def test_late_return_and_wrong_reasons_refused() -> None:
    store = seeded()
    sale = sold(store)
    with pytest.raises(TransitionError, match="window closes after 30"):
        open_ret(store, sale, on="2026-05-01")
    with pytest.raises(ValidationError, match="warranty reason"):
        open_ret(store, sale, kind="warranty", reason="changed_mind")
    with pytest.raises(ValidationError, match="refund reason"):
        open_ret(store, sale, reason="crazing")
    with pytest.raises(ValidationError, match="restocking"):
        open_ret(store, sale, restocking=60.0)
    with pytest.raises(ValidationError, match="before the sale"):
        open_ret(store, sale, on="2026-03-01")


def test_seconds_markdown_and_damaged_broken() -> None:
    store = seeded()
    sale = sold(store, "P1")
    open_ret(store, sale, "R1", reason="defect")
    assert returns.get_return(store, "R1")["restocking_tenths"] == 0
    returns.assess_return(store, ACTOR, "R1", condition="seconds")
    settled = returns.settle_return(store, ACTOR, "R1", on="2026-03-28")
    assert settled["refund_cents"] == 10000
    piece = pieces.get_piece(store, "P1")
    assert piece["status"] == "finished"
    assert piece["price_cents"] == 6000
    sale2 = sold(store, "P2")
    open_ret(store, sale2, "R2")
    returns.assess_return(store, ACTOR, "R2", condition="damaged")
    returns.settle_return(store, ACTOR, "R2", on="2026-03-28")
    assert pieces.get_piece(store, "P2")["status"] == "broken"


def test_refund_to_gift_card_and_studio_credit() -> None:
    store = seeded()
    giftcards.issue_card(
        store, ACTOR, code="GC1", amount_cents=10000, issued_on="2026-03-01"
    )
    sale = sold(store, "P1")
    open_ret(store, sale, "R1", restocking=0.0)
    returns.assess_return(store, ACTOR, "R1", condition="resalable")
    with pytest.raises(ValidationError, match="needs the card"):
        returns.settle_return(
            store, ACTOR, "R1", refund_method="gift_card", on="2026-03-28"
        )
    # The card is still full, so a refund onto it would breach the cap.
    with pytest.raises(ConflictError, match="above its issued"):
        returns.settle_return(
            store,
            ACTOR,
            "R1",
            refund_method="gift_card",
            gift_card_ref="GC1",
            on="2026-03-28",
        )
    settled = returns.settle_return(
        store,
        ACTOR,
        "R1",
        refund_method="studio_credit",
        on="2026-03-28",
    )
    assert settled["gift_card_code"] == "RET-R1"
    card = giftcards.get_card(store, "RET-R1", on="2026-03-28")
    assert card["balance_cents"] == 10000
    assert card["recipient"] == "Walk-in"


def test_exchange_charge_invoiced_once_to_member_buyer() -> None:
    store = seeded()
    sale = sold(store, "P1", price=10000)
    finished(store, "P2", price_cents=14000)
    open_ret(
        store,
        sale,
        "R1",
        kind="exchange",
        reason="wrong_size",
        buyer_member_ref="M2",
    )
    returns.assess_return(store, ACTOR, "R1", condition="resalable")
    settled = returns.settle_return(
        store, ACTOR, "R1", exchange_piece_ref="P2", on="2026-03-28"
    )
    # 14000 replacement less 9000 value back (10% restocking).
    assert settled["difference_cents"] == 5000
    assert settled["exchange_piece_code"] == "P2"
    invoice = billing.charge_invoice(store, "return_exchange_difference", settled["id"])
    assert invoice is not None
    assert invoice["member_code"] == "M2"
    assert invoice["total_cents"] == 5000
    assert pieces.get_piece(store, "P1")["status"] == "finished"
    assert pieces.get_piece(store, "P2")["status"] == "sold"
    assert sales.get_sale(store, sale["id"])["refunded_on"] == "2026-03-28"


def test_exchange_credit_and_availability_block() -> None:
    store = seeded()
    sale = sold(store, "P1", price=10000)
    finished(store, "P2", price_cents=6000)
    finished(store, "P3", price_cents=6000)
    sales.consign_piece(store, ACTOR, piece_ref="P3", venue_ref="GAL", on="2026-03-21")
    open_ret(store, sale, "R1", kind="exchange", restocking=0.0)
    returns.assess_return(store, ACTOR, "R1", condition="resalable")
    with pytest.raises(ConflictError, match="out on consignment"):
        returns.settle_return(
            store, ACTOR, "R1", exchange_piece_ref="P3", on="2026-03-28"
        )
    # Failed settlement rolled back: return still open, P1 still sold.
    assert returns.get_return(store, "R1")["status"] == "open"
    assert pieces.get_piece(store, "P1")["status"] == "sold"
    settled = returns.settle_return(
        store, ACTOR, "R1", exchange_piece_ref="P2", on="2026-03-28"
    )
    assert settled["difference_cents"] == -4000
    assert settled["credit_cents"] == 4000
    assert settled["invoice_id"] is None


def test_warranty_repair_replace_and_refund() -> None:
    store = seeded()
    sale = sold(store, "P1")
    row = open_ret(
        store,
        sale,
        "W1",
        kind="warranty",
        reason="crazing",
        on="2026-11-20",
    )
    assert row["restocking_tenths"] == 0
    returns.assess_return(store, ACTOR, "W1", condition="seconds")
    with pytest.raises(ValidationError, match="records its cost"):
        returns.settle_return(store, ACTOR, "W1", outcome="repair", on="2026-11-25")
    settled = returns.settle_return(
        store,
        ACTOR,
        "W1",
        outcome="repair",
        repair_cost_cents=2500,
        on="2026-11-25",
    )
    assert settled["warranty_outcome"] == "repair"
    assert pieces.get_piece(store, "P1")["status"] == "sold"
    assert sales.get_sale(store, sale["id"])["refunded_on"] is None
    # A second, later defect on the same sale can still claim.
    finished(store, "P2", price_cents=12000)
    open_ret(store, sale, "W2", kind="warranty", reason="dunting", on="2027-01-10")
    returns.assess_return(store, ACTOR, "W2", condition="damaged")
    settled = returns.settle_return(
        store,
        ACTOR,
        "W2",
        outcome="replace",
        exchange_piece_ref="P2",
        on="2027-01-12",
    )
    assert settled["exchange_piece_code"] == "P2"
    assert pieces.get_piece(store, "P1")["status"] == "broken"
    assert pieces.get_piece(store, "P2")["status"] == "sold"
    new_sale = sales.get_sale(store, settled["exchange_sale_id"])
    assert new_sale["paid_cents"] == 10000
    sale3 = sold(store, "P3", price=8000)
    open_ret(
        store, sale3, "W3", kind="warranty", reason="glaze_peeling", on="2026-12-01"
    )
    returns.assess_return(store, ACTOR, "W3", condition="damaged")
    settled = returns.settle_return(
        store, ACTOR, "W3", outcome="refund", on="2026-12-03"
    )
    assert settled["refund_cents"] == 8000
    assert settled["fee_cents"] == 0
    outcomes = returns.warranty_outcomes(store)
    assert {(o["reason"], o["outcome"]) for o in outcomes} == {
        ("crazing", "repair"),
        ("dunting", "replace"),
        ("glaze_peeling", "refund"),
    }


def test_warranty_window_and_reject_withdraw() -> None:
    store = seeded()
    sale = sold(store, "P1")
    with pytest.raises(TransitionError, match="window closes after 365"):
        open_ret(store, sale, kind="warranty", reason="crazing", on="2027-04-01")
    open_ret(store, sale, "R1")
    rejected = returns.reject_return(
        store, ACTOR, "R1", reason="chip from misuse", on="2026-03-29"
    )
    assert rejected["status"] == "rejected"
    assert pieces.get_piece(store, "P1")["status"] == "sold"
    open_ret(store, sale, "R2", on="2026-03-30")
    withdrawn = returns.withdraw_return(store, ACTOR, "R2", note="kept it")
    assert withdrawn["status"] == "withdrawn"
    with pytest.raises(TransitionError, match="only an open"):
        returns.reject_return(store, ACTOR, "R2", reason="again")


def test_reports_liability_by_reason_summary() -> None:
    store = seeded()
    sale = sold(store, "P1")
    open_ret(store, sale, "R1", reason="gift")
    liability = returns.open_liability(store, on="2026-04-20")
    assert liability[0]["expected_refund_cents"] == 9000
    assert liability[0]["ageing"] is True
    returns.assess_return(store, ACTOR, "R1", condition="resalable")
    returns.settle_return(store, ACTOR, "R1", on="2026-04-21")
    by_reason = returns.returns_by_reason(store)
    assert by_reason[0]["reason"] == "gift"
    assert by_reason[0]["refund_cents"] == 9000
    summary = returns.returns_summary(store, on="2026-04-21")
    assert summary["refunded_cents"] == 9000
    assert summary["restocking_fees_cents"] == 1000
    assert summary["open_returns"] == 0
    assert summary["by_kind"] == {"refund": 1}


def test_cli_return_flow(tmp_path: object, capsys: object) -> None:
    db = str(tmp_path / "k.db")  # type: ignore[operator]
    base = ["--db", db, "--actor", "tester"]
    assert main(base + ["init"]) == 0
    store = Store(db)
    seed_member(store)
    seed_clay(store)
    seed_glaze(store)
    sale = sold(store, "P1")
    store.close()
    assert (
        main(
            base
            + [
                "return",
                "open",
                "R1",
                "--sale",
                str(sale["id"]),
                "--on",
                "2026-03-27",
            ]
        )
        == 0
    )
    assert (
        main(
            base
            + [
                "return",
                "assess",
                "R1",
                "--condition",
                "resalable",
            ]
        )
        == 0
    )
    assert main(base + ["--json", "return", "settle", "R1", "--on", "2026-03-28"]) == 0
    out = capsys.readouterr().out  # type: ignore[attr-defined]
    assert '"refund_cents": 9000' in out
    assert main(["--db", db, "return", "summary"]) == 0
    assert main(["--db", db, "return", "list"]) == 0
    assert main(["--db", db, "return", "liability"]) == 0
    assert main(["--db", db, "return", "by-reason"]) == 0
    assert main(["--db", db, "return", "warranty"]) == 0
    assert main(["--db", db, "return", "show", "R1"]) == 0
