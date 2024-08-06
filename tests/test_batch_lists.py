"""List views batch their decoration queries instead of N+1.

Each test counts SELECT statements through sqlite's trace callback:
the count must stay flat as rows are added, and list rows must match
the single-record getters field for field.
"""

from __future__ import annotations

from helpers import ACTOR, make_store, seed_member

from kilnly import access, sieve
from kilnly.store import Store, rows_by_id


def count_selects(store: Store, fn) -> tuple[object, int]:  # type: ignore[no-untyped-def]
    seen: list[str] = []
    store.conn.set_trace_callback(
        lambda sql: (
            seen.append(sql) if sql.lstrip().upper().startswith("SELECT") else None
        )
    )
    try:
        result = fn()
    finally:
        store.conn.set_trace_callback(None)
    return result, len(seen)


def test_rows_by_id_batches_and_validates() -> None:
    store = make_store()
    seed_member(store, "M1", name="Maya")
    seed_member(store, "M2", name="Omar")
    rows, queries = count_selects(
        store, lambda: rows_by_id(store, "members", [1, 2, 2])
    )
    assert queries == 1
    assert sorted(rows) == [1, 2]  # type: ignore[arg-type]
    assert rows_by_id(store, "members", []) == {}


def test_list_sieves_is_two_queries_and_matches_getter() -> None:
    store = make_store()
    seed_member(store, "M1", name="Maya")
    for i in range(6):
        sieve.add_sieve(
            store,
            ACTOR,
            code=f"S{i}",
            name=f"Sieve {i}",
            mesh=80,
            diameter_cm=30,
            material="stainless",
            frame="wood",
            service_interval_runs=3,
            acquired_on="2026-01-10",
        )
        sieve.record_run(
            store,
            ACTOR,
            f"S{i}",
            member_ref="M1",
            material_name="Tenmoku glaze",
            kind="glaze",
            input_kg_tenths=100,
            residue_g=50,
            minutes=20,
            passes=2,
            outcome="clean",
            on="2026-03-01",
        )
    rows, queries = count_selects(store, lambda: sieve.list_sieves(store))
    assert queries == 2
    assert len(rows) == 6  # type: ignore[arg-type]
    for row in rows:  # type: ignore[union-attr]
        assert row == sieve.get_sieve(store, row["code"])


def test_list_fobs_is_flat_and_matches_getter() -> None:
    store = make_store()
    for i in range(5):
        seed_member(store, f"M{i}", name=f"Member {i}")
        access.issue_fob(
            store,
            ACTOR,
            code=f"FOB{i}",
            member_ref=f"M{i}",
            zones=["studio", "glaze_room"],
            deposit_cents=2000,
            on="2026-01-10",
        )
    rows, queries = count_selects(store, lambda: access.list_fobs(store))
    assert queries <= 5
    assert len(rows) == 5  # type: ignore[arg-type]
    for row in rows:  # type: ignore[union-attr]
        assert row == access.get_fob(store, row["code"])
        assert row["zones"] == ["glaze_room", "studio"]
        assert row["deposit_invoice_id"] is not None
