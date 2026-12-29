"""CK2b-P2-6: the rows of the key reading (app/services/stored_price_key.py).

Houses, perfumes and shops are invented. Every row imports the module inside the test: a
missing module is an AssertionError that names it. No network, no client.
Pure ASCII, LF.
"""

from __future__ import annotations

import ast
import importlib
import importlib.util
import itertools
import random
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
MODULE = "app.services.stored_price_key"
MODULE_REL = "app/services/stored_price_key.py"
TH = "Testhouse"
GENDERS = (None, "men", "women")
ASK = "Testhouse Ember Nine EDP 100ml"
FOR_MEN = "Testhouse Ember Nine for Men EDP 100ml"

#: the question is ASK: the listing's title, its strength column, the other titles that
#: the step read, the answer (None: it may answer)
STRENGTH = (
    ("Ember Nine EDP 100ml", None, (), None),
    ("Ember Nine EDP 100ml with Cap", None, (), None),
    ("Ember Nine Eau de Parfum", "EDP", (), None),
    ("Testhouse Ember Nine 100ml", "EDP", (), None),
    ("Ember Nine EDP", None, ("Ember Nine EDT",), None),
    ("Ember Nine EDT 100ml", None, (), "conc_mismatch"),
    ("Ember Nine EDT 100ml", "EDP", (), "conc_mismatch"),
    ("Ember Nine EDP 100ml", "EDT", (), "conc_mismatch"),
    ("Ember Nine 100ml", "EDT", (), "conc_mismatch"),
    ("Ember Nine Extrait EDP 100ml", None, (), "conc_mismatch"),
    # silent: another product states the asked strength, and nothing states a second one
    ("Ember Nine 100ml", None, (), "strength_unknown"),
    ("Ember Nine 100ml", None, ("Ember Nine EDP",), None),
    ("Ember Nine 100ml", None, ("Ember Nine EDP", "Ember Nine (W) EDP 50ml"), None),
    ("Ember Nine 100ml", None, ("Ember Nine EDT",), "conc_mismatch"),
    ("Ember Nine 100ml", None, ("Ember Nine EDP", "Ember Nine EDT"), "conc_mismatch"),
    ("Ember Nine 100ml", None, ("Ember Nine Extrait EDP",), "conc_mismatch"),
    # another kind of pack knows it too, another perfume or a copy does not
    ("Ember Nine 100ml", None, ("Ember Nine EDP Tester",), None),
    ("Ember Nine 100ml", None, ("Ember Nine EDP", "Ember Nine EDT Refill"), "conc_mismatch"),
    ("Ember Nine 100ml", None, ("Ember Nine EDP Refill",), None),
    ("Ember Nine 100ml", None, ("Ember Nine EDP Gift Set",), "strength_unknown"),
    ("Ember Nine 100ml", None, ("Ember Nine EDP Sample",), "strength_unknown"),
    ("Ember Nine 100ml", None, ("Ember Ten EDP", "Ember EDP"), "strength_unknown"),
    ("Ember Nine 100ml", None, ("Ember Nine EDP, by Perfumes",), "strength_unknown"),
    # nor does one with a gender that was not asked for: that is another bottle, and it is
    # counted under a word of its own
    ("Ember Nine 100ml", None, ("Ember Nine for Women EDP",), "strength_by_gender"),
    ("Ember Nine 100ml", None, ("Ember Nine for Women",), "strength_unknown"),
    ("Ember Nine 100ml", None, ("Ember Nine for Women EDP Gift Set",), "strength_unknown"),
    ("Ember Nine 100ml", None, ("Ember Nine for Women EDP", "Ember Nine (M) EDP"), "audience_doubt"),
    ("Ember Nine 100ml", None, ("Ember Nine EDP", "Ember Nine for Women EDT"), "conc_mismatch"),
    # "unisex" is no such gender while nothing states men or women
    ("Ember Nine 100ml", None, ("Ember Nine Unisex EDP Tester",), None),
    ("Ember Nine 100ml", None, ("Ember Nine Unisex EDP", "Ember Nine for Women"), "audience_doubt"),
    ("Ember Nine Unisex 100ml", None, (), "strength_unknown"),
    ("Ember Nine Unisex 100ml", None, ("Ember Nine EDP",), None),
    ("Ember Nine Unisex 100ml", None, ("Ember Nine (U) EDP",), None),
    ("Ember Nine Unisex 100ml", None, ("Ember Nine EDP", "Ember Nine (W) EDP"), "gender_not_asked"),
    ("Ember Nine Unisex 100ml", None, ("Ember Nine EDP", "Ember Nine (M) EDT"), "conc_mismatch"),
    # what the key does not count as this perfume, but may be it, can only refuse
    ("Ember Nine 100ml", None, ("Ember Nine EDP \u0639\u0637\u0631",), "strength_unknown"),
    ("Ember Nine 100ml", None, ("Ember Nine EDP", "Ember Nine EDT \u0639\u0637\u0631"), "conc_mismatch"),
    ("Ember Nine 100ml", None, ("Ember Nine EDP", "Ember Nine W EDT"), "conc_mismatch"),
    ("Ember Nine 100ml", None, ("Ember Nine EDP", "Ember Nine EDT Set 100ml + 10ml"), "conc_mismatch"),
    ("Ember Nine 100ml", None, ("Ember Nine EDP", "Ember Nine EDT 2 pcs"), "conc_mismatch"),
    ("Ember Nine 100ml", None, ("Ember Nine EDP", "Decant Ember Nine EDT 10ml"), "conc_mismatch"),
    ("Ember Nine 100ml", None, ("Ember Nine EDP", "Ember Nine EDT inspired by Otherhouse"), "conc_mismatch"),
    # behind a bar, a dash or a comma stands a shop's description, or another perfume's name
    ("Ember Nine 100ml", None, ("Ember Nine EDP | Floral Scent",), "strength_unknown"),
    ("Ember Nine 100ml", None, ("Ember Nine EDP", "Ember Nine EDT | Floral Scent"), "conc_mismatch"),
    ("Ember Nine 100ml", "EDP", ("Ember Nine for Men 100ml, a scent", "Ember Nine (W) EDP - new"), "audience_doubt"),
    ("Ember Nine 100ml", None, ("Ember Nine EDP", "Ember Nine - Intense EDT"), None),
    # another perfume of the house says nothing, nor do its testers and refills
    ("Ember Nine 100ml", None, ("Ember Nine EDP", "Ember Nine Intense EDT", "Green Ember Nine EDT"), None),
    ("Ember Nine 100ml", None, ("Ember Nine EDP", "Ember Nine Intense EDT Tester"), None),
    ("Ember Nine 100ml", None, ("Ember Nine EDP", "Green Ember Nine EDT Refill", "Ember EDT Set 9ml + 5ml"), None),
)  # fmt: skip

#: the same with a gender in the question: FOR_MEN
GENDER = (
    ("Ember Nine for Men EDP", (), None),
    ("Ember Nine (M) EDP", (), None),
    ("Ember Nine Pour Homme EDP", ("Ember Nine for Women EDP",), None),
    ("Ember Nine for Women EDP", (), "audience_doubt"),
    ("Ember Nine Unisex EDP", (), "audience_doubt"),
    ("Ember Nine for Men EDT", (), "conc_mismatch"),
    # silent: another product states that gender with the asked strength
    ("Ember Nine EDP", (), "gender_unknown"),
    ("Ember Nine EDP", ("Ember Nine for Men EDP",), None),
    ("Ember Nine EDP", ("Ember Nine (M) EDP Tester", "Ember Nine EDT"), None),
    ("Ember Nine EDP", ("Ember Nine for Men EDT",), "gender_unknown"),
    ("Ember Nine EDP", ("Ember Nine for Men 50ml",), "gender_unknown"),
    ("Ember Nine EDP", ("Ember Nine for Women EDP",), "audience_doubt"),
    ("Ember Nine EDP", ("Ember Nine for Men EDP", "Ember Nine for Women EDT"), "audience_doubt"),
    ("Ember Nine EDP", ("Ember Nine for Men EDP", "Ember Nine Unisex EDP"), "audience_doubt"),
    ("Ember Nine EDP", ("Ember Nine Unisex EDP",), "audience_doubt"),
    # a bare letter or a title with Arabic letters can only refuse
    ("Ember Nine EDP", ("Ember Nine M EDP",), "gender_unknown"),
    ("Ember Nine EDP", ("Ember Nine for Men EDP", "Ember Nine W EDP"), "audience_doubt"),
    ("Ember Nine EDP", ("Ember Nine for Men EDP", "Ember Nine for Women EDP \u0644\u0644\u0646\u0633\u0627\u0621"), "audience_doubt"),
    # silent on the strength: a bottle for women does not tell it, and beside one a plain
    # bottle may be the women's too
    ("Ember Nine for Men", ("Ember Nine for Women EDP",), "strength_unknown"),
    ("Ember Nine for Men", ("Ember Nine for Women EDP", "Ember Nine EDP"), "strength_unknown"),
    ("Ember Nine for Men", ("Ember Nine for Women EDP", "Ember Nine (M) EDP"), None),
    ("Ember Nine for Men", ("Ember Nine EDP",), None),
    ("Ember Nine for Men", ("Ember Nine for Men EDP 50ml",), None),
    # silent on both: one product states both
    ("Ember Nine 100ml", ("Ember Nine for Men EDP",), None),
    ("Ember Nine 100ml", ("Ember Nine for Men", "Ember Nine EDP"), "strength_unknown"),
    ("Ember Nine 100ml", ("Ember Nine for Men EDP", "Ember Nine EDT"), "conc_mismatch"),
)  # fmt: skip

