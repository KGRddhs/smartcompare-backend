"""IMPORT-1 step 1c: the judge (scripts/kb_import_judge.py), rows of spec 5.1 as changed by the
review's reading of it.

RED rows here: r10 (the decision order), r11 (our facts for the host; the candidate case by reading
R8), r12 (freshness), r13 (the shapes' verdict), r14 (the category spy), r15 (level and confidence),
r54 (disguised, reading R6), r55 (the stricter refuses and is flagged, reading R7), r56 (our verdict
decides, not the status, reading R8), r59 (the judge's constants and the verdict's fields), r60
(own_reader_hosts). CONTROL row here: k06 (the judge fails closed: a test that raises counts as
fired, a case that cannot be built is held, a collector's disallow with our terms forbid is not
stricter; limit L4).

Step 2: r71's stand-in takes variant_key(record, product_key). New RED rows: r21 (bulk and
not_retail ask the module), r22 (own reader per category), r23 (the one door: declared words
and fail-closed answers), r24 (the door's place, once a record), r25 (the base and perfume
modules declare no hold word), r26 (the size test asks size_required).

Step 2, unit U0b: RED rows r36 to r41 and r77 to r79 (the refusal memory: the first answer, closings
as intervals, every form of the host, the keys that follow our facts, the stop key, the night, the
memory and the bad-line rule) and r89 (the own-reader line tests the category as a text first); r25
walks the categories module by ast.

The new modules are reached through ``_mod()`` (find_spec + an assertion), so every RED row fails at
base on an AssertionError inside its body. The judge is pure: every row passes its own snapshot and
its own clock; nothing is fetched.

Step 3: RED rows r98 (in the bad-line rule only, a first status written as three ASCII
digits in text reads as that number) and r99 (the categories module's stamp keyword); CONTROL rows
k11 (the host rules give the same keys with their switch set and unset) and k12 (the refusal line's
refusals and a url on a subdomain of its host); k10 also walks the host rules the memory reads.

Every host is invented under example.test; brands and titles are invented ("Testhouse Alpha",
"Slate Meadow"). No row opens a socket; the switches of the environment are cleared per row.
Hygiene: pure ASCII, LF.
"""
from __future__ import annotations

import ast
import copy
import dataclasses
import importlib
import importlib.util
import inspect
import json
import os
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

REC = "scripts.kb_import_record"
CATS = "scripts.kb_import_categories"
JUDGE = "scripts.kb_import_judge"
NOW = datetime(2026, 11, 2, 6, 0, tzinfo=timezone.utc)
HOST = "alpha.example.test"
ORIGIN = "https://alpha.example.test"
URL = ORIGIN + "/p/slate-meadow"
HEX_A = "a" * 64

STATES = ("refused", "held", "skipped", "accepted")
REASONS = (
    "past_refusal", "disguised", "host_closed", "robots_disallow", "terms_forbid", "terms_not_read",
    "robots_not_read", "method_unknown", "own_reader", "category_not_live", "size_missing",
    "price_unclear", "currency_mismatch", "brand_unclear", "copy_scent", "bulk", "not_retail",
    "level_a", "level_b", "level_c",
)
REJUDGE_REASONS = ("terms_not_read", "robots_not_read", "currency_mismatch")
VERDICT_FIELDS = ("state", "reason", "level", "confidence", "fresh", "category", "product_id",
                  "variant_id", "size_ml", "stricter")


def _present(name):
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def _mod(name):
    assert _present(name), "%s does not exist (IMPORT-1 not built)" % name
    return importlib.import_module(name)


def _attr(mod, name):
    assert hasattr(mod, name), "%s.%s is missing (IMPORT-1 not built)" % (mod.__name__, name)
    return getattr(mod, name)


def _clear_switches(monkeypatch):
    for name in list(os.environ):
        if name.startswith("ENABLE_"):
            monkeypatch.delenv(name, raising=False)


def _iso(moment):
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def _obj():
    """A record that is accepted at level A against _row()."""
    return {
        "version": 1,
        "collector": {"name": "col_one", "run_id": "run-1", "tool": "tool one", "score": None},
        "source": {"host": HOST, "url": URL, "market": "BH", "listing_id": "L1", "variant_id": "V1"},
        "collection": {
            "method": "open_page", "client_name": "TestReader/1.0", "identity": "named",
            "robots": "allow", "first_status": 200, "refusals_before": 0,
            "observed_at": _iso(NOW - timedelta(hours=1)),
            "evidence": {"file": "page-1.html", "sha256": HEX_A},
        },
        "permission": {"terms": "allowed", "terms_url": None, "terms_read_at": None},
        "product": {"category_text": "Perfume", "title_text": "Slate Meadow Eau de Parfum 100ml",
                    "brand_text": "Testhouse Alpha", "manufacturer_text": None},
        "identifiers": {"gtin": None, "mpn": None, "sku": None},
        "variant": {"size_value": "100", "size_unit": "ml", "pack_kind": "retail",
                    "shade_text": None, "option_text": None},
        "attributes": {},
        "offer": {"amount": "25.500", "list_amount": None, "currency": "BHD", "price_kind": "shelf",
                  "price_seen_in": "both", "stock": "in_stock", "stock_seen_in": "visible"},
    }


def _robots(**changes):
    out = {"state": "allow", "origin": ORIGIN, "fetched_at": _iso(NOW - timedelta(days=1)),
           "next_reread": _iso(NOW + timedelta(days=6)), "rules": {"qarenbot": [], "star": []},
           "rules_truncated": False}
    out.update(changes)
    return out


def _row(**changes):
    """Our facts for the invented host: live, our terms allowed, robots allow, BHD, BH."""
    out = {"host": HOST, "status": "live", "deny": False, "blocked_reason": None,
           "registry": [{"mechanism": "html_page", "currency": "BHD", "order": 1}],
           "robots": _robots(), "challenge": None, "tos": {"verdict": "allowed"},
           "currency_hint": "BHD", "country": "BH", "platform": None, "updated_at": None}
    out.update(changes)
    return out


def _set(obj, path, value):
    obj = copy.deepcopy(obj)
    node = obj
    for part in path[:-1]:
        node = node[part]
    node[path[-1]] = value
    return obj


class _Kit:
    def __init__(self):
        self.rec = _mod(REC)
        self.cats = _mod(CATS)
        self.judge = _mod(JUDGE)
        self.registry = _attr(self.cats, "CategoryRegistry")(_attr(self.cats, "REGISTRY"))

    def record(self, obj):
        res = self.rec.parse_line(json.dumps(obj).encode("utf-8"), 1, NOW)
        assert res.record is not None, "the crafted record parses (refusal %s)" % res.refusal
        return res.record

    def snap(self, rows=None, own=frozenset(), now=NOW):
        rows = [_row()] if rows is None else rows
        return self.judge.build_snapshot(rows, now, frozenset(own))

    def verdict(self, obj=None, rows=None, own=frozenset(), now=NOW, registry=None):
        return self.judge.judge(self.record(obj or _obj()), self.snap(rows, own, now),
                                registry or self.registry)


# ---------------------------------------------------------------------------
# r59: the constants and the verdict's fields
# ---------------------------------------------------------------------------


def test_import1_r59_judge_constants():
    judge = _mod(JUDGE)
    assert tuple(_attr(judge, "STATES")) == STATES, "STATES"
    assert tuple(_attr(judge, "REASONS")) == REASONS, "REASONS"
    assert tuple(_attr(judge, "REJUDGE_REASONS")) == REJUDGE_REASONS, "REJUDGE_REASONS"
    verdict = _attr(judge, "Verdict")
    assert dataclasses.is_dataclass(verdict), "Verdict is a dataclass"
    assert tuple(f.name for f in dataclasses.fields(verdict)) == VERDICT_FIELDS, "Verdict fields"
    assert verdict.__dataclass_params__.frozen, "Verdict is frozen"


# ---------------------------------------------------------------------------
# r10: the decision order
# ---------------------------------------------------------------------------


def _all_wrong():
    """A record and facts on which every test 1 to 17 fires; each step below clears the first."""
    obj = _obj()
    obj["collection"]["first_status"] = 403                              # 1 past_refusal
    obj["collection"]["identity"] = "disguised"                          # 2 disguised
    row = _row(deny=True)                                                # 3 host_closed
    obj["collection"]["robots"] = "disallow"                             # 4 robots_disallow
    obj["permission"]["terms"] = "forbidden"                             # 5 terms_forbid
    row["tos"] = {}                                                      # 6 terms_not_read
    row["robots"] = _robots(state="pending")                             # 7 robots_not_read
    obj["collection"]["evidence"] = None                                 # 8 method_unknown
    own = {HOST}                                                         # 9 own_reader
    obj["product"]["title_text"] = "Slate Meadow Eau de Parfum Travel Case"  # 10 category_not_live
    obj["variant"]["size_unit"] = "pcs"                                  # 11 size_missing
    obj["offer"]["price_seen_in"] = None                                 # 12 price_unclear
    obj["offer"]["currency"] = "SAR"                                     # 13 currency_mismatch
    obj["product"]["brand_text"] = None                                  # 14 brand_unclear
    obj["attributes"] = {"perfume": {"inspired": True}}                  # 15 copy_scent
    obj["variant"]["pack_kind"] = "bulk"                                 # 16 bulk
    obj["offer"]["price_kind"] = "wholesale"                             # 17 not_retail
    return obj, row, own


def _clear_steps():
    def s1(o, r, own):
        o["collection"]["first_status"] = 200

    def s2(o, r, own):
        o["collection"]["identity"] = "named"

    def s3(o, r, own):
        r["deny"] = False

    def s4(o, r, own):
        o["collection"]["robots"] = "allow"

    def s5(o, r, own):
        o["permission"]["terms"] = "allowed"

    def s6(o, r, own):
        r["tos"] = {"verdict": "allowed"}

    def s7(o, r, own):
        r["robots"] = _robots()

    def s8(o, r, own):
        o["collection"]["evidence"] = {"file": "page-1.html", "sha256": HEX_A}

    def s9(o, r, own):
        own.clear()

    def s10(o, r, own):
        o["product"]["title_text"] = "Slate Meadow Eau de Parfum 100ml"

    def s11(o, r, own):
        o["variant"]["size_unit"] = "ml"

    def s12(o, r, own):
        o["offer"]["price_seen_in"] = "both"

    def s13(o, r, own):
        o["offer"]["currency"] = "BHD"

    def s14(o, r, own):
        o["product"]["brand_text"] = "Testhouse Alpha"

    def s15(o, r, own):
        o["attributes"] = {"perfume": {"inspired": False}}

    def s16(o, r, own):
        o["variant"]["pack_kind"] = "retail"

    def s17(o, r, own):
        o["offer"]["price_kind"] = "shelf"

    return (s1, s2, s3, s4, s5, s6, s7, s8, s9, s10, s11, s12, s13, s14, s15, s16, s17)


def test_import1_r10_judge_order(monkeypatch):
    _clear_switches(monkeypatch)
    kit = _Kit()
    obj, row, own = _all_wrong()
    want_state = {"past_refusal": "refused", "disguised": "refused", "host_closed": "refused",
                  "robots_disallow": "refused", "terms_forbid": "refused", "own_reader": "skipped"}
    for i, step in enumerate(_clear_steps()):
        v = kit.verdict(obj, [row], own)
        reason = REASONS[i]
        assert v.reason == reason, "step %d names the earliest test" % (i + 1)
        assert v.state == want_state.get(reason, "held"), "state at step %d" % (i + 1)
        assert v.level is None and v.product_id is None and v.variant_id is None
        step(obj, row, own)
    v = kit.verdict(obj, [row], own)
    assert (v.state, v.reason, v.level) == ("accepted", "level_a", "A"), "all clear: level A"
    # level B and C
    b = _set(_set(obj, ("collection", "method"), "platform_feed"), ("offer", "price_seen_in"), "feed")
    vb = kit.verdict(b, [row])
    assert (vb.state, vb.reason, vb.level) == ("accepted", "level_b", "B")
    c = _set(obj, ("offer", "price_seen_in"), "visible")
    vc = kit.verdict(c, [row])
    assert (vc.state, vc.reason, vc.level) == ("accepted", "level_c", "C")


