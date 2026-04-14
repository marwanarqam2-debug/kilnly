"""Kilns, schedules, loads, firings, energy and kiln furniture."""

from __future__ import annotations

from typing import Any

from .render_core import _kg
from .values import format_money, format_tenths


def kiln_line(kiln: dict[str, Any]) -> str:
    parts = [
        f"#{kiln['id']} {kiln['code']}",
        str(kiln["name"]),
        str(kiln["fuel"]),
        f"{kiln['capacity_litres']}L",
        f"max cone {kiln['max_cone']}",
        f"{kiln['shelf_count']} shelves d={kiln['shelf_diameter_mm']}mm",
        str(kiln["status"]),
    ]
    if kiln["power_watts"]:
        parts.append(f"{kiln['power_watts']}W")
    if kiln["service_due_on"]:
        parts.append(f"service due {kiln['service_due_on']}")
    return " | ".join(parts)


def schedule_text(schedule: dict[str, Any]) -> str:
    hours, minutes = divmod(int(schedule["duration_minutes"]), 60)
    lines = [
        f"#{schedule['id']} {schedule['code']} | {schedule['name']} |"
        f" {schedule['kind']} to cone {schedule['target_cone']} |"
        f" {schedule['status']} | {hours}h{minutes:02d}m"
    ]
    if schedule["peak_c"] is not None:
        lines[0] += f" | peak {schedule['peak_c']}C"
    for segment in schedule["segments"]:
        line = (
            f"  {segment['position']}. {segment['ramp_c_per_hour']:+d}C/h"
            f" to {segment['target_c']}C"
        )
        if segment["hold_minutes"]:
            line += f", hold {segment['hold_minutes']}m"
        lines.append(line)
    return "\n".join(lines)


def schedule_line(schedule: dict[str, Any]) -> str:
    return schedule_text(schedule).splitlines()[0]


def energy_text(estimate: dict[str, Any]) -> str:
    kwh = int(estimate["estimated_kwh_tenths"]) / 10
    text = (
        f"{estimate['schedule_code']} in {estimate['kiln_code']}:"
        f" {estimate['duration_minutes']} minutes, ~{kwh:.1f} kWh"
    )
    if estimate["rate_cents_per_kwh"]:
        text += (
            f", ~{format_money(int(estimate['estimated_cost_cents']))}"
            f" at {estimate['rate_cents_per_kwh']}c/kWh"
        )
    return text


def service_due_line(row: dict[str, Any]) -> str:
    if row["service_due_on"] is None:
        return f"{row['code']} ({row['status']}): service date unknown"
    return (
        f"{row['code']} ({row['status']}): service due"
        f" {row['service_due_on']} ({row['overdue_days']}d overdue)"
    )


def load_line(load: dict[str, Any]) -> str:
    parts = [
        f"#{load['id']} {load['code']}",
        f"kiln {load['kiln_code']}",
        f"{load['schedule_code']} ({load['schedule_kind']} to cone"
        f" {load['target_cone']})",
        str(load["status"]),
        f"{load['piece_count']} pieces",
        f"fees {format_money(int(load['total_fee_cents']))}",
    ]
    if load["planned_on"]:
        parts.append(f"planned {load['planned_on']}")
    return " | ".join(parts)


def load_text(load: dict[str, Any]) -> str:
    lines = [load_line(load)]
    for item in load["items"]:
        lines.append(
            f"  shelf {item['shelf_no']}: {item['piece_code']}"
            f" ({item['member_code']}, {item['form']},"
            f" {item['height_mm']}x{item['diameter_mm']}mm,"
            f" {item['piece_status']})"
            f" fee {format_money(int(item['fee_cents']))}"
        )
    return "\n".join(lines)


def packing_text(report: dict[str, Any]) -> str:
    lines = [
        f"{report['load_code']} in {report['kiln_code']}"
        f" ({report['schedule_code']}, {report['status']}):"
        f" {report['piece_count']} pieces, fees"
        f" {format_money(int(report['total_fee_cents']))}"
    ]
    for shelf in report["shelves"]:
        lines.append(
            f"  shelf {shelf['shelf_no']}: {shelf['piece_count']} pieces,"
            f" {shelf['utilisation_pct']}% of usable area,"
            f" tallest {shelf['tallest_mm']}mm"
        )
    for member in report["members"]:
        lines.append(
            f"  {member['member_code']}: {member['pieces']} pieces,"
            f" {format_money(int(member['fee_cents']))}"
        )
    lines.extend(f"  warning: {warning}" for warning in report["warnings"])
    return "\n".join(lines)


def load_plan_text(plan: dict[str, Any]) -> str:
    lines = [
        f"plan for {plan['kiln_code']} ({plan['schedule_code']},"
        f" {plan['schedule_kind']} to cone {plan['target_cone']},"
        f" {plan['planned_on']}): {plan['piece_count']} pieces fit,"
        f" fees {format_money(int(plan['total_fee_cents']))}"
    ]
    for shelf in plan["shelves"]:
        pieces = ", ".join(shelf["pieces"]) or "empty"
        lines.append(
            f"  shelf {shelf['shelf_no']}: {shelf['utilisation_pct']}%"
            f" of usable area, tallest {shelf['tallest_mm']}mm: {pieces}"
        )
    for member in plan["members"]:
        lines.append(
            f"  {member['member_code']}: {member['pieces']} pieces,"
            f" {format_money(int(member['fee_cents']))}"
        )
    for rejected in plan["rejected"]:
        lines.append(f"  refused {rejected['piece_code']}: {rejected['reason']}")
    lines.extend(f"  warning: {warning}" for warning in plan["warnings"])
    return "\n".join(lines)


def firing_line(firing: dict[str, Any]) -> str:
    parts = [
        f"#{firing['id']} {firing['code']}",
        f"load {firing['load_code']}",
        f"kiln {firing['kiln_code']}",
        f"{firing['schedule_kind']} to cone {firing['target_cone']}",
        str(firing["status"]),
        f"started {firing['started_on']}",
        f"{firing['piece_count']} pieces",
    ]
    if firing["finished_on"]:
        parts.append(f"finished {firing['finished_on']}")
    if firing["witness_cone"]:
        parts.append(
            f"witness cone {firing['witness_cone']}"
            f" ({firing['witness']['verdict']})"
        )
    if firing["faults"]:
        parts.append(f"{len(firing['faults'])} faults")
    return " | ".join(parts)


def firing_text(firing: dict[str, Any]) -> str:
    lines = [firing_line(firing)]
    if firing.get("advanced") is not None:
        lines.append(
            f"  advanced {firing['advanced']} pieces," f" skipped {firing['skipped']}"
        )
    if firing["peak_c"] is not None:
        lines.append(f"  observed peak {firing['peak_c']}C")
    if firing["operator"]:
        lines.append(f"  operator {firing['operator']}")
    for fault in firing["faults"]:
        target = fault["piece_code"] or "whole load"
        line = f"  fault {fault['kind']} ({fault['severity']}) on {target}"
        if fault["note"]:
            line += f": {fault['note']}"
        lines.append(line)
    if firing["notes"]:
        lines.append(f"  notes: {firing['notes']}")
    return "\n".join(lines)