#: and with none: ASK
NO_GENDER = (
    ("Ember Nine EDP", (), None),
    ("Ember Nine EDP", ("Ember Nine for Men EDP",), None),
    ("Ember Nine EDP", ("Ember Nine for Men EDP", "Ember Nine (W) EDT"), "audience_doubt"),
    ("Ember Nine EDP", ("Ember Nine for Men EDP", "Ember Nine W EDP"), "audience_doubt"),
    ("Ember Nine for Men EDP", (), "gender_not_asked"),
    ("Ember Nine (W) EDP", ("Ember Nine EDP",), "gender_not_asked"),
    ("Ember Nine for Men EDT", (), "conc_mismatch"),
    # "unisex" is such a gender only beside a listing for men or for women
    ("Ember Nine Unisex EDP", (), None),
    ("Ember Nine (U) EDP", ("Ember Nine EDP", "Ember Nine Unisex EDP"), None),
    ("Ember Nine EDP", ("Ember Nine Unisex EDP",), None),
    ("Ember Nine Unisex EDP", ("Ember Nine for Men EDP",), "gender_not_asked"),
    ("Ember Nine Unisex EDP", ("Ember Nine for Women",), "gender_not_asked"),
    ("Ember Nine Unisex EDP", ("Ember Nine W EDP",), "gender_not_asked"),
    ("Ember Nine Unisex EDP", ("Ember Nine for Men EDP Gift Set",), "gender_not_asked"),
    # one of another strength, or of another perfume, says nothing of it
    ("Ember Nine Unisex EDP", ("Ember Nine for Men EDT",), None),
    ("Ember Nine Unisex EDP", ("Ember Nine Intense for Men EDP",), None),
    # nor does it take the answer from the listing that names none: "unisex" would answer in its place
    ("Ember Nine EDP", ("Ember Nine Unisex EDP", "Ember Nine for Men EDT"), None),
    ("Ember Nine EDP", ("Ember Nine Unisex", "Ember Nine for Men EDT"), None),
    ("Ember Nine EDP", ("Ember Nine Unisex EDP", "Ember Nine for Men EDT", "Ember Nine (W) EDT"), None),
    # but two genders do where none of them, or not "unisex" alone, stands beside the asked strength
    ("Ember Nine EDP", ("Ember Nine Unisex EDP", "Ember Nine for Men EDP"), "audience_doubt"),
    ("Ember Nine EDP", ("Ember Nine Unisex EDT", "Ember Nine for Men EDT"), "audience_doubt"),
    ("Ember Nine EDP", ("Ember Nine for Men EDT", "Ember Nine (W) EDT"), "audience_doubt"),
    ("Ember Nine Unisex EDT", (), "conc_mismatch"),
)  # fmt: skip

#: titles that are not a normal bottle, or not the asked perfume
NOT_IT = (
    ("Ember Nine EDP 100ml Tester", "pack_word"),
    ("Ember Nine EDP Sample 2ml", "pack_word"),
    ("Ember Nine EDP Gift Set", "pack_word"),
    ("Ember Nine Set EDP 100ml", ""),
    ("Ember Nine EDP 100ml Refill", "pack_word"),
    ("Ember Nine EDP 100ml Refillable", "pack_word"),
    ("Ember Nine EDP 100ml without Cap", "pack_word"),
    ("Ember Nine EDP 100ml (W/O Cap)", "pack_word"),
    ("Ember Nine EDP 100ml, by Perfumes", "counterfeit"),
    ("Ember Nine EDP 100ml - perfume inspired by Otherhouse", ""),
    ("Ember Nine EDP 100ml inspired by Otherhouse", ""),
    ("Ember Nine EDP 100ml 2 pcs", ""),
    ("Ember Nine EDP Set 100ml + 10ml", ""),
    ("Ember Nine Intense EDP", ""),
    ("Ember Nine EDP 100ml | Floral Scent", ""),
    ("Ember EDP 100ml", ""),
    ("Nine Ember EDP", ""),
    ("Ember Nine Hair Mist EDP", ""),
    ("Ember Nine Body Spray EDP", ""),
    ("Ember Nine Oil EDP", ""),
    ("Otherhouse Ember Nine EDP", ""),
    ("Testhouse EDP", ""),
    ("\u0639\u0637\u0631 Ember Nine EDP", ""),
    ("Ember Nine EDP" + "x" * 512, ""),
)

#: questions that the key has no words for: the step reads them as today
AS_TODAY = (
    ("Testhouse Ember Nine EDP 100ml Tester", "EDP"),
    ("Testhouse Ember Nine EDP Gift Set 100ml", "EDP"),
    ("Testhouse Ember Nine Refill EDP 100ml", "EDP"),
    ("Testhouse Ember Nine EDP Sample 2ml", "EDP"),
    ("Testhouse Ember Nine EDP 10ml pack of 3", "EDP"),
    ("Testhouse Ember Nine Parfum Intense 100ml", "Parfum Intense"),
    ("Testhouse Ember Nine Eau de Parfum Intense 100ml", "Parfum Intense"),
    ("Testhouse Ember Nine Eau Fraiche 100ml", "Eau Fraiche"),
    ("Testhouse Ember Nine Extrait EDP 100ml", "EDP"),
    ("Ember Nine EDP 100ml inspired by Testhouse", "EDP"),
    ("\u0639\u0637\u0631 Ember Nine EDP 100ml", "EDP"),
    ("Ember Nine EDP 100ml " + "x" * 512, "EDP"),
)
BY_THE_KEY = (
    (ASK, "EDP"),
    (FOR_MEN, "EDP"),
    ("Ember Nine Eau de Toilette 50ml", "EDT"),
    ("Ember Nine Eau de Cologne 50ml", "EDC"),
    ("Ember Nine Extrait de Parfum 50ml", "Extrait"),
    ("Ember Nine Parfum 50ml", "Parfum"),
    # the app reads "Parfum" here, the key reads a name
    ("Ember Le Parfum 50ml", "Parfum"),
    ("Ember Nine EDP 100ml Refillable", "EDP"),
    ("Ember Nine EDP 100ml without cap", "EDP"),
    ("Testhouse EDP 100ml", "EDP"),
    ("Testhouse Ember Nine EDP 100ml, Oud perfume", "EDP"),
)

#: the listing's title, the gender in the question, the last part of the page address,
#: the answer; the question is ASK or FOR_MEN
ADDRESS = (
    ("Ember Nine EDP", None, "testhouse-ember-nine-edp-100ml", None),
    ("Ember Nine EDP", None, "ember-nine", None),
    ("Ember Nine EDP", None, "ember_nine_eau_de_parfum", None),
    ("Ember Nine EDP", None, "ember-nine-edp-100ml-1", None),
    ("Ember Nine EDP", None, "ember-nine-edt-100ml", "slug_unverified"),
    ("Ember Nine EDP", None, "ember-nine-edp-edt", "slug_unverified"),
    ("Ember Nine EDP", None, "ember-nine-intense-edp", "slug_unverified"),
    ("Ember Nine EDP", None, "ember-edp", "slug_unverified"),
    ("Ember Nine EDP", None, "product-1234", "slug_unverified"),
    ("Ember Nine EDP", None, "ember-nine-body-mist", "slug_unverified"),
    ("Ember Nine EDP", None, "ember%20nine-edp", "slug_unverified"),
    ("Ember Nine EDP", None, "\u0639\u0637\u0631-ember-nine-edp", "slug_unverified"),
    ("Ember Nine EDP", None, "", "slug_unverified"),
    ("Ember Nine EDP", None, None, "slug_unverified"),
    ("Ember Nine EDP", None, "ember-nine-edp-tester", "pack_word"),
    ("Ember Nine EDP", None, "ember-nine-edp-gift-set", "pack_word"),
    ("Ember Nine EDP", None, "ember-nine-edp-refillable", "pack_word"),
    ("Ember Nine EDP", None, "ember-nine-edp-without-cap", "pack_word"),
    ("Ember Nine EDP", None, "ember_nine_edp_w_o_cap", "pack_word"),
    ("Ember Nine EDP", None, "ember-nine-edp-with-cap", None),
    # a set of two sizes: an address has no plus sign
    ("Ember Nine EDP", None, "ember-nine-edp-100ml-10ml", "pack_word"),
    ("Ember Nine EDP", None, "Ember_Nine_EDP_100_ML_and_7.5ML", "pack_word"),
    ("Ember Nine EDP", None, "ember-nine-100ml-edp-100-ml", None),
    ("Ember Nine EDP", None, "ember-nine-edp-%D8%B9%d8%b7", "slug_unverified"),
    (
        "Ember Nine EDP",
        None,
        "ember-nine-edp-inspired-by-otherhouse",
        "slug_unverified",
    ),
    # what the address states counts as stated
    ("Ember Nine EDP", None, "ember-nine-for-men-edp", "gender_not_asked"),
    ("Ember Nine EDP", None, "ember-nine-w-edp", "gender_not_asked"),
    ("Ember Nine EDP", None, "ember_nine_w_edp", "gender_not_asked"),
    ("Ember Nine EDP", None, "ember-nine-f-edp", "gender_not_asked"),
    ("Ember Nine EDP", None, "ember-nine-u-edp", "gender_not_asked"),
    ("Ember Nine EDP", "men", "ember-nine-edp", None),
    ("Ember Nine EDP", "men", "ember-nine-for-men-edp", None),
    ("Ember Nine EDP", "men", "ember-nine-m-edp-100ml", None),
    ("Ember Nine EDP", "men", "ember-nine-for-women-edp", "slug_unverified"),
    ("Ember Nine EDP", "men", "ember-nine-w-edp-100ml", "slug_unverified"),
    ("Ember Nine EDP", "men", "ember-nine-edp-unisex", "slug_unverified"),
    # a title that states a gender: the address must state the same one
    ("Ember Nine for Men EDP", "men", "ember-nine-pour-homme-edp", None),
    ("Ember Nine for Men EDP", "men", "ember-nine-m-edp", None),
    ("Ember Nine for Men EDP", "men", "ember-nine-edp-100ml-m", None),
    ("Ember Nine (M) EDP", "men", "ember-nine-m-100ml", None),
    ("Ember Nine (M) EDP", "men", "ember-nine-m-spray", None),
    ("Ember Nine for Men EDP", "men", "ember-nine-edp", "address_silent"),
    ("Ember Nine for Men EDP", "men", "ember-nine-w-edp", "slug_unverified"),
    ("Ember Nine for Men EDP", "men", "ember-nine-u-edp", "slug_unverified"),
    ("Ember Nine for Men EDP", "men", "m-ember-nine-edp", "slug_unverified"),
    ("Ember Nine for Men EDP", "men", "m-edp-ember-nine", "slug_unverified"),
)

