"""INC-PCT1: the price percentage, the price row and the value row tell the truth about a pair
of two bottle sizes (spec INC-PCT1 V1.1, section 6: RED rows B01-B20, pins P01-P09; B19 and B20 from the fix round).

ENABLE_PRICE_PCT_TRUTH (default OFF, the house boolean idiom, read ONCE per compute_scores call)
stamps scoring_result["price_basis"]: {"mode": "per_ml", "sizes_ml": [sa, sb], "amounts": [pa, pb]}
when two fragrance prices in one currency carry two different known bottle sizes (the INC-RT1
reader order: price.size_ml, else the listing's own strict ml token; never the typed size), else
{"mode": "raw"}. Every later site follows the stamp, never the switch:
  scores   price_cmp (price / size) ranks the pair; tiers, badges and budget stay per bottle; in
           per-ml mode the bottle volume is a plain present field in BOTH spec scorers
  dims     the price row "BHD d less per 100 ml"; the value words "... value per ml ..."
  verdict  R1 "{W} comes in N% cheaper." / R2 "{W} carries a N% price premium for the upgrade."
           (the premium now on the runner's, cheaper, base) / R3, R4 the same "per ml" / R5 "{R}
           stays N% lighter on the wallet." / R6 the same "per ml"; the candidate magnitude stays
           (hi - lo) / hi over the basis amounts; every N by Decimal ROUND_HALF_UP
  rebuild  the INC-RT1 step 6 rebuild for an unidentified side follows the same stamp

Row classes: test_b* fail at the base on an AssertionError only (every new module name is read
through getattr(..., None); every new keyword is asserted in inspect.signature(...) before the
call); each ends in ONE assertion over a dict that also holds its preconditions. test_p* pass at
the base and after (P02, P03 and P05 check their stamp or live per-ml half only where
pair_price_basis / the new keyword exists). Hermetic: no network, no store, no model call; the
autouse fixture deletes every ENABLE_* name (the switches the exercised functions read are listed
in READ_SWITCHES) and the scoring knobs, and resets the two process-cached readers. Rule P:
invented houses and names, hosts under the reserved endings .example and .test. Pure ASCII, LF.
"""
from __future__ import annotations

import inspect
import logging
import os
import re

import pytest

# Every app module the exercised paths import lazily is imported here, at collection, so no app
# module is first imported inside a row (an import-time load_dotenv(override=True) would re-set
# .env values after the fixture ran; the INC-RT1 file's rule).
from app.models import scoring_v2 as sv2_models
from app.services import price_service as ps
from app.services import response_builder as rb
from app.services import scoring_service as ss
from app.services import structured_comparison_service as _scs  # noqa: F401  (_build_scoring_v2 imports it lazily)
from app.services import text_sanitize as _text_sanitize  # noqa: F401  (compute_scores imports it lazily)

# ------------------------------------------------------------------ switches and environment
SWITCH = "ENABLE_PRICE_PCT_TRUTH"
SFN = "ENABLE_SPEC_FIELD_NORM"
# The switches the exercised functions read (scoring_service.py and response_builder.py at
# 2a956d5e, plus the new one and the price-module readers); every other ENABLE_* name is deleted
# by the fixture as well.
READ_SWITCHES = (
    SWITCH, SFN, "ENABLE_DIM_WINNER_TRUTH", "ENABLE_RESULT_TEXT_TRUTH",
    "ENABLE_BUNDLE_C_SCORING", "ENABLE_MISSING_DIM_RENORM", "ENABLE_VALUE_DIM_PARTIAL_SIGNAL",
    "ENABLE_TIE_IS_NOT_MISSING", "ENABLE_BEHAVIORAL_DIM_TRANSLATION", "ENABLE_CATEGORY_VALUE_BADGE",
    "ENABLE_CONFIDENCE_FACTCHECK_WIRING", "ENABLE_RELIABILITY_UNCHECKED_ABSENCE",
    "ENABLE_CONFIDENCE_SINGLE_COMPUTATION", "ENABLE_FACTCHECK_SHOPPING_KEY", "ENABLE_YOUTUBE_SOURCE",
    "ENABLE_HONEST_PARTIAL_SCORING", "ENABLE_SINGLE_VERDICT_MARGIN", "ENABLE_SPEC_SIZE_NO_WINNER",
    "ENABLE_GPT_WINNER", "ENABLE_WINNER_PROSE_RECONCILE", "ENABLE_PRICED_SIZE_TRUTH",
    "ENABLE_PRICE_NOT_LOST",
)
# The non-ENABLE names the scoring module and the builder read.
KNOBS = (
    "DISABLE_DIM_NORM_DAMPENING", "WINNER_DIM_GAP_TOLERANCE", "WINNER_PRICE_AUTHORITY_POINTS",
    "WINNER_VALUE_WEIGHT_SCALE", "DEBUG_STAGE_TIMINGS", "EVAL_CAPTURE_DEBUG", "WARMER_CONTEXT",
)
ON_VALUES = ("true", "TRUE", " on ", "1", "yes")
OFF_VALUES = (None, "", "false", "0", "off", "garbage")


@pytest.fixture(autouse=True)
def _hermetic(monkeypatch):
    for name in list(os.environ):
        if name.startswith("ENABLE_") or name in KNOBS:
            monkeypatch.delenv(name, raising=False)
    for name in READ_SWITCHES + KNOBS:
        monkeypatch.delenv(name, raising=False)
    # Process-cached readers: None makes them re-read the cleared environment (restored after).
    monkeypatch.setattr(ss, "_BUNDLE_C_SCORING_FLAG", None)
    monkeypatch.setattr(rb, "_FACTUAL_VERDICT_DIAG_FLAG", None)
    yield


def _set(mp, name, value):
    if value is None:
        mp.delenv(name, raising=False)
    else:
        mp.setenv(name, value)


def _switch(mp, value):
    _set(mp, SWITCH, value)


def _sfn(mp, state):
    _set(mp, SFN, "true" if state == "on" else None)


