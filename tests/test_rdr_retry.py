"""RDR-RETRY: when a shop answers 429 and its answer names a waiting time, the nightly reader waits that time and asks
that shop once more; refused a second time it gives up for the night as before (new switch
ENABLE_FEED_WALKER_RETRY_AFTER, off by default, a dry mode that only logs and counts).

Each RED row names the walker mutant that turns it red again after the build.

  R01  apply, a refusal at the run's first request: the named wait, then the same request once more; the shop's
       report entry and its writes are those of a night without the refusal; one line per wait (M1, M2).
  R02  refused a second time: two requests, one wait, the reason as before; the next shop is walked (M3).
  R03  dry: every request, wait, write and report entry of the unset run, whatever the stop's switch; one would_wait
       line per shop, one no_wait line for a refusal that names no time, and the totals (M4, M5).
  R04  the stop after three refusals: a shop whose first page is read after its second ask does not count; three shops
       refused twice still trip it (M6).
  R05  the named times that are waited for, both ends (1 and 120 seconds) (M7).
  R06  the waits of a run add up to at most 900 seconds; a shorter wait that still fits is made; a refusal past the
       bound still has its line (M8, M9, M48).
  R07  a refusal at page 2: the walk goes on from page 2 and nothing is read twice (M2).
  R08  one second ask per shop and run (M10).
  R09  the Woo, Salla and Zid readers ask through the same fetcher (M2).
  R10  strict on, a refused /meta.json: the second ask waits the strict pause on top of the named time (M11).
  R11  the start line and the totals line (the run's last one) in dry and apply (M12, M29).
  R12  a currency probe refused with a named time is as before: no wait, no second ask, and the shop's one second ask
       is left for a page (M19).
  R13  a shop that got a second ask counts toward the stop until its first page is read: a second ask that is not
       answered, whatever its reason, an answer that is no feed, and, strict, whatever refuses page 1 after /meta.json
       answered its second ask, or an unusable /meta.json; a shop with an empty feed does not, nor one refused after
       its first page, nor, strict, one whose first page is read; the mark is one shop's (M20, M21, M26, M31, M32, M33,
       M50 to M54).
  R14  after a trip the sampled shop lifts the stop when its first page is read after its second ask, and only then
       (M20, M49).
  R15  a 429 in a few plain words (JSON, text, also when it is labelled as a page) is no challenge: the second ask is
       made and its line says plain; a word that only begins like a page's tag is no page (M22, M35, M37i).
  R16  the second ask has every argument of the first: the timeout, the pause, the reader's own test (M11, M23).
  R17  two rows of one address share the one second ask, whatever became of it (M24, M25).
  R18  a wait or a second request that fails ends that shop only, and counts as refused (M27).
  R19  a second answer that redirects is followed or refused as a first one is (M2).
  R20  the Salla and Zid readers: refused twice ends the shop, a dead page is passed over as before, and the second
       ask is one request on top of the reader's own budget (M2).
  R21  the switch is read once per run (M28).
  R22  a 429 whose body is a page, or holds one of the six tags of a page, gets no second ask in any of the four
       readers: the unset run's requests, waits, writes and report, in dry and apply, and one no_wait line that says
       html (M34, M36, M37 to M37h).
  R23  a 429 leaves one line that names the kind of its body (plain, html, empty) and never a word of it: waited for
       or not, a second one, one after a redirect, a currency probe's; a 503 and an answer leave none (M38 to M43).
  C01  the switch at every OFF spelling and "dry" = the variable deleted; no new line.
  C02  apply, answers that get no second ask: requests, waits, writes and report of the unset run, one no_wait line
       for a 429 and none for any other answer, and nothing in the totals (M7b, M13 to M17, M44 to M47).
  C03  a clean night at apply: requests, waits, writes and report of the unset run.
  C04  the switch unset over named refusals: the request list and the waits as literals.
  C05  log hygiene of every walker logger call whose format holds " retry" (AST).

Rules of this file (those of tests/test_rdr_throttle.py): the walker and the precedent test modules are imported
inside the rows; every ENABLE_* variable and every knob is removed first, and every row sets the switches it needs
itself; no new walker name is read before a behaviour assertion. Hermetic: the D09 rig (fake fetch, validator, sleep,
clock and in-memory client), no socket and no real wait. Every host, handle and answer below is INVENTED (hosts under
the reserved name example.test). A failure message names a row, a label or a count, never a host.
"""
import ast
import importlib
import itertools
import logging
from datetime import timedelta
from pathlib import Path

import app.main  # noqa: F401  (FIRST, as D09's autouse _env does: the dotenv-override hazard)

#: the new switch, by its literal name
SWITCH = "ENABLE_FEED_WALKER_RETRY_AFTER"
STOP_SWITCH = "ENABLE_FEED_WALKER_THROTTLE_STOP"
STRICT_FLAG = "ENABLE_FEED_WALKER_SHOPIFY_STRICT"
DRY = "true"
APPLY = "apply"
WOO = "woo_store_json"
#: the census markers of the older units that no new format may hold
MARKERS = ("clean host=", " reader_list ", "reader_only", "salla_list", "zid_list", "wb2_", "size_collision",
           "from_attr", " throttle host=", "throttle_stop")
#: the pause before every request but the run's first (robots_registry's floor)
PAUSE = 2.0
#: one currency probe after a Shopify shop's page 1 (three by default)
ONE_PROBE = (("FEED_WALKER_CURRENCY_PROBES", "1"),)

_NAMES = itertools.count(1)


# ------------------------------------------------------------------------------------------------------------------
# the precedent modules (imported when a row needs them), the invented worlds, the run
# ------------------------------------------------------------------------------------------------------------------

def _d09():
    """The D09 rows' module (the rig, the fixture products, _set, _run, _merchant, _report)."""
    return importlib.import_module("tests.test_s81_d09_feed_walker")


def _hra():
    """The HR-a rows' module (the belt, the walker's logger calls, _woo, _meta, _db_calls)."""
    return importlib.import_module("tests.test_hra_reader_shop_rows")


def _h(label):
    """The invented host of a label."""
    return "rty-%s.example.test" % label.lower()


def _origin(label):
    return "https://" + _h(label)


def _page(label, n=1):
    return "%s/products.json?limit=250&page=%d" % (_origin(label), n)


def _probe(label):
    return "%s/products/rdt-%s.json" % (_origin(label), label.lower())


def _woo_page(label):
    return _origin(label) + "/wp-json/wc/store/products?per_page=100&page=1"


def _no(value, status=429, body="", **headers):
    """A refusal that names ``value`` as its waiting time (None: names nothing)."""
    head = {} if value is None else {"Retry-After": str(value)}
    head.update({k.replace("_", "-"): v for k, v in headers.items()})
    return status, head, body


def _then(first, after):
    """A route that gives the answers of ``first`` one by one, then ``after`` (each an answer, or a function of the
    address)."""
    queue = list(first)

    def answer(url):
        given = queue.pop(0) if queue else after
        return given(url) if callable(given) else given
    return answer


