"""List functions batch their lookups instead of querying per row.

The grade review flagged N+1 decoration in the list paths; these
tests count SELECT statements so the batching cannot regress
silently as rows grow.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from helpers import ACTOR, make_store, seed_clay, seed_glaze, seed_member

from kilnly import (
    ashwash,
    ballmill,
    billing,
    blunger,
    bookings,
    chucks,
    claytrap,
    commissions,
    dampboxes,
    filterpress,
    forms,
    furniture,
    glazes,
    grog,
    kilns,
    kilnwash,
    periods,
    pieces,
    pitfire,
    pugmill,
    saggar,
    schedules,
    slabroller,
    spraybooth,
    wedging,
)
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


def test_equipment_lists_batch_their_aggregates() -> None:
    store = make_store()
    for index in range(8):
        blunger.add_blunger(
            store,
            ACTOR,
            code=f"BL{index}",
            name=f"Blunger {index}",
            tank_litres=400,
            blade="propeller",
            motor_kw_tenths=22,
            max_solids_tenths=550,
        )
        pugmill.add_mill(
            store,
            ACTOR,
            code=f"PM{index}",
            name=f"Pugmill {index}",
            barrel_mm=100,
            motor_kw_tenths=30,
            deairing=True,
            max_throughput_kg_h=300,
        )
        claytrap.add_claytrap(
            store,
            ACTOR,
            code=f"CT{index}",
            name=f"Trap {index}",
            capacity_litres=120,
            chambers=2,
            material="plastic",
            sinks_served=4,
        )
        furniture.add_furniture(store, ACTOR, code=f"SH{index}", diameter_mm=450)
        periods.create_period(
            store,
            ACTOR,
            code=f"2026-{index + 1:02d}",
            starts_on=f"2026-{index + 1:02d}-01",
            ends_on=f"2026-{index + 1:02d}-28",
        )
    for call, bound in (
        (lambda: blunger.list_blungers(store), 2),
        (lambda: pugmill.list_mills(store), 2),
        (lambda: claytrap.list_claytraps(store), 3),
        (lambda: furniture.list_furniture(store), 3),
        (lambda: periods.list_periods(store), 2),
    ):
        rows, selects = count_selects(store, call)
        assert len(rows) == 8
        assert selects <= bound, (call, selects)


def test_equipment_and_batch_lists_batch_their_aggregates() -> None:
    store = make_store()
    for index in range(8):
        chucks.add_chuck(
            store,
            ACTOR,
            code=f"CYL{index}",
            name=f"Chuck {index}",
            kind="cylinder",
            material="clay",
            diameter_mm=160,
            height_mm=120,
        )
        filterpress.add_press(
            store,
            ACTOR,
            code=f"PRESS{index}",
            name=f"Press {index}",
            plates=20,
            plate_mm=500,
            max_pressure_tenths=160,
            cloth="polypropylene",
        )
        forms.add_form(
            store,
            ACTOR,
            code=f"HUMP{index}",
            name=f"Form {index}",
            kind="hump",
            material="foam",
            diameter_mm=280,
            depth_mm=40,
        )
        kilnwash.add_batch(
            store,
            ACTOR,
            code=f"WASH{index}",
            name=f"Wash {index}",
            alumina_tenths=500,
            kaolin_tenths=250,
            silica_tenths=250,
            cone="6",
            sg_hundredths=140,
            mixed_on="2026-01-10",
        )
        pitfire.add_site(
            store,
            ACTOR,
            code=f"PIT{index}",
            name=f"Pit {index}",
            kind="pit",
            lining="brick",
            diameter_mm=1200,
            depth_mm=600,
            clearance_m=12,
            capacity_pieces=10,
        )
        saggar.add_saggar(
            store,
            ACTOR,
            code=f"SAG{index}",
            name=f"Saggar {index}",
            diameter_cm=40,
            height_cm=30,
            wall_mm=12,
            clay_type="stoneware",
            max_cone=10,
        )
        spraybooth.add_booth(
            store,
            ACTOR,
            code=f"BOOTH{index}",
            name=f"Booth {index}",
            filter_type="pleated",
            fan_cfm=800,
        )
        wedging.add_station(
            store,
            ACTOR,
            code=f"WEDGE{index}",
            name=f"Station {index}",
            surface="canvas",
        )
        ballmill.add_mill(
            store,
            ACTOR,
            code=f"BM{index}",
            jar_volume_ml=10000,
            media_grams=8000,
        )
        slabroller.add_roller(
            store,
            ACTOR,
            code=f"SR{index}",
            bed_width_mm=600,
            bed_length_mm=900,
        )
        dampboxes.add_box(
            store,
            ACTOR,
            code=f"BOX{index}",
            name=f"Box {index}",
            capacity_slots=2,
        )
        ashwash.add_batch(
            store,
            ACTOR,
            code=f"OAK{index}",
            species="oak",
            source="studio wood kiln ash pit",
            collected_on="2026-03-01",
            raw_grams=8000,
        )
        grog.add_grog_batch(
            store,
            ACTOR,
            code=f"GROG{index}",
            name=f"Grog {index}",
            source="bisque_scrap",
            fired_cone=6,
            input_kg_tenths=1000,
            crusher="jaw",
        )
    # One query for the rows plus one batched aggregate/child query per
    # relation, independent of the eight rows in each list.
    for call, bound in (
        (lambda: chucks.list_chucks(store), 2),
        (lambda: filterpress.list_presses(store), 2),
        (lambda: forms.list_forms(store), 2),
        (lambda: kilnwash.list_batches(store), 2),
        (lambda: pitfire.list_sites(store), 2),
        (lambda: saggar.list_saggars(store), 3),
        (lambda: spraybooth.list_booths(store), 2),
        (lambda: wedging.list_stations(store), 2),
        (lambda: ballmill.list_mills(store), 2),
        (lambda: slabroller.list_rollers(store), 3),
        (lambda: dampboxes.list_boxes(store), 6),
        (lambda: ashwash.list_batches(store), 4),
        (lambda: grog.list_grog(store), 5),
    ):
        rows, selects = count_selects(store, call)
        assert len(rows) == 8
        assert selects <= bound, (call, selects)
    # Empty-child decoration keeps its zero/None fields.
    mill = ballmill.list_mills(store)[0]
    assert mill["runs"] == 0
    assert mill["coarse_runs"] is None
    assert mill["last_run_on"] is None
    roller = slabroller.list_rollers(store)[0]
    assert roller["runs"] == 0
    assert roller["services"] == 0
    assert roller["last_service"] is None
