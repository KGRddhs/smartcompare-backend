"""INC-M1c-R TWIN GUARDS (ENABLE_MATCH_TWIN_GUARDS, default OFF, read per call; rulings ORCH-M1CR-A, -B).

Shops write a perfume's gender as a letter: "(M)", "(W)", "(U)", or a bare capital beside the
concentration ("Edt M 100Ml"). The matcher reads words only, so "Versace Eros EDP" accepts
"Versace Eros (W) EDP 100ML", which is another perfume. With the switch on, for fragrances only
and refuse-only:

  S1  the query states one side and the title the other: refused;
  S2  the query states the women's side, the title none, and the query names one of five men's
      lines and nothing more: refused;
  S3  the query states no side, the title one side by a letter, and the query names an INC-X10 line
      and nothing more: refused when that is not the plain bottle's side (only while
      ENABLE_LISTING_MATCH_GUARD is on);
  R   the pair-size re-selection runs the matcher for perfumes too, as it does for every other
      category;
  J   a page whose JSON-LD row S refused gives no price, instead of the first price on the page;
  and the display check runs S1.

  test_red_*  RED at main 9cf3b6da, 34 nodes, AssertionError only: the wanted result, switch on.
  test_pin_*  PIN: green at main and after the change.
  test_new_*  added with the change: the 30-day mark, and details the rows above leave open.

Cells: "b" = only ENABLE_EXACT_PRICE_GATE on; "p" = production (INC-X10's guard and the descriptor
axes on too). Hermetic: pure functions, synthetic rows of a synthetic shop, no network. Pure ASCII.
"""
from __future__ import annotations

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

# The re-selection cases: the query, its own 50 ml bottle, the rows of one shop, the 100 ml row the
# matcher accepts (None: there is none), the 100 ml row it refuses and the pair rule prices at main.
SCANDAL = (JPG + " Scandal Pour Homme EDT", JPG + " Scandal Pour Homme EDT 50ml",
           [(JPG + " Scandal EDT 100ml", 36), (JPG + " Scandal Pour Homme EDT 50ml", 30),
            (JPG + " Le Male EDT 100ml", 32)],
           JPG + " Scandal EDT 100ml", JPG + " Le Male EDT 100ml")
EROS_50 = "Versace Eros (M) EDP 50ML"
EROS = ("Versace Eros EDP", EROS_50,
        [(EROS_W, 36), (EROS_50, 30), ("Versace Eros Flame EDP 100ML", 33)],
        None, "Versace Eros Flame EDP 100ML")


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    import app.main  # noqa: F401  (FIRST: the dotenv-override hazard)

    for name in list(os.environ):
        if name.startswith("ENABLE_") or name == "WARMER_CONTEXT":
            monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("ENABLE_EXACT_PRICE_GATE", "true")
    ps._extract_variant_descriptor_cached.cache_clear()
    yield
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


def _pair_price(case):
    """The price of `case`'s query beside a 100 ml partner, starting from its own 50 ml bottle. The
    candidates are stashed by the real Tier-1 seed, the pair rule is the real one."""
    query, own_bottle, rows, _right, _wrong = case
    items = [{"title": title, "price": "BHD %.3f" % bhd, "source": "Perfume House",
              "link": SHOP + "products/item-%d" % i} for i, (title, bhd) in enumerate(rows, 1)]
    svc = types.SimpleNamespace(_shopping_items_cache={query: items}, _price_candidates={})
    scs.StructuredComparisonService._seed_shortcircuit_candidates(
        svc, query, kind="tier1_shopping", currency="BHD", shopping_region="bh")
    price = next(dict(c["raw_data"]) for c in svc._price_candidates[query] if c["title"] == own_bottle)
    side = {"full_name": query, "name": query, "category": CAT, "price": price, "best_price": price["amount"]}
    other = dict(_price(9, "Dior Sauvage EDT 100ml", 48.0), size="100ml")
    partner = {"full_name": "Dior Sauvage EDT", "name": "Dior Sauvage EDT", "category": CAT, "price": other,
               "best_price": 48.0}
    ps.reconcile_pair_fairness([side, partner], query + " vs Dior Sauvage EDT", CAT,
                               candidates_by_name=svc._price_candidates)
    return side["price"]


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


def _page_price():
    price = ps.extract_price_from_html(GUILTY_PAGE, GUILTY_Q, "BHD", "shop.example.bh",
                                       SHOP + "product/item-1", category=CAT)
    return price and price["amount"]


def _ids(nodes):
    return ["%s-%s" % (cell, row[0]) for cell, row in nodes]


# ---------------------------------------------------------------------------
# RED: 34 nodes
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


@pytest.mark.parametrize("case", [SCANDAL, EROS], ids=["scandal_le_male", "eros_flame"])
def test_red_pair_size_reselection_keeps_to_the_matcher(monkeypatch, case):
    """The 100 ml row the matcher refuses never becomes the price: the accepted 100 ml row does, or
    the side waits (no price) when there is none."""
    _set(monkeypatch)
    price = _pair_price(case)
    assert price.get("title") == case[3], price
    if case[3] is None:
        assert (price.get("amount"), price.get("reason")) == (None, "size_mismatch"), price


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
    for case in (SCANDAL, EROS):
        assert _pair_price(case)["title"] == case[4]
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

