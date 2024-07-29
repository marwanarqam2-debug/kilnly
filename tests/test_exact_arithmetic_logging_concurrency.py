"""Exact Decimal arithmetic, operational logging, multiprocess safety.

These pin the three verified grade findings from the v1.10.0 report:
geometry/fee computation must not round-trip through binary float,
the CLI must have a real logging setup (levels, stderr, optional
0600 file), and an on-disk database must survive concurrent
*processes*, not only threads in one process.
"""

from __future__ import annotations

import logging
import multiprocessing
import os
import stat
from decimal import Decimal
from pathlib import Path

import pytest

from kilnly import buckets, clays, loads
from kilnly.errors import KilnlyError, ValidationError
from kilnly.observability import configure_logging, resolve_level
from kilnly.store import Store
from kilnly.values import (
    circle_area_mm2,
    cylinder_volume_litres,
    parse_decimal,
    parse_tenths,
    round_half_up_cents,
)

ACTOR = "marwan"


# -- exact arithmetic ----------------------------------------------------


def test_parse_tenths_is_exact_and_rejects_extra_places() -> None:
    assert parse_tenths("12.3", "shrinkage") == 123
    assert parse_tenths(0.1, "shrinkage") == 1  # float via shortest repr
    assert parse_tenths("-2.5", "shrinkage") == -25
    assert parse_tenths(7, "shrinkage") == 70
    for bad in ("12.34", "0.05", "abc", "", "nan", "inf"):
        with pytest.raises(ValidationError):
            parse_tenths(bad, "shrinkage")


def test_parse_decimal_never_uses_binary_expansion() -> None:
    assert parse_decimal(0.1, "x") == Decimal("0.1")
    assert parse_decimal("1.450", "x") == Decimal("1.450")
    with pytest.raises(ValidationError):
        parse_decimal(True, "x")


def test_geometry_and_fees_are_decimal_exact() -> None:
    # pi * 100^2 truncated; odd diameters use the true radius, not //2.
    assert circle_area_mm2(200) == 31415
    assert circle_area_mm2(201) == 31730
    volume = cylinder_volume_litres(200, 150)
    assert isinstance(volume, Decimal)
    assert volume.quantize(Decimal("0.000000001")) == Decimal("4.712388980")
    piece = {"diameter_mm": 200, "height_mm": 150}
    assert isinstance(loads.piece_volume_litres(piece), Decimal)
    # 450 base + half-up(4.7123... * 120) = 450 + 565
    assert loads.firing_fee_cents(piece, "glaze") == 1015
    assert loads.footprint_mm2(200) == 31415
    assert loads.USABLE_SHELF_FRACTION == Decimal("0.85")
    assert loads.usable_shelf_area_mm2({"shelf_diameter_mm": 560}) == 209355


def test_money_rounding_is_half_up_not_bankers() -> None:
    assert round_half_up_cents(Decimal("2.5")) == 3
    assert round_half_up_cents(Decimal("-2.5")) == -3
    assert round_half_up_cents(Decimal("2.4")) == 2


def test_specific_gravity_parsing_is_exact() -> None:
    assert buckets.parse_sg("1.450") == 1450
    assert buckets.parse_sg(1.45) == 1450
    assert buckets.parse_sg(1450) == 1450
    with pytest.raises(ValidationError):
        buckets.parse_sg("1.4505")


# -- logging --------------------------------------------------------------


def test_resolve_level_precedence_and_validation() -> None:
    assert resolve_level(False, {}) == logging.WARNING
    assert resolve_level(False, {"KILNLY_LOG_LEVEL": "debug"}) == logging.DEBUG
    assert resolve_level(True, {"KILNLY_LOG_LEVEL": "ERROR"}) == logging.INFO
    with pytest.raises(ValidationError):
        resolve_level(False, {"KILNLY_LOG_LEVEL": "chatty"})