# ---------------------------------------------------------------------------
# r11 (as changed by reading R8) and r56: our facts for the host
# ---------------------------------------------------------------------------


def test_import1_r11_host_facts(monkeypatch):
    _clear_switches(monkeypatch)
    kit = _Kit()
    cases = (
        (_row(tos={}), "held", "terms_not_read"),
        (_row(tos={"verdict": "pending"}), "refused", "terms_forbid"),
        (_row(tos=None), "held", "terms_not_read"),
        (_row(tos="allowed"), "held", "terms_not_read"),
        (_row(status="candidate"), "accepted", "level_a"),
        (_row(status="blocked", blocked_reason="tos"), "refused", "terms_forbid"),
        (_row(status="blocked", blocked_reason="robots_unreadable"), "held", "robots_not_read"),
        (_row(status="blocked", blocked_reason="robots_disallow"), "refused", "robots_disallow"),
        (_row(status="blocked", blocked_reason="challenge"), "refused", "host_closed"),
        (_row(status="blocked", blocked_reason="deny"), "refused", "host_closed"),
        (_row(status="blocked", blocked_reason="owner"), "refused", "host_closed"),
        (_row(status="blocked", blocked_reason="ssrf_redirect"), "refused", "host_closed"),
        (_row(status="blocked", blocked_reason=None), "refused", "host_closed"),
        (_row(status="blocked", blocked_reason="other_word"), "refused", "host_closed"),
        (_row(robots=_robots(state="disallow")), "refused", "robots_disallow"),
        (_row(robots=_robots(rules={"qarenbot": [["disallow", "/p/"]], "star": []})), "refused",
         "robots_disallow"),
        (_row(robots=_robots(rules={"qarenbot": [], "star": [["disallow", "/"]]})), "refused",
         "robots_disallow"),
        (_row(robots={k: v for k, v in _robots().items() if k != "state"}), "held", "robots_not_read"),
        (_row(robots=_robots(state="pending")), "held", "robots_not_read"),
        (_row(robots=_robots(state="unreadable")), "held", "robots_not_read"),
        (_row(robots=_robots(origin=None)), "held", "robots_not_read"),
        (_row(robots=_robots(origin="https://other.example.test")), "held", "robots_not_read"),
        (_row(robots=_robots(rules_truncated=True)), "held", "robots_not_read"),
        (_row(robots=_robots(fetched_at="not a time")), "held", "robots_not_read"),
        (_row(robots=_robots(next_reread=_iso(NOW - timedelta(hours=24)))), "held", "robots_not_read"),
        (_row(robots=_robots(next_reread=_iso(NOW - timedelta(hours=24) + timedelta(seconds=1)))),
         "accepted", "level_a"),
        (_row(robots=None), "held", "robots_not_read"),
        (_row(challenge={"parked_until": _iso(NOW)}), "accepted", "level_a"),
        (_row(challenge={"parked_until": _iso(NOW + timedelta(seconds=1))}), "refused", "host_closed"),
        (_row(challenge={"vendor": "wall"}), "refused", "host_closed"),
        (_row(challenge={}), "accepted", "level_a"),
        (_row(deny=True), "refused", "host_closed"),
        (_row(currency_hint="SAR"), "held", "currency_mismatch"),
        (_row(country="SA"), "held", "currency_mismatch"),
    )
    for i, (row, state, reason) in enumerate(cases):
        v = kit.verdict(_obj(), [row])
        assert (v.state, v.reason) == (state, reason), "host facts case %d" % i
    # no merchant row at all
    v = kit.verdict(_obj(), [])
    assert (v.state, v.reason) == ("held", "terms_not_read"), "no row"
    # the record's own terms word never makes "allowed": ours decides
    v = kit.verdict(_set(_obj(), ("permission", "terms"), "allowed"), [_row(tos={})])
    assert v.reason == "terms_not_read", "a collector's allowed is not ours"
    # a subdomain host finds the registry host's row (and its robots origin is not the url's)
    sub_host = "shop." + HOST
    sub = _set(_set(_obj(), ("source", "host"), sub_host), ("source", "url"), "https://" + sub_host + "/p/1")
    v = kit.verdict(sub, [_row()])
    assert (v.state, v.reason) == ("held", "robots_not_read"), "subdomain: origin rule"
    v = kit.verdict(sub, [_row(deny=True)])
    assert v.reason == "host_closed", "subdomain: the registry host's row is used"


def test_import1_r56_our_verdict_decides_not_the_status(monkeypatch):
    _clear_switches(monkeypatch)
    kit = _Kit()
    for status in ("candidate", "paused", None, "live"):
        v = kit.verdict(_obj(), [_row(status=status)])
        assert v.reason not in REASONS[:7], "status %r with our allowed verdict passes tests 1 to 7" % status
        assert (v.state, v.reason) == ("accepted", "level_a"), "status %r" % status
        v = kit.verdict(_obj(), [_row(status=status, tos={})])
        assert (v.state, v.reason) == ("held", "terms_not_read"), "status %r without a verdict" % status
        v = kit.verdict(_obj(), [_row(status=status, tos={"note": "x"})])
        assert v.reason == "terms_not_read", "status %r, tos without a verdict key" % status


# ---------------------------------------------------------------------------
# r12: freshness
# ---------------------------------------------------------------------------


def test_import1_r12_freshness(monkeypatch):
    _clear_switches(monkeypatch)
    kit = _Kit()
    perfume = _attr(kit.cats, "REGISTRY")["perfume"]
    stale = _set(_obj(), ("collection", "observed_at"), _iso(NOW - timedelta(days=7, seconds=1)))
    v = kit.verdict(stale)
    assert (v.state, v.reason, v.fresh) == ("accepted", "level_a", False), "7 days + 1 s"
    assert v.confidence == "low", "a stale record's confidence"
    product, variant, offers = perfume.build_rows(kit.record(stale), v, _row())
    assert product is not None and variant is not None, "the product and its size are built"
    assert len(offers) == 0, "no offer row for a stale record"
    edge = _set(_obj(), ("collection", "observed_at"), _iso(NOW - timedelta(days=7)))
    v = kit.verdict(edge)
    assert (v.state, v.fresh) == ("accepted", True), "7 days exactly is fresh"
    assert v.confidence == "medium"
    product, variant, offers = perfume.build_rows(kit.record(edge), v, _row())
    assert product is not None and variant is not None and len(offers) == 1, "a fresh record's offer"
    assert v.product_id == product["id"] and v.variant_id == variant["id"] and v.size_ml == 100


# ---------------------------------------------------------------------------
# r13: the shapes' verdict
# ---------------------------------------------------------------------------


def _shape(kind):
    common = {"merchant_host": HOST, "url": URL, "market": "BH", "listing_id": "L1",
              "observed_at": _iso(NOW - timedelta(hours=2)), "title_text": "Slate Meadow Eau de Parfum 100ml",
              "brand_text": "Testhouse Alpha", "size_ml": 100, "amount": Decimal("25.5"), "currency": "BHD",
              "price_kind": "shelf", "in_stock": True, "pack_kind": "retail"}
    if kind == "A":
        common.update({"variant_selector": "size-100", "evidence": {"file": "page-a.html", "sha256": HEX_A}})
    else:
        common.update({"list_amount": Decimal("30")})
    return common


def test_import1_r13_shapes_verdict(monkeypatch):
    _clear_switches(monkeypatch)
    kit = _Kit()
    for kind in ("A", "B"):
        out = kit.rec.adapt_shape(_shape(kind), kind, "col_a", "run-a")
        v = kit.verdict(out)
        assert (v.state, v.reason) == ("held", "method_unknown"), "shape %s today" % kind
        filled = copy.deepcopy(out)
        filled["collection"].update({"method": "open_page", "client_name": "TestReader/1.0",
                                     "identity": "named", "robots": "allow", "first_status": 200,
                                     "refusals_before": 0, "evidence": None})
        v = kit.verdict(filled)
        assert (v.state, v.reason) == ("held", "method_unknown"), "shape %s without evidence" % kind


# ---------------------------------------------------------------------------
# r14: the category spy
# ---------------------------------------------------------------------------


class _Spy:
    def __init__(self, inner):
        self._inner = inner
        self.calls = []

    def __getattr__(self, name):
        attr = getattr(self._inner, name)
        if not callable(attr):
            return attr

        def wrapped(*args, **kwargs):
            self.calls.append(name)
            return attr(*args, **kwargs)

        return wrapped


def test_import1_r14_category_spy(monkeypatch):
    _clear_switches(monkeypatch)
    kit = _Kit()
    base = _attr(kit.cats, "REGISTRY")
    perfume, makeup = _Spy(base["perfume"]), _Spy(base["makeup"])
    registry = kit.cats.CategoryRegistry({"perfume": perfume, "makeup": makeup, "skincare": base["skincare"]})
    obj = _set(_obj(), ("attributes",), {"makeup": {"shade_code": "S1", "finish_text": "matte"}})
    v = kit.verdict(obj, registry=registry)
    assert (v.state, v.reason, v.category) == ("held", "category_not_live", "makeup"), "makeup is held"
    assert perfume.calls == [], "the perfume module is never called"
    assert makeup.calls == [], "nothing of the closed module is computed"
    other = _set(_obj(), ("attributes",), {"widgets": {"note": "x"}})
    v = kit.verdict(other, registry=registry)
    assert (v.reason, v.category) == ("category_not_live", "widgets")
    assert perfume.calls == []
    lamp = _set(_set(_obj(), ("product", "title_text"), "Quiet Harbour Garden Lamp"),
                ("product", "category_text"), None)
    v = kit.verdict(lamp)
    assert (v.reason, v.category) == ("category_not_live", "unknown")


# ---------------------------------------------------------------------------
# r15: level and confidence
# ---------------------------------------------------------------------------


