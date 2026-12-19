"""S81-G2 shared helpers for the three off-clock KB jobs (S81-16, D09, D11).

Only the standard library is imported at module top: every app import is lazy,
inside the function that needs it, so an entry script whose flag is OFF loads
nothing of the app (no client, no SDK, no settings, no dotenv). What lives here:

- the mode idiom shared by the three flags (``run_mode`` / ``cli_mode``);
- the defensive integer / float knob parsers (the robots_registry shape);
- the paged ``kb_merchants`` read and the per-host row lookup;
- ``url_gate``: the fail-closed per-URL rule over the PERSISTED robots record
  (deny list, live status, optional ToS, the record's own origin, then
  ``jsonld_widen.rating_host_allowed``);
- ``PoliteFetcher``: the robots registry's politeness, named headers, no blind
  redirect following, the SSRF validator on every hop and the 3,000,000 cap;
- ``KbWriter``: service-role writes of S81-14 builder outputs only
  (insert-ignore; the offer re-observation update of KB_OFFER_UPSERT_SET; the
  kb_gaps last_seen-only re-discovery update).

The six KB table names below are the only kb_* relation literals of G2 and
``kb_leaf`` is the only importer of the S81-14 leaf (tests/test_s81_kb_schema.py
E1 / E2 key both by exact line).
"""
from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import re
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, Iterable, List, NamedTuple, Optional, Sequence
from urllib.parse import urlsplit

logger = logging.getLogger("kb_seed_common")

MODE_OFF = "off"
MODE_DRY = "dry"
MODE_APPLY = "apply"
_TRUTHY = ("true", "1", "yes", "on")

READ_COLUMNS = "host,status,deny,blocked_reason,registry,robots,challenge,tos,currency_hint,country,platform,updated_at"
PAGE_SIZE = 500
MAX_PAGES = 200
WRITE_BATCH = 100
MAX_BODY_CHARS = 3_000_000

KB_PRODUCTS_TABLE = "kb_products"
KB_VARIANTS_TABLE = "kb_variants"
KB_OFFERS_TABLE = "kb_offers"
KB_SPECS_TABLE = "kb_specs"
KB_GAPS_TABLE = "kb_gaps"
KB_BRANDS_TABLE = "kb_brands"
LLM_SPEND_LEDGER_TABLE = "llm_spend_ledger"

#: Every reason ``url_gate`` can return (in the order the gate checks them).
GATE_REASONS = ("bad_url", "denied", "no_row", "not_live", "tos", "no_record", "origin", "robots")

_ISO3 = re.compile(r"^[A-Z]{3}$")


# ---------------------------------------------------------------------------
# mode and knobs (read per call, never memoised)
# ---------------------------------------------------------------------------

def run_mode(flag_name: str) -> str:
    """off | dry | apply for ``flag_name``; the FIRST statement reads the variable.

    The exact word ``apply`` (strip + lower) writes; the house truthy set is the
    DRY RUN; everything else (unset, blank, garbage, false, 0, no, off, dry) is
    OFF, so a stray truthy value can never write.
    """
    raw = os.getenv(flag_name, "false").strip().lower()
    if raw == MODE_APPLY:
        return MODE_APPLY
    if raw in _TRUTHY:
        return MODE_DRY
    return MODE_OFF


def cli_mode(mode: str, dry_run: bool) -> str:
    """A CLI ``--dry-run`` downgrades apply to dry; it never upgrades off."""
    return MODE_DRY if (mode == MODE_APPLY and dry_run) else mode


def house_flag(flag_name: str) -> bool:
    """The house boolean idiom (a sub-flag such as ENABLE_CC_CDX)."""
    return os.getenv(flag_name, "false").strip().lower() in _TRUTHY


def _knob_value(name: str) -> Optional[float]:
    """A finite, non-negative number, else None (unset / blank / garbage / inf /
    nan / negative)."""
    raw = os.getenv(name)
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None
    try:
        value = float(text)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(value) or value < 0:
        return None
    return value


def int_knob(name: str, default: int, low: int, high: int) -> int:
    """The robots_registry ``_int_knob`` shape: unusable -> ``default``; 0 ->
    ``default`` unless the clamp admits 0 (``low == 0``); else clamped to
    ``low..high``."""
    value = _knob_value(name)
    if value is None or (value == 0 and low > 0):
        return default
    return min(max(int(value), low), high)


