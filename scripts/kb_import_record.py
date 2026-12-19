"""IMPORT-1 step 1: the outside product record, version 1 (standard library only).

One UTF-8 JSON object per line. ``parse_line`` turns one line into a frozen ``Record`` or into
one refusal word of LINE_REFUSALS (the first test that fails names it); it never raises.
``iter_lines`` is the one bounded line reader: a line is never held whole beyond
MAX_LINE_BYTES + 1 bytes and a source whose plain bytes pass the bound raises SourceTooBig.

Every length bound is tested before a pattern runs on a text: the compiled patterns below are
module attributes and are only ever called on a text that already passed its length test.
Nothing here reads a setting, a file or the network.

A line whose object carries the top key ``refusal`` is a refusal line: a collector's report of a
refusal it stopped at, with no product (record version 1, second kind). ``parse_line`` gives it as
a frozen ``RefusalLine``; it is never a ``Record``. Its first status is tested by the judge's own
``status_kind``, imported inside that one test, so this module imports no house module when it is
loaded.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Dict, Iterator, Optional, Tuple
from urllib.parse import urlsplit

RECORD_VERSION = 1
MAX_LINE_BYTES = 65536
DEFAULT_PLAIN_BYTES = 536870912
MAX_PLAIN_BYTES = 4294967296
MAX_LINES = 3000000
SCORE_BOUND = Decimal(1000000)
SCORE_TEXT_MAX = 64
SCORE_DIGITS_MAX = 28
WHOLE_DIGITS_MAX = 4300  # the digits of a whole number the reader takes (the interpreter's default bound, made the parser's own)
FUTURE_SKEW_SECONDS = 300

METHODS = ("open_page", "platform_feed", "sitemap_page", "partner_export", "search_extract")
IDENTITIES = ("named", "plain_browser", "disguised")
ROBOTS_WORDS = ("allow", "disallow", "absent", "not_read")
TERMS_WORDS = ("allowed", "silent", "forbidden", "partner_yes", "not_read")
SIZE_UNITS = ("ml", "g", "oz", "pcs")
PACK_KINDS = ("retail", "tester", "gift_set", "refill", "sample", "decant", "bulk", "unknown")
PRICE_KINDS = ("shelf", "sale", "member", "from", "wholesale", "unknown")
SEEN_IN = ("structured", "visible", "both", "feed")
STOCK_WORDS = ("in_stock", "out_of_stock", "preorder", "unknown")
STATUS_WORD = "check_page"

LINE_REFUSALS = (
    "line_too_long", "line_not_utf8", "line_not_json", "line_not_object", "line_version",
    "line_unknown_key", "line_section_type", "line_required", "line_field_type", "line_url_host",
    "line_future",
)

SECTIONS = ("collector", "source", "collection", "permission", "product", "identifiers", "variant",
            "attributes", "offer")
TOP_KEYS = ("version",) + SECTIONS
REFUSAL_KEY = "refusal"
REFUSAL_TOP_KEYS = ("version", REFUSAL_KEY)
REFUSAL_FIELDS = ("collector", "host", "url", "observed_at", "first_status", "method", "client_name",
                  "identity")
REFUSAL_COLLECTOR_FIELDS = ("name", "run_id", "tool")
REFUSAL_REQUIRED = ("host", "url", "observed_at", "first_status")
SECTION_FIELDS: Dict[str, Tuple[str, ...]] = {
    "collector": ("name", "run_id", "tool", "score"),
    "source": ("host", "url", "market", "listing_id", "variant_id"),
    "collection": ("method", "client_name", "identity", "robots", "first_status", "refusals_before",
                   "observed_at", "evidence"),
    "permission": ("terms", "terms_url", "terms_read_at"),
    "product": ("category_text", "title_text", "brand_text", "manufacturer_text"),
    "identifiers": ("gtin", "mpn", "sku"),
    "variant": ("size_value", "size_unit", "pack_kind", "shade_text", "option_text"),
    "offer": ("amount", "list_amount", "currency", "price_kind", "price_seen_in", "stock", "stock_seen_in"),
}
EVIDENCE_KEYS = ("file", "sha256")
CATEGORY_FIELDS: Dict[str, Tuple[str, ...]] = {
    "perfume": ("concentration_text", "gender_text", "inspired"),
    "makeup": ("shade_code", "finish_text", "form_text"),
    "skincare": ("skin_type_text", "form_text", "spf"),
}
SHADE_CODE_FIELDS: Dict[str, str] = {"makeup": "shade_code"}
REQUIRED = (("source", "host"), ("source", "url"), ("collection", "observed_at"),
            ("product", "title_text"), ("offer", "amount"), ("offer", "currency"))
OTHER_ATTRIBUTE_KEYS = 32

# The longest valid text of each format: the length test runs before the pattern.
UTC_MAX = 27
MARKET_MAX = 3
CURRENCY_MAX = 3
GTIN_LENGTHS = (8, 12, 13, 14)
DECIMAL_MAX = 18
HEX64_LEN = 64
HOST_MAX = 253
URL_MAX = 2048
CATEGORY_NAME_MAX = 32
OTHER_KEY_MAX = 64

_NAME_RE = re.compile(r"[A-Za-z0-9_.-]+")
_RUN_ID_RE = re.compile(r"[A-Za-z0-9_.:-]+")
_HOST_RE = re.compile(r"[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+")
_DECIMAL_RE = re.compile(r"[0-9]{1,11}(\.[0-9]{1,6})?")
_UTC_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]{1,6})?Z")
_CURRENCY_RE = re.compile(r"[A-Z]{3}")
_MARKET_RE = re.compile(r"[A-Z]{2,3}")
_HEX64_RE = re.compile(r"[a-f0-9]{64}")
_GTIN_RE = re.compile(r"[0-9]+")
_CATEGORY_RE = re.compile(r"[a-z][a-z_]{0,31}")
_OTHER_KEY_RE = re.compile(r"[a-z][a-z0-9_]{0,63}")
_SCORE_TEXT_RE = re.compile(r"-?[0-9]+(\.[0-9]+)?")


class SourceTooBig(Exception):
    """The plain bytes of one source passed the bound of iter_lines."""


@dataclass(frozen=True)
class Collector:
    name: Optional[str] = None
    run_id: Optional[str] = None
    tool: Optional[str] = None
    score: Optional[str] = None


@dataclass(frozen=True)
class Source:
    host: str = ""
    url: str = ""
    market: Optional[str] = None
    listing_id: Optional[str] = None
    variant_id: Optional[str] = None


@dataclass(frozen=True)
class Evidence:
    file: str = ""
    sha256: str = ""


@dataclass(frozen=True)
class Collection:
    method: Optional[str] = None
    client_name: Optional[str] = None
    identity: Optional[str] = None
    robots: Optional[str] = None
    first_status: Any = None
    refusals_before: Optional[int] = None
    observed_at: str = ""
    evidence: Optional[Evidence] = None


@dataclass(frozen=True)
class Permission:
    terms: Optional[str] = None
    terms_url: Optional[str] = None
    terms_read_at: Optional[str] = None


@dataclass(frozen=True)
class Product:
    category_text: Optional[str] = None
    title_text: str = ""
    brand_text: Optional[str] = None
    manufacturer_text: Optional[str] = None


@dataclass(frozen=True)
class Identifiers:
    gtin: Optional[str] = None
    mpn: Optional[str] = None
    sku: Optional[str] = None


@dataclass(frozen=True)
class Variant:
    size_value: Optional[str] = None
    size_unit: Optional[str] = None
    pack_kind: Optional[str] = None
    shade_text: Optional[str] = None
    option_text: Optional[str] = None


@dataclass(frozen=True)
class Attributes:
    """The one category object of a record: its name and its (key, value) pairs."""

    name: Optional[str] = None
    items: Tuple[Tuple[str, Any], ...] = ()

    def get(self, key: str) -> Any:
        for k, value in self.items:
            if k == key:
                return value
        return None

    def as_object(self) -> Dict[str, Any]:
        if self.name is None:
            return {}
        return {self.name: dict(self.items)}


@dataclass(frozen=True)
class Offer:
    amount: str = ""
    list_amount: Optional[str] = None
    currency: str = ""
    price_kind: Optional[str] = None
    price_seen_in: Optional[str] = None
    stock: Optional[str] = None
    stock_seen_in: Optional[str] = None


@dataclass(frozen=True)
class Record:
    version: int
    collector: Collector
    source: Source
    collection: Collection
    permission: Permission
    product: Product
    identifiers: Identifiers
    variant: Variant
    attributes: Attributes
    offer: Offer


@dataclass(frozen=True)
class RefusalLine:
    """A collector's report of a refusal it stopped at: no product (record version 1, second kind)."""

    version: int
    collector: Collector          # score always None
    host: str
    url: str
    observed_at: str
    first_status: Any
    method: Optional[str] = None
    client_name: Optional[str] = None
    identity: Optional[str] = None


