"""What the stored price step answers where several of its switches are on together (rows A01 to A28).

Before ENABLE_KB_KEY_SERVE goes to "apply": a price that comes first only because an older one, or one
that only warns, has held back another is asked the second question of ENABLE_SV0_LOWEST_FIRST too, and
by the store key without that switch as well (A01 to A04, A08 to A10); after a fault in the order an
early read still gives the price of today (A05); a word tells a price that the second question hides, in
the count and where the key answers (A11 to A14, A19 to A21), also where the order picks (A22 to A28); a
line tells a price whose listing says more or less than was asked (A06); and what the reading by the store
key costs and brings, stated case by case (A07, A15 to A18).

The step (app/services/stored_price_fallback.py) and the hook of the store key have their rows in
tests/test_sv0*.py and tests/test_ck2b_p2_6_*.py; their store and their fake client are used here.
Each row is a ``rule_<row>(mp, caplog, mod)``, so that a mutated module can be handed to it.
Rule P: invented houses, perfumes and shops. No socket, no database. Hygiene: pure ASCII, LF.
"""

from __future__ import annotations

import asyncio
import contextvars
import copy
import itertools

import pytest

import tests.test_ck2b_p2_6_hook as hook
from tests.test_ck2b_p2_6_hook import (  # the hook's harness
    ASK_MEN,
    CAMERA,
    HOOK_SWITCH,
    MEN_PAGE,
    SHOPS,
    SLUG,
    _early_and_step,
    _fields,
    _go,
    _hook,
    _says,
    _shelf,
)
from tests.test_sv0_early_read import (  # the early read's harness
    EARLY_SWITCH,
    SIZE_SWITCH,
    STASH_SWITCH,
    Held,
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
    FakeClient,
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
    "twelve": (
        BRAND_A,
        "fragrances|alpha+testhouse|12-ember|EDP",
        "Testhouse Alpha Ember 12 Eau de Parfum 100ml",
        "EDP",
        None,
        "testhouse-alpha-ember-12-edp-100ml",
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
#: what the store holds once the step reads itself: the price tells which read was used
SINCE = (("full", SHOPS[0], 26.0, 1.0), ("full", SHOPS[1], 23.0, 1.4))


def _late(mp, caplog, mod, store, early_store):
    """One comparison whose early read is still running when the step comes to it, and ends once the
    step waits for it."""
    held, waits, real = Held(), [], mod._wait_early

    async def _waits(*args):
        waits.append(1)
        held.let_go()
        return await real(*args)

    mp.setattr(mod, "_wait_early", _waits)
    out = _flow(
        mp,
        caplog,
        mod,
        pd=[_pd(ASK_A), _pd(OTHER)],
        products=[_prod(ASK_A), _vision()],
        pair=(ASK_A, OTHER),
        store=store,
        early_store=early_store,
        hold={0: held},
        between=_at_once,
    )
    assert waits == [1], "the step did not wait for it"
    return out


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
            23.0,
            [UNORDERED] * 2 + ["[SV0L] not counted: RuntimeError"],
        ),
    ):
        with mp.context() as m:
            _set(m, LOWEST_SWITCH, APPLY)
            m.setattr(mod, "_first_shown", _fails_at(mod, *calls))
            if step:
                m.setattr(mod, "_of_today", _broken)
            out = _late(m, caplog, mod, _shelf("full", *SINCE), _shelf("full", *TWO))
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
    "numbers that stand apart in the question": (
        (("twelve", SHOPS[0], 25.0, 1.0),),
        "Testhouse Alpha Ember 1 2 EDP 100ml",
        "no_candidate",
        25.0,
    ),
}


def rule_a07(mp, caplog, mod, case):
    offers, ask, words, key = STATED[case]
    for word, want in ((None, words), (APPLY, key)):
        _shows(_by(mp, caplog, mod, offers, ask, key=word), want, (case, word))


# ---------------------------------------------------------------------------
# a word for a price that the second question hides
# ---------------------------------------------------------------------------
ASKED_TWICE = "[SV0K] refused: asked_twice"
KEY_WORDS = (APPLY, "apply_silent")
HIDDEN, KEPT, NOT_ASKED = "hidden", "kept", "-"
#: the price read last is the one of today without the prices that only warn too: it is spared
SPARED = (
    ("men", SHOPS[0], 24.0, 0.1),
    ("men50", SHOPS[1], 30.0, 0.5),
    ("men", SHOPS[2], 40.0, 1.0),
    ("men", SHOPS[3], 25.0, 1.2, NO_GENDER),
    ("men", SHOPS[4], 26.0, 1.3, NO_GENDER),
)
#: two prices that are far apart: none comes through the first time
APART = (("men", SHOPS[0], 25.0, 1.0), ("men", SHOPS[1], 60.0, 1.0))


def _key_lines(caplog):
    said = [record.getMessage() for record in caplog.records]
    return [text for text in said if text.startswith("[SV0K]")]


