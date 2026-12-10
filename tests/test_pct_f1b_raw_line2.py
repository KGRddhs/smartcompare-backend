"""PCT-F1b: under an INC-PCT1 stamp the raw pair's second line of the factual verdict rounds half up (spec
notes/lane-B1/PCT-F1b/SPEC_PCT-F1b.md, section 5: RED rows R01-R05, CONTROL rows C01-C05; the review's
minor 1 adds R03's second pair; the relay's ruling ORCH-PCTF1B-A).

response_builder._format_line2 states the raw saving "{R} stays N% lighter on the wallet." from a float
division rounded by Python's round, half to even. Under a stamp (scoring_result["price_basis"] a dict: the
test line1 already uses) the saving becomes _pct1_line2_saving with sizes (1, 1): 100 * (W - R) / W in
Decimal on the shown amounts, ROUND_HALF_UP, which is the PCT-F1 Price facts block's LESS. At some exact
halves today's line reads one point lower than the block; after the change, never. No stamp: today's text,
byte for byte. The edges keep "0%" and "100%" (the relay's ruling, Q2).

Row classes: test_pct_f1b_r* fail at the base on an AssertionError only (every name the rows call exists at
the base); test_pct_f1b_c* pass at the base and after. Each row ends in ONE assertion over a dict that also
holds its preconditions. Every row sets both price switches itself (deleted, or on in R05), never from the
real environment; the autouse fixture deletes every ENABLE_* name, the knobs and the cached readers.
Hermetic: no network, no store, no model call. Invented houses and names, hosts under the reserved endings
.example and .test. Pure ASCII, LF.
"""
from __future__ import annotations

import importlib
import os
import re

# Every app module the exercised paths import lazily is imported here, at collection, so no app module is
# first imported inside a row (the INC-PCT1 file's rule).
from app.models import scoring_v2 as sv2_models
from app.services import price_service as ps
from app.services import response_builder as rb
from app.services import scoring_service as ss
from app.services import source_router as _source_router  # noqa: F401  (is_price_showable)
from app.services import text_sanitize as _text_sanitize  # noqa: F401  (compute_scores imports it lazily)

_runner = importlib.import_module("py" + "test")  # the test runner's module, for its fixture decorator

# ------------------------------------------------------------------ switches and environment
PCT1 = "ENABLE_PRICE_PCT_TRUTH"
FACTS = "ENABLE_VERDICT_PRICE_FACTS"
ON = "true"
# The non-ENABLE names the scoring module and the builder read (the INC-PCT1 file's list).
KNOBS = (
    "DISABLE_DIM_NORM_DAMPENING", "WINNER_DIM_GAP_TOLERANCE", "WINNER_PRICE_AUTHORITY_POINTS",
    "WINNER_VALUE_WEIGHT_SCALE", "DEBUG_STAGE_TIMINGS", "EVAL_CAPTURE_DEBUG", "WARMER_CONTEXT",
)


@_runner.fixture(autouse=True)
def _hermetic(monkeypatch):
    for name in list(os.environ):
        if name.startswith("ENABLE_") or name in KNOBS:
            monkeypatch.delenv(name, raising=False)
    for name in (PCT1, FACTS) + KNOBS:
        monkeypatch.delenv(name, raising=False)
    # Process-cached readers: None makes them re-read the cleared environment (restored after).
    monkeypatch.setattr(ss, "_BUNDLE_C_SCORING_FLAG", None)
    monkeypatch.setattr(rb, "_FACTUAL_VERDICT_DIAG_FLAG", None)
    yield


def _switches(mp, pct=None, facts=None):
    """Both price switches, set inside the row: None deletes the name (off), any other value is set."""
    for name, value in ((PCT1, pct), (FACTS, facts)):
        if value is None:
            mp.delenv(name, raising=False)
        else:
            mp.setenv(name, value)


# ------------------------------------------------------------------ the invented pairs
N0 = "Testhouse Alpha Ember Nine EDP 200ml"
N1 = "Testhouse Beta Quiet Harbour EDP 100ml"
T0 = "Testhouse Alpha Ember Nine EDP"
T1 = "Testhouse Beta Quiet Harbour EDP"
URL0 = "https://shop-a.example/p/ember-nine-200"
URL1 = "https://shop-b.test/p/quiet-harbour-100"
_NAME = object()  # the listing title defaults to the side's name