def float_knob(name: str, default: float, low: float, high: float) -> float:
    """Unusable or <= 0 -> ``default``; else clamped to ``low..high``."""
    value = _knob_value(name)
    if value is None or value <= 0:
        return default
    return min(max(float(value), low), high)


# ---------------------------------------------------------------------------
# seams (module attributes the entries read at call time)
# ---------------------------------------------------------------------------

def _admin_client() -> Any:
    from app.services import database_service

    return database_service.get_admin_supabase_client()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def kb_leaf() -> Any:
    from app.services import kb_service as _kb
    return _kb


def bump(counts: Dict[str, int], key: str, by: int = 1) -> None:
    counts[key] = counts.get(key, 0) + by


def log_counts(prefix: str, counts: Dict[str, Any]) -> None:
    """One INFO line of sorted ``name=<int>`` pairs (ints only, never a value)."""
    parts = " ".join("%s=%d" % (k, int(v)) for k, v in sorted(counts.items()))
    logger.info("%s totals %s", prefix, parts)


def write_report(path: Optional[str], report: Any) -> None:
    """The --report file: ASCII JSON, LF, sorted keys (no-op without a path)."""
    if not path:
        return
    with open(path, "w", encoding="ascii", newline="\n") as fh:
        json.dump(report, fh, ensure_ascii=True, indent=1, sort_keys=True)


def resolve_client(client: Any, prefix: str) -> Any:
    """The injected client, else the service-role client; None (logged at
    WARNING with the exception type only) when none can be built."""
    try:
        client = client if client is not None else _admin_client()
        if client is None:
            raise RuntimeError("no client")
        return client
    except Exception as exc:  # noqa: BLE001 - a missing client ends the run quietly
        logger.warning("%s no service-role client (%s)", prefix, type(exc).__name__)
        return None


# ---------------------------------------------------------------------------
# kb_merchants
# ---------------------------------------------------------------------------

def read_merchant_rows(client: Any) -> List[Dict[str, Any]]:
    """Every kb_merchants row: pages of PAGE_SIZE ordered by host until a short
    page (at most MAX_PAGES pages). A page that is not a list raises TypeError."""
    from app.services import merchant_registry as _mr

    rows: List[Dict[str, Any]] = []
    for page in range(MAX_PAGES):
        start = page * PAGE_SIZE
        resp = (client.table(_mr.KB_MERCHANTS_TABLE).select(READ_COLUMNS).order("host")
                .range(start, start + PAGE_SIZE - 1).execute())
        data = getattr(resp, "data", None)
        if not isinstance(data, list):
            raise TypeError("kb_merchants page is not a list")
        rows.extend(r for r in data if isinstance(r, dict))
        if len(data) < PAGE_SIZE:
            break
    return rows


def rows_by_host(rows: Iterable[Any]) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    for row in rows or []:
        if isinstance(row, dict) and isinstance(row.get("host"), str):
            out[row["host"].strip().lower()] = row
    return out


def merchant_for_host(by_host: Dict[str, Dict[str, Any]], host: Any) -> Optional[Dict[str, Any]]:
    """The exact host's row, else the row of the longest registry host that
    ``host`` is a subdomain of; None when nothing matches."""
    if not isinstance(host, str) or not host:
        return None
    h = host.strip().lower().rstrip(".")
    if h in by_host:
        return by_host[h]
    best_key: Optional[str] = None
    for key in by_host:
        if h.endswith("." + key) and (best_key is None or len(key) > len(best_key)):
            best_key = key
    return by_host[best_key] if best_key is not None else None


def registry_entries(row: Any) -> List[Dict[str, Any]]:
    """The row's registry entries sorted by ``order`` (entries without an int
    order last)."""
    reg = row.get("registry") if isinstance(row, dict) else None
    if not isinstance(reg, list):
        return []
    return sorted((e for e in reg if isinstance(e, dict)),
                  key=lambda e: e.get("order") if isinstance(e.get("order"), int) else 10 ** 9)


def row_currency(row: Any) -> Optional[str]:
    """``currency_hint`` (ISO-3), else the FIRST registry entry's ISO-3 currency,
    else None: never a default."""
    if not isinstance(row, dict):
        return None
    hint = row.get("currency_hint")
    if isinstance(hint, str) and _ISO3.match(hint.strip()):
        return hint.strip()
    entries = registry_entries(row)
    if entries:
        cur = entries[0].get("currency")
        if isinstance(cur, str) and _ISO3.match(cur.strip()):
            return cur.strip()
    return None


