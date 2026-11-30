"""INC-M1d2 GUARD NARROWING (ENABLE_MATCH_BASE_GUARDS, default OFF, read per call): the RED file.

Spec INC_M1d2_SPEC.md section 3 (S101 data lane), relay ruling ORCH-M1D2-A. With the switch ON,
INC-M1d's two base guards (tests/test_inc_m1d_base_guards.py) refuse right pairs that the base
accepts. INC-M1d2 makes them refuse LESS, never more:
  G3, Le-named lines: FX4-1 (ii) reads "le" and "parfum" as Le Parfum with no word order, so
      "Le Labo Santal 33" | "Le Labo Santal 33 Eau de Parfum 50ml" is refused (MAJOR-1).
  G3, cologne-native lines: FX4-1 (iv) refuses every label-less query against an "Eau de
      Cologne" or "EDC" title, the native colognes too ("Acqua di Parma Colonia").
  G1, the house's own brand-field spellings: a unicode hyphen, "St", one typo, or one group
      word ("Yves", "Paris") on a title that names the house (m1).

Row classes:
  test_red_*    RED: the switch ON ("true"), the wanted ACCEPT of a right pair that the base
                accepts. At main cb995c65 INC-M1d refuses each, so each fails on an
                AssertionError only.
  test_pin_*    PIN: green at cb995c65 and after INC-M1d2 (but for FIX1's two spelling pins
                below). The three pins the ruling requires are table checks over every row of
                TABLE (RED, FIX1, PB, SUB, the INC-M1d D1 and D3 pairs, MA, BR, MULTI and the
                limits):
                  (a) test_pin_a_switch_off_identity: with the switch OFF (eight spellings)
                      every verdict is today's;
                  (b) test_pin_b_refusals_subset_of_inc_m1d: with the switch ON every pair
                      refused is a pair INC-M1d refuses (the recorded m1d_on column);
                  (c) test_pin_c_no_accept_beyond_switch_off: every accept with the switch ON
                      is an accept with the switch OFF.
  test_limit_*  the six stated limits L-2 to L-7: strict xfail, raises=AssertionError.
  FIX1 (ruling ORCH-M1D2-B, after the second adversary): test_red_cologne_native_ascii_apostrophe
                fails before FIX1 only; test_pin_cologne_native_other_spellings passes before
                FIX1 and after it. At cb995c65 INC-M1d refuses all three rows.
Every RED and PIN row runs in both ENABLE_LISTING_MATCH_GUARD cells (unset, "true"; it is ON in
production). An autouse fixture deletes every ENABLE_* name and WARMER_CONTEXT and clears the
descriptor memo before and after each test (monkeypatch restores the environment), so
ENABLE_MATCH_FOLD is unset and ENABLE_EXACT_PRICE_GATE keeps its default.

Sources (each row names one). READ p02 / p03: the INC-M1d adversary's saved verdicts at the
INC-M1d head (its price_service.py equals cb995c65's). READ walk: its saved stored-set walk.
INC-M1d file: rows copied from tests/test_inc_m1d_base_guards.py with their test ids (that module
is not imported). INFERRED_BASE_IDS: rows whose base verdict is reasoned, not measured; a small
probe confirms them before the RED run.

Pin gaps (the second adversary's m4; stated, ruling ORCH-M1D2-B): twelve mutants survive this
file and the INC-M1d file. B06 moves G1's first reads (the brand fold, the group test) before
the switch read: no verdict changes, but OFF runs them, and the call recorder spies neither
normalize_words nor _fold_identity. B11 (two substitutions as one typo), B14 and B15 (a
four-letter form or brand word), B16 (two missing words), B17 (the one-word rule for any word
count), B18 and B19 (the title read narrow, or by any one form word), B30 (the cologne list
read from the title), B35 (word order read uncapped: it differs only above 512 characters) and
B37 (the side whose "le" stands apart drops "parfum") change bounds of the narrowing that no
row pins. B44: since the wide brand read, P-HYPH no longer pins the INC-M1d adversary's A06
(the hyphen split of _m1d_words, still live on the query side).

Contract for the build (spec section 2): the guard entry points stay
_m1d_brand_names_other_house and _m1d_concentration_phrase_differs, each reading the switch
first; every new helper is named _m1d2_* (the call recorder spies each such callable). Pure
ASCII, LF, hermetic: no network, no .env value, no credential. A hermetic count is not the
production proof.
"""

from __future__ import annotations

import os

import pytest

from app.services import price_service as ps

SWITCH = "ENABLE_MATCH_BASE_GUARDS"
LMG = "ENABLE_LISTING_MATCH_GUARD"
FOLD = "ENABLE_MATCH_FOLD"
EXACT_GATE = "ENABLE_EXACT_PRICE_GATE"
SWITCH_ON = "true"
ON_SPELLINGS = ("true", "TRUE", " True ", "1", "yes", " Yes ", "on", " ON ")
OFF_SPELLINGS = (None, "false", "FALSE", " Off ", "0", "", "no", "garbage")
REC_OFF_SPELLINGS = (None, "false", " Off ")
REC_OFF_IDS = ("unset", "false", "padded_off")
LMG_CELLS = (None, "true")
LMG_IDS = ("lmg_unset", "lmg_true")
CAT = "fragrances"
PDP = "https://shop.example.bh/products/item-1"
PARK_URL = "https://gcc-shop.example.ae/products/item-9"
CONSUMER_KEYS = ("should_cache_price", "select_best", "park_conv")
# The unicode hyphen family of price_service._UNICODE_HYPHENS, written with chr() (ASCII file).
HY, NBH, NDASH = chr(0x2010), chr(0x2011), chr(0x2013)
RSQ = chr(0x2019)  # RIGHT SINGLE QUOTATION MARK, the typographic apostrophe
J = "Jean Paul Gaultier"
Y = "Yves Saint Laurent"
LVEB = "Lancome La Vie Est Belle EDP"
LVEB_TITLE = "Lancome La Vie Est Belle EDP 100ml"
ADGP = "Giorgio Armani Acqua di Gio Profumo"
ADGP_TITLE = "Giorgio Armani Acqua di Gio Profumo 75ml"


# ---------------------------------------------------------------- environment and seams


def need(name):
    """The price_service attribute `name`, reached through an assert: a missing helper fails
    its row on an AssertionError, never on an AttributeError."""
    value = getattr(ps, name, None)
    assert value is not None, "price_service.%s is missing" % name
    return value


def _clear_memo():
    """The descriptor memo (price_service._extract_variant_descriptor_cached) is cleared at
    every environment change, so no verdict computed in another cell is reused."""
    memo = getattr(ps, "_extract_variant_descriptor_cached", None)
    clear = getattr(memo, "cache_clear", None)
    if callable(clear):
        clear()


def _env(monkeypatch, **flags):
    """Delete every ENABLE_* name and WARMER_CONTEXT, then set the given flags (None = unset)."""
    for name in list(os.environ):
        if name.startswith("ENABLE_") or name == "WARMER_CONTEXT":
            monkeypatch.delenv(name, raising=False)
    for name, value in flags.items():
        if value is not None:
            monkeypatch.setenv(name, value)
    _clear_memo()


@pytest.fixture(autouse=True)
def _every_enable_name_deleted(monkeypatch):
    """Every row starts with every ENABLE_* name and WARMER_CONTEXT deleted and the memo clear."""
    _env(monkeypatch)
    yield
    _clear_memo()


def _cell(monkeypatch, lmg, switch):
    """One cell: ENABLE_LISTING_MATCH_GUARD and the switch as given; ENABLE_MATCH_FOLD unset and
    the exact gate default; every other ENABLE_* deleted."""
    _env(monkeypatch, **{LMG: lmg, SWITCH: switch})
    assert os.environ.get(FOLD) is None and os.environ.get(EXACT_GATE) is None


