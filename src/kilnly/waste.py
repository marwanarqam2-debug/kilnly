"""Glaze waste and chemical disposal compliance.

What goes down the drain matters. Lead and cadmium glaze sludge,
corrosive washings and silica slurry are not studio rubbish; they
accumulate in labelled drums and leave with a licensed hauler
under a manifest, and the record has to prove it:

- A drum is declared by hazard class with a capacity and an
  accumulation clock: toxic classes must be gone within ninety
  days of the first addition, the rest within a hundred and
  eighty. Toxic and corrosive drums live in the chemical store,
  like the chemicals they came from.
- Additions name their source — a registered chemical, a glaze, a
  member's bench — and are checked for compatibility: a toxic
  chemical never goes into the silica drum, flammables and
  oxidizers never go into a glaze drum at all, and a drum never
  takes more than its capacity. Fill level is always derived
  from the additions, never asserted.
- Drums are inspected on an interval; a failed inspection
  quarantines the drum (no additions, no sealing, no pickup)
  until a passing inspection clears it. Sealing needs waste in
  the drum and a note if it is sealed less than half full, since
  haulers charge by the drum.
- A pickup manifest names the hauler and their licence, takes
  only sealed drums, and segregates hazard classes that must not
  travel together. Collection is gated on the chemical-store
  safety check: once the studio records those checks, a failed
  or overdue latest check blocks the pickup. Disposal needs the
  certificate reference, dated after collection.
- Manifest cost allocates across drums by fill volume in exact
  cents, and from drums to the members whose additions filled
  them, so disposal cost lands where the waste came from.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from typing import Any

from . import glazes, members, safety
from .errors import (
    CompatibilityError,
    ConflictError,
    NotFoundError,
    TransitionError,
    ValidationError,
    conflict_or_validation,
)
from .maintenance import AREAS
from .store import Store, grouped_rows, lookup_code_or_id, rows_by_id
from .values import now_iso, parse_date, require_choice, require_code, require_text

HAZARD_CLASSES = (
    "lead_glaze",
    "cadmium_glaze",
    "toxic_glaze",
    "corrosive",
    "silica_slurry",
    "contaminated_clay",
    "general",
)
DRUM_STATUSES = (
    "filling",
    "sealed",
    "quarantined",
    "collected",
    "disposed",
)
MANIFEST_STATUSES = ("draft", "scheduled", "collected", "disposed", "cancelled")
# Days from first addition to pickup, by hazard class.
ACCUMULATION_DAYS = {
    "lead_glaze": 90,
    "cadmium_glaze": 90,
    "toxic_glaze": 90,
    "corrosive": 90,
    "silica_slurry": 180,
    "contaminated_clay": 180,
    "general": 180,
}
# Which drum classes a registered chemical hazard may enter.
_CHEMICAL_DRUMS = {
    "toxic": ("lead_glaze", "cadmium_glaze", "toxic_glaze"),
    "corrosive": ("corrosive",),
    "silica": ("silica_slurry", "contaminated_clay"),
    "none": HAZARD_CLASSES,
    "flammable": (),
    "oxidizer": (),
}
# Classes that may share a manifest load.
_MANIFEST_GROUPS = (
    ("lead_glaze", "cadmium_glaze", "toxic_glaze"),
    ("corrosive",),
    ("silica_slurry", "contaminated_clay", "general"),
)
FILL_ALERT_TENTHS = 900  # 90.0% full


def _manifest_group(hazard_class: str) -> int:
    for index, group in enumerate(_MANIFEST_GROUPS):
        if hazard_class in group:
            return index
    raise ValidationError(f"unknown hazard class: {hazard_class}")  # pragma: no cover


def parse_litres(value: str | int | float, field: str = "volume") -> int:
    """Parse litres with at most one decimal into tenths of a litre."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValidationError(
            f"{field} must be a number of litres: {value!r}"
        ) from None
    tenths = round(number * 10)
    if abs(number * 10 - tenths) > 1e-6:
        raise ValidationError(f"{field} allows at most one decimal place")
    return tenths


