"""Damage claim tests: evidence checks, cause shares, settlement."""

from __future__ import annotations

import pytest
from helpers import (
    ACTOR,
    make_store,
    seed_bisque_schedule,
    seed_clay,
    seed_drying_piece,
    seed_kiln,
    seed_member,
    seed_piece,
)

from kilnly import claims, firings, giftcards, loads, pieces
from kilnly.cli import main
from kilnly.errors import ConflictError, TransitionError, ValidationError
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store)
    seed_clay(store)
    return store


def broken_piece(store: Store, code: str = "P1", price: int = 12000) -> dict:
    seed_piece(store, code=code, price_cents=price)
    return pieces.advance(
        store, ACTOR, code, "break", on="2026-04-10", note="shelf collapsed"
    )


def file(store: Store, code: str = "CLM1", **overrides: object) -> dict:
    fields: dict = {
        "piece_ref": "P1",
        "cause": "studio_fault",
        "description": "shelf collapsed onto the piece",
        "on": "2026-04-12",
    }
    fields.update(overrides)
    return claims.file_claim(store, ACTOR, code=code, **fields)


def test_payout_shares_by_cause() -> None:
    assert claims.payout_for(10000, "studio_fault", 100) == {
        "share_cents": 10000,
        "deductible_cents": 1000,
        "payout_cents": 9000,
    }
    assert claims.payout_for(10000, "unknown", 100)["payout_cents"] == 4500
    assert claims.payout_for(10000, "member_fault", 100)["payout_cents"] == 0
    # Deductible rounds up to the cent.
    assert claims.payout_for(333, "kiln_fault", 100)["deductible_cents"] == 34


def test_file_defaults_declared_to_shelf_price() -> None:
    store = seeded()
    broken_piece(store)
    claim = file(store)
    assert claim["declared_cents"] == 12000
    assert claim["status"] == "filed"
    assert claim["member_code"] == "M1"
    with pytest.raises(ConflictError, match="already has live claim"):
        file(store, "CLM2")


def test_claim_needs_damage_and_window() -> None:
    store = seeded()
    seed_piece(store, code="P1", price_cents=5000)
    with pytest.raises(TransitionError, match="needs a broken piece"):
        file(store)
    pieces.advance(store, ACTOR, "P1", "break", on="2026-04-10")
    with pytest.raises(TransitionError, match="too late"):
        file(store, on="2026-05-20")
    with pytest.raises(ValidationError, match="before the damage"):
        file(store, on="2026-04-01")


def test_approve_caps_assessment_and_member_fault_denied() -> None:
    store = seeded()
    broken_piece(store)
    file(store)
    with pytest.raises(ValidationError, match="no more than the declared"):
        claims.approve_claim(
            store, ACTOR, "CLM1", assessed_cents=12001, on="2026-04-15"
        )
    with pytest.raises(ValidationError, match="capped at 25%"):
        claims.approve_claim(store, ACTOR, "CLM1", deductible=30)
    approved = claims.approve_claim(
        store,
        ACTOR,
        "CLM1",
        assessed_cents=10000,
        deductible=10,
        on="2026-04-15",
    )
    assert approved["payout_cents"] == 9000

    broken_piece(store, "P2")
    file(
        store,
        "CLM2",
        piece_ref="P2",
        cause="member_fault",
        description="walls too thick, dried unevenly",
    )
    with pytest.raises(ConflictError, match="deny it"):
        claims.approve_claim(store, ACTOR, "CLM2", on="2026-04-15")
    denied = claims.deny_claim(
        store,
        ACTOR,
        "CLM2",
        reason="maker's drying fault",
        on="2026-04-16",
    )
    assert denied["status"] == "denied"
    with pytest.raises(TransitionError, match="cannot settle a denied"):
        claims.settle_claim(store, ACTOR, "CLM2")


def test_settle_credit_issues_card_once() -> None:
    store = seeded()
    broken_piece(store)
    file(store)
    claims.review_claim(store, ACTOR, "CLM1", on="2026-04-13")
    claims.approve_claim(store, ACTOR, "CLM1", on="2026-04-15")
    settled = claims.settle_claim(
        store, ACTOR, "CLM1", method="credit", on="2026-04-16"
    )
    assert settled["status"] == "settled"
    assert settled["credit_card_code"] == "CLAIM-CLM1"
    card = giftcards.get_card(store, "CLAIM-CLM1")
    assert card["balance_cents"] == 10800  # 12000 less 10% deductible
    with pytest.raises(TransitionError, match="cannot settle a settled"):
        claims.settle_claim(store, ACTOR, "CLM1", on="2026-04-17")


def test_firing_and_fault_evidence_checked() -> None:
    store = seeded()
    seed_kiln(store)
    seed_bisque_schedule(store)
    seed_drying_piece(store, code="P1", price_cents=8000)
    seed_piece(store, code="P2", price_cents=8000)
    loads.add_load(store, ACTOR, code="L1", kiln_ref="K1", schedule_ref="BISQUE04")
    loads.add_piece(store, ACTOR, "L1", piece_ref="P1", on="2026-03-06")
    loads.mark_ready(store, ACTOR, "L1")
    firings.start_firing(
        store, ACTOR, code="F1", load_ref="L1", started_on="2026-03-07"
    )
    firings.begin_cooling(store, ACTOR, "F1")
    firing = firings.add_fault(
        store,
        ACTOR,
        "F1",
        kind="cracking",
        severity="ruined",
        piece_ref="P1",
        on="2026-03-08",
    )
    fault_id = firing["faults"][0]["id"]
    # P2 was never in the firing.
    pieces.advance(store, ACTOR, "P2", "break", on="2026-03-08")
    with pytest.raises(ConflictError, match="was not in firing"):
        claims.file_claim(
            store,
            ACTOR,
            code="CLMX",
            piece_ref="P2",
            firing_ref="F1",
            description="broke in the firing",
            on="2026-03-09",
        )
    with pytest.raises(ConflictError, match="not recorded against"):
        claims.file_claim(
            store,
            ACTOR,
            code="CLMY",
            piece_ref="P2",
            fault_id=fault_id,
            description="cracked",
            on="2026-03-09",
        )
    # The ruined fault alone is enough damage evidence for P1.
    claim = claims.file_claim(
        store,
        ACTOR,
        code="CLM1",
        piece_ref="P1",
        firing_ref="F1",
        fault_id=fault_id,
        cause="kiln_fault",
        description="cracked through in bisque",
        on="2026-03-09",
    )
    assert claim["firing_code"] == "F1"
    assert claim["declared_cents"] == 8000


def test_withdraw_ageing_summary_and_cli(tmp_path) -> None:
    store = seeded()
    broken_piece(store)
    file(store)
    ageing = claims.ageing(store, on="2026-05-01")
    assert ageing[0]["age_days"] == 19
    summary = claims.claim_summary(store, on="2026-05-01")
    assert summary["open_exposure_cents"] == 12000
    assert summary["ageing"] == 1
    withdrawn = claims.withdraw_claim(
        store, ACTOR, "CLM1", note="maker withdrew", on="2026-05-02"
    )
    assert withdrawn["status"] == "withdrawn"
    # Withdrawal frees the piece for a fresh claim.
    assert file(store, "CLM2", on="2026-04-20")["status"] == "filed"

    db = str(tmp_path / "claims.db")
    assert main(["--db", db, "init"]) == 0
    assert main(["--db", db, "--json", "claim", "summary"]) == 0
    assert main(["--db", db, "claim", "list"]) == 0
