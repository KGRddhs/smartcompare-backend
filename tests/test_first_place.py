"""FIRST-PLACE: patterns start at the first place of a number, a word or a run of blanks.

Each pattern of the table finds the matches of the pattern that stands beside it here,
place by place and group by group, on seeded texts of its own words, and its text is that
pattern's with the named start in front (or the one of ``ANEW``).
"""

import asyncio
import importlib
import random
import re

import pytest

_UNITS = (
    ["ml", "ML", "oz", "fl", "fl.", "fl oz", "gb", "GB", "tb", "g", "kg", "l"]
    + ["lb", "lbs", "pounds", "mb", "mm", "hz", "mah", "inch", "inches", "in"]
    + ["mcg", "mg", "iu", "w", '"']
)
_COUNTS = ["x", "veg", "vegetable", "plant", "capsules", "caps", "ct", "pcs", "count"]
_MODELS = ["pro", "Plus", "max", "ultra", "256gb", "1tb", "s24", "duo"]
_TAILS = ["-", "0", "01-", "00501-0660", "12345", "-0", "501", "2023-24"]
_NAMES = ["-dsn.algolia.net", "ABCDEFGH", "abcd1234", "-dsn", "AB12", "."]
#: digits and blanks of other scripts, and signs round a number
_THREE = chr(0x663)
_OTHER = [_THREE, chr(0x660) + chr(0x661), chr(0xA0), chr(0x2009), "(", ")", "$"]

_DIGIT = r"(?<!\d)"
_WORD = r"(?<![a-z0-9])"

