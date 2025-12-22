"""Glazes, buckets, chemistry, colour and test tiles."""

from __future__ import annotations

from typing import Any

from .render_materials import _lab_text
from .values import format_money, format_tenths


def glaze_text(glaze: dict[str, Any]) -> str:
    lines = [
        f"#{glaze['id']} {glaze['code']} | {glaze['name']} |"
        f" cone {glaze['cone_min']}-{glaze['cone_max']} | {glaze['finish']} |"
        f" {'food-safe' if glaze['food_safe'] else 'not food-safe'} |"
        f" {glaze['status']} | recipe"
        f" {format_tenths(int(glaze['recipe_tenths']))}"
    ]
    for ingredient in glaze["ingredients"]:
        lines.append(
            f"  {ingredient['material']}:"
            f" {format_tenths(int(ingredient['pct_tenths']))}"
            f" ({ingredient['role']})"
        )
    if glaze["notes"]:
        lines.append(f"  notes: {glaze['notes']}")
    return "\n".join(lines)


def glaze_line(glaze: dict[str, Any]) -> str:
    return glaze_text(glaze).splitlines()[0]


def batch_text(batch: dict[str, Any]) -> str:
    lines = [f"{batch['glaze_code']} batch of {batch['total_grams']}g"]
    for line in batch["lines"]:
        lines.append(
            f"  {line['material']}: {line['grams']}g"
            f" ({format_tenths(int(line['pct_tenths']))}, {line['role']})"
        )
    return "\n".join(lines)


def verdict_text(verdict: dict[str, Any]) -> str:
    head = "compatible" if verdict["compatible"] else "INCOMPATIBLE"
    if "glaze_code" in verdict:
        lines = [f"{verdict['glaze_code']} on {verdict['clay_code']}: {head}"]
        if verdict["common_cone_min"]:
            lines[0] += (
                f" | common cone {verdict['common_cone_min']}-"
                f"{verdict['common_cone_max']}"
            )
        lines[0] += (
            " | food-safe in practice"
            if verdict["food_safe_in_practice"]
            else " | not food-safe in practice"
        )
    else:
        lines = [f"layers {' + '.join(verdict['layers'])}: {head}"]
        if verdict["common_cone_min"]:
            lines[0] += (
                f" | common cone {verdict['common_cone_min']}-"
                f"{verdict['common_cone_max']}"
            )
    lines.extend(f"  warning: {warning}" for warning in verdict["warnings"])
    return "\n".join(lines)


def glaze_batch_text(batch: dict[str, Any]) -> str:
    lines = [
        f"mixed {batch['total_grams']}g of {batch['glaze_code']}"
        f" on {batch['on_date']}, materials"
        f" {format_money(int(batch['materials_cost_cents']))}"
    ]
    for line in batch["lines"]:
        lines.append(
            f"  {line['material']}: used {line['grams']}g,"
            f" {line['remaining_grams']}g left,"
            f" {format_money(int(line['value_cents']))}"
        )
    return "\n".join(lines)


def tile_line(tile: dict[str, Any]) -> str:
    parts = [
        f"#{tile['id']} {tile['code']}",
        f"glaze {tile['glaze_code']}",
        f"clay {tile['clay_code']}",
        str(tile["status"]),
        f"{tile['coats']} coats {tile['application']}",
        f"cone {tile['target_cone']} {tile['atmosphere']}",
    ]
    if tile.get("piece_code"):
        parts.append(f"for piece {tile['piece_code']}")
    if tile.get("firing_code"):
        parts.append(f"firing {tile['firing_code']}")
    if tile["status"] == "assessed":
        parts.append(f"rating {tile['rating']}/10")
        parts.append("PASS" if tile["passed"] else "not passing")
        if tile["colour"]:
            parts.append(str(tile["colour"]))
        if tile["surface"]:
            parts.append(str(tile["surface"]))
        parts.append(f"food-safety {tile['food_safety']}")
        for defect in tile["defects"]:
            parts.append(f"{defect['kind']} ({defect['severity']})")
    if tile["status"] == "discarded" and tile["discard_note"]:
        parts.append(f"discarded: {tile['discard_note']}")
    return " | ".join(parts)


