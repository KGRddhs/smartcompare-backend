"""INC-X10-R2 (ruling ORCH-DATA-A, way A): the plain bottle of seven more two-sided perfume lines.

A search that names one of seven perfumes (house words and line words) and nothing more must not
pick a listing that states the other gender than the line's plain bottle. The rule is asked in the
selection gate only, on a pair the base matcher accepted, behind its own switch
ENABLE_LISTING_MATCH_PLAIN_LINES (default off) and ENABLE_LISTING_MATCH_GUARD, and it stands down
while ENABLE_PRODUCT_RESOLVER is on. The display check, the cache read, the exact-match gate and the
axis check are not touched.

  test_red_*  RED at main 2eb61658 (75 nodes): both switches on, the resolver off; main accepts the
              pair, the wanted verdict is refused.
  test_pin_*  PIN (77 nodes): green at main and after the change.

Hermetic: pure functions over synthetic candidates and a synthetic host; no network. Pure ASCII,
LF; a character of another script is built with chr().
"""
import pytest

from app.services import price_service as ps

GUARD = "ENABLE_LISTING_MATCH_GUARD"
PLAIN = "ENABLE_LISTING_MATCH_PLAIN_LINES"
RESOLVER = "ENABLE_PRODUCT_RESOLVER"
CAT = "fragrances"
NEW_TABLE = "_GENDER_FLIP_PLAIN_LINES"
NEW_FUNCTION = "_plain_line_twin_refused"


def _cp(*points):
    return "".join(chr(p) for p in points)


RIJALI = _cp(0x631, 0x62C, 0x627, 0x644, 0x64A)
ATR = _cp(0x639, 0x637, 0x631)
ZH_MEN = _cp(0x7537, 0x58EB)
ZH_WOMEN = _cp(0x5973, 0x58EB)
MALE_SIGN = _cp(0x2642)
FEMALE_SIGN = _cp(0x2640)
MAN_EMOJI = _cp(0x1F468)

CK, CH, GU, PR = "Calvin Klein", "Carolina Herrera", "Guess", "Paco Rabanne"
ET_M_EDT = "Calvin Klein Eternity for Men Natural Spray EDT 100ml"
ET_M_EDP = "Calvin Klein Eternity for Men Natural Spray EDP 200ml"
EU_M = "Calvin Klein Euphoria for Men Natural Spray EDT 50ml"
OB_M = "Obsession for Men, edT 125ml by Calvin Klein"
VIP_M = "212 VIP MEN for Men, edT 100ml by Carolina Herrera"
MA_M = "Marciano for Men, edT 100ml by Guess"
SE_M = "Guess Seductive Homme  For Men Eau De Toilette 100Ml Natural Spray"
BX_W = "Black XS for Her EDP"
OB_W = "Obsession for Women, edP 100ml by Calvin Klein"

# The eight proof pairs of the spec's section 2: (id, search, house as the brand field, the twin's listing)
PAIRS = [
    ("eternity_men_edt", "Calvin Klein Eternity", CK, ET_M_EDT),
    ("eternity_men_edp", "Calvin Klein Eternity", CK, ET_M_EDP),
    ("euphoria_men_edt", "Calvin Klein Euphoria", CK, EU_M),
    ("obsession_men_edt", "Calvin Klein Obsession", CK, OB_M),
    ("212_vip_men_edt", "Carolina Herrera 212 VIP", CH, VIP_M),
    ("marciano_men_edt", "Guess Marciano", GU, MA_M),
    ("seductive_homme_edt", "Guess Seductive", GU, SE_M),
    ("black_xs_for_her_edp", "Paco Rabanne Black XS", PR, BX_W),
]
PAIR_IDS = [p[0] for p in PAIRS]
# B: no brand field; not Black XS (its title holds no house, so main refuses it already)
PAIRS_NOBRAND = [p for p in PAIRS if p[0] != "black_xs_for_her_edp"]
# C and F: other house spellings and the padding the rule allows (id, search, brand field, title)
CF_ROWS = {
    "house_ck": ("CK Obsession", CK, OB_M),
    "house_rabanne": ("Rabanne Black XS", PR, BX_W),
    "pad_perfume": ("Calvin Klein Obsession perfume", CK, OB_M),
    "pad_by": ("Obsession by Calvin Klein", CK, OB_M),
    "pad_fragrance": ("Calvin Klein Obsession fragrance", CK, OB_M),
    "pad_spray": ("Calvin Klein Obsession spray", CK, OB_M),
    "marks_brackets": ("Obsession (Calvin Klein)", CK, OB_M),
}
# H: rows whose searches the selection gate re-infers as fragrances when the category is "other"
H_IDS = ("212_vip_men_edt", "black_xs_for_her_edp")