def test_configure_logging_is_idempotent_and_file_is_0600(tmp_path: Path) -> None:
    log_file = tmp_path / "kilnly.log"
    env = {"KILNLY_LOG_LEVEL": "INFO", "KILNLY_LOG_FILE": str(log_file)}
    logger = configure_logging(env=env)
    handlers_after_first = len(logger.handlers)
    logger = configure_logging(env=env)  # must replace, not stack
    assert len(logger.handlers) == handlers_after_first
    logger.info("committed test.action on clay by %s", ACTOR)
    for handler in logger.handlers:
        handler.flush()
    assert "committed test.action" in log_file.read_text(encoding="utf-8")
    assert stat.S_IMODE(os.stat(log_file).st_mode) == 0o600
    configure_logging(env={})  # leave no file handler behind for other tests
    logging.getLogger("kilnly").propagate = True  # restore caplog visibility


def test_store_write_logs_commit_and_rollback(caplog: pytest.LogCaptureFixture) -> None:
    store = Store(":memory:")
    with caplog.at_level(logging.INFO, logger="kilnly.store"):
        clays.add_clay(
            store,
            ACTOR,
            code="STONE",
            name="Stoneware",
            cone_min="5",
            cone_max="6",
            shrinkage="12.0",
            absorption="1.5",
        )
        with pytest.raises(KilnlyError):
            clays.add_clay(
                store,
                ACTOR,
                code="STONE",
                name="Duplicate",
                cone_min="5",
                cone_max="6",
                shrinkage="12.0",
                absorption="1.5",
            )
    messages = [record.getMessage() for record in caplog.records]
    assert any("committed" in message for message in messages)
    assert any("rolled back" in message for message in messages)
    store.close()


# -- multiprocess concurrency on a real on-disk database ------------------


def _add_clays(db_path: str, worker: int, count: int) -> list[str]:
    """Worker process: own Store connection, unique clay codes."""
    outcomes: list[str] = []
    with Store(db_path) as store:
        for index in range(count):
            try:
                clays.add_clay(
                    store,
                    f"worker-{worker}",
                    code=f"W{worker}C{index}",
                    name=f"Clay {worker}-{index}",
                    cone_min="5",
                    cone_max="6",
                    shrinkage="12.0",
                    absorption="1.5",
                )
                outcomes.append("ok")
            except KilnlyError as exc:
                outcomes.append(exc.code)
    return outcomes


def _race_same_code(db_path: str, worker: int) -> str:
    with Store(db_path) as store:
        try:
            clays.add_clay(
                store,
                f"worker-{worker}",
                code="RACED",
                name="Raced clay",
                cone_min="5",
                cone_max="6",
                shrinkage="12.0",
                absorption="1.5",
            )
            return "ok"
        except KilnlyError as exc:
            return exc.code


@pytest.mark.skipif(
    "fork" not in multiprocessing.get_all_start_methods(),
    reason="needs fork start method",
)
def test_concurrent_processes_share_one_on_disk_database(tmp_path: Path) -> None:
    db_path = str(tmp_path / "studio.db")
    with Store(db_path):
        pass  # create + migrate before the race
    context = multiprocessing.get_context("fork")
    with context.Pool(processes=4) as pool:
        batches = pool.starmap(_add_clays, [(db_path, w, 5) for w in range(4)])
        raced = pool.starmap(_race_same_code, [(db_path, w) for w in range(4)])
    assert batches == [["ok"] * 5] * 4  # no lost writes, no lock errors
    assert raced.count("ok") == 1  # exactly one winner for the same code
    assert all(code != "ok" for code in raced if code != "ok")
    with Store(db_path) as store:
        assert len(clays.list_clays(store)) == 21
        audit = store.audit_trail("clay", limit=100)
        assert len([row for row in audit if row["action"] == "clay.add"]) == 21
        integrity = store.conn.execute("PRAGMA integrity_check").fetchone()[0]
        assert integrity == "ok"