@dataclass(frozen=True)
class LineResult:
    record: Optional[Record] = None
    refusal: Optional[str] = None
    refusal_line: Optional[RefusalLine] = None


# ---------------------------------------------------------------------------
# formats (each length test first, then the pattern)
# ---------------------------------------------------------------------------


def _text(value: Any, bound: int) -> bool:
    if not isinstance(value, str) or len(value) > bound:
        return False
    if not value.strip() or "\x00" in value:
        return False
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _word(words: Tuple[str, ...]) -> Any:
    def check(value: Any) -> bool:
        return isinstance(value, str) and value in words
    return check


def _bounded(bound: int) -> Any:
    def check(value: Any) -> bool:
        return _text(value, bound)
    return check


def _collector_name(value: Any) -> bool:
    return _text(value, 64) and _NAME_RE.fullmatch(value) is not None


def _run_id(value: Any) -> bool:
    return _text(value, 64) and _RUN_ID_RE.fullmatch(value) is not None


def _decimal(value: Any) -> bool:
    return isinstance(value, str) and len(value) <= DECIMAL_MAX and _DECIMAL_RE.fullmatch(value) is not None


def _market(value: Any) -> bool:
    return isinstance(value, str) and len(value) <= MARKET_MAX and _MARKET_RE.fullmatch(value) is not None


