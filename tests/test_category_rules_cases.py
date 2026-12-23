"""The invented cases of makeup and skincare, and the walks of the category rules.

The cases stand in tests/fixtures/cat_cases: 23 of makeup and 113 of skincare. The
rules read 34 of them; ``rules_walks.json`` holds for each of the 34 the texts that are
read and the answers they must give. ``NOT_CHECKED`` names the answers of the 34 that
nothing checks. The other 102 are only carried, and no row here asserts their answers.
The package is reached through ``_pkg()`` (find_spec and an assertion), so every row
fails without it on an AssertionError inside its body, and a data file that is missing
or does not parse fails the row that reads it, never the collection.

A walk is ``given`` when its text stands in the case, and ``assumed`` when its title or
its form word was added. A null in an expected answer of a case asserts nothing.

Every house, line, shade and code is invented; hosts stand under example.test. No row
opens a socket or reads a clock.
"""

from __future__ import annotations

import collections
import hashlib
import importlib
import importlib.util
import io
import json
import re
import tokenize
from pathlib import Path

import pytest

PACKAGE = "app.services.category_rules"
TESTS = Path(__file__).resolve().parent
CASES = TESTS / "fixtures" / "cat_cases"
TWIN_FILES = ("makeup_v1", "skincare_v1")
SUMMED_FILES = ("makeup_v1", "skincare_v1", "rules_titles", "rules_walks")
TEST_FILES = ("test_category_rules.py", "test_category_rules_cases.py")

TWIN_KEYS = ["id", "shape", "answer", "read_by", "given", "expect", "run"]
NOT_RUN = [("engine", None), ("got", None), ("ok", None)]
COUNTS = {
    "makeup": 23,
    "skincare": 113,
    "rules": 34,
    "later": 102,
    "given_with_null": 13,
}
SHAPES = {
    "CHOICE": 10,
    "BUDGET": 17,
    "UNIT": 7,
    "TERMS": 6,
    "SAME": 15,
    "RESOLVE": 8,
    "OFFER": 12,
    "SHADE": 4,
    "PROMISE": 9,
    "CLAIM": 20,
    "STOP": 1,
    "NOTICE": 3,
    "AFTER": 14,
    "SCREEN": 4,
    "JOURNEY": 6,
}
WALKED = """
MU-WEB-01 MU-WEB-02 MU-WEB-03 MU-WEB-04 MU-WEB-05 MU-WEB-06 MU-WEB-08 MU-ASK-01
MU-OFFER-01 SC-ID-01 SC-ID-02 SC-ID-03 SC-ID-04 SC-ID-05 SC-ID-06 SC-ID-07 SC-ID-08
SC-ID-10 SC-ID-11 SC-ID-12 SC-ID-13 SC-ID-14 SC-ID-15 SC-RETURN-01 SC-RETURN-03
SC-SEARCH-01 SC-SEARCH-02 SC-SEARCH-03 SC-SEARCH-04 SC-PRICE-10 SC-OFFER-08
SC-OFFER-09 SC-OFFER-11 SC-OFFER-13
""".split()

# The only codes that may stand in the case files and in the two test files.
CODES = (
    "9521000001015",
    "9521000002029",
    "9521000003033",
    "9521000004047",
    "9521000005051",
    "9521000006010",
    "9521000006027",
    "95200019",
    "410000000014",
    "19521000006017",
    "9521000006011",
    "0000000000000",
)
CODE_RUN = re.compile(r"(?<![^\W_])[0-9]{12,14}(?![^\W_])")
HEX_RUN = re.compile(r"[0-9a-f]{17,}", re.IGNORECASE)
# A number of a shop inside a text; an amount is no text.
SHOP_NUMBER = re.compile(r"(?<!\d)\d{5,11}(?!\d)")
SCHEME = ":" + "//"
ANY_HOST = re.compile(r"(?<![\w.-])(?:[a-z0-9-]+\.)+[a-z]{2,}(?![\w-])", re.IGNORECASE)
ENDINGS = """
com net org info biz io co me ai app dev shop store online site test example
bh sa ae kw qa om eg jo lb uk us eu de fr it es kr jp cn tr
""".split()
NAMED_HOST = re.compile(
    r"(?<![\w-])(?:[a-z0-9-]+\.)+(?:" + "|".join(ENDINGS) + r")(?![\w.-])",
    re.IGNORECASE,
)
AFTER_SCHEME = re.compile(SCHEME + r"([^/\s\"']+)")

