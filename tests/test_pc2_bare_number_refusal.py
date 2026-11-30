"""PC2 BARE-NUMBER REFUSAL (ENABLE_SHOPPING_BARE_NUMBER_REFUSAL, default OFF).

Every Gulf ask buys only the gl=us Serper shopping leg, so every shopping row is a
US-leg row. A US-leg item whose price string carries no currency we can read
("158.00", "From 158") is never converted (detect_currency is None), yet it ships
stamped with the ask currency: {158.0, "BHD", "converted_usd"}, a raw foreign number
shown as a Bahrain figure. Neither ENABLE_SHOPPING_STRICT_CURRENCY nor
ENABLE_SHOPPING_CURRENCY_TRUTH stops it: an empty residue never pends.

With the switch ON such an item is REFUSED at both doors (extract_price_from_shopping
and the M13-10 re-selection stash) through ONE shared predicate. Refusal only: no
conversion, no new accept; the front door records the house miss note (rule
"bare_number"), the stash skips silently. Rulings ORCH-PC2-A, -B and -C.

RED rows (test_r*) fail at base with AssertionError only. PINS (test_p*) pass at base
and after. No network: ENABLE_EXACT_PRICE_GATE=false isolates extraction, as in the
M13 and M21 files.

Real rows: tests/fixtures holds no recorded Serper shopping response. The real
production rows below are the US-leg trace of 2026-06-14 already used by
test_marketplace_reseller_authority.py (copied, unchanged). The bare twins are built
from them; no real bare row was ever recorded.
"""
import contextvars
import json
import os

os.environ.setdefault("OPENAI_API_KEY", "sk-test-dummy")

import pytest  # noqa: E402

from app.services import price_service as ps  # noqa: E402
from app.services.structured_comparison_service import get_comparison_service  # noqa: E402

SWITCH = "ENABLE_SHOPPING_BARE_NUMBER_REFUSAL"
NAME = "Acme Widget Deluxe"
US = "us_fallback"

# Every switch a door or the matcher behind it reads, cleared so a developer's shell
# cannot change what a row means.
_FLAGS = (
    SWITCH,
    "ENABLE_SHOPPING_STRICT_CURRENCY",
    "ENABLE_SHOPPING_CURRENCY_TRUTH",
    "ENABLE_SHOPPING_DISCOVERY_URL_SPLIT",
    "ENABLE_PRICE_NOT_LOST",
    "ENABLE_LISTING_MATCH_GUARD",
    "ENABLE_MATCH_FOLD",
    "ENABLE_MATCH_BASE_GUARDS",
    "ENABLE_DATA_GUARDS_V2",
    "ENABLE_EXTENDED_FALLBACK_RATES",
    "ENABLE_SMART_PICK_BHD_ONLY",
    "ENABLE_EXACT_PRICE_GATE",
)

# Real prod Serper-Shopping us_fallback items for "Apple iPhone 15" (trace 2026-06-14),
# as in tests/test_marketplace_reseller_authority.py.
PROD_QUERY = "Apple iPhone 15"
PROD_IPHONE_SHOPPING = [
    {"title": "Apple iPhone 15", "source": "Best Buy", "price": "$449.00",
     "link": "https://www.google.com/search?ibp=oshop&q=iphone15&bestbuy"},
    {"title": "Apple iPhone 15 128GB Black - Available With Cricket Wireless",
     "source": "Cricket Wireless", "price": "$349.99", "link": "https://x/cricket"},
    {"title": "Apple iPhone 15 128GB 6.1\" Fully Unlocked Blue (Refurbished)",
     "source": "Walmart - Wireless Source", "price": "$428.99", "link": "https://x/ws"},
    {"title": "Apple iPhone 15 128GB", "source": "Walmart - YYWireless",
     "price": "$339.00", "link": "https://x/yy"},
    {"title": "iPhone 15 128GB (Unlocked) in Black", "source": "Gazelle Store",
     "price": "$367.99", "link": "https://x/gazelle"},
]