def _currency(value: Any) -> bool:
    return isinstance(value, str) and len(value) <= CURRENCY_MAX and _CURRENCY_RE.fullmatch(value) is not None


def _host(value: Any) -> bool:
    return isinstance(value, str) and len(value) <= HOST_MAX and _HOST_RE.fullmatch(value) is not None


def _gtin(value: Any) -> bool:
    return isinstance(value, str) and len(value) in GTIN_LENGTHS and _GTIN_RE.fullmatch(value) is not None


def _hex64(value: Any) -> bool:
    return isinstance(value, str) and len(value) == HEX64_LEN and _HEX64_RE.fullmatch(value) is not None


def parse_utc(value: Any) -> Optional[datetime]:
    """YYYY-MM-DDTHH:MM:SS[.f{1,6}]Z as an aware UTC datetime, else None."""
    if not isinstance(value, str) or len(value) > UTC_MAX or _UTC_RE.fullmatch(value) is None:
        return None
    frac = value[20:-1] if len(value) > 20 else ""
    try:
        return datetime(int(value[0:4]), int(value[5:7]), int(value[8:10]), int(value[11:13]),
                        int(value[14:16]), int(value[17:19]), int(frac.ljust(6, "0")) if frac else 0,
                        tzinfo=timezone.utc)
    except ValueError:
        return None


def _utc(value: Any) -> bool:
    return parse_utc(value) is not None


def _url_host(value: Any) -> Optional[str]:
    """The lower-case host of an http(s) URL within URL_MAX, else None (also for a backslash or a user part)."""
    if not isinstance(value, str) or not value or len(value) > URL_MAX:
        return None
    if any(ord(ch) <= 32 or ord(ch) == 127 for ch in value):
        return None
    if "\\" in value:  # a backslash anywhere refuses the address
        return None
    try:
        value.encode("utf-8")
        parts = urlsplit(value)
        port = parts.port
    except (UnicodeEncodeError, ValueError):
        return None
    if "@" in parts.netloc:  # a user part, an empty one included, refuses the address
        return None
    host = (parts.hostname or "").rstrip(".")
    if parts.scheme.lower() not in ("http", "https") or not host:
        return None
    if port is not None and not 0 < port < 65536:
        return None
    return host


def _url(value: Any) -> bool:
    return _url_host(value) is not None


def _status(value: Any) -> bool:
    if type(value) is int:
        return 100 <= value <= 599
    return isinstance(value, str) and value == STATUS_WORD


def _refusals(value: Any) -> bool:
    return type(value) is int and 0 <= value <= 100000


def _evidence(value: Any) -> bool:
    if not isinstance(value, dict):
        return False
    return _text(value.get("file"), 256) and _hex64(value.get("sha256"))