def test_import1_r15_level_and_confidence(monkeypatch):
    _clear_switches(monkeypatch)
    kit = _Kit()
    methods = ("open_page", "sitemap_page", "platform_feed", "partner_export", "search_extract")
    seen_in = ("structured", "visible", "both", "feed", None)
    want = {
        ("open_page", "both"): "level_a", ("sitemap_page", "both"): "level_a",
        ("platform_feed", "feed"): "level_b", ("partner_export", "feed"): "level_b",
        ("open_page", "structured"): "level_c", ("open_page", "visible"): "level_c",
        ("sitemap_page", "structured"): "level_c", ("sitemap_page", "visible"): "level_c",
    }
    levels = {"level_a": "A", "level_b": "B", "level_c": "C"}
    for method in methods:
        for seen in seen_in:
            obj = _set(_set(_obj(), ("collection", "method"), method), ("offer", "price_seen_in"), seen)
            v = kit.verdict(obj)
            reason = want.get((method, seen), "price_unclear")
            assert v.reason == reason, "method %s, price seen in %s" % (method, seen)
            if reason == "price_unclear":
                assert (v.state, v.level, v.confidence) == ("held", None, None)
            else:
                assert v.state == "accepted" and v.level == levels[reason]
                assert v.confidence == "medium", "confidence is never high in version 1"
    for kind in ("from", "member"):
        v = kit.verdict(_set(_obj(), ("offer", "price_kind"), kind))
        assert v.reason == "price_unclear", "price kind %s" % kind
    v = kit.verdict(_set(_obj(), ("offer", "list_amount"), "25.500"))
    assert v.reason == "price_unclear", "a list amount not above the amount"
    v = kit.verdict(_set(_obj(), ("offer", "list_amount"), "30"))
    assert v.reason == "level_a", "a list amount above the amount"
    grams = _set(_obj(), ("variant", "size_unit"), "g")
    v = kit.verdict(_set(grams, ("offer", "price_seen_in"), None))
    assert v.reason == "price_unclear", "100 g with no price place: test 12 before test 16"
    v = kit.verdict(grams)
    assert v.reason == "bulk", "100 g with a level-fit price"
    v = kit.verdict(_set(_set(_obj(), ("variant", "size_unit"), "pcs"), ("variant", "size_value"), "2"))
    assert v.reason == "size_missing", "2 pcs"
    v = kit.verdict(_set(_obj(), ("variant", "size_value"), "7.5"))
    assert v.reason == "size_missing", "a non-integer ml"
    v = kit.verdict(_set(_obj(), ("variant", "size_value"), "300"))
    assert v.reason == "bulk", "over 250 ml"
    for pack in ("tester", "gift_set", "refill", "sample", "decant"):
        v = kit.verdict(_set(_obj(), ("variant", "pack_kind"), pack))
        assert v.reason == "not_retail", "pack %s" % pack
    v = kit.verdict(_set(_obj(), ("product", "title_text"), "Slate Meadow Eau de Parfum Replica"))
    assert v.reason == "copy_scent", "a counterfeit word"
    v = kit.verdict(_set(_obj(), ("product", "brand_text"), None))
    assert v.reason == "brand_unclear", "no brand"
    v = kit.verdict(_set(_obj(), ("product", "title_text"), "Slate Meadow Eau de Parfum " + "x" * 300))
    assert v.reason == "brand_unclear", "a title over the builder's bound"
    assert kit.verdict(_set(_obj(), ("collector", "score"), 999999)) == kit.verdict(_obj())


# ---------------------------------------------------------------------------
# r63: the offer's in_stock and the sighting key read the stock through effective_stock (reading R4)
# ---------------------------------------------------------------------------


def test_import1_r63_offer_stock_through_effective_stock(monkeypatch):
    _clear_switches(monkeypatch)
    kit = _Kit()
    perfume = _attr(kit.cats, "REGISTRY")["perfume"]
    for stock, seen, want in (("in_stock", None, None), ("in_stock", "visible", True),
                              ("out_of_stock", None, False), (None, None, None)):
        obj = _set(_set(_obj(), ("offer", "stock"), stock), ("offer", "stock_seen_in"), seen)
        v = kit.verdict(obj)
        assert (v.state, v.reason) == ("accepted", "level_a")
        _, _, offers = perfume.build_rows(kit.record(obj), v, _row())
        assert len(offers) == 1 and offers[0]["in_stock"] is want, "offer stock %r seen in %r" % (stock, seen)
    rec = kit.rec
    a = kit.record(_set(_set(_obj(), ("offer", "stock"), "in_stock"), ("offer", "stock_seen_in"), None))
    b = kit.record(_set(_set(_obj(), ("offer", "stock"), "unknown"), ("offer", "stock_seen_in"), None))
    assert rec.sighting_key(a) == rec.sighting_key(b), "the sighting reads the effective stock"


# ---------------------------------------------------------------------------
# r54: disguised (reading R6)
# ---------------------------------------------------------------------------


def test_import1_r54_disguised(monkeypatch):
    _clear_switches(monkeypatch)
    kit = _Kit()
    table = (
        ("disguised", "open_page", "disguised"),
        ("disguised", None, "disguised"),
        ("plain_browser", "platform_feed", "disguised"),
        ("plain_browser", "sitemap_page", "disguised"),
        ("plain_browser", "partner_export", "disguised"),
        ("plain_browser", "search_extract", "disguised"),
        ("plain_browser", "open_page", "level_a"),
        ("plain_browser", None, "method_unknown"),
        ("named", "sitemap_page", "level_a"),
    )
    for identity, method, reason in table:
        obj = _set(_set(_obj(), ("collection", "identity"), identity), ("collection", "method"), method)
        v = kit.verdict(obj)
        assert v.reason == reason, "identity %s with method %s" % (identity, method)
        if reason == "disguised":
            assert v.state == "refused"


# ---------------------------------------------------------------------------
# r55: the stricter refuses and is flagged (reading R7)
# ---------------------------------------------------------------------------


def test_import1_r55_stricter_flag(monkeypatch):
    _clear_switches(monkeypatch)
    kit = _Kit()
    disallow = _set(_obj(), ("collection", "robots"), "disallow")
    forbidden = _set(_obj(), ("permission", "terms"), "forbidden")
    table = (
        (disallow, _row(), "robots_disallow", True),
        (forbidden, _row(), "terms_forbid", True),
        (disallow, _row(robots=_robots(state="disallow")), "robots_disallow", False),
        (forbidden, _row(tos={"verdict": "pending"}), "terms_forbid", False),
        (forbidden, _row(status="blocked", blocked_reason="tos"), "terms_forbid", False),
        (disallow, _row(status="blocked", blocked_reason="robots_disallow"), "robots_disallow", False),
        (_obj(), _row(robots=_robots(state="disallow")), "robots_disallow", False),
        (_obj(), _row(tos={"verdict": "pending"}), "terms_forbid", False),
        (_obj(), _row(), "level_a", False),
        (_set(_obj(), ("collection", "first_status"), 429), _row(), "past_refusal", False),
    )
    for i, (obj, row, reason, stricter) in enumerate(table):
        v = kit.verdict(obj, [row])
        assert v.reason == reason, "stricter case %d reason" % i
        assert v.stricter is stricter, "stricter case %d flag" % i
    # the collector's word refuses also where our facts would have held the record later
    v = kit.verdict(forbidden, [_row(tos={})])
    assert (v.reason, v.stricter) == ("terms_forbid", True), "forbidden over no verdict of ours"


# ---------------------------------------------------------------------------
# r60: own_reader_hosts
# ---------------------------------------------------------------------------


def test_import1_r60_own_reader_hosts(monkeypatch):
    _clear_switches(monkeypatch)
    judge = _mod(JUDGE)
    fn = _attr(judge, "own_reader_hosts")

    def row(host, **changes):
        out = _row(host=host)
        out.update(changes)
        return out

    rows = [
        row("r1.example.test", registry=[{"mechanism": "shopify", "order": 1}]),
        row("r2.example.test", registry=[{"mechanism": "zid", "categories": ["fragrances", "makeup"]}]),
        row("r3.example.test", registry=[{"mechanism": "woo_store_json", "categories": ["electronics"]}]),
        row("r4.example.test", registry=[{"mechanism": "html_page"}]),
        row("r5.example.test", registry=[{"mechanism": "salla_pages"}], status="candidate"),
        row("r6.example.test", registry=[{"mechanism": "shopify"}], deny=True),
        row("r7.example.test", registry=[]),
        row("r8.example.test", registry=[], status="blocked", blocked_reason="owner"),
    ]
    lists = (["r7.example.test"], ["r8.example.test"], [])
    got = fn(rows, lists)
    assert isinstance(got, frozenset)
    assert got == frozenset({"r1.example.test", "r2.example.test", "r7.example.test"}), "own reader hosts"
    assert fn(rows, ()) == frozenset({"r1.example.test", "r2.example.test"}), "no list"
    v = _Kit().verdict(_obj(), [_row()], own={HOST})
    assert (v.state, v.reason) == ("skipped", "own_reader")


# ---------------------------------------------------------------------------
# r69: a host lookup that raises is the first test that reads the row firing
# ---------------------------------------------------------------------------


class _Boom(dict):
    """A host table whose every lookup raises."""

    def __contains__(self, key):
        raise RuntimeError("boom")

    def __iter__(self):
        raise RuntimeError("boom")


def test_import1_r69_row_lookup_that_raises_is_host_closed(monkeypatch):
    _clear_switches(monkeypatch)
    kit = _Kit()
    facts = _attr(kit.judge, "FactsSnapshot")(now=NOW, by_host=_Boom(), own_reader=frozenset())
    v = kit.judge.judge(kit.record(_obj()), facts, kit.registry)
    assert (v.state, v.reason) == ("refused", "host_closed"), "the first test that reads the row fires"
    obj = _set(_obj(), ("collection", "first_status"), 403)
    v = kit.judge.judge(kit.record(obj), facts, kit.registry)
    assert (v.state, v.reason) == ("refused", "past_refusal"), "test 1 reads no row and comes first"
    obj = _set(_obj(), ("collection", "identity"), "disguised")
    v = kit.judge.judge(kit.record(obj), facts, kit.registry)
    assert (v.state, v.reason) == ("refused", "disguised"), "test 2 reads no row and comes first"
    assert v.stricter is False


# ---------------------------------------------------------------------------
# r70: our robots record must hold its rules as an object, as the house's own gate asks
# ---------------------------------------------------------------------------


def test_import1_r70_robots_rules_must_be_an_object(monkeypatch):
    _clear_switches(monkeypatch)
    kit = _Kit()
    no_rules = {k: v for k, v in _robots().items() if k != "rules"}
    for i, robots in enumerate((no_rules, _robots(rules=None), _robots(rules=[]), _robots(rules="allow all"))):
        v = kit.verdict(_obj(), [_row(robots=robots)])
        assert (v.state, v.reason) == ("held", "robots_not_read"), "rules that are no object, case %d" % i
    v = kit.verdict(_obj(), [_row(robots=_robots(rules={}))])
    assert (v.state, v.reason) == ("refused", "robots_disallow"), "an object without our agents' lists"
    v = kit.verdict(_obj(), [_row()])
    assert (v.state, v.reason) == ("accepted", "level_a"), "the base row is accepted"


# ---------------------------------------------------------------------------
# r71: never an accepted verdict without both ids
# ---------------------------------------------------------------------------


def test_import1_r71_no_accepted_verdict_without_ids(monkeypatch):
    _clear_switches(monkeypatch)
    kit = _Kit()
    perfume = _attr(kit.cats, "PerfumeModule")

    class _NoVariant(perfume):
        def variant_key(self, record, product_key):
            return None

    registry = _attr(kit.cats, "CategoryRegistry")({"perfume": _NoVariant()})
    v = kit.verdict(_obj(), registry=registry)
    assert (v.state, v.reason) == ("held", "brand_unclear"), "no variant id: never accepted"
    assert v.product_id is None and v.variant_id is None and v.level is None
    v = kit.verdict(_obj())
    assert v.state == "accepted" and isinstance(v.product_id, str) and isinstance(v.variant_id, str)


# ---------------------------------------------------------------------------
# k06: the judge fails closed (CONTROL, green at base; limit L4)
# ---------------------------------------------------------------------------


def _boom(*args, **kwargs):
    raise RuntimeError("boom")


