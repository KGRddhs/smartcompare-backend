"""IMPORT-1 step 1: the judge of outside product records (a pure function).

``judge(record, facts, registry)`` gives every record exactly one state and one reason: the
first test of REASONS that fires. It reads only the record and the snapshot of our own facts
(no clock, no setting, no network, no store) and never raises: a test whose call raises counts
as that test firing (fail-closed). Our verdict for a host decides; a collector's own refusing
word refuses too, and such a verdict is flagged ``stricter``. App modules are imported inside
the test that needs them. A category module may hold a record under a word of its own declared
hold words at one door (after currency_mismatch, before brand_unclear); any other answer but
none holds the record as brand_unclear. The base module and the perfume module declare none.

The refusal memory is pure too. Every 4xx and 5xx first answer but 404 and 410 is a refusal;
429, 502, 503 and 504 are throttles. A closing of a host key is an interval (open until it is
cleared; no lower end when the time of the refusal is not known); a throttle is a span of marks
of one collector's run, in force for that run and 24 hours after its last mark. Both reach a
record through every form of its host: the chains of its address and of its source host, our
row's host and the stop key. ``RefusalMemory`` gathers them from one file and is bounded.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, Callable, Dict, FrozenSet, Iterable, Mapping, Optional, Tuple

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
NO_REFUSAL_STATUSES = (304, 404, 410)   # with every status below 400: no refusal
THROTTLE_STATUSES = (429, 502, 503, 504)
THROTTLE_HOURS = 24
STOP_KEY = "stop.import.invalid"   # the key of the stop closing: no shop, no row, no alias
MAX_REFUSAL_ENTRIES = 100000   # keys and mark times of one RefusalMemory (read at each count)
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
class Closing:
    """One closing of a host key: open while cleared_at is None; no lower end while opened_at is None."""

    opened_at: Optional[datetime]
    cleared_at: Optional[datetime] = None


@dataclass(frozen=True)
class Throttle:
    """One throttle span of a (host key, collector name): its run, its first and its last mark."""

    run_id: Optional[str]
    marked_at: datetime
    last_marked_at: Optional[datetime] = None   # None: one mark (the span ends at marked_at)


@dataclass(frozen=True)
class FactsSnapshot:
    now: datetime
    by_host: Dict[str, Dict[str, Any]]
    own_reader: FrozenSet[str]
    closings: Mapping[str, Tuple[Closing, ...]] = field(default_factory=dict)
    throttles: Mapping[Tuple[str, Optional[str]], Tuple[Throttle, ...]] = field(default_factory=dict)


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


def build_snapshot(rows: Iterable[Any], now: datetime, own_reader: Iterable[str],
                   closings: Optional[Mapping[str, Tuple[Closing, ...]]] = None,
                   throttles: Optional[Mapping[Tuple[str, Optional[str]], Tuple[Throttle, ...]]] = None
                   ) -> FactsSnapshot:
    by_host = _common().rows_by_host(rows)
    return FactsSnapshot(now=now, by_host=by_host, own_reader=frozenset(own_reader or ()),
                         closings=_aliased(closings or {}, by_host, lambda k: k),
                         throttles=_aliased(throttles or {}, by_host, lambda k: k[0]))


def _alias(key: str, by_host: Dict[str, Dict[str, Any]]) -> str:
    """Across time: the key of TODAY's facts row for a stored key ("" when none or the same)."""
    row = _common().merchant_for_host(by_host, key)
    alias = host_key(row.get("host")) if isinstance(row, dict) else ""
    return alias if alias != key else ""


def _aliased(entries: Mapping[Any, Tuple[Any, ...]], by_host: Dict[str, Dict[str, Any]],
             host_of: Callable[[Any], str]) -> Dict[Any, Tuple[Any, ...]]:
    """Every stored closing or span also under its key's row host as our facts read now."""
    out: Dict[Any, Tuple[Any, ...]] = dict(entries)
    for key, items in entries.items():
        alias = _alias(host_of(key), by_host)
        if alias:
            moved = alias if isinstance(key, str) else (alias,) + tuple(key[1:])
            out[moved] = tuple(out.get(moved, ())) + tuple(items)
    return out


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


