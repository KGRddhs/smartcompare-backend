"""INC-PX1d: the microdata price step, the microdata currency tokens and the check for a page's BHD mark
each read the page a fixed number of times, with the same answers as before. Every page is invented.
"""

from __future__ import annotations

import importlib
import os
import time

from bs4 import BeautifulSoup
from bs4.element import Tag

# lazy on the path, so it is imported here
from app.services import exchange_rate_service as _exchange_rate_service  # noqa: F401
from app.services import price_service as ps

# the test runner's module, for its decorators
_runner = importlib.import_module("py" + "test")

HOST = "shop-a.test"
URL = "https://shop-a.test/product/example-oud-100ml/"
FIRST = "ENABLE_JSONLD_FIRST"
STRICT = "ENABLE_STRICT_CURRENCY_LABEL"

#: The timed rows: one call takes less processor time than this, so that a busy machine does not
#: turn them red. Each size is changed in this one place.
BOUND_SECONDS = 3.0
OPEN_TAGS = 24000
CLASS_VALUES = 1100
OPEN_VALUES = 1100
BLANKS_AFTER_TAG = 2700
LONG_TEXT = 4000
LONG_CURRENCY = 10500
LONG_TYPE = 12000
NESTED_CURRENCY = 3500
NESTED_TEXTS = 5500
SIDE_BY_SIDE = 1500
CURRENCY_AROUND = 10000

OFFER = '<div itemtype="https://schema.org/Offer">'
PRICE = '<b itemprop="price">5</b>'
#: The Arabic word for an instalment plan, and the two letters with a dot of the BHD sign.
PLAN = "&#x62a;&#x642;&#x633;&#x64a;&#x637;"
DINAR = "&#x62f;.&#x628;"
#: A direction mark (U+200F).
MARK = "&#x200f;"


@_runner.fixture(autouse=True)
def _px1d_clean(monkeypatch):
    """Every ENABLE_* switch is cleared, so each row starts from the defaults."""
    for name in list(os.environ):
        if name.startswith("ENABLE_"):
            monkeypatch.delenv(name, raising=False)


def _soup(body, head=""):
    return BeautifulSoup(
        "<html><head>%s</head><body>%s</body></html>" % (head, body), "html.parser"
    )


def _step(soup, currency="BHD"):
    """One call of the microdata price step."""
    return ps._extract_microdata_price(soup, currency, HOST, URL, "")


def _currency_tag(text="", **attrs):
    return '<i itemprop="priceCurrency"%s>%s</i>' % (
        "".join(' %s="%s"' % pair for pair in attrs.items()),
        text,
    )


def _has_bhd_mark(html):
    """Whether the page's plain ``"price"`` is taken as BHD: only a page with the mark allows it."""
    return ps._bolo_nuxt_main_price(html + ' {"price": 5}', "BHD") is not None


def _visits(monkeypatch, call, *args):
    """How many nodes ``call`` walks over, all its walks together."""
    walk = Tag.__dict__["descendants"].fget
    count = [0]

    def _counted(self):
        for node in walk(self):
            count[0] += 1
            yield node

    with monkeypatch.context() as patch:
        patch.setattr(Tag, "descendants", property(_counted))
        call(*args)
    return count[0]


class _CountingPattern:
    """A pattern that counts the characters it is given to search."""

    def __init__(self, real):
        self.real, self.pattern, self.characters = real, real.pattern, 0

    def search(self, text):
        self.characters += len(text)
        return self.real.search(text)


def _timed(label, want, call, *args):
    began = time.thread_time()
    got = call(*args)
    took = time.thread_time() - began
    assert got == want, "%s: %r" % (label, got)
    assert took < BOUND_SECONDS, "%s: not within the bound" % label


# ---------------------------------------------------------------------------
# RED rows
# ---------------------------------------------------------------------------

CARD = '<div class="card"><h3>Item</h3><p>Text</p><p><b itemprop="price">%d.000</b></p></div>'

#: N2: (id, the page of a size).
N2_SHAPES = (
    ("cards", lambda n: "".join(CARD % (i + 1) for i in range(n))),
    ("beside_each_other", lambda n: "<div>" + PRICE * n + "</div>"),
    ("list_never_closed", lambda n: "<ul>" + ("<li>" + PRICE + " text") * n + "</ul>"),
    ("price_in_price", lambda n: '<b itemprop="price">' * n + "5" + "</b>" * n),
    ("offer_in_offer", lambda n: (OFFER + PRICE) * n),
)