def _always(answer):
    return lambda url: answer


def _fail(url):
    """A request that fails: no answer at all."""
    raise OSError("invented")


def _world(spec):
    """(merchants, routes) of [(label, first answers)] in rank order: a label S.. is a Shopify shop, W.. a Woo shop;
    after its first answers a shop answers with its one invented product."""
    d09, hra = _d09(), _hra()
    merchants, routes = [], {}
    for rank, (label, first) in enumerate(spec, 1):
        host = _h(label)
        if label.startswith("W"):
            merchants.append(d09._merchant(host, mechanism=WOO, rank=rank))
            routes[_origin(label) + "/wp-json"] = _then(first, d09._woo_page([hra._woo(host)]))
            continue
        merchants.append(d09._merchant(host, rank=rank))
        page = d09._shop_page([d09._shop_product(rank, handle="rdt-" + label.lower())])
        routes[_origin(label) + "/products.json"] = _then(first, page)
    return merchants, routes


class _Run:
    """One walker run: the rig, the report and the walker's records."""

    def __init__(self, fw, rig, report, records):
        self.fw, self.rig, self.report, self.records = fw, rig, report, records
        self.prefix = fw.PREFIX
        self.msgs = [r.getMessage() for r in records]

    def urls_of(self, label):
        return [u for u in self.rig.urls() if u.startswith(_origin(label) + "/")]

    def entry(self, label, row):
        hits = [e for e in self.report["hosts"] if e["host"] == _h(label)]
        n = len(hits)
        assert n == 1, "%s: %s has %d report entries, want 1" % (row, label, n)
        return hits[0]

    def reason(self, label, row):
        return self.entry(label, row)["reason"]

    def index(self, text):
        """The record numbers whose whole message is the prefix and ``text``."""
        return [i for i, m in enumerate(self.msgs) if m == "%s %s" % (self.prefix, text)]

    def new_lines(self):
        """The messages of the unit, without the prefix."""
        return [m[len(self.prefix) + 1:] for m in self.msgs if m.startswith(self.prefix + " retry")]

    def other_lines(self):
        """The messages that are not the unit's."""
        return [m for m in self.msgs if not m.startswith(self.prefix + " retry")]

    def host_line(self, label, row):
        head = "%s host=%s reason=" % (self.prefix, _h(label))
        hits = [i for i, m in enumerate(self.msgs) if m.startswith(head)]
        n = len(hits)
        assert n == 1, "%s: %s has %d host lines, want 1" % (row, label, n)
        return hits[0]


def _go(monkeypatch, tmp_path, caplog, world, switch, stop=None, main=DRY, strict=None, extra=()):
    """One full walker run over ``world`` (a spec list, or a function that builds merchants and routes): the main
    switch at ``main``, the new switch at ``switch``, the stop's at ``stop``, the strict switch at ``strict`` (None:
    the variable deleted), and the pairs of ``extra``."""
    d09 = _d09()
    common, fw = d09._mods()
    merchants, routes = world() if callable(world) else _world(world)
    _hra()._clean_env(monkeypatch)
    for name, value in ((STRICT_FLAG, strict), (STOP_SWITCH, stop), (SWITCH, switch)) + tuple(extra):
        d09._set(monkeypatch, name, value)
    rig = d09.Rig(monkeypatch, common, merchants=merchants, routes=routes)
    caplog.set_level(logging.INFO)
    start = len(caplog.records)
    rep = Path(tmp_path) / ("run%d.json" % next(_NAMES))
    rc = d09._run(fw, main, monkeypatch, ["--report", str(rep)])
    assert rc == 0, "the walker run did not end with 0"
    records = [r for r in caplog.records[start:] if r.name in d09.G2_LOGGERS]
    return _Run(fw, rig, d09._report(rep), records)


def _snap(run, records=True):
    """Everything a run did: requests (with headers and redirects), waits, events, database calls, report and,
    when ``records``, every walker record."""
    out = {"fetches": [(f["url"], f["headers"], f["allow_redirects"]) for f in run.rig.fetches],
           "sleeps": list(run.rig.sleeps), "events": list(run.rig.events),
           "db": _hra()._db_calls(run.rig), "report": run.report}
    if records:
        out["records"] = [(r.name, r.levelno, r.getMessage()) for r in run.records]
    return out


def _named(run):
    """The waits longer than the usual pause, in order (the worlds below use the usual pause of 2 seconds)."""
    return [s for s in run.rig.sleeps if s != PAUSE]


def _waited(label, seconds, outcome="answered", status=200, body="empty"):
    """The line of a wait; ``body``: the kind of the first refusal's body (_no's is empty)."""
    return "retry host=%s seconds=%d body=%s outcome=%s status=%d" % (_h(label), seconds, body, outcome, status)


def _would(label, seconds, body="empty"):
    return "retry would_wait host=%s seconds=%d body=%s" % (_h(label), seconds, body)


def _unwaited(label, named, body="empty"):
    """The line of a 429 that is not waited for; ``named``: its Retry-After as the throttle line writes it."""
    return "retry no_wait host=%s retry_after=%s body=%s" % (_h(label), named, body)


def _start(word):
    return "retry mode=%s wait_max=120 run_max=900" % word


def _totals(waits, seconds, answered, run_full):
    return "retry_total waits=%d seconds=%d answered=%d run_full=%d" % (waits, seconds, answered, run_full)


# ------------------------------------------------------------------------------------------------------------------
# RED rows (fail at base on an AssertionError)
# ------------------------------------------------------------------------------------------------------------------

def test_rdr_retry_r01_waits_and_asks_once_more(monkeypatch, tmp_path, caplog):
    world = [("S1", [_no(60)]), ("S2", [])]
    clean = _go(monkeypatch, tmp_path, caplog, [("S1", []), ("S2", [])], None, main=APPLY)
    run = _go(monkeypatch, tmp_path, caplog, world, APPLY, main=APPLY)
    asked = run.urls_of("S1") == [_page("S1"), _page("S1"), _probe("S1")]
    assert asked, "r01: S1 got %d requests, want page 1 twice and its probe" % len(run.urls_of("S1"))
    first, second = run.rig.fetches[0], run.rig.fetches[1]
    assert first == second, "r01: the second ask is not the same request"
    assert run.rig.sleeps[:2] == [60, PAUSE], "r01: not the named wait, then the usual pause, before the second ask"
    assert _named(run) == [60], "r01: %d named waits, want 1" % len(_named(run))
    for label in ("S1", "S2"):
        same = run.entry(label, "r01") == clean.entry(label, "r01")
        assert same, "r01: the report entry of %s is not that of a night without the refusal" % label
    same = _hra()._db_calls(run.rig) == _hra()._db_calls(clean.rig)
    assert same, "r01: the writes are not those of a night without the refusal"
    hits = run.index(_waited("S1", 60))
    assert len(hits) == 1, "r01: %d lines for the wait, want 1" % len(hits)
    assert hits[0] < run.host_line("S1", "r01"), "r01: the wait's line is not before the host line"