# Shapes that carry a currency we can read: they must ship unchanged with the switch ON.
MUST_PASS = [
    ("250 ر.س", "SAR"),        # the target glyph, SAR ask
    ("1,399 د.إ", "AED"),      # the target glyph, AED ask
    ("12.500 د.ب", "BHD"),     # the target glyph, BHD ask (its parse is W4-1's limit)
    ("BHD 12.500", "BHD"),
    ("$158.00", "BHD"),
    ("US$ 158", "BHD"),
    ("€ 73,39", "BHD"),
    ("AED 1,399", "BHD"),
    ("22.500 BD", "BHD"),      # "BD" resolves to BHD (its parse is W4-1's limit)
]
BARE = ["158.00", "From 158", "158 now"]

ON_SPELLINGS = ["true", "TRUE", " on ", "1", "yes"]
OFF_SPELLINGS = [None, "", "false", "0", "no", "off", "2", "enabled"]


def _forget(svc):
    """The service is a process singleton: drop every per-product entry these rows
    create, before and after each test, so no state leaks into a later file."""
    for attr in ("_price_candidates", "_shopping_items_cache", "_parked_price"):
        cache = getattr(svc, attr, None)
        if not isinstance(cache, dict):
            continue
        for key in list(cache):
            if key in (NAME, PROD_QUERY) or "Oud Wood" in str(key):
                cache.pop(key, None)


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    for flag in _FLAGS:
        monkeypatch.delenv(flag, raising=False)
    monkeypatch.setenv("ENABLE_EXACT_PRICE_GATE", "false")
    svc = get_comparison_service()
    _forget(svc)
    yield
    _forget(svc)


def need(name):
    fn = getattr(ps, name, None)
    assert fn is not None, "price_service.%s is missing" % name
    return fn


def _set(monkeypatch, value):
    if value is None:
        monkeypatch.delenv(SWITCH, raising=False)
    else:
        monkeypatch.setenv(SWITCH, value)


def _item(price, *, title=NAME, source="noon.com", link="https://noon.com/p"):
    return {"title": title, "price": price, "source": source, "link": link}


def _items(prices_or_items):
    return [p if isinstance(p, dict) else _item(p) for p in prices_or_items]


def _front(prices_or_items, *, ask="BHD", region=US, name=NAME):
    return ps.extract_price_from_shopping(
        name, _items(prices_or_items), ask, shopping_region=region,
    )


def _triple(result):
    if result is None:
        return None
    return (result["amount"], result["currency"], result["source_method"])


def _seed(prices_or_items, *, ask="BHD", region=US, name=NAME):
    svc = get_comparison_service()
    svc._price_candidates.pop(name, None)
    svc._shopping_items_cache[name] = _items(prices_or_items)
    svc._seed_shortcircuit_candidates(
        name, kind="tier1_shopping", currency=ask, shopping_region=region,
    )
    return list(svc._price_candidates.get(name, []))


def _both(monkeypatch, fn, value_on="true"):
    _set(monkeypatch, None)
    off = fn()
    _set(monkeypatch, value_on)
    on = fn()
    return off, on


# --------------------------------------------------------------------- RED rows
def test_r1_us_leg_bare_number_is_refused(monkeypatch):
    _set(monkeypatch, "true")
    assert _front(["158.00"]) is None


def test_r2_region_us_is_the_us_leg_too(monkeypatch):
    _set(monkeypatch, "true")
    assert _front(["158.00"], region="us") is None


@pytest.mark.parametrize("price", ["From 158", "158 now"])
def test_r3_ascii_word_is_no_currency(monkeypatch, price):
    _set(monkeypatch, "true")
    assert _front([price]) is None


def test_r4_winner_moves_to_the_converted_dollar_row(monkeypatch):
    """Base picks the cheaper bare row (50.0 stamped BHD); ON refuses it, so the
    honestly converted USD row wins (158 x 0.376 = 59.41)."""
    _set(monkeypatch, "true")
    assert _triple(_front(["50.00", "$158.00"])) == (59.41, "BHD", "converted_usd")


