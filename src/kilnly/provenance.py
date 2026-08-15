"""Provenance and certificates of authenticity for finished ware.

A finished pot leaves the studio and starts a second life: sold,
gifted, inherited, loaned to an exhibition, appraised for
insurance, occasionally damaged and restored. Provenance is the
record that makes that life legible — and a certificate is only
worth the chain behind it. The rules:

- One provenance record per piece, opened only once the piece is
  finished or sold; greenware has no provenance yet. The record
  snapshots what cannot change later: maker, clay body, glaze,
  form, dimensions and weight at issue, so a later edit to the
  piece register cannot quietly rewrite a certificate.
- A certificate issues only with a maker's mark recorded and
  photographs on file, and carries a sequential certificate
  number. Editioned work states its number within the edition,
  and the same number cannot be issued twice in one series.
- Ownership moves as a chain, never a jump: every transfer names
  the current owner as the giver, so a gap in the chain is a
  validation error, not a mystery. Sales and auctions carry a
  price; gifts and inheritances must not invent one. Transfer
  dates cannot run backwards.
- Loans are custody, not ownership: a piece on loan cannot be
  loaned again or transferred until it comes back, the return
  records its condition, and overdue loans are reported by name.
- Appraisals accumulate; the latest is the insured value, and
  the trend report shows whether a maker's work is appreciating.
  Damage and restoration are condition events with grades, and
  restoration only follows recorded damage.
- A certificate can be reissued when the paper is lost or damaged
  (a fee, invoiced once per reissue when the owner is a member),
  and revoked for fraud, error or destruction of the piece.
  A revoked certificate verifies as revoked forever; verification
  by certificate number is a read anyone may run.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Any

from . import billing, members, pieces
from .errors import (
    ConflictError,
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .store import Store, grouped_rows, lookup_code_or_id, rows_by_id
from .values import (
    now_iso,
    parse_date,
    require_choice,
    require_code,
    require_range,
    require_text,
)

STATUSES = ("draft", "issued", "revoked")
TRANSFER_KINDS = ("sale", "gift", "inheritance", "auction")
PRICED_KINDS = ("sale", "auction")
CONDITIONS = ("mint", "excellent", "good", "fair", "damaged")
REVOKE_REASONS = ("fraud", "error", "destroyed")
REISSUE_REASONS = ("lost", "damaged")
REISSUE_FEE_CENTS = 2500
MIN_PHOTOS = 2


def _decorate_rows(store: Store, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Decorate record rows, batch-fetching pieces, makers, children."""
    ids = [int(row["id"]) for row in rows]
    piece_rows = rows_by_id(store, "pieces", [int(row["piece_id"]) for row in rows])
    maker_rows = rows_by_id(store, "members", [int(row["maker_id"]) for row in rows])
    events_by_record = grouped_rows(
        store, "provenance_events", "record_id", ids, frozenset({"record_id"})
    )
    appraisals_by_record = grouped_rows(
        store,
        "provenance_appraisals",
        "record_id",
        ids,
        frozenset({"record_id"}),
    )
    decorated = []
    for row in rows:
        # grouped_rows orders by id; children were ordered date, then id.
        events = sorted(
            events_by_record[int(row["id"])],
            key=lambda event: (str(event["on_date"]), int(event["id"])),
        )
        appraisals = sorted(
            appraisals_by_record[int(row["id"])],
            key=lambda appraisal: (
                str(appraisal["appraised_on"]),
                int(appraisal["id"]),
            ),
        )
        piece = piece_rows[int(row["piece_id"])]
        latest = appraisals[-1] if appraisals else None
        decorated.append(
            {
                **row,
                "piece_code": piece["code"],
                "piece_status": piece["status"],
                "maker_code": maker_rows[int(row["maker_id"])]["code"],
                "events": events,
                "appraisals": appraisals,
                "transfers": [e for e in events if e["kind"] in TRANSFER_KINDS],
                "on_loan": bool(row["loan_to"]),
                "latest_appraisal_cents": (
                    int(latest["value_cents"]) if latest else None
                ),
                "insured_value_cents": int(latest["value_cents"]) if latest else 0,
            }
        )
    return decorated


