"""UL-a PRICE QUOTE LOG (ENABLE_PRICE_QUOTE_LOG, default OFF; spec INC-ULA of 4 Dec 2026).

UL-b will refuse a price that is not quoted in BHD. A log-only week comes first: each time
extract_price_from_shopping picks a Google Shopping row, one INFO line says how that row's
price was quoted:

    PRICE_QUOTE product=Maheeb shop=ExampleShop amount=59.410 raw=$158.00 detected=USD
    region=us_fallback method=converted_usd

The line is printed where the row is PICKED: shopping rows usually link to a search page, which
the display gate hides, so a line for shown prices would miss the 59.41 BHD case it is for. It is
log only: the returned price, the bodies, the caches and the prompts are the same with the switch
on. Names and numbers only; every field is log-safe (no space, no "=", no line break, capped).

RED rows (test_red_*) fail at base with AssertionError only. PINS (test_pin_*) pass at base and
after. ENABLE_EXACT_PRICE_GATE=false isolates the extraction, as in the PC2 file. No network.
"""
import logging
import os
import re

os.environ.setdefault("OPENAI_API_KEY", "sk-test-dummy")

import pytest  # noqa: E402

from app.services import price_service as ps  # noqa: E402
from app.services import structured_comparison_service as scs  # noqa: E402

SWITCH = "ENABLE_PRICE_QUOTE_LOG"
LOGGER = "app.services.price_service"
NAME = "Acme Widget Deluxe"
US = "us_fallback"
EUR = chr(0x20AC)
OFF_SPELLINGS = [None, "", "false", "0", "no", "off", "enabled"]

_FLAGS = (
    SWITCH, "ENABLE_SHOPPING_BARE_NUMBER_REFUSAL", "ENABLE_SHOPPING_STRICT_CURRENCY",
    "ENABLE_SHOPPING_CURRENCY_TRUTH", "ENABLE_SHOPPING_DISCOVERY_URL_SPLIT", "ENABLE_PRICE_NOT_LOST",
    "ENABLE_LISTING_MATCH_GUARD", "ENABLE_MATCH_FOLD", "ENABLE_MATCH_BASE_GUARDS",
    "ENABLE_DATA_GUARDS_V2", "ENABLE_EXTENDED_FALLBACK_RATES", "ENABLE_SMART_PICK_BHD_ONLY",
    "ENABLE_EXACT_PRICE_GATE",
)


@pytest.fixture(autouse=True)
def _clean(monkeypatch, caplog):
    for flag in _FLAGS:
        monkeypatch.delenv(flag, raising=False)
    monkeypatch.setenv("ENABLE_EXACT_PRICE_GATE", "false")
    caplog.set_level(logging.INFO, logger=LOGGER)
    yield


def _set(monkeypatch, value):
    if value is None:
        monkeypatch.delenv(SWITCH, raising=False)
    else:
        monkeypatch.setenv(SWITCH, value)


def _item(price, title=NAME, source="noon.com"):
    return {"title": title, "price": price, "source": source, "link": "https://noon.com/p"}


def _front(prices, *, region=US, name=NAME, source="noon.com"):
    items = [p if isinstance(p, dict) else _item(p, title=name, source=source) for p in prices]
    return ps.extract_price_from_shopping(name, items, "BHD", shopping_region=region)


def _lines(caplog):
    return [r.getMessage() for r in caplog.records if r.getMessage().startswith("PRICE_QUOTE")]


def _fields(line):
    return dict(token.split("=", 1) for token in line.split()[1:])


def _other_records(caplog):
    return [(r.name, r.levelname, r.getMessage()) for r in caplog.records
            if not r.getMessage().startswith("PRICE_QUOTE")]


# ================================================================== RED rows
def test_red_r1_a_picked_dollar_row_says_usd(monkeypatch, caplog):
    """The 59.41 BHD price: a US-leg row of USD 158 (158 x 0.376)."""
    _set(monkeypatch, "true")
    _front(["$158.00"])
    lines = _lines(caplog)
    observed = [_fields(line) for line in lines]
    expected = [{"product": "Acme_Widget_Deluxe", "shop": "noon.com", "amount": "59.410", "raw": "$158.00",
                 "detected": "USD", "region": "us_fallback", "method": "converted_usd"}]
    assert observed == expected, (lines, observed)


