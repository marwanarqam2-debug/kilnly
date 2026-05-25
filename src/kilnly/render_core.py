"""Core records: members, clays, invoices, audit and listings."""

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


def aging_line(row: dict[str, Any]) -> str:
    buckets = row["buckets"]
    parts = [
        f"{row['member_code']} ({row['member_name']})",
        f"balance {format_money(int(row['balance_cents']))}",
        f"overdue {format_money(int(row['overdue_cents']))}",
        "current " + format_money(int(buckets["current"])),
        "1-30 " + format_money(int(buckets["days_1_30"])),
        "31-60 " + format_money(int(buckets["days_31_60"])),
        "61-90 " + format_money(int(buckets["days_61_90"])),
        "90+ " + format_money(int(buckets["over_90"])),
    ]
    if row["unbilled_cents"]:
        parts.append(f"unbilled {format_money(int(row['unbilled_cents']))}")
    if row["spendable_credit_cents"]:
        parts.append(
            f"credit {format_money(int(row['spendable_credit_cents']))}"
            f" net {format_money(int(row['net_due_cents']))}"
        )
    if row["max_days_overdue"]:
        parts.append(f"oldest {row['max_days_overdue']}d overdue")
    parts.append(f"[{row['severity']}] {row['next_action']}")
    return " | ".join(parts)


def cashflow_text(report: dict[str, Any]) -> str:
    lines = [
        f"cashflow forecast from {report['on_date']}"
        f" ({report['weeks']} weeks) [{report['verdict']}]",
        f"due now {format_money(int(report['due_now_cents']))} |"
        f" horizon face {format_money(int(report['horizon_face_cents']))}"
        f" expected {format_money(int(report['horizon_expected_cents']))}"
        f" | beyond {format_money(int(report['beyond_horizon_cents']))}",
    ]
    for bucket in report["buckets"]:
        if not bucket["items"]:
            continue
        label = (
            "beyond"
            if bucket["week"] == report["weeks"]
            else (f"week {bucket['week']} from {bucket['starts_on']}")
        )
        parts = [label]
        for field, name in (
            ("member_invoices_cents", "invoices"),
            ("wholesale_cents", "wholesale"),
            ("layaway_cents", "layaway"),
            ("commissions_cents", "commissions"),
            ("membership_cents", "membership"),
        ):
            if bucket[field]:
                parts.append(f"{name} {format_money(int(bucket[field]))}")
        parts.append(
            f"expected {format_money(int(bucket['expected_cents']))}"
            f" cumulative"
            f" {format_money(int(bucket['cumulative_expected_cents']))}"
        )
        lines.append(" | ".join(parts))
    liabilities = report["liabilities"]
    lines.append(
        "liabilities: gift cards"
        f" {format_money(int(liabilities['gift_cards_cents']))} |"
        f" firing credit"
        f" {format_money(int(liabilities['firing_credit_cents']))} |"
        f" residency deposits"
        f" {format_money(int(liabilities['residency_deposits_cents']))}"
        f" | total {format_money(int(liabilities['total_cents']))}"
    )
    if report["coverage_tenths"] is not None:
        lines.append(
            "coverage"
            f" {format_tenths(int(report["coverage_tenths"]))} of liabilities"
        )
    return "\n".join(lines)


def valuation_text(report: dict[str, Any]) -> str:
    assets = report["assets"]
    liabilities = report["liabilities"]
    finished = report["finished_ware"]
    lines = [
        f"studio valuation on {report['on_date']} [{report['verdict']}]",
        f"assets {format_money(int(report['total_assets_cents']))}:"
        f" materials {format_money(int(assets['materials_cents']))} |"
        f" finished ware {format_money(int(assets['finished_ware_cents']))}"
        f" ({finished['pieces']}pc, cost"
        f" {format_money(int(finished['cost_sheet_cents']))}, margin"
        f" {format_money(int(finished['locked_margin_cents']))}) |"
        f" work in progress"
        f" {format_money(int(assets['work_in_progress_cents']))} |"
        f" kiln furniture"
        f" {format_money(int(assets['kiln_furniture_cents']))} |"
        f" receivables {format_money(int(assets['receivables_cents']))}",
        f"liabilities {format_money(int(report['total_liabilities_cents']))}:"
        f" gift cards {format_money(int(liabilities['gift_cards_cents']))} |"
        f" firing credit"
        f" {format_money(int(liabilities['firing_credit_cents']))} |"
        f" residency deposits"
        f" {format_money(int(liabilities['residency_deposits_cents']))}",
        f"net position {format_money(int(report['net_position_cents']))}",
    ]
    for warning in report["warnings"]:
        lines.append(f"warning: {warning}")
    return "\n".join(lines)


