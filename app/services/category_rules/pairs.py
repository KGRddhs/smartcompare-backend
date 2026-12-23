"""A run of listings, the five answers for a pair, and a shopper's words resolved.

``group_pass`` looks at a whole run together with the stored rows. The answers name one
closed word and one closed reason; ``unverified`` is an answer of its own and is never
read as "same" or as "different".
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, FrozenSet, Iterable, List, Mapping, Optional, Set, Tuple

from .keys import (
    AXES,
    is_placeholder,
    key_part,
    rough_key,
    split_product_key,
    split_variant_key,
    value_join,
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
)
from .readers import Reading, Reference

#: what an axis holds when it holds no value
NO_VALUE = ("", "none", "unread")
CODE_KINDS = ("gtin", "mpn", "sku")
#: aliases that settle what a short name means
NAMING_ALIASES = ("same_item", "successor")
PRODUCT_ALIASES = ("same_item", "successor", "renamed_same_formula")
READING_COUNTS = (
    "stray_percent",
    "spf_on_moisturiser",
    "arabic_word_dropped",
    "short_word_dropped",
    "spf_two_values",
)


@dataclass(frozen=True)
class Listing:
    """One listing of a run; ``codes`` is ``((kind, value), ...)``."""

    ref: str
    host: str
    reading: Reading
    codes: Tuple[Tuple[str, str], ...] = ()


@dataclass(frozen=True)
class Stored:
    """One stored variant, or a stored product with no variant."""

    product_key: str
    variant_key: str = ""
    hosts: Tuple[str, ...] = ()
    codes: Tuple[Tuple[str, str], ...] = ()
    confirmed: bool = False


@dataclass(frozen=True)
class Alias:
    """Two names of one thing: two product keys, or two product keys each with a shade
    behind it. An alias without evidence is not read."""

    kind: str
    from_key: str
    to_key: str
    evidence: str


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


def _joins(codes: Any) -> Tuple[str, ...]:
    found = {value_join(value) for kind, value in codes if kind == "gtin"}
    return tuple(sorted(join for join in found if join))


def _listing_row(listing: Listing) -> _Row:
    reading = listing.reading
    return _Row(
        host=listing.host,
        category=reading.category,
        brand=key_part(reading.brand_axis) if reading.brand_axis else "",
        form=reading.form,
        product=rough_key(reading),
        variant=variant_key(reading) or "",
        axes={axis: getattr(reading, axis) for axis in AXES[reading.category]},
        joins=_joins(listing.codes),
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
                host=host,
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
    for axis in AXES[rows[0].category]:
        if len({row.axes.get(axis, "") for row in rows}.difference(NO_VALUE)) > 1:
            return True
    return False


def _hosts_by_variant(rows: Iterable[_Row]) -> Dict[str, Set[str]]:
    out: Dict[str, Set[str]] = {}
    for row in rows:
        if row.variant:
            out.setdefault(row.variant, set()).update({row.host} - {""})
    return out


def _leading_variant(variants: Mapping[str, Set[str]]) -> str:
    """Of several keys of one item: most hosts, then most words, then the first."""

    def rank(key: str) -> Tuple[int, int, str]:
        words = split_product_key(split_variant_key(key)[0])[2]
        return -len(variants[key]), -len(words), key

    return min(variants, key=rank)


def _strengths(key: str) -> FrozenSet[str]:
    value = dict(split_variant_key(key)[1]).get("strength", "none")
    return frozenset(() if value in NO_VALUE else value.split("+"))


def _targets(aliases: Iterable[Alias]) -> Dict[str, List[str]]:
    """What the aliases that start at each product point to: another product, never a
    shade or a text that is no key."""
    out: Dict[str, List[str]] = {}
    for alias in aliases:
        if alias.kind not in NAMING_ALIASES or not alias.evidence:
            continue
        if split_product_key(alias.to_key) and alias.to_key != alias.from_key:
            out.setdefault(alias.from_key, []).append(alias.to_key)
    return {product: sorted(found) for product, found in out.items()}


def _shelves(products: Iterable[str]) -> Dict[Tuple[str, str], List[Any]]:
    """The products of each category and house: key, words and form, in key order."""
    out: Dict[Tuple[str, str], List[Any]] = {}
    for product in sorted(products):
        category, brand, words, form = split_product_key(product)
        out.setdefault((category, brand), []).append((product, words, form))
    return out


def _wider(rules: Rules, shelves: Any, product: str) -> Tuple[str, ...]:
    """The other products that this name may also mean: every word of it and perhaps
    more, in its form or a texture of its form."""
    category, brand, words, form = split_product_key(product)
    own = rules_for(rules, category)
    found = []
    for key, more, other in shelves.get((category, brand), ()):
        if key != product and more >= words and refines(own, other, form):
            found.append(key)
    return tuple(found)


def _holding(shelves: Any, row: _Row, words: Any) -> Tuple[str, ...]:
    """The products of the house that hold every word of a held listing."""
    if not row.brand or not words:
        return ()
    shelf = shelves.get((row.category, row.brand), ())
    return tuple(key for key, more, _ in shelf if more >= set(words))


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


def group_pass(
    rules: Rules, listings: Any, stored: Any = (), aliases: Any = ()
) -> GroupResult:
    """One outcome per listing, in the order given, from the whole run and the stored
    rows. No answer depends on that order. The category is read from each listing."""
    listings, stored = tuple(listings), tuple(stored)
    targets = _targets(aliases)
    rows = [_listing_row(listing) for listing in listings]
    known = _stored_rows(stored)
    shelves = _shelves({row.product for row in rows + known} - {""})
    confirmed = {row.product_key for row in stored if row.confirmed}
    by_join: Dict[str, List[_Row]] = {}
    for row in rows + known:
        for join in row.joins:
            by_join.setdefault(join, []).append(row)
    clashes = {join for join, found in by_join.items() if _conflict(rules, found)}
    # what the rows of the same codes say together, once per set of codes
    together: Dict[Tuple[str, ...], Any] = {}
    for joins in {row.joins for row in rows if row.joins}:
        mates = [mate for join in joins for mate in by_join[join]]
        clash = bool(clashes.intersection(joins)) or _conflict(rules, mates)
        products = tuple(sorted({mate.product for mate in mates} - {""}))
        # counted over the rows' own keys, before any of them takes another's
        variants = _hosts_by_variant(mates)
        leading = _leading_variant(variants) if variants else ""
        hosts = [len(seen) for seen in variants.values()]
        sure = len(hosts) == 1 and hosts[0] >= 2
        keyed = len({id(mate) for mate in mates if mate.variant})
        together[joins] = (keyed, clash, products, leading, sure)

    # codes: one code on two categories, houses, forms or values of an axis holds every
    # listing that has it; else it joins them under one name, also when names differ
    keys: List[str] = []
    reasons: List[str] = []
    candidates: List[Tuple[str, ...]] = []
    joined: Set[int] = set()
    for place, (row, listing) in enumerate(zip(rows, listings)):
        key, reason, found = row.variant, listing.reading.hold, ()
        if row.joins:
            keyed, clash, products, leading, sure = together[row.joins]
            if clash:
                key, reason, found = "", "barcode_conflict", products
            elif row.variant or (row.product and sure):
                key, reason = leading, ""
                # a held listing has no key: beside it alone nothing is joined
                if keyed > bool(row.variant):
                    joined.add(place)
        keys.append(key)
        reasons.append(reason)
        candidates.append(found)

    # what the whole run says of each key
    codes: Dict[str, Set[Tuple[str, str]]] = {}
    strengths: Dict[str, Set[FrozenSet[str]]] = {}
    for key, row in [*zip(keys, rows), *((row.variant, row) for row in known)]:
        if key:
            product = split_variant_key(key)[0]
            strengths.setdefault(product, set()).add(_strengths(key))
            if row.host:
                seen = codes.setdefault(key, set())
                seen.update((join, row.host) for join in row.joins)
    # two codes on one key, and not all of them from one shop
    doubled = set()
    for key, seen in codes.items():
        if len({join for join, _ in seen}) > 1 and len({host for _, host in seen}) > 1:
            doubled.add(key)
    for place, key in enumerate(keys):
        if not key:
            continue
        product, own = split_variant_key(key)[0], _strengths(key)
        settled = place in joined or product in confirmed
        if key in doubled:
            reasons[place] = "key_conflict"
        elif any(own < other for other in strengths[product]):
            reasons[place] = "strength_partial"
        elif not settled and product not in targets:
            candidates[place] = _wider(rules, shelves, product)
            if candidates[place]:
                reasons[place] = "identity_ambiguous"

    outcomes = []
    for place, listing in enumerate(listings):
        key, reason, found = keys[place], reasons[place], candidates[place]
        if reason:
            found = found or _holding(shelves, rows[place], listing.reading.tokens)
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
) -> Side:
    """A side from a listing just read."""
    candidates = tuple(candidates)
    state = "candidates" if candidates else "held" if reading.holds else "variant"
    variant = split_variant_key(variant_key(reading)) if state == "variant" else None
    return Side(
        state=state,
        reason=reading.hold if state == "held" else "",
        product_key="" if state == "candidates" else rough_key(reading),
        axes=variant[1] if variant else (),
        marks=reading.facts,
        formula=formula,
        market=market,
        several_formulas=bool(several_formulas),
        siblings=tuple(siblings),
        candidates=candidates,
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
) -> Side:
    """A side from a stored key and the marks its listing printed. A mark that is not
    handed in is not read, also when the key shows its value."""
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
    )


def _linked(aliases: Any, one: str, other: str, kinds: Tuple[str, ...]) -> str:
    """The kind of an alias with evidence between two keys, either way, else empty."""
    for kind in kinds:
        for alias in aliases:
            ends = {alias.from_key, alias.to_key}
            if alias.kind == kind and alias.evidence and ends == {one, other}:
                return kind
    return ""


def same_product(rules: Rules, a: Side, b: Side, aliases: Any = ()) -> Answer:
    """Whether the two sides are one product. One name inside the other, or a bare form
    against its texture, is never settled here."""
    states = (a.state, b.state)
    if "held" in states:
        return Answer("unverified", "held")
    if "candidates" in states:
        return Answer("unverified", "candidates")
    if "none" in states:
        return Answer("unverified", "not_found")
    if a.product_key == b.product_key:
        return Answer("same", "one_key")
    if _linked(aliases, a.product_key, b.product_key, ("same_item",)):
        return Answer("same", "same_item")
    category, brand, words, form = split_product_key(a.product_key)
    _, other_brand, other_words, other_form = split_product_key(b.product_key)
    if brand != other_brand:
        return Answer("different", "brand_differs")
    own = rules_for(rules, category)
    editions_only = words ^ other_words <= own.lists["edition_tokens"]
    wider = words >= other_words and refines(own, form, other_form)
    if wider or (other_words >= words and refines(own, other_form, form)):
        if form != other_form:
            return Answer("unverified", "form_refines")
        return Answer("unverified", "edition_words_only" if editions_only else "subset")
    if form != other_form:
        return Answer("different", "form_differs")
    if editions_only:
        return Answer("unverified", "edition_words_only")
    return Answer("different", "words_differ")


def _marks_differ(a: Side, b: Side) -> bool:
    """True when both sides print a mark of one name and share none of its values."""
    for name in ("spf_printed", "uva_mark", "edition_word"):
        one = {value for key, value in a.marks if key == name}
        other = {value for key, value in b.marks if key == name}
        if one and other and not one & other:
            return True
    return bool(a.market and b.market and fold(a.market) != fold(b.market))


def same_formula(rules: Rules, a: Side, b: Side, aliases: Any = ()) -> Answer:
    """Whether the two sides are one formula. The printed marks of a held side count."""
    aliases = tuple(aliases)
    if a.formula and a.formula == b.formula:
        return Answer("same", "one_known_formula")
    renamed = _linked(aliases, a.product_key, b.product_key, ("renamed_same_formula",))
    if same_product(rules, a, b, aliases).value == "different" and not renamed:
        return Answer("different", "different_products")
    if a.formula and b.formula:
        return Answer("different", "known_formulas_differ")
    if _marks_differ(a, b):
        return Answer("different", "printed_marks_differ")
    return Answer("unverified", "formula_unknown")


def _axes_apart(a: Side, b: Side, aliases: Any) -> Tuple[List[str], bool]:
    """The axes on which the sides differ, and whether an axis is still open: unread on
    one side, or on both while a sibling has a value there."""
    one, other = dict(a.axes), dict(b.axes)
    valued = set()
    for key in a.siblings + b.siblings:
        sibling = split_variant_key(key)
        for axis, value in sibling[1] if sibling else ():
            if value not in NO_VALUE:
                valued.add(axis)
    apart, is_open = [], False
    for axis in dict.fromkeys([*one, *other]):
        left, right = one.get(axis, "none"), other.get(axis, "none")
        if left == right:
            is_open = is_open or (left == "unread" and axis in valued)
            continue
        ends = (a.product_key + "|" + left, b.product_key + "|" + right)
        if axis == "shade" and _linked(aliases, *ends, ("same_item",)):
            continue
        if "unread" in (left, right):
            is_open = True
        else:
            apart.append(axis)
    return apart, is_open


def same_variant(rules: Rules, a: Side, b: Side, aliases: Any = ()) -> Answer:
    """Whether the two sides are one variant; an unread axis is never taken as equal to
    a value."""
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
    return Answer("same", "all_axes_equal")


def relation(a: Side, b: Side, aliases: Any = ()) -> Answer:
    """The documented alias between the two products, of whatever kind."""
    aliases = tuple(aliases)
    one, other = a.product_key, b.product_key
    kind = _linked(aliases, one, other, PRODUCT_ALIASES) if one and other else ""
    if kind:
        return Answer("documented_alias", kind)
    return Answer("unverified", "no_alias")


def _wrong_axis(asked: Side, offered: Side, aliases: Any) -> Answer:
    apart, _ = _axes_apart(asked, offered, aliases)
    minis = [any(name == "mini" for name, _ in s.marks) for s in (asked, offered)]
    if len(apart) > 1:
        return Answer("rejected_wrong_variant", "several_axes_differ")
    if minis[0] != minis[1]:
        return Answer("rejected_wrong_variant", "mini_differs")
    if apart == ["shade"]:
        return Answer("rejected_wrong_shade", "shade_differs")
    if apart == ["size"]:
        return Answer("rejected_wrong_size", "size_differs")
    return Answer("rejected_wrong_variant", "axis_differs")


def exact_offer(rules: Rules, asked: Side, offered: Side, aliases: Any = ()) -> Answer:
    """Whether the offer is the asked variant. The key does not hold the formula: an
    offer known to be of another formula is never proven; an unknown formula stops the
    answer only when several are known to exist."""
    aliases = tuple(aliases)
    product = same_product(rules, asked, offered, aliases)
    if product.value == "different":
        return Answer("rejected_wrong_variant", product.reason)
    variant = same_variant(rules, asked, offered, aliases)
    if variant.value == "different":
        return _wrong_axis(asked, offered, aliases)
    if variant.value == "unverified":
        return variant
    formula = same_formula(rules, asked, offered, aliases)
    if formula.value == "different":
        return Answer("unverified", formula.reason)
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


def _fits(rules: Rules, reference: Reference, product: str) -> bool:
    """True when the product has the house, every word and one of the forms named."""
    parts = split_product_key(product)
    if parts is None:
        return False
    category, brand, words, form = parts
    if reference.brand_axis and brand != key_part(reference.brand_axis):
        return False
    if not words >= set(reference.tokens):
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
        asked = getattr(reference, axis, "unread")
        if asked != "unread" and key_part(asked) != value:
            return False
    return True


def resolve_reference(
    rules: Rules, reference: Reference, products: Any, variants: Any = ()
) -> Resolution:
    """What the words fit. ``candidates`` means that a person must be asked. Words that
    name no house, no product and no form fit nothing."""
    if not (reference.brand_axis or reference.tokens or reference.forms):
        return Resolution("none", (), ())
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
        return Resolution("none", (), ())
    if len(left) > 1:
        return Resolution("candidates", tuple(left), ())
    one = agreeing.get(left[0], [])
    if len(one) == 1:
        return Resolution("variant", tuple(left), tuple(one))
    return Resolution("product", tuple(left), ())
