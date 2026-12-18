"""IMPORT-1 step 1: the judge of outside product records (a pure function).

``judge(record, facts, registry)`` gives every record exactly one state and one reason: the
first test of REASONS that fires. It reads only the record and the snapshot of our own facts
(no clock, no setting, no network, no store) and never raises: a test whose call raises counts
as that test firing (fail-closed). Our verdict for a host decides; a collector's own refusing
word refuses too, and such a verdict is flagged ``stricter``. App modules are imported inside
the test that needs them. A category module may hold a record under a word of its own declared
hold words at one door (after currency_mismatch, before brand_unclear); any other answer but
none holds the record as brand_unclear. The base module and the perfume module declare none.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, Callable, Dict, FrozenSet, Iterable, Optional, Tuple

from scripts import kb_import_record as rec

STATES = ("refused", "held", "skipped", "accepted")
REASONS = (
    "past_refusal", "disguised", "host_closed", "robots_disallow", "terms_forbid", "terms_not_read",
    "robots_not_read", "method_unknown", "own_reader", "category_not_live", "size_missing",
    "price_unclear", "currency_mismatch", "brand_unclear", "copy_scent", "bulk", "not_retail",
    "level_a", "level_b", "level_c",
)
REJUDGE_REASONS = ("terms_not_read", "robots_not_read", "currency_mismatch")
OWN_READER_MECHANISMS = ("shopify", "woo_store_json", "salla_pages", "zid")
OWN_READER_CATEGORIES = ("perfume",)
REFUSAL_STATUSES = (401, 403, 407, 429, 503, "check_page")
OPEN_BLOCKED_REASONS = ("robots_disallow", "tos", "robots_unreadable")
PAGE_METHODS = ("open_page", "sitemap_page")
FEED_METHODS = ("platform_feed", "partner_export")
FRESH_SECONDS = 7 * 86400
FRAGRANCE_CATEGORY = "fragrances"
_REFUSED = ("past_refusal", "disguised", "host_closed", "robots_disallow", "terms_forbid")
_LEVELS = {"A": "level_a", "B": "level_b", "C": "level_c"}
_LEVEL_CONFIDENCE = {"A": "high", "B": "high", "C": "medium"}
_SCALE = ("low", "medium", "high")
MATCH_CONFIDENCE = "medium"
HOLD_WORD_RE = re.compile(r"[a-z][a-z_]{0,31}")
DOOR_CLOSED = "brand_unclear"


@dataclass(frozen=True)
class FactsSnapshot:
    now: datetime
    by_host: Dict[str, Dict[str, Any]]
    own_reader: FrozenSet[str]


@dataclass(frozen=True)
class Verdict:
    state: str
    reason: str
    level: Optional[str] = None
    confidence: Optional[str] = None
    fresh: bool = False
    category: str = "unknown"
    product_id: Optional[str] = None
    variant_id: Optional[str] = None
    size_ml: Optional[int] = None
    stricter: bool = False


def _common() -> Any:
    from scripts import kb_seed_common as common

    return common


def build_snapshot(rows: Iterable[Any], now: datetime, own_reader: Iterable[str]) -> FactsSnapshot:
    return FactsSnapshot(now=now, by_host=_common().rows_by_host(rows),
                         own_reader=frozenset(own_reader or ()))


def _fragrance_entry(entry: Dict[str, Any]) -> bool:
    cats = entry.get("categories")
    return not cats or (isinstance(cats, list) and FRAGRANCE_CATEGORY in cats)


def own_reader_hosts(rows: Iterable[Any], lists: Iterable[Iterable[Any]]) -> FrozenSet[str]:
    """Hosts the house's own reader could walk (no switch read): never two sources for one shop."""
    from app.services import deny_hosts as dh

    common = _common()
    listed = set()
    for hosts in lists or ():
        for host in hosts or ():
            if isinstance(host, str) and host.strip():
                listed.add(host.strip().lower())
    out = set()
    for row in rows or ():
        if not isinstance(row, dict) or not isinstance(row.get("host"), str):
            continue
        host = row["host"].strip().lower()
        if row.get("status") != "live" or row.get("deny"):
            continue
        try:
            if dh.is_denied_host(host):
                continue
        except Exception:
            continue
        mech = any(e.get("mechanism") in OWN_READER_MECHANISMS and _fragrance_entry(e)
                   for e in common.registry_entries(row))
        if mech or host in listed:
            out.add(host)
    return frozenset(out)


