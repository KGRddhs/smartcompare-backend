"""IMPORT-1 step 1a: the record (scripts/kb_import_record.py), rows of spec 5.1 and of the
review's reading of it.

RED rows here: r01 (the line refusals in order), r02 (numbers), r03 (the digest), r04 (the round
trip), r05 (the two shapes, field by field), r42 (the bounded line reader), r43 (a nest of brackets
never crashes the read), r45 (the bounds), r48 (no pattern sees a text over its bound), r52
(effective_stock), r53 (the adapter's stock), r74 (a score of more than 28 significant digits
refuses its line: a score is never rounded; limit L1). CONTROL rows here: k07 (the parser's
branches) and k08 (the exact edge of the line bound), both limit L4.

Step 2 RED rows: r17 (the sighting gains the shade text, the option text and the category's
shade code), r18 (one text for a zero score; the digit bound SCORE_DIGITS_MAX, read by
score_text) and r34 (the parser's own bound on the digits of a whole number, WHOLE_DIGITS_MAX).

Step 2, unit U0b: RED rows r90 (the refusal line in record version 1) and r91 (the product path
refuses it); r17 gains a makeup pair that differs in another attribute and an empty makeup object.

The module is reached through ``_mod()`` (find_spec + an assertion), never imported at module top,
so every RED row fails at base on an AssertionError inside its body.

Every host is invented under example.test; brands and titles are invented ("Testhouse Alpha",
"Slate Meadow"). No row opens a socket, reads a setting or writes outside tmp_path.
Hygiene: pure ASCII, LF.
"""
from __future__ import annotations

import copy
import hashlib
import importlib
import importlib.util
import inspect
import io
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal

MOD = "scripts.kb_import_record"
NOW = datetime(2026, 11, 2, 6, 0, tzinfo=timezone.utc)
HOST = "alpha.example.test"
URL = "https://alpha.example.test/p/slate-meadow"
HEX_A = "a" * 64

LINE_REFUSALS = (
    "line_too_long", "line_not_utf8", "line_not_json", "line_not_object", "line_version",
    "line_unknown_key", "line_section_type", "line_required", "line_field_type", "line_url_host",
    "line_future",
)


def _present(name):
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def _mod():
    assert _present(MOD), "scripts/kb_import_record.py does not exist (IMPORT-1 not built)"
    return importlib.import_module(MOD)


def _attr(mod, name):
    assert hasattr(mod, name), "%s.%s is missing (IMPORT-1 not built)" % (mod.__name__, name)
    return getattr(mod, name)


def _iso(moment):
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def _obj():
    """One full version-1 record that every test of 2.3 passes."""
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


def _line(obj):
    return json.dumps(obj).encode("utf-8")


def _parse(rec, raw, line_no=1):
    return rec.parse_line(raw, line_no, NOW)


def _refusal(rec, raw):
    res = _parse(rec, raw)
    return res.refusal if res.record is None else None


_DROP = object()


def _with(path, value, obj=None):
    obj = copy.deepcopy(obj if obj is not None else _obj())
    node = obj
    for part in path[:-1]:
        node = node[part]
    if value is _DROP:
        node.pop(path[-1], None)
    else:
        node[path[-1]] = value
    return obj


# ---------------------------------------------------------------------------
# r01: every refusal word, in the order of 2.3; a bad line never stops the next
# ---------------------------------------------------------------------------


def test_import1_r01_line_refusals_in_order():
    rec = _mod()
    assert tuple(_attr(rec, "LINE_REFUSALS")) == LINE_REFUSALS, "LINE_REFUSALS order"
    future = _iso(NOW + timedelta(seconds=301))
    other = "https://other.example.test/p/1"
    cases = [
        ("line_too_long", b"{" + b" " * 65536 + b"}"),
        ("line_not_utf8", b"\xff" + _line(_obj())),
        ("line_not_json", b"{not json"),
        ("line_not_json", b"\xef\xbb\xbf" + _line(_obj())),
        ("line_not_object", b"[1, 2]"),
        ("line_version", _line(_with(("version",), 2))),
        ("line_unknown_key", _line(_with(("description",), "x"))),
        ("line_unknown_key", _line(_with(("offer", "description"), "x"))),
        ("line_section_type", _line(_with(("source",), "x"))),
        ("line_required", _line(_with(("offer", "amount"), _DROP))),
        ("line_required", _line(_with(("product", "title_text"), None))),
        ("line_required", _line(_with(("collection", "observed_at"), _DROP))),
        ("line_field_type", _line(_with(("offer", "amount"), 25))),
        ("line_field_type", _line(_with(("product", "title_text"), "Slate\x00Meadow"))),
        ("line_field_type", _line(_with(("collection", "observed_at"), "2026-11-02T05:00:00"))),
        ("line_field_type", _line(_with(("attributes",), {"perfume": {}, "makeup": {}}))),
        ("line_field_type", _line(_with(("collection", "method"), "browse"))),
        ("line_url_host", _line(_with(("source", "url"), other))),
        ("line_future", _line(_with(("collection", "observed_at"), future))),
        # two defects: the earlier word of 2.3 names the line
        ("line_unknown_key", _line(_with(("offer", "amount"), _DROP, _with(("description",), "x")))),
        ("line_section_type", _line(_with(("offer",), "x", _with(("product", "title_text"), None)))),
        ("line_required", _line(_with(("offer", "currency"), "bhd", _with(("offer", "amount"), _DROP)))),
        ("line_field_type", _line(_with(("source", "url"), other, _with(("offer", "currency"), "bhd")))),
        ("line_url_host", _line(_with(("collection", "observed_at"), future,
                                      _with(("source", "url"), other)))),
    ]
    seen = set()
    for i, (want, raw) in enumerate(cases):
        got = _refusal(rec, raw)
        assert got == want, "case %d wants %s" % (i, want)
        seen.add(got)
        good = _parse(rec, _line(_obj()), i + 2)
        assert good.record is not None and good.refusal is None, "the line after case %d" % i
    assert seen == set(LINE_REFUSALS), "every refusal word fires"
    # a subdomain of source.host is the host's own; observed_at at now + 300 s exactly is not future
    sub = _with(("source", "url"), "https://shop.alpha.example.test/p/1")
    assert _parse(rec, _line(sub)).record is not None, "url on a subdomain"
    edge = _with(("collection", "observed_at"), _iso(NOW + timedelta(seconds=300)))
    assert _parse(rec, _line(edge)).record is not None, "observed_at at now + 300 s"
    # CRLF line end is accepted
    assert _parse(rec, _line(_obj()) + b"\r\n").record is not None, "CRLF"
    # a record whose collection fields other than observed_at are absent is NOT malformed
    bare = _obj()
    bare["collection"] = {"observed_at": bare["collection"]["observed_at"]}
    assert _parse(rec, _line(bare)).record is not None, "collection fields absent"