# ------------------------------------------------------------------ the invented pairs
N0 = "Testhouse Alpha Ember Nine EDP 200ml"
N1 = "Testhouse Beta Quiet Harbour EDP 100ml"
T0 = "Testhouse Alpha Ember Nine EDP"      # A0's listing titles: no ml token
T1 = "Testhouse Beta Quiet Harbour EDP"
N1_100 = "Testhouse Beta Quiet Harbour EDP 100ml"
N0_100 = "Testhouse Alpha Ember Nine EDP 100ml"
S0 = "Testhouse Gamma Still Water Serum 200ml"
S1 = "Testhouse Delta Soft Mist Serum 50ml"
URL0 = "https://shop-a.example/p/ember-nine-200"
URL1 = "https://shop-b.test/p/quiet-harbour-100"
_NAME = object()  # the listing title defaults to the side's name

SPECS_V0 = {"scent_family": "Woody", "longevity": "8 hours", "volume": "200ml", "concentration": "Eau de Parfum"}
SPECS_V1 = {"scent_family": "Woody", "longevity": "12 hours", "volume": "100ml", "concentration": "Eau de Parfum"}
SPECS_Q1 = dict(SPECS_V0, volume="100ml")  # B12: differs from SPECS_V0 in volume only
SPEC_DIMS = ("character_score", "longevity_score", "wear_value_score")  # spec, spec_secondary, value


def _side(name, amount, *, title=_NAME, size=None, url=URL0, rating=None, specs=None, category="fragrances"):
    price = {"amount": amount, "currency": "BHD", "source_method": "page_scrape", "url": url}
    title = name if title is _NAME else title
    if title is not None:
        price["title"] = title
    if size is not None:
        price["size"] = size
    side = {"name": name, "brand": "Testhouse", "category": category, "price": price}
    if rating is not None:
        side["rating"] = rating
    if specs is not None:
        side["specs"] = dict(specs)
    return side


def pair(a0, a1, *, sizes=("200ml", "100ml"), titles=(_NAME, _NAME), names=(N0, N1),
         ratings=(None, None), specs=(None, None), category="fragrances"):
    """Two fresh product dicts (slot 0, slot 1), price title = name unless given."""
    return [
        _side(names[0], a0, title=titles[0], size=sizes[0], url=URL0, rating=ratings[0], specs=specs[0],
              category=category),
        _side(names[1], a1, title=titles[1], size=sizes[1], url=URL1, rating=ratings[1], specs=specs[1],
              category=category),
    ]


def pair_a(amount0=29.9, **kw):
    """A: 29.900 BHD / 200 ml (slot 0) against 10.000 BHD / 100 ml (slot 1)."""
    return pair(amount0, 10.0, **kw)


def pair_a0(**kw):
    """A0: A with no ml token in either price (the names keep theirs)."""
    return pair(29.9, 10.0, sizes=(None, None), titles=(T0, T1), **kw)


def pair_f():
    """F: 25.000 / 200 ml against 15.000 / 100 ml (the 200 ml is cheaper per ml)."""
    return pair(25.0, 15.0)


def pair_g():
    """G: 24.000 / 200 ml against 16.000 / 100 ml, real ratings 4.0 / 4.0."""
    return pair(24.0, 16.0, ratings=(4.0, 4.0))


def pair_v():
    """V: 20.000 / 200 ml against 10.000 / 100 ml (a per-ml tie); specs differ in volume and longevity."""
    return pair(20.0, 10.0, specs=(SPECS_V0, SPECS_V1))


def pair_t():
    """T: 95.000 / 200 ml (premium) against 60.000 / 100 ml (mid): a tier pair per bottle that per ml
    (0.475, 0.600) would be budget / budget (the P06 discriminator for tiers moved to per ml)."""
    return pair(95.0, 60.0)


def pended_pair():
    """P02: A with slot 0's price pended for size (amount None, the reconcile's own shape)."""
    products = pair_a()
    products[0]["price"] = ps.make_pending_price(currency="BHD", reason="size_mismatch", size="200ml")
    return products


RAW = {"mode": "raw"}


def _per_ml(a0, a1):
    return {"mode": "per_ml", "sizes_ml": [200, 100], "amounts": [a0, a1]}


STAMP_A = _per_ml(29.9, 10.0)
STAMP_F = _per_ml(25.0, 15.0)
STAMP_G = _per_ml(24.0, 16.0)
STAMP_V = _per_ml(20.0, 10.0)

LINE1_B01 = N0 + " carries a 50% price premium per ml."
LINE1_67 = N0 + " carries a 67% price premium for the upgrade."
LINE2_67 = N1 + " stays 67% lighter on the wallet."
PRICE_BASIS_LINE = "PRICE_BASIS mode=per_ml sizes_ml=200,100 raw_winner=1 per_ml_winner=1"
VALUE_WORDS_TODAY_A = "Substantially stronger value on the other side"

# ------------------------------------------------------------------ the guards of P05
# The client's FactualVerdict guard (SmartCompareApp/src/components/results/_deltaText.ts at
# 2a956d5e), copied: SCORE_INTERNALS_RE and POINT_MATH_RE, case-insensitive.
SCORE_INTERNALS_RE = re.compile(
    r"\b\d+(?:\.\d+)?[-\s]?(?:point|pt)s?\b|\bscore of \d+|\b\d+/100\b|\boverall score\b", re.I)
POINT_MATH_RE = re.compile(r"\b\d+(?:\.\d+)?[-\s]*(?:pt|pts|point|points)\b", re.I)
VALUE_WORDS_PER_ML = (
    "Comparable value per ml", "Nearly identical value per ml",
    "Slightly higher value per ml here", "Slightly higher value per ml on the other side",
    "Noticeably more value per ml here", "Noticeably more value per ml on the other side",
    "Substantially stronger value per ml", "Substantially stronger value per ml on the other side",
)
CROSS_TIER_PREFIX = "Across tiers " + chr(0x2014) + " "  # today's prefix (an em dash, built: ASCII source)
NEW_TEXTS = (
    N0 + " comes in 67% cheaper.",                          # R1 (form unchanged)
    N0 + " carries a 199% price premium for the upgrade.",  # R2 (the fixed base)
    N0 + " comes in 17% cheaper per ml.",                   # R3
    N0 + " carries a 50% price premium per ml.",            # R4
    N1 + " stays 67% lighter on the wallet.",               # R5 (form unchanged)
    N1 + " stays 33% lighter on the wallet per ml.",        # R6
    N0 + " pulls ahead on Price per ml.",                   # line2 anchor, per-ml view (fix round)
    N0 + " pulls ahead on Value per ml.",                   # line2 anchor, per-ml view (fix round)
    "BHD 4.95 less per 100 ml", "BHD 4 less per 100 ml", "BHD 0.5 less per 100 ml",
) + VALUE_WORDS_PER_ML + tuple(CROSS_TIER_PREFIX + w[0].lower() + w[1:] for w in VALUE_WORDS_PER_ML)
DIM_FIELDS = ("key", "label", "score_a", "score_b", "delta_text", "confidence", "is_core")