def _cell_id(lmg, switch):
    return "%s=%r %s=%r" % (LMG, lmg, SWITCH, switch)


def _sel(query, title, brand="", category=CAT):
    """_selection_match with the listing's brand passed as the candidate brand."""
    return bool(need("_selection_match")(query, title, category, candidate_brand=brand))


def _price(title, brand=""):
    """The walk's local BHD price dict; the listing's brand rides price["brand"]."""
    price = {"amount": 50.0, "currency": "BHD", "source_method": "local_bhd",
             "title": title, "url": PDP, "retailer": "shop.example.bh"}
    if brand:
        price["brand"] = brand
    return price


def _park_conv(query, title, brand=""):
    """The converted terminal park: select_best over p2_filter_marketplace_rows of ONE
    converted row (the listing's brand rides row["brand"])."""
    row = {"amount": 30.0, "currency": "BHD", "source_method": "converted_usd", "title": title,
           "url": PARK_URL, "retailer": "gcc-shop.example.ae", "in_stock": True}
    if brand:
        row["brand"] = brand
    rows = need("p2_filter_marketplace_rows")([row])
    return need("select_best")(rows, query, CAT) is not None


def _consumers(query, title, brand=""):
    """The three consumers that read the brand from the price dict or the row."""
    return {
        "should_cache_price": bool(need("should_cache_price")(query, _price(title, brand), CAT)),
        "select_best": need("select_best")([_price(title, brand)], query, CAT) is not None,
        "park_conv": _park_conv(query, title, brand),
    }


# ---------------------------------------------------------------- RED rows: (rid, query, title, brand, source)
# Each is a right pair: accepted with the switch OFF, refused by INC-M1d with it ON.

RED_LE_ROWS = (
    ("le01_le_labo_santal_33_noconc", "Le Labo Santal 33", "Le Labo Santal 33 Eau de Parfum 50ml", "", "READ p02 g3r02"),
    ("le02_le_labo_santal_33_edp", "Le Labo Santal 33 EDP", "Le Labo Santal 33 Eau de Parfum 100ml", "", "READ p02 g3r01"),
    ("le03_le_labo_santal_33_spelled_query", "Le Labo Santal 33 Eau de Parfum", "Le Labo Santal 33 EDP 100ml", "", "READ p02 g3r03"),
    ("le04_le_labo_another_13_edp", "Le Labo Another 13 EDP", "Le Labo Another 13 Eau de Parfum 100ml", "", "READ p02 g3r04"),
    ("le05_le_labo_rose_31_noconc", "Le Labo Rose 31", "Le Labo Rose 31 Eau de Parfum 100ml", "", "READ p02 g3r05"),
    ("le06_le_gemme_tygar_noconc", "Bvlgari Le Gemme Tygar", "Bvlgari Le Gemme Tygar Eau de Parfum 125ml", "", "READ p02 g3r07"),
    ("le07_le_gemme_tygar_edp", "Bvlgari Le Gemme Tygar EDP", "Bvlgari Le Gemme Tygar Eau de Parfum 125ml", "", "READ p02 g3r08"),
    ("le08_le_gemme_orom_spelled_query", "Bvlgari Le Gemme Orom Eau de Parfum", "Bvlgari Le Gemme Orom EDP 100ml", "", "READ p03 g3_le"),
    ("le09_le_beau_paradise_garden_edp", J + " Le Beau Paradise Garden EDP", J + " Le Beau Paradise Garden Eau de Parfum 125ml", "", "READ p02 g3r09"),
    ("le10_chanel_le_lion_edp", "Chanel Le Lion EDP", "Chanel Le Lion de Chanel Eau de Parfum 75ml", "", "READ p02 g3r11"),
    ("le11_le_petit_robe_noire_noconc", "Guerlain Le Petit Robe Noire", "Guerlain Le Petit Robe Noire Eau de Parfum 100ml", "", "READ p03 g3_le"),
    ("le12_le_male_elixir_absolu_edp", J + " Le Male Elixir Absolu EDP", J + " Le Male Elixir Absolu Eau de Parfum 100ml", "", "READ p03 g3_le"),
    ("le13_le_male_noconc_eau_de_parfum_100", J + " Le Male", J + " Le Male Eau de Parfum 100ml", "", "READ walk concflank (right lost)"),
    ("le14_le_male_noconc_eau_de_parfum", J + " Le Male", J + " Le Male Eau de Parfum", "", "READ walk concflank (right lost)"),
    ("le15_le_male_100_eau_de_parfum_100", J + " Le Male 100ml", J + " Le Male Eau de Parfum 100ml", "", "READ walk concflank (right lost)"),
)

RED_EDC_ROWS = (
    ("edc01_colonia_eau_de_cologne", "Acqua di Parma Colonia", "Acqua di Parma Colonia Eau de Cologne 100ml", "", "READ p02 g3r12"),
    ("edc02_colonia_edc", "Acqua di Parma Colonia", "Acqua di Parma Colonia EDC 100ml", "", "READ p03 g3_edc"),
    ("edc03_colonia_essenza", "Acqua di Parma Colonia Essenza", "Acqua di Parma Colonia Essenza Eau de Cologne 100ml", "", "READ p02 g3r13"),
    ("edc04_colonia_intensa_edc", "Acqua di Parma Colonia Intensa", "Acqua di Parma Colonia Intensa EDC", "", "READ p03 g3_edc"),
    ("edc05_colonia_pura", "Acqua di Parma Colonia Pura", "Acqua di Parma Colonia Pura Eau de Cologne", "", "READ p03 g3_edc"),
    ("edc06_4711_original", "4711 Original", "4711 Original Eau de Cologne 100ml", "", "READ p02 g3r14"),
    ("edc07_4711_original_edc", "4711 Original", "4711 Original EDC", "", "READ p03 g3_edc"),
    ("edc08_roger_gallet_bois_d_orange", "Roger Gallet Bois d Orange", "Roger Gallet Bois d Orange Eau de Cologne 100ml", "", "READ p03 g3_edc"),
    ("edc09_hermes_orange_verte", "Hermes Eau d Orange Verte", "Hermes Eau d Orange Verte Eau de Cologne 100ml", "", "READ p02 g3r27"),
    ("edc10_hermes_rhubarbe_ecarlate_edc", "Hermes Eau de Rhubarbe Ecarlate", "Hermes Eau de Rhubarbe Ecarlate EDC 100ml", "", "READ p03 g3_edc"),
    ("edc11_jo_malone_lime_basil_mandarin", "Jo Malone Lime Basil Mandarin", "Jo Malone Lime Basil Mandarin Eau de Cologne 100ml", "", "READ p03 g3_edc"),
    ("edc12_jo_malone_wood_sage_sea_salt", "Jo Malone Wood Sage Sea Salt", "Jo Malone Wood Sage Sea Salt Eau de Cologne 100ml", "", "READ p02 g3r15"),
    ("edc13_guerlain_imperiale", "Guerlain Imperiale", "Guerlain Imperiale Eau de Cologne 100ml", "", "READ p03 g3_edc"),
    ("edc14_atelier_cologne_orange_sanguine_edc", "Atelier Cologne Orange Sanguine", "Atelier Cologne Orange Sanguine EDC 100ml", "", "READ p03 g3_edc"),
    ("edc15_atelier_cologne_cologne_word_query", "Atelier Cologne Orange Sanguine Cologne", "Atelier Cologne Orange Sanguine Eau de Cologne 100ml", "", "READ p03 g3_edc"),
)

