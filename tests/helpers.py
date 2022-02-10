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


def seed_glaze(store: Store, code: str = "TENMOKU", **overrides: Any) -> dict[str, Any]:
    """An active cone-6 glaze whose recipe sums to exactly 100.0%."""
    from kilnly import glazes

    fields: dict[str, Any] = {
        "name": "Tenmoku",
        "cone_min": "5",
        "cone_max": "6",
        "finish": "gloss",
        "food_safe": True,
    }
    fields.update(overrides)
    glazes.add_glaze(store, ACTOR, code=code, **fields)
    for material, pct, role in (
        ("potash feldspar", 45, "flux"),
        ("silica", 30, "base"),
        ("whiting", 15, "flux"),
        ("red iron oxide", 10, "colorant"),
    ):
        glazes.add_ingredient(store, ACTOR, code, material=material, pct=pct, role=role)
    return glazes.activate_glaze(store, ACTOR, code)


def seed_piece(store: Store, code: str = "P1", **overrides: Any) -> dict[str, Any]:
    from kilnly import pieces

    fields: dict[str, Any] = {
        "member_ref": "M1",
        "clay_ref": "STONE6",
        "form": "mug",
        "thickness_mm": 6,
        "height_mm": 95,
        "diameter_mm": 85,
        "weight_grams": 350,
        "food_ware": True,
        "thrown_on": "2026-03-01",
    }
    fields.update(overrides)
    return pieces.add_piece(store, ACTOR, code=code, **fields)
