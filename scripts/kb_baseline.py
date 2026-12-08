"""CK1 BASELINE CHECKS: sixteen log-only counts over the product store.

Sub-switch ENABLE_KB_BASELINE_CHECKS of ENABLE_KB_COVERAGE_ROLLUP (house idiom), read
once by scripts/cron_kb_coverage.py after its totals line on the DRY or APPLY path;
unset, nothing here is imported or read. ``run_baseline`` reads each relation once in
pages (select, order, range, execute only), computes the checks in Python and logs
one INFO line per value: ``[KB_BASELINE] check=<name> value=<int> n=<int>`` (plus
`` partial=1`` when a read it depends on was cut or failed), then one totals line.
COUNTS ONLY: a check name and two integers, never a brand, a name, an id, a host or
an address; a failure logs the exception type name only. It writes nothing, holds
no Redis, fetches from no shop and never raises into the job.

The checks follow the T4 checklist with its review's fixes, the crude key of INPUTS
3 and the market codes of R0 (spec CK1 section 3.4). Merge losers named in the
redirect table of migration 056 (one hop) are left out of the duplicate checks
C1 and C3; while that relation cannot be read, C1 to C3 run without the exclusion
and carry ``partial=1`` after one WARNING.

Only the standard library and scripts.kb_seed_common are imported at module top;
the deny list is imported inside ``walked_hosts`` and the product-id leaf is reached
through ``common.kb_leaf()`` at call time.
"""
from __future__ import annotations

import logging
import re
import statistics
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

import scripts.kb_seed_common as common

logger = logging.getLogger("kb_baseline")

BASELINE_FLAG = "ENABLE_KB_BASELINE_CHECKS"
PREFIX = "[KB_BASELINE]"
SHARE_PLACES = 4

#: CK0a (migration 056): one row per merged-away product; its primary key names the loser.
KB_PRODUCT_REDIRECTS_TABLE = "kb_product_redirects"
REDIRECT_FROM_COLUMN = "from_product_id"

#: T4 rule 17: a walked shop with no offer seen for this long is silent.
SILENT_HOURS = 36

#: Copies of scripts/cron_feed_walker.py FEED_MECHANISMS, READERS and _ISO2 (CONTROL K3, K6).
FEED_MECHANISMS = ("shopify", "woo_store_json", "magento_graphql", "salla_api", "algolia", "rest_json", "occ_rest")
READERS = ("shopify", "woo_store_json")
_ISO2 = re.compile(r"[A-Z]{2}")

#: Copy of the deny list's generic second levels (CONTROL K7; used by C5b only).
GENERIC_SECOND_LEVELS = frozenset({"com", "co", "net", "org", "ac", "gov", "edu", "or", "ne", "go"})

#: The stored market / currency pairs (R0); any other market counts market_unknown.
MARKET_CURRENCY = {"BH": "BHD", "QA": "QAR", "KW": "KWD", "OM": "OMR"}

#: Copy of the price module's three-decimal currency set (CONTROL K3).
THREE_DECIMAL = frozenset({"BHD", "OMR", "KWD", "JOD", "TND", "LYD", "IQD"})

#: T4 rule 21: the modified z-score cut, its minimum group and the MAD scale constant.
OUTLIER_Z = 3.5
OUTLIER_MIN_ROWS = 3
MAD_SCALE = 0.6745

#: C1: the words the crude key drops (PROPOSAL, frozen at the build gate).
CONCENTRATION_WORDS = ("edp", "edt", "edc", "eau", "de", "du", "parfum", "toilette", "cologne", "extrait", "fraiche")

#: C9: "within one read" (PROPOSAL, frozen at the build gate).
SAME_READ_SECONDS = 7200

ARABIC = re.compile("[\\u0600-\\u06ff\\u0750-\\u077f\\u08a0-\\u08ff\\ufb50-\\ufdff\\ufe70-\\ufeff]")

#: T4 rule 5.
ENTITY = re.compile(r"&(#[0-9]+|#x[0-9a-fA-F]+|[a-zA-Z]+);")
CONTROL = re.compile(r"[\x00-\x1f\x7f]")
#: T4 rule 6 (the review's brackets: each alternative on its own).
SIZE_TAIL = re.compile(r"(?i)[0-9]+\s?ml\b")

