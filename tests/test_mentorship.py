"""Mentorship: eligibility, capacity, milestones, fees, completion."""

from __future__ import annotations

import pytest
from helpers import ACTOR, make_store, seed_member

from kilnly import billing, mentorship
from kilnly.cli import main
from kilnly.errors import ConflictError, TransitionError, ValidationError
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store, "MENTOR", name="Old Hand", joined_on="2023-01-05")
    seed_member(store, "TEACH", name="Teacher", kind="teacher", joined_on="2026-01-05")
    seed_member(store, "NEW", name="Newcomer", joined_on="2026-02-01")
    seed_member(store, "APP1", name="Apprentice One", joined_on="2026-01-10")
    seed_member(store, "APP2", name="Apprentice Two", joined_on="2026-01-10")
    seed_member(store, "APP3", name="Apprentice Three", joined_on="2026-01-10")
    return store


def start(store: Store, code: str = "MS1", **kw: object) -> dict:
    fields: dict = {
        "mentor_ref": "MENTOR",
        "apprentice_ref": "APP1",
        "monthly_fee_cents": 20000,
        "planned_months": 2,
        "started_on": "2026-04-01",
    }
    fields.update(kw)
    return mentorship.start_mentorship(store, ACTOR, code=code, **fields)


def test_eligibility_teacher_tenure_and_newcomer() -> None:
    store = seeded()
    with pytest.raises(TransitionError, match="cannot mentor yet"):
        start(store, mentor_ref="NEW")
    with pytest.raises(ValidationError, match="mentor themselves"):
        start(store, mentor_ref="APP1", apprentice_ref="APP1")
    row = start(store, mentor_ref="TEACH")
    assert row["mentor_code"] == "TEACH"
    row2 = start(store, "MS2", apprentice_ref="APP2")
    assert row2["mentor_code"] == "MENTOR"
    assert row2["core_total"] == 8
    assert row2["min_hours"] == 20
    assert row2["planned_end_on"] == "2026-05-31"


def test_capacity_and_one_live_per_apprentice() -> None:
    store = seeded()
    start(store, "MS1", capacity=1)
    with pytest.raises(ConflictError, match="already has live"):
        start(store, "MS2", mentor_ref="TEACH")
    with pytest.raises(ConflictError, match="at capacity"):
        start(store, "MS3", apprentice_ref="APP2", capacity=1)
    start(store, "MS4", mentor_ref="TEACH", apprentice_ref="APP2")


def test_first_period_invoiced_once_and_stipend_accrues() -> None:
    store = seeded()
    row = start(store)
    assert row["fees_billed_cents"] == 20000
    assert row["stipend_accrued_cents"] == 10000
    assert row["stipend_owed_cents"] == 10000
    period = row["current_period"]
    invoice = billing.charge_invoice(store, "mentorship_period", period["id"])
    assert invoice is not None
    assert invoice["member_code"] == "APP1"
    assert invoice["total_cents"] == 20000
    with pytest.raises(TransitionError, match="cannot close early"):
        mentorship.close_period(store, ACTOR, "MS1", on="2026-04-15")
    row = mentorship.close_period(store, ACTOR, "MS1", on="2026-04-30")
    assert row["fees_billed_cents"] == 40000
    assert row["current_period"]["seq"] == 2
    assert row["stipend_owed_cents"] == 20000
    row = mentorship.close_period(store, ACTOR, "MS1", on="2026-05-31")
    assert row["current_period"] is None
    assert row["fees_billed_cents"] == 40000
    with pytest.raises(ConflictError, match="cannot pay ahead"):
        mentorship.pay_stipend(store, ACTOR, "MS1", amount_cents=20001)
    row = mentorship.pay_stipend(store, ACTOR, "MS1", amount_cents=15000)
    assert row["stipend_owed_cents"] == 5000


