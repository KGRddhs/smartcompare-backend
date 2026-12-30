"""CK2b-P2-6: the store key in the stored price step (rows H01 to H30).

ENABLE_KB_KEY_SERVE ("dry", "apply" or "apply_silent"; any other word is off; read per compare and
only with the step's main switch on) says how app/services/stored_price_fallback.py compares a
question with the stored titles. Off: by its word lists, as before. "apply": the rules of the store
key (app/services/stored_price_key.py) say which listing and which page address answer, and only
listings that state all that was asked do. "apply_silent": where none of those has a price, also the
listings that leave something out. "dry": the step answers as before; then a thread of its own
judges the same question as "apply_silent" would, for one line of fixed words and numbers. Which of
several prices goes first is not the reading's: see tests/test_sv0_lowest_first.py, and
tests/test_sv0_price_life.py for older prices.

The reading by itself has its rows in tests/test_ck2b_p2_6_key_reading.py, and its mark for packs
in tests/test_ck2b_p2_6_pack_price.py. The step's older rows (tests/test_sv0*.py) run with the
switch absent; their store and their fake client are used here, and H22 and H23 run their rules
once more with the switch.

Each row is a ``rule_<row>(mp, caplog, mod)``, so that a mutated module can be handed to it.
Rule P: invented houses, perfumes and shops. No socket, no database. Hygiene: pure ASCII, LF.
"""

from __future__ import annotations

import asyncio
import contextvars
import copy
import inspect
import itertools
import logging
import os
import re
import sys
import threading
import time
from unittest.mock import ANY

import pytest

from tests.test_sv0_early_read import (  # the early read's harness
    EARLY_SWITCH,
    RULES,
    SIZE_SWITCH,
    STASH,
    STASH_SWITCH,
    Held,
    _all_done,
    _flow,
    _hidden,
    _Loud,
    _pair_store,
    _Panic,
    _raise,
    _same_as_today,
)
from tests.test_sv0_match import (  # the step's harness (invented rows only)
    ASK_A,
    BRAND_A,
    CLEARED_ENV,
    F_ID,
    F_NAME,
    HOST_A,
    HOST_B,
    HOST_C,
    KNOWN,
    LINE,
    MONO,
    NOW,
    OTHER,
    QH_BETA,
    QH_BETA_ID,
    SWITCH,
    TESTOUD_X,
    TESTOUD_Y,
    FakeClient,
    Store,
    _c4_store,
    _known_item,
    _mod,
    _no_house,
    _pd,
    _present,
    _price_f,
    _prod,
    _r85_store,
    _run,
    _served,
    _shown_converted,
    _shown_partner,
    _snap,
    _store_f,
    _vision,
)
from tests.test_sv0_lowest_first import LOWEST_SWITCH
from tests.test_sv0_old_witness import WITNESS_SWITCH
from tests.test_sv0_price_life import LATE, LIFE_SWITCH, OLD

HOOK_SWITCH = "ENABLE_KB_KEY_SERVE"
READING = "app.services.stored_price_key"
OFF = (
    None,
    "",
    "off",
    "false",
    "true",
    "1",
    "on",
    "silent",
    "apply silent",
    "dry,apply",
)
#: the words with which the store key answers: by listings that state all that was asked, and by
#: silent ones as well
WORDS = ("apply", "apply_silent")
#: the count's line: fixed words, counts, the type name of a fault. No field can hold a name, a
#: shop, an address or a price. The two words at its end, whether a price was asked a second time,
#: stand in front of the time among its fields
COUNTED = re.compile(
    r"^\[SV0K\] r0=([a-z_]+|-) k0=([a-z_]+|-) same0=([01-]) unsaid0=([0-3-])"
    r" r1=([a-z_]+|-) k1=([a-z_]+|-) same1=([01-]) unsaid1=([0-3-])"
    r" gender_not_asked=(\d+) address_silent=(\d+) strength_by_gender=(\d+)"
    r" pack_price=(\d+) pack_unread=(\d+)"
    r" fault=([A-Za-z_]+|-)"
    r"(?= ms=\d+ twice0=(-|kept|hidden) twice1=(-|kept|hidden)$) ms=(\d+)"
)
PRIVATE = (
    "testhouse",
    "gallery",
    "ember",
    "harbour",
    "shop-",
    "example",
    "http",
    "100ml",
    "25.0",
)
#: what a fault says about itself: nothing of it may reach a line
SAYS = "Testhouse Alpha Ember Nine at shop-a.example for 25.0"

ASK_MEN = "Testhouse Alpha Ember Nine for Men EDP 100ml"
ASK_UNISEX = "Testhouse Alpha Ember Nine Unisex EDP 100ml"
ASK_SET = "Testhouse Alpha Ember Nine Gift Set EDP 100ml"
MEN = "Testhouse Alpha Ember Nine for Men Eau de Parfum 100ml"
WOMEN = "Testhouse Alpha Ember Nine for Women Eau de Parfum 100ml"
BARE_ID = "fragrances|alpha+testhouse|ember-nine|-"
SLUG = "testhouse-alpha-ember-nine-edp-100ml"
MEN_PAGE = "testhouse-alpha-ember-nine-for-men-edp-100ml"
WOMEN_PAGE = "testhouse-alpha-ember-nine-for-women-edp-100ml"
#: the listings by a short name: brand, id, title, strength column, gender column, the last part
#: of the page address
LISTINGS = {
    "full": (BRAND_A, F_ID, F_NAME, "EDP", None, SLUG),
    "bare": (
        BRAND_A,
        BARE_ID,
        "Testhouse Alpha Ember Nine 100ml",
        None,
        None,
        "testhouse-alpha-ember-nine-100ml",
    ),
    # "Pack" alone: the store key drops the word, the word lists refuse the title
    "packed": (
        BRAND_A,
        "fragrances|alpha+testhouse|ember-nine-pack|EDP",
        "Testhouse Alpha Ember Nine EDP Pack 100ml",
        "EDP",
        None,
        "testhouse-alpha-ember-nine-edp-pack-100ml",
    ),
    # its title says the strength, its columns do not
    "titled": (BRAND_A, BARE_ID, F_NAME, None, None, SLUG),
    # its page address says it, and nothing else
    "addressed": (
        BRAND_A,
        BARE_ID,
        "Testhouse Alpha Ember Nine 100ml",
        None,
        None,
        SLUG,
    ),
    "men": (
        BRAND_A,
        F_ID + "|men",
        MEN,
        "EDP",
        "men",
        MEN_PAGE,
    ),
    "menedt": (
        BRAND_A,
        "fragrances|alpha+testhouse|ember-nine|EDT|men",
        "Testhouse Alpha Ember Nine for Men Eau de Toilette 100ml",
        "EDT",
        "men",
        MEN_PAGE.replace("edp", "edt"),
    ),
    "women": (
        BRAND_A,
        F_ID + "|women",
        WOMEN,
        "EDP",
        "women",
        WOMEN_PAGE,
    ),
    "unisex": (
        BRAND_A,
        F_ID + "|unisex",
        "Testhouse Alpha Ember Nine Unisex Eau de Parfum 100ml",
        "EDP",
        "unisex",
        "testhouse-alpha-ember-nine-unisex-edp-100ml",
    ),
    # it leaves out the strength, in the title and in the columns
    "bareunisex": (
        BRAND_A,
        BARE_ID + "|unisex",
        "Testhouse Alpha Ember Nine Unisex 100ml",
        None,
        "unisex",
        "testhouse-alpha-ember-nine-unisex-100ml",
    ),
    # the title of "unisex" on the page of "full"
    "paged": (
        BRAND_A,
        F_ID + "|unisex",
        "Testhouse Alpha Ember Nine Unisex Eau de Parfum 100ml",
        "EDP",
        "unisex",
        SLUG,
    ),
    # another shop files it under its own brand, and its gender column is empty
    "own": (
        "Gallery Testshop",
        "fragrances|gallery+testshop|alpha-ember-nine-testhouse|EDP",
        MEN,
        "EDP",
        None,
        MEN_PAGE,
    ),
    # the same without a gender, and its strength column is empty
    "gallery": (
        "Gallery Testshop",
        "fragrances|gallery+testshop|alpha-ember-nine-testhouse|-",
        F_NAME,
        None,
        None,
        SLUG,
    ),
    # the house itself, written as one word
    "joined": (
        "TesthouseAlpha",
        "fragrances|testhousealpha|ember-nine|EDP",
        F_NAME,
        "EDP",
        None,
        SLUG,
    ),
    "set": (
        BRAND_A,
        "fragrances|alpha+testhouse|ember-nine-gift-set|EDP",
        ASK_SET,
        "EDP",
        None,
        "testhouse-alpha-ember-nine-gift-set-edp-100ml",
    ),
    "small": (
        BRAND_A,
        F_ID,
        "Testhouse Alpha Ember Nine Eau de Parfum 50ml",
        "EDP",
        None,
        SLUG,
    ),
    "beta": (
        "Testhouse Beta",
        QH_BETA_ID,
        QH_BETA,
        "EDP",
        None,
        "testhouse-beta-quiet-harbour-edp-100ml",
    ),
    "betatitled": (
        "Testhouse Beta",
        "fragrances|beta+testhouse|quiet-harbour|-",
        QH_BETA,
        None,
        None,
        "testhouse-beta-quiet-harbour-edp-100ml",
    ),
}
SHOPS = (
    HOST_A,
    HOST_B,
    HOST_C,
    "shop-d.example",
    "shop-e.example",
    "shop-f.example",
)
SOLD_OUT = {"in_stock": False}

