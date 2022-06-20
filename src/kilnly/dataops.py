"""Data export, backup and restore verification.

The database holds member contact details and studio finances, so
every file this module writes is mode 0600, like the database
itself. Export is a JSON snapshot of every table with the schema
and package versions, for inspection or migration. Backup uses
SQLite's online backup API, so it is consistent even while the
studio is working, and is integrity-checked before it is reported
good. Verify opens a candidate backup read-only and refuses —
loudly, before anyone restores over a working database — a file
that is missing, corrupt, or from a newer schema than this Kilnly
understands. Export and backup are attributed in the audit trail
before the snapshot is taken, so the copy itself records who made
it and when.
"""

from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path
from typing import Any

from . import __version__
from .errors import KilnlyError, NotFoundError, ValidationError
from .schema import SCHEMA_VERSION, TABLES
from .store import Store
from .values import now_iso


def _write_private(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, payload)
    finally:
        os.close(fd)
    os.chmod(path, 0o600)


def export_json(store: Store, actor: str, path: str | Path) -> dict[str, Any]:
    """Write every table to a 0600 JSON file, audit row included."""
    target = Path(path)
    if store.path != Path(":memory:") and target.resolve() == store.path.resolve():
        raise ValidationError("export path must not be the database itself")
    with store.write(actor, "data.export", "database", detail={"path": str(target)}):
        pass
    tables: dict[str, list[dict[str, Any]]] = {}
    for table in sorted(TABLES):
        tables[table] = store.all(f"SELECT * FROM {table} ORDER BY id")  # noqa: S608
    payload = {
        "kilnly_version": __version__,
        "schema_version": SCHEMA_VERSION,
        "exported_at": now_iso(),
        "exported_by": actor,
        "tables": tables,
    }
    encoded = json.dumps(payload, indent=2, sort_keys=True).encode("utf-8")
    _write_private(target, encoded + b"\n")
    return {
        "path": str(target),
        "schema_version": SCHEMA_VERSION,
        "tables": len(tables),
        "rows": sum(len(rows) for rows in tables.values()),
        "bytes": target.stat().st_size,
    }


def backup_database(store: Store, actor: str, path: str | Path) -> dict[str, Any]:
    """Consistent 0600 backup via the SQLite backup API, verified."""
    target = Path(path)
    if store.path != Path(":memory:") and target.resolve() == store.path.resolve():
        raise ValidationError("backup path must not be the database itself")
    if target.exists():
        raise ValidationError(f"backup already exists: {target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    with store.write(actor, "data.backup", "database", detail={"path": str(target)}):
        pass
    destination = sqlite3.connect(target)
    try:
        store.conn.backup(destination)
    finally:
        destination.close()
    os.chmod(target, 0o600)
    verdict = verify_backup(target)
    if not verdict["ok"]:
        raise KilnlyError(
            f"backup at {target} failed verification: {verdict['problems']}"
        )
    return {
        "path": str(target),
        "schema_version": verdict["schema_version"],
        "tables": verdict["tables"],
        "rows": verdict["rows"],
        "bytes": target.stat().st_size,
        "integrity": verdict["integrity"],
    }


def verify_backup(path: str | Path) -> dict[str, Any]:
    """Check a backup without touching it: integrity, schema, tables."""
    target = Path(path)
    if not target.exists():
        raise NotFoundError(f"backup not found: {target}")
    problems: list[str] = []
    uri = f"file:{target}?mode=ro"
    try:
        conn = sqlite3.connect(uri, uri=True)
    except sqlite3.Error as exc:
        raise ValidationError(f"cannot open backup {target}: {exc}") from exc
    try:
        try:
            integrity = str(conn.execute("PRAGMA integrity_check").fetchone()[0])
            version = int(conn.execute("PRAGMA user_version").fetchone()[0])
            present = {
                str(row[0])
                for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                )
            }
        except sqlite3.DatabaseError as exc:
            raise ValidationError(
                f"{target} is not a readable Kilnly database: {exc}"
            ) from exc
        if integrity != "ok":
            problems.append(f"integrity check: {integrity}")
        if version > SCHEMA_VERSION:
            problems.append(
                f"schema v{version} is newer than this Kilnly"
                f" (v{SCHEMA_VERSION}); upgrade before restoring"
            )
        missing = sorted(TABLES - present)
        if version == SCHEMA_VERSION and missing:
            problems.append(f"missing tables: {', '.join(missing)}")
        rows = 0
        for table in sorted(TABLES & present):
            rows += int(
                conn.execute(
                    f"SELECT COUNT(*) FROM {table}"  # noqa: S608
                ).fetchone()[0]
            )
    finally:
        conn.close()
    return {
        "path": str(target),
        "ok": not problems,
        "problems": problems,
        "integrity": integrity,
        "schema_version": version,
        "current_schema_version": SCHEMA_VERSION,
        "tables": len(TABLES & present),
        "rows": rows,
    }
