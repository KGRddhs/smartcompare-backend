"""INC-PX1b: the page title is read in one pass over its window; with ENABLE_WOO_SPAN_GUARD on, the
WooCommerce span step reads at most _WOO_SPAN_MAX_CANDIDATES candidates inside the heading's parent
and gives the step word span_cap when one more follows. Every page is invented."""
from __future__ import annotations

import importlib
import logging
import os
import time

from app.services import price_service as ps
from app.services import robots_registry as rr
from tests import test_inc_px1_reader as rd
from tests import test_inc_px1_robots as rb
from tests.test_inc_px1_robots import woo_platform  # noqa: F401  (the platform fixture, as RB1 and RB8 use it)

_runner = importlib.import_module("py" + "test")  # the test runner's module, for its decorators

#: The span step's bound, in candidates read inside the heading's parent.
CAP = 8
#: RT1 / RT1b: one call returns within this bound.
RT_BOUND_SECONDS = 1.0
#: The product's span as the reader returns it: (amount, currency, source_method).
PRICE = rd._want("A", "QAR")
#: CT1 dotted_i: the dotted capital I (U+0130) and the dotless small i (U+0131).
DOTTED_I = chr(0x130)
DOTLESS_I = chr(0x131)
#: CT1 long_charref: a decimal reference past the last code point decodes to U+FFFD.
REPLACEMENT = chr(0xFFFD)


@_runner.fixture(autouse=True)
def _px1b_clean(monkeypatch):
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


def _zeros_then_price(n):
    """A price block: n spans reading 0,00, then the product's span."""
    return ('<p class="zero-note">%s</p><p class="price">%s</p>'
            % (rd._span("0,00", rd.LETTERS) * n, rd._span("145,00", rd.LETTERS)))


def _struck_then_price(n):
    """A price block: n struck spans in one <del>, then the product's span."""
    return ('<p class="price"><del aria-hidden="true">%s</del>%s</p>'
            % (rd._span("200,00", rd.LETTERS) * n, rd._span("145,00", rd.LETTERS)))


def _rail_then_price(n):
    """A price block: n spans under a rail token, then the product's span."""
    return ('<div class="related">%s</div><p class="price">%s</p>'
            % (rd._span("35,00", rd.LETTERS) * n, rd._span("145,00", rd.LETTERS)))


def _read(price_block):
    """One reader call on the invented page (layout S, shape A, no JSON-LD, no meta) holding
    ``price_block``: (result, step words)."""
    return rd._words(rd.page("S", "A", "none", "letters", price_block=price_block))


# ---------------------------------------------------------------------------
# RED rows
# ---------------------------------------------------------------------------

def test_px1b_ra1__span_step_bound_value():
    """RA1: the span step's bound is CAP candidates."""
    bound = getattr(ps, "_WOO_SPAN_MAX_CANDIDATES", None)
    assert bound == CAP, "RA1: the bound is %r" % (bound,)


def test_px1b_ra2__span_step_bound_word(monkeypatch):
    """RA2: with the switch on, when one more span follows CAP skipped ones, the step gives no
    price and the word span_cap."""
    rd._set(monkeypatch, rd.SWITCH, rd.ON)
    for label, block in (("zeros", rd.CAP_BLOCK), ("struck", _struck_then_price(CAP + 1)),
                         ("rail", _rail_then_price(CAP))):
        res, out = _read(block)
        assert res is None, "RA2 %s: a price" % label
        assert out == ["span_cap"], "RA2 %s: words %r" % (label, out)


def test_px1b_ra3__span_step_reads_at_most_the_bound(monkeypatch):
    """RA3: with the switch on, the step reads at most CAP candidates."""
    rd._set(monkeypatch, rd.SWITCH, rd.ON)
    counts = {"amount": 0, "marked": 0}
    real_amount = ps._woo_span_amount
    real_marked = ps._woo_marked

    def _amount(*a, **k):
        counts["amount"] += 1
        return real_amount(*a, **k)

    def _marked(*a, **k):
        counts["marked"] += 1
        return real_marked(*a, **k)

    monkeypatch.setattr(ps, "_woo_span_amount", _amount)
    monkeypatch.setattr(ps, "_woo_marked", _marked)
    res, out = _read(_zeros_then_price(200))
    assert res is None, "RA3: a price"
    assert out == ["span_cap"], "RA3: words %r" % (out,)
    assert counts["amount"] <= CAP, "RA3: %d amount reads" % counts["amount"]
    assert counts["marked"] <= CAP, "RA3: %d marker walks" % counts["marked"]


def test_px1b_ra4__gate_records_bound_word(monkeypatch, woo_platform, caplog):  # noqa: F811
    """RA4: the gate records no_price with the detail word span_cap."""
    rd._set(monkeypatch, rd.SWITCH, rd.ON)
    caplog.set_level(logging.DEBUG)
    client = rb._one(rb._gate_page(price_block=rd.CAP_BLOCK))
    promo = rb._promotion(client)
    assert promo == rb._record("no_price", "span_cap"), "RA4: %r" % (promo,)
    recs = rb._host_records(caplog, rb.HOST)
    assert len(recs) == 1, "RA4: %d host lines" % len(recs)
    line = "[ROBOTS_CRON] host=%s state=allow pdp=no_price detail=%s" % (rb.HOST, "span_cap")
    assert recs[0].getMessage() == line, "RA4: the host line differs"
    args = recs[0].args
    assert isinstance(args, tuple) and len(args) == 4, "RA4: %d arguments" % len(args or ())


