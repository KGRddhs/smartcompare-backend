"""IMPORT-1 step 4: the public page of record version 1 (docs/import/RECORD_V1.md) and its JSON
Schema file (docs/import/record_v1.schema.json), pinned to step 1's parser and judge.

RED rows: r80 (the field table), r81 (the word lists and the identity words), r82 (the refusal
words, the states, the reasons and the judged part's rule sentences), r83 (the numbers), r84 (the
example and the bad lines), r85 (the schema's structure), r86 (the schema's enums, bounds and
patterns, by behaviour), r87 (the two files' hygiene and public text), r88 (what each part says the
parser does). CONTROL: k03 (no deploy watch list names a new file).

Each RED row opens the page or the schema FIRST through ``_page_bytes()`` / ``_schema_bytes()``
(an assertion that the file exists), so at base every RED row fails on that AssertionError inside
its body. The parser and the judge are reached through ``_mod()`` (find_spec and an assertion),
never imported at module top; nothing is opened at module top.

Every host is invented under example.test; brand and title words are step 1's invented fixtures.
No row opens a socket, reads a setting or writes a file. Hygiene: pure ASCII, LF.
"""
from __future__ import annotations

import ast
import fnmatch
import importlib
import importlib.util
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
PAGE_REL = "docs/import/RECORD_V1.md"
SCHEMA_REL = "docs/import/record_v1.schema.json"
NEW_FILES = (PAGE_REL, SCHEMA_REL)
REC = "scripts.kb_import_record"
JUDGE = "scripts.kb_import_judge"
NOW = datetime(2026, 11, 2, 6, 0, tzinfo=timezone.utc)
HOST = "alpha.example.test"
URL = "https://alpha.example.test/p/slate-meadow"
DRAFT = "https://json-schema.org/draft/2020-12/schema"
SCHEMA_ID = "urn:import-record:v1"
EXAMPLE_OBSERVED = "2026-11-02T05:00:00Z"

HEADINGS = (
    "## What a record is", "## The file", "## The fields", "## The word lists", "## The formats",
    "## The attributes", "## When a line is refused", "## Stock", "## How a record is judged",
    "## Same record, same sighting", "## An example",
)
FIELDS_HEADER = ("section", "field", "type", "required", "rule")
LISTS_HEADER = ("list", "words")
FORMATS_HEADER = ("format", "rule", "longest")
BAD_HEADER = ("change", "refusal")
PAGE_TYPES = ("text", "word", "decimal", "integer", "boolean", "time", "url", "host", "object", "number")

IDENTITY_SENTENCES = (
    "named: the client string names the tool.",
    "plain_browser: a real browser engine that sends its own unaltered client string, with nothing "
    "added to look like a person.",
    "disguised: anything changed or added to hide what the tool is (a borrowed or rotated client "
    "string, stealth patches, a proxy or a change of address to pass a limit, a solved or bypassed "
    "check, a person's cookies).",
    "A script that sends a browser's client string is disguised.",
    "A record whose identity is plain_browser with a method other than open_page is refused as "
    "disguised: feeds, sitemaps and exports are read with a named client.",
)

# (page list name, the parser's tuple), in the page's order.
LISTS = (
    ("method", "METHODS"), ("identity", "IDENTITIES"), ("robots", "ROBOTS_WORDS"),
    ("terms", "TERMS_WORDS"), ("size_unit", "SIZE_UNITS"), ("pack_kind", "PACK_KINDS"),
    ("price_kind", "PRICE_KINDS"), ("seen_in", "SEEN_IN"), ("stock", "STOCK_WORDS"),
)
WORD_FIELDS = {
    ("collection", "method"): "METHODS", ("collection", "identity"): "IDENTITIES",
    ("collection", "robots"): "ROBOTS_WORDS", ("permission", "terms"): "TERMS_WORDS",
    ("variant", "size_unit"): "SIZE_UNITS", ("variant", "pack_kind"): "PACK_KINDS",
    ("offer", "price_kind"): "PRICE_KINDS", ("offer", "price_seen_in"): "SEEN_IN",
    ("offer", "stock"): "STOCK_WORDS", ("offer", "stock_seen_in"): "SEEN_IN",
}
# The page's `type` of every field that is not a plain text or a word.
PAGE_TYPE = {
    ("(top)", "version"): "integer", ("collector", "score"): "number", ("source", "host"): "host",
    ("source", "url"): "url", ("collection", "first_status"): "integer",
    ("collection", "refusals_before"): "integer", ("collection", "observed_at"): "time",
    ("collection", "evidence"): "object", ("permission", "terms_url"): "url",
    ("permission", "terms_read_at"): "time", ("variant", "size_value"): "decimal",
    ("offer", "amount"): "decimal", ("offer", "list_amount"): "decimal",
}
# The schema's JSON types of the fields that are not strings (null is added where not required).
JSON_BASE = {
    ("collector", "score"): ["number"], ("collection", "first_status"): ["integer", "string"],
    ("collection", "refusals_before"): ["integer"], ("collection", "evidence"): ["object"],
}
# The string format of every string field that is not a word (r86 walks all of them).
KIND = {
    ("collector", "name"): "name", ("collector", "run_id"): "run_id", ("collector", "tool"): "text",
    ("source", "host"): "host", ("source", "url"): "url", ("source", "market"): "market",
    ("source", "listing_id"): "text", ("source", "variant_id"): "text",
    ("collection", "client_name"): "text", ("collection", "observed_at"): "time",
    ("permission", "terms_url"): "url", ("permission", "terms_read_at"): "time",
    ("product", "category_text"): "text", ("product", "title_text"): "text",
    ("product", "brand_text"): "text", ("product", "manufacturer_text"): "text",
    ("identifiers", "gtin"): "gtin", ("identifiers", "mpn"): "text", ("identifiers", "sku"): "text",
    ("variant", "size_value"): "decimal", ("variant", "shade_text"): "text",
    ("variant", "option_text"): "text", ("offer", "amount"): "decimal",
    ("offer", "list_amount"): "decimal", ("offer", "currency"): "currency",
}
CATEGORY_KIND = {
    "concentration_text": "text", "gender_text": "text", "shade_code": "text", "finish_text": "text",
    "form_text": "text", "skin_type_text": "text", "spf": "decimal",
}
OTHER_CATEGORY = "home_scent"

