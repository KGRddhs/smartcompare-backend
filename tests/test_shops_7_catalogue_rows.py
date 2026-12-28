"""SHOPS-7 CATALOGUE-ROWS: twelve more catalogue rows entered as stored candidates, with the reader entries
they can carry, and the walker's two list pins moved with them (11 RED rows, 10 CONTROL rows).

The rows enter through ``data/bh_gcc_source_candidates_round4.json`` (twelve objects appended at indexes 31
to 42: six in the Shopify form, one in the WooCommerce form, three Zid and two Salla objects in the plain
page form) and the generator; the generated file ``data/bh_gcc_sources.json`` carries them with the status
"provider-test-candidate", which the seed stores as "candidate". Two rows are of the Bahrain tier (a Shopify
row and a Store API row); the ten others are plain gcc rows. The five gcc Shopify rows get a line in
``data/shopify_reader_only.json``, the two Salla rows join ``data/salla_reader_list.json``, and the walker's
two list pins move with them (READER_ONLY_ENTRIES, SALLA_LIST_ENTRIES). No switch is added or set.

Rows (RED: fail at base on an AssertionError only; CONTROL: green at base and after the build, each with a
named mutation that turns it red):
  R01  round 4 holds 43 objects; the twelve stand once each at indexes 31 to 42, value for value and in
       the file's key order, and in no other candidate file;
  R02  the generated file holds 393 rows; each new row is frozen value for value, at its frozen index,
       its keys in the generator's order;
  R03  the generator's consolidation emits each new row as frozen and the merge with the prior file keeps
       it a provider-test-candidate;
  R04  the seed builds each as a stored candidate with one catalogue entry (order 1000 + index, its
       mechanism), its country, currency hint, adapter and platform pair (a host on the one banned-host
       list as a stored blocked row);
  R05  the seed's dry-run counts: 435 rows, 308 live, 115 candidate, 12 blocked, 1 collision, 436 entries;
  R06  the seed plan inserts exactly the twelve new hosts, in R04's status, and its updates write only
       seed-owned columns (and the platform pair), never a status;
  R07  each row's robots probe plan: its sample's origin (the www origin for row 385), the sample path, the
       adapter path of rows 133 (/products.json) and 134 (the Store API), none for the ten plain rows;
  R08  the reader-only side file: frozen form, 41 entries, its 36 base entries unchanged (canonical
       digest), the five new entries with their countries; the walker's READER_ONLY_ENTRIES is 41;
  R09  the Salla list: frozen form, 14 hosts, its 12 base hosts unchanged plus the two; each new host's
       row is a plain gcc candidate; the walker's SALLA_LIST_ENTRIES is 14;
  R10  the BH-locale known-domain set grows by exactly the twelve hosts;
  R11  promoted copies of the twelve seed rows, with the reader-only switch and both Salla switches on:
       row 133 picked with its own entry, rows 378, 381, 384, 385 and 392 through the
       reader-only view (shopify, the side file's country), rows 377 and 387 through the Salla list view
       (salla_pages, their own country), the three Zid rows and row 134 not picked; the copies stay
       unchanged. Row 134 stored live and not denied: not picked while the banned-host list holds its
       host, picked with its own entry without that one entry of the list;
  C01  the live catalogue selection is unchanged (275 rows, digest) and holds no new host; with the
       catalogue flag off it is empty;
  C02  the stored-registry decode keeps candidates out of selection and lookup (a host on the banned-host
       list is known to the lookup as a blocked one); its selection equals the code registry's live
       domains minus denied ones;
  C03  the search descriptors are unchanged and name no new host, and no new row carries a search key;
  C04  the whole-file catalogue rules hold (no www domain, lower case, no duplicate) and each new row
       present has an https ASCII sample on its own site, a status other than live and the tier of its
       currency;
  C05  the walker's host list over the D09 seed: 25 hosts (digest) with every switch unset, 58 with the
       reader-only switch on, 35 with both Salla switches on; none of the twelve;
  C06  a stored candidate is never fetched: both per-URL gates answer "not_live" on each frozen row's
       sample and feed address ("denied" for a host on the banned-host list);
  C07  the stored-price step answers "market" for each gcc row's own market and currency and for a
       Bahrain offer at each gcc row, and not "market" for a Bahrain offer at the two Bahrain rows;
  C08  no row other than the twelve changes: the rest dumps to the base file's bytes, the live rows keep
       their order, each new host stands at most once, and the file is the generator's own dump;
  C09  the other candidate data is unchanged: the four candidate files are the only ones, the 31 older
       round-4 objects and the three other rounds keep their canonical digests, and round 4 has LF line
       ends and one final newline;
  C10  neither list names a Zid or Bahrain row of the twelve, a dead row or a row held out by SHOPS-5 or
       SHOPS-6 (the Salla list read as empty while absent).

Rules of this file. Each test is one call of its ``_check_*`` helper, which holds every assertion, so a
mutated input can be handed to the same helper. Hermetic: each test first removes every ENABLE_* variable
and every knob (the HR-a belt) and sets the switches it needs itself through the D09 helper; the walker's
selection runs on rows only (no fetch); the robots plan and the per-URL gates run on rows only. No test
reads the clock or the network, opens a socket or builds a polite fetcher. The module imports the standard
library only: the repository's modules and the two precedent test modules (the HR-a rows, the D09 rig) are
imported inside the checks, and a missing walker name is read with getattr and asserted, so the file
collects at base. The shop hosts appear as data only; no fixture copies a shop page. A failure message
names a catalogue index, a field or a count, never a host. Byte-level reads of repository files go through
``_blob_bytes`` (CRLF folded to LF only on a Windows checkout).
"""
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
SALLA_PATH = DATA / "salla_reader_list.json"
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
SALLA_FLAG = "ENABLE_FEED_WALKER_SALLA"
LIST_FLAG = "ENABLE_FEED_WALKER_SALLA_LIST"
#: the house idiom's word for on (for the catalogue flag and the list switch; the Salla switch's DRY mode)
ON = "true"

