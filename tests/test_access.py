"""Access fob tests: zones, hours, kiln-room cert gate, anti-passback."""

from __future__ import annotations

import pytest
from helpers import ACTOR, make_store, seed_member

from kilnly import access, billing, certifications, members
from kilnly.cli import main
from kilnly.errors import ConflictError, TransitionError, ValidationError
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store)
    seed_member(store, "M2", name="Second Member")
    return store


def issue(store: Store, code: str = "FOB1", **overrides: object) -> dict:
    fields: dict = {"member_ref": "M1", "on": "2026-04-01"}
    fields.update(overrides)
    return access.issue_fob(store, ACTOR, code=code, **fields)


def tap(store: Store, ref: str = "FOB1", **overrides: object) -> dict:
    fields: dict = {"zone": "studio", "on": "2026-04-02", "at": "10:00"}
    fields.update(overrides)
    return access.tap(store, ACTOR, ref, **fields)


def test_issue_deposit_invoiced_once_one_live_fob() -> None:
    store = seeded()
    fob = issue(store, deposit_cents=2000, zones=["studio", "glaze_room"])
    assert fob["zones"] == ["glaze_room", "studio"]
    invoice = billing.charge_invoice(store, "access_fob_deposit", fob["id"])
    assert invoice is not None
    assert invoice["total_cents"] == 2000
    with pytest.raises(ConflictError, match="one fob per member"):
        issue(store, "FOB2")
    with pytest.raises(ValidationError, match="zone"):
        issue(store, "FOB3", member_ref="M2", zones=["roof"])


def test_hours_and_zone_grants() -> None:
    store = seeded()
    issue(store)
    early = tap(store, at="05:30")
    assert not early["allowed"]
    assert "06:00-22:00" in early["reason"]
    wrong_zone = tap(store, zone="glaze_room")
    assert not wrong_zone["allowed"]
    assert "does not open" in wrong_zone["reason"]
    ok = tap(store)
    assert ok["allowed"]
    assert ok["inside"] == ["studio"]
    denied = access.denied_taps(store)
    assert len(denied) == 2


def test_anti_passback_and_occupancy() -> None:
    store = seeded()
    issue(store)
    assert tap(store)["allowed"]
    again = tap(store, at="10:05")
    assert not again["allowed"]
    assert "anti-passback" in again["reason"]
    occupancy = access.occupancy(store)
    assert occupancy[0]["member_code"] == "M1"
    assert occupancy[0]["since_at"] == "10:00"
    out = tap(store, direction="out", at="12:00")
    assert out["allowed"]
    assert access.occupancy(store) == []
    stray_out = tap(store, direction="out", at="12:05")
    assert not stray_out["allowed"]


def test_kiln_room_needs_certificate_and_chemical_hours() -> None:
    store = seeded()
    issue(store, zones=["studio", "kiln_room", "chemical_store"])
    night = tap(store, zone="kiln_room", at="02:00")
    assert not night["allowed"]
    assert "operator certificate" in night["reason"]
    certifications.grant_cert(
        store,
        ACTOR,
        code="CERT1",
        member_ref="M1",
        fuel="electric",
        assessor="Lead",
        on="2026-04-01",
    )
    # Kiln room is around the clock for certificate holders.
    assert tap(store, zone="kiln_room", at="02:00")["allowed"]
    chem_night = tap(store, zone="chemical_store", at="20:00")
    assert not chem_night["allowed"]
    assert "09:00-17:00" in chem_night["reason"]
    assert tap(store, zone="chemical_store", at="10:00")["allowed"]


def test_member_status_checked_at_door() -> None:
    store = seeded()
    issue(store)
    members.change_status(store, ACTOR, "M1", "suspend")
    result = tap(store)
    assert not result["allowed"]
    assert "member is suspended" in result["reason"]


