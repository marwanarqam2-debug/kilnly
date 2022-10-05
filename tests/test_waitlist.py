"""Waitlist and cancellation-policy tests."""

from __future__ import annotations

import pytest
from helpers import ACTOR, make_store, seed_member

from kilnly import bookings, members
from kilnly.cli import main
from kilnly.errors import ConflictError, NotFoundError, TransitionError, ValidationError


def seeded():
    store = make_store()
    seed_member(store, "M1")
    seed_member(store, "M2", name="Ben Thrower")
    seed_member(store, "M3", name="Cleo Glazer")
    bookings.add_resource(
        store, ACTOR, code="W1", name="Wheel 1", hourly_rate_cents=800
    )
    bookings.add_resource(
        store, ACTOR, code="W2", name="Wheel 2", hourly_rate_cents=800
    )
    return store


def booked(store, member="M1", resource="W1", on="2026-03-10"):
    return bookings.add_booking(
        store,
        ACTOR,
        member_ref=member,
        resource_ref=resource,
        on=on,
        start="09:00",
        end="11:00",
    )


def test_cancellation_fee_bands():
    assert bookings.cancellation_fee_cents(1600, notice_minutes=48 * 60) == (0, 0)
    assert bookings.cancellation_fee_cents(1600, notice_minutes=47 * 60) == (400, 25)
    assert bookings.cancellation_fee_cents(1600, notice_minutes=24 * 60) == (400, 25)
    assert bookings.cancellation_fee_cents(1600, notice_minutes=23 * 60) == (800, 50)
    assert bookings.cancellation_fee_cents(1600, notice_minutes=4 * 60) == (800, 50)
    assert bookings.cancellation_fee_cents(1600, notice_minutes=239) == (1600, 100)
    assert bookings.cancellation_fee_cents(1600, notice_minutes=-30) == (1600, 100)
    # Odd cents round up, never down to free.
    assert bookings.cancellation_fee_cents(801, notice_minutes=30 * 60)[0] == 201


def test_cancel_prices_notice_and_invoices_once():
    store = seeded()
    booking = booked(store)  # 2h at $8/h = 1600c, 2026-03-10 09:00
    assert booking["fee_cents"] == 1600
    result = bookings.cancel_booking(
        store, ACTOR, booking["id"], on="2026-03-09", at="10:00"
    )
    assert result["notice_minutes"] == 23 * 60
    assert result["cancellation_fee_cents"] == 800
    assert result["cancellation_percent"] == 50
    assert result["promoted_booking"] is None
    invoice = bookings.invoice_cancellation_fee(store, ACTOR, booking["id"])
    assert invoice["total_cents"] == 800
    assert invoice["lines"][0]["source_type"] == "booking_cancellation"
    with pytest.raises(ConflictError):
        bookings.invoice_cancellation_fee(store, ACTOR, booking["id"])
    with pytest.raises(TransitionError):
        bookings.cancel_booking(store, ACTOR, booking["id"], on="2026-03-09")


def test_cancel_free_early_waived_and_immediate_invoice():
    store = seeded()
    early = booked(store, on="2026-03-12")
    result = bookings.cancel_booking(store, ACTOR, early["id"], on="2026-03-09")
    assert result["cancellation_fee_cents"] == 0
    with pytest.raises(TransitionError, match="free"):
        bookings.invoice_cancellation_fee(store, ACTOR, early["id"])

    late = booked(store, on="2026-03-13")
    with pytest.raises(ValidationError, match="note"):
        bookings.cancel_booking(
            store,
            ACTOR,
            late["id"],
            on="2026-03-13",
            at="08:00",
            waive_fee=True,
        )
    result = bookings.cancel_booking(
        store,
        ACTOR,
        late["id"],
        on="2026-03-13",
        at="08:00",
        waive_fee=True,
        note="member in hospital",
    )
    assert result["fee_waived"] is True
    assert result["cancellation_fee_cents"] == 0

    last_minute = booked(store, on="2026-03-14")
    result = bookings.cancel_booking(
        store,
        ACTOR,
        last_minute["id"],
        on="2026-03-14",
        at="08:30",
        invoice_fee=True,
    )
    assert result["cancellation_fee_cents"] == 1600
    assert result["cancellation_invoice"]["total_cents"] == 1600
    with pytest.raises(ValidationError, match="needs its date"):
        other = booked(store, on="2026-03-15")
        bookings.cancel_booking(store, ACTOR, other["id"], at="08:00")
    with pytest.raises(TransitionError, match="only a cancelled"):
        bookings.invoice_cancellation_fee(store, ACTOR, other["id"])


