"""SHOPS-8: a Zid reader list read only by the nightly walker, behind a new switch, with its entry count
pinned in the walker (9 RED rows, 8 CONTROL rows).

data/zid_reader_list.json names the hosts of 3 catalogue rows (ZID_ROWS, by index: plain gcc rows whose
fragrance entry has no mechanism, the Zid rows of unit SHOPS-7). With ENABLE_FEED_WALKER_ZID_LIST on (the
house idiom; read once per run in select_hosts, and only while ENABLE_FEED_WALKER_ZID is not off) a listed
live row is walked by the Zid reader with a copy of its entry whose mechanism is zid; the stored row, its
entry and the catalogue are never changed, and the base gates (live, terms verdict, currency, robots
record) apply as to every host. One INFO line per run gives the hosts loaded from the list, the count
pinned in the walker (ZID_LIST_ENTRIES) and the hosts picked. With the list switch unset or off in any
spelling, or the Zid reader off, the selection, the requests, the rows, the report and the log lines are
today's and the list is never read. Catalogue row 208 (NOT_IN_UNIT) is not in this unit.

Rows (RED: fail at base on an AssertionError only; CONTROL: green at base and after the build; every row
has a named mutant inside the area):
  R01 the list file: ASCII, LF, one final newline, its frozen JSON form, keys about and hosts, an about
      text naming no catalogue host, hosts = the 3 hosts of ZID_ROWS, sorted;
  R02 each listed host is the host of one ZID_ROWS row (not dead, mechanism "", fragrances, not
      render-only, not is_shopify, its first candidate object naming the platform Zid), and the listed
      set is those 3;
  R03 both Zid switches on (the reader dry, then apply), a tmp list of invented hosts: an invented "" row
      is picked once with entry mechanism zid and its own country, the stored rows and entries unchanged;
      a listed salla_api row, a listed Woo row and a listed zid row keep their own entries (the zid row
      not counted); an is_shopify row, a literal row, an electronics row and a render-only row are not
      picked;
  R04 the Zid reader, the list switch and the walker dry: a listed "" row at RDR-ZID's invented host is
      walked by the Zid reader on its invented routes (the expected URLs, reason ok, the dry counts, no
      table written);
  R05 the base gates for listed rows, each change made on the built row: no terms verdict -> tos, a
      candidate row is not picked, no robots record -> no_record, no currency -> currency_unknown, each
      with no request;
  R06 one INFO record per run "[FEED_WALKER] zid_list loaded=<n> pinned=<ZID_LIST_ENTRIES> picked=<p>"
      (the walk goes on although the two counts differ), none with the list switch unset, and exactly one
      walker logger call for it (constant format, %s / %d only, no keyword);
  R07 the deploy file watches the list file once, after the Salla list and before the Zid reader; the
      original patterns keep their order; the cleaner stays after the Zid reader and before the deploy
      file;
  R08 both Zid switches on, the committed list over the D09 seed: SEED_ZID hosts (FEED_HOSTS_SHA256); with
      the seed's candidate rows of ZID_ROWS replaced by promoted copies, PROMOTED hosts, each of the 3 once
      with entry mechanism zid and its catalogue country;
  R09 the committed list's entry count (the items of its "hosts" list) equals the walker's
      ZID_LIST_ENTRIES;
  C01 the list switch unset or off in any spelling, the Zid reader unset, dry or apply: the selection
      over the seed and a listed invented row is the seed's (27 hosts, FEED_HOSTS_SHA256) and the list's
      loader is never called;
  C02 the committed list (read as empty while absent) names no host of the Salla list, of the Shopify
      side file, of a dead row or of NOT_IN_UNIT's row, and only hosts of ZID_ROWS;
  C03 the Zid reader unset or off in any spelling, the list switch on: a listed "" row is not picked and
      gets no request, and the list's loader is never called;
  C04 an unlisted invented "" row is not picked, with no request and no reader import, the Zid reader
      unset, dry or apply, the list switch on;
  C05 both switches on, a broken list (missing, not JSON, hosts as an object, only non-strings, empty) is
      read as empty: the selection equals the one with the list switch unset;
  C06 no live-path change: select_hosts leaves every input row and entry as it was; the 3 rows'
      catalogue objects keep ROWS_SHA; no app file names the list file or the switch, and among the
      scripts only the walker does;
  C07 with the reader-only switch and both Salla switches on, the reader-only and Salla-list views over
      the seed are the same with both Zid switches on as with them off;
  C08 a whole dry run with the list switch unset or off in any spelling and the Zid reader dry: the seed
      plus a listed invented row gives the report bytes, the requested URLs and the walker log lines of
      the seed alone, and no URL of the invented host.

Rules of this file. Each row removes every ENABLE_* variable and every knob first (the HR-a belt, and
RDR-ZID's two knobs) and sets the switches it needs itself through the D09 helper; nothing is taken from
the real environment. Hermetic: the walker runs on the D09 rig (fake fetch, SSRF validator, sleep, clock
and in-memory client); no row opens a socket, builds or replaces the walker's polite fetch class, or calls
get on such an object. Every invented walker fixture is under the reserved name example.test (and
RDR-ZID's invented pages and routes); R08, C01 and C05 to C08 use the D09 seed as D09 r03 does.
The 3 hosts stand here only as data constants: a failure message names a row index, a field, a count, a
file name or an invented host, never a real host, and comparisons that hold real hosts are made into a
boolean, a count or a digest before the assertion. The module imports the standard library only; the
repository's modules and the precedent test modules are imported inside the rows, a missing walker name
is caught and asserted, and a new walker name is set with raising=False, so the file collects at base.
Byte-level reads of repository files go through ``_blob_bytes`` (CRLF folded to LF only on a Windows
checkout).
"""
import ast
import copy
import hashlib
import importlib
import json
import logging
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIST_REL = "data/zid_reader_list.json"
LIST_PATH = ROOT / "data" / "zid_reader_list.json"
CATALOGUE = ROOT / "data" / "bh_gcc_sources.json"
SIDE_PATH = ROOT / "data" / "shopify_reader_only.json"
SALLA_LIST_PATH = ROOT / "data" / "salla_reader_list.json"
#: the candidate files, read in the order of their sorted names (each a JSON list of objects)
CANDIDATE_GLOB = "bh_gcc_source_candidates*.json"
DEPLOY = ROOT / "railway.feedwalker.json"
LIST_FLAG = "ENABLE_FEED_WALKER_ZID_LIST"
ZID_FLAG = "ENABLE_FEED_WALKER_ZID"
RO_FLAG = "ENABLE_FEED_WALKER_SHOPIFY_READER_ONLY"
SALLA_FLAG = "ENABLE_FEED_WALKER_SALLA"
SALLA_LIST_FLAG = "ENABLE_FEED_WALKER_SALLA_LIST"
#: the house idiom's word for on (for ENABLE_FEED_WALKER and the Zid switch it is the DRY mode)
ON = "true"
#: the Zid switch's APPLY mode
APPLY = "apply"
READER_MODULE = "scripts.feed_reader_zid"
#: the walker's logger (scripts/cron_feed_walker.py: logging.getLogger("cron_feed_walker"))
LOGGER = "cron_feed_walker"
#: the word of the new line (it holds none of "reader_only", "reader_list", "salla_list" or "clean")
LINE_WORD = "zid_list"
#: the 3 rows: catalogue index (element N of data/bh_gcc_sources.json) -> host
ZID_ROWS = {375: "almashoq.com", 379: "dkhoonemirates.com", 391: "oudhoney.com"}
#: the one other stored Zid row, a candidate: not in this unit
NOT_IN_UNIT = (208,)
#: hosts of the D09 seed picked with both Zid switches on and the committed list (D09 r03's 27: the seed
#: holds the 3 rows as candidates, which select_hosts skips), and with those 3 seed rows promoted
SEED_ZID = 27
PROMOTED = 30
#: sha256 of the 3 rows' catalogue objects in index order, one canonical JSON line each (taken at base)
ROWS_SHA = "c98fc3143e454fac03d214d56ec2ad8f4aabf7359035f8b2334b81e597b4fa82"
ORIGINAL_PATTERNS = ["scripts/cron_feed_walker.py", "scripts/kb_seed_common.py", "railway.feedwalker.json"]
SALLA_PATTERN = "data/salla_reader_list.json"
ZID_PATTERN = "scripts/feed_reader_zid.py"
CLEANER_PATTERN = "app/services/kb_text_clean.py"
DEPLOY_PATTERN = "railway.feedwalker.json"
# invented hosts (the reserved name example.test)
PLAIN = "zid-list-plain.example.test"
SECOND = "zid-list-second.example.test"
FORMS = {"salla_api": "zid-list-api.example.test", "woo": "zid-list-woo.example.test",
         "is_shopify": "zid-list-shopify.example.test", "literal": "zid-list-literal.example.test",
         "electronics": "zid-list-electronics.example.test", "render_only": "zid-list-render.example.test",
         "zid": "zid-list-zid.example.test"}
