"""INC-FEM1 (ENABLE_LISTING_MATCH_WOMEN_LINES): a women's search and the listings of a line that has
no men's bottle.

The femme asymmetry (_vd_feminine_query_unconfirmed) refuses, for a search that states the women's
side, every listing title that does not itself state women: to it, a men's bottle and the women's
bottle of a line with no men's bottle look the same. Behind a NEW switch,
ENABLE_LISTING_MATCH_WOMEN_LINES (default off, read per call as the first statement of the lift),
two lifts stand that refusal down in the SELECTION and EXACT modes, for fragrances only:
  F1  a line of no twin table: the title holds no men word and holds "for her", or "ladies", right
      after the search's last line word, with only concentration words between; only when a word
      of the listing's brand field is among the search's words (ruling ORCH-FEM1-A and FIX1: the
      house word would otherwise count as a line word);
  F2  a line of _WOMEN_SIDE_LINES (36 entries: house words, any one in the search; line words,
      all in the search; the line's side, women or unisex): a title not stating the men's side
      alone, and only when one of the entry's line words is read by the identity check
      (_fem1_entry_read_words, FIX2).
The lifts accept nothing by themselves: identity and every other check still run. Never lifted: a
search holding a men word (the pronouns too), a title stating the men's side alone, a twin line
(the search's words with the listing's brand words name a row of any of the four in-code twin
tables), whatever their switches. A fault in the lift is a refusal. VariantDescriptor gains fold_words, the fold's words in order
(fold_tokens is their set); the descriptor memo key does not change.

  test_red_*  RED at main 8dc7f4f3 (71 nodes): each fails there on an AssertionError only;
              a name the change adds is fetched through _api() or _fold_words(), which assert
              that it exists.
  test_pin_*  PIN (166 nodes): green at main and after the change. GOLDEN holds main's
              verdict of every verdict row under each of the twelve switch mixes, recorded at
              main 8dc7f4f3 by the RED author.

Hermetic: pure functions over invented listings; no network, no .env, no stored title. Every house
and line is invented except the table's own entries, the lines of the four in-code twin tables
and the lines of TWO_SIDED_LINES. Pure ASCII, LF; a character of another script is built with
chr().
"""
import collections
import contextlib
import dataclasses
import inspect
import os
import re

import pytest

from app.services import price_service as ps

SWITCH = "ENABLE_LISTING_MATCH_WOMEN_LINES"
GUARD = "ENABLE_LISTING_MATCH_GUARD"
AXES = "ENABLE_VARIANT_DESCRIPTOR_AXES"
PLAIN = "ENABLE_LISTING_MATCH_PLAIN_LINES"
TWIN = "ENABLE_MATCH_TWIN_GUARDS"
PNL = "ENABLE_PRICE_NOT_LOST"
CAT = "fragrances"
TABLE = "_WOMEN_SIDE_LINES"
READER = "listing_match_women_lines_enabled"
LIFT = "_vd_women_side_lifted"
READ_HELPER = "_fem1_entry_read_words"
HELPERS = ("_fem1_names_twin_line", "_fem1_for_her_at_line", "_fem1_line_words", READ_HELPER)
TABLE_SIZE = 36


def _cp(*points):
    return "".join(chr(p) for p in points)


RSQ = _cp(0x2019)  # the right single quotation mark
ARABIC_PERFUME = _cp(0x639, 0x637, 0x631)
CJK_WOMEN = _cp(0x5973, 0x58EB)
O_CIRC = _cp(0xF4)

# The production matcher mix (the rest unset) and the twelve switch mixes of the spec's walk
# (section 2h). GOLDEN's columns follow MIX_NAMES; column 0 is the production mix.
PROD = {GUARD: "true", AXES: "true"}
MIXES = {
    "prod": PROD,
    "p3c": dict(PROD, ENABLE_EXACT_PRICE_GATE="true", ENABLE_PRODUCT_RESOLVER="true"),
    "prod+resolver": dict(PROD, ENABLE_PRODUCT_RESOLVER="true"),
    "prod+plain_lines": dict(PROD, ENABLE_LISTING_MATCH_PLAIN_LINES="true"),
    "prod+exact_off": dict(PROD, ENABLE_EXACT_PRICE_GATE="false"),
    "prod+twin_guards": dict(PROD, ENABLE_MATCH_TWIN_GUARDS="true"),
    "prod+fold": dict(PROD, ENABLE_MATCH_FOLD="true"),
    "prod+base_guards": dict(PROD, ENABLE_MATCH_BASE_GUARDS="true"),
    "prod+price_not_lost": dict(PROD, ENABLE_PRICE_NOT_LOST="true"),
    "prod-axes": {GUARD: "true"},
    "prod-guard": {AXES: "true"},
    "all_matcher_on": dict(PROD, ENABLE_PRODUCT_RESOLVER="true", ENABLE_LISTING_MATCH_PLAIN_LINES="true",
                           ENABLE_MATCH_TWIN_GUARDS="true", ENABLE_MATCH_FOLD="true",
                           ENABLE_MATCH_BASE_GUARDS="true", ENABLE_PRICE_NOT_LOST="true"),
}
MIX_NAMES = tuple(MIXES)
# The four twin tables' own switches, each off and on (section f): the X10 guard (_GENDER_FLIP_LINES),
# the price-not-lost switch (_P2_GENDER_FLIP_EXTRA), the plain lines (_GENDER_FLIP_PLAIN_LINES) and
# the twin guards (_M1CR_LINES).
TWIN_STATES = {
    "prod": PROD,
    "all_off": {AXES: "true"},
    "plain_on": dict(PROD, **{PLAIN: "true"}),
    "twin_guards_on": dict(PROD, **{TWIN: "true"}),
    "price_not_lost_on": dict(PROD, **{PNL: "true"}),
    "all_on": dict(PROD, **{PLAIN: "true", TWIN: "true", PNL: "true"}),
}
ON_SPELLINGS = ["true", "TRUE", " true ", "True", "1", " 1 ", "yes", "YES ", "on", " On"]
OFF_SPELLINGS = ["false", "FALSE", "0", "", "  ", "no", "off", " OFF ", "garbage", "truee", "y", "2"]


def _spelling_id(value):
    return value.replace(" ", "_") or "empty"


# ---------------------------------------------------------------------------
# The verdict rows
# ---------------------------------------------------------------------------

Row = collections.namedtuple("Row", "rid query brand title main on table cat path")


def R(rid, query, brand, title, main, on, table=None, cat=CAT, path="sel"):
    """One verdict row. `main`: main's verdict in the production mix; `on`: the verdict with the
    switch on. `table`: None leaves the module's own table (the real one after the change, none at
    main); otherwise the row's invented entries stand in its place. `path`: sel (_selection_match),
    exact (is_exact_match, the gate on), axis (_axis_mismatch, strict; True = no mismatch), cache
    (should_cache_price)."""
    return Row(rid, query, brand, title, main, on, table, cat, path)


# The invented entries of the spec's hard cases (section 2g) and their wrong rows.
INV = (
    (("lirelle",), ("rose", "sonnet"), "women"),
    (("saltmere",), ("tidal", "cedar"), "unisex"),
    (("atelier",), ("amber", "note"), "women"),
)
MISROW_CORVO = (("corvo",), ("night", "pilot"), "women")
MISROW_EROS = (("versace",), ("eros",), "women")
MISROW_DYLAN = (("versace",), ("dylan", "blue"), "women")
MISROW_ETERNITY = (("calvin",), ("eternity",), "women")
MISROW_LEGEND = (("montblanc",), ("legend",), "women")
MISROW_HAWAS = (("rasasi",), ("hawas",), "women")
TWO_LETTER = (("orvanne",), ("vo",), "women")  # invented: a line word the identity check drops
GLOWRA = (
    (("glowra",), ("silk", "serum"), "women"),
    (("glowra",), ("velvet", "tint"), "women"),
    (("glowra",), ("silk", "oil"), "women"),
    (("glowra",), ("linen", "wrap"), "women"),
)

MC, HA, BR = "Maison Corvo", "Halden", "Brennard"
C_Q = "Maison Corvo Night Pilot for Women"
C_QF = "Maison Corvo Night Pilot pour Femme"
H_Q = "Halden Ardent Stone for Women"
L_Q = "Lirelle Rose Sonnet for Women"
S_Q = "Saltmere Tidal Cedar for Women"
C_FOR_HER = "Maison Corvo Night Pilot for Her EDP 50ml"