# PIN selection rows: (id, search, brand field, title, main's verdict = the wanted one)
P1_RIGHT = [
    ("right_euphoria_women", "Calvin Klein Euphoria", CK, "Calvin Klein Euphoria for Women Natural Spray EDP 100ml", True),
    ("right_obsession_women", "Calvin Klein Obsession", CK, OB_W, True),
    ("right_212_vip_women", "Carolina Herrera 212 VIP", CH, "212 VIP for Women, edP 80ml by Carolina Herrera", True),
    ("right_marciano_women", "Guess Marciano", GU, "Marciano for Women, edP 100ml by Guess", True),
    ("right_eternity_women", "Calvin Klein Eternity", CK, "Calvin Klein Eternity for Women EDP 100ml", True),
    ("right_seductive_women", "Guess Seductive", GU, "Guess Seductive for Women EDT 75ml", True),
    ("right_black_xs_men", "Paco Rabanne Black XS", PR, "Paco Rabanne Black XS for Men EDT 100ml", True),
]
P2_NO_OR_BOTH_SIDES = [
    ("noside_212_vip_w", "Carolina Herrera 212 VIP", CH, "212 VIP W", True),
    ("noside_eternity", "Calvin Klein Eternity", CK, "Calvin Klein Eternity EDP 100ml", True),
    ("bothsides_eternity", "Calvin Klein Eternity", CK, "Calvin Klein Eternity EDP for Men and Women 100ml", True),
    ("noside_black_xs", "Paco Rabanne Black XS", PR, "Paco Rabanne Black XS EDT 100ml", True),
]
P3_CONC_OR_SIZE = [
    ("conc_eternity_edt_men", "Calvin Klein Eternity EDT", CK, ET_M_EDT, True),
    ("conc_obsession_edt_men", "Calvin Klein Obsession EDT", CK, OB_M, True),
    ("conc_212_vip_edt_men", "Carolina Herrera 212 VIP EDT", CH, VIP_M, True),
    ("conc_marciano_edt_men", "Guess Marciano EDT", GU, MA_M, True),
    ("conc_black_xs_edp_her", "Paco Rabanne Black XS EDP", PR, BX_W, True),
    ("conc_euphoria_edt_men", "Calvin Klein Euphoria EDT", CK, EU_M, True),
    ("held_eternity_edp_men", "Calvin Klein Eternity EDP", CK, ET_M_EDP, True),
    ("held_seductive_edt_homme", "Guess Seductive EDT", GU, SE_M, True),
    ("size_obsession_125ml_men", "Calvin Klein Obsession 125ml", CK, OB_M, True),
    ("size_obsession_100ml_men", "Calvin Klein Obsession 100ml", CK, "Obsession for Men, edT 100ml by Calvin Klein", True),
]
P4_GENDERED = [
    ("gendered_eternity_for_men", "Calvin Klein Eternity for Men", CK, ET_M_EDT, True),
    ("gendered_euphoria_men", "Calvin Klein Euphoria Men", CK, EU_M, True),
    ("gendered_black_xs_for_her", "Paco Rabanne Black XS for Her", PR, BX_W, True),
]
P5_MORE_OR_LESS = [
    ("flanker_eternity_aqua", "Calvin Klein Eternity Aqua", CK, "Calvin Klein Eternity Aqua for Men EDT 100ml", True),
    ("flanker_euphoria_intense", "Calvin Klein Euphoria Intense", CK, "Calvin Klein Euphoria Intense for Men EDT 100ml", True),
    ("flanker_212_vip_black", "Carolina Herrera 212 VIP Black", CH, "Carolina Herrera 212 VIP Black for Men EDP 100ml", True),
    ("flanker_seductive_noir", "Guess Seductive Noir", GU, "Guess Seductive Noir Homme for Men EDT 100ml", True),
    ("nohouse_eternity", "Eternity", "", "Eternity for Men EDT 100ml", True),
    ("nohouse_eternity_size", "Eternity 100ml", "", "Eternity for Men EDT 100ml", True),
    ("other_house_eternity", "Dunhill Eternity", "Dunhill", "Dunhill Eternity for Men EDT 100ml", True),
]
P6_UNKNOWN_WORD = [
    ("unknown_gift", "Calvin Klein Eternity gift", CK, ET_M_EDT, True),
    ("unknown_unisex", "Calvin Klein Eternity unisex", CK, ET_M_EDT, True),
    ("unknown_original", "Calvin Klein Eternity original", CK, ET_M_EDT, True),
    ("unknown_new", "Calvin Klein Eternity new", CK, ET_M_EDT, True),
    ("unread_cologne", "Calvin Klein Eternity Cologne", CK, ET_M_EDT, False),
    ("unread_toilette", "Calvin Klein Eternity Toilette", CK, ET_M_EDT, False),
    ("unread_eau_de_toilette_hyphens", "Calvin Klein Eternity Eau-de-Toilette", CK, ET_M_EDT, False),
    ("unread_arabic_mens", "Calvin Klein Eternity " + RIJALI, CK, ET_M_EDT, False),
    ("unread_arabic_perfume", "Calvin Klein Eternity " + ATR, CK, ET_M_EDT, False),
]
P7_UNKNOWN_CHAR = [
    ("otherscript_chinese_men", "Calvin Klein Eternity " + ZH_MEN, CK, ET_M_EDT, True),
    ("otherscript_male_sign", "Calvin Klein Eternity " + MALE_SIGN, CK, ET_M_EDT, True),
    ("otherscript_man_emoji", "Calvin Klein Eternity " + MAN_EMOJI, CK, ET_M_EDT, True),
    ("otherscript_chinese_women", "Paco Rabanne Black XS " + ZH_WOMEN, PR, BX_W, True),
    ("otherscript_female_sign", "Paco Rabanne Black XS " + FEMALE_SIGN, PR, BX_W, True),
    ("otherchar_pipe", "Calvin Klein Eternity | for men", CK, ET_M_EDT, True),
    ("otherchar_plus", "Calvin Klein Eternity + for men", CK, ET_M_EDT, False),
    ("otherchar_slash", "Calvin Klein Eternity / men", CK, ET_M_EDT, True),
    ("overlong_side_after_the_cap", "Calvin Klein Eternity" + " " * 500 + "for men", CK, ET_M_EDT, True),
    ("overlong_padding_after_the_cap", "Calvin Klein Eternity" + " " * 600 + "perfume", CK, ET_M_EDT, True),
]
PIN_SELECTION_ROWS = P1_RIGHT + P2_NO_OR_BOTH_SIDES + P3_CONC_OR_SIZE + P4_GENDERED + P5_MORE_OR_LESS \
    + P6_UNKNOWN_WORD + P7_UNKNOWN_CHAR

