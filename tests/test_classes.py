"""Class tests: scheduling conflicts, waitlist, refunds, completion."""

from __future__ import annotations

import pytest
from helpers import ACTOR, make_store, seed_member

from kilnly import billing, classes, members
from kilnly.cli import main
from kilnly.errors import (
    ConflictError,
    NotFoundError,
    TransitionError,
    ValidationError,
)
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store, "TEACH", name="Tess Teacher", kind="teacher")
    seed_member(store, "TEACH2", name="Tom Teacher", kind="teacher")
    for code in ("M1", "M2", "M3", "M4"):
        seed_member(store, code, name=f"Student {code}", kind="student")
    return store


def beginner(store: Store, code: str = "BEG1", **overrides: object) -> dict:
    fields: dict = {
        "title": "First pots",
        "instructor_ref": "TEACH",
        "capacity": 2,
        "price_cents": 12000,
        "sessions_count": 4,
        "clay_included": True,
    }
    fields.update(overrides)
    return classes.add_course(store, ACTOR, code=code, **fields)


def schedule_four(store: Store, code: str = "BEG1") -> None:
    for day in ("2026-02-02", "2026-02-09", "2026-02-16", "2026-02-23"):
        classes.schedule_session(store, ACTOR, code, on=day, start="18:00", end="20:00")


def pay_enrollment(store: Store, course_code: str, member_code: str) -> None:
    course = classes.get_course(store, course_code)
    enrollment = next(
        e for e in course["enrollments"] if e["member_code"] == member_code
    )
    billing.record_payment(
        store,
        ACTOR,
        int(enrollment["invoice_id"]),
        amount_cents=12000,
        paid_on="2026-01-20",
    )


def test_course_creation_rules() -> None:
    store = seeded()
    course = beginner(store)
    assert course["instructor_code"] == "TEACH"
    assert course["seats_left"] == 2
    with pytest.raises(ConflictError, match="already exists"):
        beginner(store)
    with pytest.raises(ValidationError, match="teachers or members"):
        beginner(store, "X1", instructor_ref="M1")
    members.change_status(store, ACTOR, "TEACH2", "suspend")
    with pytest.raises(TransitionError, match="not active"):
        beginner(store, "X2", instructor_ref="TEACH2")
    with pytest.raises(ValidationError, match="capacity"):
        beginner(store, "X3", capacity=0)
    with pytest.raises(NotFoundError):
        classes.get_course(store, "NOPE")
    assert [c["code"] for c in classes.list_courses(store, level="beginner")] == [
        "BEG1"
    ]
    with pytest.raises(ValidationError):
        classes.list_courses(store, status="bogus")


def test_session_conflicts() -> None:
    store = seeded()
    beginner(store)
    beginner(store, "BEG2", instructor_ref="TEACH2")
    beginner(store, "BEG3")  # same instructor TEACH
    classes.schedule_session(
        store, ACTOR, "BEG1", on="2026-02-02", start="18:00", end="20:00"
    )
    # Same course overlap.
    with pytest.raises(ConflictError, match="already meets"):
        classes.schedule_session(
            store, ACTOR, "BEG1", on="2026-02-02", start="19:00", end="21:00"
        )
    # Room taken by another course/instructor.
    with pytest.raises(ConflictError, match="room studio is taken"):
        classes.schedule_session(
            store, ACTOR, "BEG2", on="2026-02-02", start="19:00", end="21:00"
        )
    # Instructor double-booked in a different room.
    with pytest.raises(ConflictError, match="is teaching BEG1"):
        classes.schedule_session(
            store,
            ACTOR,
            "BEG3",
            on="2026-02-02",
            start="19:30",
            end="21:00",
            room="annex",
        )
    # Back-to-back is fine.
    classes.schedule_session(
        store, ACTOR, "BEG2", on="2026-02-02", start="20:00", end="22:00"
    )
    with pytest.raises(ValidationError, match="after its start"):
        classes.schedule_session(
            store, ACTOR, "BEG1", on="2026-02-03", start="20:00", end="18:00"
        )
    # Cancel frees the slot and the count.
    with pytest.raises(ValidationError, match="note"):
        classes.cancel_session(store, ACTOR, "BEG1", session_no=1, note="")
    course = classes.cancel_session(
        store, ACTOR, "BEG1", session_no=1, note="kiln repair"
    )
    assert course["sessions_scheduled"] == 0
    with pytest.raises(NotFoundError):
        classes.cancel_session(store, ACTOR, "BEG1", session_no=99, note="x")
    schedule_four(store)
    with pytest.raises(ConflictError, match="already has its 4 sessions"):
        classes.schedule_session(
            store, ACTOR, "BEG1", on="2026-03-02", start="18:00", end="20:00"
        )


