"""Firing queue: priority, promotion, offers, expiry, rush invoicing."""

from __future__ import annotations

import pytest
from helpers import (
    ACTOR,
    make_store,
    seed_bisque_schedule,
    seed_clay,
    seed_drying_piece,
    seed_glaze,
    seed_glazed_piece,
    seed_kiln,
    seed_member,
    seed_piece,
    seed_schedule,
)

from kilnly import billing, firing_queue, loads, memberships
from kilnly.cli import main
from kilnly.errors import ConflictError, TransitionError, ValidationError
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store, "M1", name="Maya", kind="teacher")
    seed_member(store, "M2", name="Omar")
    seed_member(store, "M3", name="Lena", kind="student")
    seed_clay(store)
    seed_glaze(store)
    seed_kiln(store)
    seed_bisque_schedule(store)
    seed_schedule(store)
    memberships.add_plan(
        store, ACTOR, code="PREMIUM", name="Premium", monthly_cents=15000
    )
    memberships.enrol(
        store, ACTOR, member_ref="M1", plan_ref="PREMIUM", starts_on="2026-01-01"
    )
    return store


def drying(store: Store, code: str, member: str, **kw: object) -> dict:
    return seed_drying_piece(store, code=code, member_ref=member, **kw)


def test_join_rules() -> None:
    store = seeded()
    drying(store, "P1", "M1")
    entry = firing_queue.join_queue(
        store, ACTOR, code="Q1", piece_ref="P1", kind="bisque", on="2026-03-03"
    )
    assert entry["status"] == "waiting"
    assert entry["expires_on"] == "2026-04-02"
    with pytest.raises(ConflictError, match="already queued"):
        firing_queue.join_queue(store, ACTOR, code="Q2", piece_ref="P1", kind="bisque")
    with pytest.raises(ConflictError, match="already exists"):
        drying(store, "P2", "M2")
        firing_queue.join_queue(store, ACTOR, code="Q1", piece_ref="P2", kind="bisque")
    # A thrown (not yet drying) piece cannot queue for bisque.
    seed_piece(store, code="P3", member_ref="M2")
    with pytest.raises(TransitionError, match="queue takes"):
        firing_queue.join_queue(store, ACTOR, code="Q3", piece_ref="P3", kind="bisque")
    with pytest.raises(ValidationError, match="firing kind"):
        firing_queue.join_queue(
            store, ACTOR, code="Q3", piece_ref="P2", kind="microwave"
        )
    # Packed in an open load: no queueing on the side.
    loads.add_load(store, ACTOR, code="L1", kiln_ref="K1", schedule_ref="BISQUE04")
    loads.add_piece(store, ACTOR, "L1", piece_ref="P2", on="2026-03-06")
    with pytest.raises(ConflictError, match="already packed"):
        firing_queue.join_queue(store, ACTOR, code="Q4", piece_ref="P2", kind="bisque")


def test_priority_order_and_estimate() -> None:
    store = seeded()
    drying(store, "P1", "M3")  # student, no plan
    drying(store, "P2", "M2")  # member, no plan
    drying(store, "P3", "M1")  # teacher + premium plan
    firing_queue.join_queue(
        store, ACTOR, code="Q1", piece_ref="P1", kind="bisque", on="2026-03-03"
    )
    firing_queue.join_queue(
        store, ACTOR, code="Q2", piece_ref="P2", kind="bisque", on="2026-03-03"
    )
    firing_queue.join_queue(
        store, ACTOR, code="Q3", piece_ref="P3", kind="bisque", on="2026-03-10"
    )
    ordered = firing_queue.list_entries(store, kind="bisque", on="2026-03-10")
    assert [e["code"] for e in ordered] == ["Q3", "Q2", "Q1"]
    assert ordered[0]["priority"]["tier_points"] == 30
    assert ordered[0]["priority"]["kind_points"] == 10
    estimate = firing_queue.estimate_wait(store, "Q1", on="2026-03-10")
    assert estimate["position"] == 3
    assert estimate["pieces_ahead"] == 2
    assert estimate["estimated_days"] == 3
    assert estimate["capacity_mm2_per_cycle"] > 0
    # Rush boost jumps the queue and invoices exactly once.
    boosted = firing_queue.boost_entry(
        store, ACTOR, "Q1", fee_cents=1500, on="2026-03-10"
    )
    assert boosted["priority"]["rush_points"] == 25
    invoice = billing.charge_invoice(store, "queue_rush", int(boosted["id"]))
    assert invoice is not None and invoice["total_cents"] == 1500
    assert invoice["status"] == "issued"
    with pytest.raises(ConflictError, match="already rushed"):
        firing_queue.boost_entry(store, ACTOR, "Q1", fee_cents=1500)
    ordered = firing_queue.list_entries(store, kind="bisque", on="2026-03-10")
    assert ordered[0]["code"] == "Q3"  # 40 points still beats 2+7+25
    assert ordered[1]["code"] == "Q1"