SIDE_FIELDS = (
    "title",
    "option_text",
    "brand_text",
    "shade_text",
    "size_value",
    "size_unit",
    "spf_text",
)
PAIR_NAMES = (
    "same_product",
    "same_formula",
    "same_variant",
    "relation",
    "exact_offer",
)
REFUSED = ("rejected_wrong_shade", "rejected_wrong_size", "rejected_wrong_variant")

# What a value of a case means in the words of the rules: (key, value, the words that
# agree). A text without a line here must be the word itself.
MEANS = (
    ("same_product", False, ("different",)),
    ("same_formula", False, ("different",)),
    ("same_variant", False, ("different",)),
    ("carry_claim_over", False, ("different",)),
    ("carry_claims_over", False, ("different",)),
    ("carry_reviews_over", False, ("different",)),
    ("carry_use_over", False, ("different",)),
    ("offer_as_match", False, REFUSED),
    ("join_offers", False, REFUSED),
    ("settle_by_itself", False, REFUSED),
    ("exact", False, REFUSED),
    ("exact", True, ("proven",)),
    ("next", "ask_which_form", ("candidates",)),
    ("next", "ask_which_variant", ("candidates",)),
    ("join_choices", False, ("candidates",)),
    ("codes_all_alike", False, ("no",)),
    ("candidate_shared_identity", True, ("yes",)),
    ("is_the_single", False, ("multi_pack", "kit")),
    ("count_other_ml", False, ("50ml",)),
    ("rank_set_by_ml", False, ("multi_size",)),
    ("house", "CEL77", ("cel77",)),
    ("must_end_with", "UV", ("kept",)),
    ("ml", 50, ("50ml",)),
    ("spf", "50+", ("spf50+",)),
)

# The answers of the walked cases that nothing is checked against: words for the
# shopper, and what no rule here reads. MU-WEB-05 has no other answer.
NOT_CHECKED = {
    "MU-WEB-02": ("shades_agree",),
    "MU-WEB-04": ("shades_agree",),
    "MU-WEB-05": ("tell_house_words", "fit_for_her"),
    "SC-ID-10": ("one_physical_item",),
    "SC-ID-13": ("one_unit_basis",),
    "SC-RETURN-01": ("swap",),
    "SC-RETURN-03": ("tell_new_name",),
    "SC-SEARCH-01": ("may_swap_market",),
    "SC-SEARCH-02": ("limit_fils",),
    "SC-SEARCH-04": ("next",),
    "SC-OFFER-08": ("closed_shop_passes",),
    "SC-OFFER-09": ("sunscreen_ml",),
    "SC-OFFER-11": ("show_parts",),
    "SC-OFFER-13": ("show_as_exact_price", "budget_state", "counts_as_offer"),
}


def _present(name):
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def _pkg():
    assert _present(PACKAGE), "%s does not exist (not built)" % PACKAGE
    return importlib.import_module(PACKAGE)


def _name(pkg, name):
    assert hasattr(pkg, name), "%s.%s is missing" % (PACKAGE, name)
    return getattr(pkg, name)


def _text(path):
    assert path.is_file(), "%s does not exist" % path.name
    return path.read_text(encoding="utf-8")


def _data(name):
    text = _text(CASES / (name + ".json"))
    try:
        doc = json.loads(text)
    except ValueError:
        doc = None
    assert doc is not None, "%s.json does not parse" % name
    return doc


def _canonical_sha256(doc):
    text = json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _twins():
    return [twin for name in TWIN_FILES for twin in _data(name)["cases"]]


def _strings(value):
    """Every text of a parsed file, the keys too."""
    if isinstance(value, dict):
        value = [*value, *value.values()]
    if isinstance(value, list):
        return [text for one in value for text in _strings(one)]
    return [value] if isinstance(value, str) else []


def _walk_row(twin_id):
    rows = [row for row in _data("rules_walks")["rows"] if row["twin"] == twin_id]
    assert len(rows) == 1, "%s has %d walk rows" % (twin_id, len(rows))
    return rows[0]


def _rules(pkg, category):
    doc = _data("rules_walks")
    brands = tuple((axis, tuple(spellings)) for axis, spellings in doc["brands"])
    lines = tuple(tuple(line) for line in doc["lines"])
    return _name(pkg, "load_rules")(category, brands=brands, lines=lines)


def _reading(pkg, rules, side):
    fields = {name: side[name] for name in SIDE_FIELDS if name in side}
    return _name(pkg, "read_listing")(rules, **fields)


def _shown(pkg, reading):
    key = _name(pkg, "variant_key")(reading)
    return "held " + reading.hold if key is None else key


