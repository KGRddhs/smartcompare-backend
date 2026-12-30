"""SV0-APOSTROPHE: whatever apostrophe a name is typed or stored with (rows S01 to S31).

ENABLE_SV0_APOSTROPHE ("true", "1", "yes" or "on"; any other word is off) is read per question, and
only where the store key reads it (ENABLE_KB_KEY_SERVE). Shops write a name with a straight sign, a
curly one, a backtick, a page code or none, and phones type the curly one. On, the step
(app/services/stored_price_fallback.py) reads each of them as the straight one, in the question and
in the stored brands and titles, and first searches for the part of a word that every spelling
holds. After a refusal that says nothing of the perfume it asks once more as without the switch
(S04 and S05). A doubt that a listing in another spelling brings stands (S06). Where the store key
finds two houses the word lists answer, and only as without the switch (S16 to S21, S24, S27, S30).
A question in which the searched part of a word has fewer than three letters or digits is asked as
without the switch (S28, S29, S31).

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
import time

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
    brand="",
    strength_column="EDP",
    days=1.0,
):
    """A shop's listing of a perfume with this sign, and its price as the step ships it. ``page``:
    what the page address has for the sign; ``pid``: an id that does not hold the name; ``bare``:
    the title does not name the house; ``brand``: the shop files it under this one."""
    title = _question(sign, name, "" if bare else house, strength)
    parts = ["+".join(sorted(house.lower().split()))]
    parts.append("-".join(sorted(name.lower().split())))
    pid = pid or _written("fragrances|%s|%s|EDP" % tuple(parts), sign, True)
    address = " ".join((house, name, "EDP 100ml")).replace("?", page)
    url = "https://%s/products/%s" % (host, address.lower().replace(" ", "-"))
    if pid not in [row["id"] for row in store.products]:
        filed = _written(brand or house, sign)
        store.product(pid, filed, title, conc=strength_column)
        store.variant(pid, conc=strength_column)
    store.offer(pid + "|100", host, url, amount=amount, days=days)
    return _price_f(amount=amount, host=host, url=url, title=title, days=days)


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


def _as_absent(mp, caplog, mod, store, ask, want, note=None, **given):
    """This question on this shelf without the switch and with it: ``want`` where the store key answers,
    and the same answer, lines and reads, also where it only counts."""
    for word in (*WORDS, "dry"):
        seen = []
        for on in (None, "true"):
            out = _ask(mp, caplog, mod, store, ask, word, on, **given)
            if word in WORDS:
                _shown(out, want, (note, on, word))
            reads = _asked(out.client), _asked(out.own)
            seen.append((_snap(out.pd), out.reasons(), out.lines, out.keys, *reads))
        assert seen[0] == seen[1], (note, word, seen)


def _searched(client):
    """The searches for products: the column and the words, or two empty texts where there is no word."""
    asked = [filters for table, filters in _asked(client) if table == "kb_products"]
    return [
        (f[0][1] if f else "", " ".join(word.strip("%") for _, _, word in f))
        for f in asked
    ]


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
    # three letters or digits are searched for; with a part of two, of one or of none the words are
    # those of the question as it was typed
    "D'Ayr Nine": ("dayr nine", "ayr nine"),
    "D'A12 Nine": ("da12 nine", "a12 nine"),
    "Ba'Yo Nine": ("bayo nine", "bayo nine"),
    "Ba%sYo Nine" % CURLY: ("nine", "nine"),
    "Ba`Yo Dais Nine": ("dais nine", "dais nine"),
    "Ba&#8217;Yo Nine": ("8217 nine", "8217 nine"),
    "Ba%sYo Embers" % CURLY: ("embers", "embers"),
    "D%sAyr Nine" % CURLY: ("nine", "ayr nine"),
    "Dais Nine": ("dais nine", "dais nine"),
    "L's's's Nine": ("lsss nine", "lsss nine"),
    "S'S'S'S": ("ssss", "ssss"),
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
# two houses: the word lists answer only as without the switch
# ---------------------------------------------------------------------------

GALLERY = "Gallery Testshop"  # a shop that files the perfume under its own brand


def _filed(store, sign="straight", amount=18.0, **given):
    """The perfume as that shop files it, with an empty strength column. Its id does not hold the
    name: the words as they were typed do not find it."""
    pid = "fragrances|gallery+testshop|quiet|-"
    given = {"brand": GALLERY, "pid": pid, "strength_column": None, **given}
    _item(store, sign, amount, HOST_B, days=1.2, **given)


def _two_houses(*, right=True, other=True, filed="-", **given):
    """The right listing, the one of the shop with its own brand, and a third one, read last. The
    store and the right price."""
    store, price = Store(), None
    if right:
        price = _item(store, "straight", **given)
    column = None if filed == "-" else filed
    pid = "fragrances|gallery+testshop|alpha-l`ember-nine-testhouse|" + filed
    _filed(store, "backtick", pid=pid, strength_column=column)
    if other:
        name = NAME + " Natural"
        _item(store, "backtick", 20.0, HOST_C, name=name, page="", days=0.5)
    return store, price


#: the shelves on which the store key finds two houses and the word lists do not
AMONG = {
    "a third listing was read last": {},
    "without that one": {"other": False},
    "the title alone says the strength": {"other": False, "strength_column": None},
}


def rule_s16(mp, caplog, mod, case):
    store, price = _two_houses(**AMONG[case])
    for word in WORDS:
        for on in (None, "true"):
            out = _ask(mp, caplog, mod, store, _question("straight"), word, on)
            _shown(out, price, (word, on))
            assert out.keys == [], (word, on)


def _refused_by_words():
    """For each word with which the word lists can refuse all products, but for a second house: the
    store, the price of the words as they were typed, the question and what else is given."""
    ask, titled = _question("straight"), {"strength_column": None}

    def _beside(name=NAME, *, asked=ask, extra=(), price=titled, **given):
        # a third listing, the first one by its id
        store = Store()
        shown = _item(store, "straight", **price)
        _filed(store)
        pid = "fragrances|0|quiet|EDP"
        _item(store, "straight", 19.0, HOST_C, name=name, pid=pid, **given)
        return store, shown, asked, {"extra": extra}

    yield "pack_word", *_beside(NAME + " Gift Set")
    yield "counterfeit", *_beside(NAME + " Copy")
    named = NAME + " " + KNOWN
    yield "title_names_other_house", *_beside(named, extra=(KNOWN,))
    whole = BRAND_A + " LEmber Nine"  # a brand that is all of the question's words
    yield "asked_core_short", *_beside(brand=whole)
    store = Store()
    price = _item(store, "straight", **titled)
    _filed(store)
    yield "conc_mismatch", store, price, ask, {}
    # its title says men, its gender column says nothing
    store, men = Store(), NAME + " for Men"
    price = _item(store, "straight", name=men)
    _filed(store, name=men, strength_column="EDP")
    yield "audience_doubt", store, price, _question("straight", men), {}
    # to the key a name is one word, its numbers too
    store, apart = Store(), "L?Ember 1 2"
    price = _item(store, "straight", name=apart)
    _filed(store, name=apart, strength_column="EDP")
    yield "no_candidate", store, price, _question("straight", "L?Ember 12"), {}
    # the typed house, one that begins with its words, and a listing of a third one
    store = Store()
    price = _item(store, "straight", house=KNOWN, **titled)
    _filed(store, house=KNOWN, brand=KNOWN + " Gallery")
    pid = "fragrances|beta+testhouse|quiet|EDP"
    _item(store, "straight", 19.0, HOST_C, house=BETA, bare=True, pid=pid)
    asked = _question("straight", house=KNOWN)
    yield "named_house_not_stored", store, price, asked, {"extra": (KNOWN,)}
    # no typed house: the one that is found is not the one that the app read, or nobody knows it
    asked = _question("straight", house="")
    for word, read in (("house_disagrees", KNOWN), ("house_not_known", "")):
        store = Store()
        price = _item(store, "straight", house=KNOWN, **titled)
        _item(store, "straight", 19.0, HOST_C, house=BETA, pid=pid)
        given = _parsed(asked, _written(NAME, "straight"), read)
        yield word, store, price, asked, {**given, "extra": (KNOWN,)}
    # the app read a house into the name that was not typed, and it is not the one of every listing
    house, name = "Gallery", "Nine Ember L?Dusk"
    store = Store()
    price = _item(store, "straight", name=name, house=house, **titled)
    given = {"name": name, "house": house}
    _filed(store, brand=house + " Nine", **given)
    pid = "fragrances|0|quiet|EDP"
    _item(store, "straight", 19.0, HOST_C, brand=BETA, pid=pid, **given)
    asked = _question("straight", name, "")
    read = _written(house + " " + name, "straight")
    given = {**_parsed(asked, read, joint=" and "), "extra": (house,)}
    yield "asked_core_not_typed", store, price, asked, given


BY_WORDS = (
    "pack_word",
    "counterfeit",
    "title_names_other_house",
    "asked_core_short",
    "conc_mismatch",
    "audience_doubt",
    "no_candidate",
    "named_house_not_stored",
    "house_disagrees",
    "house_not_known",
    "asked_core_not_typed",
)


def rule_s17(mp, caplog, mod, case):
    ((store, price, ask, given),) = [
        found[1:] for found in _refused_by_words() if found[0] == case
    ]
    told, real = [], mod._choose

    def _noted(*args):
        try:
            return real(*args)
        except mod._Refused as refusal:
            told.append(refusal.reason)
            raise

    mp.setattr(mod, "_choose", _noted)
    for word in WORDS:
        _shown(_ask(mp, caplog, mod, store, ask, word, None, **given), price, word)
        told.clear()
        out = _ask(mp, caplog, mod, store, ask, word, **given)
        # the key finds two houses, and the word lists then refuse with this word
        assert told[:2] == ["house_ambiguous", case], (told, out.lines)
        _shown(out, price, word)


def rule_s18(mp, caplog, mod):
    # without the right listing there is no price, and where the word lists find two houses as well,
    # that doubt stands
    alone, _price = _two_houses(right=False)
    full, price = _two_houses(filed="EDP")
    ask = _question("straight")
    for word in WORDS:
        for store, today, want in (
            (alone, "no_candidate", "no_candidate"),
            (full, price, "house_ambiguous"),
        ):
            _shown(_ask(mp, caplog, mod, store, ask, word, None), today, word)
            _shown(_ask(mp, caplog, mod, store, ask, word), want, word)


def rule_s19(mp, caplog, mod):
    # the second look reads what is read without the switch, behind the two wider searches
    for case, given in AMONG.items():
        store, _price = _two_houses(**given)
        for word in WORDS:
            off, out = (
                _ask(mp, caplog, mod, store, _question("straight"), word, on)
                for on in (None, "true")
            )
            asked, today = _asked(out.client), _asked(off.client)
            assert len(today) == 6 and asked[2:] == today, (case, word, asked)
            assert _searched(out.client)[:2] == _both("alpha ember nine testhouse")


def rule_s20(mp, caplog, mod):
    # the count: here the word lists find the right listing too, and shop and price are the same
    store, price = _two_houses(page="")
    for on in (None, "true"):
        out = _ask(mp, caplog, mod, store, _question("straight"), "dry", on)
        _shown(out, price, on)
        said = [_fields(text) for text in out.keys]
        assert said == [_says("served", "served", "1", "0")], (on, out.keys)


def rule_s21(mp, caplog, mod):
    # an early read gives the answer of the step's own read
    _set(mp, SIGN_SWITCH, "true")
    ask = _question("straight")
    for word, given in itertools.product(WORDS, AMONG.values()):
        _mode(mp, word)
        store, price = _two_houses(**given)
        got = _early_and_step(
            mp, caplog, mod, store, lambda: [_pd(ask), _pd(OTHER)], ask
        )
        assert got == ("served", price["retailer"]), (word, given)


# ---------------------------------------------------------------------------
# the words with a sign inside
# ---------------------------------------------------------------------------

ACCENT, ARABIC = chr(0xE9), chr(0x639)
#: a text, and the words with a sign inside that are read in it
SIGNED = {
    "": [],
    "Ember Nine": [],
    "L'Ember Nine": ["L'Ember"],
    "Quiet L'Ember D'Ayr": ["L'Ember", "D'Ayr"],
    "a'b": ["a'b"],
    "a' 'b": [],
    "'Ember' Nine'": [],
    "'L'Ember'": ["L'Ember"],
    "''L'Ember''Nine''": ["L'Ember"],
    "Ember'n'Ayr's": ["Ember'n'Ayr's"],
    "9'12 No5's": ["9'12", "No5's"],
    # an underscore is no letter: a word may begin behind it, and ends in front of it
    "Quiet_L'Ember_Nine's": ["L'Ember", "Nine's"],
    "_'Ember L'_Ember": [],
    "%sl'Emb%sr" % (ACCENT, ACCENT): ["%sl'Emb%sr" % (ACCENT, ACCENT)],
    "Ember%s'%sNine" % (ACCENT, ARABIC): ["Ember%s'%sNine" % (ACCENT, ARABIC)],
    ARABIC + "'": [],
    "L-Ember's (D'Ayr)": ["Ember's", "D'Ayr"],
}


def rule_s22(mp, caplog, mod):
    for text, words in SIGNED.items():
        assert mod._SIGNED_RE.findall(text) == words, ascii(text)


#: one word of so many letters, and the most seconds for it
LETTERS, SECONDS = 8000, 0.1


def rule_s23(mp, caplog, mod):
    for letter in ("a", "1"):  # a word of digits too
        spent = []
        for _ in range(3):
            began = time.perf_counter()
            assert mod._SIGNED_RE.findall(letter * LETTERS) == []
            spent.append(time.perf_counter() - began)
        note = "%d times %s took %.4f seconds" % (LETTERS, letter, min(spent))
        assert min(spent) < SECONDS, note


# ---------------------------------------------------------------------------
# without the switch, and how often a question is judged
# ---------------------------------------------------------------------------


def rule_s24(mp, caplog, mod):
    # without the switch: where the store key finds two houses the word lists answer, as without the
    # key
    store, _price = _shelf(("straight",))
    _filed(store, pid="fragrances|gallery+testshop|alpha-lember-nine-testhouse|-")
    name = NAME + " Natural"
    price = _item(store, "straight", 20.0, HOST_C, name=name, page="", days=0.5)
    for word in (None, *WORDS):
        out = _ask(mp, caplog, mod, store, _question("straight"), word, None)
        _shown(out, price, word)
        assert out.keys == [], word


def rule_s25(mp, caplog, mod):
    # one second look at most, and one more only where the reading by the key fails in it: that one is
    # by the word lists
    from app.services import stored_price_key as reading

    looks, made, judge, make = [], [], mod._judge_slot, reading.KeyReading

    def _judged(*args):
        looks.append(sorted({"again", "key_fault"} & args[3].keys()))
        return judge(*args)

    def _fails_at(number):
        def _make(*args, **kw):
            made.append(1)
            if len(made) == number:
                raise RuntimeError("Testhouse")
            return make(*args, **kw)

        return _make

    five = [("backtick", 24.0, host) for host in SHOPS[1:]]
    store, price = _shelf(("straight",), *five, page="")
    mp.setattr(mod, "_judge_slot", _judged)
    for word in WORDS:
        for number, want, lines in (
            (0, [[], ["again"]], []),
            (1, [[], ["key_fault"]], [FAULT]),
            (2, [[], ["again"], ["again", "key_fault"]], [FAULT]),
        ):
            looks.clear()
            made.clear()
            with mp.context() as m:
                m.setattr(reading, "KeyReading", _fails_at(number))
                out = _ask(m, caplog, mod, store, _question("straight"), word)
            _shown(out, price, (word, number))
            assert (looks, out.keys) == (want, lines), (word, number, looks)


def rule_s26(mp, caplog, mod):
    # every sign is the straight one, so nothing reads otherwise: the word lists answer at once, with
    # the switch and without it, and where they refuse, their own word stands
    pid = "fragrances|gallery+testshop|alpha-lember-nine-testhouse|-"
    for column in ("EDP", None):
        store = Store()
        price = _item(store, "straight", page="", strength_column=column)
        _filed(store, pid=pid)
        for word, on in itertools.product(WORDS, (None, "true")):
            out = _ask(mp, caplog, mod, store, _question("straight"), word, on)
            _shown(out, price if column else "conc_mismatch", (column, word, on))
            assert len(_searched(out.client)) == 2, (column, word, on)


def rule_s27(mp, caplog, mod):
    # every sign is the straight one, and only the wider words find the two other listings
    store = Store()
    price = _item(store, "straight")
    _filed(store)
    given = {"name": NAME + " Natural", "page": "", "pid": "fragrances|0|quiet|EDP"}
    _item(store, "straight", 20.0, HOST_C, days=0.5, **given)
    for word, on in itertools.product(WORDS, (None, "true")):
        out = _ask(mp, caplog, mod, store, _question("straight"), word, on)
        _shown(out, price, (word, on))
        assert out.keys == [], (word, on)


#: a name with a short part: the stored signs that are found, without the switch and with it
SHORT = "Ba?Yo Nine"
SHORT_FOUND = {
    **dict.fromkeys(("curly", "backtick", "space"), ALL),
    **dict.fromkeys(("straight", "none"), ALIKE),
    "page code": {"page code"},
}


def rule_s28(mp, caplog, mod):
    # it is asked as without the switch
    for typed, stored in itertools.product(SIGNS, SIGNS):
        store, price = _shelf((stored,), name=SHORT)
        want = price if stored in SHORT_FOUND[typed] else "no_candidate"
        ask = _question(typed, SHORT)
        _as_absent(mp, caplog, mod, store, ask, want, (typed, stored))
    # and so is a question that the app itself took apart, and one for men
    for name in (SHORT, SHORT + " for Men"):
        for typed, stored in itertools.product(("straight", "curly"), SIGNS):
            store, price = _shelf((stored,), name=name)
            want = price if stored in SHORT_FOUND[typed] else "no_candidate"
            ask, own = _question(typed, name), _written(name, typed)
            for given in ({}, _parsed(ask, own, BRAND_A, joint=" and ")):
                note = (typed, stored, name, bool(given))
                _as_absent(mp, caplog, mod, store, ask, want, note, **given)
    # it is asked once: a refusal of today, too many shops, is no reason to look again
    for typed, stored in itertools.product(("curly", "backtick"), ("curly", "backtick", "page code")):
        store, _price = _shelf(*[(stored, 24.0, host) for host in SHOPS], name=SHORT)
        _as_absent(mp, caplog, mod, store, _question(typed, SHORT), "too_many", (typed, stored))


def rule_s29(mp, caplog, mod):
    # every part is short: typed with a page code its number is searched for, and typed with a sign that
    # leaves no word to search for it is refused, also with the switch
    name, known = "Ba?Yo Zu?Ka", {"extra": (KNOWN,)}
    for typed, stored in itertools.product(SIGNS, SIGNS):
        store, price = _shelf((stored,), name=name, house=KNOWN)
        want = price if stored in SHORT_FOUND[typed] else "no_candidate"
        if typed in ("curly", "backtick", "space"):
            want = "asked_core_short"
        ask = _question(typed, name, KNOWN)
        _as_absent(mp, caplog, mod, store, ask, want, (typed, stored), **known)


def rule_s30(mp, caplog, mod):
    # every stored sign is the straight one, and the question alone reads otherwise: the word lists
    # answer as without the switch, also where they then have another price or none, and also where
    # they would refuse with a word of their own (the empty strength column)
    pid = "fragrances|gallery+testshop|alpha-lember-nine-testhouse|-"
    for third, column in itertools.product((False, True), ("EDP", None)):
        store, _price = _shelf(("straight",), page="", strength_column=column)
        _filed(store, pid=pid)
        want = "no_candidate"
        if third:
            want = _item(store, "straight", 20.0, HOST_C, name="L Ember Nine", days=0.5)
        for typed, word in itertools.product(("curly", "backtick"), WORDS):
            for on in (None, "true"):
                out = _ask(mp, caplog, mod, store, _question(typed), word, on)
                _shown(out, want, (third, column, typed, word, on))
                assert out.keys == [], (third, column, typed, word, on)


def rule_s31(mp, caplog, mod):
    # a short part beside a longer word, and more products than the bound hold the part of that one
    mp.setattr(mod, "SV0_PRODUCT_ROWS_LIMIT", 6)
    name = "Ba?Yo Embers"
    for typed, stored in itertools.product(("curly", "backtick", "page code", "straight"), SIGNS):
        store, price = _shelf((stored,), name=name, house=KNOWN)
        for n in range(6):
            title = "%s Ember Row%d EDP 100ml" % (BETA, n)
            store.product("fragrances|beta+testhouse|ember-%d|EDP" % n, BETA, title)
        want = price if stored in SHORT_FOUND[typed] else "no_candidate"
        for house in ("", KNOWN):
            ask, note = _question(typed, name, house), (typed, stored, house)
            _as_absent(mp, caplog, mod, store, ask, want, note, extra=(KNOWN,))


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


@pytest.mark.parametrize("case", AMONG)
def test_s16_two_houses(monkeypatch, caplog, case):
    """S16 RED: the price is the one without the switch, and no other listing's."""
    _hold(rule_s16, monkeypatch, caplog, case)