def test_import1_k06_judge_fails_closed(monkeypatch):
    _clear_switches(monkeypatch)
    kit = _Kit()
    perfume = _attr(kit.cats, "PerfumeModule")
    registry_of = _attr(kit.cats, "CategoryRegistry")
    v = kit.verdict(_obj())
    assert (v.state, v.reason) == ("accepted", "level_a"), "the base record is accepted"
    # a test whose call raises counts as that test firing: one house call of the test, by a stand-in
    for method, reason in (("size", "size_missing"), ("is_copy", "copy_scent"), ("pack", "not_retail")):
        stand_in = type("_Raises", (perfume,), {method: _boom})()
        v = kit.verdict(_obj(), registry=registry_of({"perfume": stand_in}))
        assert (v.state, v.reason) == ("held", reason), "a %s call that raises fires its test" % method
        assert v.level is None and v.product_id is None and v.stricter is False
    # a case that cannot be built (a thing that is no record) is held terms_not_read
    snap = kit.snap()
    for i, thing in enumerate((None, object(), {"source": {"host": HOST}}, "a line of text")):
        v = kit.judge.judge(thing, snap, kit.registry)
        assert (v.state, v.reason) == ("held", "terms_not_read"), "no record, case %d" % i
        assert (v.category, v.stricter, v.level, v.product_id) == ("unknown", False, None, None)
    # the collector's robots disallow together with OUR terms forbid: robots_disallow, stricter False
    disallow = _set(_obj(), ("collection", "robots"), "disallow")
    for i, row in enumerate((_row(tos={"verdict": "pending"}), _row(status="blocked", blocked_reason="tos"))):
        v = kit.verdict(disallow, [row])
        assert (v.state, v.reason, v.stricter) == ("refused", "robots_disallow", False), "ours forbid, case %d" % i
    # a house call of test 3 that raises fires test 3
    jw = importlib.import_module("app.services.jsonld_widen")
    _attr(jw, "_challenge_clear")
    record = kit.record(_obj())
    monkeypatch.setattr(jw, "_challenge_clear", _boom)
    v = kit.judge.judge(record, snap, kit.registry)
    assert (v.state, v.reason) == ("refused", "host_closed"), "a challenge check that raises fires test 3"


# ---------------------------------------------------------------------------
# step 2 helpers: a fake live module (a subclass of PerfumeModule) in a registry of the row's own
# ---------------------------------------------------------------------------

DOOR_WORDS = ("form_unknown", "identity_empty")
_RAISE = object()


def _fake(kit, **members):
    """A subclass of PerfumeModule with the members given (each name is first held to exist)."""
    perfume = _attr(kit.cats, "PerfumeModule")
    for name in members:
        _attr(perfume, name)
    return type("_Fake", (perfume,), members)()


def _door(kit, words=DOOR_WORDS, answer=None, required=True):
    """A fake whose key_hold answers `answer` (or raises) and counts its calls."""

    def key_hold(self, record):
        self.asked += 1
        if answer is _RAISE:
            raise RuntimeError("boom")
        return answer

    def size_required(self, record):
        if required is _RAISE:
            raise RuntimeError("boom")
        return required

    module = _fake(kit, hold_words=words, key_hold=key_hold, size_required=size_required)
    module.asked = 0
    return module


def _registry(kit, module):
    return _attr(kit.cats, "CategoryRegistry")({"perfume": module})


def _held(kit, reason, category="perfume", fresh=True):
    return _attr(kit.judge, "Verdict")(state="held", reason=reason, fresh=fresh, category=category)


# ---------------------------------------------------------------------------
# r21: bulk and not_retail ask the module (the size rule and the pack lists are perfume's)
# ---------------------------------------------------------------------------


def test_import1_r21_bulk_and_not_retail_ask_the_module(monkeypatch):
    _clear_switches(monkeypatch)
    kit = _Kit()
    perfume_cls = _attr(kit.cats, "PerfumeModule")
    base_cls = _attr(kit.cats, "CategoryModule")
    _attr(perfume_cls, "over_retail")
    reading = _attr(kit.cats, "SizeReading")
    perfume = perfume_cls()
    table = (
        ((Decimal("250"), "ml"), False), ((Decimal("251"), "ml"), True), ((Decimal("1"), "g"), True),
        ((Decimal("2"), "pcs"), False), ((None, None), False), ((Decimal("100"), "ml"), False),
    )
    for (value, unit), want in table:
        assert perfume.over_retail(reading(value, unit)) is want, "perfume over_retail %r %r" % (value, unit)
    assert base_cls().over_retail(reading(Decimal("300"), "ml")) is False, "the base answer"
    assert kit.cats.REGISTRY["makeup"].over_retail(reading(Decimal("300"), "ml")) is False
    assert not hasattr(kit.judge, "RETAIL_ML_MAX"), "the judge's own RETAIL_ML_MAX is deleted"
    big = _set(_obj(), ("variant", "size_value"), "300")
    assert kit.verdict(big).reason == "bulk", "perfume: over 250 ml is bulk"
    assert kit.verdict(_set(_obj(), ("variant", "size_value"), "250")).reason == "level_a", "250 ml passes"
    assert kit.verdict(_set(_obj(), ("variant", "size_unit"), "g")).reason == "bulk", "perfume: grams are bulk"
    never = _fake(kit, over_retail=lambda self, size: False)
    v = kit.verdict(big, registry=_registry(kit, never))
    assert (v.state, v.reason, v.size_ml) == ("accepted", "level_a", 300), "a module that says no bulk"
    always = _fake(kit, over_retail=lambda self, size: True)
    assert kit.verdict(_obj(), registry=_registry(kit, always)).reason == "bulk", "a module that says bulk"
    # the pack lists are the module's
    tester = _set(_obj(), ("variant", "pack_kind"), "tester")
    assert kit.verdict(tester).reason == "not_retail", "perfume: a tester"
    v = kit.verdict(tester, registry=_registry(kit, _fake(kit, record_not_retail=())))
    assert (v.state, v.reason) == ("accepted", "level_a"), "a module whose record list holds no tester"
    v = kit.verdict(_obj(), registry=_registry(kit, _fake(kit, record_not_retail=("retail",))))
    assert v.reason == "not_retail", "a module whose record list holds retail"
    bodies = _fake(kit, pack=lambda self, record: "body", module_not_retail=())
    assert kit.verdict(_obj(), registry=_registry(kit, bodies)).reason == "level_a", "the module's own list"
    v = kit.verdict(_obj(), registry=_registry(kit, _fake(kit, pack=lambda self, record: "body")))
    assert v.reason == "not_retail", "perfume's module list holds body"


# ---------------------------------------------------------------------------
# r22: own reader per category (a record that names a category we do not collect is held)
# ---------------------------------------------------------------------------


def test_import1_r22_own_reader_per_category(monkeypatch):
    _clear_switches(monkeypatch)
    kit = _Kit()
    assert tuple(_attr(kit.judge, "OWN_READER_CATEGORIES")) == ("perfume",), "OWN_READER_CATEGORIES"
    base = _attr(kit.cats, "REGISTRY")
    makeup = _Spy(base["makeup"])
    registry = kit.cats.CategoryRegistry({"perfume": base["perfume"], "makeup": makeup,
                                          "skincare": base["skincare"]})
    lamp = _set(_set(_obj(), ("product", "title_text"), "Quiet Harbour Garden Lamp"),
                ("product", "category_text"), None)
    cases = (
        (_obj(), "skipped", "own_reader", "perfume"),
        (_set(_obj(), ("attributes",), {"perfume": {"inspired": False}}), "skipped", "own_reader", "perfume"),
        (_set(_obj(), ("attributes",), {"makeup": {"shade_code": "S1"}}), "held", "category_not_live", "makeup"),
        (_set(_obj(), ("attributes",), {"skincare": {"form_text": "cream"}}), "held", "category_not_live",
         "skincare"),
        (lamp, "skipped", "own_reader", "unknown"),
        (_set(_obj(), ("attributes",), {"widgets": {"note": "x"}}), "skipped", "own_reader", "widgets"),
    )
    for i, (obj, state, reason, category) in enumerate(cases):
        v = kit.verdict(obj, own={HOST}, registry=registry)
        assert (v.state, v.reason, v.category) == (state, reason, category), "own reader case %d" % i
    assert makeup.calls == [], "the line reads the category name only, never the module"
    for i, (obj, _state, _reason, _category) in enumerate(cases):
        v = kit.verdict(obj, registry=registry)
        assert v.reason != "own_reader", "case %d off an own-reader host" % i


# ---------------------------------------------------------------------------
# r23: the one door: a declared word holds the record; every other answer fails closed
# ---------------------------------------------------------------------------


def test_import1_r23_door_declared_words(monkeypatch):
    _clear_switches(monkeypatch)
    kit = _Kit()
    hold_words = _attr(kit.judge, "hold_words")
    assert _attr(kit.judge, "DOOR_CLOSED") == "brand_unclear", "the door fails closed to brand_unclear"
    plain = kit.verdict(_obj())
    assert (plain.state, plain.reason) == ("accepted", "level_a")
    for word in DOOR_WORDS:
        module = _door(kit, answer=word)
        assert tuple(hold_words(module)) == DOOR_WORDS, "the declared words"
        v = kit.verdict(_obj(), registry=_registry(kit, module))
        assert v == _held(kit, word), "a declared hold word: held under it, every other field as held"
        assert module.asked == 1
    v = kit.verdict(_obj(), registry=_registry(kit, _door(kit, answer=None)))
    assert v == plain, "a door that answers nothing: the plain module's verdict"
    closed = _held(kit, "brand_unclear")
    reasons_words = ("level_a", "own_reader", "past_refusal")
    bad = (
        ("an undeclared word", DOOR_WORDS, "shade_unknown", DOOR_WORDS),
        ("a raise", DOOR_WORDS, _RAISE, DOOR_WORDS),
        ("a number", DOOR_WORDS, 7, DOOR_WORDS),
        ("a declared level_a", reasons_words, "level_a", ()),
        ("a declared own_reader", reasons_words, "own_reader", ()),
        ("a declared past_refusal", reasons_words, "past_refusal", ()),
        ("a capital", ("Form_unknown",), "Form_unknown", ()),
        ("33 characters", ("f" * 33,), "f" * 33, ()),
        ("the empty text", ("",), "", ()),
        ("hold_words as a text", "form_unknown", "form_unknown", ()),
        ("hold_words as a set", frozenset({"form_unknown"}), "form_unknown", ()),
        ("hold_words as None", None, "form_unknown", ()),
    )
    for what, words, answer, declared in bad:
        module = _door(kit, words=words, answer=answer)
        assert tuple(hold_words(module)) == declared, "%s: the words the door takes" % what
        v = kit.verdict(_obj(), registry=_registry(kit, module))
        assert v == closed, "%s fails closed" % what
        assert module.asked == 1, "%s: asked once" % what
    mixed = _door(kit, words=["a" * 32, "level_b", "x_y", "Bad", "9a"])
    assert tuple(hold_words(mixed)) == ("a" * 32, "x_y"), "a list: the well-formed words outside REASONS"


# ---------------------------------------------------------------------------
# r24: the door's place (after currency_mismatch, before brand_unclear) and once a record
# ---------------------------------------------------------------------------


