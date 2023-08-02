"""Provenance: issue gates, chain, loans, appraisal, revoke, verify."""

from __future__ import annotations

import pytest
from helpers import ACTOR, make_store, seed_clay, seed_glaze, seed_member

from kilnly import billing, pieces, provenance
from kilnly.cli import main
from kilnly.errors import ConflictError, TransitionError, ValidationError
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store, "M1", name="Maya Potter")
    seed_member(store, "BUYER", name="Bea Buyer")
    seed_clay(store)
    seed_glaze(store)
    return store


def finished(store: Store, code: str = "P1") -> dict:
    pieces.add_piece(
        store,
        ACTOR,
        code=code,
        member_ref="M1",
        clay_ref="STONE6",
        thrown_on="2026-03-01",
    )
    pieces.advance(store, ACTOR, code, "trim", on="2026-03-02")
    pieces.advance(store, ACTOR, code, "dry", on="2026-03-02")
    pieces.advance(store, ACTOR, code, "bisque", on="2026-03-10")
    pieces.advance(store, ACTOR, code, "glaze", glaze_ref="TENMOKU", on="2026-03-11")
    pieces.advance(store, ACTOR, code, "glaze-fire", on="2026-03-15")
    return pieces.advance(store, ACTOR, code, "finish", on="2026-03-16")


def opened(store: Store, code: str = "PR1", **kw: object) -> dict:
    fields: dict = {
        "piece_ref": "P1",
        "title": "Speckled mug",
        "makers_mark": "MP spiral",
        "photos": 3,
        "on": "2026-03-20",
    }
    fields.update(kw)
    return provenance.open_record(store, ACTOR, code=code, **fields)


def issued(store: Store) -> dict:
    finished(store)
    opened(store)
    return provenance.issue_certificate(store, ACTOR, "PR1", on="2026-03-21")


def test_open_gates_and_snapshot() -> None:
    store = seeded()
    pieces.add_piece(
        store,
        ACTOR,
        code="GREEN",
        member_ref="M1",
        clay_ref="STONE6",
        thrown_on="2026-03-01",
    )
    with pytest.raises(TransitionError, match="finished or sold"):
        provenance.open_record(
            store, ACTOR, code="PR0", piece_ref="GREEN", title="Too soon"
        )
    finished(store)
    row = opened(store)
    assert row["status"] == "draft"
    assert row["clay_snapshot"] == "STONE6"
    assert row["glaze_snapshot"] == "TENMOKU"
    assert row["owner_name"] == "Maya Potter"
    with pytest.raises(ConflictError, match="already has provenance"):
        opened(store, "PR2")
    with pytest.raises(ValidationError, match="series code"):
        provenance.open_record(
            store,
            ACTOR,
            code="PR3",
            piece_ref="GREEN",
            title="Edition",
            edition_number=1,
            edition_size=10,
        )


def test_issue_gates_and_edition_uniqueness() -> None:
    store = seeded()
    finished(store)
    finished(store, "P2")
    opened(store, photos=1, makers_mark="")
    with pytest.raises(ValidationError, match="maker's mark"):
        provenance.issue_certificate(store, ACTOR, "PR1", on="2026-03-21")
    with pytest.raises(ValidationError, match="photographs"):
        provenance.issue_certificate(
            store, ACTOR, "PR1", makers_mark="MP", on="2026-03-21"
        )
    provenance.add_photos(store, ACTOR, "PR1", count=2)
    row = provenance.issue_certificate(
        store, ACTOR, "PR1", makers_mark="MP", on="2026-03-21"
    )
    assert row["cert_number"] == "KLY-2026-0001"
    verdict = provenance.verify(store, "KLY-2026-0001")
    assert verdict["valid"] is True
    assert provenance.verify(store, "KLY-2026-9999")["verdict"] == "unknown"
    provenance.open_record(
        store,
        ACTOR,
        code="PR2",
        piece_ref="P2",
        title="Edition mug",
        series_code="SPECKLE",
        edition_number=3,
        edition_size=10,
        photos=2,
        makers_mark="MP",
        on="2026-03-22",
    )
    finished(store, "P3")
    with pytest.raises(ConflictError, match="already record PR2"):
        provenance.open_record(
            store,
            ACTOR,
            code="PR3",
            piece_ref="P3",
            title="Duplicate edition",
            series_code="SPECKLE",
            edition_number=3,
            edition_size=10,
        )


def test_chain_of_ownership() -> None:
    store = seeded()
    issued(store)
    with pytest.raises(ValidationError, match="chain gap"):
        provenance.transfer(
            store,
            ACTOR,
            "PR1",
            kind="sale",
            to_owner="Bea Buyer",
            from_owner="Someone Else",
            price_cents=12000,
            on="2026-04-01",
        )
    with pytest.raises(ValidationError, match="needs a price"):
        provenance.transfer(
            store,
            ACTOR,
            "PR1",
            kind="sale",
            to_owner="Bea Buyer",
            on="2026-04-01",
        )
    with pytest.raises(ValidationError, match="does not carry a price"):
        provenance.transfer(
            store,
            ACTOR,
            "PR1",
            kind="gift",
            to_owner="Bea Buyer",
            price_cents=100,
            on="2026-04-01",
        )
    row = provenance.transfer(
        store,
        ACTOR,
        "PR1",
        kind="sale",
        to_owner="Bea Buyer",
        price_cents=12000,
        owner_member_ref="BUYER",
        on="2026-04-01",
    )
    assert row["owner_name"] == "Bea Buyer"
    with pytest.raises(ValidationError, match="backwards"):
        provenance.transfer(
            store,
            ACTOR,
            "PR1",
            kind="gift",
            to_owner="Cal Collector",
            on="2026-03-01",
        )
    row = provenance.transfer(
        store,
        ACTOR,
        "PR1",
        kind="gift",
        to_owner="Cal Collector",
        on="2026-05-01",
    )
    assert [t["kind"] for t in row["transfers"]] == ["sale", "gift"]


