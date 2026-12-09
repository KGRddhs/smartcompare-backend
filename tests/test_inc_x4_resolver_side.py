"""INC-X4 (spec version 2, ruling ORCH-DATA-C): the product resolver keeps the side the shopper typed.

At main the model arm of app/services/product_resolver.py accepts a model line that leaves out a typed
men's word (guard (d) lets a qualifier lie outside the line's window), and a name with any Arabic
character waives guard (d) whole, so a typed men's OR women's word is lost there too: apply_resolution
then writes the model's line alone into the name and the search text, and the matcher shows the other
side's bottle. The build, in `_accept` only, after the answer is accepted and its concentration is
fixed: exactly ONE side stated by the typed core outside the window `_best_window` gives for the
accepted line (the whole core when it finds none), the answered brand's own tokens not read, and no
side word in the line itself: the line becomes "<line> for Men" or "<line> for Women" (the fixed
words). Both sides, or unisex in Latin or Arabic: nothing. NO own switch: the change acts only with
ENABLE_PRODUCT_RESOLVER on (group F is the ruling's control row: the resolver off, every answer, call
and log line as on main).

  test_red_*  fails at main f49ff06d on an assertion, passes after the build.
  test_pin_*  passes at main and after the build.
  *_i_fix1_*  (group I) also fails on an assertion at e4911052, the build before its fix round FIX1.
  *_i_fix1b_* (group I) also fails on an assertion at 68b006c4 (FIX1), the build before its fix round FIX1b.

The letter after red_ / pin_ is the group: A the rows of the spec's section 2 through
accept_model_side and apply_resolution, with the real matcher; B the same through resolve_pair (the
model call stubbed) and for a cached answer; C the typed forms; D the mixed-script rows and the Arabic
forms; E the pins of the spec's section 5; F the control row; G the flag mixes; H the limits of the
spec's section 7, pinned as they are; I the fix round FIX1 after the adversary review of the build: a
women's word split by a format character, a hyphen or a space; his and hers; a line holding unisex;
the fail-safe helper; the women's verdicts against the typed text; the rows of the review's mutants;
and the fix round FIX1b after the delta review of FIX1: a split "female" ("fe-male"), and a format
character between two words read as a space.

The expectations are the literals MEASURED on main 19229614 by the lane's probes x4_01 to x4_04 and
the review's r02 to r05 (product_resolver.py, price_service.py, category_gate.py and the data files
they read are unchanged up to f49ff06d): ported, never recomputed with the code under test. A row
marked "constructed" has no probe line: its main value follows from the waiver or the guard as the
spec states them, its kept value from the spec's rule. A model answer is a hand-made dict in the
shape `_parse_side` returns, or the fake SDK answer of tests/test_inc_r1_seam.py. Group I ports the
adversary review's measurements (its probes p2, p3b, p4 and p6, on main and on the build) and FIX1's
own probe of the typed text with the resolver off; its kept values follow the fix round's rule. The
FIX1b rows port the delta review's measurements (its probes d1, d8 and d9, on main, the build and
FIX1), except the token rows of _side_core (constructed); their kept values follow FIX1b's rule.

Hermetic: no network (the conftest netguard, the fake anthropic module and OpenAI client of the INC-R1
seam), no .env read, no real credential (the synthetic key is built at run time in the seam module).
Pure ASCII, LF: every non-ASCII character is built with chr() at run time.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import pathlib
import re
import sys
import types
from datetime import datetime

import pytest

import app.main  # noqa: F401  (FIRST: the dotenv guard)
from app.services import api_budget_service as abs_
from app.services import category_gate as cg
from app.services import llm_router as lr
from app.services import openai_service as osvc
from app.services import price_service as ps
from app.services import product_resolver as pr
import app.services.structured_comparison_service as scs
from app.utils import request_context as rc
from tests import test_inc_r1_seam as r1s

ROOT = pathlib.Path(__file__).resolve().parents[1]
LINES_FILE = ROOT / "data" / "fragrance_lines.json"
FLAG = "ENABLE_PRODUCT_RESOLVER"
GUARD = "ENABLE_IMAGE_RELEVANCE_GUARD"
WORDS = "ENABLE_IMAGE_GUARD_WORDS"
CAT = "fragrances"
REGION = "bahrain"
PARTNER = "Dior Sauvage EDP"
PARTNER_DICT = {
    "brand": "Dior",
    "name": "Sauvage",
    "variant": "EDP",
    "category": "fragrances",
    "search_query": "Dior Sauvage EDP",
}
JUNK_B = r1s._side("false", "Acme", "Nothing", "none", "low")
# the conftest's two test defaults survive the clean environment (every other ENABLE_ name goes)
KEEP = ("ENABLE_COHORT_PERSONALIZATION", "ENABLE_REFERRAL_SYSTEM")
# the probes' mix: the production matcher mix with the resolver on (x4_01, x4_02, r02, r05)
PROD_MIX = {
    "ENABLE_EXACT_PRICE_GATE": "true",
    "ENABLE_VARIANT_DESCRIPTOR_AXES": "true",
    "ENABLE_LISTING_MATCH_GUARD": "true",
    FLAG: "true",
}
# r04: x4_02's rows again with the twin guards and price-not-lost on (the same verdicts)
VERDICT_MIXES = {
    "prod": {},
    "twin_pnl": {"ENABLE_MATCH_TWIN_GUARDS": "true", "ENABLE_PRICE_NOT_LOST": "true"},
}
SEAM_TYPED = "Calvin Klein Eternity for Men"
E_GRAVE = chr(0xE8)


def _cp(*points):
    return "".join(chr(p) for p in points)


AR = _cp(0x0639, 0x0637, 0x0631)  # the Arabic word for perfume
AR_FOR_MEN = _cp(0x0644, 0x0644, 0x0631, 0x062C, 0x0627, 0x0644)
AR_FOR_WOMEN = _cp(0x0644, 0x0644, 0x0646, 0x0633, 0x0627, 0x0621)
AR_FOR_BOTH = _cp(0x0644, 0x0644, 0x062C, 0x0646, 0x0633, 0x064A, 0x0646)  # unisex
AR_YOUTHFUL = _cp(0x0634, 0x0628, 0x0627, 0x0628, 0x064A)  # not a side word (a stated limit)
AR_DOLCE_LIGHT_BLUE = " ".join(
    (
        _cp(0x062F, 0x0648, 0x0644, 0x062A, 0x0634, 0x064A),
        _cp(0x0644, 0x0627, 0x064A, 0x062A),
        _cp(0x0628, 0x0644, 0x0648),
    )
)
HERMES = "Herm" + E_GRAVE + "s"
TERRE = "Terre d'Herm" + E_GRAVE + "s"

# r05 (a): a typed Arabic spelling -> the normaliser's one token (code points). The seven side forms
# of the spec's section 3 are the tokens of rijal, rijali, rijaliya (men) and nisa, nisa without the
# hamza, nisai, nisaiya (women); lil-jinsayn is unisex; the last four are no side form (a limit).
NORM_FORMS = {
    "lil_rijal": ((0x0644, 0x0644, 0x0631, 0x062C, 0x0627, 0x0644), (0x0631, 0x062C, 0x0627, 0x0644)),
    "al_rijal": ((0x0627, 0x0644, 0x0631, 0x062C, 0x0627, 0x0644), (0x0631, 0x062C, 0x0627, 0x0644)),
    "rijali": ((0x0631, 0x062C, 0x0627, 0x0644, 0x064A), (0x0631, 0x062C, 0x0627, 0x0644, 0x064A)),
    "rijali_alef_maqsura": (
        (0x0631, 0x062C, 0x0627, 0x0644, 0x0649),
        (0x0631, 0x062C, 0x0627, 0x0644, 0x064A),
    ),
    "rijaliya": (
        (0x0631, 0x062C, 0x0627, 0x0644, 0x064A, 0x0629),
        (0x0631, 0x062C, 0x0627, 0x0644, 0x064A, 0x0647),
    ),
    "lil_nisa": ((0x0644, 0x0644, 0x0646, 0x0633, 0x0627, 0x0621), (0x0646, 0x0633, 0x0627, 0x0621)),
    "nisai": ((0x0646, 0x0633, 0x0627, 0x0626, 0x064A), (0x0646, 0x0633, 0x0627, 0x0626, 0x064A)),
    "nisai_alef_maqsura": (
        (0x0646, 0x0633, 0x0627, 0x0626, 0x0649),
        (0x0646, 0x0633, 0x0627, 0x0626, 0x064A),
    ),
    "nisaiya": (
        (0x0646, 0x0633, 0x0627, 0x0626, 0x064A, 0x0629),
        (0x0646, 0x0633, 0x0627, 0x0626, 0x064A, 0x0647),
    ),
    "nisa_no_hamza": ((0x0646, 0x0633, 0x0627), (0x0646, 0x0633, 0x0627)),
    "lil_jinsayn": (
        (0x0644, 0x0644, 0x062C, 0x0646, 0x0633, 0x064A, 0x0646),
        (0x062C, 0x0646, 0x0633, 0x064A, 0x0646),
    ),
    "harimi": ((0x062D, 0x0631, 0x064A, 0x0645, 0x064A), (0x062D, 0x0631, 0x064A, 0x0645, 0x064A)),
    "rajul": ((0x0631, 0x062C, 0x0644), (0x0631, 0x062C, 0x0644)),
    "imraa": ((0x0627, 0x0645, 0x0631, 0x0623, 0x0629), (0x0627, 0x0645, 0x0631, 0x0627, 0x0647)),
    "shababi": ((0x0634, 0x0628, 0x0627, 0x0628, 0x064A), (0x0634, 0x0628, 0x0627, 0x0628, 0x064A)),
}
AR_MEN_FORMS = ("al_rijal", "rijali", "rijali_alef_maqsura", "rijaliya")
AR_WOMEN_FORMS = ("nisai", "nisai_alef_maqsura", "nisaiya", "nisa_no_hamza")

# ---------------------------------------------------------------- the measured rows

# A, the spec's section 2 (x4_02 main / fix, x4_04 for the mixed-script row):
# id: (typed, model brand, model line, the line main keeps, the line kept with the side,
#      the text the matcher reads with it, the search text with it; None: not measured)
A_ROWS = {
    "eternity": (
        "Calvin Klein Eternity for Men",
        "Calvin Klein",
        "Eternity",
        "Eternity",
        "Eternity for Men",
        "Calvin Klein Eternity for Men",
        "Calvin Klein Eternity for Men",
    ),
    "euphoria": (
        "Calvin Klein Euphoria for him",
        "Calvin Klein",
        "Euphoria",
        "Euphoria",
        "Euphoria for Men",
        "Calvin Klein Euphoria for Men",
        "Calvin Klein Euphoria for Men",
    ),
    "obsession": (
        "Calvin Klein Obsession for Men",
        "Calvin Klein",
        "Obsession",
        "Obsession",
        "Obsession for Men",
        "Calvin Klein Obsession for Men",
        "Calvin Klein Obsession for Men",
    ),
    "vip212": (
        "Carolina Herrera 212 VIP Men",
        "Carolina Herrera",
        "212 VIP",
        "212 VIP",
        "212 VIP for Men",
        "Carolina Herrera 212 VIP for Men",
        "Carolina Herrera 212 VIP for Men",
    ),
    "marciano": (
        "Guess Marciano for Men",
        "Guess",
        "Marciano",
        "Marciano",
        "Marciano for Men",
        "Guess Marciano for Men",
        "Guess Marciano for Men",
    ),
    "cool_water": (
        "Davidoff Cool Water for Men",
        "Davidoff",
        "Cool Water",
        "Cool Water",
        "Cool Water for Men",
        "Davidoff Cool Water for Men",
        "Davidoff Cool Water for Men",
    ),
    "light_blue": (
        "Dolce & Gabbana Light Blue pour homme",
        "Dolce & Gabbana",
        "Light Blue",
        "Light Blue",
        "Light Blue for Men",
        "Dolce & Gabbana Light Blue for Men",
        "Dolce & Gabbana Light Blue for Men",
    ),
    "eros_ar": (AR + " Versace Eros for women", "Versace", "Eros", "Eros", "Eros for Women", None, None),
}
# the stored titles of the 17 Nov export (x4_02): (the men's, the women's, one that states no side)
A_TITLES = {
    "eternity": (
        "Calvin Klein Eternity for Men Natural Spray EDT 100ml",
        "Eternity for Women, edP 100ml (New Packaging) by Calvin Klein",
        "Calvin Klein Eternity EDP 100ml",
    ),
    "euphoria": (
        "Calvin Klein Euphoria for Men Natural Spray EDT 50ml",
        "Calvin Klein Euphoria for Women Natural Spray EDP 100ml",
        "Calvin Klein Euphoria EDP 100ml",
    ),
    "obsession": (
        "Obsession for Men, edT 125ml by Calvin Klein",
        "Obsession for Women, edP 100ml by Calvin Klein",
        None,
    ),
    "vip212": (
        "212 VIP MEN for Men, edT 100ml by Carolina Herrera",
        "212 VIP for Women, edP 80ml by Carolina Herrera",
        None,
    ),
    "marciano": (
        "Marciano for Men, edT 100ml by Guess",
        "Marciano for Women, edP 100ml by Guess",
        None,
    ),
    "cool_water": (
        "Davidoff Cool Water For Men EDT 75ml",
        "Cool Water for Women, edT 100ml by Davidoff",
        "Davidoff Cool Water EDT 125ml",
    ),
    "light_blue": (
        "Light Blue for Men, edT 100ml by Dolce and Gabbana",
        "Light Blue for Women, edT 100ml (New Packaging) by Dolce and Gabbana",
        "Dolce & Gabbana Light Blue EDT 100ml",
    ),
}
# (selection, display) MEASURED at main with main's text (x4_02 "main", r04): men, women, no side.
# With the kept text (x4_02 "fix", r04) every row reads men (True, True), women (False, False),
# no side (True, True).
A_MAIN_VERDICTS = {
    "eternity": ((True, True), (False, True), (True, True)),
    "euphoria": ((True, True), (True, True), (True, True)),
    "obsession": ((True, True), (True, True), None),
    "vip212": ((True, True), (True, True), None),
    "marciano": ((True, True), (True, True), None),
    "cool_water": ((True, True), (True, True), (True, True)),
    "light_blue": ((False, False), (False, True), (True, True)),
}
KEPT_MEN, KEPT_WOMEN, KEPT_NO_SIDE = (True, True), (False, False), (True, True)
A_MEN_PIN = tuple(r for r in sorted(A_TITLES) if A_MAIN_VERDICTS[r][0] == KEPT_MEN)
A_WOMEN_RED = tuple(r for r in sorted(A_TITLES) if A_MAIN_VERDICTS[r][1] != KEPT_WOMEN)
A_NO_SIDE_PIN = tuple(r for r in sorted(A_TITLES) if A_TITLES[r][2] is not None)

# C, the typed forms (r05 (c) main / v2; x4_02, x4_04):
# id: (typed, model brand, model line, the line main keeps, the line kept with the side)
C_RED = {
    "him_boss_bottled": (
        "Hugo Boss Boss Bottled for him",
        "Hugo Boss",
        "Boss Bottled",
        "Boss Bottled",
        "Boss Bottled for Men",
    ),
    "him_bottled": (
        "Hugo Boss Bottled for him",
        "Hugo Boss",
        "Boss Bottled",
        "Boss Bottled",
        "Boss Bottled for Men",
    ),
    "his": ("Calvin Klein Eternity his", "Calvin Klein", "Eternity", "Eternity", "Eternity for Men"),
    "male": ("Calvin Klein Eternity male", "Calvin Klein", "Eternity", "Eternity", "Eternity for Men"),
    "mens": ("Calvin Klein Eternity mens", "Calvin Klein", "Eternity", "Eternity", "Eternity for Men"),
    "man": ("Calvin Klein Eternity Man", "Calvin Klein", "Eternity", "Eternity", "Eternity for Men"),
    "man_after_line": ("Amouage Reflection Man", "Amouage", "Reflection", "Reflection", "Reflection for Men"),
    "capitals": (
        "CALVIN KLEIN ETERNITY POUR HOMME",
        "Calvin Klein",
        "Eternity",
        "Eternity",
        "Eternity for Men",
    ),
    "hyphen": ("Calvin Klein Eternity-Men", "Calvin Klein", "Eternity", "Eternity", "Eternity for Men"),
    "size_before_word": (
        "Calvin Klein Eternity 100ml for Men",
        "Calvin Klein",
        "Eternity",
        "Eternity",
        "Eternity for Men",
    ),
    "concentration_and_size_after_word": (
        "Calvin Klein Eternity for Men EDP 3.4 oz",
        "Calvin Klein",
        "Eternity",
        "Eternity",
        "Eternity for Men",
    ),
    "concentration_and_size_ml": (
        "Calvin Klein Eternity for Men EDT 100ml",
        "Calvin Klein",
        "Eternity",
        "Eternity",
        "Eternity for Men",
    ),
    "brand_inside_the_line": (
        "Calvin Klein Eternity for Men",
        "Calvin Klein",
        "Calvin Klein Eternity",
        "Calvin Klein Eternity",
        "Calvin Klein Eternity for Men",
    ),
    "line_carries_a_concentration": (
        "Calvin Klein Eternity for Men",
        "Calvin Klein",
        "Eternity EDP",
        "Eternity EDP",
        "Eternity EDP for Men",
    ),
    "misspelt_line": ("Calvin Klein Eternty for Men", "Calvin Klein", "Eternity", "Eternity", "Eternity for Men"),
    "pour_homme_guilty": ("Gucci Guilty pour homme", "Gucci", "Guilty", "Guilty", "Guilty for Men"),
    "pour_homme_encre_noire": (
        "Lalique Encre Noire pour homme",
        "Lalique",
        "Encre Noire",
        "Encre Noire",
        "Encre Noire for Men",
    ),
    "pour_homme_terre": (
        "Hermes Terre d'Hermes pour homme",
        "Hermes",
        "Terre d'Hermes",
        "Terre d'Hermes",
        "Terre d'Hermes for Men",
    ),
    "pour_homme_terre_accented": (HERMES + " " + TERRE + " pour homme", HERMES, TERRE, TERRE, TERRE + " for Men"),
    "pour_homme_light_blue_eau_intense": (
        "Dolce & Gabbana Light Blue Eau Intense pour homme",
        "Dolce & Gabbana",
        "Light Blue Eau Intense",
        "Light Blue Eau Intense",
        "Light Blue Eau Intense for Men",
    ),
    "pour_homme_dylan_blue": (
        "Versace Dylan Blue pour homme",
        "Versace",
        "Dylan Blue",
        "Dylan Blue",
        "Dylan Blue for Men",
    ),
    "man_before_the_line": (
        "Bvlgari Man Wood Essence",
        "Bvlgari",
        "Wood Essence",
        "Wood Essence",
        "Wood Essence for Men",
    ),
    "homme_before_the_line": ("Dior Homme Intense", "Dior", "Intense", "Intense", "Intense for Men"),
    "for_him_before_the_line": (
        "Narciso Rodriguez for him Bleu Noir",
        "Narciso Rodriguez",
        "Bleu Noir",
        "Bleu Noir",
        "Bleu Noir for Men",
    ),
    "the_line_is_the_house": ("Kenzo Homme", "Kenzo", "Kenzo", "Kenzo", "Kenzo for Men"),
    "ck_one": ("Calvin Klein CK One for men", "Calvin Klein", "CK One", "CK One", "CK One for Men"),
    "the_one": (
        "Dolce & Gabbana The One for men",
        "Dolce & Gabbana",
        "The One",
        "The One",
        "The One for Men",
    ),
    "for_men_lower_case": (
        "Tom Ford Ombre Leather for men",
        "Tom Ford",
        "Ombre Leather",
        "Ombre Leather",
        "Ombre Leather for Men",
    ),
}
# x4_02's other rows: the rewrite with the kept line (fix) and the verdicts, equal at main and fix
# id: (typed, model brand, model line, the kept text, the kept search text, ((title, (sel, show)), ...))
C_REWRITE = {
    "edt_100ml": (
        "Calvin Klein Eternity for Men EDT 100ml",
        "Calvin Klein",
        "Eternity",
        "Calvin Klein Eternity for Men EDT 100ml",
        "Calvin Klein Eternity for Men EDT",
        (
            ("Calvin Klein Eternity for Men Natural Spray EDT 100ml", (True, True)),
            ("Eternity for Women, edP 100ml (New Packaging) by Calvin Klein", (False, False)),
            ("Calvin Klein Eternity EDT 100ml", (True, True)),
        ),
    ),
    "dylan_blue": (
        "Versace Dylan Blue pour homme",
        "Versace",
        "Dylan Blue",
        "Versace Dylan Blue for Men",
        "Versace Dylan Blue for Men",
        (
            ("VERSACE P/HOMME DYLAN BLUE EDT 100ML", (True, True)),
            ("VERSACE P/FEMME DYLAN BLUE EDP SP", (False, False)),
        ),
    ),
    "ombre_leather": (
        "Tom Ford Ombre Leather for men",
        "Tom Ford",
        "Ombre Leather",
        "Tom Ford Ombre Leather for Men",
        "Tom Ford Ombre Leather for Men",
        (("Tom Ford Ombre Leather EDP 100ml", (True, True)),),
    ),
}

# D, the mixed-script rows (x4_03 / x4_04 / r05 (c)): (typed, brand, line, main's line, kept line)
D_RED = {
    "ar_before_for_men": (
        AR + " Calvin Klein Eternity for Men",
        "Calvin Klein",
        "Eternity",
        "Eternity",
        "Eternity for Men",
    ),
    "ar_for_men_after": (
        "Calvin Klein Eternity " + AR_FOR_MEN,
        "Calvin Klein",
        "Eternity",
        "Eternity",
        "Eternity for Men",
    ),
    "ar_before_for_women": (AR + " Versace Eros for women", "Versace", "Eros", "Eros", "Eros for Women"),
    "ar_for_women_after": ("Versace Eros " + AR_FOR_WOMEN, "Versace", "Eros", "Eros", "Eros for Women"),
    "ar_before_for_her": (AR + " Creed Aventus for her", "Creed", "Aventus", "Aventus", "Aventus for Women"),
    "ar_her_before_the_line": (
        AR + " Burberry Her London Dream",
        "Burberry",
        "London Dream",
        "London Dream",
        "London Dream for Women",
    ),
    "ar_lady_before_the_line": (
        AR + " Paco Rabanne Lady Million",
        "Paco Rabanne",
        "Million",
        "Million",
        "Million for Women",
    ),
    "ar_homme_before_the_line": (AR + " Dior Homme Intense", "Dior", "Intense", "Intense", "Intense for Men"),
    "ar_no_window": (
        AR + " Calvin Klein Eternity for Men",
        "Calvin Klein",
        "Eternity Aqua",
        "Eternity Aqua",
        "Eternity Aqua for Men",
    ),
    "ar_mens_apostrophe": (
        AR + " Calvin Klein Eternity Men's",
        "Calvin Klein",
        "Eternity",
        "Eternity",
        "Eternity for Men",
    ),
    "ar_man_before_the_line": (AR + " Bvlgari Man in Black", "Bvlgari", "In Black", "In Black", "In Black for Men"),
    "all_arabic_for_men": (
        AR_DOLCE_LIGHT_BLUE + " " + AR_FOR_MEN,
        "Dolce & Gabbana",
        "Light Blue",
        "Light Blue",
        "Light Blue for Men",
    ),
    "ar_le_male_other_line": (
        AR + " Jean Paul Gaultier Le Male",
        "Jean Paul Gaultier",
        "Le Beau",
        "Le Beau",
        "Le Beau for Men",
    ),
    "ar_for_him_flanker_line": (
        AR + " Rasasi Hawas for Him",
        "Rasasi",
        "Hawas Ice",
        "Hawas Ice",
        "Hawas Ice for Men",
    ),
}
# mixed-script rows the build leaves alone (x4_04 / r05 (c)): (typed, brand, line = main's = kept).
# ar_unisex_arabic: r05's v2 simulation lacked the unisex rule of the final spec; the kept line is
# main's measured one.
D_PIN = {
    "ar_both_sides": (AR + " Calvin Klein Eternity for men and women", "Calvin Klein", "Eternity"),
    "ar_unisex_arabic": (AR + " Calvin Klein Eternity for men " + AR_FOR_BOTH, "Calvin Klein", "Eternity"),
    "ar_unisex_latin_constructed": (AR + " Calvin Klein Eternity unisex for men", "Calvin Klein", "Eternity"),
    "ar_twilly": (AR + " Hermes Twilly", "Hermes", "Twilly"),
    "ar_good_girl_gone_bad": (AR + " Kilian Good Girl Gone Bad", "Kilian", "Good Girl Gone Bad"),
    "ar_good_girl": (AR + " Carolina Herrera Good Girl", "Carolina Herrera", "Good Girl"),
    "ar_jazz_club": (AR + " Maison Margiela Replica Jazz Club", "Maison Margiela", "Jazz Club"),
    "ar_eros_pour_femme": (AR + " Versace Eros Pour Femme", "Versace", "Eros Pour Femme"),
}
D_NOT_ACCEPTED = {
    "ar_lady_gaga": (AR + " Lady Gaga Fame", "Lady Gaga", "Fame"),
    "ar_cloud_his": (AR + " Ariana Grande Cloud his", "Ariana Grande", "Cloud"),
}

# E, the pins of the spec's section 5
# the lexicon rows (R11b of tests/test_inc_r1_resolver.py, x4_01): (typed, context, the side)
E_LEXICON = {
    "sauvage_for_men": ("Dior Sauvage for men", False, ("Dior", "Sauvage", "EDT", None)),
    "bleu_pour_homme": ("Bleu de Chanel pour homme", False, ("Chanel", "Bleu de Chanel", "EDT", None)),
    "sauvage_tester": ("Dior Sauvage EDP 100ml tester", False, ("Dior", "Sauvage", "EDP", 100)),
    "aventus_original": ("Creed Aventus original", False, ("Creed", "Aventus", "EDP", None)),
    "aventus_for_him_genuine_new": ("Creed Aventus for him genuine new", False, ("Creed", "Aventus", "EDP", None)),
    "eros_for_men": ("Versace Eros for Men", True, ("Versace", "Eros", "EDT", None)),
}
# a line holding a side word, or nothing outside it, is left alone (x4_02, x4_04, r05 (c))
E_LEFT_ALONE = {
    "a_men": ("Mugler A Men", "Mugler", "A*Men"),
    "l_homme": ("Prada L Homme", "Prada", "L'Homme"),
    "for_him": ("Narciso Rodriguez for him", "Narciso Rodriguez", "For Him"),
    "for_him_bleu_noir": ("Narciso Rodriguez for him Bleu Noir", "Narciso Rodriguez", "For Him Bleu Noir"),
    "le_male": ("Jean Paul Gaultier Le Male", "Jean Paul Gaultier", "Le Male"),
    "le_male_for_men": ("Jean Paul Gaultier Le Male for men", "Jean Paul Gaultier", "Le Male"),
    "dior_homme_for_men": ("Dior Homme for men", "Dior", "Homme"),
    "homme_intense": ("Dior Homme Intense", "Dior", "Homme Intense"),
    "dior_homme_sport": ("Dior Homme Sport", "Dior", "Dior Homme Sport"),
    "man_in_black": ("Bvlgari Man in Black", "Bvlgari", "Man in Black"),
    "man_in_black_for_men": ("Bvlgari Man in Black for men", "Bvlgari", "Man In Black"),
    "man_wood_essence": ("Bvlgari Man Wood Essence", "Bvlgari", "Man Wood Essence"),
    "uomo_for_men": ("Valentino Uomo for men", "Valentino", "Uomo"),
    "gentleman": ("Givenchy Gentleman", "Givenchy", "Gentleman"),
    "eternity_for_men": ("Calvin Klein Eternity for Men", "Calvin Klein", "Eternity for Men"),
    "mancera": ("Mancera Cedrat Boise", "Mancera", "Cedrat Boise"),
    "mancera_ar": (AR + " Mancera Roses Vanille", "Mancera", "Roses Vanille"),
    "tester_new": ("Tom Ford Ombre Leather tester new", "Tom Ford", "Ombre Leather"),
}
# not accepted, as on main (x4_02, x4_04, r02 / r05 (c)): (typed, brand, line)
E_NOT_ACCEPTED = {
    "womens_word": ("Calvin Klein Eternity for women", "Calvin Klein", "Eternity"),
    "womens_word_eros": ("Versace Eros for women", "Versace", "Eros"),
    "mens_apostrophe": ("Calvin Klein Eternity Men's", "Calvin Klein", "Eternity"),
    "both_for_men_and_women": ("Paco Rabanne 1 Million for men and women", "Paco Rabanne", "1 Million"),
    "both_his_and_hers": ("Paco Rabanne 1 Million his and hers", "Paco Rabanne", "1 Million"),
    "both_men_femme": ("Calvin Klein Eternity for men femme", "Calvin Klein", "Eternity"),
    "unisex": ("Calvin Klein CK One unisex", "Calvin Klein", "CK One"),
    "unisex_for_men": ("Calvin Klein Eternity unisex for men", "Calvin Klein", "Eternity"),
    "gents": ("Calvin Klein Eternity gents", "Calvin Klein", "Eternity"),
    "other_side_pour_femme": ("Gucci Guilty pour homme", "Gucci", "Guilty Pour Femme"),
    "other_side_for_women": ("Calvin Klein Eternity for men", "Calvin Klein", "Eternity for Women"),
    "other_side_her": ("Calvin Klein Eternity for men", "Calvin Klein", "Eternity Her"),
    "the_scent": ("Hugo Boss The Scent for him", "Hugo Boss", "The Scent"),
    "le_parfum": ("Jean Paul Gaultier Le Male Le Parfum", "Jean Paul Gaultier", "Le Parfum"),
    "born_in_roma": ("Valentino Uomo Born in Roma", "Valentino", "Born in Roma"),
    "allure_sport": ("Chanel Allure Homme Sport", "Chanel", "Allure Sport"),
}
# constructed: a 56-character model line, so the kept line passes the 60-character cut of the log
LONG_LINE = "Eternity Summer Night Blue Wood Moss Rain Stone Sky Dawn"

# G, the flag mixes of the spec's section 5: id -> (ENABLE_ names to set or remove, PRODUCT_RESOLVER_ASK)
G_MIXES = {
    "prod": ({}, "1"),
    "ask_off": ({}, "0"),
    "exact_gate_off": ({"ENABLE_EXACT_PRICE_GATE": "false"}, "1"),
    "listing_guard_off": ({"ENABLE_LISTING_MATCH_GUARD": None}, "1"),
    "plain_lines_on": ({"ENABLE_LISTING_MATCH_PLAIN_LINES": "true"}, "1"),
    "twin_guards_on": ({"ENABLE_MATCH_TWIN_GUARDS": "true"}, "1"),
    "price_not_lost_on": ({"ENABLE_PRICE_NOT_LOST": "true"}, "1"),
    "match_fold_on": ({"ENABLE_MATCH_FOLD": "true"}, "1"),
    "image_words_on": ({GUARD: "true", WORDS: "true"}, "1"),
}

# H, the limits of the spec's section 7 that stay as they are (x4_04, r05 (c)): (typed, brand, line)
H_PINNED = {
    "fuzzy_window_chrome": ("Azzaro Chrome man", "Azzaro", "Chrome Max"),
    "fuzzy_window_paris": ("Yves Saint Laurent Man Paris", "Yves Saint Laurent", "Mon Paris"),
    "arabic_flanker_loss": (AR + " Dior Sauvage Elixir", "Dior", "Sauvage"),
    "arabic_word_beyond_the_forms": (AR + " Dior Sauvage " + AR_YOUTHFUL, "Dior", "Sauvage"),
    "other_side_line_kept_women": (AR + " Calvin Klein Eternity for Men", "Calvin Klein", "Eternity for Women"),
    "other_side_line_kept_homme": (AR + " Versace Eros for her", "Versace", "Eros Pour Homme"),
}

# I, the fix round FIX1 after the adversary review of the build (its probes p2, p3b, p4 and p6 measured
# main and the build 8b376192; FIX1's probe measured the typed text with the resolver off at e4911052)
SHY, ZWJ, ZWNJ = chr(0xAD), chr(0x200D), chr(0x200C)  # soft hyphen, zero-width joiner and non-joiner
# FIX1b: a zero-width space, a left-to-right mark and an Arabic letter mark (format characters)
ZWSP, LRM, ALM = chr(0x200B), chr(0x200E), chr(0x061C)
# a women's word split by a format character, a hyphen or a space (x08 to x12) and "hers" (U4), the
# model's line "Eros" under Versace: the build gave "Eros for Men" (x08 to x12) and "Eros" (hers),
# main "Eros"; kept: "Eros for Women"
I_WOMEN_SPLIT = {
    "soft_hyphen": AR + " Versace Eros for wo" + SHY + "men",
    "zero_width_joiner": AR + " Versace Eros for wo" + ZWJ + "men",
    "zero_width_non_joiner": AR + " Versace Eros for wo" + ZWNJ + "men",
    "hyphen": AR + " Versace Eros for wo-men",
    "space": AR + " Versace Eros for wo men",
    "hers": AR + " Versace Eros for hers",
    # FIX1's mutant sweep: a format character inside "female" (e4911052 read "male" alone, the men's
    # side) or in the middle of "women" (e4911052: no side); the "wo" rejoin alone covers x08 to x10
    "soft_hyphen_inside_female": AR + " Versace Eros fe" + SHY + "male",
    "zero_width_joiner_inside_women": AR + " Versace Eros for wom" + ZWJ + "en",
    # FIX1b (the delta review's finding 4 and its row r14; d1 r01, r02, r14, r15: main "Eros", the build
    # "Eros for Men", FIX1 "Eros for Women"): "wo" before "man" or "mens", a zero-width space in "women"
    "space_man": AR + " Versace Eros wo man",
    "space_mens": AR + " Versace Eros wo mens",
    "zero_width_space": AR + " Versace Eros for wo" + ZWSP + "men",
    "hyphen_man": AR + " Versace Eros wo-man",
}
# both sides in "his and hers", a model line holding unisex (x01, x02, l01, x18): the build added
# " for Men", main kept the line: (typed, brand, line = main's = kept)
I_LEFT_ALONE = {
    "his_and_hers": (AR + " Paco Rabanne 1 Million his and hers", "Paco Rabanne", "1 Million"),
    "his_amp_hers": (AR + " Paco Rabanne 1 Million His & Hers", "Paco Rabanne", "1 Million"),
    "line_ck_one_unisex": ("Calvin Klein CK One Unisex for men", "Calvin Klein", "CK One Unisex"),
    "line_eternity_unisex": (AR + " Calvin Klein Eternity for men", "Calvin Klein", "Eternity Unisex"),
}
# the women's half kept (p3b): (typed, brand, line, the kept line, the text the matcher reads with it,
# a stored title of the 17 Nov export that states no side)
I_WOMEN_VERDICT_ROWS = {
    "libre": (
        AR + " Yves Saint Laurent Libre for women",
        "Yves Saint Laurent",
        "Libre",
        "Libre for Women",
        "Yves Saint Laurent Libre for Women EDP",
        "LIBRE EDP 90ML",
    ),
    "bright_crystal": (
        AR + " Versace Bright Crystal for women",
        "Versace",
        "Bright Crystal",
        "Bright Crystal for Women",
        "Versace Bright Crystal for Women",
        "BRIGHT CRYSTAL",
    ),
}
# that title's (selection, display), MEASURED in both verdict mixes on the kept text (p3b, the build) and
# on the typed text with the resolver off (FIX1's probe): refused at selection, still shown. Main's text
# with the resolver on accepted it: (True, True).
I_SIDE_LESS_VERDICT = (False, True)
# the rows of the review's uncaught mutants U1 to U7 (p6's demos on the build): (typed, brand, line, the
# answer's own concentration, its candidates, the kept line)
I_U2_CAND = {"brand": "Calvin Klein", "line": "Eternity Aqua", "concentration": None}
I_MUTANT_RED = {  # main kept the bare line
    "u1_answer_with_a_concentration": (SEAM_TYPED, "Calvin Klein", "Eternity", "EDT", (), "Eternity for Men"),
    "u2_answer_with_candidates": (SEAM_TYPED, "Calvin Klein", "Eternity", None, (I_U2_CAND,), "Eternity for Men"),
    "u5_pour_femme": (AR + " Gucci Guilty pour femme", "Gucci", "Guilty", None, (), "Guilty for Women"),
    "u6_female": (AR + " Versace Eros female", "Versace", "Eros", None, (), "Eros for Women"),
}
I_MUTANT_PIN = {  # main and the build agree
    "u3_arabic_womens_word_in_the_line": (
        AR + " Versace Eros for men",
        "Versace",
        "Eros " + AR_FOR_WOMEN,
        None,
        (),
        "Eros " + AR_FOR_WOMEN,
    ),
    "u7_blank_line": (AR + " Calvin Klein Eternity for Men", "Calvin Klein", "   ", None, (), "   "),
}
# p4: a line that is not a string (a hand-made answer; _parse_side always gives a string), and the
# faults of the matcher's two sets
I_NOT_A_STRING = {"int": 123, "bytes": b"Eternity", "list": ["Eternity"]}
I_SET_FAULTS = ("men_set_missing", "women_set_a_tuple")

# FIX1b, the fix round after the delta review of FIX1 (its probes d1, d8 and d9 measured main, the build
# and FIX1). A split "female" (d8 f01 to f04): main kept the bare line, the build and FIX1 read "male"
# alone, the men's side; kept: the women's side. (typed, brand, line, the kept line)
I_FEMALE_SPLIT = {
    "hyphen": (AR + " Versace Eros fe-male", "Versace", "Eros", "Eros for Women"),
    "space": (AR + " Versace Eros fe male", "Versace", "Eros", "Eros for Women"),
    "underscore": (AR + " Versace Eros for fe_male", "Versace", "Eros", "Eros for Women"),
    "hyphen_capitals": (
        AR + " Calvin Klein Eternity Fe-Male",
        "Calvin Klein",
        "Eternity",
        "Eternity for Women",
    ),
}
# constructed: the tokens _side_core gives ("males" and "females" are no side words, so only the tokens
# show that half of the join; FIX1 gave "fe" and the tail apart)
I_SIDE_CORE_TOKENS = {
    "hyphen_male": ("fe-male", ["female"]),
    "space_males": ("fe males", ["females"]),
    "underscore_males": ("fe_males", ["females"]),
}
# a format character used as a space between two words (d1 d01, d06, d07, d10): main and the build kept
# the bare line; FIX1 removed it, glued the two words, lost "women" or unisex and added " for Men".
# Kept: the line as main kept it. (typed, brand, line)
I_GLUED_WORDS = {
    "zero_width_space_before_women": (
        AR + " Versace Eros for men and" + ZWSP + "women",
        "Versace",
        "Eros",
    ),
    "left_to_right_mark_before_women": (
        AR + " Calvin Klein Eternity for men and" + LRM + "women",
        "Calvin Klein",
        "Eternity",
    ),
    "zero_width_space_after_unisex": (
        AR + " Calvin Klein Eternity unisex" + ZWSP + "for men",
        "Calvin Klein",
        "Eternity",
    ),
    "arabic_letter_mark_after_arabic_unisex": (
        AR + " Calvin Klein Eternity " + AR_FOR_BOTH + ALM + "for men",
        "Calvin Klein",
        "Eternity",
    ),
}
# "Male Female" states both sides (x47): main, the build and FIX1 kept the line; so does FIX1b
I_MALE_FEMALE = (AR + " Calvin Klein Eternity Male Female", "Calvin Klein", "Eternity")

RESOLVE_INFO_RE = re.compile(
    r"^\[RESOLVE\] a=(\w+)/(\w+) b=(\w+)/(\w+) outcome=(\w+) ms=\d+ cached=([01]) "
    r"brand_a=(.*?) line_a=(.*?) brand_b=(.*?) line_b=(.*)$"
)


# ---------------------------------------------------------------- fixture and helpers


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    for name in list(os.environ):
        if (
            (name.startswith("ENABLE_") and name not in KEEP)
            or name.startswith("ANTHROPIC_")
            or name.startswith("PRODUCT_RESOLVER_")
        ):
            monkeypatch.delenv(name, raising=False)
    for name in tuple(r1s.CLEAR) + ("WARMER_CONTEXT", "PRICE_CACHE_BUST"):
        monkeypatch.delenv(name, raising=False)
    r1s.ANTH.__init__()
    del r1s.OAI_CALLS[:]
    r1s.CONSENT["value"] = None
    scs._DEBUG_STAGE_TIMINGS = None
    monkeypatch.setitem(sys.modules, "anthropic", r1s._fake_anthropic_module())
    monkeypatch.setattr(lr, "_anthropic_client_factory", lambda **kw: r1s._FakeAnthropicClient(**kw))
    monkeypatch.setattr(osvc, "get_client", lambda: r1s._OaiClient())
    monkeypatch.setattr(rc, "consent_version", lambda: r1s.CONSENT["value"], raising=False)
    monkeypatch.setattr(
        rc,
        "header_state",
        lambda name: "ok" if isinstance(r1s.CONSENT["value"], int) else "absent",
        raising=False,
    )
    for name in ("_redis_get", "_redis_set", "_redis_incr", "_redis_expire"):
        monkeypatch.setattr(abs_, name, lambda *a, **k: None, raising=False)
    monkeypatch.setattr(abs_, "is_circuit_closed", lambda *a, **k: True, raising=False)
    lr._reset_router_state()
    pr._reset_resolver_state()
    cg._reset_lexicon_cache()
    ps._extract_variant_descriptor_cached.cache_clear()
    try:
        yield
    finally:
        scs._DEBUG_STAGE_TIMINGS = None
        lr._reset_router_state()
        pr._reset_resolver_state()
        cg._reset_lexicon_cache()
        ps._extract_variant_descriptor_cached.cache_clear()


def _mix(monkeypatch, extra=None):
    """The probes' environment: no ENABLE_ name but the measured mix (and `extra`; None removes)."""
    for name in list(os.environ):
        if name.startswith("ENABLE_") and name not in KEEP:
            monkeypatch.delenv(name, raising=False)
    for name, value in dict(PROD_MIX, **(extra or {})).items():
        if value is None:
            monkeypatch.delenv(name, raising=False)
        else:
            monkeypatch.setenv(name, value)
    ps._extract_variant_descriptor_cached.cache_clear()


