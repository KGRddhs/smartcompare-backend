"""The product key and the variant key of a reading, and the join value of a code.

A key part holds letters, digits and ``. + : _ -``; the bar stands only between parts.
A key comes apart by its count of parts, never by one split from the right.
"""

from __future__ import annotations

import re
from typing import Any, FrozenSet, Optional, Tuple

from .readers import Reading

#: the axes of a variant key, in their order
AXES = {
    "makeup": ("shade", "size", "spf", "pack"),
    "skincare": ("size", "strength", "spf", "shade", "pack"),
}
#: a listing held for these alone still names its product
SOFT_HOLDS = ("size_not_read", "shade_not_read", "spf_not_read")
#: the name of a product that has no word of its own
NO_WORDS = "_base"

_OUTSIDE = re.compile(r"[^\w.+:-]")
_STRENGTH = r"\w+_\d+(?:\.\d+)?pct"
#: how a value of each axis is written
_VALUES = {
    "shade": re.compile(r"[cn]:[\w.+:-]+"),
    "size": re.compile(r"\d+(?:\.\d+)?(?:ml|g|floz|oz_wt|pcs)"),
    "strength": re.compile(_STRENGTH + r"(?:\+" + _STRENGTH + ")*"),
    "spf": re.compile(r"spf\d{1,3}\+?"),
    "pack": re.compile("retail|refill"),
}

ProductParts = Tuple[str, str, FrozenSet[str], str]


def key_part(text: str) -> str:
    """The text with every character that may not stand in a key made a hyphen."""
    return _OUTSIDE.sub("-", text) or "-"


def rough_key(reading: Reading) -> str:
    """The product key of a reading that is held for a missing axis at most, else ""."""
    if any(hold not in SOFT_HOLDS for hold in reading.holds):
        return ""
    name = "-".join(reading.tokens) or NO_WORDS
    parts = (reading.category, reading.brand_axis, name, reading.form)
    return "|".join(key_part(part) for part in parts)


def product_key(reading: Reading) -> Optional[str]:
    """``<category>|<house>|<words>|<form>``; None for a reading with any hold."""
    return None if reading.holds else rough_key(reading)


def variant_key(reading: Reading) -> Optional[str]:
    """The product key and the axes in their order; None for a reading with any hold."""
    if reading.holds:
        return None
    values = [key_part(getattr(reading, axis)) for axis in AXES[reading.category]]
    return "|".join([rough_key(reading), *values])


def split_product_key(key: Any) -> Optional[ProductParts]:
    """Category, house, set of words and form; None when it is no product key."""
    parts = key.split("|") if isinstance(key, str) else []
    if len(parts) != 4 or parts[0] not in AXES or not all(parts):
        return None
    words = frozenset() if parts[2] == NO_WORDS else frozenset(parts[2].split("-"))
    return parts[0], parts[1], words, parts[3]


def split_variant_key(key: Any) -> Optional[Tuple[str, Tuple[Tuple[str, str], ...]]]:
    """The product key and ``((axis, value), ...)``; None when it is no variant key."""
    parts = key.split("|") if isinstance(key, str) else [""]
    names = AXES.get(parts[0], ())
    if not names or len(parts) != 4 + len(names) or not all(parts):
        return None
    axes = tuple(zip(names, parts[4:]))
    for axis, value in axes:
        if value not in ("none", "unread") and not _VALUES[axis].fullmatch(value):
            return None
    return "|".join(parts[:4]), axes


def is_placeholder(code: Any) -> bool:
    """True for a run of one digit: a shop's stand-in, not a code."""
    if not isinstance(code, str) or not (code.isascii() and code.isdigit()):
        return False
    return len(code) > 1 and len(set(code)) == 1


def value_join(code: Any) -> Optional[str]:
    """A code of 8, 12, 13 or 14 ASCII digits with a good check digit, as 14 digits;
    None for anything else and for a placeholder."""
    if not isinstance(code, str) or len(code) not in (8, 12, 13, 14):
        return None
    if not (code.isascii() and code.isdigit()) or is_placeholder(code):
        return None
    total = 0
    for place, digit in enumerate(reversed(code[:-1])):
        total += int(digit) * (3 if place % 2 == 0 else 1)
    return code.zfill(14) if (10 - total % 10) % 10 == int(code[-1]) else None
