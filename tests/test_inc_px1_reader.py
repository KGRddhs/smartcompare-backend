"""INC-PX1 (side B, lane-B1): the price reader's rows of the unit's spec, sections 5.2 and 5.4.

The WooCommerce span step of ``extract_price_from_html`` reads a price span only inside the
product heading's element, behind the new switch ENABLE_WOO_SPAN_GUARD (default OFF, read per
call); the reader names the step that decided through an optional ``step_out`` list (14 fixed
words, no switch).

  test_px1_<row>__*  one test per row of the spec, or one case of it; <row> is the row's key.
  RED rows (R1, R1s, R1z, R2, R2t, R3, R3n, L14b switched on, R4, R5, R6) fail at base on an
  AssertionError only: a missing name or parameter is read through getattr or inspect and
  asserted, never raised (the house rule of tests/test_promo_why_reasons.py).
  CONTROL rows (K001-K112, C1, C2, C3, C8, L14a, L14b switched off) are green at base and after.
  Each row's docstring names the mutant of the area that it kills.

Hermetic: every page is an invented page of an invented shop ("Shop A") on an invented ``.test``
host, written from the spec's parts (5.1); no request is made. Every switch the reader reads is
cleared before each row (their defaults apply, as the source measured with every ENABLE_*
removed) and a row sets the ones it needs inside the test, never from the real environment.
Every module the exercised paths import lazily is imported here, at collection. A failure
message names a row, a case, a field or a count, never a page.
"""
from __future__ import annotations

import importlib
import inspect
import json
import math
import os

from app.services import exchange_rate_service as _exchange_rate_service  # noqa: F401  (lazy on the path)
from app.services import price_service as ps
from app.services import robots_registry as rr
from app.services import source_router as _source_router  # noqa: F401  (lazy on the path)
from app.utils import prompt_sanitizer as _prompt_sanitizer  # noqa: F401  (lazy on the path)

_runner = importlib.import_module("py" + "test")  # the test runner's module, for its decorators

# ---------------------------------------------------------------------------
# switches
# ---------------------------------------------------------------------------

SWITCH = "ENABLE_WOO_SPAN_GUARD"
ON = "true"
#: R4 / C1: the spellings the house idiom reads as off (None: unset) and as on.
OFF_SPELLINGS = (None, "", "0", "false", "no", "off")
ON_SPELLINGS = ("true", "1", "yes", "on", " TRUE ")
JSONLD_FIRST = "ENABLE_JSONLD_FIRST"
RSC = "ENABLE_RSC_FLIGHT_PRICE"
NOT_A_PDP = "ENABLE_NOT_A_PDP_FILTER"
TWIN = "ENABLE_MATCH_TWIN_GUARDS"
OFF_WORD = "false"


def _set(monkeypatch, name, value):
    """This row's value of one switch (None: unset)."""
    if value is None:
        monkeypatch.delenv(name, raising=False)
    else:
        monkeypatch.setenv(name, value)


@_runner.fixture(autouse=True)
def _px1_clean(monkeypatch):
    """Every ENABLE_* switch (and WARMER_CONTEXT) is cleared, so each row starts from the
    defaults; the in-flight price category and the descriptor memo are cleared too."""
    for name in list(os.environ):
        if name.startswith("ENABLE_") or name == "WARMER_CONTEXT":
            monkeypatch.delenv(name, raising=False)
    token = ps._resolved_category_ctx.set(None)
    ps._extract_variant_descriptor_cached.cache_clear()
    yield
    ps._resolved_category_ctx.reset(token)
    ps._extract_variant_descriptor_cached.cache_clear()


# ---------------------------------------------------------------------------
# the invented pages (spec 5.1)
# ---------------------------------------------------------------------------

HOST = "shop-a.test"
URL = "https://shop-a.test/product/example-oud-100ml/"
NAME = "Example Oud Eau de Parfum 100ml"
#: The page title: the product name, an en dash (as on the source's measured pages), the shop.
TITLE = NAME + " " + chr(0x2013) + " Shop A"
#: The two signs of 5.1, and the unreadable riyal sign of M2 (U+FDFC) for RB1 and R5.
SIGNS = {"letters": "&#x631;.&#x642;", "qar": "QAR", "fdfc": "&#xfdfc;"}
LETTERS = SIGNS["letters"]

#: shape -> (amount shown, struck original or None, the plain amount of the JSON-LD and meta
#: mixes, the QAR result, the BHD result: round(QAR x 0.1033, 2)).
SHAPES = {
    "A": ("145,00", None, "145.00", 145.0, 14.98),
    "A2": ("145.00", None, "145.00", 145.0, 14.98),
    "A3": ("1,250.00", None, "1250.00", 1250.0, 129.12),
    "A4": ("1.250,00", None, "1250.00", 1250.0, 129.12),
    "B": ("150,00", "200,00", "150.00", 150.0, 15.5),
    "B2": ("150.00", "200.00", "150.00", 150.0, 15.5),
    "C": ("145", None, "145.00", 145.0, 14.98),
}
SHAPE_ORDER = ("A", "A2", "A3", "A4", "B", "B2", "C")
MIXES = ("none", "ld_only", "meta_only", "both")
CART_TOKENS = ("widget_shopping_cart", "widget_shopping_cart_content", "woocommerce-mini-cart", "mini-cart",
               "cart-contents", "site-header-cart", "header-cart", "wc-block-mini-cart")
