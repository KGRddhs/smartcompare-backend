"""RDR-NEG rows: the nightly reader's perfume test: words that deny a scent do not pass (off by default).

The rules in short: the eight families of phrases, the tight join, the strong, set and mixed holds, the switch and
the one line neg_total. The run of a BOUNDED form turns only when the title also holds a word of the skincare
group of the category lexicon's non_fragrance section (read through category_gate.scan over the whole title, as
the perfume test reads it); otherwise it is held and counted as followed_size when size tokens follow the run, as
at_end when the run ends the title.
RED rows (test_rdr_neg_rNN_*) fail at base on an AssertionError inside their body; CONTROL rows
(test_rdr_neg_cNN_*) pass at base and after the build. Every title, brand and product word here is invented
(brand "Solen", name word "Quillmere"; hosts under the reserved name example.test); the D09 rig answers every
request and records every client call, so no request leaves the test. Every switch is set inside the row that needs
it. Failure messages name fields and counts only. Arabic text is written with escapes (the file stays ASCII).
"""
import app.main  # noqa: F401  (FIRST, as D09's autouse _env: the dotenv-override hazard)

import ast
import dataclasses
import hashlib
import importlib
import json
import logging
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PREFIX = "[FEED_WALKER]"
UNIT = PREFIX + " neg"
WALKER_LOGGER = "cron_feed_walker"
COMMON_LOGGER = "kb_seed_common"
INFO = logging.INFO
WARNING = logging.WARNING

NEG_FLAG = "ENABLE_FEED_WALKER_SCENT_DENIAL"
PERF_FLAG = "ENABLE_FEED_WALKER_PERFUME_TEST"
CAT_FLAG = "ENABLE_FEED_WALKER_CATEGORY_COUNT"
DRY = "true"
APPLY = "apply"
OFF_VALUES = ("", "false", "0", "no", "off", "dry", "garbage", " OFF ")
MODE_TABLE = ((None, "off"), ("", "off"), ("false", "off"), ("0", "off"), ("no", "off"), ("off", "off"),
              ("dry", "off"), ("garbage", "off"), (" OFF ", "off"), ("true", "dry"), ("1", "dry"), ("yes", "dry"),
              ("on", "dry"), (" TRUE ", "dry"), ("apply", "apply"), (" Apply ", "apply"))

#: the eight families of version 1, in count order; each form with its BOUNDED mark
FAMILIES = (
    ("fragrance_free", (("fragrance free", True), ("free of fragrance", False), ("free from fragrance", False))),
    ("no_fragrance", (("no fragrance", False), ("no added fragrance", False), ("without fragrance", False))),
    ("unscented", (("unscented", False), ("non scented", False), ("scent free", True))),
    ("perfume_free", (("perfume free", True), ("parfum free", True), ("without perfume", False))),
    ("sans_parfum", (("sans parfum", False), ("sans parfums", False))),
    ("ar_without", (("\u0628\u062f\u0648\u0646 \u0639\u0637\u0631", True),
                    ("\u0628\u062f\u0648\u0646 \u0639\u0637\u0648\u0631", True),
                    ("\u0628\u062f\u0648\u0646 \u0631\u0627\u0626\u062d\u0629", True))),
    ("ar_free_of", (("\u062e\u0627\u0644\u064a \u0645\u0646 \u0627\u0644\u0639\u0637\u0631", True),
                    ("\u062e\u0627\u0644\u064a \u0645\u0646 \u0627\u0644\u0639\u0637\u0648\u0631", True),
                    ("\u062e\u0627\u0644 \u0645\u0646 \u0627\u0644\u0639\u0637\u0631", True),
                    ("\u062e\u0627\u0644 \u0645\u0646 \u0627\u0644\u0639\u0637\u0648\u0631", True),
                    ("\u062e\u0627\u0644\u064a\u0629 \u0645\u0646 \u0627\u0644\u0639\u0637\u0631", True),
                    ("\u062e\u0627\u0644\u064a\u0629 \u0645\u0646 \u0627\u0644\u0639\u0637\u0648\u0631", True))),
    ("ar_unscented", (("\u063a\u064a\u0631 \u0645\u0639\u0637\u0631", True),
                      ("\u063a\u064a\u0631 \u0645\u0639\u0637\u0631\u0629", True))),
)
FAMILY_NAMES = tuple(name for name, _forms in FAMILIES)
HELD = ("followed", "followed_size", "at_end", "strong", "set", "mixed", "tag_only")
LOG_KEYS = FAMILY_NAMES + HELD + ("error",)
UNIT_TOKENS = {"ml", "g", "gm", "gr", "oz", "\u0645\u0644", "\u062c\u0645", "\u063a", "\u063a\u0631\u0627\u0645"}
SET_WORDS = {"set", "sets", "kit", "coffret", "bundle", "duo", "trio", "gift", "box", "pack", "hamper", "collection",
             "\u0637\u0642\u0645", "\u0645\u062c\u0645\u0648\u0639\u0647", "\u0647\u062f\u064a\u0647",
             "\u0628\u0643\u062c", "\u0628\u0627\u0642\u0647", "\u0639\u0644\u0628\u0647"}
STRONG = ("Extrait", "Parfum Intense", "EDP", "EDT", "EDC", "Eau Fraiche")
STRONG_TOKENS = {"elixir", "\u0628\u0627\u0631\u0641\u0627\u0646", "\u062a\u0648\u0627\u0644\u064a\u062a"}
TIGHT_NOUNS = ("fragrance", "scent", "perfume", "parfum")
#: the sha256 of the normalised family table with its bounded marks (_table_digest), version 1
TABLE_SHA256 = "b2d519c65077e812ab299adbb43039b36a9fe13744fbff1bfb384c154db2b947"

#: the four formats of the unit (byte for byte) and their markers, methods
TOTAL_FMT = ("%s neg_total mode=%s version=%d perf=%s hosts=%d turned=%d fragrance_free=%d no_fragrance=%d "
             "unscented=%d perfume_free=%d sans_parfum=%d ar_without=%d ar_free_of=%d ar_unscented=%d followed=%d "
             "followed_size=%d at_end=%d strong=%d set=%d mixed=%d tag_only=%d error=%d")
RULES_SKIPPED_FMT = "%s neg_rules_skipped (%s)"
SKIPPED_FMT = "%s neg_skipped (%s)"
LINES_SKIPPED_FMT = "%s neg_lines_skipped (%s)"
UNIT_CALLS = ((" neg_total ", "info", TOTAL_FMT), (" neg_rules_skipped ", "warning", RULES_SKIPPED_FMT),
              (" neg_skipped ", "warning", SKIPPED_FMT), (" neg_lines_skipped ", "warning", LINES_SKIPPED_FMT))
#: the words a record of the unit may hold (the formats' own words and the mode words); every other word of three
#: or more letters would be page text
FORMAT_WORDS = frozenset(re.findall(r"[^\W\d_]{3,}", (TOTAL_FMT + " " + PREFIX).casefold())) | {"off", "dry",
                                                                                                 "apply"}

PRE_HOST = "neg-pre.example.test"
F = "Fragrance"  # the shop's own product type, for a title that needs it to pass the keep test

# ------------------------------------------------------------------------------------------------------------------
# the titles (all invented). Rows of tables: (title, product type, tags text, the verdict word or None)
# ------------------------------------------------------------------------------------------------------------------

