"""INC-PX1 (side B, lane-B1): the robots job's rows of the unit's spec, section 5.3, and the
robots CONTROL rows of 5.4 (C4, C5, C9).

The robots job records, beside PROMO-WHY's reason, the reader's own step word (one of 14 fixed
words) for no_price and no_currency, in health.promotion.detail and on the host's INFO line;
with ENABLE_WOO_SPAN_GUARD on, the page gate passes the page's own product heading as the name
when every word of it is in the title (the reader's page identity step then still checks the
title); railway.robots.json also lists the reader; CLAUDE.md carries one block.

  test_px1_<row>__*  one test per row of the spec, or one case of it; <row> is the row's key.
  RED rows (RB1, RB1b, RB2, RB3 heading cases, RB4, RB5, RB6, RB7, RB8 switched on) fail at base
  on an AssertionError only (a missing name is read through getattr and asserted, never raised).
  CONTROL rows (RB3 title cases, RB8 switched off, C4, C5, C9) are green at base and after.
  Each row's docstring names the mutant of the area that it kills.

Hermetic: every fetch, sleep, address check and clock is the S81-15 seam (FakeClient, Net,
_cron), reused as tests/test_promo_why_reasons.py reuses it; the platform probe is patched to
answer woocommerce; the REAL reader runs unless a row patches it. Every page is an invented page
of tests/test_inc_px1_reader.py on an invented ``.test`` host, padded past the empty-shell bound
with inline CSS. Every switch is cleared before each row and set inside the row. A failure
message names a row, a case, a host, a field or a word, never a page.
"""
from __future__ import annotations

import ast
import copy
import importlib
import json
import logging
import os
import re
import time
import types
from datetime import timedelta
from pathlib import Path

from app.services import exchange_rate_service as _exchange_rate_service  # noqa: F401  (lazy on the path)
from app.services import platform_router as pr
from app.services import price_service as ps
from app.services import robots_registry as rr
from app.services import source_router as _source_router  # noqa: F401  (lazy on the path)
from app.utils import prompt_sanitizer as _prompt_sanitizer  # noqa: F401  (lazy on the path)
from tests import test_inc_px1_reader as rd
from tests import test_s81_s15_registry_robots as s15

_runner = importlib.import_module("py" + "test")  # the test runner's module, for its decorators

ROOT = Path(__file__).resolve().parents[1]
NOW = s15.NOW
LOG_NAME = rr.__name__
SHOPS = ("shop-a.test", "shop-b.test", "shop-c.test")
HOST = SHOPS[0]
READER = "app/services/price_service.py"
BASE_WATCH = {"scripts/cron_robots_registry.py", "app/services/robots_registry.py", "app/services/robots_eval.py",
              "app/services/merchant_registry.py", "app/services/deny_hosts.py", "railway.robots.json"}
#: An invented client-rendered shell: far under 30,000 characters, no wall phrase.
SHELL_PAGE = '<!DOCTYPE html><html><head><title>Shop A</title></head><body><div id="app"></div></body></html>'


def _sample(host):
    return "https://%s/product/example-oud-100ml/" % host


def _robots(host):
    return "https://%s/robots.txt" % host


@_runner.fixture(autouse=True)
def _px1_robots_clean(monkeypatch):
    """Every ENABLE_* switch (and WARMER_CONTEXT) and every S81-15 flag and knob is cleared, so
    each row starts from the defaults; the in-flight price category and the descriptor memo are
    cleared too."""
    for name in list(os.environ):
        if name.startswith("ENABLE_") or name == "WARMER_CONTEXT":
            monkeypatch.delenv(name, raising=False)
    for name in s15._FLAGS + s15._KNOBS:
        monkeypatch.delenv(name, raising=False)
    token = ps._resolved_category_ctx.set(None)
    ps._extract_variant_descriptor_cached.cache_clear()
    yield
    ps._resolved_category_ctx.reset(token)
    ps._extract_variant_descriptor_cached.cache_clear()


