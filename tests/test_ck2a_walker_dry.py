"""CK2a, the cleaner: the walker rows of spec CK2a (version 4, section 4).

6 CONTROL rows (c01-c06), green at base and after the build: with ENABLE_KB_PARSER_V2 unset or at an
OFF word the walk is today's byte for byte and the cleaner is never imported; with "true" or "apply"
every stored row, request and wait equals the unset run's; a fault in the cleaner never reaches the
walk; one product builder. 13 RED rows (r30-r41, r43): the counts of the one guarded hook in the
reader's product builder, the per-host log line (counts and the host only) and the watch line of the
reader job's deploy file. Every row holds on the branch's base and on the tree of side B's pull
request 473 (LW2).

Rules of this file. A RED row fails at base on an AssertionError only: a new walker name is read
through ``d09._attr``, every other change is observed through the walker's ``main``, its product
builder ``_product`` or the deploy file. Hermetic: the D09 rig (fake fetch, SSRF validator, sleep,
clock and in-memory client) and the RDR-ZID rig built on it; no row opens a network connection. Every
ENABLE_* variable and every knob a row can read is removed first. Every fixture is INVENTED: hosts
under the reserved name example.test and made-up brand and product words ("Testhouse &amp; Sons",
"Alpha &amp; Rose"); no page or row of a real shop is copied here. A failure message names a row, a
host, a field or a count, never a page, a title or a brand.
"""
import ast
import json
import logging
import re
import sys
import types
from pathlib import Path

import pytest

from tests import test_hra_reader_shop_rows as hra
from tests import test_rdr_zid_reader as z
from tests import test_s81_d09_feed_walker as d09

ROOT = Path(__file__).resolve().parents[1]
FLAG = "ENABLE_KB_PARSER_V2"
STRICT = "ENABLE_FEED_WALKER_SHOPIFY_STRICT"
MODULE = "app.services.kb_text_clean"
LOGGERS = d09.G2_LOGGERS
#: CHANGE_KINDS of spec 3.2, in its order
KINDS = ("entity", "entity_unknown", "entity_invalid", "line_break", "control", "format", "space", "nfc")
TABLES = ("kb_products", "kb_variants", "kb_offers")
NEW_PATTERN = "app/services/kb_text_clean.py"
ORIGINAL_PATTERNS = ["scripts/cron_feed_walker.py", "scripts/kb_seed_common.py", "railway.feedwalker.json"]
JSON_HEADERS = {"content-type": "application/json"}

SHOP_A = "ck2a-shop-a.example.test"       # invented
SHOP_B = "ck2a-shop-b.example.test"       # invented
WOO_A = "ck2a-woo-a.example.test"         # invented
BRAND = "Testhouse &amp; Sons"            # invented (0a)
CLEAN_BRAND = "Quorvane"                  # invented
PRICE = "45.000"                          # the D09 template's variant price
R30_TITLES = ("Alpha &amp; Rose", "Beta\nRose", "Gamma\x07Rose", "Delta\U0000200fRose", "Musk&paradise",
              "&amp;paradise; Epsilon", "Zeta &paradise;")


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    hra._clean_env(monkeypatch)
    for name in (z.DELAY_KNOB, z.BUDGET_KNOB):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("FEED_WALKER_CURRENCY_PROBES", "0")
    yield


# ---------------------------------------------------------------------------
# fixtures (invented) and the rig
# ---------------------------------------------------------------------------

def _shop(i, title, vendor=CLEAN_BRAND):
    """An invented Shopify product on the D09 template; its product type "Perfume" and its tag
    "fragrance" carry the walker's fragrance signal (LW5)."""
    return d09._shop_product(i, title=title, vendor=vendor, product_type="Perfume", tags=["fragrance"])


def _woo(i, name, brand=BRAND):
    """An invented Woo product on the D09 template (category "Perfume"), its page on WOO_A."""
    return d09._woo_product(id=200 + i, name=name, brands=[{"name": brand}],
                            permalink="https://%s/product/item-%d/" % (WOO_A, i))


