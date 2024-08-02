"""Wild clay: permission, processing yield, test bars and approval."""

from __future__ import annotations

import pytest
from helpers import ACTOR, make_store, seed_member

from kilnly import wildclay
from kilnly.cli import main
from kilnly.errors import ConflictError, NotFoundError, TransitionError, ValidationError
from kilnly.store import Store


def seeded() -> Store:
    store = make_store()
    seed_member(store, "M1", name="Maya")
    return store


def add(store: Store, code: str = "W1", **kw: object) -> dict:
    fields: dict[str, object] = {
        "source_name": "Riverbank cut",
        "collector_ref": "M1",
        "collected_on": "2026-03-01",
        "permission_expires_on": "2026-06-01",
        "raw_tenths_kg": 1000,
    }
    fields.update(kw)
    return wildclay.add_batch(store, ACTOR, code=code, **fields)  # type: ignore[arg-type]


def processed(store: Store, code: str = "W1") -> None:
    wildclay.record_step(
        store,
        ACTOR,
        code,
        step="soak",
        on="2026-03-03",
        input_tenths_kg=1000,
        output_tenths_kg=950,
    )
    wildclay.record_step(
        store,
        ACTOR,
        code,
        step="levigate",
        on="2026-03-05",
        input_tenths_kg=950,
        output_tenths_kg=800,
    )
    wildclay.record_step(
        store,
        ACTOR,
        code,
        step="sieve",
        on="2026-03-06",
        input_tenths_kg=800,
        output_tenths_kg=700,
        mesh=60,
    )
    wildclay.record_step(
        store,
        ACTOR,
        code,
        step="dry",
        on="2026-03-10",
        input_tenths_kg=700,
        output_tenths_kg=650,
    )
    wildclay.record_step(
        store,
        ACTOR,
        code,
        step="wedge",
        on="2026-03-11",
        input_tenths_kg=650,
        output_tenths_kg=640,
    )


def test_registration_permission() -> None:
    store = seeded()
    with pytest.raises(ValidationError, match="permission expired"):
        add(store, collected_on="2026-07-01")
    batch = add(store)
    assert batch["status"] == "collected"
    assert batch["yield_pct"] is None
    with pytest.raises(ConflictError, match="already exists"):
        add(store)
    with pytest.raises(NotFoundError):
        wildclay.get_batch(store, "NOPE")


def test_processing_rules_and_yield() -> None:
    store = seeded()
    add(store)
    with pytest.raises(ValidationError, match="starts with soaking"):
        wildclay.record_step(
            store,
            ACTOR,
            "W1",
            step="sieve",
            on="2026-03-03",
            input_tenths_kg=1000,
            output_tenths_kg=900,
            mesh=60,
        )
    with pytest.raises(ValidationError, match="cannot create clay"):
        wildclay.record_step(
            store,
            ACTOR,
            "W1",
            step="soak",
            on="2026-03-03",
            input_tenths_kg=900,
            output_tenths_kg=950,
        )
    processed(store)
    batch = wildclay.get_batch(store, "W1")
    assert batch["status"] == "testing"
    assert batch["processed_tenths_kg"] == 640
    assert batch["yield_pct"] == 64
    with pytest.raises(TransitionError, match="steps are closed"):
        wildclay.record_step(
            store,
            ACTOR,
            "W1",
            step="wedge",
            on="2026-03-12",
            input_tenths_kg=640,
            output_tenths_kg=640,
        )


def test_approval_gates_and_draws() -> None:
    store = seeded()
    add(store)
    processed(store)
    with pytest.raises(ValidationError, match="screen has not passed"):
        wildclay.approve_batch(store, ACTOR, "W1")
    wildclay.record_screen(store, ACTOR, "W1", result="passed")
    bar = wildclay.record_test(
        store,
        ACTOR,
        "W1",
        cone="6",
        shrinkage_tenths=120,
        absorption_tenths=30,
        on="2026-03-20",
    )
    assert bar["passing"] is True
    with pytest.raises(ValidationError, match="two different cones"):
        wildclay.approve_batch(store, ACTOR, "W1")
    wildclay.record_test(
        store,
        ACTOR,
        "W1",
        cone="10",
        shrinkage_tenths=140,
        absorption_tenths=10,
        bloated=True,
        on="2026-03-20",
    )
    approved = wildclay.approve_batch(store, ACTOR, "W1")
    assert approved["status"] == "approved"
    assert approved["available_tenths_kg"] == 640
    with pytest.raises(ValidationError, match="available"):
        wildclay.draw_clay(
            store,
            ACTOR,
            "W1",
            member_ref="M1",
            amount_tenths_kg=641,
            on="2026-03-21",
        )
    draw = wildclay.draw_clay(
        store,
        ACTOR,
        "W1",
        member_ref="M1",
        amount_tenths_kg=640,
        on="2026-03-21",
        purpose="test tiles",
    )
    assert draw["available_tenths_kg"] == 0
    assert wildclay.get_batch(store, "W1")["status"] == "exhausted"
    history = wildclay.batch_history(store, "W1")
    assert len(history["steps"]) == 5
    assert len(history["tests"]) == 2
    report = wildclay.wildclay_report(store)
    assert report["batches"][0]["yield_pct"] == 64


def test_reject_attention_summary() -> None:
    store = seeded()
    add(store)
    attention = wildclay.wildclay_attention(store, on="2026-06-01")
    assert attention[0]["reasons"] == ["stuck_processing"]
    rejected = wildclay.reject_batch(
        store, ACTOR, "W1", reason="mostly sand, no plasticity"
    )
    assert rejected["status"] == "rejected"
    summary = wildclay.wildclay_summary(store, on="2026-06-01")
    assert summary["by_status"] == {"rejected": 1}
    assert summary["attention"] == []


def test_wildclay_cli(tmp_path) -> None:  # type: ignore[no-untyped-def]
    db = str(tmp_path / "wild.db")
    base = ["--db", db, "--actor", "tester"]
    assert main(base + ["init"]) == 0
    assert main(base + ["member", "add", "M1", "--name", "Maya"]) == 0
    assert (
        main(
            base
            + [
                "wildclay",
                "add",
                "W1",
                "--source",
                "Riverbank",
                "--collector",
                "M1",
                "--on",
                "2026-03-01",
                "--permission-expires",
                "2026-06-01",
                "--raw-tenths-kg",
                "1000",
            ]
        )
        == 0
    )
    assert main(["--db", db, "wildclay", "show", "W1"]) == 0
    assert main(["--db", db, "wildclay", "list"]) == 0
    assert main(["--db", db, "wildclay", "history", "W1"]) == 0
    assert main(["--db", db, "wildclay", "attention", "--on", "2026-06-01"]) == 0
    assert main(["--db", db, "wildclay", "report"]) == 0
    assert main(["--db", db, "wildclay", "summary", "--on", "2026-06-01"]) == 0
