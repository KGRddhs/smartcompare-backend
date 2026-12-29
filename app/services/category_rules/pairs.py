"""A run of listings, the five answers for a pair, and a shopper's words resolved.

``group_pass`` looks at a whole run together with the stored rows. The answers name one
closed word and one closed reason; ``unverified`` is an answer of its own and is never
read as "same" or as "different".
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import Any, Dict, FrozenSet, Iterable, List, Mapping, Optional, Set, Tuple

from .keys import (
    AXES,
    NO_VALUE,
    Name,
    area_of,
    holds_value,
    is_placeholder,
    key_part,
    name_of,
    names_meet,
    rough_key,
    split_product_key,
    split_variant_key,
    spoken_key,
    value_join,
    values_meet,
    variant_key,
)
from .lists import (
    BRAND_HOLD,
    GROUP_HOLDS,
    KIND_HOLDS,
    LISTING_HOLDS,
    Rules,
    fold,
    refines,
    rules_for,
    spaced,
    words_of,
)
from .readers import Reading, Reference

CODE_KINDS = ("gtin", "mpn", "sku")
#: the most listings of one run. Some steps set the listings of one house or of one code
#: against each other, so the time grows with the square of their number
MOST_LISTINGS = 2000
#: the states of a side that does not say which one product it is
UNSETTLED = ("held", "candidates")
#: aliases that settle what a short name means
NAMING_ALIASES = ("same_item", "successor")
#: the kinds of a tie between two products, the strongest first
PRODUCT_ALIASES = ("same_item", "renamed_same_formula", "successor")
#: why the names of two products settle nothing: the reasons of an unverified pair for
#: which a caller may ask a person about the names
NAMES_OPEN = ("subset", "edition_words_only", "names_not_settled")
#: a word that never tells two products apart by its shape: one that begins with a
#: digit, "24h", one letter alone, a version, and a claim, "oil_free"; and "uv", which
#: no list has
_NO_NAME = re.compile(r"\d.*|.|v\d+(?:\.\d+)?|gen\d+|.*_free|uv")
READING_COUNTS = (
    "stray_percent",
    "spf_on_moisturiser",
    "spf_two_values",
    "word_held",
    "arabic_word_held",
    "arabic_word_read",
    "discount_percent",
)


@dataclass(frozen=True)
class Listing:
    """One listing of a run; ``codes`` is ``((kind, value), ...)``. ``host`` names the
    shop: small letters, no "www." before it; an empty one is a shop nobody knows."""

    ref: str
    host: str
    reading: Reading
    codes: Tuple[Tuple[str, str], ...] = ()


@dataclass(frozen=True)
class Stored:
    """One stored variant, or a stored product with no variant, as ``key_version`` of
    the rules named it. Every code of a row counts as seen at every host of it, so a row
    is handed in for each host with the codes seen there."""

    product_key: str
    variant_key: str = ""
    hosts: Tuple[str, ...] = ()
    codes: Tuple[Tuple[str, str], ...] = ()
    confirmed: bool = False
    key_version: str = ""


@dataclass(frozen=True)
class Alias:
    """Two names of one thing: two product keys, or two product keys each with a shade
    behind it. An alias without evidence is not read, nor is one whose keys were made
    under another ``key_version`` than the keys it is set beside."""

    kind: str
    from_key: str
    to_key: str
    evidence: str
    key_version: str = ""


@dataclass(frozen=True)
class Outcome:
    """What a run makes of one listing: ``keyed`` or ``held``."""

    ref: str
    state: str
    reason: str
    product_key: Optional[str]
    variant_key: Optional[str]
    candidates: Tuple[str, ...]
    linked_to: str


@dataclass(frozen=True)
class GroupResult:
    """The outcomes in the order given, the pairs for a person, and the counts."""

    outcomes: Tuple[Outcome, ...]
    nominations: Tuple[Tuple[str, str], ...]
    counts: Tuple[Tuple[str, int], ...]


@dataclass(frozen=True)
class Side:
    """One side of a pair. ``state`` is ``variant``, ``product``, ``held``,
    ``candidates`` or ``none``."""

    state: str
    reason: str
    product_key: str
    axes: Tuple[Tuple[str, str], ...]
    marks: Tuple[Tuple[str, str], ...]
    formula: str
    market: str
    several_formulas: bool
    siblings: Tuple[str, ...]
    candidates: Tuple[str, ...]
    key_version: str
    #: the maker's own number of the product; empty when it is not known
    maker_ref: str = ""


@dataclass(frozen=True)
class Answer:
    """One closed word and its closed reason."""

    value: str
    reason: str


@dataclass(frozen=True)
class PairAnswers:
    """The five answers for one pair."""

    same_product: Answer
    same_formula: Answer
    same_variant: Answer
    relation: Answer
    exact_offer: Answer


@dataclass(frozen=True)
class Resolution:
    """What a shopper's words fit. ``state`` is ``variant``, ``product``,
    ``candidates`` or ``none``."""

    state: str
    product_keys: Tuple[str, ...]
    variant_keys: Tuple[str, ...]


# ---------------------------------------------------------------------------
# a run of listings
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _Row:
    """A listing, or a stored row at one of its hosts, as the steps compare them."""

    host: str
    category: str
    brand: str
    form: str
    product: str
    variant: str
    axes: Mapping[str, str]
    joins: Tuple[str, ...]
    #: the axes of which the listing prints something that is not read: no other listing
    #: says what it is
    odd: FrozenSet[str] = frozenset()
    #: the listing has one form word and no second sign: it gets no key, but what it
    #: says counts for the others
    is_bare: bool = False


@dataclass(frozen=True)
class _Code:
    """What the rows of one code say. ``rows``: one of each category, house, form and
    set of axes; ``names``: the sets of words their products are named by."""

    rows: Tuple[_Row, ...]
    names: FrozenSet[FrozenSet[str]]
    products: FrozenSet[str]
    clash: bool


def _host(value: Any) -> str:
    text = value.strip().lower() if isinstance(value, str) else ""
    return text[4:] if text.startswith("www.") else text


def _is_current(rules: Rules, key: Any, key_version: str) -> bool:
    """True when the rules of today made the key. One that says no version may be of any
    other: it is not compared."""
    category = key.partition("|")[0] if isinstance(key, str) else ""
    return category in AXES and rules_for(rules, category).key_version == key_version


def _lacks_a_value(rules: Rules, product: str, axes: Iterable[Tuple[str, str]]) -> bool:
    """True when an axis that the form requires has no value. No reading of today gives
    such a key."""
    category, _, _, code = split_product_key(product)
    form = rules_for(rules, category).forms.get(code)
    return any(
        value in NO_VALUE and getattr(form, axis, "") == "R" for axis, value in axes
    )


def _is_old(rules: Rules, row: Stored) -> bool:
    """True when the key of a stored row must be made again."""
    if not _is_current(rules, row.product_key, row.key_version):
        return True
    variant = split_variant_key(row.variant_key)
    return variant is not None and _lacks_a_value(rules, *variant)


def _joins(codes: Any) -> Tuple[str, ...]:
    found = {value_join(value) for kind, value in codes if kind == "gtin"}
    return tuple(sorted(join for join in found if join))


def _odd_axes(reading: Reading) -> FrozenSet[str]:
    """The axes that have no value though the listing prints something there."""
    counts = reading.counts
    printed = {
        "shade": bool(reading.fact("shade_name")),
        "spf": "spf_two_values" in counts or bool(reading.fact("uva_mark")),
        # a percent that is a discount is none of a strength
        "strength": counts.count("stray_percent") > counts.count("discount_percent"),
    }
    return frozenset(
        axis
        for axis, is_printed in printed.items()
        if is_printed and getattr(reading, axis) == "unread"
    )


def _listing_row(listing: Listing) -> _Row:
    reading = listing.reading
    return _Row(
        host=_host(listing.host),
        category=reading.category,
        brand=key_part(reading.brand_axis) if reading.brand_axis else "",
        form=reading.form,
        product=rough_key(reading),
        variant=spoken_key(reading),
        axes={axis: getattr(reading, axis) for axis in AXES[reading.category]},
        joins=_joins(listing.codes),
        odd=_odd_axes(reading),
        is_bare="one_form_word" in reading.holds,
    )


def _stored_rows(stored: Iterable[Stored]) -> List[_Row]:
    out = []
    for row in stored:
        product = split_product_key(row.product_key)
        if product is None:
            continue
        variant = split_variant_key(row.variant_key)
        if variant is None or variant[0] != row.product_key:
            variant = ("", ())
        for host in tuple(row.hosts) or ("",):
            made = _Row(
                host=_host(host),
                category=product[0],
                brand=product[1],
                form=product[3],
                product=row.product_key,
                variant=row.variant_key if variant[0] else "",
                axes=dict(variant[1]),
                joins=_joins(row.codes),
            )
            out.append(made)
    return out


def _conflict(rules: Rules, rows: List[_Row]) -> bool:
    """True when rows that share a code cannot be one variant."""
    if len({row.category for row in rows}) > 1:
        return True
    if len({row.brand for row in rows} - {""}) > 1:
        return True
    own = rules_for(rules, rows[0].category)
    forms = {row.form for row in rows} - {""}
    for one in forms:
        for other in forms:
            if not (refines(own, one, other) or refines(own, other, one)):
                return True
    sizes = {row.axes.get("size", "") for row in rows}
    one_size = len(sizes) == 1 and sizes.isdisjoint(NO_VALUE)
    for axis in AXES[rows[0].category]:
        values = {row.axes.get(axis, "") for row in rows}.difference(NO_VALUE)
        for one in values:
            for other in values:
                if values_meet(axis, one, other, one_size) == "apart":
                    return True
    return False


def _code(rules: Rules, rows: List[_Row]) -> _Code:
    kinds = {}
    for row in rows:
        kinds[row.category, row.brand, row.form, tuple(row.axes.items())] = row
    products = frozenset(row.product for row in rows if row.product)
    names = frozenset(split_product_key(product)[2] for product in products)
    found = tuple(kinds.values())
    return _Code(found, names, products, _conflict(rules, list(found)))


def _doubt(rules: Rules, codes: List[_Code]) -> str:
    """Why nothing is joined by these codes, empty when they join. A code alone never
    makes two products with two names one."""
    if any(code.clash for code in codes):
        return "barcode_conflict"
    if _conflict(rules, [row for code in codes for row in code.rows]):
        return "barcode_conflict"
    names = {name for code in codes for name in code.names}
    return "identity_ambiguous" if len(names) > 1 else ""


def _hosts_by_variant(rows: Iterable[_Row]) -> Dict[str, Set[str]]:
    out: Dict[str, Set[str]] = {}
    for row in rows:
        if row.variant:
            out.setdefault(row.variant, set()).add(row.host)
    return out


def _in_one(parts: Iterable[Mapping[str, Set[str]]]) -> Dict[str, Set[str]]:
    out: Dict[str, Set[str]] = {}
    for part in parts:
        for variant, hosts in part.items():
            out.setdefault(variant, set()).update(hosts)
    return out


def _known(hosts: Set[str]) -> int:
    return len(hosts) - ("" in hosts)


def _leading_variant(variants: Mapping[str, Set[str]]) -> str:
    """Of several keys of one item the one at most hosts, then the first."""
    return min(variants, key=lambda key: (-_known(variants[key]), key))


def _marks_of(key: str) -> str:
    """The UVA marks behind the SPF of a variant key."""
    return dict(split_variant_key(key)[1])["spf"].partition(":")[2]


def _without_marks(key: str) -> str:
    """The variant key without its UVA marks; empty for an empty one."""
    if not key:
        return ""
    product, axes = split_variant_key(key)
    values = (value.split(":")[0] if a == "spf" else value for a, value in axes)
    return "|".join((product, *values))


def _unmarked(row: _Row) -> _Row:
    """The row as it is when nobody prints a UVA mark."""
    spf = row.axes.get("spf", "")
    if ":" not in spf:
        return row
    axes = {**row.axes, "spf": spf.partition(":")[0]}
    return replace(row, axes=axes, variant=_without_marks(row.variant))


def _is_said(rules: Rules, row: _Row, key: str, marks: bool = True) -> bool:
    """True when the key holds all that the row itself says: each value that was read,
    and the texture of its form. A key that has a value where the row prints something
    that was not read says another thing. ``marks``: False leaves the UVA marks out."""
    product, axes = split_variant_key(key)
    given, form = dict(axes), split_product_key(product)[3]
    for axis, value in row.axes.items():
        if axis == "spf" and not marks:
            value = value.partition(":")[0]
        if value in NO_VALUE:
            if axis in row.odd and given[axis] not in NO_VALUE:
                return False
        elif not holds_value(axis, given[axis], key_part(value)):
            return False
    return refines(rules_for(rules, row.category), form, row.form)


def _has_company(row: _Row, clear: Mapping[str, Set[str]]) -> bool:
    """True when another listing with a key has the codes of the row: one at another
    shop, or one that reads otherwise in more than a UVA mark. One listing handed in
    twice is one, and a row with no host may be the same listing again. ``clear``: the
    hosts by the variant without its marks."""
    variant = _without_marks(row.variant)
    own = clear.get(variant, set())
    if len(clear) > (variant in clear):
        return True
    return _known(own) > (row.host in own)


def _two_codes(seen: Set[Tuple[str, Tuple[str, ...]]]) -> str:
    """The hold of one key with several codes: they stand at two shops, or it is not
    known whether they do. One listing, and one shop, may have several. ``seen``: the
    host and the codes of each listing."""
    if len({join for _, joins in seen for join in joins}) < 2:
        return ""
    hosts = {host for host, _ in seen}
    if _known(hosts) > 1:
        return "key_conflict"
    return "identity_ambiguous" if "" in hosts and len(seen) > 1 else ""


def _strengths(key: str) -> FrozenSet[str]:
    value = dict(split_variant_key(key)[1]).get("strength", "none")
    return frozenset(() if value in NO_VALUE else value.split("+"))


def _targets(rules: Rules, aliases: Iterable[Alias]) -> Dict[str, List[str]]:
    """What the aliases that start at each product point to: another product, never a
    shade or a text that is no key."""
    out: Dict[str, List[str]] = {}
    for alias in aliases:
        if alias.kind not in NAMING_ALIASES or not alias.evidence:
            continue
        if not _is_current(rules, alias.from_key, alias.key_version):
            continue
        if split_product_key(alias.to_key) and alias.to_key != alias.from_key:
            out.setdefault(alias.from_key, []).append(alias.to_key)
    return {product: sorted(found) for product, found in out.items()}


def _name(rules: Rules, words: Iterable[str]) -> Name:
    """The words of a name, ready to be compared."""
    return name_of(words, rules.lists["free_from_words"].values())


def _shelves(rules: Rules, products: Iterable[str]) -> Dict[Tuple[str, str], Any]:
    """The products of each category and house in key order: of each key its name, ready
    to be compared, and its form. A run sets every listing of a house against every
    product of it, so each name is worked out here, once."""
    out: Dict[Tuple[str, str], Any] = {}
    for product in sorted(products):
        category, brand, words, form = split_product_key(product)
        out.setdefault((category, brand), {})[product] = _name(rules, words), form
    return out


def _all_inside(name: Name, shelf: Mapping[str, Any]) -> List[str]:
    """The products of the shelf whose name has every word of this one, or says the same
    with an area more."""
    words, parts = name.words, name.parts
    return [
        key
        for key, (more, _) in shelf.items()
        if more.parts >= parts
        and (more.words >= words or names_meet(name, more) == "inside")
    ]


def _wider(rules: Rules, shelves: Any, product: str) -> Tuple[str, ...]:
    """The other products that this name may also mean: every word of it and more, or
    the same words, in its form or a texture of its form."""
    category, brand, _, form = split_product_key(product)
    own, shelf = rules_for(rules, category), shelves[category, brand]
    found = _all_inside(shelf[product][0], shelf)
    return tuple(
        key for key in found if key != product and refines(own, shelf[key][1], form)
    )


def _holding(rules: Rules, shelves: Any, row: _Row, words: Any) -> Tuple[str, ...]:
    """The products of the house that hold every word of a held listing."""
    if not row.brand or not words:
        return ()
    shelf = shelves.get((row.category, row.brand), {})
    return tuple(_all_inside(_name(rules, words), shelf))


def _nominations(listings: Iterable[Listing]) -> Tuple[Tuple[str, str], ...]:
    """Pairs of listings that print one code under two kinds: for a person to see."""
    seen: Dict[str, Dict[str, Set[str]]] = {}
    for listing in listings:
        for kind, value in listing.codes:
            join = value_join(value)
            if join and kind in CODE_KINDS:
                seen.setdefault(join, {}).setdefault(kind, set()).add(listing.ref)
    pairs = set()
    for found in seen.values():
        for kind, refs in found.items():
            others = [found[other] for other in found if other != kind]
            for ref in refs:
                pairs.update((ref, one) for more in others for one in more if ref < one)
    return tuple(sorted(pairs))


def _counts(
    listings: Iterable[Listing], outcomes: Iterable[Outcome], pairs: Any
) -> Tuple[Tuple[str, int], ...]:
    words = [outcome.reason or outcome.state for outcome in outcomes]
    for listing in listings:
        words += listing.reading.counts
        for kind, value in listing.codes:
            if kind == "gtin" and is_placeholder(value):
                words.append("identifier_placeholder")
    words += ["candidate_shared_identity"] * len(pairs)
    names = KIND_HOLDS + LISTING_HOLDS + (BRAND_HOLD,) + GROUP_HOLDS
    names += ("keyed", "identifier_placeholder", "candidate_shared_identity")
    found: Dict[str, int] = {}
    for word in words:
        found[word] = found.get(word, 0) + 1
    return tuple((name, found.get(name, 0)) for name in names + READING_COUNTS)


@dataclass(frozen=True)
class _Settled:
    """What the steps of a run make of its listings, in their order: the key, the reason
    of the hold and the products that fit. ``freed``: the places of the listings that
    would be in conflict with their code but for a UVA mark, which is no conflict."""

    keys: List[str]
    reasons: List[str]
    candidates: List[Tuple[str, ...]]
    freed: List[int]


def _settle(
    rules: Rules, rows: List[_Row], known: List[_Row], holds: List[str], names: Any
) -> _Settled:
    """The steps of a run over the rows of its listings and the ``known`` ones of the
    stored variants. ``holds``: why each reading is held. ``names``: the shelves, the
    products that are confirmed, and what the aliases say of the others."""
    shelves, confirmed, targets = names
    by_join: Dict[str, List[_Row]] = {}
    for row in rows + known:
        for join in row.joins:
            by_join.setdefault(join, []).append(row)
    codes = {join: _code(rules, found) for join, found in by_join.items()}
    doubts = {
        joins: _doubt(rules, [codes[join] for join in joins])
        for joins in {row.joins for row in rows + known if row.joins}
    }
    # a row that is in doubt itself speaks for no other one
    seen_at = {join: _hosts_by_variant(found) for join, found in by_join.items()}
    clear_at = {
        join: _hosts_by_variant(row for row in found if not doubts[row.joins])
        for join, found in by_join.items()
    }
    # what the rows of the same codes say together, once per set of codes
    together: Dict[Tuple[str, ...], Any] = {}
    for joins in {row.joins for row in rows if row.joins}:
        products = tuple(
            sorted({one for join in joins for one in codes[join].products})
        )
        # counted over the rows' own keys, before any of them takes another's
        used = () if doubts[joins] else joins
        variants = _in_one(seen_at[join] for join in used)
        clear = _in_one(clear_at[join] for join in used)
        leading = _leading_variant(variants) if variants else ""
        sure = len(variants) == 1 and _known(clear.get(leading, set())) > 1
        unmarked = _in_one({_without_marks(k): at} for k, at in clear.items())
        together[joins] = (products, clear, leading, sure, unmarked)

    # codes: one code on two categories, houses, forms or values of an axis holds every
    # listing that has it, and so does one on two names; else it joins them. A listing
    # takes no key that leaves out what it says itself
    keys: List[str] = []
    reasons: List[str] = []
    candidates: List[Tuple[str, ...]] = []
    #: the key that each listing speaks for in the steps behind, held or not
    named: List[str] = []
    #: the leading key of its code, which differs from its own by a UVA mark alone: a
    #: second code on that key counts for the listing too
    led: List[str] = []
    joined: Set[int] = set()
    freed: List[int] = []
    for place, (row, hold) in enumerate(zip(rows, holds)):
        key, reason, found = row.variant, hold, ()
        name, beside = key, ""
        if row.joins:
            products, clear, leading, sure, unmarked = together[row.joins]
            doubt = doubts[row.joins]
            if doubt == "barcode_conflict" or doubt and key:
                name = "" if doubt == "barcode_conflict" else key
                key, reason, found = "", doubt, products
            elif key and _marks_of(key) != _marks_of(leading):
                # a code fills no UVA mark in and takes none away: the listing keeps the
                # key of its own reading, when nothing else stands against that
                if not _is_said(rules, row, leading, marks=False):
                    key, name, reason, found = "", leading, "barcode_conflict", products
                elif leading in clear or _without_marks(key) == _without_marks(leading):
                    beside = leading
                    if not (leading in clear and _is_said(rules, row, leading)):
                        freed.append(place)
                else:
                    key, reason, found = "", "identity_ambiguous", products
            elif key and leading not in clear and _is_said(rules, row, leading):
                # a row in doubt says more under the same code: is it this item?
                key, reason, found = "", "identity_ambiguous", products
            elif key and _is_said(rules, row, leading):
                key = name = leading
            elif key:
                key, name, reason, found = "", leading, "barcode_conflict", products
            elif row.product and sure:
                # held or not, it stands under that key: its other codes count there
                name = leading
                own = row.axes["spf"].partition(":")[2]
                if not row.odd and own == _marks_of(leading):
                    if _is_said(rules, row, leading):
                        key, reason = leading, ""
            if key and _has_company(row, unmarked):
                joined.add(place)
        if row.is_bare:
            # no code makes makeup or skincare of it. Only a conflict of its code is
            # said before its own hold
            key, is_apart = "", reason == "barcode_conflict"
            reason, found = (reason, found) if is_apart else (hold, ())
        keys.append(key)
        reasons.append(reason)
        candidates.append(found)
        named.append(name)
        led.append(beside)

    # what the whole run says of each key
    seen: Dict[str, Set[Tuple[str, Tuple[str, ...]]]] = {}
    strengths: Dict[str, Set[FrozenSet[str]]] = {}
    spoken = [*zip(named, rows), *zip(led, rows)]
    for key, row in [*spoken, *((row.variant, row) for row in known)]:
        if key:
            product = split_variant_key(key)[0]
            strengths.setdefault(product, set()).add(_strengths(key))
            if row.joins:
                seen.setdefault(key, set()).add((row.host, row.joins))
    doubled = {key: _two_codes(found) for key, found in seen.items()}
    for place, key in enumerate(keys):
        if not key:
            continue
        # a listing that differs from the leading key of its code by a UVA mark alone is
        # asked what that key is asked: it says the strength that the listing leaves out
        asked = led[place] or key
        product, own = split_variant_key(asked)[0], _strengths(asked)
        settled = place in joined or product in confirmed
        two_codes = doubled.get(key) or doubled.get(led[place])
        if two_codes:
            reasons[place] = two_codes
        elif any(own < other for other in strengths[product]):
            reasons[place] = "strength_partial"
        elif not settled and product not in targets:
            candidates[place] = _wider(rules, shelves, product)
            if candidates[place]:
                reasons[place] = "identity_ambiguous"
    return _Settled(keys, reasons, candidates, freed)


def group_pass(
    rules: Rules, listings: Any, stored: Any = (), aliases: Any = ()
) -> GroupResult:
    """One outcome per listing, in the order given, from the whole run and the stored
    rows. No answer depends on that order. The category is read from each listing. More
    than ``MOST_LISTINGS`` listings are a ValueError."""
    listings, stored = tuple(listings), tuple(stored)
    if len(listings) > MOST_LISTINGS:
        raise ValueError(
            "%d listings in one run, %d at most" % (len(listings), MOST_LISTINGS)
        )
    targets = _targets(rules, aliases)
    rows = [_listing_row(listing) for listing in listings]
    # a row that the rules of today did not name is not compared: what it would say is
    # not known
    old, current = [], []
    for row in stored:
        (old if _is_old(rules, row) else current).append(row)
    old = [row for row in old if split_product_key(row.product_key)]
    old_categories = {split_product_key(row.product_key)[0] for row in old}
    old_joins = {join for row in old for join in _joins(row.codes)}
    known = _stored_rows(current)
    shelves = _shelves(rules, {row.product for row in rows + known} - {""})
    confirmed = {row.product_key for row in current if row.confirmed}
    names = (shelves, confirmed, targets)
    holds = [listing.reading.hold for listing in listings]
    settled = _settle(rules, rows, known, holds, names)
    keys, reasons, candidates = settled.keys, settled.reasons, settled.candidates
    if settled.freed:
        # a mark excuses itself alone: a listing that only its mark keeps out of a
        # conflict is held for what holds it when nobody prints a mark
        bare = [[_unmarked(row) for row in some] for some in (rows, known)]
        plain = _settle(rules, *bare, holds, names)
        for place in settled.freed:
            if plain.reasons[place] and not reasons[place]:
                reasons[place] = plain.reasons[place]
                candidates[place] = plain.candidates[place]
    for place, row in enumerate(rows):
        old_code = not old_joins.isdisjoint(row.joins)
        if not reasons[place] and (old_code or row.category in old_categories):
            reasons[place] = "key_outdated"

    outcomes = []
    for place, listing in enumerate(listings):
        key, reason, found = keys[place], reasons[place], candidates[place]
        if reason:
            words = listing.reading.tokens
            found = found or _holding(rules, shelves, rows[place], words)
            made = Outcome(listing.ref, "held", reason, None, None, found, "")
        else:
            product = split_variant_key(key)[0]
            linked = targets.get(product, [""])[0]
            made = Outcome(listing.ref, "keyed", "", product, key, (), linked)
        outcomes.append(made)
    pairs = _nominations(listings)
    return GroupResult(tuple(outcomes), pairs, _counts(listings, outcomes, pairs))


# ---------------------------------------------------------------------------
# a pair
# ---------------------------------------------------------------------------


def side_of(
    reading: Reading,
    *,
    formula: str = "",
    market: str = "",
    several_formulas: bool = False,
    siblings: Any = (),
    candidates: Any = (),
    hold: str = "",
    maker_ref: str = "",
) -> Side:
    """A side from a listing just read. ``hold``: the reason that a run held it for,
    which the reading does not know; the side is held then, whatever else is given.
    ``maker_ref``: the maker's own number of the product, never one of a shop."""
    candidates = tuple(candidates)
    state = "candidates" if candidates else "held" if reading.holds else "variant"
    state = "held" if hold else state
    variant = split_variant_key(variant_key(reading)) if state == "variant" else None
    return Side(
        state=state,
        reason=hold or reading.hold if state == "held" else "",
        product_key="" if state == "candidates" else rough_key(reading),
        axes=variant[1] if variant else (),
        marks=reading.facts,
        formula=formula,
        market=market,
        several_formulas=bool(several_formulas),
        siblings=tuple(siblings),
        candidates=candidates,
        key_version=reading.key_version,
        maker_ref=maker_ref,
    )