#: module, pattern, its flag, the start it has now, the text it had, its words
TABLE = [
    (
        "price_service",
        "_SIZE_OZ_RE",
        re.I,
        _DIGIT,
        r"(\d+(?:\.\d+)?)\s*(?:fl\.?\s*)?oz\b",
        _UNITS,
    ),
    (
        "price_service",
        "_STORAGE_GB_RE",
        re.I,
        _DIGIT,
        r"(\d+(?:\.\d+)?)\s*(tb|gb)\b",
        _UNITS,
    ),
    (
        "price_service",
        "_COUNT_RE",
        re.I,
        _DIGIT,
        r"(\d+)\s*(?:x\s*)?(?:(?:veg(?:etable|gie)?|plant)\s+)?"
        r"(capsules?|caps|tablets?|tabs|softgels?|gummies|gummy|count|ct|pieces?|pcs"
        r"|sachets?)\b",
        _COUNTS,
    ),
    (
        "price_service",
        "_WEIGHT_VOLUME_RE",
        re.I,
        _DIGIT,
        r"(\d+(?:\.\d+)?)\s*(kg|g|ml|l|lbs?|pounds?)\b",
        _UNITS,
    ),
    (
        "price_service",
        "_LB_TOKEN_RE",
        re.I,
        _DIGIT,
        r"\d+(?:\.\d+)?\s*(?:lbs?|pounds?)\b",
        _UNITS,
    ),
    ("price_service", "_GB_RE", re.I, _DIGIT, r"(\d+)\s*gb\b", _UNITS),
    (
        "price_service",
        "SUPPLEMENT_DOSE_RE",
        re.I,
        r"(?:(?<!\d)|(?<=[a-z0-9]\d))",
        r"(?<![a-z0-9])\d+(?:[.,]\d+)?\s*(?:iu|mg|mcg|g)(?![a-z])",
        _UNITS + ["a", "d3", _THREE, "a" + _THREE + _THREE],
    ),
    (
        "price_service",
        "_SIZE_ML_RE",
        re.I,
        None,
        r"(\d{1,4})\s*(?:-?\s*)ml\b",
        _UNITS,
    ),
    (
        "price_service",
        "_P2_SIZE_TOKEN_RE",
        re.I,
        None,
        r"(?<![\d.,])\d+(?:[.,]\d+)?\s*-?\s*(?:ml|fl\.?\s*oz|oz)\b",
        _UNITS,
    ),
    (
        "price_service",
        "MODEL_VARIANT_PATTERN",
        re.I,
        r"(?<!\s)",
        r"\s+(pro|plus|max|ultra|\d{2,}gb|\d+tb)$",
        _MODELS,
    ),
    (
        "price_service",
        "_PLUS_VARIANT_RE",
        0,
        _WORD,
        r"([a-z0-9]{2,})\+",
        _MODELS + ["+", "a"],
    ),
    (
        "price_service",
        "_PLUS_SPELLED_RE",
        0,
        _WORD,
        r"([a-z0-9]{2,})\s+plus\b",
        _MODELS + ["plus", "a"],
    ),
    (
        "price_service",
        "_SCREEN_INCH_RE",
        0,
        None,
        r'(\d{2})\s*(?:-?\s*inch|")',
        ["inch", "-inch", '"', "-", "13", "in"],
    ),
    (
        "fact_check_service",
        "_VALUE_NUM_UNIT_RE",
        re.I,
        _DIGIT,
        r"(\d+(?:\.\d+)?)\s*(gb|tb|mb|ml|oz|mm|hz|mah|inch(?:es)?|kg|mcg|mg|g|iu|l|w"
        r"|in|\")(?![a-z0-9])",
        _UNITS,
    ),
    (
        "fact_check_service",
        "_SNIPPET_NUM_UNIT_RE",
        re.I,
        _DIGIT,
        r"(\d+(?:\.\d+)?)\s*(gb|tb|mb|ml|oz|mm|hz|mah|inch(?:es)?|kg|mcg|mg|g|iu|l|w"
        r"|\")(?![a-z0-9])",
        _UNITS,
    ),
    (
        "algolia_service",
        "_APPID_DSN_RE",
        re.I,
        r"(?<![A-Z0-9])",
        r"([A-Z0-9]{8,})-dsn\.algolia\.net",
        _NAMES,
    ),
    (
        "algolia_service",
        "_SKU_TAIL_RE",
        0,
        None,
        r"\s*-\s*(?:0\d+-[\d-]*\d|\d{5,}(?:-[\d-]*\d)?)$",
        _TAILS,
    ),
    (
        "url_extraction_service",
        "_OUT_OF_5_RE",
        0,
        r"(?<![\d.])",
        r"([\d.]+) out of 5",
        [" out of 5", "4.5 out of 5", " out of"],
    ),
]
IDS = [row[1] for row in TABLE]
#: the whole text of a pattern that is written another way now
ANEW = {
    "_SIZE_ML_RE": r"(\d{1,4})\s*(?:-\s*)?ml\b",
    "_P2_SIZE_TOKEN_RE": r"(?<![\d.,])\d+(?:[.,]\d+)?\s*(?:-\s*)?(?:ml|fl\.?\s*oz|oz)\b",
    "_SCREEN_INCH_RE": r'(\d{2})\s*(?:(?:-\s*)?inch|")',
    "_SKU_TAIL_RE": r"(?<!\s)\s*-\s*(?:0\d+-[\d-]{0,40}\d|\d{5,}(?:-[\d-]{0,40}\d)?)$",
}
#: only the first match is used
FIRST_ONLY = ("_APPID_DSN_RE", "_OUT_OF_5_RE")


def _module(name):
    return importlib.import_module("app.services." + name)


def _pattern(module, name):
    found = getattr(_module(module), name, None)
    assert found is not None, name
    return found


def _found(pattern, text):
    return [(m.span(), m.groups()) for m in pattern.finditer(text)]


def _seeded(words, seed):
    rnd = random.Random(seed)
    while True:
        parts = []
        for _ in range(rnd.randint(1, 9)):
            r = rnd.random()
            if r < 0.4:
                parts.append(rnd.choice(words))
            elif r < 0.65:
                parts.append(str(rnd.randint(0, 10 ** rnd.randint(1, 6))))
            elif r < 0.9:
                parts.append(rnd.choice([" ", "  ", "\t", ".", ",", "-", "/", "\n"]))
            else:
                parts.append(rnd.choice(_OTHER))
        yield "".join(parts)


@pytest.mark.parametrize("module,name,flag,start,before,words", TABLE, ids=IDS)
def test_r1_the_same_matches_on_seeded_texts(module, name, flag, start, before, words):
    now, old = _pattern(module, name), re.compile(before, flag)
    texts = _seeded(words, name)
    hits = 0
    used = 1 if name in FIRST_ONLY else None
    for _ in range(3000):
        text = next(texts)
        found = _found(old, text)[:used]
        assert _found(now, text)[:used] == found, ascii(text)
        hits += bool(found)
    assert hits >= 5, hits