def has_past_refusal(record: Any) -> bool:
    """Test 1: the collector met a refusal at this host (a refusal status or a refusal before)."""
    col = record.collection
    status, before = col.first_status, col.refusals_before
    refused = isinstance(status, (int, str)) and not isinstance(status, bool) and status in REFUSAL_STATUSES
    return refused or (type(before) is int and before >= 1)


def _decimal(text: Any) -> Optional[Decimal]:
    return Decimal(text) if isinstance(text, str) else None


def hold_words(module: Any) -> Tuple[str, ...]:
    """The hold words a category module declares that the door takes: well formed, outside REASONS."""
    words = getattr(module, "hold_words", ())
    if not isinstance(words, (tuple, list)):
        return ()
    return tuple(w for w in words if type(w) is str and HOLD_WORD_RE.fullmatch(w) and w not in REASONS)


class _Case:
    """One record under judgement: what the tests read and what they found."""

    def __init__(self, record: Any, facts: FactsSnapshot, registry: Any) -> None:
        self.record = record
        self.facts = facts
        self.registry = registry
        self.col = record.collection
        self.url = record.source.url
        # A lookup that raises is the first test that reads the row firing (host_closed), never
        # a later, softer reason: tests 1 and 2 read no row and still come first.
        self.row: Any = None
        self.row_failed = False
        try:
            self.row = _common().merchant_for_host(facts.by_host, record.source.host)
        except Exception:
            self.row_failed = True
        self.category = "unknown"
        self.module: Any = None
        self.size: Any = None
        self.pid: Optional[str] = None
        self.stricter = False

    # ---- our facts for the host -------------------------------------------------------------

    def ours_robots_disallow(self) -> bool:
        row = self.row
        if row is None:
            return False
        if row.get("status") == "blocked" and row.get("blocked_reason") == "robots_disallow":
            return True
        robots = row.get("robots")
        if not isinstance(robots, dict):
            return False
        if robots.get("state") == "disallow":
            return True
        rules = robots.get("rules")
        if robots.get("state") != "allow" or not isinstance(rules, dict):
            return False
        from app.services import jsonld_widen as jw

        return not jw.rules_allow(rules.get("qarenbot"), self.url) or not jw.rules_allow(rules.get("star"), self.url)

    def ours_terms_forbid(self) -> bool:
        row = self.row
        if row is None:
            return False
        if row.get("status") == "blocked" and row.get("blocked_reason") == "tos":
            return True
        tos = row.get("tos")
        return isinstance(tos, dict) and "verdict" in tos and tos.get("verdict") != "allowed"

    def _safe(self, test: Callable[[], bool]) -> bool:
        try:
            return bool(test())
        except Exception:
            return True

    # ---- the tests, in the order of REASONS ---------------------------------------------------

    def t_past_refusal(self) -> bool:
        return has_past_refusal(self.record)

    def t_disguised(self) -> bool:
        identity, method = self.col.identity, self.col.method
        if identity == "disguised":
            return True
        return identity == "plain_browser" and method is not None and method != "open_page"

    def t_host_closed(self) -> bool:
        from app.services import deny_hosts as dh
        from app.services import jsonld_widen as jw

        if self.row_failed:
            return True
        if dh.is_denied_host(self.record.source.host) or dh.is_denied_url(self.url):
            return True
        row = self.row
        if row is None:
            return False
        if row.get("deny"):
            return True
        if row.get("status") == "blocked" and row.get("blocked_reason") not in OPEN_BLOCKED_REASONS:
            return True
        return not jw._challenge_clear(row.get("challenge"), self.facts.now)

    def t_robots_disallow(self) -> bool:
        ours = self._safe(self.ours_robots_disallow)
        theirs = self.col.robots == "disallow"
        if ours or not theirs:
            return ours
        self.stricter = not self._safe(self.ours_terms_forbid)
        return True

    def t_terms_forbid(self) -> bool:
        ours = self._safe(self.ours_terms_forbid)
        theirs = self.record.permission.terms == "forbidden"
        if ours or not theirs:
            return ours
        self.stricter = True
        return True

    def t_terms_not_read(self) -> bool:
        row = self.row
        if row is None:
            return True
        tos = row.get("tos")
        return not isinstance(tos, dict) or "verdict" not in tos

    def t_robots_not_read(self) -> bool:
        from app.services import jsonld_widen as jw
        from app.services import robots_registry as rr

        row = self.row
        if row.get("status") == "blocked" and row.get("blocked_reason") == "robots_unreadable":
            return True
        robots = row.get("robots")
        if not isinstance(robots, dict) or not robots.get("origin"):
            return True
        if robots.get("state") != "allow" or robots.get("rules_truncated"):
            return True
        if not isinstance(robots.get("rules"), dict):  # the house's own gate refuses such a record
            return True
        fetched_at = jw._parse_ts(robots.get("fetched_at"))
        next_reread = jw._parse_ts(robots.get("next_reread"))
        if fetched_at is None or next_reread is None:
            return True
        if self.facts.now >= next_reread + jw.ROBOTS_GRACE:
            return True
        return robots.get("origin") != rr._origin_of(self.url)

    def t_method_unknown(self) -> bool:
        col = self.col
        return any(v is None for v in (col.method, col.client_name, col.identity, col.robots,
                                       col.first_status, col.refusals_before, col.evidence))

    def t_own_reader(self) -> bool:
        if self.category in rec.CATEGORY_FIELDS and self.category not in OWN_READER_CATEGORIES:
            return False
        own = self.facts.own_reader
        if self.record.source.host in own:
            return True
        host = self.row.get("host") if self.row is not None else None
        return isinstance(host, str) and host.strip().lower() in own

    def t_category_not_live(self) -> bool:
        module = self.registry.get(self.category)
        if module is None or module.live is not True:
            return True
        self.module = module
        return not module.signal(self.record) or bool(module.is_accessory(self.record))

    def t_size_missing(self) -> bool:
        self.size = self.module.size(self.record)
        return self.size.value is None and bool(self.module.size_required(self.record))

    def t_price_unclear(self) -> bool:
        offer, method = self.record.offer, self.col.method
        seen = offer.price_seen_in
        if offer.price_kind in ("from", "member") or seen is None or method == "search_extract":
            return True
        if seen == "feed" and method not in FEED_METHODS:
            return True
        if seen in ("structured", "visible", "both") and method in FEED_METHODS:
            return True
        amount = _decimal(offer.amount)
        listed = _decimal(offer.list_amount)
        if listed is not None and not listed > amount:
            return True
        return not self.module.price_ok(amount, offer.currency)

    def t_currency_mismatch(self) -> bool:
        row = self.row
        if self.record.offer.currency != _common().row_currency(row):
            return True
        market = self.record.source.market
        return market is not None and market != row.get("country")

    def t_brand_unclear(self) -> bool:
        brand = self.record.product.brand_text
        if not isinstance(brand, str) or not brand.strip():
            return True
        self.pid = self.module.product_key(self.record)
        if self.pid is None:
            return True
        return self.module.product_row(self.record, self.pid) is None

    def t_copy_scent(self) -> bool:
        return bool(self.module.is_copy(self.record))

    def t_bulk(self) -> bool:
        return self.record.variant.pack_kind == "bulk" or bool(self.module.over_retail(self.size))

    def t_not_retail(self) -> bool:
        if self.record.variant.pack_kind in self.module.record_not_retail or self.record.offer.price_kind == "wholesale":
            return True
        return self.module.pack(self.record) in self.module.module_not_retail

    def key_hold(self) -> Optional[str]:
        """The one door for a category's own hold words: after currency_mismatch, before brand_unclear."""
        try:
            word = self.module.key_hold(self.record)
            if word is None:
                return None
            if type(word) is str and word in hold_words(self.module):
                return word
        except Exception:
            pass
        return DOOR_CLOSED

    def tests(self) -> Tuple[Tuple[str, Callable[[], bool]], ...]:
        return (
            ("past_refusal", self.t_past_refusal), ("disguised", self.t_disguised),
            ("host_closed", self.t_host_closed), ("robots_disallow", self.t_robots_disallow),
            ("terms_forbid", self.t_terms_forbid), ("terms_not_read", self.t_terms_not_read),
            ("robots_not_read", self.t_robots_not_read), ("method_unknown", self.t_method_unknown),
            ("own_reader", self.t_own_reader), ("category_not_live", self.t_category_not_live),
            ("size_missing", self.t_size_missing), ("price_unclear", self.t_price_unclear),
            ("currency_mismatch", self.t_currency_mismatch), ("brand_unclear", self.t_brand_unclear),
            ("copy_scent", self.t_copy_scent), ("bulk", self.t_bulk), ("not_retail", self.t_not_retail),
        )

    def level(self) -> str:
        method, seen = self.col.method, self.record.offer.price_seen_in
        if method in PAGE_METHODS and seen == "both":
            return "A"
        if method in FEED_METHODS and seen == "feed":
            return "B"
        return "C"