#: one entry per FORM: (turned title, its type, kept title, its type). Every bounded form's turned title holds a
#: word of the skincare group
PAIRS = {
    "fragrance free": ("Solen Calm Cream Fragrance Free 50ml", "", "Solen Free Spirit Fragrance 100ml", ""),
    "free of fragrance": ("Solen Baby Wash Free of Fragrance 200ml", "",
                          "Solen Free Of Doubt Fragrance Mist 100ml", ""),
    "free from fragrance": ("Solen Hand Balm Free From Fragrance 75ml", "", "Solen Free From Fear Perfume 50ml", ""),
    "no fragrance": ("Solen Gentle Soap No Fragrance 100g", "", "Solen No. 7 Fragrance Oil 12ml", ""),
    "no added fragrance": ("Solen Face Wash No Added Fragrance 150ml", "", "Solen No Added Rules Perfume 50ml", ""),
    "without fragrance": ("Solen Lip Balm Without Fragrance", "", "Solen Without Limits Fragrance Mist 100ml", ""),
    "unscented": ("Solen Unscented Hand Lotion 200ml", "Fragrance", "Solen Scented Body Mist 250ml", ""),
    "non scented": ("Solen Non-Scented Hand Wash 250ml", "Fragrance", "Solen Non Stop Scented Body Spray 150ml", ""),
    "scent free": ("Solen Calm Face Cream Scent-Free 50ml", "Fragrance", "Solen Free Scent Body Mist 200ml", ""),
    "perfume free": ("Solen Night Cream Perfume-Free 50ml", "", "Solen Born Free Perfume 100ml", ""),
    "parfum free": ("Solen Sun Lotion Parfum Free 200ml", "", "Solen Parfum Freesia 50ml", ""),
    "without perfume": ("Solen Body Butter Without Perfume 200g", "", "Solen Without Words Perfume 50ml", ""),
    "sans parfum": ("Solen Creme Hydratante Sans Parfum 50ml", "", "Solen Sans Souci Eau de Parfum 100ml", ""),
    "sans parfums": ("Solen Lait Corps Sans Parfums 200ml", "Fragrance", "Solen Parfums Sans Frontieres 100ml",
                     "Fragrance"),
    "\u0628\u062f\u0648\u0646 \u0639\u0637\u0631": (
        "\u0644\u0648\u0634\u0646 \u0633\u0648\u0644\u064a\u0646 \u0628\u062f\u0648\u0646 \u0639\u0637\u0631 200 "
        "\u0645\u0644", "Fragrance",
        "\u0639\u0637\u0631 \u0633\u0648\u0644\u064a\u0646 \u0628\u062f\u0648\u0646 \u0643\u062d\u0648\u0644 100 "
        "\u0645\u0644", "Fragrance"),
    "\u0628\u062f\u0648\u0646 \u0639\u0637\u0648\u0631": (
        "\u0644\u0648\u0634\u0646 \u0633\u0648\u0644\u064a\u0646 \u0628\u062f\u0648\u0646 "
        "\u0639\u0637\u0648\u0631", "Fragrance",
        "\u0639\u0637\u0648\u0631 \u0633\u0648\u0644\u064a\u0646 \u0628\u062f\u0648\u0646 \u0643\u062d\u0648\u0644 50 "
        "\u0645\u0644", "Fragrance"),
    "\u0628\u062f\u0648\u0646 \u0631\u0627\u0626\u062d\u0629": (
        "\u0644\u0648\u0634\u0646 \u0633\u0648\u0644\u064a\u0646 \u0628\u062f\u0648\u0646 "
        "\u0631\u0627\u0626\u062d\u0629", "Fragrance",
        "\u0645\u0639\u0637\u0631 \u0634\u0639\u0631 \u0633\u0648\u0644\u064a\u0646 "
        "\u0628\u0631\u0627\u0626\u062d\u0629 \u0627\u0644\u0648\u0631\u062f", "Fragrance"),
    "\u062e\u0627\u0644\u064a \u0645\u0646 \u0627\u0644\u0639\u0637\u0631": (
        "\u0643\u0631\u064a\u0645 \u0633\u0648\u0644\u064a\u0646 \u062e\u0627\u0644\u064a \u0645\u0646 "
        "\u0627\u0644\u0639\u0637\u0631", "Fragrance",
        "\u0639\u0637\u0631 \u0633\u0648\u0644\u064a\u0646 \u062e\u0627\u0644\u064a \u0645\u0646 "
        "\u0627\u0644\u0643\u062d\u0648\u0644 50 \u0645\u0644", "Fragrance"),
    "\u062e\u0627\u0644\u064a \u0645\u0646 \u0627\u0644\u0639\u0637\u0648\u0631": (
        "\u0643\u0631\u064a\u0645 \u0633\u0648\u0644\u064a\u0646 \u062e\u0627\u0644\u064a \u0645\u0646 "
        "\u0627\u0644\u0639\u0637\u0648\u0631 50 \u0645\u0644", "Fragrance",
        "\u0639\u0637\u0648\u0631 \u0633\u0648\u0644\u064a\u0646 \u062e\u0627\u0644\u064a \u0645\u0646 "
        "\u0627\u0644\u0643\u062d\u0648\u0644", "Fragrance"),
    "\u062e\u0627\u0644 \u0645\u0646 \u0627\u0644\u0639\u0637\u0631": (
        "\u0643\u0631\u064a\u0645 \u0633\u0648\u0644\u064a\u0646 \u062e\u0627\u0644 \u0645\u0646 "
        "\u0627\u0644\u0639\u0637\u0631", "Fragrance",
        "\u0639\u0637\u0631 \u0633\u0648\u0644\u064a\u0646 \u062e\u0627\u0644 \u0645\u0646 "
        "\u0627\u0644\u0643\u062d\u0648\u0644", "Fragrance"),
    "\u062e\u0627\u0644 \u0645\u0646 \u0627\u0644\u0639\u0637\u0648\u0631": (
        "\u0644\u0648\u0634\u0646 \u0633\u0648\u0644\u064a\u0646 \u062e\u0627\u0644 \u0645\u0646 "
        "\u0627\u0644\u0639\u0637\u0648\u0631 400 \u0645\u0644", "Fragrance",
        "\u0639\u0637\u0648\u0631 \u0633\u0648\u0644\u064a\u0646 \u062e\u0627\u0644 \u0645\u0646 "
        "\u0627\u0644\u0643\u062d\u0648\u0644 100 \u0645\u0644", "Fragrance"),
    "\u062e\u0627\u0644\u064a\u0629 \u0645\u0646 \u0627\u0644\u0639\u0637\u0631": (
        "\u0643\u0631\u064a\u0645 \u0633\u0648\u0644\u064a\u0646 \u062e\u0627\u0644\u064a\u0629 \u0645\u0646 "
        "\u0627\u0644\u0639\u0637\u0631", "Fragrance",
        "\u0632\u064a\u062a \u0639\u0637\u0631 \u0633\u0648\u0644\u064a\u0646 \u062e\u0627\u0644\u064a\u0629 "
        "\u0645\u0646 \u0627\u0644\u0643\u062d\u0648\u0644", "Fragrance"),
    "\u062e\u0627\u0644\u064a\u0629 \u0645\u0646 \u0627\u0644\u0639\u0637\u0648\u0631": (
        "\u0643\u0631\u064a\u0645 \u0633\u0648\u0644\u064a\u0646 \u062e\u0627\u0644\u064a\u0629 \u0645\u0646 "
        "\u0627\u0644\u0639\u0637\u0648\u0631 250 \u0645\u0644", "Fragrance",
        "\u0639\u0637\u0648\u0631 \u0633\u0648\u0644\u064a\u0646 \u062e\u0627\u0644\u064a\u0629 \u0645\u0646 "
        "\u0627\u0644\u0643\u062d\u0648\u0644 30 \u0645\u0644", "Fragrance"),
    "\u063a\u064a\u0631 \u0645\u0639\u0637\u0631": (
        "\u0644\u0648\u0634\u0646 \u0633\u0648\u0644\u064a\u0646 \u063a\u064a\u0631 \u0645\u0639\u0637\u0631 250 "
        "\u0645\u0644", "Fragrance",
        "\u0633\u0648\u0644\u064a\u0646 \u0645\u0639\u0637\u0631 \u0627\u0644\u062c\u0633\u0645 200 \u0645\u0644",
        "Fragrance"),
    "\u063a\u064a\u0631 \u0645\u0639\u0637\u0631\u0629": (
        "\u0643\u0631\u064a\u0645 \u0633\u0648\u0644\u064a\u0646 \u063a\u064a\u0631 \u0645\u0639\u0637\u0631\u0629 "
        "100 \u0645\u0644", "Fragrance",
        "\u0633\u0648\u0644\u064a\u0646 \u0645\u0639\u0637\u0631\u0629 \u0627\u0644\u0634\u0639\u0631 50 "
        "\u0645\u0644", "Fragrance"),
}

