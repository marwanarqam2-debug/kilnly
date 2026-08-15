"""Ware bats: the boards thrown work lives on until it can move.

A bat carries a piece from the wheel head through trimming and
early drying, so its flatness is not cosmetic: a warped bat rocks
on the pins, throws off centre, and dries one side of a foot
faster than the other. Each bat is registered by material,
diameter and pin spacing, inspected for flatness deviation, and
assigned to at most one piece at a time -- and a piece sits on at
most one bat.

Inspection verdicts follow the deviation: up to a millimetre
passes, up to two and a half is watched, beyond that the bat is
warped and takes no new work. A cracked bat is damaged outright.
Canvas boards suit flat work (plates and tiles) rather than thrown
forms that need pin registration, and a piece needs a margin of
bat around its foot. Pieces left sitting on a bat past a fortnight
are surfaced, because a bat is a throwing aid, not storage, and
the studio's bat count is what limits a throwing session.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from typing import Any

from . import pieces
from .errors import (
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .store import Store, grouped_rows, lookup_code_or_id, rows_by_id, update_row
from .values import now_iso, parse_date, require_choice, require_code, require_range

MATERIALS = ("plaster", "wood", "plastic", "fibreboard", "canvas_board")
STATUSES = ("active", "warped", "damaged", "retired")
RELEASE_REASONS = ("trimmed", "dried", "transferred", "broken_piece")
PIN_SPACINGS_MM = (0, 152, 254, 305)
FLAT_PASS_TENTHS = 10
FLAT_WATCH_TENTHS = 25
FOOT_MARGIN_MM = 20
HOLD_LIMIT_DAYS = 14
INSPECT_INTERVAL_DAYS = 90
ASSIGNABLE_PIECE_STATUSES = ("thrown", "trimmed", "drying")
CANVAS_FORMS = ("plate", "tile", "sculpture")
_BAT_COLUMNS = frozenset({"status", "retired_on"})


def _live_assignment(store: Store, bat_id: int) -> dict[str, Any] | None:
    return store.one(
        "SELECT * FROM bat_assignments WHERE bat_id = ?"
        " AND released_on IS NULL ORDER BY id DESC LIMIT 1",
        (bat_id,),
    )


def _latest_inspection(store: Store, bat_id: int) -> dict[str, Any] | None:
    return store.one(
        "SELECT * FROM bat_inspections WHERE bat_id = ?"
        " ORDER BY inspected_on DESC, id DESC LIMIT 1",
        (bat_id,),
    )


def _decorate(
    row: dict[str, Any],
    live: dict[str, Any] | None,
    latest: dict[str, Any] | None,
    piece_code: Any,
) -> dict[str, Any]:
    return {
        **row,
        "current_piece_code": piece_code,
        "assigned_on": live["assigned_on"] if live else None,
        "last_inspected_on": latest["inspected_on"] if latest else None,
        "last_deviation_tenths": latest["deviation_tenths"] if latest else None,
        "last_verdict": latest["verdict"] if latest else None,
    }


def _decorate_rows(store: Store, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not rows:
        return []
    ids = [int(row["id"]) for row in rows]
    assignments = grouped_rows(
        store, "bat_assignments", "bat_id", ids, frozenset({"bat_id"})
    )
    inspections = grouped_rows(
        store, "bat_inspections", "bat_id", ids, frozenset({"bat_id"})
    )
    live_by_bat: dict[int, dict[str, Any] | None] = {}
    latest_by_bat: dict[int, dict[str, Any] | None] = {}
    for bat_id in ids:
        live = [a for a in assignments[bat_id] if a["released_on"] is None]
        # grouped_rows orders by id, so the last live row is the
        # ORDER BY id DESC LIMIT 1 row _live_assignment returns.
        live_by_bat[bat_id] = live[-1] if live else None
        seen = inspections[bat_id]
        latest_by_bat[bat_id] = (
            max(seen, key=lambda i: (str(i["inspected_on"]), int(i["id"])))
            if seen
            else None
        )
    piece_rows = rows_by_id(
        store,
        "pieces",
        [int(live["piece_id"]) for live in live_by_bat.values() if live],
    )
    return [
        _decorate(
            row,
            live_by_bat[int(row["id"])],
            latest_by_bat[int(row["id"])],
            (
                piece_rows[int(live_by_bat[int(row["id"])]["piece_id"])]["code"]  # type: ignore[index]
                if live_by_bat[int(row["id"])]
                else None
            ),
        )
        for row in rows
    ]


def get_bat(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "ware_bats", ref)
    if row is None:
        raise NotFoundError(f"bat not found: {ref}")
    return _decorate_rows(store, [row])[0]


def list_bats(
    store: Store, *, status: str = "", material: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, STATUSES, "bat status"))
    if material:
        clauses.append("material = ?")
        params.append(require_choice(material, MATERIALS, "bat material"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM ware_bats{where} ORDER BY material, diameter_mm, code",  # noqa: S608
        tuple(params),
    )
    return _decorate_rows(store, rows)


def add_bat(
    store: Store,
    actor: str,
    *,
    code: str,
    material: str,
    diameter_mm: int,
    pin_spacing_mm: int = 254,
    thickness_mm: int = 12,
    acquired_on: str | date,
    note: str = "",
) -> dict[str, Any]:
    code = require_code(code, "bat code")
    material = require_choice(material, MATERIALS, "bat material")
    require_range(diameter_mm, 100, 700, "bat diameter mm")
    if pin_spacing_mm not in PIN_SPACINGS_MM:
        raise ValidationError(
            "pin spacing must be one of "
            + ", ".join(str(p) for p in PIN_SPACINGS_MM)
            + f" mm: {pin_spacing_mm}"
        )
    if material == "canvas_board" and pin_spacing_mm:
        raise ValidationError("a canvas board has no pin holes")
    if pin_spacing_mm and pin_spacing_mm >= diameter_mm:
        raise ValidationError("pin spacing must be narrower than the bat")
    require_range(thickness_mm, 3, 60, "bat thickness mm")
    acquired = parse_date(acquired_on, "acquired on")
    try:
        with store.write(actor, "bat.add", "ware_bat", detail={"code": code}):
            cursor = store.conn.execute(
                "INSERT INTO ware_bats (code, material, diameter_mm,"
                " pin_spacing_mm, thickness_mm, status, acquired_on,"
                " note, created_at)"
                " VALUES (?, ?, ?, ?, ?, 'active', ?, ?, ?)",
                (
                    code,
                    material,
                    diameter_mm,
                    pin_spacing_mm,
                    thickness_mm,
                    acquired.isoformat(),
                    note.strip(),
                    now_iso(),
                ),
            )
            bat_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(exc, f"bat code already exists: {code}") from exc
    return get_bat(store, bat_id)


def inspect_bat(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    deviation_tenths: int,
    cracked: bool = False,
    on: str | date,
    note: str = "",
) -> dict[str, Any]:
    require_range(deviation_tenths, 0, 200, "flatness deviation tenths of mm")
    inspected = parse_date(on, "inspected on")
    if cracked:
        verdict = "damaged"
    elif deviation_tenths <= FLAT_PASS_TENTHS:
        verdict = "pass"
    elif deviation_tenths <= FLAT_WATCH_TENTHS:
        verdict = "watch"
    else:
        verdict = "warped"
    try:
        with store.write(actor, "bat.inspect", "bat_inspection"):
            bat = get_bat(store, ref)
            if bat["status"] == "retired":
                raise TransitionError(f"bat {bat['code']} is retired")
            if inspected < parse_date(str(bat["acquired_on"])):
                raise ValidationError("inspection predates the bat's acquisition")
            latest = _latest_inspection(store, int(bat["id"]))
            if latest is not None and inspected < parse_date(
                str(latest["inspected_on"])
            ):
                raise ValidationError(
                    "inspections run in date order; the latest is"
                    f" {latest['inspected_on']}"
                )
            cursor = store.conn.execute(
                "INSERT INTO bat_inspections (bat_id, deviation_tenths,"
                " cracked, verdict, inspected_on, note, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    bat["id"],
                    deviation_tenths,
                    1 if cracked else 0,
                    verdict,
                    inspected.isoformat(),
                    note.strip(),
                    now_iso(),
                ),
            )
            inspection_id = int(cursor.lastrowid or 0)
            new_status = {
                "pass": "active",
                "watch": "active",
                "warped": "warped",
                "damaged": "damaged",
            }[verdict]
            if new_status != bat["status"]:
                update_row(
                    store,
                    "ware_bats",
                    int(bat["id"]),
                    {"status": new_status},
                    _BAT_COLUMNS,
                )
    except sqlite3.IntegrityError as exc:  # pragma: no cover - no unique keys
        raise conflict_or_validation(exc, "inspection conflict") from exc
    row = store.one("SELECT * FROM bat_inspections WHERE id = ?", (inspection_id,))
    if row is None:  # pragma: no cover - just inserted
        raise NotFoundError("inspection vanished")
    bat = get_bat(store, ref)
    return {**row, "bat_code": bat["code"], "bat_status": bat["status"]}


def list_inspections(store: Store, ref: str | int) -> list[dict[str, Any]]:
    bat = get_bat(store, ref)
    rows = store.all(
        "SELECT * FROM bat_inspections WHERE bat_id = ?" " ORDER BY inspected_on, id",
        (bat["id"],),
    )
    return [{**row, "bat_code": bat["code"]} for row in rows]


def assign_bat(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    piece_ref: str | int,
    on: str | date,
) -> dict[str, Any]:
    assigned = parse_date(on, "assigned on")
    with store.write(actor, "bat.assign", "bat_assignment"):
        bat = get_bat(store, ref)
        if bat["status"] != "active":
            raise TransitionError(
                f"bat {bat['code']} is {bat['status']}; it takes no new work"
            )
        if bat["current_piece_code"] is not None:
            raise ValidationError(
                f"bat {bat['code']} already carries"
                f" {bat['current_piece_code']}; release it first"
            )
        piece = pieces.get_piece(store, piece_ref)
        if piece["status"] not in ASSIGNABLE_PIECE_STATUSES:
            raise ValidationError(
                f"piece {piece['code']} is {piece['status']}; only"
                " thrown, trimmed or drying work sits on a bat"
            )
        clash = store.one(
            "SELECT b.code AS bat_code FROM bat_assignments a"
            " JOIN ware_bats b ON b.id = a.bat_id"
            " WHERE a.piece_id = ? AND a.released_on IS NULL",
            (piece["id"],),
        )
        if clash is not None:
            raise ValidationError(
                f"piece {piece['code']} already sits on bat {clash['bat_code']}"
            )
        if int(piece["diameter_mm"]) + FOOT_MARGIN_MM > int(bat["diameter_mm"]):
            raise ValidationError(
                f"piece {piece['code']} is {piece['diameter_mm']}mm across;"
                f" bat {bat['code']} at {bat['diameter_mm']}mm leaves no"
                f" {FOOT_MARGIN_MM}mm margin around the foot"
            )
        if bat["material"] == "canvas_board" and piece["form"] not in CANVAS_FORMS:
            raise ValidationError(
                f"a canvas board suits flat work, not a {piece['form']}"
            )
        cursor = store.conn.execute(
            "INSERT INTO bat_assignments (bat_id, piece_id, assigned_on,"
            " created_at) VALUES (?, ?, ?, ?)",
            (bat["id"], piece["id"], assigned.isoformat(), now_iso()),
        )
        assignment_id = int(cursor.lastrowid or 0)
    row = store.one("SELECT * FROM bat_assignments WHERE id = ?", (assignment_id,))
    if row is None:  # pragma: no cover - just inserted
        raise NotFoundError("assignment vanished")
    return {
        **row,
        "bat_code": bat["code"],
        "piece_code": piece["code"],
        "piece_form": piece["form"],
    }


def release_bat(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    on: str | date,
    reason: str = "trimmed",
) -> dict[str, Any]:
    released = parse_date(on, "released on")
    reason = require_choice(reason, RELEASE_REASONS, "release reason")
    with store.write(actor, "bat.release", "bat_assignment"):
        bat = get_bat(store, ref)
        live = _live_assignment(store, int(bat["id"]))
        if live is None:
            raise TransitionError(f"bat {bat['code']} carries nothing to release")
        if released < parse_date(str(live["assigned_on"])):
            raise ValidationError("release predates the assignment")
        store.conn.execute(
            "UPDATE bat_assignments SET released_on = ?, release_reason = ?"
            " WHERE id = ?",
            (released.isoformat(), reason, live["id"]),
        )
        piece = pieces.get_piece(store, int(live["piece_id"]))
    held = (released - parse_date(str(live["assigned_on"]))).days
    return {
        **live,
        "bat_code": bat["code"],
        "piece_code": piece["code"],
        "released_on": released.isoformat(),
        "release_reason": reason,
        "held_days": held,
    }


def retire_bat(
    store: Store, actor: str, ref: str | int, *, on: str | date
) -> dict[str, Any]:
    retired = parse_date(on, "retired on")
    with store.write(actor, "bat.retire", "ware_bat"):
        bat = get_bat(store, ref)
        if bat["status"] == "retired":
            raise TransitionError(f"bat {bat['code']} is already retired")
        if bat["current_piece_code"] is not None:
            raise ValidationError(
                f"bat {bat['code']} still carries {bat['current_piece_code']};"
                " release it before retiring"
            )
        update_row(
            store,
            "ware_bats",
            int(bat["id"]),
            {"status": "retired", "retired_on": retired.isoformat()},
            _BAT_COLUMNS,
        )
    return get_bat(store, ref)


def bat_attention(store: Store, *, on: str | date) -> list[dict[str, Any]]:
    today = parse_date(on, "on")
    attention = []
    for bat in list_bats(store):
        if bat["status"] == "retired":
            continue
        reasons = []
        if bat["status"] in ("warped", "damaged"):
            reasons.append(str(bat["status"]))
        if bat["last_inspected_on"] is None:
            reasons.append("never_inspected")
        elif (
            parse_date(str(bat["last_inspected_on"]))
            + timedelta(days=INSPECT_INTERVAL_DAYS)
            <= today
        ):
            reasons.append("inspection_overdue")
        if (
            bat["assigned_on"] is not None
            and (today - parse_date(str(bat["assigned_on"]))).days > HOLD_LIMIT_DAYS
        ):
            reasons.append("held_too_long")
        if reasons:
            attention.append({**bat, "reasons": reasons})
    return attention


def material_report(store: Store) -> dict[str, Any]:
    materials: dict[str, dict[str, Any]] = {}
    for bat in list_bats(store):
        entry = materials.setdefault(
            str(bat["material"]),
            {
                "material": bat["material"],
                "bats": 0,
                "active": 0,
                "carrying": 0,
                "deviations_tenths": [],
                "assignments": 0,
                "held_days": [],
            },
        )
        entry["bats"] += 1
        if bat["status"] == "active":
            entry["active"] += 1
        if bat["current_piece_code"] is not None:
            entry["carrying"] += 1
        if bat["last_deviation_tenths"] is not None:
            entry["deviations_tenths"].append(int(bat["last_deviation_tenths"]))
        for row in store.all(
            "SELECT * FROM bat_assignments WHERE bat_id = ?", (bat["id"],)
        ):
            entry["assignments"] += 1
            if row["released_on"]:
                entry["held_days"].append(
                    (
                        parse_date(str(row["released_on"]))
                        - parse_date(str(row["assigned_on"]))
                    ).days
                )
    report = []
    for entry in materials.values():
        deviations = entry.pop("deviations_tenths")
        held = entry.pop("held_days")
        entry["mean_deviation_tenths"] = (
            round(sum(deviations) / len(deviations)) if deviations else None
        )
        entry["mean_held_days_tenths"] = (
            round(10 * sum(held) / len(held)) if held else None
        )
        report.append(entry)
    report.sort(key=lambda e: str(e["material"]))
    warnings = [
        f"{e['material']} bats average"
        f" {e['mean_deviation_tenths']} tenths of a millimetre out of"
        " flat; check the storage rack"
        for e in report
        if e["mean_deviation_tenths"] is not None
        and int(e["mean_deviation_tenths"]) > FLAT_WATCH_TENTHS
    ]
    return {"materials": report, "warnings": warnings}


def bat_summary(store: Store, *, on: str | date) -> dict[str, Any]:
    bats = list_bats(store)
    by_status: dict[str, int] = {}
    for bat in bats:
        by_status[str(bat["status"])] = by_status.get(str(bat["status"]), 0) + 1
    free = [
        str(b["code"])
        for b in bats
        if b["status"] == "active" and b["current_piece_code"] is None
    ]
    return {
        "bats": len(bats),
        "by_status": by_status,
        "free": free,
        "carrying": [
            f"{b['code']}:{b['current_piece_code']}"
            for b in bats
            if b["current_piece_code"] is not None
        ],
        "attention": [str(b["code"]) for b in bat_attention(store, on=on)],
    }
