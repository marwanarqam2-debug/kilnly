"""Finished-ware quality inspection and grading: firsts, seconds, rejects.

Ware comes out of a glaze firing and somebody has to look at it
honestly before it reaches a shelf. This module is that look: an
inspection records each flaw found (kind, severity, where on the
piece), scores it, and grades the piece first, second, third or
reject. The grade is not a label for its own sake; it moves money
and it gates sales:

- A first sells at its price. A second is marked down a quarter and
  a third by half, applied to the piece's shelf price at inspection
  time (the undiscounted base is kept, so a re-inspection after a
  refire can restore it). Retail and consignment refuse to price a
  second or third above its graded price — the markdown is the
  honest price, not a suggestion the counter can talk past.
- A reject does not sell or consign at all. Its dispositions are a
  refire (only when every flaw is a glaze fault a kiln can heal),
  the hammer, or sitting in the seconds bin unpriced until someone
  decides; it is never quietly sold as a first.
- Food-contact glaze faults — crazing, pinholing, crawling,
  blistering on the inside of food ware — take the piece out of
  food service however pretty it is: the food-ware flag is cleared
  at inspection and is not restored by a later clean look, because
  the glaze fit that crazed once has not changed.
- Structural damage at major severity (an S-crack through the base,
  dunting, bloating, a warped rim that will not sit flat) is a
  reject on its own, whatever the points say.

Re-inspection supersedes the previous verdict for the piece; the
old inspection stays in the record so a maker's flaw history — and
which glaze or clay keeps producing which fault — can be read back
in the flaw report.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Any

from . import pieces
from .errors import (
    CompatibilityError,
    ConflictError,
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .store import Store, grouped_rows, lookup_code_or_id, rows_by_id, update_row
from .values import now_iso, parse_date, require_choice, require_code

FLAW_KINDS = (
    "crazing",
    "pinholing",
    "crawling",
    "blistering",
    "glaze_run",
    "colour_variation",
    "kiln_mark",
    "stilt_mark",
    "warping",
    "s_crack",
    "dunting",
    "bloating",
    "chip",
    "underfired",
    "overfired",
)
SEVERITIES = ("minor", "moderate", "major")
LOCATIONS = ("inside", "outside", "rim", "foot", "base", "handle", "whole")
GRADES = ("first", "second", "third", "reject")
DISPOSITIONS = ("pending", "accepted", "refire", "broken", "superseded")
# Points per flaw by severity; grade thresholds read off the total.
SEVERITY_POINTS = {"minor": 1, "moderate": 3, "major": 6}
# Shelf-price markdown by grade, in tenths of a percent.
GRADE_MARKDOWN_TENTHS = {"first": 0, "second": 250, "third": 500, "reject": 1000}
# Faults a refire can plausibly heal; anything else stays flawed.
REFIREABLE_FLAWS = ("crawling", "pinholing", "blistering", "underfired", "glaze_run")
# Glaze faults that end food service when they touch the inside.
FOOD_CONTACT_FLAWS = ("crazing", "pinholing", "crawling", "blistering")
# Damage that is a reject at major severity on its own.
STRUCTURAL_FLAWS = ("s_crack", "dunting", "bloating", "warping", "chip")
INSPECTABLE_STATUSES = ("glaze_fired", "finished")


def parse_flaw(spec: str) -> dict[str, Any]:
    """Parse 'kind:severity:location' (severity/location optional)."""
    parts = [part.strip().lower() for part in str(spec).split(":")]
    if not parts or not parts[0]:
        raise ValidationError(f"flaw must look like kind:severity:location: {spec!r}")
    kind = require_choice(parts[0], FLAW_KINDS, "flaw kind")
    severity = (
        require_choice(parts[1], SEVERITIES, "flaw severity")
        if len(parts) > 1 and parts[1]
        else "minor"
    )
    location = (
        require_choice(parts[2], LOCATIONS, "flaw location")
        if len(parts) > 2 and parts[2]
        else "outside"
    )
    if len(parts) > 3:
        raise ValidationError(f"flaw must look like kind:severity:location: {spec!r}")
    return {"kind": kind, "severity": severity, "location": location}


def flaw_points(flaw: dict[str, Any]) -> int:
    points = SEVERITY_POINTS[str(flaw["severity"])]
    # A fault on the inside of ware is seen at every use; the foot is not.
    if flaw["location"] in ("inside", "rim"):
        points += 1
    elif flaw["location"] in ("foot", "base"):
        points = max(1, points - 1)
    return points


def grade_for(flaws: list[dict[str, Any]], *, food_ware: bool) -> dict[str, Any]:
    """Grade a flaw list: points, grade, food-safety and refire verdicts."""
    normalised: list[dict[str, Any]] = [
        {
            "kind": require_choice(str(f["kind"]), FLAW_KINDS, "flaw kind"),
            "severity": require_choice(
                str(f.get("severity", "minor")), SEVERITIES, "flaw severity"
            ),
            "location": require_choice(
                str(f.get("location", "outside")), LOCATIONS, "flaw location"
            ),
            "note": str(f.get("note", "")).strip(),
        }
        for f in flaws
    ]
    for flaw in normalised:
        flaw["points"] = flaw_points(flaw)
    points = sum(int(f["points"]) for f in normalised)
    reasons: list[str] = []
    structural_major = [
        f
        for f in normalised
        if f["kind"] in STRUCTURAL_FLAWS and f["severity"] == "major"
    ]
    food_faults = [
        f
        for f in normalised
        if f["kind"] in FOOD_CONTACT_FLAWS and f["location"] in ("inside", "rim")
    ]
    food_safe_after = not (food_ware and food_faults)
    if structural_major:
        grade = "reject"
        reasons.append(
            "major structural damage ("
            + ", ".join(sorted({str(f["kind"]) for f in structural_major}))
            + ") is a reject on its own"
        )
    elif points == 0:
        grade = "first"
    elif points <= 4:
        grade = "second"
    elif points <= 9:
        grade = "third"
    else:
        grade = "reject"
        reasons.append(f"{points} flaw points is past third quality")
    if not food_safe_after and grade == "first":
        grade = "second"
    if not food_safe_after:
        reasons.append("food-contact glaze fault on the inside; no longer food ware")
    refireable = bool(normalised) and all(
        f["kind"] in REFIREABLE_FLAWS for f in normalised
    )
    return {
        "grade": grade,
        "points": points,
        "flaws": normalised,
        "food_safe_after": food_safe_after,
        "refireable": refireable,
        "markdown_tenths": GRADE_MARKDOWN_TENTHS[grade],
        "reasons": reasons,
    }


def adjusted_price_cents(base_price_cents: int, grade: str) -> int:
    grade = require_choice(grade, GRADES, "grade")
    if base_price_cents < 0:
        raise ValidationError("base price must not be negative")
    markdown = base_price_cents * GRADE_MARKDOWN_TENTHS[grade] // 1000
    return base_price_cents - markdown


def _decorate_inspection(
    row: dict[str, Any],
    piece: dict[str, Any],
    member_code: Any,
    clay_code: Any,
    glaze_code: Any,
    flaws: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        **row,
        "piece_code": piece["code"],
        "piece_status": piece["status"],
        "member_code": member_code,
        "clay_code": clay_code,
        "glaze_code": glaze_code,
        "form": piece["form"],
        "flaws": flaws,
        "markdown_cents": int(row["base_price_cents"])
        - int(row["adjusted_price_cents"]),
    }


def _decorate_rows(store: Store, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not rows:
        return []
    piece_rows = rows_by_id(store, "pieces", [int(row["piece_id"]) for row in rows])
    member_rows = rows_by_id(
        store,
        "members",
        [int(piece["member_id"]) for piece in piece_rows.values()],
    )
    clay_rows = rows_by_id(
        store, "clays", [int(piece["clay_id"]) for piece in piece_rows.values()]
    )
    glaze_rows = rows_by_id(
        store,
        "glazes",
        [
            int(piece["glaze_id"])
            for piece in piece_rows.values()
            if piece["glaze_id"] is not None
        ],
    )
    flaws = grouped_rows(
        store,
        "quality_flaws",
        "inspection_id",
        [int(row["id"]) for row in rows],
        frozenset({"inspection_id"}),
    )
    decorated = []
    for row in rows:
        piece = piece_rows[int(row["piece_id"])]
        decorated.append(
            _decorate_inspection(
                row,
                piece,
                member_rows[int(piece["member_id"])]["code"],
                clay_rows[int(piece["clay_id"])]["code"],
                (
                    glaze_rows[int(piece["glaze_id"])]["code"]
                    if piece["glaze_id"] is not None
                    else None
                ),
                flaws[int(row["id"])],
            )
        )
    return decorated


def get_inspection(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "quality_inspections", ref)
    if row is None:
        raise NotFoundError(f"quality inspection not found: {ref}")
    return _decorate_rows(store, [row])[0]


def latest_for_piece(store: Store, piece_id: int) -> dict[str, Any] | None:
    row = store.one(
        "SELECT id FROM quality_inspections WHERE piece_id = ?"
        " AND disposition != 'superseded' ORDER BY id DESC LIMIT 1",
        (piece_id,),
    )
    return get_inspection(store, int(row["id"])) if row else None


def inspect_piece(
    store: Store,
    actor: str,
    *,
    code: str,
    piece_ref: str | int,
    flaws: list[dict[str, Any]] | None = None,
    inspector: str = "",
    base_price_cents: int | None = None,
    on: str | date | None = None,
    notes: str = "",
) -> dict[str, Any]:
    """Inspect glaze-fired or finished ware and grade it.

    The graded price is applied to a finished piece's shelf price in
    the same transaction; a food-contact fault clears the food-ware
    flag there too, so the piece on the shelf and the record of why
    can never disagree.
    """
    code = require_code(code, "inspection code")
    if base_price_cents is not None and base_price_cents < 0:
        raise ValidationError("base price must not be negative")
    when = parse_date(on, "inspection date") if on else date.today()
    try:
        with store.write(
            actor, "quality.inspect", "quality_inspection", detail={"code": code}
        ):
            piece = pieces.get_piece(store, piece_ref)
            if piece["status"] not in INSPECTABLE_STATUSES:
                raise TransitionError(
                    f"piece {piece['code']} is {piece['status']}; only"
                    " glaze-fired or finished ware is graded"
                )
            verdict = grade_for(flaws or [], food_ware=bool(piece["food_ware"]))
            previous = latest_for_piece(store, int(piece["id"]))
            if base_price_cents is not None:
                base = base_price_cents
            elif previous is not None and int(previous["base_price_cents"]) > 0:
                # Re-inspection prices off the original base, not off
                # an already-marked-down shelf price.
                base = int(previous["base_price_cents"])
            else:
                base = int(piece["price_cents"])
            adjusted = adjusted_price_cents(base, str(verdict["grade"]))
            if previous is not None and previous["disposition"] in (
                "pending",
                "accepted",
            ):
                store.conn.execute(
                    "UPDATE quality_inspections SET disposition = 'superseded'"
                    " WHERE id = ?",
                    (previous["id"],),
                )
            cursor = store.conn.execute(
                "INSERT INTO quality_inspections (code, piece_id, inspector,"
                " inspected_on, grade, points, base_price_cents,"
                " adjusted_price_cents, price_applied, food_safe_after,"
                " refireable, disposition, notes, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)",
                (
                    code,
                    piece["id"],
                    inspector.strip() or actor,
                    when.isoformat(),
                    verdict["grade"],
                    verdict["points"],
                    base,
                    adjusted,
                    int(piece["status"] == "finished" and base > 0),
                    int(bool(verdict["food_safe_after"])),
                    int(bool(verdict["refireable"])),
                    notes.strip(),
                    now_iso(),
                ),
            )
            inspection_id = int(cursor.lastrowid or 0)
            for flaw in verdict["flaws"]:
                store.conn.execute(
                    "INSERT INTO quality_flaws (inspection_id, kind, severity,"
                    " location, points, note) VALUES (?, ?, ?, ?, ?, ?)",
                    (
                        inspection_id,
                        flaw["kind"],
                        flaw["severity"],
                        flaw["location"],
                        flaw["points"],
                        flaw["note"],
                    ),
                )
            updates: dict[str, Any] = {}
            if piece["status"] == "finished" and base > 0:
                updates["price_cents"] = adjusted
            if piece["food_ware"] and not verdict["food_safe_after"]:
                updates["food_ware"] = 0
            if updates:
                update_row(
                    store,
                    "pieces",
                    int(piece["id"]),
                    updates,
                    frozenset({"price_cents", "food_ware"}),
                )
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"inspection code already exists: {code}"
        ) from exc
    result = get_inspection(store, inspection_id)
    result["reasons"] = verdict["reasons"]
    return result


def list_inspections(
    store: Store,
    *,
    grade: str = "",
    disposition: str = "",
    piece_ref: str = "",
    include_superseded: bool = False,
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if grade:
        clauses.append("grade = ?")
        params.append(require_choice(grade, GRADES, "grade"))
    if disposition:
        clauses.append("disposition = ?")
        params.append(require_choice(disposition, DISPOSITIONS, "disposition"))
    elif not include_superseded:
        clauses.append("disposition != 'superseded'")
    if piece_ref:
        clauses.append("piece_id = ?")
        params.append(int(pieces.get_piece(store, piece_ref)["id"]))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM quality_inspections{where}"  # noqa: S608
        " ORDER BY inspected_on, id",
        tuple(params),
    )
    return _decorate_rows(store, rows)


def require_saleable(
    store: Store, piece: dict[str, Any], price_cents: int
) -> dict[str, Any] | None:
    """Gate a sale/consignment price on the piece's latest grade.

    Uninspected ware sells as it always has; graded ware sells at or
    under its graded price, and a reject does not sell at all.
    """
    latest = latest_for_piece(store, int(piece["id"]))
    if latest is None or latest["disposition"] in ("refire", "broken"):
        return latest
    if latest["grade"] == "reject":
        raise ConflictError(
            f"piece {piece['code']} graded reject at inspection"
            f" {latest['code']}; rejects are refired or broken, not sold"
        )
    adjusted = int(latest["adjusted_price_cents"])
    if adjusted > 0 and price_cents > adjusted:
        raise ConflictError(
            f"piece {piece['code']} is a graded {latest['grade']}; its"
            f" graded price caps the sale (inspection {latest['code']})"
        )
    return latest


def disposition(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    action: str,
    note: str = "",
    on: str | date | None = None,
) -> dict[str, Any]:
    """Accept, refire or break graded ware.

    Refire sends the piece back to glazed for another trip through
    the kiln and restores its base price; breaking a reject is the
    honest end of ware that should not leave the studio.
    """
    action = require_choice(action, ("accept", "refire", "break"), "disposition")
    when = parse_date(on, "disposition date") if on else date.today()
    with store.write(actor, f"quality.{action}", "quality_inspection"):
        row = get_inspection(store, ref)
        if row["disposition"] != "pending":
            raise TransitionError(
                f"inspection {row['code']} is already {row['disposition']}"
            )
        piece = pieces.get_piece(store, int(row["piece_id"]))
        if action == "accept":
            if row["grade"] == "reject":
                raise TransitionError(
                    "a reject cannot be accepted for sale; refire it or" " break it"
                )
            target = "accepted"
        elif action == "refire":
            if not row["refireable"]:
                raise CompatibilityError(
                    f"inspection {row['code']} has flaws a refire cannot"
                    " heal; only glaze faults go back in the kiln"
                )
            if piece["status"] not in INSPECTABLE_STATUSES:
                raise TransitionError(
                    f"piece {piece['code']} is {piece['status']}; it cannot"
                    " go back for a refire"
                )
            target = "refire"
            store.conn.execute(
                "UPDATE pieces SET status = 'glazed', price_cents = ?" " WHERE id = ?",
                (row["base_price_cents"], piece["id"]),
            )
            pieces._record_event(  # noqa: SLF001 - same package
                store,
                int(piece["id"]),
                str(piece["status"]),
                "glazed",
                when,
                f"refire after inspection {row['code']}",
            )
        else:
            if not note.strip():
                raise ValidationError("breaking graded ware needs a note")
            if piece["status"] in pieces.TERMINAL:
                raise TransitionError(
                    f"piece {piece['code']} is already {piece['status']}"
                )
            target = "broken"
            pieces.advance(
                store,
                actor,
                int(piece["id"]),
                "break",
                on=when,
                note=f"graded {row['grade']} ({row['code']}): {note.strip()}",
            )
        store.conn.execute(
            "UPDATE quality_inspections SET disposition = ?,"
            " disposition_on = ?, disposition_note = ? WHERE id = ?",
            (target, when.isoformat(), note.strip(), row["id"]),
        )
    return get_inspection(store, int(row["id"]))


def uninspected_finished(store: Store) -> list[dict[str, Any]]:
    """Finished ware with no current grade — shelf stock nobody checked."""
    rows = store.all(
        "SELECT p.id FROM pieces p WHERE p.status = 'finished' AND NOT EXISTS"
        " (SELECT 1 FROM quality_inspections q WHERE q.piece_id = p.id"
        "  AND q.disposition != 'superseded') ORDER BY p.code"
    )
    finished = {
        int(piece["id"]): piece
        for piece in pieces.list_pieces(store, status="finished")
    }
    return [finished[int(row["id"])] for row in rows]


def seconds_inventory(store: Store) -> list[dict[str, Any]]:
    """Finished seconds and thirds still on the shelf, at graded value."""
    rows = []
    for row in list_inspections(store):
        if row["grade"] in ("second", "third") and row["piece_status"] == "finished":
            rows.append(row)
    return rows


def flaw_report(store: Store) -> dict[str, Any]:
    """Flaw counts by kind, and which glaze/clay keeps producing them."""
    by_kind: dict[str, dict[str, int]] = {}
    by_glaze: dict[str, dict[str, int]] = {}
    by_clay: dict[str, dict[str, int]] = {}
    inspections = list_inspections(store)
    for row in inspections:
        for flaw in row["flaws"]:
            bucket = by_kind.setdefault(
                str(flaw["kind"]), {"flaws": 0, "major": 0, "points": 0}
            )
            bucket["flaws"] += 1
            bucket["major"] += int(flaw["severity"] == "major")
            bucket["points"] += int(flaw["points"])
            for mapping, key in (
                (by_glaze, str(row["glaze_code"] or "unglazed")),
                (by_clay, str(row["clay_code"])),
            ):
                entry = mapping.setdefault(
                    key, {"inspections_with_flaws": 0, "flaws": 0}
                )
                entry["flaws"] += 1
        if row["flaws"]:
            for mapping, key in (
                (by_glaze, str(row["glaze_code"] or "unglazed")),
                (by_clay, str(row["clay_code"])),
            ):
                mapping[key]["inspections_with_flaws"] += 1
    return {
        "inspections": len(inspections),
        "by_kind": by_kind,
        "by_glaze": by_glaze,
        "by_clay": by_clay,
    }


def grading_summary(store: Store) -> dict[str, Any]:
    inspections = list_inspections(store)
    by_grade: dict[str, int] = {}
    for row in inspections:
        by_grade[str(row["grade"])] = by_grade.get(str(row["grade"]), 0) + 1
    seconds = seconds_inventory(store)
    return {
        "inspections": len(inspections),
        "by_grade": by_grade,
        "pending_disposition": sum(
            1 for row in inspections if row["disposition"] == "pending"
        ),
        "markdown_cents": sum(int(row["markdown_cents"]) for row in inspections),
        "seconds_on_shelf": len(seconds),
        "seconds_value_cents": sum(int(row["adjusted_price_cents"]) for row in seconds),
        "uninspected_finished": len(uninspected_finished(store)),
        "food_ware_demoted": sum(
            1 for row in inspections if not row["food_safe_after"]
        ),
    }
