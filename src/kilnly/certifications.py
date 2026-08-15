"""Kiln operator certifications: who may light which kiln.

An electric kiln is a programmable appliance; a gas kiln is a
burner train and a wood kiln is a multi-day fire with a crew.
The studio therefore certifies operators per fuel, with a cone
ceiling: a member signed off to cone 6 on gas is not thereby
signed off to cone 10, and an electric sign-off says nothing
about reduction firing. Difficulty ranks electric < gas < wood,
so a higher-fuel certificate covers the fuels below it (anyone
trusted with a wood firing can be trusted with a controller),
but never the reverse.

- Levels are trainee, operator and instructor. Only operators
  and instructors may start a firing alone; a trainee may start
  one only with a named instructor supervising, and only
  instructors may supervise practice or sign off assessments.
- Certificates expire. Renewal is not a rubber stamp: it needs
  logged practice hours inside the current validity window (or
  a fresh passed assessment), and an expired certificate can
  only be renewed inside a ninety-day grace window — after
  that the member is assessed again from scratch.
- Suspension (a safety incident, a lapsed studio membership)
  blocks firing immediately without erasing history; revocation
  is final. Every transition is an event row with a reason.
- Starting a firing as a named member checks the certificate
  against the kiln's fuel and the schedule's target cone, so
  the rule is enforced where it matters, not in a handbook.
- Assessment fees invoice exactly once through billing.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from typing import Any

from . import billing, kilns, members
from .errors import (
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
    parse_date,
    require_choice,
    require_code,
    require_range,
    require_text,
)

FUELS = kilns.FUELS
FUEL_RANK = {"electric": 0, "gas": 1, "wood": 2}
LEVELS = ("trainee", "operator", "instructor")
STATUSES = ("active", "suspended", "revoked", "expired")
EVENT_KINDS = (
    "issued",
    "renewed",
    "suspended",
    "reinstated",
    "revoked",
    "expired",
    "assessed",
)
DEFAULT_VALID_DAYS = 365
RENEWAL_GRACE_DAYS = 90
RENEWAL_PRACTICE_TENTHS = 100  # 10.0 logged hours per validity window


def _practice_tenths(store: Store, cert_id: int, since: date, until: date) -> int:
    row = store.one(
        "SELECT COALESCE(SUM(hours_tenths), 0) AS n FROM cert_practice"
        " WHERE cert_id = ? AND recorded_on >= ? AND recorded_on <= ?",
        (cert_id, since.isoformat(), until.isoformat()),
    )
    return int(row["n"]) if row else 0


def _decorate_cert(
    row: dict[str, Any],
    member_code: Any,
    events: list[dict[str, Any]],
    practice: list[dict[str, Any]],
    invoice: dict[str, Any] | None,
) -> dict[str, Any]:
    since = parse_date(str(row["issued_on"])).isoformat()
    until = parse_date(str(row["expires_on"])).isoformat()
    return {
        **row,
        "member_code": member_code,
        "events": events,
        "practice": practice,
        "practice_hours_tenths": sum(
            int(entry["hours_tenths"])
            for entry in practice
            if since <= str(entry["recorded_on"]) <= until
        ),
        "invoice_id": int(invoice["id"]) if invoice else None,
        "invoice_status": invoice["status"] if invoice else None,
    }


def _decorate_certs(store: Store, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Decorate many certs with batch lookups, not one round-trip each."""
    ids = [int(row["id"]) for row in rows]
    member_rows = rows_by_id(store, "members", [int(row["member_id"]) for row in rows])
    events = grouped_rows(store, "cert_events", "cert_id", ids, frozenset({"cert_id"}))
    practice = grouped_rows(
        store, "cert_practice", "cert_id", ids, frozenset({"cert_id"})
    )
    invoices = billing.charge_invoices(store, "operator_cert", ids)
    return [
        _decorate_cert(
            row,
            member_rows[int(row["member_id"])]["code"],
            events[int(row["id"])],
            practice[int(row["id"])],
            invoices[int(row["id"])],
        )
        for row in rows
    ]


def get_cert(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "operator_certs", ref)
    if row is None:
        raise NotFoundError(f"operator certificate not found: {ref}")
    return _decorate_certs(store, [row])[0]


