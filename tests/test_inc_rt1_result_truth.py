"""INC-RT1 RESULT-TRUTH: the RED file (three switches, default OFF; spec V3 section 5).

Pins the result-text and dimension truth rows of the owner's phone test of 22 Nov 2026:
  B-a  no price claim about a side with no confirmed price         ENABLE_RESULT_TEXT_TRUTH
  T3   no description, notes or claim for a side the app could not
       identify (no shown price, no picture, no real review signal) ENABLE_RESULT_TEXT_TRUTH
  W2   no result text states a bottle size other than the priced
       one; the rule only drops, it never rewrites a unit          ENABLE_RESULT_TEXT_TRUTH
  B-b  equal shown facts are never a win; one-sided dims are
       limited data; the verdict ranks winner dims only            ENABLE_DIM_WINNER_TRUTH
  B-c  bottle size is never marked as a win in the spec table      ENABLE_SPEC_SIZE_NO_WINNER
Owner cases (names and numbers only): "Imagination men" vs "Creed Aventus" (B-a, B-b, B-c),
"Maheep EDP 200ML" vs "Mubeen EDP 100ML" (T3), "Versace Eros EDP" vs "Creed Aventus" (W2).

Row ids (spec V3 section 5):
  TestResultTextTruth   RED SV-A1..SV-A3, SV-A4 (69 ids), SV-A5..SV-A11, SV-T1..SV-T6,
                        SV-T7 (4 ids), SV-T8, SV-W1..SV-W6, SV-W7 (4 ids), SV-W8,
                        SV-W9 (4 ids), SV-W10 (6 ids), SV-W11;
                        pins P-A2..P-A6, P-A7 (24 ids), P-A8, P-A8b, P-A9, P-T1..P-T6,
                        P-W1..P-W5, P-W5b, P-W7
  TestDimWinnerTruth    RED SV-B1, SV-B1b..SV-B1f, SV-B2, SV-B3, SV-B3b, SV-B4..SV-B6;
                        pins P-B2..P-B8
  TestSpecSizeNoWinner  RED SV-C1, SV-C2 (6 ids), SV-C3 (6 ids), SV-C4, SV-C5; pins P-C1, P-C2
  TestFlagMixAndOff     RED SV-L1..SV-L3, SV-P1 (4 ids); pins P-OFF (9 ids), P-MIX-P2, P-MIX-ALL
  TestResultGateWalk    RED SV-G1..SV-G3; pin P-G1 (8 ids, the eight switch mixes)
Row classes: test_red_* fail at the base on an AssertionError only (every new symbol is read
through getattr(..., None) or set with monkeypatch.setattr(..., raising=False)); test_pin_*
pass at the base and stay green. Each RED row ends in ONE assertion over a dict that also
holds its preconditions; the multi-step rows (SV-A6, SV-B5, SV-C5) loop the switch spellings
into that one dict.

OFF_BODY_DIGESTS are recorded on the branch base by the RED kit (each digested input built
twice, equal digests); PATTERN_DIGESTS are the sha256 of the spec's pattern texts and flags.
Hermetic: no network, no database, no model call; an autouse fixture deletes every ENABLE_*
name and the other build-time names, then sets only the row's switches and
ENABLE_LISTING_MATCH_GUARD (on in production). Pure ASCII, LF. A hermetic count is not the
production proof: merged, NOT yet proven until the owner's phone shows it.
"""

from __future__ import annotations

import copy
import hashlib
import json
import logging
import math
import os

import pytest

# Every app module the build path imports lazily is imported here, at collection, so no app
# module is first imported inside a row (an import-time load_dotenv(override=True) would
# re-set .env values after the fixture ran).
from app.services import response_builder as rb
from app.services import scoring_service as ss
from app.services import price_service as ps
from app.services import result_gate as rg
from app.services import structured_comparison_service as _scs  # noqa: F401
from app.services import review_service as _review_service  # noqa: F401
from app.services import extraction_service as _extraction_service  # noqa: F401
from app.services import exchange_rate_service as _exchange_rate_service  # noqa: F401
from app.services import source_router as _source_router  # noqa: F401

# ------------------------------------------------------------------ switches and environment
SWITCH_TEXT = "ENABLE_RESULT_TEXT_TRUTH"
SWITCH_DIM = "ENABLE_DIM_WINNER_TRUTH"
SWITCH_SIZE = "ENABLE_SPEC_SIZE_NO_WINNER"
SWITCHES = (SWITCH_TEXT, SWITCH_DIM, SWITCH_SIZE)
LISTING_GUARD = "ENABLE_LISTING_MATCH_GUARD"
PRICE_NOT_LOST = "ENABLE_PRICE_NOT_LOST"
STATUS_META = "ENABLE_RESULT_STATUS_METADATA"
RESULT_GATE = "ENABLE_RESULT_GATE"
# The non-ENABLE names the builder and the scoring module read (spec V3 5.0), plus the warm
# signal of the price module; every ENABLE_* name is deleted as well.
SCRUBBED_NAMES = (
    "EVAL_CAPTURE_DEBUG", "DEBUG_STAGE_TIMINGS", "DISABLE_DIM_NORM_DAMPENING",
    "WINNER_DIM_GAP_TOLERANCE", "WINNER_PRICE_AUTHORITY_POINTS", "WINNER_VALUE_WEIGHT_SCALE",
    "WARMER_CONTEXT",
)
DELETED = "<deleted>"
ON_SPELLINGS = ("true", DELETED, "1", "yes", "on", " TRUE ")
OFF_SPELLINGS = (DELETED, "false", "0", "off", "no", "", "tru")


def scrub_env(mp):
    """Delete every ENABLE_* name and SCRUBBED_NAMES, set ENABLE_LISTING_MATCH_GUARD "true"
    (production), reset the process-cached diagnostic flag of the builder. `mp` is a pytest
    MonkeyPatch, so every change is undone after the row."""
    for name in list(os.environ):
        if name.startswith("ENABLE_") or name in SCRUBBED_NAMES:
            mp.delenv(name, raising=False)
    mp.setenv(LISTING_GUARD, "true")
    mp.setattr(rb, "_FACTUAL_VERDICT_DIAG_FLAG", None)


def set_env(mp, values):
    """values: {name: value}; a value None or DELETED deletes the name."""
    for name, value in values.items():
        if value is None or value == DELETED:
            mp.delenv(name, raising=False)
        else:
            mp.setenv(name, value)


def switches(mp, text=None, dim=None, size=None, extra=None):
    """Set the row's switches (None = deleted) and any extra names."""
    set_env(mp, {SWITCH_TEXT: text, SWITCH_DIM: dim, SWITCH_SIZE: size})
    if extra:
        set_env(mp, extra)


def bind_price_size_cap():
    """Bind the request price-size capability to False (price_service._PRICE_SIZE_CAP);
    returns the reset mark."""
    return ps._PRICE_SIZE_CAP.set(False)


def release_price_size_cap(mark):
    try:
        ps._PRICE_SIZE_CAP.reset(mark)
    except ValueError:
        ps._PRICE_SIZE_CAP.set(False)


@pytest.fixture(autouse=True)
def _hermetic_env(monkeypatch):
    scrub_env(monkeypatch)
    mark = bind_price_size_cap()
    try:
        yield
    finally:
        release_price_size_cap(mark)


# ------------------------------------------------------------------ digests
def _canon_default(obj):
    if isinstance(obj, (set, frozenset)):
        return sorted(str(x) for x in obj)
    return str(obj)