def test_lost_fob_killed_and_fee_invoiced() -> None:
    store = seeded()
    fob = issue(store)
    lost = access.report_lost(
        store, ACTOR, "FOB1", replacement_fee_cents=1500, on="2026-04-03"
    )
    assert lost["status"] == "lost"
    assert not tap(store)["allowed"]
    invoice = billing.charge_invoice(store, "access_fob_replacement", fob["id"])
    assert invoice is not None
    assert invoice["total_cents"] == 1500
    # A replacement fob can now be issued.
    assert issue(store, "FOB2")["status"] == "active"


def test_return_deposit_rules() -> None:
    store = seeded()
    issue(store, deposit_cents=2000)
    tap(store)
    with pytest.raises(ConflictError, match="tap out first"):
        access.return_fob(store, ACTOR, "FOB1", on="2026-04-05")
    tap(store, direction="out", at="11:00")
    with pytest.raises(ValidationError, match="forfeiture reason"):
        access.return_fob(store, ACTOR, "FOB1", deposit_refunded=False, on="2026-04-05")
    returned = access.return_fob(store, ACTOR, "FOB1", on="2026-04-05")
    assert returned["status"] == "returned"
    assert returned["deposit_refunded"] == 1
    with pytest.raises(TransitionError, match="cannot return"):
        access.return_fob(store, ACTOR, "FOB1")


def test_zone_grant_revoke_and_summary_and_cli(tmp_path) -> None:
    store = seeded()
    issue(store, deposit_cents=2000)
    fob = access.grant_zone(store, ACTOR, "FOB1", zone="glaze_room")
    assert "glaze_room" in fob["zones"]
    with pytest.raises(ConflictError, match="already opens"):
        access.grant_zone(store, ACTOR, "FOB1", zone="glaze_room")
    access.revoke_zone(store, ACTOR, "FOB1", zone="glaze_room")
    with pytest.raises(ValidationError, match="at least one zone"):
        access.revoke_zone(store, ACTOR, "FOB1", zone="studio")
    summary = access.access_summary(store)
    assert summary["deposits_held_cents"] == 2000

    db = str(tmp_path / "access.db")
    assert main(["--db", db, "init"]) == 0
    assert main(["--db", db, "--json", "access", "summary"]) == 0
    assert main(["--db", db, "access", "occupancy"]) == 0


def test_suspend_reinstate_and_filters() -> None:
    store = seeded()
    issue(store)
    suspended = access.suspend_fob(
        store, ACTOR, "FOB1", reason="dues dispute", on="2026-04-03"
    )
    assert suspended["status"] == "suspended"
    result = tap(store)
    assert not result["allowed"]
    assert "fob is suspended" in result["reason"]
    reinstated = access.reinstate_fob(
        store, ACTOR, "FOB1", reason="settled", on="2026-04-04"
    )
    assert reinstated["status"] == "active"
    assert tap(store)["allowed"]
    assert len(access.list_fobs(store, status="active")) == 1
    assert len(access.list_fobs(store, member_ref="M1")) == 1
    assert access.list_fobs(store, member_ref="M2") == []
    denied = access.denied_taps(store, since="2026-04-02")
    assert len(denied) == 1
    summary = access.access_summary(store)
    assert summary["inside_now"] == 1
    assert summary["denied_taps"] == 1


def test_forfeit_and_zone_errors() -> None:
    store = seeded()
    issue(store, deposit_cents=2000)
    with pytest.raises(ConflictError, match="does not open"):
        access.revoke_zone(store, ACTOR, "FOB1", zone="kiln_room")
    returned = access.return_fob(
        store,
        ACTOR,
        "FOB1",
        deposit_refunded=False,
        reason="fob damaged",
        on="2026-04-05",
    )
    assert returned["deposit_refunded"] == 0
    with pytest.raises(TransitionError, match="cannot change zones"):
        access.grant_zone(store, ACTOR, "FOB1", zone="glaze_room")
    with pytest.raises(TransitionError, match="cannot report"):
        access.report_lost(store, ACTOR, "FOB1")