def kiln_stats_text(stats: dict[str, Any]) -> str:
    lines = [
        f"kiln {stats['kiln_code']} ({stats['kiln_status']}):"
        f" {stats['firings']} firings, {stats['completed']} completed,"
        f" {stats['faults']} faults, {stats['ruined_pieces']} ruined"
    ]
    if stats["by_status"]:
        lines.append(
            "  by status: "
            + ", ".join(
                f"{name} {count}" for name, count in sorted(stats["by_status"].items())
            )
        )
    if stats["faults_per_completed"] is not None:
        lines.append(f"  faults per completed firing: {stats['faults_per_completed']}")
    if stats["service_due_on"]:
        lines.append(f"  service due {stats['service_due_on']}")
    return "\n".join(lines)


def reading_line(reading: dict[str, Any]) -> str:
    parts = [
        f"firing {reading['firing_code']}",
        f"{reading['elapsed_minutes']}min",
        f"{reading['zone']} {reading['temp_c']}C",
        str(reading["source"]),
    ]
    if reading.get("expected_c") is not None:
        parts.append(
            f"expected {reading['expected_c']}C" f" ({int(reading['deviation_c']):+d}C)"
        )
    if reading["note"]:
        parts.append(str(reading["note"]))
    return " | ".join(parts)


def curve_text(report: dict[str, Any]) -> str:
    lines = [
        f"firing {report['firing_code']} ({report['firing_status']})"
        f" curve vs schedule {report['schedule_code']}"
        f" to cone {report['target_cone']}: {report['verdict']}"
    ]
    if report["peak_c"] is not None:
        lines.append(
            f"  observed peak {report['peak_c']}C at the"
            f" {report['peak_zone']} (schedule peak"
            f" {report['schedule_peak_c']}C over"
            f" {report['schedule_duration_minutes']}min), mean deviation"
            f" {report['mean_deviation_c']:+}C, zone spread"
            f" {report['zone_spread_c']}C"
        )
    for zone in sorted(report["zones"]):
        stats = report["zones"][zone]
        lines.append(
            f"  {zone}: {stats['readings']} readings, peak"
            f" {stats['peak_c']}C at {stats['peak_at_minutes']}min,"
            f" mean deviation {stats['mean_deviation_c']:+}C, worst"
            f" {stats['max_abs_deviation_c']}C, fastest"
            f" {stats['fastest_rate_c_per_hour']}C/hour,"
            f" {stats['stalls']} stalls"
        )
    if not report["readings"]:
        lines.append("  no readings recorded for this firing")
    return "\n".join(lines)


def cone_pack_line(pack: dict[str, Any]) -> str:
    parts = [
        f"firing {pack['firing_code']} shelf {pack['shelf_no']}",
        f"cones {pack['guide_cone']}/{pack['target_cone']}" f"/{pack['guard_cone']}",
        f"{pack['guide_state']}/{pack['target_state']}" f"/{pack['guard_state']}",
        str(pack["verdict"]),
    ]
    if pack["recorded_on"]:
        parts.append(f"read {pack['recorded_on']}")
    if pack["note"]:
        parts.append(str(pack["note"]))
    return " | ".join(parts)


def uniformity_text(report: dict[str, Any]) -> str:
    lines = [
        f"firing {report['firing_code']} uniformity: {report['verdict']}"
        f" ({report['recorded']} packs read)"
    ]
    lines.extend(f"  {cone_pack_line(pack)}" for pack in report["packs"])
    if report["hottest_shelf"] is not None:
        lines.append(
            f"  hottest shelf {report['hottest_shelf']}, coldest shelf"
            f" {report['coldest_shelf']}, spread {report['spread']}"
        )
    lines.append(f"  {report['recommendation']}")
    return "\n".join(lines)


def furniture_line(item: dict[str, Any]) -> str:
    parts = [
        f"#{item['id']} {item['code']}",
        str(item["kind"]),
        str(item["material"]),
        f"cone {item['max_cone']}",
        str(item["condition"]),
        str(item["status"]),
        f"wash {item['firings_since_wash']}/"
        f"{item['wash_interval_firings']} firings"
        f" ({item['wash_coats']} coats)",
    ]
    if item["diameter_mm"]:
        parts.append(f"{item['diameter_mm']}mm across")
    parts.append(f"{item['height_mm']}mm")
    if item["kiln_code"]:
        parts.append(f"for kiln {item['kiln_code']}")
    if item["assigned_load_code"]:
        parts.append(
            f"in load {item['assigned_load_code']}"
            f" shelf {item['assigned_shelf_no']}"
        )
    if item["wash_due"]:
        parts.append("WASH DUE")
    if item["cost_cents"]:
        parts.append(format_money(int(item["cost_cents"])))
    return " | ".join(parts)


def furniture_use_line(use: dict[str, Any]) -> str:
    parts = [
        f"{use['furniture_code']}",
        f"load {use['load_code']} shelf {use['shelf_no']}",
        f"assigned {use['assigned_on']}",
    ]
    if use.get("kind"):
        parts.insert(1, str(use["kind"]))
    if use["returned_on"]:
        parts.append(f"returned {use['returned_on']}")
    if use["note"]:
        parts.append(str(use["note"]))
    return " | ".join(parts)


def stack_text(report: dict[str, Any]) -> str:
    verdict = "fits" if report["fits"] else "TOO TALL"
    lines = [
        f"load {report['load_code']} stack in kiln {report['kiln_code']}:"
        f" {report['stack_height_mm']}mm of"
        f" {report['chamber_height_mm']}mm chamber"
        f" (clearance {report['clearance_mm']}mm) — {verdict}"
    ]
    for layer in report["layers"]:
        if layer["pieces"] or layer["furniture"]:
            lines.append(
                f"  shelf {layer['shelf_no']}: {layer['pieces']} pieces,"
                f" board {layer['board_mm']}mm + posts"
                f" {layer['post_mm']}mm + tallest piece"
                f" {layer['tallest_piece_mm']}mm"
                f" = {layer['layer_mm']}mm"
                f" ({', '.join(layer['furniture']) or 'no furniture'})"
            )
    lines.extend(f"  warning: {warning}" for warning in report["warnings"])
    return "\n".join(lines)


def furniture_summary_text(summary: dict[str, Any]) -> str:
    kinds = (
        ", ".join(f"{k} {v}" for k, v in sorted(summary["by_kind"].items())) or "none"
    )
    conditions = (
        ", ".join(f"{k} {v}" for k, v in sorted(summary["by_condition"].items()))
        or "none"
    )
    return (
        f"kiln furniture: {summary['items']} items ({kinds});"
        f" condition {conditions}; {summary['assigned']} assigned,"
        f" {summary['wash_due']} due a rewash, replacement value"
        f" {format_money(int(summary['replacement_value_cents']))}"
    )