def doctor_text(report: dict[str, Any]) -> str:
    metrics = report["metrics"]
    lines = [
        f"studio doctor on {report['on_date']} [{report['verdict']}]:"
        f" {report['checks_run']} checks,"
        f" {report['errors']} errors, {report['warnings']} warnings",
        f"database {metrics['database_bytes']} bytes,"
        f" {metrics['rows_total']} rows in {metrics['tables']} tables,"
        f" {metrics['audit_entries_30d']} audit entries (30d)"
        f" by {metrics['audit_actors_30d']} actors",
    ]
    for check in report["checks"]:
        if check["status"] == "fail":
            samples = ", ".join(str(s) for s in check["samples"])
            lines.append(
                f"{check['severity']}: {check['name']}"
                f" x{check['count']} -- {check['detail']}"
                + (f" [{samples}]" if samples else "")
            )
    if report["checks_failed"] == 0:
        lines.append("all checks passed")
    return "\n".join(lines)


def period_line(period: dict[str, Any]) -> str:
    parts = [
        f"#{period['id']} {period['code']}",
        f"{period['starts_on']}..{period['ends_on']}",
        f"{period['days']} days",
        str(period["status"]),
    ]
    if period["status"] == "closed":
        parts.append(f"closed {period['closed_on']} by {period['closed_by']}")
    if int(period["reopen_count"]):
        parts.append(f"reopened x{period['reopen_count']}")
    if period["note"]:
        parts.append(str(period["note"]))
    return " | ".join(parts)


def _period_totals_text(totals: dict[str, Any]) -> str:
    return (
        f"invoiced {format_money(int(totals['invoiced_cents']))}"
        f" | collected {format_money(int(totals['collected_cents']))}"
        f" | retail {format_money(int(totals['retail_cents']))}"
        f" | gift-card liability"
        f" {format_money(int(totals['gift_card_liability_cents']))}"
        f" | receivables {format_money(int(totals['receivables_cents']))}"
    )


def period_text(period: dict[str, Any]) -> str:
    lines = [period_line(period)]
    snapshot = period.get("snapshot")
    if snapshot is not None:
        lines.append(
            f"snapshot #{snapshot['id']} captured {snapshot['captured_on']}"
            f" by {snapshot['captured_by']}: "
            + _period_totals_text(snapshot)
            + f" | {snapshot['invoice_count']} invoices,"
            f" {snapshot['payment_count']} payments,"
            f" {snapshot['retail_count']} retail sales,"
            f" {snapshot['warnings_count']} warning(s)"
        )
    if int(period["reopen_count"]):
        lines.append(
            f"last reopened {period['last_reopened_on']}:"
            f" {period['last_reopen_reason']}"
        )
    for warning in period.get("warnings", []):
        lines.append(f"warning: {warning}")
    return "\n".join(lines)


def period_report_text(report: dict[str, Any]) -> str:
    period = report["period"]
    lines = [
        period_line(period),
        "live: " + _period_totals_text(report["live"]),
    ]
    snapshot = report["snapshot"]
    if snapshot is None:
        lines.append("snapshot: none (period has never closed)")
    else:
        lines.append(
            f"snapshot #{snapshot['id']} captured {snapshot['captured_on']}"
            f" by {snapshot['captured_by']}: " + _period_totals_text(snapshot)
        )
        variance = report["variance"] or {}
        if report["has_variance"]:
            moved = ", ".join(
                f"{field.removesuffix('_cents')}" f" {format_money(int(amount))}"
                for field, amount in variance.items()
                if amount
            )
            lines.append(f"variance (live - snapshot): {moved}")
        else:
            lines.append("variance: none; live totals match the snapshot")
    for blocker in report["blockers"]:
        lines.append(f"blocker: {blocker}")
    for warning in report["warnings"]:
        lines.append(f"warning: {warning}")
    return "\n".join(lines)