def side_from_key(
    rules: Rules,
    key: str = "",
    *,
    marks: Any = (),
    formula: str = "",
    market: str = "",
    several_formulas: bool = False,
    siblings: Any = (),
    candidates: Any = (),
    key_version: str = "",
    maker_ref: str = "",
) -> Side:
    """A side from a stored key and the marks its listing printed. A mark that is not
    handed in is not read, also when the key shows its value, but for a UVA mark.
    ``key_version``: that of the rules that made the key, as it stands beside it.
    ``maker_ref``: as for ``side_of``."""
    key, candidates = key if isinstance(key, str) else "", tuple(candidates)
    variant = split_variant_key(key)
    product = variant[0] if variant else key
    parts = split_product_key(product)
    if parts and parts[3] not in rules_for(rules, parts[0]).forms:
        parts = None
    if parts:
        state = "variant" if variant else "product"
    else:
        several = key == "" and any(split_product_key(one) for one in candidates)
        state = "candidates" if several else "none"
    return Side(
        state=state,
        reason="",
        product_key=product if parts else "",
        axes=variant[1] if parts and variant else (),
        marks=tuple(tuple(mark) for mark in marks),
        formula=formula,
        market=market,
        several_formulas=bool(several_formulas),
        siblings=tuple(siblings),
        candidates=candidates,
        key_version=key_version,
        maker_ref=maker_ref,
    )