SAMPLES = {
    "text": (["x", " padded ", "Testhouse & Sons", "tab\tinside", "caf\u00e9"],
             ["", " ", "\t\n", "\u00a0", "a\x00b"]),
    "name": (["side-b_1.0", "A"], ["a b", "a/b", " ", "a\u00e9", ""]),
    "run_id": (["run:2026-11-02.1", "r"], ["run 1", "run/1", " ", ""]),
    "decimal": (["0", "12.5", "12345678901.123456", "007"],
                ["-1", "1e3", "1.", ".5", "1.1234567", "123456789012", "+1", " 1", ""]),
    "time": (["2026-11-01T05:00:00Z", "2026-11-01T05:00:00.5Z", "2026-11-01T05:00:00.123456Z"],
             ["2026-11-01 05:00:00Z", "2026-11-01T05:00:00", "2026-11-01T05:00:00+00:00",
              "2026-11-01T05:00:00.Z", "2026-11-01T05:00:00.1234567Z", "2026-11-01t05:00:00z", ""]),
    "market": (["XX", "XXX"], ["X", "XXXX", "xx", "X1", ""]),
    "currency": (["XTS"], ["XT", "XTSS", "xts", "X1S", ""]),
    "host": (["alpha.example.test", "a-1.example.test"],
             ["example", "Alpha.example.test", "-a.example.test", "a-.example.test",
              "a..example.test", "alpha.example.test.", "a_b.example.test", ""]),
    "url": (["https://alpha.example.test/p/1?x=1", "http://alpha.example.test", "HTTPS://alpha.example.test/"],
            ["ftp://alpha.example.test/", "https://alpha.example.test/a b", "alpha.example.test/p",
             "https://alpha.example.test/\tp", ""]),
    "gtin": (["12345678", "123456789012", "1234567890123", "12345678901234"],
             ["1234567", "123456789", "1234567890", "12345678901", "123456789012345", "1234567a", ""]),
    "hex64": (["a" * 64, "0123456789abcdef" * 4], ["A" * 64, "a" * 63, "g" * 64, ""]),
    "category": (["perfume", OTHER_CATEGORY, "a", "a" * 32], ["Perfume", "1a", "home-scent", "_a", "a" * 33]),
    "okey": (["k", "k_2", "k" * 64], ["K", "2k", "k-2", "_k", "", "k" * 65]),
}

# The bad lines the example table may describe: change (its exact words) -> (refusal, builder).
_DROP = object()


def _dump(obj):
    return json.dumps(obj, separators=(",", ":")).encode("utf-8")


def _set(path, value):
    def build(line):
        obj = json.loads(line)
        node = obj
        for part in path[:-1]:
            node = node[part]
        if value is _DROP:
            node.pop(path[-1], None)
        else:
            node[path[-1]] = value
        return _dump(obj)
    return build


def _twice(line):
    obj = json.loads(line)
    first = next(iter(obj))
    text = _dump(obj).decode("utf-8")
    head = "{" + json.dumps(first) + ":" + json.dumps(obj[first], separators=(",", ":")) + ","
    return (head + text[1:]).encode("utf-8")


BAD_CHANGES = {
    "the line cut off before its end": ("line_not_json", lambda line: line.encode("utf-8")[:-1]),
    "a byte that is not UTF-8 added at its end": ("line_not_utf8", lambda line: line.encode("utf-8") + b"\xff"),
    "a line longer than 65,536 bytes": ("line_too_long", lambda line: line.encode("utf-8") + b" " * 65537),
    "a key written twice in one object": ("line_not_json", _twice),
    "the line written as a JSON list": ("line_not_object", lambda line: ("[" + line + "]").encode("utf-8")),
    "version 2 in place of 1": ("line_version", _set(("version",), 2)),
    "a key the record does not know added to source": ("line_unknown_key", _set(("source", "shelf_note"), "x")),
    "offer written as a list": ("line_section_type", _set(("offer",), [])),
    "offer.amount left out": ("line_required", _set(("offer", "amount"), _DROP)),
    "offer.amount written as a JSON number": ("line_field_type", _set(("offer", "amount"), 25)),
    "source.url on another host": ("line_url_host", _set(("source", "url"), "https://beta.example.test/p/1")),
    "observed_at a day after the time of reading": (
        "line_future", _set(("collection", "observed_at"), "2026-11-03T06:00:00Z")),
}