#: the dangers (each a row of r07): titles that are held or left alone, among them the no-sign free size, the
#: title-end run, a group that does not count, a fragrance form kept whole, a perfume word right beside the run
#: and a concentration other than eau de parfum
DANGERS = (
    ("Solen Not A Perfume Eau de Parfum 100ml", "", "", None),
    ("Solen Unscented Eau de Parfum 100ml", "", "", "strong"),
    ("Solen Unscented Eau-de-Parfum 100ml", "", "", "strong"),
    ("Solen Unscented Elixir 60ml", "Fragrance", "", "strong"),
    ("Solen Fragrance Free Eau de Parfum 50ml", "", "", "followed"),
    ("Unscented Club Oud Perfume Oil 12ml", "", "", "mixed"),
    ("Solen Oud Alcohol Free Perfume Oil 12ml", "", "", None),
    ("Solen Oil Free Body Mist 100ml", "", "", None),
    ("Solen Noir Perfume + Free Hand Cream", "", "", "followed"),
    ("Solen Musk Perfume Free 10ml Travel Spray", "", "", "followed"),
    ("Solen Oud Fragrance - Free Engraving", "", "", "followed"),
    ("Solen Amber Parfum, Free With Any Order", "", "", "followed"),
    ("Solen Hair Mist Scent Free Of Alcohol", "Fragrance", "", "followed"),
    ("Solen Oud Fragrance Free Gift Inside 100ml", "", "", "followed"),
    ("Solen Noir Fragrance + Free 10ml", "", "", "followed"),
    ("Solen Noir Perfume, Free 5ml", "", "", "followed"),
    ("Solen Oud Fragrance - Free 10ml", "", "", "followed"),
    ("Solen Oud Parfum \u2013 Free 2ml", "", "", "followed"),
    ("Solen Hair Mist Scent / Free 5ml", "Fragrance", "", "followed"),
    ("Solen Fragrance-Free Cream Fragrance + Free 10ml", "", "", "followed"),
    ("Free Fragrance Sample With Any Order", "", "", None),
    ("Solen Free Gift With Any Fragrance", "", "", None),
    ("\u0639\u0637\u0631 \u0633\u0648\u0644\u064a\u0646 \u0628\u062f\u0648\u0646 \u0631\u0627\u0626\u062d\u0629 "
     "\u0627\u0644\u0643\u062d\u0648\u0644 50 \u0645\u0644", "Fragrance", "", "followed"),
    ("\u0639\u0637\u0631 \u0633\u0648\u0644\u064a\u0646 \u0637\u0628\u064a\u0639\u064a \u062e\u0627\u0644\u064a "
     "\u0645\u0646 \u0627\u0644\u0639\u0637\u0648\u0631 "
     "\u0627\u0644\u0635\u0646\u0627\u0639\u064a\u0629", "Fragrance", "", "followed"),
    ("\u062f\u0647\u0646 \u0639\u0648\u062f \u0633\u0648\u0644\u064a\u0646 \u0628\u062f\u0648\u0646 "
     "\u0639\u0637\u0648\u0631 \u0635\u0646\u0627\u0639\u064a\u0629 12 \u0645\u0644", "Fragrance", "", "followed"),
    ("Solen Noir Perfume Gift Set With Unscented Hand Cream", "", "", "set"),
    ("Solen Noir Perfume Gift Box With Unscented Hand Cream", "", "", "set"),
    ("Solen Oud Perfume + Unscented Lotion Pack", "", "", "set"),
    ("\u0628\u0643\u062c \u0639\u0637\u0631 \u0633\u0648\u0644\u064a\u0646 \u0645\u0639 \u0644\u0648\u0634\u0646 "
     "\u0628\u062f\u0648\u0646 \u0639\u0637\u0631", "Fragrance", "", "set"),
    ("Solen Noir Perfume With Unscented Hand Cream", "", "", "mixed"),
    ("Solen Calm Body Mist 50ml", "", "", None),
    ("Solen Noir Perfume 50ml", "", "Fragrance-Free Collection", "tag_only"),
    ("Solen Calm Cream Fragrance", "", "", None),
    ("Solen Fragrance Free Moisturising Lotion 200ml", "", "", "followed"),
    ("Solen Calm Cream Fragrance Free Mini 15ml", "", "", "followed"),
    ("Solen Mellow Cream Fragrance - Free 50ml", "", "", "followed"),
    ("Solen Noir Perfume Free 10ml", "", "", "followed_size"),
    ("Solen Dusk Perfume Free", "", "", "at_end"),
    ("Solen Black Dress Perfume Free 10ml", "", "", "followed_size"),
    ("Solen Velvet Blush Perfume Free 10ml", "", "", "followed_size"),
    ("Solen Noir Hair Perfume Free 10ml", "", "", "followed_size"),
    ("Solen Tarn Hair Fragrance Free 30ml", "", "", "followed_size"),
    ("Solen Brisk Shampoo Fragrance Free 400ml", "", "", "followed_size"),
    ("Solen Unscented Perfume Oil 12ml", "", "", "mixed"),
    ("Solen Oud Unscented Body Wash 200ml", "", "", "mixed"),
    ("Solen Unscented Eau de Toilette 100ml", "", "", "strong"),
    ("\u0643\u0631\u064a\u0645 \u0633\u0648\u0644\u064a\u0646 \u062a\u0648\u0627\u0644\u064a\u062a "
     "\u063a\u064a\u0631 \u0645\u0639\u0637\u0631 50 \u0645\u0644", "Fragrance", "", "strong"),
)
#: the vendor-only danger: the vendor text holds the denial, the title none (the vendor is never read)
VENDOR_ONLY = ("Solen Calm Body Mist 50ml", "Solen Fragrance Free")

#: the edges of r08: (title, type, verdict)
EDGES = (
    ("Solen Calm Cream Fragrance-Free", "", "fragrance_free"),
    ("Solen Calm Cream Fragrance\u00a0Free", "", "fragrance_free"),
    ("Solen Calm Cream Fragrance\u200bFree", "", "fragrance_free"),
    ("Solen Calm Cream FRAGRANCE FREE", "", "fragrance_free"),
    ("Solen Calm Cream Fragrance\u2010Free", "", "fragrance_free"),
    ("Solen Calm Cream Fragrance\u2011Free", "", "fragrance_free"),
    ("Solen Calm Cream Fragrance  Free", "", "followed"),
    ("Solen Calm Cream Fragrance\u2013Free", "", "followed"),
    ("Solen Calm Cream FragranceFree", "Fragrance", None),
    ("Solen Calm Cream #fragrancefree", "Fragrance", None),
    ("\u0643\u0631\u064a\u0645 \u0633\u0648\u0644\u064a\u0646 \u063a\u064a\u0631 "
     "\u0645\u064f\u0639\u064e\u0637\u0651\u064e\u0631", "Fragrance", "ar_unscented"),
    ("\u0643\u0631\u064a\u0645 \u0633\u0648\u0644\u064a\u0646 \u062e\u0627\u0644\u064a \u0645\u0646 "
     "\u0627\u0644\u0639\u0640\u0640\u0637\u0631", "Fragrance", "ar_free_of"),
    ("\u0644\u0648\u0634\u0646 \u0633\u0648\u0644\u064a\u0646 \u063a\u064a\u0631 \u0645\u0639\u0637\u0631\u0629",
     "Fragrance", "ar_unscented"),
    ("\u0643\u0631\u064a\u0645 \u0633\u0648\u0644\u064a\u0646 \u0628\u062f\u0648\u0646 \u0627\u0644\u0639\u0637\u0631",
     "Fragrance", "ar_without"),
    ("\u0643\u0631\u064a\u0645 \u0633\u0648\u0644\u064a\u0646 \u062e\u0627\u0644\u0649 \u0645\u0646 "
     "\u0627\u0644\u0639\u0637\u0631", "Fragrance", "ar_free_of"),
    ("Solen Calm Cream Fragrance", "", None),
    ("Solen Noir EDP Perfume Free 10ml", "", "followed_size"),
    ("\u0643\u0631\u064a\u0645 \u0633\u0648\u0644\u064a\u0646 "
     "\u0628\u062f\u0648\u0646 \u0631\u0627\u0626\u062d\u0629 \u0642\u0648\u064a\u0629 "
     "\u062e\u0627\u0644\u064a \u0645\u0646 \u0627\u0644\u0639\u0637\u0631", "Fragrance", "ar_free_of"),
)

#: the parts of the five titles each bounded form gets in r17
BOUND_EN = ("Solen Calm Cream ", "Solen Calm Quillmere ", " 50ml")
BOUND_AR = ("\u0643\u0631\u064a\u0645 \u0633\u0648\u0644\u064a\u0646 ",
          "\u0643\u0648\u064a\u0644\u0645\u064a\u0631 \u0633\u0648\u0644\u064a\u0646 ", " 50 \u0645\u0644")
BOUND_AR_OTHER = "\u0643\u0631\u064a\u0645"

#: the other three readers of the world (each title with its verdict)
WOO_TITLES = (("Solen Gentle Soap No Fragrance 250g", "no_fragrance"), ("Solen Velvet Perfume 100ml", None),
              ("Solen Calm Lotion Perfume Free 30ml", "perfume_free"))
SALLA_TITLES = (("Solen Lip Balm Without Perfume", "perfume_free"), ("Solen Rose Perfume 50ml", None),
                ("Solen Noir Parfum Free 10ml", "followed_size"))
ZID_TITLES = (("Solen Night Cream Fragrance Free", "fragrance_free"), ("Solen Oud Fragrance 100ml", None),
              ("Solen Oud Perfume Free 20ml Gift", "followed"))

#: the dry night's counts of the world (r04), in NEG_LOG_KEYS order after hosts and turned
DRY_COUNTS = {"hosts": 5, "turned": 29, "fragrance_free": 4, "no_fragrance": 4, "unscented": 3, "perfume_free": 5,
              "sans_parfum": 2, "ar_without": 3, "ar_free_of": 6, "ar_unscented": 2, "followed": 20,
              "followed_size": 7, "at_end": 1, "strong": 5, "set": 4, "mixed": 4, "tag_only": 1, "error": 0}
