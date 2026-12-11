"""SHOPS-5 READER-ONLY ROWS: nine more catalogue rows on the reader-only Shopify list (4 RED rows,
5 CONTROL rows).

The nine rows are elements 187, 188, 190, 197, 198, 248, 253, 287 and 371 of
``data/bh_gcc_sources.json``: live plain catalogue rows of the gcc tier (mechanism "", not
is_shopify, not render-only, genuine method page_scrape_jsonld, fragrances). Each gets one line in
``data/shopify_reader_only.json`` (host -> ISO-2 country), so that with
ENABLE_FEED_WALKER_SHOPIFY_READER_ONLY on the nightly reader walks it as a Shopify view once its
stored row holds the terms verdict and passes the base gates. The countries of rows 248, 253, 287
and 371 are their candidates' written ones; rows 187, 188, 190, 197 and 198, whose candidates write
none, carry the country the relay ruled. The eight rows held out by the relay get no line. No code
changes, no switch is added, and no catalogue, candidate or overlay byte changes.

Rows (RED: fail at base on an AssertionError only; CONTROL: green at base and after the build,
each with a named mutation that turns it red):
  R01  the side file holds its 27 base entries unchanged (canonical digest) and the nine exactly,
       each with its country, and SHOPS-7's five (SHOPS7_ENTRIES) set aside: 41 entries;
  R02  each of the nine rows is a live plain gcc catalogue row with fragrances, and its host is a
       side entry;
  R03  with the reader-only switch on, the walker's selection over the D09 seed picks 61 hosts:
       each of the nine once, as a Shopify entry with its side-file country, the picked row a copy
       and every stored row and entry unchanged;
  R04  with the switch on and the nine seed rows without a terms verdict, each host ends "tos" and
       the D09 rig records no request;
  C01  with the switch unset or off in any spelling, the selection over the seed is the 27 feed
       hosts (count and digest) and holds none of the nine;
  C02  no held-out row's host is a side entry, and every side entry is one of the 27 base entries
       or one of the nine with its country, SHOPS7_ENTRIES set aside (a subset, so green at base);
  C03  the catalogue, the four candidate files and the descriptor overlay keep their base digests;
       275 live rows (count and digest);
  C04  the side file is in the frozen form (ASCII, LF, one final newline, keys about and hosts,
       indent 1, sorted keys);
  C05  the stored-offer serve refuses offers of the nine rows' (country, currency) pairs and serves
       a Bahrain offer (the shape of tests/test_shops_2_reader_only.py's c08).

Rules of this file. Each test removes every ENABLE_* variable and every knob first (the HR-a belt)
and sets the switches it needs itself. Hermetic: the walker runs on the D09 rig (fake fetch, SSRF
validator, sleep, clock and in-memory client) over the D09 seed, which the real seed code builds
from the repository's catalogue; no test opens a socket. The module imports the standard library
only: the repository's modules and the precedent test modules are imported inside the rows. Hosts
stand only as data constants; no fixture copies a shop page. A failure message names a row index,
a field, a count, a file name or a spelling, never a host: lists that hold hosts are made into row
indexes, counts or digests before an assertion, no helper that asserts takes a host argument, and
the walker's per-host log lines are kept out of the captured log. Byte-level reads of repository
files go through ``_blob_bytes`` (CRLF folded to LF only on a Windows checkout). The counts 27 and
61 are hosts of the D09 seed built from the repository's files, not counts of the live store.
"""
import hashlib
import importlib
import json
import logging
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
SIDE_PATH = DATA / "shopify_reader_only.json"
CATALOGUE_PATH = DATA / "bh_gcc_sources.json"
RO_FLAG = "ENABLE_FEED_WALKER_SHOPIFY_READER_ONLY"
#: the house idiom's word for on (for ENABLE_FEED_WALKER it is the DRY mode)
SWITCH_ON = "true"
#: the walker's loggers (D09's G2_LOGGERS): kept at WARNING while a walk runs over the nine rows
WALKER_LOGGERS = ("cron_feed_walker", "kb_seed_common")