def _linked(
    aliases: Any, a: Side, b: Side, kinds: Tuple[str, ...], shades: Any = ("", "")
) -> str:
    """The kind of an alias with evidence between the two products, either way, else
    empty. ``shades``: between these two shades of them. All three were made under one
    version of the keys."""
    ends = {a.product_key + shades[0], b.product_key + shades[1]}
    versions = {a.key_version, b.key_version}
    for kind in kinds:
        for alias in aliases:
            if alias.kind != kind or not alias.evidence:
                continue
            if {alias.key_version} == versions and {
                alias.from_key,
                alias.to_key,
            } == ends:
                return kind
    return ""


def _chain(aliases: Any, a: Side, b: Side, is_current: bool) -> str:
    """The kind of the documented ties that lead from the one product to the other, each
    read in either direction, over any number of them; empty when none do. A path is of
    the kind of its weakest tie, and the strongest path counts. ``is_current``: only
    ties made under the version of both keys are read, else those of any version."""
    start, end = a.product_key, b.product_key
    if not (aliases and start and end) or start == end:
        return ""
    versions = {a.key_version, b.key_version}
    beside: Dict[str, List[Tuple[str, str]]] = {}
    for alias in aliases:
        if alias.kind not in PRODUCT_ALIASES or not alias.evidence:
            continue
        if is_current and {alias.key_version} != versions:
            continue
        if split_product_key(alias.from_key) and split_product_key(alias.to_key):
            beside.setdefault(alias.from_key, []).append((alias.kind, alias.to_key))
            beside.setdefault(alias.to_key, []).append((alias.kind, alias.from_key))
    for place, kind in enumerate(PRODUCT_ALIASES, 1):
        reached, todo = {start}, [start]
        while todo:
            for tie, product in beside.get(todo.pop(), ()):
                if tie in PRODUCT_ALIASES[:place] and product not in reached:
                    reached.add(product)
                    todo.append(product)
        if end in reached:
            return kind
    return ""