# r87: every dotted token of either file; one that is not under example.test, a record path,
# a number or a file name is refused (a host of any suffix, an abbreviation written with dots).
DOTTED_RE = re.compile(r"(?<![A-Za-z0-9_.-])[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)+")
NUMBER_RE = re.compile(r"[0-9]+(?:\.[0-9]+)+")
FILE_NAMES = ("record_v1.schema.json", "RECORD_V1.md", "page-1.html")
URL_RE = re.compile(r"[a-z][a-z0-9+.-]*://[^\s)\"'<>`]*", re.IGNORECASE)
ENV_RE = re.compile(r"""(?:getenv|environ\.get|environ\[)\(?\s*["']([A-Z][A-Z0-9]*_[A-Z0-9_]+)["']""")
COMMENT_WORDS = ("byte", "repeated key", "refusal", "source.url", "future", "score", "line", "order")
SCHEMA_TOP = ("$schema", "$id", "title", "description", "$comment", "type", "required",
              "additionalProperties", "properties")
SHAPE_FUNCTIONS = ("adapt_shape", "_shape_evidence")

# r82: the judged part's rule sentences (the statuses of the first from the judge's REFUSAL_STATUSES).
JUDGED_RULE = ("A record collected past a refusal (a first status of %s, a check page, or a refusal "
               "before) or by a disguised tool is refused whoever sends it.")
JUDGED_SENTENCES = (
    "A record without its method, client name, identity, robots word, first status, refusals count "
    "and evidence is held.",
    "Our own reading of a shop's terms and robots file decides.",
    "A collector's refusing word refuses too.",
)

# r88: what each part says the parser does (white space collapsed), and one phrase of the page.
PART_PHRASES = {
    "## What a record is": ("one JSON object on one line", "one size or shade of one product",
                            "seen once in one shop"),
    "## The file": ("without a byte order mark", "a blank line is skipped and counted",
                    "read through gzip"),
    "## The attributes": ("today only perfume records can be accepted",),
    "## When a line is refused": ("the first test that fails names the line",
                                  "a refused line never stops the next one"),
    "## Stock": ("is never in stock",),
    "## How a record is judged": ("the first reason that fires names the record",),
    "## Same record, same sighting": ("key order, white space and null against absent do not matter",
                                      "whoever sent it"),
}
PAGE_PHRASE = "described elsewhere"

# r86: first_status, refusals_before and the score's bounds by behaviour against a model of the schema's node.
STATUS_SAMPLES = (
    ("collection", "first_status", (99, 100, 599, 600, "check_page", "check", True)),
    ("collection", "refusals_before", (-1, 0, 100000, 100001, False)),
    ("collector", "score", (1000000, 1000001, -1000000, -1000001, True)),
)


# ---------------------------------------------------------------------------
# helpers (nothing is opened or imported at module top)
# ---------------------------------------------------------------------------


def _page_bytes():
    path = ROOT / PAGE_REL
    assert path.is_file(), "docs/import/RECORD_V1.md does not exist (IMPORT-1 step 4 not built)"
    return path.read_bytes()


def _schema_bytes():
    path = ROOT / SCHEMA_REL
    assert path.is_file(), "docs/import/record_v1.schema.json does not exist (IMPORT-1 step 4 not built)"
    return path.read_bytes()


def _page():
    return _page_bytes().decode("utf-8")


def _schema():
    return json.loads(_schema_bytes().decode("utf-8"))


def _present(name):
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def _mod(name):
    assert _present(name), "%s does not exist (IMPORT-1 step 1 not merged)" % name
    return importlib.import_module(name)


def _lines(text):
    return [line.rstrip("\r") for line in text.split("\n")]


def _part(text, heading):
    lines = _lines(text)
    assert heading in lines, "page part missing: %s" % heading
    out = []
    for line in lines[lines.index(heading) + 1:]:
        if line.startswith("## "):
            break
        out.append(line)
    return out


def _flat(lines):
    return " ".join(" ".join(lines).split())


def _bare(cell):
    return cell.strip().strip("`")


def _row_cells(line):
    s = line.strip()
    if not (s.startswith("|") and s.endswith("|") and len(s) > 1):
        return None
    return tuple(c.strip() for c in s[1:-1].split("|"))


def _table(lines, header):
    at = [i for i, line in enumerate(lines) if _row_cells(line) == header]
    assert len(at) == 1, "want one table with header %s, found %d" % (" | ".join(header), len(at))
    i = at[0]
    sep = _row_cells(lines[i + 1]) if i + 1 < len(lines) else None
    assert sep is not None and all(re.fullmatch(r":?-{3,}:?", c) for c in sep), "table separator missing"
    rows = []
    for line in lines[i + 2:]:
        cells = _row_cells(line)
        if cells is None:
            break
        assert len(cells) == len(header), "a table row has %d cells, want %d" % (len(cells), len(header))
        rows.append(cells)
    return rows


def _bullets(lines):
    out = []
    for line in lines:
        m = re.match(r"- `([a-z0-9_]+)`", line)
        if m:
            out.append(m.group(1))
    return out


def _n(number):
    return "{:,}".format(number)


def _example_line(page):
    lines = _part(page, "## An example")
    assert page.count("```json") == 1, "want exactly one fenced json block on the page"
    assert "```json" in lines, "the fenced json block is not in the example part"
    i = lines.index("```json")
    assert "```" in lines[i + 1:], "the fenced json block is not closed"
    j = lines.index("```", i + 1)
    body = lines[i + 1:j]
    assert len(body) == 1, "the example block must hold one line, holds %d" % len(body)
    return body[0]


def _parse(rec, raw):
    return rec.parse_line(raw, 1, NOW)