def test_milestone_signoff_mentor_only_and_prerequisites() -> None:
    store = seeded()
    start(store)
    with pytest.raises(ConflictError, match="only mentor MENTOR"):
        mentorship.sign_milestone(
            store,
            ACTOR,
            "MS1",
            milestone="centering",
            mentor_ref="TEACH",
            on="2026-04-10",
        )
    with pytest.raises(TransitionError, match="needs studio_safety"):
        mentorship.sign_milestone(
            store,
            ACTOR,
            "MS1",
            milestone="kiln_loading",
            mentor_ref="MENTOR",
            on="2026-04-10",
        )
    mentorship.sign_milestone(
        store,
        ACTOR,
        "MS1",
        milestone="studio_safety",
        mentor_ref="MENTOR",
        on="2026-04-10",
    )
    row = mentorship.sign_milestone(
        store,
        ACTOR,
        "MS1",
        milestone="kiln_loading",
        mentor_ref="MENTOR",
        on="2026-04-12",
    )
    assert row["core_signed"] == 2
    assert row["progress_tenths"] == 250
    with pytest.raises(ConflictError, match="already signed"):
        mentorship.sign_milestone(
            store,
            ACTOR,
            "MS1",
            milestone="kiln_loading",
            mentor_ref="MENTOR",
            on="2026-04-13",
        )
    with pytest.raises(ValidationError, match="milestone"):
        mentorship.sign_milestone(
            store,
            ACTOR,
            "MS1",
            milestone="juggling",
            mentor_ref="MENTOR",
        )


def test_hours_weekly_cap_and_reviews_overdue() -> None:
    store = seeded()
    start(store)
    mentorship.log_hours(
        store, ACTOR, "MS1", minutes=480, on="2026-04-06", note="throwing"
    )
    with pytest.raises(ConflictError, match="weekly mentor cap"):
        mentorship.log_hours(store, ACTOR, "MS1", minutes=240, on="2026-04-08")
    row = mentorship.log_hours(store, ACTOR, "MS1", minutes=240, on="2026-04-13")
    assert row["hours_minutes"] == 720
    overdue = mentorship.overdue_reviews(store, on="2026-05-20")
    assert [r["code"] for r in overdue] == ["MS1"]
    assert overdue[0]["last_review_on"] is None
    with pytest.raises(ConflictError, match="only mentor"):
        mentorship.record_review(
            store,
            ACTOR,
            "MS1",
            mentor_ref="TEACH",
            note="fine",
            on="2026-05-20",
        )
    mentorship.record_review(
        store,
        ACTOR,
        "MS1",
        mentor_ref="MENTOR",
        note="centering coming along",
        on="2026-05-20",
    )
    assert mentorship.overdue_reviews(store, on="2026-05-25") == []
    overdue = mentorship.overdue_reviews(store, on="2026-07-01")
    assert overdue[0]["days_since_review"] == 42


def sign_all_core(store: Store, code: str = "MS1") -> None:
    for name in mentorship.CORE_MILESTONES:
        mentorship.sign_milestone(
            store,
            ACTOR,
            code,
            milestone=name,
            mentor_ref="MENTOR",
            on="2026-05-01",
        )


def test_completion_needs_core_and_hours() -> None:
    store = seeded()
    start(store)
    with pytest.raises(TransitionError, match="core milestones unsigned"):
        mentorship.complete_mentorship(store, ACTOR, "MS1", on="2026-05-01")
    sign_all_core(store)
    with pytest.raises(TransitionError, match="mentor hours"):
        mentorship.complete_mentorship(store, ACTOR, "MS1", on="2026-05-01")
    for day in ("2026-04-06", "2026-04-13", "2026-04-20", "2026-04-27"):
        mentorship.log_hours(store, ACTOR, "MS1", minutes=300, on=day)
    progress = mentorship.progress_report(store)
    assert progress[0]["ready_to_complete"] is True
    assert progress[0]["progress_tenths"] == 1000
    row = mentorship.complete_mentorship(
        store, ACTOR, "MS1", on="2026-05-02", note="ready for solo work"
    )
    assert row["status"] == "completed"
    assert row["current_period"] is None
    with pytest.raises(TransitionError, match="cannot log hours"):
        mentorship.log_hours(store, ACTOR, "MS1", minutes=60, on="2026-05-03")
    # The apprentice may now start a fresh mentorship.
    start(store, "MS2", mentor_ref="TEACH", started_on="2026-06-01")


