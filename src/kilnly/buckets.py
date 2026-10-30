"""Glaze buckets: the wet glaze actually standing in the studio.

A recipe on paper is not the bucket members dip into. A bucket is
one mixed batch of an active glaze with a physical volume, a target
specific gravity (stored as integer thousandths, so 1.450 is 1450),
and a maintenance rhythm: it settles and must be sieved, water
evaporates and the gravity creeps up, flocculant or water brings it
back, and every dipped piece carries glaze away. The rules are the
glaze room's real ones:

- A bucket is mixed only from an active glaze, never fills past its
  capacity, and its gravity must stay physically plausible.
- Dipping requires a bisque-fired piece whose clay the glaze can
  mature on; food ware needs food-safety in practice. A dip draws
  volume down by coats and the piece's surface, and a bucket that
  has gone too thick, too thin, overdue for sieving, or contaminated
  refuses dips until it is put right.
- Water thins (gravity falls, volume rises); flocculant thickens
  the feel without adding volume. Adjustments must move gravity in
  the direction physics allows, so a typo cannot quietly corrupt
  the record.
- Contamination (a brush of another glaze, kiln wash flakes) takes
  the bucket out of service until it is cleared with a note, or
  retired. Retired buckets keep their history but accept nothing.
- Topping up mixes fresh glaze in: volume and gravity blend by
  volume-weighted average, exactly as the bucket itself would.

Every change is an append-only bucket event, so the bucket's whole
life — mixes, sieves, adjustments, dips — can be replayed.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from . import glazes, pieces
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
    PI,
    now_iso,
    parse_date,
    parse_decimal,
    require_choice,
    require_code,
    require_text,
    round_half_up_cents,
)

STATUSES = ("active", "contaminated", "retired")
EVENT_KINDS = (
    "mix",
    "sieve",
    "water",
    "flocculant",
    "dip",
    "top_up",
    "contaminate",
    "clear",
    "retire",
)
MIN_SG_MILLI = 1000
MAX_SG_MILLI = 2000
# How far gravity may drift from target before dipping is refused.
SG_TOLERANCE_MILLI = 60
DEFAULT_SIEVE_INTERVAL_DAYS = 14
LOW_VOLUME_FRACTION = 0.15


def parse_sg(value: float | int | str, field: str = "specific gravity") -> int:
    """Parse 1.45 (or an already-scaled 1450) into integer thousandths."""
    number = parse_decimal(value, field)
    scaled = number * 1000 if number < 10 else number
    if scaled != scaled.to_integral_value():
        raise ValidationError(f"{field} allows at most three decimal places")
    milli = int(scaled)
    if not MIN_SG_MILLI <= milli <= MAX_SG_MILLI:
        raise ValidationError(f"{field} must be between 1.000 and 2.000: {value!r}")
    return milli


def format_sg(milli: int) -> str:
    return f"{milli // 1000}.{milli % 1000:03d}"


def _event(
    store: Store,
    bucket_id: int,
    kind: str,
    *,
    on: date,
    volume_delta_ml: int = 0,
    sg_milli: int | None = None,
    piece_id: int | None = None,
    note: str = "",
) -> None:
    store.conn.execute(
        "INSERT INTO bucket_events (bucket_id, kind, volume_delta_ml,"
        " sg_milli, piece_id, note, on_date, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            bucket_id,
            kind,
            volume_delta_ml,
            sg_milli,
            piece_id,
            note,
            on.isoformat(),
            now_iso(),
        ),
    )


def add_bucket(
    store: Store,
    actor: str,
    *,
    code: str,
    glaze_ref: str | int,
    capacity_ml: int,
    volume_ml: int,
    target_sg: float | int | str = 1.45,
    sg: float | int | str | None = None,
    sieve_interval_days: int = DEFAULT_SIEVE_INTERVAL_DAYS,
    mixed_on: str | date | None = None,
    notes: str = "",
) -> dict[str, Any]:
    code = require_code(code, "bucket code")
    if capacity_ml <= 0:
        raise ValidationError("bucket capacity must be positive")
    if not 0 < volume_ml <= capacity_ml:
        raise ValidationError("mixed volume must fit inside the bucket")
    if sieve_interval_days < 1:
        raise ValidationError("sieve interval must be at least one day")
    target_milli = parse_sg(target_sg, "target specific gravity")
    sg_milli = parse_sg(sg) if sg is not None else target_milli
    mixed = parse_date(mixed_on, "mixed date") if mixed_on else date.today()
    try:
        with store.write(actor, "bucket.add", "bucket", detail={"code": code}):
            glaze = glazes.require_active(store, glaze_ref)
            cursor = store.conn.execute(
                "INSERT INTO glaze_buckets (code, glaze_id, status,"
                " capacity_ml, volume_ml, target_sg_milli, sg_milli,"
                " sieve_interval_days, mixed_on, last_sieved_on, notes,"
                " created_at) VALUES (?, ?, 'active', ?, ?, ?, ?, ?, ?,"
                " ?, ?, ?)",
                (
                    code,
                    glaze["id"],
                    capacity_ml,
                    volume_ml,
                    target_milli,
                    sg_milli,
                    sieve_interval_days,
                    mixed.isoformat(),
                    mixed.isoformat(),
                    notes.strip(),
                    now_iso(),
                ),
            )
            bucket_id = int(cursor.lastrowid or 0)
            _event(
                store,
                bucket_id,
                "mix",
                on=mixed,
                volume_delta_ml=volume_ml,
                sg_milli=sg_milli,
                note=notes.strip(),
            )
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"bucket code already exists: {code}"
        ) from exc
    return get_bucket(store, bucket_id)


def _decorate_bucket(
    row: dict[str, Any],
    glaze: dict[str, Any],
    events: list[dict[str, Any]],
    when: date,
) -> dict[str, Any]:
    last_sieved = parse_date(str(row["last_sieved_on"]))
    sieve_due = last_sieved + timedelta(days=int(row["sieve_interval_days"]))
    drift = int(row["sg_milli"]) - int(row["target_sg_milli"])
    dips = sum(1 for event in events if event["kind"] == "dip")
    return {
        **row,
        "glaze_code": glaze["code"],
        "glaze_name": glaze["name"],
        "food_safe": glaze["food_safe"],
        "sg": format_sg(int(row["sg_milli"])),
        "target_sg": format_sg(int(row["target_sg_milli"])),
        "sg_drift_milli": drift,
        "sg_verdict": _sg_verdict(drift),
        "sieve_due_on": sieve_due.isoformat(),
        "sieve_overdue": row["status"] == "active" and when > sieve_due,
        "low": int(row["volume_ml"]) <= int(row["capacity_ml"]) * LOW_VOLUME_FRACTION,
        "fill_percent": round(100 * int(row["volume_ml"]) / int(row["capacity_ml"]), 1),
        "dip_count": dips,
        "events": events,
    }


def _decorate_bucket_rows(
    store: Store,
    rows: list[dict[str, Any]],
    *,
    on: str | date | None = None,
) -> list[dict[str, Any]]:
    if not rows:
        return []
    glaze_rows = rows_by_id(store, "glazes", [int(row["glaze_id"]) for row in rows])
    when = parse_date(on, "report date") if on else date.today()
    events = grouped_rows(
        store,
        "bucket_events",
        "bucket_id",
        [int(row["id"]) for row in rows],
        frozenset({"bucket_id"}),
    )
    return [
        _decorate_bucket(
            row,
            glaze_rows[int(row["glaze_id"])],
            events[int(row["id"])],
            when,
        )
        for row in rows
    ]


def get_bucket(
    store: Store, ref: str | int, *, on: str | date | None = None
) -> dict[str, Any]:
    row = lookup_code_or_id(store, "glaze_buckets", ref)
    if row is None:
        raise NotFoundError(f"glaze bucket not found: {ref}")
    return _decorate_bucket_rows(store, [row], on=on)[0]


def _sg_verdict(drift_milli: int) -> str:
    if abs(drift_milli) <= SG_TOLERANCE_MILLI:
        return "in_range"
    return "too_thick" if drift_milli > 0 else "too_thin"


def list_buckets(
    store: Store,
    *,
    status: str = "",
    glaze_ref: str = "",
    on: str | date | None = None,
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, STATUSES, "bucket status"))
    if glaze_ref:
        clauses.append("glaze_id = ?")
        params.append(glazes.get_glaze(store, glaze_ref)["id"])
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM glaze_buckets{where} ORDER BY code",  # noqa: S608
        tuple(params),
    )
    return _decorate_bucket_rows(store, rows, on=on)


def _require_active(bucket: dict[str, Any], action: str) -> None:
    if bucket["status"] == "retired":
        raise TransitionError(f"bucket {bucket['code']} is retired; it cannot {action}")
    if bucket["status"] == "contaminated":
        raise TransitionError(
            f"bucket {bucket['code']} is contaminated; clear or retire"
            f" it before it can {action}"
        )


def sieve_bucket(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    sg: float | int | str | None = None,
    on: str | date | None = None,
    note: str = "",
) -> dict[str, Any]:
    """Sieve settled glaze back to uniform; optionally re-measure gravity."""
    when = parse_date(on, "sieve date") if on else date.today()
    sg_milli = parse_sg(sg) if sg is not None else None
    with store.write(actor, "bucket.sieve", "bucket"):
        bucket = get_bucket(store, ref, on=when)
        _require_active(bucket, "be sieved")
        if when < parse_date(str(bucket["last_sieved_on"])):
            raise ValidationError("sieve date is before the last sieve")
        store.conn.execute(
            "UPDATE glaze_buckets SET last_sieved_on = ?,"
            " sg_milli = COALESCE(?, sg_milli) WHERE id = ?",
            (when.isoformat(), sg_milli, bucket["id"]),
        )
        _event(
            store,
            int(bucket["id"]),
            "sieve",
            on=when,
            sg_milli=sg_milli,
            note=note.strip(),
        )
    return get_bucket(store, bucket["id"], on=when)


def adjust_bucket(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    kind: str,
    sg: float | int | str,
    water_ml: int = 0,
    on: str | date | None = None,
    note: str = "",
) -> dict[str, Any]:
    """Thin with water or flocculate; gravity must move the right way."""
    kind = require_choice(kind, ("water", "flocculant"), "adjustment kind")
    when = parse_date(on, "adjustment date") if on else date.today()
    new_milli = parse_sg(sg, "adjusted specific gravity")
    if kind == "water" and water_ml < 0:
        raise ValidationError("added water must not be negative")
    if kind == "flocculant" and water_ml:
        raise ValidationError("flocculant adds no volume; leave water at 0")
    with store.write(actor, f"bucket.{kind}", "bucket"):
        bucket = get_bucket(store, ref, on=when)
        _require_active(bucket, "be adjusted")
        old_milli = int(bucket["sg_milli"])
        if kind == "water" and new_milli > old_milli:
            raise CompatibilityError(
                "adding water cannot raise specific gravity"
                f" ({format_sg(old_milli)} -> {format_sg(new_milli)})"
            )
        if kind == "flocculant" and new_milli < old_milli:
            raise CompatibilityError(
                "flocculant cannot lower specific gravity"
                f" ({format_sg(old_milli)} -> {format_sg(new_milli)})"
            )
        new_volume = int(bucket["volume_ml"]) + water_ml
        if new_volume > int(bucket["capacity_ml"]):
            raise ConflictError(
                f"bucket {bucket['code']} holds"
                f" {bucket['capacity_ml']} ml; {new_volume} ml overflows"
            )
        store.conn.execute(
            "UPDATE glaze_buckets SET volume_ml = ?, sg_milli = ?" " WHERE id = ?",
            (new_volume, new_milli, bucket["id"]),
        )
        _event(
            store,
            int(bucket["id"]),
            kind,
            on=when,
            volume_delta_ml=water_ml,
            sg_milli=new_milli,
            note=note.strip(),
        )
    return get_bucket(store, bucket["id"], on=when)


def top_up_bucket(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    volume_ml: int,
    sg: float | int | str | None = None,
    on: str | date | None = None,
    note: str = "",
) -> dict[str, Any]:
    """Mix fresh glaze in; gravity blends by volume-weighted average."""
    if volume_ml <= 0:
        raise ValidationError("top-up volume must be positive")
    when = parse_date(on, "top-up date") if on else date.today()
    with store.write(actor, "bucket.top_up", "bucket"):
        bucket = get_bucket(store, ref, on=when)
        _require_active(bucket, "be topped up")
        fresh_milli = (
            parse_sg(sg, "fresh glaze gravity")
            if sg is not None
            else int(bucket["target_sg_milli"])
        )
        old_volume = int(bucket["volume_ml"])
        new_volume = old_volume + volume_ml
        if new_volume > int(bucket["capacity_ml"]):
            raise ConflictError(
                f"bucket {bucket['code']} holds"
                f" {bucket['capacity_ml']} ml; {new_volume} ml overflows"
            )
        blended = round(
            (old_volume * int(bucket["sg_milli"]) + volume_ml * fresh_milli)
            / new_volume
        )
        store.conn.execute(
            "UPDATE glaze_buckets SET volume_ml = ?, sg_milli = ?" " WHERE id = ?",
            (new_volume, blended, bucket["id"]),
        )
        _event(
            store,
            int(bucket["id"]),
            "top_up",
            on=when,
            volume_delta_ml=volume_ml,
            sg_milli=blended,
            note=note.strip(),
        )
    return get_bucket(store, bucket["id"], on=when)


def dip_volume_ml(piece: dict[str, Any], coats: int) -> int:
    """Glaze carried away by one dip, from the piece's rough surface.

    Surface is approximated as a cylinder (side plus top) from the
    recorded height and diameter; each coat lays down roughly
    0.4 ml per 100 cm2 of bisque, which drinks the water fast.
    """
    diameter_cm = Decimal(int(piece["diameter_mm"])) / 10
    height_cm = Decimal(int(piece["height_mm"])) / 10
    surface_cm2 = PI * diameter_cm * height_cm + PI * (diameter_cm / 2) ** 2
    return max(1, round_half_up_cents(surface_cm2 * Decimal("0.004") * coats))


def dip_piece(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    piece_ref: str | int,
    coats: int = 1,
    on: str | date | None = None,
    note: str = "",
) -> dict[str, Any]:
    """Dip a bisque-fired piece, drawing the bucket down by its surface."""
    if not 1 <= coats <= 5:
        raise ValidationError("coats must be between 1 and 5")
    when = parse_date(on, "dip date") if on else date.today()
    with store.write(actor, "bucket.dip", "bucket"):
        bucket = get_bucket(store, ref, on=when)
        _require_active(bucket, "be dipped into")
        if bucket["sieve_overdue"]:
            raise TransitionError(
                f"bucket {bucket['code']} was due a sieve on"
                f" {bucket['sieve_due_on']}; sieve before dipping"
            )
        if bucket["sg_verdict"] != "in_range":
            raise CompatibilityError(
                f"bucket {bucket['code']} is {bucket['sg_verdict']}"
                f" (gravity {bucket['sg']} against target"
                f" {bucket['target_sg']}); adjust before dipping"
            )
        piece = pieces.get_piece(store, piece_ref)
        if piece["status"] != "bisque_fired":
            raise TransitionError(
                f"piece {piece['code']} is {piece['status']}; only"
                " bisque-fired ware is dipped"
            )
        verdict = glazes.require_compatible(
            store, int(bucket["glaze_id"]), int(piece["clay_id"])
        )
        if piece["food_ware"] and not verdict["food_safe_in_practice"]:
            raise CompatibilityError(
                f"piece {piece['code']} is food ware but glaze"
                f" {bucket['glaze_code']} is not food-safe in practice"
                " on its clay"
            )
        used = dip_volume_ml(piece, coats)
        if used > int(bucket["volume_ml"]):
            raise ConflictError(
                f"bucket {bucket['code']} holds {bucket['volume_ml']} ml;"
                f" this dip needs about {used} ml"
            )
        store.conn.execute(
            "UPDATE glaze_buckets SET volume_ml = volume_ml - ?" " WHERE id = ?",
            (used, bucket["id"]),
        )
        _event(
            store,
            int(bucket["id"]),
            "dip",
            on=when,
            volume_delta_ml=-used,
            sg_milli=int(bucket["sg_milli"]),
            piece_id=int(piece["id"]),
            note=note.strip() or f"{coats} coat(s) on {piece['code']}",
        )
    result = get_bucket(store, bucket["id"], on=when)
    result["dipped_piece_code"] = piece["code"]
    result["dip_volume_ml"] = used
    result["coats"] = coats
    return result


def contaminate_bucket(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    note: str,
    on: str | date | None = None,
) -> dict[str, Any]:
    note = require_text(note, "contamination note")
    when = parse_date(on, "date") if on else date.today()
    with store.write(actor, "bucket.contaminate", "bucket"):
        bucket = get_bucket(store, ref, on=when)
        if bucket["status"] != "active":
            raise TransitionError(f"bucket {bucket['code']} is {bucket['status']}")
        store.conn.execute(
            "UPDATE glaze_buckets SET status = 'contaminated' WHERE id = ?",
            (bucket["id"],),
        )
        _event(store, int(bucket["id"]), "contaminate", on=when, note=note)
    return get_bucket(store, bucket["id"], on=when)


def clear_bucket(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    note: str,
    on: str | date | None = None,
) -> dict[str, Any]:
    """Return a contaminated bucket to service after sieving it clean."""
    note = require_text(note, "clearance note")
    when = parse_date(on, "date") if on else date.today()
    with store.write(actor, "bucket.clear", "bucket"):
        bucket = get_bucket(store, ref, on=when)
        if bucket["status"] != "contaminated":
            raise TransitionError(
                f"bucket {bucket['code']} is {bucket['status']}; only a"
                " contaminated bucket is cleared"
            )
        store.conn.execute(
            "UPDATE glaze_buckets SET status = 'active',"
            " last_sieved_on = ? WHERE id = ?",
            (when.isoformat(), bucket["id"]),
        )
        _event(store, int(bucket["id"]), "clear", on=when, note=note)
    return get_bucket(store, bucket["id"], on=when)


def retire_bucket(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    note: str = "",
    on: str | date | None = None,
) -> dict[str, Any]:
    when = parse_date(on, "date") if on else date.today()
    with store.write(actor, "bucket.retire", "bucket"):
        bucket = get_bucket(store, ref, on=when)
        if bucket["status"] == "retired":
            raise TransitionError(f"bucket {bucket['code']} is already retired")
        store.conn.execute(
            "UPDATE glaze_buckets SET status = 'retired' WHERE id = ?",
            (bucket["id"],),
        )
        _event(store, int(bucket["id"]), "retire", on=when, note=note.strip())
    return get_bucket(store, bucket["id"], on=when)


def bucket_attention(
    store: Store, *, on: str | date | None = None
) -> list[dict[str, Any]]:
    """Active buckets needing work: sieve overdue, gravity off, low."""
    when = parse_date(on, "report date") if on else date.today()
    rows: list[dict[str, Any]] = []
    for bucket in list_buckets(store, status="active", on=when):
        reasons: list[str] = []
        if bucket["sieve_overdue"]:
            reasons.append(f"sieve overdue since {bucket['sieve_due_on']}")
        if bucket["sg_verdict"] != "in_range":
            reasons.append(
                f"gravity {bucket['sg']} is {bucket['sg_verdict']}"
                f" against target {bucket['target_sg']}"
            )
        if bucket["low"]:
            reasons.append(
                f"only {bucket['volume_ml']} ml left"
                f" ({bucket['fill_percent']}% full)"
            )
        if reasons:
            rows.append(
                {
                    "bucket_code": bucket["code"],
                    "glaze_code": bucket["glaze_code"],
                    "reasons": reasons,
                }
            )
    contaminated = list_buckets(store, status="contaminated", on=when)
    for bucket in contaminated:
        rows.append(
            {
                "bucket_code": bucket["code"],
                "glaze_code": bucket["glaze_code"],
                "reasons": ["contaminated; clear or retire"],
            }
        )
    return rows


def bucket_summary(store: Store, *, on: str | date | None = None) -> dict[str, Any]:
    when = parse_date(on, "report date") if on else date.today()
    buckets = list_buckets(store, on=when)
    by_status: dict[str, int] = {}
    for bucket in buckets:
        by_status[str(bucket["status"])] = by_status.get(str(bucket["status"]), 0) + 1
    active = [b for b in buckets if b["status"] == "active"]
    return {
        "buckets": len(buckets),
        "by_status": by_status,
        "active_volume_ml": sum(int(b["volume_ml"]) for b in active),
        "total_dips": sum(int(b["dip_count"]) for b in buckets),
        "needing_attention": len(bucket_attention(store, on=when)),
        "glazes_with_buckets": len({b["glaze_code"] for b in active}),
    }


def bucket_forecast(
    store: Store,
    *,
    on: str | date | None = None,
    window_days: int = 28,
) -> list[dict[str, Any]]:
    """When each active bucket runs dry at its recent dip rate.

    Consumption is measured, not guessed: dip events carry the exact
    millilitres each piece carried away, so the forecast divides the
    volume dipped inside the window by the window length. A bucket
    with no dips in the window reports ``no_recent_use`` rather than
    a fantasy date, and one mixed inside the window is measured from
    its mix date so a new bucket is not diluted by days it did not
    exist. Verdicts: ``reorder`` under two weeks of glaze left,
    ``watch`` under six, otherwise ``ok``. Sorted soonest-empty
    first, with no-data buckets last.
    """
    if not 1 <= window_days <= 365:
        raise ValidationError("forecast window must be 1-365 days")
    when = parse_date(on, "report date") if on else date.today()
    window_start = when - timedelta(days=window_days - 1)
    rows = store.all(
        "SELECT b.*, g.code AS glaze_code FROM glaze_buckets b"
        " JOIN glazes g ON g.id = b.glaze_id"
        " WHERE b.status = 'active' ORDER BY b.code"
    )
    usage: dict[int, dict[str, Any]] = {}
    if rows:
        marks = ", ".join("?" for _ in rows)
        for event in store.all(
            "SELECT bucket_id, COUNT(*) AS dips,"  # noqa: S608
            " COALESCE(SUM(-volume_delta_ml), 0) AS used_ml"
            " FROM bucket_events WHERE kind = 'dip'"
            f" AND bucket_id IN ({marks})"  # noqa: S608
            " AND on_date BETWEEN ? AND ? GROUP BY bucket_id",
            (
                *[int(row["id"]) for row in rows],
                window_start.isoformat(),
                when.isoformat(),
            ),
        ):
            usage[int(event["bucket_id"])] = event
    forecast = []
    for row in rows:
        mixed = parse_date(str(row["mixed_on"]))
        measured_from = max(window_start, mixed)
        measured_days = max(1, (when - measured_from).days + 1)
        event = usage.get(int(row["id"]), {})
        dips = int(event.get("dips") or 0)
        used_ml = int(event.get("used_ml") or 0)
        volume = int(row["volume_ml"])
        capacity = int(row["capacity_ml"])
        if dips == 0 or used_ml == 0:
            forecast.append(
                {
                    "bucket_code": row["code"],
                    "glaze_code": row["glaze_code"],
                    "volume_ml": volume,
                    "capacity_ml": capacity,
                    "window_days": window_days,
                    "dips_in_window": 0,
                    "used_ml_in_window": 0,
                    "ml_per_day": 0.0,
                    "avg_dip_ml": None,
                    "dips_left": None,
                    "days_left": None,
                    "empty_on": None,
                    "top_up_ml": capacity - volume,
                    "verdict": "no_recent_use",
                }
            )
            continue
        ml_per_day = used_ml / measured_days
        days_left = int(volume / ml_per_day) if ml_per_day else None
        avg_dip = used_ml / dips
        if days_left is not None and days_left < 14:
            verdict = "reorder"
        elif days_left is not None and days_left < 42:
            verdict = "watch"
        else:
            verdict = "ok"
        forecast.append(
            {
                "bucket_code": row["code"],
                "glaze_code": row["glaze_code"],
                "volume_ml": volume,
                "capacity_ml": capacity,
                "window_days": window_days,
                "dips_in_window": dips,
                "used_ml_in_window": used_ml,
                "ml_per_day": round(ml_per_day, 1),
                "avg_dip_ml": round(avg_dip, 1),
                "dips_left": int(volume / avg_dip) if avg_dip else None,
                "days_left": days_left,
                "empty_on": (
                    (when + timedelta(days=days_left)).isoformat()
                    if days_left is not None
                    else None
                ),
                "top_up_ml": capacity - volume,
                "verdict": verdict,
            }
        )
    forecast.sort(
        key=lambda row: (
            row["days_left"] is None,
            int(row["days_left"] or 0),
            str(row["bucket_code"]),
        )
    )
    return forecast