def test_r5_stash_does_not_seed_a_bare_row(monkeypatch):
    """The M13-10 stash applies the same predicate (parity; the tier1_shopping branch
    is reached only after a genuine Tier-1 win, so this door is unreachable from a
    US-leg list today: pinned here by a direct call)."""
    _set(monkeypatch, "true")
    assert _seed(["158.00"]) == []


def test_r6_front_door_notes_rule_bare_number(monkeypatch):
    _set(monkeypatch, "true")

    def _go():
        ps.price_trace_bind()
        ps.price_trace_product(NAME)
        _front(["158.00", "From 158"])
        return ps.price_miss_summary(NAME)
    summary = contextvars.copy_context().run(_go)
    assert summary["rejected"].get("bare_number") == 2, summary


def test_r7_refused_row_is_as_if_absent(monkeypatch):
    """Condition (i) at the front door: with the switch ON a list holding a bare row
    gives exactly what the same list without it gives with the switch OFF."""
    with_bare = ["50.00", "$158.00", "$170.00"]
    without = ["$158.00", "$170.00"]
    _set(monkeypatch, None)
    expected = _front(without)
    _set(monkeypatch, "true")
    assert _front(with_bare) == expected


def test_r8_switch_reader_truth_table(monkeypatch):
    reader = need("shopping_bare_number_refusal_enabled")
    for value in ON_SPELLINGS:
        _set(monkeypatch, value)
        assert reader() is True, value
    for value in OFF_SPELLINGS:
        _set(monkeypatch, value)
        assert reader() is False, value


def test_r9_predicate_contract():
    refused = need("shopping_bare_number_refused")
    for price, region in (
        ("158.00", US), ("158.00", "us"), ("From 158", US), ("158 now", US),
    ):
        assert refused(price, region) is True, (price, region)
    for price, region in (
        ("158.00", "bahrain"), ("158.00", "saudi_arabia"), ("158.00", None),
    ):
        assert refused(price, region) is False, (price, region)
    for price, _ask in MUST_PASS:
        assert refused(price, US) is False, price


# --------------------------------------------------------------------- PINS
@pytest.mark.parametrize("spelling", OFF_SPELLINGS[1:])
def test_p1_off_spellings_equal_unset(monkeypatch, spelling):
    corpus = BARE + [p for p, _a in MUST_PASS]
    _set(monkeypatch, None)
    unset = [_front([p]) for p in corpus]
    _set(monkeypatch, spelling)
    assert [_front([p]) for p in corpus] == unset


def test_p1b_today_the_bare_row_ships_unconverted_with_the_switch_off(monkeypatch):
    """The documented defect, pinned in the switch-OFF state (byte-identity)."""
    _set(monkeypatch, None)
    assert _triple(_front(["158.00"])) == (158.0, "BHD", "converted_usd")
    assert len(_seed(["158.00"])) == 1


@pytest.mark.parametrize("price,ask", MUST_PASS)
def test_p2_must_pass_shapes_ship_unchanged(monkeypatch, price, ask):
    off, on = _both(monkeypatch, lambda: _front([price], ask=ask))
    assert off is not None and on == off, (price, ask, off, on)
    off_s, on_s = _both(monkeypatch, lambda: _seed([price], ask=ask))
    assert on_s == off_s, (price, ask)


@pytest.mark.parametrize("region", ["bahrain", "saudi_arabia", None])
def test_p3_gcc_leg_bare_number_is_a_stated_limit(monkeypatch, region):
    """Not the US leg: unchanged (UL-b's case, never PC2's)."""
    off, on = _both(monkeypatch, lambda: _front(["158.00"], region=region))
    assert on == off


def test_p4_real_prod_rows_ship_unchanged(monkeypatch):
    off, on = _both(
        monkeypatch, lambda: _front(PROD_IPHONE_SHOPPING, name=PROD_QUERY),
    )
    assert off is not None and on == off