# ------------------------------------------------------------------ helpers
def _score(products):
    return ss.ScoringService().compute_scores(products)


def _verdict(products, scoring_result, winner=0, dims=None):
    return rb._build_factual_verdict(products, scoring_result, winner, dims or []) or {}


def _ppb(products, category="fragrances"):
    """pair_price_basis(products, category), or None where it does not exist (the base)."""
    fn = getattr(ss, "pair_price_basis", None)
    return fn(products, category) if fn is not None else None


def _green():
    return getattr(ss, "pair_price_basis", None) is not None


def _params(fn):
    return inspect.signature(fn).parameters


def _dim(dims, key):
    for d in dims or []:
        if isinstance(d, dict) and d.get("key") == key:
            return d
    return {}


def _bd(result, i):
    return result["scores"]["product_%d" % i]["breakdown"]


def _tiers(result):
    return (result.get("price_tiers"), result.get("price_tiers_by_index"), result.get("is_cross_tier"))


def _keys(obj):
    out = set()
    if isinstance(obj, dict):
        for k, v in obj.items():
            out.add(k)
            out |= _keys(v)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            out |= _keys(v)
    return out


def _records(caplog, prefix):
    out = []
    for record in caplog.records:
        if record.levelno != logging.INFO:
            continue
        try:
            message = record.getMessage()
        except Exception:  # noqa: BLE001 - a foreign record that cannot format is not ours
            continue
        if message.startswith(prefix):
            out.append(message)
    return out


def _why(row, observed, expected):
    """First line: the row and the differing keys; then each difference."""
    keys = sorted((k for k in set(observed) | set(expected) if observed.get(k) != expected.get(k)), key=str)
    lines = ["%s: differs on %s" % (row, [str(k) for k in keys])]
    for k in keys:
        lines.append("  %s: got %r, want %r" % (k, observed.get(k), expected.get(k)))
    return "\n".join(lines)


# ====================================================================== RED rows (switch on unless named)
def test_b01_owner_pair_premium_per_ml():
    """B01 (W05 no "per ml"; W07 float round). The owner's pair per ml, winner the 200 ml:
    w = 29.9/200 = 0.1495, r = 10/100 = 0.1000 BHD per ml; the winner is dearer per ml
    (29.9*100 = 2990 > 10*200 = 2000), so R4 on the runner's (cheaper) per-ml base, in Decimal:
      100 * (2990 - 2000) / 2000 = 49.5 -> ROUND_HALF_UP 50
    (in floats 29.9*100 lands just under 2990, so a float round gives 49: the spec's note).
    Base: "67% ... for the upgrade" (19.9 / 29.9 on the dearer base)."""
    observed = {"stamp": _ppb(pair_a()),
                "line1": _verdict(pair_a(), {"price_basis": STAMP_A}).get("line1")}
    expected = {"stamp": STAMP_A, "line1": LINE1_B01}
    assert observed == expected, _why("B01", observed, expected)


def test_b02_no_price_sizes_stay_raw_on_the_cheaper_base(monkeypatch):
    """B02 (W01 premium on the dearer base; W02 the typed size from the name). A0: the names
    carry 200ml / 100ml, neither price does, so compute_scores stamps raw; R2 takes the premium
    on the runner's (cheaper) price: 100 * (29.9 - 10) / 10 = 199. Base: no stamp, 67."""
    _switch(monkeypatch, "true")
    result = _score(pair_a0())
    observed = {"stamp": result.get("price_basis"), "line1": _verdict(pair_a0(), result).get("line1")}
    expected = {"stamp": RAW, "line1": N0 + " carries a 199% price premium for the upgrade."}
    assert observed == expected, _why("B02", observed, expected)


def test_b03_equal_price_sizes_stay_raw(monkeypatch):
    """B03 (W01, W02). Both PRICES say 100ml (no title; the names still carry 200ml / 100ml):
    the sizes are equal, so the stamp is raw and line1 is R2 on the fixed base, 199 (as B02)."""
    _switch(monkeypatch, "true")

    def products():
        return pair(29.9, 10.0, sizes=("100ml", "100ml"), titles=(None, None))

    result = _score(products())
    observed = {"stamp": result.get("price_basis"), "line1": _verdict(products(), result).get("line1")}
    expected = {"stamp": RAW, "line1": N0 + " carries a 199% price premium for the upgrade."}
    assert observed == expected, _why("B03", observed, expected)


def test_b04_flip_pair_cheaper_per_ml_rounds_half_up():
    """B04 (W17 int() truncation). F: 25.000 / 200 ml (winner) against 15.000 / 100 ml.
    Per ml w = 25/200 = 0.125, r = 15/100 = 0.150: the winner is cheaper per ml
    (25*100 = 2500 <= 15*200 = 3000), R3 on the runner's (dearer) per-ml base:
      100 * (3000 - 2500) / 3000 = 16.67 -> ROUND_HALF_UP 17 (int() gives 16).
    Magnitude (0.150 - 0.125) / 0.150 = 0.167, the only candidate. Base: raw 25 > 15, so
    "carries a 40% price premium for the upgrade."."""
    observed = {"stamp": _ppb(pair_f()),
                "line1": _verdict(pair_f(), {"price_basis": STAMP_F}).get("line1")}
    expected = {"stamp": STAMP_F, "line1": N0 + " comes in 17% cheaper per ml."}
    assert observed == expected, _why("B04", observed, expected)


