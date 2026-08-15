"""Firing energy metering: what a firing actually cost to run.

Schedules carry an energy *estimate* (element power, duration, an
average duty cycle). Estimates drift from reality as elements age,
thermocouples wander and loads get denser, and the studio pays the
meter, not the estimate. This module records the meter:

- Each finished firing (completed, failed or aborted — a failed
  firing still burned energy) can be metered once, from the kiln's
  cumulative meter readings before and after. Readings are stored
  in integer milli-units (kWh for electric kilns, cubic metres of
  gas, kilograms of wood) so arithmetic stays exact.
- The meter is cumulative and shared, so continuity is enforced:
  a firing's start reading may not sit below the last reading
  recorded for that kiln. A replaced meter restarts the dial, but
  only with a note saying so — otherwise a transposed digit would
  quietly invent or erase a month of firings.
- Actual use is compared with the schedule estimate and priced at
  a tariff in cents per unit. Variance beyond fifteen percent
  either way is flagged: a kiln creeping over estimate firing
  after firing is elements ageing toward a burnout, and the
  variance report shows that trend per kiln.
- The cost is allocated to the ware in the load by each piece's
  share of the load's firing fees (the studio's existing measure
  of shelf space taken), in exact cents by largest remainder, and
  invoiced to owners exactly once through the billing core.
  Amending a mis-read meter is allowed only before allocation;
  after money has been split, the record stands.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import date
from typing import Any

from . import billing, firings, kilns, loads, schedules
from .errors import (
    ConflictError,
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .store import Store, grouped_rows, lookup_code_or_id, rows_by_id
from .values import now_iso, parse_date, require_choice, require_code

UNITS = {"electric": "kwh", "gas": "cubic_metre", "wood": "kg"}
STATUSES = ("recorded", "allocated", "invoiced")
VERDICTS = ("within", "over", "under", "unestimated")
METERABLE_FIRING_STATUSES = ("completed", "failed", "aborted")
# Variance beyond this (tenths of a percent) is flagged.
VARIANCE_FLAG_TENTHS = 150
_READING_RE = re.compile(r"^(\d+)(?:\.(\d{1,3}))?$")


def parse_reading(value: str | int | float, field: str = "meter reading") -> int:
    """Parse a decimal meter reading into integer milli-units."""
    if isinstance(value, int):
        return value * 1000
    match = _READING_RE.fullmatch(str(value).strip())
    if not match:
        raise ValidationError(
            f"{field} must be a number with at most three decimals: {value!r}"
        )
    whole, fraction = match.groups()
    return int(whole) * 1000 + int((fraction or "0").ljust(3, "0"))


def format_units(milliunits: int, unit: str) -> str:
    sign = "-" if milliunits < 0 else ""
    milliunits = abs(milliunits)
    return f"{sign}{milliunits // 1000}.{milliunits % 1000:03d} {unit}"


def variance_verdict(
    used_milliunits: int, estimated_milliunits: int | None
) -> dict[str, Any]:
    """Signed variance in tenths of a percent, and its verdict."""
    if not estimated_milliunits:
        return {"variance_tenths": None, "verdict": "unestimated"}
    variance = round(
        (used_milliunits - estimated_milliunits) * 1000 / estimated_milliunits
    )
    if variance > VARIANCE_FLAG_TENTHS:
        verdict = "over"
    elif variance < -VARIANCE_FLAG_TENTHS:
        verdict = "under"
    else:
        verdict = "within"
    return {"variance_tenths": variance, "verdict": verdict}


def _estimate_milliunits(store: Store, firing: dict[str, Any]) -> int | None:
    kiln = kilns.get_kiln(store, int(firing["kiln_id"]))
    if kiln["fuel"] != "electric":
        return None
    estimate = schedules.energy_estimate(
        store, int(firing["schedule_id"]), int(firing["kiln_id"])
    )
    return int(estimate["estimated_kwh_tenths"]) * 100


def _decorate_energy(
    row: dict[str, Any],
    firing: dict[str, Any],
    load: dict[str, Any],
    kiln: dict[str, Any],
    schedule: dict[str, Any],
    allocations: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        **row,
        "firing_code": firing["code"],
        "firing_status": firing["status"],
        "kiln_code": kiln["code"],
        "load_code": load["code"],
        "schedule_code": schedule["code"],
        "used": format_units(int(row["used_milliunits"]), str(row["unit"])),
        "allocations": allocations,
        "allocated_cents": sum(int(a["allocated_cents"]) for a in allocations),
    }


def _decorate_rows(store: Store, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not rows:
        return []
    firing_rows = rows_by_id(store, "firings", [int(row["firing_id"]) for row in rows])
    load_rows = rows_by_id(
        store, "loads", [int(firing["load_id"]) for firing in firing_rows.values()]
    )
    kiln_rows = rows_by_id(
        store, "kilns", [int(load["kiln_id"]) for load in load_rows.values()]
    )
    schedule_rows = rows_by_id(
        store,
        "schedules",
        [int(firing["schedule_id"]) for firing in firing_rows.values()],
    )
    grouped = grouped_rows(
        store,
        "energy_allocations",
        "firing_energy_id",
        [int(row["id"]) for row in rows],
        frozenset({"firing_energy_id"}),
    )
    piece_rows = rows_by_id(
        store,
        "pieces",
        [
            int(allocation["piece_id"])
            for group in grouped.values()
            for allocation in group
        ],
    )
    member_rows = rows_by_id(
        store,
        "members",
        [
            int(allocation["member_id"])
            for group in grouped.values()
            for allocation in group
        ],
    )
    allocations = {
        energy_id: [
            {
                **allocation,
                "piece_code": piece_rows[int(allocation["piece_id"])]["code"],
                "member_code": member_rows[int(allocation["member_id"])]["code"],
            }
            for allocation in group
        ]
        for energy_id, group in grouped.items()
    }
    decorated = []
    for row in rows:
        firing = firing_rows[int(row["firing_id"])]
        load = load_rows[int(firing["load_id"])]
        decorated.append(
            _decorate_energy(
                row,
                firing,
                load,
                kiln_rows[int(load["kiln_id"])],
                schedule_rows[int(firing["schedule_id"])],
                allocations[int(row["id"])],
            )
        )
    return decorated


def get_energy(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "firing_energy", ref)
    if row is None:
        raise NotFoundError(f"firing energy record not found: {ref}")
    return _decorate_rows(store, [row])[0]


def list_energy(
    store: Store, *, status: str = "", kiln_ref: str = "", verdict: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, STATUSES, "energy status"))
    if verdict:
        clauses.append("verdict = ?")
        params.append(require_choice(verdict, VERDICTS, "variance verdict"))
    if kiln_ref:
        clauses.append("kiln_id = ?")
        params.append(int(kilns.get_kiln(store, kiln_ref)["id"]))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM firing_energy{where} ORDER BY recorded_on, id",  # noqa: S608
        tuple(params),
    )
    return _decorate_rows(store, rows)


def _last_reading(store: Store, kiln_id: int) -> dict[str, Any] | None:
    return store.one(
        "SELECT * FROM meter_readings WHERE kiln_id = ? ORDER BY id DESC LIMIT 1",
        (kiln_id,),
    )


def meter_readings(store: Store, kiln_ref: str | int) -> list[dict[str, Any]]:
    kiln = kilns.get_kiln(store, kiln_ref)
    rows = store.all(
        "SELECT * FROM meter_readings WHERE kiln_id = ? ORDER BY id",
        (kiln["id"],),
    )
    for row in rows:
        row["kiln_code"] = kiln["code"]
        row["reading"] = format_units(int(row["reading_milliunits"]), str(row["unit"]))
    return rows


def _record_reading(
    store: Store,
    *,
    kiln_id: int,
    unit: str,
    kind: str,
    reading_milliunits: int,
    firing_id: int | None,
    on: date,
    note: str,
) -> None:
    store.conn.execute(
        "INSERT INTO meter_readings (kiln_id, unit, kind, reading_milliunits,"
        " firing_id, read_on, note, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            kiln_id,
            unit,
            kind,
            reading_milliunits,
            firing_id,
            on.isoformat(),
            note,
            now_iso(),
        ),
    )


def record_energy(
    store: Store,
    actor: str,
    *,
    code: str,
    firing_ref: str | int,
    start_reading: str | int | float,
    end_reading: str | int | float,
    rate_cents_per_unit: int = 0,
    meter_replaced: bool = False,
    on: str | date | None = None,
    notes: str = "",
) -> dict[str, Any]:
    """Meter one finished firing from its kiln's cumulative meter."""
    code = require_code(code, "energy code")
    start = parse_reading(start_reading, "start reading")
    end = parse_reading(end_reading, "end reading")
    if rate_cents_per_unit < 0:
        raise ValidationError("tariff rate must not be negative")
    if end <= start:
        raise ValidationError(
            "end reading must be above the start reading; a firing"
            " that used no energy was not a firing"
        )
    if meter_replaced and not notes.strip():
        raise ValidationError("a replaced meter needs a note saying so")
    when = parse_date(on, "recorded date") if on else date.today()
    try:
        with store.write(
            actor, "energy.record", "firing_energy", detail={"code": code}
        ):
            firing = firings.get_firing(store, firing_ref)
            if firing["status"] not in METERABLE_FIRING_STATUSES:
                raise TransitionError(
                    f"firing {firing['code']} is {firing['status']}; meter"
                    " it once it has finished, failed or been aborted"
                )
            existing = store.one(
                "SELECT code FROM firing_energy WHERE firing_id = ?",
                (firing["id"],),
            )
            if existing is not None:
                raise ConflictError(
                    f"firing {firing['code']} is already metered as"
                    f" {existing['code']}"
                )
            kiln = kilns.get_kiln(store, int(firing["kiln_id"]))
            unit = UNITS[str(kiln["fuel"])]
            last = _last_reading(store, int(kiln["id"]))
            if (
                last is not None
                and not meter_replaced
                and start < int(last["reading_milliunits"])
            ):
                raise ConflictError(
                    f"start reading is below kiln {kiln['code']}'s last"
                    " recorded reading ("
                    f"{format_units(int(last['reading_milliunits']), unit)}"
                    f" on {last['read_on']}); the meter only runs forward"
                    " unless it was replaced"
                )
            used = end - start
            estimated = _estimate_milliunits(store, firing)
            verdict = variance_verdict(used, estimated)
            cost = round(used * rate_cents_per_unit / 1000)
            cursor = store.conn.execute(
                "INSERT INTO firing_energy (code, firing_id, kiln_id, unit,"
                " start_milliunits, end_milliunits, used_milliunits,"
                " estimated_milliunits, variance_tenths, verdict,"
                " rate_cents_per_unit, cost_cents, status, recorded_on,"
                " notes, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?,"
                " ?, ?, 'recorded', ?, ?, ?)",
                (
                    code,
                    firing["id"],
                    kiln["id"],
                    unit,
                    start,
                    end,
                    used,
                    estimated,
                    verdict["variance_tenths"],
                    verdict["verdict"],
                    rate_cents_per_unit,
                    cost,
                    when.isoformat(),
                    notes.strip(),
                    now_iso(),
                ),
            )
            energy_id = int(cursor.lastrowid or 0)
            if meter_replaced:
                _record_reading(
                    store,
                    kiln_id=int(kiln["id"]),
                    unit=unit,
                    kind="replacement",
                    reading_milliunits=start,
                    firing_id=int(firing["id"]),
                    on=when,
                    note=notes.strip(),
                )
            _record_reading(
                store,
                kiln_id=int(kiln["id"]),
                unit=unit,
                kind="firing_start",
                reading_milliunits=start,
                firing_id=int(firing["id"]),
                on=when,
                note="",
            )
            _record_reading(
                store,
                kiln_id=int(kiln["id"]),
                unit=unit,
                kind="firing_end",
                reading_milliunits=end,
                firing_id=int(firing["id"]),
                on=when,
                note="",
            )
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"energy code already exists: {code}"
        ) from exc
    return get_energy(store, energy_id)


