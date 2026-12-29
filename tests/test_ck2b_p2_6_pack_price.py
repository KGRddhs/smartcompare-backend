"""CK2b-P2-6: the mark for a pack that does not say so, in the stored price step.

A shop sells "Ember 24 ML" at exactly twice the price of its 12 ml bottle: that is two
bottles, and neither the title nor the store key says so. With ENABLE_KB_KEY_SERVE on
"apply" or "apply_silent" such a price is not shown, and "dry" counts it. The rule alone has
its rows in tests/test_ck2b_p2_6_key_reading.py. The stand-in store is that of
tests/test_sv0_offer.py.

Houses, perfumes, shops and prices are invented. No network, no database. ASCII, LF.
"""

from __future__ import annotations

import asyncio
import contextvars
import importlib
import logging
import threading

import pytest

from tests import test_sv0_early_read as early
from tests import test_sv0_offer as sv0
from tests.test_sv0_lowest_first import LOWEST_SWITCH
from tests.test_sv0_old_witness import WITNESS_SWITCH
from tests.test_sv0_price_life import LATE, LIFE_SWITCH, OLD

KEY_SWITCH = "ENABLE_KB_KEY_SERVE"
PRICE, UNREAD = "pack_price", "pack_unread"


@pytest.fixture(scope="module")
def _loop():
    """ONE event loop for the file: every loop takes two local ports of the machine, and they
    stay closed for two minutes after it."""
    with asyncio.Runner() as runner:
        yield lambda main: runner.run(main, context=contextvars.copy_context())


@pytest.fixture(autouse=True)
def _env(monkeypatch, _loop):
    import app.main  # noqa: F401  (first, as in tests/test_sv0_offer.py)

    names = {KEY_SWITCH, early.EARLY_SWITCH, early.SIZE_SWITCH, early.STASH_SWITCH}
    names |= {LIFE_SWITCH, LOWEST_SWITCH, WITNESS_SWITCH, "ENABLE_SV0_MARKET_BOUND"}
    for name in sorted({*names, *sv0.CLEARED_ENV}):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(asyncio, "run", _loop)
    yield


SLUG = "testhouse-alpha-ember-nine-edp-100ml"
SHOP_B = {"host": sv0.HOST_B}
LISTED, REDUCED = {"lvs": "list"}, {"lvs": "sale"}
#: the shown bottle, half of it as in a pack, and a true smaller bottle
FULL, HALF, SMALL = (100, 25.0), (50, 12.5), (50, 14.0)
#: every word of the switch: off, and the two that answer by the key
WORDS = ("", "apply", "apply_silent")
#: what the second shop's price of 27.0 is shown as
NEXT_PRICE = sv0._price_f(27.0, sv0.HOST_B, sv0._url(sv0.HOST_B, SLUG))


def _offer(
    store,
    size,
    amount,
    pid=sv0.F_ID,
    host=sv0.HOST_A,
    slug=SLUG,
    path="products",
    **other,
):
    vid = "%s|%s" % (pid, size or "x")
    if vid not in [variant["id"] for variant in store.variants]:
        store.variant(pid, size=size)
    url = sv0._url(host, slug).replace("products", path)
    store.offer(vid, host, url, amount=amount, **other)


def _store(*offers):
    """One product row with these offers: size, price and what else is not as usual."""
    store = sv0.Store()
    store.product(sv0.F_ID, sv0.BRAND_A, sv0.F_NAME)
    for size, amount, *other in offers:
        _offer(store, size, amount, **dict(*other))
    return store


def _step(
    monkeypatch,
    caplog,
    store,
    text=sv0.ASK_A,
    mode="apply",
    client=None,
    now=sv0.NOW,
    **first,
):
    """One comparison: a question for text, and a camera product. first: what the live
    search found for the question."""
    monkeypatch.setenv(KEY_SWITCH, mode)
    return sv0._run(
        monkeypatch,
        caplog,
        sv0._mod(),
        store,
        pd=[sv0._pd(text, **first), sv0._pd(sv0.OTHER)],
        products=[sv0._prod(text), sv0._vision()],
        explicit_pair=(text, sv0.OTHER),
        client=client,
        now=now,
    )


def _ends(out, reason, amount=25.0):
    """The step's word, and the price of the first shop where the word is "served"."""
    if reason == "served":
        sv0._served(out, 0, sv0._price_f(amount))
    else:
        assert (out.r0, out.pd[0]["price"]) == (reason, None), out.lines


