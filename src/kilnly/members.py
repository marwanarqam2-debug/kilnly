"""Studio members: the people who throw, glaze and pay.

A member is registered by a short code used on ware tags and shelf
labels. Kind distinguishes full members from students, teachers and
guests; status moves active -> suspended -> active, or active ->
left. A member who has left cannot be reactivated under the same
record: they rejoin as a new registration so history stays honest.
Only active members may book wheels, rent shelves or commission
ware; other modules check through ``require_active``.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Any

from .errors import NotFoundError, TransitionError, conflict_or_validation
from .store import Store, lookup_code_or_id
from .values import (
    now_iso,
    optional_email,
    parse_date,
    require_choice,
    require_code,
    require_text,
)

KINDS = ("member", "student", "teacher", "guest")
STATUSES = ("active", "suspended", "left")
_TRANSITIONS = {
    "suspend": (("active",), "suspended"),
    "reactivate": (("suspended",), "active"),
    "leave": (("active", "suspended"), "left"),
}


def add_member(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    email: str = "",
    kind: str = "member",
    joined_on: str | date | None = None,
) -> dict[str, Any]:
    code = require_code(code, "member code")
    name = require_text(name, "member name")
    email = optional_email(email)
    kind = require_choice(kind, KINDS, "member kind")
    joined = parse_date(joined_on, "joined date") if joined_on else date.today()
    try:
        with store.write(actor, "member.add", "member", detail={"code": code}):
            cursor = store.conn.execute(
                "INSERT INTO members"
                " (code, name, email, kind, status, joined_on, created_at)"
                " VALUES (?, ?, ?, ?, 'active', ?, ?)",
                (code, name, email, kind, joined.isoformat(), now_iso()),
            )
            member_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"member code already exists: {code}"
        ) from exc
    return get_member(store, member_id)


def get_member(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "members", ref)
    if row is None:
        raise NotFoundError(f"member not found: {ref}")
    return row


def require_active(store: Store, ref: str | int) -> dict[str, Any]:
    member = get_member(store, ref)
    if member["status"] != "active":
        raise TransitionError(
            f"member {member['code']} is {member['status']}, not active"
        )
    return member


def list_members(
    store: Store, *, status: str = "", kind: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, STATUSES, "member status"))
    if kind:
        clauses.append("kind = ?")
        params.append(require_choice(kind, KINDS, "member kind"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    return store.all(
        f"SELECT * FROM members{where} ORDER BY code",  # noqa: S608
        tuple(params),
    )


def change_status(
    store: Store, actor: str, ref: str | int, action: str
) -> dict[str, Any]:
    if action not in _TRANSITIONS:
        raise TransitionError(f"unknown member action: {action}")
    allowed_from, target = _TRANSITIONS[action]
    with store.write(actor, f"member.{action}", "member"):
        member = get_member(store, ref)
        if member["status"] not in allowed_from:
            raise TransitionError(f"cannot {action} a member who is {member['status']}")
        store.conn.execute(
            "UPDATE members SET status = ? WHERE id = ?",
            (target, member["id"]),
        )
    return get_member(store, member["id"])
