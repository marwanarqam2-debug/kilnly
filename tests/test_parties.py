"""Private parties: capacity, ratios, room conflicts, money, pickup."""

from __future__ import annotations

import pytest
from helpers import ACTOR, make_store, seed_member

from kilnly import billing, parties
from kilnly.cli import main
from kilnly.errors import ConflictError, TransitionError, ValidationError
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store, "HOST", name="Host")
    seed_member(store, "HOST2", name="Second Host")
    for code in ("TEACH1", "TEACH2", "TEACH3"):
        seed_member(store, code, name=code.title(), kind="teacher")
    return store


def quote(store: Store, code: str = "P1", **kw: object) -> dict:
    fields: dict = {
        "host_ref": "HOST",
        "event_on": "2026-05-16",
        "guests": 12,
        "price_per_guest_cents": 6000,
        "booked_on": "2026-04-01",
    }
    fields.update(kw)
    return parties.quote_party(store, ACTOR, code=code, **fields)


def staffed(store: Store, code: str = "P1") -> dict:
    parties.assign_staff(store, ACTOR, code, member_ref="TEACH1", role="lead")
    return parties.assign_staff(store, ACTOR, code, member_ref="TEACH2")


def test_capacity_follows_format_and_lead_time() -> None:
    store = seeded()
    with pytest.raises(ValidationError, match="seats 16"):
        quote(store, guests=17)
    row = quote(store, format="mixed", guests=24)
    assert row["capacity"] == 24
    assert row["required_staff"] == 3
    with pytest.raises(ValidationError, match="lead time"):
        quote(store, "P2", kind="corporate", event_on="2026-04-05")
    with pytest.raises(ValidationError, match="end by 23:00"):
        quote(store, "P3", starts_at="22:00", duration_minutes=120)
    with pytest.raises(ValidationError, match="minimum guests"):
        quote(store, "P4", min_guests=20)
    school = quote(store, "P5", kind="school", format="handbuilding", guests=13)
    assert school["required_staff"] == 3  # one per six


def test_staffing_rules_and_ratio_gate() -> None:
    store = seeded()
    quote(store)
    with pytest.raises(ValidationError, match="only teachers"):
        parties.assign_staff(store, ACTOR, "P1", member_ref="HOST2")
    parties.assign_staff(store, ACTOR, "P1", member_ref="TEACH1", role="lead")
    with pytest.raises(ConflictError, match="already assigned"):
        parties.assign_staff(store, ACTOR, "P1", member_ref="TEACH1")
    with pytest.raises(TransitionError, match="needs 2 instructors"):
        parties.confirm_party(store, ACTOR, "P1", on="2026-04-02")
    parties.assign_staff(store, ACTOR, "P1", member_ref="TEACH2")
    row = parties.confirm_party(store, ACTOR, "P1", on="2026-04-02")
    assert row["status"] == "confirmed"
    assert row["total_cents"] == 72000
    assert row["deposit_cents"] == 21600
    invoice = billing.charge_invoice(store, "party_deposit", row["id"])
    assert invoice is not None
    assert invoice["member_code"] == "HOST"
    assert invoice["total_cents"] == 21600
    with pytest.raises(TransitionError, match="only a quoted"):
        parties.confirm_party(store, ACTOR, "P1", on="2026-04-03")


def test_room_and_teacher_conflicts() -> None:
    store = seeded()
    quote(store)
    staffed(store)
    parties.confirm_party(store, ACTOR, "P1", on="2026-04-02")
    # Same evening, overlapping window: quote is fine, confirm is not.
    quote(store, "P2", host_ref="HOST2", starts_at="19:30", guests=8)
    with pytest.raises(ConflictError, match="already staffs"):
        parties.assign_staff(store, ACTOR, "P2", member_ref="TEACH1")
    parties.assign_staff(store, ACTOR, "P2", member_ref="TEACH3", role="lead")
    with pytest.raises(ConflictError, match="already booked"):
        parties.confirm_party(store, ACTOR, "P2", on="2026-04-02")
    # After the turnaround the room frees up.
    quote(store, "P3", host_ref="HOST2", starts_at="20:30", guests=8)
    parties.assign_staff(store, ACTOR, "P3", member_ref="TEACH1", role="lead")
    row = parties.confirm_party(store, ACTOR, "P3", on="2026-04-02")
    assert row["status"] == "confirmed"


