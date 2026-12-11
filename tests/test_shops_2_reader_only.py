"""SHOPS-2 part 1: a reader-only entry for Shopify shops outside the Bahrain tier, behind a switch that is off.

Rows of spec SHOPS-2 section 4, part 1: 11 RED rows (the side file data/shopify_reader_only.json, the
switch ENABLE_FEED_WALKER_SHOPIFY_READER_ONLY in scripts/cron_feed_walker.py and the watch line in
railway.feedwalker.json) and 8 CONTROL rows (green before and after the build: with the switch unset,
off or garbage the walk is today's, request for request and byte for byte; the catalogue rows, the
descriptor overlay and the serve path stay as they are).

Rules of this file. A RED row fails at base on an AssertionError only: a new walker name is set with
``monkeypatch.setattr(..., raising=False)`` and every other change is observed through the walker's
``select_hosts`` or ``main``. Hermetic: the D09 rig (fake fetch, SSRF validator, sleep, clock and
in-memory client); no row opens a socket. Every walker fixture is INVENTED: the host
``shop-ro.example.test`` under the reserved name ``example.test`` and the D09 feed template; no page of
a real shop is copied here. A failure message names a field, a rule, a count, a sorted index or the
invented host, never a page, a row or a real host: comparisons of lists that hold real hosts are made
into a boolean or a digest before the assertion. Byte-level reads of repository files go through
``_blob_bytes`` (CRLF folded to LF only on a Windows checkout).
"""
import ast
import hashlib
import importlib
import json
import logging
import os
import re
from pathlib import Path

import pytest

from tests import test_hra_reader_shop_rows as hra
from tests import test_s81_d09_feed_walker as d09

ROOT = Path(__file__).resolve().parents[1]
LOGGER = "cron_feed_walker"

FLAG = "ENABLE_FEED_WALKER_SHOPIFY_READER_ONLY"
STRICT = "ENABLE_FEED_WALKER_SHOPIFY_STRICT"
SIDE_FILE = ROOT / "data" / "shopify_reader_only.json"
ENTRY_COUNT = 41
ENTRIES_SHA256 = "a6e7f9aae6de952e03f200945181535ee43aa7d90d3e5797cb2526045a446e9a"
SET_COUNT = 118
SET_SHA256 = "3d06890b76aa8c0aacfae9f57f17e122d96ee0b4291a778321a9a88ce7b7cdb0"
SET_ROWS_SHA256 = "d42dbc2039f17899150ab1734a41912a5d1e1cb9a5c6b7f4302fc40b00c7daeb"
LIVE_COUNT = 275
LIVE_SHA = "dca781938ac802d308d99ee366fd8d82d5a0b6e31efa3f7e1d6c05f8eb1bba03"
DESCRIPTORS_SHA = "cec5f6f97c483ad8efa2c133c49567e1d4d99cbe65035286c155ba439d32e528"
ISO2_TABLE = {"UAE": "AE", "AE": "AE", "KSA": "SA", "SA": "SA", "KW": "KW", "QA": "QA", "OM": "OM"}
CURRENCY_OF = {"AE": "AED", "SA": "SAR", "KW": "KWD", "QA": "QAR", "OM": "OMR"}
EXCLUDED_HOSTS = ("ghawali.com", "sa.ghawali.com", "samawa.ae", "om.asgharali.com",
                  "om.junaidperfumes.com")
#: SHOPS-5: entries the relay added that the rule cannot decide (no written country, or not a
#: Shopify-marked candidate), with the country the relay ruled or, where one is written, the candidate's.
RELAY_ENTRIES = {"albayanperfumes.com": "SA", "ardalzaafaranshop.com": "AE", "letoile.ae": "AE",
                 "parisgallery.ae": "AE", "rasasistore.com": "AE", "swissarabian.com": "AE"}
RO_HOST = "shop-ro.example.test"          # invented
RO_ORIGIN = "https://" + RO_HOST