def test_import1_r24_door_place_and_once(monkeypatch):
    _clear_switches(monkeypatch)
    kit = _Kit()
    _attr(kit.judge, "hold_words")
    word = "form_unknown"
    replica = _set(_obj(), ("product", "title_text"), "Slate Meadow Eau de Parfum Replica")
    no_brand = _set(_obj(), ("product", "brand_text"), None)
    cases = (
        ("a currency mismatch", _set(_obj(), ("offer", "currency"), "SAR"), "currency_mismatch", 0),
        ("no price place", _set(_obj(), ("offer", "price_seen_in"), None), "price_unclear", 0),
        ("no size", _set(_obj(), ("variant", "size_unit"), "pcs"), "size_missing", 0),
        ("no brand", no_brand, word, 1),
        ("a copy word", replica, word, 1),
        ("a bulk pack", _set(_obj(), ("variant", "pack_kind"), "bulk"), word, 1),
        ("a tester", _set(_obj(), ("variant", "pack_kind"), "tester"), word, 1),
        ("a plain record", _obj(), word, 1),
    )
    for what, obj, reason, asked in cases:
        module = _door(kit, answer=word)
        v = kit.verdict(obj, registry=_registry(kit, module))
        assert v.reason == reason, "%s with a hold" % what
        assert module.asked == asked, "%s: the door is asked %d times" % (what, module.asked)
    for what, obj, reason in (("no brand", no_brand, "brand_unclear"), ("a copy word", replica, "copy_scent"),
                              ("a plain record", _obj(), "level_a")):
        module = _door(kit, answer=None)
        v = kit.verdict(obj, registry=_registry(kit, module))
        assert v.reason == reason, "%s with no hold goes on" % what
        assert module.asked == 1, "%s: the door is asked once" % what
    assert tuple(kit.judge.REASONS) == REASONS, "REASONS stay the twenty in their order"


# ---------------------------------------------------------------------------
# r25: the base module and the perfume module declare no hold word
# ---------------------------------------------------------------------------


def test_import1_r25_base_and_perfume_declare_no_hold(monkeypatch):
    _clear_switches(monkeypatch)
    kit = _Kit()
    base = _attr(kit.cats, "CategoryModule")
    perfume = _attr(kit.cats, "PerfumeModule")
    not_live = _attr(kit.cats, "NotLiveModule")
    hold_words = _attr(kit.judge, "hold_words")
    for name in ("hold_words", "key_hold", "size_required"):
        _attr(base, name)
        for cls in (perfume, not_live):
            assert name not in vars(cls), "%s overrides %s" % (cls.__name__, name)
    assert tuple(base.hold_words) == () and tuple(perfume.hold_words) == ()
    record = kit.record(_obj())
    assert base().key_hold(record) is None and base().size_required(record) is True
    for name, module in _attr(kit.cats, "REGISTRY").items():
        assert tuple(hold_words(module)) == (), name
        assert module.key_hold(record) is None and module.size_required(record) is True, name
    assert tuple(kit.judge.REASONS) == REASONS, "REASONS stay the twenty in their order"
    # every assignment to hold_words in the categories module is the empty tuple (an ast walk)
    path = Path(__file__).resolve().parents[1] / "scripts" / "kb_import_categories.py"
    assert path.is_file(), "scripts/kb_import_categories.py is missing"
    found = 0
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Assign):
            targets, value = node.targets, node.value
        elif isinstance(node, (ast.AnnAssign, ast.AugAssign)):
            targets, value = [node.target], node.value
        else:
            continue
        for target in targets:
            name = target.id if isinstance(target, ast.Name) else getattr(target, "attr", None)
            if name == "hold_words":
                found += 1
                assert isinstance(value, ast.Tuple) and not value.elts, (
                    "an assignment to hold_words at line %d is not the empty tuple" % node.lineno)
    assert found >= 1, "no assignment to hold_words in the categories module"


# ---------------------------------------------------------------------------
# r26: the size test asks the module whether a size is required
# ---------------------------------------------------------------------------


def test_import1_r26_size_required_asks_the_module(monkeypatch):
    _clear_switches(monkeypatch)
    kit = _Kit()
    _attr(_attr(kit.cats, "CategoryModule"), "size_required")
    reading = _attr(kit.cats, "SizeReading")
    no_size = _set(_set(_obj(), ("variant", "size_value"), None), ("variant", "size_unit"), None)
    assert kit.verdict(no_size).reason == "size_missing", "perfume asks for a size"
    v = kit.verdict(no_size, registry=_registry(kit, _door(kit, answer="identity_empty", required=False)))
    assert v == _held(kit, "identity_empty"), "no size and none required: the record goes on"
    v = kit.verdict(no_size, registry=_registry(kit, _door(kit, answer="identity_empty", required=True)))
    assert v.reason == "size_missing", "a size required and none read"
    v = kit.verdict(no_size, registry=_registry(kit, _door(kit, answer="identity_empty", required=_RAISE)))
    assert v.reason == "size_missing", "a size_required that raises fires the size test"
    seen = []

    def over_retail(self, size):
        seen.append(size)
        return False

    free = _fake(kit, size_required=lambda self, record: False, over_retail=over_retail)
    v = kit.verdict(no_size, registry=_registry(kit, free))
    assert (v.state, v.reason, v.size_ml) == ("accepted", "level_a", None), "accepted with no size"
    assert isinstance(v.product_id, str) and isinstance(v.variant_id, str)
    assert seen == [reading(None, None)], "over_retail gets the empty reading"
    v = kit.verdict(_obj(), registry=_registry(kit, _door(kit, answer=None, required=_RAISE)))
    assert (v.state, v.reason) == ("accepted", "level_a"), "a size read: size_required is not asked"


# ---------------------------------------------------------------------------
# r35: a size reading whose value is no decimal never makes the judge raise
# ---------------------------------------------------------------------------


def test_import1_r35_odd_size_reading_never_raises(monkeypatch):
    _clear_switches(monkeypatch)
    kit = _Kit()
    reading = _attr(kit.cats, "SizeReading")
    _attr(_attr(kit.cats, "CategoryModule"), "size_required")
    cases = ((100, "brand_unclear"), (100.0, "brand_unclear"), (Decimal("Infinity"), "bulk"),
             (Decimal("sNaN"), "bulk"))
    for i, (value, reason) in enumerate(cases):
        odd = _fake(kit, size=lambda self, record, value=value: reading(value, "ml"),
                    variant_key=lambda self, record, product_key: "fragrances|a|b|-|1")
        try:
            v = kit.verdict(_obj(), registry=_registry(kit, odd))
        except Exception as exc:  # the judge never raises
            raise AssertionError("the judge raised %s on odd size value %d" % (type(exc).__name__, i))
        assert (v.state, v.reason) == ("held", reason), "odd size value %d ends held %s" % (i, reason)


# ---------------------------------------------------------------------------------------------
# step 2, unit U0b: the refusal memory (RED rows r36 to r41, r77 to r79; r89 is the own-reader
# line's text test). Every new name of the judge is reached through _new(), which asserts it.
# ---------------------------------------------------------------------------------------------

T_ZERO = NOW - timedelta(days=30)
SHOP = "shop.example.test"
SECOND = timedelta(seconds=1)
HOUR = timedelta(hours=1)
DAY = timedelta(days=1)
EXAMPLE_TIME = datetime(2026, 11, 2, 5, 0, tzinfo=timezone.utc)
REFUSAL_EXAMPLE = {
    "version": 1,
    "refusal": {"collector": {"name": "example-collector", "run_id": "run-1", "tool": "example tool"},
                "host": HOST, "url": URL, "observed_at": "2026-11-02T05:00:00Z", "first_status": 403,
                "method": "open_page", "client_name": "ExampleReader/1.0", "identity": "named"},
}


def _new(kit, name):
    """A name this unit adds to the judge, held to exist first (a row fails at base on an assertion)."""
    return _attr(kit.judge, name)


def _at(host=HOST, moment=None, name="col_two", run="run-2", status=200, before=0):
    """The base record at another host, time, collector, run, first status or refusal count."""
    obj = _obj()
    obj["source"]["host"] = host
    obj["source"]["url"] = "https://%s/p/slate-meadow" % host
    obj["collector"]["name"] = name
    obj["collector"]["run_id"] = run
    obj["collection"]["first_status"] = status
    obj["collection"]["refusals_before"] = before
    if moment is not None:
        obj["collection"]["observed_at"] = _iso(moment)
    return obj


def _memsnap(kit, rows=None, own=frozenset(), closings=None, throttles=None):
    _new(kit, "Closing")
    rows = [_row()] if rows is None else rows
    return kit.judge.build_snapshot(rows, NOW, frozenset(own), closings=closings, throttles=throttles)


def _judged(kit, obj, snap):
    return kit.judge.judge(kit.record(obj), snap, kit.registry)


def _unparsed(kit, obj):
    """A record object whose observed_at does not parse (built past the parser)."""
    record = kit.record(obj)
    return dataclasses.replace(record, collection=dataclasses.replace(record.collection, observed_at="not a time"))


def _memory(kit, rows, objs=()):
    memory = _new(kit, "RefusalMemory")(kit.judge.build_snapshot(rows, NOW, frozenset()).by_host)
    for obj in objs:
        memory.add_record(kit.record(obj))
    return memory


def _plain(mapping):
    return {key: tuple(items) for key, items in dict(mapping).items()}


def _refusal_obj(**changes):
    obj = copy.deepcopy(REFUSAL_EXAMPLE)
    for key, value in changes.items():
        if key == "name":
            obj["refusal"]["collector"]["name"] = value
        else:
            obj["refusal"][key] = value
    return obj


# ---- r36: the first answer, fail closed -----------------------------------------------------


def test_import1_r36_status_table(monkeypatch):
    _clear_switches(monkeypatch)
    kit = _Kit()
    status_kind = _new(kit, "status_kind")
    refusal_kind = _new(kit, "refusal_kind")
    assert tuple(_new(kit, "NO_REFUSAL_STATUSES")) == (304, 404, 410), "NO_REFUSAL_STATUSES"
    assert tuple(_new(kit, "THROTTLE_STATUSES")) == (429, 502, 503, 504), "THROTTLE_STATUSES"
    assert _new(kit, "THROTTLE_HOURS") == 24, "THROTTLE_HOURS"
    assert not hasattr(kit.judge, "REFUSAL_STATUSES"), "the old status tuple is deleted"
    none = (100, 101, 200, 204, 299, 301, 302, 304, 307, 399, 404, 410, 600, True, False, "200", None)
    closing = (400, 401, 402, 403, 405, 407, 408, 409, 411, 418, 451, 499, 500, 501, 505, 599, "check_page")
    for value in none:
        assert status_kind(value) is None, "no refusal: %r" % (value,)
    for value in closing:
        assert status_kind(value) == "closing", "a closing: %r" % (value,)
    for value in (429, 502, 503, 504):
        assert status_kind(value) == "throttle", "a throttle: %r" % (value,)
    table = (((200, 1), "closing"), ((429, 1), "closing"), ((None, 0), None), ((429, 0), "throttle"),
             ((403, 0), "closing"), ((200, 0), None), ((404, 3), "closing"))
    for (status, before), want in table:
        record = kit.record(_at(status=status, before=before))
        assert refusal_kind(record) == want, "refusal_kind %r" % ((status, before),)
        assert kit.judge.has_past_refusal(record) is (want is not None), "has_past_refusal %r" % ((status, before),)


def test_import1_r37_moved_verdicts(monkeypatch):
    _clear_switches(monkeypatch)
    kit = _Kit()
    _new(kit, "status_kind")
    for status in (400, 500, 502, 418, 401, 403, 429, 503, "check_page"):
        v = kit.verdict(_set(_obj(), ("collection", "first_status"), status))
        assert (v.state, v.reason) == ("refused", "past_refusal"), "first status %r is refused" % (status,)
    for status in (301, 404, 410, 200, 304):
        v = kit.verdict(_set(_obj(), ("collection", "first_status"), status))
        assert (v.state, v.reason) == ("accepted", "level_a"), "first status %r is no refusal" % (status,)


# ---- r38: closings are intervals ------------------------------------------------------------


