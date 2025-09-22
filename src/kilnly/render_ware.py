"""Ware pieces, sets, drying, defects and provenance."""

from __future__ import annotations

from typing import Any

from .values import format_money, format_tenths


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
