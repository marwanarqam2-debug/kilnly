"""Studio life: bookings, shelves, memberships, classes and people."""

from __future__ import annotations

from typing import Any

from .render_glazes import chemical_line, cleaning_status_line, clearance_text
from .values import format_money, format_tenths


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
