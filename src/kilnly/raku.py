"""Raku firing sessions: hot pulls, reduction bins and crackle.

Raku is not a kiln load that cools in place. Bisqued, glazed ware
is heated fast in a gas or wood kiln, pulled glowing with tongs at
around 950 C, and dropped into a bin of combustible material where
the glaze crackles and the exposed clay blackens in reduction.
That makes a session a safety exercise as much as a firing: a lead
and a different safety officer, a PPE check before the burner
lights, a bin for every six pieces, and no food ware ever, because
a crackled raku surface is porous and its glazes are not food-safe.

The session walks planned -> firing -> reducing -> cooling ->
completed (or cancelled while planned). Pieces enter only in the
state their technique needs: crackle and copper-matte glazes on
glazed ware, horsehair and naked raku straight from bisque. Every
piece must be pulled before reduction begins, every result must be
recorded before the session completes, and the report shows which
techniques actually succeed and what the session fees came to.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Any

from . import kilns, members, pieces
from .errors import (
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .store import (
    Store,
    grouped_rows,
    lookup_code_or_id,
    rows_by_id,
    update_row,
)
from .values import now_iso, parse_date, require_choice, require_code, require_range

STATUSES = ("planned", "firing", "reducing", "cooling", "completed", "cancelled")
OPEN_STATUSES = ("planned", "firing", "reducing", "cooling")
TECHNIQUES = ("crackle", "copper_matte", "naked", "horsehair", "ferric")
GLAZED_TECHNIQUES = ("crackle", "copper_matte", "ferric")
REDUCTION_MATERIALS = ("sawdust", "newspaper", "straw", "leaves", "none")
OUTCOMES = ("pending", "success", "cracked", "shattered", "underfired", "overfired")
PIECES_PER_BIN = 6
PULL_TOLERANCE_C = 75
_SESSION_COLUMNS = frozenset(
    {"status", "ppe_checked", "started_on", "completed_on", "cancel_reason"}
)
_ENTRY_COLUMNS = frozenset(
    {"pull_temp_c", "reduction_minutes", "outcome", "crackle_rating", "note"}
)


def _entries(store: Store, session_id: int) -> list[dict[str, Any]]:
    rows = store.all(
        "SELECT e.*, p.code AS piece_code, p.form AS piece_form"
        " FROM raku_pieces e JOIN pieces p ON p.id = e.piece_id"
        " WHERE e.session_id = ? ORDER BY e.id",
        (session_id,),
    )
    return rows


def _decorate_rows(store: Store, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Decorate session rows, batch-fetching kilns, members, entries."""
    kiln_rows = rows_by_id(store, "kilns", [int(row["kiln_id"]) for row in rows])
    member_rows = rows_by_id(
        store,
        "members",
        [int(row["lead_member_id"]) for row in rows]
        + [int(row["safety_member_id"]) for row in rows],
    )
    entries_by_session = grouped_rows(
        store,
        "raku_pieces",
        "session_id",
        [int(row["id"]) for row in rows],
        frozenset({"session_id"}),
    )
    decorated = []
    for row in rows:
        entries = entries_by_session[int(row["id"])]
        successes = sum(1 for e in entries if e["outcome"] == "success")
        decorated.append(
            {
                **row,
                "kiln_code": kiln_rows[int(row["kiln_id"])]["code"],
                "lead_code": member_rows[int(row["lead_member_id"])]["code"],
                "safety_code": member_rows[int(row["safety_member_id"])]["code"],
                "pieces": len(entries),
                "pulled": sum(1 for e in entries if e["pull_temp_c"] is not None),
                "successes": successes,
                "bins_needed": -(-len(entries) // PIECES_PER_BIN) if entries else 0,
                "fees_cents": len(entries) * int(row["fee_cents_per_piece"]),
            }
        )
    return decorated


def get_session(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "raku_sessions", ref)
    if row is None:
        raise NotFoundError(f"raku session not found: {ref}")
    return _decorate_rows(store, [row])[0]


def list_sessions(
    store: Store, *, status: str = "", kiln_ref: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, STATUSES, "raku status"))
    if kiln_ref:
        clauses.append("kiln_id = ?")
        params.append(kilns.get_kiln(store, kiln_ref)["id"])
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM raku_sessions{where} ORDER BY scheduled_on, code",  # noqa: S608
        tuple(params),
    )
    return _decorate_rows(store, rows)