def _key_lines(caplog):
    """The lines of the key reading. A fault is a warning, no other line is."""
    mine = [r for r in caplog.records if r.getMessage().startswith("[SV0K]")]
    for record in mine:
        fault = record.getMessage().startswith("[SV0K] reading failed")
        assert record.levelno == (logging.WARNING if fault else logging.INFO), record
    return [record.getMessage() for record in mine]


def _counted(monkeypatch, caplog, store):
    """One comparison on "dry": the price is shown as today, and this is the count's line."""
    client = sv0.FakeClient(store)
    monkeypatch.setattr(sv0._mod(), "_early_client", lambda: client)
    _ends(_step(monkeypatch, caplog, store, mode="dry"), "served")
    for thread in threading.enumerate():
        if thread.name == "sv0-count":
            thread.join(10.0)
    return _key_lines(caplog)[-1]


#: the five shapes: the perfume; what its title and its page address say of the pack; in
#: stock; whether the single bottle has a product row of its own; the step's word. Where
#: another rule refuses the price first, the word is that rule's
SHAPES = (
    ("Ember Nine", " 24 ML", "24-ml", True, False, PRICE),
    ("Ash Noir", "", "24-ml-pack", True, False, "pack_word"),
    ("Ember Nine", "", "24-ml-pack", True, False, "pack_word"),
    ("Ash Noir", "", "24-ml-pack", False, False, "stock"),
    ("Ember Nine", " 24 ML", "24-ml", True, True, PRICE),
    # and one whose title says it
    ("Ash Noir", " 24 ML Pack", "24-ml", True, False, "pack_word"),
)


@pytest.mark.parametrize("name, title, page, in_stock, two_rows, reason", SHAPES)
def test_ck2b_p2_6_p01_the_five_shapes(
    monkeypatch, caplog, name, title, page, in_stock, two_rows, reason
):
    """The second row stands under another spelling of the house, as in the store."""
    key = importlib.import_module("app.services.kb_store_key")
    monkeypatch.setitem(key._HOUSES, "testhousealpha", ("testhousealphabahrain",))
    monkeypatch.setitem(key._HOUSE_OF, "testhousealphabahrain", "testhousealpha")
    words = "Testhouse Alpha %s EDP" % name
    slug = words.lower().replace(" ", "-")
    pid = "fragrances|alpha+testhouse|%s|EDP" % name.lower().replace(" ", "-")
    store = sv0.Store()
    store.product(pid, sv0.BRAND_A, words + title)
    _offer(store, 24, 14.5, pid, slug="%s-%s" % (slug, page), in_stock=in_stock)
    if two_rows:
        pid = pid.replace("alpha+", "alpha+bahrain+")
        store.product(pid, sv0.BRAND_A + " Bahrain", words)
    _offer(store, 12, 7.25, pid, slug=slug + "-12-ml-1")
    _ends(_step(monkeypatch, caplog, store, words + " 24ml"), reason)


#: the shown offer of 100 ml, the other offers, the step's word
BESIDE = (
    ("the half", FULL, [HALF], PRICE),
    ("the quarter", FULL, [(25, 6.25)], PRICE),
    ("the half, sold out", FULL, [(50, 12.5, {"in_stock": False})], PRICE),
    ("an older price", FULL, [SMALL, (50, 12.5, {"days": 20.0})], PRICE),
    ("reduced", (100, 22.0, REDUCED), [(100, 25.0, LISTED), HALF], PRICE),
    ("an unread price", FULL, [(50, 0)], UNREAD),
    ("a true smaller bottle", FULL, [SMALL], "served"),
    ("almost the half", FULL, [(50, 12.501)], "served"),
    ("another shop", FULL, [(50, 12.5, SHOP_B)], "served"),
    ("dirhams", FULL, [(50, 12.5, {"market": "AE", "currency": "AED"})], "served"),
    ("sale beside list", (100, 25.0, REDUCED), [(50, 12.5, LISTED)], "served"),
    ("no smaller size", FULL, [(200, 50.0)], "served"),
    ("a size that does not fit", FULL, [(30, 7.5)], "served"),
    ("a size that nobody knows", FULL, [(None, 12.5)], "served"),
    # what the mark does not see: the step reads the offers of 30 days
    ("last month's price", FULL, [(50, 12.5, {"days": 31.0})], "served"),
)


@pytest.mark.parametrize("case, shown, others, reason", BESIDE)
def test_ck2b_p2_6_p02_the_offers_beside_it(
    monkeypatch, caplog, case, shown, others, reason
):
    out = _step(monkeypatch, caplog, _store(shown, *others))
    _ends(out, reason, shown[1])