@pytest.mark.parametrize("module,name,flag,start,before,words", TABLE, ids=IDS)
def test_r2_the_text_of_the_pattern(module, name, flag, start, before, words):
    now = _pattern(module, name)
    assert now.pattern == (ANEW[name] if start is None else start + before)
    assert now.flags == re.compile("", flag).flags


NUMBERS = [
    ("120ml", "_SIZE_ML_RE", ["120"]),
    ("12345 ml", "_SIZE_ML_RE", ["2345"]),
    ("90 - ml", "_SIZE_ML_RE", ["90"]),
    ("90  -  ml", "_SIZE_ML_RE", ["90"]),
    ("90 -- ml", "_SIZE_ML_RE", []),
    ("50ml/100ml", "_SIZE_ML_RE", ["50", "100"]),
    ("3.4oz", "_SIZE_OZ_RE", ["3.4"]),
    ("(3.4 OZ)", "_SIZE_OZ_RE", ["3.4"]),
    ("3.4" + chr(0xA0) + "oz", "_SIZE_OZ_RE", ["3.4"]),
    ("1.2.3 fl. oz", "_SIZE_OZ_RE", ["2.3"]),
    ("100 3.4 fl oz", "_SIZE_OZ_RE", ["3.4"]),
    ("8GB 256GB", "_STORAGE_GB_RE", [("8", "GB"), ("256", "GB")]),
    ("1.5tb", "_STORAGE_GB_RE", [("1.5", "tb")]),
    ("8gb256gb", "_GB_RE", ["256"]),
    ("2x60 Capsules", "_COUNT_RE", [("60", "Capsules")]),
    ("60 x 2 tabs", "_COUNT_RE", [("2", "tabs")]),
    ("180 Veg Caps", "_COUNT_RE", [("180", "Caps")]),
    ("90 veggie softgels", "_COUNT_RE", [("90", "softgels")]),
    ("1.5l 250 g", "_WEIGHT_VOLUME_RE", [("1.5", "l"), ("250", "g")]),
    ("5lb", "_LB_TOKEN_RE", ["5lb"]),
    ("12.5 lbs 3", "_LB_TOKEN_RE", ["12.5 lbs"]),
    ("d3 5000 IU 25mcg", "SUPPLEMENT_DOSE_RE", ["5000 IU", "25mcg"]),
    (_THREE * 3 + "g", "SUPPLEMENT_DOSE_RE", [_THREE * 3 + "g"]),
    ("a" + _THREE * 3 + "g", "SUPPLEMENT_DOSE_RE", [_THREE * 2 + "g"]),
    ("Duo 3.4 - fl oz", "_P2_SIZE_TOKEN_RE", ["3.4 - fl oz"]),
    ("Duo 1,000ml", "_P2_SIZE_TOKEN_RE", ["1,000ml"]),
    ("s24+ a+ duo++", "_PLUS_VARIANT_RE", ["s24", "duo"]),
    ("s24  plus a plus", "_PLUS_SPELLED_RE", ["s24"]),
]


@pytest.mark.parametrize("text,name,found", NUMBERS, ids=range(len(NUMBERS)))
def test_r3_what_a_number_gives(text, name, found):
    assert _pattern("price_service", name).findall(text) == found


SIZES = [
    ("Example Eau de Parfum 100 ml", 100),
    ("Example Eau de Parfum 3.4 fl. oz", 100),
    ("Example Eau de Parfum 90  -  ml", 90),
    ("Example 2 x 50ml", 50),
    ("Example 100", None),
]


@pytest.mark.parametrize("text,size", SIZES)
def test_r4_the_size_of_a_title(text, size):
    assert _module("price_service").extract_size_ml_any(text) == size