def _shop_routes(host, products, meta=None):
    routes = {"https://%s/products.json" % host: d09._shop_page(products)}
    if meta is not None:
        routes["https://%s/meta.json" % host] = (200, JSON_HEADERS, json.dumps(meta))
    return routes


def _w_mixed():
    """c01, c02 and c04 (c04 on c02's fixture, LW4): a Shopify host and a Woo host; the kept products
    include the invented title "Alpha &amp; Rose" with the invented vendor "Testhouse &amp; Sons"."""
    routes = _shop_routes(SHOP_A, [_shop(0, "Alpha &amp; Rose", BRAND), _shop(1, "Ondrel Quill")])
    routes["https://%s/wp-json/wc/store/products" % WOO_A] = d09._woo_page([_woo(0, "Pellwyn &amp; Ash 75ml")])
    return [d09._merchant(SHOP_A, rank=1), d09._merchant(WOO_A, mechanism="woo_store_json")], routes


def _w_fake():
    """c03 and r36: two kept products, both of the brand the fake cleaner faults on."""
    return [d09._merchant(SHOP_A)], _shop_routes(SHOP_A, [_shop(0, "Corvel Fern"), _shop(1, "Ondrel Quill")])


def _w_strict():
    """c05: the strict Shopify rules on (the production state): a meta answer that agrees."""
    products = [_shop(0, "Alpha &amp; Rose", BRAND), _shop(1, "Ondrel Quill")]
    return [d09._merchant(SHOP_A)], _shop_routes(SHOP_A, products, meta={"currency": "BHD", "country": "BH"})


def _fake_cleaner():
    """c03 and r36: a fake cleaner whose ``changes`` raises RuntimeError for the brand side of each
    product (it is given the fixture's brand), after the title side gathered keys (base check F4)."""
    fake = types.ModuleType(MODULE)
    fake.ENTITY_PATTERN = r"&(#[0-9]+|#x[0-9a-fA-F]+|[a-zA-Z]+);"
    fake.CHANGE_KINDS = KINDS
    fake.MAX_PASSES = 260

    def changes(value):
        if value == CLEAN_BRAND:
            raise RuntimeError("fake cleaner fault")
        return frozenset({"entity"})

    def display_text(value):
        return value + "!" if isinstance(value, str) else ""

    fake.changes = changes
    fake.display_text = display_text
    fake.key_text = display_text
    return fake


def _install_fake(monkeypatch):
    """The fake in BOTH places E5's import can read it: the package attribute and sys.modules."""
    import app.services

    fake = _fake_cleaner()
    monkeypatch.setitem(sys.modules, MODULE, fake)
    monkeypatch.setattr(app.services, "kb_text_clean", fake, raising=False)


def _walk(monkeypatch, tmp_path, merchants, routes, switch, mode="true", name="r.json", strict=None, wrap=None):
    """One run of the walker's ``main`` on the D09 rig with ENABLE_KB_PARSER_V2 at ``switch``."""
    common, fw = d09._mods()
    d09._set(monkeypatch, FLAG, switch)
    d09._set(monkeypatch, STRICT, strict)
    rig = d09.Rig(monkeypatch, common, merchants=merchants, routes=routes)
    if wrap is not None:
        rig.fetch = wrap(rig.fetch)
    rep = Path(tmp_path) / name
    assert d09._run(fw, mode, monkeypatch, ["--report", str(rep)]) == 0, "main did not return 0"
    return rig, d09._report(rep)


def _host(report, host):
    found = [h for h in report["hosts"] if h["host"] == host]
    assert len(found) == 1, "host %s: %d report entries" % (host, len(found))
    return found[0]


def _clean(counts):
    return {k: v for k, v in counts.items() if k.startswith("clean_")}