NO_TERMS = "zid-list-no-terms.example.test"
CANDIDATE = "zid-list-candidate.example.test"
NO_RECORD = "zid-list-no-record.example.test"
NO_CURRENCY = "zid-list-no-currency.example.test"
UNLISTED = "zid-list-unlisted.example.test"
ABSENT = "zid-list-absent.example.test"


# ---------------------------------------------------------------------------
# the precedent modules (imported when a row needs them) and the belt
# ---------------------------------------------------------------------------

def _hra():
    """The HR-a rows' module (the belt and the walker's logger-call census)."""
    return importlib.import_module("tests.test_hra_reader_shop_rows")


def _d09():
    """The D09 rig (fake fetch, validator, sleep, clock, in-memory client), its seed and helpers."""
    return importlib.import_module("tests.test_s81_d09_feed_walker")


def _zr():
    """The RDR-ZID rows' module (its invented host, pages, routes and expected URLs)."""
    return importlib.import_module("tests.test_rdr_zid_reader")


def _belt(monkeypatch):
    """Every ENABLE_* variable and every knob removed (the HR-a belt), and RDR-ZID's two knobs."""
    _hra()._clean_env(monkeypatch)
    zr = _zr()
    for name in (zr.DELAY_KNOB, zr.BUDGET_KNOB):
        monkeypatch.delenv(name, raising=False)


# ---------------------------------------------------------------------------
# inputs
# ---------------------------------------------------------------------------