RED_G1_ROWS = (
    ("g1_u01_unicode_hyphen_u2010", Y + " Libre EDP", Y + " Libre EDP 90ml", "Yves Saint" + HY + "Laurent", "READ p02 g1r01"),
    ("g1_u02_non_breaking_hyphen_u2011", Y + " Libre EDP", Y + " Libre EDP 90ml", "Yves Saint" + NBH + "Laurent", "READ p02 g1r02"),
    ("g1_u03_en_dash_u2013", Y + " Libre EDP", Y + " Libre EDP 90ml", "Yves Saint" + NDASH + "Laurent", "READ p02 g1r03"),
    ("g1_s01_yves_st_laurent", Y + " Libre EDP", Y + " Libre EDP 100ml", "Yves St Laurent", "READ p03 g1_ysl"),
    ("g1_s02_yves_st_dot_laurent", Y + " Libre EDP", Y + " Libre EDP 90ml", "Yves St. Laurent", "READ p02 g1r06"),
    ("g1_s03_st_laurent", Y + " Libre EDP", Y + " Libre EDP 90ml", "St Laurent", "READ p02 g1r05"),
    ("g1_t01_typo_lauren_deletion", Y + " Libre EDP", Y + " Libre EDP 90ml", "Yves Saint Lauren", "READ p02 g1r07"),
    ("g1_t02_typo_laurant_substitution", Y + " Libre EDP", Y + " Libre EDP 90ml", "Yves Saint Laurant", "INFERRED base (the t01 shape)"),
    ("g1_t03_typo_armnai_swap", ADGP, ADGP_TITLE, "Giorgio Armnai", "INFERRED base (the o04 shape)"),
    ("g1_o01_one_word_yves", Y + " Libre EDP", Y + " Libre EDP 100ml", "Yves", "READ p03 g1_ysl"),
    ("g1_o02_one_word_saint", Y + " Libre EDP", Y + " Libre EDP 100ml", "Saint", "READ p03 g1_ysl"),
    ("g1_o03_one_word_christian", "Dior Sauvage EDP", "Dior Sauvage EDP 100ml", "Christian", "READ p02 g1r11"),
    ("g1_o04_one_word_giorgio", ADGP, ADGP_TITLE, "Giorgio", "READ p02 g1r15"),
    ("g1_o05_one_word_paris", LVEB, LVEB_TITLE, "Paris", "READ p03 g1_lancome"),
    ("g1_o06_one_word_gianni", "Versace Eros EDT", "Versace Eros EDT 100ml", "Gianni", "READ p02 g1r18"),
)

# FIX1 (ruling ORCH-M1D2-B, the second adversary's MAJOR-1): the listed line Hermes Eau d'Orange
# Verte in its ordinary spelling, an ASCII apostrophe. _fold_identity drops an ASCII apostrophe
# between letters ("d'orange" reads "dorange"), so before FIX1 such a query named no listed line.
RED_EDC_APOSTROPHE_ROWS = (
    ("edc16_hermes_orange_verte_ascii_apostrophe", "Hermes Eau d'Orange Verte", "Hermes Eau d'Orange Verte Eau de Cologne 100ml", "", "READ second adversary ed00a"),
)
# The line's two other spellings, read as listed before FIX1 and after it (pins).
PIN_EDC_SPELLING_ROWS = (
    ("edc17_hermes_orange_verte_typographic_apostrophe", "Hermes Eau d" + RSQ + "Orange Verte", "Hermes Eau d" + RSQ + "Orange Verte Eau de Cologne 100ml", "", "READ second adversary ed02a"),
    ("edc18_hermes_orange_verte_space_edc_title", "Hermes Eau d Orange Verte", "Hermes Eau d Orange Verte EDC 100ml", "", "READ second adversary ed03b"),
)

RED_ROWS = RED_LE_ROWS + RED_EDC_ROWS + RED_G1_ROWS
_RED_BY_ID = {r[0]: r for r in RED_ROWS}
# RC: one row per class through the three consumers (spec section 3).
RC_ROWS = tuple(_RED_BY_ID[rid] for rid in (
    "le01_le_labo_santal_33_noconc", "edc01_colonia_eau_de_cologne", "g1_o05_one_word_paris"))


# ---------------------------------------------------------------- PIN rows: stay refused with the switch ON
# PB-G3 and PB-G1: the base accepts each pair, INC-M1d's guard refuses it, and so must INC-M1d2's.

PB_G3_ROWS = (
    ("pb_g3_aventus_eau_de_cologne_flanker", "Creed Aventus", "Creed Aventus Eau de Cologne 100ml", "", "READ p02 g3w03"),
    ("pb_g3_azzaro_wanted_le_parfum", "Azzaro Wanted EDT", "Azzaro Wanted Le Parfum EDT 100ml", "", "READ p02 g3w05"),
    ("pb_g3_y_le_parfum_spelled_edp", Y + " Y EDP", Y + " Y Le Parfum Eau de Parfum 100ml", "", "READ p02 g3w08"),
    ("pb_g3_le_male_le_parfum_spelled_edp_100", J + " Le Male", J + " Le Male Le Parfum Eau de Parfum 100ml", "", "READ walk concflank cf:1704"),
    ("pb_g3_le_male_le_parfum_spelled_edp", J + " Le Male", J + " Le Male Le Parfum Eau de Parfum", "", "READ walk concflank cf:1705"),
    ("pb_g3_colonia_eau_fraiche_edc", "Acqua di Parma Colonia", "Acqua di Parma Colonia Eau Fraiche Eau de Cologne 100ml", "", "INFERRED base: two phrases, not cologne alone"),
    ("pb_g3_fico_di_amalfi_edc", "Acqua di Parma Fico di Amalfi", "Acqua di Parma Fico di Amalfi Eau de Cologne 100ml", "", "INFERRED base: a line entry is not the house"),
)

PB_G1_ROWS = (
    ("pb_g1_yves_saint_hyphen_rocher", Y + " Libre EDP", "Libre EDP 90ml", "Yves Saint" + HY + "Rocher", "READ p02 g1w11"),
    ("pb_g1_saint_laurentia_two_edits", "YSL Libre EDP", "Libre EDP 90ml", "Saint Laurentia", "READ p02 g1w13"),
    ("pb_g1_christian_houseless_title", "Dior Sauvage EDP 100ml", "Sauvage EDP 100ml", "Christian", "READ walk p2 brand_a3 (truth unclear)"),
    ("pb_g1_paris_houseless_title", LVEB, "La Vie Est Belle EDP 100ml", "Paris", "READ walk p2 brand_a3 (truth unclear)"),
    ("pb_g1_paris_with_paris_title", LVEB, "Paris La Vie Est Belle EDP 100ml", "Paris", "INFERRED base: the d1_s09 shape"),
    ("pb_g1_christian_paris_house_title", LVEB, LVEB_TITLE, "Christian Paris", "INFERRED base: two group words, not one"),
)

# P-SUB: P equal, P' different (spec 2a): today's G3 accepts it, so INC-M1d2 must too.
SUB_ROWS = (
    ("sub_le_labo_le_parfum_spelled_both", "Le Labo Santal 33 Eau de Parfum", "Le Labo Santal 33 Le Parfum Eau de Parfum 50ml", "", "INFERRED base; synthetic subset row"),
)

# P-MULTI (the adversary's A23 survivor): the brand shares words with two groups; G1 must read both.
MULTI_ROWS = (
    ("multi_christian_paris_houseless_title", LVEB, "La Vie Est Belle EDP 100ml", "Christian Paris", "READ adversary p05"),
    ("multi_yves_paris_houseless_title", LVEB, "La Vie Est Belle EDP 100ml", "Yves Paris", "READ adversary p05"),
)

