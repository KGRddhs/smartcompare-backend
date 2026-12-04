"""INC-M1c-R TWIN GUARDS (ENABLE_MATCH_TWIN_GUARDS, default OFF, read per call; rulings ORCH-M1CR-A to -F).

Shops write a perfume's gender as a letter: "(M)", "(W)", "(U)", or a bare capital beside the
concentration ("Edt M 100Ml"). The matcher reads words only, so "Versace Eros EDP" accepts
"Versace Eros (W) EDP 100ML", which is another perfume. With the switch on, for fragrances only,
rows are refused and none is newly accepted:

  S1  the query states one side and the title the other: refused;
  S2  the query states the women's side, the title none, and the query names one of five men's
      lines and nothing more: refused;
  S3  the query states no side, the title one side by a letter, and the query names an INC-X10 line
      and nothing more: refused when that is not the plain bottle's side (only while
      ENABLE_LISTING_MATCH_GUARD is on);
  R   a Shopping row leaves the pair-size re-selection pool of a perfume only when S or the display
      check's gender verdict refuses it (the shops' own rows are not checked again);
  J   a page with a JSON-LD row S refused gives no price at all;
  and the display check runs S1.

  test_red_*  RED at main 9cf3b6da, AssertionError only: the wanted result, switch on (32 nodes; two
              left with ORCH-M1CR-E).
  test_pin_*  PIN: green at main and after the change.
  test_new_*  added with the change: the 30-day mark, and details the rows above leave open.
  test_fix_*  the fix round (ORCH-M1CR-C): each failed on d122bb09 with the switch on.
  test_swap_* the pool's check (ORCH-M1CR-E): each failed on bd8dae14 with the switch on.
  test_last_* the same check, for gender reasons only (ORCH-M1CR-F): each failed on af2117c2, switch on.

Cells: "b" = only ENABLE_EXACT_PRICE_GATE on; "p" = production (INC-X10's guard and the descriptor
axes on too). Hermetic: pure functions, synthetic rows of a synthetic shop, no network. Pure ASCII.
"""
from __future__ import annotations

import contextvars
import os
import types

os.environ.setdefault("OPENAI_API_KEY", "sk" + "-test-dummy")

import pytest  # noqa: E402

from app.services import price_service as ps  # noqa: E402
from app.services import structured_comparison_service as scs  # noqa: E402
from app.services import woocommerce_service as woo  # noqa: E402
from tests.test_pc2_bare_number_refusal import _stub_cascade  # noqa: E402

SWITCH = "ENABLE_MATCH_TWIN_GUARDS"
X10 = "ENABLE_LISTING_MATCH_GUARD"
AXES = "ENABLE_VARIANT_DESCRIPTOR_AXES"
CAT = "fragrances"
CELLS = {"b": {}, "p": {X10: "true", AXES: "true"}}
OFF_SPELLINGS = [None, "false", " Off ", "0", "garbage"]
OFF_IDS = ["unset", "false", "padOff", "zero", "garbage"]
SHOP = "https://shop.example.bh/"

DG, CK, CH = "Dolce & Gabbana", "Calvin Klein", "Carolina Herrera"
JPG, YSL = "Jean Paul Gaultier", "Yves Saint Laurent"

# (id, query, title, the listing's brand field, cells): accepted at main, wanted refused.
RED_ROWS = [
    ("s2_aventus_her_edp", "Creed Aventus Her EDP", "Creed Aventus EDP 100ml", "", "bp"),
    ("s2_aventus_her", "Creed Aventus Her", "Creed Aventus 100ml", "", "bp"),
    ("s2_hawas_her_edp", "Rasasi Hawas Her EDP", "Rasasi Hawas EDP 100ml", "", "bp"),
    ("s2_eros_for_her", "Versace Eros for Her EDP", "Versace Eros EDP 100ml", "Versace", "bp"),
    ("s2_legend_for_her", "Montblanc Legend for Her EDP", "Montblanc Legend EDP 100ml", "", "bp"),
    ("s2_acqua_di_gio_for_her", "Giorgio Armani Acqua di Gio for Her EDT",
     "Giorgio Armani Acqua di Gio EDT 100ml", "", "bp"),
    ("s1_guilty_homme_w", "Gucci Guilty Pour Homme EDT", "Gucci Guilty (W) EDT 90ML", "Gucci", "bp"),
    ("s1_the_one_men_w", DG + " The One for Men EDP", DG + " The One (W) EDP 75ML", "", "bp"),
    ("s1_aventus_her_m", "Creed Aventus for Her EDP", "Creed Aventus (M) EDP 100ML", "Creed", "bp"),
    ("s1_stronger_her_m", "Armani Stronger With You for Her EDP",
     "Armani Stronger With You (M) EDP 100ML", "Armani", "bp"),
    ("s1_bare_letter_m", "Tommy Freedom Sport for Her EDT", "Tommy Freedom Sport M Edt 100Ml", "", "bp"),
    ("s3_eros_w", "Versace Eros EDP", "Versace Eros (W) EDP 100ML", "Versace", "p"),
    ("s3_aventus_w", "Creed Aventus EDP", "Creed Aventus (W) EDP 75ML", "Creed", "p"),
    ("s3_light_blue_m", DG + " Light Blue EDT", DG + " Light Blue (M) EDT 125ML", "", "p"),
]
S3_ROWS = [r for r in RED_ROWS if r[0].startswith("s3_")]

