"""SV0-APOSTROPHE: whatever apostrophe a name is typed or stored with (rows S01 to S15).

ENABLE_SV0_APOSTROPHE ("true", "1", "yes" or "on"; any other word is off) is read per question, and
only where the store key reads it (ENABLE_KB_KEY_SERVE). Shops write a name with a straight sign, a
curly one, a backtick, a page code or none, and phones type the curly one. On, the step
(app/services/stored_price_fallback.py) reads each of them as the straight one, in the question and
in the stored brands and titles, and first searches for the part of a word that every spelling
holds. After a refusal that says nothing of the perfume it asks once more as without the switch
(S04 and S05). A doubt that a listing in another spelling brings stands (S06).

The step and the hook of the store key have their rows in tests/test_sv0*.py and
tests/test_ck2b_p2_6_*.py; their store, their fake client and their rules are used here.
Each row is a ``rule_<row>(mp, caplog, mod)``, so that a mutated module can be handed to it.
Rule P: invented houses, perfumes and shops. No socket, no database. Hygiene: pure ASCII, LF.
"""

from __future__ import annotations

import asyncio
import contextvars
import copy
import itertools
import os

import pytest

from tests.test_ck2b_p2_6_hook import (  # the hook's harness
    CASES,
    CHANGED,
    HOOK_SWITCH,
    OTHERWISE,
    POINTS,
    SHOPS,
    TOWNS,
    WORDS,
    _asked,
    _early_and_step,
    _faulty,
    _fields,
    _go,
    _hook,
    _mode,
    _older_rule,
    _says,
    rule_h03,
    rule_h14,
)
from tests.test_ck2b_p2_6_hook import OFF as KEY_OFF
from tests.test_sv0_early_read import (  # the early read's harness
    EARLY_SWITCH,
    OFF_VALUES,
    ON_VALUES,
    RULES,
    SIZE_SWITCH,
    STASH_SWITCH,
    _flow,
    _Loud,
)
from tests.test_sv0_lowest_first import LOWEST_SWITCH, _set
from tests.test_sv0_match import (  # the step's harness (invented rows only)
    BRAND_A,
    CLEARED_ENV,
    HOST_A,
    HOST_B,
    HOST_C,
    KNOWN,
    OTHER,
    SWITCH,
    Store,
    _no_house,
    _pd,
    _price_f,
    _prod,
    _served,
    _snap,
    _vision,
)
from tests.test_sv0_old_witness import WITNESS_SWITCH
from tests.test_sv0_price_life import LIFE_SWITCH

SIGN_SWITCH = "ENABLE_SV0_APOSTROPHE"
CURLY = chr(0x2019)
#: how a shop writes the sign, and what the app then has in the id of the product: one word for a
#: straight sign, a curly one and none
SIGNS = {
    "straight": ("'", ""),
    "curly": (CURLY, ""),
    "backtick": ("`", "`"),
    "page code": ("&#8217;", "&no-8217;"),
    "none": ("", ""),
    "space": (" ", "-"),
}
TYPED = ("straight", "curly", "backtick", "none", "space")
NAME = "L?Ember Nine"  # "?": the sign
BETA = "Testhouse Beta"
FAULT = "[SV0K] reading failed: RuntimeError"


@pytest.fixture(scope="module")
def _loop():
    """ONE event loop for the file: every loop takes two local ports of the machine, and they stay
    closed for two minutes after it."""
    with asyncio.Runner() as runner:
        yield lambda main: runner.run(main, context=contextvars.copy_context())


@pytest.fixture(autouse=True)
def _env(monkeypatch, _loop):
    import app.main  # noqa: F401  (FIRST: the dotenv-override hazard, as tests/test_sv0_match.py)

    switches = {SIGN_SWITCH, HOOK_SWITCH, EARLY_SWITCH, SIZE_SWITCH, STASH_SWITCH}
    switches |= {LIFE_SWITCH, LOWEST_SWITCH, WITNESS_SWITCH}
    for name in sorted(switches.union(CLEARED_ENV)):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(asyncio, "run", _loop)
    yield


def _written(text, sign, kept=False):
    """The text with this sign, or as the app keeps it in an id."""
    return text.replace("?", SIGNS[sign][kept])


def _question(sign, name=NAME, house=BRAND_A, strength="EDP"):
    return _written(" ".join((house, name, strength, "100ml")).strip(), sign)