#: the dry line of the world, written out (r04)
DRY_LINE = ("[FEED_WALKER] neg_total mode=dry version=1 perf=off hosts=5 turned=29 fragrance_free=4 "
            "no_fragrance=4 unscented=3 perfume_free=5 sans_parfum=2 ar_without=3 ar_free_of=6 ar_unscented=2 "
            "followed=20 followed_size=7 at_end=1 strong=5 set=4 mixed=4 tag_only=1 error=0")


# ------------------------------------------------------------------------------------------------------------------
# the precedent modules, the names
# ------------------------------------------------------------------------------------------------------------------

def _d09():
    return importlib.import_module("tests.test_s81_d09_feed_walker")


def _rp():
    """RDR-PERF's rows: its belt, world builders, full-run helper and off literals."""
    return importlib.import_module("tests.test_rdr_perf_perfume_test")


def _cg():
    return importlib.import_module("app.services.category_gate")


def _mods():
    return _d09()._mods()


def _need(mod, name):
    """A new name of the walker; an AssertionError (never an AttributeError) when it is missing."""
    assert hasattr(mod, name), "the walker has no %s" % name
    return getattr(mod, name)


NEW_NAMES = ("SCENT_DENIAL_FLAG", "NEG_RULES_VERSION", "NEG_FAMILIES", "NEG_UNIT_TOKENS", "NEG_SET_WORDS",
             "NEG_STRONG", "NEG_STRONG_TOKENS", "NEG_PERFUME_WORDS", "NEG_TIGHT_NOUNS", "NEG_HELD", "NEG_LOG_KEYS",
             "NegRules", "scent_denial_mode", "_neg_rules", "_neg_verdict", "_neg_note", "_log_neg")


def _unit_names(fw):
    for name in NEW_NAMES:
        _need(fw, name)


def _arabic(text):
    return any("\u0600" <= ch <= "\u06ff" for ch in text)


def _surface(title, ptype, tags):
    """The Shopify mapper's surface: title, product type and tags joined by spaces."""
    return " ".join((title, ptype, tags))


def _pre(fw, title, ptype="", tags=""):
    """The precondition of every title: with the switch off a fresh HostWalk's guards pass it (the keep test, no
    counterfeit, no accessory) and count nothing."""
    walk = fw.HostWalk({"host": PRE_HOST}, {})
    ok = fw._guards(walk, title, _surface(title, ptype, tags), kinds=[ptype])
    return ok is True and walk.counts == {}


def _verdict(fw, rules, title, ptype="", tags=""):
    return fw._neg_verdict(rules, title, _surface(title, ptype, tags), [ptype])


def _bound_rows():
    """r17's rows for every bounded form: (case, title, type, tags, verdict). (i) the run followed by a size with a
    word of the skincare group: turned; (ii) that word replaced by an invented name word: followed_size;
    (iii) the run at the title's end without such a word: at_end; (iv) as (ii) with the list word only in the type
    or the tags: followed_size (the title decides); (v) the run at the title's end with the list word: turned."""
    rows = []
    for family, forms in FAMILIES:
        for form, bounded in forms:
            if not bounded:
                continue
            if _arabic(form):
                head, name, size = BOUND_AR
                rows += [("i", head + form + size, F, "", family), ("ii", name + form + size, F, "", "followed_size"),
                         ("iii", name + form, F, "", "at_end"),
                         ("iv", name + form + size, F, BOUND_AR_OTHER, "followed_size"),
                         ("v", head + form, F, "", family)]
            else:
                head, name, size = BOUND_EN
                text = form.title()
                ptype = F if form.startswith("scent") else ""
                rest = (F, "Hand Cream") if ptype else ("Hand Cream", "Body Lotion")
                rows += [("i", head + text + size, ptype, "", family),
                         ("ii", name + text + size, ptype, "", "followed_size"),
                         ("iii", name + text, ptype, "", "at_end"),
                         ("iv", name + text + size, rest[0], rest[1], "followed_size"),
                         ("v", head + text, ptype, "", family)]
    return rows


# ------------------------------------------------------------------------------------------------------------------
# the invented world: one Shopify host of English titles, one Shopify host of Arabic titles (the Bahrain tier, by
# rank), one Woo host, then one Salla host and one Zid host (the Gulf tier). Every title passes today's guards.
# ------------------------------------------------------------------------------------------------------------------

def _en_items():
    items = []
    for form, (a, at, b, bt) in PAIRS.items():
        if not _arabic(form):
            items += [(a, at, "", _family_of(form)), (b, bt, "", None)]
    items += [d for d in DANGERS if not _arabic(d[0])]
    return items


def _ar_items():
    items = []
    for form, (a, at, b, bt) in PAIRS.items():
        if _arabic(form):
            items += [(a, at, "", _family_of(form)), (b, bt, "", None)]
    items += [d for d in DANGERS if _arabic(d[0])]
    return items


def _family_of(form):
    (name,) = [n for n, forms in FAMILIES if form in [f for f, _b in forms]]
    return name


def _shop_t(d09, i, title, ptype, tags, vendor=None):
    p = d09._shop_product(i, title=title, product_type=ptype, tags=[tags] if tags else [],
                          variants=[_rp()._variant(i)])
    if vendor is not None:
        p["vendor"] = vendor
    return p


def _world(d09):
    rp = _rp()
    en = [_shop_t(d09, i, t, pt, tg, VENDOR_ONLY[1] if t == VENDOR_ONLY[0] else None)
          for i, (t, pt, tg, _w) in enumerate(_en_items())]
    ar = [_shop_t(d09, 100 + i, t, pt, tg) for i, (t, pt, tg, _w) in enumerate(_ar_items())]
    woo = [rp._woo(d09, i, t) for i, (t, _w) in enumerate(WOO_TITLES)]
    return rp._join(rp._shop_host(d09, rp.SHOP_A, en, 1), rp._shop_host(d09, rp.SHOP_S, ar, 2),
                    rp._woo_host(d09, rp.WOO_A, woo, 3), rp._salla_host(d09, [t for t, _w in SALLA_TITLES], 4),
                    rp._zid_host(d09, [t for t, _w in ZID_TITLES], 5))


def _world_wants():
    """host -> the verdict word of each title of the world, in walk order."""
    rp = _rp()
    return {rp.SHOP_A: [w for *_x, w in _en_items()], rp.SHOP_S: [w for *_x, w in _ar_items()],
            rp.WOO_A: [w for _t, w in WOO_TITLES], rp.SALLA_A: [w for _t, w in SALLA_TITLES],
            rp.ZID_A: [w for _t, w in ZID_TITLES]}


def _turned_titles():
    out = {t for t, _pt, _tg, w in _en_items() + _ar_items() if w in FAMILY_NAMES}
    return out | {t for t, w in WOO_TITLES + SALLA_TITLES + ZID_TITLES if w in FAMILY_NAMES}


def _walk(monkeypatch, tmp_path, caplog, world, neg=None, main=APPLY, name="neg.json", perf=None, shops=None,
          extra=(), reads=None):
    """RDR-PERF's full-run helper: the main switch at ``main``, both extra readers at apply, this unit's switch at
    ``neg`` (None: unset), RDR-PERF's at ``perf``, no page cap, no currency probe."""
    return _rp()._walk(monkeypatch, tmp_path, caplog, world, perf=perf, main=main, name=name, shops=shops,
                       extra=((NEG_FLAG, neg),) + tuple(extra), reads=reads)


def _unit(run):
    return [(lv, msg) for _name, lv, msg in run.records if msg.startswith(UNIT)]


def _fields(msg):
    return dict(re.findall(r"(\w+)=(\S+)", msg))


def _host_lines(run):
    """host -> the int fields of its host line."""
    out = {}
    for _name, _lv, msg in run.records:
        if msg.startswith(PREFIX + " host=") and " reason=" in msg:
            f = _fields(msg)
            out[f["host"]] = {k: int(v) for k, v in f.items() if v.isdigit()}
    return out


def _line(mode, perf, counts):
    return TOTAL_FMT % ((PREFIX, mode, 1, perf, counts["hosts"], counts["turned"])
                        + tuple(counts[k] for k in LOG_KEYS))


def _rules(fw):
    return fw._neg_rules()


class _Bad:
    """Every read of it raises LookupError."""

    def __getattr__(self, name):
        raise LookupError("invented")

    def __iter__(self):
        raise LookupError("invented")

    def __len__(self):
        raise LookupError("invented")


def _table_digest(cg, families):
    payload = json.dumps([[name, [[cg.normalize(text), bounded] for text, bounded in forms]]
                          for name, forms in families], ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("ascii")).hexdigest()


# ------------------------------------------------------------------------------------------------------------------
# CONTROL rows (green at base and after the build)
# ------------------------------------------------------------------------------------------------------------------