#: A question, the stored listings (each sold in 100 ml, else ":" and the size, or the size and the
#: strength of the size row), their offers (listing, shop, price, days since it was seen, what else);
#: then the answer of the word lists, that of the store key with "apply_silent" (a word and the number
#: of the served offer; FULL_ONLY has the other ones of "apply"), and what the count's line says of the
#: two: whether shop and price are the same, how the price's listing answers (0 as asked, 1 "unisex"
#: besides, 2 without the gender, 3 without the strength), and what was held back.
CASES = {
    "one listing": (
        ASK_A,
        "full",
        [("full", HOST_A, 25.0, 2.0)],
        ("served", 0),
        ("served", 0),
        ("1", "0"),
        (0, 0, 0),
    ),
    # the listing that is silent on the strength has a twin that states it
    "a silent listing": (
        ASK_A,
        "full bare",
        [("bare", HOST_B, 21.0, 1.0)],
        ("no_offer", None),
        ("served_silent", 0),
        ("-", "3"),
        (0, 0, 0),
    ),
    # the word lists ask the column, the store key takes the title's word
    "a title that says more than its columns": (
        ASK_A,
        "full titled",
        [("full", HOST_A, 25.0, 2.0), ("titled", HOST_B, 24.0, 1.0)],
        ("served", 0),
        ("served", 1),
        ("0", "0"),
        (0, 0, 0),
    ),
    # the page address is a part of the listing
    "an address that says the strength": (
        ASK_A,
        "full addressed",
        [("addressed", HOST_B, 21.0, 1.0)],
        ("no_offer", None),
        ("served", 0),
        ("-", "0"),
        (0, 0, 0),
    ),
    "an address that says another strength": (
        ASK_A,
        "full bare",
        [("bare", HOST_B, 21.0, 1.0, {"end": SLUG.replace("edp", "edt")})],
        ("no_offer", None),
        ("slug_unverified", None),
        ("-", "-"),
        (0, 0, 0),
    ),
    # a silent listing is not asked while one that states all has a price
    "a full listing first": (
        ASK_A,
        "full bare",
        [("full", HOST_A, 25.0, 2.0), ("bare", HOST_B, 21.0, 1.0)],
        ("served", 0),
        ("served", 0),
        ("1", "0"),
        (0, 0, 0),
    ),
    # a silent listing's price stands near the price of the shop that states all: 61 is too far
    "near the sold-out price": (
        ASK_A,
        "full bare",
        [
            ("full", HOST_A, 40.0, 1.0, SOLD_OUT),
            ("bare", HOST_B, 42.0, 2.0),
            ("bare", HOST_C, 61.0, 1.0),
        ],
        ("stock", None),
        ("served_silent", 1),
        ("-", "3"),
        (0, 0, 0),
    ),
    "far from the sold-out price": (
        ASK_A,
        "full bare",
        [("full", HOST_A, 40.0, 1.0, SOLD_OUT), ("bare", HOST_B, 21.0, 1.0)],
        ("stock", None),
        ("stock", None),
        ("-", "-"),
        (0, 0, 0),
    ),
    # one shop with both listings sells two bottles, on whatever day it was read
    "two listings of one shop": (
        ASK_A,
        "full bare",
        [("full", HOST_A, 25.0, 3.0), ("bare", HOST_A, 20.0, 0.5)],
        ("left_feed", None),
        ("left_feed", None),
        ("-", "-"),
        (0, 0, 0),
    ),
    # and so does a shop with two addresses, or one with the listing for men that says the strength
    "two listings of one shop under two hosts": (
        ASK_A,
        "full bare",
        [
            ("full", HOST_A, 25.0, 1.0, SOLD_OUT),
            ("bare", HOST_A.replace("example", "test"), 21.0, 1.0),
        ],
        ("stock", None),
        ("stock", None),
        ("-", "-"),
        (0, 0, 0),
    ),
    "a silent listing beside the one for men": (
        ASK_A,
        "full bare men",
        [("bare", HOST_A, 21.0, 1.0), ("men", HOST_A, 24.0, 1.0)],
        ("no_offer", None),
        ("no_offer", None),
        ("-", "-"),
        (1, 0, 0),
    ),
    # its twin tells the strength, also one that may not answer by the word lists ...
    "a twin that the word lists refuse": (
        ASK_A,
        "packed bare",
        [("bare", HOST_B, 21.0, 1.0)],
        ("pack_word", None),
        ("served_silent", 0),
        ("-", "3"),
        (0, 0, 0),
    ),
    # ... but it has to be sold in the asked size, and in the asked strength
    "a twin of another size": (
        ASK_A,
        "full:50 bare",
        [("bare", HOST_B, 21.0, 1.0)],
        ("no_variant_size", None),
        ("no_offer", None),
        ("-", "-"),
        (0, 0, 0),
    ),
    "a twin whose size row says another strength": (
        ASK_A,
        "full:100:EDT bare",
        [("bare", HOST_B, 21.0, 1.0)],
        ("conc_mismatch", None),
        ("no_offer", None),
        ("-", "-"),
        (0, 0, 0),
    ),
    # a page of the same perfume says another strength, that of a listing that may not answer too
    "a page for men that says another strength": (
        ASK_A,
        "full bare men",
        [
            ("bare", HOST_B, 21.0, 1.0),
            ("men", HOST_C, 24.0, 1.0, {"end": MEN_PAGE.replace("edp", "edt")}),
        ],
        ("no_offer", None),
        ("no_offer", None),
        ("-", "-"),
        (1, 0, 0),
    ),
    "a page address of another size": (
        ASK_A,
        "full",
        [("full", HOST_A, 25.0, 1.0, {"end": SLUG.replace("100", "50")})],
        ("slug_unverified", None),
        ("slug_unverified", None),
        ("-", "-"),
        (0, 0, 0),
    ),
    # a silent listing settles no doubt: not between two pages of one shop, near both of them ...
    "near two prices": (
        ASK_A,
        "full bare",
        [
            ("full", HOST_A, 30.0, 1.0),
            ("full", HOST_A, 40.0, 1.0, {"end": SLUG + "-1"}),
            ("bare", HOST_B, 28.0, 1.0),
        ],
        ("collision", None),
        ("collision", None),
        ("-", "-"),
        (0, 0, 0),
    ),
    # ... nor between two shops, where it is near both too, and would make them near each other
    "between two prices": (
        ASK_A,
        "full bare",
        [
            ("full", HOST_A, 20.0, 1.0),
            ("full", HOST_B, 40.0, 1.0),
            ("bare", HOST_C, 28.0, 1.0),
        ],
        ("far_price", None),
        ("far_price", None),
        ("-", "-"),
        (0, 0, 0),
    ),
    # two sold-out prices of one shop leave the question open, and each of them has its say
    "near two sold-out prices": (
        ASK_A,
        "full bare",
        [
            ("full", HOST_A, 30.0, 1.0, SOLD_OUT),
            ("full", HOST_A, 40.0, 1.0, {"end": SLUG + "-1", **SOLD_OUT}),
            ("bare", HOST_B, 28.0, 1.0),
        ],
        ("stock", None),
        ("served_silent", 2),
        ("-", "3"),
        (0, 0, 0),
    ),
    "near one of two sold-out prices": (
        ASK_A,
        "full bare",
        [
            ("full", HOST_A, 30.0, 1.0, SOLD_OUT),
            ("full", HOST_A, 40.0, 1.0, {"end": SLUG + "-1", **SOLD_OUT}),
            ("bare", HOST_B, 24.0, 1.0),
        ],
        ("stock", None),
        ("far_price", None),
        ("-", "-"),
        (0, 0, 0),
    ),
    # a shop sells it beside the one that states all: another bottle, and so in every shop
    "a silent listing that is another bottle": (
        ASK_A,
        "full bare",
        [
            ("full", HOST_A, 25.0, 1.0, SOLD_OUT),
            ("bare", HOST_A, 20.0, 1.0),
            ("bare", HOST_B, 19.0, 1.0),
        ],
        ("stock", None),
        ("stock", None),
        ("-", "-"),
        (0, 0, 0),
    ),
    "silent on the gender": (
        ASK_MEN,
        "men full",
        [("full", HOST_B, 21.0, 1.0)],
        ("no_offer", None),
        ("served_silent", 0),
        ("-", "2"),
        (0, 0, 0),
    ),
    "an address silent on the gender": (
        ASK_MEN,
        "men",
        [("men", HOST_A, 25.0, 2.0, {"end": SLUG})],
        ("slug_unverified", None),
        ("address_silent", None),
        ("-", "-"),
        (0, 1, 0),
    ),
    # a price that may not be shown still speaks against another one that is far from it: one whose
    # address leaves the asked gender out, and one that only the word lists take ("natural")
    "far from a silent address": (
        ASK_MEN,
        "men",
        [("men", HOST_A, 25.0, 1.0), ("men", HOST_B, 60.0, 1.0, {"end": SLUG})],
        ("served", 0),
        ("far_price", None),
        ("-", "-"),
        (0, 1, 0),
    ),
    # the reason is the first shop's, as for every price
    "far from a silent address, behind a page of another size": (
        ASK_MEN,
        "men",
        [
            ("men", HOST_A, 25.0, 1.0, {"end": MEN_PAGE.replace("100", "50")}),
            ("men", HOST_B, 25.0, 1.0),
            ("men", HOST_C, 60.0, 1.0, {"end": SLUG}),
        ],
        ("served", 1),
        ("slug_unverified", None),
        ("-", "-"),
        (0, 1, 0),
    ),
    # it speaks against a price and never for one: between two others it settles no doubt
    "a silent address between two prices": (
        ASK_MEN,
        "men",
        [
            ("men", HOST_A, 24.0, 1.0),
            ("men", HOST_B, 40.0, 1.0),
            ("men", HOST_C, 30.0, 1.0, {"end": SLUG}),
        ],
        ("far_price", None),
        ("far_price", None),
        ("-", "-"),
        (0, 1, 0),
    ),
    # the one of the word lists has the say that it has without the key
    "a price of the word lists between two prices": (
        ASK_A,
        "full",
        [
            ("full", HOST_A, 24.0, 2.0),
            ("full", HOST_B, 40.0, 1.0),
            ("full", HOST_C, 30.0, 1.5, {"end": SLUG.replace("edp", "natural-edp")}),
        ],
        ("served", 1),
        ("served", 1),
        ("1", "0"),
        (0, 0, 0),
    ),
    "far from a price of the word lists": (
        ASK_A,
        "full",
        [
            ("full", HOST_A, 25.0, 1.0),
            ("full", HOST_B, 60.0, 1.0, {"end": SLUG.replace("edp", "natural-edp")}),
        ],
        ("far_price", None),
        ("far_price", None),
        ("-", "-"),
        (0, 0, 0),
    ),
    # the store key refuses what the word lists serve
    "two genders and none asked": (
        ASK_A,
        "full men women",
        [("full", HOST_A, 25.0, 2.0)],
        ("served", 0),
        ("audience_doubt", None),
        ("-", "-"),
        (2, 0, 0),
    ),
    "a gender that was not asked for": (
        ASK_A,
        "men",
        [("men", HOST_A, 25.0, 2.0)],
        ("audience_doubt", None),
        ("gender_not_asked", None),
        ("-", "-"),
        (1, 0, 0),
    ),
    # "unisex" is no such gender: that listing answers too, after the ones that name none
    "unisex, and nobody asked for a gender": (
        ASK_A,
        "unisex",
        [("unisex", HOST_A, 25.0, 2.0)],
        ("audience_doubt", None),
        ("served", 0),
        ("-", "1"),
        (0, 0, 0),
    ),
    "a listing without a gender before a unisex one": (
        ASK_A,
        "full unisex",
        [("full", HOST_A, 25.0, 2.0), ("unisex", HOST_B, 21.0, 1.0)],
        ("served", 0),
        ("served", 0),
        ("1", "0"),
        (0, 0, 0),
    ),
    # also where one for men is there in another strength: beside the asked one stands "unisex" alone
    "a listing without a gender before a unisex one, and another strength for men": (
        ASK_A,
        "full unisex menedt",
        [("full", HOST_A, 30.0, 2.0), ("unisex", HOST_B, 60.0, 1.0)],
        ("served", 0),
        ("served", 0),
        ("1", "0"),
        (0, 0, 0),
    ),
    # where one for men is there in the asked strength, neither of the two answers
    "a listing without a gender before a unisex one, and one for men": (
        ASK_A,
        "full unisex men",
        [("full", HOST_A, 30.0, 2.0), ("unisex", HOST_B, 60.0, 1.0)],
        ("served", 0),
        ("audience_doubt", None),
        ("-", "-"),
        (2, 0, 0),
    ),
    # one page under both titles, read in either order: the price is that of the first listing
    "a page under two titles": (
        ASK_A,
        "full paged",
        [("full", HOST_A, 25.0, 1.0), ("paged", HOST_A, 25.0, 1.0)],
        ("served", 0),
        ("served", 0),
        ("1", "0"),
        (0, 0, 0),
    ),
    "a page under two titles, the other way round": (
        ASK_A,
        "full paged",
        [("paged", HOST_A, 25.0, 1.0), ("full", HOST_A, 25.0, 1.0)],
        ("served", 1),
        ("served", 1),
        ("1", "0"),
        (0, 0, 0),
    ),
    "a unisex listing where the other one is sold out": (
        ASK_A,
        "full unisex",
        [("full", HOST_A, 25.0, 2.0, SOLD_OUT), ("unisex", HOST_B, 21.0, 1.0)],
        ("stock", None),
        ("served", 1),
        ("-", "1"),
        (0, 0, 0),
    ),
    "a unisex listing far from the sold-out price": (
        ASK_A,
        "full unisex",
        [("full", HOST_A, 40.0, 1.0, SOLD_OUT), ("unisex", HOST_B, 21.0, 1.0)],
        ("stock", None),
        ("stock", None),
        ("-", "-"),
        (0, 0, 0),
    ),
    # that price speaks whatever its shop asks for its unisex one: the same amount, read later ...
    "unisex listings, one of them far from the sold-out price": (
        ASK_A,
        "full unisex",
        [
            ("full", HOST_A, 30.0, 2.0, SOLD_OUT),
            ("unisex", HOST_A, 30.0, 1.9),
            ("unisex", HOST_B, 40.0, 1.5),
            ("unisex", HOST_C, 50.0, 1.0),
        ],
        ("stock", None),
        ("served", 2),
        ("-", "1"),
        (0, 0, 0),
    ),
    # ... or another one, since the first is no longer listed
    "a unisex listing far from the price that was there before": (
        ASK_A,
        "full unisex",
        [
            ("full", HOST_A, 30.0, 3.0),
            ("unisex", HOST_A, 40.0, 1.0),
            ("unisex", HOST_B, 46.0, 0.9),
        ],
        ("left_feed", None),
        ("far_price", None),
        ("-", "-"),
        (0, 0, 0),
    ),
    # and it speaks at every later step, not only at the next one
    "a silent listing far from the price that was there before": (
        ASK_A,
        "full unisex bare",
        [
            ("full", HOST_A, 30.0, 3.0),
            ("unisex", HOST_A, 40.0, 1.0),
            ("bare", HOST_B, 50.0, 0.9),
        ],
        ("left_feed", None),
        ("far_price", None),
        ("-", "-"),
        (0, 0, 0),
    ),
    "two unisex listings that contradict each other": (
        ASK_A,
        "unisex",
        [("unisex", HOST_A, 20.0, 1.0), ("unisex", HOST_B, 40.0, 1.0)],
        ("audience_doubt", None),
        ("far_price", None),
        ("-", "-"),
        (0, 0, 0),
    ),
    # it settles no doubt between two others either
    "a unisex listing between two prices": (
        ASK_A,
        "full unisex",
        [
            ("full", HOST_A, 20.0, 1.0),
            ("full", HOST_B, 40.0, 1.0),
            ("unisex", HOST_C, 28.0, 1.0),
        ],
        ("far_price", None),
        ("far_price", None),
        ("-", "-"),
        (0, 0, 0),
    ),
    # and one that leaves out the strength is silent, whatever else it says; it is asked after the
    # one that states it
    "a unisex listing without the strength": (
        ASK_A,
        "full bareunisex",
        [("bareunisex", HOST_B, 21.0, 1.0)],
        ("no_offer", None),
        ("served_silent", 0),
        ("-", "3"),
        (0, 0, 0),
    ),
    "a unisex listing before a silent one": (
        ASK_A,
        "unisex bare",
        [("unisex", HOST_A, 25.0, 2.0), ("bare", HOST_B, 21.0, 1.0)],
        ("conc_mismatch", None),
        ("served", 0),
        ("-", "1"),
        (0, 0, 0),
    ),
    # but not at a shop that has the other one, whatever its host: that one says it is sold out
    "a unisex listing of the shop that is sold out": (
        ASK_A,
        "full unisex",
        [("full", HOST_A, 25.0, 1.0, SOLD_OUT), ("unisex", HOST_A, 25.0, 1.0)],
        ("stock", None),
        ("stock", None),
        ("-", "-"),
        (0, 0, 0),
    ),
    "a unisex listing of that shop under another host": (
        ASK_A,
        "full unisex",
        [
            ("full", HOST_A, 25.0, 1.0, SOLD_OUT),
            ("unisex", HOST_A.replace("example", "test"), 25.0, 1.0),
        ],
        ("stock", None),
        ("stock", None),
        ("-", "-"),
        (0, 0, 0),
    ),
    # a price that its shop no longer lists is not renewed by a unisex one that was read later
    "a unisex listing that was read later": (
        ASK_A,
        "full unisex beta",
        [
            ("full", HOST_A, 25.0, 1 + 7 / 24),
            ("unisex", HOST_A, 25.0, 1 + 3 / 24, SOLD_OUT),
            ("beta", HOST_A, 30.0, 1.0),
        ],
        ("left_feed", None),
        ("left_feed", None),
        ("-", "-"),
        (0, 0, 0),
    ),
    # where the user typed the word, it is a gender like the others
    "silent on the gender, and unisex was asked for": (
        ASK_UNISEX,
        "unisex full",
        [("full", HOST_B, 21.0, 1.0)],
        ("no_offer", None),
        ("served_silent", 0),
        ("-", "2"),
        (0, 0, 0),
    ),
    "a unisex listing beside one for men": (
        ASK_A,
        "men unisex",
        [("unisex", HOST_A, 25.0, 2.0)],
        ("audience_doubt", None),
        ("gender_not_asked", None),
        ("-", "-"),
        (2, 0, 0),
    ),
    "a strength that only a gender tells": (
        ASK_A,
        "bare women",
        [("bare", HOST_A, 25.0, 2.0)],
        ("conc_mismatch", None),
        ("strength_by_gender", None),
        ("-", "-"),
        (1, 0, 1),
    ),
    # the key has no words for a gift set: the word lists read it
    "a gift set": (
        ASK_SET,
        "set",
        [("set", HOST_A, 25.0, 1.0), ("set", HOST_B, 24.0, 1.4)],
        ("served", 0),
        ("served", 0),
        ("1", "0"),
        (0, 0, 0),
    ),
    # by the key two houses would answer: the word lists, which leave the shop's own one out
    "under a shop's own brand": (
        ASK_MEN,
        "men own",
        [("men", HOST_A, 25.0, 2.0), ("own", HOST_B, 18.0, 1.0)],
        ("served", 0),
        ("served", 0),
        ("1", "0"),
        (0, 0, 0),
    ),
    # then nothing stays of the store key's reading, by which the pages for men and for women take
    # the silent page's answer away, and not its count of what it held back
    "under a shop's own brand, with pages for men and women": (
        ASK_A,
        "full gallery women",
        [
            ("full", HOST_A, 25.0, 2.0),
            ("full", HOST_B, 24.0, 1.0, {"end": MEN_PAGE}),
            ("full", HOST_C, 23.0, 1.0, {"end": WOMEN_PAGE}),
        ],
        ("served", 0),
        ("served", 0),
        ("1", "0"),
        (0, 0, 0),
    ),
    # two spellings of a house are one house by the key, and two again by the word lists
    "a house in two spellings": (
        ASK_A,
        "full joined",
        [("full", HOST_A, 25.0, 2.0)],
        ("house_ambiguous", None),
        ("served", 0),
        ("-", "0"),
        (0, 0, 0),
    ),
    "a house in two spellings, and a shop's own brand": (
        ASK_A,
        "full joined gallery",
        [("full", HOST_A, 25.0, 2.0)],
        ("house_ambiguous", None),
        ("house_ambiguous", None),
        ("-", "-"),
        (0, 0, 0),
    ),
}
#: The same for prices of more than seven days: whether ENABLE_SV0_PRICE_LIFE is on, the offers, the
#: answer of the word lists, that of the store key, and what the count's line says of the two.
AGES = {
    # too old to be shown, a price that states all still speaks against a silent listing
    "far from an old price": (
        None,
        [("full", HOST_A, 40.0, 9.0), ("bare", HOST_B, 21.0, 1.0)],
        ("age", None),
        ("far_price", None),
        ("-", "-"),
    ),
    "near an old price": (
        None,
        [("full", HOST_A, 25.0, 9.0), ("bare", HOST_B, 21.0, 1.0)],
        ("age", None),
        ("served_silent", 1),
        ("-", "3"),
    ),
    # but no price at all comes from a shop that has the listing which states all
    "an old price and a young silent listing of that shop": (
        None,
        [
            ("full", HOST_A, 25.0, 9.0),
            ("bare", HOST_A.replace("example", "test"), 25.0, 1.0),
        ],
        ("age", None),
        ("age", None),
        ("-", "-"),
    ),
    "an old price beside one that states as much": (
        None,
        [("full", HOST_A, 40.0, 9.0), ("full", HOST_B, 21.0, 1.0)],
        ("served", 1),
        ("served", 1),
        ("1", "0"),
    ),
    "an old price beside a young one, and older prices may be shown": (
        "true",
        [("full", HOST_A, 40.0, 9.0), ("full", HOST_B, 21.0, 1.0)],
        ("served", 1),
        ("served", 1),
        ("1", "0"),
    ),
    "two old prices": (
        None,
        [("full", HOST_A, 25.0, 9.0), ("bare", HOST_B, 21.0, 9.0)],
        ("age", None),
        ("age", None),
        ("-", "-"),
    ),
    # an older price of the perfume goes before a young one of a listing that may be another
    "an old price before a young silent listing": (
        "true",
        [("full", HOST_A, 25.0, 9.0), ("bare", HOST_B, 21.0, 1.0)],
        (OLD, 0),
        (OLD, 0),
        ("1", "0"),
    ),
    "an old silent listing": (
        "true",
        [("bare", HOST_B, 21.0, 9.0)],
        ("no_offer", None),
        ("served_silent", 0),
        ("-", "3"),
    ),
    # a silent listing that contradicts the others takes no answer away
    "an old price and a young silent listing far from it": (
        "true",
        [("full", HOST_A, 40.0, 9.0), ("bare", HOST_B, 21.0, 1.0)],
        (OLD, 0),
        (OLD, 0),
        ("1", "0"),
    ),
    # and no older one is looked for where a young silent listing contradicts them
    "an old silent listing beside a young one that is far off": (
        "true",
        [
            ("full", HOST_A, 40.0, 9.0, SOLD_OUT),
            ("bare", HOST_B, 21.0, 1.0),
            ("bare", HOST_C, 38.0, 9.0),
        ],
        ("stock", None),
        ("far_price", None),
        ("-", "-"),
    ),
    # the same for a listing that says "unisex": an old price speaks against it, and goes before it
    "a unisex listing far from an old price": (
        None,
        [("full", HOST_A, 40.0, 9.0), ("unisex", HOST_B, 21.0, 1.0)],
        ("age", None),
        ("far_price", None),
        ("-", "-"),
    ),
    "a unisex listing near an old price": (
        None,
        [("full", HOST_A, 25.0, 9.0), ("unisex", HOST_B, 21.0, 1.0)],
        ("age", None),
        ("served", 1),
        ("-", "1"),
    ),
    # what speaks is the price that its shop asked, and not the crossed-out one beside it
    "unisex listings near an old price beside a crossed-out one": (
        None,
        [
            ("full", HOST_A, 44.0, 8.0, {"lvs": "sale"}),
            ("full", HOST_A, 84.0, 8.0, {"lvs": "list"}),
            ("unisex", HOST_B, 35.0, 1.0),
            ("unisex", HOST_C, 36.0, 0.5),
        ],
        ("age", None),
        ("served", 3),
        ("-", "1"),
    ),
    # where nobody knows which of its two prices it is, both speak
    "a unisex listing near one of two old prices of a shop": (
        None,
        [
            ("full", HOST_A, 44.0, 8.0),
            ("full", HOST_A, 84.0, 8.0, {"end": SLUG + "-1"}),
            ("unisex", HOST_B, 36.0, 1.0),
        ],
        ("age", None),
        ("far_price", None),
        ("-", "-"),
    ),
    "an old price before a young unisex listing": (
        "true",
        [("full", HOST_A, 25.0, 9.0), ("unisex", HOST_B, 21.0, 1.0)],
        (OLD, 0),
        (OLD, 0),
        ("1", "0"),
    ),
    "an old unisex listing": (
        "true",
        [("unisex", HOST_B, 21.0, 9.0)],
        ("no_offer", None),
        (OLD, 0),
        ("-", "1"),
    ),
    # no older price settles a doubt between younger ones
    "an old silent listing beside a young doubt": (
        "true",
        [
            ("full", HOST_A, 40.0, 1.0, SOLD_OUT),
            ("bare", HOST_B, 21.0, 1.0),
            ("bare", HOST_C, 38.0, 9.0),
        ],
        ("stock", None),
        ("stock", None),
        ("-", "-"),
    ),
    "between two silent listings": (
        "true",
        [
            ("bare", HOST_A, 20.0, 1.0),
            ("bare", HOST_B, 40.0, 1.0),
            ("bare", HOST_C, 28.0, 9.0),
        ],
        ("no_offer", None),
        ("far_price", None),
        ("-", "-"),
    ),
    "a silent listing between two that state all": (
        "true",
        [
            ("full", HOST_A, 20.0, 1.0),
            ("full", HOST_B, 40.0, 1.0),
            ("bare", HOST_C, 28.0, 9.0),
        ],
        ("far_price", None),
        ("far_price", None),
        ("-", "-"),
    ),
}