def _model_on(monkeypatch, *, ask="1", text=True, consent=3):
    """The model arm reachable (the INC-R1 seam): TEXT on, consent 3, the synthetic key."""
    monkeypatch.setenv(r1s.TIMEOUT, "5.0")
    monkeypatch.setenv(r1s.ASK, ask)
    if text:
        monkeypatch.setenv(r1s.TEXT, "true")
    else:
        monkeypatch.delenv(r1s.TEXT, raising=False)
    monkeypatch.setenv(r1s.PRE, "true")
    monkeypatch.setenv("ANTHROPIC_API_KEY", r1s.SYN_KEY)
    monkeypatch.setenv("ENABLE_REQUEST_CONTEXT_HEADERS", "true")
    r1s.CONSENT["value"] = consent


def _ans(brand, line, conf="high", cands=()):
    """A model side in the shape _parse_side returns (the probes' hand-made answer)."""
    return {
        "is_fragrance": True,
        "brand": brand,
        "line": line,
        "concentration": None,
        "confidence": conf,
        "candidates": [dict(c) for c in cands],
    }


def _accepted(typed, brand, line, cands=()):
    det = pr.resolve_lexicon(typed, context=True)
    return pr.accept_model_side(typed, _ans(brand, line, cands=cands), det)


def _rewrite(typed, side):
    """apply_resolution over the probes' Step-1 dict: (the dict, the text the matcher reads)."""
    products = [{"brand": "", "name": typed, "variant": None, "category": CAT, "search_query": typed}]
    pr.apply_resolution(products, types.SimpleNamespace(sides=(side,)))
    p = products[0]
    return p, scs._shopping_cache_key(p["brand"] or "", p["name"], p["variant"])