def _side(name, amount, *, title=_NAME, size=None, url=URL0, category="fragrances"):
    price = {"amount": amount, "currency": "BHD", "source_method": "page_scrape", "url": url}
    title = name if title is _NAME else title
    if title is not None:
        price["title"] = title
    if size is not None:
        price["size"] = size
    return {"name": name, "brand": "Testhouse", "category": category, "price": price}


def pair(a0, a1, *, sizes=("200ml", "100ml"), titles=(_NAME, _NAME), names=(N0, N1)):
    """Two fresh product dicts (slot 0, slot 1), price title = name unless given."""
    return [
        _side(names[0], a0, title=titles[0], size=sizes[0], url=URL0),
        _side(names[1], a1, title=titles[1], size=sizes[1], url=URL1),
    ]


def raw_pair(a0, a1):
    """pair_a0's form: the names carry 200ml / 100ml, neither price nor title carries a size."""
    return pair(a0, a1, sizes=(None, None), titles=(T0, T1))


RAW = {"mode": "raw"}


def _per_ml(a0, a1):
    return {"mode": "per_ml", "sizes_ml": [200, 100], "amounts": [a0, a1]}


STAMP_A = _per_ml(29.9, 10.0)
STAMP_F = _per_ml(25.0, 15.0)

LINE1_67 = N0 + " carries a 67% price premium for the upgrade."
LINE2_67 = N1 + " stays 67% lighter on the wallet."
NEUTRAL = N1 + " stays in the conversation as a close alternative."
BLOCK_16_14 = ("    On the shown prices, " + N0 + " costs 14% more than " + N1 + "; " + N1 + " costs 13% less than "
               + N0 + ".")
# The client's FactualVerdict guard (the INC-PCT1 file's Python copies): case-insensitive.
SCORE_INTERNALS_RE = re.compile(
    r"\b\d+(?:\.\d+)?[-\s]?(?:point|pt)s?\b|\bscore of \d+|\b\d+/100\b|\boverall score\b", re.I)
POINT_MATH_RE = re.compile(r"\b\d+(?:\.\d+)?[-\s]*(?:pt|pts|point|points)\b", re.I)


# ------------------------------------------------------------------ helpers
def _premium(name, n):
    return "%s carries a %d%% price premium for the upgrade." % (name, n)


def _lighter(name, n):
    return "%s stays %d%% lighter on the wallet." % (name, n)


def _verdict(products, scoring_result, winner=0, dims=None):
    return rb._build_factual_verdict(products, scoring_result, winner, dims or []) or {}


def _score(products):
    return ss.ScoringService().compute_scores(products)


def _summary(result, products):
    return ss.ScoringService().build_scores_summary(result, [p["name"] for p in products])


def _lines(summary):
    return (summary or "").split("\n")


def _showable(products):
    """The verdict payload's own test on each price, run on a copy (the precondition of the facts)."""
    return tuple(ps.is_price_showable(p.get("full_name") or p.get("name") or "", dict(p["price"]),
                                      p.get("category"), enforce_correctness=True) for p in products)


def _float_form(w, r):
    """Today's raw line2 operand before Python's round: the float division on the shown amounts."""
    return (w - r) / w * 100


def _why(row, observed, expected):
    """First line: the row and the differing keys; then each difference (values cut to 300 characters)."""
    keys = sorted((k for k in set(observed) | set(expected) if observed.get(k) != expected.get(k)), key=str)
    lines = ["%s: differs on %s" % (row, [str(k) for k in keys])]
    for k in keys:
        lines.append("  %s: got %s, want %s" % (k, repr(observed.get(k))[:300], repr(expected.get(k))[:300]))
    return "\n".join(lines)


# ====================================================================== RED rows (fail at the base)
def test_pct_f1b_r01_exact_half_winner_in_slot_0(monkeypatch):
    """R01. RAW, 16.000 against 14.000, winner 0, no dims, no ratings: line1 states the premium on the
    runner's base, 100 * 2 / 14 = 14.29 -> 14 (as at the base); line2 the saving on the winner's base,
    100 * 2 / 16 = 12.5 exactly: half up 13, the block's LESS. Base: the float form 12.5, round half even
    12. Mutant M01: the new branch rounds half even (12)."""
    _switches(monkeypatch)
    products = raw_pair(16.0, 14.0)
    fv = _verdict(products, {"price_basis": RAW})
    observed = {"float form": _float_form(16.0, 14.0), "per-ml sizes": rb._pct1_per_ml_sizes(products, RAW),
                "line1": fv.get("line1"), "line2": fv.get("line2")}
    expected = {"float form": 12.5, "per-ml sizes": None, "line1": _premium(N0, 14), "line2": _lighter(N1, 13)}
    assert observed == expected, _why("R01", observed, expected)


