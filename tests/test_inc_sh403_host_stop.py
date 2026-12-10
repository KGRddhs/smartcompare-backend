"""INC-SH403 HOST-STOP: the live path stops asking a host that refused it.

With ``ENABLE_HOST_STOP_AFTER_REFUSAL`` ON (default OFF, read per call) a 403, a
429 or the header ``cf-mitigated: challenge`` (any status but 503) at one of the
three Shopify request sites (the catalogue read, its ``/meta.json``, the
product-feed fetch) writes a stop for the WHOLE host (``host_stop:<host>``, the
deadline as the value, a process memory with the same deadline,
``HOST_STOP_HOURS`` hours, default 24, above 168 also 24, never under 60
seconds); those three sites and the two generic page fetchers then skip that host
until the deadline. A 503 is never a stop and the body is never read (a wall
phrase in a page is no refusal). The page fetchers never write.

RED rows (``test_red_*``) fail at base on an AssertionError only: the new module
is reached through ``_hs_module`` (None when it cannot be imported) and every new
name through ``_need``. PIN rows (``test_pin_*``) pass at base and after. FIX2
rows (``test_f2_*``): the fresh check after every wait, the refusal read from
the status and the headers only, the knob's cap, the adversary's mutants M1 to
M8.

Every transport is faked: ``curl_cffi.requests.get`` (a recorder), the price
cache seams of price_service, the redis client of cache_service (an in-memory
fake on a fake clock), the per-domain slot (the F2-A rows run the module's own
slot with a short spacing), the SSRF validator and the memo seams of
live_robots. NO request to any shop or site. Synthetic hosts only; pure ASCII.
"""
from __future__ import annotations

import ast
import asyncio
import contextvars
import copy
import importlib
import inspect
import json
import logging
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urljoin

import pytest

SWITCH = "ENABLE_HOST_STOP_AFTER_REFUSAL"
KNOB = "HOST_STOP_HOURS"
NAMED = "ENABLE_SHOPIFY_NAMED_LIVE_READ"
D14 = "ENABLE_LIVE_ROBOTS_REGISTRY"
UCP = "ENABLE_UCP_JSON_PRICE"
PDP = "ENABLE_SHOPIFY_PDP_JSON"
ANCHOR = "ENABLE_WALL_SIGNATURE_ANCHOR"
HS_NAME = "app.services.host_stop"
KNOBS = {
    "MERCHANT_REGISTRY_MEMO_SECONDS": "600",
    "MERCHANT_REGISTRY_READ_TIMEOUT_SECONDS": "5",
    "MERCHANT_REGISTRY_MAX_STALE_SECONDS": "3600",
}
CLEARED_ENV = (
    SWITCH, KNOB, NAMED, D14, UCP, PDP, ANCHOR, "ENABLE_LIVE_ROBOTS_HEALTH_FLUSH",
    "ENABLE_PRICE_PATH_REDIS_OFFLOOP", "ENABLE_OFFLOOP_DNS_RESOLVE",
    "ENABLE_NOT_A_PDP_FILTER", "ENABLE_MERCHANT_REGISTRY_DB",
    "ENABLE_PRICE_PARSE_OFFLOAD", "ENABLE_PAGE_SCRAPE",
) + tuple(KNOBS)
OFF5 = [None, "false", "0", "off", ""]
OFF5_IDS = ["unset", "false", "zero", "off", "empty"]
ON_SPELLINGS = ["true", "1", "yes", "on", " TRUE "]

PS_LOG = "app.services.price_service"
SPS_LOG = "app.services.shopify_pdp_service"
LR_LOG = "app.services.live_robots"
LEVEL_LOGGERS = ("", "app", "app.services", PS_LOG, SPS_LOG, LR_LOG, HS_NAME)
PREFIXES = ("[PRICE]", "[UCP_JSON]", "[SHOPIFY_JS]", "[HOST_STOP]", "[SHOPIFY_LIVE]")

HOST = "shop.example.bh"
SUB = "eu.shop.example.bh"
OTHER = "other.example.bh"
CAT = "https://" + HOST + "/products.json?limit=250"
META = "https://" + HOST + "/meta.json"
CAT_SUB = "https://" + SUB + "/products.json?limit=250"
CAT_OTHER = "https://" + OTHER + "/products.json?limit=250"
FEED = "https://" + HOST + "/products/synthetic-oud.json"
FEED_WWW = "https://www." + HOST + "/products/synthetic-oud.json"
FEED_SUB = "https://" + SUB + "/products/synthetic-oud.json"
PAGE = "https://" + HOST + "/products/synthetic-oud"
PAGE_WWW = "https://www." + HOST + "/products/synthetic-oud"
PAGE_SUB = "https://" + SUB + "/products/synthetic-oud"
KEY = "host_stop:" + HOST
KEY_SUB = "host_stop:" + SUB
KEY_OTHER = "host_stop:" + OTHER
NOW = datetime(2026, 11, 1, 12, 0, tzinfo=timezone.utc)
T0 = 1000.0
CLOCK0 = 1796000000.0
DAY = 86400

CAT_DATA = {"products": [{"id": 1, "title": "Synthetic Oud Eau de Parfum 100ml", "variants": []}]}
CAT_TEXT = json.dumps(CAT_DATA)
META_BHD = json.dumps({"currency": "bhd"})
WALLED_HTML = "<html><head><title>Just a moment...</title></head><body>cf_chl_opt</body></html>"
PLAIN_HTML = "<html><head><title>Synthetic store</title></head><body><p>Welcome</p></body></html>"
JSON_TYPE = {"content-type": "application/json"}
HTML_TYPE = {"content-type": "text/html"}
CHALLENGE_HDR = dict(HTML_TYPE, **{"cf-mitigated": "challenge"})

BASE_KW = {"allow_redirects": True, "impersonate": "chrome", "timeout": 5}
FEED_KW = {"allow_redirects": False, "impersonate": "chrome", "timeout": 12}
PAGE_KW = {"allow_redirects": True, "impersonate": "chrome", "timeout": 5}
SAME_KW = {"allow_redirects": False, "impersonate": "chrome", "timeout": 5}

STOPPED = "[HOST_STOP] stopped host=%s reason=%s status=%s hours=%s"
SKIP = "[HOST_STOP] skip host=%s"
LIVE_ENDED = "[SHOPIFY_LIVE] host ended host=%s reason=%s status=%s"


# ---------------------------------------------------------------------------
# harness
# ---------------------------------------------------------------------------

def _hs_module():
    """The new module, or None when it cannot be imported (base)."""
    try:
        return importlib.import_module(HS_NAME)
    except Exception:  # noqa: BLE001 - not built yet
        return None


def _need_mod(h):
    assert h.hs is not None, "app.services.host_stop is missing (INC-SH403 not implemented)"
    return h.hs


def _need(mod, name):
    assert mod is not None, "app.services.host_stop is missing (INC-SH403 not implemented)"
    obj = getattr(mod, name, None)
    assert obj is not None, "%s.%s is missing (INC-SH403 not implemented)" % (mod.__name__, name)
    return obj


def _set(mp, name, value):
    if value is None:
        mp.delenv(name, raising=False)
    else:
        mp.setenv(name, value)


def _run(make):
    """Run one coroutine in a FRESH context (no scope leaks between rows)."""
    return contextvars.Context().run(asyncio.run, make())


async def _acall(fn, *args):
    res = fn(*args)
    if inspect.isawaitable(res):
        res = await res
    return res


def _bind():
    """The comparison's own bind: the real _init_provider_attempts."""
    from app.services.structured_comparison_service import StructuredComparisonService

    svc = StructuredComparisonService.__new__(StructuredComparisonService)
    svc._init_provider_attempts()
    return svc


def _seq(makers, bind=True):
    """One comparison (bind=True) or one unbound run: the makers in order."""
    async def flow():
        if bind:
            _bind()
        out = []
        for make in makers:
            out.append(await make())
        return out

    return _run(flow)


def _named_headers():
    from app.services import robots_eval

    return {"User-Agent": robots_eval.QARENBOT_UA, "Accept": "*/*"}


def _named_kw(timeout):
    return {"allow_redirects": False, "headers": _named_headers(), "timeout": timeout}


