"""HRB-C1 CATALOGUE-ROW: 13 CONTROL rows and one tripwire for one Bahrain
catalogue row whose ``domain`` is the bare host while its ``sample_url`` sits on
the www host of the same site.

Rows (all CONTROL: green at base; each has a named mutation that turns it red):
  R1   the row is frozen value for value, its domain the bare host (data);
  R2   no catalogue domain starts with "www." and exactly one row strips to the
       host (data);
  R3   the seed builds the row: host bare, status candidate, one entry whose
       domain equals the host (``merchant_registry.build_seed_rows``);
  R4   the row is dead and no live catalogue source sits on its host, bare or
       www (``source_router._load_catalog_rows``);
  R5   the catalogue loader keeps ONE Source for a bare and a www row of one
       host, the first one (fixture);
  R6   the sibling subdomain row keeps its identity: one row, tier, country,
       currency and no Shopify flag (data);
  R7   the feed reader's host list over the D09 seed is unchanged (count,
       digest) and does not hold the host;
  R8   to R12, on a fixture copy of the row with status "live" (never the file):
       the copy enters the live Shopify selection; its seed row is live; the
       robots probe plan takes the www origin of the sample; the feed reader
       walks only that origin and the per-URL gate refuses the bare origin; the
       host lookups (row, score, tier) find the copy from a www URL;
  R13  the search descriptors hold no key for the host, bare or www, and the
       row has no ``search`` key (data);
  T1   tripwire: the seed refuses a catalogue row whose domain is the www host.

Rules of this file. Each test is one call of its ``_check_*`` helper, which holds
every assertion, so a mutated input can be handed to the same helper. Hermetic:
every ENABLE_* variable and every knob is removed first (the HR-a belt); every
global, memo and environment name goes through monkeypatch; fixtures are written
to tmp_path; the feed reader runs on the D09 rig (fake fetch, SSRF validator,
sleep, clock and in-memory client). No test reads the clock or the network.
"""
import copy
import hashlib
import json
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from tests import test_hra_reader_shop_rows as hra
from tests import test_s81_d09_feed_walker as d09

ROOT = Path(__file__).resolve().parents[1]
CATALOGUE_PATH = ROOT / "data" / "bh_gcc_sources.json"
DESCRIPTORS_PATH = ROOT / "data" / "search_descriptors.json"
CATALOG_FLAG = "ENABLE_BH_GCC_CATALOG_SOURCES"
BH_APEX = "junaidperfumes.com"
BH_WWW = "www." + BH_APEX
OM_HOST = "om." + BH_APEX
SAMPLE_PATH = "/en/products/oud-junaid-oil-3ml"
DEDUPE_HOST = "dedupe-shop.example.com"

#: The catalogue row as it stands (data/bh_gcc_sources.json), every key.
FROZEN_ROW = {
    "domain": BH_APEX,
    "tier": "bahrain",
    "weight": 3.0,
    "categories": ["fragrances"],
    "mechanism": "shopify",
    "is_shopify": True,
    "is_algolia": False,
    "is_render_only": False,
    "currency": "BHD",
    "country": "BH",
    "genuine_method": "shopify_json",
    "sample_url": "https://" + BH_WWW + SAMPLE_PATH,
    "priority_rank": 7,
    "status": "dead",
}
#: The identity of the sibling subdomain row of the same host (only these keys).
OM_IDENTITY = {
    "domain": OM_HOST,
    "tier": "gcc",
    "country": "OM",
    "currency": "OMR",
    "is_shopify": False,
}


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


def _descriptors(path=None):
    return _read_json(DESCRIPTORS_PATH if path is None else path)


def _is_row(row):
    """The predicate of the row: tier bahrain and a sample on the www host."""
    return (isinstance(row, dict) and row.get("tier") == "bahrain"
            and urlsplit(str(row.get("sample_url") or "")).hostname == BH_WWW)


def _the_row(rows):
    found = [r for r in rows if _is_row(r)]
    assert len(found) == 1, "the predicate must select exactly one row (got %d)" % len(found)
    return found[0]


def _in_house(domain):
    d = str(domain or "").lower()
    return d == BH_APEX or d.endswith("." + BH_APEX)


def _own_host(domain):
    """True for the row's own host, bare or www (lower-cased, one "www." removed)."""
    return str(domain or "").lower().removeprefix("www.") == BH_APEX


def _live_copy():
    """A fixture copy of the row with status "live", nothing else moved."""
    return dict(copy.deepcopy(FROZEN_ROW), status="live")


def _live_row(domain):
    return {"domain": domain, "tier": "bahrain", "weight": 3.0, "categories": ["fragrances"],
            "mechanism": "shopify", "is_shopify": True, "currency": "BHD", "country": "BH",
            "sample_url": "https://www." + DEDUPE_HOST + "/products/p", "priority_rank": 7,
            "status": "live"}


def _seed_row_of(live_row_copy):
    from app.services import merchant_registry as mr

    return mr.build_seed_rows([], [live_row_copy], d09.NOW)[0]


def _stored_row(seed_row, robots_origin):
    row = copy.deepcopy(seed_row)
    row["tos"] = {"verdict": "allowed"}
    row["robots"] = d09._robots(robots_origin)
    return row