# ---------------------------------------------------------------------------
# r02: numbers
# ---------------------------------------------------------------------------


def _score_line(text):
    raw = json.dumps(_obj())
    assert '"score": null' in raw
    return raw.replace('"score": null', '"score": ' + text).encode("utf-8")


def test_import1_r02_numbers():
    rec = _mod()
    for word in ("NaN", "Infinity", "-Infinity"):
        assert _refusal(rec, _score_line(word)) == "line_not_json", "constant %s" % word
        assert _parse(rec, _line(_obj())).record is not None, "the next line after %s" % word
    assert _refusal(rec, _score_line("1e400")) == "line_field_type", "score 1e400"
    assert _refusal(rec, _score_line("1000000.5")) == "line_field_type", "score over the bound"
    assert _refusal(rec, _score_line("-1000000.5")) == "line_field_type", "score under the bound"
    assert _parse(rec, _score_line("-1000000")).record is not None, "score at the bound"
    assert _refusal(rec, _line(_with(("version",), True))) == "line_field_type", "version true"
    assert _refusal(rec, _line(_with(("collection", "first_status"), True))) == "line_field_type"
    assert _refusal(rec, _line(_with(("collection", "refusals_before"), False))) == "line_field_type"
    assert _refusal(rec, _line(_with(("collection", "first_status"), 600))) == "line_field_type"
    assert _parse(rec, _line(_with(("collection", "first_status"), "check_page"))).record is not None
    assert _parse(rec, _line(_obj())).record is not None, "the next line is still read"
    r = _parse(rec, _score_line("12.50")).record
    assert r is not None
    data = rec.canonical_bytes(r)
    assert isinstance(data, bytes)
    assert b"NaN" not in data and b"Infinity" not in data

    def _refuse(word):
        raise ValueError(word)

    json.loads(data.decode("utf-8"), parse_constant=_refuse)


# ---------------------------------------------------------------------------
# r03: the digest
# ---------------------------------------------------------------------------


def test_import1_r03_digest():
    rec = _mod()
    base = _parse(rec, _line(_obj())).record
    d0 = rec.record_digest(base)
    assert re.fullmatch(r"[a-f0-9]{64}", d0), "digest form"
    reordered = json.dumps(_obj(), sort_keys=True, indent=2).replace("\n", " ").encode("utf-8")
    assert rec.record_digest(_parse(rec, reordered).record) == d0, "key order and white space"
    obj = _obj()
    obj["identifiers"] = {}
    obj["variant"].pop("shade_text")
    obj["permission"].pop("terms_url")
    assert rec.record_digest(_parse(rec, _line(obj)).record) == d0, "absent == null"
    changed = _with(("offer", "amount"), "25.501")
    assert rec.record_digest(_parse(rec, _line(changed)).record) != d0, "a changed amount"
    a = _parse(rec, _score_line("1.10")).record
    b = _parse(rec, _score_line("1.1")).record
    assert rec.record_digest(a) == rec.record_digest(b), "score 1.10 and 1.1"
    assert rec.canonical_obj(a)["collector"]["score"] == "1.1", "score written as text"
    assert rec.record_digest(a) != d0, "a score changes the digest"


# ---------------------------------------------------------------------------
# r04: the round trip
# ---------------------------------------------------------------------------


def _crafted():
    out = [_obj()]
    o = _obj()
    o["attributes"] = {"perfume": {"concentration_text": "Eau de Parfum", "gender_text": "unisex",
                                   "inspired": False}}
    o["identifiers"] = {"gtin": "1234567890128", "mpn": "M-1", "sku": "SKU-1"}
    out.append(o)
    o = _obj()
    o["collection"] = {"observed_at": o["collection"]["observed_at"]}
    o["permission"] = {}
    o["attributes"] = {"widgets": {"colour_word": "blue", "boxed": True, "weight": "1.5", "note": None}}
    out.append(o)
    o = _obj()
    o["attributes"] = {"makeup": {"shade_code": "S1", "finish_text": "matte", "form_text": "stick"}}
    o["offer"]["list_amount"] = "30"
    o["offer"]["stock"] = None
    out.append(o)
    return out


def test_import1_r04_round_trip():
    rec = _mod()
    raws = [_line(o) for o in _crafted()] + [_score_line("-3.250"), _score_line("7")]
    for i, raw in enumerate(raws):
        r = _parse(rec, raw).record
        assert r is not None, "crafted record %d parses" % i
        data = rec.canonical_bytes(r)
        back = rec.from_canonical(json.loads(data.decode("utf-8")))
        assert back == r, "round trip of record %d" % i
        assert rec.canonical_bytes(back) == data, "canonical bytes of record %d" % i
        assert rec.record_digest(back) == rec.record_digest(r)
    score = rec.canonical_obj(_parse(rec, _score_line("-3.250")).record)["collector"]["score"]
    assert score == "-3.25", "score text"
    assert rec.from_canonical({"version": 1}) is None, "an object that does not parse"
    assert rec.from_canonical({"bad": "x"}) is None


# ---------------------------------------------------------------------------
# r05 and r53: the two shapes, field by field, and their stock
# ---------------------------------------------------------------------------


def _shape_a():
    return {
        "merchant_host": HOST, "url": URL, "market": "BH", "listing_id": "L1",
        "variant_selector": "size-100", "observed_at": _iso(NOW - timedelta(hours=2)),
        "evidence": {"file": "page-a.html", "sha256": HEX_A},
        "title_text": "Slate Meadow Eau de Parfum 100ml", "brand_text": "Testhouse Alpha",
        "size_ml": 100, "pack_kind": "tester", "is_inspired_formulation": False,
        "amount": Decimal("25.5"), "previous_amount": Decimal("30"), "currency": "BHD",
        "price_kind": "sale", "in_stock": True,
        "shop_name": "Shop One", "status": "ok", "brand_basis": "title", "currency_evidence": "page",
    }


def _shape_b():
    return {
        "merchant_host": HOST, "url": URL, "market": "BH", "listing_id": "L2",
        "observed_at": _iso(NOW - timedelta(hours=3)),
        "title_text": "Quiet Harbour Eau de Toilette 50ml", "brand_text": "Testhouse Gamma",
        "size_ml": 50, "pack_kind": "not-a-word", "amount": Decimal("12"), "list_amount": Decimal("15.25"),
        "currency": "BHD", "price_kind": "shelf", "in_stock": False,
        "currency_evidence": "feed", "source_timestamp": _iso(NOW - timedelta(days=2)),
    }


def _adapt(rec, obj, shape, name="col_a", run_id="run-a"):
    out = rec.adapt_shape(obj, shape, name, run_id)
    assert isinstance(out, dict), "adapt_shape returns a dict"
    raw = json.dumps(out).encode("utf-8")
    res = rec.parse_line(raw, 1, NOW)
    assert res.record is not None, "the adapted %s row parses (refusal %s)" % (shape, res.refusal)
    return rec.canonical_obj(res.record)