def plan_line(plan: dict[str, Any]) -> str:
    parts = [
        f"#{plan['id']} {plan['code']}",
        str(plan["name"]),
        f"{format_money(int(plan['monthly_cents']))}/month",
        str(plan["status"]),
        f"{plan['live_memberships']} live",
    ]
    if plan["included_minutes"]:
        parts.append(f"{plan['included_minutes']} included minutes")
    if plan["shelf_discount_tenths"]:
        parts.append(f"shelf -{format_tenths(int(plan['shelf_discount_tenths']))}")
    if plan["firing_discount_tenths"]:
        parts.append(f"firing -{format_tenths(int(plan['firing_discount_tenths']))}")
    if plan["guest_passes"]:
        parts.append(f"{plan['guest_passes']} guest passes/month")
    return " | ".join(parts)


def external_line(job: dict[str, Any]) -> str:
    parts = [
        f"#{job['id']} {job['code']}",
        str(job["customer"]),
        f"{job['firing_type']} to cone {job['target_cone']}",
        str(job["status"]),
        f"{job['piece_count']} pieces",
        f"{job['footprint_mm2']}mm2 shelf",
        format_money(int(job["price_cents"])),
    ]
    if job["rush"]:
        parts.append("rush")
    if job["load_code"]:
        parts.append(f"load {job['load_code']} shelf {job['shelf_no']}")
    elif job["kiln_code"] and job["status"] in ("loaded", "fired", "ready"):
        parts.append(f"kiln {job['kiln_code']}")
    if job["hold_reason"] and job["status"] in ("held", "refused"):
        parts.append(str(job["hold_reason"]))
    if job["status"] == "ready":
        parts.append(f"pick up by {job['pickup_deadline_on']}")
        if job["days_late"]:
            parts.append(
                f"{job['days_late']} days late, storage"
                f" {format_money(int(job['storage_fee_cents']))}"
            )
        parts.append(f"balance {format_money(int(job['balance_cents']))}")
    if job["damaged_pieces"]:
        parts.append(f"{job['damaged_pieces']} damaged")
    return " | ".join(parts)


def external_text(job: dict[str, Any]) -> str:
    lines = [external_line(job)]
    clay = job["clay_name"] or "undeclared clay"
    if job["clay_cone_min"]:
        clay += f" cone {job['clay_cone_min']}-{job['clay_cone_max']}"
    lines.append(
        f"  {clay}; {job['dryness']}; {job['total_weight_grams']}g;"
        f" largest {job['max_diameter_mm']}x{job['max_height_mm']}mm"
        f"; received {job['received_on']}"
    )
    if job["glaze_name"] or job["food_ware"]:
        safe = {1: "food-safe", 0: "not food-safe", None: "food-safety undeclared"}
        lines.append(
            f"  glaze {job['glaze_name'] or 'unnamed'}"
            f" ({safe[job['glaze_food_safe']]})"
            + ("; food ware" if job["food_ware"] else "")
        )
    if job["compensation_cents"]:
        lines.append(
            f"  compensation {format_money(int(job['compensation_cents']))}"
            f" for {job['damaged_pieces']} damaged pieces"
        )
    if job["invoice_id"]:
        lines.append(f"  invoice #{job['invoice_id']} ({job['invoice_state']})")
    for event in job["events"]:
        text = f"  {event['on_date']} {event['kind']}"
        if event["to_status"]:
            text += f" -> {event['to_status']}"
        if event["note"]:
            text += f": {event['note']}"
        if event["amount_cents"]:
            text += f" ({format_money(int(event['amount_cents']))})"
        lines.append(text)
    return "\n".join(lines)


def external_queue_line(row: dict[str, Any]) -> str:
    parts = [
        f"{row['position']}. {row['code']}",
        str(row["customer"]),
        f"{row['firing_type']} cone {row['target_cone']}",
        f"{row['piece_count']} pieces",
        f"waiting {row['waiting_days']}d",
        str(row["status"]),
        format_money(int(row["price_cents"])),
    ]
    if row["rush"]:
        parts.append("rush")
    if row["hold_reason"]:
        parts.append(str(row["hold_reason"]))
    return " | ".join(parts)


def external_overdue_line(row: dict[str, Any]) -> str:
    return (
        f"{row['code']} | {row['customer']} | ready {row['ready_on']}"
        f" | deadline {row['pickup_deadline_on']}"
        f" | {row['days_late']} days late"
        f" | storage {format_money(int(row['storage_fee_cents']))}"
        f" | balance {format_money(int(row['balance_cents']))}"
    )


def external_summary_text(summary: dict[str, Any]) -> str:
    by_status = (
        ", ".join(f"{k} {v}" for k, v in sorted(summary["by_status"].items())) or "none"
    )
    return (
        f"external firing: {summary['jobs']} jobs ({by_status});"
        f" collected {summary['collected_jobs']} for"
        f" {format_money(int(summary['collected_revenue_cents']))};"
        f" outstanding {format_money(int(summary['outstanding_cents']))};"
        f" storage accrued {format_money(int(summary['storage_accrued_cents']))};"
        f" compensation {format_money(int(summary['compensation_cents']))}"
        f" on {summary['damaged_pieces']} damaged pieces;"
        f" {summary['overdue_pickups']} overdue pickups"
    )


def _variance_text(row: dict[str, Any]) -> str:
    if row["variance_tenths"] is None:
        return "no estimate"
    tenths = int(row["variance_tenths"])
    sign = "+" if tenths > 0 else ""
    return f"{sign}{tenths // 10}.{abs(tenths) % 10}% vs estimate ({row['verdict']})"


def firing_energy_line(row: dict[str, Any]) -> str:
    parts = [
        f"#{row['id']} {row['code']}",
        f"firing {row['firing_code']}",
        f"kiln {row['kiln_code']}",
        str(row["used"]),
        _variance_text(row),
        str(row["status"]),
    ]
    if row["cost_cents"]:
        parts.append(format_money(int(row["cost_cents"])))
    if row.get("invoice_ids"):
        parts.append("invoices " + ", ".join(f"#{i}" for i in row["invoice_ids"]))
    return " | ".join(parts)


def firing_energy_text(row: dict[str, Any]) -> str:
    lines = [firing_energy_line(row)]
    lines.append(
        f"  meter {row['start_milliunits'] / 1000:.3f} ->"
        f" {row['end_milliunits'] / 1000:.3f} {row['unit']}"
        f" | load {row['load_code']} | schedule {row['schedule_code']}"
        f" | recorded {row['recorded_on']}"
    )
    if row["estimated_milliunits"]:
        lines.append(
            f"  estimated {row['estimated_milliunits'] / 1000:.3f}"
            f" {row['unit']}, used {row['used']}"
        )
    if row["rate_cents_per_unit"]:
        lines.append(
            f"  tariff {format_money(int(row['rate_cents_per_unit']))}"
            f"/{row['unit']} | cost {format_money(int(row['cost_cents']))}"
        )
    for allocation in row["allocations"]:
        lines.append(
            f"  {allocation['piece_code']} ({allocation['member_code']}):"
            f" {format_money(int(allocation['allocated_cents']))}"
            f" of {format_money(int(row['cost_cents']))}"
            + (
                f" | invoice #{allocation['invoice_id']}"
                if allocation["invoice_id"]
                else ""
            )
        )
    if row["notes"]:
        lines.append(f"  {row['notes']}")
    return "\n".join(lines)