# P-HYPH (the INC-M1d adversary's A06 survivor): the ASCII hyphen read as a space. Since
# INC-M1d2 reads the brand wide (_m1d2_wide_words), this row no longer pins A06: the hyphen
# split of _m1d_words still runs on the query side, and no row pins it there (the second
# adversary's B44; stated, ruling ORCH-M1D2-B).
HYPH_ROWS = (
    ("hyph_yves_saint_dash_laurent", Y + " Libre EDP", Y + " Libre EDP 90ml", "Yves Saint-Laurent", "READ p02 g1r04"),
)


# ---------------------------------------------------------------- the INC-M1d pairs (copied, not imported)
# tests/test_inc_m1d_base_guards.py D1_ROWS (rid, query, title, brand): READ there, refused with
# the switch ON, accepted with it OFF. Its line and typed-size columns are not needed here.
D1_ROWS = (
    ("d1_s01_christian_lacroix_sauvage_100", "Dior Sauvage EDP 100ml", "Sauvage EDP 100ml", "Christian Lacroix"),  # probeset2 brand_a3 i=435
    ("d1_s02_christian_siriano_sauvage_100", "Dior Sauvage EDP 100ml", "Sauvage EDP 100ml", "Christian Siriano"),  # probeset2 brand_a3 i=436
    ("d1_s03_christian_louboutin_sauvage", "Dior Sauvage EDP", "Sauvage EDP 100ml", "Christian Louboutin"),  # probeset2 brand_a3 i=437
    ("d1_s04_christian_lacroix_christian_title", "Dior Sauvage EDP", "Christian Sauvage EDP 100ml", "Christian Lacroix"),  # probeset2 brand_a3 i=441
    ("d1_s05_paris_corner_la_vie_est_belle", LVEB, "La Vie Est Belle EDP 100ml", "Paris Corner"),  # probeset2 brand_a3 i=442
    ("d1_s06_paris_bleu_la_vie_est_belle", LVEB, "La Vie Est Belle EDP 100ml", "Paris Bleu"),  # probeset2 brand_a3 i=443
    ("d1_s07_paris_hilton_la_vie_est_belle", LVEB, "La Vie Est Belle EDP 100ml", "Paris Hilton"),  # probeset2 brand_a3 i=444
    ("d1_s08_fragrance_world_paris_la_vie_est_belle_100", "Lancome La Vie Est Belle EDP 100ml", "La Vie Est Belle EDP 100ml", "Fragrance World Paris"),  # probeset2 brand_a3 i=445
    ("d1_s09_paris_corner_paris_title", LVEB, "Paris La Vie Est Belle EDP 100ml", "Paris Corner"),  # probeset2 brand_a3 i=449
    ("d1_s10_giorgio_beverly_hills_acqua_di_gio_profumo", ADGP, "Acqua di Gio Profumo 75ml", "Giorgio Beverly Hills"),  # probeset2 brand_a3 i=450
    ("d1_s11_giorgio_valenti_acqua_di_gio_profumo", ADGP, "Acqua di Gio Profumo 75ml", "Giorgio Valenti"),  # probeset2 brand_a3 i=451
    ("d1_s12_giorgio_beverly_hills_stronger_with_you", "Emporio Armani Stronger With You EDT", "Stronger With You EDT 100ml", "Giorgio Beverly Hills"),  # probeset2 brand_a3 i=455
    ("d1_s13_christian_lacroix_christian_dior_title", "Dior Sauvage EDP", "Christian Dior Sauvage EDP 100ml", "Christian Lacroix"),  # probeset2 brand_a3 i=471
    ("d1_s14_yves_rocher_ysl_title", Y + " Libre EDP", "YSL Libre EDP 90ml", "Yves Rocher"),  # probeset2 brand_a3 i=472
    ("d1_s15_yves_rocher_houseless_title", Y + " Libre EDP", "Libre EDP 90ml", "Yves Rocher"),  # probeset2 brand_a3 i=473
    ("d1_s16_laurent_mazzone_saint_laurent_title", "YSL Libre EDP", "Saint Laurent Libre EDP 90ml", "Laurent Mazzone"),  # probeset2 brand_a3 i=474
)

# tests/test_inc_m1d_base_guards.py D3_ROWS (rid, query, title): READ there, refused with the
# switch ON, accepted with it OFF.
D3_ROWS = (
    ("d3_c01_scandal_edp_le_parfum_edp_title", J + " Scandal EDP", J + " Scandal Le Parfum EDP 100ml"),  # concflank i=656
    ("d3_c02_scandal_edp_100_le_parfum_eau_de_parfum_title", J + " Scandal EDP 100ml", J + " Scandal Le Parfum Eau de Parfum 100ml"),  # concflank i=704
    ("d3_c03_scandal_noconc_edp_le_parfum_title", J + " Scandal", J + " Scandal EDP Le Parfum 100ml"),  # concflank i=738
    ("d3_c04_scandal_le_parfum_query_base_title", J + " Scandal Le Parfum EDP", J + " Scandal EDP 100ml"),  # concflank i=802
    ("d3_c05_le_male_edt_le_parfum_edt_title", J + " Le Male EDT", J + " Le Male Le Parfum EDT 100ml"),  # concflank i=1620
    ("d3_c06_le_male_edt_100_le_parfum_eau_de_toilette_title", J + " Le Male EDT 100ml", J + " Le Male Le Parfum Eau de Toilette 100ml"),  # concflank i=1668
    ("d3_c07_le_male_noconc_le_parfum_edp_title", J + " Le Male", J + " Le Male Le Parfum EDP 100ml"),  # concflank i=1696
    ("d3_c08_le_male_le_parfum_query_base_title", J + " Le Male Le Parfum EDT", J + " Le Male EDT 100ml"),  # concflank i=1764
    ("d3_f01_light_blue_edt_eau_fraiche_edt_title", "Dolce Gabbana Light Blue EDT", "Dolce & Gabbana Light Blue Eau Fraiche EDT 100ml"),  # ef i=401
    ("d3_f02_light_blue_noconc_eau_fraiche_only_title", "Dolce Gabbana Light Blue", "Dolce & Gabbana Light Blue Eau Fraiche 100ml"),  # ef i=412
    ("d3_f03_light_blue_edp_eau_fraiche_eau_de_parfum_title", "Dolce Gabbana Light Blue EDP", "Dolce & Gabbana Light Blue Eau Fraiche Eau de Parfum 100ml"),  # ef i=443
    ("d3_f04_spicebomb_edt_eau_fraiche_eau_de_toilette_title", "Viktor Rolf Spicebomb EDT", "Viktor & Rolf Spicebomb Eau Fraiche Eau de Toilette 100ml"),  # ef i=750
    ("d3_f05_spicebomb_edt_100_edt_eau_fraiche_title", "Viktor Rolf Spicebomb EDT 100ml", "Viktor & Rolf Spicebomb EDT Eau Fraiche 100ml"),  # ef i=774
    ("d3_k01_spicebomb_eau_de_cologne_title", "Viktor Rolf Spicebomb", "Viktor & Rolf Spicebomb Eau de Cologne 100ml"),  # ef i=766
    ("d3_k02_light_blue_eau_de_cologne_title", "Dolce Gabbana Light Blue", "Dolce & Gabbana Light Blue Eau de Cologne 100ml"),  # ef i=416
    ("d3_y01_y_edt_eau_fraiche_eau_de_toilette_title", Y + " Y EDT", Y + " Y Eau Fraiche Eau de Toilette 100ml"),  # efprobe control
)