def test_rdr_retry_r02_refused_again(monkeypatch, tmp_path, caplog):
    world = [("S1", [_no(60), _no(45), _no(45), _no(45)]), ("S2", [])]
    run = _go(monkeypatch, tmp_path, caplog, world, APPLY, main=APPLY)
    n = len(run.urls_of("S1"))
    assert n == 2, "r02: S1 got %d requests, want 2" % n
    assert _named(run) == [60], "r02: the named waits are not one of 60 seconds"
    assert run.reason("S1", "r02") == "throttled", "r02: S1 did not end as before"
    assert len(run.index(_waited("S1", 60, "throttled", 429))) == 1, "r02: no line for the refused second ask"
    assert run.reason("S2", "r02") == "ok", "r02: the next shop was not walked"


def test_rdr_retry_r03_dry_only_logs(monkeypatch, tmp_path, caplog):
    world = [("S1", [_no(60)]), ("W1", [_no(30)]), ("S2", []), ("S3", [_no(None)])]
    unset = _go(monkeypatch, tmp_path, caplog, world, None, main=APPLY)
    run = _go(monkeypatch, tmp_path, caplog, world, DRY, main=APPLY)
    assert _snap(run, records=False) == _snap(unset, records=False), "r03: dry did more than log"
    want = [_start("dry"), _would("S1", 60), _would("W1", 30), _unwaited("S3", "none"), _totals(2, 90, 0, 0)]
    assert run.new_lines() == want, "r03: the unit's lines are not the five expected (%d)" % len(run.new_lines())
    assert run.other_lines() == unset.msgs, "r03: dry changed another line"
    # three refusals in a row trip the stop; the eighth shop is its sample
    world = [("S%d" % i, [_no(60)] if i in (1, 2, 3, 8) else []) for i in range(1, 11)]
    for stop in (DRY, APPLY):
        unset = _go(monkeypatch, tmp_path, caplog, world, None, stop=stop, main=APPLY)
        run = _go(monkeypatch, tmp_path, caplog, world, DRY, stop=stop, main=APPLY)
        assert _snap(run, records=False) == _snap(unset, records=False), "r03 stop %s: dry did more than log" % stop
        assert run.other_lines() == unset.msgs, "r03 stop %s: dry changed another line" % stop
        assert run.new_lines()[-1] == _totals(4, 240, 0, 0), "r03 stop %s: not four counted waits" % stop


def test_rdr_retry_r04_the_stop_after_three(monkeypatch, tmp_path, caplog):
    labels = ["S1", "S2", "S3", "S4", "S5"]
    once = [(label, [_no(60)]) for label in labels[:4]] + [("S5", [])]
    run = _go(monkeypatch, tmp_path, caplog, once, APPLY, stop=APPLY)
    reasons = [run.reason(label, "r04") for label in labels]
    assert reasons == ["ok"] * 5, "r04: a shop whose second ask brought its first page did not end ok"
    assert not [m for m in run.msgs if "throttle_stop tripped" in m], "r04: shops whose first page was read tripped the stop"
    twice = [(label, [_no(60)] * 2) for label in labels[:3]] + [("S4", []), ("S5", [])]
    run = _go(monkeypatch, tmp_path, caplog, twice, APPLY, stop=APPLY)
    reasons = [run.reason(label, "r04") for label in labels]
    assert reasons == ["throttled"] * 3 + ["throttle_stop"] * 2, "r04: three shops refused twice did not trip the stop"
    asked = [len(run.urls_of(label)) for label in labels]
    assert asked == [2, 2, 2, 0, 0], "r04: the requests are not two for each refused shop and none after the trip"


def test_rdr_retry_r05_the_named_times(monkeypatch, tmp_path, caplog):
    cases = [("1", 1), ("120", 120), (" 30 ", 30), ("007", 7), ("0000120", 120)]
    world = [("S%d" % i, [_no(value)]) for i, (value, _) in enumerate(cases, 1)]
    run = _go(monkeypatch, tmp_path, caplog, world, APPLY)
    want = [seconds for _, seconds in cases]
    assert _named(run) == want, "r05: the waits are not the named seconds"
    for i, (_, seconds) in enumerate(cases, 1):
        label = "S%d" % i
        assert run.reason(label, "r05") == "ok", "r05: case %d did not end ok" % i
        assert len(run.index(_waited(label, seconds))) == 1, "r05: case %d has no line of its own" % i
    lower = _go(monkeypatch, tmp_path, caplog, [("S1", [(429, {"retry-after": "9"}, "")])], APPLY)
    assert _named(lower) == [9], "r05: a header name in small letters is not read"


def test_rdr_retry_r06_the_bound_of_a_run(monkeypatch, tmp_path, caplog):
    named = [120] * 7 + [120, 60, 1]
    past = (8, 10)  # the shops whose wait would take the run past 900 seconds
    world = [("S%d" % i, [_no(seconds)]) for i, seconds in enumerate(named, 1)] + [("S11", [])]
    made = [120] * 7 + [60]
    for mode, word, line, waits, answered in ((APPLY, "apply", _waited, made, 8), (DRY, "dry", _would, [], 0)):
        run = _go(monkeypatch, tmp_path, caplog, world, mode)
        assert _named(run) == waits, "r06 %s: the waits are not the ones that fit in 900 seconds" % word
        lines = [(_unwaited if i in past else line)("S%d" % i, seconds) for i, seconds in enumerate(named, 1)]
        want = [_start(word)] + lines + [_totals(8, 900, answered, 2)]
        assert run.new_lines() == want, "r06 %s: the lines are not one for each refusal and the totals" % word
    run = _go(monkeypatch, tmp_path, caplog, world, APPLY)
    asked = [len(run.urls_of("S%d" % i)) for i in range(1, 12)]
    assert asked == [3] * 7 + [1, 3, 1, 2], "r06: a shop past the bound was asked again"
    reasons = [run.reason("S%d" % i, "r06") for i in range(1, 12)]
    assert reasons == ["ok"] * 7 + ["throttled", "ok", "throttled", "ok"], "r06: a shop did not end as expected"


def _two_pages(first, between, labels=("S1",)):
    """Shopify shops with a full page 1 and one more product on page 2; ``first`` are the answers each gives before
    page 1, ``between`` those before page 2."""
    def route(one, two):
        return lambda url: one(url) if url.endswith("page=1") else two(url)

    def build():
        d09 = _d09()
        merchants, routes = [], {}
        for rank, label in enumerate(labels, 1):
            handle = "rdt-" + label.lower()
            full = d09._shop_page([d09._shop_product(i, handle=handle) for i in range(250)])
            last = d09._shop_page([d09._shop_product(250, handle=handle)])
            merchants.append(d09._merchant(_h(label), rank=rank))
            routes[_origin(label) + "/products.json"] = route(_then(first, full), _then(between, last))
        return merchants, routes
    return build


