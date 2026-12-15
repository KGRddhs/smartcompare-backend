"""CAT-1 rows: the nightly reader counts what it drops by category (log only; a new switch, off by default).

The relay's TELL of 15 Dec (ruling 130) is the spec; the orchestrator's reading R1 to R7 pins its details.
RED rows (test_cat1_rNN_*) fail at base on an AssertionError inside their body; CONTROL rows (test_cat1_cNN_*)
pass at base and after the build. Every host, product and category word here is invented; the D09 rig answers
every request and records every client call, so no request leaves the test. Every switch and knob is set inside
the row that needs it. Failure messages name fields and counts only, never a host or a product text.
"""
import app.main  # noqa: F401  (FIRST, as D09's autouse _env: the dotenv-override hazard)

import ast
import importlib
import inspect
import itertools
import logging
import os
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PREFIX = "[FEED_WALKER]"
UNIT = PREFIX + " cat"
WALKER_LOGGER = "cron_feed_walker"
COMMON_LOGGER = "kb_seed_common"
LOGGERS = (WALKER_LOGGER, COMMON_LOGGER)
INFO = logging.INFO
WARNING = logging.WARNING

CAT_FLAG = "ENABLE_FEED_WALKER_CATEGORY_COUNT"
PAGES_KNOB = "FEED_WALKER_MAX_PAGES"
PROBES_KNOB = "FEED_WALKER_CURRENCY_PROBES"
NO_PROBES = "0"
LEXICON_KNOB = "FRAGRANCE_LEXICON_PATH"
DRY = "true"
APPLY = "apply"
ON = "true"
ON_SPELLINGS = ("true", "1", "yes", "on", " TRUE ", "On")
OFF_SPELLINGS = (None, "", "false", "0", "no", "off", " OFF ", "garbage")
TABLES = ("kb_products", "kb_variants", "kb_offers")

CAT_GROUPS = ("makeup", "haircare", "skincare")
CAT_KEYS = ("dropped", "makeup", "makeup_multi", "makeup_gtin", "haircare", "haircare_multi", "haircare_gtin",
            "skincare", "skincare_multi", "skincare_gtin", "other", "none", "acc_makeup", "acc_haircare",
            "acc_skincare", "error")
CAT_FMT = ("%s cat host=%s dropped=%d makeup=%d makeup_multi=%d makeup_gtin=%d haircare=%d haircare_multi=%d "
           "haircare_gtin=%d skincare=%d skincare_multi=%d skincare_gtin=%d other=%d none=%d acc_makeup=%d "
           "acc_haircare=%d acc_skincare=%d error=%d")
TOTAL_FMT = ("%s cat_total dropped=%d makeup=%d makeup_multi=%d makeup_gtin=%d haircare=%d haircare_multi=%d "
             "haircare_gtin=%d skincare=%d skincare_multi=%d skincare_gtin=%d other=%d none=%d acc_makeup=%d "
             "acc_haircare=%d acc_skincare=%d error=%d")
KIND_FMT = "%s cat_kind count=%d hosts=%d group=%s kind=%s"
SKIPPED_FMT = "%s cat_skipped host=%s (%s)"
LINES_SKIPPED_FMT = "%s cat_lines_skipped (%s)"
#: (marker, logger method, exact format) of the unit's five logger calls
UNIT_CALLS = ((" cat host=", "info", CAT_FMT), (" cat_total ", "info", TOTAL_FMT), (" cat_kind ", "info", KIND_FMT),
              (" cat_skipped ", "warning", SKIPPED_FMT), (" cat_lines_skipped ", "warning", LINES_SKIPPED_FMT))
#: words other units' censuses count, and the host line's own text: never in a format of this unit
MARKERS = ("clean host=", " reader_list ", "reader_only", "salla_list", "zid_list", "wb2_", "size_collision",
           "from_attr", "throttle", "reason=", "attr")
#: the host line's format at base (RDR-WHY)
HOST_FMT = ("%s host=%s reason=%s pages=%d products=%d kept=%d offers=%d no_brand=%d no_jsonld=%d multi_offer=%d "
            "non_fragrance=%d counterfeit=%d accessory=%d variable_spread=%d no_identity=%d refused_product=%d "
            "no_variant=%d no_price=%d price_disagrees=%d off_host=%d refused_row=%d page_cap=%d")
ENTRY_KEYS = ["counts", "host", "kept", "notes", "offers", "pages", "products", "reason", "samples"]

# invented hosts (example.test) and words; "Zelquor" was searched in the repository at base: no hit
SHOP_A = "cat-shop-a.example.test"
WOO_A = "cat-woo-a.example.test"
SHOP_Z = "cat-shop-z.example.test"
SHOP_M = "cat-shop-m.example.test"
WOO_M = "cat-woo-m.example.test"
SHOP_K = "cat-shop-k.example.test"
WOO_K = "cat-woo-k.example.test"
SHOP_B = "cat-shop-b.example.test"
SHOP_F = "cat-shop-f.example.test"
SHOP_R = "cat-shop-r.example.test"
SHOP_S = "cat-shop-s.example.test"
SHOP_T = "cat-shop-t.example.test"
WOO_T = "cat-woo-t.example.test"
WOO_X = "cat-woo-x.example.test"
READER_HOST = "cat-reader.example.test"
#: D09 r13's guard titles: an accessory and a counterfeit (both carry a fragrance signal)
TITLE_ACCESSORY = "Perfume Atomizer Travel Case"
TITLE_COPY = "Replica Night Oud Eau de Parfum 100ml"
#: the D09 fixture's own title: kept by the guards
TITLE_KEPT = "Night Oud Eau de Parfum 100ml"
#: a kind of 44 folded characters whose 40th is a space (the cut drops it)
LONG_KIND = "Plain Shades Collection For Daily Wears Xtra"
LONG_CUT = "plain shades collection for daily wears"
FAULT_WORD = "faultline"
GTIN_OK = "2000000000008"
GTIN_BAD = "2000000000005"
#: r10's marker barcode: a stand-in gtin check faults on it (used nowhere else)
GTIN_MARK = "2000000000015"
#: the words of the main world's titles: none may reach a record of the unit
TITLE_WORDS = ("zelquor", "ruby", "silk", "glow", "dock", "wallet", "atomizer", "replica", "rinse", "coral",
               "canvas", "tote", "night oud", "http", "/")
#: the stand-in gate's words: word -> group
WORDS = {"lipstick": "makeup", "makeup": "makeup", "shampoo": "haircare", "serum": "skincare",
         "gadget": "electronics", "electronics": "electronics"}


# ------------------------------------------------------------------------------------------------------------------
# the precedent modules, the belt, the names
# ------------------------------------------------------------------------------------------------------------------

def _d09():
    """The D09 rows' module (the rig, the fixture products, _set, _run, _report, _mods)."""
    return importlib.import_module("tests.test_s81_d09_feed_walker")


def _hra():
    """The HR-a rows' module (the belt)."""
    return importlib.import_module("tests.test_hra_reader_shop_rows")


def _cg():
    return importlib.import_module("app.services.category_gate")


def _belt(monkeypatch):
    """HR-a's belt (every ENABLE_* variable and every knob of its list removed, the rig's synthetic database
    names set), then the lexicon path removed so that the gate reads the lexicon as base holds it."""
    _hra()._clean_env(monkeypatch)
    monkeypatch.delenv(LEXICON_KNOB, raising=False)


def _mods():
    return _d09()._mods()


def _name(mod, name):
    """A name of the walker; an AssertionError (never an AttributeError) when it is missing."""
    assert hasattr(mod, name), "the walker has no %s" % name
    return getattr(mod, name)


def _unit_names(fw):
    for name in ("CATEGORY_COUNT_FLAG", "CAT_GROUPS", "CAT_LOG_KEYS", "CAT_KIND_LINES_MAX",
                 "category_count_enabled", "_cat_group", "_cat_note", "_log_cat"):
        _name(fw, name)


