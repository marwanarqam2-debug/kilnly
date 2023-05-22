"""Operator certification tests: fuel/cone scope, renewal, enforcement."""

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
)

from kilnly import billing, certifications, firings, loads
from kilnly.cli import main
from kilnly.errors import ConflictError, TransitionError, ValidationError
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store)
    seed_member(store, "M2", name="Second Member")
    seed_member(store, "M3", name="Third Member")
    return store


def grant(store: Store, code: str = "CERT1", **overrides: object) -> dict:
    fields: dict = {
        "member_ref": "M1",
        "fuel": "electric",
        "max_cone": "6",
        "assessor": "Studio lead",
        "on": "2026-04-01",
    }
    fields.update(overrides)
    return certifications.grant_cert(store, ACTOR, code=code, **fields)


def test_grant_invoices_fee_once_and_blocks_duplicates() -> None:
    store = seeded()
    cert = grant(store, fee_cents=7500)
    assert cert["status"] == "active"
    assert cert["expires_on"] == "2027-04-01"
    invoice = billing.charge_invoice(store, "operator_cert", cert["id"])
    assert invoice is not None
    assert invoice["total_cents"] == 7500
    with pytest.raises(ConflictError, match="already holds live"):
        grant(store, "CERT2")
    with pytest.raises(ValidationError, match="assessor"):
        grant(store, "CERT3", member_ref="M2", assessor=" ")
    with pytest.raises(ValidationError, match="unknown cone"):
        grant(store, "CERT3", member_ref="M2", max_cone="99")


def test_fuel_hierarchy_and_cone_ceiling() -> None:
    store = seeded()
    grant(store, fuel="wood", max_cone="10")
    for fuel in ("electric", "gas", "wood"):
        check = certifications.check_operator(
            store, "M1", fuel=fuel, target_cone="10", on="2026-05-01"
        )
        assert check["allowed"], fuel
    check = certifications.check_operator(
        store, "M1", fuel="wood", target_cone="12", on="2026-05-01"
    )
    assert not check["allowed"]
    assert "below cone 12" in check["reasons"][0]
    # The reverse does not hold: electric says nothing about gas.
    grant(store, "CERT2", member_ref="M2", fuel="electric")
    check = certifications.check_operator(
        store, "M2", fuel="gas", target_cone="6", on="2026-05-01"
    )
    assert not check["allowed"]
    with pytest.raises(ConflictError, match="may not start"):
        certifications.require_operator(
            store, "M2", fuel="gas", target_cone="6", on="2026-05-01"
        )


def test_trainee_needs_instructor_supervision() -> None:
    store = seeded()
    grant(store, level="trainee")
    grant(
        store,
        "CERT2",
        member_ref="M2",
        level="instructor",
        max_cone="10",
    )
    grant(store, "CERT3", member_ref="M3", level="operator")
    check = certifications.check_operator(
        store, "M1", fuel="electric", target_cone="6", on="2026-05-01"
    )
    assert not check["allowed"]
    assert "trainee" in check["reasons"][0]
    result = certifications.require_operator(
        store,
        "M1",
        fuel="electric",
        target_cone="6",
        on="2026-05-01",
        supervisor_ref="M2",
    )
    assert result["allowed"]
    assert result["supervised_by"] == "M2"
    with pytest.raises(ConflictError, match="not a live electric instructor"):
        certifications.require_operator(
            store,
            "M1",
            fuel="electric",
            target_cone="6",
            on="2026-05-01",
            supervisor_ref="M3",
        )


def test_renewal_needs_practice_or_assessment() -> None:
    store = seeded()
    cert = grant(store)
    with pytest.raises(ConflictError, match="practice hours"):
        certifications.renew_cert(store, ACTOR, "CERT1", on="2026-12-01")
    certifications.record_practice(
        store, ACTOR, "CERT1", hours_tenths=60, on="2026-06-01"
    )
    with pytest.raises(ConflictError, match="only 6.0 hours"):
        certifications.renew_cert(store, ACTOR, "CERT1", on="2026-12-01")
    updated = certifications.record_practice(
        store,
        ACTOR,
        "CERT1",
        hours_tenths=40,
        on="2026-07-01",
        note="bisque shift",
    )
    assert updated["practice_hours_tenths"] == 100
    renewed = certifications.renew_cert(
        store, ACTOR, "CERT1", fee_cents=2500, on="2027-03-01"
    )
    # Extends from the old expiry, not the renewal date.
    assert renewed["expires_on"] == "2028-03-31"
    assert cert["id"] == renewed["id"]