def test_rdr_retry_r07_in_the_middle(monkeypatch, tmp_path, caplog):
    clean = _go(monkeypatch, tmp_path, caplog, _two_pages([], []), None, main=APPLY, extra=ONE_PROBE)
    run = _go(monkeypatch, tmp_path, caplog, _two_pages([], [_no(30)]), APPLY, main=APPLY, extra=ONE_PROBE)
    want = [_page("S1"), _probe("S1"), _page("S1", 2), _page("S1", 2)]
    assert run.rig.urls() == want, "r07: the requests are not page 1, the probe and page 2 twice"
    assert _named(run) == [30], "r07: the named wait was not made once"
    entry = run.entry("S1", "r07")
    assert entry["reason"] == "ok" and entry["pages"] == 2, "r07: the walk did not go on from page 2"
    assert entry == clean.entry("S1", "r07"), "r07: the report entry is not that of a night without the refusal"
    assert _hra()._db_calls(run.rig) == _hra()._db_calls(clean.rig), "r07: the writes differ from that night's"


def test_rdr_retry_r08_one_second_ask_a_shop(monkeypatch, tmp_path, caplog):
    run = _go(monkeypatch, tmp_path, caplog, _two_pages([_no(60)], [_no(20)] * 3), APPLY, main=APPLY,
              extra=ONE_PROBE)
    want = [_page("S1"), _page("S1"), _probe("S1"), _page("S1", 2)]
    assert run.rig.urls() == want, "r08: the shop was asked again a second time (%d requests)" % len(run.rig.urls())
    assert _named(run) == [60], "r08: more than one named wait for one shop"
    assert run.reason("S1", "r08") == "throttled", "r08: the shop did not end as before"
    want = [_waited("S1", 60), _unwaited("S1", 20), _totals(1, 60, 1, 0)]
    assert run.new_lines()[1:] == want, "r08: the lines are not one wait's and one refusal's"


#: (reader, its switch, its test module's row)
READERS = (("salla", "ENABLE_FEED_WALKER_SALLA", "salla_row"), ("zid", "ENABLE_FEED_WALKER_ZID", "zid_row"))


def _reader_mod(name):
    """The other reader's own rows' module (its invented shop, its routes, the addresses of its walk)."""
    return importlib.import_module("tests.test_rdr_%s_reader" % name)


def _reader_world(mod, row, first):
    """The other reader's own one-shop world; ``first``: address -> the answers given there before its own."""
    def build():
        routes = mod.routes()
        for url, answers in first.items():
            routes[url] = _then(answers, routes[url])
        return [getattr(mod, row)()], routes
    return build


def test_rdr_retry_r09_the_other_readers(monkeypatch, tmp_path, caplog):
    run = _go(monkeypatch, tmp_path, caplog, [("W1", [_no(30)])], APPLY)
    assert run.urls_of("W1") == [_woo_page("W1")] * 2, "r09 woo: page 1 was not asked twice"
    assert _named(run) == [30] and run.reason("W1", "r09") == "ok", "r09 woo: not one wait and an answering shop"
    for name, flag, row in READERS:
        mod = _reader_mod(name)
        clean = _go(monkeypatch, tmp_path, caplog, _reader_world(mod, row, {}), None, extra=((flag, DRY),))
        assert clean.rig.urls() == mod.EXPECTED_URLS, "r09 %s: the clean walk is not the reader's own" % name
        for where, url in (("robots", mod.EXPECTED_URLS[0]), ("product", mod.EXPECTED_URLS[-1])):
            world = _reader_world(mod, row, {url: [_no(75)]})
            run = _go(monkeypatch, tmp_path, caplog, world, APPLY, extra=((flag, DRY),))
            i = mod.EXPECTED_URLS.index(url)
            want = mod.EXPECTED_URLS[:i] + [url] + mod.EXPECTED_URLS[i:]
            assert run.rig.urls() == want, "r09 %s %s: not one second ask at that address" % (name, where)
            assert run.rig.sleeps.count(75) == 1, "r09 %s %s: the named wait was not made once" % (name, where)
            assert run.report["hosts"] == clean.report["hosts"], "r09 %s %s: the report differs" % (name, where)


def _strict_world(spec):
    """Shopify shops for a run with strict on, [(label, answers of /meta.json before its own, those of page 1)]."""
    def build():
        merchants, routes = _world([(label, page) for label, _, page in spec])
        metas = {_origin(label) + "/meta.json": _then(meta, _hra()._meta()) for label, meta, _ in spec}
        return merchants, dict(routes, **metas)
    return build


def test_rdr_retry_r10_strict_meta(monkeypatch, tmp_path, caplog):
    run = _go(monkeypatch, tmp_path, caplog, _strict_world([("S1", [_no(60)], [])]), APPLY, strict=DRY)
    meta = _origin("S1") + "/meta.json"
    assert run.rig.urls() == [meta, meta, _page("S1")], "r10: /meta.json was not asked twice, then page 1"
    assert run.rig.sleeps == [60, 10.0, 10.0], "r10: not the named wait and the strict pause before each request"
    assert run.reason("S1", "r10") == "ok", "r10: the shop did not end ok"


def test_rdr_retry_r11_start_and_totals(monkeypatch, tmp_path, caplog):
    for switch, word in ((DRY, "dry"), (" APPLY ", "apply")):
        run = _go(monkeypatch, tmp_path, caplog, [("S1", [])], switch)
        assert run.new_lines() == [_start(word), _totals(0, 0, 0, 0)], "r11 %s: not a start and a totals line" % word
        assert run.msgs[-1] == run.prefix + " " + _totals(0, 0, 0, 0), "r11 %s: the totals line is not the last" % word
    for kind, answer, status in (("challenge", (403, {"cf-mitigated": "challenge"}, ""), 403),
                                 ("bad_feed", (403, {}, ""), 403), ("bad_feed", (404, {}, ""), 404),
                                 ("bad_feed", _fail, 0), ("throttled", (503, {}, ""), 503)):
        run = _go(monkeypatch, tmp_path, caplog, [("S1", [_no(5), answer])], APPLY)
        assert len(run.index(_waited("S1", 5, kind, status))) == 1, "r11: no line %s with %d" % (kind, status)
        assert run.reason("S1", "r11") == kind, "r11: the shop did not end %s" % kind
        assert run.new_lines()[-1] == _totals(1, 5, 0, 0), "r11: an ended second ask counts as answered (%s)" % kind