# c. F1 with the listing's brand field filled (the switch on).
C_ROWS = [
    R("h1d_incident_for_her", C_Q, MC, C_FOR_HER, False, True, INV),
    R("v2_i1_forher_after_conc", C_Q, MC, "Maison Corvo Night Pilot EDP for Her 50ml", False, True, INV),
    R("v2_m5_ladies_title", H_Q, HA, "Halden Ardent Stone Ladies EDT 100ml", False, True, INV),
    R("v2_f1i_men_line_forher_flanker", H_Q, HA, "Halden Ardent Stone for Her EDP 100ml", False, True, INV),
    R("c_conc_phrase_then_for_her", C_Q, MC, "Maison Corvo Night Pilot Eau de Parfum for Her 50ml", False, True,
      INV),
    R("c_conc_then_ladies", H_Q, HA, "Halden Ardent Stone EDT Ladies 100ml", False, True, INV),
    R("c_pour_femme_search", C_QF, MC, C_FOR_HER, False, True, INV),
    R("c_woman_search", "Halden Ardent Stone Woman", HA, "Halden Ardent Stone for Her EDT 100ml", False, True, INV),
    R("c_title_in_capitals", C_Q, MC, "MAISON CORVO NIGHT PILOT FOR HER EDP 50ML", False, True, INV),
    # refused: the incident's own pairs, the gift phrase after the size, the review's shapes
    R("h1a_incident_plain_pourfemme", C_QF, MC, "Maison Corvo Night Pilot EDT 100ml", False, False, INV),
    R("h1b_incident_flanker", C_QF, MC, "Maison Corvo Night Pilot Pour Femme EDP 100ml", True, True, INV),
    R("h1c_incident_plain_forwomen", C_Q, MC, "Maison Corvo Night Pilot EDT 100ml", False, False, INV),
    R("v2_i2_men_plain_gift", C_Q, MC, "Maison Corvo Night Pilot EDT 100ml Gift for Her", False, False, INV),
    R("v2_f1a_woman_vs_forher_line", "Brennard Woman", BR, "Brennard For Her EDP 100ml", False, False, INV),
    R("v2_f1b_forwomen_vs_her_line_forher", "Brennard for Women", BR, "Brennard Her EDP Spray for Her 100ml", False,
      False, INV),
    R("v2_f1c_woman_vs_her_gift_forher", "Brennard Woman", BR, "Brennard Her Eau de Parfum Gift for Her", False,
      False, INV),
    R("v2_f1d_herline_vs_forherline", "Brennard Her for Women", BR, "Brennard For Her EDP 100ml", False, False, INV),
    R("v2_f1e_men_plain_gift_forher", H_Q, HA, "Halden Ardent Stone EDT 100ml Gift for Her", False, False, INV),
    R("v2_f1f_men_plain_him_or_her", H_Q, HA, "Halden Ardent Stone EDT 100ml for Him or Her", False, False, INV),
    R("v2_f1g_ladies_in_flanker", H_Q, HA, "Halden Ardent Stone Ladies Night EDT", False, False, INV),
    R("v2_f1h_ladies_line_name", "Halden Ladies Night for Women", HA, "Halden Ladies Night EDT 100ml", False, False,
      INV),
    R("v2_f1j_her_inside_words", H_Q, HA, "Halden Ardent Stone Heritage EDT for Others", False, False, INV),
    R("v2_f1k_forher_after_bar", H_Q, HA, "Halden Ardent Stone EDT 100ml | Perfume for Her", False, False, INV),
    R("v2_f1l_order_her_then_for", H_Q, HA, "Halden Ardent Stone Her EDT for 100ml", False, False, INV),
    R("v2_f1m_hers_possessive", H_Q, HA, "Halden Ardent Stone EDT for Hers", False, False, INV),
    R("v2_f1n_main_context_woman_vs_her_forwomen", "Brennard Woman", BR, "Brennard Her for Women EDP 100ml", True,
      True, INV),
    R("v2_f1o_forher_flanker_extra_word", H_Q, HA, "Halden Ardent Stone Intense for Her EDP", False, False, INV),
    R("h8a_woman_vs_her", "Brennard Woman", BR, "Brennard Her EDP 100ml", False, False, INV),
    R("h8b_woman_vs_woman", "Brennard Woman", BR, "Brennard Woman EDP 100ml", True, True, INV),
    # the five LOST shapes of spec 2k: "For Her" between the house and the line words (three
    # forms), inside the line's words, one other word between the line and it; and a size there
    R("c_lost_for_her_before_the_line_a", C_Q, MC, "Maison Corvo For Her Night Pilot EDP 50ml", False, False, INV),
    R("c_lost_for_her_before_the_line_b", H_Q, HA, "Halden For Her Ardent Stone Eau de Toilette 100ml", False,
      False, INV),
    R("c_lost_for_her_before_the_line_c", C_Q, MC, "Maison Corvo Perfume For Her Night Pilot 50ml", False, False,
      INV),
    R("c_lost_for_her_inside_the_line", C_Q, MC, "Maison Corvo Night For Her Pilot EDP 50ml", False, False, INV),
    R("c_lost_one_word_between", C_Q, MC, "Maison Corvo Night Pilot Spray for Her 50ml", False, False, INV),
    R("c_size_between_the_line_and_for_her", C_Q, MC, "Maison Corvo Night Pilot 50ml for Her", False, False, INV),
]

# d. F1 and the listing's brand field: F1 acts only when a word of the field is among the search's
# words (ruling ORCH-FEM1-A, narrowed by FIX1); F2 does not read the field.
D_ROWS = [
    R("v2_nb_f1a_woman_vs_forher_line", "Brennard Woman", "", "Brennard For Her EDP 100ml", False, False, INV),
    R("v2_nb_f1d_herline_vs_forherline", "Brennard Her for Women", "", "Brennard For Her EDP 100ml", False, False,
      INV),
    R("v2_nb_h1d_incident_for_her", C_Q, "", C_FOR_HER, False, False, INV),
    R("v2_nb_f1e_men_plain_gift_forher", H_Q, "", "Halden Ardent Stone EDT 100ml Gift for Her", False, False, INV),
    R("v2_nb_twin_x10_gift", "Versace Eros for Women", "", "Versace Eros EDT 100ml Gift for Her", False, False, INV),
    R("v2_nb_twin_x10_for_her_bottle", "Versace Eros for Women", "", "Versace Eros for Her EDP 100ml", False, False,
      INV),
    R("d_nb_ladies_title", H_Q, "", "Halden Ardent Stone Ladies EDT 100ml", False, False, INV),
    R("d_h1d_shape_with_the_brand_field", C_Q, MC, C_FOR_HER, False, True, INV),
    R("d_f2_with_an_empty_brand_field", L_Q, "", "Lirelle Rose Sonnet EDP 50ml", False, True, INV),
    # FIX1: a brand field whose words are not in the search (a mark, a placeholder, a shop, another house)
    R("d_brand_field_dash", "Brennard Woman", "-", "Brennard For Her EDP 100ml", False, False, INV),
    R("d_brand_field_n_a", "Brennard Woman", "N/A", "Brennard For Her EDP 100ml", False, False, INV),
    R("d_brand_field_generic", "Brennard Woman", "Generic", "Brennard For Her EDP 100ml", False, False, INV),
    R("d_brand_field_unknown", "Brennard Woman", "Unknown", "Brennard For Her EDP 100ml", False, False, INV),
    R("d_brand_field_a_shop", "Brennard Woman", "Halden Perfume Shop", "Brennard For Her EDP 100ml", False,
      False, INV),
    R("d_brand_field_another_house", "Brennard Woman", "Orvanne", "Brennard For Her EDP 100ml", False, False,
      INV),
]