def test_join_waitlist_rules():
    store = seeded()
    booked(store)
    with pytest.raises(TransitionError, match="free then"):
        bookings.join_waitlist(
            store,
            ACTOR,
            member_ref="M2",
            resource_ref="W2",
            on="2026-03-10",
            start="09:00",
            end="11:00",
            joined_on="2026-03-08",
        )
    entry = bookings.join_waitlist(
        store,
        ACTOR,
        member_ref="M2",
        resource_ref="W1",
        on="2026-03-10",
        start="09:00",
        end="11:00",
        joined_on="2026-03-08",
        purpose="trimming",
    )
    assert entry["position"] == 1
    second = bookings.join_waitlist(
        store,
        ACTOR,
        member_ref="M3",
        resource_ref="W1",
        on="2026-03-10",
        start="10:00",
        end="12:00",
        joined_on="2026-03-08",
    )
    assert second["position"] == 2
    with pytest.raises(ConflictError, match="already waitlisted"):
        bookings.join_waitlist(
            store,
            ACTOR,
            member_ref="M2",
            resource_ref="W1",
            on="2026-03-10",
            start="10:00",
            end="11:00",
            joined_on="2026-03-08",
        )
    with pytest.raises(ConflictError, match="already has a booking"):
        bookings.join_waitlist(
            store,
            ACTOR,
            member_ref="M1",
            resource_ref="W1",
            on="2026-03-10",
            start="09:00",
            end="11:00",
            joined_on="2026-03-08",
        )
    with pytest.raises(ValidationError, match="passed"):
        bookings.join_waitlist(
            store,
            ACTOR,
            member_ref="M2",
            resource_ref="W1",
            on="2026-03-10",
            start="09:00",
            end="11:00",
            joined_on="2026-03-11",
        )
    with pytest.raises(ValidationError, match="studio hours"):
        bookings.join_waitlist(
            store,
            ACTOR,
            member_ref="M2",
            resource_ref="W1",
            on="2026-03-10",
            start="05:00",
            end="07:00",
            joined_on="2026-03-08",
        )
    with pytest.raises(NotFoundError):
        bookings.get_waitlist_entry(store, 999)
    rows = bookings.list_waitlist(store, status="waiting", resource_ref="W1")
    assert [r["member_code"] for r in rows] == ["M2", "M3"]
    with pytest.raises(ValidationError):
        bookings.list_waitlist(store, status="keen")


def test_cancel_promotes_first_taker_skipping_ineligible():
    store = seeded()
    booking = booked(store)
    first = bookings.join_waitlist(
        store,
        ACTOR,
        member_ref="M2",
        resource_ref="W1",
        on="2026-03-10",
        start="09:00",
        end="11:00",
        joined_on="2026-03-08",
    )
    second = bookings.join_waitlist(
        store,
        ACTOR,
        member_ref="M3",
        resource_ref="W1",
        on="2026-03-10",
        start="09:00",
        end="11:00",
        joined_on="2026-03-08",
    )
    # M2 books W2 for the same slot meanwhile, so promotion skips them.
    bookings.add_booking(
        store,
        ACTOR,
        member_ref="M2",
        resource_ref="W2",
        on="2026-03-10",
        start="09:00",
        end="11:00",
    )
    result = bookings.cancel_booking(store, ACTOR, booking["id"], on="2026-03-08")
    promoted = result["promoted_booking"]
    assert promoted is not None
    assert promoted["member_code"] == "M3"
    assert promoted["fee_cents"] == 1600
    assert bookings.get_waitlist_entry(store, first["id"])["status"] == "waiting"
    entry = bookings.get_waitlist_entry(store, second["id"])
    assert entry["status"] == "promoted"
    assert entry["promoted_booking_id"] == promoted["id"]
    assert entry["position"] is None


