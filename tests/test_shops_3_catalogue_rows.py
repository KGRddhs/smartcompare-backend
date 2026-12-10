"""SHOPS-3 CATALOGUE-ROWS: six more catalogue rows entered as stored candidates and two
reader-only entries (12 RED rows, 10 CONTROL rows).

The rows enter through ``data/bh_gcc_source_candidates_round4.json`` (six objects appended:
four in the WooCommerce form, two in the Shopify form) and the generator; the generated
file ``data/bh_gcc_sources.json`` carries them with the status "provider-test-candidate",
which the seed stores as "candidate". The two Shopify-form shops are of the gcc tier, so
the generator makes them plain rows; each gets one line in ``data/shopify_reader_only.json``
so that the nightly reader can walk it as a Shopify view once its stored row is live. No
code changes and no switch is added.

Rows (RED: fail at base on an AssertionError only; CONTROL: green at base and after the
build, each with a named mutation that turns it red):
  R01  the six candidate objects stand once each in the round-4 file, at indexes 22 to 27,
       value for value and in the file's key order, and in no other candidate file;
  R02  the generated file holds 378 rows; each new row is frozen value for value, at its
       frozen index, its keys in the generator's order (data);
  R03  the generator's consolidation emits each row and the merge with the prior file
       keeps it a provider-test-candidate;
  R04  the seed builds each row as a stored candidate with one catalogue entry (the
       WooCommerce form with its platform pair, the Shopify form with none);
  R05  the seed's dry-run counts: 420 rows, 317 live, 102 candidate, 1 blocked,
       1 collision, 421 entries;
  R06  the seed plan inserts exactly the six new hosts, as candidates, and its updates
       write only seed-owned columns;
  R07  the robots probe plan of each row: the bare origin and the sample path, and the
       Store API endpoint for the WooCommerce form;
  R08  the promotion waits for the terms verdict (no fetch before it), a passing gate set
       turns the row live (a Shopify-form row takes the probed platform), and the
       extractor is handed the row currency;
  R09  a promoted copy of each WooCommerce-form row is selected by the feed reader and
       walked only on its own origin's Store API path (D09 rig, invented product);
  R10  the BH-locale known-domain set grows by exactly the six hosts;
  R11  the reader-only side file: 27 entries in the frozen form, its "about" and its 25
       older entries unchanged, the two new entries exact;
  R12  with the reader-only switch on and the repository's side file, a promoted copy of
       each Shopify-form seed row is picked as a Shopify view with the side file's
       country, the stored copy unchanged; with the switch unset neither is picked;
  C01  the live catalogue selection is unchanged (275 rows, digest) and holds no new
       host; with the flag off it is empty;
  C02  the stored-registry decode keeps candidates out of selection and lookup; its
       selection equals the code registry's live domains minus denied ones;
  C03  the search descriptors are unchanged and name no new host and no host not in this unit, and no new
       row carries a search key;
  C04  the catalogue rules hold for the whole file and the new rows; the nine hosts not in this unit
       have no candidate object, no catalogue row and no side entry;
  C05  the feed reader's host list over the D09 seed is unchanged;
  C06  a stored candidate is never fetched (both per-URL gates answer "not_live" on the
       feed path of each row's form);
  C07  the untouched gcc row keeps its round-2 object and its dead catalogue row (one of
       each, by canonical digest), its seed row is a candidate with one plain entry,
       and a promoted copy is never picked, with the reader-only switch on or off;
  C08  the stored-offer serve refuses the five gcc rows' markets and currencies and the
       side views' pairs and serves the Bahrain row's; the stored-price step answers
       "market" for each refused pair before it reads anything else of the offer;
  C09  in the generated file no row other than the six new ones changes by one byte,
       the live rows keep their order, each new host stands at most once, and the file
       is the generator's own dump (the six rows' presence and placement are R02's).
       Green at base: the base file is the generator's dump and holds none of the six
       hosts, so the rest is the whole base file (sha256 = MAIN_CATALOGUE_SHA);
  C10  the other candidate data is unchanged: the four candidate files are the only
       ones, the 22 older round-4 objects and the three other rounds keep their
       canonical digests, and the round-4 file has LF line ends and one final newline.

Rules of this file. Each test is one call of its ``_check_*`` helper, which holds every
assertion, so a mutated input (a tmp copy of a file, a changed row) can be handed to the
same helper. Hermetic: every ENABLE_* variable and every knob is removed first (the HR-a
belt); every global, memo and environment name goes through monkeypatch; tmp copies are
written to tmp_path; the feed reader runs on the D09 rig (fake fetch, SSRF validator,
sleep, clock and in-memory client); the robots gates run on a fake fetch. No test reads
the clock or the network. The shop hosts appear as data only; no fixture copies a shop
page and every product is invented. A failure message names a host, a field or a count,
never a whole row. Byte-level reads of repository files go through ``_blob_bytes``
(CRLF folded to LF only on a Windows checkout).
"""
import asyncio
import copy
import hashlib
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from tests import test_hra_reader_shop_rows as hra
from tests import test_s81_d09_feed_walker as d09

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

