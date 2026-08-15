"""Tool lending library: shared studio tools, checked out and back.

Banding wheels, bats, ribs, calipers and extruder dies walk away
one bench at a time. This module keeps the lending honest:

- A tool has a kind, a condition and a replacement value. It is
  available, on loan, in maintenance, lost or retired; a damaged
  tool, a tool whose service interval has run out, and a tool in
  maintenance cannot be checked out.
- A loan names the member, the condition the tool left in and a
  due date derived from the tool's loan period. A member with an
  overdue loan, or already holding the lending limit, cannot take
  another tool until the shelf is squared away.
- Returning prices the loan: overdue days at the tool's daily
  fine (capped at replacement value, so a late rib never costs
  more than a new rib), plus a damage charge when the tool comes
  back in worse condition than it left, as a share of replacement
  value by how far it fell. A poor or damaged return goes straight
  to maintenance instead of back on the shelf.
- Losing a tool charges full replacement plus any overdue fine.
  Charges invoice to the member exactly once through the billing
  core; a clean, on-time return charges nothing and invoices
  nothing.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from typing import Any

from . import billing, members
from .errors import (
    ConflictError,
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .store import Store, grouped_rows, lookup_code_or_id, rows_by_id
from .values import now_iso, parse_date, require_choice, require_code, require_text

KINDS = (
    "banding_wheel",
    "bat",
    "rib",
    "calipers",
    "extruder_die",
    "trimming_tool",
    "glaze_tool",
    "kiln_tool",
    "other",
)
CONDITIONS = ("good", "fair", "poor", "damaged")
TOOL_STATUSES = ("available", "on_loan", "maintenance", "lost", "retired")
LOAN_STATUSES = ("out", "returned", "lost")
MAX_LOANS_PER_MEMBER = 5
MAX_RENEWALS = 2
# Share of replacement value charged per condition step lost.
_DAMAGE_TENTHS_PER_STEP = 150  # 15.0% per step down


def damage_charge_cents(
    replacement_cents: int, condition_out: str, condition_in: str
) -> int:
    """Charge for condition lost on a loan, as a share of value."""
    out_rank = CONDITIONS.index(require_choice(condition_out, CONDITIONS, "condition"))
    in_rank = CONDITIONS.index(require_choice(condition_in, CONDITIONS, "condition"))
    steps = max(0, in_rank - out_rank)
    return replacement_cents * _DAMAGE_TENTHS_PER_STEP * steps // 1000


def overdue_fine_cents(
    due_on: date, returned_on: date, daily_fine_cents: int, cap_cents: int
) -> tuple[int, int]:
    """(overdue days, fine) with the fine capped at replacement."""
    days = max(0, (returned_on - due_on).days)
    return days, min(days * daily_fine_cents, cap_cents)


def service_due_on(tool: dict[str, Any]) -> date | None:
    if not tool["last_serviced_on"] or not tool["service_interval_days"]:
        return None
    return parse_date(str(tool["last_serviced_on"])) + timedelta(
        days=int(tool["service_interval_days"])
    )


def _decorate_tool(
    row: dict[str, Any],
    loan_count: int,
    loan: dict[str, Any] | None,
    borrower_code: Any,
) -> dict[str, Any]:
    due = service_due_on(row)
    return {
        **row,
        "loan_count": loan_count,
        "open_loan_code": loan["code"] if loan else None,
        "borrower_code": borrower_code,
        "service_due_on": due.isoformat() if due else None,
    }


def _decorate_tool_rows(
    store: Store, rows: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    loans = grouped_rows(
        store,
        "tool_loans",
        "tool_id",
        [int(row["id"]) for row in rows],
        frozenset({"tool_id"}),
    )
    # The open loan is the latest one still out.
    open_loans = {
        tool_id: next(
            (loan for loan in reversed(tool_loans) if loan["status"] == "out"),
            None,
        )
        for tool_id, tool_loans in loans.items()
    }
    member_rows = rows_by_id(
        store,
        "members",
        [int(loan["member_id"]) for loan in open_loans.values() if loan is not None],
    )
    return [
        _decorate_tool(
            row,
            len(loans[int(row["id"])]),
            open_loans[int(row["id"])],
            (
                member_rows[int(open_loans[int(row["id"])]["member_id"])]["code"]  # type: ignore[index]
                if open_loans[int(row["id"])] is not None
                else None
            ),
        )
        for row in rows
    ]


def get_tool(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "studio_tools", ref)
    if row is None:
        raise NotFoundError(f"tool not found: {ref}")
    return _decorate_tool_rows(store, [row])[0]


def list_tools(
    store: Store, *, status: str = "", kind: str = "", condition: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, TOOL_STATUSES, "tool status"))
    if kind:
        clauses.append("kind = ?")
        params.append(require_choice(kind, KINDS, "tool kind"))
    if condition:
        clauses.append("condition = ?")
        params.append(require_choice(condition, CONDITIONS, "tool condition"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM studio_tools{where} ORDER BY kind, code",  # noqa: S608
        tuple(params),
    )
    return _decorate_tool_rows(store, rows)


def add_tool(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str = "other",
    condition: str = "good",
    replacement_cents: int = 0,
    loan_days: int = 7,
    daily_fine_cents: int = 0,
    acquired_on: str | date | None = None,
    last_serviced_on: str | date | None = None,
    service_interval_days: int = 0,
    notes: str = "",
) -> dict[str, Any]:
    code = require_code(code, "tool code")
    name = require_text(name, "tool name")
    kind = require_choice(kind, KINDS, "tool kind")
    condition = require_choice(condition, CONDITIONS, "tool condition")
    if replacement_cents < 0 or daily_fine_cents < 0:
        raise ValidationError("replacement value and daily fine must not be negative")
    if not 1 <= loan_days <= 90:
        raise ValidationError("loan days must be between 1 and 90")
    if service_interval_days < 0:
        raise ValidationError("service interval must not be negative")
    acquired = parse_date(acquired_on, "acquired date") if acquired_on else date.today()
    serviced = (
        parse_date(last_serviced_on, "last serviced date")
        if last_serviced_on
        else acquired
    )
    if serviced < acquired:
        raise ValidationError("last serviced date is before the acquired date")
    status = "maintenance" if condition == "damaged" else "available"
    try:
        with store.write(actor, "tool.add", "studio_tool", detail={"code": code}):
            cursor = store.conn.execute(
                "INSERT INTO studio_tools (code, name, kind, condition, status,"
                " replacement_cents, loan_days, daily_fine_cents, acquired_on,"
                " last_serviced_on, service_interval_days, notes, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    code,
                    name,
                    kind,
                    condition,
                    status,
                    replacement_cents,
                    loan_days,
                    daily_fine_cents,
                    acquired.isoformat(),
                    serviced.isoformat(),
                    service_interval_days,
                    notes.strip(),
                    now_iso(),
                ),
            )
            tool_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(exc, f"tool code already exists: {code}") from exc
    return get_tool(store, tool_id)


def _decorate_loan_rows(
    store: Store, rows: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    tool_rows = rows_by_id(store, "studio_tools", [int(row["tool_id"]) for row in rows])
    member_rows = rows_by_id(store, "members", [int(row["member_id"]) for row in rows])
    invoices = billing.charge_invoices(
        store, "tool_loan", [int(row["id"]) for row in rows]
    )
    return [
        {
            **row,
            "tool_code": tool_rows[int(row["tool_id"])]["code"],
            "tool_name": tool_rows[int(row["tool_id"])]["name"],
            "member_code": member_rows[int(row["member_id"])]["code"],
            "charge_state": billing.charge_state(invoices[int(row["id"])]),
            "invoice_id": (
                int(invoices[int(row["id"])]["id"])  # type: ignore[index]
                if invoices[int(row["id"])]
                else None
            ),
        }
        for row in rows
    ]


def get_loan(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "tool_loans", ref)
    if row is None:
        raise NotFoundError(f"tool loan not found: {ref}")
    return _decorate_loan_rows(store, [row])[0]


def list_loans(
    store: Store,
    *,
    status: str = "",
    member_ref: str = "",
    tool_ref: str = "",
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, LOAN_STATUSES, "loan status"))
    if member_ref:
        clauses.append("member_id = ?")
        params.append(int(members.get_member(store, member_ref)["id"]))
    if tool_ref:
        clauses.append("tool_id = ?")
        params.append(int(get_tool(store, tool_ref)["id"]))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM tool_loans{where} ORDER BY checked_out_on, id",  # noqa: S608
        tuple(params),
    )
    return _decorate_loan_rows(store, rows)


def checkout_tool(
    store: Store,
    actor: str,
    *,
    code: str,
    tool_ref: str | int,
    member_ref: str | int,
    on: str | date | None = None,
    notes: str = "",
) -> dict[str, Any]:
    code = require_code(code, "loan code")
    when = parse_date(on, "checkout date") if on else date.today()
    try:
        with store.write(actor, "tool.checkout", "tool_loan", detail={"code": code}):
            tool = get_tool(store, tool_ref)
            member = members.require_active(store, member_ref)
            if tool["status"] != "available":
                raise TransitionError(
                    f"tool {tool['code']} is {tool['status']}; it cannot"
                    " be checked out"
                )
            if tool["condition"] in ("poor", "damaged"):
                raise TransitionError(
                    f"tool {tool['code']} is in {tool['condition']}"
                    " condition; service it before lending it"
                )
            due_service = service_due_on(tool)
            if due_service is not None and when > due_service:
                raise TransitionError(
                    f"tool {tool['code']} was due for service on"
                    f" {due_service.isoformat()}; maintenance blocks"
                    " checkout until it is serviced"
                )
            open_loans = list_loans(store, status="out", member_ref=str(member["id"]))
            if len(open_loans) >= MAX_LOANS_PER_MEMBER:
                raise ConflictError(
                    f"member {member['code']} already holds"
                    f" {len(open_loans)} tools; the limit is"
                    f" {MAX_LOANS_PER_MEMBER}"
                )
            overdue = [
                loan for loan in open_loans if parse_date(str(loan["due_on"])) < when
            ]
            if overdue:
                raise ConflictError(
                    f"member {member['code']} has overdue loan"
                    f" {overdue[0]['code']} ({overdue[0]['tool_code']}"
                    f" due {overdue[0]['due_on']}); return it first"
                )
            due = when + timedelta(days=int(tool["loan_days"]))
            cursor = store.conn.execute(
                "INSERT INTO tool_loans (code, tool_id, member_id, status,"
                " checked_out_on, due_on, condition_out, notes, created_at)"
                " VALUES (?, ?, ?, 'out', ?, ?, ?, ?, ?)",
                (
                    code,
                    tool["id"],
                    member["id"],
                    when.isoformat(),
                    due.isoformat(),
                    tool["condition"],
                    notes.strip(),
                    now_iso(),
                ),
            )
            loan_id = int(cursor.lastrowid or 0)
            store.conn.execute(
                "UPDATE studio_tools SET status = 'on_loan' WHERE id = ?",
                (tool["id"],),
            )
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(exc, f"loan code already exists: {code}") from exc
    return get_loan(store, loan_id)


def renew_loan(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    on: str | date | None = None,
) -> dict[str, Any]:
    when = parse_date(on, "renewal date") if on else date.today()
    with store.write(actor, "tool.renew", "tool_loan"):
        loan = get_loan(store, ref)
        if loan["status"] != "out":
            raise TransitionError(f"loan {loan['code']} is {loan['status']}")
        if int(loan["renewals"]) >= MAX_RENEWALS:
            raise TransitionError(
                f"loan {loan['code']} has been renewed {MAX_RENEWALS}"
                " times; bring the tool back so others can use it"
            )
        due = parse_date(str(loan["due_on"]))
        if when > due:
            raise TransitionError(
                f"loan {loan['code']} is already overdue; overdue loans"
                " are returned, not renewed"
            )
        tool = get_tool(store, int(loan["tool_id"]))
        new_due = due + timedelta(days=int(tool["loan_days"]))
        store.conn.execute(
            "UPDATE tool_loans SET due_on = ?, renewals = renewals + 1" " WHERE id = ?",
            (new_due.isoformat(), loan["id"]),
        )
    return get_loan(store, int(loan["id"]))


def _close_loan(
    store: Store,
    loan: dict[str, Any],
    *,
    status: str,
    when: date,
    condition_in: str,
    fine_cents: int,
    overdue_days: int,
    damage_cents: int,
    note: str,
) -> None:
    store.conn.execute(
        "UPDATE tool_loans SET status = ?, returned_on = ?,"
        " condition_in = ?, overdue_days = ?, fine_cents = ?,"
        " damage_cents = ?, charge_cents = ?, notes = ? WHERE id = ?",
        (
            status,
            when.isoformat(),
            condition_in,
            overdue_days,
            fine_cents,
            damage_cents,
            fine_cents + damage_cents,
            note,
            loan["id"],
        ),
    )


def return_tool(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    condition_in: str = "",
    on: str | date | None = None,
    note: str = "",
) -> dict[str, Any]:
    when = parse_date(on, "return date") if on else date.today()
    with store.write(actor, "tool.return", "tool_loan"):
        loan = get_loan(store, ref)
        if loan["status"] != "out":
            raise TransitionError(f"loan {loan['code']} is {loan['status']}")
        if when < parse_date(str(loan["checked_out_on"])):
            raise ValidationError("return date is before the checkout date")
        tool = get_tool(store, int(loan["tool_id"]))
        returned_condition = (
            require_choice(condition_in, CONDITIONS, "returned condition")
            if condition_in
            else str(loan["condition_out"])
        )
        days, fine = overdue_fine_cents(
            parse_date(str(loan["due_on"])),
            when,
            int(tool["daily_fine_cents"]),
            int(tool["replacement_cents"]),
        )
        damage = damage_charge_cents(
            int(tool["replacement_cents"]),
            str(loan["condition_out"]),
            returned_condition,
        )
        if damage and not note.strip():
            raise ValidationError(
                "a tool returned in worse condition needs a note"
                " saying what happened"
            )
        _close_loan(
            store,
            loan,
            status="returned",
            when=when,
            condition_in=returned_condition,
            fine_cents=fine,
            overdue_days=days,
            damage_cents=damage,
            note=note.strip() or str(loan["notes"]),
        )
        next_status = (
            "maintenance" if returned_condition in ("poor", "damaged") else "available"
        )
        store.conn.execute(
            "UPDATE studio_tools SET status = ?, condition = ? WHERE id = ?",
            (next_status, returned_condition, tool["id"]),
        )
    return get_loan(store, int(loan["id"]))


def mark_lost(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    on: str | date | None = None,
    note: str = "",
) -> dict[str, Any]:
    if not note.strip():
        raise ValidationError("marking a tool lost needs a note")
    when = parse_date(on, "lost date") if on else date.today()
    with store.write(actor, "tool.lost", "tool_loan"):
        loan = get_loan(store, ref)
        if loan["status"] != "out":
            raise TransitionError(f"loan {loan['code']} is {loan['status']}")
        if when < parse_date(str(loan["checked_out_on"])):
            raise ValidationError("lost date is before the checkout date")
        tool = get_tool(store, int(loan["tool_id"]))
        days, fine = overdue_fine_cents(
            parse_date(str(loan["due_on"])),
            when,
            int(tool["daily_fine_cents"]),
            int(tool["replacement_cents"]),
        )
        _close_loan(
            store,
            loan,
            status="lost",
            when=when,
            condition_in="damaged",
            fine_cents=fine,
            overdue_days=days,
            damage_cents=int(tool["replacement_cents"]),
            note=note.strip(),
        )
        store.conn.execute(
            "UPDATE studio_tools SET status = 'lost', condition = 'damaged'"
            " WHERE id = ?",
            (tool["id"],),
        )
    return get_loan(store, int(loan["id"]))


def invoice_loan(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    on: str | date | None = None,
) -> dict[str, Any]:
    """Invoice a closed loan's fine and damage exactly once."""
    when = parse_date(on, "invoice date") if on else date.today()
    with store.write(actor, "tool.invoice", "tool_loan"):
        loan = get_loan(store, ref)
        if loan["status"] == "out":
            raise TransitionError(
                f"loan {loan['code']} is still out; charges settle"
                " when the tool comes back (or is lost)"
            )
        if int(loan["charge_cents"]) <= 0:
            raise TransitionError(f"loan {loan['code']} has no charge to invoice")
        if loan["charge_state"] != "not_invoiced":
            raise ConflictError(f"loan {loan['code']} is already invoiced")
        invoice = billing.create_invoice(
            store, actor, member_ref=int(loan["member_id"])
        )
        parts = []
        if int(loan["fine_cents"]):
            parts.append(f"overdue fine {loan['overdue_days']} days")
        if int(loan["damage_cents"]):
            parts.append("replacement" if loan["status"] == "lost" else "damage")
        billing.add_line(
            store,
            actor,
            invoice_id=int(invoice["id"]),
            description=(
                f"Tool loan {loan['code']} ({loan['tool_code']}): " + " + ".join(parts)
            ),
            amount_cents=int(loan["charge_cents"]),
            source_type="tool_loan",
            source_id=int(loan["id"]),
        )
        billing.issue_invoice(store, actor, int(invoice["id"]), issued_on=when)
    return get_loan(store, int(loan["id"]))