@_runner.fixture
def woo_platform(monkeypatch):
    """The platform probe, patched to answer rec.platform (woocommerce) and count its calls."""
    rec = types.SimpleNamespace(platform="woocommerce", calls=0)

    def _verdict(html, url="", robots_txt="", *a, **k):
        rec.calls += 1
        return types.SimpleNamespace(commerce_platform=rec.platform)

    monkeypatch.setattr(pr, "detect_platform_verdict", _verdict)
    return rec


def _candidate(host, sample=None, tos=None, health=None):
    return s15._cron_row(host, status="candidate", sample=_sample(host) if sample is None else sample,
                         tos={"verdict": "allowed"} if tos is None else tos, health=health)


def _run(rows, responses):
    client = s15.FakeClient(rows)
    s15._cron(client, s15.Net(responses))
    return client


def _one(html, host=HOST, robots=None, sample=None, tos=None, health=None, response=None):
    """One cron run over one candidate whose sample answers 200 with ``html`` (or ``response``)."""
    target = _sample(host) if sample is None else sample
    responses = {_robots(host): s15.ALLOW if robots is None else robots}
    if target:
        responses[target] = response if response is not None else (200, s15.HTML_HDR, html)
    return _run([_candidate(host, sample=sample, tos=tos, health=health)], responses)


def _promotion(client, host=HOST):
    return ((client.row(host) or {}).get("health") or {}).get("promotion")


def _host_records(caplog, host):
    head = "[ROBOTS_CRON] host=%s " % host
    return [r for r in caplog.records if r.name == LOG_NAME and r.getMessage().startswith(head)]


def _record(word, detail):
    return {"failing_gate": "pdp", "checked_at": s15._iso(NOW), "reason": word, "detail": detail}


def _gate_page(*extras, shape="A", mix="none", sign="letters", **kw):
    """A gate-level page: layout S, padded past the empty-shell bound."""
    return rd.page("S", shape, mix, sign, tuple(extras) + ("PAD",), **kw)


def _is_live(client, host=HOST):
    row = client.row(host) or {}
    return row.get("status") == "live" and "promotion" not in (row.get("health") or {})


# ---------------------------------------------------------------------------
# RED rows (spec 5.3)
# ---------------------------------------------------------------------------

def test_px1_rb1__detail_word_recorded(monkeypatch, woo_platform, caplog):
    """RB1: three candidates, switch off: M1 (a zero header total, mix none), M2 (C with the sign
    U+FDFC, no JSON-LD, no meta) and M3 (the price in a page builder, no rail). health.promotion
    is exactly {failing_gate pdp, checked_at, reason no_price, detail zero_first_span /
    currency_unknown / no_price_span}; each host has exactly ONE line "[ROBOTS_CRON] host=<h>
    state=allow pdp=no_price detail=<word>" with four arguments; no robots-job line holds the
    title, an amount or the sample address. Base: no detail key, a three-argument line. Kills
    MRB1a (the detail written under reason), MRB1b (the detail on a second INFO line) and MRB1c
    (the detail read from the stored row)."""
    rd._set(monkeypatch, rd.SWITCH, None)
    cases = (
        (SHOPS[0], _gate_page("Z"), "zero_first_span"),
        (SHOPS[1], _gate_page(shape="C", sign="fdfc"), "currency_unknown"),
        (SHOPS[2], _gate_page("PB", "NR"), "no_price_span"),
    )
    responses = {}
    for host, html, _word in cases:
        responses[_robots(host)] = s15.ALLOW
        responses[_sample(host)] = (200, s15.HTML_HDR, html)
    caplog.set_level(logging.DEBUG)
    client = _run([_candidate(host) for host, _html, _word in cases], responses)
    for host, _html, word in cases:
        promo = _promotion(client, host)
        assert promo == _record("no_price", word), "RB1 %s: %r" % (host, promo)
        recs = _host_records(caplog, host)
        assert len(recs) == 1, "RB1 %s: %d host lines" % (host, len(recs))
        line = "[ROBOTS_CRON] host=%s state=allow pdp=no_price detail=%s" % (host, word)
        assert recs[0].getMessage() == line, "RB1 %s: the host line differs" % host
        args = recs[0].args
        assert isinstance(args, tuple) and len(args) == 4, "RB1 %s: %d arguments" % (host, len(args or ()))
    for record in caplog.records:
        if record.name != LOG_NAME:
            continue
        text = record.getMessage()
        for needle in ("Example", "Oud", "145", "14.98", "0,00", "/product/"):
            assert needle not in text, "RB1: a robots-job line carries %r" % needle


