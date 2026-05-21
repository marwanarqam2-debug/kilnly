"""Firing fault root-cause analysis over a date window.

The yield report says where ware was lost; this report asks what the
losses correlate with. Every completed or failed firing in the window
contributes its load's pieces as the denominator, and each recorded
fault is attributed along several dimensions at once: the kiln, the
schedule, the target cone, how far the witness cone landed from that
target, the operator, how far the observed peak temperature strayed
from the schedule's programmed peak, and -- for faults that name a
piece -- that piece's clay body, glaze and shelf position in the load.

Attribution stays honest about what a fault can prove. A fault with
no piece is kiln evidence, not glaze evidence, so clay, glaze and
shelf dimensions count only piece-linked faults against the pieces
that carried that clay, glaze or shelf; firing-level dimensions count
every fault in the firing. Each group reports its denominator, its
fault rate, and its lift against the window baseline (group rate
divided by baseline rate), because "six faults" means nothing until
you know whether it came from six firings or sixty.

Small samples lie. Groups spanning fewer than ``min_sample`` firings
(default five) are flagged ``insufficient_sample`` and can never
generate a finding, however dramatic their rate looks; findings are
plain-language sentences generated only from groups that pass both
the sample guard and a lift threshold, so the report never dresses
noise up as a root cause. Worst combinations (kiln with glaze,
schedule with cone) are ranked by excess faults -- observed minus
the count the baseline rate would predict -- which surfaces the
pairings actually costing ware rather than merely the busiest ones.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from .errors import ValidationError
from .firings import FAULT_KINDS, SEVERITIES, SEVERITY_WEIGHT
from .store import Store
from .values import cone_rank, parse_date

DEFAULT_MIN_SAMPLE = 5
# A finding needs a rate at least this many tenths of the baseline
# (15 == 1.5x) plus enough faults and excess that one bad unload
# cannot manufacture a conclusion.
FINDING_LIFT_TENTHS = 15
FINDING_MIN_FAULTS = 3
FINDING_MIN_EXCESS_TENTHS = 20

_DIMENSION_LABELS = {
    "kiln": "kiln",
    "schedule": "schedule",
    "target_cone": "target cone",
    "witness_band": "witness-cone deviation",
    "operator": "operator",
    "peak_deviation_band": "peak-temperature deviation",
    "clay": "clay body",
    "glaze": "glaze",
    "shelf_position": "shelf position",
}


def witness_band(target_cone: str, witness_cone: str | None) -> str:
    """Bucket witness-cone deviation from the schedule target."""
    if not witness_cone:
        return "unrecorded"
    difference = cone_rank(witness_cone) - cone_rank(target_cone)
    if difference <= -2:
        return "under_by_2plus_cones"
    if difference == -1:
        return "under_by_1_cone"
    if difference == 0:
        return "on_target"
    if difference == 1:
        return "over_by_1_cone"
    return "over_by_2plus_cones"


def peak_deviation_band(peak_c: int | None, schedule_peak_c: int | None) -> str:
    """Bucket observed peak temperature against the programmed peak."""
    if peak_c is None or schedule_peak_c is None:
        return "unrecorded"
    deviation = int(peak_c) - int(schedule_peak_c)
    if deviation <= -30:
        return "under_by_30c_plus"
    if deviation <= -10:
        return "under_by_10_29c"
    if deviation <= 9:
        return "within_9c"
    if deviation <= 29:
        return "over_by_10_29c"
    return "over_by_30c_plus"


def shelf_position(shelf_no: int, shelf_count: int) -> str:
    """Name a load shelf relative to the kiln chamber."""
    if shelf_count <= 1:
        return "only_shelf"
    if shelf_no <= 1:
        return "bottom_shelf"
    if shelf_no >= shelf_count:
        return "top_shelf"
    return "middle_shelf"


def _new_group() -> dict[str, Any]:
    return {
        "firing_ids": set(),
        "pieces": 0,
        "faults": 0,
        "weighted_faults": 0,
        "ruined": 0,
        "faulted_firing_ids": set(),
        "faulted_piece_ids": set(),
        "kinds": {},
    }


def _record_fault(group: dict[str, Any], fault: dict[str, Any]) -> None:
    group["faults"] = int(group["faults"]) + 1
    group["weighted_faults"] = int(group["weighted_faults"]) + SEVERITY_WEIGHT.get(
        str(fault["severity"]), 1
    )
    if fault["severity"] == "ruined":
        group["ruined"] = int(group["ruined"]) + 1
    group["faulted_firing_ids"].add(int(fault["firing_id"]))
    if fault["piece_id"] is not None:
        group["faulted_piece_ids"].add(int(fault["piece_id"]))
    kinds: dict[str, int] = group["kinds"]
    kinds[str(fault["kind"])] = kinds.get(str(fault["kind"]), 0) + 1


def _finish_groups(
    groups: dict[str, dict[str, Any]],
    *,
    baseline_faults: int,
    baseline_denominator: int,
    denominator: str,
    min_sample: int,
) -> list[dict[str, Any]]:
    """Rates, lift and excess per group; denominator is firings/pieces."""
    rows: list[dict[str, Any]] = []
    for name, group in groups.items():
        firings = len(group["firing_ids"])
        pieces = int(group["pieces"])
        faults = int(group["faults"])
        denom = firings if denominator == "firings" else pieces
        # Expected faults at the baseline rate, in tenths, kept as an
        # integer ratio so excess never depends on float rounding.
        expected_tenths = (
            baseline_faults * denom * 10 // baseline_denominator
            if baseline_denominator
            else None
        )
        lift_tenths = (
            faults * baseline_denominator * 10 // (denom * baseline_faults)
            if denom and baseline_faults and baseline_denominator
            else None
        )
        rows.append(
            {
                "name": name,
                "firings": firings,
                "pieces": pieces,
                "faults": faults,
                "weighted_faults": int(group["weighted_faults"]),
                "ruined": int(group["ruined"]),
                "faulted_firings": len(group["faulted_firing_ids"]),
                "faulted_pieces": len(group["faulted_piece_ids"]),
                "kinds": group["kinds"],
                "faults_per_firing_tenths": (
                    faults * 10 // firings if firings else None
                ),
                "faults_per_100_pieces_tenths": (
                    faults * 1000 // pieces if pieces else None
                ),
                "faulted_firing_share_tenths_pct": (
                    len(group["faulted_firing_ids"]) * 1000 // firings
                    if firings
                    else None
                ),
                "lift_tenths": lift_tenths,
                "expected_faults_tenths": expected_tenths,
                "excess_faults_tenths": (
                    faults * 10 - expected_tenths
                    if expected_tenths is not None
                    else None
                ),
                "insufficient_sample": firings < min_sample,
            }
        )
    return sorted(
        rows,
        key=lambda row: (
            bool(row["insufficient_sample"]),
            -int(row["excess_faults_tenths"] or 0),
            -int(row["faults"]),
            str(row["name"]),
        ),
    )


def _findings(
    dimensions: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    """Plain-language findings from groups passing every guard."""
    findings: list[dict[str, Any]] = []
    for dimension, rows in dimensions.items():
        for row in rows:
            lift = row["lift_tenths"]
            excess = row["excess_faults_tenths"]
            if (
                row["insufficient_sample"]
                or lift is None
                or int(lift) < FINDING_LIFT_TENTHS
                or int(row["faults"]) < FINDING_MIN_FAULTS
                or excess is None
                or int(excess) < FINDING_MIN_EXCESS_TENTHS
            ):
                continue
            label = _DIMENSION_LABELS.get(dimension, dimension)
            top_kind = max(
                row["kinds"].items(),
                key=lambda item: (item[1], item[0]),
                default=None,
            )
            kind_note = (
                f"; most common fault is {top_kind[0]} ({top_kind[1]})"
                if top_kind
                else ""
            )
            findings.append(
                {
                    "dimension": dimension,
                    "name": row["name"],
                    "firings": row["firings"],
                    "pieces": row["pieces"],
                    "faults": row["faults"],
                    "ruined": row["ruined"],
                    "lift_tenths": lift,
                    "excess_faults_tenths": excess,
                    "message": (
                        f"{label} {row['name']} faults at "
                        f"{int(lift) / 10:.1f}x the window baseline "
                        f"({row['faults']} fault(s) over {row['firings']}"
                        f" firing(s), {row['pieces']} piece(s), "
                        f"{int(excess) / 10:.1f} more than baseline"
                        f" predicts{kind_note})"
                    ),
                }
            )
    findings.sort(
        key=lambda finding: (
            -int(finding["excess_faults_tenths"]),
            -int(finding["lift_tenths"]),
            str(finding["dimension"]),
            str(finding["name"]),
        )
    )
    return findings


def fault_report(
    store: Store,
    *,
    since: str | date | None = None,
    until: str | date | None = None,
    min_sample: int = DEFAULT_MIN_SAMPLE,
) -> dict[str, Any]:
    """Root-cause view of firing faults in a window.

    ``min_sample`` is the minimum number of firings a group must span
    before its rate is treated as evidence rather than anecdote.
    """
    if min_sample < 1:
        raise ValidationError("minimum sample must be at least 1 firing")
    start = parse_date(since, "since date") if since else None
    end = parse_date(until, "until date") if until else None
    if start and end and end < start:
        raise ValidationError("until date is before since date")
    clauses = ["f.status IN ('completed', 'failed')"]
    params: list[Any] = []
    if start:
        clauses.append("f.started_on >= ?")
        params.append(start.isoformat())
    if end:
        clauses.append("f.started_on <= ?")
        params.append(end.isoformat())
    firing_rows = store.all(
        "SELECT f.id, f.code, f.status, f.operator, f.started_on,"  # noqa: S608
        " f.witness_cone, f.peak_c, f.load_id,"
        " k.code AS kiln_code, k.shelf_count AS shelf_count,"
        " s.code AS schedule_code, s.target_cone AS target_cone,"
        " (SELECT MAX(seg.target_c) FROM schedule_segments seg"
        "  WHERE seg.schedule_id = s.id) AS schedule_peak_c"
        " FROM firings f JOIN kilns k ON k.id = f.kiln_id"
        " JOIN schedules s ON s.id = f.schedule_id"
        f" WHERE {' AND '.join(clauses)} ORDER BY f.started_on, f.id",
        tuple(params),
    )
    firing_ids = [int(row["id"]) for row in firing_rows]
    items_by_load: dict[int, list[dict[str, Any]]] = {}
    faults_by_firing: dict[int, list[dict[str, Any]]] = {}
    if firing_ids:
        marks = ", ".join("?" for _ in firing_ids)
        load_ids = sorted({int(row["load_id"]) for row in firing_rows})
        load_marks = ", ".join("?" for _ in load_ids)
        for item in store.all(
            "SELECT li.load_id, li.piece_id, li.shelf_no,"  # noqa: S608
            " c.code AS clay_code, g.code AS glaze_code"
            " FROM load_items li JOIN pieces p ON p.id = li.piece_id"
            " JOIN clays c ON c.id = p.clay_id"
            " LEFT JOIN glazes g ON g.id = p.glaze_id"
            f" WHERE li.load_id IN ({load_marks})",
            tuple(load_ids),
        ):
            items_by_load.setdefault(int(item["load_id"]), []).append(item)
        for fault in store.all(
            "SELECT id, firing_id, piece_id, kind, severity"  # noqa: S608
            f" FROM firing_faults WHERE firing_id IN ({marks}) ORDER BY id",
            tuple(firing_ids),
        ):
            faults_by_firing.setdefault(int(fault["firing_id"]), []).append(fault)

    firing_dims: dict[str, dict[str, dict[str, Any]]] = {
        name: {}
        for name in (
            "kiln",
            "schedule",
            "target_cone",
            "witness_band",
            "operator",
            "peak_deviation_band",
        )
    }
    piece_dims: dict[str, dict[str, dict[str, Any]]] = {
        name: {} for name in ("clay", "glaze", "shelf_position")
    }
    combos: dict[str, dict[str, dict[str, Any]]] = {
        "kiln_glaze": {},
        "schedule_cone": {},
        "kiln_schedule": {},
    }
    by_kind: dict[str, dict[str, Any]] = {
        kind: {"faults": 0, "weighted_faults": 0, "ruined": 0} for kind in FAULT_KINDS
    }
    by_severity: dict[str, int] = {severity: 0 for severity in SEVERITIES}
    trend: dict[str, dict[str, Any]] = {}
    total_pieces = 0
    total_faults = 0
    piece_linked_faults = 0
    total_weighted = 0
    total_ruined = 0
    faulted_firings: set[int] = set()

    for firing in firing_rows:
        firing_id = int(firing["id"])
        items = items_by_load.get(int(firing["load_id"]), [])
        faults = faults_by_firing.get(firing_id, [])
        total_pieces += len(items)
        month = str(firing["started_on"])[:7]
        month_group = trend.setdefault(
            month,
            {
                "month": month,
                "firings": 0,
                "pieces": 0,
                "faults": 0,
                "ruined": 0,
                "faulted_firing_ids": set(),
            },
        )
        month_group["firings"] = int(month_group["firings"]) + 1
        month_group["pieces"] = int(month_group["pieces"]) + len(items)
        firing_values = {
            "kiln": str(firing["kiln_code"]),
            "schedule": str(firing["schedule_code"]),
            "target_cone": str(firing["target_cone"]),
            "witness_band": witness_band(
                str(firing["target_cone"]), firing["witness_cone"]
            ),
            "operator": str(firing["operator"]).strip() or "(unrecorded)",
            "peak_deviation_band": peak_deviation_band(
                firing["peak_c"], firing["schedule_peak_c"]
            ),
        }
        firing_groups: list[dict[str, Any]] = []
        for dimension, value in firing_values.items():
            group = firing_dims[dimension].setdefault(value, _new_group())
            group["firing_ids"].add(firing_id)
            group["pieces"] = int(group["pieces"]) + len(items)
            firing_groups.append(group)
        schedule_cone = combos["schedule_cone"].setdefault(
            f"{firing['schedule_code']} @ cone {firing['target_cone']}",
            _new_group(),
        )
        schedule_cone["firing_ids"].add(firing_id)
        schedule_cone["pieces"] = int(schedule_cone["pieces"]) + len(items)
        kiln_schedule = combos["kiln_schedule"].setdefault(
            f"{firing['kiln_code']} + {firing['schedule_code']}", _new_group()
        )
        kiln_schedule["firing_ids"].add(firing_id)
        kiln_schedule["pieces"] = int(kiln_schedule["pieces"]) + len(items)

        piece_groups: dict[int, list[dict[str, Any]]] = {}
        for item in items:
            values = {
                "clay": str(item["clay_code"]),
                "glaze": str(item["glaze_code"] or "(no glaze)"),
                "shelf_position": shelf_position(
                    int(item["shelf_no"]), int(firing["shelf_count"])
                ),
            }
            groups: list[dict[str, Any]] = []
            for dimension, value in values.items():
                group = piece_dims[dimension].setdefault(value, _new_group())
                group["firing_ids"].add(firing_id)
                group["pieces"] = int(group["pieces"]) + 1
                groups.append(group)
            combo = combos["kiln_glaze"].setdefault(
                f"{firing['kiln_code']} + {values['glaze']}", _new_group()
            )
            combo["firing_ids"].add(firing_id)
            combo["pieces"] = int(combo["pieces"]) + 1
            groups.append(combo)
            piece_groups[int(item["piece_id"])] = groups

        for fault in faults:
            total_faults += 1
            weight = SEVERITY_WEIGHT.get(str(fault["severity"]), 1)
            total_weighted += weight
            if fault["severity"] == "ruined":
                total_ruined += 1
                month_group["ruined"] = int(month_group["ruined"]) + 1
            by_severity[str(fault["severity"])] = (
                by_severity.get(str(fault["severity"]), 0) + 1
            )
            kind_row = by_kind.setdefault(
                str(fault["kind"]),
                {"faults": 0, "weighted_faults": 0, "ruined": 0},
            )
            kind_row["faults"] = int(kind_row["faults"]) + 1
            kind_row["weighted_faults"] = int(kind_row["weighted_faults"]) + weight
            if fault["severity"] == "ruined":
                kind_row["ruined"] = int(kind_row["ruined"]) + 1
            faulted_firings.add(firing_id)
            month_group["faults"] = int(month_group["faults"]) + 1
            month_group["faulted_firing_ids"].add(firing_id)
            for group in [*firing_groups, schedule_cone, kiln_schedule]:
                _record_fault(group, fault)
            if fault["piece_id"] is not None:
                piece_linked_faults += 1
                for group in piece_groups.get(int(fault["piece_id"]), []):
                    _record_fault(group, fault)

    firings_total = len(firing_rows)
    dimensions: dict[str, list[dict[str, Any]]] = {}
    for dimension, dim_groups in firing_dims.items():
        dimensions[dimension] = _finish_groups(
            dim_groups,
            baseline_faults=total_faults,
            baseline_denominator=firings_total,
            denominator="firings",
            min_sample=min_sample,
        )
    for dimension, dim_groups in piece_dims.items():
        dimensions[dimension] = _finish_groups(
            dim_groups,
            baseline_faults=piece_linked_faults,
            baseline_denominator=total_pieces,
            denominator="pieces",
            min_sample=min_sample,
        )
    combination_rows: dict[str, list[dict[str, Any]]] = {
        "kiln_glaze": _finish_groups(
            combos["kiln_glaze"],
            baseline_faults=piece_linked_faults,
            baseline_denominator=total_pieces,
            denominator="pieces",
            min_sample=min_sample,
        ),
        "schedule_cone": _finish_groups(
            combos["schedule_cone"],
            baseline_faults=total_faults,
            baseline_denominator=firings_total,
            denominator="firings",
            min_sample=min_sample,
        ),
        "kiln_schedule": _finish_groups(
            combos["kiln_schedule"],
            baseline_faults=total_faults,
            baseline_denominator=firings_total,
            denominator="firings",
            min_sample=min_sample,
        ),
    }
    worst_combinations: list[dict[str, Any]] = [
        {"combination": name, **row}
        for name, rows in combination_rows.items()
        for row in rows
        if not row["insufficient_sample"] and int(row["faults"]) > 0
    ]
    worst_combinations.sort(
        key=lambda row: (
            -int(row["excess_faults_tenths"] or 0),
            -int(row["faults"]),
            str(row["combination"]),
            str(row["name"]),
        )
    )
    trend_rows = []
    for month in sorted(trend):
        group = trend[month]
        pieces = int(group["pieces"])
        month_faults = int(group["faults"])
        trend_rows.append(
            {
                "month": month,
                "firings": int(group["firings"]),
                "pieces": pieces,
                "faults": month_faults,
                "ruined": int(group["ruined"]),
                "faulted_firings": len(group["faulted_firing_ids"]),
                "faults_per_100_pieces_tenths": (
                    month_faults * 1000 // pieces if pieces else None
                ),
                "faults_per_firing_tenths": (
                    month_faults * 10 // int(group["firings"])
                    if int(group["firings"])
                    else None
                ),
            }
        )
    kind_rows: list[dict[str, Any]] = [
        {
            "kind": kind,
            "faults": int(kind_row["faults"]),
            "weighted_faults": int(kind_row["weighted_faults"]),
            "ruined": int(kind_row["ruined"]),
            "share_tenths_pct": (
                int(kind_row["faults"]) * 1000 // total_faults if total_faults else None
            ),
            "faults_per_100_pieces_tenths": (
                int(kind_row["faults"]) * 1000 // total_pieces if total_pieces else None
            ),
        }
        for kind, kind_row in by_kind.items()
        if int(kind_row["faults"]) > 0
    ]
    kind_rows.sort(
        key=lambda kind_row: (-int(kind_row["faults"]), str(kind_row["kind"]))
    )
    baseline_per_firing = total_faults * 10 // firings_total if firings_total else None
    baseline_per_100 = total_faults * 1000 // total_pieces if total_pieces else None
    findings = _findings(dimensions)
    return {
        "since": start.isoformat() if start else None,
        "until": end.isoformat() if end else None,
        "min_sample": min_sample,
        "firings": firings_total,
        "pieces": total_pieces,
        "faults": total_faults,
        "piece_linked_faults": piece_linked_faults,
        "unlinked_faults": total_faults - piece_linked_faults,
        "weighted_faults": total_weighted,
        "ruined": total_ruined,
        "faulted_firings": len(faulted_firings),
        "faulted_firing_share_tenths_pct": (
            len(faulted_firings) * 1000 // firings_total if firings_total else None
        ),
        "faults_per_firing_tenths": baseline_per_firing,
        "faults_per_100_pieces_tenths": baseline_per_100,
        "piece_linked_per_100_pieces_tenths": (
            piece_linked_faults * 1000 // total_pieces if total_pieces else None
        ),
        "by_kind": kind_rows,
        "by_severity": by_severity,
        "dimensions": dimensions,
        "combinations": combination_rows,
        "worst_combinations": worst_combinations[:10],
        "trend_by_month": trend_rows,
        "findings": findings,
        "verdict": (
            "no_firings_in_window"
            if not firings_total
            else "root_causes_flagged"
            if findings
            else "faults_present_no_flagged_cause"
            if total_faults
            else "clean"
        ),
    }