# ------------------------------------------------------------------------------------------------------------------
# the stand-in gate and the faults
# ------------------------------------------------------------------------------------------------------------------

class _Result:
    def __init__(self, pairs):
        self.non_fragrance = tuple(pairs)


class _Scan:
    """A stand-in for category_gate.scan: every word of WORDS is a hit of its group; FAULT_WORD raises. Every
    call's texts are recorded."""

    def __init__(self):
        self.calls = []

    def __call__(self, texts):
        texts = list(texts or ())
        self.calls.append(texts)
        pairs = []
        for text in texts:
            for word in str(text).casefold().split():
                if word == FAULT_WORD:
                    raise RuntimeError("invented fault")
                if word in WORDS:
                    pairs.append((WORDS[word], word))
        return _Result(pairs)


def _stand_in(monkeypatch):
    scan = _Scan()
    monkeypatch.setattr(_cg(), "scan", scan)
    return scan


class _Bad:
    """Every read of it raises LookupError."""

    def __getattr__(self, name):
        raise LookupError("invented")

    def __getitem__(self, key):
        raise LookupError("invented")

    def __iter__(self):
        raise LookupError("invented")

    def __len__(self):
        raise LookupError("invented")

    def __bool__(self):
        raise LookupError("invented")

    def __contains__(self, key):
        raise LookupError("invented")


# ------------------------------------------------------------------------------------------------------------------
# the invented worlds
# ------------------------------------------------------------------------------------------------------------------

def _variant(i, barcode=""):
    return {"available": True, "barcode": barcode, "compare_at_price": None, "id": 9000 + i, "price": "45.000",
            "sku": "CAT-%d" % i, "title": "Default Title"}


def _shop(d09, i, title, ptype, variants=None, tags=None):
    kw = {"title": title, "product_type": ptype, "tags": tags or []}
    if variants is not None:
        kw["variants"] = variants
    return d09._shop_product(i, **kw)


def _woo(d09, i, name, cats, variations=None):
    kw = {"id": 8000 + i, "name": name, "sku": "CATW-%d" % i, "categories": [{"name": c} for c in cats]}
    if variations is not None:
        kw["variations"] = variations
    return d09._woo_product(**kw)


def _shop_host(d09, host, products, rank):
    return [d09._merchant(host, rank=rank)], {"https://" + host + "/products.json": d09._shop_page(products)}


def _woo_host(d09, host, products, rank):
    return ([d09._merchant(host, mechanism="woo_store_json", rank=rank)],
            {"https://" + host + "/wp-json": d09._woo_page(products)})


def _join(*parts):
    merchants, routes = [], {}
    for m, r in parts:
        merchants.extend(m)
        routes.update(r)
    return merchants, routes


def _main_world(d09, empty_host=False, more_shop=()):
    """One Shopify host and one Woo host; drops of every kind: non_fragrance of each group (title hit, kind hit,
    other, none), accessory, counterfeit."""
    shop = [
        _shop(d09, 0, "Zelquor Lipstick Ruby", "Makeup", [_variant(0, GTIN_OK), _variant(1)]),
        _shop(d09, 1, "Zelquor Silk Bar", "Shampoo", [_variant(2, GTIN_BAD)]),
        _shop(d09, 2, "Zelquor Serum Glow", "", [_variant(3, GTIN_OK)]),
        _shop(d09, 3, "Zelquor Gadget Dock", "Electronics", [_variant(4)]),
        _shop(d09, 4, "Leather Wallet", "Accessories", [_variant(5)]),
        _shop(d09, 5, TITLE_ACCESSORY, "Makeup", [_variant(6)]),
        _shop(d09, 6, TITLE_COPY, "Perfume", [_variant(7)]),
    ]
    woo = [
        _woo(d09, 0, "Zelquor Rinse", ["Shampoo", "Hair Care"], [{"id": 11}, {"id": 12}]),
        _woo(d09, 1, "Zelquor Lipstick Coral", ["Makeup"], [{"id": 13}]),
        _woo(d09, 2, "Zelquor Canvas Tote", ["Bags"]),
        _woo(d09, 3, TITLE_ACCESSORY, ["Shampoo"]),
        _woo(d09, 4, TITLE_COPY, []),
    ]
    shop = shop + list(more_shop)  # r12's second case adds one product
    parts = [_shop_host(d09, SHOP_A, shop, 1), _woo_host(d09, WOO_A, woo, 2)]
    if empty_host:
        # no route: the rig answers 404 and the host ends with no product read
        parts.append(([d09._merchant(SHOP_Z, rank=3)], {}))
    return _join(*parts)


def _ints(**kw):
    return tuple(kw.get(k, 0) for k in CAT_KEYS)


def _host_line(host, products, non_fragrance, counterfeit, accessory):
    return HOST_FMT % (PREFIX, host, "ok", 1, products, 0, 0, 0, 0, 0, non_fragrance, counterfeit, accessory,
                       0, 0, 0, 0, 0, 0, 0, 0, 0)


def _cat_line(host, ints):
    return CAT_FMT % ((PREFIX, host) + tuple(ints))


def _total_line(ints):
    return TOTAL_FMT % ((PREFIX,) + tuple(ints))


def _kind_line(count, hosts, group, kind):
    return KIND_FMT % (PREFIX, count, hosts, group, kind)


MAIN_SHOP_CAT = _ints(dropped=5, makeup=1, makeup_multi=1, makeup_gtin=1, haircare=1, skincare=1, skincare_gtin=1,
                      other=1, none=1, acc_makeup=1)
MAIN_WOO_CAT = _ints(dropped=3, makeup=1, haircare=1, haircare_multi=1, none=1, acc_haircare=1)
MAIN_TOTAL_CAT = _ints(dropped=8, makeup=2, makeup_multi=1, makeup_gtin=1, haircare=2, haircare_multi=1,
                       skincare=1, skincare_gtin=1, other=1, none=2, acc_makeup=1, acc_haircare=1)
MAIN_KIND_LINES = [
    (INFO, _kind_line(2, 2, "makeup", "makeup")),
    (INFO, _kind_line(2, 2, "haircare", "shampoo")),
    (INFO, _kind_line(1, 1, "none", "-")),
    (INFO, _kind_line(1, 1, "none", "accessories")),
    (INFO, _kind_line(1, 1, "none", "bags")),
    (INFO, _kind_line(1, 1, "other", "electronics")),
    (INFO, _kind_line(1, 1, "none", "hair care")),
]


def _off_records(mode_word):
    """Every record of the main world's run with the switch off, derived from base's code by reading: the mode
    line, one host line per host, the totals line (kb_seed_common's logger)."""
    return [
        (WALKER_LOGGER, INFO, "%s mode=%s" % (PREFIX, mode_word)),
        (WALKER_LOGGER, INFO, _host_line(SHOP_A, 7, 5, 1, 1)),
        (WALKER_LOGGER, INFO, _host_line(WOO_A, 5, 3, 1, 1)),
        (COMMON_LOGGER, INFO, "%s totals juices=0 multi_merchant=0 ok=2" % PREFIX),
    ]


def _main_report():
    def entry(host, products, nf):
        return {"counts": {"accessory": 1, "counterfeit": 1, "non_fragrance": nf}, "host": host, "kept": 0,
                "notes": [], "offers": 0, "pages": 1, "products": products, "reason": "ok", "samples": []}
    return {"hosts": [entry(SHOP_A, 7, 5), entry(WOO_A, 5, 3)], "ranking": []}


def _main_on_unit():
    return ([(INFO, _cat_line(SHOP_A, MAIN_SHOP_CAT)), (INFO, _cat_line(WOO_A, MAIN_WOO_CAT)),
             (INFO, _total_line(MAIN_TOTAL_CAT))] + MAIN_KIND_LINES)