def _iso(moment):
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def _robots(origin):
    return {
        "state": "allow",
        "status": 200,
        "fetched_at": _iso(NOW - timedelta(hours=1)),
        "next_reread": _iso(NOW + timedelta(hours=23)),
        "crawl_delay": None,
        "source": "robots_txt",
        "probed": "/",
        "rules": {"qarenbot": [["allow", "/"]], "star": [["allow", "/"]]},
        "origin": origin,
    }


def _row(host):
    return {"host": host, "status": "live", "deny": False, "robots": _robots("https://" + host),
            "challenge": None}


def _seed(mp, lr, rows, cold=False):
    """The memo as live_robots holds it after one good load (or a cold memo)."""
    from app.services import deny_hosts

    state = {"rows": None, "loaded_at": None, "good_at": None, "warned_at": None}
    if not cold:
        view = {}
        for raw in rows:
            host = deny_hosts.normalize_host(raw["host"])
            item = {key: copy.deepcopy(raw.get(key))
                    for key in ("host", "status", "deny", "robots", "challenge")}
            item["host"] = host
            view[host] = item
        state.update(rows=view, loaded_at=T0, good_at=T0)
    mp.setattr(lr, "_STATE", state)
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
    """The curl_cffi.requests.get recorder. A scripted entry is a response, an
    exception, a callable (called with the url) or a FIFO list (the last item
    sticks); unscripted urls answer 404. With allow_redirects=True a 3xx is
    followed here as the library would."""

    def __init__(self):
        self.calls = []
        self.script = {}
        self._lock = threading.Lock()

    def _next(self, url):
        entry = self.script.get(url)
        if entry is None:
            return _Resp(404, "not found")
        if isinstance(entry, list):
            entry = entry.pop(0) if len(entry) > 1 else entry[0]
        if callable(entry) and not isinstance(entry, (_Resp, BaseException)):
            entry = entry(url)
        return entry

    def __call__(self, url, **kwargs):
        with self._lock:
            self.calls.append(["get", url, _norm_kw(kwargs)])
        resp = self._next(url)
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
    """price_service's get_cached / set_cached (the catalogue cache)."""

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


class _Clock:
    def __init__(self):
        self.t = CLOCK0

    def __call__(self):
        return self.t


class SyntheticCacheError(Exception):
    """The fake redis is down."""


class _Redis:
    """An in-memory stand-in for cache_service.redis_client on the fake clock."""

    def __init__(self, clock):
        self.clock = clock
        self.data = {}
        self.ops = []
        self.writes = []
        self.threads = []
        self.fail_read = False
        self.fail_write = False
        self._lock = threading.Lock()

    def _note(self, op, key):
        self.ops.append((op, key))
        self.threads.append(threading.current_thread().name)

    def _live(self, key):
        entry = self.data.get(key)
        if entry is None:
            return None
        if entry[1] is not None and self.clock() >= entry[1]:
            del self.data[key]
            return None
        return entry

    def _store(self, key, value, ttl):
        if self.fail_write:
            raise SyntheticCacheError("synthetic cache down")
        if isinstance(value, bytes):
            value = value.decode("utf-8")
        elif not isinstance(value, str):
            value = str(value)
        expire = None if not ttl else self.clock() + float(ttl)
        self.data[key] = [value, expire]
        self.writes.append([key, value, ttl])

    def get(self, key, *args, **kwargs):
        with self._lock:
            self._note("get", key)
            if self.fail_read:
                raise SyntheticCacheError("synthetic cache down")
            entry = self._live(key)
            return None if entry is None else entry[0]

    def mget(self, keys, *more, **kwargs):
        keys = list(keys) if isinstance(keys, (list, tuple)) else [keys] + list(more)
        return [self.get(k) for k in keys]

    def exists(self, *keys):
        with self._lock:
            for key in keys:
                self._note("exists", key)
            if self.fail_read:
                raise SyntheticCacheError("synthetic cache down")
            return sum(1 for key in keys if self._live(key) is not None)

    def ttl(self, key):
        with self._lock:
            self._note("ttl", key)
            if self.fail_read:
                raise SyntheticCacheError("synthetic cache down")
            entry = self._live(key)
            if entry is None:
                return -2
            if entry[1] is None:
                return -1
            return int(entry[1] - self.clock())

    def pttl(self, key):
        got = self.ttl(key)
        return got if got < 0 else got * 1000

    def set(self, key, value, ex=None, px=None, nx=False, xx=False, exat=None, pxat=None,
            *args, **kwargs):
        with self._lock:
            self._note("set", key)
            ttl = None
            if ex:
                ttl = ex.total_seconds() if isinstance(ex, timedelta) else ex
            elif px:
                ttl = (px.total_seconds() * 1000 if isinstance(px, timedelta) else px) / 1000.0
            elif exat:
                ttl = float(exat) - self.clock()
            elif pxat:
                ttl = float(pxat) / 1000.0 - self.clock()
            if nx and self._live(key) is not None:
                return None
            self._store(key, value, ttl)
            return True

    def setex(self, key, ttl, value):
        with self._lock:
            self._note("setex", key)
            if isinstance(ttl, timedelta):
                ttl = ttl.total_seconds()
            self._store(key, value, ttl)
            return True

    def psetex(self, key, ms, value):
        with self._lock:
            self._note("psetex", key)
            self._store(key, value, float(ms) / 1000.0)
            return True

    def expire(self, key, seconds):
        with self._lock:
            self._note("expire", key)
            entry = self._live(key)
            if entry is None:
                return False
            entry[1] = self.clock() + float(seconds)
            return True

    def delete(self, *keys):
        with self._lock:
            for key in keys:
                self._note("delete", key)
            return sum(1 for key in keys if self.data.pop(key, None) is not None)

    def host_keys(self):
        with self._lock:
            return sorted(k for k in list(self.data) if k.startswith("host_stop:")
                          and self._live(k) is not None)

    def stop_writes(self, key=None):
        return [w for w in self.writes if w[0].startswith("host_stop:")
                and (key is None or w[0] == key)]

    def stop_reads(self):
        return [o for o in self.ops if o[1].startswith("host_stop:")
                and o[0] in ("get", "exists", "ttl")]

    def copy_key(self, src, dst):
        with self._lock:
            entry = self._live(src)
            assert entry is not None, "no live %s to copy" % src
            self.data[dst] = list(entry)


class _LogRec(logging.Handler):
    def __init__(self):
        super().__init__(level=logging.INFO)
        self.rows = []
        self._lock2 = threading.Lock()

    def emit(self, record):
        try:
            msg = record.getMessage()
        except Exception:  # noqa: BLE001
            msg = str(record.msg)
        with self._lock2:
            self.rows.append((record.name, record.levelno, msg))

    def marked(self):
        return [r[2] for r in self.rows if r[2].startswith(PREFIXES)]

    def hs(self):
        return [r[2] for r in self.rows if r[2].startswith("[HOST_STOP]")]

    def count(self, line):
        return sum(1 for r in self.rows if r[2] == line)


class _Harness:
    pass


@pytest.fixture(autouse=True)
def _hs_final():
    """Torn down LAST (after monkeypatch's undo): a fresh host_stop module, so no
    process memory of a row leaks into another file."""
    yield
    mod = sys.modules.get(HS_NAME)
    if mod is not None:
        try:
            importlib.reload(mod)
        except Exception:  # noqa: BLE001 - teardown never fails a row
            pass


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    import app.main  # noqa: F401  (FIRST: the dotenv-override hazard)

    for name in CLEARED_ENV:
        monkeypatch.delenv(name, raising=False)
    for name, value in KNOBS.items():
        monkeypatch.setenv(name, value)
    yield


def _fresh_hs(box):
    """A new process as far as host_stop knows: the module re-executed (its
    memory empty) over the same fake redis and clock."""
    mod = _hs_module()
    if mod is not None:
        mod = importlib.reload(mod)
        if hasattr(mod, "redis_client"):
            box.mp.setattr(mod, "redis_client", box.redis)
    box.hs = mod
    return mod