# (id, query, title, brand): accepted at main and with the switch on (the right bottle).
PIN_ROWS = [
    ("narciso_for_her", "Narciso Rodriguez For Her", "Narciso Rodriguez", "Narciso Rodriguez"),
    ("elie_saab_for_her", "Elie Saab Le Parfum For Her", "Elie Saab Le Parfum", "Elie Saab"),
    ("aristocrat_ladies", "Ajmal Aristocrat Ladies", "Ajmal Aristocrat", "Ajmal"),
    ("light_blue_her", DG + " Light Blue for Her EDT", DG + " Light Blue EDT 100ml", ""),
    ("guilty_her", "Gucci Guilty for Her EDP", "Gucci Guilty EDP 90ml", "Gucci"),
    ("212_ladies", CH + " 212 Ladies EDT", CH + " 212 EDT 100ml", ""),
    ("the_one_her", DG + " The One for Her EDP", DG + " The One EDP 75ml", ""),
    ("opium_her", YSL + " Opium for Her EDP", YSL + " Opium EDP 90ml", ""),
    ("flowerbomb_her", "Viktor Rolf Flowerbomb for Her EDP", "Viktor & Rolf Flowerbomb EDP 100ml", ""),
    ("aventus_men", "Creed Aventus for Men EDP", "Creed Aventus EDP 100ml", "Creed"),
    ("eros_pour_homme", "Versace Eros Pour Homme EDT", "Versace Eros EDT 100ml", "Versace"),
    ("hawas_him", "Rasasi Hawas for Him", "Rasasi Hawas EDP 100ml", "Rasasi"),
    ("gio_pour_homme", "Giorgio Armani Acqua di Gio Pour Homme EDT",
     "Giorgio Armani Acqua di Gio EDT 100ml", ""),
    ("mark_eros_m", "Versace Eros EDP", "Versace Eros (M) EDP 100ML", "Versace"),
    ("mark_the_one_m", DG + " The One for Men EDP", DG + " The One (M) EDP 100ML", ""),
    ("mark_bare_m", "Dior Sauvage EDT", "Dior Sauvage Edt M 100Ml", "Dior"),
    ("mark_idole_w", "Lancome Idole Now EDP", "Lancome Idole Now (W) EDP 100ML", "Lancome"),
    ("mark_unisex_u", "Rayhaan Aquatica for Men", "Rayhaan Aquatica (U) EDP 100ml", "Rayhaan"),
    ("mark_real_title", "Armani Stronger With You Parfum",
     "Giorgio Armani Stronger With You Parfum (M) Parfum 100ml", "Armani"),
    ("mark_aventus_her_w", "Creed Aventus for Her EDP", "Creed Aventus (W) EDP 75ML", "Creed"),
    ("mark_light_blue_m", DG + " Light Blue Pour Homme EDT", DG + " Light Blue (M) EDT 125ML", ""),
    ("word_unisex", DG + " Light Blue Pour Homme EDT", DG + " Light Blue Unisex EDT 100ml", ""),
    ("fl_vulcano", DG + " Light Blue Discover Vulcano Pour Homme EDT",
     DG + " Light Blue Discover Vulcano EDT 125ml", ""),
    ("fl_212_heroes", CH + " 212 Heroes for Men EDT", CH + " 212 Heroes EDT 90ml", ""),
    ("fl_212_vip_black", CH + " 212 VIP Black for Men EDP", CH + " 212 VIP Black EDP 100ml", ""),
    ("fl_guilty_absolute", "Gucci Guilty Absolute Pour Homme EDP", "Gucci Guilty Absolute EDP 90ml", "Gucci"),
    ("fl_allure_sport", "Chanel Allure Homme Sport EDT", "Chanel Allure Sport EDT 100ml", "Chanel"),
    ("fl_the_one_gentleman", DG + " The One Gentleman for Men EDT", DG + " The One Gentleman EDT 100ml", ""),
    ("letter_m_micallef", "M. Micallef Ananda for Her EDP", "M. Micallef Ananda EDP 100ml", ""),
    ("letter_micallef", "Micallef Ananda for Her EDP", "M. Micallef Ananda EDP 100ml", ""),
    ("letter_h_and_m", "H&M Oasis for Her EDT", "H&M Oasis EDT 50ml", ""),
    ("letter_w_o_slash", "Versace Eros for Men EDT", "Versace Eros EDT 100ml M/W", "Versace"),
    ("dylan_her_edp", "Versace Dylan Blue for Her EDP", "Versace Dylan Blue EDP 100ml", "Versace"),
    ("dylan_edp_w", "Versace Dylan Blue EDP", "Versace Dylan Blue (W) EDP 100ML", "Versace"),
    ("scandal_homme_edt", JPG + " Scandal Pour Homme EDT", JPG + " Scandal EDT 100ml", ""),
    ("the_one_men_edp", DG + " The One for Men EDP", DG + " The One EDP 100ml", ""),
    ("light_blue_men_125", DG + " Light Blue Pour Homme EDT", DG + " Light Blue EDT 125ml", ""),
    ("hypnose_h", "Lancome Hypnose Homme EDT", "HYPNOSE H EDT VAPO 50ML /NG", "Lancome"),
    ("guilty_ph", "Gucci Guilty Pour Homme Cologne", "Gucci Guilty PH Cologne 50ml", "Gucci"),
    ("bar_for_women", "Creed Aventus for Her EDP", "Creed Aventus EDP 75ml | For Women", "Creed"),
    ("bar_for_men", DG + " The One for Men EDT", DG + " The One EDT 100ml | For Men", ""),
    ("letter_l_women", "Creed Aventus for Her EDP", "Creed Aventus L Edp 75Ml", "Creed"),
    ("letter_l_paren", "Versace Eros for Her EDP", "Versace Eros (L) EDP 100ml", "Versace"),
    ("letter_h_paren", "Gucci Guilty Pour Homme EDT", "Gucci Guilty (H) EDT 90ml", "Gucci"),
    ("vulcano_m", DG + " Light Blue Discover Vulcano EDT",
     DG + " Light Blue Discover Vulcano (M) EDT 125ML", ""),
    ("w_slash_gift", "Versace Eros EDT", "Versace Eros EDT 100ml W/ Gift", "Versace"),
    ("store_m_after_bar", DG + " Light Blue EDT", DG + " Light Blue EDT 100ml | M Beauty", ""),
    ("m_micallef_plain", "Micallef Ananda for Her EDP", "M Micallef Ananda EDP 100ml", ""),
]
assert len(RED_ROWS) == 14 and len(PIN_ROWS) == 48