def status_kind(status: Any) -> Optional[str]:
    """One first answer as "closing", "throttle" or None; every other 4xx and 5xx closes."""
    if type(status) is str:
        return "closing" if status == rec.STATUS_WORD else None
    if type(status) is not int or status < 400 or status > 599 or status in NO_REFUSAL_STATUSES:
        return None
    return "throttle" if status in THROTTLE_STATUSES else "closing"


def _digits_status(status: Any) -> Any:
    """The bad-line rule's reading of a first status: a text of exactly three ASCII digits
    reads as that number; every other value stays what it is."""
    if type(status) is str and len(status) == 3 and all(c in "0123456789" for c in status):
        return int(status)
    return status


def refusal_kind(record: Any) -> Optional[str]:
    """The refusal a record reports itself: a closing status or a refusal before it closes."""
    col = record.collection
    kind = status_kind(col.first_status)
    before = col.refusals_before
    if kind == "closing" or (type(before) is int and before >= 1):
        return "closing"
    return kind


def has_past_refusal(record: Any) -> bool:
    """Test 1's own half: the collector met a refusal at this host (the name is kept: other code reads it)."""
    return refusal_kind(record) is not None


def host_key(host: Any) -> str:
    """The one form of a host in the refusal memory (deny_hosts.normalize_host: lower case, no port,
    no trailing dot, ONE leading www. dropped; a www host of two labels keeps its www); "" for anything else."""
    from app.services import deny_hosts as dh

    key = dh.normalize_host(host)
    if key and "." not in key and isinstance(host, str):
        kept = dh.normalize_host("a." + host.strip())   # the same rule, the www kept behind a fixed label
        key = kept[2:] if kept.startswith("a.") else key
    return key


def host_chain(host: Any) -> Tuple[str, ...]:
    """The host's key and every parent of it down to its registrable domain (deny_hosts's rule)."""
    from app.services import deny_hosts as dh

    key = host_key(host)
    labels = key.split(".") if key else []
    if len(labels) < 2:
        return (key,) if key else ()
    generic = len(labels) >= 3 and len(labels[-1]) == 2 and labels[-2] in dh._GENERIC_SECOND_LEVELS
    keep = 3 if generic else 2
    return tuple(".".join(labels[i:]) for i in range(len(labels) - keep + 1))


def _decimal(text: Any) -> Optional[Decimal]:
    return Decimal(text) if isinstance(text, str) else None


def hold_words(module: Any) -> Tuple[str, ...]:
    """The hold words a category module declares that the door takes: well formed, outside REASONS."""
    words = getattr(module, "hold_words", ())
    if not isinstance(words, (tuple, list)):
        return ()
    return tuple(w for w in words if type(w) is str and HOLD_WORD_RE.fullmatch(w) and w not in REASONS)


class TooManyRefusals(Exception):
    """The refusal memory passed MAX_REFUSAL_ENTRIES keys and mark times."""


def _spans(times: Iterable[datetime]) -> Tuple[Tuple[datetime, datetime], ...]:
    """Mark times folded into spans: a new span starts past THROTTLE_HOURS after the previous mark."""
    out = []
    first = last = None
    for moment in sorted(times):
        if first is None:
            first = last = moment
        elif moment - last > timedelta(hours=THROTTLE_HOURS):
            out.append((first, last))
            first = last = moment
        else:
            last = moment
    if first is not None:
        out.append((first, last))
    return tuple(out)


