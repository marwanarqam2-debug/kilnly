"""Shared value parsing and validation helpers.

Money is always integer USD cents. Percentages that need one decimal
place (shrinkage, absorption, recipe shares) are stored as integer
tenths of a percent so arithmetic stays exact. Geometry that feeds
packing or fees (disc areas, cylinder volumes) is computed with
Decimal pi, never binary float. Pyrometric cones are
stored as their label plus a rank: cone 022 is the coolest, cone 14
the hottest, and the labels are not sortable as text or numbers
(cone 06 fires cooler than cone 01, which fires cooler than cone 1).
"""

from __future__ import annotations

import re
from datetime import date, datetime, timezone
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from .errors import ValidationError

CONES: tuple[str, ...] = tuple(
    [f"0{n}" for n in range(22, 0, -1)] + [str(n) for n in range(1, 15)]
)
_CONE_RANK = {label: rank for rank, label in enumerate(CONES)}

_CODE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def cone_rank(label: str) -> int:
    """Rank of a cone label; higher rank means a hotter firing."""
    text = str(label).strip()
    if text not in _CONE_RANK:
        raise ValidationError(f"unknown cone {label!r}; expected one of 022..01, 1..14")
    return _CONE_RANK[text]


def cone_label(rank: int) -> str:
    if not 0 <= rank < len(CONES):
        raise ValidationError(f"cone rank out of range: {rank}")
    return CONES[rank]


def require_text(value: str, field: str) -> str:
    text = (value or "").strip()
    if not text:
        raise ValidationError(f"{field} must not be empty")
    return text


def require_code(value: str, field: str = "code") -> str:
    text = require_text(value, field)
    if not _CODE_RE.match(text):
        raise ValidationError(
            f"{field} must use letters, digits, '-' or '_' and start"
            " with a letter or digit"
        )
    return text


def optional_email(value: str) -> str:
    text = (value or "").strip()
    if text and not _EMAIL_RE.match(text):
        raise ValidationError(f"invalid email address: {value!r}")
    return text


def parse_date(value: str | date, field: str = "date") -> date:
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value).strip())
    except ValueError:
        raise ValidationError(
            f"{field} must be an ISO date (YYYY-MM-DD): {value!r}"
        ) from None


def parse_money(value: str | int, field: str = "amount") -> int:
    """Parse a dollar amount like '12', '12.5' or '12.50' into cents."""
    if isinstance(value, int):
        return value
    text = str(value).strip().removeprefix("$")
    match = re.fullmatch(r"(-?)(\d+)(?:\.(\d{1,2}))?", text)
    if not match:
        raise ValidationError(f"{field} must be a dollar amount: {value!r}")
    sign, dollars, cents = match.groups()
    total = int(dollars) * 100 + int((cents or "0").ljust(2, "0"))
    return -total if sign else total


def format_money(cents: int) -> str:
    sign = "-" if cents < 0 else ""
    cents = abs(cents)
    return f"{sign}${cents // 100}.{cents % 100:02d}"


# Pi to 35 significant digits: geometry that feeds packing decisions
# and firing fees is computed with Decimal, never binary float, so a
# fee or a shelf-fit verdict is identical on every platform and run.
PI = Decimal("3.14159265358979323846264338327950288")


def parse_decimal(value: str | float | int | Decimal, field: str) -> Decimal:
    """Parse a decimal exactly; floats go through their shortest repr.

    Binary floats are never used in arithmetic: a float argument is
    converted via ``str()`` (12.3 -> Decimal("12.3"), not the binary
    expansion), and strings are parsed digit for digit.
    """
    if isinstance(value, bool):
        raise ValidationError(f"{field} must be a number: {value!r}")
    try:
        number = value if isinstance(value, Decimal) else Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        raise ValidationError(f"{field} must be a number: {value!r}") from None
    if not number.is_finite():
        raise ValidationError(f"{field} must be a number: {value!r}")
    return number


def parse_tenths(value: str | float | int, field: str) -> int:
    """Parse a one-decimal percentage into integer tenths of a percent."""
    number = parse_decimal(value, field)
    scaled = number * 10
    if scaled != scaled.to_integral_value():
        raise ValidationError(f"{field} allows at most one decimal place")
    return int(scaled)


def circle_area_mm2(diameter_mm: int) -> int:
    """Exact disc area for a diameter, truncated to whole mm2."""
    diameter = Decimal(int(diameter_mm))
    return int(PI * diameter * diameter / 4)


def cylinder_volume_litres(diameter_mm: int, height_mm: int) -> Decimal:
    """Bounding-cylinder volume in litres, exact Decimal arithmetic."""
    diameter = Decimal(int(diameter_mm))
    return PI * diameter * diameter * Decimal(int(height_mm)) / Decimal(4_000_000)


def round_half_up_cents(amount: Decimal) -> int:
    """Round a Decimal cent amount to whole cents, halves away from zero.

    Money rounding is stated once, here, instead of inheriting
    float ``round()`` banker's rounding at each call site.
    """
    return int(amount.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def format_tenths(tenths: int) -> str:
    return f"{tenths // 10}.{abs(tenths) % 10}%"


def require_choice(value: str, choices: tuple[str, ...], field: str) -> str:
    text = require_text(value, field).lower()
    if text not in choices:
        raise ValidationError(f"{field} must be one of {', '.join(choices)}: {value!r}")
    return text


def require_range(value: int, low: int, high: int, field: str) -> int:
    if not low <= value <= high:
        raise ValidationError(f"{field} must be between {low} and {high}")
    return value


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def parse_time(value: str, field: str = "time") -> int:
    """Parse 'HH:MM' into minutes after midnight."""
    match = re.fullmatch(r"(\d{1,2}):(\d{2})", str(value).strip())
    if not match:
        raise ValidationError(f"{field} must be HH:MM: {value!r}")
    hours, minutes = int(match.group(1)), int(match.group(2))
    if hours > 23 or minutes > 59:
        raise ValidationError(f"{field} is not a valid time: {value!r}")
    return hours * 60 + minutes


def format_time(minutes: int) -> str:
    if not 0 <= minutes <= 24 * 60:
        raise ValidationError(f"minutes out of range: {minutes}")
    return f"{minutes // 60:02d}:{minutes % 60:02d}"