#: The nine rows of this unit: (index in data/bh_gcc_sources.json, host, ISO-2 country of the side
#: file). 248, 253, 287 and 371: the candidate's written country; 187, 188, 190, 197 and 198, whose
#: candidates write none: the country the relay ruled.
NINE_ROWS = (
    (187, "rasasistore.com", "AE"),
    (188, "ardalzaafaranshop.com", "AE"),
    (190, "swissarabian.com", "AE"),
    (197, "parisgallery.ae", "AE"),
    (198, "albayanperfumes.com", "SA"),
    (248, "omanluxury.store", "OM"),
    (253, "mhgboutique.com", "QA"),
    (287, "myperfumes.ae", "AE"),
    (371, "letoile.ae", "AE"),
)
ROWS = tuple(idx for idx, _host, _code in NINE_ROWS)
NINE = {host: code for _idx, host, code in NINE_ROWS}
ROW_OF = {host: idx for idx, host, _code in NINE_ROWS}
#: The eight rows held out by the relay: (index, host). None gets a side entry.
HELD_OUT = (
    (203, "sa.ghawali.com"),
    (226, "future.com.kw"),
    (235, "numberc.com"),
    (236, "om.asgharali.com"),
    (237, "om.junaidperfumes.com"),
    (274, "ghawali.com"),
    (278, "khadlaj-perfumes.com"),
    (293, "samawa.ae"),
)
#: SHOPS-7: the side entries of its five new candidate rows (host -> ISO-2 country), set aside like the
#: nine wherever the 27 base entries are compared.
SHOPS7_ENTRIES = {"bazperfumes.com": "KW", "fhkuwait.com": "KW", "kunoozalteeb.com": "KW",
                  "lamarperfumes.com": "KW", "rosegallery.qa": "QA"}
#: sha256 of the side file's 27 entries at base 27b51ee3 (canonical: sorted keys, compact, ASCII;
#: the value of tests/test_shops_2_reader_only.py's ENTRIES_SHA256 at that base).
OLD_ENTRIES_SHA = "231629302e94948b5561466bb526328f9c366010c06b1dfa52c06e2b9181dd6c"
OLD_COUNT = 27
ENTRY_COUNT = 41
#: hosts of the walker's selection over the D09 seed: switch unset or off / switch on
FEED_OFF = 27
FEED_ON = 61
#: sha256 of each file's bytes at base 27b51ee3 (LF line ends): the catalogue, the four candidate
#: files and the descriptor overlay (the catalogue's and round 4's recorded again by SHOPS-7).
BASE_DATA_SHA = {
    "bh_gcc_sources.json": "880e7fa635c628ff42f814fb62bbcc6192d3d71e2908410952425c4074437a56",
    "bh_gcc_source_candidates.json": "be3947092ed110f05c73ff606c90ed53c8a8ca2c7fa8e4b79ee79458057ed7e1",
    "bh_gcc_source_candidates_round2.json": "6119dd9d5365f7e02ec7b9e96def75ee3fd49d5695f93bcebba84431115b63b3",
    "bh_gcc_source_candidates_round3.json": "369601f15a492968370699c331f7ddd3b4b2d6aae289fb780a8aae9deac695d6",
    "bh_gcc_source_candidates_round4.json": "9924169838a6046b7a15bc25d59ece32372a184bfd6a9bb12267c0e10e5b9413",
    "search_descriptors.json": "cec5f6f97c483ad8efa2c133c49567e1d4d99cbe65035286c155ba439d32e528",
}
LIVE_COUNT = 275
LIVE_SHA = "dca781938ac802d308d99ee366fd8d82d5a0b6e31efa3f7e1d6c05f8eb1bba03"
#: C05: the nine rows' (side-file country, catalogue currency) pairs
PAIRS = (("AE", "AED"), ("SA", "SAR"), ("OM", "OMR"), ("QA", "QAR"), ("AE", "USD"))
#: C05: the name the S18 module gives a default at its first import
S18_DEFAULT_NAME = "OPENAI_API_KEY"