def test_p5_real_rows_with_a_bare_twin_equal_the_real_rows(monkeypatch):
    twin = dict(PROD_IPHONE_SHOPPING[0], price="449.00")
    _set(monkeypatch, None)
    expected = _front(PROD_IPHONE_SHOPPING, name=PROD_QUERY)
    _set(monkeypatch, "true")
    assert _front(PROD_IPHONE_SHOPPING + [twin], name=PROD_QUERY) == expected


def test_p6_the_note_never_reaches_a_result(monkeypatch):
    """Condition (ii): the miss note stays in the request ledger."""
    _set(monkeypatch, "true")

    def _go():
        ps.price_trace_bind()
        ps.price_trace_product(NAME)
        return _front(["50.00", "$158.00"]), _seed(["$158.00", "50.00"])
    result, seeded = contextvars.copy_context().run(_go)
    assert "bare_number" not in json.dumps(result, ensure_ascii=False, default=str)
    assert "bare_number" not in json.dumps(seeded, ensure_ascii=False, default=str)


def test_p7_a_foreign_glyph_is_strict_s_case_not_pc2_s(monkeypatch):
    monkeypatch.setenv("ENABLE_SHOPPING_STRICT_CURRENCY", "true")
    _set(monkeypatch, "true")

    def _go():
        ps.price_trace_bind()
        ps.price_trace_product(NAME)
        result = _front(["1,399 د.إ"])
        return result, ps.price_miss_summary(NAME)
    result, summary = contextvars.copy_context().run(_go)
    assert result is None
    assert "bare_number" not in summary["rejected"]


_MIX_FLAGS = (
    "ENABLE_PRICE_NOT_LOST",
    "ENABLE_LISTING_MATCH_GUARD",
    "ENABLE_SHOPPING_STRICT_CURRENCY",
    "ENABLE_MATCH_FOLD",
    "ENABLE_MATCH_BASE_GUARDS",
)


@pytest.mark.parametrize("mask", range(2 ** len(_MIX_FLAGS) * 2))
def test_p8_mixes_on_equals_off_for_every_readable_currency(monkeypatch, mask):
    """A small walk (the full walk is the GREEN gate's): in every mix of the switches
    the doors and the matcher read, the switch changes nothing for a readable currency
    or the real rows, at both doors."""
    for i, flag in enumerate(_MIX_FLAGS):
        if mask >> i & 1:
            monkeypatch.setenv(flag, "true")
    if mask >> len(_MIX_FLAGS) & 1:
        monkeypatch.setenv("ENABLE_SHOPPING_CURRENCY_TRUTH", "true")
        monkeypatch.setenv("ENABLE_SHOPPING_DISCOVERY_URL_SPLIT", "true")
    for price, ask in MUST_PASS:
        off, on = _both(monkeypatch, lambda: _front([price], ask=ask))
        assert on == off, (mask, price, ask)
    off, on = _both(monkeypatch, lambda: _front(PROD_IPHONE_SHOPPING, name=PROD_QUERY))
    assert on == off, mask


# ------------------------------------------- ORCH-PC2-D (c): the Tier-3 terminal
# A refused bare row must never turn into a frozen "no price": when a bare-number
# refusal fired in this request, the Tier-3 terminal writes NO sentinel, so the next
# request reruns the cascade, as it does today (today the bare row ends as the parked
# converted fallback, which is SF-1 exempt from the negative cache). A request with no
# bare refusal writes its sentinel exactly as today (same key, same TTL).
_ADAPTER_SELECTOR_NAMES = (
    "get_shopify_sources_for_category",
    "get_algolia_sources_for_category",
    "get_sitemap_sources_for_category",
    "get_jsonapi_sources_for_category",
    "get_woo_sources_for_category",
    "get_salla_sources_for_category",
    "get_occ_sources_for_category",
    "get_magento_gql_sources_for_category",
    "get_unbxd_sources_for_category",
    "get_restjson_sources_for_category",
    "get_noon_sources_for_category",
)
FRAG_TITLE = "Tom Ford Oud Wood Eau de Parfum 100ml"