# e. F2: an invented table, then the real one.
E_ROWS = [
    R("h3a_unisex_sideless", S_Q, "Saltmere", "Saltmere Tidal Cedar EDP 100ml", False, True, INV),
    R("h3b_unisex_word", S_Q, "Saltmere", "Saltmere Tidal Cedar Unisex EDP 100ml", False, True, INV),
    R("h3c_unisex_both", S_Q, "Saltmere", "Saltmere Tidal Cedar for Men and Women EDP", False, True, INV),
    R("h4a_women_sideless", L_Q, "Lirelle", "Lirelle Rose Sonnet EDP 50ml", False, True, INV),
    R("h6a_brand_women_word", "Femme Atelier Amber Note", "Femme Atelier", "Amber Note EDP 100ml", False, True, INV),
    R("v2_f2a_query_names_flanker_sideless", "Lirelle Rose Sonnet Noir for Women", "Lirelle",
      "Lirelle Rose Sonnet Noir EDT 100ml", False, True, INV),
    # STATED LIMIT 7.3: a wrong entry lets that line's men's bottle through (knowledge is the guard)
    R("h1f_incident_wrong_row", C_Q, MC, "Maison Corvo Night Pilot EDT 100ml", False, True, INV + (MISROW_CORVO,)),
    R("h2a_men_only_plain", H_Q, HA, "Halden Ardent Stone EDT 100ml", False, False, INV),
    R("h2b_men_only_plain2", H_Q, HA, "Halden Ardent Stone Eau de Toilette Spray", False, False, INV),
    R("h3d_unisex_men_only", S_Q, "Saltmere", "Saltmere Tidal Cedar for Men EDP", False, False, INV),
    R("h3e_unisex_gents", S_Q, "Saltmere", "Saltmere Tidal Cedar Gents EDP", False, False, INV),
    R("h4b_women_stated", L_Q, "Lirelle", "Lirelle Rose Sonnet for Women EDP 50ml", True, True, INV),
    R("h4c_women_flanker", L_Q, "Lirelle", "Lirelle Rose Sonnet Intense EDP 50ml", False, False, INV),
    R("h4d_women_pour_homme", L_Q, "Lirelle", "Lirelle Rose Sonnet pour Homme EDT", False, False, INV),
    R("h5a_flanker_line_plain", "Orvanne Silk Ember for Women", "Orvanne", "Orvanne Silk Ember EDP 100ml", False,
      False, INV),
    R("h5b_flanker_line_men", "Orvanne Silk Ember for Women", "Orvanne", "Orvanne Silk Ember pour Homme EDT 100ml",
      False, False, INV),
    R("v2_f2b_query_names_flanker_men", "Lirelle Rose Sonnet Noir for Women", "Lirelle",
      "Lirelle Rose Sonnet Noir pour Homme EDT", False, False, INV),
    # the REAL table (no patch): a women's line and a unisex line with side-less titles, the two
    # L'Interdit entries (a plain apostrophe folds into one word, the right quote splits it)
    R("e_real_women_line_sideless", "Lancome Idole for Women", "Lancome", "Lancome Idole Eau de Parfum 50ml", False,
      True),
    R("e_real_unisex_line_sideless", "Byredo Gypsy Water for Women", "Byredo", "Byredo Gypsy Water EDP 100ml", False,
      True),
    R("e_real_linterdit_plain_apostrophe", "Givenchy L'Interdit for Women", "Givenchy",
      "Givenchy L'Interdit Eau de Parfum 80ml", False, True),
    R("e_real_linterdit_right_single_quote", "Givenchy L" + RSQ + "Interdit for Women", "Givenchy",
      "Givenchy L" + RSQ + "Interdit Eau de Parfum 80ml", False, True),
    R("e_real_lady_million_vs_a_men_million_line", "Paco Rabanne Lady Million for Women", "Paco Rabanne",
      "Paco Rabanne Million Cedar EDT 100ml", False, False),
    R("e_real_black_opium_vs_opium_pour_homme", "YSL Black Opium for Women", "YSL", "YSL Opium pour Homme EDT 100ml",
      False, False),
    R("e_real_black_opium_vs_opium", "YSL Black Opium for Women", "YSL", "YSL Opium EDP 90ml", False, False),
    # FIX1 and FIX2: a two-letter line word is no identity word; an entry made of one lifts nothing
    R("e_inv_two_letter_entry_men_letter", "Orvanne Vo for Women", "Orvanne", "Orvanne EDT 100ml (M)", False,
      False, INV + (TWO_LETTER,)),
    R("e_inv_two_letter_entry_house_concentration_size", "Orvanne Vo for Women", "Orvanne",
      "Orvanne Eau de Toilette 100ml", False, False, INV + (TWO_LETTER,)),
    R("e_inv_two_letter_entry_men_line", "Orvanne Vo for Women", "Orvanne", "Orvanne Ze Eau de Toilette 100ml",
      False, False, INV + (TWO_LETTER,)),
    # FIX2: a brand field that names the entry's line leaves no line word to the identity check
    R("e_real_line_named_brand_field_thin_title", "Chanel Chance for Women", "Chanel Chance", "Chanel EDT 100ml",
      False, False),
    R("e_real_line_named_brand_field_other_line", "Chanel Chance for Women", "Chanel Chance",
      "Chanel Ze EDT 100ml", False, False),
    R("e_inv_line_named_brand_field_thin_title", L_Q, "Lirelle Rose Sonnet", "Lirelle EDT 100ml", False, False,
      INV),
    R("e_inv_line_named_brand_field_other_line", L_Q, "Lirelle Rose Sonnet", "Lirelle Ze EDT 100ml", False,
      False, INV),
    # FIX2 keeps: a brand field holding a line word with another left; both mixed-apostrophe pairs
    R("e_real_mon_paris_brand_field_holds_paris", "YSL Mon Paris for Women", "Yves Saint Laurent Paris",
      "Yves Saint Laurent Mon Paris EDP 50ml", False, True),
    R("e_real_linterdit_plain_search_curly_title", "Givenchy L'Interdit for Women", "Givenchy",
      "Givenchy L" + RSQ + "Interdit EDP 50ml", False, True),
    R("e_real_linterdit_curly_search_plain_title", "Givenchy L" + RSQ + "Interdit for Women", "Givenchy",
      "Givenchy L'Interdit EDP 50ml", False, True),
]

# f. TWIN LINES: neither F1 nor F2, whatever the twin tables' own switches; a wrong entry naming a
# twin line is ignored (one per loop of the twin check: the first table and the price-not-lost row,
# the plain lines, the twin guards).
F_ROWS = [
    R("h7a_twin_eros_forwomen", "Versace Eros for Women", "Versace", "Versace Eros EDT 100ml", False, False, INV),
    R("h7b_twin_eros_pourfemme", "Versace Eros pour Femme", "Versace", "Versace Eros Eau de Toilette 200ml", False,
      False, INV),
    R("h7c_twin_eros_wrong_row", "Versace Eros for Women", "Versace", "Versace Eros EDT 100ml", False, False,
      INV + (MISROW_EROS,)),
    R("h7d_twin_hawas_for_her", "Rasasi Hawas for Women", "Rasasi", "Rasasi Hawas for Her EDP 100ml", False, False,
      INV),
    R("h7e_twin_eternity", "Calvin Klein Eternity for Women", "Calvin Klein", "Calvin Klein Eternity EDP 100ml",
      False, False, INV),
    R("h7f_twin_light_blue", "Dolce Gabbana Light Blue for Women", "Dolce & Gabbana",
      "Dolce Gabbana Light Blue EDT 100ml", False, False, INV),
    R("v2_twin_x10_men_plain_gift_for_her", "Versace Eros for Women", "Versace", "Versace Eros EDT 100ml Gift for Her",
      False, False, INV),
    R("v2_twin_p2_men_plain_gift_for_her", "Rasasi Hawas for Women", "Rasasi", "Rasasi Hawas EDP 100ml Gift for Her",
      False, False, INV),
    R("v2_twin_m1cr_men_plain_ladies_gift", "Montblanc Legend for Women", "Montblanc",
      "Montblanc Legend EDT 100ml Ladies Gift", False, False, INV),
    R("v2_twin_x10_men_plain_control", "Versace Eros for Women", "Versace", "Versace Eros EDT 100ml", False, False,
      INV),
    R("v2_m2a_wrow_first_table_only", "Versace Dylan Blue for Women", "Versace", "Versace Dylan Blue EDT 100ml",
      False, False, INV + (MISROW_DYLAN,)),
    R("v2_m2b_wrow_plain_lines_only", "Calvin Klein Eternity for Women", "Calvin Klein",
      "Calvin Klein Eternity EDP 100ml", False, False, INV + (MISROW_ETERNITY,)),
    R("v2_m2c_wrow_twin_guards_only", "Montblanc Legend for Women", "Montblanc", "Montblanc Legend EDT 100ml", False,
      False, INV + (MISROW_LEGEND,)),
    R("f_wrow_price_not_lost_row", "Rasasi Hawas for Women", "Rasasi", "Rasasi Hawas EDP 100ml", False, False,
      INV + (MISROW_HAWAS,)),
    # F1's own shape on each loop's line, the brand field filled
    R("f_eros_for_her_bottle", "Versace Eros for Women", "Versace", "Versace Eros for Her EDP 100ml", False, False,
      INV),
    R("f_dylan_blue_for_her", "Versace Dylan Blue for Women", "Versace", "Versace Dylan Blue for Her EDT 100ml",
      False, False, INV),
    R("f_eternity_for_her", "Calvin Klein Eternity for Women", "Calvin Klein",
      "Calvin Klein Eternity for Her EDP 100ml", False, False, INV),
    R("f_legend_ladies", "Montblanc Legend for Women", "Montblanc", "Montblanc Legend Ladies EDT 75ml", False, False,
      INV),
    # tests/test_correctness_review_pr9_fixes.py's femme guard row, switch on
    R("f_pr9_eros_pour_femme_vs_eros", "Versace Eros Pour Femme", "Versace", "Versace Eros", False, False, INV),
    # FIX1: the house only in the brand field or spelled short, F1's shapes and the gift words right after
    # the line; the twin check reads the search's words with the listing's brand words
    R("f_short_legend_for_her", "Legend for Women", "Montblanc", "Montblanc Legend for Her EDP 100ml", False,
      False, INV),
    R("f_short_legend_ladies_gift", "Legend for Women", "Montblanc", "Montblanc Legend Ladies Gift EDT 100ml",
      False, False, INV),
    R("f_short_mb_legend_ladies", "MB Legend for Women", "Montblanc", "Montblanc Legend Ladies EDT", False,
      False, INV),
    R("f_short_eros_for_her_gift", "Eros pour Femme", "Versace", "Versace Eros for Her Gift EDT 100ml", False,
      False, INV),
    R("f_short_dylan_blue_for_her", "Dylan Blue for Women", "Versace", "Versace Dylan Blue for Her EDT 100ml",
      False, False, INV),
    R("f_short_aventus_ladies_gift", "Aventus for Women", "Creed", "Creed Aventus Ladies Gift EDT 100ml", False,
      False, INV),
    R("f_short_hawas_for_her", "Hawas for Women", "Rasasi", "Rasasi Hawas for Her EDP 100ml", False, False,
      INV),
    R("f_short_eternity_for_her", "Eternity for Women", "Calvin Klein", "Calvin Klein Eternity for Her EDP 100ml",
      False, False, INV),
    R("f_short_pr_black_xs_ladies_gift", "PR Black XS for Women", "Paco Rabanne",
      "Paco Rabanne Black XS Ladies Gift EDT 100ml", False, False, INV),
    R("f_short_dg_light_blue_for_her", "D&G Light Blue for Women", "Dolce & Gabbana",
      "Dolce & Gabbana Light Blue for Her EDT 100ml", False, False, INV),
    R("f_short_ga_acqua_di_gio_ladies", "GA Acqua di Gio for Women", "Giorgio Armani",
      "Giorgio Armani Acqua di Gio Ladies EDT", False, False, INV),
    # an alias form in the search (gianni) and the house in the brand field: only the brand words name the line
    R("f_alias_gianni_dylan_blue_for_her", "Gianni Dylan Blue for Women", "Versace",
      "Versace Dylan Blue for Her EDT 100ml", False, False, INV),
]
TWIN_LOOP_ROWS = F_ROWS + [r for r in D_ROWS if "_twin_" in r.rid]