def test_import1_r05_shapes_field_by_field():
    rec = _mod()
    a = _adapt(rec, _shape_a(), "A")
    want_a = {
        ("collector", "name"): "col_a", ("collector", "run_id"): "run-a", ("collector", "tool"): None,
        ("source", "host"): HOST, ("source", "url"): URL, ("source", "market"): "BH",
        ("source", "listing_id"): "L1", ("source", "variant_id"): "size-100",
        ("collection", "method"): None, ("collection", "client_name"): None,
        ("collection", "identity"): None, ("collection", "robots"): None,
        ("collection", "first_status"): None, ("collection", "refusals_before"): None,
        ("collection", "observed_at"): _iso(NOW - timedelta(hours=2)),
        ("collection", "evidence"): {"file": "page-a.html", "sha256": HEX_A},
        ("permission", "terms"): None, ("permission", "terms_url"): None,
        ("permission", "terms_read_at"): None,
        ("product", "title_text"): "Slate Meadow Eau de Parfum 100ml", ("product", "brand_text"): "Testhouse Alpha",
        ("product", "category_text"): None, ("product", "manufacturer_text"): None,
        ("identifiers", "gtin"): None, ("identifiers", "mpn"): None, ("identifiers", "sku"): None,
        ("variant", "size_value"): "100", ("variant", "size_unit"): "ml", ("variant", "pack_kind"): "tester",
        ("offer", "amount"): "25.5", ("offer", "list_amount"): "30", ("offer", "currency"): "BHD",
        ("offer", "price_kind"): "sale", ("offer", "price_seen_in"): None,
    }
    for (sec, field), want in want_a.items():
        assert a[sec][field] == want, "shape A %s.%s" % (sec, field)
    assert a["attributes"]["perfume"]["inspired"] is False, "shape A inspired"
    b = _adapt(rec, _shape_b(), "B")
    want_b = {
        ("source", "listing_id"): "L2", ("source", "variant_id"): None,
        ("collection", "method"): None, ("collection", "evidence"): None,
        ("collection", "observed_at"): _iso(NOW - timedelta(hours=3)),
        ("variant", "size_value"): "50", ("variant", "size_unit"): "ml", ("variant", "pack_kind"): "unknown",
        ("offer", "amount"): "12", ("offer", "list_amount"): "15.25", ("offer", "price_kind"): "shelf",
        ("offer", "price_seen_in"): None,
    }
    for (sec, field), want in want_b.items():
        assert b[sec][field] == want, "shape B %s.%s" % (sec, field)
    assert b["attributes"] == {}, "shape B carries no attribute"
    # evidence without a sha256 is null; a shape-A row without previous_amount has no list amount
    obj = _shape_a()
    obj["evidence"] = {"file": "page-a.html"}
    obj.pop("previous_amount")
    obj.pop("price_kind")
    a2 = _adapt(rec, obj, "A")
    assert a2["collection"]["evidence"] is None, "evidence without a sha256"
    assert a2["offer"]["list_amount"] is None
    assert a2["offer"]["price_kind"] == "unknown", "shape A price_kind absent"
    # an unmapped field never leaks: the adapted object holds only record keys
    out = json.dumps(rec.adapt_shape(_shape_a(), "A", "col_a", "run-a"))
    assert "shop_name" not in out and "brand_basis" not in out and "currency_evidence" not in out


def test_import1_r53_adapter_stock_never_in_stock():
    rec = _mod()
    for shape, maker in (("A", _shape_a), ("B", _shape_b)):
        for value, want in ((True, "unknown"), (False, "out_of_stock"), (_DROP, "unknown")):
            obj = maker()
            if value is _DROP:
                obj.pop("in_stock")
            else:
                obj["in_stock"] = value
            got = _adapt(rec, obj, shape)["offer"]
            assert got["stock"] == want, "shape %s stock for %r" % (shape, value)
            assert got["stock_seen_in"] is None, "shape %s names no place" % shape


# ---------------------------------------------------------------------------
# r52: effective_stock
# ---------------------------------------------------------------------------


def test_import1_r52_effective_stock_table():
    rec = _mod()
    fn = _attr(rec, "effective_stock")
    table = (
        ("in_stock", "visible", "in_stock"), ("in_stock", "structured", "in_stock"),
        ("in_stock", "both", "in_stock"), ("in_stock", "feed", "in_stock"),
        ("in_stock", None, "unknown"), ("out_of_stock", None, "out_of_stock"),
        ("out_of_stock", "visible", "out_of_stock"), ("preorder", None, "preorder"),
        ("unknown", "visible", "unknown"), (None, None, "unknown"), (None, "visible", "unknown"),
    )
    for stock, seen, want in table:
        obj = _obj()
        obj["offer"]["stock"] = stock
        obj["offer"]["stock_seen_in"] = seen
        r = _parse(rec, _line(obj)).record
        assert r is not None
        assert fn(r.offer) == want, "stock %r seen in %r" % (stock, seen)
    assert tuple(_attr(rec, "SEEN_IN")) == ("structured", "visible", "both", "feed")
    assert tuple(_attr(rec, "STOCK_WORDS")) == ("in_stock", "out_of_stock", "preorder", "unknown")


# ---------------------------------------------------------------------------
# r42: the bounded line reader
# ---------------------------------------------------------------------------


class _ReadSpy:
    def __init__(self, data):
        self._fh = io.BytesIO(data)
        self.asks = []
        self.results = []

    def readline(self, size=-1):
        self.asks.append(size)
        out = self._fh.readline(size)
        self.results.append(len(out))
        return out

    def read(self, size=-1):
        self.asks.append(size)
        out = self._fh.read(size)
        self.results.append(len(out))
        return out

    def __iter__(self):
        raise AssertionError("the reader iterates the file object")