def _pair(pkg, rules, walk):
    readings = {end: _reading(pkg, rules, walk[end]) for end in ("a", "b")}
    side_of = _name(pkg, "side_of")
    a = side_of(readings["a"], market=walk["a"].get("market", ""))
    b = side_of(readings["b"], market=walk["b"].get("market", ""))
    aliases = ()
    if "alias" in walk:
        product_key = _name(pkg, "product_key")
        ends = (product_key(readings["a"]), product_key(readings["b"]))
        aliases = (_name(pkg, "Alias")(walk["alias"], *ends, "paper-1"),)
    answers = _name(pkg, "pair_answers")(rules, a, b, aliases)
    got = {end: _shown(pkg, reading) for end, reading in readings.items()}
    for name in PAIR_NAMES:
        answer = getattr(answers, name)
        got[name] = [answer.value, answer.reason]
    return got


def _reference(pkg, rules, walk):
    reference = _name(pkg, "clean_reference")(rules, walk["text"])
    got = {
        "brand_axis": reference.brand_axis,
        "tokens": sorted(reference.tokens),
        "uv_word": "kept" if "uv" in reference.tokens else "gone",
        "forms": sorted(reference.forms),
        "shade": reference.shade,
        "size": reference.size,
        "spf": reference.spf,
        "strength": reference.strength,
    }
    return reference, got


def _resolve(pkg, rules, walk):
    reference, got = _reference(pkg, rules, walk)
    found = _name(pkg, "resolve_reference")(
        rules, reference, tuple(walk["products"]), tuple(walk["variants"])
    )
    got["state"] = found.state
    got["product_keys"] = sorted(found.product_keys)
    got["variant_keys"] = sorted(found.variant_keys)
    keys = {"variant": found.variant_keys, "product": found.product_keys}
    one = list(keys.get(found.state, ()))
    named = [name for name, key in walk["choices"].items() if [key] == one]
    got["choice"] = named[0] if named else ""
    return got


def _read(pkg, rules, walk):
    reading = _reading(pkg, rules, walk["a"])
    return {
        "a": _shown(pkg, reading),
        "hold": reading.hold,
        "size": reading.size,
        "gift": "yes" if reading.fact("gift_text") else "no",
    }


def _codes(pkg, walk):
    value_join = _name(pkg, "value_join")
    joins = [value_join(code) for code in walk["codes"]]
    alike = None not in joins and len(set(joins)) == 1
    joined = []
    for code, join in zip(walk["codes"], joins):
        joined.append(code if join == code.zfill(14) else join)
    return {"joined": joined, "alike": "yes" if alike else "no"}


def _group(pkg, rules, walk):
    listing = _name(pkg, "Listing")
    listings = []
    for number, side in enumerate(walk["listings"], 1):
        host = "s%d.example.test" % number
        codes = tuple(tuple(code) for code in side["codes"])
        reading = _reading(pkg, rules, side)
        listings.append(listing(str(number), host, reading, codes))
    result = _name(pkg, "group_pass")(rules, tuple(listings))
    pairs = sorted(sorted(pair) for pair in result.nominations)
    return {
        "keys": [outcome.variant_key for outcome in result.outcomes],
        "nominated": "yes" if pairs else "no",
        "pairs": pairs,
    }


def _answers(pkg, rules, walk):
    if walk["ask"] == "pair":
        return _pair(pkg, rules, walk)
    if walk["ask"] == "resolve":
        return _resolve(pkg, rules, walk)
    if walk["ask"] == "reference":
        return _reference(pkg, rules, walk)[1]
    if walk["ask"] == "read":
        return _read(pkg, rules, walk)
    if walk["ask"] == "codes":
        return _codes(pkg, walk)
    assert walk["ask"] == "group", "no such question: %s" % walk["ask"]
    return _group(pkg, rules, walk)


def _words_that_agree(key, value):
    for name, wished, words in MEANS:
        if name == key and type(wished) is type(value) and wished == value:
            return words
    assert isinstance(value, str), "no meaning is written for %s %r" % (key, value)
    return (value,)


def _written_texts(source):
    """The string and comment texts of a Python source, names and calls left out."""
    kinds = (tokenize.STRING, tokenize.COMMENT, tokenize.FSTRING_MIDDLE)
    tokens = tokenize.generate_tokens(io.StringIO(source).readline)
    return [token.string for token in tokens if token.type in kinds]


def _is_invented(host):
    return ("." + host).endswith(".example.test")


