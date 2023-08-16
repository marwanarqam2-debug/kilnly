"""Element health: drift bands, task opening, gating, replacement."""

from __future__ import annotations

import pytest
from helpers import (
    ACTOR,
    make_store,
    seed_bisque_schedule,
    seed_clay,
    seed_drying_piece,
    seed_kiln,
    seed_member,
)

from kilnly import elements, firings, kilns, loads, maintenance
from kilnly.cli import main
from kilnly.errors import ConflictError, NotFoundError, TransitionError, ValidationError
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store)
    seed_clay(store)
    seed_kiln(store)  # K1 electric
    kilns.add_kiln(
        store,
        ACTOR,
        code="G1",
        name="Gas kiln",
        fuel="gas",
        capacity_litres=200,
        max_cone="10",
    )
    return store


def zone(store: Store, code: str = "K1-Z1", zone_no: int = 1, **kw: object) -> dict:
    fields: dict = {
        "kiln_ref": "K1",
        "zone_no": zone_no,
        "baseline_milliohms": 12000,
        "installed_on": "2026-01-01",
    }
    fields.update(kw)
    return elements.add_zone(store, ACTOR, code=code, **fields)


def test_zone_registration_rules() -> None:
    store = seeded()
    row = zone(store)
    assert row["health"] == "no_readings"
    assert row["predicted_firings_remaining"] == 150
    with pytest.raises(ConflictError, match="already has element"):
        zone(store, code="K1-Z1B")
    with pytest.raises(ValidationError, match="only electric"):
        elements.add_zone(
            store,
            ACTOR,
            code="G1-Z1",
            kiln_ref="G1",
            zone_no=1,
            baseline_milliohms=12000,
        )
    with pytest.raises(ValidationError, match="baseline"):
        zone(store, code="X", zone_no=2, baseline_milliohms=0)
    with pytest.raises(ValidationError, match="zone number"):
        zone(store, code="X", zone_no=99)
    with pytest.raises(ConflictError, match="already exists"):
        zone(store, code="K1-Z1", zone_no=2)
    assert len(elements.list_zones(store, kiln_ref="K1")) == 1
    with pytest.raises(NotFoundError, match="not found"):
        elements.get_zone(store, "NOPE")


def test_drift_bands_and_task_opening() -> None:
    store = seeded()
    zone(store)
    row = elements.record_reading(
        store, ACTOR, "K1-Z1", resistance_milliohms=12360, on="2026-02-01"
    )
    assert row["drift_tenths"] == 30 and row["health"] == "ok"
    assert row["maintenance_task_code"] == ""
    row = elements.record_reading(
        store, ACTOR, "K1-Z1", resistance_milliohms=12720, on="2026-03-01"
    )
    assert row["health"] == "watch"  # 6% drift
    row = elements.record_reading(
        store, ACTOR, "K1-Z1", resistance_milliohms=13320, on="2026-04-01"
    )
    assert row["health"] == "replace_due"  # 11%
    assert row["maintenance_task_code"] == "ELM-K1-Z1-2026-04-01"
    task = maintenance.get_task(store, row["maintenance_task_code"])
    assert task["target_kind"] == "kiln" and task["kind"] == "repair"
    # Staying above the line does not open a second task.
    row = elements.record_reading(
        store, ACTOR, "K1-Z1", resistance_milliohms=13440, on="2026-04-15"
    )
    assert row["maintenance_task_code"] == ""
    assert len(maintenance.list_tasks(store, target_ref="K1")) == 1
    row = elements.record_reading(
        store, ACTOR, "K1-Z1", resistance_milliohms=13920, on="2026-05-01"
    )
    assert row["health"] == "critical"  # 16%
    with pytest.raises(ValidationError, match="backwards"):
        elements.record_reading(
            store, ACTOR, "K1-Z1", resistance_milliohms=13000, on="2026-04-01"
        )
    with pytest.raises(ValidationError, match="negative"):
        elements.record_reading(store, ACTOR, "K1-Z1", resistance_milliohms=-5)