def member_statement_text(statement: dict[str, Any]) -> str:
    """Annual member statement across every money stream."""
    money = format_money
    lines = [
        f"statement {statement['member_code']} {statement['member_name']}"
        f" ({statement['member_kind']}) {statement['year']}:"
        f" invoiced {money(int(statement['invoiced_cents']))}"
        f" on {statement['invoice_count']} invoice(s),"
        f" paid {money(int(statement['paid_cents']))}"
        f" (cash {money(int(statement['paid_cash_cents']))},"
        f" gift card {money(int(statement['paid_gift_card_cents']))},"
        f" firing credit"
        f" {money(int(statement['paid_firing_credit_cents']))}),"
        f" outstanding at year end"
        f" {money(int(statement['outstanding_at_year_end_cents']))}"
    ]
    for row in statement["invoiced_by_source"]:
        lines.append(
            f"  invoiced {row['label']}: {money(int(row['amount_cents']))}"
            f" ({row['lines']} line(s))"
        )
    credit = statement["firing_credit"]
    lines.append(
        f"  firing credit: bought {credit['packs_bought']} pack(s)"
        f" face {money(int(credit['face_bought_cents']))}"
        f" for {money(int(credit['price_paid_cents']))},"
        f" redeemed {money(int(credit['redeemed_cents']))},"
        f" expired {money(int(credit['expired_cents']))},"
        f" refunded {money(int(credit['refunded_cents']))},"
        f" balance at year end"
        f" {money(int(credit['balance_at_year_end_cents']))}"
    )
    gift = statement["gift_cards"]
    lines.append(
        f"  gift cards: bought {gift['cards_bought']}"
        f" totalling {money(int(gift['bought_cents']))},"
        f" redeemed against member invoices"
        f" {money(int(gift['redeemed_against_member_invoices_cents']))},"
        f" refunded to cards {money(int(gift['refunded_to_cards_cents']))}"
    )
    bought = statement["retail_bought"]
    made = statement["retail_made"]
    lines.append(
        f"  retail bought: {bought['purchases']} purchase(s)"
        f" net {money(int(bought['net_cents']))}"
        f" (gross {money(int(bought['gross_cents']))},"
        f" refunded {money(int(bought['refunded_cents']))});"
        f" retail made: {made['sales']} sale(s)"
        f" gross {money(int(made['gross_cents']))},"
        f" studio cut {money(int(made['studio_cut_cents']))},"
        f" maker payout {money(int(made['maker_payout_cents']))}"
    )
    commissions = statement["commissions"]
    shelf = statement["shelf_rentals"]
    classes = statement["classes"]
    charges = statement["membership_charges_cents"]
    lines.append(
        f"  commissions: {commissions['quoted']} quoted"
        f" {money(int(commissions['quoted_cents']))},"
        f" {commissions['delivered']} delivered"
        f" {money(int(commissions['delivered_cents']))},"
        f" refunds {money(int(commissions['refund_cents']))};"
        f" shelf rentals {shelf['rentals_overlapping_year']}"
        f" fees {money(int(shelf['fees_cents']))};"
        f" classes {classes['enrolments']} enrolment(s)"
        f" {money(int(classes['course_price_cents']))};"
        f" membership charges invoiced"
        f" {money(int(charges['invoiced']))},"
        f" due {money(int(charges['due']))},"
        f" waived {money(int(charges['waived']))}"
    )
    for row in statement["monthly"]:
        if row["invoiced_cents"] or row["paid_cents"] or row["retail_bought_cents"]:
            lines.append(
                f"  {row['month']}: invoiced"
                f" {money(int(row['invoiced_cents']))}, paid"
                f" {money(int(row['paid_cents']))}, retail bought"
                f" {money(int(row['retail_bought_cents']))}"
            )
    yoy = statement["year_over_year"]
    for label, key in (
        ("invoiced", "invoiced"),
        ("paid", "paid"),
        ("outstanding", "outstanding_at_year_end"),
    ):
        delta = yoy[key]
        pct = delta["delta_tenths_pct"]
        pct_text = f" ({format_tenths(int(pct))})" if pct is not None else ""
        lines.append(
            f"  vs {yoy['previous_year']} {label}:"
            f" {money(int(delta['previous_cents']))} ->"
            f" {money(int(delta['current_cents']))}"
            f" ({money(int(delta['delta_cents']))}{pct_text})"
        )
    for note in statement["notes"]:
        lines.append(f"note: {note}")
    return "\n".join(lines)