def start_maintenance(
    store: Store, actor: str, ref: str | int, *, note: str = ""
) -> dict[str, Any]:
    if not note.strip():
        raise ValidationError("sending a tool to maintenance needs a note")
    with store.write(actor, "tool.maintenance_start", "studio_tool"):
        tool = get_tool(store, ref)
        if tool["status"] not in ("available", "maintenance"):
            raise TransitionError(
                f"tool {tool['code']} is {tool['status']}; only a tool"
                " on the shelf goes to maintenance"
            )
        store.conn.execute(
            "UPDATE studio_tools SET status = 'maintenance', notes = ?" " WHERE id = ?",
            (note.strip(), tool["id"]),
        )
    return get_tool(store, int(tool["id"]))


def complete_maintenance(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    condition: str = "good",
    on: str | date | None = None,
    note: str = "",
) -> dict[str, Any]:
    condition = require_choice(condition, CONDITIONS, "serviced condition")
    if condition in ("poor", "damaged"):
        raise ValidationError(
            "maintenance that leaves a tool poor or damaged is not"
            " complete; retire it instead"
        )
    when = parse_date(on, "serviced date") if on else date.today()
    with store.write(actor, "tool.maintenance_complete", "studio_tool"):
        tool = get_tool(store, ref)
        if tool["status"] != "maintenance":
            raise TransitionError(
                f"tool {tool['code']} is {tool['status']}, not in maintenance"
            )
        store.conn.execute(
            "UPDATE studio_tools SET status = 'available', condition = ?,"
            " last_serviced_on = ?, notes = ? WHERE id = ?",
            (condition, when.isoformat(), note.strip(), tool["id"]),
        )
    return get_tool(store, int(tool["id"]))