#: The twelve new hosts, in the order of their round-4 objects (indexes 31 to 42).
NEW_HOSTS = ("almashoq.com", "asraroud.sa", "bazperfumes.com", "dkhoonemirates.com", "fhkuwait.com",
             "halaperfumesbh.com", "hamdanperfume.com", "kunoozalteeb.com", "lamarperfumes.com", "musk.sa.com",
             "oudhoney.com", "rosegallery.qa")
BAHRAIN_HOSTS = ("halaperfumesbh.com", "hamdanperfume.com")
ZID_HOSTS = ("almashoq.com", "dkhoonemirates.com", "oudhoney.com")
SALLA_TWO = ("asraroud.sa", "musk.sa.com")
#: The side file's five new entries (host -> ISO-2 country): the gcc Shopify rows.
SIDE_FIVE = {"bazperfumes.com": "KW", "fhkuwait.com": "KW", "kunoozalteeb.com": "KW", "lamarperfumes.com": "KW",
             "rosegallery.qa": "QA"}
_SAMPLES = {
    "almashoq.com": "https://almashoq.com/products/%d8%b9%d8%b7%d8%b1-%d9%85%d8%b3%d9%83-%d8%a7%d9%84%d8%b1%d9%85%d8%a7%d9%86",
    "asraroud.sa": "https://asraroud.sa/ar/al-sheikh-men-perfume-asrar-al-oud/p2139200984",
    "bazperfumes.com": "https://bazperfumes.com/products/blanc",
    "dkhoonemirates.com": "https://dkhoonemirates.com/products/Signature-Gold",
    "fhkuwait.com": "https://fhkuwait.com/products/amalia-eau-de-parfum",
    "halaperfumesbh.com": "https://halaperfumesbh.com/products/swiss-arabian-incense-01-extrait-de-parfum-50ml",
    "hamdanperfume.com": "https://hamdanperfume.com/product/spring-edp/",
    "kunoozalteeb.com": "https://kunoozalteeb.com/products/blue-amber-1",
    "lamarperfumes.com": "https://www.lamarperfumes.com/products/adora",
    "musk.sa.com": "https://musk.sa.com/ar/Tawiq%20Perfume/p1039962014",
    "oudhoney.com": "https://oudhoney.com/products/Blue-collection-perfume-spray-40-ml",
    "rosegallery.qa": "https://rosegallery.qa/products/nero-%D9%86%D9%8A%D8%B1%D9%88",
}
_COUNTRY = {"almashoq.com": "KSA", "asraroud.sa": "KSA", "bazperfumes.com": "KW", "dkhoonemirates.com": "KSA",
            "fhkuwait.com": "KW", "halaperfumesbh.com": "BH", "hamdanperfume.com": "BH", "kunoozalteeb.com": "KW",
            "lamarperfumes.com": "KW", "musk.sa.com": "KSA", "oudhoney.com": "KSA", "rosegallery.qa": "QA"}
_CURRENCY = {"almashoq.com": "SAR", "asraroud.sa": "SAR", "bazperfumes.com": "KWD", "dkhoonemirates.com": "SAR",
             "fhkuwait.com": "KWD", "halaperfumesbh.com": "BHD", "hamdanperfume.com": "BHD", "kunoozalteeb.com": "KWD",
             "lamarperfumes.com": "KWD", "musk.sa.com": "SAR", "oudhoney.com": "SAR", "rosegallery.qa": "QAR"}
#: The object form of each row: (platform, mechanism, integration_adapter).
_SHOPIFY_FORM = ("Shopify", "shopify_products_json", "fetch_shopify_price (is_shopify=True)")
_WOO_FORM = ("WooCommerce", "json_api", "fetch_woocommerce_store_api_price (mechanism=json_api, woo_store)")
_ZID_FORM = ("Zid", "curl_jsonld", "fetch_page_price (mechanism=curl, Zid JSON-LD)")
_SALLA_FORM = ("Salla", "curl_jsonld", "fetch_page_price (mechanism=curl, Salla JSON-LD)")
_FORM = {h: _ZID_FORM if h in ZID_HOSTS else _SALLA_FORM if h in SALLA_TWO else
         _WOO_FORM if h == "hamdanperfume.com" else _SHOPIFY_FORM for h in NEW_HOSTS}
#: The key order of a round-4 object (SHOPS-1's nine keys).
CANDIDATE_KEY_ORDER = ["domain", "country", "currency", "categories", "platform", "mechanism",
                       "integration_adapter", "sample_pdp_url", "priority_rank"]
FROZEN_CANDIDATES = {
    h: {"domain": h, "country": _COUNTRY[h], "currency": _CURRENCY[h], "categories": ["fragrances"],
        "platform": _FORM[h][0], "mechanism": _FORM[h][1], "integration_adapter": _FORM[h][2],
        "sample_pdp_url": _SAMPLES[h], "priority_rank": 901}
    for h in NEW_HOSTS
}
FROZEN_R4_INDEX = {h: 31 + i for i, h in enumerate(NEW_HOSTS)}
ROUND4_ROWS = 43
#: The generated row's mechanism and genuine method: the Bahrain Shopify row keeps is_shopify, the Woo row
#: its Store API; the five gcc Shopify rows are demoted to plain rows and the Zid and Salla rows are plain.
_MECHANISM = {h: "shopify" if h == "halaperfumesbh.com" else "woo_store_json" if h == "hamdanperfume.com" else ""
              for h in NEW_HOSTS}
