"""RDR-RETRY: when a shop answers 429 and its answer names a waiting time, the nightly reader waits that time and asks
that shop once more; refused a second time it gives up for the night as before (new switch
ENABLE_FEED_WALKER_RETRY_AFTER, off by default, a dry mode that only logs and counts).

Each RED row names the walker mutant that turns it red again after the build.

  R01  apply, a refusal at the run's first request: the named wait, then the same request once more; the shop's
       report entry and its writes are those of a night without the refusal; one line per wait (M1, M2).
  R02  refused a second time: two requests, one wait, the reason as before; the next shop is walked (M3).
  R03  dry: every request, wait, write and report entry of the unset run; one would_wait line per shop and the
       totals (M4, M5).
  R04  the stop after three refusals: a shop that answers its second ask does not count; three shops refused twice
       still trip it (M6).
  R05  the named times that are waited for, both ends (1 and 120 seconds) (M7).
  R06  the waits of a run add up to at most 900 seconds; a shorter wait that still fits is made (M8, M9).
  R07  a refusal at page 2: the walk goes on from page 2 and nothing is read twice (M2).
  R08  one second ask per shop and run (M10).
  R09  the Woo, Salla and Zid readers ask through the same fetcher (M2).
  R10  strict on, a refused /meta.json: the second ask waits the strict pause on top of the named time (M11).
  R11  the start line and the totals line in dry and apply (M12).
  C01  the switch at every OFF spelling and "dry" = the variable deleted; no new line.
  C02  apply, answers that get no second ask: requests, waits, writes and report of the unset run, and nothing in
       the totals (M7b, M13, M14, M15, M16, M17).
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


def _no(value, status=429, **headers):
    """A refusal that names ``value`` as its waiting time (None: names nothing)."""
    head = {} if value is None else {"Retry-After": str(value)}
    head.update({k.replace("_", "-"): v for k, v in headers.items()})
    return status, head, ""


def _then(first, after):
    """A route that gives the answers of ``first`` one by one, then ``after`` (an answer, or a function of the
    address)."""
    queue = list(first)

    def answer(url):
        if queue:
            return queue.pop(0)
        return after(url) if callable(after) else after
    return answer


def _always(answer):
    return lambda url: answer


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
        head = self.prefix + " retry "
        return [m[len(self.prefix) + 1:] for m in self.msgs if m.startswith(head)]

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


def _waited(label, seconds, outcome="answered"):
    return "retry host=%s seconds=%d outcome=%s" % (_h(label), seconds, outcome)


def _would(label, seconds):
    return "retry would_wait host=%s seconds=%d" % (_h(label), seconds)


def _start(word):
    return "retry mode=%s wait_max=120 run_max=900" % word


def _totals(waits, seconds, answered, run_full):
    return "retry totals waits=%d seconds=%d answered=%d run_full=%d" % (waits, seconds, answered, run_full)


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
    assert len(run.index(_waited("S1", 60, "throttled"))) == 1, "r02: no line for the refused second ask"
    assert run.reason("S2", "r02") == "ok", "r02: the next shop was not walked"


def test_rdr_retry_r03_dry_only_logs(monkeypatch, tmp_path, caplog):
    world = [("S1", [_no(60)]), ("W1", [_no(30)]), ("S2", []), ("S3", [_no(None)])]
    unset = _go(monkeypatch, tmp_path, caplog, world, None, main=APPLY)
    run = _go(monkeypatch, tmp_path, caplog, world, DRY, main=APPLY)
    assert _snap(run, records=False) == _snap(unset, records=False), "r03: dry did more than log"
    want = [_start("dry"), _would("S1", 60), _would("W1", 30), _totals(2, 90, 0, 0)]
    assert run.new_lines() == want, "r03: the unit's lines are not the four expected (%d)" % len(run.new_lines())
    head = run.prefix + " retry "
    rest = [m for m in run.msgs if not m.startswith(head)]
    assert rest == unset.msgs, "r03: dry changed another line"


def test_rdr_retry_r04_the_stop_after_three(monkeypatch, tmp_path, caplog):
    labels = ["S1", "S2", "S3", "S4", "S5"]
    once = [(label, [_no(60)]) for label in labels[:4]] + [("S5", [])]
    run = _go(monkeypatch, tmp_path, caplog, once, APPLY, stop=APPLY)
    reasons = [run.reason(label, "r04") for label in labels]
    assert reasons == ["ok"] * 5, "r04: a shop that answered its second ask did not end ok"
    assert not [m for m in run.msgs if "throttle_stop tripped" in m], "r04: answering shops tripped the stop"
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
    world = [("S%d" % i, [_no(seconds)]) for i, seconds in enumerate(named, 1)] + [("S11", [])]
    made = [120] * 7 + [60]
    for mode, waits, answered in ((APPLY, made, 8), (DRY, [], 0)):
        run = _go(monkeypatch, tmp_path, caplog, world, mode)
        assert _named(run) == waits, "r06 %s: the waits are not the ones that fit in 900 seconds" % mode
        last = run.new_lines()[-1]
        assert last == _totals(8, 900, answered, 2), "r06 %s: the totals line is not the expected one" % mode
    run = _go(monkeypatch, tmp_path, caplog, world, APPLY)
    asked = [len(run.urls_of("S%d" % i)) for i in range(1, 12)]
    assert asked == [3] * 7 + [1, 3, 1, 2], "r06: a shop past the bound was asked again"
    reasons = [run.reason("S%d" % i, "r06") for i in range(1, 12)]
    assert reasons == ["ok"] * 7 + ["throttled", "ok", "throttled", "ok"], "r06: a shop did not end as expected"


def _two_pages(first, between):
    """One Shopify shop with a full page 1 and one more product on page 2; ``first`` are the answers given before
    page 1, ``between`` those given before page 2."""
    def build():
        d09 = _d09()
        full = d09._shop_page([d09._shop_product(i, handle="rdt-s1") for i in range(250)])
        last = d09._shop_page([d09._shop_product(250, handle="rdt-s1")])
        one, two = _then(first, full), _then(between, last)
        routes = {_origin("S1") + "/products.json": lambda url: one(url) if url.endswith("page=1") else two(url)}
        return [d09._merchant(_h("S1"), rank=1)], routes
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
    assert run.new_lines()[1:] == [_waited("S1", 60), _totals(1, 60, 1, 0)], "r08: the lines are not one wait's"


def test_rdr_retry_r09_the_other_readers(monkeypatch, tmp_path, caplog):
    run = _go(monkeypatch, tmp_path, caplog, [("W1", [_no(30)])], APPLY)
    assert run.urls_of("W1") == [_woo_page("W1")] * 2, "r09 woo: page 1 was not asked twice"
    assert _named(run) == [30] and run.reason("W1", "r09") == "ok", "r09 woo: not one wait and an answering shop"
    for name, flag, row in (("salla", "ENABLE_FEED_WALKER_SALLA", "salla_row"),
                            ("zid", "ENABLE_FEED_WALKER_ZID", "zid_row")):
        mod = importlib.import_module("tests.test_rdr_%s_reader" % name)
        robots = mod.ORIGIN + "/robots.txt"
        product = mod.EXPECTED_URLS[-1]

        def world(refused=()):
            routes = mod.routes()
            for url in refused:
                routes[url] = _then([_no(75)], routes[url])
            return [getattr(mod, row)()], routes

        clean = _go(monkeypatch, tmp_path, caplog, world, None, extra=((flag, DRY),))
        assert clean.rig.urls() == mod.EXPECTED_URLS, "r09 %s: the clean walk is not the reader's own" % name
        for where, url in (("robots", robots), ("product", product)):
            run = _go(monkeypatch, tmp_path, caplog, lambda: world((url,)), APPLY, extra=((flag, DRY),))
            i = mod.EXPECTED_URLS.index(url)
            want = mod.EXPECTED_URLS[:i] + [url] + mod.EXPECTED_URLS[i:]
            assert run.rig.urls() == want, "r09 %s %s: not one second ask at that address" % (name, where)
            assert run.rig.sleeps.count(75) == 1, "r09 %s %s: the named wait was not made once" % (name, where)
            assert run.report["hosts"] == clean.report["hosts"], "r09 %s %s: the report differs" % (name, where)


def _meta_world():
    """One Shopify shop whose /meta.json refuses once and then names its currency and country (strict on)."""
    d09, hra = _d09(), _hra()
    merchants, routes = _world([("S1", [])])
    return merchants, dict(routes, **{_origin("S1") + "/meta.json": _then([_no(60)], hra._meta())})


def test_rdr_retry_r10_strict_meta(monkeypatch, tmp_path, caplog):
    run = _go(monkeypatch, tmp_path, caplog, _meta_world, APPLY, strict=DRY)
    meta = _origin("S1") + "/meta.json"
    assert run.rig.urls() == [meta, meta, _page("S1")], "r10: /meta.json was not asked twice, then page 1"
    assert run.rig.sleeps == [60, 10.0, 10.0], "r10: not the named wait and the strict pause before each request"
    assert run.reason("S1", "r10") == "ok", "r10: the shop did not end ok"


def test_rdr_retry_r11_start_and_totals(monkeypatch, tmp_path, caplog):
    for switch, word in ((DRY, "dry"), (" APPLY ", "apply")):
        run = _go(monkeypatch, tmp_path, caplog, [("S1", [])], switch)
        assert run.new_lines() == [_start(word), _totals(0, 0, 0, 0)], "r11 %s: not a start and a totals line" % word
    for kind, answer in (("challenge", (403, {"cf-mitigated": "challenge"}, "")), ("bad_feed", (404, {}, "")),
                         ("throttled", (503, {}, ""))):
        run = _go(monkeypatch, tmp_path, caplog, [("S1", [_no(5), answer])], APPLY)
        assert len(run.index(_waited("S1", 5, kind))) == 1, "r11: no line with the outcome %s" % kind
        assert run.reason("S1", "r11") == kind, "r11: the shop did not end %s" % kind
        assert run.new_lines()[-1] == _totals(1, 5, 0, 0), "r11: an ended second ask counts as answered (%s)" % kind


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
    def broken(url):
        raise OSError("invented")
    merchants, routes = _world([("S1", []), ("S2", [])])
    return merchants, dict(routes, **{_origin("S1") + "/products.json": broken})


WALL = ("<!doctype html><html><head><title>Just a moment...</title></head><body><div id=\"challenge-form\">"
        "Checking your browser before accessing the shop. Enable JavaScript and cookies to continue"
        "<script src=\"/cdn-cgi/challenge-platform/h/b/orchestrate/chl_page/v1\"></script></div></body></html>")

#: (case, the shop's first answers): none of them gets a second ask
AS_BEFORE = (
    ("no time", [_no(None)]), ("zero", [_no(0)]), ("121 seconds", [_no(121)]), ("one hour", [_no(3600)]),
    ("a day and a second", [_no(86401)]), ("a date", [_no("Wed, 23 Dec 2026 23:59:00 GMT")]), ("text", [_no("soon")]),
    ("negative", [_no(-5)]), ("a fraction", [_no("5.5")]), ("empty", [_no("")]), ("503", [_no(60, 503)]),
    ("403", [_no(60, 403)]), ("200", [_no(60, 200)]), ("404", [_no(60, 404)]), ("500", [_no(60, 500)]),
    ("a marked challenge", [_no(60, cf_mitigated="challenge")]),
    ("a challenge page", [(429, {"Retry-After": "60", "Content-Type": "text/html"}, WALL)]),
)


def test_rdr_retry_c02_no_second_ask(monkeypatch, tmp_path, caplog):
    worlds = [(case, [("S1", first), ("S2", [])]) for case, first in AS_BEFORE]
    worlds += [("a redirect", _redirect_world), ("gates", _gated_world), ("a failed request", _broken_world),
               ("an answer that cannot be judged", [("S1", [_no(60)]), ("S2", [])])]
    for case, world in worlds:
        if case == "an answer that cannot be judged":
            rr = importlib.import_module("app.services.robots_registry")
            judge = rr._challenge

            def fault(status, headers, body):
                if status == 429:
                    raise ValueError("invented")
                return judge(status, headers, body)

            monkeypatch.setattr(rr, "_challenge", fault)
        for stop in (None, APPLY):
            unset = _go(monkeypatch, tmp_path, caplog, world, None, stop=stop, main=APPLY)
            run = _go(monkeypatch, tmp_path, caplog, world, APPLY, stop=stop, main=APPLY)
            same = _snap(run, records=False) == _snap(unset, records=False)
            assert same, "c02 %s: the run is not that of the switch unset" % case
            n = sum(1 for m in run.msgs if " retry host=" in m or " retry would_wait" in m)
            assert n == 0, "c02 %s: %d lines of a wait" % (case, n)
            tail = run.new_lines()[1:]
            assert tail in ([], [_totals(0, 0, 0, 0)]), "c02 %s: the totals count a wait that was not made" % case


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