def _name_words(
    rules: Rules, house: str, words: FrozenSet[str], others: FrozenSet[str], silent: Any
) -> Set[str]:
    """The words of a name that the other one lacks and that may tell two products
    apart. ``silent``: more words that do not."""
    singles, phrases = rules.lists["never_names"]
    claims = {word for phrase in phrases if phrase <= words for word in phrase}
    own = words - others - singles - claims - {*silent}
    # the house with a plus, "sevru+", and the word for the sign
    own -= {*re.split("[-+]", house), "plus"}
    return {word for word in own if not _NO_NAME.fullmatch(word)}


def _in_one_word(words: Set[str], others: Set[str]) -> Set[str]:
    """The words that are written of words of the other set, "lumboost" beside "lum" and
    "boost", and the words that they are written of."""
    out: Set[str] = set()
    sizes = sorted({len(part) for part in others}, reverse=True)
    for word in words:
        # for each place in the word that whole parts lead to, the last of them
        last = {0: ""}
        for end in range(1, len(word) + 1):
            for size in sizes:
                if end - size in last and word[end - size : end] in others:
                    last[end] = word[end - size : end]
                    break
        place, parts = len(word), set()
        while place and place in last:
            parts.add(last[place])
            place -= len(last[place])
        out |= {word, *parts} if parts else set()
    return out