def _records(caplog, start):
    return [r for r in caplog.records[start:] if r.name in LOGGERS]


def _clean_records(records, host):
    """The per-host clean records of ``host`` (spec E7)."""
    return [r for r in records if ("clean host=%s " % host) in r.getMessage()]


def _fields(message):
    """The name=<int> pairs of a log message."""
    return {k: int(v) for k, v in re.findall(r"(\w+)=(-?\d+)", message)}


def _snap(monkeypatch, tmp_path, caplog, world, switch, mode, tag, strict=None):
    """A whole run, recorded: report, rows, client calls, requests, waits, events and log records."""
    merchants, routes = world()
    start = len(caplog.records)
    rig, rep = _walk(monkeypatch, tmp_path, merchants, routes, switch, mode=mode, name=tag + ".json", strict=strict)
    return {
        "report": hra._digest(rep),
        "rows": hra._digest({t: rig.client.rows(t) for t in TABLES}),
        "client": hra._digest([(q.table, q.kind(), q.ops) for q in rig.client.executed]),
        "requests": hra._digest([(f["url"], f["headers"], f["allow_redirects"]) for f in rig.fetches]),
        "waits": list(rig.sleeps),
        "events": hra._digest(rig.events),
        "logs": [(r.name, r.levelno, r.getMessage()) for r in _records(caplog, start)],
    }


def _parts(monkeypatch, tmp_path, world, switch, tag, mode="apply", strict=None):
    """What a run stores and requests: rows, client calls, requests, waits, host fields, ranking."""
    merchants, routes = world()
    rig, rep = _walk(monkeypatch, tmp_path, merchants, routes, switch, mode=mode, name=tag + ".json", strict=strict)
    return {
        "rows": {t: rig.client.rows(t) for t in TABLES},
        "client": hra._digest([(q.table, q.kind(), q.ops) for q in rig.client.executed]),
        "requests": [(f["url"], f["allow_redirects"]) for f in rig.fetches],
        "headers": hra._digest([f["headers"] for f in rig.fetches]),
        "waits": list(rig.sleeps),
        "validates": list(rig.validates),
        "events": hra._digest(rig.events),
        "hosts": [{k: h[k] for k in ("host", "reason", "pages", "products", "kept", "offers", "samples", "notes")}
                  for h in rep["hosts"]],
        "reasons": [(h["host"], h["reason"]) for h in rep["hosts"]],
        "ranking": rep["ranking"],
    }


def _r39_title():
    """An invented name of 255 code points ending in U+1D160 (NFC gives that code point 3)."""
    text = "Orvessa Lumtide Quellaro "
    while len(text) + len("Vandrel ") < 254:
        text += "Vandrel "
    return (text + "Zirk" * 30)[:254] + "\U0001d160"


# ---------------------------------------------------------------------------
# CONTROL rows (green at base and after the build)
# ---------------------------------------------------------------------------

def test_ck2a_c01_switch_off_is_today_byte_for_byte(monkeypatch, tmp_path, caplog):
    import app.services

    monkeypatch.delitem(sys.modules, MODULE, raising=False)
    monkeypatch.delattr(app.services, "kb_text_clean", raising=False)
    caplog.set_level(logging.INFO)
    ref = _snap(monkeypatch, tmp_path, caplog, _w_mixed, None, "apply", "c01_unset")
    for n, value in enumerate(d09.OFF_SPELLINGS[1:] + ["dry"]):
        got = _snap(monkeypatch, tmp_path, caplog, _w_mixed, value, "apply", "c01_%d" % n)
        for key in ref:
            assert got[key] == ref[key], "c01: switch %r: the %s moved" % (value, key)
    assert MODULE not in sys.modules, "c01: the cleaner module was imported with the switch OFF"
    assert not hasattr(app.services, "kb_text_clean"), "c01: app.services holds the cleaner module"
    rep = d09._report(Path(tmp_path) / "c01_unset.json")
    assert not [k for h in rep["hosts"] for k in h["counts"] if k.startswith("clean_")], "c01: a clean_* key"