def test_rdr_retry_r12_a_refused_probe_is_as_before(monkeypatch, tmp_path, caplog):
    def world():
        merchants, routes = _two_pages([], [_no(30)])()
        return merchants, dict(routes, **{_probe("S1"): _always(_no(60))})

    unset = _go(monkeypatch, tmp_path, caplog, world, None, main=APPLY)
    run = _go(monkeypatch, tmp_path, caplog, world, APPLY, main=APPLY)
    want = [_page("S1")] + [_probe("S1")] * 3 + [_page("S1", 2)] * 2
    assert run.rig.urls() == want, "r12: not the three probes once each and page 2 twice (%d)" % len(run.rig.urls())
    assert unset.rig.urls() == want[:-1], "r12: the unset run is not the same walk without the second ask"
    assert _named(run) == [30], "r12: a refused probe was waited for"
    entry = run.entry("S1", "r12")
    assert entry["reason"] == "ok" and entry["pages"] == 2, "r12: the walk did not go on from page 2"
    assert entry["notes"] == ["currency_unprobed"], "r12: the refused probes are not noted as before"


#: (case, the answer to the second ask): the reader can use none of them
NOT_ANSWERED = (("403", (403, {}, "")), ("a challenge", (403, {"cf-mitigated": "challenge"}, "")),
                ("404", (404, {}, "")), ("430", (430, {}, "")), ("500", (500, {}, "")), ("503", (503, {}, "")),
                ("a failed request", _fail))
#: an answer, but no list of products
NO_FEED = ("no feed", (200, {}, "no feed"))


def test_rdr_retry_r13_every_second_refusal_counts(monkeypatch, tmp_path, caplog):
    labels = ["S1", "S2", "S3", "S4", "S5"]
    clean = [(label, []) for label in labels[3:]]
    for case, second in NOT_ANSWERED:
        world = [(label, [_no(60), second]) for label in labels[:3]] + clean
        run = _go(monkeypatch, tmp_path, caplog, world, APPLY, stop=APPLY)
        asked = [len(run.urls_of(label)) for label in labels]
        assert asked == [2, 2, 2, 0, 0], "r13 %s: three shops refused twice did not trip the stop" % case
        reasons = [run.reason(label, "r13") for label in labels[3:]]
        assert reasons == ["throttle_stop"] * 2, "r13 %s: a shop after the trip did not end as skipped" % case
    # strict: /meta.json is the first request, and a shop refused again before its first page is read counts too
    strict = [("meta 403", [_no(60), (403, {}, "")], [], 2), ("page 1 429", [_no(60)], [_no(60)], 3)]
    strict += [("page 1 " + case, [_no(60)], [answer], 3) for case, answer in NOT_ANSWERED + (NO_FEED,)]
    strict += [("meta unreadable", [_no(60), (200, {}, "no meta")], [], 2),
               ("another currency", [_no(60), _hra()._meta("SAR")], [], 2)]
    for case, meta, page, n in strict:
        spec = [(label, meta, page) for label in labels[:3]] + [(label, [], []) for label in labels[3:]]
        run = _go(monkeypatch, tmp_path, caplog, _strict_world(spec), APPLY, stop=APPLY, strict=DRY)
        asked = [len(run.urls_of(label)) for label in labels]
        assert asked == [n] * 3 + [0, 0], "r13 strict, %s: three refusing shops did not trip the stop" % case
    # strict, the usual good case: /meta.json answers its second ask and page 1 is read
    spec = [(label, [_no(60)], []) for label in labels[:3]] + [(label, [], []) for label in labels[3:]]
    run = _go(monkeypatch, tmp_path, caplog, _strict_world(spec), APPLY, stop=APPLY, strict=DRY)
    asked = [len(run.urls_of(label)) for label in labels]
    assert asked == [3, 3, 3, 2, 2], "r13 strict: three shops whose first page was read tripped the stop"
    # an answer that is no feed does not take the shop out of the count, a feed without a product does
    for case, second, last in (("no feed", NO_FEED[1], "throttle_stop"), ("empty", _d09()._shop_page([]), "ok")):
        world = [(label, [_no(60), second]) for label in labels[:3]] + clean
        run = _go(monkeypatch, tmp_path, caplog, world, APPLY, stop=APPLY)
        asked = [len(run.urls_of(label)) for label in labels[:3]]
        assert asked == [2] * 3, "r13 %s: the three shops were not asked twice each" % case
        reasons = [run.reason(label, "r13") for label in labels[3:]]
        assert reasons == [last] * 2, "r13 %s: the shops after the three did not end %s" % (case, last)
    # the mark is one shop's: after one refused second ask, two shops that end otherwise are no refusals
    world = [("S1", [_no(60), (403, {}, "")]), ("S2", [(403, {}, "")]), ("S3", [(403, {}, "")])] + clean
    run = _go(monkeypatch, tmp_path, caplog, world, APPLY, stop=APPLY)
    reasons = [run.reason(label, "r13") for label in labels]
    assert reasons == ["bad_feed"] * 3 + ["ok"] * 2, "r13: one shop's refused second ask counted for the next ones"
    # after its first page a shop is no refusal, as before
    four = labels[:4]
    world = _two_pages([], [_no(60), (403, {}, "")], four)
    run = _go(monkeypatch, tmp_path, caplog, world, APPLY, stop=APPLY, extra=ONE_PROBE)
    pages = [run.entry(label, "r13")["pages"] for label in four]
    assert pages == [1] * 4, "r13: shops refused twice at page 2 tripped the stop"


def test_rdr_retry_r14_the_sampled_shop(monkeypatch, tmp_path, caplog):
    for case, second, lifts in (("answers", [], True), ("429", [_no(60)], False), ("403", [(403, {}, "")], False),
                                ("no feed", [NO_FEED[1]], False)):
        world = [("S%d" % i, [_no(None)]) for i in (1, 2, 3)] + [("S%d" % i, []) for i in (4, 5, 6, 7)]
        world += [("S8", [_no(60)] + second), ("S9", [])]
        run = _go(monkeypatch, tmp_path, caplog, world, APPLY, stop=APPLY)
        n = len(run.urls_of("S8"))
        assert n == (3 if lifts else 2), "r14 %s: the sampled shop got %d requests" % (case, n)
        lifted = bool([m for m in run.msgs if "throttle_stop lifted" in m])
        assert lifted is lifts, "r14 %s: the stop was lifted wrongly, or not at all" % case
        want = "ok" if lifts else "throttle_stop"
        assert run.reason("S9", "r14") == want, "r14 %s: the shop after the sample did not end %s" % (case, want)


#: (case, content type, body): refusals in a few plain words, none of them a challenge
ORDINARY = (("JSON", "application/json", "{\"errors\": \"Too many requests\"}"),
            ("text", "text/plain", "Too many requests"),
            ("text labelled as a page", "text/html; charset=utf-8", "Too many requests"),
            ("text with a word like a tag", "text/plain", "Too many requests, see <header>"))