def test_ck2b_p2_6_p03_the_next_shop(monkeypatch, caplog):
    """The price of another shop is shown, and each refusal is counted."""
    offers = [FULL, HALF, (100, 27.0, SHOP_B)]
    out = _step(monkeypatch, caplog, _store(*offers))
    sv0._served(out, 0, NEXT_PRICE)
    assert _key_lines(caplog) == ["[SV0K] refused: pack_price"]
    out = _step(monkeypatch, caplog, _store(*offers, (50, 13.5, SHOP_B)))
    _ends(out, PRICE)
    assert _key_lines(caplog) == ["[SV0K] refused: pack_price"] * 2


def test_ck2b_p2_6_p04_a_read_that_is_not_whole(monkeypatch, caplog):
    """In doubt a price stays hidden, also that of a true bottle. The mark has no read
    of its own: one that fails is the read of the offers, and has today's word."""
    two, one = _store(FULL, SMALL), _store(FULL)
    for store, rows, reason in (
        (two, two.offers, "served"),
        (two, two.offers * 251, UNREAD),  # 502 rows: it may be cut
        (two, [*two.offers, {}], UNREAD),  # a broken row
        (one, one.offers * 501, "too_many"),
        (one, [*one.offers, {}], "served"),
    ):
        client = sv0.FakeClient(store, data_override={("kb_offers", 1): rows})
        _ends(_step(monkeypatch, caplog, store, client=client), reason)
    client = sv0.FakeClient(two, raising={("kb_offers", 1): RuntimeError("fake")})
    _ends(_step(monkeypatch, caplog, two, client=client), "read_failed")


READS = ["kb_products"] * 2 + ["kb_variants", "kb_offers", "kb_merchants", "kb_offers"]


@pytest.mark.parametrize("mode, sizes", (("apply", [100, 50]), ("", [100])))
def test_ck2b_p2_6_p05_the_reads(monkeypatch, caplog, mode, sizes):
    """No read more, and only the sizes that fit. Off, the reads are today's."""
    store = _store(FULL, (200, 45.0), SMALL, (30, 9.0), (None, 9.0))
    out = _step(monkeypatch, caplog, store, mode=mode)
    _ends(out, "served")
    assert out.client.tables == READS
    asked = out.client.queries[3]["filters"][0]
    assert asked == ["in_", "variant_id", ["%s|%d" % (sv0.F_ID, n) for n in sizes]]


@pytest.mark.parametrize(
    "half, reason, counts",
    (
        (12.5, PRICE, " pack_price=1 pack_unread=0 "),
        (0, UNREAD, " pack_price=0 pack_unread=1 "),
    ),
)
def test_ck2b_p2_6_p06_off_and_dry(monkeypatch, caplog, half, reason, counts):
    """The pack is shown as today; dry counts it."""
    store = _store(FULL, (50, half))
    _ends(_step(monkeypatch, caplog, store, mode=""), "served")
    assert _key_lines(caplog) == []
    line = _counted(monkeypatch, caplog, store)
    assert line.startswith("[SV0K] r0=served k0=%s " % reason), line
    assert counts in line and " fault=- " in line, line
    assert _key_lines(caplog) == [line]


@pytest.mark.parametrize(
    "others, price", (([], None), ([(100, 27.0, SHOP_B)], NEXT_PRICE))
)
def test_ck2b_p2_6_p07_the_early_read(monkeypatch, caplog, others, price):
    """An early read comes to the same answer, and the step reads nothing."""
    monkeypatch.setenv(KEY_SWITCH, "apply")
    store = _store(FULL, HALF, *others)
    out = early._flow(monkeypatch, caplog, sv0._mod(), store=store)
    assert out.reasons[0] == ("served" if price else PRICE), out.lines
    assert out.pd[0]["price"] == price
    assert out.early and out.step == []


def test_ck2b_p2_6_p08_before_every_other_look_at_the_price(monkeypatch, caplog):
    """The pack stands at the shop whose live price is hidden, which would end the search:
    the next shop is shown all the same. Where that one is refused, the word is its own.
    """
    live = early._hidden(sv0._url(sv0.HOST_A, SLUG), sv0.HOST_A)
    live = {"price": live, "best_price": 30.0, "retailer": sv0.HOST_A}
    store = _store(FULL, HALF, (100, 27.0, SHOP_B))
    sv0._served(_step(monkeypatch, caplog, store, **live), 0, NEXT_PRICE)
    page = {**SHOP_B, "path": "collections"}  # the display check refuses it
    for offers in ([FULL, HALF], []):
        store = _store(*offers, (100, 27.0, page))
        _ends(_step(monkeypatch, caplog, store), "not_showable")