def test_b05_price_row_caption_per_100_ml():
    """B05 (W11 caption per ml, not per 100 ml). _dim_price on the stamp:
    A: 29.9*100 = 2990 > 10*200 = 2000, slot 1 is cheaper per ml;
       d = |2990 - 2000| * 100 / (200*100) = 4.95 -> "BHD 4.95 less per 100 ml";
       ratio = 0.1000/0.1495 = 0.669, loser raw 50 + 30*0.669 = 70.07 -> calibrated 80, the
       winner 80 -> 85: score_b 85 > score_a 80.
    G: 24*100 = 2400 < 16*200 = 3200, slot 0 is cheaper per ml;
       d = |2400 - 3200| * 100 / 20000 = 4 -> "BHD 4 less per 100 ml" (no trailing zeros);
       ratio = 0.12/0.16 = 0.75, loser 72.5 -> 81: score_a 85 > score_b 81.
    Raw (no stamp, or the raw stamp), G: 16 < 24, "BHD 8 less", score_b 85 > score_a 80 (today).
    Base: _dim_price has no price_basis keyword."""
    assert "price_basis" in _params(ss._dim_price), "B05: _dim_price takes no price_basis keyword"
    a = ss._dim_price(pair_a(), price_basis=STAMP_A)
    g = ss._dim_price(pair_g(), price_basis=STAMP_G)
    g_none = ss._dim_price(pair_g())
    g_raw = ss._dim_price(pair_g(), price_basis=RAW)
    observed = {
        "A": (a.get("delta_text"), a.get("score_b") > a.get("score_a")),
        "G": (g.get("delta_text"), g.get("score_a") > g.get("score_b")),
        "G none": (g_none.get("delta_text"), g_none.get("score_b") > g_none.get("score_a")),
        "G raw": (g_raw.get("delta_text"), g_raw.get("score_b") > g_raw.get("score_a")),
    }
    expected = {
        "A": ("BHD 4.95 less per 100 ml", True),
        "G": ("BHD 4 less per 100 ml", True),
        "G none": ("BHD 8 less", True),
        "G raw": ("BHD 8 less", True),
    }
    assert observed == expected, _why("B05", observed, expected)


def test_b06_compute_scores_stamps_and_ranks_per_ml(monkeypatch):
    """B06 (W18 price_cmp read when only one side has it). G with no specs: the value dim
    (wear_value_score) falls back to the price score when the spec signal is missing
    (_compute_value_score), so it shows the price signal alone. Switch on: price_cmp
    24/200 = 0.12 and 16/100 = 0.16, min-max: slot 0 100.0, slot 1 30.0. Switch off: raw 24 and
    16: slot 0 30.0, slot 1 100.0. _normalize_price reads price_cmp only when EVERY entry carries
    one: both -> 100.0 for slot 0; one -> today's price_raw answer, 30.0. Base: no stamp."""
    svc = ss.ScoringService()
    _switch(monkeypatch, "true")
    on = _score(pair_g())
    _switch(monkeypatch, None)
    off = _score(pair_g())
    observed = {
        "stamp": on.get("price_basis"),
        "on": (_bd(on, 0)["wear_value_score"], _bd(on, 1)["wear_value_score"]),
        "off": (_bd(off, 0)["wear_value_score"], _bd(off, 1)["wear_value_score"]),
        "both carry price_cmp": svc._normalize_price(
            [{"price_raw": 24.0, "price_cmp": 0.12}, {"price_raw": 16.0, "price_cmp": 0.16}], 0),
        "one carries price_cmp": svc._normalize_price(
            [{"price_raw": 24.0, "price_cmp": 0.12}, {"price_raw": 16.0}], 0),
    }
    expected = {"stamp": STAMP_G, "on": (100.0, 30.0), "off": (30.0, 100.0),
                "both carry price_cmp": 100.0, "one carries price_cmp": 30.0}
    assert observed == expected, _why("B06", observed, expected)


def test_b07_value_words_per_ml():
    """B07 (W12 value words without "per ml"). _dim_value on G, real ratings 4.0 / 4.0:
    per ml: va = 4.0*200/24 = 33.33, vb = 4.0*100/16 = 25.00; gap = 8.33/33.33 = 0.25 (the
      0.15..0.35 bucket), va > vb -> "Noticeably more value per ml here";
      score_a = calibrate(50 + 35*1) = 88 > score_b = calibrate(50 + 35*0.75) = 83.
    raw: va = 4/24 = 0.1667, vb = 4/16 = 0.25; gap = 0.0833/0.25 = 0.333 ->
      "Noticeably more per dinar on the other side"; score_b 88 > score_a 82 (today).
    build_dimensions_v2 hands the stamp on (G is budget / budget: no cross-tier prefix).
    Base: _dim_value has no price_basis keyword."""
    assert "price_basis" in _params(ss._dim_value), "B07: _dim_value takes no price_basis keyword"
    per_ml = ss._dim_value(pair_g(), is_cross_tier=False, price_basis=STAMP_G)
    raw = ss._dim_value(pair_g(), is_cross_tier=False)
    via = _dim(ss.build_dimensions_v2(pair_g(), {"price_basis": STAMP_G}, "fragrances"), "value")
    observed = {
        "per ml": (per_ml.get("delta_text"), per_ml.get("score_a") > per_ml.get("score_b")),
        "raw": (raw.get("delta_text"), raw.get("score_b") > raw.get("score_a")),
        "build_dimensions_v2": via.get("delta_text"),
    }
    expected = {
        "per ml": ("Noticeably more value per ml here", True),
        "raw": ("Noticeably more per dinar on the other side", True),
        "build_dimensions_v2": "Noticeably more value per ml here",
    }
    assert observed == expected, _why("B07", observed, expected)


def test_b08_line2_lighter_per_ml():
    """B08. A with the stamp, no dims, so line2 is the price fallback: the runner is cheaper per
    ml (10*200 = 2000 < 29.9*100 = 2990), R6 on the winner's (dearer) per-ml base:
      100 * (2990 - 2000) / 2990 = 33.11 -> 33.
    Base: "stays 67% lighter on the wallet." (19.9 / 29.9)."""
    observed = {"stamp": _ppb(pair_a()),
                "line2": _verdict(pair_a(), {"price_basis": STAMP_A}).get("line2")}
    expected = {"stamp": STAMP_A, "line2": N1 + " stays 33% lighter on the wallet per ml."}
    assert observed == expected, _why("B08", observed, expected)


def test_b09_switch_read_per_call(monkeypatch):
    """B09. One process: off, on, off through compute_scores and the builder: stamp absent,
    present, absent; line1 67 for the upgrade / 50 per ml / 67 for the upgrade."""
    observed, expected = {}, {}
    for step, (value, stamp, line1) in enumerate(((None, None, LINE1_67), ("true", STAMP_A, LINE1_B01),
                                                  (None, None, LINE1_67))):
        _switch(monkeypatch, value)
        result = _score(pair_a())
        observed["%d %r" % (step, value)] = (result.get("price_basis"), _verdict(pair_a(), result).get("line1"))
        expected["%d %r" % (step, value)] = (stamp, line1)
    assert observed == expected, _why("B09", observed, expected)