def tile_compare_text(comparison: dict[str, Any]) -> str:
    lines = [
        f"glaze {comparison['glaze_code']}: {comparison['assessed']}"
        f" assessed tiles, {comparison['passed']} passing"
    ]
    lines.extend(f"  {tile_line(tile)}" for tile in comparison["tiles"])
    for clay in sorted(comparison["by_clay"]):
        bucket = comparison["by_clay"][clay]
        lines.append(
            f"  clay {clay}: {bucket['tiles']} tiles,"
            f" {bucket['passed']} passing,"
            f" average rating {bucket['average_rating']}"
        )
    for cone in sorted(comparison["by_cone"]):
        bucket = comparison["by_cone"][cone]
        lines.append(
            f"  cone {cone}: {bucket['tiles']} tiles,"
            f" {bucket['passed']} passing,"
            f" average rating {bucket['average_rating']}"
        )
    return "\n".join(lines)


def untested_line(row: dict[str, Any]) -> str:
    best = row["best_rating"] if row["best_rating"] is not None else "-"
    return (
        f"{row['glaze_code']} ({row['status']}): {row['tiles']} tiles,"
        f" {row['assessed']} assessed, best rating {best},"
        " no passing tile"
    )


def defect_rate_line(row: dict[str, Any]) -> str:
    return (
        f"{row['kind']}: {row['tiles']}/{row['assessed']} assessed tiles"
        f" ({format_tenths(int(row['rate_tenths']))}),"
        f" {row['major_or_worse']} major or worse"
    )


def approval_text(approval: dict[str, Any]) -> str:
    verdict = "APPROVED" if approval["approved"] else "NOT APPROVED"
    return (
        f"glaze {approval['glaze_code']} ({approval['status']}):"
        f" {verdict} — {approval['passed']}/{approval['assessed']}"
        f" tiles passing; {'; '.join(approval['reasons'])}"
    )


def bucket_line(bucket: dict[str, Any]) -> str:
    parts = [
        f"#{bucket['id']} {bucket['code']}",
        f"glaze {bucket['glaze_code']}",
        str(bucket["status"]),
        f"{bucket['volume_ml']}/{bucket['capacity_ml']} ml"
        f" ({bucket['fill_percent']}%)",
        f"gravity {bucket['sg']} target {bucket['target_sg']}"
        f" ({bucket['sg_verdict']})",
        f"sieve due {bucket['sieve_due_on']}",
        f"{bucket['dip_count']} dips",
    ]
    if bucket["sieve_overdue"]:
        parts.append("SIEVE OVERDUE")
    if bucket["low"] and bucket["status"] == "active":
        parts.append("LOW")
    return " | ".join(parts)


def bucket_text(bucket: dict[str, Any]) -> str:
    lines = [bucket_line(bucket)]
    for event in bucket["events"]:
        delta = int(event["volume_delta_ml"])
        signed = f"{delta:+d} ml" if delta else "no volume change"
        lines.append(
            f"  {event['on_date']} {event['kind']}: {signed}"
            + (f", gravity {event['sg_milli'] / 1000:.3f}" if event["sg_milli"] else "")
            + (f" — {event['note']}" if event["note"] else "")
        )
    return "\n".join(lines)


def dip_line(bucket: dict[str, Any]) -> str:
    return (
        f"dipped {bucket['dipped_piece_code']} ({bucket['coats']} coat(s),"
        f" about {bucket['dip_volume_ml']} ml) | {bucket_line(bucket)}"
    )


def bucket_attention_line(row: dict[str, Any]) -> str:
    return f"bucket {row['bucket_code']} ({row['glaze_code']}): " + "; ".join(
        row["reasons"]
    )


def bucket_summary_text(summary: dict[str, Any]) -> str:
    by_status = (
        ", ".join(f"{k} {v}" for k, v in sorted(summary["by_status"].items())) or "none"
    )
    return (
        f"glaze buckets: {summary['buckets']} ({by_status}) covering"
        f" {summary['glazes_with_buckets']} glazes,"
        f" {summary['active_volume_ml']} ml in active buckets,"
        f" {summary['total_dips']} dips recorded,"
        f" {summary['needing_attention']} needing attention"
    )


def chemical_line(chemical: dict[str, Any]) -> str:
    parts = [
        f"#{chemical['id']} {chemical['code']}",
        str(chemical["name"]),
        f"{chemical['hazard']} hazard",
        f"stored in {chemical['storage_area']}",
        str(chemical["status"]),
    ]
    if chemical["ppe"]:
        parts.append(f"PPE: {chemical['ppe']}")
    if chemical["material_code"]:
        parts.append(
            f"material {chemical['material_code']}"
            f" {chemical['stock_grams']}g in stock"
        )
    if chemical["max_quantity_grams"]:
        parts.append(f"max {chemical['max_quantity_grams']}g")
    if chemical["over_limit"]:
        parts.append("OVER LIMIT")
    if chemical["sds_filed_on"]:
        parts.append(
            f"SDS filed {chemical['sds_filed_on']}"
            + (
                f" expires {chemical['sds_expires_on']}"
                if chemical["sds_expires_on"]
                else ""
            )
            + f" ({chemical['sds_state']})"
        )
    if chemical["notes"]:
        parts.append(str(chemical["notes"]))
    return " | ".join(parts)