# ------------------------------------------------------------------------------------------------------------------
# the run and its readers (none of them asserts)
# ------------------------------------------------------------------------------------------------------------------

class _Run:
    def __init__(self, rc, report, records, rig, written_after):
        self.rc, self.report, self.records, self.rig = rc, report, records, rig
        self.written_after = written_after

    def unit(self):
        return [(lv, msg) for name, lv, msg in self.records if msg.startswith(UNIT)]

    def rest(self):
        return [r for r in self.records if not r[2].startswith(UNIT)]

    def rows(self):
        return [self.rig.client.rows(t) for t in TABLES]


def _walk(monkeypatch, tmp_path, caplog, world, cat=None, mode=DRY, name="cat.json", reads=None, extra=None):
    """One full walker run (``main``) over ``world``: the main switch at ``mode``, the unit's switch at ``cat``
    (None: unset), no page cap, no currency probe. ``reads`` (a recorder's list) is emptied right before the run.
    ``extra``: (name, value) pairs of other switches, set after the belt (r22).
    Returns a _Run: main's value, the report, the records of the job's loggers as (logger, level, message), the
    rig, and the number of those records logged before the report was written (None: not written)."""
    d09 = _d09()
    common, fw = d09._mods()
    merchants, routes = world
    _belt(monkeypatch)
    d09._set(monkeypatch, PAGES_KNOB, None)
    d09._set(monkeypatch, PROBES_KNOB, NO_PROBES)
    d09._set(monkeypatch, CAT_FLAG, cat)
    for flag, value in extra or ():
        d09._set(monkeypatch, flag, value)
    rig = d09.Rig(monkeypatch, common, merchants=merchants, routes=routes)
    caplog.set_level(INFO)
    start = len(caplog.records)
    at_write = []
    real_write = common.write_report

    def write_spy(path, report):
        at_write.append(len(caplog.records))
        return real_write(path, report)

    monkeypatch.setattr(common, "write_report", write_spy)
    rep = Path(tmp_path) / name
    if reads is not None:
        del reads[:]
    rc = d09._run(fw, mode, monkeypatch, ["--report", str(rep)])
    raw = caplog.records[start:]
    records = [(r.name, r.levelno, r.getMessage()) for r in raw if r.name in LOGGERS]
    written = None
    if at_write:
        written = sum(1 for r in caplog.records[start:at_write[0]] if r.name in LOGGERS)
    report = d09._report(rep) if rep.is_file() else None
    return _Run(rc, report, records, rig, written)


def _fields(msg):
    return {k: int(v) for k, v in re.findall(r"(?<!\S)([a-z_]+)=(\d+)(?!\S)", msg)}


def _unit_line(run, host):
    """The fields of the cat line of ``host`` (None when there is not exactly one)."""
    lines = [m for lv, m in run.unit() if m.startswith("%s cat host=%s " % (PREFIX, host))]
    return _fields(lines[0]) if len(lines) == 1 else None


def _host_fields(run, host):
    lines = [m for _, _, m in run.records if ("host=%s reason=" % host) in m]
    return _fields(lines[0]) if len(lines) == 1 else None


def _kind_lines(run):
    return [m for lv, m in run.unit() if m.startswith(PREFIX + " cat_kind ")]


def _nonzero(cat):
    return {k: v for k, v in dict(cat).items() if v}


def _walker_calls():
    """Every logger.<level>(...) call of the walker: (format node, call node)."""
    tree = ast.parse((ROOT / "scripts" / "cron_feed_walker.py").read_text(encoding="utf-8"))
    out = []
    for node in ast.walk(tree):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and isinstance(node.func.value, ast.Name) and node.func.value.id == "logger" and node.args):
            out.append((node.args[0], node))
    return out


# ------------------------------------------------------------------------------------------------------------------
# CONTROL rows (green at base and after the build)
# ------------------------------------------------------------------------------------------------------------------

def test_cat1_c01_switch_off_main_world_literals(monkeypatch, tmp_path, caplog):
    """(i) The switch off (unset, false, garbage) on one Shopify and one Woo host whose products hold drops of
    every kind: every record and the whole report equal base's, read off base's code, dry and apply."""
    for n, value in enumerate((None, "false", "garbage")):
        for mode, word in ((DRY, "dry"), (APPLY, "apply")):
            run = _walk(monkeypatch, tmp_path, caplog, _main_world(_d09()), cat=value, mode=mode,
                        name="c01_%d_%s.json" % (n, word))
            assert run.rc == 0, "c01: main returned %r" % (run.rc,)
            assert run.records == _off_records(word), "c01 %s %d: the records differ from base's" % (word, n)
            assert run.report == _main_report(), "c01 %s %d: the report differs from base's" % (word, n)


def test_cat1_c02_reader_files_call_guards_with_three_positionals():
    """(viii) The Salla and Zid reader files at base call fw._guards once each, three positional arguments, no
    keyword; this unit does not touch them."""
    for rel in ("scripts/feed_reader_salla.py", "scripts/feed_reader_zid.py"):
        tree = ast.parse((ROOT / rel).read_text(encoding="utf-8"))
        calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                 and n.func.attr == "_guards" and isinstance(n.func.value, ast.Name) and n.func.value.id == "fw"]
        assert len(calls) == 1, "c02: %d fw._guards calls in a reader file" % len(calls)
        assert len(calls[0].args) == 3 and not calls[0].keywords, "c02: the reader's call shape moved"


# ------------------------------------------------------------------------------------------------------------------
# RED rows (fail at base on an AssertionError; hold after the build)
# ------------------------------------------------------------------------------------------------------------------

def test_cat1_r01_names_and_values():
    """R1: the new names, their values, and the three HostWalk attributes at their start values."""
    common, fw = _mods()
    assert _name(fw, "CATEGORY_COUNT_FLAG") == CAT_FLAG, "r01: CATEGORY_COUNT_FLAG"
    assert tuple(_name(fw, "CAT_GROUPS")) == CAT_GROUPS, "r01: CAT_GROUPS is not the precedence order"
    assert tuple(_name(fw, "CAT_LOG_KEYS")) == CAT_KEYS, "r01: CAT_LOG_KEYS is not the sixteen fields in order"
    assert _name(fw, "CAT_KIND_LINES_MAX") == 100, "r01: CAT_KIND_LINES_MAX"
    for name in ("category_count_enabled", "_cat_group", "_cat_note", "_log_cat"):
        assert callable(_name(fw, name)), "r01: %s is not callable" % name
    assert fw.TERM_CUT == 40, "r01: TERM_CUT moved"
    hw = fw.HostWalk({"host": READER_HOST}, {})
    assert getattr(hw, "cat_on", None) is False, "r01: HostWalk.cat_on does not start False"
    assert getattr(hw, "cat", None) == {}, "r01: HostWalk.cat does not start as an empty dict"
    assert getattr(hw, "cat_kinds", None) == {}, "r01: HostWalk.cat_kinds does not start as an empty dict"