def test_b10_switch_truthy_values(monkeypatch):
    """B10. "true", "TRUE", " on ", "1", "yes" each turn the switch on: the stamp is present (and
    the reader, where it exists, says True). Base: no stamp."""
    reader = getattr(ss, "price_pct_truth_enabled", None)
    observed, expected = {}, {}
    for value in ON_VALUES:
        _switch(monkeypatch, value)
        observed[repr(value)] = (_score(pair_a()).get("price_basis"), reader() if reader is not None else None)
        expected[repr(value)] = (STAMP_A, True)
    assert observed == expected, _why("B10", observed, expected)


def test_b11_volume_not_counted_twice_winner(monkeypatch):
    """B11 (W08 the volume merit kept in _score_specs in per-ml mode). V, ENABLE_SPEC_FIELD_NORM
    off, no reviews, no fact check, both prices page_scrape (no authority delta). The ten scoring
    fragrance fields hold scent_family, longevity, volume, concentration (coverage 0.4, no
    penalty). Weights: character .25, longevity .25, projection .15, versatility .15,
    wear_value .10, presentation .10; projection / versatility / presentation are 50 on both sides.
    V1.1 (volume a present field): spec sums (1 + 8 + 1 + 1)/4 = 2.75 and (1 + 12 + 1 + 1)/4 = 3.75
      (gap 1.0/3.75 = 0.27, well past the 0.08 tie band); price per ml 0.1 = 0.1 -> 75 / 75; the
      12 hours side leads character, longevity and value: winner 1 (the adversary read 57.0 against
      61.6).
    W08 (volume merit kept): sums (1 + 8 + 200 + 1)/4 = 52.5 and (1 + 12 + 100 + 1)/4 = 28.5:
      character leans to the 200 ml, longevity swaps to the 12 hours side, value leans to the
      200 ml: winner 0 (the helper's first design used 9 hours, a 0.2 margin; the lane widened it).
    Base: no stamp (the base winner is 1 as well)."""
    _switch(monkeypatch, "true")
    result = _score(pair_v())
    observed = {"stamp": result.get("price_basis"), "winner_index": result.get("winner_index")}
    expected = {"stamp": STAMP_V, "winner_index": 1}
    assert observed == expected, _why("B11", observed, expected)


def test_b12_volume_only_pair_ties_in_both_spec_scorers(monkeypatch):
    """B12 (W08 under SFN off; W09 the merit kept in _score_specs_fields, SFN on). Prices of V
    (a per-ml tie, 0.1 = 0.1), specs equal but for volume 200ml / 100ml.
    V1.1, SFN off: both sums (1 + 8 + 1 + 1)/4 = 2.75, a tie -> 65 / 65 -> the tied spec array
      collapses to 50 / 50 (spec missing); longevity (spec_secondary, no reviews) 50 / 50; value
      = the price score 75 / 75. Every spec-derived value equal.
    V1.1, SFN on: per-field map {scent_family 1, longevity 8, volume 1, concentration 1} on both
      sides, each field 0.5, mean 0.5 * (0.5 + 4/10) = 0.45 / 0.45: the same tie and collapse.
    W08 (SFN off): 52.5 against 27.5 -> character 73.6 / 56.4. W09 (SFN on): the volume field
      200 against 100 rates 0.728 / 0.272 -> 0.501 against 0.399: unequal. Base: no stamp."""
    _switch(monkeypatch, "true")
    observed, expected = {}, {}
    for state in ("off", "on"):
        _sfn(monkeypatch, state)
        result = _score(pair(20.0, 10.0, specs=(SPECS_V0, SPECS_Q1)))
        side0 = tuple(_bd(result, 0)[d] for d in SPEC_DIMS)
        side1 = tuple(_bd(result, 1)[d] for d in SPEC_DIMS)
        observed["SFN " + state] = (result.get("price_basis"), side0 == side1, side0, side1)
        expected["SFN " + state] = (STAMP_V, True, side0, side0)
    assert observed == expected, _why("B12", observed, expected)


def test_b13_result_text_rebuild_follows_the_stamp(monkeypatch):
    """B13 (W14 the rebuild ignores the stamp). INC-RT1 step 6 with side 1 unidentified rebuilds
    the verdict with no dims; with price_basis it is B01's line1 (line2 blanked: the runner is the
    unidentified side). The caller (_build_scoring_v2) hands it the stamp it read: no fault mark,
    the same line1, line2 blank. Base: _rt_scoring_step has no price_basis keyword."""
    assert "price_basis" in _params(rb._rt_scoring_step), "B13: _rt_scoring_step takes no price_basis keyword"
    rt = {"unidentified": frozenset({1})}
    _dims, verdict, evidence = rb._rt_scoring_step([], {"line1": "x", "line2": "y"}, [], rt, pair_a(), 0,
                                                   price_basis=STAMP_A)
    _switch(monkeypatch, "true")
    result = _score(pair_a())
    rt_caller = {"unidentified": frozenset({1})}
    sv2 = rb._build_scoring_v2(pair_a(), result, "fragrances", 0, _rt=rt_caller) or {}
    fv = sv2.get("factual_verdict") or {}
    observed = {"step": ((verdict or {}).get("line1"), (verdict or {}).get("line2"), evidence),
                "stamp": result.get("price_basis"),
                "caller": (fv.get("line1"), fv.get("line2"), rt_caller.get("scoring_fault"))}
    expected = {"step": (LINE1_B01, "", []), "stamp": STAMP_A, "caller": (LINE1_B01, "", None)}
    assert observed == expected, _why("B13", observed, expected)


def test_b14_price_basis_info_line(monkeypatch, caplog):
    """B14 (W16 the INFO line in raw mode). Exactly one plain-words INFO line per compute_scores
    call in per-ml mode: A's raw winner is slot 1 (10 < 29.9) and so is its per-ml winner
    (10*200 = 2000 < 29.9*100 = 2990). None for A0 (raw) or with the switch off."""
    caplog.set_level(logging.INFO)
    observed = {}
    for label, value, make in (("A on", "true", pair_a), ("A0 on", "true", pair_a0), ("A off", None, pair_a)):
        _switch(monkeypatch, value)
        caplog.clear()
        _score(make())
        observed[label] = _records(caplog, "PRICE_BASIS")
    expected = {"A on": [PRICE_BASIS_LINE], "A0 on": [], "A off": []}
    assert observed == expected, _why("B14", observed, expected)