def _in_other_endings(words: Set[str], others: Set[str]) -> bool:
    """True when each of the words stands among the others in another ending: the
    shorter of the two, of four letters or more, begins the longer one, "firm" and
    "firming", or their first five letters are the same, "soothe" and "soothing"."""
    fours, fives = ({word[:size] for word in others} for size in (4, 5))
    # a word of four letters is all of its first five
    return all(
        word[:5] in fives or word[:4] in fives or len(word) == 4 and word in fours
        for word in words
    )


def _area_word(product: str) -> Set[str]:
    """The word of the area that a name has, "face" of "area:face"."""
    return {area_of(split_product_key(product)[2]).partition(":")[2]} - {""}


def _are_two(rules: Rules, a: Side, b: Side) -> bool:
    """True when each of two names has a name word that the other one lacks, and nothing
    says that the two may be one product: no word that says what is absent stands
    between them, the words are not one name written in two ways or in two endings, and
    where the form may have a shade, no colour and no name of the list of shades is told
    apart and a shade is read on both sides, unless the form must have one."""
    _, house, words, code = split_product_key(a.product_key)
    one = _name(rules, words).parts
    other = _name(rules, split_product_key(b.product_key)[2]).parts
    lists, form = rules.lists, rules.forms.get(code)
    if form is None or not (one ^ other).isdisjoint(lists["binding_words"]):
        return False
    shades = [dict(side.axes).get("shade", "unread") for side in (a, b)]
    if form.shade == "M" and "unread" in shades:
        return False
    # an edition word is a name word beside two numbers of the maker alone
    numbers = {fold(side.maker_ref) for side in (a, b)}
    silent = () if len(numbers - {""}) == 2 else lists["edition_tokens"]
    silent = (*silent, *(() if form.shade == "N" else lists["shade_words"]))
    # the names of shades that the list of a listing knows, on both sides
    named = [value for side in (a, b) for value in _printed(side, "shade_in_name")]
    silent += tuple(word for value in named for word in value.split())
    left = _name_words(rules, house, one, other, silent)
    right = _name_words(rules, house, other, one, silent)
    if not (left and right):
        return False
    # "lum boost" is "lumboost", and so is "hydra glow" beside "hydraglow", of which a
    # list knows one word, and "face lift", of which one word is an area
    area, other_area = (_area_word(side.product_key) for side in (a, b))
    more, other_more = {*one, *area} - other, {*other, *other_area} - one
    for x, y in ((left, right), (more, other_more)):
        if sorted("".join(x)) == sorted("".join(y)):
            return False
    # nor is "lum boost" beside "lumboost rich": one side alone has a word of its own
    alike = _in_one_word(more, other_more) | _in_one_word(other_more, more)
    left, right = left - alike, right - alike
    if not (left and right):
        return False
    # nor "repair" beside "repairing", when each word has such a one on the other side
    return not (_in_other_endings(left, right) and _in_other_endings(right, left))