def _base():
    """One full version-1 record of the step 1 fixtures' kind (invented words only)."""
    return {
        "version": 1,
        "collector": {"name": "col_one", "run_id": "run-1", "tool": "tool one", "score": None},
        "source": {"host": HOST, "url": URL, "market": "XX", "listing_id": "L1", "variant_id": "V1"},
        "collection": {
            "method": "open_page", "client_name": "TestReader/1.0", "identity": "named",
            "robots": "allow", "first_status": 200, "refusals_before": 0,
            "observed_at": EXAMPLE_OBSERVED,
            "evidence": {"file": "page-1.html", "sha256": "a" * 64},
        },
        "permission": {"terms": "allowed", "terms_url": None, "terms_read_at": None},
        "product": {"category_text": "Perfume", "title_text": "Slate Meadow Eau de Parfum 100ml",
                    "brand_text": "Testhouse Alpha", "manufacturer_text": None},
        "identifiers": {"gtin": None, "mpn": None, "sku": None},
        "variant": {"size_value": "100", "size_unit": "ml", "pack_kind": "retail",
                    "shade_text": None, "option_text": None},
        "attributes": {},
        "offer": {"amount": "25.500", "list_amount": None, "currency": "XTS", "price_kind": "shelf",
                  "price_seen_in": "both", "stock": "in_stock", "stock_seen_in": "visible"},
    }


def _gen(kind, n):
    """A valid text of exactly n characters of the format, or None when none exists."""
    if kind in ("text", "name", "run_id", "category", "hex64"):
        return "a" * n
    if kind == "okey":
        return "k" * n
    if kind in ("market", "currency"):
        return "X" * n
    if kind == "gtin":
        return "1" * n
    if kind == "decimal":
        if n <= 11:
            return "1" * n
        frac = min(6, n - 2)
        whole = n - 1 - frac
        return "1" * whole + "." + "1" * frac if 1 <= whole <= 11 else None
    if kind == "time":
        base = "2026-11-01T05:00:00"
        if n == 20:
            return base + "Z"
        return base + "." + "1" * (n - 21) + "Z" if n >= 22 else None
    if kind == "host":
        return "a" * (n - 13) + ".example.test" if n >= 14 else None
    if kind == "url":
        head = "https://alpha.example.test/"
        return head + "p" * (n - len(head)) if n >= len(head) else None
    raise AssertionError("no generator for %s" % kind)


def _one_more(kind, n):
    """The valid text of n characters with one character more (n + 1 characters)."""
    value = _gen(kind, n)
    if kind == "time":
        return value[:-1] + "1Z"
    if kind in ("decimal", "gtin"):
        return value + "1"
    if kind in ("host", "url", "text", "name", "run_id", "category", "hex64"):
        return value + "a"
    if kind == "okey":
        return value + "k"
    return value + "X"


class _Slot:
    """One string-valued place of the record: its format, its schema node and how to fill it.

    ``max`` is the schema's maxLength (None where the schema states the bound in the pattern
    only: the category name); ``bound`` is the length the row tests at.
    """

    def __init__(self, label, kind, node, put, bound=None, pattern=None):
        self.label = label
        self.kind = kind
        self.put = put
        self.max = node.get("maxLength")
        self.bound = self.max if bound is None else bound
        self.pattern = node.get("pattern") if pattern is None else pattern

    def schema_says(self, value):
        assert isinstance(self.pattern, str) and self.pattern.startswith("^") and self.pattern.endswith("$"), \
            "%s: the schema's pattern is missing or not anchored" % self.label
        return (self.max is None or len(value) <= self.max) and re.fullmatch(self.pattern, value) is not None

    def parser_says(self, rec, value):
        res = _parse(rec, _dump(self.put(value)))
        if res.record is not None:
            return True
        assert res.refusal == "line_field_type", \
            "%s: a text of %d characters gave %s" % (self.label, len(value), res.refusal)
        return False


def _field_put(section, field):
    def put(value):
        obj = _base()
        obj[section][field] = value
        if (section, field) == ("source", "host"):
            obj["source"]["url"] = "https://%s/p" % value
        return obj
    return put


def _evidence_put(key):
    def put(value):
        obj = _base()
        obj["collection"]["evidence"][key] = value
        return obj
    return put


def _category_put(category, field):
    def put(value):
        obj = _base()
        obj["attributes"] = {category: {field: value}}
        return obj
    return put


def _name_put(value):
    obj = _base()
    obj["attributes"] = {value: {}}
    return obj


def _okey_put(value):
    obj = _base()
    obj["attributes"] = {OTHER_CATEGORY: {value: None}}
    return obj


def _ovalue_put(value):
    obj = _base()
    obj["attributes"] = {OTHER_CATEGORY: {"note": value}}
    return obj


def _slots(rec, schema):
    props = schema["properties"]
    slots = []
    for section, fields in rec.SECTION_FIELDS.items():
        for field in fields:
            if (section, field) in KIND:
                node = props[section]["properties"][field]
                slots.append(_Slot("%s.%s" % (section, field), KIND[(section, field)], node,
                                   _field_put(section, field)))
    evidence = props["collection"]["properties"]["evidence"]["properties"]
    slots.append(_Slot("evidence.file", "text", evidence["file"], _evidence_put("file")))
    slots.append(_Slot("evidence.sha256", "hex64", evidence["sha256"], _evidence_put("sha256")))
    attributes = props["attributes"]
    for category, fields in rec.CATEGORY_FIELDS.items():
        for field in fields:
            if field in CATEGORY_KIND:
                node = attributes["properties"][category]["properties"][field]
                slots.append(_Slot("attributes.%s.%s" % (category, field), CATEGORY_KIND[field], node,
                                   _category_put(category, field)))
    patterns = attributes["patternProperties"]
    assert len(patterns) == 1, "attributes: want one patternProperties key"
    name_pattern, other = next(iter(patterns.items()))
    slots.append(_Slot("attributes (category name)", "category", {}, _name_put,
                       bound=rec.CATEGORY_NAME_MAX, pattern=name_pattern))
    slots.append(_Slot("attributes (other key)", "okey", other["propertyNames"], _okey_put))
    slots.append(_Slot("attributes (other value)", "text", other["additionalProperties"], _ovalue_put))
    return slots


