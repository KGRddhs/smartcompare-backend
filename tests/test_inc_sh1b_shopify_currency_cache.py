"""INC-SH1b SHOPIFY-CURRENCY-CACHE: the frozen RED rows (P1-P5 pins, R1-R3).

The follow-up of INC-SH1, with no new flag: it rides ``ENABLE_SHOPIFY_NAMED_LIVE_READ``
(default OFF, read per call). With the switch ON a Shopify catalog whose currency
probe came back empty (refused by the robots record, skipped for an ended host, a
refusal, a redirect that is not followed, another non-200, a transport error, a
non-JSON answer or JSON without a currency) is cached for the 30-minute miss window
(``_SHOPIFY_NEG_TTL``), never 6 hours. With the switch OFF the catalog keeps its
6 hours. Frozen rows also pin the currency probe ending a host for the rest of the
compare and the once-per-host ended line.

RED rows R1-R3 fail at base on an AssertionError only (the TTL of the catalog
write). PIN rows P1-P5 are green at base; P1 and P3 run with the full
configuration (the switch unset or in an OFF spelling, the live-robots flag off and
on, the UCP, feed and page-scrape flags ON, a memo row whose record refuses
/meta.json) with call-order recorders compared with base literals.

Every transport is faked: ``curl_cffi.requests.get`` (a kwargs recorder that follows
a redirect only when the caller asks the library to, with an optional per-URL hook),
the cache seams, the per-domain slot, the SSRF validator and the memo seams of
live_robots; the robots emitter is patched to raise. Synthetic ``*.test`` hosts only;
pure ASCII.
"""
from __future__ import annotations

import asyncio
import contextvars
import copy
import json
import logging
import threading
from datetime import datetime, timedelta, timezone
from urllib.parse import urljoin

import pytest

SWITCH = "ENABLE_SHOPIFY_NAMED_LIVE_READ"
D14 = "ENABLE_LIVE_ROBOTS_REGISTRY"
UCP = "ENABLE_UCP_JSON_PRICE"
PDP = "ENABLE_SHOPIFY_PDP_JSON"
SCOPE_VAR = "shopify_named_read_ended"
KNOBS = {
    "MERCHANT_REGISTRY_MEMO_SECONDS": "600",
    "MERCHANT_REGISTRY_READ_TIMEOUT_SECONDS": "5",
    "MERCHANT_REGISTRY_MAX_STALE_SECONDS": "3600",
}
CLEARED_ENV = (
    SWITCH, D14, UCP, PDP, "ENABLE_WALL_SIGNATURE_ANCHOR", "ENABLE_LIVE_ROBOTS_HEALTH_FLUSH",
    "ENABLE_PRICE_PATH_REDIS_OFFLOOP", "ENABLE_OFFLOOP_DNS_RESOLVE",
    "ENABLE_NOT_A_PDP_FILTER", "ENABLE_MERCHANT_REGISTRY_DB",
    "ENABLE_PRICE_PARSE_OFFLOAD", "ENABLE_PAGE_SCRAPE",
) + tuple(KNOBS)
OFF_SPELLINGS = [None, "false", "  FALSE ", "garbage", ""]
OFF_IDS = ["unset", "false", "padded", "garbage", "empty"]
ON_SPELLINGS = ["true", "  On ", "1"]
ON_IDS = ["true", "padded_on", "one"]
D14_STATES = [None, "true"]
D14_IDS = ["d14_off", "d14_on"]

PS_LOG = "app.services.price_service"
SPS_LOG = "app.services.shopify_pdp_service"
LR_LOG = "app.services.live_robots"
LOGGERS = (PS_LOG, SPS_LOG, LR_LOG)

HOST_A = "shop-a.test"
CAT_A = "https://" + HOST_A + "/products.json?limit=250"
CAT_A_WWW = "https://www." + HOST_A + "/products.json?limit=250"
META_A = "https://" + HOST_A + "/meta.json"
HOME_A = "https://" + HOST_A + "/"
FEED_A = "https://" + HOST_A + "/products/synthetic-oud.json"
FEED_A_WWW = "https://www." + HOST_A + "/products/synthetic-oud.json"
OTHER_A = "https://" + HOST_A + "/products/synthetic-amber.json"
KEY_A = "shopify_catalog:" + HOST_A
NOW = datetime(2026, 11, 1, 12, 0, tzinfo=timezone.utc)
T0 = 1000.0