def format_litres(tenths: int) -> str:
    return f"{tenths // 10}.{abs(tenths) % 10}L"


def _decorate_drum(
    row: dict[str, Any],
    additions: list[dict[str, Any]],
    manifest_code: Any,
) -> dict[str, Any]:
    fill = sum(int(a["volume_tenths"]) for a in additions)
    capacity = int(row["capacity_tenths"])
    deadline = None
    if row["first_added_on"]:
        deadline = parse_date(str(row["first_added_on"])) + timedelta(
            days=ACCUMULATION_DAYS[str(row["hazard_class"])]
        )
    inspection_due = None
    if row["last_inspected_on"] and row["inspection_interval_days"]:
        inspection_due = parse_date(str(row["last_inspected_on"])) + timedelta(
            days=int(row["inspection_interval_days"])
        )
    return {
        **row,
        "additions": additions,
        "fill_tenths": fill,
        "fill": format_litres(fill),
        "capacity": format_litres(capacity),
        "fill_percent_tenths": fill * 1000 // capacity if capacity else 0,
        "pickup_deadline_on": deadline.isoformat() if deadline else None,
        "inspection_due_on": (inspection_due.isoformat() if inspection_due else None),
        "manifest_code": manifest_code,
    }


def _decorate_drums(store: Store, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    ids = [int(row["id"]) for row in rows]
    raw_additions = grouped_rows(
        store, "waste_additions", "drum_id", ids, frozenset({"drum_id"})
    )
    # _additions ordered by added_on, id; grouped_rows orders by id.
    additions = {
        drum_id: sorted(
            drum_additions,
            key=lambda a: (str(a["added_on"] or ""), int(a["id"])),
        )
        for drum_id, drum_additions in raw_additions.items()
    }
    flat = [a for drum_additions in additions.values() for a in drum_additions]
    member_rows = rows_by_id(
        store,
        "members",
        [int(a["member_id"]) for a in flat if a["member_id"] is not None],
    )
    chemical_rows = rows_by_id(
        store,
        "chemical_register",
        [int(a["chemical_id"]) for a in flat if a["chemical_id"] is not None],
    )
    glaze_rows = rows_by_id(
        store,
        "glazes",
        [int(a["glaze_id"]) for a in flat if a["glaze_id"] is not None],
    )
    for addition in flat:
        addition["member_code"] = (
            member_rows[int(addition["member_id"])]["code"]
            if addition["member_id"] is not None
            else None
        )
        addition["chemical_code"] = (
            chemical_rows[int(addition["chemical_id"])]["code"]
            if addition["chemical_id"] is not None
            else None
        )
        addition["glaze_code"] = (
            glaze_rows[int(addition["glaze_id"])]["code"]
            if addition["glaze_id"] is not None
            else None
        )
    manifest_codes: dict[int, Any] = {}
    if ids:
        marks = ", ".join("?" for _ in ids)
        for link in store.all(
            "SELECT md.drum_id AS drum_id, m.code AS code"  # noqa: S608
            " FROM waste_manifest_drums md"
            " JOIN waste_manifests m ON m.id = md.manifest_id"
            f" WHERE md.drum_id IN ({marks}) AND m.status != 'cancelled'"
            " ORDER BY md.id DESC",
            tuple(ids),
        ):
            # Latest link first, as the per-drum LIMIT 1 query picked.
            manifest_codes.setdefault(int(link["drum_id"]), link["code"])
    return [
        _decorate_drum(
            row,
            additions[int(row["id"])],
            manifest_codes.get(int(row["id"])),
        )
        for row in rows
    ]


def get_drum(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "waste_drums", ref)
    if row is None:
        raise NotFoundError(f"waste drum not found: {ref}")
    return _decorate_drums(store, [row])[0]


def list_drums(
    store: Store, *, status: str = "", hazard_class: str = ""
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, DRUM_STATUSES, "drum status"))
    if hazard_class:
        clauses.append("hazard_class = ?")
        params.append(require_choice(hazard_class, HAZARD_CLASSES, "hazard class"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM waste_drums{where} ORDER BY opened_on, id",  # noqa: S608
        tuple(params),
    )
    return _decorate_drums(store, rows)


def add_drum(
    store: Store,
    actor: str,
    *,
    code: str,
    hazard_class: str,
    capacity_litres: str | int | float = 60,
    location: str = "chemical_store",
    opened_on: str | date | None = None,
    inspection_interval_days: int = 30,
    notes: str = "",
) -> dict[str, Any]:
    code = require_code(code, "drum code")
    hazard_class = require_choice(hazard_class, HAZARD_CLASSES, "hazard class")
    location = require_choice(location, AREAS, "drum location")
    capacity = parse_litres(capacity_litres, "drum capacity")
    if capacity <= 0:
        raise ValidationError("drum capacity must be positive")
    if inspection_interval_days < 0:
        raise ValidationError("inspection interval must not be negative")
    if hazard_class in ("lead_glaze", "cadmium_glaze", "toxic_glaze", "corrosive"):
        if location != "chemical_store":
            raise ValidationError(
                f"a {hazard_class} drum lives in the chemical_store," f" not {location}"
            )
    if location == "kiln_room":
        raise ValidationError("waste drums are never stored in the kiln_room")
    opened = parse_date(opened_on, "opened date") if opened_on else date.today()
    try:
        with store.write(actor, "waste.drum_add", "waste_drum", detail={"code": code}):
            cursor = store.conn.execute(
                "INSERT INTO waste_drums (code, hazard_class, status,"
                " capacity_tenths, location, opened_on, last_inspected_on,"
                " inspection_interval_days, notes, created_at)"
                " VALUES (?, ?, 'filling', ?, ?, ?, ?, ?, ?, ?)",
                (
                    code,
                    hazard_class,
                    capacity,
                    location,
                    opened.isoformat(),
                    opened.isoformat(),
                    inspection_interval_days,
                    notes.strip(),
                    now_iso(),
                ),
            )
            drum_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(exc, f"drum code already exists: {code}") from exc
    return get_drum(store, drum_id)


def add_waste(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    volume_litres: str | int | float,
    description: str = "",
    chemical_ref: str = "",
    glaze_ref: str = "",
    member_ref: str = "",
    on: str | date | None = None,
) -> dict[str, Any]:
    volume = parse_litres(volume_litres, "waste volume")
    if volume <= 0:
        raise ValidationError("waste volume must be positive")
    when = parse_date(on, "added date") if on else date.today()
    with store.write(actor, "waste.add", "waste_drum"):
        drum = get_drum(store, ref)
        if drum["status"] != "filling":
            raise TransitionError(
                f"drum {drum['code']} is {drum['status']}; waste only"
                " goes into a filling drum"
            )
        if when < parse_date(str(drum["opened_on"])):
            raise ValidationError("addition date is before the drum opened")
        chemical_id = None
        if chemical_ref:
            chemical = safety.get_chemical(store, chemical_ref)
            chemical_id = int(chemical["id"])
            allowed = _CHEMICAL_DRUMS[str(chemical["hazard"])]
            if not allowed:
                raise CompatibilityError(
                    f"{chemical['code']} is {chemical['hazard']}; it never"
                    " goes into a glaze waste drum — separate disposal"
                )
            if drum["hazard_class"] not in allowed:
                raise CompatibilityError(
                    f"{chemical['code']} is a {chemical['hazard']} chemical;"
                    f" it belongs in a {'/'.join(allowed)} drum, not"
                    f" {drum['hazard_class']}"
                )
            if chemical["status"] == "quarantined":
                raise TransitionError(
                    f"chemical {chemical['code']} is quarantined; its"
                    " waste waits until the quarantine clears"
                )
        glaze_id = None
        if glaze_ref:
            glaze = glazes.get_glaze(store, glaze_ref)
            glaze_id = int(glaze["id"])
            if not glaze["food_safe"] and drum["hazard_class"] in (
                "silica_slurry",
                "contaminated_clay",
                "general",
            ):
                raise CompatibilityError(
                    f"glaze {glaze['code']} is not food-safe; its sludge"
                    " belongs in a toxic_glaze drum, not"
                    f" {drum['hazard_class']}"
                )
        if not description.strip() and not chemical_ref and not glaze_ref:
            raise ValidationError(
                "an addition names its source: a description, a" " chemical or a glaze"
            )
        member_id = (
            int(members.require_active(store, member_ref)["id"]) if member_ref else None
        )
        if int(drum["fill_tenths"]) + volume > int(drum["capacity_tenths"]):
            raise ConflictError(
                f"drum {drum['code']} holds {drum['capacity']} and"
                f" already has {drum['fill']}; {format_litres(volume)}"
                " more does not fit — seal it and open a new drum"
            )
        store.conn.execute(
            "INSERT INTO waste_additions (drum_id, chemical_id, glaze_id,"
            " member_id, description, volume_tenths, added_on, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                drum["id"],
                chemical_id,
                glaze_id,
                member_id,
                description.strip(),
                volume,
                when.isoformat(),
                now_iso(),
            ),
        )
        if not drum["first_added_on"]:
            store.conn.execute(
                "UPDATE waste_drums SET first_added_on = ? WHERE id = ?",
                (when.isoformat(), drum["id"]),
            )
    return get_drum(store, int(drum["id"]))