def test_promote_packs_and_skips_with_reasons() -> None:
    store = seeded()
    drying(store, "P1", "M1")
    drying(store, "PBIG", "M2", diameter_mm=600)  # wider than the shelf
    drying(store, "P3", "M3")
    for code, piece in (("Q1", "P1"), ("QBIG", "PBIG"), ("Q3", "P3")):
        firing_queue.join_queue(
            store, ACTOR, code=code, piece_ref=piece, kind="bisque", on="2026-03-03"
        )
    loads.add_load(store, ACTOR, code="L1", kiln_ref="K1", schedule_ref="BISQUE04")
    # Too early: everything is still drying, all skipped with reasons.
    early = firing_queue.promote_into_load(store, ACTOR, "L1", on="2026-03-04")
    assert early["promoted"] == []
    assert len(early["skipped"]) == 3
    assert all("drying" in s["reason"] for s in early["skipped"])
    result = firing_queue.promote_into_load(store, ACTOR, "L1", on="2026-03-06")
    assert [p["entry_code"] for p in result["promoted"]] == ["Q1", "Q3"]
    assert [s["entry_code"] for s in result["skipped"]] == ["QBIG"]
    assert "rim margin" in result["skipped"][0]["reason"]
    assert result["remaining_waiting"] == 1
    load = loads.get_load(store, "L1")
    assert load["piece_count"] == 2
    entry = firing_queue.get_entry(store, "Q1")
    assert entry["status"] == "loaded"
    assert any(e["kind"] == "promoted" for e in entry["events"])
    big = firing_queue.get_entry(store, "QBIG")
    assert big["status"] == "waiting"
    assert any(e["kind"] == "skipped" for e in big["events"])
    loads.mark_ready(store, ACTOR, "L1")
    with pytest.raises(TransitionError, match="only a planned"):
        firing_queue.promote_into_load(store, ACTOR, "L1", on="2026-03-07")


def test_offer_confirm_and_missed_offer_strikes() -> None:
    store = seeded()
    drying(store, "P1", "M1")
    drying(store, "P2", "M2")
    firing_queue.join_queue(
        store, ACTOR, code="Q1", piece_ref="P1", kind="bisque", on="2026-03-03"
    )
    firing_queue.join_queue(
        store, ACTOR, code="Q2", piece_ref="P2", kind="bisque", on="2026-03-03"
    )
    loads.add_load(store, ACTOR, code="L1", kiln_ref="K1", schedule_ref="BISQUE04")
    loads.add_load(store, ACTOR, code="LG", kiln_ref="K1", schedule_ref="GLAZE6")
    with pytest.raises(ConflictError, match="not head"):
        firing_queue.offer_entry(store, ACTOR, "Q2", load_ref="L1", on="2026-03-06")
    with pytest.raises(ConflictError, match="glaze load"):
        firing_queue.offer_entry(store, ACTOR, "Q1", load_ref="LG", on="2026-03-06")
    offered = firing_queue.offer_entry(
        store, ACTOR, "Q1", load_ref="L1", on="2026-03-06"
    )
    assert offered["status"] == "offered"
    assert offered["offer_deadline"] == "2026-03-08"
    with pytest.raises(TransitionError, match="lapsed"):
        firing_queue.confirm_offer(store, ACTOR, "Q1", on="2026-03-09")
    sweep = firing_queue.sweep_queue(store, ACTOR, on="2026-03-09")
    assert sweep["requeued"] == ["Q1"]
    entry = firing_queue.get_entry(store, "Q1")
    assert entry["status"] == "waiting" and entry["offers_missed"] == 1
    # Miss twice more and the entry is dropped.
    for day in ("2026-03-10", "2026-03-14"):
        firing_queue.offer_entry(store, ACTOR, "Q1", load_ref="L1", on=day)
        sweep = firing_queue.sweep_queue(
            store, ACTOR, on="2026-03-13" if day.endswith("10") else "2026-03-17"
        )
    assert sweep["dropped"] == ["Q1"]
    assert firing_queue.get_entry(store, "Q1")["status"] == "expired"
    # The next in line can now be offered and confirm.
    firing_queue.offer_entry(store, ACTOR, "Q2", load_ref="L1", on="2026-03-18")
    confirmed = firing_queue.confirm_offer(store, ACTOR, "Q2", on="2026-03-19")
    assert confirmed["status"] == "loaded"
    assert loads.get_load(store, "L1")["piece_count"] == 1