# (id, query, the women's listing (cheaper), the men's listing): one shop, both bottles in stock.
WOO_ROWS = [
    ("eros", "Versace Eros EDP", "Versace Eros (W) EDP 100ML", "Versace Eros (M) EDP 100ML"),
    ("guilty", "Gucci Guilty Pour Homme EDT", "Gucci Guilty (W) EDT 90ML", "Gucci Guilty (M) EDT 90ML"),
    ("the_one", DG + " The One for Men EDP", DG + " The One (W) EDP 75ML", DG + " The One (M) EDP 100ML"),
]
EROS_W, EROS_M = WOO_ROWS[0][2], WOO_ROWS[0][3]
GUILTY_Q, GUILTY_W = WOO_ROWS[1][1], WOO_ROWS[1][2]


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    import app.main  # noqa: F401  (FIRST: the dotenv-override hazard)

    for name in list(os.environ):
        if name.startswith("ENABLE_") or name == "WARMER_CONTEXT":
            monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("ENABLE_EXACT_PRICE_GATE", "true")
    ps._extract_variant_descriptor_cached.cache_clear()
    token = ps._resolved_category_ctx.set(CAT)  # as the price search publishes it
    yield
    ps._resolved_category_ctx.reset(token)
    ps._extract_variant_descriptor_cached.cache_clear()


def _set(monkeypatch, cell="p", switch="true", **more):
    """The cell's switches, the unit's own switch (None: unset) and any other by name."""
    for name, value in dict(CELLS[cell], **more).items():
        monkeypatch.setenv(name, value)
    if switch is None:
        monkeypatch.delenv(SWITCH, raising=False)
    else:
        monkeypatch.setenv(SWITCH, switch)


def _sel(query, title, brand="", category=CAT):
    return ps._selection_match(query, title, category, candidate_brand=brand)


def _price(i, title, amount):
    return {"amount": amount, "currency": "BHD", "title": title, "url": SHOP + "product/item-%d" % i,
            "retailer": "Shop Example", "in_stock": True, "source_method": "page_scrape",
            "estimated": False, "brand": "Versace"}


def _woo_pick(query, *rows):
    """The WooCommerce adapter's pick among `rows` = (title, price in BHD) of one shop."""
    products = [{"id": i, "name": title, "permalink": SHOP + "product/item-%d" % i, "is_in_stock": True,
                 "prices": {"price": str(int(bhd * 1000)), "currency_code": "BHD", "currency_minor_unit": 3}}
                for i, (title, bhd) in enumerate(rows, 1)]
    best = woo._match_woo_product(products, query, "BHD", CAT)
    return best and best["title"]


def _best_of_eros():
    best = ps.select_best([_price(1, EROS_W, 25.0), _price(2, EROS_M, 28.0)], "Versace Eros EDP", CAT,
                          drop_out_of_stock=False)
    return best and best["title"]


def _pool(query, rows):
    """The re-selection pool the real Tier-1 seed builds for `query` from Shopping rows = (title, BHD)."""
    items = [{"title": title, "price": "BHD %.3f" % bhd, "source": "Perfume House",
              "link": SHOP + "products/item-%d" % i} for i, (title, bhd) in enumerate(rows, 1)]
    svc = types.SimpleNamespace(_shopping_items_cache={query: items}, _price_candidates={})
    scs.StructuredComparisonService._seed_shortcircuit_candidates(
        svc, query, kind="tier1_shopping", currency="BHD", shopping_region="bh")
    return svc._price_candidates.get(query, [])


# A product page: its titles name the men's Guilty, its JSON-LD row is the women's bottle, and
# another item's price (27.000) stands first in the body.
_SPAN = ('<span class="woocommerce-Price-amount amount"><bdi>%s&nbsp;'
         '<span class="woocommerce-Price-currencySymbol">BHD</span></bdi></span>')
GUILTY_PAGE = (
    '<html><head><title>Gucci Guilty for Men EDT 90ml | Perfume Shop</title>'
    '<meta property="og:title" content="Gucci Guilty Pour Homme EDT 90ml">'
    '<script type="application/ld+json">{"@context":"https://schema.org","@type":"Product","name":"'
    + GUILTY_W + '","brand":{"@type":"Brand","name":"Gucci"},"offers":{"@type":"Offer","price":"32.500",'
    '"priceCurrency":"BHD","availability":"https://schema.org/InStock"}}</script></head><body>'
    '<div class="bundle">' + _SPAN % "27.000" + '</div><h1>Gucci Guilty Pour Homme EDT 90ml</h1>'
    '<p class="price">' + _SPAN % "32.500" + '</p></body></html>')


def _page_price(page=GUILTY_PAGE):
    price = ps.extract_price_from_html(page, GUILTY_Q, "BHD", "shop.example.bh",
                                       SHOP + "product/item-1", category=CAT)
    return price and price["amount"]


def _ids(nodes):
    return ["%s-%s" % (cell, row[0]) for cell, row in nodes]