def inspect_drum(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    result: str = "pass",
    on: str | date | None = None,
    note: str = "",
) -> dict[str, Any]:
    result = require_choice(result, ("pass", "fail"), "inspection result")
    if result == "fail" and not note.strip():
        raise ValidationError("a failed drum inspection needs a note")
    when = parse_date(on, "inspection date") if on else date.today()
    with store.write(actor, "waste.inspect", "waste_drum"):
        drum = get_drum(store, ref)
        if drum["status"] in ("collected", "disposed"):
            raise TransitionError(
                f"drum {drum['code']} is {drum['status']}; it has left" " the studio"
            )
        store.conn.execute(
            "INSERT INTO waste_inspections (drum_id, result, inspected_on,"
            " note, created_at) VALUES (?, ?, ?, ?, ?)",
            (drum["id"], result, when.isoformat(), note.strip(), now_iso()),
        )
        if result == "fail":
            store.conn.execute(
                "UPDATE waste_drums SET status = 'quarantined',"
                " status_before_quarantine = ?, last_inspected_on = ?,"
                " notes = ? WHERE id = ?",
                (
                    drum["status"]
                    if drum["status"] != "quarantined"
                    else drum["status_before_quarantine"],
                    when.isoformat(),
                    note.strip(),
                    drum["id"],
                ),
            )
        else:
            restored = (
                str(drum["status_before_quarantine"] or "filling")
                if drum["status"] == "quarantined"
                else str(drum["status"])
            )
            store.conn.execute(
                "UPDATE waste_drums SET status = ?,"
                " status_before_quarantine = NULL, last_inspected_on = ?"
                " WHERE id = ?",
                (restored, when.isoformat(), drum["id"]),
            )
    return get_drum(store, int(drum["id"]))


