"""Studio valuation: assets from records, liabilities held for others."""

from __future__ import annotations

from helpers import (
    ACTOR,
    make_store,
    seed_clay,
    seed_glaze,
    seed_glazed_piece,
    seed_member,
)

from kilnly import billing, digest, giftcards, materials, pieces
from kilnly.cli import main
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store)
    seed_clay(store, price_cents_per_kg=200)
    seed_glaze(store)
    return store


def test_valuation_assets_and_liabilities() -> None:
    store = seeded()
    seed_glazed_piece(store, code="P1")
    pieces.advance(store, ACTOR, "P1", "glaze-fire", on="2026-03-15")
    pieces.advance(store, ACTOR, "P1", "finish", on="2026-03-16", price_cents=12000)
    seed_glazed_piece(store, code="P2")  # work in progress
    materials.add_material(
        store, ACTOR, code="ASH", name="Wood ash", kind="glaze_ingredient"
    )
    materials.move_stock(
        store,
        ACTOR,
        "ASH",
        kind="purchase",
        grams=10000,
        unit_cost_cents_per_kg=500,
        on="2026-03-01",
    )
    invoice = billing.create_invoice(store, ACTOR, member_ref="M1")
    billing.add_line(
        store,
        ACTOR,
        invoice_id=int(invoice["id"]),
        description="fees",
        amount_cents=8000,
    )
    billing.issue_invoice(
        store, ACTOR, int(invoice["id"]), issued_on="2026-03-20", terms_days=14
    )
    giftcards.issue_card(
        store,
        ACTOR,
        code="GC1",
        amount_cents=5000,
        issued_on="2026-03-01",
        expires_on="2027-03-01",
    )
    report = digest.studio_valuation(store, on="2026-04-06")
    assert report["assets"]["materials_cents"] == 5000
    assert report["assets"]["finished_ware_cents"] == 12000
    assert report["assets"]["receivables_cents"] == 8000
    assert report["finished_ware"]["pieces"] == 1
    assert report["finished_ware"]["unpriced_pieces"] == 0
    assert report["work_in_progress"]["pieces"] == 1
    assert report["liabilities"]["gift_cards_cents"] == 5000
    assert report["total_assets_cents"] == sum(report["assets"].values())
    assert report["net_position_cents"] == (
        report["total_assets_cents"] - report["total_liabilities_cents"]
    )
    assert report["verdict"] == "net_positive"
    assert any("cost sheet" in w for w in report["warnings"])


def test_valuation_empty_and_cli(tmp_path, capsys) -> None:  # type: ignore[no-untyped-def]
    store = seeded()
    report = digest.studio_valuation(store, on="2026-04-06")
    assert report["total_assets_cents"] == 0
    assert report["verdict"] == "empty"
    db = str(tmp_path / "k.db")
    assert main(["--db", db, "valuation", "--on", "2026-04-06"]) == 0
    assert "valuation" in capsys.readouterr().out.lower()