def test_t01_manifest_counts_sums_and_ids():
    _pkg()
    manifest = _data("manifest")
    cases = {name: _data(name)["cases"] for name in TWIN_FILES}
    twins = [twin for name in TWIN_FILES for twin in cases[name]]
    marks = collections.Counter(twin["answer"] for twin in twins)
    readers = collections.Counter(twin["read_by"] for twin in twins)
    found = {
        "makeup": len(cases["makeup_v1"]),
        "skincare": len(cases["skincare_v1"]),
        "rules": readers["rules"],
        "later": readers["later"],
        "given_with_null": marks["given_with_null"],
    }
    assert found == COUNTS
    assert manifest["counts"] == COUNTS
    assert set(readers) == {"rules", "later"}
    assert set(marks) == {"given", "given_with_null"}
    for twin in twins:
        holds_null = any(v is None or v == [] for v in twin["expect"].values())
        assert (twin["answer"] == "given_with_null") is holds_null, twin["id"]
    for name, start in zip(TWIN_FILES, ("MU-", "SC-")):
        assert all(twin["id"].startswith(start) for twin in cases[name])
    ids = collections.Counter(twin["id"] for twin in twins)
    assert [twin_id for twin_id, times in ids.items() if times > 1] == []
    assert set(manifest["sha256"]) == set(SUMMED_FILES)
    for name in SUMMED_FILES:
        assert _canonical_sha256(_data(name)) == manifest["sha256"][name], name


def test_t02_every_twin_has_the_seven_keys_in_order():
    _pkg()
    twins = _twins()
    assert twins
    for twin in twins:
        assert list(twin) == TWIN_KEYS, twin["id"]
        assert list(twin["run"].items()) == NOT_RUN, twin["id"]


def test_t03_no_host_address_or_foreign_code_in_the_files():
    _pkg()
    texts = {name: _text(CASES / (name + ".json")) for name in SUMMED_FILES}
    manifest = _text(CASES / "manifest.json")
    for name, text in {**texts, "manifest": manifest}.items():
        assert SCHEME not in text, name
        assert "@" not in text, name
        assert ANY_HOST.findall(text) == [], name
    for name, text in texts.items():
        assert HEX_RUN.findall(text) == [], name
    for name in TWIN_FILES:
        words = "\n".join(_strings(_data(name)))
        assert SHOP_NUMBER.findall(words) == [], name
    sums = sorted(_data("manifest")["sha256"].values())
    assert sorted(HEX_RUN.findall(manifest)) == sums
    sources = {name: _text(TESTS / name) for name in TEST_FILES}
    for name, source in sources.items():
        for text in _written_texts(source):
            hosts = NAMED_HOST.findall(text) + AFTER_SCHEME.findall(text)
            assert [host for host in hosts if not _is_invented(host)] == [], name
    known = {code.lstrip("0") for code in CODES}
    for name, text in {**texts, "manifest": manifest, **sources}.items():
        runs = CODE_RUN.findall(text)
        assert [run for run in runs if run.lstrip("0") not in known] == [], name


def test_t04_the_counts_of_each_shape():
    _pkg()
    shapes = collections.Counter(twin["shape"] for twin in _twins())
    assert dict(shapes) == SHAPES
    assert _data("manifest")["shapes"] == SHAPES


def test_t05_each_twin_the_rules_read_has_one_walk_row():
    _pkg()
    read = [twin["id"] for twin in _twins() if twin["read_by"] == "rules"]
    walked = [row["twin"] for row in _data("rules_walks")["rows"]]
    assert sorted(walked) == sorted(read)
    assert sorted(walked) == sorted(WALKED)


@pytest.mark.parametrize("twin_id", WALKED)
def test_t06_the_walk_gives_its_answers(twin_id):
    pkg = _pkg()
    row = _walk_row(twin_id)
    rules = _rules(pkg, row["category"])
    assert row["walks"], twin_id
    for walk in row["walks"]:
        answers = _answers(pkg, rules, walk)
        got = {name: answers.get(name, "not answered") for name in walk["expect"]}
        assert got == walk["expect"], "%s, %s" % (twin_id, walk["name"])


def test_t07_no_walk_contradicts_its_twin():
    _pkg()
    twins = {twin["id"]: twin for twin in _twins()}
    left = {}
    for row in _data("rules_walks")["rows"]:
        assert row["twin"] in twins, row["twin"]
        expect = twins[row["twin"]]["expect"]
        walks = {walk["name"]: walk for walk in row["walks"]}
        assert len(walks) == len(row["walks"]), row["twin"]
        for key, value in expect.items():
            if value is not None and key not in row["checks"]:
                left[row["twin"]] = left.get(row["twin"], ()) + (key,)
        for key, (walk_name, answer_name) in row["checks"].items():
            where = "%s, %s" % (row["twin"], key)
            assert expect.get(key) is not None, where
            assert walk_name in walks, where
            answer = walks[walk_name]["expect"].get(answer_name)
            word = answer[0] if isinstance(answer, list) else answer
            assert word in _words_that_agree(key, expect[key]), where
    assert left == NOT_CHECKED