# ---------------------------------------------------------------- table-only rows for pins (b) and (c)
# MA: right pairs INC-M1d accepts with the switch ON (READ p02: accepted in all four cells, and
# two READ walk p3 rows); pin (b) keeps them accepted.
MA_ROWS = (
    ("ma_colonia_edc_query", "Acqua di Parma Colonia EDC", "Acqua di Parma Colonia Eau de Cologne 100ml", "", "READ p02 g3r17"),
    ("ma_le_labo_spelled_both", "Le Labo Santal 33 Eau de Parfum", "Le Labo Santal 33 Eau de Parfum 100ml", "", "READ p02 g3r18"),
    ("ma_elie_saab_le_parfum_edp", "Elie Saab Le Parfum EDP", "Elie Saab Le Parfum EDP 90ml", "", "READ p02 g3r20"),
    ("ma_sauvage_parfum", "Dior Sauvage Parfum", "Dior Sauvage Parfum 100ml", "", "READ p02 g3r22"),
    ("ma_silver_mountain_water", "Creed Silver Mountain Water", "Creed Silver Mountain Water Eau de Parfum 100ml", "", "READ p02 g3r23"),
    ("ma_le_male_edt_spelled_title", J + " Le Male EDT", J + " Le Male Eau de Toilette 125ml", "", "READ p02 g3r24"),
    ("ma_imperiale_spelled_both", "Guerlain Eau de Cologne Imperiale", "Guerlain Eau de Cologne Imperiale 100ml", "", "READ p02 g3r26"),
    ("ma_le_labo_edp_both", "Le Labo Santal 33 EDP", "Le Labo Santal 33 EDP 100ml", "", "READ p02 g3r28"),
    ("ma_le_labo_noconc_both", "Le Labo Santal 33", "Le Labo Santal 33 100ml", "", "READ p02 g3r29"),
    ("ma_le_gemme_tygar_edp_both", "Bvlgari Le Gemme Tygar EDP", "Bvlgari Le Gemme Tygar EDP 100ml", "", "READ walk p3 rq"),
    ("ma_aventus_cologne_flanker_both", "Creed Aventus Cologne", "Creed Aventus Cologne 100ml", "", "READ walk p3 rq"),
    ("ma_ysl_ascii_hyphen_brand", Y + " Libre EDP", Y + " Libre EDP 90ml", "Yves Saint-Laurent", "READ p02 g1r04"),
    ("ma_lancome_accent_brand", LVEB, LVEB_TITLE, "Lanc" + chr(0xF4) + "me", "READ p02 g1r09"),
    ("ma_lancome_paris_upper_brand", LVEB, LVEB_TITLE, "LANCOME PARIS", "READ p02 g1r10"),
    ("ma_christian_dior_upper_brand", "Dior Sauvage EDP", "Dior Sauvage EDP 100ml", "CHRISTIAN DIOR", "READ p02 g1r12"),
    ("ma_christian_dash_dior_brand", "Dior Sauvage EDP", "Dior Sauvage EDP 100ml", "Christian-Dior", "READ p02 g1r13"),
    ("ma_christian_hyphen_dior_brand", "Dior Sauvage EDP", "Dior Sauvage EDP 100ml", "Christian" + HY + "Dior", "READ p02 g1r14"),
    ("ma_giorgio_armani_beauty_brand", ADGP, ADGP_TITLE, "Giorgio Armani Beauty", "READ p02 g1r16"),
    ("ma_gianni_versace_brand", "Versace Eros EDT", "Versace Eros EDT 100ml", "Gianni Versace", "READ p02 g1r17"),
    ("ma_saint_laurent_paris_brand", "YSL Libre EDP", "YSL Libre EDP 90ml", "Saint Laurent Paris", "READ p02 g1r19"),
    ("ma_paris_gallery_on_dior", "Dior Sauvage EDP", "Dior Sauvage EDP 100ml", "Paris Gallery", "READ p02 g1r20"),
    ("ma_mon_paris_house_brand", Y + " Mon Paris EDP", Y + " Mon Paris EDP 90ml", Y, "READ p02 g1r22"),
    ("ma_lancome_brand_houseless_title", LVEB, "La Vie Est Belle EDP 100ml", "Lancome", "READ p02 g1r23"),
    ("ma_whitespace_brand", LVEB, LVEB_TITLE, "  ", "READ p02 g1r24"),
    ("ma_armani_exchange_brand", "Emporio Armani Stronger With You EDT", "Emporio Armani Stronger With You EDT 100ml", "Armani Exchange", "READ p02 g1r25"),
)

# BR: pairs the base REFUSES in the narrowed classes (READ p02 / p03: refused in every cell);
# pin (c) keeps them refused with the switch ON (a narrowing never accepts on its own).
BR_ROWS = (
    ("br_colonia_cologne_word_query", "Acqua di Parma Colonia Cologne", "Acqua di Parma Colonia Eau de Cologne 100ml", "", "READ p03 g3_edc"),
    ("br_4711_cologne_word_query", "4711 Original Cologne", "4711 Original EDC 100ml", "", "READ p03 g3_edc"),
    ("br_jo_malone_cologne_word_query", "Jo Malone Lime Basil Mandarin Cologne", "Jo Malone Lime Basil Mandarin Eau de Cologne", "", "READ p03 g3_edc"),
    ("br_idole_le_grand_parfum", "Lancome Idole Le Grand Parfum", "Lancome Idole Le Grand Parfum Eau de Parfum 100ml", "", "READ p03 g3_le"),
    ("br_le_male_bare_parfum_title", J + " Le Male", J + " Le Male Parfum 125ml", "", "READ p02 g3w07"),
    ("br_le_male_elixir_parfum_title", J + " Le Male Elixir", J + " Le Male Elixir Parfum 125ml", "", "READ p02 g3r10"),
    ("br_elie_saab_le_parfum_spelled_title", "Elie Saab Le Parfum", "Elie Saab Le Parfum Eau de Parfum 90ml", "", "READ p02 g3r19"),
    ("br_lalique_le_parfum_edp_title", "Lalique Le Parfum", "Lalique Le Parfum EDP 100ml", "", "READ p02 g3r25"),
    ("br_chance_eau_fraiche_edt_title", "Chanel Chance Eau Fraiche", "Chanel Chance Eau Fraiche EDT 100ml", "", "READ p02 g3r21"),
    ("br_code_edt_parfum_title", "Giorgio Armani Code EDT", "Giorgio Armani Code Parfum 110ml", "", "READ p02 g3w10"),
    ("br_yves_dash_rocher_brand", Y + " Libre EDP", "Libre EDP 90ml", "Yves-Rocher", "READ p02 g1w12"),
    ("br_christian_dash_lacroix_brand", "Dior Sauvage EDP", "Sauvage EDP 100ml", "Christian-Lacroix", "READ p02 g1w19"),
)