def test_red_r2_a_picked_euro_row_says_eur(monkeypatch, caplog):
    """The same price could be EUR 144.90: the two readings are told apart."""
    _set(monkeypatch, "true")
    _front([EUR + "144.90"])
    observed = [(f.get("raw"), f.get("detected")) for f in map(_fields, _lines(caplog))]
    assert observed == [(EUR + "144.90", "EUR")], observed


def test_red_r3_a_bare_number_says_none(monkeypatch, caplog):
    """PC2 off: a number with no readable currency is picked and stamped BHD; the line says so."""
    _set(monkeypatch, "true")
    _front(["158.00"])
    observed = [(f.get("raw"), f.get("detected"), f.get("amount"), f.get("method"))
                for f in map(_fields, _lines(caplog))]
    assert observed == [("158.00", "none", "158.000", "converted_usd")], observed


def test_red_r4_a_bahrain_row_says_bhd(monkeypatch, caplog):
    """A genuine Bahrain quote: local_bhd, detected BHD."""
    _set(monkeypatch, "true")
    _front(["BHD 12.500"], region="bahrain")
    observed = [(f.get("raw"), f.get("detected"), f.get("region"), f.get("method"))
                for f in map(_fields, _lines(caplog))]
    assert observed == [("BHD_12.500", "BHD", "bahrain", "local_bhd")], observed


def test_red_r5_the_line_shows_the_picked_row(monkeypatch, caplog):
    """Two rows: the picked one's text is printed, once."""
    _set(monkeypatch, "true")
    price = _front(["$170.00", "$158.00"])
    observed = [f.get("raw") for f in map(_fields, _lines(caplog))]
    assert (observed, price["amount"]) == (["$158.00"], 59.41), (observed, price)


# ================================================================== pins
@pytest.mark.parametrize("value", OFF_SPELLINGS)
def test_pin_p1_off_identity(monkeypatch, caplog, value):
    """Off in seven spellings: no line, the same returned price and the same log records."""
    _set(monkeypatch, None)
    base = _front(["$158.00", "$170.00"])
    base_records = _other_records(caplog)
    caplog.clear()
    _set(monkeypatch, value)
    got = _front(["$158.00", "$170.00"])
    assert (got, _other_records(caplog), _lines(caplog)) == (base, base_records, []), got


@pytest.mark.parametrize("prices, region", [
    (["$158.00"], US), (["158.00"], US), (["BHD 12.500"], "bahrain"), (["$170.00", "$158.00"], US),
])
def test_pin_p2_on_returns_the_same_price(monkeypatch, caplog, prices, region):
    """Log only: the returned price (keys and values) is identical with the switch on, and so are
    the other log records."""
    _set(monkeypatch, None)
    off = _front(prices, region=region)
    off_records = _other_records(caplog)
    caplog.clear()
    _set(monkeypatch, "true")
    on = _front(prices, region=region)
    assert (on, _other_records(caplog)) == (off, off_records), on


def test_pin_p3_no_line_when_nothing_is_picked(monkeypatch, caplog):
    _set(monkeypatch, "true")
    assert _front([_item("$158.00", title="Some Other Thing")]) is None
    assert _lines(caplog) == []


def test_pin_p4_every_field_is_log_safe(monkeypatch, caplog):
    """No space, no '=', no line break in any field; the raw text is at most 24 characters and the
    product and shop are capped, whatever the shop wrote."""
    _set(monkeypatch, "true")
    name = NAME + " Extra"
    long_text = "Now $158.00 = sale price\nfor this week only and more"
    for price, source in ((long_text, "Best = Buy\nOutlet " + "x" * 80), ("$158.00", "Shop  With   Spaces")):
        items = [_item(price, title=name, source=source)]
        ps.extract_price_from_shopping(name, items, "BHD", shopping_region=US)
    for line in _lines(caplog):
        tokens = line.split(" ")[1:]
        assert len(tokens) == 7, line
        for token in tokens:
            assert re.fullmatch(r"[a-z]+=[^\s=]{1,60}", token), line
        assert len(_fields(line)["raw"]) <= 24, line


def test_pin_p5_a_faulty_formatter_never_breaks_the_pick(monkeypatch, caplog):
    _set(monkeypatch, None)
    off = _front(["$158.00"])
    _set(monkeypatch, "true")

    def _boom(*args, **kwargs):
        raise RuntimeError("injected fault")

    monkeypatch.setattr(ps, "_quote_token", _boom, raising=False)
    assert _front(["$158.00"]) == off