RAIL_TOKENS = ("related", "upsells", "up-sells", "cross-sells", "product_list_widget")


def _pad(chars):
    """Inline CSS of at least ``chars`` characters, with no wall phrase."""
    rules, total, i = [], 0, 0
    while total < chars:
        rule = ".px1-pad-%d{margin:0;padding:0}" % i
        rules.append(rule)
        total += len(rule)
        i += 1
    return "<style>" + "".join(rules) + "</style>"


#: PAD: a gate-level page is at least 30,000 characters (the empty-shell bound); LATE: the
#: heading starts after the first 200,000 characters (the title's window).
PAD_CSS = _pad(32000)
LATE_CSS = _pad(210000)


def _span(amount, sign):
    return ('<span class="woocommerce-Price-amount amount"><bdi>%s&nbsp;'
            '<span class="woocommerce-Price-currencySymbol">%s</span></bdi></span>' % (amount, sign))


def _price_html(shape, sign):
    shown, struck = SHAPES[shape][0], SHAPES[shape][1]
    if struck is None:
        return _span(shown, sign)
    return ('<del aria-hidden="true">%s</del> <span class="screen-reader-text">Original price was: %s&nbsp;%s.'
            '</span><ins aria-hidden="true">%s</ins><span class="screen-reader-text">Current price is: %s&nbsp;%s.'
            '</span>' % (_span(struck, sign), struck, sign, _span(shown, sign), shown, sign))


def _ld(plain, name=NAME):
    data = {"@type": "Product", "name": name, "sku": "PX1-100",
            "offers": [{"@type": "Offer", "price": plain, "priceCurrency": "QAR"}]}
    return '<script type="application/ld+json">%s</script>' % json.dumps(data)


def _metas(plain, title=TITLE):
    return ('<meta property="og:title" content="%s"><meta property="product:price:amount" content="%s">'
            '<meta property="product:price:currency" content="QAR">' % (title, plain))


def page(layout="S", shape="A", mix="none", sign="letters", extras=(), heading_class="product_title entry-title",
         heading_html=NAME, title=TITLE, price_block=None, og_title=False, evidence=None):
    """P(layout, shape, mix, sign, extras) of spec 5.1. Layouts: S (the summary holds the heading
    and the price; the related rail after it), N (no summary: heading, price and rail directly in
    div.product), H0 (S without the heading). Extras: Z, S, W, W-in, T:<token>, Zin, PB, NR, RV,
    MP, F-form, F-note, BC, PAD, LATE. ``evidence``: "ld" or "meta" adds only a currency signal."""
    sg = SIGNS[sign]
    plain = SHAPES[shape][2]
    head = ["<title>%s</title>" % title]
    if mix in ("ld_only", "both"):
        head.append(_ld(plain))
    if mix in ("meta_only", "both"):
        head.append(_metas(plain, title))
    elif og_title:
        head.append('<meta property="og:title" content="%s">' % title)
    if evidence == "ld":
        head.append(_ld(plain))
    elif evidence == "meta":
        head.append('<meta property="product:price:currency" content="QAR">')
    if "LATE" in extras:
        head.append(LATE_CSS)
    elif "PAD" in extras:
        head.append(PAD_CSS)
    header = []
    if "Z" in extras:
        header.append('<div class="hdr-total">%s</div>' % _span("0,00", sg))
    if "S" in extras:
        header.append('<ul id="site-header-cart" class="site-header-cart menu"><li><a class="cart-contents" '
                      'href="/cart/">%s <span class="count">0 items</span></a></li></ul>' % _span("0,00", sg))
    if "W" in extras:
        header.append('<div class="widget_shopping_cart_content">%s</div>' % _span("35,00", sg))
    if "MP" in extras:
        header.append('<div class="menu-products">%s</div>' % _span("35,00", sg))
    if price_block is None:
        if "PB" in extras:
            price_block = ('<div class="elementor-widget-container"><p class="pb-price">%s&nbsp;%s</p></div>'
                           % (SHAPES[shape][0], sg))
        elif "F-form" in extras:
            price_block = '<form class="cart"><p class="price">%s</p></form>' % _price_html(shape, sg)
        elif "F-note" in extras:
            price_block = '<div class="cartier-note"><p class="price">%s</p></div>' % _price_html(shape, sg)
        else:
            price_block = '<p class="price">%s</p>' % _price_html(shape, sg)
    before = []
    if "Zin" in extras:
        before.append('<p class="zero-note">%s</p>' % _span("0,00", sg))
    if "W-in" in extras:
        before.append('<div class="widget_shopping_cart_content">%s</div>' % _span("35,00", sg))
    for extra in extras:
        if extra.startswith("T:"):
            before.append('<div class="%s">%s</div>' % (extra[2:], _span("35,00", sg)))
    heading = "" if layout == "H0" else '<h1 class="%s">%s</h1>' % (heading_class, heading_html)
    after = []
    if "RV" in extras:
        after.append('<div class="recently-viewed"><span class="price">%s</span></div>' % _span("99,00", sg))
    if "NR" not in extras:
        after.append('<section class="related products"><h2>Related products</h2><ul class="products">'
                     '<li class="product"><a href="/product/other-item/">Other item</a> <span class="price">%s'
                     '</span></li></ul></section>' % _span("99,00", sg))
    inner = heading + "".join(before) + price_block
    if layout == "N":
        product = inner + "".join(after)
    else:
        product = ('<div class="woocommerce-product-gallery"></div><div class="summary entry-summary">%s'
                   '<div class="woocommerce-product-details__short-description"><p>An invented fragrance.</p>'
                   '</div></div>%s' % (inner, "".join(after)))
    body_class = "product-template-default single single-product woocommerce"
    if "BC" in extras:
        body_class += " related mini-cart header-cart"
    return ('<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">%s</head><body class="%s">'
            '<header class="site-header"><p class="site-title">Shop A</p>%s</header><main class="site-main">'
            '<div id="product-77" class="product type-product">%s</div></main>'
            '<footer class="site-footer"><p>Shop A</p></footer></body></html>'
            % ("".join(head), body_class, "".join(header), product))


