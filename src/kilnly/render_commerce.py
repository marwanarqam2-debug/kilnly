"""Sales, exhibitions, consignment, wholesale, shipping and returns."""

from __future__ import annotations

from typing import Any

from .values import format_money, format_tenths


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