def _early(mp, caplog, mod, offers, host=None, *, key=APPLY, lowest=None):
    """The same comparison with an early read; the live search ruled out this shop."""
    listings = " ".join(sorted({which for which, *_offer in offers}))
    with mp.context() as m:
        _set(m, LOWEST_SWITCH, lowest)
        _set(m, HOOK_SWITCH, key)
        out = _flow(
            m,
            caplog,
            mod,
            pd=_ruled_out(host),
            products=[_prod(ASK_MEN), _vision()],
            pair=(ASK_MEN, OTHER),
            store=_shelf(listings, *offers, now=LATE),
            clock={"t": MONO + (LATE - NOW).total_seconds()},
        )
    assert out.step == [], (host, key, out.step)
    price = out.pd[0]["price"]
    out.got = price["amount"] if out.reasons[0] == "served" else out.reasons[0]
    return out


def rule_a11(mp, caplog, mod):
    # one line for the product, also where the order's line asks the same question again
    for key in KEY_WORDS:
        for lowest in (None, DRY):
            out = _by(mp, caplog, mod, WALKED + SILENT, ASK_MEN, key=key, lowest=lowest)
            _shows(out, "far_price", (key, lowest))
            assert out.keys == [ASKED_TWICE], (key, lowest, out.keys)
    # and one for each of two products
    _set(mp, LOWEST_SWITCH, None)
    store = _shelf("men men50", *WALKED, *SILENT, now=LATE)
    both = {
        "pd": [_pd(ASK_MEN), _pd(ASK_MEN)],
        "products": [_prod(ASK_MEN), _prod(ASK_MEN)],
        "explicit_pair": (ASK_MEN, ASK_MEN),
    }
    out = _go(mp, caplog, mod, APPLY, store, now=LATE, **both)
    assert out.reasons() == ("far_price", "far_price"), out.lines
    assert out.keys == [ASKED_TWICE] * 2, out.keys
    # and where the second product alone has such a price
    given = {"products": [_vision(), _prod(ASK_MEN)], "explicit_pair": (OTHER, ASK_MEN)}
    for key in KEY_WORDS:
        pd = [_pd(OTHER), _pd(ASK_MEN)]
        out = _go(mp, caplog, mod, key, store, now=LATE, pd=pd, **given)
        want = ("vision", "far_price"), [ASKED_TWICE]
        assert (out.reasons(), out.keys) == want, (key, out.lines)
    # and where the live result rules out the price between
    store = _shelf("men", *BETWEEN, now=LATE)
    for key in KEY_WORDS:
        given = {**_no_house(ASK_MEN), "pd": _ruled_out(SHOPS[2])}
        out = _go(mp, caplog, mod, key, store, now=LATE, **given)
        assert (out.r0, out.keys) == ("far_price", [ASKED_TWICE]), (key, out.keys)


def rule_a12(mp, caplog, mod):
    # an early read: one line where the price is hidden at the step, whether the early read had
    # hidden it before or the live result has ruled out the price between
    for key in KEY_WORDS:
        for offers, host in ((WALKED + SILENT, None), (BETWEEN, SHOPS[2])):
            for lowest in (None, DRY):
                case = (key, host, lowest)
                out = _early(mp, caplog, mod, offers, host, key=key, lowest=lowest)
                assert out.got == "far_price", (case, out.lines)
                assert _key_lines(caplog) == [ASKED_TWICE], (case, _key_lines(caplog))
    # and where the second product alone has such a price
    store = _shelf("men men50", *WALKED, *SILENT, now=LATE)
    given = {"products": [_vision(), _prod(ASK_MEN)], "pair": (OTHER, ASK_MEN)}
    for key in KEY_WORDS:
        _set(mp, HOOK_SWITCH, key)
        clock = {"t": MONO + (LATE - NOW).total_seconds()}
        pd = [_pd(OTHER), _pd(ASK_MEN)]
        out = _flow(mp, caplog, mod, pd=pd, clock=clock, store=store, **given)
        assert (out.reasons, out.step) == (("vision", "far_price"), []), key
        assert _key_lines(caplog) == [ASKED_TWICE], (key, _key_lines(caplog))
    # and one for each of two products
    _set(mp, HOOK_SWITCH, APPLY)
    clock, pd = {"t": MONO + (LATE - NOW).total_seconds()}, [_pd(ASK_MEN), _pd(ASK_MEN)]
    both = {"products": [_prod(ASK_MEN), _prod(ASK_MEN)], "pair": (ASK_MEN, ASK_MEN)}
    out = _flow(mp, caplog, mod, pd=pd, store=store, clock=clock, **both)
    assert (out.reasons, out.step) == (("far_price", "far_price"), []), out.lines
    assert _key_lines(caplog) == [ASKED_TWICE] * 2, _key_lines(caplog)