_GENUINE = {h: "shopify_json" if h == "halaperfumesbh.com" else "woo_store_api" if h == "hamdanperfume.com" else
            "page_scrape_jsonld" for h in NEW_HOSTS}
FROZEN_ROWS = {
    h: {"domain": h, "tier": "bahrain" if h in BAHRAIN_HOSTS else "gcc", "weight": 3.0 if h in BAHRAIN_HOSTS else 1.5,
        "categories": ["fragrances"], "mechanism": _MECHANISM[h], "is_shopify": h == "halaperfumesbh.com",
        "is_algolia": False, "is_render_only": False, "currency": _CURRENCY[h], "country": _COUNTRY[h],
        "genuine_method": _GENUINE[h], "sample_url": _SAMPLES[h], "priority_rank": 901,
        "status": "provider-test-candidate"}
    for h in NEW_HOSTS
}
#: The key order of a generated row (``scripts/build_source_registry_data.py:399-416``).
ROW_KEY_ORDER = ["domain", "tier", "weight", "categories", "mechanism", "is_shopify", "is_algolia",
                 "is_render_only", "currency", "country", "genuine_method", "sample_url", "priority_rank",
                 "status"]
FROZEN_INDEX = {"almashoq.com": 375, "asraroud.sa": 377, "bazperfumes.com": 378, "dkhoonemirates.com": 379,
                "fhkuwait.com": 381, "halaperfumesbh.com": 133, "hamdanperfume.com": 134, "kunoozalteeb.com": 384,
                "lamarperfumes.com": 385, "musk.sa.com": 387, "oudhoney.com": 391, "rosegallery.qa": 392}
CATALOGUE_ROWS = 393
SEED_COUNTS = {"rows": 435, "live": 308, "candidate": 115, "blocked": 12, "collisions": 1, "entries": 436}
#: The seed's platform pair: from the mechanism (app/services/merchant_registry.py:95-101, :545-550).
_PLATFORM = {h: ("shopify", "mechanism") if h == "halaperfumesbh.com" else ("woocommerce", "mechanism")
             if h == "hamdanperfume.com" else (None, None) for h in NEW_HOSTS}
#: The adapter endpoint each same-site mechanism adds to the probe plan (app/services/robots_registry.py:134-140).
ADAPTER_PATH = {"shopify": "/products.json", "woo_store_json": "/wp-json/wc/store/products"}
#: What the walker picks with the reader-only switch and both Salla switches on: (entry mechanism, row country).
_PICK = {h: ("shopify", SIDE_FIVE[h]) if h in SIDE_FIVE else ("salla_pages", _COUNTRY[h]) if h in SALLA_TWO
         else (_MECHANISM[h], _COUNTRY[h]) for h in NEW_HOSTS}
#: The address each row's reader would ask for first: the Shopify feed, the Store API, else the sample page.
_FEED_PATH = {h: "/products.json" if h in SIDE_FIVE or h == "halaperfumesbh.com" else "/wp-json/wc/store/products"
              if h == "hamdanperfume.com" else "" for h in NEW_HOSTS}
SIDE_COUNT = 41
#: sha256 of the side file's 36 base entries (canonical: sorted keys, compact, ASCII).
SIDE_OLD_SHA = "e8685a0206531cad9e1613a1841c52507dc52f71bdb35c2fd25f682c0ef80134"
SALLA_COUNT = 14
#: sha256 of the Salla list's 12 base hosts, sorted, one per line.
SALLA_OLD_SHA = "e5048f21c514d54057910c78378d84f8db89cc8b4d2cd1e2c77c7020a32ad436"
#: Rows held out by the relay: SHOPS-5's eight and SHOPS-6's two (hosts).
HELD_OUT_HOSTS = ("sa.ghawali.com", "future.com.kw", "numberc.com", "om.asgharali.com", "om.junaidperfumes.com",
                  "ghawali.com", "khadlaj-perfumes.com", "samawa.ae", "vanilla.sa", "alrehabstore.com")
#: hosts of the walker's selection over the D09 seed: every switch unset / reader-only on / both Salla on
FEED_OFF = 25
FEED_ON = 58
SALLA_ON = 35
MAIN_LIVE_COUNT = 275
MAIN_LIVE_SHA = "dca781938ac802d308d99ee366fd8d82d5a0b6e31efa3f7e1d6c05f8eb1bba03"
DESCRIPTORS_SHA = "cec5f6f97c483ad8efa2c133c49567e1d4d99cbe65035286c155ba439d32e528"
#: sha256 of data/bh_gcc_sources.json at base cb885246 (381 rows, the generator's dump).
BASE_CATALOGUE_SHA = "9872c69935975ecc403a2e1d8632e87b5f07d62ebd78de636c44e401af255e03"
BASE_CATALOGUE_ROWS = 381
ROUND4_OLD_COUNT = 31
#: sha256 of the 31 older round-4 objects at base cb885246 (canonical JSON, one per line).
ROUND4_OLD_SHA = "f00ed35726dbae6cbe02ec57a0fe8df1f7c1c02102e1e95cbb3913a95ac0752b"
OTHER_ROUNDS_SHA = {
    "bh_gcc_source_candidates.json": "02b0e1063af51365fdcafdc8473f39a51bcf82c6c1c8eaba277ece25bfb7c0da",
    "bh_gcc_source_candidates_round2.json": "4c3eabfc07212f8ddb1c120c9a5ee20141a4b1c4da0a0d5038c3f6cec65e8786",
    "bh_gcc_source_candidates_round3.json": "e1f2e1261f32b53905f11fd5157f50c01274904c83a1af83863c1cad836af0d4",
}