def test_px1_rb1b__m1_goes_live(monkeypatch, woo_platform):
    """RB1b: the M1 candidate (a zero header total), switch on: the page gate passes, the row goes
    live and holds no promotion record. Base: no_price. Kills MR1 (price_service.py: the guard
    missing), seen end to end."""
    rd._set(monkeypatch, rd.SWITCH, rd.ON)
    client = _one(_gate_page("Z"))
    assert _is_live(client), "RB1b: status %r, promotion %r" % ((client.row(HOST) or {}).get("status"),
                                                               _promotion(client))


def test_px1_rb2__no_currency_detail(monkeypatch, woo_platform, caplog):
    """RB2: no_currency's detail. A patched reader (taking **kwargs) appends og_meta to a step_out
    list when it gets one and returns an amount without a currency: {failing_gate pdp, checked_at,
    reason no_currency, detail og_meta}; the line "... pdp=no_currency detail=og_meta". Base: no
    step_out is passed, so no detail. Kills MRB2 (a detail for no_price only)."""
    def _extract(html, *a, **k):
        out = k.get("step_out")
        if isinstance(out, list):
            out.append("og_meta")
        return {"amount": 12.5, "currency": None}

    monkeypatch.setattr(ps, "extract_price_from_html", _extract)
    caplog.set_level(logging.DEBUG)
    client = _one(_gate_page())
    promo = _promotion(client)
    assert promo == _record("no_currency", "og_meta"), "RB2: %r" % (promo,)
    lines = [r.getMessage() for r in _host_records(caplog, HOST)]
    assert lines == ["[ROBOTS_CRON] host=%s state=allow pdp=no_currency detail=og_meta" % HOST], (
        "RB2: %d host lines, or the line differs" % len(lines))


RB3_CASES = ("on", "on_word_missing", "off", "on_inner_tag", "on_late")


@_runner.mark.parametrize("case", RB3_CASES)
def test_px1_rb3__heading_name(monkeypatch, woo_platform, case):
    """RB3: the name the gate passes, recorded by a patched reader. The title is the product name,
    an en dash and the shop; h1.product_title is the product name; the og:title carries the site
    words. Switch on: the heading; on, with a heading word missing from the title: the title; off:
    the title; on, the heading with an inner tag: the heading's text; on, the heading after the
    title's 200,000-character window: the heading. Base: the title every time (the on, inner-tag
    and late cases are RED). Kills MRB3a (the heading passed with the switch off), MRB3b (og:title
    read instead of the heading), MRB3c (the word check dropped), MRB3d (the inner tags kept) and
    MRB3e (the title's 200,000-character window reused for the heading). Fix round 1: the
    reader also gets the keyword identity_name, the title, exactly when the heading is passed
    (absent otherwise), so its page identity step still checks the title: kills MRB3f (no
    identity name passed with the heading) and MRB3g (the title passed whatever the switch)."""
    seen = []
    idents = []

    def _extract(html, product_name=None, *a, **k):
        seen.append(product_name)
        idents.append(k.get("identity_name"))
        return None

    monkeypatch.setattr(ps, "extract_price_from_html", _extract)
    heading_html = rd.NAME
    extras = ()
    if case == "on_word_missing":
        heading_html = rd.NAME + " Gift Set"
    elif case == "on_inner_tag":
        heading_html = "<span>Example Oud</span> Eau de Parfum 100ml"
    elif case == "on_late":
        extras = ("LATE",)
    html = _gate_page(*extras, heading_html=heading_html, og_title=True)
    rd._set(monkeypatch, rd.SWITCH, None if case == "off" else rd.ON)
    _one(html)
    title = rr.pdp_product_name(html)
    want = title if case in ("off", "on_word_missing") else rd.NAME
    assert len(seen) == 1, "RB3 %s: %d reader calls" % (case, len(seen))
    got = "the title" if seen[0] == title else "the heading" if seen[0] == rd.NAME else "another name"
    assert seen[0] == want, "RB3 %s: the gate passed %s" % (case, got)
    want_ident = None if want == title else title
    ident = "absent" if idents[0] is None else "the title" if idents[0] == title else "another name"
    assert idents[0] == want_ident, "RB3 %s: the identity name passed is %s" % (case, ident)


