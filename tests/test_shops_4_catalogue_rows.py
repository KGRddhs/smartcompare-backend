"""SHOPS-4 CATALOGUE-ROWS: three more catalogue rows entered as stored candidates (10 RED rows,
10 CONTROL rows).

The rows enter through ``data/bh_gcc_source_candidates_round4.json`` (three objects appended,
all in the WooCommerce form) and the generator; the generated file ``data/bh_gcc_sources.json``
carries them with the status "provider-test-candidate", which the seed stores as "candidate".
All three are of the gcc tier and none gets a line in ``data/shopify_reader_only.json``. No code
changes and no switch is added. Two more rows of the same research table are not in this unit.

Rows (RED: fail at base on an AssertionError only; CONTROL: green at base and after the
build, each with a named mutation that turns it red):
  R01  the three candidate objects stand once each in the round-4 file, at indexes 28 to 30,
       value for value and in the file's key order, and in no other candidate file;
  R02  the generated file holds 393 rows; each new row is frozen value for value, at its
       frozen index, its keys in the generator's order (data);
  R03  the generator's consolidation emits each row and the merge with the prior file
       keeps it a provider-test-candidate;
  R04  the seed builds each row as a stored candidate with one catalogue entry and the
       WooCommerce platform pair;
  R05  the seed's dry-run counts: 435 rows, 308 live, 115 candidate, 12 blocked,
       1 collision, 436 entries;
  R06  the seed plan inserts exactly the three new hosts, as candidates, and its updates
       write only seed-owned columns (and the platform pair);
  R07  the robots probe plan of each row: the bare origin, the sample path and the Store
       API endpoint, the robots file on the same origin, no other origin;
  R08  the promotion waits for the terms verdict (no fetch before it), a passing gate set
       turns the row live with no platform write, and the extractor is handed the row
       currency;
  R09  a promoted copy of each row is selected by the feed reader and walked only on its
       own origin's Store API path (D09 rig, invented product in the row currency);
  R10  the BH-locale known-domain set grows by exactly the three hosts;
  C01  the live catalogue selection is unchanged (275 rows, digest) and holds no new
       host; with the flag off it is empty;
  C02  the stored-registry decode keeps candidates out of selection and lookup; its
       selection equals the code registry's live domains minus denied ones;
  C03  the search descriptors are unchanged and name no new host and no host not in this
       unit, and no new row carries a search key;
  C04  the catalogue rules hold for the whole file and the new rows; the hosts not in this
       unit have no candidate object, no catalogue row and no side entry;
  C05  the feed reader's host list over the D09 seed is unchanged (25 hosts; 58 with the
       reader-only switch on);
  C06  a stored candidate is never fetched (both per-URL gates answer "not_live" on each
       row's Store API path);
  C07  no side line: the reader-only side file is byte for byte unchanged and names no new
       host, and a promoted copy of each row is picked only as a WooCommerce row, with the
       reader-only switch on or off;
  C08  the stored-offer serve refuses the three rows' markets and currencies, and the
       stored-price step answers "market" for each of them, and for a Bahrain-market offer
       at each of the three shops, before it reads anything else of the offer;
  C09  in the generated file no row other than the three new ones changes by one byte,
       the live rows keep their order, each new host stands at most once, and the file
       is the generator's own dump (the three rows' presence and placement are R02's).
       Green at base: the base file is the generator's dump and holds none of the three
       hosts, so the rest is the whole base file (sha256 = BASE_CATALOGUE_SHA);
  C10  the other candidate data is unchanged: the four candidate files are the only
       ones, the 28 older round-4 objects and the three other rounds keep their
       canonical digests, and the round-4 file has LF line ends and one final newline.

Rules of this file. Each test is one call of its ``_check_*`` helper, which holds every
assertion, so a mutated input (a tmp copy of a file, a changed row) can be handed to the
same helper. Hermetic: each test first removes every ENABLE_* variable and every knob (the
HR-a belt, ``_belt``); every global, memo and environment name goes through monkeypatch;
tmp copies are written to tmp_path; the feed reader runs on the D09 rig (fake fetch, SSRF
validator, sleep, clock and in-memory client); the robots gates run on a fake fetch. No test
reads the clock or the network. The module imports the standard library only: the
repository's modules and the two precedent test modules (the HR-a rows, the D09 rig) are
imported inside the checks. The shop hosts appear as data only; no fixture copies a shop
page and every product is invented. A failure message names a host, a field or a count,
never a whole row. Byte-level reads of repository files go through ``_blob_bytes`` (CRLF
folded to LF only on a Windows checkout).
"""
import asyncio
import copy
import hashlib
import importlib
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
CATALOGUE_PATH = DATA / "bh_gcc_sources.json"
DESCRIPTORS_PATH = DATA / "search_descriptors.json"
SIDE_PATH = DATA / "shopify_reader_only.json"
ROUND4_PATH = DATA / "bh_gcc_source_candidates_round4.json"
CANDIDATE_GLOB = "bh_gcc_source_candidates*.json"
CANDIDATE_FILE_NAMES = (
    "bh_gcc_source_candidates.json",
    "bh_gcc_source_candidates_round2.json",
    "bh_gcc_source_candidates_round3.json",
    "bh_gcc_source_candidates_round4.json",
)
CATALOG_FLAG = "ENABLE_BH_GCC_CATALOG_SOURCES"
RO_FLAG = "ENABLE_FEED_WALKER_SHOPIFY_READER_ONLY"

