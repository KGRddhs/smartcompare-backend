"""The reading rules for makeup and skincare: app/services/category_rules.

A package of pure functions reads one shop title into a form, a shade, a size, an SPF, a
strength and a pack, builds a product key and a variant key, holds what it cannot read
safely, looks at a whole run of listings, and answers for a pair of listings.

RED rows fail while the package or its data files do not exist, on an AssertionError
inside their body: the package is reached through _pkg() (find_spec plus an assertion),
every name of it through _name(), a data file or the titles file through _json().
CONTROL rows (cNN) hold before and after. c02, c03, c04 and c07 have nothing to look at
until the package exists; each says so.

l01 to l83: the word lists and the form table. kNN: one title each, the fields and the
expected key in tests/fixtures/cat_cases/rules_titles.json. s01 to s35: keys and codes,
and names or values that are hard to read. g01 to g83: a run of listings. p01 to p93:
a pair, and p42, p47, p50, p51 and p55 marks of protection in a run. f01 to f84: a
shopper's own words.
w01 to w99: no word of a listing is lost, and what is no fact is not read as one.
x01 to x04: the names, parameters and hold words other modules build on.

Every house, line, shade, code and host here is invented; hosts stand under
example.test. Hygiene: pure ASCII (Arabic words as escapes); LF in the repository.
"""

from __future__ import annotations

import ast
import dataclasses
import fnmatch
import functools
import hashlib
import importlib
import importlib.util
import inspect
import itertools
import json
import os
import re
import sys
import time
import tomllib
import unicodedata
from decimal import Decimal
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = "app.services.category_rules"
PACKAGE_REL = "app/services/category_rules"
TITLES_REL = "tests/fixtures/cat_cases/rules_titles.json"
LEXICON_REL = {
    "common": "data/category_lexicon_common.json",
    "makeup": "data/category_lexicon_makeup.json",
    "skincare": "data/category_lexicon_skincare.json",
}
LEXICON_SHA = {
    "common": "f9cbaecd073eafcb9b2b7ccdcd9303f09e2b9894044619e24a336a8aad5ee0f3",
    "makeup": "0a2f07a7a4646c9007bf7be73bd0ea536d3f01cf9d40aada0024b660957f9706",
    "skincare": "ba98b3330f424494c94501df89d6892567bc122e4b1c83ad08babbcf09a30a5d",
}
CATEGORIES = ("makeup", "skincare")
AXES = {
    "makeup": ("shade", "size", "spf", "pack"),
    "skincare": ("size", "strength", "spf", "shade", "pack"),
}
KEY_VERSION = {"makeup": "mk2", "skincare": "sc2"}
SWITCHES = ("ENABLE_EXACT_PRICE_GATE", "ENABLE_NORMALIZE_WORDS_EMPTY_FIX")

# the invented houses and lines the caller hands in
HOUSES = (
    ("nadira", ("nadira", "\u0646\u062f\u064a\u0631\u0629")),
    ("sevru", ("sevru", "\u0633\u064a\u0641\u0631\u0648")),
    ("tavri", ("tavri",)),
    ("orvanda", ("orvanda",)),
    ("durnvel", ("durnvel",)),
    ("cel77", ("cel77", "\u0633\u064a\u0644 \u0667\u0667")),
)
LINES = (
    ("halvane sunveil", "sevru", True),
    ("nim halo", "nadira", False),
)

# ---------------------------------------------------------------------------
# the form table: shade, size, SPF, strength; R requires, M may have, N never has
# ---------------------------------------------------------------------------

FORM_AXES = {
    "makeup": {
        "foundation": "RRMN",
        "foundation_powder": "RRMN",
        "foundation_stick": "RRMN",
        "cushion": "RRMN",
        "bb_cream": "RRMN",
        "cc_cream": "RRMN",
        "skin_tint": "RRMN",
        "tinted_moisturiser": "RRMN",
        "concealer": "RRNN",
        "corrector": "RRNN",
        "powder": "MRMN",
        "blush": "RMNN",
        "bronzer": "RMNN",
        "highlighter": "RMNN",
        "contour": "RMNN",
        "lipstick": "RMMN",
        "lip_gloss": "RMMN",
        "lip_tint": "RMMN",
        "lip_liner": "RMMN",
        "eyeshadow": "RMNN",
        "multi_pan": "MMNN",
        "mascara": "MMNN",
        "eyeliner": "MMNN",
        "kohl": "MMNN",
        "brow": "RMNN",
        "nail_polish": "RMNN",
        "primer": "NRMN",
        "setting_spray": "NRMN",
    },
    "skincare": {
        "cleanser": "NRNM",
        "cleanser_gel": "NRNM",
        "cleanser_foam": "NRNM",
        "cleanser_cream": "NRNM",
        "cleanser_oil": "NRNM",
        "cleanser_balm": "NRNM",
        "micellar_water": "NRNM",
        "body_wash": "NRNM",
        "shower_gel": "NRNM",
        "toner": "NRNM",
        "essence": "NRNM",
        "serum": "NRNM",
        "ampoule": "NRNM",
        "cream": "NRMM",
        "gel_cream": "NRMM",
        "gel": "NRMM",
        "lotion": "NRMM",
        "fluid": "NRMM",
        "balm": "NRMM",
        "oil": "NRMM",
        "mist": "NRMM",
        "body_lotion": "NRMM",
        "body_cream": "NRMM",
        "hand_cream": "NRMM",
        "eye_cream": "NRNM",
        "lip_balm": "NRNM",
        "mask": "NRNM",
        "sheet_mask": "NRNM",
        "exfoliant": "NRNM",
        "spot_patch": "NRNM",
        "sunscreen": "NRRM",
        "sunscreen_cream": "NRRM",
        "sunscreen_fluid": "NRRM",
        "sunscreen_gel": "NRRM",
        "sunscreen_gel_cream": "NRRM",
        "sunscreen_lotion": "NRRM",
        "sunscreen_milk": "NRRM",
        "sunscreen_serum": "NRRM",
        "sunscreen_stick": "NRRM",
        "sunscreen_spray": "NRRM",
        "sunscreen_tinted": "MRRM",
    },
}
FORM_COUNT = {"makeup": 28, "skincare": 41}
FOUNDATION_FORMS = ("foundation", "foundation_powder", "foundation_stick", "cushion")

# one phrase per form; the title is the house, one name word and the phrase
FORM_PHRASES = {
    "makeup": {
        "foundation": "Liquid Foundation",
        "foundation_powder": "Powder Foundation",
        "foundation_stick": "Foundation Stick",
        "cushion": "Cushion Foundation",
        "bb_cream": "BB Cream",
        "cc_cream": "CC Cream",
        "skin_tint": "Skin Tint",
        "tinted_moisturiser": "Tinted Moisturiser",
        "concealer": "Concealer",
        "corrector": "Colour Corrector",
        "powder": "Loose Powder",
        "blush": "Blusher",
        "bronzer": "Bronzer",
        "highlighter": "Highlighter",
        "contour": "Contour",
        "lipstick": "Lipstick",
        "lip_gloss": "Lip Gloss",
        "lip_tint": "Tinted Lip Balm",
        "lip_liner": "Lip Liner",
        "eyeshadow": "Eye Shadow",
        "multi_pan": "Eyeshadow Palette",
        "mascara": "Mascara",
        "eyeliner": "Eye Pencil",
        "kohl": "Kajal",
        "brow": "Brow Gel",
        "nail_polish": "Gel Polish",
        "primer": "Primer",
        "setting_spray": "Fixing Spray",
    },
    "skincare": {
        "cleanser": "Face Wash",
        "cleanser_gel": "Gel Cleanser",
        "cleanser_foam": "Foaming Cleanser",
        "cleanser_cream": "Cream Cleanser",
        "cleanser_oil": "Cleansing Oil",
        "cleanser_balm": "Cleansing Balm",
        "micellar_water": "Micellar Water",
        "body_wash": "Body Wash",
        "shower_gel": "Shower Gel",
        "toner": "Toner",
        "essence": "Essence",
        "serum": "Booster",
        "ampoule": "Ampoule",
        "cream": "Face Cream",
        "gel_cream": "Gel Cream",
        "gel": "Gel",
        "lotion": "Face Lotion",
        "fluid": "Fluid",
        "balm": "Balm",
        "oil": "Face Oil",
        "mist": "Face Mist",
        "body_lotion": "Cream Body Lotion",
        "body_cream": "Foot Cream",
        "hand_cream": "Hand Cream",
        "eye_cream": "Eye Serum",
        "lip_balm": "Lip Balm",
        "mask": "Clay Mask",
        "sheet_mask": "Sheet Mask",
        "exfoliant": "Scrub",
        "spot_patch": "Pimple Patch",
        "sunscreen": "Sunscreen SPF50",
        "sunscreen_cream": "Sun Cream SPF50",
        "sunscreen_fluid": "Sunscreen Fluid SPF50",
        "sunscreen_gel": "Sun Gel SPF50",
        "sunscreen_gel_cream": "Sun Gel Cream SPF50",
        "sunscreen_lotion": "Sunscreen Lotion SPF50",
        "sunscreen_milk": "Sun Milk SPF50",
        "sunscreen_serum": "Sun Serum SPF50",
        "sunscreen_stick": "Sun Stick SPF50",
        "sunscreen_spray": "Sunscreen Spray SPF50",
        "sunscreen_tinted": "Tinted Sunscreen SPF50",
    },
}
#: how many phrases of the Arabic table name a form of each category
ARABIC_PHRASES = {"makeup": 33, "skincare": 40}
REFINING = {
    "makeup": (),
    "skincare": (
        ("cleanser_gel", "cleanser"),
        ("cleanser_foam", "cleanser"),
        ("cleanser_cream", "cleanser"),
        ("cleanser_oil", "cleanser"),
        ("cleanser_balm", "cleanser"),
        ("sunscreen_cream", "sunscreen"),
        ("sunscreen_fluid", "sunscreen"),
        ("sunscreen_gel", "sunscreen"),
        ("sunscreen_gel_cream", "sunscreen"),
        ("sunscreen_lotion", "sunscreen"),
        ("sunscreen_milk", "sunscreen"),
        ("sunscreen_serum", "sunscreen"),
        ("sunscreen_stick", "sunscreen"),
        ("sunscreen_spray", "sunscreen"),
    ),
}
BORDERS = {
    "Tinted Sunscreen": "skincare",
    "Tinted Moisturiser": "makeup",
    "Skin Tint": "makeup",
    "BB Cream": "makeup",
    "CC Cream": "makeup",
    "Tinted Lip Balm": "makeup",
    "Lip Balm": "skincare",
    "Makeup Remover": "skincare",
    "Body Wash": "skincare",
    "Body Lotion": "skincare",
    "Gift Card": None,
}
OTHER_PRODUCTS = (
    "shampoo",
    "conditioner",
    "hair",
    "deodorant",
    "body mist",
    "body spray",
    "eau de parfum",
    "eau de toilette",
    "brush",
    "sponge",
    "sharpener",
    "bag",
    "roller",
    "device",
    "led mask",
)

# ---------------------------------------------------------------------------
# the hold words, in their order
# ---------------------------------------------------------------------------

KIND_HOLDS = ("kit", "set", "tester", "sample")
LISTING_HOLDS = (
    "multi_pack",
    "arabic_unmapped",
    "form_unknown",
    "shade_or_size_unclear",
    "unit_unclear",
    "multi_size",
    "size_implausible",
    "mini_no_size",
    "size_not_read",
    "spf_unexpected",
    "spf_not_read",
    "shade_unexpected",
    "shade_not_read",
    "identity_empty",
    "one_form_word",
)
BRAND_HOLD = "brand_unclear"
GROUP_HOLDS = (
    "barcode_conflict",
    "key_conflict",
    "strength_partial",
    "identity_ambiguous",
    "key_outdated",
)

# ---------------------------------------------------------------------------
# codes: good check digits, one bad check digit, a placeholder. None begins with 952,
# the number for examples: such a code joins nothing
# ---------------------------------------------------------------------------

CODE_A = "1401000006013"
CODE_B = "1401000006020"
CODE_8 = "95200019"
CODE_12 = "510000000011"
CODE_14 = "11401000006010"
CODE_BAD = "1401000006014"
#: its check digit is good, and it begins as no number of a shop does
PLACEHOLDER = "4" * 13

# ---------------------------------------------------------------------------
# titles
# ---------------------------------------------------------------------------

#: the places whose word stays in the key of a sunscreen that prints its SPF
SUN_PLACES = ("hand", "lip", "foot", "scalp")
#: k84 is a row of its own: it reads no expected key
TITLE_IDS = tuple("K%02d" % n for n in range(1, 636) if n != 84)
#: long titles, each of a shape that repeats what one step reads
LONG_TITLES = {
    "words": ("makeup", "Nadira Velvet Foundation " * 800),
    "grams": ("makeup", "Nadira Blush " + "5g " * 26700),
    "millilitres": (
        "makeup",
        "Nadira Foundation " + " ".join("%dml" % n for n in range(11900)),
    ),
    "percents": ("skincare", "Sevru Cream " + "urea 5% " * 50000),
    "sun words": ("skincare", "Sevru " + "sunscreen " * 4000),
    "references": ("makeup", "Nadira " + "&zz;" * 20000 + "1"),
    "a joined number": ("skincare", "Sevru Calm Cream " + "1.5" * 14000),
}
#: for each title: more than twenty times what it needs, so a slow machine passes; a
#: step that sets each amount or percent against each other one needs longer still
LONG_SECONDS = {
    "words": 8.0,
    "grams": 12.0,
    "millilitres": 10.0,
    "percents": 48.0,
    "sun words": 8.0,
    "references": 11.0,
    "a joined number": 6.0,
}
HARD_TITLES = (
    ("makeup", {"title": "Nadira Velvet/Plush #Halo Foundation 30ml | Rose/Dune"}),
    (
        "makeup",
        {
            "title": "Velvet Foundation 30ml",
            "brand_text": "Wexu/Dalv|House",
            "shade_text": "Rose/Dune #4|Bay",
        },
    ),
    ("skincare", {"title": "Sevru Calm/Rest | #Deep Cream 50ml"}),
)
#: a house whose own name holds characters that no key may hold
ODD_HOUSE = (("tavri/lune|house", ("tavri",)),)

# a house or a line whose spelling holds a sign: brands, lines, title, and the house,
# the words and the form of its key
SIGNED_NAMES = {
    "a_dot": (
        (("dr tavri", ("Dr. Tavri",)),),
        (),
        "Dr.Tavri Calm Cream 50ml",
        "dr-tavri|calm|cream",
    ),
    "an_ampersand": (
        (("tavri co", ("Tavri & Co",)),),
        (),
        "Tavri &Co Calm Cream 50ml",
        "tavri-co|calm|cream",
    ),
    "a_hyphen_between_blanks": (
        (("nadira lune", ("Nadira - Lune",)),),
        (),
        "Nadira Lune Calm Cream 50ml",
        "nadira-lune|calm|cream",
    ),
    "a_line": (
        (),
        (("No. 64 Veil", "sevru", False),),
        "No.64 Veil Cream 50ml",
        "sevru|64-no-veil|cream",
    ),
}

# ---------------------------------------------------------------------------
# pairs: category, side a, side b, aliases, and the five answers in the order
# same product, same formula, same variant, relation, exact offer (a is asked)
# ---------------------------------------------------------------------------

CALM = {"title": "Sevru Calm Cream 50ml"}
CALM_KEY = "skincare|sevru|calm|cream"
CALM_SPF30 = "skincare|sevru|calm|cream|50ml|unread|spf30|none|retail"
CALM_SERUM = {"title": "Sevru Calm Serum 30ml"}
CALM_NIGHT_SERUM = {"title": "Sevru Calm Night Serum 30ml"}
CALM_MINI = {"title": "Sevru Calm Cream Mini 20ml"}
CLOVER = {"title": "Sevru Dawn Shade Oak + Clover Sunscreen SPF50 50ml"}
NIACINAMIDE = {"title": "Sevru Dawn Shade Oak + Niacinamide Sunscreen SPF50 50ml"}
CLOVER_KEY = "skincare|sevru|clover-dawn-oak-shade|sunscreen"
NIACINAMIDE_KEY = "skincare|sevru|dawn-niacinamide-oak-shade|sunscreen"
T8_ORIGINAL = {"title": "Sevru Glycolic Acid 6% + T8 Original Serum 30ml"}
T8_THISTLES = {"title": "Sevru Glycolic Acid 6% + T8 with Thistles Serum 30ml"}
LIGHT_CLEANSER = {"title": "Sevru Lightweight Cleanser 210ml"}
CREAM_CLEANSER = {"title": "Sevru Cream Cleanser 210ml"}
VELVET_265 = {"title": "Nadira Velvet Foundation 265 30ml"}
VELVET_BEIGE = {"title": "Nadira Velvet Foundation 30ml - Warm Beige"}
VELVET_KEY = "makeup|nadira|velvet|foundation"
SHADE_CODE = "makeup|nadira|velvet|foundation|c:265"
SHADE_NAME = "makeup|nadira|velvet|foundation|n:warm-beige"

ONE_VARIANT = (
    "same one_key",
    "unverified formula_unknown",
    "same all_axes_equal",
    "unverified no_alias",
    "proven all_axes_equal",
)
OPEN_AXIS = (
    "same one_key",
    "unverified formula_unknown",
    "unverified axis_unread",
    "unverified no_alias",
    "unverified axis_unread",
)
#: something that is no size was handed in for a side
HANDED_IN = (
    "same one_key",
    "unverified formula_unknown",
    "unverified shade_handed_in",
    "unverified no_alias",
    "unverified shade_handed_in",
)
OPEN_SUBSET = (
    "unverified subset",
    "unverified formula_unknown",
    "unverified subset",
    "unverified no_alias",
    "unverified subset",
)
OPEN_FORM = (
    "unverified form_refines",
    "unverified formula_unknown",
    "unverified form_refines",
    "unverified no_alias",
    "unverified form_refines",
)
OPEN_EDITION = (
    "unverified edition_words_only",
    "different printed_marks_differ",
    "unverified edition_words_only",
    "unverified no_alias",
    "unverified edition_words_only",
)
#: a tie on file alone keeps two names from being two products: all but the relation
TIED = (
    "unverified tie_on_file",
    "unverified formula_unknown",
    "unverified tie_on_file",
    "unverified no_alias",
    "unverified tie_on_file",
)
#: neither name stands in the other, and no name word on each side tells them apart
OTHER_WORDS = (
    "unverified names_not_settled",
    "unverified formula_unknown",
    "unverified names_not_settled",
    "unverified no_alias",
    "unverified names_not_settled",
)
TWO_AREAS = (
    "different words_differ",
    "different different_products",
    "different words_differ",
    "unverified no_alias",
    "rejected_wrong_variant words_differ",
)
#: each name holds a name word that the other one lacks
OTHER_NAMES = TWO_AREAS
OTHER_FORM = (
    "different form_differs",
    "different different_products",
    "different form_differs",
    "unverified no_alias",
    "rejected_wrong_variant form_differs",
)
OTHER_BRAND = (
    "different brand_differs",
    "different different_products",
    "different brand_differs",
    "unverified no_alias",
    "rejected_wrong_variant brand_differs",
)
WRONG_SHADE = (
    "same one_key",
    "unverified formula_unknown",
    "different axis_differs",
    "unverified no_alias",
    "rejected_wrong_shade shade_differs",
)
WRONG_SIZE = (
    "same one_key",
    "unverified formula_unknown",
    "different axis_differs",
    "unverified no_alias",
    "rejected_wrong_size size_differs",
)
WRONG_AXIS = (
    "same one_key",
    "unverified formula_unknown",
    "different axis_differs",
    "unverified no_alias",
    "rejected_wrong_variant axis_differs",
)
ONE_HELD = (
    "unverified held",
    "unverified formula_unknown",
    "unverified held",
    "unverified no_alias",
    "unverified held",
)
SEVERAL_FIT = (
    "unverified candidates",
    "unverified formula_unknown",
    "unverified candidates",
    "unverified no_alias",
    "unverified candidates",
)
NONE_FITS = (
    "unverified not_found",
    "unverified formula_unknown",
    "unverified not_found",
    "unverified no_alias",
    "unverified not_found",
)
NO_VARIANT = (
    "same one_key",
    "unverified formula_unknown",
    "unverified no_variant",
    "unverified no_alias",
    "unverified no_variant",
)
OTHER_MARKS = (
    "same one_key",
    "different printed_marks_differ",
    "same all_axes_equal",
    "unverified no_alias",
    "unverified printed_marks_differ",
)
OTHER_GRADES = (
    "same one_key",
    "different printed_marks_differ",
    "different axis_differs",
    "unverified no_alias",
    "rejected_wrong_variant axis_differs",
)

PAIRS = {
    "p01_subset": ("skincare", CALM_SERUM, CALM_NIGHT_SERUM, (), OPEN_SUBSET),
    "p01_turned": ("skincare", CALM_NIGHT_SERUM, CALM_SERUM, (), OPEN_SUBSET),
    "p01_no_word": (
        "skincare",
        {"title": "Sevru Cream 50ml"},
        CALM,
        (),
        OPEN_SUBSET,
    ),
    "p02_new": (
        "makeup",
        {"title": "Nadira Twin Original Foundation 7K4 30ml"},
        {"title": "Nadira Twin New Foundation 7K4 30ml"},
        (),
        OPEN_EDITION,
    ),
    "p02_new_formula": (
        "skincare",
        {"title": "Sevru Calm Original Serum 30ml"},
        {"title": "Sevru Calm New Formula Serum 30ml"},
        (),
        OPEN_EDITION,
    ),
    "p03_t8": ("skincare", T8_ORIGINAL, T8_THISTLES, (), OTHER_WORDS),
    "p03_two_areas": (
        "skincare",
        {"title": "Sevru Calm Face Lotion 50ml"},
        # the shop's own word for the kind: a hand is no second sign
        {"title": "Sevru Calm Hand Lotion 50ml", "kind_text": "skincare"},
        (),
        TWO_AREAS,
    ),
    "p03_one_claim": (
        "skincare",
        {"title": "Sevru Calm Lotion Oil Free 50ml", "formula": "formula-1"},
        {"title": "Sevru Calm Lotion 50ml", "formula": "formula-1"},
        (),
        (
            "unverified subset",
            "unverified printed_marks_differ",
            "unverified subset",
            "unverified no_alias",
            "unverified subset",
        ),
    ),
    "p04_texture": (
        "skincare",
        {"title": "Sevru Aqua Sunscreen SPF50 50ml"},
        {"title": "Sevru Aqua Sunscreen Fluid SPF50 50ml"},
        (),
        OPEN_FORM,
    ),
    "p05_cleansers": ("skincare", LIGHT_CLEANSER, CREAM_CLEANSER, (), OTHER_FORM),
    "p06_spf_unread": (
        "skincare",
        CALM,
        {"title": "Sevru Calm Cream SPF30 50ml"},
        (),
        OPEN_AXIS,
    ),
    "p07_both_unread": ("skincare", CALM, CALM, (), ONE_VARIANT),
    "p07_sibling_has_one": (
        "skincare",
        {"title": "Sevru Calm Cream 50ml", "siblings": (CALM_SPF30,)},
        CALM,
        (),
        OPEN_AXIS,
    ),
    "p07_sibling_has_none": (
        "skincare",
        {
            "title": "Sevru Calm Cream 50ml",
            "siblings": (CALM_KEY + "|100ml|unread|unread|none|retail",),
        },
        CALM,
        (),
        ONE_VARIANT,
    ),
    "p08_same_item": (
        "skincare",
        CLOVER,
        NIACINAMIDE,
        (("same_item", CLOVER_KEY, NIACINAMIDE_KEY, "house notice"),),
        (
            "same same_item",
            "unverified formula_unknown",
            "same all_axes_equal",
            "documented_alias same_item",
            "proven all_axes_equal",
        ),
    ),
    "p08_successor": (
        "skincare",
        CLOVER,
        NIACINAMIDE,
        (("successor", CLOVER_KEY, NIACINAMIDE_KEY, "house notice"),),
        (*TIED[:3], "documented_alias successor", TIED[4]),
    ),
    "p08_no_evidence": (
        "skincare",
        CLOVER,
        NIACINAMIDE,
        (("same_item", CLOVER_KEY, NIACINAMIDE_KEY, ""),),
        OTHER_NAMES,
    ),
    "p09_renamed": (
        "skincare",
        CLOVER,
        NIACINAMIDE,
        (("renamed_same_formula", CLOVER_KEY, NIACINAMIDE_KEY, "house notice"),),
        (*TIED[:3], "documented_alias renamed_same_formula", TIED[4]),
    ),
    "p10_one_formula": (
        "skincare",
        {"title": "Sevru Calm Cream 50ml", "formula": "formula-1"},
        {"title": "Sevru Calm Cream 50ml", "formula": "formula-1"},
        (),
        (
            "same one_key",
            "same one_known_formula",
            "same all_axes_equal",
            "unverified no_alias",
            "proven all_axes_equal",
        ),
    ),
    "p10_two_formulas": (
        "skincare",
        {"title": "Sevru Calm Cream 50ml", "formula": "formula-1"},
        {"title": "Sevru Calm Cream 50ml", "formula": "formula-2"},
        (),
        (
            "same one_key",
            "different known_formulas_differ",
            "same all_axes_equal",
            "unverified no_alias",
            "unverified known_formulas_differ",
        ),
    ),
    "p11_shade": (
        "makeup",
        VELVET_265,
        {"title": "Nadira Velvet Foundation 385 30ml"},
        (),
        WRONG_SHADE,
    ),
    "p11_size": (
        "makeup",
        VELVET_265,
        {"title": "Nadira Velvet Foundation 265 50ml"},
        (),
        WRONG_SIZE,
    ),
    "p11_spf": (
        "makeup",
        {"title": "Nadira Velvet Foundation SPF15 265 30ml"},
        {"title": "Nadira Velvet Foundation SPF20 265 30ml"},
        (),
        (
            "same one_key",
            "different printed_marks_differ",
            "different axis_differs",
            "unverified no_alias",
            "rejected_wrong_variant axis_differs",
        ),
    ),
    "p11_strength": (
        "skincare",
        {"title": "Sevru UreaTarn 5% Lotion 240ml"},
        {"title": "Sevru UreaTarn 10% Lotion 240ml"},
        (),
        WRONG_AXIS,
    ),
    "p11_pack": (
        "skincare",
        CALM,
        {"title": "Sevru Calm Cream Refill 50ml"},
        (),
        WRONG_AXIS,
    ),
    "p11_two_apart": (
        "makeup",
        VELVET_265,
        {"title": "Nadira Velvet Foundation 385 50ml"},
        (),
        (
            "same one_key",
            "unverified formula_unknown",
            "different axis_differs",
            "unverified no_alias",
            "rejected_wrong_variant several_axes_differ",
        ),
    ),
    "p12_mini": (
        "skincare",
        CALM_MINI,
        CALM,
        (),
        (
            "same one_key",
            "unverified formula_unknown",
            "different axis_differs",
            "unverified no_alias",
            "rejected_wrong_variant mini_differs",
        ),
    ),
    "p12_two_minis": (
        "skincare",
        CALM_MINI,
        {"title": "Sevru Calm Cream Mini 15ml"},
        (),
        WRONG_SIZE,
    ),
    "p13_several_formulas": (
        "skincare",
        CALM,
        {"title": "Sevru Calm Cream 50ml", "several_formulas": True},
        (),
        (
            "same one_key",
            "unverified formula_unknown",
            "same all_axes_equal",
            "unverified no_alias",
            "unverified formula_unknown",
        ),
    ),
    "p13_asked_side": (
        "skincare",
        {"title": "Sevru Calm Cream 50ml", "several_formulas": True},
        CALM,
        (),
        (
            "same one_key",
            "unverified formula_unknown",
            "same all_axes_equal",
            "unverified no_alias",
            "unverified formula_unknown",
        ),
    ),
    "p13_offered_known": (
        "skincare",
        {"title": "Sevru Calm Cream 50ml", "several_formulas": True},
        {"title": "Sevru Calm Cream 50ml", "formula": "formula-1"},
        (),
        ONE_VARIANT,
    ),
    "p16_no_alias": ("makeup", VELVET_265, VELVET_BEIGE, (), WRONG_SHADE),
    "p16_shade_alias": (
        "makeup",
        VELVET_265,
        VELVET_BEIGE,
        (("same_item", SHADE_NAME, SHADE_CODE, "one listing prints both"),),
        ONE_VARIANT,
    ),
    "p16_no_evidence": (
        "makeup",
        VELVET_265,
        VELVET_BEIGE,
        (("same_item", SHADE_NAME, SHADE_CODE, ""),),
        WRONG_SHADE,
    ),
    "p18_uva_marks": (
        "skincare",
        {"title": "Sevru Calm Sunscreen SPF50 PA+++ 50ml"},
        {"title": "Sevru Calm Sunscreen SPF50 PA++++ 50ml"},
        (),
        OTHER_GRADES,
    ),
    "p18_a_phrase_on_both": (
        "skincare",
        {"title": "Sevru Calm Sunscreen SPF50 PA+++ Broad Spectrum 50ml"},
        {"title": "Sevru Calm Sunscreen SPF50 PA++++ Broad Spectrum 50ml"},
        (),
        OTHER_GRADES,
    ),
    "p18_one_grade": (
        "skincare",
        {"title": "Sevru Calm Sunscreen SPF50 PA+++ Broad Spectrum 50ml"},
        {"title": "Sevru Calm Sunscreen SPF50 PA+++ 50ml"},
        (),
        OPEN_AXIS,
    ),
    "p18_a_grade_and_a_phrase": (
        "skincare",
        {"title": "Sevru Calm Sunscreen SPF50 PA+++ 50ml"},
        {"title": "Sevru Calm Sunscreen SPF50 Broad Spectrum 50ml"},
        (),
        OPEN_AXIS,
    ),
    "p18_two_grades_and_one": (
        "skincare",
        {"title": "Sevru Calm Sunscreen SPF50 PA+++ PA++++ 50ml"},
        {"title": "Sevru Calm Sunscreen SPF50 PA++++ 50ml"},
        (),
        (
            "unverified held",
            "different printed_marks_differ",
            "unverified held",
            "unverified no_alias",
            "unverified held",
        ),
    ),
    "p15_held_formula": (
        "makeup",
        {"title": "Nadira Velvet Foundation 265", "formula": "formula-1"},
        {"title": "Nadira Velvet Foundation 265 30ml", "formula": "formula-1"},
        (),
        ONE_HELD,
    ),
    "p15_outdated": (
        "skincare",
        {"key": CALM_KEY + "|50ml|unread|unread|none|retail", "key_version": "sc0"},
        CALM,
        (),
        (
            "unverified key_outdated",
            "unverified formula_unknown",
            "unverified key_outdated",
            "unverified no_alias",
            "unverified key_outdated",
        ),
    ),
    "p15_markets": (
        "skincare",
        {"title": "Sevru Calm Cream 50ml", "market": "BH"},
        {"title": "Sevru Calm Cream 50ml", "market": "SA"},
        (),
        OTHER_MARKS,
    ),
    "p15_brands": (
        "skincare",
        CALM,
        {"title": "Tavri Calm Cream 50ml"},
        (),
        OTHER_BRAND,
    ),
    "p15_held": (
        "makeup",
        {"title": "Nadira Velvet Foundation 265"},
        VELVET_265,
        (),
        ONE_HELD,
    ),
    "p15_held_marks": (
        "skincare",
        {"title": "Halvane Sunveil All Day Fluid SPF 50"},
        {"title": "Halvane Sunveil 270 All Day Fluid SPF 50+"},
        (),
        (
            "unverified held",
            "different printed_marks_differ",
            "unverified held",
            "unverified no_alias",
            "unverified held",
        ),
    ),
    "p15_candidates": (
        "skincare",
        {"key": "", "candidates": (CALM_KEY,)},
        CALM,
        (),
        SEVERAL_FIT,
    ),
    "p15_not_found": ("skincare", CALM, {"key": ""}, (), NONE_FITS),
    "p15_held_first": (
        "skincare",
        {"key": "", "candidates": (CALM_KEY,)},
        {"title": "Sevru Calm Cream"},
        (),
        ONE_HELD,
    ),
    "p15_candidates_first": (
        "skincare",
        {"key": ""},
        {"key": "", "candidates": (CALM_KEY,)},
        (),
        SEVERAL_FIT,
    ),
    "p15_no_variant": ("skincare", {"key": CALM_KEY}, CALM, (), NO_VARIANT),
    "p24_day_and_night": (
        "skincare",
        {"title": "Sevru AM Lotion 55ml"},
        {"title": "Sevru PM Lotion 55ml"},
        (),
        OTHER_NAMES,
    ),
    "p24_two_actives": ("skincare", CLOVER, NIACINAMIDE, (), OTHER_NAMES),
    "p24_each_word_and_more": (
        "skincare",
        {"title": "Sevru Calm Rich Cream 50ml"},
        {"title": "Sevru Calm Night Rich Cream 50ml"},
        (),
        OPEN_SUBSET,
    ),
}

# more pairs, which p14 reads from either side: each stands for one kind of doubt
WALKS = {
    "two_houses_one_number": (
        "makeup",
        {"title": "Nadira Nim Halo Foundation 265 30ml"},
        {"title": "Tavri 28H Dune Foundation 265 30ml"},
        (),
    ),
    "one_size_missing": (
        "makeup",
        {"title": "Nadira Velvet Foundation", "shade_text": "137"},
        {
            "title": "Nadira Velvet Foundation",
            "shade_text": "137",
            "size_value": 30,
            "size_unit": "ml",
            "spf_text": "SPF13",
        },
        (),
    ),
    "two_houses_two_numbers": (
        "makeup",
        {"title": "Nadira Nim Halo Foundation 347 30ml"},
        {"title": "Tavri Matte Cinder Foundation 320 30ml"},
        (),
    ),
    "two_shade_names": (
        "makeup",
        {"title": "Nadira Sheer Foundation 30ml - Rosal"},
        {"title": "Nadira Sheer Foundation 30ml - Varnel"},
        (),
    ),
    "a_mini_with_no_size": (
        "makeup",
        {"title": "Orvanda Hazy Veil Foundation Mini 717G"},
        {"title": "Orvanda Hazy Veil Foundation Mini 717G"},
        (),
    ),
    "old_and_new": (
        "makeup",
        {"title": "Nadira Twin Thread Original Foundation 7K4 30ml"},
        {"title": "Nadira Twin Thread New Foundation 7K4 30ml"},
        (),
    ),
    "two_options": (
        "makeup",
        {"title": "Nadira Sheer Foundation 30ml", "option_text": "Rosal"},
        {"title": "Nadira Sheer Foundation 30ml", "option_text": "Tovel"},
        (),
    ),
    "a_renamed_label": (
        "skincare",
        CLOVER,
        NIACINAMIDE,
        (("same_item", CLOVER_KEY, NIACINAMIDE_KEY, "house notice"),),
    ),
    "a_successor": (
        "skincare",
        CLOVER,
        NIACINAMIDE,
        (("successor", CLOVER_KEY, NIACINAMIDE_KEY, "house notice"),),
    ),
    "two_names_of_one_line": (
        "skincare",
        NIACINAMIDE,
        {"title": "Sevru Dawn Shade Lake-Cool Oak + B3 Sunscreen SPF50 50ml"},
        (),
    ),
    "one_label_longer": (
        "skincare",
        {"title": "Halvane Sunveil All Day Fluid SPF 50 50ml", "market": "BH"},
        {
            "title": "Halvane Sunveil 270 All Day Fluid SPF 50+ 50ml",
            "market": "SA",
        },
        (),
    ),
    "day_and_night": (
        "skincare",
        {"title": "Sevru AM Lotion 55ml"},
        {"title": "Sevru PM Lotion 55ml"},
        (),
    ),
    "two_cleansers": ("skincare", LIGHT_CLEANSER, CREAM_CLEANSER, ()),
    "tinted_and_plain": (
        "skincare",
        {"title": "Sevru Day Sunscreen SPF50 45ml", "option_text": "Tinted Medium"},
        {"title": "Sevru Day Sunscreen SPF50 45ml", "option_text": "Aqua Guard"},
        (),
    ),
    "two_markets": (
        "skincare",
        {
            "title": "CEL77 Amber-Loom Hill-Fen Sun Milk SPF50+ PA++++ 50ml",
            "market": "KR",
        },
        {"title": "CEL77 Amber-Loom Hill-Fen Sun Milk UV SPF50 50ml", "market": "US"},
        (),
    ),
    "two_lines": (
        "skincare",
        {"title": "Durnvel Dense Slate Sunscreen Lotion SPF50 50ml", "market": "US"},
        {
            "title": "Durnvel Long Lasting Soft Feel Sunscreen Gel Cream SPF50+ 50ml",
            "market": "GCC",
        },
        (),
    ),
    "rinse_off_and_leave_on": (
        "skincare",
        {"title": "Sevru Ostrevane Body Wash 480ml"},
        {"title": "Sevru Ostrevane Body Lotion 180ml"},
        (),
    ),
    "grams_and_millilitres": (
        "skincare",
        {"title": "Sevru Ostrevane Cream 320g"},
        {"title": "Sevru Ostrevane Lotion 450ml"},
        (),
    ),
    "two_strengths": (
        "skincare",
        {"title": "Durnvel UreaTarn 5% Lotion 240ml"},
        {"title": "Durnvel UreaTarn 10% Lotion 240ml"},
        (),
    ),
    "two_endings": ("skincare", T8_ORIGINAL, T8_THISTLES, ()),
    "a_label_without_house_or_size": (
        "skincare",
        {"title": "Hill-Fen Sun Milk SPF50+ PA++++"},
        {"title": "Hill-Fen Sun Milk UV SPF50"},
        (),
    ),
    "a_mini_and_the_full_size": ("skincare", CALM_MINI, CALM, ()),
}
#: two products of one key: without a list the shade of the first stays in its name
PAIRS["p87_shade_handed_in"] = (
    "makeup",
    {"title": "Nadira Halo Lipstick - Rosal", "option_text": "Rosal"},
    {"title": "Nadira Halo Rosal Lipstick", "option_text": "Rosal"},
    (),
    HANDED_IN,
)

PRODUCT_DIFFERENT = ("brand_differs", "form_differs", "words_differ")
PRODUCT_OPEN = (
    "held",
    "candidates",
    "not_found",
    "form_refines",
    "edition_words_only",
    "subset",
    "names_not_settled",
    "tie_on_file",
    "key_outdated",
)
FORMULA_DIFFERENT = (
    "different_products",
    "known_formulas_differ",
    "printed_marks_differ",
)
OFFER_DIFFERENT = ("axis_differs", "several_axes_differ", "mini_differs")
OFFER_OPEN = (
    "axis_unread",
    "no_variant",
    "formula_unknown",
    "known_formulas_differ",
    "printed_marks_differ",
    "shade_handed_in",
)
FUNCTIONS = (
    "same_product",
    "same_formula",
    "same_variant",
    "relation",
    "exact_offer",
)
ANSWER_WORDS = {
    "same_product": {
        "same": ("one_key", "same_item"),
        "different": PRODUCT_DIFFERENT,
        "unverified": PRODUCT_OPEN,
    },
    "same_formula": {
        "same": ("one_known_formula",),
        "different": FORMULA_DIFFERENT,
        "unverified": ("formula_unknown", "printed_marks_differ"),
    },
    "same_variant": {
        "same": ("all_axes_equal",),
        "different": ("axis_differs",) + PRODUCT_DIFFERENT,
        "unverified": ("axis_unread", "no_variant", "shade_handed_in") + PRODUCT_OPEN,
    },
    "relation": {
        "documented_alias": ("same_item", "successor", "renamed_same_formula"),
        "unverified": ("no_alias",),
    },
    "exact_offer": {
        "proven": ("all_axes_equal",),
        "rejected_wrong_shade": ("shade_differs",),
        "rejected_wrong_size": ("size_differs",),
        "rejected_wrong_variant": OFFER_DIFFERENT + PRODUCT_DIFFERENT,
        "unverified": OFFER_OPEN + PRODUCT_OPEN,
    },
}

# ---------------------------------------------------------------------------
# the names other modules build on
# ---------------------------------------------------------------------------

SIGNATURES = {
    "load_rules": "(category, *, brands=(), lines=(), beauty_houses=())",
    "refines": "(rules, special, general)",
    "category_of": "(text)",
    "read_listing": (
        "(rules, *, title, option_text='', brand_text='', shade_text='', "
        "size_value=None, size_unit='', spf_text='', shades=(), form_text='', "
        "kind_text='')"
    ),
    "product_key": "(reading)",
    "variant_key": "(reading)",
    "split_variant_key": "(key)",
    "uva_mark": "(rules, key)",
    "value_join": "(code)",
    "is_placeholder": "(code)",
    "group_pass": "(rules, listings, stored=(), aliases=())",
    "side_of": (
        "(reading, *, formula='', market='', several_formulas=False, "
        "siblings=(), candidates=(), hold='', maker_ref='')"
    ),
    "side_from_key": (
        "(rules, key='', *, marks=(), formula='', market='', "
        "several_formulas=False, siblings=(), candidates=(), key_version='', "
        "maker_ref='')"
    ),
    "same_product": "(rules, a, b, aliases=())",
    "same_formula": "(rules, a, b, aliases=())",
    "same_variant": "(rules, a, b, aliases=())",
    "relation": "(a, b, aliases=())",
    "exact_offer": "(rules, asked, offered, aliases=())",
    "pair_answers": "(rules, a, b, aliases=())",
    "clean_reference": "(rules, text)",
    "resolve_reference": "(rules, reference, products, variants=())",
}
MADE_BY_CALLERS = {
    "Listing": "(ref, host, reading, codes=())",
    "Stored": (
        "(product_key, variant_key='', hosts=(), codes=(), confirmed=False, "
        "key_version='')"
    ),
    "Alias": "(kind, from_key, to_key, evidence, key_version='')",
}
CLASSES = tuple(MADE_BY_CALLERS) + (
    "Rules",
    "Form",
    "Reading",
    "Outcome",
    "GroupResult",
    "Side",
    "Answer",
    "PairAnswers",
    "Reference",
    "Resolution",
)
HOLD_NAMES = ("KIND_HOLDS", "LISTING_HOLDS", "BRAND_HOLD", "GROUP_HOLDS")

# ---------------------------------------------------------------------------
# what the control rows look at
# ---------------------------------------------------------------------------

FRAGRANCE_REL = "data/fragrance_lexicon.json"
FRAGRANCE_SHA = "97fa8e2ac4ee65435556deb8e2333aa9b170fb176be1437c6fca53bb13253f28"
REGISTRY_REL = "scripts/kb_import_categories.py"
REGISTRY_ENTRIES = (
    ("perfume", "PerfumeModule"),
    ("makeup", "NotLiveModule"),
    ("skincare", "NotLiveModule"),
)
#: files of app/ and scripts/ that may name the package, by exact path: a script that
#: counts listings and stores nothing
MAY_NAME_THE_PACKAGE = ("scripts/feed_beauty_count.py",)
#: deploy files that may watch the package's files, by exact path: that of the script
MAY_WATCH_THE_PACKAGE = ("railway.feedwalker.json",)
AREA = (
    PACKAGE_REL + "/__init__.py",
    PACKAGE_REL + "/lists.py",
    PACKAGE_REL + "/readers.py",
    PACKAGE_REL + "/keys.py",
    PACKAGE_REL + "/pairs.py",
    "data/category_lexicon_common.json",
    "data/category_lexicon_makeup.json",
    "data/category_lexicon_skincare.json",
    "tests/test_category_rules.py",
    "tests/test_category_rules_cases.py",
    "tests/fixtures/cat_cases/makeup_v1.json",
    "tests/fixtures/cat_cases/skincare_v1.json",
    "tests/fixtures/cat_cases/rules_titles.json",
    "tests/fixtures/cat_cases/rules_walks.json",
    "tests/fixtures/cat_cases/manifest.json",
    ".github/black-clean-paths.txt",
)
SKIPPED_FOLDERS = ("node_modules", "venv", "env", "__pycache__")
BANNED_NAMES = (
    "os",
    "environ",
    "getenv",
    "logging",
    "time",
    "datetime",
    "random",
    "open",
)
FILE_READS = ("read_text", "read_bytes")
ALLOWED_IMPORTS = (
    "__future__",
    "dataclasses",
    "decimal",
    "functools",
    "json",
    "pathlib",
    "re",
    "typing",
    "unicodedata",
)
CLEANER = ("app.services.kb_text_clean", "key_text")
PRAISE = ("safe", "best", "cheapest", "cures", "recommended")


# ---------------------------------------------------------------------------
# reaching the package, its data and the titles
# ---------------------------------------------------------------------------


def _pkg():
    found = importlib.util.find_spec(PACKAGE) is not None
    assert found, "app.services.category_rules does not exist (not built)"
    return importlib.import_module(PACKAGE)


def _name(name):
    package = _pkg()
    assert hasattr(package, name), "category_rules.%s is missing (not built)" % name
    return getattr(package, name)


def _inside(module):
    """One module of the package, for a row that counts what it does."""
    _pkg()
    return importlib.import_module(PACKAGE + "." + module)


def _json(rel):
    path = ROOT / rel
    assert path.is_file(), "%s is missing" % rel
    text = path.read_bytes().decode("utf-8")
    try:
        doc = json.loads(text)
    except ValueError as error:
        doc = "%s does not parse: %s" % (rel, error)
    assert isinstance(doc, dict), doc
    return doc


def _canonical_sha(doc):
    text = json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _marks(brands):
    """Every house that a row hands in is marked as a house of beauty, so that one bare
    form word is enough. w72 to w87 ask what holds when none is."""
    taken = inspect.signature(_name("load_rules")).parameters
    axes = tuple(axis for axis, _ in brands)
    return {"beauty_houses": axes} if "beauty_houses" in taken else {}


@functools.lru_cache(maxsize=None)
def _rules(category, brands=HOUSES, lines=LINES):
    names = {"brands": brands, "lines": lines, **_marks(brands)}
    return _with_lists(category, {"kind_names": KIND_NAMES[category]}, **names)


#: the whole words for the kind of its goods that a shop writes, by the category
KIND_NAMES = {
    "makeup": ["makeup", "make up"],
    "skincare": ["skincare", "skin care"],
}


def _with_lists(category, more, **names):
    """Rules whose own lists have the entries of ``more``, made in memory: no data file
    has them, and no rules that another row loads."""
    load_rules, lists = _name("load_rules"), _inside("lists")
    read_lists = lists._read_lists

    def longer(name):
        doc = read_lists(name)
        return {**doc, **more} if name == category else doc

    lists._rules_of.cache_clear()
    lists._read_lists = longer
    try:
        return load_rules(category, **names)
    finally:
        lists._read_lists = read_lists
        lists._rules_of.cache_clear()


def _with_kind(category, fields, brands):
    """A house that is not among those handed in can bear no mark. There the second sign
    beside the form word is the shop's own word for the kind. Before a listing can have
    such a word none is handed in."""
    fields = dict(fields)
    if "kind_text" not in inspect.signature(_name("read_listing")).parameters:
        fields.pop("kind_text", None)
        return fields
    field = fields.get("brand_text")
    known = {spelling.lower() for _, found in brands for spelling in found}
    if not brands or (field and str(field).strip().lower() not in known):
        fields.setdefault("kind_text", category)
    return fields


def _read(category, fields, brands=HOUSES, lines=LINES):
    fields = _with_kind(category, fields, brands)
    return _name("read_listing")(_rules(category, brands, lines), **fields)


def _shown(reading):
    """The variant key, or the hold words of a reading that has none."""
    key = _name("variant_key")(reading)
    return key if key else "held " + ",".join(reading.holds)


def _unheld(reading):
    """The reading without the hold of one bare form word: its key is the one that the
    listing has with a second sign."""
    holds = tuple(hold for hold in reading.holds if hold != "one_form_word")
    return dataclasses.replace(reading, holds=holds)


def _title_rows():
    """The titles file: its rows, and the houses and lines it hands in."""
    doc = _json(TITLES_REL)
    brands = tuple((axis, tuple(spellings)) for axis, spellings in doc["brands"])
    lines = tuple(tuple(line) for line in doc["lines"])
    return doc["rows"], brands, lines


def _title_fields(row):
    fields = dict(row["given"])
    if "shades" in fields:
        fields["shades"] = tuple(fields["shades"])
    if "kind_text" in fields:
        _taking("read_listing", "kind_text")
    return fields


def _title_reading(row, brands, lines):
    if not row.get("names", True):
        brands, lines = (), ()
    return _read(row["category"], _title_fields(row), brands, lines)


def _wanted(row):
    expect = row["expect"]
    return expect.get("key") or "held " + ",".join(expect["holds"])


def _keyed_titles():
    """Every title row that has a key, with its reading."""
    rows, brands, lines = _title_rows()
    out = [
        (row, _title_reading(row, brands, lines))
        for row in rows
        if "key" in row["expect"]
    ]
    assert len(out) > 60, "the titles file holds too few keyed rows"
    held = [row["id"] for row, reading in out if reading.holds]
    assert held == [], held
    return out


# ---------------------------------------------------------------------------
# lists (RED)
# ---------------------------------------------------------------------------


def test_category_rules_l01_the_three_files_and_their_versions():
    """The digests and the version words are pinned side by side."""
    versions = {}
    for name, rel in LEXICON_REL.items():
        doc = _json(rel)
        assert doc.get("version") == 1, rel
        assert str(doc.get("status", "")).startswith("starting values:"), rel
        versions[name] = (doc.get("lists_version"), doc.get("key_version"))
        assert _canonical_sha(doc) == LEXICON_SHA[name], "%s changed" % rel
    assert versions == {
        "common": ("common-lists-6", None),
        "makeup": ("makeup-lists-3", "mk2"),
        "skincare": ("skincare-lists-3", "sc2"),
    }


def test_category_rules_l02_the_form_table():
    for category, table in FORM_AXES.items():
        forms = _rules(category).forms
        assert len(table) == FORM_COUNT[category]
        got = {
            code: form.shade + form.size + form.spf + form.strength
            for code, form in forms.items()
        }
        assert got == table, category
        for code, form in forms.items():
            assert (form.code, form.category) == (code, category)
            assert form.bare_oz in ("unclear", "weight"), code
    makeup, skincare = _rules("makeup").forms, _rules("skincare").forms
    for code in FOUNDATION_FORMS:
        assert makeup[code].type == "foundation", code
    for code in ("skin_tint", "concealer"):
        assert makeup[code].type == code, code
    for code, form in skincare.items():
        if code.startswith("sunscreen"):
            assert (form.type, form.area) == ("sunscreen", ""), code
    # a word for the face in the table would say what no title said
    areas = {form.area for table in (makeup, skincare) for form in table.values()}
    assert areas == {"", "body", "hand", "eye", "lip", "nail"}
    assert (skincare["hand_cream"].area, makeup["mascara"].area) == ("hand", "eye")


def test_category_rules_l03_every_phrase_names_a_form_once():
    for category in CATEGORIES:
        doc = _json(LEXICON_REL[category])
        fields = doc["form_fields"]
        forms = {row[0]: dict(zip(fields, row)) for row in doc["forms"]}
        texts = [phrase[0] for phrase in doc["phrases"]]
        assert texts, category
        assert len(texts) == len(set(texts)), "a phrase stands twice"
        unknown = [p[0] for p in doc["phrases"] if p[1] not in forms]
        assert unknown == [], unknown
        for code, form in forms.items():
            assert form["size_range"], code
            for unit, (low, high) in form["size_range"].items():
                assert 0 < low < high, (code, unit)


def test_category_rules_l04_one_title_per_form():
    wrong = []
    for category, phrases in FORM_PHRASES.items():
        assert set(phrases) == set(FORM_AXES[category])
        for code, phrase in phrases.items():
            got = _read(category, {"title": "Sevru Aura " + phrase}).form
            if got != code:
                wrong.append((phrase, code, got))
    assert wrong == [], wrong


def test_category_rules_l05_arabic_phrases_in_a_mixed_title():
    """Each Arabic phrase that names a form, with and without the two letters of the
    article, reads as the English form phrase beside it in the table. No other list of
    words that name a product holds an Arabic one."""
    wrong, table = [], _json(LEXICON_REL["common"]).get("arabic")
    assert table, "no Arabic table"
    for category in CATEGORIES:
        doc, found = _json(LEXICON_REL[category]), 0
        for text, english, *_ in table:
            code = _read(category, {"title": "Sevru Aura " + english}).form
            found += code != ""
            for phrase in (text, "\u0627\u0644" + text) if code else ():
                got = _read(category, {"title": "Sevru Aura " + phrase}).form
                if got != code:
                    wrong.append((phrase, code, got))
        assert found == ARABIC_PHRASES[category], (category, found)
        words = [row[0] for row in doc["phrases"]] + list(doc["sun_words"])
        assert "".join(words).isascii(), category
    assert wrong == [], wrong


def test_category_rules_l06_the_borders_between_the_categories():
    category_of = _name("category_of")
    got = {phrase: category_of("Sevru Aura " + phrase) for phrase in BORDERS}
    assert got == BORDERS
    assert tuple(_json(LEXICON_REL["common"])["other_product_words"]) == OTHER_PRODUCTS
    others = {w: category_of("Sevru Aura %s Cream" % w) for w in OTHER_PRODUCTS}
    assert set(others.values()) == {None}, others


def test_category_rules_l07_load_rules():
    load_rules = _name("load_rules")
    for category in CATEGORIES:
        rules = load_rules(category)
        assert load_rules(category) is rules
        assert rules.category == category
        assert rules.key_version == KEY_VERSION[category]
        assert rules.lists_version == "common-lists-6+%s-lists-3" % category
    for wrong in ("hair", "", "Makeup", None):
        refused = False
        try:
            load_rules(wrong)
        except ValueError:
            refused = True
        assert refused, "load_rules took %r" % (wrong,)


def test_category_rules_l08_no_house_and_no_line_is_shipped():
    for category in CATEGORIES:
        rules = _name("load_rules")(category)
        assert (len(rules.brands), len(rules.lines)) == (0, 0), category
    for rel in LEXICON_REL.values():
        doc = _json(rel)
        assert not {"brands", "lines"} & set(doc), rel


def test_category_rules_l09_which_form_refines_which():
    refines = _name("refines")
    for category in CATEGORIES:
        rules = _rules(category)
        codes = tuple(FORM_AXES[category])
        got = {
            (special, general)
            for special in codes
            for general in codes
            if special != general and refines(rules, special, general)
        }
        assert got == set(REFINING[category]), category
        assert all(refines(rules, code, code) for code in codes)


def test_category_rules_l10_an_empty_list_finds_nothing(monkeypatch):
    """One kind of wear claim without a word must not take every number for a claim."""
    lists = _inside("lists")
    read_lists = lists._read_lists

    def shorter(name):
        doc = read_lists(name)
        if "wear_claim_units" in doc:
            doc["wear_claim_units"] = {**doc["wear_claim_units"], "glued": []}
        return doc

    monkeypatch.setattr(lists, "_read_lists", shorter)
    # a house of this row alone, so that no other row meets these rules
    brands = (("ostmere", ("ostmere",)),)
    rules = _name("load_rules")("makeup", brands=brands, **_marks(brands))
    title = "Ostmere Loft 24H Foundation 265 30ml"
    reading = _name("read_listing")(rules, title=title)
    key = "makeup|ostmere|24h-loft|foundation|c:265|30ml|unread|retail"
    assert _shown(reading) == key
    assert reading.fact("wear_claim") == ("24h",)


def test_category_rules_l11_a_pan_word_alone_names_no_category():
    category_of = _name("category_of")
    for word in ("Duo", "Trio", "Quad", "Palette"):
        assert category_of("Sevru Aura Candle " + word) is None, word
    assert category_of("Sevru Aura Eyeshadow Palette") == "makeup"


def _own_lists(doc):
    """The two lists of a category file that say which words need no second sign, and
    what in them may not stand there."""
    forms = {row[0]: row[3] for row in doc["forms"]}
    phrases = {text: code for text, code, _ in doc["phrases"]}
    common = _json(LEXICON_REL["common"])
    areas = {word for words in common["area_words"].values() for word in words}
    never = areas | {*common["brand_stand_ins"]}
    wrong = []
    for entry in doc["sure_phrases"]:
        if phrases.get(entry) not in forms or entry in never:
            wrong.append(entry)
    return wrong + [entry for entry in doc["kind_names"] if entry in never]


def test_category_rules_l80_the_phrases_that_need_no_second_sign():
    """Each is a form phrase of its own file, and none is an area or a word that names
    no house. Both lists stand in each file, also with nothing in them."""
    for category in CATEGORIES:
        doc = _json(LEXICON_REL[category])
        for name in ("sure_phrases", "kind_names"):
            assert isinstance(doc.get(name), list), "%s has no %s" % (category, name)
        assert _own_lists(doc) == [], category
        # the question finds a wrong entry
        phrase = doc["phrases"][0][0]
        more = {"sure_phrases": [phrase, "orvel cream", "face"], "kind_names": ["misc"]}
        assert _own_lists({**doc, **more}) == ["orvel cream", "face", "misc"], category


def test_category_rules_l81_an_entry_of_the_two_lists_is_a_second_sign():
    """The lists are handed to a copy of the rules in memory. A phrase of the one needs
    no second sign, and nor does a listing whose kind is, as a whole, an entry of the
    other. A form word or a longer text for the kind is none, and speaks against
    nothing."""
    more = {"sure_phrases": ["skin tint"], "kind_names": KIND_NAMES["makeup"]}
    brands = (("ostrel", ("ostrel",)),)
    rules = _with_lists("makeup", more, brands=brands)
    read = _taking("read_listing", "kind_text")
    tint, primer = "Ostrel Calm Skin Tint 265 30ml", "Ostrel Calm Primer 30ml"
    tint_key = "makeup|ostrel|calm|skin_tint|c:265|30ml|unread|retail"
    primer_key = "makeup|ostrel|calm|primer|none|30ml|unread|retail"
    for title, kind, wanted in (
        (tint, "", tint_key),
        (primer, "", "held one_form_word"),
        (primer, "Makeup", primer_key),
        (primer, "MAKE UP", primer_key),
        (primer, "Skin Tint", "held one_form_word"),
        (primer, "Wall Paint", "held one_form_word"),
        (primer, "Makeup Brush", "held one_form_word"),
        (tint, "Makeup Brush", tint_key),
    ):
        shown = _shown(read(rules, title=title, kind_text=kind))
        assert shown == wanted, (title, kind, shown)


def test_category_rules_l82_a_phrase_of_the_uva_marks_has_two_to_four_words():
    """A key joins the words of such a phrase with underscores, and nobody could read
    one of another shape back. The rules refuse a list with one."""

    def is_refused(category, entry):
        try:
            _with_lists(category, {"uva_phrases": ["broad spectrum", entry]})
        except ValueError:
            return True
        return False

    shipped = _json(LEXICON_REL["common"])["uva_phrases"]
    assert shipped, "no phrase"
    long = "x" * 20 + " light"
    for name in CATEGORIES:
        for entry in (*shipped, "full light shield", "a b c d", long):
            assert not is_refused(name, entry), "the phrase %r is refused" % entry
        for entry in (
            "shield",
            "a b c d e",
            "x" * 21 + " light",
            "Full light",
            "full light 2",
            "full-light",
            "full  light",
            " full light",
            "full light\n",
            "pa+++ light",
            "full l\u00edght",
            "",
            5,
            None,
        ):
            assert is_refused(name, entry), "the rules took the phrase %r" % (entry,)


def test_category_rules_l83_a_name_of_signs_alone_is_refused():
    """A house or a line of which no spelling has a letter or a digit names nothing that
    a title could be read by. The rules refuse it, as they do a wrong mark. One with a
    sign beside a letter or a digit is taken."""
    load_rules = _name("load_rules")

    def is_refused(category, **names):
        try:
            load_rules(category, **names)
        except ValueError:
            return True
        return False

    for category in CATEGORIES:
        for text in ("\u2605", "\u2605 +", "+", "&", "-", "_", "\u2122", " ", ""):
            for spellings in ((text,), ("star", text)):
                brands = (("star", spellings),)
                assert is_refused(category, brands=brands), (category, spellings)
            lines = ((text, "sevru", False),)
            assert is_refused(category, brands=HOUSES, lines=lines), (category, text)
        for text in ("\u2605 Orvel", "7", "\u0633\u064a\u0641\u0631\u0648", "D&"):
            names = {"brands": (("star", (text,)),), "lines": ((text, "star", False),)}
            assert not is_refused(category, **names), (category, text)


# ---------------------------------------------------------------------------
# titles (RED)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("row_id", TITLE_IDS)
def test_category_rules_title(row_id):
    rows, brands, lines = _title_rows()
    found = [row for row in rows if row["id"] == row_id]
    assert len(found) == 1, "%s stands %d times" % (row_id, len(found))
    row = found[0]
    expect = row["expect"]
    reading = _title_reading(row, brands, lines)
    assert _shown(reading) == _wanted(row), _shown(reading)
    if "else" in expect:
        # the key that it has with a word fewer behind the form word
        assert _shown(_unheld(reading)) == expect["else"], reading.holds
        assert set(reading.counts) == set(expect.get("counts", ()))
    if "key" in expect:
        assert tuple(reading.holds) == ()
        assert reading.hold == ""
        product = "|".join(expect["key"].split("|")[:4])
        assert _name("product_key")(reading) == product
        found = set(reading.counts)
        assert found == set(expect.get("counts", ())), sorted(found)
    else:
        assert reading.hold == expect["holds"][0]
        assert set(expect.get("counts", ())) <= set(reading.counts)
    for name, value in expect.get("axes", {}).items():
        assert getattr(reading, name) == value, name
    for name, value in expect.get("facts", {}).items():
        assert value in reading.fact(name), (name, reading.facts)
    for name in expect.get("no_facts", ()):
        assert tuple(reading.fact(name)) == (), (name, reading.facts)
    if "without" in row:
        fields = _title_fields(row)
        del fields[row["without"]["field"]]
        bare = _read(row["category"], fields, brands, lines)
        assert list(bare.holds) == row["without"]["holds"]


def test_category_rules_k84_a_wrong_or_a_very_long_title_is_held():
    """A value that is no text, an empty text, and titles of up to 400,000 letters."""
    readings, spent = [], {}
    for category in CATEGORIES:
        for title in (None, 7, ""):
            readings.append(_read(category, {"title": title}))
    for name, (category, title) in LONG_TITLES.items():
        assert len(title) >= 20000, name
        started = time.perf_counter()
        readings.append(_read(category, {"title": title}))
        spent[name] = time.perf_counter() - started
    for reading in readings:
        assert reading.hold, "a title with nothing to read was not held"
        assert _name("product_key")(reading) is None
        assert _name("variant_key")(reading) is None
    slow = {name: took for name, took in spent.items() if took > LONG_SECONDS[name]}
    assert slow == {}, slow


# ---------------------------------------------------------------------------
# keys and codes (RED)
# ---------------------------------------------------------------------------


def test_category_rules_s01_no_switch_moves_a_key(monkeypatch):
    """The two switches of the existing word splitter, each on, off and unset."""
    rows, brands, lines = _title_rows()
    wanted = {row["id"]: _wanted(row) for row in rows}
    for values in itertools.product((None, "true", "false"), repeat=2):
        for switch, value in zip(SWITCHES, values):
            if value is None:
                monkeypatch.delenv(switch, raising=False)
            else:
                monkeypatch.setenv(switch, value)
        _rules.cache_clear()
        got = {row["id"]: _shown(_title_reading(row, brands, lines)) for row in rows}
        assert got == wanted, values


def test_category_rules_s02_a_variant_key_comes_apart_by_its_count_of_parts():
    split = _name("split_variant_key")
    for row, reading in _keyed_titles():
        key = _name("variant_key")(reading)
        parts = key.split("|")
        names = AXES[row["category"]]
        assert len(parts) == 4 + len(names), row["id"]
        product, axes = split(key)
        assert product == "|".join(parts[:4]), row["id"]
        assert tuple(tuple(a) for a in axes) == tuple(zip(names, parts[4:])), row["id"]
    for wrong in (
        "",
        CALM_KEY,
        CALM_SPF30 + "|retail",
        CALM_SPF30.rsplit("|", 1)[0],
        VELVET_KEY + "|c:265|30ml|unread",
        VELVET_KEY + "|30ml|unread|unread|c:265|retail",
        "hair" + CALM_SPF30[len("skincare") :],
    ):
        assert split(wrong) is None, wrong


def test_category_rules_s03_no_part_of_a_key_leaves_the_alphabet():
    readings = [reading for _, reading in _keyed_titles()]
    hard = [_read(category, fields) for category, fields in HARD_TITLES]
    hard.append(_read("skincare", {"title": "Tavri Calm Cream 50ml"}, ODD_HOUSE))
    for reading in hard:
        assert tuple(reading.holds) == (), (reading.holds, reading.tokens)
    for reading in readings + hard:
        key = _name("variant_key")(reading)
        assert key.count("|") == 3 + len(AXES[reading.category]), key
        for part in key.split("|"):
            assert part, key
            assert all(c.isalnum() or c in ".+:_-" for c in part), key


def test_category_rules_s04_value_join():
    value_join, is_placeholder = _name("value_join"), _name("is_placeholder")
    for code in (CODE_8, CODE_12, CODE_A, CODE_B, CODE_14):
        assert value_join(code) == code.zfill(14), code
        assert is_placeholder(code) is False, code
    other_digits = "".join(chr(0x0660 + int(c)) for c in CODE_A)
    for wrong in (CODE_BAD, "a-code", CODE_A[:-1] + "x", other_digits, "", None):
        assert value_join(wrong) is None, wrong
    for size in (8, 12, 13, 14):
        assert value_join("0" * size) is None
        assert is_placeholder("0" * size) is True
    # a good check digit does not make a code of one digit repeated
    for code in ("2" * 13, "5" * 8):
        assert value_join(code) is None, code
        assert is_placeholder(code) is True, code
    assert is_placeholder("a-code") is False


def test_category_rules_s05_a_held_reading_has_no_key():
    rows, brands, lines = _title_rows()
    held = [row for row in rows if "holds" in row["expect"]]
    seen = set()
    for row in held:
        reading = _title_reading(row, brands, lines)
        assert reading.holds, row["id"]
        assert _name("product_key")(reading) is None, row["id"]
        assert _name("variant_key")(reading) is None, row["id"]
        seen.update(reading.holds)
    everything = set(KIND_HOLDS) | set(LISTING_HOLDS) | {BRAND_HOLD}
    assert seen == everything, everything ^ seen


def test_category_rules_s06_a_name_with_a_sign_inside():
    """The blank beside a sign may be missing in the title, or the sign itself."""
    for name, (brands, lines, title, wanted) in SIGNED_NAMES.items():
        key = "skincare|%s|50ml|unread|unread|none|retail" % wanted
        assert _shown(_read("skincare", {"title": title}, brands, lines)) == key, name
        asked = _name("clean_reference")(_rules("skincare", brands, lines), title)
        assert asked.brand_axis.replace(" ", "-") == wanted.split("|")[0], name


def test_category_rules_s07_a_name_with_a_sign_is_not_the_name_behind_it():
    brands = (("t quillfen", ("T. Quillfen",)), ("quillfen", ("Quillfen",)))
    for order in (brands, brands[::-1]):
        for title, house in (("T.Quillfen", "t-quillfen"), ("Quillfen", "quillfen")):
            fields = {"title": title + " Calm Cream 50ml"}
            wanted = "skincare|%s|calm|cream|50ml|unread|unread|none|retail" % house
            assert _shown(_read("skincare", fields, order, ())) == wanted


def test_category_rules_s08_a_value_no_size_and_no_name_can_have():
    """Nothing raises, and nothing of it reaches a key."""
    bare = "Sevru Calm Cream"
    digits = "9" * 400
    field = {"title": bare, "size_value": 10**5000, "size_unit": "ml"}
    for fields, hold in (
        (field, "unit_unclear"),
        ({"title": "%s %sml" % (bare, digits)}, "size_implausible"),
        ({"title": "%s %sml 50ml" % (bare, digits)}, "multi_size"),
    ):
        assert tuple(_read("skincare", fields).holds) == (hold,), hold
    asked = _ask("skincare", "%s %sml" % (bare, digits))
    assert (asked.size, asked.tokens) == ("unread", ("#" + digits + "ml", "calm"))
    lipstick = {"title": "Nadira Velvet Lipstick", "shades": 5}
    assert _shown(_read("makeup", lipstick)) == BOTH
    assert _resolve("skincare", asked, (CALM_KEY,)).state == "none"
    answer = _resolve("skincare", _ask("skincare", bare), (CALM_KEY,), (None, "x"))
    assert (answer.state, answer.product_keys) == ("product", (CALM_KEY,))


def test_category_rules_s09_a_brand_field_adds_one_small_pattern(monkeypatch):
    """The pattern of all houses is made once, not anew for each listing."""
    readers = _inside("readers")
    _rules("skincare")
    word_source, sizes = readers.word_source, []

    def counted(words, closed=True):
        words = list(words)
        sizes.append(len(words))
        return word_source(words, closed)

    monkeypatch.setattr(readers, "word_source", counted)
    fields = {"title": "Wexu Dalv Calm Cream 50ml", "brand_text": "Wexu Dalv"}
    wanted = "skincare|dalv+wexu|calm|cream|50ml|unread|unread|none|retail"
    assert _shown(_read("skincare", fields)) == wanted
    assert sizes and max(sizes) == 1, sizes


#: signs between two digits, or before one
GRID_SIGNS = (".", ",", "/", "-", "--", "_", "\u2044", "\u2215", "\u066c", "+", " ")
GRID_SIGNS += ("\u277a", "'", "\u2019", "\u0640", "\u2122", "&#39;")
#: the kinds of character that are looked at whole
GONE = ("Cc", "Cf")
#: a place for each kind of number: category, the field, its text; ``%s`` is the number
GRID_PLACES = {
    "a_shade": ("makeup", "title", "Nadira Dusk Mascara %s 8ml"),
    "behind_a_shade": ("makeup", "title", "Nadira Velvet Foundation 265 %s 30ml"),
    "a_shade_field": ("makeup", "shade_text", "%s"),
    "an_option": ("makeup", "option_text", "%s"),
    "a_size": ("skincare", "title", "Sevru Calm Cream %sml"),
    "an_spf": ("skincare", "title", "Sevru Calm Cream SPF%s 50ml"),
    "an_spf_field": ("skincare", "spf_text", "%s"),
    "a_strength": ("skincare", "title", "Sevru Urea %s%% Cream 50ml"),
    "a_strength_on_sale": ("skincare", "title", "Sevru Urea %s%% Sale Cream 50ml"),
    "a_makeup_strength": ("makeup", "title", "Nadira Dusk Mascara Urea %s%% 8ml"),
    "a_wear_claim": ("makeup", "title", "Nadira Dusk Mascara %sH 8ml"),
    "a_number_with_d": ("makeup", "option_text", "%sD"),
    "in_a_name": ("skincare", "title", "Sevru Calm %s Serum 30ml"),
    "behind_a_word": ("skincare", "title", "Sevru Calm%s Serum 30ml"),
}


def test_category_rules_s10_two_texts_with_one_digit_apart_share_no_key():
    """Every kind of number with every sign: each text has a key of its own or none."""
    plain = {"makeup": "Nadira Velvet Foundation 30ml", "skincare": CALM["title"]}
    shared, keyed = [], 0
    for place, (category, field, text) in GRID_PLACES.items():
        for sign in GRID_SIGNS:
            runs = ["%s%s%s" % (one, sign, two) for one in "12" for two in "58"]
            for group in (runs, [sign + "5", sign + "8"]):
                seen = {}
                for run in group:
                    fields = {"title": plain[category], field: text % run}
                    key = _name("variant_key")(_read(category, fields))
                    if key:
                        keyed += 1
                        if key in seen:
                            shared.append((place, seen[key], run, key))
                        seen[key] = run
    assert shared == [], shared
    assert keyed > 100, "nearly every text is held: the row shows nothing"


#: signs that the fold takes out of a text, and references to such a sign or to none
GONE_SIGNS = (
    "'",
    "`",
    "\u2018",
    "\u2019",
    "\u02bc",
    "\u0640",
    "\u2122",
    "\u00ae",
    "\u00a9",
)
GONE_SIGNS += ("\u0301", "\u064b", "\u00ad", "\u200c", "\u200d", "\ufeff", "\x07", "''")
GONE_SIGNS += ("&#39;", "&rsquo;", "&shy;", "&#x200D;", "&#65533;", "&#0;", "&amp;#39;")


def test_category_rules_s15_a_sign_that_leaves_joins_no_two_digits():
    """The text "1'5" is not 15: it is held at every place where a number can stand. So
    is each mark and each control or format character that a reading would lose."""
    plain = {"makeup": "Nadira Velvet Foundation 30ml", "skincare": CALM["title"]}
    joined = []
    for place, (category, field, text) in GRID_PLACES.items():
        for sign in GONE_SIGNS:
            fields = {"title": plain[category], field: text % ("1" + sign + "5")}
            if _name("variant_key")(_read(category, fields)):
                joined.append((place, sign))
    assert joined == [], joined
    lost, kinds = 0, {}
    for sign in map(chr, range(sys.maxunicode + 1)):
        kinds.setdefault(unicodedata.category(sign), []).append(sign)
    for sign in kinds["Mn"][::7] + [c for kind in GONE for c in kinds[kind]]:
        shown = _shown(_read("skincare", {"title": "Sevru Calm 1%s5 Serum" % sign}))
        lost += shown.startswith("held shade_or_size_unclear")
        # a sign that is read as a blank leaves two numbers
        reading = _read("skincare", {"title": "Sevru Calm 1%s5 Serum 30ml" % sign})
        assert reading.holds or "15" not in reading.tokens, hex(ord(sign))
    assert lost > 300, lost


def test_category_rules_s16_a_field_that_is_no_text_is_held():
    """A number, a flag, bytes, a list or a table in the place of a text is not passed
    over; None is an empty field. Nothing raises."""
    texts = {"makeup": "Nadira Dusk Mascara 8ml", "skincare": CALM["title"]}
    for category, title in texts.items():
        whole = _shown(_read(category, {"title": title}))
        assert not whole.startswith("held"), category
        for name in (
            "option_text",
            "brand_text",
            "shade_text",
            "spf_text",
            "size_unit",
        ):
            assert _shown(_read(category, {"title": title, name: None})) == whole, name
            for value in (1, 2, 0, 1.5, True, b"15", ["15"], {"15": 1}):
                holds = _read(category, {"title": title, name: value}).holds
                assert "shade_or_size_unclear" in holds, (category, name, value)
        for value in (1, 1.5, True, b"15", ["15"], {"15": 1}):
            assert _read(category, {"title": value}).holds, value
            _read(category, {"title": title, "size_value": value})


def test_category_rules_s11_a_reader_that_drops_a_digit_holds_the_listing(monkeypatch):
    """A step that lets a number go, a word list that grows by a number, or a reader
    that gives another value than its field, changes no key in silence."""
    lists, readers = _inside("lists"), _inside("readers")
    read_form, read_lists = readers._read_form, lists._read_lists
    fields = {"title": "Ostmere Calm 270 Cream 50ml"}

    def dropping(work, pan):
        work.text = work.text.replace(" 270 ", " ")
        return read_form(work, pan)

    def longer(name):
        doc = read_lists(name)
        if "mini_words" in doc:
            doc["mini_words"] = [*doc["mini_words"], "270"]
        return doc

    def shown(axis):
        # a house of its own each time, so that no rules are met again
        brands = ((axis, ("ostmere",)),)
        rules = _name("load_rules")("skincare", brands=brands, **_marks(brands))
        return _shown(_name("read_listing")(rules, **fields))

    key = "skincare|%s|270-calm|cream|50ml|unread|unread|none|retail"
    assert shown("ostmere") == key % "ostmere"
    monkeypatch.setattr(readers, "_read_form", dropping)
    assert shown("ostmere-1") == "held shade_or_size_unclear"
    monkeypatch.setattr(readers, "_read_form", read_form)
    monkeypatch.setattr(lists, "_read_lists", longer)
    assert shown("ostmere-2") == "held shade_or_size_unclear"
    plain = {"title": "Nadira Velvet Foundation 30ml", "shade_text": "Rosal"}
    for name, wrong, field in (
        ("_read_shade", "n:rosal", {"shade_text": "265"}),
        ("_read_spf", "spf30", {"spf_text": "50"}),
        ("_read_brand", "dalv", {"brand_text": "Dalv 24"}),
    ):
        with monkeypatch.context() as patch:
            patch.setattr(readers, name, lambda *_, wrong=wrong: wrong)
            reading = _read("makeup", {**plain, **field})
        assert tuple(reading.holds) == ("shade_or_size_unclear",), name


#: what says nothing about the product: two numbers in it give one key
EXCUSED = {
    "a_minus_and_a_word": ("Sevru Calm -%s% Off Cream 50ml", "20", "30"),
    "in_brackets": ("Sevru Calm Cream (%s% Off) 50ml", "20", "30"),
    "at_the_end": ("Sevru Calm Cream 50ml - Sale %s%", "20", "30"),
    "a_house_with_two_spellings": ("Dalv %s Calm Cream 50ml", "24", "7"),
}
#: a dash and the bullets that part a discount from a title
PARTING = "\u2013\u2022\u2023\u2219\u25aa\u25cf\u25e6\u00b7"
#: a percent with its word of discount; ``%s`` is the place of a minus
DISCOUNTS = ("%s20%% Off", "Sale %s20%%", "%s12.5 %% discount", "sale %s7%% off")
#: what looks like it and says something: each number has a key of its own
NOT_EXCUSED = {
    "hours": ("makeup", "Nadira Dusk Mascara %sH 8ml", "24", "30"),
    "hours_as_a_word": ("makeup", "Nadira Dusk Mascara %s Hours 8ml", "24", "30"),
    "a_number_with_d": ("makeup", "Nadira Dusk Mascara %sD 8ml", "3", "4"),
    "hours_and_a_shade": ("makeup", "Nadira Loft %sH Foundation 265 30ml", "24", "30"),
    "a_strength": ("makeup", "Nadira Dusk Mascara Urea %s% 8ml", "2", "4"),
    "a_percent": ("makeup", "Nadira Dusk Mascara %s% 8ml", "2", "4"),
    "a_strength_with_an_axis": ("skincare", "Sevru Urea %s% Lotion 240ml", "5", "10"),
}


def test_category_rules_s12_which_numbers_say_nothing_about_the_product():
    """The whole list, each kind with two numbers, and what is not on it."""
    brands = HOUSES + (("dalv", ("dalv 24", "dalv 7")),)
    for name, (text, *numbers) in EXCUSED.items():
        titles = [text.replace("%s", number) for number in numbers]
        keys = {_shown(_read("skincare", {"title": t}, brands)) for t in titles}
        house = "dalv" if "house" in name else "sevru"
        wanted = "skincare|%s|calm|cream|50ml|unread|unread|none|retail" % house
        assert keys == {wanted}, name
    # a house with a sign inside, and a field that is one of the listed spellings
    brands = (("dalv", ("dalv 1&5", "dalv 24", "dalv.7")), ("seven", ("7",)))
    wanted = "skincare|dalv|calm|cream|50ml|unread|unread|none|retail"
    for fields in (
        {"title": "Dalv 1&5 Calm Cream 50ml"},
        {"title": "Dalv.7 Calm Cream 50ml"},
        {"title": "Calm Cream 50ml", "brand_text": "Dalv 24"},
    ):
        assert _shown(_read("skincare", fields, brands)) == wanted, fields
    # a house that is a number does not stand inside another number
    wanted = "skincare|seven|7.5-calm|cream|50ml|unread|unread|none|retail"
    fields = {"title": "7 Calm 7.5 Cream 50ml"}
    assert _shown(_read("skincare", fields, brands)) == wanted
    for number in ("15", "30"):
        # no word of a gift is in the key: it holds
        gift = CALM["title"] + " + Free Cleanser %sml" % number
        assert tuple(_read("skincare", {"title": gift}).holds) == ("set",)
    single = _read("skincare", {"title": CALM["title"] + " Pack of 1"})
    assert _shown(single) == _shown(_read("skincare", CALM))
    assert _read("skincare", {"title": CALM["title"] + " Pack of 2"}).holds
    for name, (category, text, *numbers) in NOT_EXCUSED.items():
        titles = [text.replace("%s", number) for number in numbers]
        readings = [_read(category, {"title": title}) for title in titles]
        assert [tuple(reading.holds) for reading in readings] == [(), ()], name
        assert len({_shown(reading) for reading in readings}) == 2, name


def test_category_rules_s13_every_sign_with_a_number_value_is_read_or_held():
    """Ringed, raised and Roman numbers, fractions, letters that count: a key has the
    digits of the number, or there is no key."""
    wrong, keyed, held = [], 0, 0
    for code in range(0x80, sys.maxunicode + 1):
        value = unicodedata.numeric(chr(code), None)
        if value is None:
            continue
        reading = _read("skincare", {"title": "Sevru Calm %s Serum 30ml" % chr(code)})
        key = _name("variant_key")(reading)
        if key is None:
            held += 1
        else:
            keyed += 1
            if re.sub(r"\D", "", key.split("|")[2]) != "%d" % value:
                wrong.append((hex(code), key))
    assert wrong == [], wrong[:20]
    assert keyed > 500 and held > 500, (keyed, held)


def test_category_rules_s14_a_word_of_discount_excuses_a_percent_in_three_forms():
    """A glued minus, a pair of brackets, and the end of a text behind a parting sign;
    at every other place the percent may be a strength, and the listing is held."""
    words = [text % n for text in DISCOUNTS for n in ("", "-")]
    behind = "skincare|sevru|calm|cream|50ml|unread|unread|none|retail"
    excused, wrong = 0, []
    for text in words:
        ends = ["%s " + sign + " %s" for sign in "-|" + PARTING]
        ends += ["%s, %s", "%s (%s)", "%s [%s]"] + ["%s,%s"] * ("-" not in text)
        texts = [(form % ("Sevru Calm Cream 50ml", text), True) for form in ends]
        for title in (
            "Sevru %s Calm Cream 50ml",
            "Sevru Calm %s Cream 50ml",
            "Sevru Calm Cream %s 50ml",
            "Sevru Calm Cream 50ml %s",
            "Sevru Calm Cream - %s 50ml",
            "Sevru Calm Cream 50ml - %s Pack of 1",
            "Sevru Calm Cream 50ml - Only %s",
            "Sevru Calm Cream 50ml (Only %s)",
            "Sevru Calm Cream 50ml / %s",
            "Sevru Calm Cream 50ml: %s",
        ):
            texts.append((title % text, False))
        for title, alone in texts:
            # "Only" is a word of the name, so the key is asked for in part
            shown = _shown(_unheld(_read("skincare", {"title": title})))
            if "-" in text or alone:
                good = shown in (behind, behind.replace("calm", "calm-only"))
                excused += good
            else:
                good = shown == "held shade_or_size_unclear"
            if not good:
                wrong.append((title, shown))
    assert wrong == [], wrong
    assert excused > 100


#: a percent that no word calls a discount, at the places where a discount may stand
BARE_PERCENTS = ("-%s%", "(-%s%)", "[-%s%]", "- %s%", "| %s%", ", %s%", "\u2022 %s%")
BARE_PERCENTS += ("(%s%)", "[%s%]")
#: the same with one word, which stands beside the first percent alone or between two
ONE_WORD = ("-20% Off -%s%", "-%s% Off -20%", "-20% Off - %s%", "(20% Off) -%s%")
ONE_WORD += ("(20% Off) (%s%)",)
#: an active of the list, some that are on no list, and no active
MAYBE_ACTIVE = ("Urea", "Ascorbic Acid", "VitaminC", "HyaluronicAcid", "Calm")


def test_category_rules_s17_a_percent_without_a_word_of_discount_is_held():
    """It may be a discount or a strength, whatever stands in the name. With a word of
    its own it is a discount."""
    for name in MAYBE_ACTIVE:
        for form in BARE_PERCENTS + ONE_WORD:
            for title in (
                "Sevru %s Dune Lotion 240ml " % name,
                "Sevru Lotion 240ml %s ",
            ):
                for number in ("5", "10", "12.5"):
                    text = title.replace("%s", name) + form.replace("%s", number)
                    shown = _shown(_read("skincare", {"title": text}))
                    assert shown == "held shade_or_size_unclear", text
        texts = [
            "Sevru %s Dune Lotion 240ml -%s%% Off" % (name, n) for n in ("5", "10")
        ]
        shown = {_shown(_read("skincare", {"title": text})) for text in texts}
        assert len(shown) == 1 and "pct" not in "".join(shown), texts


#: a word and a number with one sign between them: category, the field, its text
GLUED_PLACES = (
    ("skincare", "title", "Sevru Calm Retinol%s5% Serum 30ml"),
    ("skincare", "title", "Sevru Calm Cream%s50ml"),
    ("skincare", "title", "Sevru Calm%s5 Cream 50ml"),
    ("makeup", "title", "Nadira Velvet Foundation%s265 30ml"),
    ("makeup", "shade_text", "Rosal%s265"),
    ("makeup", "option_text", "Rosal%s265"),
)
GLUED_NAMES = ("DOT", "STOP", "COMMA", "POINT", "APOSTROPHE", "QUOTATION")
KNOWN_BY_READERS = "-:+/([)]#|"


def test_category_rules_s18_a_sign_glued_to_a_word_is_known_or_holds():
    """Some signs of every class of characters, and every one that is called a dot, a
    stop, a comma, a point, an apostrophe or a quotation mark."""
    kinds = {}
    for sign in map(chr, range(0x21, sys.maxunicode + 1)):
        kind = unicodedata.category(sign)
        if kind[0] in "LN" or kind in ("Cn", "Co", "Cs") or sign.isspace():
            continue
        named = any(word in unicodedata.name(sign, "").split() for word in GLUED_NAMES)
        kinds.setdefault((kind, named), []).append(sign)
    signs = [
        s for (_, named), some in kinds.items() for s in (some if named else some[:3])
    ]
    assert len(signs) > 90, len(signs)
    signs += KNOWN_BY_READERS
    plain = {"makeup": "Nadira Velvet Foundation 30ml", "skincare": CALM["title"]}
    known, keyed = set(KNOWN_BY_READERS), set()
    for n, sign in enumerate(signs):
        two = [GLUED_PLACES[(n + more) % len(GLUED_PLACES)] for more in (0, 1)]
        for category, field, text in GLUED_PLACES if sign in known else two:
            fields = {"title": plain[category], field: text.replace("%s", sign)}
            if not _shown(_read(category, fields)).startswith("held"):
                keyed.add(unicodedata.normalize("NFKC", sign))
    dashes = {chr(n) for n in (*range(0x2010, 0x2016), 0x2212)}
    assert keyed - known <= dashes, sorted(map(ascii, keyed - known))
    assert known <= keyed, sorted(known - keyed)


def _with_check(digits):
    """A code: the digits and the check digit behind them."""
    total = sum(int(d) * (3, 1)[n % 2] for n, d in enumerate(reversed(digits)))
    return digits + str(-total % 10)


#: how the codes begin that shops, regions and coupons use, each range by both its ends
RESTRICTED = ("0000000", "020", "029", "040", "049", "200", "250", "299", "952")
RESTRICTED += ("977", "978", "979", "980", "981", "983", "990", "999")
#: their neighbours, which are codes of a product
UNRESTRICTED = ("0000001", "019", "030", "039", "050", "199", "300", "951", "953")
UNRESTRICTED += ("976", "984", "989")


def test_category_rules_s19_a_code_of_a_shop_or_a_coupon_joins_nothing():
    """A code is read as one of 13 digits: one of 12 has a zero before it, and of one of
    14 the last 13 count."""
    value_join, wrong = _name("value_join"), []
    for heads, is_code in ((RESTRICTED, False), (UNRESTRICTED, True)):
        for head in heads:
            whole = head + "3500017280"[: 12 - len(head)]
            shapes = [_with_check(whole), _with_check("1" + whole)]
            shapes += [_with_check(whole[1:])] if head[0] == "0" else []
            shapes.append("0" + shapes[0])
            for code in shapes:
                if value_join(code) != (code.zfill(14) if is_code else None):
                    wrong.append((head, code))
                assert _name("is_placeholder")(code) is False, code
    assert wrong == [], wrong


def test_category_rules_s20_a_moved_key_needs_a_new_version_word():
    """The sample stands beside the version word in the titles file. A key that moves
    needs a new word and a sample under it: the old sample is never changed."""
    rows, brands, lines = _title_rows()
    samples, found = _json(TITLES_REL).get("key_samples") or {}, {}
    by_id = {row["id"]: row for row in rows}
    for category in CATEGORIES:
        version = _rules(category).key_version
        assert version in samples, "no sample of keys for %s" % version
        assert len(samples[version]) >= 12, version
        for row_id, key in samples[version].items():
            assert by_id[row_id]["category"] == category, row_id
            # one that is held for its one form word has not moved
            shown = _shown(_unheld(_title_reading(by_id[row_id], brands, lines)))
            if shown != key:
                found[row_id] = (key, shown)
    assert found == {}, "a key moved under its old version word: %s" % found


#: what a shop writes in the field of the house when there is none
STAND_INS = """
generic|no brand|nobrand|unbranded|non branded|without brand|no name|noname|other
others|other brand|other brands|various|various brands|assorted|n/a|na|none|null|nil
unknown|unknown brand|not specified|unspecified|not available|not applicable|undefined
default|default title|brand|generic brand|no brand name|non brand|not branded
un branded|brandless|unknown name|not known|not stated|not given|not provided
to be announced|to be advised|to be confirmed|to be determined|tba|tbc|tbd|t.b.a|t.b.c
t.b.d|misc|miscellaneous|miscellaneous brand|miscellaneous brands|mixed brands
assorted brand|assorted brands|own brand|own label|store brand|store label|house brand
private brand|private label|nonbranded|withoutbrand|otherbrand|otherbrands
variousbrands|unknownbrand|notspecified|notavailable|notapplicable|defaulttitle
genericbrand|nobrandname|nonbrand|notbranded|unknownname|notknown|notstated|notgiven
notprovided|tobeannounced|tobeadvised|tobeconfirmed|tobedetermined|miscellaneousbrand
miscellaneousbrands|mixedbrands|assortedbrand|assortedbrands|ownbrand|ownlabel
storebrand|storelabel|housebrand|privatebrand|privatelabel|-|--|---|.|?|*|/
"""


def test_category_rules_s21_a_field_that_names_no_house_is_held():
    """Whatever the title says, in any letter case, with a blank, a hyphen or nothing
    between the words. A field with one word more, or an empty one, is read as before.
    """
    listed = STAND_INS.strip().replace("\n", "|").split("|")
    assert _json(LEXICON_REL["common"]).get("brand_stand_ins") == listed
    keyed = []
    shapes = [text.replace(" ", sign) for text in listed for sign in ("-", "")]
    shapes = [text for text in dict.fromkeys(shapes) if text not in listed]
    assert "un-branded" in shapes and len(shapes) > 30
    more = ["N.A.", "T.B.A.", "\u2013", "- -", "(None)", "No-Brand", "no_name"]
    for text in listed + shapes + more:
        for shown in (text, text.upper(), " %s " % text.title()):
            for category, title in (
                ("skincare", CALM["title"]),
                ("makeup", VELVET_265["title"]),
            ):
                reading = _read(category, {"title": title, "brand_text": shown})
                if tuple(reading.holds) != (BRAND_HOLD,):
                    keyed.append((shown, category, reading.holds))
    assert keyed == [], keyed
    # such a word is one word of the name of a house
    for text in listed:
        if not re.fullmatch("[a-z ]+", text):
            continue
        for shown in (text.title() + " Dune", "Dune " + text.title()):
            fields = {"title": "Calm Cream 50ml", "brand_text": shown}
            house = "+".join(sorted({"dune", *text.split()}))
            wanted = CALM_VARIANT.replace("sevru", house)
            assert _shown(_read("skincare", fields)) == wanted, shown
    assert _shown(_read("skincare", {**CALM, "brand_text": " "})) == CALM_VARIANT
    assert _shown(_read("skincare", CALM)) == CALM_VARIANT


def test_category_rules_s22_a_key_with_an_empty_word_is_none():
    """A damaged row is no key: no answer rests on it, and no run ends on it."""
    for name in ("calm--rich", "-calm", "calm-"):
        key = "skincare|sevru|%s|cream" % name
        side = _side("skincare", {"key": key})
        assert side.state == "none", name
        variant = _side("skincare", {"key": key + CALM_VARIANT[len(CALM_KEY) :]})
        assert variant.state == "none", name
        calm = _side("skincare", CALM)
        assert _answers("skincare", side, calm) == NONE_FITS, name
        listings = [_calm("a", "Cream 50ml")]
        damaged = key + CALM_VARIANT[len(CALM_KEY) :]
        for row in (
            _stored(key),
            _stored(key, damaged),
            _stored(CALM_KEY, damaged),
        ):
            assert _found("skincare", listings, [row]) == [CALM_VARIANT], (name, row)
        assert _resolve("skincare", _ask("skincare", "Sevru Calm"), (key,)).state == (
            "none"
        ), name


def test_category_rules_s23_the_name_of_a_shade_is_not_checked():
    """LIMIT: the name of a shade that is read from a title alone is not checked against
    any list."""
    title = "Nadira Halo BB Cream 30ml"
    wanted = "makeup|nadira|halo|bb_cream|n:ostrel|30ml|unread|retail"
    for more, option in (
        (" - Ostrel", ""),
        (" | Ostrel", ""),
        (", Ostrel", ""),
        (" in Ostrel", ""),
        (" shade Ostrel", ""),
        ("", "Ostrel"),
    ):
        fields = {"title": title + more, "option_text": option}
        reading = _read("makeup", fields)
        assert _shown(reading) == wanted, (fields, _shown(reading))
        told = reading.fact("shade_handed_in")
        assert told == (("yes",) if option else ()), (fields, told)


#: what may stand behind the first word of the form of a tinted sunscreen, "%s" being a
#: place, and the words and the shade of the key when the place stands before it
BEHIND_THE_FORM = (
    # with no sign, and with each that parts a shade from a title
    ("Tinted Sunscreen SPF50 50ml %s Rose 265", "%s-calm-rose", "c:265"),
    ("Tinted Sunscreen SPF50 50ml %s Rose 5N", "%s-calm-rose", "c:5n"),
    ("Tinted Sunscreen SPF50 50ml %s Rose", "%s-calm-rose", "unread"),
    ("Tinted Sunscreen SPF50 %s Rose 50ml", "%s-calm-rose", "unread"),
    ("Tinted Sunscreen SPF50 50ml (%s Rose)", "%s-calm-rose", "unread"),
    ("Tinted Sunscreen SPF50 50ml: %s Rose", "%s-calm-rose", "unread"),
    ("Tinted Sunscreen SPF50 50ml / %s Rose", "%s-calm-rose", "unread"),
    ("Tinted Sunscreen SPF50 - %s Rose, 50ml", "%s-calm-rose", "unread"),
    ("Tinted Sunscreen SPF50 | %s Rose | 50ml", "%s-calm-rose", "unread"),
    ("Tinted Sunscreen SPF50, %s Rose - 50ml", "%s-calm-rose", "unread"),
    ("Tinted Sunscreen SPF50 50ml in %s Rose", "%s-calm", "n:rose"),
    ("Tinted Sunscreen SPF50 50ml shade %s Rose", "%s-calm", "n:rose"),
    # a number before the shade
    ("Tinted Sunscreen SPF50 in 5 %s Rose, 50ml", "5-%s-calm-in-rose", "unread"),
    ("Tinted Sunscreen SPF50 in 2 %s Rose, 50ml", "2-%s-calm-in-rose", "unread"),
    ("Tinted Sunscreen 50ml SPF50 in %s Rose", "%s-calm", "n:rose"),
    # the place alone, and between the words of the form
    ("Tinted Sunscreen SPF50 %s 50ml", "%s-calm", "unread"),
    ("Tinted Sunscreen for %s SPF50 50ml", "%s-calm-for", "unread"),
    ("Tinted %s Sunscreen SPF50 50ml", "%s-calm", "unread"),
    ("Sunscreen %s Tinted SPF50 50ml", "%s-calm", "unread"),
    ("Tinted Sun Milk %s SPF50 50ml", "%s-calm-milk", "unread"),
)


@pytest.mark.parametrize("place", SUN_PLACES)
def test_category_rules_s24_a_place_behind_the_form_of_a_sunscreen_is_none(place):
    """Where the form may have a shade, a word for a hand, a lip, a foot or a scalp is
    the place of the product when it stands before the first word of the form. Behind
    it the word may be one of the shade, whatever stands between, and the SPF is no
    second sign then."""
    word = place.title()
    key = "skincare|sevru|%s|sunscreen_tinted|50ml|unread|spf50|%s|retail"
    wrong = []
    for text, name, shade in BEHIND_THE_FORM:
        title = "Sevru Calm " + text % word
        twin = "Sevru Calm %s " % word + " ".join((text % "").split())
        twin = twin.replace("( ", "(").replace(" ,", ",")
        wanted = key % (name % ("area:" + place), shade)
        both = "Sevru Calm %s " % word + text % word
        for read in (_unmarked, _read):
            for one in (title, both):
                reading = read("skincare", {"title": one})
                if reading.holds != BARE:
                    wrong.append((one, _shown(reading)))
            shown = _shown(read("skincare", {"title": twin}))
            if shown != wanted:
                wrong.append((twin, shown))
    assert wrong == [], (len(wrong), wrong[:3])
    # a sign before the form word begins no shade
    title = "Sevru - Calm %s Tinted Sunscreen SPF50 50ml in Rose" % word
    shown = _shown(_unmarked("skincare", {"title": title}))
    assert shown == key % ("area:%s-calm" % place, "n:rose"), (title, shown)
    # and a form with no shade is not asked where the place stands
    title = "Sevru Calm Sunscreen SPF50 - %s Rich, 50ml" % word
    shown = _shown(_unmarked("skincare", {"title": title}))
    wanted = "skincare|sevru|area:%s-calm-rich|sunscreen|50ml|unread|spf50|none|retail"
    assert shown == wanted % place, (title, shown)
    # the option text has no place of the product
    fields = {"title": "Sevru Calm Tinted Sunscreen SPF50 50ml"}
    reading = _unmarked("skincare", {**fields, "option_text": word + " Rose"})
    assert reading.holds == BARE, (word, _shown(reading))


def test_category_rules_s25_a_hand_cream_with_an_spf_is_no_sunscreen_of_a_hand():
    """A form phrase that names the place itself and stands whole in the title names
    another product, also beside a sun word or on a sun line. The same words apart name
    a sunscreen for the place."""
    for title in (
        "Sevru Calm Hand Cream with Sunscreen SPF30 50ml",
        "Sevru Halvane Sunveil Hand Cream SPF50 50ml",
        "Sevru Calm Foot Cream with Sunscreen SPF30 50ml",
        "Sevru Calm Sunscreen Hand Cream SPF30 50ml",
        "Sevru Halvane Sunveil Foot-Cream SPF50 50ml",
    ):
        for read in (_unmarked, _read):
            reading = read("skincare", {"title": title})
            assert reading.holds == BARE, (title, read.__name__, _shown(reading))
    key = "skincare|sevru|area:hand-calm|sunscreen_cream|50ml|unread|spf30|none|retail"
    for title in (
        "Sevru Calm Hand Sunscreen Cream SPF30 50ml",
        "Sevru Calm Hand Sun Cream SPF30 50ml",
    ):
        shown = _shown(_unmarked("skincare", {"title": title}))
        assert shown == key, (title, shown)


def test_category_rules_s26_two_form_words_count_in_the_title_alone():
    """Two form words in one phrase are a second sign when the phrase stands in the
    title. One of the option text says nothing about what the title sells."""
    for category, title, option in (
        ("skincare", "Sevru Cake Topper 50ml", "Gel Cream"),
        ("skincare", "Sevru Calm Cream 50ml", "Gel Cream"),
        ("skincare", "Sevru Calm Gel 50ml", "Gel Cream"),
    ):
        fields = {"title": title, "option_text": option}
        reading = _unmarked(category, fields)
        assert reading.holds == BARE, (fields, _shown(reading))
    # the option text may say it once more
    for option in ("", "Gel Cream", "Gel", "50ml"):
        fields = {"title": "Sevru Calm Gel Cream 50ml", "option_text": option}
        shown = _shown(_unmarked("skincare", fields))
        assert "|gel_cream|50ml|" in shown, (fields, shown)


#: texts of one length, each of a kind that a reader walks in its own way
LONG_TEXTS = {
    "points": lambda size: ("1." * size)[:size],
    "dots": lambda size: "talc free ".ljust(size, "."),
    "a_percent": lambda size: "Cream 1-" + "1" * (size - 10) + "a%",
    "one_letter": lambda size: "a" * size,
    "blanks": lambda size: " " * size,
    "one_word": lambda size: ("velvet " * size)[:size],
    "arabic": lambda size: ("\u0643\u0631\u064a\u0645 " * size)[:size],
    "signs": lambda size: ("+-/.,()&%" * size)[:size],
    "a_house": lambda size: ("sevru nadira " * size)[:size],
    "a_form_word": lambda size: ("cream lipstick " * size)[:size],
    "digits": lambda size: "9" * size,
    "brackets": lambda size: ("[(" * size)[:size],
    "a_mix": lambda size: ("spf5 no.7, 3x 5ml - in " * size)[:size],
}
#: a plain text for each argument that takes one, beside the title of its category
LONG_FIELDS = {
    "title": "",
    "option_text": "50ml",
    "brand_text": "Sevru",
    "shade_text": "",
    "size_value": "50",
    "size_unit": "ml",
    "spf_text": "SPF50",
    "form_text": "Cream",
    "kind_text": "Skincare",
}
#: one text of the longest length needs a small part of a second; the bound leaves
#: seconds of room for a slow run
LONG_TEXT_SECONDS = 10.0


@pytest.mark.parametrize("field", tuple(LONG_FIELDS))
def test_category_rules_s27_a_text_over_the_bound_is_not_read(field):
    """A text of the longest length is read, in a time that has a bound. One with a sign
    more is read as a value that is no text is: not at all, and the listing is held."""
    most = _name("MOST_SIGNS")
    titles = {"makeup": "Nadira Halo Lipstick - Rosal", "skincare": CALM["title"]}
    for category, title in titles.items():
        # what no text is, is not read
        unread = _read(category, {"title": title, field: b"no text"})
        assert unread.holds, (category, field)
        for name, make in LONG_TEXTS.items():
            text, longer = make(most), make(most + 1)
            assert (len(text), len(longer)) == (most, most + 1), name
            started = time.perf_counter()
            _read(category, {"title": title, field: text})
            spent = time.perf_counter() - started
            assert spent < LONG_TEXT_SECONDS, (category, field, name, spent)
            found = _read(category, {"title": title, field: longer})
            assert found == unread, (category, field, name, _shown(found))
    # the last sign counts, whatever it is
    short = LONG_FIELDS[field] or titles["skincare"]
    fields = {"title": titles["skincare"], field: short}
    plain = _read("skincare", fields)
    fields[field] = short.ljust(most)
    assert _read("skincare", fields) == plain, field
    fields[field] = short.ljust(most + 1)
    assert "shade_or_size_unclear" in _read("skincare", fields).holds or (
        field == "title"
    ), field


def test_category_rules_s28_a_list_of_shades_over_the_bound_is_not_read():
    """A list with a value too many, with one that is too long, or with one that is no
    text is not read at all, and neither is what is no list. The listing is held."""
    most, longest = _name("MOST_SHADES"), _name("MOST_SIGNS")
    title = "Nadira Halo Lipstick - Rosal"
    keyed = _lips("halo", "n:rosal")
    names = tuple("Rosal %d" % number for number in range(1000, 1000 + most))
    for shades in (None, (), [], ("Rosal",), ("", "Rosal"), ("Rosal", *names[1:])):
        shown = _shown(_read("makeup", {"title": title, "shades": shades}))
        assert shown == keyed, (shades and shades[:2], shown)
    for kind in (tuple, list, set, frozenset):
        whole = kind(("Rosal", *names[1:]))
        assert len(whole) == most, kind
        shown = _shown(_read("makeup", {"title": title, "shades": whole}))
        assert shown == keyed, (kind, shown)
        for shades in (
            kind(("Rosal", *names)),
            kind(("Rosal", "a" * (longest + 1))),
            kind(("Rosal", 5)),
            kind(("Rosal", None)),
            kind((b"Rosal",)),
        ):
            shown = _shown(_read("makeup", {"title": title, "shades": shades}))
            assert shown == UNCLEAR, (kind, len(shades), shown)
    for shades in ("Rosal", "", 5, 0, False, b"", {"Rosal": 1}, iter(("Rosal",))):
        shown = _shown(_read("makeup", {"title": title, "shades": shades}))
        assert shown == UNCLEAR, (shades, shown)
    # also on a form that never has a shade
    shown = _shown(_read("skincare", {**CALM, "shades": 5}))
    assert shown == UNCLEAR, shown
    # the longest list of the longest names
    for make in (LONG_TEXTS["points"], LONG_TEXTS["one_letter"]):
        ends = ["%s %d" % (make(longest - 5), number) for number in range(1000, 9999)]
        started = time.perf_counter()
        _read("makeup", {"title": title, "shades": ends[:most]})
        spent = time.perf_counter() - started
        assert spent < LONG_TEXT_SECONDS, spent


class _Raising:
    """A value that answers nothing: not its truth, its length, its text or its
    parts."""

    def _refuse(self, *_):
        raise RuntimeError("nothing may be asked of this value")

    __bool__ = __len__ = __str__ = __repr__ = __iter__ = __eq__ = __float__ = _refuse
    __hash__ = None


def _nested():
    """A list so deep that Python cannot write it as a text."""
    out = []
    for _ in range(100000):
        out = [out]
    return out


def test_category_rules_s29_no_argument_makes_a_reading_raise():
    """Whatever is handed in for an argument. A size may be a text or a number; any
    other value is not read, and the listing is held."""
    wrong = []
    for field in (*LONG_FIELDS, "shades"):
        for make in (_Raising, _nested, lambda: [_Raising()], lambda: b"15"):
            for category, title in (("makeup", VELVET_265["title"]), ("skincare", "")):
                fields = {"title": title or CALM["title"], field: make()}
                rules = _rules(category)
                try:
                    reading = _name("read_listing")(rules, **fields)
                except Exception as error:
                    wrong.append((field, category, type(error).__name__))
                    continue
                held = "shade_or_size_unclear" in reading.holds or field == "title"
                if not (held and reading.holds):
                    wrong.append((field, category, reading.holds))
    assert wrong == [], wrong
    bare = {"title": "Sevru Calm Cream", "size_unit": "ml"}
    for value in ("50", 50, 50.0, Decimal("50"), Decimal("50.0")):
        shown = _shown(_read("skincare", {**bare, "size_value": value}))
        assert shown == CALM_VARIANT, (type(value), shown)
    for value in (
        float("nan"),
        float("inf"),
        -50,
        10**4000,
        10**5000,
        Decimal("NaN"),
        Decimal("sNaN"),
        Decimal("Infinity"),
        Decimal("1E+100000"),
        Decimal("9" * 5000),
        1j,
    ):
        assert _read("skincare", {**bare, "size_value": value}).holds, type(value)


@pytest.mark.parametrize("place", SUN_PLACES)
def test_category_rules_s30_a_place_before_the_form_on_a_sun_line(place):
    """A sun line is no word of the form: the first one that the title prints counts."""
    word = place.title()
    key = "skincare|sevru|area:%s-halvane-sunveil|sunscreen_tinted|50ml|unread|spf50|"
    for title, shade in (
        ("Sevru Halvane Sunveil - %s Tinted SPF50 50ml", "unread"),
        ("Sevru Halvane Sunveil | %s Tinted SPF50 50ml", "unread"),
        ("Sevru Halvane Sunveil %s Tinted SPF50 50ml", "unread"),
        ("Sevru %s Halvane Sunveil Tinted SPF50 50ml", "unread"),
        ("Sevru Halvane Sunveil - %s Tinted Sunscreen SPF50 50ml in Rose", "n:rose"),
    ):
        for read in (_unmarked, _read):
            shown = _shown(read("skincare", {"title": title % word}))
            wanted = key % place + shade + "|retail"
            assert shown == wanted, (title, read.__name__, shown)
    for title in (
        "Sevru Halvane Sunveil Tinted %s Rose 265 SPF50 50ml",
        "Sevru Halvane Sunveil Tinted SPF50 50ml %s Rose 265",
        "Sevru Halvane Sunveil Fluid %s Tinted SPF50 50ml",
        "Sevru Halvane Sunveil Tinted SPF50 50ml (%s Rose)",
    ):
        reading = _unmarked("skincare", {"title": title % word})
        assert reading.holds == BARE, (title, _shown(reading))
    # nor is a word of a line a place
    lines = LINES + (("%s halo" % place, "sevru", False),)
    title = "Sevru Calm Scalp Tinted Sunscreen %s Halo SPF50 50ml" % word
    shown = _shown(_unmarked("skincare", {"title": title}, lines=lines))
    assert "|sunscreen_tinted|50ml|" in shown, (title, shown)
    # with the word of the form in the option text alone no place stands before it
    fields = {"title": "Sevru Halvane Sunveil %s SPF50 50ml" % word}
    reading = _unmarked("skincare", {**fields, "option_text": "Tinted"})
    assert reading.holds == BARE, (word, _shown(reading))


def test_category_rules_s31_the_place_of_a_sunscreen_in_arabic():
    """An Arabic word has the place where it stands in the title, also when the Latin
    text says the same: "tinted sunscreen for the hands" names the form first."""
    form = "\u0648\u0627\u0642\u064a \u0634\u0645\u0633 \u0645\u0644\u0648\u0646"
    for place, word in (
        ("hand", "\u0644\u0644\u064a\u062f\u064a\u0646"),
        ("lip", "\u0644\u0644\u0634\u0641\u0627\u0647"),
        ("foot", "\u0644\u0644\u0642\u062f\u0645\u064a\u0646"),
    ):
        for text in (
            "%s %s SPF50 50ml" % (form, word),
            "%s %s Rose 265 SPF50 50ml" % (form, word),
            "%s %s Rose 265 Tinted Sunscreen SPF50 50ml" % (form, place.title()),
        ):
            reading = _unmarked("skincare", {"title": "Sevru Calm " + text})
            assert reading.holds == BARE, (ascii(text), _shown(reading))
        for text in (
            "%s %s SPF50 50ml" % (word, form),
            "%s %s SPF50 50ml" % (place.title(), form),
        ):
            shown = _shown(_unmarked("skincare", {"title": "Sevru Calm " + text}))
            wanted = "|area:%s-calm|sunscreen_tinted|50ml|" % place
            assert wanted in shown, (ascii(text), shown)


def test_category_rules_s32_a_form_of_one_place_counts_in_the_title_alone():
    """A form that names its place is a second sign when its phrase stands in the title.
    One of the option text alone says nothing about what the title sells."""
    for category, title, option in (
        ("skincare", "Sevru Cake Topper 50ml", "Hand Cream"),
        ("skincare", "Sevru Cake Topper 50ml", "Foot Cream"),
        ("skincare", "Sevru Cake Topper 50ml", "Eye Cream"),
        ("skincare", "Sevru Cake Topper 50ml", "Face Cream"),
        ("skincare", "Sevru Cake Topper 200ml", "Body Lotion"),
        ("skincare", "Sevru Calm Cream 50ml", "Hand Cream"),
        ("makeup", "Sevru Cake Topper 8ml", "Mascara"),
    ):
        fields = {"title": title, "option_text": option}
        reading = _unmarked(category, fields)
        assert reading.holds == BARE, (fields, _shown(reading))
    # the option text may say it once more, and a place in the title is a sign itself
    for title, option, wanted in (
        ("Sevru Calm Hand Cream 50ml", "", "|hand_cream|50ml|"),
        ("Sevru Calm Hand Cream 50ml", "Hand Cream", "|hand_cream|50ml|"),
        ("Sevru Calm Eye Cream 15ml", "Eye Cream", "|eye_cream|15ml|"),
        ("Sevru Calm Face Cream 50ml", "Cream", "|cream|50ml|"),
        ("Sevru Calm for Eyes 15ml", "Eye Cream", "|eye_cream|15ml|"),
    ):
        fields = {"title": title, "option_text": option}
        shown = _shown(_unmarked("skincare", fields))
        assert wanted in shown, (fields, shown)


def test_category_rules_s33_a_hand_cream_of_the_option_text_names_no_product():
    """A form phrase that names a place takes the sign of the SPF from a sunscreen when
    it stands in the title. One of the option text alone does not."""
    key = "skincare|sevru|%s|50ml|unread|spf50|none|retail"
    fields = {"title": "Sevru Calm Hand Sunscreen SPF50 50ml"}
    for option, name in (
        ("", "area:hand-calm|sunscreen"),
        ("Hand Cream", "area:hand-calm-hand|sunscreen_cream"),
    ):
        shown = _shown(_unmarked("skincare", {**fields, "option_text": option}))
        assert shown == key % name, (option, shown)


def test_category_rules_s34_a_list_of_shades_has_one_of_four_types():
    """A type of the caller's own is not read, also one that is made from a list: its
    truth and its length may be a program."""

    def refuse(*_):
        raise RuntimeError("nothing may be asked of this value")

    fields = {"title": "Nadira Halo Lipstick - Rosal"}
    for kind in (tuple, list, set, frozenset):
        shown = _shown(_read("makeup", {**fields, "shades": kind(("Rosal",))}))
        assert shown == _lips("halo", "n:rosal"), (kind, shown)
        for name in ("__bool__", "__len__", "__iter__", "calm"):
            own = type("Own", (kind,), {name: refuse})(("Rosal",))
            try:
                shown = _shown(_read("makeup", {**fields, "shades": own}))
            except RuntimeError:
                shown = "raises"
            assert shown == UNCLEAR, (kind, name, shown)


#: signs that the fold writes as several: three dots, a number with its dot, a number in
#: brackets, a word of eighteen letters, and a unit
WIDE_SIGNS = ("\u2026", "\u2488", "\u2474", "\ufdfa", "\u33a5")


def test_category_rules_s35_a_text_over_the_bound_in_the_fold_is_not_read():
    """A text is measured as it comes in, and once more as the fold writes it, before
    any reader sees it."""
    most, fold = _name("MOST_SIGNS"), _inside("lists").fold
    clean = _name("clean_reference")
    for category, title in (
        ("makeup", "Nadira Halo Lipstick - Rosal"),
        ("skincare", CALM["title"]),
    ):
        rules = _rules(category)
        for sign in WIDE_SIGNS:
            assert len(fold(sign)) > 1, ascii(sign)
            wide = sign * most
            for field in LONG_FIELDS:
                unread = _read(category, {"title": title, field: b"no text"})
                started = time.perf_counter()
                found = _read(category, {"title": title, field: wide})
                spent = time.perf_counter() - started
                assert found.holds and found == unread, (field, ascii(sign))
                assert spent < LONG_TEXT_SECONDS, (field, ascii(sign), spent)
            assert clean(rules, wide) == clean(rules, None), ascii(sign)
            started = time.perf_counter()
            fields = {"title": title, "shades": [wide] * _name("MOST_SHADES")}
            shown = _shown(_read(category, fields))
            assert shown == UNCLEAR, (category, ascii(sign), shown)
            assert time.perf_counter() - started < LONG_TEXT_SECONDS, ascii(sign)
        # the last sign counts
        dots = "\u2026"
        assert clean(rules, "a" * (most - 3) + dots).text == "a" * (most - 3) + "..."
        assert clean(rules, "a" * (most - 2) + dots).text == ""
        # in a text and in a value of the list alike
        option = "a" * (most - 2) + dots
        assert _read(category, {"title": title, "option_text": option}) == (
            _read(category, {"title": title, "option_text": 5})
        ), category


# ---------------------------------------------------------------------------
# a run of listings (RED)
# ---------------------------------------------------------------------------


def _taking(name, parameter):
    """A name of the package that takes the parameter."""
    found = parameter in inspect.signature(_name(name)).parameters
    assert found, "%s does not take %s (not built)" % (name, parameter)
    return _name(name)


def _version(key):
    return KEY_VERSION.get(key.split("|")[0], "")


def _stored(product, variant="", hosts=(), codes=(), version=None, **more):
    """A stored row; its key was made under the version of today when none is named."""
    more["key_version"] = _version(product) if version is None else version
    return _taking("Stored", "key_version")(product, variant, hosts, codes, **more)


def _alias(kind, from_key, to_key, evidence, version=None):
    version = _version(from_key) if version is None else version
    made = _taking("Alias", "key_version")
    return made(kind, from_key, to_key, evidence, version)


def _listing(ref, category, title, *codes, host=None):
    """A listing; a bare code is a gtin; ref a stands at s1, b at s2, and so on."""
    pairs = tuple(("gtin", c) if isinstance(c, str) else c for c in codes)
    where = "s%d.example.test" % (ord(ref) - 96) if host is None else host
    return _name("Listing")(ref, where, _read(category, {"title": title}), pairs)


def _run(category, listings, stored=(), aliases=()):
    """The result of a run, and its outcomes by ref (one per listing, in order)."""
    result = _name("group_pass")(_rules(category), listings, stored, aliases)
    assert [o.ref for o in result.outcomes] == [x.ref for x in listings]
    return result, {o.ref: o for o in result.outcomes}


def _assert_held(outcome, reason, candidates=None):
    assert (outcome.state, outcome.reason) == ("held", reason), outcome
    assert outcome.product_key is None, outcome
    assert outcome.variant_key is None, outcome
    if candidates is not None:
        assert tuple(outcome.candidates) == tuple(candidates), outcome


def _assert_keyed(outcome, key):
    assert (outcome.state, outcome.variant_key) == ("keyed", key), outcome
    assert outcome.product_key == "|".join(key.split("|")[:4]), outcome


def _velvet(ref, tail, *codes, host=None):
    title = "Nadira Velvet Foundation " + tail
    return _listing(ref, "makeup", title, *codes, host=host)


VELVET_VARIANT = VELVET_KEY + "|c:265|30ml|unread|retail"
CALM_VARIANT = CALM_KEY + "|50ml|unread|unread|none|retail"
BARRIER_KEY = "skincare|sevru|barrier-calm|cream"


def test_category_rules_g01_a_short_name_inside_two_longer_ones():
    stored = _stored
    longer = (
        "makeup|nadira|dewy-nim-soft|foundation",
        "makeup|nadira|matte-nim-plain|foundation",
    )
    short = _listing("a", "makeup", "Nadira Nim Foundation 265 30ml")
    for order in (longer, longer[::-1]):
        _, out = _run("makeup", [short], [stored(key) for key in order])
        _assert_held(out["a"], "identity_ambiguous", longer)


def test_category_rules_g02_a_successor_names_the_short_product():
    alias = _alias
    listing = _listing("a", "skincare", CALM["title"])
    stored = [_stored(BARRIER_KEY)]
    known = [alias("successor", CALM_KEY, BARRIER_KEY, "house notice")]
    _, out = _run("skincare", [listing], stored, known)
    _assert_keyed(out["a"], CALM_VARIANT)
    assert out["a"].linked_to == BARRIER_KEY
    empty = [alias("successor", CALM_KEY, BARRIER_KEY, "")]
    _, out = _run("skincare", [listing], stored, empty)
    _assert_held(out["a"], "identity_ambiguous", (BARRIER_KEY,))
    turned = [alias("successor", BARRIER_KEY, CALM_KEY, "house notice")]
    _, out = _run("skincare", [listing], stored, turned)
    _assert_held(out["a"], "identity_ambiguous", (BARRIER_KEY,))


def test_category_rules_g03_a_confirmed_stored_product():
    make = _stored
    listing = _listing("a", "skincare", CALM["title"])
    stored = [make(BARRIER_KEY), make(CALM_KEY, confirmed=True)]
    _, out = _run("skincare", [listing], stored)
    _assert_keyed(out["a"], CALM_VARIANT)
    stored = [make(BARRIER_KEY), make(CALM_KEY)]
    _, out = _run("skincare", [listing], stored)
    _assert_held(out["a"], "identity_ambiguous", (BARRIER_KEY,))
    lotion = [make("skincare|sevru|barrier-calm|lotion")]
    _, out = _run("skincare", [listing], lotion)
    _assert_keyed(out["a"], CALM_VARIANT)
    bare = _listing("b", "skincare", "Sevru Aqua Sunscreen SPF50 50ml")
    fluid = "skincare|sevru|aqua|sunscreen_fluid"
    _, out = _run("skincare", [bare], [make(fluid)])
    _assert_held(out["b"], "identity_ambiguous", (fluid,))
    # the other way round the longer name is the clear one
    textured = _listing("c", "skincare", "Sevru Aqua Sunscreen Fluid SPF50 50ml")
    _, out = _run("skincare", [textured], [make("skincare|sevru|aqua|sunscreen")])
    _assert_keyed(out["c"], fluid + "|50ml|unread|spf50|none|retail")


def test_category_rules_g04_one_code_in_two_categories():
    cream = _listing("a", "makeup", "Tavri Glow BB Cream 45ml - Light", CODE_A)
    title = "Tavri Glow Tinted Sunscreen SPF30 45ml - Light"
    sun = _listing("b", "skincare", title, CODE_A)
    bare = _listing("c", "makeup", "Tavri Glow 45ml", CODE_A)
    assert tuple(bare.reading.holds) == ("form_unknown",)
    products = (
        "makeup|tavri|glow|bb_cream",
        "skincare|tavri|glow|sunscreen_tinted",
    )
    for category in CATEGORIES:
        _, out = _run(category, [cream, sun])
        _assert_held(out["a"], "barcode_conflict", products)
        _assert_held(out["b"], "barcode_conflict", products)
        _, out = _run(category, [bare, sun])
        _assert_held(out["b"], "barcode_conflict")
        _assert_held(out["c"], "barcode_conflict")
        assert products[1] in out["c"].candidates


def test_category_rules_g05_a_placeholder_joins_nothing():
    listings = []
    for n in range(20):
        reading = _read("skincare", {"title": "Sevru Calm Cream %dml" % (10 + n)})
        codes = (("gtin", PLACEHOLDER),)
        listings.append(
            _name("Listing")("r%02d" % n, "s1.example.test", reading, codes)
        )
    result, out = _run("skincare", listings)
    assert {o.state for o in out.values()} == {"keyed"}
    assert len({o.variant_key for o in out.values()}) == 20
    assert dict(result.counts).get("identifier_placeholder") == 20
    assert dict(result.counts).get("keyed") == 20
    assert dict(result.counts).get("stray_percent") == 0
    stray = _listing("a", "skincare", "Sevru Calm Serum 5% 30ml")
    result, _ = _run("skincare", [stray])
    assert dict(result.counts).get("stray_percent") == 1


def test_category_rules_g06_one_code_on_two_sizes():
    listings = [_velvet("a", "265 30ml", CODE_A), _velvet("b", "265 50ml", CODE_A)]
    result, out = _run("makeup", listings)
    _assert_held(out["a"], "barcode_conflict", (VELVET_KEY,))
    _assert_held(out["b"], "barcode_conflict", (VELVET_KEY,))
    assert dict(result.counts).get("barcode_conflict") == 2
    other = VELVET_KEY + "|c:265|50ml|unread|retail"
    codes = (("gtin", CODE_A),)
    stored = [_stored(VELVET_KEY, other, ("s9.example.test",), codes)]
    _, out = _run("makeup", listings[:1], stored)
    _assert_held(out["a"], "barcode_conflict", (VELVET_KEY,))


def test_category_rules_g07_two_codes_on_one_key_at_two_hosts():
    listings = [_velvet("a", "265 30ml", CODE_A), _velvet("b", "265 30ml", CODE_B)]
    _, out = _run("makeup", listings)
    _assert_held(out["a"], "key_conflict")
    _assert_held(out["b"], "key_conflict")
    codes = (("gtin", CODE_B),)
    stored = [_stored(VELVET_KEY, VELVET_VARIANT, ("s9.example.test",), codes)]
    _, out = _run("makeup", listings[:1], stored)
    _assert_held(out["a"], "key_conflict")


def test_category_rules_g08_two_codes_on_one_key_at_one_host():
    host = "s1.example.test"
    listings = [
        _velvet("a", "265 30ml", CODE_A, host=host),
        _velvet("b", "265 30ml", CODE_B, host=host),
    ]
    _, out = _run("makeup", listings)
    _assert_keyed(out["a"], VELVET_VARIANT)
    _assert_keyed(out["b"], VELVET_VARIANT)


def test_category_rules_g09_a_code_at_two_hosts_gives_the_missing_size():
    listings = [
        _velvet("a", "265 30ml", CODE_A),
        _velvet("b", "265 30ml", CODE_A),
        _velvet("c", "265", CODE_A),
    ]
    assert tuple(listings[2].reading.holds) == ("size_not_read",)
    _, out = _run("makeup", listings)
    for ref in "abc":
        _assert_keyed(out[ref], VELVET_VARIANT)
    codes = (("gtin", CODE_A),)
    hosts = ("s8.example.test", "s9.example.test")
    stored = [_stored(VELVET_KEY, VELVET_VARIANT, hosts, codes)]
    _, out = _run("makeup", listings[2:], stored)
    _assert_keyed(out["c"], VELVET_VARIANT)


def test_category_rules_g10_a_code_at_one_host_gives_nothing():
    listings = [_velvet("a", "265 30ml", CODE_A), _velvet("c", "265", CODE_A)]
    _, out = _run("makeup", listings)
    _assert_keyed(out["a"], VELVET_VARIANT)
    _assert_held(out["c"], "size_not_read")


def test_category_rules_g11_one_code_under_two_kinds_is_only_named():
    listings = [
        _listing("a", "skincare", CALM["title"], CODE_A),
        _listing("b", "skincare", "Sevru Calm Cream 30ml", ("sku", CODE_A)),
    ]
    result, out = _run("skincare", listings)
    _assert_keyed(out["a"], CALM_VARIANT)
    _assert_keyed(out["b"], CALM_KEY + "|30ml|unread|unread|none|retail")
    assert [set(pair) for pair in result.nominations] == [{"a", "b"}]
    assert dict(result.counts).get("candidate_shared_identity") == 1


def test_category_rules_g12_one_strength_of_two():
    one = "Sevru Niacinamide 10% Panthenol Serum 30ml"
    two = "Sevru Niacinamide 10% Panthenol 1% Serum 30ml"
    key = (
        "skincare|sevru|niacinamide-panthenol|serum"
        "|30ml|niacinamide_10pct+panthenol_1pct|none|none|retail"
    )
    listings = [_listing("a", "skincare", one), _listing("b", "skincare", two)]
    for order in (listings, listings[::-1]):
        _, out = _run("skincare", order)
        _assert_held(out["a"], "strength_partial")
        _assert_keyed(out["b"], key)


def test_category_rules_g13_a_near_spelling_joins_nothing():
    other = "Nadira Velvett Foundation 265 30ml"
    listings = [_velvet("a", "265 30ml"), _listing("b", "makeup", other)]
    result, out = _run("makeup", listings)
    _assert_keyed(out["a"], VELVET_VARIANT)
    _assert_keyed(out["b"], VELVET_VARIANT.replace("velvet", "velvett"))
    assert tuple(result.nominations) == ()


def test_category_rules_g14_the_order_of_the_listings_changes_nothing():
    listings = [
        _listing("a", "skincare", CALM["title"]),
        _listing("b", "skincare", "Sevru Calm Night Cream 50ml"),
        _listing("c", "skincare", "Sevru Calm Rich Cream 50ml", CODE_A),
        _listing("d", "skincare", "Sevru Calm Cream", CODE_A),
        _listing("e", "skincare", CALM["title"], CODE_A),
    ]
    _, first = _run("skincare", listings)
    rich = "skincare|sevru|calm-rich|cream"
    night = "skincare|sevru|calm-night|cream"
    tail = "|50ml|unread|unread|none|retail"
    _assert_held(first["a"], "identity_ambiguous", (night, rich))
    _assert_keyed(first["b"], night + tail)
    _assert_held(first["c"], "identity_ambiguous", (rich, CALM_KEY))
    _assert_held(first["d"], "size_not_read")
    _assert_held(first["e"], "identity_ambiguous", (rich, CALM_KEY))
    for order in itertools.permutations(listings):
        _, out = _run("skincare", list(order))
        assert out == first, [x.ref for x in order]


def test_category_rules_g15_grams_are_not_millilitres():
    listings = [
        _listing("a", "skincare", "Sevru Calm Cream 50g"),
        _listing("b", "skincare", CALM["title"]),
    ]
    _, out = _run("skincare", listings)
    _assert_keyed(out["a"], CALM_KEY + "|50g|unread|unread|none|retail")
    _assert_keyed(out["b"], CALM_VARIANT)


def test_category_rules_g16_a_title_with_no_form_carries_its_candidates():
    make = _stored
    listing = _listing("a", "skincare", "Sevru Calm 50ml")
    stored = [
        make(CALM_KEY),
        make(BARRIER_KEY),
        make("skincare|sevru|barrier|cream"),
        make("skincare|tavri|calm|cream"),
    ]
    _, out = _run("skincare", [listing], stored)
    _assert_held(out["a"], "form_unknown", (BARRIER_KEY, CALM_KEY))


def test_category_rules_g17_one_code_on_a_cream_and_a_lotion():
    listings = [
        _listing("a", "skincare", CALM["title"], CODE_A),
        _listing("b", "skincare", "Sevru Calm Lotion 50ml", CODE_A),
    ]
    _, out = _run("skincare", listings)
    products = (CALM_KEY, "skincare|sevru|calm|lotion")
    _assert_held(out["a"], "barcode_conflict", products)
    _assert_held(out["b"], "barcode_conflict", products)


def test_category_rules_g18_one_code_on_two_shades():
    listings = [_velvet("a", "265 30ml", CODE_A), _velvet("b", "385 30ml", CODE_A)]
    _, out = _run("makeup", listings)
    _assert_held(out["a"], "barcode_conflict", (VELVET_KEY,))
    _assert_held(out["b"], "barcode_conflict", (VELVET_KEY,))


def test_category_rules_g19_one_code_on_two_houses():
    other = "Tavri Velvet Foundation 265 30ml"
    listings = [
        _velvet("a", "265 30ml", CODE_A),
        _listing("b", "makeup", other, CODE_A),
    ]
    _, out = _run("makeup", listings)
    products = (VELVET_KEY, "makeup|tavri|velvet|foundation")
    _assert_held(out["a"], "barcode_conflict", products)
    _assert_held(out["b"], "barcode_conflict", products)


def test_category_rules_g20_an_alias_to_no_other_product_settles_nothing():
    alias = _alias
    listing = _listing("a", "skincare", CALM["title"])
    stored = [_stored(BARRIER_KEY)]
    for target in (CALM_KEY + "|n:rose", "calm cream", CALM_KEY):
        known = [alias("same_item", CALM_KEY, target, "house notice")]
        _, out = _run("skincare", [listing], stored, known)
        _assert_held(out["a"], "identity_ambiguous", (BARRIER_KEY,))


def test_category_rules_g21_a_run_handed_in_as_iterators():
    make = _stored
    listings = [
        _listing("a", "skincare", CALM["title"]),
        _listing("b", "skincare", "Sevru Barrier Cream 50ml"),
    ]
    barrier = "skincare|sevru|barrier|cream"
    stored = [make(BARRIER_KEY), make(CALM_KEY, confirmed=True), make(barrier)]
    known = [_alias("successor", barrier, BARRIER_KEY, "house notice")]
    whole, out = _run("skincare", listings, stored, known)
    _assert_keyed(out["a"], CALM_VARIANT)
    assert out["b"].linked_to == BARRIER_KEY
    rules, group_pass = _rules("skincare"), _name("group_pass")
    assert group_pass(rules, iter(listings), iter(stored), iter(known)) == whole


def test_category_rules_g22_a_run_of_one_code_is_compared_once(monkeypatch):
    """Ten times the listings of one code are ten times the work, not a hundred."""
    pairs = _inside("pairs")
    conflict, compared, walks, work = pairs._conflict, [], [], []

    class Ref(str):
        """A ref that counts how often it is set against another one."""

        def __lt__(self, other):
            compared.append(1)
            return str(self) < str(other)

    class Known(list):
        """Aliases that count how often they are walked."""

        def __iter__(self):
            walks.append(1)
            return super().__iter__()

    def counted(rules, rows):
        compared.extend(rows)
        return conflict(rules, rows)

    monkeypatch.setattr(pairs, "_conflict", counted)
    reading = _read("skincare", {"title": CALM["title"]})
    codes = (("gtin", CODE_A),)
    for number in (10, 100):
        listings = [
            _name("Listing")(Ref(n), "s%d.example.test" % n, reading, codes)
            for n in range(number)
        ]
        # one without a code is not settled by the others
        listings.append(_name("Listing")(Ref(number), "s0.example.test", reading))
        compared.clear()
        result, out = _run("skincare", listings, (), Known())
        assert {o.variant_key for o in out.values()} == {CALM_VARIANT}
        assert result.nominations == ()
        work.append(len(compared))
    assert 0 < work[1] <= 10 * work[0], work
    assert len(walks) == 2, "the aliases are walked once in a run"


def test_category_rules_g23_a_code_on_two_names_gives_no_size():
    """One of the two variants stands at two hosts; the code still names both."""
    listings = [
        _listing("a", "skincare", CALM["title"], CODE_A),
        _listing("b", "skincare", CALM["title"], CODE_A),
        _listing("c", "skincare", "Sevru Calm Rich Cream 50ml", CODE_A),
        _listing("d", "skincare", "Sevru Calm Cream", CODE_A),
    ]
    _, out = _run("skincare", listings)
    _assert_held(out["d"], "size_not_read")


def test_category_rules_g24_which_key_leads_a_joined_group():
    """The one at most hosts, then the first. Two names are never one group."""
    night, rich = "skincare|sevru|calm-night|cream", "skincare|sevru|calm-rich|cream"
    calm = _listing("a", "skincare", CALM["title"], CODE_A)
    again = _listing("b", "skincare", CALM["title"], CODE_A)
    other = _listing("c", "skincare", "Sevru Calm Rich Cream 50ml", CODE_A)
    dark = _listing("d", "skincare", "Sevru Calm Night Cream 50ml", CODE_A)
    for listings, names in (
        ((calm, again, other), (rich, CALM_KEY)),
        ((other, dark), (night, rich)),
    ):
        for order in (listings, listings[::-1]):
            _, out = _run("skincare", order)
            for outcome in out.values():
                _assert_held(outcome, "identity_ambiguous", names)
    sun = _listing("c", "skincare", "Sevru Calm Cream SPF30 50ml", CODE_A)
    more = _listing("d", "skincare", "Sevru Calm Cream SPF30 50ml", CODE_A)
    full = CALM_KEY + "|50ml|unread|spf30|none|retail"
    for listings, wanted in (
        ((calm, sun), [full, full]),
        ((calm, sun, more), [full] * 3),
        ((calm, again, sun), [CALM_VARIANT, CALM_VARIANT, None]),
    ):
        _, out = _run("skincare", listings)
        assert [o.variant_key for o in out.values()] == wanted
    # of two keys under one code none gives a listing its missing size
    bare = _listing("e", "skincare", "Sevru Calm Cream", CODE_A)
    _, out = _run("skincare", [calm, again, sun, bare])
    _assert_held(out["e"], "size_not_read")


def test_category_rules_g25_a_joined_short_name_is_settled():
    listings = [
        _listing("a", "skincare", CALM["title"], CODE_A),
        _listing("b", "skincare", CALM["title"], CODE_A),
    ]
    _, out = _run("skincare", listings, [_stored(BARRIER_KEY)])
    _assert_keyed(out["a"], CALM_VARIANT)
    _assert_keyed(out["b"], CALM_VARIANT)


def test_category_rules_g26_which_aliases_settle_a_short_name():
    alias = _alias
    listing = _listing("a", "skincare", CALM["title"])
    stored = [_stored(BARRIER_KEY)]
    same = [alias("same_item", CALM_KEY, BARRIER_KEY, "house notice")]
    _, out = _run("skincare", [listing], stored, same)
    _assert_keyed(out["a"], CALM_VARIANT)
    assert out["a"].linked_to == BARRIER_KEY
    renamed = [alias("renamed_same_formula", CALM_KEY, BARRIER_KEY, "house notice")]
    _, out = _run("skincare", [listing], stored, renamed)
    _assert_held(out["a"], "identity_ambiguous", (BARRIER_KEY,))


def test_category_rules_g27_a_held_listing_settles_no_short_name():
    """A kit under the same code has no key, so nothing was joined; nor does one
    listing with two codes join itself."""
    listings = [
        _listing("a", "skincare", CALM["title"], CODE_A),
        _listing("b", "skincare", "Sevru Calm Cream Kit 50ml", CODE_A),
    ]
    _, out = _run("skincare", listings, [_stored(BARRIER_KEY)])
    _assert_held(out["a"], "identity_ambiguous", (BARRIER_KEY,))
    _assert_held(out["b"], "kit")
    alone = _listing("a", "skincare", CALM["title"], CODE_A, CODE_B)
    _, out = _run("skincare", [alone], [_stored(BARRIER_KEY)])
    _assert_held(out["a"], "identity_ambiguous", (BARRIER_KEY,))


def test_category_rules_g28_no_strength_beside_a_strength():
    key = "skincare|sevru|ureatarn|lotion|240ml|urea_5pct|unread|none|retail"
    listings = [
        _listing("a", "skincare", "Sevru UreaTarn Lotion 240ml"),
        _listing("b", "skincare", "Sevru UreaTarn 5% Lotion 240ml"),
    ]
    for order in (listings, listings[::-1]):
        _, out = _run("skincare", order)
        _assert_held(out["a"], "strength_partial")
        _assert_keyed(out["b"], key)


def test_category_rules_g29_a_lost_digit_is_not_settled_by_a_code():
    """The size alone is missing, and the code would give it; but the title prints one
    more number, so it may be another shade."""
    listings = [
        _velvet("a", "265 30ml", CODE_A),
        _velvet("b", "265 30ml", CODE_A),
        _velvet("c", "265 1,5", CODE_A),
    ]
    _, out = _run("makeup", listings)
    _assert_keyed(out["a"], VELVET_VARIANT)
    _assert_held(out["c"], "shade_or_size_unclear")


def _calm(ref, tail, *codes, host=None):
    return _listing(ref, "skincare", "Sevru Calm " + tail, *codes, host=host)


def _found(category, listings, stored=(), aliases=()):
    """What the run says of each listing: its key, or the word that holds it."""
    out = _run(category, listings, stored, aliases)[1]
    return [out[one.ref].variant_key or out[one.ref].reason for one in listings]


def test_category_rules_g30_two_codes_and_a_shop_that_is_not_known():
    """Two codes on one key are one shop's own numbers or two items. With no host nobody
    knows which, so the listing is held, and not as a conflict."""
    one = _velvet("a", "265 30ml", CODE_A)
    other = (VELVET_KEY, VELVET_VARIANT)
    for hosts in ((), ("",), (None,)):
        stored = [_stored(*other, hosts, (("gtin", CODE_B),))]
        assert _found("makeup", [one], stored) == ["identity_ambiguous"], hosts
    nowhere = _velvet("b", "265 30ml", CODE_B, host="")
    assert _found("makeup", [one, nowhere]) == ["identity_ambiguous"] * 2
    # the same code says nothing against it, and one listing may have two codes
    stored = [_stored(*other, (), (("gtin", CODE_A),))]
    assert _found("makeup", [one], stored) == [VELVET_VARIANT]
    both = _velvet("a", "265 30ml", CODE_A, CODE_B, host="")
    again = _velvet("b", "265 30ml", CODE_A, CODE_B, host="")
    assert _found("makeup", [both]) == [VELVET_VARIANT]
    assert _found("makeup", [both, again]) == [VELVET_VARIANT] * 2


def test_category_rules_g31_one_listing_handed_in_twice_is_one():
    """It settles no short name: another shop with the code does, or a listing that
    reads otherwise."""
    stored = [_stored(BARRIER_KEY)]
    host = "s1.example.test"
    one = _calm("a", "Cream 50ml", CODE_A, host=host)
    doubt = ["identity_ambiguous"] * 2
    for again in (host, "", "WWW." + host):
        second = _calm("b", "Cream 50ml", CODE_A, host=again)
        assert _found("skincare", [one, second], stored) == doubt, again
    nowhere = [_calm(ref, "Cream 50ml", CODE_A, host="") for ref in "ab"]
    assert _found("skincare", nowhere, stored) == doubt
    own = [_stored(CALM_KEY, CALM_VARIANT, (host,), (("gtin", CODE_A),))]
    assert _found("skincare", [one], stored + own) == doubt[:1]
    second = _calm("b", "Cream 50ml", CODE_A, host="s2.example.test")
    assert _found("skincare", [one, second], stored) == [CALM_VARIANT] * 2
    # one at no known shop beside two known ones: one of these is another
    third = _calm("c", "Cream 50ml", CODE_A, host="")
    assert _found("skincare", [one, second, third], stored) == [CALM_VARIANT] * 3


def test_category_rules_g32_a_stored_key_of_another_version_is_not_compared():
    """What it would say is not known: the listings of its category are held, and those
    with a code of it, until the key is made again."""
    calm = _calm("a", "Cream 50ml", CODE_A)
    velvet = _velvet("b", "265 30ml", CODE_B)
    kit = _calm("c", "Cream Kit 50ml", CODE_A)
    for version in ("sc0", "", None, "mk1"):
        old = _stored("skincare|tavri|dune|lotion", version=version or "")
        assert _found("skincare", [calm, kit], [old]) == ["key_outdated", "kit"]
        assert _found("makeup", [velvet], [old]) == [VELVET_VARIANT], version
    codes = (("gtin", CODE_B),)
    old = _stored(CALM_KEY, CALM_VARIANT, ("s9.example.test",), codes, version="sc0")
    assert _found("makeup", [velvet], [old]) == ["key_outdated"]
    result, _ = _run("makeup", [velvet], [old])
    assert dict(result.counts).get("key_outdated") == 1
    assert _found("skincare", [calm], [_stored(CALM_KEY)]) == [CALM_VARIANT]
    # so is a key of today with no value on an axis that its form requires: it gives a
    # listing with its code nothing. An axis that a form may have is no such axis
    hosts = ("s8.example.test", "s9.example.test")
    shadeless = VELVET_KEY + "|unread|30ml|unread|retail"
    bare = _velvet("d", "30ml", CODE_A)
    assert tuple(bare.reading.holds) == ("shade_not_read",)
    old = _stored(VELVET_KEY, shadeless, hosts, (("gtin", CODE_A),))
    found = _found("makeup", [velvet, bare], [old])
    assert found == ["key_outdated", "shade_not_read"]
    assert _found("skincare", [calm], [old]) == ["key_outdated"]
    product = "makeup|nadira|calm|mascara"
    mascara = _stored(product, product + "|unread|unread|none|retail", hosts)
    assert _found("makeup", [velvet], [mascara]) == [VELVET_VARIANT]


def test_category_rules_g33_a_code_takes_no_value_away():
    """A listing takes no key that leaves out what it says itself: it is held."""
    product, host = "makeup|nadira|calm|mascara", "s9.example.test"
    title = "Nadira Calm %sMascara 10ml"
    key = product + "|%s|10ml|none|retail"
    umber = _listing("a", "makeup", title % "" + " - Umber", CODE_A)
    plain = [_listing(ref, "makeup", title % "", CODE_A) for ref in "bc"]
    for order in ([umber, *plain], [*plain, umber]):
        _, out = _run("makeup", order)
        _assert_held(out["a"], "barcode_conflict", (product,))
        _assert_keyed(out["b"], key % "unread")
    # two shades of one shop never end under one key through a title that names none
    for more in ("Volume ", ""):
        listings = [
            _listing("a", "makeup", title % "" + " - Umber", CODE_A, host=host),
            _listing("b", "makeup", title % "" + " - Onyx", CODE_B, host=host),
            _listing("c", "makeup", title % more, CODE_A, host=host),
            _listing("d", "makeup", title % more, CODE_B, host=host),
        ]
        found = _found("makeup", listings)
        if more:
            assert found == ["identity_ambiguous"] * 4
        else:
            assert found == [key % "n:umber", key % "n:onyx"] * 2
    # an SPF and the texture of a form are such values too
    aqua = "skincare|sevru|aqua|sunscreen|50ml|unread|spf50|none|retail"
    for names, wanted in (
        (("Calm Cream 50ml", "Calm Cream SPF30 50ml"), CALM_VARIANT),
        (("Aqua Sunscreen SPF50 50ml", "Aqua Sunscreen Fluid SPF50 50ml"), aqua),
    ):
        rows = [
            _listing(ref, "skincare", "Sevru " + names[ref == "c"], CODE_A)
            for ref in "abc"
        ]
        found = _found("skincare", rows)
        assert found == [wanted, wanted, "barcode_conflict"], names
    # a listing with no size of its own keeps its hold
    rows = [_calm(ref, "Cream 50ml", CODE_A) for ref in "ab"]
    found = _found("skincare", rows + [_calm("c", "Cream SPF30", CODE_A)])
    assert found == [CALM_VARIANT, CALM_VARIANT, "size_not_read"]
    # at one shop each, the key that says more is no loss for the other
    full = CALM_KEY + "|50ml|unread|spf30|none|retail"
    rows = [_calm("a", "Cream 50ml", CODE_A), _calm("b", "Cream SPF30 50ml", CODE_A)]
    assert _found("skincare", rows) == [full, full]


def test_category_rules_g34_a_code_gives_no_value_that_was_not_read():
    """A listing that prints no SPF gets the one of its code at two shops; one that
    prints an SPF nobody can read does not. So it is with a shade."""
    aqua = "Sevru Aqua Sunscreen "
    key = "skincare|sevru|aqua|sunscreen|50ml|unread|spf50|none|retail"
    sure = [_listing(r, "skincare", aqua + "SPF50 50ml", CODE_A) for r in "ab"]
    for text, wanted in (
        ("50ml", key),
        ("SPF 050 50ml", "spf_not_read"),
        ("SPF30/50 50ml", "spf_not_read"),
        ("SPF30 SPF50 50ml", "spf_not_read"),
    ):
        asked = _listing("c", "skincare", aqua + text, CODE_A)
        assert tuple(asked.reading.holds) == ("spf_not_read",), text
        assert _found("skincare", sure + [asked]) == [key, key, wanted], text
    # it gets no key, but a second code on it still counts against the key of its first
    asked = _listing("c", "skincare", aqua + "SPF 050 50ml", CODE_A, CODE_B)
    found = _found("skincare", [*sure, asked])
    assert found == ["key_conflict", "key_conflict", "spf_not_read"]
    # a shade in its field or in the option text
    sure = [_velvet(ref, "265 30ml", CODE_A) for ref in "ab"]
    for fields, wanted in (
        ({}, VELVET_VARIANT),
        ({"shade_text": "1,5"}, "shade_not_read"),
        ({"option_text": "1-1"}, "shade_not_read"),
    ):
        title = {"title": "Nadira Velvet Foundation 30ml"}
        reading = _read("makeup", {**title, **fields})
        assert tuple(reading.holds) == ("shade_not_read",), fields
        codes = (("gtin", CODE_A),)
        asked = _name("Listing")("c", "s3.example.test", reading, codes)
        found = _found("makeup", [*sure, asked])
        assert found == [VELVET_VARIANT, VELVET_VARIANT, wanted], fields


def test_category_rules_g35_a_code_alone_joins_no_two_names():
    """Two names under one code are not settled: both are held with both products, and
    no listing gets a key of another name."""
    night, rich = "skincare|sevru|calm-night|cream", "skincare|sevru|calm-rich|cream"
    host = "s1.example.test"
    for hosts in ((None, None), (host, host)):
        listings = [
            _calm("a", "Rich Cream 50ml", CODE_A, host=hosts[0]),
            _calm("b", "Night Cream 50ml", CODE_A, host=hosts[1]),
        ]
        _, out = _run("skincare", listings)
        for ref in "ab":
            _assert_held(out[ref], "identity_ambiguous", (night, rich))
    # an alias, or a product that a person confirmed, does not join them by the code
    known = [_alias("same_item", rich, night, "house notice")]
    stored = [_stored(rich, confirmed=True)]
    found = _found("skincare", listings, stored, known)
    assert found == ["identity_ambiguous"] * 2
    # a held listing with a name of its own gets neither the name nor the size
    barrier = _listing("c", "skincare", "Sevru Barrier Cream", CODE_A)
    calm = [_calm(ref, "Cream 50ml", CODE_A) for ref in "ab"]
    found = _found("skincare", [*calm, barrier])
    assert found == ["identity_ambiguous"] * 2 + ["size_not_read"]
    # the same words in another order are one name
    turned = _listing("b", "skincare", "Sevru Rich Calm Cream 50ml", CODE_A)
    tail = "|50ml|unread|unread|none|retail"
    assert _found("skincare", [listings[0], turned]) == [rich + tail] * 2


def test_category_rules_g36_a_stored_row_for_each_host():
    """A code of a stored row counts as seen at each host of the row. Handed in host by
    host, a code at one shop gives no size, and two codes of one shop are no conflict.
    """
    a, b = ("gtin", CODE_A), ("gtin", CODE_B)
    asked = _velvet("c", "265", CODE_A)
    whole = _velvet("c", "265 30ml")

    def rows(*seen):
        hosts = ("s8.example.test", "s9.example.test")
        return [
            _stored(VELVET_KEY, VELVET_VARIANT, (host,), codes)
            for host, codes in zip(hosts, seen)
        ]

    assert _found("makeup", [asked], rows((a,), ())) == ["size_not_read"]
    assert _found("makeup", [asked], rows((a,), (a,))) == [VELVET_VARIANT]
    assert _found("makeup", [whole], rows((a, b), ())) == [VELVET_VARIANT]
    assert _found("makeup", [whole], rows((a,), (b,))) == ["key_conflict"]


def test_category_rules_g37_a_listing_with_the_codes_of_two_others():
    """One code never ends in two keys: a listing that is in doubt itself settles no
    other one."""
    host = "s1.example.test"
    rich = _calm("a", "Rich Cream 50ml", CODE_A, host=host)
    both = _calm("b", "Cream 50ml", CODE_A, CODE_B, host=host)
    night = _calm("c", "Night Cream 50ml", CODE_B, host=host)
    for listings in ([rich, both, night], [night, both, rich]):
        assert _found("skincare", listings) == ["identity_ambiguous"] * 3
    for where, third in (
        (host, "identity_ambiguous"),
        ("s3.example.test", "key_conflict"),
    ):
        same = _calm("c", "Cream 50ml", CODE_B, host=where)
        found = _found("skincare", [rich, both, same])
        assert found == ["identity_ambiguous"] * 2 + [third], where
    # its key still counts: a listing that says more than that key is held, and so is
    # one that says less: nobody knows whether it is that item
    product = "makeup|nadira|calm|mascara"
    key = product + "|%s|%s|none|retail"
    other = _calm("b", "Cream 50ml", CODE_A)
    for title, stored_as, wanted in (
        ("Nadira Calm Mascara 10ml", ("n:onyx", "unread"), "barcode_conflict"),
        ("Nadira Calm Mascara 10ml", ("n:onyx", "10ml"), "identity_ambiguous"),
    ):
        hosts = ("s1.example.test", "s2.example.test")
        codes = (("gtin", CODE_A), ("gtin", CODE_B))
        stored = [_stored(product, key % stored_as, hosts, codes)]
        listings = [_listing("a", "makeup", title, CODE_B), other]
        found = _found("makeup", listings, stored)
        assert found == [wanted, "barcode_conflict"], stored_as
    # nor does it count as a shop that has the size
    listings = [
        rich,
        _calm("b", "Cream 50ml", CODE_A, CODE_B),
        _calm("c", "Cream 50ml", CODE_B),
        _calm("d", "Cream", CODE_B),
    ]
    assert _found("skincare", listings)[3] == "size_not_read"


def test_category_rules_g38_what_a_host_is():
    """The text of the host in small letters without "www." before it. Two sites of one
    shop are two hosts."""
    listings = [
        _velvet("a", "265 30ml", CODE_A, host="s1.example.test"),
        _velvet("c", "265", CODE_A, host="s3.example.test"),
    ]
    for host, wanted in (
        ("www.s1.example.test", "size_not_read"),
        (" %s " % "s1.example.test".upper(), "size_not_read"),
        ("", "size_not_read"),
        (None, "size_not_read"),
        (7, "size_not_read"),
        ("sa.s1.example.test", VELVET_VARIANT),
    ):
        reading = listings[0].reading
        codes = (("gtin", CODE_A),)
        more = _name("Listing")("b", host, reading, codes)
        found = _found("makeup", [*listings, more])
        assert found == [VELVET_VARIANT, wanted, VELVET_VARIANT], host
        stored = [_stored(VELVET_KEY, VELVET_VARIANT, (host,), codes)]
        assert _found("makeup", listings, stored) == [VELVET_VARIANT, wanted], host
    # one shop's two codes are no conflict, however the shop is written
    for host in ("www.s1.example.test", "s1.example.test".title()):
        other = _velvet("b", "265 30ml", CODE_B, host=host)
        assert _found("makeup", [listings[0], other]) == [VELVET_VARIANT] * 2, host


def test_category_rules_g39_a_shop_s_own_number_says_nothing():
    """It joins no two listings and gives no size; nor does it make a conflict."""
    own = _with_check("2" + "0" * 10 + "1")
    listings = [_velvet("a", "265 30ml", own), _velvet("b", "265 30ml", own)]
    found = _found("makeup", [*listings, _velvet("c", "265", own)])
    assert found == [VELVET_VARIANT, VELVET_VARIANT, "size_not_read"]
    other = _velvet("b", "385 30ml", own)
    wanted = [VELVET_VARIANT, VELVET_VARIANT.replace("265", "385")]
    assert _found("makeup", [listings[0], other]) == wanted
    result, _ = _run("makeup", [listings[0], _velvet("b", "265 50ml", ("sku", own))])
    assert result.nominations == ()


#: more than ten times what the longest of the runs needs
RUN_SECONDS = 25.0


def test_category_rules_g40_a_run_has_a_bound(monkeypatch):
    """One listing more is refused. At the bound: a name of its own for each, each with
    one code that all have and one of its own; one code under two kinds; and names with
    an area, keyed and held, of which each is worked out once."""
    most, listing = _name("MOST_LISTINGS"), _name("Listing")
    assert most == 2000
    calm = _read("skincare", {"title": CALM["title"]})
    empty = [listing(str(n), "s1.example.test", calm) for n in range(most + 1)]
    refused = False
    try:
        _name("group_pass")(_rules("skincare"), iter(empty))
    except ValueError:
        refused = True
    assert refused, "a run over the bound was taken"
    result = _name("group_pass")(_rules("skincare"), empty[:-1])
    assert dict(result.counts)["keyed"] == most
    own = [("gtin", _with_check("14%010d" % n)) for n in range(most)]
    names = [dataclasses.replace(calm, tokens=("calm", "n%d" % n)) for n in range(most)]
    shared, spent = ("gtin", CODE_A), {}
    runs = {
        "one_name": [(calm, (shared, code)) for code in own],
        "many_names": [(name, (shared, code)) for name, code in zip(names, own)],
        "no_code": [(name, ()) for name in names],
        "two_kinds": [(calm, (("gtin", "sku")[n % 2], CODE_A)) for n in range(most)],
    }
    runs["two_kinds"] = [(one, (code,)) for one, code in runs["two_kinds"]]
    for name, rows in runs.items():
        listings = [
            listing("%04d" % n, "s%d.example.test" % n, reading, codes)
            for n, (reading, codes) in enumerate(rows)
        ]
        started = time.perf_counter()
        result = _name("group_pass")(_rules("skincare"), listings)
        spent[name] = time.perf_counter() - started
        assert len(result.outcomes) == most, name
    assert len(result.nominations) == most * most // 4
    keys, worked_out = _inside("keys"), []
    spread = getattr(keys, "_spread", set)

    def counted(words):
        worked_out.append(1)
        return spread(words)

    for name, more in (("an_area", {}), ("held", {"holds": ("size_not_read",)})):
        listings = [
            listing(
                "%04d" % n,
                "s%d.example.test" % n,
                dataclasses.replace(
                    calm, tokens=("area:face", "calm", "n%d" % n), **more
                ),
            )
            for n in range(most)
        ]
        work = []
        for number in (50, 100):
            worked_out.clear()
            with monkeypatch.context() as patch:
                patch.setattr(keys, "_spread", counted, raising=False)
                _name("group_pass")(_rules("skincare"), listings[:number])
            work.append(len(worked_out))
        # twice the names are twice the work, not four times
        assert work[1] <= 3 * max(work[0], 50), (name, work)
        started = time.perf_counter()
        result = _name("group_pass")(_rules("skincare"), listings)
        spent[name] = time.perf_counter() - started
        assert len(result.outcomes) == most, name
    assert max(spent.values()) < RUN_SECONDS, spent


def test_category_rules_g41_an_alias_of_another_version_settles_nothing():
    listing = _calm("a", "Cream 50ml")
    stored = [_stored(BARRIER_KEY)]
    for version, wanted in (("sc2", CALM_VARIANT), ("sc1", None), ("", None)):
        known = [
            _alias("successor", CALM_KEY, BARRIER_KEY, "house notice", version=version)
        ]
        found = _found("skincare", [listing], stored, known)
        assert found == [wanted or "identity_ambiguous"], version


def _of_no_kind(ref, title, *codes, host=None):
    """A listing by rules that mark no house as a house of beauty."""
    where = "s%d.example.test" % (ord(ref) - 96) if host is None else host
    pairs = tuple(("gtin", code) for code in codes)
    reading = _unmarked("skincare", {"title": title})
    return _name("Listing")(ref, where, reading, pairs)


def test_category_rules_g80_a_listing_of_one_form_word_still_names_its_product():
    """One code on two names settles nothing, also when one of the two is held for its
    one form word. It stands on the shelf of its house too: a short name beside it may
    be it."""
    oils = [
        _of_no_kind("a", "Sevru Amber Oil 12ml", CODE_A),
        _of_no_kind("b", "Sevru Rose Face Oil 12ml", CODE_A),
    ]
    for listings in (oils, oils[::-1]):
        _, out = _run("skincare", listings)
        _assert_held(out["b"], "identity_ambiguous")
        _assert_held(out["a"], "one_form_word")
    short = _calm("c", "Cream 50ml")
    longer = _of_no_kind("d", "Sevru Calm Rich Cream 50ml")
    _, out = _run("skincare", [short, longer])
    _assert_held(out["c"], "identity_ambiguous")
    _assert_held(out["d"], "one_form_word")


def test_category_rules_g81_a_code_makes_no_skincare_of_one_form_word():
    """The code stands at two other shops on the cream of a house of beauty. The bare
    listing takes no key from them, with its size and without it."""
    codes = (("gtin", CODE_A),)
    hosts = ("s8.example.test", "s9.example.test")
    stored = [_stored(CALM_KEY, CALM_VARIANT, (host,), codes) for host in hosts]
    for title, reason in (
        (CALM["title"], "one_form_word"),
        ("Sevru Calm Cream", "size_not_read"),
    ):
        _, out = _run("skincare", [_of_no_kind("a", title, CODE_A)], stored)
        _assert_held(out["a"], reason)
    # a listing with a second sign takes the size, as ever
    _, out = _run("skincare", [_calm("a", "Cream", CODE_A)], stored)
    _assert_keyed(out["a"], CALM_VARIANT)


def test_category_rules_g83_a_held_listing_of_one_form_word_still_speaks():
    """What it says of its code, its size and its strength counts for the others as if
    it was keyed: no listing gets a key because another one is held for its one form
    word. It gets none itself, whatever stands beside it."""
    second = _of_no_kind("b", CALM["title"], CODE_A, CODE_B)
    _, out = _run("skincare", [_calm("a", "Cream 50ml", CODE_A), second])
    _assert_held(out["a"], "key_conflict")
    _assert_held(out["b"], "one_form_word")
    strong = _of_no_kind("b", "Sevru Calm Urea 5% Cream 50ml")
    _, out = _run("skincare", [_calm("a", "Urea Cream 50ml"), strong])
    _assert_held(out["a"], "strength_partial")
    _assert_held(out["b"], "one_form_word")
    size = _of_no_kind("b", "Sevru Calm Cream 30ml", CODE_A)
    _, out = _run("skincare", [_calm("a", "Cream 50ml", CODE_A), size])
    _assert_held(out["a"], "barcode_conflict")
    _assert_held(out["b"], "barcode_conflict")
    # two bare ones under one code, and one of them twice
    bare = [_of_no_kind(ref, CALM["title"], CODE_A) for ref in "abc"]
    _, out = _run("skincare", bare)
    for ref in "abc":
        _assert_held(out[ref], "one_form_word")


def test_category_rules_g82_a_discount_is_no_strength_that_was_not_read():
    """In a run a listing with a discount is what it is without the words of the
    discount. A percent that is no discount still says that a strength was printed."""
    title = "Sevru Urea %sCream%s"
    sure = [_listing(x, "skincare", title % ("5% ", " 50ml"), CODE_A) for x in "ab"]
    key = "skincare|sevru|urea|cream|50ml|urea_5pct|unread|none|retail"
    for size in (" 50ml", ""):
        for sale in (" - 20% Off", " (20% Off)", " -20% Off"):
            found = []
            for text in (title % ("", size) + sale, title % ("", size)):
                listing = _listing("c", "skincare", text, CODE_A)
                result, out = _run("skincare", [*sure, listing])
                found.append((out["c"].state, out["c"].variant_key, out["c"].reason))
            assert found[0] == found[1] == ("keyed", key, ""), (size, sale, found)
            said = dict(result.counts)
            assert said.get("discount_percent") == 0, said
    listing = _listing("c", "skincare", title % ("", " 50ml - 20% Off"), CODE_A)
    result, _ = _run("skincare", [*sure, listing])
    said = dict(result.counts)
    assert (said["stray_percent"], said["discount_percent"]) == (1, 1), said
    # "7%" stands far from the active and is a word of the name
    name = "Sevru Urea %sRich Calm Dune Silk 7%% Cream 50ml%s"
    sure = [_listing(x, "skincare", name % ("5% ", ""), CODE_A) for x in "ab"]
    listing = _listing("c", "skincare", name % ("", " - 20% Off"), CODE_A)
    _, out = _run("skincare", [*sure, listing])
    _assert_held(out["c"], "barcode_conflict")


# ---------------------------------------------------------------------------
# a pair (RED)
# ---------------------------------------------------------------------------


def _side(category, given):
    """A side from a stored key when ``key`` is given, else from a title just read."""
    given = dict(given)
    if "key" in given:
        given.setdefault("key_version", KEY_VERSION[category])
        _taking("side_from_key", "key_version")
        return _name("side_from_key")(_rules(category), **given)
    own = ("formula", "market", "several_formulas", "siblings", "candidates")
    own += ("maker_ref",)
    kept = {name: given.pop(name) for name in own if name in given}
    return _name("side_of")(_read(category, given), **kept)


def _answers(category, a, b, aliases=()):
    """The five answers, each as its value and its reason."""
    rules = _rules(category)
    linked = tuple(_alias(*alias) for alias in aliases)
    out = []
    for name in FUNCTIONS:
        args = (a, b) if name == "relation" else (rules, a, b)
        answer = _name(name)(*args, linked)
        out.append("%s %s" % (answer.value, answer.reason))
    return tuple(out)


def _pair(name):
    category, a, b, aliases = (PAIRS.get(name) or WALKS.get(name))[:4]
    return category, _side(category, a), _side(category, b), aliases


def _check_pairs(*names):
    for name in names:
        got = _answers(*_pair(name))
        assert got == PAIRS[name][4], (name, got)


def test_category_rules_p01_one_name_inside_the_other():
    _check_pairs("p01_subset", "p01_turned", "p01_no_word")


def test_category_rules_p02_only_edition_words_differ():
    _check_pairs("p02_new", "p02_new_formula")


def test_category_rules_p03_an_edition_word_and_another_word_differ():
    """An edition word alone is no name word: the two names are not settled. Two areas
    are."""
    _check_pairs("p03_t8", "p03_two_areas", "p03_one_claim")


def test_category_rules_p04_a_bare_form_and_its_texture():
    _check_pairs("p04_texture")


def test_category_rules_p05_two_cleansers():
    _check_pairs("p05_cleansers")


def test_category_rules_p06_an_spf_read_on_one_side_only():
    _check_pairs("p06_spf_unread")


def test_category_rules_p07_an_spf_read_on_neither_side():
    _check_pairs("p07_both_unread", "p07_sibling_has_one", "p07_sibling_has_none")


def test_category_rules_p08_the_two_kinds_of_alias():
    _check_pairs("p08_same_item", "p08_successor", "p08_no_evidence")


def test_category_rules_p09_a_new_name_for_one_formula():
    _check_pairs("p09_renamed")


def test_category_rules_p10_known_formulas():
    _check_pairs("p10_one_formula", "p10_two_formulas")


def test_category_rules_p11_one_axis_apart_and_two():
    _check_pairs("p11_shade", "p11_size", "p11_spf", "p11_strength", "p11_pack")
    _check_pairs("p11_two_apart")


def test_category_rules_p12_a_mini_against_the_full_size():
    _check_pairs("p12_mini", "p12_two_minis")


def test_category_rules_p13_a_product_with_several_formulas():
    _check_pairs("p13_several_formulas", "p13_asked_side", "p13_offered_known")


def test_category_rules_p14_the_order_of_the_sides_changes_nothing():
    """Product, formula and variant; the offer answer knows which side is asked."""
    for name in (*WALKS, *PAIRS):
        category, a, b, aliases = _pair(name)
        one = _answers(category, a, b, aliases)[:3]
        other = _answers(category, b, a, aliases)[:3]
        assert one == other, name


def test_category_rules_p15_every_answer_is_a_word_of_the_table():
    """No other value and no other reason, each one given at least once, and the five
    answers in one call equal the five calls."""
    allowed = {
        name: {"%s %s" % (v, r) for v, reasons in table.items() for r in reasons}
        for name, table in ANSWER_WORDS.items()
    }
    given = {name: set() for name in FUNCTIONS}
    for pair in (*PAIRS, *WALKS):
        category, a, b, aliases = _pair(pair)
        linked = tuple(_alias(*alias) for alias in aliases)
        for one, other in ((a, b), (b, a)):
            answers = _answers(category, one, other, aliases)
            for name, answer in zip(FUNCTIONS, answers):
                assert answer in allowed[name], (pair, name, answer)
                given[name].add(answer)
            whole = _name("pair_answers")(_rules(category), one, other, linked)
            parts = [getattr(whole, name) for name in FUNCTIONS]
            assert tuple("%s %s" % (x.value, x.reason) for x in parts) == answers, pair
    for name in FUNCTIONS:
        assert given[name] == allowed[name], (name, allowed[name] - given[name])


def test_category_rules_p16_a_shade_number_and_its_name():
    _check_pairs("p16_no_alias", "p16_shade_alias", "p16_no_evidence")


def test_category_rules_p17_a_side_from_a_stored_key():
    """A stored key with its printed marks answers as the listing it came from."""
    side_of, from_key = _name("side_of"), _taking("side_from_key", "key_version")
    keyed = _keyed_titles()
    marked = 0
    for category in CATEGORIES:
        rules = _rules(category)
        sides = []
        for row, reading in keyed:
            if row["category"] == category:
                key = _name("variant_key")(reading)
                stored = from_key(
                    rules, key, marks=reading.facts, key_version=reading.key_version
                )
                assert stored.state == "variant", row["id"]
                sides.append((row["id"], side_of(reading), stored))
        for one, other in itertools.combinations_with_replacement(sides, 2):
            read = _answers(category, one[1], other[1])
            assert _answers(category, one[2], other[2]) == read, (one[0], other[0])
            marked += read[1] == "different printed_marks_differ"
    assert marked, "no pair of titles prints two different marks"
    rules = _rules("skincare")
    calm = _side("skincare", CALM)
    product = from_key(rules, CALM_KEY, key_version="sc2")
    assert product.state == "product"
    assert _answers("skincare", product, calm) == NO_VARIANT
    several = from_key(rules, "", candidates=(CALM_KEY, BARRIER_KEY))
    assert several.state == "candidates"
    assert _answers("skincare", several, calm) == SEVERAL_FIT
    for text in ("", "calm cream"):
        nothing = from_key(rules, text)
        assert nothing.state == "none", text
        assert _answers("skincare", nothing, calm) == NONE_FITS


def test_category_rules_p18_one_key_and_two_uva_marks():
    _check_pairs("p18_uva_marks", "p18_a_phrase_on_both", "p18_one_grade")
    _check_pairs("p18_a_grade_and_a_phrase", "p18_two_grades_and_one")
    # one formula id on both sides does not outweigh the two marks
    title = "Sevru Calm Sunscreen SPF50 PA%s 50ml"
    one, other = (
        _side("skincare", {"title": title % plus, "formula": "formula-1"})
        for plus in ("+++", "++++")
    )
    answers = _answers("skincare", one, other)
    assert answers[1] == "unverified formula_unknown"
    assert answers[4] == "rejected_wrong_variant axis_differs"
    # nor do two marks that were printed beside one key
    title = {"title": title % "+++", "formula": "formula-1"}
    more = {"key": _shown(_read("skincare", {"title": title["title"]}))}
    more.update(marks=(("uva_mark", "pa++++"),), formula="formula-1")
    answers = _answers("skincare", one, _side("skincare", more))
    assert answers[1] == "unverified formula_unknown"
    assert answers[4] == "unverified printed_marks_differ"
    answers = _answers("skincare", one, one)
    assert answers[1] == "same one_known_formula"
    assert answers[4] == "proven all_axes_equal"
    # two SPF marks on one side and one of them on the other are not the same mark
    key = "skincare|sevru|calm|sunscreen|50ml|unread|spf50|none|retail"
    plain, more = ("spf_printed", "spf50"), ("spf_printed", "spf50+")
    sides = [
        _side("skincare", {"key": key, "marks": marks})
        for marks in ((plain,), (plain, more))
    ]
    for one, other in (sides, sides[::-1]):
        answers = _answers("skincare", one, other)
        assert answers[1] == "different printed_marks_differ"
        assert answers[4] == "unverified printed_marks_differ"


def test_category_rules_p19_aliases_and_candidates_handed_in_as_iterators():
    rules = _rules("skincare")
    for name in ("p08_same_item", "p08_successor", "p09_renamed"):
        _, a, b, aliases = _pair(name)
        linked = tuple(_alias(*alias) for alias in aliases)
        whole = _name("pair_answers")(rules, a, b, iter(linked))
        got = [getattr(whole, function) for function in FUNCTIONS]
        shown = tuple("%s %s" % (x.value, x.reason) for x in got)
        assert shown == PAIRS[name][4], (name, shown)
        for function, wanted in zip(FUNCTIONS, got):
            args = (a, b) if function == "relation" else (rules, a, b)
            assert _name(function)(*args, iter(linked)) == wanted, (name, function)
    reading = _read("skincare", CALM)
    for side in (
        _name("side_of")(reading, candidates=iter((CALM_KEY,))),
        _name("side_from_key")(rules, "", candidates=iter((CALM_KEY,))),
    ):
        assert (side.state, side.candidates) == ("candidates", (CALM_KEY,))


def test_category_rules_p20_a_text_shaped_like_a_key_is_none():
    split, from_key = _name("split_variant_key"), _name("side_from_key")
    rules = _rules("makeup")
    for tail in (
        "x|x|x|x",
        "265|30ml|unread|retail",
        "c:265|30|unread|retail",
        "c:265|30ml|50|retail",
        "c:265|30ml|unread|sold",
    ):
        text = VELVET_KEY + "|" + tail
        assert split(text) is None, tail
        assert from_key(rules, text).state == "none", tail
    assert split(CALM_KEY + "|50ml|5pct|unread|none|retail") is None
    assert from_key(rules, "", candidates=("x",)).state == "none"
    for key in (None, 7):
        assert from_key(rules, key, candidates=(VELVET_KEY,)).state == "candidates"


def test_category_rules_p21_a_hold_of_a_run_stands_on_the_side():
    """The reading of a listing does not know what the run held it for."""
    rules, side_of = _rules("makeup"), _taking("side_of", "hold")
    reading = _read("makeup", VELVET_265)
    _, out = _run(
        "makeup", [_velvet("a", "265 30ml", CODE_A), _velvet("b", "265 30ml", CODE_B)]
    )
    assert out["a"].reason == "key_conflict"
    free = side_of(reading, formula="formula-1")
    for word in (out["a"].reason, *GROUP_HOLDS):
        held = side_of(reading, formula="formula-1", hold=word)
        assert (held.state, held.reason) == ("held", word)
        for one, other in ((held, free), (free, held), (held, held)):
            assert _answers("makeup", one, other) == ONE_HELD, word
        fitting = side_of(reading, hold=word, candidates=(VELVET_KEY,))
        assert (fitting.state, fitting.reason) == ("held", word)
        assert fitting.candidates == (VELVET_KEY,)
    assert side_of(reading, hold="").state == "variant"
    assert _name("exact_offer")(rules, free, free).value == "proven"
    # a side of several products is no known formula either
    several = side_of(reading, formula="formula-1", candidates=(VELVET_KEY,))
    assert _answers("makeup", several, free) == SEVERAL_FIT


RENAMED = ("renamed_same_formula", CLOVER_KEY, NIACINAMIDE_KEY, "house notice")
ORIGINAL = {"title": "Sevru Calm Original Cream 50ml"}
RENEWED = {"title": "Sevru Calm New Cream 50ml"}


def test_category_rules_p22_a_renamed_product_is_not_another_formula():
    """The alias says that two names are one formula. Neither the edition words of the
    names nor two ids of the formula nor a printed mark say "different" against it."""
    linked = (
        "renamed_same_formula",
        "skincare|sevru|calm-original|cream",
        "skincare|sevru|calm-new|cream",
        "house notice",
    )
    words = "unverified tie_on_file"
    told = "documented_alias renamed_same_formula"
    open_formula = "unverified formula_unknown"

    def answers(a, b, *aliases):
        return _answers("skincare", _side("skincare", a), _side("skincare", b), aliases)

    wanted = (words, open_formula, words, told, words)
    assert answers(ORIGINAL, RENEWED, linked) == wanted
    assert answers(ORIGINAL, RENEWED)[1] == "different printed_marks_differ"
    one, two = {"formula": "formula-1"}, {"formula": "formula-2"}
    found = answers({**CLOVER, **one}, {**NIACINAMIDE, **two}, RENAMED)
    assert found[1] == open_formula
    assert found[4] == "unverified tie_on_file", found
    found = answers({**CLOVER, **one}, {**NIACINAMIDE, **one}, RENAMED)
    assert found[1] == open_formula
    other = {"title": NIACINAMIDE["title"].replace("SPF50", "SPF30")}
    assert answers(CLOVER, other, RENAMED)[1] == open_formula
    # an alias from a product to itself says nothing of its two editions
    marks = [(("edition_word", word),) for word in ("original", "new")]
    sides = [{"key": CALM_VARIANT, "marks": mark} for mark in marks]
    itself = ("renamed_same_formula", CALM_KEY, CALM_KEY, "house notice")
    for linked in ((), (itself,)):
        found = answers(*sides, *linked)
        assert found[1] == "different printed_marks_differ"
        assert found[4] == "unverified printed_marks_differ"


OUTDATED = (
    "unverified key_outdated",
    "unverified formula_unknown",
    "unverified key_outdated",
    "unverified no_alias",
    "unverified key_outdated",
)


def test_category_rules_p23_keys_of_two_versions_are_not_compared():
    """A key of other rules, one that no version stands beside, and one that no reading
    of today gives: each must be made again."""
    calm = _side("skincare", CALM)
    for version in ("sc0", "", "mk1", None):
        old = _side("skincare", {"key": CALM_VARIANT, "key_version": version})
        for one, other in ((old, calm), (calm, old), (old, old)):
            assert _answers("skincare", one, other) == OUTDATED, version
        product = _side("skincare", {"key": BARRIER_KEY, "key_version": version})
        assert _answers("skincare", product, calm) == OUTDATED, version
    shadeless = VELVET_KEY + "|unread|30ml|unread|retail"
    one = _side("makeup", {"key": shadeless})
    assert _answers("makeup", one, one) == OUTDATED
    # the alias has a version too
    a, b = _side("skincare", CLOVER), _side("skincare", NIACINAMIDE)
    rules = _rules("skincare")
    for version, wanted in (("sc2", "same"), ("sc1", "unverified"), ("", "unverified")):
        ends = (CLOVER_KEY, NIACINAMIDE_KEY, "house notice")
        known = [_alias("same_item", *ends, version=version)]
        assert _name("same_product")(rules, a, b, known).value == wanted, version
        found = _name("relation")(a, b, known).value
        assert (found == "documented_alias") is (wanted == "same"), version


def _both_ways(category, a, b, aliases=()):
    """The five answers, which are the same from either side."""
    one = _answers(category, a, b, aliases)
    turned = _answers(category, b, a, aliases)
    assert turned == one, (one, turned)
    return one


def _titles(category, *titles):
    return [_side(category, {"title": title}) for title in titles]


def test_category_rules_p24_a_name_word_on_each_side_is_two_products():
    """Each name has a word that the other one lacks. A word more on one side alone is
    not settled."""
    _check_pairs("p24_day_and_night", "p24_two_actives", "p24_each_word_and_more")
    for name in ("p24_day_and_night", "p24_two_actives"):
        category, a, b, aliases = _pair(name)
        found = _both_ways(category, a, b, aliases)
        assert found == OTHER_NAMES, (name, found)


#: words that are no name of a product, one for each kind: they never tell two products
#: apart. The other side has the name word "orvel"
NEVER_NAMES = {
    "a_claim": ("skincare", "Oil Free"),
    "unscented": ("skincare", "Unscented"),
    "a_finish": ("skincare", "Matte"),
    "a_claim_of_two_words": ("skincare", "Dry Touch"),
    "a_phrase_that_is_no_form": ("skincare", "Oil Control"),
    "hours": ("skincare", "24H"),
    "a_percent": ("skincare", "5%"),
    "a_measure": ("skincare", "0.5mm"),
    "uv": ("skincare", "UV"),
    "the_word_spf": ("skincare", "SPF"),
    "a_word_of_size": ("skincare", "Deluxe"),
    "a_kept_word_of_a_form": ("skincare", "Clay"),
    "a_kept_word_of_makeup": ("makeup", "Liquid"),
    "a_texture_of_a_sunscreen": ("skincare", "Milk"),
    "a_tint": ("skincare", "Tinted"),
    "a_word_with_two_spellings": ("skincare", "Moisturizing"),
    "a_small_word": ("skincare", "With"),
    "a_binding_word": ("skincare", "From"),
    "a_place": ("skincare", "Dubai"),
    "a_place_of_two_words": ("skincare", "Saudi Arabia"),
    "a_word_of_sale": ("skincare", "Imported"),
    "a_word_of_discount": ("skincare", "Off"),
    "a_word_of_money": ("skincare", "Fils"),
    "a_word_of_a_wish": ("skincare", "Want"),
    "delivery": ("skincare", "Delivery"),
    "a_unit": ("skincare", "Ounce"),
    "a_version": ("skincare", "V2"),
    "a_number": ("skincare", "270"),
    "a_letter": ("skincare", "C"),
    "a_house_with_a_plus": ("skincare", "Sevru+"),
    "an_edition_without_numbers": ("skincare", "New"),
}


@pytest.mark.parametrize("kind", tuple(NEVER_NAMES))
def test_category_rules_p25_a_word_that_never_counts_as_a_name(kind):
    category, word = NEVER_NAMES[kind]
    title = {
        "skincare": "Sevru Calm %s Cream 50ml",
        "makeup": "Nadira Halo %s Foundation 265 30ml",
    }[category]
    sides = _titles(category, title % word, title % "Orvel")
    found = _both_ways(category, *sides)
    assert found == OTHER_WORDS, found


def test_category_rules_p34_a_phrase_counts_whole_and_so_does_a_plus():
    """The "day" of "all day" is a claim, that of "calm day" is a name. The sign of
    "calm+" is no name word, and an area on one side leaves the longer name longer."""
    title = "Sevru Calm%s Cream 50ml"
    for word, wanted in (
        (" All Day", OTHER_WORDS),
        (" Day", OTHER_NAMES),
        (" Long Lasting", OTHER_WORDS),
        (" Lasting", OTHER_NAMES),
        ("+", OTHER_WORDS),
        (" Face", OPEN_SUBSET),
    ):
        sides = _titles("skincare", title % word, title % " Orvel")
        found = _both_ways("skincare", *sides)
        assert found == wanted, (word, found)


#: a name word on each side, and yet the two may be one product
DOUBTS = {
    "a_claim_on_no_list": (
        "Sevru Calm Talc Free Cream 50ml",
        "Sevru Calm Orvel Cream 50ml",
    ),
    "a_claim_behind_no": (
        "Sevru Calm No Talc Cream 50ml",
        "Sevru Calm Orvel Cream 50ml",
    ),
    "one_name_in_two_words": (
        "Sevru Calm Lum Boost Serum 30ml",
        "Sevru Calm Lumboost Serum 30ml",
    ),
    "a_colour_in_the_name": (
        "Nadira Velvet Mascara Black 8ml",
        "Nadira Velvet Mascara Brown 8ml",
    ),
    "a_colour_beside_a_shade": (
        "Nadira Velvet Black Mascara 8ml - Rosal",
        "Nadira Velvet Brown Mascara 8ml - Rosal",
    ),
    "a_colour_of_a_foundation": (
        "Nadira Halo Rose Foundation 265 30ml",
        "Nadira Halo Orvel Foundation 265 30ml",
    ),
    "a_colour_of_a_lipstick": (
        "Nadira Halo Red Lipstick - Rosal",
        "Nadira Halo Orvel Lipstick - Rosal",
    ),
    "no_shade_printed": (
        "Nadira Velvet Mascara 8ml",
        "Nadira Loft Mascara 8ml",
    ),
    "a_shade_on_one_side": (
        "Nadira Velvet Mascara 8ml - Rosal",
        "Nadira Loft Mascara 8ml",
    ),
}


@pytest.mark.parametrize("name", tuple(DOUBTS))
def test_category_rules_p26_a_word_on_each_side_and_a_doubt(name):
    category = "makeup" if "Nadira" in DOUBTS[name][0] else "skincare"
    sides = _titles(category, *DOUBTS[name])
    found = _both_ways(category, *sides)
    assert found == OTHER_WORDS, found


def test_category_rules_p37_how_far_the_doubt_about_a_shade_reaches():
    """With a shade read on both sides two mascaras are told apart by their names. Two
    products with no axes are told apart too, but where a form may have a shade. Nor do
    a loose binding word, a word of a pack, a UVA phrase or a denial in a stored name
    tell two products apart."""
    sides = _titles(
        "makeup",
        "Nadira Velvet Mascara 8ml - Rosal",
        "Nadira Loft Mascara 8ml - Rosal",
    )
    found = _both_ways("makeup", *sides)
    assert found == OTHER_NAMES, found
    sides = _titles(
        "makeup",
        "Nadira Halo Loft Foundation 265 30ml",
        "Nadira Halo Orvel Foundation 265 30ml",
    )
    found = _both_ways("makeup", *sides)
    assert found == OTHER_NAMES, found
    for category, keys, wanted in (
        (
            "skincare",
            ("skincare|sevru|calm-rich|cream", "skincare|sevru|calm-night|cream"),
            "different words_differ",
        ),
        (
            "makeup",
            ("makeup|nadira|velvet|mascara", "makeup|nadira|loft|mascara"),
            "unverified names_not_settled",
        ),
        *(
            (
                "skincare",
                ("skincare|sevru|%s|cream" % name, "skincare|sevru|calm-orvel|cream"),
                "unverified names_not_settled",
            )
            for name in (
                "calm-from-talc",
                "calm-mini",
                "broad-calm-spectrum",
                "calm-un",
            )
        ),
    ):
        sides = [_side(category, {"key": key}) for key in keys]
        found = _both_ways(category, *sides)
        assert found[0] == wanted, (keys, found)


def test_category_rules_p38_a_code_that_calls_two_names_one():
    """The run holds both listings, and the pair says so, whatever the names say."""
    listings = [
        _calm("a", "Rich Cream 50ml", CODE_A),
        _calm("b", "Orvel Cream 50ml", CODE_A),
    ]
    _, out = _run("skincare", listings)
    sides = []
    for listing in listings:
        _assert_held(out[listing.ref], "identity_ambiguous")
        hold = out[listing.ref].reason
        sides.append(_name("side_of")(listing.reading, hold=hold))
    assert _both_ways("skincare", *sides) == ONE_HELD


T8 = (T8_ORIGINAL["title"], T8_THISTLES["title"])
EDITIONS = ("Sevru Calm Original Serum 30ml", "Sevru Calm New Formula Serum 30ml")
#: two titles, the maker's own number of each, and the five answers
MAKER_NUMBERS = {
    "two_numbers": (T8, ("item-141", "item-142"), "OTHER_NAMES"),
    "no_number": (T8, ("", ""), "OTHER_WORDS"),
    "one_number": (T8, ("item-141", ""), "OTHER_WORDS"),
    "one_number_twice": (T8, ("item-141", "item-141"), "OTHER_WORDS"),
    "one_number_in_two_cases": (T8, ("item-141", "ITEM-141"), "OTHER_WORDS"),
    "editions_alone": (EDITIONS, ("item-1", "item-2"), "OPEN_EDITION"),
    "a_number_is_no_name": (
        (CALM_SERUM["title"], CALM_NIGHT_SERUM["title"]),
        ("item-1", "item-2"),
        "OPEN_SUBSET",
    ),
    "one_name_and_two_numbers": (
        (CALM_SERUM["title"], CALM_SERUM["title"]),
        ("item-1", "item-2"),
        "ONE_VARIANT",
    ),
}


@pytest.mark.parametrize("name", tuple(MAKER_NUMBERS))
def test_category_rules_p27_the_maker_s_own_numbers_and_an_edition(name):
    """An edition word counts as a name word only beside two numbers of the maker that
    differ. The numbers alone say neither "one" nor "two"."""
    titles, numbers, wanted = MAKER_NUMBERS[name]
    _taking("side_of", "maker_ref")
    sides = [
        _side("skincare", {"title": title, "maker_ref": number})
        for title, number in zip(titles, numbers)
    ]
    found = _both_ways("skincare", *sides)
    assert found == globals()[wanted], found
    # a side from a stored key takes the number too
    _taking("side_from_key", "maker_ref")
    stored = []
    for title, number in zip(titles, numbers):
        reading = _read("skincare", {"title": title})
        fields = {"key": _shown(reading), "marks": reading.facts, "maker_ref": number}
        stored.append(_side("skincare", fields))
    found = _both_ways("skincare", *stored)
    assert found == globals()[wanted], found


def test_category_rules_p28_a_tie_on_file_keeps_two_names_from_being_different():
    """Also one that was made under another version, of each of the three kinds, and one
    that an iterator hands in. It lifts neither two areas nor two houses."""
    rules = _rules("skincare")
    a, b = _side("skincare", CLOVER), _side("skincare", NIACINAMIDE)
    ends = (CLOVER_KEY, NIACINAMIDE_KEY, "house notice")
    for kind in ("successor", "renamed_same_formula"):
        for version in (None, "sc1", ""):
            known = [_alias(kind, *ends, version=version)]
            for one, other in ((a, b), (b, a)):
                got = _name("same_product")(rules, one, other, known)
                assert (got.value, got.reason) == ("unverified", "tie_on_file")
                assert _name("same_product")(rules, one, other, iter(known)) == got
                told = _name("relation")(one, other, known)
                wanted = "documented_alias" if version is None else "unverified"
                assert told.value == wanted, (kind, version)
    for version in ("sc1", ""):
        known = [_alias("same_item", *ends, version=version)]
        for one, other in ((a, b), (b, a)):
            got = _name("same_product")(rules, one, other, known)
            assert (got.value, got.reason) == ("unverified", "tie_on_file"), version
            assert _name("relation")(one, other, known).value == "unverified"
    for titles, keys, wanted in (
        (
            ("Sevru Calm Face Lotion 50ml", "Sevru Calm Hand Lotion 50ml"),
            ("sevru|area:face-calm|lotion", "sevru|area:hand-calm|lotion"),
            "different words_differ",
        ),
        (
            ("Tavri Calm Rich Lotion 50ml", "Sevru Calm Night Lotion 50ml"),
            ("tavri|calm-rich|lotion", "sevru|calm-night|lotion"),
            "different brand_differs",
        ),
        (
            ("Sevru Calm Rich Lotion 50ml", "Sevru Calm Night Serum 50ml"),
            ("sevru|calm-rich|lotion", "sevru|calm-night|serum"),
            "different form_differs",
        ),
    ):
        tie = ("successor", *("skincare|" + key for key in keys), "house notice")
        # with the shop's own word for the kind: a hand is no second sign
        kind = {"kind_text": "skincare"}
        sides = [_side("skincare", {"title": title, **kind}) for title in titles]
        found = _both_ways("skincare", *sides, (tie,))
        assert found[0] == wanted, titles


def test_category_rules_p39_a_tie_of_another_product_says_nothing_of_these():
    """A tie from one of the two to a third product, and one with no evidence."""
    sides = [_side("skincare", one) for one in (CLOVER, NIACINAMIDE)]
    for tie in (
        ("successor", CLOVER_KEY, CALM_KEY, "house notice"),
        ("successor", CALM_KEY, NIACINAMIDE_KEY, "house notice"),
        ("successor", CLOVER_KEY, NIACINAMIDE_KEY, ""),
    ):
        found = _both_ways("skincare", *sides, (tie,))
        assert found == OTHER_NAMES, (found, tie)


def test_category_rules_p29_the_words_for_names_that_are_not_settled():
    """Three words, each given by the pairs of this file, and all of them open. The word
    "words_differ" is said of two products alone."""
    open_words = _name("NAMES_OPEN")
    assert open_words == ("subset", "edition_words_only", "names_not_settled")
    given = set()
    for name in (*PAIRS, *WALKS):
        category, a, b, aliases = _pair(name)
        for one, other in ((a, b), (b, a)):
            answers = dict(zip(FUNCTIONS, _answers(category, one, other, aliases)))
            for function in ("same_product", "same_variant", "exact_offer"):
                value, reason = answers[function].split()
                assert (value, reason) != ("unverified", "words_differ"), name
                if reason in open_words:
                    assert value == "unverified", (name, function)
                    given.add(reason)
    assert given == {*open_words}


#: one formula id on both sides of two products that no tie links: two sides, and what
#: same_formula says
ONE_ID = {
    "two_houses": (
        CALM,
        {"title": "Tavri Calm Cream 50ml"},
        "different different_products",
    ),
    "two_names": (CLOVER, NIACINAMIDE, "different different_products"),
    "two_forms": (
        CALM,
        {"title": "Sevru Calm Lotion 50ml"},
        "different different_products",
    ),
    "a_longer_name": (CALM_SERUM, CALM_NIGHT_SERUM, "unverified formula_unknown"),
    "a_longer_name_and_two_spf_marks": (
        {"title": "Sevru Calm Sunscreen SPF50 50ml"},
        {"title": "Sevru Calm Night Sunscreen SPF50+ 50ml"},
        "different printed_marks_differ",
    ),
    "a_side_that_is_not_found": (CALM, {"key": ""}, "unverified formula_unknown"),
    "two_sides_not_found": ({"key": ""}, {"key": ""}, "unverified formula_unknown"),
}


@pytest.mark.parametrize("name", tuple(ONE_ID))
def test_category_rules_p30_one_formula_id_on_two_products(name):
    """An id that stands on two products no tie links is a fault of the input: the two
    are never called one formula."""
    one, other, wanted = ONE_ID[name]
    sides = [_side("skincare", {**x, "formula": "formula-1"}) for x in (one, other)]
    found = _both_ways("skincare", *sides)[1]
    assert found == wanted, found


def test_category_rules_p40_formula_ids_on_two_products_that_a_tie_links():
    """Two product keys are never one formula, by a tie of any kind, with one id on both
    or an id on each. An offer known to be of another formula is not proven for that."""
    ends = (CLOVER_KEY, NIACINAMIDE_KEY, "house notice")
    for kind in ("same_item", "renamed_same_formula", "successor"):
        for ids in (("formula-1", "formula-1"), ("formula-1", "formula-2")):
            sides = [
                _side("skincare", {**given, "formula": formula})
                for given, formula in zip((CLOVER, NIACINAMIDE), ids)
            ]
            found = _both_ways("skincare", *sides, ((kind, *ends),))
            assert found[1] == "unverified formula_unknown", (kind, ids, found)
            if ids[0] != ids[1]:
                assert found[4].startswith("unverified "), (kind, found)
    # nor where the tie does not keep the two from being two products
    keys = ["skincare|sevru|area:%s-calm|lotion" % area for area in ("face", "hand")]
    sides = [_side("skincare", {"key": key, "formula": "formula-1"}) for key in keys]
    for kind in ("renamed_same_formula", "successor"):
        found = _both_ways("skincare", *sides, ((kind, *keys, "house notice"),))
        assert not found[1].startswith("same "), (kind, found)


def test_category_rules_p31_marks_of_protection_on_one_name():
    """Equal names. SPF 50+ and SPF 50 are two variants and two formulas, and two marks
    of one scale are never one variant. A mark on one side alone, or marks of two
    scales, settle nothing: never proven, and a run holds neither listing."""
    title = "Sevru Calm Sunscreen SPF50%s 50ml"
    for one, other, wanted in (
        ("+", "", OTHER_GRADES),
        (" PA+++", " PA++++", OTHER_GRADES),
        (" PA+++", "", OPEN_AXIS),
        (" Broad Spectrum", "", OPEN_AXIS),
        (" PA+++", " Broad Spectrum", OPEN_AXIS),
        (" PA+++", " PA+++ Broad Spectrum", OPEN_AXIS),
        (" Broad Spectrum", " PA+++ Broad Spectrum", OPEN_AXIS),
    ):
        sides = _titles("skincare", title % one, title % other)
        assert _both_ways("skincare", *sides) == wanted, (one, other)
        # one formula id on both sides settles nothing against the marks
        sides = [
            _side("skincare", {"title": title % mark, "formula": "formula-1"})
            for mark in (one, other)
        ]
        found = _both_ways("skincare", *sides)[1]
        assert found.startswith("unverified "), (one, other, found)
    marks = ("", " PA+++", " Broad Spectrum")
    listings = [
        _listing(ref, "skincare", title % mark) for ref, mark in zip("abc", marks)
    ]
    assert all("|" in shown for shown in _found("skincare", listings))


#: the marks behind "SPF50" at two shops under one code
OPEN_MARKS = (
    ("", " PA+++"),
    ("", " Broad Spectrum"),
    (" PA+++", " Broad Spectrum"),
    (" PA+++", " PA+++ Broad Spectrum"),
    (" Broad Spectrum", " PA+++ Broad Spectrum"),
)


def test_category_rules_p42_marks_of_protection_under_one_code():
    """A mark on one side alone and marks of two scales are no conflict, and no code
    fills a mark in or takes one away: each listing has the key of its own reading. Two
    marks of one scale stay a conflict."""
    title = "Sevru Calm Sunscreen SPF50%s 50ml"

    def run(*tails):
        rows = [
            _listing(ref, "skincare", title % tail, CODE_A)
            for ref, tail in zip("abcd", tails)
        ]
        return _found("skincare", rows), [_shown(row.reading) for row in rows]

    for one, other in OPEN_MARKS:
        for tails in (
            (one, other),
            (other, one),
            (one, one, other),
            (one, other, other),
        ):
            found, own = run(*tails)
            assert found == own, (tails, found)
    found, own = run("", " PA+++", " Broad Spectrum")
    assert found == own, found
    for tails in (
        (" PA+++", " PA++++"),
        (" PA+++", " PA++++ Broad Spectrum"),
        ("", " PA+++", " PA++++"),
    ):
        assert run(*tails)[0] == ["barcode_conflict"] * len(tails), tails
    # a listing with no size of its own, and one with no SPF, get no mark by the code
    for mark, key in ((" PA+++", ":pa"), (" Broad Spectrum", ":broad")):
        sure = [_listing(ref, "skincare", title % mark, CODE_A) for ref in "ab"]
        for text in ("SPF50", "50ml"):
            asked = _listing("c", "skincare", "Sevru Calm Sunscreen " + text, CODE_A)
            assert asked.reading.hold, text
            found = _found("skincare", [*sure, asked])
            assert found[:2] == [_shown(row.reading) for row in sure], text
            assert key not in found[2], (mark, text, found)
        # with the same mark the code gives the size, as ever
        asked = _listing("c", "skincare", "Sevru Calm Sunscreen SPF50" + mark, CODE_A)
        found = _found("skincare", [*sure, asked])
        assert found == [_shown(sure[0].reading)] * 3, (mark, found)
    plain = [_listing(ref, "skincare", title % "", CODE_A) for ref in "ab"]
    asked = _listing("c", "skincare", "Sevru Calm Sunscreen SPF50 PA+++", CODE_A)
    found = _found("skincare", [*plain, asked])[2]
    assert found != _shown(plain[0].reading), "the code took the mark away"
    # an SPF with a mark is no value for a cream that prints none
    rows = [
        _calm("a", "Cream 50ml", CODE_A),
        _calm("b", "Cream SPF50 PA+++ 50ml", CODE_A),
    ]
    assert _found("skincare", rows) == [_shown(row.reading) for row in rows]
    # a mark excuses nothing else: a percent or a texture that the others do not print
    # is a conflict, with a mark beside it and without one
    for plain, more in (
        ("Urea Sunscreen", "Urea 5% Sunscreen"),
        ("Calm Sunscreen", "Calm Sunscreen Gel"),
    ):
        for mark in ("", " PA+++"):
            texts = (plain + " SPF50", plain + " SPF50", more + " SPF50" + mark)
            rows = [
                _listing(ref, "skincare", "Sevru %s 50ml" % text, CODE_A)
                for ref, text in zip("abc", texts)
            ]
            own = _shown(rows[0].reading)
            assert _found("skincare", rows) == [own, own, "barcode_conflict"], texts


def test_category_rules_p32_when_the_names_are_the_cause():
    """The word is given for two names that are not settled, whatever their sizes are.
    It is not given for two sizes of one product, for two names that a tie of any kind
    links, or for a side that is not found."""
    words = "names_not_settled"
    sides = _titles(
        "skincare", "Sevru Calm Orvel Cream 50ml", "Sevru Calm Matte Cream 100ml"
    )
    found = _both_ways("skincare", *sides)
    assert found == OTHER_WORDS, found
    assert found[4] == "unverified " + words
    small = NIACINAMIDE["title"].replace(" 50ml", " 30ml")
    tie = ("same_item", CLOVER_KEY, NIACINAMIDE_KEY, "house notice")
    for one, other, aliases, offer in (
        (CALM, {"title": "Sevru Calm Cream 100ml"}, (), WRONG_SIZE[4]),
        (CLOVER, {"title": small}, (tie,), WRONG_SIZE[4]),
        (CALM, {"key": ""}, (), "unverified not_found"),
    ):
        sides = [_side("skincare", x) for x in (one, other)]
        found = _both_ways("skincare", *sides, aliases)
        assert found[4] == offer, (one, other, found)
        assert not any(words in answer for answer in found), (one, other)
    # under a tie the word is never given, though a finish tells no two products apart,
    # nor are the words for a name inside the other and for two editions
    reason = "tie_on_file"
    for kind in ("successor", "renamed_same_formula"):
        for names in (
            ("calm-matte", "calm-orvel"),
            ("calm", "calm-orvel"),
            ("calm-new", "calm-original"),
        ):
            ends = ["skincare|sevru|%s|cream" % name for name in names]
            sides = [_side("skincare", {"key": key}) for key in ends]
            found = _both_ways("skincare", *sides, ((kind, *ends, "house notice"),))
            assert found[0] == found[4] == "unverified " + reason, (kind, names, found)


CHAIN = ["skincare|sevru|calm-%s|cream" % x for x in ("rich", "night", "orvel", "dune")]
#: the kinds of a tie, the strongest first: a chain is of the kind of its weakest tie
TIES = ("same_item", "renamed_same_formula", "successor")


def _chain_told(one, other, *ties, function="relation", formulas=("", "")):
    """What the function says of the two products, the same from either side. A tie is a
    kind and its two ends; its evidence and the version of its keys may stand behind."""
    known = []
    for kind, start, end, *more in ties:
        evidence, version = (*more, None)[:2] if more else ("house notice", None)
        known.append(_alias(kind, start, end, evidence, version=version))
    sides = [
        _side("skincare", {"key": key, "formula": formula})
        for key, formula in zip((one, other), formulas)
    ]
    rules = () if function == "relation" else (_rules("skincare"),)
    told = [
        _name(function)(*rules, a, b, known)
        for a, b in (tuple(sides), tuple(sides[::-1]))
    ]
    assert told[0] == told[1], told
    return "%s %s" % (told[0].value, told[0].reason)


def test_category_rules_p33_the_kind_of_a_tie_over_a_chain():
    """From either end, each tie read in either direction: two products with one
    successor are a chain too. The chain has the kind of its weakest tie. One with a tie
    that is not read is none, and ties that lead round in a circle end."""
    rich, night, orvel, dune = CHAIN
    for first, second in itertools.product(TIES, repeat=2):
        weakest = max(first, second, key=TIES.index)
        assert _chain_told(rich, night, (first, rich, night)) == (
            "documented_alias " + first
        )
        for one in ((rich, night), (night, rich)):
            for two in ((night, orvel), (orvel, night)):
                found = _chain_told(rich, orvel, (first, *one), (second, *two))
                assert found == "documented_alias " + weakest, (first, one, second, two)
        for broken in ((night, orvel, ""), (night, orvel, "house notice", "sc1")):
            found = _chain_told(rich, orvel, (first, rich, night), (second, *broken))
            assert found == "unverified no_alias", (first, second, broken)
    for place in range(3):
        kinds = ["same_item"] * 3
        for kind in TIES[1:]:
            kinds[place] = kind
            ties = zip(kinds, CHAIN, CHAIN[1:])
            assert _chain_told(rich, dune, *ties) == "documented_alias " + kind, place
    circle = [("successor", *ends) for ends in zip(CHAIN[:3], (night, orvel, rich))]
    assert _chain_told(rich, dune, *circle) == "unverified no_alias"


def test_category_rules_p41_a_chain_ties_two_products():
    """As one tie does: the two names are not two products, never one, and no formula id
    makes the two one formula. A tie of another version counts for that too."""
    rich, night, orvel, _ = CHAIN
    ids = ("formula-1", "formula-1"), ("formula-1", "formula-2")
    for first, second in itertools.product(TIES, repeat=2):
        for end in ((night, orvel), (orvel, night)):
            ties = ((first, rich, night), (second, *end))
            for name in ("same_product", "same_variant", "exact_offer"):
                found = _chain_told(rich, orvel, *ties, function=name)
                assert found == "unverified tie_on_file", (ties, name, found)
            for formulas in ids:
                found = _chain_told(
                    rich, orvel, *ties, function="same_formula", formulas=formulas
                )
                assert found == "unverified formula_unknown", (ties, formulas, found)
        old = (second, night, orvel, "house notice", "sc1")
        found = _chain_told(
            rich, orvel, (first, rich, night), old, function="same_product"
        )
        assert found == "unverified tie_on_file", (first, second, found)
        none = (second, night, orvel, "")
        found = _chain_told(
            rich, orvel, (first, rich, night), none, function="same_product"
        )
        assert found == "different words_differ", (first, second, found)


def _ids(*formulas):
    return [{"formula": formula} if formula else {} for formula in formulas]


def test_category_rules_p43_no_tie_of_today_leaves_two_products_one_formula_or_two():
    """Every tie of today's version, of each kind: the formula is not settled, whatever
    ids the two sides carry, also where they are two products by their areas, and where
    both carry an id and print two marks. A tie of another version, or of none, leaves
    the answers as they are without one."""
    areas = ["skincare|sevru|area:%s-calm|lotion" % area for area in ("face", "hand")]
    names = CHAIN[:2]
    less = {"title": NIACINAMIDE["title"].replace("SPF50", "SPF30")}
    open_formula, two = "unverified formula_unknown", "different different_products"
    ids_differ = "different known_formulas_differ"
    one_id, two_ids = ("formula-1", "formula-1"), ("formula-1", "formula-2")
    for kind in TIES:
        for keys, given, formulas, old in (
            (names, None, one_id, open_formula),
            (names, None, two_ids, ids_differ),
            (areas, None, ("", ""), two),
            (areas, None, one_id, two),
            (areas, None, two_ids, two),
            ((CLOVER_KEY, NIACINAMIDE_KEY), (CLOVER, less), one_id, None),
            ((CLOVER_KEY, NIACINAMIDE_KEY), (CLOVER, less), two_ids, ids_differ),
        ):
            given = given or [{"key": key} for key in keys]
            sides = [
                _side("skincare", {**x, **more})
                for x, more in zip(given, _ids(*formulas))
            ]
            for version in ("sc2", "sc1", ""):
                known = [_alias(kind, *keys, "house notice", version=version)]
                for one, other in (sides, sides[::-1]):
                    got = _name("same_formula")(_rules("skincare"), one, other, known)
                    got = "%s %s" % (got.value, got.reason)
                    wanted = open_formula if version == "sc2" else old
                    if wanted:
                        assert got == wanted, (kind, keys, formulas, version, got)
                    assert not got.startswith("same "), (kind, version)


def test_category_rules_p44_an_offer_of_another_known_formula_under_a_tie():
    """Two product keys that a tie calls one item, an id on each side and not the same:
    the offer says why it is not proven."""
    tie = ("same_item", CLOVER_KEY, NIACINAMIDE_KEY, "house notice")
    sides = [
        _side("skincare", {**x, "formula": "formula-%d" % n})
        for n, x in enumerate((CLOVER, NIACINAMIDE))
    ]
    found = _both_ways("skincare", *sides, (tie,))
    assert found[0] == "same same_item"
    assert found[4] == "unverified known_formulas_differ", found
    # the formula is open under the tie, and two editions are no proof, nor are two
    # markets
    keys = ["skincare|sevru|calm-%s|cream" % word for word in ("original", "new")]
    markets = [{**CLOVER, "market": "BH"}, {**NIACINAMIDE, "market": "SA"}]
    for one, other, ends in ((ORIGINAL, RENEWED, keys), (*markets, tie[1:3])):
        sides = [_side("skincare", x) for x in (one, other)]
        found = _both_ways("skincare", *sides, (("same_item", *ends, "house notice"),))
        assert found[0] == "same same_item"
        assert found[1] == "unverified formula_unknown", found
        assert found[4] == "unverified printed_marks_differ", found


def test_category_rules_p45_the_tie_is_said_before_names_that_are_open_anyway():
    """A finish, a claim, a colour that no list knows: such names settle nothing with a
    tie or without one, and the tie is the reason, also one of another version."""
    for category, names in (
        ("skincare", ("calm-matte|cream", "calm-orvel|cream")),
        ("skincare", ("calm-talc_free|cream", "calm-orvel|cream")),
        ("makeup", ("velvet|mascara", "loft|mascara")),
    ):
        house = "|nadira|" if category == "makeup" else "|sevru|"
        keys = [category + house + name for name in names]
        sides = [_side(category, {"key": key}) for key in keys]
        assert _both_ways(category, *sides)[0] == "unverified names_not_settled", keys
        for kind in TIES[1:]:
            found = _both_ways(category, *sides, ((kind, *keys, "house notice"),))
            assert found[0] == "unverified tie_on_file", (kind, keys, found)
        for kind in TIES:
            known = [_alias(kind, *keys, "house notice", version="old")]
            got = _name("same_product")(_rules(category), *sides, known)
            assert got.reason == "tie_on_file", (kind, keys, got)


def test_category_rules_p46_of_two_paths_the_strongest_names_the_kind():
    """Each path is as weak as its weakest tie, in whatever order the ties are handed
    in. A path with a tie that is not read is none."""
    rich, night, orvel, dune = CHAIN
    item, renamed, successor = TIES
    for ties, wanted in (
        ([(successor, rich, dune), (item, rich, night), (item, night, dune)], item),
        ([(item, rich, dune), (successor, rich, night), (item, night, dune)], item),
        (
            [
                (successor, rich, night),
                (item, night, dune),
                (renamed, rich, orvel),
                (item, dune, orvel),
            ],
            renamed,
        ),
        (
            [
                (successor, rich, dune),
                (item, rich, night),
                (item, night, dune, "house notice", "sc1"),
            ],
            successor,
        ),
    ):
        for some in itertools.permutations(ties):
            found = _chain_told(rich, dune, *some)
            assert found == "documented_alias " + wanted, (some, found)
    # a long chain is followed to its end
    many = ["skincare|sevru|calm-n%d|cream" % n for n in range(301)]
    ties = [(item, *ends) for ends in zip(many, many[1:])]
    assert _chain_told(many[0], many[-1], *ties) == "documented_alias " + item


def test_category_rules_p47_a_listing_held_for_another_reason_beside_a_mark():
    """The code gives it a value only where its marks are those of the key: else it
    stays held for the reason that it had."""
    title = "Sevru Calm Sunscreen %s"
    for mark in (" PA+++", " Broad Spectrum"):
        for sure, asked, hold in (
            ("SPF50" + mark, "SPF50", "size_not_read"),
            ("SPF50", "SPF50" + mark, "size_not_read"),
            ("SPF50" + mark, "50ml", "spf_not_read"),
            ("SPF50" + mark, "SPF50 50ml / 30ml", "multi_size"),
        ):
            rows = [
                _listing(ref, "skincare", title % (sure + " 50ml"), CODE_A)
                for ref in "ab"
            ]
            rows.append(_listing("c", "skincare", title % asked, CODE_A))
            assert rows[2].reading.hold == hold, asked
            key = _shown(rows[0].reading)
            found = _found("skincare", rows)
            assert found == [key, key, hold], (sure, asked, found)
        # two codes on the marked key at two shops: the plain listing under one of them
        # is held for that too, as it was when the code gave it the mark
        rows = [
            _listing(ref, "skincare", title % ("SPF50" + tail + " 50ml"), code)
            for ref, tail, code in (
                ("a", mark, CODE_A),
                ("b", "", CODE_A),
                ("c", mark, CODE_B),
            )
        ]
        found = _found("skincare", rows)
        assert found == ["key_conflict"] * 3, (mark, found)


def test_category_rules_p35_a_shade_alias_beside_a_number_with_its_name():
    """The alias ties the bare number to the name. A listing that prints both is not
    told apart from the name, and nobody has said that its words are right."""
    full = _side("makeup", {"title": "Nadira Velvet Foundation 265 Warm Beige 30ml"})
    named = _side("makeup", VELVET_BEIGE)
    tie = ("same_item", SHADE_NAME, SHADE_CODE, "one listing prints both")
    found = _both_ways("makeup", full, named, (tie,))
    assert found == OPEN_AXIS, found
    other = (*tie[:2], SHADE_CODE.replace("265", "385"), tie[3])
    for aliases in ((), (other,), ((*tie[:3], ""),)):
        assert _both_ways("makeup", full, named, aliases) == WRONG_SHADE, aliases


def test_category_rules_p36_a_bare_form_and_the_form_of_an_area():
    """ "Lotion" beside "body lotion": one side alone names the area, which settles
    nothing. With a word more on each side the two forms are two products. One code on
    both joins them never: neither listing takes the key of the other."""
    for one, other in (
        ("Sevru Calm Lotion 400ml", "Sevru Calm Body Lotion 400ml"),
        ("Sevru Calm Cream 50ml", "Sevru Calm Body Cream 50ml"),
        ("Sevru Calm Cream 50ml", "Sevru Calm Hand Cream 50ml"),
    ):
        sides = _titles("skincare", one, other)
        found = _both_ways("skincare", *sides)
        assert found == OPEN_FORM, (other, found)
        rows = [
            _listing(ref, "skincare", title, CODE_A)
            for ref, title in (("a", one), ("b", other))
        ]
        assert _found("skincare", rows) == ["barcode_conflict"] * 2, other
        # nothing else asks it: without a code both are keyed, and a shopper who types
        # the bare form is not answered with the form of the area
        rows = [
            _listing(ref, "skincare", title)
            for ref, title in (("a", one), ("b", other))
        ]
        keys = [_shown(row.reading) for row in rows]
        assert _found("skincare", rows) == keys, other
        product = "|".join(keys[1].split("|")[:4])
        answer = _resolve("skincare", _ask("skincare", one), (product,))
        assert (answer.state, answer.product_keys) == ("none", ()), other
    sides = _titles(
        "skincare", "Sevru Calm Night Cream 50ml", "Sevru Calm Rich Hand Cream 50ml"
    )
    assert _both_ways("skincare", *sides) == OTHER_FORM
    # as with a texture, the name with the area may say more; two areas are two forms
    for one, other, wanted in (
        ("Lotion", "Rich Body Lotion", OPEN_FORM),
        ("Cream", "Rich Hand Cream", OPEN_FORM),
        ("Body Cream", "Hand Cream", OTHER_FORM),
        ("Lotion", "Body Cream", OTHER_FORM),
    ):
        sides = _titles("skincare", *("Sevru Calm %s 50ml" % x for x in (one, other)))
        assert _both_ways("skincare", *sides) == wanted, (one, other)


def test_category_rules_p48_one_name_in_two_words_of_which_a_list_knows_one():
    """ "Hydra Glow" is "Hydraglow", "Sun-Kiss" is "Sunkiss" and "Face Lift" is
    "Facelift": a finish, a word of a form or an area in it makes no other name of it.
    Two names that differ beside it are two."""
    for one, other in (
        ("Hydra Glow", "Hydraglow"),
        ("Sun-Kiss", "Sunkiss"),
        ("Face Lift", "Facelift"),
        ("New Born", "Newborn"),
    ):
        for category, title in (
            ("skincare", "Sevru Calm %s Cream 50ml"),
            ("makeup", "Nadira Halo %s Foundation 265 30ml"),
        ):
            sides = _titles(category, title % one, title % other)
            found = _both_ways(category, *sides)
            assert found == OTHER_WORDS, (one, category, found)
    sides = _titles(
        "skincare", "Sevru Calm Hydra Glow Cream 50ml", "Sevru Calm Orvel Cream 50ml"
    )
    assert _both_ways("skincare", *sides) == OTHER_NAMES


def test_category_rules_p49_a_name_with_an_area_is_no_bare_form():
    """ "Face lotion" beside "body lotion" names another area, whatever words the longer
    name has more. "Cream" beside "foot cream" names none."""
    title = "Sevru Calm %s 50ml"
    for one, other, wanted in (
        ("Face Lotion", "Body Lotion", OTHER_FORM),
        ("Face Lotion", "Rich Body Lotion", OTHER_FORM),
        ("Face Lotion", "Body Milk", OTHER_FORM),
        ("Face Cream", "Rich Hand Cream", OTHER_FORM),
        ("Cream", "Rich Foot Cream", OPEN_FORM),
    ):
        sides = _titles("skincare", title % one, title % other)
        assert _both_ways("skincare", *sides) == wanted, (one, other)


def test_category_rules_p50_a_mark_beside_a_fuller_key_that_is_in_doubt():
    """The code leads only to a fuller key, a shade, of listings that are in doubt. The
    listing that prints neither the mark nor the shade is held, as without a mark."""
    title = "Sevru Calm Tinted Sunscreen SPF50%s"
    for mark in ("", " PA+++"):
        rows = [
            _listing(ref, "skincare", title % (mark + tail), *codes)
            for ref, tail, codes in (
                ("a", " 50ml - Rosal", (CODE_A, CODE_B)),
                ("b", " 50ml - Rosal", (CODE_A, CODE_B)),
                ("c", " 30ml - Rosal", (CODE_B,)),
            )
        ]
        rows.append(_listing("d", "skincare", title % " 50ml", CODE_A))
        wanted = ["barcode_conflict"] * 3 + ["identity_ambiguous"]
        assert _found("skincare", rows) == wanted, mark
    # and so is each of three that have another mark each, though they are more
    rows = rows[:3] + [
        _listing(ref, "skincare", title % (mark + " 50ml"), CODE_A)
        for ref, mark in (("d", ""), ("e", " Broad Spectrum"), ("f", " PA+++"))
    ]
    assert _found("skincare", rows)[3:] == ["identity_ambiguous"] * 3


def test_category_rules_p51_a_mark_of_the_others_holds_no_plain_listing():
    """Two shops print the percent and a UVA mark, a third one neither. The code says
    the percent, as it does where nobody prints a mark; the listing keeps its own key.
    """
    more, plain = (
        "Sevru Urea 5%% Sunscreen SPF50%s 50ml",
        "Sevru Urea Sunscreen SPF50 50ml",
    )
    for mark in ("", " PA+++", " Broad Spectrum"):
        rows = [_listing(ref, "skincare", more % mark, CODE_A) for ref in "ab"]
        rows.append(_listing("c", "skincare", plain, CODE_A))
        own = [_shown(row.reading) for row in rows]
        assert _found("skincare", rows) == (own if mark else own[:2] * 2)[:3], mark
        # a code of its own says no percent
        rows[2] = _listing("c", "skincare", plain, CODE_B)
        assert _found("skincare", rows) == [*own[:2], "strength_partial"], mark


def test_category_rules_p52_one_name_in_one_word_and_a_word_more():
    """ "Lum boost" beside "lumboost rich": the longer name has a word more, and that
    settles nothing. With a word more on each side the two are two products."""
    for one, other, wanted in (
        ("Lum Boost", "Lumboost Rich", OTHER_WORDS),
        ("Hydra Glow", "Rich Hydraglow", OTHER_WORDS),
        ("Face Lift", "Facelift Night", OTHER_WORDS),
        ("Tri Lum Boost", "Trilumboost Rich", OTHER_WORDS),
        ("Lum Boost Night", "Lumboost Rich", OTHER_NAMES),
        ("Lum Boost", "Lumboos Rich", OTHER_NAMES),
        ("Lum Boost", "Lumboostr Rich", OTHER_NAMES),
    ):
        title = "Sevru Calm %s Serum 30ml"
        sides = _titles("skincare", title % one, title % other)
        found = _both_ways("skincare", *sides)
        assert found == wanted, (one, other, found)


def test_category_rules_p53_no_printed_mark_tells_two_formulas_apart_under_a_tie():
    """Two SPF marks, two marks of one scale or two markets, and no formula id on one
    side: a tie of today's version of any kind, or a chain, leaves the formula open. A
    tie of another version does not."""
    open_formula, two = "unverified formula_unknown", "different printed_marks_differ"
    grades = [{"title": CLOVER["title"].replace("50ml", "PA+++ 50ml")}]
    grades += [{"title": NIACINAMIDE["title"].replace("50ml", "PA++++ 50ml")}]
    for one, other in (
        (CLOVER, {"title": NIACINAMIDE["title"].replace("SPF50", "SPF30")}),
        grades,
        ({**CLOVER, "market": "BH"}, {**NIACINAMIDE, "market": "SA"}),
    ):
        for ids in (("", ""), ("formula-1", "")):
            sides = [
                _side("skincare", {**given, **more})
                for given, more in zip((one, other), _ids(*ids))
            ]
            for kind in TIES:
                ends = (CLOVER_KEY, NIACINAMIDE_KEY, "house notice")
                found = _both_ways("skincare", *sides, ((kind, *ends),))
                assert found[1] == open_formula, (kind, one, found)
                chain = ((kind, *ends[:1], CALM_KEY, "x"), (kind, CALM_KEY, *ends[1:]))
                found = _both_ways("skincare", *sides, chain)
                assert found[1] == open_formula, (kind, one, found)
                known = [_alias(kind, *ends, version="sc1")]
                got = _name("same_formula")(_rules("skincare"), *sides, known)
                assert "%s %s" % (got.value, got.reason) == two, (kind, one, got)


def test_category_rules_p54_the_tie_is_said_first():
    """Also of a name inside the other and of two editions, which stand among the words
    for names that are not settled. Those three words are given with no tie alone."""
    assert _name("NAMES_OPEN") == ("subset", "edition_words_only", "names_not_settled")
    for names, reason in (
        (("calm", "calm-orvel"), "subset"),
        (("area:face-calm", "calm"), "subset"),
        (("calm-new", "calm-original"), "edition_words_only"),
        (("calm", "calm-new"), "edition_words_only"),
        (("calm-matte", "calm-orvel"), "names_not_settled"),
    ):
        keys = ["skincare|sevru|%s|cream" % name for name in names]
        sides = [_side("skincare", {"key": key}) for key in keys]
        assert _both_ways("skincare", *sides)[0] == "unverified " + reason, names
        for kind in TIES:
            for version in ("sc2", "sc1", ""):
                known = [_alias(kind, *keys, "house notice", version=version)]
                got = _name("same_product")(_rules("skincare"), *sides, known)
                got = "%s %s" % (got.value, got.reason)
                is_one = kind == "same_item" and version == "sc2"
                wanted = "same same_item" if is_one else "unverified tie_on_file"
                assert got == wanted, (names, kind, version, got)


def test_category_rules_p55_a_mark_excuses_itself_alone():
    """A listing that only its UVA mark keeps out of a conflict with its code is held
    for what holds it when nobody prints a mark: a second code at another shop. A short
    name has no company in the same shop's own listing with another mark."""
    title = "Sevru Calm Sunscreen SPF50%s 50ml"
    broad, three, four = " Broad Spectrum", " PA+++", " PA++++"

    def run(*rows):
        listings = [
            _listing(ref, "skincare", title % mark, *codes, host=host)
            for ref, (mark, host, *codes) in zip("abcdef", rows)
        ]
        found = _found("skincare", listings)
        shown = [_shown(listing.reading) for listing in listings]
        return ["keyed" if a == b else a for a, b in zip(found, shown)]

    # the second code stands on the name with a third mark
    rows = [(broad, "s1", CODE_A), (three, "s2", CODE_A), (four, "s3", CODE_B)]
    assert run(*rows) == ["keyed", "key_conflict", "keyed"]
    assert run(*[("", *row[1:]) for row in rows]) == ["key_conflict"] * 3
    # a listing whose own mark frees it from nothing keeps its key: the code joins it
    # to the marked one, as it does with no second code
    plain = [("", "s1", CODE_A), (broad, "s2", CODE_A), (four, "s3", CODE_B)]
    assert run(*plain) == ["keyed"] * 3
    # at one shop, and with no second code, nothing is in conflict
    assert run(*rows[:2]) == ["keyed"] * 2
    assert run(*[(mark, "s1", code) for mark, _, code in rows]) == ["keyed"] * 3
    # a stored variant counts as a listing does
    stored = _stored(
        "skincare|sevru|calm|sunscreen",
        "skincare|sevru|calm|sunscreen|50ml|unread|spf50:pa++++|none|retail",
        hosts=("s3.example.test",),
        codes=(("gtin", CODE_B),),
    )
    pair = [
        _listing(x, "skincare", title % m, CODE_A) for x, m in zip("ab", (broad, three))
    ]
    assert _found("skincare", pair, [stored])[1] == "key_conflict"
    # a longer name of the house stands in the run: is "calm" short for it?
    longer = _calm("z", "Rich Sunscreen SPF50 50ml", host="s9")
    for marks, hosts, wanted in (
        ((broad, three), ("s1", "s1"), ["identity_ambiguous"] * 2),
        (("", three), ("s1", "s1"), ["identity_ambiguous"] * 2),
        (("", ""), ("s1", "s1"), ["identity_ambiguous"] * 2),
        ((broad, three), ("s1", "s2"), None),
        (("", three), ("s1", "s2"), None),
    ):
        listings = [
            _listing(ref, "skincare", title % mark, CODE_A, host=host)
            for ref, mark, host in zip("ab", marks, hosts)
        ]
        own = [_shown(listing.reading) for listing in listings]
        found = _found("skincare", [*listings, longer])[:2]
        assert found == (wanted or own), (marks, hosts, found)


def test_category_rules_p56_one_word_in_two_endings_is_not_two_products():
    """ "Repair" beside "repairing", "soothe" beside "soothing": the shorter word, of
    four letters or more, begins the longer one, or the first five letters are the same.
    When each name word that differs has such a one on the other side, nothing is
    settled."""
    title = "Sevru Calm %s Cream 50ml"
    for one, other, wanted in (
        ("Repair", "Repairing", OTHER_WORDS),
        ("Renew", "Renewal", OTHER_WORDS),
        ("Soothe", "Soothing", OTHER_WORDS),
        ("Firm", "Firming", OTHER_WORDS),
        ("Repair Firm", "Firming Repairing", OTHER_WORDS),
        # one of the words has no such one beside it
        ("Repair Orvel", "Repairing Night", OTHER_NAMES),
        ("Repair Orvel", "Repairing", OTHER_NAMES),
        # alike in four letters, or in three that begin the longer word
        ("Sorrel", "Sorrow", OTHER_NAMES),
        ("Lum", "Lumina", OTHER_NAMES),
    ):
        sides = _titles("skincare", title % one, title % other)
        found = _both_ways("skincare", *sides)
        assert found == wanted, (one, other, found)
    keys = ["skincare|sevru|calm-%s|cream" % word for word in ("repair", "repairing")]
    sides = [_side("skincare", {"key": key}) for key in keys]
    assert _both_ways("skincare", *sides)[0] == "unverified names_not_settled"
    for kind in TIES[1:]:
        found = _both_ways("skincare", *sides, ((kind, *keys, "house notice"),))
        assert found[0] == "unverified tie_on_file", (kind, found)


def test_category_rules_p80_the_name_of_a_shade_tells_no_two_products_apart():
    """ "Halo Toffee" and "Halo Cinnabar" are one foundation in two shades, or two: the
    list of the shades says that the words are such names, so nothing is settled. A name
    word beside them still tells two products apart."""
    shades = ("Toffee", "Cinnabar")
    title = "Nadira Halo %s Foundation 265 30ml"

    def sides(one, other, first=shades, second=shades):
        return [
            _side("makeup", {"title": title % name, "shades": some})
            for name, some in ((one, first), (other, second))
        ]

    found = _both_ways("makeup", *sides("Toffee", "Cinnabar", (), ()))
    assert found == OTHER_NAMES, found
    found = _both_ways("makeup", *sides("Toffee", "Cinnabar"))
    assert found == OTHER_WORDS, found
    found = _both_ways("makeup", *sides("Toffee Loft", "Cinnabar Orvel"))
    assert found == OTHER_NAMES, found
    # a name word on one side alone is asked with the shades of both left out
    found = _both_ways("makeup", *sides("Toffee Loft", "Cinnabar"))
    assert found == OTHER_WORDS, found
    # a stored key says it with the marks of its listing
    keys = [_paint("%s-halo" % name.lower()) for name in shades]
    for marks, wanted in ((True, OTHER_WORDS), (False, OTHER_NAMES)):
        stored = [
            _side(
                "makeup",
                {
                    "key": key,
                    "marks": (("shade_in_name", name.lower()),) if marks else (),
                },
            )
            for key, name in zip(keys, shades)
        ]
        found = _both_ways("makeup", *stored)
        assert found == wanted, (marks, found)


def test_category_rules_p81_a_shade_that_the_listing_leaves_out():
    """A mascara may have a shade, and the title says none: two such listings may be two
    shades, so no offer is proven, with a list of the shades or without one. A list of
    two shades or more is written down as a fact. A form that never has a shade leaves
    nothing open, but beside a list no pair of it is proven either."""
    title = "Nadira Velvet Mascara 8ml"

    def sides(shades, title=title, category="makeup"):
        return [_side(category, {"title": title, "shades": shades})] * 2

    for shades, fact in (
        ((), ()),
        (("Black",), ()),
        (("Black", "Matte"), ()),
        (("Black", ""), ()),
        (("Black", "Brown"), ("yes",)),
    ):
        reading = _read("makeup", {"title": title, "shades": shades})
        assert reading.fact("shade_not_said") == fact, (shades, reading.facts)
        shown = _shown(reading)
        assert shown == _paint("velvet", "mascara", "unread", "8ml", "none"), shown
        found = _both_ways("makeup", *sides(shades))
        assert found == OPEN_AXIS, (shades, found)
    # with the shade said nothing is open, but beside the list it proves nothing
    for shades, wanted in (((), ONE_VARIANT), (("Black", "Brown"), HANDED_IN)):
        found = _both_ways("makeup", *sides(shades, title + " - Black"))
        assert found == wanted, (shades, found)
    cream = sides(("Black", "Brown"), CALM["title"], "skincare")
    assert _both_ways("skincare", *cream) == HANDED_IN
    for marks in ((), (("shade_not_said", "yes"),)):
        stored = [_side("makeup", {"key": shown, "marks": marks})] * 2
        assert _both_ways("makeup", *stored) == OPEN_AXIS, marks


#: a listing of each form that may have a shade, with no shade printed
NO_SHADE_PRINTED = {
    "powder": ("makeup", "Nadira Velvet Loose Powder 9 g"),
    "multi_pan": ("makeup", "Nadira Velvet Eyeshadow Palette 12 g"),
    "mascara": ("makeup", "Nadira Velvet Mascara 8ml"),
    "eyeliner": ("makeup", "Nadira Velvet Eyeliner 1ml"),
    "kohl": ("makeup", "Nadira Velvet Kajal 1 g"),
    "sunscreen_tinted": ("skincare", "Sevru Calm Tinted Sunscreen SPF50 50ml"),
}


@pytest.mark.parametrize("form", tuple(NO_SHADE_PRINTED))
def test_category_rules_p83_no_shade_printed_is_not_proven(form):
    """The listing keeps its key, and two of them may be one product. They are not said
    to be one variant, nor is the offer, whether one side prints a shade or none does,
    with a list of the shades or without it. Beside the list a shade behind the form
    word proves nothing on both sides either."""
    category, title = NO_SHADE_PRINTED[form]
    for shades in ((), SHADES):
        plain = {"title": title, "shades": shades}
        said = {"title": title + " - Rosal", "shades": shades}
        for fields in (plain, said):
            reading = _read(category, fields)
            assert (reading.form, reading.holds) == (form, ()), (fields, reading.holds)
        for one, other, wanted in (
            (plain, plain, OPEN_AXIS),
            (plain, said, OPEN_AXIS),
            (said, said, HANDED_IN if shades else ONE_VARIANT),
        ):
            sides = [_side(category, fields) for fields in (one, other)]
            found = _both_ways(category, *sides)
            assert found == wanted, (one, other, found)


#: titles that differ in one word, and whether the two are told apart by it: of a word
#: that a list has as praise or as a skin type, and of words that no list has
CLAIM_PAIRS = {
    "an_active_and_praise": (
        ("Niacinamide", "Intense", OTHER_WORDS),
        ("Niacinamide", "Rich", OTHER_NAMES),
    ),
    "praise_and_a_skin_type": (
        ("Rich", "Sensitive", OTHER_WORDS),
        ("Ultra", "Oily", OTHER_WORDS),
        ("Intense", "Sensitive", OTHER_WORDS),
        ("Rich", "Oily", OTHER_NAMES),
    ),
    "an_active_and_a_skin_type": (
        ("Retinol", "Sensitive", OTHER_WORDS),
        ("Retinol", "Oily", OTHER_NAMES),
    ),
    "two_skin_types": (
        ("Sensitive", "Oily", OTHER_WORDS),
        ("Mature", "Oily", OTHER_NAMES),
    ),
    "two_of_praise": (
        ("Radiant", "Rich", OTHER_WORDS),
        ("Intense", "Ultra", OTHER_WORDS),
        ("Intense", "Gentle", OTHER_WORDS),
        ("Rich", "Gentle", OTHER_NAMES),
    ),
    "a_name_word_beside_the_claim": (
        ("Orvel Sensitive", "Ultra", OTHER_WORDS),
        ("Orvel Sensitive", "Intense Dune", OTHER_NAMES),
    ),
    "two_actives_and_one_under_two_names": (
        ("Retinol", "Niacinamide", OTHER_NAMES),
        ("Panthenol", "B5", OTHER_NAMES),
    ),
}


@pytest.mark.parametrize("name", tuple(CLAIM_PAIRS))
def test_category_rules_p84_a_listed_claim_tells_no_two_products_apart(name):
    """Without another word of its own on each side nothing is settled. The word stays
    in the key, and the two are never one."""
    title = "Sevru Calm %s Cream 50ml"
    for one, other, wanted in CLAIM_PAIRS[name]:
        sides = _titles("skincare", title % one, title % other)
        for side, words in zip(sides, (one, other)):
            name_words = "-".join(sorted(["calm", *words.lower().split()]))
            assert side.product_key.split("|")[2] == name_words, side.product_key
        found = _both_ways("skincare", *sides)
        assert found == wanted, (one, other, found)


def test_category_rules_p85_what_stays_two_products():
    """Three pairs of the cases: another active and two words more, the morning and the
    evening, and two numbers of the maker. And a shade that is not read stops nothing on
    a form that never has one, whether its key is that of a variant or of a product."""
    _taking("side_of", "maker_ref")
    sun = "Sevru Dawn Shade %s Sunscreen SPF50 50ml"
    acid = "Sevru Glycolic Acid 6%% + T8 %s Serum 30ml"
    for one, other in (
        ({"title": sun % "Oak + Niacinamide"}, {"title": sun % "Lake-Cool Oak + B3"}),
        ({"title": "Sevru AM Lotion 55ml"}, {"title": "Sevru PM Lotion 55ml"}),
        (
            {"title": acid % "Original", "maker_ref": "item-141"},
            {"title": acid % "with Thistles", "maker_ref": "item-142"},
        ),
        (
            {"title": "Sevru Velvet Sunscreen SPF50 50ml"},
            {"title": "Sevru Loft Sunscreen SPF50 50ml"},
        ),
    ):
        sides = [_side("skincare", fields) for fields in (one, other)]
        found = _both_ways("skincare", *sides)
        assert found == OTHER_NAMES, (one, other, found)
    found = _both_ways(
        "makeup",
        *_titles("makeup", "Nadira Velvet Primer 30ml", "Nadira Loft Primer 30ml"),
    )
    assert found == OTHER_NAMES, found
    for form, wanted in (
        ("primer", "different words_differ"),
        ("mascara", "unverified names_not_settled"),
    ):
        keys = ["makeup|nadira|%s|%s" % (name, form) for name in ("velvet", "loft")]
        sides = [_side("makeup", {"key": key}) for key in keys]
        found = _both_ways("makeup", *sides)
        assert found[0] == wanted, (form, found)
    # two untinted sunscreens, two creams and two primers with no shade are one variant
    for category, title in (
        ("skincare", "Sevru Calm Sunscreen SPF50 50ml"),
        ("skincare", CALM["title"]),
        ("makeup", "Nadira Velvet Primer 30ml"),
    ):
        found = _both_ways(category, *_titles(category, title, title))
        assert found == ONE_VARIANT, (title, found)
    # two finishes get no comparison
    title = "Nadira Halo %s Foundation 265 30ml"
    found = _both_ways("makeup", *_titles("makeup", title % "Matte", title % "Dewy"))
    assert found == OTHER_WORDS, found


def test_category_rules_p86_every_listed_claim_of_either_category():
    """Each word that a list holds as praise, as a skin type or as a claim, on a cream
    and on a primer, whichever file has the list. The words beside a percent are no such
    list: "organic" and "mineral" may be two products."""
    lists = [_json(LEXICON_REL[name]) for name in ("common", *CATEGORIES)]
    assert "name_marks" in lists[0], "no list of praise (not built)"
    words = [*lists[0]["name_marks"], *lists[0]["unscented_words"], "Oil Free", "24H"]
    for doc in lists[1:]:
        assert len(doc["formula_words"]) > 5, "too few claims"
        words += doc["formula_words"]
    # a texture that the reader writes down as a word of a tinted sunscreen
    words += [word for word in lists[2]["sun_textures"] if word in ("milk", "stick")]
    for category, title in (
        ("skincare", "Sevru Calm %s Cream 50ml"),
        ("makeup", "Nadira Velvet %s Primer 30ml"),
    ):
        other = title % "Orvel"
        for word in dict.fromkeys(words):
            found = _both_ways(category, *_titles(category, title % word, other))
            assert found == OTHER_WORDS, (category, word, found)
        for one in ("Organic", "Mineral", "Pure"):
            found = _both_ways(category, *_titles(category, title % one, other))
            assert found == OTHER_NAMES, (category, one, found)


def test_category_rules_p82_a_mini_of_another_shade_is_another_shade():
    """Both print one size, so the mini may be the plain item: what rejects the offer is
    the shade. Where the sizes differ too, the mini is named."""
    title = "Nadira Halo Lipstick %s g"
    for one, other, wanted in (
        ("Mini 265 1.5", "385 1.5", "rejected_wrong_shade shade_differs"),
        ("Travel Size 265 1.5", "385 1.5", "rejected_wrong_shade shade_differs"),
        ("Mini 265 1.5", "265 3.5", "rejected_wrong_variant mini_differs"),
        ("Mini 265 1.5", "385 3.5", "rejected_wrong_variant mini_differs"),
        ("Mini 265 1.5", "265 1.5", "unverified axis_unread"),
    ):
        found = _both_ways("makeup", *_titles("makeup", title % one, title % other))
        assert found[4] == wanted, (one, other, found)


#: a side for which a list of shades, an option text or a shade field was handed in,
#: with more behind the form word of its title, and another side of the same key
SHADE_HANDED_IN = {
    "a_list_alone": (
        # two products that their own lists tell apart
        (
            {
                "title": "Nadira Halo Lipstick - Love Velvet",
                "shades": ("Velvet", "Rosal"),
            },
            {"title": "Nadira Halo Lipstick | Love Velvet", "shades": ("Love Velvet",)},
        ),
        (
            {"title": "Nadira Halo Lipstick - Rosal", "shades": ("Rosal", "Toffee")},
            {"title": "Nadira Halo Lipstick - Rosal"},
        ),
        # a list of which every value is passed over is a list too
        (
            {"title": "Nadira Halo Lipstick - Rosal", "shades": ("Cream Beige",)},
            {"title": "Nadira Halo Lipstick - Rosal"},
        ),
        # the pan word itself went into the shade
        (
            {
                "title": "Nadira Halo - Velvet Blush Duo 4 g",
                "shades": ("Velvet", "Rosal"),
            },
            {"title": "Nadira Halo - Velvet Blush Duo 4 g"},
        ),
        # so is one of no plain value
        *(
            (
                {"title": "Nadira Halo Lipstick - Rosal", "shades": shades},
                {"title": "Nadira Halo Lipstick - Rosal"},
            )
            for shades in (("N/A",), ("", "Default Title"), ("", " "))
        ),
    ),
    "an_option_alone": (
        (
            {"title": "Nadira Halo Lipstick - Rosal", "option_text": "Rosal"},
            {"title": "Nadira Halo Rosal Lipstick", "option_text": "Rosal"},
        ),
        (
            {"title": "Nadira Halo Lipstick Night Rose", "option_text": "Rosal"},
            {"title": "Nadira Halo Night Rose Lipstick", "option_text": "Rosal"},
        ),
        # hours, a version and a claim are more, though each has left the text
        (
            {"title": "Nadira Halo Lipstick 24H", "option_text": "Rosal"},
            {"title": "Nadira Halo 24H Lipstick", "option_text": "Rosal"},
        ),
        (
            {"title": "Nadira Halo Lipstick V2", "option_text": "Rosal"},
            {"title": "Nadira Halo V2 Lipstick", "option_text": "Rosal"},
        ),
        (
            {"title": "Nadira Halo Lipstick Oil Free", "option_text": "265"},
            {"title": "Nadira Halo Oil Free Lipstick 265"},
        ),
        (
            {"title": "Nadira Halo Blush Duo Night 4 g", "option_text": "Rosal"},
            {"title": "Nadira Halo Night Blush Duo 4 g", "option_text": "Rosal"},
        ),
        # so are a house, and a word between two form words
        (
            {"title": "Nadira Halo Lipstick 3.5 g | Nadira", "option_text": "Rosal"},
            {"title": "Nadira Halo Lipstick 3.5 g", "option_text": "Rosal"},
        ),
        (
            {
                "title": "Sevru Calm Sunscreen Night Tinted SPF50 50ml",
                "option_text": "Rosal",
            },
            {
                "title": "Sevru Calm Night Sunscreen Tinted SPF50 50ml",
                "option_text": "Rosal",
            },
        ),
        # the form word stands in the option text, alone or once more
        (
            {
                "title": "Nadira Halo Umber 30ml SPF15",
                "option_text": "BB Cream Rosal",
            },
            {
                "title": "Nadira Umber Halo 30ml SPF15",
                "option_text": "BB Cream Rosal",
            },
        ),
        (
            {"title": "Nadira Halo Lipstick Night - Rosal", "option_text": "Lipstick"},
            {"title": "Nadira Halo Night Lipstick - Rosal", "option_text": "Lipstick"},
        ),
        # a weight that was read as a shade code is no size
        (
            {"title": "Nadira Halo Lipstick Velvet", "option_text": "35G"},
            {"title": "Nadira Halo Velvet Lipstick", "option_text": "35G"},
        ),
        (
            {"title": "Nadira Halo Lipstick Velvet 3.5 g", "option_text": "4g"},
            {"title": "Nadira Halo Velvet Lipstick 3.5 g", "option_text": "4g"},
        ),
    ),
    "a_field_alone": (
        (
            {"title": "Nadira Halo Lipstick - Rosal", "shade_text": "Rosal"},
            {"title": "Nadira Halo Rosal Lipstick", "shade_text": "Rosal"},
        ),
        (
            {"title": "Nadira Halo Mascara Night 8ml", "shade_text": "Rosal"},
            {"title": "Nadira Halo Night Mascara 8ml", "shade_text": "Rosal"},
        ),
        (
            {"title": "Nadira Halo Lipstick Night 265", "shade_text": "265"},
            {"title": "Nadira Halo Night Lipstick 265"},
        ),
        # a field is a shade also when it looks like a size or a pack
        (
            {"title": "Nadira Halo Mascara Night 8ml", "shade_text": "8ml"},
            {"title": "Nadira Halo Night Mascara 8ml", "shade_text": "8ml"},
        ),
        (
            {"title": "Nadira Halo Lipstick Velvet", "shade_text": "Mini"},
            {"title": "Nadira Halo Velvet Lipstick", "shade_text": "Mini"},
        ),
    ),
    "a_list_and_an_option": (
        (
            {
                "title": "Nadira Halo Lipstick Cream Beige",
                "option_text": "Cream Beige",
                "shades": ("Cream Beige",),
            },
            {"title": "Nadira Halo Cream Beige Lipstick", "option_text": "Cream Beige"},
        ),
        (
            {
                "title": "Nadira Halo Lipstick Rosal",
                "option_text": "Rosal",
                "shades": ("Rosal", "Toffee"),
            },
            {"title": "Nadira Halo Lipstick", "option_text": "Rosal"},
        ),
    ),
}


@pytest.mark.parametrize("name", tuple(SHADE_HANDED_IN))
def test_category_rules_p87_a_shade_that_was_handed_in_proves_no_pair(name):
    """A word may be of the name or of the shade that was handed in. The reading says in
    one fact that something was, and with such a side, the asked one or the offered one,
    no pair is one variant and no offer is proven. The key stays, and so does what tells
    two apart."""
    for fenced, other in SHADE_HANDED_IN[name]:
        category = "skincare" if "Sevru" in fenced["title"] else "makeup"
        reading = _read(category, fenced)
        assert reading.fact("shade_handed_in") == ("yes",), (fenced, reading.facts)
        sides = [_side(category, one) for one in (fenced, other)]
        found = _both_ways(category, *sides)
        assert found == HANDED_IN, (fenced, other, found)
        assert _both_ways(category, sides[0], sides[0]) == HANDED_IN, fenced
        # a stored key says it with the marks of its listing
        key = _name("variant_key")(reading)
        for marks, wanted in ((reading.facts, HANDED_IN), ((), ONE_VARIANT)):
            stored = _side(category, {"key": key, "marks": marks})
            found = _both_ways(category, stored, stored)
            assert found == wanted, (fenced, marks, found)
        # another shade is told apart as before
        key = key.replace("|" + reading.shade + "|", "|n:cinnabar|")
        found = _both_ways(category, sides[0], _side(category, {"key": key}))
        assert found == WRONG_SHADE, (fenced, found)


def test_category_rules_p88_where_a_pair_is_proven_as_before():
    """Nothing is handed in, or an option text that is wholly a size, a pack or an SPF,
    or that is as good as empty. The other fields of a listing are no matter of this."""
    assert "shade_handed_in" in OFFER_OPEN
    _taking("read_listing", "kind_text")
    lipstick = ("makeup", "Nadira Halo Lipstick - Rosal")
    sun = ("skincare", "Sevru Calm Sunscreen SPF50 50ml")
    cream, serum = ("skincare", CALM["title"]), ("skincare", CALM_SERUM["title"])
    for (category, title), fields in (
        (("makeup", "Nadira Halo Lipstick Night - Rosal"), {}),
        (("makeup", "Nadira Halo - Velvet Blush Duo 4 g"), {}),
        (("skincare", "Sevru Calm Body Lotion Night 50ml"), {}),
        *((one, {}) for one in (lipstick, sun, cream, serum)),
        (lipstick, {"option_text": "3.5 g"}),
        (lipstick, {"option_text": "3.5 g / 0.12 oz"}),
        (lipstick, {"option_text": "Refill"}),
        (cream, {"option_text": "50ml"}),
        (cream, {"option_text": "50ml - Refill"}),
        (cream, {"option_text": "(50 ml), Pack of 1"}),
        (cream, {"option_text": "SPF50"}),
        (cream, {"option_text": "Travel Size"}),
        (cream, {"option_text": "\u0665\u0660 \u0645\u0644"}),
        (cream, {"option_text": "\u0631\u064a\u0641\u064a\u0644"}),
        (serum, {"option_text": "30ml"}),
        (sun, {"option_text": "SPF50 PA+++ Broad Spectrum"}),
        (sun, {"option_text": "50ml"}),
        # what a shop writes where it has no option, and nothing at all
        (lipstick, {"option_text": "Default Title"}),
        (cream, {"option_text": "-", "shade_text": "Default Title", "shades": []}),
        (cream, {"option_text": None, "shade_text": None, "shades": None}),
        # the house, the size, the SPF, the form and the kind in fields of their own
        (cream, {"brand_text": "Sevru", "size_value": 50, "size_unit": "ml"}),
        (sun, {"spf_text": "50", "form_text": "Sunscreen", "kind_text": "skincare"}),
    ):
        fields = {"title": title, **fields}
        reading = _read(category, fields)
        assert reading.fact("shade_handed_in") == (), (fields, reading.facts)
        sides = [_side(category, fields)] * 2
        found = _both_ways(category, *sides)
        assert found == ONE_VARIANT, (fields, reading.holds, found)


#: three forms of skincare and one of makeup that have no shade, each beside another
#: product of the house
NO_SHADE_FORMS = (
    ("skincare", "Sevru Calm Cream 50ml", "Sevru Calm Velvet Cream 50ml"),
    ("skincare", "Sevru Calm Serum 30ml", "Sevru Calm Velvet Serum 30ml"),
    (
        "skincare",
        "Sevru Calm Sunscreen SPF50 50ml",
        "Sevru Calm Velvet Sunscreen SPF50 50ml",
    ),
    ("makeup", "Nadira Halo Primer 30ml", "Nadira Halo Velvet Primer 30ml"),
)
#: category, the title of a side, what is handed in for it, the title of the other side,
#: and what is handed in for that one; None: the same
HANDED_IN_FOR = {
    # the word of the option goes into the name, and two products have one key
    "an_option_on_a_form_with_no_shade": tuple(
        (category, one, {"option_text": "Velvet"}, other, {"option_text": "Velvet"})
        for category, one, other in NO_SHADE_FORMS
    ),
    "a_list_on_a_form_with_no_shade": tuple(
        (category, one, {"shades": ("Rosal", "Toffee")}, one, {})
        for category, one, _ in NO_SHADE_FORMS
    ),
    # held as before: such a form has no shade
    "a_field_on_a_form_with_no_shade": tuple(
        (category, one, {"shade_text": "Rosal"}, one, {})
        for category, one, _ in NO_SHADE_FORMS
    ),
    "an_option_that_is_not_wholly_a_size": tuple(
        ("skincare", CALM["title"], {"option_text": text}, CALM["title"], None)
        for text in (
            "50ml Velvet",
            "Velvet - 50ml",
            "Size: 50ml",
            "Large",
            "Matte",
            "24H",
            "V2",
            "265",
            "50",
            "5 BD",
            "N/A",
            "none",
            "?",
            "50ml *",
        )
    ),
    # an Arabic word that the title has in Latin letters is a word all the same
    "an_option_in_arabic_letters": (
        (
            "makeup",
            "Nadira Halo Lipstick - Rosal",
            {"option_text": "\u0623\u062d\u0645\u0631 \u0634\u0641\u0627\u0647"},
            "Nadira Halo Lipstick - Rosal",
            {},
        ),
    ),
    "a_title_with_nothing_behind_its_form_word": tuple(
        (category, title, fields, title, None)
        for category, title, fields in (
            ("makeup", "Nadira Halo Lipstick", {"option_text": "Rosal"}),
            ("makeup", "Nadira Halo Lipstick", {"shade_text": "Rosal"}),
            (
                "makeup",
                "Nadira Halo Lipstick",
                {"option_text": "Rosal", "shades": ("Rosal", "Toffee")},
            ),
            (
                "makeup",
                "Nadira Halo Lipstick SPF15 Refill 3.5 g",
                {"option_text": "5N"},
            ),
            ("makeup", "Nadira Halo Blush Duo 4 g", {"option_text": "Rosal"}),
            (
                "skincare",
                "Sevru Day Tinted Sunscreen SPF50+ PA+++ 45ml",
                {"option_text": "Rosal"},
            ),
        )
    ),
    "a_word_before_the_form_word": (
        (
            "makeup",
            "Nadira Orvel - Rosal Lipstick 3.5 g",
            {"option_text": "Rosal"},
            "Nadira Orvel Rosal - Rosal Lipstick 3.5 g",
            None,
        ),
        (
            "makeup",
            "Nadira Orvel Lipstick",
            {"option_text": "Matte", "shade_text": "Dusk"},
            "Nadira Orvel Matte Lipstick",
            None,
        ),
        # the wrong name is that of the title alone
        (
            "skincare",
            "Sevru Orvel Umber Rosal Tinted Sunscreen 50ml: Pack of 1 SPF50",
            {"option_text": "Rosal"},
            "Sevru Orvel Sunscreen Umber Rosal Tinted, Rosal 50ml SPF50",
            {},
        ),
    ),
}


@pytest.mark.parametrize("name", tuple(HANDED_IN_FOR))
def test_category_rules_p89_what_is_handed_in_proves_no_pair(name):
    """Whatever the form is, whatever was read and whatever the title says: a list of
    shades, a shade field, and an option text that is not wholly a size, a pack or an
    SPF. A side with nothing handed in is open beside such a one, in either order."""
    for category, title, fields, other, more in HANDED_IN_FOR[name]:
        one = {"title": title, **fields}
        two = {"title": other, **(fields if more is None else more)}
        reading = _read(category, one)
        assert reading.fact("shade_handed_in") == ("yes",), (one, reading.facts)
        is_held = name == "a_field_on_a_form_with_no_shade"
        assert reading.holds == (("shade_unexpected",) if is_held else ()), one
        found = _both_ways(category, *(_side(category, x) for x in (one, two)))
        assert found == (ONE_HELD if is_held else HANDED_IN), (one, two, found)
    # where the shade is not read the pair is open for that, and the fact is written
    fields = {"title": "Nadira Halo Mascara Waterproof 8ml", "shades": SHADES}
    reading = _read("makeup", fields)
    assert (reading.shade, reading.fact("shade_handed_in")) == ("unread", ("yes",))
    assert _both_ways("makeup", *[_side("makeup", fields)] * 2) == OPEN_AXIS


#: every sunscreen form with a size of its range
SUN_FORMS = tuple(
    (form, phrase, "15 g" if form == "sunscreen_stick" else "50ml")
    for form, phrase in FORM_PHRASES["skincare"].items()
    if form.startswith("sunscreen")
)


@pytest.mark.parametrize("place", SUN_PLACES)
def test_category_rules_p90_a_sunscreen_for_one_place_is_its_own_product(place):
    """Beside the sunscreen of its line that names no place it is open, as one for the
    face is; beside one for another place it is another product."""
    others = ("face", "body", *(one for one in SUN_PLACES if one != place))
    product_key = _name("product_key")
    for _, phrase, size in SUN_FORMS:
        title = "Sevru Calm%s " + phrase + " " + size
        own = title % (" " + place.title())
        for other in ("", *others):
            beside = title % (" " + other.title() if other else "")
            keys = [
                product_key(_read("skincare", {"title": one})) for one in (own, beside)
            ]
            assert all(keys) and keys[0] != keys[1], (own, beside, keys)
            found = _both_ways("skincare", *_titles("skincare", own, beside))
            wanted = TWO_AREAS if other else OPEN_SUBSET
            assert found == wanted, (own, beside, found)
    # so it is where the name has no other word
    title = "Sevru %sSun Stick SPF50 5 g"
    found = _both_ways(
        "skincare", *_titles("skincare", title % (place.title() + " "), title % "")
    )
    assert found == OPEN_SUBSET, (place, found)


def _of_formulas(version, *said):
    """A side of the key of one cream for each formula and edition word, made under a
    version of the rules."""
    return [
        _side(
            "skincare",
            {
                "key": CALM_VARIANT,
                "key_version": version,
                "formula": formula,
                "marks": tuple(("edition_word", word) for word in (edition,) if word),
            },
        )
        for formula, edition in said
    ]


#: what two sides of one key say of their formula, and the answer under today's rules
TWO_FORMULAS = {
    "one_id": (("f1", ""), ("f1", ""), "same one_known_formula"),
    "two_ids": (("f1", ""), ("f2", ""), "different known_formulas_differ"),
    "two_marks": (("", "original"), ("", "new"), "different printed_marks_differ"),
}


@pytest.mark.parametrize("name", tuple(TWO_FORMULAS))
def test_category_rules_p91_no_formula_is_settled_on_a_key_of_other_rules(name):
    """The key of a side that was made under other rules is compared with nothing, so
    neither an id nor a printed mark says that the two are one formula or two."""
    one, other, _ = TWO_FORMULAS[name]
    today = _of_formulas("sc2", one, other)
    for version in ("sc0", "", None):
        old = _of_formulas(version, one, other)
        for a, b in ((old[0], today[1]), (today[0], old[1]), old):
            assert _both_ways("skincare", a, b) == OUTDATED, (name, version)
    # so it is with a key that has no value where its form must have one
    marks = [(("edition_word", word),) for _, word in (one, other) if word] or [(), ()]
    old = [
        _side(
            "makeup",
            {
                "key": VELVET_KEY + "|unread|30ml|unread|retail",
                "formula": formula,
                "marks": mark,
            },
        )
        for (formula, _), mark in zip((one, other), marks)
    ]
    assert _both_ways("makeup", *old) == OUTDATED, name


def test_category_rules_p92_a_formula_on_keys_of_today_is_settled_as_before():
    """And a side that is not found, or that has candidates alone, keeps the marks that
    it prints."""
    for name, (one, other, wanted) in TWO_FORMULAS.items():
        found = _both_ways("skincare", *_of_formulas("sc2", one, other))
        assert found[1] == wanted, (name, found)
    marks = [(("edition_word", word),) for word in ("original", "new")]
    today = _side("skincare", {"key": CALM_VARIANT, "marks": marks[1]})
    for given in ({"key": "no key"}, {"key": "", "candidates": (CALM_KEY,)}):
        side = _side("skincare", {**given, "marks": marks[0], "key_version": "sc0"})
        found = _both_ways("skincare", side, today)
        assert found[1] == "different printed_marks_differ", (given, found)


@pytest.mark.parametrize("name", tuple(TWO_FORMULAS))
def test_category_rules_p93_an_outdated_key_beside_a_side_that_is_not_settled(name):
    """The side of other rules is enough: what stands beside it, a held listing, one
    with candidates or one that is not found, settles no formula with it."""
    one, other, _ = TWO_FORMULAS[name]
    marks = tuple(("edition_word", word) for word in (other[1],) if word)
    title = "Sevru Calm%s Cream" % (" New" if marks else "")
    held = _side("skincare", {"title": title, "formula": other[0]})
    several = {"key": "", "candidates": (CALM_KEY,), "formula": other[0]}
    none = {"key": "no key", "formula": other[0]}
    beside = [held] + [
        _side("skincare", {**given, "marks": marks}) for given in (several, none)
    ]
    assert [side.state for side in beside] == ["held", "candidates", "none"]
    wanted = "unverified formula_unknown"
    for version in ("sc0", ""):
        for key in (CALM_VARIANT, CALM_KEY):
            given = {"key": key, "key_version": version, "formula": one[0]}
            old = tuple(("edition_word", word) for word in (one[1],) if word)
            side = _side("skincare", {**given, "marks": old})
            for lone in beside:
                found = _both_ways("skincare", side, lone)
                assert found[1] == wanted, (name, lone.state, version, found)
    # beside a side of today a held one keeps its road
    if name != "one_id":
        today = _of_formulas("sc2", one)[0]
        found = _both_ways("skincare", today, held)
        assert found[1] == TWO_FORMULAS[name][2], (name, found)


# ---------------------------------------------------------------------------
# a shopper's own words (RED)
# ---------------------------------------------------------------------------

HALO_LIQUID = "makeup|nadira|halo-nim|foundation"
HALO_POWDER = "makeup|nadira|halo-nim|foundation_powder"
#: the name of another house, and a name of the house without one of the words
OTHER_HALOS = (
    "makeup|tavri|halo-nim|foundation",
    "makeup|nadira|halo|foundation",
)


def _ask(category, text):
    return _name("clean_reference")(_rules(category), text)


def _resolve(category, reference, products, variants=()):
    rules = _rules(category)
    return _name("resolve_reference")(rules, reference, products, variants)


def test_category_rules_f01_a_number_and_two_forms():
    asked = _ask("makeup", "want Nim Halo 145")
    assert (asked.brand_axis, tuple(asked.tokens)) == ("nadira", ("halo", "nim"))
    assert (tuple(asked.forms), asked.shade) == ((), "c:145")
    for products in ((HALO_LIQUID, HALO_POWDER), (HALO_POWDER, HALO_LIQUID)):
        answer = _resolve("makeup", asked, products + OTHER_HALOS)
        assert answer.state == "candidates"
        assert set(answer.product_keys) == {HALO_LIQUID, HALO_POWDER}


def test_category_rules_f02_the_form_named_in_arabic():
    want = "\u0623\u0631\u064a\u062f"
    liquid = "\u0627\u0644\u0633\u0627\u0626\u0644"
    asked = _ask("makeup", "%s Nim Halo 145 %s" % (want, liquid))
    assert tuple(asked.forms) == ("foundation",)
    assert tuple(asked.tokens) == ("halo", "nim")
    answer = _resolve("makeup", asked, (HALO_POWDER, HALO_LIQUID))
    assert answer.state == "product"
    assert tuple(answer.product_keys) == (HALO_LIQUID,)
    variants = tuple(HALO_LIQUID + "|c:%s|30ml|unread|retail" % n for n in (265, 145))
    answer = _resolve("makeup", asked, (HALO_POWDER, HALO_LIQUID), variants)
    assert answer.state == "variant"
    assert tuple(answer.variant_keys) == (variants[1],)


def test_category_rules_f03_the_house_in_arabic_letters_and_digits():
    words = "\u0633\u064a\u0644 \u0667\u0667 Hill-Fen UV \u0665\u0660 \u0645\u0644"
    asked = _ask("skincare", words)
    assert asked.brand_axis == "cel77"
    assert tuple(asked.tokens) == ("fen", "hill", "uv")
    assert asked.size == "50ml"


def test_category_rules_f04_a_sum_of_money_is_no_part_of_the_words():
    words = (
        "SPF50+\u060c \u0665\u0660 \u0645\u0644\u060c \u0645\u0639 "
        "\u0627\u0644\u062a\u0648\u0635\u064a\u0644 "
        "\u0669\u066b\u0665\u0660\u0660 \u062f.\u0628"
    )
    asked = _ask("skincare", words)
    assert (asked.spf, asked.size) == ("spf50+", "50ml")
    assert (asked.shade, asked.strength) == ("unread", "unread")
    assert tuple(asked.tokens) == ()


def test_category_rules_f05_a_line_name_with_three_products():
    products = (
        "skincare|sevru|270-clear-halvane-sunveil|sunscreen_fluid",
        "skincare|sevru|270-halvane-shine-sunveil|sunscreen_fluid",
        "skincare|sevru|270-halvane-shine-sunveil|sunscreen_gel_cream",
    )
    asked = _ask("skincare", "Halvane Sunveil 270")
    answer = _resolve("skincare", asked, products)
    assert answer.state == "candidates"
    assert set(answer.product_keys) == set(products)


def test_category_rules_f06_a_strength_picks_the_variant():
    product = "skincare|durnvel|ureatarn|lotion"
    variants = tuple(
        product + "|240ml|urea_%dpct|unread|none|retail" % n for n in (10, 5)
    )
    asked = _ask("skincare", "Durnvel UreaTarn 5% 240ml")
    assert (asked.brand_axis, asked.strength) == ("durnvel", "urea_5pct")
    answer = _resolve("skincare", asked, (product,), variants)
    assert answer.state == "variant"
    assert tuple(answer.variant_keys) == (variants[1],)
    for text, product, tails in (
        ("Sevru Calm 50ml", CALM_KEY, ("100ml|unread|unread", "50ml|unread|unread")),
        (
            "Sevru Aqua SPF50",
            "skincare|sevru|aqua|sunscreen",
            ("50ml|unread|spf30", "50ml|unread|spf50"),
        ),
    ):
        variants = tuple("%s|%s|none|retail" % (product, tail) for tail in tails)
        answer = _resolve("skincare", _ask("skincare", text), (product,), variants)
        assert answer.state == "variant", text
        assert tuple(answer.variant_keys) == (variants[1],), text


def test_category_rules_f07_nothing_fits():
    asked = _ask("makeup", "want Nim Halo 145")
    others = (HALO_LIQUID + "|c:265|30ml|unread|retail",)
    for products, variants in ((OTHER_HALOS, ()), ((HALO_LIQUID,), others)):
        answer = _resolve("makeup", asked, products, variants)
        found = (answer.state, answer.product_keys, answer.variant_keys)
        assert found == ("none", (), ()), products


def test_category_rules_f08_words_that_name_no_product_fit_none():
    """No house, no word of a name and no form: one product handed in is no answer."""
    odd = "\u062d\u0644\u0648"
    for text in ("", "looking for", odd, "50ml"):
        asked, words = _ask("skincare", text), ("#" + odd,) if text == odd else ()
        assert (asked.brand_axis, asked.tokens, asked.forms) == ("", words, ()), text
        answer = _resolve("skincare", asked, (CALM_KEY,), (CALM_VARIANT,))
        assert answer.state == "none", text


def test_category_rules_f09_a_word_with_two_forms_and_a_word_like_a_code():
    asked = _ask("makeup", "Nadira Halo Powder")
    assert tuple(asked.forms) == ("foundation_powder", "powder")
    assert asked.tokens == ("halo",)
    asked = _ask("skincare", "Sevru Calm B5")
    assert (asked.shade, asked.tokens) == ("unread", ("b5", "calm"))


def test_category_rules_f10_a_shade_that_is_not_clear_is_no_other_shade():
    """The number and its letters stay in the words, so the one variant is no answer."""
    others = (HALO_LIQUID + "|c:385|30ml|unread|retail",)
    for text in ("Nim Halo Foundation 12 W", "Nim Halo Foundation in 12 C"):
        asked = _ask("makeup", text)
        answer = _resolve("makeup", asked, (HALO_LIQUID,), others)
        assert (answer.state, answer.variant_keys) == ("none", ()), answer
        assert "12" in asked.tokens, text


def test_category_rules_f11_a_part_of_a_number_is_no_shade():
    """The text "1,1" is not the shade 1, and "1,5" is not the shade 5."""
    stored = (HALO_LIQUID + "|c:1|30ml|unread|retail",)
    asked = _ask("makeup", "Nim Halo 1")
    answer = _resolve("makeup", asked, (HALO_LIQUID,), stored)
    assert (asked.shade, answer.state) == ("c:1", "variant")
    halo = "Nim Halo Foundation "
    for text in ("Nim Halo 1,1", halo + "1,5", halo + "- 1,1"):
        asked = _ask("makeup", text)
        answer = _resolve("makeup", asked, (HALO_LIQUID,), stored)
        found = (asked.shade, answer.state, answer.variant_keys)
        assert found == ("unread", "none", ()), text


def test_category_rules_f12_a_number_that_is_not_read_fits_nothing():
    """No part of such a number is a shade, an SPF, a size or a strength, and the one
    variant that is stored is no answer."""
    halo = HALO_LIQUID + "|c:%s|30ml|unread|retail"
    for text in ("Nim Halo .5", "Nim Halo 1-1", "Nim Halo 1/1", "Nim Halo 5-10 BD"):
        asked = _ask("makeup", text)
        stored = tuple(halo % code for code in ("1", "5", "10"))
        answer = _resolve("makeup", asked, (HALO_LIQUID,), stored)
        assert (asked.shade, answer.state) == ("unread", "none"), text
    axes = ("size", "spf", "strength")
    for tail in ("30/50ml", "SPF30/50", "SPF50+/30", "urea 5-10%"):
        asked = _ask("skincare", "Sevru Calm Cream " + tail)
        assert [getattr(asked, axis) for axis in axes] == ["unread"] * 3, tail
        answer = _resolve("skincare", asked, (CALM_KEY,), (CALM_VARIANT,))
        assert answer.state == "none", tail


def test_category_rules_f13_a_number_that_is_lost_names_no_product():
    """The one product that is stored has the house, the word and the form."""
    halo = "Nim Halo Foundation "
    for category, text, product in (
        ("makeup", halo + "265 1,5", HALO_LIQUID),
        ("makeup", halo + "in N12 ABC5", HALO_LIQUID),
        ("makeup", halo + "1\u20445", HALO_LIQUID),
        ("skincare", "Sevru Calm Cream 50ml x2", CALM_KEY),
        ("skincare", "Sevru Calm Cream 7 oz", CALM_KEY),
        ("skincare", "Sevru Calm Cream SPF30 SPF50", CALM_KEY),
        ("skincare", "Sevru Calm Cream 30.0000001ml", CALM_KEY),
    ):
        asked = _ask(category, text)
        answer = _resolve(category, asked, (product,))
        assert (answer.state, answer.product_keys) == ("none", ()), text
    for text in ("Nim Halo 1--50 BD", "Nim Halo 5N-10 BD", "Nim Halo 1&50 BD"):
        asked = _ask("makeup", text)
        assert asked.shade == "unread", text
        assert _resolve("makeup", asked, (HALO_LIQUID,)).state == "none", text
    # a sum that stands alone leaves, a size and an SPF behind a sign are read
    asked = _ask("skincare", "Sevru Calm Cream SPF50+,50ml, 9.500 BD")
    assert (asked.size, asked.spf, asked.tokens) == ("50ml", "spf50+", ("calm",))
    assert _resolve("skincare", asked, (CALM_KEY,)).state == "product"


def test_category_rules_f14_a_claim_or_a_strength_picks_its_product():
    """Hours, a number with D and a strength of makeup are words of the name."""
    halo = "makeup|nadira|%s-halo-nim|%s"
    for text, form, words in (
        ("Nim Halo Mascara 24H", "mascara", ("30h", "24h")),
        ("Nim Halo Mascara 24 Hours", "mascara", ("30h", "24h")),
        ("Nim Halo 24H", "mascara", ("30h", "24h")),
        ("Nim Halo Mascara 3D", "mascara", ("4d", "3d")),
        ("Nim Halo Foundation Niacinamide 2%", "foundation", ("4pct", "2pct")),
        ("Nim Halo Niacinamide 2%", "foundation", ("4pct", "2pct")),
    ):
        more = "niacinamide-" if "pct" in words[0] else ""
        products = tuple(halo % (more + word, form) for word in words)
        answer = _resolve("makeup", _ask("makeup", text), products)
        assert (answer.state, answer.product_keys) == ("product", products[1:]), text
    urea = "skincare|sevru|urea|lotion"
    for category, text, product in (
        ("skincare", "Sevru Urea 5% Sale Lotion", urea),
        ("skincare", "Sevru Urea Lotion 5% Sale", urea),
        ("skincare", "Sevru Urea Lotion &AMP;#10106;", urea),
        ("makeup", "Nim Halo Foundation 265 \u277a", HALO_LIQUID),
        ("makeup", "Nim Halo Foundation - 265 \u277a", HALO_LIQUID),
        ("makeup", "Nim Halo Foundation 265-20% Off", HALO_LIQUID),
        ("makeup", "Nim Halo Foundation with free pouch 265", HALO_LIQUID),
    ):
        answer = _resolve(category, _ask(category, text), (product,))
        assert (answer.state, answer.product_keys) == ("none", ()), text
    asked = _ask("skincare", "Sevru Urea Lotion - 20% Off")
    assert _resolve("skincare", asked, (urea,)).state == "product"
    # a sum of money says nothing about the product
    for text in ("Sevru Calm Cream 9 BD", "Sevru Calm Cream 12 BD"):
        asked = _ask("skincare", text)
        assert (asked.tokens, asked.shade) == (("calm",), "unread"), text
        assert _resolve("skincare", asked, (CALM_KEY,)).state == "product", text


def test_category_rules_f15_a_currency_word_between_two_numbers():
    """The text "15 BD 10" is the shade 15 at ten dinars, or the shade 10 at 15."""
    stored = tuple(HALO_LIQUID + "|c:%s|30ml|unread|retail" % n for n in ("10", "15"))
    for text in (
        "Nim Halo 15 BD 10",
        "Nim Halo Foundation 15 BD 10",
        "Nim Halo 15 BD10",
        "Nim Halo Foundation 15 BHD/10",
        "Nim Halo 15 BD 10%",
        "Nim Halo 15 BD: 10",
        "Nim Halo 15 BD + 10",
        "Nim Halo 15 BD | 10",
        "Nim Halo 15 BD, 10",
        "Nim Halo 15 BD = 10",
        "Nim Halo 15 BD - 10",
        "Nim Halo 15 BD (10)",
        "Nim Halo Foundation 15 BD _ #10",
    ):
        answer = _resolve("makeup", _ask("makeup", text), (HALO_LIQUID,), stored)
        assert (answer.state, answer.variant_keys) == ("none", ()), text
    asked = _ask("skincare", "Sevru Calm Cream SPF 30 BD 9")
    assert asked.spf in ("unread", "spf30")
    assert _resolve("skincare", asked, (CALM_KEY,)).state == "none"
    # a size behind the word is a size, and one number beside it is the sum
    cream = "Sevru Calm Cream "
    for tail in ("9 BD 50 ml", "BD 9 50ml", "9 BD | 50 ml", "50ml 9 BD - 20% Off"):
        asked = _ask("skincare", cream + tail)
        assert (asked.tokens, asked.size) == (("calm",), "50ml"), tail
    asked = _ask("makeup", "Nim Halo 15, BD 10")
    assert asked.shade == "c:15"
    answer = _resolve("makeup", asked, (HALO_LIQUID,), stored)
    assert (answer.state, answer.variant_keys) == ("variant", stored[1:])


#: a shopper types one word of a form phrase that is one word of the stored name
ONE_WORD_OF_A_PHRASE = (
    ("makeup", "Nadira Aura Pencil", "makeup|nadira|aura-eye_pencil|eyeliner"),
    ("makeup", "Nadira Aura Lacquer", "makeup|nadira|aura-nail_lacquer|nail_polish"),
    ("skincare", "Sevru Aura Remover", "skincare|sevru|aura-makeup_remover|cleanser"),
    ("skincare", "Sevru Aura Pimple", "skincare|sevru|aura-pimple_patch|spot_patch"),
    ("skincare", "Sevru Aura Milk", "skincare|sevru|aura-body_milk|body_lotion"),
    (
        "skincare",
        "Sevru Aura Wash",
        "skincare|sevru|area:face-aura-face_wash|cleanser",
    ),
    (
        "skincare",
        "Sevru Aura Foaming",
        "skincare|sevru|aura-foaming_cleanser|cleanser_foam",
    ),
)


def test_category_rules_f16_one_word_of_a_phrase_is_a_question():
    """ "Pencil" is less than "eye pencil": she is asked about the product, and it is
    neither picked nor passed over. A word that no phrase has fits nothing."""
    for category, text, product in ONE_WORD_OF_A_PHRASE:
        answer = _resolve(category, _ask(category, text), (product,))
        found = (answer.state, answer.product_keys)
        assert found == ("candidates", (product,)), (text, found)
    asked = _ask("makeup", "Nadira Aura Brush")
    product = "makeup|nadira|aura-eye_pencil|eyeliner"
    assert _resolve("makeup", asked, (product,)).state == "none"


def test_category_rules_f17_a_word_behind_a_number_that_nobody_knows():
    """In the middle of a title such a word holds. Of her words it stays a word, so that
    the plain product is not her answer."""
    product = "makeup|nadira|halo|foundation"
    stored = (product + "|c:265|30ml|unread|retail",)
    asked = _ask("makeup", "Nadira Halo Foundation 265 Velvet")
    assert "velvet" in asked.tokens, asked.tokens
    assert _resolve("makeup", asked, (product,), stored).state == "none"
    asked = _ask("makeup", "Nadira Halo Foundation 265")
    assert _resolve("makeup", asked, (product,), stored).state == "variant"


def test_category_rules_f18_a_variant_is_picked_when_it_says_all_that_she_does():
    """A refill, a mini or a travel size is no answer to plain words, nor is a variant
    without the mark or the shade's name that she typed: she is asked."""
    calm = CALM_KEY + "|50ml|unread|unread|none|%s"
    aqua = "skincare|sevru|aqua|sunscreen"
    halo = "makeup|nadira|halo|foundation"
    marked = "Sevru Aqua Sunscreen SPF50 PA++++ 50ml"
    for category, text, product, variant, state in (
        ("skincare", CALM["title"], CALM_KEY, calm % "refill", "candidates"),
        ("skincare", CALM["title"], CALM_KEY, calm % "mini", "candidates"),
        ("skincare", CALM["title"], CALM_KEY, calm % "travel", "candidates"),
        ("skincare", CALM["title"], CALM_KEY, calm % "retail", "variant"),
        (
            "skincare",
            marked,
            aqua,
            aqua + "|50ml|unread|spf50|none|retail",
            "candidates",
        ),
        (
            "skincare",
            marked,
            aqua,
            aqua + "|50ml|unread|spf50:pa++++|none|retail",
            "variant",
        ),
        (
            "makeup",
            "Nadira Halo Foundation 265 Warm Beige",
            halo,
            halo + "|c:265|30ml|unread|retail",
            "candidates",
        ),
    ):
        answer = _resolve(category, _ask(category, text), (product,), (variant,))
        keys = (variant,) if state == "variant" else ()
        found = (answer.state, answer.product_keys, answer.variant_keys)
        assert found == (state, (product,), keys), (text, found)


def test_category_rules_f19_an_spf_she_types_for_a_form_without_one():
    """No serum of the rules has an SPF: she is asked, with no variant handed in too."""
    product = "skincare|sevru|calm|serum"
    asked = _ask("skincare", "Sevru Calm Serum SPF50 30ml")
    answer = _resolve("skincare", asked, (product,))
    assert (answer.state, answer.product_keys) == ("candidates", (product,)), answer
    asked = _ask("skincare", "Sevru Calm Serum 30ml")
    assert _resolve("skincare", asked, (product,)).state == "product"


HALO_LIPSTICK = "makeup|nadira|halo|lipstick"
VELVET_LIPSTICK = "makeup|nadira|velvet|lipstick"
#: the products and the variants that are stored: the shades of two lipsticks
LIPSTICKS = (HALO_LIPSTICK, VELVET_LIPSTICK)
LIPSTICK_SHADES = tuple(
    HALO_LIPSTICK + "|n:%s|unread|unread|retail" % name
    for name in ("fall-in-love", "rosal", "love")
) + (VELVET_LIPSTICK + "|n:dune-rose|3.5g|unread|retail",)


def _lipstick_asked(text, variants=LIPSTICK_SHADES):
    answer = _resolve("makeup", _ask("makeup", text), LIPSTICKS, variants)
    return answer.state, answer.product_keys, answer.variant_keys


def test_category_rules_f80_the_name_of_a_shade_typed_without_its_sign():
    """Her words are the name and the shade of a stored variant: she is asked about the
    product. No variant is picked."""
    for text, product in (
        ("Nadira Halo Lipstick Fall in Love", HALO_LIPSTICK),
        ("Halo Lipstick Fall in Love", HALO_LIPSTICK),
        ("Nadira Halo Lipstick Rosal", HALO_LIPSTICK),
        ("Nadira Halo Rosal Lipstick", HALO_LIPSTICK),
        ("Nadira Velvet Lipstick Dune Rose", VELVET_LIPSTICK),
        ("Nadira Velvet Lipstick Dune Rose 3.5 g", VELVET_LIPSTICK),
    ):
        found = _lipstick_asked(text)
        assert found == ("candidates", (product,), ()), (text, found)
    # two houses have it: both are named
    other = "makeup|tavri|halo|lipstick"
    variants = LIPSTICK_SHADES + (other + "|n:rosal|unread|unread|retail",)
    asked = _ask("makeup", "Halo Lipstick Rosal")
    answer = _resolve("makeup", asked, (*LIPSTICKS, other), variants)
    found = (answer.state, set(answer.product_keys))
    assert found == ("candidates", {HALO_LIPSTICK, other}), found
    # a product that is not handed in is named by no variant
    for products, wanted in (
        ((other,), ("candidates", (other,), ())),
        ((VELVET_LIPSTICK,), ("none", (), ())),
        ((), ("none", (), ())),
    ):
        for kind in (tuple, iter):
            answer = _resolve("makeup", asked, kind(products), variants)
            found = (answer.state, answer.product_keys, answer.variant_keys)
            assert found == wanted, (products, kind, found)


def test_category_rules_f81_words_that_are_not_the_stored_name_and_shade():
    """Another shade, a word more, the words of the shade in another order or apart, a
    size of another variant, a number with no name: nothing fits. Without the variants
    nobody knows the shade."""
    for text in (
        "Nadira Halo Lipstick Toffee",
        "Nadira Halo Lipstick Rosal Refill",
        "Nadira Halo Lipstick Rosal Night",
        "Nadira Halo Lipstick Dune Rose",
        "Nadira Velvet Lipstick Rose Dune",
        "Nadira Velvet Lipstick Dune Rose 7 g",
        "Nadira Halo Fall Lipstick in Love",
        "Tavri Halo Lipstick Rosal",
        "Nadira Halo Mascara Rosal",
        "Nadira Lipstick Rosal",
    ):
        found = _lipstick_asked(text)
        assert found == ("none", (), ()), (text, found)
    found = _lipstick_asked("Nadira Halo Lipstick Rosal", ())
    assert found == ("none", (), ()), found
    coded = (HALO_LIPSTICK + "|c:265:rosal|unread|unread|retail",)
    found = _lipstick_asked("Nadira Halo Lipstick Rosal", coded)
    assert found == ("none", (), ()), found


def test_category_rules_f82_a_shade_behind_its_sign_is_picked_as_before():
    for text, name in (
        ("Nadira Halo Lipstick in Love", "love"),
        ("Nadira Halo Lipstick - Fall in Love", "fall-in-love"),
        ("Halo Lipstick - Rosal", "rosal"),
    ):
        wanted = HALO_LIPSTICK + "|n:%s|unread|unread|retail" % name
        found = _lipstick_asked(text)
        assert found == ("variant", (HALO_LIPSTICK,), (wanted,)), (text, found)


def test_category_rules_f83_the_word_plus_beside_its_sign():
    """ "Calm Plus" may be the stored "calm+", and "Calm+" the stored "calm plus": she
    is asked, and neither is picked. Another word fits nothing."""
    for text, name, state in (
        ("Sevru Calm Plus Cream 50ml", "calm+", "candidates"),
        ("Sevru Calm+ Cream 50ml", "calm-plus", "candidates"),
        ("Sevru Calm+ Cream 50ml", "calm+", "product"),
        ("Sevru Calm Plus Cream 50ml", "calm-plus", "product"),
        ("Sevru Calm Pro Cream 50ml", "calm+", "none"),
        ("Sevru Calm Pro Cream 50ml", "calm-plus", "none"),
    ):
        product = "skincare|sevru|%s|cream" % name
        answer = _resolve("skincare", _ask("skincare", text), (product,))
        found = (answer.state, answer.product_keys)
        keys = () if state == "none" else (product,)
        assert found == (state, keys), (text, name, found)


def test_category_rules_f84_words_over_the_bound_are_not_read():
    """A text of the longest length is read in a time that has a bound. One with a sign
    more is answered as a value that is no text: no product fits."""
    most, clean = _name("MOST_SIGNS"), _name("clean_reference")
    for category in CATEGORIES:
        rules = _rules(category)
        unread = clean(rules, 5)
        for name, make in LONG_TEXTS.items():
            started = time.perf_counter()
            clean(rules, make(most))
            spent = time.perf_counter() - started
            assert spent < LONG_TEXT_SECONDS, (category, name, spent)
            assert clean(rules, make(most + 1)) == unread, (category, name)
        for odd in (_Raising(), _nested(), [_Raising()], b"Sevru", None):
            assert clean(rules, odd) == unread, category
    words = "Sevru Calm Cream 50ml"
    plain = _ask("skincare", words)
    assert _ask("skincare", words.ljust(most)) == plain
    assert _resolve("skincare", plain, (CALM_KEY,)).state == "product"
    longer = _ask("skincare", words.ljust(most + 1))
    assert _resolve("skincare", longer, (CALM_KEY,)).state == "none"


# ---------------------------------------------------------------------------
# the names other modules build on (RED)
# ---------------------------------------------------------------------------


def _plain_signature(thing):
    """The parameters with their defaults, without a type."""
    signature = inspect.signature(thing)
    empty = inspect.Parameter.empty
    bare = [p.replace(annotation=empty) for p in signature.parameters.values()]
    return str(inspect.Signature(bare))


def test_category_rules_x01_the_names_and_their_parameters():
    names = tuple(SIGNATURES) + CLASSES + HOLD_NAMES + ("MOST_LISTINGS", "NAMES_OPEN")
    names += ("MOST_SIGNS", "MOST_SHADES")
    apart = {*names} ^ {*_name("__all__")}
    assert not apart, sorted(apart)
    assert len(names) == len(_name("__all__"))
    for name, wanted in {**SIGNATURES, **MADE_BY_CALLERS}.items():
        assert _plain_signature(_name(name)) == wanted, name
    for name in CLASSES:
        made = _name(name)
        assert dataclasses.is_dataclass(made), name
        assert made.__dataclass_params__.frozen, "%s can be changed" % name


def test_category_rules_x04_the_two_bounds_of_what_is_read():
    """A shop's page builds on them: a longer text and a longer list hold."""
    assert (_name("MOST_SIGNS"), _name("MOST_SHADES")) == (1000, 100)


def test_category_rules_x02_the_hold_words():
    assert _name("KIND_HOLDS") == KIND_HOLDS
    assert _name("LISTING_HOLDS") == LISTING_HOLDS
    assert len(LISTING_HOLDS) == 15
    assert _name("BRAND_HOLD") == BRAND_HOLD
    assert _name("GROUP_HOLDS") == GROUP_HOLDS


def test_category_rules_x03_every_word_of_a_hold_has_its_public_place():
    """A caller that reads the public words sees every hold of a listing: "set", for a
    gift and for a sum of two sizes, stands among those of the kind. A word that stood
    in none of them would hold nothing, for the reading leaves it out."""
    assert _pkg()
    tree, words, names = _package_trees()["readers.py"], set(), set()
    for node in ast.walk(tree):
        found = ()
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            held = getattr(node.func.value, "attr", "") == "holds"
            found = node.args if held and node.func.attr in ("add", "update") else ()
        elif isinstance(node, ast.FunctionDef) and node.name == "_hold_for":
            found = [one.value for one in ast.walk(node) if isinstance(one, ast.Return)]
        elif (
            isinstance(node, ast.AugAssign) and getattr(node.target, "id", "") == "more"
        ):
            found = (node.value,)
        elif isinstance(node, ast.Tuple) and len(node.elts) == 2:
            is_held = getattr(node.elts[0], "value", "") == "held"
            found = node.elts[1:] if is_held else ()
        for one in found:
            names.update([one.id] if isinstance(one, ast.Name) else [])
            words.update(x.value for x in ast.walk(one) if isinstance(x, ast.Constant))
    assert names == {"kind", "BRAND_HOLD"}, names
    public = {*_name("KIND_HOLDS"), *_name("LISTING_HOLDS"), _name("BRAND_HOLD")}
    assert words <= public, words - public
    assert public - words <= {*KIND_HOLDS, BRAND_HOLD}, public - words
    for tail in (" + Free Pouch", " + 30ml"):
        reading = _read("skincare", {"title": CALM["title"] + tail})
        assert (reading.hold, reading.hold in KIND_HOLDS) == ("set", True), tail


# ---------------------------------------------------------------------------
# no word of a listing is lost (RED)
# ---------------------------------------------------------------------------


def _care(name, form="cream", size="50ml", spf="unread", pack="retail"):
    axes = (size, "unread", spf, "none", pack)
    return "|".join(("skincare", "sevru", name, form, *axes))


def _paint(name, form="foundation", shade="c:265", size="30ml", spf=None, pack=None):
    spf = spf or (
        "none" if form in ("mascara", "blush", "brow", "multi_pan") else "unread"
    )
    return "|".join(
        ("makeup", "nadira", name, form, shade, size, spf, pack or "retail")
    )


HALO = "Nadira Halo Foundation 30ml"
SUBSET, LOOSE = "unverified subset", "unverified names_not_settled"
#: two products by their names: same_product and exact_offer
TWO_NAMES = (OTHER_NAMES[0], OTHER_NAMES[4])
UNREAD, HELD = "unverified axis_unread", "unverified held"
ONE, PROVEN = "same one_key", "proven all_axes_equal"


def _option(text):
    return {"title": HALO, "option_text": text}


#: two listings, the key of each or the word that holds it, and the answers of
#: same_product and exact_offer
WORD_PAIRS = {
    "a_plus": (
        ("Sevru Calm+ Cream 50ml", "Sevru Calm Cream 50ml"),
        (_care("calm+"), _care("calm")),
        (SUBSET, SUBSET),
    ),
    "a_plus_on_a_number": (
        ("Sevru Calm B5+ Balm 40ml", "Sevru Calm B5 Balm 40ml"),
        (_care("b5+-calm", "balm", "40ml"), _care("b5-calm", "balm", "40ml")),
        (SUBSET, SUBSET),
    ),
    "a_plus_on_the_form": (
        ("Sevru Calm Cream+ 50ml", "Sevru Calm Cream 50ml"),
        (_care("calm-cream+"), _care("calm")),
        (SUBSET, SUBSET),
    ),
    "a_plus_on_the_sun_word": (
        ("Sevru Calm Sunscreen+ SPF50 50ml", "Sevru Calm Sunscreen SPF50 50ml"),
        (
            _care("calm-sunscreen+", "sunscreen", spf="spf50"),
            _care("calm", "sunscreen", spf="spf50"),
        ),
        (SUBSET, SUBSET),
    ),
    "a_plus_on_the_house": (
        ("Sevru+ Calm Cream 50ml", "Sevru Calm Cream 50ml"),
        (_care("calm-sevru+"), _care("calm")),
        (SUBSET, SUBSET),
    ),
    "a_plus_between_two_words": (
        ("Sevru Oak + Clover Cream 50ml", "Sevru Oak Clover Cream 50ml"),
        (_care("clover-oak"),) * 2,
        (ONE, PROVEN),
    ),
    "a_plus_that_joins": (
        ("Sevru Calm+Rich Cream 50ml", "Sevru Calm Rich Cream 50ml"),
        (_care("calm+-rich"), _care("calm-rich")),
        (SUBSET, SUBSET),
    ),
    "a_plus_and_the_word": (
        ("Sevru Calm+ Cream 50ml", "Sevru Calm Plus Cream 50ml"),
        (_care("calm+"), _care("calm-plus")),
        (LOOSE, LOOSE),
    ),
    "deluxe": (
        ("Sevru Calm Deluxe Cream 50ml", "Sevru Calm Cream 50ml"),
        (_care("calm-deluxe"), _care("calm")),
        (SUBSET, SUBSET),
    ),
    "travel": (
        ("Sevru Calm Travel Cream 50ml", "Sevru Calm Cream 50ml"),
        (_care("calm-travel"), _care("calm")),
        (SUBSET, SUBSET),
    ),
    "a_travel_size": (
        ("Sevru Calm Cream Travel Size 20ml", "Sevru Calm Cream 20ml"),
        (_care("calm", size="20ml", pack="travel"), _care("calm", size="20ml")),
        (ONE, UNREAD),
    ),
    "a_mini_of_one_size": (
        ("Sevru Calm Cream Mini 20ml", "Sevru Calm Cream 20ml"),
        (_care("calm", size="20ml", pack="mini"), _care("calm", size="20ml")),
        (ONE, UNREAD),
    ),
    "a_finish_beside_a_code": (
        (_option("265 Matte"), _option("265 Dewy")),
        (_paint("halo-matte"), _paint("dewy-halo")),
        (LOOSE, LOOSE),
    ),
    "a_finish_in_the_field": (
        (
            {"title": HALO, "shade_text": "265 Matte"},
            {"title": HALO, "shade_text": "265 Dewy"},
        ),
        (_paint("halo-matte"), _paint("dewy-halo")),
        (LOOSE, LOOSE),
    ),
    "a_mark_beside_a_code": (
        (_option("265 Plus"), _option("265")),
        (_paint("halo-plus"), _paint("halo")),
        (SUBSET, SUBSET),
    ),
    "an_edition_beside_a_code": (
        (_option("265 Original"), _option("265 New Formula")),
        (_paint("halo-original"), _paint("formula-halo-new")),
        ("unverified edition_words_only",) * 2,
    ),
    "a_shade_name_beside_a_code": (
        (_option("265 Warm Beige"), _option("265")),
        (_paint("halo", shade="c:265:warm-beige"), _paint("halo")),
        (ONE, UNREAD),
    ),
    "two_names_beside_one_code": (
        (_option("265 Rosal"), _option("265 Varnel")),
        (_paint("halo", shade="c:265:rosal"), _paint("halo", shade="c:265:varnel")),
        (ONE, "rejected_wrong_shade shade_differs"),
    ),
    "words_behind_a_code": (
        (
            "Nadira Halo Foundation 265 Velvet 30ml",
            "Nadira Halo Foundation 265 Silk 30ml",
        ),
        ("held shade_or_size_unclear",) * 2,
        (HELD, HELD),
    ),
    "the_face_and_none": (
        ("Sevru Calm Face Lotion 200ml", "Sevru Calm Lotion 200ml"),
        (_care("area:face-calm", "lotion", "200ml"), _care("calm", "lotion", "200ml")),
        (SUBSET, SUBSET),
    ),
    "the_face_and_the_hands": (
        (
            "Sevru Calm Face Lotion 200ml",
            {"title": "Sevru Calm Hand Lotion 200ml", "kind_text": "skincare"},
        ),
        (
            _care("area:face-calm", "lotion", "200ml"),
            _care("area:hand-calm", "lotion", "200ml"),
        ),
        ("different words_differ", "rejected_wrong_variant words_differ"),
    ),
    "a_foot_cream": (
        ("Sevru Calm Foot Cream 50ml", "Sevru Calm Body Cream 50ml"),
        (_care("area:foot-calm", "body_cream"), _care("calm", "body_cream")),
        (SUBSET, SUBSET),
    ),
    "a_face_wash": (
        ("Sevru Calm Face Wash 150ml", "Sevru Calm Cleanser 150ml"),
        (
            _care("area:face-calm-face_wash", "cleanser", "150ml", "none"),
            _care("calm", "cleanser", "150ml", "none"),
        ),
        (SUBSET, SUBSET),
    ),
    "a_foaming_cleanser": (
        ("Sevru Calm Foaming Cleanser 150ml", "Sevru Calm Foam Cleanser 150ml"),
        (
            _care("calm-foaming_cleanser", "cleanser_foam", "150ml", "none"),
            _care("calm", "cleanser_foam", "150ml", "none"),
        ),
        (SUBSET, SUBSET),
    ),
    "an_exfoliator": (
        ("Sevru Calm Exfoliator 100ml", "Sevru Calm Exfoliant 100ml"),
        (
            _care("calm-exfoliator", "exfoliant", "100ml", "none"),
            _care("calm", "exfoliant", "100ml", "none"),
        ),
        (SUBSET, SUBSET),
    ),
    "a_sunblock": (
        ("Sevru Calm Sun Block SPF50 50ml", "Sevru Calm Sunscreen SPF50 50ml"),
        (
            _care("calm-sunblock", "sunscreen", spf="spf50"),
            _care("calm", "sunscreen", spf="spf50"),
        ),
        (SUBSET, SUBSET),
    ),
    "a_liquid_foundation": (
        (
            "Nadira Halo Liquid Foundation 265 30ml",
            "Nadira Halo Foundation 265 30ml",
        ),
        (_paint("halo-liquid"), _paint("halo")),
        (SUBSET, SUBSET),
    ),
    "uv": (
        ("Sevru Hydra Cream UV SPF30 50ml", "Sevru Hydra Cream SPF30 50ml"),
        (_care("hydra-uv", spf="spf30"), _care("hydra", spf="spf30")),
        (SUBSET, SUBSET),
    ),
    "uv_at_another_place": (
        ("Sevru Hydra Cream UV SPF30 50ml", "Sevru Hydra UV Cream SPF30 50ml"),
        (_care("hydra-uv", spf="spf30"),) * 2,
        (ONE, PROVEN),
    ),
    "a_small_word": (
        ("Nadira Glow On Blush - Rosal", "Nadira Glow Blush - Rosal"),
        (
            _paint("glow-on", "blush", "n:rosal", "unread"),
            _paint("glow", "blush", "n:rosal", "unread"),
        ),
        (SUBSET, SUBSET),
    ),
    "a_word_of_two_letters": (
        ("Sevru HA Serum 30ml", "Sevru BA Serum 30ml"),
        (_care("ha", "serum", "30ml", "none"), _care("ba", "serum", "30ml", "none")),
        TWO_NAMES,
    ),
    "two_claims_and_one": (
        (
            "Sevru Alcohol Fragrance Free Cream 50ml",
            "Sevru Alcohol Free Fragrance Free Cream 50ml",
        ),
        (_care("alcohol-fragrance_free"), _care("alcohol_free-fragrance_free")),
        (LOOSE, LOOSE),
    ),
    "a_claim_on_one_side": (
        ("Sevru Calm Cream Fragrance Free 50ml", "Sevru Calm Cream 50ml"),
        (_care("calm-fragrance_free"), _care("calm")),
        (SUBSET, SUBSET),
    ),
    "a_claim_in_two_wordings": (
        (
            "Sevru Calm Cream Free From Parabens 50ml",
            "Sevru Calm Cream Paraben Free 50ml",
        ),
        (_care("calm-paraben_free"),) * 2,
        (ONE, PROVEN),
    ),
    "a_version": (
        ("Nadira Velvet Mascara V2 10ml", "Nadira Velvet Mascara 10ml"),
        (
            _paint("v2-velvet", "mascara", "unread", "10ml"),
            _paint("velvet", "mascara", "unread", "10ml"),
        ),
        (SUBSET, SUBSET),
    ),
    "a_version_in_words": (
        ("Sevru Calm Gen 2 Serum 30ml", "Sevru Calm 2nd Generation Serum 30ml"),
        (_care("calm-gen2", "serum", "30ml", "none"),) * 2,
        (ONE, PROVEN),
    ),
    "two_uva_grades": (
        (
            "Sevru Calm Sunscreen SPF50 PA+++ Broad Spectrum 50ml",
            "Sevru Calm Sunscreen SPF50 PA++++ 50ml",
        ),
        (
            _care("calm", "sunscreen", spf="spf50:pa+++:broad_spectrum"),
            _care("calm", "sunscreen", spf="spf50:pa++++"),
        ),
        (ONE, "rejected_wrong_variant axis_differs"),
    ),
    "a_uva_mark_on_one_side": (
        ("Sevru Calm Sunscreen SPF50 PA+++ 50ml", "Sevru Calm Sunscreen SPF50 50ml"),
        (
            _care("calm", "sunscreen", spf="spf50:pa+++"),
            _care("calm", "sunscreen", spf="spf50"),
        ),
        (ONE, UNREAD),
    ),
    "a_word_on_each_side": (
        ("Sevru Calm Day Cream 50ml", "Sevru Calm Night Cream 50ml"),
        (_care("calm-day"), _care("calm-night")),
        TWO_NAMES,
    ),
    # Arabic
    "arabic_hand_cream": (
        (
            "Sevru Calm \u0643\u0631\u064a\u0645 "
            "\u0627\u0644\u064a\u062f\u064a\u0646 50ml",
            "Sevru Calm Hand Cream 50ml",
        ),
        (_care("calm", "hand_cream"),) * 2,
        (ONE, PROVEN),
    ),
    "arabic_eye_cream": (
        (
            "Sevru Calm \u0643\u0631\u064a\u0645 \u0644\u0644\u0639\u064a\u0646 15ml",
            "Sevru Calm Eye Cream 15ml",
        ),
        (_care("calm", "eye_cream", "15ml", "none"),) * 2,
        (ONE, PROVEN),
    ),
    "arabic_makeup_remover": (
        (
            "Sevru Calm \u0645\u0632\u064a\u0644 \u0645\u0643\u064a\u0627\u062c 200ml",
            "Sevru Calm Face Wash 200ml",
        ),
        (
            _care("calm-makeup_remover", "cleanser", "200ml", "none"),
            _care("area:face-calm-face_wash", "cleanser", "200ml", "none"),
        ),
        (LOOSE, LOOSE),
    ),
    "arabic_brow_pencil": (
        (
            "Nadira Velvet \u0642\u0644\u0645 \u062d\u0648\u0627\u062c\u0628 - Rosal",
            "Nadira Velvet \u062c\u0644 \u062d\u0648\u0627\u062c\u0628 - Rosal",
        ),
        (
            _paint("pencil-velvet", "brow", "n:rosal", "unread"),
            _paint("gel-velvet", "brow", "n:rosal", "unread"),
        ),
        (LOOSE, LOOSE),
    ),
    "arabic_night": (
        (
            "Sevru Calm \u0643\u0631\u064a\u0645 \u0644\u064a\u0644\u064a Cream 50ml",
            "Sevru Calm Cream \u0643\u0631\u064a\u0645 50ml",
        ),
        (_care("calm-night"), _care("calm")),
        (SUBSET, SUBSET),
    ),
}


@pytest.mark.parametrize("name", tuple(WORD_PAIRS))
def test_category_rules_w01_two_listings_with_one_word_apart(name):
    texts, shown, wanted = WORD_PAIRS[name]
    category = "makeup" if "Nadira" in str(texts[0]) else "skincare"
    sides = []
    for given, key in zip(texts, shown):
        fields = given if isinstance(given, dict) else {"title": given}
        reading = _read(category, fields)
        got = _shown(reading)
        assert got == key or key[:5] == "held " and key[5:] in reading.holds, got
        sides.append(_name("side_of")(reading))
    answers = _answers(category, *sides)
    assert (answers[0], answers[4]) == wanted


#: one listing: its fields, and its key or one of the words that hold it
WORD_TITLES = {
    "deluxe_without_a_size": ("Sevru Calm Deluxe Cream", "held mini_no_size"),
    "a_mark_behind_a_code": (
        "Nadira Halo Foundation 265 Plus 30ml",
        "held shade_not_read",
    ),
    "radicals_are_a_gift": (
        "Sevru Calm Serum 30ml with Free Radical Shield",
        "held set",
    ),
    "a_gift": ("Sevru Calm Cream 50ml + Free Cleanser 30ml", "held set"),
    "plus_before_a_word": (
        "Sevru Day Cream SPF30 Plus Niacinamide 50ml",
        _care("day-niacinamide-plus", spf="spf30"),
    ),
    "a_plus_with_nothing_behind": (
        "Sevru Calm Cream + 50ml",
        "held shade_or_size_unclear",
    ),
    "a_plus_behind_a_size": ("Sevru Calm Cream 50ml+", "held shade_or_size_unclear"),
    "a_plus_behind_a_size_in_front": (
        "Sevru 50ml+ Calm Cream",
        "held shade_or_size_unclear",
    ),
    "a_plus_behind_a_shade": (
        "Nadira Halo Foundation 265+ 30ml",
        "held shade_or_size_unclear",
    ),
    "one_digit": ("Nadira Velvet Mascara 2 10ml", "held shade_or_size_unclear"),
    "two_digits": ("Nadira Velvet Mascara 12 10ml", "held shade_or_size_unclear"),
    "two_digits_with_a_label": (
        "Nadira Velvet Mascara No. 12 10ml",
        _paint("velvet", "mascara", "c:12", "10ml"),
    ),
    "one_digit_of_a_foundation": (
        "Nadira Velvet Foundation 5 30ml",
        "held shade_or_size_unclear",
    ),
    "a_version_beside_a_shade": (
        "Nadira Velvet Mascara V2 265 10ml",
        "held shade_or_size_unclear",
    ),
    "a_price_as_the_shade": (
        "Nadira Velvet Foundation 30ml - 15 BHD",
        "held shade_not_read",
    ),
    "a_price_beside_a_shade": (
        "Nadira Velvet Blush 110C 5 g - 12 BHD",
        "held shade_not_read",
    ),
    "a_mark_behind_a_second_number": (
        {
            "title": "Nadira Velvet Lipstick SPF|50 plus 5g / 0.18 oz",
            "shade_text": "265",
        },
        "held shade_not_read",
    ),
    "a_price_on_a_mascara": (
        "Nadira Velvet Mascara 8 ml - Ivory BD",
        "held shade_not_read",
    ),
    "a_price_behind_its_word": (
        "Nadira Velvet Foundation 30ml - BD 15",
        "held shade_not_read",
    ),
    "the_area_of_an_eye_form": (
        "Nadira Eye Repair Mascara 8ml",
        _paint("eye-repair", "mascara", "unread", "8ml"),
    ),
    "a_shade_name_of_known_words": (
        "Nadira Velvet Foundation 265 Warm Beige 30ml",
        _paint("velvet", shade="c:265:warm-beige"),
    ),
    "a_shade_name_behind_a_sign": (
        "Nadira Velvet Foundation 30ml - 265 Rosal",
        _paint("velvet", shade="c:265:rosal"),
    ),
    "two_areas": ("Sevru Calm Face and Body Lotion 200ml", "held form_unknown"),
    "an_area_far_from_the_form": ("Sevru Body Calm Cream 200ml", "held form_unknown"),
    "no_area": (
        "Sevru Calm Sunscreen SPF50 50ml",
        _care("calm", "sunscreen", spf="spf50"),
    ),
    "the_area_of_the_form_again": (
        "Sevru Hand Care Hand Cream 50ml",
        _care("care-hand", "hand_cream"),
    ),
    "one_claim_word_twice": (
        "Sevru Talc Free Mica Free Cream 50ml",
        "held shade_or_size_unclear",
    ),
    "not_tinted": (
        "Sevru Calm Non-Tinted Face Sunscreen SPF50 50ml",
        "held form_unknown",
    ),
    "a_mark_without_an_spf": ("Sevru Calm Cream PA+++ 50ml", "held spf_not_read"),
    "two_grades": (
        "Sevru Calm Sunscreen SPF50 PA+++ PA++++ 50ml",
        "held spf_not_read",
    ),
    "a_mark_on_a_serum": ("Sevru Calm Serum PA+++ 30ml", "held spf_unexpected"),
    "two_packs": ("Sevru Calm Cream Refill Mini 20ml", "held shade_or_size_unclear"),
    "mascara_duo": ("Nadira Velvet Mascara Duo 8ml", "held multi_pack"),
    "eyeshadow_duo": (
        "Nadira Velvet Eyeshadow Duo",
        _paint("duo-eyeshadow-velvet", "multi_pan", "unread", "unread"),
    ),
    "testers": ("Sevru Calm Cream Testers 50ml", "held tester"),
    "sets": ("Sevru Calm Cream Sets 50ml", "held set"),
    "an_spf_field_with_a_word": (
        {"title": CALM["title"], "spf_text": "50 Tinted"},
        "held shade_or_size_unclear",
    ),
    "an_spf_field_in_words": (
        {"title": "Sevru Calm Sunscreen 50ml", "spf_text": "thirty"},
        "held shade_or_size_unclear",
    ),
    "a_unit_that_is_none": (
        {"title": CALM["title"], "size_value": 50, "size_unit": "jars"},
        "held shade_or_size_unclear",
    ),
    "a_uva_mark_in_the_field": (
        {"title": CALM["title"], "spf_text": "50+/PA+++"},
        _care("calm", spf="spf50+:pa+++"),
    ),
    # Arabic
    "arabic_sunscreen_for_the_face": (
        "Sevru Calm \u0643\u0631\u064a\u0645 \u0648\u0627\u0642\u064a "
        "\u0627\u0644\u0634\u0645\u0633 \u0644\u0644\u0648\u062c\u0647 SPF50 50ml",
        _care("area:face-calm", "sunscreen_cream", spf="spf50"),
    ),
    "arabic_sunscreen": (
        "Sevru Calm \u0643\u0631\u064a\u0645 \u0648\u0627\u0642\u064a "
        "\u0627\u0644\u0634\u0645\u0633 SPF50 50ml",
        _care("calm", "sunscreen_cream", spf="spf50"),
    ),
    "arabic_sunscreen_without_an_spf": (
        "Sevru Calm \u0643\u0631\u064a\u0645 \u0648\u0627\u0642\u064a "
        "\u0627\u0644\u0634\u0645\u0633 50ml",
        "held spf_not_read",
    ),
    "arabic_hours": (
        "Nadira Velvet Foundation 30ml \u062b\u0628\u0627\u062a 24 "
        "\u0633\u0627\u0639\u0629",
        "held arabic_unmapped",
    ),
    "arabic_hours_alone": (
        "Nadira Velvet Mascara 24 \u0633\u0627\u0639\u0629 10ml",
        _paint("24h-velvet", "mascara", "unread", "10ml"),
    ),
    "arabic_price": (
        "Nadira Velvet Foundation 30ml - 15 \u062f\u064a\u0646\u0627\u0631",
        "held arabic_unmapped",
    ),
    "arabic_spf": (
        "Nadira Velvet Foundation \u0645\u0639\u0627\u0645\u0644 "
        "\u062d\u0645\u0627\u064a\u0629 15 265 30ml",
        _paint("velvet", spf="spf15"),
    ),
    "arabic_wash_as_a_gift": (
        "Sevru Calm \u0643\u0631\u064a\u0645 50ml \u0645\u0639 "
        "\u063a\u0633\u0648\u0644 \u0645\u062c\u0627\u0646\u0627",
        "held form_unknown",
    ),
    "arabic_two_pieces": (
        "Sevru Calm \u0643\u0631\u064a\u0645 \u0642\u0637\u0639\u062a\u064a\u0646 50ml",
        "held multi_pack",
    ),
    "arabic_bundle": (
        "Sevru Calm \u0643\u0631\u064a\u0645 \u0628\u0643\u062c 50ml",
        "held set",
    ),
    "arabic_tester": (
        "Sevru Calm \u0643\u0631\u064a\u0645 \u062a\u064a\u0633\u062a\u0631 50ml",
        "held tester",
    ),
    "arabic_samples": (
        "Sevru Calm \u0643\u0631\u064a\u0645 \u0639\u064a\u0646\u0627\u062a 5ml",
        "held sample",
    ),
    "arabic_gift": (
        "Sevru Calm \u0643\u0631\u064a\u0645 50ml + \u063a\u0633\u0648\u0644 "
        "\u0647\u062f\u064a\u0629",
        "held set",
    ),
    "arabic_refill": (
        "Nadira Velvet Foundation 220 30ml \u0639\u0628\u0648\u0629 "
        "\u0625\u0639\u0627\u062f\u0629 \u062a\u0639\u0628\u0626\u0629",
        _paint("velvet", shade="c:220", pack="refill"),
    ),
    "arabic_exfoliating_wash": (
        "Sevru Calm \u063a\u0633\u0648\u0644 \u0645\u0642\u0634\u0631 150ml",
        _care("calm-exfoliating", "cleanser", "150ml", "none"),
    ),
    "arabic_not_tinted": (
        "Sevru Calm \u0648\u0627\u0642\u064a \u0634\u0645\u0633 \u063a\u064a\u0631 "
        "\u0645\u0644\u0648\u0646 SPF50 50ml",
        "held arabic_unmapped",
    ),
    "arabic_cushion": (
        "Nadira Velvet \u0643\u0648\u0634\u0646 \u0643\u0631\u064a\u0645 "
        "\u0627\u0633\u0627\u0633 220 15ml",
        _paint("foundation-velvet", "cushion", "c:220", "15ml"),
    ),
    "arabic_cheek_tint": (
        "Nadira Velvet \u062a\u0646\u062a \u062e\u062f\u0648\u062f - Rosal",
        "held form_unknown",
    ),
    "arabic_palette": (
        "Nadira Velvet \u0644\u0648\u062d\u0629 \u0638\u0644\u0627\u0644 "
        "\u0639\u064a\u0648\u0646 - Rosal",
        _paint("eyeshadow-velvet", "multi_pan", "n:rosal", "unread"),
    ),
    "arabic_discount": (
        "Sevru Calm Urea Cream \u062e\u0635\u0645 20% 50ml",
        "held arabic_unmapped",
    ),
    "arabic_delivery": (
        "Nadira Velvet Foundation 30ml - \u062a\u0648\u0635\u064a\u0644 "
        "\u0645\u062c\u0627\u0646\u064a",
        "held arabic_unmapped",
    ),
    "arabic_of_another_keyboard": (
        "Sevru Calm \u0643\u0631\u06cc\u0645 50ml",
        _care("calm"),
    ),
    "arabic_says_it_again": (
        "Sevru Calm Cream \u0643\u0631\u064a\u0645 50ml",
        _care("calm"),
    ),
    "arabic_words_alone": (
        "Sevru \u0643\u0631\u064a\u0645 \u0644\u064a\u0644\u064a 50ml",
        "held arabic_unmapped",
    ),
    "arabic_area_alone": (
        "Sevru \u0643\u0631\u064a\u0645 \u0644\u0644\u0648\u062c\u0647 50ml",
        "held arabic_unmapped",
    ),
    "arabic_form_alone": ("Sevru \u0643\u0631\u064a\u0645 50ml", _care("_base")),
    "arabic_name_in_two_scripts": (
        "Sevru Calm Cream \u0643\u0631\u064a\u0645 \u0643\u0627\u0644\u0645 50ml",
        "held arabic_unmapped",
    ),
    "arabic_two_forms": (
        "Sevru Calm Serum \u0643\u0631\u064a\u0645 30ml",
        "held form_unknown",
    ),
    "arabic_shade": (
        {"title": HALO, "option_text": "\u0627\u062d\u0645\u0631"},
        "held arabic_unmapped",
    ),
}


@pytest.mark.parametrize("name", tuple(WORD_TITLES))
def test_category_rules_w02_a_word_is_in_the_key_or_holds(name):
    given, wanted = WORD_TITLES[name]
    category = "makeup" if "Nadira" in str(given) else "skincare"
    fields = given if isinstance(given, dict) else {"title": given}
    reading = _read(category, fields)
    got = _shown(reading)
    assert got == wanted or wanted[:5] == "held " and wanted[5:] in reading.holds, got


#: words that say nothing about which product it is: each gives the plain key
SILENT_TITLES = (
    "Sevru Calm Authentic Cream 50ml",
    "Sevru Genuine Calm Cream 50ml",
    "Sevru Calm Cream 50ml Pack of 1",
    "Sevru Calm Cream 50ml - 20% Off",
    "Sevru Calm Cream 50ml (Sale 20%)",
    "Sevru Calm Cream 50ml, 20% Discount",
)


def test_category_rules_w03_the_words_that_say_nothing():
    """The whole list, each entry with its place, its reason and its row. Outside its
    place a word of discount stays in the name."""
    entries = _json(LEXICON_REL["common"]).get("says_nothing")
    assert entries, "no list of the words that say nothing"
    found = {
        scope: [e for e, s, _, _ in entries if s == scope] for _, scope, _, _ in entries
    }
    assert found == {
        "anywhere": ["authentic", "genuine", "pack of 1"],
        "discount": _json(LEXICON_REL["common"])["discount_words"],
        "shopper": ["delivery"],
    }
    assert all(reason and row for _, _, reason, row in entries)
    for title in SILENT_TITLES:
        assert _shown(_read("skincare", {"title": title})) == CALM_VARIANT, title
    kept = _shown(_read("skincare", {"title": "Sevru Calm Sale Cream 50ml"}))
    assert kept == _care("calm-sale")


def test_category_rules_w04_a_shopper_who_asks_for_another_pack():
    """The one product that is stored is the plain one. It is never the answer to words
    that name a pack, a gift or a word nobody knows."""
    for text in (
        "Sevru Calm Cream Refill 50ml",
        "Sevru Calm Cream Tester 50ml",
        "Sevru Calm Cream Gift Set 50ml",
        "Sevru Calm Cream Twin Pack 50ml",
        "Sevru Calm Cream Mini",
        "Sevru Calm Cream Travel Size 50ml",
        "Sevru Calm Cream Sample 50ml",
        "Sevru Calm Cream 50ml with free pouch",
        "Sevru Calm Cream \u0643\u0627\u0644\u0645 50ml",
        "Sevru Calm Cream \u0631\u064a\u0641\u064a\u0644 50ml",
    ):
        asked = _ask("skincare", text)
        answer = _resolve("skincare", asked, (CALM_KEY,), (CALM_VARIANT,))
        assert (answer.state, answer.product_keys) == ("none", ()), text
    for text in (
        "Sevru Calm Cream 50ml",
        "Sevru Calm \u0643\u0631\u064a\u0645 50ml",
        "want Sevru Calm",
    ):
        answer = _resolve(
            "skincare", _ask("skincare", text), (CALM_KEY,), (CALM_VARIANT,)
        )
        assert answer.state == "variant", text


def test_category_rules_w05_a_shopper_and_a_longer_name():
    """One product with more words than she typed is asked about, never picked. An area
    she names fits a product that names none, and none of another area."""
    night = "skincare|sevru|calm-night|cream"
    face, hand = (
        "skincare|sevru|area:face-calm|lotion",
        "skincare|sevru|area:hand-calm|lotion",
    )
    plain = "skincare|sevru|calm|lotion"
    tail = "|50ml|unread|unread|none|retail"
    for text, product, state in (
        ("Sevru Calm Cream 50ml", night, "candidates"),
        ("Sevru Calm Night Cream 50ml", night, "variant"),
        ("Sevru Calm Face Lotion 50ml", plain, "candidates"),
        ("Sevru Calm Face Lotion 50ml", face, "variant"),
        ("Sevru Calm Face Lotion 50ml", hand, "none"),
        ("Sevru Calm Lotion 50ml", face, "candidates"),
        ("Sevru Calm Cream 50ml", "skincare|sevru|calm+|cream", "candidates"),
    ):
        asked = _ask("skincare", text)
        answer = _resolve("skincare", asked, (product,), (product + tail,))
        assert answer.state == state, (text, product)
        assert answer.product_keys == ((product,) if state != "none" else ()), text
    # a variant that says more about its shade or its SPF agrees with her words
    halo = "makeup|nadira|halo-nim|foundation|c:265:warm-beige|30ml|spf15:pa++|retail"
    asked = _ask("makeup", "Nim Halo Foundation 265 SPF15")
    answer = _resolve("makeup", asked, (HALO_LIQUID,), (halo,))
    assert (answer.state, answer.variant_keys) == ("variant", (halo,))


def test_category_rules_w06_a_claim_that_one_side_prints_is_never_proven():
    """Two names that an alias calls one item, one formula id, and "fragrance free" on
    one side alone."""
    plain, free = CALM_KEY, CALM_KEY.replace("calm", "calm-fragrance_free")
    linked = (("same_item", plain, free, "house notice"),)
    calm = {"title": CALM["title"], "formula": "formula-1"}
    for text in ("Fragrance Free", "Without Fragrance", "Free From Fragrance"):
        claim = {"title": CALM["title"] + " " + text, "formula": "formula-1"}
        one, other = _side("skincare", calm), _side("skincare", claim)
        for a, b in ((one, other), (other, one)):
            answers = _answers("skincare", a, b, linked)
            assert answers[0] == "same same_item", text
            assert answers[1] == "unverified printed_marks_differ", text
            assert answers[4] == "unverified printed_marks_differ", text
        answers = _answers("skincare", other, other)
        assert answers[1] == "same one_known_formula"
        assert answers[4] == PROVEN
        # a key without its marks says it too
        stored = _side("skincare", {"key": free + CALM_VARIANT[len(plain) :]})
        assert _answers("skincare", one, stored, linked)[4].startswith("unverified")
    # a held side with the claim is no known formula of the plain one
    held = _side(
        "skincare", {"title": "Sevru Calm Cream Unscented", "formula": "formula-1"}
    )
    assert _answers("skincare", held, one)[1].startswith("unverified")


def test_category_rules_w07_a_code_gives_nothing_that_the_listing_prints():
    """An SPF field in words, a percent and a UVA mark that were not read: the code at
    two shops leads a key with a value there, and the listing gets none."""
    aqua = "skincare|sevru|aqua|sunscreen|50ml|unread|%s|none|retail"
    sure = [
        _listing(ref, "skincare", "Sevru Aqua Sunscreen SPF50 50ml", CODE_A)
        for ref in "ab"
    ]
    codes = (("gtin", CODE_A),)
    for fields, wanted in (
        ({}, aqua % "spf50"),
        ({"spf_text": "thirty"}, "shade_or_size_unclear"),
        ({"spf_text": "high"}, "shade_or_size_unclear"),
        ({"spf_text": "PA+++"}, "spf_not_read"),
    ):
        reading = _read("skincare", {"title": "Sevru Aqua Sunscreen 50ml", **fields})
        asked = _name("Listing")("c", "s3.example.test", reading, codes)
        found = _found("skincare", [*sure, asked])
        assert found == [aqua % "spf50", aqua % "spf50", wanted], fields
    # a percent stands in both names; one shop says of what it is
    urea = "skincare|sevru|20pct-lactic-urea|cream"
    hosts = ("s8.example.test", "s9.example.test")
    key = urea + "|50ml|urea_5pct|unread|none|retail"
    stored = [_stored(urea, key, hosts, codes)]
    title = "Sevru 20% Pure Urea Lactic Cream 50ml".replace("Pure ", "")
    plain = _listing("c", "skincare", title, CODE_A)
    assert _found("skincare", [plain], stored) != [key]


def test_category_rules_w08_a_value_said_more_fully_is_no_conflict():
    """One shop prints the shade's number, the other its name too: one code joins them
    under the fuller key. Two names beside one number are two values."""
    full = VELVET_VARIANT.replace("c:265", "c:265:warm-beige")
    plain = _velvet("a", "265 30ml", CODE_A)
    warm = _velvet("b", "265 Warm Beige 30ml", CODE_A)
    assert _found("makeup", [plain, warm]) == [full, full]
    cool = _velvet("c", "265 Cool Sand 30ml", CODE_A)
    assert _found("makeup", [warm, cool]) == ["barcode_conflict"] * 2
    # a key that says less takes no word away
    more = _velvet("d", "265 30ml", CODE_A)
    assert _found("makeup", [plain, warm, more]) == [
        VELVET_VARIANT,
        "barcode_conflict",
        VELVET_VARIANT,
    ]
    mini = _calm("a", "Cream Mini 20ml", CODE_A)
    small = _calm("b", "Cream 20ml", CODE_A)
    large = _calm("b", "Cream 50ml", CODE_A)
    assert "barcode_conflict" in _found("skincare", [mini, large])
    assert _found("skincare", [mini, small]) != [_care("calm", size="20ml")] * 2


def test_category_rules_w09_names_in_a_run():
    """A name with an area or a plus more is a longer name. Two names that each have a
    word of their own stand side by side."""
    tail = " Lotion 50ml"
    for short, longer in (
        ("Calm", "Calm Face"),
        ("Calm", "Calm+"),
        ("Calm", "Calm Day"),
    ):
        listings = [
            _listing("a", "skincare", "Sevru " + short + tail),
            _listing("b", "skincare", "Sevru " + longer + tail),
        ]
        _, out = _run("skincare", listings)
        assert (out["a"].state, out["a"].reason) == (
            "held",
            "identity_ambiguous",
        ), longer
        assert out["b"].state == "keyed", longer
        assert out["a"].candidates == (out["b"].product_key,), longer
    listings = [
        _listing("a", "skincare", "Sevru Calm Day" + tail),
        _listing("b", "skincare", "Sevru Calm Night" + tail),
    ]
    _, out = _run("skincare", listings)
    assert [o.state for o in out.values()] == ["keyed", "keyed"]


#: the field that names the form, beside a title
FORM_FIELDS = (
    ("makeup", "Nadira Halo Powder 10 g - Fair", "Loose", "held form_unknown"),
    ("makeup", "Nadira Halo Powder 10 g - Fair", "Pressed", "held form_unknown"),
    ("makeup", "Nadira Halo Brow Gel - Rosal", "Pencil", "held form_unknown"),
    ("makeup", "Nadira Halo Powder 10 g - Fair", "Loose Powder", "held form_unknown"),
    ("makeup", "Nadira Halo Loose Powder 10 g - Fair", "Loose", ""),
    ("makeup", "Nadira Halo Loose Powder 10 g - Fair", "Loose Powder", ""),
    ("makeup", "Nadira Halo Brow Gel - Rosal", "Brow", ""),
    ("skincare", "Sevru Calm Sunscreen Fluid SPF50 50ml", "Sunscreen", ""),
    ("skincare", "Sevru Calm Sunscreen SPF50 50ml", "Sun Fluid", "held form_unknown"),
    ("skincare", "Sevru Calm Cream 50ml", "Lotion", "held form_unknown"),
    ("skincare", "Sevru Calm Cream 50ml", "Cream", ""),
    ("skincare", "Sevru Calm Cream 50ml", "Rich Cream", "held form_unknown"),
)


def test_category_rules_w10_a_word_of_the_form_field_is_explained_or_holds():
    _taking("read_listing", "form_text")
    for category, title, field, wanted in FORM_FIELDS:
        plain = _shown(_read(category, {"title": title}))
        assert not plain.startswith("held"), title
        got = _shown(_read(category, {"title": title, "form_text": field}))
        assert got == (wanted or plain), (title, field)
    for value in (7, ["cream"], b"cream"):
        assert _read("skincare", {**CALM, "form_text": value}).holds, value
    for value in (None, "", "-"):
        fields = {**CALM, "form_text": value}
        assert _shown(_read("skincare", fields)) == CALM_VARIANT


def test_category_rules_w11_a_reader_that_drops_a_word_holds_the_listing(monkeypatch):
    """A step that lets a word go, one that says another thing than it took, and one
    that says nothing: the check at the end asks the finished key, not the reader."""
    readers = _inside("readers")
    title = {"title": "Sevru Rich Calm Cream Refill SPF30 50ml"}
    whole = _care("calm-rich", spf="spf30", pack="refill")
    assert _shown(_read("skincare", title)) == whole
    unclear = "held shade_or_size_unclear"

    def dropping(name, word):
        step = getattr(readers, name)

        def silent(work, *more):
            work.text = work.text.replace(" %s " % word, " ")
            return step(work, *more)

        return silent

    for name in ("_read_kinds", "_read_form", "_read_size", "_read_spf", "_read_brand"):
        with monkeypatch.context() as patch:
            patch.setattr(readers, name, dropping(name, "rich"))
            assert _shown(_read("skincare", title)) == unclear, name
    for name, wrong in (
        ("_read_kinds", (False, "retail")),
        ("_read_form", ("lotion", "lotion")),
        ("_read_spf", "spf50"),
        ("_read_brand", "tavri"),
        ("_read_size", ("30", "ml")),
        ("_read_area", "face"),
    ):
        step = getattr(readers, name)

        def lying(*given, step=step, wrong=wrong, **more):
            step(*given, **more)
            return wrong

        fields = (
            {"title": title["title"].replace("Rich", "Body")}
            if name == "_read_area"
            else title
        )
        with monkeypatch.context() as patch:
            patch.setattr(readers, name, lying)
            assert _shown(_read("skincare", fields)).startswith("held"), name
    told = readers._Told

    def silent_told(kind, old, new, says=()):
        return told(kind, old, new)

    for kind in ("refill", "form", "size", "house"):
        with monkeypatch.context() as patch:
            patch.setattr(
                readers,
                "_Told",
                lambda k, old, new, says=(), kind=kind: told(
                    k, old, new, () if says and says[0][0] == kind else says
                ),
            )
            got = _shown(_read("skincare", title))
        # a kind of record that this title does not make changes nothing
        assert got == (whole if kind == "refill" else unclear), kind


def _groups(doc, forms, areas):
    """The form phrases of a category by all that they say: form, words and area."""
    out = {}
    for text, code, keep in doc["phrases"]:
        area = next((areas[w] for w in text.split() if w in areas), "")
        area = "" if area == forms[code] else area
        out.setdefault((code, tuple(keep), area), []).append(text)
    for text, keep in doc["sun_words"].items():
        textures = [t for t in doc["sun_textures"] if text.endswith(" " + t)]
        out.setdefault(("sun", tuple(keep), max(textures, key=len, default="")), [])
        out["sun", tuple(keep), max(textures, key=len, default="")].append(text)
    return [group for group in out.values() if len(group) > 1]


def test_category_rules_l12_two_phrases_that_say_one_thing_are_listed():
    """Two entries that give one key stand together in the list ``same_thing``, each
    group with its reason, and no phrase stands there with one that says another."""
    common = _json(LEXICON_REL["common"])
    listed = common.get("same_thing")
    assert listed, "no list of the spellings of one thing"
    assert all(len(texts) > 1 and reason and row for texts, reason, row in listed)
    listed = [set(texts) for texts, _, _ in listed]
    areas = {w: area for area, words in common["area_words"].items() for w in words}
    for category in CATEGORIES:
        doc = _json(LEXICON_REL[category])
        place = doc["form_fields"].index("area")
        groups = _groups(doc, {row[0]: row[place] for row in doc["forms"]}, areas)
        assert groups, category
        for group in groups:
            assert any(set(group) <= one for one in listed), group
        says = {text: n for n, group in enumerate(groups) for text in group}
        for one in listed:
            assert len({says[text] for text in one if text in says}) < 2, one


def test_category_rules_l13_the_arabic_table():
    """Each phrase reads as its English words, with and without the article and "for
    the" before each word; two phrases of two meanings never share a key."""
    table = _json(LEXICON_REL["common"]).get("arabic")
    assert table and len(table) == 118
    for row in table:
        # the third part is a list of texts: of a text each letter would count
        enough = row[2] if len(row) > 2 else []
        assert len(row) in (2, 3) and isinstance(enough, list), row
        assert all(isinstance(text, str) and len(text) > 1 for text in enough), row
    english = {row[0]: row[1] for row in table}
    assert len(english) == len(table)
    wrong, keys = [], {}
    for category, title in (
        ("skincare", "Sevru Aura %s 50ml"),
        ("skincare", "Sevru Aura Lotion %s 50ml"),
        ("makeup", "Nadira Aura Foundation 265 %s 30ml"),
        ("makeup", "Nadira Aura %s 265 9 g"),
    ):
        for text, words in english.items():
            # what the title says in Latin letters is not said again
            more = [w for w in words.split() if w not in title.lower().split()]
            plain = _read(category, {"title": title % " ".join(more or [""])})
            # a word behind the form word holds; which key it is stays to be asked
            plain = _shown(_unheld(plain))
            for lead in ("", "\u0627\u0644", "\u0644\u0644"):
                shown = " ".join(lead + word for word in text.split())
                got = _shown(_unheld(_read(category, {"title": title % shown})))
                if not got.startswith("held"):
                    if got != plain and not plain.startswith("held"):
                        wrong.append((ascii(shown), words, got, plain))
                    keys.setdefault((category, title, got), set()).add(words)
    assert wrong == [], wrong[:5]
    shared = [(key, words) for key, words in keys.items() if len(words) > 1]
    assert shared == [], shared[:5]
    assert len(keys) > 80, len(keys)


def test_category_rules_l14_a_category_named_in_arabic():
    category_of = _name("category_of")
    for text, wanted in (
        (
            "Nadira Velvet \u0643\u0631\u064a\u0645 "
            "\u0627\u0644\u0623\u0633\u0627\u0633 30ml",
            "makeup",
        ),
        (
            "Nadira Velvet \u0628\u064a \u0628\u064a \u0643\u0631\u064a\u0645 30ml",
            "makeup",
        ),
        (
            "Sevru Calm \u0643\u0631\u064a\u0645 "
            "\u0627\u0644\u064a\u062f\u064a\u0646 50ml",
            "skincare",
        ),
        (
            "Sevru Calm \u0648\u0627\u0642\u064a \u0627\u0644\u0634\u0645\u0633 50ml",
            "skincare",
        ),
        ("Sevru Calm \u0643\u0631\u064a\u0645 \u0634\u0639\u0631 200ml", None),
    ):
        assert category_of(text) == wanted, ascii(text)


#: titles in which the entries of one group of ``same_thing`` are set
ONE_THING = (
    ("skincare", "Sevru Calm %s 50ml"),
    ("skincare", "Sevru Calm %s SPF50 50ml"),
    ("skincare", "Sevru %s Calm Cream 50ml"),
    ("skincare", "Sevru %s Calm Lotion 50ml"),
    ("skincare", "Sevru Calm Cream %s 50ml"),
    ("makeup", "Nadira Calm %s 265 9 g"),
    ("makeup", "Nadira Calm %s 265"),
    ("makeup", "Nadira Calm Eyeshadow %s 9 g"),
    ("makeup", "Nadira Calm Mascara %s 8ml"),
    ("makeup", "Nadira Calm Foundation %s 30ml"),
    ("makeup", "Nadira Calm Lipstick %s"),
    ("makeup", "Nadira Calm Eyeshadow - Ivory 0.1 %s"),
    ("skincare", "Sevru Calm Sheet Mask 10 %s"),
    ("skincare", "Sevru Calm Cream 50 %s"),
    ("skincare", "Sevru Calm Lotion 2 %s"),
)


def test_category_rules_w13_two_spellings_of_one_thing_give_one_key():
    """Each group of the list ``same_thing``: in a title where the words are at home all
    its entries give one key. "Sun screen" on a mascara is two words of a name."""
    groups = _json(LEXICON_REL["common"]).get("same_thing")
    assert groups, "no list of the spellings of one thing"
    apart = []
    for texts, _, _ in groups:
        whole = False
        for category, title in ONE_THING:
            # with the shop's own word for the kind: a hand is no second sign
            asked = [{"title": title % text, "kind_text": category} for text in texts]
            got = {_shown(_read(category, fields)) for fields in asked}
            whole = whole or len(got) == 1 and not min(got).startswith("held")
        apart += [] if whole else [texts]
    assert apart == [], apart


#: titles with a place for one word more
PLACES = {
    "skincare": (
        "%s Sevru Aura Cream 50ml",
        "Sevru %s Aura Cream 50ml",
        "Sevru Aura %s Cream 50ml",
        "Sevru Aura Cream %s 50ml",
        "Sevru Aura Cream 50ml %s",
        "Sevru Aura Cream 50ml - %s",
    ),
    "makeup": (
        "Nadira %s Aura Foundation 265 30ml",
        "Nadira Aura Foundation 265 %s 30ml",
        "Nadira Aura Foundation 265 30ml - %s",
    ),
}


def _list_words():
    """Every word of the lists of names, kinds, packs and forms, and invented ones."""
    common, out = _json(LEXICON_REL["common"]), []
    assert "arabic" in common, "no Arabic table"
    for name, value in common.items():
        if name in ("brand_stand_ins", "same_thing", "says_nothing", "units", "arabic"):
            continue
        if isinstance(value, (list, dict)):
            out += [word for word in value if isinstance(word, str)]
    out += [row[0] for row in common["arabic"]]
    for category in CATEGORIES:
        doc = _json(LEXICON_REL[category])
        out += [row[0] for row in doc["phrases"]]
        for name in ("sun_words", "sun_textures", "tint_words", "formula_words"):
            out += list(doc.get(name, ()))
    out += [
        "zorvel",
        "lumbren",
        "zorvel+",
        "q7",
        "zorvel lumbren",
        "\u0632\u0648\u0631",
    ]
    return list(dict.fromkeys(out))


def test_category_rules_w12_one_word_more_gives_another_key_or_none():
    """Every word of the lists at every place, against the same title without it: one
    key only for a word that says nothing, or one that says what the title says."""
    silent = {"authentic", "genuine"}
    said = {"cream", "foundation", "\u0643\u0631\u064a\u0645"}
    said.add("\u0641\u0627\u0648\u0646\u062f\u064a\u0634\u0646")
    said.add("\u0643\u0631\u064a\u0645 \u0627\u0633\u0627\u0633")
    shared, pairs = [], 0
    words = _list_words()
    assert len(words) > 400, len(words)
    for category, titles in PLACES.items():
        for title in titles:
            plain = _shown(_read(category, {"title": " ".join((title % "").split())}))
            for word in words[:: 1 if "Foundation" in title else 1]:
                pairs += 1
                got = _shown(_read(category, {"title": title % word}))
                if got == plain and word not in silent | said:
                    shared.append((title, ascii(word), got))
    assert shared == [], (len(shared), shared[:12])
    assert pairs > 3000, pairs


def test_category_rules_w14_two_textures_of_one_sunscreen():
    """The form has one texture. Of "sun milk sun gel" the milk would be lost."""
    for first in ("Sun Milk", "Sun Fluid", "Sun Cream", "Tinted Sun Milk"):
        title = "Sevru Aqua %s Sun Gel SPF50 50ml" % first
        assert "form_unknown" in _read("skincare", {"title": title}).holds, title
    for title in ("Sun Gel SPF50 50ml Sunscreen", "Sun Gel SPF50 50ml Sun Gel"):
        assert _shown(_read("skincare", {"title": "Sevru Aqua " + title})) == _shown(
            _read("skincare", {"title": "Sevru Aqua Sun Gel SPF50 50ml"})
        ), title


def test_category_rules_w15_an_arabic_phrase_that_is_said_in_part():
    """A word of a house says nothing of the product, and a claim or a pack is said by
    its words side by side alone."""
    houses = HOUSES + (("night fen", ("night fen",)), ("face oat", ("face oat",)))
    night, face = (
        "\u0644\u064a\u0644\u064a",
        "\u0644\u0644\u0648\u062c\u0647",
    )
    for title, word, token in (
        ("Night Fen Calm Cream 50ml", night, "night"),
        ("Face Oat Calm Cream 50ml", face, "area:face"),
    ):
        plain = _read("skincare", {"title": title}, houses)
        more = _read("skincare", {"title": title + " " + word}, houses)
        assert token not in plain.tokens, title
        assert token in more.tokens, title
        # the check at the end is not taken in by the house either
        readers, own = _inside("readers"), token.split(":")[-1]
        work = readers._Work(_rules("skincare", houses), title.lower())
        assert readers._is_true(work, more, "english", "calm"), title
        assert not readers._is_true(work, more, "english", own), title
    free = "\u0628\u062f\u0648\u0646 \u0639\u0637\u0631"
    for title in (
        "Sevru Calm Oil Free Cream 50ml ",
        "Sevru Calm Fragrance Cream 50ml ",
    ):
        reading = _read("skincare", {"title": title + free})
        assert "fragrance_free" in reading.tokens, title
    twin = "\u0639\u0628\u0648\u062a\u064a\u0646"
    for word in ("Pack", "Twin"):
        reading = _read(
            "skincare", {"title": "Sevru %s Calm Cream 50ml " % word + twin}
        )
        assert "multi_pack" in reading.holds, word
    size = "\u062d\u062c\u0645 \u0633\u0641\u0631"
    reading = _read("skincare", {"title": "Sevru Travel Cream 20ml " + size})
    assert reading.pack == "travel"


def test_category_rules_w16_a_label_or_a_sign_in_a_field_gets_no_value():
    """ "SPF" and "?" in the field of an axis are no value, and no code gives one."""
    codes = (("gtin", CODE_A),)
    aqua, velvet = "Sevru Aqua Sunscreen ", "Nadira Velvet Foundation "
    for category, sure, plain, field, texts in (
        ("skincare", aqua + "SPF50 50ml", aqua + "50ml", "spf_text", ("SPF", "?", "+")),
        ("makeup", velvet + "265 30ml", velvet + "30ml", "shade_text", ("?", "#")),
        ("makeup", velvet + "265 30ml", velvet + "30ml", "option_text", ("?", "#")),
    ):
        rows = [_listing(ref, category, sure, CODE_A) for ref in "ab"]
        key = _shown(rows[0].reading)
        for text in ("", *texts):
            reading = _read(category, {"title": plain, field: text})
            asked = _name("Listing")("c", "s3.example.test", reading, codes)
            found = _found(category, [*rows, asked])
            assert found[:2] == [key, key], text
            assert (found[2] == key) is (text == ""), (field, text)
    # digits in dark rings hold also beside an SPF that is read
    ringed = {"title": aqua + "SPF50 50ml", "spf_text": "\u277a\u24ff"}
    assert "shade_or_size_unclear" in _read("skincare", ringed).holds
    mascara = [
        _listing(r, "makeup", "Nadira Velvet Mascara 8ml - Rosal", CODE_A) for r in "ab"
    ]
    reading = _read("makeup", {"title": "Nadira Velvet Mascara 8ml", "shade_text": "?"})
    asked = _name("Listing")("c", "s3.example.test", reading, codes)
    assert "|" not in _found("makeup", [*mascara, asked])[2]


def test_category_rules_w17_a_claim_on_no_list_is_never_proven():
    """ "Talc free", "no talc" or "non greasy" on one side alone, though an alias calls
    the two one item and both have one formula id."""
    for text, word in (
        ("Talc Free", "talc_free"),
        ("No Talc", "no_talc"),
        ("Without Talc", "without_talc"),
        ("Non Greasy", "non_greasy"),
        ("Not Greasy", "not_greasy"),
        ("Free From Talc", "free_from_talc"),
    ):
        plain, free = CALM_KEY, CALM_KEY.replace("calm", "calm-" + word)
        linked = (("same_item", plain, free, "house notice"),)
        one = _side("skincare", {"title": CALM["title"], "formula": "formula-1"})
        named = CALM["title"].replace("Calm", "Calm " + text)
        other = _side("skincare", {"title": named, "formula": "formula-1"})
        for a, b in ((one, other), (other, one)):
            answers = _answers("skincare", a, b, linked)
            assert answers[0] == "same same_item", (text, answers)
            assert answers[1] == "unverified printed_marks_differ", (text, answers)
            assert answers[4] == "unverified printed_marks_differ", (text, answers)
        assert _answers("skincare", other, other)[4] == PROVEN, text


def test_category_rules_w18_a_palette_beside_another_pan_word():
    """ "Duo palette" has a word more than "duo"."""
    keys = {
        _shown(_read("makeup", {"title": "Nadira Halo Eyeshadow %s 9 g" % text}))
        for text in ("Duo", "Duo Palette", "Palette", "Trio Palette")
    }
    assert len(keys) == 4 and not any(key.startswith("held") for key in keys), keys


def test_category_rules_w19_a_number_she_types_for_a_form_without_a_shade():
    """It may be a word of another name, or a size with no unit: asked, never picked."""
    for text in ("Sevru Calm B7 Cream 50ml", "Sevru Calm Cream 12", "Sevru Calm 7"):
        asked = _ask("skincare", text)
        answer = _resolve("skincare", asked, (CALM_KEY,), (CALM_VARIANT,))
        assert (answer.state, answer.variant_keys) == ("candidates", ()), text
        answer = _resolve("skincare", asked, (CALM_KEY,))
        assert answer.state == "candidates", text


def test_category_rules_w20_a_percent_of_nothing_gets_no_strength():
    """The title prints a percent that is no strength; the stored key of its name has
    one. The code does not say which of the two is true."""
    name = "skincare|sevru|20pct-pure-urea|cream"
    key = name + "|50ml|urea_5pct|unread|none|retail"
    hosts, codes = ("s8.example.test", "s9.example.test"), (("gtin", CODE_A),)
    asked = _listing("c", "skincare", "Sevru 20% Pure Urea Cream 50ml", CODE_A)
    assert _shown(asked.reading) == key.replace("urea_5pct", "unread")
    stored = [_stored(name, key, hosts, codes)]
    assert _found("skincare", [asked], stored) == ["barcode_conflict"]


def test_category_rules_w21_the_words_of_a_brand_field_that_no_house_says(monkeypatch):
    """The reader of the house names another one than the field does: the check at the
    end asks the finished key for the words of the field."""
    readers = _inside("readers")
    calm = {"title": "Calm Cream 50ml"}
    for house in ("Sevru", "Ostrel Fen"):
        fields = {**calm, "brand_text": house}
        assert _shown(_read("skincare", fields)).endswith(
            CALM_KEY[14:] + "|50ml|unread|unread|none|retail"
        )
        with monkeypatch.context() as patch:
            patch.setattr(readers, "_read_brand", lambda work: "tavri")
            got = _shown(_read("skincare", fields))
        assert got == "held shade_or_size_unclear", house


#: two words that each name a form, and no entry of the lists for the two together
TWO_FORMS = (
    ("skincare", "Sevru Calm Eye Cream Serum 15ml"),
    ("skincare", "Sevru Calm Eye Cream Gel 15ml"),
    ("skincare", "Sevru Calm Cream Serum 30ml"),
    ("skincare", "Sevru Calm Exfoliant Peeling 100ml"),
    ("skincare", "Sevru Calm Sunscreen Cream Serum SPF50 50ml"),
    ("skincare", "Sevru Calm Sunscreen Milk Cream SPF50 50ml"),
    ("skincare", "Sevru Calm Sunscreen Mist SPF50 50ml"),
    ("makeup", "Nadira Velvet Concealer Primer 265 5ml"),
    ("makeup", "Nadira Velvet Blush - Lipstick 265"),
)


def test_category_rules_w22_two_form_words_that_are_no_one_phrase():
    """ "Eye cream serum" is an eye cream or a serum, and no "eye serum". A word of the
    phrase said again, a word of a house, a unit such as "fluid ounces" and a word at
    the place of the shade name no second form."""
    for category, title in TWO_FORMS:
        assert "form_unknown" in _read(category, {"title": title}).holds, title
    option = {"title": "Nadira Velvet Lipstick", "option_text": "Brow Pencil"}
    assert "form_unknown" in _read("makeup", option).holds
    # a cushion in Arabic at the place of the shade is no shade of a lipstick
    title = "Nadira Velvet Lipstick - \u0643\u0648\u0634\u0646"
    assert "form_unknown" in _read("makeup", {"title": title}).holds
    for title, key in (
        ("Sevru Calm Eye Serum 15ml", _care("calm-serum", "eye_cream", "15ml", "none")),
        ("Sevru Calm Face Cream Cream 50ml", _care("area:face-calm-cream")),
        ("Sevru Calm Sun Gel Gel SPF50 50ml", _care("calm-gel", "sunscreen_gel")),
        ("Sevru Calm Gel Cream 50ml", _care("calm", "gel_cream")),
        ("Sevru Calm Lotion 2 Fluid Ounces", _care("calm", "lotion", "2floz")),
    ):
        key = key.replace("unread|none", "spf50|none") if "SPF50" in title else key
        assert _shown(_read("skincare", {"title": title})) == key, title
    lipstick = {"title": "Nadira Velvet Lipstick - Blush"}
    assert _shown(_read("makeup", lipstick)).split("|")[3:5] == ["lipstick", "n:blush"]
    houses = HOUSES + (("serum fen", ("serum fen",)),)
    reading = _read("skincare", {"title": "Serum Fen Calm Cream 50ml"}, houses)
    assert _shown(reading) == _care("calm").replace(
        "sevru", "serum fen".replace(" ", "-")
    )
    lines = LINES + (("serum fen", "sevru", False),)
    reading = _read("skincare", {"title": "Serum Fen Calm Cream 50ml"}, lines=lines)
    assert _shown(reading) == _care("calm-fen-serum")
    # a shopper who types two forms gets neither
    for text, product in (
        ("Sevru Calm Eye Cream Serum", "skincare|sevru|calm-serum|eye_cream"),
        ("Sevru Aqua Sun Milk Sun Gel", "skincare|sevru|aqua|sunscreen_gel"),
    ):
        answer = _resolve("skincare", _ask("skincare", text), (product,))
        assert (answer.state, answer.product_keys) == ("none", ()), text


#: the ends of a title, one of which each form can have
ENDS = {
    "skincare": ("Sevru Aura %s ", ("50ml", "10 Pieces", "SPF50 50ml")),
    "makeup": ("Nadira Aura %s ", ("265", "265 30ml", "265 5 g", "30ml")),
}


def _beside(other, words):
    """The phrase with some of the words, in every order, before and behind it."""
    for count in range(1, len(words) + 1):
        for some in itertools.permutations(words, count):
            yield " ".join([other, *some])
            yield " ".join([*some, other])


def test_category_rules_w26_no_two_wordings_meet_but_by_the_list():
    """L12 sets the entries of the lists beside each other. Here the words of each
    phrase that keeps one stand beside every other phrase of its form: "eyeliner
    pencil" is not "eye pencil". What gives one key stands in ``same_thing``."""
    common = _json(LEXICON_REL["common"])
    listed = [set(one) for one, _, _ in common.get("same_thing", ())]
    assert listed, "no list of the spellings of one thing"
    found, asked = set(), 0
    for category, (head, ends) in ENDS.items():
        doc = _json(LEXICON_REL[category])
        phrases = [*doc["phrases"]]
        phrases += [[text, "sun", keep] for text, keep in doc["sun_words"].items()]
        for text, code, _ in [one for one in phrases if one[2]]:
            shown = {
                end: _shown(_read(category, {"title": head % text + end}))
                for end in ends
            }
            keyed = [end for end in ends if not shown[end].startswith("held")]
            assert keyed, text
            for other, form, _ in phrases:
                if form != code or other == text:
                    continue
                if any({text, other} <= one for one in listed):
                    continue
                for made in _beside(other, text.split()):
                    asked += 1
                    if sorted(made.split()) == sorted(text.split()):
                        continue  # a name has no order
                    title = head % made + keyed[0]
                    if _shown(_read(category, {"title": title})) == shown[keyed[0]]:
                        found.add((text, made))
    assert asked > 400, asked
    left = {
        (text, made)
        for text, made in found
        if not any({text, made} <= one for one in listed)
    }
    assert not left, sorted(left)
    # nor with a word of the name between them, nor where the phrase is said twice
    for one, two in (
        ("Aura Tinted Lip Balm", "Balm Aura Lip Tint"),
        ("Aura Tinted Lip Balm Tinted Lip Balm", "Tinted Aura Lip Balm Lip Tint"),
        ("Aura Eye Pencil", "Pencil Aura Eyeliner"),
        ("Aura Gel Polish", "Gel Aura Nail Polish"),
    ):
        keys = [
            _shown(_read("makeup", {"title": "Nadira %s 265" % text}))
            for text in (one, two)
        ]
        assert not keys[0].startswith("held") and keys[0] != keys[1], keys


def test_category_rules_w27_each_table_of_one_thing_is_in_the_list():
    """Where a table of the lists reads two words as one, ``same_thing`` shows both."""
    common = _json(LEXICON_REL["common"])
    listed = [set(one) for one, _, _ in common.get("same_thing", ())]
    assert listed, "no list of the spellings of one thing"
    groups = [[old, new] for old, new in common["same_words"].items()]
    groups += [*common["units"].values(), *common["area_words"].values()]
    groups += [common[name] for name in ("refill_words", "mini_words", "travel_words")]
    groups.append(common["pan_words_dropped"])
    free = {}
    for word, kept in common["free_from_words"].items():
        free.setdefault(kept, []).append(word + " free")
    groups += free.values()
    wear = common["wear_claim_units"]
    hours = ["24" + unit for unit in wear["spaced_or_glued"]]
    hours += ["24 " + unit for unit in wear["spaced_or_glued"] + wear["spaced"]]
    groups += [hours, ["5%", "5pct"]]
    for group in groups:
        assert len(group) == 1 or any({*group} <= one for one in listed), group
    keys = {
        _shown(_read("makeup", {"title": "Nadira Aura Mascara %s 8ml" % text}))
        for text in hours
    }
    assert len(keys) == 1 and "24h-aura" in min(keys), keys


def test_category_rules_w28_a_phrase_that_stays_whole_in_the_name(monkeypatch):
    """The words of "eye pencil" are one word of the name, and no other wording has it.
    A name of it alone is a name. The form field may say the phrase or a part of it."""
    black = {"title": "Nadira Aura Eye Pencil - Black"}
    key = _paint("aura-eye_pencil", "eyeliner", "n:black", "unread", "none")
    assert _shown(_read("makeup", black)) == key
    for text in ("Eye Pencil", "Eyeliner", "Pencil"):
        assert _shown(_read("makeup", {**black, "form_text": text})) == key, text
    liner = {"title": "Nadira Aura Eyeliner - Black"}
    for text in ("Eye Pencil", "Pencil"):
        shown = _shown(_read("makeup", {**liner, "form_text": text}))
        assert shown == "held form_unknown", text
    alone = _shown(_read("makeup", {"title": "Nadira Eye Pencil - Black"}))
    assert alone == key.replace("aura-", "")
    product = "|".join(key.split("|")[:4])
    for text, state in (
        ("Eye Pencil", "product"),
        ("Eyeliner Pencil", "candidates"),
    ):
        answer = _resolve("makeup", _ask("makeup", "Nadira Aura " + text), (product,))
        assert answer.state == state, (text, answer.state)
    # a reader that writes another phrase than it read holds the listing
    readers = _inside("readers")
    real = readers._phrase_form

    def turns(work, view):
        found = real(work, view)
        joint = readers.JOINT
        turned = work.text.replace(joint.join(("eye", "pencil")), "pencil%seye" % joint)
        assert turned != work.text
        work.text = turned
        return found

    with monkeypatch.context() as patch:
        patch.setattr(readers, "_phrase_form", turns)
        got = _shown(_read("makeup", black))
    assert got == "held shade_or_size_unclear", got
    # the phrase stands at its place while the other readers look at their neighbours:
    # a code right before it is unsure, as before any word that is no known shade
    for text in ("Q7 Eye Pencil", "No. Q7 Eye Pencil", "Shade Q7 Eye Pencil"):
        shown = _shown(_read("makeup", {"title": "Nadira Aura " + text}))
        assert shown == "held shade_or_size_unclear", text
    reading = _read("makeup", {"title": "Nadira Aura Shade Q7 Eye Pencil"})
    assert reading.shade == "c:q7:eye_pencil", reading.shade
    assert reading.fact("shade_name") == ("eye pencil",), reading.facts
    asked = _ask("makeup", "Nadira Aura Shade Q7 Eye Pencil").tokens
    assert asked == ("#eye", "#pencil", "aura"), asked
    # a plus before it joins two words
    shown = _shown(_read("makeup", {"title": "Nadira Aura + Eye Pencil - Black"}))
    assert shown == key, shown
    # the percent is as far from its active as it was
    for title, name in (
        ("Sevru Urea Aura Body Milk 5% 200ml", "5pct-aura-body_milk-urea|body_lotion"),
        ("Sevru 5% Body Milk Aura Urea 200ml", "5pct-aura-body_milk-urea|body_lotion"),
        ("Sevru Urea Body Milk 5% 200ml", "body_milk-urea|body_lotion"),
    ):
        strength = "unread" if name[0] == "5" else "urea_5pct"
        key = "skincare|sevru|%s|200ml|%s|unread|none|retail" % (name, strength)
        assert _shown(_read("skincare", {"title": title})) == key, title
    # a name of the phrase alone is a name in Latin letters
    title = "Sevru Face Wash \u0644\u0644\u0648\u062c\u0647 200ml"
    key = _care("area:face-face_wash", "cleanser", "200ml", "none")
    assert _shown(_read("skincare", {"title": title})) == key
    # no letter of a shop joins two words to such a phrase
    for word in ("EyeXPencil", "Eye\U0001d417Pencil", "Eye&#88;Pencil"):
        title = "Nadira Aura Eyeliner %s - Black" % word
        shown = _shown(_read("makeup", {"title": title}))
        assert shown.split("|")[2:3] == ["aura-eyexpencil"], (word, shown)
    # two words for a sunscreen of which the key would hold one
    for title in ("Sevru Aura Sunscreen Sunblock", "Sevru Aura Sun Gel Sunblock"):
        shown = _shown(_read("skincare", {"title": title + " SPF50 50ml"}))
        assert shown == "held form_unknown", title


def test_category_rules_w23_sheets_patches_and_pieces_are_three_units():
    split = _name("split_variant_key")
    for form in ("Sheet Mask", "Spot Patch"):
        title = "Sevru Calm " + form
        keys = {}
        for unit in ("Sheets", "Patches", "Pieces", "Piece", "Pcs", "Pc"):
            shown = _shown(_read("skincare", {"title": title + " 10 " + unit}))
            fields = {"title": title, "size_value": 10, "size_unit": unit}
            assert _shown(_read("skincare", fields)) == shown, unit
            assert split(shown), shown
            keys[unit] = shown.split("|")[4]
        assert keys == {
            "Sheets": "10sheets",
            "Patches": "10patches",
            **dict.fromkeys(("Pieces", "Piece", "Pcs", "Pc"), "10pcs"),
        }, form
        both = title + " 10 Sheets 10 Pieces"
        assert "multi_size" in _read("skincare", {"title": both}).holds, form


def test_category_rules_w24_the_word_in_before_a_shade():
    """There it says nothing, by an entry of the list ``same_thing``. At any other place
    it is a word of the name."""
    listed = _json(LEXICON_REL["common"]).get("same_thing", ())
    groups = [texts for texts, _, _ in listed]
    assert ["in ivory", "- ivory", "shade ivory"] in groups
    for name in ("Rosal", "Ivory"):
        keys = {
            _shown(_read("makeup", {"title": "Nadira Velvet Lipstick" + sign + name}))
            for sign in (" in ", " - ")
        }
        shade = "n:" + name.lower()
        assert keys == {_paint("velvet", "lipstick", shade, "unread", "unread")}
    for title in (
        "Nadira In Velvet Lipstick - Rosal",
        "Nadira Velvet In Lipstick - Rosal",
    ):
        key = _paint("in-velvet", "lipstick", "n:rosal", "unread", "unread")
        assert _shown(_read("makeup", {"title": title})) == key, title
    assert _shown(_read("skincare", {"title": "Sevru In Calm Cream 50ml"})) == _care(
        "calm-in"
    )
    # behind it stand a place, a number and a shade: the place is none
    title = "Nadira Velvet Eyeliner Made In Italy 128 Natural Beige 1ml"
    shown = _shown(_read("makeup", {"title": title}))
    assert shown.split("|")[2:5] == [
        "in-italy-made-natural-velvet",
        "eyeliner",
        "c:128:beige",
    ]


def test_category_rules_w25_a_plus_in_the_option_text_is_not_lost():
    """ "K5+" is not the shade "K5", wherever it stands."""
    velvet = "Nadira Velvet Foundation 30ml"
    for text in ("K5+", "265+", "265 +", "K5+ Rosal", "Rosal 30ml+"):
        for name in ("option_text", "shade_text"):
            shown = _shown(_read("makeup", {"title": velvet, name: text}))
            is_whole = "30ml+" in shown and name == "shade_text"
            assert is_whole or "shade_or_size_unclear" in shown, (name, text)
    for text, shade in (("K5", "c:k5"), ("Rosal + Varnel", "n:rosal-varnel")):
        shown = _shown(_read("makeup", {"title": velvet, "option_text": text}))
        assert shown == _paint("velvet", shade=shade), text
    answer = _resolve(
        "makeup", _ask("makeup", "Nadira Velvet Foundation K5+"), (VELVET_KEY,)
    )
    assert (answer.state, answer.product_keys) == ("none", ())


def test_category_rules_w29_a_whole_phrase_and_its_words_apart():
    """ "Night Foaming Cleanser" and "Foaming Night Cleanser" may be one product: no
    fact tells them apart, and a run holds the one that says less. A shopper who types
    a part of the phrase is asked, never told that there is nothing."""
    one, other = (
        "Sevru Night Foaming Cleanser 150ml",
        "Sevru Foaming Night Cleanser 150ml",
    )
    for titles in ((one, other), (other, one)):
        sides = [_side("skincare", {"title": title}) for title in titles]
        found = dict(zip(FUNCTIONS, _answers("skincare", *sides)))
        for name in ("same_product", "exact_offer"):
            assert found[name] == "unverified form_refines", (name, found[name])
    listings = [_listing(ref, "skincare", t) for ref, t in (("a", one), ("b", other))]
    _, outcomes = _run("skincare", listings)
    assert outcomes["a"].state == "keyed", outcomes["a"]
    _assert_held(outcomes["b"], "identity_ambiguous")
    for category, title, text in (
        ("makeup", "Nadira Halo Eye Pencil - Black", "Nadira halo pencil"),
        ("makeup", "Nadira Halo Tinted Lip Balm - Rosal", "halo lip balm"),
        ("skincare", "Sevru Halo Face Wash 150ml", "Sevru halo wash"),
        ("skincare", "Sevru Halo Body Milk 200ml", "Sevru halo milk"),
    ):
        product = "|".join(_shown(_read(category, {"title": title})).split("|")[:4])
        answer = _resolve(category, _ask(category, text), (product,))
        assert answer.state == "candidates", (text, answer)
    # a claim stays one word: "oil" is not "oil free"
    product = "skincare|sevru|halo-oil_free|cream"
    asked = _ask("skincare", "Sevru halo oil")
    assert _resolve("skincare", asked, (product,)).state == "none"


def test_category_rules_w30_a_sunblock_beside_the_arabic_sunscreen_is_held():
    """Two words for a sunscreen of which the key would hold one, in two scripts too.
    Each of them alone is read."""
    screen, block = (
        "\u0648\u0627\u0642\u064a \u0634\u0645\u0633",
        "\u0635\u0646 \u0628\u0644\u0648\u0643",
    )
    for word, arabic in (("Sunblock", screen), ("Sunscreen", block)):
        title = "Sevru Aura %s SPF50 50ml" % word
        assert not _shown(_read("skincare", {"title": title})).startswith("held"), word
        shown = _shown(_read("skincare", {"title": title + " " + arabic}))
        assert shown == "held form_unknown", word


def test_category_rules_w31_a_phrase_that_only_the_arabic_text_says():
    """A name whose one word is a phrase in Arabic is not read, whole phrase or not."""
    title = "Sevru \u063a\u0633\u0648\u0644 \u0648\u062c\u0647 200ml"
    assert _shown(_read("skincare", {"title": title})) == "held arabic_unmapped"


def test_category_rules_w32_a_percent_beyond_makeup_remover():
    """The phrase is one word of the name and as wide as its two words. An active on the
    far side of it is too far from the percent, which goes to a nearer one or stays a
    word of the name: the percent before the phrase and behind it give two keys."""
    two, four = "makeup_remover-urea", "aura-makeup_remover-panthenol-shine-urea"
    both = "5pct-makeup_remover-panthenol-urea"
    keys = {}
    for text, name, strength in (
        ("Urea Makeup Remover 5%", "5pct-" + two, "unread"),
        ("5% Makeup Remover Urea", "5pct-" + two, "unread"),
        ("Panthenol Makeup Remover 5% Aura Shine Urea", four, "urea_5pct"),
        ("Urea Makeup Remover 5% Aura Shine Panthenol", four, "panthenol_5pct"),
        ("Urea Panthenol Makeup Remover 5%", both, "unread"),
        ("5% Makeup Remover Panthenol Urea", both, "unread"),
        ("Urea 5% Makeup Remover", two, "urea_5pct"),
        ("Makeup Remover Urea 5%", two, "urea_5pct"),
        ("Urea Shine Aura 5% Makeup Remover Panthenol", four, "urea_5pct"),
        ("Urea Makeup-Remover 5%", "5pct-" + two, "unread"),
        (
            "Urea \u0645\u0632\u064a\u0644 \u0645\u0643\u064a\u0627\u062c 5%",
            "5pct-" + two,
            "unread",
        ),
    ):
        title = {"title": "Sevru %s 200ml" % text}
        shown = keys[text] = _shown(_unheld(_read("skincare", title)))
        wanted = "skincare|sevru|%s|cleanser|200ml|%s|none|none|retail"
        assert shown == wanted % (name, strength), (text, shown)
    assert len(set(keys.values())) == 5, keys


#: a title with a whole phrase, what the form field may say, and what it may not
PHRASE_FIELDS = (
    (
        "makeup",
        "Nadira Aura Gel Polish - Rosal",
        ("Polish", "Gel Polish", "Nail Polish"),
        ("Lacquer", "Matte Polish"),
    ),
    ("makeup", "Nadira Aura Fixing Spray 100ml", ("Spray", "Fixing"), ("Setting",)),
    ("makeup", "Nadira Aura Tinted Lip Balm - Rosal", ("Tinted", "Balm"), ("Gloss",)),
    ("skincare", "Sevru Aura Pimple Patch 36 Patches", ("Patch",), ("Spot",)),
    ("skincare", "Sevru Aura Cleansing Milk 200ml", ("Cleansing", "Milk"), ("Foam",)),
    ("skincare", "Sevru Aura Body Milk 200ml", ("Milk", "Body Milk"), ("Lotion",)),
)


def test_category_rules_w33_a_form_field_that_repeats_a_word_of_the_phrase():
    """It says nothing new: the key is that of the title alone. A word that the phrase
    of the title lacks holds the listing."""
    _taking("read_listing", "form_text")
    for category, title, said, more in PHRASE_FIELDS:
        plain = _shown(_read(category, {"title": title}))
        assert not plain.startswith("held"), title
        for text in said:
            shown = _shown(_read(category, {"title": title, "form_text": text}))
            assert shown == plain, (title, text)
        for text in more:
            shown = _shown(_read(category, {"title": title, "form_text": text}))
            assert shown == "held form_unknown", (title, text)


def test_category_rules_w34_no_sign_of_the_reader_reaches_her_words():
    """The words of a phrase are joined by a low line in every word that is handed
    out, beside a shade that is not clear too."""
    tokens = _ask("makeup", "Nadira Aura Shade Q7 Eye Pencil N5 W").tokens
    assert [word for word in tokens if word != word.lower()] == [], tokens
    assert "eye_pencil" in tokens, tokens


def test_category_rules_w35_a_tinted_line_with_no_sun_word_is_read():
    """A line that is known for a sunscreen, an SPF and "tinted", in every order: the
    title and a shopper's words are read, and nothing raises."""
    parts = ("Halvane Sunveil", "SPF50", "Tinted", "50ml")
    title = "Halvane Sunveil Tinted Sunscreen SPF50 50ml"
    whole = _shown(_read("skincare", {"title": title}))
    assert whole.split("|")[3] == "sunscreen_tinted", whole
    raised, keys = [], set()
    for some in itertools.permutations(parts):
        for end in ("", " - Rosal"):
            text = " ".join(some) + end
            try:
                shown = _shown(_read("skincare", {"title": text}))
                keys.update([shown] if not end and shown[:4] != "held" else [])
                _ask("skincare", text)
            except ValueError as error:
                raised.append((text, str(error)))
    assert raised == [], (len(raised), raised[0])
    assert keys == {whole}, keys
    assert _ask("skincare", " ".join(parts)).forms == ("sunscreen_tinted",)


def test_category_rules_l15_no_arabic_phrase_runs_over_an_and():
    """ "The wash and the scrub" is no exfoliating wash. "And the" or "and for
    the" before any word of a phrase but the first: such a text never has the key of the
    phrase."""
    table, shared, keyed = _json(LEXICON_REL["common"]).get("arabic"), [], 0
    assert table, "no Arabic table"
    for category, title in (
        ("skincare", "Sevru Aura %s 150ml"),
        ("skincare", "Sevru Aura %s SPF50 50ml"),
        ("makeup", "Nadira Aura %s 265 10 g"),
    ):
        for text, *_ in table:
            words = text.split()
            plain = _shown(_read(category, {"title": title % text}))
            if plain.startswith("held"):
                continue
            for place in range(1, len(words)):
                keyed += 1
                for lead in ("\u0648\u0627\u0644", "\u0648\u0644\u0644"):
                    some = words[:place] + [lead + words[place]]
                    more = title % " ".join(some + words[place + 1 :])
                    if _shown(_read(category, {"title": more})) == plain:
                        shared.append((category, ascii(text), place, ascii(lead)))
    assert keyed > 30, keyed
    assert shared == [], (len(shared), shared[:4])
    # nor does an English one
    for category, title in (
        ("skincare", "Sevru Calm Toner and Scrub 150ml"),
        ("skincare", "Sevru Calm Eye and Cream 15ml"),
        ("makeup", "Nadira Velvet Foundation and Powder 265 10 g"),
    ):
        assert _shown(_read(category, {"title": title})) == "held form_unknown", title


def test_category_rules_w36_behind_a_sign_the_word_in_is_a_word_of_the_shade():
    """ "- In Love" and "- Love" are two shades. Without a sign "in" says that a shade
    follows, as the list ``same_thing`` has it, and so does "shade" behind one."""
    title = "Nadira Velvet Lipstick%s"
    for end, shade in (
        (" - In Love", "n:in-love"),
        (" | In Love", "n:in-love"),
        (", In Love", "n:in-love"),
        (" - Fall in Love", "n:fall-in-love"),
        (" - Love", "n:love"),
        (" in Love", "n:love"),
        (" - Shade Love", "n:love"),
        (" - Soft Shade Love", "n:soft-shade-love"),
    ):
        shown = _shown(_read("makeup", {"title": title % end}))
        wanted = _paint("velvet", "lipstick", shade, "unread", "unread")
        assert shown == wanted, (end, shown)
    # the "in" of a place stays with it, with a sign before it and without one
    for sign in (" ", " - "):
        title = "Nadira Velvet Eyeliner%sMade In Italy 128 Natural Beige 1ml" % sign
        shown = _shown(_read("makeup", {"title": title}))
        assert shown.split("|")[2] == "in-italy-made-natural-velvet", shown
        assert shown.split("|")[4] == "c:128:beige", shown
    # a name that ends in "in" was no name, and is none now
    title = "Nadira Velvet Lipstick - Rosal in 5g"
    assert "shade_not_read" in _read("makeup", {"title": title}).holds


#: texts of which each word names no shade: a finish, an edition, a word of sale, or
#: what a shop writes when there is none
NO_SHADES = ("Matte", "Soft Matte", "Original", "New", "Free Delivery")
NO_SHADES += ("N/A", "None", "Not Specified", "Unknown")


def test_category_rules_w37_a_field_that_names_no_shade_gives_none():
    """In the option text, in the field of the shade and at the end of a title. A form
    that requires a shade is held, and no code gives the listing one. The words are not
    lost: the listing is held or its name has them. With one word of a shade the text is
    its name."""
    sure = [
        _listing(ref, "makeup", "Nadira Halo Foundation 265 30ml", CODE_A)
        for ref in "ab"
    ]
    codes = (("gtin", CODE_A),)
    mascara = "Nadira Halo Mascara 8ml"
    plain = _shown(_read("makeup", {"title": mascara}))
    for text in NO_SHADES:
        for sign in (" - ", " | ", ", "):
            for title in (HALO, "Nadira Halo Lipstick"):
                reading = _read("makeup", {"title": title + sign + text})
                assert "shade_not_read" in reading.holds, (title, sign, text)
            reading = _read("makeup", {"title": mascara + sign + text})
            assert reading.shade == "unread", (sign, text, _shown(reading))
            assert _shown(reading) != plain, (sign, text)
    for name in ("option_text", "shade_text"):
        for text in NO_SHADES:
            reading = _read("makeup", {"title": HALO, name: text})
            assert "shade_not_read" in reading.holds, (name, text, _shown(reading))
            other = _read("makeup", {"title": mascara, name: text})
            assert other.shade == "unread", (name, text)
            assert _shown(other) != plain, (name, text)
            asked = _name("Listing")("c", "s3.example.test", reading, codes)
            assert "|" not in _found("makeup", [*sure, asked])[2], (name, text)
        shown = _shown(_read("makeup", {"title": HALO, name: "Rosal Matte"}))
        assert shown == _paint("halo", shade="n:rosal-matte"), name
        # the title prints a number, and the shop names no shade: is it one?
        for text in NO_SHADES:
            title = "Nadira Halo Foundation 265 30ml"
            reading = _read("makeup", {"title": title, name: text})
            assert "shade_or_size_unclear" in reading.holds, (name, text)
        for text in ("Default Title", "default", "-"):
            shown = _shown(_read("makeup", {"title": mascara, name: text}))
            assert shown == plain, (name, text)
        shown = _shown(_read("makeup", {"title": HALO, name: "265 None"}))
        assert shown == _paint("halo-none"), shown


def _uva(reading):
    assert hasattr(reading, "uva"), "a reading does not say its UVA mark (not built)"
    return reading.uva


#: a title and the state of its UVA mark
UVA_STATES = {
    "a_grade": ("Sevru Calm Sunscreen SPF50 PA+++ 50ml", "pa+++"),
    "a_phrase": ("Sevru Calm Sunscreen SPF50 Broad Spectrum 50ml", "broad_spectrum"),
    "both": (
        "Sevru Calm Sunscreen SPF50 PA+++ Broad Spectrum 50ml",
        "pa+++:broad_spectrum",
    ),
    "no_mark": ("Sevru Calm Sunscreen SPF50 50ml", "unread"),
    "two_grades": ("Sevru Calm Sunscreen SPF50 PA+++ PA++++ 50ml", "unread"),
    "a_cream_with_no_spf": ("Sevru Calm Cream 50ml", "unread"),
    "a_serum": ("Sevru Calm Serum 30ml", "none"),
    "a_mark_on_a_serum": ("Sevru Calm Serum PA+++ 30ml", "unread"),
    "a_mascara": ("Nadira Velvet Mascara 8ml", "none"),
}


@pytest.mark.parametrize("name", tuple(UVA_STATES))
def test_category_rules_w40_the_uva_mark_is_printed_none_or_unread(name):
    title, wanted = UVA_STATES[name]
    category = "makeup" if "Nadira" in title else "skincare"
    assert _uva(_read(category, {"title": title})) == wanted


#: phrases for a list that is handed in in memory, in the order of a key
UVA_PHRASES = ("broad spectrum", "full light", "long wave", "wide shield")


def test_category_rules_w79_the_uva_phrases_of_a_key_have_one_order():
    """Two titles that print the same phrases in another order have one key. A key has
    three of them at most: a listing with more is held."""
    lists = {"uva_phrases": [*reversed(UVA_PHRASES)]}
    rules = _with_lists("skincare", lists, brands=HOUSES, **_marks(HOUSES))
    read = _name("read_listing")
    title = "Sevru Calm Sunscreen SPF50 PA+++ %s 50ml"
    for some in itertools.permutations(UVA_PHRASES[1:]):
        for fields in (
            {"title": title % " ".join(some)},
            {"title": title % some[0], "spf_text": "SPF50 " + " ".join(some[1:])},
        ):
            reading = read(rules, **fields)
            marks = "pa+++:full_light:long_wave:wide_shield"
            assert _uva(reading) == marks, (some, reading.uva)
            wanted = _care("calm", "sunscreen", spf="spf50:" + marks)
            assert _shown(reading) == wanted, (some, _shown(reading))
    for some in itertools.permutations(UVA_PHRASES):
        for fields in (
            {"title": title % " ".join(some)},
            {"title": title % some[0], "spf_text": "SPF50 " + " ".join(some[1:])},
        ):
            reading = read(rules, **fields)
            assert reading.holds == ("spf_not_read",), (some, _shown(reading))
            assert (reading.spf, _uva(reading)) == ("unread", "unread"), some
    # one phrase printed twice is one
    shown = _shown(read(rules, title=title % " ".join(UVA_PHRASES[:3] * 2)))
    marks = "spf50:pa+++:broad_spectrum:full_light:long_wave"
    assert shown == _care("calm", "sunscreen", spf=marks), shown


def test_category_rules_w41_a_key_says_the_uva_mark_too():
    """The value of a key is that of the reading it came from, and a text that is no
    variant key has none. A mark handed in beside a key that lacks it differs from a
    side without one; a key that shows its mark needs none handed in."""
    uva_mark = _name("uva_mark")
    for row, reading in _keyed_titles():
        key = _name("variant_key")(reading)
        assert uva_mark(_rules(row["category"]), key) == _uva(reading), row["id"]
    odd = CALM_VARIANT.replace("cream", "jelly")
    for text in ("", CALM_KEY, "calm", None, odd):
        assert uva_mark(_rules("skincare"), text) == "", text
    key = "skincare|sevru|calm|sunscreen|50ml|unread|%s|none|retail"
    marks = (("uva_mark", "pa++++"),)
    marked = _side("skincare", {"key": key % "spf50", "marks": marks})
    plain = _side("skincare", {"title": "Sevru Calm Sunscreen SPF50 50ml"})
    found = _both_ways("skincare", marked, plain)
    assert found[4] == "unverified printed_marks_differ"
    stored = _side("skincare", {"key": key % "spf50:pa+++"})
    read = _side("skincare", {"title": UVA_STATES["a_grade"][0]})
    assert _both_ways("skincare", stored, read)[4] == PROVEN


def test_category_rules_w42_a_gift_is_a_set_and_no_twin_pack():
    """The set is held, the single beside it keeps its key under one code too."""
    gift = " + Free Cleanser 30ml"
    for tail, wanted in (
        (gift, "held set"),
        (" with free pouch", "held set"),
        (" Twin Pack", "held multi_pack"),
        (" Twin Pack" + gift, "held set,multi_pack"),
    ):
        shown = _shown(_read("skincare", {"title": CALM["title"] + tail}))
        assert shown == wanted, (tail, shown)
    listings = [_calm(ref, "Cream 50ml", CODE_A) for ref in "ab"]
    listings.append(_calm("c", "Cream 50ml" + gift, CODE_A))
    found = _found("skincare", listings)
    assert found == [CALM_VARIANT, CALM_VARIANT, "set"]


def test_category_rules_w43_two_sizes_with_a_plus_between_them_are_a_set():
    """The word of the hold says so. A choice of sizes is no set, nor are several of
    one, nor is one amount in two units; what was held stays held."""
    title = "Sevru Calm Cream %s"
    for text in ("50ml + 30ml", "30ml + 50ml", "50ml+30ml", "50 ml + 100 ml"):
        reading = _read("skincare", {"title": title % text})
        assert reading.hold == "set", (text, reading.holds)
    for text, wanted in (
        ("50ml / 30ml", "multi_size"),
        ("50ml or 30ml", "multi_size"),
        ("50ml, 30ml", "multi_size"),
        ("50ml | 30ml", "multi_size"),
        ("50ml 30ml", "multi_size"),
        ("50ml Pack of 3", "multi_pack"),
    ):
        reading = _read("skincare", {"title": title % text})
        assert tuple(reading.holds) == (wanted,), text
    # a plus at another place of the title makes no set of a choice
    for text in (
        "Calm+ Cream 50ml / 30ml",
        "Calm Sunscreen SPF50+ 50ml / 30ml",
        "Calm Sunscreen 50ml / 30ml SPF50 PA+++",
        "Oak + Clover Cream 50ml / 30ml",
    ):
        reading = _read("skincare", {"title": "Sevru " + text})
        assert tuple(reading.holds) == ("multi_size",), (text, reading.holds)
    # nor do a second product behind the plus, a word between the sizes or a "duo"
    both = ("multi_pack", "multi_size")
    for text, wanted in (
        ("Sevru Calm Sunscreen SPF50 45ml + Eye Cream 15ml", ("multi_size",)),
        ("Sevru Calm Cream 50ml + Rich 30ml", ("multi_size",)),
        ("Sevru Calm Cream 50ml & 30ml", ("multi_size",)),
        ("Sevru Calm Cream 50ml and 30ml", ("multi_size",)),
        ("Sevru Calm Cream Duo 50ml + 30ml", both),
        ("Nadira Halo Eyeshadow Duo 1.5g + 2.5g", both),
        ("Nadira Halo Mascara Duo 8ml + 4ml", both),
    ):
        category = "makeup" if "Nadira" in text else "skincare"
        reading = _read(category, {"title": text})
        assert tuple(reading.holds) == wanted, (text, reading.holds)
    shown = _shown(_read("skincare", {"title": title % "50ml + 1.7 fl oz"}))
    assert shown == "held shade_or_size_unclear", shown


def test_category_rules_w44_a_plus_apart_from_its_spf_is_not_passed_over():
    """ "SPF 50 + Invisible" may be SPF 50+, and "PA + + +" is no "PA+". A plus between
    two words of the name joins them, wherever the SPF stands."""
    for text in (
        "Sunscreen SPF 50 + Invisible",
        "Sunscreen SPF50 + Niacinamide",
        "Sunscreen SPF50 PA + + + Dune",
        "Sunscreen SPF50 PA++ + Rich",
    ):
        reading = _read("skincare", {"title": "Sevru Aqua %s 50ml" % text})
        assert "spf_not_read" in reading.holds, (text, _shown(reading))
        assert reading.uva == "unread", (text, reading.uva)
    shown = _shown(_read("skincare", {"title": "Sevru Sunscreen SPF50+ + Rich 50ml"}))
    assert shown == _care("rich", "sunscreen", spf="spf50+")
    shown = _shown(
        _read("skincare", {"title": "Sevru Aqua SPF50 Oak + Clover Sunscreen 50ml"})
    )
    assert shown == _care("aqua-clover-oak", "sunscreen", spf="spf50")


def test_category_rules_w45_the_word_plus_before_a_form_or_a_claim():
    """There it is a word of the name. Behind the SPF it is its plus only before a size,
    a sign or the end."""
    for text, key in (
        ("Day SPF30 Plus Cream 50ml", _care("day-plus", spf="spf30")),
        (
            "Calm SPF30 Plus Oil Free Lotion 50ml",
            _care("calm-oil_free-plus", "lotion", spf="spf30"),
        ),
        ("Day Cream SPF30 Plus 50ml", _care("day", spf="spf30+")),
        ("Day Cream SPF30 Plus - 50ml", _care("day", spf="spf30+")),
        ("Day Cream 50ml SPF30 Plus", _care("day", spf="spf30+")),
    ):
        shown = _shown(_read("skincare", {"title": "Sevru " + text}))
        assert shown == key, (text, shown)


def test_category_rules_w46_what_is_absent_stands_in_one_word_of_the_name():
    """ "Talc free mica" is no "mica free talc". The word that binds and the word it
    stands with are one word."""
    for text, name in (
        ("Talc Free Mica", "mica-talc_free"),
        ("Mica Free Talc", "mica_free-talc"),
        ("Talc-Free Mica", "mica-talc_free"),
        ("No Talc With Mica", "mica-no_talc-with"),
        ("No Mica With Talc", "no_mica-talc-with"),
        ("Mica Without Talc", "mica-without_talc"),
        ("Non Greasy Mica", "mica-non_greasy"),
        ("Not Greasy Mica", "mica-not_greasy"),
        ("No Talc Without Mica", "no_talc-without_mica"),
        ("Free From Talc", "free_from_talc"),
        ("No B5 Q10", "no_b5-q10"),
        ("No Q10 B5", "b5-no_q10"),
        ("Not Free From Talc", "free_from_talc-not"),
    ):
        shown = _shown(_read("skincare", {"title": "Sevru %s Cream 50ml" % text}))
        assert shown == _care(name), (text, shown)
    # a claim behind the form is the same claim
    ends = [_calm("a", "Cream Talc Free 50ml"), _calm("b", "Talc Free Cream 50ml")]
    found = {_shown(_unheld(one.reading)) for one in ends}
    assert found == {_care("calm-talc_free")}, found
    # in a run the name is as long as its words are: "talc" may be "talc free"
    rows = [_calm("a", "Talc Cream 50ml"), _calm("b", "Talc Free Cream 50ml")]
    assert _found("skincare", rows) == [
        "identity_ambiguous",
        _care("calm-talc_free"),
    ]
    asked = _ask("skincare", "Sevru Calm Talc")
    assert (
        _resolve("skincare", asked, ("skincare|sevru|calm-talc_free|cream",)).state
        == "candidates"
    )
    # it is a name in Latin letters beside an Arabic form
    cream = "\u0643\u0631\u064a\u0645"
    shown = _shown(_read("skincare", {"title": "Sevru Talc Free %s 50ml" % cream}))
    assert shown == _care("talc_free"), shown
    # "free delivery" is read by the list of the words of sale, and binds nothing
    for title in (
        CALM["title"] + " Free Delivery",
        "Sevru Free Delivery Calm Cream 50ml",
        "Sevru Calm Free Delivery Cream 50ml",
    ):
        shown = _shown(_unheld(_read("skincare", {"title": title})))
        assert shown == _care("calm-delivery-free"), (title, shown)
    # the name of a shade is no name of the product: its words stay as they are
    for text in ("No Shame", "Rebel Without Cause", "Not Sorry", "Stress Free"):
        wanted = _paint(
            "velvet", "lipstick", "n:" + text.lower().replace(" ", "-"), "unread"
        )
        title = "Nadira Velvet Lipstick"
        for fields in (
            {"title": title + " - " + text},
            {"title": title, "option_text": text},
            {"title": title, "shade_text": text},
        ):
            assert _shown(_read("makeup", fields)) == wanted, fields
    # a word that binds and stands with none holds nothing
    for text in ("Free", "No", "Without"):
        title = "Sevru Calm Cream %s 50ml" % text
        shown = _shown(_unheld(_read("skincare", {"title": title})))
        assert not shown.startswith("held"), (text, shown)


#: two words that say what is absent, of which each binds a word of its own
TWICE = (
    "Talc Free Mica Free",
    "No Talc No Mica",
    "Without Talc Without Mica",
    "Non Greasy Non Sticky",
    "Not Greasy Not Sticky",
    "Free From Talc Free From Mica",
    "Talc Free Free",
)


def test_category_rules_w52_a_word_that_binds_twice_is_held():
    """A name holds the word once, whatever it is bound to."""
    for text in TWICE:
        for title in ("Sevru Calm %s Cream 50ml", "Sevru Calm Cream %s 50ml"):
            shown = _shown(_read("skincare", {"title": title % text}))
            assert shown == "held shade_or_size_unclear", (title, text, shown)
    for text in ("No", "Non", "Not Tinted"):
        shown = _shown(_read("skincare", {"title": "Sevru Calm %s Cream 50ml" % text}))
        assert shown == "held form_unknown", (text, shown)


def test_category_rules_w48_an_arabic_word_that_a_line_or_a_shade_says():
    """The word of a line, or of the shade, says nothing of the product: the Arabic one
    beside it is written into the name."""
    liquid, face = "\u0633\u0627\u0626\u0644", "\u0644\u0644\u0648\u062c\u0647"
    title = "Nadira Velvet Eyeshadow %s - Liquid Gold"
    shown = _shown(_read("makeup", {"title": title % liquid}))
    key = _paint("liquid-velvet", "eyeshadow", "n:liquid-gold", "unread", "none")
    assert shown == key, shown
    fields = {"title": "Nadira Velvet Eyeshadow " + liquid}
    shown = _shown(_read("makeup", {**fields, "option_text": "Liquid Gold"}))
    assert shown == key
    lines = LINES + (("face silk", "sevru", False),)
    title = {"title": "Sevru Face Silk Cream %s 50ml" % face}
    reading = _read("skincare", title, lines=lines)
    assert reading.area == "face", _shown(reading)
    assert "area:face" in reading.tokens
    title = "Nadira Velvet Eyeshadow - Liquid Gold " + liquid
    shown = _shown(_read("makeup", {"title": title}))
    assert shown == key.replace("liquid-velvet", "velvet"), shown


def test_category_rules_w49_a_fact_that_the_title_denies_from_afar_is_held():
    """ "Not suitable for face" names no face sunscreen, "refill not included" sells no
    refill. A claim beside an area or a pack denies neither."""
    for category, title in (
        ("skincare", "Sevru Aqua Sunscreen SPF50 Not Suitable for Face 50ml"),
        ("makeup", "Nadira Halo Foundation 265 30ml Refill Not Included"),
    ):
        reading = _read(category, {"title": title})
        assert "form_unknown" in reading.holds, (title, _shown(reading))
    for text, key in (
        ("Oil Free Face Cream 50ml", _care("area:face-oil_free")),
        ("No Talc Face Cream 50ml", _care("area:face-no_talc")),
        ("Not Greasy Face Cream 50ml", _care("area:face-not_greasy")),
        ("Non Greasy Hand Cream 50ml", _care("non_greasy", "hand_cream")),
        ("Not Greasy Calm Cream Refill 50ml", _care("calm-not_greasy", pack="refill")),
    ):
        shown = _shown(_read("skincare", {"title": "Sevru " + text}))
        assert shown == key, (text, shown)


#: a denial that stands apart from what it denies
DENIED = (
    ("skincare", "Sevru Aqua Sunscreen SPF50 Not Suitable for Hands and Nails 50ml"),
    ("skincare", "Sevru Calm Cream Not Recommended for the Eyes 50ml"),
    ("skincare", "Sevru Calm Cream 50ml Travel Size Not Included"),
    ("makeup", "Nadira Halo Mascara Mini Not Included 8ml"),
)


def test_category_rules_w53_not_reaches_an_area_and_a_pack_word():
    """ "Not", one word, "for" and an area; or a pack word right before "not": the fact
    is not read, and the listing is held. "Non comedogenic for face" denies no face."""
    for category, title in DENIED:
        reading = _read(category, {"title": title})
        assert "form_unknown" in reading.holds, (title, _shown(reading))
    title = "Sevru Non Comedogenic for Face Cream 50ml"
    reading = _read("skincare", {"title": title})
    assert not reading.holds and reading.area == "face", _shown(reading)
    # what is denied is no fact of the held reading either
    readings = [_read(category, {"title": title}) for category, title in DENIED]
    assert [reading.area for reading in readings[:2]] == ["unread"] * 2
    assert [reading.pack for reading in readings[2:]] == ["retail"] * 2


def test_category_rules_w50_a_house_an_option_and_a_plus_that_say_more():
    """The form is not read from the words of a house; an area in the option text that
    is another one than the title's holds, and so does a plus glued to the front of a
    word."""
    house = {"brand_text": "Cream Dune"}
    soap = _read("skincare", {"title": "Cream Dune Calm Soap 50ml", **house})
    assert "form_unknown" in soap.holds, _shown(soap)
    lotion = _read("skincare", {"title": "Cream Dune Calm Lotion 50ml", **house})
    assert lotion.form == "lotion" and not lotion.holds, _shown(lotion)
    for name in ("Lotion Dune", "Sunscreen Dune"):
        fields = {"title": name + " Calm Gel 50ml", "brand_text": name}
        gel = _read("skincare", fields)
        assert gel.form == "gel" and gel.holds == ("form_unknown",), _shown(gel)
    for title, option in (
        ("Sevru Calm Face Cream 50ml", "Body"),
        ("Sevru Calm Body Lotion 200ml", "Hand"),
    ):
        reading = _read("skincare", {"title": title, "option_text": option})
        assert "form_unknown" in reading.holds, (title, option, _shown(reading))
    shown = _shown(_read("skincare", {"title": "Sevru Calm +C Cream 50ml"}))
    assert shown.startswith("held"), shown
    shown = _shown(_read("skincare", {"title": "Sevru Calm + C Cream 50ml"}))
    assert shown == _care("c-calm")


def test_category_rules_w54_a_field_that_repeats_a_claim_says_nothing_new():
    """The form field with the claim of the title in the same words, and a shade field
    whose words stand in the name. A claim that the title lacks, and a part of one,
    hold."""
    _taking("read_listing", "form_text")
    for category, title in (
        ("skincare", "Sevru Calm %s Cream 50ml"),
        ("makeup", "Nadira Halo %s Foundation 265 30ml"),
    ):
        form = title.split()[3]
        for claim in ("Talc Free", "No Talc", "Non Greasy", "Free From Talc"):
            fields = {"title": title % claim}
            plain = _shown(_read(category, fields))
            assert not plain.startswith("held"), claim
            for text in (claim, claim + " " + form, claim.replace(" ", "-")):
                shown = _shown(_read(category, {**fields, "form_text": text}))
                assert shown == plain, (claim, text, shown)
            for text in ("Mica Free " + form, claim.split()[0]):
                shown = _shown(_read(category, {**fields, "form_text": text}))
                assert shown == "held form_unknown", (claim, text, shown)
    for title, text, wanted in (
        ("Sevru Stress Free Balm 50ml", "Stress Free Balm", None),
        ("Sevru Non Greasy Cream 50ml", "Non Greasy Cream", None),
        # "oil free" is a claim of the list: the field is held, as it was
        ("Sevru Oil Free Cream 50ml", "Oil Free Cream", "held form_unknown"),
        ("Sevru Talc Free Cream 50ml", "Talc Free Lotion", "held form_unknown"),
        ("Sevru Talc Free Cream 50ml", "Talc Free Mica Cream", "held form_unknown"),
    ):
        wanted = wanted or _shown(_read("skincare", {"title": title}))
        shown = _shown(_read("skincare", {"title": title, "form_text": text}))
        assert shown == wanted, (title, text, shown)
    mascara = "Nadira Halo Mascara 8ml"
    for text, word in (("Not Available", "not_available"), ("No Name", "no_name")):
        shown = _shown(_read("makeup", {"title": mascara, "shade_text": text}))
        assert shown == _paint("halo-" + word, "mascara", "unread", "8ml", "none")


def test_category_rules_w55_a_house_with_a_form_word_beside_a_sunscreen():
    """The sunscreen is read by its own words: the "balm" of the house says nothing.
    Where the house gave the texture the title is held."""
    for house in ("Balm Dune", "Serum Dune", "Dune Toner"):
        for form, code in (("Sun Milk", "milk"), ("Sun Gel", "gel")):
            fields = {"title": "%s Calm %s SPF50 50ml" % (house, form)}
            shown = _shown(_read("skincare", {**fields, "brand_text": house}))
            wanted = ["calm", "sunscreen_" + code, "50ml"]
            assert shown.split("|")[2:5] == wanted, (fields, shown)
    fields = {
        "title": "Serum Dune Calm Sunscreen SPF50 50ml",
        "brand_text": "Serum Dune",
    }
    assert "form_unknown" in _read("skincare", fields).holds


def test_category_rules_w56_a_plus_apart_in_the_field_of_the_spf():
    """ "50 +" in the field may be 50+, as in a title, and "PA + + +" is no "PA+", also
    where the title prints the SPF too."""
    title = "Sevru Calm Sunscreen 50ml"
    for text in ("50 +", "SPF 50 +", "50 PA++ +", "50 PA + + +", "50 + PA+++"):
        for one in (title, title.replace("50ml", "SPF50 50ml")):
            reading = _read("skincare", {"title": one, "spf_text": text})
            assert "spf_not_read" in reading.holds, (one, text, _shown(reading))
            assert reading.uva == "unread", (one, text, reading.uva)
    for text, spf in (
        ("50", "spf50"),
        ("50+", "spf50+"),
        ("50+ PA+++", "spf50+:pa+++"),
    ):
        shown = _shown(_read("skincare", {"title": title, "spf_text": text}))
        assert shown == _care("calm", "sunscreen", spf=spf), (text, shown)


def test_category_rules_w57_an_idle_option_keys_no_title_that_binds_twice():
    """One word that says what is absent stands in the name and in the shade of the
    title. An option text that names no shade does not settle which is which."""
    for title in (
        "Nadira Halo Talc Free Lipstick - Stress Free",
        "Nadira Halo No Talc Mascara 8ml - No Shame",
    ):
        for name in ("option_text", "shade_text"):
            shown = _shown(_read("makeup", {"title": title, name: "Matte"}))
            assert shown == "held shade_or_size_unclear", (title, name, shown)
    fields = {"title": "Nadira Halo Lipstick - Stress Free", "option_text": "Matte"}
    shown = _shown(_read("makeup", fields))
    wanted = _paint("halo-matte", "lipstick", "n:stress-free", "unread", "unread")
    assert shown == wanted, shown


def test_category_rules_w58_how_far_a_denial_an_option_and_an_area_reach():
    """ "For your face" is denied as "for the face" is. The "body" of an option text is
    a word of the shade where the form has shades. A shower gel is no gel cleanser."""
    title = "Sevru Calm Cream Not Suitable for Your Face 50ml"
    assert "form_unknown" in _read("skincare", {"title": title}).holds
    fields = {"title": "Nadira Halo Face Foundation 30ml", "option_text": "Body Beige"}
    shown = _shown(_read("makeup", fields))
    assert shown == _paint("area:face-halo", shade="n:body-beige"), shown
    sides = _titles(
        "skincare", "Sevru Calm Gel Cleanser 200ml", "Sevru Calm Shower Gel 200ml"
    )
    assert _both_ways("skincare", *sides) == OTHER_FORM


def test_category_rules_w59_a_house_with_a_tint_or_a_texture_of_a_sunscreen():
    """The house says neither that the sunscreen is tinted nor what its texture is. A
    title that only the house calls so is held, and is never the tinted one."""
    title = "%s Calm %s SPF50 50ml"
    for house, said, form in (
        ("Tinted Fen", "Tinted Sunscreen", "sunscreen_tinted"),
        ("Milk Fen", "Sun Milk", "sunscreen_milk"),
        ("Milk Fen", "Sunscreen Milk", "sunscreen_milk"),
        ("Fen Stick", "Sunscreen Stick", "sunscreen_stick"),
    ):
        fields = {"title": title % (house, "Sunscreen"), "brand_text": house}
        assert _read("skincare", fields).holds == ("form_unknown",), house
        fields["title"] = title % (house, said)
        shown = _shown(_read("skincare", fields))
        assert shown.split("|")[2:4] == ["calm", form], (house, shown)
    # a line that is known for a sunscreen names it with an SPF alone
    line = (("halvane sunveil", "tinted fen", True),)
    houses = (("tinted fen", ("tinted fen",)),)
    fields = {"title": "Tinted Fen Halvane Sunveil SPF50 50ml"}
    reading = _read("skincare", fields, brands=houses, lines=line)
    assert reading.holds == ("form_unknown",), _shown(reading)
    # where no field names the house, "tinted fen sunscreen" may be a tinted one of Fen
    for said in ("Sunscreen", "Tinted Sunscreen"):
        fields = {"title": title % ("Tinted Fen", said)}
        reading = _read("skincare", fields, brands=houses)
        assert reading.holds, (said, _shown(reading))
    # no sunscreen is asked for either
    fields = {"title": "Milk Fen Calm Cream 50ml", "brand_text": "Milk Fen"}
    shown = _shown(_read("skincare", fields))
    assert shown == _care("calm").replace("sevru", "fen+milk"), shown


def test_category_rules_w60_free_of_and_no_added_bind_the_word_behind_them():
    """ "Free of talc with mica" is not "free of mica with talc", and the word before
    says nothing of it. "Talc and mica free" binds its last word alone: a limit."""
    for text, name in (
        ("Calm Free of Talc With Mica", "calm-free_of_talc-mica-with"),
        ("Calm Free of Mica With Talc", "calm-free_of_mica-talc-with"),
        ("Calm Free-of Talc", "calm-free_of_talc"),
        ("Calm No Added Talc With Mica", "calm-mica-no_added_talc-with"),
        ("Calm No Added Mica With Talc", "calm-no_added_mica-talc-with"),
        ("Calm No Added", "calm-no_added"),
        ("Talc and Mica Free", "and-mica_free-talc"),
    ):
        shown = _shown(_read("skincare", {"title": "Sevru %s Cream 50ml" % text}))
        assert shown == _care(name), (text, shown)
    # the claim of the one is not said by the other
    sides = _titles(
        "skincare",
        "Sevru Calm Free of Talc With Mica Cream 50ml",
        "Sevru Calm Free of Mica With Talc Cream 50ml",
    )
    found = _both_ways("skincare", *sides)
    assert found[0] != ONE and not found[4].startswith("proven"), found
    # a form field with a part of the claim holds nothing: its words are in the title
    for claim, parts in (
        ("Free of Talc", ("Free of Cream", "Talc Cream", "Free of Talc Cream")),
        ("No Added Talc", ("No Added Cream", "Added Talc Cream", "No Added Talc")),
    ):
        fields = {"title": "Sevru Calm %s Cream 50ml" % claim}
        plain = _shown(_read("skincare", fields))
        for text in parts:
            shown = _shown(_read("skincare", {**fields, "form_text": text}))
            assert shown == plain, (claim, text, shown)
        reading = _read("skincare", {**fields, "form_text": "Mica Cream"})
        assert "form_unknown" in reading.holds, (claim, _shown(reading))
    # with nothing behind it that can be absent the words stay as they are
    title = "Sevru Calm Cream Free of 50ml"
    shown = _shown(_unheld(_read("skincare", {"title": title})))
    assert shown == _care("calm-free-of"), shown


def test_category_rules_w61_a_percent_is_no_word_that_is_absent():
    """ "10%free" and "no 5%free" bind nothing: the percent stays a word of the name."""
    for text, name in (
        ("Calm Cream 10%Free", "10pct-calm-free"),
        ("Calm Cream 10% Free", "10pct-calm-free"),
        ("Calm 2.5%Free Cream", "2.5pct-calm-free"),
        ("Calm Cream No 5%Free", "5pct-calm-free-no"),
        ("Calm Cream 10%Talc Free", "10pct-calm-talc_free"),
    ):
        title = "Sevru %s 50ml" % text
        shown = _shown(_unheld(_read("skincare", {"title": title})))
        assert shown == _care(name), (text, shown)


def test_category_rules_w62_a_size_parts_the_sign_from_the_word_in():
    """ "- Waterproof 1ml in Black": the shade is black, as it is with no sign. With no
    size between them all that stands behind the sign is the shade."""
    for end, name, shade in (
        (" - Waterproof 1ml in Black", "velvet-waterproof", "n:black"),
        (" Waterproof 1ml in Black", "velvet-waterproof", "n:black"),
        (" | Waterproof 1ml Shade Black", "velvet-waterproof", "n:black"),
        (" 1ml - Fall in Love", "velvet", "n:fall-in-love"),
        (" - 1ml Fall in Love", "velvet", "n:fall-in-love"),
        (" - Fall in Love 1ml", "velvet", "n:fall-in-love"),
        # a cost of the rule: the comma is a sign
        (" 1ml, Long Lasting in Rosal", "velvet", "n:long-lasting-in-rosal"),
    ):
        shown = _shown(_read("makeup", {"title": "Nadira Velvet Eyeliner" + end}))
        assert shown == _paint(name, "eyeliner", shade, "1ml", "none"), (end, shown)


def test_category_rules_w63_an_arabic_word_beside_a_palette_or_the_word_in():
    """The "liquid" of the shade does not say the Arabic one before it, on a palette and
    behind "in" as behind a sign: it is written into the name, or the title is held."""
    liquid = "\u0633\u0627\u0626\u0644"
    for title in (
        "Nadira Velvet Eyeshadow %s in Liquid Gold",
        "Nadira Velvet Eyeshadow %s Shade Liquid Gold",
        "Nadira Velvet Palette %s - Liquid Gold",
        "Nadira Velvet Palette %s in Liquid Gold",
    ):
        plain = _shown(_read("makeup", {"title": " ".join((title % "").split())}))
        assert not plain.startswith("held"), (title, plain)
        shown = _shown(_unheld(_read("makeup", {"title": title % liquid})))
        parts = plain.split("|")
        parts[2] = "liquid-" + parts[2]
        assert shown == "|".join(parts), (title, shown)
    fields = {"title": "Nadira Velvet Palette " + liquid, "option_text": "Liquid Gold"}
    shown = _shown(_unheld(_read("makeup", fields)))
    assert shown.split("|")[2] == "liquid-velvet", shown
    # a word of a pan behind the sign is one of the shade, and no place of the form
    for title, name in (
        ("Nadira Velvet Eyeshadow %s - Liquid Gold Duo", "eyeshadow-liquid-velvet"),
        ("Nadira Velvet Eyeshadow %s - Liquid Gold Trio", "eyeshadow-liquid-velvet"),
        ("Nadira Velvet Eyeshadow %s in Liquid Gold Quad", "eyeshadow-liquid-velvet"),
        ("Nadira Velvet Palette %s - Liquid Gold Duo", "liquid-palette-velvet"),
    ):
        plain = _shown(_read("makeup", {"title": " ".join((title % "").split())}))
        assert not plain.startswith("held"), (title, plain)
        shown = _shown(_unheld(_read("makeup", {"title": title % liquid})))
        assert shown.split("|")[2] == name, (title, shown)
        assert shown != plain, title
    # said in the name it is said
    title = "Nadira Velvet Liquid Eyeshadow %s in Gold" % liquid
    shown = _shown(_read("makeup", {"title": title}))
    assert shown.split("|")[2] == "liquid-velvet", shown


def test_category_rules_w64_none_beside_the_code_of_the_other_text():
    """ "None" in the field of the shade, or in the option text, is no word of the shade
    that the other one names. It is a word of the name, as in "265 None"."""
    for text, name in (("None", "halo-none"), ("Unknown", "halo-unknown")):
        for one, other in (
            ("shade_text", "option_text"),
            ("option_text", "shade_text"),
        ):
            for code, shade in (("265 Rosal", "c:265:rosal"), ("265", "c:265")):
                fields = {"title": HALO, one: text, other: code}
                shown = _shown(_read("makeup", fields))
                assert shown == _paint(name, shade=shade), (fields, shown)
    for fields in ({"shade_text": "N/A"}, {"option_text": "N/A"}):
        other = "option_text" if "shade_text" in fields else "shade_text"
        reading = _read("makeup", {"title": HALO, **fields, other: "265 Rosal"})
        assert "shade_or_size_unclear" in reading.holds, _shown(reading)


def test_category_rules_w65_a_title_that_does_not_include_a_refill():
    """The foundation is no refill: the pack word is not read, and the title is held."""
    for text in (
        "Does Not Include Refill",
        "Not Including a Refill",
        "Does Not Include the Travel Size",
        "Not Includes Mini",
    ):
        reading = _read("makeup", {"title": HALO.replace("30ml", "265 30ml ") + text})
        assert "form_unknown" in reading.holds, (text, _shown(reading))
        assert reading.pack == "retail", (text, reading.pack)
    title = "Nadira Halo Foundation 265 30ml Refill Includes Mirror"
    assert _read("makeup", {"title": title}).pack == "refill"


def test_category_rules_w66_a_plus_glued_to_a_word_behind_a_bracket():
    """ "(+C)" and "/+C" are not "C", as "+C" is not. The plus of an SPF, of a mark or
    behind a bracket is another one."""
    for text in ("(+C)", "/+C", "[+C]", "+C"):
        shown = _shown(_read("skincare", {"title": "Sevru Calm %s Cream 50ml" % text}))
        assert shown.startswith("held"), (text, shown)
    for text, key in (
        ("Calm (C) Cream", _care("c-calm")),
        ("Calm (C)+B5 Cream", _care("b5-c-calm")),
        ("Calm Sunscreen SPF50+PA+++", _care("calm", "sunscreen", spf="spf50+:pa+++")),
    ):
        shown = _shown(_read("skincare", {"title": "Sevru %s 50ml" % text}))
        assert shown == key, (text, shown)


def test_category_rules_w67_the_word_in_of_a_shade_before_a_number():
    """ "- In Love 265 Matte" and "- Love 265 Matte" are two shades of one product. The
    "in" of a place, or behind "made", is none of a shade."""
    title = "Nadira Velvet Lipstick - %s"
    for text, name, shade in (
        ("In Love 265 Matte", "matte-velvet", "c:265:in-love"),
        ("Love 265 Matte", "matte-velvet", "c:265:love"),
        ("Fall In Love 265 Matte", "matte-velvet", "c:265:fall-in-love"),
        ("Rosal Made In Italy 265 Matte", "in-italy-made-matte-velvet", "c:265:rosal"),
        ("Rosal In Stock 265 Matte", "in-matte-stock-velvet", "c:265:rosal"),
    ):
        shown = _shown(_read("makeup", {"title": title % text}))
        wanted = _paint(name, "lipstick", shade, "unread", "unread")
        assert shown == wanted, (text, shown)


def test_category_rules_w68_a_place_behind_the_word_in_names_no_shade():
    """ "- Rosal Made in Italy" is no shade of that name, nor is "- Love in Matte": no
    name stands behind the last "in", so none is read, and a lipstick is held."""
    title = "Nadira Velvet %s"
    for end in ("Rosal Made in Italy", "Love in Matte", "Rosal in None"):
        for sign in (" - ", " | ", ", "):
            reading = _read("makeup", {"title": title % ("Lipstick" + sign + end)})
            assert "shade_not_read" in reading.holds, (sign, end, _shown(reading))
    shown = _shown(
        _read("makeup", {"title": title % "Eyeliner 1ml - Rosal Made in Italy"})
    )
    name = "in-italy-made-rosal-velvet"
    assert shown == _paint(name, "eyeliner", "unread", "1ml", "none"), shown


def test_category_rules_w69_a_house_whose_name_holds_a_word_that_binds():
    """The "free" of the house "Free Fen" says nothing of what is absent, so it is not
    the "free" of "talc free" said twice. A title that binds twice itself is held."""
    title = "%s Halo Talc Free %s"
    houses = HOUSES + (("free fen", ("free fen",)), ("no fen", ("no fen",)))
    for house, form, option, name in (
        ("Free Fen", "Blush", "Matte", "halo-matte-talc_free"),
        ("Free Fen", "Lipstick", "Matte", "halo-matte-talc_free"),
        ("Free Fen", "Lipstick", "New", "halo-new-talc_free"),
    ):
        fields = {"title": title % (house, form) + " - Rosal", "option_text": option}
        spf = "none" if form == "Blush" else "unread"
        wanted = _paint(name, form.lower(), "n:rosal", "unread", spf)
        shown = _shown(_read("makeup", fields, houses))
        assert shown == wanted.replace("nadira", "free-fen"), (fields, shown)
    fields = {"title": "No Fen Halo No Talc Lipstick - Rosal", "option_text": "Matte"}
    shown = _shown(_read("makeup", {**fields, "brand_text": "No Fen"}))
    wanted = _paint("halo-matte-no_talc", "lipstick", "n:rosal", "unread", "unread")
    assert shown == wanted.replace("nadira", "fen+no"), shown
    fields = {"title": title % ("Free Fen", "Lipstick") + " - Stress Free"}
    shown = _shown(_read("makeup", {**fields, "option_text": "Matte"}, houses))
    assert shown == "held shade_or_size_unclear", shown


def test_category_rules_w70_a_palette_with_its_house_behind_the_form():
    """The house at the end has the word of the form that the title has too: the title
    is read as it is with the house in front. A house with the word of another form
    holds."""
    wanted = "makeup|blush+dune|blush-halo|multi_pan|unread|unread|none|retail"
    for title in (
        "Blush Dune Halo Blush Palette",
        "Halo Blush Palette - Blush Dune",
        "Halo Blush Palette | Blush Dune",
        "Halo Blush Palette by Blush Dune",
    ):
        fields = {"title": title, "brand_text": "Blush Dune"}
        shown = _shown(_read("makeup", fields))
        key = (
            wanted.replace("blush-halo", "blush-by-halo") if " by " in title else wanted
        )
        assert shown == key, (title, shown)
    for title in ("Halo Blush Palette - Bronzer Dune", "Bronzer Dune Blush Palette"):
        fields = {"title": title, "brand_text": "Bronzer Dune"}
        reading = _read("makeup", fields)
        assert "form_unknown" in reading.holds, (title, _shown(reading))


def test_category_rules_w71_in_love_beside_in_stock():
    """ "- In Love In Stock 265" and "- Love In Stock 265" are two shades of one number.
    One "in" is that of the stock, and nobody says that the other one is no word of the
    shade: the first is held, and the second one is read as before."""
    title = "Nadira Velvet Lipstick - %s 265 Matte"
    for place, name in (
        ("In Stock", "in-matte-stock-velvet"),
        ("Made In Italy", "in-italy-made-matte-velvet"),
        ("Made In Italy In Stock", "in-italy-made-matte-stock-velvet"),
    ):
        shown = _shown(_read("makeup", {"title": title % ("Love " + place)}))
        wanted = _paint(name, "lipstick", "c:265:love", "unread", "unread")
        assert shown == wanted, (place, shown)
        other = _shown(_read("makeup", {"title": title % ("In Love " + place)}))
        assert other == UNCLEAR, (place, other)


# --- the list of a product's shades


#: the values of the shade option of a lipstick
SHADES = ("Rosal", "Toffee")


def _lips(name, shade, size="unread"):
    return _paint(name, "lipstick", shade, size, "unread")


def _listed(title, shades, option=""):
    fields = {"title": "Nadira " + title, "shades": shades, "option_text": option}
    return _shown(_read("makeup", fields))


NOT_READ = "held shade_not_read"
UNCLEAR = "held shade_or_size_unclear"
#: a word behind the form word beside the list, on a form that must have a shade
BOTH = "held shade_or_size_unclear,shade_not_read"
#: a list that must key no listing by itself: the title, the option text, the list, and
#: the answer, which is that without the list or a hold
WRONG_LISTS = {
    "a_finish_or_an_edition": (
        ("Velvet Lipstick Matte", "", ("Matte", "Dewy"), NOT_READ),
        ("Velvet Lipstick - Matte", "", ("Matte", "Dewy"), NOT_READ),
        ("Velvet Lipstick - New", "", ("New", "Rosal"), BOTH),
        ("Velvet Lipstick Matte", "Matte", ("Matte", "Dewy"), NOT_READ),
    ),
    "a_word_of_another_list_or_the_house": (
        ("Velvet Lipstick Oil", "", ("Oil", "Rosal"), BOTH),
        ("Velvet Lipstick - Nadira", "", ("Nadira", "Rosal"), NOT_READ),
        ("Velvet Lipstick Oil", "Oil", ("Oil", "Rosal"), UNCLEAR),
        ("Velvet Lipstick 3.5 g", "", ("3.5 g", "7 g"), NOT_READ),
        ("Velvet Lipstick - Blush", "Blush", ("Blush", "Rosal"), UNCLEAR),
        # a sign of its own, and an active, which may stand behind the form word
        ("Velvet Lipstick Silk+", "Silk+", ("Silk+", "Rosal"), UNCLEAR),
        (
            "Velvet Lipstick Retinol",
            "Retinol",
            ("Retinol", "Rosal"),
            _lips("retinol-velvet", "n:retinol"),
        ),
    ),
    # a value with a form word, a claim or an active of either category in it is no
    # plain name of a shade: it does not leave the title, and what is left there holds
    "a_word_of_the_lists_of_either_category": (
        (
            "Velvet Lipstick Cream Beige",
            "Cream Beige",
            ("Cream Beige", "Rosal"),
            UNCLEAR,
        ),
        ("Velvet Lipstick Cream Beige", "", ("Cream Beige", "Rosal"), BOTH),
        (
            "Velvet Lipstick Natural Rose",
            "Natural Rose",
            ("Natural Rose", "Rosal"),
            UNCLEAR,
        ),
        (
            "Velvet Lipstick Lightweight Rose",
            "Lightweight Rose",
            ("Lightweight Rose", "Rosal"),
            UNCLEAR,
        ),
        ("Velvet Lipstick Toner Rose", "Toner Rose", ("Toner Rose", "Rosal"), UNCLEAR),
        ("Velvet Lipstick Lip Rose", "Lip Rose", ("Lip Rose", "Rosal"), UNCLEAR),
    ),
    "no_value_at_all": (
        ("Velvet Lipstick Default Title", "", ("", "Default Title"), NOT_READ),
        ("Velvet Lipstick - Default Title", "", ("", "Default Title"), NOT_READ),
        ("Velvet Lipstick - N/A", "", ("N/A", "Rosal"), BOTH),
        ("Velvet Lipstick", "Default Title", ("", "Default Title"), NOT_READ),
    ),
    "a_value_in_arabic_letters": (
        (
            "Velvet Lipstick \u0631\u0648\u0632\u0627\u0644",
            "",
            ("\u0631\u0648\u0632\u0627\u0644", "Rosal"),
            BOTH,
        ),
        (
            "Velvet Lipstick \u0631\u0648\u0632\u0627\u0644",
            "Rosal",
            ("\u0631\u0648\u0632\u0627\u0644", "Rosal"),
            UNCLEAR,
        ),
        (
            "Velvet Lipstick \u0631\u0648\u0632\u0627\u0644",
            "\u0631\u0648\u0632\u0627\u0644",
            ("\u0631\u0648\u0632\u0627\u0644", "Rosal"),
            UNCLEAR,
        ),
    ),
    "a_part_of_a_value_or_of_the_place": (
        ("Velvet Lipstick Dune Rose", "", ("Rose", "Rosal"), BOTH),
        ("Halo Foundation 265 Velvet 30ml", "", ("Velvet Rose", "Rosal"), UNCLEAR),
        ("Velvet Lipstick Dune Rose", "Rose", ("Rose", "Rosal"), UNCLEAR),
        ("Velvet Lipstick Rosal Night", "Rosal", SHADES, UNCLEAR),
        ("Velvet Lipstick Matte Rosal", "Rosal", SHADES, UNCLEAR),
    ),
    "a_value_that_is_a_word_of_the_name": (
        ("Velvet Lipstick Velvet", "", ("Velvet", "Rosal"), BOTH),
        ("Matte Lipstick Velvet", "", ("Velvet", "Rosal"), BOTH),
        ("Matte Lipstick Velvet", "Velvet", ("Velvet", "Rosal"), UNCLEAR),
        # the words of a form are no name either
        ("Brow Pencil Velvet", "Velvet", ("Velvet", "Rosal"), UNCLEAR),
        (
            "Brow Pencil",
            "Velvet",
            ("Velvet", "Rosal"),
            _paint("pencil", "brow", "n:velvet", "unread", "none"),
        ),
        ("Blush Duo Velvet", "Velvet", ("Velvet", "Rosal"), UNCLEAR),
        ("Brow Gel+ Velvet", "Velvet", ("Velvet", "Rosal"), UNCLEAR),
        ("Dune Lipstick Dune Rose", "Dune Rose", ("Dune Rose", "Rosal"), UNCLEAR),
    ),
    "a_list_of_another_product_or_two_shades": (
        ("Velvet Lipstick - Rosal", "Toffee", SHADES, UNCLEAR),
        ("Velvet Lipstick Rosal", "Toffee", SHADES, UNCLEAR),
        ("Velvet Lipstick Rosal", "Rosal", ("Cinnabar", "Toffee"), UNCLEAR),
        ("Velvet Lipstick", "Rosal", ("Cinnabar", "Toffee"), UNCLEAR),
        ("Velvet Lipstick Dune Rose", "Rose", ("Rose", "Dune Rose"), UNCLEAR),
    ),
}


@pytest.mark.parametrize("name", tuple(WRONG_LISTS))
def test_category_rules_w88_a_list_of_shades_that_is_no_help(name):
    """A value counts whole, and only when it can be nothing but a shade. One that is
    passed over stays in the title, and behind the form word it holds beside the rest of
    the list. A list that does not hold the listing's own option is the list of another
    product."""
    for title, option, shades, wanted in WRONG_LISTS[name]:
        shown = _listed(title, shades, option)
        assert shown == wanted, (title, option, shades, shown)


def test_category_rules_w89_the_order_and_the_kind_of_the_list_say_nothing():
    """One answer for a tuple, a list and a set, in any order. An empty value is passed
    over, and a list with a value that is no text is not read: held. With every value
    passed over nothing is held for the list, and an option that the list has is no
    other shade, whatever word it is."""
    for title, option, wanted in (
        ("Velvet Lipstick - Dune Rose", "", _lips("velvet", "n:dune-rose")),
        ("Velvet Lipstick", "Dune Rose", _lips("velvet", "n:dune-rose")),
        ("Velvet Lipstick", "", NOT_READ),
    ):
        for values in itertools.permutations(("Rose", "Dune Rose", "Rosal")):
            for kind in (tuple, list, set, frozenset):
                shown = _listed(title, kind(values), option)
                assert shown == wanted, (title, kind, values, shown)
        assert _listed(title, None, option) == wanted, title
        held = BOTH if wanted == NOT_READ else UNCLEAR
        for odd in (5, "Dune Rose", (5, "Rose", None, "Dune Rose")):
            shown = _listed(title, odd, option)
            assert shown == held, (title, odd, shown)
    # here the answer hangs on the list
    title = "Velvet Lipstick Dune Rose"
    shown = _listed(title, None, "Dune Rose")
    assert shown == _lips("dune-rose-velvet", "n:dune-rose"), shown
    for odd in (5, "Dune Rose", (5, None)):
        shown = _listed(title, odd, "Dune Rose")
        assert shown == UNCLEAR, (odd, shown)
    for values in itertools.permutations(("", "Rose", " ", "Dune Rose")):
        for kind in (tuple, list, set, frozenset):
            shown = _listed(title, kind(values), "Dune Rose")
            assert shown == _lips("velvet", "n:dune-rose"), (kind, values, shown)
    for option, shades in (
        ("Rosal", ("Matte", "Oil")),
        ("Rosal", ("", "Default Title")),
        ("Oil", ("Oil", "Rosal")),
    ):
        shown = _listed("Velvet Lipstick", shades, option)
        assert shown == _lips("velvet", "n:" + option.lower()), (option, shades, shown)
    # a name behind the sign that the list does not have is read as without the list
    shown = _listed("Velvet Lipstick - Cinnabar", SHADES)
    assert shown == _lips("velvet", "n:cinnabar"), shown
    # a form word of makeup is no plain name of a shade on a sunscreen either
    title = "Sevru Calm Tinted Sunscreen SPF50 50ml Blush Rose"
    for option in ("Blush Rose", ""):
        fields = {"title": title, "option_text": option}
        fields["shades"] = ("Blush Rose", "Rosal")
        shown = _shown(_read("skincare", fields))
        assert shown == UNCLEAR, (option, shown)


#: the end of a title that says the shade again, with the size and the name that it has
#: when no list is handed in. An empty name: beside the list the title is held, since
#: "plush" is the name's or the shade's
SAID_AGAIN = (
    ("Velvet Lipstick Rosal", "velvet", "unread", "rosal-velvet"),
    ("Velvet Lipstick - Rosal", "velvet", "unread", "rosal-velvet"),
    ("Velvet Lipstick in Rosal", "velvet", "unread", "in-rosal-velvet"),
    ("Velvet Lipstick Shade Rosal", "velvet", "unread", "rosal-shade-velvet"),
    ("Velvet Lipstick 3.5 g Rosal", "velvet", "3.5g", "rosal-velvet"),
    ("Velvet Lipstick - Rosal 3.5 g", "velvet", "3.5g", "rosal-velvet"),
    ("Velvet Lipstick Plush - Rosal", "", "unread", "plush-rosal-velvet"),
    # signs behind it
    ("Velvet Lipstick Rosal - 3.5 g", "velvet", "3.5g", "rosal-velvet"),
    ("Velvet Lipstick (Rosal)", "velvet", "unread", "rosal-velvet"),
    ("Velvet Lipstick Rosal.", "velvet", "unread", "rosal-velvet"),
)


def test_category_rules_w90_a_shade_that_the_title_says_again():
    """The option text, or the field, and the end of the title say one value of the
    list: the title's words are no word of the name, so each shade is no product of its
    own."""
    for title, name, size, _ in SAID_AGAIN:
        for field in ("option_text", "shade_text"):
            fields = {"title": "Nadira " + title, "shades": SHADES, field: "Rosal"}
            shown = _shown(_read("makeup", fields))
            wanted = _lips(name, "n:rosal", size) if name else UNCLEAR
            assert shown == wanted, (title, field, shown)
    shown = _listed("Velvet Lipstick Dune Rose", ("Dune Rose", "Rosal"), "Dune Rose")
    assert shown == _lips("velvet", "n:dune-rose"), shown
    # an option that says the size or the pack too names the same shade
    for option, wanted in (
        ("Rosal / 3.5 g", _lips("velvet", "n:rosal", "3.5g")),
        ("3.5 g / Rosal", _lips("velvet", "n:rosal", "3.5g")),
        (
            "Rosal / Refill",
            _lips("velvet", "n:rosal").replace("retail", "refill"),
        ),
    ):
        shown = _listed("Velvet Lipstick", SHADES, option)
        assert shown == wanted, (option, shown)
    shown = _listed("Velvet Lipstick - Rosal", SHADES, "3.5 g")
    assert shown == _lips("velvet", "n:rosal", "3.5g"), shown
    # a line that is handed in is a word of the name
    shown = _listed("Nim Halo Lipstick Rosal", SHADES, "Rosal")
    assert shown == _lips("halo-nim", "n:rosal"), shown
    # the word of a sunscreen phrase is none, also when it stays in the name
    title = "Sevru Sunblock Tinted SPF50 50ml Velvet"
    fields = {"title": title, "option_text": "Velvet", "shades": ("Velvet", "Rosal")}
    shown = _shown(_read("skincare", fields))
    assert shown == UNCLEAR, shown
    # with a plus or a percent behind it the word is another one
    for title in ("Velvet Lipstick Rosal+", "Velvet Lipstick Rosal %"):
        shown = _listed(title, SHADES, "Rosal")
        assert shown == UNCLEAR, (title, shown)


def test_category_rules_w91_without_the_list_the_title_keeps_its_words():
    """Nobody says then that the word is a shade: it stays a word of the name."""
    for title, _, size, name in SAID_AGAIN:
        for fields in ({}, {"shades": ()}):
            fields = {"title": "Nadira " + title, "option_text": "Rosal", **fields}
            shown = _shown(_read("makeup", fields))
            assert shown == _lips(name, "n:rosal", size), (title, shown)
    # nor does anybody say that the number is that of the shade
    for shades in ((), ("",)):
        shown = _listed("Velvet Foundation 265 Rosal 30ml", shades, "Rosal")
        assert shown == UNCLEAR, shown


def test_category_rules_w92_a_value_with_the_word_in():
    """The "in" of "Fall in Love" stands inside a value of the list, so it is no sign of
    a shade "Love". With no other sign and no option the list alone proves nothing. The
    option, or a sign before the whole value, makes it the shade. Beside the list a word
    that is left behind the form word holds too."""
    shades = ("Fall in Love", "Rosal")
    shown = _listed("Halo Lipstick Fall in Love", shades)
    assert shown == BOTH, shown
    for title in (
        "Halo Lipstick Night Fall in Love",
        "Halo Lipstick (Fall in Love)",
        "Halo Lipstick Fall in Love.",
        "Halo Lipstick Fall in Love - 3.5 g",
        "Halo Lipstick Fall in Love Matte",
        # a price or a closed number behind it, also where a form may have no shade
        "Halo Mascara 8ml Fall in Love 5 BD",
        "Halo Mascara 8ml Fall in Love BD",
        "Halo Mascara 8ml Fall in Love 1/2 Night",
        # there too the words are the shade's or the name's, and no text says which
        "Halo Mascara Fall in Love 8ml",
        "Halo Love Mascara Fall in Love 8ml",
        "Halo Mascara 8ml (Fall in Love) Matte",
        # also when another sign of the title stands behind it
        "Halo Mascara Fall in Love 8ml - Waterproof",
        "Halo Mascara Fall in Love 8ml, Made in Italy",
        "Halo Love Mascara Fall in Love 8ml | Nadira",
    ):
        shown = _listed(title, shades)
        assert shown == BOTH, (title, shown)
    # a sign that stands in no value, or a list without the value, is no doubt of that
    for title, values in (
        ("Halo Mascara 8ml Made in Italy - Waterproof", shades),
        ("Halo Mascara Rosal 8ml, Made in Italy", shades),
        ("Halo Mascara Fall in Love 8ml - Waterproof", ("Velvet", "Rosal")),
    ):
        shown = _listed(title, values)
        assert shown == UNCLEAR, (title, values, shown)
    reading = _read(
        "makeup",
        {"title": "Nadira Halo Mascara 8ml Fall in Love 5 BD", "shades": shades},
    )
    assert reading.fact("shade_name") == ("love 5 bd",), reading.facts
    # so it is with the word "shade", and with a list whose values print their number
    for title, values in (
        ("Halo Eye Pencil Night Shade", ("Night Shade", "Rosal")),
        ("Halo Lipstick Fall in Love", ("12 Fall in Love", "14 Rosal")),
        ("Halo Lipstick in Fall in Love", ("12 Fall in Love", "14 Rosal")),
        ("Halo Mascara Fall in Love 8ml", ("12 Fall in Love", "14 Rosal")),
        ("Halo Eye Pencil Night Shade Rose", ("Night Shade Rose", "Rosal")),
    ):
        shown = _listed(title, values)
        assert shown == BOTH, (title, values, shown)
    shown = _listed("Halo Lipstick Fall in Love", shades, "Fall in Love")
    assert shown == _lips("halo", "n:fall-in-love"), shown
    shown = _listed("Halo Lipstick - Fall in Love", shades)
    assert shown == _lips("halo", "n:fall-in-love"), shown
    for sign in ("in", "Shade"):
        shown = _listed("Halo Lipstick %s Fall in Love" % sign, shades)
        assert shown == _lips("halo", "n:fall-in-love"), (sign, shown)
    # and an option says which where a form may have no shade
    shown = _listed("Halo Mascara Fall in Love 8ml", shades, "Fall in Love")
    wanted = _paint("halo", "mascara", "n:fall-in-love", "8ml", "none")
    assert shown == wanted, shown
    # behind a separator "in" is a word of the shade, and the list knows another one
    # behind it: which is it? A size between the two parts them
    shades = ("Velvet", "Rosal")
    for title in (
        "Halo Lipstick - Love in Velvet",
        "Halo Lipstick | Love in Velvet 3.5 g",
        "Halo Lipstick - 3.5 g Love in Velvet",
        "Halo Mascara 8ml - Love in Velvet",
    ):
        shown = _listed(title, shades)
        assert shown == BOTH, (title, shown)
    # the option or the field says one of the two readings, the title has both
    for title in (
        "Halo Lipstick - Love in Velvet",
        "Halo Lipstick - Love Shade Velvet",
        "Halo Lipstick - Love, Velvet",
        "Halo Lipstick | Love, Velvet",
        "Halo Lipstick in Love - Velvet 3.5 g",
    ):
        for field in ("option_text", "shade_text"):
            fields = {"title": "Nadira " + title, "shades": shades, field: "Velvet"}
            shown = _shown(_read("makeup", fields))
            assert shown == BOTH, (title, field, shown)
    # an option that says more than the value too
    shown = _listed("Halo Lipstick - Love in Velvet", shades, "265 Velvet")
    assert shown == BOTH, shown
    # words that name no shade are not between them, nor is one before the first sign
    for title, wanted in (
        ("Halo Lipstick Love - Velvet", UNCLEAR),
        ("Halo Lipstick - Matte - Velvet", _lips("halo-matte", "n:velvet")),
        ("Halo Lipstick Made in Italy - Velvet", UNCLEAR),
    ):
        shown = _listed(title, shades, "Velvet")
        assert shown == wanted, (title, shown)
    shown = _listed("Halo Lipstick - Love in Velvet", ())
    assert shown == _lips("halo", "n:love-in-velvet"), shown
    for title, name in (
        ("Halo Mascara - Waterproof 8ml in Velvet", "halo-waterproof"),
        ("Halo Mascara Waterproof 8ml in Velvet", "halo-waterproof"),
        # "night" is a word of the name or of the shade
        ("Halo Mascara - Night 8ml Waterproof in Velvet", ""),
        ("Halo Mascara 8ml Night in Velvet", ""),
        ("Halo Mascara 8ml - Night - Velvet", ""),
    ):
        shown = _listed(title, shades)
        wanted = _paint(name, "mascara", "n:velvet", "8ml", "none")
        assert shown == (wanted if name else UNCLEAR), (title, shown)


def test_category_rules_w93_a_number_with_the_name_of_its_shade():
    """The title prints the number with the name that the option says: that is its
    shade. With another name, or with a number alone, nobody says so. A number before
    the name says that a shade stands there: no option is needed."""
    title = "Velvet Foundation 265 Rosal 30ml"
    key = _paint("velvet", shade="c:265:rosal")
    shown = _listed(title, SHADES)
    assert shown == key, shown
    for field in ("option_text", "shade_text"):
        fields = {"title": "Nadira " + title, "shades": SHADES, field: "Rosal"}
        shown = _shown(_read("makeup", fields))
        assert shown == key, (field, shown)
    for one, option in (
        (title, "Toffee"),
        ("Velvet Foundation 265 30ml", "Rosal"),
        # a name behind the sign that the list does not have
        ("Velvet Foundation 30ml - 265 Night", "Rosal"),
    ):
        shown = _listed(one, SHADES, option)
        assert shown == UNCLEAR, (one, option, shown)
    # the field and the option are both asked
    fields = {"title": "Nadira Velvet Lipstick 265 Rosal 3.5 g", "shades": SHADES}
    for field, option, wanted in (
        ("Rosal", "Rosal", _lips("velvet", "c:265:rosal", "3.5g")),
        ("Rosal", "Toffee", UNCLEAR),
        ("Toffee", "Rosal", UNCLEAR),
    ):
        said = {"shade_text": field, "option_text": option}
        shown = _shown(_read("makeup", {**fields, **said}))
        assert shown == wanted, (field, option, shown)
    # whatever the title prints, with a list and without: no word of the option goes to
    # the name of the product
    for one in ("Halo Mascara 8ml", "Halo Lipstick", "Halo Velvet Lipstick"):
        for values in ((), ("Velvet", "Rosal"), ("Matte", "Oil")):
            said = {"title": "Nadira " + one, "shades": values}
            for field, option in (("Rosal", "Velvet"), ("Velvet", "265 Rosal")):
                said.update(shade_text=field, option_text=option)
                shown = _shown(_read("makeup", said))
                assert shown == UNCLEAR, (one, values, option, shown)
    # a number in one and a name in the other are one shade, but where the list has
    # another name for the number; and a finish is no word of a shade
    for values, field, option, wanted in (
        ((), "265", "Rosal", _lips("halo", "c:265:rosal")),
        ((), "Rosal", "265", _lips("halo", "c:265:rosal")),
        (("265 Rosal", "270 Toffee"), "265", "Rosal", _lips("halo", "c:265:rosal")),
        (("265 Fen", "Rosal"), "265", "Rosal", UNCLEAR),
        (("265 Fen", "Rosal"), "Rosal", "265", UNCLEAR),
        ((), "Rosal", "Rosal Matte", _lips("halo-matte", "n:rosal")),
    ):
        said = {"title": "Nadira Halo Lipstick", "shades": values}
        said.update(shade_text=field, option_text=option)
        shown = _shown(_read("makeup", said))
        assert shown == wanted, (values, field, option, shown)
    # also before the form word
    fields.update(title="Nadira Velvet 5N Rosal Lipstick 3.5 g")
    for option, wanted in (
        ("Rosal", _lips("velvet", "c:5n:rosal", "3.5g")),
        ("Toffee", UNCLEAR),
    ):
        said = {"shade_text": "Rosal", "option_text": option}
        shown = _shown(_read("makeup", {**fields, **said}))
        assert shown == wanted, (option, shown)
    # the number of the field is that of the title, and the name of the option is not
    said = {"shade_text": "5N", "option_text": "Toffee"}
    shown = _shown(_read("makeup", {**fields, **said}))
    assert shown == UNCLEAR, shown
    # as the option with the number and the name is read
    shown = _listed(title, ("265 Rosal", "310 Toffee"), "265 Rosal")
    assert shown == key, shown


def test_category_rules_w94_a_value_before_the_form_stays_in_the_name():
    """ "Velvet Rosal Lipstick" may be the name of a line. The word stays, and the
    reading says that it is a value of the list. Without the list it does not."""
    title = "Velvet Rosal Lipstick"
    assert _listed(title, SHADES) == NOT_READ
    fields = {"title": "Nadira " + title, "option_text": "Rosal"}
    for shades, wanted in ((SHADES, ("rosal",)), ((), ())):
        reading = _read("makeup", {**fields, "shades": shades})
        shown = _shown(reading)
        assert shown == _lips("rosal-velvet", "n:rosal"), (shades, shown)
        assert reading.fact("shade_in_name") == wanted, (shades, reading.facts)
    fields = {"title": "Nadira Dune Rose Mascara 8ml", "shades": ("Dune Rose", "Oil")}
    found = _read("makeup", fields).fact("shade_in_name")
    assert found == ("dune rose",), found
    # the "in" or the "shade" of such a value is no sign of a shade either
    love, night = ("Fall in Love", "Rosal"), ("Night Shade", "Rosal")
    for title, shades, wanted in (
        (
            "Calm Fall in Love Mascara 8ml",
            love,
            _paint("calm-fall-in-love", "mascara", "unread", "8ml", "none"),
        ),
        (
            "Calm Fall in Love Mascara 8ml",
            ("12 Fall in Love", "14 Rosal"),
            _paint("calm-fall-in-love", "mascara", "unread", "8ml", "none"),
        ),
        (
            "Calm Fall in Love Mascara 8ml - Waterproof",
            love,
            _paint("calm-fall-in-love-waterproof", "mascara", "unread", "8ml", "none"),
        ),
        (
            "Night Shade Eye Pencil 1 g",
            night,
            _paint("eye_pencil-night-shade", "eyeliner", "unread", "1g", "none"),
        ),
        (
            "Fall in Love Duo 12 g",
            love,
            _paint("duo-fall-in-love", "multi_pan", "unread", "12g", "none"),
        ),
        ("Fall in Love 1/2 Duo", love, NOT_READ),
    ):
        shown = _listed(title, shades)
        assert shown == wanted, (title, shades, shown)
    # in a title that has no form word nobody says where the name ends
    shown = _listed("Calm Fall in Love", love, "Mascara 8ml")
    assert shown == NOT_READ + ",one_form_word", shown


def test_category_rules_w99_the_list_alone_proves_nothing(monkeypatch):
    """ "Dusk Lipstick Velvet" may be the product "Dusk Velvet". Beside a list a word
    behind the form word that nothing explains is the name's or the shade's, and no text
    says which: held. An option that says the value makes it the shade, one that says
    another value holds."""
    title, shades = "Dusk Lipstick Velvet", ("Velvet", "Rosal")
    found = [_listed(title, shades), _listed(title, ())]
    assert found == [BOTH, NOT_READ], found
    for one in (
        "Velvet Lipstick V2",
        "Velvet Lipstick for Women",
        "Velvet Lipstick Nim Halo",
        "Halo Mascara Night 8ml",
        "Halo Blush Palette Night 12 g",
        "Halo Blush Duo Night 12 g",
    ):
        shown = _listed(one, SHADES, "Rosal")
        assert shown == UNCLEAR, (one, shown)
        shown = _listed(one, (), "Rosal")
        assert "|" in shown, (one, shown)
    # a finish, hours, an SPF, a pack and an active are explained, and so is every word
    # before the form word
    for one, wanted in (
        ("Velvet Lipstick Matte - Rosal", _lips("matte-velvet", "n:rosal")),
        ("Velvet Lipstick 24H - Rosal", _lips("24h-velvet", "n:rosal")),
        ("Velvet Lipstick Retinol", _lips("retinol-velvet", "n:rosal")),
        (
            "Velvet Lipstick SPF15 Refill - Rosal",
            _paint("velvet", "lipstick", "n:rosal", "unread", "spf15", "refill"),
        ),
        ("V2 Velvet Lipstick - Rosal", _lips("v2-velvet", "n:rosal")),
    ):
        shown = _listed(one, SHADES, "Rosal")
        assert shown == wanted, (one, shown)
    # with the form word in the option text no word stands behind it: the listing is
    # held for its one form word, and not for a word that is not clear
    shown = _listed("Halo Velvet Night", SHADES, "Mascara 8ml")
    assert shown == "held one_form_word", shown
    # an option text that says the form word of the title again takes no question away:
    # the title keeps its form word as a word of the name, and nobody says why
    for one, option in (
        ("Halo Lipstick Night", "Lipstick Rosal"),
        ("Halo Night Lipstick", "Lipstick Rosal"),
        ("Halo Mascara Night 8ml", "Mascara 8ml"),
    ):
        shown = _listed(one, SHADES, option)
        assert shown == UNCLEAR, (one, option, shown)
    # a form word inside a line is none, and nor is one beside the pan word of the title
    lines = LINES + (("powder silk", "nadira", False),)
    fields = {"title": "Nadira Powder Silk", "option_text": "Lipstick Rosal"}
    shown = _shown(_read("makeup", {**fields, "shades": SHADES}, lines=lines))
    assert shown == "held one_form_word", shown
    shown = _listed("Halo Blush Duo 4 g", SHADES, "Rosal")
    assert shown == _paint(
        "blush-duo-halo", "multi_pan", "n:rosal", "4g", "none"
    ), shown
    # the texture that a tinted sunscreen prints is no word behind its form word
    for one, name in (
        ("Day Tinted Sunscreen Fluid SPF50 45ml", "day-fluid"),
        ("Day Tinted Sun Milk SPF50 45ml", "day-milk"),
        ("Day Fluid Tinted Sunscreen SPF50 45ml", "day-fluid"),
    ):
        for end, shade in (("", "n:rosal"), (" - Rosal", "n:rosal")):
            fields = {"title": "Sevru " + one + end, "option_text": "Rosal"}
            shown = _shown(_read("skincare", {**fields, "shades": SHADES}))
            key = "skincare|sevru|%s|sunscreen_tinted|45ml|unread|spf50|%s|retail"
            assert shown == key % (name, shade), (one, end, shown)
    # a value between "sunscreen" and "tinted" stands behind the form word too
    for option in ("Velvet", "Rosal", ""):
        for one in ("Sunscreen Velvet Tinted", "Sunscreen Velvet Tinted Fluid"):
            fields = {"title": "Sevru Calm %s SPF50 50ml" % one, "option_text": option}
            shown = _shown(_read("skincare", {**fields, "shades": shades}))
            assert shown == UNCLEAR, (one, option, shown)
    fields = {"title": "Sevru Velvet Sunscreen Matte Tinted SPF50 50ml"}
    fields.update(option_text="Velvet", shades=shades)
    shown = _shown(_read("skincare", fields))
    key = "skincare|sevru|matte-velvet|sunscreen_tinted|50ml|unread|spf50|n:velvet"
    assert shown == key + "|retail", shown
    # a digit of a decimal is no value there either
    for some in (("2", "7"), ("5", "7")):
        fields = {"title": "Sevru Calm Sunscreen 2.5 Tinted SPF50 50ml", "shades": some}
        shown = _shown(_read("skincare", fields))
        key = "skincare|sevru|2.5-calm|sunscreen_tinted|50ml|unread|spf50|unread|retail"
        assert shown == key, (some, shown)
    shown = _listed(title, shades, "Velvet")
    assert shown == _lips("dusk", "n:velvet"), shown
    shown = _listed(title, shades, "Rosal")
    assert shown == UNCLEAR, shown
    # the shade field is asked as the option is
    for one, field in (
        ("Velvet Lipstick - Rosal", "Toffee"),
        ("Velvet Lipstick", "Cinnabar"),
    ):
        fields = {"title": "Nadira " + one, "shades": SHADES, "shade_text": field}
        shown = _shown(_read("makeup", fields))
        assert shown == UNCLEAR, (one, field, shown)
    # both must say what the title says
    fields = {"title": "Nadira Velvet Lipstick Rosal", "shades": SHADES}
    fields.update(shade_text="Rosal", option_text="Toffee")
    shown = _shown(_read("makeup", fields))
    assert shown == UNCLEAR, shown
    # a bracket, or a separator before the size, hides no other value
    for one in ("Velvet Lipstick (Toffee)", "Velvet Lipstick Toffee - 3.5 g"):
        shown = _listed(one, SHADES, "Rosal")
        assert shown == UNCLEAR, (one, shown)
    # nor does a word or a number before it, or a finish behind it; the values of the
    # list may print their number
    numbered, known = ("265 Rosal", "270 Toffee"), ("265 Fen", "Rosal")
    readers, seen = _inside("readers"), []
    assert hasattr(readers, "_has_another_value"), "no other value is asked (not built)"
    has_another_value = readers._has_another_value

    def asked(*args):
        seen.append(has_another_value(*args))
        return seen[-1]

    monkeypatch.setattr(readers, "_has_another_value", asked)
    for one, values, option in (
        ("Velvet Lipstick 265 (Rosal)", SHADES, "Toffee"),
        ("Velvet Lipstick Night Rosal", SHADES, "Toffee"),
        ("Velvet Lipstick Rosal Night", SHADES, "Toffee"),
        ("Velvet Lipstick Rosal Matte", SHADES, "Toffee"),
        ("Velvet Palette Night Rosal", SHADES, "Toffee"),
        ("Velvet Duo Night Rosal", SHADES, "Toffee"),
        ("Velvet Lipstick Toffee", numbered, "265 Rosal"),
        ("Velvet Lipstick Toffee", numbered, "Rosal"),
        ("Velvet Lipstick Toffee", numbered, "265"),
        ("Velvet Lipstick Dune Rose Toffee", ("Dune Rose", "Toffee"), "Dune Rose"),
        ("Velvet Lipstick Toffee", numbered, "128"),
        # the list has another name for the number
        ("Velvet Lipstick Rosal", known, "265"),
        ("Velvet Lipstick - Rosal", known, "265"),
        # also where the title joins the number to that other name
        ("Velvet Lipstick 265 Rosal", ("265", "Rosal"), "265"),
    ):
        for field in ("option_text", "shade_text"):
            seen.clear()
            fields = {"title": "Nadira " + one, "shades": values, field: option}
            shown = _shown(_read("makeup", fields))
            assert shown == UNCLEAR, (one, field, shown)
            assert seen == [True], (one, field, seen)
    # the value of the option is no other one, nor is a part of it, a word before the
    # form word, one with a plus, one of a line or a finish. What stays in the title
    # behind the form word holds for itself
    lines = LINES + (("rosal silk", "nadira", False), ("fall in love", "nadira", False))
    three, five = ("1", "2", "3"), ("1", "5")
    for one, values, option, wanted in (
        ("Velvet Lipstick Fall in Love", ("Love", "Rosal"), "Rosal", UNCLEAR),
        ("Velvet Lipstick Rosal", numbered, "265 Rosal", UNCLEAR),
        ("Velvet Lipstick Rosal", numbered, "Rosal", UNCLEAR),
        ("Velvet Lipstick Rosal", numbered, "265", UNCLEAR),
        (
            "Velvet Lipstick Dune Rose",
            ("Dune", "Dune Rose", "Rose"),
            "Dune Rose",
            _lips("velvet", "n:dune-rose"),
        ),
        ("Rosal Velvet Lipstick", SHADES, "Toffee", _lips("rosal-velvet", "n:toffee")),
        ("Velvet Lipstick Rosal+", SHADES, "Toffee", UNCLEAR),
        ("Velvet Lipstick Rosal Silk", SHADES, "Toffee", UNCLEAR),
        ("Velvet Lipstick New", ("12 New", "14 Rosal"), "14 Rosal", UNCLEAR),
        # a number that names no shade is none, nor is a digit of a decimal
        (
            "Halo Eyeliner 2 in 1 1ml",
            three,
            "3",
            _paint("1-2-halo-in", "eyeliner", "c:3", "1ml", "none"),
        ),
        (
            "Halo Eyeliner 0.5 mm",
            five,
            "1",
            _paint("0.5-halo-mm", "eyeliner", "c:1", "unread", "none"),
        ),
        (
            "Halo Eyeliner 1.5 mm",
            five,
            "5",
            _paint("1.5-halo-mm", "eyeliner", "c:5", "unread", "none"),
        ),
        ("Halo Eyeliner 0.5 Night", five, "1", UNCLEAR),
        ("Halo Eyeliner 1.5 Night", five, "5", UNCLEAR),
        # here the number is an unexplained word behind a bare form word
        ("Velvet Concealer 2 in 1 8ml", three, "3", "held one_form_word"),
    ):
        seen.clear()
        fields = {"title": "Nadira " + one, "shades": values, "option_text": option}
        shown = _shown(_read("makeup", fields, lines=lines))
        assert shown == wanted, (one, option, shown)
        assert seen == [False], (one, option, seen)
    # the field and the option are both asked, also where they say one shade
    seen.clear()
    fields = {"title": "Nadira Velvet Lipstick Toffee", "shades": SHADES}
    fields.update(shade_text="265", option_text="Rosal")
    shown = _shown(_read("makeup", fields))
    assert shown == UNCLEAR and seen == [True], (shown, seen)
    # so it is where a form may have no shade
    title = "Dusk Mascara Velvet 8ml"
    key = _paint("dusk-velvet", "mascara", "unread", "8ml", "none")
    found = [_listed(title, shades), _listed(title, ())]
    assert found == [UNCLEAR, key], found


def test_category_rules_w76_an_option_beside_the_numbers_of_the_list():
    """The option and a value of the list are one by the number where both have one,
    else by the whole name; a number alone is one with a name that the title prints
    behind it. An option that has no such value holds, and a finish in it is not taken
    apart."""
    numbered = ("265 Rosal", "310 Toffee")
    paint, lipstick = "Velvet Foundation 30ml", "Velvet Lipstick"
    joined = "Velvet Foundation 265 Rosal 30ml"
    for title, option, shades, wanted in (
        (paint, "265", numbered, _paint("velvet")),
        (paint, "265 Rosal", numbered, _paint("velvet", shade="c:265:rosal")),
        (paint, "265 Rosal", SHADES, _paint("velvet", shade="c:265:rosal")),
        (lipstick, "Rosal", numbered, _lips("velvet", "n:rosal")),
        (paint, "310 Rosal", numbered, _paint("velvet", shade="c:310:rosal")),
        (lipstick, "Rosal / 3.5 g", numbered, _lips("velvet", "n:rosal", "3.5g")),
        # a value with a size or a pack in it is the shade that the option names
        (
            lipstick,
            "Rosal 3.5 g",
            ("Rosal 3.5 g", "Toffee"),
            _lips("velvet", "n:rosal", "3.5g"),
        ),
        (
            lipstick,
            "Rosal Refill",
            ("Rosal Refill", "Toffee"),
            _lips("velvet", "n:rosal").replace("retail", "refill"),
        ),
        (lipstick, "Rosal", ("Rosal 3.5 g", "Toffee"), _lips("velvet", "n:rosal")),
        # the number stands behind the name in the list, and before it in the title
        (
            joined,
            "265",
            ("Rosal 265", "Toffee 310"),
            _paint("velvet", shade="c:265:rosal"),
        ),
        (
            joined,
            "",
            ("Rosal 265", "Toffee 310"),
            _paint("velvet", shade="c:265:rosal"),
        ),
        (joined, "", ("Rosal 310", "Toffee 265"), UNCLEAR),
        # the title joins the number of the option to a name of the list, or it does not
        (joined, "265", SHADES, _paint("velvet", shade="c:265:rosal")),
        (paint, "265", SHADES, UNCLEAR),
        (joined, "265", ("Cinnabar", "Toffee"), UNCLEAR),
        (paint, "128 Rosal", numbered, UNCLEAR),
        (paint, "128", numbered, UNCLEAR),
        # an option that is a finish names no shade
        ("Velvet Lipstick - Rosal", "Matte", SHADES, _lips("matte-velvet", "n:rosal")),
        (lipstick, "Rosal Matte", SHADES, UNCLEAR),
        (lipstick, "Rosal Matte", numbered, UNCLEAR),
    ):
        shown = _listed(title, shades, option)
        assert shown == wanted, (title, option, shades, shown)


def test_category_rules_w77_the_shade_leaves_the_end_of_the_title_alone():
    """With the option "Rosal" the word leaves when it closes the title, but for a size,
    an SPF or a pack. "Rosal Velvet" may be the product: its name stays, and the two
    never share a key."""
    for title, wanted in (
        (
            "Velvet Lipstick Rosal SPF15",
            _paint("velvet", "lipstick", "n:rosal", "unread", "spf15"),
        ),
        (
            "Velvet Lipstick SPF15 3.5 g Rosal",
            _paint("velvet", "lipstick", "n:rosal", "3.5g", "spf15"),
        ),
        (
            "Velvet Lipstick Rosal Refill",
            _lips("velvet", "n:rosal").replace("retail", "refill"),
        ),
        ("Rosal Velvet Lipstick", _lips("rosal-velvet", "n:rosal")),
        ("Velvet Rosal Lipstick", _lips("rosal-velvet", "n:rosal")),
        ("Rosal Velvet Lipstick 3.5 g", _lips("rosal-velvet", "n:rosal", "3.5g")),
        # what stands behind the value holds beside the list
        ("Velvet Lipstick Rosal Silk", UNCLEAR),
        ("Velvet Lipstick Rosal Matte", UNCLEAR),
    ):
        shown = _listed(title, SHADES, "Rosal")
        assert shown == wanted, (title, shown)
    # the option says more than the title's end: it is not the whole of it, and stays
    shown = _listed("Velvet Lipstick Rosal", SHADES, "265 Rosal")
    assert shown == UNCLEAR, shown
    sides = [
        _side("makeup", {"title": title, "shades": SHADES, "option_text": "Rosal"})
        for title in ("Nadira Rosal Velvet Lipstick", "Nadira Velvet Lipstick Rosal")
    ]
    found = _both_ways("makeup", *sides)
    assert found[0] != ONE and not found[4].startswith("proven"), found


def test_category_rules_w78_a_field_that_repeats_a_word_joins_no_two_products():
    """Two products, and a field of each, or of one, that says a word of its title
    again: never one key, never one product, from either side."""
    _taking("read_listing", "form_text")
    title = "Sevru Calm %s Cream 50ml"
    talc, mica = title % "Talc Free", title % "Mica Free"
    paint = "Nadira Halo %s Lipstick"
    for one, other in (
        ({"title": talc, "form_text": "Talc Free Cream"}, {"title": mica}),
        (
            {"title": talc, "form_text": "Talc Free Cream"},
            {"title": mica, "form_text": "Mica Free Cream"},
        ),
        ({"title": talc, "form_text": "Talc Cream"}, {"title": talc}),
        ({"title": talc, "form_text": "Mica Free Cream"}, {"title": talc}),
        ({"title": talc, "form_text": "Talc Free Mica Cream"}, {"title": talc}),
        (
            {"title": title % "Talc Free Mica", "form_text": "Talc Free Cream"},
            {"title": title % "Mica Free Talc", "form_text": "Mica Free Cream"},
        ),
        (
            {"title": title % "No Talc With Mica", "form_text": "No Talc Cream"},
            {"title": title % "No Mica With Talc", "form_text": "No Mica Cream"},
        ),
        (
            {"title": paint % "Talc Free", "shade_text": "Talc Free Rosal"},
            {"title": paint % "Mica Free", "shade_text": "Mica Free Rosal"},
        ),
    ):
        category = "makeup" if "Nadira" in one["title"] else "skincare"
        keys = [_shown(_read(category, fields)) for fields in (one, other)]
        is_apart = keys[0] != keys[1] or keys[0].startswith("held")
        assert is_apart, (one, other, keys)
        sides = [_side(category, fields) for fields in (one, other)]
        found = _both_ways(category, *sides)
        assert not found[0].startswith("same"), (one, other, found)
        assert not found[4].startswith("proven"), (one, other, found)


# --- one bare form word


def _unmarked(category, fields, brands=HOUSES, lines=LINES):
    """A reading by rules in which no house is marked as a house of beauty."""
    rules = _name("load_rules")(category, brands=brands, lines=lines)
    return _name("read_listing")(rules, **fields)


BARE = ("one_form_word",)
#: goods of other kinds, and makeup under the wrong category, that hold one form word
ONE_WORD_TITLES = {
    "skincare": (
        "Matte Lip Cream 05 6ml",
        "Cheek Gel Tint 02 6ml",
        "Nail Oil 10ml",
        "Lip Oil 5ml",
        "Setting Mist 100ml",
        "Cream Blushes 5 g",
        "Serum Foundations 30ml",
        "Amber Oil 12ml",
        "Oud Essence 10ml",
        "Room Mist 300ml",
        "Amber Musk Cream 50g",
        "Solid Balm 10g",
        "Beard Oil 30ml",
        "Shaving Gel 200ml",
        "Hand Sanitizer Gel 100ml",
        "Curl Cream 200ml",
        "Muscle Balm 50g",
        "Cream Jug 200ml",
        "Olive Oil Dispenser 500ml Glass",
        "Kitchen Scrub 300ml",
        "Diving Mask 200g",
        "Toner Cartridge Black 100ml",
        "Gel Pen Black 10ml",
    ),
    "makeup": (
        "Bakhoor Powder 40 g",
        "Wall Primer 50ml",
        "Blush Pink Tote 20",
        "Highlighter Pen 12",
    ),
}


def test_category_rules_w80_one_form_word_alone_names_no_category():
    """Each title has one form word and nothing else of makeup or skincare. It is held
    for that alone."""
    wrong = []
    for category, titles in ONE_WORD_TITLES.items():
        for title in titles:
            reading = _unmarked(category, {"title": "Sevru " + title})
            if tuple(reading.holds) != BARE:
                wrong.append((title, _shown(reading)))
    assert wrong == [], (len(wrong), wrong[:3])
    # beside a word such as "duo" a form word of the shade is none of the goods
    for title, option in (
        ("Sponge Duo", "Blush Pink"),
        ("Candle Trio - Powder Rose", ""),
        ("Candle Trio in Powder Rose", ""),
        ("Candle Trio - Duo Powder Rose", ""),
        ("Sponge Duo (Blush Pink)", ""),
        ("Sponge Duo [Blush Pink]", ""),
        ("Sponge Duo {Blush Pink}", ""),
        ("Sponge Duo: Blush Pink", ""),
        ("Sponge Duo / Blush Pink", ""),
        ("Sponge Duo- Blush Pink", ""),
        ("Sponge Duo -Blush Pink", ""),
        ("Sponge Duo \u00b7 Blush Pink", ""),
        ("Sponge Duo \u2022 Blush Pink", ""),
        # the pan word stands in the option text alone
        ("Sponge - Powder Pink", "Duo"),
        ("Sponge (Powder Pink)", "Duo"),
    ):
        fields = {"title": "Sevru " + title, "option_text": option}
        shown = _shown(_unmarked("makeup", fields))
        assert shown == "held one_form_word", (fields, shown)


#: what stands beside the form word as a second sign
SECOND_SIGNS = {
    "a_form_of_one_place": (
        ("skincare", {"title": "Sevru Calm Body Lotion 200ml"}),
        ("skincare", {"title": "Sevru Calm Hand Cream 50ml"}),
        ("skincare", {"title": "Sevru Calm Face Wash 150ml"}),
        ("skincare", {"title": "Sevru Calm Lip Mask 20 g"}),
        ("makeup", {"title": "Sevru Halo Mascara 8ml"}),
        ("makeup", {"title": "Sevru Halo Lipstick - Rosal"}),
    ),
    "two_listed_words": (
        ("skincare", {"title": "Sevru Calm Gel Cream 50ml"}),
        ("skincare", {"title": "Sevru Calm Cream Cleanser 150ml"}),
        ("makeup", {"title": "Sevru Halo Powder Foundation 265 9 g"}),
        ("makeup", {"title": "Sevru Halo Blush Palette 12 g"}),
        ("makeup", {"title": "Sevru Halo - Blush Palette 12 g"}),
        ("makeup", {"title": "Sevru Halo (Blush) Palette 12 g"}),
        ("makeup", {"title": "Sevru Halo Blush 12 g", "option_text": "Duo"}),
        # a name word behind the form word takes nothing from this sign
        ("skincare", {"title": "Sevru Calm Gel Cream Rich 50ml"}),
    ),
    "a_place_beside_the_word": (
        ("skincare", {"title": "Sevru Calm Body Oil 100ml"}),
        ("skincare", {"title": "Sevru Calm Balm for Face 50ml"}),
        ("skincare", {"title": "Sevru Calm Eye Balm 15ml"}),
        (
            "skincare",
            {
                "title": "Sevru Calm \u0643\u0631\u064a\u0645 "
                "\u0644\u0644\u0648\u062c\u0647 50ml"
            },
        ),
    ),
    "an_spf": (
        ("skincare", {"title": "Sevru Calm Cream SPF30 50ml"}),
        ("makeup", {"title": "Sevru Halo Primer SPF20 30ml"}),
        # a name word behind the form word takes nothing from this sign
        ("skincare", {"title": "Sevru Calm Cream SPF30 Rich 50ml"}),
        # nor does a place that is a sign itself, in the option text or in a shade
        (
            "skincare",
            {"title": "Sevru Calm Sunscreen SPF50 50ml", "option_text": "Face"},
        ),
        ("makeup", {"title": "Sevru Halo Foundation SPF15 30ml - Eye Candy"}),
    ),
}


@pytest.mark.parametrize("name", tuple(SECOND_SIGNS))
def test_category_rules_w81_a_second_sign_beside_the_form_word(name):
    """The listing has the key that it has with a house of beauty. Without the sign it
    is held."""
    for category, title in (
        ("skincare", "Sevru Calm Cream 50ml"),
        ("skincare", "Sevru Calm Serum 30ml"),
        ("makeup", "Sevru Halo Primer 30ml"),
        ("makeup", "Sevru Halo Palette 12 g"),
        ("makeup", "Sevru Paint Palette 20 g - Powder Blue"),
    ):
        shown = _shown(_unmarked(category, {"title": title}))
        assert shown == "held one_form_word", (title, shown)
    for category, fields in SECOND_SIGNS[name]:
        shown = _shown(_unmarked(category, fields))
        assert "|" in shown and shown == _shown(_read(category, fields)), (
            fields,
            shown,
        )


def _by_marks(category, title, marked=(), **fields):
    """A reading by rules in which the houses of ``marked`` alone are marked, and the
    words for the kind are on their list."""
    rules = _with_lists(
        category,
        {"kind_names": KIND_NAMES[category]},
        brands=HOUSES,
        lines=LINES,
        **({"beauty_houses": marked} if marked else {}),
    )
    return _name("read_listing")(rules, title="Sevru " + title, **fields)


def test_category_rules_w82_a_hand_a_lip_or_a_scalp_is_no_second_sign():
    """A hand sanitizer is no skincare, and a lip cream may be a lipstick. Beside such a
    place a marked house, an SPF or an active is no sign either; the shop's own word for
    the kind is one. A form that names such a place itself is read."""
    held = (
        "Hand Sanitizer Gel 100ml",
        "Calm Hand Lotion 50ml",
        "Calm Lip Serum 10ml",
        "Matte Lip Cream 05 6ml",
        "Lip Oil 5ml",
        "Foot Scrub 100ml",
        "Scalp Serum 50ml",
        "Cheek Gel Tint 02 6ml",
        "Calm Cheek Gel 10ml",
        "Nail Oil 10ml",
        "Calm Nails Oil 10ml",
        "Calm Brow Serum 5ml",
        "Calm Hand Lotion SPF30 50ml",
        "Calm Niacinamide Lip Cream 10ml",
        "Calm Niacinamide Scalp Serum 50ml",
        "Calm Urea Nail Oil 10ml",
    )
    for title in held:
        reading = _by_marks("skincare", title)
        assert tuple(reading.holds) == BARE, (title, _shown(reading))
    # so is a hand in the option text
    for marked in ((), ("sevru",)):
        reading = _by_marks(
            "skincare", "Calm Sunscreen SPF50 50ml", marked, option_text="Hand"
        )
        assert tuple(reading.holds) == BARE, (marked, _shown(reading))
    for title in (
        "Calm Hand Cream 50ml",
        "Calm Foot Cream 50ml",
        "Calm Lip Balm 5 g",
        "Calm Lip Mask 20 g",
    ):
        shown = _shown(_by_marks("skincare", title))
        assert "|" in shown, (title, shown)
    _taking("load_rules", "beauty_houses")
    for title in held:
        reading = _by_marks("skincare", title, ("sevru",))
        assert tuple(reading.holds) == BARE, (title, _shown(reading))
    _taking("read_listing", "kind_text")
    for title in (
        "Calm Hand Lotion 50ml",
        "Scalp Serum 50ml",
        "Calm Nail Oil 10ml",
        "Calm Hand Lotion SPF30 50ml",
        "Calm Hand Lotion Niacinamide 50ml",
    ):
        for marked in ((), ("sevru",)):
            reading = _by_marks("skincare", title, marked, kind_text="Skincare")
            assert "|" in _shown(reading), (title, marked, _shown(reading))
    # so it is for makeup
    for title in (
        "Halo Cheek Blush - Rosal",
        "Halo Lip Primer SPF20 5ml",
        "Halo Brow Powder 9 g",
    ):
        for marked in ((), ("sevru",)):
            reading = _by_marks("makeup", title, marked)
            assert tuple(reading.holds) == BARE, (title, marked, _shown(reading))
        reading = _by_marks("makeup", title, kind_text="Makeup")
        assert "|" in _shown(reading), (title, _shown(reading))


@pytest.mark.parametrize("place", SUN_PLACES)
def test_category_rules_w38_a_sunscreen_for_one_place_is_keyed_by_its_spf(place):
    """The place is a word of the key. A house that nobody marks is enough."""
    key = "skincare|sevru|area:%s-calm|%s|%s|unread|spf50|%s|retail"
    for form, phrase, size in SUN_FORMS:
        shade = "unread" if form == "sunscreen_tinted" else "none"
        wanted = key % (place, form, size.replace(" ", ""), shade)
        titles = ["Sevru Calm %s %s %s" % (place.title(), phrase, size)]
        if form != "sunscreen_tinted":
            # behind the form word only a form with no shade has its place
            titles.append("Sevru Calm %s %s %s" % (phrase, place.title(), size))
        for title in titles:
            for read in (_unmarked, _read):
                shown = _shown(read("skincare", {"title": title}))
                assert shown == wanted, (title, read.__name__, shown)
    # the shade behind the sign takes nothing from the place before it
    title = "Sevru Calm %s Tinted Sunscreen SPF50 50ml - Rosal" % place.title()
    shown = _shown(_unmarked("skincare", {"title": title}))
    wanted = key % (place, "sunscreen_tinted", "50ml", "n:rosal")
    assert shown == wanted, (title, shown)
    # nor does a name word behind the form word
    title = "Sevru Calm %s Sunscreen SPF50 Rich 50ml" % place.title()
    shown = _shown(_unmarked("skincare", {"title": title}))
    wanted = key % (place, "sunscreen", "50ml", "none")
    assert shown == wanted.replace("-calm|", "-calm-rich|"), (title, shown)


def test_category_rules_w39_what_a_place_beside_a_sunscreen_still_holds():
    """Another place, a second one, one that is no word of the key, an SPF that is not
    read, and a form that need not print one."""
    held = [
        ("Calm %s %s %s" % (place, phrase, size), "", BARE)
        for place in ("Hair", "Nail", "Brow", "Cheek")
        for _, phrase, size in SUN_FORMS
    ]
    held += [
        ("Calm %s %s %s" % (place.title(), phrase.replace(" SPF50", ""), size), "", why)
        for place in SUN_PLACES
        for _, phrase, size in SUN_FORMS
        for why in [("spf_not_read", *BARE)]
    ]
    held += [
        # two places
        ("Calm Hand and Body Sunscreen SPF50 50ml", "", ("form_unknown",)),
        ("Calm Hand and Foot Sunscreen SPF50 50ml", "", ("form_unknown",)),
        ("Calm Lip and Cheek Sun Stick SPF50 15 g", "", BARE),
        ("Calm Hand Tinted Sunscreen SPF50 50ml - Eye Candy", "", BARE),
        ("Calm Hand Tinted Sunscreen SPF50 50ml", "Face", BARE),
        # the word stands where the shade or the option text does
        ("Calm Tinted Sunscreen SPF50 50ml - Hand", "", BARE),
        ("Calm Sunscreen SPF50 50ml", "Hand", BARE),
        # no sunscreen
        ("Calm Hand Lotion SPF30 50ml", "", BARE),
        ("Calm Lip Oil SPF30 10ml", "", BARE),
        ("Matte Lip Cream 5ml", "", BARE),
        ("Calm Lip Balm SPF15 5 g", "", ("spf_unexpected",)),
    ]
    for title, option, wanted in held:
        fields = {"title": "Sevru " + title, "option_text": option}
        for read in (_unmarked, _read):
            reading = read("skincare", fields)
            assert reading.holds == wanted, (fields, read.__name__, _shown(reading))
    for read in (_unmarked, _read):
        shown = _shown(read("skincare", {"title": "Sevru Calm Hand Cream SPF15 50ml"}))
        assert shown == "skincare|sevru|calm|hand_cream|50ml|unread|spf15|none|retail"


def test_category_rules_w83_what_stands_on_other_goods_too_is_no_second_sign():
    """A claim, a finish, a colour, a shade number, an edition: a paint has them too."""
    for category, title in (
        ("skincare", "Calm Matte Cream 50ml"),
        ("skincare", "Calm Oil Free Gel 50ml"),
        ("skincare", "Calm Hydrating Cream 50ml"),
        ("skincare", "Calm New Cream 50ml"),
        ("makeup", "Halo Foundation 265 30ml"),
        ("makeup", "Halo Waterproof Concealer 5ml - Beige"),
        # a phrase of two words with one form word in it
        ("makeup", "Halo Loose Powder 40 g"),
        ("makeup", "Halo Setting Spray 100ml"),
        ("skincare", "Calm Clay Mask 100 g"),
        ("skincare", "Calm Cleansing Gel 100ml"),
    ):
        reading = _unmarked(category, {"title": "Sevru " + title})
        assert tuple(reading.holds) == BARE, (title, _shown(reading))


def test_category_rules_w84_the_shop_s_own_word_for_the_kind():
    """It counts when the whole of it is an entry of the list of the category. A longer
    text, a form word and a place are no sign. It lifts the one hold and no other, gives
    no form, and holds no listing that has another sign. No word of it stands in a
    key."""
    _taking("read_listing", "kind_text")
    bare, face = "Calm Cream 50ml", "Calm Face Cream 50ml"
    face_key = CALM_VARIANT.replace("|calm|", "|area:face-calm|")
    for kind in ("Skincare", "SKIN CARE", " Skin  Care ", "Skin-Care"):
        shown = _shown(_by_marks("skincare", bare, kind_text=kind))
        assert shown == CALM_VARIANT, (kind, shown)
    for kind in (
        "",
        None,
        "Cream",
        "Gel Cream",
        "Face Care",
        "Body Lotion",
        "Hair Care",
        "Gifts",
        "Skincare Bags",
        "Health, Skincare and Gifts",
        "Skin Care > Face Care",
        "Skincare 2",
        "Skincare+",
        "Gift Sets",
        "Testers",
        "\u0627\u0644\u0639\u0646\u0627\u064a\u0647 "
        "\u0628\u0627\u0644\u0648\u062c\u0647",
        # of the other category
        "Makeup",
        "Make Up",
        "Lipstick",
    ):
        shown = _shown(_by_marks("skincare", bare, kind_text=kind))
        assert shown == "held one_form_word", (kind, shown)
        shown = _shown(_by_marks("skincare", face, kind_text=kind))
        assert shown == face_key, (kind, shown)
    for title, wanted in (
        ("Calm Cream", "held size_not_read"),
        ("Calm 50ml", "held form_unknown"),
        ("Calm Cream 2x50ml", "held multi_pack"),
    ):
        shown = _shown(_by_marks("skincare", title, kind_text="Skincare"))
        assert shown == wanted, (title, shown)
    # makeup with a word of a texture is no skincare
    for title in ONE_WORD_TITLES["skincare"][:7]:
        shown = _shown(_by_marks("skincare", title, kind_text="Makeup"))
        assert shown == "held one_form_word", (title, shown)
    # a value that is no text is held as in every other field
    for title in (bare, face):
        shown = _shown(_by_marks("skincare", title, kind_text=5))
        assert shown == "held shade_or_size_unclear", (title, shown)


def test_category_rules_w85_a_house_that_the_caller_marks():
    """A house of beauty is the second sign, one that is only handed in is none. A mark
    for a house that is not among the houses is a wrong list, and shows at once."""
    load, read = _taking("load_rules", "beauty_houses"), _name("read_listing")
    names = {"brands": HOUSES, "lines": LINES}
    for marked, wanted in (
        (("sevru",), CALM_VARIANT),
        (("nadira", "sevru"), CALM_VARIANT),
        (("nadira",), "held one_form_word"),
        ((), "held one_form_word"),
    ):
        rules = load("skincare", **names, beauty_houses=marked)
        for title in (CALM["title"], "\u0633\u064a\u0641\u0631\u0648 Calm Cream 50ml"):
            shown = _shown(read(rules, title=title))
            assert shown == wanted, (marked, title, shown)
        # the house stands in the field alone
        fields = {"title": "Calm Cream 50ml", "brand_text": "Sevru"}
        shown = _shown(read(rules, **fields))
        assert shown == wanted, (marked, fields, shown)
    # a mark is one of its category: the same house in the rules of the other has none
    title = "Sevru Halo Primer 30ml"
    marked = load("makeup", **names, beauty_houses=("sevru",))
    assert "|" in _shown(read(marked, title=title))
    for category, bare in (("skincare", CALM["title"]), ("makeup", title)):
        for more in ({}, {"beauty_houses": ()}):
            shown = _shown(read(load(category, **names, **more), title=bare))
            assert shown == "held one_form_word", (category, more, shown)
    refused = False
    try:
        load("skincare", **names, beauty_houses=("sevru", "wexu"))
    except ValueError:
        refused = True
    assert refused, "load_rules took a mark for a house that it does not know"


def test_category_rules_w86_the_word_stands_behind_the_other_holds():
    """The first hold of a listing is the one it had."""
    for title, wanted in (
        ("Sevru Gel Pen Black", ("size_not_read", "one_form_word")),
        ("Sevru Calm Cream Tester 50ml", ("tester",)),
        ("Sevru Calm Cream 50ml / 30ml", ("multi_size",)),
        ("Sevru Calm Eye Cream", ("size_not_read",)),
    ):
        reading = _unmarked("skincare", {"title": title})
        assert tuple(reading.holds) == wanted, (title, _shown(reading))
    reading = _unmarked("makeup", {"title": "Sevru Halo Foundation 30ml"})
    assert tuple(reading.holds) == ("shade_not_read", "one_form_word"), reading.holds


def test_category_rules_w87_a_word_of_a_house_or_a_line_is_no_second_sign():
    """The "face" of the line "Face Silk" is no place. The word beside the line is one,
    and so is an SPF."""
    lines = LINES + (("face silk", "sevru", False), ("urea silk", "sevru", False))
    houses = HOUSES + (("retinol fen", ("retinol fen",)),)
    for title in (
        "Sevru Face Silk Cream 50ml",
        "Sevru Urea Silk Cream 50ml",
        "Retinol Fen Calm Cream 50ml",
        "Sevru Ureatarn Cream 50ml",
        "Sevru Face Silk Urea Cream 50ml",
    ):
        reading = _unmarked("skincare", {"title": title}, houses, lines)
        assert tuple(reading.holds) == BARE, (title, _shown(reading))
    for title, wanted in (
        ("Sevru Face Silk Face Cream 50ml", _care("area:face-face-silk")),
        ("Sevru Face Silk Cream SPF30 50ml", _care("face-silk", spf="spf30")),
    ):
        shown = _shown(_unmarked("skincare", {"title": title}, houses, lines))
        assert shown == wanted, (title, shown)
    # the "blush" of a line stands beside no pan word
    lines = LINES + (("blush silk", "sevru", False),)
    fields = {"title": "Sevru Blush Silk Duo 4 g"}
    shown = _shown(_unmarked("makeup", fields, lines=lines))
    assert shown == "held one_form_word", shown


#: the phrases that may need no second sign, by the category
SURE_PHRASES = {
    "makeup": ["bb cream", "cc cream", "skin tint", "tinted moisturizer"],
    "skincare": ["makeup remover", "micellar water", "sheet mask", "pimple patch"],
}


def test_category_rules_w72_what_may_stand_behind_a_phrase_of_the_list():
    """A phrase of the list needs no second sign when nothing stands behind it that no
    reader and no list explains: a towel, a holder and a jug are other goods. The list
    is handed in in memory."""

    def shown(category, title, phrases=SURE_PHRASES):
        lists = {"sure_phrases": phrases.get(category, [])}
        rules = _with_lists(category, lists, brands=HOUSES, lines=LINES)
        return _shown(_name("read_listing")(rules, title="Sevru " + title))

    for category, title in (
        ("skincare", "Calm Makeup Remover Towel 100ml"),
        ("skincare", "Calm Micellar Water 200ml Jug"),
        ("skincare", "Calm Sheet Mask Holder 10 pcs"),
        ("skincare", "Calm Pimple Patch Tray 36 pcs"),
        ("makeup", "Halo BB Cream Stand 30ml - Rosal"),
        ("makeup", "Halo CC Cream 30ml Spatula - Rosal"),
        ("makeup", "Halo Skin Tint Bowl 30ml - Rosal"),
        ("makeup", "Halo Tinted Moisturiser Pouch 30ml - Rosal"),
        # no phrase of the list
        ("skincare", "Calm Clay Mask 100 g"),
    ):
        found = shown(category, title)
        assert found == "held one_form_word", (title, found)
    for category, title in (
        ("skincare", "Calm Makeup Remover 200ml"),
        ("skincare", "Calm Micellar Water 200ml"),
        ("skincare", "Calm Sheet Mask 10 pcs"),
        ("skincare", "Calm Pimple Patch 36 pcs"),
        ("makeup", "Halo BB Cream 265 30ml"),
        ("makeup", "Halo CC Cream 30ml - Rosal"),
        ("makeup", "Halo Skin Tint 265 30ml"),
        ("makeup", "Halo Tinted Moisturiser 265 30ml"),
        ("makeup", "Halo Tinted Moisturizer 265 30ml"),
        # a pack, claims and an active behind it
        ("skincare", "Calm Micellar Water Refill 200ml"),
        ("skincare", "Calm Micellar Water Oil Free 200ml"),
        ("skincare", "Calm Micellar Water Hydrating 200ml"),
        ("makeup", "Halo BB Cream Niacinamide 265 30ml"),
        ("makeup", "Halo BB Cream Matte 265 30ml"),
    ):
        found = shown(category, title)
        fields = {"title": "Sevru " + title}
        assert found == _shown(_unheld(_unmarked(category, fields))), (title, found)
        assert "|" in found, (title, found)
        found = shown(category, title, {})
        assert found == "held one_form_word", (title, found)


def test_category_rules_w73_what_may_stand_behind_the_form_word():
    """A marked house, and the shop's own word for the kind, lift the hold only when
    nothing stands behind the form word that no reader and no list explains."""
    _taking("load_rules", "beauty_houses")
    _taking("read_listing", "kind_text")
    for more in ({"marked": ("sevru",)}, {"kind": True}):
        for category, title, is_held in (
            ("makeup", "Halo Blush Brush 12", True),
            ("makeup", "Halo Primer Stand 30ml", True),
            ("makeup", "Halo Foundation 265 30ml Sponge", True),
            ("skincare", "Cream Jug 200ml", True),
            ("skincare", "Olive Oil Dispenser 500ml Glass", True),
            ("skincare", "Toner Cartridge Black 100ml", True),
            ("skincare", "Calm Cream 50ml Rich", True),
            ("skincare", "Calm Cream 50ml V2", True),
            ("skincare", "Calm Cream Gen 2 50ml", True),
            ("skincare", "Calm V2 Cream V3 50ml", True),
            ("skincare", "Calm V2 Cream 50ml", False),
            # a word beside the shade that is none of it
            ("makeup", "Halo Foundation 30ml - 265 New", True),
            ("makeup", "Halo Foundation 30ml - 265 Matte", False),
            ("makeup", "Halo Blush - Rosal", False),
            ("makeup", "Halo Foundation 265 30ml SPF15", False),
            ("makeup", "Halo Primer Refill 30ml", False),
            ("makeup", "Halo Primer Matte 30ml", False),
            ("makeup", "Halo Primer Niacinamide 30ml", False),
            ("skincare", "Calm Cream 50ml", False),
            ("skincare", "Calm Cream Mini 20ml", False),
            ("skincare", "Calm Cream Oil Free 50ml", False),
            ("skincare", "Calm Cream Hydrating 50ml", False),
            ("skincare", "Calm Cream Unscented 50ml", False),
        ):
            fields = {"kind_text": category} if "kind" in more else {}
            marked = more.get("marked", ())
            shown = _shown(_by_marks(category, title, marked, **fields))
            assert "|" in shown or shown == "held one_form_word", (title, shown)
            assert shown.startswith("held") is is_held, (title, more, shown)
    # the title is asked, and no word of the option text
    for option, name in (("Rich", "calm-rich"), ("V2", "calm-v2")):
        fields = {"option_text": option}
        shown = _shown(_by_marks("skincare", "Calm Cream 50ml", ("sevru",), **fields))
        assert shown == _care(name), (option, shown)


def test_category_rules_w74_a_place_that_misleads():
    """Two goods that are no skincare name a place that counts. Each is held for another
    reason."""
    for title, wanted in (
        ("Disposable Face Mask 50 pcs", "held size_implausible"),
        ("Eye Drops Gel 10ml", "held form_unknown"),
    ):
        shown = _shown(_by_marks("skincare", title))
        assert shown == wanted, (title, shown)


def test_category_rules_w75_an_active_and_two_listed_words():
    """An active is no second sign: an oil with vitamin C may be food, and a gel with
    urea a raw material. Nor are two form words of which each is one of another
    category."""
    for category, title in (
        ("makeup", "Vitamin C Powder 40 g"),
        ("makeup", "Zinc Oxide Powder 40 g"),
        ("makeup", "Halo Niacinamide Primer 30ml"),
        ("skincare", "Vitamin C Oil 100ml"),
        ("skincare", "Urea Gel 500 g"),
        ("skincare", "Zinc Oxide Cream 25 g"),
        ("skincare", "Calm Niacinamide Cream 50ml"),
        ("skincare", "Vitamin C Serum 30ml"),
        ("skincare", "Calm Talc Free Urea Cream 50ml"),
        ("skincare", "Calm Urea 5% Lotion 200ml"),
        ("skincare", "Calm Retinol Free Cream 50ml"),
        ("skincare", "Calm No Retinol Cream 50ml"),
        ("skincare", "Calm Cream Without Urea 50ml"),
        ("skincare", "Calm Free From Retinol Cream 50ml"),
        ("makeup", "Halo Cream Blush - Rosal"),
        ("makeup", "Halo Gel Primer 30ml"),
        ("skincare", "Calm Powder Cream 50ml"),
        ("skincare", "Calm Blush Balm 50ml"),
    ):
        reading = _by_marks(category, title)
        assert tuple(reading.holds) == BARE, (title, _shown(reading))
    # nor one of the option text
    reading = _by_marks("skincare", "Calm Serum 30ml", option_text="Niacinamide")
    assert tuple(reading.holds) == BARE, _shown(reading)


# --- a weight, and two of one size


def test_category_rules_w95_a_weight_that_no_lipstick_has_is_no_shade():
    """ "35g" behind a lipstick is a weight that is wrong, or a shade: nobody says
    which. With a label, a size beside it, or the option text it is the shade."""
    for title in ("Silk Lipstick 35g", "Silk Lipstick 35G", "Blush Rose Candle 200g"):
        reading = _read("makeup", {"title": "Nadira " + title})
        assert "shade_or_size_unclear" in reading.holds, (title, _shown(reading))
    for title, option, wanted in (
        ("Silk Lipstick No. 35G", "", _lips("silk", "c:35g")),
        ("Silk Lipstick #35G", "", _lips("silk", "c:35g")),
        ("Silk Lipstick 35G 3.5 g", "", _lips("silk", "c:35g", "3.5g")),
        ("Silk Lipstick 35G", "35G", _lips("silk", "c:35g")),
        ("Silk Lipstick", "35G", _lips("silk", "c:35g")),
        ("Silk Lipstick 35N", "", _lips("silk", "c:35n")),
        ("Halo Foundation 130G 30ml", "", _paint("halo", shade="c:130g")),
        ("Halo Foundation Shade 130G 30ml", "", _paint("halo", shade="c:130g")),
    ):
        fields = {"title": "Nadira " + title, "option_text": option}
        shown = _shown(_read("makeup", fields))
        assert shown == wanted, (title, option, shown)
    # the field says the code as the option does
    fields = {"title": "Nadira Silk Lipstick 35G", "shade_text": "35G"}
    shown = _shown(_read("makeup", fields))
    assert shown == _lips("silk", "c:35g"), shown
    # a size in the field is one beside it
    fields = {"title": "Nadira Silk Lipstick 35G", "size_value": 3.5, "size_unit": "g"}
    shown = _shown(_read("makeup", fields))
    assert shown == _lips("silk", "c:35g", "3.5g"), shown


def test_category_rules_w98_two_of_one_size_are_a_pack_of_two():
    """ "50ml + 50ml" is several of one. The same size said twice with no plus is one
    size, and two sizes with a plus are a set."""
    for text in ("50ml + 50ml", "50ml+50ml", "50 ml + 50ml"):
        reading = _read("skincare", {"title": "Sevru Calm Cream " + text})
        assert tuple(reading.holds) == ("multi_pack",), (text, reading.holds)
    shown = _shown(_read("skincare", {"title": "Sevru Calm Cream 50ml 50ml"}))
    assert shown == CALM_VARIANT, shown
    reading = _read("skincare", {"title": "Sevru Calm Cream 50ml + 30ml"})
    assert tuple(reading.holds) == ("set",), reading.holds
    # with a word between them nobody says that they are two of one
    title = {"title": "Sevru Calm Cream 50ml Day + 50ml Night"}
    reading = _read("skincare", title)
    assert reading.hold == "shade_or_size_unclear", reading.holds


def test_category_rules_w97_what_is_looked_at_before_a_shade_code(monkeypatch):
    """Whether the place before a code says that a shade follows is asked of a few signs
    and not of the whole title, so the time stays in step with its length. The answer
    hangs on no number of blanks."""
    readers = _inside("readers")
    assert hasattr(readers, "_PLACED"), "nothing is asked before a code (not built)"
    placed, sizes = readers._PLACED, []

    class Counted:
        def search(self, text, *more):
            sizes.append(len(text))
            return placed.search(text, *more)

    monkeypatch.setattr(readers, "_PLACED", Counted())
    title = "Nadira Velvet Foundation " + "N12 " * 200
    _read("makeup", {"title": title})
    assert len(sizes) > 100, len(sizes)
    assert max(sizes) <= 32, "%d signs were looked at before one code" % max(sizes)
    for before, wanted in ((" in", True), (" shade", True), (" silk", False)):
        for blanks in (1, 40):
            text = "velvet lipstick" + before + " " * blanks + "265"
            code = re.compile("(265)").search(text)
            place = readers._Place(text, code, "", len(text))
            assert place.is_placed is wanted, (before, blanks)
    # what stands before the versions of a title is looked at once, however many there
    # are
    assert hasattr(readers, "_names_a_form"), "no version is asked (not built)"
    looked, names_a_form = [], readers._names_a_form

    def counted(work, text):
        looked.append(len(text))
        return names_a_form(work, text)

    monkeypatch.setattr(readers, "_names_a_form", counted)
    title = "Sevru Calm " + "V2 " * 200 + "Cream 50ml"
    shown = _shown(_read("skincare", {"title": title}))
    assert shown == _care("calm-v2"), shown
    assert len(looked) == 1, "%d texts were looked at for one title" % len(looked)
    # the values of the list are looked for around a sign that is a word, and around no
    # other
    assert hasattr(readers, "_is_in_a_value"), "no value is asked (not built)"
    asked, is_in_a_value = [], readers._is_in_a_value

    def asks(work, text, place):
        asked.append(place)
        return is_in_a_value(work, text, place)

    monkeypatch.setattr(readers, "_is_in_a_value", asks)
    for title, times in (
        ("Halo Lipstick - Cinnabar", 0),
        ("Halo Lipstick Cinnabar", 0),
        ("Halo Lipstick in Cinnabar", 1),
    ):
        asked.clear()
        _listed(title, SHADES)
        assert len(asked) == times, (title, len(asked))
    # a name that the title has again and again is held against the option once
    assert hasattr(readers, "_says_no_other"), "no other value is asked (not built)"
    held, says_no_other = [], readers._says_no_other

    def says(*args):
        held.append(args[-1])
        return says_no_other(*args)

    monkeypatch.setattr(readers, "_says_no_other", says)
    values = tuple("%d Rosal" % number for number in range(1000, 1050))
    _listed("Halo Lipstick " + "Rosal " * 150, values, "1049 Rosal")
    assert 0 < len(held) <= len(values), "%d values were asked" % len(held)
    # nor is a number of the option held against the list for each name of the title
    asks, is_one_shade = [], readers._is_one_shade

    def compared(*args):
        asks.append(args[-1])
        return is_one_shade(*args)

    monkeypatch.setattr(readers, "_is_one_shade", compared)
    letters = "abcdefghijklmnopqrst"
    values = tuple("Rosal" + letter for letter in letters)
    _listed("Halo Lipstick " + " ".join(values), values, "265")
    assert 0 < len(asks) <= 3 * len(values), "%d were compared" % len(asks)


# --- a name that is handed in stays whole, a unit is no version


#: words that a reader takes for a code, a version, hours, a word of being real, or
#: a pack
READ_WORDS = ("V2", "N7", "7K4", "Genuine", "Authentic", "Refill", "Mini")
READ_WORDS += ("Travel Size", "24H")


def test_category_rules_w47_no_reader_looks_inside_a_name_that_is_handed_in():
    """A house and a line stay whole, whatever word they hold: the listing has the key
    of one with a plain name in the same place."""
    wrong = []
    for word in READ_WORDS:
        house, line = word.lower() + " dune", "silk " + word.lower()
        houses = HOUSES + ((house, (house,)),)
        for category, title, axis in (
            ("makeup", "%s Velvet Foundation 265 30ml", "nadira"),
            ("skincare", "%s Calm Cream 50ml", "sevru"),
        ):
            plain = _shown(_read(category, {"title": title % "Tavri"}))
            wanted = plain.replace("|tavri|", "|%s|" % house.replace(" ", "-"))
            shown = _shown(_read(category, {"title": title % (word + " Dune")}, houses))
            wrong += [] if shown == wanted else [(house, category, shown)]
            lines = LINES + ((line, axis, False),)
            title = title.replace("Velvet", "Loft").replace("Calm", "Loft")
            plain = _shown(_read(category, {"title": title % axis}))
            name = "%s Silk %s" % (axis, word)
            shown = _shown(_read(category, {"title": title % name}, lines=lines))
            words = "-".join(sorted({"loft", *line.split()}))
            wanted = plain.replace("|loft|", "|%s|" % words)
            wrong += [] if shown == wanted else [(line, category, shown)]
    assert wrong == [], (len(wrong), wrong[:3])


def test_category_rules_w51_a_line_is_no_shade_and_a_pack_beside_it_counts():
    """A foundation of the line "velvet v2" that prints no shade has none. The same word
    outside the name is read as ever."""
    lines = LINES + (("velvet v2", "nadira", False),)
    title = {"title": "Nadira Velvet V2 Foundation 30ml"}
    reading = _read("makeup", title, lines=lines)
    assert tuple(reading.holds) == ("shade_not_read",), _shown(reading)
    assert {"v2", "velvet"} <= {*reading.tokens}
    houses = HOUSES + (("mini dune", ("mini dune",)),)
    title = {"title": "Mini Dune Calm Cream Mini 20ml"}
    shown = _shown(_read("skincare", title, houses))
    assert shown == _care("calm", size="20ml", pack="mini").replace(
        "sevru", "mini-dune"
    )
    # a set or a kit holds, also inside a name
    for word in ("Kit", "Set"):
        name = word.lower() + " dune"
        houses = HOUSES + ((name, (name,)),)
        title = {"title": word + " Dune Calm Cream 50ml"}
        reading = _read("skincare", title, houses)
        assert reading.hold == word.lower(), (word, _shown(reading))
    # a house or a line between a price and its number says nothing of the price
    for title in ("BD Nadira 15", "- BD Nadira 265", "BHD Nim Halo 15"):
        reading = _read("makeup", {"title": "Nadira Velvet Lipstick " + title})
        assert "shade_not_read" in reading.holds, (title, _shown(reading))
    # a pack of which one word alone stands in the name is read
    lines = LINES + (("dune travel", "sevru", False),)
    title = {"title": "Sevru Dune Travel Size Cream 50ml"}
    reading = _read("skincare", title, lines=lines)
    assert reading.pack == "travel", _shown(reading)


def test_category_rules_w96_a_number_with_its_unit_is_no_version():
    """The number behind "gen" is that of the size when a unit stands behind it."""
    for category, one, other, wanted in (
        (
            "makeup",
            "Nadira Next Gen 3 g Lipstick - Rosal",
            "Nadira Next Gen Lipstick 3 g - Rosal",
            _lips("gen-next", "n:rosal", "3g"),
        ),
        (
            "skincare",
            "Sevru Next Gen 50 ml Cream",
            "Sevru Next Gen Cream 50 ml",
            _care("gen-next"),
        ),
    ):
        for title in (one, other):
            shown = _shown(_read(category, {"title": title}))
            assert shown == wanted, (title, shown)
    for title in ("Sevru Gen 2 Cream 50ml", "Sevru Gen 2 50ml Cream"):
        shown = _shown(_read("skincare", {"title": title}))
        assert shown == _care("gen2"), (title, shown)


# ---------------------------------------------------------------------------
# CONTROL rows (green before and after)
# ---------------------------------------------------------------------------


def _package_trees():
    """The package's sources by file name; empty while there is no package."""
    folder = ROOT / PACKAGE_REL
    out = {}
    for path in sorted(folder.rglob("*.py")):
        text = path.read_bytes().decode("utf-8").replace("\r\n", "\n")
        out[path.relative_to(folder).as_posix()] = ast.parse(text)
    return out


def _docstrings(tree):
    """The nodes that are docstrings of a module, a class or a function."""
    kinds = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, kinds) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                out.add(id(first.value))
    return out


def _deploy_files():
    """Every railway*.json and railway*.toml of the repository, in any folder."""
    out = []
    for folder, below, names in os.walk(ROOT):
        below[:] = [
            d for d in below if d not in SKIPPED_FOLDERS and not d.startswith(".")
        ]
        out.extend(
            Path(folder) / name
            for name in names
            if name.startswith("railway") and name.endswith((".json", ".toml"))
        )
    return sorted(out)


def _watch_hits(pattern, rel):
    pattern = pattern.strip("/")
    return fnmatch.fnmatchcase(rel, pattern) or rel.startswith(pattern + "/")


def test_category_rules_c01_the_fragrance_word_list_is_untouched():
    data = (ROOT / FRAGRANCE_REL).read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(data).hexdigest() == FRAGRANCE_SHA


def _naming_the_package(files):
    """The files, each a path and its bytes, that name the package and may not."""
    return sorted(
        rel
        for rel, data in files.items()
        if b"category_rules" in data
        and not rel.startswith(PACKAGE_REL + "/")
        and rel not in MAY_NAME_THE_PACKAGE
    )


def _watching_the_package(patterns):
    """What a deploy file watches of the package and may not: file, pattern, path."""
    return [
        (name, pattern, rel)
        for name, pattern in patterns
        if name not in MAY_WATCH_THE_PACKAGE
        for rel in AREA
        if _watch_hits(pattern, rel)
    ]


def test_category_rules_c02_nothing_of_the_app_names_the_package():
    """But the one script that may. Nothing to look at before the package exists: then
    no file can name it."""
    files = {
        path.relative_to(ROOT).as_posix(): path.read_bytes()
        for top in ("app", "scripts")
        for path in (ROOT / top).rglob("*.py")
    }
    assert "app/main.py" in files, "no file of the app was read"
    found = _naming_the_package(files)
    assert found == [], found


def test_category_rules_c03_no_setting_no_clock_no_chance_and_one_file_read():
    """Nothing to look at before the package exists."""
    trees = _package_trees()
    found, reads = [], []
    for name, tree in trees.items():
        for node in ast.walk(tree):
            words = []
            if isinstance(node, ast.Name):
                words = [node.id]
            elif isinstance(node, ast.Attribute):
                words = [node.attr]
            elif isinstance(node, (ast.Import, ast.ImportFrom)):
                words = [part for a in node.names for part in a.name.split(".")]
                words += (getattr(node, "module", None) or "").split(".")
            found += [(name, w) for w in words if w in BANNED_NAMES]
            reads += [(name, w) for w in words if w in FILE_READS]
    assert found == [], found
    assert reads == ([("lists.py", "read_text")] if trees else []), reads


def test_category_rules_c04_what_the_package_imports():
    """Nothing to look at before the package exists."""
    found = []
    for name, tree in _package_trees().items():
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                found += [
                    (name, a.name) for a in node.names if a.name not in ALLOWED_IMPORTS
                ]
            elif isinstance(node, ast.ImportFrom):
                module = node.module or ""
                own = node.level == 1 or (
                    node.level == 0 and (module + ".").startswith(PACKAGE + ".")
                )
                if own or (node.level == 0 and module in ALLOWED_IMPORTS):
                    continue
                found += [
                    (name, "." * node.level + module, a.name)
                    for a in node.names
                    if node.level or (module, a.name) != CLEANER
                ]
    assert found == [], found


def test_category_rules_c05_no_watch_list_names_a_new_file():
    """But that of the one deploy file that may."""
    patterns = []
    for path in _deploy_files():
        text = path.read_bytes().decode("utf-8")
        doc = json.loads(text) if path.suffix == ".json" else tomllib.loads(text)
        rel = path.relative_to(ROOT).as_posix()
        for pattern in (doc.get("build") or {}).get("watchPatterns") or []:
            patterns.append((rel, pattern))
    assert patterns, "no watch list was read"
    hits = _watching_the_package(patterns)
    assert hits == [], hits


def test_category_rules_c06_the_import_registry_is_untouched():
    text = (ROOT / REGISTRY_REL).read_bytes().decode("utf-8")
    values = [
        node.value
        for node in ast.parse(text).body
        if isinstance(node, ast.AnnAssign)
        and isinstance(node.target, ast.Name)
        and node.target.id == "REGISTRY"
    ]
    assert len(values) == 1, "the registry is not one literal"
    entries = tuple(
        (key.value, call.func.id) for key, call in zip(values[0].keys, values[0].values)
    )
    assert entries == REGISTRY_ENTRIES
    assert "category_rules" not in ast.dump(values[0])


def test_category_rules_c07_no_word_of_praise():
    """No single word the package can give is or holds one of five words of praise.
    Nothing to look at before the package exists."""
    found = []
    for name, tree in _package_trees().items():
        docstrings = _docstrings(tree)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Constant) or id(node) in docstrings:
                continue
            if isinstance(node.value, str) and re.fullmatch(r"\w+", node.value):
                text = node.value.lower()
                found += [(name, text) for word in PRAISE if word in text]
    assert found == [], found


def test_category_rules_c08_the_two_paths_that_are_let_in_and_their_neighbours():
    """One script may name the package and one deploy file may watch its files, each by
    its exact path. The files here are made up."""
    text = b"from app.services import category_rules"
    neighbours = (
        "scripts/feed_beauty_count_2.py",
        "scripts/feed_beauty.py",
        "scripts/more/feed_beauty_count.py",
        "app/feed_beauty_count.py",
    )
    files = {rel: text for rel in ("scripts/feed_beauty_count.py", *neighbours)}
    found = _naming_the_package(files)
    assert found == sorted(neighbours), found
    deploy = ("railway.json", "railway.judge.json", "backend/railway.feedwalker.json")
    watched = PACKAGE_REL + "/**"
    patterns = [(rel, watched) for rel in ("railway.feedwalker.json", *deploy)]
    found = {rel for rel, _, _ in _watching_the_package(patterns)}
    assert found == {*deploy}, found