def _item(
    store,
    sign,
    amount=25.0,
    host=HOST_A,
    *,
    name=NAME,
    house=BRAND_A,
    strength="Eau de Parfum",
    page=" ",
    pid="",
    bare=False,
):
    """A shop's listing of a perfume with this sign, and its price as the step ships it. ``page``:
    what the page address has for the sign; ``pid``: an id that does not hold the name; ``bare``:
    the title does not name the house."""
    title = _question(sign, name, "" if bare else house, strength)
    parts = ["+".join(sorted(house.lower().split()))]
    parts.append("-".join(sorted(name.lower().split())))
    pid = pid or _written("fragrances|%s|%s|EDP" % tuple(parts), sign, True)
    address = " ".join((house, name, "EDP 100ml")).replace("?", page)
    url = "https://%s/products/%s" % (host, address.lower().replace(" ", "-"))
    if pid not in [row["id"] for row in store.products]:
        store.product(pid, _written(house, sign), title)
        store.variant(pid)
    store.offer(pid + "|100", host, url, amount=amount, days=1.0)
    return _price_f(amount=amount, host=host, url=url, title=title, days=1.0)


def _shelf(*listings, **given):
    """A store with these listings: sign, price and shop. The price that the first one has."""
    store = Store()
    prices = [_item(store, *listing, **given) for listing in listings]
    return store, prices[0]


def _parsed(typed, name, brand="", variant="EDP 100ml", joint=" vs "):
    """A question that the app's own reading took apart so."""
    products = [_prod(name, brand=brand, variant=variant, explicit=False), _vision()]
    pd, query = [_pd(typed), _pd(OTHER)], typed + joint + OTHER
    return {"pd": pd, "products": products, "explicit_pair": None, "query": query}


def _ask(mp, caplog, mod, store, ask, word="apply", on="true", **kw):
    """One comparison with both switches: this question and a camera product."""
    _set(mp, SIGN_SWITCH, on)
    kw = kw if "products" in kw else {**_no_house(ask), **kw}
    if (
        "pd" in kw
    ):  # it is filled in place, and the next comparison starts without a price
        kw = {**kw, "pd": copy.deepcopy(kw["pd"])}
    return _go(mp, caplog, mod, word, store, **kw)


def _shown(out, want, note=None):
    """The price that is shown, or the word of a product without one."""
    if isinstance(want, str):
        assert (out.r0, out.pd[0]["price"]) == (want, None), (note, out.lines)
    else:
        assert out.r0 == "served", (note, out.lines, out.keys)
        _served(out, 0, want)
    assert out.warnings == [] and out.errors == [], note


def _searched(client):
    """The searches for products: the column and the words."""
    asked = [filters for table, filters in _asked(client) if table == "kb_products"]
    return [(f[0][1], " ".join(word.strip("%") for _, _, word in f)) for f in asked]


def _both(words):
    return [("name", words), ("id", words)]


# ---------------------------------------------------------------------------
# every sign
# ---------------------------------------------------------------------------

ALL, ALIKE = set(SIGNS), {"straight", "curly", "none"}  # ALIKE: the same id
APART = {**dict.fromkeys(TYPED, ALL), "straight": ALIKE, "none": ALIKE}
#: The house, the perfume, and for each typed sign the stored ones that are found: without the
#: switch and with it. A space tells no sign: a short word or a house stays unfound by it.
NAMES = {
    "a longer word": (BRAND_A, NAME, APART, {}),
    "a possessive": (BRAND_A, "Ember?s Nine", APART, {}),
    "the word of a gender": (BRAND_A, "L?Homme Ember", APART, {}),
    # of a curly sign and three letters no search word is left
    "three letters": (
        KNOWN,
        "D?Ayr",
        {**dict.fromkeys(TYPED, set()), "straight": ALIKE, "none": ALIKE},
        {"space": set()},
    ),
    "the house": (
        "L?Testhouse Alpha",
        "Ember Nine",
        {
            **dict.fromkeys(TYPED, {"curly", "backtick", "space"}),
            **dict.fromkeys(("straight", "none"), {"straight", "none"}),
        },
        {
            "straight": ALL - {"space"},
            # no part of it to search for: only where the id has it as one word
            "none": {"straight", "curly", "none"},
            "space": {"curly", "backtick", "space"},
        },
    ),
}


def rule_s01(mp, caplog, mod, case):
    house, name, today, with_it = NAMES[case]
    for typed, stored in itertools.product(TYPED, SIGNS):
        store, price = _shelf((stored,), name=name, house=house)
        ask = _question(typed, name, house)
        for on, found in ((None, today[typed]), ("true", with_it.get(typed, ALL))):
            for word in WORDS:
                out = _ask(mp, caplog, mod, store, ask, word, on, extra=(KNOWN,))
                note = (typed, stored, on, word, out.lines, out.keys)
                assert (out.r0 == "served") == (stored in found), note
                if stored in found:
                    _shown(out, price, note)  # with the title that the shop wrote
                assert out.keys == [], note