#: The three new hosts, in the order of their round-4 objects (indexes 28 to 30).
NEW_HOSTS = ("amadaperfumes.net", "kiswahperfumes.com", "nafaies.qa")
#: not in this unit
NOT_IN_UNIT = ("opf.sa", "bokhorstore.com")
_WOO_ADAPTER = "fetch_woocommerce_store_api_price (mechanism=json_api, woo_store)"
_SAMPLES = {
    "amadaperfumes.net": "https://amadaperfumes.net/product/zaharoff-accord/",
    "kiswahperfumes.com": "https://kiswahperfumes.com/product/oud-al-hayl/",
    "nafaies.qa": "https://nafaies.qa/product/%d8%b9%d8%b7%d8%b1-%d8%a5%d8%ae%d8%aa%d9%8a%d8%a7%d8%b1%d9%83-100-%d9%85%d9%84/",
}
_COUNTRY = {"amadaperfumes.net": "QA", "kiswahperfumes.com": "UAE", "nafaies.qa": "QA"}
_CURRENCY = {"amadaperfumes.net": "QAR", "kiswahperfumes.com": "AED", "nafaies.qa": "QAR"}
#: The key order of a round-4 object (SHOPS-1's nine keys).
CANDIDATE_KEY_ORDER = ["domain", "country", "currency", "categories", "platform", "mechanism",
                       "integration_adapter", "sample_pdp_url", "priority_rank"]
FROZEN_CANDIDATES = {
    h: {"domain": h, "country": _COUNTRY[h], "currency": _CURRENCY[h], "categories": ["fragrances"],
        "platform": "WooCommerce", "mechanism": "json_api", "integration_adapter": _WOO_ADAPTER,
        "sample_pdp_url": _SAMPLES[h], "priority_rank": 901}
    for h in NEW_HOSTS
}
FROZEN_R4_INDEX = {h: 28 + i for i, h in enumerate(NEW_HOSTS)}
FROZEN_ROWS = {
    h: {"domain": h, "tier": "gcc", "weight": 1.5, "categories": ["fragrances"],
        "mechanism": "woo_store_json", "is_shopify": False, "is_algolia": False, "is_render_only": False,
        "currency": _CURRENCY[h], "country": _COUNTRY[h], "genuine_method": "woo_store_api",
        "sample_url": _SAMPLES[h], "priority_rank": 901, "status": "provider-test-candidate"}
    for h in NEW_HOSTS
}
#: The key order of a generated row (``scripts/build_source_registry_data.py:399-416``).
ROW_KEY_ORDER = ["domain", "tier", "weight", "categories", "mechanism", "is_shopify", "is_algolia",
                 "is_render_only", "currency", "country", "genuine_method", "sample_url", "priority_rank",
                 "status"]
FROZEN_INDEX = {"amadaperfumes.net": 376, "kiswahperfumes.com": 383, "nafaies.qa": 388}
CATALOGUE_ROWS = 393
WOO_PATH = "/wp-json/wc/store/products"
MAIN_LIVE_COUNT = 275
MAIN_LIVE_SHA = "dca781938ac802d308d99ee366fd8d82d5a0b6e31efa3f7e1d6c05f8eb1bba03"
DESCRIPTORS_SHA = "cec5f6f97c483ad8efa2c133c49567e1d4d99cbe65035286c155ba439d32e528"
#: sha256 of the rows other than this file's three (390 rows since SHOPS-7; the generator's dump).
BASE_CATALOGUE_SHA = "e097237001fc324366b7feddd5e1009a2bda6cad752e83122e507bec369ab84a"
BASE_CATALOGUE_ROWS = 390
SEED_COUNTS = {"rows": 435, "live": 308, "candidate": 115, "blocked": 12, "collisions": 1, "entries": 436}
#: sha256 of the reader-only side file's bytes (41 entries since SHOPS-7; LF line ends).
SIDE_SHA = "3be30864cd7d9ef7c8d0d89e6bf77a4c554b1cf91ba0a8d682ad79468e11d2ab"
ROUND4_OLD_COUNT = 28
#: sha256 of the 28 older round-4 objects at base 798835a1 (canonical JSON, one per line).
ROUND4_OLD_SHA = "61b80fe2715a68d980d94017dd546d0267e8c24595ccd331105c719b43021239"
OTHER_ROUNDS_SHA = {
    "bh_gcc_source_candidates.json": "02b0e1063af51365fdcafdc8473f39a51bcf82c6c1c8eaba277ece25bfb7c0da",
    "bh_gcc_source_candidates_round2.json": "4c3eabfc07212f8ddb1c120c9a5ee20141a4b1c4da0a0d5038c3f6cec65e8786",
    "bh_gcc_source_candidates_round3.json": "e1f2e1261f32b53905f11fd5157f50c01274904c83a1af83863c1cad836af0d4",
}
ALLOW_BODY = "User-agent: *\nAllow: /\n"