def test_expiry_cancel_and_summary() -> None:
    store = seeded()
    drying(store, "P1", "M2")
    seed_glazed_piece(store, code="P2", member_ref="M2")
    firing_queue.join_queue(
        store,
        ACTOR,
        code="Q1",
        piece_ref="P1",
        kind="bisque",
        on="2026-03-03",
        valid_days=10,
    )
    firing_queue.join_queue(
        store, ACTOR, code="Q2", piece_ref="P2", kind="glaze", on="2026-03-03"
    )
    cancelled = firing_queue.cancel_entry(
        store, ACTOR, "Q2", on="2026-03-05", reason="changed mind"
    )
    assert cancelled["status"] == "cancelled"
    with pytest.raises(TransitionError, match="cannot cancel"):
        firing_queue.cancel_entry(store, ACTOR, "Q2")
    sweep = firing_queue.sweep_queue(store, ACTOR, on="2026-03-14")
    assert sweep["expired"] == ["Q1"]
    summary = firing_queue.queue_summary(store, on="2026-03-14")
    assert summary["by_status"] == {"cancelled": 1, "expired": 1}
    assert summary["live_by_kind"] == {}
    with pytest.raises(TransitionError, match="no wait"):
        firing_queue.estimate_wait(store, "Q1", on="2026-03-14")


def test_cli_queue_lifecycle(tmp_path, capsys) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "studio.db")
    base = ["--db", db, "--actor", "front-desk"]

    def run(*argv: str) -> str:
        assert main([*base, *argv]) == 0
        return capsys.readouterr().out

    run("init")
    run("member", "add", "M1", "--name", "Maya", "--kind", "teacher")
    run(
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
    )
    run("kiln", "add", "K1", "--name", "Main", "--power-watts", "7000")
    run(
        "schedule",
        "add",
        "BISQUE04",
        "--name",
        "Bisque",
        "--cone",
        "04",
        "--kind",
        "bisque",
    )
    run(
        "schedule",
        "add-segment",
        "BISQUE04",
        "--ramp",
        "100",
        "--target",
        "1060",
        "--hold",
        "10",
    )
    run("schedule", "activate", "BISQUE04")
    run(
        "piece",
        "add",
        "P1",
        "--member",
        "M1",
        "--clay",
        "STONE6",
        "--on",
        "2026-03-01",
    )
    run("piece", "trim", "P1", "--on", "2026-03-02")
    run("piece", "dry", "P1", "--on", "2026-03-02")
    out = run(
        "queue", "join", "Q1", "--piece", "P1", "--kind", "bisque", "--on", "2026-03-03"
    )
    assert "Q1" in out and "waiting" in out
    assert "Q1" in run("queue", "list", "--kind", "bisque", "--on", "2026-03-03")
    assert "Q1" in run("queue", "show", "Q1")
    assert "#1 of 1" in run("queue", "estimate", "Q1", "--on", "2026-03-03")
    assert "rush" in run("queue", "boost", "Q1", "--fee", "15.00", "--on", "2026-03-03")
    run("load", "add", "L1", "--kiln", "K1", "--schedule", "BISQUE04")
    out = run("queue", "offer", "Q1", "--load", "L1", "--on", "2026-03-06")
    assert "offered" in out
    out = run("queue", "confirm", "Q1", "--on", "2026-03-07")
    assert "loaded" in out
    assert "promoted 0" in run("queue", "promote", "L1", "--on", "2026-03-07")
    assert "queue sweep" in run("queue", "sweep", "--on", "2026-03-07")
    assert "firing queue:" in run("queue", "summary", "--on", "2026-03-07")
    run(
        "piece",
        "add",
        "P2",
        "--member",
        "M1",
        "--clay",
        "STONE6",
        "--on",
        "2026-03-01",
    )
    run("piece", "dry", "P2", "--on", "2026-03-02")
    run(
        "queue", "join", "Q2", "--piece", "P2", "--kind", "bisque", "--on", "2026-03-03"
    )
    assert "cancelled" in run("queue", "cancel", "Q2", "--on", "2026-03-04")
    assert main(["--db", db, "--json", "queue", "summary"]) == 0
    assert '"entries"' in capsys.readouterr().out