def _verdicts(text, brand, title):
    """(selection, display) of the real matcher for one stored title (the probes' reading)."""
    sel = bool(ps._selection_match(text, title, CAT, candidate_brand=brand or ""))
    shown, _reason = ps.backstop_identity_verdict(text, title, CAT)
    return sel, bool(shown)


def _step1(name):
    return {"brand": "", "name": name, "variant": None, "category": CAT, "search_query": name}


def _model_pair(typed, brand, line, *, conf="high", cands=(), reset=True):
    """resolve_pair([typed, PARTNER]) with the fake SDK answering side a (the model call stubbed)."""
    if reset:
        pr._reset_resolver_state()
    r1s.ANTH.default = r1s.c_msg(r1s._answer(r1s._side("true", brand, line, "none", conf, cands), JUNK_B))
    return asyncio.run(pr.resolve_pair([typed, PARTNER], selected_category=None))


def _hook(products):
    """The explicit-pair hook's body (the two hooks read ENABLE_PRODUCT_RESOLVER before it)."""
    svc = scs.StructuredComparisonService()
    return asyncio.run(svc._resolve_explicit_pair(products, None, datetime.now()))


def _resolve_infos(caplog):
    out = []
    for record in caplog.records:
        msg = record.getMessage()
        if record.levelno == logging.INFO and msg.startswith("[RESOLVE] a="):
            match = RESOLVE_INFO_RE.match(msg)
            assert match, msg
            out.append(match)
    return out


