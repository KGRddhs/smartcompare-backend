"""SV0-APOSTROPHE: whatever apostrophe a name is typed or stored with (rows S01 to S50).

ENABLE_SV0_APOSTROPHE ("true", "1", "yes" or "on"; any other word is off) is read per question, and
only where the store key reads it (ENABLE_KB_KEY_SERVE). Shops write a name with a straight sign, a
curly one, a backtick, a page code or none, and phones type the curly one. On, the step
(app/services/stored_price_fallback.py) reads each of them as the straight one, in the question and
in the stored brands and titles, and first searches for the part of a word that every spelling
holds. After a refusal that says nothing of the perfume it asks once more as without the switch
(S04 and S05). A doubt that a listing in another spelling brings stands (S06). Where the store key
finds two houses the word lists answer, and only as without the switch (S16, S17, S19 to S21, S24,
S27, S30); a second house that they find too stands (S18).
A question in which the searched part of a word has fewer than three letters or digits is asked as
without the switch (S28, S29, S31).
It asks once more, too, where one of the last checks refuses the one listing that would be shown (S32
to S39, S46), where the name is one word only with one sign (S41, S42), and where the wider words match
too many products (S43, S44). One line tells the word that led to it (S40). It asks once where nothing
reads otherwise (S45), and where the price it found is too far from the others (S47, S49); one that a last
check refuses is no such price (S48). After a fault of the order that doubt is not asked (S50).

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
import threading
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
    _again,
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
    Held,
    _at_once,
    _flow,
    _hidden,
    _Loud,
)
from tests.test_sv0_lowest_first import LOWEST_SWITCH, _numbers, _set
from tests.test_sv0_match import (  # the step's harness (invented rows only)
    BRAND_A,
    CLEARED_ENV,
    HOST_A,
    HOST_B,
    HOST_C,
    KNOWN,
    MONO,
    NOW,
    OTHER,
    SWITCH,
    FakeClient,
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
from tests.test_sv0_price_life import LATE, LIFE_SWITCH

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
    now=NOW,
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
    store.offer(pid + "|100", host, url, amount=amount, days=days, now=now)
    return _price_f(amount=amount, host=host, url=url, title=title, days=days, now=now)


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
    return _go(mp, caplog, mod, word, store, looks=True, **kw)


def _shown(out, want, note=None, again=()):
    """The price that is shown, or the word of a product without one. ``again``: the words that led to a
    second look, each told by a line."""
    if isinstance(want, str):
        assert (out.r0, out.pd[0]["price"]) == (want, None), (note, out.lines)
    else:
        assert out.r0 == "served", (note, out.lines, out.keys)
        _served(out, 0, want)
    assert out.warnings == [] and out.errors == [], note
    assert out.again == list(again), (note, "second looks", out.again)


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
            seen.append((_snap(out.pd), out.reasons(), out.lines, out.keys, out.again, *reads))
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


#: the typed and the stored signs with which the house reads otherwise with one sign: the word that then
#: leads to a second look
HOUSE_LOOKS = {
    **dict.fromkeys(itertools.product(("curly", "backtick"), ("space",)), "house_not_known"),
    **dict.fromkeys(itertools.product(("space",), ("curly", "backtick", "page code")), "house_not_known"),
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
                again = HOUSE_LOOKS.get((typed, stored)) if on and case == "the house" else None
                again = [again] if again else []
                if stored in found:
                    _shown(out, price, note, again)  # with the title that the shop wrote
                assert (out.keys, out.again) == ([], again), note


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
                _shown(out, "too_many", (given, ask, on), ["too_many"] if on and ask == curly else [])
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


#: the word that leads to the second look, for each of these cases
LED = {
    "too many shops: another title": "too_many",
    "too many shops: another product": "too_many",
    "a gender: curly": "raw_slot_mismatch",
    "a gender: straight": "raw_slot_mismatch",
    "a set": "key_open",
    "a set of two houses": "key_open",
    "a house in one word": "raw_slot_mismatch",
    "a brand that is part of the strength": "key_open",
    "a typed house": "named_house_not_stored",
    "a house that was not typed": "house_not_known",
    "a house by the app's reading": "house_disagrees",
    "a house in the name by the app's reading": "asked_core_not_typed",
}


def rule_s04(mp, caplog, mod):
    for case, store, price, ask, given in _back():
        off = _ask(mp, caplog, mod, store, ask, on=None, **given)
        _shown(off, price, case)
        out = _ask(mp, caplog, mod, store, ask, **given)
        _shown(out, price, case, [LED[case]])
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
        _shown(out, "no_candidate", on, ["key_open"] if on else [])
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
            _shown(out, want, (more, on), ["too_many"] if on and more else [])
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
        again = ["too_many"] if len(store.offers) > 1 else []
        got = _early_and_step(
            mp, caplog, mod, store, lambda ask=ask: [_pd(ask), _pd(OTHER)], ask, again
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


NEW = ("_alike", "_wide", "_ask_or_why", "_asked_alike", "_one_sign", "_once_more", "_of_one_listing", "_say_again")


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
        out = _go(mp, caplog, mod, "apply", store, looks=True, explicit_pair=pair, **fresh)
        _served(out, 0, first)
        if on:
            _served(out, 1, second)
        else:
            assert (out.r1, out.pd[1]["price"]) == ("no_candidate", None)
        assert out.keys == [] and out.warnings == []
        assert out.again == (["too_many"] if on else []), ("second looks", out.again)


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
            _shown(out, price, (word, on), ["key_open"] if on else [])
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
        _shown(out, price, word, ["key_open"])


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
            again = ["house_not_known"] if store is alone else []
            _shown(_ask(mp, caplog, mod, store, ask, word), want, word, again)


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
    for on in ("true", None):
        out = _ask(mp, caplog, mod, store, _question("straight"), "dry", on)
        assert out.keys[0].startswith("[SV0K] r0=served k0=served same0=1 unsaid0=0 "), (on, out.keys)
        _shown(out, price, on, ["key_open"] if on else [])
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
            mp, caplog, mod, store, lambda: [_pd(ask), _pd(OTHER)], ask, ["key_open"]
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
        for number, want, lines, again in (
            (0, [[], ["again"]], [], ["too_many"]),
            (1, [[], ["key_fault"]], [FAULT], []),
            # the word that led away from the first look, and the fault behind it
            (2, [[], ["again"], ["again", "key_fault"]], [FAULT], ["too_many"]),
        ):
            looks.clear()
            made.clear()
            with mp.context() as m:
                m.setattr(reading, "KeyReading", _fails_at(number))
                out = _ask(m, caplog, mod, store, _question("straight"), word)
            _shown(out, price, (word, number), again)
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
        _shown(out, price, (word, on), ["key_open"] if on else [])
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
                _shown(out, want, (third, column, typed, word, on), ["key_open"] if on else [])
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
# once more after a refusal that speaks of one listing and not of the perfume
# ---------------------------------------------------------------------------

#: what a last check has against a listing, and the word for it
ONE_LISTING = {"live": "live_refused_same_shop", "size": "title_size", "page": "not_showable"}
OWN_READ = [(0,)]  # the step has read the store itself


def _against(store, check, sign="backtick", amount=24.0, host=HOST_B, **given):
    """A listing that the wider words find and that this last check refuses."""
    _item(store, sign, amount, host, **given)
    if check == "size":
        store.products[-1]["name"] = store.products[-1]["name"].replace("100ml", "50ml")
    if check == "page":
        url = store.offers[-1]["canonical_url"]
        store.offers[-1]["canonical_url"] = url.replace("/products/", "/collections/")


def _found_live(ask, host=None):
    """The product data; the live search found the perfume at this shop, sold out."""
    price = _hidden("https://%s/products/x" % host, host) if host else None
    return [_pd(ask, price=price), _pd(OTHER)]


def _one_refused(check, days=1.0, **given):
    """The listing as it was typed, and the same one in another spelling, read last, that this check
    refuses. The store, the price of today and the product data."""
    store = Store()
    price = _item(store, "straight", page="", days=days, **given)
    _against(store, check, page="", days=0.5, **given)
    return store, price, _found_live(_question("straight"), HOST_B if check == "live" else None)


def _by_early(mp, caplog, mod, store, ask, pd, *, again=(), handed=False, now=NOW, extra=()):
    """The same comparison with an early read and without one: the same product data, the same lines.
    ``handed``: the early answer is not used, and the step reads itself. What is shown, or the word."""

    async def _begin(products, **given):
        mp.setattr(mod, "SV0_EXTRA_HOUSES", tuple(extra))
        return mod.begin_early_read(products, **given)

    seen = []
    for early in ("true", None):
        out = _flow(
            mp,
            caplog,
            mod,
            pd=copy.deepcopy(pd),
            products=[_prod(ask), _vision()],
            pair=(ask, OTHER),
            store=store,
            begin=_begin,
            early=early,
            clock={"t": MONO + (now - NOW).total_seconds()},
        )
        seen.append(out)
    first, own = seen
    assert (_snap(first.pd), first.lines) == (_snap(own.pd), own.lines), (first.lines, own.lines)
    assert first.warnings == own.warnings, (first.warnings, own.warnings)
    assert _again(first.warnings) == list(again), first.warnings
    used = "1 0 1 0 0 0 0" if handed else "1 1 0 0 0 0 0"
    assert (first.step, first.count) == (OWN_READ if handed else [], used), (first.step, first.counts)
    word = first.reasons[0]
    return first.pd[0]["price"] if word.startswith("served") else word


def rule_s32(mp, caplog, mod, check):
    # without the order, and while it counts: the price without the switch, by the lines and the reads
    # that it has without it
    store, price, pd = _one_refused(check)
    ask, word = _question("straight"), ONE_LISTING[check]
    for key, lowest in itertools.product(WORDS, (None, "dry")):
        _set(mp, LOWEST_SWITCH, lowest)
        off = _ask(mp, caplog, mod, store, ask, key, None, pd=pd)
        _shown(off, price, (key, lowest))
        numbers = _numbers(caplog)
        out = _ask(mp, caplog, mod, store, ask, key, pd=pd)
        _shown(out, price, (key, lowest), [word])
        assert _snap(out.pd) == _snap(off.pd), (key, lowest)
        assert (out.keys, _numbers(caplog)) == ([], numbers), (key, lowest, out.keys)
        asked, today = _asked(out.client), _asked(off.client)
        assert len(asked) > len(today) and asked[-len(today) :] == today, (key, lowest, asked)
        # the live result is known at the step alone: such an early answer is not used
        got = _by_early(mp, caplog, mod, store, ask, pd, again=[word], handed=check == "live")
        assert got == price, (key, lowest, got)


def rule_s33(mp, caplog, mod, check):
    # the order goes on to the next price itself, in one look
    store, price, pd = _one_refused(check)
    ask = _question("straight")
    _set(mp, LOWEST_SWITCH, "apply")
    for key in WORDS:
        out = _ask(mp, caplog, mod, store, ask, key, pd=pd)
        _shown(out, price, key)
        assert len(_searched(out.client)) == 2, (key, _searched(out.client))
        assert _by_early(mp, caplog, mod, store, ask, pd) == price, key


def rule_s34(mp, caplog, mod):
    # the order: the first price has the title of another size, and the live result rules out the next
    # one. The word is then the one of the first price, and an early answer is not used all the same
    store, ask = Store(), _question("straight")
    price = _item(store, "straight", page="", days=9.0, now=LATE)
    _against(store, "size", amount=23.0, page="", days=0.5, now=LATE)
    _item(store, "curly", 24.0, HOST_C, name=NAME, page="", pid="fragrances|0|lember-nine|EDP", days=0.6, now=LATE)
    pd = _found_live(ask, HOST_C)
    _set(mp, LIFE_SWITCH, "true")
    for key, lowest in itertools.product(WORDS, (None, "dry", "apply")):
        _set(mp, LOWEST_SWITCH, lowest)
        for on, again in ((None, []), ("true", ["title_size"])):
            out = _ask(mp, caplog, mod, store, ask, key, on, pd=pd, now=LATE)
            assert out.r0 == "served_old", (key, lowest, on, out.lines)
            assert (out.pd[0]["price"], out.again) == (price, again), (key, lowest, on)
        got = _by_early(mp, caplog, mod, store, ask, pd, again=again, handed=lowest == "apply", now=LATE)
        assert got == price, (key, lowest, got)


def _far_beside(check):
    """Read last: a price that this check refuses. Without it the two others, read much earlier, are too
    far from each other. The store, the price as it was typed and the product data."""
    store = Store()
    _against(store, check, amount=30.0, page="", days=0.1)
    price = _item(store, "straight", 24.0, HOST_A, page="", days=3.0)
    pid = "fragrances|0|lember-nine|EDP"
    _item(store, "backtick", 37.0, HOST_C, page="", pid=pid, days=3.1)
    return store, price, _found_live(_question("straight"), HOST_B if check == "live" else None)


def rule_s35(mp, caplog, mod, check):
    # the order has come to a price and has passed it over as too far: that doubt stands, although the
    # word is the one of the refused price in front of it. Where the order does not answer, no other
    # price was asked, and the one without the switch is shown
    store, price, pd = _far_beside(check)
    ask, word = _question("straight"), ONE_LISTING[check]
    for key, lowest in itertools.product(WORDS, ("apply", None, "dry")):
        _set(mp, LOWEST_SWITCH, lowest)
        want, again = (word, []) if lowest == "apply" else (price, [word])
        out = _ask(mp, caplog, mod, store, ask, key, None, pd=pd)
        _shown(out, price, (key, lowest))
        out = _ask(mp, caplog, mod, store, ask, key, pd=pd)
        got = out.pd[0]["price"] if out.r0 == "served" else out.r0
        assert (got, out.again) == (want, again), (key, lowest, out.lines)
        handed = check == "live" and lowest != "apply"
        got = _by_early(mp, caplog, mod, store, ask, pd, again=again, handed=handed)
        assert got == want, (key, lowest, got)


def rule_s36(mp, caplog, mod, check):
    # the count: every field of its line as without the switch. The first look has met a listing for
    # men as well, the second has not
    store, _price, pd = _one_refused(check)
    given = {"name": NAME + " for Men", "page": "", "days": 1.2}
    _item(store, "backtick", 26.0, HOST_C, **given)
    ask = _question("straight")
    for lowest in (None, "dry"):
        _set(mp, LOWEST_SWITCH, lowest)
        off = _ask(mp, caplog, mod, store, ask, "dry", None, pd=pd)
        assert [_fields(text) for text in off.keys] == [_says("served", "served", "1", "0")], off.keys
        out = _ask(mp, caplog, mod, store, ask, "dry", pd=pd)
        assert [_fields(text) for text in out.keys] == [_fields(off.keys[0])], (lowest, out.keys)
        assert out.again == [ONE_LISTING[check]] and off.again == [], (lowest, out.again)
        asked, today = _asked(out.own), _asked(off.own)
        assert asked[-len(today) :] == today and _asked(out.client) == _asked(off.client), lowest


def rule_s37(mp, caplog, mod):
    # nothing of the first look is left behind the second one: no line of the order where the second look
    # has found no price ...
    ask = _question("straight")
    for check, key, lowest in itertools.product(("live", "size"), WORDS, ("dry", "apply")):
        store = Store()
        _item(store, "straight", page="", days=9.0, now=LATE)
        _against(store, check, page="", days=0.5, now=LATE)
        pd = _found_live(ask, HOST_B if check == "live" else None)
        _set(mp, LOWEST_SWITCH, lowest)
        for on, again in ((None, []), ("true", [ONE_LISTING[check]])):
            out = _ask(mp, caplog, mod, store, ask, key, on, pd=pd, now=LATE)
            assert (out.r0, out.again) == ("age", again), (check, key, lowest, on, out.lines)
            assert (out.keys, _numbers(caplog)) == ([], []), (check, key, lowest, on, _numbers(caplog))
    # ... and no number of the count where the question as it was typed is refused before any read
    _set(mp, LOWEST_SWITCH, None)
    given = {"name": "D?Ayr", "house": KNOWN, "page": ""}
    store = Store()
    _against(store, "size", "straight", **given)
    _item(store, "backtick", 26.0, HOST_C, **{**given, "name": "D?Ayr for Men"})
    out = _ask(mp, caplog, mod, store, _question("curly", "D?Ayr", KNOWN), "dry", extra=(KNOWN,))
    short = "asked_core_short"
    assert [_fields(text) for text in out.keys] == [_says(short, short, held=(0, 0, 0))], out.keys
    assert out.again == ["title_size"], out.again


def rule_s38(mp, caplog, mod, check):
    # the most reads of one question: five shops in both looks, one of them with two listings, and more
    # products than the bound for the wider words
    mp.setattr(mod, "SV0_PRODUCT_ROWS_LIMIT", 9)
    store, ask = Store(), _question("straight", house=KNOWN)
    _against(store, check, house=KNOWN, days=0.5)
    prices = {}
    for n, host in enumerate((HOST_B, HOST_A, *SHOPS[2:5])):
        prices[host] = _item(store, "straight", 24.5 + n / 4, host, house=KNOWN, days=0.9 + n / 10)
    for n in range(9):
        title = "%s Ember Nine Row%d EDP 100ml" % (BETA, n)
        store.product("fragrances|beta+testhouse|ember-nine-%d|EDP" % n, BETA, title)
    pd, known = _found_live(ask, HOST_B if check == "live" else None), {"extra": (KNOWN,)}
    for key, lowest in itertools.product(WORDS, (None, "dry", "apply")):
        _set(mp, LOWEST_SWITCH, lowest)
        looks = [ONE_LISTING[check]] if lowest != "apply" else []
        for on, reads in ((None, 10), ("true", 23 if looks else 13)):
            out = _ask(mp, caplog, mod, store, ask, key, on, pd=pd, **known)
            _shown(out, prices[HOST_A], (key, lowest, on), looks if on else [])
            assert len(out.client.queries) == reads, (key, lowest, on, len(out.client.queries))


def rule_s39(mp, caplog, mod):
    # the step waits for an early read whose answer it then does not use: it reads itself in what is left
    # of the bound, and where nothing is left the word is the one of a read that failed
    store, price, pd = _one_refused("live")
    ask, real = _question("straight"), mod._wait_early
    _set(mp, SIGN_SWITCH, "true")
    _mode(mp, "apply")
    for spent, want, step in ((0.0, price, OWN_READ), (0.4, price, OWN_READ), (1.5, "read_failed", [])):
        held, clock = Held(), {"t": MONO}

        async def _waits(*args, held=held, clock=clock, spent=spent):
            held.let_go()
            got = await real(*args)
            clock["t"] += spent
            return got

        with mp.context() as m:
            m.setattr(mod, "_wait_early", _waits)
            given = {"products": [_prod(ask), _vision()], "pair": (ask, OTHER), "store": store}
            given.update(hold={0: held}, between=_at_once, clock=clock)
            out = _flow(m, caplog, mod, pd=copy.deepcopy(pd), **given)
        got = out.pd[0]["price"] if out.reasons[0] == "served" else out.reasons[0]
        assert (got, out.step) == (want, step), (spent, out.lines, out.step)
        assert _again(out.warnings) == (["live_refused_same_shop"] if step else []), out.warnings
        assert out.count == "1 0 0 1 0 0 0", (spent, out.counts)


def rule_s40(mp, caplog, mod):
    # the line of a second look: one for each question whose answer came from one, where it is settled
    name, word = "Quiet D?Harbour", "title_size"
    store, prices = Store(), []
    for given in ({}, {"name": name, "house": BETA}):
        prices.append(_item(store, "straight", page="", **given))
        _against(store, "size", page="", days=0.5, **given)
    pair = _question("straight"), _question("straight", name, BETA)
    given = {"products": [_prod(ask) for ask in pair]}
    _set(mp, SIGN_SWITCH, "true")

    def _pds():
        return [_pd(ask) for ask in pair]

    for key in (*WORDS, "dry"):
        out = _go(mp, caplog, mod, key, store, looks=True, pd=_pds(), explicit_pair=pair, **given)
        for i, price in enumerate(prices):
            _served(out, i, price)
        assert (out.again, len(out.keys)) == ([word] * 2, int(key == "dry")), (key, out.again)
    _mode(mp, "apply")
    out = _flow(mp, caplog, mod, pd=_pds(), pair=pair, store=store, **given)
    assert (out.reasons, out.step, _again(out.warnings)) == (("served",) * 2, [], [word] * 2)
    # an early read that looked twice and is not used: the question is another one at the step
    out = _flow(
        mp,
        caplog,
        mod,
        pd=_pds(),
        pair=pair,
        store=store,
        change=lambda *_: _set(mp, SIGN_SWITCH, None),
        **given,
    )
    assert (out.reasons, out.count) == (("served",) * 2, "2 0 0 0 2 0 0"), out.lines
    assert out.warnings == [], out.warnings
    # a count whose time ends in the second look has no answer
    store, _price, pd = _one_refused("live")
    ask, own = _question("straight"), FakeClient(store, raising={("kb_products", 3): TimeoutError()})
    out = _ask(mp, caplog, mod, store, ask, "dry", pd=pd, own=own)
    want = _says("served", "timeout", fault="TimeoutError")
    assert [_fields(text) for text in out.keys] == [want], out.keys
    assert out.again == [], out.again


# ---------------------------------------------------------------------------
# a name of one word only with one sign, and too many products for the wider words
# ---------------------------------------------------------------------------

SHORT_WORD = "asked_core_short"
ONE_WORD = "L?Ember", "Ember?s", "D?Harbour", "Ember?Nine"
OWN_SHOP = "testhouseknown.example"  # the shop of the known house


def rule_s41(mp, caplog, mod):
    # typed with a sign that is not the straight one, such a name has two words; the house is on no list
    for name, typed, stored in itertools.product(
        ONE_WORD, ("curly", "backtick"), ("straight", "curly", "backtick", "page code")
    ):
        store, price = _shelf((stored,), name=name)
        ask, note = _question(typed, name), (name, typed, stored)
        for word in WORDS:
            _shown(_ask(mp, caplog, mod, store, ask, word, None), price, note)
            _shown(_ask(mp, caplog, mod, store, ask, word), price, note, [SHORT_WORD])
    for lowest in (None, "dry", "apply"):  # by an early read too
        _set(mp, LOWEST_SWITCH, lowest)
        got = _by_early(mp, caplog, mod, store, ask, _found_live(ask), again=[SHORT_WORD])
        assert got == price, lowest
    _set(mp, LOWEST_SWITCH, None)
    # the known house was not typed, also where a second house has the word; and where it was typed there
    # is nothing to look for again
    known = {"extra": (KNOWN, BETA)}
    for name, typed, other in itertools.product(ONE_WORD, ("curly", "backtick"), (False, True)):
        store, price = _shelf((typed, 25.0, OWN_SHOP if other else HOST_A), name=name, house=KNOWN)
        if other:
            _item(store, "straight", 26.0, HOST_B, name="Quiet " + name, house=BETA)
        for house, again in (("", [SHORT_WORD]), (KNOWN, [])):
            ask, note = _question(typed, name, house), (name, typed, other, house)
            for word in WORDS:
                _shown(_ask(mp, caplog, mod, store, ask, word, None, **known), price, note)
                _shown(_ask(mp, caplog, mod, store, ask, word, **known), price, note, again)
        ask = _question(typed, name, "")
        given = {"again": [SHORT_WORD], "extra": known["extra"]}
        assert _by_early(mp, caplog, mod, store, ask, _found_live(ask), **given) == price, note


def _plain_names():
    """For each case whose refusal does not come of the one sign in the name: the question, the store, the
    price without the switch, the other houses that are known, and the other question."""
    # a house on no list with two signs, of which one word is a known house, and a plain name
    house, known = "L?Testhouse d?Alpha", (KNOWN, BETA, "Testhouse")
    for name, typed in itertools.product(("Quiet", "Harbour", "Ember"), ("curly", "backtick")):
        store, price = _shelf((typed,), name=name, house=house, page="")
        yield "a word of the house", _question(typed, name, house), store, price, known, OTHER
    # the known house in two words, and a plain name
    house, own = "L?Testhouse Alpha", "ltesthousealpha.example"
    known = (KNOWN, BETA, "L Testhouse Alpha")
    for name, typed in itertools.product(("Quiet", "Harbour", "Ember"), ("curly", "backtick")):
        store, price = _shelf((typed, 25.0, own), name=name, house=house, page="")
        yield "a house in two words", _question(typed, name, house), store, price, known, OTHER
    # the same house with a curly sign, and the name with the straight one: it was one word as typed
    house = _written(house, "curly")
    for name in ONE_WORD:
        store, price = _shelf(("straight", 25.0, own), name=name, house=house, page="")
        url = store.offers[-1]["canonical_url"].replace(CURLY, "")
        store.offers[-1]["canonical_url"] = price["url"] = url
        ask = _question("straight", name, house)
        yield "the sign of the house alone", ask, store, price, known, OTHER
    # a plain name, and another perfume that a shop files under that name as its brand
    house, known = "L?Testhouse", (KNOWN, BETA, "L Testhouse")
    for name, typed in itertools.product(("Quiet", "Harbour", "Ember"), ("curly", "backtick")):
        store, price = _shelf((typed,), name=name, house=house, page="")
        given = {"name": name + " Nine", "house": house, "brand": name, "page": ""}
        _item(store, "straight", 27.0, HOST_B, **given)
        yield "a brand that is the name", _question(typed, name, house), store, price, known, OTHER
    # the straight sign, and a curly one in the other question alone
    store, price = _shelf(("straight", 25.0, OWN_SHOP), name="L?Ember", house=KNOWN)
    _item(store, "backtick", 26.0, HOST_B, name="Quiet L?Ember", house=BETA)
    ask, other = _question("straight", "L?Ember", ""), _question("curly", "Quiet D?Harbour", BETA)
    yield "the sign of the other question", ask, store, price, (KNOWN, BETA), other


PLAIN_NAMES = (
    "a word of the house",
    "a house in two words",
    "the sign of the house alone",
    "a brand that is the name",
    "the sign of the other question",
)


def rule_s42(mp, caplog, mod, case):
    # that doubt stands, after one look
    shelves = [found[1:] for found in _plain_names() if found[0] == case]
    assert shelves, case
    for (ask, store, price, known, other), key in itertools.product(shelves, WORDS):
        given = {**_no_house(ask, other=other), "extra": known}
        _shown(_ask(mp, caplog, mod, store, ask, key, None, **given), price, (ask, key))
        out = _ask(mp, caplog, mod, store, ask, key, **given)
        _shown(out, SHORT_WORD, (ask, key))
        assert len(_searched(out.client)) == 2, (ask, key)


MANY = "Ember?s Quiets"
#: more products than the bound have both words: the typed and the stored signs with which the words as
#: they are with one sign do not find the listing, and the question reads otherwise than it was typed
NARROWED = set(itertools.product(("curly", "backtick", "page code"), ("backtick", "page code", "space")))
#: the stored signs that are found without the switch
MANY_FOUND = {
    **dict.fromkeys(("curly", "backtick", "space"), ALL),
    **dict.fromkeys(("straight", "none"), ALIKE),
    "page code": {"page code"},
}


def _many(stored, bound=6):
    """The perfume of the known house with this sign, or none, beside so many others with its words."""
    store, price = Store(), None
    if stored:
        price = _item(store, stored, name=MANY, house=KNOWN)
    for n in range(bound):
        title = "%s Ember Quiet Row%d EDP 100ml" % (BETA, n)
        store.product("fragrances|beta+testhouse|ember-quiet-%d|EDP" % n, BETA, title)
    return store, price


def rule_s43(mp, caplog, mod):
    mp.setattr(mod, "SV0_PRODUCT_ROWS_LIMIT", 6)
    known, none = {"extra": (KNOWN,)}, "no_candidate"
    for typed, stored in itertools.product(SIGNS, SIGNS):
        store, price = _many(stored)
        ask, note = _question(typed, MANY, ""), (typed, stored)
        today = price if stored in MANY_FOUND[typed] else none
        again = [none] if note in NARROWED else []
        wider = typed == "page code" and stored in ALIKE  # the switch alone finds it
        for word in WORDS:
            off = _ask(mp, caplog, mod, store, ask, word, None, **known)
            _shown(off, today, note)
            out = _ask(mp, caplog, mod, store, ask, word, **known)
            _shown(out, price if wider else today, note, again)
            if again:  # the searches of the second look are those without the switch
                assert len(_searched(out.client)) == 6, (note, _searched(out.client))
                assert _searched(out.client)[4:] == _searched(off.client), note
    store, price = _many("backtick")
    ask = _question("curly", MANY, "")
    given = {"again": [none], "extra": (KNOWN,)}
    assert _by_early(mp, caplog, mod, store, ask, _found_live(ask), **given) == price
    # by the name alone too many, and the id does not hold the name
    store = Store()
    price = _item(store, "backtick", name=MANY, house=KNOWN, pid="fragrances|0|nine|EDP")
    for n in range(6):
        title = "%s Ember Quiet Row%d EDP 100ml" % (BETA, n)
        store.product("fragrances|0|row%d|EDP" % n, BETA, title)
    for word in WORDS:
        _shown(_ask(mp, caplog, mod, store, ask, word, None, **known), price, word)
        _shown(_ask(mp, caplog, mod, store, ask, word, **known), price, word, [none])
    # the words as they are with one sign find another perfume alone
    store, price = _many("backtick")
    title = "%s Embers Quiets Dawn EDP 100ml" % BETA
    store.product("fragrances|beta+testhouse|dawn-embers-quiets|EDP", BETA, title)
    ask = _question("curly", MANY, "")
    for word in WORDS:
        _shown(_ask(mp, caplog, mod, store, ask, word, None, **known), price, word)
        _shown(_ask(mp, caplog, mod, store, ask, word, **known), price, word, [none])


def rule_s44(mp, caplog, mod):
    # a perfume that is not stored: within the bound of the search one look, and behind it too where the
    # question reads as it was typed
    known, none = {"extra": (KNOWN,)}, "no_candidate"
    for limit, typed, looks in ((None, SIGNS, 2), (6, ("straight", "none", "space"), 4)):
        with mp.context() as m:
            if limit:
                m.setattr(mod, "SV0_PRODUCT_ROWS_LIMIT", limit)
            for sign, word in itertools.product(typed, WORDS):
                store, _price = _many(None)
                out = _ask(m, caplog, mod, store, _question(sign, MANY, ""), word, **known)
                _shown(out, none, (limit, sign, word))
                assert len(_searched(out.client)) == looks, (limit, sign, _searched(out.client))


# ---------------------------------------------------------------------------
# where there is no second look, and what the first one leaves
# ---------------------------------------------------------------------------


def rule_s45(mp, caplog, mod):
    # nothing reads otherwise and the wider words find no product more: one look, and the word stands
    for check, word in ONE_LISTING.items():
        store = Store()
        _against(store, check, "straight", page="")
        ask = _question("straight")
        pd = _found_live(ask, HOST_B if check == "live" else None)
        for key, lowest in itertools.product(WORDS, (None, "dry", "apply")):
            _set(mp, LOWEST_SWITCH, lowest)
            for on in (None, "true"):
                out = _ask(mp, caplog, mod, store, ask, key, on, pd=pd)
                assert (out.r0, out.again) == (word, []), (check, key, lowest, on, out.again)
                assert len(_searched(out.client)) == 2, (check, key, lowest, on)


def rule_s46(mp, caplog, mod):
    # an early read: nothing of the first look answers for the second one (a) ...
    ask = _question("straight")
    _set(mp, SIGN_SWITCH, "true")

    def _old(check):
        store = Store()
        _item(store, "straight", page="", days=9.0, now=LATE)
        _against(store, check, page="", days=0.5, now=LATE)
        return store

    for check, key, lowest in itertools.product(("live", "size"), WORDS, (None, "dry", "apply")):
        _set(mp, LOWEST_SWITCH, lowest)
        _mode(mp, key)
        pd = _found_live(ask, HOST_B if check == "live" else None)
        given = {"again": [ONE_LISTING[check]], "handed": check == "live", "now": LATE}
        got = _by_early(mp, caplog, mod, _old(check), ask, pd, **given)
        assert got == "age", (check, key, lowest, got)
    _set(mp, LOWEST_SWITCH, None)
    for key in WORDS:
        _mode(mp, key)
        # (b) also where the live result rules out the shop of the first look's price
        clock = {"t": MONO + (LATE - NOW).total_seconds()}
        given = {"products": [_prod(ask), _vision()], "pair": (ask, OTHER), "store": _old("size")}
        for early in ("true", None):
            pd = _found_live(ask, HOST_B)
            out = _flow(mp, caplog, mod, pd=pd, early=early, clock=clock, **given)
            assert out.reasons[0] == "age", (key, early, out.lines)
        # (c) and where it rules out the shop of the second look's price, that answer is used
        store, _price, _pd_of = _one_refused("size")
        given = {"again": ["title_size"]}
        got = _by_early(mp, caplog, mod, store, ask, _found_live(ask, HOST_A), **given)
        assert got == "live_refused_same_shop", (key, got)


def rule_s47(mp, caplog, mod):
    # the second question hides the price of the wider look: that doubt stands, with every word of the order
    store, ask = Store(), _question("straight")
    price = _item(store, "straight", 24.0, page="", days=0.5, now=LATE)
    _item(store, "backtick", 37.0, HOST_B, page="", days=0.1, now=LATE)
    pid = "fragrances|0|lember-nine|EDP"
    _against(store, "size", amount=30.0, host=HOST_C, page="", pid=pid, now=LATE)
    for n, amount in enumerate((20.0, 20.5)):
        _item(store, "backtick", amount, SHOPS[3 + n], page="", days=9.0 + n / 10, now=LATE)
    _set(mp, WITNESS_SWITCH, "true")
    for key, lowest in itertools.product(WORDS, (None, "dry", "apply")):
        _set(mp, LOWEST_SWITCH, lowest)
        _shown(_ask(mp, caplog, mod, store, ask, key, None, now=LATE), price, (key, lowest))
        out = _ask(mp, caplog, mod, store, ask, key, now=LATE)
        _shown(out, "far_price", (key, lowest))
        assert out.keys == ["[SV0K] refused: asked_twice"], (key, lowest, out.keys)


def rule_s48(mp, caplog, mod):
    # a price that a last check refuses, or whose shop the live result rules out, was not passed over as
    # too far, although it is too far from two that are sold out
    store, ask, pid = Store(), _question("straight"), "fragrances|0|lember-nine|EDP"
    price = _item(store, "straight", page="", days=9.0, now=LATE)
    _against(store, "size", amount=30.0, page="", pid=pid, days=0.5, now=LATE)
    _item(store, "backtick", 28.0, HOST_C, page="", days=0.6, now=LATE)
    for n, amount in enumerate((26.0, 41.0)):
        _item(store, "backtick", amount, SHOPS[3 + n], page="", days=0.7, now=LATE)
        store.offers[-1]["in_stock"] = False
    pd = _found_live(ask, HOST_C)
    _set(mp, LIFE_SWITCH, "true")
    _set(mp, LOWEST_SWITCH, "apply")
    for key in WORDS:
        for on, again in ((None, []), ("true", ["live_refused_same_shop"])):
            out = _ask(mp, caplog, mod, store, ask, key, on, pd=pd, now=LATE)
            assert out.r0 == "served_old", (key, on, out.lines)
            assert (out.pd[0]["price"], out.again) == (price, again), (key, on, out.again)


def rule_s49(mp, caplog, mod):
    # the price that the order has passed over as too far is the one of today, behind the title of
    # another size: that doubt stands too
    store, ask = Store(), _question("straight")
    price = _item(store, "straight", 37.0, page="", days=0.5, now=LATE)
    _item(store, "backtick", 24.0, HOST_B, page="", days=0.1, now=LATE)
    pid = "fragrances|0|lember-nine|EDP"
    _against(store, "size", amount=30.0, host=HOST_C, page="", pid=pid, now=LATE)
    for n, amount in enumerate((45.0, 46.0)):
        _item(store, "backtick", amount, SHOPS[3 + n], page="", days=9.0 + n / 10, now=LATE)
    _set(mp, WITNESS_SWITCH, "true")
    for key, lowest in itertools.product(WORDS, (None, "dry", "apply")):
        _set(mp, LOWEST_SWITCH, lowest)
        _shown(_ask(mp, caplog, mod, store, ask, key, None, now=LATE), price, (key, lowest))
        out = _ask(mp, caplog, mod, store, ask, key, now=LATE)
        _shown(out, "title_size" if lowest == "apply" else "far_price", (key, lowest))
        assert out.keys == ["[SV0K] refused: asked_twice"], (key, lowest, out.keys)


def rule_s50(mp, caplog, mod):
    # the order fails as an early answer is taken: the price of today is asked then, and the order's
    # doubt has no say, as in the step's own read
    loop, real = threading.get_ident(), mod._first_shown
    for check, key in itertools.product(ONE_LISTING, WORDS):
        store, price, pd = _far_beside(check)
        ask, broken = _question("straight"), [False]

        def _breaks(*args, broken=broken):
            broken[0] = broken[0] or threading.get_ident() == loop
            if broken[0]:
                raise RuntimeError("Testhouse")
            return real(*args)

        with mp.context() as m:
            _set(m, SIGN_SWITCH, "true")
            _set(m, LOWEST_SWITCH, "apply")
            _mode(m, key)
            m.setattr(mod, "_first_shown", _breaks)
            given = {"products": [_prod(ask), _vision()], "pair": (ask, OTHER), "store": store}
            out = _flow(m, caplog, mod, pd=copy.deepcopy(pd), **given)
            assert _again(out.warnings) == [ONE_LISTING[check]], (check, key, out.warnings)
        got = out.reasons[0], out.pd[0]["price"], out.step
        assert got == ("served", price, OWN_READ), (check, key, out.lines, out.step)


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


@pytest.mark.parametrize("check", ONE_LISTING)
def test_s32_a_refusal_of_one_listing(monkeypatch, caplog, check):
    """S32 RED: it takes no price of today away: from the step's own read and from an early one."""
    _hold(rule_s32, monkeypatch, caplog, check)