# The five more switch mixes (G, P12): extra switches set; AXES_OFF removes ENABLE_VARIANT_DESCRIPTOR_AXES
AXES_OFF = "AXES_OFF"
MIXES = {
    "not_lost": {"ENABLE_PRICE_NOT_LOST": "true"},
    "twin": {"ENABLE_MATCH_TWIN_GUARDS": "true"},
    "fold_base": {"ENABLE_MATCH_FOLD": "true", "ENABLE_MATCH_BASE_GUARDS": "true"},
    "all": {"ENABLE_PRICE_NOT_LOST": "true", "ENABLE_MATCH_TWIN_GUARDS": "true", "ENABLE_MATCH_FOLD": "true",
            "ENABLE_MATCH_BASE_GUARDS": "true", "ENABLE_DATA_GUARDS_V2": "true"},
    "axes_off": AXES_OFF,
}
MIX_IDS = sorted(MIXES)
OFF_SPELLINGS = [None, "false", " FALSE ", "0", "garbage"]
OFF_IDS = ["unset", "false", "padFALSE", "zero", "garbage"]


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    import app.main  # noqa: F401  (FIRST: the dotenv-override hazard)

    monkeypatch.setenv("ENABLE_EXACT_PRICE_GATE", "true")
    monkeypatch.setenv("ENABLE_VARIANT_DESCRIPTOR_AXES", "true")
    for name in ("ENABLE_GENUINE_PRICE_PRIORITY", "ENABLE_PRICE_NOT_LOST", "ENABLE_MATCH_FOLD",
                 "ENABLE_MATCH_BASE_GUARDS", "WARMER_CONTEXT", "ENABLE_MATCH_TWIN_GUARDS",
                 "ENABLE_DATA_GUARDS_V2", RESOLVER, GUARD, PLAIN):
        monkeypatch.delenv(name, raising=False)
    ps._extract_variant_descriptor_cached.cache_clear()
    yield
    ps._extract_variant_descriptor_cached.cache_clear()


