"""SHOPS-1 CATALOGUE-ROWS: four WooCommerce catalogue rows entered as stored
candidates (10 RED rows, 9 CONTROL rows).

The rows enter through ``data/bh_gcc_source_candidates_round4.json`` and the
generator; the generated file ``data/bh_gcc_sources.json`` carries them with the
status "provider-test-candidate", which the seed stores as "candidate". No code
changes and no switch is added.

Rows (RED: fail at base on an AssertionError only; CONTROL: green at base and
after the build, each with a named mutation that turns it red):
  R01  the four candidate objects stand once each in the round-4 file, value for
       value, and in no other candidate file (data);
  R02  the generated file holds 393 rows; each new row is frozen value for value,
       at its frozen index, its keys in the generator's order (data);
  R03  the generator's consolidation emits each row and the merge with the prior
       file keeps it a provider-test-candidate;
  R04  the seed builds each row as a stored candidate with one catalogue entry (a
       host on the one banned-host list as a stored blocked row, D03b);
  R05  the seed's dry-run counts: 435 rows, 308 live, 115 candidate, 12 blocked,
       1 collision, 436 entries;
  R06  the seed plan inserts exactly the four new hosts and its updates write only
       seed-owned columns;
  R07  the robots probe plan of each row: the bare origin, the sample path and the
       Store API endpoint;
  R08  the promotion waits for the terms verdict (no fetch before it), a passing
       gate set turns the row live, and the extractor is handed the row currency
       (the Bahrain row: refused and never written, also when it is stored
       without a denial);
  R09  a promoted copy of each row is selected by the feed reader and walked only
       on its own origin's Store API path (D09 rig, invented product); the
       Bahrain row only without its host's entry of the banned-host list;
  R10  the BH-locale known-domain set grows by exactly the four hosts;
  C01  the live catalogue selection is unchanged (275 rows, digest) and holds no
       new host; with the flag off it is empty;
  C02  the stored-registry decode keeps candidates out of selection and lookup;
       its selection equals the code registry's live domains minus denied ones;
  C03  the search descriptors are unchanged and name no new or absent host;
  C04  the catalogue rules hold for the whole file and the new rows; the three
       shops without a row stay without one (one round-1 object, frozen);
  C05  the feed reader's host list over the D09 seed is unchanged;
  C06  a stored candidate is never fetched (per-URL gates answer "not_live");
  C07  the literal row of the electronics chain is unchanged and not read;
  C08  the stored-offer serve refuses the three gcc rows' markets and currencies
       and serves the Bahrain row's once its host's entry of the banned-host list
       is gone, not before;
  C09  in the generated file no row other than the four new ones changes by one
       byte, the live rows keep their order, each new host stands at most once,
       and the file is the generator's own dump (the four rows' presence and
       placement are R02's). Green at base: the base file is the generator's
       dump and holds none of the four hosts, so the rest is the whole base file
       (sha256 = BASE_CATALOGUE_SHA). Red when any byte of an existing row
       changes (a live row set dead, a weight 3.0 written 3), two live rows swap
       places, an existing row is dropped, or a new host stands twice.

Rules of this file. Each test is one call of its ``_check_*`` helper, which holds
every assertion, so a mutated input (a tmp copy of a file, a changed row) can be
handed to the same helper. Hermetic: every ENABLE_* variable and every knob is
removed first (the HR-a belt); every global, memo and environment name goes
through monkeypatch; tmp copies are written to tmp_path; the feed reader runs on
the D09 rig (fake fetch, SSRF validator, sleep, clock and in-memory client); the
robots gates run on a fake fetch. No test reads the clock or the network. The
shop hosts appear as data only; no fixture copies a shop page. A failure message
names a host, a field or a count, never a whole row.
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
ROUND4_PATH = DATA / "bh_gcc_source_candidates_round4.json"
CANDIDATE_PATHS = (
    DATA / "bh_gcc_source_candidates.json",
    DATA / "bh_gcc_source_candidates_round2.json",
    DATA / "bh_gcc_source_candidates_round3.json",
    ROUND4_PATH,
)
CATALOG_FLAG = "ENABLE_BH_GCC_CATALOG_SOURCES"

NEW_HOSTS = ("stardustperfume.com", "mawazperfume.com", "azaherelteeb.com", "glow.bh")
ABSENT_HOSTS = ("bahrain.sharafdg.com", "letoile.qa", "hamidi.ae")
_WOO_ADAPTER = "fetch_woocommerce_store_api_price (mechanism=json_api, woo_store)"
_SAMPLES = {
    "stardustperfume.com": "https://stardustperfume.com/product/vanilla-vibe/",
    "mawazperfume.com": "https://mawazperfume.com/product/creed-oud-zarian-eau-de-parfum-100ml/",
    "azaherelteeb.com": "https://azaherelteeb.com/product/one-and-only/",
    "glow.bh": "https://glow.bh/product/swiss-arabian-vanilla-01-extrait-de-parfum-50ml/",
}
_COUNTRY = {"stardustperfume.com": "KW", "mawazperfume.com": "UAE", "azaherelteeb.com": "QA", "glow.bh": "BH"}
_CURRENCY = {"stardustperfume.com": "KWD", "mawazperfume.com": "AED", "azaherelteeb.com": "QAR", "glow.bh": "BHD"}
FROZEN_CANDIDATES = {
    h: {"domain": h, "country": _COUNTRY[h], "currency": _CURRENCY[h], "categories": ["fragrances"],
        "platform": "WooCommerce", "mechanism": "json_api", "integration_adapter": _WOO_ADAPTER,
        "sample_pdp_url": _SAMPLES[h], "priority_rank": 900}
    for h in NEW_HOSTS
}
FROZEN_ROWS = {
    h: {"domain": h,
        "tier": "bahrain" if h == "glow.bh" else "gcc",
        "weight": 3.0 if h == "glow.bh" else 1.5,
        "categories": ["fragrances"], "mechanism": "woo_store_json",
        "is_shopify": False, "is_algolia": False, "is_render_only": False,
        "currency": _CURRENCY[h], "country": _COUNTRY[h], "genuine_method": "woo_store_api",
        "sample_url": _SAMPLES[h], "priority_rank": 900, "status": "provider-test-candidate"}
    for h in NEW_HOSTS
}
#: The key order of a generated row (``scripts/build_source_registry_data.py:399-416``).
ROW_KEY_ORDER = ["domain", "tier", "weight", "categories", "mechanism", "is_shopify", "is_algolia",
                 "is_render_only", "currency", "country", "genuine_method", "sample_url", "priority_rank",
                 "status"]
FROZEN_INDEX = {"glow.bh": 132, "azaherelteeb.com": 372, "mawazperfume.com": 373, "stardustperfume.com": 374}
WOO_PATH = "/wp-json/wc/store/products"
SHARAF_CANDIDATE_SHA = "01012fed517e73729a668447a4624f46ae4bfd68e5b6513b12190d449bccf081"
MAIN_LIVE_COUNT = 275
MAIN_LIVE_SHA = "dca781938ac802d308d99ee366fd8d82d5a0b6e31efa3f7e1d6c05f8eb1bba03"
DESCRIPTORS_SHA = "cec5f6f97c483ad8efa2c133c49567e1d4d99cbe65035286c155ba439d32e528"
#: sha256 of the generated file's rows other than this file's four, dumped as the generator
#: dumps them (389 rows since SHOPS-7; the same computation over main's 368 gave 1d93fd7c).
BASE_CATALOGUE_SHA = "bbc3c62eed59eeb3e64c0b125ed87596cfecb66d6ebbb4f10aa3760239bc81a3"
BASE_CATALOGUE_ROWS = 389
SEED_COUNTS = {"rows": 435, "live": 308, "candidate": 115, "blocked": 12, "collisions": 1, "entries": 436}
SHARAF_HOST = "bahrain.sharafdg.com"
GCC_HOSTS = ("stardustperfume.com", "mawazperfume.com", "azaherelteeb.com")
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


def _catalogue_rows(path=None):
    return _read_json(CATALOGUE_PATH if path is None else path)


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


def _seed_rows(path=None):
    """The seed rows the real seed builds from the literals and the catalogue."""
    import app.services.source_router as sr
    from app.services import merchant_registry as mr

    return mr.build_seed_rows(list(sr._LITERAL_ROWS), _catalogue_rows(path), d09.NOW)


def _seed_row(rows, host):
    mine = [r for r in rows if r.get("host") == host]
    assert len(mine) == 1, "no seed row for %s (got %d)" % (host, len(mine))
    return mine[0]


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
    minor = 3 if _CURRENCY[host] in ("KWD", "BHD") else 2
    return d09._woo_product(permalink="https://" + host + "/product/invented-item/",
                            prices={"currency_code": _CURRENCY[host], "currency_minor_unit": minor})


# ---------------------------------------------------------------------------
# the checks (every assertion of a row lives here)
# ---------------------------------------------------------------------------

def _check_r01(round4_path, other_paths):
    objs = _candidate_objects(round4_path)
    for host in NEW_HOSTS:
        mine = [o for o in objs if _norm(o.get("domain")) == host]
        assert len(mine) == 1, "round4 holds %d rows for %s" % (len(mine), host)
        want = FROZEN_CANDIDATES[host]
        moved = sorted(k for k in set(mine[0]) | set(want) if mine[0].get(k, KeyError) != want.get(k, KeyError))
        assert mine[0] == want, "candidate %s moved in keys %r" % (host, moved)
    for path in other_paths:
        hits = sorted({_norm(o.get("domain")) for o in _candidate_objects(path)} & set(NEW_HOSTS))
        assert hits == [], "%s holds new hosts %r" % (Path(path).name, hits)


def _check_r02(path):
    rows = _catalogue_rows(path)
    assert len(rows) == 393, "catalogue rows: %d" % len(rows)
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


#: The one of the four that the banned-host list holds: its row is stored blocked and never read.
CLOSED_NEW = ("glow.bh",)


def _is_closed(host):
    return host in CLOSED_NEW


def _off_the_list(monkeypatch, host):
    """The banned-host list without this one entry."""
    from app.services import deny_hosts

    rest = tuple(h for h in deny_hosts.CLOSED_HOSTS if h != host)
    assert len(rest) == len(deny_hosts.CLOSED_HOSTS) - 1, "%s is not on the list" % host
    monkeypatch.setattr(deny_hosts, "CLOSED_HOSTS", rest)


def _check_r04(rows):
    from app.services import kb_service as kb

    for host in NEW_HOSTS:
        row = _seed_row(rows, host)
        got = (row["status"], row["country"], row["currency_hint"], row["adapter"])
        want = "blocked" if _is_closed(host) else "candidate"
        assert got == (want, _COUNTRY[host], _CURRENCY[host], "woo_store_api"), (host, got)
        assert row["deny"] is _is_closed(host), (host, row["deny"])
        assert (row["platform"], row["platform_confidence"]) == ("woocommerce", "mechanism"), host
        assert row["robots"] == {} and row["tos"] == {}, "%s robots or tos not empty" % host
        assert len(row["registry"]) == 1, "%s entries: %d" % (host, len(row["registry"]))
        e = row["registry"][0]
        got = (e.get("origin"), e.get("order"), e.get("domain"), e.get("mechanism"), e.get("status"))
        assert got == ("catalog", 1000 + FROZEN_INDEX[host], host, "woo_store_json", "provider-test-candidate"), (
            host, got)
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
        want = "blocked" if _is_closed(r["host"]) else "candidate"
        assert r["status"] == want, "insert %s status %r" % (r["host"], r["status"])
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
        assert plan.mechanism == "woo_store_json", (host, plan.mechanism)
        assert (plan.origin, plan.robots_url) == (origin, origin + "/robots.txt"), (host, plan.origin)
        assert plan.probe_urls == [origin + "/", _SAMPLES[host], origin + WOO_PATH], (host, plan.probe_urls)
        assert plan.sample_url == _SAMPLES[host], host
        assert plan.other_origins == [], (host, plan.other_origins)


def _check_r08(rows):
    from app.services import robots_registry as rr

    for host in NEW_HOSTS:
        row = _seed_row(rows, host)
        plan = rr.probe_plan(row)
        verdict = rr.decide_robots(200, {}, ALLOW_BODY, plan.probe_urls)
        assert verdict.state == "allow", (host, verdict.state)
        if _is_closed(host):  # the job never reads it and never writes its row
            for stored in (row, dict(row, deny=False, status="candidate", blocked_reason=None)):
                assert rr.entry_refusal(stored) == rr.DENY_REFUSAL, host
                assert rr.next_row_update(stored, verdict, d09.NOW) is None, host
            continue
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
        payload = rr.next_row_update(allowed, verdict, d09.NOW, {"tos": True, "pdp": True, "platform": "woocommerce"})
        assert payload is not None and payload.get("status") == "live", (host, (payload or {}).get("status"))
        # (c) the currency the PDP extractor is handed
        assert rr._row_currency(row) == _CURRENCY[host], (host, rr._row_currency(row))


def _check_r09(monkeypatch, tmp_path, rows):
    common, fw = d09._mods()
    for host in NEW_HOSTS:
        stored = _stored_live(_seed_row(rows, host))
        select = d09._attr(fw, "select_hosts")
        if _is_closed(host):
            assert select([stored]) == [], "%s selected" % host
            stored = dict(stored, deny=False, blocked_reason=None)
            assert select([stored]) == [], "%s selected when stored without a denial" % host
            _off_the_list(monkeypatch, host)
        picked = select([stored])
        assert [r["host"] for r, _ in picked] == [host], "%s not selected" % host
        assert picked[0][1].get("mechanism") == "woo_store_json", (host, picked[0][1].get("mechanism"))
        origin = "https://" + host
        routes = {origin + "/wp-json": d09._woo_page([_invented_woo_product(host)])}
        rig = d09.Rig(monkeypatch, common, merchants=[stored], routes=routes)
        rep = Path(tmp_path) / ("shops_1_r09_%d.json" % NEW_HOSTS.index(host))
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
    closed = sorted(host for host in NEW_HOSTS if _is_closed(host))
    for part, want in (("selection", []), ("lookup", closed)):  # a banned host is known as one (D03b)
        hits = sorted({s.domain for s in d[part]} & set(NEW_HOSTS))
        assert hits == want, "new hosts in the decode %s: %r" % (part, hits)
    assert all(s.deny and s.status == "blocked" for s in d["lookup"] if s.domain in closed), closed
    left = {s.domain for s in d["selection"]}
    _point_catalogue(monkeypatch, CATALOGUE_PATH)
    monkeypatch.setenv(CATALOG_FLAG, "true")
    right = {s.domain for s in list(sr._LITERAL_ROWS) + sr._load_catalog_rows()}
    right = {x for x in right if not deny_hosts.is_denied_host(x)}
    assert left == right, "decode selection differs: only stored %r, only code %r" % (
        sorted(left - right), sorted(right - left))


def _blob_bytes(path):
    """The file's bytes as the repository stores them (LF line ends).

    A Windows checkout may hand a text file out with CRLF line ends; the
    stored blob has LF. Everywhere else the bytes are taken as they are, so
    the byte pins stay strict where the checks run.
    """
    raw = Path(path).read_bytes()
    if os.name == "nt":
        raw = raw.replace(b"\r\n", b"\n")
    return raw


def _check_c03(descriptors_path, catalogue_path):
    raw = _blob_bytes(descriptors_path)
    assert hashlib.sha256(raw).hexdigest() == DESCRIPTORS_SHA, "the descriptor overlay moved"
    keys = json.loads(raw.decode("utf-8"))["hosts"]
    hits = sorted(k for k in keys for h in NEW_HOSTS + ABSENT_HOSTS if k == h or k.endswith("." + h))
    assert hits == [], "descriptor keys on new or absent hosts: %r" % hits
    with_search = sorted(r["domain"] for r in _catalogue_rows(catalogue_path)
                         if isinstance(r, dict) and r.get("domain") in NEW_HOSTS and "search" in r)
    assert with_search == [], "new rows with a search key: %r" % with_search


def _check_c04(catalogue_path, candidate_paths):
    import app.services.source_router as sr

    rows = [r for r in _catalogue_rows(catalogue_path) if isinstance(r, dict)]
    domains = [str(r.get("domain") or "") for r in rows]
    www = [d for d in domains if d.startswith("www.")]
    assert www == [], "www domains: %r" % www
    bad = [d for d in domains if "/" in d or ":" in d or d != d.lower()]
    assert bad == [], "malformed domains: %r" % bad
    stripped = [d.removeprefix("www.") for d in domains]
    assert len(set(stripped)) == len(stripped), "duplicate domains: %d" % (len(stripped) - len(set(stripped)))
    absent = sorted(set(domains) & set(ABSENT_HOSTS))
    assert absent == [], "rows for absent hosts: %r" % absent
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
        assert row.get("mechanism") == "woo_store_json", (host, "mechanism")
        assert row.get("is_shopify") is False, (host, "is_shopify")
    sharaf = []
    for path in candidate_paths:
        for i, obj in enumerate(_candidate_objects(path)):
            dom = _norm(obj.get("domain"))
            assert dom not in ("letoile.qa", "hamidi.ae"), "%s holds a candidate for %s" % (Path(path).name, dom)
            if dom == SHARAF_HOST:
                sharaf.append((Path(path).name, i, obj))
    assert len(sharaf) == 1, "candidate objects for %s: %d" % (SHARAF_HOST, len(sharaf))
    name, _i, obj = sharaf[0]
    assert name == "bh_gcc_source_candidates.json", "the %s candidate sits in %s" % (SHARAF_HOST, name)
    canon = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    assert _sha(canon) == SHARAF_CANDIDATE_SHA, "the %s candidate object moved" % SHARAF_HOST


def _check_c05(rows):
    _common, fw = d09._mods()
    picked = d09._attr(fw, "select_hosts")(rows)
    hosts = [r["host"] for r, _ in picked]
    hits = sorted(set(hosts) & set(NEW_HOSTS))
    assert hits == [], "new hosts in the feed list: %r" % hits
    assert len(hosts) == 25, "feed hosts: %d" % len(hosts)
    assert _sha("\n".join(hosts)) == d09.FEED_HOSTS_SHA256, "the feed host list moved"


def _check_c06(frozen_rows):
    from app.services import live_robots
    from app.services import merchant_registry as mr

    common, _fw = d09._mods()
    for host, row in frozen_rows.items():
        built = mr.build_seed_rows([], [row], d09.NOW)
        assert len(built) == 1, "seed rows for %s: %d" % (host, len(built))
        stored = copy.deepcopy(built[0])
        stored["tos"] = {"verdict": "allowed"}
        stored["robots"] = d09._robots("https://" + host)
        url = "https://" + host + WOO_PATH
        want = "denied" if _is_closed(host) else "not_live"
        got = common.url_gate(stored, url, d09.NOW, require_tos=True)
        assert got == want, (host, "url_gate", got)
        got = live_robots.url_verdict(url, stored, d09.NOW)
        assert got == want, (host, "url_verdict", got)


def _check_c07(literals, catalogue_path=None):
    import app.services.source_router as sr
    from app.services import merchant_registry as mr

    _common, fw = d09._mods()
    lits = [s for s in literals if s.domain == SHARAF_HOST]
    assert len(lits) == 1, "literal rows of %s: %d" % (SHARAF_HOST, len(lits))
    rows = mr.build_seed_rows(list(literals), _catalogue_rows(catalogue_path), d09.NOW)
    row = copy.deepcopy(_seed_row(rows, SHARAF_HOST))
    row["tos"] = {"verdict": "allowed"}
    picked = [r["host"] for r, _ in d09._attr(fw, "select_hosts")([row])]
    assert picked == [], "the feed reader picks %s" % SHARAF_HOST
    entries = [(e.get("origin"), e.get("mechanism")) for e in row["registry"]]
    assert entries == [("literal", "")], (SHARAF_HOST, entries)
    want = sr.Source(SHARAF_HOST, "bahrain", ("electronics",), 3.0, is_algolia=True, currency="BHD")
    assert lits[0] == want, "the literal row of %s moved" % SHARAF_HOST


def _check_c08(monkeypatch, gcc_hosts):
    import importlib

    # The S18 module sets a dummy OPENAI_API_KEY default when it is first imported
    # (its line 71, os.environ.setdefault). The name is set here through monkeypatch
    # first, so that default changes nothing and the name is restored after the row.
    if "OPENAI_API_KEY" not in os.environ:
        monkeypatch.setenv("OPENAI_API_KEY", "sk" + "-test-dummy")
    s18 = importlib.import_module("tests.test_s81_s18_kb_first_serve")
    pid = s18._pid(s18.P0)

    def offer(host):
        return s18._offer(pid, "https://" + host + "/product/invented-item/", host,
                          market=_COUNTRY[host], currency=_CURRENCY[host])

    closed = [host for host in NEW_HOSTS if _is_closed(host)]
    for host in list(gcc_hosts) + closed:
        out = s18._classify(s18._card(s18.P0, offers=[offer(host)]))
        assert out["price"] is None, (host, "price")
        assert out["price_state"] == "none", (host, "price_state", out["price_state"])
        assert out["candidates"] == [], (host, "candidates", len(out["candidates"]))
    _off_the_list(monkeypatch, "glow.bh")
    out = s18._classify(s18._card(s18.P0, offers=[offer(h) for h in gcc_hosts] + [offer("glow.bh")]))
    assert out["price_state"] == "fresh", ("glow.bh", "price_state", out["price_state"])
    assert out["price"]["retailer"] == "glow.bh", ("glow.bh", "retailer", out["price"]["retailer"])
    got = [c["retailer"] for c in out["candidates"]]
    assert got == ["glow.bh"], ("candidates", got)


def _check_c09(path):
    raw = _blob_bytes(path)
    rows = json.loads(raw.decode("utf-8"))
    assert json.dumps(rows, indent=1, ensure_ascii=False).encode("utf-8") == raw, (
        "the catalogue is not the generator's dump")
    for host in NEW_HOSTS:
        n = sum(1 for r in rows if isinstance(r, dict) and r.get("domain") == host)
        assert n <= 1, "catalogue rows for %s: %d" % (host, n)
    rest = _without_new_rows(rows)
    assert len(rows) - len(rest) <= len(NEW_HOSTS), "new rows: %d" % (len(rows) - len(rest))
    assert len(rest) == BASE_CATALOGUE_ROWS, "rows other than the new ones: %d" % len(rest)
    dumped = json.dumps(rest, indent=1, ensure_ascii=False).encode("utf-8")
    assert hashlib.sha256(dumped).hexdigest() == BASE_CATALOGUE_SHA, "an existing catalogue row moved"


# ---------------------------------------------------------------------------
# the rows
# ---------------------------------------------------------------------------

def test_shops_1_r01_candidate_rows_in_round4():
    _check_r01(ROUND4_PATH, [p for p in CANDIDATE_PATHS if p != ROUND4_PATH])


def test_shops_1_r02_generated_rows_frozen():
    _check_r02(CATALOGUE_PATH)


def test_shops_1_r03_rebuild_emits_the_rows():
    _check_r03(CATALOGUE_PATH)


def test_shops_1_r04_seed_rows_are_candidates():
    _check_r04(_seed_rows())


def test_shops_1_r05_seed_counts():
    _check_r05(_seed_rows())


def test_shops_1_r06_seed_plan_inserts_only_new_hosts():
    _check_r06(_seed_rows())


def test_shops_1_r07_probe_plan_woo_endpoint():
    _check_r07(_seed_rows())


def test_shops_1_r08_promotion_waits_for_terms():
    _check_r08(_seed_rows())


def test_shops_1_r09_promoted_row_walked_on_its_origin(monkeypatch, tmp_path):
    _check_r09(monkeypatch, tmp_path, _seed_rows())


def test_shops_1_r10_bh_locale_known_set_delta(monkeypatch, tmp_path):
    _check_r10(monkeypatch, tmp_path, CATALOGUE_PATH)


def test_shops_1_c01_live_selection_unchanged(monkeypatch):
    _check_c01(monkeypatch, CATALOGUE_PATH)


def test_shops_1_c02_stored_decode_skips_candidates(monkeypatch):
    _check_c02(monkeypatch, _seed_rows())


def test_shops_1_c03_no_descriptor_for_new_hosts():
    _check_c03(DESCRIPTORS_PATH, CATALOGUE_PATH)


def test_shops_1_c04_catalogue_rules_hold():
    _check_c04(CATALOGUE_PATH, CANDIDATE_PATHS)


def test_shops_1_c05_feed_hosts_unchanged():
    _check_c05(d09._seed_rows())


def test_shops_1_c06_candidate_never_fetched():
    _check_c06(copy.deepcopy(FROZEN_ROWS))


def test_shops_1_c07_literal_sharafdg_unchanged():
    import app.services.source_router as sr

    _check_c07(list(sr._LITERAL_ROWS))


def test_shops_1_c08_gcc_rows_offers_never_served(monkeypatch):
    _check_c08(monkeypatch, GCC_HOSTS)


def test_shops_1_c09_existing_rows_byte_identical():
    _check_c09(CATALOGUE_PATH)