# ---------------------------------------------------------------- the stated limits (strict xfail)
# (lid, query, title, brand, wanted verdict, base_off, m1d_on, source). Each asserts the WANTED
# verdict with the switch ON; INC-M1d and INC-M1d2 both miss it, so each xfails. A later unit that
# fixes one turns it XPASS (strict: red) and removes its mark.
LIMIT_ROWS = (
    ("l2_y_parfum_query_y_le_parfum_title", Y + " Y Parfum", Y + " Y Le Parfum 100ml", "", True, True, False,
     "READ walk p3 yq (truth right): the title names Le Parfum in word order, the bare Parfum query names none"),
    ("l3_paris_gallery_store_brand", LVEB, LVEB_TITLE, "Paris Gallery", True, True, False,
     "READ p02 g1r08: a store name sharing a guarded word stays refused"),
    ("l4_emporio_valentini_brand", "Armani Code EDT", "Code EDT 75ml", "Emporio Valentini", False, True, True,
     "READ p02 g1w15: m5, 'emporio' is a seeded Armani form"),
    ("l5_le_male_le_parfum_query_bare_parfum_title", J + " Le Male Le Parfum", J + " Le Male Parfum 100ml", "", False, True, True,
     "READ walk concflank cf:1852 (truth wrong): FX4-1's set reading; the word-order refusal is INC-M1c-R's"),
    ("l6_lancme_paris_typo_one_word_form", LVEB, LVEB_TITLE, "Lancme Paris", True, True, False,
     "INFERRED base: one-word house forms take no typo"),
    # L-7 (added after GREEN, ruling ORCH-M1D2-A): G1 reads the query as before, so a query written
    # with "St" names no house for G1 and another house's brand field passes; a wide query read (the
    # GREEN mutant m13) would refuse this pair and turn the row XPASS.
    ("l7_st_query_yves_rocher_brand", "Yves St Laurent Libre EDP", "Libre EDP 90ml", "Yves Rocher", False, True, True,
     "INFERRED base (the d1_s15 shape with 'St'): a query written with 'St' names no house for G1"),
)

# Rows whose base (switch OFF) verdict is reasoned, not measured: probe them before the RED run.
INFERRED_BASE_IDS = (
    "g1_t02_typo_laurant_substitution", "g1_t03_typo_armnai_swap",
    "pb_g3_colonia_eau_fraiche_edc", "pb_g3_fico_di_amalfi_edc",
    "pb_g1_paris_with_paris_title", "pb_g1_christian_paris_house_title",
    "sub_le_labo_le_parfum_spelled_both", "l6_lancme_paris_typo_one_word_form",
    "l7_st_query_yves_rocher_brand",
)


def _table():
    """TABLE rows (rid, query, title, brand, base_off, m1d_on): base_off = today's verdict with
    the switch OFF (main); m1d_on = INC-M1d's verdict with the switch ON (cb995c65)."""
    rows = []
    for rid, q, t, b, _src in (RED_ROWS + RED_EDC_APOSTROPHE_ROWS + PIN_EDC_SPELLING_ROWS + PB_G3_ROWS
                               + PB_G1_ROWS + MULTI_ROWS):
        rows.append((rid, q, t, b, True, False))
    for rid, q, t, b, _src in SUB_ROWS + MA_ROWS + HYPH_ROWS:
        rows.append((rid, q, t, b, True, True))
    for rid, q, t, b in D1_ROWS:
        rows.append((rid, q, t, b, True, False))
    for rid, q, t in D3_ROWS:
        rows.append((rid, q, t, "", True, False))
    for rid, q, t, b, _src in BR_ROWS:
        rows.append((rid, q, t, b, False, False))
    for lid, q, t, b, _wanted, base_off, m1d_on, _src in LIMIT_ROWS:
        rows.append((lid, q, t, b, base_off, m1d_on))
    return tuple(rows)


TABLE = _table()


def test_pin_table_ids_unique():
    """Every TABLE id is unique, and every INFERRED_BASE_IDS entry names a TABLE row."""
    ids = [r[0] for r in TABLE]
    assert len(ids) == len(set(ids)), sorted(i for i in ids if ids.count(i) > 1)
    assert set(INFERRED_BASE_IDS) <= set(ids), sorted(set(INFERRED_BASE_IDS) - set(ids))


# ---------------------------------------------------------------- RED


def _red_accept(monkeypatch, row, lmg):
    rid, query, title, brand, src = row
    _cell(monkeypatch, lmg, SWITCH_ON)
    assert _sel(query, title, brand) is True, (
        "%s (%s) [%s]: %s | %s | brand %r refused by _selection_match; wanted: accepted" % (
            rid, src, _cell_id(lmg, SWITCH_ON), query, title, brand))


@pytest.mark.parametrize("lmg", LMG_CELLS, ids=LMG_IDS)
@pytest.mark.parametrize("row", RED_LE_ROWS, ids=[r[0] for r in RED_LE_ROWS])
def test_red_le_named_line(monkeypatch, row, lmg):
    """Spec D-LE (RED). A Le-named house or line beside a spelled-out Eau de Parfum on one side
    only: G3 must read Le Parfum in word order ("le" directly followed by "parfum"). Wanted with
    the switch ON: accepted. At cb995c65: refused (FX4-1 (ii)), an AssertionError."""
    _red_accept(monkeypatch, row, lmg)


@pytest.mark.parametrize("lmg", LMG_CELLS, ids=LMG_IDS)
@pytest.mark.parametrize("row", RED_EDC_ROWS, ids=[r[0] for r in RED_EDC_ROWS])
def test_red_cologne_native_line(monkeypatch, row, lmg):
    """Spec D-EDC (RED). A label-less query naming a cologne-native line against its "Eau de
    Cologne" / "EDC" title. Wanted with the switch ON: accepted. At cb995c65: refused (FX4-1
    (iv)), an AssertionError."""
    _red_accept(monkeypatch, row, lmg)


@pytest.mark.parametrize("lmg", LMG_CELLS, ids=LMG_IDS)
@pytest.mark.parametrize("row", RED_G1_ROWS, ids=[r[0] for r in RED_G1_ROWS])
def test_red_g1_own_brand_spelling(monkeypatch, row, lmg):
    """Spec D-G1 (RED). The house's own brand field: a unicode hyphen, "St", one typo, or one
    group word on a title naming the house. Wanted with the switch ON: accepted. At cb995c65:
    G1 finds no whole house form and refuses, an AssertionError."""
    _red_accept(monkeypatch, row, lmg)


@pytest.mark.parametrize("lmg", LMG_CELLS, ids=LMG_IDS)
@pytest.mark.parametrize("row", RED_EDC_APOSTROPHE_ROWS, ids=[r[0] for r in RED_EDC_APOSTROPHE_ROWS])
def test_red_cologne_native_ascii_apostrophe(monkeypatch, row, lmg):
    """FIX1 (RED; ruling ORCH-M1D2-B). "Hermes Eau d'Orange Verte" with an ASCII apostrophe names the
    listed line. Wanted with the switch ON: accepted. Before FIX1: refused (the fold reads "dorange",
    and the list held only "orange"), an AssertionError."""
    _red_accept(monkeypatch, row, lmg)


@pytest.mark.parametrize("lmg", LMG_CELLS, ids=LMG_IDS)
@pytest.mark.parametrize("row", PIN_EDC_SPELLING_ROWS, ids=[r[0] for r in PIN_EDC_SPELLING_ROWS])
def test_pin_cologne_native_other_spellings(monkeypatch, row, lmg):
    """FIX1 (PIN; ruling ORCH-M1D2-B). The typographic apostrophe and the spelling with a space name
    the listed line: accepted with the switch ON before FIX1 and after it (at main, INC-M1d alone
    refuses them, like every RED EDC row)."""
    _pin_verdict(monkeypatch, row, lmg, True)


@pytest.mark.parametrize("lmg", LMG_CELLS, ids=LMG_IDS)
@pytest.mark.parametrize("row", RC_ROWS, ids=["rc_" + r[0] for r in RC_ROWS])
def test_red_consumers(monkeypatch, row, lmg):
    """Spec RC (RED). One row per class through should_cache_price, select_best and the
    converted park. Wanted: all three accept with the switch OFF and with it ON. At cb995c65
    the ON verdicts refuse (they call _selection_match), an AssertionError."""
    rid, query, title, brand, src = row
    want = dict.fromkeys(CONSUMER_KEYS, True)
    _cell(monkeypatch, lmg, None)
    off = _consumers(query, title, brand)
    _cell(monkeypatch, lmg, SWITCH_ON)
    on = _consumers(query, title, brand)
    assert (off, on) == (want, want), (
        "%s (%s) [%s]: %s | %s | brand %r consumers OFF %r ON %r; wanted: all accept" % (
            rid, src, _cell_id(lmg, SWITCH_ON), query, title, brand, off, on))