def get_record(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "provenance_records", ref)
    if row is None:
        # Also accept a certificate number, the thing printed on paper.
        row = store.one(
            "SELECT * FROM provenance_records WHERE cert_number = ?",
            (str(ref),),
        )
    if row is None:
        raise NotFoundError(f"provenance record not found: {ref}")
    return _decorate_rows(store, [row])[0]


def list_records(
    store: Store,
    *,
    status: str = "",
    maker_ref: str = "",
    owner: str = "",
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, STATUSES, "provenance status"))
    if maker_ref:
        clauses.append("maker_id = ?")
        params.append(members.get_member(store, maker_ref)["id"])
    if owner:
        clauses.append("owner_name = ?")
        params.append(require_text(owner, "owner name"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM provenance_records{where} ORDER BY id",  # noqa: S608
        tuple(params),
    )
    return _decorate_rows(store, rows)


def _event(
    store: Store,
    record_id: int,
    kind: str,
    on: date,
    *,
    from_owner: str = "",
    to_owner: str = "",
    price_cents: int = 0,
    condition: str = "",
    detail: str = "",
) -> int:
    cursor = store.conn.execute(
        "INSERT INTO provenance_events (record_id, kind, on_date,"
        " from_owner, to_owner, price_cents, condition, detail,"
        " created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            record_id,
            kind,
            on.isoformat(),
            from_owner,
            to_owner,
            price_cents,
            condition,
            detail,
            now_iso(),
        ),
    )
    return int(cursor.lastrowid or 0)


def _last_event_date(record: dict[str, Any]) -> date | None:
    if not record["events"]:
        return None
    return parse_date(str(record["events"][-1]["on_date"]))


def _check_chronology(record: dict[str, Any], on: date) -> None:
    last = _last_event_date(record)
    if last is not None and on < last:
        raise ValidationError(
            f"provenance cannot run backwards: last event {last.isoformat()},"
            f" this one {on.isoformat()}"
        )


def open_record(
    store: Store,
    actor: str,
    *,
    code: str,
    piece_ref: str | int,
    title: str,
    technique: str = "",
    makers_mark: str = "",
    series_code: str = "",
    edition_number: int = 0,
    edition_size: int = 0,
    photos: int = 0,
    on: str | date | None = None,
    notes: str = "",
) -> dict[str, Any]:
    code = require_code(code, "provenance code")
    title = require_text(title, "piece title")
    opened = parse_date(on, "open date") if on else date.today()
    if photos < 0:
        raise ValidationError("photo count must not be negative")
    if edition_size or edition_number:
        if not series_code:
            raise ValidationError("editioned work needs a series code")
        require_range(edition_size, 1, 1000, "edition size")
        require_range(edition_number, 1, edition_size, "edition number")
    try:
        with store.write(actor, "provenance.open", "provenance", detail={"code": code}):
            piece = pieces.get_piece(store, piece_ref)
            if piece["status"] not in ("finished", "sold"):
                raise TransitionError(
                    f"piece {piece['code']} is {piece['status']};"
                    " provenance opens for finished or sold ware"
                )
            existing = store.one(
                "SELECT code FROM provenance_records WHERE piece_id = ?",
                (piece["id"],),
            )
            if existing is not None:
                raise ConflictError(
                    f"piece {piece['code']} already has provenance"
                    f" record {existing['code']}"
                )
            if series_code:
                clash = store.one(
                    "SELECT code FROM provenance_records"
                    " WHERE series_code = ? AND edition_number = ?",
                    (series_code, edition_number),
                )
                if clash is not None:
                    raise ConflictError(
                        f"edition {edition_number} of {series_code}"
                        f" is already record {clash['code']}"
                    )
            maker = members.get_member(store, int(piece["member_id"]))
            cursor = store.conn.execute(
                "INSERT INTO provenance_records (code, piece_id, maker_id,"
                " title, technique, makers_mark, series_code,"
                " edition_number, edition_size, photos, status,"
                " clay_snapshot, glaze_snapshot, form_snapshot,"
                " height_mm, diameter_mm, weight_grams, owner_name,"
                " owner_member_id, condition, opened_on, notes,"
                " created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?,"
                " 'draft', ?, ?, ?, ?, ?, ?, ?, ?, 'mint', ?, ?, ?)",
                (
                    code,
                    piece["id"],
                    maker["id"],
                    title,
                    technique.strip(),
                    makers_mark.strip(),
                    series_code.strip(),
                    edition_number,
                    edition_size,
                    photos,
                    piece["clay_code"],
                    piece["glaze_code"] or "",
                    piece["form"],
                    piece["height_mm"],
                    piece["diameter_mm"],
                    piece["weight_grams"],
                    maker["name"],
                    maker["id"],
                    opened.isoformat(),
                    notes.strip(),
                    now_iso(),
                ),
            )
            record_id = int(cursor.lastrowid or 0)
            _event(
                store,
                record_id,
                "opened",
                opened,
                to_owner=str(maker["name"]),
                condition="mint",
                detail=f"provenance opened for {piece['code']}",
            )
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"provenance code already exists: {code}"
        ) from exc
    return get_record(store, code)


