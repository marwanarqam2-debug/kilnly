"""Commissions: deposit gate, linked ware, ready/deliver money rules."""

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

from kilnly import billing, commissions, members, pieces
from kilnly.cli import main
from kilnly.errors import ConflictError, NotFoundError, TransitionError, ValidationError
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store)
    seed_member(store, "M2", name="Omar Clay")
    seed_clay(store)
    seed_clay(store, "EARTH04", name="Earthenware", cone_min="04", cone_max="04")
    seed_glaze(store)
    return store


def quote(store: Store, code: str = "C1", **overrides: object) -> dict:
    fields: dict = {
        "member_ref": "M1",
        "client_name": "Cafe Luna",
        "description": "six speckled mugs",
        "clay_ref": "STONE6",
        "glaze_ref": "TENMOKU",
        "form": "mug",
        "quantity": 2,
        "quoted_cents": 12001,
        "food_ware": True,
        "due_on": "2026-05-01",
        "quoted_on": "2026-03-01",
    }
    fields.update(overrides)
    return commissions.add_commission(store, ACTOR, code=code, **fields)


def pay_invoice(store: Store, invoice_id: int, cents: int) -> None:
    billing.issue_invoice(store, ACTOR, invoice_id, issued_on="2026-03-02")
    billing.record_payment(
        store, ACTOR, invoice_id, amount_cents=cents, paid_on="2026-03-03"
    )


def accepted_and_started(store: Store, code: str = "C1") -> dict:
    commission = quote(store, code)
    commission = commissions.accept_commission(store, ACTOR, code, on="2026-03-02")
    pay_invoice(store, commission["deposit_invoice_id"], commission["deposit_cents"])
    return commissions.start_commission(store, ACTOR, code, on="2026-03-04")


def finish_piece(store: Store, code: str) -> None:
    seed_glazed_piece(store, code)
    pieces.advance(store, ACTOR, code, "glaze-fire", on="2026-03-12")
    pieces.advance(store, ACTOR, code, "finish", on="2026-03-13")


def test_deposit_rounds_up() -> None:
    assert commissions.deposit_for(12000) == 6000
    assert commissions.deposit_for(12001) == 6001
    with pytest.raises(ValidationError):
        commissions.deposit_for(0)


def test_quote_validation_and_compatibility() -> None:
    store = seeded()
    commission = quote(store)
    assert commission["deposit_cents"] == 6001
    assert commission["balance_cents"] == 6000
    assert commission["status"] == "quoted"
    with pytest.raises(ConflictError, match="already exists"):
        quote(store)
    with pytest.raises(ValidationError, match="quantity"):
        quote(store, "C2", quantity=0)
    with pytest.raises(ValidationError, match="before the quote"):
        quote(store, "C2", due_on="2026-02-01")
    with pytest.raises(TransitionError, match="incompatible"):
        quote(store, "C2", clay_ref="EARTH04")
    members.change_status(store, ACTOR, "M2", "suspend")
    with pytest.raises(TransitionError, match="not active"):
        quote(store, "C2", member_ref="M2")


def test_non_food_safe_glaze_refused_for_food_ware() -> None:
    store = seeded()
    seed_glaze(store, "ASH", name="Ash", food_safe=False)
    with pytest.raises(TransitionError, match="not food-safe"):
        quote(store, glaze_ref="ASH")
    ok = quote(store, "C9", glaze_ref="ASH", food_ware=False)
    assert ok["glaze_code"] == "ASH"


def test_accept_invoices_deposit_and_start_waits_for_payment() -> None:
    store = seeded()
    quote(store)
    with pytest.raises(TransitionError, match="cannot start"):
        commissions.start_commission(store, ACTOR, "C1")
    accepted = commissions.accept_commission(store, ACTOR, "C1", on="2026-03-02")
    assert accepted["deposit_state"] == "invoiced"
    with pytest.raises(TransitionError, match="cannot accept"):
        commissions.accept_commission(store, ACTOR, "C1")
    with pytest.raises(TransitionError, match="work starts when it is paid"):
        commissions.start_commission(store, ACTOR, "C1")
    pay_invoice(store, accepted["deposit_invoice_id"], accepted["deposit_cents"])
    started = commissions.start_commission(store, ACTOR, "C1", on="2026-03-04")
    assert started["status"] == "in_progress"
    assert started["deposit_state"] == "paid"


def test_link_piece_rules() -> None:
    store = seeded()
    accepted_and_started(store)
    seed_piece(store, "P1")
    seed_piece(store, "PX", member_ref="M2")
    seed_piece(store, "PY", clay_ref="EARTH04")
    linked = commissions.link_piece(store, ACTOR, "C1", piece_ref="P1", on="2026-03-05")
    assert linked["linked_count"] == 1
    with pytest.raises(ConflictError, match="belongs to"):
        commissions.link_piece(store, ACTOR, "C1", piece_ref="PX")
    with pytest.raises(ConflictError, match="commission is for"):
        commissions.link_piece(store, ACTOR, "C1", piece_ref="PY")
    with pytest.raises(ConflictError, match="already promised"):
        commissions.link_piece(store, ACTOR, "C1", piece_ref="P1")
    unlinked = commissions.unlink_piece(store, ACTOR, "C1", piece_ref="P1")
    assert unlinked["linked_count"] == 0
    with pytest.raises(NotFoundError, match="not linked"):
        commissions.unlink_piece(store, ACTOR, "C1", piece_ref="P1")