def amend_energy(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    end_reading: str | int | float,
    note: str,
    on: str | date | None = None,
) -> dict[str, Any]:
    """Correct a mis-read end meter, only before allocation."""
    if not note.strip():
        raise ValidationError("amending a meter reading needs a note")
    end = parse_reading(end_reading, "end reading")
    when = parse_date(on, "amended date") if on else date.today()
    with store.write(actor, "energy.amend", "firing_energy"):
        row = get_energy(store, ref)
        if row["status"] != "recorded":
            raise TransitionError(
                f"energy record {row['code']} is {row['status']}; readings"
                " are only amended before the cost is allocated"
            )
        if end <= int(row["start_milliunits"]):
            raise ValidationError("end reading must be above the start reading")
        used = end - int(row["start_milliunits"])
        verdict = variance_verdict(used, row["estimated_milliunits"])
        cost = round(used * int(row["rate_cents_per_unit"]) / 1000)
        store.conn.execute(
            "UPDATE firing_energy SET end_milliunits = ?, used_milliunits = ?,"
            " variance_tenths = ?, verdict = ?, cost_cents = ?, notes = ?"
            " WHERE id = ?",
            (
                end,
                used,
                verdict["variance_tenths"],
                verdict["verdict"],
                cost,
                note.strip(),
                row["id"],
            ),
        )
        _record_reading(
            store,
            kiln_id=int(row["kiln_id"]),
            unit=str(row["unit"]),
            kind="amendment",
            reading_milliunits=end,
            firing_id=int(row["firing_id"]),
            on=when,
            note=note.strip(),
        )
    return get_energy(store, int(row["id"]))


