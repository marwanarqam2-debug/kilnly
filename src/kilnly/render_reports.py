"""Cross-cutting analytical reports: capacity planning and fault causes.

These renderers summarise whole-studio analyses rather than single
records, so they live apart from the per-entity kiln renderers.
"""

from __future__ import annotations

from typing import Any

from .values import format_tenths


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


def _fault_group_text(title: str, rows: list[dict[str, Any]]) -> list[str]:
    lines = [title]
    for row in rows:
        text = (
            f"  {row['name']}: {row['firings']} firing(s),"
            f" {row['pieces']} piece(s), {row['faults']} fault(s)"
            f" weighted {row['weighted_faults']}, ruined {row['ruined']}"
        )
        if row["faults_per_100_pieces_tenths"] is not None:
            rate = int(row["faults_per_100_pieces_tenths"])
            text += f", {rate // 10}.{rate % 10} faults/100pc"
        if row["lift_tenths"] is not None:
            text += f", lift {int(row['lift_tenths']) / 10:.1f}x"
        if row["excess_faults_tenths"] is not None:
            text += f", excess {int(row['excess_faults_tenths']) / 10:+.1f}"
        if row["kinds"]:
            text += (
                " ("
                + ", ".join(
                    f"{kind} x{count}" for kind, count in sorted(row["kinds"].items())
                )
                + ")"
            )
        if row["insufficient_sample"]:
            text += " [insufficient sample]"
        lines.append(text)
    return lines


def fault_report_text(report: dict[str, Any]) -> str:
    """Root-cause report: baseline, kinds, dimensions, findings."""
    window = ""
    if report["since"] or report["until"]:
        window = f" {report['since'] or '...'}..{report['until'] or '...'}"
    lines = [
        f"fault root-cause{window} [{report['verdict']}]:"
        f" {report['firings']} firing(s), {report['pieces']} piece(s),"
        f" {report['faults']} fault(s)"
        f" ({report['piece_linked_faults']} piece-linked,"
        f" {report['unlinked_faults']} whole-load),"
        f" weighted {report['weighted_faults']},"
        f" ruined {report['ruined']},"
        f" faulted firings {report['faulted_firings']}"
        f" (min sample {report['min_sample']} firing(s))"
    ]
    if report["faults_per_firing_tenths"] is not None:
        lines.append(
            "baseline:"
            f" {int(report['faults_per_firing_tenths']) / 10:.1f}"
            " faults/firing,"
            f" {int(report['faults_per_100_pieces_tenths'] or 0) / 10:.1f}"
            " faults/100pc"
        )
    if report["by_kind"]:
        lines.append(
            "by kind: "
            + ", ".join(
                f"{row['kind']} x{row['faults']}"
                f" ({int(row['share_tenths_pct'] or 0) / 10:.1f}%)"
                for row in report["by_kind"]
            )
        )
    severity = report["by_severity"]
    lines.append(
        f"by severity: minor {severity.get('minor', 0)},"
        f" major {severity.get('major', 0)},"
        f" ruined {severity.get('ruined', 0)}"
    )
    for row in report["trend_by_month"]:
        lines.append(
            f"trend {row['month']}: {row['firings']} firing(s),"
            f" {row['pieces']} piece(s), {row['faults']} fault(s),"
            f" ruined {row['ruined']}"
        )
    titles = {
        "kiln": "by kiln:",
        "schedule": "by schedule:",
        "target_cone": "by target cone:",
        "witness_band": "by witness-cone deviation:",
        "operator": "by operator:",
        "peak_deviation_band": "by peak-temperature deviation:",
        "clay": "by clay body (piece-linked faults):",
        "glaze": "by glaze (piece-linked faults):",
        "shelf_position": "by shelf position (piece-linked faults):",
    }
    for dimension, title in titles.items():
        lines += _fault_group_text(title, report["dimensions"][dimension])
    if report["worst_combinations"]:
        lines.append("worst combinations by excess faults:")
        for row in report["worst_combinations"]:
            lines.append(
                f"  {row['combination']} {row['name']}:"
                f" {row['firings']} firing(s), {row['pieces']} piece(s),"
                f" {row['faults']} fault(s),"
                f" excess {int(row['excess_faults_tenths'] or 0) / 10:+.1f}"
            )
    if report["findings"]:
        lines.append("findings:")
        for finding in report["findings"]:
            lines.append(f"  {finding['message']}")
    else:
        lines.append("findings: none passed the sample and lift thresholds")
    return "\n".join(lines)
