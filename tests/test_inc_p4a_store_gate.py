"""INC-P4a STORE GATE: RED rows and PINS (spec INC_P4a_SPEC.md section 4; ruling ORCH-P4A-A).

Base: main db212b9a (kb_ingest.py, kb_service.py and the s81 kb tests equal to 3046c652).

RED rows fail at base on an AssertionError ONLY. Every row drives EXISTING entry
points: kb_ingest.build_job / kb_ingest.run_job (S81-17) and, for the OFF pins,
StructuredComparisonService._kb_ingest_tail and the FY25 compare driver; the FIX1
B1 row and the FIX1 pin drive the real REST and stream compare exits. A name the
unit adds is never touched directly; need() asserts that a name exists before it is
read. PIN rows pass at base and must keep passing after GREEN.

Expected at base: 53 nodes fail (AssertionError only), 45 pass. FIX1 (ruling
ORCH-P4A-E) replaced the L3 row with M1 and added B1, M2, M3 and one pin: at base
B1, M1, M3 and the pin pass (they hold base's own behaviour) and M2 fails; at the
GREEN head ccd8d31c exactly the four FIX1 rows fail.

Harness: the S81-17 job harness of tests/test_s81_s17_kb_ingest.py, copied here,
never imported: an in-memory service-role client recorder with insert-ignore
semantics, and live_robots.records_snapshot / load_records_sync patched with
synthetic robots records. The FY25 compare driver is copied from the same file.

Contract this file fixes (stated in the RED report):
* the one INFO job line "[KB_INGEST] job ..." stays ints only and gains the keys
  refused, refused_base and refused_<reason> for the 13 reasons in REASONS;
  refused counts every offer candidate (a product at identity high with a
  positive price amount) the job did not write; refused_base counts the ones the
  S81-17 conditions refuse (robots, region, link, variant id, base method);
  refused_<reason> counts the ones store_refusal refuses, one reason per
  product, the first in the spec's order;
* the gate reads the price keys title, name (when title is absent), retailer,
  seller, original_currency and _seen_at and the product key full_name (build_job
  projects them), and at a compare exit the cache marks taken before the build;
* p1 of a pair sits on a Bahrain host with no robots record: it passes the gate
  and is refused by the S81-17 conditions only (refused_base).

Environment: every ENABLE_* and the S81-17 knobs are removed per test (autouse).
Job rows set ENABLE_KB_INGEST and ENABLE_EXACT_PRICE_GATE to "true" and run with
ENABLE_LISTING_MATCH_GUARD unset and "true" (the FIX1 B1 row and pin leave the exact
gate at its default). The live_robots memo is saved and restored around every test.

Hygiene: pure ASCII, LF; synthetic identities and hosts (.example.bh /
.example.com), four public house names (two in the FIX1 compare, the adversary's
probe shape) and the three O2 listing titles as logged
(CASE_2026-11-22_imagination_vs_aventus.md row O2); no key-shaped literal; no
network (netguard on; the client is in memory).
"""
from __future__ import annotations

import asyncio
import copy
import hashlib
import importlib
import importlib.util
import json
import logging
import os
import re
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

os.environ.setdefault("OPENAI_API_KEY", "sk" + "-test-dummy")

import pytest  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
KI = "app.services.kb_ingest"
LR = "app.services.live_robots"
KS = "app.services.kb_service"
SCS = "app.services.structured_comparison_service"
INGEST = "ENABLE_KB_INGEST"
EXPOSE = "ENABLE_FIELD_STATUS_METADATA"
EXACT = "ENABLE_EXACT_PRICE_GATE"
LMG = "ENABLE_LISTING_MATCH_GUARD"
CLEARED_KNOBS = ("KB_INGEST_GAP_MAX", "PARSE_TIMEOUT_SECONDS", "UNIFIED_SEARCH_TIMEOUT_SECONDS",
                 "PHASE2_MIN_RESIDUAL_SECONDS", "DEBUG_STAGE_TIMINGS")
OFF_SPELLINGS = [None, "false", " Off "]
OFF_IDS = ["unset", "false", "pad_Off"]
LMG_CELLS = [None, "true"]
LMG_IDS = ["lmg_unset", "lmg_on"]
NOW = datetime(2026, 11, 1, 12, 0, tzinfo=timezone.utc)

HOST_BH = "store-a.example.bh"      # p0's shop: Bahrain evidence (.bh), a live allow record
HOST_P1 = "store-z.example.bh"      # p1's shop: Bahrain evidence, NO record
HOST_O2 = "shop-c.example.bh"       # the O2 rows' shop
HOST_COM = "store-a.example.com"    # F2: a live record, no Bahrain evidence
HOST_US = "shop-us.example.com"     # P-O2: the US-leg rows' host, a live record
HOST_HOUSE = "lattafa.example.bh"   # G3: a house on its own shop
HOST_C = "store-c.example.bh"       # FIX1 B1: the second own-read shop, a live allow record

REASONS = ("vendor_brand", "cached", "not_own_read", "estimate", "not_bhd", "converted",
           "listing_url", "foreign_market", "marketplace", "copy", "size", "display",
           "shared_listing")
JOB_PREFIX = "[KB_INGEST] job "
O2_TITLES = (
    "Inspired By Imagination Cologne For Men 10ml",
    "Imagination Perfume Oil for Men - 0.5 Oz. (15 ML)",
    "Imagination Extrait De Parfum |Citrus Aromatic Fragrance For",
)
VOLATILE = frozenset({"elapsed_ms", "elapsed_seconds", "timestamp", "generated_at",
                      "created_at", "started_at", "cached_at", "fetched_at", "at",
                      "stage_timings_ms", "orchestrator_timings_ms", "request_id"})


# ---------------------------------------------------------------------------
# need(): a missing name is an AssertionError, never an AttributeError
# ---------------------------------------------------------------------------

def _present(name):
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def need_module(name):
    assert _present(name), "%s does not exist" % name
    return importlib.import_module(name)


def need(obj, name):
    assert hasattr(obj, name), "%s.%s is missing" % (getattr(obj, "__name__", type(obj).__name__), name)
    return getattr(obj, name)