def test_rdr_neg_c01_off_unset_is_base(monkeypatch, tmp_path, caplog):
    """Off: the switch unset. (a) RDR-PERF's own world: every record, the report's pinned fields and every row equal
    RDR-PERF's literals read off base's code. (b) This unit's world: every title passes the guards (no
    non_fragrance, counterfeit or accessory count on any host line), every product is read, and no record of the
    unit is logged."""
    rp = _rp()
    run = _walk(monkeypatch, tmp_path, caplog, rp._world(_d09()), main=DRY, name="c01_perf_dry.json")
    assert run.rc == 0, "c01: main returned %s" % run.rc
    assert run.records == rp._off_records("dry"), "c01: RDR-PERF's records differ (%d)" % len(run.records)
    assert [rp._off_entry(e) for e in run.report["hosts"]] == rp.OFF_ENTRIES, "c01: RDR-PERF's report entries"
    rows = _walk(monkeypatch, tmp_path, caplog, rp._world(_d09()), main=APPLY, name="c01_perf_apply.json")
    vs, os_ = rp._projection(rows)
    assert vs == rp.OFF_VARIANTS and os_ == rp.OFF_OFFERS, "c01: RDR-PERF's rows differ (%d, %d)" % (len(vs),
                                                                                                    len(os_))
    run = _walk(monkeypatch, tmp_path, caplog, _world(_d09()), main=DRY, name="c01_neg_dry.json")
    assert run.rc == 0, "c01: main returned %s" % run.rc
    lines = _host_lines(run)
    wants = _world_wants()
    assert sorted(lines) == sorted(wants), "c01: %d host lines, want %d" % (len(lines), len(wants))
    for host, want in wants.items():
        got = lines[host]
        assert got["products"] == len(want), "c01: products %d, want %d" % (got["products"], len(want))
        bad = {k: got[k] for k in ("non_fragrance", "counterfeit", "accessory") if got[k]}
        assert bad == {}, "c01: guard counts %s" % sorted(bad)
    assert _unit(run) == [], "c01: %d records of the unit" % len(_unit(run))
    assert all(sorted(e) == ["counts", "host", "kept", "notes", "offers", "pages", "products", "reason", "samples"]
               for e in run.report["hosts"]), "c01: a report entry has other keys"


def test_rdr_neg_c02_off_spellings_equal_unset(monkeypatch, tmp_path, caplog):
    """Off: blank, false, 0, no, off, the word dry, garbage and a padded OFF are off: each run equals the unset run
    in every record, request, client event, sleep, row and the report."""
    rp = _rp()
    base = _walk(monkeypatch, tmp_path, caplog, _world(_d09()), name="c02_unset.json")
    for n, value in enumerate(OFF_VALUES):
        run = _walk(monkeypatch, tmp_path, caplog, _world(_d09()), neg=value, name="c02_%d.json" % n)
        assert run.records == base.records, "c02: spelling %d: the records differ" % n
        bad = [field for field, same in rp._same_rig(run, base) if not same]
        assert bad == [], "c02: spelling %d differs in %s" % (n, bad)
        assert run.report == base.report and run.rc == 0, "c02: spelling %d: the report differs" % n


# ------------------------------------------------------------------------------------------------------------------
# RED rows
# ------------------------------------------------------------------------------------------------------------------

def test_rdr_neg_r01_names_and_values(monkeypatch):
    """Every new name of the walker and its value; NegRules a frozen dataclass; HostWalk's three attributes and
    their start values."""
    _rp()._belt(monkeypatch)
    common, fw = _mods()
    _unit_names(fw)
    assert fw.SCENT_DENIAL_FLAG == NEG_FLAG, "r01: SCENT_DENIAL_FLAG"
    assert fw.NEG_RULES_VERSION == 1 and type(fw.NEG_RULES_VERSION) is int, "r01: NEG_RULES_VERSION"
    assert tuple(fw.NEG_FAMILIES) == FAMILIES, "r01: NEG_FAMILIES differs"
    assert tuple(fw.NEG_HELD) == HELD, "r01: NEG_HELD"
    assert tuple(fw.NEG_LOG_KEYS) == LOG_KEYS, "r01: NEG_LOG_KEYS"
    for name, want in (("NEG_UNIT_TOKENS", UNIT_TOKENS), ("NEG_SET_WORDS", SET_WORDS),
                       ("NEG_STRONG_TOKENS", STRONG_TOKENS)):
        got = list(getattr(fw, name))
        assert set(got) == want and len(got) == len(want), "r01: %s (%d items)" % (name, len(got))
    assert tuple(fw.NEG_STRONG) == STRONG, "r01: NEG_STRONG"
    assert tuple(fw.NEG_TIGHT_NOUNS) == TIGHT_NOUNS, "r01: NEG_TIGHT_NOUNS"
    assert dataclasses.is_dataclass(fw.NegRules), "r01: NegRules is not a dataclass"
    names = [f.name for f in dataclasses.fields(fw.NegRules)]
    for field in ("families", "units", "sets", "strong_tokens", "perfume"):
        assert field in names, "r01: NegRules has no field %s" % field
    rules = _rules(fw)
    frozen = False
    try:
        rules.families = ()
    except dataclasses.FrozenInstanceError:
        frozen = True
    assert frozen, "r01: NegRules is not frozen"
    walk = fw.HostWalk({"host": PRE_HOST}, {})
    for name, want in (("neg_mode", common.MODE_OFF), ("neg_rules", None), ("neg", {})):
        assert hasattr(walk, name), "r01: HostWalk has no %s" % name
        assert getattr(walk, name) == want, "r01: HostWalk.%s does not start as wanted" % name
    other = fw.HostWalk({"host": PRE_HOST}, {})
    assert other.neg is not walk.neg, "r01: HostWalk.neg is shared"


def test_rdr_neg_r02_mode_table_and_one_read_per_run(monkeypatch, tmp_path, caplog):
    """scent_denial_mode() is common.run_mode of the switch (the word dry is OFF); one run reads the switch once,
    whatever its value and the number of hosts and products."""
    common, fw = _mods()
    _unit_names(fw)
    for value, want in MODE_TABLE:
        _d09()._set(monkeypatch, NEG_FLAG, value)
        got = fw.scent_denial_mode()
        assert got == want, "r02: spelling %d gives %s" % (MODE_TABLE.index((value, want)), got)
    env_class = type(os.environ)
    real = env_class.__getitem__
    seen = []

    def getitem(self, name):
        if name == NEG_FLAG:
            seen.append(name)
        return real(self, name)

    monkeypatch.setattr(env_class, "__getitem__", getitem)
    os.getenv(NEG_FLAG)
    assert len(seen) == 1, "r02: the recorder does not see os.getenv (%d)" % len(seen)
    for n, value in enumerate((None, DRY, APPLY, "garbage")):
        _walk(monkeypatch, tmp_path, caplog, _world(_d09()), neg=value, name="r02_%d.json" % n, reads=seen)
        assert len(seen) == 1, "r02: value %d: %d lookups of the switch in one run, want 1" % (n, len(seen))


def test_rdr_neg_r03_dry_equals_off_but_one_record(monkeypatch, tmp_path, caplog):
    """DRY: the records equal the off run's with ONE record inserted right after the totals line (the neg_total
    line); every request, client event, sleep, row and the report equal."""
    common, fw = _mods()
    _unit_names(fw)
    rp = _rp()
    off = _walk(monkeypatch, tmp_path, caplog, _world(_d09()), name="r03_off.json")
    dry = _walk(monkeypatch, tmp_path, caplog, _world(_d09()), neg=DRY, name="r03_dry.json")
    neg = [r for r in dry.records if r[2].startswith(PREFIX + " neg_total ")]
    assert len(neg) == 1 and neg[0][:2] == (WALKER_LOGGER, INFO), "r03: %d neg_total records" % len(neg)
    want = list(off.records)
    at = [i for i, r in enumerate(want) if r[0] == COMMON_LOGGER and r[2].startswith(PREFIX + " totals ")]
    assert len(at) == 1, "r03: %d totals lines" % len(at)
    want.insert(at[0] + 1, neg[0])
    assert dry.records == want, "r03: the dry records differ from the off records (%d, %d)" % (len(dry.records),
                                                                                              len(want))
    bad = [field for field, same in rp._same_rig(dry, off) if not same]
    assert bad == [], "r03: dry differs in %s" % bad
    assert dry.report == off.report and dry.rc == 0, "r03: the report differs"


