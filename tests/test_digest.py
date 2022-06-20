"""Digest aggregation, JSON export, backup and restore verification."""

from __future__ import annotations

import json
import os
import sqlite3
import stat

import pytest
from helpers import (
    ACTOR,
    make_store,
    seed_clay,
    seed_glaze,
    seed_glazed_piece,
    seed_member,
)

from kilnly import bookings, dataops, digest, maintenance, materials, pieces, sales
from kilnly.cli import main
from kilnly.errors import NotFoundError, ValidationError
from kilnly.schema import SCHEMA_VERSION, TABLES
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store)
    seed_clay(store)
    seed_glaze(store)
    seed_glazed_piece(store, code="P1")
    pieces.advance(store, ACTOR, "P1", "glaze-fire", on="2026-03-15")
    pieces.advance(store, ACTOR, "P1", "finish", on="2026-03-16", price_cents=10000)
    sales.record_sale(store, ACTOR, piece_ref="P1", buyer="Ana", on="2026-03-20")
    bookings.add_resource(
        store, ACTOR, code="W1", name="Wheel 1", hourly_rate_cents=1000
    )
    bookings.add_booking(
        store,
        ACTOR,
        member_ref="M1",
        resource_ref="W1",
        on="2026-03-21",
        start="09:00",
        end="11:00",
    )
    materials.add_material(
        store,
        ACTOR,
        code="SILICA",
        name="silica",
        reorder_grams=5000,
    )
    maintenance.add_task(
        store,
        ACTOR,
        code="VENT",
        title="Clean kiln vent",
        due_on="2026-03-10",
    )
    return store


def test_digest_aggregates_window_and_attention() -> None:
    store = seeded()
    report = digest.studio_digest(
        store, since="2026-03-01", until="2026-03-31", on="2026-03-31"
    )
    assert report["days"] == 31
    assert report["pieces_by_status"] == {"sold": 1}
    assert report["finished_in_window"] == 1
    assert report["sold_in_window"] == 1
    assert report["retail_cents"] == 10000
    assert report["revenue_cents"] == 10000
    assert report["bookings"] == 1
    assert report["booked_minutes"] == 120
    assert report["active_resources"] == 1
    assert 0 < report["utilisation_tenths"] < 1000
    attention = report["attention"]
    assert attention["overdue_maintenance"] == 1
    assert attention["low_stock"] == 1
    assert attention["low_stock_codes"] == ["SILICA"]
    assert attention["safety_never_done"] > 0
    with pytest.raises(ValidationError, match="before since"):
        digest.studio_digest(store, since="2026-04-01", until="2026-03-01")


def test_export_json_private_and_complete(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = seeded()
    path = tmp_path / "export.json"
    result = dataops.export_json(store, ACTOR, path)
    assert result["schema_version"] == SCHEMA_VERSION
    assert result["tables"] == len(TABLES)
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    payload = json.loads(path.read_text())
    assert set(payload["tables"]) == set(TABLES)
    assert payload["tables"]["members"][0]["code"] == "M1"
    actions = [row["action"] for row in payload["tables"]["audit_log"]]
    assert "data.export" in actions


def test_backup_and_verify_round_trip(tmp_path) -> None:  # type: ignore[no-untyped-def]
    db = tmp_path / "studio.db"
    with Store(db) as store:
        seed_member(store)
        backup = tmp_path / "backup.db"
        result = dataops.backup_database(store, ACTOR, backup)
        assert result["integrity"] == "ok"
        assert stat.S_IMODE(os.stat(backup).st_mode) == 0o600
        with pytest.raises(ValidationError, match="already exists"):
            dataops.backup_database(store, ACTOR, backup)
        with pytest.raises(ValidationError, match="must not be the database"):
            dataops.backup_database(store, ACTOR, db)
    verdict = dataops.verify_backup(backup)
    assert verdict["ok"] is True
    assert verdict["schema_version"] == SCHEMA_VERSION
    assert verdict["rows"] > 0
    # The backup opens as a working store with the data intact.
    with Store(backup) as restored:
        assert restored.one("SELECT code FROM members")["code"] == "M1"


def test_verify_refuses_missing_corrupt_and_newer(tmp_path) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(NotFoundError, match="not found"):
        dataops.verify_backup(tmp_path / "nope.db")
    corrupt = tmp_path / "corrupt.db"
    corrupt.write_bytes(b"this is not sqlite at all" * 10)
    with pytest.raises(ValidationError, match="not a readable"):
        dataops.verify_backup(corrupt)
    newer = tmp_path / "newer.db"
    with Store(newer) as store:
        seed_member(store)
    conn = sqlite3.connect(newer)
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 5}")
    conn.commit()
    conn.close()
    verdict = dataops.verify_backup(newer)
    assert verdict["ok"] is False
    assert "newer" in verdict["problems"][0]


def test_digest_and_data_cli(tmp_path, capsys) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "studio.db")
    base = ["--db", db, "--actor", "front-desk"]
    assert main(base + ["init"]) == 0
    assert main(base + ["member", "add", "M1", "--name", "Maya"]) == 0
    assert (
        main(["--db", db, "digest", "--since", "2026-03-01", "--until", "2026-03-31"])
        == 0
    )
    assert "studio digest 2026-03-01 to 2026-03-31" in capsys.readouterr().out
    export_path = str(tmp_path / "out.json")
    assert main(base + ["data", "export", export_path]) == 0
    assert "exported" in capsys.readouterr().out
    backup_path = str(tmp_path / "backup.db")
    assert main(base + ["data", "backup", backup_path]) == 0
    assert main(["--db", db, "data", "verify", backup_path]) == 0
    assert "OK, integrity ok" in capsys.readouterr().out
    # Export without an actor is refused.
    assert main(["--db", db, "data", "export", export_path]) == 2
