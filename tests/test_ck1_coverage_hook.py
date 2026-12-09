"""CK1 BASELINE CHECKS, the run rows (spec CK1 section 4): ``run_baseline`` over the fake
client and the hook in ``scripts/cron_kb_coverage.py`` (sub-switch ENABLE_KB_BASELINE_CHECKS
of ENABLE_KB_COVERAGE_ROLLUP, read once after the totals line on the DRY / APPLY path).

RED rows here: R4 (the frozen line order; R4b every read ordered), R5 (APPLY writes only the
coverage upsert), R6 (each of the six reads raising omits exactly its lines; R6b the raw
offers and the latest view feed their own checks), R7 (no seeded value in a line, also through
an error's text), R10 (a raising hook), R11 (truncation of a paged read and of the merchants
read), R13 (the redirect exclusion), R14 (the redirect read failing). CONTROL rows here: K1
(switch unset: today's bytes) and K2 (parent OFF: the new switch is not even read).

The fakes and the frozen D17 world come from ``tests.test_s81_d17_coverage`` (the precedent
the spec names); the report and payload sha256 pins from ``tests.test_s81_d17b_coverage_paging``.
The module is reached through ``_mod()`` only. This file clears the new switch itself (the D17
fixture does not).

Rule P: every brand, line name and host below is invented ("Testhouse" / "Testoil" brands,
``.example`` / ``.test`` hosts). No clock, no network.

Hygiene: pure ASCII, LF; bounded runner only.
"""
from __future__ import annotations

import hashlib
import importlib
import importlib.util
import json
import logging
import re
import sys
import types
from datetime import timedelta

import pytest

D17 = "tests.test_s81_d17_coverage"
D17B = "tests.test_s81_d17b_coverage_paging"
MOD = "scripts.kb_baseline"
JOB = "scripts.cron_kb_coverage"
FLAG = "ENABLE_KB_COVERAGE_ROLLUP"
SWITCH = "ENABLE_KB_BASELINE_CHECKS"
LINE = re.compile(r"^\[KB_BASELINE\] check=(\S+) value=(\S+) n=(\d+)( partial=1)?$")
TOTALS = re.compile(r"^\[KB_BASELINE\] totals checks=(\d+) not_built=(\d+) partial=(\d+)$")
TODAY_TABLES = frozenset({"kb_products", "kb_offers_latest", "kb_variants", "kb_images", "kb_reviews", "kb_specs",
                          "kb_gaps", "search_logs", "kb_merchants", "kb_coverage_daily"})
#: The frozen line order of spec 3.4 (C1 .. C16, C5a before C5b).
FROZEN_ORDER = (
    "dup.crude_groups", "dup.crude_products", "dup.crude_groups_one_concentration", "dup.redirected_skipped",
    "dup.brand_groups", "dup.code_groups", "dup.code_drift",
    "house.unresolved_products", "house.unresolved_brands",
    "house.shop_name_brands", "house.shop_name_brands_reg",
    "name.entity", "name.control", "name.double_space", "name.untrimmed", "name.size_tail", "name.by_brand_tail",
    "null.product_concentration", "null.product_audience", "null.product_line",
    "null.variant_size", "null.variant_gtin", "null.offer_in_stock",
    "offer.without_size", "offer.sale_not_below_list",
    "currency.mismatch", "currency.market_unknown", "currency.bad_decimals",
    "price.outliers", "barcode.on_two_products",
    "shop.walked_silent_36h", "shop.walked_no_offer", "shop.walked_strict_uncertain",
    "name.arabic_script", "offer.one_price_two_sizes",
)


def _present(name):
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def _mod():
    assert _present(MOD), "scripts/kb_baseline.py does not exist (CK1 not implemented)"
    return importlib.import_module(MOD)


def _d17():
    return importlib.import_module(D17)


def _d17b():
    return importlib.import_module(D17B)