def allocate_energy(store: Store, actor: str, ref: str | int) -> dict[str, Any]:
    """Split the firing's energy cost across its load, exact cents.

    Shares follow each piece's firing fee — the shelf space it took
    — with the rounding remainder going to the largest fractional
    shares, so allocations always sum to the metered cost.
    """
    with store.write(actor, "energy.allocate", "firing_energy"):
        row = get_energy(store, ref)
        if row["status"] != "recorded":
            raise TransitionError(
                f"energy record {row['code']} is {row['status']}; only a"
                " recorded cost allocates, and only once"
            )
        firing = firings.get_firing(store, int(row["firing_id"]))
        load = loads.get_load(store, int(firing["load_id"]))
        items = load["items"]
        if not items:
            raise TransitionError(
                f"load {load['code']} carried no ware; there is nobody"
                " to allocate the energy cost to"
            )
        total_fee = sum(int(item["fee_cents"]) for item in items)
        cost = int(row["cost_cents"])
        shares: list[tuple[int, int, dict[str, Any]]] = []
        allocated = 0
        for item in items:
            if total_fee > 0:
                exact = cost * int(item["fee_cents"]) / total_fee
            else:
                exact = cost / len(items)
            base = int(exact)
            shares.append((base, round((exact - base) * 1000000), item))
            allocated += base
        remainder = cost - allocated
        order = sorted(range(len(shares)), key=lambda i: -shares[i][1])
        amounts = [share[0] for share in shares]
        for index in order[:remainder]:
            amounts[index] += 1
        for amount, (_base, _frac, item) in zip(amounts, shares, strict=True):
            share_tenths = (
                round(int(item["fee_cents"]) * 1000 / total_fee) if total_fee else 0
            )
            store.conn.execute(
                "INSERT INTO energy_allocations (firing_energy_id, piece_id,"
                " member_id, basis_fee_cents, share_tenths, allocated_cents,"
                " created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    row["id"],
                    item["piece_id"],
                    item["member_id"],
                    item["fee_cents"],
                    share_tenths,
                    amount,
                    now_iso(),
                ),
            )
        store.conn.execute(
            "UPDATE firing_energy SET status = 'allocated' WHERE id = ?",
            (row["id"],),
        )
    return get_energy(store, int(row["id"]))


