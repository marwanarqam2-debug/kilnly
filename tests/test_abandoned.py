"""Abandoned ware: idle gate, notices, claim/storage, disposal."""

from __future__ import annotations

import pytest
from helpers import (
    ACTOR,
    make_store,
    seed_clay,
    seed_drying_piece,
    seed_glaze,
    seed_glazed_piece,
    seed_member,
    seed_piece,
)

from kilnly import abandoned, billing, pieces
from kilnly.cli import main
from kilnly.errors import ConflictError, TransitionError, ValidationError
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store, "M1", name="Maya")
    seed_member(store, "M2", name="Omar")
    seed_clay(store)
    seed_glaze(store)
    return store


def finished(store: Store, code: str = "P1", member: str = "M1") -> dict:
    seed_glazed_piece(store, code=code, member_ref=member)
    pieces.advance(store, ACTOR, code, "glaze-fire", on="2026-03-14")
    return pieces.advance(
        store, ACTOR, code, "finish", on="2026-03-16", price_cents=8000
    )


def open_case(store: Store, code: str = "A1", piece: str = "P1", **kw: object) -> dict:
    fields: dict = {"on": "2026-06-01"}
    fields.update(kw)
    return abandoned.open_case(store, ACTOR, code=code, piece_ref=piece, **fields)


def test_open_requires_idle_in_studio_ware() -> None:
    store = seeded()
    seed_drying_piece(store, code="P1")  # last touched 2026-03-02
    with pytest.raises(TransitionError, match="sit idle"):
        abandoned.open_case(store, ACTOR, code="A1", piece_ref="P1", on="2026-03-20")
    case = open_case(store)
    assert case["status"] == "open"
    assert case["deadline_on"] == "2026-08-30"
    assert case["last_activity_on"] == "2026-03-02"
    with pytest.raises(ConflictError, match="already has live case"):
        open_case(store, code="A2")
    with pytest.raises(ValidationError, match="grace days"):
        open_case(store, code="A3", grace_days=10)
    # Sold ware is gone, not abandoned.
    finished(store, code="P2", member="M2")
    pieces.advance(store, ACTOR, "P2", "sell", on="2026-03-20", buyer="Ana")
    with pytest.raises(TransitionError, match="still in the studio"):
        abandoned.open_case(store, ACTOR, code="A4", piece_ref="P2", on="2026-06-01")


def test_candidates_scan() -> None:
    store = seeded()
    seed_drying_piece(store, code="P1")
    seed_piece(store, code="P2", member_ref="M2", thrown_on="2026-05-25")
    rows = abandoned.candidates(store, on="2026-06-01")
    assert [r["piece_code"] for r in rows] == ["P1"]
    assert rows[0]["idle_days"] == 91
    open_case(store)
    assert abandoned.candidates(store, on="2026-06-01") == []


def test_notice_cadence_and_final_deadline() -> None:
    store = seeded()
    finished(store)
    case = open_case(store, grace_days=30)
    assert case["deadline_on"] == "2026-07-01"
    case = abandoned.send_notice(store, ACTOR, "A1", on="2026-06-01")
    assert case["notices_sent"] == 1
    with pytest.raises(TransitionError, match="14 days apart"):
        abandoned.send_notice(store, ACTOR, "A1", on="2026-06-10")
    abandoned.send_notice(store, ACTOR, "A1", channel="letter", on="2026-06-15")
    case = abandoned.send_notice(store, ACTOR, "A1", on="2026-06-29")
    assert case["notices_sent"] == 3
    # Final notice pushes the deadline to 21 days after it.
    assert case["deadline_on"] == "2026-07-20"
    with pytest.raises(TransitionError, match="all 3 notices"):
        abandoned.send_notice(store, ACTOR, "A1", on="2026-07-20")
    with pytest.raises(ValidationError, match="notice channel"):
        abandoned.send_notice(store, ACTOR, "A1", channel="smoke-signal")


def test_claim_storage_invoice_and_collect() -> None:
    store = seeded()
    finished(store)
    open_case(store)  # opened 2026-06-01, 50c/day
    with pytest.raises(ConflictError, match="only the owner"):
        abandoned.claim_case(store, ACTOR, "A1", member_ref="M2", on="2026-06-21")
    case = abandoned.claim_case(store, ACTOR, "A1", member_ref="M1", on="2026-06-21")
    assert case["status"] == "claim_pending"
    assert case["storage_fee_cents"] == 20 * 50
    assert case["invoice_state"] == "invoiced"
    with pytest.raises(TransitionError, match="released when it is paid"):
        abandoned.collect_case(store, ACTOR, "A1", on="2026-06-21")
    billing.record_payment(
        store,
        ACTOR,
        int(case["invoice_id"]),
        amount_cents=1000,
        method="card",
        paid_on="2026-06-22",
    )
    case = abandoned.collect_case(store, ACTOR, "A1", on="2026-06-22")
    assert case["status"] == "claimed"
    assert pieces.get_piece(store, "P1")["status"] == "finished"