def tax_summary_text(summary: dict[str, Any]) -> str:
    """Studio tax summary: gross receipts by stream, no double count."""
    money = format_money
    period = (
        f"{summary['year']} Q{summary['quarter']}"
        if summary["quarter"]
        else str(summary["year"])
    )
    streams = summary["streams_cents"]
    lines = [
        f"tax summary {period} ({summary['starts_on']}..{summary['ends_on']}):"
        f" gross receipts {money(int(summary['gross_receipts_cents']))}"
        f" = invoice cash {money(int(streams['invoice_cash_payments']))}"
        f" + retail net {money(int(streams['retail_net']))}"
        f" + wholesale {money(int(streams['wholesale_payments']))}"
    ]
    invoices = summary["invoices"]
    lines.append(
        f"  invoices: invoiced {money(int(invoices['invoiced_cents']))}"
        f" on {invoices['invoice_count']} invoice(s),"
        f" cash paid {money(int(invoices['cash_paid_cents']))},"
        f" gift-card settled"
        f" {money(int(invoices['gift_card_settled_cents']))} (excluded),"
        f" firing-credit settled"
        f" {money(int(invoices['firing_credit_settled_cents']))} (excluded)"
    )
    for row in invoices["invoiced_by_source"]:
        lines.append(f"    invoiced {row['label']}: {money(int(row['amount_cents']))}")
    retail = summary["retail"]
    lines.append(
        f"  retail: {retail['sales']} sale(s)"
        f" gross {money(int(retail['gross_cents']))},"
        f" refunds {money(int(retail['refunds_cents']))},"
        f" net {money(int(retail['net_cents']))},"
        f" studio cut {money(int(retail['studio_cut_cents']))},"
        f" maker payout {money(int(retail['maker_payout_cents']))}"
    )
    wholesale = summary["wholesale"]
    lines.append(
        f"  wholesale: invoiced {money(int(wholesale['invoiced_cents']))},"
        f" paid {money(int(wholesale['paid_cents']))},"
        f" receivables at period end"
        f" {money(int(wholesale['receivables_at_period_end_cents']))}"
    )
    gift = summary["gift_cards"]
    lines.append(
        f"  gift cards: sold {gift['cards_sold']}"
        f" totalling {money(int(gift['sold_cents']))}"
        f" (invoiced to purchaser"
        f" {money(int(gift['sold_invoiced_to_purchaser_cents']))}),"
        f" redeemed {money(int(gift['redeemed_cents']))} (excluded),"
        f" expired {money(int(gift['expired_cents']))},"
        f" liability at period end"
        f" {money(int(gift['liability_at_period_end_cents']))}"
    )
    credit = summary["firing_credit"]
    lines.append(
        f"  firing credit: sold {credit['packs_sold']} pack(s)"
        f" face {money(int(credit['face_sold_cents']))}"
        f" for {money(int(credit['price_sold_cents']))},"
        f" redeemed {money(int(credit['redeemed_cents']))} (excluded),"
        f" expired {money(int(credit['expired_cents']))},"
        f" liability at period end"
        f" {money(int(credit['liability_at_period_end_cents']))}"
    )
    memo = summary["memo_excluded_from_gross_cents"]
    lines.append(
        f"  memo excluded from gross: consignment gross"
        f" {money(int(memo['consignment_gross']))}"
        f" (commission {money(int(memo['consignment_commission']))}),"
        f" layaway payments {money(int(memo['layaway_payments']))}"
    )
    lines.append(
        f"  receivables at period end"
        f" {money(int(summary['receivables_at_period_end_cents']))}"
        f" (members"
        f" {money(int(summary['member_receivables_at_period_end_cents']))})"
    )
    lines.append(f"  sales tax collected: not recorded ({summary['sales_tax_note']})")
    for note in summary["notes"]:
        lines.append(f"note: {note}")
    return "\n".join(lines)