def test_import1_r42_bounded_read():
    rec = _mod()
    cap = _attr(rec, "MAX_LINE_BYTES") + 1
    good1 = _line(_obj())
    good2 = _line(_with(("source", "listing_id"), "L2"))
    long_line = b"x" * 200000
    for tail in (b"\n", b""):
        spy = _ReadSpy(good1 + b"\n" + long_line + b"\n" + good2 + tail)
        got = list(rec.iter_lines(spy))
        assert [n for n, _ in got] == [1, 2, 3], "line numbers"
        assert got[1][1] is None, "the long line is yielded as None"
        assert got[0][1].rstrip(b"\r\n") == good1 and got[2][1].rstrip(b"\r\n") == good2
        assert spy.asks, "the reader calls readline"
        assert all(0 < a <= cap for a in spy.asks), "no read asks for more than MAX_LINE_BYTES + 1"
        assert max(spy.results) <= cap, "no read returns more than MAX_LINE_BYTES + 1"
        # the long line last, with and without a final newline
        spy = _ReadSpy(good1 + b"\n" + long_line + tail)
        got = list(rec.iter_lines(spy))
        assert [n for n, _ in got] == [1, 2] and got[1][1] is None
        assert max(spy.results) <= cap
    # plain bytes over max_plain: SourceTooBig after the lines before were yielded
    too_big = _attr(rec, "SourceTooBig")
    assert issubclass(too_big, Exception)
    data = b"".join(b"%09d\n" % i for i in range(10))
    seen = []
    raised = False
    try:
        for item in rec.iter_lines(_ReadSpy(data), max_plain=35):
            seen.append(item)
    except too_big:
        raised = True
    assert raised, "SourceTooBig"
    assert [n for n, _ in seen] == [1, 2, 3], "the lines within the bound were yielded"


# ---------------------------------------------------------------------------
# r43: a nest of brackets never crashes the read (reading R1)
# ---------------------------------------------------------------------------


def test_import1_r43_nested_brackets_refused():
    rec = _mod()
    for raw in (b"[" * 32000 + b"]" * 32000, b'{"a":' * 10000 + b"1" + b"}" * 10000,
                b'{"version": 1, "collector": ' + b"[" * 30000 + b"]" * 30000 + b"}"):
        assert len(raw) <= 65536
        res = _parse(rec, raw)
        assert res.record is None and res.refusal == "line_not_json", "a deep nest is line_not_json"
    assert _parse(rec, _line(_obj())).record is not None, "the next line is read"


# ---------------------------------------------------------------------------
# r45: the bounds (reading R2)
# ---------------------------------------------------------------------------


def test_import1_r45_bounds():
    rec = _mod()
    assert _attr(rec, "MAX_LINE_BYTES") == 65536
    assert _attr(rec, "DEFAULT_PLAIN_BYTES") == 536870912
    assert _attr(rec, "MAX_PLAIN_BYTES") == 4294967296
    assert _attr(rec, "MAX_LINES") == 3000000
    assert _attr(rec, "SCORE_BOUND") == Decimal(1000000)
    assert _attr(rec, "RECORD_VERSION") == 1
    params = inspect.signature(rec.iter_lines).parameters
    assert params["max_line"].default == 65536, "iter_lines max_line default"
    assert params["max_plain"].default == 536870912, "iter_lines max_plain default"
    words = {
        "METHODS": ("open_page", "platform_feed", "sitemap_page", "partner_export", "search_extract"),
        "IDENTITIES": ("named", "plain_browser", "disguised"),
        "ROBOTS_WORDS": ("allow", "disallow", "absent", "not_read"),
        "TERMS_WORDS": ("allowed", "silent", "forbidden", "partner_yes", "not_read"),
        "SIZE_UNITS": ("ml", "g", "oz", "pcs"),
        "PACK_KINDS": ("retail", "tester", "gift_set", "refill", "sample", "decant", "bulk", "unknown"),
        "PRICE_KINDS": ("shelf", "sale", "member", "from", "wholesale", "unknown"),
    }
    for name, want in words.items():
        assert tuple(_attr(rec, name)) == want, name


# ---------------------------------------------------------------------------
# r48: every length bound is checked before a pattern runs (reading R2)
# ---------------------------------------------------------------------------


class _PatSpy:
    _CALLS = ("match", "fullmatch", "search", "findall", "finditer", "sub", "subn", "split")

    def __init__(self, pat, seen):
        self._pat = pat
        self._seen = seen

    def __getattr__(self, name):
        attr = getattr(self._pat, name)
        if name not in self._CALLS:
            return attr

        def wrapped(*args, **kwargs):
            for value in list(args) + list(kwargs.values()):
                if isinstance(value, (str, bytes)):
                    self._seen.append(len(value))
            return attr(*args, **kwargs)

        return wrapped


def test_import1_r48_no_pattern_sees_an_overlong_text(monkeypatch):
    rec = _mod()
    seen = []
    spied = 0
    for name, value in list(vars(rec).items()):
        if isinstance(value, re.Pattern):
            monkeypatch.setattr(rec, name, _PatSpy(value, seen))
            spied += 1
    assert spied > 0, "the module keeps its compiled patterns at module level"
    assert _parse(rec, _line(_obj())).record is not None
    assert seen, "the good line reaches the module's patterns"
    big = 20000
    cases = (
        ("collector", "name", "a" * big), ("collector", "run_id", "r" * big),
        ("source", "host", "h" * big + ".example.test"), ("source", "url", URL + "/" + "p" * big),
        ("source", "market", "B" * big), ("source", "listing_id", "L" * big),
        ("collection", "observed_at", "2" * big), ("collection", "client_name", "c" * big),
        ("product", "title_text", "T" * big), ("product", "brand_text", "B" * big),
        ("identifiers", "gtin", "1" * big), ("variant", "size_value", "1" * big),
        ("offer", "amount", "1" * big), ("offer", "currency", "B" * big),
        ("permission", "terms_url", "https://alpha.example.test/" + "t" * big),
        ("collection", "evidence", {"file": "page-1.html", "sha256": "a" * big}),
        ("attributes", "widgets", {"note": "n" * big}),
    )
    for sec, field, value in cases:
        del seen[:]
        raw = _line(_with((sec, field), value))
        assert len(raw) < 65536
        assert _refusal(rec, raw) == "line_field_type", "an overlong %s.%s" % (sec, field)
        assert not seen or max(seen) < big, "a pattern ran on an overlong %s.%s" % (sec, field)


# ---------------------------------------------------------------------------
# r64: a shape's number never becomes a long text (the adapter bounds it before it forms one)
# ---------------------------------------------------------------------------


def _shape_text(obj, **numbers):
    """A shape row as JSON text; each named field carries the number text it is given."""
    plain = {k: (float(v) if isinstance(v, Decimal) else v) for k, v in obj.items()}
    for name in numbers:
        plain[name] = "@@%s@@" % name
    text = json.dumps(plain)
    for name, number in numbers.items():
        assert '"@@%s@@"' % name in text
        text = text.replace('"@@%s@@"' % name, number)
    return text.encode("utf-8")