def test_unpaid_claim_lapses_and_reclaim_keeps_invoice() -> None:
    store = seeded()
    finished(store)
    open_case(store)
    case = abandoned.claim_case(store, ACTOR, "A1", member_ref="M1", on="2026-06-11")
    assert case["storage_fee_cents"] == 500
    with pytest.raises(TransitionError, match="days to pay"):
        abandoned.withdraw_claim(store, ACTOR, "A1", on="2026-06-20")
    case = abandoned.withdraw_claim(store, ACTOR, "A1", on="2026-06-26")
    assert case["status"] == "open"
    # Re-claiming later does not re-invoice or grow the fee.
    case = abandoned.claim_case(store, ACTOR, "A1", member_ref="M1", on="2026-07-01")
    assert case["storage_fee_cents"] == 500
    invoices = billing.list_invoices(store, member_ref="M1")
    assert len(invoices) == 1


def test_storage_fee_is_capped() -> None:
    store = seeded()
    finished(store)
    case = open_case(store, daily_fee_cents=500)
    assert abandoned.storage_fee_cents(case, abandoned.parse_date("2027-06-01")) == 2500


def test_disposal_gates_and_methods() -> None:
    store = seeded()
    seed_drying_piece(store, code="P1")
    finished(store, code="P2", member="M2")
    open_case(store, code="A1", piece="P1", grace_days=30)
    open_case(store, code="A2", piece="P2", grace_days=30)
    with pytest.raises(TransitionError, match="at least 2"):
        abandoned.dispose_case(store, ACTOR, "A1", method="reclaim", on="2026-08-01")
    for code in ("A1", "A2"):
        abandoned.send_notice(store, ACTOR, code, on="2026-06-01")
        abandoned.send_notice(store, ACTOR, code, on="2026-06-15")
    with pytest.raises(TransitionError, match="has until"):
        abandoned.dispose_case(store, ACTOR, "A1", method="reclaim", on="2026-07-01")
    with pytest.raises(TransitionError, match="cannot be donated"):
        abandoned.dispose_case(store, ACTOR, "A1", method="donate", on="2026-07-02")
    case = abandoned.dispose_case(store, ACTOR, "A1", method="reclaim", on="2026-07-02")
    assert case["status"] == "disposed"
    assert pieces.get_piece(store, "P1")["status"] == "reclaimed"
    with pytest.raises(TransitionError, match="only unfired"):
        abandoned.dispose_case(store, ACTOR, "A2", method="reclaim", on="2026-07-02")
    case = abandoned.dispose_case(
        store,
        ACTOR,
        "A2",
        method="studio_sale",
        on="2026-07-02",
        proceeds_cents=4500,
    )
    assert case["proceeds_cents"] == 4500
    assert pieces.get_piece(store, "P2")["status"] == "sold"
    summary = abandoned.abandoned_summary(store, on="2026-07-03")
    assert summary["proceeds_owed_cents"] == 4500
    assert summary["by_status"] == {"disposed": 2}


def test_withdraw_and_summary_reports() -> None:
    store = seeded()
    finished(store)
    open_case(store, grace_days=30)
    summary = abandoned.abandoned_summary(store, on="2026-06-01")
    assert summary["due_notice"] == ["A1"]
    assert summary["ready_to_dispose"] == []
    with pytest.raises(ValidationError, match="withdrawal reason"):
        abandoned.withdraw_case(store, ACTOR, "A1", reason=" ")
    case = abandoned.withdraw_case(
        store, ACTOR, "A1", reason="owner found", on="2026-06-02"
    )
    assert case["status"] == "withdrawn"
    assert abandoned.list_cases(store, status="withdrawn")[0]["code"] == "A1"
    assert abandoned.list_cases(store, member_ref="M1")[0]["code"] == "A1"


def test_cli_lifecycle(tmp_path: object, capsys: pytest.CaptureFixture[str]) -> None:
    db = str(tmp_path / "kilnly.db")  # type: ignore[operator]
    base = ["--db", db, "--actor", "tester"]
    assert main(base + ["init"]) == 0
    assert (
        main(base + ["member", "add", "M1", "--name", "Maya", "--joined", "2026-01-05"])
        == 0
    )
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
                "piece",
                "add",
                "P1",
                "--member",
                "M1",
                "--clay",
                "STONE6",
                "--on",
                "2026-03-01",
            ]
        )
        == 0
    )
    assert main(base + ["abandoned", "candidates", "--on", "2026-06-01"]) == 0
    assert "P1" in capsys.readouterr().out
    assert (
        main(base + ["abandoned", "open", "A1", "--piece", "P1", "--on", "2026-06-01"])
        == 0
    )
    assert main(base + ["abandoned", "notice", "A1", "--on", "2026-06-01"]) == 0
    assert main(base + ["abandoned", "show", "A1"]) == 0
    assert "notices 1/3" in capsys.readouterr().out
    assert main(base + ["abandoned", "list"]) == 0
    assert main(base + ["abandoned", "summary", "--on", "2026-06-20"]) == 0
    assert "due a notice: A1" in capsys.readouterr().out
    assert main(base + ["--json", "abandoned", "show", "A1"]) == 0