def test_assessment_substitutes_for_practice_and_grace_window() -> None:
    store = seeded()
    grant(store, valid_days=90)
    certifications.assess(
        store,
        ACTOR,
        "CERT1",
        assessor="Studio lead",
        passed=False,
        on="2026-05-01",
    )
    with pytest.raises(ConflictError, match="practice hours"):
        certifications.renew_cert(store, ACTOR, "CERT1", on="2026-06-01")
    certifications.assess(
        store,
        ACTOR,
        "CERT1",
        assessor="Studio lead",
        passed=True,
        on="2026-06-15",
    )
    expired = certifications.expire_certs(store, ACTOR, on="2026-07-15")
    assert [row["code"] for row in expired] == ["CERT1"]
    renewed = certifications.renew_cert(store, ACTOR, "CERT1", on="2026-08-01")
    assert renewed["status"] == "active"
    # Beyond ninety days past expiry there is no renewal.
    grant(store, "CERT2", member_ref="M2", valid_days=90)
    certifications.record_practice(
        store, ACTOR, "CERT2", hours_tenths=100, on="2026-05-01"
    )
    with pytest.raises(TransitionError, match="renewal grace"):
        certifications.renew_cert(store, ACTOR, "CERT2", on="2026-12-01")


def test_suspend_reinstate_revoke() -> None:
    store = seeded()
    grant(store)
    with pytest.raises(ValidationError, match="reason"):
        certifications.suspend_cert(store, ACTOR, "CERT1", reason=" ")
    suspended = certifications.suspend_cert(
        store,
        ACTOR,
        "CERT1",
        reason="ventilation incident",
        on="2026-05-01",
    )
    assert suspended["status"] == "suspended"
    check = certifications.check_operator(
        store, "M1", fuel="electric", target_cone="6", on="2026-05-02"
    )
    assert not check["allowed"]
    reinstated = certifications.reinstate_cert(
        store, ACTOR, "CERT1", reason="retraining done", on="2026-05-10"
    )
    assert reinstated["status"] == "active"
    revoked = certifications.revoke_cert(
        store,
        ACTOR,
        "CERT1",
        reason="repeated unsafe firing",
        on="2026-06-01",
    )
    assert revoked["status"] == "revoked"
    with pytest.raises(TransitionError, match="cannot be renewed"):
        certifications.renew_cert(store, ACTOR, "CERT1", on="2026-06-02")
    # A revoked certificate frees the member for a fresh assessment.
    fresh = grant(store, "CERT9", on="2026-06-05")
    assert fresh["status"] == "active"


def test_practice_supervisor_must_be_instructor() -> None:
    store = seeded()
    grant(store, level="trainee")
    grant(store, "CERT2", member_ref="M2", level="operator")
    with pytest.raises(ConflictError, match="not a live electric instructor"):
        certifications.record_practice(
            store,
            ACTOR,
            "CERT1",
            hours_tenths=20,
            supervisor_ref="M2",
            on="2026-05-01",
        )
    with pytest.raises(ValidationError, match="own practice"):
        certifications.record_practice(
            store,
            ACTOR,
            "CERT1",
            hours_tenths=20,
            supervisor_ref="M1",
            on="2026-05-01",
        )


def test_firing_start_enforces_certificate() -> None:
    store = seeded()
    seed_clay(store)
    seed_kiln(store)  # electric K1
    seed_bisque_schedule(store)
    seed_drying_piece(store, code="P1")
    loads.add_load(store, ACTOR, code="L1", kiln_ref="K1", schedule_ref="BISQUE04")
    loads.add_piece(store, ACTOR, "L1", piece_ref="P1", on="2026-03-06")
    loads.mark_ready(store, ACTOR, "L1")
    with pytest.raises(ConflictError, match="may not start"):
        firings.start_firing(
            store,
            ACTOR,
            code="F1",
            load_ref="L1",
            operator_member="M1",
            started_on="2026-03-07",
        )
    grant(store, on="2026-03-01")
    firing = firings.start_firing(
        store,
        ACTOR,
        code="F1",
        load_ref="L1",
        operator_member="M1",
        started_on="2026-03-07",
    )
    assert firing["operator"] == "M1"


def test_coverage_and_summary_and_cli(tmp_path) -> None:
    store = seeded()
    seed_kiln(store)
    seed_kiln(
        store,
        "KG",
        name="Gas kiln",
        fuel="gas",
        power_watts=0,
    )
    grant(store)
    report = certifications.coverage(store, on="2026-05-01")
    assert report["uncovered"] == ["gas"]
    summary = certifications.cert_summary(store, on="2026-05-01")
    assert summary["certificates"] == 1
    assert summary["uncovered_fuels"] == ["gas"]
    expiring = certifications.expiring(store, on="2027-03-15", within_days=30)
    assert expiring[0]["days_left"] == 17

    db = str(tmp_path / "cert.db")
    assert main(["--db", db, "init"]) == 0
    assert (
        main(
            [
                "--db",
                db,
                "--actor",
                ACTOR,
                "member",
                "add",
                "M1",
                "--name",
                "Maya Potter",
                "--joined",
                "2026-01-05",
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
                "cert",
                "grant",
                "CERT1",
                "--member",
                "M1",
                "--fuel",
                "electric",
                "--assessor",
                "Lead",
                "--on",
                "2026-04-01",
            ]
        )
        == 0
    )
    assert (
        main(
            [
                "--db",
                db,
                "cert",
                "check",
                "--member",
                "M1",
                "--fuel",
                "electric",
                "--cone",
                "6",
                "--on",
                "2026-05-01",
            ]
        )
        == 0
    )
    assert main(["--db", db, "--json", "cert", "summary"]) == 0