CATALOGUE = ROOT / "data" / "bh_gcc_sources.json"
DESCRIPTORS = ROOT / "data" / "search_descriptors.json"
WATCH = "data/shopify_reader_only.json"
ORIGINAL_PATTERNS = ["scripts/cron_feed_walker.py", "scripts/kb_seed_common.py", "railway.feedwalker.json"]
JSON_HEADERS = {"content-type": "application/json"}
PAGE_1 = RO_ORIGIN + "/products.json?limit=250&page=1"
OFFER_PAIRS = (("AE", "AED"), ("SA", "SAR"), ("QA", "QAR"), ("OM", "OMR"), ("KW", "KWD"))
#: C08's mixed pairs (round 2): each entry market with "BHD", and "BH" with each entry currency, so that
#: the market test and the currency test of the serve rule are each pinned alone.
MIXED_PAIRS = tuple((m, "BHD") for m, _c in OFFER_PAIRS) + tuple(("BH", c) for _m, c in OFFER_PAIRS)


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    hra._clean_env(monkeypatch)
    yield


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def _blob_bytes(path):
    """The file's bytes as the repository stores them (LF line ends).

    A Windows checkout may hand a text file out with CRLF line ends; the
    stored blob has LF. Everywhere else the bytes are taken as they are, so
    the byte pins stay strict where the checks run. (A copy of
    tests/test_shops_1_catalogue_rows.py::_blob_bytes, not an import.)
    """
    raw = Path(path).read_bytes()
    if os.name == "nt":
        raw = raw.replace(b"\r\n", b"\n")
    return raw


def _sha(text):
    return hashlib.sha256(text.encode("ascii")).hexdigest()


def _canon(rows):
    return "\n".join(json.dumps(r, sort_keys=True, separators=(",", ":"), ensure_ascii=True) for r in rows)


def _bsrd():
    return importlib.import_module("scripts.build_source_registry_data")


def _the_set(catalogs=None):
    """{host: winning candidate object} of the set of spec 2e: the generator's skips and
    first-wins (build_source_registry_data.py:365-378), a Shopify marking, not the bahrain tier."""
    bsrd = _bsrd()
    literal = bsrd._literal_domains()
    seen = set()
    out = {}
    for path in (bsrd._CATALOGS if catalogs is None else catalogs):
        rows = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(rows, list):
            rows = list(rows.values())[0] if isinstance(rows, dict) else []
        for obj in rows:
            domain = bsrd._norm_domain(obj.get("domain", ""))
            if not domain:
                continue
            if any(domain == nd or domain.endswith("." + nd) for nd in bsrd._NON_RETAIL_DOMAINS):
                continue
            if any(domain == ld or domain.endswith("." + ld) for ld in literal):
                continue
            if domain in seen:
                continue
            mf = bsrd._mechanism_and_flags(obj)
            if mf is None:
                continue
            seen.add(domain)
            tier = bsrd._tier_weight(obj.get("currency", ""), obj.get("country") or "BH")[0]
            if mf["is_shopify"] and tier != "bahrain":
                out[domain] = obj
    return out


def _gen_rows(path=CATALOGUE):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _side_hosts():
    assert SIDE_FILE.is_file(), "side file missing"
    data = json.loads(SIDE_FILE.read_text(encoding="utf-8"))
    ok = isinstance(data, dict) and isinstance(data.get("hosts"), dict)
    assert ok, "side file has no hosts map"
    return data["hosts"]


def _ro_row(entry=None, **kw):
    """The invented stored row: live, a terms verdict, a robots record, a plain gcc catalogue entry."""
    from app.services import kb_service as kb

    reg = {"origin": "catalog", "order": 1000, "domain": RO_HOST, "tier": "gcc", "categories": ["fragrances"],
           "weight": 1.5, "mechanism": "", "is_shopify": False, "currency": "AED", "priority_rank": 50}
    reg.update(entry or {})
    args = dict(host=RO_HOST, updated_at=d09.NOW, country="UAE", currency_hint="AED", registry=[reg],
                robots=d09._robots(RO_ORIGIN), tos={"verdict": "allowed"}, status="live")
    args.update(kw)
    row = kb.build_merchant_row(**args)
    assert row is not None, "the builder refused the invented row"
    return row


def _side(monkeypatch, tmp_path, hosts, name="shopify_reader_only.json"):
    """A tmp side file holding ``hosts``; the walker's READER_ONLY_FILE points at its absolute path."""
    _common, fw = d09._mods()
    path = Path(tmp_path) / name
    text = json.dumps({"about": "invented side file of a test", "hosts": hosts}, indent=1, sort_keys=True)
    path.write_text(text + "\n", encoding="ascii")
    monkeypatch.setattr(fw, "READER_ONLY_FILE", str(path), raising=False)
    return path


def _meta(currency="AED", country="AE"):
    return 200, JSON_HEADERS, json.dumps({"currency": currency, "country": country})