def cleaning_line(row: dict[str, Any]) -> str:
    line = (
        f"{row['cleaned_on']} {row['area']}: {row['method']},"
        f" next due {row['next_due_on']}"
    )
    if row["minutes"]:
        line += f" ({row['minutes']} minutes)"
    if row["notes"]:
        line += f" — {row['notes']}"
    return line


def cleaning_status_line(row: dict[str, Any]) -> str:
    if row["cleaned_on"] is None:
        return f"{row['area']}: NEVER CLEANED (wet-cleaning overdue)"
    state = "OVERDUE" if row["overdue"] else "ok"
    line = (
        f"{row['area']}: {row['method']} on {row['cleaned_on']},"
        f" next due {row['next_due_on']} ({state}"
    )
    if row["days_overdue"]:
        line += f", {row['days_overdue']} days"
    return line + ")"


def clearance_text(clearance: dict[str, Any]) -> str:
    if clearance["state"] == "never_checked":
        return (
            "kiln-room ventilation: never checked"
            " (firing not blocked, record a check)"
        )
    verdict = "CLEARED to fire" if clearance["cleared"] else "BLOCKED from firing"
    return (
        f"kiln-room ventilation: {clearance['state']}, {verdict}"
        f" (checked {clearance['checked_on']},"
        f" next due {clearance['next_due_on']})"
    )


def defect_rates_text(report: dict[str, Any]) -> str:
    lines = []
    for row in report["by_mold"]:
        lines.append(
            f"mold {row['code']} ({row['form']}):"
            f" {row['defective_pours']}/{row['demolded']} defective"
            f" ({format_tenths(int(row['defect_rate_tenths']))})"
        )
    for row in report["by_slip"]:
        lines.append(
            f"slip {row['code']} ({row['clay_code']}):"
            f" {row['defective_pours']}/{row['demolded']} defective"
            f" ({format_tenths(int(row['defect_rate_tenths']))})"
        )
    if report["by_kind"]:
        lines.append(
            "by kind: " + ", ".join(f"{k} {v}" for k, v in report["by_kind"].items())
        )
    return "\n".join(lines) if lines else "no demolded casts yet"


def oxide_profile_line(row: dict[str, Any]) -> str:
    oxides = ", ".join(
        f"{o['oxide']} {format_tenths(int(o['pct_tenths']))}" for o in row["oxides"]
    )
    return (
        f"#{row['id']} {row['code']} | {row['material']} | {row['status']}"
        f" | LOI {format_tenths(int(row['loi_tenths']))}"
        f" | total {format_tenths(int(row['total_tenths']))} | {oxides}"
    )


def oxide_profile_text(row: dict[str, Any]) -> str:
    lines = [oxide_profile_line(row)]
    if row["supplier"]:
        lines.append(f"  supplier {row['supplier']}")
    if row["notes"]:
        lines.append(f"  {row['notes']}")
    return "\n".join(lines)


def analysis_line(row: dict[str, Any]) -> str:
    stale = " | stale profiles" if row.get("stale") else ""
    return (
        f"analysis #{row['id']} {row['glaze_code']} cone {row['cone']}"
        f" ({row['band']}) | {row['verdict']}"
        f" | SiO2 {int(row['silica_umf_milli']) / 1000:.2f}"
        f" Al2O3 {int(row['alumina_umf_milli']) / 1000:.2f}"
        f" ratio {int(row['silica_alumina_ratio_x100']) / 100:.1f}:1"
        f" | expansion {int(row['expansion_x10']) / 10:.0f}{stale}"
    )


def analysis_text(row: dict[str, Any]) -> str:
    if "id" in row:
        lines = [analysis_line(row)]
    else:
        lines = [
            f"{row['glaze_code']} cone {row['cone']} ({row['band']})"
            f" | {row['verdict']}"
            f" | SiO2 {int(row['silica_umf_milli']) / 1000:.2f}"
            f" Al2O3 {int(row['alumina_umf_milli']) / 1000:.2f}"
            f" ratio {int(row['silica_alumina_ratio_x100']) / 100:.1f}:1"
            f" | expansion {int(row['expansion_x10']) / 10:.0f}"
        ]
    for oxide in row["oxides"]:
        lines.append(
            f"  {oxide['oxide']} ({oxide['group']})"
            f" {format_tenths(int(oxide['weight_tenths']))} by weight,"
            f" UMF {int(oxide['umf_milli']) / 1000:.3f}"
        )
    for violation in row["violations"]:
        lines.append(f"  limit: {violation}")
    for warning in row["warnings"]:
        lines.append(f"  warning: {warning}")
    return "\n".join(lines)


