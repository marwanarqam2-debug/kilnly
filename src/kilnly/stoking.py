"""Stoking and kiln atmosphere log for wood and gas firings.

An electric kiln follows its controller; a wood or gas kiln follows
its crew. What the ware actually experienced -- how often the firebox
was stoked, when reduction began and ended, where the damper sat,
when the soda went in -- decides flashing, carbon trapping and
whether the tenmoku breaks rust or stays black. This module is the
crew's logbook, with the physics enforced:

- Only wood and gas firings take atmosphere events; an electric
  kiln has no damper to move and the log refuses to pretend.
  Stoking is wood-only, burner adjustments gas-only; damper,
  reduction and salt/soda belong to both.
- Events are timestamped, attributed to an active member, and must
  run in time order per firing -- a log rewritten from memory at
  breakfast is fiction. Only a firing still in its firing phase
  accepts events; cooling needs no stoke.
- A stoke records the wood actually thrown in, by weight. A damper
  or burner event records the new setting as a percentage. Salt or
  soda needs a recorded temperature of at least 1000 C, because
  thrown in cooler it does nothing but corrode.
- Reduction is a state, not a note: it cannot start twice, cannot
  end before it starts, and a report that finds it still open at
  the last event says so -- ware left in reduction through cooling
  is a choice someone should have to own.
- The firing report replays the log: total fuel, stoke count and
  rhythm (average and longest gap; a wood kiln left ninety minutes
  unstoked at temperature is stalling), reduction minutes across
  closed periods, damper moves, peak recorded temperature, and
  fuel burned per hour across the logged span.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime
from typing import Any

from . import firings, kilns, members
from .errors import (
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .store import Store, lookup_code_or_id, rows_by_id
from .values import now_iso, parse_tenths, require_choice, require_code, require_range
from .watch import parse_moment

KINDS = (
    "stoke",
    "burner",
    "damper",
    "ash_poke",
    "salt_soda",
    "reduction_start",
    "reduction_end",
)
FUEL_KINDS: dict[str, tuple[str, ...]] = {
    "wood": (
        "stoke",
        "damper",
        "ash_poke",
        "salt_soda",
        "reduction_start",
        "reduction_end",
    ),
    "gas": (
        "burner",
        "damper",
        "salt_soda",
        "reduction_start",
        "reduction_end",
    ),
}
SETTING_KINDS = ("damper", "burner")
SALT_MIN_TEMP_C = 1000
STOKE_GAP_WARNING_MINUTES = 90


def _firing_kiln(
    store: Store, firing_ref: str | int
) -> tuple[dict[str, Any], dict[str, Any]]:
    firing = firings.get_firing(store, firing_ref)
    kiln = kilns.get_kiln(store, str(firing["kiln_code"]))
    return firing, kiln


def _decorate_event(
    row: dict[str, Any], firing_code: Any, kiln_code: Any, member_code: Any
) -> dict[str, Any]:
    return {
        **row,
        "firing_code": firing_code,
        "kiln_code": kiln_code,
        "member_code": member_code,
    }


def _decorate_rows(store: Store, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    firing_rows = rows_by_id(store, "firings", [int(row["firing_id"]) for row in rows])
    # A firing's kiln is the kiln its load was fired in.
    load_rows = rows_by_id(
        store, "loads", [int(f["load_id"]) for f in firing_rows.values()]
    )
    kiln_rows = rows_by_id(
        store, "kilns", [int(load["kiln_id"]) for load in load_rows.values()]
    )
    member_rows = rows_by_id(store, "members", [int(row["member_id"]) for row in rows])
    return [
        _decorate_event(
            row,
            firing_rows[int(row["firing_id"])]["code"],
            kiln_rows[
                int(
                    load_rows[int(firing_rows[int(row["firing_id"])]["load_id"])][
                        "kiln_id"
                    ]
                )
            ]["code"],
            member_rows[int(row["member_id"])]["code"],
        )
        for row in rows
    ]


def get_event(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "stoke_events", ref)
    if row is None:
        raise NotFoundError(f"stoke event not found: {ref}")
    return _decorate_rows(store, [row])[0]


def list_events(
    store: Store, *, firing_ref: str = "", kind: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if firing_ref:
        clauses.append("firing_id = ?")
        params.append(firings.get_firing(store, firing_ref)["id"])
    if kind:
        clauses.append("kind = ?")
        params.append(require_choice(kind, KINDS, "event kind"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM stoke_events{where} ORDER BY at, id",  # noqa: S608
        tuple(params),
    )
    return _decorate_rows(store, rows)


def _reduction_open(events: list[dict[str, Any]]) -> bool:
    open_now = False
    for event in events:
        if event["kind"] == "reduction_start":
            open_now = True
        elif event["kind"] == "reduction_end":
            open_now = False
    return open_now


def log_event(
    store: Store,
    actor: str,
    *,
    code: str,
    firing_ref: str | int,
    member_ref: str | int,
    kind: str,
    at: str | datetime,
    fuel_kg: float | int | str = 0,
    setting_pct: int | None = None,
    temperature_c: int | None = None,
    note: str = "",
) -> dict[str, Any]:
    code = require_code(code, "event code")
    kind = require_choice(kind, KINDS, "event kind")
    moment = parse_moment(at, "event time")
    fuel_tenths = parse_tenths(fuel_kg, "fuel kg")
    require_range(fuel_tenths, 0, 100000, "fuel kg")
    if temperature_c is not None:
        require_range(temperature_c, 0, 1600, "temperature")
    if kind == "stoke" and fuel_tenths == 0:
        raise ValidationError("a stoke records the wood thrown in, by weight")
    if kind != "stoke" and fuel_tenths:
        raise ValidationError(f"a {kind} event carries no fuel weight")
    if kind in SETTING_KINDS:
        if setting_pct is None:
            raise ValidationError(f"a {kind} event records the new setting")
        require_range(setting_pct, 0, 100, "setting percent")
    elif setting_pct is not None:
        raise ValidationError(f"a {kind} event has no setting percentage")
    if kind == "salt_soda" and (
        temperature_c is None or temperature_c < SALT_MIN_TEMP_C
    ):
        raise ValidationError(
            f"salt/soda needs a recorded temperature of at least"
            f" {SALT_MIN_TEMP_C} C; cooler it only corrodes"
        )
    try:
        with store.write(actor, "stoking.log", "stoke_event", detail={"code": code}):
            firing, kiln = _firing_kiln(store, firing_ref)
            member = members.require_active(store, member_ref)
            if kiln["fuel"] == "electric":
                raise ValidationError(
                    f"kiln {kiln['code']} is electric; it has no" " atmosphere to log"
                )
            if kind not in FUEL_KINDS[str(kiln["fuel"])]:
                raise ValidationError(f"a {kiln['fuel']} kiln takes no {kind} events")
            if firing["status"] != "firing":
                raise TransitionError(
                    f"firing {firing['code']} is {firing['status']};"
                    " atmosphere events belong to the firing phase"
                )
            events = list_events(store, firing_ref=str(firing["code"]))
            if events and moment < parse_moment(str(events[-1]["at"])):
                raise ValidationError(
                    "events run in time order; this one predates the"
                    f" last logged event at {events[-1]['at']}"
                )
            if kind == "reduction_start" and _reduction_open(events):
                raise TransitionError("reduction is already running on this firing")
            if kind == "reduction_end" and not _reduction_open(events):
                raise TransitionError("reduction is not running on this firing")
            cursor = store.conn.execute(
                "INSERT INTO stoke_events (code, firing_id, member_id,"
                " kind, at, fuel_kg_tenths, setting_pct, temperature_c,"
                " note, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    code,
                    firing["id"],
                    member["id"],
                    kind,
                    moment.isoformat(),
                    fuel_tenths,
                    setting_pct,
                    temperature_c,
                    note.strip(),
                    now_iso(),
                ),
            )
            event_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(exc, f"event code already exists: {code}") from exc
    return get_event(store, event_id)


def atmosphere_report(store: Store, firing_ref: str | int) -> dict[str, Any]:
    firing, kiln = _firing_kiln(store, firing_ref)
    events = list_events(store, firing_ref=str(firing["code"]))
    stokes = [e for e in events if e["kind"] == "stoke"]
    gaps = [
        int(
            (parse_moment(str(b["at"])) - parse_moment(str(a["at"]))).total_seconds()
            // 60
        )
        for a, b in zip(stokes, stokes[1:], strict=False)
    ]
    reduction_minutes = 0
    started: datetime | None = None
    for event in events:
        if event["kind"] == "reduction_start":
            started = parse_moment(str(event["at"]))
        elif event["kind"] == "reduction_end" and started is not None:
            reduction_minutes += int(
                (parse_moment(str(event["at"])) - started).total_seconds() // 60
            )
            started = None
    fuel_tenths = sum(int(e["fuel_kg_tenths"]) for e in events)
    span_minutes = 0
    if len(events) >= 2:
        span_minutes = int(
            (
                parse_moment(str(events[-1]["at"])) - parse_moment(str(events[0]["at"]))
            ).total_seconds()
            // 60
        )
    warnings: list[str] = []
    if kiln["fuel"] == "wood" and gaps and max(gaps) > STOKE_GAP_WARNING_MINUTES:
        warnings.append(
            f"longest stoke gap {max(gaps)} minutes; the kiln was" " left to stall"
        )
    if started is not None:
        warnings.append("reduction still open at the last logged event")
    if not events and kiln["fuel"] != "electric":
        warnings.append("no atmosphere events logged for this firing")
    temps = [int(e["temperature_c"]) for e in events if e["temperature_c"] is not None]
    return {
        "firing_code": firing["code"],
        "firing_status": firing["status"],
        "kiln_code": kiln["code"],
        "fuel": kiln["fuel"],
        "events": len(events),
        "stokes": len(stokes),
        "fuel_kg_tenths": fuel_tenths,
        "average_stoke_gap_minutes": (sum(gaps) // len(gaps)) if gaps else None,
        "longest_stoke_gap_minutes": max(gaps) if gaps else None,
        "reduction_minutes": reduction_minutes,
        "reduction_open": started is not None,
        "damper_moves": sum(1 for e in events if e["kind"] == "damper"),
        "burner_moves": sum(1 for e in events if e["kind"] == "burner"),
        "salt_soda_events": sum(1 for e in events if e["kind"] == "salt_soda"),
        "peak_temperature_c": max(temps) if temps else None,
        "span_minutes": span_minutes,
        "fuel_kg_per_hour_tenths": (
            fuel_tenths * 60 // span_minutes if span_minutes else None
        ),
        "crew": sorted({str(e["member_code"]) for e in events}),
        "warnings": warnings,
    }


def stoking_summary(store: Store) -> dict[str, Any]:
    events = list_events(store)
    by_kind: dict[str, int] = {}
    for event in events:
        by_kind[str(event["kind"])] = by_kind.get(str(event["kind"]), 0) + 1
    return {
        "events": len(events),
        "by_kind": by_kind,
        "firings_logged": len({int(e["firing_id"]) for e in events}),
        "fuel_kg_tenths": sum(int(e["fuel_kg_tenths"]) for e in events),
        "crew": sorted({str(e["member_code"]) for e in events}),
    }
