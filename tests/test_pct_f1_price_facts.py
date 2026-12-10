"""PCT-F1: the price facts block to the verdict model (spec notes/lane-B1/PCT-F1/SPEC_PCT-F1.md, section 5:
RED rows R01-R13, CONTROL rows C01-C05; the relay's ruling ORCH-PCTF1-A adds R14 (addition a: the
PRICE_FACTS line only with the switch on, flags and the basis only), C06 (answer 5: the prompt constants and
the prompt-fence digests byte-identical) and C07 (addition c: the would-hit key unchanged with the switch off)).

ENABLE_VERDICT_PRICE_FACTS (default OFF, the house idiom, read ONCE per compute_scores call and only where the
INC-PCT1 stamp price_basis is present) stamps scoring_result["price_facts"]: the two shown amounts, the shared
currency and, per ml, the stamp's sizes, only when both prices pass the verdict payload's own
is_price_showable(..., enforce_correctness=True), run on copies. build_scores_summary appends a Price facts
block rendered from that key alone (never the switch); the block reaches the verdict model in its Scoring
Context, and the would-hit key digests it.

Row classes: test_pct_f1_r* fail at the base on an AssertionError only (every new module name is read through
getattr(..., None)); test_pct_f1_c* pass at the base and after. Each row ends in ONE assertion over a dict that
also holds its preconditions (the stamp; is_price_showable of both prices, run on copies). Hermetic: no
network, no store, no model call (a fake client records the verdict call); the autouse fixture deletes every
ENABLE_* name and the scoring knobs. Invented houses and names, hosts under the reserved endings .example and
.test. Pure ASCII, LF.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import re
from pathlib import Path

import pytest

# Every app module the exercised paths import lazily is imported here, at collection, so no app module is
# first imported inside a row (the INC-PCT1 file's rule).
from app.models import scoring_v2 as _sv2_models  # noqa: F401  (the INC-PCT1 file's collection imports)
from app.services import extraction_service as es
from app.services import image_service as _image_service  # noqa: F401  (C06: the digest recorder)
from app.services import kb_serve
from app.services import model_config as _model_config
from app.services import openai_service as _openai_service  # noqa: F401  (C06: the digest recorder)
from app.services import pain_workflow_loader as _pain_workflow_loader  # noqa: F401  (build_verdict_prompt)
from app.services import price_service as ps
from app.services import prompt_personalities as pp
from app.services import response_builder as rb
from app.services import review_service as _review_service  # noqa: F401  (generate_comparison)
from app.services import scoring_service as ss
from app.services import source_router as _source_router  # noqa: F401  (is_price_showable)
from app.services import structured_comparison_service as _scs  # noqa: F401  (_build_scoring_v2)
from app.services import text_sanitize
from app.services import url_extraction_service as _url_extraction_service  # noqa: F401  (C06: the digest recorder)
from app.services import verdict_exemplar_loader as _verdict_exemplar_loader  # noqa: F401  (build_verdict_prompt)
from app.services.model_router_service import model_router
from tests import w4_11_prompt_digest_recorder as recorder

ROOT = Path(__file__).resolve().parents[1]

# ------------------------------------------------------------------ switches and environment
SWITCH = "ENABLE_VERDICT_PRICE_FACTS"
PCT1 = "ENABLE_PRICE_PCT_TRUTH"
TRUTH = "ENABLE_VERDICT_PROMPT_TRUTH"
# The non-ENABLE names the scoring module and the builder read (the INC-PCT1 file's list).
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
    for name in (SWITCH, PCT1, TRUTH) + KNOBS:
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


def _both(mp, value):
    _set(mp, PCT1, value)
    _set(mp, SWITCH, value)


# ------------------------------------------------------------------ the invented pairs
N0 = "Testhouse Alpha Ember Nine EDP 200ml"
N1 = "Testhouse Beta Quiet Harbour EDP 100ml"
T0 = "Testhouse Alpha Ember Nine EDP"      # A0's listing titles: no ml token
T1 = "Testhouse Beta Quiet Harbour EDP"
N0_90 = "Testhouse Alpha Ember Nine EDP 90ml"
N0_100 = "Testhouse Alpha Ember Nine EDP 100ml"
N1_100 = "Testhouse Beta Quiet Harbour EDP 100ml"
N2_100 = "Testhouse Epsilon Calm Field EDP 100ml"
S0 = "Testhouse Gamma Still Water Serum 200ml"
S1 = "Testhouse Delta Soft Mist Serum 50ml"
G0 = "Testhouse Golden Oat Crunch 500g"
G1 = "Testhouse Morning Honey Spread 250g"
URL0 = "https://shop-a.example/p/ember-nine-200"
URL1 = "https://shop-b.test/p/quiet-harbour-100"
URL2 = "https://shop-c.test/p/calm-field-100"
LISTING_URL = "https://shop-b.test/collections/quiet-harbour"
REGION = "testland"
_NAME = object()  # the listing title defaults to the side's name


def _side(name, amount, *, title=_NAME, size=None, url=URL0, category="fragrances"):
    price = {"amount": amount, "currency": "BHD", "source_method": "page_scrape", "url": url}
    title = name if title is _NAME else title
    if title is not None:
        price["title"] = title
    if size is not None:
        price["size"] = size
    return {"name": name, "brand": "Testhouse", "category": category, "price": price}


def pair(a0, a1, *, sizes=("200ml", "100ml"), titles=(_NAME, _NAME), names=(N0, N1), category="fragrances"):
    """Two fresh product dicts (slot 0, slot 1), price title = name unless given."""
    return [
        _side(names[0], a0, title=titles[0], size=sizes[0], url=URL0, category=category),
        _side(names[1], a1, title=titles[1], size=sizes[1], url=URL1, category=category),
    ]


def pair_a():
    """A: 29.900 BHD / 200 ml (slot 0) against 10.000 BHD / 100 ml (slot 1): per ml."""
    return pair(29.9, 10.0)


def pair_a0():
    """A0: A with no ml token in either price (the names keep theirs): raw."""
    return pair(29.9, 10.0, sizes=(None, None), titles=(T0, T1))


def pair_f():
    """F: 25.000 / 200 ml against 15.000 / 100 ml (the 200 ml is cheaper per ml, dearer raw)."""
    return pair(25.0, 15.0)


def pair_skincare():
    """The P03 pair of the INC-PCT1 file: skincare, 12.000 / 200 ml against 6.000 / 50 ml: raw."""
    return pair(12.0, 6.0, names=(S0, S1), sizes=("200ml", "50ml"), category="skincare")


def pair_grocery(a0, a1):
    return pair(a0, a1, names=(G0, G1), sizes=(None, None), category="grocery")


def pended_pair():
    """A with slot 0's price pended for size (amount None, the reconcile's own shape)."""
    products = pair_a()
    products[0]["price"] = ps.make_pending_price(currency="BHD", reason="size_mismatch", size="200ml")
    return products


def estimated_pair():
    products = pair_a()
    products[1]["price"]["source_method"] = "estimated"
    return products


def sar_pair():
    products = pair_a()
    products[1]["price"]["currency"] = "SAR"
    return products


def three_products():
    return pair_a() + [_side(N2_100, 12.0, size="100ml", url=URL2)]


# ------------------------------------------------------------------ the expected texts (SPEC 3.4, 3.5)
HEADER = "  Price facts (the prices the user sees; these are not scores):"
SIZE_RULE = "    The two bottle sizes differ: compare price and value per ml, never on the bottle prices alone."
USE_ONLY = "    Use only these figures for any price, saving or price percentage; work out no other price percentage."
STAMP_A = {"mode": "per_ml", "sizes_ml": [200, 100], "amounts": [29.9, 10.0]}
FACTS_A = {"mode": "per_ml", "currency": "BHD", "amounts": [29.9, 10.0], "sizes_ml": [200, 100]}
FACTS_A0 = {"mode": "raw", "currency": "BHD", "amounts": [29.9, 10.0]}
FACTS_F = {"mode": "per_ml", "currency": "BHD", "amounts": [25.0, 15.0], "sizes_ml": [200, 100]}
FACTS_S = {"mode": "raw", "currency": "BHD", "amounts": [12.0, 6.0]}
FACTS_TIE_ML = {"mode": "per_ml", "currency": "BHD", "amounts": [6.3, 7.0], "sizes_ml": [90, 100]}
FACTS_TIE_RAW = {"mode": "raw", "currency": "BHD", "amounts": [10.0, 10.0]}
FACTS_G1 = {"mode": "raw", "currency": "BHD", "amounts": [100.0, 100.4]}
FACTS_G2 = {"mode": "raw", "currency": "BHD", "amounts": [0.5, 150.0]}
BLOCK_A = [
    HEADER,
    "    " + N0 + ": BHD 29.9 for 200 ml (BHD 14.95 per 100 ml)",
    "    " + N1 + ": BHD 10 for 100 ml (BHD 10 per 100 ml)",
    "    Per ml, " + N0 + " costs 50% more than " + N1 + "; " + N1 + " costs 33% less than " + N0 + ".",
    SIZE_RULE,
    USE_ONLY,
]
BLOCK_A0 = [
    HEADER,
    "    " + N0 + ": BHD 29.9",
    "    " + N1 + ": BHD 10",
    "    On the shown prices, " + N0 + " costs 199% more than " + N1 + "; " + N1 + " costs 67% less than " + N0 + ".",
    USE_ONLY,
]
BLOCK_F = [
    HEADER,
    "    " + N0 + ": BHD 25 for 200 ml (BHD 12.5 per 100 ml)",
    "    " + N1 + ": BHD 15 for 100 ml (BHD 15 per 100 ml)",
    "    Per ml, " + N1 + " costs 20% more than " + N0 + "; " + N0 + " costs 17% less than " + N1 + ".",
    SIZE_RULE,
    USE_ONLY,
]
BLOCK_S = [
    HEADER,
    "    " + S0 + ": BHD 12",
    "    " + S1 + ": BHD 6",
    "    On the shown prices, " + S0 + " costs 100% more than " + S1 + "; " + S1 + " costs 50% less than " + S0 + ".",
    USE_ONLY,
]
BLOCK_TIE_ML = [
    HEADER,
    "    " + N0_90 + ": BHD 6.3 for 90 ml (BHD 7 per 100 ml)",
    "    " + N1 + ": BHD 7 for 100 ml (BHD 7 per 100 ml)",
    "    Per ml, the two cost the same.",
    SIZE_RULE,
    USE_ONLY,
]
BLOCK_TIE_RAW = [
    HEADER,
    "    " + N0_100 + ": BHD 10",
    "    " + N1_100 + ": BHD 10",
    "    On the shown prices, the two cost the same.",
    USE_ONLY,
]
BLOCK_G1 = [
    HEADER,
    "    " + G0 + ": BHD 100",
    "    " + G1 + ": BHD 100.4",
    "    On the shown prices, " + G1 + " costs under 1% more than " + G0 + "; " + G0 + " costs under 1% less than "
    + G1 + ".",
    USE_ONLY,
]
BLOCK_G2 = [
    HEADER,
    "    " + G0 + ": BHD 0.5",
    "    " + G1 + ": BHD 150",
    "    On the shown prices, " + G1 + " costs 29900% more than " + G0 + "; " + G0 + " costs over 99% less than "
    + G1 + ".",
    USE_ONLY,
]
# R10 (MATH-1, the lane's word): an invented per-ml pair whose LESS is exactly 42.5 and whose slot-0
# amount per 100 ml is exactly 10.005, so half up and half even part at both roundings: 20.01 * 100 =
# 2001 against 17.4 * 200 = 3480; MORE 100 * 1479 / 2001 = 73.9 -> 74; LESS 100 * 1479 / 3480 = 42.5
# -> 43 (half even: 42); 20.01 * 100 / 200 = 10.005 -> 10.01 (half even: 10).
FACTS_H = {"mode": "per_ml", "currency": "BHD", "amounts": [20.01, 17.4], "sizes_ml": [200, 100]}
BLOCK_H = [
    HEADER,
    "    " + N0 + ": BHD 20.01 for 200 ml (BHD 10.01 per 100 ml)",
    "    " + N1 + ": BHD 17.4 for 100 ml (BHD 17.4 per 100 ml)",
    "    Per ml, " + N1 + " costs 74% more than " + N0 + "; " + N0 + " costs 43% less than " + N1 + ".",
    SIZE_RULE,
    USE_ONLY,
]
# R14: the only forms a PRICE_FACTS log line may take (flags and the basis; never a name, amount or host).
FLAGS_LINE = re.compile(
    r"PRICE_FACTS (mode=(per_ml|raw)|none reason=(pair|unpriced|currency|not_shown)"
    r"|(block )?skipped type=[A-Za-z_][A-Za-z0-9_]*)")
FIXTURE_TEXTS = (N0, N1, N2_100, T0, T1, "Testhouse", "shop-a", "shop-b", "shop-c", "example", "http", "BHD",
                 "SAR", "29.9", "10.0", "25.0", "15.0", "12.0")
# R13: the CLAUDE.md bullet's words (the INFO word is matched on its own, not inside the switch name).
CLAUDE_NEEDLES = ("ENABLE_VERDICT_PRICE_FACTS", "price_facts", "app/services/scoring_service.py",
                  "tests/test_pct_f1_price_facts.py")
INFO_WORD = re.compile(r"(?<![A-Z_])PRICE_FACTS\b")
# C06 (ROWS-1, ROWS-2): the digest recorder's keys that are not compared with the fixture are its
# metadata, the four digests the unflagged R13 fences moved (tests/test_prompt_truth.py:74; by design
# they differ from the fixture) and cohort_divergence (its token count needs the real encoding). And
# the sha256 of extraction_service.COMPARISON_SYSTEM_TRUTH at the base, computed by a standard-library
# model of extraction_service.py:1104-1122 and prompt_personalities.py:93-101 over the base's literals.
FENCE_KEYS = ("targeted_system", "targeted_user", "url_extract_user", "image_tier3_user")
TRUTH_TWIN_SHA = "b1fb5e8d76e99372aeb9aad80775df82c5ee85bdcfe6959598db5798336a3dd5"


# ------------------------------------------------------------------ helpers
def _score(products):
    return ss.ScoringService().compute_scores(products)


def _summary(result, products):
    return ss.ScoringService().build_scores_summary(result, [p["name"] for p in products])


def _lines(summary):
    return (summary or "").split("\n")


def _block(summary):
    """The summary's lines from the Price facts header to the end ([] when there is no header)."""
    lines = _lines(summary)
    return lines[lines.index(HEADER):] if HEADER in lines else []