def test_b15_builder_follows_the_stamp_not_the_switch():
    """B15 (W04 the builder reads the switch). The switch is unset; the stamp of A is present:
    the verdict is B01's and the price row (build_dimensions_v2 never reads the switch either) is
    "BHD 4.95 less per 100 ml" (B05's arithmetic). Base: 67 for the upgrade, "BHD 19.9 less"."""
    fv = _verdict(pair_a(), {"price_basis": STAMP_A})
    dims = ss.build_dimensions_v2(pair_a(), {"price_basis": STAMP_A}, "fragrances")
    observed = {"switch": os.environ.get(SWITCH), "line1": fv.get("line1"),
                "price row": _dim(dims, "price").get("delta_text")}
    expected = {"switch": None, "line1": LINE1_B01, "price row": "BHD 4.95 less per 100 ml"}
    assert observed == expected, _why("B15", observed, expected)


def test_b16_price_magnitude_keeps_its_scale():
    """B16 (W06 the magnitude on the premium base). A with the stamp and a longevity dim that
    _top_dim_candidate ranks (not price, reviews or value), slot 0 ahead by 40: magnitude 0.40.
    The per-ml price magnitude (hi - lo)/hi = (0.1495 - 0.1000)/0.1495 = 0.331 loses to it; on
    the premium base (0.1495 - 0.1000)/0.1000 = 0.495 it would win, and so does today's raw
    19.9/29.9 = 0.666 (the base: "67% ... for the upgrade")."""
    dims = [{"key": "longevity", "label": "Longevity", "score_a": 85, "score_b": 45, "delta_text": "9h vs 8h",
             "confidence": "medium", "is_core": False, "winner": 0}]
    observed = {"stamp": _ppb(pair_a()),
                "line1": _verdict(pair_a(), {"price_basis": STAMP_A}, 0, dims).get("line1")}
    expected = {"stamp": STAMP_A, "line1": N0 + " leads on Longevity."}
    assert observed == expected, _why("B16", observed, expected)


def test_b17_no_raw_saving_claim_on_a_per_ml_pair():
    """B17 (W13 the raw line2 fallback on a per-ml pair). F, winner 0, no dims, no ratings: the
    runner is NOT cheaper per ml (15*200 = 3000 > 25*100 = 2500), so no price fallback and line2
    is the neutral line. Base: raw 15 < 25, "stays 40% lighter on the wallet."."""
    observed = {"stamp": _ppb(pair_f()),
                "line2": _verdict(pair_f(), {"price_basis": STAMP_F}).get("line2")}
    expected = {"stamp": STAMP_F, "line2": N1 + " stays in the conversation as a close alternative."}
    assert observed == expected, _why("B17", observed, expected)


def test_b18_stale_stamp_falls_back_to_raw():
    """B18 (W15 no amounts guard). The stamp of A (amounts 29.9, 10.0) but slot 0 now shows
    27.500: the stamp no longer describes the shown prices, so the raw forms:
      line1 R2: 100 * (27.5 - 10) / 10 = 175; line2 R5: 100 * (27.5 - 10) / 27.5 = 63.6 -> 64.
    Without the guard: per ml 100 * (27.5*100 - 10*200) / (10*200) = 37.5 -> "38% ... per ml".
    Base: "64% price premium for the upgrade" (17.5 / 27.5)."""
    fv = _verdict(pair_a(27.5), {"price_basis": STAMP_A})
    observed = {"stamp of the stamped prices": _ppb(pair_a()), "line1": fv.get("line1"), "line2": fv.get("line2")}
    expected = {"stamp of the stamped prices": STAMP_A,
                "line1": N0 + " carries a 175% price premium for the upgrade.",
                "line2": N1 + " stays 64% lighter on the wallet."}
    assert observed == expected, _why("B18", observed, expected)


def test_b19_true_per_ml_tie_is_a_tie(monkeypatch, caplog):
    """B19 (the adversary's M1; W19 the float division back). 10.800 BHD for 90 ml against 12.000 BHD
    for 100 ml: both exactly 0.120 BHD per ml (10.8 * 100 = 1080 = 12.0 * 90). A float division gives
    10.8 / 90 = 0.12000000000000001 against 12.0 / 100 = 0.12, and the min-max price score splits
    100 / 30 on that noise; the Decimal division gives equal floats: 75 / 75, and with no specs the
    value score is the price alone: wear_value 75 / 75. The log line says per_ml_winner=tie (raw:
    10.8 < 12.0, slot 0). The value row with real ratings 4.0 / 4.0: 4.0 * 90 / 10.8 = 4.0 * 100 / 12.0,
    "Comparable value per ml". Base (GREEN e347e2ad): wear_value 30.0 / 100.0."""
    caplog.set_level(logging.INFO)
    _switch(monkeypatch, "true")
    names = ("Testhouse Alpha Ember Nine EDP 90ml", N1)
    products = pair(10.8, 12.0, sizes=("90ml", "100ml"), names=names)
    caplog.clear()
    result = _score(products)
    rated = pair(10.8, 12.0, sizes=("90ml", "100ml"), names=names, ratings=(4.0, 4.0))
    stamp = {"mode": "per_ml", "sizes_ml": [90, 100], "amounts": [10.8, 12.0]}
    value = ss._dim_value(rated, price_basis=stamp) if "price_basis" in _params(ss._dim_value) else {}
    observed = {
        "stamp": result.get("price_basis"),
        "wear_value": (_bd(result, 0).get("wear_value_score"), _bd(result, 1).get("wear_value_score")),
        "log": _records(caplog, "PRICE_BASIS"),
        "value words": value.get("delta_text"),
    }
    expected = {
        "stamp": stamp,
        "wear_value": (75.0, 75.0),
        "log": ["PRICE_BASIS mode=per_ml sizes_ml=90,100 raw_winner=0 per_ml_winner=tie"],
        "value words": "Comparable value per ml",
    }
    assert observed == expected, _why("B19", observed, expected)


