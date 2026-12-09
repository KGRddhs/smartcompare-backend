"""RDR-ZID: the nightly reader for shops on the Zid system (registry mechanism ``zid``).

Called only by scripts/cron_feed_walker.py (its EXTRA_READERS seam), for a selected
row whose fragrance entry has the mechanism ``zid``, AFTER the walker's own host
gates (ToS, a known currency, a robots record), and only while the switch is not
OFF.

ENABLE_FEED_WALKER_ZID (read per call with common.run_mode: once in the walker's
host selection, once per Zid host walk): unset / blank / garbage / false / 0 / no /
off / dry -> OFF (no Zid row selected, this module not imported, today's walk
request for request); true / 1 / yes / on -> DRY (the Zid hosts are walked and
counted, their rows are dropped before the write and their juices enter no ranking,
whatever the walker's own mode); apply -> APPLY (written as the walker's own mode
writes: only when ENABLE_FEED_WALKER is apply and the host's reason is ``ok``).

WHAT IT READS, on the stored robots record's origin only and through the walker's
one polite fetcher (the named agent, today's two request headers, redirects by hand,
the per-URL gate on the first URL and on every hop): the shop's ``/robots.txt``
once, the sitemaps that file declares on the same site (at most MAX_DECLARED), their
child sitemaps (at most MAX_CHILDREN in all, the product children alone when there
are any), and product pages (a path holding one of PRODUCT_MARKERS). From each page
it reads the JSON-LD ``Product`` node and builds rows through the walker's own
guards and builders. Nothing else: no search page, no form, no JSON interface, no
key, no token, no sign-in. An address that fails the gate is dropped with no
request.

A page whose offers hold more than one price, or whose priced offers disagree on
currency or stock, is counted ``zid_multi_offer`` and not written. Price, currency,
stock, sku and GTIN come from the single offer that carries the price.

RULE G, every answer: the walker's own stop rule first (a gate refusal, an address
refusal, 429 or 503, a challenge at any status, any other non-2xx). Only a plain
404 or 410 (GONE) may be read as gone: on the robots file it ends the host
``no_sitemap``, on a sitemap ``zid_sitemap_gone``, on a product page it is counted
``zid_gone`` and skipped, and the GONE_CAP-th one ends the host ``zid_gone_cap``.
Every other stop ends the host at once with the walker's reason; nothing of a
stopped host is written that night. The reader itself asks no address twice in a
run; there is no second try.

THE TWO KNOBS: FEED_WALKER_ZID_DELAY_SECONDS (the wait before every request;
default 10, clamped 2..60; a larger stored crawl delay wins) and
FEED_WALKER_ZID_MAX_REQUESTS (every request of a host in one night counted, the
robots file and the sitemaps included; default 40, clamped 1..200). A shop larger
than one night's window is read over several nights from a day offset.

One INFO line per Zid host (constant format: the host and integers only).
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any, Dict, List, Optional
from urllib.parse import urlsplit

from scripts import kb_seed_common as common

logger = logging.getLogger("cron_feed_walker")

MECHANISM = "zid"
FLAG = "ENABLE_FEED_WALKER_ZID"
DELAY_KNOB = "FEED_WALKER_ZID_DELAY_SECONDS"
BUDGET_KNOB = "FEED_WALKER_ZID_MAX_REQUESTS"
MAX_DECLARED = 3
MAX_CHILDREN = 6
PRODUCT_MARKERS = ("/products/",)
GONE = (404, 410)
GONE_CAP = 3
PREFIX = "[FEED_WALKER]"
SKU_MAX = 128
GRAPH_DEPTH = 3

_LD_BLOCK = re.compile(r"<script\b[^>]*\btype\s*=\s*[\"']?application/ld\+json[\"']?[^>]*>(.*?)</script\s*>",
                       re.IGNORECASE | re.DOTALL)
_META_TAG = re.compile(r"<meta\b[^>]*>", re.IGNORECASE | re.DOTALL)
_ATTR = re.compile(r"([a-zA-Z_:][-a-zA-Z0-9_:.]*)\s*=\s*(?:\"([^\"]*)\"|'([^']*)')", re.DOTALL)
OG_PRICE_KEYS = ("product:price:amount", "product:price:currency", "product:sale_price:amount",
                 "product:sale_price:currency")
GTIN_KEYS = ("gtin13", "gtin12", "gtin8", "gtin")


def delay_seconds() -> float:
    """FEED_WALKER_ZID_DELAY_SECONDS: unset, garbage or <= 0 -> 10; else clamped 2..60."""
    return common.float_knob(DELAY_KNOB, 10.0, 2.0, 60.0)


def max_requests() -> int:
    """FEED_WALKER_ZID_MAX_REQUESTS: unset, garbage or 0 -> 40; else clamped 1..200."""
    return common.int_knob(BUDGET_KNOB, 40, 1, 200)


def _is_english(path: str) -> bool:
    segs = [s for s in path.split("/") if s]
    first = segs[0].lower() if segs else ""
    return first == "en" or first.startswith("en-")


def product_urls(locs: List[str], row: Dict[str, Any], now: Any, bare: str) -> List[str]:
    """The product page URLs among ``locs``: on the same site, no non-product
    marker, a path holding a PRODUCT_MARKERS item, and passing the per-URL gate.
    One URL per product key (an English path wins, else the first seen), sorted
    by key."""
    from app.services import sitemap_discovery_service as sds

    by_key: Dict[str, str] = {}
    for loc in locs:
        if not isinstance(loc, str) or not sds._same_site(loc, bare):
            continue
        low = loc.lower()
        if any(m in low for m in sds._NON_PDP_MARKERS):
            continue
        try:
            path = urlsplit(loc).path
        except ValueError:
            continue
        key = None
        for marker in PRODUCT_MARKERS:
            idx = path.lower().find(marker)
            if idx >= 0:
                key = path[idx + len(marker):].split("/")[0]
                break
        if not key:
            continue
        if common.url_gate(row, loc, now, require_tos=True) is not None:
            continue
        if key not in by_key or (_is_english(path) and not _is_english(urlsplit(by_key[key]).path)):
            by_key[key] = loc
    return [by_key[k] for k in sorted(by_key)]


def window(urls: List[str], slots: int, day: int) -> List[str]:
    """The night's window: every URL when ``slots`` covers them, else ``slots``
    consecutive URLs (wrapping) from ``(day * slots) % len(urls)``."""
    if slots <= 0 or not urls:
        return []
    if slots >= len(urls):
        return list(urls)
    start = (day * slots) % len(urls)
    return [urls[(start + i) % len(urls)] for i in range(slots)]


def _type_is_product(node: Dict[str, Any]) -> bool:
    t = node.get("@type")
    return t == "Product" or (isinstance(t, list) and "Product" in t)


def _find_product(data: Any) -> Optional[Dict[str, Any]]:
    stack = [(data, 0)]
    while stack:
        node, depth = stack.pop(0)
        if isinstance(node, dict):
            if _type_is_product(node):
                return node
            graph = node.get("@graph")
            if depth < GRAPH_DEPTH and isinstance(graph, list):
                stack.extend((g, depth + 1) for g in graph)
        elif isinstance(node, list) and depth < GRAPH_DEPTH:
            stack.extend((g, depth + 1) for g in node)
    return None


def _text(value: Any) -> Optional[str]:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _str_field(offer: Dict[str, Any], keys: Any) -> Optional[str]:
    """The first present non-empty string among ``keys`` of the one offer."""
    for k in keys:
        v = offer.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
    return None


def _offer_price(offer: Dict[str, Any]) -> Any:
    """The offer's price text, None when it names none, or False for an
    AggregateOffer whose low and high prices differ (several prices)."""
    if offer.get("@type") == "AggregateOffer":
        low, high = _text(offer.get("lowPrice")), _text(offer.get("highPrice"))
        return low if (low is not None and low == high) else False
    return _text(offer.get("price"))


def _currency_key(offer: Dict[str, Any]) -> str:
    cur = offer.get("priceCurrency")
    return cur.strip().upper() if isinstance(cur, str) else ""


def parse_product_page(body: Any) -> Optional[Dict[str, Any]]:
    """The first JSON-LD Product node of a page as a flat dict, ``{"name", "multi":
    True}`` when its offers hold more than one price (or its priced offers disagree
    on currency or stock), else None. Every offer field comes from the single
    offer that carries the price. Pure; never raises."""
    try:
        if not isinstance(body, str) or not body:
            return None
        node = None
        for block in _LD_BLOCK.findall(body):
            try:
                data = json.loads(block)
            except Exception:  # noqa: BLE001 - an unreadable block is skipped
                continue
            node = _find_product(data)
            if node is not None:
                break
        if node is None:
            return None
        name = node.get("name")
        if not isinstance(name, str) or not name.strip():
            return None
        name = name.strip()
        raw_brand = node.get("brand")
        if isinstance(raw_brand, dict):
            raw_brand = raw_brand.get("name")
        brand = raw_brand.strip() if isinstance(raw_brand, str) else ""
        category = node.get("category") if isinstance(node.get("category"), str) else ""
        raw_offers = node.get("offers")
        if isinstance(raw_offers, dict):
            offers = [raw_offers]
        elif isinstance(raw_offers, list):
            offers = [o for o in raw_offers if isinstance(o, dict)]
        else:
            offers = []
        priced = []
        for o in offers:
            price_text = _offer_price(o)
            if price_text is False:
                return {"name": name, "multi": True}
            if price_text is not None:
                priced.append((price_text, o))
        if len({p for p, _ in priced}) > 1:
            return {"name": name, "multi": True}
        if len({_currency_key(o) for _, o in priced}) > 1 or len({_stock(o.get("availability"))
                                                                  for _, o in priced}) > 1:
            return {"name": name, "multi": True}
        if priced:
            price, offer = priced[0]
        else:
            price, offer = None, (offers[0] if offers else {})
        currency = offer.get("priceCurrency") if isinstance(offer.get("priceCurrency"), str) else ""
        availability = offer.get("availability") if isinstance(offer.get("availability"), str) else ""
        sku = _str_field(offer, ("sku",))
        sku = sku if sku is not None and 1 <= len(sku) <= SKU_MAX else None
        gtin = _str_field(offer, GTIN_KEYS)
        return {"name": name, "brand": brand, "category": category, "price": price, "currency": currency,
                "availability": availability, "sku": sku, "gtin": gtin, "multi": False}
    except Exception:  # noqa: BLE001 - pure and total
        return None


def og_prices(body: Any) -> Dict[str, str]:
    """The ``content`` of the four OG price tags, attributes in any order, the
    first occurrence of each winning. Pure."""
    out: Dict[str, str] = {}
    if not isinstance(body, str):
        return out
    try:
        for tag in _META_TAG.findall(body):
            attrs: Dict[str, str] = {}
            for m in _ATTR.finditer(tag):
                key = m.group(1).lower()
                if key not in attrs:
                    attrs[key] = m.group(2) if m.group(2) is not None else (m.group(3) or "")
            prop = attrs.get("property", "").strip().lower()
            if prop in OG_PRICE_KEYS and prop not in out and "content" in attrs:
                out[prop] = attrs["content"].strip()
    except Exception:  # noqa: BLE001 - pure and total
        return {}
    return out


def _stock(availability: Any) -> Optional[bool]:
    if not isinstance(availability, str):
        return None
    text = availability.strip()
    if text.endswith("InStock"):
        return True
    if text.endswith("OutOfStock"):
        return False
    return None


def _judge(res: Any, fw: Any) -> str:
    """Rule G: "ok" for a usable 2xx, "gone" for a plain 404 / 410 the walker's
    stop rule called ``bad_feed``, else the walker's stop reason."""
    reason = fw._end_reason(res)
    if reason is None:
        return "ok"
    if reason == "bad_feed" and res.status in GONE:
        return "gone"
    return reason