def meter_reading_line(row: dict[str, Any]) -> str:
    parts = [
        str(row["kiln_code"]),
        str(row["kind"]),
        str(row["reading"]),
        str(row["read_on"]),
    ]
    if row["note"]:
        parts.append(str(row["note"]))
    return " | ".join(parts)


def energy_variance_line(row: dict[str, Any]) -> str:
    parts = [
        f"kiln {row['kiln_code']}",
        f"{row['firings']} metered firings",
        f"used {row['used_milliunits'] / 1000:.3f} {row['unit']}",
        f"cost {format_money(int(row['cost_cents']))}",
    ]
    if row["average_variance_tenths"] is not None:
        tenths = int(row["average_variance_tenths"])
        parts.append(f"average variance {tenths // 10}.{abs(tenths) % 10}%")
    if row["over"]:
        parts.append(f"{row['over']} over estimate")
    if row["ageing_warning"]:
        parts.append("WARNING variance creeping up; elements ageing")
    return " | ".join(parts)


def energy_member_line(row: dict[str, Any]) -> str:
    return (
        f"{row['member_code']} | {row['pieces']} pieces | allocated"
        f" {format_money(int(row['allocated_cents']))} | invoiced"
        f" {format_money(int(row['invoiced_cents']))}"
    )


def energy_summary_text(summary: dict[str, Any]) -> str:
    by_verdict = (
        ", ".join(f"{k} {v}" for k, v in sorted(summary["by_verdict"].items()))
        or "none"
    )
    return (
        f"energy: {summary['records']} metered firings ({by_verdict});"
        f" total cost {format_money(int(summary['total_cost_cents']))},"
        f" allocated {format_money(int(summary['allocated_cents']))};"
        f" {summary['unmetered_firings']} finished firings unmetered"
    )


def element_zone_line(row: dict[str, Any]) -> str:
    drift = (
        f"drift {int(row['drift_tenths']) / 10:.1f}%"
        if row["drift_tenths"] is not None
        else "no readings"
    )
    latest = (
        f"{int(row['latest_resistance_milliohms']) / 1000:.2f} ohm"
        if row["latest_resistance_milliohms"] is not None
        else "-"
    )
    return (
        f"#{row['id']} {row['code']} | kiln {row['kiln_code']}"
        f" zone {row['zone_no']} | {row['status']} | {row['health']}"
        f" | baseline {int(row['baseline_milliohms']) / 1000:.2f} ohm"
        f" latest {latest} | {drift}"
        f" | {row['firings_since_install']} firings,"
        f" ~{row['predicted_firings_remaining']} left"
    )


def element_zone_text(row: dict[str, Any]) -> str:
    lines = [element_zone_line(row)]
    lines.append(
        f"  installed {row['installed_on']}, rated {row['rated_firings']} firings"
    )
    for reading in row["readings"]:
        lines.append(
            f"  {reading['read_on']}"
            f" {int(reading['resistance_milliohms']) / 1000:.2f} ohm"
            + (f" after {reading['firing_code']}" if reading["firing_code"] else "")
            + (f" ({reading['note']})" if reading["note"] else "")
        )
    if row.get("maintenance_task_code"):
        lines.append(f"  opened maintenance task {row['maintenance_task_code']}")
    if row.get("replaced_code"):
        lines.append(f"  replaces {row['replaced_code']}")
    return "\n".join(lines)


def element_balance_text(result: dict[str, Any]) -> str:
    lines = [
        f"kiln {result['kiln_code']} ({result['fuel']}):"
        f" drift spread {int(result['drift_spread_tenths']) / 10:.1f} points,"
        f" {'balanced' if result['balanced'] else 'UNEVEN'}"
    ]
    lines.extend(element_zone_line(zone) for zone in result["zones"])
    lines.extend(f"  warning: {w}" for w in result["warnings"])
    return "\n".join(lines)


def element_summary_text(summary: dict[str, Any]) -> str:
    by_health = (
        ", ".join(f"{k} {v}" for k, v in sorted(summary["by_health"].items())) or "none"
    )
    blocking = ", ".join(summary["blocking_kilns"]) or "none"
    return (
        f"elements: {summary['live_zones']} live zones ({by_health}),"
        f" {summary['replacements']} replacements costing"
        f" {format_money(int(summary['replacement_cost_cents']))},"
        f" kilns blocked from firing: {blocking}"
    )


def queue_entry_line(row: dict[str, Any]) -> str:
    position = f"#{row['position']} " if row.get("position") else ""
    priority = row["priority"]
    return (
        f"{position}{row['code']} | piece {row['piece_code']}"
        f" ({row['piece_status']}) | {row['kind']} | {row['status']}"
        f" | member {row['member_code']}"
        f" | priority {priority['total']}"
        f" (tier {priority['tier_points']}, kind {priority['kind_points']},"
        f" wait {priority['wait_points']}, rush {priority['rush_points']})"
        f" | queued {row['queued_on']} expires {row['expires_on']}"
    )


def queue_entry_text(row: dict[str, Any]) -> str:
    lines = [queue_entry_line(row)]
    if row["bisque_ready_on"]:
        lines.append(f"  bisque-ready {row['bisque_ready_on']}")
    if row["status"] == "offered":
        lines.append(f"  offer deadline {row['offer_deadline']}")
    if row["offers_missed"]:
        lines.append(f"  missed offers: {row['offers_missed']}")
    if row.get("invoice_id"):
        lines.append(f"  rush fee invoiced on invoice #{row['invoice_id']}")
    for event in row["events"]:
        lines.append(
            f"  {event['on_date']} {event['kind']}"
            + (f": {event['detail']}" if event["detail"] else "")
        )
    return "\n".join(lines)


def queue_estimate_text(result: dict[str, Any]) -> str:
    estimate = (
        f"~{result['estimated_days']} days"
        f" ({result['estimated_cycles']} firing cycles)"
        if result["estimated_days"] is not None
        else "unknown (no fireable kiln capacity)"
    )
    return (
        f"{result['entry_code']} is #{result['position']} of"
        f" {result['queue_length']} in the {result['kind']} queue,"
        f" {result['pieces_ahead']} pieces ahead, estimated wait {estimate},"
        f" expires {result['expires_on']}"
    )


def queue_promote_text(result: dict[str, Any]) -> str:
    lines = [
        f"load {result['load_code']} ({result['kind']}):"
        f" promoted {len(result['promoted'])},"
        f" skipped {len(result['skipped'])},"
        f" {result['remaining_waiting']} still waiting"
    ]
    for item in result["promoted"]:
        lines.append(
            f"  {item['entry_code']} piece {item['piece_code']}"
            f" -> shelf {item['shelf_no']}"
        )
    for item in result["skipped"]:
        lines.append(f"  skipped {item['entry_code']}: {item['reason']}")
    return "\n".join(lines)


