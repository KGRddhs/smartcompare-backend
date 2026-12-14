"""INC-PX1c: the WooCommerce span step walks each ancestor at most once and reads the page's currency
evidence at most once per call; the wall-anchor zone and the visible-text currency scan are each read in
one pass, with the same result as before. Every page is invented."""
from __future__ import annotations

import importlib
import os
import time

from bs4 import BeautifulSoup

from app.services import price_service as ps
from tests import test_inc_px1_reader as rd
from tests import test_inc_px1_robots as rb

_runner = importlib.import_module("py" + "test")  # the test runner's module, for its decorators

#: RT2 to RT4: one call returns within this bound.
RT_BOUND_SECONDS = 1.0
#: RT2: the size of the row (each size is changed in this one place).
NESTED = 4000
#: RT3a: the size of the row.
RT3A_SIZE = 14000
#: RT3b: the size of the row.
RT3B_SIZE = 16000
#: RT3c: the size of the row.
RT3C_SIZE = 96000
#: RT4: the size of the row.
RT4_SIZE = 18000
#: The product's span as the reader returns it: (amount, currency, source_method).
PRICE = rd._want("A", "QAR")
#: The first span's value when it is chosen: (amount, currency, source_method).
STRUCK = (200.0, "QAR", "page_scrape")
#: CE2 dotted_i: the dotted capital I (U+0130) and the dotless small i (U+0131).
DOTTED_I = chr(0x130)
DOTLESS_I = chr(0x131)
#: CE3: the Arabic-Indic digits one and two.
ARABIC_ONE_TWO = chr(0x661) + chr(0x662)
#: The reader page's extra that leaves out the related rail.
NO_RAIL = ("NR",)
#: CE1: a case whose amount the row does not assert.
UNCHECKED = "unchecked"


@_runner.fixture(autouse=True)
def _px1c_clean(monkeypatch):
    """Every ENABLE_* switch (and WARMER_CONTEXT) and every S81-15 flag and knob is cleared, so
    each row starts from the defaults; the in-flight price category and the descriptor memo are
    cleared too."""
    for name in list(os.environ):
        if name.startswith("ENABLE_") or name == "WARMER_CONTEXT":
            monkeypatch.delenv(name, raising=False)
    for name in rb.s15._FLAGS + rb.s15._KNOBS:
        monkeypatch.delenv(name, raising=False)
    token = ps._resolved_category_ctx.set(None)
    ps._extract_variant_descriptor_cached.cache_clear()
    yield
    ps._resolved_category_ctx.reset(token)
    ps._extract_variant_descriptor_cached.cache_clear()


def _bare_span(amount):
    """A price span with no currency symbol child."""
    return '<span class="woocommerce-Price-amount amount"><bdi>%s</bdi></span>' % amount


def _soup(price_block, extras=()):
    """The invented reader page (layout S, shape A, no JSON-LD, no meta, with ``extras``)
    holding ``price_block``, parsed as the reader parses it."""
    return BeautifulSoup(rd.page("S", "A", "none", "letters", extras, price_block=price_block),
                         "html.parser")


def _step(soup, words=None):
    """One call of the span step on ``soup``: its result."""
    return ps._extract_woocommerce_price(soup, "QAR", rd.HOST, rd.URL,
                                         **({"why_out": words} if words is not None else {}))


def _nested_struck_then_price(n):
    """A price block: n spans, each inside the one before, all in one <del>, then the
    product's span."""
    nested = '<span class="woocommerce-Price-amount amount">' * n + "200,00" + "</span>" * n
    return '<p class="price"><del aria-hidden="true">%s</del>%s</p>' % (nested, rd._span("145,00", rd.LETTERS))


def _chosen_index(soup):
    """The index, among the page's price spans, of the first one with no <del> ancestor:
    through ``_woo_under_del`` when it exists, else by an ancestor search."""
    helper = getattr(ps, "_woo_under_del", None)
    seen = {}
    for index, cand in enumerate(soup.find_all(class_="woocommerce-Price-amount")):
        under = helper(cand, seen) if helper else cand.find_parent("del") is not None
        if not under:
            return index
    return None