@pytest.mark.parametrize("value", ["true", "apply"])
def test_ck2a_c02_true_and_apply_store_and_request_as_unset(monkeypatch, tmp_path, value):
    ref = _parts(monkeypatch, tmp_path, _w_mixed, None, "c02_unset")
    got = _parts(monkeypatch, tmp_path, _w_mixed, value, "c02_" + value)
    for key in ref:
        assert got[key] == ref[key], "c02: switch %r: the %s moved" % (value, key)


def test_ck2a_c03_a_fault_in_the_cleaner_never_reaches_the_walk(monkeypatch, tmp_path):
    """The fake's `changes` raises RuntimeError for the fixture's brand (the second side of every product),
    returns {"entity"} for the title, and its `display_text` changes the text, so that under the frozen E5
    each kept product gives one `clean_error` and no other key, and r36's named mutant bites."""
    _install_fake(monkeypatch)
    ref = _parts(monkeypatch, tmp_path, _w_fake, None, "c03_unset")
    got = _parts(monkeypatch, tmp_path, _w_fake, "true", "c03_true")
    for key in ("requests", "waits", "rows", "reasons", "ranking"):
        assert got[key] == ref[key], "c03: the %s moved" % key
    assert not [h for h, reason in got["reasons"] if reason == "error_RuntimeError"], "c03: error_RuntimeError"


def test_ck2a_c04_apply_counts_exactly_as_true(monkeypatch, tmp_path, caplog):
    caplog.set_level(logging.INFO)
    for mode in ("apply", "true"):
        apply_run = _snap(monkeypatch, tmp_path, caplog, _w_mixed, "apply", mode, "c04_apply_" + mode)
        true_run = _snap(monkeypatch, tmp_path, caplog, _w_mixed, "true", mode, "c04_true_" + mode)
        for key in apply_run:
            assert apply_run[key] == true_run[key], "c04: reader %s: the %s differs from the true run" % (mode, key)


def test_ck2a_c05_strict_rules_on_true_walks_as_unset(monkeypatch, tmp_path):
    ref = _parts(monkeypatch, tmp_path, _w_strict, None, "c05_unset", strict="true")
    got = _parts(monkeypatch, tmp_path, _w_strict, "true", "c05_true", strict="true")
    assert any(url.endswith("/meta.json") for url, _ in ref["requests"]), "c05: no meta read (strict rules off?)"
    for key in ("requests", "waits", "rows", "reasons"):
        assert got[key] == ref[key], "c05: the %s moved" % key


def _builder_calls(rel, tree):
    """(file, innermost enclosing function) of every build_product_row call."""
    out = []

    def visit(node, where):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                visit(child, child.name)
                continue
            if isinstance(child, ast.Call):
                f = child.func
                name = f.attr if isinstance(f, ast.Attribute) else (f.id if isinstance(f, ast.Name) else "")
                if name == "build_product_row":
                    out.append((rel, where))
            visit(child, where)

    visit(tree, "<module>")
    return out


def test_ck2a_c06_one_product_builder_call():
    files = ["scripts/cron_feed_walker.py"] + sorted("scripts/" + p.name
                                                      for p in (ROOT / "scripts").glob("feed_reader_*.py"))
    calls = []
    for rel in files:
        calls.extend(_builder_calls(rel, ast.parse((ROOT / rel).read_text(encoding="utf-8"))))
    assert calls == [("scripts/cron_feed_walker.py", "_product")], "c06: build_product_row calls %s" % calls


# ---------------------------------------------------------------------------
# RED rows (fail at base on an AssertionError; hold after the build)
# ---------------------------------------------------------------------------