def list_certs(
    store: Store,
    *,
    status: str = "",
    fuel: str = "",
    member_ref: str = "",
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, STATUSES, "certificate status"))
    if fuel:
        clauses.append("fuel = ?")
        params.append(require_choice(fuel, FUELS, "fuel"))
    if member_ref:
        clauses.append("member_id = ?")
        params.append(int(members.get_member(store, member_ref)["id"]))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM operator_certs{where} ORDER BY expires_on, id",  # noqa: S608
        tuple(params),
    )
    return _decorate_certs(store, rows)


def _event(store: Store, cert_id: int, kind: str, note: str, on: date) -> int:
    cursor = store.conn.execute(
        "INSERT INTO cert_events (cert_id, kind, note, recorded_on,"
        " created_at) VALUES (?, ?, ?, ?, ?)",
        (cert_id, kind, note.strip(), on.isoformat(), now_iso()),
    )
    return int(cursor.lastrowid or 0)


def _invoice_fee(
    store: Store,
    actor: str,
    *,
    member_id: int,
    source_type: str,
    source_id: int,
    description: str,
    fee_cents: int,
    on: date,
) -> None:
    if fee_cents <= 0:
        return
    invoice = billing.create_invoice(store, actor, member_ref=member_id)
    billing.add_line(
        store,
        actor,
        invoice_id=int(invoice["id"]),
        description=description,
        amount_cents=fee_cents,
        source_type=source_type,
        source_id=source_id,
    )
    billing.issue_invoice(store, actor, int(invoice["id"]), issued_on=on)


def grant_cert(
    store: Store,
    actor: str,
    *,
    code: str,
    member_ref: str | int,
    fuel: str,
    level: str = "operator",
    max_cone: str = "6",
    assessor: str = "",
    fee_cents: int = 0,
    valid_days: int = DEFAULT_VALID_DAYS,
    on: str | date | None = None,
    notes: str = "",
) -> dict[str, Any]:
    code = require_code(code, "certificate code")
    fuel = require_choice(fuel, FUELS, "fuel")
    level = require_choice(level, LEVELS, "level")
    cone_rank(max_cone)
    assessor = require_text(assessor, "assessor")
    require_range(valid_days, 90, 1095, "valid days")
    if fee_cents < 0:
        raise ValidationError("assessment fee must not be negative")
    issued = parse_date(on, "issue date") if on else date.today()
    expires = issued + timedelta(days=valid_days)
    try:
        with store.write(actor, "cert.grant", "operator_cert", detail={"code": code}):
            member = members.require_active(store, member_ref)
            live = store.one(
                "SELECT code FROM operator_certs WHERE member_id = ?"
                " AND fuel = ? AND status IN ('active', 'suspended')",
                (member["id"], fuel),
            )
            if live is not None:
                raise ConflictError(
                    f"member {member['code']} already holds live"
                    f" {fuel} certificate {live['code']}; renew or"
                    " revoke it instead of issuing a second one"
                )
            cursor = store.conn.execute(
                "INSERT INTO operator_certs (code, member_id, fuel,"
                " level, max_cone, status, assessor, issued_on,"
                " expires_on, notes, created_at) VALUES"
                " (?, ?, ?, ?, ?, 'active', ?, ?, ?, ?, ?)",
                (
                    code,
                    member["id"],
                    fuel,
                    level,
                    max_cone,
                    assessor,
                    issued.isoformat(),
                    expires.isoformat(),
                    notes.strip(),
                    now_iso(),
                ),
            )
            cert_id = int(cursor.lastrowid or 0)
            _event(
                store,
                cert_id,
                "issued",
                f"{level} assessed by {assessor}",
                issued,
            )
            _invoice_fee(
                store,
                actor,
                member_id=int(member["id"]),
                source_type="operator_cert",
                source_id=cert_id,
                description=(
                    f"Kiln operator assessment {code}"
                    f" ({fuel} {level} to cone {max_cone})"
                ),
                fee_cents=fee_cents,
                on=issued,
            )
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"certificate code already exists: {code}"
        ) from exc
    return get_cert(store, cert_id)


def _covering_certs(store: Store, member_id: int, fuel: str) -> list[dict[str, Any]]:
    rows = store.all(
        "SELECT * FROM operator_certs WHERE member_id = ?"
        " AND status = 'active' ORDER BY expires_on",
        (member_id,),
    )
    return [row for row in rows if FUEL_RANK[str(row["fuel"])] >= FUEL_RANK[fuel]]