# g. NEVER LIFTED, and what the switch leaves alone.
G_ROWS = [
    R("v2_m1_search_men_word", "Lirelle Rose Sonnet Gents for Women", "Lirelle", "Lirelle Rose Sonnet EDP 50ml",
      False, False, INV),
    R("g_search_him_word", "Lirelle Rose Sonnet for Women and Him", "Lirelle", "Lirelle Rose Sonnet EDP 50ml", False,
      False, INV),
    R("g_search_gents_f1_shape", "Halden Ardent Stone Gents for Women", HA, "Halden Ardent Stone for Her EDP 100ml",
      False, False, INV),
    R("g_title_gents_alone_f1_line", H_Q, HA, "Halden Ardent Stone Gents EDT 100ml", False, False, INV),
    R("g_title_him_alone_table_line", L_Q, "Lirelle", "Lirelle Rose Sonnet for Him EDT 50ml", False, False, INV),
    # a men word in the title and "for Her" right after the line: F1 never acts on a title holding a men word
    R("g_title_men_word_and_for_her", H_Q, HA, "Halden Ardent Stone for Her and Him EDT 100ml", False, False,
      INV),
    R("h1e_incident_him_and_her", C_Q, MC, "Maison Corvo Night Pilot for Him and Her EDT 100ml", False, False, INV),
    R("v2_m3_other_house_same_line", "Orvanne Rose Sonnet for Women", "Orvanne", "Orvanne Rose Sonnet EDP 50ml",
      False, False, INV),
    R("v2_m4_some_line_words", "Lirelle Rose for Women", "Lirelle", "Lirelle Rose EDP 50ml", False, False, INV),
    R("h9_skincare", "Glowra Silk Serum for Women", "Glowra", "Glowra Silk Serum 30ml", False, False, INV, "skincare"),
    R("g_skincare_table_line", "Glowra Silk Serum for Women", "Glowra", "Glowra Silk Serum 30ml", False, False,
      INV + GLOWRA, "skincare"),
    R("g_skincare_for_her", "Glowra Silk Serum for Women", "Glowra", "Glowra Silk Serum for Her 30ml", False, False,
      INV + GLOWRA, "skincare"),
    R("g_makeup_table_line", "Glowra Velvet Tint for Women", "Glowra", "Glowra Velvet Tint", False, False,
      INV + GLOWRA, "makeup"),
    R("g_makeup_for_her", "Glowra Velvet Tint for Women", "Glowra", "Glowra Velvet Tint for Her", False, False,
      INV + GLOWRA, "makeup"),
    R("g_haircare_table_line", "Glowra Silk Oil for Women", "Glowra", "Glowra Silk Oil 30ml", False, False,
      INV + GLOWRA, "haircare"),
    R("g_haircare_for_her", "Glowra Silk Oil for Women", "Glowra", "Glowra Silk Oil for Her 30ml", False, False,
      INV + GLOWRA, "haircare"),
    R("g_fashion_table_line", "Glowra Linen Wrap for Women", "Glowra", "Glowra Linen Wrap", False, False,
      INV + GLOWRA, "fashion"),
    R("g_fashion_for_her", "Glowra Linen Wrap for Women", "Glowra", "Glowra Linen Wrap for Her", False, False,
      INV + GLOWRA, "fashion"),
    R("h10_mens_word", "Lirelle Rose Sonnet for Men", "Lirelle", "Lirelle Rose Sonnet EDP 50ml", True, True, INV),
    R("h5c_flanker_line_plain_query", "Orvanne Silk Ember", "Orvanne", "Orvanne Silk Ember EDP 100ml", True, True,
      INV),
    R("h6b_brand_men_word", "Homme Studio Cedar Line for Women", "Homme Studio", "Homme Studio Cedar Line EDT", True,
      True, INV),
]

# The other paths into the verdict: EXACT (is_exact_match), the strict axis check, the cache write.
PATH_ROWS = [
    R("path_exact_f2", "Lirelle Rose Sonnet pour Femme", "Lirelle", "Lirelle Rose Sonnet", False, True, INV,
      path="exact"),
    R("path_exact_f2_real_table", "Byredo Gypsy Water pour Femme", "Byredo", "Byredo Gypsy Water", False, True,
      path="exact"),
    R("path_axis_f1", C_Q, MC, C_FOR_HER, False, True, INV, path="axis"),
    R("path_axis_f2", L_Q, "Lirelle", "Lirelle Rose Sonnet EDP 50ml", False, True, INV, path="axis"),
    R("path_cache_f1", C_Q, MC, C_FOR_HER, False, True, INV, path="cache"),
    R("path_cache_f2", L_Q, "Lirelle", "Lirelle Rose Sonnet EDP 50ml", False, True, INV, path="cache"),
    R("path_exact_f1_identity_keeps_her", C_Q, MC, C_FOR_HER, False, False, INV, path="exact"),
    R("path_exact_men_alone", "Lirelle Rose Sonnet pour Femme", "Lirelle", "Lirelle Rose Sonnet pour Homme", False,
      False, INV, path="exact"),
    R("path_axis_men_alone", S_Q, "Saltmere", "Saltmere Tidal Cedar for Men EDP", False, False, INV, path="axis"),
    R("path_axis_twin_line", "Versace Eros for Women", "Versace", "Versace Eros for Her EDP 100ml", False, False, INV,
      path="axis"),
    R("path_cache_twin_line", "Versace Eros for Women", "Versace", "Versace Eros EDT 100ml", False, False, INV,
      path="cache"),
    R("path_cache_men_plain", C_Q, MC, "Maison Corvo Night Pilot EDT 100ml", False, False, INV, path="cache"),
]

ALL_ROWS = C_ROWS + D_ROWS + E_ROWS + F_ROWS + G_ROWS + PATH_ROWS
ROW = {r.rid: r for r in ALL_ROWS}


def _split(rows):
    return [r for r in rows if r.main != r.on], [r for r in rows if r.main == r.on]


def _ids(rows):
    return [r.rid for r in rows]


C_RED, C_PIN = _split(C_ROWS)
D_RED, D_PIN = _split(D_ROWS)
E_RED, E_PIN = _split(E_ROWS)
PATH_RED, PATH_PIN = _split(PATH_ROWS)