def test_rdr_retry_r15_ordinary_bodies(monkeypatch, tmp_path, caplog):
    for case, kind, body in ORDINARY:
        world = [("S1", [(429, {"Retry-After": "60", "Content-Type": kind}, body)])]
        run = _go(monkeypatch, tmp_path, caplog, world, APPLY)
        assert _named(run) == [60], "r15 %s: the named time was not waited for" % case
        assert run.reason("S1", "r15") == "ok", "r15 %s: the shop did not end ok" % case
        assert len(run.index(_waited("S1", 60, body="plain"))) == 1, "r15 %s: no line that says plain" % case


def test_rdr_retry_r16_the_same_arguments(monkeypatch, tmp_path, caplog):
    fetcher = _d09()._mods()[0].PoliteFetcher
    seen, plain = [], fetcher.get

    async def spy(self, url, row=None, now=None, **kwargs):
        seen.append((url, row, now, kwargs))
        return await plain(self, url, row, now, **kwargs)

    monkeypatch.setattr(fetcher, "get", spy)
    cases = [("strict", _strict_world([("S1", [_no(60)], [])]), {"strict": DRY}, {"timeout", "delay"})]
    for name, flag, row in READERS:
        mod = _reader_mod(name)
        world = _reader_world(mod, row, {mod.EXPECTED_URLS[-1]: [_no(60)]})
        cases.append((name, world, {"extra": ((flag, DRY),)}, {"timeout", "delay", "also"}))
    for case, world, how, names in cases:
        del seen[:]
        _go(monkeypatch, tmp_path, caplog, world, APPLY, **how)
        twice = [i for i in range(1, len(seen)) if seen[i][0] == seen[i - 1][0]]
        assert len(twice) == 1, "r16 %s: %d second asks, want 1" % (case, len(twice))
        first, second = seen[twice[0] - 1], seen[twice[0]]
        assert first == second, "r16 %s: the second ask has other arguments than the first" % case
        assert names <= set(second[3]), "r16 %s: the case does not name the arguments it is about" % case


def test_rdr_retry_r17_two_rows_of_one_address(monkeypatch, tmp_path, caplog):
    for case, reason in (("answered", "ok"), ("refused", "throttled")):
        def world():
            d09 = _d09()
            page = d09._shop_page([d09._shop_product(1, handle="rdt-s1")])
            second = page if case == "answered" else _no(60)
            merchants = [d09._merchant(_h("S1"), rank=1), d09._merchant(_h("S2"), rank=2, origin=_origin("S1"))]
            return merchants, {_origin("S1") + "/products.json": _then([_no(60), second, _no(60), _no(60)], page)}

        run = _go(monkeypatch, tmp_path, caplog, world, APPLY)
        n = run.rig.urls().count(_page("S1"))
        assert n == 3, "r17 %s: page 1 of one address was asked %d times by two rows, want 3" % (case, n)
        assert _named(run) == [60], "r17 %s: more than one named wait for one address" % case
        reasons = [run.reason(label, "r17") for label in ("S1", "S2")]
        assert reasons == [reason, "throttled"], "r17 %s: a row did not end as expected" % case


def test_rdr_retry_r18_a_failure_ends_that_shop_only(monkeypatch, tmp_path, caplog):
    d09 = _d09()
    fetcher = d09._mods()[0].PoliteFetcher
    plain_sleep, plain_get, asked = d09.Rig.sleep, fetcher.get, []

    async def no_wait(self, seconds):
        if seconds == 60:
            raise RuntimeError("invented")
        await plain_sleep(self, seconds)

    async def no_second(self, url, *args, **kwargs):
        asked.append(url)
        if asked.count(url) == 2:
            raise RuntimeError("invented")
        return await plain_get(self, url, *args, **kwargs)

    labels = ["S1", "S2", "S3", "S4", "S5"]
    world = [(label, [_no(60)] * 2) for label in labels[:3]] + [("S4", []), ("S5", [])]
    for case, owner, name, fault in (("wait", d09.Rig, "sleep", no_wait), ("request", fetcher, "get", no_second)):
        for stop, last in ((None, "ok"), (APPLY, "throttle_stop")):
            del asked[:]
            with monkeypatch.context() as patch:
                patch.setattr(owner, name, fault)
                run = _go(monkeypatch, tmp_path, caplog, world, APPLY, stop=stop)
            reasons = [run.reason(label, "r18") for label in labels]
            want = ["error_RuntimeError"] * 3 + [last] * 2
            assert reasons == want, "r18 %s, stop %s: not three failed shops, then two %s" % (case, stop, last)


def test_rdr_retry_r19_a_second_answer_that_redirects(monkeypatch, tmp_path, caplog):
    own, other = _origin("S1") + "/feed/list", _origin("X1") + "/products.json"
    shut = "User-agent: *\nDisallow: /feed\n"
    for case, target, rules, followed in (("the shop's own address", own, None, True),
                                          ("another shop", other, None, False), ("a shut path", own, shut, False)):
        def world(first):
            def build():
                d09 = _d09()
                merchants, routes = _world([("S1", [])])
                if rules is not None:
                    merchants = [d09._merchant(_h("S1"), rank=1, robots=d09._robots(_origin("S1"), body=rules))]
                feed = _origin("S1") + "/products.json"
                return merchants, {feed: _then(first, (302, {"Location": target}, "")), target: routes[feed]}
            return build

        once = _go(monkeypatch, tmp_path, caplog, world([]), None)
        run = _go(monkeypatch, tmp_path, caplog, world([_no(60)]), APPLY)
        assert run.rig.urls() == [_page("S1")] + once.rig.urls(), "r19 %s: not a first ask's own requests" % case
        assert (target in run.rig.urls()) is followed, "r19 %s: the redirect was followed wrongly, or not" % case
        assert run.report["hosts"] == once.report["hosts"], "r19 %s: the shop did not end as after a first ask" % case


def test_rdr_retry_r20_the_other_readers_ends(monkeypatch, tmp_path, caplog):
    gone = (404, {}, "")
    for name, flag, row in READERS:
        mod = _reader_mod(name)
        robots, product, n = mod.EXPECTED_URLS[0], mod.EXPECTED_URLS[-1], len(mod.EXPECTED_URLS)

        def go(first, switch, *extra):
            world = _reader_world(mod, row, first)
            return _go(monkeypatch, tmp_path, caplog, world, switch, extra=((flag, DRY),) + extra)

        run = go({robots: [_no(75)] * 2}, APPLY)
        assert run.rig.urls() == [robots] * 2, "r20 %s: a shop refused twice was not asked twice, or asked on" % name
        assert [e["reason"] for e in run.report["hosts"]] == ["throttled"], "r20 %s: it did not end as before" % name
        once, run = go({product: [gone]}, None), go({product: [_no(75), gone]}, APPLY)
        assert run.rig.urls() == once.rig.urls() + [product], "r20 %s: a dead page was not asked twice" % name
        assert run.report["hosts"] == once.report["hosts"], "r20 %s: a dead page is not passed over as before" % name
        run = go({robots: [_no(75)]}, APPLY, (mod.BUDGET_KNOB, str(n)))
        assert len(run.rig.urls()) == n + 1, "r20 %s: not one request on top of the reader's own budget" % name