def test_addons_and_completion_settlement() -> None:
    store = seeded()
    quote(store, min_guests=10)
    parties.add_addon(store, ACTOR, "P1", kind="glaze_session", qty=1, unit_cents=15000)
    parties.add_addon(store, ACTOR, "P1", kind="extra_pieces", qty=4, unit_cents=1000)
    with pytest.raises(ValidationError, match="four per guest"):
        parties.add_addon(store, ACTOR, "P1", kind="extra_pieces", qty=49)
    staffed(store)
    row = parties.confirm_party(store, ACTOR, "P1", on="2026-04-02")
    assert row["total_cents"] == 12 * 6000 + 19000
    deposit = row["deposit_cents"]
    with pytest.raises(ValidationError, match="before its date"):
        parties.complete_party(store, ACTOR, "P1", guests_actual=9, on="2026-05-15")
    with pytest.raises(ValidationError, match="exceed the allowance"):
        parties.complete_party(
            store,
            ACTOR,
            "P1",
            guests_actual=9,
            pieces_made=99,
            on="2026-05-16",
        )
    row = parties.complete_party(
        store,
        ACTOR,
        "P1",
        guests_actual=9,
        pieces_made=20,
        pieces_broken=2,
        on="2026-05-16",
    )
    # Minimum of ten guests still bills.
    assert row["final_total_cents"] == 10 * 6000 + 19000
    assert row["pickup_by"] == "2026-06-15"
    balance = billing.charge_invoice(store, "party_balance", row["id"])
    assert balance is not None
    assert balance["total_cents"] == row["final_total_cents"] - deposit
    upcoming = parties.upcoming_parties(store, on="2026-05-01")
    assert upcoming == []
    unclaimed = parties.unclaimed_parties(store, on="2026-06-20")
    assert len(unclaimed) == 1
    assert unclaimed[0]["pieces_waiting"] == 18
    assert unclaimed[0]["days_overdue"] == 5
    row = parties.record_pickup(store, ACTOR, "P1", on="2026-06-21")
    assert row["picked_up_on"] == "2026-06-21"
    assert parties.unclaimed_parties(store, on="2026-06-22") == []
    with pytest.raises(TransitionError, match="already collected"):
        parties.record_pickup(store, ACTOR, "P1", on="2026-06-22")


def test_cancel_refund_ladder_and_reschedule_fee() -> None:
    store = seeded()
    quote(store)
    staffed(store)
    parties.confirm_party(store, ACTOR, "P1", on="2026-04-02")
    row = parties.reschedule_party(
        store, ACTOR, "P1", event_on="2026-05-23", on="2026-05-12"
    )
    assert row["event_on"] == "2026-05-23"
    fee_event = [e for e in row["events"] if e["kind"] == "rescheduled"][0]
    assert fee_event["amount_cents"] == 7200  # 10% inside a week
    fee_invoice = billing.charge_invoice(store, "party_reschedule", fee_event["id"])
    assert fee_invoice is not None
    assert fee_invoice["total_cents"] == 7200
    row = parties.cancel_party(store, ACTOR, "P1", reason="host ill", on="2026-05-13")
    assert row["refund_cents"] == 10800  # half inside a fortnight
    quote(store, "P2", event_on="2026-06-20", guests=8)
    parties.assign_staff(store, ACTOR, "P2", member_ref="TEACH1", role="lead")
    parties.confirm_party(store, ACTOR, "P2", on="2026-04-02")
    row = parties.cancel_party(
        store, ACTOR, "P2", reason="changed plans", on="2026-05-01"
    )
    assert row["refund_cents"] == row["deposit_cents"]  # full, far out
    quote(store, "P3", event_on="2026-06-27", guests=8)
    row = parties.cancel_party(
        store, ACTOR, "P3", reason="just a quote", on="2026-05-01"
    )
    assert row["refund_cents"] == 0


def test_reports_and_cli(tmp_path, capsys) -> None:  # type: ignore[no-untyped-def]
    store = seeded()
    quote(store)
    staffed(store)
    parties.confirm_party(store, ACTOR, "P1", on="2026-04-02")
    upcoming = parties.upcoming_parties(store, on="2026-05-01", days=30)
    assert len(upcoming) == 1
    assert upcoming[0]["days_until"] == 15
    assert upcoming[0]["staff_shortfall"] == 0
    parties.complete_party(
        store, ACTOR, "P1", guests_actual=12, pieces_made=24, on="2026-05-16"
    )
    revenue = parties.revenue_by_kind(store)
    assert revenue[0]["kind"] == "celebration"
    assert revenue[0]["revenue_cents"] == 72000
    summary = parties.party_summary(store, on="2026-05-20")
    assert summary["guests_hosted"] == 12
    assert summary["completed_revenue_cents"] == 72000
    db = str(tmp_path / "kilnly.db")
    assert main(["--db", db, "--actor", ACTOR, "init"]) == 0
    assert (
        main(
            [
                "--db",
                db,
                "--actor",
                ACTOR,
                "member",
                "add",
                "HOST",
                "--name",
                "Host",
            ]
        )
        == 0
    )
    assert (
        main(
            [
                "--db",
                db,
                "--actor",
                ACTOR,
                "member",
                "add",
                "TEACH1",
                "--name",
                "Teacher",
                "--kind",
                "teacher",
            ]
        )
        == 0
    )
    assert (
        main(
            [
                "--db",
                db,
                "--actor",
                ACTOR,
                "party",
                "quote",
                "CLI1",
                "--host",
                "HOST",
                "--event-on",
                "2027-01-16",
                "--guests",
                "8",
                "--price",
                "60",
            ]
        )
        == 0
    )
    assert (
        main(
            [
                "--db",
                db,
                "--actor",
                ACTOR,
                "party",
                "staff",
                "CLI1",
                "--member",
                "TEACH1",
                "--role",
                "lead",
            ]
        )
        == 0
    )
    assert main(["--db", db, "--actor", ACTOR, "party", "confirm", "CLI1"]) == 0
    assert main(["--db", db, "party", "summary"]) == 0
    out = capsys.readouterr().out
    assert "CLI1" in out
    assert "parties: 1" in out