@pytest.fixture
def h(monkeypatch):
    import curl_cffi.requests as curl_requests

    from app.services import cache_service as cs
    from app.services import live_robots as lr
    from app.services import price_service as ps
    from app.services import robots_registry as rr
    from app.services import shopify_pdp_service as sps
    from app.utils import url_validator

    box = _Harness()
    box.mp, box.lr, box.ps, box.sps, box.cs = monkeypatch, lr, ps, sps, cs
    box.transport = _Transport()
    monkeypatch.setattr(curl_requests, "get", box.transport)
    box.cache = _Cache()
    monkeypatch.setattr(ps, "get_cached", box.cache.get)
    monkeypatch.setattr(ps, "set_cached", box.cache.set)
    box.clock = _Clock()
    monkeypatch.setattr(time, "time", box.clock)
    box.redis = _Redis(box.clock)
    monkeypatch.setattr(cs, "redis_client", box.redis)

    async def _slot(domain):
        return None

    async def _validate(url):
        return True

    async def _emitter(*args, **kwargs):
        raise AssertionError("the robots emitter was reached")

    box.real_slot = sps._await_domain_slot  # the module's own slot (F2-A rows)
    monkeypatch.setattr(sps, "_await_domain_slot", _slot)
    monkeypatch.setattr(url_validator, "_validate_url_offloop_or_sync", _validate)
    monkeypatch.setattr(lr, "_monotonic", lambda: T0)
    monkeypatch.setattr(lr, "_now", lambda: NOW)
    monkeypatch.setattr(lr, "_admin_client", lambda *a, **k: None)
    monkeypatch.setattr(rr, "default_fetch", _emitter)
    _seed(monkeypatch, lr, [], cold=True)
    _fresh_hs(box)
    box.logs = _LogRec()
    saved = []
    for name in LEVEL_LOGGERS:
        lg = logging.getLogger(name)
        saved.append((lg, lg.level))
        lg.setLevel(logging.INFO)
    root = logging.getLogger()
    root.addHandler(box.logs)
    try:
        yield box
    finally:
        root.removeHandler(box.logs)
        for lg, level in saved:
            lg.setLevel(level)


def _on(h, named=False, rows=None):
    """The switch ON, the feed flags and the page scrape ON; INC-SH1 as asked."""
    h.mp.setenv(SWITCH, "true")
    h.mp.setenv(UCP, "true")
    h.mp.setenv(PDP, "true")
    h.mp.setenv("ENABLE_PAGE_SCRAPE", "true")
    if named:
        h.mp.setenv(NAMED, "true")
        _seed(h.mp, h.lr, rows or [_row(HOST), _row(SUB), _row(OTHER)])


# site makers (each returns a zero-argument coroutine maker)

def _cat(h, domain=HOST):
    return lambda: h.ps._fetch_shopify_catalog(domain)


def _meta(h, domain=HOST):
    return lambda: h.ps._fetch_shopify_currency(domain)


def _feed(h, url=FEED, domain=HOST):
    return lambda: h.sps._fetch_feed_body(url, domain, log_tag="UCP_JSON")


def _page(h, url=PAGE):
    return lambda: h.ps.curl_fetch_html(url)


def _same(h, url=PAGE, domain=HOST):
    return lambda: h.ps.curl_fetch_html_same_site(url, domain)


def _obs(h, target, status, headers=None, body=""):
    return lambda: _acall(_need(h.hs, "observe"), target, status, dict(headers or {}), body)


def _adm(h, target):
    return lambda: _acall(_need(h.hs, "admit"), target)


def _deadline_of(raw):
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        value = raw
    return float(value)


# ---------------------------------------------------------------------------
# (A) the module alone
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("spelling", OFF5, ids=OFF5_IDS)
def test_red_a_switch_off_does_nothing(h, spelling):
    hs = _need_mod(h)
    _set(h.mp, SWITCH, spelling)
    assert _need(hs, "stop_enabled")() is False
    got = _seq([_obs(h, PAGE, 403), _obs(h, PAGE, 429), _obs(h, PAGE, 200, CHALLENGE_HDR, WALLED_HTML),
                _adm(h, PAGE), _adm(h, HOST)], bind=False)
    assert got[3] is True and got[4] is True, got
    assert h.redis.ops == [], h.redis.ops
    assert h.logs.hs() == [], h.logs.rows


def test_red_a_switch_on_spellings(h):
    hs = _need_mod(h)
    reader = _need(hs, "stop_enabled")
    for value in ON_SPELLINGS:
        h.mp.setenv(SWITCH, value)
        assert reader() is True, repr(value)
    for value in OFF5 + ["garbage", "tru", "enabled"]:
        _set(h.mp, SWITCH, value)
        assert reader() is False, repr(value)


@pytest.mark.parametrize("knob,ttl,hours", [
    (None, DAY, "24"), ("garbage", DAY, "24"), ("0", DAY, "24"), ("-3", DAY, "24"), ("2", 7200, "2"),
], ids=["unset", "garbage", "zero", "negative", "two_hours"])
def test_red_a_lifetime(h, knob, ttl, hours):
    _need_mod(h)
    _on(h)
    _set(h.mp, KNOB, knob)
    _seq([_obs(h, PAGE, 403, {}, "no")], bind=False)
    writes = h.redis.stop_writes()
    assert len(writes) == 1 and writes[0][0] == KEY, h.redis.writes
    assert writes[0][2] is not None and float(writes[0][2]) == float(ttl), writes
    assert abs(_deadline_of(writes[0][1]) - (CLOCK0 + ttl)) <= 1.0, writes
    assert h.logs.hs() == [STOPPED % (HOST, "refused", 403, hours)], h.logs.rows


def test_red_a_lifetime_fraction_never_under_a_minute(h):
    _need_mod(h)
    _on(h)
    h.mp.setenv(KNOB, "0.0001")
    got = _seq([_obs(h, PAGE, 403, {}, "no"), _adm(h, PAGE)], bind=False)
    writes = h.redis.stop_writes()
    assert len(writes) == 1 and writes[0][2] is not None, h.redis.writes
    assert 60 <= float(writes[0][2]) <= DAY, writes
    assert got[1] is False, got
    h.clock.t = CLOCK0 + 30
    assert _seq([_adm(h, PAGE)], bind=False) == [False]


def test_red_a_429_gets_the_full_lifetime(h):
    _need_mod(h)
    _on(h)
    h.mp.setenv(KNOB, "2")
    _seq([_obs(h, PAGE, 429, {"Retry-After": "30"}, "slow down")], bind=False)
    writes = h.redis.stop_writes()
    assert len(writes) == 1 and float(writes[0][2]) == 7200.0, h.redis.writes
    assert h.logs.hs() == [STOPPED % (HOST, "throttled", 429, "2")], h.logs.rows


def test_red_a_key_www_against_bare(h):
    _need_mod(h)
    _on(h)
    got = _seq([
        _obs(h, "https://www." + HOST + "/products/x", 403, {}, "no"),
        _adm(h, PAGE), _adm(h, HOST), _adm(h, "https://WWW.SHOP.EXAMPLE.BH/a"),
        _adm(h, PAGE_SUB), _adm(h, "https://example.bh/"),
    ], bind=False)
    assert got[1:] == [False, False, False, True, True], got
    assert h.redis.host_keys() == [KEY], h.redis.data
    assert h.logs.count(STOPPED % (HOST, "refused", 403, "24")) == 1, h.logs.rows


def test_red_a_key_subdomain_against_apex(h):
    _need_mod(h)
    _on(h)
    got = _seq([_obs(h, PAGE_SUB, 403, {}, "no"), _adm(h, PAGE), _adm(h, PAGE_SUB)], bind=False)
    assert got[1:] == [True, False], got
    assert h.redis.host_keys() == [KEY_SUB], h.redis.data


@pytest.mark.parametrize("status,headers,body,reason", [
    (403, {}, "no", "refused"),
    (429, {}, "slow down", "throttled"),
    (403, CHALLENGE_HDR, WALLED_HTML, "challenge"),
    (200, CHALLENGE_HDR, WALLED_HTML, "challenge"),
], ids=["http_403", "http_429", "challenge_header", "challenge_header_200"])
def test_red_a_answers_that_write_a_stop(h, status, headers, body, reason):
    _need_mod(h)
    _on(h)
    got = _seq([_obs(h, PAGE, status, headers, body), _adm(h, PAGE)], bind=False)
    assert got[1] is False, got
    assert h.redis.host_keys() == [KEY], h.redis.data
    assert h.logs.count(STOPPED % (HOST, reason, status, "24")) == 1, h.logs.rows