def score_text(value: Any) -> Optional[str]:
    """collector.score as its canonical text (a finite number within SCORE_BOUND; a zero is "0"), else None."""
    if isinstance(value, bool) or not isinstance(value, (int, Decimal)):
        return None
    number = Decimal(value)
    if not number.is_finite():
        return None
    if not number:
        return "0"
    if len(number.as_tuple().digits) > SCORE_DIGITS_MAX:  # never rounded: the text must hold every digit
        return None
    # The size is bounded by the exponent first: no context arithmetic that could raise, and
    # no text longer than its bound is ever formed.
    if number and not -SCORE_TEXT_MAX <= number.adjusted() <= 6:
        return None
    if number.copy_abs() > SCORE_BOUND:
        return None
    text = format(number.normalize(), "f")
    return text if len(text) <= SCORE_TEXT_MAX else None


def _score(value: Any) -> bool:
    return score_text(value) is not None


_CHECKS = {
    ("collector", "name"): _collector_name,
    ("collector", "run_id"): _run_id,
    ("collector", "tool"): _bounded(128),
    ("collector", "score"): _score,
    ("source", "host"): _host,
    ("source", "url"): _url,
    ("source", "market"): _market,
    ("source", "listing_id"): _bounded(128),
    ("source", "variant_id"): _bounded(128),
    ("collection", "method"): _word(METHODS),
    ("collection", "client_name"): _bounded(256),
    ("collection", "identity"): _word(IDENTITIES),
    ("collection", "robots"): _word(ROBOTS_WORDS),
    ("collection", "first_status"): _status,
    ("collection", "refusals_before"): _refusals,
    ("collection", "observed_at"): _utc,
    ("collection", "evidence"): _evidence,
    ("permission", "terms"): _word(TERMS_WORDS),
    ("permission", "terms_url"): _url,
    ("permission", "terms_read_at"): _utc,
    ("product", "category_text"): _bounded(256),
    ("product", "title_text"): _bounded(512),
    ("product", "brand_text"): _bounded(128),
    ("product", "manufacturer_text"): _bounded(128),
    ("identifiers", "gtin"): _gtin,
    ("identifiers", "mpn"): _bounded(64),
    ("identifiers", "sku"): _bounded(128),
    ("variant", "size_value"): _decimal,
    ("variant", "size_unit"): _word(SIZE_UNITS),
    ("variant", "pack_kind"): _word(PACK_KINDS),
    ("variant", "shade_text"): _bounded(128),
    ("variant", "option_text"): _bounded(256),
    ("offer", "amount"): _decimal,
    ("offer", "list_amount"): _decimal,
    ("offer", "currency"): _currency,
    ("offer", "price_kind"): _word(PRICE_KINDS),
    ("offer", "price_seen_in"): _word(SEEN_IN),
    ("offer", "stock"): _word(STOCK_WORDS),
    ("offer", "stock_seen_in"): _word(SEEN_IN),
}

_CATEGORY_CHECKS = {
    "concentration_text": _bounded(64), "gender_text": _bounded(64),
    "inspired": lambda value: isinstance(value, bool),
    "shade_code": _bounded(64), "finish_text": _bounded(64), "form_text": _bounded(64),
    "skin_type_text": _bounded(64), "spf": _decimal,
}


def _category_name(name: Any) -> bool:
    return isinstance(name, str) and len(name) <= CATEGORY_NAME_MAX and _CATEGORY_RE.fullmatch(name) is not None


def _other_value(value: Any) -> bool:
    return value is None or isinstance(value, bool) or _text(value, 256)


def _attributes_ok(value: Any) -> bool:
    if not isinstance(value, dict):
        return False
    if not value:
        return True
    if len(value) != 1:
        return False
    name, inner = next(iter(value.items()))
    if not _category_name(name) or not isinstance(inner, dict):
        return False
    fields = CATEGORY_FIELDS.get(name)
    if fields is not None:
        return all(inner.get(f) is None or _CATEGORY_CHECKS[f](inner.get(f)) for f in fields)
    if len(inner) > OTHER_ATTRIBUTE_KEYS:
        return False
    for key, item in inner.items():
        if not isinstance(key, str) or len(key) > OTHER_KEY_MAX or _OTHER_KEY_RE.fullmatch(key) is None:
            return False
        if not _other_value(item):
            return False
    return True


# ---------------------------------------------------------------------------
# the line
# ---------------------------------------------------------------------------


def _refuse_constant(name: str) -> Any:
    raise ValueError("constant %s" % name)