def _showable(products):
    """The verdict payload's own test on each price, run on a copy (the precondition of a stamp)."""
    return tuple(ps.is_price_showable(p.get("full_name") or p.get("name") or "", dict(p["price"]),
                                      p.get("category"), enforce_correctness=True) for p in products)


def _key(summary, result):
    """kb_serve.verdict_key over a summary, every other part fixed."""
    return kb_serve.verdict_key(pids=["pid-a", "pid-b"], versions=["-", "-"], scores_summary=summary,
                                winner_index=result.get("winner_index", 0), lang="en", model="m", prompt="p")


def _pf_records(caplog, level=None):
    """Every captured message that names PRICE_FACTS (one level, or any level)."""
    out = []
    for record in caplog.records:
        if level is not None and record.levelno != level:
            continue
        try:
            message = record.getMessage()
        except Exception:  # noqa: BLE001 - a foreign record that cannot format is not ours
            continue
        if "PRICE_FACTS" in message:
            out.append(message)
    return out


def _raise_fault(*args, **kwargs):
    raise RuntimeError("PCT-F1 test fault")


class _StubEncoding:
    """C06: record() uses its encoding only for cohort_divergence's token count (the recorder's line
    129), a key C06 does not compare with the fixture, so any encode that returns a list will do (no
    tiktoken, no fetch)."""

    def encode(self, text):
        return []


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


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


