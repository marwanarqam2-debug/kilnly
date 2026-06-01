"""Member retention cohorts, lifetime value and at-risk arithmetic."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from helpers import ACTOR, make_store, seed_clay, seed_member

from kilnly import billing, bookings, members, memberships, pieces, retention
from kilnly.cli import main
from kilnly.errors import ValidationError
from kilnly.store import Store

REPORT_ON = "2026-12-01"


def book(
    store: Store, member: str, on: str, start: str = "09:00", end: str = "11:00"
) -> None:
    bookings.add_booking(
        store,
        ACTOR,
        member_ref=member,
        resource_ref="W1",
        on=on,
        start=start,
        end=end,
    )


def pay_invoice(store: Store, member: str, amount: int, on: str) -> None:
    row = billing.create_invoice(store, ACTOR, member_ref=member)
    billing.add_line(
        store,
        ACTOR,
        invoice_id=int(row["id"]),
        description="studio fees",
        amount_cents=amount,
    )
    billing.issue_invoice(store, ACTOR, int(row["id"]), issued_on=on)
    billing.record_payment(
        store, ACTOR, int(row["id"]), amount_cents=amount, paid_on=on
    )


def retail_sale(
    store: Store,
    piece_code: str,
    buyer: str,
    paid: int,
    sold_on: str,
    refunded_on: str | None = None,
) -> None:
    piece = pieces.get_piece(store, piece_code)
    store.conn.execute(
        "INSERT INTO retail_sales (piece_id, buyer, list_cents,"
        " discount_tenths, paid_cents, studio_cut_cents,"
        " maker_payout_cents, method, sold_on, refunded_on, created_at)"
        " VALUES (?, ?, ?, 0, ?, 0, ?, 'card', ?, ?, '2026-01-01T00:00:00')",
        (piece["id"], buyer, paid, paid, paid, sold_on, refunded_on),
    )
    store.conn.commit()


def seeded() -> Store:
    """Four members as of 2026-12-01.

    M1 (joined 2025-01-10) is active in each horizon month of the
    2025-01 cohort, paid 30000 in invoices and bought 5000 retail
    net of a 2000 refunded sale, but booked 4 times in the prior
    90 days against once recently, so the rhythm has halved.
    M2 (joined 2025-01-20) only threw a piece in 2025-02 and left,
    so every horizon of the cohort retains 1 of 2.
    M3 (joined 2026-11-01) has never done anything: horizons are
    not yet measurable and the member is at risk as inactive.
    M4 (joined 2026-06-15, same name as M3) booked recently, paid
    10000, and has a pass and a fixed-term membership expiring
    inside thirty days. Retail buyer "Sam" matches both M3 and M4
    and "Walk In" matches nobody, so both stay unattributed.
    """
    store = make_store()
    seed_member(store, "M1", name="Maya Potter", joined_on="2025-01-10")
    seed_member(store, "M2", name="Leo Ash", joined_on="2025-01-20")
    seed_member(store, "M3", name="Sam", joined_on="2026-11-01")
    seed_member(store, "M4", name="Sam", joined_on="2026-06-15")
    seed_clay(store)
    bookings.add_resource(store, ACTOR, code="W1", name="Wheel 1")
    for on in (
        "2025-04-05",
        "2025-07-05",
        "2026-01-05",
        "2026-06-10",
        "2026-07-01",
        "2026-07-20",
        "2026-08-15",
        "2026-11-20",
    ):
        book(store, "M1", on)
    book(store, "M4", "2026-11-20", "13:00", "15:00")
    pieces.add_piece(
        store,
        ACTOR,
        code="P2",
        member_ref="M2",
        clay_ref="STONE6",
        form="bowl",
        thickness_mm=6,
        height_mm=80,
        diameter_mm=150,
        weight_grams=400,
        thrown_on="2025-02-01",
    )
    for code in ("S1", "S2", "S3", "S4"):
        pieces.add_piece(
            store,
            ACTOR,
            code=code,
            member_ref="M1",
            clay_ref="STONE6",
            form="mug",
            thickness_mm=6,
            height_mm=95,
            diameter_mm=85,
            weight_grams=350,
            thrown_on="2026-03-01",
        )
    pay_invoice(store, "M1", 30000, "2026-02-01")
    pay_invoice(store, "M4", 10000, "2026-08-01")
    retail_sale(store, "S1", "M1", 5000, "2026-03-05")
    retail_sale(store, "S2", "Maya Potter", 2000, "2026-03-06", "2026-03-20")
    retail_sale(store, "S3", "Sam", 7000, "2026-09-01")
    retail_sale(store, "S4", "Walk In", 9000, "2026-09-02")
    bookings.add_pass(
        store,
        ACTOR,
        code="PASS4",
        member_ref="M4",
        visits=10,
        expires_on="2026-12-20",
        price_cents=8000,
    )
    memberships.add_plan(store, ACTOR, code="STD", name="Standard", monthly_cents=6000)
    membership = memberships.enrol(
        store, ACTOR, member_ref="M4", plan_ref="STD", starts_on="2026-06-15"
    )
    store.conn.execute(
        "UPDATE memberships SET ends_on = '2026-12-15' WHERE id = ?",
        (membership["id"],),
    )
    store.conn.commit()
    members.change_status(store, ACTOR, "M2", "leave")
    return store


def test_empty_studio_reports_no_members() -> None:
    report = retention.retention_report(make_store(), on=REPORT_ON)
    assert report["verdict"] == "no_members"
    assert report["members"] == 0
    assert report["cohorts"] == []
    assert report["top_decile"]["share_tenths_pct"] is None
    assert report["mean_lifetime_value_cents"] is None


def test_cohort_horizons_and_unmeasurable_young_cohort() -> None:
    report = retention.retention_report(seeded(), on=REPORT_ON)
    cohorts = {row["cohort"]: row for row in report["cohorts"]}
    january = cohorts["2025-01"]
    assert january["members"] == 2
    assert january["still_active"] == 1
    assert january["left"] == 1
    for horizon, month in (("3", "2025-04"), ("6", "2025-07"), ("12", "2026-01")):
        row = january["horizons"][horizon]
        assert row["month"] == month
        assert row["eligible"] == 2
        assert row["retained"] == 1
        assert row["retention_tenths_pct"] == 500
    young = cohorts["2026-11"]
    for horizon in ("3", "6", "12"):
        assert young["horizons"][horizon]["eligible"] == 0
        assert young["horizons"][horizon]["retention_tenths_pct"] is None


def test_lifetime_value_concentration_and_unattributed_sales() -> None:
    report = retention.retention_report(seeded(), on=REPORT_ON)
    top = {row["member_code"]: row for row in report["top_members"]}
    assert top["M1"]["paid_invoices_cents"] == 30000
    assert top["M1"]["retail_bought_cents"] == 5000
    assert top["M1"]["retail_bought_count"] == 2
    assert top["M1"]["lifetime_value_cents"] == 35000
    assert top["M4"]["lifetime_value_cents"] == 10000
    assert top["M3"]["lifetime_value_cents"] == 0
    assert report["total_lifetime_value_cents"] == 45000
    assert report["mean_lifetime_value_cents"] == 11250
    assert report["members_with_value"] == 2
    assert report["unattributed_retail_sales"] == 2
    # Top decile of four members is the single highest-value member.
    assert report["top_decile"]["members"] == 1
    assert report["top_decile"]["lifetime_value_cents"] == 35000
    assert report["top_decile"]["share_tenths_pct"] == 777
    assert report["top_members"][0]["member_code"] == "M1"


def test_at_risk_reasons() -> None:
    report = retention.retention_report(seeded(), on=REPORT_ON)
    assert report["verdict"] == "members_at_risk"
    assert report["active_members"] == 3
    assert report["churned_members"] == 1
    risk = {row["member_code"]: row for row in report["at_risk"]}
    assert set(risk) == {"M1", "M3", "M4"}
    assert risk["M1"]["reasons"] == ["declining_bookings"]
    assert risk["M1"]["bookings_prior_90d"] == 4
    assert risk["M1"]["bookings_recent_90d"] == 1
    assert risk["M3"]["reasons"] == ["inactive"]
    assert risk["M3"]["days_since_activity"] is None
    assert risk["M3"]["last_activity_on"] is None
    assert risk["M4"]["reasons"] == ["membership_expiring", "pass_expiring"]
    assert risk["M4"]["expiring_memberships"] == [{"ends_on": "2026-12-15"}]
    assert risk["M4"]["expiring_passes"][0]["visits_remaining"] == 10
    # Never-active members sort first, then the longest inactive.
    assert report["at_risk"][0]["member_code"] == "M3"


def test_activity_kinds_and_tenure() -> None:
    report = retention.retention_report(seeded(), on=REPORT_ON)
    assert report["activity_by_kind"]["booking"] == 9
    assert report["activity_by_kind"]["payment"] == 2
    assert report["activity_by_kind"]["piece"] == 5
    top = {row["member_code"]: row for row in report["top_members"]}
    assert top["M1"]["activity_count"] == 8 + 1 + 4
    assert top["M1"]["last_activity_on"] == "2026-11-20"
    assert top["M1"]["days_since_activity"] == 11
    assert top["M3"]["tenure_days"] == 30


def test_inactive_window_is_configurable() -> None:
    store = seeded()
    report = retention.retention_report(store, on=REPORT_ON, inactive_days=10)
    risk = {row["member_code"]: row for row in report["at_risk"]}
    assert "inactive" in risk["M1"]["reasons"]
    assert "inactive" in risk["M4"]["reasons"]


def test_report_date_excludes_future_members_and_activity() -> None:
    report = retention.retention_report(seeded(), on="2025-05-01")
    assert report["members"] == 2
    cohorts = {row["cohort"]: row for row in report["cohorts"]}
    assert cohorts["2025-01"]["horizons"]["3"]["retention_tenths_pct"] == 500
    assert cohorts["2025-01"]["horizons"]["6"]["retention_tenths_pct"] is None
    assert report["total_lifetime_value_cents"] == 0


def test_invalid_windows_are_rejected() -> None:
    store = make_store()
    with pytest.raises(ValidationError):
        retention.retention_report(store, on=REPORT_ON, inactive_days=0)
    with pytest.raises(ValidationError):
        retention.retention_report(store, on=REPORT_ON, expiring_days=-1)


def test_retention_cli_text_and_json(tmp_path: Path, capsys: Any) -> None:
    db = str(tmp_path / "kilnly.db")
    assert main(["--db", db, "init"]) == 0
    capsys.readouterr()
    assert main(["--db", db, "retention", "report", "--on", REPORT_ON]) == 0
    out = capsys.readouterr().out
    assert "retention 2026-12-01 [no_members]" in out
    assert (
        main(
            [
                "--db",
                db,
                "--json",
                "retention",
                "report",
                "--on",
                REPORT_ON,
                "--inactive-days",
                "45",
            ]
        )
        == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["inactive_days"] == 45
    assert payload["verdict"] == "no_members"