#: names that a page address could be misread on: title, address, the answer
ODD_NAMES = (
    ("Ember 9 EDP 100ml", "ember-9-edp-100ml", None),
    ("Ember 9 EDP 100ml", "ember-edp-9", None),
    ("Ember 9 EDP 100ml", "ember-9-edp-1", "slug_unverified"),
    ("Ember 9 EDP 100ml", "ember-edp", "slug_unverified"),
    ("Ember M EDP 100ml", "ember-m-edp-100ml", None),
    ("Ember M EDP 100ml", "ember-edp-100ml", "slug_unverified"),
    ("Testhouse M EDP 100ml", "testhouse-m-edp-100ml", None),
    ("Ember EDP 100ml", "ember-m-nine-edp", "slug_unverified"),
    # "unisex" is no other bottle where nothing states another gender
    ("Ember Nine EDP 100ml", "ember-nine-edp-u-60ml", None),
    ("Ember Nine EDP 100ml", "ember-nine-unisex", None),
    ("Ember Nine EDP 100ml", "ember-nine-m-edp", "gender_not_asked"),
    ("Ember Nine EDP 100ml", "ember-nine-unisex-edt", "slug_unverified"),
    ("Ember Nine Unisex EDP 100ml", "ember-nine-edp", "address_silent"),
)

#: "unisex" in the title or in the address: the title, the other titles, the address, the
#: answer; the question is ASK
UNISEX = (
    ("Ember Nine Unisex EDP", (), "ember-nine-edp", None),
    ("Ember Nine Unisex EDP", (), "ember-nine-unisex-edp", None),
    ("Ember Nine Unisex EDP", (), "ember-nine-u-edp-100ml", None),
    ("Ember Nine Unisex EDP", (), "ember-nine-for-men-edp", "gender_not_asked"),
    ("Ember Nine Unisex EDP", (), "ember-nine-unisex-edt", "slug_unverified"),
    ("Ember Nine Unisex EDP", ("Ember Nine (M) EDT",), "ember-nine-edp", None),
    ("Ember Nine EDP", ("Ember Nine (M) EDT",), "ember-nine-u-edp", None),
    ("Ember Nine EDP", ("Ember Nine (M)",), "ember-nine-u-edp", "gender_not_asked"),
    ("Ember Nine EDP", ("Ember Nine (U) EDP",), "ember-nine-w-edp", "gender_not_asked"),
)

#: the listing's title, its columns, the address, the rank; the question is FOR_MEN
RANK = (
    ("Ember Nine for Men EDP", {}, "ember-nine-for-men", 0),
    ("Ember Nine for Men", {"concentration": "EDP"}, "ember-nine-for-men", 0),
    ("Ember Nine for Men", {}, "ember-nine-for-men-edp", 0),
    ("Ember Nine for Men", {}, "ember-nine-for-men", 3),
    ("Ember Nine EDP", {}, "ember-nine", 2),
    ("Ember Nine EDP", {}, "ember-nine-m-edp", 0),
    ("Ember Nine EDP", {"audience": "men"}, "ember-nine", 0),
    ("Ember Nine", {}, "ember-nine", 3),
    ("Ember Nine", {}, "ember-nine-edp", 2),
    ("Ember Nine", {}, "ember-nine-m-edp", 0),
    ("Ember Nine", {}, None, 3),
)

#: several offers, each "product address" or "product address shop", and the ranks of the
#: ones that are left. Without a shop's name each offer is another shop's.
#: For FOR_MEN: p0 is silent on the gender, p1 states all, p2 is silent on the strength, p3 on both
OFFERS = (
    {"p0 ember-nine-edp": 2, "p1 ember-nine-for-men-edp": 0, "p2 ember-nine-for-men": 3},
    {"p0 ember-nine-edp": 2, "p0 ember-nine-m-edp": 0},
    # one shop with a page that says it and one that does not: two bottles, in every shop
    {"p0 ember-nine-edp a": None, "p1 ember-nine-for-men-edp a": 0, "p0 ember-nine b": None},
    {"p2 ember-nine-for-men a": None, "p1 ember-nine-for-men-edp a": 0, "p2 ember-nine-m b": None},
    # but the pages of the same product that say it themselves
    {"p0 ember-nine a": None, "p1 ember-nine-for-men a": 0, "p0 ember-nine b": None, "p0 ember-nine-m b": 0},
    {"p2 ember-nine-m a": None, "p1 ember-nine-m-edp a": 0, "p2 ember-nine-m b": None, "p2 ember-nine-m-edp b": 0},
    # it counts for that product alone, and for that word alone
    {"p0 ember-nine-edp a": None, "p1 ember-nine-for-men-edp a": 0, "p2 ember-nine-for-men b": 3},
    {"p0 ember-nine-edp a": None, "p1 ember-nine-for-men-edp a": 0, "p3 ember-nine-edp b": 2},
    {"p2 ember-nine-for-men a": None, "p1 ember-nine-for-men-edp a": 0, "p3 ember-nine b": 3},
    {"p3 ember-nine a": None, "p0 ember-nine-edp a": 2, "p3 ember-nine-edp b": 2, "p3 ember-nine c": None},
    # its title says it, or its address alone
    {"p0 ember-nine-edp a": None, "p1 ember-nine a": 0},
    {"p2 ember-nine-for-men a": None, "p1 ember-nine a": 0},
    {"p0 ember-nine a": None, "p0 ember-nine-m-edp a": 0},
    {"p2 ember-nine-for-men a": None, "p2 ember-nine-for-men-edp a": 0},
    # each says what the other leaves out
    {"p0 ember-nine-edp a": None, "p2 ember-nine-for-men a": None},
    {"p0 ember-nine-edp a": 2, "p2 ember-nine-for-men b": 3},
    # an address that states another value speaks for all of them
    {"p2 ember-nine-for-men": None, "p2 ember-nine-for-men-edt": 0, "p1 ember-nine": 0},
    {"p2 ember-nine-for-men": None, "p2 ember-nine-for-men-edt-new": 0},
    {"p0 ember-nine-edp": None, "p0 ember-nine-w-edp": 0},
    {"p0 ember-nine-edp": None, "p0 ember-nine-u-edp": 0},
    {"p0 ember-nine-edp": None, "p0 new-ember-nine-edp-for-women": 0},
    # so does one of a product that holds the pages of two bottles
    {"p0 ember-nine-edp": None, "p1 ember-nine-for-men-edp": 0, "p1 ember-nine-for-women-edp": 0},
    # a twin whose every page is for women is none
    {"p2 ember-nine-for-men": None, "p1 ember-nine-for-women-edp": 0},
    {"p2 ember-nine-for-men": 3, "p1 ember-nine-for-women-edp": 0, "p1 ember-nine-edp": 0},
)  # fmt: skip
#: the same for ASK, with the title "Ember Nine EDP" alone and with others beside it
OFFERS_NO_GENDER = (
    ((), {"p0 ember-nine-edp": 0, "p0 ember-nine-m-edp": 0}),
    ((), {"p0 ember-nine": None, "p0 ember-nine-m": 0, "p0 ember-nine-w": 0}),
    (("Ember Nine for Men EDP",), {"p0 ember-nine": None, "p0 ember-nine-w": 0}),
    (("Ember Nine for Men EDP",), {"p0 ember-nine": 0, "p0 ember-nine-m": 0}),
    (("Ember Nine 50ml",), {"p1 ember-nine": 3, "p0 ember-nine-edp": 0}),
    (("Ember Nine 50ml",), {"p1 ember-nine a": None, "p0 ember-nine-edp a": 0, "p1 ember-nine b": None}),
    (("Ember Nine 50ml",), {"p1 ember-nine": None, "p0 ember-nine-for-women-edp": 0}),
    (("Ember Nine 50ml",), {"p1 ember-nine": 3, "p0 ember-nine-for-women-edp": 0, "p0 ember-nine-edp": 0}),
    # "unisex" in an address says no gender, but it is a second one beside "men"
    ((), {"p0 ember-nine": 0, "p0 ember-nine-u": 0}),
    ((), {"p0 ember-nine": None, "p0 ember-nine-u": None, "p0 ember-nine-m": 0}),
    (("Ember Nine for Men EDP",), {"p0 ember-nine": None, "p0 ember-nine-u": None}),
    (("Ember Nine 50ml",), {"p1 ember-nine": 3, "p0 ember-nine-unisex-edp": 0}),
    # a title that says it answers after the others, and before the silent ones
    (("Ember Nine Unisex EDP",), {"p0 ember-nine": 0, "p1 ember-nine-unisex": 1, "p1 ember-nine": 1}),
    (("Ember Nine Unisex EDP",), {"p0 ember-nine a": 0, "p1 ember-nine a": 1}),
    # also beside one for men of another strength, and where the address alone says it
    (("Ember Nine Unisex EDP", "Ember Nine for Men EDT"), {"p0 ember-nine": 0, "p1 ember-nine-unisex": 1}),
    (("Ember Nine for Men EDT",), {"p0 ember-nine": 0, "p0 ember-nine-u": 0}),
    (("Ember Nine Unisex 50ml",), {"p1 ember-nine": 3, "p1 ember-nine-u-edp": 1}),
    # and not at all beside an address for men or for women
    (("Ember Nine Unisex EDP",), {"p0 ember-nine": None, "p1 ember-nine": None, "p0 ember-nine-m": 0}),
    (("Ember Nine Unisex EDP",), {"p1 ember-nine": None, "p1 ember-nine-u": None, "p1 ember-nine-m": 0}),
    (("Ember Nine Unisex EDP", "Ember Nine 50ml"), {"p1 ember-nine": None, "p2 ember-nine-w": 3}),
    # an address with other letters is heard, too
    ((), {"p0 ember-nine": None, "p0 ember-nine-m-%D8%B9%d8%b7": 0, "p0 ember-nine-w": 0}),
    (("Ember Nine 50ml",), {"p1 ember-nine": None, "p1 ember-nine-edt-%D8%B9%d8%b7": 0}),
    (("Ember Nine 50ml",), {"p1 ember-nine": None, "p1 ember-nine-edt-\u0639\u0637\u0631": 0}),
    # nothing is left unsaid where no gender is asked for, whatever another page says
    ((), {"p0 ember-nine-edp a": 0, "p0 ember-nine-m-edp a": 0}),
    (("Ember Nine 50ml",), {"p1 ember-nine": None, "p1 ember-nine-edt": 0}),
)  # fmt: skip