def _verdict_call(monkeypatch, products, summary, category="fragrances"):
    """generate_comparison with a fake client (the tests/test_prompt_truth.py pattern): the recorded kwargs."""
    async def _gm(priority="standard"):
        return _model_config.verdict_model()

    async def _ru(model, tokens):
        return None

    calls = []
    monkeypatch.setattr(model_router, "get_model", _gm)
    monkeypatch.setattr(model_router, "record_usage", _ru)
    monkeypatch.setattr(es, "get_client", lambda *a, **k: recorder.fake_client(calls, '{"winner_index": 0}'))
    asyncio.run(es.generate_comparison(products[0], products[1], REGION, category=category,
                                       scores_summary=summary))
    return calls


def _getenv_spy(monkeypatch):
    seen = []
    real_getenv = os.getenv

    def spy(*args, **kwargs):
        seen.append(args[0] if args else kwargs.get("key"))
        return real_getenv(*args, **kwargs)

    monkeypatch.setattr(os, "getenv", spy)
    return seen, real_getenv


def _why(row, observed, expected):
    """First line: the row and the differing keys; then each difference (values cut to 300 characters)."""
    keys = sorted((k for k in set(observed) | set(expected) if observed.get(k) != expected.get(k)), key=str)
    lines = ["%s: differs on %s" % (row, [str(k) for k in keys])]
    for k in keys:
        lines.append("  %s: got %s, want %s" % (k, repr(observed.get(k))[:300], repr(expected.get(k))[:300]))
    return "\n".join(lines)