def _ro_routes(meta=None):
    return {RO_ORIGIN + "/meta.json": meta or _meta(),
            RO_ORIGIN + "/products.json": d09._shop_page([d09._shop_product(0)])}


def _walk(monkeypatch, tmp_path, merchants, routes, mode="true", strict="true", name="r.json"):
    """FLAG on, STRICT as given, a tmp side file {RO_HOST: "AE"}: one walker run under the D09 rig."""
    common, fw = d09._mods()
    d09._set(monkeypatch, FLAG, "true")
    d09._set(monkeypatch, STRICT, strict)
    _side(monkeypatch, tmp_path, {RO_HOST: "AE"})
    rig = d09.Rig(monkeypatch, common, merchants=merchants, routes=routes)
    rep = Path(tmp_path) / name
    code = d09._run(fw, mode, monkeypatch, ["--report", str(rep)])
    assert code == 0, "main did not return 0"
    return rig, d09._report(rep)


def _ro_entry(report):
    found = [h for h in report["hosts"] if h["host"] == RO_HOST]
    n = len(found)
    assert n == 1, "no report entry for %s (%d entries)" % (RO_HOST, n)
    return found[0]


def _ro_reason(report):
    found = [h for h in report["hosts"] if h["host"] == RO_HOST]
    return found[0]["reason"] if len(found) == 1 else None