#: the other signs that stand for one, and the codes that a page writes for it, by their numbers
MORE_SIGNS = [chr(n) for n in (0xB4, 0x2BB, 0x2BC, 0x2018, 0x201B, 0x2032, 0xFF07)]
MORE_SIGNS += ["&#39;", "&#039;", "&#x27;", "&#X2019;", "&#x2018;", "&#8216;", "&apos;"]
MORE_SIGNS += ["&rsquo;", "&lsquo;"]
#: a strength behind the sign states no name, and any other word does
STRENGTHS = (
    "Eau de Parfum",
    "EAU  DE  TOILETTE",
    "eau de Cologne",
    "EDP",
    "edt",
    "EDC 9",
)
NO_STRENGTHS = "Eau de Nil", "Eau Parfum", "Extrait", "EDPs", "Ember"


def rule_s02b(mp, caplog, mod):
    for sign in (*MORE_SIGNS, *(sign[0] for sign in list(SIGNS.values())[:4])):
        assert mod._alike("L%sEmber D%sAyr" % (sign, sign)) == "L'Ember D'Ayr", ascii(
            sign
        )
        for text in STRENGTHS:
            assert mod._alike("Ember l%s%s" % (sign, text)) == "Ember " + text, ascii(
                sign
            )
        for text in NO_STRENGTHS:
            assert mod._alike("Ember L%s%s" % (sign, text)) == "Ember L'" + text, ascii(
                sign
            )
    # no sign of a word, and what is no text
    for value in (
        "L&#8211;Ember",
        "9&quot; &amp; L&rdquo;Ember",
        "",
        None,
        3,
        ["L`Ember"],
    ):
        assert mod._alike(value) == value


#: a typed name, its search words without the switch, and with it
SEARCHED = {
    "L'Ember Nine": ("lember nine", "ember nine"),
    "L%sEmber Nine" % CURLY: ("ember nine", "ember nine"),
    "LEmber Nine": ("lember nine", "ember nine"),
    "D'Harbour": ("dharbour", "harbour"),
    "JHarbour Nine": ("jharbour nine", "harbour nine"),
    "DYarrow Nine": ("dyarrow nine", "yarrow nine"),
    "Embers Nine's": ("embers nines", "ember nine"),
    "Lember's Nine": ("lembers nine", "ember nine"),
    "Ember'Harbours Nine": ("emberharbours nine", "harbour nine"),
    "Ember'n'Ayr Nine": ("embernayr nine", "ember nine"),
    # no letter that a sign parts from the rest
    "Dquiet Lnine Hember": ("dquiet hember lnine", "dquiet hember lnine"),
}


def rule_s02(mp, caplog, mod):
    for name, words in SEARCHED.items():
        ask = "%s %s EDP 100ml" % (KNOWN, name)
        for on, want in zip((None, "true"), words, strict=True):
            out = _ask(mp, caplog, mod, Store(), ask, on=on, extra=(KNOWN,))
            _shown(out, "no_candidate", ask)
            assert _searched(out.client) == _both(want), (ask, on)