def check_operator(
    store: Store,
    member_ref: str | int,
    *,
    fuel: str,
    target_cone: str,
    on: str | date | None = None,
) -> dict[str, Any]:
    """May this member start this firing alone? Reasons either way."""
    fuel = require_choice(fuel, FUELS, "fuel")
    cone_rank(target_cone)
    when = parse_date(on, "check date") if on else date.today()
    member = members.get_member(store, member_ref)
    reasons: list[str] = []
    if member["status"] != "active":
        reasons.append(f"member is {member['status']}, not active")
    best: dict[str, Any] | None = None
    for cert in _covering_certs(store, int(member["id"]), fuel):
        if parse_date(str(cert["expires_on"])) < when:
            reasons.append(f"{cert['code']} expired {cert['expires_on']}")
            continue
        if cone_rank(str(cert["max_cone"])) < cone_rank(target_cone):
            reasons.append(
                f"{cert['code']} is signed off to cone"
                f" {cert['max_cone']}, below cone {target_cone}"
            )
            continue
        if cert["level"] == "trainee":
            reasons.append(
                f"{cert['code']} is trainee level and needs a" " supervising instructor"
            )
            continue
        best = cert
        break
    if best is None and not reasons:
        reasons.append(f"no live {fuel} operator certificate")
    return {
        "member_code": member["code"],
        "fuel": fuel,
        "target_cone": target_cone,
        "allowed": best is not None and member["status"] == "active",
        "cert_code": best["code"] if best else None,
        "level": best["level"] if best else None,
        "reasons": reasons,
    }


def require_operator(
    store: Store,
    member_ref: str | int,
    *,
    fuel: str,
    target_cone: str,
    on: str | date | None = None,
    supervisor_ref: str | int = "",
) -> dict[str, Any]:
    """Enforce the check, allowing a trainee under an instructor."""
    result = check_operator(
        store, member_ref, fuel=fuel, target_cone=target_cone, on=on
    )
    if result["allowed"]:
        return result
    if supervisor_ref:
        trainee = _covering_certs(
            store,
            int(members.get_member(store, member_ref)["id"]),
            fuel,
        )
        when = parse_date(on, "check date") if on else date.today()
        has_trainee = any(
            parse_date(str(cert["expires_on"])) >= when
            and cone_rank(str(cert["max_cone"])) >= cone_rank(target_cone)
            for cert in trainee
        )
        supervisor = check_operator(
            store,
            supervisor_ref,
            fuel=fuel,
            target_cone=target_cone,
            on=on,
        )
        if has_trainee and supervisor["level"] == "instructor":
            return {
                **result,
                "allowed": True,
                "supervised_by": supervisor["member_code"],
                "reasons": [],
            }
        if supervisor["level"] != "instructor":
            raise ConflictError(
                f"supervisor {supervisor['member_code']} is not a"
                f" live {fuel} instructor for cone {target_cone}"
            )
    raise ConflictError(
        f"member {result['member_code']} may not start a {fuel}"
        f" firing to cone {target_cone}:"
        f" {'; '.join(result['reasons'])}"
    )


def record_practice(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    hours_tenths: int,
    supervisor_ref: str | int = "",
    firing_ref: str = "",
    on: str | date | None = None,
    note: str = "",
) -> dict[str, Any]:
    require_range(hours_tenths, 1, 720, "practice hours (tenths)")
    when = parse_date(on, "practice date") if on else date.today()
    with store.write(actor, "cert.practice", "operator_cert"):
        cert = get_cert(store, ref)
        if cert["status"] in ("revoked", "expired"):
            raise TransitionError(
                f"cannot log practice on a {cert['status']} certificate"
            )
        if when < parse_date(str(cert["issued_on"])):
            raise ValidationError("practice predates the certificate")
        supervisor_code = ""
        if supervisor_ref:
            supervisor = members.get_member(store, supervisor_ref)
            if int(supervisor["id"]) == int(cert["member_id"]):
                raise ValidationError("nobody supervises their own practice")
            check = check_operator(
                store,
                supervisor_ref,
                fuel=str(cert["fuel"]),
                target_cone=str(cert["max_cone"]),
                on=when,
            )
            if check["level"] != "instructor":
                raise ConflictError(
                    f"supervisor {check['member_code']} is not a live"
                    f" {cert['fuel']} instructor"
                )
            supervisor_code = str(supervisor["code"])
        firing_id: int | None = None
        if firing_ref:
            row = lookup_code_or_id(store, "firings", firing_ref)
            if row is None:
                raise NotFoundError(f"firing not found: {firing_ref}")
            firing_id = int(row["id"])
        store.conn.execute(
            "INSERT INTO cert_practice (cert_id, firing_id,"
            " hours_tenths, supervisor_code, recorded_on, note,"
            " created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                cert["id"],
                firing_id,
                hours_tenths,
                supervisor_code,
                when.isoformat(),
                note.strip(),
                now_iso(),
            ),
        )
    return get_cert(store, int(cert["id"]))