def test_open_circuit_failure_and_replacement() -> None:
    store = seeded()
    zone(store)
    row = elements.record_reading(
        store, ACTOR, "K1-Z1", resistance_milliohms=0, on="2026-03-01"
    )
    assert row["status"] == "failed" and row["health"] == "failed"
    assert row["maintenance_task_code"].startswith("ELM-K1-Z1-")
    with pytest.raises(TransitionError, match="failed open-circuit"):
        elements.record_reading(
            store, ACTOR, "K1-Z1", resistance_milliohms=12000, on="2026-03-02"
        )
    new = elements.replace_zone(
        store,
        ACTOR,
        "K1-Z1",
        new_code="K1-Z1-2026",
        baseline_milliohms=11800,
        on="2026-03-05",
        cost_cents=14500,
    )
    assert new["replaced_code"] == "K1-Z1"
    assert new["health"] == "no_readings"
    old = elements.get_zone(store, "K1-Z1")
    assert old["status"] == "replaced"
    assert old["replacement_cost_cents"] == 14500
    assert len(old["readings"]) == 1  # history kept
    with pytest.raises(TransitionError, match="already replaced"):
        elements.replace_zone(
            store, ACTOR, "K1-Z1", new_code="K1-Z1-X", baseline_milliohms=11800
        )
    with pytest.raises(TransitionError, match="read its successor"):
        elements.record_reading(
            store, ACTOR, "K1-Z1", resistance_milliohms=12000, on="2026-03-06"
        )
    summary = elements.element_summary(store)
    assert summary["replacements"] == 1
    assert summary["replacement_cost_cents"] == 14500
    assert summary["blocking_kilns"] == []


def test_critical_zone_blocks_load_ready_and_firing() -> None:
    store = seeded()
    seed_bisque_schedule(store)
    zone(store)
    seed_drying_piece(store, code="P1")
    loads.add_load(store, ACTOR, code="L1", kiln_ref="K1", schedule_ref="BISQUE04")
    loads.add_piece(store, ACTOR, "L1", piece_ref="P1", on="2026-03-06")
    # Watch-level drift warns but does not block.
    elements.record_reading(
        store, ACTOR, "K1-Z1", resistance_milliohms=12720, on="2026-03-01"
    )
    loads.mark_ready(store, ACTOR, "L1")
    # Critical drift after readying blocks the firing itself.
    elements.record_reading(
        store, ACTOR, "K1-Z1", resistance_milliohms=14000, on="2026-03-06"
    )
    with pytest.raises(TransitionError, match="element health blocks firing"):
        firings.start_firing(
            store, ACTOR, code="F1", load_ref="L1", started_on="2026-03-07"
        )
    # A second load cannot even be readied on this kiln.
    seed_drying_piece(store, code="P2")
    loads.add_load(store, ACTOR, code="L2", kiln_ref="K1", schedule_ref="BISQUE04")
    loads.add_piece(store, ACTOR, "L2", piece_ref="P2", on="2026-03-06")
    with pytest.raises(TransitionError, match="element health blocks firing"):
        loads.mark_ready(store, ACTOR, "L2")
    # Replacement clears the gate.
    elements.replace_zone(
        store,
        ACTOR,
        "K1-Z1",
        new_code="K1-Z1-NEW",
        baseline_milliohms=12000,
        on="2026-03-07",
    )
    loads.mark_ready(store, ACTOR, "L2")
    firing = firings.start_firing(
        store, ACTOR, code="F2", load_ref="L2", started_on="2026-03-08"
    )
    assert firing["status"] == "firing"