# ---------------------------------------------------------------------------
# the precedent modules (imported when a check needs them) and the belt
# ---------------------------------------------------------------------------

def _hra():
    """The HR-a reader rows module (its environment belt)."""
    return importlib.import_module("tests.test_hra_reader_shop_rows")


def _d09():
    """The D09 rig module (fake fetch, clock, client and seed)."""
    return importlib.import_module("tests.test_s81_d09_feed_walker")


def _belt(monkeypatch):
    """The HR-a belt: every ENABLE_* variable and every knob removed first."""
    _hra()._clean_env(monkeypatch)


# ---------------------------------------------------------------------------
# inputs (pure; a mutant replaces one of them)
# ---------------------------------------------------------------------------

def _read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _write_json(path, obj):
    Path(path).write_text(json.dumps(obj, indent=1), encoding="utf-8")
    return Path(path)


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


def _catalogue_rows(path=None):
    return _read_json(CATALOGUE_PATH if path is None else path)


def _candidate_files(data_dir=None):
    """Every candidate file of the data folder (the four rounds today)."""
    return sorted(Path(DATA if data_dir is None else data_dir).glob(CANDIDATE_GLOB))


def _candidate_objects(path):
    """The objects of one candidate file (the generator's own reading: a list, or
    the first value of a dict)."""
    data = _read_json(path)
    if not isinstance(data, list):
        data = list(data.values())[0] if isinstance(data, dict) else []
    return [o for o in data if isinstance(o, dict)]


def _norm(domain):
    return str(domain or "").strip().lower().removeprefix("www.")


def _without_new_rows(rows):
    return [r for r in rows if not (isinstance(r, dict) and r.get("domain") in NEW_HOSTS)]


def _sha(text):
    return hashlib.sha256(text.encode("ascii")).hexdigest()