def gate_call(html, ask, **kw):
    """The robots gate's own call shape (robots_registry.py: the page, its title as the name,
    the ask, the host, the address)."""
    return ps.extract_price_from_html(html, rr.pdp_product_name(html), ask, HOST, URL, **kw)


def _want(shape, ask):
    if ask == "QAR":
        return (SHAPES[shape][3], "QAR", "page_scrape")
    return (SHAPES[shape][4], "BHD", "converted_usd")


def _core(res):
    """(amount, currency, source_method) of a priced dict; anything else as it is."""
    if isinstance(res, dict):
        return (res.get("amount"), res.get("currency"), res.get("source_method"))
    return res


def _same(got, want):
    if want is None or got is None:
        return got is want
    return (isinstance(got, tuple) and isinstance(got[0], (int, float)) and not isinstance(got[0], bool)
            and math.isclose(got[0], want[0], abs_tol=1e-9) and got[1:] == want[1:])


# ---------------------------------------------------------------------------
# RED rows (spec 5.2)
# ---------------------------------------------------------------------------

R1_CASES = [(s, m, sg, a) for s in SHAPE_ORDER for m in ("none", "ld_only") for sg in ("letters", "qar")
            for a in ("QAR", "BHD")]


@_runner.mark.parametrize("shape,mix,sign,ask", R1_CASES, ids=["-".join(c) for c in R1_CASES])
def test_px1_r1__m1_header_zero_total(monkeypatch, shape, mix, sign, ask):
    """R1: M1, a zero header total before the product's span, P(S, s, mix, sign, Z); switch on,
    through gate_call: the shape's amount. Base: None. Kills MR1 (the guard missing)."""
    _set(monkeypatch, SWITCH, ON)
    got = _core(gate_call(page("S", shape, mix, sign, ("Z",)), ask))
    assert _same(got, _want(shape, ask)), "R1 %s/%s/%s/%s: %r" % (shape, mix, sign, ask, got)


R1S_CASES = [(s, sg) for s in ("A", "C") for sg in ("letters", "qar")]


@_runner.mark.parametrize("shape,sign", R1S_CASES, ids=["-".join(c) for c in R1S_CASES])
def test_px1_r1s__storefront_header_cart(monkeypatch, shape, sign):
    """R1s: a Storefront-style header cart total "0,00", P(S, A and C, none, sign, S), ask QAR;
    switch on: 145.0 QAR. Base: None. Kills MR1."""
    _set(monkeypatch, SWITCH, ON)
    got = _core(gate_call(page("S", shape, "none", sign, ("S",)), "QAR"))
    assert _same(got, _want(shape, "QAR")), "R1s %s/%s: %r" % (shape, sign, got)


@_runner.mark.parametrize("shape,sign", R1S_CASES, ids=["-".join(c) for c in R1S_CASES])
def test_px1_r1z__zero_inside_container(monkeypatch, shape, sign):
    """R1z: a zero span inside the summary before the price, P(S, A and C, none, sign, Zin), ask
    QAR; switch on: 145.0 QAR. Base: None. Kills MR1z (the zero rule removed)."""
    _set(monkeypatch, SWITCH, ON)
    got = _core(gate_call(page("S", shape, "none", sign, ("Zin",)), "QAR"))
    assert _same(got, _want(shape, "QAR")), "R1z %s/%s: %r" % (shape, sign, got)


R2_CASES = [(lay, ex, s, sg) for lay, ex in (("S", "W"), ("N", "W-in")) for s in ("A", "C")
            for sg in ("letters", "qar")]