def _list_amount(body: Any, code: str, amount: float) -> Optional[float]:
    """The higher list price of the OG tags when both OG currencies are the
    offer's, the OG sale amount equals the offer's and the OG price is higher."""
    from app.services import price_service as ps

    og = og_prices(body)
    if (ps._resolve_iso_currency(og.get("product:price:currency")) != code
            or ps._resolve_iso_currency(og.get("product:sale_price:currency")) != code):
        return None
    sale = ps.parse_money(og.get("product:sale_price:amount"), code)
    full = ps.parse_money(og.get("product:price:amount"), code)
    if sale is None or full is None or sale != amount or not full > amount:
        return None
    return full


def _map_page(hw: Any, url: str, res: Any, row_cur: str, fw: Any, observed: Any) -> None:
    """One product page: its JSON-LD Product through the walker's guards and
    builders (one variant, one offer or a sale / list pair)."""
    from app.services import price_service as ps

    kb = common.kb_leaf()
    hw.products += 1
    p = parse_product_page(res.body)
    if p is None:
        hw.bump("zid_no_jsonld")
        return
    if p.get("multi"):
        hw.bump("zid_multi_offer")
        return
    name = p["name"]
    if not fw._guards(hw, name, name + " " + p["category"]):
        return
    code = ps._resolve_iso_currency(p["currency"])
    rung = "page_evidence"
    if code is None:
        code, rung = row_cur, "expected_missing"
    gtin = p["gtin"] if kb.gtin_check_digit_ok(p["gtin"] or "") else None
    pid = fw._product(hw, p["brand"], name, [gtin], observed)
    if pid is None:
        return
    hw.kept += 1
    hw.sample(name, p["brand"])
    ml = ps.extract_size_ml_any(name)
    vid = fw._variant(hw, pid, ml, gtin, p["sku"], observed)
    if vid is None:
        return
    amount = ps.parse_money(p["price"], code)
    if amount is None:
        hw.bump("no_price")
        return
    list_amount = _list_amount(res.body, code, amount)
    offer_url = fw._on_host(kb.canonical_offer_url(res.url or url), hw.host)
    fw._offers(hw, vid, ml, amount, list_amount, code, rung, offer_url, _stock(p["availability"]), observed)