def retire_tool(
    store: Store, actor: str, ref: str | int, *, note: str = ""
) -> dict[str, Any]:
    if not note.strip():
        raise ValidationError("retiring a tool needs a note")
    with store.write(actor, "tool.retire", "studio_tool"):
        tool = get_tool(store, ref)
        if tool["status"] not in ("available", "maintenance", "lost"):
            raise TransitionError(
                f"tool {tool['code']} is {tool['status']}; it cannot"
                " be retired from there"
            )
        store.conn.execute(
            "UPDATE studio_tools SET status = 'retired', notes = ? WHERE id = ?",
            (note.strip(), tool["id"]),
        )
    return get_tool(store, int(tool["id"]))


def overdue_loans(
    store: Store, *, on: str | date | None = None
) -> list[dict[str, Any]]:
    when = parse_date(on, "report date") if on else date.today()
    rows = []
    for loan in list_loans(store, status="out"):
        due = parse_date(str(loan["due_on"]))
        if due < when:
            tool = get_tool(store, int(loan["tool_id"]))
            days, fine = overdue_fine_cents(
                due,
                when,
                int(tool["daily_fine_cents"]),
                int(tool["replacement_cents"]),
            )
            rows.append({**loan, "days_overdue": days, "fine_so_far_cents": fine})
    return sorted(rows, key=lambda row: -int(row["days_overdue"]))