CAT_DATA = {"products": [{"id": 1, "title": "Synthetic Oud Eau de Parfum 100ml", "variants": []}]}
CAT_TEXT = json.dumps(CAT_DATA)
CAT_OK = dict(CAT_DATA, _store_currency="BHD")
CAT_NONE = dict(CAT_DATA, _store_currency=None)
META_BHD = json.dumps({"currency": "bhd"})
FEED_TEXT = json.dumps({"product": {"id": 7, "title": "Synthetic Oud", "variants": []}})
WALLED_HTML = "<html><head><title>Just a moment...</title></head><body>cf_chl_opt</body></html>"
PLAIN_HTML = "<html><head><title>Synthetic store</title></head><body><p>Welcome</p></body></html>"
JSON_TYPE = {"content-type": "application/json"}
HTML_TYPE = {"content-type": "text/html"}
CHALLENGE_MARK = {"cf-mitigated": "challenge"}

SIX_HOURS = 21600
MISS_WINDOW = 1800
BASE_KW = {"allow_redirects": True, "impersonate": "chrome", "timeout": 5}
META_BLOCK = [["allow", "/"], ["disallow", "/meta.json"]]
META_RULES = {"qarenbot": META_BLOCK, "star": META_BLOCK}
LIVE_SKIP = "[SHOPIFY_LIVE] skip host=%s reason=%s"
LIVE_ENDED = "[SHOPIFY_LIVE] host ended host=%s reason=%s status=%s"
D14_SKIP = "[LIVE_ROBOTS] skip source=shopify host=%s reason=%s"
PROBE_FAILED = "[PRICE] Shopify currency probe failed for " + HOST_A + ": "
NOT_JSON = PROBE_FAILED + "synthetic not json"
TIMED_OUT = PROBE_FAILED + "synthetic timeout"


# ---------------------------------------------------------------------------
# harness
# ---------------------------------------------------------------------------

def _need(mod, name):
    obj = getattr(mod, name, None)
    assert obj is not None, "%s.%s is missing" % (mod.__name__, name)
    return obj


def _set(mp, name, value):
    if value is None:
        mp.delenv(name, raising=False)
    else:
        mp.setenv(name, value)


def _run(make):
    """Run one coroutine in a FRESH context (no scope leaks between rows)."""
    return contextvars.Context().run(asyncio.run, make())


def _scope_values(ctx=None):
    ctx = contextvars.copy_context() if ctx is None else ctx
    return [ctx[var] for var in ctx if getattr(var, "name", None) == SCOPE_VAR]


def _named_headers():
    from app.services import robots_eval

    return {"User-Agent": robots_eval.QARENBOT_UA, "Accept": "*/*"}


def _named_kw(timeout):
    return {"allow_redirects": False, "headers": _named_headers(), "timeout": timeout}


def _iso(moment):
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def _robots(origin, rules=None):
    rules = rules or {}
    return {
        "state": "allow",
        "status": 200,
        "fetched_at": _iso(NOW - timedelta(hours=1)),
        "next_reread": _iso(NOW + timedelta(hours=23)),
        "crawl_delay": None,
        "source": "robots_txt",
        "probed": "/",
        "rules": {"qarenbot": rules.get("qarenbot", [["allow", "/"]]),
                  "star": rules.get("star", [["allow", "/"]])},
        "origin": origin,
    }


def _row(host, *, rules=None):
    return {"host": host, "status": "live", "deny": False,
            "robots": _robots("https://" + host, rules), "challenge": None}


def _seed(mp, lr, rows):
    """The memo as live_robots holds it after one good load."""
    from app.services import deny_hosts

    view = {}
    for raw in rows:
        host = deny_hosts.normalize_host(raw["host"])
        item = {key: copy.deepcopy(raw.get(key))
                for key in ("host", "status", "deny", "robots", "challenge")}
        item["host"] = host
        view[host] = item
    mp.setattr(lr, "_STATE", {"rows": view, "loaded_at": T0, "good_at": T0, "warned_at": None})
    mp.setattr(lr, "_REFRESH", None)