def _canon(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _seed_rows(path=None):
    """The seed rows the real seed builds from the literals and the catalogue."""
    import app.services.source_router as sr
    from app.services import merchant_registry as mr

    return mr.build_seed_rows(list(sr._LITERAL_ROWS), _catalogue_rows(path), _d09().NOW)


def _seed_row(rows, host):
    mine = [r for r in rows if r.get("host") == host]
    assert len(mine) == 1, "no seed row for %s (got %d)" % (host, len(mine))
    return mine[0]


def _frozen_seed_row(host, row=None):
    """The seed row the real seed builds from the frozen catalogue row of ``host`` alone."""
    from app.services import merchant_registry as mr

    built = mr.build_seed_rows([], [copy.deepcopy(FROZEN_ROWS[host] if row is None else row)], _d09().NOW)
    assert len(built) == 1, "seed rows for %s: %d" % (host, len(built))
    return built[0]


def _point_catalogue(monkeypatch, path):
    """The router's catalogue path is ``path``; the locale-domain memo is cleared."""
    import app.services.source_router as sr
    from app.services import structured_comparison_service as scs

    monkeypatch.setattr(sr, "_CATALOG_DATA_PATH", Path(path))
    monkeypatch.setattr(scs, "_BH_LOCALE_KNOWN_DOMAINS", None)
    return sr


def _stored_live(seed_row):
    """A stored copy of a seed row after the relay's terms row and a promotion."""
    row = copy.deepcopy(seed_row)
    row["status"] = "live"
    row["tos"] = {"verdict": "allowed"}
    row["robots"] = _d09()._robots("https://" + row["host"])
    return row


def _invented_woo_product(host):
    """An invented Store API product on ``host`` priced in the row currency."""
    minor = 3 if _CURRENCY[host] in ("KWD", "BHD", "OMR") else 2
    return _d09()._woo_product(permalink="https://" + host + "/product/invented-item/",
                               prices={"currency_code": _CURRENCY[host], "currency_minor_unit": minor})


# ---------------------------------------------------------------------------
# the checks (every assertion of a row lives here)
# ---------------------------------------------------------------------------

def _check_r01(round4_path, other_paths):
    objs = _candidate_objects(round4_path)
    for host in NEW_HOSTS:
        idx = [i for i, o in enumerate(objs) if _norm(o.get("domain")) == host]
        assert len(idx) == 1, "round4 holds %d objects for %s" % (len(idx), host)
        obj, want = objs[idx[0]], FROZEN_CANDIDATES[host]
        moved = sorted(k for k in set(obj) | set(want) if obj.get(k, KeyError) != want.get(k, KeyError))
        assert obj == want, "candidate %s moved in keys %r" % (host, moved)
        assert list(obj) == CANDIDATE_KEY_ORDER, "candidate %s key order moved" % host
        assert idx[0] == FROZEN_R4_INDEX[host], "candidate %s at round-4 index %d" % (host, idx[0])
    for path in other_paths:
        hits = sorted({_norm(o.get("domain")) for o in _candidate_objects(path)} & set(NEW_HOSTS))
        assert hits == [], "%s holds new hosts %r" % (Path(path).name, hits)


def _check_r02(path):
    rows = _catalogue_rows(path)
    assert len(rows) == CATALOGUE_ROWS, "catalogue rows: %d" % len(rows)
    for host in NEW_HOSTS:
        idx = [i for i, r in enumerate(rows) if isinstance(r, dict) and r.get("domain") == host]
        assert len(idx) == 1, "generated rows for %s: %d" % (host, len(idx))
        row = rows[idx[0]]
        want = FROZEN_ROWS[host]
        moved = sorted(k for k in set(row) | set(want) if row.get(k, KeyError) != want.get(k, KeyError))
        assert row == want, "generated row %s moved in keys %r" % (host, moved)
        assert idx[0] == FROZEN_INDEX[host], "row %s at index %d" % (host, idx[0])
        assert list(row) == ROW_KEY_ORDER, "row %s key order moved" % host


def _check_r03(path):
    build = importlib.import_module("scripts.build_source_registry_data")
    built = {r["domain"]: r for r in build.consolidate()}
    for host in NEW_HOSTS:
        assert host in built, "host not emitted: %s" % host
        row, want = built[host], FROZEN_ROWS[host]
        moved = sorted(k for k in set(row) | set(want) if row.get(k, KeyError) != want.get(k, KeyError))
        assert row == want, "emitted row %s moved in keys %r" % (host, moved)
    prior = {r["domain"]: r for r in _catalogue_rows(path)}
    merged = {r["domain"]: r for r in build._merge_prior_verdicts(build.consolidate(), prior)}
    for host in NEW_HOSTS:
        assert host in merged, "host dropped by the merge: %s" % host
        assert merged[host]["status"] == "provider-test-candidate", "merged %s status %r" % (
            host, merged[host]["status"])


def _check_r04(rows):
    from app.services import kb_service as kb

    for host in NEW_HOSTS:
        row = _seed_row(rows, host)
        got = (row["status"], row["country"], row["currency_hint"], row["adapter"])
        want = ("candidate", _COUNTRY[host], _CURRENCY[host], "woo_store_api")
        assert got == want, (host, got)
        pair = (row["platform"], row["platform_confidence"])
        assert pair == ("woocommerce", "mechanism"), (host, pair)
        assert row["robots"] == {} and row["tos"] == {}, "%s robots or tos not empty" % host
        assert row["deny"] is False, "%s deny %r" % (host, row["deny"])
        assert len(row["registry"]) == 1, "%s entries: %d" % (host, len(row["registry"]))
        e = row["registry"][0]
        got = (e.get("origin"), e.get("order"), e.get("domain"), e.get("mechanism"), e.get("status"))
        want = ("catalog", 1000 + FROZEN_INDEX[host], host, FROZEN_ROWS[host]["mechanism"], "provider-test-candidate")
        assert got == want, (host, got)
        assert kb._registry_ok(row["registry"], host), host


def _check_r05(rows, catalogue_path=None):
    import app.services.source_router as sr
    from app.services import merchant_registry as mr

    got = mr.seed_counts(rows, list(sr._LITERAL_ROWS), _catalogue_rows(catalogue_path))
    assert got == SEED_COUNTS, "seed counts %r" % (got,)


def _check_r06(rows):
    from app.services import merchant_registry as mr

    existing = {r["host"]: copy.deepcopy(r) for r in rows if r["host"] not in NEW_HOSTS}
    inserts, updates = mr.plan_seed(rows, existing)
    hosts = sorted(r["host"] for r in inserts)
    assert set(hosts) == set(NEW_HOSTS) and len(hosts) == len(NEW_HOSTS), "inserts: %d %r" % (len(hosts), hosts)
    for r in inserts:
        assert r["status"] == "candidate", "insert %s status %r" % (r["host"], r["status"])
    allowed = set(mr.SEED_OWNED_COLUMNS) | {"platform", "platform_confidence"}
    for host, payload in updates:
        extra = sorted(set(payload) - allowed)
        assert extra == [], "update %s writes %r" % (host, extra)
        assert not {"status", "tos", "robots"} & set(payload), host


def _check_r07(rows):
    from app.services import robots_registry as rr

    for host in NEW_HOSTS:
        plan = rr.probe_plan(_seed_row(rows, host))
        origin = "https://" + host
        assert plan.mechanism == FROZEN_ROWS[host]["mechanism"], (host, plan.mechanism)
        assert (plan.origin, plan.robots_url) == (origin, origin + "/robots.txt"), (host, plan.origin)
        want = [origin + "/", _SAMPLES[host], origin + WOO_PATH]
        assert plan.probe_urls == want, (host, "probe_urls", plan.probe_urls)
        assert plan.sample_url == _SAMPLES[host], (host, "sample_url")
        assert plan.other_origins == [], (host, plan.other_origins)


def _check_r08(rows):
    from app.services import robots_registry as rr

    d09 = _d09()
    for host in NEW_HOSTS:
        row = _seed_row(rows, host)
        plan = rr.probe_plan(row)
        verdict = rr.decide_robots(200, {}, ALLOW_BODY, plan.probe_urls)
        assert verdict.state == "allow", (host, verdict.state)
        fetched, slept = [], []

        async def fetch(url, headers=None, timeout=None, allow_redirects=None):
            fetched.append(url)
            return 200, {}, ""

        async def validate(url):
            return "ok"

        async def sleep(seconds):
            slept.append(seconds)

        # (a) no terms verdict: the gates stop before any fetch, the row stays a candidate
        assert row["tos"] == {}, "%s holds a terms verdict" % host
        gates = asyncio.run(rr._promotion_gates(row, plan, verdict, "", fetch, validate, rr.Politeness(sleep)))
        assert gates["tos"] is False, (host, gates["tos"])
        assert fetched == [], "%s: the promotion fetched %d URLs before the terms verdict" % (host, len(fetched))
        payload = rr.next_row_update(row, verdict, d09.NOW, gates)
        assert payload is not None, host
        assert "status" not in payload, (host, payload.get("status"))
        assert payload["health"]["promotion"]["failing_gate"] == "tos", host
        # (b) the terms verdict and passing gates: the row turns live, no platform write
        allowed = dict(copy.deepcopy(row), tos={"verdict": "allowed"})
        passing = {"tos": True, "pdp": True, "platform": "woocommerce"}
        payload = rr.next_row_update(allowed, verdict, d09.NOW, passing)
        assert payload is not None and payload.get("status") == "live", (host, (payload or {}).get("status"))
        assert "platform" not in payload, (host, "platform", payload.get("platform"))
        # (c) the currency the PDP extractor is handed
        assert rr._row_currency(row) == _CURRENCY[host], (host, rr._row_currency(row))


def _check_r09(monkeypatch, tmp_path, rows):
    d09 = _d09()
    common, fw = d09._mods()
    for n, host in enumerate(NEW_HOSTS):
        stored = _stored_live(_seed_row(rows, host))
        picked = d09._attr(fw, "select_hosts")([stored])
        assert [r["host"] for r, _ in picked] == [host], "%s not selected" % host
        assert picked[0][1].get("mechanism") == "woo_store_json", (host, picked[0][1].get("mechanism"))
        origin = "https://" + host
        routes = {origin + "/wp-json": d09._woo_page([_invented_woo_product(host)])}
        rig = d09.Rig(monkeypatch, common, merchants=[stored], routes=routes)
        rep = Path(tmp_path) / ("shops_4_r09_%d.json" % n)
        assert d09._run(fw, "true", monkeypatch, ["--report", str(rep)]) == 0
        h = d09._host_report(rep, host)
        assert h["reason"] == "ok", (host, h["reason"])
        urls = rig.urls()
        assert urls, "%s: no request" % host
        off = [u for u in urls if not u.startswith(origin + WOO_PATH)]
        assert off == [], "%s: %d requests off the Store API path" % (host, len(off))


def _known_set(monkeypatch, path):
    import app.services.source_router as sr
    from app.services import structured_comparison_service as scs

    _point_catalogue(monkeypatch, path)
    monkeypatch.setattr(sr, "SOURCE_REGISTRY", list(sr._LITERAL_ROWS))
    got = scs._bh_locale_known_retail_domains()
    monkeypatch.setattr(scs, "_BH_LOCALE_KNOWN_DOMAINS", None)
    return set(got)


def _check_r10(monkeypatch, tmp_path, path):
    full = _known_set(monkeypatch, path)
    stripped = _write_json(Path(tmp_path) / "without_new_rows.json", _without_new_rows(_catalogue_rows(path)))
    less = _known_set(monkeypatch, stripped)
    delta = full - less
    assert delta == set(NEW_HOSTS), "known-set delta: %d hosts %r" % (len(delta), sorted(delta))
    assert less <= full


def _check_c01(monkeypatch, path):
    sr = _point_catalogue(monkeypatch, path)
    monkeypatch.setenv(CATALOG_FLAG, "true")
    domains = [s.domain for s in sr._load_catalog_rows()]
    assert len(domains) == MAIN_LIVE_COUNT, "live catalogue rows: %d" % len(domains)
    hits = sorted(set(domains) & set(NEW_HOSTS))
    assert hits == [], "new hosts in the live selection: %r" % hits
    assert _sha("\n".join(domains)) == MAIN_LIVE_SHA, "the live selection moved"
    monkeypatch.delenv(CATALOG_FLAG, raising=False)
    assert sr._load_catalog_rows() == [], "catalogue rows load with the flag off"


def _check_c02(monkeypatch, rows):
    import app.services.source_router as sr
    from app.services import deny_hosts
    from app.services import merchant_registry as mr

    d = mr._decode(rows, True)
    for part in ("selection", "lookup"):
        hits = sorted({s.domain for s in d[part]} & set(NEW_HOSTS))
        assert hits == [], "new hosts in the decode %s: %r" % (part, hits)
    left = {s.domain for s in d["selection"]}
    _point_catalogue(monkeypatch, CATALOGUE_PATH)
    monkeypatch.setenv(CATALOG_FLAG, "true")
    right = {s.domain for s in list(sr._LITERAL_ROWS) + sr._load_catalog_rows()}
    right = {x for x in right if not deny_hosts.is_denied_host(x)}
    assert left == right, "decode selection differs: only stored %r, only code %r" % (
        sorted(left - right), sorted(right - left))


def _check_c03(descriptors_path, catalogue_path):
    raw = _blob_bytes(descriptors_path)
    assert hashlib.sha256(raw).hexdigest() == DESCRIPTORS_SHA, "the descriptor overlay moved"
    keys = json.loads(raw.decode("utf-8"))["hosts"]
    hits = sorted(k for k in keys for h in NEW_HOSTS + NOT_IN_UNIT if k == h or k.endswith("." + h))
    assert hits == [], "descriptor keys on new hosts or hosts not in this unit: %r" % hits
    with_search = sorted(r["domain"] for r in _catalogue_rows(catalogue_path)
                         if isinstance(r, dict) and r.get("domain") in NEW_HOSTS and "search" in r)
    assert with_search == [], "new rows with a search key: %r" % with_search


def _check_c04(catalogue_path, candidate_paths, side_path):
    import app.services.source_router as sr

    rows = [r for r in _catalogue_rows(catalogue_path) if isinstance(r, dict)]
    domains = [str(r.get("domain") or "") for r in rows]
    www = [d for d in domains if d.startswith("www.")]
    assert www == [], "www domains: %r" % www
    bad = [d for d in domains if "/" in d or ":" in d or d != d.lower()]
    assert bad == [], "malformed domains: %r" % bad
    stripped = [d.removeprefix("www.") for d in domains]
    assert len(set(stripped)) == len(stripped), "duplicate domains: %d" % (len(stripped) - len(set(stripped)))
    literals = {s.domain.replace("www.", "").lower() for s in sr._LITERAL_ROWS}
    for row in rows:
        host = row.get("domain")
        if host not in NEW_HOSTS:
            continue
        assert not any(host == ld or host.endswith("." + ld) for ld in literals), "%s under a literal" % host
        assert row.get("tier") in ("bahrain", "gcc"), (host, "tier")
        assert row.get("status") != "live", (host, "status")
        extra = sorted({"measured", "note", "search"} & set(row))
        assert extra == [], (host, extra)
        sample = str(row.get("sample_url") or "")
        s_host = urlsplit(sample).hostname or ""
        assert sample.startswith("https://") and (s_host == host or s_host.endswith("." + host)), (host, "sample_url")
        assert row.get("categories") == ["fragrances"], (host, "categories")
        assert row.get("mechanism") == FROZEN_ROWS[host]["mechanism"], (host, "mechanism")
        assert row.get("is_shopify") is False, (host, "is_shopify")
    absent = sorted(set(stripped) & set(NOT_IN_UNIT))
    assert absent == [], "rows for hosts not in this unit: %r" % absent
    for path in candidate_paths:
        held = sorted({_norm(o.get("domain")) for o in _candidate_objects(path)} & set(NOT_IN_UNIT))
        assert held == [], "%s holds hosts not in this unit %r" % (Path(path).name, held)
    side = json.loads(_blob_bytes(side_path).decode("utf-8")).get("hosts") or {}
    held = sorted({_norm(h) for h in side} & set(NOT_IN_UNIT))
    assert held == [], "side entries for hosts not in this unit: %r" % held


def _check_c05(monkeypatch, rows):
    d09 = _d09()
    _common, fw = d09._mods()
    for state in (None, "true"):  # the reader-only switch is on for the reader job
        if state is None:
            monkeypatch.delenv(RO_FLAG, raising=False)
        else:
            monkeypatch.setenv(RO_FLAG, state)
        picked = d09._attr(fw, "select_hosts")(rows)
        hosts = [r["host"] for r, _ in picked]
        hits = sorted(set(hosts) & set(NEW_HOSTS))
        assert hits == [], (state, "new hosts in the feed list: %r" % hits)
        # off: the 25 feed hosts; on: the same 25 plus the 33 older side-file views
        assert len(hosts) == {None: 25, "true": 58}[state], (state, "feed hosts: %d" % len(hosts))
        if state is None:
            assert _sha("\n".join(hosts)) == d09.FEED_HOSTS_SHA256, (state, "the feed host list moved")
    monkeypatch.delenv(RO_FLAG, raising=False)


def _check_c06(frozen_rows):
    from app.services import live_robots

    d09 = _d09()
    common, _fw = d09._mods()
    for host, row in frozen_rows.items():
        stored = copy.deepcopy(_frozen_seed_row(host, row))
        assert stored["status"] == "candidate", (host, "status", stored["status"])
        stored["tos"] = {"verdict": "allowed"}
        stored["robots"] = d09._robots("https://" + host)
        url = "https://" + host + WOO_PATH
        got = common.url_gate(stored, url, d09.NOW, require_tos=True)
        assert got == "not_live", (host, "url_gate", got)
        got = live_robots.url_verdict(url, stored, d09.NOW)
        assert got == "not_live", (host, "url_verdict", got)


def _check_c07(monkeypatch, side_path, frozen_rows):
    raw = _blob_bytes(side_path)
    assert hashlib.sha256(raw).hexdigest() == SIDE_SHA, "the reader-only side file moved"
    side = json.loads(raw.decode("utf-8")).get("hosts") or {}
    named = sorted({_norm(h) for h in side} & set(NEW_HOSTS))
    assert named == [], "side entries for new hosts: %r" % named
    d09 = _d09()
    _common, fw = d09._mods()
    for host, row in frozen_rows.items():
        promoted = _stored_live(_frozen_seed_row(host, row))
        for value in (None, "true"):
            d09._set(monkeypatch, RO_FLAG, value)
            picked = fw.select_hosts([promoted])
            assert len(picked) == 1, "%s: picked %d times (switch %r)" % (host, len(picked), value)
            got = (picked[0][1].get("mechanism"), picked[0][1].get("origin"))
            assert got == ("woo_store_json", "catalog"), (host, value, got)
    d09._set(monkeypatch, RO_FLAG, None)


def _check_c08(monkeypatch, frozen_rows):
    # tests/conftest.py runs tests/_env_safety.py's neutralize_credentials at import, which
    # sets OPENAI_API_KEY for the whole run. Only when the name is absent is it recorded as
    # absent here (set empty, removed at once), so the placeholder default the S18 module sets
    # on first import (its line 71, os.environ.setdefault) is removed again after this row.
    # No value is written here.
    if "OPENAI_API_KEY" not in os.environ:
        monkeypatch.setenv("OPENAI_API_KEY", "")
        monkeypatch.delenv("OPENAI_API_KEY")
    s18 = importlib.import_module("tests.test_s81_s18_kb_first_serve")
    pid = s18._pid(s18.P0)

    def offer(host, market, currency):
        return s18._offer(pid, "https://" + host + "/product/invented-item/", host,
                          market=market, currency=currency)

    refused = [(h, _COUNTRY[h], _CURRENCY[h]) for h in NEW_HOSTS]
    for host, market, currency in refused:
        out = s18._classify(s18._card(s18.P0, offers=[offer(host, market, currency)]))
        assert out["price"] is None, (host, market, "price")
        assert out["price_state"] == "none", (host, market, "price_state", out["price_state"])
        assert out["candidates"] == [], (host, market, "candidates", len(out["candidates"]))
    # the stored-price step: its market check answers before it reads anything else of the offer
    from app.services import deny_hosts as dh
    from app.services import price_service as ps
    from app.services import stored_price_fallback as spf

    d09 = _d09()

    def full(host, market, currency):  # every field the step reads, so a dropped check meets an assertion
        return {"id": "invented-offer", "variant_id": "invented-variant", "host": host,
                "url": "https://" + host + "/product/invented-item/", "market": market, "currency": currency,
                "rung": "platform_api", "in_stock": True, "lvs": "unknown", "amount": 10.0, "seen": d09.NOW}

    for host, market, currency in refused:
        shop = _frozen_seed_row(host, frozen_rows[host])
        got = spf._offer_reason(ps, dh, full(host, market, currency), shop, {"now": d09.NOW}, True)
        assert got == "market", (host, market, "stored-price step", got)
    for host in NEW_HOSTS:  # a Bahrain-market offer at a shop whose own country is not Bahrain
        shop = _frozen_seed_row(host, frozen_rows[host])
        got = spf._offer_reason(ps, dh, full(host, "BH", "BHD"), shop, {"now": d09.NOW}, True)
        assert got == "market", (host, "BH at a non-BH shop", got)


def _check_c09(path):
    raw = _blob_bytes(path)
    rows = json.loads(raw.decode("utf-8"))
    assert json.dumps(rows, indent=1, ensure_ascii=False).encode("utf-8") == raw, (
        "the catalogue is not the generator's dump")
    for host in NEW_HOSTS:
        n = sum(1 for r in rows if isinstance(r, dict) and r.get("domain") == host)
        assert n <= 1, "catalogue rows for %s: %d" % (host, n)
    live = [r.get("domain") for r in rows if isinstance(r, dict) and r.get("status") == "live"]
    assert len(live) == MAIN_LIVE_COUNT, "live rows: %d" % len(live)
    assert _sha("\n".join(live)) == MAIN_LIVE_SHA, "the live rows or their order moved"
    rest = _without_new_rows(rows)
    assert len(rows) - len(rest) <= len(NEW_HOSTS), "new rows: %d" % (len(rows) - len(rest))
    assert len(rest) == BASE_CATALOGUE_ROWS, "rows other than the new ones: %d" % len(rest)
    dumped = json.dumps(rest, indent=1, ensure_ascii=False).encode("utf-8")
    assert hashlib.sha256(dumped).hexdigest() == BASE_CATALOGUE_SHA, "an existing catalogue row moved"


def _check_c10(data_dir):
    names = sorted(p.name for p in _candidate_files(data_dir))
    assert names == sorted(CANDIDATE_FILE_NAMES), "candidate files: %r" % names
    raw = _blob_bytes(Path(data_dir) / ROUND4_PATH.name)
    assert b"\r" not in raw, "round 4 holds a CR"
    assert raw.endswith(b"\n") and not raw.endswith(b"\n\n"), "round 4 does not end with one newline"
    objs = json.loads(raw.decode("utf-8"))
    assert isinstance(objs, list) and len(objs) >= ROUND4_OLD_COUNT, "round 4 objects: %d" % len(objs)
    old = objs[:ROUND4_OLD_COUNT]
    assert _sha("\n".join(_canon(o) for o in old)) == ROUND4_OLD_SHA, "an older round-4 object moved"
    for name, want in sorted(OTHER_ROUNDS_SHA.items()):
        got = _sha(_canon(_read_json(Path(data_dir) / name)))
        assert got == want, "%s moved" % name


# ---------------------------------------------------------------------------
# the rows
# ---------------------------------------------------------------------------

def test_shops_4_r01_candidate_objects_in_round4(monkeypatch):
    _belt(monkeypatch)
    _check_r01(ROUND4_PATH, [p for p in _candidate_files() if p.name != ROUND4_PATH.name])


def test_shops_4_r02_generated_rows_frozen(monkeypatch):
    _belt(monkeypatch)
    _check_r02(CATALOGUE_PATH)


def test_shops_4_r03_rebuild_emits_the_rows(monkeypatch):
    _belt(monkeypatch)
    _check_r03(CATALOGUE_PATH)


def test_shops_4_r04_seed_rows_are_candidates(monkeypatch):
    _belt(monkeypatch)
    _check_r04(_seed_rows())


def test_shops_4_r05_seed_counts(monkeypatch):
    _belt(monkeypatch)
    _check_r05(_seed_rows())


def test_shops_4_r06_seed_plan_inserts_only_new_hosts(monkeypatch):
    _belt(monkeypatch)
    _check_r06(_seed_rows())


def test_shops_4_r07_probe_plans(monkeypatch):
    _belt(monkeypatch)
    _check_r07(_seed_rows())


def test_shops_4_r08_promotion_waits_for_terms(monkeypatch):
    _belt(monkeypatch)
    _check_r08(_seed_rows())


def test_shops_4_r09_promoted_row_walked_on_its_origin(monkeypatch, tmp_path):
    _belt(monkeypatch)
    _check_r09(monkeypatch, tmp_path, _seed_rows())


def test_shops_4_r10_bh_locale_known_set_delta(monkeypatch, tmp_path):
    _belt(monkeypatch)
    _check_r10(monkeypatch, tmp_path, CATALOGUE_PATH)


def test_shops_4_c01_live_selection_unchanged(monkeypatch):
    _belt(monkeypatch)
    _check_c01(monkeypatch, CATALOGUE_PATH)


def test_shops_4_c02_stored_decode_skips_candidates(monkeypatch):
    _belt(monkeypatch)
    _check_c02(monkeypatch, _seed_rows())


def test_shops_4_c03_no_descriptor_for_new_hosts(monkeypatch):
    _belt(monkeypatch)
    _check_c03(DESCRIPTORS_PATH, CATALOGUE_PATH)


def test_shops_4_c04_catalogue_rules_hold(monkeypatch):
    _belt(monkeypatch)
    _check_c04(CATALOGUE_PATH, _candidate_files(), SIDE_PATH)


def test_shops_4_c05_feed_hosts_unchanged(monkeypatch):
    _belt(monkeypatch)
    _check_c05(monkeypatch, _d09()._seed_rows())


def test_shops_4_c06_candidate_never_fetched(monkeypatch):
    _belt(monkeypatch)
    _check_c06(copy.deepcopy(FROZEN_ROWS))


def test_shops_4_c07_no_side_line(monkeypatch):
    _belt(monkeypatch)
    _check_c07(monkeypatch, SIDE_PATH, copy.deepcopy(FROZEN_ROWS))


def test_shops_4_c08_gcc_offers_never_served(monkeypatch):
    _belt(monkeypatch)
    _check_c08(monkeypatch, copy.deepcopy(FROZEN_ROWS))


def test_shops_4_c09_existing_rows_byte_identical(monkeypatch):
    _belt(monkeypatch)
    _check_c09(CATALOGUE_PATH)


def test_shops_4_c10_other_candidate_data_unchanged(monkeypatch):
    _belt(monkeypatch)
    _check_c10(DATA)