def test_ck2a_r30_title_counts_of_seven_kept_products(monkeypatch, tmp_path, caplog):
    products = [_shop(i, title) for i, title in enumerate(R30_TITLES)]
    caplog.set_level(logging.INFO)
    start = len(caplog.records)
    rig, rep = _walk(monkeypatch, tmp_path, [d09._merchant(SHOP_A)], _shop_routes(SHOP_A, products), "true")
    h = _host(rep, SHOP_A)
    assert h["kept"] == 7, "r30: %d kept, not 7" % h["kept"]
    titles = {k[len("clean_title_"):]: v for k, v in h["counts"].items() if k.startswith("clean_title_")}
    want = {"changed": 5, "entity": 2, "entity_unknown": 2, "entity_left": 2, "line_break": 1, "control": 1,
            "format": 1}
    assert titles == want, "r30: title counts %s" % sorted(titles.items())
    recs = _clean_records(_records(caplog, start), SHOP_A)
    assert len(recs) == 1, "r30: %d clean records for the host" % len(recs)
    f = _fields(recs[0].getMessage())
    left, unknown = f.get("title_entity_left"), f.get("title_entity_unknown")
    assert left is not None and unknown is not None and left <= unknown, "r30: title_entity_left > title_entity_unknown"


def test_ck2a_r31_one_line_per_host_counts_and_the_host_only(monkeypatch, tmp_path, caplog):
    common, fw = d09._mods()
    keys = d09._attr(fw, "CLEAN_LOG_KEYS")
    calls = [c for f, c in hra._logger_calls()
             if isinstance(f, ast.Constant) and isinstance(f.value, str) and "clean host=" in f.value]
    assert len(calls) == 1, "r31: %d logger calls carry the clean line" % len(calls)
    fields = re.findall(r"(\w+)=%d", calls[0].args[0].value)
    assert ["clean_" + name for name in fields] == list(keys), "r31: the line's fields are not CLEAN_LOG_KEYS in order"
    bumpable = {"clean_%s_%s" % (side, kind) for side in ("title", "brand")
                for kind in ("changed",) + KINDS + ("entity_left", "emptied", "over_bound")} | {"clean_error"}
    assert bumpable == set(keys), "r31: CLEAN_LOG_KEYS is not the set of keys E5 can bump"
    titles = ("Corvel &amp; Fern", "Ondrel Quill", "Halvard &amp; Moss")
    hidden = titles + (BRAND, CLEAN_BRAND, PRICE)
    merchants = [d09._merchant(SHOP_A, rank=1), d09._merchant(SHOP_B, rank=2)]
    caplog.set_level(logging.DEBUG)
    for switch, want in ((None, 0), ("true", 1)):
        routes = _shop_routes(SHOP_A, [_shop(0, titles[0], BRAND), _shop(1, titles[1])])
        routes.update(_shop_routes(SHOP_B, [_shop(2, titles[2])]))
        start = len(caplog.records)
        rig, rep = _walk(monkeypatch, tmp_path, merchants, routes, switch, name="r31_%s.json" % want)
        records = _records(caplog, start)
        if not want:
            assert not [r for r in records if "clean host=" in r.getMessage()], "r31: a clean record, switch unset"
        for host in (SHOP_A, SHOP_B):
            mine = _clean_records(records, host)
            assert len(mine) == want, "r31: switch %r: host %s has %d clean records" % (switch, host, len(mine))
            if want:
                f = _fields(mine[0].getMessage())
                counts = _host(rep, host)["counts"]
                for k in keys:
                    assert f.get(k[len("clean_"):]) == counts.get(k, 0), "r31: host %s: %s is not the report's" % (host, k)
        for rec in caplog.records[start:]:
            msg = rec.getMessage().casefold()
            for text in hidden:
                assert text.casefold() not in msg, "r31: a title, brand or price text reached the log"