class _Resp:
    def __init__(self, status, text="", headers=None):
        self.status_code = status
        self.text = text
        self.headers = dict(headers or {})
        self.encoding = "utf-8"

    @property
    def content(self):
        return self.text.encode("utf-8")

    def json(self):
        try:
            return json.loads(self.text)
        except ValueError:
            pass
        raise ValueError("synthetic not json")


def _redirect(location, status=302):
    return _Resp(status, "", {"Location": location})


def _norm_kw(kwargs):
    out = {}
    for key in sorted(kwargs):
        value = kwargs[key]
        out[key] = dict(value) if isinstance(value, dict) else value
    return out


class _Transport:
    """The curl_cffi.requests.get recorder. A scripted entry is a response or an
    exception. A hook scripted for a URL runs inside that request (in the worker
    thread, in the context of the caller) before the answer is handed back. With
    allow_redirects=True a 3xx with a Location is followed here, one recorded
    'follow' per hop, as the library would; with allow_redirects=False the 3xx is
    handed back."""

    def __init__(self):
        self.calls = []
        self.script = {}
        self.hooks = {}
        self._lock = threading.Lock()

    def _next(self, url):
        entry = self.script.get(url)
        return _Resp(404, "not found") if entry is None else entry

    def __call__(self, url, **kwargs):
        with self._lock:
            self.calls.append(["get", url, _norm_kw(kwargs)])
            resp = self._next(url)
            hook = self.hooks.get(url)
        if hook is not None:
            hook()
        hops = 0
        while (not isinstance(resp, BaseException) and kwargs.get("allow_redirects")
               and 300 <= resp.status_code < 400 and resp.headers.get("Location") and hops < 5):
            url = urljoin(url, resp.headers["Location"])
            with self._lock:
                self.calls.append(["follow", url, {}])
                resp = self._next(url)
            hops += 1
        if isinstance(resp, BaseException):
            raise resp
        return resp


class _Cache:
    def __init__(self):
        self.hit = None
        self.reads = []
        self.writes = []

    def get(self, key, *args, **kwargs):
        self.reads.append(key)
        return copy.deepcopy(self.hit)

    def set(self, key, value, ttl=None, *args, **kwargs):
        self.writes.append([key, copy.deepcopy(value), ttl])
        return True


class _LogRec(logging.Handler):
    def __init__(self):
        super().__init__(level=logging.INFO)
        self.rows = []

    def emit(self, record):
        try:
            msg = record.getMessage()
        except Exception:  # noqa: BLE001
            msg = str(record.msg)
        self.rows.append((record.name, record.levelno, msg))

    def of(self, name, level=logging.INFO):
        return [r[2] for r in self.rows if r[0] == name and r[1] >= level]

    def live(self):
        return [r[2] for r in self.rows if r[2].startswith("[SHOPIFY_LIVE]")]


class _Harness:
    pass


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    import app.main  # noqa: F401  (FIRST: the dotenv-override hazard)

    for name in CLEARED_ENV:
        monkeypatch.delenv(name, raising=False)
    for name, value in KNOBS.items():
        monkeypatch.setenv(name, value)
    yield


@pytest.fixture
def h(monkeypatch):
    import curl_cffi.requests as curl_requests

    from app.services import live_robots as lr
    from app.services import price_service as ps
    from app.services import robots_registry as rr
    from app.services import shopify_pdp_service as sps
    from app.utils import url_validator

    box = _Harness()
    box.mp, box.lr, box.ps, box.sps = monkeypatch, lr, ps, sps
    box.transport = _Transport()
    monkeypatch.setattr(curl_requests, "get", box.transport)
    box.cache = _Cache()
    monkeypatch.setattr(ps, "get_cached", box.cache.get)
    monkeypatch.setattr(ps, "set_cached", box.cache.set)
    box.slots, box.validated, box.mono, box.admin, box.memo_reads, box.emitter = [], [], [], [], [], []

    async def _slot(domain):
        box.slots.append(domain)

    async def _validate(url):
        box.validated.append(url)
        return True

    def _mono():
        box.mono.append(1)
        return T0

    def _admin(*args, **kwargs):
        box.admin.append(1)
        return None

    real_row_for_host = lr.row_for_host

    def _row_for_host(host):
        box.memo_reads.append(host)
        return real_row_for_host(host)

    async def _emitter(*args, **kwargs):
        box.emitter.append(list(args))
        raise AssertionError("the robots emitter was reached")

    monkeypatch.setattr(sps, "_await_domain_slot", _slot)
    monkeypatch.setattr(url_validator, "_validate_url_offloop_or_sync", _validate)
    monkeypatch.setattr(lr, "_monotonic", _mono)
    monkeypatch.setattr(lr, "_now", lambda: NOW)
    monkeypatch.setattr(lr, "_admin_client", _admin)
    monkeypatch.setattr(lr, "row_for_host", _row_for_host)
    monkeypatch.setattr(rr, "default_fetch", _emitter)
    _seed(monkeypatch, lr, [])
    box.logs = _LogRec()
    saved = []
    for name in LOGGERS:
        lg = logging.getLogger(name)
        saved.append((lg, lg.level))
        lg.setLevel(logging.INFO)
        lg.addHandler(box.logs)
    try:
        yield box
    finally:
        for lg, level in saved:
            lg.removeHandler(box.logs)
            lg.setLevel(level)


