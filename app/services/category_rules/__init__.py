"""Reading rules for makeup and skincare.

One shop title becomes a product key and a variant key; a run of listings, a pair of
listings and a shopper's own words are answered from those keys. Pure functions over
three data files: no setting, clock, network, store or log. What cannot be read safely
is held with one word, and a pair that cannot be proven is ``unverified``. Every name
that other code may use stands in ``__all__``.
"""

from .keys import (
    is_placeholder,
    product_key,
    split_variant_key,
    uva_mark,
    value_join,
    variant_key,
)
from .lists import (
    BRAND_HOLD,
    GROUP_HOLDS,
    KIND_HOLDS,
    LISTING_HOLDS,
    Form,
    Rules,
    category_of,
    load_rules,
    refines,
)
from .pairs import (
    MOST_LISTINGS,
    NAMES_OPEN,
    Alias,
    Answer,
    GroupResult,
    Listing,
    Outcome,
    PairAnswers,
    Resolution,
    Side,
    Stored,
    exact_offer,
    group_pass,
    pair_answers,
    relation,
    resolve_reference,
    same_formula,
    same_product,
    same_variant,
    side_from_key,
    side_of,
)
from .readers import (
    MOST_SHADES,
    MOST_SIGNS,
    Reading,
    Reference,
    clean_reference,
    read_listing,
)

__all__ = [
    "Alias",
    "Answer",
    "BRAND_HOLD",
    "Form",
    "GROUP_HOLDS",
    "GroupResult",
    "KIND_HOLDS",
    "LISTING_HOLDS",
    "Listing",
    "MOST_LISTINGS",
    "MOST_SHADES",
    "MOST_SIGNS",
    "NAMES_OPEN",
    "Outcome",
    "PairAnswers",
    "Reading",
    "Reference",
    "Resolution",
    "Rules",
    "Side",
    "Stored",
    "category_of",
    "clean_reference",
    "exact_offer",
    "group_pass",
    "is_placeholder",
    "load_rules",
    "pair_answers",
    "product_key",
    "read_listing",
    "refines",
    "relation",
    "resolve_reference",
    "same_formula",
    "same_product",
    "same_variant",
    "side_from_key",
    "side_of",
    "split_variant_key",
    "uva_mark",
    "value_join",
    "variant_key",
]