#: The six new hosts, in the order of their round-4 objects (indexes 22 to 27).
NEW_HOSTS = ("dkhoun.com.sa", "joud-perfume.com", "luluatalteib.com", "opulent-perfumes.ae", "oud.summow.om",
             "oudarts.com")
WOO_HOSTS = ("joud-perfume.com", "luluatalteib.com", "oud.summow.om", "oudarts.com")
SHOPIFY_HOSTS = ("dkhoun.com.sa", "opulent-perfumes.ae")
GCC_HOSTS = ("dkhoun.com.sa", "joud-perfume.com", "luluatalteib.com", "opulent-perfumes.ae", "oud.summow.om")
BH_HOST = "oudarts.com"
#: Nine hosts not in this unit: no candidate object, no catalogue row, no side entry.
ABSENT_HOSTS = ("primerakwoffical.com", "allwaa-alakhdar.com", "kiswahperfumes.com", "opf.sa", "nafaies.qa",
                "bokhorstore.com", "amadaperfumes.net", "lrtperfumes.com", "fatmaperfume.com")
#: The untouched gcc row (its round-2 object and its dead catalogue row stay byte for byte).
UNTOUCHED_HOST = "mamlakatoud.com"
_WOO_ADAPTER = "fetch_woocommerce_store_api_price (mechanism=json_api, woo_store)"
_SHOPIFY_ADAPTER = "fetch_shopify_price (is_shopify=True)"
_SAMPLES = {
    "dkhoun.com.sa": "https://dkhoun.com.sa/products/myrld-wd",
    "joud-perfume.com": "https://joud-perfume.com/product/%d9%85%d8%ac%d9%85%d9%88%d8%b9%d8%a9-%d8%b9%d8%a8%d9%82-%d8%a7%d9%84%d8%b9%d9%88%d8%af/",
    "luluatalteib.com": "https://luluatalteib.com/product/%d8%b4%d8%b0%d9%8e%d8%a7-%d8%a7%d9%84%d8%b7%d9%8a%d8%a8/",
    "opulent-perfumes.ae": "https://opulent-perfumes.ae/products/old-tree-perfume-uae",
    "oud.summow.om": "https://oud.summow.om/product/%d9%88%d8%b4%d8%a7%d8%ad/",
    "oudarts.com": "https://oudarts.com/product/blue-oud/",
}
_COUNTRY = {"dkhoun.com.sa": "KW", "joud-perfume.com": "QA", "luluatalteib.com": "QA",
            "opulent-perfumes.ae": "UAE", "oud.summow.om": "OM", "oudarts.com": "BH"}
_CURRENCY = {"dkhoun.com.sa": "KWD", "joud-perfume.com": "QAR", "luluatalteib.com": "QAR",
             "opulent-perfumes.ae": "AED", "oud.summow.om": "OMR", "oudarts.com": "BHD"}
#: The reader-only side file's two new entries (host -> ISO-2 country).
_SIDE = {"dkhoun.com.sa": "KW", "opulent-perfumes.ae": "AE"}
#: The key order of a round-4 object (SHOPS-1's nine keys).
CANDIDATE_KEY_ORDER = ["domain", "country", "currency", "categories", "platform", "mechanism",
                       "integration_adapter", "sample_pdp_url", "priority_rank"]