def _mod():
    """The module, imported inside the row: a missing one is an AssertionError."""
    spec = importlib.util.find_spec(MODULE)
    assert spec is not None, MODULE_REL + " is missing (CK2b-P2-6 not built)"
    return importlib.import_module(MODULE)


def _row(name, number=0, brand=TH, concentration=None, audience=None):
    return {
        "id": "p%d" % number,
        "brand": brand,
        "name": name,
        "concentration": concentration,
        "audience": audience,
    }


def _reading(rows, name=ASK, strength="EDP", gender=None, typed=None, doubt=False):
    typed = name if typed is None else typed
    return _mod().KeyReading(name, typed, strength, gender, rows, doubt=doubt)


def _store(title, others, **columns):
    """The listing is p0, the other titles are p1, p2 ..."""
    first = [_row(title, **columns)]
    return first + [_row(other, n) for n, other in enumerate(others, 1)]


@pytest.mark.parametrize("title, column, others, answer", STRENGTH)
def test_ck2b_p2_6_02_strength(title, column, others, answer):
    rows = _store(title, others, concentration=column)
    assert _reading(rows).product("p0") == answer


@pytest.mark.parametrize("title, others, answer", GENDER)
def test_ck2b_p2_6_03_the_question_names_a_gender(title, others, answer):
    rows = _store(title, others)
    assert _reading(rows, FOR_MEN, gender="men").product("p0") == answer


@pytest.mark.parametrize("title, others, answer", NO_GENDER)
def test_ck2b_p2_6_04_the_question_names_no_gender(title, others, answer):
    assert _reading(_store(title, others)).product("p0") == answer


@pytest.mark.parametrize("title, answer", NOT_IT)
def test_ck2b_p2_6_05_not_a_bottle_of_it(title, answer):
    """Whatever else the store holds: a plain bottle beside it changes nothing."""
    assert _reading(_store(title, ())).product("p0") == answer
    assert _reading(_store(title, ("Ember Nine EDP",))).product("p0") == answer


def test_ck2b_p2_6_06_the_gender_column():
    """The column counts as stated. A word that is no gender equals none."""
    for column, asked, answer in (
        ("men", "men", None),
        ("women", "men", "audience_doubt"),
        ("?", "men", "audience_doubt"),
        ("men", None, "gender_not_asked"),
        ("?", None, "gender_not_asked"),
        ("unisex", None, None),
        ("unisex", "men", "audience_doubt"),
    ):
        rows = _store("Ember Nine EDP", (), audience=column)
        name = FOR_MEN if asked else ASK
        assert _reading(rows, name, gender=asked).product("p0") == answer
    rows = _store("Ember Nine for Men EDP", (), audience="women")
    assert _reading(rows, FOR_MEN, gender="men").product("p0") == "audience_doubt"
    # beside a column that says men, "unisex" is a second gender
    rows = [_row("Ember Nine Unisex EDP"), _row("Ember Nine EDP", 1, audience="men")]
    assert _reading(rows).product("p0") == "gender_not_asked"
    # and it is known to the silent ones
    rows = [_row("Ember Nine EDP"), _row("Ember Nine EDP 50ml", 1, audience="men")]
    assert _reading(rows, FOR_MEN, gender="men").product("p0") is None
    # not from a product that states two strengths
    rows[1]["concentration"] = "EDT"
    assert _reading(rows, FOR_MEN, gender="men").product("p0") == "gender_unknown"
    # a gender in the column that was not asked for tells no strength either
    rows = [_row("Ember Nine 100ml"), _row("Ember Nine EDP", 1, audience="men")]
    assert _reading(rows).product("p0") == "strength_by_gender"
    assert _reading(rows, FOR_MEN, gender="men").product("p0") is None


def test_ck2b_p2_6_07_a_strength_column_is_known_to_the_silent_ones():
    for column, answer in (("EDP", None), ("EDT", "conc_mismatch")):
        rows = [_row("Ember Nine 100ml"), _row("Ember Nine", 1, concentration=column)]
        assert _reading(rows).product("p0") == answer
    # a word of the app that the key does not know is another strength
    rows = [_row("Ember Nine 100ml"), _row("Ember Nine EDP", 1)]
    rows += [_row("Ember Nine", 2, concentration="Eau Fraiche")]
    assert _reading(rows).product("p0") == "conc_mismatch"
    # a name goes on behind a dash as long as neither strength nor size was named
    rows[2] = _row("Ember Nine - Intense", 2, concentration="EDT")
    assert _reading(rows).product("p0") is None


def test_ck2b_p2_6_08_a_name_that_says_the_gender():
    """ "Ember Gentleman" is asked for by its name: that is a gender in the question."""
    rows = [_row("Ember Gentleman EDP"), _row("Ember Gentleman for Men EDP", 1)]
    rows += [_row("Ember Gentleman for Women EDP", 2)]
    reading = _reading(rows, "Ember Gentleman EDP 100ml")
    assert [reading.product("p%d" % n) for n in range(3)] == [
        None,
        None,
        "audience_doubt",
    ]
    assert reading.address("p0", "ember-gentleman-edp") is None
    # and it tells the strength to a silent one of that name
    silent = _reading([*rows, _row("Ember Gentleman", 3)], "Ember Gentleman EDP 100ml")
    assert silent.product("p3") is None
    # the user's word goes against the name: no answer
    reading = _reading(rows, "Ember Gentleman for Women EDP 100ml", gender="women")
    assert {reading.product("p%d" % n) for n in range(3)} == {"audience_doubt"}
    # nor to a question that says a second one
    both = "Ember Nine Unisex for Men EDP 100ml"
    reading = _reading([_row("Ember Nine for Men EDP")], both, gender="men")
    assert reading.applies and reading.product("p0") == "audience_doubt"
    # "Her" is a whole name
    reading = _reading([_row("Testhouse Her EDP")], "Testhouse Her EDP", gender="women")
    assert reading.product("p0") is None
    assert reading.address("p0", "testhouse-her-edp") is None