def _set_flag(mp, name, value):
    if value is None:
        mp.delenv(name, raising=False)
    else:
        mp.setenv(name, value)


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    import app.main  # noqa: F401  (FIRST: the dotenv-override hazard, as in the S81-17 file)

    for name in list(os.environ):
        if name.startswith("ENABLE_"):
            monkeypatch.delenv(name, raising=False)
    for name in CLEARED_KNOBS:
        monkeypatch.delenv(name, raising=False)
    lr = importlib.import_module(LR) if _present(LR) else None
    state = getattr(lr, "_STATE", None)
    saved = dict(state) if isinstance(state, dict) else None
    yield
    if saved is not None:
        state.clear()
        state.update(saved)


# ---------------------------------------------------------------------------
# synthetic robots records (the S81-17 shapes)
# ---------------------------------------------------------------------------

def _iso(moment):
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def _record(origin):
    rules = [["allow", "/"]]
    return {
        "state": "allow", "status": 200,
        "fetched_at": _iso(NOW - timedelta(hours=1)),
        "next_reread": _iso(NOW + timedelta(hours=23)),
        "crawl_delay": None, "origin": origin, "source": "robots_txt",
        "rules": {"qarenbot": rules, "star": rules}, "probed": "/",
    }


def _view(host):
    return {"host": host, "status": "live", "deny": False,
            "robots": _record("https://" + host), "challenge": None}


def _records(*hosts):
    hosts = hosts or (HOST_BH, HOST_O2, HOST_COM, HOST_US, HOST_HOUSE)
    return {h: _view(h) for h in hosts}


# ---------------------------------------------------------------------------
# products: p0 is the shape under test; p1 is a second perfume with no offer at stake
# ---------------------------------------------------------------------------

_DROP = object()


def _price(**over):
    price = {
        "amount": 42.5, "currency": "BHD",
        "url": "https://" + HOST_BH + "/products/nimbus-noir?ref=cmp",
        "retailer": HOST_BH, "source_method": "page_scrape_jsonld", "estimated": False,
        "_cached": False, "size": "100ml", "title": "Acme Nimbus Noir Eau de Parfum 100ml",
        "image_url": None, "in_stock": True,
    }
    for key, value in over.items():
        if value is _DROP:
            price.pop(key, None)
        else:
            price[key] = value
    return price


def _specs(conc):
    return {"concentration": conc, "volume": "100ml", "top_notes": "bergamot",
            "_field_confidence": {}}


def _product(brand="Acme", name="Nimbus Noir Eau de Parfum", conc="Eau de Parfum", **price_over):
    return {
        "brand": brand, "name": name, "full_name": (brand + " " + name).strip(), "variant": None,
        "category": "fragrances", "price": _price(**price_over), "image_url": None,
        "specs": _specs(conc), "rating": None, "review_count": None, "rating_derived": False,
        "jsonld_rating": None,
    }


def _p1(**price_over):
    over = {"amount": 37.0, "url": "https://" + HOST_P1 + "/products/velvet-dusk",
            "retailer": HOST_P1, "title": "Zephyra Velvet Dusk Eau de Toilette 100ml"}
    over.update(price_over)
    return _product("Zephyra", "Velvet Dusk Eau de Toilette", "Eau de Toilette", **over)


def _o2(title, **over):
    over.setdefault("url", "https://" + HOST_O2 + "/products/imagination")
    over.setdefault("retailer", HOST_O2)
    return _product("Louis Vuitton", "Imagination Eau de Parfum", "Eau de Parfum", title=title, **over)


def _result(product_data):
    body_products = []
    for p in product_data:
        body_products.append({k: copy.deepcopy(v) for k, v in p.items() if not k.startswith("_")})
    return {"success": True, "category_used": "fragrances", "products": body_products,
            "metadata": {}}


# ---------------------------------------------------------------------------
# the service-role client recorder (copied from the S81-17 file)
# ---------------------------------------------------------------------------

_CONFLICT = {
    "kb_products": ("id",), "kb_variants": ("id",),
    "kb_offers": ("variant_id", "merchant_id", "market", "observed_currency", "amount",
                  "list_vs_sale"),
    "kb_images": ("product_id", "url"), "kb_reviews": ("product_id", "source_url"),
    "kb_gaps": ("product_key", "field"),
}


class _Query:
    def __init__(self, client, table):
        self.client = client
        self.table = table
        self.op = None
        self.payload = None
        self.kwargs = {}
        self.filters = []
        self.columns = None

    def _set(self, op, payload=None, **kwargs):
        self.op, self.payload, self.kwargs = op, copy.deepcopy(payload), dict(kwargs)
        return self

    def upsert(self, rows, **kwargs):
        return self._set("upsert", rows, **kwargs)

    def insert(self, rows, **kwargs):
        return self._set("insert", rows, **kwargs)

    def update(self, payload, **kwargs):
        return self._set("update", payload, **kwargs)

    def delete(self, **kwargs):
        return self._set("delete", None, **kwargs)

    def select(self, columns="*", **kwargs):
        if self.op is None:
            self.op = "select"
        self.columns = columns
        return self

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)

        def _filter(*args, **kwargs):
            self.filters.append([name, list(args), dict(kwargs)])
            return self
        return _filter

    def execute(self):
        return self.client._execute(self)


class _Resp:
    def __init__(self, data):
        self.data = data
        self.count = None