# ====================================================================== RED rows (both switches on unless named)
def test_pct_f1_r01_owner_pair_per_ml(monkeypatch):
    """R01. Pair A per ml: price_facts is the per-ml facts; the summary ends with exactly the six lines of SPEC
    3.5 (29.9 * 100 = 2990 against 10 * 200 = 2000: 100 * 990 / 2000 = 49.5 -> 50 more, 100 * 990 / 2990 =
    33.1 -> 33 less, Decimal half up); the header once; the block is ASCII and clears has_score_internals.
    Base: no facts, no block. Mutant M01: MORE taken on the dearer base (33% / 50%)."""
    _both(monkeypatch, "true")
    products = pair_a()
    result = _score(products)
    summary = _summary(result, products)
    block = "\n".join(_block(summary))
    observed = {"showable": _showable(pair_a()), "facts": result.get("price_facts"),
                "tail": _lines(summary)[-6:], "header count": summary.count(HEADER.strip()),
                "ascii": all(ord(ch) < 128 for ch in block),
                "score internals": text_sanitize.has_score_internals(block)}
    expected = {"showable": (True, True), "facts": FACTS_A, "tail": BLOCK_A, "header count": 1, "ascii": True,
                "score internals": False}
    assert observed == expected, _why("R01", observed, expected)


def test_pct_f1_r02_raw_pair(monkeypatch):
    """R02. Pair A0 (no ml token on the prices): raw facts with no sizes_ml; the summary ends with exactly the
    five raw lines of SPEC 3.5 (199% / 67% on the shown prices); no size line. Mutant M02: the size line
    printed in raw mode."""
    _both(monkeypatch, "true")
    products = pair_a0()
    result = _score(products)
    summary = _summary(result, products)
    observed = {"showable": _showable(pair_a0()), "facts": result.get("price_facts"),
                "tail": _lines(summary)[-5:], "size line": SIZE_RULE in _lines(summary)}
    expected = {"showable": (True, True), "facts": FACTS_A0, "tail": BLOCK_A0, "size line": False}
    assert observed == expected, _why("R02", observed, expected)


def test_pct_f1_r03_flip_pair(monkeypatch):
    """R03. Pair F: the dearer side per ml is slot 1 (25 * 100 = 2500 < 15 * 200 = 3000: 20% / 17%; BHD 12.5
    and BHD 15 per 100 ml), though slot 0 is the dearer bottle. Mutant M03: the dearer side chosen by the raw
    amounts."""
    _both(monkeypatch, "true")
    products = pair_f()
    result = _score(products)
    summary = _summary(result, products)
    observed = {"showable": _showable(pair_f()), "facts": result.get("price_facts"),
                "tail": _lines(summary)[-6:]}
    expected = {"showable": (True, True), "facts": FACTS_F, "tail": BLOCK_F}
    assert observed == expected, _why("R03", observed, expected)


def test_pct_f1_r04_exact_ties(monkeypatch):
    """R04. 6.3 / 90 ml against 7.0 / 100 ml: 6.3 * 100 = 630 = 7.0 * 90 in Decimal, "Per ml, the two cost the
    same." (both BHD 7 per 100 ml; a float division gives 0.06999999999999999 against 0.07); 10.0 / 100 ml
    against 10.0 / 100 ml (equal sizes: raw) gives "On the shown prices, the two cost the same." Mutant M04:
    the comparison by float division."""
    _both(monkeypatch, "true")

    def per_ml_tie():
        return pair(6.3, 7.0, sizes=("90ml", "100ml"), names=(N0_90, N1))

    def raw_tie():
        return pair(10.0, 10.0, sizes=("100ml", "100ml"), names=(N0_100, N1_100))

    r_ml, r_raw = _score(per_ml_tie()), _score(raw_tie())
    observed = {"showable": (_showable(per_ml_tie()), _showable(raw_tie())),
                "facts": (r_ml.get("price_facts"), r_raw.get("price_facts")),
                "per ml tail": _lines(_summary(r_ml, per_ml_tie()))[-6:],
                "raw tail": _lines(_summary(r_raw, raw_tie()))[-5:]}
    expected = {"showable": ((True, True), (True, True)), "facts": (FACTS_TIE_ML, FACTS_TIE_RAW),
                "per ml tail": BLOCK_TIE_ML, "raw tail": BLOCK_TIE_RAW}
    assert observed == expected, _why("R04", observed, expected)


def test_pct_f1_r05_withheld(monkeypatch, caplog):
    """R05. Four withheld cases, each: no price_facts key, no "Price facts" in the summary, exactly one INFO
    line "PRICE_FACTS none reason=<word>": slot 0 pended -> unpriced; slot 1 source_method "estimated" (the
    payload's test says no, run on a copy) -> not_shown; slot 1 currency "SAR" -> currency; three products ->
    pair. Mutant M05: the showability step removed."""
    caplog.set_level(logging.INFO)
    _both(monkeypatch, "true")
    observed = {"estimated showable": _showable(estimated_pair())}
    expected = {"estimated showable": (True, False)}
    for label, make, word in (("pended slot 0", pended_pair, "unpriced"),
                              ("estimated slot 1", estimated_pair, "not_shown"),
                              ("SAR slot 1", sar_pair, "currency"), ("three products", three_products, "pair")):
        products = make()
        caplog.clear()
        result = _score(products)
        summary = _summary(result, products)
        observed[label] = ("price_facts" in result, "Price facts" in summary, _pf_records(caplog, logging.INFO))
        expected[label] = (False, False, ["PRICE_FACTS none reason=" + word])
    assert observed == expected, _why("R05", observed, expected)