#: with ENABLE_SV0_OLD_WITNESS: a price of 8 to 14 days speaks at the step of its own listing, as a young
#: one does. As above; the two answers of the store key are "apply_silent" and "apply". Where an address
#: is silent, the question is the one for men
WARNED = {
    "as asked, far": (
        None,
        [("full", HOST_A, 40.0, 9.0), ("full", HOST_B, 21.0, 1.0)],
        ("far_price", None),
        ("far_price", None),
        ("far_price", None),
    ),
    "as asked, near": (
        None,
        [("full", HOST_A, 30.0, 9.0), ("full", HOST_B, 21.0, 1.0)],
        ("served", 1),
        ("served", 1),
        ("served", 1),
    ),
    # one that only the word lists take ("natural")
    "by the word lists, far": (
        None,
        [
            ("full", HOST_A, 25.0, 1.0),
            ("full", HOST_B, 60.0, 9.0, {"end": SLUG.replace("edp", "natural-edp")}),
        ],
        ("far_price", None),
        ("far_price", None),
        ("far_price", None),
    ),
    "unisex, far": (
        None,
        [("unisex", HOST_A, 40.0, 9.0), ("unisex", HOST_B, 21.0, 1.0)],
        ("no_offer", None),
        ("far_price", None),
        ("far_price", None),
    ),
    "unisex, near": (
        None,
        [("unisex", HOST_A, 30.0, 9.0), ("unisex", HOST_B, 21.0, 1.0)],
        ("no_offer", None),
        ("served", 1),
        ("served", 1),
    ),
    "silent, far": (
        None,
        [("bare", HOST_A, 40.0, 9.0), ("bare", HOST_B, 21.0, 1.0)],
        ("no_offer", None),
        ("far_price", None),
        ("only_silent", None),
    ),
    # neither speaks for a price: not the silent address for one that is far from the older price ...
    "a silent address between a price and an older one": (
        None,
        [
            ("men", HOST_A, 21.0, 1.0),
            ("men", HOST_B, 40.0, 9.0),
            ("men", HOST_C, 30.0, 1.0, {"end": SLUG}),
        ],
        ("far_price", None),
        ("far_price", None),
        ("far_price", None),
    ),
    # ... nor the older price for one that is far from the silent address
    "an older price between a price and a silent address": (
        None,
        [
            ("men", HOST_A, 21.0, 1.0),
            ("men", HOST_B, 30.0, 9.0),
            ("men", HOST_C, 40.0, 1.0, {"end": SLUG}),
        ],
        ("served", 0),
        ("far_price", None),
        ("far_price", None),
    ),
    # ... nor the silent address where it is an older price itself
    "an older silent address between a price and an older one": (
        None,
        [
            ("men", HOST_A, 21.0, 1.0),
            ("men", HOST_B, 40.0, 9.0),
            ("men", HOST_C, 30.0, 9.0, {"end": SLUG}),
        ],
        ("far_price", None),
        ("far_price", None),
        ("far_price", None),
    ),
    # nor does it speak for one that is far from a younger silent address
    "an older silent address between a price and a silent address": (
        None,
        [
            ("men", HOST_A, 21.0, 1.0),
            ("men", HOST_B, 40.0, 1.0, {"end": SLUG}),
            ("men", HOST_C, 30.0, 9.0, {"end": SLUG}),
        ],
        ("served", 0),
        ("far_price", None),
        ("far_price", None),
    ),
    # it warns all the same
    "a price far from an older silent address": (
        None,
        [("men", HOST_A, 21.0, 1.0), ("men", HOST_B, 40.0, 9.0, {"end": SLUG})],
        ("served", 0),
        ("far_price", None),
        ("far_price", None),
    ),
    # and what it holds back opens no longer look
    "no longer look after an older silent address": (
        "true",
        [
            ("men", HOST_A, 20.0, 1.0),
            ("men", HOST_B, 29.0, 9.0),
            ("men", HOST_C, 45.0, 10.0, {"end": SLUG}),
            ("men", SHOPS[3], 44.0, 11.0),
        ],
        ("served", 0),
        ("far_price", None),
        ("far_price", None),
    ),
    # both together may say more than each of them
    "a silent address and an older price": (
        None,
        [
            ("men", HOST_A, 30.0, 0.5),
            ("men", HOST_B, 44.0, 1.0),
            ("men", HOST_C, 62.0, 1.0, {"end": SLUG}),
            ("men", SHOPS[3], 58.0, 9.0),
        ],
        ("served", 0),
        ("served", 1),
        ("served", 1),
    ),
    # the listings of a later step say nothing against those of an earlier one, whatever their age
    "a unisex one against one that says no more than was asked": (
        None,
        [("unisex", HOST_A, 40.0, 9.0), ("full", HOST_B, 21.0, 1.0)],
        ("served", 1),
        ("served", 1),
        ("served", 1),
    ),
    # what is held back ends the steps, as every doubt does
    "no later step after it": (
        None,
        [
            ("full", HOST_A, 30.0, 1.0),
            ("full", HOST_B, 46.0, 9.0),
            ("unisex", HOST_C, 32.0, 1.0),
        ],
        ("far_price", None),
        ("far_price", None),
        ("far_price", None),
    ),
    # and it opens no longer look, in which an older price could be shown
    "no longer look after it": (
        "true",
        [
            ("unisex", HOST_A, 20.0, 1.0),
            ("unisex", HOST_B, 29.0, 9.0),
            ("unisex", HOST_C, 45.0, 10.0),
            ("unisex", SHOPS[3], 44.0, 11.0),
        ],
        ("no_offer", None),
        ("far_price", None),
        ("far_price", None),
    ),
}