class RefusalMemory:
    """The closings and throttle spans one file reports (a reader's first pass builds it).

    Pure: it reads the records, the refusal lines, the refused lines and our rows by host; never a clock,
    a setting or a store. Bounded: at most MAX_REFUSAL_ENTRIES keys and mark times in all, else TooManyRefusals.
    It keeps per closing key the earliest report time, or no lower end once a report without a time stands
    (a count report, a refused line without a readable time); per (key, collector name, run id) the set of
    mark times. A closing or a mark is recorded under host_key of the host and, for a closing, also under
    our row's host key; a mark under our row's host key when we have a row, else under the host's.
    Nothing a file reports is recorded under STOP_KEY.
    """

    def __init__(self, by_host: Dict[str, Dict[str, Any]]) -> None:
        self.by_host = by_host
        self._opened: Dict[str, Optional[datetime]] = {}
        self._marks: Dict[Tuple[str, Optional[str], Optional[str]], set] = {}
        self._entries = 0

    def _count(self) -> None:
        self._entries += 1
        if self._entries > MAX_REFUSAL_ENTRIES:
            raise TooManyRefusals("over the bound of the refusal memory")

    def _keys(self, host: Any) -> Tuple[str, str]:
        """(host_key of the host, host_key of our row's host, or "" when we have no row)."""
        row = _common().merchant_for_host(self.by_host, host) if isinstance(host, str) else None
        return host_key(host), (host_key(row.get("host")) if isinstance(row, dict) else "")

    def _open(self, keys: Iterable[str], opened: Optional[datetime]) -> bool:
        """Open a closing under each key; never under the stop key (no line of a file may close everything).
        True when a key was taken."""
        taken = {k for k in keys if k and k != STOP_KEY}
        for key in taken:
            if key not in self._opened:
                self._count()
                self._opened[key] = opened
            else:
                old = self._opened[key]
                self._opened[key] = None if old is None or opened is None else min(old, opened)
        return bool(taken)

    def _mark(self, key: str, name: Optional[str], run: Optional[str], moment: Optional[datetime]) -> None:
        if not key or key == STOP_KEY:
            return
        if moment is None:  # a mark without a readable time closes the key with no lower end (stricter)
            self._open((key,), None)
            return
        group = (key, name, run)
        times = self._marks.get(group)
        if times is None:
            self._count()
            times = self._marks[group] = set()
        if moment not in times:
            self._count()
            times.add(moment)

    def add_record(self, record: Any) -> None:
        """A record that reports a refusal itself (refusal_kind): a closing or a throttle mark."""
        if host_key(record.source.host) == STOP_KEY:  # a line at the stop key records nothing, under no key
            return
        kind = refusal_kind(record)
        if kind is None:
            return
        own, row_key = self._keys(record.source.host)
        seen = rec.observed_at_of(record)
        if kind == "closing":
            by_status = status_kind(record.collection.first_status) == "closing"
            self._open((own, row_key), seen if by_status else None)  # a count report: no lower end
        else:
            self._mark(row_key or own, record.collector.name, record.collector.run_id, seen)

    def add_refusal_line(self, line: Any) -> None:
        """A refusal line (status_kind of its first_status): it closes, or marks its own collector."""
        if host_key(line.host) == STOP_KEY:  # a line at the stop key records nothing, under no key
            return
        kind = status_kind(line.first_status)
        if kind is None:
            return
        own, row_key = self._keys(line.host)
        moment = rec.parse_utc(line.observed_at)
        if kind == "closing":
            self._open((own, row_key), moment)
        else:
            self._mark(row_key or own, line.collector.name, line.collector.run_id, moment)

    def add_bad_line(self, obj: Any, timed: bool = True) -> bool:
        """The bad-line rule: a refused line that still says a refusal closes its host for every collector
        and never marks a throttle (its collector name is not trusted). A line that carries the key
        `refusal` always closes, whatever the key holds or its status says; another line closes when it
        reports a refusal status or a count. The time rule is a well-formed line's: with the status the
        refusal object's own first_status when it holds one, else the collection's, and the count
        collection.refusals_before of 1 or more, the closing opens at the line's time when the status is
        a closing or there is no count, that time reads and timed is True; else with no lower end
        (timed=False: a line refused for a time in the future). It records under the host's own key; the
        snapshot's alias carries the closing to the key of the row we know the host as, so it reaches as
        far as a well-formed line's. True when it opened."""
        if not isinstance(obj, dict):
            return False
        carries = rec.REFUSAL_KEY in obj
        inner = obj.get(rec.REFUSAL_KEY) if isinstance(obj.get(rec.REFUSAL_KEY), dict) else {}
        source = obj.get("source") if isinstance(obj.get("source"), dict) else {}
        col = obj.get("collection") if isinstance(obj.get("collection"), dict) else {}
        before = col.get("refusals_before")
        count = type(before) is int and before >= 1
        if carries:  # it always opens, whatever the key holds or its status says
            host = inner.get("host") if inner.get("host") is not None else source.get("host")
            seen = inner.get("observed_at") if inner.get("observed_at") is not None else col.get("observed_at")
            status = _digits_status(inner.get("first_status", col.get("first_status")))
            by_time = status_kind(status) == "closing" or not count  # a count: no lower end
        else:
            kind = status_kind(_digits_status(col.get("first_status")))
            if kind is None and not count:
                return False
            by_time = kind == "closing" or (kind == "throttle" and not count)  # a count: no lower end
            host, seen = source.get("host"), col.get("observed_at")
        if not rec._host(host):
            return False
        opened = rec.parse_utc(seen) if by_time and timed else None
        return self._open((host_key(host),), opened)

    def closings(self, known: Optional[Mapping[str, Tuple[Closing, ...]]] = None
                 ) -> Dict[str, Tuple[Closing, ...]]:
        """The closings already known, and one open Closing per key this file reports."""
        out = {key: tuple(items) for key, items in dict(known or {}).items()}
        for key, opened in self._opened.items():
            out[key] = out.get(key, ()) + (Closing(opened),)
        return out

    def throttles(self, known: Optional[Mapping[Tuple[str, Optional[str]], Tuple[Throttle, ...]]] = None
                  ) -> Dict[Tuple[str, Optional[str]], Tuple[Throttle, ...]]:
        """The spans already known, and the spans of this file's marks, per (key, collector name)."""
        out = {key: tuple(items) for key, items in dict(known or {}).items()}
        for (key, name, run), times in self._marks.items():
            spans = tuple(Throttle(run, first, last if last != first else None)
                          for first, last in _spans(times))
            out[(key, name)] = out.get((key, name), ()) + spans
        return out

    def new_closing_keys(self, known: Optional[Mapping[str, Tuple[Closing, ...]]] = None) -> FrozenSet[str]:
        """The keys this file closes that had no open closing in known."""
        known = known or {}
        return frozenset(key for key in self._opened
                         if not any(c.cleared_at is None for c in known.get(key, ())))

    def new_throttle_keys(self, known: Any = None) -> FrozenSet[Tuple[str, Optional[str]]]:
        """The (key, collector name) pairs this file marks."""
        return frozenset((key, name) for key, name, _run in self._marks)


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
        from app.services.robots_linear import _match_len_linear

        return not jw.rules_allow(rules.get("qarenbot"), self.url, match_len=_match_len_linear) or not jw.rules_allow(
            rules.get("star"), self.url, match_len=_match_len_linear)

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

    def memory_keys(self) -> FrozenSet[str]:
        """The keys under which a refusal reaches this record: the address's and the source host's chains,
        the row's host and the stop key."""
        keys = set(host_chain(rec._url_host(self.url))) | set(host_chain(self.record.source.host))
        row_host = self.row.get("host") if self.row is not None else None
        if isinstance(row_host, str) and host_key(row_host):
            keys.add(host_key(row_host))
        keys.add(STOP_KEY)
        return frozenset(keys)

    def _closed_by_memory(self) -> bool:
        closings = self.facts.closings
        if not closings:
            return False
        seen = rec.observed_at_of(self.record)
        for key in self.memory_keys():
            for closing in closings.get(key, ()):
                if closing.cleared_at is None or seen is None:
                    return True
                if (closing.opened_at is None or closing.opened_at <= seen) and seen <= closing.cleared_at:
                    return True
        return False

    def _throttled(self) -> bool:
        throttles = self.facts.throttles
        if not throttles:
            return False
        name = self.record.collector.name
        run = self.record.collector.run_id
        seen = rec.observed_at_of(self.record)
        for key in self.memory_keys():
            for mark in throttles.get((key, name), ()):
                if run is not None and mark.run_id == run:
                    return True
                if seen is None:
                    return True
                last = mark.last_marked_at or mark.marked_at
                if mark.marked_at <= seen <= last + timedelta(hours=THROTTLE_HOURS):
                    return True
        return False

    def t_past_refusal(self) -> bool:
        return has_past_refusal(self.record) or self._throttled()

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
        if self._closed_by_memory():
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
        named = isinstance(self.category, str) and self.category in rec.CATEGORY_FIELDS
        if named and self.category not in OWN_READER_CATEGORIES:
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