def _scripts_pkg():
    return importlib.import_module("scripts")


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    d17 = _d17()
    for name in (FLAG, SWITCH, "KB_COVERAGE_MAX_HOSTS", "ENABLE_LIVE_ROBOTS_HEALTH_FLUSH",
                 "ENABLE_FEED_WALKER_SHOPIFY_STRICT"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(d17._common(), "_now", lambda: d17.NOW)
    yield


def _messages(caplog):
    return [r.getMessage() for r in caplog.records]


def _ck1_lines(caplog):
    return [m for m in _messages(caplog) if m.startswith("[KB_BASELINE]")]


def _ck1_warnings(caplog):
    return [r.getMessage() for r in caplog.records
            if r.levelno == logging.WARNING and r.getMessage().startswith("[KB_BASELINE]")]


def _values(lines):
    out = {}
    for line in lines:
        m = LINE.match(line)
        if m:
            out[m.group(1)] = (int(m.group(2)), int(m.group(3)), bool(m.group(4)))
    return out


def _job(monkeypatch, caplog, parent, switch, *, tables=None, raise_on=(), report=None, argv=()):
    """One run of the coverage job's main() with the D17 fakes."""
    d17 = _d17()
    if parent is None:
        monkeypatch.delenv(FLAG, raising=False)
    else:
        monkeypatch.setenv(FLAG, parent)
    if switch is None:
        monkeypatch.delenv(SWITCH, raising=False)
    else:
        monkeypatch.setenv(SWITCH, switch)
    client = d17._Client(tables if tables is not None else d17._tables(), raise_on=raise_on)
    args = list(argv) + (["--report", str(report)] if report is not None else [])
    caplog.set_level(logging.INFO)
    caplog.clear()
    rc = importlib.import_module(JOB).main(args, client=client, redis=d17._Redis(d17._hashes()))
    return rc, client


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _payload_sha(client):
    ups = [o for o in client.writes() if o["table"] == "kb_coverage_daily"]
    assert len(ups) == 1, ups
    return _sha(json.dumps(ups[0]["payload"], sort_keys=True, default=str).encode("ascii"))


def _coverage_ok(caplog):
    """The [KB_COVERAGE] lines of the frozen D17 world: one mode line, the EXPECTED metric
    triples in order, one totals line."""
    d17 = _d17()
    lines = [m for m in _messages(caplog) if m.startswith("[KB_COVERAGE]")]
    assert lines and lines[0].startswith("[KB_COVERAGE] mode="), lines[:2]
    assert d17.TOTALS_LINE.match(lines[-1]), lines[-1]
    metrics = [d17.METRIC_LINE.match(x) for x in lines[1:-1]]
    assert all(metrics), lines
    assert [m.group(1) for m in metrics] == list(d17.EXPECTED), [m.group(1) for m in metrics]
    for m in metrics:
        value, n = d17.EXPECTED[m.group(1)]
        assert float(m.group(2)) == float(value) and int(m.group(3)) == n, m.group(0)


class _Leaf:
    """The real leaf with kb_product_id replaced by a table (C3 stays hand-computable)."""

    def __init__(self, real, mint):
        self._real, self.kb_product_id = real, mint

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return getattr(self._real(), name)


def _fake_leaf(monkeypatch, mint):
    common = _d17()._common()
    real = common.kb_leaf
    monkeypatch.setattr(common, "kb_leaf", lambda: _Leaf(real, mint))


def _drop_module(monkeypatch):
    monkeypatch.delitem(sys.modules, MOD, raising=False)
    monkeypatch.delattr(_scripts_pkg(), "kb_baseline", raising=False)


# ---------------------------------------------------------------------------
# the CK1 world (invented values only)
# ---------------------------------------------------------------------------

P1 = "fragrances|testhouse alpha|slate meadow|edp"
P2 = "fragrances|testhouse alpha|slate meadow|edt"
P3 = "fragrances|testoil beta|amber road|edp"
P4 = "fragrances|testoil beta|amber road eau de parfum|edp"
P5 = "fragrances|testhouse gamma|quiet harbour|-"
SHOP_A = "testhousealpha.example"
SHOP_G = "bh.testhousegamma.example"
SHOP_W = "w-walked.test"


def _p(pid, brand, name, conc):
    return {"id": pid, "brand": brand, "name": name, "line": None, "concentration": conc, "audience": None,
            "identity_confidence": "high"}


def ck1_products():
    return [
        _p(P1, "TESTHOUSE ALPHA", "Slate Meadow de Testhouse for Men, edP 100ml", "EDP"),
        _p(P2, "Testhouse Alpha", "Slate Meadow de Testhouse for Men, EDT 100ml", "EDT"),
        _p(P3, "Testoil Beta", "Amber Road EDP", "EDP"),
        _p(P4, "TESTOIL BETA", "Amber Road Eau de Parfum", "EDP"),
        _p(P5, "Testhouse Gamma", "Quiet Harbour", None),
    ]


def _mint(brand, name):
    table = {(p["brand"], p["name"]): p["id"] for p in ck1_products()}
    table[("Testhouse Alpha", "Slate Meadow de Testhouse for Men, EDT 100ml")] = P1
    table.pop(("Testhouse Gamma", "Quiet Harbour"))
    return table.get((brand, name))


def ck1_tables():
    d17 = _d17()
    now = d17.NOW
    seen = d17._iso(now - timedelta(hours=40))
    walked = d17._merchant(SHOP_W, "live")
    walked["registry"] = [{"order": 1, "mechanism": "woo_store_json", "categories": ["fragrances"],
                           "currency": "QAR"}]
    walked["tos"] = {"verdict": "allowed"}
    tables = d17._tables()
    tables["kb_products"] = ck1_products()
    tables["kb_variants"] = [
        {"id": P1 + "|100", "product_id": P1, "size_ml": 100, "gtin": "0000000000017"},
        {"id": P3 + "|50", "product_id": P3, "size_ml": 50, "gtin": "0000000000017"},
    ]
    tables["kb_offers"] = [
        {"id": "o1", "variant_id": P1 + "|100", "merchant_id": SHOP_W, "market": "QA", "observed_currency": "QAR",
         "amount": 20, "size_ml": 100, "list_vs_sale": "unknown", "first_seen": seen, "last_seen": seen},
    ]
    tables["kb_offers_latest"] = [
        {"id": "o1", "variant_id": P1 + "|100", "merchant_id": SHOP_W, "market": "QA", "observed_currency": "QAR",
         "amount": 20, "size_ml": 100, "in_stock": True, "last_seen": seen, "captured_at": seen},
    ]
    tables["kb_brands"] = [{"qid": "Q1", "label_en": "Testhouse Alpha", "label_ar": None}]
    tables["kb_merchants"] = tables["kb_merchants"] + [d17._merchant(SHOP_A, "candidate"),
                                                      d17._merchant(SHOP_G, "candidate"), walked]
    tables["kb_product_redirects"] = []
    return tables


def ck1_seeded():
    """Every seeded brand, name, id, host and URL of the CK1 and D17 worlds, lower case, plus the
    squeezed brands."""
    d17 = _d17()
    out = set()
    for table in (ck1_tables(), d17._tables()):
        for p in table["kb_products"]:
            out |= {p["id"].lower(), p["brand"].lower(), p["name"].lower(),
                    "".join(ch for ch in p["brand"].lower() if ch.isalnum())}
        for m in table["kb_merchants"]:
            out |= {m["host"].lower(), "https://" + m["host"].lower()}
        for v in table.get("kb_variants", []):
            out.add(v["id"].lower())
    return out


# ---------------------------------------------------------------------------
# R4: switch set + parent DRY: one line per check in the frozen order, then totals
# ---------------------------------------------------------------------------

def r4_check(lines):
    """R4 helper: the CK1 lines are exactly the frozen order, each matching LINE, then totals."""
    assert lines, "no [KB_BASELINE] line"
    names = []
    for line in lines[:-1]:
        m = LINE.match(line)
        assert m, line
        names.append(m.group(1))
    assert tuple(names) == FROZEN_ORDER, names
    t = TOTALS.match(lines[-1])
    assert t and int(t.group(1)) == len(FROZEN_ORDER), lines[-1]


def test_r4_dry_lines_in_frozen_order(monkeypatch, caplog):
    _mod()
    rc, client = _job(monkeypatch, caplog, "true", "true")
    assert rc == 0
    r4_check(_ck1_lines(caplog))
    assert TOTALS.match(_ck1_lines(caplog)[-1]).group(2, 3) == ("0", "0"), _ck1_lines(caplog)[-1]
    assert client.writes() == [], client.writes()


#: Every CK1 read and its one order column (spec 3.3: pages ordered by the primary key; the
#: brands by qid, the redirects by from_product_id, the merchants by host as the shared helper).
READ_ORDERS = {"kb_products": "id", "kb_variants": "id", "kb_offers": "id", "kb_offers_latest": "id",
               "kb_brands": "qid", "kb_product_redirects": "from_product_id", "kb_merchants": "host"}


def r4b_check(ops):
    """R4b helper: each relation read, every select carrying exactly its one ascending order."""
    assert {o["table"] for o in ops} == set(READ_ORDERS), sorted({o["table"] for o in ops})
    for o in ops:
        assert o["op"] == "select" and o["orders"] == [(READ_ORDERS[o["table"]], False)], o


def test_r4b_every_read_is_ordered(monkeypatch, caplog):
    mod = _mod()
    d17 = _d17()
    _fake_leaf(monkeypatch, _mint)
    client = _d17b()._order_client(ck1_tables())
    caplog.set_level(logging.INFO)
    caplog.clear()
    mod.run_baseline(client, d17.NOW, "kb_offers_latest")
    r4b_check(client.ops)


# ---------------------------------------------------------------------------
# R5: switch set + parent APPLY: the only write is the coverage upsert, payload as unset
# ---------------------------------------------------------------------------

def r5_check(writes, payload_sha):
    """R5 helper: exactly one write, the kb_coverage_daily upsert, whose payload sha256 is the
    frozen unset-switch value."""
    assert [(w["table"], w["op"]) for w in writes] == [("kb_coverage_daily", "upsert")], writes
    assert payload_sha == _d17b().UPSERT_SHA256_BASE, payload_sha


def test_r5_apply_writes_only_the_coverage_upsert(monkeypatch, caplog, tmp_path):
    _mod()
    out = tmp_path / "coverage.md"
    rc, client = _job(monkeypatch, caplog, "apply", "true", report=out)
    assert rc == 0
    assert _ck1_lines(caplog), "the switch was set but no [KB_BASELINE] line"
    r5_check(client.writes(), _payload_sha(client))
    assert _sha(out.read_bytes()) == _d17b().REPORT_SHA256_BASE


# ---------------------------------------------------------------------------
# R6: a raising read omits only its checks (one WARNING with the type name), exit 0
# ---------------------------------------------------------------------------

VARIANT_CHECKS = ("null.variant_size", "null.variant_gtin", "barcode.on_two_products")
MERCHANT_CHECKS = ("house.shop_name_brands", "house.shop_name_brands_reg", "shop.walked_silent_36h",
                   "shop.walked_no_offer", "shop.walked_strict_uncertain")
#: Which read feeds which value lines (spec 3.3 / 3.4): read label -> (relation, lines omitted).
READ_FEEDS = {
    "products": ("kb_products", (
        "dup.crude_groups", "dup.crude_products", "dup.crude_groups_one_concentration", "dup.redirected_skipped",
        "dup.brand_groups", "dup.code_groups", "dup.code_drift", "house.unresolved_products",
        "house.unresolved_brands", "house.shop_name_brands", "house.shop_name_brands_reg", "name.entity",
        "name.control", "name.double_space", "name.untrimmed", "name.size_tail", "name.by_brand_tail",
        "null.product_concentration", "null.product_audience", "null.product_line", "name.arabic_script")),
    "variants": ("kb_variants", VARIANT_CHECKS),
    "offers": ("kb_offers", ("offer.without_size", "offer.sale_not_below_list", "shop.walked_silent_36h",
                             "shop.walked_no_offer", "shop.walked_strict_uncertain")),
    "latest": ("kb_offers_latest", ("null.offer_in_stock", "currency.mismatch", "currency.market_unknown",
                                    "currency.bad_decimals", "price.outliers", "offer.one_price_two_sizes")),
    "brands": ("kb_brands", ("house.unresolved_products", "house.unresolved_brands")),
    "merchants": ("kb_merchants", MERCHANT_CHECKS),
}


def r6_check(lines, warnings, label):
    """R6 helper: one WARNING naming the read and the type; exactly the read's lines omitted;
    the totals count value lines in one unit (checks + not_built = every line)."""
    _table, omitted = READ_FEEDS[label]
    assert warnings == ["[KB_BASELINE] read=%s failed (RuntimeError)" % label], warnings
    got = _values(lines)
    assert sorted(got) == sorted(n for n in FROZEN_ORDER if n not in omitted), sorted(got)
    t = TOTALS.match(lines[-1])
    assert t, lines[-1]
    checks, not_built = int(t.group(1)), int(t.group(2))
    assert (checks, not_built, t.group(3)) == (len(FROZEN_ORDER) - len(omitted), len(omitted), "0"), lines[-1]
    assert checks + not_built == len(FROZEN_ORDER), lines[-1]


@pytest.mark.parametrize("label", sorted(READ_FEEDS))
def test_r6_raising_read_omits_only_its_checks(monkeypatch, caplog, label):
    _mod()
    rc, _client = _job(monkeypatch, caplog, "true", "true", raise_on={READ_FEEDS[label][0]})
    assert rc == 0
    r6_check(_ck1_lines(caplog), _ck1_warnings(caplog), label)


def feed_tables():
    """The CK1 world where the raw offers and the latest view differ on every check either
    feeds (a check fed from the wrong one gives another value or n)."""
    d17 = _d17()
    now = d17.NOW
    tables = ck1_tables()
    fresh, later = d17._iso(now - timedelta(hours=2)), d17._iso(now - timedelta(hours=2) + timedelta(minutes=5))
    old = d17._iso(now - timedelta(hours=40))
    raw = dict(variant_id=P1 + "|100", merchant_id=SHOP_W, market="QA", observed_currency="QAR")
    tables["kb_offers"] = [
        dict(raw, id="o1", amount=20, size_ml=100, list_vs_sale="sale", first_seen=fresh, last_seen=fresh),
        dict(raw, id="o2", amount=18, size_ml=None, list_vs_sale="list", first_seen=later, last_seen=later),
        dict(raw, id="o3", variant_id=P3 + "|50", market="UAE", observed_currency="AED", amount=12.345, size_ml=50,
             list_vs_sale="unknown", first_seen=old, last_seen=old),
    ]
    lat = dict(merchant_id=SHOP_W, market="QA", observed_currency="QAR", in_stock=True, last_seen=old,
               captured_at=old)
    tables["kb_offers_latest"] = [dict(lat, id="l1", variant_id=P1 + "|100", amount=20, size_ml=100)]
    tables["kb_offers_latest"] += [dict(lat, id="l%d" % (i + 2), variant_id=P3 + "|50", amount=a, size_ml=50)
                                   for i, a in enumerate((10, 11, 12, 100))]
    return tables


#: Raw-fed lines (3 raw rows) and latest-fed lines (5 latest rows) on feed_tables().
FEED_VALUES = {
    "offer.without_size": (1, 3), "offer.sale_not_below_list": (1, 1),
    "shop.walked_silent_36h": (0, 1), "shop.walked_no_offer": (0, 1), "shop.walked_strict_uncertain": (0, 1),
    "null.offer_in_stock": (0, 5), "currency.mismatch": (0, 5), "currency.market_unknown": (0, 5),
    "currency.bad_decimals": (0, 5), "price.outliers": (1, 4), "offer.one_price_two_sizes": (0, 5),
}


def r6b_check(lines):
    """R6b helper: every raw-fed and latest-fed line holds its own (value, n)."""
    got = _values(lines)
    for name, pair in FEED_VALUES.items():
        assert name in got and got[name][:2] == pair, (name, got.get(name), pair)


def test_r6b_raw_offers_and_latest_feed_their_own_checks(monkeypatch, caplog):
    _run_direct(monkeypatch, caplog, feed_tables())
    r6b_check(_ck1_lines(caplog))


# ---------------------------------------------------------------------------
# R7: no seeded brand, name, id, host or URL in any CK1 line
# ---------------------------------------------------------------------------

def r7_check(lines, seeded):
    """R7 helper: no seeded value (lower case) inside any line."""
    hits = [(s, line) for line in lines for s in seeded if s and s in line.lower()]
    assert hits == [], hits[:5]


def _leaky_client(tables, leaky):
    """The D17 client, but a read of a relation in ``leaky`` raises an error whose TEXT carries
    a seeded host and a seeded id (so a line that printed the error text would leak them)."""
    d17 = _d17()

    class _LeakyClient(d17._Client):
        def _execute(self, q):
            if q.table in leaky:
                self.ops.append({"table": q.table, "op": q.op, "payload": None, "kwargs": {},
                                 "filters": q.filters, "columns": q.columns})
                raise RuntimeError("read of %s failed for %s" % (P1, SHOP_W))
            return super()._execute(q)
    return _LeakyClient(tables)


def _leaky_mint(brand, name):
    raise KeyError(P1 + " " + SHOP_A)


def test_r7_no_seeded_value_in_any_line(monkeypatch, caplog):
    """R7: no seeded brand, name, id, host or URL in any CK1 line, also when a read and a check
    fail with an error whose text carries a seeded host and id (the redirect and the variants
    reads, and the C3 mint)."""
    mod = _mod()
    d17 = _d17()
    _fake_leaf(monkeypatch, _leaky_mint)
    client = _leaky_client(feed_tables(), {"kb_product_redirects", "kb_variants"})
    caplog.set_level(logging.INFO)
    caplog.clear()
    mod.run_baseline(client, d17.NOW, "kb_offers_latest")
    warns = _ck1_warnings(caplog)
    assert "[KB_BASELINE] read=redirects failed (RuntimeError)" in warns, warns
    assert "[KB_BASELINE] read=variants failed (RuntimeError)" in warns, warns
    assert "[KB_BASELINE] check=dup.code failed (KeyError)" in warns, warns
    lines = [m for m in _messages(caplog) if "KB_BASELINE" in m]
    lines += [r.getMessage() for r in caplog.records if r.name == "kb_baseline"]
    assert len(lines) > len(FROZEN_ORDER) - 5, lines
    r7_check(lines, ck1_seeded() | {P1.lower(), SHOP_W, SHOP_A})


# ---------------------------------------------------------------------------
# R10: the hook: a raising import gives one WARNING, exit 0, existing output unchanged
# ---------------------------------------------------------------------------

class _Boom(ValueError):
    pass


def _raising_module():
    mod = types.ModuleType(MOD)

    def run_baseline(*args, **kwargs):
        raise _Boom()
    mod.run_baseline = run_baseline
    return mod


@pytest.mark.parametrize("how,want", [("import", "ModuleNotFoundError"), ("run", "_Boom")])
def test_r10_hook_failure_is_one_warning(monkeypatch, caplog, tmp_path, how, want):
    importlib.import_module(JOB)
    _drop_module(monkeypatch)
    if how == "import":
        monkeypatch.setitem(sys.modules, MOD, None)
    else:
        fake = _raising_module()
        monkeypatch.setitem(sys.modules, MOD, fake)
        monkeypatch.setattr(_scripts_pkg(), "kb_baseline", fake, raising=False)
    out = tmp_path / "coverage.md"
    rc, client = _job(monkeypatch, caplog, "apply", "true", report=out)
    assert rc == 0
    assert _ck1_lines(caplog) == ["[KB_BASELINE] hook failed (%s)" % want], _ck1_lines(caplog)
    assert _ck1_warnings(caplog) == _ck1_lines(caplog)
    _coverage_ok(caplog)
    assert _sha(out.read_bytes()) == _d17b().REPORT_SHA256_BASE
    assert _payload_sha(client) == _d17b().UPSERT_SHA256_BASE


# ---------------------------------------------------------------------------
# R11: truncation: one WARNING, partial=1 on the fed checks, the partial total
# ---------------------------------------------------------------------------

def r11_check(lines, warnings, label="variants", names=VARIANT_CHECKS):
    """R11 helper: one truncated WARNING for the cut read (4 rows); partial=1 on exactly the
    lines that read feeds; totals partial = their number."""
    assert warnings == ["[KB_BASELINE] read=%s truncated rows=4" % label], warnings
    got = _values(lines)
    assert sorted(n for n, v in got.items() if v[2]) == sorted(names), got
    t = TOTALS.match(lines[-1])
    assert t and t.group(3) == str(len(names)), lines[-1]


@pytest.mark.parametrize("label,names", [("variants", VARIANT_CHECKS), ("merchants", MERCHANT_CHECKS)])
def test_r11_truncated_read_is_partial(monkeypatch, caplog, label, names):
    """R11: PAGE_SIZE 2, MAX_PAGES 2: the variants read (paged, last page full) and the
    merchants read (len == PAGE_SIZE * MAX_PAGES) each cut at 4 rows; every other relation
    holds fewer than 4 rows."""
    mod = _mod()
    d17 = _d17()
    common = d17._common()
    monkeypatch.setattr(common, "PAGE_SIZE", 2)
    monkeypatch.setattr(common, "MAX_PAGES", 2)
    _fake_leaf(monkeypatch, _mint)
    tables = ck1_tables()
    tables["kb_products"] = ck1_products()[:3]
    if label == "variants":
        tables["kb_merchants"] = tables["kb_merchants"][:3]
        tables["kb_variants"] = [{"id": "fragrances|testoil beta|amber road|edp|%d" % ml, "product_id": P3,
                                  "size_ml": ml, "gtin": None} for ml in (10, 20, 30, 40)]
    else:
        tables["kb_merchants"] = tables["kb_merchants"][:4]
    client = d17._Client(tables)
    caplog.set_level(logging.INFO)
    caplog.clear()
    mod.run_baseline(client, d17.NOW, "kb_offers_latest")
    r11_check(_ck1_lines(caplog), _ck1_warnings(caplog), label, names)


# ---------------------------------------------------------------------------
# R13 / R14: the redirect exclusion and its failed read
# ---------------------------------------------------------------------------

def _run_direct(monkeypatch, caplog, tables, raise_on=()):
    mod = _mod()
    d17 = _d17()
    _fake_leaf(monkeypatch, _mint)
    client = d17._Client(tables, raise_on=raise_on)
    caplog.set_level(logging.INFO)
    caplog.clear()
    mod.run_baseline(client, d17.NOW, "kb_offers_latest")
    return client


def test_r13_redirect_loser_leaves_the_duplicate_checks(monkeypatch, caplog):
    """R13: a kb_product_redirects row naming P2 (from_product_id) removes the pair P1 / P2
    from C1 and C3 and counts dup.redirected_skipped 1; C2 is unchanged."""
    tables = ck1_tables()
    _run_direct(monkeypatch, caplog, tables)
    before = _values(_ck1_lines(caplog))
    assert before["dup.crude_groups"][:2] == (2, 5) and before["dup.code_groups"][:2] == (1, 5), before
    tables["kb_product_redirects"] = [{"from_product_id": P2, "to_product_id": P1, "merge_id": "m-1",
                                       "created_at": "2026-11-01T00:00:00+00:00"}]
    client = _run_direct(monkeypatch, caplog, tables)
    after = _values(_ck1_lines(caplog))
    assert after["dup.crude_groups"] == (1, 4, False), after
    assert after["dup.crude_products"] == (2, 4, False), after
    assert after["dup.redirected_skipped"] == (1, 5, False), after
    assert after["dup.code_groups"] == (0, 4, False) and after["dup.code_drift"] == (1, 4, False), after
    assert after["dup.brand_groups"] == before["dup.brand_groups"] == (2, 5, False), (before, after)
    reads = [o for o in client.ops if o["table"] == "kb_product_redirects"]
    assert reads and all(o["op"] == "select" and o["columns"] == "from_product_id" for o in reads), reads


def test_r14_redirect_read_failure_is_partial(monkeypatch, caplog):
    """R14: a raising kb_product_redirects read: one WARNING read=redirects failed, C1 to C3
    still log (without the exclusion) with partial=1, nothing else is partial; exit 0 through
    the job as well."""
    _run_direct(monkeypatch, caplog, ck1_tables(), raise_on={"kb_product_redirects"})
    assert _ck1_warnings(caplog) == ["[KB_BASELINE] read=redirects failed (RuntimeError)"], _ck1_warnings(caplog)
    got = _values(_ck1_lines(caplog))
    dup = [n for n in FROZEN_ORDER if n.startswith("dup.")]
    assert sorted(n for n, v in got.items() if v[2]) == sorted(dup), got
    assert got["dup.crude_groups"] == (2, 5, True) and got["dup.code_groups"] == (1, 5, True), got
    rc, _client = _job(monkeypatch, caplog, "true", "true", raise_on={"kb_product_redirects"})
    assert rc == 0
    assert _ck1_warnings(caplog) == ["[KB_BASELINE] read=redirects failed (RuntimeError)"], _ck1_warnings(caplog)


# ---------------------------------------------------------------------------
# K1: switch unset: today's lines, report bytes and payload
# ---------------------------------------------------------------------------

def k1_check(messages, ops_tables, report_sha, payload_sha, newly_imported):
    """K1 helper: no CK1 line, today's tables only, the frozen report and payload sha256, the
    module never imported."""
    assert [m for m in messages if "KB_BASELINE" in m] == [], messages
    assert ops_tables == TODAY_TABLES, sorted(ops_tables ^ TODAY_TABLES)
    assert report_sha == _d17b().REPORT_SHA256_BASE, report_sha
    assert payload_sha == _d17b().UPSERT_SHA256_BASE, payload_sha
    assert newly_imported is False


@pytest.mark.parametrize("value", [None, "", "false", "garbage"], ids=["unset", "empty", "false", "garbage"])
def test_k1_switch_unset_is_todays_output(monkeypatch, caplog, tmp_path, value):
    importlib.import_module(JOB)
    _drop_module(monkeypatch)
    out = tmp_path / "coverage.md"
    rc, client = _job(monkeypatch, caplog, "apply", value, report=out)
    assert rc == 0
    _coverage_ok(caplog)
    k1_check(_messages(caplog), {o["table"] for o in client.ops}, _sha(out.read_bytes()), _payload_sha(client),
             MOD in sys.modules)


# ---------------------------------------------------------------------------
# K2: parent OFF + switch set: one INFO line, no client call, no app import
# ---------------------------------------------------------------------------

def test_k2_parent_off_switch_set_is_inert(monkeypatch, caplog):
    """K2: parent OFF, switch set: exit 0, one INFO line, no client call, no app import, and the
    new switch is never even read (spec 3.2)."""
    job = importlib.import_module(JOB)
    _drop_module(monkeypatch)
    d17 = _d17()
    monkeypatch.setenv(SWITCH, "true")
    monkeypatch.delenv(FLAG, raising=False)
    called = []
    monkeypatch.setattr(d17._common(), "_admin_client", lambda: called.append("admin") or d17._Client({}))
    asked = []
    real_flag = d17._common().house_flag
    monkeypatch.setattr(d17._common(), "house_flag", lambda name: asked.append(name) or real_flag(name))
    before = {m for m in sys.modules if m == "app" or m.startswith("app.")}
    rds = d17._Redis(d17._hashes())
    caplog.set_level(logging.INFO)
    caplog.clear()
    rc = job.main([], client=None, redis=rds)
    after = {m for m in sys.modules if m == "app" or m.startswith("app.")}
    assert rc == 0 and called == [] and rds.calls == []
    assert SWITCH not in asked, asked
    assert sorted(after - before) == [], sorted(after - before)
    assert MOD not in sys.modules
    msgs = _messages(caplog)
    assert [m for m in msgs if "KB_BASELINE" in m] == [], msgs
    assert len([m for m in msgs if m.startswith("[KB_COVERAGE]")]) == 1, msgs
