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

The new modules are reached through ``_mod()`` (find_spec + an assertion), so every RED row fails at
base on an AssertionError inside its body. The judge is pure: every row passes its own snapshot and
its own clock; nothing is fetched.

Every host is invented under example.test; brands and titles are invented ("Testhouse Alpha",
"Slate Meadow"). No row opens a socket; the switches of the environment are cleared per row.
Hygiene: pure ASCII, LF.
"""
from __future__ import annotations

import copy
import dataclasses
import importlib
import importlib.util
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
    # the words live only in a category module that declares them: no production file names them
    root = Path(__file__).resolve().parents[1]
    production = ("scripts/kb_import_record.py", "scripts/kb_import_categories.py",
                  "scripts/kb_import_judge.py", "scripts/kb_import_dry_run.py",
                  "docs/import/RECORD_V1.md", "docs/import/record_v1.schema.json")
    for rel in production:
        path = root / rel
        assert path.is_file(), "%s is missing" % rel
        text = path.read_text(encoding="utf-8")
        for word in ("form_unknown", "identity_empty"):
            assert word not in text, "%s names %s" % (rel, word)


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