#: the prices that only warn hold 24.0 back, and 37.0 stands without them too
STANDS = (
    ("men", SHOPS[0], 24.0, 0.1),
    ("men", SHOPS[1], 37.0, 0.5),
    ("men", SHOPS[2], 30.0, 1.0),
    ("men", SHOPS[3], 45.0, 1.2, NO_GENDER),
    ("men", SHOPS[4], 46.0, 1.3, NO_GENDER),
)
#: the same by listings that do not say for whom they are
UNSAID = tuple(("full", *offer[1:]) for offer in STANDS[:3]) + STANDS[3:4]
#: the offers; the word of the step and the one of the count, whether they show the same price, how
#: its listing answers, the addresses that are silent; whether the price was asked a second time
TOLD = {
    "hidden": (WALKED + SILENT, "served", "far_price", "-", "-", 2, HIDDEN),
    "kept": (STANDS, "served", "served", "0", "0", 2, KEPT),
    "spared": (SPARED, "served", "served", "1", "0", 2, NOT_ASKED),
    "one price alone": (WALKED[:1], "served", "served", "1", "0", 0, NOT_ASKED),
    "not asked": (APART, "far_price", "far_price", "-", "-", 0, NOT_ASKED),
}
#: the same where another check refuses the price: the order then shows the next one
REFUSED = {
    "another check refuses it": (
        (("men50", SHOPS[0], 25.0, 0.1), ("men", SHOPS[1], 24.0, 1.0)),
        *("title_size", "title_size", "-", "-", 0, NOT_ASKED),
    ),
    "another check refuses the next one": (
        (WALKED[0], ("men50", SHOPS[1], 24.0, 0.5), ("men", SHOPS[2], 30.0, 1.0))
        + SILENT,
        *("served", "title_size", "-", "-", 2, NOT_ASKED),
    ),
}


def rule_a13(mp, caplog, mod, case):
    offers, *words, silent, told = {**TOLD, **REFUSED}[case]
    for lowest in (None, DRY) if case in REFUSED else (None, DRY, APPLY):
        out = _by(mp, caplog, mod, offers, ASK_MEN, key=DRY, lowest=lowest)
        # the order picks: of these prices it comes to the hidden one alone (see A22)
        asked = told if lowest != APPLY or case == "hidden" else NOT_ASKED
        want = _says(*words, (0, silent, 0), twice=(asked, NOT_ASKED))
        assert [_fields(text) for text in out.keys] == [want], (case, lowest, out.keys)
    # the second product has a field of its own
    pair = {
        "pd": [_pd(OTHER), _pd(ASK_MEN)],
        "products": [_vision(), _prod(ASK_MEN)],
        "explicit_pair": (OTHER, ASK_MEN),
    }
    listings = " ".join(sorted({which for which, *_offer in offers}))
    store = _shelf(listings, *offers, now=LATE)
    out = _go(mp, caplog, mod, DRY, store, now=LATE, **pair)
    first, held = CAMERA[:4], (0, silent, 0)
    want = _says(*first, held, second=tuple(words), twice=(NOT_ASKED, told))
    assert [_fields(text) for text in out.keys] == [want], (case, out.keys)
    if case != "kept":
        return
    # a price is shown with two other words too: one older than seven days, and one of a listing that
    # leaves something out
    old = tuple((which, host, amount, days + 8.0, *more) for which, host, amount, days, *more in STANDS)
    for offers, life, words, held in (
        (old, "true", ("served_old", "served_old", "0", "0"), (0, 2, 0)),
        (UNSAID, None, ("slug_unverified", "served_silent", "-", "2"), (0, 1, 0)),
    ):
        with mp.context() as m:
            _set(m, LIFE_SWITCH, life)
            out = _by(m, caplog, mod, offers, ASK_MEN, key=DRY)
        want = _says(*words, held, twice=(KEPT, NOT_ASKED))
        assert [_fields(text) for text in out.keys] == [want], (words, out.keys)


def _second_fails(mp, caplog, mod, key):
    """The case of A01 where the second question itself fails."""
    store = _shelf("men men50", *WALKED, *SILENT, now=LATE)
    with mp.context() as m:
        m.setattr(mod, "_of_today", _broken)
        return _go(m, caplog, mod, key, store, now=LATE, **_no_house(ASK_MEN))