def test_enrollment_waitlist_and_promotion() -> None:
    store = seeded()
    beginner(store)
    schedule_four(store)
    first = classes.enroll(store, ACTOR, "BEG1", member_ref="M1", on="2026-01-15")
    assert first["enrollment_status"] == "enrolled"
    enrollment = first["enrollments"][0]
    assert enrollment["invoice_id"] is not None
    invoice = billing.get_invoice(store, int(enrollment["invoice_id"]))
    assert invoice["total_cents"] == 12000
    assert "clay included" in invoice["lines"][0]["description"]
    with pytest.raises(ConflictError, match="already enrolled"):
        classes.enroll(store, ACTOR, "BEG1", member_ref="M1")
    with pytest.raises(ValidationError, match="instructor does not enroll"):
        classes.enroll(store, ACTOR, "BEG1", member_ref="TEACH")
    classes.enroll(store, ACTOR, "BEG1", member_ref="M2", on="2026-01-15")
    third = classes.enroll(store, ACTOR, "BEG1", member_ref="M3", on="2026-01-16")
    assert third["enrollment_status"] == "waitlisted"
    waiting = next(e for e in third["enrollments"] if e["member_code"] == "M3")
    assert waiting["waitlist_position"] == 1
    assert waiting["invoice_id"] is None  # waitlist is never invoiced
    # M1 cancels with full notice, unpaid: invoice voided, M3 promoted.
    result = classes.cancel_enrollment(
        store, ACTOR, "BEG1", member_ref="M1", on="2026-01-15"
    )
    assert result["refund_cents"] == 0
    assert result["promoted_enrollment_id"] is not None
    promoted = next(e for e in result["enrollments"] if e["member_code"] == "M3")
    assert promoted["status"] == "enrolled"
    assert promoted["invoice_id"] is not None
    cancelled = next(e for e in result["enrollments"] if e["member_code"] == "M1")
    assert cancelled["charge_state"] == "void"
    with pytest.raises(NotFoundError):
        classes.cancel_enrollment(store, ACTOR, "BEG1", member_ref="M4")


def test_prerequisites_and_waiver() -> None:
    store = seeded()
    beginner(store, "ADV1", level="advanced", capacity=4)
    with pytest.raises(TransitionError, match="completed intermediate"):
        classes.enroll(store, ACTOR, "ADV1", member_ref="M1")
    result = classes.enroll(
        store,
        ACTOR,
        "ADV1",
        member_ref="M1",
        waiver_note="ten years throwing elsewhere",
    )
    assert result["enrollment_status"] == "enrolled"
    beginner(store, "INT1", level="intermediate", capacity=4)
    with pytest.raises(TransitionError, match="completed beginner"):
        classes.enroll(store, ACTOR, "INT1", member_ref="M2")


def test_refund_tiers() -> None:
    assert classes.refund_percent(20) == 100
    assert classes.refund_percent(14) == 100
    assert classes.refund_percent(10) == 75
    assert classes.refund_percent(5) == 50
    assert classes.refund_percent(2) == 25
    assert classes.refund_percent(0) == 0
    assert classes.refund_percent(-3) == 0
    store = seeded()
    beginner(store, capacity=4)
    schedule_four(store)  # first session 2026-02-02
    classes.enroll(store, ACTOR, "BEG1", member_ref="M1", on="2026-01-15")
    pay_enrollment(store, "BEG1", "M1")
    # Ten days before: 75% of paid.
    result = classes.cancel_enrollment(
        store, ACTOR, "BEG1", member_ref="M1", on="2026-01-23"
    )
    assert result["refund_cents"] == 9000
    classes.enroll(store, ACTOR, "BEG1", member_ref="M2", on="2026-01-15")
    pay_enrollment(store, "BEG1", "M2")
    # After the course starts: nothing back.
    result = classes.cancel_enrollment(
        store, ACTOR, "BEG1", member_ref="M2", on="2026-02-03"
    )
    assert result["refund_cents"] == 0