#: what "apply" says in the cases where "apply_silent" asks a silent listing: it shows no price there.
#: In all the others the two say the same
FULL_ONLY = {
    "a silent listing": "only_silent",
    "near the sold-out price": "stock",
    "near two sold-out prices": "stock",
    "near one of two sold-out prices": "stock",
    "a twin that the word lists refuse": "only_silent",
    "silent on the gender": "only_silent",
    "a unisex listing without the strength": "only_silent",
    "silent on the gender, and unisex was asked for": "only_silent",
    "a silent listing far from the price that was there before": "left_feed",
    "far from an old price": "age",
    "near an old price": "age",
    "an old silent listing": "only_silent",
    "an old silent listing beside a young one that is far off": "stock",
    "between two silent listings": "only_silent",
}


def _by(word, case, answer):
    """The answer of the store key with this word. ``answer``: that of "apply_silent"."""
    if word == "apply" and case in FULL_ONLY:
        return FULL_ONLY[case], None
    return answer


@pytest.fixture(scope="module")
def _loop():
    """ONE event loop for the file: every loop takes two local ports of the machine, and they stay
    closed for two minutes after it."""
    with asyncio.Runner() as runner:
        yield lambda main: runner.run(main, context=contextvars.copy_context())


@pytest.fixture(autouse=True)
def _env(monkeypatch, _loop):
    import app.main  # noqa: F401  (FIRST: the dotenv-override hazard, as tests/test_sv0_match.py)

    switches = {HOOK_SWITCH, EARLY_SWITCH, SIZE_SWITCH, STASH_SWITCH}
    switches |= {LIFE_SWITCH, LOWEST_SWITCH, WITNESS_SWITCH}
    for name in sorted(switches.union(CLEARED_ENV)):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(asyncio, "run", _loop)
    yield


#: the rules of the step's older files (tests/test_sv0_early_read.py names them) that hold with
#: "apply" but for the step's words: the words, question by question ("first/second product"
#: where the second is one too). All but the word is as the rule says, H23b
CHANGED = {
    # a listing that is no such bottle is another product: nothing of it is looked at
    "match.r12": "no_candidate pack_word pack_word pack_word no_candidate no_candidate"
    " no_candidate served",
    "match.r13": "no_candidate",
    "match.r54": "no_candidate",
    "offer.r25": "no_candidate not_showable",
    # the same where the text names a house that the listing is not of, or no house
    "match.r40": "no_candidate slug_unverified",
    "match.r41": "no_candidate",
    "match.r89": "no_candidate",
    "match.r98": "no_candidate no_candidate",
    # the gender has more words
    "match.r07": "audience_doubt gender_not_asked served served gender_not_asked",
    "match.r83": "raw_slot_mismatch/raw_slot_mismatch raw_slot_mismatch/served"
    " gender_not_asked/served served/served",
    "offer.r51": "address_silent",
    # a broken row may state anything
    "match.r97": "audience_doubt",
    # 100 ml for twice the price of 50 ml
    "match.r86": "title_size pack_price title_size served",
}
#: the rules whose shop writes a town of its own behind the house: the key has a closed list of
#: such spellings. They hold once this one stands in it, H23c
TOWNS = {
    "match.r02": "testhousealpha",
    "match.r05": "testhouseknown",
    "match.r45": "testhouse",
}
#: the one rule with another answer: H24
OTHERWISE = {"match.r85"}


# ---------------------------------------------------------------------------
# the harness
# ---------------------------------------------------------------------------


def _hook(mp):
    """The step's module, with no read and no count of another row in its places."""
    mod = _mod()
    assert hasattr(
        mod, "SV0_KEY_SWITCH"
    ), "the step does not know ENABLE_KB_KEY_SERVE (CK2b-P2-6)"
    assert _present(
        READING
    ), "app/services/stored_price_key.py does not exist (CK2b-P2-6)"
    mp.setattr(mod, "_INFLIGHT", {"n": 0})
    mp.setattr(mod, "_EARLY_INFLIGHT", {"n": 0})
    mp.setattr(mod, "_COUNT_PLACE", threading.Lock())
    return mod


def _mode(mp, value):
    if value is None:
        mp.delenv(HOOK_SWITCH, raising=False)
    else:
        mp.setenv(HOOK_SWITCH, value)


def _page(which, host, path="products", end=None):
    return "https://%s/%s/%s" % (host, path, end or LISTINGS[which][-1])


def _shelf(listings, *offers, now=NOW):
    """A store with these listings and these offers (see CASES)."""
    store, sizes = Store(), {}
    for text in listings.split():
        which, *row = text.split(":")
        brand, pid, title, strength, gender, _end = LISTINGS[which]
        store.product(pid, brand, title, conc=strength, audience=gender)
        size, strength = (*row, *("100", strength)[len(row) :])
        sizes[which] = store.variant(pid, size=int(size), conc=strength)
    for which, host, amount, days, *more in offers:
        more = dict(*more)
        page = {part: more.pop(part) for part in ("path", "end") if part in more}
        given = {"amount": amount, "days": days, "now": now, **more}
        store.offer(sizes[which], host, _page(which, host, **page), **given)
    return store


def _price(which, host, amount, days, now=NOW):
    """The price of an offer, as the step ships it."""
    title, url = LISTINGS[which][2], _page(which, host)
    given = {"title": title, "days": days, "now": now}
    return _price_f(amount=amount, host=host, url=url, **given)


FAULTS = ("[SV0K] reading failed", "[SV0K] not started")


def _counting():
    return [t for t in threading.enumerate() if t.name == "sv0-count"]


#: the line of a price whose listing does not say just what was asked (tests/test_sv0_before_apply.py)
SHOWN = "[SV0K] shown: unsaid="
#: the line of an answer that came from a second look: the word that led to it. Its rows, and the
#: switch without which there is none, stand in tests/test_sv0_apostrophe.py
AGAIN = "[SV0K] again: "
APOSTROPHE_SWITCH = "ENABLE_SV0_APOSTROPHE"


def _lines(caplog):
    """Every other line of the hook, once the count has ended. A fault is a warning, no other line is."""
    for thread in _counting():
        thread.join(10.0)
        assert not thread.is_alive(), "the count never ended"
    mine = [r for r in caplog.records if r.getMessage().startswith("[SV0K]")]
    for record in mine:
        fault = record.getMessage().startswith(FAULTS)
        assert record.levelno == (logging.WARNING if fault else logging.INFO), record
    lines = [record.getMessage() for record in mine]
    numbers = [text for text in lines if text.startswith(SHOWN)]
    # only a price by the store key has such a line: with any other word there is none
    word = os.getenv(HOOK_SWITCH, "").strip().lower()
    assert word in WORDS or not numbers, (word, numbers)
    lines = [text for text in lines if text not in numbers]
    return [text for text in lines if not text.startswith(AGAIN)]


def _again(lines):
    """The words of the lines that tell a second look. Without a word of the store key, or without the
    switch for the signs, there is no such line."""
    words = [text[len(AGAIN) :] for text in lines if text.startswith(AGAIN)]
    key = os.environ.get(HOOK_SWITCH, "").strip().lower()
    sign = os.environ.get(APOSTROPHE_SWITCH, "").strip().lower()
    reads = key in ("dry", *WORDS) and sign in ("true", "1", "yes", "on")
    assert reads or not words, (key, sign, words)
    return words


def _go(mp, caplog, mod, mode, store=None, *, own=None, wait=True, looks=False, **kw):
    """One comparison through the step with the switch at ``mode`` (default question: ASK_A and a
    camera product), and the end of its count. ``own``: the client that a count reads with, or
    the fault that building it raises. ``looks``: the row itself reads the words of the second looks
    (``again``); in every other row there is none."""
    _mode(mp, mode)
    store = store if store is not None else _store_f()
    own = own if own is not None else FakeClient(store)

    def _client():
        if isinstance(own, BaseException):
            raise own
        return own

    mp.setattr(mod, "_early_client", _client)
    out = _run(mp, caplog, mod, store, **kw)
    out.own, out.keys = own, _lines(caplog) if wait else None
    said = [record.getMessage() for record in caplog.records]
    out.again = _again(said) if wait else None
    assert looks or not out.again, out.again
    return out


def _answers(out, offers, want, now=NOW):
    """The step's word, and the price of the offer that it serves or a product left alone."""
    word, number = want
    assert out.reasons() == (word, "vision"), out.lines
    if number is None:
        assert out.pd[0]["price"] is None and out.pd[0]["retailer"] is None
    else:
        price = _price(*offers[number][:4], now=now)
        assert out.pd[0]["price"] == price, (out.pd[0]["price"], out.lines)
        assert out.pd[0]["best_price"] == price["amount"]
        assert out.pd[0]["retailer"] == price["retailer"]


def _fields(text):
    """The fields of a count's line. It names no perfume, shop, address or price."""
    found = COUNTED.match(text)
    assert found, text
    assert not [word for word in PRIVATE if word in text.lower()], text
    return found.groups()


CAMERA = ("vision", "-", "-", "-")


def _says(
    today,
    by_key,
    same="-",
    unsaid="-",
    held=(0, 0, 0),
    fault="-",
    ms=0,
    second=CAMERA,
    twice=(ANY, ANY),
):
    """The fields that a count's line should have. No row here holds a pack: see
    tests/test_ck2b_p2_6_pack_price.py. ``twice``: see tests/test_sv0_before_apply.py.
    """
    counts = map(str, (*held, 0, 0))
    return (today, by_key, same, unsaid, *second, *counts, fault, *twice, str(ms))


def _counts(out, *want):
    """One line of the count, with these fields; and nothing else went wrong."""
    assert [_fields(text) for text in out.keys] == [_says(*want)], out.keys
    assert out.warnings == [] and out.errors == []


def _places(mod):
    """The live reads, the early reads and whether a count holds its place."""
    return mod._INFLIGHT["n"], mod._EARLY_INFLIGHT["n"], mod._COUNT_PLACE.locked()


POINTS = ("__init__", "key", "house", "product", "beside", "twins", "rank", "address")


def _faulty(mp, where, word="Ember"):
    """The reading raises at ``where`` for the question that holds ``word``."""
    from app.services import stored_price_key as reading

    real = getattr(reading.KeyReading, where)

    class _Faulty(reading.KeyReading):
        def __init__(self, name, *args, **kw):
            self.hit = word in name
            if self.hit and where == "__init__":
                raise RuntimeError(SAYS)
            super().__init__(name, *args, **kw)

    def _method(self, *args, **kw):
        if self.hit:
            raise RuntimeError(SAYS)
        return real(self, *args, **kw)

    if where != "__init__":
        setattr(_Faulty, where, _method)
    mp.setattr(reading, "KeyReading", _Faulty)


#: where the step judges the offers by the key
STEPS = ("_by_steps", "_held_back", "_warns")


def _broken(mp, mod, name, word="Ember"):
    """The step raises in this function for the question that holds ``word``."""
    real = getattr(mod, name)

    def _breaks(*args):
        if word in repr(args):
            raise RuntimeError(SAYS)
        return real(*args)

    mp.setattr(mod, name, _breaks)


def _missing(mp):
    """The reading's module cannot be imported."""
    from app import services

    mp.delattr(services, "stored_price_key", raising=False)
    mp.setitem(sys.modules, READING, None)