def test_cat1_r02_switch_on_differs_only_by_the_unit_records(monkeypatch, tmp_path, caplog):
    """(ii) R2: the same world ON differs from OFF only by the records whose message starts with the prefix and
    " cat": requests, waits, the fetcher's construction arguments, client calls, rows, the report (no new key)
    and main's value are equal."""
    _stand_in(monkeypatch)
    for mode in (DRY, APPLY):
        off = _walk(monkeypatch, tmp_path, caplog, _main_world(_d09()), cat=None, mode=mode,
                    name="r02_off_%s.json" % mode)
        # copies taken now: the next rig chains through this rig's fetcher seam and would add to its lists
        off_waits, off_fetcher = list(off.rig.sleeps), [dict(k) for k in off.rig.pf_kwargs]
        on = _walk(monkeypatch, tmp_path, caplog, _main_world(_d09()), cat=ON, mode=mode,
                   name="r02_on_%s.json" % mode)
        assert on.unit(), "r02 %s: the switch on logged no record of the unit" % mode
        assert off.unit() == [], "r02 %s: the switch off logged a record of the unit" % mode
        assert on.rest() == off.records, "r02 %s: a record outside the unit differs" % mode
        assert on.rig.urls() == off.rig.urls(), "r02 %s: the requests differ" % mode
        assert on.rig.events == off.rig.events, "r02 %s: the client calls or requests differ" % mode
        assert (on.rig.sleeps == off_waits
                and on.rig.pf_kwargs == off_fetcher), "r02 %s: the waits or the fetcher differ" % mode
        assert on.rows() == off.rows(), "r02 %s: the written rows differ" % mode
        assert on.rc == off.rc == 0, "r02 %s: main's value differs" % mode
        assert on.report == off.report, "r02 %s: the report differs" % mode
        for entry in on.report["hosts"]:
            assert sorted(entry) == ENTRY_KEYS, "r02 %s: a host entry has a new key" % mode
        assert sorted(on.report) == ["hosts", "ranking"], "r02 %s: the report has a new key" % mode


PRECEDENCE = [
    # (title, kinds, group, scans): scans is the number of gate calls (None: not pinned)
    ("Zelquor Lipstick", [], "makeup", 1),
    ("Zelquor Shampoo", ["Lipstick"], "haircare", 1),
    ("Zelquor Serum", [], "skincare", 1),
    ("Zelquor Gadget", ["Lipstick"], "other", 1),
    ("Zelquor Rinse", ["Lipstick"], "makeup", 2),
    ("Zelquor Rinse", ["Serum", "Shampoo"], "haircare", 2),
    ("Zelquor Rinse", ["Gadget", "Serum", "Shampoo", "Lipstick"], "makeup", 2),
    ("Zelquor Rinse", ["Gadget", "Bags"], "other", 2),
    ("Zelquor Rinse", ["Bags"], "none", 2),
    ("Zelquor Rinse", [], "none", None),
    ("Serum Shampoo", [], "haircare", 1),
    ("Shampoo Serum", [], "haircare", 1),
    ("Serum Lipstick", [], "makeup", 1),
    ("Gadget Serum", [], "skincare", 1),
    ("Serum Gadget", [], "skincare", 1),
    ("Gadget Lipstick", [], "makeup", 1),
    ("Shampoo Gadget", [], "haircare", 1),
] + [(" ".join(p), [], "makeup", 1) for p in itertools.permutations(("Lipstick", "Shampoo", "Serum"))]


@pytest.mark.parametrize("title,kinds,group,scans", PRECEDENCE, ids=["p%02d" % i for i in range(len(PRECEDENCE))])
def test_cat1_r03_precedence_with_a_stand_in_gate(monkeypatch, title, kinds, group, scans):
    """(iii) R5 on _cat_group: the title's groups; only when none, ONE scan over the kinds in order; then makeup,
    haircare, skincare, else other, else none. A title hit means the kinds are not scanned."""
    _belt(monkeypatch)
    common, fw = _mods()
    cat_group = _name(fw, "_cat_group")
    scan = _stand_in(monkeypatch)
    got = cat_group(title, list(kinds))
    assert got == group, "r03: group %r, want %r" % (got, group)
    assert scan.calls and scan.calls[0] == [title], "r03: the first gate call is not over the title alone"
    if scans is not None:
        assert len(scan.calls) == scans, "r03: %d gate calls, want %d" % (len(scan.calls), scans)
    if scans == 2:
        assert scan.calls[1] == list(kinds), "r03: the second gate call is not one call over the kinds in order"


def test_cat1_r04_real_gate_on_three_category_words(monkeypatch, tmp_path, caplog):
    """(iii) The gate's real scan and the lexicon as base holds it: a lipstick, a shampoo and a moisturizer title
    are dropped as non_fragrance and land in makeup, haircare and skincare. The gate's lexicon cache is reset at
    the top through monkeypatch, so that teardown puts back what was there."""
    cg = _cg()
    monkeypatch.setitem(cg._LEXICON_CACHE, "key", None)
    monkeypatch.setitem(cg._LEXICON_CACHE, "lexicon", None)
    monkeypatch.setattr(cg, "_LEXICON_WARNED", set())
    common, fw = _mods()
    _unit_names(fw)
    d09 = _d09()
    shop = [_shop(d09, 0, "Zelquor Lipstick", "", [_variant(0)]),
            _shop(d09, 1, "Zelquor Shampoo", "", [_variant(1)]),
            _shop(d09, 2, "Zelquor Moisturizer", "", [_variant(2)])]
    run = _walk(monkeypatch, tmp_path, caplog, _shop_host(d09, SHOP_R, shop, 1), cat=ON, name="r04.json")
    got = _unit_line(run, SHOP_R)
    assert got is not None, "r04: no single cat line for the host"
    want = dict(zip(CAT_KEYS, _ints(dropped=3, makeup=1, haircare=1, skincare=1)))
    assert got == want, "r04: the cat line is %s" % sorted(_nonzero(got).items())


def test_cat1_r05_exact_lines_of_the_main_world(monkeypatch, tmp_path, caplog):
    """(iv, vi) R6: switch on, the unit's records of the main world, exact and in order: one cat line per host,
    the cat_total line, the kinds table (dry and apply give the same lines)."""
    common, fw = _mods()
    _unit_names(fw)
    _stand_in(monkeypatch)
    for mode in (DRY, APPLY):
        run = _walk(monkeypatch, tmp_path, caplog, _main_world(_d09()), cat=ON, mode=mode, name="r05_%s.json" % mode)
        got = run.unit()
        want = _main_on_unit()
        assert len(got) == len(want), "r05 %s: %d unit records, want %d" % (mode, len(got), len(want))
        for i, (g, w) in enumerate(zip(got, want)):
            assert g == w, "r05 %s: unit record %d differs" % (mode, i)
        names = {name for name, lv, msg in run.records if msg.startswith(UNIT)}
        assert names == {WALKER_LOGGER}, "r05 %s: a unit record is not on the walker's logger" % mode


def test_cat1_r06_sums_and_the_accessory_field(monkeypatch, tmp_path, caplog):
    """(iv) R4: per host makeup + haircare + skincare + other + none = dropped = the host line's non_fragrance;
    cat_total is the sum over the hosts; an accessory drop moves only its acc_ field (no dropped, no kinds)."""
    common, fw = _mods()
    _unit_names(fw)
    _stand_in(monkeypatch)
    run = _walk(monkeypatch, tmp_path, caplog, _main_world(_d09()), cat=ON, name="r06.json")
    total = dict.fromkeys(CAT_KEYS, 0)
    for host in (SHOP_A, WOO_A):
        cat = _unit_line(run, host)
        assert cat is not None, "r06: no single cat line for a host"
        hostline = _host_fields(run, host)
        assert cat["dropped"] == hostline["non_fragrance"], "r06: dropped is not the host line's non_fragrance"
        parts = sum(cat[k] for k in ("makeup", "haircare", "skincare", "other", "none"))
        assert parts == cat["dropped"], "r06: the groups add up to %d, dropped is %d" % (parts, cat["dropped"])
        for k in CAT_KEYS:
            total[k] += cat[k]
    lines = [m for lv, m in run.unit() if m.startswith(PREFIX + " cat_total ")]
    assert len(lines) == 1, "r06: %d cat_total lines" % len(lines)
    assert _fields(lines[0]) == total, "r06: cat_total is not the sum over the hosts"
    d09 = _d09()
    acc = [_shop(d09, 0, TITLE_ACCESSORY, "Serum", [_variant(0, GTIN_OK), _variant(1)])]
    run = _walk(monkeypatch, tmp_path, caplog, _shop_host(d09, SHOP_S, acc, 1), cat=ON, name="r06_acc.json")
    cat = _unit_line(run, SHOP_S)
    assert cat is not None, "r06: no single cat line for the accessory host"
    assert _nonzero(cat) == {"acc_skincare": 1}, "r06: the accessory drop moved %s" % sorted(_nonzero(cat))
    assert _host_fields(run, SHOP_S)["accessory"] == 1, "r06: the host line's accessory moved"
    assert _kind_lines(run) == [], "r06: an accessory drop reached the kinds table"


