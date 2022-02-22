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


def seed_kiln(store: Store, code: str = "K1", **overrides: Any) -> dict[str, Any]:
    from kilnly import kilns

    fields: dict[str, Any] = {
        "name": "Main electric",
        "fuel": "electric",
        "capacity_litres": 140,
        "max_cone": "10",
        "shelf_count": 4,
        "shelf_diameter_mm": 500,
        "chamber_height_mm": 650,
        "power_watts": 7000,
        "installed_on": "2025-06-01",
    }
    fields.update(overrides)
    return kilns.add_kiln(store, ACTOR, code=code, **fields)


def seed_schedule(
    store: Store, code: str = "GLAZE6", **overrides: Any
) -> dict[str, Any]:
    """An active cone-6 glaze schedule with a candling segment."""
    from kilnly import schedules

    fields: dict[str, Any] = {
        "name": "Cone 6 glaze",
        "target_cone": "6",
        "kind": "glaze",
    }
    fields.update(overrides)
    schedules.add_schedule(store, ACTOR, code=code, **fields)
    schedules.add_segment(
        store, ACTOR, code, ramp_c_per_hour=80, target_c=120, hold_minutes=30
    )
    schedules.add_segment(store, ACTOR, code, ramp_c_per_hour=150, target_c=1000)
    schedules.add_segment(
        store, ACTOR, code, ramp_c_per_hour=60, target_c=1222, hold_minutes=15
    )
    return schedules.activate_schedule(store, ACTOR, code)


def seed_bisque_schedule(
    store: Store, code: str = "BISQUE04", **overrides: Any
) -> dict[str, Any]:
    """An active cone-04 bisque schedule."""
    from kilnly import schedules

    fields: dict[str, Any] = {
        "name": "Cone 04 bisque",
        "target_cone": "04",
        "kind": "bisque",
    }
    fields.update(overrides)
    schedules.add_schedule(store, ACTOR, code=code, **fields)
    schedules.add_segment(
        store, ACTOR, code, ramp_c_per_hour=80, target_c=120, hold_minutes=30
    )
    schedules.add_segment(store, ACTOR, code, ramp_c_per_hour=150, target_c=900)
    schedules.add_segment(
        store, ACTOR, code, ramp_c_per_hour=60, target_c=1060, hold_minutes=10
    )
    return schedules.activate_schedule(store, ACTOR, code)


def seed_drying_piece(
    store: Store, code: str = "P1", **overrides: Any
) -> dict[str, Any]:
    """A piece thrown 2026-03-01 and put to dry the next day."""
    from kilnly import pieces

    seed_piece(store, code=code, **overrides)
    pieces.advance(store, ACTOR, code, "trim", on="2026-03-02")
    return pieces.advance(store, ACTOR, code, "dry", on="2026-03-02")


def seed_glazed_piece(
    store: Store, code: str = "P1", **overrides: Any
) -> dict[str, Any]:
    """A piece taken through drying and bisque to glazed."""
    from kilnly import pieces

    seed_drying_piece(store, code=code, **overrides)
    pieces.advance(store, ACTOR, code, "bisque", on="2026-03-10")
    return pieces.advance(
        store, ACTOR, code, "glaze", glaze_ref="TENMOKU", on="2026-03-11"
    )