def _words(text):
    return re.findall(r"[a-z0-9]+", str(text).lower())


# ======================================================================= A the spec's section 2


@pytest.mark.parametrize("row", sorted(A_ROWS))
def test_red_a_the_line_the_name_and_the_search_text_carry_the_side(monkeypatch, row):
    """A (x4_02, x4_04): the accepted side's line, the rewritten name and the search text carry the
    typed side in the fixed words."""
    _mix(monkeypatch)
    typed, brand, line, main_line, kept, text_kept, search_kept = A_ROWS[row]
    side = _accepted(typed, brand, line)
    assert side.resolved is True and side.source == "llm", side
    assert side.line == kept, (side.line, main_line)
    p, text = _rewrite(typed, side)
    assert p["name"] == kept, p
    if search_kept is None:
        assert kept in p["search_query"], p
    else:
        assert p["search_query"] == search_kept, p
        assert text == text_kept, text


@pytest.mark.parametrize("mix", sorted(VERDICT_MIXES))
@pytest.mark.parametrize("row", A_WOMEN_RED)
def test_red_a_the_matcher_refuses_the_womens_title(monkeypatch, row, mix):
    """A (x4_02 fix, r04): with the kept text the women's stored title is refused at selection and
    at the display check (main accepted or showed it)."""
    _mix(monkeypatch, VERDICT_MIXES[mix])
    typed, brand, line = A_ROWS[row][:3]
    p, text = _rewrite(typed, _accepted(typed, brand, line))
    assert text == A_ROWS[row][5], text
    assert _verdicts(text, p["brand"], A_TITLES[row][1]) == KEPT_WOMEN, (text, A_TITLES[row][1])