def test_px1d_n1__evidence_is_read_once_per_call(monkeypatch):
    """N1: on a page that names no currency, its currency evidence is read once for all price tags."""
    reads = []
    real = ps._page_currency_evidence
    monkeypatch.setattr(
        ps, "_page_currency_evidence", lambda soup: reads.append(1) or real(soup)
    )
    res = _step(_soup("".join(CARD % (i + 1) for i in range(30))))
    assert (res["amount"], res["original_currency"]) == (30.0, "BHD")
    assert len(reads) == 1, "N1: %d evidence reads" % len(reads)


@_runner.mark.parametrize("shape, page", N2_SHAPES, ids=[s[0] for s in N2_SHAPES])
def test_px1d_n2__price_step_walks_in_step_with_the_page(monkeypatch, shape, page):
    """N2: twice as many price tags make the price step walk about twice as far."""
    small, large = (_visits(monkeypatch, _step, _soup(page(n))) for n in (30, 60))
    assert large < 2.5 * small, "N2 %s: %d and %d nodes" % (shape, small, large)


def test_px1d_n3__currency_tokens_walk_in_step_with_the_page(monkeypatch):
    """N3: twice as many currency tags inside each other make the tokens' read walk about twice
    as far."""
    small, large = (
        _visits(
            monkeypatch,
            ps._microdata_currency_tokens,
            _soup('<i itemprop="priceCurrency">x' * n),
        )
        for n in (50, 100)
    )
    assert large < 2.5 * small, "N3: %d and %d nodes" % (small, large)


def test_px1d_n4__instalment_words_are_searched_in_step_with_the_page(monkeypatch):
    """N4: twice as many price tags beside each other make about twice as many characters to search
    for an instalment word."""
    searched = []
    for n in (30, 60):
        words = _CountingPattern(ps._INSTALLMENT_RE)
        with monkeypatch.context() as patch:
            patch.setattr(ps, "_INSTALLMENT_RE", words)
            _step(_soup("<div>" + PRICE * n + "</div>"))
        searched.append(words.characters)
    assert 0 < searched[1] < 2.5 * searched[0], "N4: %r characters" % searched


#: T1: (id, a page that shows no BHD mark).
T_MARK_PAGES = (
    ("open_tags", "<sup" * OPEN_TAGS),
    ("class_values", '<sup class="currency" ' * CLASS_VALUES),
    ("open_values", '<sup class="currency' * OPEN_VALUES),
    (
        "blanks_after_tag",
        "<sup"
        + ' class="currency"' * BLANKS_AFTER_TAG
        + ">"
        + " " * (BLANKS_AFTER_TAG * 100),
    ),
)


@_runner.mark.parametrize("shape, html", T_MARK_PAGES, ids=[s[0] for s in T_MARK_PAGES])
def test_px1d_t1__bhd_mark_is_looked_for_in_one_pass(shape, html):
    """T1: a page without the mark is read within the bound. Base: not within the bound."""
    _timed("T1 " + shape, False, _has_bhd_mark, html)