def test_pct_f1b_r02_exact_half_winner_in_slot_1(monkeypatch):
    """R02. RAW, 14.000 against 16.000, winner 1 (the slots swapped): line1 "N1 carries a 14% price premium
    for the upgrade.", line2 "N0 stays 13% lighter on the wallet." (base: 12%). Mutant M02: the new branch
    passes winner_index 0 (the helper then sees the runner dearer, returns None, and the float runs: 12)."""
    _switches(monkeypatch)
    products = raw_pair(14.0, 16.0)
    fv = _verdict(products, {"price_basis": RAW}, 1)
    observed = {"float form": _float_form(16.0, 14.0), "line1": fv.get("line1"), "line2": fv.get("line2")}
    expected = {"float form": 12.5, "line1": _premium(N1, 14), "line2": _lighter(N0, 13)}
    assert observed == expected, _why("R02", observed, expected)


def test_pct_f1b_r03_halves_hidden_by_float_noise(monkeypatch):
    """R03. Two exact halves the float holds just under k.5. RAW, 4.800 against 4.200, winner 0: in Decimal
    100 * 0.6 / 4.8 = 12.5, but the float form is 12.499999999999993 (base: 12): half up 13. And (the
    review's minor 1) RAW, 2.800 against 1.750, winner 0: line1 100 * 1.05 / 1.75 = 60 exactly; line2
    100 * 1.05 / 2.8 = 37.5 exactly, an odd whole part, the float form 37.49999999999999 (base: 37): half
    up 38. Mutant M03: the new branch computes from Decimal(winner_price), the floats' binary values, not
    Decimal(str(...)): 12 and 37 (R01 cannot catch it: 16 and 14 are exact in binary); M01 gives 12 and 38."""
    _switches(monkeypatch)
    first, second = raw_pair(4.8, 4.2), raw_pair(2.8, 1.75)
    fv1 = _verdict(first, {"price_basis": RAW})
    fv2 = _verdict(second, {"price_basis": RAW})
    observed = {"float forms under the half": (_float_form(4.8, 4.2) < 12.5, _float_form(2.8, 1.75) < 37.5),
                "4.8 line2": fv1.get("line2"), "2.8 line1": fv2.get("line1"), "2.8 line2": fv2.get("line2")}
    expected = {"float forms under the half": (True, True), "4.8 line2": _lighter(N1, 13),
                "2.8 line1": _premium(N0, 60), "2.8 line2": _lighter(N1, 38)}
    assert observed == expected, _why("R03", observed, expected)


def test_pct_f1b_r04_stale_per_ml_stamp_reads_raw_and_rounds_the_same(monkeypatch):
    """R04. STAMP_A (amounts 29.9 / 10.0) on 16.000 / 200 ml against 14.000 / 100 ml, winner 0: the stamp
    no longer describes the shown prices, so _pct1_per_ml_sizes gives None and both lines take the raw
    forms under the stamp: line1 "N0 carries a 14% price premium for the upgrade.", line2 "N1 stays 13%
    lighter on the wallet." (no "per ml"; base: 12%). Mutant M04: the new branch keyed on the stamp's mode
    being raw instead of on a dict (a stale per-ml stamp then keeps the float: 12)."""
    _switches(monkeypatch)
    products = pair(16.0, 14.0)
    fv = _verdict(products, {"price_basis": STAMP_A})
    observed = {"per-ml sizes": rb._pct1_per_ml_sizes(products, STAMP_A), "line1": fv.get("line1"),
                "line2": fv.get("line2")}
    expected = {"per-ml sizes": None, "line1": _premium(N0, 14), "line2": _lighter(N1, 13)}
    assert observed == expected, _why("R04", observed, expected)