def assess(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    assessor: str,
    passed: bool,
    on: str | date | None = None,
    note: str = "",
) -> dict[str, Any]:
    """A fresh assessment; a pass can substitute for practice hours."""
    assessor = require_text(assessor, "assessor")
    when = parse_date(on, "assessment date") if on else date.today()
    with store.write(actor, "cert.assess", "operator_cert"):
        cert = get_cert(store, ref)
        if cert["status"] == "revoked":
            raise TransitionError("a revoked certificate cannot be assessed")
        _event(
            store,
            int(cert["id"]),
            "assessed",
            f"{'passed' if passed else 'failed'} assessment by"
            f" {assessor}" + (f": {note.strip()}" if note.strip() else ""),
            when,
        )
    return get_cert(store, int(cert["id"]))


def renew_cert(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    valid_days: int = DEFAULT_VALID_DAYS,
    fee_cents: int = 0,
    on: str | date | None = None,
) -> dict[str, Any]:
    require_range(valid_days, 90, 1095, "valid days")
    if fee_cents < 0:
        raise ValidationError("renewal fee must not be negative")
    when = parse_date(on, "renewal date") if on else date.today()
    with store.write(actor, "cert.renew", "operator_cert"):
        cert = get_cert(store, ref)
        if cert["status"] in ("revoked", "suspended"):
            raise TransitionError(f"a {cert['status']} certificate cannot be renewed")
        members.require_active(store, int(cert["member_id"]))
        expires = parse_date(str(cert["expires_on"]))
        if when > expires + timedelta(days=RENEWAL_GRACE_DAYS):
            raise TransitionError(
                f"certificate {cert['code']} lapsed"
                f" {expires.isoformat()}, beyond the"
                f" {RENEWAL_GRACE_DAYS}-day renewal grace;"
                " a fresh assessment and certificate are required"
            )
        practice = _practice_tenths(
            store,
            int(cert["id"]),
            parse_date(str(cert["issued_on"])),
            max(expires, when),
        )
        assessed = any(
            event["kind"] == "assessed"
            and str(event["note"]).startswith("passed")
            and parse_date(str(event["recorded_on"]))
            >= parse_date(str(cert["issued_on"]))
            for event in cert["events"]
        )
        if practice < RENEWAL_PRACTICE_TENTHS and not assessed:
            raise ConflictError(
                f"renewal needs {RENEWAL_PRACTICE_TENTHS / 10:.1f}"
                f" practice hours or a passed assessment;"
                f" only {practice / 10:.1f} hours logged"
            )
        new_expires = max(expires, when) + timedelta(days=valid_days)
        store.conn.execute(
            "UPDATE operator_certs SET status = 'active',"
            " expires_on = ? WHERE id = ?",
            (new_expires.isoformat(), cert["id"]),
        )
        event_id = _event(
            store,
            int(cert["id"]),
            "renewed",
            f"renewed to {new_expires.isoformat()}"
            f" ({practice / 10:.1f} practice hours)",
            when,
        )
        _invoice_fee(
            store,
            actor,
            member_id=int(cert["member_id"]),
            source_type="operator_cert_renewal",
            source_id=event_id,
            description=f"Kiln operator renewal {cert['code']}",
            fee_cents=fee_cents,
            on=when,
        )
    return get_cert(store, int(cert["id"]))


def _transition(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    kind: str,
    from_statuses: tuple[str, ...],
    to_status: str,
    reason: str,
    on: str | date | None,
) -> dict[str, Any]:
    reason = require_text(reason, "reason")
    when = parse_date(on, "date") if on else date.today()
    with store.write(actor, f"cert.{kind}", "operator_cert"):
        cert = get_cert(store, ref)
        if cert["status"] not in from_statuses:
            raise TransitionError(f"cannot {kind} a {cert['status']} certificate")
        store.conn.execute(
            "UPDATE operator_certs SET status = ? WHERE id = ?",
            (to_status, cert["id"]),
        )
        _event(store, int(cert["id"]), kind, reason, when)
    return get_cert(store, int(cert["id"]))