def invoice_energy(
    store: Store, actor: str, ref: str | int, *, on: str | date | None = None
) -> dict[str, Any]:
    """Invoice each owner's allocated share exactly once."""
    when = parse_date(on, "invoice date") if on else date.today()
    with store.write(actor, "energy.invoice", "firing_energy"):
        row = get_energy(store, ref)
        if row["status"] != "allocated":
            raise TransitionError(
                f"energy record {row['code']} is {row['status']}; allocate"
                " before invoicing, and invoice only once"
            )
        by_member: dict[int, list[dict[str, Any]]] = {}
        for allocation in row["allocations"]:
            if int(allocation["allocated_cents"]) > 0:
                by_member.setdefault(int(allocation["member_id"]), []).append(
                    allocation
                )
        invoice_ids: list[int] = []
        for member_id, allocations in sorted(by_member.items()):
            invoice = billing.create_invoice(store, actor, member_ref=member_id)
            invoice_id = int(invoice["id"])
            for allocation in allocations:
                billing.add_line(
                    store,
                    actor,
                    invoice_id=invoice_id,
                    description=(
                        f"Energy share {allocation['piece_code']} firing"
                        f" {row['firing_code']} ({row['used']})"
                    ),
                    amount_cents=int(allocation["allocated_cents"]),
                    source_type="energy_allocation",
                    source_id=int(allocation["id"]),
                )
                store.conn.execute(
                    "UPDATE energy_allocations SET invoice_id = ? WHERE id = ?",
                    (invoice_id, allocation["id"]),
                )
            billing.issue_invoice(store, actor, invoice_id, issued_on=when)
            invoice_ids.append(invoice_id)
        store.conn.execute(
            "UPDATE firing_energy SET status = 'invoiced' WHERE id = ?",
            (row["id"],),
        )
    result = get_energy(store, int(row["id"]))
    result["invoice_ids"] = invoice_ids
    return result