def url_gate(row: Any, url: Any, now: Any, *, require_tos: bool = False) -> Optional[str]:
    """None when ``url`` may be fetched under ``row``'s persisted robots record,
    else one of GATE_REASONS. Fail-closed: it never raises (an error is
    ``bad_url``)."""
    try:
        if not isinstance(url, str):
            return "bad_url"
        parts = urlsplit(url.strip())
        if parts.scheme not in ("http", "https") or not parts.hostname:
            return "bad_url"
        from app.services import deny_hosts as _dh
        from app.services import jsonld_widen as _jw
        from app.services import robots_registry as _rr

        if _dh.is_denied_url(url):
            return "denied"
        if not isinstance(row, dict):
            return "no_row"
        if row.get("deny"):
            return "denied"
        if row.get("status") != "live":
            return "not_live"
        if require_tos:
            tos = row.get("tos")
            if not isinstance(tos, dict) or tos.get("verdict") != "allowed":
                return "tos"
        robots = row.get("robots")
        if not isinstance(robots, dict) or not robots.get("origin"):
            return "no_record"
        if robots.get("origin") != _rr._origin_of(url):
            return "origin"
        entry = {k: row.get(k) for k in ("status", "deny", "robots", "challenge")}
        if not _jw.rating_host_allowed(entry, url, now):
            return "robots"
        return None
    except Exception:  # noqa: BLE001 - fail-closed
        return "bad_url"


# ---------------------------------------------------------------------------
# polite fetch (the robots registry's emitter, politeness and hop rules)
# ---------------------------------------------------------------------------

class FetchResult(NamedTuple):
    status: Optional[int]
    headers: Any
    body: str
    url: str
    refused: Optional[str]
    gate: Optional[str]


def _also_allows(also: Any, url: str) -> bool:
    """An extra per-URL predicate of a caller: True only when it answers True; an
    error refuses (fail-closed)."""
    try:
        return also(url) is True
    except Exception:  # noqa: BLE001 - a failing predicate never allows
        return False


class PoliteFetcher:
    """One run's sequential fetcher over robots_registry: ``Politeness`` (the
    stored crawl delay per host), the named request headers of
    ``default_fetch``, ``allow_redirects=False`` with each hop followed by
    ``_fetch_following`` only after the SSRF validator passes it and, with
    ``gate``, the per-URL robots gate on the first URL and on every hop.
    ``also``, an optional predicate, is asked with the gate on the first URL and on
    every hop; unset changes nothing."""

    def __init__(self, fetch: Any = None, validate: Any = None, sleep: Any = None,
                 require_tos: bool = False) -> None:
        from app.services import robots_registry as _rr

        self._rr = _rr
        self._fetch = fetch if fetch is not None else _rr.default_fetch
        self._validate = validate if validate is not None else _rr.default_validate
        self._polite = _rr.Politeness(sleep if sleep is not None else asyncio.sleep)
        self.require_tos = require_tos
        self.requests = 0

    def _may(self, row: Any, now: Any) -> Any:
        def may(u: str) -> bool:
            return url_gate(row, u, now, require_tos=self.require_tos) is None
        return may

    def _may_also(self, row: Any, now: Any, also: Any) -> Any:
        def may(u: str) -> bool:
            return url_gate(row, u, now, require_tos=self.require_tos) is None and _also_allows(also, u)
        return may

    async def get(self, url: str, row: Any = None, now: Any = None, *, gate: bool = True,
                  timeout: float = 20.0, delay: Any = None, also: Any = None) -> FetchResult:
        may = None
        if gate:
            reason = url_gate(row, url, now, require_tos=self.require_tos)
            if reason is None and also is not None and not _also_allows(also, url): reason = "robots"
            if reason is not None:
                return FetchResult(None, {}, "", url, "gate", reason)
            may = self._may(row, now) if also is None else self._may_also(row, now, also)
        if delay is None and isinstance(row, dict):
            delay = self._rr._stored_crawl_delay(row)
        self.requests += 1
        res = await self._rr._fetch_following(url, self._fetch, self._validate, self._polite, delay,
                                              timeout, may_fetch=may)
        body = res.body[:MAX_BODY_CHARS] if isinstance(res.body, str) else ""
        return FetchResult(res.status, res.headers, body, res.url, res.refused, None)