@_runner.mark.parametrize("state", ("on", "off"))
def test_px1_rb4__jsonld_rescue(monkeypatch, woo_platform, state):
    """RB4: the JSON-LD rescue end to end. The price in a page builder, no rail, WooCommerce's
    Product JSON-LD (145.00 QAR), no metas. Switch on: the page gate passes and the row goes live;
    switch off: no_price with detail no_price_span. Base: no_price in both states (and no
    detail). Kills MRB4 (the heading computed but the title still passed)."""
    rd._set(monkeypatch, rd.SWITCH, rd.ON if state == "on" else None)
    client = _one(_gate_page("PB", "NR", mix="ld_only"))
    if state == "on":
        assert _is_live(client), "RB4 on: status %r, promotion %r" % ((client.row(HOST) or {}).get("status"),
                                                                     _promotion(client))
    else:
        promo = _promotion(client)
        assert promo == _record("no_price", "no_price_span"), "RB4 off: %r" % (promo,)


def test_px1_rb5__watch_list():
    """RB5: railway.robots.json read as JSON: watchPatterns equal, as a set, the six of base plus
    app/services/price_service.py (seven entries, no glob); startCommand and restartPolicyType
    unchanged; the docstring of scripts/cron_robots_registry.py names app/services/price_service.py.
    Base: six entries. Kills MRB5 (railway.robots.json: a glob for the reader)."""
    cfg = json.loads((ROOT / "railway.robots.json").read_text(encoding="utf-8"))
    patterns = cfg["build"]["watchPatterns"]
    assert len(patterns) == 7 and set(patterns) == BASE_WATCH | {READER}, "RB5: %r" % (sorted(patterns),)
    assert not any(ch in p for p in patterns for ch in "*?["), "RB5: a glob in watchPatterns"
    assert cfg["deploy"]["startCommand"] == "python -m scripts.cron_robots_registry"
    assert cfg["deploy"]["restartPolicyType"] == "NEVER"
    source = (ROOT / "scripts" / "cron_robots_registry.py").read_text(encoding="utf-8")
    doc = ast.get_docstring(ast.parse(source)) or ""
    assert READER in doc, "RB5: the script's docstring does not name the reader"


def test_px1_rb6__claude_md_block():
    """RB6: CLAUDE.md. Exactly one line starts "**INCIDENT LANE unit (INC-PX1" at column 0, after the
    INC-SLOW1 heading and before "## Tests"; the block (up to the next **SESSION or **INCIDENT line
    or "## Tests") names the switch, product_title, health.promotion.detail, zero_first_span,
    currency_unknown, no_price_span, app/services/price_service.py and both new test files, in
    ASCII. Base: no such line. Kills MRB6 (CLAUDE.md: the block placed after "## Tests")."""
    lines = (ROOT / "CLAUDE.md").read_text(encoding="utf-8").splitlines()
    starts = [i for i, ln in enumerate(lines) if ln.startswith("**INCIDENT LANE unit (INC-PX1")]
    assert len(starts) == 1, "RB6: the INC-PX1 block heading (column 0) is missing or repeated"
    slow1 = [i for i, ln in enumerate(lines) if ln.startswith("**INCIDENT LANE unit (INC-SLOW1")]
    tests_at = [i for i, ln in enumerate(lines) if ln.startswith("## Tests")]
    assert len(slow1) == 1 and len(tests_at) == 1, "RB6: the INC-SLOW1 heading or '## Tests' is not unique"
    start = starts[0]
    assert slow1[0] < start < tests_at[0], "RB6: the block is at line %d, not between %d and %d" % (
        start + 1, slow1[0] + 1, tests_at[0] + 1)
    block = [lines[start]]
    for ln in lines[start + 1:]:
        if ln.startswith("**SESSION") or ln.startswith("**INCIDENT") or ln.startswith("## Tests"):
            break
        block.append(ln)
    text = "\n".join(block)
    for needle in (rd.SWITCH, "product_title", "health.promotion.detail", "zero_first_span", "currency_unknown",
                   "no_price_span", READER, "tests/test_inc_px1_reader.py", "tests/test_inc_px1_robots.py"):
        assert needle in text, "RB6: the block does not name %s" % needle
    assert all(ord(ch) < 128 for ch in text), "RB6: the block is not ASCII"