def test_cat1_r07_multi_and_gtin(monkeypatch, tmp_path, caplog):
    """(v) R4: multi = more than one variant dict (Shopify) or more than one variations entry (Woo); gtin = a
    variant barcode the check accepts (Shopify only); both only for makeup, haircare and skincare."""
    common, fw = _mods()
    _unit_names(fw)
    _stand_in(monkeypatch)
    d09 = _d09()
    shop = [
        _shop(d09, 0, "Zelquor Lipstick One", "", [_variant(0), _variant(1)]),
        _shop(d09, 1, "Zelquor Lipstick Two", "", [_variant(2, GTIN_OK)]),
        _shop(d09, 2, "Zelquor Lipstick Three", "", [_variant(3, GTIN_BAD)]),
        _shop(d09, 3, "Zelquor Lipstick Four", "", [_variant(4, GTIN_BAD), _variant(5, GTIN_OK)]),
        _shop(d09, 4, "Zelquor Lipstick Five", "", ["junk", _variant(6)]),
        _shop(d09, 5, "Zelquor Serum One", "", [_variant(7), _variant(8, GTIN_OK)]),
        _shop(d09, 6, "Zelquor Shampoo One", "", [_variant(9, GTIN_OK)]),
        _shop(d09, 7, "Zelquor Gadget One", "", [_variant(10), _variant(11, GTIN_OK)]),
    ]
    woo = [
        _woo(d09, 0, "Zelquor Lipstick One", [], [{"id": 1}, {"id": 2}]),
        _woo(d09, 1, "Zelquor Lipstick Two", [], [{"id": 3}]),
        _woo(d09, 2, "Zelquor Lipstick Three", []),
        _woo(d09, 3, "Zelquor Serum Two", [], [{"id": 4}, {"id": 5}, {"id": 6}]),
    ]
    world = _join(_shop_host(d09, SHOP_M, shop, 1), _woo_host(d09, WOO_M, woo, 2))
    run = _walk(monkeypatch, tmp_path, caplog, world, cat=ON, name="r07.json")
    want = {
        SHOP_M: _ints(dropped=8, makeup=5, makeup_multi=2, makeup_gtin=2, haircare=1, haircare_gtin=1, skincare=1,
                      skincare_multi=1, skincare_gtin=1, other=1),
        WOO_M: _ints(dropped=4, makeup=3, makeup_multi=1, skincare=1, skincare_multi=1),
    }
    for host, ints in want.items():
        got = _unit_line(run, host)
        assert got is not None, "r07: no single cat line for a host"
        assert got == dict(zip(CAT_KEYS, ints)), "r07: the cat line is %s" % sorted(_nonzero(got).items())


def test_cat1_r08_kinds_table(monkeypatch, tmp_path, caplog):
    """(vi) R4 and R6: each product's distinct non-empty folds count once (no fold: the empty one, written -);
    count and hosts over two hosts; count descending, then the fold by code point; the cut at TERM_CUT with
    its end space dropped; the group of the name alone."""
    common, fw = _mods()
    _unit_names(fw)
    _stand_in(monkeypatch)
    d09 = _d09()
    shop = [
        _shop(d09, 0, "Zelquor Lipstick One", "Make-Up & Lips", [_variant(0)]),
        _shop(d09, 1, "Zelquor Lipstick Two", "Make-Up & Lips", [_variant(1)]),
        _shop(d09, 2, "Zelquor Lipstick Three", "Shampoo", [_variant(2)]),
        _shop(d09, 3, "Zelquor Lipstick Four", LONG_KIND, [_variant(3)]),
        _shop(d09, 4, "Zelquor Lipstick Five", "", [_variant(4)]),
        _shop(d09, 5, "Zelquor Lipstick Six", "--", [_variant(5)]),
    ]
    woo = [
        _woo(d09, 0, "Zelquor Lipstick Seven", ["MAKE UP & LIPS"]),
        _woo(d09, 1, "Zelquor Lipstick Eight", ["Shampoo", "SHAMPOO"]),
        _woo(d09, 2, "Zelquor Lipstick Nine", ["Shampoo"]),
    ]
    world = _join(_shop_host(d09, SHOP_K, shop, 1), _woo_host(d09, WOO_K, woo, 2))
    run = _walk(monkeypatch, tmp_path, caplog, world, cat=ON, name="r08.json")
    want = [_kind_line(3, 2, "none", "make up and lips"), _kind_line(3, 2, "haircare", "shampoo"),
            _kind_line(2, 1, "none", "-"), _kind_line(1, 1, "none", LONG_CUT)]
    got = _kind_lines(run)
    assert len(got) == len(want), "r08: %d cat_kind lines, want %d" % (len(got), len(want))
    for i, (g, w) in enumerate(zip(got, want)):
        assert g == w, "r08: cat_kind line %d differs" % i
    assert _unit_line(run, SHOP_K)["makeup"] == 6 and _unit_line(run, WOO_K)["makeup"] == 3, "r08: makeup counts"


def test_cat1_r09_kinds_table_bound(monkeypatch, tmp_path, caplog):
    """(vi) R6: more than CAT_KIND_LINES_MAX distinct kinds give exactly CAT_KIND_LINES_MAX lines, the most
    frequent kept."""
    common, fw = _mods()
    _unit_names(fw)
    _stand_in(monkeypatch)
    d09 = _d09()
    shop = [_shop(d09, i, "Zelquor Lipstick", "ZZ Frequent", [_variant(i)]) for i in (0, 1)]
    shop += [_shop(d09, 2 + i, "Zelquor Lipstick", "Kind %03d" % i, [_variant(2 + i)]) for i in range(101)]
    run = _walk(monkeypatch, tmp_path, caplog, _shop_host(d09, SHOP_B, shop, 1), cat=ON, name="r09.json")
    got = _kind_lines(run)
    assert len(got) == 100, "r09: %d cat_kind lines, want 100" % len(got)
    assert got[0] == _kind_line(2, 1, "none", "zz frequent"), "r09: the most frequent kind is not first"
    assert got[1] == _kind_line(1, 1, "none", "kind 000"), "r09: the second line is not the first single kind"
    assert got[-1] == _kind_line(1, 1, "none", "kind 098"), "r09: the last line is not the 99th single kind"
    assert _unit_line(run, SHOP_B)["dropped"] == 103, "r09: dropped is not 103"