def test_ck2a_r32_refused_products_give_no_clean_key(monkeypatch, tmp_path):
    products = [_shop(0, "Tamsel &amp; Reed", ""), _shop(1, "Varrow &amp; Lune", "Unknown"),
                _shop(2, "Brivane\x00Moss &amp; Fen"), _shop(3, "Corvel &amp; Fern")]
    rig, rep = _walk(monkeypatch, tmp_path, [d09._merchant(SHOP_A)], _shop_routes(SHOP_A, products), "true")
    c = _host(rep, SHOP_A)["counts"]
    got = (c.get("no_brand"), c.get("no_identity"), c.get("refused_by_builder"))
    assert got == (1, 1, 1), "r32: refusal counts (no_brand, no_identity, refused_by_builder) %s" % (got,)
    assert _clean(c) == {"clean_title_changed": 1, "clean_title_entity": 1}, "r32: the host's clean counts %s" % sorted(
        _clean(c).items())


def test_ck2a_r33_brand_counted_by_the_same_hook_never_written(monkeypatch, tmp_path):
    routes = _shop_routes(SHOP_A, [_shop(0, "Ondrel Quill", BRAND)])
    routes["https://%s/wp-json/wc/store/products" % WOO_A] = d09._woo_page([_woo(0, "Pellwyn Ash 75ml")])
    merchants = [d09._merchant(SHOP_A, rank=1), d09._merchant(WOO_A, mechanism="woo_store_json")]
    rig, rep = _walk(monkeypatch, tmp_path, merchants, routes, "true", mode="apply")
    for host in (SHOP_A, WOO_A):
        c = _host(rep, host)["counts"]
        assert c.get("clean_brand_entity") == 1 and c.get("clean_brand_changed") == 1, "r33: host %s brand counts" % host
    brands = sorted({p["brand"] for p in rig.client.rows("kb_products")})
    assert brands == [BRAND], "r33: the stored brand is not the brand as the shop wrote it"


def test_ck2a_r34_further_reader_path_counts_and_the_e3_default(monkeypatch):
    common, fw = d09._mods()
    row = z.zid_row()
    entry = row["registry"][0]
    walk = fw.HostWalk(row, entry)
    walk.clean_mode = common.MODE_DRY
    pid = fw._product(walk, "Zedmark &amp; Orvane", z.CEDAR_NAME, [None], d09.NOW)
    assert pid is not None, "r34: the product was not kept"
    c = _clean(walk.counts)
    assert c.get("clean_brand_entity") == 1 and c.get("clean_brand_changed") == 1, "r34: brand counts %s" % sorted(c.items())
    monkeypatch.setenv(FLAG, "true")
    fresh = fw.HostWalk(row, entry)
    assert fw._product(fresh, "Zedmark &amp; Orvane", z.CEDAR_NAME, [None], d09.NOW) is not None, "r34: not kept"
    assert _clean(fresh.counts) == {}, "r34: a HostWalk built outside walk_host counted"


def test_ck2a_r35_the_watch_line():
    cfg = json.loads((ROOT / "railway.feedwalker.json").read_text(encoding="utf-8"))
    pats = cfg["build"]["watchPatterns"]
    assert NEW_PATTERN in pats, "r35: the cleaner module is not watched"
    at = pats.index(NEW_PATTERN)
    assert pats.index("scripts/feed_reader_zid.py") < at < pats.index("railway.feedwalker.json"), (
        "r35: the cleaner's pattern is not after the Zid reader and before the deploy file")
    assert [p for p in pats if p in ORIGINAL_PATTERNS] == ORIGINAL_PATTERNS, "r35: the original patterns changed order"
    for p in ("scripts/feed_reader_zid.py", "scripts/feed_reader_salla.py", "data/shopify_reader_only.json"):
        assert p in pats, "r35: %s is no longer watched" % p