def _blob_bytes(path):
    """The file's bytes as the repository stores them (LF line ends).

    A Windows checkout may hand a text file out with CRLF line ends; the stored blob has LF.
    Everywhere else the bytes are taken as they are. (A copy of
    tests/test_shops_6_salla_list.py::_blob_bytes, not an import.)
    """
    raw = Path(path).read_bytes()
    if os.name == "nt":
        raw = raw.replace(b"\r\n", b"\n")
    return raw


def _catalogue():
    return json.loads(CATALOGUE.read_text(encoding="utf-8"))


def _domain(obj):
    return str(obj.get("domain") or "").strip().lower() if isinstance(obj, dict) else ""


def _committed():
    """The committed list, parsed; a missing file is an AssertionError."""
    assert LIST_PATH.is_file(), "the list file %s is missing" % LIST_REL
    return json.loads(_blob_bytes(LIST_PATH).decode("ascii"))


def _committed_hosts():
    """The committed list's "hosts" list; a missing file or list is an AssertionError."""
    obj = _committed()
    assert isinstance(obj, dict) and isinstance(obj.get("hosts"), list), "the list file has no hosts list"
    return obj["hosts"]


def _committed_or_empty():
    """C02: the committed hosts, or [] while the file is absent (a subset form: green at base)."""
    if not LIST_PATH.is_file():
        return []
    return _committed_hosts()


def _pinned(fw):
    """The walker's ZID_LIST_ENTRIES; a missing or non-int constant is an AssertionError."""
    pinned = getattr(fw, "ZID_LIST_ENTRIES", None)
    assert type(pinned) is int, "the walker holds no int ZID_LIST_ENTRIES"
    return pinned


def _candidate_platform(host):
    """The platform of the first candidate object naming ``host`` as its domain (the candidate files in the
    order of their sorted names, each file in its own order); None when no candidate object names it."""
    for path in sorted((ROOT / "data").glob(CANDIDATE_GLOB)):
        objs = json.loads(path.read_text(encoding="utf-8"))
        for obj in objs if isinstance(objs, list) else []:
            if _domain(obj) == host:
                return obj.get("platform")
    return None


def _row(host, mechanism="", currency="SAR", tos="allowed", **entry):
    """An invented stored row built by the D09 helper (status live, a default robots allow record), gcc
    tier, country SA; ``entry`` changes fields of its one registry entry."""
    row = _d09()._merchant(host, mechanism=mechanism, tos=tos, currency_hint=currency, entry_currency=currency,
                           country="SA", tier="gcc")
    row["registry"][0].update(entry)
    return row


def _promoted(seed_row):
    """A stored copy of a seed row after the relay's terms row and a promotion (status live, a terms verdict,
    a robots allow record); the seed row itself is not changed."""
    row = copy.deepcopy(seed_row)
    row["status"] = "live"
    row["tos"] = {"verdict": "allowed"}
    row["robots"] = _d09()._robots("https://" + row["host"])
    return row


def _list(monkeypatch, tmp_path, hosts, name="zid_list.json"):
    """A tmp list naming ``hosts``; the walker's ZID_LIST_FILE points at its absolute path."""
    _common, fw = _d09()._mods()
    path = Path(tmp_path) / name
    text = json.dumps({"about": "invented list of a test", "hosts": list(hosts)}, indent=1, sort_keys=True)
    path.write_text(text + "\n", encoding="ascii")
    monkeypatch.setattr(fw, "ZID_LIST_FILE", str(path), raising=False)
    return path


def _switches(monkeypatch, zid=None, listed=None):
    """The Zid switch and the list switch (None removes a switch)."""
    d09 = _d09()
    d09._set(monkeypatch, ZID_FLAG, zid)
    d09._set(monkeypatch, LIST_FLAG, listed)


def _main(monkeypatch, tmp_path, rows, routes, name):
    """One dry run of the walker's main on the D09 rig: (exit code, rig, report path)."""
    d09 = _d09()
    common, fw = d09._mods()
    rig = d09.Rig(monkeypatch, common, merchants=rows, routes=routes)
    rep = Path(tmp_path) / name
    code = d09._run(fw, ON, monkeypatch, ["--report", str(rep)])
    return code, rig, rep


def _load(path):
    """(the report's bytes, the parsed report)."""
    raw = Path(path).read_bytes()
    return raw, json.loads(raw.decode("utf-8"))


def _entries(report, host):
    """The report entries of ``host`` (a membership test, never a KeyError)."""
    return [h for h in report.get("hosts", []) if h.get("host") == host]


def _reason(report, host):
    found = _entries(report, host)
    return found[0].get("reason") if len(found) == 1 else None


def _hosts_of(picked):
    return [r.get("host") for r, _e in picked]


def _line_records(caplog, start):
    """The walker's records since ``start`` that carry the new line's word."""
    return [r for r in caplog.records[start:] if r.name == LOGGER and LINE_WORD in r.getMessage()]


def _picked_count(record):
    """The picked count of one zid_list record, or None."""
    found = re.findall(r"\bpicked=(\d+)", record.getMessage())
    return int(found[-1]) if found else None


