"""SQLite persistence: migrations, transactions and the audit trail.

One transaction boundary per mutation. ``Store.write`` opens
``BEGIN IMMEDIATE`` so check-then-write rules (overlap, balances,
state machines) re-read inside the lock; nested calls join the outer
transaction. Every mutation writes an audit row in the same
transaction, so a crash can never leave a change without attribution.

The database file is created 0600: it holds member contact details
and studio finances. A Store is safe to share between threads of one
process: the connection is opened check_same_thread=False and every
read and write runs under the store's re-entrant lock, so a mutation
and its audit row are never interleaved with another thread's work.
Separate processes coordinate through SQLite's own locking.
"""

from __future__ import annotations

import json
import logging
import os
import re
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from .errors import KilnlyError, ValidationError
from .schema import MIGRATIONS, SCHEMA_VERSION, TABLES
from .values import now_iso, require_text

logger = logging.getLogger("kilnly.store")

__all__ = [
    "SCHEMA_VERSION",
    "Store",
    "aggregates_by_parent",
    "lookup_code_or_id",
    "rows_by_id",
    "grouped_rows",
    "update_row",
]

# Aggregate expressions are SQL fragments, so they get the strictest
# validation of any dynamic identifier here: a closed character set,
# no placeholders, comments or statement separators, and none of the
# keywords that could turn an expression into a subquery or a write.
_AGGREGATE_EXPRESSION = re.compile(r"^[A-Za-z0-9_(),.*' =<>!+\-/]+$")
_AGGREGATE_ALIAS = re.compile(r"^[a-z_][a-z0-9_]*$")
_FORBIDDEN_SQL_WORDS = re.compile(
    r"\b(SELECT|INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|UNION|JOIN|FROM|"
    r"WHERE|GROUP|ORDER|LIMIT|PRAGMA|ATTACH|REPLACE|VALUES)\b",
    re.IGNORECASE,
)


def lookup_code_or_id(
    store: Store, table: str, ref: str | int, code_column: str = "code"
) -> dict[str, Any] | None:
    """Code-first lookup shared by coded entities.

    A purely numeric code stays reachable by code; the id is only a
    fallback. Table/column names come from closed literals at the
    call sites and are validated against the TABLES allowlist.
    """
    if table not in TABLES:
        raise KilnlyError(f"unknown table: {table}")
    if code_column not in {"code", "name"}:
        raise KilnlyError(f"unknown code column: {code_column}")
    row = None
    if isinstance(ref, str):
        row = store.one(
            f"SELECT * FROM {table} WHERE {code_column} = ?",  # noqa: S608
            (ref.strip(),),
        )
    if row is None and (isinstance(ref, int) or str(ref).strip().isdigit()):
        row = store.one(
            f"SELECT * FROM {table} WHERE id = ?",  # noqa: S608
            (int(ref),),
        )
    return row


def rows_by_id(store: Store, table: str, ids: list[int]) -> dict[int, dict[str, Any]]:
    """Batch-fetch rows by id in one query, keyed by id.

    List views decorate each row with related records; fetching those
    one row at a time is the classic N+1. Callers collect the ids,
    fetch once here, and join in memory. The table name is validated
    against the TABLES allowlist like every dynamic identifier.
    """
    if table not in TABLES:
        raise KilnlyError(f"unknown table: {table}")
    unique = sorted(set(ids))
    if not unique:
        return {}
    marks = ", ".join("?" for _ in unique)
    rows = store.all(
        f"SELECT * FROM {table} WHERE id IN ({marks})",  # noqa: S608
        tuple(unique),
    )
    return {int(row["id"]): row for row in rows}