def rule_s03(mp, caplog, mod):
    # where a column has too many products for the wider words: the words as they are, for that column,
    # and by the id the wider ones of the typed house, that find its other spellings
    mp.setattr(mod, "SV0_PRODUCT_ROWS_LIMIT", 3)
    wide, plain = _both("ember nine"), _both("lember nine")
    of_house = ("id", "ember nine known testhouse")
    straight, curly = (_question(sign, house=KNOWN) for sign in ("straight", "curly"))
    more = "fragrances|%s|EDP", BETA + " %s EDP 100ml"
    known = {"extra": (KNOWN,)}

    def _with(names=0, ids=0, plain_names=0, plain_ids=0, house_ids=0):
        store, price = _shelf(("straight",), house=KNOWN)
        other = _item(store, "backtick", 24.0, HOST_B, house=KNOWN)
        for n in range(names):
            store.product(more[0] % n, BETA, more[1] % "Ember Nine")
        for n in range(ids):
            store.product(more[0] % ("ember-nine-%d" % n), BETA, more[1] % "Quiet")
        for n in range(plain_names):
            store.product(more[0] % (90 + n), BETA, more[1] % "Lember Nine")
        for n in range(plain_ids):
            store.product(more[0] % ("lember-nine-%d" % n), BETA, more[1] % "Quiet")
        for n in range(house_ids):
            pid = more[0] % ("known+testhouse|ember-nine-%d" % n)
            store.product(pid, KNOWN, KNOWN + " Quiet EDP 100ml")
        return store, price, other

    for given, reads, seen in (
        ({}, wide, True),
        ({"names": 1}, [wide[0], plain[0], wide[1]], True),
        ({"ids": 1}, [wide[0], wide[1], plain[1], of_house], True),
        (
            {"names": 1, "ids": 1},
            [wide[0], plain[0], wide[1], plain[1], of_house],
            True,
        ),
        # where its house has too many as well, those are not read whole, and today's price stands
        (
            {"names": 1, "house_ids": 1},
            [wide[0], plain[0], wide[1], plain[1], of_house],
            False,
        ),
    ):
        store, price, other = _with(**given)
        for on, want in ((None, price), ("true", other if seen else price)):
            out = _ask(mp, caplog, mod, store, straight, on=on, **known)
            _shown(out, want, (given, on))
            assert _searched(out.client) == (reads if on else plain), (given, on)
    # no house was typed
    store, price, _other = _with(names=1, ids=1)
    out = _ask(mp, caplog, mod, store, _question("straight", house=""), **known)
    _shown(out, price)
    assert _searched(out.client) == [wide[0], plain[0], wide[1], plain[1]]
    # and where the words as they are match too many as well, a question that reads otherwise is asked
    # as it was typed
    for given, first in (
        ({"plain_names": 3}, [wide[0], plain[0], wide[1]]),
        ({"plain_ids": 3}, [wide[0], wide[1], plain[1]]),
    ):
        store, _price, _other = _with(**given)
        for ask, reads, today in (
            (straight, first, plain),
            (curly, first + wide, wide),
        ):
            for on, want in ((None, today), ("true", reads)):
                out = _ask(mp, caplog, mod, store, ask, on=on, **known)
                _shown(out, "too_many", (given, ask, on))
                assert _searched(out.client) == want, (given, ask, on)
    # no words are asked for twice
    store, _price, _other = _with(names=3)
    out = _ask(mp, caplog, mod, store, "%s Ember Nine EDP 100ml" % KNOWN, **known)
    _shown(out, "too_many")
    assert _searched(out.client) == wide


# ---------------------------------------------------------------------------
# once more as without the switch, and the doubts that stand
# ---------------------------------------------------------------------------

TWO_WORDS = ("L Testhouse",)  # a house that the step knows by these two words
ASK_NINE = "Ember Nine EDP 100ml"


def _six(sign):
    """One shop with the straight sign, and five with another."""
    five = [(sign, 24.0, host) for host in SHOPS[1:]]
    return _shelf(("straight",), *five)


def _curly_house():
    return _shelf(("curly",), house="L?Testhouse", name="Ember Nine", bare=True)


def _back():
    """Where the wider look ends in a refusal that says nothing of the perfume: the store, its
    price, the question and how the app's own reading took it apart."""
    ask, men = _question("straight"), "L?Homme Ember"
    yield "too many shops: another title", *_six("backtick"), ask, {}
    yield "too many shops: another product", *_six("space"), ask, {}
    # with one sign the typed name states no gender, and the app's reading has one
    raw, name = _question("curly", men), _written(men, "curly") + " Men"
    for stored in ("curly", "straight"):
        given = _parsed(raw, name, BRAND_A)
        yield "a gender: " + stored, *_shelf((stored,), name=men), raw, given
    name = NAME + " Gift Set"  # the key has no words for it
    yield "a set", *_shelf(("curly",), name=name), _question("curly", name), {}
    store, price = _shelf(("straight",), name=name, house=KNOWN, page="")
    _item(store, "backtick", 24.0, HOST_B, name=name, house=BETA)
    known = {"extra": (KNOWN, BETA)}
    yield "a set of two houses", store, price, _question("straight", name, ""), known
    # a product that the wider words alone find, by its house or by its brand
    store, price = _shelf(("straight",), house=KNOWN)
    _item(store, "space", 24.0, HOST_B, house=KNOWN.replace(" ", ""))
    ask = _question("straight", house="")
    given = {
        **_parsed(ask, _written(KNOWN + " " + NAME, "straight")),
        "extra": (KNOWN,),
    }
    yield "a house in one word", store, price, ask, given
    ask = _question("straight", house=KNOWN, strength="Eau de Parfum")
    store, price = _shelf(("straight",), house=KNOWN)
    _item(store, "space", 24.0, HOST_B, house="Eau De")
    yield "a brand that is part of the strength", store, price, ask, {"extra": (KNOWN,)}
    # the known house of two words is one word by its sign
    known = {"extra": TWO_WORDS}
    ask = TWO_WORDS[0] + " " + ASK_NINE
    yield "a typed house", *_curly_house(), ask, known
    yield "a house that was not typed", *_curly_house(), ASK_NINE, known
    given = {**_parsed(ASK_NINE, "Ember Nine", TWO_WORDS[0]), **known}
    yield "a house by the app's reading", *_curly_house(), ASK_NINE, given
    given = {**_parsed(ASK_NINE, ask[:-10], joint=" and "), **known}
    yield "a house in the name by the app's reading", *_curly_house(), ASK_NINE, given