def _rev_index(soup):
    """The same index by an ancestor search for <del>, candidate by candidate."""
    for index, cand in enumerate(soup.find_all(class_="woocommerce-Price-amount")):
        if cand.find_parent("del") is None:
            return index
    return None


# ---------------------------------------------------------------------------
# RED rows
# ---------------------------------------------------------------------------

def test_px1c_rn1__one_pass_helpers_present():
    """RN1: the one-pass helpers exist."""
    names = ("_woo_under_del", "_wall_zone_title", "_wall_zone_headings", "_adjacent_currency_matches")
    missing = [name for name in names if not callable(getattr(ps, name, None))]
    assert missing == [], "RN1: missing %r" % (missing,)


def test_px1c_rv1__span_step_reads_evidence_once(monkeypatch):
    """RV1: with the switch on, the span step reads the page's currency evidence at most once per
    call."""
    rd._set(monkeypatch, rd.SWITCH, rd.ON)
    rd._set(monkeypatch, rd.JSONLD_FIRST, rd.ON)
    counts = {"evidence": 0}
    real_evidence = ps._page_currency_evidence

    def _evidence(*a, **k):
        counts["evidence"] += 1
        return real_evidence(*a, **k)

    monkeypatch.setattr(ps, "_page_currency_evidence", _evidence)
    pages = (
        ("a", '<p class="zero-note">%s</p><p class="price">%s</p>'
         % (_bare_span("0,00") * 7, rd._span("145,00", rd.LETTERS))),
        ("b", '<p class="zero-note">%s</p><p class="price">%s</p>'
         % (_bare_span("0,00") * 7, _bare_span("145,00"))),
    )
    for label, block in pages:
        counts["evidence"] = 0
        words = []
        res = _step(_soup(block), words)
        assert rd._same(rd._core(res), PRICE), "RV1 %s: %r" % (label, rd._core(res))
        assert words == [], "RV1 %s: words %r" % (label, words)
        assert counts["evidence"] == 1, "RV1 %s: %d evidence reads" % (label, counts["evidence"])


def test_px1c_rt2__span_step_struck_one_pass(monkeypatch):
    """RT2: with the switch off, the span step reads past struck spans with each ancestor walked at
    most once, within the bound. Base: the call is not within the bound."""
    rd._set(monkeypatch, rd.SWITCH, None)
    rd._set(monkeypatch, rd.JSONLD_FIRST, rd.ON)
    soup = _soup(_nested_struck_then_price(NESTED))
    cands = soup.find_all(class_="woocommerce-Price-amount")
    depth = sum(1 for _ in cands[NESTED - 1].parents)
    assert depth >= NESTED, "RT2: the nested spans do not nest (%d ancestors)" % depth
    began = time.perf_counter()
    res = _step(soup)
    took = time.perf_counter() - began
    assert rd._same(rd._core(res), PRICE), "RT2: %r" % (rd._core(res),)
    assert took < RT_BOUND_SECONDS, "RT2: not within the bound"


def test_px1c_rt3a__wall_zone_title_one_pass():
    """RT3a: the wall-anchor zone reads the title in one pass and returns "" within the bound.
    Base: the call is not within the bound."""
    body = "<title>" * RT3A_SIZE
    began = time.perf_counter()
    got = ps._wall_anchor_zone(body)
    took = time.perf_counter() - began
    assert got == "", "RT3a: a zone was returned"
    assert took < RT_BOUND_SECONDS, "RT3a: not within the bound"


def test_px1c_rt3b__wall_zone_headings_one_pass():
    """RT3b: the wall-anchor zone reads the headings in one pass and returns "" within the bound.
    Base: the call is not within the bound."""
    body = "<h1>" * RT3B_SIZE
    began = time.perf_counter()
    got = ps._wall_anchor_zone(body)
    took = time.perf_counter() - began
    assert got == "", "RT3b: a zone was returned"
    assert took < RT_BOUND_SECONDS, "RT3b: not within the bound"