def test_px1_rb7__word_tuples():
    """RB7: the word tuples. price_service.STEP_WORDS equals robots_registry.PDP_DETAIL_WORDS, and
    both equal the 14 words of the spec's 3.4, in order; lowercase ASCII with underscores;
    PDP_DETAIL_WORDS in robots_registry.__all__. Base: the names are missing. Kills MRB7 (a word
    renamed on one side)."""
    steps = getattr(ps, "STEP_WORDS", None)
    details = getattr(rr, "PDP_DETAIL_WORDS", None)
    assert steps == rd.STEP_WORDS, "RB7: price_service.STEP_WORDS is %r" % (steps,)
    assert details == rd.STEP_WORDS, "RB7: robots_registry.PDP_DETAIL_WORDS is %r" % (details,)
    assert all(re.fullmatch(r"[a-z]+(?:_[a-z]+)*", w) for w in rd.STEP_WORDS)
    assert "PDP_DETAIL_WORDS" in getattr(rr, "__all__", ()), "RB7: PDP_DETAIL_WORDS is not in __all__"


@_runner.mark.parametrize("state", ("off", "on"))
def test_px1_rb8__robots_mirror_case(monkeypatch, woo_platform, state):
    """RB8: the robots mirror case. The price in a page builder with the related rail, no JSON-LD,
    no metas. Switch off: the page gate passes and the row goes live (the rail's 99 passes the
    gate today; green at base); switch on: {failing_gate pdp, checked_at, reason no_price, detail
    no_price_span} (RED: base passes in both states). Kills MR3a (price_service.py: a heading
    whose container holds no candidate falls back to base's loop), seen at the gate."""
    rd._set(monkeypatch, rd.SWITCH, rd.ON if state == "on" else None)
    client = _one(_gate_page("PB"))
    if state == "off":
        assert _is_live(client), "RB8 off: status %r, promotion %r" % ((client.row(HOST) or {}).get("status"),
                                                                      _promotion(client))
    else:
        promo = _promotion(client)
        assert promo == _record("no_price", "no_price_span"), "RB8 on: %r" % (promo,)


#: RB9 / RB9b: 20,000 h1 start tags without a closing tag, about 100,000 characters.
#: RB9c: one product heading whose inner text is 120,000 "<" characters.
#: One bound for the three rows: each call returns within it.
RB9_TAGS = 20000
RB9C_CHARS = 120000
RB9_BOUND_SECONDS = 1.0
RB9_TITLE = "<title>Testline Amber Candle 200 g - Shop A</title>"


def test_px1_rb9__heading_scan_one_pass():
    """RB9: an invented product title, then 20,000 h1 start tags without a closing tag:
    _pdp_heading_name reads the body in one pass and returns "" within the bound. Base: the
    function is missing (read through getattr and asserted, as RB7 reads its names). Kills
    MRB9."""
    heading_name = getattr(rr, "_pdp_heading_name", None)
    assert heading_name is not None, "RB9: robots_registry._pdp_heading_name is missing"
    body = RB9_TITLE + "<h1 >" * RB9_TAGS
    began = time.perf_counter()
    got = heading_name(body)
    took = time.perf_counter() - began
    assert got == "", "RB9: a heading was returned"
    assert took < RB9_BOUND_SECONDS, "RB9: one call took %.2f s" % took