def _stub_cascade(monkeypatch, *, shopping, region="us_fallback"):
    """Drive _get_price through the full cascade with zero network (the harness of
    tests/test_negcache_outage_and_converted_fallback.py): cache and DB reads miss,
    every adapter selector is empty, discovery is clean-empty, Tier-2 misses, Tier-3
    is a fixed estimate. The negative cache is a dict store: a write is kept and a
    later read serves it. Returns (svc, store, calls)."""
    import app.services.structured_comparison_service as scs
    svc = scs.get_comparison_service()
    store, calls = {}, {"shopping": 0}
    monkeypatch.setattr(scs, "get_cached", lambda *a, **k: None)
    monkeypatch.setattr(scs, "set_cached", lambda *a, **k: None)
    monkeypatch.setattr(scs, "validate_price_query", lambda *a, **k: True)
    monkeypatch.setattr(
        scs, "set_negative_cache",
        lambda key, value, ttl: store.update({key: (dict(value), ttl)}),
    )
    monkeypatch.setattr(
        scs, "get_negative_cache",
        lambda key, *a, **k: (dict(store[key][0]) if key in store else None),
    )

    async def _no_db_price(*a, **k):
        return None
    monkeypatch.setattr(
        "app.services.product_data_service.get_cached_price", _no_db_price,
        raising=False,
    )
    monkeypatch.setattr(svc, "_save_price_to_db", lambda *a, **k: None, raising=False)
    monkeypatch.setattr(scs, "_should_escalate_price_scrape", lambda *a, **k: True)
    for _name in _ADAPTER_SELECTOR_NAMES:
        monkeypatch.setattr(scs, _name, lambda c: [])
    monkeypatch.setattr(scs, "sitemap_discovery_is_cold", lambda c: False)
    monkeypatch.setattr(scs, "sitemap_unbuilt_domains", lambda c: [])

    async def _shopping(*a, **k):
        calls["shopping"] += 1
        return {"shopping": [dict(i) for i in shopping], "organic": [],
                "shopping_region": region}
    monkeypatch.setattr(scs, "search_product_prices", _shopping)

    async def _search_web(*a, **k):
        return {"organic": []}
    monkeypatch.setattr(scs, "search_web", _search_web)

    async def _no_organic(*a, **k):
        return {"organic": [], "knowledge_graph": None}
    monkeypatch.setattr(scs, "search_price_organic", _no_organic, raising=False)

    async def _no_tier2(*a, **k):
        return None, {}
    monkeypatch.setattr(scs, "extract_price", _no_tier2)

    async def _tier3(*a, **k):
        return {"amount": 70.0, "currency": "BHD"}, {}
    monkeypatch.setattr(scs, "extract_price_from_training_data", _tier3)
    return svc, store, calls


async def _get(svc, *, nocache=True):
    return await svc._get_price(
        brand="Tom Ford", name="Oud Wood", variant="100ml", region="bahrain",
        search_query="Tom Ford Oud Wood 100ml", nocache=nocache, category="fragrances",
    )


def _bare_only():
    return [_item("158.00", title=FRAG_TITLE)]


def _is_the_bare_row(price):
    return bool(price) and price.get("amount") == 158.0 and \
        price.get("source_method") == "converted_usd"


@pytest.mark.asyncio
async def test_r10_bare_only_list_ends_without_the_row_and_without_a_sentinel(monkeypatch):
    monkeypatch.setenv("ENABLE_EXACT_PRICE_GATE", "true")
    _set(monkeypatch, "true")
    svc, store, _calls = _stub_cascade(monkeypatch, shopping=_bare_only())
    price = await _get(svc)
    assert not _is_the_bare_row(price), price
    assert price and price.get("estimated") is True, price
    assert store == {}, "a bare refusal must not freeze the product: %r" % store