@pytest.mark.parametrize("status,headers,body", [
    (200, JSON_TYPE, CAT_TEXT), (404, {}, "not found"), (500, {}, "oops"),
    (503, {}, "busy"), (503, HTML_TYPE, PLAIN_HTML), (200, HTML_TYPE, WALLED_HTML),
], ids=["http_200", "http_404", "http_500", "http_503", "http_503_html", "walled_200"])
def test_red_a_answers_that_write_no_stop(h, status, headers, body):
    _need_mod(h)
    _on(h)
    got = _seq([_obs(h, PAGE, status, headers, body), _adm(h, PAGE)], bind=False)
    assert got[1] is True, got
    assert h.redis.stop_writes() == [] and h.redis.host_keys() == [], h.redis.writes
    assert h.logs.hs() == [], h.logs.rows


def test_red_a_cache_read_fails_open(h):
    _need_mod(h)
    _on(h)
    h.redis.fail_read = True
    got = _seq([_adm(h, PAGE)], bind=False)
    h.clock.t = CLOCK0 + 30  # INC-SH403b-T: inside the 60-second clear mark: no second key read
    assert _seq([_adm(h, PAGE)], bind=False) == [True]
    assert h.redis.ops.count(("get", KEY)) == 1, h.redis.ops  # INC-SH403b-T: a missing mark fails here
    h.clock.t = CLOCK0 + 61  # INC-SH403b: past the 60-second clear mark
    got += _seq([_adm(h, HOST)], bind=False)
    assert got == [True, True], got
    assert h.redis.ops.count(("get", KEY)) == 2, h.redis.ops  # INC-SH403b-T: the second admit read the key
    assert h.logs.hs() == [], h.logs.rows


def test_red_a_cache_write_fails_memory_holds(h):
    _need_mod(h)
    _on(h)
    h.redis.fail_write = True
    got = _seq([_obs(h, PAGE, 403, {}, "no"), _adm(h, PAGE)], bind=False)
    assert got[1] is False, got
    assert h.redis.host_keys() == []
    _fresh_hs(h)
    h.redis.fail_write = False
    assert _seq([_adm(h, PAGE)], bind=False) == [True]


def test_red_a_seen_host_stays_stopped_with_cache_down(h):
    _need_mod(h)
    _on(h)
    _seq([_obs(h, PAGE, 403, {}, "no")], bind=False)
    assert h.redis.host_keys() == [KEY], h.redis.data
    h.redis.fail_read = True
    h.redis.fail_write = True
    h.clock.t = CLOCK0 + 23 * 3600
    assert _seq([_adm(h, PAGE)], bind=False) == [False]
    h.clock.t = CLOCK0 + 25 * 3600
    assert _seq([_adm(h, PAGE)], bind=False) == [True]


def test_red_a_admit_copies_the_deadline_from_the_key(h):
    _need_mod(h)
    _on(h)
    h.mp.setenv(KNOB, "2")
    _seq([_obs(h, PAGE, 403, {}, "no")], bind=False)
    assert h.redis.host_keys() == [KEY], h.redis.data
    _fresh_hs(h)
    h.mp.delenv(KNOB, raising=False)
    assert _seq([_adm(h, PAGE)], bind=False) == [False]
    assert h.redis.stop_reads(), h.redis.ops
    h.redis.fail_read = True
    h.clock.t = CLOCK0 + 3600
    assert _seq([_adm(h, PAGE)], bind=False) == [False]
    h.clock.t = CLOCK0 + 3 * 3600
    assert _seq([_adm(h, PAGE)], bind=False) == [True]


def test_red_a_skip_line_unbound_once_per_host_and_hour(h):
    _need_mod(h)
    _on(h)
    _seq([_obs(h, PAGE, 403, {}, "no"), _obs(h, CAT_OTHER, 403, {}, "no"),
          _adm(h, PAGE), _adm(h, PAGE), _adm(h, HOST), _adm(h, CAT_OTHER)], bind=False)
    assert h.logs.count(SKIP % HOST) == 1, h.logs.rows
    assert h.logs.count(SKIP % OTHER) == 1, h.logs.rows
    h.clock.t = CLOCK0 + 2 * 3600
    _seq([_adm(h, PAGE), _adm(h, PAGE)], bind=False)
    assert h.logs.count(SKIP % HOST) == 2, h.logs.rows


def test_red_a_cache_calls_run_on_the_offloop_pool(h):
    _need_mod(h)
    _on(h)
    _seq([_obs(h, PAGE, 403, {}, "no")], bind=False)
    _fresh_hs(h)
    _seq([_adm(h, PAGE)], bind=False)
    assert h.redis.stop_writes() and h.redis.stop_reads(), h.redis.ops
    assert h.redis.threads and all(t.startswith("redis-offloop") for t in h.redis.threads), h.redis.threads


def test_pin_a_classifier_unchanged(h):
    refusal = h.ps.shopify_named_read_refusal
    assert refusal(403, {}, "no") == "refused"
    assert refusal(429, {}, "slow") == "throttled"
    assert refusal(503, {}, "busy") == "throttled"
    assert refusal(403, CHALLENGE_HDR, WALLED_HTML) == "challenge"
    assert refusal(200, JSON_TYPE, CAT_TEXT) is None
    assert h.ps._shopify_named_host_key("https://WWW." + HOST.upper() + "/x") == HOST
    assert h.ps._shopify_named_host_key(PAGE_SUB) == SUB


# ---------------------------------------------------------------------------
# (B) the catalogue read, switch ON
# ---------------------------------------------------------------------------

def test_red_b_catalogue_403_stops_the_next_request(h):
    _on(h)
    h.transport.script = {CAT: _Resp(403, "no")}
    got = _seq([_cat(h), _cat(h), _cat(h, "www." + HOST)])
    assert got == [None, None, None]
    assert h.transport.calls == [["get", CAT, BASE_KW]], h.transport.calls
    assert h.logs.count("[PRICE] Shopify catalog HTTP 403 for " + HOST) == 1, h.logs.rows
    assert h.logs.count(STOPPED % (HOST, "refused", 403, "24")) == 1, h.logs.rows
    assert h.logs.count(SKIP % HOST) == 1, h.logs.rows
    _seq([_cat(h), _cat(h)])
    assert len(h.transport.calls) == 1, h.transport.calls
    assert h.logs.count(SKIP % HOST) == 2, h.logs.rows
    assert h.redis.host_keys() == [KEY], h.redis.data
    seen = h.cache.reads + [w[0] for w in h.cache.writes]
    assert not [k for k in seen if k.startswith("host_stop:")], seen


def test_red_b_cached_catalogue_costs_no_stop_read(h):
    _on(h)
    h.transport.script = {CAT: _Resp(403, "no")}
    _seq([_cat(h)])
    assert h.redis.host_keys() == [KEY], h.redis.data
    _fresh_hs(h)
    h.redis.ops.clear()
    h.logs.rows.clear()
    h.cache.hit = copy.deepcopy(CAT_DATA)
    got = _seq([_cat(h)])
    assert got == [CAT_DATA]
    assert h.redis.stop_reads() == [], h.redis.ops
    assert h.logs.hs() == [], h.logs.rows
    h.cache.hit = None
    got = _seq([_cat(h)])
    assert got == [None] and len(h.transport.calls) == 1, h.transport.calls
    assert h.redis.stop_reads(), h.redis.ops
    assert h.logs.count(SKIP % HOST) == 1, h.logs.rows


def test_red_b_meta_not_asked_for_a_stopped_host(h):
    _on(h)
    h.transport.script = {CAT: _Resp(403, "no"), META: _Resp(200, META_BHD)}
    got = _seq([_cat(h), _meta(h)])
    assert got == [None, None], got
    assert h.transport.calls == [["get", CAT, BASE_KW]], h.transport.calls