def rule_a14(mp, caplog, mod):
    # no such line where the price is kept, where another rule has found it too far, after a fault,
    # for a shop that the live result rules out, and without the key's answering words; with the order
    # at its answering word it is the same line
    for key in KEY_WORDS:
        for offers, want in ((SPARED, 24.0), (BETWEEN, 24.0), (APART, "far_price")):
            for lowest in (None, DRY):
                case = (key, want, lowest)
                out = _by(mp, caplog, mod, offers, ASK_MEN, key=key, lowest=lowest)
                _shows(out, want, case)
                assert out.keys == [], (case, out.keys)
                out = _early(mp, caplog, mod, offers, key=key, lowest=lowest)
                assert (out.got, _key_lines(caplog)) == (want, []), case
        out = _early(mp, caplog, mod, WALKED + SILENT, SHOPS[1], key=key)
        want = "live_refused_same_shop", []
        assert (out.got, _key_lines(caplog)) == want, key
        out = _second_fails(mp, caplog, mod, key)
        _shows(out, 24.0, key)
        assert out.keys == [], out.keys
        out = _by(mp, caplog, mod, WALKED + SILENT, ASK_MEN, key=key, lowest=APPLY)
        _shows(out, "far_price", key)
        assert out.keys == [ASKED_TWICE], (key, out.keys)
        out = _early(mp, caplog, mod, WALKED + SILENT, key=key, lowest=APPLY)
        assert (out.got, _key_lines(caplog)) == ("far_price", [ASKED_TWICE]), key
    for key, given in ((None, {}), (None, {"witness": "true"}), (DRY, {})):
        for offers in (WALKED + SILENT, WALKED + AGED, APART):
            for lowest in (None, DRY, APPLY):
                case = {**given, "key": key, "lowest": lowest}
                out = _by(mp, caplog, mod, offers, ASK_MEN, **case)
                assert ASKED_TWICE not in out.keys, (case, out.keys)
                assert len(out.keys) == (key == DRY), (case, out.keys)
    # the count tells nothing of it after a fault of the question, or for a shop that the live result
    # rules out
    not_asked = {"held": (0, 2, 0), "twice": (NOT_ASKED, NOT_ASKED)}
    out = _second_fails(mp, caplog, mod, DRY)
    want = _says("served", "served", "0", "0", **not_asked)
    assert [_fields(text) for text in out.keys] == [want], out.keys
    store = _shelf("men men50", *WALKED, *SILENT, now=LATE)
    for lowest in (None, DRY):
        _set(mp, LOWEST_SWITCH, lowest)
        given = {**_no_house(ASK_MEN), "pd": _ruled_out(SHOPS[1])}
        out = _go(mp, caplog, mod, DRY, store, now=LATE, **given)
        want = _says("served", "live_refused_same_shop", **not_asked)
        assert [_fields(text) for text in out.keys] == [want], (lowest, out.keys)


def rule_a19(mp, caplog, mod):
    # the count's time is up behind the first product: nothing is told of its price
    both = {
        "products": [_prod(ASK_MEN), _prod(ASK_MEN)],
        "explicit_pair": (ASK_MEN, ASK_MEN),
    }
    for offers in (WALKED + SILENT, STANDS):
        store = _shelf("men men50", *offers, now=LATE)
        own = FakeClient(store, raising={("kb_products", 3): TimeoutError()})
        pd = [_pd(ASK_MEN), _pd(ASK_MEN)]
        out = _go(mp, caplog, mod, DRY, store, own=own, now=LATE, pd=pd, **both)
        given = {"held": (0, 2, 0), "fault": "TimeoutError", "twice": (NOT_ASKED,) * 2}
        want = _says("served", "timeout", second=("served", "timeout", "-", "-"), **given)
        assert [_fields(text) for text in out.keys] == [want], out.keys


def rule_a20(mp, caplog, mod):
    # an early read that ends while the step waits for it: the same line
    held, waits, real = Held(), [], mod._wait_early

    async def _waits(*args):
        waits.append(1)
        held.let_go()
        return await real(*args)

    mp.setattr(mod, "_wait_early", _waits)
    _set(mp, HOOK_SWITCH, APPLY)
    out = _flow(
        mp,
        caplog,
        mod,
        pd=[_pd(ASK_MEN), _pd(OTHER)],
        products=[_prod(ASK_MEN), _vision()],
        pair=(ASK_MEN, OTHER),
        store=_shelf("men men50", *WALKED, *SILENT, now=LATE),
        hold={0: held},
        between=_at_once,
        clock={"t": MONO + (LATE - NOW).total_seconds()},
    )
    assert (waits, out.reasons, out.step) == ([1], ("far_price", "vision"), []), out.lines
    assert _key_lines(caplog) == [ASKED_TWICE], _key_lines(caplog)