def test_ready_needs_finished_quantity_then_balance_gate() -> None:
    store = seeded()
    accepted_and_started(store)
    finish_piece(store, "P1")
    commissions.link_piece(store, ACTOR, "C1", piece_ref="P1", on="2026-03-14")
    with pytest.raises(TransitionError, match="needs 2 finished"):
        commissions.mark_ready(store, ACTOR, "C1")
    finish_piece(store, "P2")
    commissions.link_piece(store, ACTOR, "C1", piece_ref="P2", on="2026-03-14")
    ready = commissions.mark_ready(store, ACTOR, "C1", on="2026-03-15")
    assert ready["status"] == "ready"
    assert ready["balance_state"] == "invoiced"
    with pytest.raises(TransitionError, match="delivery waits"):
        commissions.deliver_commission(store, ACTOR, "C1")
    pay_invoice(store, ready["balance_invoice_id"], ready["balance_cents"])
    delivered = commissions.deliver_commission(store, ACTOR, "C1", on="2026-03-20")
    assert delivered["status"] == "delivered"
    with pytest.raises(TransitionError, match="cannot cancel"):
        commissions.cancel_commission(store, ACTOR, "C1")


def test_cancel_refund_depends_on_stage() -> None:
    store = seeded()
    quote(store, "C1")
    cancelled = commissions.cancel_commission(store, ACTOR, "C1", on="2026-03-02")
    assert cancelled["refund_cents"] == 0

    quote(store, "C2")
    accepted = commissions.accept_commission(store, ACTOR, "C2", on="2026-03-02")
    pay_invoice(store, accepted["deposit_invoice_id"], accepted["deposit_cents"])
    cancelled = commissions.cancel_commission(store, ACTOR, "C2", on="2026-03-05")
    assert cancelled["refund_cents"] == accepted["deposit_cents"]

    accepted_and_started(store, "C3")
    cancelled = commissions.cancel_commission(store, ACTOR, "C3", on="2026-03-06")
    assert cancelled["refund_cents"] == 0  # work started: deposit earned


def test_overdue_pipeline_and_workload() -> None:
    store = seeded()
    quote(store, "C1", due_on="2026-03-10")
    quote(store, "C2", due_on="2026-06-01")
    accepted = commissions.accept_commission(store, ACTOR, "C2", on="2026-03-02")
    overdue = commissions.overdue_commissions(store, on="2026-03-20")
    assert [row["code"] for row in overdue] == ["C1"]
    assert overdue[0]["days_overdue"] == 10
    report = commissions.pipeline(store, on="2026-03-20")
    assert report["live"] == 2
    assert report["overdue"] == 1
    assert report["deposits_unpaid_cents"] == accepted["deposit_cents"]
    assert report["by_status"]["quoted"]["count"] == 1
    workload = commissions.maker_workload(store, "M1", on="2026-03-20")
    assert workload["live_count"] == 2
    assert workload["pieces_owed"] == 2
    assert workload["next_due_on"] == "2026-03-10"
    assert len(commissions.list_commissions(store, status="accepted")) == 1
    with pytest.raises(ValidationError):
        commissions.list_commissions(store, status="bogus")


def test_commission_cli(tmp_path, capsys) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "studio.db")
    base = ["--db", db, "--actor", "desk"]
    assert main(base + ["init"]) == 0
    assert main(base + ["member", "add", "M1", "--name", "Maya"]) == 0
    assert (
        main(
            base
            + [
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
            base
            + [
                "commission",
                "add",
                "C1",
                "--member",
                "M1",
                "--client",
                "Cafe Luna",
                "--description",
                "mugs",
                "--clay",
                "STONE6",
                "--quantity",
                "2",
                "--quote",
                "120.00",
                "--due",
                "2026-05-01",
                "--on",
                "2026-03-01",
            ]
        )
        == 0
    )
    assert main(base + ["commission", "accept", "C1", "--on", "2026-03-02"]) == 0
    assert main(base + ["commission", "list"]) == 0
    assert main(base + ["commission", "pipeline", "--on", "2026-03-10"]) == 0
    assert main(base + ["commission", "workload", "--member", "M1"]) == 0
    assert main(base + ["commission", "overdue", "--on", "2026-06-01"]) == 0
    assert main(base + ["commission", "cancel", "C1", "--on", "2026-03-05"]) == 0
    out = capsys.readouterr().out
    assert "Cafe Luna" in out
    assert "pipeline" in out