def _names_scan(top, names):
    """Repository-relative paths of the .py files under ``top`` whose text holds one of ``names``."""
    hits = []
    for path in sorted((ROOT / top).rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        if any(n in text for n in names):
            hits.append(path.relative_to(ROOT).as_posix())
    return hits


# ---------------------------------------------------------------------------
# RED rows (fail at base on their own assertion)
# ---------------------------------------------------------------------------

def test_shops_8_r01_list_file_frozen(monkeypatch):
    _belt(monkeypatch)
    assert LIST_PATH.is_file(), "R01: %s is missing" % LIST_REL
    raw = _blob_bytes(LIST_PATH)
    assert all(b < 128 for b in raw), "R01: the list file is not ASCII"
    has_cr = b"\r" in raw
    assert not has_cr, "R01: the list file holds a CR"
    one_nl = raw.endswith(b"\n") and not raw.endswith(b"\n\n")
    assert one_nl, "R01: the list file does not end with one newline"
    obj = json.loads(raw.decode("ascii"))
    frozen = (json.dumps(obj, indent=1, sort_keys=True, ensure_ascii=True) + "\n").encode("ascii")
    same = raw == frozen
    assert same, "R01: the list file is not in its frozen form"
    keys = sorted(obj) if isinstance(obj, dict) else None
    assert keys == ["about", "hosts"], "R01: the keys are %s, want about and hosts" % (keys,)
    about = obj["about"]
    assert isinstance(about, str) and about.strip(), "R01: about is not a text"
    folded = about.lower()
    named = sum(1 for d in {_domain(r) for r in _catalogue()} if d and d in folded)
    assert named == 0, "R01: the about text names %d catalogue hosts" % named
    hosts = obj["hosts"]
    count = len(hosts) if isinstance(hosts, list) else -1
    ok = hosts == sorted(ZID_ROWS.values())
    assert ok, "R01: hosts are not the 3 hosts of ZID_ROWS sorted (%d entries)" % count


def test_shops_8_r02_entries_are_the_zid_rows(monkeypatch):
    _belt(monkeypatch)
    hosts = _committed_hosts()
    cat = _catalogue()
    for n in sorted(ZID_ROWS):
        ok = _domain(cat[n]) == ZID_ROWS[n]
        assert ok, "R02: ZID_ROWS[%d] is not that row's host" % n
    rows_of = {}
    for i, obj in enumerate(cat):
        rows_of.setdefault(_domain(obj), []).append(i)
    for pos, host in enumerate(hosts):
        idx = rows_of.get(host, []) if isinstance(host, str) else []
        assert len(idx) == 1, "R02: entry %d is not the host of exactly one catalogue row" % pos
        n = idx[0]
        one_of = n in ZID_ROWS
        assert one_of, "R02: entry %d is the host of row %d, not one of ZID_ROWS" % (pos, n)
        r = cat[n]
        cats = r.get("categories")
        dead = r.get("status") == "dead"
        assert not dead, "R02: row %d is dead" % n
        plain = (r.get("mechanism") or "") == ""
        assert plain, "R02: row %d carries a mechanism" % n
        assert isinstance(cats, list) and "fragrances" in cats, "R02: row %d has no fragrances" % n
        render = r.get("is_render_only") is True
        assert not render, "R02: row %d is render-only" % n
        shop = r.get("is_shopify") is True
        assert not shop, "R02: row %d is a Shopify row" % n
        platform = _candidate_platform(host)
        zid = platform == "Zid"
        assert zid, "R02: the first candidate object of row %d names the platform %r" % (n, platform)
    listed = {h for h in hosts if isinstance(h, str)}
    same = listed == set(ZID_ROWS.values())
    assert same, "R02: the listed set is not the 3 rows' hosts (%d listed)" % len(listed)


def test_shops_8_r03_listed_rows_take_the_zid_view(monkeypatch, tmp_path, caplog):
    _belt(monkeypatch)
    _common, fw = _d09()._mods()
    caplog.set_level(logging.INFO, logger=LOGGER)
    for zid in (ON, APPLY):
        _switches(monkeypatch, zid=zid, listed=ON)
        plain = _row(PLAIN)
        forms = {"salla_api": _row(FORMS["salla_api"], mechanism="salla_api"),
                 "woo": _row(FORMS["woo"], mechanism="woo_store_json"),
                 "is_shopify": _row(FORMS["is_shopify"], is_shopify=True),
                 "literal": _row(FORMS["literal"], origin="literal"),
                 "electronics": _row(FORMS["electronics"], categories=["electronics"]),
                 "render_only": _row(FORMS["render_only"], is_render_only=True),
                 "zid": _row(FORMS["zid"], mechanism="zid")}
        rows = [plain] + list(forms.values())
        _list(monkeypatch, tmp_path, [r["host"] for r in rows])
        before = copy.deepcopy(rows)
        start = len(caplog.records)
        picked = fw.select_hosts(rows)
        by_host = {}
        for prow, entry in picked:
            by_host.setdefault(prow.get("host"), []).append((prow, entry))
        got = by_host.get(PLAIN, [])
        assert len(got) == 1, "R03: Zid %r: %s picked %d times" % (zid, PLAIN, len(got))
        prow, entry = got[0]
        mech = entry.get("mechanism")
        assert mech == "zid", "R03: Zid %r: %s picked with mechanism %r" % (zid, PLAIN, mech)
        country = prow.get("country")
        assert country == "SA", "R03: Zid %r: %s picked with country %r" % (zid, PLAIN, country)
        copied = entry is not plain["registry"][0]
        assert copied, "R03: Zid %r: %s picked with its stored entry, not a copy" % (zid, PLAIN)
        kept = plain["registry"][0].get("mechanism")
        assert kept == "", "R03: Zid %r: the stored entry of %s now says %r" % (zid, PLAIN, kept)
        for label, row in forms.items():
            got = by_host.get(row["host"], [])
            if label in ("salla_api", "woo", "zid"):
                assert len(got) == 1, "R03: Zid %r: form %s picked %d times" % (zid, label, len(got))
                own = got[0][1] is row["registry"][0]
                assert own, "R03: Zid %r: form %s picked through a view" % (zid, label)
            else:
                assert len(got) == 0, "R03: Zid %r: form %s picked %d times" % (zid, label, len(got))
        same = rows == before
        assert same, "R03: Zid %r: select_hosts changed a stored row or entry" % (zid,)
        counted = [_picked_count(r) for r in _line_records(caplog, start)]
        assert counted == [1], "R03: Zid %r: the zid_list line counts %s picked, want [1]" % (zid, counted)


def test_shops_8_r04_dry_walk_of_a_listed_row(monkeypatch, tmp_path):
    _belt(monkeypatch)
    zr = _zr()
    _switches(monkeypatch, zid=ON, listed=ON)
    _list(monkeypatch, tmp_path, [zr.HOST])
    code, rig, path = _main(monkeypatch, tmp_path, [_row(zr.HOST)], zr.routes(), "r04.json")
    assert code == 0, "R04: main did not return 0"
    _raw, rep = _load(path)
    urls = rig.urls()
    assert urls == zr.EXPECTED_URLS, "R04: requests %s" % [zr._path(u) for u in urls]
    found = _entries(rep, zr.HOST)
    assert len(found) == 1, "R04: %d report entries for the listed host" % len(found)
    h = found[0]
    assert h.get("reason") == "ok", "R04: reason %s" % h.get("reason")
    c = h.get("counts") or {}
    dry = (c.get("dry_products"), c.get("dry_variants"), c.get("dry_offers"))
    assert dry == (1, 1, 2), "R04: dry products, variants, offers %s" % (dry,)
    written = {t: len(rig.client.rows(t)) for t in zr.KB_TABLES}
    assert not any(written.values()), "R04: rows written %s" % written


def test_shops_8_r05_base_gates_hold_for_listed_rows(monkeypatch, tmp_path):
    _belt(monkeypatch)
    _common, fw = _d09()._mods()
    _switches(monkeypatch, zid=ON, listed=ON)
    no_terms = _row(NO_TERMS)
    no_terms["tos"].pop("verdict", None)
    candidate = _row(CANDIDATE)
    candidate["status"] = "candidate"
    no_record = _row(NO_RECORD)
    no_record["robots"] = None
    no_currency = _row(NO_CURRENCY)
    no_currency["currency_hint"] = None
    no_currency["registry"][0]["currency"] = None
    rows = [no_terms, candidate, no_record, no_currency]
    _list(monkeypatch, tmp_path, [r["host"] for r in rows])
    picked = CANDIDATE in _hosts_of(fw.select_hosts(rows))
    assert not picked, "R05: the candidate row was picked"
    code, rig, path = _main(monkeypatch, tmp_path, rows, {}, "r05.json")
    assert code == 0, "R05: main did not return 0"
    _raw, rep = _load(path)
    for host, want in ((NO_TERMS, "tos"), (NO_RECORD, "no_record"), (NO_CURRENCY, "currency_unknown")):
        reason = _reason(rep, host)
        assert reason == want, "R05: %s ended %s, want %s" % (host, reason, want)
    n = len(_entries(rep, CANDIDATE))
    assert n == 0, "R05: the candidate row has %d report entries" % n
    n = len(rig.fetches)
    assert n == 0, "R05: %d requests" % n


def test_shops_8_r06_one_info_line_with_loaded_and_pinned(monkeypatch, tmp_path, caplog):
    _belt(monkeypatch)
    zr = _zr()
    d09 = _d09()
    _common, fw = d09._mods()
    pinned = _pinned(fw)
    prefix = d09._attr(fw, "PREFIX")
    caplog.set_level(logging.INFO, logger=LOGGER)
    _switches(monkeypatch, zid=ON, listed=ON)
    _list(monkeypatch, tmp_path, [zr.HOST])
    start = len(caplog.records)
    code, _rig, path = _main(monkeypatch, tmp_path, [_row(zr.HOST)], zr.routes(), "r06.json")
    assert code == 0, "R06: main did not return 0"
    recs = _line_records(caplog, start)
    n = len(recs)
    assert n == 1, "R06: %d zid_list records in one run with both switches on, want 1" % n
    rec = recs[0]
    assert rec.levelno == logging.INFO, "R06: the zid_list record is not INFO"
    want = "%s zid_list loaded=%d pinned=%d picked=%d" % (prefix, 1, pinned, 1)
    assert rec.getMessage() == want, "R06: the zid_list line differs (loaded 1, pinned %d, picked 1)" % pinned
    args = rec.args
    ints = isinstance(args, tuple) and len(args) == 4 and all(type(a) is int for a in args[1:])
    assert ints and args[0] == prefix, "R06: the line's arguments are not the prefix and three ints"
    _raw, rep = _load(path)
    reason = _reason(rep, zr.HOST)
    assert reason == "ok", "R06: loaded 1 against pinned %d changed the walk (reason %s)" % (pinned, reason)
    d09._set(monkeypatch, LIST_FLAG, None)
    start = len(caplog.records)
    fw.select_hosts([_row(zr.HOST)])
    n = len(_line_records(caplog, start))
    assert n == 0, "R06: %d zid_list records with the list switch unset" % n
    calls = [c for f, c in _hra()._logger_calls()
             if isinstance(f, ast.Constant) and isinstance(f.value, str) and LINE_WORD in f.value]
    n = len(calls)
    assert n == 1, "R06: %d logger calls of the walker carry zid_list, want 1" % n
    directives = set(re.findall(r"%.", calls[0].args[0].value.replace("%%", "")))
    assert directives <= {"%s", "%d"}, "R06: the line's format holds another directive"
    assert not calls[0].keywords, "R06: the zid_list call passes keywords"


def test_shops_8_r07_watch_pattern(monkeypatch):
    _belt(monkeypatch)
    cfg = json.loads(DEPLOY.read_text(encoding="utf-8"))
    pats = cfg["build"]["watchPatterns"]
    assert LIST_REL in pats, "R07: the list file is not watched"
    assert pats.count(LIST_REL) == 1, "R07: the list file's pattern stands more than once"
    at = pats.index(LIST_REL)
    after_salla = SALLA_PATTERN in pats and pats.index(SALLA_PATTERN) < at
    assert after_salla, "R07: the list file's pattern is not after the Salla list's"
    before_zid = ZID_PATTERN in pats and at < pats.index(ZID_PATTERN)
    assert before_zid, "R07: the list file's pattern is not before the Zid reader's"
    kept = [p for p in pats if p in ORIGINAL_PATTERNS]
    assert kept == ORIGINAL_PATTERNS, "R07: the original patterns changed order"
    order = pats.index(ZID_PATTERN) < pats.index(CLEANER_PATTERN) < pats.index(DEPLOY_PATTERN)
    assert order, "R07: the cleaner's pattern is not after the Zid reader and before the deploy file"


def test_shops_8_r08_seed_selection_with_both_switches(monkeypatch):
    _belt(monkeypatch)
    d09 = _d09()
    _common, fw = d09._mods()
    seed = d09._seed_rows()
    cat = _catalogue()
    zid_hosts = set(ZID_ROWS.values())
    stored = [r for r in seed if r.get("host") in zid_hosts]
    n = len(stored)
    want = len(ZID_ROWS)
    assert n == want, "R08: %d seed rows of ZID_ROWS, want %d" % (n, want)
    candidates = sum(1 for r in stored if r.get("status") == "candidate")
    assert candidates == n, "R08: %d of the %d seed rows of ZID_ROWS are candidates" % (candidates, n)
    promoted = [_promoted(r) if r.get("host") in zid_hosts else r for r in seed]
    for zid in (ON, APPLY):
        _switches(monkeypatch, zid=zid, listed=ON)
        hosts = _hosts_of(fw.select_hosts(seed))
        n = len(hosts)
        assert n == SEED_ZID, "R08: Zid %r: %d hosts picked over the seed, want %d" % (zid, n, SEED_ZID)
        digest = hashlib.sha256("\n".join(hosts).encode("ascii")).hexdigest()
        assert digest == d09.FEED_HOSTS_SHA256, "R08: Zid %r: the seed's host list changed" % (zid,)
        picked = fw.select_hosts(promoted)
        n = len(picked)
        assert n == PROMOTED, "R08: Zid %r: %d hosts picked with the 3 rows promoted, want %d" % (zid, n, PROMOTED)
        for idx in sorted(ZID_ROWS):
            got = [(e.get("mechanism"), r.get("country")) for r, e in picked if r.get("host") == ZID_ROWS[idx]]
            want = [("zid", cat[idx].get("country"))]
            assert got == want, "R08: Zid %r: row %d picked as %s" % (zid, idx, got)


def test_shops_8_r09_committed_count_is_the_constant(monkeypatch):
    _belt(monkeypatch)
    _common, fw = _d09()._mods()
    n = len(_committed_hosts())
    pinned = _pinned(fw)
    assert n == pinned, "R09: the committed list holds %d entries, the walker pins %d" % (n, pinned)


# ---------------------------------------------------------------------------
# CONTROL rows (green at base and after the build)
# ---------------------------------------------------------------------------

def test_shops_8_c01_switch_off_selection_identical(monkeypatch, tmp_path):
    _belt(monkeypatch)
    d09 = _d09()
    _common, fw = d09._mods()

    def _raise():
        raise AssertionError("C01: the list's loader was called with the list switch off")

    monkeypatch.setattr(fw, "zid_list_hosts", _raise, raising=False)
    _list(monkeypatch, tmp_path, [PLAIN])
    seed = d09._seed_rows()
    plain = _row(PLAIN)
    for zid in (None, ON, APPLY):
        _switches(monkeypatch, zid=zid, listed=None)
        base = fw.select_hosts(seed)
        for value in d09.OFF_SPELLINGS:
            d09._set(monkeypatch, LIST_FLAG, value)
            got = fw.select_hosts(seed + [plain])
            hosts = _hosts_of(got)
            picked = PLAIN in hosts
            assert not picked, "C01: Zid %r, list %r: the invented row was picked" % (zid, value)
            same = got == base
            assert same, "C01: Zid %r, list %r: the selection changed" % (zid, value)
            n = len(hosts)
            assert n == SEED_ZID, "C01: Zid %r, list %r: %d hosts" % (zid, value, n)
            digest = hashlib.sha256("\n".join(hosts).encode("ascii")).hexdigest()
            assert digest == d09.FEED_HOSTS_SHA256, "C01: Zid %r, list %r: the host list changed" % (zid, value)


def test_shops_8_c02_list_holds_no_other_row(monkeypatch):
    _belt(monkeypatch)
    listed = {h.strip().lower() for h in _committed_or_empty() if isinstance(h, str)}
    cat = _catalogue()
    salla = json.loads(SALLA_LIST_PATH.read_text(encoding="utf-8")).get("hosts") or []
    shared = len(listed & {str(h).strip().lower() for h in salla})
    assert shared == 0, "C02: %d hosts of the Salla list are listed" % shared
    side = json.loads(SIDE_PATH.read_text(encoding="utf-8")).get("hosts") or {}
    shared = len(listed & {str(h).strip().lower() for h in side})
    assert shared == 0, "C02: %d hosts of the Shopify side file are listed" % shared
    dead = [i for i, r in enumerate(cat) if isinstance(r, dict) and r.get("status") == "dead" and _domain(r) in listed]
    assert dead == [], "C02: dead rows listed: %s" % dead
    for n in NOT_IN_UNIT:
        hit = _domain(cat[n]) in listed
        assert not hit, "C02: row %d (not in this unit) is listed" % n
    others = len(listed - set(ZID_ROWS.values()))
    assert others == 0, "C02: %d listed hosts are not hosts of ZID_ROWS" % others


def test_shops_8_c03_zid_switch_off_list_inert(monkeypatch, tmp_path):
    _belt(monkeypatch)
    d09 = _d09()
    _common, fw = d09._mods()

    def _raise():
        raise AssertionError("C03: the list's loader was called with the Zid reader off")

    monkeypatch.setattr(fw, "zid_list_hosts", _raise, raising=False)
    _list(monkeypatch, tmp_path, [PLAIN])
    for i, value in enumerate(d09.OFF_SPELLINGS):
        _switches(monkeypatch, zid=value, listed=ON)
        plain = _row(PLAIN)
        picked = PLAIN in _hosts_of(fw.select_hosts([plain]))
        assert not picked, "C03: Zid %r: the listed plain row was picked" % (value,)
        code, rig, path = _main(monkeypatch, tmp_path, [plain], {}, "c03_%d.json" % i)
        assert code == 0, "C03: Zid %r: main did not return 0" % (value,)
        _raw, rep = _load(path)
        n = len(_entries(rep, PLAIN))
        assert n == 0, "C03: Zid %r: the plain row has %d report entries" % (value, n)
        n = len(rig.fetches)
        assert n == 0, "C03: Zid %r: %d requests" % (value, n)


def test_shops_8_c04_unlisted_plain_row_not_picked(monkeypatch, tmp_path):
    _belt(monkeypatch)
    _common, fw = _d09()._mods()
    monkeypatch.delitem(sys.modules, READER_MODULE, raising=False)
    _list(monkeypatch, tmp_path, [ABSENT])
    for i, zid in enumerate((None, ON, APPLY)):
        _switches(monkeypatch, zid=zid, listed=ON)
        unlisted = _row(UNLISTED)
        picked = UNLISTED in _hosts_of(fw.select_hosts([unlisted]))
        assert not picked, "C04: Zid %r: the unlisted plain row was picked" % (zid,)
        code, rig, path = _main(monkeypatch, tmp_path, [unlisted], {}, "c04_%d.json" % i)
        assert code == 0, "C04: Zid %r: main did not return 0" % (zid,)
        _raw, rep = _load(path)
        n = len(_entries(rep, UNLISTED))
        assert n == 0, "C04: Zid %r: the unlisted row has %d report entries" % (zid, n)
        n = len(rig.fetches)
        assert n == 0, "C04: Zid %r: %d requests" % (zid, n)
        imported = READER_MODULE in sys.modules
        assert not imported, "C04: Zid %r imported the reader module" % (zid,)


def test_shops_8_c05_list_fails_closed(monkeypatch, tmp_path):
    _belt(monkeypatch)
    d09 = _d09()
    _common, fw = d09._mods()
    rows = d09._seed_rows() + [_row(PLAIN), _row(SECOND)]
    _switches(monkeypatch, zid=ON, listed=None)
    base = fw.select_hosts(rows)
    cases = (("missing", None),
             ("not_json", "{not json"),
             ("hosts_object", json.dumps({"hosts": {PLAIN: "SA", SECOND: "SA"}})),
             ("only_non_strings", json.dumps({"hosts": [784, None, [PLAIN], {"host": SECOND}]})),
             ("empty_list", json.dumps({"hosts": []})))
    _switches(monkeypatch, zid=ON, listed=ON)
    for label, raw in cases:
        path = Path(tmp_path) / ("zid_list_%s.json" % label)
        if raw is not None:
            path.write_text(raw, encoding="ascii")
        monkeypatch.setattr(fw, "ZID_LIST_FILE", str(path), raising=False)
        got = fw.select_hosts(rows)
        hosts = _hosts_of(got)
        picked = PLAIN in hosts or SECOND in hosts
        assert not picked, "C05: case %s: an invented plain row was picked" % label
        same = got == base
        assert same, "C05: case %s: the selection differs from the one with the list switch unset" % label


def test_shops_8_c06_no_live_path_change(monkeypatch, tmp_path):
    _belt(monkeypatch)
    d09 = _d09()
    _common, fw = d09._mods()
    seed = d09._seed_rows()
    plain, second = _row(PLAIN), _row(SECOND)
    _list(monkeypatch, tmp_path, [PLAIN, SECOND])
    for zid in (None, ON, APPLY):
        _switches(monkeypatch, zid=zid, listed=ON)
        rows = seed + [plain, second]
        before = copy.deepcopy(rows)
        fw.select_hosts(rows)
        changed = sum(1 for a, b in zip(rows, before) if a != b) + abs(len(rows) - len(before))
        assert changed == 0, "C06: Zid %r: select_hosts changed %d stored rows" % (zid, changed)
    cat = _catalogue()
    canon = "\n".join(json.dumps(cat[n], sort_keys=True, separators=(",", ":"), ensure_ascii=True)
                      for n in sorted(ZID_ROWS))
    digest = hashlib.sha256(canon.encode("ascii")).hexdigest()
    assert digest == ROWS_SHA, "C06: the 3 rows' catalogue objects changed"
    names = ("zid_reader_list", LIST_FLAG)
    app_hits = _names_scan("app", names)
    assert app_hits == [], "C06: app files that name the list file or the switch: %s" % app_hits
    script_hits = _names_scan("scripts", names)
    allowed = set(script_hits) <= {"scripts/cron_feed_walker.py"}
    assert allowed, "C06: scripts that name the list file or the switch: %s" % script_hits


def test_shops_8_c07_other_list_views_unchanged(monkeypatch):
    _belt(monkeypatch)
    d09 = _d09()
    _common, fw = d09._mods()
    seed = d09._seed_rows()
    for name in (RO_FLAG, SALLA_FLAG, SALLA_LIST_FLAG):
        d09._set(monkeypatch, name, ON)

    def _views():
        """(host, country, mechanism) of each pick made through a view: its entry is a copy, not one of the
        row's stored entries."""
        out = []
        for r, e in fw.select_hosts(seed):
            if all(e is not x for x in (r.get("registry") or [])):
                out.append((r.get("host"), r.get("country"), e.get("mechanism")))
        return sorted(out)

    _switches(monkeypatch, zid=None, listed=None)
    off = _views()
    _switches(monkeypatch, zid=ON, listed=ON)
    on = _views()
    ro = sum(1 for v in off if v[2] == "shopify")
    sl = sum(1 for v in off if v[2] == "salla_pages")
    assert ro > 0 and sl > 0, "C07: views over the seed: %d reader-only, %d Salla-list" % (ro, sl)
    same = on == off
    assert same, "C07: the reader-only and Salla-list views differ with both Zid switches on (%d / %d)" % (
        len(on), len(off))


def test_shops_8_c08_switch_off_run_bytes(monkeypatch, tmp_path, caplog):
    _belt(monkeypatch)
    d09 = _d09()
    common, fw = d09._mods()
    d09._set(monkeypatch, ZID_FLAG, ON)
    d09._set(monkeypatch, LIST_FLAG, None)
    _list(monkeypatch, tmp_path, [PLAIN])
    seed = d09._seed_rows()
    caplog.set_level(logging.INFO)
    start = len(caplog.records)
    rig_b = d09.Rig(monkeypatch, common, merchants=seed)
    rep_b = Path(tmp_path) / "c08_seed.json"
    code = d09._run(fw, ON, monkeypatch, ["--report", str(rep_b)])
    assert code == 0, "C08: the seed run did not return 0"
    logs_b = [r.getMessage() for r in caplog.records[start:] if r.name == LOGGER]
    urls_b = rig_b.urls()
    bytes_b = rep_b.read_bytes()
    for i, value in enumerate(d09.OFF_SPELLINGS):
        d09._set(monkeypatch, LIST_FLAG, value)
        start = len(caplog.records)
        rig_a = d09.Rig(monkeypatch, common, merchants=seed + [_row(PLAIN)])
        rep_a = Path(tmp_path) / ("c08_%d.json" % i)
        code = d09._run(fw, ON, monkeypatch, ["--report", str(rep_a)])
        assert code == 0, "C08: list %r: the run did not return 0" % (value,)
        logs_a = [r.getMessage() for r in caplog.records[start:] if r.name == LOGGER]
        urls_a = rig_a.urls()
        same_report = rep_a.read_bytes() == bytes_b
        assert same_report, "C08: list %r: the two report files differ" % (value,)
        same_urls = urls_a == urls_b
        assert same_urls, "C08: list %r: the fetched URL lists differ (%d / %d)" % (value, len(urls_a), len(urls_b))
        same_logs = logs_a == logs_b
        assert same_logs, "C08: list %r: the walker's log lines differ (%d / %d)" % (value, len(logs_a), len(logs_b))
        n = sum(1 for u in urls_a if PLAIN in u)
        assert n == 0, "C08: list %r: %d URLs of the invented host were fetched" % (value, n)
