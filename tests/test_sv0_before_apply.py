"""What the stored price step answers where several of its switches are on together (rows A01 to A10).

Before ENABLE_KB_KEY_SERVE goes to "apply": a price that comes first only because an older one, or one
that only warns, has held back another is asked the second question of ENABLE_SV0_LOWEST_FIRST too, and
by the store key without that switch as well (A01 to A04, A08 to A10); after a fault in the order an
early read still gives the price of today (A05); a line tells a price whose listing says more or less
than was asked (A06); and what the reading by the store key costs and brings, stated case by case (A07).

The step (app/services/stored_price_fallback.py) and the hook of the store key have their rows in
tests/test_sv0*.py and tests/test_ck2b_p2_6_*.py; their store and their fake client are used here.
Each row is a ``rule_<row>(mp, caplog, mod)``, so that a mutated module can be handed to it.
Rule P: invented houses, perfumes and shops. No socket, no database. Hygiene: pure ASCII, LF.
"""

from __future__ import annotations

import asyncio
import contextvars
import time

import pytest

import tests.test_ck2b_p2_6_hook as hook
from tests.test_ck2b_p2_6_hook import (  # the hook's harness
    ASK_MEN,
    HOOK_SWITCH,
    MEN_PAGE,
    SHOPS,
    SLUG,
    _go,
    _hook,
    _shelf,
)
from tests.test_sv0_early_read import (  # the early read's harness
    EARLY_SWITCH,
    SIZE_SWITCH,
    STASH_SWITCH,
    _at_once,
    _flow,
    _hidden,
)
from tests.test_sv0_lowest_first import (
    APPLY,
    DRY,
    LOWEST_SWITCH,
    UNORDERED,
    USED,
    _broken,
    _fails_at,
    _numbers,
    _set,
)
from tests.test_sv0_match import (  # the step's harness (invented rows only)
    ASK_A,
    BRAND_A,
    CLEARED_ENV,
    F_ID,
    F_NAME,
    MONO,
    NOW,
    OTHER,
    _no_house,
    _pd,
    _prod,
    _vision,
)
from tests.test_sv0_old_witness import WITNESS_SWITCH
from tests.test_sv0_price_life import LATE, LIFE_SWITCH, _url

#: listings beside those of the hook's rows: brand, id, title, strength column, gender column, the
#: last part of the address
MORE = {
    # its title names another size than its row: it speaks, and is never shown
    "men50": (
        BRAND_A,
        F_ID + "|men50",
        "Testhouse Alpha Ember Nine for Men Eau de Parfum 50ml",
        "EDP",
        "men",
        MEN_PAGE,
    ),
    # the smaller bottle: a shop that asks exactly twice its price may sell a pack
    "half": (
        BRAND_A,
        F_ID + "|half",
        "Testhouse Alpha Ember Nine for Men Eau de Parfum 50ml",
        "EDP",
        "men",
        MEN_PAGE.replace("100ml", "50ml"),
    ),
    "full50": (
        BRAND_A,
        F_ID + "|full50",
        "Testhouse Alpha Ember Nine Eau de Parfum 50ml",
        "EDP",
        None,
        SLUG,
    ),
    "unisex50": (
        BRAND_A,
        F_ID + "|unisex50",
        "Testhouse Alpha Ember Nine Unisex Eau de Parfum 50ml",
        "EDP",
        "unisex",
        "testhouse-alpha-ember-nine-unisex-edp-100ml",
    ),
    # an Arabic word behind the title
    "arabic": (
        BRAND_A,
        F_ID,
        F_NAME + " " + "".join(map(chr, (0x639, 0x637, 0x631))),
        "EDP",
        None,
        SLUG,
    ),
    "one_two": (
        BRAND_A,
        "fragrances|alpha+testhouse|1-2-ember|EDP",
        "Testhouse Alpha Ember 1 2 Eau de Parfum 100ml",
        "EDP",
        None,
        "testhouse-alpha-ember-1-2-edp-100ml",
    ),
}
SIZED = {"half": "half:50"}  # the others are of 100 ml
NO_GENDER = {"end": SLUG}  # an address that leaves it out: such a price only warns
#: an address that only the word lists take: such a price has a full say, and the key shows it not
BY_WORDS = {"end": SLUG.replace("edp", "natural-edp")}
WALKED = (
    ("men", SHOPS[0], 37.0, 0.1),
    ("men", SHOPS[1], 24.0, 0.5),
    ("men50", SHOPS[2], 30.0, 1.0),
)
SILENT = (
    ("men", SHOPS[3], 20.0, 1.2, NO_GENDER),
    ("men", SHOPS[4], 20.5, 1.3, NO_GENDER),
)
AGED = (("men", SHOPS[3], 20.0, 9.0), ("men", SHOPS[4], 20.5, 9.1))