def rule_a21(mp, caplog, mod):
    # the count: the price of the first product is hidden, and the two prices of the second one are too
    # far from each other the first time: nothing was asked twice there
    store = _shelf("men men50", *WALKED, *SILENT, now=LATE)
    house, page = "Testhouse Beta", "testhouse-beta-quiet-harbour-edp-100ml"
    pid = "fragrances|beta+testhouse|harbour-quiet|EDP"
    store.product(pid, house, house + " Quiet Harbour Eau de Parfum 100ml")
    size = store.variant(pid)
    for host, amount in ((SHOPS[4], 25.0), (SHOPS[5], 60.0)):
        url = "https://%s/products/%s" % (host, page)
        store.offer(size, host, url, amount=amount, days=1.0, now=LATE)
    both = {
        "pd": [_pd(ASK_MEN), _pd(OTHER)],
        "products": [_prod(ASK_MEN), _prod(OTHER)],
        "explicit_pair": (ASK_MEN, OTHER),
    }
    out = _go(mp, caplog, mod, DRY, store, now=LATE, **both)
    second = "far_price", "far_price", "-", "-"
    want = _says("served", "far_price", held=(0, 2, 0), second=second, twice=(HIDDEN, NOT_ASKED))
    assert [_fields(text) for text in out.keys] == [want], out.keys
    # and where the prices of both are hidden, both words say so
    store = _shelf("men men50", *WALKED, *SILENT, now=LATE)
    pd, both = [_pd(ASK_MEN), _pd(ASK_MEN)], {"products": [_prod(ASK_MEN), _prod(ASK_MEN)]}
    out = _go(mp, caplog, mod, DRY, store, now=LATE, pd=pd, explicit_pair=(ASK_MEN, ASK_MEN), **both)
    words = "served", "far_price", "-", "-"
    want = _says(*words[:2], held=(0, 4, 0), second=words, twice=(HIDDEN, HIDDEN))
    assert [_fields(text) for text in out.keys] == [want], out.keys


# ---------------------------------------------------------------------------
# the same word where the order picks
# ---------------------------------------------------------------------------

UNCOUNTED = "[SV0L] not counted: RuntimeError"
WITNESS = {"witness": "true"}
#: the offers, the shop that the live result rules out, the older switches; what the order shows, or the
#: word; what it has made of the price that is shown without it
ROAD = {
    "one price alone": (WALKED[:1], None, {}, 37.0, NOT_ASKED),
    "spared, and first in the order": (SPARED, None, {}, 24.0, NOT_ASKED),
    "spared, and another one in front": (
        (
            ("men", SHOPS[0], 25.0, 0.1),
            ("men", SHOPS[1], 24.0, 0.5),
            ("men", SHOPS[2], 30.0, 1.0),
        ),
        *(None, {}, 24.0, NOT_ASKED),
    ),
    "passed over, and no price": (WALKED + SILENT, None, {}, "far_price", HIDDEN),
    "passed over beside older ones": (WALKED + AGED, None, WITNESS, "far_price", HIDDEN),
    # the word of the product is then the one of the title in front of it
    "passed over behind a title": (
        STANDS[:2] + (("men50", SHOPS[2], 30.0, 1.0),) + STANDS[3:],
        *(None, {}, "title_size", HIDDEN),
    ),
    "passed over, and another price": (
        (
            ("men", SHOPS[0], 45.0, 0.1),
            ("men", SHOPS[1], 24.0, 0.5),
            ("men50", SHOPS[2], 28.0, 1.0),
            ("men", SHOPS[3], 41.0, 1.2),
            ("men", SHOPS[4], 27.0, 9.0),
        ),
        *(None, WITNESS, 41.0, HIDDEN),
    ),
    "asked and shown": (BETWEEN, None, {}, 24.0, KEPT),
    "another one in front is shown": (STANDS, None, {}, 30.0, NOT_ASKED),
    "a last check refuses it, and another price": (
        (WALKED[0], ("men50", SHOPS[1], 24.0, 0.5), ("men", SHOPS[2], 30.0, 1.0)) + SILENT,
        *(None, {}, 30.0, NOT_ASKED),
    ),
    "a last check refuses it, and no price": (
        (WALKED[0], ("men50", SHOPS[1], 24.0, 0.5), WALKED[2]) + SILENT,
        *(None, {}, "title_size", NOT_ASKED),
    ),
    "the live result rules it out": (BETWEEN, SHOPS[1], {}, 30.0, NOT_ASKED),
    "the live result rules out the one between": (
        BETWEEN,
        *(SHOPS[2], {}, "far_price", HIDDEN),
    ),
}


def _picked(mp, caplog, mod, case, key):
    """This case with the order at its answering word, by the step's own read."""
    offers, host, older, *_told = ROAD[case]
    listings = " ".join(sorted({which for which, *_offer in offers}))
    _set(mp, LOWEST_SWITCH, APPLY)
    _set(mp, WITNESS_SWITCH, older.get("witness"))
    store = _shelf(listings, *offers, now=LATE)
    given = {**_no_house(ASK_MEN), "pd": _ruled_out(host)}
    out = _go(mp, caplog, mod, key, store, now=LATE, **given)
    out.got = out.pd[0]["price"]["amount"] if out.r0 == "served" else out.r0
    return out


