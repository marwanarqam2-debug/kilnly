"""Bucket forecast: measured dip consumption projected to empty."""

from __future__ import annotations

import pytest
from helpers import ACTOR, make_store, seed_clay, seed_glaze, seed_member, seed_piece

from kilnly import buckets, pieces
from kilnly.errors import ValidationError
from kilnly.store import Store


def seeded(volume_ml: int = 8000) -> Store:
    store = make_store()
    seed_member(store)
    seed_clay(store)
    seed_glaze(store)
    buckets.add_bucket(
        store,
        ACTOR,
        code="B-TEN",
        glaze_ref="TENMOKU",
        capacity_ml=10000,
        volume_ml=volume_ml,
        target_sg=1.45,
        mixed_on="2026-03-01",
    )
    return store


def dip(store: Store, code: str, on: str = "2026-03-12") -> None:
    seed_piece(store, code=code, diameter_mm=200, height_mm=200)
    pieces.advance(store, ACTOR, code, "trim", on="2026-03-02")
    pieces.advance(store, ACTOR, code, "dry", on="2026-03-02")
    pieces.advance(store, ACTOR, code, "bisque", on="2026-03-10")
    buckets.dip_piece(store, ACTOR, "B-TEN", piece_ref=code, coats=2, on=on)


def test_no_recent_use_reports_no_date() -> None:
    store = seeded()
    rows = buckets.bucket_forecast(store, on="2026-03-20")
    assert len(rows) == 1
    assert rows[0]["verdict"] == "no_recent_use"
    assert rows[0]["empty_on"] is None
    assert rows[0]["top_up_ml"] == 2000


def test_forecast_projects_from_measured_dips() -> None:
    store = seeded(volume_ml=2000)
    for i in range(4):
        dip(store, f"P{i}")
    rows = buckets.bucket_forecast(store, on="2026-03-15", window_days=14)
    row = rows[0]
    assert row["dips_in_window"] == 4
    assert row["used_ml_in_window"] > 0
    assert row["ml_per_day"] > 0
    assert row["days_left"] is not None and row["days_left"] >= 0
    assert row["empty_on"] is not None
    assert row["dips_left"] is not None
    assert row["verdict"] in {"reorder", "watch", "ok"}


def test_dips_outside_window_do_not_count() -> None:
    store = seeded()
    dip(store, "P1", on="2026-03-12")
    rows = buckets.bucket_forecast(store, on="2026-06-01", window_days=28)
    assert rows[0]["verdict"] == "no_recent_use"


def test_window_is_validated() -> None:
    store = seeded()
    with pytest.raises(ValidationError, match="1-365"):
        buckets.bucket_forecast(store, on="2026-03-20", window_days=0)
    with pytest.raises(ValidationError, match="1-365"):
        buckets.bucket_forecast(store, on="2026-03-20", window_days=400)
