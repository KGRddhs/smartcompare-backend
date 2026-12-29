"""ANSWER-FENCE: the code fence around a model's answer is read from its two ends.

``llm_router._without_fence`` gives what stands inside the fence, or the text itself when
there is none: the text that the pattern OLD gives, which stood there before.
"""

import json
import random
import re

import pytest

from app.services import llm_router

F = "`" * 3
OLD = re.compile(
    r"^\s*" + F + r"[A-Za-z0-9_-]*[ \t]*\r?\n?(.*?)\r?\n?\s*" + F + r"\s*$", re.S
)
#: a blank, a wide blank, a line end and a separator that count as blanks; a sign that does not
_BLANKS = [chr(0xA0), chr(0x2003), chr(0x85), chr(0x1C)]
_NO_BLANK = chr(0x200B)
JSON = '{"name": "Item Alpha"}'


def _old(text):
    found = OLD.match(text)
    return found.group(1) if found else text


def _new(text):
    assert hasattr(llm_router, "_without_fence")
    return llm_router._without_fence(text)


# (the answer, what comes out)
TABLE = [
    (F + "json\n" + JSON + "\n" + F, JSON),
    (F + "\n" + JSON + "\n" + F, JSON),
    (F + "JSON\r\n" + JSON + "\r\n" + F + "\r\n", JSON),
    (F + "json" + JSON + F, JSON),
    (F + "json " + JSON + " " + F, JSON),
    (F + "json5_x-1 \t\n" + JSON + F, JSON),
    ("\n \t" + F + "json\n" + JSON + "\n\n\n" + F + " \n\n", JSON),
    (_BLANKS[1] + F + "json\n" + JSON + "".join(_BLANKS) + F + _BLANKS[0], JSON),
    # the first line end belongs to the fence, what follows it to the text
    (F + "json\n\n  " + JSON + "\n" + F, "\n  " + JSON),
    (F + "json\r\r\n" + JSON + F, "\r\n" + JSON),
    (F + " json\n" + JSON + F, "json\n" + JSON),
    (F + "json" + _BLANKS[0] + "\n" + JSON + F, _BLANKS[0] + "\n" + JSON),
    (F + chr(0xE9) + "\n" + JSON + F, chr(0xE9) + "\n" + JSON),
    # a fence inside stays
    (F + "json\n" + F + JSON + F + "\n" + F, F + JSON + F),
    (F + "a" + F + "b" + F, F + "b"),
    # more signs than three at an end belong to the text
    (F + "`json\n" + JSON + "\n`" + F, "`json\n" + JSON + "\n`"),
    # nothing inside
    (F + F, ""),
    (F + "json\n" + F, ""),
    (F + " \n \n" + F, ""),
]
#: no fence around the whole of it: the text itself
AS_IT_IS = [
    "",
    " ",
    JSON,
    " " + JSON + " \n",
    F,
    F + "``",
    F + "json",
    F + "json\n" + JSON,
    JSON + "\n" + F,
    "Here it is:\n" + F + "json\n" + JSON + "\n" + F,
    F + "json\n" + JSON + "\n" + F + "\nThat is all.",
    F + "json\n" + JSON + "\n" + F + _NO_BLANK,
    _NO_BLANK + F + "json\n" + JSON + "\n" + F,
    "``json\n" + JSON + "\n``",
]


@pytest.mark.parametrize("text,inside", TABLE)
def test_f1_what_stands_inside(text, inside):
    assert _old(text) == inside
    assert _new(text) == inside


@pytest.mark.parametrize("text", AS_IT_IS)
def test_f2_no_fence_around_it(text):
    assert _old(text) == text
    assert _new(text) == text


def test_f3_the_same_text_on_seeded_answers():
    rnd = random.Random("fence")
    words = ["`", "``", F, " ", "\t", "\n", "\r", "\r\n", "json", "a", "-", "_", "0"]
    words += ["{", "}", _NO_BLANK, chr(0x660), *_BLANKS]
    heads = ["", " ", "\n", F, F + "json\n", F + "JSON ", "\r\n" + F + "json\r\n"]
    tails = ["", F, "\n" + F, " " + F + "\n", "\r\n" + F + "\n\n"]
    inside = 0
    for _ in range(20000):
        middle = "".join(rnd.choice(words) for _ in range(rnd.randint(0, 12)))
        text = rnd.choice(heads) + middle + rnd.choice(tails)
        assert _new(text) == _old(text), ascii(text)
        inside += OLD.match(text) is not None
    assert 5000 < inside < 15000, inside


#: the sites whose answer is JSON without a schema: here a fence is taken off
FENCE_SITES = [
    *("critique", "image_tier3", "parse", "price", "price_training", "resolve"),
    *("reviews", "specs", "specs_synthesized", "specs_targeted", "url_extract"),
    *("verdict", "verdict_fallback"),
]


def _answer(site, content):
    result = llm_router.ClaudeChatResult(content, "stop", {}, "model", "end_turn")
    spec = llm_router.SITES[site]
    return llm_router._normalise(site, spec, result).choices[0].message.content


@pytest.mark.parametrize("site", sorted(llm_router.SITES))
def test_f4_the_answer_of_each_site(site):
    assert hasattr(llm_router, "_without_fence")
    fenced = F + "json\n" + JSON + "\n" + F
    assert _answer(site, fenced) == (JSON if site in FENCE_SITES else fenced)
    assert _answer(site, JSON) == JSON
    assert _answer(site, None) is None


def test_f5_the_sites_with_a_schema_keep_their_reading():
    products = [{"name": "Item Alpha"}]
    whole = json.dumps({"products": products})
    assert _answer("vision_v1", whole) == json.dumps(products)
    assert _answer("vision_v2", whole) == whole
    assert set(FENCE_SITES) < set(llm_router.SITES)