@pytest.mark.parametrize("where", ("multiple", "unsaid_pack"))
def test_ck2b_p2_6_p09_a_fault_of_the_mark(monkeypatch, caplog, where):
    """In doubt a price stays hidden, also that of the next shop. One line names the
    fault, and so does the count's."""

    def _raises(*_args):
        raise RuntimeError("fake")

    reading = importlib.import_module("app.services.stored_price_key")
    assert hasattr(sv0._mod(), "_pack"), "the step does not know the mark"
    monkeypatch.setattr(reading, where, _raises)
    store = _store(FULL, HALF, (100, 27.0, SHOP_B))
    _ends(_step(monkeypatch, caplog, store), UNREAD)
    assert _key_lines(caplog) == ["[SV0K] reading failed: RuntimeError"]
    line = _counted(monkeypatch, caplog, store)
    assert " k0=pack_unread " in line and " fault=RuntimeError " in line, line
    assert _key_lines(caplog) == [line]


def test_ck2b_p2_6_p10_a_question_that_the_word_lists_read(monkeypatch, caplog):
    """The reading does not apply to a refill. The mark holds there too, with the sizes of
    the row that the word lists leave out: its strength column is empty."""
    text = "Testhouse Alpha Ember Nine Refill EDP"
    store = sv0.Store()
    for strength, size, amount in (("EDP", 100, 25.0), (None, 50, 12.5)):
        pid = "fragrances|alpha+testhouse|ember-nine-refill|%s" % strength
        store.product(pid, sv0.BRAND_A, "%s %dml" % (text, size), conc=strength)
        slug = "testhouse-alpha-ember-nine-refill-edp-%dml" % size
        _offer(store, size, amount, pid, slug=slug)
    for mode, reason in (("", "served"), ("apply", PRICE)):
        out = _step(monkeypatch, caplog, store, text + " 100ml", mode)
        assert out.r0 == reason, (mode, out.lines)


def test_ck2b_p2_6_p11_whose_sizes_are_read(monkeypatch, caplog):
    """Those of the bottles that may answer. The one for men, which nobody asked for, is
    only heard in the asked size."""
    store, men = _store(FULL, SMALL), sv0.F_ID + "|men"
    store.product(men, sv0.BRAND_A, "Testhouse Alpha Ember Nine for Men EDP 100ml")
    for size in (100, 50):
        _offer(store, size, 30.0, men, slug="testhouse-alpha-ember-nine-for-men-edp")
    out = _step(monkeypatch, caplog, store)
    _ends(out, "served")
    asked = out.client.queries[3]["filters"][0]
    want = [sv0.F_ID + "|100", sv0.F_ID + "|50", men + "|100"]
    assert asked == ["in_", "variant_id", sorted(want)]


BARE_ID = "fragrances|alpha+testhouse|ember-nine|-"
BARE = (
    "Testhouse Alpha Ember Nine"  # its strength is unsaid, in the title and the columns
)
BARE_SLUG = "testhouse-alpha-ember-nine"


def _with_bare(store, *offers):
    """The store with a listing that does not say its strength, in these sizes of the second
    shop: size, price, what its page says more, and what else is not as usual."""
    store.product(BARE_ID, sv0.BRAND_A, BARE + " 100ml", conc=None)
    for size, amount, words, *other in offers:
        slug = "%s%s-%dml" % (BARE_SLUG, words, size)
        store.variant(BARE_ID, size=size, conc=None)
        _offer(store, size, amount, BARE_ID, sv0.HOST_B, slug, **dict(*other))
    return store


@pytest.mark.parametrize(
    "page, word",
    (("", "served_silent"), ("-edp", "served_silent"), ("-edt", "no_offer")),
)
def test_ck2b_p2_6_p12_the_page_of_a_smaller_size(monkeypatch, caplog, page, word):
    """It is read for the mark, and heard: one that says another strength says it of every
    size of that listing. It is no answer itself, and it does not say it for another page.
    """
    store = sv0.Store()
    store.product(sv0.F_ID, sv0.BRAND_A, sv0.F_NAME)
    store.variant(sv0.F_ID, size=100)
    store = _with_bare(store, (100, 21.0, ""), (50, 14.0, page))
    out = _step(monkeypatch, caplog, store, mode="apply_silent")
    url, title = sv0._url(sv0.HOST_B, BARE_SLUG + "-100ml"), BARE + " 100ml"
    price = sv0._price_f(21.0, sv0.HOST_B, url, title) if page != "-edt" else None
    assert (out.r0, out.pd[0]["price"]) == (word, price), out.lines
    out = _step(monkeypatch, caplog, store)
    _ends(out, "only_silent" if price else "no_offer")