def test_pct_f1_r06_other_category(monkeypatch):
    """R06. The INC-PCT1 P03 skincare pair (12.000 / 200 ml against 6.000 / 50 ml): raw facts (not a
    fragrance); the summary ends with the five raw lines (100% more / 50% less). Mutant M06: facts kept to
    fragrances."""
    _both(monkeypatch, "true")
    products = pair_skincare()
    result = _score(products)
    summary = _summary(result, products)
    observed = {"showable": _showable(pair_skincare()), "facts": result.get("price_facts"),
                "tail": _lines(summary)[-5:]}
    expected = {"showable": (True, True), "facts": FACTS_S, "tail": BLOCK_S}
    assert observed == expected, _why("R06", observed, expected)


def test_pct_f1_r07_summary_follows_the_stamp(monkeypatch):
    """R07. A result stamped with both switches on; then both unset and os.getenv spied: the summary still
    carries the block and no getenv call names either switch. Mutant M07: the summary checks the switch."""
    _both(monkeypatch, "true")
    result = _score(pair_a())
    _both(monkeypatch, None)
    seen, real_getenv = _getenv_spy(monkeypatch)
    try:
        summary = _summary(result, pair_a())
    finally:
        monkeypatch.setattr(os, "getenv", real_getenv)
    observed = {"stamp": result.get("price_facts"), "block": _block(summary),
                "switches read": sorted({PCT1, SWITCH} & set(seen))}
    expected = {"stamp": FACTS_A, "block": BLOCK_A, "switches read": []}
    assert observed == expected, _why("R07", observed, expected)


def test_pct_f1_r08_one_info_line(monkeypatch, caplog):
    """R08. compute_scores logs exactly one INFO line: pair A ["PRICE_FACTS mode=per_ml"], pair A0
    ["PRICE_FACTS mode=raw"]; build_scores_summary logs no PRICE_FACTS line at any level. Mutant M08: the line
    also logged by the summary."""
    caplog.set_level(logging.INFO)
    _both(monkeypatch, "true")
    observed, results = {}, {}
    for label, make in (("A", pair_a), ("A0", pair_a0)):
        caplog.clear()
        results[label] = _score(make())
        observed[label] = _pf_records(caplog, logging.INFO)
    caplog.clear()
    for label, make in (("A", pair_a), ("A0", pair_a0)):
        _summary(results[label], make())
    observed["summary"] = _pf_records(caplog)
    expected = {"A": ["PRICE_FACTS mode=per_ml"], "A0": ["PRICE_FACTS mode=raw"], "summary": []}
    assert observed == expected, _why("R08", observed, expected)


def test_pct_f1_r09_the_block_reaches_the_model(monkeypatch):
    """R09. Pair A through generate_comparison with a fake client: the system message holds the summary's
    block once, after "## Scoring Context" and before "## Verdict Requirements"; the user message equals the
    one with the new switch off (INC-PCT1 on); kb_serve.verdict_key over the two summaries differs. Mutant
    M09: the block lines built but not added to the summary."""
    _both(monkeypatch, "true")
    result_on = _score(pair_a())
    summary_on = _summary(result_on, pair_a())
    _set(monkeypatch, SWITCH, None)
    result_off = _score(pair_a())
    summary_off = _summary(result_off, pair_a())
    on_calls = _verdict_call(monkeypatch, pair_a(), summary_on)
    off_calls = _verdict_call(monkeypatch, pair_a(), summary_off)
    block = "\n".join(_block(summary_on))
    system_on = on_calls[0]["messages"][0]["content"] if on_calls else ""
    context_at, requirements_at = system_on.find("## Scoring Context"), system_on.find("## Verdict Requirements")
    block_at = system_on.find(block) if block else -1
    user_on = on_calls[0]["messages"][1]["content"] if on_calls else None
    user_off = off_calls[0]["messages"][1]["content"] if off_calls else None
    observed = {"calls": (len(on_calls), len(off_calls)), "block": bool(block),
                "block once": bool(block) and system_on.count(block) == 1,
                "order": bool(block) and -1 < context_at < block_at < requirements_at,
                "user equal": user_on is not None and user_on == user_off,
                "keys differ": _key(summary_on, result_on) != _key(summary_off, result_off)}
    expected = {"calls": (1, 1), "block": True, "block once": True, "order": True, "user equal": True,
                "keys differ": True}
    assert observed == expected, _why("R09", observed, expected)


def test_pct_f1_r10_rounding_edges(monkeypatch):
    """R10. Rounding edges. Two grocery pairs (raw): 100.0 against 100.4 gives "costs under 1% more ... costs
    under 1% less" (0.4 and 0.398 round to 0); 0.5 against 150.0 gives "costs 29900% more ... costs over 99%
    less" (99.67 rounds to 100). One invented per-ml fragrance pair (the lane's word on MATH-1): 20.01 /
    200 ml against 17.4 / 100 ml, whose LESS is exactly 42.5 and whose slot-0 amount per 100 ml is exactly
    10.005, so the half-up rule decides both: "74% more ... 43% less" and "BHD 10.01 per 100 ml". Mutants
    M10 ("0%" and "100%" printed), m-r10b (the whole percentages rounded half even: 43% becomes 42%) and
    m-r10c (the amounts per 100 ml rounded half even: 10.01 becomes 10)."""
    _both(monkeypatch, "true")
    first, second, third = pair_grocery(100.0, 100.4), pair_grocery(0.5, 150.0), pair(20.01, 17.4)
    r1, r2, r3 = _score(first), _score(second), _score(third)
    observed = {"showable": (_showable(pair_grocery(100.0, 100.4)), _showable(pair_grocery(0.5, 150.0)),
                             _showable(pair(20.01, 17.4))),
                "facts": (r1.get("price_facts"), r2.get("price_facts"), r3.get("price_facts")),
                "tail 1": _lines(_summary(r1, first))[-5:], "tail 2": _lines(_summary(r2, second))[-5:],
                "tail 3": _lines(_summary(r3, third))[-6:]}
    expected = {"showable": ((True, True), (True, True), (True, True)),
                "facts": (FACTS_G1, FACTS_G2, FACTS_H), "tail 1": BLOCK_G1, "tail 2": BLOCK_G2, "tail 3": BLOCK_H}
    assert observed == expected, _why("R10", observed, expected)