def what_if_text(result: dict[str, Any]) -> str:
    before, after = result["before"], result["after"]
    return (
        f"{result['glaze_code']}: replace {result['replaced']}"
        f" with {result['with_material']}\n"
        f"  verdict {before['verdict']} -> {after['verdict']},"
        f" SiO2 {int(before['silica_umf_milli']) / 1000:.2f} ->"
        f" {int(after['silica_umf_milli']) / 1000:.2f},"
        f" Al2O3 {int(before['alumina_umf_milli']) / 1000:.2f} ->"
        f" {int(after['alumina_umf_milli']) / 1000:.2f},"
        f" expansion {int(before['expansion_x10']) / 10:.0f} ->"
        f" {int(after['expansion_x10']) / 10:.0f}"
    )


def compare_analyses_text(result: dict[str, Any]) -> str:
    lines = [
        f"analysis #{result['first_id']} ({result['first_glaze']}) ->"
        f" #{result['second_id']} ({result['second_glaze']})"
    ]
    for delta in result["deltas"]:
        if delta["delta_milli"]:
            lines.append(
                f"  {delta['oxide']} UMF"
                f" {int(delta['first_umf_milli']) / 1000:.3f} ->"
                f" {int(delta['second_umf_milli']) / 1000:.3f}"
                f" ({int(delta['delta_milli']) / 1000:+.3f})"
            )
    lines.append(
        f"  expansion {int(result['expansion_delta_x10']) / 10:+.0f},"
        f" ratio {int(result['ratio_delta_x100']) / 100:+.1f}"
    )
    return "\n".join(lines)


def chemistry_summary_text(summary: dict[str, Any]) -> str:
    by_verdict = (
        ", ".join(f"{k} {v}" for k, v in sorted(summary["by_verdict"].items()))
        or "none"
    )
    unanalysed = ", ".join(summary["unanalysed_active_glazes"]) or "none"
    return (
        f"chemistry: {summary['active_profiles']} active oxide profiles,"
        f" {summary['analyses']} analyses ({by_verdict}),"
        f" {summary['stale_analyses']} stale,"
        f" active glazes never analysed: {unanalysed}"
    )


def colour_target_line(row: dict[str, Any]) -> str:
    glaze = f" glaze {row['glaze_code']}" if row["glaze_code"] else ""
    return (
        f"{row['code']} | {row['name']}{glaze} | {_lab_text(row)}"
        f" | tolerance dE {int(row['tolerance_hundredths']) / 100:.2f}"
        f" | {row['illuminant']} | {row['status']}"
        f" | {row['reading_count']} readings"
    )


def colour_target_text(row: dict[str, Any]) -> str:
    return colour_target_line(row)


def colour_reading_line(row: dict[str, Any]) -> str:
    delta = (
        f" dE {int(row['delta_e_hundredths']) / 100:.2f}"
        if row["delta_e_hundredths"] is not None
        else ""
    )
    target = f" vs {row['target_code']}" if row["target_code"] else ""
    return (
        f"{row['code']} | glaze {row['glaze_code']}{target}"
        f" | {_lab_text(row)}{delta} | {row['verdict']}"
        f" | {row['measured_on']}"
    )


def colour_reading_text(row: dict[str, Any]) -> str:
    lines = [colour_reading_line(row)]
    if row["tile_code"]:
        lines.append(f"  measured on tile {row['tile_code']}")
    if row["piece_code"]:
        lines.append(f"  measured on piece {row['piece_code']}")
    if row["instrument"]:
        lines.append(f"  instrument {row['instrument']} ({row['illuminant']})")
    return "\n".join(lines)


def colour_match_line(row: dict[str, Any]) -> str:
    glaze = f" glaze {row['glaze_code']}" if row["glaze_code"] else ""
    return (
        f"{row['target_code']} | {row['name']}{glaze}"
        f" | dE {int(row['delta_e_hundredths']) / 100:.2f}"
        f" | {row['verdict']}"
    )