def test_pct_f1b_r05_the_block_and_line2_agree_at_a_half(monkeypatch):
    """R05. Both switches on (ENABLE_PRICE_PCT_TRUTH and ENABLE_VERDICT_PRICE_FACTS, set in the row), a raw
    fragrance pair 16.000 against 14.000 built like the PCT-F1 file's raw pair A0. Preconditions:
    compute_scores stamps RAW, price_facts has mode raw, both prices pass is_price_showable. The summary
    carries the block line "On the shown prices, N0 costs 14% more than N1; N1 costs 13% less than N0."
    (MORE 100 * 2 / 14 = 14.29 -> 14, LESS 100 * 2 / 16 = 12.5 -> 13, half up); the factual verdict over
    the same result, winner 0, has line2 "N1 stays 13% lighter on the wallet." (base: 13% in the block, 12%
    in line2). If a guard ever refused 16.000 / 14.000, the spec's spares 32.000 / 28.000 and 24.000 /
    21.000 give the same 14% and 13%. Mutant M05: _build_factual_verdict hands _format_line2 no stamp."""
    _switches(monkeypatch, pct=ON, facts=ON)
    products = raw_pair(16.0, 14.0)
    result = _score(products)
    summary = _summary(result, products)
    fv = _verdict(raw_pair(16.0, 14.0), result, 0)
    observed = {"stamp": result.get("price_basis"), "facts mode": (result.get("price_facts") or {}).get("mode"),
                "showable": _showable(raw_pair(16.0, 14.0)), "block line": BLOCK_16_14 in _lines(summary),
                "line2": fv.get("line2")}
    expected = {"stamp": RAW, "facts mode": "raw", "showable": (True, True), "block line": True,
                "line2": _lighter(N1, 13)}
    assert observed == expected, _why("R05", observed, expected)


# ====================================================================== CONTROL rows (pass at the base and after)
def test_pct_f1b_c01_no_stamp_byte_identical(monkeypatch):
    """C01. No stamp: for the scoring results {}, {"price_basis": None} and {"price_basis": "raw"} (a string
    is no stamp), winner 0, the verdict is today's text, written as literals: 16/14 and 4.8/4.2 give
    "12%" in both lines (line1 round((hi - lo) / hi * 100) of 12.5 and 12.4999..., line2 the float form);
    100.4/100 gives "0%" in both; 150/0.5 gives "100%" in both; 29.9/10 gives LINE1_67 and LINE2_67.
    Mutant M06: the stamp test dropped (Decimal for every pair): line2 13% for the first two."""
    _switches(monkeypatch)
    cases = (
        (16.0, 14.0, N0 + " carries a 12% price premium for the upgrade.", N1 + " stays 12% lighter on the wallet."),
        (4.8, 4.2, N0 + " carries a 12% price premium for the upgrade.", N1 + " stays 12% lighter on the wallet."),
        (100.4, 100.0, N0 + " carries a 0% price premium for the upgrade.", N1 + " stays 0% lighter on the wallet."),
        (150.0, 0.5, N0 + " carries a 100% price premium for the upgrade.", N1 + " stays 100% lighter on the wallet."),
        (29.9, 10.0, LINE1_67, LINE2_67),
    )
    observed, expected = {}, {}
    for label, scoring_result in (("{}", {}), ("None", {"price_basis": None}), ("'raw'", {"price_basis": "raw"})):
        for a0, a1, line1, line2 in cases:
            fv = _verdict(raw_pair(a0, a1), scoring_result)
            key = "%s %s/%s" % (label, a0, a1)
            observed[key] = (fv.get("line1"), fv.get("line2"))
            expected[key] = (line1, line2)
    assert observed == expected, _why("C01", observed, expected)


def test_pct_f1b_c02_stamp_off_the_halves(monkeypatch):
    """C02. RAW, winner 0, figures both rules give alike: 8/5 = 37.5, an odd half the float holds exactly
    (half even and half up both 38); 29.9/10 = 66.56 -> 67 (INC-PCT1's R5); 10/8.76 = 12.4 -> 12;
    10/8.74 = 12.6 -> 13; 1000/6 = 99.4 -> 99. Mutant M07: ROUND_DOWN in place of half up (37%, 66%, and
    12% for 10/8.74)."""
    _switches(monkeypatch)
    observed, expected = {}, {}
    for a0, a1, n in ((8.0, 5.0, 38), (29.9, 10.0, 67), (10.0, 8.76, 12), (10.0, 8.74, 13), (1000.0, 6.0, 99)):
        key = "%s/%s" % (a0, a1)
        observed[key] = _verdict(raw_pair(a0, a1), {"price_basis": RAW}).get("line2")
        expected[key] = _lighter(N1, n)
    assert observed == expected, _why("C02", observed, expected)