# ---------------------------------------------------------------------------
# the precedent modules (imported when a row needs them) and the belt
# ---------------------------------------------------------------------------

def _hra():
    """The HR-a rows' module (its belt removes every ENABLE_* variable and every knob)."""
    return importlib.import_module("tests.test_hra_reader_shop_rows")


def _d09():
    """The D09 rig module (fake fetch, clock, client and seed)."""
    return importlib.import_module("tests.test_s81_d09_feed_walker")


def _belt(monkeypatch):
    """The HR-a belt: every ENABLE_* variable and every knob removed first."""
    _hra()._clean_env(monkeypatch)


def _s18(monkeypatch):
    """The S18 serve rig of SHOPS-2's c08. As in tests/test_shops_4_catalogue_rows.py's C08: the
    S18 module gives S18_DEFAULT_NAME a default at its first import, so an absent name is first
    recorded as absent through monkeypatch (set empty and removed at once), and a default set
    during the row leaves with it."""
    if S18_DEFAULT_NAME not in os.environ:
        monkeypatch.setenv(S18_DEFAULT_NAME, "")
        monkeypatch.delenv(S18_DEFAULT_NAME)
    return importlib.import_module("tests.test_s81_s18_kb_first_serve")


# ---------------------------------------------------------------------------
# inputs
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