def ok_status(status: Any) -> bool:
    return isinstance(status, int) and 200 <= status < 300


# ---------------------------------------------------------------------------
# the KB writer (S81-14 builder outputs only, service role)
# ---------------------------------------------------------------------------

def _norm(value: Any) -> str:
    """A comparable text form of a key column (12.50 == 12.5)."""
    if isinstance(value, (int, float, str)) and not isinstance(value, bool):
        try:
            return str(Decimal(str(value)).normalize())
        except (InvalidOperation, ValueError):
            return str(value)
    return str(value)


#: INC-SEEN: the offer writer's switch, read once per run (when the run builds its KbWriter). Off: the
#: re-observation update as before. Dry (a truthy value): the same writes, plus one read per merchant and
#: SEEN_READ_BATCH re-observations that counts the updates that would move a time back or that the seen-order
#: check would refuse. Apply: an update touches a row only when its stored last_seen is not later than the
#: new one, a later row of a key the call inserted is sent to that update, and one refused row is counted and
#: never ends the call, until SEEN_FAIL_RUN in a row (INC-SEENb).
OFFER_SEEN_FLAG = "ENABLE_KB_OFFER_SEEN_GUARD"
OFFER_SEEN_PREFIX = "[KB_WRITER]"
OFFER_SEEN_KEYS = ("reobserved", "repeat", "updated", "stale", "back", "before_first", "unread", "failed", "lost")
SEEN_READ_BATCH = 25
#: INC-SEENb: under apply, this many failed offer updates IN A ROW on one writer, in one call or across
#: its calls, end the call in which the last of them falls: no further update of that call is sent and
#: that failure's own error is raised, so the caller's own handler acts as for any raising write. Only a
#: touched, stale or unread answer sets the count back to 0 (not the end of a call, not the raise), so
#: while the store keeps failing every later call ends at its first failed update. Off and the
#: count-only mode never touch the count. app/services/kb_ingest.py holds the same number.
SEEN_FAIL_RUN = 5


def offer_seen_mode() -> str:
    """INC-SEEN: off | dry | apply of OFFER_SEEN_FLAG (run_mode's table)."""
    return run_mode(OFFER_SEEN_FLAG)


def seen_at(value: Any) -> Optional[datetime]:
    """INC-SEEN: an aware time from a stored or builder time text, else None."""
    if not isinstance(value, str):
        return None
    try:
        moment = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo is not None else None


def seen_utc(moment: Optional[datetime]) -> Optional[str]:
    """INC-SEEN: the filter's time text, UTC with microseconds and 'Z' (an equal time compares equal)."""
    if moment is None:
        return None
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