def test_rdr_neg_r04_dry_line_on_the_world(monkeypatch, tmp_path, caplog):
    """The dry line of the world, literally: each family's turned titles, each held word, perf=off, hosts."""
    common, fw = _mods()
    _unit_names(fw)
    assert DRY_LINE == _line("dry", "off", DRY_COUNTS), "r04: the table's own line and count table disagree"
    run = _walk(monkeypatch, tmp_path, caplog, _world(_d09()), neg=DRY, main=DRY, name="r04.json")
    got = [msg for _name, _lv, msg in run.records if msg.startswith(PREFIX + " neg_total ")]
    assert got == [DRY_LINE], "r04: the neg_total line differs (%d lines)" % len(got)


def test_rdr_neg_r05_apply_turns_and_counts(monkeypatch, tmp_path, caplog):
    """APPLY: each turned title is dropped the reader's own way: its host's non_fragrance = off + turned; products,
    counterfeit and accessory equal; on the Shopify and Woo hosts kept (with no_brand, no_identity and
    refused_product) falls by turned; no row of a turned title, every other row equals the off run's; the report
    holds no new count name; the line is the dry line with mode=apply."""
    common, fw = _mods()
    _unit_names(fw)
    rp = _rp()
    off = _walk(monkeypatch, tmp_path, caplog, _world(_d09()), name="r05_off.json")
    app = _walk(monkeypatch, tmp_path, caplog, _world(_d09()), neg=APPLY, name="r05_apply.json")
    assert app.rc == 0, "r05: main returned %s" % app.rc
    lo, la = _host_lines(off), _host_lines(app)
    for host, wants in _world_wants().items():
        turned = sum(1 for w in wants if w in FAMILY_NAMES)
        o, a = lo[host], la[host]
        assert a["products"] == o["products"], "r05: products moved"
        assert a["non_fragrance"] - o["non_fragrance"] == turned, "r05: non_fragrance %d, off %d, turned %d" % (
            a["non_fragrance"], o["non_fragrance"], turned)
        assert (a["counterfeit"], a["accessory"]) == (o["counterfeit"], o["accessory"]), "r05: a guard count moved"
        if host in (rp.SHOP_A, rp.SHOP_S, rp.WOO_A):
            later = ("kept", "no_brand", "no_identity", "refused_product")
            fell = sum(o[k] for k in later) - sum(a[k] for k in later)
            assert fell == turned, "r05: kept and the later drops fell by %d, want %d" % (fell, turned)
    turned_titles = _turned_titles()
    p_off, v_off, o_off = off.rows()
    p_app, v_app, o_app = app.rows()
    gone = {p["id"] for p in p_off if p["name"] in turned_titles}
    gone_v = {v["id"] for v in v_off if v["product_id"] in gone}
    assert not [p for p in p_app if p["name"] in turned_titles], "r05: a turned title has a product row"
    names_off = {p["name"] for p in p_off}
    assert all(p["name"] in names_off for p in p_app), "r05: a kept title shares a product with a turned one"
    assert sorted(p_app, key=repr) == sorted([p for p in p_off if p["id"] not in gone], key=repr), "r05: products"
    assert sorted(v_app, key=repr) == sorted([v for v in v_off if v["id"] not in gone_v], key=repr), "r05: variants"
    assert sorted(o_app, key=repr) == sorted([x for x in o_off if x["variant_id"] not in gone_v], key=repr), (
        "r05: offers")
    assert sorted(app.report) == sorted(off.report), "r05: the report's keys differ"
    for eo, ea in zip(off.report["hosts"], app.report["hosts"], strict=True):
        assert sorted(ea) == sorted(eo), "r05: a report entry's keys differ"
        new = set(ea["counts"]) - set(eo["counts"]) - {"non_fragrance"}
        assert new == set() and not [k for k in ea["counts"] if k.startswith("neg")], "r05: a new count name"
    got = [msg for _name, _lv, msg in app.records if msg.startswith(PREFIX + " neg_total ")]
    assert got == [_line("apply", "off", DRY_COUNTS)], "r05: the apply line differs (%d lines)" % len(got)


def test_rdr_neg_r06_the_pairs(monkeypatch):
    """One pair per FORM: both titles pass today's guards; the turned title gives its family, the kept title
    None."""
    _rp()._belt(monkeypatch)
    common, fw = _mods()
    for form, (a, at, b, bt) in PAIRS.items():
        assert _pre(fw, a, at) and _pre(fw, b, bt), "r06: a title of form %d fails today's guards" % list(
            PAIRS).index(form)
    _unit_names(fw)
    forms = [f for _name, fs in fw.NEG_FAMILIES for f, _b in fs]
    assert set(PAIRS) == set(forms) and len(forms) == len(PAIRS), "r06: %d forms, %d pairs" % (len(forms),
                                                                                              len(PAIRS))
    rules = _rules(fw)
    for n, (form, (a, at, b, bt)) in enumerate(PAIRS.items()):
        got_a, got_b = _verdict(fw, rules, a, at), _verdict(fw, rules, b, bt)
        assert got_a == _family_of(form), "r06: pair %d: the turned title gives %s" % (n, got_a)
        assert got_b is None, "r06: pair %d: the kept title gives %s" % (n, got_b)


def test_rdr_neg_r07_the_dangers(monkeypatch):
    """Each danger title with its exact verdict word (the no-sign free size is followed_size; the title-end run
    without a list word is at_end; a word of another group or a fragrance form does not count; a perfume word right
    before or right after the run holds as mixed; a concentration other than eau de parfum holds as strong)."""
    _rp()._belt(monkeypatch)
    common, fw = _mods()
    for n, (title, ptype, tags, _want) in enumerate(DANGERS):
        assert _pre(fw, title, ptype, tags), "r07: danger %d fails today's guards" % n
    _unit_names(fw)
    rules = _rules(fw)
    for n, (title, ptype, tags, want) in enumerate(DANGERS):
        got = _verdict(fw, rules, title, ptype, tags)
        assert got == want, "r07: danger %d gives %s, want %s" % (n, got, want)


def test_rdr_neg_r08_normalisation_edges(monkeypatch):
    """Edges: hyphen, no-break space, zero-width space, upper case, the hyphen U+2010 and the non-breaking hyphen
    turned; two spaces and an en dash followed; glued and hashed forms not; Arabic harakat, tatweel, ta marbuta,
    the article and alef maqsura turned; the split title and option None; the bounded-run hold stands before the
    strong step (a concentration beside a no-sign free size is followed_size); a bounded run stopped by a word does
    not end the search (a later run turns); an empty or non-text title None; a non-text kind skipped."""
    _rp()._belt(monkeypatch)
    common, fw = _mods()
    for n, (title, ptype, _want) in enumerate(EDGES):
        assert _pre(fw, title, ptype), "r08: edge %d fails today's guards" % n
    _unit_names(fw)
    rules = _rules(fw)
    for n, (title, ptype, want) in enumerate(EDGES):
        got = _verdict(fw, rules, title, ptype)
        assert got == want, "r08: edge %d gives %s, want %s" % (n, got, want)
    assert fw._neg_verdict(rules, "", "", None) is None, "r08: the empty title"
    assert fw._neg_verdict(rules, None, "Solen", None) is None, "r08: a title that is not a text"
    title = PAIRS["fragrance free"][0]
    got = fw._neg_verdict(rules, title, title + " Eau de Parfum", [5, "Eau de Parfum"])
    assert got == "strong", "r08: a kind that is not a text was not skipped (%s)" % got