def test_pct_f1_r11_truthy_values(monkeypatch):
    """R11. INC-PCT1 on; the new switch "true", "TRUE", " on ", "1", "yes": each stamps price_facts on pair A.
    Mutant M11: the reader without strip and lower."""
    _set(monkeypatch, PCT1, "true")
    observed, expected = {}, {}
    for value in ON_VALUES:
        _set(monkeypatch, SWITCH, value)
        observed[repr(value)] = _score(pair_a()).get("price_facts")
        expected[repr(value)] = FACTS_A
    assert observed == expected, _why("R11", observed, expected)


def test_pct_f1_r12_a_fault_ships_no_facts(monkeypatch, caplog):
    """R12. price_service.is_price_showable patched to raise RuntimeError: compute_scores returns a result with
    price_basis and no price_facts, one WARNING "PRICE_FACTS skipped type=RuntimeError" (the type only), no
    block. Base: no WARNING (compute_scores calls no showability test at the base). Mutant M12: the try
    removed."""
    caplog.set_level(logging.INFO)
    _both(monkeypatch, "true")
    monkeypatch.setattr(ps, "is_price_showable", _raise_fault)
    caplog.clear()
    result = _score(pair_a())
    warnings = _pf_records(caplog, logging.WARNING)
    summary = _summary(result, pair_a())
    observed = {"stamp": result.get("price_basis"), "facts": "price_facts" in result, "warnings": warnings,
                "block": "Price facts" in summary}
    expected = {"stamp": STAMP_A, "facts": False, "warnings": ["PRICE_FACTS skipped type=RuntimeError"],
                "block": False}
    assert observed == expected, _why("R12", observed, expected)


def test_pct_f1_r13_claude_md_bullet():
    """R13 (Q6, ruled yes). CLAUDE.md: one line starting "- PCT-F1 PRICE FACTS" after the INC-PCT1 line and
    before the INC-SZ1 heading, naming ENABLE_VERDICT_PRICE_FACTS, price_facts, the INFO word PRICE_FACTS on
    its own, the module and this file; ASCII. Mutant M13: the bullet without the INFO word."""
    lines = (ROOT / "CLAUDE.md").read_text(encoding="utf-8").splitlines()
    bullets = [i for i, ln in enumerate(lines) if ln.startswith("- PCT-F1 PRICE FACTS")]
    pct1 = [i for i, ln in enumerate(lines) if ln.startswith("- INC-PCT1 PRICE PERCENT TRUTH")]
    sz1 = [i for i, ln in enumerate(lines) if ln.startswith("**INCIDENT LANE unit (INC-SZ1")]
    text = lines[bullets[0]] if len(bullets) == 1 else ""
    observed = {"bullets": len(bullets), "anchors": (len(pct1), len(sz1)),
                "order": len(bullets) == 1 and len(pct1) == 1 and len(sz1) == 1 and pct1[0] < bullets[0] < sz1[0],
                "missing": [n for n in CLAUDE_NEEDLES if n not in text],
                "INFO word": INFO_WORD.search(text) is not None, "ascii": all(ord(ch) < 128 for ch in text)}
    expected = {"bullets": 1, "anchors": (1, 1), "order": True, "missing": [], "INFO word": True, "ascii": True}
    assert observed == expected, _why("R13", observed, expected)


def test_pct_f1_r14_log_line_only_with_the_switch_flags_only(monkeypatch, caplog):
    """R14 (the relay's addition a). With INC-PCT1 on and the new switch absent, "", "false", "0", "off" or
    "garbage", pairs A and A0 log no line that names PRICE_FACTS. With the switch on, every compute_scores call
    (A, A0, F, the four withheld cases, a showability fault) logs exactly one PRICE_FACTS line, and it is one of
    the flag forms (mode=per_ml|raw, none reason=<word>, skipped type=<exception type>): no product name, no
    title, no host, no currency, no amount. The summary of a stamped result whose block cannot be rendered
    (_pf_block_lines made to raise; ROWS-3) logs exactly one line, the flag form block skipped
    type=<exception type>, and equals the summary of the same result without the key. Base: no line at all
    (the patched attribute is created, never called and removed at teardown). Mutants M21 (a PRICE_FACTS
    line logged with the switch off) and m-r14b (the summary's WARNING also carries the facts)."""
    caplog.set_level(logging.INFO)
    _set(monkeypatch, PCT1, "true")
    observed, expected = {}, {}
    for value in OFF_VALUES:
        _set(monkeypatch, SWITCH, value)
        for label, make in (("A", pair_a), ("A0", pair_a0)):
            caplog.clear()
            _score(make())
            observed["off %r %s" % (value, label)] = _pf_records(caplog)
            expected["off %r %s" % (value, label)] = []
    _set(monkeypatch, SWITCH, "true")
    stamped = _score(pair_a())
    bare = {k: v for k, v in stamped.items() if k != "price_facts"}
    monkeypatch.setattr(ss, "_pf_block_lines", _raise_fault, raising=False)
    caplog.clear()
    summary = _summary(stamped, pair_a())
    records = _pf_records(caplog)
    observed["summary fault"] = (len(records), [m for m in records if not FLAGS_LINE.fullmatch(m)],
                                 [m for m in records if any(t in m for t in FIXTURE_TEXTS)],
                                 summary == _summary(bare, pair_a()))
    expected["summary fault"] = (1, [], [], True)
    runs = [("A", pair_a), ("A0", pair_a0), ("F", pair_f), ("pended", pended_pair), ("estimated", estimated_pair),
            ("SAR", sar_pair), ("three", three_products), ("fault", pair_a)]
    for label, make in runs:
        if label == "fault":
            monkeypatch.setattr(ps, "is_price_showable", _raise_fault)
        caplog.clear()
        _score(make())
        records = _pf_records(caplog)
        observed["on " + label] = (len(records), [m for m in records if not FLAGS_LINE.fullmatch(m)],
                                   [m for m in records if any(t in m for t in FIXTURE_TEXTS)])
        expected["on " + label] = (1, [], [])
    assert observed == expected, _why("R14", observed, expected)