@pytest.mark.parametrize("mix", sorted(VERDICT_MIXES))
@pytest.mark.parametrize("row", A_MEN_PIN)
def test_pin_a_the_matcher_accepts_the_mens_title(monkeypatch, row, mix):
    """A (x4_02 main and fix, r04): the men's stored title is accepted and shown, as on main."""
    _mix(monkeypatch, VERDICT_MIXES[mix])
    typed, brand, line = A_ROWS[row][:3]
    p, text = _rewrite(typed, _accepted(typed, brand, line))
    assert _verdicts(text, p["brand"], A_TITLES[row][0]) == KEPT_MEN, (text, A_TITLES[row][0])


@pytest.mark.parametrize("mix", sorted(VERDICT_MIXES))
def test_red_a_light_blues_mens_listing_is_accepted(monkeypatch, mix):
    """A (x4_02, the INC-X10 row): main refuses Light Blue's men's title at selection and display;
    with the kept text it is accepted and shown."""
    _mix(monkeypatch, VERDICT_MIXES[mix])
    typed, brand, line = A_ROWS["light_blue"][:3]
    p, text = _rewrite(typed, _accepted(typed, brand, line))
    assert _verdicts(text, p["brand"], A_TITLES["light_blue"][0]) == KEPT_MEN, text


@pytest.mark.parametrize("mix", sorted(VERDICT_MIXES))
@pytest.mark.parametrize("row", A_NO_SIDE_PIN)
def test_pin_a_a_title_stating_no_side_is_still_accepted(monkeypatch, row, mix):
    """A (x4_02, r04): a stored title that states no side is accepted and shown, as on main."""
    _mix(monkeypatch, VERDICT_MIXES[mix])
    typed, brand, line = A_ROWS[row][:3]
    p, text = _rewrite(typed, _accepted(typed, brand, line))
    assert _verdicts(text, p["brand"], A_TITLES[row][2]) == KEPT_NO_SIDE, (text, A_TITLES[row][2])


# ======================================================================= B through resolve_pair


@pytest.mark.parametrize("row", sorted(A_ROWS))
def test_red_b_resolve_pair_keeps_the_side(monkeypatch, caplog, row):
    """B: resolve_pair with the model call stubbed: the side, the rewrite and the [RESOLVE] line
    carry the kept line; one call; the partner is the lexicon's; the outcome is resolved."""
    _mix(monkeypatch)
    _model_on(monkeypatch)
    typed, brand, line, _main, kept, _text, search_kept = A_ROWS[row]
    with caplog.at_level(logging.INFO):
        r = _model_pair(typed, brand, line)
    assert len(r1s.ANTH.calls) == 1 and r1s.OAI_CALLS == [], r1s.ANTH.calls
    assert r.outcome == "resolved" and r.cached is False, r
    a, b = r.sides
    assert (b.brand, b.line, b.concentration, b.source) == ("Dior", "Sauvage", "EDP", "lexicon"), b
    assert a.resolved is True and a.source == "llm", a
    assert a.line == kept, a
    products = [_step1(typed), _step1(PARTNER)]
    assert pr.apply_resolution(products, r) is True
    assert products[0]["name"] == kept, products[0]
    if search_kept is None:
        assert kept in products[0]["search_query"], products[0]
    else:
        assert products[0]["search_query"] == search_kept, products[0]
    assert products[1] == PARTNER_DICT, products[1]
    infos = _resolve_infos(caplog)
    assert len(infos) == 1, [m.group(0) for m in infos]
    assert infos[0].group(8) == kept, infos[0].group(0)


@pytest.mark.parametrize("row", sorted(A_ROWS))
def test_red_b_a_cached_answer_keeps_the_side(monkeypatch, caplog, row):
    """B: the second resolve_pair is served from the answer cache (no second call, cached=1) and
    its side and [RESOLVE] line carry the kept line too."""
    _mix(monkeypatch)
    _model_on(monkeypatch)
    typed, brand, line, _main, kept = A_ROWS[row][:5]
    with caplog.at_level(logging.INFO):
        first = _model_pair(typed, brand, line)
        second = _model_pair(typed, brand, line, reset=False)
    assert len(r1s.ANTH.calls) == 1, r1s.ANTH.calls
    assert first.cached is False and second.cached is True, (first, second)
    assert second.outcome == "resolved", second
    assert second.sides[0].line == kept, second.sides[0]
    infos = _resolve_infos(caplog)
    assert [m.group(6) for m in infos] == ["0", "1"], [m.group(0) for m in infos]
    assert infos[1].group(8) == kept, infos[1].group(0)


# ======================================================================= C the typed forms


@pytest.mark.parametrize("row", sorted(C_RED))
def test_red_c_the_typed_form_keeps_the_side(monkeypatch, row):
    """C (r05 (c), x4_02, x4_04): him, his, male, mens, man, capitals, a hyphen, a size or a
    concentration around the word, the brand inside the model's line, a line that carries a
    concentration, a misspelt line, pour homme, the word before the line."""
    _mix(monkeypatch)
    typed, brand, line, main_line, kept = C_RED[row]
    side = _accepted(typed, brand, line)
    assert side.resolved is True and side.source == "llm", side
    assert side.line == kept, (side.line, main_line)


@pytest.mark.parametrize("row", sorted(C_REWRITE))
def test_red_c_the_rewrite_carries_the_side(monkeypatch, row):
    """C (x4_02): the text and the search text built with the kept line (a size and a typed
    concentration stay in the variant)."""
    _mix(monkeypatch)
    typed, brand, line, text_kept, search_kept, _titles = C_REWRITE[row]
    p, text = _rewrite(typed, _accepted(typed, brand, line))
    assert (text, p["search_query"]) == (text_kept, search_kept), p


@pytest.mark.parametrize("row", sorted(C_REWRITE))
def test_pin_c_the_verdicts_stay_as_on_main(monkeypatch, row):
    """C (x4_02): these rows' verdicts are equal with main's text and with the kept text."""
    _mix(monkeypatch)
    typed, brand, line, _text, _search, titles = C_REWRITE[row]
    p, text = _rewrite(typed, _accepted(typed, brand, line))
    got = [(title, _verdicts(text, p["brand"], title)) for title, _want in titles]
    assert got == [(title, want) for title, want in titles], (text, got)


# ======================================================================= D mixed script and Arabic


@pytest.mark.parametrize("row", sorted(D_RED))
def test_red_d_a_mixed_script_name_keeps_the_side(monkeypatch, row):
    """D (x4_03, x4_04, r05 (c)): under the waiver of guard (d) a typed men's or women's word in
    either script is kept outside the accepted line."""
    _mix(monkeypatch)
    typed, brand, line, main_line, kept = D_RED[row]
    side = _accepted(typed, brand, line)
    assert side.resolved is True and side.source == "llm", side
    assert side.line == kept, (ascii(side.line), main_line)


@pytest.mark.parametrize("form", AR_MEN_FORMS)
def test_red_d_each_arabic_mens_form_keeps_the_side(monkeypatch, form):
    """D (constructed; the tokens are r05 (a)'s): each Arabic men's form after the line."""
    _mix(monkeypatch)
    typed = "Calvin Klein Eternity " + _cp(*NORM_FORMS[form][0])
    side = _accepted(typed, "Calvin Klein", "Eternity")
    assert side.resolved is True and side.source == "llm", side
    assert side.line == "Eternity for Men", ascii(side.line)


