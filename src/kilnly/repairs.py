"""Ware repair and restoration: kintsugi, epoxy, refire, reglaze.

Broken ware comes back to the studio with a story and an expectation,
and the first job is honesty about what each method can do:

- Kintsugi and epoxy mend chips, cracks and clean breaks, but the
  resin seam is not food-safe however pretty the gold line is; food
  ware repaired that way is only approved with the customer's
  recorded waiver, and the piece stops being food ware.
- Epoxy will not hold a severe shatter; a dozen shards is a mosaic,
  not a repair.
- Refiring heals glaze faults — crawling, pinholing, underfiring —
  and nothing structural. A chip does not grow back in the kiln,
  and refiring unknown clay is how a repair becomes a kiln accident,
  so the clay's top cone must be declared.
- Reglazing suits glaze faults and crazing, again only with a known
  clay cone, and it preserves food-safety when the new glaze does.

Money follows the commission pattern: a quote by method and
severity, half as a deposit invoiced exactly once on approval
(walk-ins settle at the counter), work starting only once the
deposit is actually paid, billable materials added to the final
charge, and the balance invoiced once at ready. The bench lifecycle
runs assessed -> quoted -> approved -> in_repair -> curing (resin
and lacquer cure on their own schedule, not the customer's) ->
quality_check, where a fail loops back to the bench as rework and
three fails demand a manager's note before another attempt.
Collection starts a warranty; a claim inside it reopens the job as
free warranty work, and ready ware left ninety days is abandoned.
A repaired studio piece returns to finished — minus its food-ware
flag when the method took that away.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from typing import Any

from . import billing, members, pieces
from .errors import (
    CompatibilityError,
    ConflictError,
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .store import Store, grouped_rows, lookup_code_or_id, rows_by_id
from .values import (
    cone_rank,
    now_iso,
    optional_email,
    parse_date,
    require_choice,
    require_code,
    require_text,
)

DAMAGE_TYPES = (
    "chip",
    "crack",
    "break",
    "shatter",
    "glaze_crawl",
    "pinholing",
    "crazing",
    "underfired",
)
GLAZE_DAMAGE = ("glaze_crawl", "pinholing", "crazing", "underfired")
STRUCTURAL_DAMAGE = ("chip", "crack", "break", "shatter")
SEVERITIES = ("minor", "moderate", "severe")
METHODS = ("kintsugi", "epoxy", "refire", "reglaze")
STATUSES = (
    "assessed",
    "quoted",
    "approved",
    "in_repair",
    "curing",
    "quality_check",
    "ready",
    "collected",
    "declined",
    "abandoned",
)
OPEN_STATUSES = (
    "assessed",
    "quoted",
    "approved",
    "in_repair",
    "curing",
    "quality_check",
    "ready",
)
# Quote base by method; severity scales it (tenths).
METHOD_BASE_CENTS = {
    "kintsugi": 9000,
    "epoxy": 3500,
    "refire": 2500,
    "reglaze": 4500,
}
SEVERITY_TENTHS = {"minor": 10, "moderate": 16, "severe": 25}
CURE_DAYS = {"kintsugi": 7, "epoxy": 2, "refire": 1, "reglaze": 1}
BENCH_DAYS = {"kintsugi": 5, "epoxy": 2, "refire": 3, "reglaze": 4}
WARRANTY_DAYS = 180
ABANDON_DAYS = 90
MAX_REWORK_WITHOUT_NOTE = 3
FOOD_SAFE_METHODS = ("refire", "reglaze")


def quote_for(method: str, severity: str) -> dict[str, Any]:
    method = require_choice(method, METHODS, "repair method")
    severity = require_choice(severity, SEVERITIES, "severity")
    quote = METHOD_BASE_CENTS[method] * SEVERITY_TENTHS[severity] // 10
    return {
        "method": method,
        "severity": severity,
        "quote_cents": quote,
        "deposit_cents": -(-quote // 2),
        "cure_days": CURE_DAYS[method],
        "bench_days": BENCH_DAYS[method],
        "food_safe_after": method in FOOD_SAFE_METHODS,
    }


def method_verdict(job: dict[str, Any], method: str) -> dict[str, Any]:
    """Whether a method can honestly repair this damage, and why not."""
    method = require_choice(method, METHODS, "repair method")
    damage = str(job["damage_type"])
    severity = str(job["severity"])
    reasons: list[str] = []
    if method in ("kintsugi", "epoxy"):
        if damage in GLAZE_DAMAGE:
            reasons.append(
                f"{method} mends structure; {damage} is a glaze fault"
                " that refiring or reglazing addresses"
            )
        if method == "epoxy" and (damage == "shatter" or severity == "severe"):
            reasons.append(
                "epoxy will not hold a severe shatter; the seam would"
                " fail under its own weight"
            )
        if method == "kintsugi" and damage == "shatter" and severity == "severe":
            reasons.append(
                "a severe shatter has too many shards for kintsugi;"
                " offer a mosaic or a remake instead"
            )
    if method in ("refire", "reglaze"):
        if damage in STRUCTURAL_DAMAGE:
            reasons.append(
                f"{method} heals glaze, not structure; a {damage} does"
                " not grow back in the kiln"
            )
        if method == "refire" and damage == "crazing":
            reasons.append(
                "refiring alone does not fix crazing; the glaze fit is"
                " wrong and needs reglazing"
            )
        if job["clay_cone_max_rank"] is None:
            reasons.append(
                f"{method} needs the clay's top cone declared; firing"
                " unknown clay is a kiln accident waiting to happen"
            )
    return {
        "method": method,
        "compatible": not reasons,
        "reasons": reasons,
        "food_safe_after": method in FOOD_SAFE_METHODS,
        "needs_food_waiver": bool(job["food_ware"]) and method not in FOOD_SAFE_METHODS,
    }


def _event(
    store: Store,
    job_id: int,
    kind: str,
    from_status: str,
    to_status: str,
    note: str,
    on: date,
    amount_cents: int = 0,
) -> None:
    store.conn.execute(
        "INSERT INTO repair_events (job_id, kind, from_status, to_status,"
        " note, amount_cents, on_date, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            job_id,
            kind,
            from_status,
            to_status,
            note,
            amount_cents,
            on.isoformat(),
            now_iso(),
        ),
    )


def add_job(
    store: Store,
    actor: str,
    *,
    code: str,
    member_ref: str | int = "",
    customer_name: str = "",
    contact: str = "",
    piece_ref: str | int = "",
    description: str,
    damage_type: str,
    severity: str = "minor",
    food_ware: bool = False,
    clay_cone_max: str = "",
    assessed_on: str | date | None = None,
    notes: str = "",
) -> dict[str, Any]:
    """Intake assessment of broken or flawed ware."""
    code = require_code(code, "repair code")
    description = require_text(description, "ware description")
    damage_type = require_choice(damage_type, DAMAGE_TYPES, "damage type")
    severity = require_choice(severity, SEVERITIES, "severity")
    if bool(member_ref) == bool(customer_name.strip()):
        raise ValidationError(
            "name exactly one customer: a member (--member) or a"
            " walk-in (--customer)"
        )
    if contact and "@" in contact:
        optional_email(contact)
    clay_rank = cone_rank(clay_cone_max) if clay_cone_max else None
    assessed = parse_date(assessed_on, "assessed date") if assessed_on else date.today()
    try:
        with store.write(actor, "repair.add", "repair", detail={"code": code}):
            member_id = None
            if member_ref:
                member_id = int(members.require_active(store, member_ref)["id"])
            piece_id = None
            if piece_ref:
                piece = pieces.get_piece(store, piece_ref)
                if piece["status"] not in (
                    "finished",
                    "sold",
                    "broken",
                    "glaze_fired",
                ):
                    raise TransitionError(
                        f"piece {piece['code']} is {piece['status']}; repair"
                        " takes fired ware, not work in progress"
                    )
                live = store.one(
                    "SELECT code FROM repair_jobs WHERE piece_id = ?"
                    " AND status IN ('assessed', 'quoted', 'approved',"
                    " 'in_repair', 'curing', 'quality_check', 'ready')",
                    (piece["id"],),
                )
                if live is not None:
                    raise ConflictError(
                        f"piece {piece['code']} is already in repair"
                        f" job {live['code']}"
                    )
                piece_id = int(piece["id"])
                if clay_rank is None:
                    clay = store.one(
                        "SELECT cone_max, cone_max_rank FROM clays WHERE id = ?",
                        (piece["clay_id"],),
                    )
                    if clay is not None:
                        clay_cone_max = str(clay["cone_max"])
                        clay_rank = int(clay["cone_max_rank"])
                food_ware = food_ware or bool(piece["food_ware"])
            cursor = store.conn.execute(
                "INSERT INTO repair_jobs (code, member_id, customer_name,"
                " contact, piece_id, description, damage_type, severity,"
                " food_ware, clay_cone_max, clay_cone_max_rank, status,"
                " assessed_on, notes, created_at) VALUES (?, ?, ?, ?, ?, ?,"
                " ?, ?, ?, ?, ?, 'assessed', ?, ?, ?)",
                (
                    code,
                    member_id,
                    customer_name.strip(),
                    contact.strip(),
                    piece_id,
                    description,
                    damage_type,
                    severity,
                    int(food_ware),
                    clay_cone_max or None,
                    clay_rank,
                    assessed.isoformat(),
                    notes.strip(),
                    now_iso(),
                ),
            )
            job_id = int(cursor.lastrowid or 0)
            _event(
                store,
                job_id,
                "assessed",
                "",
                "assessed",
                f"{damage_type} ({severity})",
                assessed,
            )
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"repair code already exists: {code}"
        ) from exc
    return get_job(store, job_id, on=assessed)


def _decorate_job(
    row: dict[str, Any],
    member_code: Any,
    piece_code: Any,
    materials: list[dict[str, Any]],
    events: list[dict[str, Any]],
    deposit_invoice: dict[str, Any] | None,
    balance_invoice: dict[str, Any] | None,
    when: date,
) -> dict[str, Any]:
    billable = sum(int(m["cost_cents"]) for m in materials if m["billable"])
    final = int(row["quote_cents"]) + billable if row["quote_cents"] else 0
    if row["in_warranty"]:
        final = 0
    invoiced_paid = billing.charge_paid_cents(
        deposit_invoice
    ) + billing.charge_paid_cents(balance_invoice)
    settled = int(row["counter_paid_cents"]) + invoiced_paid
    overdue_days = 0
    if row["promised_on"] and row["status"] in OPEN_STATUSES:
        overdue_days = max((when - parse_date(str(row["promised_on"]))).days, 0)
    warranty_days_left = None
    if row["warranty_until_on"]:
        warranty_days_left = (parse_date(str(row["warranty_until_on"])) - when).days
    verdicts = (
        {method: method_verdict(row, method) for method in METHODS}
        if row["status"] in ("assessed", "quoted")
        else {}
    )
    return {
        **row,
        "member_code": member_code,
        "customer": member_code or row["customer_name"],
        "piece_code": piece_code,
        "materials": materials,
        "materials_cost_cents": sum(int(m["cost_cents"]) for m in materials),
        "billable_materials_cents": billable,
        "events": events,
        "final_cents": final,
        "balance_cents": max(final - settled, 0),
        "settled_cents": settled,
        "deposit_invoice_id": (int(deposit_invoice["id"]) if deposit_invoice else None),
        "deposit_state": billing.charge_state(deposit_invoice),
        "balance_invoice_id": (int(balance_invoice["id"]) if balance_invoice else None),
        "balance_state": billing.charge_state(balance_invoice),
        "overdue_days": overdue_days,
        "warranty_days_left": warranty_days_left,
        "method_verdicts": verdicts,
    }


def _decorate_rows(
    store: Store, rows: list[dict[str, Any]], when: date
) -> list[dict[str, Any]]:
    ids = [int(row["id"]) for row in rows]
    member_rows = rows_by_id(
        store,
        "members",
        [int(row["member_id"]) for row in rows if row["member_id"] is not None],
    )
    piece_rows = rows_by_id(
        store,
        "pieces",
        [int(row["piece_id"]) for row in rows if row["piece_id"] is not None],
    )
    materials = grouped_rows(
        store, "repair_materials", "job_id", ids, frozenset({"job_id"})
    )
    events = grouped_rows(store, "repair_events", "job_id", ids, frozenset({"job_id"}))
    deposit_invoices = billing.charge_invoices(store, "repair_deposit", ids)
    balance_invoices = billing.charge_invoices(store, "repair_balance", ids)
    return [
        _decorate_job(
            row,
            (
                member_rows[int(row["member_id"])]["code"]
                if row["member_id"] is not None
                else None
            ),
            (
                piece_rows[int(row["piece_id"])]["code"]
                if row["piece_id"] is not None
                else None
            ),
            materials[int(row["id"])],
            events[int(row["id"])],
            deposit_invoices[int(row["id"])],
            balance_invoices[int(row["id"])],
            when,
        )
        for row in rows
    ]


def get_job(
    store: Store, ref: str | int, *, on: str | date | None = None
) -> dict[str, Any]:
    row = lookup_code_or_id(store, "repair_jobs", ref)
    if row is None:
        raise NotFoundError(f"repair job not found: {ref}")
    when = parse_date(on, "report date") if on else date.today()
    return _decorate_rows(store, [row], when)[0]


def list_jobs(
    store: Store,
    *,
    status: str = "",
    method: str = "",
    on: str | date | None = None,
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, STATUSES, "repair status"))
    if method:
        clauses.append("method = ?")
        params.append(require_choice(method, METHODS, "repair method"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM repair_jobs{where}"  # noqa: S608
        " ORDER BY COALESCE(promised_on, assessed_on), id",
        tuple(params),
    )
    when = parse_date(on, "report date") if on else date.today()
    return _decorate_rows(store, rows, when)


def quote_job(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    method: str,
    on: str | date | None = None,
) -> dict[str, Any]:
    """Choose a compatible method and price it; sets the promise date."""
    when = parse_date(on, "quote date") if on else date.today()
    with store.write(actor, "repair.quoted", "repair"):
        job = get_job(store, ref, on=when)
        if job["status"] not in ("assessed", "quoted"):
            raise TransitionError(f"a {job['status']} job cannot be (re)quoted")
        verdict = method_verdict(job, method)
        if not verdict["compatible"]:
            raise CompatibilityError(
                f"{method} cannot repair this ware: " + "; ".join(verdict["reasons"])
            )
        priced = quote_for(method, str(job["severity"]))
        promised = when + timedelta(days=priced["bench_days"] + priced["cure_days"] + 2)
        store.conn.execute(
            "UPDATE repair_jobs SET status = 'quoted', method = ?,"
            " food_safe_after = ?, quote_cents = ?, deposit_cents = ?,"
            " promised_on = ? WHERE id = ?",
            (
                method,
                int(priced["food_safe_after"]),
                priced["quote_cents"],
                priced["deposit_cents"],
                promised.isoformat(),
                job["id"],
            ),
        )
        _event(
            store,
            int(job["id"]),
            "quoted",
            str(job["status"]),
            "quoted",
            f"{method} promised {promised.isoformat()}",
            when,
            priced["quote_cents"],
        )
    result = get_job(store, int(job["id"]), on=when)
    result["quote_breakdown"] = priced
    return result


def approve_job(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    food_waiver: bool = False,
    on: str | date | None = None,
) -> dict[str, Any]:
    """Customer accepts the quote; the deposit is invoiced once."""
    when = parse_date(on, "approval date") if on else date.today()
    with store.write(actor, "repair.approved", "repair"):
        job = get_job(store, ref, on=when)
        if job["status"] != "quoted":
            raise TransitionError(f"only a quoted job is approved, not {job['status']}")
        if job["food_ware"] and not job["food_safe_after"] and not food_waiver:
            raise CompatibilityError(
                f"{job['method']} leaves a resin seam that is not"
                " food-safe; approving food ware needs the customer's"
                " recorded waiver (--food-waiver)"
            )
        store.conn.execute(
            "UPDATE repair_jobs SET status = 'approved', food_waiver = ?"
            " WHERE id = ?",
            (int(food_waiver or bool(job["food_waiver"])), job["id"]),
        )
        _event(store, int(job["id"]), "approved", "quoted", "approved", "", when)
        if job["member_id"] is not None and not job["in_warranty"]:
            invoice = billing.create_invoice(
                store, actor, member_ref=int(job["member_id"])
            )
            billing.add_line(
                store,
                actor,
                invoice_id=int(invoice["id"]),
                description=(
                    f"Repair {job['code']} deposit ({job['method']})"
                    f" for {job['description']}"
                ),
                amount_cents=int(job["deposit_cents"]),
                source_type="repair_deposit",
                source_id=int(job["id"]),
            )
    return get_job(store, int(job["id"]), on=when)


def decline_job(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    note: str = "",
    on: str | date | None = None,
) -> dict[str, Any]:
    if not note.strip():
        raise ValidationError("declining a repair needs a note saying why")
    when = parse_date(on, "decline date") if on else date.today()
    with store.write(actor, "repair.declined", "repair"):
        job = get_job(store, ref, on=when)
        if job["status"] not in ("assessed", "quoted"):
            raise TransitionError(
                f"a {job['status']} job cannot be declined; the quote"
                " was already accepted"
            )
        store.conn.execute(
            "UPDATE repair_jobs SET status = 'declined' WHERE id = ?",
            (job["id"],),
        )
        _event(
            store,
            int(job["id"]),
            "declined",
            str(job["status"]),
            "declined",
            note.strip(),
            when,
        )
    return get_job(store, int(job["id"]), on=when)


def record_payment(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    amount_cents: int,
    on: str | date | None = None,
) -> dict[str, Any]:
    """Counter settlement (walk-in deposits and balances)."""
    if amount_cents <= 0:
        raise ValidationError("payment amount must be positive")
    when = parse_date(on, "payment date") if on else date.today()
    with store.write(actor, "repair.payment", "repair"):
        job = get_job(store, ref, on=when)
        if job["status"] in ("declined", "abandoned", "collected"):
            raise TransitionError(f"cannot take payment on a {job['status']} job")
        if amount_cents > int(job["balance_cents"]):
            raise ConflictError(
                f"payment exceeds the balance ({job['balance_cents']} cents)"
            )
        store.conn.execute(
            "UPDATE repair_jobs SET counter_paid_cents ="
            " counter_paid_cents + ? WHERE id = ?",
            (amount_cents, job["id"]),
        )
        _event(
            store,
            int(job["id"]),
            "payment",
            str(job["status"]),
            str(job["status"]),
            "counter payment",
            when,
            amount_cents,
        )
    return get_job(store, int(job["id"]), on=when)


def _deposit_settled(job: dict[str, Any]) -> bool:
    if job["in_warranty"]:
        return True
    return int(job["settled_cents"]) >= int(job["deposit_cents"])


def start_repair(
    store: Store, actor: str, ref: str | int, *, on: str | date | None = None
) -> dict[str, Any]:
    """Bench work starts only once the deposit is actually paid."""
    when = parse_date(on, "start date") if on else date.today()
    with store.write(actor, "repair.started", "repair"):
        job = get_job(store, ref, on=when)
        if job["status"] != "approved":
            raise TransitionError(f"only an approved job starts, not {job['status']}")
        if not _deposit_settled(job):
            raise ConflictError(
                f"deposit of {job['deposit_cents']} cents is not settled"
                f" ({job['settled_cents']} paid); a promise is not a deposit"
            )
        store.conn.execute(
            "UPDATE repair_jobs SET status = 'in_repair' WHERE id = ?",
            (job["id"],),
        )
        _event(store, int(job["id"]), "started", "approved", "in_repair", "", when)
    return get_job(store, int(job["id"]), on=when)


def add_material(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    material: str,
    grams: int = 0,
    cost_cents: int = 0,
    billable: bool = False,
    on: str | date | None = None,
) -> dict[str, Any]:
    material = require_text(material, "material")
    if grams < 0 or cost_cents < 0:
        raise ValidationError("material grams and cost must not be negative")
    when = parse_date(on, "material date") if on else date.today()
    with store.write(actor, "repair.material", "repair"):
        job = get_job(store, ref, on=when)
        if job["status"] not in ("in_repair", "curing", "quality_check"):
            raise TransitionError(
                f"materials are used on the bench, not a {job['status']} job"
            )
        if billable and job["in_warranty"]:
            raise ValidationError("warranty work is free; materials cannot be billed")
        store.conn.execute(
            "INSERT INTO repair_materials (job_id, material, grams,"
            " cost_cents, billable, used_on, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                job["id"],
                material,
                grams,
                cost_cents,
                int(billable),
                when.isoformat(),
                now_iso(),
            ),
        )
        _event(
            store,
            int(job["id"]),
            "material",
            str(job["status"]),
            str(job["status"]),
            f"{material} {grams}g" + (" (billable)" if billable else ""),
            when,
            cost_cents,
        )
    return get_job(store, int(job["id"]), on=when)


def begin_curing(
    store: Store, actor: str, ref: str | int, *, on: str | date | None = None
) -> dict[str, Any]:
    when = parse_date(on, "curing date") if on else date.today()
    with store.write(actor, "repair.curing", "repair"):
        job = get_job(store, ref, on=when)
        if job["status"] != "in_repair":
            raise TransitionError(f"only bench work cures, not a {job['status']} job")
        cure_until = when + timedelta(days=CURE_DAYS[str(job["method"])])
        store.conn.execute(
            "UPDATE repair_jobs SET status = 'curing', cure_until_on = ?"
            " WHERE id = ?",
            (cure_until.isoformat(), job["id"]),
        )
        _event(
            store,
            int(job["id"]),
            "curing",
            "in_repair",
            "curing",
            f"cures until {cure_until.isoformat()}",
            when,
        )
    return get_job(store, int(job["id"]), on=when)


def quality_check(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    passed: bool,
    note: str = "",
    on: str | date | None = None,
) -> dict[str, Any]:
    """Inspect cured work; a fail loops back to the bench as rework."""
    when = parse_date(on, "quality-check date") if on else date.today()
    with store.write(actor, "repair.quality_check", "repair"):
        job = get_job(store, ref, on=when)
        if job["status"] not in ("curing", "quality_check"):
            raise TransitionError(f"quality check follows curing, not {job['status']}")
        if job["cure_until_on"] and when < parse_date(str(job["cure_until_on"])):
            raise TransitionError(
                f"repair cures until {job['cure_until_on']}; handling it"
                " early ruins the seam"
            )
        if not passed and not note.strip():
            raise ValidationError("a failed quality check needs a note")
        if passed:
            store.conn.execute(
                "UPDATE repair_jobs SET status = 'ready', ready_on = ?" " WHERE id = ?",
                (when.isoformat(), job["id"]),
            )
            _event(
                store,
                int(job["id"]),
                "qc_pass",
                str(job["status"]),
                "ready",
                note.strip(),
                when,
            )
            if (
                job["member_id"] is not None
                and not job["in_warranty"]
                and job["balance_invoice_id"] is None
            ):
                current = get_job(store, int(job["id"]), on=when)
                balance = int(current["final_cents"]) - int(job["deposit_cents"])
                if balance > 0:
                    invoice = billing.create_invoice(
                        store, actor, member_ref=int(job["member_id"])
                    )
                    billing.add_line(
                        store,
                        actor,
                        invoice_id=int(invoice["id"]),
                        description=(
                            f"Repair {job['code']} balance ({job['method']})"
                            f" for {job['description']}"
                        ),
                        amount_cents=balance,
                        source_type="repair_balance",
                        source_id=int(job["id"]),
                    )
        else:
            rework = int(job["rework_count"]) + 1
            if rework > MAX_REWORK_WITHOUT_NOTE and "manager" not in note.lower():
                raise TransitionError(
                    f"this is rework #{rework}; a manager's note is"
                    " required before another attempt (include 'manager')"
                )
            store.conn.execute(
                "UPDATE repair_jobs SET status = 'in_repair',"
                " rework_count = ? WHERE id = ?",
                (rework, job["id"]),
            )
            _event(
                store,
                int(job["id"]),
                "qc_fail",
                str(job["status"]),
                "in_repair",
                note.strip(),
                when,
            )
    return get_job(store, int(job["id"]), on=when)


def collect_job(
    store: Store, actor: str, ref: str | int, *, on: str | date | None = None
) -> dict[str, Any]:
    """Hand repaired ware back once settled; the warranty starts."""
    when = parse_date(on, "collection date") if on else date.today()
    with store.write(actor, "repair.collected", "repair"):
        job = get_job(store, ref, on=when)
        if job["status"] != "ready":
            raise TransitionError(
                f"only ready repairs are collected, not {job['status']}"
            )
        if int(job["balance_cents"]) > 0:
            raise ConflictError(
                f"repair {job['code']} still owes {job['balance_cents']}"
                " cents; ware does not leave owing money"
            )
        warranty_until = when + timedelta(days=WARRANTY_DAYS)
        store.conn.execute(
            "UPDATE repair_jobs SET status = 'collected', collected_on = ?,"
            " warranty_until_on = ?, in_warranty = 0 WHERE id = ?",
            (when.isoformat(), warranty_until.isoformat(), job["id"]),
        )
        _event(
            store,
            int(job["id"]),
            "collected",
            "ready",
            "collected",
            f"warranty until {warranty_until.isoformat()}",
            when,
        )
        if job["piece_id"] is not None:
            piece = pieces.get_piece(store, int(job["piece_id"]))
            if piece["status"] in ("broken", "sold", "glaze_fired"):
                store.conn.execute(
                    "UPDATE pieces SET status = 'finished', sold_on = NULL,"
                    " sold_price_cents = NULL, buyer = '', food_ware = ?"
                    " WHERE id = ?",
                    (
                        int(bool(piece["food_ware"]) and bool(job["food_safe_after"])),
                        piece["id"],
                    ),
                )
                pieces._record_event(  # noqa: SLF001 - same package
                    store,
                    int(piece["id"]),
                    str(piece["status"]),
                    "finished",
                    when,
                    f"repair {job['code']} ({job['method']}) collected",
                )
            elif not job["food_safe_after"] and piece["food_ware"]:
                store.conn.execute(
                    "UPDATE pieces SET food_ware = 0 WHERE id = ?",
                    (piece["id"],),
                )
    return get_job(store, int(job["id"]), on=when)


def abandon_job(
    store: Store, actor: str, ref: str | int, *, on: str | date | None = None
) -> dict[str, Any]:
    """Ready ware uncollected for ninety days is abandoned."""
    when = parse_date(on, "abandon date") if on else date.today()
    with store.write(actor, "repair.abandoned", "repair"):
        job = get_job(store, ref, on=when)
        if job["status"] != "ready":
            raise TransitionError(
                f"only ready ware is abandoned, not a {job['status']} job"
            )
        ready_on = parse_date(str(job["ready_on"]))
        if (when - ready_on).days < ABANDON_DAYS:
            raise TransitionError(
                f"ware has waited {(when - ready_on).days} days; abandonment"
                f" is at {ABANDON_DAYS}"
            )
        store.conn.execute(
            "UPDATE repair_jobs SET status = 'abandoned' WHERE id = ?",
            (job["id"],),
        )
        _event(
            store,
            int(job["id"]),
            "abandoned",
            "ready",
            "abandoned",
            f"uncollected since {job['ready_on']}",
            when,
        )
    return get_job(store, int(job["id"]), on=when)


def warranty_claim(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    note: str,
    on: str | date | None = None,
) -> dict[str, Any]:
    """Reopen a collected repair inside its warranty, free of charge."""
    note = require_text(note, "warranty claim note")
    when = parse_date(on, "claim date") if on else date.today()
    with store.write(actor, "repair.warranty_claim", "repair"):
        job = get_job(store, ref, on=when)
        if job["status"] != "collected":
            raise TransitionError(
                f"warranty claims follow collection, not {job['status']}"
            )
        if not job["warranty_until_on"] or when > parse_date(
            str(job["warranty_until_on"])
        ):
            raise TransitionError(
                f"warranty expired {job['warranty_until_on']}; this is a"
                " new repair, quoted as one"
            )
        store.conn.execute(
            "UPDATE repair_jobs SET status = 'in_repair', in_warranty = 1,"
            " warranty_claims = warranty_claims + 1, ready_on = NULL,"
            " collected_on = NULL WHERE id = ?",
            (job["id"],),
        )
        _event(
            store,
            int(job["id"]),
            "warranty_claim",
            "collected",
            "in_repair",
            note,
            when,
        )
    return get_job(store, int(job["id"]), on=when)


def queue_report(store: Store, *, on: str | date | None = None) -> list[dict[str, Any]]:
    """Workshop queue: open jobs by promise date, overdue first."""
    when = parse_date(on, "report date") if on else date.today()
    jobs = [j for j in list_jobs(store, on=when) if j["status"] in OPEN_STATUSES]
    jobs.sort(
        key=lambda j: (
            -int(j["overdue_days"]),
            str(j["promised_on"] or "9999-12-31"),
            int(j["id"]),
        )
    )
    return [
        {
            "code": job["code"],
            "customer": job["customer"],
            "description": job["description"],
            "damage_type": job["damage_type"],
            "severity": job["severity"],
            "method": job["method"],
            "status": job["status"],
            "promised_on": job["promised_on"],
            "overdue_days": job["overdue_days"],
            "rework_count": job["rework_count"],
            "balance_cents": job["balance_cents"],
        }
        for job in jobs
    ]


def overdue_report(
    store: Store, *, on: str | date | None = None
) -> list[dict[str, Any]]:
    return [row for row in queue_report(store, on=on) if int(row["overdue_days"]) > 0]


def warranty_report(
    store: Store, *, on: str | date | None = None
) -> list[dict[str, Any]]:
    when = parse_date(on, "report date") if on else date.today()
    report = []
    for current in list_jobs(store, on=when):
        if current["warranty_claims"] or (
            current["status"] == "collected"
            and current["warranty_days_left"] is not None
            and int(current["warranty_days_left"]) >= 0
        ):
            report.append(
                {
                    "code": current["code"],
                    "customer": current["customer"],
                    "method": current["method"],
                    "status": current["status"],
                    "warranty_until_on": current["warranty_until_on"],
                    "warranty_days_left": current["warranty_days_left"],
                    "warranty_claims": current["warranty_claims"],
                    "in_warranty": bool(current["in_warranty"]),
                }
            )
    return report


def repair_summary(store: Store, *, on: str | date | None = None) -> dict[str, Any]:
    when = parse_date(on, "report date") if on else date.today()
    jobs = list_jobs(store, on=when)
    by_status: dict[str, int] = {}
    by_method: dict[str, dict[str, int]] = {}
    for job in jobs:
        by_status[str(job["status"])] = by_status.get(str(job["status"]), 0) + 1
        if job["method"]:
            bucket = by_method.setdefault(
                str(job["method"]), {"jobs": 0, "quote_cents": 0}
            )
            bucket["jobs"] += 1
            if job["status"] not in ("declined",):
                bucket["quote_cents"] += int(job["quote_cents"])
    collected = [j for j in jobs if j["status"] == "collected"]
    return {
        "jobs": len(jobs),
        "by_status": by_status,
        "by_method": by_method,
        "open_jobs": sum(1 for j in jobs if j["status"] in OPEN_STATUSES),
        "overdue": len(overdue_report(store, on=when)),
        "collected": len(collected),
        "revenue_cents": sum(int(j["settled_cents"]) for j in collected),
        "outstanding_cents": sum(
            int(j["balance_cents"]) for j in jobs if j["status"] in OPEN_STATUSES
        ),
        "rework_total": sum(int(j["rework_count"]) for j in jobs),
        "jobs_reworked": sum(1 for j in jobs if int(j["rework_count"]) > 0),
        "warranty_claims": sum(int(j["warranty_claims"]) for j in jobs),
        "materials_cost_cents": sum(int(j["materials_cost_cents"]) for j in jobs),
    }