def add_photos(
    store: Store, actor: str, ref: str | int, *, count: int
) -> dict[str, Any]:
    require_range(count, 1, 100, "photos to add")
    with store.write(actor, "provenance.photos", "provenance"):
        record = get_record(store, ref)
        if record["status"] == "revoked":
            raise TransitionError("a revoked certificate takes no new photos")
        store.conn.execute(
            "UPDATE provenance_records SET photos = photos + ? WHERE id = ?",
            (count, record["id"]),
        )
    return get_record(store, ref)


def issue_certificate(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    makers_mark: str = "",
    on: str | date | None = None,
) -> dict[str, Any]:
    issued = parse_date(on, "issue date") if on else date.today()
    with store.write(actor, "provenance.issue", "provenance"):
        record = get_record(store, ref)
        if record["status"] != "draft":
            raise TransitionError(
                f"only a draft certificate issues; this one is" f" {record['status']}"
            )
        mark = makers_mark.strip() or str(record["makers_mark"])
        if not mark:
            raise ValidationError("a certificate needs the maker's mark recorded")
        if int(record["photos"]) < MIN_PHOTOS:
            raise ValidationError(
                f"a certificate needs {MIN_PHOTOS} photographs on file;"
                f" {record['photos']} recorded"
            )
        _check_chronology(record, issued)
        cert_number = f"KLY-{issued.year}-{int(record['id']):04d}"
        store.conn.execute(
            "UPDATE provenance_records SET status = 'issued',"
            " cert_number = ?, issued_on = ?, makers_mark = ?"
            " WHERE id = ?",
            (cert_number, issued.isoformat(), mark, record["id"]),
        )
        _event(
            store,
            int(record["id"]),
            "issued",
            issued,
            to_owner=str(record["owner_name"]),
            detail=f"certificate {cert_number}",
        )
    return get_record(store, ref)


def _require_issued(record: dict[str, Any], action: str) -> None:
    if record["status"] != "issued":
        raise TransitionError(f"cannot {action} a {record['status']} certificate")