def _json_type(rec, section, field):
    base = JSON_BASE.get((section, field), ["string"])
    if (section, field) in rec.REQUIRED:
        return base[0] if len(base) == 1 else base
    return base + ["null"]


def _node_takes(node, value):
    """A stdlib model of the schema's node for first_status, refusals_before or the score: a JSON true or
    false is refused (no boolean type); an integer passes from minimum to maximum (they bind
    numbers only); a string passes on re.fullmatch of the pattern (it binds strings only)."""
    assert set(node) <= {"type", "minimum", "maximum", "pattern"}, "the node holds a key the model does not know"
    anchored = node.get("pattern")
    assert anchored is None or (anchored.startswith("^") and anchored.endswith("$")), "the pattern is not anchored"
    types = node.get("type")
    types = [types] if isinstance(types, str) else list(types or [])
    if isinstance(value, bool):
        return "boolean" in types
    if isinstance(value, int):
        if "integer" not in types and "number" not in types:
            return False
        return node.get("minimum", value) <= value <= node.get("maximum", value)
    if isinstance(value, str):
        pattern = node.get("pattern")
        return "string" in types and (pattern is None or re.fullmatch(pattern, value) is not None)
    return value is None and "null" in types


def _parser_takes(rec, section, field, value):
    res = _parse(rec, _dump(_field_put(section, field)(value)))
    if res.record is not None:
        return True
    assert res.refusal == "line_field_type", "%s.%s: a sample gave %s" % (section, field, res.refusal)
    return False


def _vocabulary(rec, judge):
    """The record's own vocabulary: field names and the words the page must hold."""
    vocabulary = set(rec.TOP_KEYS) | set(rec.EVIDENCE_KEYS) | set(rec.LINE_REFUSALS)
    vocabulary |= set(judge.STATES) | set(judge.REASONS) | set(rec.CATEGORY_FIELDS) | {rec.STATUS_WORD}
    for fields in list(rec.SECTION_FIELDS.values()) + list(rec.CATEGORY_FIELDS.values()):
        vocabulary |= set(fields)
    for name, const in LISTS:
        vocabulary |= set(getattr(rec, const)) | {name}
    return vocabulary


def _shape_words(rec, judge):
    """The words of the first input: every string constant passed to a ``.get(`` call inside the
    parser's adapt_shape and _shape_evidence (read from its source by ast), less the vocabulary."""
    tree = ast.parse(Path(rec.__file__).read_text(encoding="utf-8"))
    found = set()
    words = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name in SHAPE_FUNCTIONS:
            found.add(node.name)
            for call in ast.walk(node):
                if (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
                        and call.func.attr == "get"):
                    for arg in call.args:
                        if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                            words.add(arg.value)
    assert found == set(SHAPE_FUNCTIONS), "the parser's shape functions: found %d of 2" % len(found)
    return sorted(words - _vocabulary(rec, judge))


def _dotted_paths(rec):
    """The record paths a dotted token may be: section.field, evidence.key,
    collection.evidence.key, category.field and attributes.category.field."""
    paths = {"%s.%s" % (s, f) for s, fields in rec.SECTION_FIELDS.items() for f in fields}
    paths |= {"evidence.%s" % k for k in rec.EVIDENCE_KEYS}
    paths |= {"collection.evidence.%s" % k for k in rec.EVIDENCE_KEYS}
    for category, fields in rec.CATEGORY_FIELDS.items():
        paths |= {"%s.%s" % (category, f) for f in fields}
        paths |= {"attributes.%s.%s" % (category, f) for f in fields}
    return paths


def _disk_bytes(data):
    """The file's bytes as the repository holds them: a Windows checkout may write CRLF line ends,
    which are folded back here; elsewhere the bytes are returned unchanged."""
    return data.replace(b"\r\n", b"\n") if os.name == "nt" else data


def _dotted_ok(token, paths):
    low = token.lower()
    if low == "example.test" or low.endswith(".example.test"):
        return True
    if token in paths or NUMBER_RE.fullmatch(token):
        return True
    return token in FILE_NAMES


def _house_names(rec, judge):
    """Names of the house's own modules and switches, as the checkout holds them, less the
    record's own vocabulary (field names and words the page must hold)."""
    names = set()
    for folder in ("scripts", "app"):
        base = ROOT / folder
        if not base.is_dir():
            continue
        for path in base.rglob("*.py"):
            if "__pycache__" in path.parts:
                continue
            if "_" in path.stem.strip("_"):
                names.add(path.stem)
            names.update(ENV_RE.findall(path.read_text(encoding="utf-8", errors="replace")))
    return sorted(names - _vocabulary(rec, judge))


def _watch_hits(pattern, target):
    pattern = pattern.lstrip("/")
    if fnmatch.fnmatchcase(target, pattern) or fnmatch.fnmatchcase(target, pattern.replace("**/", "")):
        return True
    if pattern.endswith("/**") and target.startswith(pattern[:-2]):
        return True
    return pattern.endswith("/") and target.startswith(pattern)


# ---------------------------------------------------------------------------
# RED rows
# ---------------------------------------------------------------------------