@pytest.mark.asyncio
async def test_p9_no_bare_refusal_writes_its_sentinel_as_today(monkeypatch):
    monkeypatch.setenv("ENABLE_EXACT_PRICE_GATE", "true")
    from app.services.price_service import NEGATIVE_PRICE_CACHE_TTL
    written = {}
    for value in (None, "true"):
        _set(monkeypatch, value)
        svc, store, _calls = _stub_cascade(monkeypatch, shopping=[])
        price = await _get(svc)
        assert price and price.get("estimated") is True, (value, price)
        assert len(store) == 1, (value, store)
        (key, (_v, ttl)), = store.items()
        assert ttl == NEGATIVE_PRICE_CACHE_TTL, (value, ttl)
        written[value] = key
    assert written[None] == written["true"]


@pytest.mark.asyncio
async def test_p10_switch_off_bare_only_list_is_today(monkeypatch):
    monkeypatch.setenv("ENABLE_EXACT_PRICE_GATE", "true")
    _set(monkeypatch, None)
    svc, store, _calls = _stub_cascade(monkeypatch, shopping=_bare_only())
    price = await _get(svc)
    assert _is_the_bare_row(price), price
    assert store == {}


@pytest.mark.asyncio
async def test_p11_the_next_request_reruns_the_cascade(monkeypatch):
    monkeypatch.setenv("ENABLE_EXACT_PRICE_GATE", "true")
    _set(monkeypatch, "true")
    svc, store, calls = _stub_cascade(monkeypatch, shopping=_bare_only())
    await _get(svc, nocache=False)
    first = calls["shopping"]
    assert first >= 1
    await _get(svc, nocache=False)
    assert calls["shopping"] > first, "the second request was served a sentinel"
    assert store == {}


# ------------------------------------------- the broader-search caller (row first)
# The broader-search fallback (scs, a second Serper search with the variant-stripped
# name) returns its price directly. A bare row it refuses must also stop the Tier-3
# sentinel (ORCH-PC2-D (c)): the request-scoped list is passed by BOTH callers.
def _stub_by_call(monkeypatch, lists):
    """_stub_cascade, but the n-th shopping search returns lists[n] (the last repeats)."""
    import app.services.structured_comparison_service as scs
    svc, store, calls = _stub_cascade(monkeypatch, shopping=[])

    async def _shopping(*a, **k):
        i = min(calls["shopping"], len(lists) - 1)
        calls["shopping"] += 1
        return {"shopping": [dict(x) for x in lists[i]], "organic": [],
                "shopping_region": "us_fallback"}
    monkeypatch.setattr(scs, "search_product_prices", _shopping)
    return svc, store, calls


async def _get_broader(svc):
    return await svc._get_price(
        brand="Apple", name="iPhone 15 Pro", variant=None, region="bahrain",
        search_query="Apple iPhone 15 Pro", nocache=True, category="electronics",
    )


@pytest.mark.asyncio
async def test_r11_broader_search_refusal_also_stops_the_sentinel(monkeypatch):
    monkeypatch.setenv("ENABLE_EXACT_PRICE_GATE", "true")
    _set(monkeypatch, "true")
    bare = [_item("449.00", title="Apple iPhone 15", source="Best Buy",
                  link="https://x/bestbuy")]
    svc, store, calls = _stub_by_call(monkeypatch, [[], bare])
    price = await _get_broader(svc)
    assert calls["shopping"] >= 2, "the broader search did not run"
    assert not (price and price.get("amount") == 449.0), price
    assert price and price.get("estimated") is True, price
    assert store == {}, store


# ------------------------------------------- fix round 1 (the adversary's m1 and m3), rows first
# m1: the refusal sits AFTER every filter, so a bare row the filters drop anyway is no
# refusal: no bare_number note, and the request ends exactly as today (its sentinel is
# written). m3: two behaviours no row held (the list filled without a refusal; the
# clobber-guard log skipped without a refusal).
OFF_TITLE = "Garden Hose Reel Cart 100ft"


def test_r12_an_off_title_bare_row_is_no_refusal_at_the_front_door(monkeypatch):
    _set(monkeypatch, "true")

    def _go():
        ps.price_trace_bind()
        ps.price_trace_product(NAME)
        result = _front([_item("158.00", title=OFF_TITLE)])
        return result, ps.price_miss_summary(NAME)
    result, summary = contextvars.copy_context().run(_go)
    assert result is None
    assert "bare_number" not in summary["rejected"], summary