def test_rdr_neg_r09_the_order_of_the_guards(monkeypatch, tmp_path, caplog):
    """The check stands after the counterfeit and accessory guards and on both keep paths: a counterfeit and an
    accessory title with a denial count only their guard; a signal-missing denial with RDR-PERF off counts
    non_fragrance once and neg nothing; with RDR-PERF at apply a title of an unbounded form kept by its rule words
    (a type word among its kinds) is turned (perf words +1, non_fragrance +1, neg unscented +1) and the run's line
    says perf=apply; a second host whose only met title is held adds its held word and nothing to hosts."""
    _rp()._belt(monkeypatch)
    common, fw = _mods()
    _unit_names(fw)
    rules = _rules(fw)

    def walk_at(mode):
        walk = fw.HostWalk({"host": PRE_HOST}, {})
        walk.neg_mode, walk.neg_rules = mode, rules
        return walk

    for title, key in (("Replica Solen Calm Cream Fragrance Free", "counterfeit"),
                       ("Solen Calm Cream Case Fragrance Free", "accessory"),
                       ("Solen Calm Cream Scent Free", "non_fragrance")):
        walk = walk_at(common.MODE_APPLY)
        assert fw._guards(walk, title, title, kinds=[""]) is False, "r09: %s: the title passed" % key
        assert walk.counts == {key: 1} and walk.neg == {}, "r09: %s: counts %s, neg %d" % (key, sorted(walk.counts),
                                                                                         len(walk.neg))
    rp = _rp()
    title, kind = "Solen Calm Unscented", "Scent"
    walk = walk_at(common.MODE_APPLY)
    walk.perf_mode, walk.perf_shops = common.MODE_APPLY, rp._shops(fw)
    assert fw._guards(walk, title, _surface(title, kind, ""), kinds=[kind]) is False, "r09: the perf-kept title passed"
    assert (walk.perf, walk.counts, walk.neg) == ({"words": 1}, {"non_fragrance": 1}, {"unscented": 1}), (
        "r09: the counts of the perf-kept title differ")
    d09 = _d09()
    held = SALLA_TITLES[2][0]
    world = lambda: rp._join(rp._shop_host(d09, rp.SHOP_A, [_shop_t(d09, 0, title, kind, ""),  # noqa: E731
                                                            _shop_t(d09, 1, rp.S0, "", "")], 1),
                             rp._salla_host(d09, [held], 2))
    shops = rp._shops_json(hosts=(), rules_off=(), exclude=())
    alone = _walk(monkeypatch, tmp_path, caplog, world(), perf=APPLY, shops=shops, name="r09_perf.json")
    both = _walk(monkeypatch, tmp_path, caplog, world(), neg=APPLY, perf=APPLY, shops=shops, name="r09_both.json")
    a, b = _host_lines(alone)[rp.SHOP_A], _host_lines(both)[rp.SHOP_A]
    later = ("kept", "no_brand", "no_identity", "refused_product")
    assert b["non_fragrance"] - a["non_fragrance"] == 1, "r09: non_fragrance did not grow by one"
    assert sum(a[k] for k in later) - sum(b[k] for k in later) == 1, "r09: kept did not fall by one"
    perf = [m for _n, _l, m in both.records if m.startswith(PREFIX + " perf_total ")]
    assert perf and _fields(perf[0]).get("words") == "1", "r09: perf words is not 1"
    counts = dict.fromkeys(("hosts", "turned") + LOG_KEYS, 0)
    counts.update(hosts=1, turned=1, unscented=1, followed_size=1)
    got = [m for _n, _l, m in both.records if m.startswith(PREFIX + " neg_total ")]
    assert got == [_line("apply", "apply", counts)], "r09: the line differs (%d lines)" % len(got)


def test_rdr_neg_r10_cat1_sees_the_turned_listing(monkeypatch):
    """CAT-1 on: a turned listing gets one non_fragrance note, and dropped equals the host's non_fragrance."""
    _rp()._belt(monkeypatch)
    common, fw = _mods()
    _unit_names(fw)
    notes = []
    real = fw._cat_note

    def spy(walk, drop, *args):
        notes.append(drop)
        return real(walk, drop, *args)

    monkeypatch.setattr(fw, "_cat_note", spy)
    walk = fw.HostWalk({"host": PRE_HOST}, {})
    walk.neg_mode, walk.neg_rules, walk.cat_on = common.MODE_APPLY, _rules(fw), True
    title = PAIRS["fragrance free"][0]
    assert fw._guards(walk, title, title, kinds=[""]) is False, "r10: the turned title passed"
    assert notes == ["non_fragrance"], "r10: %d notes" % len(notes)
    assert walk.cat.get("dropped") == walk.counts.get("non_fragrance") == 1, "r10: dropped and non_fragrance differ"


def test_rdr_neg_r11_never_raises(monkeypatch, tmp_path, caplog):
    """A verdict fault counts error and keeps the listing; a rules fault logs neg_rules_skipped and the run goes on
    as off; a fault in the per-host summation logs neg_skipped per host and the run goes on; a line fault logs
    neg_lines_skipped; rc 0 and the report written each time."""
    _rp()._belt(monkeypatch)
    common, fw = _mods()
    _unit_names(fw)

    def boom(*args, **kwargs):
        raise LookupError("invented")

    monkeypatch.setattr(fw, "_neg_verdict", boom)
    walk = fw.HostWalk({"host": PRE_HOST}, {})
    walk.neg_mode, walk.neg_rules = common.MODE_APPLY, None
    title = PAIRS["fragrance free"][0]
    assert fw._guards(walk, title, title, kinds=[""]) is True, "r11: a verdict fault dropped the listing"
    assert walk.neg == {"error": 1} and walk.counts == {}, "r11: the verdict fault's counts differ"
    monkeypatch.undo()
    off = _walk(monkeypatch, tmp_path, caplog, _world(_d09()), name="r11_off.json")
    monkeypatch.setattr(fw, "_neg_rules", boom)
    run = _walk(monkeypatch, tmp_path, caplog, _world(_d09()), neg=APPLY, name="r11_rules.json")
    assert _unit(run) == [(WARNING, RULES_SKIPPED_FMT % (PREFIX, "LookupError"))], "r11: the rules fault's records"
    assert [r for r in run.records if not r[2].startswith(UNIT)] == off.records, "r11: the rules fault changed a run"
    assert run.rc == 0 and run.report == off.report, "r11: the rules fault changed the report"
    monkeypatch.undo()

    def bad_note(walk, title, surface, kinds):
        walk.neg["fragrance_free"] = object()
        return False

    monkeypatch.setattr(fw, "_neg_note", bad_note)
    run = _walk(monkeypatch, tmp_path, caplog, _world(_d09()), neg=DRY, name="r11_sum.json")
    skipped = [x for x in _unit(run) if x[1].startswith(PREFIX + " neg_skipped ")]
    assert skipped == [(WARNING, SKIPPED_FMT % (PREFIX, "TypeError"))] * len(_world_wants()), (
        "r11: %d neg_skipped records" % len(skipped))
    assert run.rc == 0 and run.report is not None, "r11: the summation fault ended the run"
    monkeypatch.undo()
    monkeypatch.setattr(fw, "_log_neg", boom)
    run = _walk(monkeypatch, tmp_path, caplog, _world(_d09()), neg=DRY, name="r11_line.json")
    assert _unit(run) == [(WARNING, LINES_SKIPPED_FMT % (PREFIX, "LookupError"))], "r11: the line fault's records"
    assert run.rc == 0 and run.report is not None, "r11: the line fault ended the run"


def _walker_tree():
    return ast.parse((ROOT / "scripts" / "cron_feed_walker.py").read_text(encoding="utf-8"))


def _fmt(node):
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def test_rdr_neg_r12_census():
    """By ast over the walker: exactly one logger call per marker of the unit, its method and exact format; no
    format of the unit holds " host=", "title", " perf " or a marker of RDR-PERF's list; the gate is imported only
    inside _neg_rules and _neg_verdict (never at module level, in _guards, _run, _neg_note, _log_neg or
    scent_denial_mode)."""
    common, fw = _mods()
    _unit_names(fw)
    tree = _walker_tree()
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
             and isinstance(n.func.value, ast.Name) and n.func.value.id == "logger" and n.args]
    for marker, method, fmt in UNIT_CALLS:
        hits = [c for c in calls if _fmt(c.args[0]) is not None and marker in _fmt(c.args[0])]
        assert len(hits) == 1, "r12: %d logger calls carry %r" % (len(hits), marker)
        assert hits[0].func.attr == method and _fmt(hits[0].args[0]) == fmt, "r12: the call of %r" % marker
        assert not hits[0].keywords, "r12: a keyword in the call of %r" % marker
    for c in calls:
        f = _fmt(c.args[0])
        if f is None or " neg" not in f:
            continue
        assert "%" not in f.replace("%s", "").replace("%d", ""), "r12: a format of the unit holds another directive"
        for word in (" host=", "title", " perf ") + tuple(_rp().MARKERS):
            assert word not in f, "r12: a format of the unit holds %r" % word
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [a.name for a in node.names] + [getattr(node, "module", "") or ""]
            assert not any("category_gate" in n for n in names), "r12: the gate imported at module level"
    funcs = {n.name: n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}

    def gate_imports(fn):
        return [n for n in ast.walk(fn) if isinstance(n, (ast.Import, ast.ImportFrom))
                and any("category_gate" in a.name for a in n.names)]

    for name in ("_neg_rules", "_neg_verdict"):
        assert name in funcs and len(gate_imports(funcs[name])) == 1, "r12: %s does not import the gate once" % name
    for name in ("_guards", "_run", "_neg_note", "_log_neg", "scent_denial_mode"):
        assert name in funcs and gate_imports(funcs[name]) == [], "r12: %s imports the gate" % name


def test_rdr_neg_r13_no_text_in_the_unit_records(monkeypatch, tmp_path, caplog):
    """DRY and APPLY: every record of the unit holds no host of the world and no word of three or more letters
    outside the formats' own words and the mode words."""
    common, fw = _mods()
    _unit_names(fw)
    rp = _rp()
    hosts = (rp.SHOP_A, rp.SHOP_S, rp.WOO_A, rp.SALLA_A, rp.ZID_A)
    for value in (DRY, APPLY):
        run = _walk(monkeypatch, tmp_path, caplog, _world(_d09()), neg=value, name="r13_%s.json" % value)
        unit = _unit(run)
        assert unit, "r13: no record of the unit"
        for _lv, msg in unit:
            assert not [h for h in hosts if h in msg], "r13: a host reached a record of the unit"
            words = set(re.findall(r"[^\W\d_]{3,}", msg.casefold())) - FORMAT_WORDS
            assert words == set(), "r13: %d words outside the format reached a record" % len(words)