def test_red_b_meta_refusal_writes_the_stop(h):
    _on(h)
    h.transport.script = {CAT: _Resp(200, CAT_TEXT, JSON_TYPE), META: _Resp(403, "no")}
    got = _seq([_cat(h)])
    assert got[0] is not None and got[0].get("_store_currency") is None, got
    assert h.transport.calls == [["get", CAT, BASE_KW], ["get", META, BASE_KW]], h.transport.calls
    assert h.logs.count(STOPPED % (HOST, "refused", 403, "24")) == 1, h.logs.rows
    _seq([_cat(h), _meta(h)])
    assert len(h.transport.calls) == 2, h.transport.calls


# ---------------------------------------------------------------------------
# (C) the product-page path, switch ON
# ---------------------------------------------------------------------------

def test_red_c_feed_403_stops_the_next_request(h):
    _on(h)
    h.transport.script = {FEED: _Resp(403, "no")}
    got = _seq([_feed(h), _feed(h), _feed(h)])
    assert got == [None, None, None]
    assert h.transport.calls == [["get", FEED, FEED_KW]], h.transport.calls
    assert h.logs.count(STOPPED % (HOST, "refused", 403, "24")) == 1, h.logs.rows
    assert h.logs.count(SKIP % HOST) == 1, h.logs.rows
    _seq([_feed(h), _feed(h, FEED_WWW)])
    assert len(h.transport.calls) == 1, h.transport.calls
    assert h.logs.count(SKIP % HOST) == 2, h.logs.rows


def test_red_c_feed_not_asked_after_a_catalogue_stop(h):
    _on(h)
    h.transport.script = {CAT: _Resp(403, "no"), FEED: _Resp(200, "{}")}
    got = _seq([_cat(h), _feed(h)])
    assert got == [None, None], got
    assert h.transport.calls == [["get", CAT, BASE_KW]], h.transport.calls


def test_red_c_no_503_retry_toward_a_stopped_host(h):
    _on(h)
    _seq([_obs(h, CAT_OTHER, 403, {}, "no")], bind=False)
    assert h.redis.host_keys() == [KEY_OTHER], h.redis.data

    def _busy_and_stopped_elsewhere(url):
        h.redis.copy_key(KEY_OTHER, KEY)
        h.clock.t = CLOCK0 + 61  # INC-SH403b: past the 60-second clear mark
        return _Resp(503, "busy")

    h.transport.script = {FEED: [_busy_and_stopped_elsewhere, _Resp(200, "{}")]}
    got = _seq([_feed(h)])
    assert got == [None], got
    assert h.transport.calls == [["get", FEED, FEED_KW]], h.transport.calls


def test_pin_c_503_is_not_a_stop(h):
    _on(h)
    h.transport.script = {FEED: [_Resp(503, "busy")]}
    _seq([_feed(h)])
    _seq([_feed(h)])
    assert h.transport.calls == [["get", FEED, FEED_KW]] * 4, h.transport.calls
    assert h.redis.host_keys() == [] and h.redis.stop_writes() == [], h.redis.writes
    assert h.logs.hs() == [], h.logs.rows


def test_red_c_redirect_hop_onto_a_stopped_host(h):
    _on(h)
    h.transport.script = {CAT_SUB: _Resp(403, "no"), FEED: _redirect(FEED_SUB),
                          FEED_SUB: _Resp(200, "{}")}
    got = _seq([_cat(h, SUB), _feed(h)])
    assert got == [None, None], got
    assert h.transport.calls == [["get", CAT_SUB, BASE_KW], ["get", FEED, FEED_KW]], h.transport.calls


# ---------------------------------------------------------------------------
# (D) the two generic page fetchers: they read the stop, never write one
# ---------------------------------------------------------------------------

def test_red_d_page_fetchers_skip_a_stopped_host(h):
    _on(h)
    h.transport.script = {CAT: _Resp(403, "no"), PAGE: _Resp(200, PLAIN_HTML),
                          PAGE_WWW: _Resp(200, PLAIN_HTML)}
    got = _seq([_cat(h), _page(h), _same(h), _page(h, PAGE_WWW), _same(h, PAGE_WWW)])
    assert got == [None] * 5, got
    assert h.transport.calls == [["get", CAT, BASE_KW]], h.transport.calls
    assert h.logs.count(SKIP % HOST) == 1, h.logs.rows
    _seq([_page(h), _same(h)])
    assert len(h.transport.calls) == 1, h.transport.calls
    assert h.logs.count(SKIP % HOST) == 2, h.logs.rows


def test_red_d_same_site_redirect_onto_a_stopped_host(h):
    _on(h)
    h.transport.script = {CAT_SUB: _Resp(403, "no"), PAGE: _redirect(PAGE_SUB),
                          PAGE_SUB: _Resp(200, PLAIN_HTML)}
    got = _seq([_cat(h, SUB), _same(h)])
    assert got == [None, None], got
    assert h.transport.calls == [["get", CAT_SUB, BASE_KW], ["get", PAGE, SAME_KW]], h.transport.calls


def test_pin_d_page_403_writes_no_stop(h):
    _on(h)
    h.transport.script = {PAGE: _Resp(403, "no"), CAT: _Resp(200, CAT_TEXT, JSON_TYPE),
                          META: _Resp(200, META_BHD)}
    got = _seq([_page(h), _same(h), _cat(h)])
    assert got[0] is None and got[1] is None and got[2] is not None, got
    assert h.transport.calls == [["get", PAGE, PAGE_KW], ["get", PAGE, SAME_KW],
                                 ["get", CAT, BASE_KW], ["get", META, BASE_KW]], h.transport.calls
    assert h.redis.host_keys() == [] and h.redis.stop_writes() == [], h.redis.writes
    assert [m for m in h.logs.hs() if m.startswith("[HOST_STOP] stopped")] == [], h.logs.rows


# ---------------------------------------------------------------------------
# (E) switch OFF equals main at all five sites
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("spelling", OFF5, ids=OFF5_IDS)
def test_pin_e_switch_off_equals_main(h, spelling):
    _set(h.mp, SWITCH, spelling)
    h.mp.setenv(UCP, "true")
    h.mp.setenv(PDP, "true")
    h.mp.setenv("ENABLE_PAGE_SCRAPE", "true")
    h.transport.script = {CAT: _Resp(403, "no"), META: _Resp(403, "no"), FEED: _Resp(403, "no"),
                          PAGE: _Resp(403, "no")}
    one = [_cat(h), _meta(h), _feed(h), _page(h), _same(h)]
    got = _seq(one + [_cat(h), _meta(h), _feed(h), _page(h), _same(h)])
    assert got == [None] * 10, got
    round_calls = [["get", CAT, BASE_KW], ["get", META, BASE_KW], ["get", FEED, FEED_KW],
                   ["get", PAGE, PAGE_KW], ["get", PAGE, SAME_KW]]
    assert h.transport.calls == round_calls * 2, h.transport.calls
    round_lines = ["[PRICE] Shopify catalog HTTP 403 for " + HOST, "[UCP_JSON] HTTP 403 for " + HOST,
                   "[PRICE] Page scrape: HTTP 403 for " + HOST]
    assert h.logs.marked() == round_lines * 2, h.logs.rows
    assert h.redis.ops == [], h.redis.ops


# ---------------------------------------------------------------------------
# (F) INC-SH1's switch ON as well
# ---------------------------------------------------------------------------

def test_red_f_a_host_the_named_read_ends_is_stopped(h):
    _on(h, named=True)
    h.transport.script = {CAT: _Resp(403, "no"), META: _Resp(200, META_BHD), FEED: _Resp(200, "{}"),
                          PAGE: _Resp(200, PLAIN_HTML)}
    _seq([_cat(h), _meta(h), _feed(h), _cat(h)])
    assert h.transport.calls == [["get", CAT, _named_kw(5)]], h.transport.calls
    assert h.logs.count(STOPPED % (HOST, "refused", 403, "24")) == 1, h.logs.rows
    assert h.logs.count(LIVE_ENDED % (HOST, "refused", 403)) == 1, h.logs.rows
    before = h.logs.count(SKIP % HOST)
    _seq([_cat(h), _feed(h), _meta(h), _page(h)])
    assert len(h.transport.calls) == 1, h.transport.calls
    assert h.logs.count(SKIP % HOST) - before == 1, h.logs.rows