def test_balance_due_and_prediction() -> None:
    store = seeded()
    seed_bisque_schedule(store)
    zone(store, code="K1-Z1", zone_no=1, rated_firings=10)
    zone(store, code="K1-Z2", zone_no=2, baseline_milliohms=10000)
    elements.record_reading(
        store, ACTOR, "K1-Z1", resistance_milliohms=12120, on="2026-02-01"
    )
    elements.record_reading(
        store, ACTOR, "K1-Z2", resistance_milliohms=10900, on="2026-02-01"
    )
    balance = elements.kiln_balance(store, "K1")
    assert balance["drift_spread_tenths"] == 80  # 1% vs 9%
    assert balance["balanced"] is False
    assert any("unevenly" in w for w in balance["warnings"])
    due = elements.due_report(store, within_firings=20)
    codes = [z["code"] for z in due]
    assert "K1-Z2" in codes  # watch
    assert "K1-Z1" in codes  # rated life nearly spent (10 rated, 0 fired)
    # Reading tied to a firing of another kiln is refused.
    seed_drying_piece(store, code="P1")
    loads.add_load(store, ACTOR, code="L1", kiln_ref="K1", schedule_ref="BISQUE04")
    loads.add_piece(store, ACTOR, "L1", piece_ref="P1", on="2026-03-06")
    loads.mark_ready(store, ACTOR, "L1")
    firings.start_firing(
        store, ACTOR, code="F1", load_ref="L1", started_on="2026-03-07"
    )
    firings.begin_cooling(store, ACTOR, "F1")
    firings.complete_firing(
        store, ACTOR, "F1", witness_cone="04", peak_c=1060, finished_on="2026-03-08"
    )
    row = elements.record_reading(
        store,
        ACTOR,
        "K1-Z1",
        resistance_milliohms=12240,
        on="2026-03-09",
        firing_ref="F1",
    )
    assert row["firings_since_install"] == 1
    assert row["readings"][-1]["firing_code"] == "F1"
    with pytest.raises(NotFoundError, match="firing not found"):
        elements.record_reading(
            store,
            ACTOR,
            "K1-Z1",
            resistance_milliohms=12240,
            on="2026-03-10",
            firing_ref="NOPE",
        )


def test_cli_element_lifecycle(tmp_path, capsys) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "studio.db")
    base = ["--db", db, "--actor", "front-desk"]

    def run(*argv: str) -> str:
        assert main([*base, *argv]) == 0
        return capsys.readouterr().out

    run("init")
    run("kiln", "add", "K1", "--name", "Main electric", "--power-watts", "7000")
    out = run(
        "element",
        "add",
        "K1-Z1",
        "--kiln",
        "K1",
        "--zone",
        "1",
        "--baseline",
        "12000",
        "--on",
        "2026-01-01",
    )
    assert "K1-Z1" in out
    run(
        "element",
        "add",
        "K1-Z2",
        "--kiln",
        "K1",
        "--zone",
        "2",
        "--baseline",
        "12000",
        "--on",
        "2026-01-01",
    )
    assert "K1-Z1" in run("element", "list", "--kiln", "K1")
    assert "no readings" in run("element", "show", "K1-Z1")
    out = run(
        "element", "reading", "K1-Z1", "--resistance", "13320", "--on", "2026-04-01"
    )
    assert "replace_due" in out and "ELM-K1-Z1-2026-04-01" in out
    run("element", "reading", "K1-Z2", "--resistance", "12120", "--on", "2026-04-01")
    assert "UNEVEN" in run("element", "balance", "K1")
    assert "K1-Z1" in run("element", "due")
    out = run(
        "element",
        "replace",
        "K1-Z1",
        "--new-code",
        "K1-Z1-NEW",
        "--baseline",
        "11800",
        "--cost",
        "145.00",
        "--on",
        "2026-04-05",
    )
    assert "replaces K1-Z1" in out
    assert "elements:" in run("element", "summary")
    assert main(["--db", db, "--json", "element", "summary"]) == 0
    assert '"live_zones"' in capsys.readouterr().out
