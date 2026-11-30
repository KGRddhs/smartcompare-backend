"""INC-RT1 RESULT-TRUTH, fix round one (FIX1): the failing rows of the round, then its pins.

The relay's one fix round on the two INC-RT1 adversaries, for the three switches (default OFF):
ENABLE_RESULT_TEXT_TRUTH, ENABLE_DIM_WINNER_TRUTH and ENABLE_SPEC_SIZE_NO_WINNER. The owner's
rows of the phone test of 22 Nov 2026 stay in tests/test_inc_rt1_result_truth.py; this file adds:
  M-A     the T3 name rule and B-a rule (c): a common English word, or a note, colour or
          edition word, of a product name names that side only inside a whole name form
          (narrow only: fewer units count as naming a side)
  M-B     the Gulf short codes KD, QR, SR, Dh and Dhs and the riyal, rial, dirham, dollar
          and euro words are a price claim only beside an amount; look-alike tokens are not
  M-C     a longevity fact in a non-canonical spelling (it holds a second number: "8h-10h",
          "between 8 and 10 hours") gets none of the S2 rules (i), (i-b) and (i-c): the dim
          ships as today; canonical spellings keep the INC-RT1 behaviour (narrow only)
  IDIOM   "at all costs", "the learning curve is steep" and a time investment are no claims
  RECALL  a few more price idioms are claims (bang for buck, for the same money, kinder on the
          wallet, half the cost, a better buy, worth every penny, ...)
  MINOR-1 S1 on equals S1 off where no rule fires, under the margin, single-confidence and
          honest-partial switches (the early scoring_v2 build has today's arguments)
  MINOR-5 the size reader reads a run of spaces in one way (no quadratic separator)
  MINOR-6 a B-a row that W2 cannot drop: a price claim at the priced 100 ml
  OFF     with the three switches off no INC-RT1 symbol is touched: byte-identical
Row classes: test_red_fix_* fail at the INC-RT1 head on an AssertionError only; test_pin_fix_*
pass at the head and after the fix. Each row ends in ONE assertion over a dict that also holds
its preconditions. Hermetic: no network, no database, no model call; an autouse fixture deletes
every ENABLE_* name and the other build-time names, then sets only the row's switches and
ENABLE_LISTING_MATCH_GUARD (on in production). Pure ASCII. A hermetic count is not the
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

# Every app module the build path imports lazily is imported here, at collection (as the INC-RT1
# RED file does), so no app module is first imported inside a row.
from app.services import response_builder as rb
from app.services import scoring_service as ss
from app.services import price_service as ps
from app.services import result_gate as _result_gate  # noqa: F401
from app.services import structured_comparison_service as _scs  # noqa: F401
from app.services import review_service as _review_service  # noqa: F401
from app.services import extraction_service as _extraction_service  # noqa: F401
from app.services import exchange_rate_service as _exchange_rate_service  # noqa: F401
from app.services import source_router as _source_router  # noqa: F401

# ------------------------------------------------------------------ switches and environment
SWITCH_TEXT = "ENABLE_RESULT_TEXT_TRUTH"
SWITCH_DIM = "ENABLE_DIM_WINNER_TRUTH"
SWITCH_SIZE = "ENABLE_SPEC_SIZE_NO_WINNER"
LISTING_GUARD = "ENABLE_LISTING_MATCH_GUARD"
MARGIN = "ENABLE_SINGLE_VERDICT_MARGIN"
SINGLE_CONF = "ENABLE_CONFIDENCE_SINGLE_COMPUTATION"
HONEST_PARTIAL = "ENABLE_HONEST_PARTIAL_SCORING"
SCRUBBED_NAMES = (
    "EVAL_CAPTURE_DEBUG", "DEBUG_STAGE_TIMINGS", "DISABLE_DIM_NORM_DAMPENING",
    "WINNER_DIM_GAP_TOLERANCE", "WINNER_PRICE_AUTHORITY_POINTS", "WINNER_VALUE_WEIGHT_SCALE",
    "WARMER_CONTEXT",
)
DELETED = "<deleted>"
OFF_SPELLINGS = (DELETED, "false", "0", "off", "no", "", "tru")


def scrub_env(mp):
    """Delete every ENABLE_* name and SCRUBBED_NAMES, set ENABLE_LISTING_MATCH_GUARD "true"
    (production), reset the process-cached diagnostic flag of the builder (the INC-RT1 RED
    file's own scrub)."""
    for name in list(os.environ):
        if name.startswith("ENABLE_") or name in SCRUBBED_NAMES:
            mp.delenv(name, raising=False)
    mp.setenv(LISTING_GUARD, "true")
    mp.setattr(rb, "_FACTUAL_VERDICT_DIAG_FLAG", None)


def set_env(mp, values):
    for name, value in values.items():
        if value is None or value == DELETED:
            mp.delenv(name, raising=False)
        else:
            mp.setenv(name, value)


def switches(mp, text=None, dim=None, size=None, extra=None):
    set_env(mp, {SWITCH_TEXT: text, SWITCH_DIM: dim, SWITCH_SIZE: size})
    if extra:
        set_env(mp, extra)


def bind_price_size_cap():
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


def _canon_default(obj):
    if isinstance(obj, (set, frozenset)):
        return sorted(str(x) for x in obj)
    return str(obj)


def body_digest(obj):
    """sha256 of the body minus `metadata` (the clock and process keys live there), or of a list."""
    if isinstance(obj, dict):
        obj = {k: v for k, v in obj.items() if k != "metadata"}
    text = json.dumps(obj, sort_keys=True, default=_canon_default, ensure_ascii=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ------------------------------------------------------------------ fixtures (copied from the INC-RT1 RED file)
IMG = "https://img.example/"
CASE_B_A = ("Imagination men offers a brighter, more versatile citrus profile with strong "
            "projection and a lower retail price point.")
CASE_T3 = ("Maheep EDP 200ML offers twice the volume and a richer floral-ambery-woody profile "
           "with a full note pyramid, which Mubeen does not document.")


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
MAHEEP = {
    "brand": "", "name": "Maheep EDP 200ML", "full_name": "Maheep EDP 200ML", "category": "fragrances",
    "price": {"amount": None, "currency": "BHD", "unavailable": True, "reason": "size_mismatch"},
    "rating": 3.9, "rating_derived": True, "review_count": None,
    "specs": {"scent_family": "Floral ambery woody", "notes_top": "Saffron, rose", "concentration": "EDP"},
    "pros_cons": _pc(["Rich floral-ambery-woody profile", "Full note pyramid"], ["Heavy for daytime wear"]),
    "fact_check": {}, "reviews": None,
}
MUBEEN = {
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
    "winner_evidence": [
        "Mubeen EDP 100ML has a confirmed Bahrain price while the other relies on an indicative figure"],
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
EROS = {
    "brand": "Versace", "name": "Versace Eros EDP", "full_name": "Versace Eros EDP", "category": "fragrances",
    "price": {"amount": 25.0, "currency": "BHD", "source_method": "woo_store_api",
              "title": "Versace Eros EDP", "url": "https://store.bh/p/versace", "size": "100ml"},
    "image_url": IMG + "eros.jpg", "rating": 4.6, "review_count": 12000,
    "specs": {"longevity": "6-8 hours", "sillage": "Heavy", "volume": "50 ml", "concentration": "EDP"},
    "pros_cons": _pc(["Rated 4.6 across 12,000 reviews"],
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
    "winner_reason": "Versace Eros EDP is the fresher everyday scent.",
    "key_tradeoff": "Creed Aventus offers a bolder, more distinctive signature character.",
}
NIKE_KD = {
    "brand": "Nike", "name": "Nike KD 16", "full_name": "Nike KD 16", "category": "fashion", "price": None,
    "image_url": IMG + "kd16.jpg", "rating": None, "review_count": None, "specs": {},
    "pros_cons": _pc(["Nike KD 16 grips dusty courts well"], []), "fact_check": {}, "reviews": None,
}
NIKE_LB = {
    "brand": "Nike", "name": "Nike LeBron 21", "full_name": "Nike LeBron 21", "category": "fashion",
    "price": {"amount": 58.0, "currency": "BHD", "source_method": "local_bhd",
              "title": "Nike LeBron 21", "url": "https://store.bh/p/lebron"},
    "image_url": IMG + "lebron.jpg", "rating": 4.5, "review_count": 900, "specs": {},
    "pros_cons": _pc(["Cushions hard landings"], []), "fact_check": {}, "reviews": None,
}
SCORE_F = {"winner_index": 1, "win_margin": 6,
           "scores": {"product_0": {"overall": 60.0}, "product_1": {"overall": 66.0}}}
COMP_KD = {
    "winner_index": 1, "winner_declaration": "Nike LeBron 21",
    "winner_reason": "Nike LeBron 21 cushions hard landings better.",
    "key_tradeoff": "Nike KD 16 has a wider base for stability.",
}


def mk(base, pros=None, cons=None, drop=(), **over):
    """A fresh deep copy of a fixture with overrides; `drop` removes keys."""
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


def build(p0, p1, score, comp, category="fragrances", **extra):
    """The house call shape with the case's category; every argument is a fresh copy."""
    return rb.build_comparison_response(
        query="A vs B", product_data=[p0, p1], scoring_result=score, comparison=comp,
        region="bahrain", category_used=category, api_calls=0, elapsed_seconds=0.0,
        total_cost=0.0, gpt_calls=0, serper_calls=0, from_cache=False, verdict_validation={}, **extra,
    )


def case_b(**comp_over):
    return build(mk(IMAG), mk(AVENTUS), mk(SCORE_A), mk(COMP_A, **comp_over))


def case_w2(**comp_over):
    return build(mk(EROS), mk(AVENTUS_W), mk(SCORE_W), mk(COMP_W, **comp_over))


def t3_case(u_brand, u_name, mubeen_pros):
    """MAHEEP renamed (no shown price, no picture, a derived rating: unidentified) vs MUBEEN."""
    unk = mk(MAHEEP, brand=u_brand, name=u_name, full_name=u_name)
    return build(unk, mk(MUBEEN, pros=mubeen_pros), mk(SCORE_T), mk(COMP_T))


def b_a_c_case(u_brand, u_name, aventus_pros, tradeoff):
    """IMAG renamed (no shown price, a picture: identified, unpriced) vs AVENTUS (priced)."""
    unp = mk(IMAG, brand=u_brand, name=u_name, full_name=u_name)
    return build(unp, mk(AVENTUS, pros=aventus_pros), mk(SCORE_A), mk(COMP_A, key_tradeoff=tradeoff))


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


def tradeoffs(body):
    return [(_ov(body).get("winner") or {}).get("key_tradeoff"), (body.get("comparison") or {}).get("key_tradeoff")]


def pros(body, i):
    return _ovp(body, i).get("pros")


def evidence(body):
    return (body.get("scoring_v2") or {}).get("winner_evidence")


def dim_tuple(d):
    if not isinstance(d, dict):
        return None
    return (d.get("score_a"), d.get("score_b"), d.get("winner"), d.get("delta_text"), d.get("caption_key"))


def longevity(a, b, sa, sb):
    """(score_a, score_b, winner, delta_text, caption_key) of the longevity dim of two facts."""
    dims = ss.build_dimensions_v2(
        [{"category": "fragrances", "specs": {"longevity": a}}, {"category": "fragrances", "specs": {"longevity": b}}],
        {"scores": {"product_0": {"breakdown": {"longevity_score": sa}, "missing_data": []},
                    "product_1": {"breakdown": {"longevity_score": sb}, "missing_data": []}}},
        "fragrances")
    for d in dims or []:
        if isinstance(d, dict) and d.get("key") == "longevity":
            return dim_tuple(d)
    return None


def records(caplog, level, prefix):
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


def claim_hits(items, pairs):
    """{id: True when the price-claim pattern matches the item with its pair's names masked}
    (the module's own masking forms and pattern, read at call time)."""
    out = {}
    masks = {}
    for iid, text, key in items:
        if key not in masks:
            pair = pairs.get(key) or ()
            masks[key] = rb._rt_mask_forms([{"brand": b, "name": n, "full_name": n} for b, n in pair])
        out[iid] = bool(rb._RT_PRICE_CLAIM_RE.search(rb._rt_mask(text, masks[key])))
    return out


class _Poison:
    """Any use raises: a call, an attribute, a membership test or a set operation."""

    def __getattr__(self, name):
        raise RuntimeError("an INC-RT1 symbol was touched with the switches off")

    def __call__(self, *args, **kwargs):
        raise RuntimeError("an INC-RT1 symbol was touched with the switches off")

    def __contains__(self, item):
        raise RuntimeError("an INC-RT1 symbol was touched with the switches off")

    def __iter__(self):
        raise RuntimeError("an INC-RT1 symbol was touched with the switches off")

    def __and__(self, other):
        raise RuntimeError("an INC-RT1 symbol was touched with the switches off")

    __rand__ = __or__ = __ror__ = __sub__ = __rsub__ = __and__


def poison_inc_rt1(mp):
    """Replace every INC-RT1 symbol of the two modules (the head's and FIX1's, found by name) with
    a poison; the three switch readers stay (they are read with the switches off)."""
    names = []
    for module, prefixes in ((rb, ("_rt_", "_RT_")), (ss, ("_dim_truth_", "_DIM_TRUTH_"))):
        for name in sorted(vars(module)):
            if name.startswith(prefixes):
                mp.setattr(module, name, _Poison(), raising=False)
                names.append(name)
    mp.setattr(rb, "_SPEC_SIZE_FIELDS", _Poison(), raising=False)
    return names


# ------------------------------------------------------------------ row data
# M-A: an unidentified (T3) side named with common, note or colour words; the identified side's
# own item uses one of those words about ITSELF (it is kept after FIX1; the head drops it).
MA_T3_ROWS = (
    ("fix_ma_good_girl", "Carolina Herrera", "Carolina Herrera Good Girl", "Good longevity in the Gulf heat"),
    ("fix_ma_stronger_with_you", "Emporio Armani", "Emporio Armani Stronger With You",
     "Gives you a clean metallic freshness"),
    ("fix_ma_the_one", "Dolce & Gabbana", "Dolce & Gabbana The One", "One of the longest-lasting in its class"),
    ("fix_ma_million", "Paco Rabanne", "Paco Rabanne 1 Million", "Sold over a million bottles"),
    ("fix_ma_legend", "Montblanc", "Montblanc Legend", "A modern legend in Gulf perfumery"),
    ("fix_ma_code", "Armani", "Armani Code", "A dress-code friendly scent"),
    ("fix_ma_cool_water", "Davidoff", "Davidoff Cool Water", "A cool, clean trail for the office"),
    ("fix_ma_colour_word", "", "Bad Boy Cobalt", "Not a bad choice for the office"),
    ("fix_ma_note_word", "Tom Ford", "Tom Ford Neroli Portofino", "Bright neroli and bergamot opening"),
)
# M-A pins: a unit that really names the unidentified side is still dropped (head and after).
MA_NAMED_ROWS = (
    ("fix_ma_full_name", "", "Good Girl Blush", "Outlasts Good Girl Blush by hours."),
    ("fix_ma_line_name", "Carolina Herrera", "Carolina Herrera Good Girl", "Sweeter than Good Girl in the dry-down."),
    ("fix_ma_brand_word", "Emporio Armani", "Emporio Armani Stronger With You", "Smells sweeter than the Armani."),
    ("fix_ma_line_word", "Kilian", "Kilian Angels' Share", "Richer than Angels' Share in the heat."),
)
# M-A fewer-only grid: names and units through the plan; a drop must be a hit of the head's rule.
GRID_NAMES = (
    ("", "Maheep EDP 200ML"), ("", "Good Girl Blush"), ("Carolina Herrera", "Carolina Herrera Good Girl"),
    ("Emporio Armani", "Emporio Armani Stronger With You"), ("Dolce & Gabbana", "Dolce & Gabbana The One"),
    ("Paco Rabanne", "Paco Rabanne 1 Million"), ("Montblanc", "Montblanc Legend"), ("Armani", "Armani Code"),
    ("Davidoff", "Davidoff Cool Water"), ("", "Bad Boy Cobalt"), ("Tom Ford", "Tom Ford Neroli Portofino"),
    ("Kilian", "Kilian Angels' Share"), ("", "Amber Oud Gold Edition"), ("Creed", "Creed Aventus"),
)
GRID_UNITS = tuple(r[3] for r in MA_T3_ROWS) + tuple(r[3] for r in MA_NAMED_ROWS) + (
    "Outlasts Maheep by hours.", "Confirmed Bahrain shop price", "Keeps you smelling fresh all day.",
    "A good all-rounder for the office.", "Love the smooth vanilla dry-down.", "Share-worthy compliments.",
    "Works for day and night.", "Smells close to Club de Nuit.", "Fresher than The One.",
    "Longer-lasting than the Montblanc.", "Costs more than Good Girl.", "A crowd-pleaser you can wear anywhere.",
)

# M-B: a Gulf short code or a currency word beside an amount (missed at the head).
MB_CLAIM_ROWS = (
    ("fix_mb_under_kd", "Hard to beat for under 20 KD."),
    ("fix_mb_kd_amount_priced_size", "KD 24.750 for the 100 ml."),
    ("fix_mb_amount_kd", "Only 45.900 KD at most Kuwait perfumeries."),
    ("fix_mb_qr_amount", "QR 120 at most Doha perfumeries."),
    ("fix_mb_amount_qr", "Around 150 QR in Doha."),
    ("fix_mb_sr_amount", "SR 89 in most Riyadh stores."),
    ("fix_mb_amount_sr", "Under 90 SR in Saudi stores."),
    ("fix_mb_dh_amount", "Dh 99 in most Dubai malls."),
    ("fix_mb_dhs_amount", "Dhs 120 at most Gulf retailers."),
    ("fix_mb_amount_dhs", "About 120 Dhs in the UAE."),
    ("fix_mb_amount_riyals", "Around 300 riyals in Saudi stores."),
    ("fix_mb_riyals_amount", "Riyals 300 at most Gulf stores."),
    ("fix_mb_amount_rials", "Around 25 rials in Muscat."),
    ("fix_mb_amount_dirhams", "Around 99 dirhams in Dubai."),
    ("fix_mb_dirhams_amount", "Dirhams 99 in most Dubai malls."),
    ("fix_mb_amount_dollars", "Around 29 dollars on most sites."),
    ("fix_mb_amount_euros", "Now 39 euros online."),
)
# M-B pins: look-alike tokens and the bare forms with no amount are no claim (head and after).
MB_LOOKALIKE_ROWS = (
    ("fix_mb_qr_code", "Scan the QR code on the box to check authenticity."),
    ("fix_mb_number_qr_codes", "Comes with 2 QR codes for authenticity checks."),
    ("fix_mb_qr_hyphen_word", "Shoppers in Doha and Riyadh see it as a QR-friendly pick."),
    ("fix_mb_sr_71", "Styled after the SR-71 Blackbird."),
    ("fix_mb_sr626sw", "Takes an SR626SW battery, which is easy to find."),
    ("fix_mb_sr44", "Runs on two SR44 batteries."),
    ("fix_mb_number_sr44", "Comes with 5 SR44 cells."),
    ("fix_mb_dh_in_word", "Supports SDHC 32 GB cards."),
    ("fix_mb_kd_in_word", "Runs KDE Plasma 6 out of the box."),
    ("fix_mb_dh_word_bare", "Made with Dhofar frankincense."),
    ("fix_mb_euro_6", "Meets the Euro 6 emissions standard."),
    ("fix_mb_euro_plugs", "Ships with 2 Euro plugs."),
    ("fix_mb_euro_pillow", "The Euro pillow shams match the duvet cover exactly."),
    ("fix_mb_dollar_name", "The Dollar Shave Club razor has five blades against the Gillette's four."),
    ("fix_mb_dirham_name", "Dirham by Ard Al Zaafaran is a dense, ambery oud."),
    ("fix_mb_bare_words", "Popular with shoppers who count in riyals and dirhams."),
    ("fix_mb_bare_kd", "Sold in Kuwait, where shoppers pay in KD."),
    ("fix_mb_bare_currency_words", "Euros and dollars are both accepted at the counter."),
    ("fix_mb_dollar_sign_word", "A dollar-sign motif on the cap."),
    ("fix_mb_sar_wkg", "Lower SAR 0.98 W/kg than its rival"),
    ("fix_mb_bluetooth_le", "Bluetooth LE Audio support improves battery life on both earbuds."),
    ("fix_mb_18k", "18K gold-plated clasp resists tarnish."),
    ("fix_mb_pounds_weight", "Weighs 2.5 pounds, so it is easy to carry between rooms."),
    ("fix_mb_bd_r", "Writes to BD-R discs as well as DVDs."),
)
# The second adversary's three wrong hits on idioms (the head drops them while a side is unpriced).
IDIOM_ROWS = (
    ("fix_idiom_at_all_costs", "Avoid it at all costs if you dislike powdery iris."),
    ("fix_idiom_time_investment", "Learning to dial in espresso takes a real time investment."),
    ("fix_idiom_learning_curve",
     "The learning curve is steep, so expect an investment of time before the shots taste right."),
)
# Price idioms the head misses (the second adversary's MINOR-2 forms that match no known non-claim).
RECALL_ROWS = (
    ("fix_recall_bang_for_buck", "Bang for buck, it is the stronger pick of the pair."),
    ("fix_recall_bang_for_buck_hyphen", "Bang-for-buck champion of the pair."),
    ("fix_recall_same_money", "You get double the volume for the same money."),
    ("fix_recall_same_spend", "Gets you twice the juice for the same spend."),
    ("fix_recall_kinder_on_wallet", "It is far kinder on the wallet."),
    ("fix_recall_kinder_to_wallet", "Kinder to your wallet for daily wear."),
    ("fix_recall_easier_on_budget", "Easier on the budget for daily wear."),
    ("fix_recall_half_the_cost", "Half the cost of the Creed for a similar trail."),
    ("fix_recall_for_far_less", "It delivers a similar trail for far less."),
    ("fix_recall_sells_for_considerably_less", "It sells for considerably less in most Gulf stores."),
    ("fix_recall_retails_well_below", "It retails well below the Creed."),
    ("fix_recall_better_buy", "The better buy for daily wear."),
    ("fix_recall_worth_every_penny", "Worth every penny for its projection."),
    ("fix_recall_steep_sticker", "The steep sticker is hard to ignore."),
    ("fix_recall_low_entry_point", "Its low entry point makes it an easy blind buy."),
    ("fix_recall_luxury_purchase", "A luxury purchase best saved for special occasions."),
    ("fix_recall_overspending", "A classic you can own without overspending."),
    ("fix_recall_household_budget", "A treat that will not strain the household budget."),
    ("fix_recall_buy_one_get_one", "Regularly part of buy-one-get-one offers."),
    ("fix_recall_brand_premium", "It charges a hefty brand premium."),
    ("fix_recall_extra_cash", "Worth the extra cash for the stronger trail."),
    ("fix_recall_asks_times_as_much", "It asks nearly seven times as much for a similar profile."),
    ("fix_recall_asks_more_for", "It asks more for a similar profile."),
    ("fix_recall_thriftier", "A thriftier choice for daily wear."),
    ("fix_recall_budget_friendlier", "The budget-friendlier option of the two."),
    ("fix_recall_smarter_purchase", "It is the smarter purchase."),
    ("fix_recall_fifth_of_the_spend", "A fifth of the spend for most of the scent."),
)
# Non-claims beside the new forms (written for this round; kept at the head and after).
NEAR_KEEP_ROWS = (
    ("fix_keep_charges_devices", "The fast charging charges more devices at once."),
    ("fix_keep_charges_fast", "It charges extra fast over USB-C."),
    ("fix_keep_asks_patience", "The opening asks more of your patience than the dry-down."),
    ("fix_keep_far_less_time", "It lasts for far less time on fabric than on skin."),
    ("fix_keep_goes_less_sweet", "The dry-down goes far less sweet after an hour."),
    ("fix_keep_buy_in", "A good buy-in for the ecosystem."),
    ("fix_keep_kind_to_skin", "Kind to sensitive skin."),
    ("fix_keep_easy_on_skin", "Easy on the skin, even after shaving."),
    ("fix_keep_twice_the_volume", "Twice the volume of the travel spray."),
    ("fix_keep_sticker_seal", "A sticker on the box seals the cap."),
    ("fix_keep_entry_point", "Not a bad entry point into niche perfumery."),
)
# M-C: a non-canonical longevity fact on one side; the dim ships as with the switch off.
TODAY_72 = (72.9, 69.5, 0, "8h vs 8h", None)
TODAY_69 = (69.5, 72.9, 1, "8h vs 8h", None)
MC_TODAY_ROWS = (
    ("fix_mc_unit_before_dash", "8h-10h", "8-10 hours", 72.9, 69.5, TODAY_72),
    ("fix_mc_unit_before_dash_caption", "8h-10h", "8-10 hours", 69.5, 72.9, TODAY_69),
    ("fix_mc_hrs_spaced_dash", "8 hrs - 10 hrs", "8-10 hours", 72.9, 69.5, TODAY_72),
    ("fix_mc_between_and", "between 8 and 10 hours", "8-10 hours", 72.9, 69.5, TODAY_72),
    ("fix_mc_hours_to_hours", "8 hours to 10 hours", "8-10 hours", 72.9, 69.5, TODAY_72),
    ("fix_mc_false_tie", "8h-10h", "8h-12h", 72.9, 69.5, TODAY_72),
    ("fix_mc_equal_non_canonical", "8h-10h", "8h-10h", 72.9, 69.5, TODAY_72),
    ("fix_mc_rating_slash", "8/10", "8 hours", 72.9, 69.5, TODAY_72),
    ("fix_mc_side_b_non_canonical", "8-10 hours", "8h-10h", 69.5, 72.9, TODAY_69),
)
# M-C pins: canonical spellings keep the INC-RT1 behaviour exactly (the head's values).
EN_DASH = chr(0x2013)
MC_CANONICAL_ROWS = (
    ("fix_mc_dash", "8-10 hours", "8 hours", 69.5, 72.9, (72.9, 69.5, 0, "8-10h vs 8h", None)),
    ("fix_mc_spaced_dash", "8 - 10 hours", "8 hours", 69.5, 72.9, (72.9, 69.5, 0, "8-10h vs 8h", None)),
    ("fix_mc_en_dash", "8" + EN_DASH + "10 hours", "8 hours", 69.5, 72.9, (72.9, 69.5, 0, "8-10h vs 8h", None)),
    ("fix_mc_to", "8 to 10 hours", "8 hours", 69.5, 72.9, (72.9, 69.5, 0, "8-10h vs 8h", None)),
    ("fix_mc_h_suffix", "8-10h", "8h", 69.5, 72.9, (72.9, 69.5, 0, "8-10h vs 8h", None)),
    ("fix_mc_plus", "8+ hours", "8 hours", 72.9, 69.5, (71.2, 71.2, None, "8h vs 8h", None)),
    ("fix_mc_phrase", "all day", "10 hours", 72.9, 69.5, (71.2, 71.2, None, "10h vs 10h", None)),
    ("fix_mc_equal_high_ends", "6.5-10 hours", "7-10 hours", 72.9, 69.5, (69.5, 72.9, 1, "7h vs 6h", None)),
    ("fix_mc_both_ranges", "8-10 hours", "8-12 hours", 72.9, 69.5, (69.5, 72.9, 1, "8-12h vs 8-10h", None)),
    ("fix_mc_up_to", "Up to 10 hours", "8-10 hours", 69.5, 72.9, (72.9, 69.5, 0, "10h vs 8h", None)),
)
# MINOR-5: the size reader's readings (the same at the head and after).
SIZE_TEXTS = (
    ("A 100ml bottle at 25 BHD", [100.0]), ("100 - ml", [100.0]), ("Generous 3.4 oz bottle", [100.5]),
    ("1.7 fl. oz. bottle", [50.3]), ("A 1,000 ml refill bottle", [1000.0]), ("Available in 50-100ml", [100.0]),
    ("1,5 ml", [1.5]), ("Uses about 1 ml a day", []), ("1" + " " * 40 + "ml", [1.0]), ("8 -  -ml", []),
)

# ------------------------------------------------------------------ the INC-RT1 keep and claim sets
# The non-claims of the INC-RT1 spec's probe sets (the writer's held-out and post sets, the
# reviewers' R1, H and T sets, the V1 development set) and of the second adversary's fresh set
# that the INC-RT1 head's price-claim pattern keeps (its 11 known wrong hits are stated limits or
# the IDIOM rows above, and are left out); and the known claims it matches that hold the words
# the three idiom narrowings touch. (id, text, pair key); each pair's names are masked as the
# plan masks them.
KEEP_SET_PAIRS = {
    'p00': (('Bellroy', 'Bellroy Slim Sleeve Wallet'), ('Ridge', 'Ridge Aluminum Wallet')),
    'p01': (('Gucci', 'Gucci GG Marmont Wallet'), ('Prada', 'Prada Saffiano Wallet')),
    'p02': (('Apple', 'MagSafe Wallet'), ('Spigen', 'Spigen Valentinus MagSafe Wallet')),
    'p03': (('Creed', 'Creed Aventus'), ('Armaf', 'Armaf Club de Nuit Intense Man')),
    'p04': (('Apple', 'iPhone 15'), ('Samsung', 'Galaxy S24')),
    'p05': (('LG', 'LG Dual Inverter Split AC 1.5 Ton'), ('Samsung', 'Samsung WindFree AC 1.5 Ton')),
    'p06': (('Budget Gourmet', 'Budget Gourmet Classic Lasagna'), ("Stouffer's", "Stouffer's Classic Lasagna")),
    'p07': (('Garmin', 'Garmin Forerunner 265'), ('Apple', 'Apple Watch Series 9')),
    'p08': (('Dior', 'Dior Sauvage EDT'), ('Chanel', 'Bleu de Chanel EDP')),
    'p09': (('Apple', 'iPhone 15 Pro'), ('Samsung', 'Galaxy S24 Ultra')),
    'p10': (('Coach', 'Coach Slim Billfold Wallet'), ('Tommy Hilfiger', 'Tommy Hilfiger Leather Bifold Wallet')),
    'p11': (('Almarai', 'Almarai Full Fat Fresh Milk 2L'), ('Nadec', 'Nadec Full Fat Fresh Milk 2L')),
    'p12': (('CeraVe', 'CeraVe Moisturising Cream 454g'),
            ('La Roche-Posay', 'La Roche-Posay Cicaplast Baume B5 100ml')),
    'p13': (('Yves Saint Laurent', 'Yves Saint Laurent Y EDP'), ('Armani', 'Armani Code EDT')),
    'p14': (('Google', 'Google Pixel 8 Pro'), ('OnePlus', 'OnePlus 12')),
    'p15': (('Ray-Ban', 'Ray-Ban Aviator Classic'), ('Oakley', 'Oakley Holbrook')),
    'p16': (("Kellogg's", "Kellogg's Corn Flakes 500g"), ('Nestle', 'Nestle Fitness Cereal 375g')),
    'p17': (('The Ordinary', 'The Ordinary Niacinamide 10% + Zinc 1% 30ml'),
            ("Paula's Choice", "Paula's Choice 10% Niacinamide Booster 20ml")),
    'p18': (('Lattafa', 'Lattafa Khamrah EDP'), ('Kilian', "Kilian Angels' Share EDP")),
    'p19': (('Sony', 'Sony WH-1000XM5'), ('Bose', 'Bose QuietComfort Ultra Headphones')),
    'p20': (('Nike', "Nike Air Force 1 '07"), ('Adidas', 'Adidas Samba OG')),
    'p21': (('Nutella', 'Nutella Hazelnut Spread 750g'), ('Lotus', 'Lotus Biscoff Spread 400g')),
    'p22': (('La Roche-Posay', 'La Roche-Posay Anthelios UVMune 400 SPF50+ 50ml'),
            ('Beauty of Joseon', 'Beauty of Joseon Relief Sun SPF50+ 50ml')),
    'p23': (('Brand A', 'Brand A Product One'), ('Brand B', 'Brand B Product Two')),
    'p24': (('', 'Imagination men'), ('Creed', 'Creed Aventus')),
    'none': (),
}
KEEP_SET_ROWS = (
    ('r1_000', 'Slim wallet with RFID protection', 'p00'),
    ('r1_001', 'The Gucci wallet has more card slots.', 'p01'),
    ('r1_002', 'MagSafe Wallet holds three cards', 'p02'),
    ('r1_003', 'A good deal more projection than the original.', 'p03'),
    ('r1_004', 'A great deal longer on skin.', 'p03'),
    ('r1_005', 'Lower SAR 0.98 W/kg than its rival', 'p04'),
    ('r1_006', 'Energy savings of 20% over the older model', 'p05'),
    ('r1_008', 'Budget Gourmet Classic Lasagna', 'p06'),
    ('r1_009', 'Fits a tighter battery budget', 'p07'),
    ('wk_000', 'Dior Sauvage EDT projects strongly for the first three hours.', 'p08'),
    ('wk_001', 'Bleu de Chanel EDP has a smoother, more refined dry-down.', 'p08'),
    ('wk_002', 'A versatile scent for the office and evenings out.', 'p08'),
    ('wk_003', 'Its ambroxan trail holds up well in Gulf heat.', 'p08'),
    ('wk_004', 'Premium glass bottle with a weighty magnetic cap', 'p08'),
    ('wk_005', 'Highly valued by collectors for its balanced blend', 'p08'),
    ('wk_006', 'Lasts about 8 hours on skin and longer on clothing', 'p08'),
    ('wk_007', 'Sillage settles to moderate after the first hour', 'p08'),
    ('wk_008', 'The peppery opening can feel sharp to some noses', 'p08'),
    ('wk_009', 'A safe blind buy for fans of fresh scents', 'p08'),
    ('wk_010', 'Gains longevity at the cost of a quieter opening.', 'p08'),
    ('wk_011', 'A great deal of compliments in warm weather', 'p08'),
    ('wk_012', 'Rated 4.5 by more than 3,000 reviewers', 'p08'),
    ('wk_013', 'Both are fresh aromatic fragrances for men', 'p08'),
    ('wk_014', 'Best for someone who wants one scent for every season.', 'p08'),
    ('wk_015', 'The EDP concentration wears closer to the skin.', 'p08'),
    ('wk_016', "Galaxy S24 Ultra's 5000 mAh battery lasts a full day of heavy use.", 'p09'),
    ('wk_017', 'The A17 Pro chip leads in sustained gaming performance.', 'p09'),
    ('wk_018', 'Head SAR of 0.98 W/kg is within international limits.', 'p09'),
    ('wk_019', 'Supports 45W wired charging', 'p09'),
    ('wk_020', 'Titanium frame keeps the weight to 187 g', 'p09'),
    ('wk_021', 'Seven years of OS and security updates', 'p09'),
    ('wk_022', 'The S Pen adds real value for note-takers.', 'p09'),
    ('wk_023', '120Hz LTPO display with 2600 nits peak brightness', 'p09'),
    ('wk_024', 'A premium titanium build that feels solid in hand', 'p09'),
    ('wk_025', 'Both phones are IP68 water and dust resistant', 'p09'),
    ('wk_026', 'The larger camera bump comes at the cost of pocketability.', 'p09'),
    ('wk_027', 'A great deal more zoom reach with the 5x telephoto lens.', 'p09'),
    ('wk_028', 'Charges to 50% in about 30 minutes', 'p09'),
    ('wk_029', 'Ideal for buyers who shoot a lot of zoomed photos.', 'p09'),
    ('wk_030', 'USB-C port supports 10Gbps transfers on the Pro model', 'p09'),
    ('wk_031', "Apple's after-sales service network is wide in Bahrain.", 'p09'),
    ('wk_032', 'Full-grain leather that softens with use', 'p10'),
    ('wk_033', 'Holds eight cards plus a bill compartment', 'p10'),
    ('wk_034', 'Slim profile fits a front trouser pocket', 'p10'),
    ('wk_035', 'The Coach wallet has a cleaner stitch line.', 'p10'),
    ('wk_036', 'RFID-blocking lining in a slim wallet design', 'p10'),
    ('wk_037', 'Coated canvas resists scuffs and water', 'p10'),
    ('wk_038', 'A timeless design that suits formal and casual outfits', 'p10'),
    ('wk_039', 'Arrives in a branded gift box', 'p10'),
    ('wk_040', 'Edges are painted rather than burnished', 'p10'),
    ('wk_041', 'Both wallets are cowhide leather bifolds', 'p10'),
    ('wk_042', 'A great deal of card space for its size.', 'p10'),
    ('wk_043', 'The bill compartment is narrow for larger currencies.', 'p10'),
    ('wk_044', 'Lighter than the Tommy Hilfiger by about 20 g', 'p10'),
    ('wk_045', 'Premium leather with a soft hand feel', 'p10'),
    ('wk_046', 'Best for someone who carries only cards and a few notes.', 'p10'),
    ('wk_047', "The wallet's logo plaque may scratch over time.", 'p10'),
    ('wk_048', 'Contains 3.4g of protein per 100ml', 'p11'),
    ('wk_049', 'Fresh milk with a 7-day shelf life', 'p11'),
    ('wk_050', 'Fortified with vitamins A and D', 'p11'),
    ('wk_051', 'Creamier taste in coffee and tea', 'p11'),
    ('wk_052', 'Resealable cap keeps it fresh after opening', 'p11'),
    ('wk_053', 'Produced locally in the Gulf region', 'p11'),
    ('wk_054', 'Higher fat content at 3.5%', 'p11'),
    ('wk_055', 'Both are full fat fresh milks in 2L cartons', 'p11'),
    ('wk_056', 'A lactose-free version is also available', 'p11'),
    ('wk_057', 'Best for families with young children.', 'p11'),
    ('wk_058', 'Easy to find in most Bahrain supermarkets', 'p11'),
    ('wk_059', 'The carton is harder to pour when full', 'p11'),
    ('wk_060', 'Rich in calcium at 120 mg per 100ml', 'p11'),
    ('wk_061', 'Valued for its consistent taste across batches', 'p11'),
    ('wk_062', 'Delivers a great deal of calcium per glass.', 'p11'),
    ('wk_063', 'Only 2g of added sugar per serving', 'p11'),
    ('wk_064', 'Contains three essential ceramides and hyaluronic acid', 'p12'),
    ('wk_065', 'Fragrance-free and suitable for sensitive skin', 'p12'),
    ('wk_066', 'Thick texture can feel heavy in humid weather', 'p12'),
    ('wk_067', 'Panthenol at 5% soothes irritated skin', 'p12'),
    ('wk_068', 'Accepted by the National Eczema Association', 'p12'),
    ('wk_069', 'Comes in a large 454g tub', 'p12'),
    ('wk_070', 'Non-comedogenic formula for acne-prone skin', 'p12'),
    ('wk_071', 'Absorbs within a few minutes without a greasy film', 'p12'),
    ('wk_072', 'Both are dermatologist-developed barrier creams', 'p12'),
    ('wk_073', 'Best for very dry or post-procedure skin.', 'p12'),
    ('wk_074', 'A jar is less hygienic than a tube', 'p12'),
    ('wk_075', "The tube's nozzle makes dosing easy", 'p12'),
    ('wk_076', 'Visible results within a week of daily use', 'p12'),
    ('wk_077', 'Its niacinamide adds value for oily skin types.', 'p12'),
    ('wk_078', 'Gentle enough for daily use on the face and body', 'p12'),
    ('wk_079', 'A premium-feeling texture that layers well under makeup', 'p12'),
    ('p1k_000', 'Y EDP opens with a crisp apple and ginger accord.', 'p13'),
    ('p1k_001', 'Armani Code EDT leans sweeter with tonka in the base.', 'p13'),
    ('p1k_002', 'Performs best on cooler evenings.', 'p13'),
    ('p1k_003', 'A dependable signature for the office.', 'p13'),
    ('p1k_004', 'Reviewers praise its value as a date-night scent.', 'p13'),
    ('p1k_005', 'The bottle feels premium and heavy.', 'p13'),
    ('p1k_006', 'Lasts six to eight hours in Gulf humidity.', 'p13'),
    ('p1k_007', 'Projection drops after two hours.', 'p13'),
    ('p1k_008', 'A safe gift for most men.', 'p13'),
    ('p1k_009', 'The EDT concentration needs more sprays for the same trail.', 'p13'),
    ('p1k_010', "Pixel 8 Pro's Tensor G3 handles on-device AI features.", 'p14'),
    ('p1k_011', 'OnePlus 12 charges fully in under 30 minutes with 80W SuperVOOC.', 'p14'),
    ('p1k_012', 'A brighter 2600-nit panel for outdoor use.', 'p14'),
    ('p1k_014', 'Both phones support Wi-Fi 7.', 'p14'),
    ('p1k_015', 'IP68 rating on both models.', 'p14'),
    ('p1k_016', 'Better low-light video stabilization.', 'p14'),
    ('p1k_017', 'The OnePlus has a larger 5400 mAh battery.', 'p14'),
    ('p1k_018', 'Thermal throttling is milder in long gaming sessions.', 'p14'),
    ('p1k_019', "The Pixel's call screening saves time on spam calls.", 'p14'),
    ('p1k_020', 'Crystal glass lenses resist scratches.', 'p15'),
    ('p1k_021', 'UV400 protection on both pairs.', 'p15'),
    ('p1k_022', "The Holbrook's O-Matter frame flexes without snapping.", 'p15'),
    ('p1k_023', 'Classic teardrop shape suits most face types.', 'p15'),
    ('p1k_024', 'Comes with a leather case and cleaning cloth.', 'p15'),
    ('p1k_025', 'Polarized lenses cut glare on the corniche.', 'p15'),
    ('p1k_026', 'The metal frame can heat up in direct sun.', 'p15'),
    ('p1k_027', 'A great deal lighter on the nose.', 'p15'),
    ('p1k_028', 'Fits a wide range of face sizes.', 'p15'),
    ('p1k_029', 'Both models are available with prescription lenses.', 'p15'),
    ('p1k_030', 'Fortified with iron and B vitamins.', 'p16'),
    ('p1k_031', 'Contains 8g of sugar per 30g serving.', 'p16'),
    ('p1k_032', 'Whole grain wheat is the first ingredient.', 'p16'),
    ('p1k_033', 'Stays crunchy in milk for several minutes.', 'p16'),
    ('p1k_034', 'A resealable inner bag keeps it fresh.', 'p16'),
    ('p1k_035', 'Halal certified and widely stocked.', 'p16'),
    ('p1k_036', 'Lower in fiber than the Nestle.', 'p16'),
    ('p1k_037', 'Best for kids who like a mild taste.', 'p16'),
    ('p1k_038', 'Both cereals are breakfast staples in the Gulf.', 'p16'),
    ('p1k_039', 'A great deal of crunch per spoonful.', 'p16'),
    ('p1k_040', '10% niacinamide with 1% zinc for oil control.', 'p17'),
    ('p1k_041', 'Water-based serum that layers under moisturiser.', 'p17'),
    ('p1k_042', 'Can pill under some sunscreens.', 'p17'),
    ('p1k_043', 'Fragrance-free formula.', 'p17'),
    ('p1k_044', 'Shows results on pores within four weeks.', 'p17'),
    ('p1k_045', 'The dropper dispenses a precise amount.', 'p17'),
    ('p1k_046', 'Suitable for oily and combination skin.', 'p17'),
    ('p1k_047', 'Both serums use 10% niacinamide.', 'p17'),
    ('p1k_048', 'Glass bottle protects the formula from light.', 'p17'),
    ('p1k_049', "Paula's Choice adds antioxidants for extra benefit.", 'p17'),
    ('p2k_000', 'Khamrah opens with cinnamon, dates and praline.', 'p18'),
    ('p2k_001', "Angels' Share has a richer cognac accord.", 'p18'),
    ('p2k_002', 'Beast-mode longevity of 10 hours or more.', 'p18'),
    ('p2k_003', "The bottle's metal cap feels sturdy.", 'p18'),
    ('p2k_004', 'Sweet gourmand profile suits cooler months.', 'p18'),
    ('p2k_005', 'Can feel cloying in peak summer heat.', 'p18'),
    ('p2k_006', 'Both are boozy gourmand fragrances.', 'p18'),
    ('p2k_007', 'Compliments pour in at evening gatherings.', 'p18'),
    ('p2k_008', 'Sony WH-1000XM5 offers up to 30 hours of battery life.', 'p19'),
    ('p2k_009', 'The Bose ear cups swivel flat for travel.', 'p19'),
    ('p2k_010', 'Multipoint connection pairs two devices at once.', 'p19'),
    ('p2k_011', 'LDAC support for higher bitrate streaming on Android.', 'p19'),
    ('p2k_012', 'The ear cushions can get warm in Gulf summers.', 'p19'),
    ('p2k_013', 'Touch controls sit on the right ear cup.', 'p19'),
    ('p2k_014', 'Both support adaptive noise cancelling.', 'p19'),
    ('p2k_015', 'Call quality holds up in windy conditions.', 'p19'),
    ('p2k_016', 'Leather upper with a perforated toe box.', 'p20'),
    ('p2k_017', 'The gum sole grips well on smooth floors.', 'p20'),
    ('p2k_018', 'Runs about half a size large.', 'p20'),
    ('p2k_019', 'Easy to clean with a damp cloth.', 'p20'),
    ('p2k_020', 'A versatile sneaker for casual outfits.', 'p20'),
    ('p2k_021', "The Samba's slim profile suits narrow feet.", 'p20'),
    ('p2k_022', 'Both are iconic court-inspired designs.', 'p20'),
    ('p2k_023', "The Air Force 1's thick sole adds height.", 'p20'),
    ('p2k_024', 'Contains 21g of sugar per 37g serving.', 'p21'),
    ('p2k_025', 'Made with roasted hazelnuts and cocoa.', 'p21'),
    ('p2k_026', 'The caramelised biscuit flavour is distinctive.', 'p21'),
    ('p2k_027', 'Palm oil is listed in the ingredients.', 'p21'),
    ('p2k_028', 'Spreads easily straight from the cupboard.', 'p21'),
    ('p2k_029', 'Suitable for vegetarians.', 'p21'),
    ('p2k_030', 'Both spreads come in glass jars.', 'p21'),
    ('p2k_031', 'Pairs well with pancakes and waffles.', 'p21'),
    ('p2k_032', 'SPF50+ with UVA and UVB filters.', 'p22'),
    ('p2k_033', 'Leaves no white cast on medium skin tones.', 'p22'),
    ('p2k_034', 'Light, rice-based texture.', 'p22'),
    ('p2k_035', 'Water resistant for up to 40 minutes.', 'p22'),
    ('p2k_036', 'Can sting around the eyes.', 'p22'),
    ('p2k_037', 'Fragrance-free and suitable for sensitive skin.', 'p22'),
    ('p2k_038', 'Both are broad-spectrum sunscreens.', 'p22'),
    ('p2k_039', 'Reapply every two hours outdoors.', 'p22'),
    ('hk_000', 'Creed Aventus opens with smoky birch and bright pineapple.', 'p23'),
    ('hk_001', 'Imagination men projects strongly for the first two hours.', 'p23'),
    ('hk_002', 'The Lattafa leans sweeter on the dry-down.', 'p23'),
    ('hk_003', 'Performs best on cooler evenings.', 'p23'),
    ('hk_004', 'Earns frequent compliments in office settings.', 'p23'),
    ('hk_005', 'Holds up through a full work day on skin.', 'p23'),
    ('hk_006', 'The atomizer delivers a fine, even mist.', 'p23'),
    ('hk_007', 'A crowd-pleaser that rarely offends.', 'p23'),
    ('hk_008', 'The heavier sillage can overwhelm small rooms.', 'p23'),
    ('hk_009', 'Worth trying if you enjoy gourmand scents.', 'p23'),
    ('hk_010', 'The Pixel 8a has a brighter 120Hz display.', 'p23'),
    ('hk_011', 'Battery life comfortably covers a full day of heavy use.', 'p23'),
    ('hk_012', 'Charges to 50 percent in about 30 minutes.', 'p23'),
    ('hk_013', 'The camera holds detail well in low light.', 'p23'),
    ('hk_014', 'Its processor handles heavy multitasking without stutter.', 'p23'),
    ('hk_015', 'Offers more storage options, up to 1TB.', 'p23'),
    ('hk_016', 'Supports Wi-Fi 7 and Bluetooth 5.4.', 'p23'),
    ('hk_017', 'The Sony offers better call quality in wind.', 'p23'),
    ('hk_018', 'A single charge lasts two days.', 'p23'),
    ('hk_019', 'Breathable mesh upper keeps feet cool.', 'p23'),
    ('hk_020', 'The leather softens nicely after a few weeks.', 'p23'),
    ('hk_021', 'Runs half a size small, so size up.', 'p23'),
    ('hk_022', 'Holds its shape after repeated washes.', 'p23'),
    ('hk_023', 'A slimmer cut through the thigh.', 'p23'),
    ('hk_024', 'Holds more cards than a typical bifold wallet.', 'p23'),
    ('hk_025', 'Fits easily in a front jeans pocket.', 'p23'),
    ('hk_026', 'Almarai tastes fresher and less acidic.', 'p23'),
    ('hk_027', 'Contains no added sugar.', 'p23'),
    ('hk_028', 'Has 12 g of protein per serving.', 'p23'),
    ('hk_029', 'The resealable cap keeps it fresh for a week after opening.', 'p23'),
    ('hk_030', 'Made with 100 percent Arabica beans.', 'p23'),
    ('hk_031', 'Absorbs quickly without a greasy finish.', 'p23'),
    ('hk_032', 'Fragrance-free and suitable for sensitive skin.', 'p23'),
    ('hk_033', 'Contains 10 percent niacinamide.', 'p23'),
    ('hk_034', 'Leaves a slight white cast on deeper skin tones.', 'p23'),
    ('hk_035', 'Free from parabens and sulfates.', 'p23'),
    ('hk_036', 'The Dyson picks up more fine dust on hard floors.', 'p23'),
    ('hk_037', 'Runs quieter at its lowest setting.', 'p23'),
    ('tk_000', 'Saves up to 30% energy compared with the older model.', 'p23'),
    ('tk_001', 'Saves about 20 minutes on a full charge.', 'p23'),
    ('tk_002', 'A great deal quieter than the older model.', 'p23'),
    ('tk_003', 'A good deal brighter outdoors.', 'p23'),
    ('tk_004', 'Spend less time ironing thanks to the crease-resistant weave.', 'p23'),
    ('tk_005', 'Lets you spend more time in the sun before reapplying.', 'p23'),
    ('tk_008', 'Has a lower energy value per 100 g.', 'p23'),
    ('tk_009', 'Space-saving design for small kitchens.', 'p23'),
    ('tk_010', 'Steals the spotlight in a crowded room.', 'p23'),
    ('tk_011', 'Gains projection at the cost of some longevity.', 'p23'),
    ('tk_012', 'Deals well with humid Gulf weather.', 'p23'),
    ('tk_013', 'Pays off on long flights thanks to strong noise cancelling.', 'p23'),
    ('v1k_000', 'Retailer customer rating of 4.5/5 on quality and value', 'p24'),
    ('v1k_001', '8-10 hour longevity with heavy sillage', 'p24'),
    ('v1k_002', 'Bold pineapple, bergamot and birch signature character', 'p24'),
    ('v1k_003', 'Verified 4.4 rating across 5,600 reviews', 'p24'),
    ('v1k_004', 'Rated 4.6 across 12,000 reviews (Ulta via Google Shopping)', 'p24'),
    ('v1k_005', 'Creed Aventus draws stronger reviewer ratings', 'p24'),
    ('v1k_006', 'Creed Aventus leads on the overall picture', 'p24'),
    ('v1k_007', 'Smells like money on a summer evening.', 'p24'),
    ('v1k_008', 'A versatile everyday scent for the office.', 'p24'),
    ('v1k_009', 'Strong projection cited by reviewers', 'p24'),
    ('v1k_010', 'Elegant soapy citrus character', 'p24'),
    ('v1k_011', 'Both are EDP', 'p24'),
    ('v1k_012', 'A great deal of projection in the opening.', 'p24'),
    ('v1k_013', 'Premium bottle with a heavy magnetic cap.', 'p24'),
    ('v1k_014', 'Offers projection at the cost of longevity.', 'p24'),
    ('v1k_015', 'Creed Aventus is the stronger overall pick.', 'p24'),
    ('v1k_016', 'Creed Aventus edges ahead on the overall picture.', 'p24'),
    ('v1k_017', 'Imagination men pulls ahead on Character.', 'p24'),
    ('v1k_018', 'Steals the show in the Gulf heat.', 'p24'),
    ('v1k_019', 'Valued by collectors for its heritage.', 'p24'),
    ('v1k_020', 'Twice the volume of Mubeen.', 'p24'),
    ('fk_000', 'Lasts a good deal longer on skin than on clothes.', 'none'),
    ('fk_001', "There's a great deal of overlap between the two, but Sauvage is spicier.", 'none'),
    ('fk_002', 'The oud opening could be a deal-breaker for some.', 'none'),
    ('fk_003', 'Deals with Gulf humidity better than the citrus-heavy rival.', 'none'),
    ('fk_004', 'Handles low light well, a big deal for night photos.', 'none'),
    ('fk_005', 'Ideal for office wear, with a clean musky dry-down.', 'none'),
    ('fk_006', 'Ideally suited to oily, acne-prone skin.', 'none'),
    ('fk_007', 'Its SPF value of 50 holds up through sweat and water.', 'none'),
    ('fk_008', 'The thicker panel has the higher R-value.', 'none'),
    ('fk_009', "Its SAR value of 0.69 W/kg is lower than the Galaxy's.", 'none'),
    ('fk_010', 'Both serums sit at a pH value around 5.5.', 'none'),
    ('fk_011', 'Nutritional value is similar, with a little more protein in the Greek yoghurt.', 'none'),
    ('fk_012', 'Default values for brightness are set a bit high out of the box.', 'none'),
    ('fk_013', 'The brand values craftsmanship, and the stitching shows it.', 'none'),
    ('fk_014', 'Sentimental value aside, Aventus simply projects more.', 'none'),
    ('fk_015', 'Evaluated side by side, the Sony renders vocals more naturally.', 'none'),
    ('fk_016', 'It gains projection at the cost of a shorter dry-down.', 'none'),
    ('fk_017', 'The thinner design comes at the cost of battery life.', 'none'),
    ('fk_020', 'The sequinned dress reads more like a costume than evening wear.', 'none'),
    ('fk_021', 'Battery saver mode stretches it to two full days.', 'none'),
    ('fk_022', 'The space-saving design suits small balconies.', 'none'),
    ('fk_023', 'You can save three custom EQ presets.', 'none'),
    ('fk_024', 'Saves time in the morning thanks to the one-step formula.', 'none'),
    ('fk_025', 'If you spend long days outdoors, the SPF 50 is the safer choice.', 'none'),
    ('fk_026', 'You will spend less time ironing the non-iron shirt.', 'none'),
    ('fk_027', 'Made for evenings you spend in air-conditioned malls.', 'none'),
    ('fk_028', 'The PoE switch has a 60 W power budget, enough for four cameras.', 'none'),
    ('fk_029', 'Fits a daily calorie budget more easily, at 90 kcal per pot.', 'none'),
    ('fk_030', 'The thermal budget limits sustained gaming performance.', 'none'),
    ('fk_031', 'The slim leather wallet fits front pockets better than the bifold.', 'none'),
    ('fk_032', 'Apple Wallet support makes tap-to-pay easy from the watch.', 'none'),
    ('fk_033', 'The travel atomiser is small enough to slip into a wallet or clutch.', 'none'),
    ('fk_036', 'The premium aluminium build feels sturdier in the hand.', 'none'),
    ('fk_037', 'Spotify Premium downloads work offline on both watches.', 'none'),
    ('fk_038', 'The bottle has a premium, weighty feel.', 'none'),
    ('fk_039', 'Premium full-grain leather that softens with wear.', 'none'),
    ('fk_040', 'Premium packaging with an airless pump that keeps the vitamin C stable.', 'none'),
    ('fk_041', 'The amber base steals the show after an hour.', 'none'),
    ('fk_042', 'The bright OLED display steals the spotlight outdoors.', 'none'),
    ('fk_043', 'A stealth black finish that hides scuffs.', 'none'),
    ('fk_044', "The Dollar Shave Club razor has five blades against the Gillette's four.", 'none'),
    ('fk_045', 'Bass penny loafers have a sturdier sole than the Clarks pair.', 'none'),
    ('fk_046', 'Maison Francis Kurkdjian Grand Soir is the warmer, more resinous of the two.', 'none'),
    ('fk_047', 'Baccarat Rouge 540 lasts longer on fabric than on skin.', 'none'),
    ('fk_048', 'The Euro pillow shams match the duvet cover exactly.', 'none'),
    ('fk_049', 'Almarai Fresh Milk tastes creamier than the Nadec Full Fat.', 'none'),
    ('fk_050', 'Rasasi Hawas has the fresher, more aquatic opening.', 'none'),
    ('fk_051', 'The Bang & Olufsen speaker has the warmer sound.', 'none'),
    ('fk_052', 'Starbucks Pike Place is the smoother roast of the two.', 'none'),
    ('fk_053', 'Dirham by Ard Al Zaafaran is a dense, ambery oud.', 'none'),
    ('fk_054', 'Lattafa Asad is the spicier alternative.', 'none'),
    ('fk_055', 'The buckle on the Coach belt feels more solid.', 'none'),
    ('fk_056', 'Liquid detergent dissolves better in cold washes.', 'none'),
    ('fk_057', 'Bluetooth LE Audio support improves battery life on both earbuds.', 'none'),
    ('fk_058', 'Scan the QR code on the box to check authenticity.', 'none'),
    ('fk_059', 'Takes an SR626SW battery, which is easy to find.', 'none'),
    ('fk_060', 'The 4K panel at 120 Hz looks sharper than the 1440p one.', 'none'),
    ('fk_061', '18K gold-plated clasp resists tarnish.', 'none'),
    ('fk_062', 'Weighs 2.5 pounds, so it is easy to carry between rooms.', 'none'),
    ('fk_063', 'Writes to BD-R discs as well as DVDs.', 'none'),
    ('fk_064', 'Contains 2% salicylic acid and 5% niacinamide.', 'none'),
    ('fk_065', 'Delivers 2,400 Pa of suction on carpet.', 'none'),
    ('fk_066', 'About 30% more caffeine per shot than the Lungo pod.', 'none'),
    ('fk_067', 'Lasts 8-10 hours and projects strongly for the first three.', 'none'),
    ('fk_068', 'The 200 ml bottle is bulky for travel.', 'none'),
    ('fk_069', 'Rated 1,800 W, it boils a full kettle in under three minutes.', 'none'),
    ('fk_070', 'Both scents last well past eight hours.', 'none'),
    ('fk_071', 'The accent of saffron is too sharp for some noses.', 'none'),
    ('fk_072', "The mask's material clings well and holds the serum.", 'none'),
    ('fk_073', "The brand's flagship scent is the more versatile pick.", 'none'),
    ('fk_074', 'Worth sampling before committing to a full bottle.', 'none'),
    ('fk_075', 'Worth noting: the 2023 batch opens lighter.', 'none'),
    ('fk_076', 'A safe blind buy for fans of fresh scents.', 'none'),
    ('fk_077', 'The patience pays off in the dry-down.', 'none'),
    ('fk_078', 'Pay attention to the retinol strength if you are new to actives.', 'none'),
    ('fk_079', 'Sauvage wins on longevity and projection; Bleu de Chanel is the more versatile.', 'none'),
    ('fk_080', 'The Galaxy Buds fit smaller ears more comfortably.', 'none'),
    ('fk_081', 'Choose the CeraVe if your skin is sensitive.', 'none'),
    ('fk_082', 'The Shark is lighter and easier to carry upstairs.', 'none'),
    ('fk_083', 'The Clarks pair is more comfortable straight out of the box.', 'none'),
    ('fk_084', 'The Greek yoghurt is thicker and tangier.', 'none'),
    ('fk_085', 'Rich, smoky and long-lasting.', 'none'),
    ('fk_086', 'The compliments it gets are priceless.', 'none'),
    ('fk_087', 'Supports Samsung Pay and Google Pay.', 'none'),
    ('fk_088', 'Fragrance-free and non-comedogenic.', 'none'),
    ('fk_089', 'Sugar-free and high in fibre.', 'none'),
    ('fk_090', 'Amouage Interlude is bolder; Rasasi Hawas is the easier everyday spray.', 'none'),
    ('fk_091', 'Cuts cooking time by a third compared with the oven.', 'none'),
    ('fk_092', 'Charges to 50% in 30 minutes.', 'none'),
    ('fk_093', 'Made from 100% organic cotton.', 'none'),
    ('fk_094', 'Contains 35% less sugar than the original recipe.', 'none'),
    ('fk_095', 'Roughly twice as long-lasting on skin.', 'none'),
    ('fk_096', 'Half the weight of the cast-iron pan.', 'none'),
    ('fk_097', 'Double the storage of the base model.', 'none'),
    ('fk_098', 'A fraction of the weight of a leather jacket.', 'none'),
    ('fk_099', 'For the same sillage, Hawas needs fewer sprays.', 'none'),
    ('fk_100', 'The primer fills fine lines without pilling.', 'none'),
    ('fk_101', 'Creed Royal Oud is the smokier and drier of the two.', 'none'),
    ('fk_102', 'It won a FiFi Award, and the dry-down shows why.', 'none'),
    ('fk_103', 'Two sprays per wrist are plenty.', 'none'),
    ('fk_104', "Rated at 1,000 nits peak, about 20% brighter than last year's panel.", 'none'),
    ('fk_105', 'The Tefal pan heats more evenly, though it is heavier.', 'none'),
    ('fk_106', 'The Al Ain water has the lower sodium of the two.', 'none'),
    ('fk_107', 'The Bioderma micellar water removes waterproof mascara more easily.', 'none'),
    ('fk_108', "The Levi's 511 has the slimmer leg; the 501 sits straighter.", 'none'),
    ('fk_109', 'The Kindle Paperwhite has the warmer front light.', 'none'),
)
CLAIM_SET_ROWS = (
    ('p2d_001', 'Imagination men is the more cost-effective choice.', 'p24'),
    ('p2d_006', 'Creed Aventus is costlier for a similar profile.', 'p24'),
    ('wd_004', 'Costs noticeably less than Bleu de Chanel EDP for the same 100ml.', 'p08'),
    ('wd_016', 'iPhone 15 Pro costs about BHD 60 more than Galaxy S24 Ultra.', 'p09'),
    ('wd_027', 'Costs more upfront but includes a stylus.', 'p09'),
    ('wd_032', 'The Coach costs nearly twice as much as the Tommy Hilfiger.', 'p10'),
    ('wd_041', 'Low cost per wear thanks to durable stitching.', 'p10'),
    ('wd_043', 'An investment that pays off over years of use.', 'p10'),
    ('wd_049', 'Nadec costs a little more for the same volume.', 'p11'),
    ('wd_056', 'The lower-cost choice for large households.', 'p11'),
    ('wd_063', 'La Roche-Posay Cicaplast Baume B5 100ml is the costlier tube per gram.', 'p12'),
    ('wd_069', 'Lasts for months, which keeps the cost per use low.', 'p12'),
    ('wd_075', 'Costs about BHD 9 for the large tub.', 'p12'),
    ('p1d_000', 'Y EDP delivers designer polish at a mid-tier cost in Bahrain.', 'p13'),
    ('p1d_007', 'Asks a steep premium for its bottle.', 'p13'),
    ('p1d_011', 'Pixel 8 Pro is steep for a phone with a slower chip.', 'p14'),
    ('p1d_014', 'Trade-in offers in Bahrain lower the effective cost.', 'p14'),
    ('p1d_017', 'Costs roughly BHD 50 less.', 'p14'),
    ('p1d_029', 'Costs a bit more than the Holbrook.', 'p15'),
    ('p1d_038', 'Costs around 1.2 BHD a box.', 'p16'),
    ('p1d_040', "The Ordinary costs a fraction of Paula's Choice.", 'p17'),
    ('p1d_043', 'Steep for such a small bottle.', 'p17'),
    ('p1d_044', 'The low-cost way to try niacinamide.', 'p17'),
    ('p2dd_006', "Kilian Angels' Share EDP costs several times more per bottle.", 'p18'),
    ('p2dd_021', 'Costs less to replace than the Samba.', 'p20'),
    ('p2dd_025', 'Lotus Biscoff Spread 400g is the costlier jar for its size.', 'p21'),
    ('p2dd_036', 'Costs about half as much per ml.', 'p22'),
    ('p2dd_039', 'A low-cost way to wear SPF every day.', 'p22'),
    ('hd_014', 'Costs about half as much as the iPhone 15 Pro.', 'p23'),
    ('hd_032', 'Costs less per wear over a year of use.', 'p23'),
    ('hd_036', 'Buying the larger tub lowers the cost per gram.', 'p23'),
    ('hd_043', "Paula's Choice is costly for the size.", 'p23'),
    ('hd_049', 'The Philips air fryer is the lower-cost pick for small kitchens.', 'p23'),
    ('hd_052', 'Lower running costs than the older model.', 'p23'),
    ('td_002', 'It will cost you roughly twice as much as the Lattafa.', 'p23'),
    ('v1d_001', 'It also costs less than Creed Aventus.', 'p24'),
    ('v1d_004', 'Imagination men costs less for daily wear.', 'p24'),
    ('v1d_005', 'Imagination men comes at a lower cost.', 'p24'),
    ('v1d_009', 'Costs far more than Imagination men.', 'p24'),
    ('v1d_013', 'Delivers the Aventus vibe at a fraction of the cost.', 'p24'),
    ('v1d_021', 'Creed Aventus is a premium investment at BHD 166.73.', 'p24'),
    ('fd_000', 'Dior Sauvage EDT takes it: it lasts longer and costs about 8 dinars less than Bleu de Chanel.', 'none'),
    ('fd_006', 'The 100 ml costs only BD 6 more than the 50 ml, so size up.', 'none'),
    ('fd_018', 'The iPad Air costs almost twice as much and adds little for note-taking.', 'none'),
    ('fd_022', 'Unless you need the 120 Hz screen, the extra cost of the S24 is hard to justify.', 'none'),
    ('fd_026', "Uniqlo's merino crewneck costs a third of the COS one and is nearly as soft.", 'none'),
    ('fd_034', 'The store-brand basmati costs about half as much per kilo and cooks just as fluffy.', 'none'),
    ('fd_043', "Drunk Elephant's version costs three times as much for a similar formula.", 'none'),
    ('fd_049', 'The Dyson V15 costs more than double the Shark.', 'none'),
    ('fd_051', 'Nespresso pods cost more per cup than ground coffee.', 'none'),
    ('fd_059', 'Neither is cheap, but the Tom Ford costs more.', 'none'),
    ('fd_064', 'Cost-effective for a signature scent.', 'none'),
    ('fd_071', 'Go for the Ninja: it is the lower-cost blender with the stronger motor.', 'none'),
    ('fd_075', 'Refills are costly.', 'none'),
    ('fd_076', 'Costs a little more, but the battery lasts a day longer.', 'none'),
)


# ======================================================================== M-A
class TestFix1Names:
    """M-A: the name rule counts a common or note word of a name only inside a whole name form."""

    @pytest.mark.parametrize("row", MA_T3_ROWS, ids=[r[0] for r in MA_T3_ROWS])
    def test_red_fix_ma_t3_own_item_with_a_common_word_kept(self, monkeypatch, row):
        rid, brand, name, own = row
        switches(monkeypatch, text="true")
        body = t3_case(brand, name, [own, "Confirmed Bahrain shop price"])
        observed = {"shown": shown(body), "unidentified_pros": pros(body, 0), "mubeen_pros": pros(body, 1)}
        expected = {"shown": [False, True], "unidentified_pros": [],
                    "mubeen_pros": [own, "Confirmed Bahrain shop price"]}
        assert observed == expected, why("M-A " + rid, observed, expected)

    def test_red_fix_ma_b_a_c_priced_side_price_item_kept(self, monkeypatch):
        switches(monkeypatch, text="true")
        own = ["Good value at the confirmed Bahrain price", "Verified 4.4 rating across 5,600 reviews"]
        body = b_a_c_case("Carolina Herrera", "Carolina Herrera Good Girl", own,
                          "Carolina Herrera Good Girl opens brighter.")
        observed = {"shown": shown(body), "aventus_pros": pros(body, 1)}
        expected = {"shown": [False, True], "aventus_pros": own}
        assert observed == expected, why("M-A fix_ma_b_a_c", observed, expected)

    def test_red_fix_ma_shared_brand_is_no_name(self, monkeypatch):
        switches(monkeypatch, text="true")
        unk = mk(MAHEEP, brand="Carolina Herrera", name="Carolina Herrera Good Girl",
                 full_name="Carolina Herrera Good Girl")
        own = ["A good Carolina Herrera classic for evenings", "Confirmed Bahrain shop price"]
        ident = mk(MUBEEN, pros=own, brand="Carolina Herrera", name="Carolina Herrera Bad Boy",
                   full_name="Carolina Herrera Bad Boy",
                   price={"amount": 58.0, "currency": "BHD", "source_method": "page_scrape_jsonld",
                          "title": "Carolina Herrera Bad Boy", "url": "https://store.bh/p/badboy", "size": "100ml"})
        body = build(unk, ident, mk(SCORE_T), mk(COMP_T))
        observed = {"shown": shown(body), "identified_pros": pros(body, 1)}
        expected = {"shown": [False, True], "identified_pros": own}
        assert observed == expected, why("M-A fix_ma_shared_brand", observed, expected)

    @pytest.mark.parametrize("row", MA_NAMED_ROWS, ids=[r[0] for r in MA_NAMED_ROWS])
    def test_pin_fix_ma_unit_naming_the_side_dropped(self, monkeypatch, row):
        rid, brand, name, unit = row
        switches(monkeypatch, text="true")
        body = t3_case(brand, name, [unit, "Confirmed Bahrain shop price"])
        observed = {"shown": shown(body), "mubeen_pros": pros(body, 1)}
        expected = {"shown": [False, True], "mubeen_pros": ["Confirmed Bahrain shop price"]}
        assert observed == expected, why("M-A " + rid, observed, expected)

    def test_pin_fix_ma_b_a_c_line_name_still_names(self, monkeypatch):
        switches(monkeypatch, text="true")
        own = ["Costs more than Good Girl", "Verified 4.4 rating across 5,600 reviews"]
        body = b_a_c_case("Carolina Herrera", "Carolina Herrera Good Girl", own,
                          "Carolina Herrera Good Girl opens brighter.")
        observed = {"shown": shown(body), "aventus_pros": pros(body, 1)}
        expected = {"shown": [False, True], "aventus_pros": ["Verified 4.4 rating across 5,600 reviews"]}
        assert observed == expected, why("M-A fix_ma_b_a_c_line_name", observed, expected)

    def test_pin_fix_ma_fewer_only_grid(self, monkeypatch):
        """Every unit the plan drops for naming the unidentified side holds a distinctive token of
        the INC-RT1 head's rule (runs of 3+ letters minus the stop and descriptor sets, minus the
        other side's tokens): the fix only makes fewer units name a side."""
        switches(monkeypatch, text="true")

        def head_tokens(brand, name):
            text = " ".join(v for v in (brand, name, name) if v)
            return {t for t in rb._rt_words(text) if len(t) >= 3 and t not in rb._RT_NAME_STOP
                    and t not in rb._RT_NAME_DESCRIPTORS and not any(c.isdigit() for c in t)}

        ident_tokens = head_tokens("", "Mubeen EDP 100ML")
        observed, drops = {}, 0
        for n, (brand, name) in enumerate(GRID_NAMES):
            distinct = head_tokens(brand, name) - ident_tokens
            for u, unit in enumerate(GRID_UNITS):
                unk = {"brand": brand, "name": name, "full_name": name, "price": None, "rating": None,
                       "review_count": None, "pros_cons": _pc([], [])}
                ident = {"brand": "", "name": "Mubeen EDP 100ML", "full_name": "Mubeen EDP 100ML",
                         "price": {"amount": 30.0, "currency": "BHD"}, "image_url": IMG + "x.jpg",
                         "rating": 4.5, "review_count": 100, "pros_cons": _pc([unit], [])}
                plan = rb._rt_plan([unk, ident], {"winner_index": 1}, None, "fragrances")
                dropped = (plan.get("pros_cons") or {}).get(1, {}).get("pros") == []
                drops += dropped
                observed["n%02d-u%02d" % (n, u)] = dropped and not (distinct & rb._rt_words(unit))
        observed["some_units_dropped"] = drops > 0
        expected = {key: False for key in observed}
        expected["some_units_dropped"] = True
        assert observed == expected, why("M-A fewer-only grid", observed, expected)


# ======================================================================== M-B
class TestFix1GulfCurrency:
    """M-B: KD, QR, SR, Dh, Dhs and the currency words are a price claim only beside an amount."""

    @pytest.mark.parametrize("row", MB_CLAIM_ROWS, ids=[r[0] for r in MB_CLAIM_ROWS])
    def test_red_fix_mb_amount_beside_a_gulf_form_dropped(self, monkeypatch, row):
        rid, phrase = row
        switches(monkeypatch, text="true")
        body = case_b(key_tradeoff=phrase)
        observed = {"shown": shown(body), "tradeoff": tradeoffs(body)}
        expected = {"shown": [False, True], "tradeoff": ["", ""]}
        assert observed == expected, why("M-B " + rid, observed, expected)

    def test_red_fix_mb_unpriced_side_own_item_dropped(self, monkeypatch):
        # A list item is one unit, so a code with a period ("Dhs. 120") stays beside its amount.
        switches(monkeypatch, text="true")
        body = build(mk(IMAG, pros=["Only 45.900 KD at most Kuwait perfumeries", "Only Dhs. 120 in most Dubai malls",
                                    "Elegant soapy citrus character"]),
                     mk(AVENTUS), mk(SCORE_A), mk(COMP_A))
        observed = {"shown": shown(body), "imag_pros": pros(body, 0)}
        expected = {"shown": [False, True], "imag_pros": ["Elegant soapy citrus character"]}
        assert observed == expected, why("M-B fix_mb_unpriced_side_item", observed, expected)

    def test_red_fix_mb_winner_evidence_item_dropped(self, monkeypatch):
        switches(monkeypatch, text="true")
        score = mk(SCORE_A, winner_evidence=["Creed Aventus lists at KD 52 in Kuwait.",
                                             "Creed Aventus draws stronger reviewer ratings"])
        body = build(mk(IMAG), mk(AVENTUS), score, mk(COMP_A))
        observed = {"shown": shown(body), "evidence": evidence(body)}
        expected = {"shown": [False, True], "evidence": ["Creed Aventus draws stronger reviewer ratings"]}
        assert observed == expected, why("M-B fix_mb_winner_evidence", observed, expected)

    @pytest.mark.parametrize("row", MB_LOOKALIKE_ROWS, ids=[r[0] for r in MB_LOOKALIKE_ROWS])
    def test_pin_fix_mb_lookalike_token_kept(self, monkeypatch, row):
        rid, phrase = row
        switches(monkeypatch, text="true")
        body = case_b(key_tradeoff=phrase)
        observed = {"shown": shown(body), "tradeoff": tradeoffs(body)}
        expected = {"shown": [False, True], "tradeoff": [phrase, phrase]}
        assert observed == expected, why("M-B " + rid, observed, expected)

    def test_pin_fix_mb_kd_inside_a_masked_name_kept(self, monkeypatch):
        switches(monkeypatch, text="true")
        body = build(mk(NIKE_KD), mk(NIKE_LB), mk(SCORE_F), mk(COMP_KD), category="fashion")
        observed = {"shown": shown(body), "tradeoff": tradeoffs(body), "kd_pros": pros(body, 0)}
        expected = {"shown": [False, True], "tradeoff": [COMP_KD["key_tradeoff"]] * 2,
                    "kd_pros": NIKE_KD["pros_cons"]["pros"]}
        assert observed == expected, why("M-B fix_mb_kd_in_name", observed, expected)

    def test_pin_fix_keep_sets_still_kept(self):
        """Every non-claim of the INC-RT1 keep sets that the head's pattern keeps stays kept."""
        observed = claim_hits(KEEP_SET_ROWS, KEEP_SET_PAIRS)
        expected = {iid: False for iid, _text, _key in KEEP_SET_ROWS}
        assert observed == expected, why("keep sets", observed, expected)

    def test_pin_fix_claim_sets_narrowings_lose_no_match(self):
        """Every known claim the head matches that holds "cost", "steep" or "invest" (the words the
        three idiom narrowings touch) is still matched."""
        observed = claim_hits(CLAIM_SET_ROWS, KEEP_SET_PAIRS)
        expected = {iid: True for iid, _text, _key in CLAIM_SET_ROWS}
        assert observed == expected, why("claim sets", observed, expected)


# ======================================================================== idioms and recall
class TestFix1Idioms:
    """The second adversary's MINOR-1 (idioms are no claim) and MINOR-2 (more price idioms)."""

    @pytest.mark.parametrize("row", IDIOM_ROWS, ids=[r[0] for r in IDIOM_ROWS])
    def test_red_fix_idiom_is_no_claim(self, monkeypatch, row):
        rid, phrase = row
        switches(monkeypatch, text="true")
        body = case_b(key_tradeoff=phrase)
        observed = {"shown": shown(body), "tradeoff": tradeoffs(body)}
        expected = {"shown": [False, True], "tradeoff": [phrase, phrase]}
        assert observed == expected, why("IDIOM " + rid, observed, expected)

    @pytest.mark.parametrize("row", RECALL_ROWS, ids=[r[0] for r in RECALL_ROWS])
    def test_red_fix_recall_price_idiom_dropped(self, monkeypatch, row):
        rid, phrase = row
        switches(monkeypatch, text="true")
        body = case_b(key_tradeoff=phrase)
        observed = {"shown": shown(body), "tradeoff": tradeoffs(body)}
        expected = {"shown": [False, True], "tradeoff": ["", ""]}
        assert observed == expected, why("RECALL " + rid, observed, expected)

    @pytest.mark.parametrize("row", NEAR_KEEP_ROWS, ids=[r[0] for r in NEAR_KEEP_ROWS])
    def test_pin_fix_near_keep_kept(self, monkeypatch, row):
        rid, phrase = row
        switches(monkeypatch, text="true")
        body = case_b(key_tradeoff=phrase)
        observed = {"shown": shown(body), "tradeoff": tradeoffs(body)}
        expected = {"shown": [False, True], "tradeoff": [phrase, phrase]}
        assert observed == expected, why("KEEP " + rid, observed, expected)


# ======================================================================== M-C
class TestFix1HourRanges:
    """M-C: (i), (i-b) and (i-c) read a longevity fact only in a canonical spelling."""

    @pytest.mark.parametrize("row", MC_TODAY_ROWS, ids=[r[0] for r in MC_TODAY_ROWS])
    def test_red_fix_mc_non_canonical_fact_ships_today(self, monkeypatch, caplog, row):
        rid, a, b, sa, sb, today = row
        switches(monkeypatch)
        off = longevity(a, b, sa, sb)
        switches(monkeypatch, dim="true")
        caplog.set_level(logging.INFO)
        on = longevity(a, b, sa, sb)
        observed = {"off": off, "on": on, "lines": records(caplog, logging.INFO, "DIM_TRUTH")}
        expected = {"off": today, "on": today, "lines": []}
        assert observed == expected, why("M-C " + rid, observed, expected)

    @pytest.mark.parametrize("row", MC_CANONICAL_ROWS, ids=[r[0] for r in MC_CANONICAL_ROWS])
    def test_pin_fix_mc_canonical_spelling_as_inc_rt1(self, monkeypatch, row):
        rid, a, b, sa, sb, value = row
        switches(monkeypatch, dim="true")
        observed = {"longevity": longevity(a, b, sa, sb)}
        expected = {"longevity": value}
        assert observed == expected, why("M-C " + rid, observed, expected)


# ======================================================================== the minors
class TestFix1Minors:
    """Adversary one's MINOR-1, MINOR-5 and MINOR-6."""

    def test_red_fix_minor5_size_separator_has_one_reading(self):
        pattern = getattr(getattr(rb, "_RT_SIZE_RE", None), "pattern", "")
        observed = {"one_reading": r"\s*-?\s*" not in pattern and r"\s*(?:-\s*)?" in pattern,
                    "sizes": {text: rb._rt_sizes(text) for text, _sizes in SIZE_TEXTS}}
        expected = {"one_reading": True, "sizes": {text: sizes for text, sizes in SIZE_TEXTS}}
        assert observed == expected, why("MINOR-5", observed, expected)

    def test_pin_fix_minor6_b_a_claim_at_the_priced_size(self, monkeypatch, caplog):
        switches(monkeypatch, text="true")
        caplog.set_level(logging.INFO)
        claim = "Priced at 25 BHD for 100ml"
        body_b = case_b(key_tradeoff=claim)
        lines = records(caplog, logging.INFO, "RESULT_TRUTH")
        body_w = case_w2(key_tradeoff=claim)
        observed = {"b_shown": shown(body_b), "b_tradeoff": tradeoffs(body_b), "b_lines": lines,
                    "w_shown": shown(body_w), "w_tradeoff": tradeoffs(body_w)}
        expected = {"b_shown": [False, True], "b_tradeoff": ["", ""],
                    "b_lines": ["RESULT_TRUTH price_claims=1 unidentified=none size_claims=0 name_claims=0 wiped=0"],
                    "w_shown": [True, True], "w_tradeoff": [claim, claim]}
        assert observed == expected, why("MINOR-6", observed, expected)

    def test_pin_fix_minor1_s1_on_equals_off_where_no_rule_fires(self, monkeypatch):
        """The early scoring_v2 build of the S1 site equals the literal's build: S1 on and off give
        the same body under the margin, single-confidence and honest-partial switches, with a
        partial metadata dict and a routed margin."""
        def rich(no_overall, **extra):
            imag = mk(IMAG, price={"amount": 30.0, "currency": "BHD", "source_method": "local_bhd",
                                   "title": "Imagination men", "url": "https://store.bh/p/imag", "size": "100ml"},
                      rating=4.2, review_count=300)
            score = mk(SCORE_A, winner_evidence=["Creed Aventus draws stronger reviewer ratings"])
            if no_overall:
                for key in ("product_0", "product_1"):
                    score["scores"][key].pop("overall", None)
            comp = mk(COMP_A, key_tradeoff="Imagination men offers a brighter citrus profile.",
                      value_context={"product_0": "A bright daily citrus.", "product_1": "A bold signature."},
                      best_for={"product_0": "Office wear.", "product_1": "Evenings."},
                      specs_comparison={"product_0_advantages": ["Brighter opening"],
                                        "product_1_advantages": ["Longer wear"], "similar": ["Both are EDP"]},
                      personalized_insights=[{"focus_area": "longevity", "product_index": 1,
                                              "insight": "Lasts all day."}])
            return build(imag, mk(AVENTUS), score, comp, product_categories=["fragrances", "fragrances"], **extra)

        inputs = {
            "rich_no_overall": lambda: rich(True),
            "rich_partial_no_overall": lambda: rich(True, metadata={"partial": True}),
            "rich_routed_margin": lambda: rich(True, _single_margin=True),
            "rich_partial_routed_margin": lambda: rich(False, metadata={"partial": True}, _single_margin=True),
            "unpriced_no_trigger": lambda: build(
                mk(IMAG), mk(AVENTUS), mk(SCORE_A),
                mk(COMP_A, key_tradeoff="Imagination men offers a brighter citrus profile.")),
        }
        envs = {"margin": {MARGIN: "true"}, "single_conf": {SINGLE_CONF: "true"},
                "honest_partial": {HONEST_PARTIAL: "true"},
                "all_three": {MARGIN: "true", SINGLE_CONF: "true", HONEST_PARTIAL: "true"}}
        observed, expected = {}, {}
        for env_name, env in envs.items():
            for input_name, builder in inputs.items():
                key = "%s/%s" % (env_name, input_name)
                switches(monkeypatch, extra=env)
                expected[key] = body_digest(builder())
                switches(monkeypatch, text="true", extra=env)
                observed[key] = body_digest(builder())
        assert observed == expected, why("MINOR-1", observed, expected)


# ======================================================================== OFF identity
OFF_INPUTS = (
    ("fix_off_t3_common_word", lambda: t3_case("Carolina Herrera", "Carolina Herrera Good Girl",
                                               ["Good longevity in the Gulf heat", "Confirmed Bahrain shop price"])),
    ("fix_off_b_a_c", lambda: b_a_c_case("Carolina Herrera", "Carolina Herrera Good Girl",
                                         ["Good value at the confirmed Bahrain price"], "Good Girl opens brighter.")),
    ("fix_off_gulf_amount", lambda: case_b(key_tradeoff="KD 24.750 for the 100 ml.")),
    ("fix_off_idiom", lambda: case_b(key_tradeoff="Avoid it at all costs if you dislike powdery iris.")),
    ("fix_off_recall", lambda: case_b(key_tradeoff="Bang for buck, it is the stronger pick of the pair.")),
    ("fix_off_kd_name", lambda: build(mk(NIKE_KD), mk(NIKE_LB), mk(SCORE_F), mk(COMP_KD), category="fashion")),
    ("fix_off_priced_size", lambda: case_w2(key_tradeoff="Priced at 25 BHD for 100ml")),
    ("fix_off_hour_dims", lambda: [longevity("8h-10h", "8-10 hours", 72.9, 69.5),
                                   longevity("8-10 hours", "8 hours", 69.5, 72.9)]),
)


class TestFix1OffIdentity:
    """With the three switches off the new inputs build the same body under every OFF spelling and
    with every INC-RT1 symbol poisoned (so no INC-RT1 code runs): byte-identical by construction."""

    @pytest.mark.parametrize("row", OFF_INPUTS, ids=[r[0] for r in OFF_INPUTS])
    def test_pin_fix_off_identity_new_inputs(self, monkeypatch, caplog, row):
        rid, builder = row
        caplog.set_level(logging.INFO)
        switches(monkeypatch)
        base = body_digest(builder())
        observed = {}
        for spelling in OFF_SPELLINGS:
            switches(monkeypatch, text=spelling, dim=spelling, size=spelling)
            observed[spelling] = body_digest(builder())
        switches(monkeypatch)
        poisoned = poison_inc_rt1(monkeypatch)
        observed["poisoned"] = body_digest(builder())
        observed["lines"] = [line for level in (logging.INFO, logging.WARNING)
                             for word in ("RESULT_TRUTH", "DIM_TRUTH") for line in records(caplog, level, word)]
        observed["symbols_poisoned"] = len(poisoned) > 20
        expected = {s: base for s in OFF_SPELLINGS}
        expected.update({"poisoned": base, "lines": [], "symbols_poisoned": True})
        assert observed == expected, why("OFF " + rid, observed, expected)
