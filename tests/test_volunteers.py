"""Volunteers: skills, certs, slots, strikes, credit ledger, expiry."""

from __future__ import annotations

import pytest
from helpers import ACTOR, make_store, seed_member

from kilnly import certifications, giftcards, volunteers
from kilnly.cli import main
from kilnly.errors import ConflictError, KilnlyError, TransitionError, ValidationError
from kilnly.store import Store, update_row


def seeded() -> Store:
    store = make_store()
    seed_member(store, "M1", name="Maya")
    seed_member(store, "M2", name="Omar")
    seed_member(store, "M3", name="Lena")
    return store


def enrolled(store: Store) -> dict:
    return volunteers.enroll(
        store,
        ACTOR,
        code="V1",
        member_ref="M1",
        skills="glaze_room,studio_tidy,kiln_loading",
        on="2026-04-01",
    )


def shift(store: Store, code: str = "S1", **kw: object) -> dict:
    fields: dict = {
        "role": "glaze_room",
        "shift_on": "2026-04-10",
        "posted_on": "2026-04-01",
    }
    fields.update(kw)
    return volunteers.post_shift(store, ACTOR, code=code, **fields)


def test_enroll_skills_and_duplicates() -> None:
    store = seeded()
    row = enrolled(store)
    assert row["skills"] == ["glaze_room", "kiln_loading", "studio_tidy"]
    with pytest.raises(ConflictError, match="already volunteer"):
        volunteers.enroll(store, ACTOR, code="V2", member_ref="M1", skills="garden")
    with pytest.raises(ValidationError, match="volunteer skill"):
        volunteers.enroll(store, ACTOR, code="V3", member_ref="M2", skills="juggling")
    with pytest.raises(ValidationError, match="at least one skill"):
        volunteers.enroll(store, ACTOR, code="V3", member_ref="M2", skills="")


def test_signup_skill_slots_overlap_and_cap() -> None:
    store = seeded()
    enrolled(store)
    volunteers.enroll(store, ACTOR, code="V2", member_ref="M2", skills="glaze_room")
    shift(store, slots=1)
    volunteers.enroll(store, ACTOR, code="V3", member_ref="M3", skills="garden")
    with pytest.raises(ValidationError, match="no glaze_room skill"):
        volunteers.sign_up(store, ACTOR, "S1", volunteer_ref="V3", on="2026-04-02")
    volunteers.sign_up(store, ACTOR, "S1", volunteer_ref="V1", on="2026-04-02")
    with pytest.raises(ConflictError, match="is full"):
        volunteers.sign_up(store, ACTOR, "S1", volunteer_ref="V2", on="2026-04-02")
    shift(store, "S2", starts_at="10:00", duration_minutes=120)
    with pytest.raises(ConflictError, match="already works"):
        volunteers.sign_up(store, ACTOR, "S2", volunteer_ref="V1", on="2026-04-02")
    # Weekly cap: 12h. S1 is 3h; add three 3h shifts that week.
    for index, day in enumerate(("2026-04-06", "2026-04-07", "2026-04-08")):
        shift(store, f"CAP{index}", shift_on=day, duration_minutes=180)
        volunteers.sign_up(
            store, ACTOR, f"CAP{index}", volunteer_ref="V1", on="2026-04-02"
        )
    shift(store, "CAPX", shift_on="2026-04-09", duration_minutes=60)
    with pytest.raises(ValidationError, match="weekly cap"):
        volunteers.sign_up(store, ACTOR, "CAPX", volunteer_ref="V1", on="2026-04-02")


def test_kiln_roles_need_live_certificate() -> None:
    store = seeded()
    enrolled(store)
    shift(store, role="kiln_loading")
    with pytest.raises(TransitionError, match="operator certificate"):
        volunteers.sign_up(store, ACTOR, "S1", volunteer_ref="V1", on="2026-04-02")
    certifications.grant_cert(
        store,
        ACTOR,
        code="CERT1",
        member_ref="M1",
        fuel="electric",
        level="operator",
        max_cone="6",
        assessor="Ada",
        on="2026-01-01",
        valid_days=365,
    )
    row = volunteers.sign_up(store, ACTOR, "S1", volunteer_ref="V1", on="2026-04-02")
    assert row["filled"] == 1


def test_attendance_earns_credit_and_redeems() -> None:
    store = seeded()
    enrolled(store)
    shift(store, rate_cents_per_hour=1200)
    volunteers.sign_up(store, ACTOR, "S1", volunteer_ref="V1", on="2026-04-02")
    with pytest.raises(ValidationError, match="actual minutes"):
        volunteers.record_attendance(
            store,
            ACTOR,
            "S1",
            volunteer_ref="V1",
            actual_minutes=999,
            on="2026-04-10",
        )
    row = volunteers.record_attendance(
        store,
        ACTOR,
        "S1",
        volunteer_ref="V1",
        actual_minutes=150,
        on="2026-04-10",
    )
    assert row["status"] == "completed"
    assert row["credit_earned_cents"] == 3000  # 2.5h at $12/h
    volunteer = volunteers.get_volunteer(store, "V1")
    assert volunteer["credit_balance_cents"] == 3000
    assert volunteer["hours_minutes"] == 150
    with pytest.raises(ValidationError, match="cannot redeem"):
        volunteers.redeem_credit(store, ACTOR, "V1", amount_cents=3001, on="2026-04-11")
    row = volunteers.redeem_credit(
        store, ACTOR, "V1", amount_cents=2000, on="2026-04-11"
    )
    assert row["credit_balance_cents"] == 1000
    card = giftcards.get_card(store, row["gift_card_code"])
    assert card["balance_cents"] == 2000
    assert card["recipient"] == "M1"