def test_loans_block_transfer_and_overdue() -> None:
    store = seeded()
    issued(store)
    row = provenance.loan_out(
        store,
        ACTOR,
        "PR1",
        venue="City Gallery",
        due_on="2026-05-01",
        on="2026-04-01",
    )
    assert row["on_loan"] is True
    with pytest.raises(TransitionError, match="already on loan"):
        provenance.loan_out(
            store,
            ACTOR,
            "PR1",
            venue="Other Gallery",
            due_on="2026-06-01",
            on="2026-04-02",
        )
    with pytest.raises(TransitionError, match="must come back"):
        provenance.transfer(
            store,
            ACTOR,
            "PR1",
            kind="sale",
            to_owner="Bea Buyer",
            price_cents=12000,
            on="2026-04-03",
        )
    overdue = provenance.overdue_loans(store, on="2026-05-10")
    assert len(overdue) == 1
    assert overdue[0]["days_overdue"] == 9
    row = provenance.loan_return(
        store, ACTOR, "PR1", condition="excellent", on="2026-05-11"
    )
    assert row["on_loan"] is False
    assert row["condition"] == "excellent"
    assert provenance.overdue_loans(store, on="2026-05-12") == []


def test_appraisal_condition_reissue_revoke() -> None:
    store = seeded()
    issued(store)
    provenance.appraise(
        store,
        ACTOR,
        "PR1",
        appraiser="Ada Valuer",
        value_cents=15000,
        on="2026-04-01",
    )
    row = provenance.appraise(
        store,
        ACTOR,
        "PR1",
        appraiser="Ada Valuer",
        value_cents=18000,
        on="2026-09-01",
    )
    assert row["insured_value_cents"] == 18000
    with pytest.raises(ValidationError, match="restoration follows"):
        provenance.record_condition(
            store,
            ACTOR,
            "PR1",
            kind="restored",
            condition="mint",
            on="2026-09-02",
        )
    row = provenance.record_condition(
        store,
        ACTOR,
        "PR1",
        kind="damaged",
        condition="damaged",
        detail="rim chip",
        on="2026-09-03",
    )
    assert row["condition"] == "damaged"
    row = provenance.record_condition(
        store,
        ACTOR,
        "PR1",
        kind="restored",
        condition="good",
        detail="kintsugi repair",
        on="2026-09-20",
    )
    assert row["condition"] == "good"
    row = provenance.reissue(store, ACTOR, "PR1", reason="lost", on="2026-10-01")
    assert row["cert_number"] == "KLY-2026-0001-R1"
    event = [e for e in row["events"] if e["kind"] == "reissued"][0]
    invoice = billing.charge_invoice(store, "provenance_reissue", event["id"])
    assert invoice is not None
    assert invoice["member_code"] == "M1"
    assert invoice["total_cents"] == provenance.REISSUE_FEE_CENTS
    row = provenance.revoke(store, ACTOR, "PR1", reason="error", on="2026-10-02")
    assert row["status"] == "revoked"
    verdict = provenance.verify(store, "KLY-2026-0001-R1")
    assert verdict["valid"] is False
    assert verdict["verdict"] == "revoked"
    with pytest.raises(TransitionError, match="cannot transfer"):
        provenance.transfer(
            store,
            ACTOR,
            "PR1",
            kind="gift",
            to_owner="Bea Buyer",
            on="2026-10-03",
        )
    summary = provenance.provenance_summary(store, on="2026-10-03")
    assert summary["by_status"] == {"revoked": 1}
    assert summary["reissues"] == 1
    makers = provenance.by_maker(store)
    assert makers[0]["maker_code"] == "M1"
    assert makers[0]["revoked"] == 1


def test_cli_round_trip(tmp_path, capsys) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "kilnly.db")
    base = ["--db", db, "--actor", ACTOR]
    assert main(base + ["init"]) == 0
    assert main(base + ["member", "add", "M1", "--name", "Maya Potter"]) == 0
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
                "--thrown-on",
                "2026-03-01",
            ]
        )
        == 0
    )
    # Greenware cannot open provenance through the CLI either.
    assert (
        main(
            base
            + [
                "provenance",
                "open",
                "PR1",
                "--piece",
                "P1",
                "--title",
                "Mug",
            ]
        )
        == 1
    )
    assert main(["--db", db, "provenance", "verify", "KLY-2026-0001"]) == 0
    assert main(["--db", db, "provenance", "summary"]) == 0
    out = capsys.readouterr().out
    assert "unknown certificate" in out
    assert "provenance: 0 records" in out
