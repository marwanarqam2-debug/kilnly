"""CLI coverage for parties, provenance and volunteers end to end."""

from __future__ import annotations

from helpers import ACTOR, seed_clay, seed_glaze, seed_member

from kilnly import parties, pieces, provenance, volunteers
from kilnly.cli import main
from kilnly.store import Store


def run(db: str, *argv: str) -> int:
    return main(["--db", db, "--actor", ACTOR, *argv])


def read(db: str, *argv: str) -> int:
    return main(["--db", db, *argv])


def test_party_cli_full_lifecycle(tmp_path, capsys) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "kilnly.db")
    with Store(db) as store:
        seed_member(store, "HOST", name="Host")
        seed_member(store, "TEACH1", name="Teacher", kind="teacher")
    assert run(db, "init") == 0
    assert (
        run(
            db,
            "party",
            "quote",
            "CLI1",
            "--host",
            "HOST",
            "--event-on",
            "2027-02-13",
            "--guests",
            "8",
            "--price",
            "60",
            "--on",
            "2027-01-01",
        )
        == 0
    )
    assert (
        run(
            db,
            "party",
            "addon",
            "CLI1",
            "--kind",
            "glaze_session",
            "--price",
            "150",
        )
        == 0
    )
    assert (
        run(
            db,
            "party",
            "staff",
            "CLI1",
            "--member",
            "TEACH1",
            "--role",
            "lead",
        )
        == 0
    )
    assert run(db, "party", "confirm", "CLI1", "--on", "2027-01-02") == 0
    assert read(db, "party", "show", "CLI1") == 0
    assert read(db, "party", "list", "--status", "confirmed") == 0
    assert read(db, "party", "upcoming", "--on", "2027-02-01", "--days", "30") == 0
    assert (
        run(
            db,
            "party",
            "reschedule",
            "CLI1",
            "--event-on",
            "2027-02-20",
            "--on",
            "2027-01-10",
        )
        == 0
    )
    assert (
        run(
            db,
            "party",
            "complete",
            "CLI1",
            "--guests",
            "8",
            "--pieces-made",
            "16",
            "--pieces-broken",
            "1",
            "--on",
            "2027-02-20",
        )
        == 0
    )
    assert read(db, "party", "unclaimed", "--on", "2027-04-01") == 0
    assert run(db, "party", "pickup", "CLI1", "--on", "2027-03-01") == 0
    assert read(db, "party", "revenue") == 0
    assert (
        run(
            db,
            "party",
            "quote",
            "CLI2",
            "--host",
            "HOST",
            "--event-on",
            "2027-03-13",
            "--guests",
            "8",
            "--price",
            "60",
            "--on",
            "2027-01-01",
        )
        == 0
    )
    assert (
        run(
            db,
            "party",
            "cancel",
            "CLI2",
            "--reason",
            "changed plans",
            "--on",
            "2027-01-05",
        )
        == 0
    )
    assert read(db, "party", "summary", "--on", "2027-03-02") == 0
    out = capsys.readouterr().out
    assert "CLI1" in out
    assert "celebration" in out
    assert "parties: 2" in out


