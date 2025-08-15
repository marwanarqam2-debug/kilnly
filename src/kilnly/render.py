"""Human-readable rendering of domain records for the CLI."""

from __future__ import annotations

from typing import Any

from .values import format_money, format_tenths


def _kg(tenths: int) -> str:
    """Kilograms stored as tenths, without the percent sign."""
    return format_tenths(tenths).removesuffix("%")


def member_line(member: dict[str, Any]) -> str:
    parts = [
        f"#{member['id']} {member['code']}",
        str(member["name"]),
        str(member["kind"]),
        str(member["status"]),
        f"joined {member['joined_on']}",
    ]
    if member["email"]:
        parts.append(str(member["email"]))
    return " | ".join(parts)


def clay_line(clay: dict[str, Any]) -> str:
    parts = [
        f"#{clay['id']} {clay['code']}",
        str(clay["name"]),
        f"cone {clay['cone_min']}-{clay['cone_max']}",
        f"shrinkage {format_tenths(int(clay['shrinkage_tenths']))}",
        f"absorption {format_tenths(int(clay['absorption_tenths']))}",
        f"grog {format_tenths(int(clay['grog_tenths']))}",
        str(clay["status"]),
    ]
    if clay["color"]:
        parts.append(str(clay["color"]))
    if clay["supplier"]:
        parts.append(f"from {clay['supplier']}")
    if clay["price_cents_per_kg"]:
        parts.append(f"{format_money(int(clay['price_cents_per_kg']))}/kg")
    return " | ".join(parts)


def invoice_text(invoice: dict[str, Any]) -> str:
    lines = [
        f"invoice #{invoice['id']} | {invoice['member_code']} |"
        f" {invoice['status']} | total"
        f" {format_money(int(invoice['total_cents']))} | paid"
        f" {format_money(int(invoice['paid_cents']))} | balance"
        f" {format_money(int(invoice['balance_cents']))}"
    ]
    if invoice["issued_on"]:
        lines[0] += f" | issued {invoice['issued_on']} due {invoice['due_on']}"
    for line in invoice["lines"]:
        source = str(line["source_type"])
        if line["source_id"] is not None:
            source += f" #{line['source_id']}"
        lines.append(
            f"  {line['description']} ({source}):"
            f" {format_money(int(line['amount_cents']))}"
        )
    for payment in invoice["payments"]:
        lines.append(
            f"  payment {payment['paid_on']} {payment['method']}:"
            f" {format_money(int(payment['amount_cents']))}"
        )
    return "\n".join(lines)


def invoice_line(invoice: dict[str, Any]) -> str:
    return (
        f"#{invoice['id']} {invoice['member_code']} | {invoice['status']} |"
        f" total {format_money(int(invoice['total_cents']))} | balance"
        f" {format_money(int(invoice['balance_cents']))}"
    )


def audit_line(entry: dict[str, Any]) -> str:
    entity = str(entry["entity"])
    if entry["entity_id"] is not None:
        entity += f" #{entry['entity_id']}"
    return (
        f"#{entry['id']} {entry['created_at']} {entry['actor']}"
        f" {entry['action']} {entity} {entry['detail']}"
    )


def listing(lines: list[str], empty: str) -> str:
    return "\n".join(lines) if lines else empty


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


def piece_line(piece: dict[str, Any]) -> str:
    parts = [
        f"#{piece['id']} {piece['code']}",
        str(piece["form"]),
        str(piece["member_code"]),
        str(piece["clay_code"]),
        str(piece["status"]),
        f"{piece['thickness_mm']}mm walls",
        f"{piece['height_mm']}x{piece['diameter_mm']}mm",
    ]
    if piece["glaze_code"]:
        parts.append(f"glaze {piece['glaze_code']}")
    if piece["food_ware"]:
        parts.append("food ware")
    if piece["bisque_ready_on"]:
        parts.append(f"bisque-ready {piece['bisque_ready_on']}")
    if piece["price_cents"]:
        parts.append(format_money(int(piece["price_cents"])))
    if piece["status"] == "sold" and piece["sold_price_cents"]:
        parts.append(f"sold {format_money(int(piece['sold_price_cents']))}")
    return " | ".join(parts)


def piece_event_line(event: dict[str, Any]) -> str:
    arrow = (
        f"{event['from_status']} -> {event['to_status']}"
        if event["from_status"]
        else str(event["to_status"])
    )
    line = f"{event['on_date']} {arrow}"
    if event["note"]:
        line += f" ({event['note']})"
    return line


def drying_line(row: dict[str, Any]) -> str:
    if row.get("warning"):
        return f"{row['code']} ({row['member_code']}): {row['warning']}"
    state = "READY" if row["ready"] else f"ready {row['bisque_ready_on']}"
    return (
        f"{row['code']} ({row['member_code']}) {row['form']}"
        f" {row['thickness_mm']}mm: drying since {row['drying_since']},"
        f" {row['days_waiting']}d, {state}"
    )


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


def resource_line(resource: dict[str, Any]) -> str:
    parts = [
        f"#{resource['id']} {resource['code']}",
        str(resource["name"]),
        str(resource["kind"]),
        str(resource["status"]),
    ]
    if resource["hourly_rate_cents"]:
        parts.append(f"{format_money(int(resource['hourly_rate_cents']))}/hour")
    return " | ".join(parts)


def booking_line(booking: dict[str, Any]) -> str:
    parts = [
        f"#{booking['id']}",
        str(booking["resource_code"]),
        str(booking["member_code"]),
        f"{booking['on_date']} {booking['start']}-{booking['end']}",
        str(booking["status"]),
    ]
    if booking["fee_cents"]:
        parts.append(format_money(int(booking["fee_cents"])))
    if booking["purpose"]:
        parts.append(str(booking["purpose"]))
    return " | ".join(parts)


def availability_text(report: dict[str, Any]) -> str:
    lines = [
        f"{report['resource_code']} on {report['on_date']}"
        f" ({report['resource_status']}):"
    ]
    for booking in report["bookings"]:
        lines.append(
            f"  booked {booking['start']}-{booking['end']}"
            f" by {booking['member_code']}"
        )
    for slot in report["free"]:
        lines.append(f"  free {slot['start']}-{slot['end']} ({slot['minutes']}m)")
    return "\n".join(lines)


def pass_line(studio_pass: dict[str, Any]) -> str:
    parts = [
        f"#{studio_pass['id']} {studio_pass['code']}",
        str(studio_pass["member_code"]),
        str(studio_pass["kind"]),
        f"{studio_pass['visits_remaining']} of"
        f" {studio_pass['visits_total']} visits left",
        f"expires {studio_pass['expires_on']}",
        str(studio_pass["status"]),
    ]
    if studio_pass.get("days_left") is not None:
        parts.append(f"{studio_pass['days_left']}d left")
    if studio_pass["price_cents"]:
        parts.append(format_money(int(studio_pass["price_cents"])))
    return " | ".join(parts)


def shelf_line(shelf: dict[str, Any]) -> str:
    parts = [
        f"#{shelf['id']} {shelf['code']}",
        str(shelf["size"]),
        f"holds {shelf['capacity_pieces']} pieces",
        str(shelf["status"]),
    ]
    if shelf["location"]:
        parts.insert(1, str(shelf["location"]))
    if shelf["monthly_rate_cents"]:
        parts.append(f"{format_money(int(shelf['monthly_rate_cents']))}/month")
    if shelf.get("live_rentals"):
        parts.append(f"{shelf['live_rentals']} live rental(s)")
    return " | ".join(parts)


def rental_line(rental: dict[str, Any]) -> str:
    parts = [
        f"#{rental['id']}",
        f"shelf {rental['shelf_code']}",
        str(rental["member_code"]),
        f"{rental['starts_on']} to {rental['ends_on']} ({rental['days']}d)",
        str(rental["status"]),
        f"fee {format_money(int(rental['fee_cents']))}",
        f"{rental['stored_count']}/{rental['capacity_pieces']} pieces stored",
    ]
    if rental.get("overdue"):
        parts.append("OVERDUE")
    elif rental.get("days_left") is not None:
        parts.append(f"{rental['days_left']}d left")
    if rental["refund_cents"]:
        parts.append(f"refund {format_money(int(rental['refund_cents']))}")
    return " | ".join(parts)


def rental_text(rental: dict[str, Any]) -> str:
    lines = [rental_line(rental)]
    for item in rental["stored_pieces"]:
        lines.append(f"  stored {item['piece_code']} since {item['assigned_on']}")
    return "\n".join(lines)


def occupancy_text(report: dict[str, Any]) -> str:
    lines = [
        f"shelves on {report['on_date']}: {report['rented']} rented,"
        f" {report['free']} free, {report['overdue']} overdue"
    ]
    for entry in report["shelves"]:
        if entry["rental"] is not None:
            rental = entry["rental"]
            lines.append(
                f"  {entry['shelf_code']} ({entry['status']}):"
                f" {rental['member_code']} until {rental['ends_on']},"
                f" {rental['stored_count']}/{entry['capacity_pieces']} pieces"
            )
        elif entry["overdue_rental"] is not None:
            rental = entry["overdue_rental"]
            lines.append(
                f"  {entry['shelf_code']} ({entry['status']}): OVERDUE"
                f" {rental['member_code']} ended {rental['ends_on']},"
                f" {rental['stored_count']} pieces still stored"
            )
        else:
            lines.append(f"  {entry['shelf_code']} ({entry['status']}): free")
    return "\n".join(lines)


def member_shelf_text(summary: dict[str, Any]) -> str:
    lines = [
        f"{summary['member_code']} on {summary['on_date']}:"
        f" {summary['shelf_count']} shelf rental(s),"
        f" {summary['stored_pieces']} pieces stored,"
        f" fees {format_money(int(summary['fee_cents']))},"
        f" {summary['overdue']} overdue"
    ]
    lines.extend(f"  {rental_line(rental)}" for rental in summary["rentals"])
    return "\n".join(lines)


def commission_line(commission: dict[str, Any]) -> str:
    parts = [
        f"#{commission['id']} {commission['code']}",
        f"maker {commission['member_code']}",
        f"client {commission['client_name']}",
        f"{commission['quantity']}x {commission['form']}",
        str(commission["clay_code"]),
        str(commission["status"]),
        f"due {commission['due_on']}",
        f"quote {format_money(int(commission['quoted_cents']))}",
        f"deposit {format_money(int(commission['deposit_cents']))}"
        f" ({commission['deposit_state']})",
        f"balance {format_money(int(commission['balance_cents']))}"
        f" ({commission['balance_state']})",
        f"{commission['finished_count']}/{commission['quantity']} finished",
    ]
    if commission["glaze_code"]:
        parts.insert(5, f"glaze {commission['glaze_code']}")
    if commission.get("days_overdue"):
        parts.append(f"{commission['days_overdue']}d OVERDUE")
    if commission["refund_cents"]:
        parts.append(f"refund {format_money(int(commission['refund_cents']))}")
    return " | ".join(parts)


def commission_text(commission: dict[str, Any]) -> str:
    lines = [
        commission_line(commission),
        f"  {commission['description']}",
    ]
    if commission["food_ware"]:
        lines.append("  food ware")
    for item in commission["pieces"]:
        lines.append(
            f"  piece {item['piece_code']} ({item['piece_status']})"
            f" linked {item['added_on']}"
        )
    return "\n".join(lines)


def pipeline_text(report: dict[str, Any]) -> str:
    lines = [
        f"commission pipeline on {report['on_date']}: {report['live']} live,"
        f" {report['overdue']} overdue, deposits unpaid"
        f" {format_money(int(report['deposits_unpaid_cents']))},"
        f" balances unpaid {format_money(int(report['balances_unpaid_cents']))}"
    ]
    for status in sorted(report["by_status"]):
        bucket = report["by_status"][status]
        lines.append(
            f"  {status}: {bucket['count']},"
            f" {format_money(int(bucket['quoted_cents']))} quoted"
        )
    return "\n".join(lines)


def workload_text(workload: dict[str, Any]) -> str:
    lines = [
        f"{workload['member_code']} on {workload['on_date']}:"
        f" {workload['live_count']} live commission(s),"
        f" {workload['pieces_owed']} pieces still owed,"
        f" {format_money(int(workload['quoted_cents']))} quoted"
    ]
    if workload["next_due_on"]:
        lines.append(f"  next due {workload['next_due_on']}")
    lines.extend(
        f"  {commission_line(commission)}" for commission in workload["commissions"]
    )
    return "\n".join(lines)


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


def task_line(task: dict[str, Any]) -> str:
    parts = [
        f"#{task['id']} {task['code']}",
        str(task["title"]),
        f"{task['target_kind']} {task['target_ref']}",
        str(task["kind"]),
        str(task["status"]),
        f"due {task['due_on']}",
    ]
    if task["interval_days"]:
        parts.append(f"every {task['interval_days']}d")
    if task["downtime"]:
        parts.append("downtime")
    if task["status"] == "done":
        parts.append(f"done {task['completed_on']}")
        if task["cost_cents"]:
            parts.append(f"cost {format_money(int(task['cost_cents']))}")
    if task.get("next_task_code"):
        parts.append(f"next {task['next_task_code']} due {task['next_due_on']}")
    return " | ".join(parts)


def overdue_task_line(row: dict[str, Any]) -> str:
    if row["days_overdue"]:
        when = f"{row['days_overdue']} days overdue"
    else:
        when = f"due in {row['days_until_due']} days"
    return (
        f"{row['code']} {row['title']} ({row['target_kind']}"
        f" {row['target_ref']}): {when}, {row['status']}"
    )


def maintenance_summary_text(summary: dict[str, Any]) -> str:
    lines = [
        f"open {summary['open']} ({summary['in_progress']} in progress),"
        f" {summary['overdue']} overdue, {summary['done']} done,"
        f" spent {format_money(int(summary['total_cost_cents']))}"
    ]
    for kind in sorted(summary["by_kind"]):
        bucket = summary["by_kind"][kind]
        lines.append(
            f"  {kind}: {bucket['tasks']} tasks,"
            f" {format_money(int(bucket['cost_cents']))}"
        )
    for target in sorted(summary["by_target"]):
        bucket = summary["by_target"][target]
        lines.append(
            f"  {target}: {bucket['tasks']} tasks,"
            f" {format_money(int(bucket['cost_cents']))}"
        )
    return "\n".join(lines)


def safety_line(check: dict[str, Any]) -> str:
    line = (
        f"{check['checked_on']} {check['area']} {check['kind']}:"
        f" {check['result']}, next due {check['next_due_on']}"
    )
    if check.get("task_code"):
        line += f", repair task {check['task_code']}"
    if check["notes"]:
        line += f" — {check['notes']}"
    return line


def compliance_line(row: dict[str, Any]) -> str:
    if row["result"] == "never":
        return f"{row['area']} {row['kind']}: NEVER CHECKED"
    state = "OVERDUE" if row["overdue"] else "ok"
    line = (
        f"{row['area']} {row['kind']}: {row['result']} on"
        f" {row['checked_on']}, next due {row['next_due_on']} ({state}"
    )
    if row["days_overdue"]:
        line += f", {row['days_overdue']} days"
    return line + ")"


def safety_summary_text(summary: dict[str, Any]) -> str:
    return (
        f"{summary['compliant']}/{summary['pairs']} checks compliant,"
        f" {summary['overdue']} overdue, {summary['never_done']} never"
        f" done, {summary['failed_latest']} failed,"
        f" {summary['open_safety_tasks']} open safety repairs"
    )