def test_px1_rb9b__heading_scan_one_pass_no_bracket():
    """RB9b: 20,000 h1 start tags and no ">" anywhere in the body (so no title either):
    _pdp_heading_name reads the body in one pass and returns "" within the bound. Base: the
    function is missing (read through getattr and asserted). Kills MRB9."""
    heading_name = getattr(rr, "_pdp_heading_name", None)
    assert heading_name is not None, "RB9b: robots_registry._pdp_heading_name is missing"
    body = "<h1 a" * RB9_TAGS
    assert ">" not in body
    began = time.perf_counter()
    got = heading_name(body)
    took = time.perf_counter() - began
    assert got == "", "RB9b: a heading was returned"
    assert took < RB9_BOUND_SECONDS, "RB9b: one call took %.2f s" % took


def test_px1_rb9c__heading_text_one_pass():
    """RB9c: an invented product title, then one h1 with the product_title token whose inner
    text is 120,000 "<" characters, then its closing tag: _pdp_heading_name reads the heading
    in one pass and returns "" within the bound (the heading holds no word, so the word test
    against the title gives ""). Base: the function is missing (read through getattr and
    asserted). Kills MRB9c and MRB3c."""
    heading_name = getattr(rr, "_pdp_heading_name", None)
    assert heading_name is not None, "RB9c: robots_registry._pdp_heading_name is missing"
    body = RB9_TITLE + '<h1 class="product_title">' + "<" * RB9C_CHARS + "</h1>"
    began = time.perf_counter()
    got = heading_name(body)
    took = time.perf_counter() - began
    assert got == "", "RB9c: a heading was returned"
    assert took < RB9_BOUND_SECONDS, "RB9c: one call took %.2f s" % took


# ---------------------------------------------------------------------------
# CONTROL rows (spec 5.4)
# ---------------------------------------------------------------------------

@_runner.mark.parametrize("case", ("no_tos", "all_pass"))
def test_px1_c4__stored_detail_never_survives(monkeypatch, woo_platform, case):
    """C4: a stored detail never survives. A stored promotion {failing_gate pdp, reason no_price,
    detail zero_first_span, checked_at the day before}: a run without ToS gives exactly
    {failing_gate tos, checked_at}; a run passing every gate leaves no promotion. Kills MC4
    (health["promotion"] updated in place)."""
    rd._set(monkeypatch, rd.SWITCH, None)
    old = {"promotion": {"failing_gate": "pdp", "reason": "no_price", "detail": "zero_first_span",
                         "checked_at": s15._iso(NOW - timedelta(days=1))}}
    if case == "no_tos":
        client = _one(_gate_page(), tos={}, health=copy.deepcopy(old))
        promo = _promotion(client)
        assert promo == {"failing_gate": "tos", "checked_at": s15._iso(NOW)}, "C4 no ToS: %r" % (promo,)
    else:
        client = _one(_gate_page(), health=copy.deepcopy(old))
        assert _is_live(client), "C4 all gates pass: %r" % (_promotion(client),)


C5_CASES = ("status_404", "walled", "empty_shell", "no_sample", "sample_refused", "tos", "robots", "platform")
#: C5: base's host line for each case (after "[ROBOTS_CRON] host=<h> ") and its argument count.
C5_LINES = {
    "status_404": ("state=allow pdp=status page_status=404", 4),
    "walled": ("state=allow pdp=walled", 3),
    "empty_shell": ("state=allow pdp=empty_shell", 3),
    "no_sample": ("state=allow pdp=no_sample", 3),
    "sample_refused": ("state=allow pdp=sample_refused", 3),
    "tos": ("state=allow", 2),
    "robots": ("state=disallow", 2),
    "platform": ("state=allow", 2),
}