def _is_outdated(rules: Rules, side: Side) -> bool:
    """True when the rules of today did not make the key of the side: another version,
    or none, stands beside it, or an axis that the form requires has no value."""
    if not _is_current(rules, side.product_key, side.key_version):
        return True
    return _lacks_a_value(rules, side.product_key, side.axes)


def _is_finer(rules: Rules, special: str, general: str, words: Any) -> bool:
    """True when the one form says all of the other: a texture of it, or the same thing
    for one area, "body lotion" beside "lotion", when ``words``, the name of the other,
    has no area of its own: "face lotion" is no body lotion."""
    if refines(rules, special, general):
        return True
    one, other = rules.forms.get(special), rules.forms.get(general)
    if one is None or other is None or one.type != "moisturiser":
        return False
    is_alike = (one.type, one.texture) == (other.type, other.texture)
    return is_alike and one.area != "" and other.area == "" and not area_of(words)


def same_product(rules: Rules, a: Side, b: Side, aliases: Any = ()) -> Answer:
    """Whether the two sides are one product. Only two equal names are the same. Two
    names in one house and form are two products when they name two areas, or when each
    has a name word that the other one lacks; a claim, a finish, a form and the like is
    no such word, and nothing is settled by one name inside the other or against a
    documented tie, of whatever version: the tie is asked before the names. Nor is a
    bare form settled against its texture or against the form of an area, and keys of
    two versions of the rules are never compared."""
    aliases, states = tuple(aliases), (a.state, b.state)
    if "held" in states:
        return Answer("unverified", "held")
    if "candidates" in states:
        return Answer("unverified", "candidates")
    if "none" in states:
        return Answer("unverified", "not_found")
    if _is_outdated(rules, a) or _is_outdated(rules, b):
        return Answer("unverified", "key_outdated")
    if a.product_key == b.product_key:
        return Answer("same", "one_key")
    if _linked(aliases, a, b, ("same_item",)):
        return Answer("same", "same_item")
    category, brand, words, form = split_product_key(a.product_key)
    _, other_brand, other_words, other_form = split_product_key(b.product_key)
    if brand != other_brand:
        return Answer("different", "brand_differs")
    own = rules_for(rules, category)
    meet = names_meet(_name(own, words), _name(own, other_words))
    if meet == "apart":
        return Answer("different", "words_differ")
    if form != other_form:
        if meet in ("same", "around") and _is_finer(own, form, other_form, other_words):
            return Answer("unverified", "form_refines")
        if meet in ("same", "inside") and _is_finer(own, other_form, form, words):
            return Answer("unverified", "form_refines")
        return Answer("different", "form_differs")
    if _chain(aliases, a, b, False):
        return Answer("unverified", "tie_on_file")
    if words ^ other_words <= own.lists["edition_tokens"]:
        return Answer("unverified", "edition_words_only")
    if meet != "loose":
        return Answer("unverified", "subset")
    if _are_two(own, a, b):
        return Answer("different", "words_differ")
    return Answer("unverified", "names_not_settled")


def _printed(side: Side, name: str) -> Set[str]:
    return {str(value) for key, value in side.marks if key == name}


def _uva_marks(side: Side) -> Set[str]:
    """The UVA marks of a side: those of its key and those that its listing printed."""
    shown = dict(side.axes).get("spf", "").split(":")[1:]
    return {*shown, *(mark.replace(" ", "_") for mark in _printed(side, "uva_mark"))}


def _protection_differs(a: Side, b: Side) -> bool:
    """True when both sides print a mark of protection of one scale and not the same:
    "PA+++" and "PA++++" are two, whatever else both print. "PA+++" and "broad spectrum"
    are marks of two scales: they say nothing against each other."""
    for name in ("spf_printed", "uva_mark"):
        one, other = _printed(a, name), _printed(b, name)
        for grade in (True, False):
            left = {mark for mark in one if mark.startswith("pa") is grade}
            right = {mark for mark in other if mark.startswith("pa") is grade}
            if left and right and left != right:
                return True
    return False


def _claims(rules: Rules, side: Side) -> Set[str]:
    """What the side says is absent: "fragrance" of "fragrance free", and "no_talc". The
    name of the key says it, and the marks of a held side do."""
    parts = split_product_key(side.product_key)
    words = parts[2] if parts else ()
    out = {word[:-5] for word in words if word.endswith("_free")}
    silent = {*rules.lists["unscented_words"], *rules.lists["binding_words"]}
    # each wording is a claim of its own: "no_talc", "free_from_talc"
    out.update(word for word in words if word.partition("_")[0] in silent)
    return out | _printed(side, "free_from")


def _marks_differ(a: Side, b: Side) -> bool:
    """True when a mark of protection, the edition words or the market differ."""
    one, other = _printed(a, "edition_word"), _printed(b, "edition_word")
    if _protection_differs(a, b) or one and other and not one & other:
        return True
    return bool(a.market and b.market and fold(a.market) != fold(b.market))