@pytest.mark.parametrize("check", ONE_LISTING)
def test_s33_the_order_goes_on_itself(monkeypatch, caplog, check):
    """S33 CONTROL: with the order at its answering word there is one look, and the next price."""
    _hold(rule_s33, monkeypatch, caplog, check)


def test_s34_a_title_first_and_then_the_live_result(monkeypatch, caplog):
    """S34 RED: the early answer is held against the whole order, and not against its first word."""
    _hold(rule_s34, monkeypatch, caplog)


@pytest.mark.parametrize("check", ONE_LISTING)
def test_s35_a_price_that_the_order_passed_over(monkeypatch, caplog, check):
    """S35 RED without the order; with it a control: the doubt stands."""
    _hold(rule_s35, monkeypatch, caplog, check)


@pytest.mark.parametrize("check", ONE_LISTING)
def test_s36_the_count_after_a_second_look(monkeypatch, caplog, check):
    """S36 RED: its line is the one without the switch, field by field."""
    _hold(rule_s36, monkeypatch, caplog, check)


def test_s37_nothing_of_the_first_look_is_left(monkeypatch, caplog):
    """S37 RED: neither a line of the order nor a number of the count."""
    _hold(rule_s37, monkeypatch, caplog)


@pytest.mark.parametrize("check", ("live", "size"))
def test_s38_the_most_reads(monkeypatch, caplog, check):
    """S38 RED: 23 for one question, 13 where the order answers, 10 without the switch."""
    _hold(rule_s38, monkeypatch, caplog, check)