def add_session(
    store: Store,
    actor: str,
    *,
    code: str,
    kiln_ref: str | int,
    lead_ref: str | int,
    safety_ref: str | int,
    scheduled_on: str | date,
    target_temp_c: int = 950,
    reduction_material: str = "sawdust",
    bin_count: int = 1,
    fee_cents_per_piece: int = 0,
    note: str = "",
) -> dict[str, Any]:
    code = require_code(code, "raku session code")
    require_range(target_temp_c, 850, 1100, "target temperature C")
    reduction_material = require_choice(
        reduction_material, REDUCTION_MATERIALS, "reduction material"
    )
    require_range(bin_count, 1, 20, "bin count")
    require_range(fee_cents_per_piece, 0, 100000, "fee per piece cents")
    scheduled = parse_date(scheduled_on, "scheduled on")
    try:
        with store.write(actor, "raku.add", "raku_session", detail={"code": code}):
            kiln = kilns.require_active(store, kiln_ref)
            if kiln["fuel"] == "electric":
                raise ValidationError(
                    f"kiln {kiln['code']} is electric; raku needs a gas or"
                    " wood kiln that can be opened hot and ramped fast"
                )
            lead = members.require_active(store, lead_ref)
            safety = members.require_active(store, safety_ref)
            if lead["id"] == safety["id"]:
                raise ValidationError(
                    "the safety officer must be a different member from"
                    " the session lead"
                )
            cursor = store.conn.execute(
                "INSERT INTO raku_sessions (code, kiln_id, lead_member_id,"
                " safety_member_id, scheduled_on, target_temp_c,"
                " reduction_material, bin_count, fee_cents_per_piece,"
                " status, note, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'planned', ?, ?)",
                (
                    code,
                    kiln["id"],
                    lead["id"],
                    safety["id"],
                    scheduled.isoformat(),
                    target_temp_c,
                    reduction_material,
                    bin_count,
                    fee_cents_per_piece,
                    note.strip(),
                    now_iso(),
                ),
            )
            session_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"raku session code already exists: {code}"
        ) from exc
    return get_session(store, session_id)


def add_piece(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    piece_ref: str | int,
    technique: str = "crackle",
) -> dict[str, Any]:
    technique = require_choice(technique, TECHNIQUES, "raku technique")
    try:
        with store.write(actor, "raku.add_piece", "raku_piece"):
            session = get_session(store, ref)
            if session["status"] != "planned":
                raise TransitionError(
                    f"session {session['code']} is {session['status']};"
                    " pieces join only while planned"
                )
            piece = pieces.get_piece(store, piece_ref)
            if piece["food_ware"]:
                raise ValidationError(
                    f"piece {piece['code']} is food ware; raku surfaces"
                    " are porous and never food-safe"
                )
            needed = "glazed" if technique in GLAZED_TECHNIQUES else "bisque_fired"
            allowed = (needed,) if needed == "glazed" else (needed, "glazed")
            if piece["status"] not in allowed:
                raise ValidationError(
                    f"{technique} raku needs {needed} ware; piece"
                    f" {piece['code']} is {piece['status']}"
                )
            clash = store.one(
                "SELECT s.code AS code FROM raku_pieces e"
                " JOIN raku_sessions s ON s.id = e.session_id"
                " WHERE e.piece_id = ? AND s.status IN"
                " ('planned', 'firing', 'reducing', 'cooling')",
                (piece["id"],),
            )
            if clash is not None:
                raise ValidationError(
                    f"piece {piece['code']} is already in open raku"
                    f" session {clash['code']}"
                )
            if session["pieces"] + 1 > int(session["bin_count"]) * PIECES_PER_BIN:
                raise ValidationError(
                    f"{session['bin_count']} reduction bins hold"
                    f" {int(session['bin_count']) * PIECES_PER_BIN} pieces;"
                    " add a bin or another session"
                )
            cursor = store.conn.execute(
                "INSERT INTO raku_pieces (session_id, piece_id, technique,"
                " outcome, created_at) VALUES (?, ?, ?, 'pending', ?)",
                (session["id"], piece["id"], technique, now_iso()),
            )
            entry_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, "piece is already in this raku session"
        ) from exc
    return _entry(store, entry_id)


