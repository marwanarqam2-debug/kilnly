"""External firing service: outside potters' ware through our kilns.

Studios sell kiln space to potters who have no kiln of their own, and
that ware is the riskiest in the building: the studio did not make
it, does not know the clay, and cannot see inside the walls. So
intake is an assessment, not a receipt. The customer declares the
clay's cone range, the glaze and whether the ware is bone dry; the
job is priced by shelf footprint, firing type and cone, and then:

- Ware whose clay cone is unknown, that arrives wet or leather-hard
  for bisque, or whose glaze food-safety is undeclared on food ware
  is *held* — fixable by drying or by answering the question.
- Ware that is known to be incompatible (a glaze firing outside the
  clay's maturing range, a bisque hotter than the clay matures, a
  declared non-food-safe glaze on food ware) is *refused* outright,
  because firing it would ruin the ware or the kiln furniture and
  the customer would blame the studio either way.

Accepted jobs queue (rush first, then arrival), are packed onto a
real kiln load — same schedule kind, same target cone, shelf space
shared with members' pieces — or fired standalone in a named kiln.
After firing the customer has a pickup window; past it, storage
accrues per day per shelf footprint, because the ready shelf is not
free warehousing. Damage found after a firing is recorded against
the job and, when the studio accepts fault, compensated against the
price. Members are invoiced exactly once through the billing core;
walk-ins settle at the counter, and nothing is collected until the
firing fee plus accrued storage minus compensation is settled.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from typing import Any

from . import billing, firings, kilns, loads, members
from .errors import (
    CompatibilityError,
    ConflictError,
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .store import Store, grouped_rows, lookup_code_or_id, rows_by_id, update_row
from .values import (
    cone_rank,
    now_iso,
    optional_email,
    parse_date,
    require_choice,
    require_code,
    require_range,
)

FIRING_TYPES = ("bisque", "glaze", "luster")
DRYNESS = ("bone_dry", "leather_hard", "wet")
STATUSES = (
    "received",
    "held",
    "queued",
    "loaded",
    "fired",
    "ready",
    "collected",
    "refused",
)
OPEN_STATUSES = ("received", "held", "queued", "loaded", "fired", "ready")
# Columns a transition may touch; enforced by store.update_row.
_TRANSITION_COLUMNS = frozenset(
    {
        "status",
        "queued_on",
        "hold_reason",
        "ready_on",
        "pickup_deadline_on",
        "dryness",
        "glaze_food_safe",
        "thickness_mm",
        "max_diameter_mm",
        "max_height_mm",
        "clay_cone_min",
        "clay_cone_max",
        "clay_cone_min_rank",
        "clay_cone_max_rank",
    }
)
DAMAGE_KINDS = firings.FAULT_KINDS
PICKUP_WINDOW_DAYS = 14
# Price: a handling base per job, a per-piece rate, and shelf space
# by footprint; hotter cones and rush work cost more, as they should.
BASE_CENTS = {"bisque": 500, "glaze": 750, "luster": 650}
PER_PIECE_CENTS = {"bisque": 150, "glaze": 225, "luster": 200}
SPACE_CENTS_PER_1000_MM2 = {"bisque": 6, "glaze": 9, "luster": 8}
HEAVY_GRAMS = 10_000
HEAVY_CENTS_PER_KG = 40
STORAGE_CENTS_PER_DAY_PER_1000_MM2 = 1
STORAGE_MIN_CENTS_PER_DAY = 50


def price_job(
    *,
    firing_type: str,
    target_cone: str,
    piece_count: int,
    footprint_mm2: int,
    total_weight_grams: int,
    rush: bool = False,
) -> dict[str, Any]:
    """Deterministic shelf-space pricing with a visible breakdown."""
    firing_type = require_choice(firing_type, FIRING_TYPES, "firing type")
    rank = cone_rank(target_cone)
    base = BASE_CENTS[firing_type]
    pieces = PER_PIECE_CENTS[firing_type] * piece_count
    space = -(-footprint_mm2 // 1000) * SPACE_CENTS_PER_1000_MM2[firing_type]
    # Cones above 6 wear elements and furniture faster: +5% of the
    # space charge per cone, so cone 10 work pays for its heat.
    cone_surcharge = space * max(rank - cone_rank("6"), 0) * 5 // 100
    heavy = 0
    if total_weight_grams > HEAVY_GRAMS:
        heavy = -(-(total_weight_grams - HEAVY_GRAMS) // 1000) * HEAVY_CENTS_PER_KG
    subtotal = base + pieces + space + cone_surcharge + heavy
    rush_cents = subtotal // 2 if rush else 0
    return {
        "base_cents": base,
        "pieces_cents": pieces,
        "space_cents": space,
        "cone_surcharge_cents": cone_surcharge,
        "heavy_cents": heavy,
        "rush_cents": rush_cents,
        "price_cents": subtotal + rush_cents,
    }


def storage_fee_cents(footprint_mm2: int, days_late: int) -> int:
    if days_late <= 0:
        return 0
    per_day = max(
        -(-footprint_mm2 // 1000) * STORAGE_CENTS_PER_DAY_PER_1000_MM2,
        STORAGE_MIN_CENTS_PER_DAY,
    )
    return per_day * days_late


def _assess(job: dict[str, Any]) -> tuple[str, str]:
    """(status, reason) for declared ware: received, held or refused."""
    target = int(job["target_cone_rank"])
    kind = str(job["firing_type"])
    if job["clay_cone_min_rank"] is None or job["clay_cone_max_rank"] is None:
        return "held", "clay cone range not declared; unknown clay is not fired"
    clay_min = int(job["clay_cone_min_rank"])
    clay_max = int(job["clay_cone_max_rank"])
    if kind == "bisque" and target > clay_max:
        return (
            "refused",
            f"bisque to cone {job['target_cone']} is hotter than the clay"
            f" matures (cone {job['clay_cone_max']})",
        )
    if kind != "bisque" and not clay_min <= target <= clay_max:
        return (
            "refused",
            f"cone {job['target_cone']} is outside the clay's maturing"
            f" range {job['clay_cone_min']}-{job['clay_cone_max']}",
        )
    if kind == "bisque" and job["dryness"] != "bone_dry":
        return (
            "held",
            f"ware is {job['dryness']}; bisque firing damp ware steam-spalls it",
        )
    if kind != "bisque" and job["dryness"] == "wet":
        return "held", "glazed ware arrived wet; it must dry before firing"
    if kind != "bisque" and job["food_ware"]:
        if job["glaze_food_safe"] is None:
            return "held", "food ware with undeclared glaze food-safety"
        if not job["glaze_food_safe"]:
            return (
                "refused",
                "declared non-food-safe glaze on food ware; the studio"
                " will not fire ware that will poison its user",
            )
    return "received", ""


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
        "INSERT INTO external_firing_events (job_id, kind, from_status,"
        " to_status, note, amount_cents, on_date, created_at)"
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
    firing_type: str = "bisque",
    target_cone: str,
    clay_name: str = "",
    clay_cone_min: str = "",
    clay_cone_max: str = "",
    glaze_name: str = "",
    glaze_food_safe: bool | None = None,
    food_ware: bool = False,
    dryness: str = "bone_dry",
    piece_count: int,
    total_weight_grams: int,
    footprint_mm2: int,
    max_height_mm: int,
    max_diameter_mm: int,
    rush: bool = False,
    received_on: str | date | None = None,
    notes: str = "",
) -> dict[str, Any]:
    """Intake outside ware; the assessment decides received/held/refused."""
    code = require_code(code, "external firing code")
    firing_type = require_choice(firing_type, FIRING_TYPES, "firing type")
    dryness = require_choice(dryness, DRYNESS, "dryness")
    target_rank = cone_rank(target_cone)
    if bool(member_ref) == bool(customer_name.strip()):
        raise ValidationError(
            "name exactly one customer: a member (--member) or a"
            " walk-in (--customer)"
        )
    if contact and "@" in contact:
        optional_email(contact)
    require_range(piece_count, 1, 200, "piece count")
    if total_weight_grams <= 0 or footprint_mm2 <= 0:
        raise ValidationError("weight and footprint must be positive")
    if max_height_mm <= 0 or max_diameter_mm <= 0:
        raise ValidationError("ware dimensions must be positive")
    if bool(clay_cone_min) != bool(clay_cone_max):
        raise ValidationError(
            "declare both clay cone bounds or neither (unknown clay is held)"
        )
    clay_min_rank = cone_rank(clay_cone_min) if clay_cone_min else None
    clay_max_rank = cone_rank(clay_cone_max) if clay_cone_max else None
    if (
        clay_min_rank is not None
        and clay_max_rank is not None
        and clay_min_rank > clay_max_rank
    ):
        raise ValidationError("clay cone range is inverted")
    received = parse_date(received_on, "received date") if received_on else date.today()
    priced = price_job(
        firing_type=firing_type,
        target_cone=target_cone,
        piece_count=piece_count,
        footprint_mm2=footprint_mm2,
        total_weight_grams=total_weight_grams,
        rush=rush,
    )
    try:
        with store.write(
            actor, "external_firing.add", "external_firing", detail={"code": code}
        ):
            member_id = None
            if member_ref:
                member_id = int(members.require_active(store, member_ref)["id"])
            cursor = store.conn.execute(
                "INSERT INTO external_firing_jobs (code, member_id,"
                " customer_name, contact, firing_type, target_cone,"
                " target_cone_rank, clay_name, clay_cone_min, clay_cone_max,"
                " clay_cone_min_rank, clay_cone_max_rank, glaze_name,"
                " glaze_food_safe, food_ware, dryness, piece_count,"
                " total_weight_grams, footprint_mm2, max_height_mm,"
                " max_diameter_mm, rush, price_cents, status, received_on,"
                " notes, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?,"
                " ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'received', ?, ?, ?)",
                (
                    code,
                    member_id,
                    customer_name.strip(),
                    contact.strip(),
                    firing_type,
                    target_cone.strip(),
                    target_rank,
                    clay_name.strip(),
                    clay_cone_min or None,
                    clay_cone_max or None,
                    clay_min_rank,
                    clay_max_rank,
                    glaze_name.strip(),
                    None if glaze_food_safe is None else int(glaze_food_safe),
                    int(food_ware),
                    dryness,
                    piece_count,
                    total_weight_grams,
                    footprint_mm2,
                    max_height_mm,
                    max_diameter_mm,
                    int(rush),
                    priced["price_cents"],
                    received.isoformat(),
                    notes.strip(),
                    now_iso(),
                ),
            )
            job_id = int(cursor.lastrowid or 0)
            job = get_job(store, job_id, on=received)
            status, reason = _assess(job)
            if status != "received":
                store.conn.execute(
                    "UPDATE external_firing_jobs SET status = ?,"
                    " hold_reason = ? WHERE id = ?",
                    (status, reason, job_id),
                )
            _event(store, job_id, "intake", "", status, reason, received)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"external firing code already exists: {code}"
        ) from exc
    result = get_job(store, job_id, on=received)
    result["price_breakdown"] = priced
    return result


def _decorate_job(
    row: dict[str, Any],
    member_code: Any,
    load_code: Any,
    kiln_code: Any,
    firing_code: Any,
    events: list[dict[str, Any]],
    invoice: dict[str, Any] | None,
    when: date,
) -> dict[str, Any]:
    days_late = 0
    if row["pickup_deadline_on"] and row["status"] in ("ready", "collected"):
        end = parse_date(str(row["collected_on"])) if row["collected_on"] else when
        days_late = max((end - parse_date(str(row["pickup_deadline_on"]))).days, 0)
    storage = storage_fee_cents(int(row["footprint_mm2"]), days_late)
    settled = int(row["counter_paid_cents"]) + billing.charge_paid_cents(invoice)
    total_due = max(
        int(row["price_cents"]) + storage - int(row["compensation_cents"]), 0
    )
    return {
        **row,
        "member_code": member_code,
        "customer": member_code or row["customer_name"],
        "load_code": load_code,
        "kiln_code": kiln_code,
        "firing_code": firing_code,
        "events": events,
        "days_late": days_late,
        "storage_fee_cents": storage,
        "total_due_cents": total_due,
        "settled_cents": settled,
        "balance_cents": max(total_due - settled, 0),
        "invoice_id": int(invoice["id"]) if invoice else None,
        "invoice_state": billing.charge_state(invoice),
        "waiting_days": max((when - parse_date(str(row["received_on"]))).days, 0),
    }


def _decorate_rows(
    store: Store, rows: list[dict[str, Any]], when: date
) -> list[dict[str, Any]]:
    if not rows:
        return []
    member_rows = rows_by_id(
        store,
        "members",
        [int(row["member_id"]) for row in rows if row["member_id"] is not None],
    )
    load_rows = rows_by_id(
        store,
        "loads",
        [int(row["load_id"]) for row in rows if row["load_id"] is not None],
    )
    kiln_rows = rows_by_id(
        store,
        "kilns",
        [int(load["kiln_id"]) for load in load_rows.values()]
        + [int(row["kiln_id"]) for row in rows if row["kiln_id"] is not None],
    )
    firing_rows = rows_by_id(
        store,
        "firings",
        [int(row["firing_id"]) for row in rows if row["firing_id"] is not None],
    )
    events = grouped_rows(
        store,
        "external_firing_events",
        "job_id",
        [int(row["id"]) for row in rows],
        frozenset({"job_id"}),
    )
    invoices = billing.charge_invoices(
        store, "external_firing", [int(row["id"]) for row in rows]
    )
    decorated = []
    for row in rows:
        member_code = (
            member_rows[int(row["member_id"])]["code"]
            if row["member_id"] is not None
            else None
        )
        load_code = kiln_code = firing_code = None
        if row["load_id"] is not None:
            load = load_rows[int(row["load_id"])]
            load_code = load["code"]
            kiln_code = kiln_rows[int(load["kiln_id"])]["code"]
        if row["kiln_id"] is not None:
            kiln_code = kiln_rows[int(row["kiln_id"])]["code"]
        if row["firing_id"] is not None:
            firing_code = firing_rows[int(row["firing_id"])]["code"]
        decorated.append(
            _decorate_job(
                row,
                member_code,
                load_code,
                kiln_code,
                firing_code,
                events[int(row["id"])],
                invoices[int(row["id"])],
                when,
            )
        )
    return decorated


def get_job(
    store: Store, ref: str | int, *, on: str | date | None = None
) -> dict[str, Any]:
    row = lookup_code_or_id(store, "external_firing_jobs", ref)
    if row is None:
        raise NotFoundError(f"external firing job not found: {ref}")
    when = parse_date(on, "report date") if on else date.today()
    return _decorate_rows(store, [row], when)[0]


def list_jobs(
    store: Store,
    *,
    status: str = "",
    firing_type: str = "",
    on: str | date | None = None,
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, STATUSES, "job status"))
    if firing_type:
        clauses.append("firing_type = ?")
        params.append(require_choice(firing_type, FIRING_TYPES, "firing type"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM external_firing_jobs{where}"  # noqa: S608
        " ORDER BY received_on, id",
        tuple(params),
    )
    when = parse_date(on, "report date") if on else date.today()
    return _decorate_rows(store, rows, when)


def _transition(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    action: str,
    allowed: tuple[str, ...],
    target: str,
    on: date,
    note: str = "",
    updates: dict[str, Any] | None = None,
) -> dict[str, Any]:
    with store.write(actor, f"external_firing.{action}", "external_firing"):
        job = get_job(store, ref, on=on)
        if job["status"] not in allowed:
            raise TransitionError(
                f"cannot {action} a {job['status']} job"
                f" (needs {' or '.join(allowed)})"
            )
        fields = {"status": target, **(updates or {})}
        update_row(
            store,
            "external_firing_jobs",
            int(job["id"]),
            fields,
            _TRANSITION_COLUMNS,
        )
        _event(store, int(job["id"]), action, str(job["status"]), target, note, on)
    return get_job(store, int(job["id"]), on=on)


def queue_job(
    store: Store, actor: str, ref: str | int, *, on: str | date | None = None
) -> dict[str, Any]:
    when = parse_date(on, "queue date") if on else date.today()
    return _transition(
        store,
        actor,
        ref,
        action="queue",
        allowed=("received",),
        target="queued",
        on=when,
        updates={"queued_on": when.isoformat()},
    )


def hold_job(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    note: str = "",
    on: str | date | None = None,
) -> dict[str, Any]:
    if not note.strip():
        raise ValidationError("holding a job needs a note saying why")
    when = parse_date(on, "hold date") if on else date.today()
    return _transition(
        store,
        actor,
        ref,
        action="hold",
        allowed=("received", "queued"),
        target="held",
        on=when,
        note=note.strip(),
        updates={"hold_reason": note.strip()},
    )


def release_job(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    clay_cone_min: str = "",
    clay_cone_max: str = "",
    dryness: str = "",
    glaze_food_safe: bool | None = None,
    on: str | date | None = None,
) -> dict[str, Any]:
    """Re-assess a held job after the customer answers or ware dries."""
    when = parse_date(on, "release date") if on else date.today()
    updates: dict[str, Any] = {}
    if clay_cone_min or clay_cone_max:
        if not (clay_cone_min and clay_cone_max):
            raise ValidationError("declare both clay cone bounds")
        if cone_rank(clay_cone_min) > cone_rank(clay_cone_max):
            raise ValidationError("clay cone range is inverted")
        updates.update(
            clay_cone_min=clay_cone_min,
            clay_cone_max=clay_cone_max,
            clay_cone_min_rank=cone_rank(clay_cone_min),
            clay_cone_max_rank=cone_rank(clay_cone_max),
        )
    if dryness:
        updates["dryness"] = require_choice(dryness, DRYNESS, "dryness")
    if glaze_food_safe is not None:
        updates["glaze_food_safe"] = int(glaze_food_safe)
    with store.write(actor, "external_firing.release", "external_firing"):
        job = get_job(store, ref, on=when)
        if job["status"] != "held":
            raise TransitionError(
                f"only a held job can be released, not {job['status']}"
            )
        merged = {**job, **updates}
        status, reason = _assess(merged)
        fields = {**updates, "status": status, "hold_reason": reason}
        update_row(
            store,
            "external_firing_jobs",
            int(job["id"]),
            fields,
            _TRANSITION_COLUMNS,
        )
        _event(store, int(job["id"]), "release", "held", status, reason, when)
    return get_job(store, int(job["id"]), on=when)


def refuse_job(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    note: str = "",
    on: str | date | None = None,
) -> dict[str, Any]:
    if not note.strip():
        raise ValidationError("refusing a job needs a note saying why")
    when = parse_date(on, "refusal date") if on else date.today()
    return _transition(
        store,
        actor,
        ref,
        action="refuse",
        allowed=("received", "held", "queued"),
        target="refused",
        on=when,
        note=note.strip(),
        updates={"hold_reason": note.strip()},
    )


def _check_fits_kiln(job: dict[str, Any], kiln: dict[str, Any]) -> None:
    if (
        int(job["max_diameter_mm"])
        > int(kiln["shelf_diameter_mm"]) - loads.RIM_MARGIN_MM
    ):
        raise CompatibilityError(
            f"ware is {job['max_diameter_mm']}mm wide; shelf is"
            f" {kiln['shelf_diameter_mm']}mm with a {loads.RIM_MARGIN_MM}mm margin"
        )
    layer = loads.layer_height_mm(kiln)
    if int(job["max_height_mm"]) > layer - loads.POST_CLEARANCE_MM:
        raise CompatibilityError(
            f"ware is {job['max_height_mm']}mm tall; one shelf layer in"
            f" {kiln['code']} clears {layer - loads.POST_CLEARANCE_MM}mm"
        )
    if int(job["target_cone_rank"]) > int(kiln["max_cone_rank"]):
        raise CompatibilityError(
            f"kiln {kiln['code']} fires to cone {kiln['max_cone']} at most;"
            f" this job needs cone {job['target_cone']}"
        )


def assign_load(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    load_ref: str | int,
    shelf_no: int = 1,
    on: str | date | None = None,
) -> dict[str, Any]:
    """Pack a queued job onto a planned load sharing its shelf space."""
    when = parse_date(on, "loading date") if on else date.today()
    with store.write(actor, "external_firing.load", "external_firing"):
        job = get_job(store, ref, on=when)
        if job["status"] not in ("received", "queued"):
            raise TransitionError(
                f"cannot load a {job['status']} job (needs received or queued)"
            )
        load = loads.get_load(store, load_ref)
        if load["status"] != "planned":
            raise TransitionError(
                f"load {load['code']} is {load['status']}; only a planned"
                " load can still be packed"
            )
        if load["schedule_kind"] != job["firing_type"]:
            raise CompatibilityError(
                f"load {load['code']} is a {load['schedule_kind']} firing;"
                f" this job needs {job['firing_type']}"
            )
        if load["target_cone"] != job["target_cone"]:
            raise CompatibilityError(
                f"load {load['code']} fires to cone {load['target_cone']};"
                f" this job needs cone {job['target_cone']}"
            )
        kiln = kilns.require_active(store, int(load["kiln_id"]))
        _check_fits_kiln(job, kiln)
        if not 1 <= shelf_no <= int(kiln["shelf_count"]):
            raise ValidationError(
                f"shelf must be 1-{kiln['shelf_count']} for kiln {kiln['code']}"
            )
        usable = int(kilns.shelf_area_mm2(kiln) * loads.USABLE_SHELF_FRACTION)
        used = sum(
            int(item["footprint_mm2"])
            for item in load["items"]
            if int(item["shelf_no"]) == shelf_no
        )
        others = store.all(
            "SELECT footprint_mm2 FROM external_firing_jobs"
            " WHERE load_id = ? AND shelf_no = ? AND status = 'loaded'"
            " AND id != ?",
            (load["id"], shelf_no, job["id"]),
        )
        used += sum(int(row["footprint_mm2"]) for row in others)
        if used + int(job["footprint_mm2"]) > usable:
            raise ConflictError(
                f"shelf {shelf_no} of load {load['code']} cannot take"
                f" {job['footprint_mm2']}mm2 more ({used} of {usable}"
                " usable mm2 already packed)"
            )
        store.conn.execute(
            "UPDATE external_firing_jobs SET status = 'loaded',"
            " load_id = ?, shelf_no = ?, kiln_id = ? WHERE id = ?",
            (load["id"], shelf_no, kiln["id"], job["id"]),
        )
        _event(
            store,
            int(job["id"]),
            "load",
            str(job["status"]),
            "loaded",
            f"load {load['code']} shelf {shelf_no}",
            when,
        )
    return get_job(store, int(job["id"]), on=when)


def assign_standalone(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    kiln_ref: str | int,
    on: str | date | None = None,
) -> dict[str, Any]:
    """Fire a queued job on its own in a named kiln (whole-kiln hire)."""
    when = parse_date(on, "loading date") if on else date.today()
    with store.write(actor, "external_firing.load", "external_firing"):
        job = get_job(store, ref, on=when)
        if job["status"] not in ("received", "queued"):
            raise TransitionError(
                f"cannot load a {job['status']} job (needs received or queued)"
            )
        kiln = kilns.require_active(store, kiln_ref)
        _check_fits_kiln(job, kiln)
        whole = int(kilns.shelf_area_mm2(kiln) * loads.USABLE_SHELF_FRACTION)
        if int(job["footprint_mm2"]) > whole * int(kiln["shelf_count"]):
            raise CompatibilityError(
                f"job footprint {job['footprint_mm2']}mm2 exceeds the whole"
                f" usable shelf space of kiln {kiln['code']}"
            )
        store.conn.execute(
            "UPDATE external_firing_jobs SET status = 'loaded',"
            " load_id = NULL, shelf_no = NULL, kiln_id = ? WHERE id = ?",
            (kiln["id"], job["id"]),
        )
        _event(
            store,
            int(job["id"]),
            "load",
            str(job["status"]),
            "loaded",
            f"standalone in kiln {kiln['code']}",
            when,
        )
    return get_job(store, int(job["id"]), on=when)


def mark_fired(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    firing_ref: str | int = "",
    on: str | date | None = None,
) -> dict[str, Any]:
    """Record the firing; a named firing must be completed and match."""
    when = parse_date(on, "fired date") if on else date.today()
    with store.write(actor, "external_firing.fired", "external_firing"):
        job = get_job(store, ref, on=when)
        if job["status"] != "loaded":
            raise TransitionError(
                f"only a loaded job can be fired, not {job['status']}"
            )
        firing_id = None
        if firing_ref:
            firing = firings.get_firing(store, firing_ref)
            if firing["status"] != "completed":
                raise TransitionError(
                    f"firing {firing['code']} is {firing['status']}; ware"
                    " is fired only when the firing completes"
                )
            if job["load_id"] is not None and int(firing["load_id"]) != int(
                job["load_id"]
            ):
                raise ValidationError(
                    f"firing {firing['code']} ran load {firing['load_code']},"
                    f" not this job's load {job['load_code']}"
                )
            if job["kiln_id"] is not None and int(firing["kiln_id"]) != int(
                job["kiln_id"]
            ):
                raise ValidationError(
                    f"firing {firing['code']} ran in kiln"
                    f" {firing['kiln_code']}, not {job['kiln_code']}"
                )
            firing_id = int(firing["id"])
        store.conn.execute(
            "UPDATE external_firing_jobs SET status = 'fired',"
            " firing_id = ?, fired_on = ? WHERE id = ?",
            (firing_id, when.isoformat(), job["id"]),
        )
        _event(store, int(job["id"]), "fired", "loaded", "fired", "", when)
    return get_job(store, int(job["id"]), on=when)


def mark_ready(
    store: Store, actor: str, ref: str | int, *, on: str | date | None = None
) -> dict[str, Any]:
    """Inspected and on the ready shelf; the pickup clock starts."""
    when = parse_date(on, "ready date") if on else date.today()
    deadline = when + timedelta(days=PICKUP_WINDOW_DAYS)
    return _transition(
        store,
        actor,
        ref,
        action="ready",
        allowed=("fired",),
        target="ready",
        on=when,
        updates={
            "ready_on": when.isoformat(),
            "pickup_deadline_on": deadline.isoformat(),
        },
    )


def record_damage(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    kind: str,
    pieces_affected: int,
    compensation_cents: int = 0,
    note: str = "",
    on: str | date | None = None,
) -> dict[str, Any]:
    """Damage found after firing, linked to the firing that caused it."""
    kind = require_choice(kind, DAMAGE_KINDS, "damage kind")
    if pieces_affected <= 0:
        raise ValidationError("pieces affected must be positive")
    if compensation_cents < 0:
        raise ValidationError("compensation must not be negative")
    if compensation_cents and not note.strip():
        raise ValidationError("compensation needs a note accepting fault")
    when = parse_date(on, "damage date") if on else date.today()
    with store.write(actor, "external_firing.damage", "external_firing"):
        job = get_job(store, ref, on=when)
        if job["status"] not in ("fired", "ready"):
            raise TransitionError(
                f"damage is recorded on fired ware, not a {job['status']} job"
            )
        damaged = int(job["damaged_pieces"]) + pieces_affected
        if damaged > int(job["piece_count"]):
            raise ValidationError(
                f"{damaged} damaged pieces exceeds the {job['piece_count']}"
                " pieces dropped off"
            )
        compensation = int(job["compensation_cents"]) + compensation_cents
        if compensation > int(job["price_cents"]):
            raise ValidationError(
                "compensation cannot exceed the firing price"
                f" ({job['price_cents']} cents)"
            )
        store.conn.execute(
            "UPDATE external_firing_jobs SET damaged_pieces = ?,"
            " compensation_cents = ? WHERE id = ?",
            (damaged, compensation, job["id"]),
        )
        label = f"{kind}: {pieces_affected} pieces"
        if job["firing_code"]:
            label += f" in firing {job['firing_code']}"
        if note.strip():
            label += f" — {note.strip()}"
        _event(
            store,
            int(job["id"]),
            "damage",
            str(job["status"]),
            str(job["status"]),
            label,
            when,
            compensation_cents,
        )
    return get_job(store, int(job["id"]), on=when)


def invoice_job(
    store: Store, actor: str, ref: str | int, *, on: str | date | None = None
) -> dict[str, Any]:
    """Invoice a member's firing fee (plus storage so far) exactly once."""
    when = parse_date(on, "invoice date") if on else date.today()
    with store.write(actor, "external_firing.invoice", "external_firing"):
        job = get_job(store, ref, on=when)
        if job["status"] not in ("ready", "collected"):
            raise TransitionError(
                f"a {job['status']} job is not invoiced; ware is charged"
                " once it is ready for pickup"
            )
        if job["member_id"] is None:
            raise TransitionError(
                "walk-in customers settle at the counter; only members" " are invoiced"
            )
        if job["invoice_id"] is not None:
            raise ConflictError(
                f"job {job['code']} is already invoiced on invoice"
                f" #{job['invoice_id']}"
            )
        invoice = billing.create_invoice(store, actor, member_ref=int(job["member_id"]))
        fee = max(int(job["price_cents"]) - int(job["compensation_cents"]), 0)
        invoice = billing.add_line(
            store,
            actor,
            invoice_id=int(invoice["id"]),
            description=(
                f"External {job['firing_type']} firing {job['code']}"
                f" to cone {job['target_cone']}"
                f" ({job['piece_count']} pieces)"
            ),
            amount_cents=fee,
            source_type="external_firing",
            source_id=int(job["id"]),
        )
        if int(job["storage_fee_cents"]) > 0:
            invoice = billing.add_line(
                store,
                actor,
                invoice_id=int(invoice["id"]),
                description=(
                    f"Storage for {job['code']}: {job['days_late']} days"
                    " past the pickup deadline"
                ),
                amount_cents=int(job["storage_fee_cents"]),
                source_type="external_firing_storage",
                source_id=int(job["id"]),
            )
    return invoice