def queue_sweep_text(result: dict[str, Any]) -> str:
    return (
        f"queue sweep {result['on']}:"
        f" requeued {', '.join(result['requeued']) or 'none'},"
        f" dropped {', '.join(result['dropped']) or 'none'},"
        f" expired {', '.join(result['expired']) or 'none'}"
    )


def queue_summary_text(summary: dict[str, Any]) -> str:
    by_status = (
        ", ".join(f"{k} {v}" for k, v in sorted(summary["by_status"].items())) or "none"
    )
    live = (
        ", ".join(f"{k} {v}" for k, v in sorted(summary["live_by_kind"].items()))
        or "none"
    )
    stale = ", ".join(summary["stale_waiting"]) or "none"
    return (
        f"firing queue: {summary['entries']} entries ({by_status}),"
        f" live by kind: {live}, stale over 14d: {stale},"
        f" rush fees {format_money(int(summary['rush_fees_cents']))}"
    )


def watch_shift_line(row: dict[str, Any]) -> str:
    alarms = f" {row['alarm_count']} alarms" if row["alarm_count"] else ""
    return (
        f"{row['code']} | {row['member_code']} {row['role']}"
        f" on {row['firing_code']} | {row['starts_at']} to {row['ends_at']}"
        f" | {row['status']} | {len(row['checkins'])} check-ins{alarms}"
    )


def watch_checkin_text(row: dict[str, Any]) -> str:
    note = f" ({row['note']})" if row["note"] else ""
    return f"{row['shift_code']} check-in {row['at']}:" f" {row['observation']}{note}"


def watch_coverage_text(result: dict[str, Any]) -> str:
    lines = [
        f"{result['firing_code']} ({result['firing_status']}):"
        f" {result['shifts']} shifts,"
        f" {result['covered_minutes']} minutes covered,"
        f" longest gap {result['longest_gap_minutes']} minutes,"
        f" {result['alarms']} alarms, {result['no_shows']} no-shows"
    ]
    for gap in result["gaps"]:
        lines.append(f"  gap {gap['from']} to {gap['to']} ({gap['minutes']} min)")
    if result["on_duty"]:
        lines.append("  on duty: " + ", ".join(result["on_duty"]))
    return "\n".join(lines)


def watch_overdue_text(rows: list[dict[str, Any]]) -> str:
    if not rows:
        return "no overdue check-ins"
    return "\n".join(
        f"overdue {row['shift_code']} {row['member_code']}"
        f" on {row['firing_code']}: last seen {row['last_seen']}"
        f" ({row['minutes_since']} min ago)"
        for row in rows
    )


def watch_summary_text(summary: dict[str, Any]) -> str:
    by_status = (
        ", ".join(f"{k} {v}" for k, v in sorted(summary["by_status"].items())) or "none"
    )
    return (
        f"firing watch: {summary['shifts']} shifts ({by_status}),"
        f" {summary['attended_minutes']} attended minutes,"
        f" {summary['checkins']} check-ins, {summary['alarms']} alarms"
    )


def lining_inspection_line(row: dict[str, Any]) -> str:
    inspector = f" by {row['inspector_code']}" if row["inspector_code"] else ""
    return (
        f"{row['code']} | kiln {row['kiln_code']} on {row['on_date']}{inspector}"
        f" | {row['cracked']} cracked, {row['spalled']} spalled of"
        f" {row['bricks_checked']} checked"
        f" ({format_tenths(int(row['damaged_tenths']))}% damaged),"
        f" mortar loss {format_tenths(int(row['mortar_loss_tenths']))}%"
        f" | verdict {row['verdict']}"
    )


def lining_due_text(rows: list[dict[str, Any]]) -> str:
    if not rows:
        return "no kilns due a lining inspection"
    lines = []
    for row in rows:
        last = row["last_inspected_on"] or "never"
        lines.append(
            f"kiln {row['kiln_code']}: {row['reason']}" f" (last inspected {last})"
        )
    return "\n".join(lines)


def relining_project_line(row: dict[str, Any]) -> str:
    cure = f", cure ready {row['cure_ready_on']}" if row["cure_ready_on"] else ""
    return (
        f"{row['code']} | kiln {row['kiln_code']} {row['scope']} reline"
        f" | {row['status']} | bricks {row['bricks_used']}/"
        f"{row['bricks_planned']} | cost"
        f" {format_money(int(row['total_cost_cents']))} of budget"
        f" {format_money(int(row['budget_cents']))}{cure}"
    )


def relining_project_text(row: dict[str, Any]) -> str:
    lines = [
        relining_project_line(row),
        f"  mortar {_kg(int(row['mortar_kg_tenths']))} kg,"
        f" labour {row['labour_minutes']} minutes"
        f" ({format_money(int(row['labour_cost_cents']))}),"
        f" materials {format_money(int(row['material_cost_cents']))},"
        f" budget variance"
        f" {format_money(int(row['budget_variance_cents']))},"
        f" cure failures {row['cure_failures']}",
    ]
    for event in row["events"]:
        note = f" ({event['note']})" if event["note"] else ""
        lines.append(f"  {event['on_date']} {event['kind']}{note}")
    return "\n".join(lines)


def relining_summary_text(summary: dict[str, Any]) -> str:
    by_status = (
        ", ".join(f"{k} {v}" for k, v in sorted(summary["by_status"].items())) or "none"
    )
    stalled = (
        f", stalled {', '.join(summary['stalled_projects'])}"
        if summary["stalled_projects"]
        else ""
    )
    return (
        f"relining: {summary['inspections']} inspections,"
        f" {len(summary['kilns_due'])} kilns due,"
        f" {summary['projects']} projects ({by_status}){stalled},"
        f" completed cost"
        f" {format_money(int(summary['completed_cost_cents']))},"
        f" {summary['cure_failures']} cure failures"
    )


def stoke_event_line(row: dict[str, Any]) -> str:
    extras = []
    if row["fuel_kg_tenths"]:
        extras.append(f"{_kg(int(row['fuel_kg_tenths']))} kg")
    if row["setting_pct"] is not None:
        extras.append(f"setting {row['setting_pct']}%")
    if row["temperature_c"] is not None:
        extras.append(f"{row['temperature_c']} C")
    suffix = f" ({', '.join(extras)})" if extras else ""
    return (
        f"{row['code']} | {row['at']} {row['kind']}{suffix}"
        f" on {row['firing_code']} by {row['member_code']}"
    )


def atmosphere_report_text(result: dict[str, Any]) -> str:
    lines = [
        f"{result['firing_code']} ({result['fuel']} kiln"
        f" {result['kiln_code']}, {result['firing_status']}):"
        f" {result['events']} events, {result['stokes']} stokes,"
        f" {_kg(int(result['fuel_kg_tenths']))} kg fuel,"
        f" reduction {result['reduction_minutes']} minutes,"
        f" damper moves {result['damper_moves']},"
        f" peak {result['peak_temperature_c']} C"
    ]
    if result["longest_stoke_gap_minutes"] is not None:
        lines.append(
            f"  stoke rhythm: average gap"
            f" {result['average_stoke_gap_minutes']} min, longest"
            f" {result['longest_stoke_gap_minutes']} min"
        )
    for warning in result["warnings"]:
        lines.append(f"  warning: {warning}")
    return "\n".join(lines)