def _entry(store: Store, entry_id: int) -> dict[str, Any]:
    row = store.one(
        "SELECT e.*, p.code AS piece_code, s.code AS session_code"
        " FROM raku_pieces e JOIN pieces p ON p.id = e.piece_id"
        " JOIN raku_sessions s ON s.id = e.session_id WHERE e.id = ?",
        (entry_id,),
    )
    if row is None:  # pragma: no cover - just written
        raise NotFoundError("raku entry vanished")
    return row


def _find_entry(
    store: Store, session: dict[str, Any], piece_ref: str | int
) -> dict[str, Any]:
    piece = pieces.get_piece(store, piece_ref)
    row = store.one(
        "SELECT id FROM raku_pieces WHERE session_id = ? AND piece_id = ?",
        (session["id"], piece["id"]),
    )
    if row is None:
        raise NotFoundError(
            f"piece {piece['code']} is not in session {session['code']}"
        )
    return _entry(store, int(row["id"]))


def check_ppe(store: Store, actor: str, ref: str | int) -> dict[str, Any]:
    with store.write(actor, "raku.check_ppe", "raku_session"):
        session = get_session(store, ref)
        if session["status"] != "planned":
            raise TransitionError(
                f"session {session['code']} is {session['status']};"
                " the PPE check happens before firing"
            )
        update_row(
            store,
            "raku_sessions",
            int(session["id"]),
            {"ppe_checked": 1},
            _SESSION_COLUMNS,
        )
    return get_session(store, ref)


def start_firing(
    store: Store, actor: str, ref: str | int, *, on: str | date
) -> dict[str, Any]:
    started = parse_date(on, "started on")
    with store.write(actor, "raku.start", "raku_session"):
        session = get_session(store, ref)
        if session["status"] != "planned":
            raise TransitionError(
                f"session {session['code']} is {session['status']}," " not planned"
            )
        if not session["ppe_checked"]:
            raise ValidationError(
                "PPE check is not recorded; gloves, tongs, face shield"
                " and a clear pull path come before the burner"
            )
        if session["pieces"] == 0:
            raise ValidationError("a raku session with no pieces cannot fire")
        if started.isoformat() < str(session["scheduled_on"]):
            raise ValidationError(
                f"session is scheduled for {session['scheduled_on']};"
                " it cannot start earlier"
            )
        kilns.require_active(store, int(session["kiln_id"]))
        update_row(
            store,
            "raku_sessions",
            int(session["id"]),
            {"status": "firing", "started_on": started.isoformat()},
            _SESSION_COLUMNS,
        )
    return get_session(store, ref)


def pull_piece(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    piece_ref: str | int,
    pull_temp_c: int,
) -> dict[str, Any]:
    require_range(pull_temp_c, 700, 1200, "pull temperature C")
    with store.write(actor, "raku.pull", "raku_piece"):
        session = get_session(store, ref)
        if session["status"] != "firing":
            raise TransitionError(
                f"session {session['code']} is {session['status']};"
                " pieces are pulled while firing"
            )
        entry = _find_entry(store, session, piece_ref)
        if entry["pull_temp_c"] is not None:
            raise TransitionError(
                f"piece {entry['piece_code']} was already pulled at"
                f" {entry['pull_temp_c']} C"
            )
        target = int(session["target_temp_c"])
        if abs(pull_temp_c - target) > PULL_TOLERANCE_C:
            raise ValidationError(
                f"pull at {pull_temp_c} C is more than {PULL_TOLERANCE_C} C"
                f" from the {target} C target; the glaze will not have"
                " melted or will have run"
            )
        update_row(
            store,
            "raku_pieces",
            int(entry["id"]),
            {"pull_temp_c": pull_temp_c},
            _ENTRY_COLUMNS,
        )
    return _entry(store, int(entry["id"]))