def test_import1_r64_shape_number_bounded():
    rec = _mod()
    for value in (Decimal("1e5000000"), Decimal("1e-5000000"), Decimal("1e11"), Decimal("0.0000001"),
                  Decimal("-12345678901.000001"), Decimal("-1")):
        for name, section, field in (("size_ml", "variant", "size_value"), ("amount", "offer", "amount"),
                                     ("previous_amount", "offer", "list_amount")):
            row = _shape_a()
            row[name] = value
            got = rec.adapt_shape(row, "A", "shape_a", "r1")[section][field]
            assert got is value, "shape A %s of exponent %d is passed on, never formed as a text" % (
                name, value.adjusted())
        row = _shape_b()
        row["list_amount"] = value
        assert rec.adapt_shape(row, "B", "shape_b", "r1")["offer"]["list_amount"] is value, "shape B list_amount"
    for name in ("size_ml", "amount", "previous_amount"):
        for number in ("1e5000000", "1e-5000000", "1e11", "0.0000001"):
            res = rec.parse_shape_line(_shape_text(_shape_a(), **{name: number}), 1, NOW, "A", "shape_a", "r1")
            assert res.record is None and res.refusal == "line_field_type", "shape A %s %s" % (name, number)
    res = rec.parse_shape_line(_shape_text(_shape_b(), list_amount="1e5000000"), 1, NOW, "B", "shape_b", "r1")
    assert res.record is None and res.refusal == "line_field_type", "shape B list_amount"
    # a whole number that cannot be DECIMAL is passed on as it is too (never a text of thousands of digits)
    for value in (10 ** 11, -1, 10 ** 4000):
        row = _shape_a()
        row["size_ml"] = value
        got = rec.adapt_shape(row, "A", "shape_a", "r1")["variant"]["size_value"]
        assert type(got) is int and got == value, "a whole number of %d digits is passed on" % len(str(abs(value)))
    row = _shape_a()
    row["size_ml"] = 10 ** 11 - 1
    assert rec.adapt_shape(row, "A", "shape_a", "r1")["variant"]["size_value"] == "99999999999"
    # what fits DECIMAL is formed as before, a zero written with an exponent included
    row = _shape_a()
    row["size_ml"], row["amount"], row["previous_amount"] = 100, Decimal("25.5"), Decimal("0E+11")
    out = rec.adapt_shape(row, "A", "shape_a", "r1")
    assert out["variant"]["size_value"] == "100" and out["offer"]["amount"] == "25.5"
    assert out["offer"]["list_amount"] == "0", "a zero with an exponent is still the text 0"
    row["amount"] = Decimal("99999999999.999999")
    assert rec.adapt_shape(row, "A", "shape_a", "r1")["offer"]["amount"] == "99999999999.999999", "the widest"
    row["amount"] = Decimal("1E+10")
    assert rec.adapt_shape(row, "A", "shape_a", "r1")["offer"]["amount"] == "10000000000"
    res = rec.parse_shape_line(_shape_text(_shape_a(), amount="25.5"), 1, NOW, "A", "shape_a", "r1")
    assert res.record is not None and res.record.offer.amount == "25.5", "a plain shape row still parses"


# ---------------------------------------------------------------------------
# r65: collector.score is bounded by its exponent before any text of it is formed
# ---------------------------------------------------------------------------


class _FormatSpy:
    def __init__(self):
        self.longest = 0

    def __call__(self, value, spec=""):
        out = format(value, spec)
        self.longest = max(self.longest, len(out))
        return out


def test_import1_r65_score_bounded_before_its_text(monkeypatch):
    rec = _mod()
    spy = _FormatSpy()
    monkeypatch.setattr(rec, "format", spy, raising=False)
    for text in ("1e1000000", "-1e1000000", "1e-999990", "1e-65", "1e7", "9999999"):
        assert rec.score_text(Decimal(text)) is None, "score %s" % text
    assert spy.longest <= 128, "no long text is formed for a score (longest %d)" % spy.longest
    assert rec.score_text(Decimal("0E+100")) == "0"
    assert rec.score_text(Decimal("-1000000")) == "-1000000"
    assert rec.score_text(Decimal("1e-60")) == "0." + "0" * 59 + "1"
    assert rec.score_text(12) == "12" and rec.score_text(True) is None and rec.score_text("1") is None
    assert spy.longest <= 128
    assert _refusal(rec, _score_line("1e-999999999")) == "line_field_type", "a score under the range"
    assert _refusal(rec, _score_line("1e999999999")) == "line_field_type", "a score over the range"
    assert _parse(rec, _score_line("0e999999999")).record is not None, "a zero score with an exponent"


# ---------------------------------------------------------------------------
# r72: a key written twice in one object makes the line unreadable
# ---------------------------------------------------------------------------


def test_import1_r72_repeated_key_refused():
    rec = _mod()
    good = json.dumps(_obj())
    assert '"first_status": 200' in good and good.startswith('{"version": 1, ')
    cases = (
        good.replace('"first_status": 200', '"first_status": 403, "first_status": 200'),
        good.replace('"first_status": 200', '"first_status": 200, "first_status": 200'),
        good.replace('{"version": 1, ', '{"version": 1, "version": 1, '),
        good.replace('"sha256": ', '"sha256": "%s", "sha256": ' % HEX_A),
        good.replace('"attributes": {}', '"attributes": {"widgets": {"a": "x", "a": "y"}}'),
    )
    for i, text in enumerate(cases):
        assert text != good, "case %d changes the line" % i
        assert _refusal(rec, text.encode("utf-8")) == "line_not_json", "a repeated key, case %d" % i
    assert _parse(rec, good.encode("utf-8")).record is not None, "the next line is read"


# ---------------------------------------------------------------------------
# r74: a score is never rounded: more than 28 significant digits refuse the line (limit L1)
# ---------------------------------------------------------------------------

SCORE_28 = "123456.7890123456789012345678"
SCORE_28_NEXT = "123456.7890123456789012345677"
SCORE_29 = "123456.78901234567890123456789"


def test_import1_r74_score_never_rounded():
    rec = _mod()
    assert len(Decimal(SCORE_29).as_tuple().digits) == 29 and len(Decimal(SCORE_28).as_tuple().digits) == 28
    over = (SCORE_29, "-" + SCORE_29, "0.12345678901234567890123456789",
            "123456.78901234567890123456781", "123456.78901234567890123456782")
    for i, text in enumerate(over):
        assert len(Decimal(text).as_tuple().digits) == 29
        assert rec.score_text(Decimal(text)) is None, "a score of 29 significant digits, case %d" % i
        assert _refusal(rec, _score_line(text)) == "line_field_type", "a line with a 29-digit score, case %d" % i
        assert _parse(rec, _line(_obj())).record is not None, "the next line is read"
    a = _parse(rec, _score_line(SCORE_28)).record
    b = _parse(rec, _score_line(SCORE_28_NEXT)).record
    assert a is not None and b is not None, "a score of 28 significant digits is taken"
    assert rec.canonical_obj(a)["collector"]["score"] == SCORE_28, "its text holds all 28 digits"
    assert rec.canonical_obj(b)["collector"]["score"] == SCORE_28_NEXT
    assert rec.score_text(Decimal(SCORE_28)) == SCORE_28
    assert rec.record_digest(a) != rec.record_digest(b), "two scores that differ in the 28th digit"
    # the cases of r02 and r65 still hold
    assert _refusal(rec, _score_line("1e400")) == "line_field_type"
    assert _refusal(rec, _score_line("1000000.5")) == "line_field_type"
    assert _parse(rec, _score_line("-1000000")).record is not None
    assert rec.score_text(Decimal("1e-60")) == "0." + "0" * 59 + "1"
    assert rec.score_text(Decimal("0E+100")) == "0" and rec.score_text(12) == "12"
    assert rec.canonical_obj(_parse(rec, _score_line("1.10")).record)["collector"]["score"] == "1.1"