def transfer(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    kind: str,
    to_owner: str,
    from_owner: str = "",
    price_cents: int = 0,
    owner_member_ref: str | int = "",
    on: str | date | None = None,
    detail: str = "",
) -> dict[str, Any]:
    kind = require_choice(kind, TRANSFER_KINDS, "transfer kind")
    to_owner = require_text(to_owner, "new owner")
    moved = parse_date(on, "transfer date") if on else date.today()
    if kind in PRICED_KINDS and price_cents <= 0:
        raise ValidationError(f"a {kind} transfer needs a price")
    if kind not in PRICED_KINDS and price_cents:
        raise ValidationError(f"a {kind} does not carry a price")
    with store.write(actor, "provenance.transfer", "provenance"):
        record = get_record(store, ref)
        _require_issued(record, "transfer")
        if record["on_loan"]:
            raise TransitionError(
                f"piece {record['piece_code']} is on loan to"
                f" {record['loan_to']}; it must come back before"
                " it can change hands"
            )
        giver = from_owner.strip() or str(record["owner_name"])
        if giver != str(record["owner_name"]):
            raise ValidationError(
                f"chain gap: current owner is {record['owner_name']}," f" not {giver}"
            )
        if to_owner == giver:
            raise ValidationError("a transfer needs a different owner")
        _check_chronology(record, moved)
        owner_member_id = None
        if owner_member_ref != "":
            owner_member_id = int(members.get_member(store, owner_member_ref)["id"])
        _event(
            store,
            int(record["id"]),
            kind,
            moved,
            from_owner=giver,
            to_owner=to_owner,
            price_cents=price_cents,
            condition=str(record["condition"]),
            detail=detail.strip(),
        )
        store.conn.execute(
            "UPDATE provenance_records SET owner_name = ?,"
            " owner_member_id = ? WHERE id = ?",
            (to_owner, owner_member_id, record["id"]),
        )
    return get_record(store, ref)


def loan_out(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    venue: str,
    due_on: str | date,
    on: str | date | None = None,
    detail: str = "",
) -> dict[str, Any]:
    venue = require_text(venue, "loan venue")
    loaned = parse_date(on, "loan date") if on else date.today()
    due = parse_date(due_on, "loan due date")
    if due <= loaned:
        raise ValidationError("a loan must be due back after it leaves")
    with store.write(actor, "provenance.loan", "provenance"):
        record = get_record(store, ref)
        _require_issued(record, "loan")
        if record["on_loan"]:
            raise TransitionError(
                f"piece {record['piece_code']} is already on loan to"
                f" {record['loan_to']}"
            )
        _check_chronology(record, loaned)
        _event(
            store,
            int(record["id"]),
            "loaned",
            loaned,
            from_owner=str(record["owner_name"]),
            to_owner=venue,
            condition=str(record["condition"]),
            detail=detail.strip() or f"due back {due.isoformat()}",
        )
        store.conn.execute(
            "UPDATE provenance_records SET loan_to = ?, loan_due_on = ?,"
            " loaned_on = ? WHERE id = ?",
            (venue, due.isoformat(), loaned.isoformat(), record["id"]),
        )
    return get_record(store, ref)


def loan_return(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    condition: str = "",
    on: str | date | None = None,
    detail: str = "",
) -> dict[str, Any]:
    returned = parse_date(on, "return date") if on else date.today()
    if condition:
        condition = require_choice(condition, CONDITIONS, "condition")
    with store.write(actor, "provenance.loan_return", "provenance"):
        record = get_record(store, ref)
        _require_issued(record, "return")
        if not record["on_loan"]:
            raise TransitionError(f"piece {record['piece_code']} is not on loan")
        _check_chronology(record, returned)
        new_condition = condition or str(record["condition"])
        _event(
            store,
            int(record["id"]),
            "returned",
            returned,
            from_owner=str(record["loan_to"]),
            to_owner=str(record["owner_name"]),
            condition=new_condition,
            detail=detail.strip(),
        )
        store.conn.execute(
            "UPDATE provenance_records SET loan_to = '',"
            " loan_due_on = NULL, loaned_on = NULL, condition = ?"
            " WHERE id = ?",
            (new_condition, record["id"]),
        )
    return get_record(store, ref)