def test_cat1_r10_a_fault_in_the_helper_is_counted(monkeypatch, tmp_path, caplog):
    """(vii) R4 and R7: one product's fault in the helper is counted in error (the product stays in dropped and
    nowhere else); requests, client calls, rows, the report and main's value equal the switch-off run's. A fifth
    product's fault comes AFTER its group is known (its gtin check raises): it too stands in dropped and error
    only, never in its group, its multi or the kinds table (R4 (e): the counts are applied last)."""
    common, fw = _mods()
    _unit_names(fw)
    _stand_in(monkeypatch)
    d09 = _d09()
    shop = [_shop(d09, 0, "Zelquor Lipstick One", "", [_variant(0)]),
            _shop(d09, 1, "Zelquor Lipstick Faultline", "", [_variant(1)]),
            _shop(d09, 2, "Zelquor Serum One", "", [_variant(2)]),
            d09._shop_product(3),
            _shop(d09, 4, "Zelquor Lipstick Seven", "", [_variant(4, GTIN_MARK), _variant(5)])]
    kb = common.kb_leaf()
    real_check = kb.gtin_check_digit_ok

    def check(code, *a, **k):
        # the marker (the first variant of the fifth product) faults; every other code reaches the real check
        if str(code) == GTIN_MARK:
            raise ValueError("invented")
        return real_check(code, *a, **k)

    monkeypatch.setattr(kb, "gtin_check_digit_ok", check)
    off = _walk(monkeypatch, tmp_path, caplog, _shop_host(d09, SHOP_F, shop, 1), cat=None, mode=APPLY,
                name="r10_off.json")
    on = _walk(monkeypatch, tmp_path, caplog, _shop_host(d09, SHOP_F, shop, 1), cat=ON, mode=APPLY,
               name="r10_on.json")
    cat = _unit_line(on, SHOP_F)
    assert cat is not None, "r10: no single cat line for the host"
    assert _nonzero(cat) == {"dropped": 4, "makeup": 1, "skincare": 1, "error": 2}, \
        "r10: the cat line is %s" % sorted(_nonzero(cat).items())
    assert _kind_lines(on) == [_kind_line(2, 1, "none", "-")], "r10: the faulted product reached the kinds table"
    assert on.rest() == off.records, "r10: a record outside the unit differs"
    assert on.rig.events == off.rig.events and on.rows() == off.rows(), "r10: the requests, calls or rows differ"
    assert on.report == off.report and on.rc == off.rc == 0, "r10: the report or main's value differs"
    assert all("invented" not in m for _, _, m in on.records), "r10: an exception text reached the log"


def test_cat1_r11_a_fault_in_a_host_block_is_cat_skipped(monkeypatch, tmp_path, caplog):
    """(vii) R7: an exception in a host's cat line or the adding of its counts gives ONE warning cat_skipped with
    the host and the type name; the next host's cat line, the report and main's value are as they were."""
    common, fw = _mods()
    _unit_names(fw)
    _stand_in(monkeypatch)
    off = _walk(monkeypatch, tmp_path, caplog, _main_world(_d09()), cat=None, name="r11_off.json")

    def note(walk, *a, **k):
        if walk.host == SHOP_A:
            walk.cat = _Bad()
            walk.cat_kinds = _Bad()

    monkeypatch.setattr(fw, "_cat_note", note)
    on = _walk(monkeypatch, tmp_path, caplog, _main_world(_d09()), cat=ON, name="r11_on.json")
    warns = [(lv, m) for lv, m in on.unit() if lv == WARNING]
    assert warns == [(WARNING, SKIPPED_FMT % (PREFIX, SHOP_A, "LookupError"))], "r11: the warnings are %d" % len(warns)
    assert _unit_line(on, WOO_A) is not None, "r11: the next host has no cat line"
    assert on.rest() == off.records, "r11: a record outside the unit differs"
    assert on.report == off.report and on.rc == off.rc == 0, "r11: the report or main's value differs"
    assert all("invented" not in m for _, _, m in on.records), "r11: an exception text reached the log"


def test_cat1_r12_a_fault_in_the_last_lines_is_cat_lines_skipped(monkeypatch, tmp_path, caplog):
    """(vii) R7: an exception in the last lines gives ONE warning cat_lines_skipped with the type name; the report
    is still written and main returns as at base. First case: _log_cat replaced by one that raises. Second case:
    the REAL _log_cat, whose group lookup of a kind raises (the stand-in gate's fault word as the product_type of
    a product whose TITLE hits makeup, so its own note never scans its kinds)."""
    common, fw = _mods()
    _unit_names(fw)
    _stand_in(monkeypatch)
    off = _walk(monkeypatch, tmp_path, caplog, _main_world(_d09()), cat=None, name="r12_off.json")

    def boom(*a, **k):
        raise KeyError("invented")

    real_log_cat = fw._log_cat
    monkeypatch.setattr(fw, "_log_cat", boom)
    on = _walk(monkeypatch, tmp_path, caplog, _main_world(_d09()), cat=ON, name="r12_on.json")
    warns = [(lv, m) for lv, m in on.unit() if lv == WARNING]
    assert warns == [(WARNING, LINES_SKIPPED_FMT % (PREFIX, "KeyError"))], "r12: the warnings are %d" % len(warns)
    assert on.unit()[-1] == warns[0], "r12: a unit record follows the warning"
    assert on.written_after is not None, "r12: the report was not written"
    assert on.report == off.report and on.rc == off.rc == 0, "r12: the report or main's value differs"
    assert on.rest() == off.records, "r12: a record outside the unit differs"
    monkeypatch.setattr(fw, "_log_cat", real_log_cat)
    d09 = _d09()
    more = [_shop(d09, 7, "Zelquor Lipstick Eight", "Faultline", [_variant(8)])]
    off = _walk(monkeypatch, tmp_path, caplog, _main_world(d09, more_shop=more), cat=None,
                name="r12_off_real.json")
    on = _walk(monkeypatch, tmp_path, caplog, _main_world(d09, more_shop=more), cat=ON,
               name="r12_on_real.json")
    warns = [(lv, m) for lv, m in on.unit() if lv == WARNING]
    assert warns == [(WARNING, LINES_SKIPPED_FMT % (PREFIX, "RuntimeError"))], \
        "r12 real: the warnings are %d" % len(warns)
    assert on.unit()[-1] == warns[0], "r12 real: a unit record follows the warning"
    assert on.written_after is not None, "r12 real: the report was not written"
    assert on.report == off.report and on.rc == off.rc == 0, "r12 real: the report or main's value differs"
    assert on.rest() == off.records, "r12 real: a record outside the unit differs"
    assert all("invented" not in m for _, _, m in on.records), "r12 real: an exception text reached the log"


def test_cat1_r13_reader_call_shape(monkeypatch):
    """(viii) R4 (b): _guards with three positional arguments (the Salla and Zid shape) on a walk whose cat_on is
    True: the surface's text after the title is the one kind; a surface that does not start with the title gives
    the empty kind, never the surface; an empty category gives the empty kind."""
    _belt(monkeypatch)
    common, fw = _mods()
    _unit_names(fw)
    cases = (
        ("Zelquor Rinse", "Zelquor Rinse Shampoo", {"dropped": 1, "haircare": 1}, {"shampoo": 1}),
        ("Zelquor Rinse", "Other Shampoo", {"dropped": 1, "none": 1}, {"": 1}),
        ("Zelquor Rinse", "Zelquor Rinse ", {"dropped": 1, "none": 1}, {"": 1}),
    )
    for title, surface, cat, kinds in cases:
        scan = _stand_in(monkeypatch)
        hw = fw.HostWalk({"host": READER_HOST}, {})
        hw.cat_on = True
        assert fw._guards(hw, title, surface) is False, "r13: the answer of _guards moved"
        assert hw.counts == {"non_fragrance": 1}, "r13: the bumps of _guards moved"
        assert _nonzero(hw.cat) == cat, "r13: the counts are %s" % sorted(_nonzero(hw.cat).items())
        assert dict(hw.cat_kinds) == kinds, "r13: the kinds table holds %d folds" % len(hw.cat_kinds)
        seen = [t for call in scan.calls for t in call]
        assert "Other Shampoo" not in seen, "r13: the surface whole reached the gate as a kind"


def test_cat1_r14_one_switch_read_per_run(monkeypatch, tmp_path, caplog):
    """R2: the switch's name is looked up in the environment exactly once per run, on, off or unset, over two
    hosts and twelve products (a recorder of lookups, as tests/test_wb_woo_brand_attr.py builds one)."""
    common, fw = _mods()
    _unit_names(fw)
    _stand_in(monkeypatch)
    env_class = type(os.environ)
    real = env_class.__getitem__
    seen = []

    def getitem(self, name):
        if name == CAT_FLAG:
            seen.append(name)
        return real(self, name)

    monkeypatch.setattr(env_class, "__getitem__", getitem)
    os.getenv(CAT_FLAG)
    os.environ.get(CAT_FLAG)
    assert len(seen) == 2, "r14: the recorder does not see os.getenv and .get (%d)" % len(seen)
    for n, value in enumerate((ON, None, "false")):
        _walk(monkeypatch, tmp_path, caplog, _main_world(_d09()), cat=value, name="r14_%d.json" % n, reads=seen)
        assert len(seen) == 1, "r14: %d lookups of the switch in one run, want 1" % len(seen)