def test_pin_p6_the_listing_count_replay_is_silent(monkeypatch, caplog):
    """The replay filter drops every record of this logger made inside the replay."""
    _set(monkeypatch, "true")
    logger = logging.getLogger(LOGGER)
    had = scs._LISTING_COUNT_REPLAY_FILTER in logger.filters
    logger.addFilter(scs._LISTING_COUNT_REPLAY_FILTER)
    token = scs._LISTING_COUNT_REPLAY.set(True)
    try:
        _front(["$158.00"])
    finally:
        scs._LISTING_COUNT_REPLAY.reset(token)
        if not had:
            logger.removeFilter(scs._LISTING_COUNT_REPLAY_FILTER)
    assert _lines(caplog) == []

# ================================================================== the adversary's pins (lifted; each
# kills a surviving mutant; they fail at the base, where no line exists)
def _row(price, source, title=NAME):
    return {"title": title, "price": price, "source": source, "link": "https://noon.com/p"}


def test_green_x1_the_picked_row_is_not_the_last_one(monkeypatch, caplog):
    """The picked row comes first, a pricier row of another kind comes after it."""
    monkeypatch.setenv(SWITCH, "true")
    ps.extract_price_from_shopping(NAME, [_row("BHD 12.500", "a.com"), _row("$170.00", "b.com")], "BHD", shopping_region="bh")
    got = [_fields(x) for x in _lines(caplog)]
    assert [(f["shop"], f["amount"], f["raw"], f["detected"], f["method"]) for f in got] == [
        ("a.com", "12.500", "BHD_12.500", "BHD", "local_bhd")], got


def test_green_x2_a_row_dropped_by_the_shop_tier(monkeypatch, caplog):
    monkeypatch.setenv(SWITCH, "true")
    ps.extract_price_from_shopping(NAME, [_row("$90.00", "Walmart - YYWireless"), _row("$158.00", "Best Buy"), _row("$300.00", "Best Buy")],
                                   "BHD", shopping_region="us_fallback")
    assert [(_fields(x)["shop"], _fields(x)["raw"]) for x in _lines(caplog)] == [("Best_Buy", "$158.00")]


def test_green_x3_unprintable_characters_are_dropped(monkeypatch, caplog):
    monkeypatch.setenv(SWITCH, "true")
    ps.extract_price_from_shopping(NAME, [_row("$158.00", "Shop" + chr(27) + "[31m" + chr(0x200B) + "X")], "BHD", shopping_region="bh")
    assert [_fields(x)["shop"] for x in _lines(caplog)] == ["Shop[31mX"]


@pytest.mark.parametrize("value", ["true", "TRUE", " on ", "1", "yes"])
def test_green_x4_every_on_spelling_prints_one_info_line(monkeypatch, caplog, value):
    monkeypatch.setenv(SWITCH, value)
    _front(["$158.00"])
    assert [r.levelno for r in caplog.records if r.getMessage().startswith("PRICE_QUOTE")] == [logging.INFO]


def test_green_x5_detected_is_the_currency_the_extractor_used(monkeypatch, caplog):
    monkeypatch.setenv(SWITCH, "true")
    monkeypatch.setenv("ENABLE_SHOPPING_CURRENCY_TRUTH", "true")
    _front(["22.500 BD"])
    assert [(_fields(x)["detected"], _fields(x)["amount"]) for x in _lines(caplog)] == [("BHD", "22.500")]


def test_green_x6_a_raising_logger_never_changes_the_pick(monkeypatch):
    off = _front(["$158.00"])
    monkeypatch.setenv(SWITCH, "true")
    real = ps.logger.info

    def _info(msg, *a, **k):
        if str(msg).startswith("PRICE_QUOTE"):
            raise ValueError("logger down")
        return real(msg, *a, **k)
    monkeypatch.setattr(ps.logger, "info", _info)
    assert _front(["$158.00"]) == off


def test_green_x7_product_is_the_asked_name_and_is_capped(monkeypatch, caplog):
    monkeypatch.setenv(SWITCH, "true")
    name = "Acme Widget Deluxe " + "Long" * 20
    ps.extract_price_from_shopping(name, [_row("$158.00", "a.com", title="New " + name)], "BHD", shopping_region="bh")
    assert [_fields(x)["product"] for x in _lines(caplog)] == [name.replace(" ", "_")[:60]]
