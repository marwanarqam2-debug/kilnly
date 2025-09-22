"""Materials, stock, reclaim, blends and clay preparation equipment."""

from __future__ import annotations

from typing import Any

from .values import format_money, format_tenths


def material_line(material: dict[str, Any]) -> str:
    parts = [
        f"#{material['id']} {material['code']}",
        str(material["name"]),
        str(material["kind"]),
        f"{material['stock_grams']}g in stock",
        str(material["status"]),
    ]
    if material["hazard"] != "none":
        parts.append(f"{material['hazard']} hazard")
    if material["clay_code"]:
        parts.append(f"clay {material['clay_code']}")
    if material["supplier"]:
        parts.append(f"from {material['supplier']}")
    if material["average_cost_cents_per_kg"]:
        parts.append(
            f"avg {format_money(int(material['average_cost_cents_per_kg']))}/kg"
        )
        parts.append(f"value {format_money(int(material['stock_value_cents']))}")
    if material["below_reorder"]:
        parts.append(f"REORDER (level {material['reorder_grams']}g)")
    if material.get("movement_grams") is not None:
        parts.append(f"moved {material['movement_grams']:+d}g")
    return " | ".join(parts)


def movement_line(movement: dict[str, Any]) -> str:
    line = (
        f"{movement['on_date']} {movement['kind']}" f" {movement['signed_grams']:+d}g"
    )
    if movement["unit_cost_cents_per_kg"]:
        line += f" at {format_money(int(movement['unit_cost_cents_per_kg']))}/kg"
    if movement["reference"]:
        line += f" ({movement['reference']})"
    if movement["note"]:
        line += f": {movement['note']}"
    return line


def reorder_line(row: dict[str, Any]) -> str:
    line = (
        f"{row['code']} {row['name']}: {row['stock_grams']}g left"
        f" (reorder at {row['reorder_grams']}g),"
        f" order {row['suggested_grams']}g"
        f" ~{format_money(int(row['estimated_cost_cents']))}"
    )
    if row.get("expired_lot_grams"):
        line += (
            f"; {row['expired_lot_grams']}g in expired lots,"
            f" only {row['usable_grams']}g usable"
        )
    if row.get("expiring_lot_grams"):
        line += f"; {row['expiring_lot_grams']}g expiring soon"
    return line


def stock_summary_text(summary: dict[str, Any]) -> str:
    lines = [
        f"stock value {format_money(int(summary['total_value_cents']))},"
        f" {summary['below_reorder']} below reorder,"
        f" {summary['hazardous']} hazardous"
    ]
    for kind in sorted(summary["by_kind"]):
        bucket = summary["by_kind"][kind]
        lines.append(
            f"  {kind}: {bucket['materials']} materials,"
            f" {bucket['stock_grams']}g,"
            f" {format_money(int(bucket['value_cents']))}"
        )
    return "\n".join(lines)


def reclaim_line(batch: dict[str, Any]) -> str:
    parts = [
        f"#{batch['id']} {batch['code']}",
        f"clay {batch['clay_code']}",
        str(batch["source"]),
        str(batch["status"]),
        f"{batch['contributed_grams']}g in",
        f"{batch['remaining_grams']}g left",
    ]
    if batch["moisture_tenths"] is not None:
        parts.append(
            f"moisture {format_tenths(int(batch['moisture_tenths']))}"
            f" (target {format_tenths(int(batch['target_moisture_tenths']))})"
        )
        if batch["water_to_remove_grams"]:
            parts.append(f"{batch['water_to_remove_grams']}g water to remove")
        if batch["estimated_drying_days"]:
            parts.append(f"~{batch['estimated_drying_days']} drying days")
    if batch["saved_cents"]:
        parts.append(f"saved {format_money(int(batch['saved_cents']))}")
    if batch.get("drawn_grams"):
        parts.append(
            f"drew {batch['drawn_grams']}g"
            f" (saved {format_money(int(batch['drawn_saved_cents']))})"
        )
    return " | ".join(parts)


def contribution_line(row: dict[str, Any]) -> str:
    line = f"{row['on_date']} {row['grams']}g"
    if row["piece_code"]:
        line += f" from piece {row['piece_code']}"
    if row["note"]:
        line += f": {row['note']}"
    return line


def blend_text(verdict: dict[str, Any]) -> str:
    band = "within the ready band" if verdict["within_ready_band"] else "not ready"
    return (
        f"{verdict['batch_a']} + {verdict['batch_b']}"
        f" ({verdict['clay_code']}): {verdict['total_grams']}g at"
        f" {format_tenths(int(verdict['blended_moisture_tenths']))} moisture,"
        f" target {format_tenths(int(verdict['target_moisture_tenths']))}"
        f" — {band}, {verdict['water_to_remove_grams']}g water to remove"
    )


def stale_reclaim_line(row: dict[str, Any]) -> str:
    return (
        f"{row['code']} clay {row['clay_code']}: {row['status']} for"
        f" {row['days_in_stage']} days (stale after"
        f" {row['stale_after_days']}), {row['remaining_grams']}g"
    )


def reclaim_summary_text(summary: dict[str, Any]) -> str:
    lines = [
        f"ready {summary['ready_grams']}g, recovered"
        f" {summary['recovered_grams']}g, saved"
        f" {format_money(int(summary['saved_cents']))},"
        f" {summary['stale']} stale"
    ]
    for status in sorted(summary["by_status"]):
        bucket = summary["by_status"][status]
        lines.append(
            f"  {status}: {bucket['batches']} batches,"
            f" {bucket['contributed_grams']}g in,"
            f" {bucket['remaining_grams']}g left"
        )
    for clay in sorted(summary["by_clay"]):
        bucket = summary["by_clay"][clay]
        lines.append(
            f"  clay {clay}: {bucket['used_grams']}g reused,"
            f" saved {format_money(int(bucket['saved_cents']))}"
        )
    return "\n".join(lines)


def delivery_line(delivery: dict[str, Any]) -> str:
    parts = [
        f"#{delivery['id']} {delivery['code']}",
        str(delivery["supplier"]),
        str(delivery["status"]),
        f"{delivery['line_count']} lines",
        f"{delivery['stocked_grams']}g stocked",
        format_money(int(delivery["total_cost_cents"])),
    ]
    if delivery["reference"]:
        parts.append(f"ref {delivery['reference']}")
    if delivery["damaged_grams"]:
        parts.append(f"{delivery['damaged_grams']}g damaged")
    if delivery["received_on"]:
        parts.append(f"received {delivery['received_on']}")
    elif delivery["expected_on"]:
        parts.append(f"expected {delivery['expected_on']}")
    return " | ".join(parts)