PRODUCT_COLUMNS = "id,brand,name,line,concentration,audience"
VARIANT_COLUMNS = "id,product_id,size_ml,gtin"
OFFER_COLUMNS = "id,variant_id,merchant_id,market,observed_currency,amount,size_ml,list_vs_sale,first_seen,last_seen"
LATEST_COLUMNS = "id,variant_id,merchant_id,market,observed_currency,amount,size_ml,in_stock,last_seen"
BRAND_COLUMNS = "qid,label_en,label_ar"

Triple = Tuple[str, int, int]


def baseline_enabled() -> bool:
    """ENABLE_KB_BASELINE_CHECKS with the house idiom, read per call."""
    return common.house_flag(BASELINE_FLAG)


# ---------------------------------------------------------------------------
# small pure helpers
# ---------------------------------------------------------------------------

def _text(value: Any) -> str:
    return value if isinstance(value, str) else ""


def _key2(text: Any) -> str:
    """T4 rule 2's fingerprint: only the alphanumeric characters, lower case."""
    return "".join(ch for ch in _text(text) if ch.isalnum()).lower()


def _words(text: Any) -> List[str]:
    """Lower case, every non-alphanumeric character to a space, split."""
    return "".join(ch if ch.isalnum() else " " for ch in _text(text).lower()).split()


def crude_key(brand: Any, name: Any) -> str:
    """INPUTS 3: the words of brand and name, concentration words removed, sorted,
    joined by one space (duplicate words kept)."""
    words = [w for w in _words(brand) + _words(name) if w not in CONCENTRATION_WORDS]
    return " ".join(sorted(words))


def first_label(host: Any) -> str:
    """T4 rule 3: the first label of the stored host."""
    return _text(host).split(".")[0]


def _normalize_host(value: Any) -> str:
    """The deny list's host normalization: lower case, no port, no trailing dot, one
    leading www. dropped."""
    h = _text(value).strip().lower()
    head, sep, tail = h.rpartition(":")
    if sep and tail.isdigit():
        h = head
    h = h.rstrip(".")
    if h.startswith("www."):
        h = h[4:]
    return h


def reg_label(host: Any) -> str:
    """C5b: the registrable label of the normalized host, hyphens removed."""
    labels = _normalize_host(host).split(".")
    if len(labels) < 2:
        return ""
    if len(labels) >= 3 and len(labels[-1]) == 2 and labels[-2] in GENERIC_SECOND_LEVELS:
        return labels[-3].replace("-", "")
    return labels[-2].replace("-", "")


def _ts(value: Any) -> Optional[datetime]:
    if not isinstance(value, str):
        return None
    try:
        out = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return out if out.tzinfo is not None else out.replace(tzinfo=timezone.utc)


def _num(value: Any) -> Optional[Decimal]:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        out = Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        return None
    return out if out.is_finite() else None


def _product_of(variant_id: Any) -> Optional[str]:
    """The product id of a variant id (``<product>|<ml>``)."""
    if isinstance(variant_id, str) and "|" in variant_id:
        return variant_id.rsplit("|", 1)[0]
    return None


def _live(products: List[Dict[str, Any]], losers: Set[str]) -> List[Dict[str, Any]]:
    return [p for p in products if p.get("id") not in losers]


# ---------------------------------------------------------------------------
# reads (select, order, range, execute only)
# ---------------------------------------------------------------------------

def _paged(client: Any, table: str, columns: str, order: str) -> Tuple[List[Dict[str, Any]], bool]:
    """Every row of ``table`` in pages of PAGE_SIZE (at most MAX_PAGES pages), each page
    ordered by ``order``; ``truncated`` is True when the last allowed page came back full."""
    rows: List[Dict[str, Any]] = []
    pages = common.MAX_PAGES
    size = common.PAGE_SIZE
    truncated = False
    for page in range(pages):
        start = page * size
        resp = client.table(table).select(columns).order(order).range(start, start + size - 1).execute()
        data = getattr(resp, "data", None)
        if not isinstance(data, list):
            raise TypeError("page is not a list")
        rows.extend(r for r in data if isinstance(r, dict))
        if len(data) < size:
            break
        if page == pages - 1:
            truncated = True
    return rows, truncated