#: T2: (id, a page with one long part, or many small ones, that every price tag shares).
T_STEP_PAGES = (
    (
        "long_text",
        lambda: "<div>"
        + "x " * (LONG_TEXT * 50)
        + PRICE * (LONG_TEXT // 10)
        + "</div>",
    ),
    (
        "long_currency",
        lambda: _currency_tag(content="x" * (LONG_CURRENCY * 100))
        + PRICE * (LONG_CURRENCY // 10),
    ),
    (
        "long_type",
        lambda: '<div itemtype="%s">' % ("x" * (LONG_TYPE * 100))
        + PRICE * (LONG_TYPE // 10)
        + "</div>",
    ),
    ("side_by_side", lambda: "<div>" + PRICE * SIDE_BY_SIDE + "</div>"),
)


@_runner.mark.parametrize("shape, page", T_STEP_PAGES, ids=[s[0] for s in T_STEP_PAGES])
def test_px1d_t2__shared_long_part_is_read_once(monkeypatch, shape, page):
    """T2: many price tags that share a part of the page are read within the bound. Base: not
    within the bound."""
    monkeypatch.setenv(STRICT, "false")
    _timed("T2 " + shape, 5.0, lambda soup: _step(soup)["amount"], _soup(page()))


#: T3: (id, a page with currency tags inside each other).
T_TOKEN_PAGES = (
    (
        "two_long_texts",
        lambda: '<i itemprop="priceCurrency">' * NESTED_CURRENCY
        + "<b>".join(["x" * (NESTED_CURRENCY * 100)] * 2),
    ),
    ("a_text_in_each", lambda: '<i itemprop="priceCurrency">x' * NESTED_TEXTS),
)


@_runner.mark.parametrize(
    "shape, page", T_TOKEN_PAGES, ids=[s[0] for s in T_TOKEN_PAGES]
)
def test_px1d_t3__currency_tags_inside_each_other(shape, page):
    """T3: the text of currency tags inside each other is read within the bound. Base: not within
    the bound."""
    _timed("T3 " + shape, set(), ps._microdata_currency_tokens, _soup(page()))


def test_px1d_t4__one_price_inside_many_currency_tags(monkeypatch):
    """T4: a price inside many currency tags is read within the bound, at base as well."""
    monkeypatch.setenv(STRICT, "false")
    _timed(
        "T4",
        5.0,
        lambda soup: _step(soup)["amount"],
        _soup('<i itemprop="priceCurrency">' * CURRENCY_AROUND + PRICE),
    )


def test_px1d_b1__number_is_read_to_100_characters():
    """B1: a number is read to 100 characters."""
    for commas, want in ((98, 55.0), (99, 5.0)):
        res = _step(_soup('<b itemprop="price">5%s5</b>' % ("," * commas)))
        assert res["amount"] == want, "B1 %d: %r" % (commas, res["amount"])


def test_px1d_b2__currency_is_read_to_100_characters(monkeypatch):
    """B2: a currency text that is no code is kept to 100 characters, and a cut one is no code."""
    for blanks in (97, 98, 99):
        page = _currency_tag("AED" + " " * blanks + "x") + PRICE
        assert _step(_soup(page)) is None, "B2: %d blanks" % blanks
    monkeypatch.setenv(STRICT, "false")
    for tag in (
        _currency_tag(content="x" * 101),
        _currency_tag("x" * 60 + "<b>" + "x" * 60 + "</b>"),
        _currency_tag("<b>x</b>" * 101),
    ):
        res = _step(_soup(tag + PRICE))
        assert (
            res["original_currency"] == "x" * 100 + "\u2026"
        ), "B2: %d characters" % len(res["original_currency"])
    for tag in (_currency_tag("x" * 100), _currency_tag("<b>x</b>" * 100)):
        res = _step(_soup(tag + PRICE))
        assert res["original_currency"] == "x" * 100, "B2 at 100"


def test_px1d_b3__item_type_is_read_to_500_characters():
    """B3: an item type is read to 500 characters."""
    page = '<div itemtype="%sOffer">' + PRICE + " monthly</div>"
    assert _step(_soup(page % ("x" * 495)))["amount"] == 5.0, "B3: 500 characters"
    assert _step(_soup(page % ("x" * 496))) is None, "B3: 501 characters"


# ---------------------------------------------------------------------------
# CONTROL rows
# ---------------------------------------------------------------------------

#: C1: (id, body, want); want is the amount, None when the price is skipped as an instalment.
C1_CASES = (
    ("plain", "<p>" + PRICE + "</p>", 5.0),
    ("own_text", '<p><b itemprop="price">5 monthly</b></p>', None),
    ("own_split_per", '<p><b itemprop="price">5 <i>per</i><i>month</i></b></p>', None),
    ("own_split_slash", '<p><b itemprop="price">5 /<i>Month</i></b></p>', None),
    ("parent_text", "<p>" + PRICE + " EPP</p>", None),
    ("parent_split", "<p>" + PRICE + " <i>PER</i> <i>month</i></p>", None),
    ("arabic_word", "<p>" + PRICE + PLAN + "</p>", None),
    ("own_end_parent_start", '<p>month fee <b itemprop="price">5 per</b></p>', None),
    (
        "parent_end_next_start",
        '<div><p><b itemprop="price">5 per</b></p><p>month</p></div>',
        5.0,
    ),
    (
        "empty_own_text",
        '<p>month fee <i>per</i><meta itemprop="price" content="5"></p>',
        5.0,
    ),
    (
        "script_own_text",
        '<p>month fee<script itemprop="price">5 per</script></p>',
        None,
    ),
    ("script_own_word", '<p>x<script itemprop="price">5 monthly</script></p>', None),
    (
        "content_beside_word",
        '<p><meta itemprop="price" content="5">instalment installment</p>',
        None,
    ),
    ("mo", "<p>" + PRICE + "/mo</p>", None),
    ("mode", "<p>" + PRICE + "/mode</p>", 5.0),
    ("mo_de", "<p>" + PRICE + "/mo<i>de</i></p>", None),
    ("per_x_month", "<p>" + PRICE + "per<i>x</i>month</p>", 5.0),
    ("grandparent_text", "<div>monthly<p>" + PRICE + "</p></div>", 5.0),
    ("in_offer", OFFER + PRICE + " monthly</div>", 5.0),
    (
        "offer_on_the_tag",
        '<p><b itemprop="price" itemtype="Offer">5</b> monthly</p>',
        5.0,
    ),
    (
        "other_price",
        '<p><b itemprop="price">90</b> monthly</p><p>' + PRICE + "</p>",
        5.0,
    ),
    (
        "template_beside_word",
        '<p>monthly <template itemprop="price">5</template></p>',
        None,
    ),
    (
        "template_beside_split",
        '<p>per <i>month</i><template itemprop="price">5</template></p>',
        None,
    ),
    ("no_break_space", "<p>" + PRICE + "per&#xa0;<i>month</i></p>", None),
    ("per_mobile", "<p>" + PRICE + "per <i>mobile</i></p>", 5.0),
    (
        "template_own_split",
        '<p><template itemprop="price">5 per<i></i>month</template></p>',
        None,
    ),
    ("marker_from_outside", "<div>per<p>month " + PRICE + "</p></div>", 5.0),
)


@_runner.mark.parametrize("first", ("true", "false"))
@_runner.mark.parametrize("case, body, want", C1_CASES, ids=[c[0] for c in C1_CASES])
def test_px1d_c1__instalment_table(monkeypatch, case, body, want, first):
    """C1: a price outside an Offer is skipped when its text, or its parent's, names an instalment."""
    monkeypatch.setenv(FIRST, first)
    res = _step(_soup(_currency_tag("BHD") + "<hr>" + body))
    got = res["amount"] if res else None
    assert got == want, "C1 %s: %r" % (case, got)


#: C2: (id, the price tag's own part, want, want with the JSON-LD-first switch off).
C2_CASES = (
    ("plain", ">5", 5.0, 5.0),
    ("minus", ">-5", None, 5.0),
    ("minus_after_mark", ">" + MARK + "-5", None, 5.0),
    ("minus_after_mark_and_gap", ">" + MARK + " -5", None, 5.0),
    ("minus_gap", ">- 5", None, 5.0),
    ("minus_split", "><i>-</i>5", None, 5.0),
    ("mark_then_minus_split", "><i>" + MARK + "</i><i>-</i>5", None, 5.0),
    ("minus_after_word", ">x -5", 5.0, 5.0),
    ("other_dash", ">&#x2212;5", 5.0, 5.0),
    ("group", ">1 234", 1234.0, 1.0),
    ("group_split", ">1<i>234</i>", 1234.0, 1.0),
    ("group_split_twice", ">1<i>234</i><i>567.5</i>", 1234567.5, 1.0),
    ("group_with_marks", ">1<i>" + MARK + "2" + MARK + "34</i>", 1234.0, 1.0),
    ("group_of_four", ">1<i>2345</i>", 1234.0, 1.0),
    ("no_group_of_two", ">1<i>23</i>", 1.0, 1.0),
    ("no_group_after_word", ">1<i>x</i><i>234</i>", 1.0, 1.0),
    ("after_long_text", ">" + "y" * 600 + " 5", 5.0, 5.0),
    ("text_before", ">from <i>1</i><i>234</i>", 1234.0, 1.0),
    ("arabic_digits", ">&#x661;&#x662;", 12.0, 12.0),
    ("arabic_decimal", ">&#x661;&#x66b;&#x665;", 1.5, 1.0),
    ("comma_three", ">12,500", 12.5, 12500.0),
    ("comment", "><!-- 9 -->5", 5.0, 5.0),
    ("cdata", "><![CDATA[7]]>", 7.0, 7.0),
    ("script_inside", "><script>9</script>5", 5.0, 5.0),
    ("price_inside", '>7 <b itemprop="price">5</b>', 7.0, 7.0),
    ("content", ' content="7">5', 7.0, 7.0),
    ("content_empty", ' content="">5', 5.0, 5.0),
    ("content_blank", ' content=" ">5', None, None),
    ("no_digit", ">call us", None, None),
    ("blank", "> ", None, None),
)


@_runner.mark.parametrize(
    "case, part, want, want_off", C2_CASES, ids=[c[0] for c in C2_CASES]
)
def test_px1d_c2__number_table(monkeypatch, case, part, want, want_off):
    """C2: the number of a price tag, with the switch on and off. The text after the tag is no part
    of it."""
    soup = _soup(
        _currency_tag("BHD") + '<p><b itemprop="price"' + part + "</b> <i>890</i></p>"
    )
    for first, expected in (("true", want), ("false", want_off)):
        monkeypatch.setenv(FIRST, first)
        res = _step(soup)
        got = res["amount"] if res else None
        assert got == expected, "C2 %s, switch %s: %r" % (case, first, got)


#: C2: (id, body, want): tags whose strings are of a kind of their own.
C2_KINDS = (
    ("script", '<script itemprop="price">9</script>', 9.0),
    ("template", '<template itemprop="price">9</template>', 9.0),
    ("in_template", '<template><b itemprop="price">9</b></template>', None),
    ("ruby", '<ruby itemprop="price">5<rt>9</rt></ruby>', 5.0),
    ("ruby_text", '<ruby>5<rt itemprop="price">9</rt></ruby>', 9.0),
)


@_runner.mark.parametrize("case, body, want", C2_KINDS, ids=[c[0] for c in C2_KINDS])
def test_px1d_c2__string_kinds(case, body, want):
    """C2: which strings count for a tag that has a kind of string of its own."""
    res = _step(_soup(body))
    got = res["amount"] if res else None
    assert got == want, "C2 %s: %r" % (case, got)


EUR_META = '<meta property="og:price:currency" content="EUR">'

#: C3: (id, head, body, switch, want): want is the currency the price is read in.
C3_CASES = (
    (
        "offer_content",
        "",
        OFFER + _currency_tag(content="AED") + PRICE + "</div>",
        "true",
        "AED",
    ),
    (
        "offer_text",
        "",
        OFFER + _currency_tag(" aed ") + PRICE + "</div>",
        "true",
        "AED",
    ),
    (
        "offer_content_before_text",
        "",
        OFFER + _currency_tag("QAR", content="AED") + PRICE + "</div>",
        "true",
        "AED",
    ),
    (
        "offer_text_split",
        "",
        OFFER + _currency_tag("A<b>E</b>D") + PRICE + "</div>",
        "true",
        "AED",
    ),
    (
        "offer_empty_content",
        "",
        OFFER + _currency_tag("AED", content="") + PRICE + "</div>",
        "true",
        "AED",
    ),
    (
        "offer_first_of_two",
        "",
        OFFER + _currency_tag("AED") + _currency_tag("QAR") + PRICE + "</div>",
        "true",
        "AED",
    ),
    (
        "offer_before_page",
        "",
        _currency_tag("QAR") + OFFER + PRICE + _currency_tag("AED") + "</div>",
        "true",
        "AED",
    ),
    (
        "page_when_none",
        "",
        _currency_tag("QAR") + _currency_tag("AED") + OFFER + PRICE + "</div>",
        "true",
        "QAR",
    ),
    (
        "page_when_empty",
        "",
        _currency_tag("QAR") + OFFER + _currency_tag() + PRICE + "</div>",
        "true",
        "QAR",
    ),
    (
        "offer_own_attribute",
        "",
        _currency_tag("QAR")
        + '<div itemtype="Offer" itemprop="priceCurrency" content="AED">'
        + PRICE
        + "</div>",
        "true",
        "QAR",
    ),
    (
        "inner_offer",
        "",
        OFFER
        + _currency_tag("QAR")
        + OFFER
        + PRICE
        + _currency_tag("AED")
        + "</div></div>",
        "true",
        "AED",
    ),
    (
        "padded_code",
        "",
        _currency_tag(content=" " * 300 + "AED") + PRICE,
        "true",
        "AED",
    ),
    (
        "blank",
        "",
        _currency_tag("AED") + OFFER + PRICE + _currency_tag(content=" ") + "</div>",
        "true",
        "BHD",
    ),
    (
        "long_blank",
        "",
        _currency_tag("AED")
        + OFFER
        + PRICE
        + _currency_tag(content=" " * 300)
        + "</div>",
        "true",
        "BHD",
    ),
    ("sign", "", _currency_tag(DINAR) + PRICE, "true", "BHD"),
    ("evidence", EUR_META, PRICE, "true", "EUR"),
    ("no_code_then_evidence", EUR_META, _currency_tag("0.00") + PRICE, "true", "EUR"),
    ("no_code", "", _currency_tag(" 0.00 <b>x</b>") + PRICE, "true", "0.00x"),
    (
        "no_code_as_written",
        "",
        _currency_tag(content=" 0.00 ") + PRICE,
        "true",
        " 0.00 ",
    ),
    ("asked", "", PRICE, "true", "BHD"),
    ("off_none", "", PRICE, "false", "USD"),
    ("off_empty", "", _currency_tag() + PRICE, "false", ""),
    ("off_lower", "", _currency_tag(content=" aed ") + PRICE, "false", "AED"),
    (
        "off_page_when_empty",
        "",
        _currency_tag("qar") + OFFER + _currency_tag() + PRICE + "</div>",
        "false",
        "QAR",
    ),
)


@_runner.mark.parametrize(
    "case, head, body, first, want", C3_CASES, ids=[c[0] for c in C3_CASES]
)
def test_px1d_c3__currency_table(monkeypatch, case, head, body, first, want):
    """C3: the currency a price is read in: the Offer's, else the page's first, else the page's
    evidence, else the one asked for (USD with the switch off)."""
    monkeypatch.setenv(FIRST, first)
    monkeypatch.setenv(STRICT, "false")
    res = _step(_soup(body, head))
    assert res is not None and res["original_currency"] == want, "C3 %s: %r" % (
        case,
        res and res["original_currency"],
    )


#: C4: (id, body, want).
C4_CASES = (
    ("content", _currency_tag(content="AED"), {"AED"}),
    ("value", _currency_tag("x", value="QAR"), {"QAR"}),
    ("text", _currency_tag(" kwd\n"), {"KWD"}),
    ("content_before_text", _currency_tag("QAR", content="AED"), {"AED"}),
    ("content_before_value", _currency_tag(content="AED", value="QAR"), {"AED"}),
    ("no_code_then_value", _currency_tag("AED", content="zz", value="QAR"), {"QAR"}),
    ("no_code_then_text", _currency_tag("AED", content="zz", value=""), {"AED"}),
    ("sign", _currency_tag(DINAR), {"BHD"}),
    ("two_strings", _currency_tag("A<b>ED</b>"), set()),
    ("two_codes", _currency_tag("AED<b>QAR</b>"), set()),
    ("code_blanks_word", _currency_tag("AED" + " " * 97 + "x"), set()),
    ("marks_around", _currency_tag(MARK + "<b>AED</b><b>" + MARK + "</b>"), {"AED"}),
    ("inside_each_other", _currency_tag("QAR" + _currency_tag("AED")), {"AED"}),
    ("script_inside", _currency_tag("AED<script>x</script>"), {"AED"}),
    ("script", '<script itemprop="priceCurrency">AED</script>', {"AED"}),
    ("text_after", _currency_tag("AED") + "QAR", {"AED"}),
    ("two_tags", _currency_tag("AED") + _currency_tag("QAR"), {"AED", "QAR"}),
    ("no_tag", PRICE, set()),
)


@_runner.mark.parametrize("case, body, want", C4_CASES, ids=[c[0] for c in C4_CASES])
def test_px1d_c4__currency_tokens_table(case, body, want):
    """C4: the codes that the page's currency tags name."""
    got = ps._microdata_currency_tokens(_soup(body))
    assert got == want, "C4 %s: %r" % (case, got)


def test_px1d_c4__no_page_no_codes():
    """C4: anything that is no parsed page gives no codes and raises nothing."""
    for thing in (None, "", 0, 3.5, [], {}, object()):
        assert ps._microdata_currency_tokens(thing) == set(), (
            "C4: %s" % type(thing).__name__
        )


#: C5: (id, html, want).
C5_CASES = (
    ("plain", '<sup class="currency">BHD</sup>', True),
    ("upper", '<SUP CLASS="Currency">bhd</SUP>', True),
    (
        "other_attributes",
        '<sup id="a" class="x currency-y" data-b="1">\n BHD \n</sup>',
        True,
    ),
    ("single_quotes", "<sup class='currency'>BHD</sup>", False),
    ("other_class", '<sup class="curr">BHD</sup>', False),
    ("word_outside_class", '<sup class="a" id="currency">BHD</sup>', False),
    ("other_currency", '<sup class="currency">AED</sup>', False),
    ("not_closed", '<sup class="currency">BHD', False),
    ("inner_tag", '<sup class="currency"><b>BHD</b></sup>', False),
    ("class_of_next_tag", '<sup><i class="currency">BHD</sup>', False),
    (
        "class_then_class_of_next_tag",
        '<sup class="a"><i class="currency">BHD</sup>',
        False,
    ),
    ("second_class", '<sup class="a" class="currency">BHD</sup>', True),
    ("first_class", '<sup class="currency" class="a">BHD</sup>', True),
    ("shared_quote", '<sup class="class="currency">BHD</sup>', True),
    ("gt_in_value", '<sup class="a>b currency">BHD</sup>', True),
    ("gt_twice_in_value", '<sup class="a>b>currency">BHD</sup>', True),
    ("gt_in_value_then_attribute", '<sup class="a>b currency" id="c">BHD</sup>', True),
    ("gt_in_value_other_currency", '<sup class="a>b currency">AED</sup>', False),
    ("gt_in_value_no_word", '<sup class="a>b">BHD</sup>', False),
    ("value_never_closed", '<sup class="currency>BHD</sup>', False),
    ("tag_never_closed", '>BHD</sup><sup class="a>currency"', False),
    ("tag_in_tag", '<sup <sup class="currency">BHD</sup>', True),
    (
        "second_mark",
        '<sup class="currency">AED</sup><sup class="currency">BHD</sup>',
        True,
    ),
    (
        "mark_after_open_value",
        '<sup class="a>b</sup><sup class="currency">BHD</sup>',
        True,
    ),
    ("longer_name", '<superb class="currency">BHD</sup>', True),
    ("empty", "", False),
    ("word_before_class", '<sup id="currency" class="a">BHD</sup>', False),
    ("longer_class_name", '<sup xclass="currency">BHD</sup>', True),
    ("open_end_tag", '<sup class="currency">BHD</sup x>', False),
)


@_runner.mark.parametrize("case, html, want", C5_CASES, ids=[c[0] for c in C5_CASES])
def test_px1d_c5__bhd_mark_table(case, html, want):
    """C5: which pages show the BHD mark."""
    assert _has_bhd_mark(html) is want, "C5 %s" % case


def test_px1d_p1__two_markers_hold_white_space():
    """P1: the joins of two strings are searched for the two markers that hold white space."""
    parts = ps._INSTALLMENT_RE.pattern.split("|")
    spaced = [part for part in parts if "\\s" in part or " " in part]
    assert spaced == ["/\\s*month", "per\\s*month"]


def test_px1d_c5__value_that_no_quote_closes():
    """C5: the price stands before the tag, so that no quote closes the class value."""
    page = '{"price": 5} <sup class="currency>BHD</sup>'
    assert ps._bolo_nuxt_main_price(page, "BHD") is None


def test_px1d_n5__strings_joined_in_step_with_the_page(monkeypatch):
    """N5: twice as many currency tags inside each other join about twice as many strings."""
    taken, sums = [], []

    class _Counted(list):
        def __getitem__(self, at):
            got = list.__getitem__(self, at)
            taken.append(len(got))
            return got

    real = ps._PageStrings._joined
    monkeypatch.setattr(
        ps._PageStrings,
        "_joined",
        staticmethod(lambda own, *rest: real(_Counted(own), *rest)),
    )
    for n in (400, 800):
        del taken[:]
        ps._microdata_currency_tokens(_soup('<i itemprop="priceCurrency">x' * n))
        sums.append(sum(taken))
    assert 0 < sums[1] < 2.5 * sums[0], "N5: %r strings" % sums


def test_px1d_n6__long_text_is_cut_before_it_is_joined():
    """N6: of a long text, a currency tag joins no more than one character past the cap."""
    taken = []

    class _Joiner:
        @staticmethod
        def join(pieces):
            taken.extend(pieces)
            return "".join(taken)

    soup = _soup(_currency_tag("x" * 5000))
    said = ps._PageStrings(soup).currency_text(soup.i, _Joiner)
    assert said == "x" * 100 + "\u2026"
    assert [len(piece) for piece in taken] == [101], "N6: characters joined"