def test_px1b_rt1__title_read_one_pass():
    """RT1: pdp_product_name reads the window in one pass and returns "" within the bound.
    Base: the call is not within the bound."""
    body = "<title>" * 10000
    began = time.perf_counter()
    got = rr.pdp_product_name(body)
    took = time.perf_counter() - began
    assert got == "", "RT1: a title was returned"
    assert took < RT_BOUND_SECONDS, "RT1: not within the bound"


def test_px1b_rt1b__title_read_one_pass_no_bracket():
    """RT1b: pdp_product_name reads the window in one pass and returns "" within the bound.
    Base: the call is not within the bound."""
    body = "<title" * 33333
    assert ">" not in body
    began = time.perf_counter()
    got = rr.pdp_product_name(body)
    took = time.perf_counter() - began
    assert got == "", "RT1b: a title was returned"
    assert took < RT_BOUND_SECONDS, "RT1b: not within the bound"


# ---------------------------------------------------------------------------
# CONTROL rows
# ---------------------------------------------------------------------------

def test_px1b_ca1__span_step_under_the_bound(monkeypatch):
    """CA1: with the switch on, CAP candidates, the last one the price: the price is read; CAP
    candidates reading 0,00 and no more: no price and the word zero_first_span."""
    rd._set(monkeypatch, rd.SWITCH, rd.ON)
    res, out = _read(_zeros_then_price(CAP - 1))
    assert rd._same(rd._core(res), PRICE), "CA1: %r" % (rd._core(res),)
    assert out == ["woo_span"], "CA1: words %r" % (out,)
    res, out = _read('<p class="zero-note">%s</p>' % (rd._span("0,00", rd.LETTERS) * CAP))
    assert res is None, "CA1 zeros only: a price"
    assert out == ["zero_first_span"], "CA1 zeros only: words %r" % (out,)


def test_px1b_ca2__span_step_switch_off(monkeypatch):
    """CA2: with the switch off, the span step reads as before, past any number of struck
    spans."""
    rd._set(monkeypatch, rd.SWITCH, None)
    for label, block in (("bound block", rd.CAP_BLOCK), ("zeros", _zeros_then_price(200))):
        res, out = _read(block)
        assert res is None, "CA2 %s: a price" % label
        assert out == ["zero_first_span"], "CA2 %s: words %r" % (label, out)
    res, out = _read(_struck_then_price(CAP + 1))
    assert rd._same(rd._core(res), PRICE), "CA2 struck: %r" % (rd._core(res),)
    assert out == ["woo_span"], "CA2 struck: words %r" % (out,)


#: CT1: (id, body, want); every want is the title a single start-to-close search gives.
CT1_CASES = (
    ("one", "<title>Amber Candle</title>", "Amber Candle"),
    ("upper_tag", "<TITLE>Amber Candle</TITLE>", "Amber Candle"),
    ("mixed_close", "<title>Amber</TiTlE>", "Amber"),
    ("attrs", '<title lang="en">Amber Candle</title>', "Amber Candle"),
    ("newline_in_tag", "<title\n>Amber\nCandle</title>", "Amber Candle"),
    ("entities", "<title>Rose &amp; Oud&nbsp;100ml</title>", "Rose & Oud 100ml"),
    ("start_inside", "<title>Amber<title>Candle</title>", "Amber<title>Candle"),
    ("titles_word", "<titles>Amber</title>", "Amber"),
    ("close_space", "<title>Amber</title >", ""),
    ("no_close", "<title>Amber Candle", ""),
    ("no_gt", "<title Amber Candle", ""),
    ("close_before_start", "</title><title>Amber</title>", "Amber"),
    ("gt_in_quoted_attr", "<title data-x='a>b'>Amber</title>", "b'>Amber"),
    ("two_titles", "<title>Amber</title><title>Candle</title>", "Amber"),
    ("dotted_i", "<t" + DOTTED_I + "tle>Amber</t" + DOTLESS_I + "tle>", "Amber"),
    ("in_comment", "<!-- <title>Amber</title> --><title>Candle</title>", "Amber"),
    ("open_run_then_close", "<title>" * 3 + "Amber</title>", "<title><title>Amber"),
    ("late_start", "x" * 199990 + "<title>Amber</title>", ""),
    ("late_close", "<title>Amber" + " " * 199990 + "</title>", ""),
    ("close_in_window", "<title>Amber" + " " * 199980 + "</title>", "Amber"),
    ("no_title", "<h1>Amber</h1>", ""),
    ("long_charref", "<title>Amber &#" + "1" * 50 + "; Candle</title>",
     "Amber " + REPLACEMENT + " Candle"),
)


@_runner.mark.parametrize("case, body, want", CT1_CASES, ids=[c[0] for c in CT1_CASES])
def test_px1b_ct1__title_read_table(case, body, want):
    """CT1: pdp_product_name gives the same title as a single start-to-close search, case by
    case."""
    assert rr.pdp_product_name(body) == want, "CT1 %s: the title differs" % case