def rule_s04(mp, caplog, mod):
    for case, store, price, ask, given in _back():
        off = _ask(mp, caplog, mod, store, ask, on=None, **given)
        _shown(off, price, case)
        out = _ask(mp, caplog, mod, store, ask, **given)
        _shown(out, price, case)
        assert _snap(out.pd) == _snap(off.pd) and out.keys == [], case
        # the second time it reads what is read without the switch
        asked, today = _asked(out.client), _asked(off.client)
        assert len(asked) > len(today) and asked[-len(today) :] == today, (case, asked)
    # no second time where the words as they are find the same: by the id alone, or by the name
    ask, wide = _question("straight"), _both("alpha ember nine testhouse")
    for sign, pid in (("straight", ""), ("none", "fragrances|testhouse|quiet|EDP")):
        store, _price = _shelf(*[(sign, 24.0, host) for host in SHOPS], pid=pid)
        out = _ask(mp, caplog, mod, store, ask)
        _shown(out, "too_many", sign)
        assert _searched(out.client) == wide, sign
    # a set is asked for as it was typed, also where that does not find it
    name = NAME + " Gift Set"
    store, _price = _shelf(("curly",), name=name)
    for on in (None, "true"):
        out = _ask(mp, caplog, mod, store, _question("straight", name), on=on)
        _shown(out, "no_candidate", on)
    # and where only the text as it was typed is a clear question, it is asked so; its word stands
    for name, word, reads in (
        ("Ember Nine", "no_candidate", wide),
        ("Ayr", "asked_core_short", []),
    ):
        ask = "%s %s EDP%ss 100ml" % (BRAND_A if reads else KNOWN, name, CURLY)
        for on in (None, "true"):
            out = _ask(mp, caplog, mod, store, ask, on=on, extra=(KNOWN,))
            _shown(out, word, on)
            assert _searched(out.client) == reads, on


def rule_s05(mp, caplog, mod):
    # a question that is refused before any read without the switch, by the word of that refusal
    ask, short = _question("curly", "D?Ayr", KNOWN), "asked_core_short"
    for more in ((), SHOPS[1:]):
        listed = [("straight",), *(("curly", 24.0, host) for host in more)]
        store, price = _shelf(*listed, name="D?Ayr", house=KNOWN)
        for on, want in ((None, short), ("true", short if more else price)):
            out = _ask(mp, caplog, mod, store, ask, on=on, extra=(KNOWN,))
            _shown(out, want, (more, on))
            assert _searched(out.client) == (_both("ayr") if on else []), (more, on)


def _doubts():
    """What a listing in another spelling tells: the question, the store, the price of today and the
    word with the switch."""
    ask = _question("straight")
    store, price = _shelf(("straight",))
    _item(store, "backtick", 26.0, HOST_B, name=NAME + " for Men")
    _item(store, "page code", 27.0, HOST_C, name=NAME + " for Women")
    yield ask, store, price, "gender_not_asked"
    yield ask, *_shelf(("straight",), ("backtick", 60.0, HOST_B)), "far_price"
    store, price = _shelf(("straight",), house=KNOWN)
    _item(store, "backtick", 26.0, HOST_B, house=BETA)
    yield _question("straight", house=""), store, price, "house_ambiguous"
    # a perfume of one word at its house's own shop, and the word in the name of another house's
    own = ("straight", 25.0, "testhouseknown.example")
    store, price = _shelf(own, name="L?Ember", house=KNOWN)
    _item(store, "backtick", 26.0, HOST_B, name="Quiet L?Ember", house=BETA)
    ask = _question("straight", "L?Ember", "")
    yield ask, store, price, "asked_core_short"


def rule_s06(mp, caplog, mod):
    for ask, store, price, word in _doubts():
        for on, want in ((None, price), ("true", word)):
            given = {"on": on, "extra": (KNOWN, BETA)}
            _shown(_ask(mp, caplog, mod, store, ask, **given), want, (word, on))


# ---------------------------------------------------------------------------
# dry, and the early read
# ---------------------------------------------------------------------------