def test_ck2b_p2_6_08b_unisex_is_asked_for():
    """Where the user typed it, "unisex" is a gender like the others."""
    name = "Testhouse Ember Nine Unisex EDP 100ml"
    rows = [_row("Ember Nine EDP"), _row("Ember Nine Unisex EDP", 1)]
    reading = _reading(rows, name, gender="unisex")
    assert reading.applies and reading.twins("p0") == {"p1"}
    assert reading.product("p0") is None and reading.product("p1") is None
    assert reading.address("p1", "ember-nine-unisex-edp") is None
    assert reading.address("p1", "ember-nine-edp") == "address_silent"
    offers = {0: ("p0", "a", "ember-nine-edp"), 1: ("p1", "b", "ember-nine-unisex")}
    assert reading.rank(offers, {"p0", "p1"}) == {0: 2, 1: 0}
    # nothing says it of the silent one, or something says another one
    assert _reading(rows[:1], name, gender="unisex").product("p0") == "gender_unknown"
    rows.append(_row("Ember Nine for Men EDP", 2))
    reading = _reading(rows, name, gender="unisex")
    assert [reading.product("p%d" % n) for n in range(3)] == [
        "audience_doubt",
        None,
        "audience_doubt",
    ]


def test_ck2b_p2_6_09_houses(monkeypatch):
    """Two spellings of one house are one house; the same name elsewhere is not."""
    key = importlib.import_module("app.services.kb_store_key")
    monkeypatch.setitem(key._HOUSES, "testhouse", ("testhouseparis",))
    monkeypatch.setitem(key._HOUSE_OF, "testhouseparis", "testhouse")
    rows = [_row("Ember Nine 100ml"), _row("Ember Nine EDP", 1, "Testhouse Paris")]
    reading = _reading(rows, "Testhouse Paris Ember Nine EDP 100ml")
    assert reading.product("p0") is None and reading.product("p1") is None
    assert reading.house("p0") == reading.house("p1") == "testhouse"
    rows = [_row("Ember Nine 100ml"), _row("Ember Nine EDP", 1, "Otherhouse")]
    reading = _reading(rows, "Ember Nine EDP 100ml")
    assert reading.product("p0") == "strength_unknown"
    assert reading.product("p1") is None
    assert (reading.house("p0"), reading.house("p1")) == ("testhouse", "otherhouse")
    # a title that the key cannot read has none
    assert _reading([_row("\u0639\u0637\u0631")]).house("p0") == ""
    # the house that the question names is read under each row's own brand
    reading = _reading(rows, ASK)
    assert reading.product("p1") == ""


@pytest.mark.parametrize(
    "brand, title, answer",
    (
        ("Testhouse Perfumes", "Ember Nine EDT", "conc_mismatch"),
        ("Scent Corner", "Testhouse Ember Nine EDT 100ml", "conc_mismatch"),
        ("Scent Corner", "Testhouse Ember Nine EDT Set 100ml + 10ml", "conc_mismatch"),
        ("Scent Corner", "Ember Nine by Testhouse EDT 100ml", "conc_mismatch"),
        ("Scent Corner", "Ember Nine EDT 100ml", None),
        ("Scent Corner", "Testhouse Ember Nine Intense EDT", None),
        ("Otherhouse", "Ember Nine EDT Set 100ml + 10ml", None),
    ),
)
def test_ck2b_p2_6_09b_the_house_under_another_brand(brand, title, answer):
    """A shop's own name as the brand: the title may still be this perfume."""
    rows = [_row("Ember Nine 100ml"), _row("Ember Nine EDP 50ml", 1)]
    assert _reading([*rows, _row(title, 2, brand)]).product("p0") == answer


def test_ck2b_p2_6_09c_a_house_as_names_write_it(monkeypatch):
    """The key leaves "Parfums de" out of a name, and folds the spellings of a brand."""
    key = importlib.import_module("app.services.kb_store_key")
    monkeypatch.setitem(key._HOUSES, "testhouse", ("testhouseparis",))
    monkeypatch.setitem(key._HOUSE_OF, "testhouseparis", "testhouse")
    for brand, title in (
        ("Parfums de Velmora", "Parfums de Velmora Ember Nine EDT"),
        ("Parfums de Velmora", "Ember Nine EDT by Parfums de Velmora"),
        ("Testhouse Paris", "Testhouse Paris Ember Nine EDT"),
        ("Testhouse Paris", "Testhouse Ember Nine EDT"),
    ):
        rows = [_row("Ember Nine", brand=brand), _row("Ember Nine EDP", 1, brand)]
        assert _reading(rows, "Ember Nine EDP").product("p0") is None, title
        rows.append(_row(title, 2, "Scent Corner"))
        assert _reading(rows, "Ember Nine EDP").product("p0") == "conc_mismatch", title


@pytest.mark.parametrize(
    "exact, unisex", ((TH, "TH"), ("TH", TH), ("TH", "TH"), (TH + " London", "TH"))
)
def test_ck2b_p2_6_09f_one_house_hears_the_same(monkeypatch, exact, unisex):
    """A title under a shop's own brand names the house as one of its listings does. What
    it says of men is a doubt for all of them, also for the one that says "unisex".
    """
    key = importlib.import_module("app.services.kb_store_key")
    others = ("th", "testhouselondon")
    monkeypatch.setitem(key._HOUSES, "testhouse", others)
    for other in others:
        monkeypatch.setitem(key._HOUSE_OF, other, "testhouse")
    rows = [_row("Ember Nine EDP", 0, exact), _row("Ember Nine Unisex EDP", 1, unisex)]
    reading = _reading(rows, "Ember Nine EDP")
    assert reading.product("p0") is None and reading.product("p1") is None
    doubt = ["audience_doubt", "gender_not_asked"]
    for title in ("TH Ember Nine for Men EDP", "Ember Nine by TH for Men EDP 50ml"):
        reading = _reading([*rows, _row(title, 2, "Scent Corner")], "Ember Nine EDP")
        assert [reading.product(i) for i in ("p0", "p1")] == doubt, title
        assert reading.beside("p0") == reading.beside("p1") == {"p0", "p1", "p2"}
    # and where only the page address of that listing says it
    rows.append(_row("TH Ember Nine EDP", 2, "Scent Corner"))
    reading = _reading(rows, "Ember Nine EDP")
    assert reading.beside("p0") == reading.beside("p1") == {"p2"}
    offers = {0: ("p0", "a", "ember-nine-edp"), 1: ("p1", "b", "ember-nine-edp")}
    assert reading.rank(offers, {"p0", "p1"}) == {0: 0, 1: 1}
    offers[2] = ("p2", "c", "th-ember-nine-for-men-edp")
    assert reading.rank(offers, {"p0", "p1"}) == {}


def test_ck2b_p2_6_09d_a_brand_that_is_no_house():
    """No word is left of it. In a title such a word may be the strength: the key takes it
    out as the house, and a "Parfum" would answer as a bottle that says nothing."""
    for brand in ("Parfum", "The Perfumes", "Eau de Parfum", "Gift Set"):
        rows = [
            _row("Ember Nine " + brand, brand=brand),
            _row("Ember Nine EDP", 1, brand),
        ]
        reading = _reading(rows, "Ember Nine EDP")
        assert reading.applies, brand
        assert {reading.product("p0"), reading.product("p1")} == {""}, brand


def test_ck2b_p2_6_09e_a_question_that_names_the_house_alone():
    """No perfume is asked for: no title answers, also none that has no name either."""
    rows = [_row("Testhouse EDP 100ml"), _row("Ember Nine EDP", 1)]
    for name in ("Testhouse EDP 100ml", "EDP 100ml"):
        reading = _reading(rows, name)
        assert reading.applies, name
        assert {reading.product("p0"), reading.product("p1")} == {""}, name


@pytest.mark.parametrize("name, strength", AS_TODAY)
def test_ck2b_p2_6_10_questions_that_keep_the_old_reading(name, strength):
    rows = [_row("Ember Nine EDP")]
    assert _reading(rows, name, strength).applies is False


@pytest.mark.parametrize("name, strength", BY_THE_KEY)
def test_ck2b_p2_6_11_questions_that_the_key_reads(name, strength):
    rows = [_row("Ember Nine EDP"), _row("Ember EDP Tester", 1, "Otherhouse")]
    assert _reading(rows, name, strength).applies is True
    assert _reading([], name, strength).applies is True
    # a stored brand that the key cannot read is no word of the question
    rows.append(_row("Ember Nine EDP", 2, "\u0639\u0637\u0631"))
    reading = _reading(rows, name, strength)
    assert reading.applies is True and reading.product("p2") == ""