def grouped_rows(
    store: Store,
    table: str,
    column: str,
    ids: list[int],
    allowed_columns: frozenset[str],
) -> dict[int, list[dict[str, Any]]]:
    """Batch-fetch child rows for many parents in one query, grouped.

    The one-to-many sibling of rows_by_id: invoice lines for a page of
    invoices, segments for a page of schedules. Table and column are
    validated against the TABLES allowlist and the caller's closed
    column set, like every dynamic identifier here.
    """
    if table not in TABLES:
        raise KilnlyError(f"unknown table: {table}")
    if column not in allowed_columns:
        raise KilnlyError(f"column not allowed on {table}: {column}")
    unique = sorted(set(ids))
    grouped: dict[int, list[dict[str, Any]]] = {key: [] for key in unique}
    if not unique:
        return grouped
    marks = ", ".join("?" for _ in unique)
    rows = store.all(
        f"SELECT * FROM {table} WHERE {column} IN ({marks}) ORDER BY id",  # noqa: S608
        tuple(unique),
    )
    for row in rows:
        grouped[int(row[column])].append(row)
    return grouped


def aggregates_by_parent(
    store: Store,
    table: str,
    parent_column: str,
    select_expressions: dict[str, str],
    ids: list[int],
    *,
    allowed_columns: frozenset[str],
    where: str = "",
    params: tuple[Any, ...] = (),
) -> dict[int, dict[str, Any]]:
    """GROUP BY aggregates for many parents in one query, keyed by parent.

    The aggregate sibling of grouped_rows: counts, sums and maxima a
    list view decorates each row with (batches per blunger, lines per
    invoice) without one query per parent. ``select_expressions`` maps
    result alias to aggregate expression, e.g.
    ``{"batches": "COUNT(*)", "dry_kg": "COALESCE(SUM(dry_kg_tenths), 0)"}``;
    expressions are closed literals at the call site and are validated
    against a strict character/keyword allowlist (no placeholders --
    bind values through ``where``/``params`` instead, e.g.
    ``where="status = ?", params=("active",)``). Table and parent
    column are validated against TABLES and the caller's closed column
    set, like every dynamic identifier here. Parents with no child
    rows are absent from the result; callers use ``.get(parent_id)``
    and treat ``None`` as the zero aggregate, exactly as a per-parent
    query returning no group would.
    """
    if table not in TABLES:
        raise KilnlyError(f"unknown table: {table}")
    if parent_column not in allowed_columns:
        raise KilnlyError(f"column not allowed on {table}: {parent_column}")
    if not select_expressions:
        raise KilnlyError("aggregates_by_parent needs at least one expression")
    for alias, expression in select_expressions.items():
        if not _AGGREGATE_ALIAS.match(alias) or alias == parent_column:
            raise KilnlyError(f"aggregate alias not allowed: {alias}")
        if (
            not _AGGREGATE_EXPRESSION.match(expression)
            or "--" in expression
            or _FORBIDDEN_SQL_WORDS.search(expression)
        ):
            raise KilnlyError(f"aggregate expression not allowed: {expression}")
    if where and (";" in where or "--" in where or where.count("?") != len(params)):
        raise KilnlyError(f"aggregate filter not allowed: {where}")
    unique = sorted(set(ids))
    if not unique:
        return {}
    marks = ", ".join("?" for _ in unique)
    columns = ", ".join(
        f"{expression} AS {alias}" for alias, expression in select_expressions.items()
    )
    extra = f" AND ({where})" if where else ""
    rows = store.all(
        f"SELECT {parent_column}, {columns} FROM {table}"  # noqa: S608
        f" WHERE {parent_column} IN ({marks}){extra}"
        f" GROUP BY {parent_column}",
        (*unique, *params),
    )
    return {int(row[parent_column]): row for row in rows}