@pytest.mark.parametrize("form", AR_WOMEN_FORMS)
def test_red_d_each_arabic_womens_form_keeps_the_side(monkeypatch, form):
    """D (constructed; the tokens are r05 (a)'s): each Arabic women's form after the line."""
    _mix(monkeypatch)
    typed = "Versace Eros " + _cp(*NORM_FORMS[form][0])
    side = _accepted(typed, "Versace", "Eros")
    assert side.resolved is True and side.source == "llm", side
    assert side.line == "Eros for Women", ascii(side.line)


@pytest.mark.parametrize("form", sorted(NORM_FORMS))
def test_pin_d_the_normaliser_yields_the_measured_token(form):
    """D (r05 (a)): the normaliser's one token for each typed Arabic spelling."""
    typed, token = NORM_FORMS[form]
    assert list(cg.normalize(_cp(*typed))) == [_cp(*token)], ascii(list(cg.normalize(_cp(*typed))))


@pytest.mark.parametrize("row", sorted(D_PIN))
def test_pin_d_a_mixed_script_name_left_alone(monkeypatch, row):
    """D (x4_04, r05 (c); one constructed): both sides, unisex in Arabic or in Latin, no side word,
    or a line that holds a side word: the line stays the model's."""
    _mix(monkeypatch)
    typed, brand, line = D_PIN[row]
    side = _accepted(typed, brand, line)
    assert side.resolved is True and side.source == "llm", side
    assert side.line == line, ascii(side.line)


@pytest.mark.parametrize("row", sorted(D_NOT_ACCEPTED))
def test_pin_d_a_mixed_script_name_not_accepted(monkeypatch, row):
    """D (r05 (c)): an answer main does not accept stays unaccepted."""
    _mix(monkeypatch)
    typed, brand, line = D_NOT_ACCEPTED[row]
    side = _accepted(typed, brand, line)
    assert (side.resolved, side.source, side.line) == (False, "none", None), side


# ======================================================================= E the pins of section 5


@pytest.mark.parametrize("row", sorted(E_LEXICON))
def test_pin_e_the_lexicon_rows_keep_their_lines(monkeypatch, row):
    """E (R11b, x4_01): the lexicon arm keeps dropping the qualifiers of a seeded line; the model
    arm never touches a lexicon-resolved side."""
    _mix(monkeypatch)
    typed, context, (brand, line, conc, size) = E_LEXICON[row]
    side = pr.resolve_lexicon(typed, context=context)
    assert (side.resolved, side.source, side.confidence) == (True, "lexicon", "high"), side
    assert (side.brand, side.line, side.concentration, side.size_ml) == (brand, line, conc, size), side
    assert pr.accept_model_side(typed, _ans(brand, line), side) is side


def test_pin_e_the_lexicon_rewrite_of_eros_for_men(monkeypatch):
    """E (x4_01): the lexicon side of "Versace Eros for Men" rewrites to Eros, EDT."""
    _mix(monkeypatch)
    p, text = _rewrite("Versace Eros for Men", pr.resolve_lexicon("Versace Eros for Men", context=True))
    assert (p["name"], p["variant"], p["search_query"], text) == (
        "Eros",
        "EDT",
        "Versace Eros EDT",
        "Versace Eros EDT",
    ), p


def test_pin_e_a_lexicon_pair_makes_no_model_call(monkeypatch):
    """E: with the model arm reachable a lexicon-resolved pair makes no call and keeps the
    lexicon's line (x4_01)."""
    _mix(monkeypatch)
    _model_on(monkeypatch)
    r = _model_pair("Versace Eros for Men", "Versace", "Eros")
    assert r1s.ANTH.calls == [], r1s.ANTH.calls
    assert r.outcome == "resolved", r
    a = r.sides[0]
    assert (a.source, a.brand, a.line, a.concentration) == ("lexicon", "Versace", "Eros", "EDT"), a


@pytest.mark.parametrize("row", sorted(E_LEFT_ALONE))
def test_pin_e_a_line_left_alone(monkeypatch, row):
    """E (x4_02, x4_04, r05 (c)): a line holding a side word (A*Men, L'Homme, For Him, Le Male,
    Homme, Man in Black, Uomo), Gentleman, Mancera never read as man, tester new still dropped."""
    _mix(monkeypatch)
    typed, brand, line = E_LEFT_ALONE[row]
    side = _accepted(typed, brand, line)
    assert side.resolved is True and side.source == "llm", side
    assert side.line == line, ascii(side.line)


def test_pin_e_tester_new_rewrites_as_on_main(monkeypatch):
    """E (x4_02): "tester new" is dropped; the text and the search text are main's."""
    _mix(monkeypatch)
    typed, brand, line = E_LEFT_ALONE["tester_new"]
    p, text = _rewrite(typed, _accepted(typed, brand, line))
    assert (text, p["search_query"]) == ("Tom Ford Ombre Leather", "Tom Ford Ombre Leather"), p
    assert _verdicts(text, p["brand"], "Tom Ford Ombre Leather EDP 100ml") == (True, True)


@pytest.mark.parametrize("row", sorted(E_NOT_ACCEPTED))
def test_pin_e_not_accepted_as_on_main(monkeypatch, row):
    """E (x4_02, x4_04, r02 / r05 (c)): a Latin typed women's word, Men's, both sides, unisex, a
    side word that is no qualifier, or a line outside the typed text: not accepted, as on main."""
    _mix(monkeypatch)
    typed, brand, line = E_NOT_ACCEPTED[row]
    side = _accepted(typed, brand, line)
    assert (side.resolved, side.source, side.line) == (False, "none", None), side


def test_pin_e_the_answered_brands_own_tokens_are_not_read(monkeypatch):
    """E (constructed; the re-read's fourth remark): "lady" is a women's word of the set but here
    a token of the answered brand, accepted through the typed-brand clause: the line stays."""
    _mix(monkeypatch)
    side = _accepted("Lady Gaga Fame", "Lady Gaga", "Fame")
    assert side.resolved is True and side.source == "llm", side
    assert side.line == "Fame", side


def test_pin_e_an_empty_model_line_stays_unresolved(monkeypatch):
    """E (constructed; asked for by the mutant that drops the empty-line guard): under the
    waiver of guard (d) an answer with an empty line builds a side that is not resolved, as on
    main; no side words are added to it (the build never changes whether an answer is accepted)."""
    _mix(monkeypatch)
    side = _accepted(AR + " Calvin Klein Eternity for Men", "Calvin Klein", "")
    assert (side.resolved, side.source, side.line) == (False, "llm", ""), side


@pytest.mark.parametrize(
    "typed",
    [AR + " Versace Eros for women", "Versace Eros " + AR_FOR_WOMEN],
    ids=["ar_before", "ar_after"],
)
def test_pin_e_the_named_seed_lines_base_concentration_is_kept(monkeypatch, typed):
    """E: the seed look-up reads the model's own line (Versace Eros, base EDT; x4_01): the side's
    concentration and the variant stay EDT."""
    _mix(monkeypatch)
    side = _accepted(typed, "Versace", "Eros")
    assert side.resolved is True and side.source == "llm", side
    assert side.concentration == "EDT", side
    p, _text = _rewrite(typed, side)
    assert p["variant"] == "EDT", p


def test_pin_e_the_asks_candidates_are_unchanged(monkeypatch):
    """E: an answer that is not accepted asks with the model's candidates as they are (no side
    words added to them)."""
    _mix(monkeypatch)
    _model_on(monkeypatch)
    cand = {"brand": "Calvin Klein", "line": "Eternity", "concentration": "edt"}
    r = _model_pair(SEAM_TYPED, "Calvin Klein", "Eternity", conf="low", cands=[cand])
    assert r.outcome == "ask", r
    a = r.sides[0]
    want = [{"brand": "Calvin Klein", "line": "Eternity", "concentration": "EDT"}]
    assert a.resolved is False and [dict(c) for c in a.candidates] == want, a
    body = pr.refusal_result(r, elapsed_seconds=0.0, total_cost=0.0, api_calls=1)
    assert body["candidates"][0] == want, body["candidates"]


def test_pin_e_an_accepted_sides_candidates_are_unchanged(monkeypatch):
    """E: the accepted side keeps the model's candidates as they are."""
    _mix(monkeypatch)
    cand = {"brand": "Calvin Klein", "line": "Eternity", "concentration": "EDT"}
    side = _accepted(SEAM_TYPED, "Calvin Klein", "Eternity", cands=[cand])
    assert side.resolved is True and side.source == "llm", side
    assert [dict(c) for c in side.candidates] == [cand], side.candidates


def test_pin_e_the_typed_name_key_is_unchanged(monkeypatch):
    """E: with the image guard's words switch on the rewritten dict carries the typed name under
    _typed_name, as on main."""
    _mix(monkeypatch, {GUARD: "true", WORDS: "true"})
    _model_on(monkeypatch)
    r1s.ANTH.default = r1s.c_msg(r1s._answer(r1s._side("true", "Calvin Klein", "Eternity"), JUNK_B))
    products = [_step1(SEAM_TYPED), _step1(PARTNER)]
    refusal, both = _hook(products)
    assert refusal is None and both is True, (refusal, both)
    assert [p.get("_typed_name") for p in products] == [SEAM_TYPED, PARTNER], products


@pytest.mark.parametrize("row", sorted(A_ROWS))
def test_red_e_the_resolve_line_holds_the_kept_line_in_the_fixed_words(monkeypatch, caplog, row):
    """E: the [RESOLVE] line names the kept line in the fixed words (never the typed spelling of the
    side); every kept line here is shorter than the 60-character cut. FIX1 (the adversary review): the
    pin also took main's line, so it could not fail with the helper skipped; it is a red row now."""
    _mix(monkeypatch)
    _model_on(monkeypatch)
    typed, brand, line, main_line, kept = A_ROWS[row][:5]
    assert len(kept) < 60 and kept != main_line, kept
    with caplog.at_level(logging.INFO):
        _model_pair(typed, brand, line)
    infos = _resolve_infos(caplog)
    assert len(infos) == 1, [m.group(0) for m in infos]
    assert infos[0].group(8) == kept, (infos[0].group(0), main_line)


def test_red_e_the_resolve_line_is_the_kept_line_cut_at_60(monkeypatch, caplog):
    """E (constructed): a 56-character model line: the kept line is "<line> for Men" (64 characters)
    and the logged line is its first 60 characters, "<line> for". FIX1 (the adversary review): the
    pin also took main's line, so it could not fail with the helper skipped; it is a red row now."""
    assert len(LONG_LINE) == 56
    _mix(monkeypatch)
    _model_on(monkeypatch)
    with caplog.at_level(logging.INFO):
        r = _model_pair("Calvin Klein " + LONG_LINE + " for men", "Calvin Klein", LONG_LINE)
    a = r.sides[0]
    assert a.resolved is True and a.source == "llm", a
    assert a.line == LONG_LINE + " for Men", a
    infos = _resolve_infos(caplog)
    assert len(infos) == 1, [m.group(0) for m in infos]
    logged = infos[0].group(8)
    assert logged == LONG_LINE + " for" and len(logged) == 60, logged