class KbWriter:
    """Insert-ignore writes of builder outputs; a row whose key set is not the
    builder's exact key set is counted ``not_built`` and never sent."""

    def __init__(self, client: Any, seen_mode: Optional[str] = None) -> None:
        self.client = client
        self.counts: Counter = Counter()
        self.seen_mode = offer_seen_mode() if seen_mode is None else seen_mode
        self.seen_fail_run = 0  # INC-SEENb: failed offer updates in a row under apply, across calls

    def _built(self, table: str, rows: Sequence[Any]) -> List[Dict[str, Any]]:
        keys = set(kb_leaf().KB_BUILDER_KEYS[table])
        out = []
        for row in rows:
            if isinstance(row, dict) and set(row) == keys:
                out.append(row)
            else:
                self.counts["not_built"] += 1
        return out

    def _send(self, table: str, built: Sequence[Dict[str, Any]], on_conflict: str) -> List[Dict[str, Any]]:
        inserted: List[Dict[str, Any]] = []
        for i in range(0, len(built), WRITE_BATCH):
            batch = list(built[i:i + WRITE_BATCH])
            resp = (self.client.table(table)
                    .upsert(batch, on_conflict=on_conflict, ignore_duplicates=True).execute())
            data = getattr(resp, "data", None)
            if isinstance(data, list):
                inserted.extend(r for r in data if isinstance(r, dict))
            self.counts[table + "_sent"] += len(batch)
        return inserted

    def upsert(self, table: str, rows: Sequence[Any], on_conflict: str) -> List[Dict[str, Any]]:
        return self._send(table, self._built(table, rows), on_conflict)

    def products(self, rows: Sequence[Any]) -> List[Dict[str, Any]]:
        return self.upsert(KB_PRODUCTS_TABLE, rows, "id")

    def variants(self, rows: Sequence[Any]) -> List[Dict[str, Any]]:
        return self.upsert(KB_VARIANTS_TABLE, rows, "id")

    def specs(self, rows: Sequence[Any]) -> List[Dict[str, Any]]:
        return self.upsert(KB_SPECS_TABLE, rows, "product_id,field,lang")

    def offers(self, rows: Sequence[Any]) -> int:
        """Insert-ignore on the observation key; every row the insert did not
        return is a re-observation: ONE update of the KB_OFFER_UPSERT_SET columns
        (never captured_at / first_seen) per row. Returns the update count.
        INC-SEEN: dry and apply as OFFER_SEEN_FLAG says."""
        kb = kb_leaf()
        key_cols = kb.KB_OFFER_OBSERVATION_KEY
        built = self._built(KB_OFFERS_TABLE, rows)
        inserted = self._send(KB_OFFERS_TABLE, built, ",".join(key_cols))
        seen = {tuple(_norm(r.get(c)) for c in key_cols) for r in inserted}
        if self.seen_mode not in (MODE_DRY, MODE_APPLY):
            updates = 0
            for row in built:
                if tuple(_norm(row.get(c)) for c in key_cols) in seen:
                    continue
                query = self.client.table(KB_OFFERS_TABLE).update({k: row[k] for k in kb.KB_OFFER_UPSERT_SET})
                for col in key_cols:
                    query = query.eq(col, row[col])
                query.execute()
                updates += 1
            self.counts["offer_updates"] += updates
            return updates
        return self._offers_seen(kb, key_cols, built, seen)

    def _offers_seen(self, kb: Any, key_cols: Sequence[str], built: List[Dict[str, Any]], seen: set) -> int:
        """INC-SEEN dry / apply (OFFER_SEEN_FLAG). Returns the rows updated. An update answer that carries no
        rows at all is counted unread, never as zero touched."""
        tally = dict.fromkeys(OFFER_SEEN_KEYS, 0)
        apply = self.seen_mode == MODE_APPLY
        first: set = set()
        reobserved: List[Dict[str, Any]] = []
        for row in built:
            key = tuple(_norm(row.get(c)) for c in key_cols)
            if key in seen:
                if key not in first:
                    first.add(key)
                    continue
                tally["repeat"] += 1
                if not apply:
                    continue
            reobserved.append(row)
        tally["reobserved"] = len(reobserved)
        if not apply:
            self._seen_probe(key_cols, reobserved, tally)
        sent = 0
        at_bound = False
        try:
            for row in reobserved:
                query = self.client.table(KB_OFFERS_TABLE).update({k: row[k] for k in kb.KB_OFFER_UPSERT_SET})
                for col in key_cols:
                    query = query.eq(col, row[col])
                sent += 1
                if not apply:
                    query.execute()
                    tally["updated"] += 1
                    continue
                try:
                    stamp = seen_utc(seen_at(row.get("last_seen")))
                    if stamp is None:
                        raise ValueError("offer last_seen is not an aware time")
                    resp = query.lte("last_seen", stamp).execute()
                except Exception as exc:  # noqa: BLE001 - one refused row never ends the writer's call, until SEEN_FAIL_RUN in a row (INC-SEEN)
                    tally["failed"] += 1
                    logger.warning("%s offer_update_failed (%s)", OFFER_SEEN_PREFIX, type(exc).__name__)
                    self.seen_fail_run += 1
                    if self.seen_fail_run >= SEEN_FAIL_RUN:
                        at_bound = True
                        raise
                    continue
                data = getattr(resp, "data", None)
                self.seen_fail_run = 0
                if data is None:
                    tally["unread"] += 1
                elif data:
                    tally["updated"] += 1
                else:
                    tally["stale"] += 1
        except Exception:
            if not at_bound:  # the bound's own failure is counted already
                tally["failed"] += 1
            tally["lost"] = len(reobserved) - sent
            raise
        finally:
            if apply:
                self.counts["offer_updates"] += tally["updated"]
                self.counts["offer_stale"] += tally["stale"]
                self.counts["offer_failed"] += tally["failed"]
            if tally["reobserved"] or tally["repeat"]:
                logger.info("%s offer_seen mode=%s reobserved=%d repeat=%d updated=%d stale=%d back=%d "
                            "before_first=%d unread=%d failed=%d lost=%d", OFFER_SEEN_PREFIX, self.seen_mode,
                            *[tally[k] for k in OFFER_SEEN_KEYS])
        if not apply:
            self.counts["offer_updates"] += tally["updated"]
        return tally["updated"]

    def _seen_probe(self, key_cols: Sequence[str], reobserved: List[Dict[str, Any]], tally: Dict[str, int]) -> None:
        """INC-SEEN dry: per merchant and SEEN_READ_BATCH chunk ONE read of the stored times later than the
        chunk's oldest new time; counts before_first and back; a read that raises or answers no list counts
        its chunk unread."""
        columns = ",".join(tuple(key_cols) + ("first_seen", "last_seen"))
        by_merchant: Dict[str, List[Dict[str, Any]]] = {}
        for row in reobserved:
            by_merchant.setdefault(str(row.get("merchant_id")), []).append(row)
        for merchant in sorted(by_merchant):
            group = by_merchant[merchant]
            for i in range(0, len(group), SEEN_READ_BATCH):
                chunk = group[i:i + SEEN_READ_BATCH]
                times = [seen_at(r.get("last_seen")) for r in chunk]
                if None in times:
                    tally["unread"] += len(chunk)
                    continue
                try:
                    resp = (self.client.table(KB_OFFERS_TABLE).select(columns).eq("merchant_id", merchant)
                            .in_("variant_id", sorted({str(r.get("variant_id")) for r in chunk}))
                            .gt("last_seen", seen_utc(min(times))).execute())
                except Exception:  # noqa: BLE001 - the dry read never changes a write
                    tally["unread"] += len(chunk)
                    continue
                data = getattr(resp, "data", None)
                if not isinstance(data, list):
                    tally["unread"] += len(chunk)
                    continue
                stored = {tuple(_norm(s.get(c)) for c in key_cols): s for s in data if isinstance(s, dict)}
                for row, new in zip(chunk, times):
                    old = stored.get(tuple(_norm(row.get(c)) for c in key_cols))
                    if old is None:
                        continue
                    first, last = seen_at(old.get("first_seen")), seen_at(old.get("last_seen"))
                    if first is not None and first > new:
                        tally["before_first"] += 1
                    elif last is not None and last > new:
                        tally["back"] += 1

    def gaps(self, rows: Sequence[Any]) -> int:
        """Insert-ignore on (product_key, field); a re-discovery updates
        last_seen ONLY (state, source_hint and demand_count never move)."""
        built = self._built(KB_GAPS_TABLE, rows)
        inserted = self._send(KB_GAPS_TABLE, built, "product_key,field")
        seen = {(r.get("product_key"), r.get("field")) for r in inserted}
        updates = 0
        for row in built:
            if (row["product_key"], row["field"]) in seen:
                continue
            (self.client.table(KB_GAPS_TABLE).update({"last_seen": row["last_seen"]})
             .eq("product_key", row["product_key"]).eq("field", row["field"]).execute())
            updates += 1
        self.counts["gap_updates"] += updates
        return updates

    def brands(self, rows: Sequence[Any]) -> int:
        """S81-16b: insert-ignore on qid; each built row the insert did not return
        and whose source is 'wikidata' gets ONE update of KB_BRAND_UPSERT_SET,
        filtered on qid AND source = 'wikidata' (an 'operator' row never moves).
        No delete, no select. ``brand_updates`` counts the update calls made
        (an attempt is counted once its call returns; not the rows changed).
        Returns that count."""
        kb = kb_leaf()
        built = self._built(KB_BRANDS_TABLE, rows)
        inserted = self._send(KB_BRANDS_TABLE, built, "qid")
        seen = {r.get("qid") for r in inserted}
        updates = 0
        for row in built:
            if row["qid"] in seen or row["source"] != "wikidata":
                continue
            (self.client.table(KB_BRANDS_TABLE).update({k: row[k] for k in kb.KB_BRAND_UPSERT_SET})
             .eq("qid", row["qid"]).eq("source", "wikidata").execute())
            updates += 1
            self.counts["brand_updates"] += 1
        return updates

    def ledger(self, row: Dict[str, Any]) -> None:
        self.client.table(LLM_SPEND_LEDGER_TABLE).insert(row).execute()