def maintenance_due(
    store: Store, *, on: str | date | None = None
) -> list[dict[str, Any]]:
    when = parse_date(on, "report date") if on else date.today()
    rows = []
    for tool in list_tools(store):
        if tool["status"] in ("retired", "lost"):
            continue
        due = service_due_on(tool)
        if tool["status"] == "maintenance" or (due is not None and due < when):
            rows.append(
                {
                    **tool,
                    "days_overdue": (when - due).days if due and due < when else 0,
                }
            )
    return sorted(rows, key=lambda row: -int(row["days_overdue"]))


def tools_summary(store: Store, *, on: str | date | None = None) -> dict[str, Any]:
    tools = list_tools(store)
    loans = list_loans(store)
    by_status: dict[str, int] = {}
    for tool in tools:
        by_status[str(tool["status"])] = by_status.get(str(tool["status"]), 0) + 1
    closed = [loan for loan in loans if loan["status"] != "out"]
    return {
        "tools": len(tools),
        "by_status": by_status,
        "loans": len(loans),
        "out": sum(1 for loan in loans if loan["status"] == "out"),
        "overdue": len(overdue_loans(store, on=on)),
        "maintenance_due": len(maintenance_due(store, on=on)),
        "charges_cents": sum(int(loan["charge_cents"]) for loan in closed),
        "uninvoiced_charges_cents": sum(
            int(loan["charge_cents"])
            for loan in closed
            if loan["charge_state"] == "not_invoiced"
        ),
        "replacement_value_cents": sum(
            int(tool["replacement_cents"])
            for tool in tools
            if tool["status"] != "retired"
        ),
    }