def test_cat1_r15_house_idiom_table(monkeypatch):
    """R2: category_count_enabled() is the house boolean: true, 1, yes, on (any case, spaces stripped) are on;
    unset, blank, false, 0, no, off and garbage are off."""
    _belt(monkeypatch)
    d09 = _d09()
    common, fw = _mods()
    enabled = _name(fw, "category_count_enabled")
    for value in ON_SPELLINGS:
        d09._set(monkeypatch, CAT_FLAG, value)
        assert enabled() is True, "r15: an on spelling reads off"
    for value in OFF_SPELLINGS:
        d09._set(monkeypatch, CAT_FLAG, value)
        assert enabled() is False, "r15: an off spelling reads on"


def test_cat1_r16_off_calls_no_helper(monkeypatch, tmp_path, caplog):
    """R2: every off spelling: no helper of the unit runs, the gate is not called, every record is base's; on:
    the three helpers run (the spies see calls)."""
    common, fw = _mods()
    _unit_names(fw)
    scan = _stand_in(monkeypatch)
    calls = []
    for nm in ("_cat_note", "_cat_group", "_log_cat"):
        real = getattr(fw, nm)

        def spy(*a, _real=real, _nm=nm, **k):
            calls.append(_nm)
            return _real(*a, **k)

        monkeypatch.setattr(fw, nm, spy)
    for n, value in enumerate(OFF_SPELLINGS):
        run = _walk(monkeypatch, tmp_path, caplog, _main_world(_d09()), cat=value, name="r16_%d.json" % n)
        assert calls == [] and scan.calls == [], "r16: off spelling %d ran a helper or the gate" % n
        assert run.records == _off_records("dry"), "r16: off spelling %d changed a record" % n
    _walk(monkeypatch, tmp_path, caplog, _main_world(_d09()), cat=ON, name="r16_on.json")
    assert {"_cat_note", "_cat_group", "_log_cat"} <= set(calls), "r16: the spies saw no call with the switch on"


def test_cat1_r17_guards_signature_answers_and_bumps(monkeypatch):
    """R3: _guards(walk, title, surface, product=None, kinds=None); its answers and bumps are base's, cat_on off
    or on; nothing is counted at the counterfeit drop or for a kept product; only str kinds count."""
    _belt(monkeypatch)
    common, fw = _mods()
    _unit_names(fw)
    params = inspect.signature(fw._guards).parameters
    assert list(params) == ["walk", "title", "surface", "product", "kinds"], "r17: the parameters of _guards"
    assert params["product"].default is None and params["kinds"].default is None, "r17: the defaults of _guards"
    cases = (
        ("Zelquor Rinse", "Zelquor Rinse Shampoo", False, "non_fragrance"),
        (TITLE_COPY, TITLE_COPY + " Perfume", False, "counterfeit"),
        (TITLE_ACCESSORY, TITLE_ACCESSORY + " Makeup", False, "accessory"),
        (TITLE_KEPT, TITLE_KEPT + " Perfume", True, None),
    )
    for on in (False, True):
        for title, surface, answer, bump in cases:
            scan = _stand_in(monkeypatch)
            hw = fw.HostWalk({"host": READER_HOST}, {})
            hw.cat_on = on
            got = fw._guards(hw, title, surface, product={"variants": []}, kinds=["Makeup"])
            assert got is answer, "r17: the answer of _guards moved"
            assert hw.counts == ({bump: 1} if bump else {}), "r17: the bumps of _guards moved"
            if not on or bump in ("counterfeit", None):
                assert _nonzero(hw.cat) == {} and dict(hw.cat_kinds) == {}, "r17: a count where none is due"
            if not on:
                assert scan.calls == [], "r17: the gate was called with cat_on off"
    scan = _stand_in(monkeypatch)
    hw = fw.HostWalk({"host": READER_HOST}, {})
    hw.cat_on = True
    fw._guards(hw, "Zelquor Rinse", "Zelquor Rinse Bags", product=None, kinds=[5, None, "Shampoo"])
    assert _nonzero(hw.cat) == {"dropped": 1, "haircare": 1}, "r17: a kind that is not a str counted"
    assert dict(hw.cat_kinds) == {"shampoo": 1}, "r17: a kind that is not a str reached the kinds table"


def test_cat1_r18_map_functions_pass_the_kinds(monkeypatch, tmp_path, caplog):
    """R3: map_shopify passes its product_type as the one kind (never the tags); map_woo its category names, each
    a kind, in order; a malformed Woo category ends the host as at base, switch on or off."""
    common, fw = _mods()
    _unit_names(fw)
    scan = _stand_in(monkeypatch)
    d09 = _d09()
    shop = [_shop(d09, 0, "Zelquor Rinse", "Bags", [_variant(0)], tags=["Shampoo"])]
    woo = [_woo(d09, 0, "Zelquor Rinse", ["Bags", "Shampoo"])]
    world = _join(_shop_host(d09, SHOP_T, shop, 1), _woo_host(d09, WOO_T, woo, 2))
    run = _walk(monkeypatch, tmp_path, caplog, world, cat=ON, name="r18.json")
    assert scan.calls[:4] == [["Zelquor Rinse"], ["Bags"], ["Zelquor Rinse"], ["Bags", "Shampoo"]], \
        "r18: the gate calls are not the titles then the kinds of each product"
    assert _nonzero(_unit_line(run, SHOP_T)) == {"dropped": 1, "none": 1}, "r18: the tags reached the kinds"
    assert _nonzero(_unit_line(run, WOO_T)) == {"dropped": 1, "haircare": 1}, "r18: the Woo kinds were not read"
    bad = d09._woo_product(id=8100, name="Zelquor Rinse", sku="CATW-X", categories=[{"name": 5}])
    for n, value in enumerate((None, ON)):
        run = _walk(monkeypatch, tmp_path, caplog, _woo_host(d09, WOO_X, [bad], 1), cat=value,
                    name="r18_bad_%d.json" % n)
        reasons = [h["reason"] for h in run.report["hosts"]]
        assert reasons == ["error_TypeError"], "r18: a malformed category no longer ends the host as at base"
    assert _unit_line(run, WOO_X) is not None, "r18: the host ended by an error has no cat line"