def test_ck2b_p2_6_p13_a_held_back_price_ends_the_search(monkeypatch, caplog):
    """No older price of another shop is shown after it (ENABLE_SV0_PRICE_LIFE), and none of
    a listing that leaves something out. The refusal is counted once."""
    young, old = {"days": 1.0, "now": LATE}, {"days": 9.0, "now": LATE}
    pack = [(100, 25.0, young), (50, 12.5, young)]
    older = _store(*pack, (100, 27.0, {**SHOP_B, **old}))
    silent = _with_bare(_store(*pack), (100, 27.0, "", young))
    for life in (None, "true"):
        if life:
            monkeypatch.setenv(LIFE_SWITCH, life)
        for store in (older, silent):
            out = _step(monkeypatch, caplog, store, mode="apply_silent", now=LATE)
            assert (out.r0, out.pd[0]["price"]) == (PRICE, None), out.lines
            assert _key_lines(caplog) == ["[SV0K] refused: pack_price"]
    # without the pack each of the two has its price
    for store, word in (
        (_store((100, 27.0, {**SHOP_B, **old})), OLD),
        (
            _with_bare(
                _store((100, 25.0, {**young, "in_stock": False})),
                (100, 27.0, "", young),
            ),
            "served_silent",
        ),
    ):
        out = _step(monkeypatch, caplog, store, mode="apply_silent", now=LATE)
        assert (out.r0, out.pd[0]["best_price"]) == (word, 27.0), out.lines


@pytest.mark.parametrize("small, reason", ((7.25, PRICE), (8.0, "served")))
def test_ck2b_p2_6_p14_a_smaller_bottle_that_leaves_more_unsaid(
    monkeypatch, caplog, small, reason
):
    """The 12 ml listing of the same shop does not say its strength. It may be this perfume,
    so its price speaks."""
    store, words = sv0.Store(), "Testhouse Alpha Ember Nine EDP"
    store.product(sv0.F_ID, sv0.BRAND_A, words + " 24 ML")
    _offer(store, 24, 14.5, slug="testhouse-alpha-ember-nine-edp-24-ml")
    store.product(BARE_ID, sv0.BRAND_A, BARE + " 12 ML", conc=None)
    store.variant(BARE_ID, size=12, conc=None)
    _offer(store, 12, small, BARE_ID, slug=BARE_SLUG + "-12-ml")
    out = _step(monkeypatch, caplog, store, words + " 24ml")
    assert out.r0 == reason, out.lines
    assert (out.pd[0]["best_price"] == 14.5) is (reason == "served")


@pytest.mark.parametrize("word, shop", ((None, sv0.HOST_B), ("apply", sv0.HOST_C)))
def test_ck2b_p2_6_p15_beside_the_order_of_the_prices(monkeypatch, caplog, word, shop):
    """The pack is held back before the prices are put in order (ENABLE_SV0_LOWEST_FIRST):
    without the order the price read last is shown, with it the lowest of the others."""
    if word:
        monkeypatch.setenv(LOWEST_SWITCH, word)
    others = [(100, 27.0, {**SHOP_B, "days": 1.0}), (100, 26.0, {"host": sv0.HOST_C})]
    out = _step(monkeypatch, caplog, _store(FULL, HALF, *others))
    assert (out.r0, out.pd[0]["retailer"]) == ("served", shop), out.lines
    assert _key_lines(caplog) == ["[SV0K] refused: pack_price"]


@pytest.mark.parametrize("one, two", ((25.0, 60.0), (14.0, 40.0)))
def test_ck2b_p2_6_p16_a_held_back_price_still_speaks(monkeypatch, caplog, one, two):
    """Two shops with prices that are far apart: none is shown. That the higher one may be a
    pack's opens no way to the other."""
    store = _store((100, one), (100, two, SHOP_B), (50, two / 2, SHOP_B))
    for word in WORDS:
        _ends(_step(monkeypatch, caplog, store, mode=word), "far_price")