def begin_reduction(store: Store, actor: str, ref: str | int) -> dict[str, Any]:
    with store.write(actor, "raku.reduce", "raku_session"):
        session = get_session(store, ref)
        if session["status"] != "firing":
            raise TransitionError(
                f"session {session['code']} is {session['status']}," " not firing"
            )
        entries = _entries(store, int(session["id"]))
        unpulled = [e["piece_code"] for e in entries if e["pull_temp_c"] is None]
        if unpulled:
            raise ValidationError("pieces still in the kiln: " + ", ".join(unpulled))
        needs_bin = any(e["technique"] != "horsehair" for e in entries)
        if needs_bin and session["reduction_material"] == "none":
            raise ValidationError(
                "reduction material is 'none' but these techniques need"
                " a combustible bin"
            )
        update_row(
            store,
            "raku_sessions",
            int(session["id"]),
            {"status": "reducing"},
            _SESSION_COLUMNS,
        )
    return get_session(store, ref)


def record_result(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    piece_ref: str | int,
    outcome: str,
    reduction_minutes: int = 0,
    crackle_rating: int | None = None,
    note: str = "",
) -> dict[str, Any]:
    outcome = require_choice(outcome, OUTCOMES[1:], "raku outcome")
    require_range(reduction_minutes, 0, 180, "reduction minutes")
    if crackle_rating is not None:
        require_range(crackle_rating, 0, 5, "crackle rating")
    with store.write(actor, "raku.result", "raku_piece"):
        session = get_session(store, ref)
        if session["status"] not in ("reducing", "cooling"):
            raise TransitionError(
                f"session {session['code']} is {session['status']};"
                " results are recorded while reducing or cooling"
            )
        entry = _find_entry(store, session, piece_ref)
        if entry["outcome"] != "pending":
            raise TransitionError(
                f"piece {entry['piece_code']} already has outcome"
                f" {entry['outcome']}"
            )
        if entry["technique"] != "horsehair" and reduction_minutes == 0:
            raise ValidationError("reduction minutes are required for bin-reduced ware")
        if (
            entry["technique"] == "crackle"
            and outcome == "success"
            and crackle_rating is None
        ):
            raise ValidationError(
                "a successful crackle piece needs its crackle rating 0-5"
            )
        update_row(
            store,
            "raku_pieces",
            int(entry["id"]),
            {
                "outcome": outcome,
                "reduction_minutes": reduction_minutes,
                "crackle_rating": crackle_rating,
                "note": note.strip(),
            },
            _ENTRY_COLUMNS,
        )
    return _entry(store, int(entry["id"]))


def begin_cooling(store: Store, actor: str, ref: str | int) -> dict[str, Any]:
    with store.write(actor, "raku.cool", "raku_session"):
        session = get_session(store, ref)
        if session["status"] != "reducing":
            raise TransitionError(
                f"session {session['code']} is {session['status']}," " not reducing"
            )
        update_row(
            store,
            "raku_sessions",
            int(session["id"]),
            {"status": "cooling"},
            _SESSION_COLUMNS,
        )
    return get_session(store, ref)


def complete_session(
    store: Store, actor: str, ref: str | int, *, on: str | date
) -> dict[str, Any]:
    completed = parse_date(on, "completed on")
    with store.write(actor, "raku.complete", "raku_session"):
        session = get_session(store, ref)
        if session["status"] != "cooling":
            raise TransitionError(
                f"session {session['code']} is {session['status']}," " not cooling"
            )
        entries = _entries(store, int(session["id"]))
        pending = [e["piece_code"] for e in entries if e["outcome"] == "pending"]
        if pending:
            raise ValidationError("results still pending for: " + ", ".join(pending))
        if session["started_on"] and completed.isoformat() < str(session["started_on"]):
            raise ValidationError("completion is before the firing started")
        update_row(
            store,
            "raku_sessions",
            int(session["id"]),
            {"status": "completed", "completed_on": completed.isoformat()},
            _SESSION_COLUMNS,
        )
    return get_session(store, ref)