def _whole(text: str) -> int:
    """A JSON whole number within WHOLE_DIGITS_MAX digits; a longer one makes the line unreadable."""
    if len(text) - text.startswith("-") > WHOLE_DIGITS_MAX:
        raise ValueError("a whole number too long")
    return int(text)


def _pairs(pairs: Any) -> Dict[str, Any]:
    """One JSON object; a key written twice makes the line unreadable (it would say two things)."""
    out: Dict[str, Any] = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("repeated key")
        out[key] = value
    return out


def _load(raw: Any) -> Tuple[Any, Optional[str]]:
    """(the JSON value, None) or (None, refusal word) for one raw line."""
    if raw is None:
        return None, "line_too_long"
    body = bytes(raw)
    if body.endswith(b"\n"):
        body = body[:-1]
    if body.endswith(b"\r"):
        body = body[:-1]
    if len(body) > MAX_LINE_BYTES:
        return None, "line_too_long"
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError:
        return None, "line_not_utf8"
    try:
        return json.loads(text, parse_constant=_refuse_constant, parse_float=Decimal,
                          parse_int=_whole, object_pairs_hook=_pairs), None
    except Exception:  # RecursionError of a deep nest included: never a raise (reading R1)
        return None, "line_not_json"


def _unknown_key(obj: Dict[str, Any]) -> bool:
    if any(k not in TOP_KEYS for k in obj):
        return True
    for section, fields in SECTION_FIELDS.items():
        part = obj.get(section)
        if isinstance(part, dict) and any(k not in fields for k in part):
            return True
    collection = obj.get("collection")
    evidence = collection.get("evidence") if isinstance(collection, dict) else None
    if isinstance(evidence, dict) and any(k not in EVIDENCE_KEYS for k in evidence):
        return True
    attributes = obj.get("attributes")
    if isinstance(attributes, dict):
        for name, inner in attributes.items():
            fields = CATEGORY_FIELDS.get(name)
            if fields is not None and isinstance(inner, dict) and any(k not in fields for k in inner):
                return True
    return False


def _first_refusal(obj: Any, now: Optional[datetime]) -> Optional[str]:
    if not isinstance(obj, dict):
        return "line_not_object"
    version = obj.get("version")
    if type(version) is int and version != RECORD_VERSION:
        return "line_version"
    if _unknown_key(obj):
        return "line_unknown_key"
    if any(s in obj and not isinstance(obj[s], dict) for s in SECTIONS):
        return "line_section_type"
    if version is None or any(s not in obj for s in SECTIONS):
        return "line_required"
    if any(obj[s].get(f) is None for s, f in REQUIRED):
        return "line_required"
    if type(version) is not int:
        return "line_field_type"
    for section, fields in SECTION_FIELDS.items():
        part = obj[section]
        for field in fields:
            value = part.get(field)
            if value is not None and not _CHECKS[(section, field)](value):
                return "line_field_type"
    if not _attributes_ok(obj["attributes"]):
        return "line_field_type"
    host = obj["source"]["host"]
    url_host = _url_host(obj["source"]["url"])
    if url_host != host and not (url_host or "").endswith("." + host):
        return "line_url_host"
    if now is not None:
        observed = parse_utc(obj["collection"]["observed_at"])
        if observed is None or observed > now + timedelta(seconds=FUTURE_SKEW_SECONDS):
            return "line_future"
    return None


def _build(obj: Dict[str, Any]) -> Record:
    def part(section: str) -> Dict[str, Any]:
        src = obj[section]
        return {f: src.get(f) for f in SECTION_FIELDS[section]}

    collector = part("collector")
    if collector["score"] is not None:
        collector["score"] = score_text(collector["score"])
    collection = part("collection")
    evidence = collection["evidence"]
    if evidence is not None:
        collection["evidence"] = Evidence(file=evidence["file"], sha256=evidence["sha256"])
    attrs = obj["attributes"]
    if attrs:
        name, inner = next(iter(attrs.items()))
        fields = CATEGORY_FIELDS.get(name)
        if fields is not None:
            items = tuple((f, inner.get(f)) for f in fields)
        else:
            items = tuple(sorted(inner.items()))
        attributes = Attributes(name=name, items=items)
    else:
        attributes = Attributes()
    return Record(
        version=obj["version"], collector=Collector(**collector), source=Source(**part("source")),
        collection=Collection(**collection), permission=Permission(**part("permission")),
        product=Product(**part("product")), identifiers=Identifiers(**part("identifiers")),
        variant=Variant(**part("variant")), attributes=attributes, offer=Offer(**part("offer")),
    )