# ---------------------------------------------------------------------------
# RED: 32 nodes
# ---------------------------------------------------------------------------

RED_NODES = [(cell, row) for row in RED_ROWS for cell in row[4]]


@pytest.mark.parametrize("cell,row", RED_NODES, ids=_ids(RED_NODES))
def test_red_the_other_genders_bottle_is_refused(monkeypatch, cell, row):
    _set(monkeypatch, cell)
    assert _sel(*row[1:4]) is False, "%r took %r" % (row[1], row[2])


@pytest.mark.parametrize("row", WOO_ROWS, ids=[r[0] for r in WOO_ROWS])
def test_red_woo_adapter_picks_the_mens_bottle(monkeypatch, row):
    _set(monkeypatch)
    _rid, query, womens, mens = row
    assert _woo_pick(query, (womens, 19.0), (mens, 25.0)) == mens


def test_red_the_womens_bottle_is_not_cached(monkeypatch):
    _set(monkeypatch)
    assert ps.should_cache_price("Versace Eros EDP", _price(1, EROS_W, 25.0), CAT) is False


def test_red_select_best_takes_the_dearer_mens_bottle(monkeypatch):
    _set(monkeypatch)
    assert _best_of_eros() == EROS_M


def test_red_display_check_refuses_a_stated_contradiction(monkeypatch):
    _set(monkeypatch)
    assert ps.backstop_identity_verdict(GUILTY_Q, GUILTY_W, CAT) == (False, "not_exact:gender")


def test_red_page_with_a_refused_jsonld_row_gives_no_price(monkeypatch):
    """Neither the refused row's 32.500 nor the first price on the page (27.000)."""
    _set(monkeypatch)
    assert _page_price() is None


# ---------------------------------------------------------------------------
# PINS
# ---------------------------------------------------------------------------

PIN_NODES = [(cell, row) for row in PIN_ROWS for cell in CELLS]


@pytest.mark.parametrize("cell,row", PIN_NODES, ids=_ids(PIN_NODES))
def test_pin_the_right_bottle_stays(monkeypatch, cell, row):
    _set(monkeypatch, cell)
    assert _sel(*row[1:4]) is True, "%r lost %r" % (row[1], row[2])


@pytest.mark.parametrize("value", OFF_SPELLINGS, ids=OFF_IDS)
@pytest.mark.parametrize("cell", list(CELLS))
def test_pin_switch_off_is_the_base_verdict_on_every_row(monkeypatch, cell, value):
    _set(monkeypatch, cell, switch=value)
    lost = [row[0] for row in RED_ROWS + PIN_ROWS if _sel(*row[1:4]) is not True]
    assert lost == []


def _record_helpers(monkeypatch):
    """Every helper behind the switch (price_service._m1cr_*, the guard itself apart) notes its
    calls. Main has none."""
    calls = []
    names = [n for n in list(vars(ps)) if n.startswith("_m1cr_") and callable(getattr(ps, n))]
    names = [n for n in names if n != "_m1cr_side_refused"]
    for name in names:
        real = getattr(ps, name)

        def _spy(*args, _real=real, _name=name, **kwargs):
            calls.append(_name)
            return _real(*args, **kwargs)
        monkeypatch.setattr(ps, name, _spy)
    return names, calls


@pytest.mark.parametrize("value", OFF_SPELLINGS, ids=OFF_IDS)
def test_pin_switch_off_every_site_is_today_and_no_helper_runs(monkeypatch, value):
    """Today's results, wrong ones included, at every site the unit touches."""
    names, calls = _record_helpers(monkeypatch)
    _set(monkeypatch, switch=value)
    for _rid, query, womens, mens in WOO_ROWS:
        assert _woo_pick(query, (womens, 19.0), (mens, 25.0)) == womens
    assert ps.should_cache_price("Versace Eros EDP", _price(1, EROS_W, 25.0), CAT) is True
    assert _best_of_eros() == EROS_W
    assert ps.backstop_identity_verdict(GUILTY_Q, GUILTY_W, CAT) == (True, None)
    assert _joins(GUILTY_Q, GUILTY_W) is True
    assert _page_price() == 32.5
    assert calls == []
    if names:  # after the change: the recorder is not blind
        _set(monkeypatch)
        _sel("Versace Eros EDP", EROS_W, "Versace")
        assert calls


@pytest.mark.parametrize("category", [None, "fashion", "makeup", "skincare", "haircare", "electronics",
                                      "grocery", "supplements"])
def test_pin_other_categories_are_unchanged(monkeypatch, category):
    def verdicts(switch):
        _set(monkeypatch, switch=switch)
        return [(_sel(*row[1:4], category=category), ps.backstop_identity_verdict(row[1], row[2], category))
                for row in RED_ROWS]
    assert verdicts("true") == verdicts(None)


@pytest.mark.parametrize("row", S3_ROWS, ids=[r[0] for r in S3_ROWS])
def test_pin_s3_needs_the_listing_match_guard(monkeypatch, row):
    """Turning INC-X10's switch off stays a full undo of the line rules."""
    _set(monkeypatch, "b")
    assert _sel(*row[1:4]) is True
    _set(monkeypatch, "b", **{AXES: "true"})
    assert _sel(*row[1:4]) is True


@pytest.mark.parametrize("row", S3_ROWS, ids=[r[0] for r in S3_ROWS])
def test_pin_a_plain_name_never_refuses_at_the_display_check(monkeypatch, row):
    _set(monkeypatch)
    assert ps.backstop_identity_verdict(row[1], row[2], CAT) == (True, None)


OTHER_SWITCHES = ("ENABLE_MATCH_FOLD", "ENABLE_MATCH_BASE_GUARDS", "ENABLE_PRICE_NOT_LOST")