def rule_s07(mp, caplog, mod):
    # the step answers and reads as today, and the count tells what the switch would find
    store, _price = _shelf(("backtick",))
    short, _price = _shelf(("straight",), name="D?Ayr", house=KNOWN)
    today, wide = (
        _both("alpha %s nine testhouse" % word) for word in ("lember", "ember")
    )
    curly = _question("curly", "D?Ayr", KNOWN)
    none = "no_candidate"
    for given, on, word, live, counted, says in (
        ((store, _question("straight")), None, none, today, today, (none, none)),
        (
            (store, _question("straight")),
            "on",
            none,
            today,
            wide,
            (none, "served", "-", "0"),
        ),
        ((short, curly), None, "asked_core_short", [], [], None),
        (
            (short, curly),
            "on",
            "asked_core_short",
            [],
            _both("ayr"),
            ("served", "-", "0"),
        ),
    ):
        out = _ask(mp, caplog, mod, *given, "dry", on, extra=(KNOWN,))
        _shown(out, word, on)
        assert (_searched(out.client), _searched(out.own)) == (live, counted), on
        says = says if says is None or says[0] == word else (word, *says)
        assert [_fields(text) for text in out.keys] == (
            [_says(*says)] if says else []
        ), on


def rule_s08(mp, caplog, mod):
    # an early read gives the answer of the step's own read
    _set(mp, SIGN_SWITCH, "true")
    shelves = [
        (_shelf((stored,)), typed) for typed, stored in itertools.product(TYPED, SIGNS)
    ]
    shelves.append((_six("backtick"), "straight"))
    for word, ((store, price), typed) in itertools.product(WORDS, shelves):
        _mode(mp, word)
        ask = _question(typed)
        got = _early_and_step(
            mp, caplog, mod, store, lambda ask=ask: [_pd(ask), _pd(OTHER)], ask
        )
        assert got == ("served", price["retailer"]), (word, typed)
    # the switch turned between the start and the step: another question where the key answers
    mp.setattr(mod, "_start_count", lambda plan: None)
    ask = _question("straight")
    store, price = _shelf(("straight",), page="")

    def _one(change, text=ask, name=ask):
        given = {
            "products": [_prod(name), _vision()],
            "pair": (text, OTHER),
            "store": store,
        }
        pd = [_pd(text), _pd(OTHER)]
        out = _flow(mp, caplog, mod, pd=pd, change=change, **given)
        assert out.pd[0]["price"] == price and out.warnings == []
        assert (out.step, out.count) in (
            ([], "1 1 0 0 0 0 0"),
            ([(0,)], "1 0 0 0 1 0 0"),
        )
        return out.step == []

    for word, first, then in itertools.product(
        (None, "dry", *WORDS), (None, "on"), (None, "on")
    ):
        _mode(mp, word)
        _set(mp, SIGN_SWITCH, first)
        same = _one(lambda *_, then=then: _set(mp, SIGN_SWITCH, then))
        assert same == (first == then or word not in WORDS), (word, first, then)
    # and so is one that alone without the switch reads otherwise
    curly = _question("curly")
    assert _one(None, curly, curly)
    assert not _one(
        lambda pd, products, clock: products[0].update(name=ask), curly, curly
    )


# ---------------------------------------------------------------------------
# faults, and off
# ---------------------------------------------------------------------------


def _raises(*args, **kw):
    raise RuntimeError("Testhouse Alpha L'Ember Nine at shop-a.example")


def rule_s09(mp, caplog, mod):
    # one line, and the question goes on as typed: by the key after a fault of the new reading, by the
    # word lists after one of the key's or of a stored text
    store, price = _shelf(("straight",), ("backtick", 24.0, HOST_B), page="")
    ask, words = _question("straight"), _both("alpha lember nine testhouse")
    for name in ("_alike", "_wide", "_asked_alike", "_one_sign"):
        with mp.context() as m:
            m.setattr(mod, name, _raises)
            out = _ask(m, caplog, mod, store, ask)
        _shown(out, price, name)
        assert out.keys == [FAULT], (name, out.keys)
        assert _searched(out.client)[-2:] == words, name
    for where in POINTS:
        with mp.context() as m:
            _faulty(m, where)
            out = _ask(m, caplog, mod, store, ask)
        _shown(out, price, where)
        assert out.keys == [FAULT], (where, out.keys)
        assert (
            len(_searched(out.client)) == 4 and _searched(out.client)[2:] == words
        ), where
    # where the typed question asks for nothing, its word stands
    short, _price = _shelf(("straight",), name="D?Ayr", house=KNOWN)
    for name in ("_wide", "_one_sign"):
        with mp.context() as m:
            m.setattr(mod, name, _raises)
            curly = _question("curly", "D?Ayr", KNOWN)
            out = _ask(m, caplog, mod, short, curly, extra=(KNOWN,))
        _shown(out, "asked_core_short", name)
        assert out.keys == [FAULT], (name, out.keys)