def same_formula(rules: Rules, a: Side, b: Side, aliases: Any = ()) -> Answer:
    """Whether the two sides are one formula. Two product keys never are: one formula id
    on both is a fault of the input where no tie links them, and under a documented tie
    of today's version, of whatever kind and over a chain of ties, nothing is settled,
    neither by two ids nor by two printed marks. With no tie the marks count, those of a
    held side too. But a held side is never the same as another, and nor are two sides
    of one formula id that print two marks of protection, or a mark on one side alone,
    or of which one alone says "fragrance free" or the like. Where the key of a side was
    made under other rules neither an id nor a mark settles anything, whatever the other
    side is."""
    aliases, unknown = tuple(aliases), Answer("unverified", "formula_unknown")
    # a side that is held, not found or has candidates is not asked for its own key
    keyed = [side for side in (a, b) if side.state in ("variant", "product")]
    if any(_is_outdated(rules, side) for side in keyed):
        return unknown
    product = same_product(rules, a, b, aliases)
    two = a.product_key != b.product_key
    tied = two and bool(_chain(aliases, a, b, True))
    one_id = bool(a.formula) and a.formula == b.formula
    if one_id and not {a.state, b.state}.isdisjoint((*UNSETTLED, "none")):
        return unknown
    if not tied and product.value == "different":
        return Answer("different", "different_products")
    if one_id:
        if two and not tied and _marks_differ(a, b):
            return Answer("different", "printed_marks_differ")
        if _protection_differs(a, b) or _uva_marks(a) != _uva_marks(b):
            return unknown
        if _claims(rules, a) != _claims(rules, b):
            return Answer("unverified", "printed_marks_differ")
        return unknown if two else Answer("same", "one_known_formula")
    if tied:
        return unknown
    if a.formula and b.formula:
        return Answer("different", "known_formulas_differ")
    if _marks_differ(a, b):
        return Answer("different", "printed_marks_differ")
    return unknown


def _axes_apart(a: Side, b: Side, aliases: Any) -> Tuple[List[str], bool]:
    """The axes on which the sides differ, and whether an axis is still open: unread on
    one side, or on both while a sibling has a value there, a shade that neither side
    prints on a form that may have one, or a shade number with words beside it, of which
    an alias ties the bare number to the other shade."""
    one, other = dict(a.axes), dict(b.axes)
    valued = set()
    for key in a.siblings + b.siblings:
        sibling = split_variant_key(key)
        for axis, value in sibling[1] if sibling else ():
            if value not in NO_VALUE:
                valued.add(axis)
    apart, is_open = [], False
    one_size = one.get("size") == other.get("size") and one.get("size") not in NO_VALUE
    for axis in dict.fromkeys([*one, *other]):
        left, right = one.get(axis, "none"), other.get(axis, "none")
        if left == right:
            may_differ = axis == "shade" or axis in valued
            is_open = is_open or (left == "unread" and may_differ)
            continue
        shades = ("|" + left, "|" + right)
        if axis == "shade" and _linked(aliases, a, b, ("same_item",), shades):
            continue
        bare = tuple("|" + ":".join(value.split(":")[:2]) for value in (left, right))
        if values_meet(axis, left, right, one_size) == "open":
            is_open = True
        elif axis == "shade" and _linked(aliases, a, b, ("same_item",), bare):
            # nobody has said that the words beside the number are right
            is_open = True
        else:
            apart.append(axis)
    return apart, is_open


def same_variant(rules: Rules, a: Side, b: Side, aliases: Any = ()) -> Answer:
    """Whether the two sides are one variant; an unread axis is never taken as equal to
    a value. Nor are two sides one variant when a list of shades, a shade field or an
    option text that is no size was handed in for either: a word may be of the name or
    of the shade."""
    aliases = tuple(aliases)
    product = same_product(rules, a, b, aliases)
    if product.value != "same":
        return product
    if "product" in (a.state, b.state):
        return Answer("unverified", "no_variant")
    apart, is_open = _axes_apart(a, b, aliases)
    if apart:
        return Answer("different", "axis_differs")
    if is_open:
        return Answer("unverified", "axis_unread")
    if _printed(a, "shade_handed_in") or _printed(b, "shade_handed_in"):
        return Answer("unverified", "shade_handed_in")
    return Answer("same", "all_axes_equal")


def relation(a: Side, b: Side, aliases: Any = ()) -> Answer:
    """The documented alias between the two products, of whatever kind; over a chain of
    them the kind of the weakest, and of two chains that of the strongest."""
    aliases = tuple(aliases)
    if a.product_key and a.product_key == b.product_key:
        kind = _linked(aliases, a, b, PRODUCT_ALIASES)
    else:
        kind = _chain(aliases, a, b, True)
    if kind:
        return Answer("documented_alias", kind)
    return Answer("unverified", "no_alias")


def _wrong_axis(asked: Side, offered: Side, aliases: Any) -> Answer:
    apart, _ = _axes_apart(asked, offered, aliases)
    packs = {dict(side.axes).get("pack") for side in (asked, offered)}
    if "pack" in apart and packs & {"mini", "travel"}:
        return Answer("rejected_wrong_variant", "mini_differs")
    if len(apart) > 1:
        return Answer("rejected_wrong_variant", "several_axes_differ")
    if apart == ["shade"]:
        return Answer("rejected_wrong_shade", "shade_differs")
    if apart == ["size"]:
        return Answer("rejected_wrong_size", "size_differs")
    return Answer("rejected_wrong_variant", "axis_differs")


def exact_offer(rules: Rules, asked: Side, offered: Side, aliases: Any = ()) -> Answer:
    """Whether the offer is the asked variant. The key does not hold the formula: an
    offer known to be of another formula is never proven, nor one that prints another
    mark of protection or a UVA mark that the asked side lacks; an unknown formula stops
    the answer only when several are known to exist."""
    aliases = tuple(aliases)
    product = same_product(rules, asked, offered, aliases)
    if product.value == "different":
        return Answer("rejected_wrong_variant", product.reason)
    variant = same_variant(rules, asked, offered, aliases)
    if variant.value == "different":
        return _wrong_axis(asked, offered, aliases)
    if variant.value == "unverified":
        return variant
    # not asked of same_formula: a tie leaves the formula open there, and an offer of
    # another known one, or of another edition, is not proven for that
    if asked.formula and offered.formula and asked.formula != offered.formula:
        return Answer("unverified", "known_formulas_differ")
    if not asked.formula or asked.formula != offered.formula:
        if _marks_differ(asked, offered):
            return Answer("unverified", "printed_marks_differ")
    if (
        _protection_differs(asked, offered)
        or _uva_marks(asked) != _uva_marks(offered)
        or _claims(rules, asked) != _claims(rules, offered)
    ):
        return Answer("unverified", "printed_marks_differ")
    if (asked.several_formulas or offered.several_formulas) and not offered.formula:
        return Answer("unverified", "formula_unknown")
    return Answer("proven", "all_axes_equal")