@pytest.fixture(scope="module")
def _loop():
    """ONE event loop for the file: every loop takes two local ports of the machine, and they stay
    closed for two minutes after it."""
    with asyncio.Runner() as runner:
        yield lambda main: runner.run(main, context=contextvars.copy_context())


@pytest.fixture(autouse=True)
def _env(monkeypatch, _loop):
    import app.main  # noqa: F401  (FIRST: the dotenv-override hazard, as tests/test_sv0_match.py)

    switches = {HOOK_SWITCH, EARLY_SWITCH, SIZE_SWITCH, STASH_SWITCH, LIFE_SWITCH}
    switches |= {LOWEST_SWITCH, WITNESS_SWITCH, "ENABLE_SV0_APOSTROPHE"}
    for name in sorted(switches.union(CLEARED_ENV)):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(asyncio, "run", _loop)
    for name, listing in MORE.items():
        monkeypatch.setitem(hook.LISTINGS, name, listing)
    yield


def _by(mp, caplog, mod, offers, ask, *, key=None, lowest=None, witness=None):
    """One comparison over these offers, each switch at its word."""
    listings = " ".join(sorted({SIZED.get(which, which) for which, *_offer in offers}))
    with mp.context() as m:
        _set(m, LOWEST_SWITCH, lowest)
        _set(m, WITNESS_SWITCH, witness)
        store = _shelf(listings, *offers, now=LATE)
        out = _go(m, caplog, mod, key, store, now=LATE, **_no_house(ask))
    out.numbers = _numbers(caplog)
    assert out.warnings == [] and out.errors == [], (out.warnings, out.errors)
    return out


def _shows(out, want, label=""):
    """The slot shows this amount, or it stands with this reason."""
    price = out.pd[0]["price"]
    got = out.r0 if price is None else price["amount"]
    assert got == want, (label, out.r0, price, out.lines)


def _line(changed, drop, gained, late, lost):
    text = "[SV0L] changed=%d drop=%d gained=%d late=%d lost=%d"
    return [text % (changed, drop, gained, late, lost)]


# ---------------------------------------------------------------------------
# the price that comes first because another one is held back
# ---------------------------------------------------------------------------


def rule_a01(mp, caplog, mod):
    # 37.0 was read last; the prices that only warn, or the older ones, hold it back. 24.0 is then the
    # one read last, and only a price that is never shown stands between the two. It is asked in the
    # order, and by the store key without the order too
    for aside, on in ((SILENT, {"key": APPLY}), (AGED, {"witness": "true"})):
        for lowest in (None, DRY, APPLY):
            out = _by(mp, caplog, mod, WALKED + aside, ASK_MEN, lowest=lowest)
            _shows(out, 37.0, (aside, lowest))
        for switches in (on, {"key": APPLY, "witness": "true"}):
            today = "far_price" if "key" in switches else 24.0
            for lowest in (None, DRY, APPLY):
                given = {**switches, "lowest": lowest}
                out = _by(mp, caplog, mod, WALKED + aside, ASK_MEN, **given)
                _shows(out, "far_price" if lowest == APPLY else today, (aside, given))
                line = _line(0, 0, 0, 2, int(today == 24.0)) if lowest else []
                assert out.numbers == line, (given, out.numbers)