def rule_a22(mp, caplog, mod, case):
    offers, host, _older, shown, told = ROAD[case]
    # the count tells it for its own answer
    out = _picked(mp, caplog, mod, case, DRY)
    ((_r0, why, *_between, first, second, _ms),) = [_fields(text) for text in out.keys]
    word = "served" if isinstance(shown, float) else shown
    assert (why, first, second) == (word, told, NOT_ASKED), out.keys
    # and one line where no price is shown and that question has hidden it, whatever the product's word
    lines = [ASKED_TWICE] if told == HIDDEN and word != "served" else []
    for key in KEY_WORDS:
        out = _picked(mp, caplog, mod, case, key)
        numbers = _numbers(caplog)
        assert (out.got, out.keys) == (shown, lines), (key, out.lines, out.keys)
        assert len(numbers) == 1 and numbers[0].startswith("[SV0L] changed="), (key, numbers)
        out = _early(mp, caplog, mod, offers, host, key=key, lowest=APPLY)
        assert (out.got, _key_lines(caplog)) == (shown, lines), (key, out.lines, _key_lines(caplog))
        assert _numbers(caplog) == numbers, (key, _numbers(caplog))


def rule_a23(mp, caplog, mod):
    # a fault while the word is worked out changes no answer: one warning names it, and one the fault
    # of the order's line behind it
    case = "passed over, and no price"
    for key in KEY_WORDS:
        with mp.context() as m:
            m.setattr(mod, "_first_shown", _fails_at(mod, 2, None))
            out = _picked(m, caplog, mod, case, key)
        assert (out.got, out.keys) == ("far_price", []), (key, out.lines, out.keys)
        assert _numbers(caplog) == [UNCOUNTED] * 2, (key, _numbers(caplog))
        with mp.context() as m:
            m.setattr(mod, "_first_shown", _fails_at(mod, 2, None))
            out = _picked(m, caplog, mod, "asked and shown", key)
        assert (out.got, out.keys) == (24.0, []), (key, out.lines, out.keys)
        assert {*_numbers(caplog)} == {UNCOUNTED}, (key, _numbers(caplog))
    # in the count: the step has asked for the order twice, and the count once before
    for case, why in ((case, "far_price"), ("asked and shown", "served")):
        with mp.context() as m:
            m.setattr(mod, "_first_shown", _fails_at(mod, 4))
            out = _picked(m, caplog, mod, case, DRY)
        fields = _fields(out.keys[0])
        assert (len(out.keys), fields[1], *fields[-3:-1]) == (1, why, NOT_ASKED, NOT_ASKED), out.keys
        lines = [text for text in _numbers(caplog) if not text.startswith("[SV0L] changed=")]
        assert lines == [UNCOUNTED], (case, lines)


def rule_a24(mp, caplog, mod):
    # without the store key no word is worked out: the order is asked where it picks and for its own
    # line, by an early read also as its answer is taken
    asked, real = [], mod._first_shown

    def _counted(*args):
        asked.append(1)
        return real(*args)

    _set(mp, WITNESS_SWITCH, "true")
    for offers in (WALKED + AGED, WALKED + SILENT, BETWEEN):
        with mp.context() as m:
            m.setattr(mod, "_first_shown", _counted)
            asked.clear()
            out = _by(m, caplog, mod, offers, ASK_MEN, lowest=APPLY, witness="true")
            assert (len(asked), out.keys) == (2, []), (len(asked), out.keys)
            asked.clear()
            out = _early(m, caplog, mod, offers, key=None, lowest=APPLY)
            assert (len(asked), _key_lines(caplog)) == (3, []), (len(asked), out.lines)


def rule_a25(mp, caplog, mod):
    # after a fault of the order the price of today is asked from the order's own list, also where an
    # early answer is taken: the step's own read writes the same lines
    offers = WALKED + SILENT
    for key, since in itertools.product(KEY_WORDS, ((), (None,))):
        with mp.context() as m:
            m.setattr(mod, "_first_shown", _fails_at(mod, 1, *since))
            own = _picked(m, caplog, mod, "passed over, and no price", key)
            lines = _numbers(caplog), _key_lines(caplog)
        assert (own.got, *lines) == ("far_price", [UNORDERED], [ASKED_TWICE]), (key, since, lines)
        with mp.context() as m:
            m.setattr(mod, "_first_shown", _fails_at(mod, 2, *since))
            out = _early(m, caplog, mod, offers, key=key, lowest=APPLY)
        assert out.got == "far_price", (key, since, out.lines)
        assert (_numbers(caplog), _key_lines(caplog)) == lines, (key, since, _key_lines(caplog))


def rule_a26(mp, caplog, mod):
    # a fault in the second question: the count tells nothing of it, also beside the order's count
    for lowest, number in ((None, 1), (DRY, 2)):  # the order's own line has asked it before
        with mp.context() as m:
            m.setattr(mod, "_of_today", _breaks_at(mod, "_of_today", number))
            _set(m, LOWEST_SWITCH, lowest)
            store = _shelf("men men50", *WALKED, *SILENT, now=LATE)
            out = _go(m, caplog, mod, DRY, store, now=LATE, **_no_house(ASK_MEN))
        want = _says("served", "served", "0", "0", (0, 2, 0), twice=(NOT_ASKED, NOT_ASKED))
        assert [_fields(text) for text in out.keys] == [want], (lowest, out.keys)
        assert UNASKED in _numbers(caplog), (lowest, _numbers(caplog))