def test_import1_r38_closing_interval(monkeypatch):
    _clear_switches(monkeypatch)
    kit = _Kit()
    closing = _new(kit, "Closing")
    t0, t1 = T_ZERO, T_ZERO + timedelta(days=20)
    assert kit.verdict(_obj()).reason == "level_a", "the empty default: the base record is accepted"
    assert _judged(kit, _obj(), _memsnap(kit)).reason == "level_a", "no closing and no throttle"
    open_ = {HOST: (closing(t0),)}
    for i, moment in enumerate((t0 - DAY, t0 + DAY)):
        v = _judged(kit, _at(HOST, moment), _memsnap(kit, closings=open_))
        assert (v.state, v.reason) == ("refused", "host_closed"), "an open closing, case %d" % i
    cleared = {HOST: (closing(t0, t1),)}
    for i, (moment, want) in enumerate(((t0, "host_closed"), (t1, "host_closed"), (t0 - SECOND, "level_a"),
                                        (t1 + SECOND, "level_a"))):
        v = _judged(kit, _at(HOST, moment), _memsnap(kit, closings=cleared))
        assert v.reason == want, "a cleared closing, both ends included, case %d" % i
    lower = {HOST: (closing(None, t1),)}
    for i, (moment, want) in enumerate(((t1 - timedelta(days=400), "host_closed"), (t1 + SECOND, "level_a"))):
        v = _judged(kit, _at(HOST, moment), _memsnap(kit, closings=lower))
        assert v.reason == want, "a closing with no lower end, case %d" % i
    bad = _unparsed(kit, _at(HOST, t0))
    for i, closings in enumerate((open_, cleared, lower)):
        v = kit.judge.judge(bad, _memsnap(kit, closings=closings), kit.registry)
        assert (v.state, v.reason) == ("refused", "host_closed"), "a time that does not parse, case %d" % i
    v = kit.judge.judge(bad, _memsnap(kit), kit.registry)
    assert (v.state, v.reason) == ("held", "brand_unclear"), (
        "a time that does not parse with no closing is judged as at base")


# ---- r39: every form of the host ------------------------------------------------------------


def test_import1_r39_host_forms(monkeypatch):
    _clear_switches(monkeypatch)
    kit = _Kit()
    host_key = _new(kit, "host_key")
    host_chain = _new(kit, "host_chain")
    closing = _new(kit, "Closing")
    assert tuple(host_chain("a." + SHOP)) == ("a." + SHOP, SHOP, "example.test"), "host_chain"
    assert tuple(host_chain(SHOP)) == (SHOP, "example.test") and tuple(host_chain("example.test")) == (
        "example.test",), "host_chain stops at the registrable domain"
    assert host_key("WWW.Shop.Example.Test.:8443") == SHOP, "host_key: case, www, trailing dot and port"
    assert host_key("www." + SHOP) == SHOP and host_key(None) == "" and host_key(7) == "", "host_key"
    assert host_key("WWW.Test:8443") == "www.test", "a two-label www host keeps its www"
    later = T_ZERO + DAY

    def report(host):
        return _at(host, T_ZERO, "col_one", "run-1", 403)

    walk = (
        ([_row(host=SHOP)], "www." + SHOP, {SHOP}, (SHOP, "www." + SHOP, "a." + SHOP), ()),
        ([_row(host="www." + SHOP)], SHOP, {SHOP}, ("www." + SHOP, SHOP), ()),
        ([_row(host=SHOP)], "m." + SHOP, {"m." + SHOP, SHOP}, (SHOP, "x." + SHOP, "m." + SHOP), ()),
        ([_row()], "m." + SHOP, {"m." + SHOP}, ("m." + SHOP, "a.m." + SHOP), (SHOP,)),
        ([_row(host="Shop.Example.Test")], "m." + SHOP, {"m." + SHOP, SHOP}, (SHOP,), ()),
        ([_row()], "zulu.example.test", {"zulu.example.test"}, ("a.zulu.example.test",), ("example.test",)),
    )
    for i, (rows, at, keys, refused, open_) in enumerate(walk):
        got = _plain(_memory(kit, rows, [report(at)]).closings())
        assert set(got) == keys, "walk case %d: recorded under" % i
        snap = _memsnap(kit, rows=rows, closings=got)
        for j, host in enumerate(refused):
            assert _judged(kit, _at(host, later), snap).reason == "host_closed", "walk case %d, refused %d" % (i, j)
        for j, host in enumerate(open_):
            assert _judged(kit, _at(host, later), snap).reason != "host_closed", "walk case %d, open %d" % (i, j)
    # an address in upper case, with a port and a trailing dot: recorded as its source host
    odd = report(SHOP)
    odd["source"]["url"] = "https://SHOP.Example.Test.:8443/p/slate-meadow"
    assert set(_plain(_memory(kit, [_row()], [odd]).closings())) == {SHOP}, "an odd address form"
    # a closing at a host refuses the records at that host and under it
    snap = _memsnap(kit, closings={SHOP: (closing(T_ZERO),)})
    for host in ("a." + SHOP, "b.a." + SHOP):
        assert _judged(kit, _at(host, later), snap).reason == "host_closed", "under a closed host"
    for host in ("example.test", "other.example.test"):
        assert _judged(kit, _at(host, later), snap).reason != "host_closed", "above or beside a closed host"
    snap = _memsnap(kit, closings={"example.test": (closing(T_ZERO),)})
    for host in ("a.example.test", SHOP):
        assert _judged(kit, _at(host, later), snap).reason == "host_closed", "under a closed registrable domain"
    # the shop we know it as: the row's host is a key of its own
    common = importlib.import_module("scripts.kb_seed_common")
    beta = _row(host="beta.example.test")
    monkeypatch.setattr(common, "merchant_for_host", lambda by_host, host: beta)
    snap = _memsnap(kit, closings={"beta.example.test": (closing(T_ZERO),)})
    record = kit.record(_at(HOST, later))
    assert "beta.example.test" in kit.judge._Case(record, snap, kit.registry).memory_keys(), "the row's key"
    assert kit.judge.judge(record, snap, kit.registry).reason == "host_closed", "a closing at the row's host"


# ---- r40: the keys follow today's facts (the alias) -----------------------------------------


def test_import1_r40_keys_follow_facts(monkeypatch):
    _clear_switches(monkeypatch)
    kit = _Kit()
    throttle = _new(kit, "Throttle")
    closing = _new(kit, "Closing")
    t = NOW - timedelta(days=10)
    marks = {("m." + SHOP, "col_one"): (throttle("run-1", t),)}
    snap = _memsnap(kit, rows=[_row(host=SHOP)], throttles=marks)
    for i, host in enumerate(("m." + SHOP, SHOP)):
        v = _judged(kit, _at(host, t + 5 * HOUR, "col_one", "run-2"), snap)
        assert (v.state, v.reason) == ("refused", "past_refusal"), "a mark joins the row added later, case %d" % i
    snap = _memsnap(kit, rows=[_row()], throttles=marks)
    v = _judged(kit, _at("a.m." + SHOP, t + 5 * HOUR, "col_one", "run-2"), snap)
    assert v.reason == "past_refusal", "a mark at a parent of the source host"
    closings = {"m." + SHOP: (closing(t),)}
    v = _judged(kit, _at("www." + SHOP, t + 5 * HOUR), _memsnap(kit, rows=[_row(host=SHOP)], closings=closings))
    assert (v.state, v.reason) == ("refused", "host_closed"), "a closing joins the row added later"
    v = _judged(kit, _at("www." + SHOP, t + 5 * HOUR), _memsnap(kit, rows=[_row()], closings=closings))
    assert v.reason != "host_closed", "no row joins them: another host of the shop is not closed by this closing"


# ---- r41: the stop key ----------------------------------------------------------------------


def test_import1_r41_stop_key(monkeypatch):
    _clear_switches(monkeypatch)
    kit = _Kit()
    stop = _new(kit, "STOP_KEY")
    closing = _new(kit, "Closing")
    assert stop == "stop.import.invalid", "STOP_KEY"
    hosts = (HOST, "beta.example.test", "c.gamma.example.test")
    plain = _memsnap(kit)
    for i, host in enumerate(hosts):
        case = kit.judge._Case(kit.record(_at(host)), plain, kit.registry)
        assert stop in case.memory_keys(), "the stop key is a key of every record, case %d" % i
    snap = _memsnap(kit, closings={stop: (closing(None),)})
    for i, host in enumerate(hosts):
        v = _judged(kit, _at(host), snap)
        assert (v.state, v.reason) == ("refused", "host_closed"), "an open stop closing, case %d" % i
    t1 = NOW - DAY
    snap = _memsnap(kit, closings={stop: (closing(None, t1),)})
    assert _judged(kit, _at(HOST, t1 - SECOND), snap).reason == "host_closed", "seen before the clear"
    assert _judged(kit, _at(HOST, t1 + SECOND), snap).reason == "level_a", "seen after the clear"
    # an outside line never reaches the stop key, nor its www form; the memory as r78 builds it
    seen = NOW - 3 * HOUR
    for i, at in enumerate((stop, "www." + stop)):
        premise = _refusal_obj(name="c" * 65, host=at, url="https://%s/p/1" % at)
        got = kit.rec.parse_line(json.dumps(premise).encode("utf-8"), 1, NOW).refusal
        assert got == "line_field_type", "the parser refuses the refused fixture, case %d: %s" % (i, got)
    for i, at in enumerate((stop, "www." + stop)):
        where = {"host": at, "url": "https://%s/p/1" % at}
        line = kit.rec.parse_line(json.dumps(_refusal_obj(**where)).encode("utf-8"), 1, NOW).refusal_line
        assert line is not None, "a refusal line at the stop key parses, case %d" % i
        memory = _memory(kit, [])
        memory.add_refusal_line(line)
        assert not dict(memory.closings()), "a refusal line opens no closing at the stop key, case %d" % i
        memory = _memory(kit, [], [_at(at, seen, "col_one", "run-1", 403)])
        assert not dict(memory.closings()), "a 403 record opens no closing at the stop key, case %d" % i
        memory = _memory(kit, [])
        assert memory.add_bad_line(_refusal_obj(name="c" * 65, **where)) is False, (
            "a refused line that carries the refusal key feeds nothing at the stop key, case %d" % i)
        assert not dict(memory.closings()), "a refused line opens no closing at the stop key, case %d" % i
        slow = _refusal_obj(first_status=429, **where)
        slow = kit.rec.parse_line(json.dumps(slow).encode("utf-8"), 1, NOW).refusal_line
        assert slow is not None, "a throttle line at the stop key parses, case %d" % i
        memory = _memory(kit, [])
        memory.add_refusal_line(slow)
        assert not dict(memory.throttles()), "a throttle line marks nothing at the stop key, case %d" % i
    # a row of ours that the row lookup finds for the stop key (a row at the key itself, and one at its
    # parent: the lookup walks to parents) changes nothing: nothing is recorded under any key
    common = importlib.import_module("scripts.kb_seed_common")
    where = {"host": stop, "url": "https://%s/p/1" % stop}
    line = kit.rec.parse_line(json.dumps(_refusal_obj(**where)).encode("utf-8"), 1, NOW).refusal_line
    assert line is not None, "a refusal line at the stop key parses"
    for i, row_host in enumerate((stop, stop.split(".", 1)[1])):
        rows = [_row(host=row_host)]
        assert common.merchant_for_host(common.rows_by_host(rows), stop) is not None, (
            "the premise: the row lookup finds our row for the stop key, case %d" % i)
        memory = _memory(kit, rows)
        memory.add_refusal_line(line)
        assert not dict(memory.closings()) and not dict(memory.throttles()), (
            "a refusal line at the stop key records nothing under our row, case %d" % i)
        for status in (403, 429):
            memory = _memory(kit, rows, [_at(stop, seen, "col_one", "run-1", status)])
            assert not dict(memory.closings()) and not dict(memory.throttles()), (
                "a %d record at the stop key records nothing under our row, case %d" % (status, i))
        memory = _memory(kit, rows)
        assert memory.add_bad_line(_refusal_obj(name="c" * 65, **where)) is False, (
            "a refused line that carries the refusal key feeds nothing under our row, case %d" % i)
        assert not dict(memory.closings()) and not dict(memory.throttles()), (
            "a refused line at the stop key records nothing under our row, case %d" % i)
        if i == 0:   # our row AT the stop key: a throttle at a host below it is never marked under that key
            below = "a." + stop
            assert common.merchant_for_host(common.rows_by_host(rows), below) is not None, (
                "the premise: the row lookup finds our row for a host below the stop key")
            memory = _memory(kit, rows, [_at(below, seen, "col_one", "run-1", 429)])
            assert not dict(memory.throttles()), "a 429 below the stop key under our row at it marks nothing"


