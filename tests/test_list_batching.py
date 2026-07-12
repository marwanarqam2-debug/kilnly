"""List functions batch their lookups instead of querying per row.

The grade review flagged N+1 decoration in the list paths; these
tests count SELECT statements so the batching cannot regress
silently as rows grow.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from helpers import ACTOR, make_store, seed_clay, seed_glaze, seed_member

from kilnly import billing, bookings, commissions, glazes, kilns, pieces, schedules
from kilnly.store import Store


def count_selects(store: Store, call: Callable[[], Any]) -> tuple[Any, int]:
    statements: list[str] = []
    store.conn.set_trace_callback(statements.append)
    try:
        result = call()
    finally:
        store.conn.set_trace_callback(None)
    selects = [s for s in statements if s.lstrip().upper().startswith("SELECT")]
    return result, len(selects)


def test_list_pieces_batches_member_clay_and_glaze_lookups() -> None:
    store = make_store()
    seed_member(store)
    seed_clay(store)
    seed_glaze(store)
    for index in range(12):
        pieces.add_piece(
            store,
            ACTOR,
            code=f"P{index}",
            member_ref="M1",
            clay_ref="STONE6",
            form="mug",
            thickness_mm=6,
            height_mm=95,
            diameter_mm=85,
            weight_grams=350,
            thrown_on="2026-03-01",
        )
    rows, selects = count_selects(store, lambda: pieces.list_pieces(store))
    assert len(rows) == 12
    assert rows[0]["member_code"] == "M1"
    assert rows[0]["clay_code"] == "STONE6"
    # One query for the pieces plus one batched lookup per relation,
    # independent of how many pieces exist.
    assert selects <= 4


def test_list_glazes_batches_ingredients() -> None:
    store = make_store()
    for index in range(8):
        seed_glaze(store, code=f"G{index}")
    rows, selects = count_selects(store, lambda: glazes.list_glazes(store))
    assert len(rows) == 8
    assert all(len(row["ingredients"]) == 4 for row in rows)
    assert all(row["recipe_tenths"] == 1000 for row in rows)
    assert selects <= 2


def test_list_schedules_batches_segments() -> None:
    store = make_store()
    for index in range(8):
        schedules.add_schedule(
            store,
            ACTOR,
            code=f"S{index}",
            name=f"Schedule {index}",
            kind="glaze",
            target_cone="6",
        )
        schedules.add_segment(
            store,
            ACTOR,
            f"S{index}",
            ramp_c_per_hour=150,
            target_c=1220,
            hold_minutes=10,
        )
    rows, selects = count_selects(store, lambda: schedules.list_schedules(store))
    assert len(rows) == 8
    assert all(len(row["segments"]) == 1 for row in rows)
    assert selects <= 2


def test_list_kilns_is_a_single_query() -> None:
    store = make_store()
    for index in range(8):
        kilns.add_kiln(
            store,
            ACTOR,
            code=f"K{index}",
            name=f"Kiln {index}",
            fuel="electric",
            capacity_litres=200,
            power_watts=7000,
            max_cone="10",
        )
    rows, selects = count_selects(store, lambda: kilns.list_kilns(store))
    assert len(rows) == 8
    assert all("service_due_on" in row for row in rows)
    assert selects == 1


def test_list_invoices_batches_lines_payments_and_members() -> None:
    store = make_store()
    seed_member(store)
    for index in range(10):
        row = billing.create_invoice(store, ACTOR, member_ref="M1")
        billing.add_line(
            store,
            ACTOR,
            invoice_id=int(row["id"]),
            description=f"fees {index}",
            amount_cents=1000 + index,
        )
    rows, selects = count_selects(store, lambda: billing.list_invoices(store))
    assert len(rows) == 10
    assert [row["total_cents"] for row in rows] == [1000 + i for i in range(10)]
    assert all(row["member_code"] == "M1" for row in rows)
    assert selects <= 4


def test_list_bookings_and_passes_batch_member_lookups() -> None:
    store = make_store()
    seed_member(store)
    bookings.add_resource(store, ACTOR, code="W1", name="Wheel 1")
    for index in range(10):
        bookings.add_booking(
            store,
            ACTOR,
            member_ref="M1",
            resource_ref="W1",
            on=f"2026-12-{index + 1:02d}",
            start="09:00",
            end="11:00",
        )
        bookings.add_pass(
            store,
            ACTOR,
            code=f"PASS{index}",
            member_ref="M1",
            expires_on="2027-06-01",
        )
    rows, selects = count_selects(store, lambda: bookings.list_bookings(store))
    assert len(rows) == 10
    assert all(row["member_code"] == "M1" for row in rows)
    assert all(row["resource_code"] == "W1" for row in rows)
    assert selects <= 3
    passes, selects = count_selects(store, lambda: bookings.list_passes(store))
    assert len(passes) == 10
    assert all(row["visits_remaining"] == 10 for row in passes)
    assert selects <= 2


def test_list_commissions_batches_links_and_charge_invoices() -> None:
    store = make_store()
    seed_member(store)
    seed_clay(store)
    for index in range(10):
        commissions.add_commission(
            store,
            ACTOR,
            code=f"C{index}",
            member_ref="M1",
            client_name="Client",
            description="mugs",
            clay_ref="STONE6",
            quantity=2,
            quoted_cents=10000,
            due_on="2027-01-15",
        )
    rows, selects = count_selects(store, lambda: commissions.list_commissions(store))
    assert len(rows) == 10
    assert all(row["member_code"] == "M1" for row in rows)
    assert all(row["clay_code"] == "STONE6" for row in rows)
    assert all(row["deposit_state"] == "not_invoiced" for row in rows)
    assert selects <= 8