class _KbClient:
    def __init__(self):
        self.ops = []
        self.store = {t: {} for t in _CONFLICT}

    def __call__(self, *a, **k):
        return self

    def table(self, name):
        return _Query(self, name)

    def _key(self, table, row):
        return tuple(str(row.get(c)) for c in _CONFLICT.get(table, ("id",)))

    def _execute(self, q):
        entry = {"table": q.table, "op": q.op, "payload": q.payload, "kwargs": q.kwargs,
                 "filters": q.filters, "columns": q.columns}
        self.ops.append(entry)
        store = self.store.setdefault(q.table, {})
        if q.op in ("upsert", "insert"):
            rows = q.payload if isinstance(q.payload, list) else [q.payload]
            out = []
            for row in rows:
                key = self._key(q.table, row)
                if q.kwargs.get("ignore_duplicates") is True and key in store:
                    continue
                store[key] = dict(row)
                out.append(dict(row))
            entry["returned"] = out
            return _Resp(out)
        if q.op == "select":
            rows = list(store.values())
            for name, args, _kw in q.filters:
                if name == "in_" and len(args) == 2:
                    rows = [r for r in rows if r.get(args[0]) in list(args[1])]
                elif name == "eq" and len(args) == 2:
                    rows = [r for r in rows if r.get(args[0]) == args[1]]
            return _Resp([dict(r) for r in rows])
        if q.op == "update":
            rows = list(store.values())
            for name, args, _kw in q.filters:
                if name == "eq" and len(args) == 2:
                    rows = [r for r in rows if str(r.get(args[0])) == str(args[1])]
            for r in rows:
                r.update(q.payload or {})
            return _Resp([dict(r) for r in rows])
        return _Resp([])

    def rows(self, table):
        out = []
        for o in self.ops:
            if o["table"] == table and o["op"] in ("upsert", "insert"):
                out.extend(o["payload"] if isinstance(o["payload"], list) else [o["payload"]])
        return out


def _run_job(mp, data, *, lmg=None, records=None, client=None):
    ki, lr = need_module(KI), need_module(LR)
    mp.setenv(INGEST, "true")
    mp.setenv(EXACT, "true")
    _set_flag(mp, LMG, lmg)
    mp.setattr(ki, "_now", lambda: NOW, raising=False)
    client = client if client is not None else _KbClient()
    mp.setattr(ki, "_admin_client", client, raising=False)
    recs = records if records is not None else _records()
    mp.setattr(lr, "records_snapshot", lambda: copy.deepcopy(recs), raising=False)
    mp.setattr(lr, "load_records_sync", lambda *_a, **_k: copy.deepcopy(recs), raising=False)
    snap = need(ki, "build_job")(
        _result(data), copy.deepcopy(data), product_categories=["fragrances", "fragrances"],
        region="bahrain", vision=False, captured_at=NOW)
    need(ki, "run_job")(snap)
    return client


def _pid(product):
    ks = need_module(KS)
    return need(ks, "kb_product_id")(product["brand"], product["name"], product.get("variant"))


def _offers_for(client, pid):
    return [r for r in client.rows("kb_offers")
            if isinstance(pid, str) and str(r.get("variant_id", "")).startswith(pid + "|")]


def _job_pairs(caplog):
    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith(JOB_PREFIX)]
    assert len(lines) == 1, "one job line: %r" % (lines,)
    pairs = {}
    for token in lines[0][len(JOB_PREFIX):].split():
        if "=" in token:
            key, value = token.split("=", 1)
            pairs[key] = value
    return pairs


def _count(pairs, key):
    value = pairs.get(key)
    return int(value) if isinstance(value, str) and value.isdigit() else None


def _reason_counts(pairs):
    return {r: _count(pairs, "refused_" + r) for r in REASONS}


# ===========================================================================
# RED rows (ENABLE_KB_INGEST on): p0's offer is refused, with exactly one reason
# ===========================================================================

RED_CASES = [
    ("K1_cached_l1_copy", _product(_cached=True), "cached"),
    ("K2_cached_l2_copy", _product(_cached=True, _cache_source="db"), "cached"),
    ("K3_cache_mark_absent", _product(_cached=_DROP), "cached"),
    ("K4_shopify_catalogue_copy", _product(source_method="shopify_json"), "cached"),
    ("C1_other_original_currency", _product(original_currency="AED"), "converted"),
    ("C2_non_bhd_currency", _product(currency="SAR"), "not_bhd"),
    ("E1_truthy_estimate", _product(estimated="true"), "estimate"),
    ("E2_model_extract_local_bhd", _product(source_method="local_bhd", retailer="Store A Bahrain",
                                            url="https://" + HOST_BH + "/search?q=nimbus+noir"),
     "not_own_read"),
    ("F1_other_country_path", _product(url="https://" + HOST_BH + "/ae-en/products/nimbus-noir"),
     "foreign_market"),
    ("F2_no_bahrain_evidence", _product(url="https://" + HOST_COM + "/products/nimbus-noir",
                                        retailer=HOST_COM), "foreign_market"),
    ("F3_listing_link", _product(url="https://" + HOST_BH + "/search?q=nimbus"), "listing_url"),
    ("U1_shopping_row_local_bhd", _product(source_method="local_bhd", retailer="Store A Bahrain",
                                           confidence=0.95,
                                           url="https://" + HOST_BH + "/products/nimbus-noir"),
     "not_own_read"),
    ("M1_marketplace_seller", _product(seller="Gray Import"), "marketplace"),
    ("M2_auction_seller", _product(retailer="eBay - seller1"), "marketplace"),
    ("M3_marketplace_reseller", _product(retailer="Walmart - Seller"), "marketplace"),
    ("S1_two_sizes_in_title", _product(title="Acme Nimbus Noir Eau de Parfum 30ml / 100ml"), "size"),
    ("S2_title_and_label_disagree", _product(title="Acme Nimbus Noir Eau de Parfum 50ml"), "size"),
    ("S3_no_size", _product(title="Acme Nimbus Noir Eau de Parfum", size=None), "size"),
    ("O2a_copy_listing", _o2(O2_TITLES[0], size="10ml", amount=3.5), "copy"),
    ("O2b_oil_listing", _o2(O2_TITLES[1], size="15ml", amount=4.0), "display"),
    ("O2c_extrait_listing_no_size", _o2(O2_TITLES[2], size=None, amount=55.0), "size"),
    ("X1_not_the_exact_product", _product(title="Acme Nimbus Noir Eau de Toilette 100ml"), "display"),
]


@pytest.mark.parametrize("lmg", LMG_CELLS, ids=LMG_IDS)
@pytest.mark.parametrize("case", RED_CASES, ids=[c[0] for c in RED_CASES])
def test_red_offer_refused(monkeypatch, caplog, case, lmg):
    name, p0, reason = case
    caplog.set_level(logging.DEBUG)
    data = [copy.deepcopy(p0), _p1()]
    client = _run_job(monkeypatch, data, lmg=lmg)
    pid0 = _pid(data[0])
    assert pid0, "control: p0 mints a product id"
    assert client.rows("kb_products"), "control: the high-identity job wrote its cards"
    assert _offers_for(client, pid0) == [], (name, _offers_for(client, pid0))
    counts = _reason_counts(_job_pairs(caplog))
    assert counts.get(reason) == 1, (name, counts)
    assert sum(v or 0 for v in counts.values()) == 1, (name, counts)