def _losers(client: Any) -> Tuple[Set[str], bool]:
    """The from_product_id values of the redirect table (one hop: no chain walked) and
    whether the read was whole. A failed read gives (empty set, False) after ONE WARNING."""
    try:
        rows, truncated = _paged(client, KB_PRODUCT_REDIRECTS_TABLE, REDIRECT_FROM_COLUMN, REDIRECT_FROM_COLUMN)
    except Exception as exc:  # noqa: BLE001 - the relation may not exist before 056 is applied
        logger.warning("%s read=redirects failed (%s)", PREFIX, type(exc).__name__)
        return set(), False
    if truncated:
        logger.warning("%s read=redirects truncated rows=%d", PREFIX, len(rows))
    losers = {r.get(REDIRECT_FROM_COLUMN) for r in rows if isinstance(r.get(REDIRECT_FROM_COLUMN), str)}
    return losers, not truncated


# ---------------------------------------------------------------------------
# C14: the walker's selection and host gates, step by step
# ---------------------------------------------------------------------------

def _fragrance_entry(entry: Dict[str, Any]) -> bool:
    cats = entry.get("categories")
    return not cats or (isinstance(cats, list) and "fragrances" in cats)


def _feed_entry(row: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    for e in common.registry_entries(row):
        if e.get("mechanism") in FEED_MECHANISMS and _fragrance_entry(e):
            return e
    return None


def walked_hosts(merchants: List[Any]) -> Tuple[Set[str], Set[str]]:
    """The hosts the feed walker would request (its select_hosts, then walk_host's gates
    up to the first fetch, strict switch aside), and the walked Shopify hosts whose row
    country is not ISO-2 (the strict switch, if on, would refuse those)."""
    from app.services import deny_hosts as dh

    walked: Set[str] = set()
    uncertain: Set[str] = set()
    for row in merchants or []:
        if not isinstance(row, dict) or row.get("status") != "live" or row.get("deny"):
            continue
        host = row.get("host")
        if not isinstance(host, str) or dh.is_denied_host(host):
            continue
        entry = _feed_entry(row)
        if entry is None:
            continue
        mech = entry.get("mechanism")
        if mech not in READERS:
            continue
        tos = row.get("tos")
        if not isinstance(tos, dict) or tos.get("verdict") != "allowed":
            continue
        if common.row_currency(row) is None:
            continue
        robots = row.get("robots")
        origin = robots.get("origin") if isinstance(robots, dict) else None
        if not isinstance(origin, str) or not origin:
            continue
        walked.add(host)
        country = row.get("country")
        if mech == "shopify" and (not isinstance(country, str) or not _ISO2.fullmatch(country)):
            uncertain.add(host)
    return walked, uncertain


# ---------------------------------------------------------------------------
# the checks (pure; each returns its (name, value, n) triples)
# ---------------------------------------------------------------------------

def check_crude(products: List[Dict[str, Any]], losers: Set[str]) -> List[Triple]:
    """C1: crude-key groups over products that are not merge losers."""
    live = _live(products, losers)
    groups: Dict[str, Dict[Any, Any]] = {}
    for p in live:
        key = crude_key(p.get("brand"), p.get("name"))
        if key:
            groups.setdefault(key, {})[p.get("id")] = p.get("concentration")
    dups = [g for g in groups.values() if len(g) > 1]
    one = 0
    for g in dups:
        concs = {str(c).casefold() if c is not None else None for c in g.values()}
        if len(concs) == 1 and None not in concs:
            one += 1
    skipped = sum(1 for p in products if p.get("id") in losers)
    return [("dup.crude_groups", len(dups), len(live)),
            ("dup.crude_products", sum(len(g) for g in dups), len(live)),
            ("dup.crude_groups_one_concentration", one, len(dups)),
            ("dup.redirected_skipped", skipped, len(products))]


def check_brand_groups(products: List[Dict[str, Any]]) -> List[Triple]:
    """C2: fingerprints shared by two or more distinct brand strings (all products)."""
    spellings: Dict[str, Set[str]] = {}
    for p in products:
        brand = p.get("brand")
        if isinstance(brand, str):
            spellings.setdefault(_key2(brand), set()).add(brand)
    total = sum(len(s) for s in spellings.values())
    return [("dup.brand_groups", sum(1 for s in spellings.values() if len(s) > 1), total)]


def check_code(products: List[Dict[str, Any]], losers: Set[str], mint: Callable[[Any, Any], Any]) -> List[Triple]:
    """C3: the product id recomputed from the stored brand and name of non-loser products:
    keys shared by two or more stored ids, and stored ids whose key differs or is None."""
    live = _live(products, losers)
    holders: Dict[str, Set[Any]] = {}
    drift = 0
    for p in live:
        key = mint(p.get("brand"), p.get("name"))
        if not isinstance(key, str) or key != p.get("id"):
            drift += 1
        if isinstance(key, str):
            holders.setdefault(key, set()).add(p.get("id"))
    groups = sum(1 for ids in holders.values() if len(ids) > 1)
    return [("dup.code_groups", groups, len(live)), ("dup.code_drift", drift, len(live))]


def check_unresolved(products: List[Dict[str, Any]], brands: List[Dict[str, Any]]) -> List[Triple]:
    """C4: products and distinct fingerprints whose brand matches no kb_brands label."""
    labels: Set[str] = set()
    for b in brands:
        for col in ("label_en", "label_ar"):
            key = _key2(b.get(col))
            if key:
                labels.add(key)
    keys = [_key2(p.get("brand")) for p in products]
    distinct = set(keys)
    return [("house.unresolved_products", sum(1 for k in keys if k not in labels), len(keys)),
            ("house.unresolved_brands", sum(1 for k in distinct if k not in labels), len(distinct))]


def _shop_brands(products: List[Dict[str, Any]], labels: Set[str]) -> int:
    return sum(1 for p in products if _key2(p.get("brand")) and _key2(p.get("brand")) in labels)


def check_shop_first(products: List[Dict[str, Any]], merchants: List[Dict[str, Any]]) -> List[Triple]:
    """C5a: products whose fingerprint equals the first label of any kb_merchants host."""
    labels = {first_label(m.get("host")) for m in merchants if isinstance(m.get("host"), str)}
    labels.discard("")
    return [("house.shop_name_brands", _shop_brands(products, labels), len(products))]


def check_shop_reg(products: List[Dict[str, Any]], merchants: List[Dict[str, Any]]) -> List[Triple]:
    """C5b: as C5a with the registrable label, hyphens removed."""
    labels = {reg_label(m.get("host")) for m in merchants if isinstance(m.get("host"), str)}
    labels.discard("")
    return [("house.shop_name_brands_reg", _shop_brands(products, labels), len(products))]


def _by_brand(name: str, brand: Any) -> bool:
    b = _text(brand).strip()
    if not b:
        return False
    return re.search(r"(?i)\bby\s+" + re.escape(b) + r"\b", name) is not None


def check_names(products: List[Dict[str, Any]]) -> List[Triple]:
    """C6: dirty names (T4 rules 5 and 6)."""
    names = [(_text(p.get("name")), p.get("brand")) for p in products]
    n = len(names)
    return [("name.entity", sum(1 for t, _ in names if ENTITY.search(t)), n),
            ("name.control", sum(1 for t, _ in names if CONTROL.search(t)), n),
            ("name.double_space", sum(1 for t, _ in names if "  " in t), n),
            ("name.untrimmed", sum(1 for t, _ in names if t != t.strip(" ")), n),
            ("name.size_tail", sum(1 for t, _ in names if SIZE_TAIL.search(t)), n),
            ("name.by_brand_tail", sum(1 for t, b in names if _by_brand(t, b)), n)]


def _nulls(rows: List[Dict[str, Any]], column: str) -> int:
    return sum(1 for r in rows if r.get(column) is None)


def check_null_products(products: List[Dict[str, Any]]) -> List[Triple]:
    """C7, product columns (T4 rule 18)."""
    n = len(products)
    return [("null.product_concentration", _nulls(products, "concentration"), n),
            ("null.product_audience", _nulls(products, "audience"), n),
            ("null.product_line", _nulls(products, "line"), n)]


def check_null_variants(variants: List[Dict[str, Any]]) -> List[Triple]:
    """C7, variant columns."""
    n = len(variants)
    return [("null.variant_size", _nulls(variants, "size_ml"), n),
            ("null.variant_gtin", _nulls(variants, "gtin"), n)]


def check_null_latest(latest: List[Dict[str, Any]]) -> List[Triple]:
    """C7, the latest offers' stock column."""
    return [("null.offer_in_stock", _nulls(latest, "in_stock"), len(latest))]


def check_without_size(offers: List[Dict[str, Any]]) -> List[Triple]:
    """C8: raw offers with no size."""
    return [("offer.without_size", _nulls(offers, "size_ml"), len(offers))]


def _offer_key(row: Dict[str, Any]) -> Tuple[Any, Any, Any, Any]:
    return (row.get("variant_id"), row.get("merchant_id"), row.get("market"), row.get("observed_currency"))


def check_sale_list(offers: List[Dict[str, Any]]) -> List[Triple]:
    """C9 (rule 19 with the review's fix): sale / list pairs of one key whose last_seen lie
    within one read; value = pairs whose sale amount is not below the list amount."""
    lists: Dict[Any, List[Tuple[datetime, Decimal]]] = {}
    for r in offers:
        seen, amount = _ts(r.get("last_seen")), _num(r.get("amount"))
        if r.get("list_vs_sale") == "list" and seen is not None and amount is not None:
            lists.setdefault(_offer_key(r), []).append((seen, amount))
    pairs = bad = 0
    for r in offers:
        seen, amount = _ts(r.get("last_seen")), _num(r.get("amount"))
        if r.get("list_vs_sale") != "sale" or seen is None or amount is None:
            continue
        for list_seen, list_amount in lists.get(_offer_key(r), []):
            if abs((list_seen - seen).total_seconds()) <= SAME_READ_SECONDS:
                pairs += 1
                if amount >= list_amount:
                    bad += 1
    return [("offer.sale_not_below_list", bad, pairs)]


def check_currency(latest: List[Dict[str, Any]]) -> List[Triple]:
    """C10: the currency against the market's stored pair; other markets are unknown."""
    mismatch = unknown = 0
    for r in latest:
        want = MARKET_CURRENCY.get(r.get("market")) if isinstance(r.get("market"), str) else None
        if want is None:
            unknown += 1
        elif r.get("observed_currency") != want:
            mismatch += 1
    return [("currency.mismatch", mismatch, len(latest)), ("currency.market_unknown", unknown, len(latest))]


def check_decimals(latest: List[Dict[str, Any]]) -> List[Triple]:
    """C11: amounts with more than two decimals in a currency outside THREE_DECIMAL."""
    bad = n = 0
    for r in latest:
        amount = _num(r.get("amount"))
        if r.get("observed_currency") in THREE_DECIMAL or amount is None:
            continue
        n += 1
        if amount != amount.quantize(Decimal("0.01")):
            bad += 1
    return [("currency.bad_decimals", bad, n)]


def check_outliers(latest: List[Dict[str, Any]]) -> List[Triple]:
    """C12 (T4 rule 21): modified z-score per (variant, currency) over latest rows; groups
    under OUTLIER_MIN_ROWS rows are not scored; a group whose MAD is 0 is skipped."""
    groups: Dict[Tuple[Any, Any], List[float]] = {}
    for r in latest:
        amount = _num(r.get("amount"))
        if amount is not None:
            groups.setdefault((r.get("variant_id"), r.get("observed_currency")), []).append(float(amount))
    outliers = n = 0
    for values in groups.values():
        if len(values) < OUTLIER_MIN_ROWS:
            continue
        med = statistics.median(values)
        mad = statistics.median([abs(v - med) for v in values])
        if mad == 0:
            continue
        n += len(values)
        outliers += sum(1 for v in values if abs(MAD_SCALE * (v - med) / mad) > OUTLIER_Z)
    return [("price.outliers", outliers, n)]


def check_barcode(variants: List[Dict[str, Any]]) -> List[Triple]:
    """C13 (T4 rule 9): one gtin on two or more products."""
    owners: Dict[str, Set[Any]] = {}
    for v in variants:
        gtin = v.get("gtin")
        if isinstance(gtin, str) and gtin:
            owners.setdefault(gtin, set()).add(v.get("product_id"))
    return [("barcode.on_two_products", sum(1 for s in owners.values() if len(s) > 1), len(owners))]


def check_silent(merchants: List[Dict[str, Any]], offers: List[Dict[str, Any]], now: datetime) -> List[Triple]:
    """C14 (T4 rule 17, walked shops only): silent = no offer seen in SILENT_HOURS (no
    offer at all included); no_offer = no offer at all; strict_uncertain apart."""
    walked, uncertain = walked_hosts(merchants)
    counted = walked - uncertain
    cut = now - timedelta(hours=SILENT_HOURS)
    any_offer: Set[Any] = set()
    recent: Set[Any] = set()
    for o in offers:
        host = o.get("merchant_id")
        if host not in counted:
            continue
        any_offer.add(host)
        seen = _ts(o.get("last_seen"))
        if seen is not None and seen > cut:
            recent.add(host)
    return [("shop.walked_silent_36h", len(counted - recent), len(counted)),
            ("shop.walked_no_offer", len(counted - any_offer), len(counted)),
            ("shop.walked_strict_uncertain", len(uncertain), len(walked))]


def check_arabic(products: List[Dict[str, Any]]) -> List[Triple]:
    """C15: names holding an Arabic-script character."""
    return [("name.arabic_script", sum(1 for p in products if ARABIC.search(_text(p.get("name")))), len(products))]


def check_one_price(latest: List[Dict[str, Any]]) -> List[Triple]:
    """C16 (KB-V1): latest rows of one merchant, one product and one currency with one
    amount on two or more distinct sizes; n = (merchant, product, currency, amount) groups."""
    sizes: Dict[Tuple[Any, Any, Any, str], Set[Any]] = {}
    for r in latest:
        product, amount, ml = _product_of(r.get("variant_id")), _num(r.get("amount")), r.get("size_ml")
        if product is None or amount is None or ml is None:
            continue
        key = (r.get("merchant_id"), product, r.get("observed_currency"), str(amount.normalize()))
        sizes.setdefault(key, set()).add(ml)
    return [("offer.one_price_two_sizes", sum(1 for s in sizes.values() if len(s) > 1), len(sizes))]


# ---------------------------------------------------------------------------
# the run
# ---------------------------------------------------------------------------

#: (group label, the value lines it logs, the reads it needs, whether the redirect read
#: marks it), in the frozen line order. The totals count value lines in all three numbers:
#: a group that is not built adds its whole line list to not_built.
GROUPS: Tuple[Tuple[str, Tuple[str, ...], Tuple[str, ...], bool], ...] = (
    ("dup.crude", ("dup.crude_groups", "dup.crude_products", "dup.crude_groups_one_concentration",
                   "dup.redirected_skipped"), ("products",), True),
    ("dup.brand", ("dup.brand_groups",), ("products",), True),
    ("dup.code", ("dup.code_groups", "dup.code_drift"), ("products",), True),
    ("house.unresolved", ("house.unresolved_products", "house.unresolved_brands"), ("products", "brands"), False),
    ("house.shop_first", ("house.shop_name_brands",), ("products", "merchants"), False),
    ("house.shop_reg", ("house.shop_name_brands_reg",), ("products", "merchants"), False),
    ("name.dirty", ("name.entity", "name.control", "name.double_space", "name.untrimmed", "name.size_tail",
                    "name.by_brand_tail"), ("products",), False),
    ("null.products", ("null.product_concentration", "null.product_audience", "null.product_line"),
     ("products",), False),
    ("null.variants", ("null.variant_size", "null.variant_gtin"), ("variants",), False),
    ("null.latest", ("null.offer_in_stock",), ("latest",), False),
    ("offer.size", ("offer.without_size",), ("offers",), False),
    ("offer.sale_list", ("offer.sale_not_below_list",), ("offers",), False),
    ("currency.market", ("currency.mismatch", "currency.market_unknown"), ("latest",), False),
    ("currency.decimals", ("currency.bad_decimals",), ("latest",), False),
    ("price.outliers", ("price.outliers",), ("latest",), False),
    ("barcode", ("barcode.on_two_products",), ("variants",), False),
    ("shop.silent", ("shop.walked_silent_36h", "shop.walked_no_offer", "shop.walked_strict_uncertain"),
     ("merchants", "offers"), False),
    ("name.arabic", ("name.arabic_script",), ("products",), False),
    ("offer.one_price", ("offer.one_price_two_sizes",), ("latest",), False),
)


def _compute(label: str, data: Dict[str, Any], losers: Set[str], now: datetime) -> List[Triple]:
    p = data.get("products")
    if label == "dup.crude":
        return check_crude(p, losers)
    if label == "dup.brand":
        return check_brand_groups(p)
    if label == "dup.code":
        return check_code(p, losers, common.kb_leaf().kb_product_id)
    if label == "house.unresolved":
        return check_unresolved(p, data["brands"])
    if label == "house.shop_first":
        return check_shop_first(p, data["merchants"])
    if label == "house.shop_reg":
        return check_shop_reg(p, data["merchants"])
    if label == "name.dirty":
        return check_names(p)
    if label == "null.products":
        return check_null_products(p)
    if label == "null.variants":
        return check_null_variants(data["variants"])
    if label == "null.latest":
        return check_null_latest(data["latest"])
    if label == "offer.size":
        return check_without_size(data["offers"])
    if label == "offer.sale_list":
        return check_sale_list(data["offers"])
    if label == "currency.market":
        return check_currency(data["latest"])
    if label == "currency.decimals":
        return check_decimals(data["latest"])
    if label == "price.outliers":
        return check_outliers(data["latest"])
    if label == "barcode":
        return check_barcode(data["variants"])
    if label == "shop.silent":
        return check_silent(data["merchants"], data["offers"], now)
    if label == "name.arabic":
        return check_arabic(p)
    if label == "offer.one_price":
        return check_one_price(data["latest"])
    raise KeyError("unknown group")


def _read_all(client: Any, latest_view: str) -> Tuple[Dict[str, Any], Set[str]]:
    """Each relation read once; a failed read is None after ONE WARNING; the labels of the
    reads that came back cut are returned beside the rows."""
    plans: Tuple[Tuple[str, Callable[[], Tuple[List[Dict[str, Any]], bool]]], ...] = (
        ("products", lambda: _paged(client, common.KB_PRODUCTS_TABLE, PRODUCT_COLUMNS, "id")),
        ("variants", lambda: _paged(client, common.KB_VARIANTS_TABLE, VARIANT_COLUMNS, "id")),
        ("offers", lambda: _paged(client, common.KB_OFFERS_TABLE, OFFER_COLUMNS, "id")),
        ("latest", lambda: _paged(client, latest_view, LATEST_COLUMNS, "id")),
        ("brands", lambda: _paged(client, common.KB_BRANDS_TABLE, BRAND_COLUMNS, "qid")),
        ("merchants", lambda: _merchants(client)),
    )
    data: Dict[str, Any] = {}
    cut: Set[str] = set()
    for label, fn in plans:
        try:
            rows, truncated = fn()
        except Exception as exc:  # noqa: BLE001 - one read omitted, the rest kept
            logger.warning("%s read=%s failed (%s)", PREFIX, label, type(exc).__name__)
            data[label] = None
            continue
        if truncated:
            logger.warning("%s read=%s truncated rows=%d", PREFIX, label, len(rows))
            cut.add(label)
        data[label] = rows
    return data, cut


def _merchants(client: Any) -> Tuple[List[Dict[str, Any]], bool]:
    rows = common.read_merchant_rows(client)
    return rows, len(rows) == common.PAGE_SIZE * common.MAX_PAGES


def run_baseline(client: Any, now: datetime, latest_view: str) -> int:
    """Read once, check, log counts only; returns the number of value lines logged. The
    totals line counts value lines: logged (checks), not built, and marked partial. Never
    raises."""
    checks = not_built = partial = 0
    try:
        data, cut = _read_all(client, latest_view)
        losers, losers_whole = _losers(client)
        for label, names, needs, marked in GROUPS:
            if any(data.get(name) is None for name in needs):
                not_built += len(names)
                continue
            try:
                triples = _compute(label, data, losers, now)
                if tuple(t[0] for t in triples) != names:
                    raise ValueError("line names")
            except Exception as exc:  # noqa: BLE001 - one check omitted, the rest kept
                logger.warning("%s check=%s failed (%s)", PREFIX, label, type(exc).__name__)
                not_built += len(names)
                continue
            is_partial = any(name in cut for name in needs) or (marked and not losers_whole)
            for name, value, n in triples:
                logger.info("%s check=%s value=%d n=%d%s", PREFIX, name, int(value), int(n),
                            " partial=1" if is_partial else "")
                checks += 1
                partial += 1 if is_partial else 0
    except Exception as exc:  # noqa: BLE001 - CK1 is log only, never fatal
        logger.warning("%s run failed (%s)", PREFIX, type(exc).__name__)
    logger.info("%s totals checks=%d not_built=%d partial=%d", PREFIX, checks, not_built, partial)
    return checks