FROZEN_CANDIDATES = {
    h: {"domain": h, "country": _COUNTRY[h], "currency": _CURRENCY[h], "categories": ["fragrances"],
        "platform": "WooCommerce" if h in WOO_HOSTS else "Shopify",
        "mechanism": "json_api" if h in WOO_HOSTS else "shopify_products_json",
        "integration_adapter": _WOO_ADAPTER if h in WOO_HOSTS else _SHOPIFY_ADAPTER,
        "sample_pdp_url": _SAMPLES[h], "priority_rank": 901}
    for h in NEW_HOSTS
}
FROZEN_R4_INDEX = {h: 22 + i for i, h in enumerate(NEW_HOSTS)}
FROZEN_ROWS = {
    h: {"domain": h,
        "tier": "bahrain" if h == BH_HOST else "gcc",
        "weight": 3.0 if h == BH_HOST else 1.5,
        "categories": ["fragrances"],
        "mechanism": "woo_store_json" if h in WOO_HOSTS else "",
        "is_shopify": False, "is_algolia": False, "is_render_only": False,
        "currency": _CURRENCY[h], "country": _COUNTRY[h],
        "genuine_method": "woo_store_api" if h in WOO_HOSTS else "page_scrape_jsonld",
        "sample_url": _SAMPLES[h], "priority_rank": 901, "status": "provider-test-candidate"}
    for h in NEW_HOSTS
}
#: The key order of a generated row (``scripts/build_source_registry_data.py:399-416``).
ROW_KEY_ORDER = ["domain", "tier", "weight", "categories", "mechanism", "is_shopify", "is_algolia",
                 "is_render_only", "currency", "country", "genuine_method", "sample_url", "priority_rank",
                 "status"]
FROZEN_INDEX = {"oudarts.com": 133, "dkhoun.com.sa": 373, "joud-perfume.com": 374, "luluatalteib.com": 375,
                "opulent-perfumes.ae": 376, "oud.summow.om": 377}
CATALOGUE_ROWS = 378
WOO_PATH = "/wp-json/wc/store/products"
FEED_PATH = "/products.json"
MAIN_LIVE_COUNT = 275
MAIN_LIVE_SHA = "dca781938ac802d308d99ee366fd8d82d5a0b6e31efa3f7e1d6c05f8eb1bba03"
DESCRIPTORS_SHA = "cec5f6f97c483ad8efa2c133c49567e1d4d99cbe65035286c155ba439d32e528"
#: sha256 of data/bh_gcc_sources.json at main 4de002ed (372 rows, the generator's dump).
MAIN_CATALOGUE_SHA = "c9e8e23f29d0db5501d04825386ff61dbf4222a5d55558da7bf3b7e4963487da"
MAIN_CATALOGUE_ROWS = 372
SEED_COUNTS = {"rows": 420, "live": 317, "candidate": 102, "blocked": 1, "collisions": 1, "entries": 421}
SIDE_COUNT = 27
SIDE_OLD_COUNT = 25
#: sha256 of the side file's "about" text (ASCII) and of its 25 older entries and of all 27 (canonical).
SIDE_ABOUT_SHA = "0b29ddfb32182239442fd0384ed67581b7c12ce2c2a346347045b3e7ff0a763d"
SIDE_OLD_ENTRIES_SHA = "d6b90439673deb73258ff4e43c384f8ead7c35b943451f1644b2b343ec532604"
SIDE_ENTRIES_SHA = "231629302e94948b5561466bb526328f9c366010c06b1dfa52c06e2b9181dd6c"
UNTOUCHED_OBJECT_SHA = "f135136862f775b5e1cd1d09edf5c225f06a8c97a6c9cfeb110bdc015967f9e4"
UNTOUCHED_ROW_SHA = "cb36eed198e082e3fa4151398b4404ced7476ce7381cb1c3d4857a0b1494337d"
ROUND4_OLD_COUNT = 22
ROUND4_OLD_SHA = "1831928112b3841c6540a52d82b5765e0ef706fcb08b7e76659337fe9e1ca78a"
OTHER_ROUNDS_SHA = {
    "bh_gcc_source_candidates.json": "02b0e1063af51365fdcafdc8473f39a51bcf82c6c1c8eaba277ece25bfb7c0da",
    "bh_gcc_source_candidates_round2.json": "4c3eabfc07212f8ddb1c120c9a5ee20141a4b1c4da0a0d5038c3f6cec65e8786",
    "bh_gcc_source_candidates_round3.json": "e1f2e1261f32b53905f11fd5157f50c01274904c83a1af83863c1cad836af0d4",
}
ALLOW_BODY = "User-agent: *\nAllow: /\n"


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    hra._clean_env(monkeypatch)
    yield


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

    return mr.build_seed_rows(list(sr._LITERAL_ROWS), _catalogue_rows(path), d09.NOW)