TAILS = [
    ("Example Jeans - Black - 00501-0660", "Example Jeans - Black"),
    ("Example Jeans  -  12345-678", "Example Jeans"),
    ("Example Jeans - 501", "Example Jeans - 501"),
    ("Example Shirt - 2023-24", "Example Shirt - 2023-24"),
    ("Example - 12345", "Example"),
    ("Example-0123-4", "Example"),
    ("Example - 0123-" + "4" * 41, "Example"),
    ("Example - 12345-" + "4" * 41, "Example"),
    ("Example - 0123-" + "4" * 42, "Example - 0123"),
    ("Example - 12345-" + "4" * 42, "Example - 12345"),
]


@pytest.mark.parametrize("title,kept", TAILS, ids=range(len(TAILS)))
def test_r5_the_article_number_at_the_end_of_a_title(title, kept):
    assert _module("algolia_service")._strip_sku_tail(title) == kept


def test_r6_a_model_word_at_the_end_of_a_name():
    pattern = _pattern("price_service", "MODEL_VARIANT_PATTERN")
    names = ["Example 15  Pro", "Example 15 Pro Max", "Example 256GB", "Example Pro 2"]
    kept = [pattern.sub("", name) for name in names]
    assert kept == ["Example 15", "Example 15 Pro", "Example", "Example Pro 2"]


def test_r7_a_number_and_its_unit_in_a_quoted_text():
    fact = _module("fact_check_service")
    text = '1128GB and 6.1 in, 0.55" or 20 W'
    pairs, loose = fact._extract_number_units(text, value_side=True)
    assert pairs == [(1128.0, "gb"), (6.1, "inch"), (0.55, "inch"), (20.0, "w")]
    assert loose == []
    pairs, loose = fact._extract_number_units(text, value_side=False)
    assert pairs == [(1128.0, "gb"), (0.55, "inch"), (20.0, "w")]
    assert loose == ["6.1"]


@pytest.mark.parametrize("value_side", [True, False])
def test_r7_the_numbers_that_stand_in_no_pair(value_side):
    fact = _module("fact_check_service")
    name = "_VALUE_NUM_UNIT_RE" if value_side else "_SNIPPET_NUM_UNIT_RE"
    pattern = _pattern("fact_check_service", name)
    texts = _seeded(["5g ", "8gb/", "1.5 l,", "12 ", "7. ", "3.4 oz "], "loose")
    hits = 0
    for _ in range(3000):
        text = next(texts)
        pairs = [m.span(1) for m in pattern.finditer(text)]
        loose = [
            m.group()
            for m in re.finditer(r"\d+(?:\.\d+)?", text)
            if not any(start <= m.start() < end for start, end in pairs)
        ]
        got = fact._extract_number_units(text, value_side=value_side)
        assert (len(got[0]), got[1]) == (len(pairs), loose), ascii(text)
        hits += len(pairs) > 1 and len(loose) > 1
    assert hits >= 5, hits


def test_r8_the_name_of_a_search_host():
    pattern = _pattern("algolia_service", "_APPID_DSN_RE")
    page = '<link href="https://ABCD1234EF-dsn.algolia.net"> x-dsn.algolia.net'
    assert pattern.search(page).group(1) == "ABCD1234EF"
    assert pattern.search("https://abc-dsn.algolia.net") is None


INDEX = r"(enterprise_magento_[a-z0-9_]*products)"
CHUNK = r"""(https://[^"\']+static/js/main\.[a-f0-9]+\.chunk\.js)"""
#: the words a page is read by, their text, the flag, what is looked for, its parts
PAGE = [
    (
        "_INDEX_WORD_RE",
        r"enterprise_magento_[a-z0-9_]*",
        re.I,
        INDEX,
        ["enterprise_magento_", "Enterprise_Magento_en_", "products", "_", "x", "idx="],
    ),
    (
        "_ADDRESS_RE",
        r"""https://[^"']*""",
        0,
        CHUNK,
        ["https://", "a.b/", "static/js/main.0af.chunk.js", '"', "'", "=", ">"],
    ),
]


@pytest.mark.parametrize("name,text,flag,wanted,words", PAGE, ids=["index", "chunk"])
def test_r9_the_same_match_on_a_page(name, text, flag, wanted, words):
    by_word = _pattern("algolia_service", "_first_by_word")
    now, old = _pattern("algolia_service", name), re.compile(wanted, flag)
    assert (now.pattern, now.flags) == (text, old.flags)
    texts = _seeded(words, name)
    hits = 0
    for _ in range(3000):
        page = next(texts)
        was, found = old.search(page), by_word(now, old, page)
        was = was and (was.span(), was.groups())
        assert (found and (found.span(), found.groups())) == was, ascii(page)
        hits += bool(was)
    assert hits >= 5, hits