# Each field of a refusal line is checked as the same field of a product line.
_REFUSAL_CHECKS = {
    "host": ("source", "host"), "url": ("source", "url"), "observed_at": ("collection", "observed_at"),
    "first_status": ("collection", "first_status"), "method": ("collection", "method"),
    "client_name": ("collection", "client_name"), "identity": ("collection", "identity"),
}


def _judge_refusal_line(obj: Dict[str, Any], now: Optional[datetime]) -> LineResult:
    """A refusal line: the tests of _first_refusal in their order, then the RefusalLine."""
    from scripts import kb_import_judge as judge  # inside: no house module is imported at load

    version = obj.get("version")
    if type(version) is int and version != RECORD_VERSION:
        return LineResult(refusal="line_version")
    inner = obj.get(REFUSAL_KEY)
    collector = inner.get("collector") if isinstance(inner, dict) else None
    if any(k not in REFUSAL_TOP_KEYS for k in obj):
        return LineResult(refusal="line_unknown_key")
    if isinstance(inner, dict) and any(k not in REFUSAL_FIELDS for k in inner):
        return LineResult(refusal="line_unknown_key")
    if isinstance(collector, dict) and any(k not in REFUSAL_COLLECTOR_FIELDS for k in collector):
        return LineResult(refusal="line_unknown_key")
    # present, the collector must be an object (null included); absent, the line has no name
    if not isinstance(inner, dict) or ("collector" in inner and not isinstance(collector, dict)):
        return LineResult(refusal="line_section_type")
    if version is None or any(inner.get(f) is None for f in REFUSAL_REQUIRED):
        return LineResult(refusal="line_required")
    if type(version) is not int:
        return LineResult(refusal="line_field_type")
    collector = collector or {}
    for name in REFUSAL_COLLECTOR_FIELDS:
        value = collector.get(name)
        if value is not None and not _CHECKS[("collector", name)](value):
            return LineResult(refusal="line_field_type")
    for name, place in _REFUSAL_CHECKS.items():
        value = inner.get(name)
        if value is not None and not _CHECKS[place](value):
            return LineResult(refusal="line_field_type")
    if judge.status_kind(inner["first_status"]) is None:  # an answer that is no refusal
        return LineResult(refusal="line_field_type")
    host = inner["host"]
    url_host = _url_host(inner["url"])
    if url_host != host and not (url_host or "").endswith("." + host):
        return LineResult(refusal="line_url_host")
    if now is not None:
        observed = parse_utc(inner["observed_at"])
        if observed is None or observed > now + timedelta(seconds=FUTURE_SKEW_SECONDS):
            return LineResult(refusal="line_future")
    return LineResult(refusal_line=RefusalLine(
        version=version, collector=Collector(**{f: collector.get(f) for f in REFUSAL_COLLECTOR_FIELDS}),
        host=host, url=inner["url"], observed_at=inner["observed_at"], first_status=inner["first_status"],
        method=inner.get("method"), client_name=inner.get("client_name"), identity=inner.get("identity")))


def _judge_object(obj: Any, now: Optional[datetime]) -> LineResult:
    if isinstance(obj, dict) and REFUSAL_KEY in obj:
        return _judge_refusal_line(obj, now)
    refusal = _first_refusal(obj, now)
    if refusal is not None:
        return LineResult(refusal=refusal)
    return LineResult(record=_build(obj))


def parse_line(raw: Any, line_no: int, now: datetime) -> LineResult:
    """One line -> a Record, a RefusalLine or one refusal word of LINE_REFUSALS; never raises."""
    try:
        obj, refusal = _load(raw)
        if refusal is not None:
            return LineResult(refusal=refusal)
        return _judge_object(obj, now)
    except Exception:
        return LineResult(refusal="line_field_type")


def parse_shape_line(raw: Any, line_no: int, now: datetime, shape: str, collector_name: str,
                     run_id: str) -> LineResult:
    """One line of shape A or B -> adapt_shape -> the record's own tests; never raises."""
    try:
        obj, refusal = _load(raw)
        if refusal is not None:
            return LineResult(refusal=refusal)
        if not isinstance(obj, dict):
            return LineResult(refusal="line_not_object")
        return _judge_object(adapt_shape(obj, shape, collector_name, run_id), now)
    except Exception:
        return LineResult(refusal="line_field_type")