def venue_line(venue: dict[str, Any]) -> str:
    parts = [
        f"#{venue['id']} {venue['code']}",
        str(venue["name"]),
        str(venue["kind"]),
        f"{format_tenths(int(venue['commission_tenths']))} commission",
        str(venue["status"]),
        f"{venue['live_pieces']} live"
        f" ({format_money(int(venue['live_value_cents']))})",
        f"{venue['sold_pieces']} sold"
        f" ({format_money(int(venue['sold_gross_cents']))})",
    ]
    if venue["contact"]:
        parts.append(str(venue["contact"]))
    return " | ".join(parts)


def consignment_line(row: dict[str, Any]) -> str:
    parts = [
        f"#{row['id']}",
        f"piece {row['piece_code']}",
        f"maker {row['maker_code']}",
        f"at {row['venue_code']}",
        str(row["status"]),
        f"asking {format_money(int(row['asking_cents']))}",
        f"since {row['consigned_on']}",
    ]
    if row["status"] == "sold":
        parts.append(f"sold {format_money(int(row['sold_cents']))}")
        parts.append(f"commission {format_money(int(row['commission_cents']))}")
        parts.append(f"payout {format_money(int(row['payout_cents']))}")
        parts.append(
            f"settled {row['settled_on']}" if row["settled_on"] else "unsettled"
        )
    if row.get("invoice_id"):
        parts.append(f"invoice #{row['invoice_id']}")
    return " | ".join(parts)


def rotation_line(row: dict[str, Any]) -> str:
    return (
        f"#{row['id']} piece {row['piece_code']} at {row['venue_code']}:"
        f" {row['days_consigned']} days, asking"
        f" {format_money(int(row['asking_cents']))} — rotate or return"
    )


def payout_line(row: dict[str, Any]) -> str:
    return (
        f"{row['maker_code']}: {row['pieces']} pieces,"
        f" payout {format_money(int(row['payout_cents']))},"
        f" commission {format_money(int(row['commission_cents']))}"
    )


def sale_line(sale: dict[str, Any]) -> str:
    parts = [
        f"#{sale['id']}",
        f"piece {sale['piece_code']}",
        f"maker {sale['maker_code']}",
        f"to {sale['buyer']}",
        f"paid {format_money(int(sale['paid_cents']))}",
    ]
    if sale["discount_tenths"]:
        parts.append(
            f"list {format_money(int(sale['list_cents']))}"
            f" less {format_tenths(int(sale['discount_tenths']))}"
        )
    parts.append(f"studio {format_money(int(sale['studio_cut_cents']))}")
    parts.append(f"maker {format_money(int(sale['maker_payout_cents']))}")
    parts.append(f"{sale['method']} {sale['sold_on']}")
    if sale["refunded_on"]:
        parts.append(f"REFUNDED {sale['refunded_on']}")
    return " | ".join(parts)