# GOLDEN-BEGIN
# GOLDEN: main 8dc7f4f3's verdict of every verdict row under each mix of MIX_NAMES (1 accepted,
# 0 refused), recorded at main by the RED author; the switch is read nowhere at main.
GOLDEN = {
    "h1d_incident_for_her": "000010000000",
    "v2_i1_forher_after_conc": "000010000000",
    "v2_m5_ladies_title": "000010000000",
    "v2_f1i_men_line_forher_flanker": "000010000000",
    "c_conc_phrase_then_for_her": "000010000000",
    "c_conc_then_ladies": "000010000000",
    "c_pour_femme_search": "000010000000",
    "c_woman_search": "000010000000",
    "c_title_in_capitals": "000010000000",
    "h1a_incident_plain_pourfemme": "000010000000",
    "h1b_incident_flanker": "111111111111",
    "h1c_incident_plain_forwomen": "000010000000",
    "v2_i2_men_plain_gift": "000010000000",
    "v2_f1a_woman_vs_forher_line": "000010000000",
    "v2_f1b_forwomen_vs_her_line_forher": "000010000000",
    "v2_f1c_woman_vs_her_gift_forher": "000010000000",
    "v2_f1d_herline_vs_forherline": "000010000000",
    "v2_f1e_men_plain_gift_forher": "000010000000",
    "v2_f1f_men_plain_him_or_her": "000010000000",
    "v2_f1g_ladies_in_flanker": "000010000000",
    "v2_f1h_ladies_line_name": "000010000000",
    "v2_f1j_her_inside_words": "000010000000",
    "v2_f1k_forher_after_bar": "000010000000",
    "v2_f1l_order_her_then_for": "000010000000",
    "v2_f1m_hers_possessive": "000010000000",
    "v2_f1n_main_context_woman_vs_her_forwomen": "111111111111",
    "v2_f1o_forher_flanker_extra_word": "000010000000",
    "h8a_woman_vs_her": "000010000000",
    "h8b_woman_vs_woman": "111111111111",
    "c_lost_for_her_before_the_line_a": "000010000000",
    "c_lost_for_her_before_the_line_b": "000010000000",
    "c_lost_for_her_before_the_line_c": "000010000000",
    "c_lost_for_her_inside_the_line": "000010000000",
    "c_lost_one_word_between": "000010000000",
    "c_size_between_the_line_and_for_her": "000010000000",
    "v2_nb_f1a_woman_vs_forher_line": "000010000000",
    "v2_nb_f1d_herline_vs_forherline": "000010000000",
    "v2_nb_h1d_incident_for_her": "000010000000",
    "v2_nb_f1e_men_plain_gift_forher": "000010000000",
    "v2_nb_twin_x10_gift": "000010000000",
    "v2_nb_twin_x10_for_her_bottle": "000010000000",
    "d_nb_ladies_title": "000010000000",
    "d_h1d_shape_with_the_brand_field": "000010000000",
    "d_f2_with_an_empty_brand_field": "000010000000",
    "d_brand_field_dash": "000010000000",
    "d_brand_field_n_a": "000010000000",
    "d_brand_field_generic": "000010000000",
    "d_brand_field_unknown": "000010000000",
    "d_brand_field_a_shop": "000010000000",
    "d_brand_field_another_house": "000010000000",
    "h3a_unisex_sideless": "000010000000",
    "h3b_unisex_word": "000010000000",
    "h3c_unisex_both": "000010000000",
    "h4a_women_sideless": "000010000000",
    "h6a_brand_women_word": "000010000000",
    "v2_f2a_query_names_flanker_sideless": "000010000000",
    "h1f_incident_wrong_row": "000010000000",
    "h2a_men_only_plain": "000010000000",
    "h2b_men_only_plain2": "000010000000",
    "h3d_unisex_men_only": "000010000000",
    "h3e_unisex_gents": "000010000000",
    "h4b_women_stated": "111111111111",
    "h4c_women_flanker": "000010000000",
    "h4d_women_pour_homme": "000010000000",
    "h5a_flanker_line_plain": "000010000000",
    "h5b_flanker_line_men": "000010000000",
    "v2_f2b_query_names_flanker_men": "000010000000",
    "e_real_women_line_sideless": "000010000000",
    "e_real_unisex_line_sideless": "000010000000",
    "e_real_linterdit_plain_apostrophe": "000010000000",
    "e_real_linterdit_right_single_quote": "000010000000",
    "e_real_lady_million_vs_a_men_million_line": "000010000000",
    "e_real_black_opium_vs_opium_pour_homme": "000010000000",
    "e_real_black_opium_vs_opium": "000010000000",
    "e_inv_two_letter_entry_men_letter": "000010000000",
    "e_inv_two_letter_entry_house_concentration_size": "000010000000",
    "e_inv_two_letter_entry_men_line": "000010000000",
    "e_real_line_named_brand_field_thin_title": "000010000000",
    "e_real_line_named_brand_field_other_line": "000010000000",
    "e_inv_line_named_brand_field_thin_title": "000010000000",
    "e_inv_line_named_brand_field_other_line": "000010000000",
    "e_real_mon_paris_brand_field_holds_paris": "000010000000",
    "e_real_linterdit_plain_search_curly_title": "000010000000",
    "e_real_linterdit_curly_search_plain_title": "000010000000",
    "h7a_twin_eros_forwomen": "000010000000",
    "h7b_twin_eros_pourfemme": "000010000000",
    "h7c_twin_eros_wrong_row": "000010000000",
    "h7d_twin_hawas_for_her": "000010000000",
    "h7e_twin_eternity": "000010000000",
    "h7f_twin_light_blue": "000010000000",
    "v2_twin_x10_men_plain_gift_for_her": "000010000000",
    "v2_twin_p2_men_plain_gift_for_her": "000010000000",
    "v2_twin_m1cr_men_plain_ladies_gift": "000010000000",
    "v2_twin_x10_men_plain_control": "000010000000",
    "v2_m2a_wrow_first_table_only": "000010000000",
    "v2_m2b_wrow_plain_lines_only": "000010000000",
    "v2_m2c_wrow_twin_guards_only": "000010000000",
    "f_wrow_price_not_lost_row": "000010000000",
    "f_eros_for_her_bottle": "000010000000",
    "f_dylan_blue_for_her": "000010000000",
    "f_eternity_for_her": "000010000000",
    "f_legend_ladies": "000010000000",
    "f_pr9_eros_pour_femme_vs_eros": "000010000000",
    "f_short_legend_for_her": "000010000000",
    "f_short_legend_ladies_gift": "000010000000",
    "f_short_mb_legend_ladies": "000010000000",
    "f_short_eros_for_her_gift": "000010000000",
    "f_short_dylan_blue_for_her": "000010000000",
    "f_short_aventus_ladies_gift": "000010000000",
    "f_short_hawas_for_her": "000010000000",
    "f_short_eternity_for_her": "000010000000",
    "f_short_pr_black_xs_ladies_gift": "000010000000",
    "f_short_dg_light_blue_for_her": "000010000000",
    "f_short_ga_acqua_di_gio_ladies": "000010000000",
    "f_alias_gianni_dylan_blue_for_her": "000010000000",
    "v2_m1_search_men_word": "000010000000",
    "g_search_him_word": "000010000000",
    "g_search_gents_f1_shape": "000010000000",
    "g_title_gents_alone_f1_line": "000010000000",
    "g_title_him_alone_table_line": "000010000000",
    "g_title_men_word_and_for_her": "000010000000",
    "h1e_incident_him_and_her": "000010000000",
    "v2_m3_other_house_same_line": "000010000000",
    "v2_m4_some_line_words": "000010000000",
    "h9_skincare": "000010000000",
    "g_skincare_table_line": "000010000000",
    "g_skincare_for_her": "000010000000",
    "g_makeup_table_line": "000010000000",
    "g_makeup_for_her": "000010000000",
    "g_haircare_table_line": "000010000000",
    "g_haircare_for_her": "000010000000",
    "g_fashion_table_line": "000010000000",
    "g_fashion_for_her": "000010000000",
    "h10_mens_word": "111111111111",
    "h5c_flanker_line_plain_query": "111111111111",
    "h6b_brand_men_word": "111111111111",
    "path_exact_f2": "000010000000",
    "path_exact_f2_real_table": "000010000000",
    "path_axis_f1": "000000000000",
    "path_axis_f2": "000000000000",
    "path_cache_f1": "000010000000",
    "path_cache_f2": "000010000000",
    "path_exact_f1_identity_keeps_her": "000010000000",
    "path_exact_men_alone": "000010000000",
    "path_axis_men_alone": "000000000000",
    "path_axis_twin_line": "000000000000",
    "path_cache_twin_line": "000010000000",
    "path_cache_men_plain": "000010000000",
}
# GOLDEN-END