def unmetered_firings(store: Store) -> list[dict[str, Any]]:
    """Finished firings with no meter record yet."""
    rows = store.all(
        "SELECT f.id FROM firings f WHERE f.status IN"
        " ('completed', 'failed', 'aborted') AND NOT EXISTS"
        " (SELECT 1 FROM firing_energy e WHERE e.firing_id = f.id)"
        " ORDER BY f.started_on, f.id"
    )
    return firings.list_firings_by_ids(store, [int(row["id"]) for row in rows])


def variance_report(store: Store) -> list[dict[str, Any]]:
    """Per-kiln actual-vs-estimate trend; creeping over means ageing."""
    by_kiln: dict[str, dict[str, Any]] = {}
    for row in list_energy(store):
        bucket = by_kiln.setdefault(
            str(row["kiln_code"]),
            {
                "kiln_code": row["kiln_code"],
                "unit": row["unit"],
                "firings": 0,
                "used_milliunits": 0,
                "cost_cents": 0,
                "over": 0,
                "under": 0,
                "variances": [],
            },
        )
        bucket["firings"] += 1
        bucket["used_milliunits"] += int(row["used_milliunits"])
        bucket["cost_cents"] += int(row["cost_cents"])
        bucket["over"] += int(row["verdict"] == "over")
        bucket["under"] += int(row["verdict"] == "under")
        if row["variance_tenths"] is not None:
            bucket["variances"].append(int(row["variance_tenths"]))
    report = []
    for bucket in by_kiln.values():
        variances: list[int] = bucket.pop("variances")
        bucket["average_variance_tenths"] = (
            round(sum(variances) / len(variances)) if variances else None
        )
        bucket["latest_variance_tenths"] = variances[-1] if variances else None
        bucket["ageing_warning"] = bool(
            len(variances) >= 3
            and variances[-1] > variances[0]
            and variances[-1] > VARIANCE_FLAG_TENTHS
        )
        report.append(bucket)
    return sorted(report, key=lambda row: str(row["kiln_code"]))