def _reads(products, hosts):
    """The reads of the question ASK_A: the products by name and by id, the sizes of ``products``,
    their offers, the shops, and when each shop was last read."""
    words = ["%alpha%", "%ember%", "%nine%", "%testhouse%"]
    since = ["gte", "last_seen", "2026-11-12T06:00:00Z"]
    return [
        ("kb_products", [["ilike", "name", word] for word in words]),
        ("kb_products", [["ilike", "id", word] for word in words]),
        ("kb_variants", [["in_", "product_id", products]]),
        ("kb_offers", [["in_", "variant_id", [i + "|100" for i in products]], since]),
        ("kb_merchants", [["in_", "host", hosts]]),
        *[("kb_offers", [["eq", "merchant_id", host]]) for host in hosts],
    ]


def _asked(client):
    return [(query["table"], query["filters"]) for query in client.queries]


def _pending(host):
    """The live search found the perfume at ``host`` alone, out of stock at the asked size."""
    price = {"amount": None, "currency": "BHD", "unavailable": True}
    price.update(reason="size_mismatch", size="100ml")
    gone = {STASH: {"in_stock": False, "host": host, "size_ml": 100}}
    return [_pd(ASK_A, price=price, **gone), _pd(OTHER)]


# ---------------------------------------------------------------------------
# off
# ---------------------------------------------------------------------------


def _by_both():
    """A store that the two readings answer from different shops, and with different reads."""
    _ask, listings, offers, *_rest = CASES["a title that says more than its columns"]
    return _shelf(listings, *offers)


def rule_h01(mp, caplog, mod):
    from app import services

    loads, fired = [], []

    class _Watch:
        """Notes every search for the reading's module and finds nothing."""

        @staticmethod
        def find_spec(name, path=None, target=None):
            if name == READING:
                loads.append(name)
            return None

    mp.delitem(sys.modules, READING, raising=False)
    mp.delattr(services, "stored_price_key", raising=False)
    mp.setattr(sys, "meta_path", [_Watch, *sys.meta_path])
    for name in (
        "_by_key",
        "_said",
        "_warns",
        "_by_steps",
        "_held_back",
        "_key_faults",
        "_key_failed",
        "_in_doubt",
        "_count_plan",
        "_start_count",
        "_count",
        "_log_count",
        "_no_count",
        "_COUNT_PLACE",
        "_Timed",
        "_smaller",
        "_pack",
        "_asked_twice",
        "_in_order",
        "_twice",
        "_say_hidden",
    ):
        mp.setattr(mod, name, _Loud(fired, name))
    for value in OFF:
        out = _go(mp, caplog, mod, value, _by_both())
        _served(out, 0, _price("full", HOST_A, 25.0, 2.0))
        assert out.lines == ["[SV0] slots=1 served=1 r0=served r1=vision ms=0"], value
        assert _asked(out.client) == _reads([F_ID], [HOST_A]), value
        assert out.own.tables == [] and out.keys == [] and out.warnings == [], value
        assert loads == [] and READING not in sys.modules and fired == [], (
            value,
            loads,
            fired,
        )


def rule_h02(mp, caplog, mod):
    assert mod.SV0_KEY_SWITCH == HOOK_SWITCH
    counted, served = (HOST_A, 1), (HOST_B, 0)
    words = {"dry": counted, " DRY ": counted, "apply": served, "Apply\n": served}
    for value, want in words.items():
        out = _go(mp, caplog, mod, value, _by_both())
        assert (out.pd[0]["retailer"], len(out.keys)) == want, (value, out.keys)
    silent = _shelf("full bare", ("bare", HOST_B, 21.0, 1.0))
    for value, word in (
        ("Apply\n", "only_silent"),
        ("apply_silent", "served_silent"),
        (" Apply_Silent ", "served_silent"),
    ):
        out = _go(mp, caplog, mod, value, silent)
        assert (out.r0, out.keys) == (word, []), (value, out.lines)
    # the main switch off: this one is not even read
    seen, real = [], os.getenv
    _mode(mp, "apply")
    with mp.context() as m:
        m.setattr(os, "getenv", lambda name, *a: seen.append(name) or real(name, *a))
        out = _run(m, caplog, mod, _store_f(), switch=None)
    assert SWITCH in seen and HOOK_SWITCH not in seen, seen
    assert out.client.tables == [] and out.lines == [] and out.pd[0]["price"] is None


# ---------------------------------------------------------------------------
# dry
# ---------------------------------------------------------------------------


def rule_h03(mp, caplog, mod, case):
    ask, listings, offers, today, by_key, compared, held = CASES[case]
    store = _shelf(listings, *offers)
    off = _go(mp, caplog, mod, None, store, **_no_house(ask))
    _answers(off, offers, today)
    out = _go(mp, caplog, mod, "dry", store, **_no_house(ask))
    assert _snap(out.pd) == _snap(off.pd) and out.lines == off.lines, out.lines
    assert out.client.queries == off.client.queries, "the step reads as today"
    _counts(out, today[0], by_key[0], *compared, held)
    assert _places(mod) == (0, 0, False)
    # the count reads what "apply_silent" reads
    on = _go(mp, caplog, mod, "apply_silent", store, **_no_house(ask))
    assert out.own.queries == on.client.queries


def rule_h04(mp, caplog, mod):
    # two questions, one line
    both = {
        "products": [_prod(ASK_A), _prod(QH_BETA)],
        "explicit_pair": (ASK_A, QH_BETA),
    }
    pd = [_pd(ASK_A), _pd(QH_BETA)]
    out = _go(mp, caplog, mod, "dry", _pair_store(), pd=pd, **both)
    assert out.reasons() == ("served", "served")
    assert [_fields(text) for text in out.keys] == [
        _says("served", "served", "1", "0", second=("served", "served", "1", "0"))
    ]
    # what the second one holds back is counted too
    store = _shelf(
        "beta men unisex",
        ("beta", HOST_A, 30.0, 1.0),
        ("unisex", HOST_B, 25.0, 2.0),
    )
    both = {
        "products": [_prod(QH_BETA), _prod(ASK_A)],
        "explicit_pair": (QH_BETA, ASK_A),
    }
    pd = [_pd(QH_BETA), _pd(ASK_A)]
    out = _go(mp, caplog, mod, "dry", store, pd=pd, **both)
    second = ("audience_doubt", "gender_not_asked", "-", "-")
    assert [_fields(text) for text in out.keys] == [
        _says("served", "served", "1", "0", (2, 0, 0), second=second)
    ]


def rule_h04b(mp, caplog, mod):
    # "the same" is the shop and the price. Here the store has moved on between the two reads
    for host, amount, same in (
        (HOST_A, 25.0, "1"),
        (HOST_A, 26.0, "0"),
        (HOST_B, 25.0, "0"),
    ):
        own = FakeClient(_shelf("full", ("full", host, amount, 2.0)))
        out = _go(mp, caplog, mod, "dry", own=own)
        _served(out, 0, _price_f())
        _counts(out, "served", "served", same, "0")


def rule_h05(mp, caplog, mod):
    # the reading faults at any of its points, or its module is missing
    for where in (*POINTS, None):
        with mp.context() as m:
            if where is None:
                _missing(m)
            else:
                _faulty(m, where)
            out = _go(m, caplog, mod, "dry")
        _served(out, 0, _price_f())
        kind = "ModuleNotFoundError" if where is None else "RuntimeError"
        # the count went back to the word lists, as "apply" would
        _counts(out, "served", "served", "1", "0", (0, 0, 0), kind)
        assert _places(mod) == (0, 0, False), where


def rule_h06(mp, caplog, mod):
    # the count's own read faults: no client, a query, an odd answer, a fault of another kind
    store = _store_f()
    for own, kind in (
        (OSError(SAYS), "OSError"),
        (
            FakeClient(store, raising={("kb_offers", 1): RuntimeError(SAYS)}),
            "RuntimeError",
        ),
        (FakeClient(store, data_override={("kb_products", 1): None}), "ValueError"),
        (FakeClient(store, raising={("kb_products", 1): _Panic(SAYS)}), "_Panic"),
    ):
        out = _go(mp, caplog, mod, "dry", store, own=own)
        _served(out, 0, _price_f())
        _counts(out, "served", "read_failed", "-", "-", (0, 0, 0), kind)
        assert _places(mod) == (0, 0, False), kind


def rule_h07(mp, caplog, mod):
    # the count's own time limit: no query starts after it, and an answer after it is none
    assert mod.SV0_COUNT_SECONDS == 1.5

    class _Late(FakeClient):
        """A store that takes ``seconds`` over the query number ``nth``."""

        def table(self, name):
            if len(self.tables) + 1 == nth:
                mp.setattr(mod, "_monotonic", lambda: MONO + seconds)
            return super().table(name)

    for nth, seconds, asked, want in (
        (2, 2.0, 2, ("timeout", "-", "-", (0, 0, 0), "TimeoutError", 2000)),
        (6, 2.0, 6, ("timeout", "-", "-", (0, 0, 0), "TimeoutError", 2000)),
        (6, 1.5, 6, ("served", "1", "0", (0, 0, 0), "-", 1500)),
    ):
        out = _go(mp, caplog, mod, "dry", own=_Late(_store_f()))
        _served(out, 0, _price_f())
        _counts(out, "served", *want)
        assert len(out.own.tables) == asked, (nth, out.own.tables)
        assert _places(mod) == (0, 0, False), (nth, seconds)
    # it has as long for each bottle that it asks for, and nothing for one without a clear question
    unclear = "Testhouse Beta Quiet Harbour EDP"
    for other, today, nth, seconds, asked, words in (
        (QH_BETA, "served", 7, 3.0, 12, "served served"),
        (QH_BETA, "served", 7, 3.25, 7, "timeout timeout"),
        (unclear, "asked_no_size", 2, 1.5, 6, "served -"),
        (unclear, "asked_no_size", 2, 1.75, 2, "timeout timeout"),
    ):
        pair = {
            "products": [_prod(ASK_A), _prod(other)],
            "explicit_pair": (ASK_A, other),
        }
        own, pd = _Late(_pair_store()), [_pd(ASK_A), _pd(other)]
        out = _go(mp, caplog, mod, "dry", _pair_store(), own=own, pd=pd, **pair)
        assert out.reasons() == ("served", today) and len(out.keys) == 1
        said, ms = _fields(out.keys[0]), str(int(seconds * 1000))
        assert (said[1], said[5], said[-1]) == (*words.split(), ms), (seconds, said)
        assert len(own.tables) == asked, (other, seconds, own.tables)


class _Slow(FakeClient):
    """A store that answers when it is let go, ten seconds later at most."""

    def __init__(self, store):
        super().__init__(store)
        self.begun, self.held = threading.Event(), Held()

    def table(self, name):
        self.begun.set()
        self.held()
        return super().table(name)


def rule_h08(mp, caplog, mod):
    # the comparison does not wait for its count; meanwhile the live places are all free, and the
    # count of another comparison is left out
    slow, other = _Slow(_store_f()), FakeClient(_store_f())
    try:
        out = _go(mp, caplog, mod, "dry", own=slow, wait=False)
        _served(out, 0, _price_f())
        assert slow.begun.wait(10.0) and len(_counting()) == 1
        assert _places(mod) == (0, 0, True)
        mod._INFLIGHT["n"] = 1  # a live read of a third comparison
        out = _go(mp, caplog, mod, "dry", own=other, wait=False)
        _served(out, 0, _price_f())
        assert _places(mod) == (1, 0, True) and other.tables == []
    finally:
        slow.held.let_go()
        lines = _lines(caplog)
    assert [_fields(text) for text in lines] == [
        _says("served", "busy"),
        _says("served", "served", "1", "0"),
    ]
    assert _places(mod) == (1, 0, False)


def rule_h09(mp, caplog, mod):
    # live reads of other comparisons that began while this one was answered: beside two of them,
    # of either kind, the count is left out; it never takes, gives or waits for a place of theirs
    assert (mod.SV0_MAX_INFLIGHT, mod.SV0_MAX_EARLY_INFLIGHT) == (2, 2)
    real = mod._count_plan
    for step, early, word in (
        (2, 0, "busy"),
        (1, 1, "busy"),
        (0, 2, "busy"),
        (1, 0, "served"),
        (0, 1, "served"),
    ):

        def _plan(*args, step=step, early=early):
            mod._INFLIGHT["n"], mod._EARLY_INFLIGHT["n"] = step, early
            return real(*args)

        with mp.context() as m:
            m.setattr(mod, "_INFLIGHT", {"n": 0})
            m.setattr(mod, "_EARLY_INFLIGHT", {"n": 0})
            m.setattr(mod, "_count_plan", _plan)
            out = _go(m, caplog, mod, "dry")
            assert _places(mod) == (step, early, False)
        _served(out, 0, _price_f())
        counted = word == "served"
        _counts(out, "served", word, *(("1", "0") if counted else ("-", "-")))
        assert bool(out.own.tables) is counted, (step, early)


def rule_h10(mp, caplog, mod):
    # no thread for the count: one warning, or none where that line fails too
    real = threading.Thread.start

    def _start(thread):
        if thread.name == "sv0-count":
            raise RuntimeError(SAYS)
        return real(thread)

    for no_line in (False, True):
        with mp.context() as m:
            m.setattr(threading.Thread, "start", _start)
            if no_line:
                m.setattr(mod.logger, "warning", _raise(ValueError))
            out = _go(m, caplog, mod, "dry")
        _served(out, 0, _price_f())
        assert out.keys == ([] if no_line else ["[SV0K] not started: RuntimeError"])
        assert out.own.tables == [] and _places(mod) == (0, 0, False)