def _canon(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _side_hosts():
    """The side file's host -> country map ({} when the file holds no such map)."""
    data = json.loads(SIDE_PATH.read_text(encoding="utf-8"))
    hosts = data.get("hosts") if isinstance(data, dict) else None
    return hosts if isinstance(hosts, dict) else {}


def _catalogue_rows():
    return json.loads(CATALOGUE_PATH.read_text(encoding="utf-8"))


def _rows_sha(rows):
    """A digest of a list of stored rows (to see that a selection changed none of them)."""
    return _sha(json.dumps(rows, sort_keys=True, default=str, ensure_ascii=True))


# ---------------------------------------------------------------------------
# RED rows (fail at base on their own assertion)
# ---------------------------------------------------------------------------

def test_shops_5_r01_side_file_holds_the_nine(monkeypatch):
    _belt(monkeypatch)
    hosts = _side_hosts()
    rest = {h: c for h, c in hosts.items() if h not in NINE and h not in SHOPS7_ENTRIES}
    n = len(rest)
    assert n == OLD_COUNT, "side entries other than the nine: %d, want %d" % (n, OLD_COUNT)
    digest = _sha(_canon(rest))
    assert digest == OLD_ENTRIES_SHA, "the 27 base entries moved"
    absent = sorted(ROW_OF[h] for h in NINE if hosts.get(h) != NINE[h])
    assert not absent, "rows without their side entry and country: %s" % absent
    n = len(hosts)
    assert n == ENTRY_COUNT, "side entries: %d, want %d" % (n, ENTRY_COUNT)


def test_shops_5_r02_rows_are_plain_gcc_rows_on_the_list(monkeypatch):
    _belt(monkeypatch)
    rows = _catalogue_rows()
    hosts = _side_hosts()
    bad = []
    for idx, host, _code in NINE_ROWS:
        row = rows[idx] if isinstance(rows, list) and idx < len(rows) else None
        if not isinstance(row, dict) or row.get("domain") != host:
            bad.append((idx, "domain"))
            continue
        for field, want in (("status", "live"), ("tier", "gcc"), ("mechanism", ""),
                            ("genuine_method", "page_scrape_jsonld")):
            if row.get(field) != want:
                bad.append((idx, field))
        for field in ("is_shopify", "is_render_only"):
            if row.get(field) is not False:
                bad.append((idx, field))
        cats = row.get("categories")
        if not (isinstance(cats, list) and "fragrances" in cats):
            bad.append((idx, "categories"))
    assert not bad, "rows (index, field) that are not live plain gcc rows: %s" % bad
    missing = [idx for idx, host, _code in NINE_ROWS if host not in hosts]
    assert not missing, "rows whose host is not a side entry: %s" % missing


def test_shops_5_r03_switch_on_views_the_nine(monkeypatch):
    _belt(monkeypatch)
    d09 = _d09()
    _common, fw = d09._mods()
    d09._set(monkeypatch, RO_FLAG, SWITCH_ON)
    seed = d09._seed_rows()
    stored = {r.get("host"): r for r in seed if isinstance(r, dict)}
    before = _rows_sha(seed)
    picked = fw.select_hosts(seed)
    after = _rows_sha(seed)
    n = len(picked)
    assert n == FEED_ON, "hosts picked with the switch on: %d, want %d" % (n, FEED_ON)
    found = {}
    for prow, entry in picked:
        found.setdefault(prow.get("host"), []).append((prow, entry))
    bad = []
    for idx, host, code in NINE_ROWS:
        got = found.get(host, [])
        if len(got) != 1:
            bad.append((idx, "picked %d times" % len(got)))
            continue
        prow, entry = got[0]
        if entry.get("mechanism") != "shopify":
            bad.append((idx, "mechanism"))
        if prow.get("country") != code:
            bad.append((idx, "country"))
        if prow is stored.get(host):
            bad.append((idx, "the stored row itself"))
    assert not bad, "rows (index, finding) of the switch-on selection: %s" % bad
    same = after == before
    assert same, "the selection changed a stored row or entry"


def test_shops_5_r04_no_terms_verdict_no_request(monkeypatch, tmp_path, caplog):
    _belt(monkeypatch)
    for name in WALKER_LOGGERS:  # their per-host lines carry the host: kept out of the captured log
        caplog.set_level(logging.WARNING, logger=name)
    d09 = _d09()
    common, fw = d09._mods()
    d09._set(monkeypatch, RO_FLAG, SWITCH_ON)
    nine = [{k: v for k, v in r.items() if k != "tos"} for r in d09._seed_rows()
            if isinstance(r, dict) and r.get("host") in NINE]
    n = len(nine)
    assert n == len(ROWS), "seed rows of the nine: %d, want %d" % (n, len(ROWS))
    rig = d09.Rig(monkeypatch, common, merchants=nine)
    rep = Path(tmp_path) / "r04.json"
    code = d09._run(fw, SWITCH_ON, monkeypatch, ["--report", str(rep)])
    assert code == 0, "the walker did not return 0"
    reasons = {h.get("host"): h.get("reason") for h in d09._report(rep).get("hosts") or []}
    not_tos = sorted(ROW_OF[h] for h in NINE if reasons.get(h) != "tos")
    assert not not_tos, "rows that did not end tos: %s" % not_tos
    n = len(rig.fetches)
    assert n == 0, "requests recorded: %d" % n


# ---------------------------------------------------------------------------
# CONTROL rows (green at base and after the build)
# ---------------------------------------------------------------------------

def test_shops_5_c01_switch_off_selection_unchanged(monkeypatch):
    _belt(monkeypatch)
    d09 = _d09()
    _common, fw = d09._mods()
    seed = d09._seed_rows()
    for value in d09.OFF_SPELLINGS:
        d09._set(monkeypatch, RO_FLAG, value)
        hosts = [prow.get("host") for prow, _entry in fw.select_hosts(seed)]
        n = len(hosts)
        assert n == FEED_OFF, "spelling %r: %d hosts, want %d" % (value, n, FEED_OFF)
        digest = _sha("\n".join(hosts))
        assert digest == d09.FEED_HOSTS_SHA256, "spelling %r: the feed host list moved" % (value,)
        nine = sorted(ROW_OF[h] for h in hosts if h in NINE)
        assert not nine, "spelling %r: rows of the nine picked: %s" % (value, nine)


def test_shops_5_c02_held_out_rows_absent_and_entries_known(monkeypatch):
    _belt(monkeypatch)
    hosts = _side_hosts()
    held = sorted(idx for idx, host in HELD_OUT if host in hosts)
    assert not held, "held-out rows with a side entry: %s" % held
    rest = {h: c for h, c in hosts.items() if h not in NINE and h not in SHOPS7_ENTRIES}
    digest = _sha(_canon(rest))
    assert digest == OLD_ENTRIES_SHA, "a side entry is neither one of the 27 base entries nor one of the nine"
    recoded = sorted(ROW_OF[h] for h in NINE if h in hosts and hosts[h] != NINE[h])
    assert not recoded, "rows whose side entry carries another country: %s" % recoded


def test_shops_5_c03_catalogue_candidates_overlay_unchanged(monkeypatch):
    _belt(monkeypatch)
    moved = sorted(name for name, want in BASE_DATA_SHA.items()
                   if hashlib.sha256(_blob_bytes(DATA / name)).hexdigest() != want)
    assert not moved, "data files that moved: %s" % moved
    live = [r.get("domain") for r in _catalogue_rows() if isinstance(r, dict) and r.get("status") == "live"]
    n = len(live)
    assert n == LIVE_COUNT, "live catalogue rows: %d, want %d" % (n, LIVE_COUNT)
    digest = _sha("\n".join(live))
    assert digest == LIVE_SHA, "the live rows or their order moved"


def test_shops_5_c04_side_file_frozen_form(monkeypatch):
    _belt(monkeypatch)
    raw = _blob_bytes(SIDE_PATH)
    ascii_only = all(b < 128 for b in raw)
    assert ascii_only, "side file is not ASCII"
    has_cr = b"\r" in raw
    assert not has_cr, "side file holds a CR"
    one_newline = raw.endswith(b"\n") and not raw.endswith(b"\n\n")
    assert one_newline, "side file does not end with exactly one newline"
    obj = json.loads(raw.decode("ascii"))
    keys = sorted(obj) if isinstance(obj, dict) else None
    assert keys == ["about", "hosts"], "side file keys: %s" % keys
    frozen = raw == (json.dumps(obj, indent=1, sort_keys=True, ensure_ascii=True) + "\n").encode("ascii")
    assert frozen, "side file is not in the frozen form (indent 1, sorted keys, final newline)"


def test_shops_5_c05_offers_of_the_nine_pairs_never_served(monkeypatch):
    _belt(monkeypatch)
    s18 = _s18(monkeypatch)
    pid = s18._pid(s18.P0)
    refused = [s18._offer(pid, s18.PDP_A, s18.HOST_A, market=m, currency=c) for m, c in PAIRS]
    out = s18._classify(s18._card(s18.P0, offers=refused))
    assert out["price"] is None, "an offer of a pair of the nine was served"
    assert out["price_state"] == "none", "price_state %s" % out["price_state"]
    n = len(out.get("candidates") or [])
    assert n == 0, "%d offers of a pair of the nine are candidates" % n
    bh = s18._offer(pid, s18.PDP_A, s18.HOST_A, amount=19.5, market="BH", currency="BHD")
    out = s18._classify(s18._card(s18.P0, offers=refused + [bh]))
    served = out["price"] is not None and out["price"]["amount"] == 19.5
    assert served, "the BH offer was not the one served"
    n = len(out.get("candidates") or [])
    assert n == 1, "candidates %d, want 1" % n
    rows = _catalogue_rows()
    pairs = sorted({(code, rows[idx].get("currency")) for idx, _host, code in NINE_ROWS})
    same = pairs == sorted(set(PAIRS))
    assert same, "PAIRS are not the nine rows' (country, currency) pairs"
