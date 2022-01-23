"""Human-readable rendering of domain records for the CLI."""

from __future__ import annotations

from typing import Any

from .values import format_money, format_tenths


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