# ====================================================================== CONTROL rows (pass at the base and after)
def test_pct_f1_c01_off_values_change_nothing(monkeypatch):
    """C01. For INC-PCT1 unset and on, the new switch absent, "", "false", "0", "off", "garbage": no
    price_facts, the summary equal to the one with the new switch unset, the summary of the same result with
    neither stamp (no price_basis, no price_facts) equal to it too (DARK-1: nothing the stamp alone carries
    reaches the summary), the reader False (missing at the base: False). Mutants M14 (any non-empty value
    read as on) and M22 (a summary line rendered from price_basis alone)."""
    reader = getattr(ss, "verdict_price_facts_enabled", None)
    observed, expected = {}, {}
    for pct1 in (None, "true"):
        _set(monkeypatch, PCT1, pct1)
        _set(monkeypatch, SWITCH, None)
        reference = _summary(_score(pair_a()), pair_a())
        for value in OFF_VALUES:
            _set(monkeypatch, SWITCH, value)
            result = _score(pair_a())
            stampless = {k: v for k, v in result.items() if k not in ("price_basis", "price_facts")}
            label = "INC-PCT1 %r, switch %r" % (pct1, value)
            observed[label] = ("price_facts" in result, _summary(result, pair_a()) == reference,
                               _summary(stampless, pair_a()) == reference, reader() if reader is not None else False)
            expected[label] = (False, True, True, False)
    assert observed == expected, _why("C01", observed, expected)


def test_pct_f1_c02_no_stamp_no_read(monkeypatch):
    """C02. INC-PCT1 unset, the new switch "true", pair A: no price_basis, no price_facts, the summary equal to
    the all-unset one, and no os.getenv call during compute_scores and the summary names the new switch.
    Mutant M15: facts built without a stamp."""
    reference = _summary(_score(pair_a()), pair_a())
    _set(monkeypatch, SWITCH, "true")
    seen, real_getenv = _getenv_spy(monkeypatch)
    try:
        result = _score(pair_a())
        summary = _summary(result, pair_a())
    finally:
        monkeypatch.setattr(os, "getenv", real_getenv)
    observed = {"price_basis": "price_basis" in result, "price_facts": "price_facts" in result,
                "summary equal": summary == reference, "switch read": SWITCH in seen}
    expected = {"price_basis": False, "price_facts": False, "summary equal": True, "switch read": False}
    assert observed == expected, _why("C02", observed, expected)


def test_pct_f1_c03_the_rest_unchanged(monkeypatch):
    """C03. Both on against INC-PCT1 alone, pairs A, A0, F: the result without price_facts deep-equal,
    build_dimensions_v2 and the factual verdict equal. Mutant M16: the facts step writes into price_basis."""
    _set(monkeypatch, PCT1, "true")
    observed, expected = {}, {}
    for label, make in (("A", pair_a), ("A0", pair_a0), ("F", pair_f)):
        _set(monkeypatch, SWITCH, None)
        alone = _score(make())
        _set(monkeypatch, SWITCH, "true")
        both = _score(make())
        stripped = {k: v for k, v in both.items() if k != "price_facts"}
        dims_alone = ss.build_dimensions_v2(make(), alone, "fragrances")
        dims_both = ss.build_dimensions_v2(make(), both, "fragrances")
        verdict_alone = rb._build_factual_verdict(make(), alone, alone.get("winner_index", 0), dims_alone)
        verdict_both = rb._build_factual_verdict(make(), both, both.get("winner_index", 0), dims_both)
        observed[label] = (stripped == alone, dims_both == dims_alone, verdict_both == verdict_alone)
        expected[label] = (True, True, True)
    assert observed == expected, _why("C03", observed, expected)


def test_pct_f1_c04_the_products_are_not_written(monkeypatch):
    """C04. Both on, pair A with slot 1's URL a listing URL (asserted as one) and slot 0's title a one-item list
    (listing_size_ml then reads price["size"], so the stamp stays per ml): after compute_scores no
    guard_rejected key on slot 1's price, slot 0's title still a list and no price_facts (reason not_shown
    once built). Mutant M17: the test called on the original price dicts."""
    _both(monkeypatch, "true")
    products = pair_a()
    products[0]["price"]["title"] = [N0]
    products[1]["price"]["url"] = LISTING_URL
    result = _score(products)
    observed = {"listing url": ps._is_listing_url(LISTING_URL), "stamp": result.get("price_basis"),
                "facts": "price_facts" in result, "slot 1 guard_rejected": "guard_rejected" in products[1]["price"],
                "slot 0 title": products[0]["price"]["title"]}
    expected = {"listing url": True, "stamp": STAMP_A, "facts": False, "slot 1 guard_rejected": False,
                "slot 0 title": [N0]}
    assert observed == expected, _why("C04", observed, expected)