def colour_consistency_text(result: dict[str, Any]) -> str:
    if not result["readings"]:
        return f"{result['glaze_code']}: no colour readings"
    mean = result["mean_lab"]
    return (
        f"{result['glaze_code']}: {result['readings']} readings,"
        f" mean L*{mean[0]:.2f} a*{mean[1]:.2f} b*{mean[2]:.2f},"
        f" worst pair dE"
        f" {int(result['worst_pair_delta_e_hundredths']) / 100:.2f},"
        f" drift dE {int(result['drift_delta_e_hundredths']) / 100:.2f},"
        f" {result['verdict']}"
    )


def colour_report_text(result: dict[str, Any]) -> str:
    by_verdict = (
        ", ".join(f"{k} {v}" for k, v in sorted(result["by_verdict"].items())) or "none"
    )
    mean = (
        f"{int(result['mean_delta_e_hundredths']) / 100:.2f}"
        if result["mean_delta_e_hundredths"] is not None
        else "-"
    )
    return (
        f"{result['target_code']} {result['name']}:"
        f" {result['readings']} readings ({by_verdict}),"
        f" mean dE {mean} vs tolerance"
        f" {int(result['tolerance_hundredths']) / 100:.2f},"
        f" recommendation: {result['recommendation']}"
    )


def colour_summary_text(summary: dict[str, Any]) -> str:
    by_verdict = (
        ", ".join(f"{k} {v}" for k, v in sorted(summary["by_verdict"].items()))
        or "none"
    )
    return (
        f"colour lab: {summary['active_targets']}/{summary['targets']}"
        f" active targets, {summary['readings']} readings ({by_verdict}),"
        f" pass rate {format_tenths(int(summary['pass_rate_tenths']))}"
    )


def decoration_session_line(row: dict[str, Any]) -> str:
    design = f" '{row['design_name']}'" if row["design_name"] else ""
    refire = f", refire cone {row['refire_cone']}" if row["refire_cone"] else ""
    return (
        f"{row['code']} | {row['technique']}{design} on {row['piece_code']}"
        f" ({row['piece_status']}) by {row['decorator_code']}"
        f" | {row['status']} | {row['step_count']} steps,"
        f" {row['total_minutes']} minutes, value added"
        f" {format_money(int(row['value_added_cents']))}{refire}"
    )


def decoration_session_text(row: dict[str, Any]) -> str:
    lines = [decoration_session_line(row)]
    for step in row["steps"]:
        colour = f" {step['colour']}" if step["colour"] else ""
        lines.append(
            f"  {step['seq']}. {step['on_date']} {step['kind']}{colour}"
            f" x{step['coats']} ({step['minutes']} min)"
        )
    return "\n".join(lines)


def decoration_step_text(row: dict[str, Any]) -> str:
    colour = f" {row['colour']}" if row["colour"] else ""
    return (
        f"{row['session_code']} step {row['seq']}: {row['kind']}{colour}"
        f" x{row['coats']} on {row['on_date']} ({row['minutes']} min)"
    )


def decoration_history_text(result: dict[str, Any]) -> str:
    lines = [
        f"{result['piece_code']} ({result['piece_status']}):"
        f" {len(result['sessions'])} decoration sessions,"
        f" {result['total_minutes']} minutes, value added"
        f" {format_money(int(result['value_added_cents']))}"
    ]
    lines.extend("  " + decoration_session_line(s) for s in result["sessions"])
    return "\n".join(lines)


def decoration_workload_text(rows: list[dict[str, Any]]) -> str:
    if not rows:
        return "no decoration work recorded"
    return "\n".join(
        f"{row['decorator_code']}: {row['open_sessions']} open,"
        f" {row['completed_sessions']} completed,"
        f" {row['total_minutes']} minutes, value added"
        f" {format_money(int(row['value_added_cents']))}"
        for row in rows
    )


def decoration_summary_text(summary: dict[str, Any]) -> str:
    by_status = (
        ", ".join(f"{k} {v}" for k, v in sorted(summary["by_status"].items())) or "none"
    )
    overdue = (
        f", overdue planned {', '.join(summary['overdue_planned'])}"
        if summary["overdue_planned"]
        else ""
    )
    return (
        f"decoration: {summary['sessions']} sessions ({by_status}){overdue},"
        f" {summary['total_minutes']} minutes, completed value"
        f" {format_money(int(summary['completed_value_cents']))}"
    )


def decal_line(row: dict[str, Any]) -> str:
    safe = "food-safe" if row["food_safe"] else "not food-safe"
    return (
        f"{row['code']} | {row['status']} {row['name']}, {safe}, fires"
        f" {row['fire_min_c']}-{row['fire_max_c']} C,"
        f" {row['motifs_remaining']} motifs left"
        f" ({row['applications']} applications)"
    )