# ---------------------------------------------------------------------------
# the precedent modules (imported when a check needs them) and the belt
# ---------------------------------------------------------------------------

def _hra():
    """The HR-a rows' module (its belt removes every ENABLE_* variable and every knob)."""
    return importlib.import_module("tests.test_hra_reader_shop_rows")


def _d09():
    """The D09 rig module (its seed, clock, robots record and switch helper)."""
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


def _origin(host):
    """The origin of the row's sample address (the row's robots probe origin)."""
    parts = urlsplit(_SAMPLES[host])
    return parts.scheme + "://" + parts.netloc


def _feed_url(host):
    return _origin(host) + (_FEED_PATH[host] or urlsplit(_SAMPLES[host]).path)


def _seed_rows(path=None):
    """The seed rows the real seed builds from the literals and the catalogue."""
    import app.services.source_router as sr
    from app.services import merchant_registry as mr

    return mr.build_seed_rows(list(sr._LITERAL_ROWS), _catalogue_rows(path), _d09().NOW)


def _seed_row(rows, host):
    mine = [r for r in rows if r.get("host") == host]
    assert len(mine) == 1, "no seed row for row %d (got %d)" % (FROZEN_INDEX[host], len(mine))
    return mine[0]


def _frozen_seed_row(host, row=None):
    """The seed row the real seed builds from the frozen catalogue row of ``host`` alone."""
    from app.services import merchant_registry as mr

    built = mr.build_seed_rows([], [copy.deepcopy(FROZEN_ROWS[host] if row is None else row)], _d09().NOW)
    assert len(built) == 1, "seed rows for row %d: %d" % (FROZEN_INDEX[host], len(built))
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
    row["robots"] = _d09()._robots(_origin(row["host"]))
    return row


def _switches(monkeypatch, on):
    """The reader-only switch and both Salla switches: those named in ``on`` at ON, the others removed."""
    d09 = _d09()
    for name in (RO_FLAG, SALLA_FLAG, LIST_FLAG):
        d09._set(monkeypatch, name, ON if name in on else None)


# ---------------------------------------------------------------------------
# the checks (every assertion of a row lives here)
# ---------------------------------------------------------------------------

def _check_r01(round4_path, other_paths):
    objs = _candidate_objects(round4_path)
    assert len(objs) == ROUND4_ROWS, "round 4 objects: %d" % len(objs)
    for host in NEW_HOSTS:
        at = FROZEN_R4_INDEX[host]
        idx = [i for i, o in enumerate(objs) if _norm(o.get("domain")) == host]
        assert len(idx) == 1, "round 4 holds %d objects for object %d" % (len(idx), at)
        obj, want = objs[idx[0]], FROZEN_CANDIDATES[host]
        moved = sorted(k for k in set(obj) | set(want) if obj.get(k, KeyError) != want.get(k, KeyError))
        assert obj == want, "object %d moved in keys %r" % (at, moved)
        assert list(obj) == CANDIDATE_KEY_ORDER, "object %d key order moved" % at
        assert idx[0] == at, "object %d stands at index %d" % (at, idx[0])
    for path in other_paths:
        hits = len({_norm(o.get("domain")) for o in _candidate_objects(path)} & set(NEW_HOSTS))
        assert hits == 0, "%s names %d new hosts" % (Path(path).name, hits)


def _check_r02(path):
    rows = _catalogue_rows(path)
    assert len(rows) == CATALOGUE_ROWS, "catalogue rows: %d" % len(rows)
    for host in NEW_HOSTS:
        n = FROZEN_INDEX[host]
        idx = [i for i, r in enumerate(rows) if isinstance(r, dict) and r.get("domain") == host]
        assert len(idx) == 1, "generated rows for row %d: %d" % (n, len(idx))
        row, want = rows[idx[0]], FROZEN_ROWS[host]
        moved = sorted(k for k in set(row) | set(want) if row.get(k, KeyError) != want.get(k, KeyError))
        assert row == want, "generated row %d moved in keys %r" % (n, moved)
        assert idx[0] == n, "row %d stands at index %d" % (n, idx[0])
        assert list(row) == ROW_KEY_ORDER, "row %d key order moved" % n


def _check_r03(path):
    build = importlib.import_module("scripts.build_source_registry_data")
    built = {r["domain"]: r for r in build.consolidate()}
    for host in NEW_HOSTS:
        n = FROZEN_INDEX[host]
        assert host in built, "row %d not emitted" % n
        row, want = built[host], FROZEN_ROWS[host]
        moved = sorted(k for k in set(row) | set(want) if row.get(k, KeyError) != want.get(k, KeyError))
        assert row == want, "emitted row %d moved in keys %r" % (n, moved)
    prior = {r["domain"]: r for r in _catalogue_rows(path)}
    merged = {r["domain"]: r for r in build._merge_prior_verdicts(build.consolidate(), prior)}
    for host in NEW_HOSTS:
        n = FROZEN_INDEX[host]
        assert host in merged, "row %d dropped by the merge" % n
        assert merged[host]["status"] == "provider-test-candidate", "merged row %d status %r" % (
            n, merged[host]["status"])