def test_pct_f1_c05_no_internal_key_on_the_wire(monkeypatch):
    """C05 (the INC-PCT1 P08 pattern). Both on, pair A: "price_facts" is a key nowhere in build_dimensions_v2's
    output, the factual verdict, result["scores"] or _build_scoring_v2's output; compute_scores' own top level
    carries it exactly where the reader exists. Mutant M18: build_dimensions_v2 copies the facts onto the price
    row."""
    _both(monkeypatch, "true")
    products = pair_a()
    result = _score(products)
    dims = ss.build_dimensions_v2(products, result, "fragrances")
    verdict = rb._build_factual_verdict(products, result, 0, dims)
    sv2 = rb._build_scoring_v2(products, result, "fragrances", 0) or {}
    observed = {name: sorted(_keys(obj) & {"price_facts"})
                for name, obj in (("dims", dims), ("factual_verdict", verdict), ("scores", result.get("scores")),
                                  ("scoring_v2", sv2))}
    expected = {name: [] for name in observed}
    observed["stamped where the reader exists"] = (
        ("price_facts" in result) == (getattr(ss, "verdict_price_facts_enabled", None) is not None))
    expected["stamped where the reader exists"] = True
    assert observed == expected, _why("C05", observed, expected)


def test_pct_f1_c06_prompt_constants_and_fence_digests_unchanged(monkeypatch):
    """C06 (the relay's answer 5). With both switches unset and with both "true": the four prompt constants,
    the 90 verdict renders and the 10 personality blocks equal the prompt render fixture
    (tests/fixtures/w4_11_prompt_render_digests.json); the committed digest recorder
    (tests/w4_11_prompt_digest_recorder.py, record(), run with a stub encoding; it calls fake clients only)
    gives every fixture key except its metadata, the four fence digests the unflagged R13 fences moved
    (FENCE_KEYS) and cohort_divergence (a token count of the real encoding), and its whole record is the
    same in both states (ROWS-1); COMPARISON_SYSTEM_TRUTH equals its digest at the base (TRUTH_TWIN_SHA,
    ROWS-2), and it and its 10 renders are the same in both states. The recorder builds its own products,
    so no word of them enters this file. Mutants M19 (scoring_service writes a rule line into
    COMPARISON_SYSTEM) and m-c06b (a rule line appended to COMPARISON_SYSTEM_TRUTH)."""
    fixture = recorder.load_fixture()
    observed, expected, truth, recorded = {}, {}, {}, {}
    skip = set(recorder.METADATA_KEYS) | set(FENCE_KEYS) | {"cohort_divergence"}
    for state, value in (("unset", None), ("both true", "true")):
        _both(monkeypatch, value)
        got = {
            "COMPARISON_SYSTEM": _sha(es.COMPARISON_SYSTEM),
            "UNIVERSAL_TRUST_RULES": _sha(pp.UNIVERSAL_TRUST_RULES),
            "PRICE_FALLBACK_SYSTEM": _sha(es.PRICE_FALLBACK_SYSTEM),
            "SEARCH_RESULTS_GUARD": _sha(es.SEARCH_RESULTS_GUARD),
            "verdict_system": {"%s|%s|%s" % (cat, cname, q): _sha(es.build_verdict_prompt([{}, {}], q, coh, cat))
                               for cat in recorder.CATS for cname, coh in recorder.COHORTS.items()
                               for q in recorder.QUALITIES},
            "personality": {cat: _sha(pp.build_personality_prompt(cat)) for cat in recorder.CATS},
        }
        for name, digest in got.items():
            observed["%s %s" % (state, name)] = digest
            expected["%s %s" % (state, name)] = fixture.get(name)
        monkeypatch.setenv(TRUTH, "true")
        truth[state] = (_sha(es.COMPARISON_SYSTEM_TRUTH),
                        tuple(_sha(es.build_verdict_prompt([{}, {}], "normal", None, cat)) for cat in recorder.CATS))
        monkeypatch.delenv(TRUTH, raising=False)
        observed["%s COMPARISON_SYSTEM_TRUTH" % state] = _sha(es.COMPARISON_SYSTEM_TRUTH)
        expected["%s COMPARISON_SYSTEM_TRUTH" % state] = TRUTH_TWIN_SHA
        recorded[state] = asyncio.run(recorder.record(monkeypatch, _StubEncoding()))
        for name in sorted(k for k in fixture if k not in skip):
            observed["%s record %s" % (state, name)] = recorded[state].get(name)
            expected["%s record %s" % (state, name)] = fixture[name]
    observed["TRUTH twin and renders equal in both states"] = truth["both true"] == truth["unset"]
    expected["TRUTH twin and renders equal in both states"] = True
    observed["record equal in both states"] = recorded["both true"] == recorded["unset"]
    expected["record equal in both states"] = True
    assert observed == expected, _why("C06", observed, expected)


def test_pct_f1_c07_would_hit_key_unchanged_with_the_switch_off(monkeypatch):
    """C07 (the relay's addition c). For INC-PCT1 unset and on and the new switch absent, "", "false", "0",
    "off", "garbage": no price_facts, and kb_serve.verdict_key over the summary equals the key over the
    summary with the switch unset, the key over the summary of the same result without a price_facts key and
    the key over the summary of the same result with neither stamp (DARK-1: it ties the key to a summary
    that nothing of INC-PCT1 or PCT-F1 can reach). Mutants M20 (facts stamped without the switch) and M22
    (a summary line rendered from price_basis alone)."""
    observed, expected = {}, {}
    for pct1 in (None, "true"):
        _set(monkeypatch, PCT1, pct1)
        _set(monkeypatch, SWITCH, None)
        reference_result = _score(pair_a())
        reference = _key(_summary(reference_result, pair_a()), reference_result)
        for value in OFF_VALUES:
            _set(monkeypatch, SWITCH, value)
            result = _score(pair_a())
            bare = {k: v for k, v in result.items() if k != "price_facts"}
            stampless = {k: v for k, v in result.items() if k not in ("price_basis", "price_facts")}
            label = "INC-PCT1 %r, switch %r" % (pct1, value)
            observed[label] = (_key(_summary(result, pair_a()), result), _key(_summary(bare, pair_a()), bare),
                               _key(_summary(stampless, pair_a()), stampless), "price_facts" in result)
            expected[label] = (reference, reference, reference, False)
    assert observed == expected, _why("C07", observed, expected)