@_runner.mark.parametrize("layout,extra,shape,sign", R2_CASES, ids=["-".join(c) for c in R2_CASES])
def test_px1_r2__mini_cart(monkeypatch, layout, extra, shape, sign):
    """R2: a non-zero mini-cart "35,00": in the header, P(S, A and C, none, sign, W), and inside
    the container, P(N, A and C, none, sign, W-in); ask QAR; switch on: 145.0 QAR. Base: 35.0.
    Kills MR1 (W) and MR2 (W-in: the cart-token test removed)."""
    _set(monkeypatch, SWITCH, ON)
    got = _core(gate_call(page(layout, shape, "none", sign, (extra,)), "QAR"))
    assert _same(got, _want(shape, "QAR")), "R2 %s/%s/%s/%s: %r" % (layout, extra, shape, sign, got)


@_runner.mark.parametrize("token", CART_TOKENS + RAIL_TOKENS)
def test_px1_r2t__every_token(monkeypatch, token):
    """R2t: a "35,00" span under each of the 13 cart and rail tokens inside the container before
    the price, P(N, A, none, letters, T(token)); switch on: 145.0 QAR. Base: 35.0. Kills MR2t
    (any one token dropped from its set)."""
    _set(monkeypatch, SWITCH, ON)
    got = _core(gate_call(page("N", "A", "none", "letters", ("T:" + token,)), "QAR"))
    assert _same(got, _want("A", "QAR")), "R2t %s: %r" % (token, got)


R3_CASES = [(s, sg, a) for s in ("A", "C") for sg in ("letters", "qar") for a in ("QAR", "BHD")]


@_runner.mark.parametrize("shape,sign,ask", R3_CASES, ids=["-".join(c) for c in R3_CASES])
def test_px1_r3__rail_outside_container(monkeypatch, shape, sign, ask):
    """R3: M3, the product's price in no Woo span (a page builder) and the related rail after the
    summary, P(S, A and C, none, sign, PB), ask QAR and BHD; switch on: None. Base: the rail's
    99.0 QAR / 10.23 BHD, a wrong price. Kills MR3a (a heading whose container holds no
    candidate falls back to base's loop)."""
    _set(monkeypatch, SWITCH, ON)
    got = _core(gate_call(page("S", shape, "none", sign, ("PB",)), ask))
    assert got is None, "R3 %s/%s/%s: %r" % (shape, sign, ask, got)


R3N_CASES = [(s, a) for s in ("A", "C") for a in ("QAR", "BHD")]


@_runner.mark.parametrize("shape,ask", R3N_CASES, ids=["-".join(c) for c in R3N_CASES])
def test_px1_r3n__rail_in_larger_container(monkeypatch, shape, ask):
    """R3n: M3 with the rail inside a larger container, P(N, A and C, none, letters, PB), ask QAR
    and BHD; switch on: None. Base: 99.0 QAR / 10.23 BHD. Kills MR3 (the rail-token test
    removed)."""
    _set(monkeypatch, SWITCH, ON)
    got = _core(gate_call(page("N", shape, "none", "letters", ("PB",)), ask))
    assert got is None, "R3n %s/%s: %r" % (shape, ask, got)


@_runner.mark.parametrize("state", ("off", "on"))
def test_px1_l14b__unlisted_header_widget(monkeypatch, state):
    """L14b (the reviewer's pin): a zero header total and an unlisted header product menu,
    P(S, A, none, letters, Z, MP), ask QAR. Off: None (green at base); on: 145.0 QAR (RED: base
    None). Kills MC (the container rule removed: Z is skipped as a zero, then MP's 35.0 is
    read)."""
    _set(monkeypatch, SWITCH, ON if state == "on" else None)
    got = _core(gate_call(page("S", "A", "none", "letters", ("Z", "MP")), "QAR"))
    want = _want("A", "QAR") if state == "on" else None
    assert _same(got, want), "L14b %s: %r" % (state, got)


def test_px1_r4__switch_reader(monkeypatch):
    """R4: price_service.woo_span_guard_enabled, read per call, house idiom: False when unset and
    for "", "0", "false", "no", "off", "maybe"; True for "true", "1", "yes", "on", " TRUE "; two
    calls around a flip give both answers. Base: the name is missing. Kills MR4 (the reader
    cached at import, or default True)."""
    reader = getattr(ps, "woo_span_guard_enabled", None)
    assert callable(reader), "price_service.woo_span_guard_enabled is missing"
    for value in OFF_SPELLINGS + ("maybe",):
        _set(monkeypatch, SWITCH, value)
        assert reader() is False, "R4 off spelling %r" % (value,)
    for value in ON_SPELLINGS:
        _set(monkeypatch, SWITCH, value)
        assert reader() is True, "R4 on spelling %r" % (value,)
    _set(monkeypatch, SWITCH, None)
    first = reader()
    _set(monkeypatch, SWITCH, ON)
    second = reader()
    assert (first, second) == (False, True), "R4 flip: %r" % ((first, second),)


# -- R5: the 14 step words, one case per word ---------------------------------------------------

def _need_step_out():
    params = inspect.signature(ps.extract_price_from_html).parameters
    assert "step_out" in params, "extract_price_from_html has no step_out parameter"