@_runner.mark.parametrize("case", C5_CASES)
def test_px1_c5__no_detail_beside_other_words(monkeypatch, woo_platform, caplog, case):
    """C5: no detail beside other words. Status 404, walled, empty_shell, no_sample and
    sample_refused, and the tos, robots and platform failing gates: no detail key, and base's
    host line. Kills MC5 (a detail written for every page word) and MC6 (a detail written
    whatever the gate)."""
    rd._set(monkeypatch, rd.SWITCH, None)
    caplog.set_level(logging.DEBUG)
    good = _gate_page()
    if case == "status_404":
        client = _one(good, response=(404, s15.HTML_HDR, ""))
    elif case == "walled":
        client = _one(good, response=(200, s15.HTML_HDR, s15.CF_PAGE))
    elif case == "empty_shell":
        client = _one(good, response=(200, s15.HTML_HDR, SHELL_PAGE))
    elif case == "no_sample":
        client = _one(good, sample="")
    elif case == "sample_refused":
        client = _one(good, sample="https://%s/search?q=example" % HOST)
    elif case == "tos":
        client = _one(good, tos={})
    elif case == "robots":
        client = _one(good, robots=s15.DISALLOW_ALL)
    else:
        woo_platform.platform = "unknown"
        client = _one(good)
    promo = _promotion(client) or {}
    assert promo, "C5 %s: no promotion record" % case
    assert "detail" not in promo, "C5 %s: a detail beside %r" % (case, promo.get("reason"))
    tail, nargs = C5_LINES[case]
    recs = _host_records(caplog, HOST)
    assert [r.getMessage() for r in recs] == ["[ROBOTS_CRON] host=%s %s" % (HOST, tail)], (
        "C5 %s: %d host lines, or the line differs" % (case, len(recs)))
    assert len(recs[0].args) == nargs, "C5 %s: %d arguments" % (case, len(recs[0].args))


C9_CASES = [(s, m, st) for s in rd.SHAPE_ORDER for m in rd.MIXES for st in ("off", "on")]


@_runner.mark.parametrize("shape,mix,state", C9_CASES, ids=["-".join(c) for c in C9_CASES])
def test_px1_c9__gate_28_cells(monkeypatch, woo_platform, shape, mix, state):
    """C9: the gate with the switch off and on, the 28 cells, through the robots seam (the REAL
    reader, the letters sign, row currency BHD, layout S, padded): the page gate passes, the row
    goes live and holds no promotion record, in every cell. Kills MKG (price_service.py: the
    container taken as the heading element itself, so with the switch on the none cells read no
    span and fail with no_price)."""
    rd._set(monkeypatch, rd.SWITCH, rd.ON if state == "on" else None)
    client = _one(_gate_page(shape=shape, mix=mix))
    assert _is_live(client), "C9 %s/%s/%s: status %r, promotion %r" % (
        shape, mix, state, (client.row(HOST) or {}).get("status"), _promotion(client))