# ---- r77: the night -------------------------------------------------------------------------


def test_import1_r77_throttle_night(monkeypatch):
    _clear_switches(monkeypatch)
    kit = _Kit()
    throttle = _new(kit, "Throttle")
    t = NOW - timedelta(days=10)
    snap = _memsnap(kit, throttles={(HOST, "col_one"): (throttle("run-1", t),)})
    cases = (
        (_at(HOST, t - 5 * HOUR, "col_one", "run-1"), "past_refusal"),
        (_at(HOST, t + 24 * HOUR, "col_one", "run-2"), "past_refusal"),
        (_at(HOST, t + 24 * HOUR + SECOND, "col_one", "run-2"), "level_a"),
        (_at(HOST, t - SECOND, "col_one", "run-2"), "level_a"),
        (_at(HOST, t + HOUR, "col_two", "run-1"), "level_a"),
        (_at("sub." + HOST, t + HOUR, "col_one", "run-2"), "past_refusal"),
    )
    for i, (obj, want) in enumerate(cases):
        assert _judged(kit, obj, snap).reason == want, "throttle case %d" % i
    v = kit.judge.judge(_unparsed(kit, _at(HOST, t, "col_one", "run-2")), snap, kit.registry)
    assert v.reason == "past_refusal", "a time that does not parse under a mark"
    snap = _memsnap(kit, throttles={(HOST, "col_one"): (throttle(None, t),)})
    assert _judged(kit, _at(HOST, t - SECOND, "col_one", None), snap).reason == "level_a", "a null run is no run"
    assert _judged(kit, _at(HOST, t + HOUR, "col_one", None), snap).reason == "past_refusal", "its window"
    snap = _memsnap(kit, throttles={(HOST, "col_one"): (throttle("run-1", t, t + 40 * HOUR),)})
    for i, (moment, want) in enumerate(((t + 30 * HOUR, "past_refusal"), (t + 64 * HOUR, "past_refusal"),
                                        (t + 64 * HOUR + SECOND, "level_a"))):
        assert _judged(kit, _at(HOST, moment, "col_one", "run-2"), snap).reason == want, "span case %d" % i
    # a record with no collector name marks its host under the name None; it binds nameless records only
    marks = _plain(_memory(kit, [_row()], [_at(HOST, t, None, "run-1", 429)]).throttles())
    assert set(marks) == {(HOST, None)}, "a throttle with no collector name is marked under the name None"
    snap = _memsnap(kit, throttles=marks)
    v = _judged(kit, _at(HOST, t + HOUR, None, "run-2"), snap)
    assert v.reason == "past_refusal", "a record with no name inside the window of a nameless mark"
    v = _judged(kit, _at(HOST, t + HOUR, "col_one", "run-2"), snap)
    assert v.reason == "level_a", "a record with a name is not refused by a nameless mark"


# ---- r78: the memory is pure and bounded ----------------------------------------------------


def test_import1_r78_memory_pure(monkeypatch):
    _clear_switches(monkeypatch)
    kit = _Kit()
    closing = _new(kit, "Closing")
    throttle = _new(kit, "Throttle")
    too_many = _new(kit, "TooManyRefusals")
    assert _new(kit, "MAX_REFUSAL_ENTRIES") == 100000, "MAX_REFUSAL_ENTRIES"
    t = NOW - timedelta(days=10)
    memory = _memory(kit, [_row(host=SHOP)], [_at("m." + SHOP, t, "col_one", "run-1", 403),
                                              _at("m." + SHOP, t - HOUR, "col_two", "run-2", 403)])
    want = {"m." + SHOP: (closing(t - HOUR),), SHOP: (closing(t - HOUR),)}
    assert _plain(memory.closings()) == want, "a 403 keys its source and row host, at the earliest report"
    assert not dict(memory.throttles()), "a closing marks no throttle"
    memory = _memory(kit, [], [_at(SHOP, t, "col_one", "run-1", 200, 1)])
    assert _plain(memory.closings()) == {SHOP: (closing(None),)}, "a count report has no lower end"
    line = kit.rec.parse_line(json.dumps(REFUSAL_EXAMPLE).encode("utf-8"), 1, NOW).refusal_line
    assert line is not None, "the refusal line parses"
    memory = _memory(kit, [])
    memory.add_refusal_line(line)
    assert _plain(memory.closings()) == {HOST: (closing(EXAMPLE_TIME),)}, "a refusal line keys its host"
    # recorded under: a throttle under the row's key; a refusal line under its host and the row's key
    memory = _memory(kit, [_row(host=SHOP)], [_at("m." + SHOP, t, "col_one", "run-1", 429)])
    assert set(_plain(memory.throttles())) == {(SHOP, "col_one")}, "a 429 below the row is marked under its key"
    assert not dict(memory.closings()), "a 429 opens no closing"
    moved = _refusal_obj(host="m." + SHOP, url="https://m.%s/p/1" % SHOP)
    line = kit.rec.parse_line(json.dumps(moved).encode("utf-8"), 1, NOW).refusal_line
    assert line is not None, "the refusal line below the row parses"
    memory = _memory(kit, [_row(host=SHOP)])
    memory.add_refusal_line(line)
    assert set(_plain(memory.closings())) == {"m." + SHOP, SHOP}, "a refusal line keys its host and the row's"
    slow = kit.rec.parse_line(json.dumps(_refusal_obj(first_status=429)).encode("utf-8"), 1, NOW).refusal_line
    assert slow is not None, "a refusal line with a throttle status parses"
    memory = _memory(kit, [])
    memory.add_refusal_line(slow)
    assert not dict(memory.closings()), "a throttle line opens no closing"
    got = _plain(memory.throttles())
    assert set(got) == {(HOST, "example-collector")} and len(got[(HOST, "example-collector")]) == 1, (
        "a throttle line marks one throttle under its host and its collector")
    mark = got[(HOST, "example-collector")][0]
    assert (mark.run_id, mark.marked_at, mark.last_marked_at or mark.marked_at) == (
        "run-1", EXAMPLE_TIME, EXAMPLE_TIME), "the throttle line's mark: its run id at its time"

    def marks(*pairs):
        memory = _memory(kit, [_row()], [_at(HOST, moment, "col_one", run, 429) for moment, run in pairs])
        assert not dict(memory.closings()), "a throttle opens no closing"
        return _plain(memory.throttles())

    got = marks((t, "run-1"), (t + 20 * HOUR, "run-1"), (t + 40 * HOUR, "run-1"))
    assert got == {(HOST, "col_one"): (throttle("run-1", t, t + 40 * HOUR),)}, "marks under a day apart: one span"
    spans = marks((t, "run-1"), (t + 25 * HOUR, "run-1"))[(HOST, "col_one")]
    ends = sorted((s.marked_at, s.last_marked_at or s.marked_at) for s in spans)
    assert ends == [(t, t), (t + 25 * HOUR, t + 25 * HOUR)], "marks more than a day apart: two spans"
    got = marks((t, "run-1"), (t + 24 * HOUR, "run-1"))
    assert got == {(HOST, "col_one"): (throttle("run-1", t, t + 24 * HOUR),)}, "marks exactly a day apart: one span"
    spans = marks((t, "run-1"), (t + 24 * HOUR + SECOND, "run-1"))[(HOST, "col_one")]
    assert len(spans) == 2, "marks a day and a second apart: two spans"
    spans = marks((t, "run-1"), (t + 2 * HOUR, "run-2"))[(HOST, "col_one")]
    assert sorted(s.run_id for s in spans) == ["run-1", "run-2"], "the times of one run stay together"
    base = kit.record(_at("zulu.example.test", t, "col_one", "run-1", 429))

    def at_second(i):
        return dataclasses.replace(base, collection=dataclasses.replace(
            base.collection, observed_at=_iso(t + timedelta(seconds=i))))

    def overflows(count):
        memory = _memory(kit, [])
        try:
            for i in range(count):
                memory.add_record(at_second(i))
            memory.closings()
            memory.throttles()
        except too_many:
            return True
        return False

    monkeypatch.setattr(kit.judge, "MAX_REFUSAL_ENTRIES", 5)
    assert not overflows(2) and overflows(10), "the cap is read from MAX_REFUSAL_ENTRIES"
    # one (key, collector, run) group is one entry and each mark time one more: 4 marks hold 5, 5 marks make 6
    assert not overflows(4), "a memory of exactly 5 entries under a cap of 5 holds"
    assert overflows(5), "the entry that makes 6 under a cap of 5 raises"
    monkeypatch.setattr(kit.judge, "MAX_REFUSAL_ENTRIES", 100000)
    assert overflows(100001), "100,001 distinct marks pass the cap"


# ---- r79: a refused line that still says a refusal closes its host ---------------------------


def test_import1_r79_bad_line_rule(monkeypatch):
    _clear_switches(monkeypatch)
    kit = _Kit()
    memory_cls = _new(kit, "RefusalMemory")
    closing = _new(kit, "Closing")
    for i, fixture in enumerate((_refusal_obj(name="c" * 65), _refusal_obj(name="c" * 65, first_status=200))):
        got = kit.rec.parse_line(json.dumps(fixture).encode("utf-8"), 1, NOW).refusal
        assert got == "line_field_type", "the parser refuses the refused fixture, case %d: %s" % (i, got)
    lima = "lima.example.test"
    t = NOW - 3 * HOUR

    def product(status=403, before=0, **changes):
        obj = _at(lima, t, "col_one", "run-1", status, before)
        obj["offer"]["amount"] = "abc"
        for path, value in changes.items():
            section, field = path.split("__")
            obj[section][field] = value
        return obj

    def carrying(obj):
        obj["refusal"] = None
        return obj

    opens = (
        (_refusal_obj(name="c" * 65), HOST, EXAMPLE_TIME),
        (_refusal_obj(first_status=200), HOST, EXAMPLE_TIME),
        (product(), lima, t),
        (product(status=200, before=2, offer__amount="25.500", offer__stock="plenty"), lima, None),
        (product(collection__observed_at="yesterday"), lima, None),
        (product(status=429, before=1), lima, None),
        (product(status=429), lima, t),
        (carrying(product(status=200, before=2)), lima, None),
        (carrying(product(status=429, before=2)), lima, None),
        (carrying(product(status=403, before=2)), lima, t),
        (_refusal_obj(name="c" * 65, first_status=200), HOST, EXAMPLE_TIME),
    )
    for i, (obj, host, opened) in enumerate(opens):
        memory = memory_cls({})
        assert memory.add_bad_line(obj) is True, "bad line case %d opens a closing" % i
        assert _plain(memory.closings()) == {host: (closing(opened),)}, "bad line case %d: its closing" % i
        assert not dict(memory.throttles()), "bad line case %d: never a throttle" % i
    shouting = product()
    shouting["source"]["host"] = "Shop.example.test"
    nothing = (shouting, product(status=200), product(status=600), ["a", "JSON", "array"])
    for i, obj in enumerate(nothing):
        memory = memory_cls({})
        assert memory.add_bad_line(obj) is False, "bad line case %d feeds nothing" % i
        assert not dict(memory.closings()) and not dict(memory.throttles()), "bad line case %d: empty" % i
    # timed=False (the dry run's first pass, for a line refused for a time in the future): no lower end
    timed = ((product(), lima, t), (_refusal_obj(name="c" * 65), HOST, EXAMPLE_TIME))
    for i, (obj, host, opened) in enumerate(timed):
        memory = memory_cls({})
        assert memory.add_bad_line(obj, timed=False) is True, "timed=False, case %d: it opens a closing" % i
        assert _plain(memory.closings()) == {host: (closing(None),)}, "timed=False, case %d: no lower end" % i
        memory = memory_cls({})
        assert memory.add_bad_line(obj) is True, "the default, case %d: it opens a closing" % i
        assert _plain(memory.closings()) == {host: (closing(opened),)}, "the default, case %d: at its time" % i