def _words(html, ask="QAR", name=None, **kw):
    """One reader call with a fresh step_out list: (result, words)."""
    out = []
    res = ps.extract_price_from_html(html, rr.pdp_product_name(html) if name is None else name, ask, HOST,
                                     kw.pop("url", URL), step_out=out, **kw)
    return res, out


#: R5 case 4: an invented microdata-only page (a Product itemscope holding an Offer).
MICRODATA_PAGE = ('<!DOCTYPE html><html><head><title>%s</title></head><body><div itemscope itemtype="Product">'
                  '<h1 itemprop="name">%s</h1><div itemprop="offers" itemscope itemtype="Offer">'
                  '<meta itemprop="price" content="145.00"><meta itemprop="priceCurrency" content="QAR"></div>'
                  '</div></body></html>' % (TITLE, NAME))
#: R5 case 5: an invented page whose only price is a flight-stream adjacency of 145 and QAR.
RSC_PAGE = ('<!DOCTYPE html><html><head><title>%s</title></head><body><main><h1>%s</h1>'
            '<script>self.__next_f.push([1,"{\\"price\\":145,\\"currency\\":\\"QAR\\"}"])</script>'
            '</main></body></html>' % (TITLE, NAME))
#: R5 case 7: as tests/test_inc_m1c_r_twin_guards.py builds its page, with invented words: the
#: titles name the men's bottle, the JSON-LD row is the women's (W), another price stands first.
TWIN_QUERY = "Example Oud Pour Homme EDT"
TWIN_PAGE = ('<html><head><title>Example Oud for Men EDT 90ml | Shop A</title>'
             '<meta property="og:title" content="Example Oud Pour Homme EDT 90ml">'
             '<script type="application/ld+json">%s</script></head><body><div class="bundle">%s</div>'
             '<h1>Example Oud Pour Homme EDT 90ml</h1><p class="price">%s</p></body></html>'
             % (json.dumps({"@type": "Product", "name": "Example Oud (W) EDT 90ML",
                            "brand": {"@type": "Brand", "name": "Example"},
                            "offers": {"@type": "Offer", "price": "32.500", "priceCurrency": "BHD"}}),
                _span("27.000", "BHD"), _span("32.500", "BHD")))
#: R5 case 12: the only Woo span reads 1450,00 and is written as a unit price (" / 1 l"), and the
#: text 145,00 with the letters sign stands beside it: a 10x per-unit decoy.
CROSS_BLOCK = ('<p class="price">%s / 1 l</p><p class="unit-note">145,00&nbsp;%s</p>'
               % (_span("1450,00", LETTERS), LETTERS))
#: R5 case 14: eight spans reading 0,00 inside the summary, then the product's span.
CAP_BLOCK = ('<p class="zero-note">%s</p><p class="price">%s</p>'
             % (_span("0,00", LETTERS) * 8, _span("145,00", LETTERS)))
#: R5 case 11: a span that gives no number.
UNPARSED_BLOCK = '<p class="price">%s</p>' % _span("abc", LETTERS)
OTHER_NAME = "Sample Cedar Eau de Toilette 50ml"


def _r5_calls(word, monkeypatch):
    """The calls of R5's case for one word: a list of (label, result, words)."""
    calls = []

    def run(label, html, **kw):
        res, out = _words(html, **kw)
        calls.append((label, res, out))

    if word == "woo_span":
        for shape in SHAPE_ORDER:
            for mix in ("none", "ld_only"):
                run("%s/%s" % (shape, mix), page("S", shape, mix, "letters"))
    elif word == "og_meta":
        for shape in SHAPE_ORDER:
            for mix in ("meta_only", "both"):
                run("%s/%s" % (shape, mix), page("S", shape, mix, "letters"))
    elif word == "jsonld":
        run("bare title", page("S", "A", "ld_only", "letters", title=NAME))
    elif word == "microdata":
        run("first", MICRODATA_PAGE)
        _set(monkeypatch, JSONLD_FIRST, OFF_WORD)
        run("legacy", MICRODATA_PAGE)
    elif word == "rsc_flight":
        _set(monkeypatch, RSC, ON)
        run("flight", RSC_PAGE)
    elif word == "not_a_pdp":
        _set(monkeypatch, NOT_A_PDP, ON)
        run("offsite", page("S", "A", "none", "letters"), final_url="https://shop-b.test/")
    elif word == "twin_refused":
        _set(monkeypatch, TWIN, ON)
        run("twin", TWIN_PAGE, ask="BHD", name=TWIN_QUERY, url="https://shop-a.test/product/item-1",
            category="fragrances")
    elif word == "identity":
        run("other product", page("S", "A", "none", "letters"), name=OTHER_NAME)
    elif word == "no_price_span":
        for state in (None, ON):
            _set(monkeypatch, SWITCH, state)
            run("no span %s" % state, page("S", "A", "none", "letters", ("PB", "NR")))
        _set(monkeypatch, SWITCH, ON)
        run("R3 page on", page("S", "A", "none", "letters", ("PB",)))
    elif word == "zero_first_span":
        _set(monkeypatch, SWITCH, None)
        run("R1 page off", page("S", "A", "none", "letters", ("Z",)))
        _set(monkeypatch, SWITCH, ON)
        run("zero only on", page("S", "A", "none", "letters", ("Zin", "PB")))
    elif word == "span_unparsed":
        for state in (None, ON):
            _set(monkeypatch, SWITCH, state)
            run("abc %s" % state, page("S", "A", "none", "letters", price_block=UNPARSED_BLOCK))
    elif word == "cross_check":
        run("decoy", page("S", "A", "none", "letters", ("NR",), price_block=CROSS_BLOCK))
    elif word == "currency_unknown":
        run("U+FDFC", page("S", "A", "none", "fdfc"))
    elif word == "span_cap":
        _set(monkeypatch, SWITCH, ON)
        run("bound", page("S", "A", "none", "letters", price_block=CAP_BLOCK))
    return calls