def test_cat1_r19_formats_census_and_lazy_gate_import():
    """R6 and R2: exactly one logger call of the walker carries each of the unit's five markers, with its exact
    format, at its level, under the census rules, holding no other unit's marker; the gate is imported by the
    unit only inside _cat_group (never at module level)."""
    calls = _walker_calls()
    for marker, level, fmt in UNIT_CALLS:
        mine = [(f, c) for f, c in calls if isinstance(f, ast.Constant) and isinstance(f.value, str)
                and marker in f.value]
        assert len(mine) == 1, "r19: %d logger calls carry %r" % (len(mine), marker)
        f, call = mine[0]
        assert f.value == fmt, "r19: the format of %r differs" % marker
        assert call.func.attr == level, "r19: the level of %r differs" % marker
        assert set(re.findall(r"%.", fmt.replace("%%", ""))) <= {"%s", "%d"}, "r19: a directive in %r" % marker
        assert not call.keywords, "r19: a keyword in the call of %r" % marker
        for node in ast.walk(call):
            assert not isinstance(node, ast.JoinedStr), "r19: an f-string in %r" % marker
            assert not (isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Mod, ast.Add))), \
                "r19: a % or + operator in %r" % marker
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                assert node.func.id not in ("str", "repr", "format"), "r19: a str, repr or format call"
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                assert node.func.attr not in ("format", "join", "dumps"), "r19: a format, join or dumps call"
        held = [m for m in MARKERS if m in fmt]
        assert not held, "r19: the format of %r holds another census marker" % marker
    tree = ast.parse((ROOT / "scripts" / "cron_feed_walker.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [a.name for a in node.names] + [node.module or ""] if isinstance(node, ast.ImportFrom) \
                else [a.name for a in node.names]
            assert not any("category_gate" in n for n in names), "r19: the gate is imported at module level"
    unit = [fn for fn in tree.body if isinstance(fn, ast.FunctionDef) and fn.name == "_cat_group"]
    assert len(unit) == 1, "r19: no module-level function _cat_group"
    inside = [n for n in ast.walk(unit[0]) if isinstance(n, ast.ImportFrom)
              and ("category_gate" in (n.module or "") or any(a.name == "category_gate" for a in n.names))]
    assert len(inside) == 1, "r19: _cat_group does not import the gate itself"
    for fn in tree.body:
        if isinstance(fn, ast.FunctionDef) and fn.name in ("_cat_note", "_log_cat", "category_count_enabled"):
            for n in ast.walk(fn):
                if isinstance(n, (ast.Import, ast.ImportFrom)):
                    text = " ".join([a.name for a in n.names] + [getattr(n, "module", "") or ""])
                    assert "category_gate" not in text, "r19: a unit helper other than _cat_group imports the gate"


def test_cat1_r20_places_of_the_lines(monkeypatch, tmp_path, caplog):
    """R6: each host's cat line is the record right after its host line, for every host (one with no product
    read: all zeros); cat_total right after the totals line, the cat_kind lines right after it; the report is
    written after the last of them."""
    common, fw = _mods()
    _unit_names(fw)
    _stand_in(monkeypatch)
    run = _walk(monkeypatch, tmp_path, caplog, _main_world(_d09(), empty_host=True), cat=ON, name="r20.json")
    msgs = [m for _, _, m in run.records]
    want = {SHOP_A: _cat_line(SHOP_A, MAIN_SHOP_CAT), WOO_A: _cat_line(WOO_A, MAIN_WOO_CAT),
            SHOP_Z: _cat_line(SHOP_Z, _ints())}
    for host, line in want.items():
        at = [i for i, m in enumerate(msgs) if ("host=%s reason=" % host) in m]
        assert len(at) == 1, "r20: %d host lines for a host" % len(at)
        nxt = msgs[at[0] + 1] if at[0] + 1 < len(msgs) else None
        assert nxt == line, "r20: the record after a host line is not its cat line"
    totals = [i for i, m in enumerate(msgs) if m.startswith(PREFIX + " totals ")]
    assert len(totals) == 1, "r20: %d totals lines" % len(totals)
    t = totals[0]
    assert msgs[t + 1].startswith(PREFIX + " cat_total "), "r20: the record after the totals line is not cat_total"
    tail = msgs[t + 2:]
    assert tail and all(m.startswith(PREFIX + " cat_kind ") for m in tail), "r20: cat_kind lines do not follow"
    assert run.written_after == len(run.records), "r20: a record of the job was logged after the report write"


def test_cat1_r21_no_title_word_in_the_unit_records(monkeypatch, tmp_path, caplog):
    """R6: no title, product word or address of the world reaches a record of the unit (the shops' own kind
    names, folded, are the only page text)."""
    common, fw = _mods()
    _unit_names(fw)
    _stand_in(monkeypatch)
    run = _walk(monkeypatch, tmp_path, caplog, _main_world(_d09()), cat=ON, name="r21.json")
    unit = run.unit()
    assert unit, "r21: no record of the unit"
    for _, msg in unit:
        low = msg.casefold()
        held = [w for w in TITLE_WORDS if w in low]
        assert not held, "r21: %d title words reached a unit record" % len(held)


def test_cat1_r22_cat_line_next_beside_another_units_host_line(monkeypatch, tmp_path, caplog):
    """R6 (a) beside another unit's per-host line: CK2a's cleaner in its dry mode (the name clean_mode() reads,
    set here through the D09 setter; it counts only and logs a clean host= line per host) and the switch on: for
    every host the record right after its host line is its cat line, and that host's clean line stands after
    the cat line and before the next host line (the totals line after the last host)."""
    common, fw = _mods()
    _unit_names(fw)
    _stand_in(monkeypatch)
    clean = [(_name(fw, "PARSER_V2_FLAG"), DRY)]
    run = _walk(monkeypatch, tmp_path, caplog, _main_world(_d09(), empty_host=True), cat=ON, name="r22.json",
                extra=clean)
    msgs = [m for _, _, m in run.records]
    want = {SHOP_A: _cat_line(SHOP_A, MAIN_SHOP_CAT), WOO_A: _cat_line(WOO_A, MAIN_WOO_CAT),
            SHOP_Z: _cat_line(SHOP_Z, _ints())}
    starts = sorted(i for i, m in enumerate(msgs) if any(("host=%s reason=" % h) in m for h in want))
    totals = [i for i, m in enumerate(msgs) if m.startswith(PREFIX + " totals ")]
    assert len(starts) == len(want) and len(totals) == 1, "r22: %d host lines, %d totals lines" % (
        len(starts), len(totals))
    for host, line in want.items():
        at = [i for i, m in enumerate(msgs) if ("host=%s reason=" % host) in m]
        assert len(at) == 1, "r22: %d host lines for a host" % len(at)
        end = min([i for i in starts if i > at[0]] + totals)
        assert msgs[at[0] + 1] == line, "r22: the record after a host line is not its cat line"
        cleans = [i for i, m in enumerate(msgs) if m.startswith("%s clean host=%s " % (PREFIX, host))]
        assert len(cleans) == 1, "r22: %d clean lines for a host" % len(cleans)
        assert at[0] + 1 < cleans[0] < end, "r22: a clean line is not between its cat line and the next host line"


def _holds_call(stmt, attr, owner=None):
    """True when ``stmt`` holds a call of ``attr`` (a bare name, or an attribute of the name ``owner``)."""
    for node in ast.walk(stmt):
        if not isinstance(node, ast.Call):
            continue
        f = node.func
        if owner is None and isinstance(f, ast.Name) and f.id == attr:
            return True
        if (isinstance(f, ast.Attribute) and f.attr == attr
                and (owner is None or (isinstance(f.value, ast.Name) and f.value.id == owner))):
            return True
    return False


def test_cat1_r23_last_lines_after_the_term_lines():
    """R6 (b), by ast over the walker's _run: among the top-level statements of _run's body, the one that holds
    the _log_cat call stands AFTER the statement `if term_dry:` (the wb2_term lines) and BEFORE the one that
    holds the common.write_report call, and it is neither that if statement nor nested in it."""
    tree = ast.parse((ROOT / "scripts" / "cron_feed_walker.py").read_text(encoding="utf-8"))
    runs = [fn for fn in tree.body if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) and fn.name == "_run"]
    body = runs[0].body if len(runs) == 1 else []
    cat_at = [i for i, s in enumerate(body) if _holds_call(s, "_log_cat")]
    assert len(cat_at) == 1, "r23: %d top-level statements of _run hold a _log_cat call, want 1" % len(cat_at)
    term_at = [i for i, s in enumerate(body)
               if isinstance(s, ast.If) and isinstance(s.test, ast.Name) and s.test.id == "term_dry"]
    write_at = [i for i, s in enumerate(body) if _holds_call(s, "write_report", "common")]
    assert len(term_at) == 1 and len(write_at) == 1, "r23: %d if term_dry statements, %d report writes" % (
        len(term_at), len(write_at))
    assert cat_at[0] != term_at[0], "r23: the _log_cat call stands inside the if term_dry statement"
    assert term_at[0] < cat_at[0], "r23: the last lines stand before the wb2_term lines"
    assert cat_at[0] < write_at[0], "r23: the last lines do not stand before the report write"