def stoking_summary_text(summary: dict[str, Any]) -> str:
    by_kind = (
        ", ".join(f"{k} {v}" for k, v in sorted(summary["by_kind"].items())) or "none"
    )
    return (
        f"stoking: {summary['events']} events ({by_kind}) across"
        f" {summary['firings_logged']} firings,"
        f" {_kg(int(summary['fuel_kg_tenths']))} kg fuel,"
        f" crew {', '.join(summary['crew']) or 'none'}"
    )


def sensor_line(row: dict[str, Any]) -> str:
    last = (
        f", last offset {row['last_offset_c']:+d} C"
        f" ({row['last_verdict']}) due {row['calibration_due_on']}"
        if row["last_calibrated_on"]
        else ", never calibrated"
    )
    return (
        f"{row['code']} | {row['status']} type {row['sensor_type']}"
        f" {row['zone']} on {row['kiln_code']}, fitted"
        f" {row['installed_on']}{last}"
    )


def sensor_due_line(row: dict[str, Any]) -> str:
    return f"{sensor_line(row)} [{row['reason']}]"


def calibration_line(row: dict[str, Any]) -> str:
    return (
        f"{row['sensor_code']} {row['calibrated_on']} {row['method']}:"
        f" reference {row['reference_c']} C, reading {row['reading_c']} C,"
        f" offset {row['offset_c']:+d} C -> {row['verdict']}"
    )


def corrected_reading_text(result: dict[str, Any]) -> str:
    basis = (
        f"offset {result['offset_c']:+d} C ({result['verdict']})"
        if result["calibrated"]
        else "uncalibrated, no correction"
    )
    return (
        f"{result['sensor_code']} ({result['kiln_code']} {result['zone']}):"
        f" raw {result['raw_c']} C -> corrected {result['corrected_c']} C"
        f" [{basis}]"
    )


def drift_report_text(report: dict[str, Any]) -> str:
    lines = []
    for sensor in report["sensors"]:
        drift = (
            f", drift {sensor['drift_c']:+d} C" if sensor["drift_c"] is not None else ""
        )
        lines.append(
            f"{sensor['sensor_code']} ({sensor['kiln_code']}"
            f" {sensor['zone']}, {sensor['status']}):"
            f" {sensor['calibrations']} calibrations, latest offset"
            f" {sensor['latest_offset_c']}{drift}"
        )
    if not lines:
        lines.append("no thermocouples")
    for warning in report["warnings"]:
        lines.append(f"  warning: {warning}")
    return "\n".join(lines)


def calibration_summary_text(summary: dict[str, Any]) -> str:
    by_status = (
        ", ".join(f"{k} {v}" for k, v in sorted(summary["by_status"].items())) or "none"
    )
    return (
        f"thermocouples: {summary['sensors']} ({by_status}), due"
        f" {', '.join(summary['due']) or 'none'}, replace"
        f" {', '.join(summary['replace_due']) or 'none'}, never calibrated"
        f" {', '.join(summary['never_calibrated']) or 'none'}"
    )


def tank_line(row: dict[str, Any]) -> str:
    hydro = (
        f", hydro due {row['hydro_due_on']}"
        if row["hydro_due_on"]
        else ", never hydro tested"
    )
    return (
        f"{row['code']} | {row['status']} on {row['kiln_code']}, level"
        f" {row['level_tenths_kg']}/{row['capacity_tenths_kg']} tenths kg"
        f" ({row['level_pct']}%){hydro}"
    )


def tank_attention_line(row: dict[str, Any]) -> str:
    return f"{tank_line(row)} [{', '.join(row['reasons'])}]"


def fuel_event_line(row: dict[str, Any]) -> str:
    price = f", {row['price_cents']} cents" if row["price_cents"] else ""
    return (
        f"{row['tank_code']} {row['event_on']} {row['kind']}:"
        f" {row['amount_tenths_kg']} tenths kg, level after"
        f" {row['level_after_tenths_kg']}{price}"
    )


def fuel_reading_line(row: dict[str, Any]) -> str:
    gain = " [unexplained gain]" if row["unexplained_gain"] else ""
    leak = "" if row["leak_check_ok"] else " [leak check failed]"
    return (
        f"{row['tank_code']} {row['event_on']} reading: level"
        f" {row['level_after_tenths_kg']} tenths kg ({row['level_pct']}%),"
        f" consumed {row['consumed_tenths_kg']}{gain}{leak}"
    )


def burn_report_text(report: dict[str, Any]) -> str:
    lines = []
    for tank in report["tanks"]:
        lines.append(
            f"{tank['tank_code']} ({tank['kiln_code']}, {tank['status']}):"
            f" level {tank['level_pct']}%, consumed"
            f" {tank['consumed_tenths_kg']} tenths over"
            f" {tank['span_days']} days, daily {tank['daily_tenths_kg']},"
            f" days of supply {tank['days_of_supply']},"
            f" {tank['cents_per_kg']} cents/kg"
        )
    if not lines:
        lines.append("no fuel tanks")
    for warning in report["warnings"]:
        lines.append(f"  warning: {warning}")
    return "\n".join(lines)


def fuel_summary_text(summary: dict[str, Any]) -> str:
    by_status = (
        ", ".join(f"{k} {v}" for k, v in sorted(summary["by_status"].items())) or "none"
    )
    return (
        f"fuel tanks: {summary['tanks']} ({by_status}), total level"
        f" {summary['total_level_tenths_kg']} tenths kg, attention"
        f" {', '.join(summary['attention']) or 'none'}"
    )


def raku_line(row: dict[str, Any]) -> str:
    ppe = "PPE checked" if row["ppe_checked"] else "PPE not checked"
    return (
        f"{row['code']} | {row['status']} {row['scheduled_on']} on"
        f" {row['kiln_code']}, lead {row['lead_code']}, safety"
        f" {row['safety_code']}, target {row['target_temp_c']} C,"
        f" {row['reduction_material']} x{row['bin_count']} bins,"
        f" {row['pieces']} pieces ({row['successes']} success), {ppe},"
        f" fees {row['fees_cents']} cents"
    )


def raku_attention_line(row: dict[str, Any]) -> str:
    return f"{raku_line(row)} [{', '.join(row['reasons'])}]"


def raku_entry_line(row: dict[str, Any]) -> str:
    pull = f"pulled {row['pull_temp_c']} C" if row["pull_temp_c"] else "not pulled"
    rating = (
        f", crackle {row['crackle_rating']}/5"
        if row["crackle_rating"] is not None
        else ""
    )
    return (
        f"{row['session_code']} {row['piece_code']} {row['technique']}:"
        f" {pull}, {row['reduction_minutes']} min reduction"
        f" -> {row['outcome']}{rating}"
    )