def rule_s10(mp, caplog, mod):
    assert mod.SV0_APOSTROPHE_SWITCH == SIGN_SWITCH
    store, price = _shelf(("backtick",))
    ask = _question("straight")
    for value in (*ON_VALUES, *OFF_VALUES):
        out = _ask(mp, caplog, mod, store, ask, on=value)
        _shown(out, price if value in ON_VALUES else "no_candidate", value)
    # not even read where the key does not read, or with the step's switch off
    for word, main in (*((word, "true") for word in KEY_OFF), ("apply", None)):
        seen, real = [], os.getenv
        _mode(mp, word)
        with mp.context() as m:
            m.setattr(
                os, "getenv", lambda name, *a: seen.append(name) or real(name, *a)
            )
            _go(m, caplog, mod, word, store, switch=main, **_no_house(ask))
        assert SWITCH in seen and SIGN_SWITCH not in seen, (word, main)


NEW = ("_alike", "_wide", "_ask_or_why", "_asked_alike", "_one_sign")


def rule_s11(mp, caplog, mod):
    # off, and wherever the key does not read: nothing of it runs, and the reads are those of before
    fired = []
    for name in NEW:
        mp.setattr(mod, name, _Loud(fired, name))
    listed = ("straight",), ("curly", 26.0, HOST_B), ("backtick", 24.0, HOST_C)
    store, price = _shelf(*listed, page="")
    words = _both("alpha lember nine testhouse")
    for word in (None, "dry", *WORDS):
        reads = []
        for on in (*OFF_VALUES, *(ON_VALUES if word is None else ())):
            out = _ask(mp, caplog, mod, store, _question("straight"), word, on)
            assert out.r0 == "served" and _searched(out.client) == words, (word, on)
            assert word != "dry" or _searched(out.own) == words
            reads.append(
                (_snap(out.pd), out.lines, _asked(out.client), _asked(out.own))
            )
            assert len(out.keys) == (word == "dry") and out.warnings == []
        assert all(read == reads[0] for read in reads) and fired == [], (word, fired)
        assert word is not None or out.pd[0]["price"] == price


# ---------------------------------------------------------------------------
# a strength, two questions, and the app's own reading
# ---------------------------------------------------------------------------


def rule_s13(mp, caplog, mod):
    # "L'Eau de Parfum" states a strength: with one sign for all it is no word of the name
    strengths = "L?Eau de Parfum", "L?EDP"
    signs = "curly", "backtick", "page code"
    for typed, stored in itertools.product(
        itertools.product(signs[:2], strengths), signs
    ):
        store, price = _shelf((stored,), name="Ember Nine", strength=strengths[0])
        ask = _question(typed[0], "Ember Nine", strength=typed[1])
        for on in (None, "true"):
            out = _ask(mp, caplog, mod, store, ask, on=on)
            _shown(out, price, (typed, stored, on))


def rule_s14(mp, caplog, mod):
    # each of two questions by itself: one goes back, the other is found by its wider words
    name = "Quiet D?Harbour"
    store, first = _six("backtick")
    second = _item(store, "backtick", 30.0, HOST_B, name=name, house=BETA)
    pair = _question("straight"), _question("straight", name, BETA)
    given = {"pd": [_pd(ask) for ask in pair], "products": [_prod(ask) for ask in pair]}
    for on in (None, "true"):
        _set(mp, SIGN_SWITCH, on)
        fresh = {key: [dict(row) for row in rows] for key, rows in given.items()}
        out = _go(mp, caplog, mod, "apply", store, explicit_pair=pair, **fresh)
        _served(out, 0, first)
        if on:
            _served(out, 1, second)
        else:
            assert (out.r1, out.pd[1]["price"]) == ("no_candidate", None)
        assert out.keys == [] and out.warnings == []


def rule_s15(mp, caplog, mod):
    # the app's own reading writes the name, or the house, with another sign than the user
    same = {"straight", "none"}
    names = (NAME, BRAND_A), ("Ember Nine", "L?Testhouse Alpha")
    for typed, read, joint in itertools.product(
        TYPED[:4], TYPED[:4], (" vs ", " and ")
    ):
        for name, house in names:
            store, price = _shelf((typed,), name=name, house=house)
            raw = _question(typed, name, house)
            alike = typed == read or {typed, read} <= same or not {typed, read} & same
            for on in (None, "true"):
                brand, own = _written(house, read), _written(name, read)
                given = _parsed(raw, own, brand, joint=joint)
                out = _ask(mp, caplog, mod, store, raw, on=on, **given)
                note = (typed, read, joint, name, on, out.lines)
                assert (out.r0 == "served") == bool(on or alike), note
                assert out.pd[0]["price"] == (price if on or alike else None), note