def delivery_text(delivery: dict[str, Any]) -> str:
    lines = [delivery_line(delivery)]
    for line in delivery["lines"]:
        text = f"  {line['material_code']} lot {line['lot_code']}:" f" {line['grams']}g"
        if line["damaged_grams"]:
            text += f" ({line['damaged_grams']}g damaged, not stocked)"
        text += (
            f" at {format_money(int(line['unit_cost_cents_per_kg']))}/kg"
            f" = {format_money(int(line['line_cost_cents']))}"
        )
        if line["expires_on"]:
            text += f", expires {line['expires_on']}"
        lines.append(text)
    return "\n".join(lines)


def lot_line(lot: dict[str, Any]) -> str:
    parts = [
        f"#{lot['id']} {lot['material_code']} lot {lot['lot_code']}",
        f"{lot['remaining_grams']}g of {lot['grams_received']}g left",
        str(lot["state"]),
        f"received {lot['received_on']}",
    ]
    if lot["expires_on"]:
        parts.append(f"expires {lot['expires_on']}")
    if lot.get("days_left") is not None:
        parts.append(f"{lot['days_left']} days left")
    if lot["remaining_value_cents"]:
        parts.append(f"value {format_money(int(lot['remaining_value_cents']))}")
    if lot["writeoff_note"]:
        parts.append(str(lot["writeoff_note"]))
    return " | ".join(parts)


def stocktake_line(session: dict[str, Any]) -> str:
    parts = [
        f"#{session['id']} {session['code']}",
        str(session["status"]),
        f"started {session['started_on']}",
        f"{session['counted_materials']} counted",
        f"{session['variance_lines']} variances",
        f"net {session['net_variance_grams']:+d}g"
        f" ({format_money(int(session['net_variance_value_cents']))})",
    ]
    if session["closed_on"]:
        parts.append(f"closed {session['closed_on']}")
    return " | ".join(parts)


def stocktake_text(session: dict[str, Any]) -> str:
    lines = [stocktake_line(session)]
    for line in session["lines"]:
        text = (
            f"  {line['material_code']}: counted {line['counted_grams']}g"
            f" against {line['expected_grams']}g expected"
            f" ({line['variance_grams']:+d}g,"
            f" {format_money(int(line['variance_value_cents']))})"
        )
        if line["reason"]:
            text += f" — {line['reason']}"
        lines.append(text)
    return "\n".join(lines)


def receiving_summary_text(summary: dict[str, Any]) -> str:
    return (
        f"deliveries: {summary['deliveries']}"
        f" ({summary['draft_deliveries']} draft,"
        f" {summary['received_deliveries']} received for"
        f" {format_money(int(summary['received_cost_cents']))},"
        f" {summary['damaged_grams']}g damaged);"
        f" lots: {summary['lots']} ({summary['lots_expiring']} expiring,"
        f" {summary['lots_expired']} expired worth"
        f" {format_money(int(summary['expired_value_cents']))});"
        f" open stocktake: {summary['open_stocktake'] or 'none'}"
    )


def mold_line(row: dict[str, Any]) -> str:
    parts = [
        f"#{row['id']} {row['code']}",
        f"{row['parts']}-part {row['form']}",
        str(row["plaster_type"]),
        str(row["status"]),
        f"{row['total_pours']} pours",
        f"{row['pours_since_recondition']}/"
        f"{row['max_pours_before_recondition']} since recondition",
        f"{row['lifetime_left']} lifetime left",
    ]
    if row.get("recondition_due"):
        parts.append("RECONDITION DUE")
    if row.get("rest_until") and row["status"] == "drying":
        parts.append(f"resting until {row['rest_until']}")
    if row.get("demolded"):
        parts.append(f"defect rate {format_tenths(int(row['defect_rate_tenths']))}")
    if row["notes"]:
        parts.append(str(row["notes"]))
    return " | ".join(parts)


def slip_line(row: dict[str, Any]) -> str:
    parts = [
        f"#{row['id']} {row['code']}",
        f"clay {row['clay_code']}",
        f"gravity {row['gravity']}",
        f"viscosity {row['viscosity_seconds']}s",
        f"{row['volume_litres']}L",
        str(row["status"]),
        f"mixed {row['mixed_on']}",
    ]
    if row["deflocculant_tenths"]:
        parts.append(f"deflocculant {format_tenths(int(row['deflocculant_tenths']))}")
    if row.get("demolded"):
        parts.append(f"defect rate {format_tenths(int(row['defect_rate_tenths']))}")
    return " | ".join(parts)


def pour_line(row: dict[str, Any]) -> str:
    parts = [
        f"#{row['id']} {row['code']}",
        f"mold {row['mold_code']}",
        f"slip {row['slip_code']}",
        str(row["member_code"]),
        str(row["status"]),
        f"dwell {row['dwell_minutes']}m",
        f"wall {row['wall_mm']}mm",
        f"poured {row['poured_at']}",
    ]
    if row.get("piece_code"):
        parts.append(f"piece {row['piece_code']}")
    if row.get("late_demold"):
        parts.append("LATE DEMOLD")
    if row.get("defects"):
        parts.append(
            "defects: "
            + ", ".join(f"{d['kind']} ({d['severity']})" for d in row["defects"])
        )
    return " | ".join(parts)


def pour_text(row: dict[str, Any]) -> str:
    lines = [pour_line(row)]
    timing = []
    if row["drained_at"]:
        timing.append(f"drained {row['drained_at']}")
    if row["demolded_at"]:
        timing.append(f"demolded {row['demolded_at']}")
    if timing:
        lines.append("  " + ", ".join(timing))
    for defect in row["defects"]:
        line = f"  {defect['recorded_on']} {defect['kind']}" f" ({defect['severity']})"
        if defect["note"]:
            line += f" — {defect['note']}"
        lines.append(line)
    return "\n".join(lines)


def casting_summary_text(summary: dict[str, Any]) -> str:
    by_status = (
        ", ".join(f"{k} {v}" for k, v in sorted(summary["molds_by_status"].items()))
        or "none"
    )
    return (
        f"casting: {summary['molds']} molds ({by_status}),"
        f" {summary['recondition_due']} due reconditioning;"
        f" {summary['slip_batches']} slip batches"
        f" ({int(summary['slip_volume_tenths']) / 10}L active);"
        f" {summary['pours']} pours, {summary['demolded']} demolded,"
        f" {summary['scrapped']} scrapped, defect rate"
        f" {format_tenths(int(summary['defect_rate_tenths']))}"
    )