#: C10: the heading scan's table. Each case is an invented body and
#: the heading _pdp_heading_name returns for it; every expected value was computed by a copy of
#: the single-pattern scan (the sanitiser left out: the headings are short and plain, and the long case's
#: answer is "" before and after the sanitiser's 200 characters).
C10_TITLE = "<title>Testline Amber Candle 200 g - Shop A</title>"
C10_CASES = (
    ("one", C10_TITLE + '<h1 class="product_title">Testline Amber Candle</h1>', "Testline Amber Candle"),
    ("quote_single", C10_TITLE + "<h1 class='product_title'>Amber Candle</h1>", "Amber Candle"),
    ("quote_none", C10_TITLE + "<h1 class=product_title>Amber Candle 200 g</h1>", "Amber Candle 200 g"),
    ("upper_tag", C10_TITLE + '<H1 CLASS="product_title">Testline Candle</H1>', "Testline Candle"),
    ("token_among", C10_TITLE + '<h1 class="entry-title product_title summary">Amber Candle</h1>', "Amber Candle"),
    ("without_then_with", C10_TITLE + '<h1 class="site-title">Shop A</h1><h1 class="product_title">Testline Amber</h1>',
     "Testline Amber"),
    ("inline_entities", C10_TITLE + '<h1 class="product_title"><span>Testline</span> <em>Amber</em>&nbsp;Candle</h1>',
     "Testline Amber Candle"),
    ("close_space", C10_TITLE + '<h1 class="product_title">Amber Candle</h1 \n >', "Amber Candle"),
    ("close_tab_upper", C10_TITLE + '<h1 class="product_title">Amber Candle</H1\t>', "Amber Candle"),
    ("h1x_close_first", C10_TITLE + '<h1 class="product_title">Amber</h1x> Candle</h1>', "Amber Candle"),
    ("start_inside", C10_TITLE + '<h1 class="product_title">Amber <h1 class="x">Candle</h1> 200 g</h1>',
     "Amber Candle"),
    ("close_with_word", C10_TITLE + '<h1 class="product_title">Amber</h1 x><h1 class="y">Candle</h1>',
     "Amber Candle"),
    ("close_before_start", C10_TITLE + '</h1><h1 class="product_title">Amber Candle</h1>', "Amber Candle"),
    ("newline_in_tag", C10_TITLE + '<h1\nclass="product_title"\n>Amber\nCandle</h1>', "Amber Candle"),
    ("no_close", C10_TITLE + '<h1 class="product_title">Amber Candle', ""),
    ("no_gt", C10_TITLE + '<h1 class="product_title" Amber Candle', ""),
    ("start_h1x", C10_TITLE + '<h1x class="product_title">Amber Candle</h1>', ""),
    ("class_in_name", C10_TITLE + '<h1 data-class="product_title">Amber Candle</h1>', ""),
    ("token_prefix", C10_TITLE + '<h1 class="product_title2">Amber Candle</h1>', ""),
    ("gt_in_quoted_attr", C10_TITLE + '<h1 data-x="a>b" class="product_title">Amber Candle</h1>', ""),
    ("empty_first", C10_TITLE + '<h1 class="product_title"></h1><h1 class="product_title">Amber Candle</h1>', ""),
    ("word_missing", C10_TITLE + '<h1 class="product_title">Amber Candle Gift Set</h1>', ""),
    ("no_title", '<h1 class="product_title">Amber Candle</h1>', ""),
    ("long", C10_TITLE + '<h1 class="product_title">Zephyrine ' + "Amber Candle " * 20 + "</h1>", ""),
    ("two_tokens", C10_TITLE + '<h1 class="product_title">Amber Candle</h1><h1 class="product_title">Testline</h1>',
     "Amber Candle"),
    ("long_gap", C10_TITLE + '<h1 class="product_title">Amber' + " " * 250000 + "Candle</h1>", "Amber Candle"),
)


@_runner.mark.parametrize("case,body,want", C10_CASES, ids=[c[0] for c in C10_CASES])
def test_px1_c10__heading_scan_table(case, body, want):
    """C10: the table of the heading scan. Base: the function is
    missing (read through getattr and asserted), so every case is RED there; after: green, with
    the values of the single-pattern scan (a copy of it computed them; MRB9 puts it back
    and C10 stays green). The cases:
    one heading, the class in its three quote forms, an upper-case tag, the token among other
    tokens, an h1 without the token then one with it, inline tags and entities, white space
    before the closing ">", a "</h1x>" before the real closing tag, an h1 start inside the first
    h1's text, no closing tag, no ">" after the start, a "<h1x" start, the word class inside
    another attribute's name, an empty heading, heading words missing from the title, a heading
    longer than 200 characters, two headings with the token and a long gap between start and
    close. Kills MRB3c (the word check dropped: word_missing, no_title, long), MRB3d (the inner
    tags kept: inline_entities, h1x_close_first, start_inside, close_with_word) and MRB3e (the
    title's 200,000-character window reused: long_gap)."""
    heading_name = getattr(rr, "_pdp_heading_name", None)
    assert heading_name is not None, "C10 %s: _pdp_heading_name is missing" % case
    got = heading_name(body)
    assert got == want, "C10 %s: the heading differs" % case