def _set(mp, name, value):
    if value is None:
        mp.delenv(name, raising=False)
    else:
        mp.setenv(name, value)


def _switches(mp, guard="true", plain="true"):
    _set(mp, GUARD, guard)
    _set(mp, PLAIN, plain)
    ps._extract_variant_descriptor_cached.cache_clear()


def _mix(mp, mix):
    extra = MIXES[mix]
    if extra == AXES_OFF:
        mp.delenv("ENABLE_VARIANT_DESCRIPTOR_AXES", raising=False)
    else:
        for name, value in extra.items():
            mp.setenv(name, value)
    ps._extract_variant_descriptor_cached.cache_clear()


def _sel(query, title, brand="", category=CAT):
    return ps._selection_match(query, title, category, candidate_brand=brand)


def _cand(title, house, amount=38.0, n=1):
    return {"amount": amount, "currency": "BHD", "title": title, "url": "https://shop.example.bh/products/item-%d" % n,
            "retailer": "Shop Example", "in_stock": True, "source_method": "page_scrape", "estimated": False,
            "brand": house}


def _pair(pid):
    for row in PAIRS:
        if row[0] == pid:
            return row
    raise KeyError(pid)


class _RecordingRows:
    """Stands in for the new table and counts every iteration (an exhausted pass counts too)."""

    def __init__(self, real):
        self.real = tuple(real or ())
        self.iterations = 0

    def __iter__(self):
        for item in self.real:
            self.iterations += 1
            yield item
        self.iterations += 1

    def __len__(self):
        return len(self.real)


def _install_recorder(mp):
    rec = _RecordingRows(getattr(ps, NEW_TABLE, ()))
    mp.setattr(ps, NEW_TABLE, rec, raising=False)
    return rec


# ---------------------------------------------------------------------------
# RED (75): both switches on, the resolver off; main accepts, wanted refused
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("pid,query,house,title", PAIRS, ids=PAIR_IDS)
def test_red_a_selection_refuses_the_twin(monkeypatch, pid, query, house, title):
    """A (8): the house as the brand field."""
    _switches(monkeypatch)
    assert _sel(query, title, house) is False, pid


@pytest.mark.parametrize("pid,query,house,title", PAIRS_NOBRAND, ids=[p[0] for p in PAIRS_NOBRAND])
def test_red_b_selection_refuses_the_twin_without_brand(monkeypatch, pid, query, house, title):
    """B (7): no brand field."""
    _switches(monkeypatch)
    assert _sel(query, title, "") is False, pid


@pytest.mark.parametrize("rid", ["house_ck", "house_rabanne"])
def test_red_c_other_house_spellings(monkeypatch, rid):
    """C (2): "CK Obsession", "Rabanne Black XS"."""
    _switches(monkeypatch)
    query, house, title = CF_ROWS[rid]
    assert _sel(query, title, house) is False, rid


@pytest.mark.parametrize("pid,query,house,title", PAIRS, ids=PAIR_IDS)
def test_red_d_cache_write_refused(monkeypatch, pid, query, house, title):
    """D (8): should_cache_price refuses the twin."""
    _switches(monkeypatch)
    assert ps.should_cache_price(query, _cand(title, house), CAT) is False, pid


def test_red_e_select_best_takes_the_plain_bottle(monkeypatch):
    """E: the plain bottle (28.0) over the cheaper twin (25.0)."""
    _switches(monkeypatch)
    best = ps.select_best([_cand(OB_M, CK, 25.0, 1), _cand(OB_W, CK, 28.0, 2)], "Calvin Klein Obsession", CAT,
                          drop_out_of_stock=False)
    assert best is not None and best["amount"] == 28.0, best