def rule_a27(mp, caplog, mod):
    # the order picks, and the count's time is up behind the first product: nothing is told of its price
    both = {
        "products": [_prod(ASK_MEN), _prod(ASK_MEN)],
        "explicit_pair": (ASK_MEN, ASK_MEN),
    }
    _set(mp, LOWEST_SWITCH, APPLY)
    for offers in (WALKED + SILENT, BETWEEN):
        store = _shelf("men men50", *offers, now=LATE)
        own = FakeClient(store, raising={("kb_products", 3): TimeoutError()})
        pd = [_pd(ASK_MEN), _pd(ASK_MEN)]
        out = _go(mp, caplog, mod, DRY, store, own=own, now=LATE, pd=pd, **both)
        given = {"held": (0, 2, 0), "fault": "TimeoutError", "twice": (NOT_ASKED,) * 2}
        want = _says("served", "timeout", second=("served", "timeout", "-", "-"), **given)
        assert [_fields(text) for text in out.keys] == [want], out.keys


def rule_a28(mp, caplog, mod):
    # the reading by the store key fails and the word lists answer: nothing was asked by the key, although
    # the order has passed the price over beside older ones
    case, failed = "passed over beside older ones", "[SV0K] reading failed: RuntimeError"
    with mp.context() as m:
        hook._faulty(m, "__init__")
        out = _picked(m, caplog, mod, case, DRY)
        ((_r0, why, *_between, fault, first, second, _ms),) = [_fields(text) for text in out.keys]
        assert (why, fault, first, second) == ("far_price", "RuntimeError", NOT_ASKED, NOT_ASKED), out.keys
        for key in KEY_WORDS:
            out = _picked(m, caplog, mod, case, key)
            assert (out.got, out.keys) == ("far_price", [failed]), (key, out.lines, out.keys)
            out = _early(m, caplog, mod, ROAD[case][0], key=key, lowest=APPLY)
            assert (out.got, _key_lines(caplog)) == ("far_price", [failed]), (key, _key_lines(caplog))


# ---------------------------------------------------------------------------
# what is answered beside a price that is sold out, and in the order
# ---------------------------------------------------------------------------


def rule_a15(mp, caplog, mod):
    # the price between the two others is sold out: it has its say, and 24.0 came through alone
    gone = ("men", SHOPS[2], 30.0, 1.0, {"in_stock": False})
    for key, lowest in itertools.product(KEY_WORDS, (None, DRY, APPLY)):
        offers = WALKED[:2] + (gone,) + SILENT
        out = _by(mp, caplog, mod, offers, ASK_MEN, key=key, lowest=lowest)
        _shows(out, 24.0, (key, lowest))
        assert out.numbers == (_line(0, 0, 0, 0, 0) if lowest else []), (key, lowest)


def rule_a16(mp, caplog, mod):
    # the order passes over 24.0 and 28.0 and shows 41.0: the drop is below zero, or there was no
    # price without it
    offers = (
        ("men", SHOPS[0], 45.0, 0.1),
        ("men", SHOPS[1], 24.0, 0.5),
        ("men50", SHOPS[2], 28.0, 1.0),
        ("men", SHOPS[3], 41.0, 1.2),
        ("men", SHOPS[4], 27.0, 9.0),
    )
    for key, today, line in (
        (None, 24.0, "[SV0L] changed=1 drop=-70 gained=0 late=2 lost=0"),
        (APPLY, "far_price", "[SV0L] changed=0 drop=0 gained=1 late=2 lost=0"),
    ):
        for lowest, want in ((APPLY, 41.0), (DRY, today), (None, today)):
            given = {"key": key, "lowest": lowest, "witness": "true"}
            out = _by(mp, caplog, mod, offers, ASK_MEN, **given)
            _shows(out, want, given)
            assert out.numbers == ([line] if lowest else []), (given, out.numbers)


def rule_a17(mp, caplog, mod):
    # "unisex" stands in the page address alone, and the question names no gender: a price as asked
    page = {"end": SLUG.replace("edp", "unisex-edp")}
    store = _shelf("full", ("full", SHOPS[0], 25.0, 1.0, page))
    given = {"products": [_prod(ASK_A), _vision()], "pair": (ASK_A, OTHER)}
    for key in KEY_WORDS:
        out = _go(mp, caplog, mod, key, store, **_no_house(ASK_A))
        _shows(out, 25.0, key)
        assert _key_lines(caplog) == [], (key, _key_lines(caplog))
        pd = [_pd(ASK_A), _pd(OTHER)]
        early = _flow(mp, caplog, mod, pd=pd, store=store, **given)
        assert (early.reasons[0], early.step) == ("served", []), key
        assert _key_lines(caplog) == [], (key, _key_lines(caplog))