@pytest.mark.parametrize("case", BY_WORDS)
def test_s17_every_other_word_of_the_word_lists(monkeypatch, caplog, case):
    """S17 RED: a refusal by the word lists takes no answer of today away, whatever its word."""
    _hold(rule_s17, monkeypatch, caplog, case)


def test_s18_two_houses_by_the_word_lists_too(monkeypatch, caplog):
    """S18 CONTROL: that doubt stands, and so does the word where there is no price."""
    _hold(rule_s18, monkeypatch, caplog)


def test_s19_the_reads_of_the_second_look(monkeypatch, caplog):
    """S19 RED: those of the question without the switch."""
    _hold(rule_s19, monkeypatch, caplog)


def test_s20_dry_counts_the_same_price(monkeypatch, caplog):
    """S20 RED: the count's line says served, by the same shop at the same price."""
    _hold(rule_s20, monkeypatch, caplog)


def test_s21_the_early_read_of_two_houses(monkeypatch, caplog):
    """S21 RED: the same answers from an early read."""
    _hold(rule_s21, monkeypatch, caplog)


def test_s22_the_words_with_a_sign_inside(monkeypatch, caplog):
    """S22 CONTROL: what is read as one, written out."""
    _hold(rule_s22, monkeypatch, caplog)


def test_s23_a_very_long_word(monkeypatch, caplog):
    """S23 RED: it is read at once. The bound is far from the time on either side."""
    _hold(rule_s23, monkeypatch, caplog)