def test_pin_f_named_503_writes_no_stop(h):
    _on(h, named=True)
    h.transport.script = {CAT: _Resp(503, "busy")}
    _seq([_cat(h)])
    _seq([_cat(h)])
    assert h.transport.calls == [["get", CAT, _named_kw(5)]] * 2, h.transport.calls
    assert h.redis.host_keys() == [] and h.redis.stop_writes() == [], h.redis.writes
    assert h.logs.hs() == [], h.logs.rows


# ---------------------------------------------------------------------------
# (G) the bind in _init_provider_attempts
# ---------------------------------------------------------------------------

def _init_provider_attempts_body():
    from app.services import structured_comparison_service as scs

    tree = ast.parse(Path(scs.__file__).read_text(encoding="utf-8"))
    classes = [n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "StructuredComparisonService"]
    assert len(classes) == 1, "StructuredComparisonService: %d classes" % len(classes)
    fns = [n for n in classes[0].body
           if isinstance(n, ast.FunctionDef) and n.name == "_init_provider_attempts"]
    assert len(fns) == 1, "_init_provider_attempts: %d definitions" % len(fns)
    return fns[0].body


def test_red_g_bind_beside_the_named_scope(h):
    body = _init_provider_attempts_body()
    texts = [ast.unparse(stmt) for stmt in body]
    named_at = [i for i, t in enumerate(texts) if t == "bind_shopify_named_read_scope()"]
    assert len(named_at) == 1, texts
    hs_at = [i for i, stmt in enumerate(body)
             if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call)
             and "host_stop" in ast.unparse(stmt.value.func)]
    assert len(hs_at) == 1, "no unconditional host_stop bind in _init_provider_attempts: %r" % texts
    assert hs_at[0] > named_at[0], texts


def test_red_g_switch_on_binds_a_scope(h):
    _on(h)
    from app.services.structured_comparison_service import StructuredComparisonService

    svc = StructuredComparisonService.__new__(StructuredComparisonService)
    ctx = contextvars.Context()
    ctx.run(svc._init_provider_attempts)
    names = sorted(getattr(var, "name", "") for var in ctx)
    assert names != ["provider_attempts"], names
    bound = {getattr(var, "name", ""): ctx[var] for var in ctx}
    assert "host_stop_skip_scope" in bound, names
    scope = bound["host_stop_skip_scope"]
    assert isinstance(scope, set) and not scope, bound


def test_pin_g_switch_off_binds_nothing_new(h):
    from app.services.structured_comparison_service import StructuredComparisonService

    svc = StructuredComparisonService.__new__(StructuredComparisonService)
    ctx = contextvars.Context()
    ctx.run(svc._init_provider_attempts)
    names = sorted(getattr(var, "name", "") for var in ctx)
    assert names == ["provider_attempts"], names
    assert h.redis.ops == []


# ---------------------------------------------------------------------------
# (H) no retry and no other address
# ---------------------------------------------------------------------------

def test_red_h_no_retry_no_other_address(h):
    _on(h)
    h.transport.script = {CAT: _Resp(403, "no")}

    def everything():
        return [_cat(h), _cat(h, "www." + HOST), _meta(h), _feed(h), _feed(h, FEED_WWW),
                _page(h), _page(h, PAGE_WWW), _same(h), _same(h, PAGE_WWW)]

    _seq(everything())
    assert h.transport.calls == [["get", CAT, BASE_KW]], h.transport.calls
    h.clock.t = CLOCK0 + 23 * 3600
    _seq(everything())
    assert h.transport.calls == [["get", CAT, BASE_KW]], h.transport.calls
    h.clock.t = CLOCK0 + 25 * 3600
    _seq([_cat(h)])
    assert h.transport.calls == [["get", CAT, BASE_KW]] * 2, h.transport.calls
    assert h.logs.count(STOPPED % (HOST, "refused", 403, "24")) == 2, h.logs.rows


# ---------------------------------------------------------------------------
# (F2) FIX2: a fresh stop check after every wait; a refusal read from the status
# and the headers only (a 503 never, a challenge only by its header, the body
# never); the knob's cap; the uncaught mutants M1 to M8 of the adversary
# ---------------------------------------------------------------------------

FEED2 = "https://" + HOST + "/products/synthetic-oud-2.json"
FEED3 = "https://" + HOST + "/products/synthetic-oud-3.json"
HTML_UTF8 = {"content-type": "text/html; charset=utf-8"}
FILLER = "<div class='grid'>" + ("<p>Oud, rose and amber notes. Free delivery in Bahrain.</p>" * 600) + "</div>"
WALL_404 = ("<!doctype html><html><head><title>404 Not Found</title>"
            "<script>/* popup app */ // console.log('Service access denied based on billing status');</script>"
            "</head><body><h1>Page not found</h1>" + FILLER + "</body></html>")
WALL_HOME = ("<!doctype html><html><head><title>Synthetic Perfumes</title>"
             "<script>window.t={err:'Access denied, please log in'};</script>"
             "</head><body><h1>New arrivals</h1>" + FILLER + "</body></html>")
RETRY_503 = "[UCP_JSON] 503 for " + HOST + " " + chr(0x2014) + " retrying once"


def _real_slot(h, spacing):
    """The module's own per-domain slot (NOT replaced), with a short spacing."""
    h.mp.setattr(h.sps, "_await_domain_slot", h.real_slot)
    h.mp.setattr(h.sps, "MIN_DOMAIN_INTERVAL_S", spacing)
    h.mp.setattr(h.sps, "_next_slot_at", {})


def _gather(makers, bind=True):
    """One comparison (bind=True): the makers started together."""
    async def flow():
        if bind:
            _bind()
        return await asyncio.gather(*[make() for make in makers])

    return _run(flow)


def _later(delay, make):
    async def late():
        await asyncio.sleep(delay)
        return await make()

    return late


class _CountedResp:
    """A response whose every attribute read is counted; ``.text`` raises when
    ``text_raises`` is set (so a body read cannot go unseen)."""

    def __init__(self, status, headers=None, text="", text_raises=False):
        object.__setattr__(self, "_box", {"status_code": status, "headers": dict(headers or {}),
                                          "text": text, "raises": text_raises, "reads": []})

    def __getattribute__(self, name):
        if name.startswith("__") and name.endswith("__"):
            return object.__getattribute__(self, name)
        box = object.__getattribute__(self, "_box")
        box["reads"].append(name)
        if name == "text" and box["raises"]:
            raise AssertionError("the body was read")
        if name in ("status_code", "headers", "text"):
            return box[name]
        raise AttributeError(name)


def _reads(resp):
    return list(object.__getattribute__(resp, "_box")["reads"])


def _obs_resp(h, target, resp):
    return lambda: _acall(_need(h.hs, "observe_response"), target, resp)


def _fetch_once_loop_body():
    from app.services import shopify_pdp_service as sps

    tree = ast.parse(Path(sps.__file__).read_text(encoding="utf-8"))
    fns = [n for n in tree.body if isinstance(n, ast.AsyncFunctionDef) and n.name == "_fetch_once"]
    assert len(fns) == 1, "_fetch_once: %d definitions" % len(fns)
    loops = [n for n in fns[0].body if isinstance(n, ast.For)]
    assert len(loops) == 1, "_fetch_once: %d loops" % len(loops)
    return loops[0].body


def _is_stop_check(stmt):
    return (isinstance(stmt, ast.If) and ast.unparse(stmt.test) == "not await host_stop.admit(current)"
            and [ast.unparse(s) for s in stmt.body] == ["return (None, None)"] and not stmt.orelse)


# F2-A: no request after a wait without a fresh check. The real-wait rows give the
# stop about 0.6 s to land and run about 1.2 s each (no flake on a loaded box).