def test_ck2b_p2_6_12_a_whole_sentence():
    """The name is a part of what the user typed. The pack is read from all of it."""
    rows = [_row("Ember Nine EDP"), _row("Ember Nine EDP Refillable", 1)]
    typed = "which shop sells the ember nine edp 100ml"
    reading = _reading(rows, "Ember Nine", typed=typed)
    assert reading.applies and reading.product("p0") is None
    assert reading.product("p1") == "pack_word"
    assert not _reading(rows, "Ember Nine", typed=typed + " tester").applies
    # nor does the name alone keep a word that the user did not type
    for name in ("Ember Nine Tester", "\u0639\u0637\u0631 Ember Nine"):
        assert not _reading(rows, name, typed=typed).applies
    arabic = typed + " \u0639\u0637\u0631"
    assert not _reading(rows, "Ember Nine", typed=arabic).applies
    # another name behind a dash stays a part of the name
    typed, named = (
        "price of ember edp 100ml oud perfume",
        "Ember EDP 100ml - Oud Perfume",
    )
    reading = _reading([_row("Ember EDP")], named, typed=typed)
    assert reading.applies and reading.product("p0") == ""
    # "refillable" may belong to another perfume of the sentence
    typed = "which shop sells the ember nine edp 100ml"
    for word in (" refillable", " without cap"):
        assert not _reading(rows, "Ember Nine", typed=typed + word).applies, word
    typed = "which shop sells the ember nine refillable edp 100ml"
    reading = _reading(rows, "Ember Nine Refillable", typed=typed)
    assert reading.applies and reading.product("p0") == "pack_word"
    assert reading.product("p1") is None
    assert reading.address("p1", "ember-nine-refillable") is None
    assert reading.address("p1", "ember-nine-edp") == "pack_word"
    assert not _reading(rows, "Ember Nine Refillable", typed=ASK).applies
    # the user's gender stands in the sentence, not in the name
    reading = _reading(rows, "Ember Nine", gender="men", typed=ASK + " for men")
    assert reading.applies and reading.product("p0") == "gender_unknown"


def test_ck2b_p2_6_12b_a_gender_that_the_step_did_not_read():
    """The user may have asked for it: the question keeps the old reading."""
    rows = [_row("Ember Nine EDP")]
    for typed in (
        "compare testhouse ember nine (W) edp 100ml with another one",
        "the female ember nine edp 100ml",
        "ember nine w edp 100ml",
        "ember nine w 3.4 oz edp",
        "ember nine w 3.4 fl oz edp",
        "ember nine w le parfum edp",
    ):
        assert not _reading(rows, "Ember Nine", typed=typed).applies, typed
        assert _reading(rows, "Ember Nine", typed=typed, gender="women").applies, typed
    # a letter or a word that the name keeps is no such gender
    typed = "ember nine w edp 100ml"
    assert _reading(rows, "Ember Nine W", typed=typed).applies
    typed = "the ember gentleman edp 100ml"
    assert _reading(rows, "Ember Gentleman", typed=typed).applies
    # nor does the name say one that the user did not type
    typed = "how much is ember nine edp 100ml"
    assert not _reading(rows, "Ember Nine for Men", typed=typed).applies
    assert _reading(rows, "Ember Nine for Men", typed=typed, gender="men").applies


@pytest.mark.parametrize("title, gender, page, answer", ADDRESS)
def test_ck2b_p2_6_13_the_page_address(title, gender, page, answer):
    rows = _store(title, ("Ember Nine for Men EDP",))
    reading = _reading(rows, FOR_MEN if gender else ASK, gender=gender)
    assert reading.product("p0") is None
    assert reading.address("p0", page) == answer


@pytest.mark.parametrize("title, page, answer", ODD_NAMES)
def test_ck2b_p2_6_14_names_with_numbers_and_letters(title, page, answer):
    reading = _reading([_row(title)], title)
    assert reading.product("p0") is None
    assert reading.address("p0", page) == answer


@pytest.mark.parametrize("title, others, page, answer", UNISEX)
def test_ck2b_p2_6_14b_the_page_of_a_unisex_perfume(title, others, page, answer):
    reading = _reading(_store(title, others))
    assert reading.product("p0") is None
    assert reading.address("p0", page) == answer


@pytest.mark.parametrize("title, columns, page, rank", RANK)
def test_ck2b_p2_6_15_what_an_offer_leaves_unsaid(title, columns, page, rank):
    rows = _store(title, ("Ember Nine for Men EDP",), **columns)
    reading = _reading(rows, FOR_MEN, gender="men")
    assert reading.product("p0") is None
    assert reading.rank({"o": ("p0", "a", page)}, {"p1"}) == {"o": rank}


def _ranked(reading, offers, sold=frozenset({"p0", "p1", "p2"})):
    """The table's offers: every product may answer, and the ranks are the table's."""
    asked = {}
    for text in offers:
        product, page, *shop = text.split()
        asked[text] = product, "".join(shop) or text, page
        assert reading.product(product) is None
    left = {text: rank for text, rank in offers.items() if rank is not None}
    assert reading.rank(asked, sold) == left
    assert reading.rank(dict(reversed(asked.items())), sold) == left


@pytest.mark.parametrize("offers", OFFERS)
def test_ck2b_p2_6_16_several_offers(offers):
    others = ("Ember Nine for Men EDP", "Ember Nine for Men", "Ember Nine")
    rows = _store("Ember Nine EDP", others)
    _ranked(_reading(rows, FOR_MEN, gender="men"), offers)


@pytest.mark.parametrize("others, offers", OFFERS_NO_GENDER)
def test_ck2b_p2_6_16b_several_offers_and_no_gender_asked(others, offers):
    _ranked(_reading(_store("Ember Nine EDP", others)), offers)


def test_ck2b_p2_6_16c_the_twin_is_sold_in_the_asked_size():
    """A silent bottle of a size that the asked perfume is not sold in is another one."""
    rows = _store("Ember Nine EDP", ("Ember Nine for Men EDP", "Ember Nine for Men"))
    reading = _reading(rows, FOR_MEN, gender="men")
    silent = {"p0 ember-nine": 2, "p2 ember-nine": 3}
    stating = {"p1 ember-nine-m": 0, "p0 ember-nine-m": 0, "p2 ember-nine-edp": 0}
    refused = dict.fromkeys(silent)
    _ranked(reading, {**silent, **stating}, {"p1"})
    for sold in ((), {"p2"}, {"p9"}):
        _ranked(reading, {**refused, **stating}, sold=set(sold))
    # these are the products whose sizes count
    assert [reading.twins("p%d" % n) for n in range(3)] == [{"p1"}, set(), {"p0", "p1"}]
    _ranked(reading, {"p0 ember-nine": None, "p2 ember-nine": 3}, {"p0"})
    # an address for women: the plain bottle tells nothing about the men's any more
    women = {"p1 ember-nine-w-edp": 0}
    _ranked(reading, {"p2 ember-nine": None, **women}, {"p0"})
    _ranked(reading, {"p2 ember-nine": None, **women}, {"p1"})
    _ranked(reading, {"p2 ember-nine": 3, "p1 ember-nine": 0, **women}, {"p1"})
    # an address for men does not make a plain bottle the twin of a title without a gender
    size = _reading(
        _store("Ember Nine", ("Ember Nine EDP", "Ember Nine (M) EDP")),
        FOR_MEN,
        gender="men",
    )
    _ranked(size, {"p0 ember-nine-m": None}, {"p0", "p1"})
    _ranked(size, {"p0 ember-nine-m": 3}, {"p2"})
    others = ("Ember Nine for Women EDP", "Ember Nine EDP", "Ember Nine (M) EDP")
    beside = _reading(_store("Ember Nine for Men", others), FOR_MEN, gender="men")
    assert beside.twins("p0") == {"p3"}
    # where the question names no gender, one that states a gender is no twin
    rows = [_row("Ember Nine"), _row("Ember Nine (W) EDP", 1)]
    assert _reading(rows).twins("p0") == set()
    reading = _reading([*rows, _row("Ember Nine EDP", 2)])
    assert reading.twins("p0") == {"p2"}
    _ranked(reading, {"p0 ember-nine": 3}, {"p2"})
    _ranked(reading, {"p0 ember-nine": None}, {"p0", "p1"})
    # "unisex" is one only beside men or women
    rows = [_row("Ember Nine (U)"), _row("Ember Nine Unisex EDP", 1)]
    reading = _reading(rows)
    assert reading.twins("p0") == {"p1"} and reading.twins("p1") == set()
    _ranked(reading, {"p0 ember-nine": 3, "p1 ember-nine": 1}, {"p1"})
    _ranked(reading, {"p0 ember-nine": None, "p1 ember-nine": 1}, {"p0"})
    assert _reading([*rows, _row("Ember Nine (M) EDP", 2)]).twins("p0") == set()


