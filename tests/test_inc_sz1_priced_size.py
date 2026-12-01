"""INC-SZ1 PRICED SIZE: the RED file (one switch, default OFF; spec INC-SZ1 of 1 Dec 2026).

Rows of the owner's phone tests of 22 Nov 2026 (names and numbers only):
  O1  "Imagination men" vs "Creed Aventus": a 100 ml price beside a VOLUME row of 50 ml.
  W1  "Versace Eros EDP" vs "Creed Aventus": two 100 ml prices, VOLUME 50 ml / 50 ml.
  W2  (data half) the size the shown price carries is the size INC-RT1's text rule reads.
With ENABLE_PRICED_SIZE_TRUTH on (fragrances only):
  - a SHOWN price carries `size_ml`, the priced size (INC-RT1's reader: the price's own size_ml,
    else the listing's own size: one strict ml token in the title, else in price['size']);
  - a side's VOLUME value reads "P ml" when the extracted value names another size or several
    sizes, on every wire copy (specs.products, specs_comparison.rows, the legacy products alias
    and its category_profile); product_data itself is never written;
  - an unknown priced size, no shown price, a pending price or another category: today's body;
  - the INC-P2 stamp keeps an existing size_ml.

Row classes: test_red_* fail at the base on an AssertionError only (the switch is new and every
new symbol is read through getattr(..., None) or set with raising=False); test_pin_* pass at the
base and stay green. Each RED row ends in ONE assertion over a dict.
OFF_BODY_DIGESTS are recorded on the branch base (switch deleted; each input built twice with
equal digests). Hermetic: no network, no database, no model call; an autouse fixture deletes every
ENABLE_* name and the other build-time names, then sets only the row's switches and
ENABLE_LISTING_MATCH_GUARD (on in production). Pure ASCII, LF. A hermetic count is not the
production proof: merged, NOT yet proven until the owner's phone shows it.
"""

from __future__ import annotations

import copy
import hashlib
import inspect
import json
import os

import pytest

# Every app module the build path imports lazily is imported here, at collection.
from app.services import response_builder as rb
from app.services import scoring_service as _ss  # noqa: F401
from app.services import price_service as ps
from app.services import extraction_service as es
from app.services import result_gate as _rg  # noqa: F401
from app.services import structured_comparison_service as _scs
from app.services import review_service as _review_service  # noqa: F401
from app.services import exchange_rate_service as _exchange_rate_service  # noqa: F401
from app.services import source_router as _source_router  # noqa: F401

# ------------------------------------------------------------------ switches and environment
SWITCH = "ENABLE_PRICED_SIZE_TRUTH"
TEXT_TRUTH = "ENABLE_RESULT_TEXT_TRUTH"
PRICE_NOT_LOST = "ENABLE_PRICE_NOT_LOST"
LISTING_GUARD = "ENABLE_LISTING_MATCH_GUARD"
SCRUBBED_NAMES = (
    "EVAL_CAPTURE_DEBUG", "DEBUG_STAGE_TIMINGS", "DISABLE_DIM_NORM_DAMPENING",
    "WINNER_DIM_GAP_TOLERANCE", "WINNER_PRICE_AUTHORITY_POINTS", "WINNER_VALUE_WEIGHT_SCALE",
    "WARMER_CONTEXT",
)
DELETED = "<deleted>"
ON_SPELLINGS = ("true", "1", "yes", "on", " TRUE ")
OFF_SPELLINGS = (DELETED, "false", "0", "off", "", "no", "tru")


def scrub_env(mp):
    for name in list(os.environ):
        if name.startswith("ENABLE_") or name in SCRUBBED_NAMES:
            mp.delenv(name, raising=False)
    mp.setenv(LISTING_GUARD, "true")
    mp.setattr(rb, "_FACTUAL_VERDICT_DIAG_FLAG", None)


def set_env(mp, values):
    for name, value in values.items():
        if value is None or value == DELETED:
            mp.delenv(name, raising=False)
        else:
            mp.setenv(name, value)