def _reset(h):
    h.transport.calls.clear()
    h.transport.script = {}
    h.transport.hooks = {}
    h.cache.reads.clear()
    h.cache.writes.clear()
    h.cache.hit = None
    h.logs.rows.clear()
    for name in ("slots", "validated", "mono", "admin", "memo_reads", "emitter"):
        getattr(h, name).clear()


def _config(h, spelling, d14, rows):
    """The FULL configuration (B1) with the switch in ``spelling``."""
    _set(h.mp, SWITCH, spelling)
    _set(h.mp, D14, d14)
    h.mp.setenv(UCP, "true")
    h.mp.setenv(PDP, "true")
    h.mp.setenv("ENABLE_PAGE_SCRAPE", "true")
    _seed(h.mp, h.lr, rows)


def _feed(h, url=FEED_A, domain=HOST_A):
    return h.sps._fetch_feed_body(url, domain, log_tag="UCP_JSON")


def _counts(h):
    got = h.lr._ATTEMPTS_CTX.get()
    return dict(got) if isinstance(got, dict) else got


def _compare(h, d14, make):
    """A compare-shaped flow: the per-compare scope and (D14 ON) the attempt
    aggregator bound first, as _init_provider_attempts does, then ``make()``."""
    bind = _need(h.ps, "bind_shopify_named_read_scope")

    async def flow():
        bind()
        if d14:
            h.lr.bind_attempts()
        got = await make()
        return got, _counts(h), [sorted(v) for v in _scope_values()]

    return flow


def _catalog(h, domain=HOST_A):
    return lambda: h.ps._fetch_shopify_catalog(domain)


def _empty_currency_answers():
    """The /meta.json answers that leave the currency empty (E3-E8 of the spec):
    (name, script, the OFF follow tail, OFF lines, ON lines in a bound scope)."""
    return [
        ("http_429", {META_A: _Resp(429, "slow down")}, [], [],
         [LIVE_ENDED % (HOST_A, "throttled", 429)]),
        ("http_403", {META_A: _Resp(403, "no")}, [], [],
         [LIVE_ENDED % (HOST_A, "refused", 403)]),
        ("http_503", {META_A: _Resp(503, "busy")}, [], [],
         [LIVE_ENDED % (HOST_A, "throttled", 503)]),
        ("challenge_header", {META_A: _Resp(403, "", CHALLENGE_MARK)}, [], [],
         [LIVE_ENDED % (HOST_A, "challenge", 403)]),
        ("challenge_walled_200", {META_A: _Resp(200, WALLED_HTML, HTML_TYPE)}, [], [NOT_JSON],
         [LIVE_ENDED % (HOST_A, "challenge", 200), NOT_JSON]),
        ("redirect_301", {META_A: _redirect(HOME_A, 301), HOME_A: _Resp(200, PLAIN_HTML, HTML_TYPE)},
         [["follow", HOME_A, {}]], [NOT_JSON], []),
        ("http_404", {META_A: _Resp(404, "missing")}, [], [], []),
        ("http_500", {META_A: _Resp(500, "oops")}, [], [], []),
        ("timeout", {META_A: TimeoutError("synthetic timeout")}, [], [TIMED_OUT], [TIMED_OUT]),
        ("html_200", {META_A: _Resp(200, PLAIN_HTML, HTML_TYPE)}, [], [NOT_JSON], [NOT_JSON]),
        ("json_no_currency", {META_A: _Resp(200, json.dumps({"name": "synthetic"}), JSON_TYPE)},
         [], [], []),
        ("json_empty_currency", {META_A: _Resp(200, json.dumps({"currency": ""}), JSON_TYPE)},
         [], [], []),
    ]