def test_import1_r80_field_table_equals_parser():
    """The page's parts in order; its field table is SECTION_FIELDS in order after `version`;
    `required` is yes exactly for REQUIRED and version; the types as the parser checks them."""
    page = _page()
    heads = [line for line in _lines(page) if line.startswith("## ")]
    assert tuple(heads) == HEADINGS, heads
    rec = _mod(REC)
    part = _part(page, "## The fields")
    rows = _table(part, FIELDS_HEADER)
    want = [("(top)", "version")] + [(s, f) for s, fields in rec.SECTION_FIELDS.items() for f in fields]
    got = [(_bare(r[0]), _bare(r[1])) for r in rows]
    assert got == want, [g for g, w in zip(got, want) if g != w][:3] or (len(got), len(want))
    required = {("(top)", "version")} | set(rec.REQUIRED)
    for row in rows:
        key = (_bare(row[0]), _bare(row[1]))
        assert row[3] == ("yes" if key in required else "no"), ("required", key, row[3])
        assert row[2] in PAGE_TYPES, ("type", key, row[2])
        want_type = "word" if key in WORD_FIELDS else PAGE_TYPE.get(key, "text")
        assert row[2] == want_type, ("type", key, row[2], want_type)
        assert row[4].strip(), ("rule is blank", key)
        if key == ("collection", "first_status"):
            assert "check_page" in row[4], "first_status: the rule names the word check_page"
    flat = _flat(part)
    for phrase in ("sha256", "padding counts", "must not be blank"):
        assert phrase in flat, "the fields part lacks: %s" % phrase


def test_import1_r81_word_lists_and_identity_words():
    """The word lists equal the parser's tuples word for word, in order; the identity words and
    the plain_browser rule are the relay's sentences exactly; the stock part names its words."""
    page = _page()
    rec = _mod(REC)
    part = _part(page, "## The word lists")
    rows = _table(part, LISTS_HEADER)
    want = [(name, ", ".join("`%s`" % w for w in getattr(rec, const))) for name, const in LISTS]
    got = [(_bare(r[0]), r[1]) for r in rows]
    assert got == want, [g for g, w in zip(got, want) if g != w][:2] or (len(got), len(want))
    flat = _flat(part)
    for sentence in IDENTITY_SENTENCES:
        assert sentence in flat, "identity words: missing %r" % sentence[:40]
    stock = _flat(_part(page, "## Stock"))
    for word in ("in_stock", "stock_seen_in", "unknown", "out_of_stock", "preorder"):
        assert word in stock, "stock part lacks %s" % word


def test_import1_r82_refusals_states_reasons_in_order():
    """The refusal words are LINE_REFUSALS in order; the judged part lists STATES then REASONS in
    order; it names the refusal statuses of the judge's test 1 and holds the four rule sentences."""
    page = _page()
    rec = _mod(REC)
    judge = _mod(JUDGE)
    refused = _bullets(_part(page, "## When a line is refused"))
    assert refused == list(rec.LINE_REFUSALS), refused
    judged_part = _part(page, "## How a record is judged")
    judged = _bullets(judged_part)
    assert judged == list(judge.STATES) + list(judge.REASONS), judged
    statuses = ", ".join(str(s) for s in judge.REFUSAL_STATUSES if isinstance(s, int))
    flat = _flat(judged_part)
    assert statuses in flat, "the judged part lacks the refusal statuses"
    assert JUDGED_RULE % statuses in flat, "the judged part lacks the refusal rule"
    for i, sentence in enumerate(JUDGED_SENTENCES):
        assert sentence in flat, "the judged part lacks its rule sentence %d" % (i + 2)


def test_import1_r83_numbers_equal_parser_constants():
    """The file part's numbers, the formats table's `longest` and the attributes' bounds equal
    the parser's constants, read by exact phrases."""
    page = _page()
    rec = _mod(REC)
    assert rec.DEFAULT_PLAIN_BYTES % (1 << 20) == 0 and rec.MAX_PLAIN_BYTES % (1 << 30) == 0
    file_part = _flat(_part(page, "## The file"))
    phrases = (
        "at most %s bytes" % _n(rec.MAX_LINE_BYTES),
        "at most %s with its line end" % _n(rec.MAX_LINE_BYTES + 1),
        "at most %s lines" % _n(rec.MAX_LINES),
        "at most %d MiB" % (rec.DEFAULT_PLAIN_BYTES >> 20),
        "at most %d GiB" % (rec.MAX_PLAIN_BYTES >> 30),
        "line_not_json", "NaN", "Infinity", ".gz",
    )
    for phrase in phrases:
        assert phrase in file_part, "the file part lacks %r" % phrase
    longest = {
        "decimal": rec.DECIMAL_MAX, "time": rec.UTC_MAX, "currency": rec.CURRENCY_MAX,
        "market": rec.MARKET_MAX, "host": rec.HOST_MAX, "url": rec.URL_MAX,
        "gtin": max(rec.GTIN_LENGTHS), "sha256": rec.HEX64_LEN, "score": rec.SCORE_TEXT_MAX,
        "first_status": None, "refusals_before": None,
    }
    rows = _table(_part(page, "## The formats"), FORMATS_HEADER)
    assert [_bare(r[0]) for r in rows] == list(longest), [r[0] for r in rows]
    for row in rows:
        bound = longest[_bare(row[0])]
        assert row[2] == ("-" if bound is None else _n(bound)), (row[0], row[2])
        assert row[1].strip(), ("rule is blank", row[0])
    attrs = _flat(_part(page, "## The attributes"))
    for phrase in ("at most %d keys" % rec.OTHER_ATTRIBUTE_KEYS,
                   "at most %d characters" % rec.CATEGORY_NAME_MAX,
                   "at most %d characters" % rec.OTHER_KEY_MAX):
        assert phrase in attrs, "the attributes part lacks %r" % phrase