def rule_h11(mp, caplog, mod):
    # without an answer of the step there is nothing to compare: no count
    store, starts, real = _store_f(), [], mod._read_store

    def _held_up(client, plan):
        time.sleep(0.6)
        return real(client, plan)

    down = FakeClient(store, raising={("kb_products", 1): RuntimeError(SAYS)})
    slow = {"_read_store": _held_up, "SV0_TIMEOUT_SECONDS": 0.05}
    for word, given, patches in (
        ("no_time", {"deadline": MONO + 1.0}, {}),
        ("busy", {}, {"_INFLIGHT": {"n": 2}}),
        ("read_failed", {"client": down}, {}),
        ("timeout", {}, slow),
    ):
        with mp.context() as m:
            for name, value in {**patches, "_start_count": starts.append}.items():
                m.setattr(mod, name, value)
            out = _go(m, caplog, mod, "dry", store, **given)
        assert out.reasons() == (word, "vision") and out.pd[0]["price"] is None
        assert starts == [] and out.keys == [], word
    for _ in range(1000):  # the slow read ends a little later
        if mod._INFLIGHT["n"]:
            time.sleep(0.01)
    # nor for two camera products or two live prices that show: the step reads nothing
    shown = [_pd(ASK_A, price=_shown_converted()), _pd(OTHER, price=_shown_partner())]
    for given in (
        {"products": [_vision(ASK_A), _vision()]},
        {"products": [_prod(ASK_A), _prod(OTHER)], "pd": shown},
    ):
        out = _go(mp, caplog, mod, "dry", store, **given)
        assert out.lines == [] and out.keys == [] and out.own.tables == []
    # a text that asks for no one product: no read and no line
    out = _go(mp, caplog, mod, "dry", store, **_no_house("Testhouse Alpha Ember EDP"))
    assert out.r0 == "asked_no_size" and out.client.tables == []
    assert out.own.tables == [] and out.keys == [] and _places(mod) == (0, 0, False)


def rule_h12(mp, caplog, mod):
    # the count begins after the last write, and holds no live place while it reads
    store, pd, saw = _store_f(), [_pd(ASK_A), _pd(OTHER)], []

    class _Looks(FakeClient):
        def table(self, name):
            saw.append((copy.deepcopy(pd[0]), _places(mod)))
            return super().table(name)

    out = _go(mp, caplog, mod, "dry", store, own=_Looks(store), pd=pd)
    _served(out, 0, _price_f())
    assert saw == [(out.pd[0], (0, 0, True))] * 6
    _counts(out, "served", "served", "1", "0")
    # but it judges what the live search had left, which that write replaces
    mp.setenv(SIZE_SWITCH, "true")
    out = _go(mp, caplog, mod, "dry", _by_both(), pd=_pending(HOST_B))
    assert (out.r0, out.pd[0]["retailer"]) == ("served", HOST_A), out.lines
    _counts(out, "served", SAME_SHOP)


def rule_h13(mp, caplog, mod):
    # beside the early read: that one reads as today, and there is one count for the comparison
    store, clients = _store_f(), []

    def _client():
        clients.append(FakeClient(store))
        return clients[-1]

    step = FakeClient(store)
    for name in (SWITCH, EARLY_SWITCH):
        mp.setenv(name, "true")
    _mode(mp, "dry")
    mp.setattr(mod, "_early_client", _client)
    mp.setattr(mod, "_admin_client", lambda: step)
    mp.setattr(mod, "_now", lambda: NOW)
    mp.setattr(mod, "_monotonic", lambda: MONO)
    products, pd = [_prod(ASK_A), _vision()], [_pd(ASK_A), _pd(OTHER)]
    kw = {
        "query": "q",
        "explicit_pair": (ASK_A, OTHER),
        "region": "bahrain",
        "category": "fragrances",
    }

    async def _compare():
        handle = mod.begin_early_read(products, **kw)
        await _all_done(handle)
        assert len(clients) == 1 and not handle["jobs"][0]["slot"]["by_key"]
        await mod.fill_missing_prices(pd, products, deadline=None, early=handle, **kw)

    caplog.set_level(logging.INFO)
    caplog.clear()
    asyncio.run(_compare())
    lines = _lines(caplog)
    assert pd[0]["price"] == _price_f() and step.tables == []
    assert [_fields(text) for text in lines] == [_says("served", "served", "1", "0")]
    assert len(clients) == 2, "the early read's client and the count's"
    texts = [record.getMessage() for record in caplog.records]
    today = [LINE.match(text) for text in texts if text.startswith("[SV0]")]
    assert [found.group(3) for found in today] == ["served"]


# ---------------------------------------------------------------------------
# apply
# ---------------------------------------------------------------------------


def rule_h14(mp, caplog, mod, case):
    ask, listings, offers, _today, by_key, _compared, _held = CASES[case]
    store = _shelf(listings, *offers)
    for word in WORDS:
        out = _go(mp, caplog, mod, word, store, **_no_house(ask))
        _answers(out, offers, _by(word, case, by_key))
        # no line and no read of a count
        assert out.keys == [] and out.own.tables == [], word
        assert out.warnings == [] and out.errors == [], word


def rule_h14b(mp, caplog, mod):
    # the same reads as the word lists', which take in the other listing: one more only for its shop
    out = _go(mp, caplog, mod, "apply", _by_both())
    _served(out, 0, _price("titled", HOST_B, 24.0, 1.0))
    want = _reads([BARE_ID, F_ID], [HOST_A, HOST_B])
    assert _asked(out.client) == want, out.client.queries


THREE = ((HOST_A, 25.0, 0.5), (HOST_C, 24.0, 0.9), (HOST_B, 20.0, 3.2))
#: the order of these three by ENABLE_SV0_LOWEST_FIRST, and the one that is asked without it
ORDER = {None: (HOST_A,), "apply": (HOST_C, HOST_A, HOST_B)}
SAME_SHOP = "live_refused_same_shop"


def _three(*refused):
    """Three shops; the display check refuses the price of these (a collection page)."""
    pages = {host: {"path": "collections"} for host in refused}
    return _shelf("full", *[("full", *shop, pages.get(shop[0], {})) for shop in THREE])


def _first(lowest, refused, live=None):
    """(the step's word, the shop that is shown), where the live result rules out ``live``."""
    for host in ORDER[lowest]:
        if host not in (*refused, live):
            return "served", host
    return (SAME_SHOP if ORDER[lowest][0] == live else "not_showable"), None


def _lowest(mp, word):
    if word is None:
        mp.delenv(LOWEST_SWITCH, raising=False)
    else:
        mp.setenv(LOWEST_SWITCH, word)


def rule_h15(mp, caplog, mod):
    # which price goes first and what follows a refusal is not the reading's: the same as without it
    for lowest in ORDER:
        _lowest(mp, lowest)
        for refused in ((), (HOST_A,), (HOST_C,), (HOST_A, HOST_C), SHOPS[:3]):
            want = _first(lowest, refused)
            for mode in (None, "apply"):
                out = _go(mp, caplog, mod, mode, _three(*refused))
                got = (out.r0, out.pd[0]["retailer"])
                assert got == want, (lowest, refused, mode)


def rule_h15b(mp, caplog, mod, weaker):
    # a silent listing is asked neither beside prices that contradict each other nor after one that a
    # last check refuses, nor before an older one, whatever the other two switches say. The same for one
    # that says "unisex", also with "apply" ...
    full, silent = ("full", HOST_A, 25.0, 1.0), (weaker, HOST_B, 24.0, 1.0)
    listings, words = "full " + weaker, WORDS if weaker == "unisex" else WORDS[1:]
    doubts = [
        (NOW, *CASES[case][2:5]) for case in ("near two prices", "between two prices")
    ]
    doubts.append((LATE, *AGES["a silent listing between two that state all"][1:4]))
    doubts = [
        (now, [(o[0].replace("bare", weaker), *o[1:]) for o in offers], *said)
        for now, offers, *said in doubts
    ]
    doubts.append(
        (NOW, [(*full, {"path": "collections"}), silent], None, ("not_showable", None))
    )
    live = _hidden(_page("full", HOST_A), HOST_A)
    old = ("full", HOST_A, 30.0, 9.0)
    for life, lowest in itertools.product((None, "true"), (None, "dry", "apply")):
        _lowest(mp, lowest)
        if life:
            mp.setenv(LIFE_SWITCH, life)
        for now, offers, _today, by_key in doubts:
            store = _shelf(listings, *offers, now=now)
            for word in WORDS:
                _answers(
                    _go(mp, caplog, mod, word, store, now=now), offers, by_key, now
                )
        for word in words:
            first = _pd(ASK_A, price=dict(live), best_price=30.0, retailer=HOST_A)
            store = _shelf(listings, full, silent)
            out = _go(mp, caplog, mod, word, store, pd=[first, _pd(OTHER)])
            assert (out.r0, out.pd[0]["retailer"]) == (SAME_SHOP, HOST_A), out.lines
            store = _shelf(listings, old, (weaker, HOST_B, 16.0, 1.0), now=LATE)
            out = _go(mp, caplog, mod, word, store, now=LATE)
            _answers(out, [old], (OLD, 0) if life else ("far_price", None), LATE)
    # ... and not at a shop whose other listing may not be shown
    twin = (weaker, HOST_A.replace("example", "test"), 25.0, 1.0)
    store = _shelf(listings, full, twin)
    store.shop(HOST_A, tos={})
    for word in words:
        out = _go(mp, caplog, mod, word, store)
        _answers(out, [], ("shop_terms", None))


def rule_h16(mp, caplog, mod):
    # more than five shops: only listings that state all that was asked answer, if they are five at
    # most, and else only those of them that say no more than that. Left out are all the silent ones and
    # not the ones that leave out the most: the lowest price would be alone then where a gender is asked
    # for, without the five that speak against it
    assert mod.SV0_MAX_SHOPS == 5
    full = [("full", host, 25.0 + n, 1.0) for n, host in enumerate(SHOPS)]
    bare = [("bare", *offer[1:]) for offer in full]
    unisex = [("unisex", *offer[1:]) for offer in full]
    alone = [("unisex", SHOPS[0], 14.0, 1.0), *bare[1:]]
    no_men = [("full", SHOPS[0], 14.0, 1.0), *bare[1:]]
    gone = [(*offer, SOLD_OUT) for offer in full[:2]]
    five, many = ("served", 0), ("too_many", None)
    silent, stock = ("only_silent", None), ("stock", None)
    for ask, listings, offers, today, by_key, by_all in (
        (ASK_A, "full bare", full[:5] + bare[5:], five, five, five),
        (ASK_A, "full unisex", full[:5] + unisex[5:], five, five, five),
        (ASK_A, "full unisex", full[:2] + unisex[2:], five, five, five),
        (ASK_A, "full women", [*full[:5], ("women", *full[5][1:])], five, five, five),
        (ASK_A, "full", full, many, many, many),
        (ASK_A, "full bare", bare, ("no_offer", None), silent, many),
        (ASK_MEN, "men full bare", no_men, ("no_offer", None), silent, many),
        (ASK_A, "unisex bare", alone, ("conc_mismatch", None), five, five),
        (ASK_A, "unisex", unisex, ("audience_doubt", None), many, many),
        # the silent ones leave first, and the "unisex" ones only where that is not enough
        (
            ASK_A,
            "full unisex bare",
            [*gone, *unisex[2:4], *bare[4:]],
            stock,
            ("served", 2),
            ("served", 2),
        ),
        (ASK_A, "full unisex", [*gone, *unisex[2:]], stock, stock, stock),
    ):
        store = _shelf(listings, *offers)
        for word, want in zip((None, *WORDS), (today, by_key, by_all), strict=True):
            out = _go(mp, caplog, mod, word, store, **_no_house(ask))
            _answers(out, offers, want)
    # with ENABLE_SV0_MARKET_BOUND the shops of other markets leave first
    offers = [("full", SHOPS[0], 25.0, 1.0, SOLD_OUT), *bare[1:5]]
    offers.append(("full", SHOPS[5], 25.0, 1.0, {"market": "AE", "currency": "AED"}))
    store = _shelf("full bare", *offers)
    for bound, want in (("", ("stock", None)), ("true", ("served_silent", 1))):
        mp.setenv("ENABLE_SV0_MARKET_BOUND", bound)
        _answers(_go(mp, caplog, mod, "apply", store), offers, ("stock", None))
        _answers(_go(mp, caplog, mod, "apply_silent", store), offers, want)


def rule_h16b(mp, caplog, mod):
    # a broken row among the products may be a bottle for men or women: the store key does not answer
    store = _store_f()
    for mode, word in ((None, "served"), ("apply", "audience_doubt")):
        rows = {("kb_products", 1): [*store.products, {"id": 7}]}
        client = FakeClient(store, data_override=rows)
        out = _go(mp, caplog, mod, mode, store, client=client)
        assert out.r0 == word, (mode, out.lines)


def rule_h17(mp, caplog, mod):
    # a name that the parser made up and the user did not type: refused as today, by either reading
    word, name = "asked_core_not_typed", "Ember Nine"
    for mode in (None, "dry", "apply"):
        out = _go(
            mp,
            caplog,
            mod,
            mode,
            pd=[_pd(name + " EDP 100ml"), _pd(OTHER)],
            products=[
                _prod(name, search_query=name + " EDP 100ml", explicit=False),
                _vision(),
            ],
            explicit_pair=None,
            query="ember edp 100ml and quiet harbour edp 100ml",
        )
        assert out.r0 == word and out.pd[0]["price"] is None, (mode, out.lines)
        if mode == "dry":
            _counts(out, word, word)
        else:
            assert out.keys == [], mode