#: The one of the twelve that the banned-host list holds: its row is stored blocked and never read.
CLOSED_NEW = ("hamdanperfume.com",)


def _is_closed(host):
    return host in CLOSED_NEW


def _off_the_list(monkeypatch, host):
    """The banned-host list without this one entry."""
    from app.services import deny_hosts

    rest = tuple(h for h in deny_hosts.CLOSED_HOSTS if h != host)
    assert len(rest) == len(deny_hosts.CLOSED_HOSTS) - 1, "row %d is not on the list" % FROZEN_INDEX[host]
    monkeypatch.setattr(deny_hosts, "CLOSED_HOSTS", rest)


def _check_r04(rows):
    from app.services import kb_service as kb

    for host in NEW_HOSTS:
        n = FROZEN_INDEX[host]
        row = _seed_row(rows, host)
        got = (row["status"], row["country"], row["currency_hint"], row["adapter"])
        status = "blocked" if _is_closed(host) else "candidate"
        want = (status, _COUNTRY[host], _CURRENCY[host], _GENUINE[host])
        assert got == want, (n, got)
        pair = (row["platform"], row["platform_confidence"])
        assert pair == _PLATFORM[host], (n, pair)
        assert row["robots"] == {} and row["tos"] == {}, "row %d: robots or tos not empty" % n
        assert row["deny"] is _is_closed(host), "row %d: deny %r" % (n, row["deny"])
        assert len(row["registry"]) == 1, "row %d: entries %d" % (n, len(row["registry"]))
        e = row["registry"][0]
        got = (e.get("origin"), e.get("order"), e.get("domain") == host, e.get("mechanism"), e.get("status"))
        want = ("catalog", 1000 + n, True, _MECHANISM[host], "provider-test-candidate")
        assert got == want, (n, got)
        assert kb._registry_ok(row["registry"], host), n


def _check_r05(rows, catalogue_path=None):
    import app.services.source_router as sr
    from app.services import merchant_registry as mr

    got = mr.seed_counts(rows, list(sr._LITERAL_ROWS), _catalogue_rows(catalogue_path))
    assert got == SEED_COUNTS, "seed counts %r" % (got,)


def _check_r06(rows):
    from app.services import merchant_registry as mr

    existing = {r["host"]: copy.deepcopy(r) for r in rows if r["host"] not in NEW_HOSTS}
    inserts, updates = mr.plan_seed(rows, existing)
    hosts = [r["host"] for r in inserts]
    mine = len(set(hosts) & set(NEW_HOSTS))
    assert mine == len(NEW_HOSTS) and len(hosts) == len(NEW_HOSTS), "inserts: %d (%d new)" % (len(hosts), mine)
    for r in inserts:
        want = "blocked" if _is_closed(r["host"]) else "candidate"
        assert r["status"] == want, "insert of row %d: status %r" % (FROZEN_INDEX.get(r["host"], -1), r["status"])
    allowed = set(mr.SEED_OWNED_COLUMNS) | {"platform", "platform_confidence"}
    for _host, payload in updates:
        extra = sorted(set(payload) - allowed)
        assert extra == [], "an update writes %r" % extra
        assert not {"status", "tos", "robots"} & set(payload), "an update writes a status, terms or robots column"


def _check_r07(rows):
    from app.services import robots_registry as rr

    for host in NEW_HOSTS:
        n = FROZEN_INDEX[host]
        plan = rr.probe_plan(_seed_row(rows, host))
        origin = _origin(host)
        mech = _MECHANISM[host]
        assert plan.mechanism == mech, (n, plan.mechanism)
        assert (plan.origin, plan.robots_url) == (origin, origin + "/robots.txt"), (n, "origin")
        want = [origin + "/", _SAMPLES[host]] + ([origin + ADAPTER_PATH[mech]] if mech in ADAPTER_PATH else [])
        assert plan.probe_urls == want, (n, "probe_urls", len(plan.probe_urls))
        assert plan.sample_url == _SAMPLES[host], (n, "sample_url")
        assert plan.other_origins == [], (n, "other_origins", len(plan.other_origins))


def _check_r08(side_path):
    raw = _blob_bytes(side_path)
    assert all(b < 128 for b in raw) and b"\r" not in raw, "the side file is not ASCII with LF line ends"
    assert raw.endswith(b"\n") and not raw.endswith(b"\n\n"), "the side file does not end with one newline"
    obj = json.loads(raw.decode("ascii"))
    frozen = (json.dumps(obj, indent=1, sort_keys=True, ensure_ascii=True) + "\n").encode("ascii")
    assert raw == frozen, "the side file is not in its frozen form"
    hosts = obj.get("hosts") if isinstance(obj, dict) else None
    assert isinstance(hosts, dict), "the side file has no hosts object"
    assert len(hosts) == SIDE_COUNT, "side entries: %d" % len(hosts)
    old = {h: c for h, c in hosts.items() if h not in SIDE_FIVE}
    assert _sha(_canon(old)) == SIDE_OLD_SHA, "a base side entry moved (%d entries)" % len(old)
    wrong = sorted(FROZEN_INDEX[h] for h in SIDE_FIVE if hosts.get(h) != SIDE_FIVE[h])
    assert wrong == [], "rows without their side entry and country: %s" % wrong
    _common, fw = _d09()._mods()
    pinned = getattr(fw, "READER_ONLY_ENTRIES", None)
    assert pinned == SIDE_COUNT, "the walker's READER_ONLY_ENTRIES is %r" % (pinned,)


