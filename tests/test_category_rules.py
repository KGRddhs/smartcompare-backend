"""The reading rules for makeup and skincare: app/services/category_rules.

A package of pure functions reads one shop title into a form, a shade, a size, an SPF, a
strength and a pack, builds a product key and a variant key, holds what it cannot read
safely, looks at a whole run of listings, and answers for a pair of listings.

RED rows fail while the package or its data files do not exist, on an AssertionError
inside their body: the package is reached through _pkg() (find_spec plus an assertion),
every name of it through _name(), a data file or the titles file through _json().
CONTROL rows (cNN) hold before and after. c02, c03, c04 and c07 have nothing to look at
until the package exists; each says so.

l01 to l11: the word lists and the form table. kNN: one title each, the fields and the
expected key in tests/fixtures/cat_cases/rules_titles.json. s01 to s09: keys and codes,
and names or values that are hard to read. g01 to g28: a run of listings. p01 to p20:
a pair. f01 to f10: a shopper's own words.
x01 and x02: the names, parameters and hold words other modules build on.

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
import time
import tomllib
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
    "common": "9a50ad76aeba65edf551b52771c74ef9021581e5522575c7f210d392c373a884",
    "makeup": "feae6440675ccd5af2dfca544a80b97c5f54250b0b27b063dc988b9fc718bbfb",
    "skincare": "cdf20586cc0ae01c4953154c60f240afe2e92e1971b63b8b9bae5c8dc9d70707",
}
CATEGORIES = ("makeup", "skincare")
AXES = {
    "makeup": ("shade", "size", "spf", "pack"),
    "skincare": ("size", "strength", "spf", "shade", "pack"),
}
KEY_VERSION = {"makeup": "mk1", "skincare": "sc1"}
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
#: how many Arabic form phrases and sun phrases the lists hold
ARABIC_PHRASES = {"makeup": 25, "skincare": 18}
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
)
BRAND_HOLD = "brand_unclear"
GROUP_HOLDS = (
    "barcode_conflict",
    "key_conflict",
    "strength_partial",
    "identity_ambiguous",
)

# ---------------------------------------------------------------------------
# codes: good check digits, one bad check digit, a placeholder
# ---------------------------------------------------------------------------

CODE_A = "9521000006010"
CODE_B = "9521000006027"
CODE_8 = "95200019"
CODE_12 = "410000000014"
CODE_14 = "19521000006017"
CODE_BAD = "9521000006011"
PLACEHOLDER = "0" * 13

# ---------------------------------------------------------------------------
# titles
# ---------------------------------------------------------------------------

#: k84 is a row of its own: it reads no expected key
TITLE_IDS = tuple("K%02d" % n for n in range(1, 166) if n != 84)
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
}
#: for each title: more than twenty times what it needs, so a slow machine passes; a
#: step that sets each amount or percent against each other one needs longer still
LONG_SECONDS = {
    "words": 8.0,
    "grams": 12.0,
    "millilitres": 10.0,
    "percents": 48.0,
    "sun words": 8.0,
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
        "sevru|64-veil|cream",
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
OTHER_WORDS = (
    "different words_differ",
    "different different_products",
    "different words_differ",
    "unverified no_alias",
    "rejected_wrong_variant words_differ",
)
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
        (
            "different words_differ",
            "different different_products",
            "different words_differ",
            "documented_alias successor",
            "rejected_wrong_variant words_differ",
        ),
    ),
    "p08_no_evidence": (
        "skincare",
        CLOVER,
        NIACINAMIDE,
        (("same_item", CLOVER_KEY, NIACINAMIDE_KEY, ""),),
        OTHER_WORDS,
    ),
    "p09_renamed": (
        "skincare",
        CLOVER,
        NIACINAMIDE,
        (("renamed_same_formula", CLOVER_KEY, NIACINAMIDE_KEY, "house notice"),),
        (
            "different words_differ",
            "unverified formula_unknown",
            "different words_differ",
            "documented_alias renamed_same_formula",
            "rejected_wrong_variant words_differ",
        ),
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
        OTHER_MARKS,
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

PRODUCT_DIFFERENT = ("brand_differs", "form_differs", "words_differ")
PRODUCT_OPEN = (
    "held",
    "candidates",
    "not_found",
    "form_refines",
    "edition_words_only",
    "subset",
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
        "unverified": ("formula_unknown",),
    },
    "same_variant": {
        "same": ("all_axes_equal",),
        "different": ("axis_differs",) + PRODUCT_DIFFERENT,
        "unverified": ("axis_unread", "no_variant") + PRODUCT_OPEN,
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
    "load_rules": "(category, *, brands=(), lines=())",
    "refines": "(rules, special, general)",
    "category_of": "(text)",
    "read_listing": (
        "(rules, *, title, option_text='', brand_text='', shade_text='', "
        "size_value=None, size_unit='', spf_text='', shades=())"
    ),
    "product_key": "(reading)",
    "variant_key": "(reading)",
    "split_variant_key": "(key)",
    "value_join": "(code)",
    "is_placeholder": "(code)",
    "group_pass": "(rules, listings, stored=(), aliases=())",
    "side_of": (
        "(reading, *, formula='', market='', several_formulas=False, "
        "siblings=(), candidates=())"
    ),
    "side_from_key": (
        "(rules, key='', *, marks=(), formula='', market='', "
        "several_formulas=False, siblings=(), candidates=())"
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
    "Stored": "(product_key, variant_key='', hosts=(), codes=(), confirmed=False)",
    "Alias": "(kind, from_key, to_key, evidence)",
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
#: files of app/ and scripts/ that may name the package, by exact path: none
MAY_NAME_THE_PACKAGE = ()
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


@functools.lru_cache(maxsize=None)
def _rules(category, brands=HOUSES, lines=LINES):
    return _name("load_rules")(category, brands=brands, lines=lines)


def _read(category, fields, brands=HOUSES, lines=LINES):
    return _name("read_listing")(_rules(category, brands, lines), **fields)


def _shown(reading):
    """The variant key, or the hold words of a reading that has none."""
    key = _name("variant_key")(reading)
    return key if key else "held " + ",".join(reading.holds)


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
        "common": ("common-lists-3", None),
        "makeup": ("makeup-lists-1", "mk1"),
        "skincare": ("skincare-lists-1", "sc1"),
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
            assert (form.type, form.area) == ("sunscreen", "face"), code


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
    """Each Arabic form phrase, with and without the two letters of the article."""
    wrong = []
    for category in CATEGORIES:
        doc = _json(LEXICON_REL[category])
        found = [(p[0], p[1], "") for p in doc["phrases"] if not p[0].isascii()]
        found += [
            (word, "sunscreen", " SPF50")
            for word in doc["sun_words"]
            if not word.isascii()
        ]
        assert len(found) == ARABIC_PHRASES[category], category
        for text, code, tail in found:
            for phrase in (text, "\u0627\u0644" + text):
                title = "Sevru Aura " + phrase + tail
                got = _read(category, {"title": title}).form
                if got != code:
                    wrong.append((phrase, code, got))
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
        assert rules.lists_version == "common-lists-3+%s-lists-1" % category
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
    rules = _name("load_rules")("makeup", brands=brands)
    title = "Ostmere Loft 24H Foundation 265 30ml"
    reading = _name("read_listing")(rules, title=title)
    assert _shown(reading) == "makeup|ostmere|loft|foundation|c:265|30ml|unread|retail"
    assert reading.fact("wear_claim") == ("24h",)


def test_category_rules_l11_a_pan_word_alone_names_no_category():
    category_of = _name("category_of")
    for word in ("Duo", "Trio", "Quad", "Palette"):
        assert category_of("Sevru Aura Candle " + word) is None, word
    assert category_of("Sevru Aura Eyeshadow Palette") == "makeup"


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
    assert _shown(reading) == _wanted(row)
    if "key" in expect:
        assert tuple(reading.holds) == ()
        assert reading.hold == ""
        product = "|".join(expect["key"].split("|")[:4])
        assert _name("product_key")(reading) == product
        assert set(reading.counts) == set(expect.get("counts", ()))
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
    nothing = (("odd", ("-",)),)
    reading = _read("skincare", {"title": CALM["title"]}, nothing, ())
    assert tuple(reading.holds) == (BRAND_HOLD,)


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
    assert (asked.size, asked.tokens) == ("unread", ("calm",))
    lipstick = {"title": "Nadira Velvet Lipstick", "shades": 5}
    assert tuple(_read("makeup", lipstick).holds) == ("shade_not_read",)
    answer = _resolve("skincare", asked, (CALM_KEY,), (None, "x"))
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


# ---------------------------------------------------------------------------
# a run of listings (RED)
# ---------------------------------------------------------------------------


def _listing(ref, category, title, *codes, host=None):
    """A listing; a bare code is a gtin; ref a stands at s1, b at s2, and so on."""
    pairs = tuple(("gtin", c) if isinstance(c, str) else c for c in codes)
    where = host or "s%d.example.test" % (ord(ref) - 96)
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
    stored = _name("Stored")
    longer = (
        "makeup|nadira|dewy-nim-soft|foundation",
        "makeup|nadira|matte-nim-plain|foundation",
    )
    short = _listing("a", "makeup", "Nadira Nim Foundation 265 30ml")
    for order in (longer, longer[::-1]):
        _, out = _run("makeup", [short], [stored(key) for key in order])
        _assert_held(out["a"], "identity_ambiguous", longer)


def test_category_rules_g02_a_successor_names_the_short_product():
    alias = _name("Alias")
    listing = _listing("a", "skincare", CALM["title"])
    stored = [_name("Stored")(BARRIER_KEY)]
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
    make = _name("Stored")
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
    stored = [_name("Stored")(VELVET_KEY, other, ("s9.example.test",), codes)]
    _, out = _run("makeup", listings[:1], stored)
    _assert_held(out["a"], "barcode_conflict", (VELVET_KEY,))


def test_category_rules_g07_two_codes_on_one_key_at_two_hosts():
    listings = [_velvet("a", "265 30ml", CODE_A), _velvet("b", "265 30ml", CODE_B)]
    _, out = _run("makeup", listings)
    _assert_held(out["a"], "key_conflict")
    _assert_held(out["b"], "key_conflict")
    codes = (("gtin", CODE_B),)
    stored = [_name("Stored")(VELVET_KEY, VELVET_VARIANT, ("s9.example.test",), codes)]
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
    stored = [_name("Stored")(VELVET_KEY, VELVET_VARIANT, hosts, codes)]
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
        _listing("c", "skincare", "Sevru Calm Cream Rich 50ml", CODE_A),
        _listing("d", "skincare", "Sevru Calm Cream", CODE_A),
        _listing("e", "skincare", CALM["title"], CODE_A),
    ]
    _, first = _run("skincare", listings)
    rich = "skincare|sevru|calm-rich|cream"
    night = "skincare|sevru|calm-night|cream"
    tail = "|50ml|unread|unread|none|retail"
    _assert_held(first["a"], "identity_ambiguous", (night, rich))
    _assert_keyed(first["b"], night + tail)
    _assert_keyed(first["c"], rich + tail)
    _assert_held(first["d"], "size_not_read")
    _assert_keyed(first["e"], rich + tail)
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
    make = _name("Stored")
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
    alias = _name("Alias")
    listing = _listing("a", "skincare", CALM["title"])
    stored = [_name("Stored")(BARRIER_KEY)]
    for target in (CALM_KEY + "|n:rose", "calm cream", CALM_KEY):
        known = [alias("same_item", CALM_KEY, target, "house notice")]
        _, out = _run("skincare", [listing], stored, known)
        _assert_held(out["a"], "identity_ambiguous", (BARRIER_KEY,))


def test_category_rules_g21_a_run_handed_in_as_iterators():
    make = _name("Stored")
    listings = [
        _listing("a", "skincare", CALM["title"]),
        _listing("b", "skincare", "Sevru Barrier Cream 50ml"),
    ]
    barrier = "skincare|sevru|barrier|cream"
    stored = [make(BARRIER_KEY), make(CALM_KEY, confirmed=True), make(barrier)]
    known = [_name("Alias")("successor", barrier, BARRIER_KEY, "house notice")]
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
        _listing("c", "skincare", "Sevru Calm Cream Rich 50ml", CODE_A),
        _listing("d", "skincare", "Sevru Calm Cream", CODE_A),
    ]
    _, out = _run("skincare", listings)
    _assert_held(out["d"], "size_not_read")


def test_category_rules_g24_which_name_leads_a_joined_group():
    """The one at most hosts, then the one with most words, then the first."""
    night = "skincare|sevru|calm-night|cream|50ml|unread|unread|none|retail"
    calm = _listing("a", "skincare", CALM["title"], CODE_A)
    again = _listing("b", "skincare", CALM["title"], CODE_A)
    rich = _listing("c", "skincare", "Sevru Calm Cream Rich 50ml", CODE_A)
    dark = _listing("d", "skincare", "Sevru Calm Night Cream 50ml", CODE_A)
    for listings, wanted in (
        ((calm, again, rich), CALM_VARIANT),
        ((rich, dark), night),
    ):
        for order in (listings, listings[::-1]):
            _, out = _run("skincare", order)
            assert {o.variant_key for o in out.values()} == {wanted}, wanted


def test_category_rules_g25_a_joined_short_name_is_settled():
    listings = [
        _listing("a", "skincare", CALM["title"], CODE_A),
        _listing("b", "skincare", CALM["title"], CODE_A),
    ]
    _, out = _run("skincare", listings, [_name("Stored")(BARRIER_KEY)])
    _assert_keyed(out["a"], CALM_VARIANT)
    _assert_keyed(out["b"], CALM_VARIANT)


def test_category_rules_g26_which_aliases_settle_a_short_name():
    alias = _name("Alias")
    listing = _listing("a", "skincare", CALM["title"])
    stored = [_name("Stored")(BARRIER_KEY)]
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
    _, out = _run("skincare", listings, [_name("Stored")(BARRIER_KEY)])
    _assert_held(out["a"], "identity_ambiguous", (BARRIER_KEY,))
    _assert_held(out["b"], "kit")
    alone = _listing("a", "skincare", CALM["title"], CODE_A, CODE_B)
    _, out = _run("skincare", [alone], [_name("Stored")(BARRIER_KEY)])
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


# ---------------------------------------------------------------------------
# a pair (RED)
# ---------------------------------------------------------------------------


def _side(category, given):
    """A side from a stored key when ``key`` is given, else from a title just read."""
    given = dict(given)
    if "key" in given:
        return _name("side_from_key")(_rules(category), **given)
    own = ("formula", "market", "several_formulas", "siblings", "candidates")
    kept = {name: given.pop(name) for name in own if name in given}
    return _name("side_of")(_read(category, given), **kept)


def _answers(category, a, b, aliases=()):
    """The five answers, each as its value and its reason."""
    rules = _rules(category)
    linked = tuple(_name("Alias")(*alias) for alias in aliases)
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
        assert _answers(*_pair(name)) == PAIRS[name][4], name


def test_category_rules_p01_one_name_inside_the_other():
    _check_pairs("p01_subset", "p01_turned", "p01_no_word")


def test_category_rules_p02_only_edition_words_differ():
    _check_pairs("p02_new", "p02_new_formula")


def test_category_rules_p03_an_edition_word_and_another_word_differ():
    _check_pairs("p03_t8")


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
        linked = tuple(_name("Alias")(*alias) for alias in aliases)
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
    side_of, from_key = _name("side_of"), _name("side_from_key")
    keyed = _keyed_titles()
    marked = 0
    for category in CATEGORIES:
        rules = _rules(category)
        sides = []
        for row, reading in keyed:
            if row["category"] == category:
                key = _name("variant_key")(reading)
                stored = from_key(rules, key, marks=reading.facts)
                assert stored.state == "variant", row["id"]
                sides.append((row["id"], side_of(reading), stored))
        for one, other in itertools.combinations_with_replacement(sides, 2):
            read = _answers(category, one[1], other[1])
            assert _answers(category, one[2], other[2]) == read, (one[0], other[0])
            marked += read[1] == "different printed_marks_differ"
    assert marked, "no pair of titles prints two different marks"
    rules = _rules("skincare")
    calm = _side("skincare", CALM)
    product = from_key(rules, CALM_KEY)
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
    _check_pairs("p18_uva_marks")


def test_category_rules_p19_aliases_and_candidates_handed_in_as_iterators():
    rules = _rules("skincare")
    for name in ("p08_same_item", "p08_successor", "p09_renamed"):
        _, a, b, aliases = _pair(name)
        linked = tuple(_name("Alias")(*alias) for alias in aliases)
        whole = _name("pair_answers")(rules, a, b, iter(linked))
        got = [getattr(whole, function) for function in FUNCTIONS]
        assert tuple("%s %s" % (x.value, x.reason) for x in got) == PAIRS[name][4], name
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
    for text in ("", "looking for", "\u062d\u0644\u0648", "50ml"):
        asked = _ask("skincare", text)
        assert (asked.brand_axis, asked.tokens, asked.forms) == ("", (), ()), text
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
    names = tuple(SIGNATURES) + CLASSES + HOLD_NAMES
    assert sorted(_name("__all__")) == sorted(names)
    for name, wanted in {**SIGNATURES, **MADE_BY_CALLERS}.items():
        assert _plain_signature(_name(name)) == wanted, name
    for name in CLASSES:
        made = _name(name)
        assert dataclasses.is_dataclass(made), name
        assert made.__dataclass_params__.frozen, "%s can be changed" % name


def test_category_rules_x02_the_hold_words():
    assert _name("KIND_HOLDS") == KIND_HOLDS
    assert _name("LISTING_HOLDS") == LISTING_HOLDS
    assert len(LISTING_HOLDS) == 14
    assert _name("BRAND_HOLD") == BRAND_HOLD
    assert _name("GROUP_HOLDS") == GROUP_HOLDS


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


def test_category_rules_c02_nothing_of_the_app_names_the_package():
    """Nothing to look at before the package exists: then no file can name it."""
    found = []
    for top in ("app", "scripts"):
        for path in sorted((ROOT / top).rglob("*.py")):
            rel = path.relative_to(ROOT).as_posix()
            if rel.startswith(PACKAGE_REL + "/") or rel in MAY_NAME_THE_PACKAGE:
                continue
            if b"category_rules" in path.read_bytes():
                found.append(rel)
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
    patterns = []
    for path in _deploy_files():
        text = path.read_bytes().decode("utf-8")
        doc = json.loads(text) if path.suffix == ".json" else tomllib.loads(text)
        rel = path.relative_to(ROOT).as_posix()
        for pattern in (doc.get("build") or {}).get("watchPatterns") or []:
            patterns.append((rel, pattern))
    assert patterns, "no watch list was read"
    hits = [(f, p, rel) for f, p in patterns for rel in AREA if _watch_hits(p, rel)]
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