def _seed_row(rows, host):
    mine = [r for r in rows if r.get("host") == host]
    assert len(mine) == 1, "no seed row for %s (got %d)" % (host, len(mine))
    return mine[0]


def _frozen_seed_row(host, row=None):
    """The seed row the real seed builds from the frozen catalogue row of ``host`` alone."""
    from app.services import merchant_registry as mr

    built = mr.build_seed_rows([], [copy.deepcopy(FROZEN_ROWS[host] if row is None else row)], d09.NOW)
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
    row["robots"] = d09._robots("https://" + row["host"])
    return row


def _invented_woo_product(host):
    """An invented Store API product on ``host`` priced in the row currency."""
    minor = 3 if _CURRENCY[host] in ("KWD", "BHD", "OMR") else 2
    return d09._woo_product(permalink="https://" + host + "/product/invented-item/",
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
    import importlib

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
        woo = host in WOO_HOSTS
        got = (row["status"], row["country"], row["currency_hint"], row["adapter"])
        want = ("candidate", _COUNTRY[host], _CURRENCY[host], "woo_store_api" if woo else "page_scrape_jsonld")
        assert got == want, (host, got)
        pair = (row["platform"], row["platform_confidence"])
        assert pair == (("woocommerce", "mechanism") if woo else (None, None)), (host, pair)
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
        want = [origin + "/", _SAMPLES[host]] + ([origin + WOO_PATH] if host in WOO_HOSTS else [])
        assert plan.probe_urls == want, (host, "probe_urls", plan.probe_urls)
        assert plan.sample_url == _SAMPLES[host], (host, "sample_url")
        assert plan.other_origins == [], (host, plan.other_origins)


def _check_r08(rows):
    from app.services import robots_registry as rr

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
        # (b) the terms verdict and passing gates: the row turns live
        allowed = dict(copy.deepcopy(row), tos={"verdict": "allowed"})
        if host in WOO_HOSTS:
            passing = {"tos": True, "pdp": True, "platform": "woocommerce"}
        else:
            passing = {"tos": True, "pdp": True, "platform": "shopify", "platform_probed": "shopify"}
        payload = rr.next_row_update(allowed, verdict, d09.NOW, passing)
        assert payload is not None and payload.get("status") == "live", (host, (payload or {}).get("status"))
        if host in WOO_HOSTS:
            assert "platform" not in payload, (host, "platform", payload.get("platform"))
        else:
            got = (payload.get("platform"), payload.get("platform_confidence"))
            assert got == ("shopify", "probe"), (host, "platform", got)
        # (c) the currency the PDP extractor is handed
        assert rr._row_currency(row) == _CURRENCY[host], (host, rr._row_currency(row))


def _check_r09(monkeypatch, tmp_path, rows):
    common, fw = d09._mods()
    for n, host in enumerate(WOO_HOSTS):
        stored = _stored_live(_seed_row(rows, host))
        picked = d09._attr(fw, "select_hosts")([stored])
        assert [r["host"] for r, _ in picked] == [host], "%s not selected" % host
        assert picked[0][1].get("mechanism") == "woo_store_json", (host, picked[0][1].get("mechanism"))
        origin = "https://" + host
        routes = {origin + "/wp-json": d09._woo_page([_invented_woo_product(host)])}
        rig = d09.Rig(monkeypatch, common, merchants=[stored], routes=routes)
        rep = Path(tmp_path) / ("shops_3_r09_%d.json" % n)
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


def _check_r11(path):
    raw = _blob_bytes(path)
    assert all(b < 128 for b in raw), "side file is not ASCII"
    obj = json.loads(raw.decode("ascii"))
    assert isinstance(obj, dict) and sorted(obj) == ["about", "hosts"], "side file keys moved"
    frozen = raw == (json.dumps(obj, indent=1, sort_keys=True, ensure_ascii=True) + "\n").encode("ascii")
    assert frozen, "side file is not in the frozen form (indent 1, sorted keys, final newline)"
    assert isinstance(obj["about"], str) and _sha(obj["about"]) == SIDE_ABOUT_SHA, "side file about moved"
    hosts = obj["hosts"]
    assert isinstance(hosts, dict), "side hosts is not an object"
    assert len(hosts) == SIDE_COUNT, "side entries: %d, want %d" % (len(hosts), SIDE_COUNT)
    for host in SHOPIFY_HOSTS:
        assert hosts.get(host) == _SIDE[host], "side entry %s: %r" % (host, hosts.get(host))
    old = {h: c for h, c in hosts.items() if h not in SHOPIFY_HOSTS}
    assert len(old) == SIDE_OLD_COUNT, "older side entries: %d" % len(old)
    assert _sha(_canon(old)) == SIDE_OLD_ENTRIES_SHA, "the older side entries moved"
    assert _sha(_canon(hosts)) == SIDE_ENTRIES_SHA, "side entries digest moved"


def _check_r12(monkeypatch, rows):
    _common, fw = d09._mods()
    for host in SHOPIFY_HOSTS:
        stored = _stored_live(_seed_row(rows, host))
        before = copy.deepcopy(stored)
        d09._set(monkeypatch, RO_FLAG, "true")
        picked = fw.select_hosts([stored])
        assert len(picked) == 1, "%s: picked %d times with the switch on" % (host, len(picked))
        view, entry = picked[0]
        assert view.get("host") == host, (host, "host")
        assert entry.get("mechanism") == "shopify", (host, "mechanism", entry.get("mechanism"))
        assert entry.get("origin") == "catalog", (host, "origin", entry.get("origin"))
        assert view.get("country") == _SIDE[host], (host, "country", view.get("country"))
        assert view is not stored, "%s: the picked row is the stored row itself, not a copy" % host
        assert stored == before, "%s: the stored copy was changed" % host
        d09._set(monkeypatch, RO_FLAG, None)
        n = len(fw.select_hosts([stored]))
        assert n == 0, "%s: picked %d times with the switch unset" % (host, n)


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
    hits = sorted(k for k in keys for h in NEW_HOSTS + ABSENT_HOSTS if k == h or k.endswith("." + h))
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
    absent = sorted(set(stripped) & set(ABSENT_HOSTS))
    assert absent == [], "rows for hosts not in this unit: %r" % absent
    for path in candidate_paths:
        held = sorted({_norm(o.get("domain")) for o in _candidate_objects(path)} & set(ABSENT_HOSTS))
        assert held == [], "%s holds hosts not in this unit %r" % (Path(path).name, held)
    side = json.loads(_blob_bytes(side_path).decode("utf-8")).get("hosts") or {}
    held = sorted({_norm(h) for h in side} & set(ABSENT_HOSTS))
    assert held == [], "side entries for hosts not in this unit: %r" % held


def _check_c05(monkeypatch, rows):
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
        # off: the 27 feed hosts; on: the same 27 plus the 25 older side-file views (the two new entries
        # stay out while their stored rows are candidates)
        assert len(hosts) == {None: 27, "true": 52}[state], (state, "feed hosts: %d" % len(hosts))
        if state is None:
            assert _sha("\n".join(hosts)) == d09.FEED_HOSTS_SHA256, (state, "the feed host list moved")
    monkeypatch.delenv(RO_FLAG, raising=False)


def _check_c06(frozen_rows):
    from app.services import live_robots

    common, _fw = d09._mods()
    for host, row in frozen_rows.items():
        stored = copy.deepcopy(_frozen_seed_row(host, row))
        assert stored["status"] == "candidate", (host, "status", stored["status"])
        stored["tos"] = {"verdict": "allowed"}
        stored["robots"] = d09._robots("https://" + host)
        url = "https://" + host + (WOO_PATH if host in WOO_HOSTS else FEED_PATH)
        got = common.url_gate(stored, url, d09.NOW, require_tos=True)
        assert got == "not_live", (host, "url_gate", got)
        got = live_robots.url_verdict(url, stored, d09.NOW)
        assert got == "not_live", (host, "url_verdict", got)


def _check_c07(monkeypatch, catalogue_path, candidate_paths, rows):
    found = []
    for path in candidate_paths:
        for obj in _candidate_objects(path):
            if _norm(obj.get("domain")) == UNTOUCHED_HOST:
                found.append((Path(path).name, obj))
    assert len(found) == 1, "candidate objects for %s: %d" % (UNTOUCHED_HOST, len(found))
    name, obj = found[0]
    assert name == "bh_gcc_source_candidates_round2.json", "the %s candidate sits in %s" % (UNTOUCHED_HOST, name)
    assert _sha(_canon(obj)) == UNTOUCHED_OBJECT_SHA, "the %s candidate object moved" % UNTOUCHED_HOST
    cat = _catalogue_rows(catalogue_path)
    idx = [i for i, r in enumerate(cat) if isinstance(r, dict) and r.get("domain") == UNTOUCHED_HOST]
    assert len(idx) == 1, "catalogue rows for %s: %d" % (UNTOUCHED_HOST, len(idx))
    assert _sha(_canon(cat[idx[0]])) == UNTOUCHED_ROW_SHA, "the %s catalogue row moved" % UNTOUCHED_HOST
    seed = _seed_row(rows, UNTOUCHED_HOST)
    assert seed["status"] == "candidate", (UNTOUCHED_HOST, "status", seed["status"])
    entries = [(e.get("origin"), e.get("order"), e.get("mechanism")) for e in seed["registry"]]
    assert entries == [("catalog", 1000 + idx[0], "")], (UNTOUCHED_HOST, entries)
    promoted = _stored_live(seed)
    _common, fw = d09._mods()
    for value in (None, "true"):
        d09._set(monkeypatch, RO_FLAG, value)
        picked = [r["host"] for r, _ in fw.select_hosts([promoted])]
        assert picked == [], "the feed reader picks %s (switch %r)" % (UNTOUCHED_HOST, value)


def _check_c08(monkeypatch):
    import importlib

    # The S18 module sets a dummy OPENAI_API_KEY default when it is first imported
    # (its line 71, os.environ.setdefault). The name is set here through monkeypatch
    # first, so that default changes nothing and the name is restored after the row.
    if "OPENAI_API_KEY" not in os.environ:
        monkeypatch.setenv("OPENAI_API_KEY", "sk" + "-test-dummy")
    s18 = importlib.import_module("tests.test_s81_s18_kb_first_serve")
    pid = s18._pid(s18.P0)

    def offer(host, market, currency):
        return s18._offer(pid, "https://" + host + "/product/invented-item/", host,
                          market=market, currency=currency)

    refused = [(h, _COUNTRY[h], _CURRENCY[h]) for h in GCC_HOSTS] + [(h, _SIDE[h], _CURRENCY[h]) for h in SHOPIFY_HOSTS]
    for host, market, currency in refused:
        out = s18._classify(s18._card(s18.P0, offers=[offer(host, market, currency)]))
        assert out["price"] is None, (host, market, "price")
        assert out["price_state"] == "none", (host, market, "price_state", out["price_state"])
        assert out["candidates"] == [], (host, market, "candidates", len(out["candidates"]))
    out = s18._classify(s18._card(s18.P0, offers=[offer(*t) for t in refused] + [offer(BH_HOST, "BH", "BHD")]))
    assert out["price_state"] == "fresh", (BH_HOST, "price_state", out["price_state"])
    assert out["price"]["retailer"] == BH_HOST, (BH_HOST, "retailer", out["price"]["retailer"])
    got = [c["retailer"] for c in out["candidates"]]
    assert got == [BH_HOST], ("candidates", got)
    # the stored-price step: its market check answers before it reads anything else of the offer
    from app.services import deny_hosts as dh
    from app.services import price_service as ps
    from app.services import stored_price_fallback as spf

    def full(host, market, currency):  # every field the step reads, so a dropped check meets an assertion
        return {"id": "invented-offer", "variant_id": "invented-variant", "host": host,
                "url": "https://" + host + "/product/invented-item/", "market": market, "currency": currency,
                "rung": "platform_api", "in_stock": True, "lvs": "unknown", "amount": 10.0, "seen": d09.NOW}

    for host, market, currency in refused:
        shop = _frozen_seed_row(host)
        if market != _COUNTRY[host]:
            shop = dict(shop, country=market)  # the reader's view of a side-file host
        got = spf._offer_reason(ps, dh, full(host, market, currency), shop, {"now": d09.NOW}, True)
        assert got == "market", (host, market, "stored-price step", got)
    for host in GCC_HOSTS:  # a Bahrain-market offer at a shop whose own country is not Bahrain
        got = spf._offer_reason(ps, dh, full(host, "BH", "BHD"), _frozen_seed_row(host), {"now": d09.NOW}, True)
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
    assert len(rest) == MAIN_CATALOGUE_ROWS, "rows other than the new ones: %d" % len(rest)
    dumped = json.dumps(rest, indent=1, ensure_ascii=False).encode("utf-8")
    assert hashlib.sha256(dumped).hexdigest() == MAIN_CATALOGUE_SHA, "an existing catalogue row moved"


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

def test_shops_3_r01_candidate_objects_in_round4():
    _check_r01(ROUND4_PATH, [p for p in _candidate_files() if p.name != ROUND4_PATH.name])


def test_shops_3_r02_generated_rows_frozen():
    _check_r02(CATALOGUE_PATH)


def test_shops_3_r03_rebuild_emits_the_rows():
    _check_r03(CATALOGUE_PATH)


def test_shops_3_r04_seed_rows_are_candidates():
    _check_r04(_seed_rows())


def test_shops_3_r05_seed_counts():
    _check_r05(_seed_rows())


def test_shops_3_r06_seed_plan_inserts_only_new_hosts():
    _check_r06(_seed_rows())


def test_shops_3_r07_probe_plans():
    _check_r07(_seed_rows())


def test_shops_3_r08_promotion_waits_for_terms():
    _check_r08(_seed_rows())


def test_shops_3_r09_promoted_woo_row_walked_on_its_origin(monkeypatch, tmp_path):
    _check_r09(monkeypatch, tmp_path, _seed_rows())


def test_shops_3_r10_bh_locale_known_set_delta(monkeypatch, tmp_path):
    _check_r10(monkeypatch, tmp_path, CATALOGUE_PATH)


def test_shops_3_r11_side_file_two_new_entries():
    _check_r11(SIDE_PATH)


def test_shops_3_r12_side_views_picked_with_the_switch(monkeypatch):
    _check_r12(monkeypatch, _seed_rows())


def test_shops_3_c01_live_selection_unchanged(monkeypatch):
    _check_c01(monkeypatch, CATALOGUE_PATH)


def test_shops_3_c02_stored_decode_skips_candidates(monkeypatch):
    _check_c02(monkeypatch, _seed_rows())


def test_shops_3_c03_no_descriptor_for_new_hosts():
    _check_c03(DESCRIPTORS_PATH, CATALOGUE_PATH)


def test_shops_3_c04_catalogue_rules_hold():
    _check_c04(CATALOGUE_PATH, _candidate_files(), SIDE_PATH)


def test_shops_3_c05_feed_hosts_unchanged(monkeypatch):
    _check_c05(monkeypatch, d09._seed_rows())


def test_shops_3_c06_candidate_never_fetched():
    _check_c06(copy.deepcopy(FROZEN_ROWS))


def test_shops_3_c07_untouched_row_unchanged(monkeypatch):
    _check_c07(monkeypatch, CATALOGUE_PATH, _candidate_files(), _seed_rows())


def test_shops_3_c08_gcc_offers_never_served(monkeypatch):
    _check_c08(monkeypatch)


def test_shops_3_c09_existing_rows_byte_identical():
    _check_c09(CATALOGUE_PATH)


def test_shops_3_c10_other_candidate_data_unchanged():
    _check_c10(DATA)