def _check_r09(list_path, catalogue_path):
    assert Path(list_path).is_file(), "the Salla list is missing"
    raw = _blob_bytes(list_path)
    assert all(b < 128 for b in raw) and b"\r" not in raw, "the Salla list is not ASCII with LF line ends"
    assert raw.endswith(b"\n") and not raw.endswith(b"\n\n"), "the Salla list does not end with one newline"
    obj = json.loads(raw.decode("ascii"))
    frozen = (json.dumps(obj, indent=1, sort_keys=True, ensure_ascii=True) + "\n").encode("ascii")
    assert raw == frozen, "the Salla list is not in its frozen form"
    hosts = obj.get("hosts") if isinstance(obj, dict) else None
    assert isinstance(hosts, list) and hosts == sorted(hosts), "the Salla list's hosts are not a sorted list"
    assert len(hosts) == SALLA_COUNT, "Salla list hosts: %d" % len(hosts)
    old = [h for h in hosts if h not in SALLA_TWO]
    assert _sha("\n".join(old)) == SALLA_OLD_SHA, "a base host of the Salla list moved (%d hosts)" % len(old)
    missing = sorted(FROZEN_INDEX[h] for h in SALLA_TWO if h not in hosts)
    assert missing == [], "rows without their Salla list entry: %s" % missing
    rows = {r.get("domain"): r for r in _catalogue_rows(catalogue_path) if isinstance(r, dict)}
    for host in SALLA_TWO:
        r = rows.get(host) or {}
        got = (r.get("status"), r.get("tier"), r.get("mechanism"), r.get("is_shopify"), r.get("is_render_only"))
        assert got == ("provider-test-candidate", "gcc", "", False, False), (FROZEN_INDEX[host], got)
    _common, fw = _d09()._mods()
    pinned = getattr(fw, "SALLA_LIST_ENTRIES", None)
    assert pinned == SALLA_COUNT, "the walker's SALLA_LIST_ENTRIES is %r" % (pinned,)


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
    assert delta == set(NEW_HOSTS), "known-set delta: %d hosts (%d new)" % (len(delta), len(delta & set(NEW_HOSTS)))
    assert less <= full


def _check_r11(monkeypatch, rows):
    _common, fw = _d09()._mods()
    promoted = {host: _stored_live(_seed_row(rows, host)) for host in NEW_HOSTS}
    before = copy.deepcopy(promoted)
    _switches(monkeypatch, (RO_FLAG, SALLA_FLAG, LIST_FLAG))
    picked = fw.select_hosts([promoted[h] for h in NEW_HOSTS])
    _switches(monkeypatch, ())
    by_host = {}
    for prow, entry in picked:
        by_host.setdefault(prow.get("host"), []).append((prow, entry))
    for host in NEW_HOSTS:
        n = FROZEN_INDEX[host]
        got = by_host.get(host, [])
        if host in ZID_HOSTS or _is_closed(host):
            assert got == [], "row %d (Zid or closed) picked %d times" % (n, len(got))
            continue
        assert len(got) == 1, "row %d picked %d times" % (n, len(got))
        prow, entry = got[0]
        pick = (entry.get("mechanism"), prow.get("country"))
        assert pick == _PICK[host], (n, pick)
        own = entry is promoted[host]["registry"][0]
        assert own == (host in BAHRAIN_HOSTS), "row %d picked with its own entry: %s" % (n, own)
    assert promoted == before, "select_hosts changed a stored copy"
    for host in CLOSED_NEW:
        n = FROZEN_INDEX[host]
        row = dict(promoted[host], deny=False, blocked_reason=None)
        assert fw.select_hosts([row]) == [], "row %d stored without a denial picked" % n
        _off_the_list(monkeypatch, host)
        picked = fw.select_hosts([row])
        got = [(e.get("mechanism"), r.get("country"), e is row["registry"][0]) for r, e in picked]
        assert got == [_PICK[host] + (True,)], (n, got)


def _check_c01(monkeypatch, path):
    d09 = _d09()
    sr = _point_catalogue(monkeypatch, path)
    d09._set(monkeypatch, CATALOG_FLAG, ON)
    domains = [s.domain for s in sr._load_catalog_rows()]
    assert len(domains) == MAIN_LIVE_COUNT, "live catalogue rows: %d" % len(domains)
    hits = len(set(domains) & set(NEW_HOSTS))
    assert hits == 0, "new hosts in the live selection: %d" % hits
    assert _sha("\n".join(domains)) == MAIN_LIVE_SHA, "the live selection moved"
    d09._set(monkeypatch, CATALOG_FLAG, None)
    assert sr._load_catalog_rows() == [], "catalogue rows load with the flag off"


def _check_c02(monkeypatch, rows):
    import app.services.source_router as sr
    from app.services import deny_hosts
    from app.services import merchant_registry as mr

    d = mr._decode(rows, True)
    closed = {host for host in NEW_HOSTS if _is_closed(host)}
    for part, want in (("selection", set()), ("lookup", closed)):  # a banned host is known as one
        hits = {s.domain for s in d[part]} & set(NEW_HOSTS)
        assert hits == want, "new hosts in the decode %s: %d" % (part, len(hits))
    assert all(s.deny and s.status == "blocked" for s in d["lookup"] if s.domain in closed), "a closed row's status"
    left = {s.domain for s in d["selection"]}
    _point_catalogue(monkeypatch, CATALOGUE_PATH)
    _d09()._set(monkeypatch, CATALOG_FLAG, ON)
    right = {s.domain for s in list(sr._LITERAL_ROWS) + sr._load_catalog_rows()}
    right = {x for x in right if not deny_hosts.is_denied_host(x)}
    assert left == right, "decode selection differs: %d only stored, %d only code" % (
        len(left - right), len(right - left))