@pytest.mark.parametrize("lmg", LMG_CELLS, ids=LMG_IDS)
def test_red_K5_cached_copy_never_reobserves(monkeypatch, caplog, lmg):
    caplog.set_level(logging.DEBUG)
    client = _KbClient()
    fresh = [_product(), _p1()]
    _run_job(monkeypatch, fresh, lmg=lmg, client=client)
    assert _offers_for(client, _pid(fresh[0])), "control: the fresh read is stored"
    client.ops.clear()
    caplog.clear()
    _run_job(monkeypatch, [_product(_cached=True), _p1()], lmg=lmg, client=client)
    offer_ops = [o for o in client.ops if o["table"] == "kb_offers"]
    assert offer_ops == [], "a cached copy moved a stored offer: %r" % (offer_ops,)
    assert _reason_counts(_job_pairs(caplog)).get("cached") == 1


@pytest.mark.parametrize("lmg", LMG_CELLS, ids=LMG_IDS)
def test_red_S4_one_listing_price_on_two_sizes(monkeypatch, caplog, lmg):
    caplog.set_level(logging.DEBUG)
    link = "https://" + HOST_BH + "/products/nimbus-noir?ref=cmp"
    p0 = _product(title="Acme Nimbus Noir Eau de Parfum", size="50ml", url=link, amount=42.5)
    p1 = _product("Zephyra", "Velvet Dusk Eau de Toilette", "Eau de Toilette",
                  title="Zephyra Velvet Dusk Eau de Toilette", size="100ml", url=link, amount=42.5)
    client = _run_job(monkeypatch, [p0, p1], lmg=lmg)
    rows = _offers_for(client, _pid(p0)) + _offers_for(client, _pid(p1))
    assert rows == [], rows
    counts = _reason_counts(_job_pairs(caplog))
    assert counts.get("shared_listing") == 2, counts
    assert sum(v or 0 for v in counts.values()) == 2, counts


@pytest.mark.parametrize("lmg", LMG_CELLS, ids=LMG_IDS)
def test_red_V1_shop_name_stored_as_brand(monkeypatch, caplog, lmg):
    caplog.set_level(logging.DEBUG)
    p0 = _product("Store A", "Nimbus Noir Eau de Parfum", title="Store A Nimbus Noir Eau de Parfum 100ml")
    client = _run_job(monkeypatch, [p0, _p1()], lmg=lmg)
    pid0 = _pid(p0)
    assert pid0, "control: the shop name mints a product id today"
    assert [r for r in client.rows("kb_products") if r.get("brand") == "Store A"] == []
    for table, column in (("kb_products", "id"), ("kb_variants", "product_id"),
                          ("kb_images", "product_id"), ("kb_reviews", "product_id"),
                          ("kb_gaps", "product_key")):
        hits = [r for r in client.rows(table) if r.get(column) == pid0]
        assert hits == [], (table, hits)
    assert _offers_for(client, pid0) == []
    assert _reason_counts(_job_pairs(caplog)).get("vendor_brand") == 1


@pytest.mark.parametrize("lmg", LMG_CELLS, ids=LMG_IDS)
def test_red_L1_job_line_counts(monkeypatch, caplog, lmg):
    caplog.set_level(logging.DEBUG)
    data = [_product(), _p1()]
    client = _run_job(monkeypatch, data, lmg=lmg)
    assert len(_offers_for(client, _pid(data[0]))) == 1, "control: p0 is stored"
    pairs = _job_pairs(caplog)
    keys = ("refused", "refused_base") + tuple("refused_" + r for r in REASONS)
    missing = [k for k in keys if k not in pairs]
    assert missing == [], missing
    assert all(re.fullmatch(r"\d+", v) for v in pairs.values()), pairs
    assert _count(pairs, "refused") == 1 and _count(pairs, "refused_base") == 1, pairs
    assert all(_count(pairs, "refused_" + r) == 0 for r in REASONS), pairs
    for record in caplog.records:
        msg = record.getMessage()
        if "[KB_INGEST]" in msg:
            for token in ("Acme", "Nimbus", "Zephyra", HOST_BH, HOST_P1, "http", "fragrances|"):
                assert token not in msg, msg


# ---------------------------------------------------------------------------
# FIX1 rows (ruling ORCH-P4A-E, the adversary's B1, M1, M2 and M3): each failed at the
# GREEN head ccd8d31c; B1 is with the compare driver further down.
# ---------------------------------------------------------------------------

def test_red_FIX1_M1_variant_key_unchanged_from_base(monkeypatch):
    """M1 (ruling ORCH-P4A-E; it replaces the L3 row): the variant key is unchanged from
    base, the size label alone keys it. A passing own read whose ONLY size is in its title
    (no size label) is stored on the sizeless variant at its price, as base stores it, and
    a listing refused for two title sizes keeps its label's variant row. The title still
    takes part in the size check."""
    for lmg in LMG_CELLS:
        data = [_product(size=_DROP), _p1()]
        pid0 = _pid(data[0])
        client = _run_job(monkeypatch, data, lmg=lmg)
        rows = _offers_for(client, pid0)
        assert len(rows) == 1, (lmg, client.rows("kb_offers"))
        assert rows[0]["variant_id"] == pid0 + "|-" and rows[0]["size_ml"] is None, (lmg, rows[0])
        assert Decimal(rows[0]["amount"]) == Decimal("42.5"), (lmg, rows[0])
        two = [_product(title="Acme Nimbus Noir Eau de Parfum 30ml / 100ml"), _p1()]
        client = _run_job(monkeypatch, two, lmg=lmg)
        keys = sorted(str(v.get("id")) for v in client.rows("kb_variants")
                      if str(v.get("id", "")).startswith(pid0 + "|"))
        assert keys == [pid0 + "|100"], (lmg, keys)


def _named(listing_name, **price_over):
    """A generic page_scrape read: the listing's identity sits under the price's `name`
    (the generic HTML extractor never writes `title`)."""
    product = _product(source_method="page_scrape", title=_DROP, **price_over)
    product["price"]["name"] = listing_name
    return product