def rule_a02(mp, caplog, mod):
    # where it is the one read last without them too, it is the price of today and stays
    first = (
        ("men", SHOPS[0], 24.0, 0.1),
        ("men50", SHOPS[1], 30.0, 0.5),
        ("men", SHOPS[2], 40.0, 1.0),
    )
    near = (
        ("men", SHOPS[3], 25.0, 1.2, NO_GENDER),
        ("men", SHOPS[4], 26.0, 1.3, NO_GENDER),
    )
    beside = (
        ("men", SHOPS[3], 30.0, 1.2, NO_GENDER),
        ("men", SHOPS[4], 31.0, 1.3, NO_GENDER),
    )
    # what may be the price of a pack is held back in both runs, also where it was read last of all
    pack = (("men", SHOPS[3], 26.0, 0.05), ("half", SHOPS[3], 13.0, 0.05))
    for offers, want, late in (
        (first + near, 24.0, 0),
        (WALKED + beside, 37.0, 2),
        (first + pack, 24.0, 0),
    ):
        for lowest in (None, DRY, APPLY):
            out = _by(mp, caplog, mod, offers, ASK_MEN, key=APPLY, lowest=lowest)
            _shows(out, want, (want, lowest))
            assert out.numbers == (_line(0, 0, 0, late, 0) if lowest else []), lowest


def rule_a03(mp, caplog, mod):
    # the rules run once more only for the second question, and only where there are two prices or more
    # and such prices may have had a say
    runs, real = [], mod._verdicts
    single = ("men", SHOPS[0], 21.0, 0.1)

    def _counted(*args):
        runs.append(1)
        return real(*args)

    for offers, given, want in (
        (WALKED, {}, 1),
        (WALKED, {"lowest": DRY}, 1),
        (WALKED, {"lowest": APPLY}, 1),
        (WALKED, {"lowest": APPLY, "witness": "true"}, 1),
        (WALKED + AGED, {"witness": "true"}, 1),
        (WALKED + AGED, {"lowest": DRY, "witness": "true"}, 2),
        (WALKED, {"key": APPLY}, 2),
        (WALKED, {"key": APPLY, "lowest": DRY}, 2),
        (WALKED, {"key": APPLY, "lowest": APPLY}, 2),
        (WALKED[:1], {"key": APPLY}, 1),
        ((single, *AGED), {"lowest": DRY, "witness": "true"}, 1),
        (WALKED[:1], {"key": APPLY, "lowest": APPLY}, 1),
    ):
        with mp.context() as m:
            m.setattr(mod, "_verdicts", _counted)
            runs.clear()
            _by(m, caplog, mod, offers, ASK_MEN, **given)
        assert len(runs) == want, (given, len(runs))


def rule_a04(mp, caplog, mod):
    # a fault in that second run, also a deeper one: the price read last stands, as after any other
    # fault of the order, and each part that it ends is named with its type
    real, speak = mod._verdicts, mod._that_speak

    def _second(ps, dh, offers, shops, shop_newest, ctx):
        if "alone" in ctx:
            raise RuntimeError("Testhouse")
        return real(ps, dh, offers, shops, shop_newest, ctx)

    def _speaks(ps, dh, cands, shop, ctx):
        if "alone" in ctx:
            raise RuntimeError("Testhouse")
        return speak(ps, dh, cands, shop, ctx)

    order = {None: [], DRY: ["counted"], APPLY: ["ordered"]}
    for name, breaks in (("_verdicts", _second), ("_that_speak", _speaks)):
        for offers, given, after in (
            (WALKED + SILENT, {"key": APPLY}, ["asked twice"]),
            (WALKED + AGED, {"witness": "true"}, []),
        ):
            for lowest, said in order.items():
                with mp.context() as m:
                    m.setattr(mod, name, breaks)
                    out = _by(m, caplog, mod, offers, ASK_MEN, lowest=lowest, **given)
                _shows(out, 24.0, (name, given, lowest))
                want = ["[SV0L] not %s: RuntimeError" % what for what in said + after]
                assert out.numbers == want, (name, given, lowest, out.numbers)

    def _none(ps, dh, offers, shops, shop_newest, ctx):
        got = real(ps, dh, offers, shops, shop_newest, ctx)
        return ([], "far_price", got[2]) if "alone" in ctx else got

    # a second run that lets no price through is no fault, and it spares none
    for lowest in order:
        with mp.context() as m:
            m.setattr(mod, "_verdicts", _none)
            out = _by(
                m, caplog, mod, WALKED + SILENT, ASK_MEN, key=APPLY, lowest=lowest
            )
        _shows(out, "far_price", lowest)
        assert out.numbers == (_line(0, 0, 0, 2, 0) if lowest else []), out.numbers