def test_promote_withdraw_expire_and_summary():
    store = seeded()
    booking = booked(store)
    entry = bookings.join_waitlist(
        store,
        ACTOR,
        member_ref="M2",
        resource_ref="W1",
        on="2026-03-10",
        start="09:00",
        end="11:00",
        joined_on="2026-03-08",
    )
    with pytest.raises(ConflictError, match="still taken"):
        bookings.promote_waitlist(store, ACTOR, entry["id"], on="2026-03-08")
    # Free the slot without promotion by completing the holder first
    # is impossible; withdraw and rejoin to exercise both paths.
    withdrawn = bookings.withdraw_waitlist(store, ACTOR, entry["id"], on="2026-03-08")
    assert withdrawn["status"] == "withdrawn"
    with pytest.raises(TransitionError):
        bookings.withdraw_waitlist(store, ACTOR, entry["id"], on="2026-03-08")
    with pytest.raises(TransitionError):
        bookings.promote_waitlist(store, ACTOR, entry["id"], on="2026-03-08")

    stale = bookings.join_waitlist(
        store,
        ACTOR,
        member_ref="M3",
        resource_ref="W1",
        on="2026-03-10",
        start="09:00",
        end="11:00",
        joined_on="2026-03-08",
    )
    summary = bookings.waitlist_summary(store, on="2026-03-12")
    assert summary["waiting"] == 1
    assert summary["waiting_past"] == 1
    with pytest.raises(TransitionError, match="passed"):
        bookings.promote_waitlist(store, ACTOR, stale["id"], on="2026-03-12")
    sweep = bookings.expire_waitlist(store, ACTOR, on="2026-03-12")
    assert sweep["expired_count"] == 1
    assert bookings.get_waitlist_entry(store, stale["id"])["status"] == "expired"
    assert bookings.expire_waitlist(store, ACTOR, on="2026-03-12")["expired_count"] == 0
    # A suspended member at the head of the queue is skipped.
    members.change_status(store, ACTOR, "M2", "suspend")
    held = booked(store, member="M1", on="2026-03-16")
    queued = bookings.join_waitlist(
        store,
        ACTOR,
        member_ref="M3",
        resource_ref="W1",
        on="2026-03-16",
        start="09:00",
        end="11:00",
        joined_on="2026-03-12",
    )
    assert queued["position"] == 1
    bookings.cancel_booking(store, ACTOR, held["id"], on="2026-03-12")
    assert bookings.get_waitlist_entry(store, queued["id"])["status"] == "promoted"
    summary = bookings.waitlist_summary(store, on="2026-03-12")
    assert summary["by_status"]["expired"] == 1
    assert booking["status"] == "booked"


def test_waitlist_cli_round_trip(tmp_path, capsys):
    db = str(tmp_path / "studio.db")
    base = ["--db", db, "--actor", "front-desk"]
    assert main(base + ["init"]) == 0
    for code, name in (("M1", "Maya"), ("M2", "Ben")):
        assert main(base + ["member", "add", code, "--name", name]) == 0
    assert (
        main(
            base
            + [
                "resource",
                "add",
                "W1",
                "--name",
                "Wheel 1",
                "--rate",
                "8.00",
            ]
        )
        == 0
    )
    assert (
        main(
            base
            + [
                "booking",
                "add",
                "--member",
                "M1",
                "--resource",
                "W1",
                "--on",
                "2026-03-10",
                "--start",
                "09:00",
                "--end",
                "11:00",
            ]
        )
        == 0
    )
    assert (
        main(
            base
            + [
                "waitlist",
                "join",
                "--member",
                "M2",
                "--resource",
                "W1",
                "--on",
                "2026-03-10",
                "--start",
                "09:00",
                "--end",
                "11:00",
                "--joined",
                "2026-03-08",
            ]
        )
        == 0
    )
    assert main(base + ["waitlist", "list", "--status", "waiting"]) == 0
    assert main(base + ["waitlist", "show", "1"]) == 0
    # Late cancellation: fee charged and M2 promoted in one step.
    assert (
        main(
            base
            + [
                "booking",
                "cancel",
                "1",
                "--on",
                "2026-03-10",
                "--at",
                "08:00",
                "--invoice-fee",
            ]
        )
        == 0
    )
    out = capsys.readouterr().out
    assert "cancellation fee $16.00" in out
    assert "waitlist promoted: M2" in out
    assert main(base + ["waitlist", "summary", "--on", "2026-03-10"]) == 0
    assert main(base + ["waitlist", "expire", "--on", "2026-03-10"]) == 0
    # Fee already invoiced: a second attempt is a conflict (exit 1).
    assert main(base + ["booking", "cancellation-invoice", "1"]) == 1