# h. The two-sided lines with a verdict each (check (2) of spec 3.4): the twin pairs set's twelve
# lines and the knowledge sample's four. (house, line, line words, verdict, side, reason)
TWO_SIDED_LINES = (
    ("Dolce & Gabbana", "Light Blue", ("light", "blue"), "two-sided", "", ""),
    ("Dolce & Gabbana", "The One", ("the", "one"), "two-sided", "", ""),
    ("Versace", "Eros", ("eros",), "two-sided", "", ""),
    ("Montblanc", "Legend", ("legend",), "two-sided", "", ""),
    ("Giorgio Armani", "Acqua di Gio", ("acqua", "di", "gio"), "two-sided", "", ""),
    ("YSL", "Opium", ("opium",), "two-sided", "", ""),
    ("Jean Paul Gaultier", "Scandal", ("scandal",), "two-sided", "", ""),
    ("Lancome", "Hypnose", ("hypnose",), "two-sided", "", ""),
    ("Calvin Klein", "Euphoria", ("euphoria",), "two-sided", "", ""),
    ("Calvin Klein", "Eternity", ("eternity",), "two-sided", "", ""),
    ("Carolina Herrera", "212", ("212",), "two-sided", "", ""),
    ("Viktor & Rolf", "Flowerbomb", ("flowerbomb",), "one-sided", "women",
     "the house's men's line has another name"),
    ("Gucci", "Rush", ("rush",), "two-sided", "", ""),
    ("Oriflame", "Eclat", ("eclat",), "two-sided", "", ""),
    ("Escada", "Magnetism", ("magnetism",), "two-sided", "", ""),
    ("Paco Rabanne", "Pure XS", ("pure", "xs"), "two-sided", "", ""),
)
# The pairs (an entry's line words, a two-sided line) allowed to break the rule "no entry's words
# hold a two-sided line's words", each with its reason. ONE today.
CHECK2_EXCEPTIONS = {
    (("black", "opium"), "Opium"): (
        "Black Opium is a women's line with no men's bottle; a men's Opium bottle lacks 'black', which the "
        "identity check requires"),
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _api(name):
    assert hasattr(ps, name), "price_service has no %s (INC-FEM1 is not built here)" % name
    return getattr(ps, name)


def _fold_words(descriptor):
    assert hasattr(descriptor, "fold_words"), "VariantDescriptor has no fold_words (INC-FEM1 is not built here)"
    return descriptor.fold_words


def _entries(rows):
    return tuple((frozenset(house), frozenset(line), side) for house, line, side in rows)


@contextlib.contextmanager
def _table_as(rows):
    """The row's invented entries in place of the module's table for one verdict (None: the module's
    own). raising=False: main has no such table."""
    if rows is None:
        yield
        return
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(ps, TABLE, _entries(rows), raising=False)
        yield


def _cand(title, house):
    return {"amount": 38.0, "currency": "BHD", "title": title, "url": "https://shop.example.bh/products/item-1",
            "retailer": "Shop Example", "in_stock": True, "source_method": "page_scrape", "estimated": False,
            "brand": house}


def _verdict(row, own_table=True):
    with _table_as(row.table if own_table else None):
        if row.path == "sel":
            return bool(ps._selection_match(row.query, row.title, row.cat, candidate_brand=row.brand))
        if row.path == "exact":
            return bool(ps.is_exact_match(row.query, row.title, row.cat, candidate_brand=row.brand))
        if row.path == "axis":
            return not ps._axis_mismatch(row.query, row.title, row.cat, row.brand)
        if row.path == "cache":
            return bool(ps.should_cache_price(row.query, _cand(row.title, row.brand), row.cat))
    raise AssertionError("unknown path %r" % (row.path,))


def _clear(mp):
    for name in list(os.environ):
        if name.startswith("ENABLE_") or name == "WARMER_CONTEXT":
            mp.delenv(name, raising=False)


def _mix(mp, flags):
    _clear(mp)
    for name, value in flags.items():
        mp.setenv(name, value)
    ps._extract_variant_descriptor_cached.cache_clear()


def _switch(mp, value):
    """The women's switch alone. The descriptor memo is NOT cleared: the switch is no part of its key,
    and production never clears it on a flip."""
    if value is None:
        mp.delenv(SWITCH, raising=False)
    else:
        mp.setenv(SWITCH, value)


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    import app.main  # noqa: F401  (FIRST: the dotenv-override hazard)

    _mix(monkeypatch, PROD)
    yield
    ps._extract_variant_descriptor_cached.cache_clear()


def _check(mp, row):
    """Main's verdict with the switch off, the row's own with it on."""
    _switch(mp, None)
    assert _verdict(row) is row.main, (row.rid, "switch off")
    _switch(mp, "true")
    assert _verdict(row) is row.on, (row.rid, "switch on")


def _raising_table(touched):
    """Stands in for the table: any read is recorded, then raises."""

    class _Table(tuple):
        def _read(self, how):
            touched.append("%s %s" % (TABLE, how))
            raise RuntimeError("INC-FEM1 recorder: %s %s" % (TABLE, how))

        def __iter__(self):
            self._read("iterated")

        def __getitem__(self, index):
            self._read("indexed")

        def __len__(self):
            self._read("measured")

        def __contains__(self, item):
            self._read("searched")

    return _Table()


def _raiser(name, touched):
    def _helper(*args, **kwargs):
        touched.append(name)
        raise RuntimeError("INC-FEM1 recorder: %s was called" % name)

    return _helper


def _install_recorder(mp, touched):
    mp.setattr(ps, TABLE, _raising_table(touched), raising=False)
    for name in HELPERS:
        mp.setattr(ps, name, _raiser(name, touched), raising=False)


def _ordered_words(text):
    """The fold's words in order, recomputed here: the builder's partial-token-safe cap, the fold,
    the findall."""
    cap = ps._MATCH_INPUT_CAP
    capped = text
    if len(text) > cap:
        capped = text[:cap]
        if not text[cap].isspace() and not capped[-1].isspace():
            parts = capped.rsplit(None, 1)
            if len(parts) == 2:
                capped = parts[0]
    return tuple(re.findall(r"[a-z0-9]+", ps._fold_identity(capped)))


def _words(text):
    return frozenset(re.findall(r"[a-z0-9]+", ps._fold_identity(text)))


def _side_words():
    return ps._GENDER_LINE_MEN_WORDS | ps._GENDER_LINE_WOMEN_WORDS


_WOMEN_TO_MEN = ((" for Women", " for Men"), (" pour Femme", " pour Homme"), (" Woman", " Man"))
_WOMEN_PHRASES = (" for Women", " pour Femme", " Woman")


def _mens_text(query):
    for women, men in _WOMEN_TO_MEN:
        if women in query:
            return query.replace(women, men)
    return query + " for Men"


def _side_free_text(query):
    for phrase in _WOMEN_PHRASES:
        query = query.replace(phrase, "")
    return None if _words(query) & (_side_words() | {"unisex"}) else query


CATALOGUE_TITLES = ("{L} EDT 100ml", "{L} Eau de Parfum 50ml", "{L} for Her EDP", "{L} Ladies EDT", "{L} Unisex EDP",
                    "{L} for Men EDT", "{L} pour Homme EDT 100ml", "{L} for Men and Women EDP",
                    "{L} Pour Femme EDP 50ml")


def _catalogue(variant):
    """Every verdict row of this file with its search turned to the men's (or a side-free) text,
    and every entry of the module's own table against invented titles of its line."""
    turn = _mens_text if variant == "mens" else _side_free_text
    out = []
    for row in ALL_ROWS:
        query = turn(row.query)
        if query is not None:
            out.append(row._replace(rid=row.rid + ":" + variant, query=query))
    for house, line, _side in getattr(ps, TABLE, ()):
        name = " ".join(sorted(house)[:1] + sorted(line))
        query = turn(name + " for Women")
        for pattern in CATALOGUE_TITLES:
            out.append(R(name + ":" + pattern, query, sorted(house)[0], pattern.format(L=name), None, None))
    return out


def _twin_line_words():
    """The line words of every row of the four in-code twin tables, read from the module. The first
    table's rows hold the house too; the house words of the other two tables are taken off them."""
    houses = frozenset().union(*(house for house, _line, _side in ps._GENDER_FLIP_PLAIN_LINES),
                               *(row[0] for row in ps._M1CR_LINES))
    out = []
    for words, _side in ps._GENDER_FLIP_LINES + ps._P2_GENDER_FLIP_EXTRA:
        out.append(("_GENDER_FLIP_LINES/_P2_GENDER_FLIP_EXTRA", frozenset(words) - houses))
    for _house, line, _side in ps._GENDER_FLIP_PLAIN_LINES:
        out.append(("_GENDER_FLIP_PLAIN_LINES", frozenset(line)))
    for row in ps._M1CR_LINES:
        out.append(("_M1CR_LINES", frozenset(row[1])))
    return out


def _table_shape_problems(table):
    problems = []
    if not isinstance(table, tuple):
        problems.append("not a tuple: %s" % type(table).__name__)
    if len(table) != TABLE_SIZE:
        problems.append("%d entries, not %d" % (len(table), TABLE_SIZE))
    banned = _side_words() | {"unisex"}
    seen = set()
    for entry in table:
        if not (isinstance(entry, tuple) and len(entry) == 3):
            problems.append("not a (house, line, side) triple: %r" % (entry,))
            continue
        house, line, side = entry
        if not (isinstance(house, frozenset) and isinstance(line, frozenset)):
            problems.append("house and line must be frozensets: %r" % (entry,))
            continue
        if not house or not line:
            problems.append("an empty house or line: %r" % (entry,))
        for word in sorted(house | line, key=repr):
            if not (isinstance(word, str) and re.fullmatch(r"[a-z0-9]+", word)):
                problems.append("a word outside [a-z0-9]+: %r in %r" % (word, entry))
            elif word in banned:
                problems.append("a side word: %r in %r" % (word, entry))
        if side not in ("women", "unisex"):
            problems.append("side %r: %r" % (side, entry))
        if entry in seen:
            problems.append("a duplicate entry: %r" % (entry,))
        seen.add(entry)
    return problems


def _well_formed(table):
    """The (house, line, side) entries of frozensets; _table_shape_problems reports any other."""
    return [entry for entry in table if isinstance(entry, tuple) and len(entry) == 3
            and isinstance(entry[0], frozenset) and isinstance(entry[1], frozenset)]


def _identity_problems(table):
    """FIX1, FIX2: every entry keeps a line word the identity check reads: the code's own guard
    (_fem1_entry_read_words) on the entry's search "<house words> <line words> for Women" under the
    brand field "<house words>" (short, padding and generic words and the brand words removed)."""
    read_words = _api(READ_HELPER)
    problems = []
    for house, line, _side in _well_formed(table):
        house_text = " ".join(sorted(house))
        search = "%s %s for Women" % (house_text, " ".join(sorted(line)))
        if not read_words(ps.extract_variant_descriptor(search, CAT, house_text), line):
            problems.append("entry %s %s keeps no line word the identity check reads" % (sorted(house),
                                                                                       sorted(line)))
    return problems


def _check2_twin_table_problems(table):
    """(i) no entry's words hold the line words of a row of the four twin tables, whatever the house."""
    problems = []
    for where, line_words in _twin_line_words():
        if not line_words:
            problems.append("an empty line read from %s" % where)
            continue
        for house, line, _side in _well_formed(table):
            if line_words <= house | line:
                problems.append("entry %s %s holds the %s line %s" % (sorted(house), sorted(line), where,
                                                                         sorted(line_words)))
    return problems


def _check2_two_sided_problems(table):
    """(ii) for every two-sided line: no entry's line words are a subset of the line's words (the
    entry would lift a search naming the line), and no entry's words hold the line's words unless the
    pair is a listed exception."""
    problems, used = [], set()
    for house_name, line_name, words, verdict, _side, _reason in TWO_SIDED_LINES:
        if verdict != "two-sided":
            continue
        line_words = frozenset(words)
        for house, line, _s in _well_formed(table):
            if line <= line_words:
                problems.append("entry %s %s lifts a search naming %s %s" % (sorted(house), sorted(line),
                                                                             house_name, line_name))
            if line_words <= house | line:
                pair = (tuple(sorted(line)), line_name)
                if pair in CHECK2_EXCEPTIONS:
                    used.add(pair)
                else:
                    problems.append("entry %s %s holds the words of %s %s" % (sorted(house), sorted(line),
                                                                              house_name, line_name))
    for pair in sorted(set(CHECK2_EXCEPTIONS) - used):
        problems.append("an exception no entry needs: %r" % (pair,))
    return problems


# ---------------------------------------------------------------------------
# a. THE SWITCH READER (RED)
# ---------------------------------------------------------------------------

def test_red_a_switch_unset_is_off(monkeypatch):
    reader = _api(READER)
    monkeypatch.delenv(SWITCH, raising=False)
    assert reader() is False


@pytest.mark.parametrize("value", ON_SPELLINGS, ids=[_spelling_id(v) for v in ON_SPELLINGS])
def test_red_a_switch_on_spellings(monkeypatch, value):
    reader = _api(READER)
    monkeypatch.setenv(SWITCH, value)
    assert reader() is True, repr(value)


@pytest.mark.parametrize("value", OFF_SPELLINGS, ids=[_spelling_id(v) for v in OFF_SPELLINGS])
def test_red_a_switch_off_spellings(monkeypatch, value):
    reader = _api(READER)
    monkeypatch.setenv(SWITCH, value)
    assert reader() is False, repr(value)


def test_red_a_switch_read_per_call(monkeypatch):
    reader = _api(READER)
    monkeypatch.setenv(SWITCH, "true")
    assert reader() is True
    monkeypatch.setenv(SWITCH, "false")
    assert reader() is False
    monkeypatch.delenv(SWITCH)
    assert reader() is False
    monkeypatch.setenv(SWITCH, "on")
    assert reader() is True


# ---------------------------------------------------------------------------
# b. fold_words (RED) and the descriptor memo (PIN)
# ---------------------------------------------------------------------------

FOLD_WORDS_ROWS = [
    ("brief_example", "Maison Corvo Night Pilot EDP for Her 50ml",
     ("maison", "corvo", "night", "pilot", "edp", "for", "her", "50ml")),
    ("repeated_word", "Lirelle Rose Sonnet Rose Edition Rose 50ml",
     ("lirelle", "rose", "sonnet", "rose", "edition", "rose", "50ml")),
    ("after_a_bar", "Halden Ardent Stone EDT 100ml | Perfume for Her", ("halden", "ardent", "stone", "edt", "100ml")),
    ("plain_apostrophe", "Givenchy L'Interdit EDP", ("givenchy", "linterdit", "edp")),
    ("right_single_quote", "Givenchy L" + RSQ + "Interdit EDP", ("givenchy", "l", "interdit", "edp")),
    ("accents", "Lanc" + O_CIRC + "me Id" + O_CIRC + "le", ("lancome", "idole")),
    ("other_scripts", "Lirelle Rose " + ARABIC_PERFUME + " Sonnet " + CJK_WOMEN + " EDP",
     ("lirelle", "rose", "sonnet", "edp")),
]
LONG_TEXT = "Maison Corvo Night Pilot " + "word " * 120 + "for Her"
LONG_WORDS = ("maison", "corvo", "night", "pilot") + ("word",) * 97
MEMO_KEY = ["text", "category", "brand", "_gate_on", "_axes_on"]
NO_MEMO = ("descriptor_verdict", "_descriptor_selection_verdict", "_descriptor_axis_mismatch",
           "_vd_candidate_missing_query_axis", "_selection_match", "is_exact_match", "_backstop_identity_ok",
           "extract_variant_descriptor")


def test_red_b_fold_words_is_a_field_with_an_empty_default():
    fields = {field.name: field for field in dataclasses.fields(ps.VariantDescriptor)}
    assert "fold_words" in fields, "VariantDescriptor has no fold_words (INC-FEM1 is not built here)"
    assert fields["fold_words"].default == ()


@pytest.mark.parametrize("rid,text,words", FOLD_WORDS_ROWS, ids=[r[0] for r in FOLD_WORDS_ROWS])
def test_red_b_fold_words_keep_the_order_and_the_repeats(rid, text, words):
    descriptor = ps.extract_variant_descriptor(text, CAT, "")
    got = _fold_words(descriptor)
    assert isinstance(got, tuple), type(got)
    assert got == words, (rid, got)
    assert frozenset(got) == descriptor.fold_tokens, rid


def test_red_b_fold_words_stop_at_the_cap():
    assert len(LONG_TEXT) > ps._MATCH_INPUT_CAP
    descriptor = ps.extract_variant_descriptor(LONG_TEXT, CAT, MC)
    assert _fold_words(descriptor) == LONG_WORDS
    assert frozenset(LONG_WORDS) == descriptor.fold_tokens


def test_red_b_fold_words_of_every_text_of_this_file():
    """Every query and title of the verdict rows (with the row's brand and category): fold_words is
    the recomputed findall in order, and its set is fold_tokens."""
    wrong = []
    texts = {(text, row.brand, row.cat) for row in ALL_ROWS for text in (row.query, row.title)}
    texts.add((LONG_TEXT, MC, CAT))
    for text, brand, cat in sorted(texts):
        descriptor = ps.extract_variant_descriptor(text, cat, brand)
        got = _fold_words(descriptor)
        if tuple(got) != _ordered_words(text) or frozenset(got) != descriptor.fold_tokens:
            wrong.append(text)
    assert wrong == [], wrong


@pytest.mark.parametrize("value", [None, "true"], ids=["off", "on"])
def test_pin_b_descriptor_memo_key_unchanged(monkeypatch, value):
    """The memo key test_inc_m1b_match_fold.py pins, with the switch off and on: no memo above the
    verdict functions (nor on the lift or the switch reader, once they exist), and one memo entry
    serves both sides of a flip (the switch is no part of the key)."""
    _switch(monkeypatch, value)
    wrapped = getattr(ps._extract_variant_descriptor_cached, "__wrapped__", None)
    assert wrapped is not None
    assert list(inspect.signature(wrapped).parameters) == MEMO_KEY
    for name in NO_MEMO + (LIFT, READER):
        fn = getattr(ps, name, None)
        assert fn is not None or name in (LIFT, READER), name
        assert not hasattr(fn, "cache_info") and not hasattr(fn, "__wrapped__"), name
    first = ps.extract_variant_descriptor(C_FOR_HER, CAT, MC)
    _switch(monkeypatch, None if value else "true")
    assert ps.extract_variant_descriptor(C_FOR_HER, CAT, MC) is first


# ---------------------------------------------------------------------------
# c. F1, the brand field filled
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("row", C_RED, ids=_ids(C_RED))
def test_red_c_f1_accepts(monkeypatch, row):
    _check(monkeypatch, row)


@pytest.mark.parametrize("row", C_PIN, ids=_ids(C_PIN))
def test_pin_c_f1_keeps_mains_verdict(monkeypatch, row):
    _check(monkeypatch, row)


# ---------------------------------------------------------------------------
# d. F1, the brand field empty (ruling ORCH-FEM1-A)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("row", D_RED, ids=_ids(D_RED))
def test_red_d_brand_field_filled_or_f2(monkeypatch, row):
    _check(monkeypatch, row)


@pytest.mark.parametrize("row", D_PIN, ids=_ids(D_PIN))
def test_pin_d_empty_brand_field_no_f1(monkeypatch, row):
    _check(monkeypatch, row)


# ---------------------------------------------------------------------------
# e. F2
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("row", E_RED, ids=_ids(E_RED))
def test_red_e_f2_accepts(monkeypatch, row):
    _check(monkeypatch, row)


@pytest.mark.parametrize("row", E_PIN, ids=_ids(E_PIN))
def test_pin_e_f2_keeps_mains_verdict(monkeypatch, row):
    _check(monkeypatch, row)


# ---------------------------------------------------------------------------
# f. TWIN LINES (PIN)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("row", F_ROWS, ids=_ids(F_ROWS))
def test_pin_f_twin_line_row(monkeypatch, row):
    _check(monkeypatch, row)


@pytest.mark.parametrize("state", list(TWIN_STATES))
def test_pin_f_twin_lines_get_neither_lift_whatever_their_switches(monkeypatch, state):
    _mix(monkeypatch, TWIN_STATES[state])
    _switch(monkeypatch, "true")
    accepted = [row.rid for row in TWIN_LOOP_ROWS if _verdict(row)]
    assert accepted == [], (state, accepted)


# ---------------------------------------------------------------------------
# g. NEVER LIFTED (PIN)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("row", G_ROWS, ids=_ids(G_ROWS))
def test_pin_g_never_lifted(monkeypatch, row):
    _check(monkeypatch, row)


AXES_OFF_RIDS = ("h3e_unisex_gents", "g_title_him_alone_table_line")


@pytest.mark.parametrize("rid", AXES_OFF_RIDS)
def test_pin_g_men_alone_title_refused_with_the_axes_off(monkeypatch, rid):
    """With ENABLE_VARIANT_DESCRIPTOR_AXES unset a title whose only men word is a pronoun is no gender
    contradiction, so only the lift's own men-alone check keeps it refused (the prod-axes mix)."""
    _mix(monkeypatch, MIXES["prod-axes"])
    _switch(monkeypatch, "true")
    assert _verdict(ROW[rid]) is False, rid


@pytest.mark.parametrize("variant", ["mens", "side_free"])
def test_pin_g_mens_and_side_free_text_unchanged_over_the_catalogue(monkeypatch, variant):
    changed = []
    for row in _catalogue(variant):
        _switch(monkeypatch, None)
        off = _verdict(row)
        _switch(monkeypatch, "true")
        if _verdict(row) is not off:
            changed.append(row.rid)
    assert changed == [], changed


# ---------------------------------------------------------------------------
# The paths into the verdict: EXACT, the strict axis check, the cache write; SELECTION asks the
# lift only where the asymmetry refuses; BACKSTOP never asks it.
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("row", PATH_RED, ids=_ids(PATH_RED))
def test_red_paths_exact_axis_cache_accept(monkeypatch, row):
    _check(monkeypatch, row)


@pytest.mark.parametrize("row", PATH_PIN, ids=_ids(PATH_PIN))
def test_pin_paths_exact_axis_cache_keep_mains_verdict(monkeypatch, row):
    _check(monkeypatch, row)


def test_red_paths_descriptor_verdict_names_no_axis(monkeypatch):
    with _table_as(INV):
        q = ps.extract_variant_descriptor(L_Q, CAT, "Lirelle")
        c = ps.extract_variant_descriptor("Lirelle Rose Sonnet EDP 50ml", CAT, "Lirelle")
        _switch(monkeypatch, None)
        off = ps.descriptor_verdict(q, c, CAT, ps.DESCRIPTOR_MODE_SELECTION)
        assert (off.match, off.axis) == (False, "gender")
        _switch(monkeypatch, "true")
        on = ps.descriptor_verdict(q, c, CAT, ps.DESCRIPTOR_MODE_SELECTION)
        assert (on.match, on.axis) == (True, None)


def _sel_plain(query, title, brand="Lirelle"):
    return bool(ps._selection_match(query, title, CAT, candidate_brand=brand))


def test_red_paths_selection_asks_the_lift_only_where_the_asymmetry_refuses(monkeypatch):
    asked = []

    def _lift(q, c, cat):
        asked.append(cat)
        return False

    monkeypatch.setattr(ps, LIFT, _lift, raising=False)
    _switch(monkeypatch, "true")
    with _table_as(INV):
        assert _sel_plain("Lirelle Rose Sonnet for Men", "Lirelle Rose Sonnet EDP 50ml") is True
        assert _sel_plain(L_Q, "Lirelle Rose Sonnet for Women EDP 50ml") is True
        assert _sel_plain(L_Q, "Lirelle Rose Sonnet pour Homme EDT") is False
        assert _sel_plain("Lirelle Rose Sonnet", "Lirelle Rose Sonnet EDP 50ml") is True
        assert asked == [], asked
        assert _sel_plain(L_Q, "Lirelle Rose Sonnet EDP 50ml") is False
        assert asked and set(asked) == {CAT}, asked


BACKSTOP_RIDS = ("h1d_incident_for_her", "h4a_women_sideless", "h3a_unisex_sideless", "h7a_twin_eros_forwomen",
                 "e_real_women_line_sideless")


def test_pin_paths_backstop_never_asks_the_lift(monkeypatch):
    asked = []

    def _lift(q, c, cat):
        asked.append(cat)
        return True

    monkeypatch.setattr(ps, LIFT, _lift, raising=False)
    seen = {}
    for value in (None, "true"):
        _switch(monkeypatch, value)
        for rid in BACKSTOP_RIDS:
            row = ROW[rid]
            with _table_as(row.table):
                q = ps.extract_variant_descriptor(row.query, row.cat, "")
                c = ps.extract_variant_descriptor(row.title, row.cat, "")
                verdict = ps.descriptor_verdict(q, c, row.cat, ps.DESCRIPTOR_MODE_BACKSTOP)
                seen.setdefault(rid, []).append((
                    ps.backstop_identity_verdict(row.query, row.title, row.cat, brand=row.brand),
                    ps._backstop_identity_ok(row.query, row.title, row.cat),
                    verdict.match, verdict.axis))
    assert asked == [], asked
    changed = [rid for rid, (off, on) in seen.items() if off != on]
    assert changed == [], changed


def test_pin_paths_the_asymmetry_itself_is_unchanged(monkeypatch):
    """The lift stands the refusal down beside the asymmetry; the asymmetry still answers as today."""
    _switch(monkeypatch, "true")
    with _table_as(INV):
        q = ps.extract_variant_descriptor(L_Q, CAT, "Lirelle")
        c = ps.extract_variant_descriptor("Lirelle Rose Sonnet EDP 50ml", CAT, "Lirelle")
        assert ps._vd_feminine_query_unconfirmed(q, c) is True
        assert ps._feminine_query_unconfirmed(L_Q, "Lirelle Rose Sonnet EDP 50ml") is True


# ---------------------------------------------------------------------------
# h. THE TABLE (RED: absent at main) and check (2)
# ---------------------------------------------------------------------------

def test_red_h_table_shape_words_sides():
    table = _api(TABLE)
    assert _table_shape_problems(table) == []


def test_red_h_every_entry_keeps_a_line_word_the_identity_check_reads():
    table = _api(TABLE)
    assert _identity_problems(table) == []


def test_red_h_check2_no_entry_holds_a_twin_table_line():
    table = _api(TABLE)
    assert _check2_twin_table_problems(table) == []


def test_red_h_check2_two_sided_lines():
    table = _api(TABLE)
    assert _check2_two_sided_problems(table) == []


def test_pin_h_two_sided_lines_list():
    """The list itself: sixteen lines, fifteen two-sided; Flowerbomb one-sided (women) with its reason;
    the line words are the fold of the line; one listed exception with its reason."""
    assert len(TWO_SIDED_LINES) == 16
    assert len({(house, line) for house, line, *_rest in TWO_SIDED_LINES}) == 16
    one_sided = [(house, line, side, reason) for house, line, _w, verdict, side, reason in TWO_SIDED_LINES
                 if verdict != "two-sided"]
    assert one_sided == [("Viktor & Rolf", "Flowerbomb", "women", "the house's men's line has another name")]
    for _house, line, words, verdict, side, reason in TWO_SIDED_LINES:
        assert tuple(re.findall(r"[a-z0-9]+", ps._fold_identity(line))) == words, line
        if verdict == "two-sided":
            assert (side, reason) == ("", ""), line
    assert CHECK2_EXCEPTIONS == {
        (("black", "opium"), "Opium"): (
            "Black Opium is a women's line with no men's bottle; a men's Opium bottle lacks 'black', which "
            "the identity check requires"),
    }


# ---------------------------------------------------------------------------
# i. SWITCH OFF (PIN): main's verdict under each of the twelve mixes; off reads nothing but the switch
# ---------------------------------------------------------------------------

OFF_VALUES = [None, "false"]
OFF_IDS = ["unset", "false"]


def test_pin_i_rows_and_golden_are_well_formed():
    assert len(ROW) == len(ALL_ROWS)
    assert sorted(GOLDEN) == sorted(ROW)
    for row in ALL_ROWS:
        bits = GOLDEN[row.rid]
        assert len(bits) == len(MIX_NAMES) and set(bits) <= {"0", "1"}, row.rid
        assert (bits[0] == "1") is row.main, row.rid
        assert not (row.main and not row.on), row.rid  # the switch never refuses what main accepts
        assert row.cat in ("fragrances", "skincare", "makeup", "haircare", "fashion"), row.rid
    assert [row.rid for row in F_ROWS + G_ROWS if row.main != row.on] == []  # PIN families


@pytest.mark.parametrize("value", OFF_VALUES, ids=OFF_IDS)
@pytest.mark.parametrize("mix", MIX_NAMES)
def test_pin_i_switch_off_is_mains_verdict(monkeypatch, mix, value):
    column = MIX_NAMES.index(mix)
    _mix(monkeypatch, MIXES[mix])
    _switch(monkeypatch, value)
    wrong = [row.rid for row in ALL_ROWS if _verdict(row) is not (GOLDEN[row.rid][column] == "1")]
    assert wrong == [], (mix, wrong)


@pytest.mark.parametrize("value", OFF_VALUES, ids=OFF_IDS)
def test_pin_i_switch_off_reads_nothing_but_the_switch(monkeypatch, value):
    """A RECORDER in place of the table and the three helpers: any read is recorded and raises. With
    the switch off no exception, nothing recorded, main's verdicts under every mix."""
    touched = []
    _install_recorder(monkeypatch, touched)
    wrong = []
    for column, mix in enumerate(MIX_NAMES):
        _mix(monkeypatch, MIXES[mix])
        _switch(monkeypatch, value)
        wrong += [(mix, row.rid) for row in ALL_ROWS
                  if _verdict(row, own_table=False) is not (GOLDEN[row.rid][column] == "1")]
    assert touched == [], touched
    assert wrong == [], wrong


# ---------------------------------------------------------------------------
# j. FAULT = REFUSAL (PIN): the switch on, one helper raising
# ---------------------------------------------------------------------------

FAULTS = [
    (TABLE, "h4a_women_sideless"),
    (TABLE, "e_real_women_line_sideless"),
    ("_fem1_names_twin_line", "h1d_incident_for_her"),
    ("_fem1_names_twin_line", "h4a_women_sideless"),
    ("_fem1_for_her_at_line", "h1d_incident_for_her"),
    ("_fem1_line_words", "h1d_incident_for_her"),
    (READ_HELPER, "h4a_women_sideless"),
]


@pytest.mark.parametrize("name,rid", FAULTS, ids=["%s-%s" % (n.strip("_"), r) for n, r in FAULTS])
def test_pin_j_a_fault_is_a_refusal(monkeypatch, name, rid):
    row = ROW[rid]
    touched = []
    _switch(monkeypatch, "true")
    if name == TABLE:
        monkeypatch.setattr(ps, TABLE, _raising_table(touched), raising=False)
        assert _verdict(row, own_table=False) is False, rid
    else:
        monkeypatch.setattr(ps, name, _raiser(name, touched), raising=False)
        assert _verdict(row) is False, rid