async def _search(monkeypatch, titles, switch):
    """(price, negative-cache writes) of one full price search for "Versace Eros EDP" 100 ml: no network,
    the shopping list holds `titles` only, the last resort is a fixed estimate (PC2's harness)."""
    _set(monkeypatch, switch=switch)
    items = [{"title": t, "price": "$90.00", "source": "Perfume House", "link": SHOP + "products/item-%d" % i}
             for i, t in enumerate(titles, 1)]
    svc, marks, _calls = _stub_cascade(monkeypatch, shopping=items)
    for attr in ("_price_candidates", "_shopping_items_cache", "_parked_price"):
        monkeypatch.setattr(svc, attr, {})  # the service is a process singleton
    price = await svc._get_price(brand="Versace", name="Eros EDP", variant="100ml", region="bahrain",
                                 search_query="Versace Eros EDP 100ml", nocache=True, category=CAT)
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


# (id, query, title, brand, accepted with the switch on, other switches)
NOT_LOST = {"ENABLE_PRICE_NOT_LOST": "true"}
DETAILS = [
    ("s1_word_after_a_bar", GUILTY_Q, "Gucci Guilty EDT 90ml | For Women", "Gucci", False, {}),
    ("s2_sized_query", "Creed Aventus for Her EDP 75ml", "Creed Aventus EDP 75ml", "Creed", False, {}),
    ("s2_word_after_colons", "Creed Aventus for Her EDP", "Creed Aventus EDP 75ml :: For Women", "Creed", True, {}),
    ("s3_bare_letter", "Versace Eros EDP", "Versace Eros L Edp 100Ml", "Versace", False, {}),
    ("s3_hawas", "Rasasi Hawas EDP", "Rasasi Hawas (W) EDP 100ml", "Rasasi", True, {}),
    ("s3_hawas_not_lost", "Rasasi Hawas EDP", "Rasasi Hawas (W) EDP 100ml", "Rasasi", False, NOT_LOST),
    ("s3_flanker", "Versace Eros Flame EDP", "Versace Eros Flame (W) EDP 100ML", "Versace", True, {}),
    ("s3_shop_word_after_a_bar", "Versace Eros EDP", "Versace Eros EDP 100ml | Women's World", "Versace", True, {}),
    ("letter_after_a_bar", DG + " Light Blue EDT", DG + " Light Blue EDT 100ml | Perfumes (M)", "", True, {}),
    ("the_querys_own_letter", "Puredistance M for Her EDP", "Puredistance M EDP 60ml", "", True, {}),
]


@pytest.mark.parametrize("row", DETAILS, ids=[r[0] for r in DETAILS])
def test_new_details_of_the_rules(monkeypatch, row):
    _set(monkeypatch, **row[5])
    assert _sel(*row[1:4]) is row[4]


def test_new_a_jsonld_row_the_matcher_itself_refuses_leaves_the_page_as_today(monkeypatch):
    """J ends a page only for a row the matcher accepted and S refused."""
    page = GUILTY_PAGE.replace(GUILTY_W, "Gucci Bloom (W) EDT 90ML")
    amounts = []
    for switch in (None, "true"):
        _set(monkeypatch, switch=switch)
        price = ps.extract_price_from_html(page, GUILTY_Q, "BHD", "shop.example.bh",
                                           SHOP + "product/item-1", category=CAT)
        amounts.append(price and price["amount"])
    assert amounts == [27.0, 27.0]


def _row_100(title):
    """A 100 ml row as the re-selection sees it: most shops' price rows carry no brand field."""
    price = dict(_price(2, title, 28.0), size="100ml")
    del price["brand"]
    return {"value": 28.0, "size": "100ml", "source_method": "page_scrape", "title": title, "raw_data": price}


# (id, product name, its own house, the 100 ml title, taken with the switch on)
RESELECT_ROWS = [
    ("the_name_is_typed_with_50_ml", "Versace Eros EDP 50ml", "Versace", EROS_M, True),
    ("house_less_right_title", "Versace Eros EDP", "Versace", "EROS EDP 100ML", True),
    ("house_less_flanker", "Versace Eros EDP", "Versace", "EROS FLAME EDP 100ML", False),
    ("house_less_other_perfume", SCANDAL[0], JPG, "LE MALE EDT 100ml", False),
    ("le_male", SCANDAL[0], JPG, SCANDAL[4], False),
    ("eros_flame", "Versace Eros EDP", "Versace", EROS[4], False),
    ("another_house", "Montblanc Legend EDP", "Montblanc", "Azzaro Legend EDP 100ml", False),
]


@pytest.mark.parametrize("row", RESELECT_ROWS, ids=[r[0] for r in RESELECT_ROWS])
def test_new_reselection_reads_the_matcher_with_the_products_own_house(monkeypatch, row):
    """The sizes are stripped (the size is the re-selection's own target) and the house comes from the
    product, so a right title that omits it is taken and another perfume never is."""
    _set(monkeypatch)
    best = ps.reselect_to_target_size(row[1], [_row_100(row[3])], 100.0, brand=row[2])
    assert (best is not None) is row[4], best


@pytest.mark.parametrize("more", [{}, NOT_LOST], ids=["pair_rule", "pair_rule_not_lost"])
def test_new_the_pair_rule_hands_the_house_on(monkeypatch, more):
    _set(monkeypatch, **more)
    side = {"full_name": "Versace Eros EDP", "name": "Eros EDP", "brand": "Versace", "category": CAT,
            "price": dict(_price(1, EROS_50, 30.0), size="50ml"), "best_price": 30.0}
    partner = {"full_name": "Dior Sauvage EDT", "name": "Sauvage EDT", "brand": "Dior", "category": CAT,
               "price": dict(_price(9, "Dior Sauvage EDT 100ml", 48.0), size="100ml"), "best_price": 48.0}
    ps.reconcile_pair_fairness([side, partner], "Versace Eros EDP vs Dior Sauvage EDT", CAT,
                               candidates_by_name={"Versace Eros EDP": [_row_100("EROS EDP 100ML")]})
    assert side["price"].get("title") == "EROS EDP 100ML", side["price"]