# ---------------------------------------------------------------------------
# k07: the parser's branches (CONTROL, green at base; limit L4)
# ---------------------------------------------------------------------------


def test_import1_k07_parser_branches():
    rec = _mod()
    many = {"k%d" % i: "x" for i in range(33)}
    evidence = {"file": "page-1.html", "sha256": HEX_A, "size_word": "1"}
    cases = (
        ("line_field_type", _with(("source", "url"), "https://alpha.example.test/p/slate meadow")),
        ("line_field_type", _with(("source", "url"), "https://alpha.example.test:99999/p/1")),
        ("line_field_type", _with(("source", "url"), "https://alpha.example.test:0/p/1")),
        ("line_field_type", _with(("source", "url"), "https://alpha.example.test:abc/p/1")),
        ("line_field_type", _with(("attributes",), {"widgets": many})),
        ("line_field_type", _with(("attributes",), {"widgets": {"Bad": "x"}})),
        ("line_field_type", _with(("attributes",), {"widgets": {"9lives": "x"}})),
        ("line_field_type", _with(("attributes",), {"widgets": {"a-b": "x"}})),
        ("line_field_type", _with(("attributes",), {"widgets": {"a" * 65: "x"}})),
        ("line_field_type", _with(("attributes",), {"widgets": {"weight": 1.5}})),
        ("line_field_type", _with(("attributes",), {"widgets": {"count": 3}})),
        ("line_field_type", _with(("attributes",), {"perfume": {"inspired": "yes"}})),
        ("line_field_type", _with(("attributes",), {"perfume": {"concentration_text": 5}})),
        ("line_unknown_key", _with(("collection", "evidence"), evidence)),
        ("line_unknown_key", _with(("attributes",), {"perfume": {"inspired": False, "colour_word": "x"}})),
        ("line_unknown_key", _with(("attributes",), {"makeup": {"shade_code": "S1", "tone_word": "x"}})),
    )
    for i, (want, obj) in enumerate(cases):
        assert _refusal(rec, _line(obj)) == want, "parser case %d wants %s" % (i, want)
        assert _parse(rec, _line(_obj())).record is not None, "the line after case %d" % i
    del many["k32"]
    assert _parse(rec, _line(_with(("attributes",), {"widgets": many}))).record is not None, "32 keys"
    assert _parse(rec, _line(_with(("source", "url"), "https://alpha.example.test:443/p/1"))).record is not None
    for shape in ("A", "B"):
        for i, raw in enumerate((b"[1, 2]", b"7", b"null", b'"text"')):
            res = rec.parse_shape_line(raw, 1, NOW, shape, "shape_" + shape.lower(), "r1")
            assert res.record is None and res.refusal == "line_not_object", "shape %s case %d" % (shape, i)


# ---------------------------------------------------------------------------
# k08: the exact edge of 65,536 bytes plus LF (CONTROL, green at base; limit L4)
# ---------------------------------------------------------------------------


def _padded(size):
    """A valid line of exactly size bytes: spaces inside the JSON object, after its first brace."""
    base = _line(_obj())
    assert base.startswith(b"{") and len(base) < size
    raw = b"{" + b" " * (size - len(base)) + base[1:]
    assert len(raw) == size
    return raw


def test_import1_k08_exact_line_edge():
    rec = _mod()
    edge, over = _padded(65536), _padded(65537)
    assert _parse(rec, edge + b"\n").record is not None, "65,536 bytes plus LF is read"
    assert _parse(rec, edge).record is not None, "65,536 bytes without LF is read"
    assert _refusal(rec, over + b"\n") == "line_too_long", "one byte more is line_too_long"
    assert _refusal(rec, over) == "line_too_long"
    good = _line(_with(("source", "listing_id"), "L2"))
    got = list(rec.iter_lines(io.BytesIO(edge + b"\n" + over + b"\n" + good + b"\n")))
    assert [n for n, _ in got] == [1, 2, 3], "line numbers"
    assert got[0][1] == edge + b"\n", "the reader yields the edge line whole"
    assert got[1][1] is None, "the reader drains the line one byte longer"
    assert _parse(rec, got[0][1]).record is not None, "the edge line through the reader is read"
    assert _refusal(rec, got[1][1]) == "line_too_long", "the drained line is line_too_long"
    assert _parse(rec, got[2][1]).record is not None, "the next line is read"
    assert list(rec.iter_lines(io.BytesIO(edge))) == [(1, edge)], "the edge line at the end of the file"


# ---------------------------------------------------------------------------
# r17: the sighting gains the shade text, the option text and the category's shade code
# ---------------------------------------------------------------------------