def test_rdr_neg_r14_places(monkeypatch, tmp_path, caplog):
    """With CAT-1 and RDR-PERF both on: neg_total is the record right after the totals line, before the cat lines;
    perf_total is still the last record and the report is written after it."""
    common, fw = _mods()
    _unit_names(fw)
    rp = _rp()
    run = _walk(monkeypatch, tmp_path, caplog, _world(_d09()), neg=DRY, perf=DRY, shops=rp._shops_json(),
                extra=((CAT_FLAG, DRY),), name="r14.json")
    msgs = [m for _n, _l, m in run.records]
    totals = [i for i, m in enumerate(msgs) if m.startswith(PREFIX + " totals ")]
    assert len(totals) == 1, "r14: %d totals lines" % len(totals)
    assert msgs[totals[0] + 1].startswith(PREFIX + " neg_total "), "r14: neg_total is not right after the totals"
    cat = [i for i, m in enumerate(msgs) if m.startswith(PREFIX + " cat_total ")]
    assert len(cat) == 1 and cat[0] > totals[0] + 1, "r14: the cat lines do not follow neg_total"
    assert msgs[-1].startswith(PREFIX + " perf_total "), "r14: perf_total is not the last record"
    assert run.written_after == len(msgs), "r14: a record after the report write"


def test_rdr_neg_r15_rule_shape(monkeypatch):
    """Every form normalises to 1..3 tokens; no form twice; no form holds alcohol, oil or free alone;
    NEG_PERFUME_WORDS equals the normalised union of FRAGRANCE_PRODUCT_KEYWORDS and the lexicon's forms (read with
    json from the data file); the table's digest is pinned beside version 1."""
    common, fw = _mods()
    _unit_names(fw)
    cg = _cg()
    seen = []
    banned = {"alcohol", "oil", "\u0643\u062d\u0648\u0644", "\u0632\u064a\u062a"}
    for _name, forms in fw.NEG_FAMILIES:
        for text, bounded in forms:
            tokens = tuple(cg.normalize(text))
            assert 1 <= len(tokens) <= 3 and isinstance(bounded, bool), "r15: a form's tokens or mark"
            assert not banned & set(tokens) and tokens != ("free",), "r15: a form holds a banned word"
            seen.append(tokens)
    assert len(seen) == len(set(seen)) == 25, "r15: %d forms, %d distinct" % (len(seen), len(set(seen)))
    from app.services import price_service as ps

    lexicon = json.loads((ROOT / "data" / "fragrance_lexicon.json").read_text(encoding="utf-8"))
    want = {tuple(cg.normalize(w)) for w in set(ps.FRAGRANCE_PRODUCT_KEYWORDS) | set(lexicon["fragrance"]["forms"])}
    got = {tuple(cg.normalize(w)) for w in fw.NEG_PERFUME_WORDS}
    assert got == want, "r15: NEG_PERFUME_WORDS differs (%d, want %d)" % (len(got), len(want))
    assert fw.NEG_RULES_VERSION == 1 and _table_digest(cg, fw.NEG_FAMILIES) == TABLE_SHA256, (
        "r15: the family table changed with version 1 kept")


def test_rdr_neg_r16_off_calls_nothing(monkeypatch, tmp_path, caplog):
    """Off: with the switch unset and with every off spelling, the world's run calls none of _neg_note,
    _neg_verdict, _neg_rules and _log_neg, and every HostWalk built ends with neg == {}."""
    common, fw = _mods()
    for name in ("_neg_note", "_neg_verdict", "_neg_rules", "_log_neg"):
        _need(fw, name)
    calls = []

    def recorder(name):
        def stand_in(*args, **kwargs):
            calls.append(name)
            raise AssertionError("r16: %s was called" % name)
        return stand_in

    for name in ("_neg_note", "_neg_verdict", "_neg_rules", "_log_neg"):
        monkeypatch.setattr(fw, name, recorder(name))
    four = ("_neg_note", "_neg_verdict", "_neg_rules", "_log_neg")
    for name, value in sorted(vars(fw).items()):
        if name.startswith("_neg") and callable(value) and name not in four:
            monkeypatch.setattr(fw, name, recorder(name))
    real_rules = _need(fw, "NegRules")

    class RecordedRules(real_rules):
        def __init__(self, *args, **kwargs):
            calls.append("NegRules")
            raise AssertionError("r16: NegRules was built")

    monkeypatch.setattr(fw, "NegRules", RecordedRules)
    built = []
    real = fw.HostWalk

    class Recorded(real):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            built.append(self)

    monkeypatch.setattr(fw, "HostWalk", Recorded)
    for n, value in enumerate((None,) + OFF_VALUES):
        del built[:]
        run = _walk(monkeypatch, tmp_path, caplog, _world(_d09()), neg=value, name="r16_%d.json" % n)
        assert run.rc == 0 and calls == [], "r16: spelling %d: %d calls of the unit" % (n, len(calls))
        assert len(built) >= len(_world_wants()), "r16: spelling %d: %d walks built" % (n, len(built))
        assert all(getattr(w, "neg", None) == {} for w in built), "r16: spelling %d: a walk counted" % n


def test_rdr_neg_r17_size_after_a_bounded_form(monkeypatch):
    """For every bounded form, (i) the run followed only by a size, with a word of
    the skincare group in the title: turned; (ii) the same title with that word replaced by an invented
    name word: followed_size; (iii) the run at the title's end without such a word: at_end; (iv) as (ii) with the
    list word only in the type or the tags: followed_size; (v) the run at the title's end with the list word:
    turned. An empty category lexicon (the gate's fail-safe answer) holds (i) as followed_size, (v) as at_end. The
    scan reads the whole title, normalised once, as the gate itself reads it."""
    _rp()._belt(monkeypatch)
    common, fw = _mods()
    rows = _bound_rows()
    assert len(rows) == 75, "r17: %d rows, want 75" % len(rows)
    for n, (_case, title, ptype, tags, _want) in enumerate(rows):
        assert _pre(fw, title, ptype, tags), "r17: row %d fails today's guards" % n
    _unit_names(fw)
    rules = _rules(fw)
    for n, (case, title, ptype, tags, want) in enumerate(rows):
        got = _verdict(fw, rules, title, ptype, tags)
        assert got == want, "r17: row %d (%s) gives %s, want %s" % (n, case, got, want)
    cg = _cg()
    monkeypatch.setattr(cg, "load_lexicon", lambda: cg._EMPTY_LEXICON)
    for n, (case, title, ptype, tags, _want) in enumerate(rows):
        if case in ("i", "v"):
            got = _verdict(fw, rules, title, ptype, tags)
            want = "followed_size" if case == "i" else "at_end"
            assert got == want, "r17: row %d (%s) with an empty lexicon gives %s" % (n, case, got)
    # the scan reads the WHOLE title: a fragrance form that holds a skincare word keeps that word (a lexicon of two
    # terms; the run cut out of the title would leave the skincare word alone and turn the product)
    terms = (cg._Term(("cream", "perfume"), "fragrance", "forms"), cg._Term(("cream",), "non_fragrance", "skincare"))
    monkeypatch.setattr(cg, "load_lexicon", lambda: cg._Lexicon(terms))
    got = _verdict(fw, rules, "Solen Noir Cream Perfume Free 10ml")
    assert got == "followed_size", "r17: a fragrance form that holds a skincare word gives %s" % got
    got = _verdict(fw, rules, "Solen Calm Cream Fragrance Free 50ml")
    assert got == "fragrance_free", "r17: the skincare word alone gives %s" % got
    # the scan reads the title as the gate itself normalises it, once: a token normalised a second time can lose a
    # second leading article and become another word (here a lexicon of one invented skincare term)
    word = "\u0627\u0644\u0628\u0627\u0644\u0648\u0646"
    once = cg.normalize(word)
    twice = cg.normalize(" ".join(once))
    assert len(once) == len(twice) == 1 and once != twice, "r17: the invented word reads the same twice"
    terms = (cg._Term(tuple(twice), "non_fragrance", "skincare"),)
    monkeypatch.setattr(cg, "load_lexicon", lambda: cg._Lexicon(terms))
    title = (word + " \u0633\u0648\u0644\u064a\u0646 \u0628\u062f\u0648\u0646 "
             "\u0631\u0627\u0626\u062d\u0629 50 \u0645\u0644")
    got = _verdict(fw, rules, title, F)
    assert got == "followed_size", "r17: a token normalised twice reached the scan (%s)" % got