def lab_batch_line(row: dict[str, Any]) -> str:
    parts = [
        f"#{row['id']} {row['code']}",
        f"clay {row['clay_code']}",
        str(row["status"]),
        f"{int(row['quantity_kg_tenths']) / 10}kg",
        f"received {row['received_on']}",
        f"{len(row['tests'])} bars",
    ]
    if row["latest_verdict"]:
        parts.append(f"latest {row['latest_verdict']}")
    if row["supplier_lot"]:
        parts.append(f"lot {row['supplier_lot']}")
    return " | ".join(parts)


def lab_batch_text(row: dict[str, Any]) -> str:
    lines = [lab_batch_line(row)]
    lines.append(
        f"  usable {'yes' if row['usable'] else 'no'},"
        f" {row['pieces_thrown']} pieces thrown from it"
    )
    for test in row["tests"]:
        lines.append(
            f"  {test['code']} {test['tested_on']} cone {test['cone']}:"
            f" total shrinkage"
            f" {format_tenths(int(test['total_shrinkage_tenths']))},"
            f" absorption {format_tenths(int(test['absorption_tenths']))}"
            f" -> {test['verdict']}"
            + (f" ({test['reasons']})" if test["reasons"] else "")
        )
    if row["decision_note"]:
        lines.append(f"  decision: {row['decision_note']}")
    if row["notes"]:
        lines.append(f"  {row['notes']}")
    return "\n".join(lines)


def lab_test_line(row: dict[str, Any]) -> str:
    return (
        f"#{row['id']} {row['code']} | batch {row['batch_code']}"
        f" | clay {row['clay_code']} | cone {row['cone']}"
        f" | shrinkage {format_tenths(int(row['total_shrinkage_tenths']))}"
        f" (spec {format_tenths(int(row['spec_shrinkage_tenths']))})"
        f" | absorption {format_tenths(int(row['absorption_tenths']))}"
        f" (spec {format_tenths(int(row['spec_absorption_tenths']))})"
        f" | {row['verdict']}"
    )


def lab_test_text(row: dict[str, Any]) -> str:
    lines = [lab_test_line(row)]
    lines.append(
        f"  bar {int(row['wet_tenths_mm']) / 10}mm wet ->"
        f" {int(row['dry_tenths_mm']) / 10}mm dry ->"
        f" {int(row['fired_tenths_mm']) / 10}mm fired;"
        f" drying {format_tenths(int(row['drying_shrinkage_tenths']))},"
        f" firing {format_tenths(int(row['firing_shrinkage_tenths']))}"
    )
    lines.append(
        f"  weights {int(row['dry_weight_tenths_g']) / 10}g dry,"
        f" {int(row['saturated_weight_tenths_g']) / 10}g saturated;"
        f" tested {row['tested_on']}"
    )
    if row["reasons"]:
        lines.append(f"  failed: {row['reasons']}")
    if row.get("batch_status"):
        lines.append(f"  batch now {row['batch_status']}")
    if row["notes"]:
        lines.append(f"  {row['notes']}")
    return "\n".join(lines)


def lab_pending_line(row: dict[str, Any]) -> str:
    return (
        f"{row['batch_code']} | clay {row['clay_code']} | {row['status']}"
        f" | received {row['received_on']} ({row['age_days']}d ago)"
        f" | {row['tests']} bars"
        f" | latest {row['latest_verdict'] or 'untested'}"
    )


def lab_flagged_line(row: dict[str, Any]) -> str:
    parts = [f"clay {row['clay_code']}"]
    if row["quarantined_batches"]:
        parts.append("quarantined " + ", ".join(row["quarantined_batches"]))
    if row["rejected_batches"]:
        parts.append("rejected " + ", ".join(row["rejected_batches"]))
    parts.append(f"{row['accepted_batches']} accepted batches")
    return " | ".join(parts)


def lab_trend_text(report: dict[str, Any]) -> str:
    if not report["tests"]:
        return f"clay {report['clay_code']}: no lab tests yet"
    lines = [
        f"clay {report['clay_code']}: {report['tests']} bars,"
        f" pass rate {format_tenths(int(report['pass_rate_tenths']))},"
        f" avg shrinkage"
        f" {format_tenths(int(report['avg_total_shrinkage_tenths']))}"
        f" (spec {format_tenths(int(report['spec_shrinkage_tenths']))},"
        f" drift {int(report['shrinkage_drift_tenths']) / 10:+.1f} points),"
        f" avg absorption"
        f" {format_tenths(int(report['avg_absorption_tenths']))}"
        f" (spec {format_tenths(int(report['spec_absorption_tenths']))})"
    ]
    for entry in report["series"]:
        lines.append(
            f"  {entry['tested_on']} {entry['test_code']}"
            f" batch {entry['batch_code']} cone {entry['cone']}:"
            f" shrinkage"
            f" {format_tenths(int(entry['total_shrinkage_tenths']))},"
            f" absorption {format_tenths(int(entry['absorption_tenths']))}"
            f" -> {entry['verdict']}"
        )
    return "\n".join(lines)


def lab_summary_text(summary: dict[str, Any]) -> str:
    by_status = (
        ", ".join(f"{k} {v}" for k, v in sorted(summary["batches_by_status"].items()))
        or "none"
    )
    return (
        f"clay lab: {summary['batches']} batches ({by_status}),"
        f" {summary['tests']} bars, pass rate"
        f" {format_tenths(int(summary['pass_rate_tenths']))};"
        f" {summary['pending_decisions']} awaiting decision,"
        f" {summary['flagged_clays']} flagged clays,"
        f" {int(summary['accepted_kg_tenths']) / 10}kg accepted"
    )


def _lab_text(row: dict[str, Any]) -> str:
    lab = row["lab"]
    return f"L*{lab[0]:.2f} a*{lab[1]:.2f} b*{lab[2]:.2f}"


def blend_experiment_line(row: dict[str, Any]) -> str:
    base = f" base {row['base_glaze_code']}" if row["base_glaze_code"] else ""
    best = (
        f" best {row['best_point']} ({row['best_rating']}/5)"
        if row["best_point"]
        else ""
    )
    return (
        f"{row['code']} | {row['name']} | {row['kind']}{base}"
        f" on {row['clay_code']} cone {row['cone']} | {row['status']}"
        f" | {row['assessed_count']}/{row['point_count']} assessed{best}"
    )


def blend_experiment_text(row: dict[str, Any]) -> str:
    lines = [blend_experiment_line(row)]
    if row["kind"] == "line":
        lines.append(
            f"  {row['material_a']} {format_tenths(int(row['from_tenths']))}"
            f" to {format_tenths(int(row['to_tenths']))}"
            f" in {row['steps']} steps, {row['batch_grams']} g batches"
        )
    else:
        lines.append(
            f"  corners {row['material_a']} / {row['material_b']}"
            f" / {row['material_c']}, {row['divisions']} divisions,"
            f" {row['batch_grams']} g batches"
        )
    for point in row["points"]:
        shares = "/".join(format_tenths(int(s)) for s in point["shares_tenths"])
        grams = "/".join(f"{g}g" for g in point["grams"])
        rating = (
            f" rated {point['rating']}/5 {point['surface']}"
            if point["rating"] is not None
            else ""
        )
        lines.append(f"  {point['label']} {shares} ({grams}){rating}")
    return "\n".join(lines)