def test_import1_r84_example_parses_and_bad_lines_refuse():
    """The one example line parses to a record with every judge-facing field; each bad line of
    the table, built from the example line, gets the refusal word the table names."""
    page = _page()
    rec = _mod(REC)
    judge = _mod(JUDGE)
    line = _example_line(page)
    res = _parse(rec, line.encode("utf-8"))
    assert res.record is not None, "the example line is refused: %s" % res.refusal
    record = res.record
    assert record.source.host == HOST, "the example's host is not the fixture host"
    assert record.collection.observed_at == EXAMPLE_OBSERVED
    col = record.collection
    for name in ("method", "client_name", "identity", "robots", "first_status", "refusals_before",
                 "evidence"):
        assert getattr(col, name) is not None, "the example lacks collection.%s" % name
    assert not judge.has_past_refusal(record), "the example shows a refusal"
    assert col.identity != "disguised" and not (col.identity == "plain_browser" and col.method != "open_page")
    assert col.robots != "disallow" and record.permission.terms not in (None, "forbidden")
    assert record.product.brand_text is not None and record.offer.price_seen_in is not None
    assert record.variant.size_value is not None and record.variant.size_unit is not None
    rows = _table(_part(page, "## An example"), BAD_HEADER)
    changes = [r[0] for r in rows]
    assert len(set(changes)) >= 5 and len(changes) == len(set(changes)), changes
    for change, word in rows:
        assert change in BAD_CHANGES, "the bad-line table names a change the row cannot build: %r" % change
        want, build = BAD_CHANGES[change]
        assert _bare(word) == want, (change, word, want)
        got = _parse(rec, build(line))
        assert got.record is None and got.refusal == want, (change, got.refusal)


def test_import1_r85_schema_structure():
    """$schema, $id, the top keys in their order, sections, field names, required lists, JSON
    types and additionalProperties false everywhere it must be."""
    schema = _schema()
    rec = _mod(REC)
    assert list(schema) == list(SCHEMA_TOP), list(schema)
    assert schema["$schema"] == DRAFT and schema["$id"] == SCHEMA_ID
    assert isinstance(schema["title"], str) and schema["title"].strip()
    assert isinstance(schema["description"], str) and schema["description"].strip()
    comment = schema["$comment"]
    assert isinstance(comment, str) and all(w in comment.lower() for w in COMMENT_WORDS), "$comment"
    assert schema["type"] == "object" and schema["additionalProperties"] is False
    assert schema["required"] == list(rec.TOP_KEYS)
    props = schema["properties"]
    assert list(props) == list(rec.TOP_KEYS), list(props)
    assert props["version"].get("type") == "integer" and props["version"].get("const") == rec.RECORD_VERSION
    for section, fields in rec.SECTION_FIELDS.items():
        node = props[section]
        assert node.get("type") == "object" and node.get("additionalProperties") is False, section
        assert list(node["properties"]) == list(fields), section
        required = [f for s, f in rec.REQUIRED if s == section]
        assert node.get("required", []) == required, (section, node.get("required"))
        for field in fields:
            got = node["properties"][field].get("type")
            assert got == _json_type(rec, section, field), (section, field, got)
    evidence = props["collection"]["properties"]["evidence"]
    assert evidence.get("additionalProperties") is False
    assert list(evidence["properties"]) == list(rec.EVIDENCE_KEYS)
    assert evidence.get("required") == list(rec.EVIDENCE_KEYS)
    for key in rec.EVIDENCE_KEYS:
        assert evidence["properties"][key].get("type") == "string", key
    attributes = props["attributes"]
    assert attributes.get("type") == "object" and attributes.get("maxProperties") == 1
    assert attributes.get("additionalProperties") is False
    assert list(attributes["properties"]) == list(rec.CATEGORY_FIELDS)
    for category, fields in rec.CATEGORY_FIELDS.items():
        node = attributes["properties"][category]
        assert node.get("type") == "object" and node.get("additionalProperties") is False, category
        assert list(node["properties"]) == list(fields), category
        for field in fields:
            want = ["boolean", "null"] if field == "inspired" else ["string", "null"]
            assert node["properties"][field].get("type") == want, (category, field)
    patterns = attributes.get("patternProperties") or {}
    assert len(patterns) == 1, "attributes: want one patternProperties key"
    other = next(iter(patterns.values()))
    assert other.get("type") == "object" and other.get("maxProperties") == rec.OTHER_ATTRIBUTE_KEYS
    assert isinstance(other.get("propertyNames"), dict)
    values = other.get("additionalProperties")
    assert isinstance(values, dict) and set(values.get("type") or []) == {"string", "boolean", "null"}


