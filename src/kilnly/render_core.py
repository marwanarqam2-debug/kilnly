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