def test_r9_the_first_of_two_on_a_page():
    algolia = _module("algolia_service")
    by_word = _pattern("algolia_service", "_first_by_word")
    names = "Enterprise_Magento_A_Products, enterprise_magento_b_products"
    found = by_word(algolia._INDEX_WORD_RE, algolia._INDEX_TOKEN_RE, names)
    assert found.group(1) == "Enterprise_Magento_A_Products"
    first, second = ("https://%s.example/static/js/main.0a.chunk.js" % x for x in "ab")
    page = '"https://a.example/x.js" "%s" "%s"' % (first, second)
    found = by_word(algolia._ADDRESS_RE, re.compile(CHUNK), page)
    assert found.group(1) == first


def test_r9_a_shops_page_and_its_script_are_read_by_word(monkeypatch):
    import curl_cffi.requests

    algolia = _module("algolia_service")
    by_word = _pattern("algolia_service", "_first_by_word")
    chunk = "https://shop.example/static/js/main.0af.chunk.js"
    page = 'ABCD1234EF-dsn.algolia.net "https://shop.example/x.js" "%s"' % chunk
    script = "apiKey:'%s' enterprise_magento_en_products" % ("0" * 32)
    sent, read = [], []

    class _Answer:
        status_code = 200

        def __init__(self, text):
            self.text = text

    def _get(url, **_):
        sent.append(url)
        return _Answer(script if url == chunk else page)

    def _seen(words, wanted, text):
        read.append((words.pattern, wanted.pattern, text))
        return by_word(words, wanted, text)

    monkeypatch.setattr(curl_cffi.requests, "get", _get)
    monkeypatch.setattr(algolia, "get_cached", lambda key: None)
    monkeypatch.setattr(algolia, "set_cached", lambda *args, **more: None)
    monkeypatch.setattr(algolia, "_first_by_word", _seen)
    config = asyncio.run(algolia._harvest_config("shop.example"))
    assert sent == ["https://shop.example/", chunk]
    assert config == {
        "app_id": "ABCD1234EF",
        "api_key": "0" * 32,
        "index": "enterprise_magento_en_products",
    }
    address, word = PAGE[1][1], PAGE[0][1]
    assert read == [
        (address, CHUNK, page),
        (word, INDEX, page),
        (word, INDEX, script),
    ]


TAG = r"(?i)<\s*(/?)\s*(USER_INPUT|SEARCH_RESULTS)\s*>"
TAG_WORDS = ["<", "</", "/", ">", "user_input", "USER_INPUT", "Search_Results", "x"]


def test_r10_the_same_tags_of_a_quoted_text():
    san = importlib.import_module("app.utils.prompt_sanitizer")
    old = re.compile(TAG)
    texts = _seeded(TAG_WORDS, "tags")
    hits = 0
    for _ in range(6000):
        text = next(texts)
        was = old.sub(lambda m: "[%s%s]" % m.groups(), text)
        assert san.neutralize_prompt_tags(text) == was, ascii(text)
        assert san.check_injection_patterns(text) is bool(old.search(text))
        hits += was != text
    assert hits >= 5, hits
    now = r"(?i)<\s*(?:(/)\s*)?(USER_INPUT|SEARCH_RESULTS)\s*>"
    assert san._PROMPT_REGION_TAG_RE.pattern == now
    now = r"(?i)<\s*(?:/\s*)?(user_input|search_results)\s*>"
    assert san._INJECTION_PATTERNS[-1] == now


SCREENS = [
    ("Example Book 13-inch", {"13"}),
    ("Example Book 14  -  inch", {"14"}),
    ('Example Book 27"', {"27"}),
    ("Example Book 27 - - inch", set()),
    ("Example Book 13 M3", {"13"}),
]


@pytest.mark.parametrize("text,sizes", SCREENS)
def test_r11_the_size_of_a_screen(text, sizes):
    assert _module("price_service")._size_qualifiers(text) == sizes