def test_red_e_twin_alone_gives_no_price(monkeypatch):
    _switches(monkeypatch)
    only = ps.select_best([_cand(OB_M, CK, 25.0, 1)], "Calvin Klein Obsession", CAT, drop_out_of_stock=False)
    assert only is None, only


@pytest.mark.parametrize("rid", ["pad_perfume", "pad_by", "pad_fragrance", "pad_spray", "marks_brackets"])
def test_red_f_padding_the_rule_allows(monkeypatch, rid):
    """F (5): the padding words and the marks the rule allows."""
    _switches(monkeypatch)
    query, house, title = CF_ROWS[rid]
    assert _sel(query, title, house) is False, rid


@pytest.mark.parametrize("mix", MIX_IDS)
@pytest.mark.parametrize("pid,query,house,title", PAIRS, ids=PAIR_IDS)
def test_red_g_selection_refuses_the_twin_in_more_mixes(monkeypatch, pid, query, house, title, mix):
    """G (40): A in five more switch mixes."""
    _switches(monkeypatch)
    _mix(monkeypatch, mix)
    assert _sel(query, title, house) is False, (pid, mix)


@pytest.mark.parametrize("pid", H_IDS)
def test_red_h_category_other_reinferred(monkeypatch, pid):
    """H (2): the category given as "other"; the gate re-infers fragrances for these searches."""
    _switches(monkeypatch)
    _pid, query, house, title = _pair(pid)
    assert _sel(query, title, house, category="other") is False, pid


def test_red_h_category_in_capitals(monkeypatch):
    """H: the category "Fragrances" in capitals is fragrances."""
    _switches(monkeypatch)
    _pid, query, house, title = _pair("obsession_men_edt")
    assert _sel(query, title, house, category="Fragrances") is False


# ---------------------------------------------------------------------------
# PINS (77): green at main and after
# ---------------------------------------------------------------------------

def _pin_row(mp, row):
    _switches(mp)
    rid, query, house, title, want = row
    assert bool(_sel(query, title, house)) is want, rid


@pytest.mark.parametrize("row", P1_RIGHT, ids=[r[0] for r in P1_RIGHT])
def test_pin_p1_right_listing_for_the_plain_search(monkeypatch, row):
    _pin_row(monkeypatch, row)


@pytest.mark.parametrize("row", P2_NO_OR_BOTH_SIDES, ids=[r[0] for r in P2_NO_OR_BOTH_SIDES])
def test_pin_p2_title_with_no_side_or_both(monkeypatch, row):
    _pin_row(monkeypatch, row)


@pytest.mark.parametrize("row", P3_CONC_OR_SIZE, ids=[r[0] for r in P3_CONC_OR_SIZE])
def test_pin_p3_concentration_or_size_keeps_mains_verdict(monkeypatch, row):
    _pin_row(monkeypatch, row)


@pytest.mark.parametrize("row", P4_GENDERED, ids=[r[0] for r in P4_GENDERED])
def test_pin_p4_gendered_search(monkeypatch, row):
    _pin_row(monkeypatch, row)


@pytest.mark.parametrize("row", P5_MORE_OR_LESS, ids=[r[0] for r in P5_MORE_OR_LESS])
def test_pin_p5_more_than_the_line_no_house_other_house(monkeypatch, row):
    _pin_row(monkeypatch, row)


@pytest.mark.parametrize("row", P6_UNKNOWN_WORD, ids=[r[0] for r in P6_UNKNOWN_WORD])
def test_pin_p6_word_the_rule_does_not_know(monkeypatch, row):
    _pin_row(monkeypatch, row)


def test_pin_p6_function_refuses_none_of_the_unknown_words_and_chars(monkeypatch):
    """P6 function node: the new function, when it exists, answers False for the nine rows of P6 and
    the nine of P7 (both switches on, the resolver off). At main it does not exist: the node passes."""
    fn = getattr(ps, NEW_FUNCTION, None)
    if fn is None:
        return
    _switches(monkeypatch)
    for rid, query, house, title, _want in P6_UNKNOWN_WORD + P7_UNKNOWN_CHAR:
        c_vd = ps.extract_variant_descriptor(title, CAT, house)
        assert fn(query, c_vd, CAT) is False, rid