def _plain_womens_seeded_lines(items, table, men_words):
    """The flanker pin's check: (the seeded lines the matcher's plain-line table lists with the
    women's plain side, those of them that carry no men's flanker)."""
    listed, lacking = [], []
    for item in items:
        house = set(_words(" ".join([item["house"]] + list(item["house_aliases"]))))
        line = set(_words(item["line"]))
        for houses, words, plain in table:
            if plain == "women" and house & set(houses) and set(words) <= line:
                listed.append(item["line"])
                if not any(set(_words(f)) & men_words for f in item["flankers"]):
                    lacking.append(item["line"])
    return listed, lacking


def test_pin_e_a_seeded_line_listed_as_plain_womens_carries_a_mens_flanker():
    """E: every seeded line that the matcher's plain-line table lists with the women's plain side
    carries a men's flanker, so the lexicon arm's dropped men's word can never name the women's
    bottle. No seeded line is listed today, so on the data file the inner check cannot run; FIX1 (the
    adversary review) runs it on two constructed items the table lists (Calvin Klein Eternity): the
    one with a men's flanker passes, the one without is caught."""
    table = getattr(ps, "_GENDER_FLIP_PLAIN_LINES", None)
    assert table, "the matcher's plain-line table is missing"
    assert any(plain == "women" for _houses, _words_, plain in table), table
    men_words = set(ps._GENDER_LINE_MEN_WORDS) | {"male", "his"}
    data = json.loads(LINES_FILE.read_bytes().decode("ascii"))
    assert len(data["lines"]) == 14, len(data["lines"])
    listed, lacking = _plain_womens_seeded_lines(data["lines"], table, men_words)
    assert lacking == [], (listed, lacking)
    item = {"house": "Calvin Klein", "house_aliases": ["calvin klein", "ck"], "line": "Eternity"}
    with_flanker = dict(item, flankers=["Aqua", "for Men"])
    without = dict(item, flankers=["Aqua", "Summer"])
    assert _plain_womens_seeded_lines([with_flanker], table, men_words) == (["Eternity"], [])
    assert _plain_womens_seeded_lines([without], table, men_words) == (["Eternity"], ["Eternity"])


# ======================================================================= F the control row


@pytest.mark.parametrize("off", [None, "false"], ids=["unset", "false"])
@pytest.mark.parametrize("kind", ["rest", "stream"])
def test_pin_f_the_resolver_off_every_answer_call_and_line_as_on_main(monkeypatch, caplog, kind, off):
    """F (the ruling's control row): ENABLE_PRODUCT_RESOLVER off with the model arm configured:
    the typed Step-1 dicts reach the fetch, no call, no resolve site, no knob read, no lines-file
    open, no [RESOLVE] record (the INC-R1 P01 recorders)."""
    r1s._full(monkeypatch, off)
    r1s.ANTH.default = r1s.c_msg(r1s._answer(r1s._side("true", "Calvin Klein", "Eternity"), JUNK_B))
    rec = r1s.Recorders(monkeypatch)
    with caplog.at_level(logging.INFO):
        _payload, state, _svc = r1s._run(kind, (SEAM_TYPED, PARTNER), chip="fragrances")
    monkeypatch.setattr(os, "getenv", os.environ.get)
    assert state["fetch_products"] == [
        r1s._explicit(SEAM_TYPED, "fragrances"),
        r1s._explicit(PARTNER, "fragrances"),
    ], state["fetch_products"]
    assert [entry[1] for entry in state["resolve"]] == [False], state["resolve"]
    assert r1s.ANTH.calls == [] and r1s.OAI_CALLS == [], (r1s.ANTH.calls, r1s.OAI_CALLS)
    assert "resolve" not in rec.sites, rec.sites
    assert rec.knob_reads() == [] and rec.lines_opens() == [], (rec.knob_reads(), rec.lines_opens())
    assert [r for r in caplog.records if str(r.getMessage()).startswith("[RESOLVE]")] == []


@pytest.mark.parametrize("kind", ["rest", "stream"])
def test_red_f_the_resolver_on_the_seam_keeps_the_side(monkeypatch, kind):
    """F: the same pair with ENABLE_PRODUCT_RESOLVER on: one call, and the rewritten dict that
    reaches the fetch carries the kept line."""
    r1s._full(monkeypatch, "true")
    r1s.ANTH.default = r1s.c_msg(r1s._answer(r1s._side("true", "Calvin Klein", "Eternity"), JUNK_B))
    _payload, state, _svc = r1s._run(kind, (SEAM_TYPED, PARTNER), chip="fragrances")
    assert len(r1s.ANTH.calls) == 1, r1s.ANTH.calls
    got = [(p["brand"], p["name"], p["variant"], p["search_query"]) for p in state["fetch_products"]]
    assert got == [
        ("Calvin Klein", "Eternity for Men", None, "Calvin Klein Eternity for Men"),
        ("Dior", "Sauvage", "EDP", "Dior Sauvage EDP"),
    ], got


# ======================================================================= G the flag mixes


@pytest.mark.parametrize("mix", sorted(G_MIXES))
def test_red_g_every_mix_keeps_the_side(monkeypatch, mix):
    """G: PRODUCT_RESOLVER_ASK on and off, the exact gate off, the listing guard off, the plain
    lines, the twin guards, price-not-lost, the match fold and the image guard's words on: the
    resolver reads none of them; the outcome stays resolved and the side is kept."""
    flags, ask = G_MIXES[mix]
    _mix(monkeypatch, flags)
    _model_on(monkeypatch, ask=ask)
    r = _model_pair(SEAM_TYPED, "Calvin Klein", "Eternity")
    assert r.outcome == "resolved", r
    assert r.sides[0].line == "Eternity for Men", r.sides[0]
    products = [_step1(SEAM_TYPED), _step1(PARTNER)]
    assert pr.apply_resolution(products, r) is True
    assert (products[0]["name"], products[0]["search_query"]) == (
        "Eternity for Men",
        "Calvin Klein Eternity for Men",
    ), products[0]


@pytest.mark.parametrize("mix", sorted(G_MIXES))
def test_pin_g_no_outcome_moves_for_a_womens_word(monkeypatch, mix):
    """G (x4_02): the Latin women's row is not accepted in every mix; the outcome is ask, or
    partial with PRODUCT_RESOLVER_ASK off, as on main."""
    flags, ask = G_MIXES[mix]
    _mix(monkeypatch, flags)
    _model_on(monkeypatch, ask=ask)
    r = _model_pair("Calvin Klein Eternity for women", "Calvin Klein", "Eternity")
    assert r.sides[0].resolved is False and r.sides[0].source == "none", r.sides[0]
    assert r.outcome == ("partial" if ask == "0" else "ask"), r


@pytest.mark.parametrize(
    "text,consent", [(False, 3), (True, 2)], ids=["text_role_off", "consent_2"]
)
def test_pin_g_the_text_role_not_anthropic_makes_no_call(monkeypatch, text, consent):
    """G: the text role does not decide anthropic: no call, the side stays as typed, partial."""
    _mix(monkeypatch)
    _model_on(monkeypatch, text=text, consent=consent)
    r = _model_pair(SEAM_TYPED, "Calvin Klein", "Eternity")
    assert r1s.ANTH.calls == [] and r1s.OAI_CALLS == [], r1s.ANTH.calls
    assert r.sides[0].resolved is False and r.sides[0].source == "none", r.sides[0]
    assert r.outcome == "partial", r
    products = [_step1(SEAM_TYPED), _step1(PARTNER)]
    assert pr.apply_resolution(products, r) is False
    assert products[0] == _step1(SEAM_TYPED), products[0]


@pytest.mark.parametrize("gate", ["true", "false"], ids=["exact_gate_on", "exact_gate_off"])
def test_red_g_the_price_cache_slot_is_the_kept_sides(monkeypatch, gate):
    """G (the cache key's branch): with the exact gate on and off the price cache slot of the
    rewritten dict is the kept text's, not the plain line's (the key hashes the name)."""
    _mix(monkeypatch, {"ENABLE_EXACT_PRICE_GATE": gate})
    _model_on(monkeypatch)
    r = _model_pair(SEAM_TYPED, "Calvin Klein", "Eternity")
    products = [_step1(SEAM_TYPED), _step1(PARTNER)]
    pr.apply_resolution(products, r)
    p = products[0]
    slot = ps.build_size_aware_price_cache_key(
        p["brand"], p["name"], p["variant"], REGION, p["search_query"], category=CAT
    )
    kept = ps.build_size_aware_price_cache_key(
        "Calvin Klein", "Eternity for Men", None, REGION, "Calvin Klein Eternity for Men", category=CAT
    )
    plain = ps.build_size_aware_price_cache_key(
        "Calvin Klein", "Eternity", None, REGION, "Calvin Klein Eternity", category=CAT
    )
    assert kept != plain
    assert slot == kept, p


def test_red_g_the_hook_with_the_image_words_on_keeps_the_side(monkeypatch):
    """G: through the explicit-pair hook's body with the image guard's words switch on, the
    rewritten dict carries the kept line."""
    _mix(monkeypatch, {GUARD: "true", WORDS: "true"})
    _model_on(monkeypatch)
    r1s.ANTH.default = r1s.c_msg(r1s._answer(r1s._side("true", "Calvin Klein", "Eternity"), JUNK_B))
    products = [_step1(SEAM_TYPED), _step1(PARTNER)]
    refusal, both = _hook(products)
    assert refusal is None and both is True, (refusal, both)
    assert (products[0]["name"], products[0]["search_query"]) == (
        "Eternity for Men",
        "Calvin Klein Eternity for Men",
    ), products[0]


# ======================================================================= H the limits of section 7


@pytest.mark.parametrize("row", sorted(H_PINNED))
def test_pin_h_the_limit_stays_as_stated(monkeypatch, row):
    """H (x4_04, r05 (c)): a fuzzy window swallows the word (Chrome Max, Mon Paris); a name with
    Arabic script loses a flanker (Sauvage); an Arabic word beyond the seven forms; a model line
    naming the other side under the waiver is kept."""
    _mix(monkeypatch)
    typed, brand, line = H_PINNED[row]
    side = _accepted(typed, brand, line)
    assert side.resolved is True and side.source == "llm", side
    assert side.line == line, ascii(side.line)


def test_red_h_spider_man_gets_the_mens_words(monkeypatch):
    """H (x4_04, r05 (c)): the rare wrong addition, pinned as the spec states it: "Marvel
    Spider-Man" with the model's line "Spider" becomes "Spider for Men"."""
    _mix(monkeypatch)
    side = _accepted("Marvel Spider-Man", "Marvel", "Spider")
    assert side.resolved is True and side.source == "llm", side
    assert side.line == "Spider for Men", side