@pytest.mark.parametrize("names", [(n,) for n in OTHER_SWITCHES] + [OTHER_SWITCHES],
                         ids=["fold", "base_guards", "price_not_lost", "all_three"])
def test_pin_the_other_switches_change_nothing_on_the_red_rows(monkeypatch, names):
    _set(monkeypatch)
    alone = [_sel(*row[1:4]) for row in RED_ROWS]
    _set(monkeypatch, **dict.fromkeys(names, "true"))
    assert [_sel(*row[1:4]) for row in RED_ROWS] == alone


def test_pin_rider_p04_another_concentration_is_refused(monkeypatch):
    _set(monkeypatch)
    assert _sel("Dior Sauvage EDP", "Dior Sauvage EDT 100ml") is False
    assert ps.backstop_identity_verdict("Dior Sauvage EDP", "Dior Sauvage EDT 100ml", CAT)[0] is False


def test_pin_rider_p08_galaxy_s24_is_not_the_ultra_both_ways(monkeypatch):
    _set(monkeypatch)
    base, ultra = "Samsung Galaxy S24", "Samsung Galaxy S24 Ultra 256GB"
    assert _sel(base, ultra, category="electronics") is False
    assert _sel(ultra, base, category="electronics") is False


# ---------------------------------------------------------------------------
# NEW with the change: no 30-day "no genuine price" mark after a refusal by S (ORCH-M1CR-B, the rule of
# ORCH-PC2-D), and details of the rules that the rows above leave open
# ---------------------------------------------------------------------------

async def _search(monkeypatch, titles, switch, *, typed="Versace Eros EDP 100ml", model=None, saved=None):
    """(price, negative-cache writes) of one full price search for the name `typed`: no network, the
    shopping list holds `titles` only, the second tier answers `model`, the cache holds `saved`, the last
    resort is a fixed estimate (PC2's harness)."""
    _set(monkeypatch, switch=switch)
    items = [{"title": t, "price": "$90.00", "source": "Perfume House", "link": SHOP + "products/item-%d" % i}
             for i, t in enumerate(titles, 1)]
    svc, marks, _calls = _stub_cascade(monkeypatch, shopping=items)
    for attr in ("_price_candidates", "_shopping_items_cache", "_parked_price"):
        monkeypatch.setattr(svc, attr, {})  # the service is a process singleton
    if model:
        async def _second_tier(*_args, **_kwargs):
            return dict(model), {}
        monkeypatch.setattr(scs, "extract_price", _second_tier)
    if saved:
        monkeypatch.setattr(scs, "get_cached", lambda key, *_a: dict(saved) if key.startswith("price:") else None)
    price = await svc._get_price(brand="", name=typed, variant=None, region="bahrain", search_query=typed,
                                 nocache=saved is None, category=CAT)
    return price, marks


@pytest.mark.asyncio
async def test_new_a_refusal_by_s_writes_no_30_day_mark(monkeypatch):
    price, marks = await _search(monkeypatch, [EROS_W], "true")
    assert price["estimated"] is True, price
    assert marks == {}


@pytest.mark.asyncio
@pytest.mark.parametrize("titles", [[], ["Versace Eros Flame EDP 100ML"]], ids=["no_row", "refused_by_the_matcher"])
async def test_new_without_a_refusal_by_s_the_mark_is_written_as_today(monkeypatch, titles):
    seen = []
    for switch in (None, "true"):
        price, marks = await _search(monkeypatch, titles, switch)
        assert price["estimated"] is True, (switch, price)
        seen.append({key: ttl for key, (_price, ttl) in marks.items()})
    assert seen[0] == seen[1]
    assert list(seen[0].values()) == [ps.NEGATIVE_PRICE_CACHE_TTL]


@pytest.mark.asyncio
async def test_new_switch_off_the_row_is_priced_as_today(monkeypatch):
    price, marks = await _search(monkeypatch, [EROS_W], None)
    assert (price["title"], price["source_method"]) == (EROS_W, "converted_usd"), price
    assert marks == {}


@pytest.mark.asyncio
async def test_new_each_search_has_its_own_record(monkeypatch):
    """A refusal in one search never spares the next search of the same task its mark."""
    _price_1, marks = await _search(monkeypatch, [EROS_W], "true")
    assert marks == {}
    _price_2, marks = await _search(monkeypatch, [], "true")
    assert len(marks) == 1


SAVED_W = dict(_price(1, GUILTY_W, 32.5), source_method="shopify_json", brand="Gucci")


@pytest.mark.asyncio
async def test_fix_a_refusal_at_the_cache_read_writes_no_30_day_mark(monkeypatch):
    """The saved price is the women's bottle: S1 refuses it at the cache read and nothing else is found."""
    price, _marks = await _search(monkeypatch, [], None, typed=GUILTY_Q, saved=SAVED_W)
    assert price["title"] == GUILTY_W  # off: served as today
    price, marks = await _search(monkeypatch, [], "true", typed=GUILTY_Q, saved=SAVED_W)
    assert price["estimated"] is True, price
    assert marks == {}


@pytest.mark.asyncio
async def test_fix_after_a_refusal_the_second_tier_needs_a_title(monkeypatch):
    """Off, the (W) row is the reference price that refuses the second tier's 120 BHD; S must not free it."""
    model = {"amount": 120.0, "currency": "BHD", "retailer": "Amazon"}
    price, _marks = await _search(monkeypatch, [EROS_W], None, model=model)
    assert price["title"] == EROS_W
    price, marks = await _search(monkeypatch, [EROS_W], "true", model=model)
    assert price.get("estimated") is True, price
    assert marks == {}