# ---- r89: the own-reader line tests the category as a text first -----------------------------


def test_import1_r89_own_reader_category_must_be_text(monkeypatch):
    _clear_switches(monkeypatch)
    kit = _Kit()
    registry_cls = _attr(kit.cats, "CategoryRegistry")

    class _ListCategory(registry_cls):
        def category_of(self, record):
            return ["perfume"]

    v = kit.verdict(_obj(), registry=_ListCategory(_attr(kit.cats, "REGISTRY")))
    assert (v.state, v.reason) == ("held", "category_not_live"), "a category that is no text is not skipped"



# ---- k10: no switch and no clock in the judge (CONTROL; green at base and after) ------------


def test_import1_k10_no_switch_and_no_clock_in_the_judge():
    """CONTROL (green at base and after): by an ast walk, the judge's script calls no clock (no call
    whose name or attribute is now, utcnow, today, time, monotonic or perf_counter), and the scripts
    of the record, the judge and the categories read nothing of the process environment (no name,
    attribute or import environ or getenv). The dry run's script is not walked: it is the caller and
    reads its own arguments. At base none of the three holds one; the unit adds none. The walk also
    covers the host rules module's normalize_host and its _GENERIC_SECOND_LEVELS assignment, which
    the memory reads: no environment read and no call of that module's switch inside them."""
    root = Path(__file__).resolve().parents[1] / "scripts"
    clock = ("now", "utcnow", "today", "time", "monotonic", "perf_counter")
    env = ("environ", "getenv")

    def word(node):
        if isinstance(node, ast.Name):
            return node.id
        if isinstance(node, ast.Attribute):
            return node.attr
        if isinstance(node, ast.alias):
            return node.name.split(".")[-1]
        return None

    for name in ("kb_import_record.py", "kb_import_judge.py", "kb_import_categories.py"):
        path = root / name
        assert path.is_file(), "scripts/%s is missing" % name
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            line = getattr(node, "lineno", 0)
            assert word(node) not in env, "scripts/%s reads the environment at line %d" % (name, line)
            if name == "kb_import_judge.py" and isinstance(node, ast.Call):
                assert word(node.func) not in clock, "the judge calls a clock at line %d" % line
    hosts_path = root.parent / "app" / "services" / "deny_hosts.py"
    assert hosts_path.is_file(), "app/services/deny_hosts.py is missing"
    read = {}
    for top in ast.parse(hosts_path.read_text(encoding="utf-8")).body:
        if isinstance(top, ast.FunctionDef) and top.name == "normalize_host":
            read["normalize_host"] = top
        targets = top.targets if isinstance(top, ast.Assign) else (
            [top.target] if isinstance(top, ast.AnnAssign) else [])
        if any(isinstance(t, ast.Name) and t.id == "_GENERIC_SECOND_LEVELS" for t in targets):
            read["_GENERIC_SECOND_LEVELS"] = top
    assert sorted(read) == ["_GENERIC_SECOND_LEVELS", "normalize_host"], "the host rules the memory reads"
    for label, top in sorted(read.items()):
        for node in ast.walk(top):
            line = getattr(node, "lineno", 0)
            assert word(node) not in env, "%s reads the environment at line %d" % (label, line)
            if isinstance(node, ast.Call):
                assert word(node.func) != "data_guards_v2_enabled", "%s reads the switch at line %d" % (label, line)


# ---- Step 3 ----------------------------------------------------------------------------------

DIGITS_HOST = "tri-digit.example.test"
HOSTS_SWITCH = "ENABLE_DATA_GUARDS_V2"


def _when(text):
    """A stored time text as an aware datetime (a Z or an offset)."""
    return datetime.fromisoformat(str(text).replace("Z", "+00:00"))


def test_import1_r98_bad_line_status_written_as_digits(monkeypatch):
    """RED: in the bad-line rule only, a first status (the refusal object's or the collection's) that is
    a text of exactly three ASCII digits reads as that number: "403" closes at the line's time, "429"
    and "503" close (a bad line never marks), "200" and "404" stay no refusal; any other text stays what
    it was, and status_kind itself is unchanged."""
    _clear_switches(monkeypatch)
    kit = _Kit()
    memory_cls = _new(kit, "RefusalMemory")
    closing = _new(kit, "Closing")
    t = NOW - 3 * HOUR

    def line(status, before=0, carrying=False):
        obj = _at(DIGITS_HOST, t, "col_one", "run-1", status, before)
        obj["offer"]["amount"] = "abc"
        if carrying:
            obj["refusal"] = None
        return obj

    inner = _refusal_obj(name="c" * 65, first_status="403")
    inner["collection"] = {"refusals_before": 2}
    opens = (
        (line("403"), DIGITS_HOST, t),
        (line("429"), DIGITS_HOST, t),
        (line("503"), DIGITS_HOST, t),
        (line("403", before=2, carrying=True), DIGITS_HOST, t),
        (inner, HOST, EXAMPLE_TIME),
    )
    for i, (obj, host, opened) in enumerate(opens):
        memory = memory_cls({})
        assert memory.add_bad_line(obj) is True, "digits case %d opens a closing" % i
        assert _plain(memory.closings()) == {host: (closing(opened),)}, "digits case %d: at its time" % i
        assert not dict(memory.throttles()), "digits case %d: never a throttle" % i
    for i, status in enumerate(("200", "404", " 403", "403 ", "4030", "40", "\u0664\u0660\u0663", "403.0", "+403")):
        memory = memory_cls({})
        assert memory.add_bad_line(line(status)) is False, "text status case %d feeds nothing" % i
        assert not dict(memory.closings()), "text status case %d: no closing" % i
    for status in ("403", "429", "200"):
        assert kit.judge.status_kind(status) is None, "status_kind of a text is unchanged"


def test_import1_r99_categories_stamp_keyword(monkeypatch):
    """RED: the category module's build_rows takes one keyword stamp, default None: given, every offer's
    first_seen and last_seen are the stamp while captured_at stays the record's own time and every other
    field is today's; None (or no keyword) keeps today's rows."""
    _clear_switches(monkeypatch)
    kit = _Kit()
    module = kit.registry.get("perfume")
    params = inspect.signature(module.build_rows).parameters
    assert "stamp" in params, "build_rows takes no stamp keyword"
    assert params["stamp"].default is None, "the stamp keyword's default is not None"
    record = kit.record(_obj())
    verdict = kit.judge.judge(record, kit.snap(), kit.registry)
    assert (verdict.state, verdict.fresh) == ("accepted", True), "the base record is accepted and fresh"
    today = module.build_rows(record, verdict, _row())
    assert today[2], "the base record builds an offer"
    assert module.build_rows(record, verdict, _row(), stamp=None) == today, "stamp None keeps today's rows"
    stamp = NOW - 3 * HOUR
    product, variant, offers = module.build_rows(record, verdict, _row(), stamp=stamp)
    assert (product, variant) == today[:2], "the product and the size do not move"
    assert len(offers) == len(today[2]), "as many offers as today"
    seen = ("first_seen", "last_seen")
    for i, (got, was) in enumerate(zip(offers, today[2])):
        assert _when(got["first_seen"]) == stamp, "offer %d: first_seen is the stamp" % i
        assert _when(got["last_seen"]) == stamp, "offer %d: last_seen is the stamp" % i
        assert got["captured_at"] == was["captured_at"], "offer %d: captured_at is the record's time" % i
        rest = {k: v for k, v in got.items() if k not in seen}
        assert rest == {k: v for k, v in was.items() if k not in seen}, "offer %d: every other field" % i


def test_import1_k11_host_rules_switch_does_not_move_host_keys(monkeypatch):
    """CONTROL: host_key and host_chain give the same answers with the host rules module's switch set
    truthy and unset (the memory reads no setting through them)."""
    _clear_switches(monkeypatch)
    kit = _Kit()
    hosts = ("Shop.example.test", "www.shop.example.test", "a.b.shop.example.test.", "shop.example.test:8443",
             "www.example.test", "m.shop.example.test", "example.test", "", "  ", None, 7)
    unset = [(kit.judge.host_key(h), kit.judge.host_chain(h)) for h in hosts]
    for value in ("true", "1", "yes"):
        monkeypatch.setenv(HOSTS_SWITCH, value)
        got = [(kit.judge.host_key(h), kit.judge.host_chain(h)) for h in hosts]
        assert got == unset, "the host keys move with the switch set to case %s" % len(value)
    monkeypatch.delenv(HOSTS_SWITCH, raising=False)


def test_import1_k12_refusal_line_refusals(monkeypatch):
    """CONTROL: a refusal line whose refusal is no object, or whose collector is given as a non-object,
    is line_section_type; a missing version is line_required; a version written as text is
    line_field_type; a url on a subdomain of the line's host is taken, one on another host is not."""
    _clear_switches(monkeypatch)
    kit = _Kit()

    def parsed(obj):
        return kit.rec.parse_line(json.dumps(obj).encode("utf-8"), 1, NOW)

    no_object = copy.deepcopy(REFUSAL_EXAMPLE)
    no_object["refusal"] = "closed"
    no_version = copy.deepcopy(REFUSAL_EXAMPLE)
    del no_version["version"]
    text_version = dict(copy.deepcopy(REFUSAL_EXAMPLE), version="1")
    cases = (
        (no_object, "line_section_type"),
        (_refusal_obj(collector=7), "line_section_type"),
        (_refusal_obj(collector="col_one"), "line_section_type"),
        (_refusal_obj(collector=["col_one"]), "line_section_type"),
        (no_version, "line_required"),
        (text_version, "line_field_type"),
        (_refusal_obj(url="https://beta.example.test/p/1"), "line_url_host"),
        (_refusal_obj(host="m." + HOST, url=ORIGIN + "/p/1"), "line_url_host"),
    )
    for i, (obj, want) in enumerate(cases):
        got = parsed(obj)
        assert (got.refusal, got.refusal_line) == (want, None), "refusal line case %d: %s" % (i, got.refusal)
    taken = parsed(_refusal_obj(url="https://m.%s/p/1" % HOST))
    assert taken.refusal is None and taken.refusal_line is not None, "a url on a subdomain of the host"
    assert taken.refusal_line.host == HOST, "the line keeps its own host"