def test_s39_an_early_answer_after_a_wait(monkeypatch, caplog):
    """S39 RED: it is not used, and the step reads in what is left of its time."""
    _hold(rule_s39, monkeypatch, caplog)


def test_s40_the_line_of_a_second_look(monkeypatch, caplog):
    """S40 RED: once for each answer that came from one, and for no other."""
    _hold(rule_s40, monkeypatch, caplog)


def test_s41_one_word_by_the_one_sign(monkeypatch, caplog):
    """S41 RED: the name is too short only because the sign is read as the straight one."""
    _hold(rule_s41, monkeypatch, caplog)


@pytest.mark.parametrize("case", PLAIN_NAMES)
def test_s42_a_name_that_was_short_before(monkeypatch, caplog, case):
    """S42 CONTROL: one look, and the word for the short name."""
    _hold(rule_s42, monkeypatch, caplog, case)


def test_s43_too_many_for_the_wider_words(monkeypatch, caplog):
    """S43 RED: six ways to type it against six to store it: no price of today is lost."""
    _hold(rule_s43, monkeypatch, caplog)


def test_s44_a_perfume_that_is_not_stored(monkeypatch, caplog):
    """S44 CONTROL: it is asked for once."""
    _hold(rule_s44, monkeypatch, caplog)


def test_s45_nothing_reads_otherwise(monkeypatch, caplog):
    """S45 CONTROL: a last check refuses the one listing, and there is no second look."""
    _hold(rule_s45, monkeypatch, caplog)


def test_s46_an_early_read_that_looked_twice(monkeypatch, caplog):
    """S46 RED: its answer goes by the second look alone, and is used where the live result allows it."""
    _hold(rule_s46, monkeypatch, caplog)


def test_s47_a_price_that_the_second_question_hides(monkeypatch, caplog):
    """S47 RED with the order at its answering word; without it a control: the doubt stands."""
    _hold(rule_s47, monkeypatch, caplog)


def test_s48_a_refused_price_is_not_too_far(monkeypatch, caplog):
    """S48 RED: neither a price that a last check refuses nor one of a shop that the live result rules out."""
    _hold(rule_s48, monkeypatch, caplog)


def test_s49_the_price_of_today_passed_over(monkeypatch, caplog):
    """S49 RED with the order at its answering word; without it a control: the doubt stands."""
    _hold(rule_s49, monkeypatch, caplog)


def test_s50_an_early_answer_after_a_fault_of_the_order(monkeypatch, caplog):
    """S50 RED: the order's doubt is not asked then, and the step reads itself."""
    _hold(rule_s50, monkeypatch, caplog)