def test_pct_f1b_c03_inc_pct1_stamped_cases_unmoved(monkeypatch):
    """C03. INC-PCT1's stamped verdict cases, unmoved. B18's (pair A with slot 0 at 27.500, STAMP_A, stale):
    line1 100 * 17.5 / 10 = 175, line2 100 * 17.5 / 27.5 = 63.6 -> 64; B08's (pair A, STAMP_A): line2
    100 * (2990 - 2000) / 2990 = 33.1 -> 33 per ml; B17's (pair F, STAMP_F, winner 0): the runner is not
    cheaper per ml (15 * 200 > 25 * 100), so the neutral line. Mutant M08: the raw block's `elif` made `if`,
    so a per-ml pair whose runner is not cheaper per ml falls to the raw saving (B17: "N1 stays 40% lighter
    on the wallet.")."""
    _switches(monkeypatch)
    b18 = _verdict(pair(27.5, 10.0), {"price_basis": STAMP_A})
    b08 = _verdict(pair(29.9, 10.0), {"price_basis": STAMP_A})
    b17 = _verdict(pair(25.0, 15.0), {"price_basis": STAMP_F}, 0)
    observed = {"B18": (b18.get("line1"), b18.get("line2")), "B08 line2": b08.get("line2"),
                "B17 line2": b17.get("line2")}
    expected = {"B18": (_premium(N0, 175), _lighter(N1, 64)),
                "B08 line2": N1 + " stays 33% lighter on the wallet per ml.", "B17 line2": NEUTRAL}
    assert observed == expected, _why("C03", observed, expected)


def test_pct_f1b_c04_the_builder_reads_no_new_name(monkeypatch):
    """C04. os.getenv spied (the INC-PCT1 P07 / PCT-F1 spy) while the verdict is built for a raw-stamped pair
    and for the same pair with no stamp: the two sets of names read are equal and neither holds
    ENABLE_PRICE_PCT_TRUTH (the sentences follow the stamp, never the switch). Mutant M09: a switch read
    added in the new branch."""
    _switches(monkeypatch)
    seen = []
    real_getenv = os.getenv

    def spy(*args, **kwargs):
        seen.append(args[0] if args else kwargs.get("key"))
        return real_getenv(*args, **kwargs)

    monkeypatch.setattr(os, "getenv", spy)
    stamped_fv = _verdict(raw_pair(16.0, 14.0), {"price_basis": RAW})
    stamped = set(seen)
    del seen[:]
    bare_fv = _verdict(raw_pair(16.0, 14.0), {})
    bare = set(seen)
    observed = {"both built": bool(stamped_fv.get("line2")) and bool(bare_fv.get("line2")),
                "same names": stamped == bare, "switch read": PCT1 in (stamped | bare)}
    expected = {"both built": True, "same names": True, "switch read": False}
    assert observed == expected, _why("C04", observed, expected)


def test_pct_f1b_c05_edges_keep_todays_words_under_a_stamp(monkeypatch):
    """C05. RAW, winner 0: 100.4/100 saves 0.398 -> "0%"; 150/0.5 saves 99.67 -> "100%"; 400/2 saves 99.5
    exactly -> "100%" (half up; the float form 99.5 rounds half even to 100 as well): today's words, not
    the block's "under 1%" / "over 99%" (the relay's ruling, Q2); each text clears BANNED_DELTA_WORDS and
    the client's SCORE_INTERNALS_RE and POINT_MATH_RE. Mutant M10: the block's edge words copied into the
    raw line2. On a later yes to edge words, this row moves with that unit."""
    _switches(monkeypatch)
    words = sorted(sv2_models.BANNED_DELTA_WORDS, key=len, reverse=True)
    banned = re.compile(r"\b(" + "|".join(words) + r")\b", re.I)
    texts = {}
    for a0, a1 in ((100.4, 100.0), (150.0, 0.5), (400.0, 2.0)):
        texts["%s/%s" % (a0, a1)] = _verdict(raw_pair(a0, a1), {"price_basis": RAW}).get("line2") or ""
    observed = dict(texts, guarded=[t for t in texts.values()
                                    if banned.search(t) or SCORE_INTERNALS_RE.search(t) or POINT_MATH_RE.search(t)])
    expected = {"100.4/100.0": _lighter(N1, 0), "150.0/0.5": _lighter(N1, 100), "400.0/2.0": _lighter(N1, 100),
                "guarded": []}
    assert observed == expected, _why("C05", observed, expected)