def decal_attention_line(row: dict[str, Any]) -> str:
    return f"{decal_line(row)} [{', '.join(row['reasons'])}]"


def decal_application_line(row: dict[str, Any]) -> str:
    return (
        f"{row['decal_code']} on {row['piece_code']} {row['applied_on']}:"
        f" {row['motifs_used']} motifs fired at {row['fired_c']} C"
        f" -> {row['outcome']}"
    )


def decal_report_text(report: dict[str, Any]) -> str:
    lines = []
    for design in report["designs"]:
        lines.append(
            f"{design['decal_code']} ({design['status']}):"
            f" {design['applications']} applications,"
            f" {design['motifs_remaining']} motifs left,"
            f" success {design['success_pct']}%"
        )
    if not lines:
        lines.append("no decals")
    for warning in report["warnings"]:
        lines.append(f"  warning: {warning}")
    return "\n".join(lines)


def decal_summary_text(summary: dict[str, Any]) -> str:
    return (
        f"decals: {summary['designs']} designs ({summary['active']} active,"
        f" {summary['food_safe']} food-safe),"
        f" {summary['motifs_remaining']} motifs remaining, attention"
        f" {', '.join(summary['attention']) or 'none'}"
    )


def ashwash_batch_line(row: dict[str, Any]) -> str:
    last_ph = row["last_ph_tenths"]
    ph_text = f"{int(last_ph) / 10:.1f}" if last_ph is not None else "-"
    return (
        f"{row['code']} | {row['status']} {row['species']} ash from"
        f" {row['source']}, raw {row['raw_grams']} g,"
        f" {row['cycles']} wash cycles, last pH {ph_text},"
        f" remaining {row['remaining_grams']} g, yield {row['yield_pct']}%"
    )


def ashwash_attention_line(row: dict[str, Any]) -> str:
    return f"{ashwash_batch_line(row)} [{', '.join(row['reasons'])}]"


def ashwash_cycle_line(row: dict[str, Any]) -> str:
    return (
        f"{row['batch_code']} cycle {row['cycle_no']} {row['washed_on']}:"
        f" {row['water_litres']} litres, {row['soak_hours']} h soak,"
        f" decant pH {int(row['ph_tenths']) / 10:.1f}"
    )


def ashwash_melt_line(row: dict[str, Any]) -> str:
    return (
        f"{row['batch_code']} ({row['species']}) cone {row['cone']}"
        f" ash {int(row['ash_pct_tenths']) / 10:.1f}%: {row['verdict']}"
        f" on {row['tested_on']}"
    )


def ashwash_report_text(report: dict[str, Any]) -> str:
    lines = [
        f"{s['species']}: {s['batches']} batches, raw {s['raw_grams']} g,"
        f" dried {s['dried_grams']} g (yield {s['yield_pct']}%),"
        f" remaining {s['remaining_grams']} g"
        for s in report["species"]
    ]
    if not lines:
        lines.append("no ash batches")
    lines.extend(
        f"  melt verdict {m['verdict']}: {m['melts']}"
        for m in report["melts_by_verdict"]
    )
    lines.extend(f"  warning: {w}" for w in report["warnings"])
    return "\n".join(lines)


def ashwash_summary_text(summary: dict[str, Any]) -> str:
    return (
        f"ash batches: {summary['batches']} ({summary['ready']} ready,"
        f" {summary['washing']} washing),"
        f" {summary['remaining_grams']} g ready ash, attention"
        f" {', '.join(summary['attention']) or 'none'}"
    )


def terrasig_batch_line(row: dict[str, Any]) -> str:
    last_sg = row["last_sg_hundredths"]
    sg_text = f"{int(last_sg) / 100:.2f}" if last_sg is not None else "-"
    return (
        f"{row['code']} | {row['status']} {row['colour']} sig from"
        f" {row['clay_name']}, {row['siphons']} siphons, last SG {sg_text},"
        f" yield {row['yield_ml']} ml ({row['yield_pct']}%),"
        f" remaining {row['remaining_ml']} ml, best sheen {row['best_sheen']}"
    )


def terrasig_attention_line(row: dict[str, Any]) -> str:
    return f"{terrasig_batch_line(row)} [{', '.join(row['reasons'])}]"


def terrasig_siphon_line(row: dict[str, Any]) -> str:
    return (
        f"{row['batch_code']} siphon {row['siphon_no']} {row['layer']}"
        f" {row['siphoned_on']}: {row['volume_ml']} ml at SG"
        f" {int(row['sg_hundredths']) / 100:.2f} after"
        f" {row['settle_hours']} h settling"
    )