def test_strikes_suspend_and_reinstate() -> None:
    store = seeded()
    enrolled(store)
    for index in range(3):
        code = f"NS{index}"
        shift(store, code, shift_on=f"2026-04-{10 + index}")
        volunteers.sign_up(store, ACTOR, code, volunteer_ref="V1", on="2026-04-02")
        volunteers.record_attendance(
            store,
            ACTOR,
            code,
            volunteer_ref="V1",
            outcome="no_show",
            on=f"2026-04-{10 + index}",
        )
    volunteer = volunteers.get_volunteer(store, "V1")
    assert volunteer["strikes"] == 3
    assert volunteer["status"] == "suspended"
    shift(store, "LATER", shift_on="2026-04-20")
    with pytest.raises(TransitionError, match="cannot sign up"):
        volunteers.sign_up(store, ACTOR, "LATER", volunteer_ref="V1", on="2026-04-13")
    row = volunteers.change_status(
        store, ACTOR, "V1", action="reinstate", on="2026-04-14"
    )
    assert row["status"] == "active"
    assert row["strikes"] == 0
    # Early cancellation is free; same-day is a strike.
    volunteers.sign_up(store, ACTOR, "LATER", volunteer_ref="V1", on="2026-04-14")
    volunteers.cancel_signup(store, ACTOR, "LATER", volunteer_ref="V1", on="2026-04-15")
    assert volunteers.get_volunteer(store, "V1")["strikes"] == 0
    shift(store, "SAME", shift_on="2026-04-21")
    volunteers.sign_up(store, ACTOR, "SAME", volunteer_ref="V1", on="2026-04-14")
    volunteers.cancel_signup(store, ACTOR, "SAME", volunteer_ref="V1", on="2026-04-21")
    assert volunteers.get_volunteer(store, "V1")["strikes"] == 1


def test_credit_expiry_fifo_and_reports() -> None:
    store = seeded()
    enrolled(store)
    shift(store, rate_cents_per_hour=1000)
    volunteers.sign_up(store, ACTOR, "S1", volunteer_ref="V1", on="2026-04-02")
    volunteers.record_attendance(
        store, ACTOR, "S1", volunteer_ref="V1", on="2026-04-10"
    )  # 3h -> 3000, expires 2026-10-07
    volunteers.redeem_credit(store, ACTOR, "V1", amount_cents=1000, on="2026-05-01")
    result = volunteers.expire_credit(store, ACTOR, on="2026-10-01")
    assert result["expired_cents"] == 0
    result = volunteers.expire_credit(store, ACTOR, on="2026-10-08")
    assert result["expired_cents"] == 2000
    assert volunteers.get_volunteer(store, "V1")["credit_balance_cents"] == 0
    # Sweeping again lapses nothing twice.
    assert volunteers.expire_credit(store, ACTOR, on="2026-10-09")["expired_cents"] == 0
    shift(store, "OPEN1", shift_on="2026-10-12", slots=3)
    unfilled = volunteers.unfilled_shifts(store, on="2026-10-09")
    assert len(unfilled) == 1
    assert unfilled[0]["open_slots"] == 3
    hours = volunteers.hours_by_role(store)
    assert hours[0]["role"] == "glaze_room"
    assert hours[0]["minutes"] == 180
    summary = volunteers.volunteer_summary(store, on="2026-10-09")
    assert summary["credit_liability_cents"] == 0
    assert summary["hours_minutes"] == 180


def test_update_row_allowlist_is_enforced() -> None:
    store = seeded()
    member = store.one("SELECT id FROM members WHERE code = 'M1'")
    assert member is not None
    with pytest.raises(KilnlyError, match="not allowed"):
        update_row(
            store,
            "members",
            int(member["id"]),
            {"status = 'left'; DROP TABLE members; --": "x"},
            frozenset({"status"}),
        )
    with pytest.raises(KilnlyError, match="unknown table"):
        update_row(store, "nope", 1, {"status": "left"}, frozenset({"status"}))


def test_cli_round_trip(tmp_path, capsys) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "kilnly.db")
    base = ["--db", db, "--actor", ACTOR]
    assert main(base + ["init"]) == 0
    assert main(base + ["member", "add", "M1", "--name", "Maya"]) == 0
    assert (
        main(
            base
            + [
                "volunteer",
                "enroll",
                "V1",
                "--member",
                "M1",
                "--skills",
                "glaze_room,studio_tidy",
            ]
        )
        == 0
    )
    assert (
        main(
            base
            + [
                "shift",
                "post",
                "S1",
                "--role",
                "glaze_room",
                "--shift-on",
                "2027-01-10",
            ]
        )
        == 0
    )
    assert main(base + ["shift", "signup", "S1", "--volunteer", "V1"]) == 0
    assert main(["--db", db, "volunteer", "summary"]) == 0
    assert main(["--verbose", "--db", db, "volunteer", "list"]) == 0
    out = capsys.readouterr().out
    assert "volunteers: 1" in out
    assert "V1" in out