@pytest.mark.parametrize(
    "title, page, shop, rank",
    (
        # refused itself, but its address states a second strength
        ("Ember Nine for Men 100ml", "ember-nine-for-men-edt", "c", None),
        ("Ember Nine for Men 100ml", "ember-nine-for-men", "c", 3),
        ("Ember Nine Tester 100ml", "ember-nine-edt-tester", "c", None),
        # so does that of a title with other letters: it may be this perfume
        ("Ember Nine \u0639\u0637\u0631 100ml", "ember-nine-edt", "c", None),
        # another bottle of the same shop states the strength: the silent one is not it
        ("Ember Nine for Men EDP 100ml", "ember-nine-for-men-edp", "a", None),
        ("Ember Nine for Men EDP 100ml", "ember-nine-for-men-edp", "c", 3),
        ("Ember Nine EDP Refillable 100ml", "ember-nine-refillable", "a", None),
        # a tester is the same bottle in another pack
        ("Ember Nine EDP 100ml Tester", "ember-nine-edp-tester", "a", 3),
        # another perfume says nothing
        ("Ember Nine Intense EDT 100ml", "ember-nine-intense-edt", "a", 3),
    ),
)
def test_ck2b_p2_6_16f_a_product_that_may_not_answer(title, page, shop, rank):
    """Its offers are no answers, but they are heard."""
    reading = _reading(_store("Ember Nine 100ml", ("Ember Nine EDP 100ml", title)))
    assert reading.product("p0") is None and reading.product("p2") is not None
    assert reading.beside("p0") == ({"p2"} if "Intense" not in title else set())
    offers = {0: ("p0", "a", "ember-nine"), 1: ("p1", "b", "ember-nine-edp")}
    left = {1: 0} if rank is None else {0: rank, 1: 0}
    assert reading.rank({**offers, 2: ("p2", shop, page)}, {"p0", "p1"}) == left


@pytest.mark.parametrize(
    "title, page, rank",
    (
        # its address alone says for whom, in the asked strength or in none
        ("Ember Nine EDP Tester", "ember-nine-m-edp-tester", None),
        ("Ember Nine Tester", "ember-nine-for-women-tester", None),
        # in another strength, for another perfume, or "unisex" too
        ("Ember Nine EDT", "ember-nine-m-edt", 1),
        ("Ember Nine Intense EDP", "ember-nine-intense-m-edp", 1),
        ("Ember Nine EDP Tester", "ember-nine-unisex-tester", 1),
    ),
)
def test_ck2b_p2_6_16g_unisex_beside_one_that_may_not_answer(title, page, rank):
    reading = _reading(_store("Ember Nine Unisex EDP 100ml", (title,)))
    assert reading.product("p0") is None and reading.product("p1") is not None
    offers = {0: ("p0", "a", "ember-nine-edp"), 1: ("p1", "b", page)}
    assert reading.rank(offers, {"p0"}) == ({} if rank is None else {0: rank})


#: the pages of smaller sizes, and how two pages of the asked size then answer: one of p0, which
#: leaves the strength out, and one of p1, which states it. p2 leaves it out too and has no page
#: of the asked size; p3 is another perfume
SMALLER = (
    ((), {0: 3, 1: 0}),
    (("p0 ember-nine-50ml",), {0: 3, 1: 0}),
    # no second page of a shop: it says the strength of every size of that listing
    (("p0 ember-nine-edp-50ml",), {0: 3, 1: 0}),
    (("p0 ember-nine-edt-50ml",), {1: 0}),
    (("p1 ember-nine-edt-50ml",), {1: 0}),
    (("p2 ember-nine-edt-30ml",), {1: 0}),
    (("p3 ember-nine-intense-edt-30ml",), {0: 3, 1: 0}),
    (("p0 ember-nine-m-50ml",), {0: 3, 1: 0}),
    (("p0 ember-nine-m-50ml", "p2 ember-nine-w-30ml"), {}),
)


@pytest.mark.parametrize("pages, left", SMALLER)
def test_ck2b_p2_6_16h_the_pages_of_smaller_sizes(pages, left):
    """They tell what a listing is, and they are no answers themselves."""
    others = ("Ember Nine EDP 100ml", "Ember Nine", "Ember Nine Intense EDT 100ml")
    reading = _reading(_store("Ember Nine 100ml", others))
    offers = {0: ("p0", "a", "ember-nine"), 1: ("p1", "b", "ember-nine-edp")}
    smaller = [tuple(page.split()) for page in pages]
    assert reading.rank(offers, {"p0", "p1"}, smaller) == left
    assert reading.rank(offers, {"p0", "p1"}, smaller[::-1]) == left


def test_ck2b_p2_6_16d_a_name_of_the_house_alone():
    """The shop left the name out: "Intense" alone may be any perfume of the house."""
    title = "Testhouse Pour Femme Intense EDP"
    rows = [_row("INTENSE EDP 200ML"), _row(title + " 100ml for Women", 1)]
    reading = _reading(rows, title + " 200ml", gender="women")
    assert reading.product("p0") == "" and reading.product("p1") is None


def test_ck2b_p2_6_16i_how_an_offer_answers():
    """The four numbers in order, and the ones that are silent: "unisex" leaves nothing out."""
    mod = _mod()
    names = (mod.AS_ASKED, mod.UNISEX_TOO, mod.NO_GENDER, mod.NO_STRENGTH)
    assert names == (0, 1, 2, 3)
    rows = _store(
        "Ember Nine EDP", ("Ember Nine (U) EDP", "Ember Nine", "Ember Nine (U)")
    )
    offers = {n: ("p%d" % n, "shop %d" % n, "ember-nine") for n in range(4)}
    sold = {"p0", "p1", "p2", "p3"}
    # the question names no gender: "unisex" beside a strength that is left out is silent
    assert _reading(rows).rank(offers, sold) == {0: 0, 1: 1, 2: 3, 3: 3}
    # it names one that the first listing does not state
    rows = _store("Ember Nine EDP", ("Ember Nine for Men EDP", "Ember Nine"))
    del offers[3]
    ranks = _reading(rows, FOR_MEN, gender="men").rank(offers, sold)
    assert ranks == {0: 2, 1: 0, 2: 3}


def test_ck2b_p2_6_16e_no_offers():
    assert _reading([_row("Ember Nine EDP")]).rank({}, {"p0"}) == {}


def test_ck2b_p2_6_17_a_broken_row_is_a_doubt():
    """It may hold a second value: a silent listing does not answer then."""
    rows = [_row("Ember Nine 100ml"), _row("Ember Nine for Men EDP", 1)]
    rows += [_row("Ember Nine EDP", 2)]
    rows += [_row("Ember Nine for Men", 3)]
    for doubt, answers in (
        (False, [None, None, None, None]),
        (True, ["audience_doubt", None, "audience_doubt", "strength_unknown"]),
    ):
        reading = _reading(rows, FOR_MEN, gender="men", doubt=doubt)
        assert [reading.product("p%d" % n) for n in range(4)] == answers
    rows = [_row("Ember Nine"), _row("Ember Nine for Men EDP", 1)]
    assert _reading(rows).product("p0") == "strength_by_gender"
    # it may say men or women
    reading = _reading([_row("Ember Nine Unisex EDP")], doubt=True)
    assert reading.product("p0") == "gender_not_asked"
    # nor where neither the question nor the listing names a gender
    assert (
        _reading([_row("Ember Nine EDP")], doubt=True).product("p0") == "audience_doubt"
    )


def test_ck2b_p2_6_18_every_small_store():
    """All stores of up to three titles, against the rule in other words."""
    kinds = list(itertools.product((None, "EDP", "EDT"), (*GENDERS, "unisex")))
    words = {None: "", "men": "for Men", "women": "for Women", "unisex": "Unisex"}
    title = {k: "Ember Nine %s %s 100ml" % (words[k[1]], k[0] or "") for k in kinds}
    answered = 0
    for one in kinds:
        for size in range(3):
            for others in itertools.combinations(kinds, size):
                stated = [one, *others]
                rows = _store(title[one], [title[other] for other in others])
                for gender, name in ((None, ASK), ("men", FOR_MEN)):
                    strengths = {kind[0] for kind in stated} - {None}
                    genders = {kind[1] for kind in stated} - {None}
                    here = {kind[1] for kind in stated if kind[0] != "EDT"}
                    # "unisex" is as good as no word where no other gender stands here
                    moot = gender is None and here <= {None, "unisex"}
                    silent = {None, "unisex"} if moot else {None}
                    may = one[0] in (None, "EDP") and one[1] in {gender, *silent}
                    if one[0] is None:
                        may = may and strengths <= {"EDP"}
                    if one[1] is None and not (moot and "unisex" in here):
                        may = may and len(genders | ({gender} - {None})) < 2
                    if one[0] is None or (gender and one[1] is None):
                        twins = {("EDP", word) for word in ({gender}, silent)[moot]}
                        if one[1] and genders == {gender}:
                            twins.add(("EDP", None))
                        may = may and bool(twins & set(others))
                    reading = _reading(rows, name, gender=gender)
                    said = [reading.product("p%d" % n) for n in range(len(stated))]
                    assert (said[0] is None) == may, (stated, gender, said)
                    answered += may
                    # what is open between men and women is open for "unisex" too
                    if gender is None and "audience_doubt" in said:
                        assert None not in said, (stated, said)
    assert answered > 200