def _cat_script(extra):
    script = {CAT_A: _Resp(200, CAT_TEXT, JSON_TYPE)}
    script.update(extra)
    return script


# ---------------------------------------------------------------------------
# PIN rows (green at base)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("d14", D14_STATES, ids=D14_IDS)
@pytest.mark.parametrize("spelling", OFF_SPELLINGS, ids=OFF_IDS)
def test_p1_off_currency_less_keeps_6h(h, spelling, d14):
    _config(h, spelling, d14, [_row(HOST_A, rules=META_RULES)])
    for name, script, off_tail, off_lines, _on_lines in _empty_currency_answers():
        _reset(h)
        h.transport.script = _cat_script(script)
        got, counts, scope = _run(_compare(h, d14, _catalog(h)))
        calls = [["get", CAT_A, BASE_KW], ["get", META_A, BASE_KW]] + off_tail
        assert h.transport.calls == calls, (name, h.transport.calls)
        assert h.logs.of(PS_LOG) == off_lines, (name, h.logs.rows)
        assert h.logs.of(SPS_LOG) == [] and h.logs.of(LR_LOG) == [], (name, h.logs.rows)
        assert got == CAT_NONE, (name, got)
        assert h.cache.reads == [KEY_A], name
        assert h.cache.writes == [[KEY_A, CAT_NONE, SIX_HOURS]], (name, h.cache.writes)
        assert counts == ({} if d14 else None), (name, counts)
        assert scope == [], (name, scope)
        assert h.memo_reads == [] and h.mono == [] and h.admin == [], name
        assert h.slots == [] and h.validated == [] and h.emitter == [], name


@pytest.mark.parametrize("d14", D14_STATES, ids=D14_IDS)
@pytest.mark.parametrize("spelling", ON_SPELLINGS, ids=ON_IDS)
def test_p2_on_with_currency_keeps_6h(h, spelling, d14):
    _config(h, spelling, d14, [_row(HOST_A)])
    _reset(h)
    h.transport.script = _cat_script({META_A: _Resp(200, META_BHD, JSON_TYPE)})
    got, counts, scope = _run(_compare(h, d14, _catalog(h)))
    assert h.transport.calls == [["get", CAT_A, _named_kw(5)], ["get", META_A, _named_kw(5)]], (
        h.transport.calls)
    assert h.logs.of(PS_LOG) == [] and h.logs.of(LR_LOG) == [], h.logs.rows
    assert got == CAT_OK, got
    assert scope == [[]], scope
    assert h.cache.reads == [KEY_A]
    assert h.cache.writes == [[KEY_A, CAT_OK, SIX_HOURS]], h.cache.writes


@pytest.mark.parametrize("d14", D14_STATES, ids=D14_IDS)
@pytest.mark.parametrize("spelling", OFF_SPELLINGS + ON_SPELLINGS, ids=OFF_IDS + ON_IDS)
def test_p3_hits_served_as_stored(h, spelling, d14):
    on = spelling in ON_SPELLINGS
    _config(h, spelling, d14, [_row(HOST_A)] if on else [_row(HOST_A, rules=META_RULES)])
    for domain in (HOST_A, "www." + HOST_A.upper()):
        _reset(h)
        h.cache.hit = copy.deepcopy(CAT_NONE)
        h.transport.script = _cat_script({META_A: _Resp(200, META_BHD, JSON_TYPE)})
        got, counts, scope = _run(_compare(h, d14, _catalog(h, domain)))
        assert got == CAT_NONE and "_store_currency" in got, (domain, got)
        assert h.transport.calls == [], (domain, h.transport.calls)
        assert h.cache.reads == [KEY_A] and h.cache.writes == [], (domain, h.cache.writes)
        assert h.memo_reads == [] and h.mono == [], domain
        assert h.logs.rows == [], (domain, h.logs.rows)
        assert counts == ({} if d14 else None), (domain, counts)
        assert scope == ([[]] if on else []), (domain, scope)