def test_s24_two_houses_without_the_switch(monkeypatch, caplog):
    """S24 CONTROL: the answer of the word lists, with the store key and without it."""
    _hold(rule_s24, monkeypatch, caplog)


def test_s25_how_often_a_question_is_judged(monkeypatch, caplog):
    """S25 CONTROL: once more, and again only after a fault of the reading in that second look."""
    _hold(rule_s25, monkeypatch, caplog)


def test_s26_two_houses_where_nothing_reads_otherwise(monkeypatch, caplog):
    """S26 CONTROL: one look, and the answer or the word of the word lists."""
    _hold(rule_s26, monkeypatch, caplog)


def test_s27_the_wider_words_alone(monkeypatch, caplog):
    """S27 RED: where every sign is the straight one, the answer is the one without the switch too."""
    _hold(rule_s27, monkeypatch, caplog)


def test_s28_a_name_with_a_short_part(monkeypatch, caplog):
    """S28 RED: six ways to type it against six to store it: answers, lines and reads as without it."""
    _hold(rule_s28, monkeypatch, caplog)


def test_s29_no_part_to_search_for(monkeypatch, caplog):
    """S29 RED: the same where every part is short, also where the question is then refused."""
    _hold(rule_s29, monkeypatch, caplog)


def test_s30_the_question_alone_reads_otherwise(monkeypatch, caplog):
    """S30 RED: two houses, and the word lists answer the question as it was typed."""
    _hold(rule_s30, monkeypatch, caplog)


def test_s31_a_short_part_and_too_many_products(monkeypatch, caplog):
    """S31 RED: the same beside a word whose part too many products hold."""
    _hold(rule_s31, monkeypatch, caplog)