def test_f2_a_feed_order_wait_then_check_then_request(h):
    body = _fetch_once_loop_body()
    texts = [ast.unparse(s).splitlines()[0] for s in body]
    slot_at = [i for i, s in enumerate(body)
               if isinstance(s, ast.Expr) and ast.unparse(s) == "await _await_domain_slot(domain)"]
    assert len(slot_at) == 1, texts
    at = slot_at[0]
    assert any(_is_stop_check(s) for s in body[:at]), "no stop check before the domain wait: %r" % texts
    assert at + 2 < len(body) and _is_stop_check(body[at + 1]), "no stop check right after the wait: %r" % texts
    request = body[at + 2]
    assert isinstance(request, ast.Try) and "asyncio.to_thread(" in ast.unparse(request.body[0]), texts


def test_f2_a_real_slot_queued_fetches_not_sent_after_a_stop(h):
    _on(h)
    _real_slot(h, 0.6)
    feeds = [FEED, FEED2, FEED3]
    h.transport.script = {url: _Resp(403, "no") for url in feeds}
    got = _gather([_feed(h, url) for url in feeds])
    assert got == [None, None, None], got
    assert len(h.transport.calls) == 1 and h.transport.calls[0][1] in feeds, h.transport.calls
    assert h.transport.calls[0][2] == FEED_KW, h.transport.calls
    assert h.logs.count(STOPPED % (HOST, "refused", 403, "24")) == 1, h.logs.rows
    assert h.logs.count(SKIP % HOST) == 1, h.logs.rows


def test_f2_a_real_slot_503_retry_not_sent_after_a_stop(h):
    _on(h)
    _real_slot(h, 1.2)
    h.transport.script = {FEED: [_Resp(503, "busy"), _Resp(200, "{}")], CAT: _Resp(403, "no")}
    got = _gather([_feed(h), _later(0.6, _cat(h))])
    assert got == [None, None], got
    assert h.transport.calls == [["get", FEED, FEED_KW], ["get", CAT, BASE_KW]], h.transport.calls
    assert h.logs.count(RETRY_503) == 1, h.logs.rows
    assert h.logs.count(STOPPED % (HOST, "refused", 403, "24")) == 1, h.logs.rows
    assert h.logs.count(SKIP % HOST) == 1, h.logs.rows


def test_f2_a_real_slot_redirect_hop_not_sent_after_a_stop(h):
    _on(h)
    _real_slot(h, 1.2)
    h.transport.script = {FEED: _redirect(FEED2), FEED2: _Resp(200, "{}"), CAT: _Resp(403, "no")}
    got = _gather([_feed(h), _later(0.6, _cat(h))])
    assert got == [None, None], got
    assert h.transport.calls == [["get", FEED, FEED_KW], ["get", CAT, BASE_KW]], h.transport.calls
    assert h.logs.count(SKIP % HOST) == 1, h.logs.rows


def test_f2_a_admit_reads_the_memory_after_its_key_read(h):
    hs = _need_mod(h)
    _on(h)
    h.redis.fail_write = True
    opened = threading.Event()
    real_get = h.redis.get

    def _slow_get(key, *args, **kwargs):
        if key == KEY:
            opened.wait(5)
        return real_get(key, *args, **kwargs)

    h.mp.setattr(h.redis, "get", _slow_get)

    async def flow():
        pending = asyncio.ensure_future(_acall(_need(hs, "admit"), PAGE))
        await asyncio.sleep(0.05)
        await _acall(_need(hs, "observe"), PAGE, 403, {}, "no")
        opened.set()
        return await pending

    assert _run(flow) is False
    assert h.logs.count(STOPPED % (HOST, "refused", 403, "24")) == 1, h.logs.rows
    assert h.redis.host_keys() == [], h.redis.data


# F2-B: what is a refusal (status and headers only; the body is never read)

@pytest.mark.parametrize("status,body", [(404, WALL_404), (200, WALL_HOME), (503, WALL_404)],
                         ids=["http_404_wall_page", "http_200_wall_page", "http_503_wall_page"])
def test_f2_b_wall_phrase_page_writes_no_stop(h, status, body):
    _need_mod(h)
    _on(h)
    resp = _CountedResp(status, HTML_UTF8, body)
    got = _seq([_obs_resp(h, PAGE, resp), _obs(h, PAGE_SUB, status, HTML_UTF8, body),
                _adm(h, PAGE), _adm(h, PAGE_SUB)], bind=False)
    assert got[2:] == [True, True], got
    assert h.redis.stop_writes() == [] and h.redis.host_keys() == [], h.redis.writes
    assert h.logs.hs() == [], h.logs.rows
    assert "text" not in _reads(resp), _reads(resp)


@pytest.mark.parametrize("status,headers", [
    (200, CHALLENGE_HDR), (404, CHALLENGE_HDR), (500, {"cf-mitigated": "challenge"}),
    (200, {"CF-Mitigated": " Challenge "}), (200, {"cf-mitigated": "challenge, challenge"}),
    (200, {"cf-mitigated": "other, challenge"}),
], ids=["http_200", "http_404", "http_500", "header_any_case", "merged_duplicate", "merged_other_first"])
def test_f2_b_challenge_header_writes_a_challenge_stop(h, status, headers):
    _need_mod(h)
    _on(h)
    resp = _CountedResp(status, headers, PLAIN_HTML, text_raises=True)
    got = _seq([_obs_resp(h, PAGE, resp), _adm(h, PAGE)], bind=False)
    assert got[1] is False, got
    assert h.redis.host_keys() == [KEY], h.redis.data
    assert h.logs.count(STOPPED % (HOST, "challenge", status, "24")) == 1, h.logs.rows
    assert "text" not in _reads(resp), _reads(resp)


@pytest.mark.parametrize("status,headers,reason", [
    (403, {}, "refused"), (429, {}, "throttled"), (403, CHALLENGE_HDR, "challenge"),
    (429, CHALLENGE_HDR, "throttled"),
], ids=["http_403", "http_429", "http_403_header", "http_429_header"])
def test_f2_b_403_and_429_stop_without_reading_the_body(h, status, headers, reason):
    _need_mod(h)
    _on(h)
    resp = _CountedResp(status, headers, "no", text_raises=True)
    got = _seq([_obs_resp(h, PAGE, resp), _adm(h, PAGE)], bind=False)
    assert got[1] is False, got
    assert h.logs.count(STOPPED % (HOST, reason, status, "24")) == 1, h.logs.rows
    assert set(_reads(resp)) <= {"status_code", "headers"}, _reads(resp)


@pytest.mark.parametrize("headers", [CHALLENGE_HDR, {"CF-MITIGATED": "CHALLENGE"}, HTML_UTF8],
                         ids=["header", "header_upper", "html_wall_page"])
def test_f2_b_503_never_stops(h, headers):
    _need_mod(h)
    _on(h)
    resp = _CountedResp(503, headers, WALL_404)
    got = _seq([_obs_resp(h, PAGE, resp), _obs(h, PAGE, 503, headers, WALL_404), _adm(h, PAGE)],
               bind=False)
    assert got[2] is True, got
    assert h.redis.stop_writes() == [] and h.redis.host_keys() == [], h.redis.writes
    assert h.logs.hs() == [], h.logs.rows
    assert "text" not in _reads(resp), _reads(resp)


def test_f2_b_feed_503_with_the_header_is_retried_not_stopped(h):
    _on(h)
    h.transport.script = {FEED: [_Resp(503, WALLED_HTML, CHALLENGE_HDR), _Resp(200, "{}")]}
    got = _seq([_feed(h)])
    assert got == ["{}"], got
    assert h.transport.calls == [["get", FEED, FEED_KW]] * 2, h.transport.calls
    assert h.redis.host_keys() == [] and h.redis.stop_writes() == [], h.redis.writes
    assert h.logs.hs() == [], h.logs.rows


def test_f2_b_feed_404_wall_page_leaves_the_host_open(h):
    _on(h)
    h.transport.script = {FEED: _Resp(404, WALL_404, HTML_UTF8), PAGE: _Resp(200, PLAIN_HTML)}
    got = _seq([_feed(h), _same(h)])
    assert got == [None, PLAIN_HTML], got
    assert h.transport.calls == [["get", FEED, FEED_KW], ["get", PAGE, SAME_KW]], h.transport.calls
    assert h.redis.host_keys() == [] and h.logs.hs() == [], h.logs.rows