def raku_report_text(report: dict[str, Any]) -> str:
    lines = [
        f"{t['technique']}: {t['pieces']} pieces, {t['success_pct']}%"
        f" success, mean crackle {t['mean_crackle']},"
        f" mean reduction {t['mean_reduction_minutes']} min"
        for t in report["techniques"]
    ]
    if not lines:
        lines.append("no completed raku sessions")
    lines.append(
        f"completed sessions {report['completed_sessions']},"
        f" fees {report['fees_cents']} cents"
    )
    lines.extend(f"  warning: {w}" for w in report["warnings"])
    return "\n".join(lines)


def raku_summary_text(summary: dict[str, Any]) -> str:
    by_status = ", ".join(f"{k} {v}" for k, v in sorted(summary["by_status"].items()))
    return (
        f"raku sessions: {summary['sessions']} ({by_status}),"
        f" {summary['pieces']} pieces, attention"
        f" {', '.join(summary['attention']) or 'none'}"
    )


def pitfire_site_line(row: dict[str, Any]) -> str:
    return (
        f"{row['code']} | {row['status']} {row['name']},"
        f" {row['lining']} {row['kind']} {row['diameter_mm']}x"
        f"{row['depth_mm']} mm, {row['clearance_m']} m clearance,"
        f" {row['firings']} firings, {row['pieces_fired']} pieces,"
        f" success {row['success_pct']}%,"
        f" {row['firings_since_cleaning']}/"
        f"{row['cleaning_interval_firings']} firings to cleaning"
    )


def pitfire_attention_line(row: dict[str, Any]) -> str:
    return f"{pitfire_site_line(row)} [{', '.join(row['reasons'])}]"


def pitfire_firing_line(row: dict[str, Any]) -> str:
    return (
        f"{row['site_code']} {row['fired_on']}: {row['pieces']}"
        f" {row['ware_use']} pieces in"
        f" {int(row['fuel_kg_tenths']) / 10:.1f} kg {row['fuel']},"
        f" peak {row['peak_temp_c']} C over"
        f" {row['duration_hours']} h, {row['weather']},"
        f" {row['wind']} wind, {row['outcome']}"
    )


def pitfire_load_line(row: dict[str, Any]) -> str:
    verdict = "fits" if row["fits"] else "does not fit"
    return (
        f"{row['code']}: {row['pieces']} pieces is"
        f" {row['fill_pct']}% of the {row['capacity_pieces']} piece"
        f" {row['kind']} capacity -- {verdict}"
    )


def pitfire_report_text(report: dict[str, Any]) -> str:
    lines = [
        f"{s['code']}: {s['lining']} {s['kind']}, {s['firings']} firings,"
        f" {s['pieces_fired']} pieces, success {s['success_pct']}%,"
        f" {s['firings_since_cleaning']} firings since cleaning"
        for s in report["sites"]
    ]
    if not lines:
        lines.append("no sites")
    lines.extend(
        f"  outcome {o['outcome']}: {o['firings']} firings," f" {o['pieces']} pieces"
        for o in report["outcomes"]
    )
    lines.extend(f"  warning: {w}" for w in report["warnings"])
    return "\n".join(lines)


def pitfire_summary_text(summary: dict[str, Any]) -> str:
    return (
        f"pit sites: {summary['sites']} ({summary['active']} active),"
        f" {summary['firings']} firings,"
        f" {summary['pieces_fired']} pieces fired, attention"
        f" {', '.join(summary['attention']) or 'none'}"
    )


def saggar_line(row: dict[str, Any]) -> str:
    return (
        f"{row['code']} | {row['status']} {row['name']},"
        f" {row['diameter_cm']}x{row['height_cm']} cm"
        f" {row['clay_type']} saggar, {row['wall_mm']} mm wall,"
        f" max cone {row['max_cone']}, {row['firings']} firings,"
        f" sound {row['success_pct']}%,"
        f" {row['pieces_protected']} pieces protected,"
        f" {row['firings_since_service']}/"
        f"{row['service_interval_firings']} firings to service"
    )


def saggar_attention_line(row: dict[str, Any]) -> str:
    return f"{saggar_line(row)} [{', '.join(row['reasons'])}]"


def saggar_firing_line(row: dict[str, Any]) -> str:
    return (
        f"{row['saggar_code']} {row['fired_on']}: cone {row['cone']}"
        f" {row['atmosphere']}, {row['pieces_protected']} pieces"
        f" protected, {row['outcome']}"
    )


def saggar_expected_line(row: dict[str, Any]) -> str:
    return (
        f"expected: a {row['piece_diameter_cm']}x"
        f"{row['piece_height_cm']} cm piece with"
        f" {row['clearance_cm']} cm clearance wants a saggar at"
        f" least {row['minimum_diameter_cm']}x"
        f"{row['minimum_height_cm']} cm,"
        f" {row['recommended_wall_mm']} mm wall,"
        f" about {row['volume_litres']} L inside"
    )


def saggar_report_text(report: dict[str, Any]) -> str:
    lines = [
        f"{s['code']}: {s['diameter_cm']}x{s['height_cm']} cm"
        f" {s['clay_type']} saggar, {s['wall_mm']} mm wall,"
        f" max cone {s['max_cone']}, {s['firings']} firings,"
        f" sound {s['success_pct']}%,"
        f" {s['pieces_protected']} pieces protected,"
        f" {s['material_used_kg']} kg material used,"
        f" {s['firings_since_service']} firings since service"
        for s in report["saggars"]
    ]
    if not lines:
        lines.append("no saggars")
    lines.extend(
        f"  outcome {o['outcome']}: {o['firings']}" for o in report["outcomes"]
    )
    lines.extend(f"  warning: {w}" for w in report["warnings"])
    return "\n".join(lines)


def saggar_summary_text(summary: dict[str, Any]) -> str:
    return (
        f"saggars: {summary['saggars']}"
        f" ({summary['active']} active),"
        f" {summary['firings']} firings,"
        f" {summary['sound_firings']} sound,"
        f" {summary['pieces_protected']} pieces protected,"
        f" {summary['material_used_kg']} kg material used,"
        f" attention {', '.join(summary['attention']) or 'none'}"
    )


def cost_recovery_line(row: dict[str, Any]) -> str:
    recovery = row["recovery_tenths"]
    recovery_text = (
        f"{int(recovery) // 10}.{abs(int(recovery)) % 10}% recovered"
        if recovery is not None
        else "no cost recorded"
    )
    parts = [
        f"firing {row['firing_code']} (kiln {row['kiln_code']},"
        f" load {row['load_code']})",
        f"cost {format_money(int(row['total_cost_cents']))}"
        f" (energy {format_money(int(row['energy_cost_cents']))}"
        f" + wear {format_money(int(row['wear_cents']))})",
        f"charged {format_money(int(row['charged_cents']))}"
        f" (fees {format_money(int(row['fee_cents']))}"
        f" + energy {format_money(int(row['energy_invoiced_cents']))})",
        f"collected {format_money(int(row['collected_cents']))}",
        recovery_text,
        f"margin {format_money(int(row['margin_cents']))}",
    ]
    if row["shortfall_cents"]:
        uplift = int(row["fee_uplift_tenths"])
        parts.append(
            f"short {format_money(int(row['shortfall_cents']))}: fees"
            f" +{uplift // 10}.{uplift % 10}%"
            f" ({format_money(int(row['uplift_per_piece_cents']))}/piece)"
            " to break even"
        )
    if not row["furniture_items"]:
        parts.append("no furniture assigned; wear uncounted")
    parts.append(f"[{row['verdict']}]")
    return " | ".join(parts)