def blend_promoted_text(row: dict[str, Any]) -> str:
    ingredients = ", ".join(
        f"{i['material']} {format_tenths(int(i['pct_tenths']))}"
        for i in row["ingredients"]
    )
    return (
        f"{row['code']} | {row['name']} | draft glaze cone"
        f" {row['cone_min']}-{row['cone_max']} {row['finish']}"
        f" | {ingredients}"
    )


def blend_report_text(result: dict[str, Any]) -> str:
    centroid = (
        " centroid " + "/".join(f"{v:.1f}%" for v in result["centroid_pct"])
        if result["centroid_pct"]
        else ""
    )
    promotable = (
        " promotable " + ", ".join(result["promotable"]) if result["promotable"] else ""
    )
    return (
        f"{result['code']} {result['name']}: {result['kind']}"
        f" cone {result['cone']}, {result['assessed']}/{result['points']}"
        f" assessed, best {result['best_point'] or '-'}"
        f"{centroid}{promotable}"
    )


def blend_summary_text(summary: dict[str, Any]) -> str:
    by_status = (
        ", ".join(f"{k} {v}" for k, v in sorted(summary["by_status"].items())) or "none"
    )
    return (
        f"blends: {summary['experiments']} experiments ({by_status}),"
        f" {summary['assessed_points']}/{summary['points']} points assessed"
        f" ({format_tenths(int(summary['assessed_rate_tenths']))})"
    )


def bodyblend_line(row: dict[str, Any]) -> str:
    cone = (
        f"cone {row['cone_min']}-{row['cone_max']}"
        if row["cone_overlap"]
        else "no shared cone"
    )
    shrink = (
        format_tenths(int(row["shrinkage_tenths"]))
        if row["shrinkage_tenths"] is not None
        else "-"
    )
    return (
        f"{row['code']} | {row['name']} | {row['status']} | {cone}"
        f" | shrinkage {shrink}"
        f" | recipe {format_tenths(int(row['recipe_tenths']))}"
        f" | {row['batch_count']} batches"
    )


def bodyblend_text(row: dict[str, Any]) -> str:
    lines = [bodyblend_line(row)]
    for component in row["components"]:
        lines.append(
            f"  {component['clay_code']}"
            f" {format_tenths(int(component['pct_tenths']))}"
        )
    if row["absorption_tenths"] is not None:
        lines.append(
            f"  absorption {format_tenths(int(row['absorption_tenths']))},"
            f" grog {format_tenths(int(row['grog_tenths']))},"
            f" {format_money(int(row['price_cents_per_kg']))}/kg,"
            f" age {row['aging_days']} days"
        )
    return "\n".join(lines)


def bodyblend_batch_line(row: dict[str, Any]) -> str:
    ready = f" ready {row['ready_on']}" if row["ready_on"] else ""
    return (
        f"{row['code']} | {row['blend_code']} | {row['status']}"
        f" | {row['remaining_grams']}/{row['total_grams']} g left"
        f" | cost {format_money(int(row['cost_cents']))}{ready}"
    )


def bodyblend_batch_text(row: dict[str, Any]) -> str:
    lines = [bodyblend_batch_line(row)]
    for part in row["split"]:
        lines.append(
            f"  {part['clay_code']}"
            f" {format_tenths(int(part['pct_tenths']))} = {part['grams']} g"
        )
    for draw in row["draws"]:
        lines.append(
            f"  drew {draw['grams']} g on {draw['drawn_on']}"
            f" {draw['purpose']}".rstrip()
        )
    return "\n".join(lines)


def bodyblend_plan_text(result: dict[str, Any]) -> str:
    food = "food-ware ok" if result["food_ware_ok"] else "not for food ware"
    return (
        f"{result['code']}: throw {result['wet_mm']} mm wet for"
        f" {result['fired_mm']} mm fired"
        f" (shrinkage {format_tenths(int(result['shrinkage_tenths']))}),"
        f" cone {result['cone_min']}-{result['cone_max']}, {food}"
    )


def bodyblend_compare_text(result: dict[str, Any]) -> str:
    diffs = ", ".join(
        f"{field} {value:+d}" for field, value in sorted(result["differences"].items())
    )
    return f"{result['first']} -> {result['second']}: {diffs or 'identical'}"


def bodyblend_summary_text(summary: dict[str, Any]) -> str:
    by_status = (
        ", ".join(f"{k} {v}" for k, v in sorted(summary["batches_by_status"].items()))
        or "none"
    )
    return (
        f"clay blends: {summary['active_blends']}/{summary['blends']} active,"
        f" {summary['batches']} batches ({by_status}),"
        f" {summary['ready_grams']} g ready,"
        f" shelf value {format_money(int(summary['shelf_value_cents']))}"
    )


def wildclay_line(row: dict[str, Any]) -> str:
    return (
        f"{row['code']} | {row['status']} {row['source_name']}, dug"
        f" {row['collected_on']} by {row['collector_code']},"
        f" raw {row['raw_tenths_kg']} tenths kg, processed"
        f" {row['processed_tenths_kg']} (yield {row['yield_pct']}%),"
        f" screen {row['contaminant_screen']}, tests {row['tests']}"
        f" ({row['passing_tests']} passing), available"
        f" {row['available_tenths_kg']} tenths kg"
    )


def wildclay_attention_line(row: dict[str, Any]) -> str:
    return f"{wildclay_line(row)} [{', '.join(row['reasons'])}]"


def wildclay_step_line(row: dict[str, Any]) -> str:
    mesh = f" mesh {row['mesh']}" if row["mesh"] else ""
    return (
        f"{row['batch_code']} {row['step']}{mesh} {row['step_on']}:"
        f" {row['input_tenths_kg']} -> {row['output_tenths_kg']} tenths kg"
    )


def wildclay_test_line(row: dict[str, Any]) -> str:
    verdict = "passing" if row["passing"] else "failing"
    return (
        f"{row['batch_code']} cone {row['cone']}: shrinkage"
        f" {row['shrinkage_tenths']} tenths %, absorption"
        f" {row['absorption_tenths']} tenths % -> {verdict}"
    )


def wildclay_draw_line(row: dict[str, Any]) -> str:
    return (
        f"{row['batch_code']} drawn {row['amount_tenths_kg']} tenths kg"
        f" by {row['member_code']} {row['drawn_on']},"
        f" {row['available_tenths_kg']} left"
    )


