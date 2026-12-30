"""The product key and the variant key of a reading, and the join value of a code.

A key part holds letters, digits and ``. + : _ -``; the bar stands only between parts.
A key comes apart by its count of parts, never by one split from the right.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import Any, FrozenSet, Iterable, Optional, Set, Tuple

from .lists import NAMED_HOLDS, Rules, rules_for
from .readers import Reading

#: the axes of a variant key, in their order
AXES = {
    "makeup": ("shade", "size", "spf", "pack"),
    "skincare": ("size", "strength", "spf", "shade", "pack"),
}
#: the name of a product that has no word of its own
NO_WORDS = "_base"
#: what an axis holds when it holds no value
NO_VALUE = ("", "none", "unread")
#: how the area stands among the words of a name
AREA = "area:"

_OUTSIDE = re.compile(r"[^\w.+:-]")
#: several words that are one word of the name, "eye_pencil" or "no_talc"; "oil_free"
#: is none of them
_PHRASE = re.compile(r"[^\W\d_]+(?:_[^\W_]+)+(?<!_free)")
#: how a code of 13 digits begins that names no one product everywhere, by the table
#: "GS1 Company Prefix" of the standards body: numbers for use inside one company
#: (0000000, 04) or one region (02, 2), for examples (952), serials (977), books (978,
#: 979), refund receipts (980) and coupons (981 to 983, 99)
_RESTRICTED = re.compile("0{7}|0[24]|2|952|97[789]|98[0-3]|99")
_STRENGTH = r"\w+_\d+(?:\.\d+)?pct"
#: how a value of each axis is written
_VALUES = {
    "shade": re.compile(r"[cn]:[\w.+:-]+"),
    "size": re.compile(r"\d+(?:\.\d+)?(?:ml|g|floz|oz_wt|pcs|sheets|patches)"),
    "strength": re.compile(_STRENGTH + r"(?:\+" + _STRENGTH + ")*"),
    "spf": re.compile(r"spf\d{1,3}\+?(?::pa\+{1,4})?(?::[a-z_]+)*"),
    "pack": re.compile("retail|refill|mini|travel"),
}

ProductParts = Tuple[str, str, FrozenSet[str], str]


def key_part(text: str) -> str:
    """The text with every character that may not stand in a key made a hyphen."""
    return _OUTSIDE.sub("-", text) or "-"


def rough_key(reading: Reading) -> str:
    """The product key of a reading that is held for a missing axis or for its one form
    word at most, else ""."""
    if any(hold not in NAMED_HOLDS for hold in reading.holds):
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


def spoken_key(reading: Reading) -> str:
    """The variant key that a reading has or, held for its one form word alone, would
    have: in a run it counts for the others. Empty for a reading with another hold."""
    if reading.holds == NAMED_HOLDS[-1:]:
        reading = replace(reading, holds=())
    return variant_key(reading) or ""


def split_product_key(key: Any) -> Optional[ProductParts]:
    """Category, house, set of words and form; None when it is no product key, also when
    an empty word stands in the name: no reading gives such a key."""
    parts = key.split("|") if isinstance(key, str) else []
    if len(parts) != 4 or parts[0] not in AXES or not all(parts):
        return None
    words = frozenset() if parts[2] == NO_WORDS else frozenset(parts[2].split("-"))
    return None if "" in words else (parts[0], parts[1], words, parts[3])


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
    product = "|".join(parts[:4])
    return (product, axes) if split_product_key(product) else None


def uva_mark(rules: Rules, key: Any) -> str:
    """The UVA marks of a variant key as ``Reading.uva`` has them: "pa+++", "none" on a
    form that never has an SPF, "unread" when the key shows none; empty for a text that
    is no variant key of a form of the rules."""
    parts = split_variant_key(key)
    if parts is None:
        return ""
    category, _, _, form = parts[0].split("|")
    if form not in rules_for(rules, category).forms:
        return ""
    spf = dict(parts[1])["spf"]
    return "none" if spf == "none" else spf.partition(":")[2] or "unread"


# ---------------------------------------------------------------------------
# two names, and two values of one axis
# ---------------------------------------------------------------------------


def area_of(words: Iterable[str]) -> str:
    """The area among the words of a name, empty when it names none."""
    return next((word for word in words if word.startswith(AREA)), "")


@dataclass(frozen=True)
class Name:
    """The words of a name, made ready to be compared: ``words`` as the key has them,
    the ``area`` among them, and ``parts``, the single words without the area."""

    words: FrozenSet[str]
    area: str
    parts: FrozenSet[str]


def name_of(words: Iterable[str], claims: Iterable[str]) -> Name:
    """The name of these words. ``claims``: what the lists know to be absent, as in
    "oil_free", which is one word; any other "talc_free" is read as its two words."""
    words, known, opened = frozenset(words), {*claims}, []
    for word in words:
        absent = word[: -len("_free")] if word.endswith("_free") else ""
        opened += [absent, "free"] if absent and absent not in known else [word]
    return Name(words, area_of(words), frozenset(_spread(opened)))


def _spread(words: Iterable[str]) -> Set[str]:
    """The words without the area; a plus, and each word of several that are one, as
    words of their own."""
    out = set()
    for word in words:
        if not word.startswith(AREA):
            bare = word.rstrip("+")
            out.update(["plus"] if bare != word else [])
            out.update(bare.split("_") if _PHRASE.fullmatch(bare) else [bare])
    return out - {""}


def names_meet(one: Name, other: Name) -> str:
    """How two names stand to each other: ``same`` for equal sets of words alone,
    ``inside`` when the other has every word of the one and more, ``around`` the other
    way, ``apart`` for two areas, and ``loose`` for all else, which settles nothing. An
    area that one of them alone names is a word more when the names are equal beside it;
    else it is not asked: "calm face" is inside "calm rich"."""
    if one.words == other.words:
        return "same"
    if one.area and other.area and one.area != other.area:
        return "apart"
    if one.parts == other.parts:
        if one.area == other.area:
            return "loose"
        return "around" if one.area else "inside"
    if one.parts < other.parts:
        return "inside"
    return "around" if other.parts < one.parts else "loose"


def _parts(axis: str, value: str) -> Tuple[str, FrozenSet[str]]:
    """A value as what must be equal, and what a shop may leave out: the words beside a
    shade code, and the marks behind an SPF."""
    if axis == "shade" and value.startswith("c:"):
        code, _, words = value[2:].partition(":")
        return "c:" + code, frozenset(words.split("-")) - {""}
    if axis == "spf":
        number, *marks = value.split(":")
        return number, frozenset(marks)
    return value, frozenset()


def values_meet(axis: str, one: str, other: str, one_size: bool = False) -> str:
    """How two values of one axis stand to each other: ``equal``, ``apart``, or ``open``
    when one side says less and nothing against it. A value against none is ``apart``.
    ``one_size``: both sides print one size, so that a mini and the plain product may be
    one item."""
    if one == other:
        return "equal"
    if "unread" in (one, other):
        return "open"
    left, right = _parts(axis, one), _parts(axis, other)
    if axis == "pack":
        return "open" if one_size and "refill" not in (one, other) else "apart"
    if left[0] != right[0]:
        return "apart"
    if axis == "spf":
        grades = [
            {mark for mark in more if mark[-1] == "+"} for _, more in (left, right)
        ]
        return "apart" if all(grades) and grades[0] != grades[1] else "open"
    return "open" if left[1] <= right[1] or right[1] <= left[1] else "apart"


def holds_value(axis: str, whole: str, part: str) -> bool:
    """True when a value says all that another one says."""
    left, right = _parts(axis, whole), _parts(axis, part)
    return left[0] == right[0] and left[1] >= right[1]


def is_placeholder(code: Any) -> bool:
    """True for a run of one digit: a shop's stand-in, not a code."""
    if not isinstance(code, str) or not (code.isascii() and code.isdigit()):
        return False
    return len(code) > 1 and len(set(code)) == 1


def value_join(code: Any) -> Optional[str]:
    """A code of 8, 12, 13 or 14 ASCII digits with a good check digit, as 14 digits;
    None for anything else, for a placeholder, and for a number that a shop or a region
    gives out for itself or that names no such product. A code is asked for its first
    digits as one of 13: a shorter one behind zeros, of a longer one the last 13."""
    if not isinstance(code, str) or len(code) not in (8, 12, 13, 14):
        return None
    if not (code.isascii() and code.isdigit()) or is_placeholder(code):
        return None
    total = 0
    for place, digit in enumerate(reversed(code[:-1])):
        total += int(digit) * (3 if place % 2 == 0 else 1)
    join = code.zfill(14)
    if (10 - total % 10) % 10 != int(code[-1]) or _RESTRICTED.match(join, 1):
        return None
    return join