def calendar_line(row: dict[str, Any]) -> str:
    parts = [
        f"{row['kiln_code']} ({row['fuel']}, {row['status']})",
        f"[{row['verdict']}]",
        f"free {row['free_days_in_window']}/{row['days']}d",
        f"utilisation {format_tenths(int(row['utilisation_tenths']))}",
    ]
    if row["clashes"]:
        parts.append(f"{row['clashes']} clash(es)")
    if row["unscheduled_loads"]:
        parts.append(f"{row['unscheduled_loads']} unscheduled")
    for entry in row["loads"]:
        text = (
            f"{entry['load_code']} {entry['planned_on']}"
            f" {entry['kind']} cone {entry['target_cone']}"
            f" {entry['pieces']}pc free {entry['free_on']}"
        )
        if entry["clashes_with"]:
            text += (
                f" CLASHES with {entry['clashes_with']},"
                f" earliest {entry['earliest_start_on']}"
            )
        if entry["overdue"]:
            text += " OVERDUE"
        parts.append(text)
    if row["warnings"]:
        parts.append("; ".join(row["warnings"]))
    return " | ".join(parts)


def _yield_group_text(title: str, rows: list[dict[str, Any]]) -> list[str]:
    lines = [title]
    for row in rows:
        rate = row["weighted_per_100_tenths"]
        text = (
            f"  {row['name']}: {row['firings']} firing(s),"
            f" {row['pieces']} piece(s), {row['faults']} fault(s)"
            f" weighted {row['weighted_faults']}, ruined {row['ruined']}"
        )
        if rate is not None:
            text += f", {int(rate) // 10}.{int(rate) % 10} weighted/100pc"
        if row["kinds"]:
            text += (
                " ("
                + ", ".join(
                    f"{kind} x{count}" for kind, count in sorted(row["kinds"].items())
                )
                + ")"
            )
        if row["small_sample"]:
            text += " [small sample]"
        lines.append(text)
    return lines


def yield_text(report: dict[str, Any]) -> str:
    lines = [
        f"yield [{report['verdict']}]: {report['firings']} firing(s),"
        f" {report['pieces']} piece(s), {report['faults']} fault(s)"
        f" weighted {report['weighted_faults']},"
        f" ruined {report['ruined']}"
    ]
    if report["worst_kiln"]:
        lines.append(f"worst kiln: {report['worst_kiln']}")
    for row in report["by_kiln"]:
        if row["drift"] not in ("on_target", "unrecorded"):
            lines.append(
                f"  {row['name']} witness drift: {row['drift']}"
                f" (mean {int(row['mean_cone_difference_tenths']) / 10:+.1f}"
                " cones)"
            )
    lines += _yield_group_text("by kiln:", report["by_kiln"])
    lines += _yield_group_text("by schedule:", report["by_schedule"])
    lines += _yield_group_text("by clay:", report["by_clay"])
    lines += _yield_group_text("by glaze:", report["by_glaze"])
    return "\n".join(lines)


def planner_capacity_text(plan: dict[str, Any]) -> str:
    """Capacity plan: slots, demand, FIFO projections and warnings."""
    shift = ", extra shift" if plan["extra_shift"] else ""
    down = f", kiln {plan['kiln_down']} simulated down" if plan["kiln_down"] else ""
    lines = [
        f"capacity plan {plan['starts_on']}..{plan['horizon_ends_on']}"
        f" ({plan['horizon_weeks']} week(s), turnaround"
        f" {plan['effective_turnaround_days']}d{shift}{down}):"
        f" {plan['total_slots_in_horizon']} slot(s),"
        f" {plan['demand_pieces']} queued piece(s),"
        f" {plan['simulated_loads']} simulated load(s),"
        f" shelf fill {format_tenths(int(plan['average_shelf_fill_tenths_pct']))}"
    ]
    for kiln in plan["kilns"]:
        if kiln["available"]:
            lines.append(
                f"  kiln {kiln['code']} ({kiln['fuel']}, max cone"
                f" {kiln['max_cone']}): {kiln['slots_in_horizon']} slot(s)"
                f" at {kiln['typical_cycle_days']}d cycle,"
                f" {kiln['assigned_loads']} load(s)/"
                f"{kiln['assigned_pieces']} piece(s) assigned,"
                f" utilisation"
                f" {format_tenths(int(kiln['utilisation_tenths_pct']))},"
                f" next free {kiln['next_available_on']}"
            )
        else:
            lines.append(
                f"  kiln {kiln['code']}: unavailable" f" ({kiln['unavailable_reason']})"
            )
    for group in plan["demand_by_cone_group"]:
        overdue = f", {group['overdue']} overdue" if group["overdue"] else ""
        lines.append(
            f"  demand {group['cone_group']}: {group['pieces']} piece(s)" f"{overdue}"
        )
    for pipe in plan["pipeline_not_queued"]:
        if pipe["pieces"]:
            lines.append(
                f"  pipeline: {pipe['pieces']} {pipe['piece_status']}"
                f" piece(s) not queued for {pipe['next_kind']}"
            )
    for row in plan["projections"]:
        if row["projected_on"]:
            horizon = "" if row["within_horizon"] else " [beyond horizon]"
            expiry = " [expires first]" if row["expires_before_projection"] else ""
            lines.append(
                f"  {row['entry_code']} piece {row['piece_code']}"
                f" ({row['member_code']}) {row['kind']} queued"
                f" {row['queued_on']} -> {row['projected_on']}"
                f" kiln {row['kiln_code']} load #{row['load_no']}"
                f" shelf {row['shelf_no']} schedule"
                f" {row['schedule_code']} cone {row['target_cone']}"
                f"{horizon}{expiry}"
            )
        else:
            lines.append(
                f"  {row['entry_code']} piece {row['piece_code']}"
                f" ({row['member_code']}) {row['kind']}: unprojected"
                f" ({row['unprojected_reason']})"
            )
    if plan["backlog_weeks"] is not None:
        lines.append(
            f"backlog: {plan['backlog_weeks']} week(s) to clear"
            + (
                f", queue clears {plan['queue_clears_on']}"
                if plan["queue_clears_on"]
                else ""
            )
        )
    else:
        lines.append("backlog: does not clear (unprojected ware remains)")
    if plan["bottleneck_kiln"]:
        lines.append(f"bottleneck kiln: {plan['bottleneck_kiln']}")
    for warning in plan["warnings"]:
        lines.append(f"warning: {warning}")
    return "\n".join(lines)