def wildclay_history_text(history: dict[str, Any]) -> str:
    lines = [wildclay_line(history["batch"])]
    lines.extend("  " + wildclay_step_line(s) for s in history["steps"])
    lines.extend("  " + wildclay_test_line(t) for t in history["tests"])
    lines.extend(
        f"  drawn {d['amount_tenths_kg']} tenths kg by"
        f" {d['member_code']} {d['drawn_on']}"
        for d in history["draws"]
    )
    return "\n".join(lines)


def wildclay_report_text(report: dict[str, Any]) -> str:
    lines = [
        f"{b['batch_code']} ({b['status']}) {b['source_name']}: yield"
        f" {b['yield_pct']}%, tests {b['passing_tests']}/{b['tests']}"
        f" passing, mean shrinkage {b['mean_shrinkage_tenths']} tenths %,"
        f" available {b['available_tenths_kg']} tenths kg"
        for b in report["batches"]
    ]
    if not lines:
        lines.append("no wild clay batches")
    lines.extend(f"  warning: {w}" for w in report["warnings"])
    return "\n".join(lines)


def wildclay_summary_text(summary: dict[str, Any]) -> str:
    by_status = ", ".join(f"{k} {v}" for k, v in sorted(summary["by_status"].items()))
    return (
        f"wild clay batches: {summary['batches']} ({by_status}),"
        f" {summary['available_tenths_kg']} tenths kg approved available,"
        f" attention {', '.join(summary['attention']) or 'none'}"
    )


def extruder_die_line(row: dict[str, Any]) -> str:
    return (
        f"{row['code']} | {row['status']} {row['shape']}"
        f" {row['width_mm']}x{row['height_mm']} mm {row['material']},"
        f" wear {row['wear_rating']}/100, {row['runs']} runs,"
        f" {row['total_cuts']} cuts"
    )


def extruder_attention_line(row: dict[str, Any]) -> str:
    return f"{extruder_die_line(row)} [{', '.join(row['reasons'])}]"


def extruder_run_line(row: dict[str, Any]) -> str:
    return (
        f"{row['code']} | {row['run_on']} die {row['die_code']} clay"
        f" {row['clay_code']} moisture {row['moisture_tenths']} tenths %,"
        f" {row['cuts']} cuts of {row['cut_length_mm']} mm"
        f" (finished {row['finished_cut_mm']} mm), offcut"
        f" {row['offcut_mm']} mm, defect {row['defect']}"
        f" x{row['defect_count']}, good {row['good_cuts']}"
    )


def extruder_report_text(report: dict[str, Any]) -> str:
    lines = [
        f"{d['die_code']} ({d['status']}) {d['shape']}: {d['runs']} runs,"
        f" {d['cuts']} cuts, defects {d['defect_pct']}%,"
        f" mean moisture {d['mean_moisture_tenths']} tenths %,"
        f" wear {d['wear_rating']}/100"
        for d in report["dies"]
    ]
    if not lines:
        lines.append("no extruder dies")
    lines.extend(f"  warning: {w}" for w in report["warnings"])
    return "\n".join(lines)


def extruder_summary_text(summary: dict[str, Any]) -> str:
    return (
        f"extruder dies: {summary['dies']} ({summary['active']} active,"
        f" {summary['worn']} worn), {summary['runs']} runs,"
        f" {summary['cuts']} cuts, attention"
        f" {', '.join(summary['attention']) or 'none'}"
    )


def slabroller_roller_line(row: dict[str, Any]) -> str:
    return (
        f"{row['code']} | {row['status']} {row['drive']}"
        f" bed {row['bed_width_mm']}x{row['bed_length_mm']} mm"
        f" rolls {row['min_thickness_mm']}-{row['max_thickness_mm']} mm,"
        f" {row['runs']} runs, {row['slabs']} slabs,"
        f" defects {row['defect_pct']}%"
    )


def slabroller_attention_line(row: dict[str, Any]) -> str:
    return f"{slabroller_roller_line(row)} [{', '.join(row['reasons'])}]"


def slabroller_run_line(row: dict[str, Any]) -> str:
    return (
        f"{row['code']} | {row['run_on']} roller {row['roller_code']} clay"
        f" {row['clay_code']} {row['slabs']} slabs"
        f" {row['slab_width_mm']}x{row['slab_length_mm']}x"
        f"{row['thickness_mm']} mm (fired {row['fired_width_mm']}x"
        f"{row['fired_length_mm']} mm) {row['texture']},"
        f" waste {row['waste_pct']}%, defect {row['defect']}"
        f" x{row['defect_count']}, good {row['good_slabs']}"
    )


def slabroller_service_line(row: dict[str, Any]) -> str:
    return (
        f"{row['serviced_on']} {row['roller_code']} {row['kind']}"
        f" gap error {row['gap_error_tenths_mm']} tenths mm"
    )


def slabroller_report_text(report: dict[str, Any]) -> str:
    lines = [
        f"{r['roller_code']} ({r['status']}) {r['drive']}: {r['runs']} runs,"
        f" {r['slabs']} slabs, defects {r['defect_pct']}%,"
        f" waste {r['waste_pct']}%, mean thickness"
        f" {r['mean_thickness_mm']} mm"
        for r in report["rollers"]
    ]
    if not lines:
        lines.append("no slab rollers")
    lines.extend(f"  warning: {w}" for w in report["warnings"])
    return "\n".join(lines)


def slabroller_summary_text(summary: dict[str, Any]) -> str:
    return (
        f"slab rollers: {summary['rollers']} ({summary['active']} active,"
        f" {summary['maintenance']} in maintenance), {summary['runs']} runs,"
        f" {summary['slabs']} slabs, attention"
        f" {', '.join(summary['attention']) or 'none'}"
    )


def ballmill_mill_line(row: dict[str, Any]) -> str:
    return (
        f"{row['code']} | {row['status']} {row['jar_material']} jar"
        f" {row['jar_volume_ml']} ml, {row['media_type']} media"
        f" {row['media_grams']} g ({row['media_charge_pct']}% of charge),"
        f" {row['runs']} runs"
    )


def ballmill_attention_line(row: dict[str, Any]) -> str:
    return f"{ballmill_mill_line(row)} [{', '.join(row['reasons'])}]"


def ballmill_run_line(row: dict[str, Any]) -> str:
    return (
        f"{row['code']} | {row['run_on']} mill {row['mill_code']} glaze"
        f" {row['glaze_code']} {row['dry_grams']} g dry + {row['water_ml']} ml"
        f" water, fill {row['fill_pct']}%, {row['duration_minutes']} min,"
        f" residue {row['residue_tenths_pct']} tenths % ({row['verdict']})"
    )