def body_digest(obj):
    """sha256 of the body minus `metadata` (the only clock / process keys live there), or of a
    list (dims, spec rows), serialized with sorted keys."""
    if isinstance(obj, dict):
        obj = {k: v for k, v in obj.items() if k != "metadata"}
    text = json.dumps(obj, sort_keys=True, default=_canon_default, ensure_ascii=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def pattern_digest(rx):
    """sha256 of a compiled pattern's text, a newline and int(flags); None when `rx` is not a
    compiled pattern (absent at the base)."""
    text = getattr(rx, "pattern", None)
    flags = getattr(rx, "flags", None)
    if not isinstance(text, str) or not isinstance(flags, int):
        return None
    return hashlib.sha256((text + "\n" + str(int(flags))).encode("utf-8")).hexdigest()


# Recorded on the branch base by the RED kit's fill_digests.py (switches deleted; each input
# built twice with equal digests). The kit refuses to run while a placeholder is left.
OFF_BODY_DIGESTS = {
    "sv_a1": "07e79cde549b20f62a79e9eec4854526ce8f13b9f9af30132e1b1373e7f25bb3",
    "sv_a5": "3844166b72f2486a459391dfbe6532bc691abe456c844b8cf36bdc9ca51c80be",
    "sv_t1": "df4a87534506361c67cf4fbc27a7766c27178c44d356b4a97b2637fb0297ab1c",
    "sv_t2": "c6a01c99552ba46414150ba7f3db39e14096b6a10e42db6ce0d953547e0923a3",
    "sv_w1": "046a1637e5ab104b93178dfabe64d21494842a241895eb5db1c4c356573e2e6b",
    "sv_w3": "b232ff64c2cfa4dd6feea310465be155585b32a41845acb263a0dde8697179ad",
    "sv_b4_dims": "8991d1be7378ceeb4294964e81387b59c6e4ec5aaaacc66f9e0e0ae439f291ac",
    "sv_c4_rows": "a1313d97ca48239f0ee2f4edd0f724d3850db1ad691b91885fac905e3960bd72",
    "sv_w1_wire": "06a3b138445030b671df25f78e469e6b35d325fd262aeb02a7090d37a08ddf00",
    "p_mix_all": "6331f165b0f62b8d5d33cb071edee75326c37139279ebdad2a8d95ea8d6fe515",
}

# sha256(pattern + "\n" + str(int(flags))) of spec V3 Appendix C, compiled with re.IGNORECASE
# (flags 34 on Python 3.12: IGNORECASE | UNICODE); computed by the spec's pattern probe.
PATTERN_DIGESTS = {
    "_RT_PRICE_CLAIM_RE": "a6d2a2ec0412bc053fae83115fbd814a41480a23a0f14538840245472c41470b",
    "_RT_SENT_SPLIT": "630d65af2409b605db2cdf8cfdaaed21a3953eee2f098338b9ec7768b8217b5f",
    "_RT_SIZE_RE": "7c6b724649fbf55cb7d1594c94047a69ca2e039d89ca42743738b505f736bac0",
    "_DIM_TRUTH_RANGE_RE": "22d89d01aa27ca5af1f93ce8a40f35ac9d4602b096d2d113f816635d06df82da",
}

# ------------------------------------------------------------------ fixtures (frozen; copied per build)
IMG = "https://img.example/"
CASE_B_A = ("Imagination men offers a brighter, more versatile citrus profile with strong "
            "projection and a lower retail price point.")
CASE_T3 = ("Maheep EDP 200ML offers twice the volume and a richer floral-ambery-woody profile "
           "with a full note pyramid, which Mubeen does not document.")
CASE_W2 = "Priced at 25 BHD for 50ml, far below the Creed's price"
LANCOME_NAME = "Lanc" + chr(0xF4) + "me Id" + chr(0xF4) + "le"


def _pc(pros, cons):
    return {"pros": list(pros), "cons": list(cons)}


IMAG = {
    "brand": "", "name": "Imagination men", "full_name": "Imagination men", "category": "fragrances",
    "price": None, "image_url": IMG + "imagination.jpg", "rating": None, "review_count": None,
    "specs": {"longevity": "8-10 hours", "sillage": "Heavy", "volume": "100 ml", "concentration": "EDP"},
    "pros_cons": _pc(["Elegant soapy citrus character"], []), "fact_check": {}, "reviews": None,
}
AVENTUS = {
    "brand": "Creed", "name": "Creed Aventus", "full_name": "Creed Aventus", "category": "fragrances",
    "price": {"amount": 166.73, "currency": "BHD", "source_method": "page_scrape_jsonld",
              "title": "Creed Aventus", "url": "https://store.bh/p/creed", "size": "100ml"},
    "image_url": IMG + "aventus.jpg", "rating": 4.4, "review_count": 5600,
    "specs": {"longevity": "8-10 hours", "sillage": "Heavy", "volume": "50 ml", "concentration": "EDP"},
    "pros_cons": _pc(["Bahrain price confirmed at BHD 166.73", "Verified 4.4 rating across 5,600 reviews"],
                     ["Premium price questioned relative to alternatives",
                      "Price shown is for a 100ml bottle while the spec lists 50ml"]),
    "fact_check": {}, "reviews": None,
}
SCORE_A = {
    "winner_index": 1, "win_margin": 5,
    "scores": {
        "product_0": {"overall": 62.0, "missing_data": ["projection_score", "presentation_score"],
                      "breakdown": {"character_score": 72.8, "longevity_score": 72.8, "projection_score": 50.0,
                                    "versatility_score": 42.7, "presentation_score": 50.0}},
        "product_1": {"overall": 67.0, "missing_data": [],
                      "breakdown": {"character_score": 57.2, "longevity_score": 69.5, "projection_score": 88.0,
                                    "versatility_score": 51.4, "presentation_score": 100.0}},
    },
}
COMP_A = {
    "winner_index": 1, "winner_declaration": "Creed Aventus",
    "winner_reason": "Creed Aventus offers a bolder signature and longer wear.", "key_tradeoff": CASE_B_A,
}
MAHEEP = {  # the read of 22 Nov: no image_url key, a derived rating, review_count null, size_mismatch
    "brand": "", "name": "Maheep EDP 200ML", "full_name": "Maheep EDP 200ML", "category": "fragrances",
    "price": {"amount": None, "currency": "BHD", "unavailable": True, "reason": "size_mismatch"},
    "rating": 3.9, "rating_derived": True, "review_count": None,
    "specs": {"scent_family": "Floral ambery woody", "notes_top": "Saffron, rose", "concentration": "EDP"},
    "pros_cons": _pc(["Rich floral-ambery-woody profile", "Full note pyramid"], ["Heavy for daytime wear"]),
    "fact_check": {}, "reviews": None,
}
MUBEEN = {  # the read of 22 Nov: an https picture, a derived rating, review_count null
    "brand": "", "name": "Mubeen EDP 100ML", "full_name": "Mubeen EDP 100ML", "category": "fragrances",
    "price": {"amount": 10.0, "currency": "BHD", "source_method": "page_scrape_jsonld",
              "title": "Mubeen EDP 100ML", "url": "https://store.bh/p/mubeen", "size": "100ml"},
    "image_url": IMG + "mubeen.jpg", "rating": 4.0, "rating_derived": True, "review_count": None,
    "specs": {"concentration": "EDP"},
    "pros_cons": _pc(["Confirmed Bahrain shop price"], ["Few published notes"]), "fact_check": {}, "reviews": None,
}
SCORE_T = {
    "winner_index": 1, "win_margin": 6,
    "scores": {
        "product_0": {"overall": 60.0, "missing_data": [],
                      "breakdown": {"character_score": 72.9, "longevity_score": 60.0}},
        "product_1": {"overall": 66.0, "missing_data": [],
                      "breakdown": {"character_score": 57.2, "longevity_score": 70.0}},
    },
    "winner_evidence": ["Mubeen EDP 100ML has a confirmed Bahrain price while the other relies on an indicative figure"],
}
COMP_T = {
    "winner_index": 1, "winner_declaration": "Mubeen EDP 100ML",
    "winner_reason": "Mubeen EDP 100ML lasts longer on skin.", "key_tradeoff": CASE_T3,
    "value_context": {"product_0": "A larger bottle for the money.", "product_1": "A fair shop price."},
    "best_for": {"product_0": "Lovers of rich florals.", "product_1": "Daily wear."},
    "specs_comparison": {"product_0_advantages": ["Full note pyramid"],
                         "product_1_advantages": ["Confirmed shop listing"], "similar": ["Both are EDP"]},
    "personalized_insights": [
        {"focus_area": "character", "product_index": 0, "insight": "Rich florals for evenings."},
        {"focus_area": "longevity", "product_index": 1, "insight": "Easy daily wear."},
    ],
}
SCORE_T0 = {
    "winner_index": 0, "win_margin": 6,
    "scores": {
        "product_0": {"overall": 66.0, "missing_data": [],
                      "breakdown": {"character_score": 72.9, "longevity_score": 60.0}},
        "product_1": {"overall": 60.0, "missing_data": [],
                      "breakdown": {"character_score": 57.2, "longevity_score": 70.0}},
    },
}
COMP_T0 = {
    "winner_index": 0, "winner_declaration": "Maheep EDP 200ML",
    "winner_reason": "Maheep EDP 200ML wins with a richer floral-ambery-woody profile.",
    "key_tradeoff": ("Mubeen EDP 100ML has a published shop listing. "
                     "Maheep EDP 200ML has no published notes by comparison."),
}
RAWAH = {
    "brand": "", "name": "Rawah EDP 100ML", "full_name": "Rawah EDP 100ML", "category": "fragrances",
    "price": None, "rating": None, "review_count": None, "specs": {"concentration": "EDP"},
    "pros_cons": _pc(["Soft rose heart"], []), "fact_check": {}, "reviews": None,
}
SCORE_U = {k: v for k, v in SCORE_T.items() if k != "winner_evidence"}
COMP_U = {
    "winner_index": 1, "winner_declaration": "Rawah EDP 100ML", "winner_reason": "Rawah EDP 100ML lasts longer.",
    "key_tradeoff": "Maheep EDP 200ML is richer.",
    "value_context": {"product_0": "A rich evening scent.", "product_1": "A light day scent."},
}
EROS = {
    "brand": "Versace", "name": "Versace Eros EDP", "full_name": "Versace Eros EDP", "category": "fragrances",
    "price": {"amount": 25.0, "currency": "BHD", "source_method": "woo_store_api",
              "title": "Versace Eros EDP", "url": "https://store.bh/p/versace", "size": "100ml"},
    "image_url": IMG + "eros.jpg", "rating": 4.6, "review_count": 12000,
    "specs": {"longevity": "6-8 hours", "sillage": "Heavy", "volume": "50 ml", "concentration": "EDP"},
    "pros_cons": _pc([CASE_W2, "Rated 4.6 across 12,000 reviews"],
                     ["Price shown is for a 100ml bottle while the spec lists 50ml"]),
    "fact_check": {}, "reviews": None,
}
AVENTUS_W = dict(copy.deepcopy(AVENTUS), rating=None, review_count=None,
                 pros_cons=_pc(["Bold signature character"], []))
SCORE_W = {
    "winner_index": 0, "win_margin": 8,
    "scores": {"product_0": {"overall": 68.0}, "product_1": {"overall": 60.0}},
}
COMP_W = {
    "winner_index": 0, "winner_declaration": "Versace Eros EDP",
    "winner_reason": "Versace Eros EDP is 85% cheaper for a 50 ml bottle.",
    "key_tradeoff": ("Creed Aventus offers longer longevity (8-10 hours vs 6-8) and a bolder, "
                     "more distinctive signature character."),
    "value_context": {"product_0": "Strong value at 25 BHD for the 100 ml bottle.",
                      "product_1": "A premium niche price."},
}
AV_U = {
    "brand": "Creed", "name": "Creed Aventus", "full_name": "Creed Aventus", "category": "fragrances",
    "price": None, "rating": None, "review_count": None, "specs": {"concentration": "EDP"},
    "pros_cons": _pc(["Smoky birch heart"], []), "fact_check": {}, "reviews": None,
}
AV_P = dict(copy.deepcopy(AV_U), image_url=IMG + "aventus.jpg")
AV_C = {
    "brand": "Creed", "name": "Creed Aventus Cologne", "full_name": "Creed Aventus Cologne",
    "category": "fragrances",
    "price": {"amount": 200.0, "currency": "BHD", "source_method": "local_bhd",
              "title": "Creed Aventus Cologne", "url": "https://store.bh/p/creed-cologne"},
    "image_url": IMG + "cologne.jpg", "rating": 4.3, "review_count": 900, "specs": {"concentration": "EDC"},
    "pros_cons": _pc(["Outlasts Creed Aventus by hours.", "Fresh ginger opening"], []),
    "fact_check": {}, "reviews": None,
}
SCORE_CC = {"winner_index": 1, "win_margin": 6,
            "scores": {"product_0": {"overall": 60.0}, "product_1": {"overall": 66.0}}}
COMP_CC = {
    "winner_index": 1, "winner_declaration": "Creed Aventus Cologne",
    "winner_reason": "Creed Aventus Cologne is fresher.", "key_tradeoff": "Creed Aventus has a smokier heart.",
}
BELLROY = {
    "brand": "Bellroy", "name": "Bellroy Slim Sleeve Wallet", "full_name": "Bellroy Slim Sleeve Wallet",
    "category": "fashion", "price": None, "image_url": IMG + "bellroy.jpg", "rating": None,
    "review_count": None, "specs": {}, "pros_cons": _pc(["Slim wallet with RFID protection"], []),
    "fact_check": {}, "reviews": None,
}
RIDGE = {
    "brand": "Ridge", "name": "Ridge Aluminum Wallet", "full_name": "Ridge Aluminum Wallet", "category": "fashion",
    "price": {"amount": 30.0, "currency": "BHD", "source_method": "local_bhd",
              "title": "Ridge Aluminum Wallet", "url": "https://store.bh/p/ridge"},
    "image_url": IMG + "ridge.jpg", "rating": 4.5, "review_count": 900, "specs": {},
    "pros_cons": _pc(["Holds up to 12 cards"], []), "fact_check": {}, "reviews": None,
}
CHEAP_MONDAY = {
    "brand": "Cheap Monday", "name": "Tight Jeans", "full_name": "Tight Jeans", "category": "fashion",
    "price": None, "image_url": IMG + "jeans.jpg", "rating": None, "review_count": None, "specs": {},
    "pros_cons": _pc(["Stretch denim with a slim leg"], []), "fact_check": {}, "reviews": None,
}
LEVIS = {
    "brand": "Levi's", "name": "Levi's 511 Slim Jeans", "full_name": "Levi's 511 Slim Jeans", "category": "fashion",
    "price": {"amount": 28.0, "currency": "BHD", "source_method": "local_bhd",
              "title": "Levi's 511 Slim Jeans", "url": "https://store.bh/p/levis"},
    "image_url": IMG + "levis.jpg", "rating": 4.5, "review_count": 2000, "specs": {},
    "pros_cons": _pc([], []), "fact_check": {}, "reviews": None,
}
SCORE_F = {"winner_index": 1, "win_margin": 6,
           "scores": {"product_0": {"overall": 60.0}, "product_1": {"overall": 66.0}}}
COMP_F = {
    "winner_index": 1, "winner_declaration": "Ridge Aluminum Wallet",
    "winner_reason": "Ridge Aluminum Wallet holds more cards.",
    "key_tradeoff": "The Bellroy wallet has a softer leather feel.",
}
COMP_CM = {
    "winner_index": 1, "winner_declaration": "Levi's 511 Slim Jeans",
    "winner_reason": "Levi's 511 Slim Jeans hold their shape longer.",
    "key_tradeoff": "Cheap Monday Tight Jeans fit closer through the thigh.",
}
ALMARAI_J = {
    "brand": "Almarai", "name": "Almarai Orange Juice 1000ml", "full_name": "Almarai Orange Juice 1000ml",
    "category": "grocery",
    "price": {"amount": 1.2, "currency": "BHD", "source_method": "local_bhd",
              "title": "Almarai Orange Juice 1000ml", "url": "https://store.bh/p/almarai"},
    "image_url": IMG + "almarai.jpg", "rating": 4.2, "review_count": 40, "specs": {},
    "pros_cons": _pc(["Only 5g of sugar per 100ml", "Also sold in a 500ml bottle"], []),
    "fact_check": {}, "reviews": None,
}
NADEC_J = {
    "brand": "Nadec", "name": "Nadec Orange Juice 1000ml", "full_name": "Nadec Orange Juice 1000ml",
    "category": "grocery",
    "price": {"amount": 1.1, "currency": "BHD", "source_method": "local_bhd",
              "title": "Nadec Orange Juice 1000ml", "url": "https://store.bh/p/nadec"},
    "image_url": IMG + "nadec.jpg", "rating": 4.2, "review_count": 40, "specs": {},
    "pros_cons": _pc(["Smooth pulp-free juice"], []), "fact_check": {}, "reviews": None,
}
SCORE_G = {"winner_index": 0, "win_margin": 4,
           "scores": {"product_0": {"overall": 64.0}, "product_1": {"overall": 60.0}}}
COMP_G = {
    "winner_index": 0, "winner_declaration": "Almarai Orange Juice 1000ml",
    "winner_reason": "Almarai Orange Juice 1000ml tastes fresher.",
    "key_tradeoff": "Nadec Orange Juice 1000ml is less sweet.",
}
LANCOME_U = {
    "brand": "", "name": LANCOME_NAME, "full_name": LANCOME_NAME, "category": "fragrances",
    "price": None, "rating": None, "review_count": None, "specs": {"concentration": "EDP"},
    "pros_cons": _pc(["Rose-led floral heart"], []), "fact_check": {}, "reviews": None,
}
COMP_L = {
    "winner_index": 1, "winner_declaration": "Mubeen EDP 100ML",
    "winner_reason": "Mubeen EDP 100ML lasts longer on skin.", "key_tradeoff": "It has a richer floral heart.",
}
AMBER_U = {
    "brand": "", "name": "Amber Oud Gold Edition", "full_name": "Amber Oud Gold Edition", "category": "fragrances",
    "price": None, "rating": None, "review_count": None, "specs": {"concentration": "EDP"},
    "pros_cons": _pc(["Golden amber opening"], []), "fact_check": {}, "reviews": None,
}
KHAMRAH = {
    "brand": "Lattafa", "name": "Lattafa Khamrah", "full_name": "Lattafa Khamrah", "category": "fragrances",
    "price": None, "image_url": IMG + "khamrah.jpg", "rating": 4.5, "review_count": 800,
    "specs": {"concentration": "EDP"}, "pros_cons": _pc(["Warm amber and dates in the dry-down"], []),
    "fact_check": {}, "reviews": None,
}
COMP_K = {
    "winner_index": 1, "winner_declaration": "Lattafa Khamrah",
    "winner_reason": "Lattafa Khamrah has a warmer dry-down.", "key_tradeoff": "The other side opens brighter.",
}
MODEL_LONGEVITY = {"longevity": "8-10 hours", "_field_confidence": {"longevity": "training_data"}}
G_A = {
    "brand": "", "name": "Imagination men", "full_name": "Imagination men", "category": "fragrances",
    "price": None, "image_url": IMG + "imagination.jpg", "rating": None, "review_count": None,
    "specs": MODEL_LONGEVITY, "pros_cons": _pc([], []), "fact_check": {}, "reviews": None,
}
G_B = {
    "brand": "Creed", "name": "Creed Aventus", "full_name": "Creed Aventus", "category": "fragrances",
    "price": None, "image_url": IMG + "aventus.jpg", "rating": None, "review_count": None,
    "specs": MODEL_LONGEVITY, "pros_cons": _pc([], []), "fact_check": {}, "reviews": None,
}
SCORE_G3 = {
    "winner_index": 1, "win_margin": 4,
    "scores": {"product_0": {"overall": 60.0, "missing_data": [], "breakdown": {"longevity_score": 70.0}},
               "product_1": {"overall": 66.0, "missing_data": [], "breakdown": {"longevity_score": 74.0}}},
}
COMP_G3 = {
    "winner_index": 1, "winner_declaration": "Creed Aventus",
    "winner_reason": "Creed Aventus lasts a little longer.", "key_tradeoff": "",
}


def mk(base, pros=None, cons=None, drop=(), **over):
    """A fresh deep copy of a product / scoring / comparison fixture with overrides; `drop`
    removes keys; pros / cons replace the pros_cons lists."""
    out = copy.deepcopy(base)
    for name in drop:
        out.pop(name, None)
    for name, value in over.items():
        out[name] = copy.deepcopy(value)
    if pros is not None:
        out["pros_cons"]["pros"] = list(pros)
    if cons is not None:
        out["pros_cons"]["cons"] = list(cons)
    return out


def build(p0, p1, score, comp, category="fragrances", product_categories=None):
    """The house call shape (tests/test_response_builder_price_pending.py) with the case's
    category; every argument is a fresh copy made by the caller."""
    return rb.build_comparison_response(
        query="A vs B", product_data=[p0, p1], scoring_result=score, comparison=comp,
        region="bahrain", category_used=category, api_calls=0, elapsed_seconds=0.0,
        total_cost=0.0, gpt_calls=0, serper_calls=0, from_cache=False, verdict_validation={},
        product_categories=product_categories,
    )


def case_b(**comp_over):
    return build(mk(IMAG), mk(AVENTUS), mk(SCORE_A), mk(COMP_A, **comp_over))


def case_t3(**comp_over):
    return build(mk(MAHEEP), mk(MUBEEN), mk(SCORE_T), mk(COMP_T, **comp_over))


def case_w2(**comp_over):
    return build(mk(EROS), mk(AVENTUS_W), mk(SCORE_W), mk(COMP_W, **comp_over))


# ------------------------------------------------------------------ body readers (never raise)
def _ov(body):
    return body.get("overview") or {}


def _ovp(body, i):
    products = _ov(body).get("products") or []
    return products[i] if len(products) > i and isinstance(products[i], dict) else {}


def _is_shown(view):
    if not isinstance(view, dict) or view.get("unavailable") is True:
        return False
    amount = view.get("amount")
    return (isinstance(amount, (int, float)) and not isinstance(amount, bool)
            and math.isfinite(amount) and amount > 0)


def shown(body):
    return [_is_shown(_ovp(body, 0).get("price")), _is_shown(_ovp(body, 1).get("price"))]


def reasons(body):
    return [(_ov(body).get("winner") or {}).get("reason"), (body.get("comparison") or {}).get("winner_reason"),
            body.get("recommendation")]


def tradeoffs(body):
    return [(_ov(body).get("winner") or {}).get("key_tradeoff"), (body.get("comparison") or {}).get("key_tradeoff")]


def pros(body, i):
    return _ovp(body, i).get("pros")


def cons(body, i):
    return _ovp(body, i).get("cons")


def vcs(body):
    return [_ovp(body, 0).get("value_context"), _ovp(body, 1).get("value_context")]


def best_fors(body):
    return [_ovp(body, 0).get("best_for"), _ovp(body, 1).get("best_for")]


def advs(body):
    products = (body.get("specs") or {}).get("products") or []
    return [(products[i] or {}).get("spec_advantages") if len(products) > i else None for i in (0, 1)]


def similar(body):
    return ((body.get("specs") or {}).get("specs_comparison") or {}).get("similar")


def insights(body):
    return (body.get("personalization") or {}).get("personalized_insights")


def basis(body):
    return (body.get("comparison") or {}).get("independent_winner_basis")


def dims_of(body):
    return (body.get("scoring_v2") or {}).get("dimensions") or []


def verdict(body):
    return (body.get("scoring_v2") or {}).get("factual_verdict")


def evidence(body):
    return (body.get("scoring_v2") or {}).get("winner_evidence")


def noncore(dims):
    """{key: (caption_key, winner)} of the non-core dims."""
    return {d.get("key"): (d.get("caption_key"), d.get("winner")) for d in dims
            if isinstance(d, dict) and not d.get("is_core")}


def dim(dims, key):
    for d in dims or []:
        if isinstance(d, dict) and d.get("key") == key:
            return d
    return None


def dim_tuple(d):
    """(score_a, score_b, winner, delta_text, caption_key) of one dim; None when absent."""
    if not isinstance(d, dict):
        return None
    return (d.get("score_a"), d.get("score_b"), d.get("winner"), d.get("delta_text"), d.get("caption_key"))


def records(caplog, level, prefix):
    """The formatted messages of the captured records at `level` that start with `prefix`."""
    out = []
    for record in caplog.records:
        if record.levelno != level:
            continue
        try:
            message = record.getMessage()
        except Exception:  # noqa: BLE001 - a foreign record that cannot format is not ours
            continue
        if message.startswith(prefix):
            out.append(message)
    return out


def why(row, observed, expected):
    keys = sorted(k for k in set(observed) | set(expected) if observed.get(k) != expected.get(k))
    return "%s: differs on %s" % (row, keys)


class _Raiser:
    """A stand-in pattern whose .search raises (the fault rows)."""

    def search(self, *args, **kwargs):
        raise RuntimeError("injected fault")


def _raise_step(*args, **kwargs):
    raise RuntimeError("injected fault")


def gate_view(body):
    md = body.get("metadata") or {}
    refusal = rg.result_gate_refusal(body)
    return {
        "data_coverage": md.get("data_coverage"),
        "data_coverage_literal": md.get("data_coverage_literal"),
        "result_status": md.get("result_status"),
        "pros_cons": (md.get("section_status") or {}).get("pros_cons"),
        "winner_index": md.get("winner_index", "absent"),
        "refusal": refusal.get("reason") if isinstance(refusal, dict) else None,
    }


GATE_ON = {STATUS_META: "true", RESULT_GATE: "true"}
CATS = ["fragrances", "fragrances"]

# ------------------------------------------------------------------ the OFF inputs (P-OFF, fill_digests.py)


def _off_sv_a1():
    return case_b()


def _sv_a5_body():
    return build(
        mk(IMAG, pros=["Is a bargain for the scent", "Elegant soapy citrus character"]),
        mk(AVENTUS, cons=["Premium price questioned relative to alternatives",
                          "Price shown is for a 100ml bottle while the spec lists 50ml",
                          "Costs far more than Imagination men."]),
        mk(SCORE_A, winner_evidence=[
            "Creed Aventus has a confirmed Bahrain price while the other relies on an indicative figure",
            "Creed Aventus draws stronger reviewer ratings"]),
        mk(COMP_A,
           value_context={"product_0": "A budget alternative to Creed Aventus.",
                          "product_1": "Premium price matches its heritage."},
           best_for={"product_0": "Shoppers who want to save money on a daily scent.", "product_1": "Collectors."},
           specs_comparison={"product_0_advantages": ["Lower cost per wear", "Brighter citrus opening"],
                             "product_1_advantages": ["Longer longevity"], "similar": ["Both are EDP"]},
           personalized_insights=[
               {"focus_area": "budget", "product_index": 0, "insight": "Fits buyers on a tight budget."},
               {"focus_area": "longevity", "product_index": 1, "insight": "Lasts through a work day."}]),
    )


def _off_sv_t1():
    return case_t3()


def _off_sv_t2():
    return build(mk(MAHEEP), mk(MUBEEN), mk(SCORE_T0), mk(COMP_T0))


def _off_sv_w1():
    return case_w2()


def _sv_w3_body():
    eros = mk(EROS, pros=["Priced at 25 BHD for 50ml", "A 100ml bottle at 25 BHD"])
    eros["price"]["size_ml"] = 50
    return build(eros, mk(AVENTUS_W), mk(SCORE_W), mk(COMP_W))


def _off_sv_b4_dims():
    return ss.build_dimensions_v2([mk(IMAG), mk(AVENTUS)], mk(SCORE_A), "fragrances")


def _off_sv_c4_rows():
    return rb._build_specs_rows([mk(IMAG), mk(AVENTUS)])


def _p_mix_all_body():
    eros = mk(EROS, pros=["Rated 4.6 across 12,000 reviews"], cons=[])
    eros["specs"].pop("volume", None)
    aventus = mk(AVENTUS_W)
    aventus["specs"].pop("volume", None)
    aventus["specs"]["sillage"] = "Moderate"
    comp = mk(COMP_W, winner_reason="Versace Eros EDP is the fresher everyday scent.")
    comp.pop("value_context", None)
    return build(eros, aventus, mk(SCORE_W), comp)


# key -> (builder, extra env applied with the switches deleted); fill_digests.py reads it.
OFF_INPUTS = {
    "sv_a1": (_off_sv_a1, {}),
    "sv_a5": (_sv_a5_body, {}),
    "sv_t1": (_off_sv_t1, {}),
    "sv_t2": (_off_sv_t2, {}),
    "sv_w1": (_off_sv_w1, {}),
    "sv_w3": (_sv_w3_body, {}),
    "sv_b4_dims": (_off_sv_b4_dims, {}),
    "sv_c4_rows": (_off_sv_c4_rows, {}),
    "sv_w1_wire": (_off_sv_w1, {PRICE_NOT_LOST: "true"}),
    "p_mix_all": (_p_mix_all_body, {}),
}
P_OFF_IDS = ("sv_a1", "sv_a5", "sv_t1", "sv_t2", "sv_w1", "sv_w3", "sv_b4_dims", "sv_c4_rows", "sv_w1_wire")

# ------------------------------------------------------------------ parametrized row data
SV_A4_ROWS = (
    ("sv_a4_01", "It also costs less than Creed Aventus."),
    ("sv_a4_02", "Creed Aventus lasts longer and is better value than Imagination men."),
    ("sv_a4_03", "Imagination men is the better value pick here."),
    ("sv_a4_04", "Imagination men costs less for daily wear."),
    ("sv_a4_05", "Imagination men comes at a lower cost."),
    ("sv_a4_06", "Imagination men asks for less money."),
    ("sv_a4_07", "Imagination men is a bargain."),
    ("sv_a4_08", "Imagination men is pocket-friendly."),
    ("sv_a4_09", "Costs far more than Imagination men."),
    ("sv_a4_10", "Imagination men stays lighter on the wallet."),
    ("sv_a4_11", "A budget alternative to Creed Aventus."),
    ("sv_a4_12", "Delivers the Aventus vibe at a fraction of the cost."),
    ("sv_a4_13", "Worth the money for daily wear."),
    ("sv_a4_14", "Often discounted at Gulf retailers."),
    ("sv_a4_15", "A great deal for a designer scent."),
    ("sv_a4_16", "Saves you BHD 40 over Creed Aventus."),
    ("sv_a4_17", "Priced at 25 BHD for 50ml"),
    ("sv_a4_18", "Creed Aventus is a premium investment at BHD 166.73."),
    ("sv_a4_19", "Imagination men wins on value."),
    ("sv_a4_20", "Imagination men delivers the same vibe for less."),
    ("sv_a4_21", "Imagination men is a steal for the quality."),
    ("sv_a4_22", "A more economical daily scent."),
    ("sv_a4_23", "Creed Aventus is costlier for a similar profile."),
    ("sv_a4_24", "Imagination men won't break the bank."),
    ("sv_a4_25", "An entry-level alternative to Creed Aventus."),
    ("sv_a4_26", "Imagination men is easier on the pocket."),
    ("sv_a4_27", "Imagination men is the smarter buy."),
    ("sv_a4_28", "Creed Aventus is dearer."),
    ("sv_a4_29", "Imagination men offers more bang for the buck."),
    ("sv_a4_30", "Imagination men is the more cost-effective choice."),
    ("sv_a4_31", "Imagination men is real value-for-money."),
    ("sv_a4_32", "Pharmacy pricing for a designer-grade scent."),
    ("sv_a4_33", "Its lower outlay makes a blind buy less risky."),
    ("sv_a4_34", "Creed Aventus holds its resale value better."),
    ("sv_a4_35", "Retails for less than Creed Aventus in most GCC stores."),
    ("sv_a4_36", "Hard to justify at full retail."),
    ("sv_a4_37", "Outlet stores sell it well below list."),
    ("sv_a4_38", "You pay extra mostly for the Creed name."),
    ("sv_a4_39", "Flagship quality without paying niche money."),
    ("sv_a4_40", "Often on sale in Bahrain malls."),
    ("sv_a4_41", "Often on offer at Bahrain perfumeries."),
    ("sv_a4_42", "Often part of supermarket promotions in Bahrain."),
    ("sv_a4_43", "Creed Aventus commands a premium over Imagination men."),
    ("sv_a4_44", "Worth the small premium for its freshness."),
    ("sv_a4_45", "More sprays per dinar than Creed Aventus."),
    ("sv_a4_46", "Worth every fils for its projection."),
    ("sv_a4_47", "Savings of about BHD 20 against Creed Aventus."),
    ("sv_a4_48", "Comes in under 40 BHD at most Bahrain perfumeries."),
    ("sv_a4_49", "Only BD 12 at Gulf retailers."),
    ("sv_a4_50", "Around SAR 150 in Saudi stores."),
    ("sv_a4_51", "Costs about $45 online."),
    ("sv_a4_52", "Gives a lot of performance per wear at a low cost per spray."),
    ("sv_a4_53", "Imagination men undercuts Creed Aventus by a wide margin."),
    ("sv_a4_54", "A thrifty choice for daily wear."),
    ("sv_a4_55", "Often marked down during summer sales."),
    ("sv_a4_56", "The Creed sells for more at most Gulf stores."),
    ("sv_a4_57", "Usually stocked in multi-pack deals."),
    ("sv_a4_58", "Creed Aventus asks a lot for 100ml."),
    ("sv_a4_59", "Designer polish for mid-range money."),
    ("sv_a4_60", "Trade-in offers lower the effective cost."),
    ("sv_a4_61", "A sensible buy for a first designer scent."),
    ("sv_a4_62", "A wallet-kind pick for beginners."),
    ("sv_a4_63", "Steep for such a small bottle."),
    ("sv_a4_64", "You spend less for a similar trail."),
    ("sv_a4_65", "Imagination men offers a brighter, more versatile citrus profile with strong projection "
                 "and lower retail prices."),
    ("sv_a4_66", "The priciest option in this comparison."),
    ("sv_a4_67", "Imagination men offers a brighter citrus profile and will cost you less."),
    ("sv_a4_68", "Imagination men offers a brighter citrus profile and is easier to afford."),
    ("sv_a4_69", "Costly for the size."),
)
P_A7_ROWS = (
    ("p_a7_01", "Slim wallet with RFID protection"),
    ("p_a7_02", "The Gucci wallet has more card slots."),
    ("p_a7_03", "MagSafe Wallet holds three cards"),
    ("p_a7_04", "A good deal more projection than the original."),
    ("p_a7_05", "A great deal longer on skin."),
    ("p_a7_06", "Lower SAR 0.98 W/kg than its rival"),
    ("p_a7_07", "Energy savings of 20% over the older model"),
    ("p_a7_08", "Budget Gourmet Classic Lasagna"),
    ("p_a7_09", "Fits a tighter battery budget"),
    ("p_a7_10", "The fast charging saves you time."),
    ("p_a7_11", "Inner pocket for your wallet and keys"),
    ("p_a7_12", "Plenty of performance on offer for a mid-size phone."),
    ("p_a7_13", "Widely available at retail in Bahrain."),
    ("p_a7_14", "Smells like money on a summer evening."),
    ("p_a7_15", "A great deal of projection in the opening."),
    ("p_a7_16", "Offers projection at the cost of longevity."),
    ("p_a7_17", "Premium bottle with a heavy magnetic cap."),
    ("p_a7_18", "Retailer customer rating of 4.5/5 on quality and value"),
    ("p_a7_19", "Steals the show in the Gulf heat."),
    ("p_a7_20", "Valued by collectors for its heritage."),
    ("p_a7_21", "Saves up to 30% energy compared with the older model."),
    ("p_a7_22", "You spend less time ironing thanks to the wrinkle-free weave."),
    ("p_a7_23", "Higher nutritional value per serving."),
    ("p_a7_24", "A great deal quieter than the older model."),
)
SV_T7_ROWS = (
    ("sv_t7_value_context", "value_context",
     {"product_0": "A larger bottle for the money.", "product_1": "Lasts longer than Maheep on skin."}),
    ("sv_t7_best_for", "best_for",
     {"product_0": "Lovers of rich florals.", "product_1": "Fans of Maheep who want more longevity."}),
    ("sv_t7_advantages", "specs_comparison",
     {"product_0_advantages": ["Full note pyramid"],
      "product_1_advantages": ["Outlasts Maheep by hours", "Confirmed shop listing"], "similar": ["Both are EDP"]}),
    ("sv_t7_insight", "personalized_insights",
     [{"focus_area": "character", "product_index": 0, "insight": "Rich florals for evenings."},
      {"focus_area": "longevity", "product_index": 1, "insight": "Outlasts Maheep in the heat."}]),
)
SV_W7_ROWS = (
    ("sv_w7_true", True),
    ("sv_w7_zero", 0),
    ("sv_w7_99999", 99999),
    ("sv_w7_str100", "100"),
)
SV_W9_ROWS = (
    ("sv_w9_priced_per", "Priced at 25 BHD per 50ml"),
    ("sv_w9_only_bhd_per", "Only BHD 25 per 50 ml bottle"),
    ("sv_w9_costs_per", "Costs 25 BHD per 50ml, far below the Creed"),
    ("sv_w9_value_per_oz", "Great value: 25 BHD per 1.7 oz"),
)
SV_W10_ROWS = (
    ("sv_w10_tradeoff", "tradeoff"),
    ("sv_w10_basis", "basis"),
    ("sv_w10_unindexed_insight", "unindexed_insight"),
    ("sv_w10_legacy_value_context", "legacy_value_context"),
    ("sv_w10_advantages", "advantages"),
    ("sv_w10_indexed_insight", "indexed_insight"),
)
SV_C2_ROWS = (
    ("sv_c2_size", "size", "100ml", "50ml", 1),
    ("sv_c2_volume_ml", "volume_ml", 100, 50, 0),
    ("sv_c2_size_ml", "size_ml", 100, 50, 0),
    ("sv_c2_vol_ml", "vol_ml", "30 ml", "50 ml", 1),
    ("sv_c2_vol_g", "vol_g", "3.5 g", "4 g", 1),
    ("sv_c2_volume_capital", "Volume", "100 ml", "50 ml", 0),
)
SV_C3_ROWS = (
    ("sv_c3_count", "count", "240", "120", 0),
    ("sv_c3_servings", "servings", 60, 30, 0),
    ("sv_c3_container_size", "container_size", "5 lb", "2 lb", 0),
    ("sv_c3_bags_count", "bags_count", 100, 20, 0),
    ("sv_c3_size_options", "size_options", "36-44", "38-46", 1),
    ("sv_c3_volume_na", "volume", "N/A", "100 ml", 1),
)
SV_P1_ROWS = (
    ("sv_p1_rt_price_claim_re", "rb", "_RT_PRICE_CLAIM_RE"),
    ("sv_p1_rt_sent_split", "rb", "_RT_SENT_SPLIT"),
    ("sv_p1_rt_size_re", "rb", "_RT_SIZE_RE"),
    ("sv_p1_dim_truth_range_re", "ss", "_DIM_TRUTH_RANGE_RE"),
)
P_G1_ROWS = (
    ("s1off_s2off_s3off", False, False, False),
    ("s1off_s2off_s3on", False, False, True),
    ("s1off_s2on_s3off", False, True, False),
    ("s1off_s2on_s3on", False, True, True),
    ("s1on_s2off_s3off", True, False, False),
    ("s1on_s2off_s3on", True, False, True),
    ("s1on_s2on_s3off", True, True, False),
    ("s1on_s2on_s3on", True, True, True),
)

# Expected sentences (existing server sentences, RB:1555-1566, :1325, :1281)
FALLBACK_AVENTUS = "Creed Aventus is the stronger overall pick."
FALLBACK_MUBEEN = "Mubeen EDP 100ML is the stronger overall pick."
FALLBACK_MAHEEP = "Maheep EDP 200ML is the stronger overall pick."
FALLBACK_RAWAH = "Rawah EDP 100ML is the stronger overall pick."
FALLBACK_EROS = "Versace Eros EDP is the stronger overall pick."
REASON_A = COMP_A["winner_reason"]
LIMITED = ("limited_data", None)


def _p(spec):
    return {"category": "fragrances", "specs": dict(spec)}


def _dscore(name, a, b, miss_a=(), miss_b=()):
    return {"scores": {"product_0": {"breakdown": {name: a}, "missing_data": list(miss_a)},
                       "product_1": {"breakdown": {name: b}, "missing_data": list(miss_b)}}}


def _verdict_products():
    return [{"name": "Imagination men", "price": None, "rating": None},
            {"name": "Creed Aventus", "price": {"amount": 166.73}, "rating": 4.4}]


def _b3_dims(winner_key=True):
    dims = [{"key": "presentation", "label": "Presentation", "score_a": 50, "score_b": 100, "winner": None},
            {"key": "character", "label": "Character", "score_a": 72.8, "score_b": 57.2, "winner": 0}]
    if not winner_key:
        for d in dims:
            d.pop("winner")
    return dims


# ======================================================================== S1
class TestResultTextTruth:
    """ENABLE_RESULT_TEXT_TRUTH: B-a, T3 and W2 (spec V3 2.1-2.3, 2.6, 5.2)."""

    # ------------------------------------------------------------ B-a
    def test_red_sv_a1_unpriced_tradeoff_claim_dropped(self, monkeypatch):
        switches(monkeypatch, text="true")
        body = case_b()
        observed = {"shown": shown(body), "tradeoff": tradeoffs(body), "reason": reasons(body),
                    "aventus_pros": pros(body, 1), "aventus_cons": cons(body, 1), "imag_pros": pros(body, 0)}
        expected = {"shown": [False, True], "tradeoff": ["", ""], "reason": [REASON_A] * 3,
                    "aventus_pros": AVENTUS["pros_cons"]["pros"], "aventus_cons": AVENTUS["pros_cons"]["cons"],
                    "imag_pros": ["Elegant soapy citrus character"]}
        assert observed == expected, why("SV-A1", observed, expected)

    def test_red_sv_a2_split_keeps_neighbour_sentence(self, monkeypatch):
        switches(monkeypatch, text="true")
        body = case_b(key_tradeoff="Imagination men has a brighter citrus profile. It also costs less than Creed Aventus.")
        observed = {"shown": shown(body), "tradeoff": tradeoffs(body)}
        expected = {"shown": [False, True], "tradeoff": ["Imagination men has a brighter citrus profile."] * 2}
        assert observed == expected, why("SV-A2", observed, expected)

    def test_red_sv_a3_reason_claim_falls_back(self, monkeypatch):
        switches(monkeypatch, text="true")
        body = case_b(winner_reason="Creed Aventus is cheaper and lasts longer.")
        observed = {"shown": shown(body), "reason": reasons(body)}
        expected = {"shown": [False, True], "reason": [FALLBACK_AVENTUS] * 3}
        assert observed == expected, why("SV-A3", observed, expected)

    @pytest.mark.parametrize("row", SV_A4_ROWS, ids=[r[0] for r in SV_A4_ROWS])
    def test_red_sv_a4_price_claim_phrases(self, monkeypatch, row):
        rid, phrase = row
        switches(monkeypatch, text="true")
        body = case_b(key_tradeoff=phrase)
        observed = {"shown": shown(body), "tradeoff": tradeoffs(body)[0]}
        expected = {"shown": [False, True], "tradeoff": ""}
        assert observed == expected, why("SV-A4 " + rid, observed, expected)

    def test_red_sv_a5_per_side_surfaces(self, monkeypatch):
        switches(monkeypatch, text="true")
        body = _sv_a5_body()
        observed = {"shown": shown(body), "vc": vcs(body), "best_for": best_fors(body), "adv": advs(body),
                    "similar": similar(body), "insights": insights(body), "imag_pros": pros(body, 0),
                    "aventus_cons": cons(body, 1), "evidence": evidence(body)}
        expected = {"shown": [False, True], "vc": ["", "Premium price matches its heritage."],
                    "best_for": ["", "Collectors."], "adv": [["Brighter citrus opening"], ["Longer longevity"]],
                    "similar": ["Both are EDP"],
                    "insights": [{"focus_area": "longevity", "product_index": 1,
                                  "insight": "Lasts through a work day."}],
                    "imag_pros": ["Elegant soapy citrus character"],
                    "aventus_cons": AVENTUS["pros_cons"]["cons"],
                    "evidence": ["Creed Aventus draws stronger reviewer ratings"]}
        assert observed == expected, why("SV-A5", observed, expected)

    def test_red_sv_a6_switch_idiom_per_build(self, monkeypatch):
        observed = {}
        for spelling in ON_SPELLINGS:
            switches(monkeypatch, text=spelling)
            observed[spelling] = tradeoffs(case_b())[0]
        expected = {s: (CASE_B_A if s == DELETED else "") for s in ON_SPELLINGS}
        assert observed == expected, why("SV-A6", observed, expected)

    def test_red_sv_a7_pair_level_units(self, monkeypatch):
        switches(monkeypatch, text="true")
        body = case_b(
            specs_comparison={"similar": ["Both are EDP", "Both sit in the same price band"]},
            value_context="Imagination men costs less than Creed Aventus.",
            personalized_insights=[{"focus_area": "budget", "insight": "Imagination men costs less for daily wear."}],
            independent_winner_basis="Imagination men costs less, with a similar citrus profile.")
        observed = {"shown": shown(body), "similar": similar(body), "vc": vcs(body), "insights": insights(body),
                    "basis": basis(body)}
        expected = {"shown": [False, True], "similar": ["Both are EDP"], "vc": ["", ""], "insights": [],
                    "basis": ""}
        assert observed == expected, why("SV-A7", observed, expected)

    def test_red_sv_a8_unpriced_value_context_empty(self, monkeypatch):
        switches(monkeypatch, text="true")
        body = case_b(value_context={"product_0": "A bright citrus scent for the Gulf summer.",
                                     "product_1": "Premium price matches its heritage."})
        observed = {"shown": shown(body), "vc": vcs(body)}
        expected = {"shown": [False, True], "vc": ["", "Premium price matches its heritage."]}
        assert observed == expected, why("SV-A8", observed, expected)

    def test_red_sv_a9_text_pass_fault_ships_off_body(self, monkeypatch, caplog):
        switches(monkeypatch, text="true")
        monkeypatch.setattr(rb, "_RT_PRICE_CLAIM_RE", _Raiser(), raising=False)
        caplog.set_level(logging.INFO)
        body = case_b()
        observed = {"body_digest": body_digest(body),
                    "warnings": records(caplog, logging.WARNING, "RESULT_TRUTH")}
        expected = {"body_digest": OFF_BODY_DIGESTS["sv_a1"], "warnings": ["RESULT_TRUTH skipped: RuntimeError"]}
        assert observed == expected, why("SV-A9", observed, expected)

    def test_red_sv_a10_non_text_units_skipped(self, monkeypatch):
        switches(monkeypatch, text="true")
        body = build(mk(IMAG, pros=[None, {"x": 1}, "Is a bargain for the scent"]), mk(AVENTUS), mk(SCORE_A),
                     mk(COMP_A, personalized_insights=["text", {"product_index": "0", "insight": 5}],
                        specs_comparison={"similar": [None, 3]}, value_context={"product_0": 5}))
        observed = {"shown": shown(body), "imag_pros": pros(body, 0)}
        expected = {"shown": [False, True], "imag_pros": [None, {"x": 1}]}
        assert observed == expected, why("SV-A10", observed, expected)

    def test_red_sv_a11_scoring_step_fault_ships_off_body(self, monkeypatch, caplog):
        switches(monkeypatch, text="true")
        monkeypatch.setattr(rb, "_rt_scoring_step", _raise_step, raising=False)
        caplog.set_level(logging.INFO)
        body = case_t3()
        observed = {"body_digest": body_digest(body),
                    "warnings": records(caplog, logging.WARNING, "RESULT_TRUTH")}
        expected = {"body_digest": OFF_BODY_DIGESTS["sv_t1"],
                    "warnings": ["RESULT_TRUTH scoring skipped: RuntimeError"]}
        assert observed == expected, why("SV-A11", observed, expected)

    def test_pin_p_a2_both_priced_kept(self, monkeypatch):
        switches(monkeypatch, text="true")
        tradeoff = "Creed Aventus costs far more than Versace Eros EDP."
        body = case_w2(key_tradeoff=tradeoff)
        observed = {"shown": shown(body), "tradeoff": tradeoffs(body)}
        expected = {"shown": [True, True], "tradeoff": [tradeoff, tradeoff]}
        assert observed == expected, why("P-A2", observed, expected)

    def test_pin_p_a3_priced_side_own_price_text_kept(self, monkeypatch):
        switches(monkeypatch, text="true")
        body = case_b()
        observed = {"shown": shown(body), "aventus_pros": pros(body, 1), "aventus_cons": cons(body, 1)}
        expected = {"shown": [False, True], "aventus_pros": AVENTUS["pros_cons"]["pros"],
                    "aventus_cons": AVENTUS["pros_cons"]["cons"]}
        assert observed == expected, why("P-A3", observed, expected)

    def test_pin_p_a4_no_price_word_kept(self, monkeypatch):
        switches(monkeypatch, text="true")
        tradeoff = "Imagination men offers a brighter citrus profile."
        body = case_b(key_tradeoff=tradeoff)
        observed = {"shown": shown(body), "tradeoff": tradeoffs(body)}
        expected = {"shown": [False, True], "tradeoff": [tradeoff, tradeoff]}
        assert observed == expected, why("P-A4", observed, expected)

    def test_pin_p_a5_malformed_units_ship_unchanged(self, monkeypatch):
        switches(monkeypatch, text="true")
        body = build(mk(IMAG, pros=[None, {"x": 1}, "Is a bargain for the scent"]), mk(AVENTUS), mk(SCORE_A),
                     mk(COMP_A, personalized_insights=["text", {"product_index": "0", "insight": 5}],
                        specs_comparison={"similar": [None, 3]}, value_context={"product_0": 5}))
        observed = {"success": body.get("success"), "insights": insights(body), "similar": similar(body),
                    "vc0": vcs(body)[0]}
        expected = {"success": True, "insights": ["text", {"product_index": "0", "insight": 5}],
                    "similar": [None, 3], "vc0": 5}
        assert observed == expected, why("P-A5", observed, expected)

    def test_pin_p_a6_fashion_wallet_kept(self, monkeypatch):
        switches(monkeypatch, text="true")
        body = build(mk(BELLROY), mk(RIDGE), mk(SCORE_F), mk(COMP_F), category="fashion")
        observed = {"shown": shown(body), "bellroy_pros": pros(body, 0), "tradeoff": tradeoffs(body)[0],
                    "reason": reasons(body)[0]}
        expected = {"shown": [False, True], "bellroy_pros": ["Slim wallet with RFID protection"],
                    "tradeoff": "The Bellroy wallet has a softer leather feel.",
                    "reason": "Ridge Aluminum Wallet holds more cards."}
        assert observed == expected, why("P-A6", observed, expected)

    @pytest.mark.parametrize("row", P_A7_ROWS, ids=[r[0] for r in P_A7_ROWS])
    def test_pin_p_a7_non_claims_kept(self, monkeypatch, row):
        rid, phrase = row
        switches(monkeypatch, text="true")
        body = case_b(key_tradeoff=phrase)
        observed = {"shown": shown(body), "tradeoff": tradeoffs(body)[0]}
        expected = {"shown": [False, True], "tradeoff": phrase}
        assert observed == expected, why("P-A7 " + rid, observed, expected)

    def test_pin_p_a8_dedup_form_masked(self, monkeypatch):
        switches(monkeypatch, text="true")
        body = build(mk(CHEAP_MONDAY), mk(LEVIS), mk(SCORE_F), mk(COMP_CM), category="fashion")
        observed = {"shown": shown(body), "tradeoff": tradeoffs(body)[0]}
        expected = {"shown": [False, True], "tradeoff": "Cheap Monday Tight Jeans fit closer through the thigh."}
        assert observed == expected, why("P-A8", observed, expected)

    def test_pin_p_a8b_brand_form_masked(self, monkeypatch):
        switches(monkeypatch, text="true")
        tradeoff = "The Cheap Monday pair fits closer through the thigh."
        body = build(mk(CHEAP_MONDAY), mk(LEVIS), mk(SCORE_F), mk(COMP_CM, key_tradeoff=tradeoff),
                     category="fashion")
        observed = {"shown": shown(body), "tradeoff": tradeoffs(body)[0]}
        expected = {"shown": [False, True], "tradeoff": tradeoff}
        assert observed == expected, why("P-A8b", observed, expected)

    def test_pin_p_a9_no_distinctive_token_kept(self, monkeypatch):
        switches(monkeypatch, text="true")
        own = ["Bahrain price confirmed at BHD 200", "Costs more than Creed Aventus"]
        body = build(mk(AV_P), mk(AV_C, pros=own), mk(SCORE_CC), mk(COMP_CC))
        observed = {"shown": shown(body), "cologne_pros": pros(body, 1)}
        expected = {"shown": [False, True], "cologne_pros": own}
        assert observed == expected, why("P-A9", observed, expected)

    # ------------------------------------------------------------ T3
    def test_red_sv_t1_unidentified_side_withheld(self, monkeypatch):
        switches(monkeypatch, text="true")
        body = case_t3()
        observed = {"shown": shown(body), "reason": reasons(body), "tradeoff": tradeoffs(body),
                    "maheep_pros": pros(body, 0), "maheep_cons": cons(body, 0),
                    "mubeen_pros": pros(body, 1), "mubeen_cons": cons(body, 1), "vc": vcs(body),
                    "best_for": best_fors(body), "adv": advs(body), "similar": similar(body),
                    "insights": insights(body), "dims": noncore(dims_of(body)), "verdict": verdict(body),
                    "evidence": evidence(body)}
        expected = {"shown": [False, True], "reason": [FALLBACK_MUBEEN] * 3, "tradeoff": ["", ""],
                    "maheep_pros": [], "maheep_cons": [], "mubeen_pros": ["Confirmed Bahrain shop price"],
                    "mubeen_cons": ["Few published notes"], "vc": ["", "A fair shop price."],
                    "best_for": ["", "Daily wear."], "adv": [[], ["Confirmed shop listing"]], "similar": [],
                    "insights": [{"focus_area": "longevity", "product_index": 1, "insight": "Easy daily wear."}],
                    "dims": {"character": LIMITED, "longevity": LIMITED},
                    "verdict": {"line1": "Mubeen EDP 100ML edges ahead on the overall picture.", "line2": ""},
                    "evidence": []}
        assert observed == expected, why("SV-T1", observed, expected)

    def test_red_sv_t2_unidentified_winner(self, monkeypatch):
        switches(monkeypatch, text="true")
        body = build(mk(MAHEEP), mk(MUBEEN), mk(SCORE_T0), mk(COMP_T0))
        observed = {"shown": shown(body), "reason": reasons(body), "tradeoff": tradeoffs(body),
                    "verdict": verdict(body), "mubeen_pros": pros(body, 1), "maheep_pros": pros(body, 0)}
        expected = {"shown": [False, True], "reason": [FALLBACK_MAHEEP] * 3, "tradeoff": ["", ""],
                    "verdict": {"line1": "Maheep EDP 200ML edges ahead on the overall picture.",
                                "line2": "Mubeen EDP 100ML stays in the conversation as a close alternative."},
                    "mubeen_pros": ["Confirmed Bahrain shop price"], "maheep_pros": []}
        assert observed == expected, why("SV-T2", observed, expected)

    def test_red_sv_t3_identified_side_naming_unidentified_dropped(self, monkeypatch):
        switches(monkeypatch, text="true")
        body = build(mk(MAHEEP), mk(MUBEEN, pros=["Confirmed Bahrain shop price", "Outlasts Maheep EDP 200ML by hours."]),
                     mk(SCORE_T), mk(COMP_T))
        observed = {"shown": shown(body), "mubeen_pros": pros(body, 1)}
        expected = {"shown": [False, True], "mubeen_pros": ["Confirmed Bahrain shop price"]}
        assert observed == expected, why("SV-T3", observed, expected)

    def test_red_sv_t4_both_sides_unidentified(self, monkeypatch):
        switches(monkeypatch, text="true")
        body = build(mk(MAHEEP), mk(RAWAH), mk(SCORE_U), mk(COMP_U))
        observed = {"shown": shown(body), "pros": [pros(body, 0), pros(body, 1)],
                    "cons": [cons(body, 0), cons(body, 1)], "vc": vcs(body), "reason": reasons(body),
                    "tradeoff": tradeoffs(body), "dims": noncore(dims_of(body)), "verdict": verdict(body),
                    "evidence": evidence(body)}
        expected = {"shown": [False, False], "pros": [[], []], "cons": [[], []], "vc": ["", ""],
                    "reason": [FALLBACK_RAWAH] * 3, "tradeoff": ["", ""],
                    "dims": {"character": LIMITED, "longevity": LIMITED},
                    "verdict": {"line1": "Rawah EDP 100ML edges ahead on the overall picture.", "line2": ""},
                    "evidence": []}
        assert observed == expected, why("SV-T4", observed, expected)

    def test_red_sv_t5_pair_level_units_emptied(self, monkeypatch):
        switches(monkeypatch, text="true")
        body = case_t3(value_context="Both are niche Gulf EDPs.",
                       personalized_insights=[{"focus_area": "general", "insight": "Both suit evening wear."}],
                       independent_winner_basis="Mubeen EDP 100ML has a confirmed listing.")
        observed = {"shown": shown(body), "vc": vcs(body), "insights": insights(body), "basis": basis(body)}
        expected = {"shown": [False, True], "vc": ["", ""], "insights": [], "basis": ""}
        assert observed == expected, why("SV-T5", observed, expected)

    def test_red_sv_t6_whitespace_image_is_no_picture(self, monkeypatch):
        switches(monkeypatch, text="true")
        body = build(mk(MAHEEP, image_url="   "), mk(MUBEEN), mk(SCORE_T), mk(COMP_T))
        observed = {"shown": shown(body), "maheep_pros": pros(body, 0), "tradeoff": tradeoffs(body)}
        expected = {"shown": [False, True], "maheep_pros": [], "tradeoff": ["", ""]}
        assert observed == expected, why("SV-T6", observed, expected)

    @pytest.mark.parametrize("row", SV_T7_ROWS, ids=[r[0] for r in SV_T7_ROWS])
    def test_red_sv_t7_name_rule_surfaces(self, monkeypatch, row):
        rid, field, value = row
        switches(monkeypatch, text="true")
        body = case_t3(**{field: value})
        observed = {"shown": shown(body)}
        expected = {"shown": [False, True]}
        if rid == "sv_t7_value_context":
            observed["vc"], expected["vc"] = vcs(body), ["", ""]
        elif rid == "sv_t7_best_for":
            observed["best_for"], expected["best_for"] = best_fors(body), ["", ""]
        elif rid == "sv_t7_advantages":
            observed["adv1"], expected["adv1"] = advs(body)[1], ["Confirmed shop listing"]
        else:
            observed["insights"], expected["insights"] = insights(body), []
        assert observed == expected, why("SV-T7 " + rid, observed, expected)

    def test_red_sv_t8_accent_folded_name(self, monkeypatch):
        switches(monkeypatch, text="true")
        body = build(mk(LANCOME_U), mk(MUBEEN, pros=["Confirmed Bahrain shop price", "Lasts longer than Lancome Idole."]),
                     mk(SCORE_T), mk(COMP_L))
        observed = {"shown": shown(body), "mubeen_pros": pros(body, 1)}
        expected = {"shown": [False, True], "mubeen_pros": ["Confirmed Bahrain shop price"]}
        assert observed == expected, why("SV-T8", observed, expected)

    def test_pin_p_t1_picture_side_keeps_text(self, monkeypatch):
        switches(monkeypatch, text="true")
        body = case_b()
        observed = {"imag_pros": pros(body, 0),
                    "captions": {k: v[0] for k, v in noncore(dims_of(body)).items() if k in ("character", "longevity")}}
        expected = {"imag_pros": ["Elegant soapy citrus character"],
                    "captions": {"character": None, "longevity": None}}
        assert observed == expected, why("P-T1", observed, expected)

    def test_pin_p_t2_real_rating_keeps_text(self, monkeypatch):
        switches(monkeypatch, text="true")
        body = build(mk(MAHEEP, drop=("rating_derived",), rating=4.1, review_count=30), mk(MUBEEN), mk(SCORE_T),
                     mk(COMP_T))
        observed = {"maheep_pros": pros(body, 0), "maheep_cons": cons(body, 0)}
        expected = {"maheep_pros": MAHEEP["pros_cons"]["pros"], "maheep_cons": MAHEEP["pros_cons"]["cons"]}
        assert observed == expected, why("P-T2", observed, expected)

    def test_pin_p_t3_picture_alone_identifies(self, monkeypatch):
        switches(monkeypatch, text="true")
        body = build(mk(MAHEEP),
                     mk(MUBEEN, pros=["Sweet amber dry-down"],
                        price={"amount": None, "currency": "BHD", "unavailable": True, "reason": "pending_genuine"}),
                     mk(SCORE_T), mk(COMP_T))
        observed = {"shown": shown(body), "mubeen_pros": pros(body, 1)}
        expected = {"shown": [False, False], "mubeen_pros": ["Sweet amber dry-down"]}
        assert observed == expected, why("P-T3", observed, expected)

    def test_pin_p_t4_no_distinctive_token_kept(self, monkeypatch):
        switches(monkeypatch, text="true")
        body = build(mk(AV_U), mk(AV_C), mk(SCORE_CC), mk(COMP_CC))
        observed = {"shown": shown(body), "cologne_pros": pros(body, 1)}
        expected = {"shown": [False, True], "cologne_pros": ["Outlasts Creed Aventus by hours.", "Fresh ginger opening"]}
        assert observed == expected, why("P-T4", observed, expected)

    def test_pin_p_t5_data_uri_is_a_picture(self, monkeypatch):
        switches(monkeypatch, text="true")
        body = build(mk(MAHEEP, image_url="data:image/png;base64,AAAA"), mk(MUBEEN), mk(SCORE_T), mk(COMP_T))
        observed = {"maheep_pros": pros(body, 0)}
        expected = {"maheep_pros": MAHEEP["pros_cons"]["pros"]}
        assert observed == expected, why("P-T5", observed, expected)

    def test_pin_p_t6_descriptor_words_not_distinctive(self, monkeypatch):
        switches(monkeypatch, text="true")
        body = build(mk(AMBER_U), mk(KHAMRAH), mk(SCORE_CC), mk(COMP_K))
        observed = {"shown": shown(body), "khamrah_pros": pros(body, 1)}
        expected = {"shown": [False, False], "khamrah_pros": ["Warm amber and dates in the dry-down"]}
        assert observed == expected, why("P-T6", observed, expected)

    # ------------------------------------------------------------ W2
    def test_red_sv_w1_eros_spec_size_pro_dropped(self, monkeypatch):
        switches(monkeypatch, text="true")
        body = case_w2()
        observed = {"shown": shown(body), "eros_pros": pros(body, 0), "eros_cons": cons(body, 0),
                    "reason": reasons(body), "tradeoff": tradeoffs(body), "vc0": vcs(body)[0]}
        expected = {"shown": [True, True], "eros_pros": ["Rated 4.6 across 12,000 reviews"],
                    "eros_cons": EROS["pros_cons"]["cons"], "reason": [FALLBACK_EROS] * 3,
                    "tradeoff": [COMP_W["key_tradeoff"]] * 2,
                    "vc0": "Strong value at 25 BHD for the 100 ml bottle."}
        assert observed == expected, why("SV-W1", observed, expected)

    def test_red_sv_w2_ounces_converted(self, monkeypatch):
        switches(monkeypatch, text="true")
        body = build(mk(EROS, pros=["Generous 3.4 oz bottle", "Travel-friendly 1.7 oz size"]), mk(AVENTUS_W),
                     mk(SCORE_W), mk(COMP_W))
        observed = {"shown": shown(body), "eros_pros": pros(body, 0)}
        expected = {"shown": [True, True], "eros_pros": ["Generous 3.4 oz bottle"]}
        assert observed == expected, why("SV-W2", observed, expected)

    def test_red_sv_w3_price_size_ml_read_first(self, monkeypatch):
        switches(monkeypatch, text="true")
        body = _sv_w3_body()
        observed = {"shown": shown(body), "eros_pros": pros(body, 0)}
        expected = {"shown": [True, True], "eros_pros": ["Priced at 25 BHD for 50ml"]}
        assert observed == expected, why("SV-W3", observed, expected)

    def test_red_sv_w4_fl_oz_not_split(self, monkeypatch):
        switches(monkeypatch, text="true")
        body = case_w2(value_context={"product_0": "Comes in a 1.7 fl. oz. bottle for the price.",
                                      "product_1": "A premium niche price."})
        observed = {"shown": shown(body), "vc0": vcs(body)[0]}
        expected = {"shown": [True, True], "vc0": ""}
        assert observed == expected, why("SV-W4", observed, expected)

    def test_red_sv_w5_best_for_and_similar(self, monkeypatch):
        switches(monkeypatch, text="true")
        body = case_w2(best_for={"product_0": "Buyers who want a 50ml travel bottle.", "product_1": "Collectors."},
                       specs_comparison={"similar": ["Both come in 50ml bottles"]})
        observed = {"shown": shown(body), "best_for": best_fors(body), "similar": similar(body)}
        expected = {"shown": [True, True], "best_for": ["", "Collectors."], "similar": []}
        assert observed == expected, why("SV-W5", observed, expected)

    def test_red_sv_w6_three_percent_tolerance(self, monkeypatch):
        switches(monkeypatch, text="true")
        body = build(mk(EROS, pros=["A 96 ml bottle", "A 97.5 ml bottle"]), mk(AVENTUS_W), mk(SCORE_W), mk(COMP_W))
        observed = {"shown": shown(body), "eros_pros": pros(body, 0)}
        expected = {"shown": [True, True], "eros_pros": ["A 97.5 ml bottle"]}
        assert observed == expected, why("SV-W6", observed, expected)

    @pytest.mark.parametrize("row", SV_W7_ROWS, ids=[r[0] for r in SV_W7_ROWS])
    def test_red_sv_w7_invalid_size_ml_ignored(self, monkeypatch, row):
        rid, bad = row
        switches(monkeypatch, text="true")
        eros = mk(EROS, pros=["Priced at 25 BHD for 50ml", "A 100ml bottle at 25 BHD"])
        eros["price"]["size"] = "50ml"
        eros["price"]["size_ml"] = bad
        body = build(eros, mk(AVENTUS_W), mk(SCORE_W), mk(COMP_W))
        observed = {"shown": shown(body), "eros_pros": pros(body, 0)}
        expected = {"shown": [True, True], "eros_pros": ["Priced at 25 BHD for 50ml"]}
        assert observed == expected, why("SV-W7 " + rid, observed, expected)

    def test_red_sv_w8_source_size_before_wire_view(self, monkeypatch):
        switches(monkeypatch, text="true", extra={PRICE_NOT_LOST: "true"})
        body = _sv_w3_body()
        price0 = _ovp(body, 0).get("price") or {}
        observed = {"shown": shown(body), "wire_size_ml": price0.get("size_ml"), "eros_pros": pros(body, 0)}
        expected = {"shown": [True, True], "wire_size_ml": 100, "eros_pros": ["Priced at 25 BHD for 50ml"]}
        assert observed == expected, why("SV-W8", observed, expected)

    @pytest.mark.parametrize("row", SV_W9_ROWS, ids=[r[0] for r in SV_W9_ROWS])
    def test_red_sv_w9_price_per_size_dropped(self, monkeypatch, row):
        rid, form = row
        switches(monkeypatch, text="true")
        body = build(mk(EROS, pros=[form, "Rated 4.6 across 12,000 reviews"]), mk(AVENTUS_W), mk(SCORE_W), mk(COMP_W))
        observed = {"shown": shown(body), "eros_pros": pros(body, 0)}
        expected = {"shown": [True, True], "eros_pros": ["Rated 4.6 across 12,000 reviews"]}
        assert observed == expected, why("SV-W9 " + rid, observed, expected)

    @pytest.mark.parametrize("row", SV_W10_ROWS, ids=[r[0] for r in SV_W10_ROWS])
    def test_red_sv_w10_pair_and_side_surfaces(self, monkeypatch, row):
        rid, surface = row
        switches(monkeypatch, text="true")
        observed, expected = {}, {"shown": [True, True]}
        if surface == "tradeoff":
            body = case_w2(key_tradeoff="Creed Aventus comes in a 50ml bottle.")
            observed["tradeoff"], expected["tradeoff"] = tradeoffs(body), ["", ""]
        elif surface == "basis":
            body = case_w2(independent_winner_basis="Versace Eros EDP is sold here as a 50ml bottle.")
            observed["basis"], expected["basis"] = basis(body), ""
        elif surface == "unindexed_insight":
            body = case_w2(personalized_insights=[{"focus_area": "general", "insight": "A 50ml bottle suits travel."}])
            observed["insights"], expected["insights"] = insights(body), []
        elif surface == "legacy_value_context":
            body = case_w2(value_context="Both prices are for 50ml bottles.")
            observed["vc"], expected["vc"] = vcs(body), ["", ""]
        elif surface == "advantages":
            body = case_w2(specs_comparison={"product_0_advantages": ["Comes in a 50ml bottle",
                                                                     "Longer-lasting citrus opening"]})
            observed["adv0"], expected["adv0"] = advs(body)[0], ["Longer-lasting citrus opening"]
        else:
            body = case_w2(personalized_insights=[{"focus_area": "value", "product_index": 0,
                                                   "insight": "The 50ml bottle is easy to carry."}])
            observed["insights"], expected["insights"] = insights(body), []
        observed["shown"] = shown(body)
        assert observed == expected, why("SV-W10 " + rid, observed, expected)

    def test_red_sv_w11_drop_only_never_rewrites(self, monkeypatch):
        switches(monkeypatch, text="true")
        in_pros = [CASE_W2, "Rated 4.6 across 12,000 reviews", "A 100ml bottle at 25 BHD"]
        in_tradeoff = "Creed Aventus lasts longer. Versace Eros EDP is sold as a 50ml bottle."
        in_vc0 = "Strong value at 25 BHD. Sold as a 50ml bottle."
        body = build(mk(EROS, pros=in_pros), mk(AVENTUS_W), mk(SCORE_W),
                     mk(COMP_W, winner_reason="Versace Eros EDP is the fresher everyday scent.",
                        key_tradeoff=in_tradeoff,
                        value_context={"product_0": in_vc0, "product_1": "A premium niche price."}))

        def sentences(text):
            out, start = [], 0
            for i, ch in enumerate(text or ""):
                if ch in ".!?" and i + 1 < len(text) and text[i + 1] == " ":
                    out.append(text[start:i + 1])
                    start = i + 2
            tail = (text or "")[start:]
            return out + ([tail] if tail else [])

        inputs = set(in_pros) | set(sentences(in_tradeoff)) | set(sentences(in_vc0))
        outputs = list(pros(body, 0) or [])
        for text in tradeoffs(body) + [vcs(body)[0]]:
            outputs += sentences(text if isinstance(text, str) else "")
        observed = {"shown": shown(body), "reason": reasons(body), "eros_pros": pros(body, 0),
                    "tradeoff": tradeoffs(body), "vc0": vcs(body)[0],
                    "rewritten": sorted(u for u in outputs if u not in inputs)}
        expected = {"shown": [True, True], "reason": ["Versace Eros EDP is the fresher everyday scent."] * 3,
                    "eros_pros": ["Rated 4.6 across 12,000 reviews", "A 100ml bottle at 25 BHD"],
                    "tradeoff": ["Creed Aventus lasts longer."] * 2, "vc0": "Strong value at 25 BHD.",
                    "rewritten": []}
        assert observed == expected, why("SV-W11", observed, expected)

    def test_pin_p_w1_unpriced_side_sizes_untouched(self, monkeypatch):
        switches(monkeypatch, text="true")
        body = build(mk(IMAG, pros=["Comes in a 100 ml bottle"]), mk(AVENTUS), mk(SCORE_A), mk(COMP_A))
        observed = {"shown": shown(body), "imag_pros": pros(body, 0)}
        expected = {"shown": [False, True], "imag_pros": ["Comes in a 100 ml bottle"]}
        assert observed == expected, why("P-W1", observed, expected)

    def test_pin_p_w2_unknown_size_kept(self, monkeypatch):
        switches(monkeypatch, text="true")
        eros = mk(EROS)
        eros["price"].pop("size", None)
        body = build(eros, mk(AVENTUS_W), mk(SCORE_W), mk(COMP_W))
        observed = {"shown": shown(body), "eros_pros": pros(body, 0)}
        expected = {"shown": [True, True], "eros_pros": EROS["pros_cons"]["pros"]}
        assert observed == expected, why("P-W2", observed, expected)

    def test_pin_p_w3_names_masked_before_sizes(self, monkeypatch):
        switches(monkeypatch, text="true")
        maheep = mk(MAHEEP, image_url=IMG + "maheep.jpg",
                    price={"amount": 29.9, "currency": "BHD", "source_method": "local_bhd",
                           "title": "Maheep EDP 200ML", "url": "https://store.bh/p/maheep", "size_ml": 100})
        tradeoff = "Maheep EDP 200ML lasts longer."
        body = build(maheep, mk(MUBEEN), mk(SCORE_T), mk(COMP_T, key_tradeoff=tradeoff))
        observed = {"shown": shown(body), "tradeoff": tradeoffs(body)}
        expected = {"shown": [True, True], "tradeoff": [tradeoff, tradeoff]}
        assert observed == expected, why("P-W3", observed, expected)

    def test_pin_p_w4_grocery_not_scanned(self, monkeypatch):
        switches(monkeypatch, text="true")
        body = build(mk(ALMARAI_J), mk(NADEC_J), mk(SCORE_G), mk(COMP_G), category="grocery")
        observed = {"shown": shown(body), "almarai_pros": pros(body, 0)}
        expected = {"shown": [True, True], "almarai_pros": ["Only 5g of sugar per 100ml", "Also sold in a 500ml bottle"]}
        assert observed == expected, why("P-W4", observed, expected)

    def test_pin_p_w5_per_spritz_is_no_bottle_size(self, monkeypatch):
        switches(monkeypatch, text="true")
        body = build(mk(EROS, pros=["Sprays about 0.1 ml per spritz"]), mk(AVENTUS_W), mk(SCORE_W), mk(COMP_W))
        observed = {"shown": shown(body), "eros_pros": pros(body, 0)}
        expected = {"shown": [True, True], "eros_pros": ["Sprays about 0.1 ml per spritz"]}
        assert observed == expected, why("P-W5", observed, expected)

    def test_pin_p_w5b_a_day_is_no_bottle_size(self, monkeypatch):
        switches(monkeypatch, text="true")
        body = build(mk(EROS, pros=["Uses about 1 ml a day"]), mk(AVENTUS_W), mk(SCORE_W), mk(COMP_W))
        observed = {"shown": shown(body), "eros_pros": pros(body, 0)}
        expected = {"shown": [True, True], "eros_pros": ["Uses about 1 ml a day"]}
        assert observed == expected, why("P-W5b", observed, expected)

    def test_pin_p_w7_thousands_separator(self, monkeypatch):
        switches(monkeypatch, text="true")
        eros = mk(EROS, pros=["A 1,000 ml refill bottle"])
        eros["price"]["size"] = "1000ml"
        body = build(eros, mk(AVENTUS_W), mk(SCORE_W), mk(COMP_W))
        observed = {"shown": shown(body), "eros_pros": pros(body, 0)}
        expected = {"shown": [True, True], "eros_pros": ["A 1,000 ml refill bottle"]}
        assert observed == expected, why("P-W7", observed, expected)


# ======================================================================== S2
class TestDimWinnerTruth:
    """ENABLE_DIM_WINNER_TRUTH: B-b server half (spec V3 2.4, 5.3)."""

    @staticmethod
    def _longevity(a, b, sa, sb):
        return dim_tuple(dim(ss.build_dimensions_v2([_p({"longevity": a}), _p({"longevity": b})],
                                                    _dscore("longevity_score", sa, sb), "fragrances"), "longevity"))

    @staticmethod
    def _projection(a, b, sa, sb):
        return dim_tuple(dim(ss.build_dimensions_v2([_p({"sillage": a} if a is not None else {}),
                                                     _p({"sillage": b} if b is not None else {})],
                                                    _dscore("projection_score", sa, sb), "fragrances"), "projection"))

    def test_red_sv_b1_equal_hours_tie(self, monkeypatch):
        switches(monkeypatch, dim="true")
        observed = {"longevity": self._longevity("8-10 hours", "8-10 hours", 72.8, 69.5)}
        expected = {"longevity": (71.2, 71.2, None, "8h vs 8h", None)}
        assert observed == expected, why("SV-B1", observed, expected)

    def test_red_sv_b1b_range_caption(self, monkeypatch):
        switches(monkeypatch, dim="true")
        observed = {"longevity": self._longevity("8-10 hours", "8 hours", 72.9, 69.5)}
        expected = {"longevity": (72.9, 69.5, 0, "8-10h vs 8h", None)}
        assert observed == expected, why("SV-B1b", observed, expected)

    def test_red_sv_b1c_both_ranges_caption(self, monkeypatch):
        switches(monkeypatch, dim="true")
        observed = {"longevity": self._longevity("8-10 hours", "8-12 hours", 69.5, 72.9)}
        expected = {"longevity": (69.5, 72.9, 1, "8-12h vs 8-10h", None)}
        assert observed == expected, why("SV-B1c", observed, expected)

    def test_red_sv_b1d_equal_low_ends_aligned(self, monkeypatch):
        switches(monkeypatch, dim="true")
        observed = {"longevity": self._longevity("8 hours", "8-10 hours", 72.9, 69.5)}
        expected = {"longevity": (69.5, 72.9, 1, "8-10h vs 8h", None)}
        assert observed == expected, why("SV-B1d", observed, expected)

    def test_red_sv_b1e_equal_high_ends_aligned(self, monkeypatch):
        switches(monkeypatch, dim="true")
        observed = {"longevity": self._longevity("6.5-10 hours", "7-10 hours", 74.0, 70.0)}
        expected = {"longevity": (70.0, 74.0, 1, "7h vs 6h", None)}
        assert observed == expected, why("SV-B1e", observed, expected)

    def test_red_sv_b1f_sub_hour_gap_aligned(self, monkeypatch):
        switches(monkeypatch, dim="true")
        observed = {"longevity": self._longevity("7.5 hours", "8 hours", 74.0, 70.0)}
        expected = {"longevity": (70.0, 74.0, 1, "8h vs 7h", None)}
        assert observed == expected, why("SV-B1f", observed, expected)

    def test_red_sv_b2_equal_sillage_tie(self, monkeypatch):
        switches(monkeypatch, dim="true")
        observed = {"projection": self._projection("Heavy", "Heavy", 84.0, 88.0)}
        expected = {"projection": (86.0, 86.0, None, "Heavy vs Heavy projection", None)}
        assert observed == expected, why("SV-B2", observed, expected)

    def test_red_sv_b3_verdict_skips_null_winner_top(self, monkeypatch):
        switches(monkeypatch, dim="true")
        observed = {"verdict": rb._build_factual_verdict(_verdict_products(), {}, 1, _b3_dims())}
        expected = {"verdict": {"line1": "Creed Aventus edges ahead on the overall picture.",
                                "line2": "Imagination men pulls ahead on Character."}}
        assert observed == expected, why("SV-B3", observed, expected)

    def test_red_sv_b3b_verdict_skips_null_winner_runner_up(self, monkeypatch):
        switches(monkeypatch, dim="true")
        dims = _b3_dims()
        dims[0]["score_a"], dims[0]["score_b"] = 100, 50
        observed = {"verdict": rb._build_factual_verdict(_verdict_products(), {}, 1, dims)}
        expected = {"verdict": {"line1": "Creed Aventus edges ahead on the overall picture.",
                                "line2": "Imagination men pulls ahead on Character."}}
        assert observed == expected, why("SV-B3b", observed, expected)

    def test_red_sv_b4_owner_case_dims_and_verdict(self, monkeypatch):
        switches(monkeypatch, dim="true")
        dims = ss.build_dimensions_v2([mk(IMAG), mk(AVENTUS)], mk(SCORE_A), "fragrances")
        scoring_v2 = rb._build_scoring_v2([mk(IMAG), mk(AVENTUS)], mk(SCORE_A), "fragrances", 1) or {}
        observed = {"dims": {d.get("key"): dim_tuple(d) for d in dims}, "verdict": scoring_v2.get("factual_verdict")}
        expected = {
            "dims": {
                "price": (75, 75, None, "Price data unavailable", "limited_data"),
                "reviews": (75, 75, None, "Limited review data", "limited_data"),
                "value": (75, 75, None, "Limited value data", "limited_data"),
                "character": (72.8, 57.2, 0, "More distinctive", None),
                "longevity": (71.2, 71.2, None, "8h vs 8h", None),
                "projection": (50.0, 88.0, None, "Heavy vs Heavy projection", "limited_data"),
                "versatility": (42.7, 51.4, 1, "More versatile", None),
                "presentation": (50.0, 100.0, None, "Better presented", "limited_data"),
            },
            "verdict": {"line1": "Creed Aventus leads on Versatility.",
                        "line2": "Imagination men pulls ahead on Character."},
        }
        assert observed == expected, why("SV-B4", observed, expected)

    def test_red_sv_b5_switch_idiom_per_call(self, monkeypatch):
        observed = {}
        for spelling in ON_SPELLINGS:
            switches(monkeypatch, dim=spelling)
            observed[spelling] = self._longevity("8-10 hours", "8-10 hours", 72.8, 69.5)
        tie, base = (71.2, 71.2, None, "8h vs 8h", None), (72.8, 69.5, 0, "8h vs 8h", None)
        expected = {s: (base if s == DELETED else tie) for s in ON_SPELLINGS}
        assert observed == expected, why("SV-B5", observed, expected)

    def test_red_sv_b6_dim_fault_leaves_dim(self, monkeypatch, caplog):
        switches(monkeypatch, dim="true")
        monkeypatch.setattr(ss, "_DIM_TRUTH_RANGE_RE", _Raiser(), raising=False)
        caplog.set_level(logging.INFO)
        observed = {"longevity": self._longevity("8-10 hours", "8-10 hours", 72.8, 69.5),
                    "warnings": records(caplog, logging.WARNING, "DIM_TRUTH")}
        expected = {"longevity": (72.8, 69.5, 0, "8h vs 8h", None),
                    "warnings": ["DIM_TRUTH dim skipped: RuntimeError"]}
        assert observed == expected, why("SV-B6", observed, expected)

    def test_pin_p_b2_unequal_hours_unchanged(self, monkeypatch):
        switches(monkeypatch, dim="true")
        observed = {"longevity": self._longevity("6-8 hours", "8-10 hours", 70.0, 74.0)}
        expected = {"longevity": (70.0, 74.0, 1, "8h vs 6h", None)}
        assert observed == expected, why("P-B2", observed, expected)

    def test_pin_p_b3_unequal_sillage_unchanged(self, monkeypatch):
        switches(monkeypatch, dim="true")
        observed = {"projection": self._projection("Heavy", "Moderate", 84.0, 88.0)}
        expected = {"projection": (84.0, 88.0, 1, "Heavy vs Moderate projection", None)}
        assert observed == expected, why("P-B3", observed, expected)

    def test_pin_p_b4_absent_winner_ranks_as_today(self, monkeypatch):
        switches(monkeypatch, dim="true")
        observed = {"verdict": rb._build_factual_verdict(_verdict_products(), {}, 1, _b3_dims(winner_key=False))}
        expected = {"verdict": {"line1": "Creed Aventus leads on Presentation.",
                                "line2": "Imagination men pulls ahead on Character."}}
        assert observed == expected, why("P-B4", observed, expected)

    def test_pin_p_b5_other_dims_and_core_unchanged(self, monkeypatch):
        switches(monkeypatch, dim="true")
        dims = ss.build_dimensions_v2([_p({"scent_family": "Woody"}), _p({"scent_family": "Woody"})],
                                      _dscore("character_score", 70.0, 74.0), "fragrances")
        observed = {"character": dim_tuple(dim(dims, "character")),
                    "core": {k: dim_tuple(dim(dims, k)) for k in ("price", "reviews", "value")}}
        expected = {"character": (70.0, 74.0, 1, "More distinctive", None),
                    "core": {"price": (75, 75, None, "Price data unavailable", "limited_data"),
                             "reviews": (75, 75, None, "Limited review data", "limited_data"),
                             "value": (75, 75, None, "Limited value data", "limited_data")}}
        assert observed == expected, why("P-B5", observed, expected)

    def test_pin_p_b6_no_sillage_unchanged(self, monkeypatch):
        switches(monkeypatch, dim="true")
        observed = {"projection": self._projection("Heavy", None, 84.0, 88.0)}
        expected = {"projection": (84.0, 88.0, 1, "Stronger projection", None)}
        assert observed == expected, why("P-B6", observed, expected)

    def test_pin_p_b7_no_hour_parse_unchanged(self, monkeypatch):
        switches(monkeypatch, dim="true")
        observed = {"longevity": self._longevity("unknown", "unknown", 70.0, 74.0)}
        expected = {"longevity": (70.0, 74.0, 1, "Longer-lasting", None)}
        assert observed == expected, why("P-B7", observed, expected)

    def test_pin_p_b8_non_text_fact_is_not_equal(self, monkeypatch):
        switches(monkeypatch, dim="true")
        on = self._projection({"a": 1}, "Heavy", 84.0, 88.0)
        switches(monkeypatch, dim=None)
        off = self._projection({"a": 1}, "Heavy", 84.0, 88.0)
        same = (84.0, 88.0, 1, "{'a': 1} vs Heavy projection", None)
        observed = {"on": on, "off": off}
        expected = {"on": same, "off": same}
        assert observed == expected, why("P-B8", observed, expected)


# ======================================================================== S3
class TestSpecSizeNoWinner:
    """ENABLE_SPEC_SIZE_NO_WINNER: B-c (spec V3 2.5, 5.4)."""

    def test_red_sv_c1_volume_no_winner(self, monkeypatch):
        switches(monkeypatch, size="true")
        observed = {"winner": rb._spec_row_winner("volume", "100 ml", "50 ml")}
        expected = {"winner": None}
        assert observed == expected, why("SV-C1", observed, expected)

    @pytest.mark.parametrize("row", SV_C2_ROWS, ids=[r[0] for r in SV_C2_ROWS])
    def test_red_sv_c2_size_fields_no_winner(self, monkeypatch, row):
        rid, field, v0, v1, _base = row
        switches(monkeypatch, size="true")
        observed = {"field": field, "winner": rb._spec_row_winner(field, v0, v1)}
        expected = {"field": field, "winner": None}
        assert observed == expected, why("SV-C2 " + rid, observed, expected)

    @pytest.mark.parametrize("row", SV_C3_ROWS, ids=[r[0] for r in SV_C3_ROWS])
    def test_red_sv_c3_count_fields_no_winner(self, monkeypatch, row):
        rid, field, v0, v1, _base = row
        switches(monkeypatch, size="true")
        observed = {"field": field, "winner": rb._spec_row_winner(field, v0, v1)}
        expected = {"field": field, "winner": None}
        assert observed == expected, why("SV-C3 " + rid, observed, expected)

    def test_red_sv_c4_owner_case_rows(self, monkeypatch):
        switches(monkeypatch, size="true")
        rows = rb._build_specs_rows([mk(IMAG), mk(AVENTUS)])
        observed = {r.get("field"): r.get("winner") for r in rows}
        expected = {"longevity": "tie", "sillage": "tie", "volume": None, "concentration": "tie"}
        assert observed == expected, why("SV-C4", observed, expected)

    def test_red_sv_c5_switch_idiom_per_call(self, monkeypatch):
        observed = {}
        for spelling in ON_SPELLINGS:
            switches(monkeypatch, size=spelling)
            observed[spelling] = rb._spec_row_winner("volume", "100 ml", "50 ml")
        expected = {s: (0 if s == DELETED else None) for s in ON_SPELLINGS}
        assert observed == expected, why("SV-C5", observed, expected)

    def test_pin_p_c1_off_keeps_base_values(self, monkeypatch):
        switches(monkeypatch)
        rows = (("sv_c1", "volume", "100 ml", "50 ml", 0),) + SV_C2_ROWS + SV_C3_ROWS
        observed = {r[0]: rb._spec_row_winner(r[1], r[2], r[3]) for r in rows}
        expected = {r[0]: r[4] for r in rows}
        assert observed == expected, why("P-C1", observed, expected)

    def test_pin_p_c2_other_fields_unchanged(self, monkeypatch):
        switches(monkeypatch, size="true")
        cases = (("weight", "187 g", "171 g", 1), ("storage", "256GB", "128GB", 0),
                 ("battery", "5000 mAh", "4500 mAh", 0), ("serving_size", "2 capsules", "1 capsule", 0),
                 ("concentration", "EDP", "EDP", "tie"))
        observed = {c[0]: rb._spec_row_winner(c[0], c[1], c[2]) for c in cases}
        expected = {c[0]: c[3] for c in cases}
        assert observed == expected, why("P-C2", observed, expected)


# ======================================================================== mixes, OFF identity, logs, patterns
class TestFlagMixAndOff:
    """OFF byte identity, the cross-switch mixes, the log lines and the pattern digests
    (spec V3 3, 5.5)."""

    @pytest.mark.parametrize("off_id", P_OFF_IDS, ids=list(P_OFF_IDS))
    def test_pin_p_off_off_spellings_byte_identical(self, monkeypatch, off_id):
        builder, extra = OFF_INPUTS[off_id]
        observed = {}
        for spelling in OFF_SPELLINGS:
            switches(monkeypatch, text=spelling, dim=spelling, size=spelling, extra=extra)
            observed[spelling] = body_digest(builder())
        expected = {s: OFF_BODY_DIGESTS[off_id] for s in OFF_SPELLINGS}
        assert observed == expected, why("P-OFF " + off_id, observed, expected)

    def test_pin_p_mix_p2_wire_view_decides_shown(self, monkeypatch):
        switches(monkeypatch, text="true", extra={PRICE_NOT_LOST: "true"})
        eros = mk(EROS, pros=["A 100ml bottle at 25 BHD"])
        eros["_p2_shown_price"] = copy.deepcopy(EROS["price"])
        eros["_p2_open"] = True
        eros["price"] = {"amount": None, "currency": "BHD", "unavailable": True, "reason": "size_mismatch"}
        tradeoff = "Versace Eros EDP costs far less than Creed Aventus."
        body = build(eros, mk(AVENTUS_W), mk(SCORE_W), mk(COMP_W, key_tradeoff=tradeoff))
        observed = {"shown": shown(body), "tradeoff": tradeoffs(body), "eros_pros": pros(body, 0)}
        expected = {"shown": [True, True], "tradeoff": [tradeoff, tradeoff], "eros_pros": ["A 100ml bottle at 25 BHD"]}
        assert observed == expected, why("P-MIX-P2", observed, expected)

    def test_pin_p_mix_all_no_trigger_byte_identical(self, monkeypatch):
        switches(monkeypatch, text="true", dim="true", size="true")
        observed = {"body_digest": body_digest(_p_mix_all_body())}
        expected = {"body_digest": OFF_BODY_DIGESTS["p_mix_all"]}
        assert observed == expected, why("P-MIX-ALL", observed, expected)

    def test_red_sv_l1_result_truth_line(self, monkeypatch, caplog):
        switches(monkeypatch, text="true")
        caplog.set_level(logging.INFO)
        case_b()
        observed = {"lines": records(caplog, logging.INFO, "RESULT_TRUTH")}
        expected = {"lines": ["RESULT_TRUTH price_claims=1 unidentified=none size_claims=0 name_claims=0 wiped=0"]}
        assert observed == expected, why("SV-L1", observed, expected)

    def test_red_sv_l2_dim_truth_line(self, monkeypatch, caplog):
        switches(monkeypatch, dim="true")
        caplog.set_level(logging.INFO)
        ss.build_dimensions_v2([mk(IMAG), mk(AVENTUS)], mk(SCORE_A), "fragrances")
        observed = {"lines": records(caplog, logging.INFO, "DIM_TRUTH")}
        expected = {"lines": ["DIM_TRUTH equalised=1 limited=2 aligned=0"]}
        assert observed == expected, why("SV-L2", observed, expected)

    def test_red_sv_l3_result_truth_line_counts_wipes(self, monkeypatch, caplog):
        switches(monkeypatch, text="true")
        caplog.set_level(logging.INFO)
        case_t3()
        observed = {"lines": records(caplog, logging.INFO, "RESULT_TRUTH")}
        expected = {"lines": ["RESULT_TRUTH price_claims=0 unidentified=0 size_claims=0 name_claims=0 wiped=9"]}
        assert observed == expected, why("SV-L3", observed, expected)

    @pytest.mark.parametrize("row", SV_P1_ROWS, ids=[r[0] for r in SV_P1_ROWS])
    def test_red_sv_p1_pattern_digests(self, row):
        rid, module_name, attr = row
        module = rb if module_name == "rb" else ss
        observed = {"attr": attr, "digest": pattern_digest(getattr(module, attr, None))}
        expected = {"attr": attr, "digest": PATTERN_DIGESTS[attr]}
        assert observed == expected, why("SV-P1 " + rid, observed, expected)


# ======================================================================== the result gate (the flag-mix walk)
class TestResultGateWalk:
    """ENABLE_RESULT_STATUS_METADATA / ENABLE_RESULT_GATE beside the three switches (spec V3
    3.2): where a body can turn into a refusal, under which switch, on which owner case."""

    def test_red_sv_g1_t3_lowers_coverage_keeps_status(self, monkeypatch):
        switches(monkeypatch, text="true", extra=GATE_ON)
        body = build(mk(MAHEEP), mk(MUBEEN), mk(SCORE_T), mk(COMP_T), product_categories=list(CATS))
        view = gate_view(body)
        observed = {k: view[k] for k in ("data_coverage", "data_coverage_literal", "result_status", "pros_cons",
                                         "refusal")}
        expected = {"data_coverage": 1, "data_coverage_literal": 1, "result_status": "supported_result",
                    "pros_cons": "partial", "refusal": None}
        assert observed == expected, why("SV-G1", observed, expected)

    def test_red_sv_g2_t3_without_shared_spec_row_refused(self, monkeypatch):
        switches(monkeypatch, text="true", extra=GATE_ON)
        body = build(mk(MAHEEP, specs={}), mk(MUBEEN), mk(SCORE_T), mk(COMP_T), product_categories=list(CATS))
        view = gate_view(body)
        observed = {k: view[k] for k in ("data_coverage", "result_status", "winner_index", "refusal")}
        expected = {"data_coverage": 0, "result_status": "partial_no_winner", "winner_index": None,
                    "refusal": "no_evidence"}
        assert observed == expected, why("SV-G2", observed, expected)

    def test_red_sv_g3_equalised_model_knowledge_dim_refused(self, monkeypatch):
        switches(monkeypatch, dim="true", extra=GATE_ON)
        body = build(mk(G_A), mk(G_B), mk(SCORE_G3), mk(COMP_G3), product_categories=list(CATS))
        view = gate_view(body)
        observed = {k: view[k] for k in ("data_coverage", "result_status", "refusal")}
        expected = {"data_coverage": 0, "result_status": "partial_no_winner", "refusal": "no_evidence"}
        assert observed == expected, why("SV-G3", observed, expected)

    @pytest.mark.parametrize("row", P_G1_ROWS, ids=[r[0] for r in P_G1_ROWS])
    def test_pin_p_g1_owner_cases_never_refused(self, monkeypatch, row):
        rid, text_on, dim_on, size_on = row
        switches(monkeypatch, text="true" if text_on else None, dim="true" if dim_on else None,
                 size="true" if size_on else None, extra=GATE_ON)
        bodies = {
            "case_b": build(mk(IMAG), mk(AVENTUS), mk(SCORE_A), mk(COMP_A), product_categories=list(CATS)),
            "case_t3": build(mk(MAHEEP), mk(MUBEEN), mk(SCORE_T), mk(COMP_T), product_categories=list(CATS)),
            "case_w2": build(mk(EROS), mk(AVENTUS_W), mk(SCORE_W), mk(COMP_W), product_categories=list(CATS)),
        }
        observed = {name: (gate_view(b)["result_status"], gate_view(b)["refusal"]) for name, b in bodies.items()}
        expected = {name: ("supported_result", None) for name in bodies}
        assert observed == expected, why("P-G1 " + rid, observed, expected)