def rule_h17b(mp, caplog, mod):
    # the key reads all that the user typed, not the parsed name alone. "female" is a gender to it,
    # and none to the word lists: then they answer. "unisex" is one to both
    name = "Testhouse Alpha Ember Nine"
    silent = _shelf("unisex full", ("full", HOST_B, 21.0, 1.0))
    for typed, said, store, mode, got in (
        ("how much is %s edp 100ml", "", _by_both(), "apply", ("served", HOST_B)),
        (
            "how much is the female %s edp 100ml",
            "",
            _by_both(),
            "apply",
            ("served", HOST_A),
        ),
        (
            "how much is %s unisex edp 100ml",
            " Unisex",
            silent,
            "apply_silent",
            ("served_silent", HOST_B),
        ),
    ):
        text = name + said + " EDP 100ml"
        out = _go(
            mp,
            caplog,
            mod,
            mode,
            store,
            pd=[_pd(text), _pd(OTHER)],
            products=[_prod(name, search_query=text, explicit=False), _vision()],
            explicit_pair=None,
            query=typed % name.lower(),
        )
        assert (out.r0, out.pd[0]["retailer"]) == got, (typed, out.lines)


def rule_h18(mp, caplog, mod):
    # a fault of the reading in one question: the word lists answer that one, the key the other
    offers = [("full", HOST_A, 25.0, 2.0), ("betatitled", HOST_B, 30.0, 1.0)]
    store = _shelf("full beta betatitled", *offers)

    def _both(m):
        pd = [_pd(ASK_A), _pd(QH_BETA)]
        products, pair = [_prod(ASK_A), _prod(QH_BETA)], (ASK_A, QH_BETA)
        kw = {"pd": pd, "products": products, "explicit_pair": pair}
        return _go(m, caplog, mod, "apply", store, **kw)

    for where in POINTS:
        with mp.context() as m:
            _faulty(m, where)
            out = _both(m)
        _served(out, 0, _price(*offers[0]))
        _served(out, 1, _price(*offers[1]))  # only the key takes the title's word
        assert out.keys == ["[SV0K] reading failed: RuntimeError"], (where, out.keys)
        assert out.warnings == [] and out.errors == []
    with mp.context() as m:
        _missing(m)
        out = _both(m)
    _served(out, 0, _price(*offers[0]))
    assert out.r1 == "no_offer" and out.pd[1]["price"] is None
    assert out.keys == ["[SV0K] reading failed: ModuleNotFoundError"] * 2


def _early_and_step(mp, caplog, mod, store, pd, ask=ASK_A, again=()):
    """The word and the shop, by the early read and by the step's own read: the same product data
    and the same line. ``again``: the words of the second looks that the lines tell."""
    kw = {"products": [_prod(ask), _vision()], "pair": (ask, OTHER), "store": store}
    out, step = _same_as_today(mp, caplog, mod, pd=pd, **kw)
    assert out.early == [(0,)] and out.step == [] and step.step == [(0,)]
    assert out.warnings == step.warnings, (out.warnings, step.warnings)
    # the line of numbers of PRICE-LOWEST and nothing else
    said = [text for text in out.warnings if text.startswith(SHOWN)]
    word = os.getenv(HOOK_SWITCH, "").strip().lower()
    assert word in WORDS or not said, (word, said)
    looks = _again(out.warnings)
    assert looks == list(again), (looks, again)
    lines = [text for text in out.warnings if text not in said]
    lines = [text for text in lines if not text.startswith(AGAIN)]
    numbers = [text for text in lines if text.startswith("[SV0L] changed=")]
    assert lines == (numbers if os.getenv(LOWEST_SWITCH) else [])
    return out.reasons[0], out.pd[0]["retailer"]


def rule_h19(mp, caplog, mod):
    for mode, case in itertools.product(WORDS, CASES):
        _mode(mp, mode)
        ask, listings, offers, _today, by_key, *_rest = CASES[case]
        got = _early_and_step(
            mp,
            caplog,
            mod,
            _shelf(listings, *offers),
            lambda ask=ask: [_pd(ask), _pd(OTHER)],
            ask,
        )
        word, number = _by(mode, case, by_key)
        want = (word, None if number is None else offers[number][1])
        assert got == want, (mode, case)
    _mode(mp, "apply")

    # a live price that the user does not see rules its shop out
    def _live(host):
        hidden = _hidden(_page("full", host), host)
        first = _pd(ASK_A, price=hidden, best_price=30.0, retailer=host)
        return [first if host else _pd(ASK_A), _pd(OTHER)]

    # and so does a shop whose own listing was out of stock at the asked size
    mp.setenv(SIZE_SWITCH, "true")
    for lowest in ORDER:
        _lowest(mp, lowest)
        for refused in ((), (HOST_A,), (HOST_C,), SHOPS[:3]):
            for data in (_live, _pending):
                for host in (None, *SHOPS[:3]) if data is _live else SHOPS[:3]:
                    word, shop = _first(lowest, refused, host)
                    if shop is None and data is _live:
                        shop = host  # the product stays as the live search left it
                    got = _early_and_step(
                        mp,
                        caplog,
                        mod,
                        _three(*refused),
                        lambda data=data, host=host: data(host),
                    )
                    assert got == (word, shop), (lowest, refused, data, host)
    # a title of another size
    _lowest(mp, None)
    small = _shelf("small", ("small", HOST_A, 25.0, 1.0))
    for host in (None, HOST_A, HOST_B):
        got = _early_and_step(mp, caplog, mod, small, lambda host=host: _live(host))
        assert got == (SAME_SHOP if host == HOST_A else "title_size", host)


def rule_h20(mp, caplog, mod):
    # the switch turned between the start and the step: where the other word has other answers, it is
    # another question, and the step reads itself. With "dry" the word lists answer, as without it
    mp.setattr(mod, "_start_count", lambda plan: None)  # it has the early read's client
    for first, then in itertools.product((None, "dry", *WORDS), repeat=2):

        def _turn(pd, products, clock, then=then):
            _mode(mp, then)

        _mode(mp, first)
        out = _flow(mp, caplog, mod, change=_turn)
        same = first == then or {first, then} == {None, "dry"}
        assert out.reasons == ("served", "served") and out.warnings == []
        assert out.early and out.step == ([] if same else [(0, 1)]), (first, then)
        count = "2 2 0 0 0 0 0" if same else "2 0 0 0 2 0 0"
        assert out.count == count, (first, then)
    # an early read whose reading had a fault has the answer of the word lists, and it counts
    _mode(mp, "apply")
    _faulty(mp, "product")
    out = _flow(mp, caplog, mod)
    assert out.reasons == ("served", "served") and out.count == "2 2 0 0 0 0 0"
    assert out.early and out.step == []
    assert out.warnings == ["[SV0K] reading failed: RuntimeError"]


def rule_h21(mp, caplog, mod, case):
    life, offers, today, by_key, compared = AGES[case]
    if life:
        mp.setenv(LIFE_SWITCH, life)
    others = "full bare unisex" if "unisex" in case else "full bare"
    store = _shelf(others, *offers, now=LATE)
    out = _go(mp, caplog, mod, "dry", store, now=LATE)
    _answers(out, offers, today, LATE)
    _counts(out, today[0], by_key[0], *compared)
    for word in WORDS:
        out = _go(mp, caplog, mod, word, store, now=LATE)
        _answers(out, offers, _by(word, case, by_key), LATE)


# ---------------------------------------------------------------------------
# the rows
# ---------------------------------------------------------------------------


def test_h01_off_is_today(monkeypatch, caplog):
    """H01: absent or any other word: today's answer, line and reads; the reading's module is not
    even looked for, and nothing of the hook is touched."""
    rule_h01(monkeypatch, caplog, _hook(monkeypatch))


def test_h02_the_switch(monkeypatch, caplog):
    """H02: its three words, however they are spelled; not read while the main switch is off."""
    rule_h02(monkeypatch, caplog, _hook(monkeypatch))


@pytest.mark.parametrize("case", CASES)
def test_h03_dry_answers_as_today(monkeypatch, caplog, case):
    """H03: product data, line and reads of the step are those of today, whatever the store key
    finds; one line says what that is; the count reads what "apply_silent" reads."""
    rule_h03(monkeypatch, caplog, _hook(monkeypatch), case)


def test_h04_one_line_for_two_questions(monkeypatch, caplog):
    rule_h04(monkeypatch, caplog, _hook(monkeypatch))


def test_h04b_the_same_price(monkeypatch, caplog):
    """H04b: ``same`` is 1 for the same shop with the same price, and 0 for any other."""
    rule_h04b(monkeypatch, caplog, _hook(monkeypatch))


def test_h05_dry_a_fault_of_the_reading(monkeypatch, caplog):
    """H05: today's answer stays; the line holds the kind of the fault and none of its words."""
    rule_h05(monkeypatch, caplog, _hook(monkeypatch))


def test_h06_dry_a_fault_of_the_counts_read(monkeypatch, caplog):
    """H06: the same for the count's client, its queries and their answers."""
    rule_h06(monkeypatch, caplog, _hook(monkeypatch))


def test_h07_dry_the_time_limit(monkeypatch, caplog):
    """H07: 1.5 seconds a bottle from the step's answer; then no more query: ``timeout``."""
    rule_h07(monkeypatch, caplog, _hook(monkeypatch))


def test_h08_dry_a_slow_count(monkeypatch, caplog):
    """H08: nobody waits for it: neither its own comparison nor the live read of another one."""
    rule_h08(monkeypatch, caplog, _hook(monkeypatch))


def test_h09_a_count_never_takes_a_live_place(monkeypatch, caplog):
    """H09: beside two live reads, of either kind, it is left out (``busy``)."""
    rule_h09(monkeypatch, caplog, _hook(monkeypatch))


def test_h10_a_count_that_cannot_start(monkeypatch, caplog):
    rule_h10(monkeypatch, caplog, _hook(monkeypatch))


def test_h11_no_answer_no_count(monkeypatch, caplog):
    """H11: no time, no place, a timeout, a failed read, nothing to ask: no count."""
    rule_h11(monkeypatch, caplog, _hook(monkeypatch))


def test_h12_the_count_comes_after_the_answer(monkeypatch, caplog):
    rule_h12(monkeypatch, caplog, _hook(monkeypatch))


def test_h13_dry_beside_the_early_read(monkeypatch, caplog):
    """H13: the early read answers by the word lists, and only the step starts a count."""
    rule_h13(monkeypatch, caplog, _hook(monkeypatch))


@pytest.mark.parametrize("case", CASES)
def test_h14_apply_answers_by_the_store_key(monkeypatch, caplog, case):
    """H14: the store key's answer, with "apply" only from listings that state all that was asked;
    by the word lists for a gift set and for two houses."""
    rule_h14(monkeypatch, caplog, _hook(monkeypatch), case)


def test_h14b_the_reads_of_apply(monkeypatch, caplog):
    rule_h14b(monkeypatch, caplog, _hook(monkeypatch))


def test_h15_the_order_of_the_prices(monkeypatch, caplog):
    """H15: that of ENABLE_SV0_LOWEST_FIRST, and without it that of today."""
    rule_h15(monkeypatch, caplog, _hook(monkeypatch))


@pytest.mark.parametrize("weaker", ("bare", "unisex"))
def test_h15b_no_weaker_listing_there(monkeypatch, caplog, weaker):
    """H15b: no silent listing beside a doubt, after a refusal or before an older price."""
    rule_h15b(monkeypatch, caplog, _hook(monkeypatch), weaker)


def test_h16_more_than_five_shops(monkeypatch, caplog):
    rule_h16(monkeypatch, caplog, _hook(monkeypatch))


def test_h16b_a_broken_row_is_a_doubt(monkeypatch, caplog):
    rule_h16b(monkeypatch, caplog, _hook(monkeypatch))


def test_h17_a_name_that_was_not_typed(monkeypatch, caplog):
    """H17: ``asked_core_not_typed`` stays, whoever reads the titles."""
    rule_h17(monkeypatch, caplog, _hook(monkeypatch))


def test_h17b_all_that_was_typed(monkeypatch, caplog):
    rule_h17b(monkeypatch, caplog, _hook(monkeypatch))


def test_h18_apply_a_fault_of_the_reading(monkeypatch, caplog):
    """H18: it costs one question the store key, never the comparison; one warning with the type."""
    rule_h18(monkeypatch, caplog, _hook(monkeypatch))


def test_h19_the_early_read_gives_the_same_answer(monkeypatch, caplog):
    """H19: by the store key too, with every live result: the same product data, the same line."""
    rule_h19(monkeypatch, caplog, _hook(monkeypatch))


def test_h20_the_switch_turned_in_between(monkeypatch, caplog):
    rule_h20(monkeypatch, caplog, _hook(monkeypatch))


@pytest.mark.parametrize("case", AGES)
def test_h21_older_prices(monkeypatch, caplog, case):
    """H21: with ENABLE_SV0_PRICE_LIFE, and what an old price says without it."""
    rule_h21(monkeypatch, caplog, _hook(monkeypatch), case)