def ballmill_service_line(row: dict[str, Any]) -> str:
    return (
        f"{row['serviced_on']} {row['mill_code']} {row['kind']}"
        f" media +{row['media_added_grams']} g"
    )


def ballmill_report_text(report: dict[str, Any]) -> str:
    lines = [
        f"{m['mill_code']} ({m['status']}) {m['media_type']}: {m['runs']} runs,"
        f" {m['dry_grams']} g milled, mean residue"
        f" {m['mean_residue_tenths']} tenths %, mean fill"
        f" {m['mean_fill_pct']}%, {m['kg_per_hour']} kg/hour"
        for m in report["mills"]
    ]
    if not lines:
        lines.append("no ball mills")
    lines.extend(f"  warning: {w}" for w in report["warnings"])
    return "\n".join(lines)


def ballmill_summary_text(summary: dict[str, Any]) -> str:
    return (
        f"ball mills: {summary['mills']} ({summary['active']} active,"
        f" {summary['maintenance']} in maintenance), {summary['runs']} runs,"
        f" {summary['dry_grams']} g milled, attention"
        f" {', '.join(summary['attention']) or 'none'}"
    )


def wedging_station_line(row: dict[str, Any]) -> str:
    return (
        f"{row['code']} | {row['status']} {row['name']},"
        f" {row['surface']} surface,"
        f" {int(row['grams_since_renewal']) // 1000}/"
        f"{int(row['renewal_interval_grams']) // 1000} kg to renewal,"
        f" {row['sessions']} sessions, {row['failed_checks']} failed checks"
    )


def wedging_attention_line(row: dict[str, Any]) -> str:
    return f"{wedging_station_line(row)} [{', '.join(row['reasons'])}]"


def wedging_session_line(row: dict[str, Any]) -> str:
    verdict = "ready" if row["ready"] else "needs more wedging"
    return (
        f"{row['station_code']} {row['wedged_on']} {row['clay_name']}"
        f" via {row['method']} for {row['purpose']}:"
        f" {row['output_grams']} g at"
        f" {int(row['moisture_after_tenths']) / 10:.1f}% moisture,"
        f" {row['air_pockets']} pockets in {row['cuts']} cuts, {verdict}"
    )


def wedging_report_text(report: dict[str, Any]) -> str:
    lines = [
        f"{s['code']}: {s['sessions']} sessions, {s['wedged_kg']} kg wedged,"
        f" {s['failed_checks']} failed checks,"
        f" {s['since_renewal_kg']} kg since renewal"
        for s in report["stations"]
    ]
    if not lines:
        lines.append("no wedging stations")
    lines.extend(
        f"  method {m['method']}: {m['sessions']} sessions,"
        f" {m['pockets']} pockets found"
        for m in report["methods"]
    )
    lines.extend(
        f"  clay {c['clay_name']}: {c['sessions']} sessions,"
        f" avg {c['avg_moisture_pct']}% moisture"
        for c in report["clays"]
    )
    lines.extend(f"  warning: {w}" for w in report["warnings"])
    return "\n".join(lines)


def wedging_summary_text(summary: dict[str, Any]) -> str:
    return (
        f"wedging stations: {summary['stations']}"
        f" ({summary['active']} active), {summary['sessions']} sessions,"
        f" {summary['wedged_grams']} g wedged,"
        f" {summary['failed_checks']} failed checks, attention"
        f" {', '.join(summary['attention']) or 'none'}"
    )


def filterpress_press_line(row: dict[str, Any]) -> str:
    return (
        f"{row['code']} | {row['status']} {row['name']},"
        f" {row['plates']} plates of {row['plate_mm']} mm,"
        f" {row['cloth']} cloth, max"
        f" {int(row['max_pressure_tenths']) / 10:.1f} bar,"
        f" {row['cycles']} cycles, firm {row['success_pct']}%,"
        f" {row['cycles_since_service']}/"
        f"{row['service_interval_cycles']} cycles to service"
    )


def filterpress_attention_line(row: dict[str, Any]) -> str:
    return f"{filterpress_press_line(row)} [{', '.join(row['reasons'])}]"


def filterpress_cycle_line(row: dict[str, Any]) -> str:
    return (
        f"{row['press_code']} {row['pressed_on']} {row['clay_name']}:"
        f" {int(row['slurry_litres_tenths']) / 10:.1f} L at"
        f" {int(row['solids_tenths']) / 10:.1f}% solids,"
        f" {int(row['pressure_tenths']) / 10:.1f} bar for"
        f" {row['minutes']} min, cake"
        f" {int(row['cake_kg_tenths']) / 10:.1f} kg at"
        f" {int(row['cake_moisture_tenths']) / 10:.1f}% moisture,"
        f" recovery {row['recovery_pct']}%, {row['outcome']}"
    )


def filterpress_expected_line(row: dict[str, Any]) -> str:
    return (
        f"expected: {row['slurry_litres']} L at {row['solids_pct']}%"
        f" solids carries {row['dry_clay_kg']} kg dry clay,"
        f" making {row['expected_cake_kg']} kg of cake at"
        f" {row['cake_moisture_pct']}% moisture"
    )


def filterpress_report_text(report: dict[str, Any]) -> str:
    lines = [
        f"{p['code']}: {p['plates']} plates, {p['cloth']} cloth,"
        f" {p['cycles']} cycles, firm {p['success_pct']}%,"
        f" {p['cake_kg']} kg cake,"
        f" {p['cycles_since_service']} cycles since service"
        for p in report["presses"]
    ]
    if not lines:
        lines.append("no presses")
    lines.extend(f"  outcome {o['outcome']}: {o['cycles']}" for o in report["outcomes"])
    lines.extend(f"  warning: {w}" for w in report["warnings"])
    return "\n".join(lines)


def filterpress_summary_text(summary: dict[str, Any]) -> str:
    return (
        f"filter presses: {summary['presses']}"
        f" ({summary['active']} active), {summary['cycles']} cycles,"
        f" {summary['firm_cycles']} firm, {summary['cake_kg']} kg cake,"
        f" attention {', '.join(summary['attention']) or 'none'}"
    )


def pugmill_mill_line(row: dict[str, Any]) -> str:
    kind = "de-airing" if row["deairing"] else "plain"
    return (
        f"{row['code']} | {row['status']} {row['name']},"
        f" {row['barrel_mm']} mm barrel, {kind},"
        f" {int(row['motor_kw_tenths']) / 10:.1f} kW,"
        f" max {row['max_throughput_kg_h']} kg/h,"
        f" {row['runs']} runs, smooth {row['success_pct']}%,"
        f" {int(row['kg_since_service_tenths']) / 10:.1f}/"
        f"{int(row['service_interval_kg_tenths']) / 10:.1f} kg"
        " to service"
    )