@pytest.mark.asyncio
async def test_fix_the_second_tier_never_brings_the_refused_row_back(monkeypatch):
    """The second tier is given the refused row as well, so it can answer with that very title."""
    model = {"amount": 45.0, "currency": "BHD", "retailer": "Amazon", "title": EROS_W}
    price, _marks = await _search(monkeypatch, [EROS_W], "true", model=model)
    assert price.get("estimated") is True, price


@pytest.mark.asyncio
@pytest.mark.parametrize("titles,title", [([], None), ([EROS_W], EROS_M)], ids=["no_refusal", "a_right_title"])
async def test_new_when_the_second_tier_still_answers(monkeypatch, titles, title):
    model = {"amount": 45.0, "currency": "BHD", "retailer": "Amazon", "title": title}
    price, _marks = await _search(monkeypatch, titles, "true", model=model)
    assert price["amount"] == 45.0, price


# (id, query, title, brand, accepted with the switch on, other switches)
NOT_LOST = {"ENABLE_PRICE_NOT_LOST": "true"}
BLEU_Q, SAUVAGE_Q = "Bleu de Chanel Pour Homme EDT", "Dior Sauvage for Men EDT"
DETAILS = [
    ("s1_letter_h", "Gucci Guilty for Her EDP", "Gucci Guilty (H) EDP 90ml", "Gucci", False, {}),
    ("s1_letter_f", GUILTY_Q, "Gucci Guilty (F) EDT 90ml", "Gucci", False, {}),
    ("s2_sized_query", "Creed Aventus for Her EDP 75ml", "Creed Aventus EDP 75ml", "Creed", False, {}),
    ("s2_unisex_word", "Creed Aventus for Her EDP", "Creed Aventus Unisex EDP 100ml", "Creed", True, {}),
    ("s2_unisex_letter", "Creed Aventus for Her EDP", "Creed Aventus (U) EDP 100ml", "Creed", True, {}),
    ("s2_word_after_colons", "Creed Aventus for Her EDP", "Creed Aventus EDP 75ml :: For Women", "Creed", True, {}),
    ("s2_house_not_typed", "Legend for Her EDP", "Legend EDP 50ml", "", True, {}),
    ("s3_bare_letter", "Versace Eros EDP", "Versace Eros L Edp 100Ml", "Versace", False, {}),
    ("s3_letter_after_the_label", "Versace Eros EDP", "Versace Eros Edp W 100Ml", "Versace", False, {}),
    ("s3_house_not_typed", "Eros EDP", "Eros (W) EDP 100ML", "", True, {}),
    ("s3_hawas", "Rasasi Hawas EDP", "Rasasi Hawas (W) EDP 100ml", "Rasasi", True, {}),
    ("s3_hawas_not_lost", "Rasasi Hawas EDP", "Rasasi Hawas (W) EDP 100ml", "Rasasi", False, NOT_LOST),
    ("s3_flanker", "Versace Eros Flame EDP", "Versace Eros Flame (W) EDP 100ML", "Versace", True, {}),
    ("s3_shop_word_after_a_bar", "Versace Eros EDP", "Versace Eros EDP 100ml | Women's World", "Versace", True, {}),
    ("letter_after_a_bar", DG + " Light Blue EDT", DG + " Light Blue EDT 100ml | Perfumes (M)", "", True, {}),
    ("the_querys_own_letter", "Puredistance M for Her EDP", "Puredistance M EDP 60ml", "", True, {}),
    ("word_after_a_bar_saves", "Creed Aventus for Her EDP", "Creed Aventus (M) EDP 75ml | For Women", "Creed", True, {}),
    ("l_before_eau_saves", "Creed Aventus for Her EDP", "Creed Aventus L Eau de Parfum 75ml", "Creed", True, {}),
    ("s3_is_for_letters_only", "Versace Eros EDP", "Versace Eros (W) EDP 100ML | Women's World", "Versace", True, {}),
    ("s3_a_word_is_x10s_own_test", "DG Light Blue EDT", "DG Light Blue for Men EDT 100ml", "", True, {}),
]


@pytest.mark.parametrize("row", DETAILS, ids=[r[0] for r in DETAILS])
def test_new_details_of_the_rules(monkeypatch, row):
    _set(monkeypatch, **row[5])
    assert _sel(*row[1:4]) is row[4]


# (id, query, title, brand): right bottles d122bb09 refused, at selection and (the stated ones) at the display
NARROWED = [
    ("l_eau_de_toilette", "Versace Eros EDT", "Versace Eros L Eau de Toilette 100ml", "Versace"),
    ("l_eau_de_toilette_stated", BLEU_Q, "Bleu de Chanel L Eau de Toilette 100ml", "Chanel"),
    ("shop_word_after_a_bar", SAUVAGE_Q, "Dior Sauvage EDT 100ml | Ladies Beauty Bahrain", "Dior"),
    ("shop_word_after_colons", SAUVAGE_Q, "Dior Sauvage EDT 100ml :: Womens World", "Dior"),
    ("shop_word_after_a_guillemet", SAUVAGE_Q, "Dior Sauvage EDT 100ml " + chr(0xBB) + " Womens World", "Dior"),
    ("word_after_a_bar", GUILTY_Q, "Gucci Guilty EDT 90ml | For Women", "Gucci"),
]


@pytest.mark.parametrize("row", NARROWED, ids=[r[0] for r in NARROWED])
def test_fix_a_right_bottle_is_not_refused(monkeypatch, row):
    """A bare L before "Eau de ..." is no letter; words after a bar never refuse a row."""
    _set(monkeypatch)
    assert (_sel(*row[1:4]), ps.backstop_identity_verdict(row[1], row[2], CAT)) == (True, (True, None))