@pytest.fixture(autouse=True)
def _hermetic_env(monkeypatch):
    scrub_env(monkeypatch)
    mark = ps._PRICE_SIZE_CAP.set(False)
    try:
        yield
    finally:
        try:
            ps._PRICE_SIZE_CAP.reset(mark)
        except ValueError:
            ps._PRICE_SIZE_CAP.set(False)


# ------------------------------------------------------------------ digests
def _canon_default(obj):
    if isinstance(obj, (set, frozenset)):
        return sorted(str(x) for x in obj)
    return str(obj)


def body_digest(obj):
    """sha256 of the body minus `metadata`, serialized with sorted keys."""
    if isinstance(obj, dict):
        obj = {k: v for k, v in obj.items() if k != "metadata"}
    text = json.dumps(obj, sort_keys=True, default=_canon_default, ensure_ascii=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# Recorded on the branch base by fill_digests.py (switch deleted; each built twice, equal).
OFF_BODY_DIGESTS = {
    "o1": "c0c65221be80a043dd6102e976d6d70cdc9aab4cc11406b15479a97ba6c97c59",
    "w1": "d834ca23a1edf7eba724f4d5105bacfef186cf6f8ebb1fa3cde8931e4de1b7b9",
}

# ------------------------------------------------------------------ fixtures (frozen; copied per build)
IMG = "https://img.example/"
CASE_W2 = "Priced at 25 BHD for 50ml, far below the Creed's price"


def _pc(pros, cons=()):
    return {"pros": list(pros), "cons": list(cons)}


def _specs(volume=None, longevity="8-10 hours"):
    out = {"longevity": longevity, "sillage": "Heavy", "concentration": "EDP"}
    if volume is not None:
        out["volume"] = volume
    return out


IMAG = {
    "brand": "", "name": "Imagination men", "full_name": "Imagination men", "category": "fragrances",
    "price": None, "image_url": IMG + "imagination.jpg", "rating": None, "review_count": None,
    "specs": _specs("100 ml"), "pros_cons": _pc(["Elegant soapy citrus character"]),
    "fact_check": {}, "reviews": None,
}
AV_PRICE = {"amount": 166.73, "currency": "BHD", "source_method": "page_scrape_jsonld",
            "retailer": "store.bh", "title": "Creed Aventus Eau de Parfum 100ml",
            "url": "https://store.bh/p/creed-aventus"}
AV_O1 = {
    "brand": "Creed", "name": "Creed Aventus", "full_name": "Creed Aventus", "category": "fragrances",
    "price": AV_PRICE, "image_url": IMG + "aventus.jpg", "rating": 4.4, "review_count": 5600,
    "specs": _specs("50 ml"), "pros_cons": _pc(["Bold signature character"]),
    "fact_check": {}, "reviews": None,
}
EROS_PRICE = {"amount": 25.0, "currency": "BHD", "source_method": "woo_store_api",
              "retailer": "store.bh", "title": "Versace Eros for Men EDP 100ml",
              "url": "https://store.bh/p/versace-eros"}
EROS_W1 = {
    "brand": "Versace", "name": "Versace Eros EDP", "full_name": "Versace Eros EDP", "category": "fragrances",
    "price": EROS_PRICE, "image_url": IMG + "eros.jpg", "rating": 4.6, "review_count": 12000,
    "specs": _specs("50 ml", "6-8 hours"), "pros_cons": _pc(["Rated 4.6 across 12,000 reviews"]),
    "fact_check": {}, "reviews": None,
}
# R4: a listing whose title names no size; the adapter's size label names one.
AV_LABEL_PRICE = {"amount": 120.0, "currency": "BHD", "source_method": "shopify_json",
                  "retailer": "store.bh", "title": "Creed Aventus Eau de Parfum", "size": "50ml",
                  "url": "https://store.bh/p/creed-aventus-50"}
# Shapes that give NO priced size (unknown) or no shown price.
AV_NOSIZE_PRICE = dict(AV_PRICE, title="Creed Aventus Eau de Parfum")
AV_TWOSIZE_PRICE = dict(AV_PRICE, title="Creed Aventus Eau de Parfum 50ml 100ml")
AV_PENDING_PRICE = {"amount": None, "currency": "BHD", "unavailable": True, "reason": "no_listing",
                    "title": "Creed Aventus Eau de Parfum 100ml"}

SCORE_O = {"winner_index": 1, "win_margin": 5,
           "scores": {"product_0": {"overall": 62.0}, "product_1": {"overall": 67.0}}}
COMP_O = {"winner_index": 1, "winner_declaration": "Creed Aventus",
          "winner_reason": "Creed Aventus lasts longer on skin.", "key_tradeoff": ""}
SCORE_W = {"winner_index": 0, "win_margin": 8,
           "scores": {"product_0": {"overall": 68.0}, "product_1": {"overall": 60.0}}}
COMP_W = {"winner_index": 0, "winner_declaration": "Versace Eros EDP",
          "winner_reason": "Versace Eros EDP lasts well for daily wear.", "key_tradeoff": ""}


def mk(base, **over):
    out = copy.deepcopy(base)
    for name, value in over.items():
        out[name] = copy.deepcopy(value)
    return out


def av(price=AV_PRICE, volume="50 ml", **over):
    return mk(AV_O1, price=price, specs=_specs(volume), **over)


def build(p0, p1, score=SCORE_O, comp=COMP_O, category="fragrances"):
    """The house call shape (tests/test_inc_rt1_result_truth.py); fresh copies per build."""
    return rb.build_comparison_response(
        query="A vs B", product_data=[p0, p1], scoring_result=copy.deepcopy(score),
        comparison=copy.deepcopy(comp), region="bahrain", category_used=category, api_calls=0,
        elapsed_seconds=0.0, total_cost=0.0, gpt_calls=0, serper_calls=0, from_cache=False,
        verdict_validation={}, product_categories=None,
    )


def build_o1():
    return build(mk(IMAG), av())


def build_w1():
    return build(mk(EROS_W1), av(), SCORE_W, COMP_W)


# ------------------------------------------------------------------ body readers (never raise)
def _get(obj, *path):
    for key in path:
        if isinstance(obj, dict):
            obj = obj.get(key)
        elif isinstance(obj, list) and isinstance(key, int) and len(obj) > key:
            obj = obj[key]
        else:
            return None
    return obj


def ov_price(body, i):
    return _get(body, "overview", "products", i, "price")


def size_of(price):
    """A side without a price ships a pending price dict, so it reads "absent"."""
    return price.get("size_ml", "absent") if isinstance(price, dict) else "no-price"


def vol_row(body):
    for row in _get(body, "specs", "specs_comparison", "rows") or []:
        if isinstance(row, dict) and row.get("field") == "volume":
            return (row.get("p0_value"), row.get("p1_value"))
    return None


def profile_value(profile):
    for field in (profile or {}).get("fields") or []:
        if isinstance(field, dict) and field.get("key") == "volume":
            return field.get("value")
    return None


def expected_profile(volume):
    return profile_value(es.build_category_profile("fragrances", {"volume": volume}))


def view(body):
    """Every wire copy of the two sides' volume and priced size."""
    return {
        "ov_size": [size_of(ov_price(body, 0)), size_of(ov_price(body, 1))],
        "alias_size": [size_of(_get(body, "products", 0, "price")), size_of(_get(body, "products", 1, "price"))],
        "spec": [_get(body, "specs", "products", i, "specs", "volume") for i in (0, 1)],
        "alias_spec": [_get(body, "products", i, "specs", "volume") for i in (0, 1)],
        "profile": [profile_value(_get(body, "products", i, "category_profile")) for i in (0, 1)],
        "row": vol_row(body),
    }


def spec_view(body):
    """The volume copies only (no priced size)."""
    out = view(body)
    out.pop("ov_size")
    out.pop("alias_size")
    return out


def _raise_step(*args, **kwargs):
    raise RuntimeError("injected fault")


# ================================================================== RED rows
class TestPricedSizeRows:
    def test_red_r1_o1_volume_reads_the_priced_size(self, monkeypatch):
        """O1: Aventus 166.730 BHD for a 100 ml listing beside an extracted VOLUME of 50 ml."""
        set_env(monkeypatch, {SWITCH: "true"})
        side = av()
        body = build(mk(IMAG), side)
        observed = dict(view(body), input_volume=side["specs"]["volume"])
        hundred = expected_profile("100 ml")
        expected = {
            "ov_size": ["absent", 100], "alias_size": ["absent", 100],
            "spec": ["100 ml", "100 ml"], "alias_spec": ["100 ml", "100 ml"],
            "profile": [hundred, hundred], "row": ("100 ml", "100 ml"), "input_volume": "50 ml",
        }
        assert observed == expected, observed

    def test_red_r2_w1_both_sides(self, monkeypatch):
        """W1: Eros 25.000 and Aventus 166.730, both 100 ml listings, both extracted 50 ml."""
        set_env(monkeypatch, {SWITCH: "true"})
        body = build_w1()
        hundred = expected_profile("100 ml")
        expected = {
            "ov_size": [100, 100], "alias_size": [100, 100],
            "spec": ["100 ml", "100 ml"], "alias_spec": ["100 ml", "100 ml"],
            "profile": [hundred, hundred], "row": ("100 ml", "100 ml"),
        }
        assert view(body) == expected, view(body)

    def test_red_r3a_p2_stamp_keeps_an_existing_size(self, monkeypatch):
        """W2 data (contract 2.3.1 c): a price that already carries size_ml 50 (a stored row) under
        a title that names 100ml keeps 50; per_ml follows the kept size."""
        set_env(monkeypatch, {SWITCH: "true", PRICE_NOT_LOST: "true"})
        source = {"amount": 50.0, "currency": "BHD", "size_ml": 50, "title": "Creed Aventus 100ml",
                  "url": "https://store.bh/p/creed-aventus"}
        stamped = dict(source)
        ps._p2_stamp_size(stamped, source)
        observed = {"size_ml": stamped.get("size_ml"), "per_ml": stamped.get("per_ml")}
        assert observed == {"size_ml": 50, "per_ml": 1.0}, observed

    def test_red_r3b_text_rule_and_volume_row_agree(self, monkeypatch):
        """W2 data: with INC-RT1's text switch on too, the 50 ml claim drops beside the 100 ml
        price and the VOLUME row reads the same 100 ml."""
        set_env(monkeypatch, {SWITCH: "true", TEXT_TRUTH: "true"})
        eros = mk(EROS_W1, pros_cons=_pc([CASE_W2, "Rated 4.6 across 12,000 reviews"]))
        body = build(eros, av(), SCORE_W, COMP_W)
        observed = {"pros0": _get(body, "overview", "products", 0, "pros"), "row": vol_row(body),
                    "ov_size": view(body)["ov_size"]}
        expected = {"pros0": ["Rated 4.6 across 12,000 reviews"], "row": ("100 ml", "100 ml"),
                    "ov_size": [100, 100]}
        assert observed == expected, observed

    def test_red_r4_size_label_when_the_title_names_none(self, monkeypatch):
        """A title with no size and the adapter's size label 50ml: the priced size is 50."""
        set_env(monkeypatch, {SWITCH: "true"})
        body = build(mk(IMAG), av(price=AV_LABEL_PRICE, volume="100 ml"))
        observed = view(body)
        expected = {
            "ov_size": ["absent", 50], "alias_size": ["absent", 50],
            "spec": ["100 ml", "50 ml"], "alias_spec": ["100 ml", "50 ml"],
            "profile": [expected_profile("100 ml"), expected_profile("50 ml")], "row": ("100 ml", "50 ml"),
        }
        assert observed == expected, observed

    def test_red_r5_extracted_list_reads_the_priced_size(self, monkeypatch):
        """An extracted value naming several sizes ("50ml, 100ml") reads the priced 100 ml."""
        set_env(monkeypatch, {SWITCH: "true"})
        body = build(mk(IMAG), av(volume="50ml, 100ml"))
        observed = {"spec": view(body)["spec"], "row": vol_row(body), "ov_size": view(body)["ov_size"]}
        expected = {"spec": ["100 ml", "100 ml"], "row": ("100 ml", "100 ml"), "ov_size": ["absent", 100]}
        assert observed == expected, observed

    def test_red_r6_every_on_spelling(self, monkeypatch):
        """The house idiom: each on spelling turns the rule on (O1's side 1)."""
        observed = {}
        for spelling in ON_SPELLINGS:
            set_env(monkeypatch, {SWITCH: spelling})
            body = build_o1()
            observed[spelling] = (view(body)["spec"][1], view(body)["ov_size"][1])
        assert observed == {s: ("100 ml", 100) for s in ON_SPELLINGS}, observed


# ================================================================== pins
class TestPricedSizePins:
    @pytest.mark.parametrize("spelling", OFF_SPELLINGS)
    def test_pin_off_identity(self, monkeypatch, spelling):
        """P1: switch off in every off spelling: the O1 and W1 bodies equal the base digests."""
        set_env(monkeypatch, {SWITCH: spelling})
        observed = {"o1": body_digest(build_o1()), "w1": body_digest(build_w1())}
        assert observed == OFF_BODY_DIGESTS, observed

    @pytest.mark.parametrize("case", ["other_category", "unpriced_pair", "pending", "unknown_size",
                                      "several_sizes"])
    def test_pin_unchanged_shapes(self, monkeypatch, case):
        """P2: no shown fragrance price with a known size: switch on equals switch off."""
        def make():
            if case == "other_category":
                return build(mk(IMAG, category="skincare"), av(category="skincare"), category="skincare")
            if case == "unpriced_pair":
                return build(mk(IMAG), av(price=None))
            if case == "pending":
                return build(mk(IMAG), av(price=AV_PENDING_PRICE))
            if case == "unknown_size":
                return build(mk(IMAG), av(price=AV_NOSIZE_PRICE))
            return build(mk(IMAG), av(price=AV_TWOSIZE_PRICE))
        off = body_digest(make())
        set_env(monkeypatch, {SWITCH: "true"})
        on = body_digest(make())
        assert {"on": on} == {"on": off}, case

    @pytest.mark.parametrize("volume", ["100 ml", "3.4 oz", "Standard", None])
    def test_pin_volume_kept_when_it_names_the_priced_size_or_none(self, monkeypatch, volume):
        """P3: an extracted value naming the priced size (100 ml, 3.4 oz within 3 percent), naming
        no size, or missing: every volume copy is today's."""
        off = spec_view(build(mk(IMAG), av(volume=volume)))
        set_env(monkeypatch, {SWITCH: "true"})
        on = spec_view(build(mk(IMAG), av(volume=volume)))
        assert on == off, (volume, on)

    def test_pin_pending_price_carries_no_size(self, monkeypatch):
        """P4: a pending price never carries size_ml (contract 2.3.1 a)."""
        set_env(monkeypatch, {SWITCH: "true"})
        body = build(mk(IMAG), av(price=AV_PENDING_PRICE))
        observed = {"ov": size_of(ov_price(body, 1)), "alias": size_of(_get(body, "products", 1, "price"))}
        assert all(value in ("absent", "no-price") for value in observed.values()), observed

    def test_pin_product_data_specs_untouched(self, monkeypatch):
        """P5: the caller's specs dict is the same object with today's value after the build."""
        set_env(monkeypatch, {SWITCH: "true"})
        side = av()
        specs_obj = side["specs"]
        build(mk(IMAG), side)
        observed = {"same_object": side["specs"] is specs_obj, "specs": dict(side["specs"])}
        assert observed == {"same_object": True, "specs": _specs("50 ml")}, observed

    def test_pin_fault_ships_the_off_body(self, monkeypatch):
        """P6: a fault in the unit's step ships the switch-off body."""
        set_env(monkeypatch, {SWITCH: "true"})
        monkeypatch.setattr(rb, "_sz_plan", _raise_step, raising=False)
        assert body_digest(build_o1()) == OFF_BODY_DIGESTS["o1"]

    def test_pin_rt1_reader_gives_the_rows_sizes(self):
        """P7: INC-RT1's reader gives each row's priced size, so the row and the text rule agree."""
        cases = {"o1": (AV_PRICE, 100), "w1": (EROS_PRICE, 100), "r4": (AV_LABEL_PRICE, 50),
                 "unknown": (AV_NOSIZE_PRICE, None), "several": (AV_TWOSIZE_PRICE, None)}
        observed = {name: rb._rt_priced_size_ml(copy.deepcopy(price), ps.public_price_view(copy.deepcopy(price)))
                    for name, (price, _) in cases.items()}
        assert observed == {name: size for name, (_, size) in cases.items()}, observed

    def test_pin_sse_price_entries_untouched(self):
        """P8: the SSE `prices` entry builder carries none of this unit's code."""
        text = inspect.getsource(_scs.StructuredComparisonService._p2_sse_price)
        assert "PRICED_SIZE" not in text and "_sz_" not in text

    def test_pin_p2_stamp_with_the_switch_off(self, monkeypatch):
        """P9: switch off, the INC-P2 stamp is today's (the title's size overwrites)."""
        set_env(monkeypatch, {PRICE_NOT_LOST: "true"})
        source = {"amount": 50.0, "currency": "BHD", "size_ml": 50, "title": "Creed Aventus 100ml",
                  "url": "https://store.bh/p/creed-aventus"}
        stamped = dict(source)
        ps._p2_stamp_size(stamped, source)
        observed = {"size_ml": stamped.get("size_ml"), "per_ml": stamped.get("per_ml")}
        assert observed == {"size_ml": 100, "per_ml": 0.5}, observed


# ================================================================== GREEN rows (added at GREEN; each kills a named mutant)
class TestPricedSizeGreenRows:
    def test_green_g1_a_volume_that_is_not_text_is_kept(self, monkeypatch):
        """A numeric VOLUME (100, no unit) names no size: kept, and the price is still sized (M07)."""
        set_env(monkeypatch, {SWITCH: "true"})
        body = build(mk(IMAG), av(volume=100))
        observed = {"ov_size": view(body)["ov_size"], "spec": view(body)["spec"]}
        assert observed == {"ov_size": ["absent", 100], "spec": ["100 ml", 100]}, observed

    def test_green_g2_an_unknown_size_beside_a_known_one(self, monkeypatch):
        """A shown side whose size is unknown keeps today's row; the other side is still sized (M10)."""
        set_env(monkeypatch, {SWITCH: "true"})
        body = build(av(price=AV_NOSIZE_PRICE), mk(EROS_W1), SCORE_W, COMP_W)
        observed = {"ov_size": view(body)["ov_size"], "spec": view(body)["spec"]}
        assert observed == {"ov_size": ["absent", 100], "spec": ["50 ml", "100 ml"]}, observed

    def test_green_g3_the_stamp_keeps_only_a_valid_size(self, monkeypatch):
        """The INC-P2 stamp keeps only a size_ml of 1..9999: 0 and 10000 are re-stamped (M04)."""
        set_env(monkeypatch, {SWITCH: "true", PRICE_NOT_LOST: "true"})
        observed = {}
        for carried in (0, 10000):
            source = {"amount": 50.0, "currency": "BHD", "size_ml": carried, "title": "Creed Aventus 100ml",
                      "url": "https://store.bh/p/creed-aventus"}
            stamped = dict(source)
            ps._p2_stamp_size(stamped, source)
            observed[carried] = (stamped.get("size_ml"), stamped.get("per_ml"))
        assert observed == {0: (100, 0.5), 10000: (100, 0.5)}, observed


# ================================================================== the adversary's pins (lifted; each kills a mutant)
STASH50 = dict(AV_PRICE, amount=120.0, title="Creed Aventus Eau de Parfum 50ml",
               url="https://store.bh/p/creed-aventus-50")
PEND50 = {"amount": None, "currency": "BHD", "unavailable": True, "reason": "size_mismatch", "size": "50ml"}


def _per(body, where):
    return [_get(body, *where(i), "per_ml") for i in (0, 1)]


class TestPricedSizeAdversaryPins:
    def test_pin_a01_stamp_without_a_title_size_adds_no_per_ml(self, monkeypatch):
        """S-4: the stamp runs only when the listing has a size and a url; a carried size_ml with no
        size in the title or the label stays as carried and no per_ml is added (A01)."""
        set_env(monkeypatch, {SWITCH: "true", PRICE_NOT_LOST: "true"})
        source = {"amount": 50.0, "currency": "BHD", "size_ml": 50, "title": "Creed Aventus Eau de Parfum",
                  "url": "https://store.bh/p/creed-aventus"}
        stamped = dict(source)
        ps._p2_stamp_size(stamped, source)
        assert stamped == source, stamped

    def test_pin_a02_the_pass_adds_no_per_ml(self, monkeypatch):
        """S-2: per_ml is not added (ENABLE_PRICE_NOT_LOST off: no price carries per_ml) (A02)."""
        set_env(monkeypatch, {SWITCH: "true"})
        body = build_w1()
        observed = {"ov_size": view(body)["ov_size"], "alias_size": view(body)["alias_size"],
                    "ov_per": _per(body, lambda i: ("overview", "products", i, "price")),
                    "alias_per": _per(body, lambda i: ("products", i, "price"))}
        assert observed == {"ov_size": [100, 100], "alias_size": [100, 100],
                            "ov_per": [None, None], "alias_per": [None, None]}, observed

    def test_pin_a04_a_restored_stash_is_sized_and_its_volume_agrees(self, monkeypatch):
        """ENABLE_PRICE_NOT_LOST on, a projected side restored (_p2_open): the shown stash (the 50 ml
        listing) sizes the side and VOLUME "100 ml" reads "50 ml" on every copy (A04)."""
        set_env(monkeypatch, {SWITCH: "true", PRICE_NOT_LOST: "true"})
        side = av(price=PEND50, volume="100 ml", _p2_shown_price=STASH50, _p2_open=True)
        body = build(mk(EROS_W1), side, SCORE_W, COMP_W)
        v = view(body)
        observed = {"ov_size": v["ov_size"], "alias_size": v["alias_size"], "spec": v["spec"],
                    "alias_spec": v["alias_spec"], "row": v["row"],
                    "ov_per": _per(body, lambda i: ("overview", "products", i, "price")),
                    "amount1": _get(body, "overview", "products", 1, "price", "amount")}
        assert observed == {"ov_size": [100, 50], "alias_size": [100, 50], "spec": ["100 ml", "50 ml"],
                            "alias_spec": ["100 ml", "50 ml"], "row": ("100 ml", "50 ml"),
                            "ov_per": [0.25, 2.4], "amount1": 120.0}, observed

    def test_pin_a06_a_price_only_change_reaches_the_alias(self, monkeypatch):
        """A side whose VOLUME already names the priced size: only the price changes, on BOTH the
        overview and the legacy alias (A06)."""
        set_env(monkeypatch, {SWITCH: "true"})
        body = build(mk(EROS_W1, specs=_specs("100 ml", "6-8 hours")), av(volume="100 ml"), SCORE_W, COMP_W)
        v = view(body)
        observed = {k: v[k] for k in ("ov_size", "alias_size", "spec", "alias_spec")}
        assert observed == {"ov_size": [100, 100], "alias_size": [100, 100], "spec": ["100 ml", "100 ml"],
                            "alias_spec": ["100 ml", "100 ml"]}, observed