def test_px1c_rt3c__wall_zone_tags_one_pass():
    """RT3c: the wall-anchor zone strips the tags in one pass and returns the zone within the
    bound. Base: the call is not within the bound."""
    body = "<title>" + "<" * RT3C_SIZE + "</title>"
    began = time.perf_counter()
    got = ps._wall_anchor_zone(body)
    took = time.perf_counter() - began
    assert got == "<" * 4000, "RT3c: the zone differs (%d characters)" % len(got)
    assert took < RT_BOUND_SECONDS, "RT3c: not within the bound"


def test_px1c_rt4__text_currency_scan_one_pass():
    """RT4: the visible-text currency scan reads the text in one pass and returns None within the
    bound. Base: the call is not within the bound."""
    soup = BeautifulSoup("<p>" + "1" * RT4_SIZE + "</p>", "html.parser")
    began = time.perf_counter()
    got = ps._visible_text_currency_evidence(soup)
    took = time.perf_counter() - began
    assert got is None, "RT4: %r" % (got,)
    assert took < RT_BOUND_SECONDS, "RT4: not within the bound"


# ---------------------------------------------------------------------------
# CONTROL rows
# ---------------------------------------------------------------------------

_S = rd._span("200,00", rd.LETTERS)
_P = rd._span("145,00", rd.LETTERS)
_W = '<span class="woocommerce-Price-amount amount">'

#: CE1: (id, block, want_index, want); want None: no price and the word no_price_span.
CE1_CASES = (
    ("plain", _P, 0, PRICE),
    ("sale", "<del>" + _S + "</del><ins>" + _P + "</ins>", 1, PRICE),
    ("nested_del", "<del>" + _W + _S + "</span></del>" + _P, 2, PRICE),
    ("upper_del", "<DEL>" + _S + "</DEL>" + _P, 1, PRICE),
    ("del_is_candidate", '<del class="woocommerce-Price-amount amount">145,00</del>', 0, PRICE),
    ("prefixed", "<x:del>" + _S + "</x:del>" + _P, 0, STRUCK),
    ("closed_early", "<del></del>" + _P, 0, PRICE),
    ("all_struck", "<del>" + _S + _S + "</del>", None, None),
    ("deep_chain", "<del>" + "<div>" * 200 + _S + "</div>" * 200 + "</del>" + _P, 1, PRICE),
    ("same_chain", "<del><div>" + _S + _S + "</div></del>" + _P, 2, PRICE),
    ("del_in_candidate", _W + "<del>" + _S + "</del></span>" + _P, 0, UNCHECKED),
)


@_runner.mark.parametrize("case, block, want_index, want", CE1_CASES, ids=[c[0] for c in CE1_CASES])
def test_px1c_ce1__span_step_struck_table(monkeypatch, case, block, want_index, want):
    """CE1: with the switch off, the span step chooses the same span as an ancestor search for
    <del>, case by case."""
    rd._set(monkeypatch, rd.SWITCH, None)
    rd._set(monkeypatch, rd.JSONLD_FIRST, rd.ON)
    soup = _soup(block, NO_RAIL)
    chosen = _chosen_index(soup)
    rev = _rev_index(soup)
    assert chosen == rev == want_index, "CE1 %s: index %r, ancestor search %r" % (case, chosen, rev)
    if want == UNCHECKED:
        return
    words = []
    res = _step(_soup(block, NO_RAIL), words)
    if want is None:
        assert res is None, "CE1 %s: a price" % case
        assert words == ["no_price_span"], "CE1 %s: words %r" % (case, words)
    else:
        assert rd._same(rd._core(res), want), "CE1 %s: %r" % (case, rd._core(res))