def pair_answers(rules: Rules, a: Side, b: Side, aliases: Any = ()) -> PairAnswers:
    """The five answers in one call; ``a`` is the asked side."""
    aliases = tuple(aliases)
    return PairAnswers(
        same_product=same_product(rules, a, b, aliases),
        same_formula=same_formula(rules, a, b, aliases),
        same_variant=same_variant(rules, a, b, aliases),
        relation=relation(a, b, aliases),
        exact_offer=exact_offer(rules, a, b, aliases),
    )


# ---------------------------------------------------------------------------
# a shopper's words against products and variants
# ---------------------------------------------------------------------------


def _is_fitting(rules: Rules, reference: Reference, words: FrozenSet[str]) -> bool:
    """True when the name has every word she typed. An area she names fits a product
    that names none, and never one of another area."""
    asked, name = _name(rules, reference.tokens), _name(rules, words)
    if names_meet(asked, name) == "apart":
        return False
    without = _name(rules, asked.words - {asked.area})
    if without.parts and without.parts == name.parts:
        # "calm plus" beside "calm+": the names are not equal, so she is asked
        return True
    return names_meet(without, name) in ("same", "inside") or not without.words


def _fits(rules: Rules, reference: Reference, product: str) -> bool:
    """True when the product has the house, every word and one of the forms named."""
    parts = split_product_key(product)
    if parts is None:
        return False
    category, brand, words, form = parts
    if reference.brand_axis and brand != key_part(reference.brand_axis):
        return False
    if not _is_fitting(rules, reference, words):
        return False
    own = rules_for(rules, category)
    fitting = any(refines(own, form, general) for general in reference.forms)
    return fitting or not reference.forms


def _agrees(rules: Rules, reference: Reference, variant: str) -> bool:
    """True when every axis that was read equals the variant's value. A shade is passed
    over on a form that never has one."""
    product, axes = split_variant_key(variant)
    category, _, _, code = split_product_key(product)
    form = rules_for(rules, category).forms.get(code)
    for axis, value in axes:
        if axis == "shade" and form is not None and form.shade == "N":
            continue
        asked = key_part(getattr(reference, axis, "unread"))
        if asked != "unread" and value == "unread":
            return False
        if values_meet(axis, asked, value) == "apart":
            return False
    return True


def _says_all(reference: Reference, variant: str) -> bool:
    """True when the variant is the plain product, no refill and no mini, and says all
    that was typed of its axes. It may say more."""
    axes = dict(split_variant_key(variant)[1])
    if axes.pop("pack") != "retail":
        return False
    typed = {axis: key_part(getattr(reference, axis)) for axis in axes}
    return all(
        value == "unread" or holds_value(axis, axes[axis], value)
        for axis, value in typed.items()
    )


def _without_its_sign(
    rules: Rules, reference: Reference, products: Any, variants: Iterable[Any]
) -> Tuple[str, ...]:
    """Those of ``products`` of which she typed the name and the shade of a variant with
    no sign between the two, "halo lipstick fall in love". The words of the shade stand
    side by side in their order, no word is over and none is missing, and all else that
    she typed is that of the variant. A shade with a number is not asked: hers is
    missing."""
    if reference.shade[:2] == "c:" or any("#" in word for word in reference.tokens):
        return ()
    typed, words, out = {*reference.tokens}, words_of(spaced(reference.text)), set()
    if reference.shade != "unread":
        typed.update(reference.shade[2:].split("-"))
    asked = replace(reference, shade="unread")
    for key in {key for key in variants if isinstance(key, str)}:
        parts = split_variant_key(key)
        if parts is None or dict(parts[1])["shade"][:2] != "n:":
            continue
        category, brand, name, form = split_product_key(parts[0])
        shade = dict(parts[1])["shade"][2:].split("-")
        # "in" and "shade" were read as signs and are missing among her words
        if typed - {*name, *shade} or {*name, *shade} - typed - {"in", "shade"}:
            continue
        if reference.brand_axis and brand != key_part(reference.brand_axis):
            continue
        own, size = rules_for(rules, category), len(shade)
        if not any(refines(own, form, general) for general in reference.forms):
            continue
        places = range(len(words) - size + 1)
        if any(words[n : n + size] == shade for n in places):
            out.update([parts[0]] if _agrees(rules, asked, key) else [])
    return tuple(product for product in sorted(out) if product in products)


def resolve_reference(
    rules: Rules, reference: Reference, products: Any, variants: Any = ()
) -> Resolution:
    """What the words fit. ``candidates`` means that a person must be asked, also about
    one product whose name has more words than the reference, about one variant that is
    a refill or a mini or says less than the reference, and about a shade's name typed
    without the sign before it. Words that name no house, no product and no form fit
    nothing."""
    if not (reference.brand_axis or reference.tokens or reference.forms):
        return Resolution("none", (), ())
    products, variants = tuple(products), tuple(variants)
    fitting = {product for product in products if _fits(rules, reference, product)}
    agreeing: Dict[str, List[str]] = {}
    for key in sorted({key for key in variants if isinstance(key, str)}):
        parts = split_variant_key(key)
        if parts and parts[0] in fitting:
            found = agreeing.setdefault(parts[0], [])
            if _agrees(rules, reference, key):
                found.append(key)
    # a product whose stored variants all disagree is not the one asked for
    left = sorted(product for product in fitting if agreeing.get(product, True))
    if not left:
        asked = _without_its_sign(rules, reference, products, variants)
        return Resolution("candidates" if asked else "none", asked, ())
    is_named = {*reference.tokens} == split_product_key(left[0])[2]
    category, _, _, code = split_product_key(left[0])
    form = rules_for(rules, category).forms.get(code)
    if reference.shade != "unread" and form is not None and form.shade == "N":
        # "b7" of a cream is no shade, and its name does not have it
        is_named = False
    if reference.spf != "unread" and form is not None and form.spf == "N":
        # no serum has the SPF that she typed
        is_named = False
    if len(left) > 1 or not is_named:
        return Resolution("candidates", tuple(left), ())
    one = agreeing.get(left[0], [])
    if len(one) == 1 and not _says_all(reference, one[0]):
        return Resolution("candidates", tuple(left), ())
    if len(one) == 1:
        return Resolution("variant", tuple(left), tuple(one))
    return Resolution("product", tuple(left), ())