def test_attendance_and_completion() -> None:
    store = seeded()
    beginner(store, capacity=3)
    schedule_four(store)
    for code in ("M1", "M2", "M3"):
        classes.enroll(store, ACTOR, "BEG1", member_ref=code, on="2026-01-15")
    with pytest.raises(ValidationError, match="before the session"):
        classes.mark_attendance(
            store, ACTOR, "BEG1", session_no=1, member_ref="M1", on="2026-02-01"
        )
    with pytest.raises(TransitionError, match="not enrolled"):
        classes.mark_attendance(
            store, ACTOR, "BEG1", session_no=1, member_ref="M4", on="2026-02-02"
        )
    # M1: 3 present + 1 late = 87.5%; M2: 3 present = 75%; M3: 2 = 50%.
    marks = {
        "M1": ["present", "present", "present", "late"],
        "M2": ["present", "present", "present", "absent"],
        "M3": ["present", "present", "absent", "absent"],
    }
    days = ["2026-02-02", "2026-02-09", "2026-02-16", "2026-02-23"]
    for member_code, member_marks in marks.items():
        for index, mark in enumerate(member_marks, start=1):
            classes.mark_attendance(
                store,
                ACTOR,
                "BEG1",
                session_no=index,
                member_ref=member_code,
                mark=mark,
                on=days[index - 1],
            )
    with pytest.raises(TransitionError, match="runs until"):
        classes.complete_course(store, ACTOR, "BEG1", on="2026-02-20")
    result = classes.complete_course(store, ACTOR, "BEG1", on="2026-02-23")
    assert result["completed_count"] == 2
    assert result["incomplete_count"] == 1
    by_member = {e["member_code"]: e["status"] for e in result["enrollments"]}
    assert by_member == {"M1": "completed", "M2": "completed", "M3": "incomplete"}
    # Completion unlocks the next level without a waiver.
    beginner(store, "INT1", level="intermediate", capacity=4)
    assert (
        classes.enroll(store, ACTOR, "INT1", member_ref="M1")["enrollment_status"]
        == "enrolled"
    )
    with pytest.raises(TransitionError, match="completed beginner"):
        classes.enroll(store, ACTOR, "INT1", member_ref="M3")
    roster = classes.roster(store, "BEG1")
    m1 = next(e for e in roster["enrollments"] if e["member_code"] == "M1")
    assert m1["attendance_percent_tenths"] == 875


def test_complete_requires_all_sessions() -> None:
    store = seeded()
    beginner(store)
    classes.schedule_session(
        store, ACTOR, "BEG1", on="2026-02-02", start="18:00", end="20:00"
    )
    with pytest.raises(TransitionError, match="1 of 4 sessions"):
        classes.complete_course(store, ACTOR, "BEG1", on="2026-03-01")


def test_cancel_course_refunds_everyone() -> None:
    store = seeded()
    beginner(store)
    schedule_four(store)
    classes.enroll(store, ACTOR, "BEG1", member_ref="M1", on="2026-01-15")
    pay_enrollment(store, "BEG1", "M1")
    classes.enroll(store, ACTOR, "BEG1", member_ref="M2", on="2026-01-15")
    classes.enroll(store, ACTOR, "BEG1", member_ref="M3", on="2026-01-15")
    with pytest.raises(ValidationError, match="note"):
        classes.cancel_course(store, ACTOR, "BEG1", note="")
    result = classes.cancel_course(
        store, ACTOR, "BEG1", on="2026-01-20", note="instructor ill"
    )
    assert result["status"] == "cancelled"
    assert result["refunded_cents"] == 12000
    statuses = {e["member_code"]: e["status"] for e in result["enrollments"]}
    assert set(statuses.values()) == {"cancelled"}
    assert all(s["status"] == "cancelled" for s in result["sessions"])
    with pytest.raises(TransitionError, match="enrollment is closed"):
        classes.enroll(store, ACTOR, "BEG1", member_ref="M4")


def test_reports_and_cli(tmp_path: object, capsys: pytest.CaptureFixture) -> None:
    store = seeded()
    beginner(store)
    schedule_four(store)
    classes.enroll(store, ACTOR, "BEG1", member_ref="M1", on="2026-01-15")
    pay_enrollment(store, "BEG1", "M1")
    fill = classes.fill_report(store)
    assert fill[0]["fill_percent_tenths"] == 500
    schedule = classes.instructor_schedule(store, "TEACH", on="2026-02-01")
    assert len(schedule) == 4
    assert schedule[0]["starts"] == "18:00"
    revenue = classes.revenue_summary(store)
    assert revenue[0]["invoiced_cents"] == 12000
    assert revenue[0]["net_cents"] == 12000
    summary = classes.classes_summary(store)
    assert summary["courses"] == 1
    assert summary["enrolled"] == 1

    db = str(tmp_path / "kilnly.db")  # type: ignore[operator]
    assert main(["--db", db, "init"]) == 0
    assert (
        main(
            [
                "--db",
                db,
                "--actor",
                "tester",
                "member",
                "add",
                "TEACH",
                "--name",
                "Tess",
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
                "tester",
                "member",
                "add",
                "M1",
                "--name",
                "Maya",
                "--kind",
                "student",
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
                "tester",
                "class",
                "add",
                "BEG1",
                "--title",
                "First pots",
                "--instructor",
                "TEACH",
                "--price",
                "120",
                "--sessions",
                "2",
                "--clay-included",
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
                "tester",
                "class",
                "session-add",
                "BEG1",
                "--on",
                "2026-02-02",
                "--start",
                "18:00",
                "--end",
                "20:00",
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
                "tester",
                "class",
                "enroll",
                "BEG1",
                "--member",
                "M1",
            ]
        )
        == 0
    )
    assert main(["--db", db, "--json", "class", "roster", "BEG1"]) == 0
    assert main(["--db", db, "class", "fill"]) == 0
    assert main(["--db", db, "class", "summary"]) == 0
    out = capsys.readouterr().out
    assert "BEG1" in out