STEP_WORDS = ("not_a_pdp", "twin_refused", "identity", "no_price_span", "zero_first_span", "span_unparsed",
              "span_cap", "cross_check", "currency_unknown", "jsonld", "microdata", "og_meta", "woo_span",
              "rsc_flight")
_PRICED_WORDS = ("jsonld", "microdata", "og_meta", "woo_span", "rsc_flight")


@_runner.mark.parametrize("word", STEP_WORDS)
def test_px1_r5__step_words(monkeypatch, word):
    """R5: step_out is a parameter of extract_price_from_html (inspect, asserted), then each of
    the 14 words is produced by its case (spec 5.2, cases 1-14), with exactly one word per call.
    Base: the parameter is missing. Kills MR5a (a second word appended at _finish), MR5b (no
    word on a success), MR5c (zero_first_span and no_price_span swapped), MR5d (two exits'
    words swapped)."""
    _need_step_out()
    calls = _r5_calls(word, monkeypatch)
    assert calls, "R5 %s: no call" % word
    for label, res, out in calls:
        assert len(out) == 1, "R5 %s (%s): %d words" % (word, label, len(out))
        assert out[0] == word, "R5 %s (%s): got %r" % (word, label, out[0])
        if word in _PRICED_WORDS:
            assert isinstance(res, dict), "R5 %s (%s): no price" % (word, label)
        else:
            assert res is None, "R5 %s (%s): a price" % (word, label)


def _r6_pages():
    """Every page of R1-R3n and L14b with its ask, and the 28 cells (letters, ask QAR)."""
    pages = [("cell %s/%s" % (s, m), page("S", s, m, "letters"), "QAR") for s in SHAPE_ORDER for m in MIXES]
    pages += [("R1 %s" % "/".join(c), page("S", c[0], c[1], c[2], ("Z",)), c[3]) for c in R1_CASES]
    pages += [("R1s %s/%s" % c, page("S", c[0], "none", c[1], ("S",)), "QAR") for c in R1S_CASES]
    pages += [("R1z %s/%s" % c, page("S", c[0], "none", c[1], ("Zin",)), "QAR") for c in R1S_CASES]
    pages += [("R2 %s" % "/".join(c), page(c[0], c[2], "none", c[3], (c[1],)), "QAR") for c in R2_CASES]
    pages += [("R2t %s" % t, page("N", "A", "none", "letters", ("T:" + t,)), "QAR")
              for t in CART_TOKENS + RAIL_TOKENS]
    pages += [("R3 %s" % "/".join(c), page("S", c[0], "none", c[1], ("PB",)), c[2]) for c in R3_CASES]
    pages += [("R3n %s/%s" % c, page("N", c[0], "none", "letters", ("PB",)), c[1]) for c in R3N_CASES]
    pages.append(("L14b", page("S", "A", "none", "letters", ("Z", "MP")), "QAR"))
    return pages


def test_px1_r6__step_out_inert(monkeypatch):
    """R6: step_out is inert. The same signature check; then, with the switch off, over the 28
    cells and every page of R1-R3n and L14b, the result with step_out=[] equals the result
    without it, and step_out None, a tuple or a dict is ignored (no error, the same result).
    Base: the parameter is missing. Kills MR6 (the cascade reads step_out to decide)."""
    _need_step_out()
    _set(monkeypatch, SWITCH, None)
    for label, html, ask in _r6_pages():
        plain = gate_call(html, ask)
        for probe in ([], None, (), {}):
            got = gate_call(html, ask, step_out=probe)
            assert got == plain, "R6 %s: step_out=%s changes the result" % (label, type(probe).__name__)


# ---------------------------------------------------------------------------
# CONTROL rows (spec 5.4 and appendix A)
# ---------------------------------------------------------------------------

#: K001-K112: the source's 28 cells x (letters / QAR text) x (ask QAR / BHD), in appendix A's order.
K_CASES = []
for _shape in SHAPE_ORDER:
    for _mix in MIXES:
        for _sign, _ask in (("letters", "QAR"), ("letters", "BHD"), ("qar", "QAR"), ("qar", "BHD")):
            K_CASES.append(("K%03d" % (len(K_CASES) + 1), _shape, _mix, _sign, _ask))