def appraise(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    appraiser: str,
    value_cents: int,
    on: str | date | None = None,
    note: str = "",
) -> dict[str, Any]:
    appraiser = require_text(appraiser, "appraiser")
    if value_cents <= 0:
        raise ValidationError("an appraisal value must be positive")
    appraised = parse_date(on, "appraisal date") if on else date.today()
    with store.write(actor, "provenance.appraise", "provenance"):
        record = get_record(store, ref)
        _require_issued(record, "appraise")
        _check_chronology(record, appraised)
        store.conn.execute(
            "INSERT INTO provenance_appraisals (record_id, appraiser,"
            " value_cents, appraised_on, note, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (
                record["id"],
                appraiser,
                value_cents,
                appraised.isoformat(),
                note.strip(),
                now_iso(),
            ),
        )
        _event(
            store,
            int(record["id"]),
            "appraised",
            appraised,
            price_cents=value_cents,
            detail=f"appraised by {appraiser}",
        )
    return get_record(store, ref)


def record_condition(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    kind: str,
    condition: str,
    on: str | date | None = None,
    detail: str = "",
) -> dict[str, Any]:
    kind = require_choice(kind, ("damaged", "restored"), "condition event")
    condition = require_choice(condition, CONDITIONS, "condition")
    noted = parse_date(on, "condition date") if on else date.today()
    with store.write(actor, "provenance.condition", "provenance"):
        record = get_record(store, ref)
        _require_issued(record, "record condition on")
        current = CONDITIONS.index(str(record["condition"]))
        new = CONDITIONS.index(condition)
        if kind == "damaged" and new <= current:
            raise ValidationError(
                f"damage must worsen the condition from" f" {record['condition']}"
            )
        if kind == "restored":
            if str(record["condition"]) not in ("fair", "damaged"):
                raise ValidationError(
                    "restoration follows recorded damage; condition is"
                    f" {record['condition']}"
                )
            if new >= current:
                raise ValidationError("restoration must improve the condition")
        _check_chronology(record, noted)
        _event(
            store,
            int(record["id"]),
            kind,
            noted,
            condition=condition,
            detail=detail.strip(),
        )
        store.conn.execute(
            "UPDATE provenance_records SET condition = ? WHERE id = ?",
            (condition, record["id"]),
        )
    return get_record(store, ref)


def reissue(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    reason: str,
    on: str | date | None = None,
) -> dict[str, Any]:
    reason = require_choice(reason, REISSUE_REASONS, "reissue reason")
    reissued = parse_date(on, "reissue date") if on else date.today()
    with store.write(actor, "provenance.reissue", "provenance"):
        record = get_record(store, ref)
        _require_issued(record, "reissue")
        _check_chronology(record, reissued)
        count = int(record["reissues"]) + 1
        base = str(record["cert_number"]).split("-R")[0]
        cert_number = f"{base}-R{count}"
        event_id = _event(
            store,
            int(record["id"]),
            "reissued",
            reissued,
            to_owner=str(record["owner_name"]),
            price_cents=REISSUE_FEE_CENTS,
            detail=f"paper {reason}; new certificate {cert_number}",
        )
        if record["owner_member_id"] is not None:
            invoice = billing.create_invoice(
                store, actor, member_ref=int(record["owner_member_id"])
            )
            billing.add_line(
                store,
                actor,
                invoice_id=int(invoice["id"]),
                description=(
                    f"Certificate reissue for {record['piece_code']}" f" ({reason})"
                ),
                amount_cents=REISSUE_FEE_CENTS,
                source_type="provenance_reissue",
                source_id=event_id,
            )
            billing.issue_invoice(store, actor, int(invoice["id"]), issued_on=reissued)
        store.conn.execute(
            "UPDATE provenance_records SET cert_number = ?,"
            " reissues = ? WHERE id = ?",
            (cert_number, count, record["id"]),
        )
    return get_record(store, ref)


