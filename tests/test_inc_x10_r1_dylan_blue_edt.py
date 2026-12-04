"""INC-X10-R1 (ruling ORCH-X10R-A): the Versace Dylan Blue row of the INC-X10 line-gender table
(price_service._GENDER_FLIP_LINES, read under ENABLE_LISTING_MATCH_GUARD) is for that line's EDT
only. The EDT is the men's perfume and the EDP is the women's, so a query that states EDP must take
the women's listings. A query without a concentration, the other three lines and the guard off are
unchanged.

  test_red_*  RED at main 9cf3b6da: the wanted verdict with the guard ON; main refuses.
  test_pin_*  PIN: green at main and after the fix.
"""
import pytest

from app.services import price_service as ps

FLAG = "ENABLE_LISTING_MATCH_GUARD"
CAT = "fragrances"
EDP_QUERY = "Versace Dylan Blue EDP"
WOMENS_EDP_TITLES = (
    ("p_femme_sp", "VERSACE P/FEMME DYLAN BLUE EDP SP"),
    ("for_women_by_versace", "Dylan Blue for Women, edP 100ml by Versace"),
    ("pour_femme_spelled", "Versace Pour Femme Dylan Blue Eau de Parfum 100ml"),
)
TITLE_IDS = [t[0] for t in WOMENS_EDP_TITLES]
OFF_SPELLINGS = [None, "false", " FALSE ", "0", "garbage"]
OFF_IDS = ["unset", "false", "padFALSE", "zero", "garbage"]


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    import app.main  # noqa: F401  (FIRST: the dotenv-override hazard)

    monkeypatch.setenv("ENABLE_EXACT_PRICE_GATE", "true")
    monkeypatch.setenv("ENABLE_VARIANT_DESCRIPTOR_AXES", "true")
    for name in ("ENABLE_GENUINE_PRICE_PRIORITY", "ENABLE_PRICE_NOT_LOST", "ENABLE_MATCH_FOLD",
                 "ENABLE_MATCH_BASE_GUARDS", "WARMER_CONTEXT", FLAG):
        monkeypatch.delenv(name, raising=False)
    ps._extract_variant_descriptor_cached.cache_clear()
    yield
    ps._extract_variant_descriptor_cached.cache_clear()


def _guard(monkeypatch, value="true"):
    if value is None:
        monkeypatch.delenv(FLAG, raising=False)
    else:
        monkeypatch.setenv(FLAG, value)


def _sel(query, title, brand=""):
    return ps._selection_match(query, title, CAT, candidate_brand=brand)


def _price(title):
    return {"amount": 38.0, "currency": "BHD", "title": title, "url": "https://shop.example.bh/products/item-1",
            "retailer": "Shop Example", "in_stock": True, "source_method": "page_scrape", "estimated": False,
            "brand": "Versace"}


# ---------------------------------------------------------------------------
# RED: the EDP query takes the women's listings, guard ON
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("brand", ["Versace", ""], ids=["brand", "nobrand"])
@pytest.mark.parametrize("title", [t[1] for t in WOMENS_EDP_TITLES], ids=TITLE_IDS)
def test_red_edp_query_takes_the_womens_edp(monkeypatch, title, brand):
    _guard(monkeypatch)
    assert _sel(EDP_QUERY, title, brand) is True, "the women's EDP is the right listing: %s" % title


@pytest.mark.parametrize("title", [t[1] for t in WOMENS_EDP_TITLES], ids=TITLE_IDS)
def test_red_edp_listing_passes_the_display_and_cache_read_check(monkeypatch, title):
    _guard(monkeypatch)
    assert ps.backstop_identity_verdict(EDP_QUERY, title, CAT) == (True, None)


def test_red_edp_listing_is_cached(monkeypatch):
    _guard(monkeypatch)
    assert ps.should_cache_price(EDP_QUERY, _price(WOMENS_EDP_TITLES[1][1]), CAT) is True


def test_red_cached_edp_price_is_served(monkeypatch):
    """The real cache-read check, with the concentration in the name. (It builds its query without
    the variant field, so a price stored under the variant "EDP" is looked up again: a stated limit.)"""
    from app.services import structured_comparison_service as scs

    _guard(monkeypatch)
    assert scs._cache_price_identity_ok(_price(WOMENS_EDP_TITLES[1][1]), "", EDP_QUERY, CAT) is True


# ---------------------------------------------------------------------------
# PINS
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("title", ["Dylan Blue for Women, edP 100ml by Versace", "VERSACE P/FEMME DYLAN BLUE EDP SP",
                                   "Versace Pour Femme Dylan Blue EDT 100ml"], ids=["for_women_edp", "p_femme_edp", "pour_femme_edt"])
def test_pin_edt_query_refuses_the_womens_listings(monkeypatch, title):
    _guard(monkeypatch)
    assert _sel("Versace Dylan Blue EDT", title, "Versace") is False


@pytest.mark.parametrize("title", ["Dylan Blue for Men, edT 100ml by Versace", "VERSACE P/HOMME DYLAN BLUE EDT 100ML"],
                         ids=["for_men_edt", "p_homme_edt"])
def test_pin_edp_query_refuses_the_mens_edt_listings(monkeypatch, title):
    _guard(monkeypatch)
    assert _sel(EDP_QUERY, title, "Versace") is False


def test_pin_query_without_a_concentration_keeps_the_mens_side(monkeypatch):
    """INC-X10's own row: a plain "Versace Dylan Blue" still refuses the women's EDP, guard ON."""
    _guard(monkeypatch)
    assert _sel("Versace Dylan Blue", "Versace Dylan Blue Pour Femme Eau de Parfum 100ml", "Versace") is False


@pytest.mark.parametrize("title", ["VERSACE P/HOMME DYLAN BLUE EDT 100ML", "Dylan Blue for Men, edT 100ml by Versace",
                                   "Versace Dylan Blue EDT 100ml"], ids=["p_homme", "for_men", "plain"])
def test_pin_edt_query_takes_the_mens_edt(monkeypatch, title):
    _guard(monkeypatch)
    assert _sel("Versace Dylan Blue EDT", title, "Versace") is True


@pytest.mark.parametrize("query,title", [
    ("Versace Eros EDP", "Versace Eros for Women EDP 100ml"),
    ("Creed Aventus EDP", "Creed Aventus for Her EDP 75ml"),
    ("Dolce & Gabbana Light Blue EDP", "Dolce & Gabbana Light Blue Pour Homme EDP 125ml"),
], ids=["eros", "aventus", "light_blue"])
def test_pin_other_lines_unchanged_for_an_edp_query(monkeypatch, query, title):
    """The concentration test is for the Dylan Blue row only."""
    _guard(monkeypatch)
    assert _sel(query, title) is False


@pytest.mark.parametrize("value", OFF_SPELLINGS, ids=OFF_IDS)
def test_pin_guard_off_is_the_base_verdict(monkeypatch, value):
    _guard(monkeypatch, value)
    for _tid, title in WOMENS_EDP_TITLES:
        assert _sel(EDP_QUERY, title, "Versace") is True
        assert ps.backstop_identity_verdict(EDP_QUERY, title, CAT) == (True, None)
    assert _sel("Versace Dylan Blue", "Versace Dylan Blue Pour Femme Eau de Parfum 100ml", "Versace") is True
    assert _sel("Versace Dylan Blue EDT", "Versace Pour Femme Dylan Blue EDT 100ml", "Versace") is True