def _older_rule(mp, caplog, row, word):
    """A rule of the step's older files with the switch at ``word``: the questions that a count would
    have been started for. None is: it would read with a client of its own."""
    mod, plans = _hook(mp), []
    _mode(mp, word)
    mp.setattr(mod, "_start_count", plans.append)
    given = {"mp": mp, "caplog": caplog, "mod": mod, "value": None}
    RULES[row](*[given[name] for name in inspect.signature(RULES[row]).parameters])
    return plans


@pytest.mark.parametrize("row", sorted(RULES))
def test_h22_the_rules_of_the_step_hold_with_dry(monkeypatch, caplog, row):
    """H22 CONTROL: the seven older files of the step, word for word, no exception."""
    _older_rule(monkeypatch, caplog, row, "dry")


@pytest.mark.parametrize("word", WORDS)
@pytest.mark.parametrize("row", sorted({*RULES} - {*CHANGED} - {*TOWNS} - OTHERWISE))
def test_h23_the_rules_of_the_step_hold_with_the_key(monkeypatch, caplog, row, word):
    """H23 CONTROL: the same files, but for the rows of CHANGED, TOWNS and OTHERWISE."""
    assert _older_rule(monkeypatch, caplog, row, word) == []


def rule_h29(mp, caplog, mod, case):
    life, offers, by_words, *by_key = WARNED[case]
    mp.setenv(WITNESS_SWITCH, "true")
    if life:
        mp.setenv(LIFE_SWITCH, life)
    men = "address" in case
    store = _shelf("men" if men else "full bare unisex", *offers, now=LATE)
    ask = ASK_MEN if men else ASK_A
    out = _go(mp, caplog, mod, "dry", store, now=LATE, **_no_house(ask))
    _answers(out, offers, by_words, LATE)
    assert [_fields(text)[:2] for text in out.keys] == [(by_words[0], by_key[0][0])]
    for word, want in zip(WORDS[::-1], by_key, strict=True):
        out = _go(mp, caplog, mod, word, store, now=LATE, **_no_house(ask))
        _answers(out, offers, want, LATE)


@pytest.mark.parametrize("case", sorted(WARNED))
def test_h29_an_older_price_speaks_against(monkeypatch, caplog, case):
    rule_h29(monkeypatch, caplog, _hook(monkeypatch), case)


def _heard(mp, caplog, row, word, told=None):
    """The step's words for each question of an older rule. The rule itself hears those of
    ``told``: what it then asserts is all but the words."""
    older, words = inspect.getmodule(RULES[row]), []
    run = older._run

    def _noted(*args, **given):
        out = run(*args, **given)
        words.append(out.reasons())
        if told is not None:
            said = told[len(words) - 1]
            out.reasons = lambda: said
        return out

    with mp.context() as m:
        m.setattr(older, "_run", _noted)
        _older_rule(m, caplog, row, word)
    return words


@pytest.mark.parametrize("word", WORDS)
@pytest.mark.parametrize("row", sorted(CHANGED))
def test_h23b_the_same_answers_in_other_words(monkeypatch, caplog, row, word):
    """H23b RED: a rule of CHANGED in full: which word it is, and all else as the rule says."""
    today = _heard(monkeypatch, caplog, row, None)
    said = _heard(monkeypatch, caplog, row, word, told=today)
    words = [a if b == "vision" else a + "/" + b for a, b in said]
    assert words == CHANGED[row].split() and said != today


@pytest.mark.parametrize("word", WORDS)
@pytest.mark.parametrize("row", sorted(TOWNS))
def test_h23c_a_town_behind_the_house(monkeypatch, caplog, row, word):
    """H23c RED: a rule of TOWNS fails while the key's list lacks the spelling, else it holds."""
    from app.services import kb_store_key as store_key

    with pytest.raises(AssertionError):
        _older_rule(monkeypatch, caplog, row, word)
    house, written = TOWNS[row], TOWNS[row] + "testland"
    monkeypatch.setitem(store_key._HOUSES, house, (written,))
    monkeypatch.setitem(store_key._HOUSE_OF, written, house)
    assert _older_rule(monkeypatch, caplog, row, word) == []


def rule_h24(mp, caplog, mod):
    # match.r85: the name of one house's perfume holds the name of another house. Where the
    # question has all of it, it is that perfume: today's words refuse, the key finds it
    apart = Store()
    _known_item(apart)
    apart.item(
        "Testhouse",
        "Testhouse Known Ember Nine EDP 100ml",
        pid="fragrances|testhouse|known-ember-nine|EDP",
        url=_page("full", HOST_B, end="testhouse-known-ember-nine-edp-100ml"),
        host=HOST_B,
        amount=31.0,
    )
    two, short = ("house_ambiguous", None), "Testoud Wood EDP 100ml"
    alone, one = _r85_store(with_y=False), _r85_store(with_y=False, x_name=short)
    for ask, store, today, by_key in (
        (TESTOUD_X, _r85_store(), two, two),
        (TESTOUD_Y, _r85_store(), two, ("served", 30.0)),
        (TESTOUD_X, alone, ("served", 12.0), ("served", 12.0)),
        (short, one, ("asked_core_short", None), ("asked_core_short", None)),
        # one title under two houses stays open
        ("Testhouse Known Ember Nine EDP 100ml", apart, two, two),
    ):
        for mode, want in ((None, today), ("apply", by_key)):
            out = _go(mp, caplog, mod, mode, store, extra=(KNOWN,), **_no_house(ask))
            price = out.pd[0]["price"]
            assert (out.r0, price and price["amount"]) == want, (ask, mode)


def test_h24_a_name_that_holds_another_house(monkeypatch, caplog):
    """H24 RED: the older rule whose answer changes, question by question."""
    rule_h24(monkeypatch, caplog, _hook(monkeypatch))


def rule_h25(mp, caplog, mod):
    # one house in two spellings, and the question names none. The app knows the first or both, and
    # the parser may have guessed the house
    ask, joined = "Ember Nine EDP 100ml", "TesthouseKnown"
    no_house, two = ("house_ambiguous", None), (KNOWN, joined)
    for name, known, guess, today, by_key in (
        ("Ember Nine", (KNOWN,), "", no_house, ("served", 24.0)),
        ("Ember Nine Dusk", two, "", ("served", 25.0), ("served", 25.0)),
        ("Ember Nine Dusk", two, KNOWN, ("served", 25.0), ("served", 25.0)),
        ("Ember Nine Dusk", two, joined, ("house_disagrees", None), ("served", 25.0)),
    ):
        store, words = Store(), name.lower().replace(" ", "-")
        _known_item(store)
        store.item(
            joined,
            "%s %s EDP 100ml" % (joined, name),
            pid="fragrances|testhouseknown|%s|EDP" % words,
            url=_page("full", HOST_B, end="testhouseknown-%s-edp-100ml" % words),
            host=HOST_B,
            amount=24.0,
            days=1.0,
        )
        for mode, want in ((None, today), ("apply", by_key)):
            given = _no_house(ask)
            given["products"] = [_prod(ask, brand=guess), _vision()]
            out = _go(mp, caplog, mod, mode, store, extra=known, **given)
            price = out.pd[0]["price"]
            got = (out.r0, price and price["amount"])
            assert got == want, (name, known, guess, mode)
    # titles that the key cannot read are not all of one house: a name of one word stays open while
    # a title of another house holds it
    store = _c4_store()
    for house, brand in (("known", KNOWN), ("beta", "Testhouse Beta")):
        pid = "fragrances|%s+testhouse|ember-rose|EDP" % house
        store.product(pid, brand, brand + " Ember" + 110 * " Rose")
    for mode in (None, "apply"):
        given = _no_house("Ember EDP 100ml")
        out = _go(mp, caplog, mod, mode, store, extra=(KNOWN,), **given)
        assert (out.r0, out.pd[0]["price"]) == ("asked_core_short", None), mode


def test_h25_the_spellings_of_a_house(monkeypatch, caplog):
    """H25 RED: two spellings of one house do not contradict each other."""
    rule_h25(monkeypatch, caplog, _hook(monkeypatch))


def rule_h26(mp, caplog, mod):
    # the key reads a question under the brand of each row, whatever house it names: the step's own
    # rules for the house hold after it
    for brand, house in (
        ("Testoil Works", KNOWN),  # a shop's own brand over another house's perfume
        ("Testhouse", BRAND_A),  # a house whose name begins like the asked one's
    ):
        name = house + " Ember Nine EDP 100ml"
        page = _page("full", HOST_A, end=name.lower().replace(" ", "-"))
        store = Store()
        store.item(brand, name, pid="fragrances|other|ember-nine|EDP", url=page)
        for mode in (None, *WORDS):
            known = {"extra": ("Testhouse", BRAND_A, KNOWN)}
            out = _go(mp, caplog, mod, mode, store, **known, **_no_house(name))
            got = (out.r0, out.pd[0]["price"])
            assert got == ("title_names_other_house", None), (brand, mode)


def test_h26_the_rules_for_the_house_stay(monkeypatch, caplog):
    rule_h26(monkeypatch, caplog, _hook(monkeypatch))


def rule_h27(mp, caplog, mod):
    # no bottle for a question that names another kind of pack, and none of those for a bottle
    for kind in ("Tester", "Refill", "Sample"):
        other = ASK_A.replace("EDP", kind + " EDP")
        for ask, title, word in (
            (other, ASK_A, "no_candidate"),
            (ASK_A, other, "pack_word"),
        ):
            store = Store()
            # the id has the word in both cases, so that the row is read
            pid = F_ID.replace("nine", "nine-" + kind.lower())
            store.item(BRAND_A, title, pid=pid, url=_page("full", HOST_A))
            for mode in (None, *WORDS):
                out = _go(mp, caplog, mod, mode, store, **_no_house(ask))
                assert (out.r0, out.pd[0]["price"]) == (word, None), (ask, mode)


def test_h27_a_tester_a_refill_a_sample(monkeypatch, caplog):
    rule_h27(monkeypatch, caplog, _hook(monkeypatch))


def rule_h28(mp, caplog, mod):
    # a comparison that is broken off while its count runs: that one ends by itself
    store = _store_f()
    slow, pd = _Slow(store), [_pd(ASK_A), _pd(OTHER)]
    mp.setenv(SWITCH, "true")
    _mode(mp, "dry")
    mp.setattr(mod, "_early_client", lambda: slow)
    mp.setattr(mod, "_admin_client", lambda: FakeClient(store))
    mp.setattr(mod, "_now", lambda: NOW)
    mp.setattr(mod, "_monotonic", lambda: MONO)

    async def _compare():
        await mod.fill_missing_prices(
            pd,
            [_prod(ASK_A), _vision()],
            query="q",
            explicit_pair=(ASK_A, OTHER),
            region="bahrain",
            category="fragrances",
            deadline=None,
        )
        await asyncio.sleep(10.0)  # the rest of the comparison

    async def _broken_off():
        task = asyncio.ensure_future(_compare())
        for _ in range(1000):
            if slow.begun.is_set():
                break
            await asyncio.sleep(0.01)
        task.cancel()
        await asyncio.wait([task])
        return task.cancelled(), _places(mod)

    caplog.set_level(logging.INFO)
    caplog.clear()
    try:
        assert asyncio.run(_broken_off()) == (True, (0, 0, True))
        assert pd[0]["price"] == _price_f()
    finally:
        slow.held.let_go()
        lines = _lines(caplog)
    assert [_fields(text) for text in lines] == [_says("served", "served", "1", "0")]
    assert _places(mod) == (0, 0, False)


def test_h28_a_comparison_that_is_broken_off(monkeypatch, caplog):
    rule_h28(monkeypatch, caplog, _hook(monkeypatch))


def rule_h30(mp, caplog, mod, name):
    # as H18, for a fault where the offers are judged by the key. The third offer is too old to be
    # shown: the step asks whether it warns
    offers = [
        ("full", HOST_A, 25.0, 2.0),
        ("betatitled", HOST_B, 30.0, 1.0),
        ("full", HOST_C, 26.0, 8.5),
    ]
    store = _shelf("full beta betatitled", *offers)
    two = {"products": [_prod(ASK_A), _prod(QH_BETA)]}
    two["explicit_pair"] = (ASK_A, QH_BETA)
    _broken(mp, mod, name)
    for word in (*WORDS, "dry"):
        out = _go(mp, caplog, mod, word, store, pd=[_pd(ASK_A), _pd(QH_BETA)], **two)
        _served(out, 0, _price(*offers[0]))
        if word == "dry":
            # the step answers by the word lists, its count as "apply_silent" would
            assert out.r1 == "no_offer" and out.pd[1]["price"] is None
            second = ("no_offer", "served", "-", "0")
            same = ("served", "served", "1", "0", (0, 0, 0))
            _counts(out, *same, "RuntimeError", 0, second)
        else:
            _served(out, 1, _price(*offers[1]))
            assert out.keys == ["[SV0K] reading failed: RuntimeError"], out.keys
            assert out.warnings == [] and out.errors == []
        assert _places(mod) == (0, 0, False)


@pytest.mark.parametrize("name", STEPS)
def test_h30_a_fault_in_the_steps(monkeypatch, caplog, name):
    """H30: it costs one question the store key too, with "apply" and in a count."""
    rule_h30(monkeypatch, caplog, _hook(monkeypatch), name)