FIX1_M2_CASES = [
    ("copy", _named("Inspired By Acme Nimbus Noir Eau de Parfum 100ml")),
    ("size", _named("Acme Nimbus Noir Eau de Parfum 50ml / 100ml", size="50ml")),
    ("display", _named("Acme Nimbus Noir Eau de Toilette 100ml")),
]


def test_red_FIX1_M2_name_only_identity_is_read(monkeypatch, caplog):
    """M2 (ruling ORCH-P4A-E): a generic page_scrape row carries its listing identity under
    `name`, never `title`; the gate reads `name` when `title` is absent, so a copy title,
    two sizes and the wrong concentration are refused, each with its own reason."""
    caplog.set_level(logging.DEBUG)
    for lmg in LMG_CELLS:
        for reason, p0 in FIX1_M2_CASES:
            caplog.clear()
            data = [copy.deepcopy(p0), _p1()]
            client = _run_job(monkeypatch, data, lmg=lmg)
            assert _offers_for(client, _pid(data[0])) == [], (lmg, reason, client.rows("kb_offers"))
            counts = {r: n for r, n in _reason_counts(_job_pairs(caplog)).items() if n}
            assert counts == {reason: 1}, (lmg, reason, counts)


def test_red_FIX1_M3_out_of_stock_reread_is_stored_as_base(monkeypatch):
    """M3 (ruling ORCH-P4A-E): an out-of-stock re-read of a stored own read is stored as base
    stores it: the re-observation moves the row to in_stock false and the later last_seen,
    so a stale in-stock price is never kept (stock is stored, never a display refusal)."""
    ki, ks = need_module(KI), need_module(KS)
    later = NOW + timedelta(days=1)
    for lmg in LMG_CELLS:
        client = _KbClient()
        first = [_product(), _p1()]
        pid0 = _pid(first[0])
        _run_job(monkeypatch, first, lmg=lmg, client=client)
        assert [r.get("in_stock") for r in _offers_for(client, pid0)] == [True], "control: stored in stock"
        monkeypatch.setattr(ki, "_now", lambda: later, raising=False)
        oos = [_product(in_stock=False), _p1()]
        snap = need(ki, "build_job")(
            _result(oos), copy.deepcopy(oos), product_categories=["fragrances", "fragrances"],
            region="bahrain", vision=False, captured_at=later)
        need(ki, "run_job")(snap)
        stored = [r for r in client.store["kb_offers"].values()
                  if str(r.get("variant_id", "")).startswith(pid0 + "|")]
        assert len(stored) == 1, (lmg, stored)
        assert stored[0].get("in_stock") is False, (lmg, stored[0])
        assert stored[0].get("last_seen") == need(ks, "_ts_iso")(later), (lmg, stored[0])


# ===========================================================================
# PINS (green at base, green after GREEN)
# ===========================================================================

@pytest.mark.parametrize("lmg", LMG_CELLS, ids=LMG_IDS)
def test_pin_G1_genuine_own_read_is_stored(monkeypatch, lmg):
    ks = need_module(KS)
    data = [_product(), _p1()]
    client = _run_job(monkeypatch, data, lmg=lmg)
    pid0 = _pid(data[0])
    rows = _offers_for(client, pid0)
    assert len(rows) == 1, client.rows("kb_offers")
    row = rows[0]
    ts = need(ks, "_ts_iso")(NOW)
    assert row["variant_id"] == pid0 + "|100", row
    assert row["merchant_id"] == HOST_BH and row["market"] == "BH", row
    assert row["observed_currency"] == "BHD" and row["evidence_rung"] == "page_evidence", row
    assert row["canonical_url"] == "https://" + HOST_BH + "/products/nimbus-noir", row
    assert Decimal(row["amount"]) == Decimal("42.5") and row["size_ml"] == 100, row
    assert row["captured_at"] == row["first_seen"] == row["last_seen"] == ts, row
    assert client.rows("kb_offers") == rows, "p1 (no robots record) is never stored"


G2_METHODS = [("page_scrape", "page_evidence"), ("woo_store_api", "platform_api"),
              ("salla_api", "platform_api"), ("occ_rest_bhd", "platform_api"),
              ("magento_graphql_bhd", "platform_api"), ("rest_json_bhd", "platform_api")]


@pytest.mark.parametrize("lmg", LMG_CELLS, ids=LMG_IDS)
@pytest.mark.parametrize("method,rung", G2_METHODS, ids=[m for m, _r in G2_METHODS])
def test_pin_G2_own_read_methods_are_stored(monkeypatch, method, rung, lmg):
    data = [_product(source_method=method), _p1()]
    client = _run_job(monkeypatch, data, lmg=lmg)
    rows = _offers_for(client, _pid(data[0]))
    assert len(rows) == 1 and rows[0]["evidence_rung"] == rung, (method, rows)


@pytest.mark.parametrize("lmg", LMG_CELLS, ids=LMG_IDS)
def test_pin_G3_house_on_its_own_shop_is_stored(monkeypatch, lmg):
    p0 = _product("Lattafa", "Khamrah Eau de Parfum", title="Lattafa Khamrah Eau de Parfum 100ml",
                  url="https://" + HOST_HOUSE + "/products/khamrah", retailer=HOST_HOUSE)
    client = _run_job(monkeypatch, [p0, _p1()], lmg=lmg)
    rows = _offers_for(client, _pid(p0))
    assert len(rows) == 1 and rows[0]["merchant_id"] == HOST_HOUSE, rows
    assert [r for r in client.rows("kb_products") if r.get("brand") == "Lattafa"], \
        "the house's product row is written"


PK_CASES = [
    ("kb_copy", _product(source_method="page_scrape", _cached=True, _cache_source="kb")),
    ("converted_usd", _product(source_method="converted_usd")),
    ("estimated", _product(source_method="estimated", estimated=True)),
]
PO2_CASES = [
    ("us_leg_%d" % i, _o2(title, source_method="converted_usd", size=None, retailer=HOST_US,
                          url="https://" + HOST_US + "/products/imagination-%d" % i))
    for i, title in enumerate(O2_TITLES)
]