def pugmill_attention_line(row: dict[str, Any]) -> str:
    return f"{pugmill_mill_line(row)} [{', '.join(row['reasons'])}]"


def pugmill_run_line(row: dict[str, Any]) -> str:
    return (
        f"{row['mill_code']} {row['ran_on']} {row['clay_name']}:"
        f" {int(row['input_kg_tenths']) / 10:.1f} kg at"
        f" {int(row['input_moisture_tenths']) / 10:.1f}% in,"
        f" {int(row['output_kg_tenths']) / 10:.1f} kg at"
        f" {int(row['output_moisture_tenths']) / 10:.1f}% out,"
        f" vacuum {int(row['vacuum_kpa_tenths']) / 10:.1f} kPa,"
        f" {row['throughput_kg_h']} kg/h,"
        f" {row['air_pockets']} pockets, {row['outcome']}"
    )


def pugmill_expected_line(row: dict[str, Any]) -> str:
    return (
        f"expected: {row['input_kg']} kg at"
        f" {row['input_moisture_pct']}% moisture carries"
        f" {row['dry_clay_kg']} kg dry clay, making"
        f" {row['expected_output_kg']} kg of log at"
        f" {row['output_moisture_pct']}% moisture"
    )


def pugmill_report_text(report: dict[str, Any]) -> str:
    lines = [
        f"{m['code']}: {m['barrel_mm']} mm barrel,"
        f" {'de-airing' if m['deairing'] else 'plain'},"
        f" {m['runs']} runs, smooth {m['success_pct']}%,"
        f" {m['output_kg']} kg pugged,"
        f" {m['kg_since_service']} kg since service"
        for m in report["mills"]
    ]
    if not lines:
        lines.append("no mills")
    lines.extend(f"  outcome {o['outcome']}: {o['runs']}" for o in report["outcomes"])
    lines.extend(f"  warning: {w}" for w in report["warnings"])
    return "\n".join(lines)


def pugmill_summary_text(summary: dict[str, Any]) -> str:
    return (
        f"pugmills: {summary['mills']}"
        f" ({summary['active']} active), {summary['runs']} runs,"
        f" {summary['smooth_runs']} smooth,"
        f" {summary['output_kg']} kg pugged,"
        f" attention {', '.join(summary['attention']) or 'none'}"
    )


def blunger_line(row: dict[str, Any]) -> str:
    return (
        f"{row['code']} | {row['status']} {row['name']},"
        f" {row['tank_litres']} L tank, {row['blade']},"
        f" {int(row['motor_kw_tenths']) / 10:.1f} kW, max"
        f" {int(row['max_solids_tenths']) / 10:.1f}% solids,"
        f" {row['batches']} batches, smooth {row['success_pct']}%,"
        f" {row['batches_since_service']}/"
        f"{row['service_interval_batches']} batches to service"
    )


def blunger_attention_line(row: dict[str, Any]) -> str:
    return f"{blunger_line(row)} [{', '.join(row['reasons'])}]"


def blunger_batch_line(row: dict[str, Any]) -> str:
    return (
        f"{row['blunger_code']} {row['batched_on']} {row['clay_name']}:"
        f" {int(row['dry_kg_tenths']) / 10:.1f} kg dry in"
        f" {int(row['water_litres_tenths']) / 10:.1f} L water,"
        f" {int(row['solids_tenths']) / 10:.1f}% solids, SG"
        f" {int(row['specific_gravity_hundredths']) / 100:.2f},"
        f" dose {int(row['dose_g_per_kg_tenths']) / 10:.1f} g/kg,"
        f" residue {int(row['sieve_residue_tenths']) / 10:.1f}%,"
        f" {row['outcome']}"
    )


def blunger_expected_line(row: dict[str, Any]) -> str:
    return (
        f"expected: {row['dry_kg']} kg dry clay at"
        f" {row['solids_pct']}% solids wants {row['water_litres']} L"
        f" of water, reading SG {row['expected_specific_gravity']}"
    )


def blunger_report_text(report: dict[str, Any]) -> str:
    lines = [
        f"{b['code']}: {b['tank_litres']} L tank, {b['blade']},"
        f" {b['batches']} batches, smooth {b['success_pct']}%,"
        f" {b['dry_kg']} kg dry clay,"
        f" {b['batches_since_service']} batches since service"
        for b in report["blungers"]
    ]
    if not lines:
        lines.append("no blungers")
    lines.extend(
        f"  outcome {o['outcome']}: {o['batches']}" for o in report["outcomes"]
    )
    lines.extend(f"  warning: {w}" for w in report["warnings"])
    return "\n".join(lines)


def blunger_summary_text(summary: dict[str, Any]) -> str:
    return (
        f"blungers: {summary['blungers']}"
        f" ({summary['active']} active), {summary['batches']} batches,"
        f" {summary['smooth_batches']} smooth,"
        f" {summary['dry_kg']} kg dry clay,"
        f" attention {', '.join(summary['attention']) or 'none'}"
    )


def sieve_line(row: dict[str, Any]) -> str:
    return (
        f"{row['code']} | {row['status']} {row['name']},"
        f" {row['mesh']} mesh ({row['aperture_microns']} microns),"
        f" {row['diameter_cm']} cm {row['material']} in a"
        f" {row['frame']} frame, {row['runs']} runs,"
        f" clean {row['success_pct']}%,"
        f" {row['runs_since_service']}/"
        f"{row['service_interval_runs']} runs to service"
    )


def sieve_attention_line(row: dict[str, Any]) -> str:
    return f"{sieve_line(row)} [{', '.join(row['reasons'])}]"


def sieve_run_line(row: dict[str, Any]) -> str:
    return (
        f"{row['sieve_code']} {row['ran_on']} {row['material_name']}"
        f" ({row['kind']}):"
        f" {int(row['input_kg_tenths']) / 10:.1f} kg in,"
        f" {row['residue_g']} g residue"
        f" ({int(row['residue_tenths_pct']) / 10:.1f}%),"
        f" {row['minutes']} minutes, {row['passes']} passes,"
        f" {row['outcome']}"
    )


def sieve_expected_line(row: dict[str, Any]) -> str:
    return (
        f"expected: {row['input_kg']} kg through {row['mesh']} mesh"
        f" ({row['aperture_microns']} microns) at"
        f" {row['rate_kg_per_min']} kg per minute takes about"
        f" {row['estimated_minutes']} minutes, clean residue"
        f" {row['residue_allowance_g']} g or less"
    )