def test_rdr_retry_r21_read_once(monkeypatch, tmp_path, caplog):
    def turned(value):
        def answer(url):
            monkeypatch.setenv(SWITCH, value)
            return _no(60)
        return answer

    run = _go(monkeypatch, tmp_path, caplog, [("S1", [turned("off")])], APPLY)
    assert _named(run) == [60] and run.reason("S1", "r21") == "ok", "r21: the switch was read again after the start"
    run = _go(monkeypatch, tmp_path, caplog, [("S1", [turned(APPLY)])], None)
    assert not _named(run) and not run.new_lines(), "r21: a run that began with the switch off used it"


#: (case, body): a 429 that is a page, or holds a page's tag, whatever it is labelled as
PAGES = (("a page", "<!doctype html><html><head><title>Too many requests</title></head><body><h1>429</h1>"
                    "<p>Too many requests. Please try again in a minute.</p></body></html>"),
         ("a page in capitals after blank lines", " \r\n\r\n<HTML><BODY>One moment, please</BODY></HTML>"),
         ("a piece of a page", "<h1>Too many requests</h1>"),
         ("words, then a page", "One moment, please <HTML lang=\"en\"><p>Too many requests</p>"),
         ("words, then a script", "One moment, please <script src=\"/one-moment.js\"></script>"),
         ("words, then a document type", "One moment, please <!DOCTYPE html>"),
         ("words, then a head", "One moment, please <head><meta charset=\"utf-8\">"),
         ("words, then a title", "One moment, please <title>Verifying</title>"),
         ("words, then a body", "One moment, please <body class=\"wait\"><p>Too many requests</p>"))


def test_rdr_retry_r22_a_page_gets_no_second_ask(monkeypatch, tmp_path, caplog):
    for case, body in PAGES:
        world = [("S1", [_no(60, body=body, content_type="text/plain")]), ("S2", [])]
        unset = _go(monkeypatch, tmp_path, caplog, world, None, main=APPLY)
        for mode, word in ((APPLY, "apply"), (DRY, "dry")):
            run = _go(monkeypatch, tmp_path, caplog, world, mode, main=APPLY)
            same = _snap(run, records=False) == _snap(unset, records=False)
            assert same, "r22 %s, %s: the run is not that of the switch unset" % (case, word)
            want = [_start(word), _unwaited("S1", 60, "html"), _totals(0, 0, 0, 0)]
            assert run.new_lines() == want, "r22 %s, %s: not one line that says html" % (case, word)
    refusal = [_no(75, body=PAGES[0][1])]
    worlds = [("woo", [("W1", refusal)], (), [_woo_page("W1")])]
    for name, flag, row in READERS:
        mod = _reader_mod(name)
        first = mod.EXPECTED_URLS[:1]
        worlds.append((name, _reader_world(mod, row, {first[0]: refusal}), ((flag, DRY),), first))
    for name, world, extra, urls in worlds:
        unset = _go(monkeypatch, tmp_path, caplog, world, None, extra=extra)
        for mode in (APPLY, DRY):
            run = _go(monkeypatch, tmp_path, caplog, world, mode, extra=extra)
            assert run.rig.urls() == urls, "r22 %s, %s: a page was asked again, or asked on" % (name, mode)
            same = _snap(run, records=False) == _snap(unset, records=False)
            assert same, "r22 %s, %s: the run is not that of the switch unset" % (name, mode)
            lines = run.new_lines()[1:-1]
            n = len(lines)
            assert n == 1 and lines[0].startswith("retry no_wait "), "r22 %s, %s: %d lines, want 1" % (name, mode, n)
            assert lines[0].endswith(" retry_after=75 body=html"), "r22 %s, %s: the line is not html's" % (name, mode)


def test_rdr_retry_r23_every_refusal_names_its_body(monkeypatch, tmp_path, caplog):
    said = "invented words of the answer"
    page = "<p>%s</p>" % said
    # a wait, then a page; no time; too long, blank; a wait, then an answer; no 429 at all; a clean shop
    world = [("S1", [_no(60, body=said), _no(45, body=page)]), ("S2", [_no(None, body=said)]),
             ("S3", [_no(3600, body=" \r\n")]), ("W1", [_no(30)]), ("S4", [_no(60, 503, body=said)]), ("S5", [])]
    rest = [_unwaited("S2", "none", "plain"), _unwaited("S3", "3600")]
    wants = {DRY: [_would("S1", 60, "plain")] + rest + [_would("W1", 30)],
             APPLY: [_waited("S1", 60, "throttled", 429, "plain"), _unwaited("S1", 45, "html")] + rest
             + [_waited("W1", 30)]}
    for mode, want in wants.items():
        run = _go(monkeypatch, tmp_path, caplog, world, mode)
        lines = run.new_lines()[1:-1]
        assert lines == want, "r23 %s: not one line for each of the refusals (%d)" % (mode, len(lines))
        # RDR-REFUSAL-NOTE's own line holds the answer's first words on purpose
        others = [m for m in run.msgs if said in m and " refusal host=" not in m]
        assert not others, "r23 %s: %d other lines hold words of an answer" % (mode, len(others))
        after = _go(monkeypatch, tmp_path, caplog, _redirect_world, mode).new_lines()[1:-1]
        assert after == [_unwaited("S1", 60)], "r23 %s: a refusal after a redirect has no line of its own" % mode

    def probes():
        merchants, routes = _two_pages([], [])()
        return merchants, dict(routes, **{_probe("S1"): _always(_no(60, body=page))})

    unset = _go(monkeypatch, tmp_path, caplog, probes, None, main=APPLY)
    for mode in (DRY, APPLY):
        run = _go(monkeypatch, tmp_path, caplog, probes, mode, main=APPLY)
        assert run.new_lines()[1:-1] == [_unwaited("S1", 60, "html")] * 3, "r23 %s: a probe has no line" % mode
        assert _snap(run, records=False) == _snap(unset, records=False), "r23 %s: the probes are not as before" % mode


# ------------------------------------------------------------------------------------------------------------------
# CONTROL rows (green at base and after the build)
# ------------------------------------------------------------------------------------------------------------------

C_WORLD = [("S1", [_no(60)]), ("W1", [_no(30)]), ("S2", []), ("S3", [_no(120)]), ("S4", [_no(1)]), ("S5", [])]


def test_rdr_retry_c01_unset_equals_deleted(monkeypatch, tmp_path, caplog):
    for stop in (None, APPLY):
        base = _go(monkeypatch, tmp_path, caplog, C_WORLD, None, stop=stop, main=APPLY)
        want = _snap(base)
        assert not [m for m in base.msgs if " retry" in m.replace("retry_after=", "")], "c01: a new line while unset"
        for k, value in enumerate(list(_d09().OFF_SPELLINGS) + ["dry", "applied", "2"]):
            run = _go(monkeypatch, tmp_path, caplog, C_WORLD, value, stop=stop, main=APPLY)
            assert _snap(run) == want, "c01: OFF spelling %d is not the variable deleted" % k