# ---------------------------------------------------------------------------
# canonical form, digest, sighting, round trip
# ---------------------------------------------------------------------------


def canonical_obj(record: Record) -> Dict[str, Any]:
    """Every field of the record present (absent written as null); the score as its text."""
    def plain(section: Any, name: str) -> Dict[str, Any]:
        return {f: getattr(section, f) for f in SECTION_FIELDS[name]}

    collection = plain(record.collection, "collection")
    evidence = record.collection.evidence
    collection["evidence"] = None if evidence is None else {"file": evidence.file, "sha256": evidence.sha256}
    return {
        "version": record.version,
        "collector": plain(record.collector, "collector"),
        "source": plain(record.source, "source"),
        "collection": collection,
        "permission": plain(record.permission, "permission"),
        "product": plain(record.product, "product"),
        "identifiers": plain(record.identifiers, "identifiers"),
        "variant": plain(record.variant, "variant"),
        "attributes": record.attributes.as_object(),
        "offer": plain(record.offer, "offer"),
    }


def canonical_bytes(record: Record) -> bytes:
    return json.dumps(canonical_obj(record), sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode("utf-8")


def record_digest(record: Record) -> str:
    return hashlib.sha256(canonical_bytes(record)).hexdigest()


def canonical_refusal_bytes(line: RefusalLine) -> bytes:
    """A refusal line's canonical bytes: every field (absent written as null), the collector's three."""
    body: Dict[str, Any] = {f: getattr(line, f) for f in REFUSAL_FIELDS if f != "collector"}
    body["collector"] = {f: getattr(line.collector, f) for f in REFUSAL_COLLECTOR_FIELDS}
    return json.dumps({"version": line.version, REFUSAL_KEY: body}, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode("utf-8")


def refusal_digest(line: RefusalLine) -> str:
    return hashlib.sha256(canonical_refusal_bytes(line)).hexdigest()


def effective_stock(offer: Any) -> str:
    """in_stock only when the record names where it was seen; out_of_stock and preorder stay."""
    stock = getattr(offer, "stock", None)
    if stock == "in_stock":
        return "in_stock" if getattr(offer, "stock_seen_in", None) in SEEN_IN else "unknown"
    if stock in ("out_of_stock", "preorder"):
        return stock
    return "unknown"


def canonical_url(url: str) -> str:
    """Scheme, lower host and path; query and fragment dropped."""
    parts = urlsplit(url)
    host = (parts.hostname or "").rstrip(".")
    return parts.scheme.lower() + "://" + host + (parts.path or "/")


def sighting_key(record: Record) -> str:
    src, var, off = record.source, record.variant, record.offer
    attrs = record.attributes
    field = SHADE_CODE_FIELDS.get(attrs.name) if isinstance(attrs.name, str) else None
    data = [src.host, canonical_url(src.url), src.listing_id, src.variant_id, var.size_value,
            var.size_unit, record.collection.observed_at, off.amount, off.list_amount, off.currency,
            effective_stock(off), var.shade_text, var.option_text,
            attrs.get(field) if field is not None else None]
    text = json.dumps(data, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def observed_at_of(record: Record) -> Optional[datetime]:
    return parse_utc(record.collection.observed_at)


def from_canonical(obj: Any) -> Optional[Record]:
    """The stored canonical object back to its Record (re-judging); None when it does not parse."""
    try:
        if not isinstance(obj, dict):
            return None
        data = dict(obj)
        collector = data.get("collector")
        if isinstance(collector, dict) and isinstance(collector.get("score"), str):
            text = collector["score"]
            if len(text) > SCORE_TEXT_MAX or _SCORE_TEXT_RE.fullmatch(text) is None:
                return None
            collector = dict(collector)
            collector["score"] = Decimal(text)
            data["collector"] = collector
        return _judge_object(data, None).record
    except Exception:
        return None


# ---------------------------------------------------------------------------
# the two shapes of the first input (field names only)
# ---------------------------------------------------------------------------


def _decimal_text(value: Any) -> Any:
    """A JSON number of a shape as DECIMAL text; anything else is passed on for the line's tests.

    The text is formed only when it can fit DECIMAL (no sign, 11 integer digits, 6 decimals), so
    no text longer than DECIMAL_MAX is ever built from a number. A number passed on as it is is
    not a str: the line's own DECIMAL test refuses it (line_field_type).
    """
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return str(value) if 0 <= value < 10 ** 11 else value
    if isinstance(value, float):
        value = Decimal(repr(value))
    if isinstance(value, Decimal):
        if (not value.is_finite() or value.is_signed() or value.as_tuple().exponent < -6
                or (value and value.adjusted() > 10)):
            return value
        return format(value, "f")
    return value


def _shape_evidence(value: Any) -> Optional[Dict[str, Any]]:
    if isinstance(value, dict) and value.get("file") is not None and value.get("sha256") is not None:
        return {"file": value.get("file"), "sha256": value.get("sha256")}
    return None


def _shape_stock(value: Any) -> str:
    """A bare in_stock true names no place it was seen: unknown (reading R4)."""
    if value is False:
        return "out_of_stock"
    return "unknown"


def adapt_shape(obj: Dict[str, Any], shape: str, collector_name: str, run_id: str) -> Dict[str, Any]:
    """A row of shape A (page) or B (feed) as a version-1 object, by field names only."""
    if not isinstance(obj, dict) or shape not in ("A", "B"):
        return {}
    size = obj.get("size_ml")
    pack = obj.get("pack_kind")
    if shape == "A":
        variant_id = obj.get("variant_selector")
        list_amount = obj.get("previous_amount")
        price_kind = obj.get("price_kind") if obj.get("price_kind") is not None else "unknown"
        inspired = obj.get("is_inspired_formulation")
        attributes = {"perfume": {"inspired": inspired}} if inspired is not None else {}
    else:
        variant_id = None
        list_amount = obj.get("list_amount")
        price_kind = obj.get("price_kind")
        attributes = {}
    return {
        "version": RECORD_VERSION,
        "collector": {"name": collector_name, "run_id": run_id, "tool": None, "score": None},
        "source": {"host": obj.get("merchant_host"), "url": obj.get("url"), "market": obj.get("market"),
                   "listing_id": obj.get("listing_id"), "variant_id": variant_id},
        "collection": {"method": None, "client_name": None, "identity": None, "robots": None,
                       "first_status": None, "refusals_before": None,
                       "observed_at": obj.get("observed_at"), "evidence": _shape_evidence(obj.get("evidence"))},
        "permission": {"terms": None, "terms_url": None, "terms_read_at": None},
        "product": {"category_text": None, "title_text": obj.get("title_text"),
                    "brand_text": obj.get("brand_text"), "manufacturer_text": None},
        "identifiers": {"gtin": None, "mpn": None, "sku": None},
        "variant": {"size_value": _decimal_text(size), "size_unit": "ml" if size is not None else None,
                    "pack_kind": None if pack is None else (pack if pack in PACK_KINDS else "unknown"),
                    "shade_text": None, "option_text": None},
        "attributes": attributes,
        "offer": {"amount": _decimal_text(obj.get("amount")), "list_amount": _decimal_text(list_amount),
                  "currency": obj.get("currency"), "price_kind": price_kind, "price_seen_in": None,
                  "stock": _shape_stock(obj.get("in_stock")), "stock_seen_in": None},
    }


# ---------------------------------------------------------------------------
# the one bounded line reader
# ---------------------------------------------------------------------------


def iter_lines(fileobj: Any, max_line: int = MAX_LINE_BYTES,
               max_plain: int = DEFAULT_PLAIN_BYTES) -> Iterator[Tuple[int, Optional[bytes]]]:
    """Yield (line_no, raw bytes) per line; a line over max_line is drained and yielded as None.

    Only ``readline(max_line + 1)`` is called. When the plain bytes read pass max_plain,
    SourceTooBig is raised before the line that crossed the bound is yielded.
    """
    ask = max_line + 1
    total = 0
    line_no = 0
    while True:
        chunk = fileobj.readline(ask)
        if not chunk:
            return
        total += len(chunk)
        if total > max_plain:
            raise SourceTooBig("plain bytes over the bound")
        line_no += 1
        if len(chunk) <= max_line or chunk.endswith(b"\n"):
            yield line_no, chunk
            continue
        while not chunk.endswith(b"\n"):
            chunk = fileobj.readline(ask)
            if not chunk:
                break
            total += len(chunk)
            if total > max_plain:
                raise SourceTooBig("plain bytes over the bound")
        yield line_no, None