def sieve_report_text(report: dict[str, Any]) -> str:
    lines = [
        f"{s['code']}: {s['mesh']} mesh ({s['aperture_microns']}"
        f" microns), {s['diameter_cm']} cm {s['material']},"
        f" {s['runs']} runs, clean {s['success_pct']}%,"
        f" {s['input_kg']} kg sieved,"
        f" {s['runs_since_service']} runs since service"
        for s in report["sieves"]
    ]
    if not lines:
        lines.append("no sieves")
    lines.extend(f"  outcome {o['outcome']}: {o['runs']}" for o in report["outcomes"])
    lines.extend(f"  warning: {w}" for w in report["warnings"])
    return "\n".join(lines)


def sieve_summary_text(summary: dict[str, Any]) -> str:
    return (
        f"sieves: {summary['sieves']}"
        f" ({summary['active']} active), {summary['runs']} runs,"
        f" {summary['clean_runs']} clean,"
        f" {summary['input_kg']} kg sieved,"
        f" attention {', '.join(summary['attention']) or 'none'}"
    )


def claytrap_line(row: dict[str, Any]) -> str:
    return (
        f"{row['code']} | {row['status']} {row['name']},"
        f" {row['capacity_litres']} L {row['material']} trap,"
        f" {row['chambers']} chambers, {row['sinks_served']} sinks,"
        f" {row['inspections']} inspections, clear"
        f" {row['success_pct']}%, sediment"
        f" {row['last_sediment_pct']}%,"
        f" {row['inspections_since_cleaning']}/"
        f"{row['service_interval_inspections']} inspections"
        " to cleaning"
    )


def claytrap_attention_line(row: dict[str, Any]) -> str:
    return f"{claytrap_line(row)} [{', '.join(row['reasons'])}]"


def claytrap_inspection_line(row: dict[str, Any]) -> str:
    return (
        f"{row['clay_trap_code']} {row['inspected_on']}: sediment"
        f" {row['sediment_pct']}%"
        f" ({int(row['sediment_litres_tenths']) / 10:.1f} L),"
        f" turbidity {row['turbidity_ntu']} NTU, pH"
        f" {int(row['ph_tenths']) / 10:.1f}, flow {row['flow']},"
        f" {row['outcome']}"
    )


def claytrap_expected_line(row: dict[str, Any]) -> str:
    return (
        f"expected: {row['sinks_served']} sinks washing"
        f" {row['daily_litres']} L a day want at least"
        f" {row['minimum_capacity_litres']} L of trap"
        f" ({row['capacity_per_sink_litres']} L a sink),"
        f" {row['recommended_chambers']} chambers, cleaned"
        f" about {row['cleanings_per_year']} times a year"
    )


def claytrap_report_text(report: dict[str, Any]) -> str:
    lines = [
        f"{t['code']}: {t['capacity_litres']} L {t['material']} trap,"
        f" {t['chambers']} chambers, {t['sinks_served']} sinks,"
        f" {t['inspections']} inspections, clear"
        f" {t['success_pct']}%, sediment {t['last_sediment_pct']}%,"
        f" {t['sediment_removed_kg']} kg removed,"
        f" {t['inspections_since_cleaning']} inspections"
        " since cleaning"
        for t in report["clay_traps"]
    ]
    if not lines:
        lines.append("no clay traps")
    lines.extend(
        f"  outcome {o['outcome']}: {o['inspections']}" for o in report["outcomes"]
    )
    lines.extend(f"  warning: {w}" for w in report["warnings"])
    return "\n".join(lines)


def claytrap_summary_text(summary: dict[str, Any]) -> str:
    return (
        f"clay traps: {summary['clay_traps']}"
        f" ({summary['active']} active),"
        f" {summary['inspections']} inspections,"
        f" {summary['clear_inspections']} clear,"
        f" {summary['sediment_removed_kg']} kg sediment removed,"
        f" attention {', '.join(summary['attention']) or 'none'}"
    )


def grog_line(row: dict[str, Any]) -> str:
    return (
        f"{row['code']} | {row['status']} {row['name']},"
        f" {row['source']} cone {row['fired_cone']},"
        f" {int(row['input_kg_tenths']) / 10:.1f} kg in via"
        f" {row['crusher']}, graded"
        f" {int(row['graded_kg_tenths']) / 10:.1f} kg"
        f" ({row['graded_pct']}%), issued"
        f" {int(row['issued_kg_tenths']) / 10:.1f} kg, stock"
        f" {int(row['stock_kg_tenths']) / 10:.1f} kg, dust"
        f" {row['dust_pct']}%, food-safe {row['food_safe']}"
    )


def grog_attention_line(row: dict[str, Any]) -> str:
    return f"{grog_line(row)} [{', '.join(row['reasons'])}]"


def grog_grading_line(row: dict[str, Any]) -> str:
    return (
        f"{row['grog_batch_code']} {row['graded_on']}: graded"
        f" {int(row['kg_tenths']) / 10:.1f} kg {row['mesh']}"
    )


def grog_issue_line(row: dict[str, Any]) -> str:
    return (
        f"{row['grog_batch_code']} {row['issued_on']}: issued"
        f" {int(row['kg_tenths']) / 10:.1f} kg {row['mesh']}"
        f" for {row['purpose']}"
    )


def grog_expected_line(row: dict[str, Any]) -> str:
    return (
        f"expected: {row['input_kg']} kg of {row['source']}"
        f" yields about {row['expected_usable_kg']} kg usable"
        f" grog ({row['yield_pct']}%), losing"
        f" {row['dust_loss_kg']} kg to dust"
    )


def grog_report_text(report: dict[str, Any]) -> str:
    lines = [
        f"{b['code']}: {b['source']} cone {b['fired_cone']},"
        f" {b['input_kg']} kg in, {b['graded_kg']} kg graded,"
        f" {b['issued_kg']} kg issued, {b['stock_kg']} kg in"
        f" stock, dust {b['dust_pct']}%, {b['status']}"
        for b in report["grog_batches"]
    ]
    if not lines:
        lines.append("no grog batches")
    lines.extend(
        f"  source {s['source']}: {s['batches']} batches,"
        f" {int(s['input_kg_tenths']) / 10:.1f} kg in"
        for s in report["sources"]
    )
    lines.extend(f"  warning: {w}" for w in report["warnings"])
    return "\n".join(lines)


def grog_summary_text(summary: dict[str, Any]) -> str:
    return (
        f"grog batches: {summary['grog_batches']}"
        f" ({summary['active']} active),"
        f" {summary['graded_kg']} kg graded,"
        f" {summary['issued_kg']} kg issued,"
        f" {summary['stock_kg']} kg in stock,"
        f" attention {', '.join(summary['attention']) or 'none'}"
    )