def rule_a08(mp, caplog, mod):
    # a price over the age limit, of a listing that says just what was asked: 24.0, which says "unisex"
    # besides, is too far from it. 40.0 is then the one read last, beside a price that is never shown
    offers = (
        ("full", SHOPS[3], 44.0, 9.0),
        ("unisex", SHOPS[1], 24.0, 0.1),
        ("unisex", SHOPS[0], 40.0, 0.5),
        ("unisex50", SHOPS[2], 30.0, 1.0),
    )
    for lowest, want in (
        (None, "far_price"),
        (DRY, "far_price"),
        (APPLY, "title_size"),
    ):
        out = _by(mp, caplog, mod, offers, ASK_A, key=APPLY, lowest=lowest)
        _shows(out, want, lowest)
        assert out.numbers == (_line(0, 0, 0, 2, 0) if lowest else []), lowest


def rule_a09(mp, caplog, mod):
    # a price that only the word lists take does not only warn: it keeps its say in the second run
    between = (
        ("full", SHOPS[0], 24.0, 2.0),
        ("full", SHOPS[1], 40.0, 1.0),
        ("full", SHOPS[2], 30.0, 1.5, BY_WORDS),
    )
    below = (  # 45.0 is too far from the middle one with them, and 40.0 without 29.0
        ("full", SHOPS[0], 45.0, 0.1),
        ("full", SHOPS[1], 40.0, 0.5),
        ("full50", SHOPS[2], 29.0, 1.0),
        ("full", SHOPS[3], 12.0, 1.2, BY_WORDS),
        ("full", SHOPS[4], 13.0, 1.3, BY_WORDS),
    )
    for offers, want, line in (
        (between, 24.0, _line(1, 40, 0, 0, 0)),
        (below, 40.0, _line(0, 0, 0, 1, 0)),
    ):
        for key in (None, APPLY):
            for lowest in (None, DRY, APPLY):
                out = _by(mp, caplog, mod, offers, ASK_A, key=key, lowest=lowest)
                _shows(out, want if lowest == APPLY else 40.0, (want, key, lowest))
                assert out.numbers == (line if lowest else []), (key, out.numbers)


#: as WALKED, and the price between the two others may be shown
BETWEEN = WALKED[:2] + (("men", SHOPS[2], 30.0, 1.0),) + SILENT
UNASKED = "[SV0L] not asked twice: RuntimeError"


def _ruled_out(host):
    """The product data where the live search found the perfume at this shop, sold out."""
    price = _hidden(_url(host), host) if host else None
    return [_pd(ASK_MEN, price=price), _pd(OTHER)]


def _breaks_at(mod, name, number):
    """This function of the step, but for its call of this number."""
    count, real = [0], getattr(mod, name)

    def _at(*args):
        count[0] += 1
        if count[0] == number:
            raise RuntimeError("Testhouse")
        return real(*args)

    return _at