def test_import1_r86_schema_enums_bounds_patterns_by_behaviour():
    """Every word field's enum is the parser's tuple (null last); every text and format field's
    maxLength and pattern agree with parse_line: the bound passes, one more is line_field_type,
    and every sample gets the same answer from the schema's pattern and from the parser;
    first_status and refusals_before get the same answer from a model of their node and from the
    parser."""
    schema = _schema()
    rec = _mod(REC)
    props = schema["properties"]
    for (section, field), const in WORD_FIELDS.items():
        enum = props[section]["properties"][field].get("enum")
        assert enum == list(getattr(rec, const)) + [None], (section, field, enum)
    covered = set(KIND) | set(WORD_FIELDS) | set(JSON_BASE)
    every = {(s, f) for s, fields in rec.SECTION_FIELDS.items() for f in fields}
    assert covered == every, sorted(every ^ covered)
    assert _parse(rec, _dump(_base())).record is not None, "the row's own base record is refused"
    for slot in _slots(rec, schema):
        if slot.kind != "category":
            assert isinstance(slot.max, int), "%s: no maxLength" % slot.label
        value = _gen(slot.kind, slot.bound)
        assert value is not None and len(value) == slot.bound, slot.label
        assert slot.parser_says(rec, value), "%s: a text of the bound is refused" % slot.label
        assert slot.schema_says(value), "%s: the schema refuses its own bound" % slot.label
        longer = _one_more(slot.kind, slot.bound)
        assert len(longer) == slot.bound + 1, slot.label
        assert not slot.parser_says(rec, longer), "%s: one character over the bound passes" % slot.label
        assert not slot.schema_says(longer), "%s: the schema passes one character over" % slot.label
        valid, invalid = SAMPLES[slot.kind]
        answers = set()
        for sample in valid + invalid:
            by_parser = slot.parser_says(rec, sample)
            answers.add(by_parser)
            assert slot.schema_says(sample) == by_parser, (slot.label, len(sample), by_parser)
        assert answers == {True, False}, "%s: the samples do not split" % slot.label
    for section, field, samples in STATUS_SAMPLES:
        node = props[section]["properties"][field]
        answers = set()
        for i, sample in enumerate(samples):
            by_parser = _parser_takes(rec, section, field, sample)
            answers.add(by_parser)
            assert _node_takes(node, sample) == by_parser, (section + "." + field, i, by_parser)
        assert answers == {True, False}, "%s.%s: the samples do not split" % (section, field)


def test_import1_r87_hygiene_and_public_text():
    """ASCII, LF, one final newline; the schema is JSON written with indent 2; no address but
    example.test and the draft address; no @; no dotted token but example.test hosts, record paths,
    numbers and file names; no name of a house module or switch and no word of the first input."""
    page_data = _disk_bytes(_page_bytes())
    schema_data = _disk_bytes(_schema_bytes())
    rec = _mod(REC)
    judge = _mod(JUDGE)
    forbidden = _house_names(rec, judge) + _shape_words(rec, judge)
    paths = _dotted_paths(rec)
    for rel, data in ((PAGE_REL, page_data), (SCHEMA_REL, schema_data)):
        assert all(b < 128 for b in data), "%s: not ASCII" % rel
        assert b"\r" not in data, "%s: CR found" % rel
        assert data.endswith(b"\n") and not data.endswith(b"\n\n"), "%s: want one final newline" % rel
        text = data.decode("ascii")
        assert "@" not in text, "%s: holds @" % rel
        rest = text.replace(DRAFT, "")
        hosts = [(urlsplit(m.group()).hostname or "").lower() for m in URL_RE.finditer(rest)]
        hosts_off = sum(1 for host in hosts if not (host == "example.test" or host.endswith(".example.test")))
        assert hosts_off == 0, "%s: %d addresses off example.test" % (rel, hosts_off)
        off = [len(token) for token in DOTTED_RE.findall(rest) if not _dotted_ok(token, paths)]
        assert not off, "%s: dotted names off example.test, lengths %s" % (rel, off)
        hits = sum(1 for name in forbidden
                   if re.search(r"(?<![A-Za-z0-9_])%s(?![A-Za-z0-9_])" % re.escape(name), text))
        assert hits == 0, "%s: %d names of a house module, a switch or the first input" % (rel, hits)
    text = schema_data.decode("ascii")
    assert text == json.dumps(json.loads(text), indent=2) + "\n", "the schema is not written with indent 2"


def test_import1_r88_parts_say_what_the_parser_does():
    """Each part holds the contract's phrases on what the parser does; the attributes part names
    every category and every field of the parser's CATEGORY_FIELDS; the page says that what is
    not on it is described elsewhere."""
    page = _page()
    rec = _mod(REC)
    for heading, phrases in PART_PHRASES.items():
        flat = _flat(_part(page, heading))
        for phrase in phrases:
            assert phrase in flat, "%s lacks: %s" % (heading, phrase)
    attrs = _flat(_part(page, "## The attributes"))
    for category, fields in rec.CATEGORY_FIELDS.items():
        for name in (category,) + tuple(fields):
            assert re.search(r"(?<![A-Za-z0-9_])%s(?![A-Za-z0-9_])" % re.escape(name), attrs), \
                "the attributes part lacks: %s" % name
    assert PAGE_PHRASE in _flat(_lines(page)), "the page lacks: %s" % PAGE_PHRASE


# ---------------------------------------------------------------------------
# CONTROL row (green at base)
# ---------------------------------------------------------------------------


def test_import1_k03_no_watch_pattern_names_the_new_files():
    """No watch pattern of any railway*.json matches the page or the schema file."""
    files = sorted(ROOT.glob("railway*.json"))
    assert files, "no railway*.json"
    for path in files:
        data = json.loads(path.read_text(encoding="utf-8"))
        build = data.get("build") if isinstance(data, dict) else None
        patterns = (build or {}).get("watchPatterns") or []
        assert isinstance(patterns, list), path.name
        for pattern in patterns:
            for target in NEW_FILES:
                assert not _watch_hits(pattern, target), (path.name, pattern, target)
