"""Shared test fixtures: an in-memory store and seeded records."""

from __future__ import annotations

from typing import Any

from kilnly import clays, members
from kilnly.store import Store

ACTOR = "tester"


def make_store() -> Store:
    return Store(":memory:")


def seed_member(store: Store, code: str = "M1", **overrides: Any) -> dict[str, Any]:
    fields: dict[str, Any] = {"name": "Maya Potter", "joined_on": "2026-01-05"}
    fields.update(overrides)
    return members.add_member(store, ACTOR, code=code, **fields)


def seed_clay(store: Store, code: str = "STONE6", **overrides: Any) -> dict[str, Any]:
    fields: dict[str, Any] = {
        "name": "Speckled stoneware",
        "cone_min": "5",
        "cone_max": "6",
        "shrinkage": 12.5,
        "absorption": 1.5,
        "grog": 5,
        "color": "buff",
        "price_cents_per_kg": 240,
    }
    fields.update(overrides)
    return clays.add_clay(store, ACTOR, code=code, **fields)