@_runner.mark.parametrize("kid,shape,mix,sign,ask", K_CASES, ids=[c[0] for c in K_CASES])
def test_px1_k__source_shapes(monkeypatch, kid, shape, mix, sign, ask):
    """K001-K112: the source's 112 passing shapes, layout S, through gate_call, with the switch
    off and on: amount, currency and source_method as appendix A lists them. Green at base,
    where the switch name does nothing. Kills MK1 (the guard skips the first non-<del>
    candidate whatever it reads) and MK2 (the guard treats an <ins> ancestor as a cart)."""
    html = page("S", shape, mix, sign)
    want = _want(shape, ask)
    for state in (None, ON):
        _set(monkeypatch, SWITCH, state)
        got = _core(gate_call(html, ask))
        assert _same(got, want), "%s switch %r: %r" % (kid, state, got)


QAR_PRICE = (145.0, "QAR", "page_scrape")
CART_PRICE = (35.0, "QAR", "page_scrape")
RAIL_QAR = (99.0, "QAR", "page_scrape")
RAIL_BHD = (10.23, "BHD", "converted_usd")

#: C2: M2's seven riyal spellings (the spec's list, as HTML character references).
C2_SPELLINGS = (
    ("riyal", "&#x631;&#x64a;&#x627;&#x644;"),
    ("riyal_qatari", "&#x631;&#x64a;&#x627;&#x644; &#x642;&#x637;&#x631;&#x64a;"),
    ("u_fdfc", "&#xfdfc;"),
    ("ra_dot_space_qaf", "&#x631;. &#x642;"),
    ("ra_stop_qaf", "&#x631;&#x6d4;&#x642;"),
    ("qaf_dot_ra", "&#x642;.&#x631;"),
    ("qr_dot", "QR."),
)


def _with_sign(sign_html):
    """A sign key for page(): the spelling registered under its own name."""
    key = "c2:" + sign_html
    SIGNS.setdefault(key, sign_html)
    return key


def _c8_pages():
    return [
        ("H0 Z", page("H0", "A", "none", "letters", ("Z",)), "QAR", None),
        ("H0 W", page("H0", "A", "none", "letters", ("W",)), "QAR", CART_PRICE),
        ("H0 PB QAR", page("H0", "A", "none", "letters", ("PB",)), "QAR", RAIL_QAR),
        ("H0 PB BHD", page("H0", "A", "none", "letters", ("PB",)), "BHD", RAIL_BHD),
        ("product_title_bar Z", page("S", "A", "none", "letters", ("Z",),
                                     heading_class="product_title_bar entry-title"), "QAR", None),
    ]


def _c1_group(group):
    """C1: [(label, html, ask, base value)] of one group, every value read from base's code."""
    if group == "r1":
        return [("/".join(c), page("S", c[0], c[1], c[2], ("Z",)), c[3], None) for c in R1_CASES]
    if group == "r1s":
        return [("%s/%s" % c, page("S", c[0], "none", c[1], ("S",)), "QAR", None) for c in R1S_CASES]
    if group == "r1z":
        return [("%s/%s" % c, page("S", c[0], "none", c[1], ("Zin",)), "QAR", None) for c in R1S_CASES]
    if group == "r2":
        return [("/".join(c), page(c[0], c[2], "none", c[3], (c[1],)), "QAR", CART_PRICE) for c in R2_CASES]
    if group == "r2t":
        return [(t, page("N", "A", "none", "letters", ("T:" + t,)), "QAR", CART_PRICE)
                for t in CART_TOKENS + RAIL_TOKENS]
    if group == "r3":
        return [("/".join(c), page("S", c[0], "none", c[1], ("PB",)), c[2], RAIL_QAR if c[2] == "QAR" else RAIL_BHD)
                for c in R3_CASES]
    if group == "r3n":
        return [("%s/%s" % c, page("N", c[0], "none", "letters", ("PB",)), c[1],
                 RAIL_QAR if c[1] == "QAR" else RAIL_BHD) for c in R3N_CASES]
    if group == "l14a":
        return [("l14a", page("S", "A", "none", "letters", ("Z", "PB", "RV")), "QAR", None)]
    if group == "l14b":
        return [("l14b", page("S", "A", "none", "letters", ("Z", "MP")), "QAR", None)]
    if group == "c2":
        return [("%s/%s/%s" % (name, shape, ask), page("S", shape, "none", _with_sign(html)), ask, None)
                for name, html in C2_SPELLINGS for shape in ("A", "C") for ask in ("QAR", "BHD")]
    if group == "c3":
        return [("form.cart", page("S", "A", "none", "letters", ("F-form",)), "QAR", QAR_PRICE),
                ("cartier-note", page("S", "A", "none", "letters", ("F-note",)), "QAR", QAR_PRICE),
                ("body classes", page("S", "A", "none", "letters", ("BC",)), "QAR", QAR_PRICE)]
    return _c8_pages()


C1_GROUPS = ("r1", "r1s", "r1z", "r2", "r2t", "r3", "r3n", "l14a", "l14b", "c2", "c3", "c8")