def test_b20_line2_price_anchor_says_per_ml(monkeypatch):
    """B20 (the adversary's M2; W20 the per-ml label removed). F (25.000 / 200 ml, 15.000 / 100 ml)
    with real ratings 4.0 / 4.9, the switch on, the 100 ml as the winner (index 1). Per ml the 200 ml is
    cheaper (0.125 against 0.150): the price row gives it 85 against calibrate(50 + 30 * 0.833) = 82, a
    lead of 3; the value row per ml (32.0 against 32.7) and the reviews favour the 100 ml. So line2
    anchors on the Price row, which is per ml, and must say so: "N0 pulls ahead on Price per ml."
    Base (GREEN e347e2ad): "N0 pulls ahead on Price." (true per ml only, not said)."""
    _switch(monkeypatch, "true")
    products = pair(25.0, 15.0, ratings=(4.0, 4.9))
    result = _score(products)
    dims = ss.build_dimensions_v2(products, result, "fragrances")
    observed = {"stamp": result.get("price_basis"),
                "line2": _verdict(products, result, winner=1, dims=dims).get("line2")}
    expected = {"stamp": STAMP_F, "line2": N0 + " pulls ahead on Price per ml."}
    assert observed == expected, _why("B20", observed, expected)


# ====================================================================== PINS (pass at the base and after)


def test_p01_switch_off_values_change_nothing(monkeypatch):
    """P01 (any build that acts with the switch off). Absent, "", "false", "0", "off", "garbage",
    each under SFN off and on: no price_basis key; today's line1 (67 for the upgrade), today's
    price row ("BHD 19.9 less") and value words (A with ratings 4.0 / 4.0: va = 4/29.9 = 0.134,
    vb = 4/10 = 0.4, gap 0.666 -> "Substantially stronger value on the other side")."""
    reader = getattr(ss, "price_pct_truth_enabled", None)
    observed, expected = {}, {}
    for state in ("off", "on"):
        _sfn(monkeypatch, state)
        for value in OFF_VALUES:
            _switch(monkeypatch, value)
            products = pair_a(ratings=(4.0, 4.0), specs=(SPECS_V0, SPECS_V1))
            result = _score(products)
            dims = ss.build_dimensions_v2(products, result, "fragrances")
            key = "SFN %s, switch %r" % (state, value)
            observed[key] = ("price_basis" in result, _verdict(products, result).get("line1"),
                             _dim(dims, "price").get("delta_text"), _dim(dims, "value").get("delta_text"),
                             reader() if reader is not None else False)
            expected[key] = (False, LINE1_67, "BHD 19.9 less", VALUE_WORDS_TODAY_A, False)
    assert observed == expected, _why("P01", observed, expected)


def test_p02_pended_side_has_no_price_sentence(monkeypatch):
    """P02. Slot 0 pended for size (amount None): the stamp is raw where stamps exist (switch on),
    absent otherwise; no price sentence: line1 the overall line, line2 the neutral line."""
    observed, expected = {}, {}
    for value in ("true", None):
        _switch(monkeypatch, value)
        result = _score(pended_pair())
        fv = _verdict(pended_pair(), result)
        observed[repr(value)] = (result.get("price_basis"), _ppb(pended_pair()), fv.get("line1"), fv.get("line2"))
        expected[repr(value)] = (RAW if (_green() and value) else None, RAW if _green() else None,
                                 N0 + " edges ahead on the overall picture.",
                                 N1 + " stays in the conversation as a close alternative.")
    assert observed == expected, _why("P02", observed, expected)


def test_p03_other_category_stays_raw(monkeypatch):
    """P03. A skincare pair with ml sizes 200 / 50 (12.000 and 6.000 BHD), switch on: the stamp is
    raw where stamps exist; no "per ml" or "per 100 ml" in line1, line2 or any dim caption."""
    _switch(monkeypatch, "true")

    def products():
        return pair(12.0, 6.0, names=(S0, S1), sizes=("200ml", "50ml"), category="skincare")

    result = _score(products())
    dims = ss.build_dimensions_v2(products(), result, "skincare")
    fv = _verdict(products(), result)
    texts = [fv.get("line1") or "", fv.get("line2") or ""] + [d.get("delta_text") or "" for d in dims]
    observed = {"stamp": result.get("price_basis"), "pair_price_basis": _ppb(products(), "skincare"),
                "per-ml texts": [t for t in texts if "per ml" in t or "per 100 ml" in t]}
    expected = {"stamp": RAW if _green() else None, "pair_price_basis": RAW if _green() else None,
                "per-ml texts": []}
    assert observed == expected, _why("P03", observed, expected)


def test_p04_winner_cheaper_at_equal_sizes_unchanged(monkeypatch):
    """P04. Winner cheaper at equal sizes (10.000 / 100 ml against 29.900 / 100 ml), switch on and
    off: "comes in 67% cheaper." (R1, base the runner's dearer price: 100 * 19.9 / 29.9 = 66.6)."""
    observed, expected = {}, {}
    for value in ("true", None):
        _switch(monkeypatch, value)

        def products():
            return pair(10.0, 29.9, names=(N1_100, N0_100), sizes=("100ml", "100ml"))

        result = _score(products())
        observed[repr(value)] = _verdict(products(), result).get("line1")
        expected[repr(value)] = N1_100 + " comes in 67% cheaper."
    assert observed == expected, _why("P04", observed, expected)