def _fresh(record: Any, now: datetime) -> bool:
    observed = rec.observed_at_of(record)
    return observed is not None and now - observed <= timedelta(seconds=FRESH_SECONDS)


def _confidence(level: str, fresh: bool) -> str:
    parts = (_LEVEL_CONFIDENCE[level], "high" if fresh else "low", MATCH_CONFIDENCE)
    return min(parts, key=_SCALE.index)


def _state(reason: str) -> str:
    if reason in _REFUSED:
        return "refused"
    if reason == "own_reader":
        return "skipped"
    return "held"


def judge(record: Any, facts: FactsSnapshot, registry: Any) -> Verdict:
    """The one verdict of a record against our facts (3.2): the first test that fires."""
    try:
        case = _Case(record, facts, registry)
    except Exception:
        return Verdict(state="held", reason="terms_not_read")
    try:
        case.category = registry.category_of(record)
    except Exception:
        case.category = "unknown"
    try:
        fresh = _fresh(record, facts.now)
    except Exception:
        fresh = False
    for reason, test in case.tests():
        if reason == DOOR_CLOSED:
            word = case.key_hold()
            if word is not None:
                return Verdict(state="held", reason=word, fresh=fresh, category=case.category)
        try:
            fired = bool(test())
        except Exception:
            fired = True
            case.stricter = False
        if fired:
            stricter = case.stricter and reason in ("robots_disallow", "terms_forbid")
            return Verdict(state=_state(reason), reason=reason, fresh=fresh, category=case.category,
                           stricter=stricter)
    try:
        level = case.level()
        variant_id = case.module.variant_key(case.record, case.pid)
        size_ml = case.size.ml  # read inside the try: a reading that raises ends held, never a raise
        if not isinstance(case.pid, str) or not isinstance(variant_id, str):
            raise ValueError("no id")  # never an accepted verdict without both ids
    except Exception:
        return Verdict(state="held", reason="brand_unclear", fresh=fresh, category=case.category)
    return Verdict(state="accepted", reason=_LEVELS[level], level=level, confidence=_confidence(level, fresh),
                   fresh=fresh, category=case.category, product_id=case.pid, variant_id=variant_id,
                   size_ml=size_ml)