def retention_report_text(report: dict[str, Any]) -> str:
    """Cohorts, lifetime value, concentration and at-risk members."""
    money = format_money
    lines = [
        f"retention {report['on']} [{report['verdict']}]:"
        f" {report['members']} member(s),"
        f" {report['active_members']} active,"
        f" {report['churned_members']} churned (left),"
        f" {report['suspended_members']} suspended,"
        f" at risk {report['at_risk_count']}"
        f" (inactive >= {report['inactive_days']}d)"
    ]
    if report["median_tenure_tenths_days"] is not None:
        lines.append(
            "median tenure"
            f" {int(report['median_tenure_tenths_days']) / 10:.1f} day(s)"
            f" (active {int(report['median_active_tenure_tenths_days'] or 0) / 10:.1f})"
        )
    if report["activity_by_kind"]:
        lines.append(
            "activity: "
            + ", ".join(
                f"{kind} {count}"
                for kind, count in sorted(report["activity_by_kind"].items())
            )
        )
    for cohort in report["cohorts"]:
        parts = []
        for horizon in ("3", "6", "12"):
            row = cohort["horizons"][horizon]
            if row["retention_tenths_pct"] is None:
                parts.append(f"{horizon}mo n/a")
            else:
                parts.append(
                    f"{horizon}mo {row['retained']}/{row['eligible']}"
                    f" ({format_tenths(int(row['retention_tenths_pct']))})"
                )
        lines.append(
            f"cohort {cohort['cohort']}: {cohort['members']} member(s),"
            f" {cohort['still_active']} still active,"
            f" {cohort['left']} left; " + ", ".join(parts)
        )
    decile = report["top_decile"]
    lines.append(
        f"lifetime value: total {money(int(report['total_lifetime_value_cents']))},"
        f" mean {money(int(report['mean_lifetime_value_cents'] or 0))},"
        f" {report['members_with_value']} member(s) with value;"
        f" top decile ({decile['members']} member(s))"
        f" {money(int(decile['lifetime_value_cents']))}"
    )
    if decile["share_tenths_pct"] is not None:
        lines[-1] += f" ({format_tenths(int(decile['share_tenths_pct']))} of total)"
    for row in report["top_members"]:
        lines.append(
            f"  {row['member_code']} {row['member_name']} ({row['status']}):"
            f" LTV {money(int(row['lifetime_value_cents']))}"
            f" (paid invoices {money(int(row['paid_invoices_cents']))},"
            f" retail bought {money(int(row['retail_bought_cents']))}),"
            f" tenure {row['tenure_days']}d,"
            f" last activity {row['last_activity_on'] or 'never'}"
        )
    if report["at_risk"]:
        lines.append("at risk:")
        for row in report["at_risk"]:
            since = (
                "never active"
                if row["days_since_activity"] is None
                else f"last activity {row['last_activity_on']}"
                f" ({row['days_since_activity']}d ago)"
            )
            lines.append(
                f"  {row['member_code']} {row['member_name']}:"
                f" {', '.join(row['reasons'])}; {since};"
                f" bookings {row['bookings_recent_90d']} recent /"
                f" {row['bookings_prior_90d']} prior 90d;"
                f" LTV {money(int(row['lifetime_value_cents']))}"
            )
            for membership in row["expiring_memberships"]:
                lines.append(f"    membership ends {membership['ends_on']}")
            for pass_row in row["expiring_passes"]:
                lines.append(
                    f"    pass {pass_row['code']} expires"
                    f" {pass_row['expires_on']}"
                    f" ({pass_row['visits_remaining']} visit(s) left)"
                )
    return "\n".join(lines)