def seal_drum(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    on: str | date | None = None,
    note: str = "",
) -> dict[str, Any]:
    when = parse_date(on, "sealed date") if on else date.today()
    with store.write(actor, "waste.seal", "waste_drum"):
        drum = get_drum(store, ref)
        if drum["status"] != "filling":
            raise TransitionError(
                f"drum {drum['code']} is {drum['status']}; only a" " filling drum seals"
            )
        if int(drum["fill_tenths"]) <= 0:
            raise TransitionError(
                f"drum {drum['code']} is empty; there is nothing to seal"
            )
        if int(drum["fill_percent_tenths"]) < 500 and not note.strip():
            raise ValidationError(
                f"drum {drum['code']} is only {drum['fill']} of"
                f" {drum['capacity']}; sealing it less than half full"
                " needs a note, since haulers charge by the drum"
            )
        store.conn.execute(
            "UPDATE waste_drums SET status = 'sealed', sealed_on = ?,"
            " notes = ? WHERE id = ?",
            (when.isoformat(), note.strip() or str(drum["notes"]), drum["id"]),
        )
    return get_drum(store, int(drum["id"]))


# --------------------------------------------------------------- manifests


def _decorate_manifest(
    row: dict[str, Any], drums: list[dict[str, Any]]
) -> dict[str, Any]:
    return {
        **row,
        "drums": drums,
        "drum_count": len(drums),
        "total_fill_tenths": sum(int(d["fill_tenths"]) for d in drums),
        "allocated_cents": sum(int(d["allocated_cents"] or 0) for d in drums),
    }