def test_provenance_cli_full_lifecycle(tmp_path, capsys) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "kilnly.db")
    with Store(db) as store:
        seed_member(store, "M1", name="Maya Potter")
        seed_clay(store)
        seed_glaze(store)
        pieces.add_piece(
            store,
            ACTOR,
            code="P1",
            member_ref="M1",
            clay_ref="STONE6",
            thrown_on="2026-03-01",
        )
        pieces.advance(store, ACTOR, "P1", "trim", on="2026-03-02")
        pieces.advance(store, ACTOR, "P1", "dry", on="2026-03-02")
        pieces.advance(store, ACTOR, "P1", "bisque", on="2026-03-10")
        pieces.advance(
            store,
            ACTOR,
            "P1",
            "glaze",
            glaze_ref="TENMOKU",
            on="2026-03-11",
        )
        pieces.advance(store, ACTOR, "P1", "glaze-fire", on="2026-03-15")
        pieces.advance(store, ACTOR, "P1", "finish", on="2026-03-16")
    assert (
        run(
            db,
            "provenance",
            "open",
            "PR1",
            "--piece",
            "P1",
            "--title",
            "Speckled mug",
            "--mark",
            "MP spiral",
            "--photos",
            "1",
            "--on",
            "2026-03-20",
        )
        == 0
    )
    assert run(db, "provenance", "photos", "PR1", "--count", "2") == 0
    assert run(db, "provenance", "issue", "PR1", "--on", "2026-03-21") == 0
    assert read(db, "provenance", "show", "PR1") == 0
    assert read(db, "provenance", "list", "--status", "issued") == 0
    assert (
        run(
            db,
            "provenance",
            "appraise",
            "PR1",
            "--appraiser",
            "Ada Valuer",
            "--value",
            "150",
            "--on",
            "2026-04-01",
        )
        == 0
    )
    assert (
        run(
            db,
            "provenance",
            "loan",
            "PR1",
            "--venue",
            "City Gallery",
            "--due-on",
            "2026-05-01",
            "--on",
            "2026-04-02",
        )
        == 0
    )
    assert read(db, "provenance", "overdue-loans", "--on", "2026-05-10") == 0
    assert (
        run(
            db,
            "provenance",
            "return",
            "PR1",
            "--condition",
            "excellent",
            "--on",
            "2026-05-11",
        )
        == 0
    )
    assert (
        run(
            db,
            "provenance",
            "transfer",
            "PR1",
            "--kind",
            "sale",
            "--to",
            "Bea Buyer",
            "--price",
            "120",
            "--on",
            "2026-05-12",
        )
        == 0
    )
    assert (
        run(
            db,
            "provenance",
            "condition",
            "PR1",
            "--kind",
            "damaged",
            "--condition",
            "fair",
            "--detail",
            "rim chip",
            "--on",
            "2026-06-01",
        )
        == 0
    )
    assert (
        run(
            db,
            "provenance",
            "reissue",
            "PR1",
            "--reason",
            "lost",
            "--on",
            "2026-06-02",
        )
        == 0
    )
    assert read(db, "provenance", "verify", "KLY-2026-0001-R1") == 0
    assert read(db, "provenance", "by-maker") == 0
    assert (
        run(
            db,
            "provenance",
            "revoke",
            "PR1",
            "--reason",
            "error",
            "--on",
            "2026-06-03",
        )
        == 0
    )
    assert read(db, "provenance", "summary", "--on", "2026-06-04") == 0
    out = capsys.readouterr().out
    assert "KLY-2026-0001" in out
    assert "valid" in out
    assert "provenance: 1 records" in out


def test_volunteer_cli_full_lifecycle(tmp_path, capsys) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "kilnly.db")
    with Store(db) as store:
        seed_member(store, "M1", name="Maya")
        volunteers.enroll(
            store,
            ACTOR,
            code="V1",
            member_ref="M1",
            skills="glaze_room,studio_tidy",
            on="2026-04-01",
        )
        volunteers.post_shift(
            store,
            ACTOR,
            code="S1",
            role="glaze_room",
            shift_on="2026-04-10",
            posted_on="2026-04-01",
        )
        volunteers.sign_up(store, ACTOR, "S1", volunteer_ref="V1", on="2026-04-02")
        volunteers.record_attendance(
            store, ACTOR, "S1", volunteer_ref="V1", on="2026-04-10"
        )
    assert read(db, "volunteer", "show", "V1") == 0
    assert read(db, "volunteer", "list") == 0
    assert read(db, "shift", "show", "S1") == 0
    assert read(db, "shift", "list", "--status", "completed") == 0
    assert read(db, "volunteer", "hours") == 0
    assert (
        run(
            db,
            "volunteer",
            "redeem",
            "V1",
            "--amount",
            "10",
            "--on",
            "2026-04-11",
        )
        == 0
    )
    assert run(db, "volunteer", "expire-credit", "--on", "2027-01-01") == 0
    assert (
        run(
            db,
            "shift",
            "post",
            "S2",
            "--role",
            "studio_tidy",
            "--shift-on",
            "2027-02-10",
            "--on",
            "2027-01-01",
        )
        == 0
    )
    assert read(db, "volunteer", "unfilled", "--on", "2027-02-01") == 0
    assert (
        run(db, "shift", "signup", "S2", "--volunteer", "V1", "--on", "2027-02-02") == 0
    )
    assert (
        run(
            db,
            "shift",
            "cancel-signup",
            "S2",
            "--volunteer",
            "V1",
            "--on",
            "2027-02-03",
        )
        == 0
    )
    assert (
        run(
            db,
            "shift",
            "cancel",
            "S2",
            "--reason",
            "studio closed",
            "--on",
            "2027-02-04",
        )
        == 0
    )
    assert run(db, "volunteer", "suspend", "V1", "--on", "2027-02-05") == 0
    assert run(db, "volunteer", "reinstate", "V1", "--on", "2027-02-06") == 0
    assert read(db, "volunteer", "summary", "--on", "2027-02-07") == 0
    assert run(db, "volunteer", "leave", "V1", "--on", "2027-02-08") == 0
    out = capsys.readouterr().out
    assert "V1" in out
    assert "volunteers: 1" in out
    # Domain state behind the CLI agrees.
    with Store(db) as store:
        assert parties.list_parties(store) == []
        assert provenance.list_records(store) == []
        volunteer = volunteers.get_volunteer(store, "V1")
        assert volunteer["status"] == "left"
        assert volunteer["credit_balance_cents"] == 0