def test_p05_new_texts_clear_the_guards():
    """P05. Every new text form (R1-R6 filled with the invented names, the per-100-ml captions,
    the per-ml value words with and without today's cross-tier prefix) and the live texts of the
    stamped pairs clear BANNED_DELTA_WORDS (app/models/scoring_v2.py), the client's
    SCORE_INTERNALS_RE and POINT_MATH_RE (Python copies), and every core dim validates as
    Dimension(**dim). Where the new keywords exist, the live per-ml dims are validated too."""
    words = sorted(sv2_models.BANNED_DELTA_WORDS, key=len, reverse=True)
    banned = re.compile(r"\b(" + "|".join(words) + r")\b", re.I)
    texts = list(NEW_TEXTS)
    for products, stamp in ((pair_a(), STAMP_A), (pair_f(), STAMP_F), (pair_a0(), RAW)):
        fv = _verdict(products, {"price_basis": stamp})
        texts += [fv.get("line1") or "", fv.get("line2") or ""]
    dims = list(ss.build_dimensions_v2(pair_g(), {"price_basis": STAMP_G}, "fragrances"))
    if "price_basis" in _params(ss._dim_price):
        dims += [ss._dim_price(pair_a(), price_basis=STAMP_A), ss._dim_price(pair_g(), price_basis=STAMP_G)]
    if "price_basis" in _params(ss._dim_value):
        dims.append(ss._dim_value(pair_g(), is_cross_tier=False, price_basis=STAMP_G))
    dims = [d for d in dims if d.get("is_core")]
    texts += [d.get("delta_text") or "" for d in dims]
    literal = [{"key": "price", "label": "Price", "score_a": 80, "score_b": 85, "delta_text": t,
                "confidence": "high", "is_core": True} for t in NEW_TEXTS[6:]]
    invalid = []
    for d in dims + literal:
        try:
            sv2_models.Dimension(**{k: d.get(k) for k in DIM_FIELDS})
        except Exception as exc:  # noqa: BLE001 - recorded, asserted below
            invalid.append((d.get("delta_text"), type(exc).__name__))
    observed = {"guarded": [t for t in texts if banned.search(t) or SCORE_INTERNALS_RE.search(t)
                            or POINT_MATH_RE.search(t)],
                "invalid": invalid, "texts checked": len(texts) >= len(NEW_TEXTS) + 6}
    expected = {"guarded": [], "invalid": [], "texts checked": True}
    assert observed == expected, _why("P05", observed, expected)


def test_p06_price_tiers_stay_per_bottle(monkeypatch):
    """P06 (W03 tiers per ml; W18 price_raw replaced). price_tiers, price_tiers_by_index and
    is_cross_tier are equal with the switch on and off for A, G, V and T. T (95.000 / 200 ml,
    60.000 / 100 ml) is premium / mid per bottle (cross-tier) but would be budget / budget per ml
    (0.475, 0.600); A, G and V are budget / budget either way."""
    observed, expected = {}, {}
    for label, make in (("A", pair_a), ("G", pair_g), ("V", pair_v), ("T", pair_t)):
        _switch(monkeypatch, "true")
        on = _score(make())
        _switch(monkeypatch, None)
        off = _score(make())
        observed[label] = _tiers(on)
        expected[label] = _tiers(off)
        if label == "T":
            observed["T per bottle"] = off.get("price_tiers_by_index"), off.get("is_cross_tier")
            expected["T per bottle"] = {"product_0": "premium", "product_1": "mid"}, True
    assert observed == expected, _why("P06", observed, expected)


def test_p07_builder_never_reads_the_switch(monkeypatch):
    """P07 (W04). No stamp and the switch ON: the builder (the factual verdict, the dims,
    _build_scoring_v2) gives today's text, and no os.getenv call during those builds names the
    switch (it is read once per compute_scores call and nowhere else)."""
    result = _score(pair_a())  # the switch unset: no stamp
    _switch(monkeypatch, "true")
    seen = []
    real_getenv = os.getenv

    def spy(*args, **kwargs):
        seen.append(args[0] if args else kwargs.get("key"))
        return real_getenv(*args, **kwargs)

    monkeypatch.setattr(os, "getenv", spy)
    try:
        bare = _verdict(pair_a(), {})
        with_result = _verdict(pair_a(), result)
        dims = ss.build_dimensions_v2(pair_a(), result, "fragrances")
        sv2 = rb._build_scoring_v2(pair_a(), result, "fragrances", 0) or {}
    finally:
        monkeypatch.setattr(os, "getenv", real_getenv)
    observed = {"stamp": "price_basis" in result, "bare": (bare.get("line1"), bare.get("line2")),
                "with result": with_result.get("line1"), "price row": _dim(dims, "price").get("delta_text"),
                "scoring_v2": (sv2.get("factual_verdict") or {}).get("line1"), "switch read": SWITCH in seen}
    expected = {"stamp": False, "bare": (LINE1_67, LINE2_67), "with result": LINE1_67,
                "price row": "BHD 19.9 less", "scoring_v2": LINE1_67, "switch read": False}
    assert observed == expected, _why("P07", observed, expected)


def test_p08_no_internal_key_on_the_wire(monkeypatch):
    """P08. Switch on, A: neither price_basis nor price_cmp is a key anywhere in
    build_dimensions_v2's output, the factual verdict, result["scores"] or the scoring_v2 dict
    (compute_scores' own top level may carry price_basis)."""
    _switch(monkeypatch, "true")
    result = _score(pair_a())
    dims = ss.build_dimensions_v2(pair_a(), result, "fragrances")
    fv = _verdict(pair_a(), result, 0, dims)
    sv2 = rb._build_scoring_v2(pair_a(), result, "fragrances", 0) or {}
    internal = {"price_basis", "price_cmp"}
    observed = {name: sorted(_keys(obj) & internal)
                for name, obj in (("dims", dims), ("factual_verdict", fv), ("scores", result.get("scores")),
                                  ("scoring_v2", sv2))}
    expected = {name: [] for name in observed}
    assert observed == expected, _why("P08", observed, expected)


def test_p09_raw_mode_keeps_the_volume_merit(monkeypatch):
    """P09 (W10 the volume dropped in raw mode). Switch on, A0 (raw: no ml token on the prices)
    with specs volume "200ml" / "100ml" only, SFN off and on: the spec-derived dims favour slot 0.
    SFN off: one field of ten (coverage 0.1, factor 0.6): 200*0.6 = 120 against 60 -> character
    74.1 / 55.9 (longevity, spec_secondary with no reviews, the same). SFN on: the volume field
    rates 0.728 / 0.272 -> 0.437 / 0.163 -> 76.9 / 53.1. Dropped always: 0.6 / 0.6 (or 0.3 / 0.3), a
    tie that collapses to 50 / 50."""
    _switch(monkeypatch, "true")
    observed, expected = {}, {}
    for state in ("off", "on"):
        _sfn(monkeypatch, state)
        result = _score(pair_a0(specs=({"volume": "200ml"}, {"volume": "100ml"})))
        b0, b1 = _bd(result, 0), _bd(result, 1)
        observed["SFN " + state] = ((result.get("price_basis") or {}).get("mode") != "per_ml",
                                    b0["character_score"] > b1["character_score"],
                                    b0["longevity_score"] > b1["longevity_score"])
        expected["SFN " + state] = (True, True, True)
    assert observed == expected, _why("P09", observed, expected)