def update_row(
    store: Store,
    table: str,
    row_id: int,
    updates: dict[str, Any],
    allowed_columns: frozenset[str],
) -> None:
    """Update one row from a dict, columns checked against an allowlist.

    Dynamic column names are the one place SQL cannot use a
    placeholder, so the caller states the closed set of columns it
    may touch and anything outside it is refused before the SQL is
    built — convention becomes enforcement.
    """
    if table not in TABLES:
        raise KilnlyError(f"unknown table: {table}")
    if not updates:
        return
    unknown = sorted(set(updates) - allowed_columns)
    if unknown:
        raise KilnlyError(f"columns not allowed on {table}: {', '.join(unknown)}")
    assignments = ", ".join(f"{column} = ?" for column in updates)
    store.conn.execute(
        f"UPDATE {table} SET {assignments} WHERE id = ?",  # noqa: S608
        (*updates.values(), row_id),
    )


class Store:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._lock = threading.RLock()
        self._depth = 0
        existed = self.path.exists()
        self.conn = sqlite3.connect(
            self.path, isolation_level=None, check_same_thread=False
        )
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.execute("PRAGMA busy_timeout = 5000")
        if not existed and str(path) != ":memory:":
            os.chmod(self.path, 0o600)
        self._migrate()

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> Store:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # -- schema -----------------------------------------------------
    def _migrate(self) -> None:
        row = self.conn.execute("PRAGMA user_version").fetchone()
        version = int(row[0])
        if version > SCHEMA_VERSION:
            raise KilnlyError(
                f"database schema v{version} is newer than this Kilnly"
                f" (v{SCHEMA_VERSION}); upgrade Kilnly first"
            )
        while version < SCHEMA_VERSION:
            self.conn.execute("BEGIN IMMEDIATE")
            try:
                for statement in MIGRATIONS[version]:
                    self.conn.execute(statement)
                self.conn.execute(f"PRAGMA user_version = {version + 1}")
                self.conn.execute("COMMIT")
            except BaseException:
                self.conn.execute("ROLLBACK")
                raise
            version += 1

    @property
    def schema_version(self) -> int:
        row = self.conn.execute("PRAGMA user_version").fetchone()
        return int(row[0])

    # -- reads ------------------------------------------------------
    def one(self, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
        with self._lock:
            row = self.conn.execute(sql, params).fetchone()
        return dict(row) if row is not None else None

    def all(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        with self._lock:
            rows = self.conn.execute(sql, params).fetchall()
        return [dict(row) for row in rows]

    # -- writes -----------------------------------------------------
    @contextmanager
    def write(
        self,
        actor: str,
        action: str,
        entity: str,
        entity_id: int | None = None,
        detail: dict[str, Any] | None = None,
    ) -> Iterator[None]:
        """Run a mutation and its audit row in one transaction.

        The actor is required: an unattributed change is a bug, not a
        convenience. Nested write blocks join the outer transaction
        and still record their own audit row.
        """
        actor = require_text(actor, "actor")
        with self._lock:
            outermost = self._depth == 0
            if outermost:
                self.conn.execute("BEGIN IMMEDIATE")
            self._depth += 1
            try:
                yield
                self.conn.execute(
                    "INSERT INTO audit_log"
                    " (actor, action, entity, entity_id, detail, created_at)"
                    " VALUES (?, ?, ?, ?, ?, ?)",
                    (
                        actor,
                        action,
                        entity,
                        entity_id,
                        json.dumps(detail or {}, sort_keys=True),
                        now_iso(),
                    ),
                )
            except BaseException:
                self._depth -= 1
                if outermost:
                    self.conn.execute("ROLLBACK")
                    logger.warning("rolled back %s on %s by %s", action, entity, actor)
                raise
            self._depth -= 1
            if outermost:
                self.conn.execute("COMMIT")
                logger.info("committed %s on %s by %s", action, entity, actor)

    def audit_trail(self, entity: str = "", limit: int = 50) -> list[dict[str, Any]]:
        if limit < 1:
            raise ValidationError("limit must be at least 1")
        if entity:
            return self.all(
                "SELECT * FROM audit_log WHERE entity = ?" " ORDER BY id DESC LIMIT ?",
                (entity, limit),
            )
        return self.all("SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,))