def member_energy_totals(store: Store) -> list[dict[str, Any]]:
    """Allocated and invoiced energy cost per member."""
    by_member: dict[str, dict[str, Any]] = {}
    for row in list_energy(store):
        for allocation in row["allocations"]:
            bucket = by_member.setdefault(
                str(allocation["member_code"]),
                {
                    "member_code": allocation["member_code"],
                    "pieces": 0,
                    "allocated_cents": 0,
                    "invoiced_cents": 0,
                },
            )
            bucket["pieces"] += 1
            bucket["allocated_cents"] += int(allocation["allocated_cents"])
            if allocation["invoice_id"] is not None:
                bucket["invoiced_cents"] += int(allocation["allocated_cents"])
    return sorted(by_member.values(), key=lambda row: str(row["member_code"]))


def energy_summary(store: Store) -> dict[str, Any]:
    rows = list_energy(store)
    by_status: dict[str, int] = {}
    by_verdict: dict[str, int] = {}
    for row in rows:
        by_status[str(row["status"])] = by_status.get(str(row["status"]), 0) + 1
        by_verdict[str(row["verdict"])] = by_verdict.get(str(row["verdict"]), 0) + 1
    return {
        "records": len(rows),
        "by_status": by_status,
        "by_verdict": by_verdict,
        "total_cost_cents": sum(int(row["cost_cents"]) for row in rows),
        "allocated_cents": sum(int(row["allocated_cents"]) for row in rows),
        "unmetered_firings": len(unmetered_firings(store)),
        "members": member_energy_totals(store),
    }


# Assumed firings over a furniture item's life, by material: the
# wear allowance charged against a firing is replacement cost
# spread over that life. Silicon carbide outlasts cordierite
# several times over; mullite posts are the consumable end.
FURNITURE_LIFE_FIRINGS = {
    "cordierite": 100,
    "silicon_carbide": 250,
    "alumina": 150,
    "mullite": 60,
}
# Charged must clear cost by this margin (tenths of a percent of
# cost) before a firing counts as healthy rather than thin.
HEALTHY_MARGIN_TENTHS = 100


def _wear_cents(store: Store, load_id: int) -> tuple[int, int]:
    """Furniture wear allowance for a load, and items assigned."""
    rows = store.all(
        "SELECT f.material, f.cost_cents FROM furniture_uses u"
        " JOIN furniture f ON f.id = u.furniture_id WHERE u.load_id = ?",
        (load_id,),
    )
    wear = sum(
        int(row["cost_cents"]) // FURNITURE_LIFE_FIRINGS.get(str(row["material"]), 100)
        for row in rows
    )
    return wear, len(rows)


def _attributable_paid_cents(store: Store, lines: list[tuple[int, int]]) -> int:
    """Cash collected toward (invoice_id, line_cents) charges.

    A payment settles an invoice as a whole, so the share of it
    attributable to these lines is pro-rated by line total against
    invoice total, per invoice, rounded to the cent.
    """
    by_invoice: dict[int, int] = {}
    for invoice_id, cents in lines:
        by_invoice[invoice_id] = by_invoice.get(invoice_id, 0) + cents
    collected = 0
    for invoice_id, cents in by_invoice.items():
        invoice = billing.get_invoice(store, invoice_id)
        total = int(invoice["total_cents"])
        if total > 0 and invoice["status"] != "void":
            collected += round(int(invoice["paid_cents"]) * cents / total)
    return collected