def _point_loader(monkeypatch, path):
    """The catalogue loader reads ``path`` with its flag on; the locale-domain memo
    built from the catalogue is cleared."""
    import app.services.source_router as sr
    from app.services import structured_comparison_service as scs

    monkeypatch.setattr(sr, "_CATALOG_DATA_PATH", Path(path))
    monkeypatch.setattr(scs, "_BH_LOCALE_KNOWN_DOMAINS", None)
    monkeypatch.setenv(CATALOG_FLAG, "true")
    return sr


def _use_registry(monkeypatch, registry):
    import app.services.source_router as sr

    monkeypatch.setattr(sr, "SOURCE_REGISTRY", registry)
    monkeypatch.setattr(sr, "_ROUTABLE_MEMO", None)
    monkeypatch.setattr(sr, "_LOOKUP_MEMO", None)
    return sr


# ---------------------------------------------------------------------------
# the checks (every assertion of a row lives here)
# ---------------------------------------------------------------------------

def _check_r01(path):
    row = _the_row(_catalogue_rows(path))
    moved = sorted(k for k in set(row) | set(FROZEN_ROW) if row.get(k, KeyError) != FROZEN_ROW.get(k, KeyError))
    assert row == FROZEN_ROW, "the row moved in keys %r" % moved
    assert row["domain"] == BH_APEX


def _check_r02(path):
    domains = [str(r.get("domain") or "") for r in _catalogue_rows(path) if isinstance(r, dict)]
    www = [d for d in domains if d.startswith("www.")]
    assert www == [], "catalogue domains on a www host: %r" % www
    same = [d for d in domains if d.removeprefix("www.") == BH_APEX]
    assert len(same) == 1, "rows of the host: %r" % same


def _check_r03(path):
    import app.services.source_router as sr
    from app.services import kb_service as kb
    from app.services import merchant_registry as mr

    out = mr.build_seed_rows(list(sr._LITERAL_ROWS), _catalogue_rows(path), d09.NOW)
    mine = [r for r in out if r["host"] == BH_APEX]
    assert len(mine) == 1, "seed rows of the host: %d" % len(mine)
    row = mine[0]
    assert row["status"] == "candidate", row["status"]
    assert len(row["registry"]) == 1
    assert row["registry"][0]["domain"] == BH_APEX
    assert kb._registry_ok(row["registry"], BH_APEX)


def _check_r04(monkeypatch, path):
    sr = _point_loader(monkeypatch, path)
    got = sorted(s.domain for s in sr._load_catalog_rows() if _own_host(s.domain))
    assert got == [], "live catalogue sources on the host: %r" % got
    assert _the_row(_catalogue_rows(path))["status"] == "dead"


def _check_r05(monkeypatch, tmp_path, rows):
    sr = _point_loader(monkeypatch, _write_json(tmp_path / "bh_gcc_sources.json", rows))
    got = [s.domain for s in sr._load_catalog_rows()]
    assert got == [DEDUPE_HOST], "loaded domains: %r" % got


def _check_r06(path):
    rows = [r for r in _catalogue_rows(path) if isinstance(r, dict) and r.get("domain") == OM_HOST]
    assert len(rows) == 1, "rows of the subdomain host: %d" % len(rows)
    for key, want in OM_IDENTITY.items():
        assert rows[0].get(key, KeyError) == want, "subdomain row %s: %r" % (key, rows[0].get(key, KeyError))


def _check_r07(monkeypatch, root):
    """``root`` holds ``data/bh_gcc_sources.json``; D09's own seed helper reads it."""
    _common, fw = d09._mods()
    monkeypatch.setattr(d09, "ROOT", Path(root))
    picked = d09._attr(fw, "select_hosts")(d09._seed_rows())
    hosts = [r["host"] for r, _ in picked]
    assert BH_APEX not in hosts
    assert len(hosts) == 27, len(hosts)
    assert hashlib.sha256("\n".join(hosts).encode("ascii")).hexdigest() == d09.FEED_HOSTS_SHA256


def _check_r08(monkeypatch, tmp_path, live_row_copy):
    sr = _point_loader(monkeypatch, _write_json(tmp_path / "bh_gcc_sources.json", [live_row_copy]))
    loaded = sr._load_catalog_rows()
    assert len(loaded) == 1, "loaded sources: %d" % len(loaded)
    src = loaded[0]
    got = (src.domain, src.tier, src.is_shopify, src.mechanism, src.currency)
    assert got == (BH_APEX, "bahrain", True, "shopify", "BHD"), got
    _use_registry(monkeypatch, list(sr._LITERAL_ROWS) + loaded)
    picked = [s.domain for s in sr.get_shopify_sources_for_category("fragrances") if _in_house(s.domain)]
    assert picked == [BH_APEX], picked