# ---------------------------------------------------------------- PIN: rows


def _pin_verdict(monkeypatch, row, lmg, wanted):
    rid, query, title, brand, src = row
    _cell(monkeypatch, lmg, SWITCH_ON)
    got = _sel(query, title, brand)
    assert got is wanted, "%s (%s) [%s]: %s | %s | brand %r gave %r; wanted %r" % (
        rid, src, _cell_id(lmg, SWITCH_ON), query, title, brand, got, wanted)


@pytest.mark.parametrize("lmg", LMG_CELLS, ids=LMG_IDS)
@pytest.mark.parametrize("row", PB_G3_ROWS, ids=[r[0] for r in PB_G3_ROWS])
def test_pin_pb_g3_still_refused(monkeypatch, row, lmg):
    """Spec PB-G3 (PIN). A real Le Parfum / EDC flanker named on one side: refused with the
    switch ON before and after INC-M1d2 (word-order Le Parfum, two phrases, an unlisted line)."""
    _pin_verdict(monkeypatch, row, lmg, False)


@pytest.mark.parametrize("lmg", LMG_CELLS, ids=LMG_IDS)
@pytest.mark.parametrize("row", PB_G1_ROWS, ids=[r[0] for r in PB_G1_ROWS])
def test_pin_pb_g1_still_refused(monkeypatch, row, lmg):
    """Spec PB-G1 (PIN). Another house in a wide spelling, two edits, a one-word brand on a
    houseless title or a title holding only a group word, two group words: refused with the
    switch ON before and after INC-M1d2."""
    _pin_verdict(monkeypatch, row, lmg, False)


@pytest.mark.parametrize("lmg", LMG_CELLS, ids=LMG_IDS)
@pytest.mark.parametrize("row", SUB_ROWS, ids=[r[0] for r in SUB_ROWS])
def test_pin_sub_still_accepted(monkeypatch, row, lmg):
    """Spec P-SUB (PIN). P equal and P' different: today's G3 accepts it, so a P'-only rule
    (an added refusal) is out. Accepted with the switch ON before and after INC-M1d2."""
    _pin_verdict(monkeypatch, row, lmg, True)


@pytest.mark.parametrize("lmg", LMG_CELLS, ids=LMG_IDS)
@pytest.mark.parametrize("row", MULTI_ROWS, ids=[r[0] for r in MULTI_ROWS])
def test_pin_multi_group(monkeypatch, row, lmg):
    """Spec P-MULTI (PIN; mutant A23). Accepted with the switch OFF; refused with it ON: G1
    reads every alias group the brand shares a word with, not only the first."""
    rid, query, title, brand, src = row
    _cell(monkeypatch, lmg, None)
    assert _sel(query, title, brand) is True, "%s (%s): refused with the switch OFF" % (rid, src)
    _pin_verdict(monkeypatch, row, lmg, False)


@pytest.mark.parametrize("lmg", LMG_CELLS, ids=LMG_IDS)
@pytest.mark.parametrize("row", HYPH_ROWS, ids=[r[0] for r in HYPH_ROWS])
def test_pin_hyphen_split(monkeypatch, row, lmg):
    """Spec P-HYPH (PIN; mutant A06). The house's brand with an ASCII hyphen stays accepted with
    the switch ON. Since INC-M1d2's wide brand read it no longer pins A06 (B44 survives; stated)."""
    _pin_verdict(monkeypatch, row, lmg, True)


ON_ROWS = (
    ("on_d1_s01_christian_lacroix", "Dior Sauvage EDP 100ml", "Sauvage EDP 100ml", "Christian Lacroix", "INC-M1d file d1_s01"),
    ("on_d3_c01_scandal_le_parfum", J + " Scandal EDP", J + " Scandal Le Parfum EDP 100ml", "", "INC-M1d file d3_c01"),
)


@pytest.mark.parametrize("lmg", LMG_CELLS, ids=LMG_IDS)
@pytest.mark.parametrize("row", ON_ROWS, ids=[r[0] for r in ON_ROWS])
def test_pin_on_spellings(monkeypatch, row, lmg):
    """Spec P-ON (PIN; mutants A01, A02, A03). Every ON spelling of the house reader turns the
    guards on: the D1 and D3 sample is refused for each."""
    rid, query, title, brand, src = row
    missed = []
    for switch in ON_SPELLINGS:
        _cell(monkeypatch, lmg, switch)
        if _sel(query, title, brand) is not False:
            missed.append(switch)
    assert not missed, "%s (%s): accepted with the switch spelled %r" % (rid, src, missed)


# (rid, query, title, brand, category, OFF verdict, ON verdict): READ p02 nf01 to nf12 (all cells).
CAT_ROWS = (
    ("nf01_makeup_g1_shape", "Dior Forever Skin Glow Foundation 1N", "Forever Skin Glow Foundation 1N", "Christian Lacroix", "makeup", True, True),
    ("nf02_makeup_g1_shape_paris_corner", "Lancome Teint Idole Foundation", "Teint Idole Foundation 30ml", "Paris Corner", "makeup", True, True),
    ("nf03_makeup_g3_shape", J + " Le Male Le Parfum", J + " Le Male EDT 125ml", "", "makeup", False, False),
    ("nf04_none_g1_shape", "Dior Sauvage EDP", "Sauvage EDP 100ml", "Christian Lacroix", None, True, True),
    ("nf05_other_g1_shape", "Dior Sauvage EDP", "Sauvage EDP 100ml", "Christian Lacroix", "other", True, False),
    ("nf06_other_g3_shape", J + " Scandal EDP", J + " Scandal Le Parfum EDP 100ml", "", "other", True, False),
    ("nf07_none_g3_shape", J + " Scandal EDP", J + " Scandal Le Parfum EDP 100ml", "", None, True, True),
    ("nf08_capital_fragrances_g1_shape", "Dior Sauvage EDP", "Sauvage EDP 100ml", "Christian Lacroix", "Fragrances", True, False),
    ("nf09_upper_fragrances_g3_shape", J + " Scandal EDP", J + " Scandal Le Parfum EDP 100ml", "", "FRAGRANCES", True, False),
    ("nf10_singular_fragrance_g3_shape", J + " Scandal EDP", J + " Scandal Le Parfum EDP 100ml", "", "fragrance", True, True),
    ("nf11_skincare_g1_shape", "Dior Sauvage EDP", "Sauvage EDP 100ml", "Christian Lacroix", "skincare", True, True),
    ("nf12_skincare_g3_shape", J + " Scandal EDP", J + " Scandal Le Parfum EDP 100ml", "", "skincare", True, True),
)


@pytest.mark.parametrize("lmg", LMG_CELLS, ids=LMG_IDS)
@pytest.mark.parametrize("row", CAT_ROWS, ids=[r[0] for r in CAT_ROWS])
def test_pin_category_bounds(monkeypatch, row, lmg):
    """Spec P-CAT (PIN; mutants A05, A09). The guards act in fragrances only (also "Fragrances"
    and "other" re-inferred); makeup, skincare, None and "fragrance" keep the OFF verdict."""
    rid, query, title, brand, category, want_off, want_on = row
    _cell(monkeypatch, lmg, None)
    off = _sel(query, title, brand, category)
    _cell(monkeypatch, lmg, SWITCH_ON)
    on = _sel(query, title, brand, category)
    assert (off, on) == (want_off, want_on), "%s [%s] category %r: OFF %r ON %r; wanted %r %r" % (
        rid, _cell_id(lmg, SWITCH_ON), category, off, on, want_off, want_on)