@pytest.mark.asyncio
async def test_r12b_an_off_title_bare_row_keeps_today_s_sentinel(monkeypatch):
    from app.services.price_service import NEGATIVE_PRICE_CACHE_TTL
    monkeypatch.setenv("ENABLE_EXACT_PRICE_GATE", "true")
    written = {}
    for value in (None, "true"):
        _set(monkeypatch, value)
        svc, store, _calls = _stub_cascade(
            monkeypatch, shopping=[_item("158.00", title=OFF_TITLE)],
        )
        price = await _get(svc)
        assert price and price.get("estimated") is True, (value, price)
        assert len(store) == 1, (value, store)
        (key, (_v, ttl)), = store.items()
        assert ttl == NEGATIVE_PRICE_CACHE_TTL, (value, ttl)
        written[value] = key
    assert written[None] == written["true"]


@pytest.mark.asyncio
async def test_p12_a_non_bare_row_with_the_switch_on_keeps_today_s_sentinel(monkeypatch):
    """Kills a list that fills without a refusal (the adversary's M7)."""
    from app.services.price_service import NEGATIVE_PRICE_CACHE_TTL
    monkeypatch.setenv("ENABLE_EXACT_PRICE_GATE", "true")
    _set(monkeypatch, "true")
    svc, store, _calls = _stub_cascade(
        monkeypatch, shopping=[_item("$158.00", title=OFF_TITLE)],
    )
    price = await _get(svc)
    assert price and price.get("estimated") is True, price
    assert len(store) == 1, store
    assert list(store.values())[0][1] == NEGATIVE_PRICE_CACHE_TTL


@pytest.mark.asyncio
async def test_p13_the_clobber_guard_log_runs_without_a_refusal_and_not_after_one(
        monkeypatch, caplog):
    """With the clobber guard keeping L1 (_persist_tier3_estimate False): the switch on
    and no refusal logs today's line (kills the adversary's M16); a bare refusal logs
    nothing there (kills M15, the shape that blamed the clobber guard)."""
    import logging
    monkeypatch.setenv("ENABLE_EXACT_PRICE_GATE", "true")
    _set(monkeypatch, "true")
    line = "nogenuine sentinel NOT planted"
    for shopping, want in (([], True), (_bare_only(), False)):
        svc, store, _calls = _stub_cascade(monkeypatch, shopping=shopping)

        async def _kept_l1(*a, **k):
            return False
        monkeypatch.setattr(svc, "_persist_tier3_estimate", _kept_l1)
        caplog.clear()
        with caplog.at_level(logging.INFO, logger="app.services.structured_comparison_service"):
            await _get(svc)
        assert (line in caplog.text) is want, (shopping, caplog.text[-400:])
        assert store == {}, store


@pytest.mark.asyncio
async def test_p14_a_guard_dropped_candidate_keeps_today_s_24h_sentinel(monkeypatch):
    """The delta re-read's n2: with the switch on, a NON-bare candidate that the Tier-1
    plausibility guard drops is no refusal, so the request keeps today's guard-reject
    sentinel (24 hours, the same key). Kills a list that fills at the moved position for
    every candidate (M7b)."""
    from app.services.price_service import PRICE_CACHE_TTL
    monkeypatch.setenv("ENABLE_EXACT_PRICE_GATE", "true")
    row = _item("$99999.00", title="Apple iPhone 15 Pro", source="Unknown Store XYZ",
                link="https://x/unknown")
    written = {}
    for value in (None, "true"):
        _set(monkeypatch, value)
        svc, store, _calls = _stub_cascade(monkeypatch, shopping=[row])
        price = await _get_broader(svc)
        assert price and price.get("estimated") is True, (value, price)
        assert len(store) == 1, (value, store)
        (key, (_v, ttl)), = store.items()
        assert ttl == PRICE_CACHE_TTL, (value, ttl)
        written[value] = key
    assert written[None] == written["true"]