#: CE2: (id, body, want); every want is the zone a single start-to-close search per element gives.
CE2_CASES = (
    ("title_and_h1", "<title>Access Denied</title><h1>Shop</h1>", "Access Denied \n Shop"),
    ("upper_tags", "<TITLE>A</TITLE><H2 class='x'>B</H2>", "A \n B"),
    ("mixed_close", "<h1>A</h2><h2>B</h1>", "A \n B"),
    ("h1x_start", "<h1x>A</h1>", "A"),
    ("h12_start", "<h12>A</h2>", "A"),
    ("h3_ignored", "<h3>A</h3><h1>B</h1>", "B"),
    ("close_space", "<h1>A</h1 ><h2>B</h2>", "A  B"),
    ("no_close", "<title>A<h1>B", ""),
    ("no_gt", "<title A <h1 B", ""),
    ("gt_in_attr", "<h1 data-x='a>b'>C</h1>", "b'>C"),
    ("dotted_i", "<t" + DOTTED_I + "tle>A</t" + DOTLESS_I + "tle>", "A"),
    ("inner_tags", "<title>A <b>B</b> C</title>", "A  B  C"),
    ("open_lt_run", "<title>A" + "<" * 30 + "</title>", "A" + "<" * 30),
    ("lt_then_gt", "<title><<a>b</title>", " b"),
    ("forty_one", "<h1>x</h1>" * 41 + "<h2>y</h2>", " \n ".join(["x"] * 40)),
    ("forty_then_open", "<h1>x</h1>" * 40 + "<h1>" * 5, " \n ".join(["x"] * 40)),
    ("title_then_forty_one", "<title>T</title>" + "<h1>x</h1>" * 41, " \n ".join(["T"] + ["x"] * 40)),
    ("title_after_h1", "<h1>A</h1><title>B</title>", "B \n A"),
    ("empty", "", ""),
)


@_runner.mark.parametrize("case, body, want", CE2_CASES, ids=[c[0] for c in CE2_CASES])
def test_px1c_ce2__wall_zone_table(case, body, want):
    """CE2: the wall-anchor zone gives the same text as a single start-to-close search per element,
    case by case."""
    assert ps._wall_anchor_zone(body) == want, "CE2 %s: the zone differs" % case


#: CE3: (id, text, want); want is the codes of the matches, in order.
CE3_CASES = (
    ("usd1eur", "USD1EUR", ["USD"]),
    ("usd12eur", "USD12EUR", ["USD", "EUR"]),
    ("aed1usd2", "AED1USD2", ["AED", "USD"]),
    ("aed_100_usd", "AED 100 USD", ["AED", "USD"]),
    ("one_eur", "1EUR", ["EUR"]),
    ("four_spaces", "1" + " " * 4 + "SAR", []),
    ("saree", "SAREE 5", []),
    ("sar_letter_after", "5 SARx", []),
    ("letter_digit_sar", "x5SAR", ["SAR"]),
    ("tab_aed", "1,234.50\tAED", ["AED"]),
    ("try_code", "TRY 5", ["TRY"]),
    ("digits_40", "1" * 40, []),
    ("digits_40_aed", "1" * 40 + " AED", ["AED"]),
    ("digits_40_letter", "1" * 40 + "   x", []),
    ("arabic_digits_kwd", ARABIC_ONE_TWO + " KWD", ["KWD"]),
    ("four_letters", "ABCD 5", []),
    ("eur5usd", "EUR5USD", ["EUR"]),
    ("dots_commas_qar", "5.5.5,5 QAR", ["QAR"]),
    ("usd_eur_5", "USD EUR 5", ["EUR"]),
)


@_runner.mark.parametrize("case, text, want", CE3_CASES, ids=[c[0] for c in CE3_CASES])
def test_px1c_ce3__text_currency_scan_table(case, text, want):
    """CE3: the visible-text currency scan gives the same matches as the pattern's finditer, case by
    case."""
    scan = getattr(ps, "_adjacent_currency_matches", None)
    matches = list(scan(text)) if scan is not None else list(ps._ADJACENT_CURRENCY_RE.finditer(text))
    codes = [m.group(1) or m.group(2) for m in matches]
    assert codes == want, "CE3 %s: codes %r" % (case, codes)
    spans = [(m.start(), m.end()) for m in matches]
    base = [(m.start(), m.end()) for m in ps._ADJACENT_CURRENCY_RE.finditer(text)]
    assert spans == base, "CE3 %s: spans %r, finditer %r" % (case, spans, base)