def rule_a18(mp, caplog, mod, early):
    # without an answering word of the key no line tells what a listing leaves unsaid: each of the two
    # helpers of the hook's rows that collect the lines asks it
    mp.setattr(mod, "_start_count", lambda plan: None)  # it has the early read's client
    store = _shelf("full", *TWO)
    for word in (None, DRY):
        if early:
            _set(mp, HOOK_SWITCH, word)
            pd = [_pd(ASK_A), _pd(OTHER)]
            got = _early_and_step(mp, caplog, mod, store, lambda pd=pd: copy.deepcopy(pd))
        else:
            out = _go(mp, caplog, mod, word, store)
            assert out.keys == [], (word, out.keys)
            got = out.r0, out.pd[0]["retailer"]
        assert got == ("served", SHOPS[0]), word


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


def test_a11_a_line_for_a_price_that_is_hidden(monkeypatch, caplog):
    """A11 RED: one for each product whose price the second question hides."""
    _hold(rule_a11, monkeypatch, caplog)


def test_a12_the_same_line_from_an_early_read(monkeypatch, caplog):
    """A12 RED: written once, where the live result is known."""
    _hold(rule_a12, monkeypatch, caplog)


@pytest.mark.parametrize("case", (*TOLD, *REFUSED))
def test_a13_the_count_tells_it(monkeypatch, caplog, case):
    """A13 RED: hidden, kept or not asked twice, for each of the two products."""
    _hold(rule_a13, monkeypatch, caplog, case)


def test_a14_where_there_is_no_such_line(monkeypatch, caplog):
    """A14 CONTROL: for no other refusal and no price that is shown."""
    _hold(rule_a14, monkeypatch, caplog)


def test_a15_a_sold_out_price_has_its_say(monkeypatch, caplog):
    """A15 CONTROL: by the store key, with the order and without it."""
    _hold(rule_a15, monkeypatch, caplog)


def test_a16_the_order_shows_a_dearer_price(monkeypatch, caplog):
    """A16 CONTROL: what is shown, and the numbers of its line."""
    _hold(rule_a16, monkeypatch, caplog)


def test_a17_a_gender_in_the_address_alone(monkeypatch, caplog):
    """A17 CONTROL: the price is shown, without a number for something unsaid."""
    _hold(rule_a17, monkeypatch, caplog)


@pytest.mark.parametrize("early", (False, True))
def test_a18_no_such_number_without_the_key(monkeypatch, caplog, early):
    """A18 CONTROL: neither from the step's own read nor from an early one."""
    _hold(rule_a18, monkeypatch, caplog, early)


def test_a19_a_count_that_is_not_ended(monkeypatch, caplog):
    """A19 RED: a timeout behind the first product, and no word of what was asked before it."""
    _hold(rule_a19, monkeypatch, caplog)


def test_a20_the_line_after_a_wait(monkeypatch, caplog):
    """A20 RED: the step waits for the early read, and the line is written all the same."""
    _hold(rule_a20, monkeypatch, caplog)


def test_a21_a_word_for_each_product(monkeypatch, caplog):
    """A21 RED: hidden for the first product, not asked twice for the second."""
    _hold(rule_a21, monkeypatch, caplog)


@pytest.mark.parametrize("case", ROAD)
def test_a22_the_word_where_the_order_picks(monkeypatch, caplog, case):
    """A22 RED where the order has come to the price of today and asked it; else a CONTROL."""
    _hold(rule_a22, monkeypatch, caplog, case)


def test_a23_a_fault_while_the_word_is_worked_out(monkeypatch, caplog):
    """A23 RED: it is named, and the answer stays."""
    _hold(rule_a23, monkeypatch, caplog)


def test_a24_no_word_without_the_key(monkeypatch, caplog):
    """A24 CONTROL: the order is asked no more often than for itself."""
    _hold(rule_a24, monkeypatch, caplog)


def test_a25_the_line_after_a_fault_of_the_order(monkeypatch, caplog):
    """A25 RED: the same from an early read and from the step's own."""
    _hold(rule_a25, monkeypatch, caplog)


def test_a26_the_count_after_a_fault_of_the_question(monkeypatch, caplog):
    """A26 CONTROL: it was not asked, with the order's count and without it."""
    _hold(rule_a26, monkeypatch, caplog)


def test_a27_a_count_that_is_not_ended_in_the_order(monkeypatch, caplog):
    """A27 CONTROL: as A19, where the order picks."""
    _hold(rule_a27, monkeypatch, caplog)


def test_a28_the_word_after_a_fault_of_the_key(monkeypatch, caplog):
    """A28 CONTROL: the word lists have answered, and nothing was asked by the key."""
    _hold(rule_a28, monkeypatch, caplog)