def _redirect_world():
    """One Shopify shop whose feed address leads to a second address of the same shop, which refuses."""
    merchants, routes = _world([("S1", [])])
    routes[_origin("S1") + "/products.json"] = _always((302, {"Location": _origin("S1") + "/feed/list"}, ""))
    routes[_origin("S1") + "/feed/list"] = _always(_no(60))
    return merchants, routes


def _gated_world():
    """Two shops the reader may not ask: one without a terms verdict, one whose stored robots record is too old."""
    d09 = _d09()
    merchants, routes = _world([("S3", [])])
    old = d09._robots(_origin("S2"), at=d09.NOW - timedelta(hours=72))
    return [d09._merchant(_h("S1"), tos=None, rank=1), d09._merchant(_h("S2"), robots=old, rank=2)] + merchants, routes


def _broken_world():
    """One Shopify shop whose feed request fails (no answer at all)."""
    merchants, routes = _world([("S1", []), ("S2", [])])
    return merchants, dict(routes, **{_origin("S1") + "/products.json": _fail})


WALL = ("<!doctype html><html><head><title>Just a moment...</title></head><body><div id=\"challenge-form\">"
        "Checking your browser before accessing the shop. Enable JavaScript and cookies to continue"
        "<script src=\"/cdn-cgi/challenge-platform/h/b/orchestrate/chl_page/v1\"></script></div></body></html>")

#: (case, the shop's first answers, the line of its 429: Retry-After as a word and the kind of the body when it is
#: not empty; None: no 429, no line): none of them gets a second ask
AS_BEFORE = (
    ("no time", [_no(None)], ("none",)), ("zero", [_no(0)], ("0",)), ("121 seconds", [_no(121)], ("121",)),
    ("one hour", [_no(3600)], ("3600",)), ("a day and a second", [_no(86401)], ("over",)),
    ("a date", [_no("Wed, 23 Dec 2026 23:59:00 GMT")], ("date",)), ("text", [_no("soon")], ("other",)),
    ("negative", [_no(-5)], ("other",)), ("a fraction", [_no("5.5")], ("other",)), ("empty", [_no("")], ("none",)),
    ("503", [_no(60, 503)], None), ("403", [_no(60, 403)], None), ("200", [_no(60, 200)], None),
    ("404", [_no(60, 404)], None), ("500", [_no(60, 500)], None),
    ("a marked challenge", [_no(60, cf_mitigated="challenge")], ("60",)),
    ("a challenge page", [(429, {"Retry-After": "60", "Content-Type": "text/html"}, WALL)], ("60", "html")),
    ("a challenge in plain words", [(429, {"Retry-After": "60", "Content-Type": "text/html"},
                                     "Please verify you are a human")], ("60", "plain")),
)


def test_rdr_retry_c02_no_second_ask(monkeypatch, tmp_path, caplog):
    worlds = [(case, [("S1", first), ("S2", [])], line) for case, first, line in AS_BEFORE]
    worlds += [("a redirect", _redirect_world, ("60",)), ("gates", _gated_world, None),
               ("a failed request", _broken_world, None),
               ("an answer that cannot be judged", [("S1", [_no(60)]), ("S2", [])], ("60",))]
    for case, world, line in worlds:
        if case == "an answer that cannot be judged":
            rr = importlib.import_module("app.services.robots_registry")
            judge = rr._challenge

            def fault(status, headers, body):
                if status == 429:
                    raise ValueError("invented")
                return judge(status, headers, body)

            monkeypatch.setattr(rr, "_challenge", fault)
        want = [_start("apply")] + ([_unwaited("S1", *line)] if line else []) + [_totals(0, 0, 0, 0)]
        for stop in (None, APPLY):
            unset = _go(monkeypatch, tmp_path, caplog, world, None, stop=stop, main=APPLY)
            run = _go(monkeypatch, tmp_path, caplog, world, APPLY, stop=stop, main=APPLY)
            same = _snap(run, records=False) == _snap(unset, records=False)
            assert same, "c02 %s: the run is not that of the switch unset" % case
            lines = run.new_lines()  # none at all at base
            assert lines in ([], want), "c02 %s: not the expected lines (%d of them)" % (case, len(lines))


def test_rdr_retry_c03_clean_night(monkeypatch, tmp_path, caplog):
    world = [("S1", []), ("W1", []), ("S2", []), ("S3", [])]
    for stop in (None, DRY, APPLY):
        unset = _go(monkeypatch, tmp_path, caplog, world, None, stop=stop, main=APPLY)
        run = _go(monkeypatch, tmp_path, caplog, world, APPLY, stop=stop, main=APPLY)
        assert _snap(run, records=False) == _snap(unset, records=False), "c03: a clean night is not the unset run"


def test_rdr_retry_c04_unset_is_base_absolute(monkeypatch, tmp_path, caplog):
    run = _go(monkeypatch, tmp_path, caplog, C_WORLD, None, main=APPLY)
    want = ["https://rty-s1.example.test/products.json?limit=250&page=1",
            "https://rty-w1.example.test/wp-json/wc/store/products?per_page=100&page=1",
            "https://rty-s2.example.test/products.json?limit=250&page=1",
            "https://rty-s2.example.test/products/rdt-s2.json",
            "https://rty-s3.example.test/products.json?limit=250&page=1",
            "https://rty-s4.example.test/products.json?limit=250&page=1",
            "https://rty-s5.example.test/products.json?limit=250&page=1",
            "https://rty-s5.example.test/products/rdt-s5.json"]
    assert run.rig.urls() == want, "c04: the request list is not the literal list (%d)" % len(run.rig.urls())
    assert run.rig.sleeps == [2.0] * 7, "c04: the waits are not the literal list (%d)" % len(run.rig.sleeps)
    reasons = [run.reason(label, "c04") for label, _ in C_WORLD]
    assert reasons == ["throttled", "throttled", "ok", "throttled", "throttled", "ok"], "c04: the reasons differ"


def test_rdr_retry_c05_log_hygiene():
    for fmt_node, call in _hra()._logger_calls():
        assert isinstance(fmt_node, ast.Constant) and isinstance(fmt_node.value, str), "c05: no constant format"
        fmt = fmt_node.value
        if " retry" not in fmt.replace("retry_after=", ""):
            continue
        assert "%" not in fmt.replace("%s", "").replace("%d", ""), "c05: a format holds another directive"
        assert not call.keywords, "c05: a call has a keyword"
        assert not [m for m in MARKERS if m in fmt], "c05: a format holds an older unit's marker"
        for node in ast.walk(call):
            assert not isinstance(node, (ast.JoinedStr, ast.BinOp)), "c05: a built text in a call"
            if isinstance(node, ast.Attribute):
                assert node.attr not in ("headers", "body", "url"), "c05: a call reads an answer's text"