@pytest.mark.parametrize("dear, shop", ((40.0, None), (35.0, sv0.HOST_C)))
def test_ck2b_p2_6_p18_a_held_back_price_settles_no_doubt(
    monkeypatch, caplog, dear, shop
):
    """Three shops, each near the middle price, and that one may be a pack's: the two others
    are shown only if they are near each other too."""
    store = _store(
        (100, 30.0),
        (50, 15.0),
        (100, 24.0, SHOP_B),
        (100, dear, {"host": sv0.HOST_C, "days": 1.0}),
    )
    for word in WORDS:
        out = _step(monkeypatch, caplog, store, mode=word)
        want = shop if word else sv0.HOST_C
        reason = "served" if want else "far_price"
        assert (out.r0, out.pd[0]["retailer"]) == (reason, want), (word, out.lines)
        assert _key_lines(caplog) == (["[SV0K] refused: pack_price"] if word else [])


def test_ck2b_p2_6_p19_nor_together_with_a_refused_one(monkeypatch, caplog):
    """With the lowest price first (ENABLE_SV0_LOWEST_FIRST): the display check refuses the price at
    35.0. Then neither that one nor the one that may be a pack's makes 24.0 and 40.0 agree.
    """
    monkeypatch.setenv(LOWEST_SWITCH, "apply")
    store = _store(
        (100, 30.0),
        (50, 15.0),
        (100, 24.0, SHOP_B),
        (100, 35.0, {"host": sv0.HOST_C, "days": 1.0, "path": "collections"}),
        (100, 40.0, {"host": "shop-d.example"}),
    )
    for word in WORDS:
        out = _step(monkeypatch, caplog, store, mode=word)
        want = ("far_price", None) if word else ("served", sv0.HOST_B)
        assert (out.r0, out.pd[0]["retailer"]) == want, (word, out.lines)


@pytest.mark.parametrize(
    "on, dear, shown", (("true", 40.0, False), ("true", 35.0, True), ("", 40.0, True))
)
def test_ck2b_p2_6_p20_nor_with_an_older_price(monkeypatch, caplog, on, dear, shown):
    """The third price is ten days old and only speaks against the others (ENABLE_SV0_OLD_WITNESS):
    once the price that may be a pack's is gone, the other young one has to be near it.
    """
    monkeypatch.setenv(WITNESS_SWITCH, on)
    at = {"now": LATE}
    store = _store(
        (100, 30.0, at),
        (50, 15.0, at),
        (100, 24.0, {**SHOP_B, **at}),
        (100, dear, {"host": sv0.HOST_C, "days": 10.0, **at}),
    )
    for word in WORDS:
        out = _step(monkeypatch, caplog, store, mode=word, now=LATE)
        want = sv0.HOST_B if shown or not word else None
        reason = "served" if want else "far_price"
        assert (out.r0, out.pd[0]["retailer"]) == (reason, want), (word, out.lines)


def test_ck2b_p2_6_p21_nor_with_a_silent_address(monkeypatch, caplog):
    """A question for men, and the page address of the third price does not say so: that price only
    speaks against the others. Once the one that may be a pack's is gone, 24.0 has to be near it.
    """
    pid, name = sv0.F_ID + "|men", "Testhouse Alpha Ember Nine for Men EDP 100ml"
    men = {"pid": pid, "slug": name.lower().replace(" ", "-")}
    store = sv0.Store()
    store.product(pid, sv0.BRAND_A, name, audience="men")
    _offer(store, 100, 30.0, **men)
    _offer(store, 50, 15.0, **men)
    _offer(store, 100, 24.0, **men, **SHOP_B)
    _offer(store, 100, 40.0, pid, sv0.HOST_C)
    for word in WORDS:
        out = _step(monkeypatch, caplog, store, name, mode=word)
        want = ("far_price", None) if word else ("served", sv0.HOST_B)
        assert (out.r0, out.pd[0]["retailer"]) == want, (word, out.lines)


def test_ck2b_p2_6_p17_a_shop_with_smaller_sizes_only(monkeypatch, caplog):
    """It is none of the five shops that a question may have, and it is not read."""
    hosts = [sv0.HOST_A, *("shop-%d.example" % n for n in range(1, 6))]
    offers = [(100, 25.0 + n, {"host": host}) for n, host in enumerate(hosts[:5])]
    store = _store(*offers, (50, 14.0, {"host": hosts[5]}))
    for word in WORDS:
        out = _step(monkeypatch, caplog, store, mode=word)
        _ends(out, "served")
        assert out.client.queries[4]["filters"] == [["in_", "host", sorted(hosts[:5])]]
        assert len(out.client.queries) == 5 + 5, "one look at each shop"