def revoke(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    reason: str,
    on: str | date | None = None,
    detail: str = "",
) -> dict[str, Any]:
    reason = require_choice(reason, REVOKE_REASONS, "revoke reason")
    revoked = parse_date(on, "revoke date") if on else date.today()
    with store.write(actor, "provenance.revoke", "provenance"):
        record = get_record(store, ref)
        if record["status"] == "revoked":
            raise TransitionError("this certificate is already revoked")
        if record["on_loan"]:
            raise TransitionError(
                "a piece on loan cannot have its certificate revoked"
                " until it returns"
            )
        _check_chronology(record, revoked)
        _event(
            store,
            int(record["id"]),
            "revoked",
            revoked,
            detail=detail.strip() or reason,
        )
        store.conn.execute(
            "UPDATE provenance_records SET status = 'revoked',"
            " revoked_on = ?, revoke_reason = ? WHERE id = ?",
            (revoked.isoformat(), reason, record["id"]),
        )
    return get_record(store, ref)


def verify(store: Store, cert_number: str) -> dict[str, Any]:
    """Public check: is this certificate number real and live?"""
    cert_number = require_text(cert_number, "certificate number")
    row = store.one(
        "SELECT * FROM provenance_records WHERE cert_number = ?",
        (cert_number,),
    )
    if row is None:
        return {
            "cert_number": cert_number,
            "verdict": "unknown",
            "valid": False,
        }
    record = get_record(store, int(row["id"]))
    verdict = "valid" if record["status"] == "issued" else record["status"]
    return {
        "cert_number": cert_number,
        "verdict": verdict,
        "valid": record["status"] == "issued",
        "code": record["code"],
        "piece_code": record["piece_code"],
        "title": record["title"],
        "maker_code": record["maker_code"],
        "owner_name": record["owner_name"],
        "condition": record["condition"],
        "issued_on": record["issued_on"],
        "revoke_reason": record["revoke_reason"],
    }


def overdue_loans(
    store: Store, *, on: str | date | None = None
) -> list[dict[str, Any]]:
    report = parse_date(on, "report date") if on else date.today()
    out = []
    for record in list_records(store, status="issued"):
        if not record["on_loan"] or not record["loan_due_on"]:
            continue
        due = parse_date(str(record["loan_due_on"]))
        if due < report:
            out.append({**record, "days_overdue": (report - due).days})
    return out


def by_maker(store: Store) -> list[dict[str, Any]]:
    rows = store.all(
        "SELECT m.code AS maker_code, COUNT(*) AS records,"
        " SUM(CASE WHEN r.status = 'issued' THEN 1 ELSE 0 END) AS issued,"
        " SUM(CASE WHEN r.status = 'revoked' THEN 1 ELSE 0 END) AS revoked"
        " FROM provenance_records r JOIN members m ON m.id = r.maker_id"
        " GROUP BY m.code ORDER BY records DESC"
    )
    out = []
    for row in rows:
        records = [
            r
            for r in list_records(store, maker_ref=str(row["maker_code"]))
            if r["status"] == "issued"
        ]
        out.append(
            {
                **row,
                "insured_value_cents": sum(
                    int(r["insured_value_cents"]) for r in records
                ),
                "on_loan": sum(1 for r in records if r["on_loan"]),
            }
        )
    return out


def provenance_summary(store: Store, *, on: str | date | None = None) -> dict[str, Any]:
    report = parse_date(on, "report date") if on else date.today()
    records = list_records(store)
    by_status: dict[str, int] = {}
    for record in records:
        by_status[str(record["status"])] = by_status.get(str(record["status"]), 0) + 1
    issued = [r for r in records if r["status"] == "issued"]
    return {
        "records": len(records),
        "by_status": by_status,
        "on_loan": sum(1 for r in issued if r["on_loan"]),
        "overdue_loans": len(overdue_loans(store, on=report)),
        "insured_value_cents": sum(int(r["insured_value_cents"]) for r in issued),
        "transfers": sum(len(r["transfers"]) for r in records),
        "reissues": sum(int(r["reissues"]) for r in records),
    }