@pytest.mark.parametrize("row", P7_UNKNOWN_CHAR, ids=[r[0] for r in P7_UNKNOWN_CHAR])
def test_pin_p7_character_the_rule_does_not_know(monkeypatch, row):
    _pin_row(monkeypatch, row)


@pytest.mark.parametrize("pid,query,house,title", PAIRS, ids=PAIR_IDS)
def test_pin_p8_display_check_untouched(monkeypatch, pid, query, house, title):
    """P8 (8): the display check and the cache read (backstop) stay (True, None) for the pairs."""
    _switches(monkeypatch)
    assert ps.backstop_identity_verdict(query, title, CAT) == (True, None), pid


def test_pin_p8_cache_read_typed_text_as_name(monkeypatch):
    from app.services import structured_comparison_service as scs

    _switches(monkeypatch)
    assert scs._cache_price_identity_ok(_cand(OB_M, CK), "", "Calvin Klein Obsession", CAT) is True


def test_pin_p8_cache_read_concentration_parked_in_the_variant(monkeypatch):
    """The cache read builds its text from brand and name ("EDT 125ml" parked in the variant)."""
    from app.services import structured_comparison_service as scs

    _switches(monkeypatch)
    assert scs._cache_price_identity_ok(_cand(OB_M, CK), CK, "Obsession", CAT) is True


def _accepted_and_cached_with_recorder(mp):
    rec = _install_recorder(mp)
    for pid, query, house, title in PAIRS:
        assert _sel(query, title, house) is True, pid
        assert ps.should_cache_price(query, _cand(title, house), CAT) is True, pid
    assert rec.iterations == 0, rec.iterations


@pytest.mark.parametrize("value", OFF_SPELLINGS, ids=OFF_IDS)
def test_pin_p9_new_switch_off_is_mains_verdict(monkeypatch, value):
    """P9 (5): the new switch off, the guard on: the pairs are accepted at selection and at the cache
    write, and the new table is never read."""
    _switches(monkeypatch, guard="true", plain=value)
    _accepted_and_cached_with_recorder(monkeypatch)


def test_pin_p10_guard_off_new_switch_on(monkeypatch):
    """P10: the guard off with the new switch on: the same."""
    _switches(monkeypatch, guard=None, plain="true")
    _accepted_and_cached_with_recorder(monkeypatch)


@pytest.mark.parametrize("category", [None, "fashion"], ids=["none", "fashion"])
def test_pin_p11_not_fragrances(monkeypatch, category):
    """P11 (2): outside fragrances the switches change nothing (the Obsession pair)."""
    _pid, query, house, title = _pair("obsession_men_edt")
    _switches(monkeypatch, guard=None, plain=None)
    off = _sel(query, title, house, category=category)
    _switches(monkeypatch)
    on = _sel(query, title, house, category=category)
    assert on == off, (on, off)
    if category is None:
        assert on is True, on


@pytest.mark.parametrize("mix", MIX_IDS)
def test_pin_p12_selection_rows_hold_in_more_mixes(monkeypatch, mix):
    """P12 (5): the 50 selection rows of P1 to P7 in the five more mixes."""
    _switches(monkeypatch)
    _mix(monkeypatch, mix)
    assert len(PIN_SELECTION_ROWS) == 50
    wrong = [rid for rid, query, house, title, want in PIN_SELECTION_ROWS
             if bool(_sel(query, title, house)) is not want]
    assert wrong == [], (mix, wrong)


def test_pin_p13_is_exact_match_unchanged(monkeypatch):
    _switches(monkeypatch)
    for pid, query, house, title in PAIRS:
        assert bool(ps.is_exact_match(query, title, CAT, candidate_brand=house)) is False, pid


def test_pin_p13_axis_mismatch_unchanged(monkeypatch):
    _switches(monkeypatch)
    for pid, query, house, title in PAIRS:
        assert bool(ps._axis_mismatch(query, title, CAT, house)) is False, pid


def test_pin_p14_product_resolver_on_stands_down(monkeypatch):
    """P14: ENABLE_PRODUCT_RESOLVER on: the pairs are accepted at selection and at the cache write."""
    _switches(monkeypatch)
    monkeypatch.setenv(RESOLVER, "true")
    for pid, query, house, title in PAIRS:
        assert _sel(query, title, house) is True, pid
        assert ps.should_cache_price(query, _cand(title, house), CAT) is True, pid