def test_early_exit_refunds_unused_slice_and_claws_stipend() -> None:
    store = seeded()
    start(store)
    # Exit on 2026-04-16: 14 unused days of the 30-day April period.
    row = mentorship.exit_mentorship(
        store, ACTOR, "MS1", reason="moving away", on="2026-04-16"
    )
    assert row["status"] == "exited"
    assert row["refund_cents"] == 20000 * 14 // 30
    # Stipend accrual shrinks by half the refunded slice.
    assert row["stipend_accrued_cents"] == 10000 - (9333 * 500 // 1000)
    with pytest.raises(TransitionError, match="cannot exit"):
        mentorship.exit_mentorship(store, ACTOR, "MS1", reason="again", on="2026-04-17")
    load = mentorship.mentor_load(store)
    assert load[0]["mentor_code"] == "MENTOR"
    assert load[0]["exited"] == 1
    summary = mentorship.mentorship_summary(store, on="2026-04-20")
    assert summary["refunded_cents"] == 9333
    assert summary["active_pairs"] == 0


def test_custom_stipend_and_min_hours() -> None:
    store = seeded()
    row = start(store, stipend=25.0, min_hours=5, monthly_fee_cents=10000)
    assert row["stipend_accrued_cents"] == 2500
    assert row["min_hours"] == 5
    with pytest.raises(ValidationError, match="stipend"):
        start(store, "MS9", apprentice_ref="APP2", stipend=120.0)


def test_cli_mentorship_flow(tmp_path: object, capsys: object) -> None:
    db = str(tmp_path / "k.db")  # type: ignore[operator]
    base = ["--db", db, "--actor", "tester"]
    assert main(base + ["init"]) == 0
    store = Store(db)
    seed_member(store, "MENTOR", name="Old Hand", joined_on="2023-01-05")
    seed_member(store, "APP1", name="Apprentice", joined_on="2026-01-10")
    store.close()
    assert (
        main(
            base
            + [
                "mentorship",
                "start",
                "MS1",
                "--mentor",
                "MENTOR",
                "--apprentice",
                "APP1",
                "--fee",
                "200",
                "--months",
                "2",
                "--on",
                "2026-04-01",
            ]
        )
        == 0
    )
    assert (
        main(
            base
            + [
                "mentorship",
                "sign",
                "MS1",
                "--milestone",
                "studio_safety",
                "--mentor",
                "MENTOR",
                "--on",
                "2026-04-05",
            ]
        )
        == 0
    )
    assert (
        main(
            base
            + [
                "mentorship",
                "hours",
                "MS1",
                "--minutes",
                "120",
                "--on",
                "2026-04-06",
            ]
        )
        == 0
    )
    assert (
        main(
            base
            + [
                "mentorship",
                "review",
                "MS1",
                "--mentor",
                "MENTOR",
                "--note",
                "good start",
                "--on",
                "2026-04-20",
            ]
        )
        == 0
    )
    assert main(["--db", db, "--json", "mentorship", "show", "MS1"]) == 0
    out = capsys.readouterr().out  # type: ignore[attr-defined]
    assert '"core_signed": 1' in out
    for sub in ("list", "progress", "mentor-load", "summary"):
        assert main(["--db", db, "mentorship", sub]) == 0
    assert (
        main(
            [
                "--db",
                db,
                "mentorship",
                "overdue-reviews",
                "--on",
                "2026-04-25",
            ]
        )
        == 0
    )