P4_KINDS = ["throttled_429", "refused_403", "throttled_503", "challenge_header", "challenge_walled_200"]


def _refusal_answer(kind):
    return {
        "throttled_429": (_Resp(429, "slow down"), "throttled", 429),
        "refused_403": (_Resp(403, "no"), "refused", 403),
        "throttled_503": (_Resp(503, "busy"), "throttled", 503),
        "challenge_header": (_Resp(403, "", CHALLENGE_MARK), "challenge", 403),
        "challenge_walled_200": (_Resp(200, WALLED_HTML, HTML_TYPE), "challenge", 200),
    }[kind]


@pytest.mark.parametrize("d14", D14_STATES, ids=D14_IDS)
@pytest.mark.parametrize("kind", P4_KINDS)
def test_p4_currency_refusal_ends_host(h, kind, d14):
    bind = _need(h.ps, "bind_shopify_named_read_scope")
    answer, reason, status = _refusal_answer(kind)
    _config(h, "true", d14, [_row(HOST_A)])
    _reset(h)
    h.transport.script = _cat_script({META_A: answer, FEED_A: _Resp(200, FEED_TEXT),
                                      FEED_A_WWW: _Resp(200, FEED_TEXT)})

    async def flow():
        bind()
        if d14:
            h.lr.bind_attempts()
        first = await h.ps._fetch_shopify_catalog(HOST_A)
        sent_first = len(h.transport.calls)
        feed = await _feed(h)
        feed_www = await _feed(h, FEED_A_WWW, HOST_A)
        cur = await h.ps._fetch_shopify_currency(HOST_A)
        sent_later = len(h.transport.calls) - sent_first
        return first, sent_first, feed, feed_www, cur, sent_later

    first, sent_first, feed, feed_www, cur, sent_later = _run(flow)
    assert sent_first == 2 and sent_later == 0, h.transport.calls
    assert h.transport.calls == [["get", CAT_A, _named_kw(5)], ["get", META_A, _named_kw(5)]], (
        h.transport.calls)
    assert first == CAT_NONE, first
    assert (feed, feed_www, cur) == (None, None, None)
    ended = [m for m in h.logs.live() if m.startswith("[SHOPIFY_LIVE] host ended ")]
    assert ended == [LIVE_ENDED % (HOST_A, reason, status)], h.logs.rows
    skips = [m for m in h.logs.live() if m.startswith("[SHOPIFY_LIVE] skip ")]
    assert skips == [LIVE_SKIP % (HOST_A, "ended")] * 3, h.logs.rows
    assert h.slots == [], h.slots
    assert [w[:2] for w in h.cache.writes] == [[KEY_A, CAT_NONE]], h.cache.writes


@pytest.mark.parametrize("d14", D14_STATES, ids=D14_IDS)
def test_p5_ended_line_once_per_host(h, d14):
    bind = _need(h.ps, "bind_shopify_named_read_scope")
    observe = _need(h.ps, "shopify_named_read_observe")
    _config(h, "true", d14, [_row(HOST_A)])
    _reset(h)

    async def bound():
        bind()
        if d14:
            h.lr.bind_attempts()
        observe(META_A, _Resp(429, "slow down"))
        observe(CAT_A_WWW, _Resp(403, "no"))
        observe(FEED_A, _Resp(403, "", CHALLENGE_MARK))
        return [sorted(v) for v in _scope_values()]

    assert _run(bound) == [[HOST_A]]
    assert h.logs.live() == [LIVE_ENDED % (HOST_A, "throttled", 429)], h.logs.rows
    _reset(h)

    async def unbound():
        observe(META_A, _Resp(429, "slow down"))
        observe(CAT_A_WWW, _Resp(403, "no"))
        observe(FEED_A, _Resp(403, "", CHALLENGE_MARK))
        return _scope_values()

    assert _run(unbound) == []
    assert h.logs.live() == [], h.logs.rows
    assert h.transport.calls == []