MODE_GROUPS = (
    ("mode_d3_pairs", tuple((r[0], r[1], r[2], "") for r in D3_ROWS)),
    ("mode_new_g3_pairs", tuple((r[0], r[1], r[2], r[3]) for r in RED_LE_ROWS + RED_EDC_ROWS)),
    ("mode_d1_pairs", tuple((r[0], r[1], r[2], r[3]) for r in D1_ROWS)),
)


def _mode_vector(query, title, brand):
    return (bool(need("is_exact_match")(query, title, CAT, candidate_brand=brand)),
            bool(need("_backstop_identity_ok")(query, title, CAT)),
            bool(need("_axis_mismatch")(query, title, CAT, brand)))


@pytest.mark.parametrize("lmg", LMG_CELLS, ids=LMG_IDS)
@pytest.mark.parametrize("group", MODE_GROUPS, ids=[g[0] for g in MODE_GROUPS])
def test_pin_mode_bounds(monkeypatch, group, lmg):
    """Spec P-MODE (PIN; mutant A08). The guards act in SELECTION only: is_exact_match,
    _backstop_identity_ok and _axis_mismatch give the same verdict with the switch ON and OFF."""
    name, pairs = group
    _cell(monkeypatch, lmg, None)
    off = {rid: _mode_vector(q, t, b) for rid, q, t, b in pairs}
    _cell(monkeypatch, lmg, SWITCH_ON)
    on = {rid: _mode_vector(q, t, b) for rid, q, t, b in pairs}
    moved = sorted(rid for rid in off if off[rid] != on[rid])
    assert not moved, "%s [%s]: the switch moved (exact, backstop, axis) for %s" % (
        name, _cell_id(lmg, SWITCH_ON), moved)


REC_FIXED = ("_m1d_words", "_m1d_house_forms", "_m1b_profiles", "_m1b_concentration_phrases")


def _install_recorder(monkeypatch):
    """Spy every guard internal: the four INC-M1d / INC-M1b helpers and every _m1d2_* callable
    (none at cb995c65). Returns the live call counts."""
    calls = {}
    names = list(REC_FIXED) + sorted(
        n for n in dir(ps) if n.startswith("_m1d2_") and callable(getattr(ps, n, None)))
    for name in names:
        real = need(name)
        calls[name] = 0

        def spy(*args, _real=real, _name=name, **kwargs):
            calls[_name] += 1
            return _real(*args, **kwargs)

        monkeypatch.setattr(ps, name, spy)
    return calls


@pytest.mark.parametrize("lmg", LMG_CELLS, ids=LMG_IDS)
@pytest.mark.parametrize("switch", REC_OFF_SPELLINGS, ids=REC_OFF_IDS)
def test_pin_call_recorder(monkeypatch, switch, lmg):
    """Spec P-REC (PIN; mutants A18a, A18b). With the switch OFF no guard internal runs (the
    switch read is the first statement of both guards); with it ON they do (a wiring check)."""
    calls = _install_recorder(monkeypatch)
    _cell(monkeypatch, lmg, switch)
    for _rid, query, title, brand, _off, _on in TABLE:
        _sel(query, title, brand)
    for _rid, query, title, brand, _src in RC_ROWS:
        _consumers(query, title, brand)
    ran = {name: n for name, n in calls.items() if n}
    assert not ran, "[%s] guard internals ran with the switch OFF: %r" % (_cell_id(lmg, switch), ran)
    _cell(monkeypatch, lmg, SWITCH_ON)
    _sel(*ON_ROWS[0][1:4])
    _sel(*ON_ROWS[1][1:4])
    assert calls["_m1d_words"] >= 1 and calls["_m1b_concentration_phrases"] >= 1, (
        "[%s] the recorder saw no guard call with the switch ON: %r" % (_cell_id(lmg, SWITCH_ON), calls))


# ---------------------------------------------------------------- PIN: the three required table checks


@pytest.mark.parametrize("lmg", LMG_CELLS, ids=LMG_IDS)
def test_pin_a_switch_off_identity(monkeypatch, lmg):
    """Required pin (a). With the switch OFF in eight spellings every TABLE verdict is today's
    (base_off, the switch-OFF verdict of main); the GREEN walk proves the same bit for bit."""
    moved = []
    for switch in OFF_SPELLINGS:
        _cell(monkeypatch, lmg, switch)
        for rid, query, title, brand, base_off, _m1d_on in TABLE:
            if _sel(query, title, brand) is not base_off:
                moved.append("%s %s=%r" % (rid, SWITCH, switch))
    assert not moved, "[%s=%r] switch OFF moved %d verdict(s): %s" % (LMG, lmg, len(moved), moved[:25])


@pytest.mark.parametrize("lmg", LMG_CELLS, ids=LMG_IDS)
def test_pin_b_refusals_subset_of_inc_m1d(monkeypatch, lmg):
    """Required pin (b). With the switch ON every TABLE pair that is refused is one INC-M1d
    refuses (m1d_on False): INC-M1d2 adds no refusal."""
    _cell(monkeypatch, lmg, SWITCH_ON)
    added = [rid for rid, query, title, brand, _off, m1d_on in TABLE
             if m1d_on and not _sel(query, title, brand)]
    assert not added, "[%s] refused with the switch ON but accepted by INC-M1d: %s" % (
        _cell_id(lmg, SWITCH_ON), added)


@pytest.mark.parametrize("lmg", LMG_CELLS, ids=LMG_IDS)
def test_pin_c_no_accept_beyond_switch_off(monkeypatch, lmg):
    """Required pin (c). Every TABLE pair accepted with the switch ON is accepted with it OFF:
    the guards only refuse, and a narrowing hands a pair back to the base verdict, never past it."""
    _cell(monkeypatch, lmg, SWITCH_ON)
    on = {rid: _sel(query, title, brand) for rid, query, title, brand, _off, _m1d in TABLE}
    _cell(monkeypatch, lmg, None)
    beyond = [rid for rid, query, title, brand, _off, _m1d in TABLE
              if on[rid] and not _sel(query, title, brand)]
    assert not beyond, "[%s=%r] accepted with the switch ON, refused with it OFF: %s" % (LMG, lmg, beyond)


# ---------------------------------------------------------------- the stated limits


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
    "INC-M1d2 stated limits L-2 to L-7 (spec section 3; L-7 added after GREEN): each row asserts the wanted verdict with "
    "the switch ON; INC-M1d and INC-M1d2 both miss it"))
@pytest.mark.parametrize("lmg", LMG_CELLS, ids=LMG_IDS)
@pytest.mark.parametrize("row", LIMIT_ROWS, ids=[r[0] for r in LIMIT_ROWS])
def test_limit_stated(monkeypatch, row, lmg):
    """Spec L-2 to L-7 (xfail, strict). L-2 the Y Parfum query against the Y Le Parfum title (a
    right pair, refused); L-3 a store-name brand sharing a guarded word (refused); L-4 m5,
    "Emporio ..." counts as Armani (accepted); L-5 FX4-1's set reading, Le Male Le Parfum against
    Le Male Parfum (accepted); L-6 a typo in a one-word house form (refused); L-7 a query written
    with "St" against another house's brand field (accepted: G1 reads the query narrowly)."""
    lid, query, title, brand, wanted, _base_off, _m1d_on, src = row
    _cell(monkeypatch, lmg, SWITCH_ON)
    got = _sel(query, title, brand)
    assert got is wanted, "%s (%s) [%s]: %s | %s | brand %r gave %r; wanted %r" % (
        lid, src, _cell_id(lmg, SWITCH_ON), query, title, brand, got, wanted)