def cancel_session(
    store: Store, actor: str, ref: str | int, *, reason: str
) -> dict[str, Any]:
    if not reason.strip():
        raise ValidationError("a cancellation reason is required")
    with store.write(actor, "raku.cancel", "raku_session"):
        session = get_session(store, ref)
        if session["status"] != "planned":
            raise TransitionError(
                f"session {session['code']} is {session['status']};"
                " only a planned session can be cancelled"
            )
        update_row(
            store,
            "raku_sessions",
            int(session["id"]),
            {"status": "cancelled", "cancel_reason": reason.strip()},
            _SESSION_COLUMNS,
        )
    return get_session(store, ref)


def session_pieces(store: Store, ref: str | int) -> list[dict[str, Any]]:
    session = get_session(store, ref)
    return [
        {**entry, "session_code": session["code"]}
        for entry in _entries(store, int(session["id"]))
    ]


def raku_attention(store: Store, *, on: str | date) -> list[dict[str, Any]]:
    today = parse_date(on, "attention on")
    attention = []
    for session in list_sessions(store):
        reasons = []
        if session["status"] == "planned":
            if str(session["scheduled_on"]) < today.isoformat():
                reasons.append("past_scheduled_date")
            if not session["ppe_checked"]:
                reasons.append("ppe_not_checked")
            if session["pieces"] == 0:
                reasons.append("no_pieces")
        if session["status"] in ("firing", "reducing", "cooling"):
            reasons.append("in_progress")
        if reasons:
            attention.append({**session, "reasons": reasons})
    return attention


def raku_report(store: Store) -> dict[str, Any]:
    by_technique: dict[str, dict[str, Any]] = {}
    rows = store.all(
        "SELECT e.technique AS technique, e.outcome AS outcome,"
        " e.crackle_rating AS crackle_rating, e.reduction_minutes AS mins"
        " FROM raku_pieces e JOIN raku_sessions s ON s.id = e.session_id"
        " WHERE s.status = 'completed'"
    )
    for row in rows:
        bucket = by_technique.setdefault(
            str(row["technique"]),
            {
                "technique": row["technique"],
                "pieces": 0,
                "successes": 0,
                "ratings": [],
                "minutes": 0,
            },
        )
        bucket["pieces"] += 1
        if row["outcome"] == "success":
            bucket["successes"] += 1
        if row["crackle_rating"] is not None:
            bucket["ratings"].append(int(row["crackle_rating"]))
        bucket["minutes"] += int(row["mins"] or 0)
    techniques = []
    for bucket in sorted(by_technique.values(), key=lambda b: str(b["technique"])):
        ratings = bucket.pop("ratings")
        techniques.append(
            {
                **bucket,
                "success_pct": round(100 * bucket["successes"] / bucket["pieces"]),
                "mean_crackle": (
                    round(sum(ratings) / len(ratings), 1) if ratings else None
                ),
                "mean_reduction_minutes": round(
                    bucket["minutes"] / bucket["pieces"], 1
                ),
            }
        )
    sessions = list_sessions(store)
    warnings = [
        f"{t['technique']} succeeds only {t['success_pct']}% of the time;"
        " check pull temperature and reduction timing"
        for t in techniques
        if t["success_pct"] < 60 and t["pieces"] >= 3
    ]
    return {
        "techniques": techniques,
        "completed_sessions": sum(1 for s in sessions if s["status"] == "completed"),
        "fees_cents": sum(
            int(s["fees_cents"]) for s in sessions if s["status"] == "completed"
        ),
        "warnings": warnings,
    }


def raku_summary(store: Store, *, on: str | date) -> dict[str, Any]:
    sessions = list_sessions(store)
    by_status = {
        status: sum(1 for s in sessions if s["status"] == status)
        for status in STATUSES
        if any(s["status"] == status for s in sessions)
    }
    return {
        "sessions": len(sessions),
        "by_status": by_status,
        "pieces": sum(int(s["pieces"]) for s in sessions),
        "attention": [str(s["code"]) for s in raku_attention(store, on=on)],
    }