@pytest.mark.parametrize("lmg", LMG_CELLS, ids=LMG_IDS)
@pytest.mark.parametrize("case", PK_CASES + PO2_CASES, ids=[c[0] for c in PK_CASES + PO2_CASES])
def test_pin_never_stored_today(monkeypatch, case, lmg):
    name, p0 = case
    data = [copy.deepcopy(p0), _p1()]
    client = _run_job(monkeypatch, data, lmg=lmg)
    assert client.rows("kb_products"), "control: the high-identity job wrote its cards"
    assert _offers_for(client, _pid(data[0])) == [], name


@pytest.mark.parametrize("lmg", LMG_CELLS, ids=LMG_IDS)
def test_pin_O2_brandless_typed_name_writes_nothing(monkeypatch, lmg):
    p0 = _product("", "Imagination men", title=O2_TITLES[0], retailer=HOST_O2,
                  url="https://" + HOST_O2 + "/products/imagination")
    client = _run_job(monkeypatch, [p0, _p1()], lmg=lmg)
    assert client.rows("kb_offers") == [] and client.rows("kb_products") == [], client.ops


# ---------------------------------------------------------------------------
# OFF identity: ENABLE_KB_INGEST unset / "false" / " Off "
# ---------------------------------------------------------------------------

def _recorders(mp, scs, ki):
    labels, builds = [], []
    real_build = need(ki, "build_job")

    def _build(*args, **kwargs):
        builds.append(1)
        return real_build(*args, **kwargs)

    def _ff(coro, label, *_a, **_k):
        labels.append(label)
        close = getattr(coro, "close", None)
        if callable(close):
            close()

    mp.setattr(ki, "build_job", _build)
    mp.setattr(scs, "_fire_and_forget", _ff)
    return labels, builds


@pytest.mark.parametrize("spelling", OFF_SPELLINGS, ids=OFF_IDS)
def test_pin_off_tail_schedules_nothing(monkeypatch, spelling):
    scs, ki = need_module(SCS), need_module(KI)
    _set_flag(monkeypatch, INGEST, spelling)
    labels, builds = _recorders(monkeypatch, scs, ki)
    data = [_product(), _p1()]
    result = _result(data)
    before = copy.deepcopy(result)
    svc = need(scs, "StructuredComparisonService")()
    need(svc, "_kb_ingest_tail")(result, data, product_categories=["fragrances", "fragrances"],
                                 region="bahrain", vision=False)
    assert labels == [] and builds == [], (labels, builds)
    assert result == before, "the tail changed the body with both switches off"


@pytest.mark.parametrize("spelling", OFF_SPELLINGS, ids=OFF_IDS)
def test_pin_off_field_status_unchanged(monkeypatch, spelling):
    scs, ki = need_module(SCS), need_module(KI)
    _set_flag(monkeypatch, INGEST, spelling)
    monkeypatch.setenv(EXPOSE, "true")
    monkeypatch.setattr(ki, "_now", lambda: NOW, raising=False)
    labels, _builds = _recorders(monkeypatch, scs, ki)
    data = [_product(), _p1()]
    result = _result(data)
    svc = need(scs, "StructuredComparisonService")()
    need(svc, "_kb_ingest_tail")(result, copy.deepcopy(data),
                                 product_categories=["fragrances", "fragrances"],
                                 region="bahrain", vision=False)
    want = need(ki, "field_status")(copy.deepcopy(data), result, captured_at=NOW, vision=False)
    assert (result.get("metadata") or {}).get("field_status") == want
    assert "kb_ingest" not in labels, labels


# --- the FY25 compare driver (copied from the S81-17 file) ---------------------------

QUERY = "iPhone 15 vs Galaxy S24"
VISION = [{"brand": "Apple", "name": "iPhone 15"}, {"brand": "Samsung", "name": "Galaxy S24"}]
LLM_PARSED = {"products": [
    {"brand": "Apple", "name": "iPhone 15", "variant": None, "category": "electronics",
     "search_query": "Apple iPhone 15"},
    {"brand": "Samsung", "name": "Galaxy S24", "variant": None, "category": "electronics",
     "search_query": "Samsung Galaxy S24"}], "comparison_type": "value"}
USAGE = {"prompt_tokens": 100, "completion_tokens": 50}
SCENARIOS = {
    "rest_full": ("rest", {}),
    "stream_full": ("stream", {}),
    "camera_full": ("rest", {"vision": VISION}),
}


def _install(mp, svc, state):
    import app.services.structured_comparison_service as scs
    from app.services import audit_service as _audit
    from app.services import content_safety_service as _cs
    from app.services import scoring_service as _ss

    async def _parse(query):
        return json.loads(json.dumps(LLM_PARSED)), dict(USAGE)

    async def _gen(*_a, **_k):
        return ({"winner_index": 0, "winner_declaration": "iPhone wins",
                 "winner_reason": "battery", "verdict": "v", "pros": {}, "cons": {}},
                {"prompt_tokens": 7, "completion_tokens": 3})

    async def _cat_llm(*_a, **_k):
        return "electronics"

    async def _search(query, num_results=10, **kwargs):
        return {"organic": [{"title": "T " + query[:20], "link": "https://example.com/a",
                             "snippet": "spec sheet battery 4000 mAh"}]}

    async def _specs(*_a, **_k):
        return {"battery_mah": 4000, "storage_gb": 128, "display_size_in": 6.1}

    async def _price(*_a, **_k):
        return {"amount": 120.0, "currency": "BHD", "estimated": False,
                "source_method": "local_bhd", "retailer": "Best Buy",
                "url": "https://www.bestbuy.com/site/x/1.p", "title": "x", "in_stock": True}

    async def _reviews(*_a, **_k):
        return {"highlights": ["good"], "summary": "ok"}

    async def _rating(*_a, **_k):
        return {"rating": 4.5, "review_count": 10, "rating_verified": True,
                "rating_source": {"name": "example", "url": "https://example.com/r"}}

    async def _empty(*_a, **_k):
        return {}

    async def _none(*_a, **_k):
        return None

    async def _moderate(_self, _text):
        state["events"].append(["moderate"])
        return _cs.SafetyResult(allowed=True)

    async def _blocked_log(*_a, **_k):
        state["events"].append(["log_content_blocked"])  # no Supabase write (hermetic)

    real_ff = scs._fire_and_forget

    def _ff(coro, label):
        state["events"].append(["ff", label])
        state["labels"].append(label)
        return real_ff(coro, label)

    mp.setattr(_cs.ContentSafetyService, "moderate_output", _moderate)
    mp.setattr(scs, "_fire_and_forget", _ff)
    mp.setattr(_audit, "log_content_blocked", _blocked_log)
    mp.setattr(scs, "parse_product_query", _parse)
    mp.setattr(scs, "generate_comparison", _gen)
    mp.setattr(scs, "reconcile_pair_fairness", lambda *a, **k: None)
    mp.setattr(scs, "classify_category_llm", _cat_llm)
    mp.setattr(scs, "get_scoring_service", lambda: _ss.ScoringService())
    mp.setattr(scs, "search_web", _search)
    mp.setattr(scs, "tier2_fill_non_negotiables", _empty)
    mp.setattr(scs, "tier3_synthesize_non_negotiables", _empty)
    mp.setattr(scs, "collect_retailer_ratings", lambda *a, **k: [])
    mp.setattr(scs, "get_product_image_url", _none)
    svc._get_specs = _specs
    svc._get_price = _price
    svc._get_reviews = _reviews
    svc._get_verified_rating = _rating
    svc._smart_fallback_extract = _empty