async def walk(hw: Any, fetcher: Any, now: Any, origin: str, row_cur: str, fw: Any) -> None:
    """The Zid walk of one host (spec RDR-ZID 3.3): robots file, declared
    sitemaps, product pages; sets ``hw.reason`` on a stop."""
    from app.services import robots_eval
    from app.services import robots_registry as rr
    from app.services import sitemap_discovery_service as sds

    budget = max_requests()
    delay = max(rr._stored_crawl_delay(hw.row) or 0.0, delay_seconds())
    state = {"used": 0, "sitemaps": 0, "urls": 0, "read": 0}
    seen = set()

    async def get(url: str) -> Optional[Any]:
        """One request through the walker's fetcher (gate on), or None when the
        URL was already requested in this walk or the budget is spent."""
        if url in seen:
            return None
        if state["used"] >= budget:
            hw.bump("zid_budget_spent")
            return None
        seen.add(url)
        state["used"] += 1
        return await fetcher.get(url, hw.row, now, timeout=fw.FEED_TIMEOUT, delay=delay)

    try:
        bare = sds._bare_host(origin)
        res = await get(origin + "/robots.txt")
        if res is None:
            hw.reason = "zid_budget"
            return
        verdict = _judge(res, fw)
        if verdict == "gone":
            hw.reason = "no_sitemap"
            return
        if verdict != "ok":
            hw.reason = verdict
            return
        declared = [u for u in robots_eval.sitemaps(res.body)
                    if sds._same_site(u, bare) and common.url_gate(hw.row, u, now, require_tos=True) is None]
        declared = declared[:MAX_DECLARED]
        if not declared:
            hw.reason = "no_sitemap"
            return
        locs: List[str] = []
        children_taken = 0
        for sitemap_url in declared:
            res = await get(sitemap_url)
            if res is None:
                continue
            state["sitemaps"] += 1
            verdict = _judge(res, fw)
            if verdict == "gone":
                hw.reason = "zid_sitemap_gone"
                return
            if verdict != "ok":
                hw.reason = verdict
                return
            children: List[str] = []
            try:
                found = list(sds._iter_locs(res.body))
            except Exception:  # noqa: BLE001 - an unreadable sitemap lists nothing
                found = []
            for loc in found:
                if loc.lower().endswith(".xml"):
                    if sds._same_site(loc, bare) and common.url_gate(hw.row, loc, now, require_tos=True) is None:
                        children.append(loc)
                else:
                    locs.append(loc)
            product_children = [c for c in children if "product" in c.casefold()]
            if product_children:
                children = product_children
            children = children[:max(MAX_CHILDREN - children_taken, 0)]
            for child in children:
                children_taken += 1
                res = await get(child)
                if res is None:
                    continue
                state["sitemaps"] += 1
                verdict = _judge(res, fw)
                if verdict == "gone":
                    hw.reason = "zid_sitemap_gone"
                    return
                if verdict != "ok":
                    hw.reason = verdict
                    return
                try:
                    locs.extend(loc for loc in sds._iter_locs(res.body) if not loc.lower().endswith(".xml"))
                except Exception:  # noqa: BLE001 - an unreadable sitemap lists nothing
                    pass
        urls = product_urls(locs, hw.row, now, bare)
        state["urls"] = len(urls)
        if not urls:
            hw.reason = "zid_budget" if hw.counts.get("zid_budget_spent", 0) > 0 else "no_product_urls"
            return
        slots = budget - state["used"]
        if slots <= 0:
            hw.reason = "zid_budget"
            hw.counts["zid_unread"] = len(urls)
            return
        todays = window(urls, slots, now.date().toordinal())
        if len(urls) > len(todays):
            hw.counts["zid_unread"] = len(urls) - len(todays)
        for url in todays:
            res = await get(url)
            if res is None:
                continue
            verdict = _judge(res, fw)
            if verdict == "gone":
                hw.bump("zid_gone")
                if hw.counts.get("zid_gone", 0) >= GONE_CAP:
                    hw.reason = "zid_gone_cap"
                    return
                continue
            if verdict != "ok":
                hw.reason = verdict
                return
            hw.pages += 1
            state["read"] += 1
            _map_page(hw, url, res, row_cur, fw, observed=common._now())
    finally:
        logger.info("%s zid host=%s requests=%d sitemaps=%d urls=%d read=%d gone=%d no_jsonld=%d "
                    "multi_offer=%d offers=%d unread=%d budget_spent=%d", PREFIX, hw.host, state["used"],
                    state["sitemaps"], state["urls"], state["read"], hw.counts.get("zid_gone", 0),
                    hw.counts.get("zid_no_jsonld", 0), hw.counts.get("zid_multi_offer", 0),
                    len(hw.offer_rows), hw.counts.get("zid_unread", 0), hw.counts.get("zid_budget_spent", 0))