@_runner.mark.parametrize("group", C1_GROUPS)
def test_px1_c1__switch_off_identity(monkeypatch, group):
    """C1: switch-off identity over every page of R1, R1s, R1z, R2, R2t, R3, R3n, L14a, L14b, C2
    (no evidence), C3 and C8: with the switch unset and with "", "0", "false", "no" and "off"
    the result is exactly the unset one, and its amount, currency and source_method are base's
    (None for R1, R1s, R1z, L14a, L14b, C2 and the no-heading zero pages; the 35.0 dict for R2,
    R2t and H0 W; the 99.0 / 10.23 dict for R3, R3n and H0 PB; 145.0 for C3). Kills MC1 (the
    switch read as on by default)."""
    for label, html, ask, value in _c1_group(group):
        results = []
        for spelling in OFF_SPELLINGS:
            _set(monkeypatch, SWITCH, spelling)
            results.append(gate_call(html, ask))
        got = _core(results[0])
        assert _same(got, value), "C1 %s %s: %r" % (group, label, got)
        assert all(r == results[0] for r in results[1:]), "C1 %s %s: an off spelling differs" % (group, label)


C2_CASES = [(name, shape) for name, _html in C2_SPELLINGS for shape in ("A", "C")]


@_runner.mark.parametrize("spelling,shape", C2_CASES, ids=["-".join(c) for c in C2_CASES])
def test_px1_c2__m2_untouched(monkeypatch, spelling, shape):
    """C2: M2 is untouched. A riyal spelling the table does not hold, on A and C, mix none, ask
    QAR and BHD, switch off and on: None. With a JSON-LD priceCurrency QAR, or with a
    product:price:currency meta alone: the shape's amount (QAR; BHD converted). Kills MC2 (a
    guard that maps a riyal word to QAR)."""
    sign = _with_sign(dict(C2_SPELLINGS)[spelling])
    for state in (None, ON):
        _set(monkeypatch, SWITCH, state)
        for ask in ("QAR", "BHD"):
            got = _core(gate_call(page("S", shape, "none", sign), ask))
            assert got is None, "C2 %s/%s/%s switch %r, no evidence: %r" % (spelling, shape, ask, state, got)
            for evidence in ("ld", "meta"):
                got = _core(gate_call(page("S", shape, "none", sign, evidence=evidence), ask))
                assert _same(got, _want(shape, ask)), "C2 %s/%s/%s switch %r, %s: %r" % (
                    spelling, shape, ask, state, evidence, got)


C3_CASES = (("form_cart", ("F-form",)), ("cartier_note", ("F-note",)), ("body_classes", ("BC",)))


@_runner.mark.parametrize("case,extras", C3_CASES, ids=[c[0] for c in C3_CASES])
def test_px1_c3__exact_tokens(monkeypatch, case, extras):
    """C3: exact tokens and the walk's end. The product's price inside form.cart, or inside
    div.cartier-note (both inside the summary), P(S, A, none, letters, F); body classes equal to
    listed tokens, P(S, A, none, letters, BC); switch on: 145.0 QAR. Kills MC3 (substring
    matching of tokens) and MB (the token walk runs past the container to <body> and <html>)."""
    _set(monkeypatch, SWITCH, ON)
    got = _core(gate_call(page("S", "A", "none", "letters", extras), "QAR"))
    assert _same(got, QAR_PRICE), "C3 %s: %r" % (case, got)


C8_IDS = ("h0_z", "h0_w", "h0_pb_qar", "h0_pb_bhd", "product_title_bar_z")


@_runner.mark.parametrize("index", range(len(C8_IDS)), ids=C8_IDS)
def test_px1_c8__no_heading(monkeypatch, index):
    """C8: no heading, today's result. P(H0, A, none, letters, Z): None; P(H0, A, none, letters,
    W): the 35.0 dict; P(H0, A, none, letters, PB) with the rail, ask QAR and BHD: the 99.0 or
    10.23 dict (M3's wrong row where no heading is found, L3b); P(S, A, none, letters, Z) whose
    heading's class is "product_title_bar": None; switch on. Kills MNH (the guard applied
    without a heading) and MH (the heading found by a substring of its class)."""
    label, html, ask, value = _c8_pages()[index]
    _set(monkeypatch, SWITCH, ON)
    got = _core(gate_call(html, ask))
    assert _same(got, value), "C8 %s: %r" % (label, got)


@_runner.mark.parametrize("state", ("off", "on"))
def test_px1_l14a__unlisted_rail(monkeypatch, state):
    """L14a (the reviewer's pin): a zero header total, the price in a page builder, and an
    unlisted recently-viewed rail after the summary, P(S, A, none, letters, Z, PB, RV), ask QAR;
    switch off and on: None. Kills MC (the container rule removed: Z is skipped as a zero, then
    RV's 99.0 is read) and MCp (the container taken one level up: div.product holds RV)."""
    _set(monkeypatch, SWITCH, ON if state == "on" else None)
    got = _core(gate_call(page("S", "A", "none", "letters", ("Z", "PB", "RV")), "QAR"))
    assert got is None, "L14a %s: %r" % (state, got)