async def _compare(mp, kind, *, vision=None, settle=0.0, state=None):
    import app.services.structured_comparison_service as scs

    state = state if state is not None else {}
    state.setdefault("events", [])
    state.setdefault("labels", [])
    mp.setattr(scs, "STREAM_HARD_CAP_SECONDS", 30.0)
    svc = scs.StructuredComparisonService()
    _install(mp, svc, state)
    kwargs = {"vision_products": copy.deepcopy(vision)} if vision else {}
    if kind == "rest":
        payload = await asyncio.wait_for(
            svc.compare_from_text(QUERY, region="bahrain", nocache=True, **kwargs), 60)
    else:
        payload = []

        async def _drain():
            async for event in svc.compare_from_text_streaming(QUERY, region="bahrain",
                                                               nocache=True):
                payload.append(list(event))
        await asyncio.wait_for(_drain(), 60)
    deadline = time.monotonic() + settle
    while time.monotonic() < deadline:
        await asyncio.sleep(0.02)
    return payload


def _normalize(obj):
    if isinstance(obj, dict):
        return {str(k): _normalize(v) for k, v in obj.items() if k not in VOLATILE}
    if isinstance(obj, (list, tuple)):
        return [_normalize(v) for v in obj]
    if isinstance(obj, float):
        return repr(obj)
    return obj


def _digest(snapshot):
    blob = json.dumps(_normalize(snapshot), sort_keys=True, default=repr, ensure_ascii=True)
    return hashlib.sha256(blob.encode("ascii")).hexdigest()


@pytest.mark.parametrize("name", sorted(SCENARIOS))
def test_pin_off_compare_output_identical(monkeypatch, name):
    """The compare body with ENABLE_KB_INGEST unset / "false" / " Off " equals the body of
    a run whose _kb_ingest_tail is a no-op: with both switches off the tail adds nothing,
    schedules no job and builds no projection (the S81-17 golden stays pinned by its P1)."""
    scs, ki = need_module(SCS), need_module(KI)
    builds = []
    real_build = need(ki, "build_job")

    def _build(*args, **kwargs):
        builds.append(1)
        return real_build(*args, **kwargs)

    monkeypatch.setattr(ki, "build_job", _build)
    cls = need(scs, "StructuredComparisonService")
    real_tail = need(cls, "_kb_ingest_tail")
    kind, kwargs = SCENARIOS[name]
    monkeypatch.setattr(cls, "_kb_ingest_tail", lambda self, *a, **k: None)
    baseline = asyncio.run(_compare(monkeypatch, kind, settle=0.1, **kwargs))
    monkeypatch.setattr(cls, "_kb_ingest_tail", real_tail)
    want = _digest(baseline)
    for spelling in OFF_SPELLINGS:
        _set_flag(monkeypatch, INGEST, spelling)
        state = {}
        payload = asyncio.run(_compare(monkeypatch, kind, settle=0.1, state=state, **kwargs))
        assert _digest(payload) == want, (name, spelling)
        assert "kb_ingest" not in state["labels"], (name, spelling, state["labels"])
    assert builds == [], "both switches off: no projection is built"


# --- FIX1 (ruling ORCH-P4A-E): the real compare exits with two fresh own reads -------------

OWN_QUERY = "Dior Sauvage Eau de Parfum vs Chanel Bleu de Chanel Eau de Parfum"
OWN_PARSED = {"products": [
    {"brand": "Dior", "name": "Sauvage Eau de Parfum", "variant": None, "category": "fragrances",
     "search_query": "Dior Sauvage Eau de Parfum"},
    {"brand": "Chanel", "name": "Bleu de Chanel Eau de Parfum", "variant": None,
     "category": "fragrances", "search_query": "Chanel Bleu de Chanel Eau de Parfum"}],
    "comparison_type": "value"}
OWN_LIVE = {
    "Dior": _price(url="https://" + HOST_BH + "/products/sauvage-edp-100", retailer=HOST_BH,
                   amount=52.0, title="Dior Sauvage Eau de Parfum 100ml"),
    "Chanel": _price(url="https://" + HOST_C + "/products/bleu-de-chanel-edp-100", retailer=HOST_C,
                     amount=55.0, title="Chanel Bleu de Chanel Eau de Parfum 100ml"),
}