def _check_c03(descriptors_path, catalogue_path):
    raw = _blob_bytes(descriptors_path)
    assert hashlib.sha256(raw).hexdigest() == DESCRIPTORS_SHA, "the descriptor overlay moved"
    keys = json.loads(raw.decode("utf-8"))["hosts"]
    hits = sum(1 for k in keys for h in NEW_HOSTS if _norm(k) == h or _norm(k).endswith("." + h))
    assert hits == 0, "descriptor keys on new hosts: %d" % hits
    with_search = sorted(FROZEN_INDEX[r["domain"]] for r in _catalogue_rows(catalogue_path)
                         if isinstance(r, dict) and r.get("domain") in NEW_HOSTS and "search" in r)
    assert with_search == [], "new rows with a search key: %s" % with_search


def _check_c04(catalogue_path):
    rows = [r for r in _catalogue_rows(catalogue_path) if isinstance(r, dict)]
    domains = [str(r.get("domain") or "") for r in rows]
    www = [i for i, d in enumerate(domains) if d.startswith("www.")]
    assert www == [], "rows with a www domain: %s" % www
    bad = [i for i, d in enumerate(domains) if "/" in d or ":" in d or d != d.lower()]
    assert bad == [], "rows with a malformed domain: %s" % bad
    stripped = [d.removeprefix("www.") for d in domains]
    assert len(set(stripped)) == len(stripped), "duplicate domains: %d" % (len(stripped) - len(set(stripped)))
    for row in rows:
        host = row.get("domain")
        if host not in NEW_HOSTS:
            continue
        n = FROZEN_INDEX[host]
        sample = str(row.get("sample_url") or "")
        s_host = urlsplit(sample).hostname or ""
        own = s_host == host or s_host.endswith("." + host)
        assert sample.startswith("https://") and sample.isascii() and own, (n, "sample_url")
        assert row.get("status") != "live", (n, "status")
        tier = "bahrain" if row.get("currency") == "BHD" else "gcc"
        assert row.get("tier") == tier, (n, "tier", row.get("tier"))


def _check_c05(monkeypatch, rows):
    d09 = _d09()
    _common, fw = d09._mods()
    for label, on, want in (("unset", (), FEED_OFF), ("reader-only", (RO_FLAG,), FEED_ON),
                            ("Salla", (SALLA_FLAG, LIST_FLAG), SALLA_ON)):
        _switches(monkeypatch, on)
        hosts = [r["host"] for r, _ in fw.select_hosts(rows)]
        hits = len(set(hosts) & set(NEW_HOSTS))
        assert hits == 0, (label, "new hosts in the feed list: %d" % hits)
        assert len(hosts) == want, (label, "feed hosts: %d" % len(hosts))
        if not on:
            assert _sha("\n".join(hosts)) == d09.FEED_HOSTS_SHA256, (label, "the feed host list moved")
    _switches(monkeypatch, ())


def _check_c06(frozen_rows):
    from app.services import live_robots

    d09 = _d09()
    common, _fw = d09._mods()
    for host, row in frozen_rows.items():
        n = FROZEN_INDEX[host]
        stored = copy.deepcopy(_frozen_seed_row(host, row))
        status, want = ("blocked", "denied") if _is_closed(host) else ("candidate", "not_live")
        assert stored["status"] == status, (n, "status", stored["status"])
        stored["tos"] = {"verdict": "allowed"}
        stored["robots"] = d09._robots(_origin(host))
        for url in (_SAMPLES[host], _feed_url(host)):
            got = common.url_gate(stored, url, d09.NOW, require_tos=True)
            assert got == want, (n, "url_gate", got)
            got = live_robots.url_verdict(url, stored, d09.NOW)
            assert got == want, (n, "url_verdict", got)


def _check_c07(frozen_rows):
    from app.services import deny_hosts as dh
    from app.services import price_service as ps
    from app.services import stored_price_fallback as spf

    d09 = _d09()

    def full(host, market, currency):  # every field the step reads, so a dropped check meets an assertion
        return {"id": "invented-offer", "variant_id": "invented-variant", "host": host,
                "url": _origin(host) + "/products/invented-item", "market": market, "currency": currency,
                "rung": "platform_api", "in_stock": True, "lvs": "unknown", "amount": 10.0, "seen": d09.NOW}

    for host in NEW_HOSTS:
        n = FROZEN_INDEX[host]
        shop = _frozen_seed_row(host, frozen_rows[host])
        if host in BAHRAIN_HOSTS:
            got = spf._offer_reason(ps, dh, full(host, "BH", "BHD"), shop, {"now": d09.NOW}, True)
            assert got != "market", (n, "a Bahrain offer at a Bahrain row", got)
            continue
        for market, currency in ((_COUNTRY[host], _CURRENCY[host]), ("BH", "BHD")):
            got = spf._offer_reason(ps, dh, full(host, market, currency), shop, {"now": d09.NOW}, True)
            assert got == "market", (n, market, currency, got)