def test_new_the_display_check_never_runs_s2(monkeypatch):
    _set(monkeypatch)
    assert ps.backstop_identity_verdict("Creed Aventus for Her EDP", "Creed Aventus EDP 100ml", CAT) == (True, None)


def test_new_a_jsonld_row_the_matcher_itself_refuses_leaves_the_page_as_today(monkeypatch):
    """J ends a page only for a row the matcher accepted and S refused."""
    page, amounts = GUILTY_PAGE.replace(GUILTY_W, "Gucci Bloom (W) EDT 90ML"), []
    for switch in (None, "true"):
        _set(monkeypatch, switch=switch)
        amounts.append(_page_price(page))
    assert amounts == [27.0, 27.0]


# Another perfume's page with two rows: the women's Guilty (32.500) and a plain Guilty EDT (40.000).
TWO_ROWS_PAGE = (GUILTY_PAGE.replace("Gucci Guilty for Men EDT 90ml", "Gucci Bloom EDP 100ml")
                 .replace("Gucci Guilty Pour Homme EDT 90ml", "Gucci Bloom EDP 100ml"))
_HEAD = TWO_ROWS_PAGE.index('<script type="application/ld+json">')
_ROW = TWO_ROWS_PAGE[_HEAD:TWO_ROWS_PAGE.index("</script>") + len("</script>")]
TWO_ROWS_PAGE = TWO_ROWS_PAGE.replace(
    _ROW, _ROW + _ROW.replace(GUILTY_W, "Gucci Guilty EDT 90ml").replace("32.500", "40.000"))


def test_fix_a_page_with_a_refused_row_prices_no_other_row(monkeypatch):
    """Off, two different prices give none; with one row refused the other must not become the price."""
    for switch in (None, "true"):
        _set(monkeypatch, switch=switch)
        assert _page_price(TWO_ROWS_PAGE) is None, switch


# ---------------------------------------------------------------------------
# R: the pair-size re-selection pool
# ---------------------------------------------------------------------------

# two typed names, as the app sends them (no brand), each with a small bottle at one shop and 100 ml at another
TYPED_PAIRS = {
    "house_in_the_titles": [
        ("La Vie Est Belle EDP", "Lancome", [("Lancome La Vie Est Belle EDP 50ml", 33.0),
                                             ("Lancome La Vie Est Belle EDP 100ml", 47.0)]),
        ("Good Girl EDP", "Carolina Herrera", [("Carolina Herrera Good Girl EDP 30ml", 28.0),
                                               ("Carolina Herrera Good Girl EDP 100ml", 52.0)])],
    "titles_omit_the_house": [
        ("Lancome Idole EDP", "Lancome", [("IDOLE EDP 50ml", 33.0), ("IDOLE EDP 100ml", 47.0)]),
        ("Hermes Terre D'Hermes EDT", "Hermes", [("Terre D'Hermes EDT 30ml", 28.0), ("Terre D'Hermes EDT 100ml", 52.0)])],
}


def _typed_side(pool, name, vendor, rows):
    """One side of a typed comparison: direct shop rows, matched by the real adapter and stashed by the real
    seed. The small bottle is its price so far."""
    hits = [ps._match_shopify_product(
        {"_store_currency": "BHD", "products": [{"title": title, "vendor": vendor, "handle": "item-%d" % i, "variants": [
            {"title": "Default Title", "price": "%.3f" % bhd, "available": True}]}]},
        name, "BHD", "shop%d.example.bh" % i, resolved_category=CAT) for i, (title, bhd) in enumerate(rows, 1)]
    svc = types.SimpleNamespace(_shopping_items_cache={}, _price_candidates=pool)
    scs.StructuredComparisonService._seed_shortcircuit_candidates(svc, name, kind="price_dicts", price_dicts=hits)
    info = scs._explicit_pair_products((name, "x"))[0]
    full, shown = scs._product_display_identity(info["brand"], info["name"], None, info["search_query"], False)
    return {"brand": info["brand"], "name": shown, "full_name": full, "category": CAT, "price": dict(hits[0]),
            "best_price": hits[0]["amount"]}


@pytest.mark.parametrize("more", [{}, NOT_LOST], ids=["pair_rule", "pair_rule_not_lost"])
@pytest.mark.parametrize("pair", list(TYPED_PAIRS))
def test_fix_a_typed_pair_keeps_its_right_prices(monkeypatch, pair, more):
    for switch in (None, "true"):
        _set(monkeypatch, switch=switch, ENABLE_FRAGRANCE_SIZE_RECONCILE_FIX="true", **more)
        pool = {}
        sides = [_typed_side(pool, *side) for side in TYPED_PAIRS[pair]]
        assert [side["brand"] for side in sides] == ["", ""]
        ps.reconcile_pair_fairness(sides, " vs ".join(side["name"] for side in sides), CAT, candidates_by_name=pool)
        assert [side["price"].get("amount") for side in sides] == [47.0, 52.0], switch