def record_payment(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    amount_cents: int,
    on: str | date | None = None,
) -> dict[str, Any]:
    """Counter settlement (walk-ins, or storage accrued after invoicing)."""
    if amount_cents <= 0:
        raise ValidationError("payment amount must be positive")
    when = parse_date(on, "payment date") if on else date.today()
    with store.write(actor, "external_firing.payment", "external_firing"):
        job = get_job(store, ref, on=when)
        if job["status"] in ("refused", "collected"):
            raise TransitionError(f"cannot take payment on a {job['status']} job")
        if amount_cents > int(job["balance_cents"]):
            raise ConflictError(
                f"payment exceeds the balance ({job['balance_cents']} cents)"
            )
        store.conn.execute(
            "UPDATE external_firing_jobs SET counter_paid_cents ="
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


def collect_job(
    store: Store, actor: str, ref: str | int, *, on: str | date | None = None
) -> dict[str, Any]:
    """Hand the ware back once fee plus storage is fully settled."""
    when = parse_date(on, "collection date") if on else date.today()
    with store.write(actor, "external_firing.collect", "external_firing"):
        job = get_job(store, ref, on=when)
        if job["status"] != "ready":
            raise TransitionError(
                f"only ready ware is collected, not a {job['status']} job"
            )
        if int(job["balance_cents"]) > 0:
            raise ConflictError(
                f"job {job['code']} still owes {job['balance_cents']} cents"
                f" (fee {job['price_cents']} + storage"
                f" {job['storage_fee_cents']} - compensation"
                f" {job['compensation_cents']} - settled"
                f" {job['settled_cents']}); ware does not leave owing money"
            )
        store.conn.execute(
            "UPDATE external_firing_jobs SET status = 'collected',"
            " collected_on = ? WHERE id = ?",
            (when.isoformat(), job["id"]),
        )
        _event(store, int(job["id"]), "collect", "ready", "collected", "", when)
    return get_job(store, int(job["id"]), on=when)


def queue_report(store: Store, *, on: str | date | None = None) -> list[dict[str, Any]]:
    """Waiting work in firing order: rush first, then arrival."""
    when = parse_date(on, "report date") if on else date.today()
    jobs = _decorate_rows(
        store,
        store.all(
            "SELECT * FROM external_firing_jobs"
            " WHERE status IN ('received', 'queued', 'held')"
        ),
        when,
    )
    jobs.sort(key=lambda j: (not j["rush"], str(j["received_on"]), int(j["id"])))
    report = []
    for position, job in enumerate(jobs, start=1):
        report.append(
            {
                "position": position,
                "code": job["code"],
                "customer": job["customer"],
                "firing_type": job["firing_type"],
                "target_cone": job["target_cone"],
                "piece_count": job["piece_count"],
                "footprint_mm2": job["footprint_mm2"],
                "rush": bool(job["rush"]),
                "status": job["status"],
                "waiting_days": job["waiting_days"],
                "price_cents": job["price_cents"],
                "hold_reason": job["hold_reason"],
            }
        )
    return report


def overdue_pickups(
    store: Store, *, on: str | date | None = None
) -> list[dict[str, Any]]:
    when = parse_date(on, "report date") if on else date.today()
    report = []
    for current in list_jobs(store, status="ready", on=when):
        if int(current["days_late"]) > 0:
            report.append(
                {
                    "code": current["code"],
                    "customer": current["customer"],
                    "ready_on": current["ready_on"],
                    "pickup_deadline_on": current["pickup_deadline_on"],
                    "days_late": current["days_late"],
                    "storage_fee_cents": current["storage_fee_cents"],
                    "balance_cents": current["balance_cents"],
                    "piece_count": current["piece_count"],
                }
            )
    report.sort(key=lambda row: -int(row["days_late"]))
    return report


def revenue_summary(store: Store, *, on: str | date | None = None) -> dict[str, Any]:
    when = parse_date(on, "report date") if on else date.today()
    jobs = list_jobs(store, on=when)
    by_status: dict[str, int] = {}
    by_type: dict[str, dict[str, int]] = {}
    for job in jobs:
        by_status[str(job["status"])] = by_status.get(str(job["status"]), 0) + 1
        bucket = by_type.setdefault(
            str(job["firing_type"]), {"jobs": 0, "price_cents": 0}
        )
        bucket["jobs"] += 1
        if job["status"] != "refused":
            bucket["price_cents"] += int(job["price_cents"])
    collected = [j for j in jobs if j["status"] == "collected"]
    return {
        "jobs": len(jobs),
        "by_status": by_status,
        "by_type": by_type,
        "open_jobs": sum(1 for j in jobs if j["status"] in OPEN_STATUSES),
        "held_jobs": by_status.get("held", 0),
        "refused_jobs": by_status.get("refused", 0),
        "collected_jobs": len(collected),
        "collected_revenue_cents": sum(int(j["settled_cents"]) for j in collected),
        "outstanding_cents": sum(
            int(j["balance_cents"]) for j in jobs if j["status"] == "ready"
        ),
        "storage_accrued_cents": sum(int(j["storage_fee_cents"]) for j in jobs),
        "compensation_cents": sum(int(j["compensation_cents"]) for j in jobs),
        "damaged_pieces": sum(int(j["damaged_pieces"]) for j in jobs),
        "overdue_pickups": len(overdue_pickups(store, on=when)),
    }