def _py_files(top):
    for path in sorted((ROOT / top).rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        yield path.relative_to(ROOT).as_posix(), path.read_text(encoding="utf-8", errors="replace")


def _names_scan(files):
    """The paths of (path, text) pairs whose text names the side file or the switch."""
    return sorted(rel for rel, text in files if "shopify_reader_only" in text or FLAG in text)


# ---------------------------------------------------------------------------
# RED rows (fail at base on their own assertion)
# ---------------------------------------------------------------------------

def test_shops_2_r01_side_file_frozen():
    assert SIDE_FILE.is_file(), "side file missing"
    raw = _blob_bytes(SIDE_FILE)
    ascii_only = all(b < 128 for b in raw)
    assert ascii_only, "side file is not ASCII"
    has_cr = b"\r" in raw
    assert not has_cr, "side file holds a CR"
    one_newline = raw.endswith(b"\n") and not raw.endswith(b"\n\n")
    assert one_newline, "side file does not end with exactly one newline"
    obj = json.loads(raw.decode("ascii"))
    assert isinstance(obj, dict), "side file is not an object"
    keys = sorted(obj)
    assert keys == ["about", "hosts"], "side file keys: %s" % keys
    frozen = raw == (json.dumps(obj, indent=1, sort_keys=True, ensure_ascii=True) + "\n").encode("ascii")
    assert frozen, "side file is not in the frozen form (indent 1, sorted keys, final newline)"
    hosts = obj["hosts"]
    assert isinstance(hosts, dict), "hosts is not an object"
    n = len(hosts)
    assert n == ENTRY_COUNT, "side entries: %d, want %d" % (n, ENTRY_COUNT)
    digest = _sha(json.dumps(hosts, sort_keys=True, separators=(",", ":"), ensure_ascii=True))
    assert digest == ENTRIES_SHA256, "side entries digest moved"


def test_shops_2_r02_entries_are_rows_of_the_set():
    side = sorted(_side_hosts())
    the_set = _the_set()
    gen = {r["domain"]: r for r in _gen_rows()}
    outside = [i for i, h in enumerate(side) if h not in the_set and h not in RELAY_ENTRIES]
    assert not outside, "side entries (sorted index) that are not rows of the set: %s" % outside
    bad = []
    for i, host in enumerate(side):
        row = gen.get(host)
        if row is None:
            bad.append((i, "no catalogue row"))
            continue
        if row.get("mechanism") != "":
            bad.append((i, "mechanism"))
        if row.get("is_shopify") is not False:
            bad.append((i, "is_shopify"))
        if row.get("tier") != "gcc":
            bad.append((i, "tier"))
        if row.get("genuine_method") != "page_scrape_jsonld":
            bad.append((i, "genuine_method"))
    assert not bad, "side entries (sorted index, field) whose catalogue row is not a plain gcc row: %s" % bad


def test_shops_2_r03_side_file_is_the_rule():
    hosts = _side_hosts()
    from app.services import merchant_registry as mr

    the_set = _the_set()
    gen = {r["domain"]: r for r in _gen_rows()}
    expected = {}
    rules = {}
    no_row = 0
    for host, obj in the_set.items():
        row = gen.get(host)
        if row is None:
            no_row += 1
            continue
        written = obj.get("country")
        code = ISO2_TABLE.get(written) if isinstance(written, str) else None
        why = []
        if code is None:
            why.append("E2")
        cats = row.get("categories")
        if cats and "fragrances" not in cats:
            why.append("E3")
        if row.get("status") == "dead":
            why.append("E4")
        if code is not None and row.get("currency") != CURRENCY_OF[code]:
            why.append("E6")
        if host in EXCLUDED_HOSTS:
            why.append("excluded")
        if host in mr.RESIDENTIAL_READ_HOSTS:
            why.append("E9")
        rules[host] = why
        if not why:
            expected[host] = code
    assert no_row == 0, "%d hosts of the set have no catalogue row" % no_row
    expected.update(RELAY_ENTRIES)
    side = sorted(hosts)
    kept_out = [(i, ",".join(rules.get(h) or ["not in the set"])) for i, h in enumerate(side) if h not in expected]
    assert not kept_out, "side entries (sorted index, rule) that the rule keeps out: %s" % kept_out
    missing = [i for i, h in enumerate(sorted(expected)) if h not in hosts]
    assert not missing, "rule entries (sorted index of the rule's map) missing from the side file: %s" % missing
    wrong = [i for i, h in enumerate(side) if hosts[h] != expected[h]]
    assert not wrong, "side entries (sorted index) whose country is not the table's: %s" % wrong
    same = hosts == expected
    assert same, "the side file is not the rule's map"


def test_shops_2_r04_switch_on_selects_a_shopify_view(monkeypatch, tmp_path):
    _common, fw = d09._mods()
    d09._set(monkeypatch, FLAG, "true")
    _side(monkeypatch, tmp_path, {RO_HOST: "AE"})
    row = _ro_row()
    picked = fw.select_hosts([row])
    n = len(picked)
    assert n == 1, "picked %d hosts, want 1" % n
    prow, entry = picked[0]
    assert entry["mechanism"] == "shopify", "picked entry mechanism %r" % (entry.get("mechanism"),)
    assert prow["country"] == "AE", "picked row country %r" % (prow.get("country"),)
    assert prow is not row, "the picked row is the stored row itself, not a copy"
    assert row["country"] == "UAE", "the stored row's country was changed"
    assert row["registry"][0]["mechanism"] == "", "the stored row's entry was changed"


def test_shops_2_r05_strict_dry_walk(monkeypatch, tmp_path):
    from app.services import robots_registry as rr

    rig, rep = _walk(monkeypatch, tmp_path, [_ro_row()], _ro_routes())
    host = _ro_entry(rep)
    assert host["reason"] == "ok", "reason %s" % host["reason"]
    assert host["pages"] == 1, "pages %d" % host["pages"]
    assert "country_disagrees" not in host["counts"], "country_disagrees counted"
    paths = [u[len(RO_ORIGIN):] if u.startswith(RO_ORIGIN) else "(another origin)" for u in rig.urls()]
    assert rig.urls() == [RO_ORIGIN + "/meta.json", PAGE_1], "fetched paths %s" % paths
    named = all(f["headers"] == rr._REQUEST_HEADERS for f in rig.fetches)
    assert named, "a fetch carried other headers than the named ones"
    no_follow = all(f["allow_redirects"] is False for f in rig.fetches)
    assert no_follow, "a fetch let the library follow redirects"


def test_shops_2_r06_apply_market_is_the_entry(monkeypatch, tmp_path):
    rig, rep = _walk(monkeypatch, tmp_path, [_ro_row()], _ro_routes(), mode="apply")
    offers = rig.client.rows("kb_offers")
    n = len(offers)
    assert n > 0, "offer rows %d" % n
    assert all(o.get("market") == "AE" for o in offers), "an offer market is not AE"
    assert all(o.get("merchant_id") == RO_HOST for o in offers), "an offer merchant_id is not the invented host"
    assert all(o.get("observed_currency") == "AED" for o in offers), "an offer currency is not AED"
    writes = sum(1 for q in rig.client.executed if q.table == "kb_merchants" and q.kind() != "select")
    assert writes == 0, "%d writes to kb_merchants" % writes
    assert _ro_entry(rep)["reason"] == "ok", "reason is not ok"


def test_shops_2_r07_meta_country_counted_not_stop(monkeypatch, tmp_path):
    rig, rep = _walk(monkeypatch, tmp_path, [_ro_row()], _ro_routes(meta=_meta(country="QA")))
    host = _ro_entry(rep)
    assert host["reason"] == "ok", "reason %s" % host["reason"]
    counted = host["counts"].get("country_disagrees")
    assert counted == 1, "country_disagrees %r" % (counted,)


def test_shops_2_r08_gates_and_forms(monkeypatch, tmp_path):
    _common, fw = d09._mods()
    # (a) no terms verdict: tos, no request
    rig, rep = _walk(monkeypatch, tmp_path, [dict(_ro_row(), tos={})], _ro_routes(), name="a.json")
    reason = _ro_reason(rep)
    assert reason == "tos", "reason %s, want tos" % reason
    n = len(rig.fetches)
    assert n == 0, "(a) %d fetches" % n
    # (b) a stored candidate is not selected
    n = len(fw.select_hosts([dict(_ro_row(), status="candidate")]))
    assert n == 0, "(b) a candidate row was selected"
    # (c) no robots record: no_record, no request
    rig, rep = _walk(monkeypatch, tmp_path, [dict(_ro_row(), robots=None)], _ro_routes(), name="c.json")
    reason = _ro_reason(rep)
    assert reason == "no_record", "reason %s, want no_record" % reason
    n = len(rig.fetches)
    assert n == 0, "(c) %d fetches" % n
    # (d) the stored robots rules refuse the feed path: robots, and the feed is never fetched
    refusing = d09._robots(RO_ORIGIN, body="User-agent: *\nDisallow: /products.json\n")
    rig, rep = _walk(monkeypatch, tmp_path, [_ro_row(robots=refusing)], _ro_routes(), name="d.json")
    reason = _ro_reason(rep)
    assert reason == "robots", "reason %s, want robots" % reason
    n = sum(1 for u in rig.urls() if "/products.json" in u)
    assert n == 0, "(d) the refused feed path was fetched %d times" % n
    # (e) entries that are not a plain gcc catalogue entry get no Shopify view
    forms = (("bahrain", {"tier": "bahrain"}), ("woo", {"mechanism": "woo_store_json"}),
             ("is_shopify", {"is_shopify": True}), ("literal", {"origin": "literal"}),
             ("electronics", {"categories": ["electronics"]}))
    for label, change in forms:
        row = _ro_row(entry=change)
        picks = fw.select_hosts([row])
        n = len(picks)
        if label == "woo":
            assert n == 1, "(e) woo form: %d picks" % n
            mech = picks[0][1].get("mechanism")
            assert mech == "woo_store_json", "(e) woo form picked as %r" % (mech,)
            assert picks[0][0] is row, "(e) woo form picked through a view"
        else:
            assert n == 0, "(e) form %s picked %d times" % (label, n)


def test_shops_2_r09_one_info_line(monkeypatch, tmp_path, caplog):
    _common, fw = d09._mods()
    caplog.set_level(logging.INFO, logger=LOGGER)
    _side(monkeypatch, tmp_path, {RO_HOST: "AE"})
    d09._set(monkeypatch, FLAG, "true")
    start = len(caplog.records)
    fw.select_hosts([_ro_row()])
    recs = [r for r in caplog.records[start:] if r.name == LOGGER and "reader_only" in r.getMessage()]
    n = len(recs)
    assert n == 1, "reader_only records %d" % n
    assert recs[0].levelno == logging.INFO, "the reader_only record is not INFO"
    line_ok = recs[0].getMessage() == "[FEED_WALKER] reader_only entries=1 picked=1"
    assert line_ok, "the reader_only line differs"
    d09._set(monkeypatch, FLAG, None)
    start = len(caplog.records)
    fw.select_hosts([_ro_row()])
    n = sum(1 for r in caplog.records[start:] if "reader_only" in r.getMessage())
    assert n == 0, "%d reader_only records with the switch unset" % n
    all_calls = hra._logger_calls()
    calls = [(f, c) for f, c in all_calls
             if isinstance(f, ast.Constant) and isinstance(f.value, str) and "reader_only" in f.value]
    n = len(calls)
    assert n == 1, "logger calls carrying reader_only: %d" % n
    fmt, call = calls[0]
    directives = set(re.findall(r"%.", fmt.value.replace("%%", "")))
    assert directives <= {"%s", "%d"}, "the format holds another directive"
    assert not call.keywords, "the reader_only call passes keywords"
    constant = all(isinstance(f, ast.Constant) and isinstance(f.value, str) for f, _ in all_calls)
    assert constant, "a logger call of the walker has a format that is not a constant"


def test_shops_2_r10_watch_pattern():
    cfg = json.loads((ROOT / "railway.feedwalker.json").read_text(encoding="utf-8"))
    pats = cfg["build"]["watchPatterns"]
    assert WATCH in pats, "pattern missing"
    kept = [p for p in pats if p in ORIGINAL_PATTERNS]
    assert kept == ORIGINAL_PATTERNS, "the original patterns changed order"


def test_shops_2_r11_non_strict_walk(monkeypatch, tmp_path):
    _common, fw = d09._mods()
    probe = (200, JSON_HEADERS, json.dumps({"product": {"variants": [{"price": "45.000", "price_currency": "AED"}]}}))
    routes = {RO_ORIGIN + "/products.json": d09._shop_page([d09._shop_product(0)]),
              RO_ORIGIN + "/products/": probe}
    rig, rep = _walk(monkeypatch, tmp_path, [_ro_row()], routes, strict=None)
    host = _ro_entry(rep)
    assert host["reason"] == "ok", "reason %s" % host["reason"]
    urls = rig.urls()
    n = sum(1 for u in urls if u.endswith("/meta.json"))
    assert n == 0, "%d /meta.json requests with strict unset" % n
    first = bool(urls) and urls[0] == PAGE_1
    assert first, "the first request is not page 1"
    probes = urls[1:]
    n = len(probes)
    assert 1 <= n <= fw.currency_probes(), "currency probes %d" % n
    per_handle = all(u.startswith(RO_ORIGIN + "/products/") and u.endswith(".json") for u in probes)
    assert per_handle, "a request after page 1 is not a per-handle probe"


# ---------------------------------------------------------------------------
# CONTROL rows (green at base and after the build)
# ---------------------------------------------------------------------------

def test_shops_2_c01_unset_selection_identical(monkeypatch):
    _common, fw = d09._mods()

    def _raise():
        raise AssertionError("reader_only_hosts was called with the switch off")

    monkeypatch.setattr(fw, "reader_only_hosts", _raise, raising=False)
    seed = d09._seed_rows()
    base = fw.select_hosts(seed)
    for value in d09.OFF_SPELLINGS:
        d09._set(monkeypatch, FLAG, value)
        got = fw.select_hosts(seed + [_ro_row()])
        hosts = [r["host"] for r, _ in got]
        picked = RO_HOST in hosts
        assert not picked, "spelling %r: the invented host was picked" % (value,)
        same = got == base
        assert same, "spelling %r: the selection changed" % (value,)
        n = len(hosts)
        assert n == 27, "spelling %r: %d hosts" % (value, n)
        digest = _sha("\n".join(hosts))
        assert digest == d09.FEED_HOSTS_SHA256, "spelling %r: the host list changed" % (value,)


def test_shops_2_c02_unset_run_bytes(monkeypatch, tmp_path, caplog):
    common, fw = d09._mods()
    d09._set(monkeypatch, FLAG, None)
    _side(monkeypatch, tmp_path, {RO_HOST: "AE"})
    caplog.set_level(logging.INFO)
    seed = d09._seed_rows()
    start = len(caplog.records)
    rig_a = d09.Rig(monkeypatch, common, merchants=seed + [_ro_row()])
    rep_a = Path(tmp_path) / "a.json"
    code = d09._run(fw, "true", monkeypatch, ["--report", str(rep_a)])
    assert code == 0, "run a did not return 0"
    logs_a = [r.getMessage() for r in caplog.records[start:] if r.name == LOGGER]
    start = len(caplog.records)
    rig_b = d09.Rig(monkeypatch, common, merchants=seed)
    rep_b = Path(tmp_path) / "b.json"
    code = d09._run(fw, "true", monkeypatch, ["--report", str(rep_b)])
    assert code == 0, "run b did not return 0"
    logs_b = [r.getMessage() for r in caplog.records[start:] if r.name == LOGGER]
    same_report = rep_a.read_bytes() == rep_b.read_bytes()
    assert same_report, "the two report files differ"
    urls_a, urls_b = rig_a.urls(), rig_b.urls()
    same_urls = urls_a == urls_b
    assert same_urls, "the fetched URL lists differ (%d / %d)" % (len(urls_a), len(urls_b))
    same_logs = logs_a == logs_b
    assert same_logs, "the walker's log lines differ (%d / %d)" % (len(logs_a), len(logs_b))
    n = sum(1 for u in urls_a if RO_HOST in u)
    assert n == 0, "%d URLs of the invented host were fetched" % n


def test_shops_2_c03_catalogue_rows_untouched():
    the_set = _the_set()
    gen = _gen_rows()
    rows = [r for r in gen if r["domain"] in the_set]
    n = len(rows)
    assert n == SET_COUNT, "set rows in the catalogue: %d" % n
    digest = _sha(_canon(rows))
    assert digest == SET_ROWS_SHA256, "the set's catalogue rows changed"
    marked = sum(1 for r in rows if r.get("mechanism") != "" or r.get("is_shopify") is not False)
    assert marked == 0, "%d set rows carry a mechanism or a Shopify marking" % marked
    live = [r["domain"] for r in gen if r.get("status") == "live"]
    n = len(live)
    assert n == LIVE_COUNT, "live rows: %d" % n
    digest = _sha("\n".join(live))
    assert digest == LIVE_SHA, "the live rows or their order changed"


def test_shops_2_c04_request_path_blind():
    app_hits = _names_scan(_py_files("app"))
    assert app_hits == [], "app files that name the side file or the switch: %s" % app_hits
    script_hits = _names_scan(_py_files("scripts"))
    allowed = set(script_hits) <= {"scripts/cron_feed_walker.py"}
    assert allowed, "scripts that name the side file or the switch: %s" % script_hits


def test_shops_2_c05_file_fails_closed(monkeypatch, tmp_path):
    _common, fw = d09._mods()
    rows = d09._seed_rows() + [_ro_row()]
    base = fw.select_hosts(rows)
    cases = (("missing", None),
             ("not_json", "{not json"),
             ("hosts_list", json.dumps({"hosts": [RO_HOST]})),
             ("three_letters", json.dumps({"hosts": {RO_HOST: "UAE"}})),
             ("lower_case", json.dumps({"hosts": {RO_HOST: "ae"}})),
             ("not_a_string", json.dumps({"hosts": {RO_HOST: 784}})))
    d09._set(monkeypatch, FLAG, "true")
    for label, raw in cases:
        path = Path(tmp_path) / ("side_%s.json" % label)
        if raw is not None:
            path.write_text(raw, encoding="ascii")
        monkeypatch.setattr(fw, "READER_ONLY_FILE", str(path), raising=False)
        got = fw.select_hosts(rows)
        picked = RO_HOST in [r["host"] for r, _ in got]
        assert not picked, "case %s: the invented host was picked" % label
        same = got == base
        assert same, "case %s: the selection differs from the switch-off one" % label


def test_shops_2_c06_descriptors_untouched():
    digest = hashlib.sha256(_blob_bytes(DESCRIPTORS)).hexdigest()
    assert digest == DESCRIPTORS_SHA, "data/search_descriptors.json changed"


def test_shops_2_c07_the_set():
    hosts = sorted(_the_set())
    n = len(hosts)
    assert n == SET_COUNT, "set size %d, want %d" % (n, SET_COUNT)
    digest = _sha("\n".join(hosts))
    assert digest == SET_SHA256, "the set's hosts changed"


def test_shops_2_c08_offers_never_served():
    s18 = importlib.import_module("tests.test_s81_s18_kb_first_serve")
    pid = s18._pid(s18.P0)
    refused = OFFER_PAIRS + MIXED_PAIRS
    offers = [s18._offer(pid, s18.PDP_A, s18.HOST_A, market=m, currency=c) for m, c in refused]
    out = s18._classify(s18._card(s18.P0, offers=offers))
    assert out["price"] is None, "an offer of an entry market or currency was served"
    assert out["price_state"] == "none", "price_state %s" % out["price_state"]
    n = len(out.get("candidates") or [])
    assert n == 0, "%d offers of an entry market or currency are candidates" % n
    bh = s18._offer(pid, s18.PDP_A, s18.HOST_A, amount=19.5, market="BH", currency="BHD")
    out = s18._classify(s18._card(s18.P0, offers=offers + [bh]))
    served = out["price"] is not None and out["price"]["amount"] == 19.5
    assert served, "the BH offer was not the one served"
    n = len(out.get("candidates") or [])
    assert n == 1, "candidates %d, want 1" % n