def _decorate_manifests(
    store: Store, rows: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    ids = [int(row["id"]) for row in rows]
    links = grouped_rows(
        store,
        "waste_manifest_drums",
        "manifest_id",
        ids,
        frozenset({"manifest_id"}),
    )
    drum_ids = [
        int(link["drum_id"])
        for manifest_links in links.values()
        for link in manifest_links
    ]
    drum_rows = rows_by_id(store, "waste_drums", drum_ids)
    decorated = {
        int(drum["id"]): drum
        for drum in _decorate_drums(store, list(drum_rows.values()))
    }

    def decorate_link(link: dict[str, Any]) -> dict[str, Any]:
        drum = decorated[int(link["drum_id"])]
        return {
            **link,
            **{
                k: drum[k]
                for k in (
                    "code",
                    "hazard_class",
                    "status",
                    "fill_tenths",
                    "fill",
                    "pickup_deadline_on",
                )
            },
        }

    return [
        _decorate_manifest(
            row,
            [decorate_link(link) for link in links[int(row["id"])]],
        )
        for row in rows
    ]


def get_manifest(store: Store, ref: str | int) -> dict[str, Any]:
    row = lookup_code_or_id(store, "waste_manifests", ref)
    if row is None:
        raise NotFoundError(f"waste manifest not found: {ref}")
    return _decorate_manifests(store, [row])[0]


def list_manifests(store: Store, *, status: str = "") -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(require_choice(status, MANIFEST_STATUSES, "manifest status"))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = store.all(
        f"SELECT * FROM waste_manifests{where}"  # noqa: S608
        " ORDER BY scheduled_on, id",
        tuple(params),
    )
    return _decorate_manifests(store, rows)


def create_manifest(
    store: Store,
    actor: str,
    *,
    code: str,
    hauler: str,
    licence: str,
    scheduled_on: str | date | None = None,
    cost_cents: int = 0,
    notes: str = "",
) -> dict[str, Any]:
    code = require_code(code, "manifest code")
    hauler = require_text(hauler, "hauler name")
    licence = require_text(licence, "hauler licence")
    if cost_cents < 0:
        raise ValidationError("manifest cost must not be negative")
    scheduled = (
        parse_date(scheduled_on, "scheduled date") if scheduled_on else date.today()
    )
    try:
        with store.write(
            actor,
            "waste.manifest_create",
            "waste_manifest",
            detail={"code": code},
        ):
            cursor = store.conn.execute(
                "INSERT INTO waste_manifests (code, hauler, licence, status,"
                " scheduled_on, cost_cents, notes, created_at)"
                " VALUES (?, ?, ?, 'draft', ?, ?, ?, ?)",
                (
                    code,
                    hauler,
                    licence,
                    scheduled.isoformat(),
                    cost_cents,
                    notes.strip(),
                    now_iso(),
                ),
            )
            manifest_id = int(cursor.lastrowid or 0)
    except sqlite3.IntegrityError as exc:
        raise conflict_or_validation(
            exc, f"manifest code already exists: {code}"
        ) from exc
    return get_manifest(store, manifest_id)


def add_drum_to_manifest(
    store: Store, actor: str, ref: str | int, *, drum_ref: str | int
) -> dict[str, Any]:
    with store.write(actor, "waste.manifest_add_drum", "waste_manifest"):
        manifest = get_manifest(store, ref)
        if manifest["status"] not in ("draft", "scheduled"):
            raise TransitionError(
                f"manifest {manifest['code']} is {manifest['status']};"
                " its load is closed"
            )
        drum = get_drum(store, drum_ref)
        if drum["status"] != "sealed":
            raise TransitionError(
                f"drum {drum['code']} is {drum['status']}; only sealed"
                " drums go on a manifest"
            )
        elsewhere = store.one(
            "SELECT m.code AS code FROM waste_manifest_drums md"
            " JOIN waste_manifests m ON m.id = md.manifest_id"
            " WHERE md.drum_id = ? AND m.status != 'cancelled'"
            " AND m.id != ?",
            (drum["id"], manifest["id"]),
        )
        if elsewhere is not None:
            raise ConflictError(
                f"drum {drum['code']} is already on manifest" f" {elsewhere['code']}"
            )
        for loaded in manifest["drums"]:
            if _manifest_group(str(loaded["hazard_class"])) != _manifest_group(
                str(drum["hazard_class"])
            ):
                raise CompatibilityError(
                    f"{drum['hazard_class']} waste does not travel with"
                    f" {loaded['hazard_class']} waste on one manifest;"
                    " segregate the loads"
                )
        store.conn.execute(
            "INSERT INTO waste_manifest_drums (manifest_id, drum_id,"
            " created_at) VALUES (?, ?, ?)"
            " ON CONFLICT (manifest_id, drum_id) DO NOTHING",
            (manifest["id"], drum["id"], now_iso()),
        )
    return get_manifest(store, int(manifest["id"]))


def schedule_manifest(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    scheduled_on: str | date | None = None,
    cost_cents: int | None = None,
) -> dict[str, Any]:
    with store.write(actor, "waste.manifest_schedule", "waste_manifest"):
        manifest = get_manifest(store, ref)
        if manifest["status"] != "draft":
            raise TransitionError(
                f"manifest {manifest['code']} is {manifest['status']}"
            )
        if not manifest["drums"]:
            raise TransitionError(f"manifest {manifest['code']} carries no drums")
        scheduled = (
            parse_date(scheduled_on, "scheduled date")
            if scheduled_on
            else parse_date(str(manifest["scheduled_on"]))
        )
        cost = int(manifest["cost_cents"]) if cost_cents is None else cost_cents
        if cost < 0:
            raise ValidationError("manifest cost must not be negative")
        store.conn.execute(
            "UPDATE waste_manifests SET status = 'scheduled',"
            " scheduled_on = ?, cost_cents = ? WHERE id = ?",
            (scheduled.isoformat(), cost, manifest["id"]),
        )
    return get_manifest(store, int(manifest["id"]))


def _require_chemical_store_clearance(store: Store, when: date) -> None:
    """Block pickup on a failed/overdue chemical-storage check.

    Mirrors the ventilation gate: a studio that has never recorded
    the check is flagged in reports, not locked out on upgrade.
    """
    row = store.one(
        "SELECT * FROM safety_checks WHERE area = 'chemical_store'"
        " AND kind = 'chemical_storage' ORDER BY checked_on DESC, id DESC"
        " LIMIT 1"
    )
    if row is None:
        return
    if row["result"] == "fail":
        raise TransitionError(
            "the latest chemical-store safety check failed on"
            f" {row['checked_on']}; waste does not leave until a"
            " passing check is recorded"
        )
    if parse_date(str(row["next_due_on"])) < when:
        raise TransitionError(
            "the chemical-store safety check was due"
            f" {row['next_due_on']}; record a passing check before"
            " the pickup"
        )


def collect_manifest(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    on: str | date | None = None,
) -> dict[str, Any]:
    """Hauler collects the sealed drums; cost allocates by fill."""
    when = parse_date(on, "collected date") if on else date.today()
    with store.write(actor, "waste.manifest_collect", "waste_manifest"):
        manifest = get_manifest(store, ref)
        if manifest["status"] != "scheduled":
            raise TransitionError(
                f"manifest {manifest['code']} is {manifest['status']};"
                " schedule it before collection"
            )
        _require_chemical_store_clearance(store, when)
        drums = manifest["drums"]
        for loaded in drums:
            if loaded["status"] != "sealed":
                raise TransitionError(
                    f"drum {loaded['code']} is {loaded['status']}; the"
                    " manifest load changed since scheduling"
                )
        total_fill = sum(int(d["fill_tenths"]) for d in drums)
        cost = int(manifest["cost_cents"])
        shares = []
        allocated = 0
        for loaded in drums:
            exact = cost * int(loaded["fill_tenths"]) / total_fill if total_fill else 0
            base = int(exact)
            shares.append((base, round((exact - base) * 1000000)))
            allocated += base
        amounts = [share[0] for share in shares]
        order = sorted(range(len(shares)), key=lambda i: -shares[i][1])
        for index in order[: cost - allocated]:
            amounts[index] += 1
        for loaded, amount in zip(drums, amounts, strict=True):
            store.conn.execute(
                "UPDATE waste_manifest_drums SET allocated_cents = ?" " WHERE id = ?",
                (amount, loaded["id"]),
            )
            store.conn.execute(
                "UPDATE waste_drums SET status = 'collected' WHERE id = ?",
                (loaded["drum_id"],),
            )
        store.conn.execute(
            "UPDATE waste_manifests SET status = 'collected',"
            " collected_on = ? WHERE id = ?",
            (when.isoformat(), manifest["id"]),
        )
    return get_manifest(store, int(manifest["id"]))


def dispose_manifest(
    store: Store,
    actor: str,
    ref: str | int,
    *,
    certificate: str,
    on: str | date | None = None,
) -> dict[str, Any]:
    certificate = require_text(certificate, "disposal certificate")
    when = parse_date(on, "disposed date") if on else date.today()
    with store.write(actor, "waste.manifest_dispose", "waste_manifest"):
        manifest = get_manifest(store, ref)
        if manifest["status"] != "collected":
            raise TransitionError(
                f"manifest {manifest['code']} is {manifest['status']};"
                " disposal follows collection"
            )
        if when < parse_date(str(manifest["collected_on"])):
            raise ValidationError("disposal date is before collection")
        store.conn.execute(
            "UPDATE waste_manifests SET status = 'disposed',"
            " disposed_on = ?, certificate = ? WHERE id = ?",
            (when.isoformat(), certificate, manifest["id"]),
        )
        for loaded in manifest["drums"]:
            store.conn.execute(
                "UPDATE waste_drums SET status = 'disposed' WHERE id = ?",
                (loaded["drum_id"],),
            )
    return get_manifest(store, int(manifest["id"]))


def cancel_manifest(
    store: Store, actor: str, ref: str | int, *, note: str = ""
) -> dict[str, Any]:
    if not note.strip():
        raise ValidationError("cancelling a manifest needs a note")
    with store.write(actor, "waste.manifest_cancel", "waste_manifest"):
        manifest = get_manifest(store, ref)
        if manifest["status"] not in ("draft", "scheduled"):
            raise TransitionError(
                f"manifest {manifest['code']} is {manifest['status']};"
                " collected waste cannot be un-collected"
            )
        store.conn.execute(
            "UPDATE waste_manifests SET status = 'cancelled', notes = ?"
            " WHERE id = ?",
            (note.strip(), manifest["id"]),
        )
    return get_manifest(store, int(manifest["id"]))


# ----------------------------------------------------------------- reports


def overdue_drums(
    store: Store, *, on: str | date | None = None
) -> list[dict[str, Any]]:
    """Drums past their accumulation deadline, worst first."""
    when = parse_date(on, "report date") if on else date.today()
    rows = []
    for drum in list_drums(store):
        if drum["status"] in ("collected", "disposed"):
            continue
        deadline = drum["pickup_deadline_on"]
        if deadline and parse_date(str(deadline)) < when:
            rows.append(
                {
                    **drum,
                    "days_overdue": (when - parse_date(str(deadline))).days,
                }
            )
    return sorted(rows, key=lambda row: -int(row["days_overdue"]))


def inspection_due(
    store: Store, *, on: str | date | None = None
) -> list[dict[str, Any]]:
    when = parse_date(on, "report date") if on else date.today()
    rows = []
    for drum in list_drums(store):
        if drum["status"] in ("collected", "disposed"):
            continue
        due = drum["inspection_due_on"]
        if drum["status"] == "quarantined" or (due and parse_date(str(due)) < when):
            rows.append(
                {
                    **drum,
                    "days_overdue": (
                        (when - parse_date(str(due))).days
                        if due and parse_date(str(due)) < when
                        else 0
                    ),
                }
            )
    return sorted(rows, key=lambda row: -int(row["days_overdue"]))


def fill_alerts(store: Store) -> list[dict[str, Any]]:
    return [
        drum
        for drum in list_drums(store, status="filling")
        if int(drum["fill_percent_tenths"]) >= FILL_ALERT_TENTHS
    ]


def cost_allocations(store: Store) -> list[dict[str, Any]]:
    """Disposal cost by contributor, from collected manifests."""
    by_member: dict[str, dict[str, Any]] = {}
    manifests = [
        manifest
        for manifest in list_manifests(store)
        if manifest["status"] in ("collected", "disposed")
    ]
    drum_rows = rows_by_id(
        store,
        "waste_drums",
        [
            int(loaded["drum_id"])
            for manifest in manifests
            for loaded in manifest["drums"]
        ],
    )
    drums = {
        int(drum["id"]): drum
        for drum in _decorate_drums(store, list(drum_rows.values()))
    }
    for manifest in manifests:
        for loaded in manifest["drums"]:
            drum = drums[int(loaded["drum_id"])]
            allocated = int(loaded["allocated_cents"] or 0)
            fill = int(drum["fill_tenths"])
            for addition in drum["additions"]:
                share = (
                    round(allocated * int(addition["volume_tenths"]) / fill)
                    if fill
                    else 0
                )
                key = str(addition["member_code"] or "studio")
                bucket = by_member.setdefault(
                    key,
                    {
                        "member_code": key,
                        "volume_tenths": 0,
                        "allocated_cents": 0,
                    },
                )
                bucket["volume_tenths"] += int(addition["volume_tenths"])
                bucket["allocated_cents"] += share
    return sorted(by_member.values(), key=lambda row: str(row["member_code"]))


def waste_summary(store: Store, *, on: str | date | None = None) -> dict[str, Any]:
    drums = list_drums(store)
    by_status: dict[str, int] = {}
    by_hazard: dict[str, int] = {}
    for drum in drums:
        by_status[str(drum["status"])] = by_status.get(str(drum["status"]), 0) + 1
        if drum["status"] not in ("collected", "disposed"):
            by_hazard[str(drum["hazard_class"])] = by_hazard.get(
                str(drum["hazard_class"]), 0
            ) + int(drum["fill_tenths"])
    manifests = list_manifests(store)
    check = store.one(
        "SELECT * FROM safety_checks WHERE area = 'chemical_store'"
        " AND kind = 'chemical_storage' ORDER BY checked_on DESC, id DESC"
        " LIMIT 1"
    )
    return {
        "drums": len(drums),
        "by_status": by_status,
        "on_site_fill_tenths": {
            hazard: fill for hazard, fill in sorted(by_hazard.items()) if fill
        },
        "overdue_drums": len(overdue_drums(store, on=on)),
        "inspection_due": len(inspection_due(store, on=on)),
        "fill_alerts": len(fill_alerts(store)),
        "manifests": len(manifests),
        "disposal_cost_cents": sum(
            int(m["cost_cents"])
            for m in manifests
            if m["status"] in ("collected", "disposed")
        ),
        "chemical_store_check": (
            {
                "result": check["result"],
                "checked_on": check["checked_on"],
                "next_due_on": check["next_due_on"],
            }
            if check
            else None
        ),
        "allocations": cost_allocations(store),
    }