def test_ck2a_r36_a_fault_counts_clean_error_only(monkeypatch, tmp_path):
    """The fake's `changes` raises RuntimeError for the fixture's brand (the second side of every product),
    returns {"entity"} for the title, and its `display_text` changes the text, so that under the frozen E5
    each kept product gives one `clean_error` and no other key, and r36's named mutant bites."""
    _install_fake(monkeypatch)
    merchants, routes = _w_fake()
    rig, rep = _walk(monkeypatch, tmp_path, merchants, routes, "true")
    h = _host(rep, SHOP_A)
    assert h["kept"] == 2, "r36: %d kept, not 2" % h["kept"]
    assert _clean(h["counts"]) == {"clean_error": h["kept"]}, "r36: clean counts %s" % sorted(_clean(h["counts"]).items())


def test_ck2a_r37_strict_rules_counted_once_and_zeros(monkeypatch, tmp_path, caplog):
    collide = _shop(0, "Halvard &amp; Moss")
    variant = collide["variants"][0]
    collide["variants"] = [dict(variant, id=1, sku="HM-1"), dict(variant, id=2, sku="HM-2")]
    routes = _shop_routes(SHOP_A, [collide], meta={"currency": "BHD", "country": "BH"})
    routes.update(_shop_routes(SHOP_B, [_shop(1, "Corvel &amp; Fern")], meta={"currency": "AED", "country": "BH"}))
    merchants = [d09._merchant(SHOP_A, rank=1), d09._merchant(SHOP_B, rank=2)]
    caplog.set_level(logging.INFO)
    start = len(caplog.records)
    rig, rep = _walk(monkeypatch, tmp_path, merchants, routes, "true", strict="true")
    a = _host(rep, SHOP_A)["counts"]
    assert a.get("size_collision") == 1, "r37: the variants did not collide"
    assert a.get("clean_title_changed") == 1 and a.get("clean_title_entity") == 1, "r37: not counted once"
    b = _host(rep, SHOP_B)
    assert b["reason"] == "currency_disagrees", "r37: host B was not ended by its meta read"
    assert _clean(b["counts"]) == {}, "r37: a host ended by the meta read has clean counts"
    recs = _clean_records(_records(caplog, start), SHOP_B)
    assert len(recs) == 1, "r37: %d clean records for the host ended by the meta read" % len(recs)
    f = _fields(recs[0].getMessage())
    assert f and all(v == 0 for v in f.values()), "r37: the line of the host ended by the meta read is not zeros"


def test_ck2a_r38_e4_before_the_further_reader_branch(monkeypatch, tmp_path, caplog):
    monkeypatch.setenv(FLAG, "true")
    node = dict(z.CEDAR_NODE, brand={"@type": "Brand", "name": "Zedmark &amp; Orvane"})
    routes = z.routes()
    routes[z.CEDAR_URL] = (200, z.HTML, z._page(node))
    caplog.set_level(logging.INFO)
    start = len(caplog.records)
    rig, rep = z._walk(monkeypatch, tmp_path, [z.zid_row()], routes)
    h = z._zid_host(rep)
    assert h["counts"].get("clean_brand_entity") == 1, "r38: the Zid host's brand_entity count"
    recs = _clean_records(_records(caplog, start), z.HOST)
    assert len(recs) == 1 and _fields(recs[0].getMessage()).get("brand_entity") == 1, "r38: the Zid host's clean record"


def test_ck2a_r39_emptied_brand_and_over_bound_title(monkeypatch, tmp_path, caplog):
    long_title = _r39_title()
    assert len(long_title) == 255 and long_title.endswith("\U0001d160"), "r39: the fixture's name"
    products = [_shop(0, "Orvessa Lumtide", "&#8203;"), _shop(1, long_title)]
    caplog.set_level(logging.INFO)
    start = len(caplog.records)
    rig, rep = _walk(monkeypatch, tmp_path, [d09._merchant(SHOP_A)], _shop_routes(SHOP_A, products), "true")
    h = _host(rep, SHOP_A)
    assert h["kept"] == 2, "r39: %d kept, not 2" % h["kept"]
    c = h["counts"]
    assert c.get("clean_brand_emptied") == 1 and c.get("clean_title_over_bound") == 1, "r39: emptied / over_bound"
    recs = _clean_records(_records(caplog, start), SHOP_A)
    f = _fields(recs[0].getMessage()) if len(recs) == 1 else {}
    assert f.get("brand_emptied") == 1 and f.get("title_over_bound") == 1, "r39: the clean record"