def suspend_cert(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    reason: str,
    on: str | date | None = None,
) -> dict[str, Any]:
    return _transition(
        store,
        actor,
        ref,
        kind="suspended",
        from_statuses=("active",),
        to_status="suspended",
        reason=reason,
        on=on,
    )


def reinstate_cert(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    reason: str,
    on: str | date | None = None,
) -> dict[str, Any]:
    cert = get_cert(store, ref)
    when = parse_date(on, "date") if on else date.today()
    if parse_date(str(cert["expires_on"])) < when:
        raise TransitionError("certificate expired while suspended; renew it instead")
    return _transition(
        store,
        actor,
        ref,
        kind="reinstated",
        from_statuses=("suspended",),
        to_status="active",
        reason=reason,
        on=on,
    )


def revoke_cert(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    reason: str,
    on: str | date | None = None,
) -> dict[str, Any]:
    return _transition(
        store,
        actor,
        ref,
        kind="revoked",
        from_statuses=("active", "suspended", "expired"),
        to_status="revoked",
        reason=reason,
        on=on,
    )


def expire_certs(
    store: Store, actor: str, *, on: str | date | None = None
) -> list[dict[str, Any]]:
    when = parse_date(on, "expiry date") if on else date.today()
    expired: list[dict[str, Any]] = []
    with store.write(actor, "cert.expire", "operator_cert"):
        rows = store.all(
            "SELECT id FROM operator_certs WHERE status = 'active'"
            " AND expires_on < ? ORDER BY expires_on, id",
            (when.isoformat(),),
        )
        for row in rows:
            store.conn.execute(
                "UPDATE operator_certs SET status = 'expired'" " WHERE id = ?",
                (row["id"],),
            )
            _event(store, int(row["id"]), "expired", "validity ended", when)
            expired.append(get_cert(store, int(row["id"])))
    return expired


def expiring(
    store: Store, *, on: str | date | None = None, within_days: int = 30
) -> list[dict[str, Any]]:
    require_range(within_days, 0, 365, "within days")
    when = parse_date(on, "report date") if on else date.today()
    rows = []
    for cert in list_certs(store, status="active"):
        expires = parse_date(str(cert["expires_on"]))
        days_left = (expires - when).days
        if days_left <= within_days:
            rows.append({**cert, "days_left": days_left})
    return sorted(rows, key=lambda row: int(row["days_left"]))


def coverage(store: Store, *, on: str | date | None = None) -> dict[str, Any]:
    """Per-fuel operator cover against the kilns that need it."""
    when = parse_date(on, "report date") if on else date.today()
    live = [
        cert
        for cert in list_certs(store, status="active")
        if parse_date(str(cert["expires_on"])) >= when
    ]
    fuels: list[dict[str, Any]] = []
    for fuel in FUELS:
        covering = [
            cert for cert in live if FUEL_RANK[str(cert["fuel"])] >= FUEL_RANK[fuel]
        ]
        operators = {
            cert["member_code"]
            for cert in covering
            if cert["level"] in ("operator", "instructor")
        }
        instructors = {
            cert["member_code"] for cert in covering if cert["level"] == "instructor"
        }
        kiln_rows = [
            kiln
            for kiln in kilns.list_kilns(store)
            if kiln["fuel"] == fuel and kiln["status"] == "active"
        ]
        fuels.append(
            {
                "fuel": fuel,
                "kilns": [kiln["code"] for kiln in kiln_rows],
                "operators": sorted(operators),
                "instructors": sorted(instructors),
                "covered": bool(operators) or not kiln_rows,
            }
        )
    return {
        "on": when.isoformat(),
        "fuels": fuels,
        "uncovered": [
            row["fuel"] for row in fuels if row["kilns"] and not row["operators"]
        ],
    }


def cert_summary(store: Store, *, on: str | date | None = None) -> dict[str, Any]:
    when = parse_date(on, "report date") if on else date.today()
    certs = list_certs(store)
    by_status: dict[str, int] = {}
    by_level: dict[str, int] = {}
    for cert in certs:
        by_status[str(cert["status"])] = by_status.get(str(cert["status"]), 0) + 1
        if cert["status"] == "active":
            by_level[str(cert["level"])] = by_level.get(str(cert["level"]), 0) + 1
    return {
        "certificates": len(certs),
        "by_status": by_status,
        "active_by_level": by_level,
        "expiring_30d": len(expiring(store, on=when, within_days=30)),
        "uncovered_fuels": coverage(store, on=when)["uncovered"],
    }