def rule_a10(mp, caplog, mod):
    # what the count of the store key says of the case of A01: what "apply" would show
    out = _by(mp, caplog, mod, WALKED + SILENT, ASK_MEN, key=DRY)
    _shows(out, 37.0, DRY)
    assert len(out.keys) == 1, out.keys
    assert out.keys[0].startswith("[SV0K] r0=served k0=far_price "), out.keys
    # the live result can rule out the price between: an early answer is asked once more by it, so it
    # is the same as from the step's own read
    store = _shelf("men", *BETWEEN, now=LATE)
    clock = MONO + (LATE - NOW).total_seconds()
    for host, fault, want, own, early in (
        (None, False, 24.0, [], []),
        (SHOPS[2], False, "far_price", [], []),
        (SHOPS[1], False, "live_refused_same_shop", [], []),
        # after a fault the price stands as it came, but for the live result
        (SHOPS[2], True, 24.0, [UNASKED], [UNASKED]),
        (SHOPS[1], True, "live_refused_same_shop", [UNASKED], []),
    ):
        for key in (APPLY, "apply_silent"):
            for lowest in (None, DRY) if not fault else (None,):
                case = (host, fault, key, lowest)
                line = _line(0, 0, 0, 0, 0) if want == 24.0 else None
                with mp.context() as m:
                    _set(m, LOWEST_SWITCH, lowest)
                    if fault:
                        m.setattr(mod, "_of_today", _breaks_at(mod, "_of_today", 1))
                    kw = {**_no_house(ASK_MEN), "pd": _ruled_out(host)}
                    out = _go(m, caplog, mod, key, store, now=LATE, **kw)
                    said = _numbers(caplog)
                got = out.pd[0]["price"] if out.r0 == "served" else out.r0
                assert (got["amount"] if out.r0 == "served" else got) == want, case
                if not lowest:
                    assert said == own, (case, said)
                elif line:
                    assert said == line, (case, said)
                numbers = said
                with mp.context() as m:
                    _set(m, LOWEST_SWITCH, lowest)
                    _set(m, HOOK_SWITCH, key)
                    if fault:
                        m.setattr(mod, "_of_today", _breaks_at(mod, "_of_today", 2))
                    out = _flow(
                        m,
                        caplog,
                        mod,
                        pd=_ruled_out(host),
                        products=[_prod(ASK_MEN), _vision()],
                        pair=(ASK_MEN, OTHER),
                        store=store,
                        clock={"t": clock},
                    )
                    said = _numbers(caplog)
                word = out.reasons[0]
                got = out.pd[0]["price"]["amount"] if word == "served" else word
                assert (got, out.step) == (want, []), (case, out.lines, out.step)
                assert said == (numbers if lowest else early), (case, said)


# ---------------------------------------------------------------------------
# a fault in the order while an early answer is taken
# ---------------------------------------------------------------------------
TWO = (("full", SHOPS[0], 25.0, 1.0), ("full", SHOPS[1], 22.0, 1.4))


def _late(mp, caplog, mod, store, *, held=0.2, between=_at_once):
    """One comparison whose early read is still running when the step comes to it."""
    return _flow(
        mp,
        caplog,
        mod,
        pd=[_pd(ASK_A), _pd(OTHER)],
        products=[_prod(ASK_A), _vision()],
        pair=(ASK_A, OTHER),
        store=store,
        hold={0: lambda: time.sleep(held)},
        between=between,
    )


def rule_a05(mp, caplog, mod):
    # the early read has ended with its order, and the choice out of it fails at the step
    for name, calls, step, shown, said in (
        ("the order", (2,), [], 25.0, [UNORDERED]),
        ("the order, and each time after", (2, None), [], 25.0, [UNORDERED]),
        # the price of today is not to be had either: then the step reads itself
        (
            "both",
            (2,),
            [(0,)],
            22.0,
            [UNORDERED] * 2 + ["[SV0L] not counted: RuntimeError"],
        ),
    ):
        with mp.context() as m:
            _set(m, LOWEST_SWITCH, APPLY)
            m.setattr(mod, "_first_shown", _fails_at(mod, *calls))
            if step:
                m.setattr(mod, "_of_today", _broken)
            out = _late(m, caplog, mod, _shelf("full", *TWO))
        _shown = out.pd[0]["price"]
        assert (out.reasons[0], _shown["amount"]) == ("served", shown), (
            name,
            out.lines,
        )
        assert out.step == step, (name, out.step)
        assert (out.count == USED) is (not step), (name, out.counts)
        assert _numbers(caplog) == said, (name, _numbers(caplog))