@pytest.mark.parametrize("status,headers", [
    (200, {"cf-mitigated": "managed"}), (404, {"x-cf-mitigated": "challenge"}), (500, {}),
    (302, {"Location": PAGE}), (200, {"cf-mitigated": "challenge-later"}),
    (200, {"cf-mitigated": "managed, challenge-later"}),
], ids=["other_value", "other_name", "http_500", "http_302", "longer_value", "merged_without_challenge"])
def test_f2_b_no_challenge_header_no_stop(h, status, headers):
    _need_mod(h)
    _on(h)
    got = _seq([_obs(h, PAGE, status, headers, "no"), _adm(h, PAGE)], bind=False)
    assert got[1] is True, got
    assert h.redis.stop_writes() == [] and h.logs.hs() == [], h.logs.rows


# F2-C: with the switch OFF observe_response reads nothing of the response

@pytest.mark.parametrize("spelling", OFF5, ids=OFF5_IDS)
def test_f2_c_switch_off_observe_response_reads_nothing(h, spelling):
    _need_mod(h)
    _set(h.mp, SWITCH, spelling)
    resp = _CountedResp(403, CHALLENGE_HDR, WALLED_HTML, text_raises=True)
    _seq([_obs_resp(h, PAGE, resp)], bind=False)
    assert _reads(resp) == [], _reads(resp)
    assert h.redis.ops == [] and h.logs.hs() == [], h.redis.ops


# F2-D: the uncaught mutants and the knob's cap

def test_f2_d_m1_two_refusals_in_flight_one_stopped_line(h):
    _on(h)
    meet = threading.Barrier(2, timeout=5)

    def _both_in_flight(url):
        meet.wait()
        return _Resp(403, "no")

    h.transport.script = {CAT: _both_in_flight}
    got = _gather([_cat(h), _cat(h)])
    assert got == [None, None], got
    assert h.transport.calls == [["get", CAT, BASE_KW]] * 2, h.transport.calls
    assert h.logs.count(STOPPED % (HOST, "refused", 403, "24")) == 1, h.logs.rows
    assert len(h.redis.stop_writes(KEY)) == 1, h.redis.writes


def test_f2_d_m1_a_later_refusal_does_not_extend_the_stop(h):
    _need_mod(h)
    _on(h)
    _seq([_obs(h, PAGE, 403, {}, "no")], bind=False)
    h.clock.t = CLOCK0 + 600
    _seq([_obs(h, PAGE, 429, {}, "slow down")], bind=False)
    assert h.logs.hs() == [STOPPED % (HOST, "refused", 403, "24")], h.logs.rows
    writes = h.redis.stop_writes(KEY)
    assert len(writes) == 1 and abs(_deadline_of(writes[0][1]) - (CLOCK0 + DAY)) <= 1.0, writes
    h.clock.t = CLOCK0 + DAY + 1
    assert _seq([_adm(h, PAGE)], bind=False) == [True]


@pytest.mark.parametrize("raw", ["Infinity", "NaN", '"inf"', '"nan"', "garbage", "-Infinity"],
                         ids=["infinity", "nan", "inf_text", "nan_text", "garbage", "minus_infinity"])
def test_f2_d_m2_key_not_finite_fails_open(h, raw):
    _need_mod(h)
    _on(h)
    h.redis.data[KEY] = [raw, CLOCK0 + 3600]
    assert _seq([_adm(h, PAGE)], bind=False) == [True]
    h.redis.fail_read = True
    h.clock.t = CLOCK0 + 30  # INC-SH403b-T: inside the 60-second clear mark: no second key read
    assert _seq([_adm(h, PAGE)], bind=False) == [True]
    assert h.redis.ops.count(("get", KEY)) == 1, h.redis.ops  # INC-SH403b-T: a missing mark fails here
    h.clock.t = CLOCK0 + 61  # INC-SH403b: past the 60-second clear mark
    assert _seq([_adm(h, PAGE)], bind=False) == [True]
    assert h.redis.ops.count(("get", KEY)) == 2, h.redis.ops  # INC-SH403b-T: the second admit read the key
    assert h.logs.hs() == [], h.logs.rows


@pytest.mark.parametrize("knob", ["1e6", "1e308", "169"], ids=["1e6", "1e308", "169"])
def test_f2_d_knob_above_a_week_means_24(h, knob):
    hs = _need_mod(h)
    _on(h)
    h.mp.setenv(KNOB, knob)
    assert _need(hs, "stop_hours")() == 24.0
    _seq([_obs(h, PAGE, 403, {}, "no")], bind=False)
    writes = h.redis.stop_writes()
    assert len(writes) == 1 and float(writes[0][2]) == float(DAY), h.redis.writes
    assert h.logs.hs() == [STOPPED % (HOST, "refused", 403, "24")], h.logs.rows


def test_f2_d_knob_168_is_kept(h):
    _need_mod(h)
    _on(h)
    h.mp.setenv(KNOB, "168")
    _seq([_obs(h, PAGE, 403, {}, "no")], bind=False)
    writes = h.redis.stop_writes()
    assert len(writes) == 1 and float(writes[0][2]) == 168 * 3600.0, h.redis.writes
    assert h.logs.hs() == [STOPPED % (HOST, "refused", 403, "168")], h.logs.rows


def test_f2_d_knob_fraction_gets_the_60_second_floor(h):
    _need_mod(h)
    _on(h)
    h.mp.setenv(KNOB, "0.0001")
    _seq([_obs(h, PAGE, 403, {}, "no")], bind=False)
    writes = h.redis.stop_writes()
    assert len(writes) == 1 and float(writes[0][2]) == 60.0, h.redis.writes


def test_f2_d_m3_lifetime_never_raises(h):
    life = _need(_need_mod(h), "lifetime_seconds")
    for value in (float("inf"), 1e308, float("nan"), "x", None):
        assert life(value) == DAY, value
    assert life(0.0001) == 60 and life(2) == 7200


def test_f2_d_m5_skip_marks_cleared_at_the_cap(h):
    hs = _need_mod(h)
    _on(h)
    _need(hs, "_UNBOUND_SKIP_CAP")
    h.mp.setattr(hs, "_UNBOUND_SKIP_CAP", 2)
    _seq([_obs(h, PAGE, 403, {}, "no"), _obs(h, PAGE_SUB, 403, {}, "no"), _obs(h, CAT_OTHER, 403, {}, "no"),
          _adm(h, PAGE), _adm(h, PAGE_SUB), _adm(h, CAT_OTHER)], bind=False)
    marks = _need(hs, "_UNBOUND_SKIPS")
    assert len(marks) <= 2, sorted(marks)
    assert [h.logs.count(SKIP % x) for x in (HOST, SUB, OTHER)] == [1, 1, 1], h.logs.rows
    _seq([_adm(h, PAGE)], bind=False)
    assert h.logs.count(SKIP % HOST) == 2, h.logs.rows


def test_f2_d_m7_feed_hop_refusal_stops_the_hops_host(h):
    _on(h)
    h.transport.script = {FEED: _redirect(FEED_SUB), FEED_SUB: _Resp(403, "no")}
    got = _seq([_feed(h)])
    assert got == [None], got
    assert h.transport.calls == [["get", FEED, FEED_KW], ["get", FEED_SUB, FEED_KW]], h.transport.calls
    assert h.redis.host_keys() == [KEY_SUB], h.redis.data
    assert h.logs.count(STOPPED % (SUB, "refused", 403, "24")) == 1, h.logs.rows
    assert _seq([_adm(h, PAGE), _adm(h, PAGE_SUB)], bind=False) == [True, False]


def test_f2_d_m8_port_and_userinfo_get_the_bare_key(h):
    hs = _need_mod(h)
    _on(h)
    assert _need(hs, "host_key")("https://someone@WWW." + HOST + ":8443/x") == HOST
    got = _seq([_obs(h, "https://" + HOST + ":8443/products/x", 403, {}, "no"),
                _adm(h, "https://someone@" + HOST + "/products/x"), _adm(h, "https://" + HOST + ":443/"),
                _adm(h, PAGE)], bind=False)
    assert got[1:] == [False, False, False], got
    assert h.redis.host_keys() == [KEY], h.redis.data
    assert h.logs.count(STOPPED % (HOST, "refused", 403, "24")) == 1, h.logs.rows