def cost_recovery(store: Store, *, kiln_ref: str = "") -> list[dict[str, Any]]:
    """Did each metered firing pay for itself?

    The studio charges two things for a firing: the per-piece
    firing fees set when the load was packed, and (once allocated
    and invoiced) each owner's share of the metered energy cost.
    Against that stands the real cost: the metered energy plus a
    furniture wear allowance for the shelves and posts assigned
    to the load, replacement cost spread over the material's
    expected firing life. A firing whose charges do not cover
    that cost is under-recovered — the fee table, not the meter,
    is wrong — and the report says how far fees would have to
    rise, per piece and in percent, to break even. Collected
    cash is pro-rated from the invoices carrying the fee and
    energy lines, so charged-but-unpaid is never mistaken for
    recovered. Worst recovery first.
    """
    report = []
    for row in list_energy(store, kiln_ref=kiln_ref):
        firing = firings.get_firing(store, int(row["firing_id"]))
        load = loads.get_load(store, int(firing["load_id"]))
        items = load["items"]
        fees = int(load["total_fee_cents"])
        energy_cost = int(row["cost_cents"])
        wear, furniture_items = _wear_cents(store, int(load["id"]))
        total_cost = energy_cost + wear
        allocations = row["allocations"]
        energy_allocated = sum(int(a["allocated_cents"]) for a in allocations)
        energy_invoiced = sum(
            int(a["allocated_cents"])
            for a in allocations
            if a["invoice_id"] is not None
        )
        charged = fees + energy_invoiced
        fee_lines = store.all(
            "SELECT invoice_id, amount_cents FROM invoice_lines"
            " WHERE source_type = 'load_item' AND source_id IN"
            " (SELECT id FROM load_items WHERE load_id = ?)",
            (int(load["id"]),),
        )
        lines = [
            (int(line["invoice_id"]), int(line["amount_cents"])) for line in fee_lines
        ] + [
            (int(a["invoice_id"]), int(a["allocated_cents"]))
            for a in allocations
            if a["invoice_id"] is not None
        ]
        collected = _attributable_paid_cents(store, lines)
        margin = charged - total_cost
        recovery_tenths = round(charged * 1000 / total_cost) if total_cost > 0 else None
        if total_cost == 0:
            verdict = "no_cost_recorded"
        elif charged < total_cost:
            verdict = "under_recovered"
        elif margin * 1000 < total_cost * HEALTHY_MARGIN_TENTHS:
            verdict = "thin"
        else:
            verdict = "healthy"
        shortfall = max(0, total_cost - charged)
        pieces = len(items)
        members: dict[str, dict[str, Any]] = {}
        for item in items:
            entry = members.setdefault(
                str(item["member_code"]),
                {
                    "member_code": item["member_code"],
                    "pieces": 0,
                    "fee_cents": 0,
                    "energy_cents": 0,
                },
            )
            entry["pieces"] += 1
            entry["fee_cents"] += int(item["fee_cents"])
        for allocation in allocations:
            entry = members.setdefault(
                str(allocation["member_code"]),
                {
                    "member_code": allocation["member_code"],
                    "pieces": 0,
                    "fee_cents": 0,
                    "energy_cents": 0,
                },
            )
            entry["energy_cents"] += int(allocation["allocated_cents"])
        for entry in members.values():
            entry["charged_cents"] = int(entry["fee_cents"]) + (
                int(entry["energy_cents"]) if energy_invoiced else 0
            )
            entry["cost_share_cents"] = (
                round(total_cost * int(entry["fee_cents"]) / fees) if fees > 0 else 0
            )
        report.append(
            {
                "energy_code": row["code"],
                "firing_code": row["firing_code"],
                "kiln_code": row["kiln_code"],
                "load_code": row["load_code"],
                "energy_status": row["status"],
                "pieces": pieces,
                "energy_cost_cents": energy_cost,
                "wear_cents": wear,
                "furniture_items": furniture_items,
                "total_cost_cents": total_cost,
                "fee_cents": fees,
                "energy_allocated_cents": energy_allocated,
                "energy_invoiced_cents": energy_invoiced,
                "charged_cents": charged,
                "collected_cents": collected,
                "outstanding_cents": charged - collected,
                "margin_cents": margin,
                "recovery_tenths": recovery_tenths,
                "shortfall_cents": shortfall,
                "uplift_per_piece_cents": (
                    -(-shortfall // pieces) if pieces and shortfall else 0
                ),
                "fee_uplift_tenths": (
                    round(shortfall * 1000 / fees) if fees > 0 and shortfall else 0
                ),
                "cost_per_piece_cents": (round(total_cost / pieces) if pieces else 0),
                "verdict": verdict,
                "members": sorted(
                    members.values(), key=lambda e: str(e["member_code"])
                ),
            }
        )
    return sorted(
        report,
        key=lambda row: (
            row["recovery_tenths"] is None,
            int(row["recovery_tenths"] or 0),
            str(row["firing_code"]),
        ),
    )