def _sighting_want(rec, r, shade_code):
    """The sighting as the design writes it: fourteen members in their order, hashed."""
    src, var, off = r.source, r.variant, r.offer
    data = [src.host, rec.canonical_url(src.url), src.listing_id, src.variant_id, var.size_value,
            var.size_unit, r.collection.observed_at, off.amount, off.list_amount, off.currency,
            rec.effective_stock(off), var.shade_text, var.option_text, shade_code]
    assert len(data) == 14
    text = json.dumps(data, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def test_import1_r17_sighting_gains_shade_and_option():
    rec = _mod()
    fields = _attr(rec, "SHADE_CODE_FIELDS")
    assert dict(fields) == {"makeup": "shade_code"}, "SHADE_CODE_FIELDS"

    def record(shade=None, option=None, attributes=None):
        obj = _with(("variant", "shade_text"), shade)
        obj["variant"]["option_text"] = option
        obj["attributes"] = attributes if attributes is not None else {}
        r = _parse(rec, _line(obj)).record
        assert r is not None, "the crafted record parses"
        return r

    makeup = record("Rose 01", "Matte", {"makeup": {"shade_code": "S1"}})
    assert rec.sighting_key(makeup) == _sighting_want(rec, makeup, "S1"), "the fourteen members, makeup"
    plain = record()
    assert rec.sighting_key(plain) == _sighting_want(rec, plain, None), "the fourteen members, all three null"
    differ = (
        (record(shade="Rose 01"), record(shade="Rose 02"), "shade_text"),
        (record(option="Matte"), record(option="Gloss"), "option_text"),
        (record(attributes={"makeup": {"shade_code": "S1"}}),
         record(attributes={"makeup": {"shade_code": "S2"}}), "the makeup shade_code"),
    )
    for a, b, what in differ:
        assert rec.sighting_key(a) != rec.sighting_key(b), "two records that differ only in %s" % what
    same = (
        (record(attributes={"widgets": {"shade_code": "S1"}}),
         record(attributes={"widgets": {"shade_code": "S2"}}), "a shade_code key of an unlisted category"),
        (record(attributes={"perfume": {"concentration_text": "Eau de Parfum"}}),
         record(attributes={"perfume": {"concentration_text": "Eau de Toilette"}}), "a perfume attribute"),
        (record(attributes={"skincare": {"form_text": "cream"}}),
         record(attributes={"skincare": {"form_text": "gel"}}), "a skincare attribute"),
        (record(attributes={"makeup": {"shade_code": "S1", "finish_text": "matte"}}),
         record(attributes={"makeup": {"shade_code": "S1", "finish_text": "gloss"}}),
         "a makeup attribute other than shade_code"),
    )
    for a, b, what in same:
        assert rec.sighting_key(a) == rec.sighting_key(b), "%s does not change the sighting" % what
    widgets = record(attributes={"widgets": {"shade_code": "S1"}})
    assert rec.sighting_key(widgets) == _sighting_want(rec, widgets, None), "the read is gated by the name"
    empty = record(attributes={"makeup": {}})
    assert rec.sighting_key(empty) == _sighting_want(rec, empty, None), "a makeup object without shade_code"


# ---------------------------------------------------------------------------
# r18: one text for a zero score; the digit bound is SCORE_DIGITS_MAX, read by score_text
# ---------------------------------------------------------------------------


def test_import1_r18_score_zero_and_digit_bound(monkeypatch):
    rec = _mod()
    assert _attr(rec, "SCORE_DIGITS_MAX") == 28, "SCORE_DIGITS_MAX"
    zeros = (0, Decimal("0"), Decimal("0.0"), Decimal("-0.0"), Decimal("-0"), Decimal("0E+5"),
             Decimal("-0E-1000"))
    for i, value in enumerate(zeros):
        assert rec.score_text(value) == "0", "a zero has one text, case %d" % i
    for i, text in enumerate(("0", "0.0", "-0.0", "-0", "0e5", "-0e-1000")):
        r = _parse(rec, _score_line(text)).record
        assert r is not None, "a zero score always passes, case %d" % i
        assert rec.canonical_obj(r)["collector"]["score"] == "0", "a zero score's text, case %d" % i
    a = _parse(rec, _score_line("-0.0")).record
    b = _parse(rec, _score_line("0")).record
    assert rec.record_digest(a) == rec.record_digest(b), "minus zero and zero are the same record"
    # digits are counted from the first non-zero digit, trailing zeros included
    d28, d29 = "0.1" + "0" * 27, "0.1" + "0" * 28
    assert len(Decimal(d28).as_tuple().digits) == 28 and len(Decimal(d29).as_tuple().digits) == 29
    assert rec.score_text(Decimal(d28)) == "0.1", "28 digits with trailing zeros pass"
    assert rec.score_text(Decimal(d29)) is None, "29 digits with trailing zeros are refused"
    assert _parse(rec, _score_line(d28)).record is not None
    assert _refusal(rec, _score_line(d29)) == "line_field_type"
    # the minus sign counts in the text's 64 characters
    small = "0." + "0" * 61 + "1"
    assert len(small) == 64 and rec.score_text(Decimal("1e-62")) == small
    assert rec.score_text(Decimal("-1e-62")) is None, "the minus sign counts in the 64 characters"
    # score_text reads the constant
    monkeypatch.setattr(rec, "SCORE_DIGITS_MAX", 3)
    assert rec.score_text(Decimal("1.234")) is None, "score_text reads SCORE_DIGITS_MAX"
    assert rec.score_text(Decimal("1.23")) == "1.23"


# ---------------------------------------------------------------------------
# r34: the parser's own bound on the digits of a whole number (WHOLE_DIGITS_MAX)
# ---------------------------------------------------------------------------


def _whole_line(field, number_text):
    """The base line with one whole-number field of collection written as the given JSON number."""
    raw = json.dumps(_obj())
    old = '"%s": %s' % (field, json.dumps(_obj()["collection"][field]))
    assert raw.count(old) == 1, field
    return raw.replace(old, '"%s": %s' % (field, number_text)).encode("utf-8")


def test_import1_r34_whole_number_digit_bound(monkeypatch):
    rec = _mod()
    whole_max = _attr(rec, "WHOLE_DIGITS_MAX")
    assert whole_max == 4300, "WHOLE_DIGITS_MAX"
    lift = getattr(sys, "set_int_max_str_digits", None)
    saved = sys.get_int_max_str_digits() if lift is not None else None
    if lift is not None:
        lift(0)  # the interpreter's own bound lifted: the parser's bound alone decides
    try:
        for field in ("refusals_before", "first_status"):
            for sign in ("", "-"):
                too_long = _whole_line(field, sign + "1" * (whole_max + 1))
                at_bound = _whole_line(field, sign + "1" * whole_max)
                assert len(too_long) < 65536 and len(at_bound) < 65536, "the built lines stay under the bound"
                assert _refusal(rec, too_long) == "line_not_json", "%s: one digit too many, sign %r" % (field, sign)
                assert _refusal(rec, at_bound) == "line_field_type", "%s: read, then out of range, sign %r" % (
                    field, sign)
        assert _refusal(rec, _score_line("1" * (whole_max + 1))) == "line_not_json", "a score too long to read"
        assert _refusal(rec, _score_line("1" * 30)) == "line_field_type", "a score of 30 digits (its own rule)"
    finally:
        if lift is not None:
            lift(saved)
    monkeypatch.setattr(rec, "WHOLE_DIGITS_MAX", 5)
    assert _refusal(rec, _whole_line("refusals_before", "123456")) == "line_not_json", (
        "the bound is read from WHOLE_DIGITS_MAX")


# ---------------------------------------------------------------------------------------------
# step 2, unit U0b: the refusal line in record version 1 (RED rows r90 and r91)
# ---------------------------------------------------------------------------------------------

REFUSAL_FIELDS = ("collector", "host", "url", "observed_at", "first_status", "method", "client_name", "identity")
# The product line of _obj(): its digest, computed before this unit's change (the product path must not move).
PRODUCT_DIGEST = "d40c6ee39eafd6040948f7baf1a7542e248a025aa0e15b90c8975429a329ca09"


def _refusal_example():
    return {
        "version": 1,
        "refusal": {"collector": {"name": "example-collector", "run_id": "run-1", "tool": "example tool"},
                    "host": HOST, "url": URL, "observed_at": "2026-11-02T05:00:00Z", "first_status": 403,
                    "method": "open_page", "client_name": "ExampleReader/1.0", "identity": "named"},
    }


def _canonical_refusal(obj):
    """The canonical bytes as the design writes them: every field, absent as null, sorted keys."""
    inner = obj["refusal"]
    collector = inner.get("collector") or {}
    body = {f: inner.get(f) for f in REFUSAL_FIELDS if f != "collector"}
    body["collector"] = {k: collector.get(k) for k in ("name", "run_id", "tool")}
    return json.dumps({"version": obj["version"], "refusal": body}, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode("utf-8")


def test_import1_r90_refusal_line():
    rec = _mod()
    assert _attr(rec, "REFUSAL_KEY") == "refusal", "REFUSAL_KEY"
    assert tuple(_attr(rec, "REFUSAL_TOP_KEYS")) == ("version", "refusal"), "REFUSAL_TOP_KEYS"
    assert tuple(_attr(rec, "REFUSAL_FIELDS")) == REFUSAL_FIELDS, "REFUSAL_FIELDS"
    assert tuple(_attr(rec, "REFUSAL_COLLECTOR_FIELDS")) == ("name", "run_id", "tool"), "REFUSAL_COLLECTOR_FIELDS"
    required = ("host", "url", "observed_at", "first_status")
    assert tuple(_attr(rec, "REFUSAL_REQUIRED")) == required, "REFUSAL_REQUIRED"
    canonical = _attr(rec, "canonical_refusal_bytes")
    digest = _attr(rec, "refusal_digest")
    _attr(rec, "RefusalLine")
    res = _parse(rec, _line(_refusal_example()))
    assert res.record is None and res.refusal is None, "a refusal line is no record and no refusal word"
    line = res.refusal_line
    assert line is not None, "the example parses to a refusal line"
    assert (line.version, line.host, line.url, line.observed_at, line.first_status) == (
        1, HOST, URL, "2026-11-02T05:00:00Z", 403), "the refusal line's fields"
    assert (line.method, line.client_name, line.identity) == ("open_page", "ExampleReader/1.0", "named")
    assert (line.collector.name, line.collector.run_id, line.collector.tool, line.collector.score) == (
        "example-collector", "run-1", "example tool", None), "the collector, with no score"
    assert canonical(line) == _canonical_refusal(_refusal_example()), "the canonical bytes"
    assert digest(line) == hashlib.sha256(_canonical_refusal(_refusal_example())).hexdigest(), "the digest"
    # key order and null against absent keep the canonical bytes
    short = _refusal_example()
    for field in ("method", "client_name", "identity", "collector"):
        short["refusal"].pop(field)
    nulls = {"refusal": dict(reversed(list(_refusal_example()["refusal"].items()))), "version": 1}
    for field in ("method", "client_name", "identity"):
        nulls["refusal"][field] = None
    nulls["refusal"].pop("collector")  # null it is refused (below); absent it has no name
    a = _parse(rec, _line(short)).refusal_line
    b = _parse(rec, _line(nulls)).refusal_line
    assert a is not None and b is not None, "a short refusal line parses"
    assert canonical(a) == canonical(b) == _canonical_refusal(short), "absent and null are the same line"
    assert b"\"collector\":{\"name\":null,\"run_id\":null,\"tool\":null}" in canonical(a), "an absent collector"
    refused = (
        (_with(("product",), {"title_text": "Slate Meadow"}, _refusal_example()), "line_unknown_key"),
        (_with(("refusal", "price"), "1.000", _refusal_example()), "line_unknown_key"),
        (_with(("refusal", "first_status"), _DROP, _refusal_example()), "line_required"),
        (_with(("refusal", "first_status"), 200, _refusal_example()), "line_field_type"),
        (_with(("refusal", "first_status"), 404, _refusal_example()), "line_field_type"),
        (_with(("refusal", "url"), "https://beta.example.test/p/1", _refusal_example()), "line_url_host"),
        (_with(("refusal", "observed_at"), "2026-11-03T06:00:00Z", _refusal_example()), "line_future"),
        (_with(("version",), 2, _refusal_example()), "line_version"),
        (_with(("refusal", "collector"), None, _refusal_example()), "line_section_type"),
        # the field rules of a product line hold for a refusal line's fields too
        (_with(("refusal", "collector", "name"), "c" * 65, _refusal_example()), "line_field_type"),
        (_with(("refusal", "collector", "run_id"), 7, _refusal_example()), "line_field_type"),
        (_with(("refusal", "method"), "by_hand", _refusal_example()), "line_field_type"),
        (_with(("refusal", "identity"), "hidden", _refusal_example()), "line_field_type"),
        (_with(("refusal", "host"), "alpha example.test", _refusal_example()), "line_field_type"),
        (_with(("refusal", "client_name"), "c" * 257, _refusal_example()), "line_field_type"),
        (_with(("refusal",), "a refusal", _refusal_example()), "line_section_type"),
        (_with(("refusal", "collector"), "example-collector", _refusal_example()), "line_section_type"),
        (_with(("version",), _DROP, _refusal_example()), "line_required"),
        (_with(("version",), "1", _refusal_example()), "line_field_type"),
    )
    for i, (obj, word) in enumerate(refused):
        got = _parse(rec, _line(obj))
        assert got.refusal_line is None and got.record is None, "refused refusal line %d" % i
        assert got.refusal == word, "refused refusal line %d: %s" % (i, got.refusal)
    below = _with(("refusal", "url"), "https://m.%s/p/1" % HOST, _refusal_example())
    taken = _parse(rec, _line(below)).refusal_line
    assert taken is not None and (taken.host, taken.url) == (HOST, below["refusal"]["url"]), (
        "a url on a subdomain of the refusal's host is taken")
    shaped = rec.parse_shape_line(_line(_refusal_example()), 1, NOW, "A", "shape_a", "dry_run")
    assert getattr(shaped, "refusal_line", None) is None, "a shape line never yields a refusal line"
    product = _parse(rec, _line(_obj())).record
    assert product is not None and rec.record_digest(product) == PRODUCT_DIGEST, "a product line's digest stays"


def test_import1_r91_old_reader_fails_closed():
    rec = _mod()
    key = _attr(rec, "REFUSAL_KEY")
    assert key not in rec.TOP_KEYS, "the refusal key is no top key of a product line"
    assert rec._first_refusal(_refusal_example(), NOW) == "line_unknown_key", "the product path refuses it"
    assert _parse(rec, _line(_refusal_example())).refusal_line is not None, "the line path takes it"
    both = _obj()
    both[key] = _refusal_example()["refusal"]
    got = _parse(rec, _line(both))
    assert (got.record, got.refusal_line, got.refusal) == (None, None, "line_unknown_key"), "a product line with it"