def _check_r09(live_row_copy):
    from app.services import kb_service as kb
    from app.services import merchant_registry as mr

    out = mr.build_seed_rows([], [live_row_copy], d09.NOW)
    assert len(out) == 1, len(out)
    row = out[0]
    got = (row["host"], row["status"], row["country"], row["currency_hint"], row["adapter"], row["platform"])
    assert got == (BH_APEX, "live", "BH", "BHD", "shopify_json", "shopify"), got
    assert [e.get("domain") for e in row["registry"]] == [row["host"]]
    assert kb._registry_ok(row["registry"], row["host"])
    assert row["robots"] == {}


def _check_r10(seed_row):
    from app.services import robots_registry as rr

    plan = rr.probe_plan(seed_row)
    origin = "https://" + BH_WWW
    assert (plan.origin, plan.robots_url) == (origin, origin + "/robots.txt"), plan
    assert plan.probe_urls == [origin + "/", origin + SAMPLE_PATH, origin + "/products.json"], plan.probe_urls
    assert plan.other_origins == [] and plan.mechanism == "shopify", plan


def _check_r11(monkeypatch, tmp_path, stored_row):
    common, fw = d09._mods()
    origin = "https://" + BH_WWW
    routes = {origin + "/products.json": d09._shop_page([d09._shop_product()]),
              origin + "/products/": (404, {}, "")}
    monkeypatch.setenv("FEED_WALKER_CURRENCY_PROBES", "0")
    rig = d09.Rig(monkeypatch, common, merchants=[stored_row], routes=routes)
    rep = tmp_path / "hrb_c1_r11.json"
    assert d09._run(fw, "true", monkeypatch, ["--report", str(rep)]) == 0
    h = d09._host_report(rep, BH_APEX)
    assert rig.fetches and all(u.startswith(origin + "/") for u in rig.urls()), rig.urls()
    assert h["reason"] == "ok" and h["kept"] == 1, (h["reason"], h["kept"])
    assert common.url_gate(stored_row, "https://" + BH_APEX + "/products.json", d09.NOW) == "origin"


def _check_r12(monkeypatch, src):
    import app.services.source_router as sr

    assert src is not None
    reg = list(sr._LITERAL_ROWS) + [src]
    assert sr._registry_row_for_host(BH_WWW, registry=reg) is src
    _use_registry(monkeypatch, reg)
    assert sr.score_source("https://" + BH_WWW + "/en/products/x", "fragrances") == 3.0
    assert sr.registry_tier("https://" + BH_WWW + "/x") == "bahrain"


def _check_r13(descriptors_path, catalogue_path):
    hosts = _descriptors(descriptors_path)["hosts"]
    got = sorted(k for k in hosts if _own_host(k))
    assert got == [], "descriptor keys on the host: %r" % got
    assert "search" not in _the_row(_catalogue_rows(catalogue_path))


def _check_t01(row):
    from app.services import merchant_registry as mr

    with pytest.raises(ValueError, match=r"kb_service\.build_merchant_row refused a seed row"):
        mr.build_seed_rows([], [row], d09.NOW)


# ---------------------------------------------------------------------------
# the rows
# ---------------------------------------------------------------------------

def test_hrb_c1_r01_row_frozen_bare_domain():
    _check_r01(CATALOGUE_PATH)


def test_hrb_c1_r02_no_www_domain_one_row_per_host():
    _check_r02(CATALOGUE_PATH)


def test_hrb_c1_r03_seed_builds_row_bare_candidate():
    _check_r03(CATALOGUE_PATH)


def test_hrb_c1_r04_dead_and_out_of_live_selection(monkeypatch):
    _check_r04(monkeypatch, CATALOGUE_PATH)


def test_hrb_c1_r05_loader_dedupes_bare_and_www(monkeypatch, tmp_path):
    _check_r05(monkeypatch, tmp_path, [_live_row(DEDUPE_HOST), _live_row("www." + DEDUPE_HOST)])


def test_hrb_c1_r06_sibling_row_identity():
    _check_r06(CATALOGUE_PATH)


def test_hrb_c1_r07_reader_hosts_unchanged(monkeypatch):
    _check_r07(monkeypatch, ROOT)


def test_hrb_c1_r08_live_copy_enters_live_selection(monkeypatch, tmp_path):
    _check_r08(monkeypatch, tmp_path, _live_copy())


def test_hrb_c1_r09_live_copy_seed_row_live():
    _check_r09(_live_copy())


def test_hrb_c1_r10_live_copy_probe_plan_on_www_origin():
    _check_r10(_seed_row_of(_live_copy()))


def test_hrb_c1_r11_live_copy_reader_walks_www_origin(monkeypatch, tmp_path):
    from app.services import robots_registry as rr

    seed_row = _seed_row_of(_live_copy())
    _check_r11(monkeypatch, tmp_path, _stored_row(seed_row, rr.probe_plan(seed_row).origin))


def test_hrb_c1_r12_live_copy_host_lookups_find_row(monkeypatch):
    import app.services.source_router as sr

    _check_r12(monkeypatch, sr._row_to_source(_live_copy()))


def test_hrb_c1_r13_no_descriptor_for_the_row():
    _check_r13(DESCRIPTORS_PATH, CATALOGUE_PATH)


def test_hrb_c1_t01_www_domain_refused_by_seed():
    _check_t01(dict(copy.deepcopy(FROZEN_ROW), domain=BH_WWW))