def terrasig_burnish_line(row: dict[str, Any]) -> str:
    return (
        f"{row['batch_code']} ({row['colour']}) {row['coats']} coats"
        f" cone {row['cone']}: {row['verdict']} sheen {row['sheen']}/10"
        f" on {row['tested_on']}"
    )


def terrasig_report_text(report: dict[str, Any]) -> str:
    lines = [
        f"{c['clay_name']} ({c['colour']}): {c['batches']} batches,"
        f" yield {c['yield_ml']} ml ({c['yield_pct']}%),"
        f" remaining {c['remaining_ml']} ml"
        for c in report["clays"]
    ]
    if not lines:
        lines.append("no sig batches")
    lines.extend(
        f"  burnish verdict {v['verdict']}: {v['tests']}"
        f" (avg sheen {v['avg_sheen']})"
        for v in report["verdicts"]
    )
    lines.extend(f"  warning: {w}" for w in report["warnings"])
    return "\n".join(lines)


def terrasig_summary_text(summary: dict[str, Any]) -> str:
    return (
        f"sig batches: {summary['batches']} ({summary['ready']} ready,"
        f" {summary['settling']} settling),"
        f" {summary['remaining_ml']} ml ready sig, attention"
        f" {', '.join(summary['attention']) or 'none'}"
    )


def sodafire_session_line(row: dict[str, Any]) -> str:
    return (
        f"{row['code']} | {row['status']} {row['agent']} in {row['kiln_code']}"
        f" ({row['kiln_fuel']}) cone {row['target_cone']},"
        f" introduced {row['introduced_grams']}/"
        f"{row['planned_charge_grams']} g"
        f" ({int(row['charge_g_per_litre_tenths']) / 10:.1f} g/L),"
        f" {row['results']} surfaces, corrosion {row['corrosion_rating']}"
    )


def sodafire_attention_line(row: dict[str, Any]) -> str:
    return f"{sodafire_session_line(row)} [{', '.join(row['reasons'])}]"


def sodafire_intro_line(row: dict[str, Any]) -> str:
    return (
        f"{row['session_code']} intro {row['intro_no']} {row['method']}:"
        f" {row['grams']} g at {row['temp_c']} C"
        f" via {row['port'] or 'floor'}"
    )


def sodafire_result_line(row: dict[str, Any]) -> str:
    return (
        f"{row['session_code']} ({row['agent']}) {row['piece_label']}:"
        f" {row['surface']} at {row['position'] or 'unrecorded position'}"
    )


def sodafire_report_text(report: dict[str, Any]) -> str:
    lines = [
        f"{a['agent']}: {a['sessions']} sessions," f" planned {a['planned_grams']} g"
        for a in report["agents"]
    ]
    if not lines:
        lines.append("no soda sessions")
    lines.extend(
        f"  surface {s['surface']}: {s['pieces']} pieces" for s in report["surfaces"]
    )
    lines.extend(
        f"  kiln {c['kiln_code']}: corrosion avg {c['avg_corrosion']}/5"
        f" worst {c['worst_corrosion']}/5 over {c['inspections']} inspections"
        for c in report["corrosion"]
    )
    lines.extend(f"  warning: {w}" for w in report["warnings"])
    return "\n".join(lines)


def sodafire_summary_text(summary: dict[str, Any]) -> str:
    return (
        f"soda sessions: {summary['sessions']} ({summary['planned']} planned,"
        f" {summary['fired']} fired),"
        f" {summary['introduced_grams']} g introduced, attention"
        f" {', '.join(summary['attention']) or 'none'}"
    )


def spraybooth_booth_line(row: dict[str, Any]) -> str:
    return (
        f"{row['code']} | {row['status']} {row['name']},"
        f" {row['filter_type']} filter {row['fan_cfm']} cfm,"
        f" filter {int(row['filter_minutes']) // 60}/"
        f"{int(row['filter_interval_minutes']) // 60} h,"
        f" {row['sessions']} sessions, {row['pieces_sprayed']} pieces,"
        f" reclaim {row['reclaim_pct']}%"
    )


def spraybooth_attention_line(row: dict[str, Any]) -> str:
    return f"{spraybooth_booth_line(row)} [{', '.join(row['reasons'])}]"