# ---------------------------------------------------------------------------
# the rows
# ---------------------------------------------------------------------------


def _hold(rule, mp, caplog, *more):
    mod = _hook(mp)
    assert hasattr(mod, "SV0_APOSTROPHE_SWITCH"), (
        "the step does not know " + SIGN_SWITCH
    )
    rule(mp, caplog, mod, *more)


@pytest.mark.parametrize("case", NAMES)
def test_s01_every_sign_finds_the_name(monkeypatch, caplog, case):
    """S01 RED: five ways to type it against six to store it, and what today finds."""
    _hold(rule_s01, monkeypatch, caplog, case)


def test_s02b_the_signs_that_are_read_alike(monkeypatch, caplog):
    """S02b RED: every other sign and page code, and the letter in front of a strength."""
    _hold(rule_s02b, monkeypatch, caplog)


def test_s02_the_words_of_the_search(monkeypatch, caplog):
    """S02 RED: the part of each word that every spelling holds, in both columns."""
    _hold(rule_s02, monkeypatch, caplog)


def test_s03_too_many_products(monkeypatch, caplog):
    """S03 RED: then the words as they are, column by column; and then too_many, as before."""
    _hold(rule_s03, monkeypatch, caplog)


def test_s04_once_more_as_without_the_switch(monkeypatch, caplog):
    """S04 RED: a refusal that says nothing of the perfume takes no answer of today away."""
    _hold(rule_s04, monkeypatch, caplog)


def test_s05_a_question_that_was_never_asked(monkeypatch, caplog):
    """S05 RED: a curly sign between short parts. Where it fails, the word of before."""
    _hold(rule_s05, monkeypatch, caplog)


def test_s06_the_doubts_stand(monkeypatch, caplog):
    """S06 RED: men and women, a far price, a second house, a short name that another house has."""
    _hold(rule_s06, monkeypatch, caplog)


def test_s07_dry_counts_it(monkeypatch, caplog):
    """S07 RED: today's words for the answer, the wider ones for the count."""
    _hold(rule_s07, monkeypatch, caplog)


def test_s08_the_early_read(monkeypatch, caplog):
    """S08 RED: the same answers, and another question once the switch is turned."""
    _hold(rule_s08, monkeypatch, caplog)


def test_s09_a_fault(monkeypatch, caplog):
    """S09 RED: one line that names nothing, and the question goes on as typed."""
    _hold(rule_s09, monkeypatch, caplog)


def test_s10_the_switch(monkeypatch, caplog):
    """S10 RED: its words, and where it is not read."""
    _hold(rule_s10, monkeypatch, caplog)


def test_s11_off_is_today(monkeypatch, caplog):
    """S11 RED: the same reads, answers and lines."""
    _hold(rule_s11, monkeypatch, caplog)


@pytest.mark.parametrize("row", sorted(RULES))
def test_s12_the_rules_of_the_step_hold_with_dry(monkeypatch, caplog, row):
    """S12 CONTROL: the seven older files of the step, word for word, with this switch on."""
    monkeypatch.setenv(SIGN_SWITCH, "true")
    _older_rule(monkeypatch, caplog, row, "dry")


@pytest.mark.parametrize("row", sorted({*RULES} - {*CHANGED} - {*TOWNS} - OTHERWISE))
def test_s12b_the_rules_of_the_step_hold_with_the_key(monkeypatch, caplog, row):
    """S12b CONTROL: the same files where the key answers, but for the rows that it changes."""
    monkeypatch.setenv(SIGN_SWITCH, "true")
    for word in WORDS:
        caplog.clear()
        assert _older_rule(monkeypatch, caplog, row, word) == []


@pytest.mark.parametrize("case", CASES)
def test_s12c_the_cases_of_the_key_hold(monkeypatch, caplog, case):
    """S12c CONTROL: names without a sign, in the count and in the answers of the key."""
    monkeypatch.setenv(SIGN_SWITCH, "true")
    for rule in (rule_h03, rule_h14):
        rule(monkeypatch, caplog, _hook(monkeypatch), case)


def test_s13_a_strength_behind_the_sign(monkeypatch, caplog):
    """S13 CONTROL: today finds it, and it stays found."""
    _hold(rule_s13, monkeypatch, caplog)


def test_s14_two_questions(monkeypatch, caplog):
    """S14 RED: what one of them needs changes nothing for the other."""
    _hold(rule_s14, monkeypatch, caplog)


def test_s15_the_apps_own_reading(monkeypatch, caplog):
    """S15 RED: it often writes another sign than the user typed."""
    _hold(rule_s15, monkeypatch, caplog)