# ---------------------------------------------------------------------------
# a number for a listing that does not say just what was asked
# ---------------------------------------------------------------------------
UNISEX = (("unisex", SHOPS[0], 25.0, 1.0), ("unisex", SHOPS[1], 22.0, 1.4))
#: the listings, the offers, the question, the hook's word, what is shown, the numbers
SAID = {
    "all that was asked": ("full", TWO[:1], ASK_A, APPLY, 25.0, []),
    "unisex besides": ("unisex", UNISEX[:1], ASK_A, APPLY, 25.0, [1]),
    "no gender": ("full men", TWO[:1], ASK_MEN, "apply_silent", 25.0, [2]),
    "no strength": (
        "full bare",
        (("bare", SHOPS[0], 25.0, 1.0),),
        ASK_A,
        "apply_silent",
        25.0,
        [3],
    ),
    "nothing is shown": (
        "full",
        (("full", SHOPS[0], 25.0, 9.0),),
        ASK_A,
        APPLY,
        "age",
        [],
    ),
    "only counted": ("unisex", UNISEX[:1], ASK_A, DRY, "audience_doubt", []),
    "by the word lists": ("full", TWO[:1], ASK_A, None, 25.0, []),
}


def _unsaid(caplog):
    said = [record.getMessage() for record in caplog.records]
    return [
        int(text.split("=")[1]) for text in said if text.startswith("[SV0K] shown:")
    ]


def rule_a06(mp, caplog, mod):
    for name, (listings, offers, ask, word, want, numbers) in SAID.items():
        store = _shelf(listings, *offers)
        out = _go(mp, caplog, mod, word, store, **_no_house(ask))
        _shows(out, want, name)
        assert _unsaid(caplog) == numbers, (name, _unsaid(caplog))
        if word == DRY:
            continue  # a count is a thread of its own
        early = _flow(
            mp,
            caplog,
            mod,
            pd=[_pd(ask), _pd(OTHER)],
            products=[_prod(ask), _vision()],
            pair=(ask, OTHER),
            store=store,
        )
        assert early.step == [] and _unsaid(caplog) == numbers, (name, "early")
    # the number is the one of the price that is shown
    both = (("full", SHOPS[0], 25.0, 1.0), ("unisex", SHOPS[1], 22.0, 1.4))
    for offers, want, numbers in ((UNISEX, 22.0, [1]), (both, 25.0, [])):
        out = _by(mp, caplog, mod, offers, ASK_A, key=APPLY, lowest=APPLY)
        _shows(out, want)
        assert _unsaid(caplog) == numbers