def spraybooth_session_line(row: dict[str, Any]) -> str:
    return (
        f"{row['booth_code']} {row['sprayed_on']} {row['glaze_name']}"
        f" via {row['gun']} at {int(row['pressure_bar_tenths']) / 10:.1f} bar"
        f" SG {int(row['sg_hundredths']) / 100:.2f}: {row['coats']} coats"
        f" on {row['pieces']} pieces in {row['minutes']} min,"
        f" reclaim {row['reclaim_grams']} g"
    )


def spraybooth_report_text(report: dict[str, Any]) -> str:
    lines = [
        f"{b['code']}: {b['sessions']} sessions,"
        f" {b['pieces_sprayed']} pieces, used {b['glaze_used_grams']} g,"
        f" reclaim {b['reclaim_grams']} g ({b['reclaim_pct']}%),"
        f" filter {b['filter_hours']} h"
        for b in report["booths"]
    ]
    if not lines:
        lines.append("no spray booths")
    lines.extend(
        f"  gun {g['gun']}: {g['sessions']} sessions, {g['pieces']} pieces"
        for g in report["guns"]
    )
    lines.extend(f"  warning: {w}" for w in report["warnings"])
    return "\n".join(lines)


def spraybooth_summary_text(summary: dict[str, Any]) -> str:
    return (
        f"spray booths: {summary['booths']} ({summary['active']} active),"
        f" {summary['sessions']} sessions,"
        f" {summary['pieces_sprayed']} pieces sprayed, attention"
        f" {', '.join(summary['attention']) or 'none'}"
    )


def kilnwash_batch_line(row: dict[str, Any]) -> str:
    return (
        f"{row['code']} | {row['status']} {row['name']}, cone {row['cone']},"
        f" alumina {int(row['alumina_tenths']) / 10:.1f}%"
        f" kaolin {int(row['kaolin_tenths']) / 10:.1f}%"
        f" silica {int(row['silica_tenths']) / 10:.1f}%,"
        f" {row['live_coats']} live coats, {row['coat_firings']} coat firings"
    )


def kilnwash_attention_line(row: dict[str, Any]) -> str:
    if "alumina_tenths" in row:
        return f"{kilnwash_batch_line(row)} [{', '.join(row['reasons'])}]"
    return (
        f"shelf {row['shelf_code']} coat from {row['batch_code']}"
        f" at {row['firings']} firings [{', '.join(row['reasons'])}]"
    )


def kilnwash_application_line(row: dict[str, Any]) -> str:
    return (
        f"{row['batch_code']} on shelf {row['shelf_code']}"
        f" {row['applied_on']}: {row['coats']} coats,"
        f" dried {row['dry_hours']} h, {row['firings']} firings"
        + (f", retired {row['retired_on']}" if row.get("retired_on") else "")
    )


def kilnwash_inspection_line(row: dict[str, Any]) -> str:
    verdict = "coat retired" if row["retired"] else "coat stays in service"
    return (
        f"shelf {row['shelf_code']} inspected {row['result']}"
        f" at {row['firings']} firings: {verdict}"
    )


def kilnwash_report_text(report: dict[str, Any]) -> str:
    lines = [
        f"{b['code']}: cone {b['cone']}, {b['applications']} applications,"
        f" {b['live_coats']} live coats, {b['coat_firings']} coat firings"
        for b in report["batches"]
    ]
    if not lines:
        lines.append("no wash batches")
    lines.extend(
        f"  shelf {s['shelf_code']}: {s['firings']} firings" f" since {s['applied_on']}"
        for s in report["live_shelves"]
    )
    lines.extend(
        f"  inspection {r['result']}: {r['inspections']}" for r in report["inspections"]
    )
    lines.extend(f"  warning: {w}" for w in report["warnings"])
    return "\n".join(lines)


def kilnwash_summary_text(summary: dict[str, Any]) -> str:
    return (
        f"wash batches: {summary['batches']} ({summary['active']} active),"
        f" {summary['applications']} applications,"
        f" {summary['live_coats']} live coats, attention"
        f" {', '.join(summary['attention']) or 'none'}"
    )


def bucket_forecast_line(row: dict[str, Any]) -> str:
    if row["verdict"] == "no_recent_use":
        return (
            f"{row['bucket_code']} ({row['glaze_code']}):"
            f" {row['volume_ml']}ml, no dips in the last"
            f" {row['window_days']} days"
        )
    return (
        f"{row['bucket_code']} ({row['glaze_code']}):"
        f" {row['volume_ml']}ml at {row['ml_per_day']}ml/day"
        f" ({row['dips_in_window']} dips), about {row['dips_left']} dips"
        f" / {row['days_left']} days left, empty {row['empty_on']},"
        f" top up {row['top_up_ml']}ml [{row['verdict']}]"
    )