def test_ck2a_r40_one_id_twice_counts_twice(monkeypatch, tmp_path):
    products = [_shop(0, "Nerith &amp; Vale"), _shop(1, "Nerith &amp; Vale")]
    rig, rep = _walk(monkeypatch, tmp_path, [d09._merchant(SHOP_A)], _shop_routes(SHOP_A, products), "true",
                     mode="apply")
    assert len(rig.client.rows("kb_products")) == 1, "r40: not one product row for one id"
    assert _host(rep, SHOP_A)["counts"].get("clean_title_changed") == 2, "r40: clean_title_changed is not 2"


def test_ck2a_r41_the_switch_is_read_per_host_walk(monkeypatch, tmp_path, caplog):
    def wrap(orig):
        async def fetch(url, headers=None, timeout=None, allow_redirects=None):
            if SHOP_A in url:
                monkeypatch.setenv(FLAG, "true")
            return await orig(url, headers=headers, timeout=timeout, allow_redirects=allow_redirects)
        return fetch

    routes = _shop_routes(SHOP_A, [_shop(0, "Corvel &amp; Fern")])
    routes.update(_shop_routes(SHOP_B, [_shop(1, "Halvard &amp; Moss")]))
    merchants = [d09._merchant(SHOP_A, rank=1), d09._merchant(SHOP_B, rank=2)]
    caplog.set_level(logging.INFO)
    start = len(caplog.records)
    rig, rep = _walk(monkeypatch, tmp_path, merchants, routes, None, wrap=wrap)
    assert [h["host"] for h in rep["hosts"]] == [SHOP_A, SHOP_B], "r41: the hosts' walk order"
    records = _records(caplog, start)
    assert _clean(_host(rep, SHOP_A)["counts"]) == {}, "r41: host A counted (the switch was unset when it began)"
    assert not _clean_records(records, SHOP_A), "r41: host A has a clean record"
    assert _clean(_host(rep, SHOP_B)["counts"]), "r41: host B has no clean counts"
    assert len(_clean_records(records, SHOP_B)) == 1, "r41: host B has no clean record"


def test_ck2a_r43_the_line_carries_counts_and_the_host_only(monkeypatch, tmp_path, caplog):
    common, fw = d09._mods()
    prefix = d09._attr(fw, "PREFIX")
    title, vendor = "Velquarin &amp; Rose", "Velquarin &amp; Sons"
    caplog.set_level(logging.DEBUG)
    start = len(caplog.records)
    rig, rep = _walk(monkeypatch, tmp_path, [d09._merchant(SHOP_A)], _shop_routes(SHOP_A, [_shop(0, title, vendor)]),
                     "true")
    lines = [r for r in _records(caplog, start) if "clean host=" in r.getMessage()]
    assert len(lines) == 1 and ("clean host=%s " % SHOP_A) in lines[0].getMessage(), "r43: not one clean record"
    f = _fields(lines[0].getMessage())
    assert f.get("title_changed") == 1 and f.get("brand_changed") == 1, "r43: title_changed / brand_changed"
    args = lines[0].args
    assert isinstance(args, tuple) and len(args) > 2 and args[0] == prefix and args[1] == SHOP_A, "r43: prefix and host"
    assert all(isinstance(a, int) and not isinstance(a, bool) for a in args[2:]), "r43: an argument is not an int"
    for rec in caplog.records[start:]:
        msg = rec.getMessage().casefold()
        for text in ("velquarin", title, vendor, PRICE):
            assert text.casefold() not in msg, "r43: the marker word or a fixture text reached the log"