def _check_c08(path):
    raw = _blob_bytes(path)
    rows = json.loads(raw.decode("utf-8"))
    assert json.dumps(rows, indent=1, ensure_ascii=False).encode("utf-8") == raw, (
        "the catalogue is not the generator's dump")
    for host in NEW_HOSTS:
        k = sum(1 for r in rows if isinstance(r, dict) and r.get("domain") == host)
        assert k <= 1, "catalogue rows for row %d: %d" % (FROZEN_INDEX[host], k)
    live = [r.get("domain") for r in rows if isinstance(r, dict) and r.get("status") == "live"]
    assert len(live) == MAIN_LIVE_COUNT, "live rows: %d" % len(live)
    assert _sha("\n".join(live)) == MAIN_LIVE_SHA, "the live rows or their order moved"
    rest = _without_new_rows(rows)
    assert len(rows) - len(rest) <= len(NEW_HOSTS), "new rows: %d" % (len(rows) - len(rest))
    assert len(rest) == BASE_CATALOGUE_ROWS, "rows other than the new ones: %d" % len(rest)
    dumped = json.dumps(rest, indent=1, ensure_ascii=False).encode("utf-8")
    assert hashlib.sha256(dumped).hexdigest() == BASE_CATALOGUE_SHA, "an existing catalogue row moved"


def _check_c09(data_dir):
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


def _check_c10(side_path, list_path, catalogue_path):
    side = json.loads(_blob_bytes(side_path).decode("ascii")).get("hosts") or {}
    listed = set()
    if Path(list_path).is_file():
        listed = {str(h).strip().lower() for h in json.loads(_blob_bytes(list_path).decode("ascii")).get("hosts") or []}
    named = {_norm(h) for h in side} | listed
    wrong = sorted(FROZEN_INDEX[h] for h in ZID_HOSTS + BAHRAIN_HOSTS if h in named)
    assert wrong == [], "Zid or Bahrain rows of the twelve on a list: %s" % wrong
    rows = [r for r in _catalogue_rows(catalogue_path) if isinstance(r, dict)]
    dead = [i for i, r in enumerate(rows) if r.get("status") == "dead" and _norm(r.get("domain")) in named]
    assert dead == [], "dead rows on a list: %s" % dead
    held = len(set(HELD_OUT_HOSTS) & named)
    assert held == 0, "%d rows held out by SHOPS-5 or SHOPS-6 on a list" % held


# ---------------------------------------------------------------------------
# the rows
# ---------------------------------------------------------------------------

def test_shops_7_r01_candidate_objects_in_round4(monkeypatch):
    _belt(monkeypatch)
    _check_r01(ROUND4_PATH, [p for p in _candidate_files() if p.name != ROUND4_PATH.name])


def test_shops_7_r02_generated_rows_frozen(monkeypatch):
    _belt(monkeypatch)
    _check_r02(CATALOGUE_PATH)


def test_shops_7_r03_rebuild_emits_the_rows(monkeypatch):
    _belt(monkeypatch)
    _check_r03(CATALOGUE_PATH)


def test_shops_7_r04_seed_rows_are_candidates(monkeypatch):
    _belt(monkeypatch)
    _check_r04(_seed_rows())


def test_shops_7_r05_seed_counts(monkeypatch):
    _belt(monkeypatch)
    _check_r05(_seed_rows())


def test_shops_7_r06_seed_plan_inserts_only_new_hosts(monkeypatch):
    _belt(monkeypatch)
    _check_r06(_seed_rows())


def test_shops_7_r07_probe_plans(monkeypatch):
    _belt(monkeypatch)
    _check_r07(_seed_rows())


def test_shops_7_r08_side_file_five_entries(monkeypatch):
    _belt(monkeypatch)
    _check_r08(SIDE_PATH)


def test_shops_7_r09_salla_list_two_entries(monkeypatch):
    _belt(monkeypatch)
    _check_r09(SALLA_PATH, CATALOGUE_PATH)


def test_shops_7_r10_bh_locale_known_set_delta(monkeypatch, tmp_path):
    _belt(monkeypatch)
    _check_r10(monkeypatch, tmp_path, CATALOGUE_PATH)


def test_shops_7_r11_promoted_rows_reach_their_readers(monkeypatch):
    _belt(monkeypatch)
    _check_r11(monkeypatch, _seed_rows())


def test_shops_7_c01_live_selection_unchanged(monkeypatch):
    _belt(monkeypatch)
    _check_c01(monkeypatch, CATALOGUE_PATH)


def test_shops_7_c02_stored_decode_skips_candidates(monkeypatch):
    _belt(monkeypatch)
    _check_c02(monkeypatch, _seed_rows())


def test_shops_7_c03_no_descriptor_for_new_hosts(monkeypatch):
    _belt(monkeypatch)
    _check_c03(DESCRIPTORS_PATH, CATALOGUE_PATH)


def test_shops_7_c04_catalogue_rules_hold(monkeypatch):
    _belt(monkeypatch)
    _check_c04(CATALOGUE_PATH)


def test_shops_7_c05_feed_hosts_unchanged(monkeypatch):
    _belt(monkeypatch)
    _check_c05(monkeypatch, _d09()._seed_rows())


def test_shops_7_c06_candidate_never_fetched(monkeypatch):
    _belt(monkeypatch)
    _check_c06(copy.deepcopy(FROZEN_ROWS))


def test_shops_7_c07_gcc_offers_never_served(monkeypatch):
    _belt(monkeypatch)
    _check_c07(copy.deepcopy(FROZEN_ROWS))


def test_shops_7_c08_existing_rows_byte_identical(monkeypatch):
    _belt(monkeypatch)
    _check_c08(CATALOGUE_PATH)


def test_shops_7_c09_other_candidate_data_unchanged(monkeypatch):
    _belt(monkeypatch)
    _check_c09(DATA)


def test_shops_7_c10_lists_hold_no_wrong_row(monkeypatch):
    _belt(monkeypatch)
    _check_c10(SIDE_PATH, SALLA_PATH, CATALOGUE_PATH)