def test_ck2b_p2_6_19_the_order_of_the_rows_is_nothing():
    titles = ("Ember Nine 100ml", "Ember Nine EDP", "Ember Nine for Men EDP")
    titles += ("Ember Nine for Women EDT", "Ember Nine EDP Tester")
    rows = [_row(title, n) for n, title in enumerate(titles)]
    seen = set()
    for order in itertools.permutations(rows):
        reading = _reading(order, FOR_MEN, gender="men")
        seen.add(tuple(reading.product("p%d" % n) for n in range(len(titles))))
    assert seen == {
        ("conc_mismatch", "audience_doubt", None, "conc_mismatch", "pack_word")
    }


def test_ck2b_p2_6_20_any_text_is_read():
    """No text raises, and every answer is a known word."""
    rng = random.Random(26)
    pieces = (
        "Ember", "nine", "EDP", "edt", "eau de parfum", "ml", "100", "7,5", "set", "for men",
        "(W)", "m", "x", "tester", "+", "|", "-", "~", ".", "'", "&amp;", "oil", "\u00e9",
        "\u0660", "\x00", "\ud800", "\U0001f339", TH, " ", "/", "?", "(", ")", "refillable",
    )  # fmt: skip

    def text():
        return rng.choice(("", " ")).join(rng.choices(pieces, k=rng.randint(1, 9)))

    words = {None, "", *_mod().REASONS}
    for _ in range(700):
        rows = [_row(text(), n, rng.choice((TH, text() or TH))) for n in range(3)]
        gender = rng.choice((None, "men", "women", "unisex"))
        reading = _reading(rows, text(), gender=gender, typed=text())
        for n in range(3):
            pages = [text(), None]
            assert reading.product("p%d" % n) in words
            assert {reading.address("p%d" % n, page) for page in pages} <= words
            assert reading.twins("p%d" % n) <= {"p0", "p1", "p2"} - {"p%d" % n}
        offers = {n: ("p%d" % (n % 3), rng.choice("ab"), text()) for n in range(5)}
        ranks = reading.rank(offers, {"p0", "p1"}, [("p2", text())])
        assert set(ranks) <= set(offers) and set(ranks.values()) <= {0, 1, 2, 3}


def test_ck2b_p2_6_21_one_form_of_the_bare_letter():
    """The filing rule reads the same letters, where it is built."""
    pattern = _mod()._BARE_LETTER.pattern
    if importlib.util.find_spec("app.services.kb_key_join") is not None:
        other = importlib.import_module("app.services.kb_key_join")
        assert other._BARE_LETTER.pattern == pattern


def test_ck2b_p2_6_22_pure_module():
    """No switch, file or clock; the key and nothing else of the app."""
    _mod()
    data = (ROOT / MODULE_REL).read_bytes().replace(b"\r\n", b"\n")
    assert b"\r" not in data and all(byte < 128 for byte in data)
    tree = ast.parse(data)
    imports = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            imports |= {"%s.%s" % (node.module, alias.name) for alias in node.names}
    used = {name for name in imports if not name.startswith(("typing.", "__future__."))}
    assert used == {
        "re",
        "dataclasses.dataclass",
        "app.services.kb_parse",
        "app.services.kb_store_key",
    }
    called = {
        node.func.id
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    assert not called & {"open", "print", "input", "eval", "exec", "__import__"}


# ---------------------------------------------------------------------------
# the mark for a pack that does not say so
# ---------------------------------------------------------------------------

PRICE, UNREAD = "pack_price", "pack_unread"
EMBER = "fragrances|testhouse|ember|-|-|bottle"
#: what an offer has that names only its size and its price
USUAL = {"key": EMBER, "shop": "shop-a.example", "currency": "BHD", "kind": "unknown"}
LIST, SALE = {"kind": "list"}, {"kind": "sale"}
ELSEWHERE = {"shop": "shop-b.example"}
EDP = {"key": "fragrances|testhouse|ember|EDP|-|bottle"}
#: the single bottle, and two of them
ONE, TWO = (12, 7.25), (24, 14.5)

#: the offer that would be shown, the other stored offers, the reason (None: show it)
RULE = (
    ("twice", TWO, [ONE], PRICE),
    ("three times", (36, 21.75), [ONE], PRICE),
    ("ten times", (120, 72.5), [ONE], PRICE),
    # as binary numbers 3 * 1.1 is 3.3000000000000003
    ("tenths", (36, 3.3), [(12, 1.1)], PRICE),
    ("thousandths", (36, 3.375), [(12, 1.125)], PRICE),
    ("almost twice, less", (24, 14.499), [ONE], None),
    ("almost twice, more", (24, 14.501), [ONE], None),
    ("twice the size, three times the price", (24, 21.75), [ONE], None),
    ("two and a half times", (30, 18.125), [ONE], None),
    ("two and a half times the size, twice the price", (30, 14.5), [ONE], None),
    ("another shop", TWO, [(12, 7.25, ELSEWHERE)], None),
    ("another currency", TWO, [(12, 7.25, {"currency": "AED"})], None),
    # the bottle under another key may answer the question too, so it may be this one
    ("another key", TWO, [(12, 7.25, EDP)], PRICE),
    ("another key, not twice", TWO, [(12, 7.5, EDP)], None),
    ("another key at the shown size", (24, 15.0), [(24, 14.5, EDP), ONE], None),
    ("list beside sale", (24, 14.5, LIST), [(12, 7.25, SALE)], None),
    ("sale beside list", (24, 14.5, SALE), [(12, 7.25, LIST)], None),
    ("two list prices", (24, 14.5, LIST), [(12, 7.25, LIST)], PRICE),
    ("two sale prices", (24, 14.5, SALE), [(12, 7.25, SALE)], PRICE),
    ("a sale price beside one without a word", (24, 14.5, SALE), [ONE], PRICE),
    # a pack that is reduced today still has its list price
    ("reduced", (24, 12.0, SALE), [(24, 14.5, LIST), ONE], PRICE),
    ("two prices of the single bottle", TWO, [(12, 8.0), ONE], PRICE),
    ("three sizes", (48, 29.0), [(24, 13.0), ONE], PRICE),
    ("no other offer", TWO, [], None),
    ("no smaller size", TWO, [(48, 29.0), (24, 15.0)], None),
    ("the single bottle itself", ONE, [TWO], None),
    ("nobody knows the smaller size", TWO, [(None, 7.25)], None),
    ("nobody knows the larger size", (None, 14.5), [ONE], None),
    ("an unread price", TWO, [(12, None)], UNREAD),
    ("an unread price beside a read one", TWO, [(12, None), ONE], PRICE),
    ("an unread price of another shop", TWO, [(12, None, ELSEWHERE)], None),
    ("an unread price of a size that does not fit", TWO, [(15, None)], None),
    ("an unread price of the shown size", TWO, [(24, None)], None),
)
#: what the step passes over; the backfill's table holds no unread price, and it compares the
#: bottles of one key
PACKS = [
    row
    for row in RULE
    if row[3] == PRICE
    and row[0] != "another key"
    and None not in [o[1] for o in row[2]]
]


def _stored(shown, others):
    """The offers as the rule reads them, the shown one first."""
    stored = _mod().Stored
    return [
        stored(size=size, amount=amount, **{**USUAL, **dict(*other)})
        for size, amount, *other in (shown, *others)
    ]


@pytest.mark.parametrize("case, shown, others, reason", RULE)
def test_ck2b_p2_6_23_the_mark_for_a_pack(case, shown, others, reason):
    """The step hands in all that it read, the shown offer among them, in any order."""
    offers = _stored(shown, others)
    for read in (offers, offers[::-1]):
        assert _mod().unsaid_pack(offers[0], read) == reason, case


@pytest.mark.parametrize("case, shown, others, reason", PACKS)
def test_ck2b_p2_6_24_the_backfill_holds_it_back_too(case, shown, others, reason):
    """scripts/kb_key_backfill.py writes no key for a pack that the step passes over."""
    script = importlib.import_module("scripts.kb_key_backfill")
    offers = _stored(shown, others)
    rows = [
        {
            "variant_id": "%s|%s" % (offer.key, offer.size or "-"),
            "merchant_id": offer.shop,
            "observed_currency": offer.currency,
            "amount": offer.amount,
            "list_vs_sale": offer.kind,
            "last_seen": "",
            "canonical_url": "",
        }
        for offer in offers
    ]
    pairs = script.unsaid_packs(rows, {offer.key: offer.key for offer in offers})
    packs = {(p["product_id"], p["size_ml"], p["shop"], p["currency"]) for p in pairs}
    assert offers[0][:4] in packs, case


def test_ck2b_p2_6_25_what_is_compared():
    """The key holds no size. A product without a key has its own id for one."""
    names = (
        "Ember 24 ML",
        "Testhouse Ember 12ml",
        "Ember EDP 24 ML",
        "Ember 24 ML Pack",
    )
    rows = [_row(name, n) for n, name in enumerate((*names, "\u0639\u0637\u0631"))]
    keys = [_reading(rows).key(row["id"]) for row in rows]
    assert keys[:3] == [EMBER, EMBER, EDP["key"]] and keys[4] == "p4"
    assert keys[3] not in (EMBER, "p3")