# ---------------------------------------------------------------------------
# what the reading by the store key costs and brings, stated case by case
# ---------------------------------------------------------------------------
# "titled": its title says the strength and its columns do not, so only the store key takes it
FIVE = tuple(("full", host, 25.0, 1.0) for host in SHOPS[:5])
STATED = {
    # a price of today is lost
    "a listing that only the key takes is far away": (
        (("full", SHOPS[0], 25.0, 1.0), ("titled", SHOPS[1], 60.0, 1.0)),
        ASK_A,
        25.0,
        "far_price",
    ),
    "... or near": (
        (("full", SHOPS[0], 25.0, 1.0), ("titled", SHOPS[1], 24.0, 1.4)),
        ASK_A,
        25.0,
        25.0,
    ),
    "a sixth shop that only the key takes": (
        (*FIVE, ("titled", SHOPS[5], 24.0, 1.0)),
        ASK_A,
        25.0,
        "too_many",
    ),
    "an Arabic word behind the title": (
        (("arabic", SHOPS[0], 25.0, 1.0),),
        ASK_A,
        25.0,
        "no_candidate",
    ),
    # prices that only warn hold the lower one back: the next one is dearer, or there is one at last
    "a dearer one": (
        (
            ("men", SHOPS[0], 21.0, 0.1),
            ("men", SHOPS[1], 30.0, 0.5),
            ("men", SHOPS[2], 34.0, 1.0, NO_GENDER),
            ("men", SHOPS[3], 35.0, 1.1, NO_GENDER),
        ),
        ASK_MEN,
        21.0,
        30.0,
    ),
    "one where there was none": (
        (
            ("men50", SHOPS[0], 21.0, 0.1),
            ("men", SHOPS[1], 30.0, 0.5),
            ("men", SHOPS[2], 34.0, 1.0, NO_GENDER),
            ("men", SHOPS[3], 35.0, 1.1, NO_GENDER),
        ),
        ASK_MEN,
        "title_size",
        30.0,
    ),
    # a name is one word to the key, its numbers too
    "numbers that stand apart in the title": (
        (("one_two", SHOPS[0], 25.0, 1.0),),
        "Testhouse Alpha Ember 12 EDP 100ml",
        "no_candidate",
        25.0,
    ),
}


def rule_a07(mp, caplog, mod, case):
    offers, ask, words, key = STATED[case]
    for word, want in ((None, words), (APPLY, key)):
        _shows(_by(mp, caplog, mod, offers, ask, key=word), want, (case, word))


# ---------------------------------------------------------------------------
# the tests
# ---------------------------------------------------------------------------


def _hold(rule, monkeypatch, caplog, *args):
    rule(monkeypatch, caplog, _hook(monkeypatch), *args)


def test_a01_held_back_and_then_far(monkeypatch, caplog):
    """A01 RED: the next one is asked too, by the store key also without the order."""
    _hold(rule_a01, monkeypatch, caplog)


def test_a02_the_price_of_today_stays(monkeypatch, caplog):
    """A02 CONTROL (but for the new number of the line): it is spared the second question."""
    _hold(rule_a02, monkeypatch, caplog)


def test_a03_when_the_rules_run_twice(monkeypatch, caplog):
    """A03 RED: only for the second question, and only beside such prices or the store key."""
    _hold(rule_a03, monkeypatch, caplog)


def test_a04_a_fault_in_the_second_run(monkeypatch, caplog):
    """A04 RED: it is named, and the price read last is shown."""
    _hold(rule_a04, monkeypatch, caplog)


def test_a05_a_fault_as_an_early_answer_is_taken(monkeypatch, caplog):
    """A05 RED: the early read gives the price of today, and the store is not read again."""
    _hold(rule_a05, monkeypatch, caplog)


def test_a06_a_number_for_what_is_left_unsaid(monkeypatch, caplog):
    """A06 RED: from the step's own read and from an early one."""
    _hold(rule_a06, monkeypatch, caplog)


def test_a08_an_old_price_that_speaks(monkeypatch, caplog):
    """A08 RED: one over the age limit settles no doubt for the next one either."""
    _hold(rule_a08, monkeypatch, caplog)


def test_a09_the_word_lists_keep_their_say(monkeypatch, caplog):
    """A09 CONTROL (but for the new number of the line): in the second run too."""
    _hold(rule_a09, monkeypatch, caplog)


def test_a10_by_the_store_key_alone(monkeypatch, caplog):
    """A10 RED: its count, and an early answer once the live result is known."""
    _hold(rule_a10, monkeypatch, caplog)


@pytest.mark.parametrize("case", STATED)
def test_a07_what_the_store_key_costs_and_brings(monkeypatch, caplog, case):
    """A07 CONTROL: stated case by case, without the switch and with "apply"."""
    _hold(rule_a07, monkeypatch, caplog, case)
