"""Sales: consignment splits, settlement, retail and refunds."""

from __future__ import annotations

import pytest
from helpers import (
    ACTOR,
    make_store,
    seed_clay,
    seed_glaze,
    seed_glazed_piece,
    seed_member,
    seed_piece,
)

from kilnly import billing, pieces, sales
from kilnly.cli import main
from kilnly.errors import ConflictError, TransitionError, ValidationError
from kilnly.store import Store


def finished(store: Store, code: str, price_cents: int = 12000) -> dict:
    seed_glazed_piece(store, code=code)
    pieces.advance(store, ACTOR, code, "glaze-fire", on="2026-03-15")
    return pieces.advance(
        store, ACTOR, code, "finish", on="2026-03-16", price_cents=price_cents
    )


def seeded() -> Store:
    store = make_store()
    seed_member(store)
    seed_clay(store)
    seed_glaze(store)
    sales.add_venue(store, ACTOR, code="GAL", name="Riverside Gallery", commission=40.0)
    return store


def test_consignment_sale_split_and_settlement() -> None:
    store = seeded()
    finished(store, "P1")
    row = sales.consign_piece(
        store, ACTOR, piece_ref="P1", venue_ref="GAL", on="2026-03-20"
    )
    assert row["asking_cents"] == 12000
    with pytest.raises(ConflictError, match="already consigned"):
        sales.consign_piece(store, ACTOR, piece_ref="P1", venue_ref="GAL")
    with pytest.raises(ConflictError, match="out on consignment"):
        sales.record_sale(store, ACTOR, piece_ref="P1", buyer="Walk-in")
    sold = sales.sell_consigned(store, ACTOR, row["id"], on="2026-04-02")
    assert sold["commission_cents"] == 4800
    assert sold["payout_cents"] == 7200
    assert pieces.get_piece(store, "P1")["status"] == "sold"
    owed = sales.payouts_owed(store)
    assert owed[0]["maker_code"] == "M1"
    assert owed[0]["payout_cents"] == 7200
    settled = sales.settle_consignment(store, ACTOR, row["id"], on="2026-04-10")
    assert settled["settled_on"] == "2026-04-10"
    invoice = billing.get_invoice(store, settled["invoice_id"])
    assert invoice["status"] == "issued"
    assert invoice["total_cents"] == 4800
    assert sales.payouts_owed(store) == []
    with pytest.raises(TransitionError, match="already settled"):
        sales.settle_consignment(store, ACTOR, row["id"])


def test_consignment_return_lost_and_venue_close() -> None:
    store = seeded()
    finished(store, "P1")
    finished(store, "P2")
    first = sales.consign_piece(
        store, ACTOR, piece_ref="P1", venue_ref="GAL", on="2026-01-05"
    )
    second = sales.consign_piece(
        store, ACTOR, piece_ref="P2", venue_ref="GAL", on="2026-03-20"
    )
    rotation = sales.rotation_report(store, on="2026-04-20")
    assert [row["piece_code"] for row in rotation] == ["P1"]
    with pytest.raises(TransitionError, match="still consigned"):
        sales.close_venue(store, ACTOR, "GAL")
    returned = sales.return_consigned(store, ACTOR, first["id"], on="2026-04-21")
    assert returned["status"] == "returned"
    assert pieces.get_piece(store, "P1")["status"] == "finished"
    with pytest.raises(ValidationError, match="needs a note"):
        sales.lose_consigned(store, ACTOR, second["id"])
    lost = sales.lose_consigned(
        store, ACTOR, second["id"], note="dropped at the market"
    )
    assert lost["status"] == "lost"
    assert pieces.get_piece(store, "P2")["status"] == "broken"
    closed = sales.close_venue(store, ACTOR, "GAL")
    assert closed["status"] == "closed"
    finished(store, "P3")
    with pytest.raises(TransitionError, match="closed"):
        sales.consign_piece(store, ACTOR, piece_ref="P3", venue_ref="GAL")


def test_only_finished_ware_sells_or_consigns() -> None:
    store = seeded()
    seed_piece(store, code="P9")
    with pytest.raises(TransitionError, match="only finished"):
        sales.consign_piece(store, ACTOR, piece_ref="P9", venue_ref="GAL")
    with pytest.raises(TransitionError, match="only finished"):
        sales.record_sale(store, ACTOR, piece_ref="P9", buyer="Walk-in")
    with pytest.raises(ValidationError, match="commission"):
        sales.add_venue(store, ACTOR, code="BAD", name="Greedy", commission=95.0)


def test_retail_sale_discount_cut_and_refund() -> None:
    store = seeded()
    finished(store, "P1", price_cents=10000)
    with pytest.raises(ValidationError, match="discount"):
        sales.record_sale(store, ACTOR, piece_ref="P1", buyer="Ana", discount=60.0)
    sale = sales.record_sale(
        store,
        ACTOR,
        piece_ref="P1",
        buyer="Ana",
        discount=10.0,
        on="2026-03-20",
    )
    assert sale["paid_cents"] == 9000
    assert sale["studio_cut_cents"] == 900
    assert sale["maker_payout_cents"] == 8100
    assert pieces.get_piece(store, "P1")["status"] == "sold"
    refunded = sales.refund_sale(
        store, ACTOR, sale["id"], on="2026-03-25", note="hairline crack"
    )
    assert refunded["refunded_on"] == "2026-03-25"
    assert pieces.get_piece(store, "P1")["status"] == "finished"
    again = sales.record_sale(
        store, ACTOR, piece_ref="P1", buyer="Ben", on="2026-03-26"
    )
    with pytest.raises(TransitionError, match="refunds close"):
        sales.refund_sale(
            store, ACTOR, again["id"], on="2026-05-15", note="changed mind"
        )


def test_sales_summary_windows() -> None:
    store = seeded()
    finished(store, "P1", price_cents=10000)
    finished(store, "P2", price_cents=5000)
    finished(store, "P3", price_cents=8000)
    sales.record_sale(store, ACTOR, piece_ref="P1", buyer="Ana", on="2026-03-20")
    sales.record_sale(store, ACTOR, piece_ref="P2", buyer="Ben", on="2026-04-20")
    sales.consign_piece(store, ACTOR, piece_ref="P3", venue_ref="GAL", on="2026-03-21")
    summary = sales.sales_summary(store)
    assert summary["sales"] == 2
    assert summary["paid_cents"] == 15000
    assert summary["consigned_live"] == 1
    assert summary["consigned_value_cents"] == 8000
    march = sales.sales_summary(store, since="2026-03-01", until="2026-03-31")
    assert march["sales"] == 1
    assert march["by_maker"]["M1"]["paid_cents"] == 10000
    venue = sales.get_venue(store, "GAL")
    assert venue["live_pieces"] == 1


def test_sales_cli_round_trip(tmp_path, capsys) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "studio.db")
    base = ["--db", db, "--actor", "front-desk"]
    assert main(base + ["init"]) == 0
    assert (
        main(
            base
            + [
                "venue",
                "add",
                "GAL",
                "--name",
                "Riverside",
                "--commission",
                "40",
            ]
        )
        == 0
    )
    assert main(["--db", db, "venue", "list"]) == 0
    assert "40.0% commission" in capsys.readouterr().out
    assert main(["--db", db, "sale", "summary"]) == 0
    assert "0 retail sales" in capsys.readouterr().out
    assert main(["--db", db, "consignment", "payouts"]) == 0
    assert "no payouts owed" in capsys.readouterr().out