# ======================================================================= I the fix round FIX1


def _ans_with(brand, line, concentration, cands):
    """_ans with the answer's own concentration (U1) and candidates (U2)."""
    return dict(_ans(brand, line, cands=cands), concentration=concentration)


def _no_raise(call):
    """(the result, None), or (None, the class name of what was raised): a fail-safe row asserts that
    nothing left the helper (so the build before FIX1 fails it on an assertion, not an error)."""
    try:
        return call(), None
    except Exception as exc:  # noqa: BLE001 -- the row asserts that nothing was raised
        return None, type(exc).__name__


def _break_set(monkeypatch, fault):
    """The matcher's men's set missing, or its women's set a tuple instead of a frozenset (p4)."""
    if fault == "men_set_missing":
        monkeypatch.delattr(ps, "_GENDER_LINE_MEN_WORDS")
    else:
        monkeypatch.setattr(ps, "_GENDER_LINE_WOMEN_WORDS", tuple(sorted(ps._GENDER_LINE_WOMEN_WORDS)))


@pytest.mark.parametrize("row", sorted(I_WOMEN_SPLIT))
def test_red_i_fix1_a_split_womens_word_or_hers_keeps_the_womens_side(monkeypatch, row):
    """I (FIX1 items 1 and 3; x08 to x12, U4): a soft hyphen, a zero-width joiner or non-joiner inside
    "women" or "female" (the normaliser splits the word there), "wo-men", "wo men", and "hers"; FIX1b
    (r01, r02, r14, r15): "wo man", "wo mens", a zero-width space inside "women" and "wo-man": the
    women's side, never the men's."""
    _mix(monkeypatch)
    side = _accepted(I_WOMEN_SPLIT[row], "Versace", "Eros")
    assert side.resolved is True and side.source == "llm", side
    assert side.line == "Eros for Women", side.line


@pytest.mark.parametrize("row", sorted(I_LEFT_ALONE))
def test_pin_i_fix1_his_and_hers_or_a_unisex_line_add_no_side(monkeypatch, row):
    """I (FIX1 item 3; x01, x02, l01, x18): "his and hers" and "His & Hers" state both sides; a model
    line holding "Unisex" holds a side of its own: the line as main kept it."""
    _mix(monkeypatch)
    typed, brand, line = I_LEFT_ALONE[row]
    side = _accepted(typed, brand, line)
    assert side.resolved is True and side.source == "llm", side
    assert side.line == line, side.line


@pytest.mark.parametrize("kind", sorted(I_NOT_A_STRING))
def test_pin_i_fix1_a_line_that_is_not_a_string_comes_back_as_it_was(monkeypatch, kind):
    """I (FIX1 item 4; p4): a hand-made answer whose line is not a string, for a name with Arabic script
    and a typed concentration (the build raised there, main did not): accepted as on main with the line
    as it was; nothing is raised into _accept."""
    _mix(monkeypatch)
    typed = AR + " Calvin Klein Eternity EDP for men"
    value = I_NOT_A_STRING[kind]
    det = pr.resolve_lexicon(typed, context=True)
    side, raised = _no_raise(lambda: pr.accept_model_side(typed, _ans("Calvin Klein", value), det))
    assert raised is None, raised
    assert (side.resolved, side.source, side.line, side.concentration) == (True, "llm", value, "EDP"), side


@pytest.mark.parametrize("fault", I_SET_FAULTS)
def test_pin_i_fix1_a_faulty_matcher_set_keeps_the_line_as_it_was(monkeypatch, fault):
    """I (FIX1 item 4; p4): the matcher's men's set missing, or its women's set a tuple: the fault stays
    inside the helper and the model's line comes back as it was (main's line); nothing is raised."""
    _mix(monkeypatch)
    _break_set(monkeypatch, fault)
    side, raised = _no_raise(lambda: _accepted(SEAM_TYPED, "Calvin Klein", "Eternity"))
    assert raised is None, raised
    assert side.resolved is True and side.source == "llm", side
    assert side.line == "Eternity", side.line


@pytest.mark.parametrize("fault", I_SET_FAULTS)
def test_pin_i_fix1_a_faulty_matcher_set_never_makes_the_pair_passthrough(monkeypatch, caplog, fault):
    """I (FIX1 item 4; p4): the same faults through resolve_pair (the model call stubbed): the pair is
    resolved with the model's line as it was, one [RESOLVE] line, no "resolver failed" warning (the
    build turned the pair into passthrough)."""
    _mix(monkeypatch)
    _model_on(monkeypatch)
    _break_set(monkeypatch, fault)
    with caplog.at_level(logging.INFO):
        r = _model_pair(SEAM_TYPED, "Calvin Klein", "Eternity")
    failed = [rec.getMessage() for rec in caplog.records if "resolver failed" in rec.getMessage()]
    assert failed == [], failed
    assert r.outcome == "resolved", r
    assert (r.sides[0].source, r.sides[0].line) == ("llm", "Eternity"), r.sides[0]
    infos = _resolve_infos(caplog)
    assert [m.group(5) for m in infos] == ["resolved"], [m.group(0) for m in infos]
    assert infos[0].group(8) == "Eternity", infos[0].group(0)


@pytest.mark.parametrize("mix", sorted(VERDICT_MIXES))
@pytest.mark.parametrize("row", sorted(I_WOMEN_VERDICT_ROWS))
def test_red_i_the_womens_kept_line_meets_the_matcher_as_the_typed_text(monkeypatch, row, mix):
    """I (FIX1 item 2; p3b; relay M keeps the women's half): the kept line carries "for Women"; the real
    matcher refuses the side-less stored title at selection and still shows it, the verdict MEASURED
    on the typed text with the resolver off (main's text accepted the title)."""
    _mix(monkeypatch, VERDICT_MIXES[mix])
    typed, brand, line, kept, text_kept, title = I_WOMEN_VERDICT_ROWS[row]
    side = _accepted(typed, brand, line)
    assert side.resolved is True and side.source == "llm", side
    assert side.line == kept, side.line
    p, text = _rewrite(typed, side)
    assert text == text_kept, text
    assert _verdicts(text, p["brand"], title) == I_SIDE_LESS_VERDICT, (text, title)


@pytest.mark.parametrize("mix", sorted(VERDICT_MIXES))
@pytest.mark.parametrize("row", sorted(I_WOMEN_VERDICT_ROWS))
def test_pin_i_the_typed_text_with_the_resolver_off_gets_the_same_verdict(monkeypatch, row, mix):
    """I (FIX1 item 2): the resolver off, the Step-1 dict as typed (no brand, the typed name; its
    shopping key is the typed text): the side-less stored title gets the same measured verdict."""
    _mix(monkeypatch, dict(VERDICT_MIXES[mix], **{FLAG: None}))
    typed, title = I_WOMEN_VERDICT_ROWS[row][0], I_WOMEN_VERDICT_ROWS[row][5]
    p = _step1(typed)
    text = scs._shopping_cache_key(p["brand"] or "", p["name"], p["variant"])
    assert text == typed, text
    assert _verdicts(text, p["brand"], title) == I_SIDE_LESS_VERDICT, (text, title)


@pytest.mark.parametrize("row", sorted(I_MUTANT_RED))
def test_red_i_the_rows_of_the_mutants_keep_the_side(monkeypatch, row):
    """I (FIX1 item 5; U1, U2, U5, U6): an accepted answer that carries its own concentration (EDT) or
    candidates still keeps the side; "pour femme" gives the women's side ("pour" is no side word); a
    typed "female" gives the women's side. Main kept the bare line."""
    _mix(monkeypatch)
    typed, brand, line, conc, cands, kept = I_MUTANT_RED[row]
    det = pr.resolve_lexicon(typed, context=True)
    side = pr.accept_model_side(typed, _ans_with(brand, line, conc, cands), det)
    assert side.resolved is True and side.source == "llm", side
    assert side.line == kept, side.line


@pytest.mark.parametrize("row", sorted(I_MUTANT_PIN))
def test_pin_i_the_rows_of_the_mutants_left_as_they_are(monkeypatch, row):
    """I (FIX1 item 5; U3, U7): the line's own Arabic women's word is read like the core (typed men:
    no side added; the waiver keeps the other side's line, a stated limit); a blank hand-made line
    stays blank. As on main."""
    _mix(monkeypatch)
    typed, brand, line, conc, cands, kept = I_MUTANT_PIN[row]
    det = pr.resolve_lexicon(typed, context=True)
    side = pr.accept_model_side(typed, _ans_with(brand, line, conc, cands), det)
    assert side.resolved is True and side.source == "llm", side
    assert side.line == kept, ascii(side.line)


@pytest.mark.parametrize("row", sorted(I_FEMALE_SPLIT))
def test_red_i_fix1b_a_split_female_keeps_the_womens_side(monkeypatch, row):
    """I (FIX1b item 1; d8 f01 to f04): "fe" directly before "male" is the women's word split by a hyphen,
    a space or an underscore, read as one like "wo" before "men": the women's side, never the men's."""
    _mix(monkeypatch)
    typed, brand, line, kept = I_FEMALE_SPLIT[row]
    side = _accepted(typed, brand, line)
    assert side.resolved is True and side.source == "llm", side
    assert side.line == kept, side.line


@pytest.mark.parametrize("row", sorted(I_SIDE_CORE_TOKENS))
def test_red_i_fix1b_the_side_core_joins_fe_before_male_or_males(row):
    """I (FIX1b item 1, constructed): the tokens the side is read from join "fe" with the "male" or
    "males" right after it. Main has no _side_core: the first assertion fails there."""
    side_core = getattr(pr, "_side_core", None)
    assert callable(side_core), "no _side_core"
    typed, tokens = I_SIDE_CORE_TOKENS[row]
    assert side_core(typed) == tokens, side_core(typed)


@pytest.mark.parametrize("row", sorted(I_GLUED_WORDS))
def test_pin_i_fix1b_a_format_character_between_words_reads_as_a_space(monkeypatch, row):
    """I (FIX1b item 2; d1 d01, d06, d07, d10): a zero-width space, a left-to-right mark or an Arabic
    letter mark between two words parts them like a space, so "women" or unisex still counts: no side
    added. Only the soft hyphen, the zero-width non-joiner and joiner, the word joiner and the
    zero-width no-break space are removed inside a word (I_WOMEN_SPLIT's rows). As on main."""
    _mix(monkeypatch)
    typed, brand, line = I_GLUED_WORDS[row]
    side = _accepted(typed, brand, line)
    assert side.resolved is True and side.source == "llm", side
    assert side.line == line, side.line


def test_pin_i_male_female_states_both_sides(monkeypatch):
    """I (FIX1b; x47): "Male Female" types both sides: no side added, the "fe" join does not reach it.
    As on main."""
    _mix(monkeypatch)
    typed, brand, line = I_MALE_FEMALE
    side = _accepted(typed, brand, line)
    assert side.resolved is True and side.source == "llm", side
    assert side.line == line, side.line