def _install_own(mp, svc, state):
    """The FY25 install, then the fragrance parse, category, search, specs and the two
    own-read prices; every fire-and-forget coroutine is recorded by label and closed, so
    no job thread runs (a row runs the captured projection itself)."""
    import app.services.structured_comparison_service as scs

    _install(mp, svc, state)

    async def _parse(query):
        return json.loads(json.dumps(OWN_PARSED)), dict(USAGE)

    async def _cat_llm(*_a, **_k):
        return "fragrances"

    async def _search(query, num_results=10, **kwargs):
        return {"organic": [{"title": "T " + query[:20], "link": "https://example.com/a",
                             "snippet": "eau de parfum woody longevity 8 hours"}]}

    async def _specs(*_a, **_k):
        return {"concentration": "Eau de Parfum", "scent_family": "amber", "longevity": "8 hours"}

    async def _price_own(*a, **_k):
        found = OWN_LIVE.get(str(a[0]) if a else "")
        return copy.deepcopy(found) if found else {"amount": None, "currency": "BHD", "_cached": False}

    async def _none(*_a, **_k):
        return None

    def _ff(coro, label, *_a, **_k):
        state["labels"].append(label)
        close = getattr(coro, "close", None)
        if callable(close):
            close()

    mp.setattr(scs, "parse_product_query", _parse)
    mp.setattr(scs, "classify_category_llm", _cat_llm)
    mp.setattr(scs, "search_web", _search)
    mp.setattr(scs, "get_user_demographics", _none, raising=False)
    mp.setattr(scs, "_fire_and_forget", _ff)
    svc._get_specs = _specs
    svc._get_price = _price_own
    svc._fetch_behavior_profile = _none


async def _compare_own(mp, kind, state):
    import app.services.structured_comparison_service as scs

    state.setdefault("events", [])
    state.setdefault("labels", [])
    mp.setattr(scs, "STREAM_HARD_CAP_SECONDS", 30.0)
    svc = scs.StructuredComparisonService()
    _install_own(mp, svc, state)
    if kind == "rest":
        return await asyncio.wait_for(
            svc.compare_from_text(OWN_QUERY, region="bahrain", nocache=True), 60)
    payload = []

    async def _drain():
        async for event in svc.compare_from_text_streaming(OWN_QUERY, region="bahrain",
                                                           nocache=True):
            payload.append(list(event))
    await asyncio.wait_for(_drain(), 60)
    return payload


def test_red_FIX1_B1_compare_exit_stores_the_own_read(monkeypatch):
    """B1 (ruling ORCH-P4A-E): through the REAL compare exits, REST and stream, with
    ENABLE_EXACT_PRICE_GATE at its default, the job's projection keeps the cache marks the
    response builder's public view drops, so both fresh own reads are stored. (At the GREEN
    head every live price reached the gate without its marks and was refused as cached.)"""
    ki, lr = need_module(KI), need_module(LR)
    monkeypatch.setenv(INGEST, "true")
    monkeypatch.setattr(ki, "_now", lambda: NOW, raising=False)
    recs = _records(HOST_BH, HOST_C)
    monkeypatch.setattr(lr, "records_snapshot", lambda: copy.deepcopy(recs), raising=False)
    monkeypatch.setattr(lr, "load_records_sync", lambda *_a, **_k: copy.deepcopy(recs), raising=False)
    snaps = []
    real_build = need(ki, "build_job")

    def _build(*args, **kwargs):
        snaps.append(real_build(*args, **kwargs))
        return snaps[-1]

    monkeypatch.setattr(ki, "build_job", _build)
    for lmg in LMG_CELLS:
        _set_flag(monkeypatch, LMG, lmg)
        for kind in ("rest", "stream"):
            del snaps[:]
            state = {}
            asyncio.run(_compare_own(monkeypatch, kind, state))
            assert len(snaps) == 1 and state["labels"].count("kb_ingest") == 1, (lmg, kind, state["labels"])
            client = _KbClient()
            monkeypatch.setattr(ki, "_admin_client", client, raising=False)
            need(ki, "run_job")(snaps[0])
            hosts = sorted(str(r.get("merchant_id")) for r in client.rows("kb_offers"))
            marks = [(p.get("price") or {}).get("_cached") for p in snaps[0].get("products") or []]
            assert hosts == sorted([HOST_BH, HOST_C]), (lmg, kind, hosts, marks)


def test_pin_FIX1_body_identical_ingest_unset_and_set(monkeypatch):
    """FIX1 (ruling ORCH-P4A-E): the compare body, REST and stream, is byte-identical with
    ENABLE_KB_INGEST unset and set: the cache marks are read before the build and kept
    local, the projection never writes into the body, and the job is only scheduled."""
    ki = need_module(KI)
    monkeypatch.setattr(ki, "_now", lambda: NOW, raising=False)
    for kind in ("rest", "stream"):
        digests, scheduled = {}, {}
        for spelling in (None, "true"):
            _set_flag(monkeypatch, INGEST, spelling)
            state = {}
            digests[spelling] = _digest(asyncio.run(_compare_own(monkeypatch, kind, state)))
            scheduled[spelling] = state["labels"].count("kb_ingest")
        assert scheduled == {None: 0, "true": 1}, (kind, scheduled)
        assert digests[None] == digests["true"], kind


# ---------------------------------------------------------------------------
# SCAN and RUNG
# ---------------------------------------------------------------------------

def test_pin_scan_new_names_only_in_kb_ingest():
    """No serve path (nor any other app/ file) reads the gate or its reason keys."""
    names = ("store_refusal", "refused_base") + tuple("refused_" + r for r in REASONS)
    offenders = []
    for path in sorted((ROOT / "app").rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        rel = path.relative_to(ROOT).as_posix()
        if rel == "app/services/kb_ingest.py":
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        offenders.extend((rel, n) for n in names if n in text)
    assert offenders == [], offenders


RUNG_WANT = {
    "page_scrape": "page_evidence", "page_scrape_jsonld": "page_evidence",
    "local_bhd": "page_evidence", "shopify_json": "platform_api",
    "woo_store_api": "platform_api", "salla_api": "platform_api",
    "occ_rest_bhd": "platform_api", "magento_graphql_bhd": "platform_api",
    "rest_json_bhd": "platform_api", "page_scrape_rendered": None, "firecrawl": None,
    "firecrawl_brand_domain": None, "scrapedo_rendered": None, "official_brand": None,
    "zyte_render_bhd": None, "converted_usd": None, "estimated": None, "": None, None: None,
}


def test_pin_rung_for_unchanged():
    """cron_kb_enrich reads kb_ingest.rung_for: the gate never changes it."""
    rung_for = need(need_module(KI), "rung_for")
    assert {m: rung_for(m) for m in RUNG_WANT} == RUNG_WANT