def sales_summary_text(summary: dict[str, Any]) -> str:
    lines = [
        f"{summary['sales']} retail sales,"
        f" {format_money(int(summary['paid_cents']))} taken,"
        f" studio {format_money(int(summary['studio_cut_cents']))},"
        f" makers {format_money(int(summary['maker_payout_cents']))},"
        f" {summary['refunded']} refunded"
    ]
    for form in sorted(summary["by_form"]):
        bucket = summary["by_form"][form]
        lines.append(
            f"  {form}: {bucket['sales']} sales,"
            f" {format_money(int(bucket['paid_cents']))}"
        )
    for maker in sorted(summary["by_maker"]):
        bucket = summary["by_maker"][maker]
        lines.append(
            f"  maker {maker}: {bucket['sales']} sales, payout"
            f" {format_money(int(bucket['maker_payout_cents']))}"
        )
    lines.append(
        f"consigned live {summary['consigned_live']}"
        f" ({format_money(int(summary['consigned_value_cents']))}),"
        f" payouts owed {format_money(int(summary['payouts_owed_cents']))},"
        f" {summary['rotation_due']} due for rotation"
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


def exhibition_line(exhibition: dict[str, Any]) -> str:
    parts = [
        f"#{exhibition['id']} {exhibition['code']}",
        str(exhibition["name"]),
        str(exhibition["kind"]),
        f"{exhibition['starts_on']} to {exhibition['ends_on']}",
        f"entries by {exhibition['entry_deadline']}",
        f"fee {format_money(int(exhibition['entry_fee_cents']))}",
        f"{exhibition['accepted']}/{exhibition['capacity']} accepted",
        str(exhibition["status"]),
    ]
    if exhibition["location"]:
        parts.append(str(exhibition["location"]))
    return " | ".join(parts)


def entry_line(entry: dict[str, Any]) -> str:
    parts = [
        f"#{entry['id']}",
        f"piece {entry['piece_code']}",
        f"maker {entry['maker_code']}",
        f"at {entry['exhibition_code']}",
        str(entry["status"]),
        f"entered {entry['entered_on']}",
    ]
    if entry.get("fee_invoice_id"):
        parts.append(f"fee invoice #{entry['fee_invoice_id']}")
    if entry["jury_note"]:
        parts.append(str(entry["jury_note"]))
    if entry["checked_in_on"]:
        parts.append(f"checked in {entry['checked_in_on']}")
    if entry["checked_out_on"]:
        parts.append(f"checked out {entry['checked_out_on']}")
    if entry["award"]:
        parts.append(f"AWARD: {entry['award']}")
    if entry.get("promoted_entry_id"):
        parts.append(f"promoted entry #{entry['promoted_entry_id']}")
    return " | ".join(parts)


def exhibition_report_text(report: dict[str, Any]) -> str:
    lines = [
        exhibition_line(report),
        f"  {report['entries']} entries from {report['makers']} makers,"
        f" acceptance {format_tenths(int(report['acceptance_rate_tenths']))},"
        f" capacity used {format_tenths(int(report['capacity_used_tenths']))}",
        f"  fees invoiced {format_money(int(report['fees_invoiced_cents']))},"
        f" collected {format_money(int(report['fees_collected_cents']))}",
    ]
    for status in sorted(report["entries_by_status"]):
        lines.append(f"  {status}: {report['entries_by_status'][status]}")
    for award in report["awards"]:
        lines.append(
            f"  award: piece {award['piece_code']}"
            f" ({award['maker_code']}) — {award['award']}"
        )
    return "\n".join(lines)


def digest_text(report: dict[str, Any]) -> str:
    attention = report["attention"]
    ware = (
        ", ".join(f"{k} {v}" for k, v in sorted(report["pieces_by_status"].items()))
        or "none"
    )
    firings = (
        ", ".join(f"{k} {v}" for k, v in sorted(report["firings_by_status"].items()))
        or "none"
    )
    lines = [
        f"studio digest {report['since']} to {report['until']}"
        f" ({report['days']} days)",
        f"  ware: {report['pieces_total']} pieces ({ware});"
        f" finished {report['finished_in_window']},"
        f" sold {report['sold_in_window']},"
        f" broken {report['broken_in_window']}",
        f"  firings: {report['firings_in_window']} ({firings}),"
        f" {report['faults_in_window']} faults",
        f"  revenue: {format_money(int(report['revenue_cents']))}"
        f" (retail {format_money(int(report['retail_cents']))} from"
        f" {report['retail_sales']} sales, consignment"
        f" {format_money(int(report['consignment_cents']))});"
        f" commissions delivered {report['commissions_delivered']}"
        f" ({format_money(int(report['commission_cents']))}),"
        f" {report['open_commissions']} open",
        f"  bookings: {report['bookings']} bookings,"
        f" {report['booked_minutes']} minutes on"
        f" {report['active_resources']} resources,"
        f" utilisation {format_tenths(int(report['utilisation_tenths']))}",
        f"  tiles assessed {report['tiles_assessed']},"
        f" exhibition entries {report['exhibition_entries']},"
        f" outstanding invoices"
        f" {format_money(int(report['outstanding_cents']))}",
        f"  attention: {attention['overdue_maintenance']} overdue"
        f" maintenance, safety {attention['safety_overdue']} overdue /"
        f" {attention['safety_never_done']} never done /"
        f" {attention['safety_failed']} failed,"
        f" {attention['low_stock']} materials low"
        f" ({', '.join(attention['low_stock_codes']) or 'none'}),"
        f" {attention['expiring_rentals']} rentals and"
        f" {attention['expiring_passes']} passes expiring",
    ]
    return "\n".join(lines)


def data_result_line(verb: str, result: dict[str, Any]) -> str:
    return (
        f"{verb} {result['rows']} rows from {result['tables']} tables"
        f" (schema v{result['schema_version']}) to {result['path']}"
        f" ({result['bytes']} bytes, mode 0600)"
    )


def verify_line(verdict: dict[str, Any]) -> str:
    return (
        f"backup {verdict['path']}: OK, integrity {verdict['integrity']},"
        f" schema v{verdict['schema_version']},"
        f" {verdict['tables']} tables, {verdict['rows']} rows"
    )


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


def membership_line(membership: dict[str, Any]) -> str:
    parts = [
        f"#{membership['id']}",
        f"member {membership['member_code']}",
        f"plan {membership['plan_code']}"
        f" ({format_money(int(membership['monthly_cents']))}/month)",
        str(membership["status"]),
        f"since {membership['starts_on']}",
    ]
    if membership["ends_on"]:
        parts.append(f"ended {membership['ends_on']}")
    for freeze in membership["freezes"]:
        if freeze["actual_until_on"] is None:
            parts.append(
                f"frozen {freeze['from_on']} to" f" {freeze['planned_until_on']}"
            )
    return " | ".join(parts)


def charge_line(charge: dict[str, Any]) -> str:
    parts = [
        f"#{charge['id']}",
        f"member {charge['member_code']}",
        f"{charge['plan_code']} dues {charge['period']}",
        f"{charge['active_days']}/{charge['days_in_month']} days",
        format_money(int(charge["amount_cents"])),
        str(charge["status"]),
    ]
    if charge["invoice_id"]:
        parts.append(
            f"invoice #{charge['invoice_id']}"
            f" ({charge['invoice_status']}, balance"
            f" {format_money(int(charge['invoice_balance_cents'] or 0))})"
        )
    if charge["waive_note"]:
        parts.append(str(charge["waive_note"]))
    return " | ".join(parts)


def generate_text(result: dict[str, Any]) -> str:
    lines = [
        f"dues {result['period']}: {result['created_count']} charges"
        f" totalling {format_money(int(result['total_cents']))},"
        f" {result['skipped']} skipped"
    ]
    lines.extend(f"  {charge_line(c)}" for c in result["created"])
    return "\n".join(lines)


def arrears_line(row: dict[str, Any]) -> str:
    return (
        f"member {row['member_code']}:"
        f" {format_money(int(row['owed_cents']))} owed over"
        f" {row['charges']} charges, oldest {row['oldest_period']}"
    )


def statement_text(statement: dict[str, Any]) -> str:
    if statement["membership"] is None:
        return f"member {statement['member_code']} has no live membership"
    lines = [membership_line(statement["membership"])]
    lines.extend(f"  {charge_line(c)}" for c in statement["charges"])
    lines.append(
        f"  due {format_money(int(statement['due_cents']))},"
        f" invoiced {format_money(int(statement['invoiced_cents']))},"
        f" waived {format_money(int(statement['waived_cents']))}"
    )
    return "\n".join(lines)


def entitlements_text(result: dict[str, Any]) -> str:
    return (
        f"member {result['member_code']} on {result['plan_code']}"
        f" ({result['membership_status']}) in {result['period']}:"
        f" {result['booked_minutes']} of {result['included_minutes']}"
        f" included minutes used over {result['bookings']} bookings,"
        f" {result['remaining_minutes']} remaining,"
        f" {result['overage_minutes']} overage;"
        f" {result['guest_passes']} guest passes,"
        f" shelf -{format_tenths(int(result['shelf_discount_tenths']))},"
        f" firing -{format_tenths(int(result['firing_discount_tenths']))}"
    )


def membership_summary_text(summary: dict[str, Any]) -> str:
    by_status = (
        ", ".join(f"{k} {v}" for k, v in sorted(summary["by_status"].items())) or "none"
    )
    return (
        f"memberships: {summary['memberships']} ({by_status}) on"
        f" {summary['plans']} plans, recurring"
        f" {format_money(int(summary['monthly_recurring_cents']))}/month;"
        f" {summary['due_charges']} due charges"
        f" ({format_money(int(summary['due_cents']))}),"
        f" {summary['members_in_arrears']} members in arrears"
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


def cost_sheet_line(sheet: dict[str, Any]) -> str:
    return (
        f"#{sheet['id']} piece {sheet['piece_code']} ({sheet['form']},"
        f" {sheet['member_code']}) | {sheet['status']} | cost"
        f" {format_money(int(sheet['total_cents']))} | suggested"
        f" {format_money(int(sheet['suggested_cents']))} | shelf price"
        f" {format_money(int(sheet['piece_price_cents']))}"
    )


def cost_sheet_text(sheet: dict[str, Any]) -> str:
    lines = [
        cost_sheet_line(sheet),
        f"  clay {format_money(int(sheet['clay_cents']))}"
        f" (wastage {format_tenths(int(sheet['wastage_tenths']))})",
        f"  glaze {format_money(int(sheet['glaze_cents']))}"
        f" ({sheet['glaze_volume_ml']} ml, {sheet['glaze_volume_source']})",
        f"  firing {format_money(int(sheet['firing_cents']))}",
        f"  labour {format_money(int(sheet['labour_cents']))}"
        f" ({sheet['labour_minutes']} minutes)",
    ]
    if sheet["other_cents"]:
        lines.append(
            f"  other {format_money(int(sheet['other_cents']))}"
            f" ({sheet['other_note']})"
        )
    lines.append(
        f"  overhead {format_money(int(sheet['overhead_cents']))}"
        f" ({format_tenths(int(sheet['overhead_tenths']))}), markup"
        f" {format_tenths(int(sheet['markup_tenths']))}"
    )
    return "\n".join(lines)


def underpriced_line(row: dict[str, Any]) -> str:
    if row["suggested_cents"] is None:
        return (
            f"piece {row['piece_code']} ({row['form']}, {row['member_code']}):"
            f" priced {format_money(int(row['price_cents']))}, {row['reason']}"
        )
    return (
        f"piece {row['piece_code']} ({row['form']}, {row['member_code']}):"
        f" priced {format_money(int(row['price_cents']))} against suggested"
        f" {format_money(int(row['suggested_cents']))}, short"
        f" {format_money(int(row['shortfall_cents']))}"
    )


def margin_line(row: dict[str, Any]) -> str:
    flag = " BELOW COST" if row["below_cost"] else ""
    return (
        f"piece {row['piece_code']} ({row['form']}, {row['member_code']}):"
        f" fetched {format_money(int(row['fetched_cents']))}, cost"
        f" {format_money(int(row['cost_cents']))}, margin"
        f" {format_money(int(row['margin_cents']))}"
        f" ({format_tenths(int(row['margin_tenths']))}){flag}"
    )


def costing_summary_text(summary: dict[str, Any]) -> str:
    return (
        f"cost sheets: {summary['sheets']} ({summary['final_sheets']} final,"
        f" {summary['draft_sheets']} draft) over"
        f" {summary['pieces_costed']} pieces, average cost"
        f" {format_money(int(summary['average_total_cents']))}, average"
        f" suggested {format_money(int(summary['average_suggested_cents']))};"
        f" {summary['underpriced_finished']} finished pieces underpriced,"
        f" {summary['sold_below_cost']} sold below cost, total margin"
        f" {format_money(int(summary['total_margin_cents']))}"
    )


def gift_card_line(card: dict[str, Any]) -> str:
    parts = [
        f"#{card['id']} {card['code']}",
        str(card["status"]),
        f"balance {format_money(int(card['balance_cents']))}"
        f" of {format_money(int(card['initial_cents']))}",
        f"issued {card['issued_on']}",
        f"expires {card['expires_on']}",
    ]
    if card["recipient"]:
        parts.append(f"for {card['recipient']}")
    if card["purchaser_code"]:
        parts.append(f"bought by {card['purchaser_code']}")
    if card["invoice_id"]:
        parts.append(f"invoice #{card['invoice_id']}")
    if card["past_expiry"]:
        parts.append("PAST EXPIRY (sweep pending)")
    return " | ".join(parts)


def gift_card_text(card: dict[str, Any]) -> str:
    lines = [gift_card_line(card)]
    for event in card["events"]:
        amount = int(event["amount_cents"])
        lines.append(
            f"  {event['on_date']} {event['kind']}:"
            f" {format_money(amount) if amount >= 0 else '-' + format_money(-amount)}"
            f" -> balance {format_money(int(event['balance_after_cents']))}"
            + (f" (invoice #{event['invoice_id']})" if event["invoice_id"] else "")
            + (f" — {event['note']}" if event["note"] else "")
        )
    return "\n".join(lines)


def redeem_line(card: dict[str, Any]) -> str:
    return (
        f"redeemed {format_money(int(card['redeemed_now_cents']))} against"
        f" invoice #{card['invoice_id_paid']} | {gift_card_line(card)}"
    )


def expire_text(result: dict[str, Any]) -> str:
    lines = [
        f"expiry sweep {result['on']}: {result['expired_count']} cards"
        f" expired, {format_money(int(result['released_cents']))} released"
    ]
    lines.extend(f"  {gift_card_line(c)}" for c in result["expired"])
    return "\n".join(lines)


def liability_text(report: dict[str, Any]) -> str:
    by_status = (
        ", ".join(f"{k} {v}" for k, v in sorted(report["by_status"].items())) or "none"
    )
    return (
        f"gift cards: {report['cards']} ({by_status}), issued"
        f" {format_money(int(report['issued_cents']))}, outstanding"
        f" liability {format_money(int(report['outstanding_cents']))} on"
        f" {report['active_cards']} active cards;"
        f" {format_money(int(report['expiring_soon_cents']))} expires"
        f" within 30 days ({report['expiring_soon_cards']} cards),"
        f" {format_money(int(report['past_expiry_cents']))} past expiry"
        f" awaiting sweep ({report['past_expiry_cards']} cards)"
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


def safety_attention_text(report: dict[str, Any]) -> str:
    lines = [f"safety attention {report['on']}:", clearance_text(report["ventilation"])]
    for row in report["cleaning_overdue"]:
        lines.append(f"  cleaning: {cleaning_status_line(row)}")
    for chemical in report["chemicals_quarantined"]:
        lines.append(f"  quarantined: {chemical_line(chemical)}")
    for chemical in report["chemicals_over_limit"]:
        lines.append(f"  over limit: {chemical_line(chemical)}")
    for chemical in report["sds_expired"]:
        lines.append(f"  SDS expired: {chemical_line(chemical)}")
    for chemical in report["sds_expiring"]:
        lines.append(f"  SDS expiring: {chemical_line(chemical)}")
    if len(lines) == 2 and report["ventilation"]["state"] == "cleared":
        lines.append("  nothing needs attention")
    lines.append(f"  {report['chemicals_registered']} chemicals registered")
    return "\n".join(lines)


def cancellation_line(booking: dict[str, Any]) -> str:
    line = booking_line(booking)
    fee = int(booking.get("cancellation_fee_cents") or 0)
    if booking.get("fee_waived"):
        line += " | cancellation fee waived"
    elif fee:
        line += (
            f" | cancellation fee {format_money(fee)}"
            f" ({booking.get('cancellation_percent')}% of fee,"
            f" {booking.get('notice_minutes')} minutes notice)"
        )
    else:
        line += " | no cancellation fee"
    if booking.get("cancellation_note"):
        line += f" — {booking['cancellation_note']}"
    promoted = booking.get("promoted_booking")
    if promoted:
        line += (
            f" | waitlist promoted: {promoted['member_code']}"
            f" booking #{promoted['id']}"
        )
    invoice = booking.get("cancellation_invoice")
    if invoice:
        line += f" | fee invoiced as invoice #{invoice['id']}"
    return line


def waitlist_line(entry: dict[str, Any]) -> str:
    parts = [
        f"#{entry['id']}",
        str(entry["resource_code"]),
        str(entry["member_code"]),
        f"{entry['on_date']} {entry['start']}-{entry['end']}",
        str(entry["status"]),
    ]
    if entry["position"] is not None:
        parts.append(f"position {entry['position']}")
    if entry["promoted_booking_id"]:
        parts.append(f"booking #{entry['promoted_booking_id']}")
    if entry["purpose"]:
        parts.append(str(entry["purpose"]))
    return " | ".join(parts)


def waitlist_expire_text(result: dict[str, Any]) -> str:
    lines = [
        f"waitlist sweep {result['on']}: {result['expired_count']}" " entries expired"
    ]
    lines.extend(f"  {waitlist_line(e)}" for e in result["expired"])
    return "\n".join(lines)


def waitlist_summary_text(summary: dict[str, Any]) -> str:
    by_status = (
        ", ".join(f"{k} {v}" for k, v in sorted(summary["by_status"].items())) or "none"
    )
    return (
        f"waitlist: {summary['entries']} entries ({by_status}),"
        f" {summary['waiting']} waiting"
        f" ({summary['waiting_past']} for days already past),"
        f" {summary['promoted']} promoted;"
        f" {summary['cancellations']} cancellations charged"
        f" {format_money(int(summary['cancellation_fees_cents']))} in fees"
    )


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


def shipment_line(shipment: dict[str, Any]) -> str:
    parts = [
        f"#{shipment['id']} {shipment['code']}",
        str(shipment["recipient"]),
        f"{shipment['carrier']} {shipment['service']} {shipment['zone']}",
        str(shipment["status"]),
        f"{shipment['piece_count']} pieces",
    ]
    if shipment["total_cents"]:
        parts.append(format_money(int(shipment["total_cents"])))
    if shipment["tracking_code"]:
        parts.append(f"tracking {shipment['tracking_code']}")
    if shipment["expected_on"] and shipment["status"] in (
        "dispatched",
        "in_transit",
    ):
        parts.append(f"expected {shipment['expected_on']}")
        if shipment["overdue_days"]:
            parts.append(f"{shipment['overdue_days']} days overdue")
    if shipment["delivered_on"]:
        parts.append(
            f"delivered {shipment['delivered_on']} signed {shipment['signed_by']}"
        )
    if shipment["claim_status"] != "none":
        parts.append(
            f"claim {shipment['claim_status']}"
            f" {format_money(int(shipment['claim_cents']))}"
        )
    return " | ".join(parts)


def shipment_text(shipment: dict[str, Any]) -> str:
    lines = [shipment_line(shipment)]
    destination = ", ".join(
        str(shipment[field])
        for field in ("address", "city", "postcode", "country")
        if shipment[field]
    )
    if destination:
        lines.append(f"  to {destination} (member {shipment['member_code']})")
    for piece in shipment["pieces"]:
        lines.append(
            f"  {piece['piece_code']} {piece['form']} {piece['fragility']}"
            f" fragility, value {format_money(int(piece['value_cents']))}"
            + ("; restocked" if piece["restocked"] else "")
        )
    if shipment["packing"]:
        checklist = ", ".join(
            f"{'[x]' if item['checked_on'] else '[ ]'} {item['material']}"
            for item in shipment["packing"]
        )
        lines.append(f"  packing: {checklist}")
    if shipment["parcel_weight_grams"]:
        lines.append(
            f"  parcel {shipment['parcel_weight_grams']}g"
            f" {shipment['length_mm']}x{shipment['width_mm']}"
            f"x{shipment['height_mm']}mm; postage"
            f" {format_money(int(shipment['postage_cents']))} + insurance"
            f" {format_money(int(shipment['insurance_cents']))}"
            f" (insured {format_money(int(shipment['insured_value_cents']))})"
            f" + packing {format_money(int(shipment['packing_cents']))}"
            f" = {format_money(int(shipment['total_cents']))}"
            f"; balance {format_money(int(shipment['balance_cents']))}"
        )
    if shipment["invoice_id"]:
        lines.append(
            f"  invoice #{shipment['invoice_id']} ({shipment['invoice_state']})"
        )
    for event in shipment["events"]:
        text = f"  {event['on_date']} {event['kind']}"
        if event["location"]:
            text += f" at {event['location']}"
        if event["note"]:
            text += f": {event['note']}"
        lines.append(text)
    return "\n".join(lines)


def shipment_transit_line(row: dict[str, Any]) -> str:
    parts = [
        str(row["code"]),
        str(row["recipient"]),
        f"{row['carrier']} {row['service']}",
        str(row["status"]),
        f"dispatched {row['dispatched_on']}",
        f"expected {row['expected_on']}",
    ]
    if row["overdue_days"]:
        parts.append(f"{row['overdue_days']} days overdue")
    if row["last_location"]:
        parts.append(f"last at {row['last_location']}")
    return " | ".join(parts)


def shipment_claim_line(row: dict[str, Any]) -> str:
    return (
        f"{row['code']} | {row['recipient']} | claim {row['claim_status']}"
        f" {format_money(int(row['claim_cents']))} of insured"
        f" {format_money(int(row['insured_value_cents']))}"
        f" | {row['claim_note']}"
    )


def shipping_summary_text(summary: dict[str, Any]) -> str:
    by_status = (
        ", ".join(f"{k} {v}" for k, v in sorted(summary["by_status"].items())) or "none"
    )
    return (
        f"shipping: {summary['shipments']} shipments ({by_status});"
        f" {summary['in_transit']} in transit, {summary['overdue']} overdue;"
        f" charged {format_money(int(summary['shipping_charged_cents']))},"
        f" settled {format_money(int(summary['shipping_settled_cents']))};"
        f" {summary['open_claims']} open claims,"
        f" {format_money(int(summary['claims_paid_cents']))} claims paid"
    )


def repair_line(job: dict[str, Any]) -> str:
    parts = [
        f"#{job['id']} {job['code']}",
        str(job["customer"]),
        f"{job['damage_type']} ({job['severity']})",
        str(job["status"]),
    ]
    if job["method"]:
        parts.append(str(job["method"]))
    if job["quote_cents"]:
        parts.append(f"quote {format_money(int(job['quote_cents']))}")
    if job["promised_on"] and job["status"] in (
        "quoted",
        "approved",
        "in_repair",
        "curing",
        "quality_check",
        "ready",
    ):
        parts.append(f"promised {job['promised_on']}")
        if job["overdue_days"]:
            parts.append(f"{job['overdue_days']} days overdue")
    if job["rework_count"]:
        parts.append(f"rework x{job['rework_count']}")
    if job["status"] == "ready":
        parts.append(f"balance {format_money(int(job['balance_cents']))}")
    if job["status"] == "collected" and job["warranty_until_on"]:
        parts.append(f"warranty until {job['warranty_until_on']}")
    if job["in_warranty"]:
        parts.append("warranty work")
    return " | ".join(parts)


def repair_text(job: dict[str, Any]) -> str:
    lines = [repair_line(job), f"  {job['description']}"]
    if job["piece_code"]:
        lines.append(f"  studio piece {job['piece_code']}")
    if job["food_ware"]:
        safe = job["food_safe_after"]
        lines.append(
            "  food ware"
            + (
                "; food-safe after repair"
                if safe
                else "; NOT food-safe after repair"
                + (" (waiver recorded)" if job["food_waiver"] else "")
                if safe is not None
                else ""
            )
        )
    for method, verdict in job.get("method_verdicts", {}).items():
        if verdict["compatible"]:
            lines.append(f"  {method}: possible")
        else:
            lines.append(f"  {method}: no — {'; '.join(verdict['reasons'])}")
    for material in job["materials"]:
        lines.append(
            f"  material {material['material']} {material['grams']}g"
            f" {format_money(int(material['cost_cents']))}"
            + (" (billable)" if material["billable"] else "")
        )
    if job["deposit_invoice_id"]:
        lines.append(
            f"  deposit invoice #{job['deposit_invoice_id']}"
            f" ({job['deposit_state']})"
        )
    if job["balance_invoice_id"]:
        lines.append(
            f"  balance invoice #{job['balance_invoice_id']}"
            f" ({job['balance_state']})"
        )
    for event in job["events"]:
        text = f"  {event['on_date']} {event['kind']}"
        if event["note"]:
            text += f": {event['note']}"
        if event["amount_cents"]:
            text += f" ({format_money(int(event['amount_cents']))})"
        lines.append(text)
    return "\n".join(lines)


def repair_queue_line(row: dict[str, Any]) -> str:
    parts = [
        str(row["code"]),
        str(row["customer"]),
        f"{row['damage_type']} ({row['severity']})",
        str(row["method"] or "unquoted"),
        str(row["status"]),
    ]
    if row["promised_on"]:
        parts.append(f"promised {row['promised_on']}")
    if row["overdue_days"]:
        parts.append(f"{row['overdue_days']} days overdue")
    if row["rework_count"]:
        parts.append(f"rework x{row['rework_count']}")
    return " | ".join(parts)


def repair_warranty_line(row: dict[str, Any]) -> str:
    parts = [
        str(row["code"]),
        str(row["customer"]),
        str(row["method"] or ""),
        str(row["status"]),
        f"warranty until {row['warranty_until_on']}",
        f"{row['warranty_claims']} claims",
    ]
    if row["in_warranty"]:
        parts.append("in warranty work now")
    return " | ".join(parts)


def repair_summary_text(summary: dict[str, Any]) -> str:
    by_status = (
        ", ".join(f"{k} {v}" for k, v in sorted(summary["by_status"].items())) or "none"
    )
    return (
        f"repairs: {summary['jobs']} jobs ({by_status});"
        f" {summary['open_jobs']} open, {summary['overdue']} overdue;"
        f" collected revenue {format_money(int(summary['revenue_cents']))};"
        f" outstanding {format_money(int(summary['outstanding_cents']))};"
        f" rework x{summary['rework_total']} on {summary['jobs_reworked']} jobs;"
        f" {summary['warranty_claims']} warranty claims"
    )


def quality_line(row: dict[str, Any]) -> str:
    parts = [
        f"#{row['id']} {row['code']}",
        f"piece {row['piece_code']}",
        str(row["grade"]),
        f"{row['points']} flaw points",
        str(row["disposition"]),
    ]
    if row["base_price_cents"]:
        parts.append(
            f"{format_money(int(row['base_price_cents']))} ->"
            f" {format_money(int(row['adjusted_price_cents']))}"
        )
    if not row["food_safe_after"]:
        parts.append("not food ware")
    if row["refireable"] and row["disposition"] == "pending":
        parts.append("refireable")
    return " | ".join(parts)


def quality_text(row: dict[str, Any]) -> str:
    lines = [quality_line(row)]
    lines.append(
        f"  inspected {row['inspected_on']} by {row['inspector']}"
        f" | {row['form']} | clay {row['clay_code']}"
        + (f" | glaze {row['glaze_code']}" if row["glaze_code"] else "")
        + f" | piece {row['piece_status']}"
    )
    for flaw in row["flaws"]:
        lines.append(
            f"  flaw {flaw['kind']} ({flaw['severity']}, {flaw['location']})"
            f" {flaw['points']} points" + (f": {flaw['note']}" if flaw["note"] else "")
        )
    if not row["flaws"]:
        lines.append("  no flaws found")
    for reason in row.get("reasons", []):
        lines.append(f"  {reason}")
    if row["markdown_cents"]:
        lines.append(
            f"  markdown {format_money(int(row['markdown_cents']))}"
            + (" applied to shelf price" if row["price_applied"] else "")
        )
    if row["disposition_on"]:
        lines.append(
            f"  {row['disposition']} {row['disposition_on']}"
            + (f": {row['disposition_note']}" if row["disposition_note"] else "")
        )
    if row["notes"]:
        lines.append(f"  {row['notes']}")
    return "\n".join(lines)


def quality_flaw_text(report: dict[str, Any]) -> str:
    lines = [f"flaws across {report['inspections']} inspections:"]
    for kind, bucket in sorted(
        report["by_kind"].items(), key=lambda item: -int(item[1]["flaws"])
    ):
        lines.append(
            f"  {kind}: {bucket['flaws']} flaws"
            f" ({bucket['major']} major, {bucket['points']} points)"
        )
    for label, mapping in (("glaze", report["by_glaze"]), ("clay", report["by_clay"])):
        for key, bucket in sorted(mapping.items()):
            lines.append(
                f"  {label} {key}: {bucket['flaws']} flaws on"
                f" {bucket['inspections_with_flaws']} pieces"
            )
    return "\n".join(lines)


def quality_summary_text(summary: dict[str, Any]) -> str:
    by_grade = (
        ", ".join(f"{k} {v}" for k, v in sorted(summary["by_grade"].items())) or "none"
    )
    return (
        f"quality: {summary['inspections']} inspections ({by_grade});"
        f" {summary['pending_disposition']} awaiting disposition;"
        f" markdowns {format_money(int(summary['markdown_cents']))};"
        f" {summary['seconds_on_shelf']} seconds on shelf worth"
        f" {format_money(int(summary['seconds_value_cents']))};"
        f" {summary['uninspected_finished']} finished uninspected;"
        f" {summary['food_ware_demoted']} demoted from food ware"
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


def set_line(row: dict[str, Any]) -> str:
    composition = ", ".join(
        f"{entry['have']}/{entry['target']} {entry['form']}"
        for entry in row["composition"]
    )
    parts = [
        f"#{row['id']} {row['code']}",
        str(row["name"]),
        str(row["member_code"]),
        str(row["status"]),
        composition,
    ]
    if row["set_price_cents"]:
        parts.append(format_money(int(row["set_price_cents"])))
    if row["allow_mixed"]:
        parts.append("mixed")
    if row["status"] == "sold" and row["buyer"]:
        parts.append(f"sold to {row['buyer']}")
    return " | ".join(parts)


def set_text(row: dict[str, Any]) -> str:
    lines = [set_line(row)]
    if row["pieces_value_cents"]:
        lines.append(
            f"  pieces {format_money(int(row['pieces_value_cents']))}"
            f" less bundle discount"
            f" {format_money(int(row['bundle_discount_cents']))}"
            f" = {format_money(int(row['set_price_cents']))}"
        )
    for item in row["items"]:
        line = (
            f"  {item['piece_code']} {item['form']}"
            f" {item['clay_code']}/{item['glaze_code'] or 'unglazed'}"
            f" {format_money(int(item['price_cents']))} ({item['status']})"
        )
        if item["allocated_price_cents"] is not None:
            line += f" allocated {format_money(int(item['allocated_price_cents']))}"
        lines.append(line)
    missing = [
        f"{entry['missing']} {entry['form']}"
        for entry in row["composition"]
        if entry["missing"]
    ]
    if missing and row["status"] in ("building", "complete"):
        lines.append(f"  still needs {', '.join(missing)}")
    if row.get("sale_ids"):
        lines.append("  sales " + ", ".join(f"#{i}" for i in row["sale_ids"]))
    if row["notes"]:
        lines.append(f"  {row['notes']}")
    return "\n".join(lines)


def sets_summary_text(summary: dict[str, Any]) -> str:
    by_status = (
        ", ".join(f"{k} {v}" for k, v in sorted(summary["by_status"].items())) or "none"
    )
    return (
        f"sets: {summary['sets']} ({by_status});"
        f" {summary['pieces_in_sets']} pieces in live sets worth"
        f" {format_money(int(summary['live_value_cents']))};"
        f" sold {format_money(int(summary['sold_value_cents']))};"
        f" {len(summary['incomplete'])} incomplete"
    )


def tool_line(row: dict[str, Any]) -> str:
    parts = [
        f"#{row['id']} {row['code']}",
        str(row["name"]),
        str(row["kind"]),
        str(row["condition"]),
        str(row["status"]),
        f"{row['loan_days']}d loans",
    ]
    if row["replacement_cents"]:
        parts.append(f"replacement {format_money(int(row['replacement_cents']))}")
    if row["daily_fine_cents"]:
        parts.append(f"fine {format_money(int(row['daily_fine_cents']))}/day")
    if row.get("borrower_code"):
        parts.append(f"out to {row['borrower_code']} ({row['open_loan_code']})")
    if row.get("service_due_on"):
        parts.append(f"service due {row['service_due_on']}")
    if row.get("days_overdue"):
        parts.append(f"{row['days_overdue']}d overdue for service")
    return " | ".join(parts)


def tool_loan_line(row: dict[str, Any]) -> str:
    parts = [
        f"#{row['id']} {row['code']}",
        f"{row['tool_code']} to {row['member_code']}",
        str(row["status"]),
        f"out {row['checked_out_on']} due {row['due_on']}",
    ]
    if row["returned_on"]:
        parts.append(f"back {row['returned_on']} {row['condition_in']}")
    if row["overdue_days"]:
        parts.append(f"{row['overdue_days']}d overdue")
    if row["charge_cents"]:
        parts.append(
            f"charge {format_money(int(row['charge_cents']))}"
            f" ({row['charge_state']})"
        )
    if row.get("invoice_id"):
        parts.append(f"invoice #{row['invoice_id']}")
    return " | ".join(parts)


def tool_overdue_line(row: dict[str, Any]) -> str:
    return (
        tool_loan_line(row)
        + f" | {row['days_overdue']}d overdue"
        + f" | fine so far {format_money(int(row['fine_so_far_cents']))}"
    )


def tools_summary_text(summary: dict[str, Any]) -> str:
    by_status = (
        ", ".join(f"{k} {v}" for k, v in sorted(summary["by_status"].items())) or "none"
    )
    return (
        f"tools: {summary['tools']} ({by_status}); {summary['out']} on loan,"
        f" {summary['overdue']} overdue,"
        f" {summary['maintenance_due']} due maintenance;"
        f" charges {format_money(int(summary['charges_cents']))}"
        f" ({format_money(int(summary['uninvoiced_charges_cents']))} uninvoiced);"
        f" replacement value"
        f" {format_money(int(summary['replacement_value_cents']))}"
    )


def wholesale_account_line(row: dict[str, Any]) -> str:
    parts = [
        f"#{row['id']} {row['code']}",
        str(row["name"]),
        str(row["kind"]),
        str(row["status"]),
        f"base {format_tenths(int(row['base_discount_tenths']))} off",
        f"net {row['terms_days']}",
        f"min {row['min_pieces']} pieces",
    ]
    if row["credit_limit_cents"]:
        parts.append(f"credit {format_money(int(row['credit_limit_cents']))}")
    if row["balance_cents"]:
        parts.append(f"balance {format_money(int(row['balance_cents']))}")
    return " | ".join(parts)


def wholesale_order_line(row: dict[str, Any]) -> str:
    parts = [
        f"#{row['id']} {row['code']}",
        str(row["account_code"]),
        str(row["status"]),
        f"{row['piece_count']} pieces",
        f"gross {format_money(int(row['gross_cents']))}",
        f"{format_tenths(int(row['effective_discount_tenths']))} off",
        f"net {format_money(int(row['total_cents']))}",
    ]
    if row["credit_cents"]:
        parts.append(f"credits {format_money(int(row['credit_cents']))}")
    return " | ".join(parts)


def wholesale_order_text(row: dict[str, Any]) -> str:
    lines = [wholesale_order_line(row)]
    lines.append(
        f"  placed {row['placed_on']}"
        + (f" required {row['required_on']}" if row["required_on"] else "")
        + (f" fulfilled {row['fulfilled_on']}" if row["fulfilled_on"] else "")
    )
    for item in row["items"]:
        line = (
            f"  {item['piece_code']} {item['form']} ({item['maker_code']}):"
            f" {format_money(int(item['list_cents']))} ->"
            f" {format_money(int(item['net_cents']))} ({item['status']})"
        )
        if item["credit_cents"]:
            line += f" credit {format_money(int(item['credit_cents']))}"
        lines.append(line)
    if row.get("invoice"):
        lines.append("  " + wholesale_invoice_line(row["invoice"]))
    if row["notes"]:
        lines.append(f"  {row['notes']}")
    return "\n".join(lines)


def wholesale_invoice_line(row: dict[str, Any]) -> str:
    parts = [
        f"#{row['id']} {row['code']}",
        str(row["account_code"]),
        f"order {row['order_code']}",
        str(row["status"]),
        f"total {format_money(int(row['total_cents']))}",
        f"paid {format_money(int(row['paid_cents']))}",
        f"balance {format_money(int(row['balance_cents']))}",
        f"due {row['due_on']}",
    ]
    if row["credit_cents"]:
        parts.append(f"credits {format_money(int(row['credit_cents']))}")
    if row.get("days_overdue"):
        parts.append(f"{row['days_overdue']}d overdue")
    return " | ".join(parts)


def wholesale_statement_text(row: dict[str, Any]) -> str:
    lines = [
        f"{row['account_code']} {row['account_name']} ({row['status']})"
        f" | net {row['terms_days']}"
        f" | balance {format_money(int(row['balance_cents']))}"
        f" | overdue {format_money(int(row['overdue_cents']))}"
    ]
    if row["credit_owed_cents"]:
        lines[0] += f" | credit owed {format_money(int(row['credit_owed_cents']))}"
    for invoice in row["invoices"]:
        lines.append("  " + wholesale_invoice_line(invoice))
    return "\n".join(lines)


def wholesale_maker_line(row: dict[str, Any]) -> str:
    return (
        f"{row['maker_code']} | {row['pieces']} pieces"
        f" | retained {format_money(int(row['retained_cents']))}"
        f" | studio cut {format_money(int(row['studio_cut_cents']))}"
        f" | payout {format_money(int(row['payout_cents']))}"
    )


def wholesale_summary_text(summary: dict[str, Any]) -> str:
    by_status = (
        ", ".join(f"{k} {v}" for k, v in sorted(summary["by_status"].items())) or "none"
    )
    return (
        f"wholesale: {summary['accounts']} accounts,"
        f" {summary['orders']} orders ({by_status});"
        f" net {format_money(int(summary['net_cents']))},"
        f" credits {format_money(int(summary['credits_cents']))},"
        f" balance {format_money(int(summary['balance_cents']))},"
        f" overdue {format_money(int(summary['overdue_cents']))}"
        f" on {summary['overdue_invoices']} invoices"
    )


def waste_drum_line(row: dict[str, Any]) -> str:
    parts = [
        f"#{row['id']} {row['code']}",
        str(row["hazard_class"]),
        str(row["status"]),
        f"{row['fill']} of {row['capacity']}",
        f"({format_tenths(int(row['fill_percent_tenths']))} full)",
        str(row["location"]),
    ]
    if row.get("pickup_deadline_on"):
        parts.append(f"pickup by {row['pickup_deadline_on']}")
    if row.get("days_overdue"):
        parts.append(f"{row['days_overdue']}d overdue")
    if row.get("manifest_code"):
        parts.append(f"manifest {row['manifest_code']}")
    return " | ".join(parts)


def waste_drum_text(row: dict[str, Any]) -> str:
    lines = [waste_drum_line(row)]
    lines.append(
        f"  opened {row['opened_on']}"
        + (f" first waste {row['first_added_on']}" if row["first_added_on"] else "")
        + (f" sealed {row['sealed_on']}" if row["sealed_on"] else "")
        + (
            f" inspection due {row['inspection_due_on']}"
            if row["inspection_due_on"]
            else ""
        )
    )
    for addition in row["additions"]:
        source = (
            addition["chemical_code"]
            or addition["glaze_code"]
            or addition["description"]
            or "waste"
        )
        line = (
            f"  {addition['added_on']} {source}:"
            f" {int(addition['volume_tenths']) / 10:.1f}L"
        )
        if addition["member_code"]:
            line += f" ({addition['member_code']})"
        lines.append(line)
    if row["notes"]:
        lines.append(f"  {row['notes']}")
    return "\n".join(lines)


def waste_manifest_line(row: dict[str, Any]) -> str:
    parts = [
        f"#{row['id']} {row['code']}",
        f"{row['hauler']} ({row['licence']})",
        str(row["status"]),
        f"{row['drum_count']} drums",
        f"scheduled {row['scheduled_on']}",
    ]
    if row["cost_cents"]:
        parts.append(f"cost {format_money(int(row['cost_cents']))}")
    if row["collected_on"]:
        parts.append(f"collected {row['collected_on']}")
    if row["certificate"]:
        parts.append(f"certificate {row['certificate']}")
    return " | ".join(parts)


def waste_manifest_text(row: dict[str, Any]) -> str:
    lines = [waste_manifest_line(row)]
    for drum in row["drums"]:
        line = (
            f"  {drum['code']} {drum['hazard_class']} {drum['fill']}"
            f" ({drum['status']})"
        )
        if drum["allocated_cents"] is not None:
            line += f" allocated {format_money(int(drum['allocated_cents']))}"
        lines.append(line)
    if row["notes"]:
        lines.append(f"  {row['notes']}")
    return "\n".join(lines)


def waste_allocation_line(row: dict[str, Any]) -> str:
    return (
        f"{row['member_code']} | {int(row['volume_tenths']) / 10:.1f}L"
        f" | disposal {format_money(int(row['allocated_cents']))}"
    )


def waste_summary_text(summary: dict[str, Any]) -> str:
    by_status = (
        ", ".join(f"{k} {v}" for k, v in sorted(summary["by_status"].items())) or "none"
    )
    check = summary["chemical_store_check"]
    check_text = (
        f"chemical-store check {check['result']} {check['checked_on']}"
        f" due {check['next_due_on']}"
        if check
        else "no chemical-store check recorded"
    )
    return (
        f"waste: {summary['drums']} drums ({by_status});"
        f" {summary['overdue_drums']} past pickup deadline,"
        f" {summary['inspection_due']} inspections due,"
        f" {summary['fill_alerts']} nearly full;"
        f" disposal cost {format_money(int(summary['disposal_cost_cents']))};"
        f" {check_text}"
    )


def course_line(row: dict[str, Any]) -> str:
    parts = [
        f"#{row['id']} {row['code']}",
        str(row["title"]),
        str(row["level"]),
        str(row["status"]),
        f"taught by {row['instructor_code']}",
        f"{row['enrolled']}/{row['capacity']} enrolled",
        f"{row['sessions_scheduled']}/{row['sessions_count']} sessions",
    ]
    if row["waitlisted"]:
        parts.append(f"{row['waitlisted']} waitlisted")
    if row["price_cents"]:
        parts.append(format_money(int(row["price_cents"])))
    included = [
        name
        for name, flag in (
            ("clay", row["clay_included"]),
            ("glaze", row["glaze_included"]),
        )
        if flag
    ]
    if included:
        parts.append(f"{' and '.join(included)} included")
    if row.get("first_session_on"):
        parts.append(f"starts {row['first_session_on']}")
    return " | ".join(parts)


def course_text(row: dict[str, Any]) -> str:
    lines = [course_line(row)]
    for session in row["sessions"]:
        line = (
            f"  session {session['session_no']} {session['session_date']}"
            f" {session['starts']}-{session['ends']} {session['room']}"
            f" ({session['status']})"
        )
        if session["note"]:
            line += f" — {session['note']}"
        lines.append(line)
    for enrollment in row["enrollments"]:
        line = (
            f"  {enrollment['member_code']} {enrollment['status']}"
            f" since {enrollment['enrolled_on']}"
        )
        if enrollment.get("waitlist_position"):
            line += f" (waitlist #{enrollment['waitlist_position']})"
        if enrollment["present"] or enrollment["late"] or enrollment["absent"]:
            line += (
                f" attendance {enrollment['present']} present,"
                f" {enrollment['late']} late, {enrollment['absent']} absent"
            )
        if enrollment.get("attendance_percent_tenths") is not None:
            line += (
                " (" + format_tenths(int(enrollment["attendance_percent_tenths"])) + ")"
            )
        if enrollment["refund_cents"]:
            line += f" refund {format_money(int(enrollment['refund_cents']))}"
        if enrollment["waiver_note"]:
            line += f" waiver: {enrollment['waiver_note']}"
        lines.append(line)
    if row["notes"]:
        lines.append(f"  {row['notes']}")
    return "\n".join(lines)


def course_fill_line(row: dict[str, Any]) -> str:
    return (
        f"{row['code']} {row['title']} | {row['level']} | {row['status']}"
        f" | {row['enrolled']}/{row['capacity']} enrolled"
        f" ({format_tenths(int(row['fill_percent_tenths']))} full)"
        f" | {row['seats_left']} seats left"
        f" | {row['waitlisted']} waitlisted"
    )


def instructor_session_line(row: dict[str, Any]) -> str:
    return (
        f"{row['session_date']} {row['starts']}-{row['ends']}"
        f" | {row['course_code']} {row['title']}"
        f" session {row['session_no']} | {row['room']}"
    )


def course_revenue_line(row: dict[str, Any]) -> str:
    return (
        f"{row['code']} | {row['status']} | {row['enrolled']} enrolled"
        f" | invoiced {format_money(int(row['invoiced_cents']))}"
        f" | paid {format_money(int(row['revenue_cents']))}"
        f" | refunded {format_money(int(row['refunded_cents']))}"
        f" | net {format_money(int(row['net_cents']))}"
    )


def classes_summary_text(summary: dict[str, Any]) -> str:
    by_status = (
        ", ".join(f"{k} {v}" for k, v in sorted(summary["by_status"].items())) or "none"
    )
    return (
        f"classes: {summary['courses']} courses ({by_status});"
        f" {summary['enrolled']} enrolled,"
        f" {summary['waitlisted']} waitlisted,"
        f" {summary['completed_students']} completed;"
        f" net revenue {format_money(int(summary['net_cents']))}"
        f" (refunded {format_money(int(summary['refunded_cents']))})"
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


def layaway_plan_line(row: dict[str, Any]) -> str:
    parts = [
        f"#{row['id']} {row['code']}",
        f"piece {row['piece_code']}",
        str(row["member_code"]),
        str(row["status"]),
        f"price {format_money(int(row['price_cents']))}",
        f"deposit {format_money(int(row['deposit_cents']))}",
        f"{row['term_months']} months",
        f"paid {format_money(int(row['paid_cents']))}",
        f"remaining {format_money(int(row['remaining_cents']))}",
    ]
    if row.get("next_due_on") and row["status"] == "active":
        parts.append(f"next due {row['next_due_on']}")
    if row["forfeited_cents"]:
        parts.append(f"forfeited {format_money(int(row['forfeited_cents']))}")
    if row["refund_cents"]:
        parts.append(f"refund {format_money(int(row['refund_cents']))}")
    return " | ".join(parts)


def layaway_plan_text(row: dict[str, Any]) -> str:
    lines = [layaway_plan_line(row)]
    lines.append(
        f"  started {row['started_on']}, grace {row['grace_days']}d,"
        f" late fee {format_tenths(int(row['late_fee_tenths']))}"
        f" capped {format_money(int(row['late_fee_cap_cents']))},"
        f" default after {row['default_after_days']}d overdue"
    )
    for installment in row["installments"]:
        line = (
            f"  {installment['seq']}. due {installment['due_on']}"
            f" {format_money(int(installment['amount_cents']))}"
            f" ({installment['status']}"
        )
        if installment["paid_cents"]:
            line += f", paid {format_money(int(installment['paid_cents']))}"
        if installment["late_fee_cents"]:
            line += f", late fee" f" {format_money(int(installment['late_fee_cents']))}"
        line += ")"
        lines.append(line)
    if row["notes"]:
        lines.append(f"  {row['notes']}")
    return "\n".join(lines)


def layaway_due_line(row: dict[str, Any]) -> str:
    return (
        f"{row['plan_code']} | {row['member_code']} | piece"
        f" {row['piece_code']} | installment {row['seq']}"
        f" due {row['due_on']} ({row['days_until_due']}d)"
        f" | {format_money(int(row['remaining_cents']))}"
    )


def layaway_overdue_line(row: dict[str, Any]) -> str:
    state = (
        "IN DEFAULT" if row["in_default"] else f"{row['days_to_default']}d to default"
    )
    return (
        f"{row['plan_code']} | {row['member_code']} | piece"
        f" {row['piece_code']} | installment {row['seq']}"
        f" due {row['due_on']} | {row['days_overdue']}d overdue"
        f" | {format_money(int(row['remaining_cents']))} | {state}"
    )


def layaway_summary_text(summary: dict[str, Any]) -> str:
    by_status = (
        ", ".join(f"{k} {v}" for k, v in sorted(summary["by_status"].items())) or "none"
    )
    return (
        f"layaway: {summary['plans']} plans ({by_status});"
        f" reserved {format_money(int(summary['reserved_value_cents']))},"
        f" outstanding {format_money(int(summary['outstanding_cents']))},"
        f" collected {format_money(int(summary['collected_cents']))};"
        f" {summary['overdue']} overdue, {summary['in_default']} in default"
    )


def residency_line(row: dict[str, Any]) -> str:
    parts = [
        f"#{row['id']} {row['code']}",
        str(row["member_code"]),
        str(row["status"]),
        f"{format_money(int(row['monthly_fee_cents']))}/month",
        f"deposit {format_money(int(row['deposit_cents']))}",
        f"{row['started_on']}..{row['ends_on']}",
    ]
    if row["damage_cents"]:
        parts.append(f"damage {format_money(int(row['damage_cents']))}")
    if row["deposit_refund_cents"]:
        parts.append(f"deposit refund {format_money(int(row['deposit_refund_cents']))}")
    return " | ".join(parts)


def residency_text(row: dict[str, Any]) -> str:
    lines = [residency_line(row)]
    lines.append(
        f"  includes {row['shelf_units']} shelf units,"
        f" {row['wheel_minutes']} wheel minutes,"
        f" {format_money(int(row['firing_credit_cents']))} firing credit;"
        f" overage shelf {format_money(int(row['shelf_overage_cents']))}/unit,"
        f" wheel {format_money(int(row['wheel_overage_cents']))}/hour"
    )
    for period in row["periods"]:
        line = (
            f"  period {period['seq']}. {period['period_start']}.."
            f"{period['period_end']} fee"
            f" {format_money(int(period['fee_cents']))} ({period['status']},"
            f" shelf {period['shelf_units_used']},"
            f" wheel {period['wheel_minutes_used']}m,"
            f" firing {format_money(int(period['firing_cents_used']))}"
        )
        if period["overage_cents"]:
            line += f", overage {format_money(int(period['overage_cents']))}"
        lines.append(line + ")")
    for damage in row["damage"]:
        lines.append(
            f"  damage {damage['recorded_on']}"
            f" {format_money(int(damage['amount_cents']))}: {damage['note']}"
        )
    if row.get("refund_total_cents"):
        lines.append(
            f"  refund total {format_money(int(row['refund_total_cents']))}"
            f" (deposit {format_money(int(row['deposit_refund_cents']))},"
            f" unused fee {format_money(int(row['fee_refund_cents']))})"
        )
    if row["notes"]:
        lines.append(f"  {row['notes']}")
    return "\n".join(lines)


def residency_renewal_line(row: dict[str, Any]) -> str:
    state = "OVERDUE" if row["overdue"] else f"{row['days_left']}d left"
    return (
        f"{row['residency_code']} | {row['member_code']} | {row['status']}"
        f" | ends {row['ends_on']} ({state})"
        f" | {format_money(int(row['monthly_fee_cents']))}/month"
    )


def residency_occupancy_text(report: dict[str, Any]) -> str:
    return (
        f"residency occupancy: {report['residents']}/{report['capacity']}"
        f" spots ({report['active']} active, {report['paused']} paused,"
        f" {report['spots_free']} free);"
        f" {report['shelf_units_committed']} shelf units committed,"
        f" {format_money(int(report['monthly_fees_cents']))}/month in fees,"
        f" {format_money(int(report['deposits_held_cents']))} deposits held"
    )


def residency_summary_text(summary: dict[str, Any]) -> str:
    by_status = (
        ", ".join(f"{k} {v}" for k, v in sorted(summary["by_status"].items())) or "none"
    )
    return (
        f"residencies: {summary['residencies']} ({by_status});"
        f" fees {format_money(int(summary['fees_cents']))},"
        f" overage {format_money(int(summary['overage_cents']))},"
        f" damage {format_money(int(summary['damage_cents']))},"
        f" deposits refunded"
        f" {format_money(int(summary['deposits_refunded_cents']))};"
        f" {summary['renewal_due']} ending within 30 days"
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


def credit_pack_line(row: dict[str, Any]) -> str:
    parts = [
        f"#{row['id']} {row['code']}",
        str(row["member_code"]),
        str(row["status"]),
        f"face {format_money(int(row['face_cents']))}",
        f"paid {format_money(int(row['price_cents']))}",
        f"balance {format_money(int(row['balance_cents']))}",
        f"expires {row['expires_on']}",
    ]
    if row.get("expired_cents"):
        parts.append(f"lapsed {format_money(int(row['expired_cents']))}")
    return " | ".join(parts)


def credit_pack_text(row: dict[str, Any]) -> str:
    lines = [credit_pack_line(row)]
    lines.append(
        f"  bought {row['purchased_on']}, invoice #{row['invoice_id']}"
        f" ({row['invoice_status']}),"
        f" discount {format_money(int(row['discount_cents']))}"
    )
    for entry in row["ledger"]:
        line = (
            f"  {entry['recorded_on']} {entry['kind']}"
            f" {format_money(int(entry['amount_cents']))}"
        )
        if entry["invoice_id"]:
            line += f" invoice #{entry['invoice_id']}"
        if entry["note"]:
            line += f": {entry['note']}"
        lines.append(line)
    if row["notes"]:
        lines.append(f"  {row['notes']}")
    return "\n".join(lines)


def credit_balance_text(report: dict[str, Any]) -> str:
    lines = [
        f"{report['member_code']} firing credit:"
        f" {format_money(int(report['balance_cents']))} spendable"
    ]
    if report["locked_cents"]:
        lines.append(
            f"  {format_money(int(report['locked_cents']))} locked"
            " (unpaid or expired packs)"
        )
    for pack in report["packs"]:
        lines.append(
            f"  {pack['code']} {pack['status']}"
            f" {format_money(int(pack['balance_cents']))}"
            f" expires {pack['expires_on']}"
            f" (invoice {pack['invoice_status']})"
        )
    return "\n".join(lines)


def credit_redeem_text(result: dict[str, Any]) -> str:
    drawn = ", ".join(
        f"{a['pack_code']} {format_money(int(a['amount_cents']))}"
        for a in result["allocations"]
    )
    where = f"load {result['load_code']} fees, " if result.get("load_code") else ""
    return (
        f"{result['member_code']} redeemed"
        f" {format_money(int(result['redeemed_cents']))} firing credit"
        f" against {where}invoice #{result['invoice_id']} ({drawn});"
        f" invoice balance"
        f" {format_money(int(result['invoice']['balance_cents']))},"
        f" credit left"
        f" {format_money(int(result['balance']['balance_cents']))}"
    )


def credit_refund_text(result: dict[str, Any]) -> str:
    return (
        f"{result['member_code']} refunded"
        f" {format_money(int(result['refund_cents']))} of"
        f" {format_money(int(result['balance_cents']))} unused firing"
        f" credit ({format_money(int(result['haircut_cents']))} haircut)"
        f" from packs {', '.join(result['packs_refunded'])}"
    )


def credit_low_line(row: dict[str, Any]) -> str:
    return (
        f"{row['member_code']} | balance"
        f" {format_money(int(row['balance_cents']))}"
        f" (under {format_money(int(row['threshold_cents']))})"
    )


def credit_expiring_line(row: dict[str, Any]) -> str:
    state = "EXPIRED" if row["overdue"] else f"{row['days_left']}d left"
    return (
        f"{row['pack_code']} | {row['member_code']}"
        f" | {format_money(int(row['balance_cents']))}"
        f" | expires {row['expires_on']} ({state})"
    )


def credit_summary_text(summary: dict[str, Any]) -> str:
    by_status = (
        ", ".join(f"{k} {v}" for k, v in sorted(summary["by_status"].items())) or "none"
    )
    return (
        f"firing credits: {summary['packs']} packs ({by_status}),"
        f" face sold {format_money(int(summary['face_sold_cents']))}"
        f" at {format_money(int(summary['discount_cents']))} discount,"
        f" liability {format_money(int(summary['liability_cents']))},"
        f" redeemed {format_money(int(summary['redeemed_cents']))},"
        f" expired {format_money(int(summary['expired_cents']))};"
        f" {summary['expiring_soon']} expiring soon,"
        f" {summary['low_balance_members']} members low"
    )


def cert_line(row: dict[str, Any]) -> str:
    return " | ".join(
        [
            f"#{row['id']} {row['code']}",
            str(row["member_code"]),
            f"{row['fuel']} {row['level']} to cone {row['max_cone']}",
            str(row["status"]),
            f"expires {row['expires_on']}",
        ]
    )


def cert_text(row: dict[str, Any]) -> str:
    lines = [cert_line(row)]
    lines.append(
        f"  assessed by {row['assessor']}, issued {row['issued_on']},"
        f" practice {int(row['practice_hours_tenths']) / 10:.1f}h"
        f" in window"
    )
    if row["invoice_id"]:
        lines.append(
            f"  assessment invoice #{row['invoice_id']}" f" ({row['invoice_status']})"
        )
    for entry in row["practice"]:
        line = (
            f"  practice {entry['recorded_on']}"
            f" {int(entry['hours_tenths']) / 10:.1f}h"
        )
        if entry["supervisor_code"]:
            line += f" supervised by {entry['supervisor_code']}"
        if entry["note"]:
            line += f": {entry['note']}"
        lines.append(line)
    for event in row["events"]:
        lines.append(f"  {event['recorded_on']} {event['kind']}: {event['note']}")
    if row["notes"]:
        lines.append(f"  {row['notes']}")
    return "\n".join(lines)


def cert_check_text(report: dict[str, Any]) -> str:
    if report["allowed"]:
        return (
            f"{report['member_code']} may start a {report['fuel']}"
            f" firing to cone {report['target_cone']}"
            f" ({report['cert_code']}, {report['level']})"
        )
    return (
        f"{report['member_code']} may NOT start a {report['fuel']}"
        f" firing to cone {report['target_cone']}:"
        f" {'; '.join(report['reasons'])}"
    )


def cert_expiring_line(row: dict[str, Any]) -> str:
    days = int(row["days_left"])
    state = f"{days}d left" if days >= 0 else f"{-days}d overdue"
    return f"{cert_line(row)} | {state}"


def cert_coverage_text(report: dict[str, Any]) -> str:
    lines = [f"operator coverage on {report['on']}:"]
    for row in report["fuels"]:
        kilns = ", ".join(row["kilns"]) or "no active kilns"
        operators = ", ".join(row["operators"]) or "NONE"
        instructors = ", ".join(row["instructors"]) or "none"
        lines.append(
            f"  {row['fuel']}: kilns {kilns}; operators {operators};"
            f" instructors {instructors}"
        )
    if report["uncovered"]:
        lines.append("  uncovered fuels: " + ", ".join(report["uncovered"]))
    return "\n".join(lines)


def cert_summary_text(summary: dict[str, Any]) -> str:
    by_status = (
        ", ".join(f"{k} {v}" for k, v in sorted(summary["by_status"].items())) or "none"
    )
    by_level = (
        ", ".join(f"{k} {v}" for k, v in sorted(summary["active_by_level"].items()))
        or "none"
    )
    uncovered = ", ".join(summary["uncovered_fuels"]) or "none"
    return (
        f"operator certificates: {summary['certificates']}"
        f" ({by_status}); active by level {by_level};"
        f" {summary['expiring_30d']} expiring within 30d;"
        f" uncovered fuels {uncovered}"
    )


def claim_line(row: dict[str, Any]) -> str:
    parts = [
        f"#{row['id']} {row['code']}",
        f"piece {row['piece_code']}",
        str(row["member_code"]),
        str(row["cause"]),
        str(row["status"]),
        f"declared {format_money(int(row['declared_cents']))}",
    ]
    if row["payout_cents"] is not None:
        parts.append(f"payout {format_money(int(row['payout_cents']))}")
    parts.append(f"filed {row['filed_on']}")
    return " | ".join(parts)


def claim_text(row: dict[str, Any]) -> str:
    lines = [claim_line(row)]
    lines.append(f"  {row['description']}")
    if row["firing_code"]:
        lines.append(f"  firing {row['firing_code']}")
    if row["assessed_cents"] is not None:
        lines.append(
            f"  assessed {format_money(int(row['assessed_cents']))},"
            f" deductible {int(row['deductible_tenths']) / 10:.1f}%,"
            f" payout {format_money(int(row['payout_cents']))}"
        )
    if row["decision_note"]:
        lines.append(f"  decision: {row['decision_note']}")
    if row["settlement"]:
        line = f"  settled {row['settled_on']} by {row['settlement']}"
        if row["credit_card_code"]:
            line += f" as card {row['credit_card_code']}"
        lines.append(line)
    for event in row["events"]:
        lines.append(f"  {event['recorded_on']} {event['kind']}: {event['note']}")
    return "\n".join(lines)


def claim_ageing_line(row: dict[str, Any]) -> str:
    return f"{claim_line(row)} | {row['age_days']}d undecided"


def claim_summary_text(summary: dict[str, Any]) -> str:
    by_status = (
        ", ".join(f"{k} {v}" for k, v in sorted(summary["by_status"].items())) or "none"
    )
    by_cause = (
        ", ".join(
            f"{k} {format_money(int(v))}"
            for k, v in sorted(summary["payout_by_cause"].items())
        )
        or "none"
    )
    return (
        f"damage claims: {summary['claims']} ({by_status}),"
        f" open exposure"
        f" {format_money(int(summary['open_exposure_cents']))},"
        f" approved unsettled"
        f" {format_money(int(summary['approved_unsettled_cents']))},"
        f" settled {format_money(int(summary['settled_cents']))}"
        f" ({by_cause}); {summary['ageing']} ageing"
    )


def fob_line(row: dict[str, Any]) -> str:
    parts = [
        f"#{row['id']} {row['code']}",
        str(row["member_code"]),
        str(row["status"]),
        "zones " + ",".join(row["zones"]),
    ]
    if row["inside"]:
        parts.append("inside " + ",".join(row["inside"]))
    return " | ".join(parts)


def fob_text(row: dict[str, Any]) -> str:
    lines = [fob_line(row)]
    lines.append(f"  issued {row['issued_on']}")
    if int(row["deposit_cents"]):
        line = f"  deposit {format_money(int(row['deposit_cents']))}"
        if row["deposit_invoice_id"]:
            line += (
                f" invoice #{row['deposit_invoice_id']}"
                f" ({row['deposit_invoice_status']})"
            )
        if row["deposit_refunded"] is not None:
            line += " refunded" if row["deposit_refunded"] else " forfeited"
        lines.append(line)
    if row["status_reason"]:
        lines.append(f"  {row['status']}: {row['status_reason']}")
    if row["notes"]:
        lines.append(f"  {row['notes']}")
    return "\n".join(lines)


def tap_text(result: dict[str, Any]) -> str:
    verdict = "allowed" if result["allowed"] else "DENIED"
    line = (
        f"{result['fob_code']} ({result['member_code']})"
        f" {result['direction']} {result['zone']}"
        f" {result['on']} {result['at']}: {verdict}"
    )
    if result["reason"]:
        line += f" ({result['reason']})"
    if result["inside"]:
        line += f"; inside {','.join(result['inside'])}"
    return line


def occupancy_line(row: dict[str, Any]) -> str:
    return (
        f"{row['member_code']} in {row['zone']}"
        f" since {row['since_on']} {row['since_at']}"
        f" (fob {row['fob_code']})"
    )


def denied_line(row: dict[str, Any]) -> str:
    return (
        f"{row['recorded_on']} {row['at']} {row['fob_code']}"
        f" {row['direction']} {row['zone']}: {row['reason']}"
    )


def access_summary_text(summary: dict[str, Any]) -> str:
    by_status = (
        ", ".join(f"{k} {v}" for k, v in sorted(summary["by_status"].items())) or "none"
    )
    return (
        f"access fobs: {summary['fobs']} ({by_status}),"
        f" deposits held"
        f" {format_money(int(summary['deposits_held_cents']))},"
        f" {summary['inside_now']} inside now,"
        f" {summary['denied_taps']} denied taps logged"
    )


def return_line(row: dict[str, Any]) -> str:
    parts = [
        f"#{row['id']} {row['code']}",
        f"{row['kind']}/{row['reason']}",
        f"piece {row['piece_code']}",
        str(row["status"]),
        f"paid {format_money(int(row['paid_cents']))}",
    ]
    if row["condition"]:
        parts.append(str(row["condition"]))
    if row["status"] == "settled":
        if int(row["refund_cents"]):
            parts.append(f"refunded {format_money(int(row['refund_cents']))}")
        if int(row["difference_cents"]):
            parts.append(f"difference {format_money(int(row['difference_cents']))}")
        if row["warranty_outcome"]:
            parts.append(f"outcome {row['warranty_outcome']}")
    return " | ".join(parts)


def return_text(row: dict[str, Any]) -> str:
    lines = [return_line(row)]
    lines.append(
        f"  sale #{row['sale_id']} sold {row['sold_on']} to {row['buyer']}"
        f" (maker {row['maker_code']}), opened {row['opened_on']}"
    )
    if int(row["restocking_tenths"]):
        lines.append(
            f"  restocking {format_tenths(int(row['restocking_tenths']))}"
            f" ({format_money(int(row['fee_cents']))} kept)"
        )
    if row["status"] == "open":
        lines.append(
            "  expected refund" f" {format_money(int(row['expected_refund_cents']))}"
        )
    if row["exchange_piece_code"]:
        lines.append(f"  exchanged for {row['exchange_piece_code']}")
    if int(row["credit_cents"]):
        lines.append(f"  credit {format_money(int(row['credit_cents']))}")
    if row["invoice_id"]:
        lines.append(f"  difference invoice #{row['invoice_id']}")
    if row["gift_card_code"]:
        lines.append(f"  gift card {row['gift_card_code']}")
    if int(row["repair_cost_cents"]):
        lines.append(f"  repair cost {format_money(int(row['repair_cost_cents']))}")
    if row["decision_reason"]:
        lines.append(f"  {row['status']}: {row['decision_reason']}")
    if row["notes"]:
        lines.append(f"  {row['notes']}")
    return "\n".join(lines)


def return_liability_line(row: dict[str, Any]) -> str:
    flag = " AGEING" if row["ageing"] else ""
    return (
        f"{row['code']} {row['kind']}/{row['reason']} piece"
        f" {row['piece_code']}: expected"
        f" {format_money(int(row['expected_refund_cents']))},"
        f" open {row['days_open']}d{flag}"
    )


def return_reason_line(row: dict[str, Any]) -> str:
    return (
        f"{row['reason']}: {row['returns']} returns, refunded"
        f" {format_money(int(row['refund_cents']))}, fees"
        f" {format_money(int(row['fee_cents']))}, credit"
        f" {format_money(int(row['credit_cents']))}"
    )


def warranty_outcome_line(row: dict[str, Any]) -> str:
    return (
        f"{row['reason']} -> {row['outcome']}: {row['claims']} claims,"
        f" refunded {format_money(int(row['refund_cents']))}, repairs"
        f" {format_money(int(row['repair_cost_cents']))}"
    )


def returns_summary_text(summary: dict[str, Any]) -> str:
    by_status = (
        ", ".join(f"{k} {v}" for k, v in sorted(summary["by_status"].items())) or "none"
    )
    return (
        f"returns: {summary['returns']} ({by_status}), refunded"
        f" {format_money(int(summary['refunded_cents']))}, restocking"
        f" {format_money(int(summary['restocking_fees_cents']))},"
        f" open liability"
        f" {format_money(int(summary['open_liability_cents']))}"
        f" across {summary['open_returns']} open"
        f" ({summary['ageing_open']} ageing)"
    )


def mentorship_line(row: dict[str, Any]) -> str:
    return (
        f"#{row['id']} {row['code']} | {row['mentor_code']} ->"
        f" {row['apprentice_code']} | {row['status']} | core"
        f" {row['core_signed']}/{row['core_total']}"
        f" ({format_tenths(int(row['progress_tenths']))}) |"
        f" {int(row['hours_minutes']) // 60}h"
        f"{int(row['hours_minutes']) % 60:02d}m mentor time"
    )


def mentorship_text(row: dict[str, Any]) -> str:
    lines = [mentorship_line(row)]
    lines.append(
        f"  {row['started_on']} to {row['planned_end_on']}"
        f" ({row['planned_months']} months at"
        f" {format_money(int(row['monthly_fee_cents']))}/month,"
        f" stipend {format_tenths(int(row['stipend_tenths']))})"
    )
    signed = [m["name"] for m in row["milestones"] if m["signed_on"]]
    unsigned_core = [
        m["name"] for m in row["milestones"] if m["core"] and not m["signed_on"]
    ]
    lines.append("  signed: " + (", ".join(signed) or "none"))
    if unsigned_core:
        lines.append("  core outstanding: " + ", ".join(unsigned_core))
    lines.append(
        f"  fees billed {format_money(int(row['fees_billed_cents']))},"
        f" stipend owed {format_money(int(row['stipend_owed_cents']))}"
    )
    if row["last_review_on"]:
        lines.append(f"  last review {row['last_review_on']}")
    if int(row["refund_cents"]):
        lines.append(f"  exit refund {format_money(int(row['refund_cents']))}")
    if row["end_note"]:
        lines.append(f"  {row['status']}: {row['end_note']}")
    return "\n".join(lines)


def overdue_review_line(row: dict[str, Any]) -> str:
    last = row["last_review_on"] or "never"
    return (
        f"{row['code']} {row['mentor_code']} -> {row['apprentice_code']}:"
        f" last review {last}, {row['days_since_review']}d ago"
        f" (due {row['next_review_due_on']})"
    )


def mentor_load_line(row: dict[str, Any]) -> str:
    return (
        f"{row['mentor_code']}: {row['active_apprentices']} active,"
        f" {row['completed']} completed, {row['exited']} exited,"
        f" {int(row['hours_minutes']) // 60}h logged, stipend owed"
        f" {format_money(int(row['stipend_owed_cents']))}"
    )


def mentorship_progress_line(row: dict[str, Any]) -> str:
    ready = " READY" if row["ready_to_complete"] else ""
    return (
        f"{row['code']} {row['mentor_code']} -> {row['apprentice_code']}:"
        f" core {row['core_signed']}/{row['core_total']}"
        f" ({format_tenths(int(row['progress_tenths']))}),"
        f" electives {row['elective_signed']},"
        f" {int(row['hours_minutes']) // 60}h of"
        f" {int(row['min_hours_minutes']) // 60}h, ends"
        f" {row['planned_end_on']}{ready}"
    )


def mentorship_summary_text(summary: dict[str, Any]) -> str:
    by_status = (
        ", ".join(f"{k} {v}" for k, v in sorted(summary["by_status"].items())) or "none"
    )
    return (
        f"mentorships: {summary['mentorships']} ({by_status}), fees"
        f" billed {format_money(int(summary['fees_billed_cents']))},"
        f" stipend owed"
        f" {format_money(int(summary['stipend_owed_cents']))},"
        f" {summary['overdue_reviews']} overdue reviews"
    )


def party_line(row: dict[str, Any]) -> str:
    return (
        f"#{row['id']} {row['code']} | {row['kind']} {row['format']} |"
        f" {row['status']} | {row['event_on']} {row['starts_at']}-"
        f"{row['ends_at']} | host {row['host_code']} |"
        f" {row['guests_expected']} guests |"
        f" {format_money(int(row['total_cents']))}"
    )


def party_text(row: dict[str, Any]) -> str:
    lines = [party_line(row)]
    lines.append(
        f"  capacity {row['capacity']}, staff"
        f" {row['staff_assigned']}/{row['required_staff']}"
        + (
            " ("
            + ", ".join(f"{s['member_code']} {s['role']}" for s in row["staff"])
            + ")"
            if row["staff"]
            else ""
        )
    )
    lines.append(
        f"  {format_money(int(row['price_per_guest_cents']))}/guest,"
        f" minimum {row['min_guests']}, add-ons"
        f" {format_money(int(row['addons_cents']))}, deposit"
        f" {format_money(int(row['deposit_cents']))}"
        f" ({format_tenths(int(row['deposit_tenths']))}), balance"
        f" {format_money(int(row['balance_cents']))}"
    )
    for addon in row["addons"]:
        lines.append(
            f"  + {addon['kind']} x{addon['qty']} at"
            f" {format_money(int(addon['unit_cents']))}"
        )
    if row["status"] == "completed":
        lines.append(
            f"  {row['guests_actual']} guests came,"
            f" {row['pieces_made']} pieces made"
            f" ({row['pieces_broken']} broken), final"
            f" {format_money(int(row['final_total_cents']))},"
            f" pickup by {row['pickup_by']}"
            + (f", collected {row['picked_up_on']}" if row["picked_up_on"] else "")
        )
    if int(row["refund_cents"]):
        lines.append(f"  refund due {format_money(int(row['refund_cents']))}")
    if row["cancel_reason"]:
        lines.append(f"  cancelled: {row['cancel_reason']}")
    return "\n".join(lines)


def upcoming_party_line(row: dict[str, Any]) -> str:
    short = f" STAFF SHORT {row['staff_shortfall']}" if row["staff_shortfall"] else ""
    return (
        f"{row['code']} {row['kind']} on {row['event_on']}"
        f" ({row['days_until']}d), {row['guests_expected']} guests,"
        f" staff {row['staff_assigned']}/{row['required_staff']}{short}"
    )


def unclaimed_party_line(row: dict[str, Any]) -> str:
    return (
        f"{row['code']} host {row['host_code']}:"
        f" {row['pieces_waiting']} pieces waiting,"
        f" pickup was due {row['pickup_by']}"
        f" ({row['days_overdue']}d overdue)"
    )


def party_revenue_line(row: dict[str, Any]) -> str:
    return (
        f"{row['kind']}: {row['parties']} parties,"
        f" {row['guests']} guests,"
        f" {format_money(int(row['revenue_cents']))},"
        f" {row['pieces_made']} pieces ({row['pieces_broken']} broken)"
    )


def party_summary_text(summary: dict[str, Any]) -> str:
    by_status = (
        ", ".join(f"{k} {v}" for k, v in sorted(summary["by_status"].items())) or "none"
    )
    return (
        f"parties: {summary['parties']} ({by_status}),"
        f" {summary['upcoming_30d']} upcoming in 30d,"
        f" {summary['unclaimed']} unclaimed, revenue"
        f" {format_money(int(summary['completed_revenue_cents']))},"
        f" deposits held"
        f" {format_money(int(summary['deposits_held_cents']))},"
        f" refunds due {format_money(int(summary['refunds_due_cents']))},"
        f" {summary['guests_hosted']} guests hosted"
    )


def provenance_line(row: dict[str, Any]) -> str:
    cert = row["cert_number"] or "no certificate"
    edition = (
        f" edition {row['edition_number']}/{row['edition_size']}"
        if row["edition_size"]
        else ""
    )
    loan = f" on loan to {row['loan_to']}" if row["on_loan"] else ""
    return (
        f"#{row['id']} {row['code']} | {row['title']} | piece"
        f" {row['piece_code']} by {row['maker_code']} | {row['status']}"
        f" | {cert}{edition} | owner {row['owner_name']} |"
        f" {row['condition']}{loan}"
    )


def provenance_text(row: dict[str, Any]) -> str:
    lines = [provenance_line(row)]
    lines.append(
        f"  {row['form_snapshot']}, {row['clay_snapshot']}"
        + (f", {row['glaze_snapshot']} glaze" if row["glaze_snapshot"] else "")
        + f", {row['height_mm']}x{row['diameter_mm']}mm,"
        f" {row['weight_grams']}g, mark {row['makers_mark'] or 'none'},"
        f" {row['photos']} photos"
    )
    if row["technique"]:
        lines.append(f"  technique: {row['technique']}")
    for event in row["events"]:
        price = (
            f" {format_money(int(event['price_cents']))}"
            if event["price_cents"]
            else ""
        )
        chain = ""
        if event["from_owner"] or event["to_owner"]:
            chain = f" {event['from_owner']} -> {event['to_owner']}"
        lines.append(
            f"  {event['on_date']} {event['kind']}{chain}{price}"
            + (f" ({event['detail']})" if event["detail"] else "")
        )
    if row["latest_appraisal_cents"] is not None:
        lines.append(
            "  insured value"
            f" {format_money(int(row['insured_value_cents']))}"
            f" ({len(row['appraisals'])} appraisals)"
        )
    if row["revoke_reason"]:
        lines.append(f"  REVOKED {row['revoked_on']}: {row['revoke_reason']}")
    return "\n".join(lines)


def verify_text(verdict: dict[str, Any]) -> str:
    if verdict["verdict"] == "unknown":
        return f"{verdict['cert_number']}: unknown certificate"
    return (
        f"{verdict['cert_number']}: {verdict['verdict']} |"
        f" {verdict['title']} (piece {verdict['piece_code']}) by"
        f" {verdict['maker_code']}, owner {verdict['owner_name']},"
        f" {verdict['condition']}"
    )


def overdue_loan_line(row: dict[str, Any]) -> str:
    return (
        f"{row['code']} {row['title']} (piece {row['piece_code']}):"
        f" on loan to {row['loan_to']}, due {row['loan_due_on']}"
        f" ({row['days_overdue']}d overdue)"
    )


def maker_provenance_line(row: dict[str, Any]) -> str:
    return (
        f"{row['maker_code']}: {row['records']} records,"
        f" {row['issued']} issued, {row['revoked']} revoked,"
        f" {row['on_loan']} on loan, insured"
        f" {format_money(int(row['insured_value_cents']))}"
    )


def provenance_summary_text(summary: dict[str, Any]) -> str:
    by_status = (
        ", ".join(f"{k} {v}" for k, v in sorted(summary["by_status"].items())) or "none"
    )
    return (
        f"provenance: {summary['records']} records ({by_status}),"
        f" {summary['on_loan']} on loan"
        f" ({summary['overdue_loans']} overdue),"
        f" {summary['transfers']} transfers,"
        f" {summary['reissues']} reissues, insured value"
        f" {format_money(int(summary['insured_value_cents']))}"
    )


def volunteer_line(row: dict[str, Any]) -> str:
    return (
        f"#{row['id']} {row['code']} | member {row['member_code']} |"
        f" {row['status']} | skills {', '.join(row['skills'])} |"
        f" {int(row['hours_minutes']) // 60}h"
        f"{int(row['hours_minutes']) % 60:02d}m worked | credit"
        f" {format_money(int(row['credit_balance_cents']))} |"
        f" {row['strikes']} strikes"
    )


def volunteer_text(row: dict[str, Any]) -> str:
    lines = [volunteer_line(row)]
    lines.append(
        f"  enrolled {row['enrolled_on']},"
        f" {row['shifts_completed']} shifts completed,"
        f" {row['no_shows']} no-shows"
    )
    for entry in row["ledger"]:
        lines.append(
            f"  {entry['on_date']} {entry['kind']}"
            f" {format_money(int(entry['amount_cents']))}"
            + (f" (expires {entry['expires_on']})" if entry["expires_on"] else "")
            + (f" card {entry['gift_card_code']}" if entry["gift_card_code"] else "")
        )
    if row.get("gift_card_code"):
        lines.append(f"  issued gift card {row['gift_card_code']}")
    return "\n".join(lines)


def shift_line(row: dict[str, Any]) -> str:
    return (
        f"#{row['id']} {row['code']} | {row['role']} | {row['status']} |"
        f" {row['shift_on']} {row['starts_at']}-{row['ends_at']} |"
        f" {row['filled']}/{row['slots']} filled |"
        f" {format_money(int(row['rate_cents_per_hour']))}/h credit"
    )


def shift_text(row: dict[str, Any]) -> str:
    lines = [shift_line(row)]
    for signup in row["signups"]:
        lines.append(
            f"  {signup['volunteer_code']}: {signup['status']}"
            + (
                f" {signup['actual_minutes']}m,"
                f" {format_money(int(signup['credit_cents']))} credit"
                if signup["status"] == "completed"
                else ""
            )
        )
    if row["cancel_reason"]:
        lines.append(f"  cancelled: {row['cancel_reason']}")
    return "\n".join(lines)


def unfilled_shift_line(row: dict[str, Any]) -> str:
    return (
        f"{row['code']} {row['role']} on {row['shift_on']}"
        f" ({row['days_until']}d): {row['open_slots']} of"
        f" {row['slots']} slots open"
    )


def volunteer_hours_line(row: dict[str, Any]) -> str:
    return (
        f"{row['role']}: {row['shifts']} shifts,"
        f" {int(row['minutes']) // 60}h{int(row['minutes']) % 60:02d}m,"
        f" {format_money(int(row['credit_cents']))} credit earned"
    )


def expire_credit_text(result: dict[str, Any]) -> str:
    return (
        f"expired {format_money(int(result['expired_cents']))} of"
        f" volunteer credit across {result['volunteers']} volunteers"
        f" on {result['on']}"
    )


def volunteer_summary_text(summary: dict[str, Any]) -> str:
    by_status = (
        ", ".join(f"{k} {v}" for k, v in sorted(summary["by_status"].items())) or "none"
    )
    return (
        f"volunteers: {summary['volunteers']} ({by_status}),"
        f" {summary['open_shifts']} open shifts"
        f" ({summary['unfilled_14d']} unfilled in 14d),"
        f" {int(summary['hours_minutes']) // 60}h worked, credit"
        f" liability"
        f" {format_money(int(summary['credit_liability_cents']))},"
        f" {summary['strikes']} strikes"
    )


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


def abandoned_case_line(row: dict[str, Any]) -> str:
    return (
        f"{row['code']} | piece {row['piece_code']} ({row['piece_status']})"
        f" | owner {row['member_code']} | {row['status']}"
        f" | opened {row['opened_on']} deadline {row['deadline_on']}"
        f" | notices {row['notices_sent']}/3"
    )


def abandoned_case_text(row: dict[str, Any]) -> str:
    lines = [abandoned_case_line(row)]
    if row["last_activity_on"]:
        lines.append(f"  last activity {row['last_activity_on']}")
    if row["status"] in ("open", "claim_pending"):
        lines.append(
            "  storage if claimed today:"
            f" {format_money(int(row['storage_fee_today_cents']))}"
        )
    if row.get("invoice_id"):
        lines.append(
            f"  storage invoice #{row['invoice_id']} ({row['invoice_state']})"
            f" {format_money(int(row['storage_fee_cents']))}"
        )
    if row["status"] == "disposed":
        lines.append(
            f"  disposed by {row['disposal_method']} on {row['closed_on']}"
            + (
                f", proceeds owed {format_money(int(row['proceeds_cents']))}"
                if row["proceeds_cents"]
                else ""
            )
        )
    for event in row["events"]:
        lines.append(
            f"  {event['on_date']} {event['kind']}"
            + (f": {event['detail']}" if event["detail"] else "")
        )
    return "\n".join(lines)


def abandoned_candidate_line(row: dict[str, Any]) -> str:
    return (
        f"{row['piece_code']} ({row['piece_status']})"
        f" | owner {row['member_code']}"
        f" | last activity {row['last_activity_on']}"
        f" | idle {row['idle_days']}d"
    )


def abandoned_summary_text(summary: dict[str, Any]) -> str:
    by_status = (
        ", ".join(f"{k} {v}" for k, v in sorted(summary["by_status"].items())) or "none"
    )
    return (
        f"abandoned ware: {summary['cases']} cases ({by_status}),"
        f" due a notice: {', '.join(summary['due_notice']) or 'none'},"
        f" ready to dispose:"
        f" {', '.join(summary['ready_to_dispose']) or 'none'},"
        f" storage fees {format_money(int(summary['storage_fees_cents']))},"
        f" proceeds owed {format_money(int(summary['proceeds_owed_cents']))},"
        f" idle candidates {summary['candidates']}"
    )


def auction_line(row: dict[str, Any]) -> str:
    leader = f" leader {row['leader_code']}" if row["leader_code"] else ""
    return (
        f"{row['code']} | piece {row['piece_code']} by {row['seller_code']}"
        f" | {row['status']} | price"
        f" {format_money(int(row['current_price_cents']))}"
        f" ({row['bid_count']} bids{leader})"
        f" | reserve {'met' if row['reserve_met'] else 'not met'}"
        f" | ends {row['ends_on']}"
    )


def auction_text(row: dict[str, Any]) -> str:
    lines = [auction_line(row)]
    lines.append(
        f"  start {format_money(int(row['start_cents']))}"
        + (
            f", reserve {format_money(int(row['reserve_cents']))}"
            if row["reserve_cents"]
            else ", no reserve"
        )
        + (
            f", buy-now {format_money(int(row['buy_now_cents']))}"
            if row["buy_now_cents"]
            else ""
        )
        + f", commission {format_tenths(int(row['commission_tenths']))}"
    )
    if row["extensions"]:
        lines.append(f"  extended {row['extensions']}x by closing-day bids")
    if row["status"] in ("sold_pending", "second_chance_pending", "settled"):
        lines.append(
            f"  hammer {format_money(int(row['hammer_cents']))}"
            f", invoice {row['invoice_state']}"
        )
    if row["status"] == "settled":
        lines.append(
            f"  commission {format_money(int(row['commission_cents']))},"
            f" maker net {format_money(int(row['seller_net_cents']))}"
        )
    for event in row["events"]:
        lines.append(
            f"  {event['on_date']} {event['kind']}"
            + (f": {event['detail']}" if event["detail"] else "")
        )
    return "\n".join(lines)


def auction_summary_text(summary: dict[str, Any]) -> str:
    by_status = (
        ", ".join(f"{k} {v}" for k, v in sorted(summary["by_status"].items())) or "none"
    )
    return (
        f"auctions: {summary['auctions']} ({by_status}),"
        f" ending soon: {', '.join(summary['ending_soon']) or 'none'},"
        f" hammer total {format_money(int(summary['hammer_total_cents']))},"
        f" commission {format_money(int(summary['commission_total_cents']))},"
        f" sell-through {format_tenths(int(summary['sell_through_tenths']))}"
    )


def _lab_text(row: dict[str, Any]) -> str:
    lab = row["lab"]
    return f"L*{lab[0]:.2f} a*{lab[1]:.2f} b*{lab[2]:.2f}"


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


def dampbox_line(row: dict[str, Any]) -> str:
    rh = (
        f" RH {format_tenths(int(row['latest_rh_tenths']))}" f" {row['latest_verdict']}"
        if row["latest_rh_tenths"] is not None
        else ""
    )
    mould = " MOULD RISK" if row["mould_risk"] else ""
    return (
        f"{row['code']} | {row['name']} | {row['kind']} | {row['status']}"
        f" | {row['occupancy']}/{row['capacity_slots']} slots{rh}{mould}"
    )


def dampbox_text(row: dict[str, Any]) -> str:
    lines = [dampbox_line(row)]
    lines.append(
        f"  target RH {format_tenths(int(row['rh_low_tenths']))}"
        f"-{format_tenths(int(row['rh_high_tenths']))}"
        + (f", {row['location']}" if row["location"] else "")
    )
    for placement in row["placements"]:
        lines.append(
            f"  {placement['piece_code']} ({placement['piece_status']})"
            f" {placement['purpose']} since {placement['placed_on']}"
            f" (limit {placement['limit_days']} days)"
        )
    if row["last_care"]:
        care = row["last_care"]
        lines.append(f"  last care: {care['action']} on {care['done_on']}")
    return "\n".join(lines)


def dampbox_removal_text(row: dict[str, Any]) -> str:
    return (
        f"{row['piece_code']} out of {row['box_code']}: {row['outcome']}"
        f" after {row['days_inside']} days"
    )


def dampbox_reading_text(row: dict[str, Any]) -> str:
    return (
        f"{row['box_code']} RH {format_tenths(int(row['rh_tenths']))}"
        f" at {int(row['temp_tenths']) / 10:.1f} C: {row['verdict']}"
        f" on {row['taken_on']}"
    )


def dampbox_care_text(row: dict[str, Any]) -> str:
    note = f" ({row['note']})" if row["note"] else ""
    return f"{row['box_code']}: {row['action']} on {row['done_on']}{note}"


def dampbox_overdue_text(result: dict[str, Any]) -> str:
    lines = [
        f"damp boxes on {result['on']}: {result['open_placements']}"
        f" open, {len(result['overdue'])} overdue,"
        f" {len(result['stale'])} stale"
    ]
    for entry in result["overdue"]:
        lines.append(
            f"  overdue {entry['piece_code']} in {entry['box_code']}"
            f" {entry['days_inside']} days (limit {entry['limit_days']})"
        )
    for entry in result["stale"]:
        lines.append(
            f"  stale {entry['piece_code']} is {entry['piece_status']}"
            f" but still placed in {entry['box_code']}"
        )
    return "\n".join(lines)


def dampbox_summary_text(summary: dict[str, Any]) -> str:
    mould = (
        " mould risk " + ", ".join(summary["mould_risk_boxes"])
        if summary["mould_risk_boxes"]
        else ""
    )
    dry = (
        " too dry " + ", ".join(summary["too_dry_boxes"])
        if summary["too_dry_boxes"]
        else ""
    )
    return (
        f"damp boxes: {summary['active_boxes']}/{summary['boxes']} active,"
        f" {summary['occupancy']}/{summary['capacity']} slots filled,"
        f" cracked rate"
        f" {format_tenths(int(summary['cracked_rate_tenths']))}{mould}{dry}"
    )


def catalogue_shoot_line(row: dict[str, Any]) -> str:
    photographer = f" by {row['photographer_code']}" if row["photographer_code"] else ""
    return (
        f"{row['code']} | {row['shoot_on']} | {row['status']}{photographer}"
        f" | {row['photo_count']} photos"
    )


def catalogue_photo_line(row: dict[str, Any]) -> str:
    return (
        f"{row['code']} | {row['piece_code']} {row['shot_type']}"
        f" | {row['filename']} {row['width_px']}x{row['height_px']}"
        f" {row['resolution']} | {row['status']}"
    )


def catalogue_checklist_text(result: dict[str, Any]) -> str:
    shots = ", ".join(f"{k} {v}" for k, v in result["shots"].items()) or "none"
    problems = "; ".join(result["problems"]) if result["problems"] else "complete"
    return f"{result['piece_code']}: shots {shots}; {problems}"


def catalogue_listing_line(row: dict[str, Any]) -> str:
    stale = " STALE" if row["stale"] else ""
    return (
        f"{row['code']} | {row['piece_code']} on {row['channel']}"
        f" | {row['status']} | {format_money(int(row['price_cents']))}"
        f" | {row['title']}{stale}"
    )


def catalogue_listing_text(row: dict[str, Any]) -> str:
    lines = [catalogue_listing_line(row)]
    if row["description"]:
        lines.append(f"  {row['description']}")
    for event in row["events"]:
        detail = f" {event['detail']}" if event["detail"] else ""
        lines.append(f"  {event['event']}{detail}")
    return "\n".join(lines)


def catalogue_completeness_text(result: dict[str, Any]) -> str:
    lines = [
        f"finished ware: {result['finished_pieces']} pieces,"
        f" {result['photo_complete']} photo-complete,"
        f" {result['published_somewhere']} published somewhere"
    ]
    for row in result["rows"]:
        if not row["published_channels"]:
            problems = "; ".join(row["problems"]) or "ready to list"
            lines.append(f"  {row['piece_code']}: {problems}")
    return "\n".join(lines)


def catalogue_summary_text(summary: dict[str, Any]) -> str:
    by_status = (
        ", ".join(f"{k} {v}" for k, v in sorted(summary["by_status"].items())) or "none"
    )
    return (
        f"catalogue: {summary['listings']} listings ({by_status}),"
        f" {summary['photos']} photos"
        f" ({summary['print_ready_photos']} print-ready),"
        f" published value"
        f" {format_money(int(summary['published_value_cents']))},"
        f" {summary['stale_listings']} stale"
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


def series_run_line(row: dict[str, Any]) -> str:
    due = f", due {row['due_on']}" if row["due_on"] else ""
    return (
        f"{row['code']} | {row['status']} {row['form']} x{row['target_count']}"
        f" for {row['member_code']} in {row['clay_code']}: fired"
        f" {row['target_height_mm']}x{row['target_diameter_mm']} mm"
        f" {row['target_weight_grams']} g +/-{row['tolerance_pct']}%,"
        f" throw wet {row['wet_height_mm']}x{row['wet_diameter_mm']} mm"
        f" {row['wet_weight_grams']} g{due}"
    )


def series_measure_line(row: dict[str, Any]) -> str:
    return (
        f"{row['piece_code']} in {row['run_code']}:"
        f" {row['height_mm']}x{row['diameter_mm']} mm"
        f" {row['weight_grams']} g -> {row['verdict']}"
    )


def series_report_text(result: dict[str, Any]) -> str:
    lines = [
        f"{result['run_code']} ({result['status']} {result['form']} for"
        f" {result['member_code']}): {result['passing']}/"
        f"{result['target_count']} passing, {result['entered']} entered,"
        f" {result['measured']} measured, yield {result['yield_pct']}%,"
        f" {result['remaining']} remaining"
    ]
    if result["mean_height_deviation_mm"] is not None:
        lines.append(
            f"  mean deviation: height"
            f" {result['mean_height_deviation_mm']:+d} mm, diameter"
            f" {result['mean_diameter_deviation_mm']:+d} mm, weight"
            f" {result['mean_weight_deviation_grams']:+d} g;"
            f" throw wet {result['wet_height_mm']}x"
            f"{result['wet_diameter_mm']} mm {result['wet_weight_grams']} g"
        )
    for warning in result["warnings"]:
        lines.append(f"  warning: {warning}")
    return "\n".join(lines)


def series_summary_text(summary: dict[str, Any]) -> str:
    by_status = (
        ", ".join(f"{k} {v}" for k, v in sorted(summary["by_status"].items())) or "none"
    )
    return (
        f"series: {summary['runs']} runs ({by_status}),"
        f" {summary['pieces_passing']}/{summary['pieces_entered']}"
        f" pieces passing, yield {summary['yield_pct']}%,"
        f" open {', '.join(summary['open_runs']) or 'none'}"
    )


def assembly_job_line(row: dict[str, Any]) -> str:
    extra = ""
    if row["status"] == "wrapped":
        extra = f", unwrap {row['unwrap_on']}"
    if row["outcome"]:
        extra = f", {row['outcome']} crack {row['crack_mm']} mm"
    return (
        f"{row['code']} | {row['status']} {row['part_kind']} x{row['parts_count']}"
        f" on {row['piece_code']} by {row['method']}, moisture gap"
        f" {format_tenths(int(row['moisture_gap_tenths']))}{extra}"
    )


def assembly_piece_text(result: dict[str, Any]) -> str:
    lines = [
        f"{result['piece_code']} ({result['piece_status']}):"
        f" {len(result['jobs'])} assembly jobs, open"
        f" {', '.join(result['open_jobs']) or 'none'}, failed"
        f" {', '.join(result['failed_jobs']) or 'none'},"
        f" ready to dry: {'yes' if result['ready_to_dry'] else 'no'}"
    ]
    lines.extend(f"  {assembly_job_line(job)}" for job in result["jobs"])
    return "\n".join(lines)


def assembly_report_text(report: dict[str, Any]) -> str:
    overall = report["overall"]
    lines = [
        f"assembly: {report['jobs']} jobs, {overall['inspected']} inspected,"
        f" {overall['failed']} failed ({overall['failure_pct']}%),"
        f" {report['hairlines']} hairlines"
    ]
    for kind, rate in sorted(report["by_part_kind"].items()):
        lines.append(
            f"  {kind}: {rate['failed']}/{rate['inspected']} failed"
            f" ({rate['failure_pct']}%)"
        )
    if report["mean_gap_failed_tenths"] is not None:
        lines.append(
            f"  mean moisture gap: sound"
            f" {format_tenths(int(report['mean_gap_sound_tenths'] or 0))},"
            f" failed {format_tenths(int(report['mean_gap_failed_tenths']))}"
        )
    for warning in report["warnings"]:
        lines.append(f"  warning: {warning}")
    return "\n".join(lines)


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


def bat_line(row: dict[str, Any]) -> str:
    carrying = (
        f", carrying {row['current_piece_code']} since {row['assigned_on']}"
        if row["current_piece_code"]
        else ", free"
    )
    inspected = (
        f", deviation {row['last_deviation_tenths']} tenths"
        f" ({row['last_verdict']}) on {row['last_inspected_on']}"
        if row["last_inspected_on"]
        else ", never inspected"
    )
    pins = f"pins {row['pin_spacing_mm']}mm" if row["pin_spacing_mm"] else "no pins"
    return (
        f"{row['code']} | {row['status']} {row['material']}"
        f" {row['diameter_mm']}mm, {pins}{carrying}{inspected}"
    )


def bat_attention_line(row: dict[str, Any]) -> str:
    return f"{bat_line(row)} [{', '.join(row['reasons'])}]"


def bat_inspection_line(row: dict[str, Any]) -> str:
    cracked = ", cracked" if row["cracked"] else ""
    return (
        f"{row['bat_code']} {row['inspected_on']}: deviation"
        f" {row['deviation_tenths']} tenths{cracked} -> {row['verdict']}"
    )


def bat_assignment_line(row: dict[str, Any]) -> str:
    return (
        f"{row['bat_code']} carries {row['piece_code']}"
        f" ({row['piece_form']}) from {row['assigned_on']}"
    )


def bat_release_line(row: dict[str, Any]) -> str:
    return (
        f"{row['bat_code']} released {row['piece_code']} on"
        f" {row['released_on']} ({row['release_reason']}),"
        f" held {row['held_days']} days"
    )


def bat_report_text(report: dict[str, Any]) -> str:
    lines = []
    for entry in report["materials"]:
        lines.append(
            f"{entry['material']}: {entry['bats']} bats"
            f" ({entry['active']} active, {entry['carrying']} carrying),"
            f" mean deviation {entry['mean_deviation_tenths']} tenths,"
            f" {entry['assignments']} assignments, mean hold"
            f" {entry['mean_held_days_tenths']} tenths of a day"
        )
    if not lines:
        lines.append("no bats")
    for warning in report["warnings"]:
        lines.append(f"  warning: {warning}")
    return "\n".join(lines)


def bat_summary_text(summary: dict[str, Any]) -> str:
    by_status = (
        ", ".join(f"{k} {v}" for k, v in sorted(summary["by_status"].items())) or "none"
    )
    return (
        f"bats: {summary['bats']} ({by_status}), free"
        f" {', '.join(summary['free']) or 'none'}, carrying"
        f" {', '.join(summary['carrying']) or 'none'}, attention"
        f" {', '.join(summary['attention']) or 'none'}"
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


def forms_form_line(row: dict[str, Any]) -> str:
    return (
        f"{row['code']} | {row['status']} {row['name']},"
        f" {row['material']} {row['kind']} {row['diameter_mm']}x"
        f"{row['depth_mm']} mm, {row['sessions']} drapes,"
        f" success {row['success_pct']}%,"
        f" {row['uses_since_service']}/{row['service_interval_uses']}"
        " uses to service"
    )


def forms_attention_line(row: dict[str, Any]) -> str:
    return f"{forms_form_line(row)} [{', '.join(row['reasons'])}]"


def forms_session_line(row: dict[str, Any]) -> str:
    return (
        f"{row['form_code']} {row['laid_on']} {row['clay_name']}:"
        f" {row['slab_thickness_mm']} mm slab at"
        f" {int(row['moisture_tenths']) / 10:.1f}% moisture,"
        f" {row['dwell_hours']} h dwell, {row['outcome']},"
        f" finished {row['finished_diameter_mm']} mm"
    )


def forms_size_line(row: dict[str, Any]) -> str:
    return (
        f"{row['code']}: form {row['form_diameter_mm']}x"
        f"{row['form_depth_mm']} mm at {row['shrinkage_pct']}% shrinkage"
        f" finishes {row['finished_diameter_mm']}x"
        f"{row['finished_depth_mm']} mm"
    )


def forms_report_text(report: dict[str, Any]) -> str:
    lines = [
        f"{f['code']}: {f['material']} {f['kind']}, {f['sessions']} drapes,"
        f" success {f['success_pct']}%,"
        f" {f['uses_since_service']} uses since service"
        for f in report["forms"]
    ]
    if not lines:
        lines.append("no forms")
    lines.extend(
        f"  outcome {o['outcome']}: {o['sessions']}" for o in report["outcomes"]
    )
    lines.extend(f"  warning: {w}" for w in report["warnings"])
    return "\n".join(lines)


def forms_summary_text(summary: dict[str, Any]) -> str:
    return (
        f"forms: {summary['forms']} ({summary['active']} active),"
        f" {summary['sessions']} drapes,"
        f" {summary['clean_sessions']} clean, attention"
        f" {', '.join(summary['attention']) or 'none'}"
    )


def chucks_chuck_line(row: dict[str, Any]) -> str:
    return (
        f"{row['code']} | {row['status']} {row['name']},"
        f" {row['material']} {row['kind']} {row['diameter_mm']}x"
        f"{row['height_mm']} mm, {row['sessions']} trims,"
        f" success {row['success_pct']}%,"
        f" {row['uses_since_service']}/{row['service_interval_uses']}"
        " uses to service"
    )


def chucks_attention_line(row: dict[str, Any]) -> str:
    return f"{chucks_chuck_line(row)} [{', '.join(row['reasons'])}]"


def chucks_session_line(row: dict[str, Any]) -> str:
    return (
        f"{row['chuck_code']} {row['trimmed_on']} {row['ware_form']}:"
        f" {row['rim_diameter_mm']} mm rim at"
        f" {int(row['moisture_tenths']) / 10:.1f}% moisture,"
        f" {row['tool']} tool, {row['foot']} foot"
        f" {row['foot_depth_mm']} mm, {row['shavings_grams']} g in"
        f" {row['minutes']} min, {row['outcome']}"
    )


def chucks_fit_line(row: dict[str, Any]) -> str:
    verdict = "fits" if row["fits"] else "does not fit"
    return (
        f"{row['code']}: {row['rim_diameter_mm']} mm rim is"
        f" {row['rim_pct_of_chuck']}% of the"
        f" {row['chuck_diameter_mm']} mm {row['kind']} chuck"
        f" (window {row['window_low_pct']}-{row['window_high_pct']}%)"
        f" -- {verdict}"
    )


def chucks_report_text(report: dict[str, Any]) -> str:
    lines = [
        f"{c['code']}: {c['material']} {c['kind']}, {c['sessions']} trims,"
        f" success {c['success_pct']}%, {c['shavings_grams']} g shavings,"
        f" {c['uses_since_service']} uses since service"
        for c in report["chucks"]
    ]
    if not lines:
        lines.append("no chucks")
    lines.extend(
        f"  outcome {o['outcome']}: {o['sessions']}" for o in report["outcomes"]
    )
    lines.extend(f"  warning: {w}" for w in report["warnings"])
    return "\n".join(lines)


def chucks_summary_text(summary: dict[str, Any]) -> str:
    return (
        f"chucks: {summary['chucks']} ({summary['active']} active),"
        f" {summary['sessions']} trims,"
        f" {summary['clean_sessions']} clean,"
        f" {summary['shavings_grams']} g shavings, attention"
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