# Another perfume still joins the pool, as on main (Le Male for Scandal, Eros Flame for Eros): a later unit.
# (id, typed name, a Shopping row's title): with the switch off all of them join the pool
POOL_KEEPS = [
    ("the_right_row", "Versace Eros EDP", EROS_M),
    ("a_name_typed_with_50_ml", "Versace Eros EDP 50ml", EROS_M),
    ("the_title_omits_the_house", "Versace Eros EDP", "EROS EDP 100ML"),
    ("the_house_is_not_typed", "Good Girl EDP", "Carolina Herrera Good Girl EDP 100ml"),
    ("the_house_after_by", "Good Girl EDP", "Good Girl for Women, EDP 100ml by Carolina Herrera"),
    ("the_house_spelled_otherwise", YSL + " Libre EDP", "YSL Libre EDP 90ml"),
]
POOL_REFUSES = [
    ("a_letter", "Versace Eros EDP", EROS_W),
    ("a_letter_beside_a_stated_side", GUILTY_Q, GUILTY_W),
    ("a_word", "Versace Eros EDP", "Versace Eros Pour Femme EDP 100ml"),
    ("a_word_and_a_typed_size", "Versace Eros EDP 50ml", "Versace Eros Pour Femme EDP 100ml"),
]
# (id, typed name, the right row with its house at the end, a dearer row of another perfume)
HOUSE_AT_THE_END = [
    ("opium", "Opium EDP", "Opium EDP 100ml Saint Laurent", "Black Opium by Saint Laurent EDP Spray 100ml"),
    ("poison", "Poison EDT", "Poison Eau de Toilette 100ml - Christian Dior", "Hypnotic Poison by Christian Dior EDT 100ml"),
]
POOL_ROWS = POOL_KEEPS + POOL_REFUSES + [row[:3] for row in HOUSE_AT_THE_END]


def _joins(name, title, bhd=40.0):
    return title in [c["title"] for c in _pool(name, [(title, bhd)])]


@pytest.mark.parametrize("row", POOL_ROWS, ids=[r[0] for r in POOL_ROWS])
def test_new_switch_off_the_pool_is_as_today(monkeypatch, row):
    """So the switch on can only take rows away."""
    _set(monkeypatch, switch=None)
    assert _joins(*row[1:]) is True


@pytest.mark.parametrize("row", POOL_KEEPS, ids=[r[0] for r in POOL_KEEPS])
def test_new_the_pool_keeps_the_right_row(monkeypatch, row):
    """Another size, or a title without the house, is no gender reason."""
    _set(monkeypatch)
    assert _joins(*row[1:]) is True


@pytest.mark.parametrize("row", HOUSE_AT_THE_END, ids=[r[0] for r in HOUSE_AT_THE_END])
def test_swap_a_right_row_with_its_house_at_the_end_is_picked(monkeypatch, row):
    _set(monkeypatch)
    _rid, name, right, dearer = row
    assert _joins(name, right) is True
    best = ps.reselect_to_target_size(name, _pool(name, [(right, 45.0), (dearer, 52.0)]), 100.0)
    assert best["title"] == right


@pytest.mark.parametrize("row", POOL_REFUSES, ids=[r[0] for r in POOL_REFUSES])
def test_fix_the_pool_refuses_the_other_genders_bottle(monkeypatch, row):
    _set(monkeypatch)
    assert _joins(*row[1:]) is False


def test_swap_without_the_descriptor_axes_the_pool_reads_letters_only(monkeypatch):
    """ENABLE_VARIANT_DESCRIPTOR_AXES off: the display check gives no gender verdict, so only the twin guard acts.
    It refuses the letter; a title that states the women's side by a word joins, as on main."""
    _set(monkeypatch, "b", **{X10: "true"})
    assert _joins("Versace Eros EDP", EROS_W) is False
    assert _joins("Versace Eros EDP", "Versace Eros Pour Femme EDP 100ml") is True


@pytest.mark.parametrize("title", [GUILTY_W, "Gucci Guilty EDT W 3.0 oz"], ids=["ml", "oz"])
def test_swap_the_pool_writes_nothing_into_the_searchs_record(monkeypatch, title):
    """The 30-day mark and the second tier read that record. S is asked first, so the display check never
    notes its own refusal (S reads a letter before ounces only when the sizes are cut out)."""
    _set(monkeypatch)

    def seed():
        record = ps.m1cr_refusals_bind()
        return _joins(GUILTY_Q, title), record
    assert contextvars.copy_context().run(seed) == (False, [])


def test_new_with_the_exact_gate_off_the_pool_is_as_today(monkeypatch):
    _set(monkeypatch, ENABLE_EXACT_PRICE_GATE="false")
    assert _joins(GUILTY_Q, GUILTY_W) is True


def test_new_the_pool_of_another_category_is_unchanged(monkeypatch):
    for switch in (None, "true"):
        _set(monkeypatch, switch=switch)
        ps.set_resolved_price_category("fashion")
        assert _joins("Adidas Samba Shoes for Men", "Adidas Samba Shoes for Women", 45.0) is True


# (id, typed name, Shopping rows, the price the app shows at 100 ml on main)
AS_ON_MAIN = [
    ("another_perfume_is_hidden", "Dior Sauvage EDT",
     [("Dior Sauvage Elixir EDT 100ml", 48.0), ("Christian Dior Eau Sauvage EDT 100ml", 50.0),
      ("Dior Sauvage EDT 100ml", 55.0)], None),
    ("a_letter_before_the_size", "Creed Aventus for Her EDP",
     [("Creed Aventus EDP W 100Ml Spray", 95.0), ("Creed Aventus for Men EDP 100ml", 99.0)], 95.0),
]


@pytest.mark.parametrize("row", AS_ON_MAIN, ids=[r[0] for r in AS_ON_MAIN])
def test_last_the_app_shows_what_main_shows(monkeypatch, row):
    """Main picks the Elixir and hides it at the display: were that row taken away, Eau Sauvage would be shown."""
    _rid, name, rows, amount = row
    for switch in (None, "true"):
        _set(monkeypatch, switch=switch)
        best = ps.reselect_to_target_size(name, _pool(name, rows), 100.0)
        shown = best and ps.is_price_showable(name, dict(best), CAT, enforce_correctness=True)
        assert (best["amount"] if shown else None) == amount, switch