# ---------------------------------------------------------------------------
# RED rows (AssertionError at base: the catalog write keeps 6 hours)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("d14", D14_STATES, ids=D14_IDS)
@pytest.mark.parametrize("spelling", ON_SPELLINGS, ids=ON_IDS)
def test_r1_on_empty_currency_short_window(h, spelling, d14):
    assert h.ps._SHOPIFY_NEG_TTL == MISS_WINDOW
    _config(h, spelling, d14, [_row(HOST_A)])
    ttls = []
    for name, script, _off_tail, _off_lines, on_lines in _empty_currency_answers():
        _reset(h)
        h.transport.script = _cat_script(script)
        got, counts, scope = _run(_compare(h, d14, _catalog(h)))
        calls = [["get", CAT_A, _named_kw(5)], ["get", META_A, _named_kw(5)]]
        assert h.transport.calls == calls, (name, h.transport.calls)
        assert h.logs.of(PS_LOG) == on_lines, (name, h.logs.rows)
        assert h.logs.of(SPS_LOG) == [] and h.logs.of(LR_LOG) == [], (name, h.logs.rows)
        assert got == CAT_NONE, (name, got)
        assert h.cache.reads == [KEY_A], name
        assert [w[:2] for w in h.cache.writes] == [[KEY_A, CAT_NONE]], (name, h.cache.writes)
        ttls.append((name, h.cache.writes[0][2]))
    assert [pair for pair in ttls if pair[1] != MISS_WINDOW] == [], ttls


@pytest.mark.parametrize("d14", D14_STATES, ids=D14_IDS)
def test_r2_on_currency_refused_by_record(h, d14):
    _config(h, "true", d14, [_row(HOST_A, rules=META_RULES)])
    _reset(h)
    h.transport.script = _cat_script({META_A: _Resp(200, META_BHD, JSON_TYPE)})
    got, counts, scope = _run(_compare(h, d14, _catalog(h)))
    assert h.transport.calls == [["get", CAT_A, _named_kw(5)]], h.transport.calls
    if d14:
        assert h.logs.live() == [], h.logs.rows
        assert h.logs.of(LR_LOG) == [D14_SKIP % (HOST_A, "robots")], h.logs.rows
        assert counts == {("shopify", HOST_A, "robots_skip"): 1}, counts
    else:
        assert h.logs.live() == [LIVE_SKIP % (HOST_A, "robots")], h.logs.rows
        assert h.logs.of(LR_LOG) == [], h.logs.rows
    assert got == CAT_NONE, got
    assert h.emitter == []
    assert h.cache.writes == [[KEY_A, CAT_NONE, MISS_WINDOW]], h.cache.writes


R3_KINDS = ["ended_by_other_read", "catalog_challenge_header"]


@pytest.mark.parametrize("d14", D14_STATES, ids=D14_IDS)
@pytest.mark.parametrize("kind", R3_KINDS)
def test_r3_on_host_ended_before_currency(h, kind, d14):
    observe = _need(h.ps, "shopify_named_read_observe")
    _config(h, "true", d14, [_row(HOST_A)])
    _reset(h)
    if kind == "ended_by_other_read":
        h.transport.script = _cat_script({META_A: _Resp(200, META_BHD, JSON_TYPE)})
        h.transport.hooks[CAT_A] = lambda: observe(OTHER_A, _Resp(429, "slow down"))
        ended = LIVE_ENDED % (HOST_A, "throttled", 429)
    else:
        marked = dict(JSON_TYPE, **CHALLENGE_MARK)
        h.transport.script = {CAT_A: _Resp(200, CAT_TEXT, marked), META_A: _Resp(200, META_BHD, JSON_TYPE)}
        ended = LIVE_ENDED % (HOST_A, "challenge", 200)
    got, counts, scope = _run(_compare(h, d14, _catalog(h)))
    assert h.transport.calls == [["get", CAT_A, _named_kw(5)]], h.transport.calls
    assert h.logs.live() == [ended, LIVE_SKIP % (HOST_A, "ended")], h.logs.rows
    assert h.logs.of(LR_LOG) == [], h.logs.rows
    assert scope == [[HOST_A]], scope
    assert got == CAT_NONE, got
    assert h.cache.writes == [[KEY_A, CAT_NONE, MISS_WINDOW]], h.cache.writes
