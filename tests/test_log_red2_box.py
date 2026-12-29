"""LOG-RED-2: the typed texts of a request, and the names made from them, stand in no log line.

Every row reads what the service's own handler writes (``configure_logging`` on two buffers),
not the test runner's capture. All words are invented; the number is nobody's. Requests go
through the real app or through its two real middlewares; every fetcher gets a canned answer.
"""

import asyncio
import contextlib
import contextvars
import functools
import inspect
import io
import json
import logging
import re
import sys
import threading
import time
import unicodedata
from datetime import datetime, timezone
from urllib.parse import quote, quote_plus, unquote_plus

import httpx2
import pytest
from fastapi import BackgroundTasks, FastAPI
from fastapi.responses import StreamingResponse

from app import main as service
from app.middleware import logging_config
from app.middleware.error_handler import ErrorHandlerMiddleware
from app.middleware.request_id import RequestIDMiddleware
from app.utils import typed_text
from tests._canned_web import CannedWeb

NUMBER = "0011" + "2233"
PEPPER = "synthetic-pepper"
ESCAPE = re.compile(r"\\+(?:u([0-9a-fA-F]{4})|x([0-9a-fA-F]{2}))")
TOKEN = re.compile(r"typed_([a-h]{1,2}|q):([0-9a-f]{12}|none)")
RID = re.compile(r"^[0-9a-f]{8}$")
#: a house and a line in Arabic letters, and the same number in Arabic digits
ARABIC = "زورفكس كيلانة ٠٠١١٢٢٣٣"
TEXT = "Zorvex Quillane " + NUMBER
LONG = "Zorvex Quillane Mirathe Oldunby " * 4 + NUMBER
STORY = "Zorvex Quillane night cream private batch for Mirathe Tessaly of Oldunby"
FACE = "Zorvex Quillane Velvet Noctura Intense Moisturising Face Oil Serum 30ml"
TEXTS = {
    "two words": "Zorvex Quillane",
    "a number": "Zorvex Quillane " + NUMBER,
    "a spaced number": "Zorvex 0011 2233",
    "only a number": NUMBER,
    "a mail address": "zorvex@quillane.example",
    "equals": "zorvex=quillane=" + NUMBER,
    "quotes": 'Zorvex\'s "Quillane" ' + NUMBER,
    "accents": "Zorvéx Quillàne " + NUMBER,
    "arabic": ARABIC,
    "a line break": "Zorvex\nQuillane\t" + NUMBER,
    "a form feed": "Zorvex\fQuillane\b" + NUMBER,
    "a new emoji": "Zorvex \U0001fae9 Quillane " + NUMBER,
    "a letter of a far script at the end": "Zorvex Quillan\U0001d41e",
    "long": LONG,
}
#: Arabic letters that one name is written with: teh marbuta and heh, three forms of yeh, two of
#: kaf, two of alef; a hamza of its own and the line that stretches a word count for nothing
SAME = str.maketrans("ةىیکٱ", "هييكا", "ءـ")
WORDS = ("zorvex", "quillane", "mirathe", "oldunby", NUMBER, "زورفكس", "كيلانه")


class Output:
    """The two output streams of the process while the service's own handler writes."""

    def __init__(self):
        self.out, self.err = io.StringIO(), io.StringIO()

    def lines(self):
        return [json.loads(line) for line in self.out.getvalue().splitlines()]

    def line(self):
        (only,) = self.lines()
        return only


@contextlib.contextmanager
def written(level="DEBUG"):
    root = logging.getLogger()
    quiet = [
        logging.getLogger(n) for n in ("httpx", "httpcore", "uvicorn.access", "urllib3")
    ]
    kept = root.handlers[:], root.level, [log.level for log in quiet]
    streams, output = (sys.stdout, sys.stderr), Output()
    sys.stdout, sys.stderr = output.out, output.err
    try:
        logging_config.configure_logging(level)
        yield output
    finally:
        sys.stdout, sys.stderr = streams
        root.handlers[:] = kept[0]
        root.setLevel(kept[1])
        for log, was in zip(quiet, kept[2]):
            log.setLevel(was)


def plain(text):
    """Letters and digits only, small and without accents, so that no way of writing hides a
    word. The rows' own reading: the module under test has no part in it."""
    text = unicodedata.normalize("NFKD", text).casefold().translate(SAME)
    return "".join(str(unicodedata.decimal(c, c)) for c in text if c.isalnum())


def left(output, *words):
    """The words that the two streams still hold, in whatever form; the time of a line is no text."""
    said = [
        json.dumps(
            {k: v for k, v in line.items() if k != "timestamp"}, ensure_ascii=False
        )
        for line in output.lines()
    ]
    flat = []
    for line in said + output.err.getvalue().splitlines():
        ways = [line, unquote_plus(line)]
        ways.append(ESCAPE.sub(lambda m: chr(int(m.group(1) or m.group(2), 16)), line))
        flat += [plain(way) for way in ways]
    return [word for word in words if any(plain(word) in one for one in flat)]


def in_a_request(call, *args):
    """Runs ``call`` as a request would: in a context of its own, with a new box."""

    def run():
        typed_text.open_box()
        return call(*args)

    return contextvars.copy_context().run(run)


@pytest.fixture(autouse=True)
def _pepper(monkeypatch):
    monkeypatch.setenv("DEVICE_KEY_PEPPER", PEPPER)


log = logging.getLogger("app.services.price_service")

# ---------------------------------------------------------------------------
# one line: every way of writing a text
# ---------------------------------------------------------------------------
WAYS = {
    "as typed": str,
    "capitals": str.upper,
    "small": str.lower,
    "underscores": lambda t: re.sub(r"[\W_]+", "_", t).strip("_"),
    "in an address": quote,
    "in a query": quote_plus,
    "a slug": lambda t: re.sub(r"[\W_]+", "-", t).strip("-").lower(),
    "repr": repr,
    "ascii": ascii,
    "json": json.dumps,
    "json in json": lambda t: json.dumps(json.dumps({"q": t})),
    "more behind it": lambda t: t + " 100ml EDP",
}


#: what such a way of writing adds beside the text
BESIDE = {"json in json": "q", "more behind it": "100mledp"}


@pytest.mark.parametrize("way", list(WAYS))
@pytest.mark.parametrize("name", list(TEXTS))
def test_r01_a_noted_text_is_a_token_however_it_is_written(name, way):
    typed, shown = TEXTS[name], WAYS[way](TEXTS[name])

    def request():
        typed_text.note("a", typed)
        log.info(
            "[PRICE] shop=alpha.example.test product=%s price=12.5 reason=ok", shown
        )

    with written() as output:
        in_a_request(request)
    line = output.line()
    assert left(output, *WORDS) == []
    assert "typed_a:" + typed_text._code(typed) in line["message"]
    start, end = "[PRICE] shop=alpha.example.test product=", " price=12.5 reason=ok"
    assert line["message"].startswith(start) and line["message"].endswith(end)
    beside = TOKEN.sub("", line["message"][len(start) : -len(end)])
    assert plain(beside) == BESIDE.get(way, "")
    assert RID.match(line["rid"]) and output.err.getvalue() == ""


@pytest.mark.parametrize("cut", [40, 50, 60, 80, 127])
@pytest.mark.parametrize("way", ["as typed", "capitals", "underscores", "repr"])
def test_r02_a_cut_text_is_a_token_from_forty_characters_on(way, cut):
    def request():
        typed_text.note("b", LONG)
        log.info("[PRICE] product=%s... shop=alpha", WAYS[way](LONG[:cut]))

    with written() as output:
        in_a_request(request)
    assert left(output, *WORDS) == []
    assert re.fullmatch(
        r"\[PRICE\] product='?typed_b:[0-9a-f]{12}[' ]*\.\.\. shop=alpha",
        output.line()["message"],
    )


CUTS = {  # a noted text, the part of it that a line shows
    "from the second word": (STORY, STORY[7:]),
    "from the second word, cut": (STORY, STORY[7:60]),
    "from the third word": (STORY, STORY[16:]),
    "the last forty characters": (STORY, STORY[STORY.index("private") :]),
    "a repeated text": (LONG, LONG[24:]),
    "in small letters with lines": (STORY, STORY[7:].lower().replace(" ", "_")),
}


@pytest.mark.parametrize("name", list(CUTS))
def test_r14_a_part_that_leaves_out_the_beginning(name):
    typed, shown = CUTS[name]

    def request():
        typed_text.note("a", typed)
        log.info("[PRICE] said=%s... shop=alpha", shown)

    with written() as output:
        in_a_request(request)
    want = "[PRICE] said=typed_a:%s... shop=alpha" % typed_text._code(typed)
    assert output.line()["message"] == want


def test_r15_a_product_keeps_its_own_letter_at_every_length():
    """The whole request text begins like the first product."""
    wrong = []

    def request(product, whole):
        typed_text.note("q", whole)
        typed_text.note("a", product)
        typed_text.note("b", "Karelloz Umberline")
        log.info("product=%s end", product)
        log.info("whole=%s end", whole)

    for length in range(12, len(STORY) + 1):
        product = STORY[:length].strip()
        with written() as output:
            in_a_request(request, product, product + " vs Karelloz Umberline")
        said = [TOKEN.sub(r"\1", line["message"]) for line in output.lines()]
        if said != ["product=a end", "whole=q end"]:
            wrong.append((length, said))
    assert wrong == []


@pytest.mark.parametrize("order", ["qa", "aq"])
def test_r24_the_whole_request_text_that_is_a_product_too(order):
    def request():
        for slot in order:
            typed_text.note(slot, "Zorvex Quillane")
        log.info("name=Zorvex Quillane end")

    with written() as output:
        in_a_request(request)
    token = "typed_a:" + typed_text._code("Zorvex Quillane")
    assert output.line()["message"] == "name=%s end" % token


NEXT = {  # what stands behind a long name in a line
    "a field": ("PRICE_OUTCOME slot=0 product=%s shown=yes amount=12.5", FACE[:60]),
    "a field after lines": (
        "product=%s_shown=yes",
        FACE[:60].strip().replace(" ", "_"),
    ),
    "a shop that begins like the next word": ("hit for %s vazora.example", FACE),
    "a shop that does not": ("hit for %s zuvora.example (3)", FACE),
    "a quotation mark": ("no strict match for '%s' @ vazora.example", FACE),
    "a rest of a word": ("hit for %s... vazora.example", FACE[:62]),
}


@pytest.mark.parametrize("name", list(NEXT))
def test_r16_what_stands_behind_a_long_name_stays(name):
    line, shown = NEXT[name]

    def request():
        typed_text.note("q", FACE + " vs Mirathe Oldunby")
        typed_text.note("a", FACE)
        typed_text.note("b", "Mirathe Oldunby")
        log.info(line, shown.strip())

    with written() as output:
        in_a_request(request)
    assert output.line()["message"] == line % ("typed_a:" + typed_text._code(FACE))


def test_r17_a_name_that_both_products_have():
    products = [
        {"brand": "Zorvex", "name": "Quillane", "variant": size}
        for size in ("50ml", "100ml")
    ]

    def request():
        typed_text.note_names(products)
        for shown in ("Zorvex Quillane", "Zorvex Quillane 50ml", "quillane 100ml"):
            log.info("%s", shown)
        log.info("%s", "Zorvex Quillane 100ml")

    with written() as output:
        in_a_request(request)
    code = typed_text._code("Zorvex Quillane")
    assert [line["message"] for line in output.lines()] == [
        "typed_ab:" + code,
        "typed_a:" + code,
        "typed_ab:%s 100ml" % code,
        "typed_b:" + code,
    ]


@pytest.mark.parametrize(
    "gap", ["/", ", ", "_", ":", " \u2013 ", "\u2011", "\u200b", ") ("]
)
def test_r18_a_number_with_other_gaps_counts_on_its_own(gap):
    number = NUMBER[:4] + gap + NUMBER[4:]

    def request():
        typed_text.note("a", "Oldunby Zorvex %s for Mirathe" % number)
        log.info("size=%s end", number)
        log.info("size=%s end", NUMBER)

    with written() as output:
        in_a_request(request)
    token = "typed_a:" + typed_text._code("Oldunby Zorvex %s for Mirathe" % number)
    assert {line["message"] for line in output.lines()} == {"size=%s end" % token}


@pytest.mark.parametrize(
    "typed, shown",
    [(t, "%s") for t in ("mail:%s", "%s/Mirathe", "<%s>", "(%s),", "%s")]
    + [(t, t) for t in ("o'%s", "mirathe!%s")],
)
def test_r19_a_mail_address_inside_a_word_counts_on_its_own(typed, shown):
    address = "zorvex@quillane.example"

    def request():
        typed_text.note("a", "Oldunby " + typed % address)
        log.info("to %s end", shown % address)

    with written() as output:
        in_a_request(request)
    assert re.fullmatch(r"to typed_a:[0-9a-f]{12} end", output.line()["message"])


def test_r20_the_same_letters_with_wider_gaps():
    """A line cuts the second text after fewer letters than the first one."""
    wide = STORY.replace(" ", "    ")

    def request():
        typed_text.note("a", STORY, wide)
        log.info("said=%s... end", wide[:40].strip())

    with written() as output:
        in_a_request(request)
    want = "said=typed_a:%s... end" % typed_text._code(STORY)
    assert output.line()["message"] == want


def test_r03_a_short_part_of_a_text_stays_readable():
    """Shown on purpose: a house or a line in a field of its own is what a complaint needs."""

    def request():
        typed_text.note("a", "Zorvex Quillane")
        log.info("brand=Zorvex line=Quillane")
        log.info("host=zorvexquillanes.example.test")
        log.info("host=myzorvexquillane.example.test")

    with written() as output:
        in_a_request(request)
    messages = [line["message"] for line in output.lines()]
    assert messages == [
        "brand=Zorvex line=Quillane",
        "host=zorvexquillanes.example.test",
        "host=myzorvexquillane.example.test",
    ]


@pytest.mark.parametrize(
    "part",
    [
        NUMBER,
        "0011-2233",
        "+973 0011 2233",
        "٠٠١١٢٢٣٣",
        "tel" + NUMBER,
        "zorvex@quillane.example",
    ],
)
@pytest.mark.parametrize("behind", ["", "100 ml ", "50 100 EDP "])
def test_r04_a_number_or_a_mail_address_counts_on_its_own(part, behind):
    def request():
        typed_text.note("a", "Oldunby 0011 2233 %szorvex@quillane.example" % behind)
        log.info("size=%s house=known", part)

    with written() as output:
        in_a_request(request)
    assert left(output, NUMBER, "quillane") == []
    assert output.line()["message"].endswith(" house=known")


ALIKE = {
    "Zorv\u0131x Quillane": (
        "ZORVIX QUILLANE",
        "Zorv\u0130x quillane",
        "zorvix-quillane",
    ),
    "\u0643\u064a\u0644\u0627\u0646\u0629 \u0645\u0644\u0643\u0649": (
        "\u0643\u064a\u0644\u0627\u0646\u0647 \u0645\u0644\u0643\u064a",
        "\u06a9\u06cc\u0644\u0671\u0646\u0629 \u0645\u0644\u06a9\u0649",
        "\u0643\u064a\u0644\u0640\u0640\u0627\u0646\u0629 \u0645\u064e\u0644\u0650\u0643\u0649",
        "\u0643\u064a\u0644\u0622\u0646\u0629 \u0621\u0645\u0644\u0643\u0649",
    ),
    "Zorvex \u0665\u0660 ml": ("Zorvex 50 ML", "zorvex_50ml"),
    "Zorvex 50 ml": ("Zorvex \u06f5\u06f0 ml",),
    "Zorv\u00e9x Quillane": (
        "Zorvex Quillane",
        "ZORVE\u0301X QUILLANE",
        "\uff3a\uff4frvex-Quillane",
    ),
}


@pytest.mark.parametrize(
    "typed, shown", [(t, s) for t, way in ALIKE.items() for s in way]
)
def test_r10_letters_that_the_name_readers_treat_alike(typed, shown):
    """The names in a line come from the app's own readers, which fold such letters."""

    def request():
        typed_text.note("a", typed)
        log.info("name=%s end", shown)

    with written() as output:
        in_a_request(request)
    assert output.line()["message"] == "name=typed_a:%s end" % typed_text._code(typed)


SIGNS = "- " * 30 + "Zorvex Quillane Mirathe"
EDGES = {  # a noted text, what the line shows, what stands there after it
    "three letters": ("Nur", "nur end", "@ end"),
    "cut at 39": (LONG, LONG[:39] + "... end", LONG[:39] + "... end"),
    "cut at 40": (LONG, LONG[:40] + "... end", "@... end"),
    "another end": (LONG, LONG[:42] + "ntessa end", "@ end"),
    "a rest of 44": (STORY, STORY[28:] + " end", "@ end"),
    "a rest of 36": (STORY, STORY[36:] + " end", STORY[36:] + " end"),
    "signs first": (SIGNS, SIGNS + " end", "- " * 30 + "@ end"),
    "signs first, its first word": (SIGNS, "Zorvex end", "Zorvex end"),
    "signs first, another line": (
        SIGNS,
        "- - nothing of it end",
        "- - nothing of it end",
    ),
    "a percent sign": ("100%41 Zorvex", "100%41 Zorvex end", "@ end"),
    "a percent sign in an address": ("100%41 Zorvex", "100%2541%20Zorvex end", "@ end"),
}


@pytest.mark.parametrize("name", list(EDGES))
def test_r11_where_a_text_begins_and_ends(name):
    typed, shown, want = EDGES[name]

    def request():
        typed_text.note("a", typed)
        log.info("%s", shown)

    with written() as output:
        in_a_request(request)
    token = "typed_a:" + typed_text._code(typed)
    assert output.line()["message"] == want.replace("@", token)


ROW = " ".join("123456789" * 3)
PARTS = {  # typed, what a line shows of it, does that stay readable
    "without the country": ("+973 0011 2233 100", "0011 2233", False),
    "with the country": ("+973 0011 2233 100", "+973-0011-2233", False),
    "one group": ("+973 0011 2233 100", "973", True),
    "six digits": ("+97 3001 12 2233", "3001 12", True),
    "a very long row": (ROW, ROW, False),
    "a piece of a very long row": (ROW, "4 5 6 7 8 9 1 2", True),
}


@pytest.mark.parametrize("name", list(PARTS))
def test_r12_the_parts_of_a_typed_number(name):
    typed, shown, stays = PARTS[name]

    def request():
        typed_text.note("a", "Zorvex %s ml" % typed)
        log.info("size=%s end", shown)

    with written() as output:
        in_a_request(request)
    message = output.line()["message"]
    assert (message == "size=%s end" % shown) is stays
    assert bool(TOKEN.search(message)) is not stays


def test_r05_two_texts_in_one_line_get_their_own_slots():
    def request():
        typed_text.note("q", "Zorvex Quillane vs Mirathe Oldunby")
        typed_text.note("a", "Zorvex Quillane")
        typed_text.note("b", "Mirathe Oldunby")
        log.info("a=%s b=%s", "Zorvex Quillane", "Mirathe Oldunby")
        log.info("whole=%s", "zorvex quillane VS mirathe oldunby")

    with written() as output:
        in_a_request(request)
    first, second = (line["message"] for line in output.lines())
    assert re.fullmatch(r"a=typed_a:[0-9a-f]{12} b=typed_b:[0-9a-f]{12}", first)
    assert re.fullmatch(r"whole=typed_q:[0-9a-f]{12}", second)
    codes = dict(TOKEN.findall(first + second))
    assert len(set(codes.values())) == 3


def test_r23_two_texts_that_share_a_word():
    def request():
        typed_text.note("a", "Zorvex Quillane")
        typed_text.note("b", "Quillane Mirathe Oldunby")
        log.info("said=%s end", "Zorvex Quillane Mirathe Oldunby")

    with written() as output:
        in_a_request(request)
    want = "said=typed_a:%s end" % typed_text._code("Zorvex Quillane")
    assert output.line()["message"] == want


def test_r06_the_traceback_is_read_too():
    def request():
        typed_text.note("a", TEXT)
        try:
            raise ValueError("no price for " + TEXT)
        except ValueError:
            log.error("failed", exc_info=True)

    with written() as output:
        in_a_request(request)
    line = output.line()
    assert left(output, *WORDS) == []
    assert "Traceback" in line["exception"]
    assert re.search(
        r"ValueError: no price for typed_a:[0-9a-f]{12}$", line["exception"]
    )


# ---------------------------------------------------------------------------
# names made from the typed text
# ---------------------------------------------------------------------------
def test_r07_the_names_of_a_product_list_are_noted():
    products = [
        {
            "brand": "Zorvex",
            "name": "Quillane",
            "variant": "Mirathe",
            "search_query": "ZQ",
        },
        {"brand": None, "name": "Oldunby Fendrika"},
        "no product",
        {"search_query": "Tessaly Brandt"},
    ]

    def request():
        typed_text.note_names(products)
        log.info("1=%s", "Zorvex Quillane")
        log.info("2=%s", "zorvex_quillane_mirathe")
        log.info("3=%s", "Oldunby Fendrika")
        log.info("4=%s", "Tessaly Brandt")
        log.info("5=%s", "QUILLANE 100ml")

    with written() as output:
        in_a_request(request)
    slots = [TOKEN.search(line["message"]).group(1) for line in output.lines()]
    assert slots == ["a", "a", "b", "d", "a"]
    assert left(output, *WORDS, "fendrika", "tessaly", "brandt") == []


@pytest.mark.parametrize("products", [None, [], [None, 7], [{}], {"a": 1}])
def test_r08_a_list_without_names_notes_nothing(products):
    def request():
        typed_text.note_names(products)
        log.info("Zorvex")

    with written() as output:
        in_a_request(request)
    assert output.line()["message"] == "Zorvex" and "rid" not in output.line()


def test_r09_a_shortened_name_is_noted():
    from app.services.serper_service import _clean_shopping_query

    def request():
        typed_text.note("b", "Zorvex Quillane price bahrain")
        log.info("q=%s", _clean_shopping_query("Zorvex Quillane price bahrain"))
        log.info("q=%s", _clean_shopping_query("Mirathe Oldunby price"))

    with written() as output:
        in_a_request(request)
    first, second = (line["message"] for line in output.lines())
    assert re.fullmatch(r"q=typed_b:[0-9a-f]{12}", first)
    assert second == "q=Mirathe Oldunby"  # no text of this request


def test_r21_a_shortened_name_belongs_to_the_longest_text_in_it():
    source, shortened = "Zorvex Quillane C 60 tablets", "Zorvex Quillane C"

    def request():
        typed_text.note("a", "60 tablets", "quillane")
        typed_text.note("b", source)
        typed_text.note_shortened(source, shortened)
        log.info("kw=%s&lang=en", quote_plus(shortened))

    with written() as output:
        in_a_request(request)
    want = "kw=typed_b:%s&lang=en" % typed_text._code(source)
    assert output.line()["message"] == want


def test_r22_a_house_that_only_the_typed_name_gave():
    """The resolver writes it in front of the catalogue's line; its other names stay readable."""
    products = [
        {
            "brand": "Zorvex",
            "name": "Umbrasine",
            "search_query": "Zorvex Umbrasine EDP",
        },
        {
            "brand": "Brandtmar",
            "name": "Ilvessen",
            "search_query": "Brandtmar Ilvessen",
        },
    ]

    def request(first, second):
        typed_text.note("a", "zorvex umbrasin")
        typed_text.note("b", "brandmar ilvesen")
        sides = [_side(product_resolver, *names) for names in (first, second)]
        typed_text.note_typed_houses(products, _resolution(product_resolver, sides))
        for product in products:
            named = "%s %s" % (product["brand"], product["name"])
            log.info("%s | %s | %s", product["search_query"], named, product["name"])

    from app.services import product_resolver

    for typed in ((True, False), (False, True)):
        with written() as output:
            in_a_request(request, ("x", "y", typed[0]), ("x", "y", typed[1]))
        lines = [line["message"] for line in output.lines()]
        for slot, line, product, hidden in zip("ab", lines, products, typed):
            shown = [product["search_query"], "%(brand)s %(name)s" % product]
            if hidden:
                shown = ["typed_%s:" % slot + TOKEN.search(line).group(2)] * 2
            assert line == " | ".join(shown + [product["name"]])


def _side(resolver, brand, line, typed_brand):
    return resolver.Side(
        brand=brand,
        line=line,
        confidence="high",
        source="lexicon",
        is_fragrance=True,
        typed_brand=typed_brand,
    )


def _resolution(resolver, sides):
    return resolver.Resolution(
        sides=tuple(sides), outcome=resolver.OUTCOME_RESOLVED, usage=None, elapsed_ms=1
    )


# ---------------------------------------------------------------------------
# whole requests through the real app, all at the same time
# ---------------------------------------------------------------------------
PAIRS = {
    "zorvex": ("Zorvex Quillane", "Mirathe Oldunby"),
    "fendrika": ("Fendrika Tessaly", "Brandtmar Ilvessen"),
    "karelloz": ("Karelloz Umberline", "Wistopher Dranmoor"),
    "ostravine": ("Ostravine Pellucid", "Grimsholt Vanterby"),
    "hollenquist": ("Hollenquist Sarabrant", "Yelvington Crassmere"),
    "photo": ("Novembrille Astorquay", "Tindersall Quorndon"),
    "jessamord": ("Jessamord Vilhelmine", "Plain Four"),
    "corvantis": ("Corvantis Eldermoss", "Thessaport Bragwyn"),
    "velmorrin": (
        "Velmorrin Castellune Dravenhold Quistelle Umbrasine Fenwolder Tarquel",
        "Brisendale Orvanthe Lumindral Astervane Corbelline Zephandra Morvith",
    ),
}
#: the model reads this one as "Corvantis Eldermoss" and "Thessaport Bragwyn"
MISTYPED = "corvantis eldrmos %s, thessaport bragwin" % NUMBER
MODULES = {
    "text_routes",
    "image_routes",
    "structured_comparison_service",
    "review_service",
    "image_service",
    "response_builder",
}
PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 64


def _requests(client):
    api = "/api/v1"
    pictures = [("images", ("%d.png" % i, PNG, "image/png")) for i in range(2)]
    pair = {
        "product_a": "Zorvex Quillane %s price" % NUMBER,
        "product_b": "Mirathe Oldunby",
    }
    return {
        "pair": client.post(api + "/text/compare", json=pair),
        "one text": client.post(
            api + "/text/compare",
            json={"query": "Fendrika Tessaly vs Brandtmar Ilvessen"},
        ),
        "mistyped": client.post(api + "/text/compare", json={"query": MISTYPED}),
        "get": client.get(
            api + "/text/compare",
            params={
                "product_a": "Karelloz Umberline",
                "product_b": "Wistopher Dranmoor",
            },
        ),
        "stream": client.get(
            api + "/text/compare/stream",
            params={
                "product_a": "Ostravine Pellucid",
                "product_b": "Grimsholt Vanterby",
            },
        ),
        "quick": client.post(
            api + "/text/quick",
            json={
                "product1": "Hollenquist Sarabrant",
                "product2": "Yelvington Crassmere",
            },
        ),
        "prices": client.get(
            api + "/text/prices/Jessamord Vilhelmine",
            params={"variant": "Kestrelwood " + NUMBER},
        ),
        "camera": client.post(api + "/image/identify", files=pictures),
        "long names": client.get(
            api + "/text/compare",
            params=dict(zip(("product_a", "product_b"), PAIRS["velmorrin"])),
        ),
    }


def _drive(make, web, level="DEBUG", **patches):
    """Sends the requests of ``make(client)`` at once; gives (answers, output)."""
    from app.middleware.rate_limiter import limiter
    from app.services import serper_service

    async def run():
        transport = httpx2.ASGITransport(app=service.app, raise_app_exceptions=False)
        async with httpx2.AsyncClient(
            transport=transport, base_url="http://test"
        ) as client:
            calls = make(client)
            answers = await asyncio.gather(*calls.values())
            await asyncio.sleep(0.2)  # what the routes left running
            return dict(zip(calls, answers))

    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("DEVICE_KEY_PEPPER", PEPPER)
        mp.setattr(serper_service, "SERPER_API_KEY", "synthetic")
        mp.setattr(limiter, "enabled", False)
        for (owner, name), value in patches.get("patches", {}).items():
            mp.setattr(owner, name, value)
        web.install(mp)
        with written(level) as output:
            answers = asyncio.run(run())
    return answers, output


@functools.lru_cache(maxsize=1)
def _one_run():
    return _drive(_requests, CannedWeb(PAIRS, no_offers=("karelloz", "wistopher")))


@pytest.fixture
def everything():
    return _one_run()


def _by_request(output):
    out = {}
    for line in output.lines():
        if "rid" in line:
            out.setdefault(line["rid"], []).append(line)
    return out


def test_w01_every_request_is_answered(everything):
    answers, _output = everything
    got = {name: answer.status_code for name, answer in answers.items()}
    assert got == dict.fromkeys(got, 200)
    assert "event: complete" in answers["stream"].text


def test_w02_no_line_holds_a_typed_word(everything):
    _answers, output = everything
    words = {word for pair in PAIRS.values() for name in pair for word in name.split()}
    words -= {"Plain", "Four"}
    assert left(output, *words, "eldrmos", "bragwin", "kestrelwood", NUMBER) == []
    assert output.err.getvalue() == ""
    assert not [
        line for line in output.lines() if line["message"] == "message withheld"
    ]


def test_w03_the_lines_were_about_the_products(everything):
    """The control of w02: tokens stand in the lines of many modules, not in the key line only."""
    _answers, output = everything
    modules = {l["module"] for l in output.lines() if TOKEN.search(l["message"])}
    assert MODULES <= modules


def test_w04_each_request_has_its_own_id_and_its_own_codes(everything):
    answers, output = everything
    requests = _by_request(output)
    assert len(requests) == len(answers)
    codes = []
    for lines in requests.values():
        found = {pair for line in lines for pair in TOKEN.findall(json.dumps(line))}
        by_slot = dict(found)
        assert found and "none" not in by_slot.values()
        assert len(by_slot) == len(
            found
        )  # one code per slot from the first line to the last
        codes.append(set(by_slot.values()))
    assert sum(map(len, codes)) == len(set().union(*codes))


def test_w05_the_key_line_comes_first_and_once(everything):
    _answers, output = everything
    fetchers = {"serper_service", "price_service", "review_service", "rating_service"}
    without = []
    for lines in _by_request(output).values():
        at = [
            i
            for i, line in enumerate(lines)
            if line["message"].startswith("[COMPARE_KEY] ")
        ]
        if not at:
            without.append(lines)
            continue
        assert len(at) == 1
        assert not fetchers & {line["module"] for line in lines[: at[0]]}
        assert re.fullmatch(
            r"\[COMPARE_KEY\] (?:a=typed_a:[0-9a-f]{12} a_len=\d+ b=typed_b:[0-9a-f]{12} b_len=\d+ )?"
            r"q=typed_q:[0-9a-f]{12} q_len=\d+ request=none",
            lines[at[0]]["message"],
        )
    (prices,) = without  # one product, no comparison
    assert "typed_a:" + typed_text._code("Jessamord Vilhelmine") in json.dumps(prices)


def test_w06_the_price_line_keeps_its_fields(everything):
    _answers, output = everything
    outcomes = [
        l["message"]
        for l in output.lines()
        if l["message"].startswith("PRICE_OUTCOME ")
    ]
    assert len(outcomes) >= 14
    fields = (
        "slot product shown amount currency size_ml method retailer marketplace origin race "
        "race_ms reconcile pend_reason display_rule miss miss_host miss_status miss_rule fam "
        "rejected examples cache_write cap host"
    ).split()
    for text in outcomes:
        parts = [part.split("=", 1) for part in text.split()[1:]]
        assert [part[0] for part in parts] == fields
        said = dict(parts)
        assert TOKEN.fullmatch(said["product"]).group(1) == "ab"[int(said["slot"])]


def test_w07_a_line_after_the_route_has_returned_is_read(everything):
    """The stream's own work runs after its route: its price lines hold tokens."""
    _answers, output = everything
    streams = [
        lines
        for lines in _by_request(output).values()
        if any(
            "SSE" in line["message"] or "stream" in line["message"].lower()
            for line in lines
        )
    ]
    assert streams
    assert any(
        line["message"].startswith("PRICE_OUTCOME ") and TOKEN.search(line["message"])
        for lines in streams
        for line in lines
    )


def test_w08_the_limiters_own_line():
    """It prints the path, which holds the product here, before the route itself runs."""
    from app.api import text_routes
    from app.middleware.rate_limiter import limiter

    async def nothing(*_a, **_kw):
        return {}

    path = "/api/v1/text/prices/Zorvex Quillane " + NUMBER
    limiter.reset()
    try:
        answers, output = _drive(
            lambda c: {i: c.get(path) for i in range(21)},
            CannedWeb({}),
            patches={
                (text_routes, "get_regional_prices"): nothing,
                (limiter, "enabled"): True,
            },
        )
    finally:
        limiter.reset()
    assert [a.status_code for a in answers.values()].count(429) == 1
    said = [l["message"] for l in output.lines() if "exceeded" in l["message"]]
    token = "typed_a:" + typed_text._code("Zorvex Quillane " + NUMBER)
    assert len(said) == 1 and said[0].endswith("/text/prices/" + token)
    assert left(output, *WORDS) == []


def test_w09_a_product_and_its_variant_are_one_text_for_the_price_search():
    """A line that cuts it in the middle of the variant holds no part of either."""
    from app.api import text_routes

    product, variant = "Zorvex Quillane " + NUMBER, "Mirathe of the Oldunby kind"

    async def cut(_brand, _name, _variant, query):
        assert query.split() == (product + " " + variant).split()
        log.info("[PRICE] query=%s", query[:50])
        return {}

    path = "/api/v1/text/prices/" + quote(product)
    _answers, output = _drive(
        lambda c: {"prices": c.get(path, params={"variant": variant})},
        CannedWeb({}),
        patches={(text_routes, "get_regional_prices"): cut},
    )
    said = [l["message"] for l in output.lines() if "[PRICE]" in l["message"]]
    assert said == ["[PRICE] query=typed_a:" + typed_text._code(product)]
    assert left(output, *WORDS) == []


# ---------------------------------------------------------------------------
# a correction, a time-out, an error
# ---------------------------------------------------------------------------
def _typo_hook(calls):
    async def corrected(products, explicit_pair):
        """As the hook leaves them: one corrected text in the product and in the pair."""
        for product, name in zip(products, ("Zorvex Quillane", "Mirathe Oldunby")):
            product["name"] = product["search_query"] = name
        calls.append(1)
        return ("Zorvex Quillane", "Mirathe Oldunby")

    return corrected


@pytest.mark.parametrize("route", ["compare", "compare/stream"])
def test_e01_a_corrected_name_is_noted(route):
    from app.services import typo_correction

    calls = []
    patches = {
        (typo_correction, "typo_correction_enabled"): lambda: True,
        (typo_correction, "correct_explicit_pair"): _typo_hook(calls),
    }
    typed = {"product_a": "zorvx quilane", "product_b": "mirath oldnby"}
    answers, output = _drive(
        lambda c: {"one": c.get("/api/v1/text/" + route, params=typed)},
        CannedWeb({"zorvex": PAIRS["zorvex"]}),
        patches=patches,
    )
    assert answers["one"].status_code == 200 and calls == [1]
    assert left(output, "zorvx", "quilane", "mirath", "oldnby", *WORDS) == []


@pytest.mark.parametrize("route", ["compare", "compare/stream"])
def test_e07_the_names_that_the_model_read_in_one_text(route):
    answers, output = _drive(
        lambda c: {"one": c.get("/api/v1/text/" + route, params={"q": MISTYPED})},
        CannedWeb({"corvantis": PAIRS["corvantis"]}),
    )
    assert answers["one"].status_code == 200
    names = " ".join(PAIRS["corvantis"]).split()
    assert left(output, *names, "eldrmos", "bragwin", NUMBER) == []


@pytest.mark.parametrize("route", ["compare", "compare/stream"])
def test_e04_the_names_that_the_resolver_wrote(route):
    """A house that only the typed name gave is a typed word; the catalogue's names stay readable."""
    from app.services import product_resolver

    async def resolved(*_a, **_kw):
        sides = [
            _side(product_resolver, "Zorvex", "Umbrasine", True),
            _side(product_resolver, "Brandtmar", "Ilvessen", False),
        ]
        return _resolution(product_resolver, sides)

    typed = {"product_a": "zorvex umbrasin", "product_b": "brandmar ilvesen"}
    answers, output = _drive(
        lambda c: {"one": c.get("/api/v1/text/" + route, params=typed)},
        CannedWeb({"umbrasine": ("Zorvex Umbrasine", "Brandtmar Ilvessen")}),
        patches={
            (product_resolver, "product_resolver_enabled"): lambda: True,
            (product_resolver, "resolve_pair"): resolved,
        },
    )
    assert answers["one"].status_code == 200
    assert left(output, "zorvex umbrasin", "brandmar", "ilvesen") == []
    assert left(output, "brandtmar ilvessen") == ["brandtmar ilvessen"]


SHOP_LINES = re.compile(r"\.iherb\.com/search\?kw=typed_([ab]):[0-9a-f]{12}&lang=")


def test_e05_the_shop_address_of_a_supplement():
    """The address leaves the count and the word vitamin out of the typed name."""
    typed = {
        "product_a": "Zorvex Quillane Vitamin C 60 tablets",
        "product_b": "Mirathe Oldunby Vitamin D 30 capsules",
        "selected_category": "supplements",
    }
    web = CannedWeb({"zorvex": PAIRS["zorvex"]}, priceless=True)
    answers, output = _drive(
        lambda c: {"one": c.get("/api/v1/text/compare", params=typed)}, web
    )
    text = "\n".join(line["message"] for line in output.lines())
    assert set(SHOP_LINES.findall(text)) == {"a", "b"}
    assert left(output, *WORDS) == []


def test_e06_a_name_without_its_model_words():
    """The last search leaves the words behind the line out: ``Ultra 256gb``."""
    typed = {
        "product_a": "Zorvex Quillane Ultra 256gb",
        "product_b": "Mirathe Oldunby Pro Max",
    }
    web = CannedWeb({"zorvex": PAIRS["zorvex"]}, priceless=True)
    _answers, output = _drive(
        lambda c: {"one": c.get("/api/v1/text/compare", params=typed)}, web
    )
    searches = [q.lower() for q in web.searches if "quillane" in q.lower()]
    assert any("ultra" not in q and "256" not in q for q in searches)
    assert left(output, *WORDS) == []


def test_e02_a_time_out(monkeypatch):
    from app.services import structured_comparison_service as scs

    typed = {"product_a": "Zorvex Quillane " + NUMBER, "product_b": "Mirathe Oldunby"}
    answers, output = _drive(
        lambda c: {
            "post": c.post("/api/v1/text/compare", json=typed),
            "stream": c.get("/api/v1/text/compare/stream", params=typed),
        },
        CannedWeb({"zorvex": PAIRS["zorvex"]}, wait=1.0),
        patches={(scs, "STREAM_HARD_CAP_SECONDS"): 0.2},
    )
    assert answers["post"].status_code == 503
    assert left(output, *WORDS) == [] and output.err.getvalue() == ""
    assert any("cap" in line["message"].lower() for line in output.lines())


def test_e03_an_error_that_quotes_the_text():
    from app.services import structured_comparison_service as scs

    async def broken(_self, query, *_a, explicit_pair=None, **_kw):
        raise RuntimeError("cannot compare %r %r" % (query, explicit_pair))

    typed = {"product_a": "Zorvex Quillane " + NUMBER, "product_b": "Mirathe Oldunby"}
    answers, output = _drive(
        lambda c: {
            "post": c.post("/api/v1/text/compare", json=typed),
            "one text": c.post("/api/v1/text/compare", json={"query": LONG}),
        },
        CannedWeb({}),
        patches={(scs.StructuredComparisonService, "compare_from_text"): broken},
    )
    assert {a.status_code for a in answers.values()} == {500}
    assert left(output, *WORDS) == [] and output.err.getvalue() == ""
    quoted = [line for line in output.lines() if "cannot compare" in json.dumps(line)]
    assert quoted and any("Traceback" in line.get("exception", "") for line in quoted)


# ---------------------------------------------------------------------------
# where a line can come from: the two real middlewares around small routes
# ---------------------------------------------------------------------------
def _small_app(done):
    app = FastAPI()
    app.add_middleware(ErrorHandlerMiddleware)
    app.add_middleware(RequestIDMiddleware)

    def say(where):
        log.info("%s found %s", where, TEXT)
        done.append(where)

    async def later():
        await asyncio.sleep(0.05)
        say("task")

    @app.get("/thread")
    async def thread():
        typed_text.note("a", TEXT)
        await asyncio.to_thread(say, "thread")

    @app.get("/background")
    async def background(tasks: BackgroundTasks):
        typed_text.note("a", TEXT)
        tasks.add_task(say, "background")

    @app.get("/task")
    async def task():
        typed_text.note("a", TEXT)
        app.state.task = asyncio.create_task(later())

    @app.get("/stream")
    async def stream():
        typed_text.note("a", TEXT)

        async def body():
            say("stream")
            yield b"x"
            await asyncio.sleep(0)
            say("stream end")

        return StreamingResponse(body())

    @app.get("/error")
    async def error():
        typed_text.note("a", TEXT)
        raise RuntimeError("no answer for " + TEXT)

    @app.get("/twice")
    async def twice(name: str):
        typed_text.note("a", name)
        for _ in range(5):
            log.info("found %s", name)
            await asyncio.sleep(0)

    return app


def _small(*paths):
    done = []

    async def run():
        transport = httpx2.ASGITransport(
            app=_small_app(done), raise_app_exceptions=False
        )
        async with httpx2.AsyncClient(
            transport=transport, base_url="http://test"
        ) as client:
            answers = await asyncio.gather(*(client.get(path) for path in paths))
            await asyncio.sleep(0.15)
            return [answer.status_code for answer in answers]

    with written("INFO") as output:
        return asyncio.run(run()), output, done


@pytest.mark.parametrize("path", ["thread", "background", "task", "stream"])
def test_s01_a_line_from_anywhere_in_the_request(path):
    codes, output, done = _small("/" + path)
    assert codes == [200] and done[0] == path
    assert left(output, *WORDS) == []
    said = [line for line in output.lines() if "found" in line["message"]]
    assert len(said) == len(done) and len({line["rid"] for line in said}) == 1


def test_s02_the_error_handler_writes_outside_the_route():
    codes, output, _done = _small("/error")
    assert codes == [500] and left(output, *WORDS) == []
    (line,) = [
        line for line in output.lines() if line["message"].startswith("Unhandled")
    ]
    assert re.fullmatch(
        r"Unhandled RuntimeError: no answer for typed_a:[0-9a-f]{12}", line["message"]
    )
    assert "Traceback" in line["exception"] and RID.match(line["rid"])


def test_s03_two_requests_at_the_same_time():
    names = "Zorvex Quillane", "Mirathe Oldunby"
    codes, output, _done = _small(*("/twice?name=" + quote(name) for name in names))
    assert codes == [200, 200] and left(output, *WORDS) == []
    by = {}
    for line in output.lines():
        if line["module"] == "test_log_red2_box":
            by.setdefault(line["rid"], set()).add(line["message"])
    assert len(by) == 2
    want = {"found typed_a:" + typed_text._code(name) for name in names}
    assert set().union(*by.values()) == want and all(
        len(said) == 1 for said in by.values()
    )


def test_s04_the_clients_own_id_is_not_the_mark():
    done = []

    async def run():
        transport = httpx2.ASGITransport(app=_small_app(done))
        async with httpx2.AsyncClient(
            transport=transport, base_url="http://test"
        ) as client:
            await client.get("/thread", headers={"X-Request-ID": "0123abcd"})

    with written("INFO") as output:
        asyncio.run(run())
    (line,) = [line for line in output.lines() if "found" in line["message"]]
    assert RID.match(line["rid"]) and line["rid"] != "0123abcd"


# ---------------------------------------------------------------------------
# a fault in the step itself
# ---------------------------------------------------------------------------
def _raise(*_a, **_kw):
    raise RuntimeError("Zorvex Quillane")


FAULTS = {
    "the box": lambda mp: mp.setattr(typed_text, "request_mark", _raise),
    "the match": lambda mp: mp.setattr(typed_text, "_hide", _raise),
    "the way back": lambda mp: mp.setattr(typed_text._Places, "border", _raise),
    "the traceback": lambda mp: mp.setattr(
        logging_config.StructuredFormatter, "formatException", _raise
    ),
    "the names": lambda mp: mp.setattr(typed_text, "_entries", _raise),
    "the code": lambda mp: mp.setattr(typed_text, "_code", _raise),
}


@pytest.mark.parametrize("fault", list(FAULTS))
def test_f01_a_fault_withholds_the_line(monkeypatch, fault):
    FAULTS[fault](monkeypatch)

    def request():
        typed_text.note("a", "Zorvex Quillane")
        try:
            raise ValueError("Zorvex Quillane")
        except ValueError:
            log.error("price of %s", "Zorvex Quillane", exc_info=True)

    with written() as output:
        in_a_request(request)
    assert left(output, *WORDS) == [] and output.err.getvalue() == ""
    line = output.line()
    assert sorted(line) == ["level", "line", "message", "module", "reason", "timestamp"]
    assert (line["message"], line["level"]) == ("message withheld", "ERROR")
    assert line["reason"] == "RuntimeError"
    assert line["module"] == "test_log_red2_box" and line["line"] > 0


def test_f02_a_fault_of_json(monkeypatch):
    real, calls = json.dumps, []

    def dumps(value, *a, **kw):
        if "price of" in str(value):
            calls.append(1)
            _raise()
        return real(value, *a, **kw)

    monkeypatch.setattr(logging_config.json, "dumps", dumps)
    with written() as output:
        log.info("price of %s", "Zorvex Quillane")
    monkeypatch.undo()
    assert calls == [1] and left(output, *WORDS) == [] and output.err.getvalue() == ""
    assert output.line()["message"] == "message withheld"


@pytest.mark.parametrize("inside", [True, False])
def test_f03_a_line_with_wrong_arguments(inside):
    """Python prints the raw arguments when a formatter raises; this one never does."""

    def request():
        if inside:
            typed_text.note("a", "Zorvex Quillane")
        log.info("amount=%d", "Zorvex Quillane")

    with written() as output:
        in_a_request(request)
    line = output.line()
    assert (line["message"], line["reason"]) == ("message withheld", "TypeError")
    assert left(output, *WORDS) == [] and output.err.getvalue() == ""


def test_f04_a_fault_never_reaches_the_request(monkeypatch):
    monkeypatch.setattr(typed_text, "_entries", _raise)
    monkeypatch.setattr(typed_text, "_flat", _raise)
    in_a_request(typed_text.note, "a", "Zorvex Quillane")
    in_a_request(typed_text.note_names, [{"name": "Zorvex Quillane"}])
    in_a_request(typed_text.note_shortened, "Zorvex Quillane", "Zorvex")
    assert in_a_request(typed_text.compare_key) == "request=none"


def test_f06_a_resolver_answer_of_another_shape_withholds_the_lines():
    def request():
        typed_text.note_typed_houses(
            [{"brand": "Zorvex", "name": "Quillane"}], object()
        )
        log.info("Zorvex Quillane")

    with written() as output:
        in_a_request(request)
    line = output.line()
    assert (line["message"], line["reason"]) == ("message withheld", "AttributeError")


class _Refuses(io.StringIO):
    def write(self, _text):
        raise BrokenPipeError("Zorvex Quillane")


def test_f05_a_line_that_the_stream_does_not_take():
    """Python's own handler would print the raw arguments on the other stream."""
    with written() as output:
        logging.getLogger().handlers[0].setStream(_Refuses())
        log.info("price of %s", "Zorvex Quillane")
    assert output.out.getvalue() == "" and left(output, *WORDS) == []
    assert re.fullmatch(
        r"log line not written: module=test_log_red2_box line=\d+ reason=BrokenPipeError\n",
        output.err.getvalue(),
    )


# ---------------------------------------------------------------------------
# what does not change
# ---------------------------------------------------------------------------
class MainFormatter(logging.Formatter):
    """The formatter as it was before this unit."""

    def format(self, record):
        log_entry = {
            "timestamp": logging_config.datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "module": record.module,
            "message": record.getMessage(),
        }
        request_id = getattr(record, "request_id", None)
        if request_id:
            log_entry["request_id"] = request_id
        if record.exc_info and record.exc_info[0]:
            log_entry["exception"] = self.formatException(record.exc_info)
        return json.dumps(log_entry)


class _Clock:
    @staticmethod
    def now(_zone):
        return datetime(2026, 12, 24, 1, 2, 3, 456, tzinfo=timezone.utc)


def _records():
    def record(message, *args, level=logging.INFO, exc=None, **extra):
        made = log.makeRecord(
            log.name, level, "x.py", 7, message, args, exc, extra=extra or None
        )
        return made

    try:
        raise ValueError("Zorvex Quillane")
    except ValueError:
        exc = sys.exc_info()
    return [
        record("price of %s is %.3f", "Zorvex Quillane", 12.5),
        record(ARABIC + " \U0001f600 \ud83d %s", {"a": [1, None]}),
        record("line one\nline two\t%s", "\x00"),
        record("failed", level=logging.ERROR, exc=exc, request_id="abc"),
        record("no exception", exc=(None, None, None)),
        record({"an": "object"}),
        record("100%"),
    ]


@pytest.mark.parametrize("opened", [False, True])
def test_c01_a_line_without_a_noted_text_is_what_it_was(monkeypatch, opened):
    monkeypatch.setattr(logging_config, "datetime", _Clock)
    old, new = MainFormatter(), logging_config.StructuredFormatter()

    def compare():
        for record in _records():
            assert new.format(record) == old.format(record)

    in_a_request(compare) if opened else contextvars.copy_context().run(compare)


def test_c02_nothing_is_noted_outside_a_request():
    def outside():
        typed_text.note("a", "Zorvex Quillane")
        typed_text.note_names([{"name": "Zorvex Quillane"}])
        typed_text.note_shortened("Zorvex Quillane", "Zorvex")
        log.info("Zorvex Quillane")

    with written() as output:
        contextvars.copy_context().run(outside)
    assert output.line()["message"] == "Zorvex Quillane" and "rid" not in output.line()


@pytest.mark.parametrize("text", ["", "   ", "ab", "-- !", None, 7, b"Zorvex"])
def test_c03_a_text_too_short_to_tell_is_left_alone(text):
    def request():
        typed_text.note("a", text)
        log.info("ab -- ! 7 kept")

    with written() as output:
        in_a_request(request)
    assert output.line()["message"] == "ab -- ! 7 kept"


def test_c04_the_line_of_the_catalogue_keeps_house_and_line():
    """What the catalogue holds stays readable after a one-word entry; a typed number does not."""
    resolver = logging.getLogger("app.services.product_resolver")
    text = "[RESOLVE] a=%s/%s b=%s/%s outcome=%s ms=%d"

    def request():
        typed_text.note("a", "Quillane")
        typed_text.note("b", "Oldunby " + NUMBER)
        resolver.info(text, "Zorvex", "Quillane", "Mirathe", "Oldunby", "both", 12)
        resolver.info(
            text, "Zorvex", "Quillane", "Mirathe", "Oldunby " + NUMBER, "both", 12
        )
        resolver.info("[RESOLVE] refresh failed for %s", "Quillane")

    with written() as output:
        in_a_request(request)
    first, second, third = (line["message"] for line in output.lines())
    assert first == "[RESOLVE] a=Zorvex/Quillane b=Mirathe/Oldunby outcome=both ms=12"
    assert re.fullmatch(
        r"\[RESOLVE\] a=Zorvex/Quillane b=Mirathe/Oldunby typed_b:[0-9a-f]{12} outcome=both ms=12",
        second,
    )
    assert re.fullmatch(r"\[RESOLVE\] refresh failed for typed_a:[0-9a-f]{12}", third)


def test_c05_without_the_key_the_slot_stays(monkeypatch):
    monkeypatch.delenv("DEVICE_KEY_PEPPER")

    def request():
        typed_text.note("q", "Zorvex Quillane vs Mirathe Oldunby")
        typed_text.note("a", "Zorvex Quillane")
        typed_text.note("b", "Mirathe Oldunby")
        log.info("[COMPARE_KEY] %s", typed_text.compare_key())
        log.info("a=%s b=%s", "Zorvex Quillane", "Mirathe Oldunby")

    with written() as output:
        in_a_request(request)
    key, line = (line["message"] for line in output.lines())
    assert key == (
        "[COMPARE_KEY] a=typed_a:none a_len=15 b=typed_b:none b_len=15 "
        "q=typed_q:none q_len=34 request=none"
    )
    assert line == "a=typed_a:none b=typed_b:none" and left(output, *WORDS) == []


def test_c06_the_key_line_carries_the_checked_id_only(monkeypatch):
    from app.utils import request_context

    monkeypatch.setattr(
        request_context, "compare_request_id", lambda: "an-id-that-was-checked"
    )
    assert in_a_request(typed_text.compare_key) == "request=an-id-that-was-checked"
    monkeypatch.setattr(request_context, "compare_request_id", lambda: None)
    assert in_a_request(typed_text.compare_key) == "request=none"


# ---------------------------------------------------------------------------
# the lines changed by hand, and asyncio's own
# ---------------------------------------------------------------------------
class _Client:
    def __getattr__(self, _name):
        raise _Refused("Failing row contains (Zorvex Quillane, %s)" % NUMBER)


class _Refused(Exception):
    code = "23505"


RESULT = {
    "overview": {"products": [{"name": "Zorvex Quillane"}, {"name": "Mirathe Oldunby"}]}
}


def test_h01_a_failed_save_says_the_type_and_the_code(monkeypatch):
    from app.services import database_service

    monkeypatch.setattr(database_service, "_validate_renderable", lambda _p: True)
    monkeypatch.setattr(database_service, "get_supabase_client", _Client)
    with written() as output:
        assert (
            asyncio.run(database_service.save_comparison(RESULT, "Zorvex Quillane"))
            is None
        )
    line = [l for l in output.lines() if "saving" in l["message"]]
    (said,) = [l["message"] for l in line]
    known = "Error saving comparison: type=_Refused code=23505 line="
    assert said.startswith(known)
    source, first = inspect.getsourcelines(database_service.save_comparison)
    assert "client" in source[int(said[len(known) :]) - first]
    assert "exception" not in line[0] and left(output, *WORDS) == []


def test_h02_a_failed_spine_read_says_the_type_and_the_code(monkeypatch):
    from app.services import database_service, spec_spine_service

    monkeypatch.setattr(database_service, "get_admin_supabase_client", _Client)
    with written() as output:
        assert (
            spec_spine_service._lookup_supabase_sync("quillane|zorvex", "spec_spine")
            is None
        )
    said = [l["message"] for l in output.lines() if "spec_spine" in l["message"]]
    assert said == ["[spec_spine] supabase lookup failed type=_Refused code=23505"]
    assert left(output, *WORDS) == []


@pytest.mark.parametrize(
    "code, said_code, typed",
    [
        ("23505", "23505", "Zorvex Quillane"),
        ("Zorvex 1", "None", "Zorvex Quillane"),
        ("23505", "23505", FACE),
    ],
)
def test_h05_a_failed_drug_read_says_the_type_and_the_code(
    monkeypatch, code, said_code, typed
):
    """A code that is no short word of letters and digits is left out; a long text is tagged whole."""
    from app.services import drug_database_service
    from app.utils.typed_text import typed_text_tag

    monkeypatch.setattr(_Refused, "code", code)
    monkeypatch.setattr(drug_database_service, "get_supabase_client", _Client)
    with written() as output:
        asked = drug_database_service.find_matching_drugs(typed)
        assert asyncio.run(asked) == []
    lines = [l for l in output.lines() if "Drug database" in l["message"]]
    known = "Drug database lookup failed: %s type=_Refused code=%s"
    said = [(l["level"], l["message"]) for l in lines]
    assert said == [("WARNING", known % (typed_text_tag(typed), said_code))]
    assert left(output, *WORDS) == []


async def _lost():
    raise ValueError(TEXT)


async def _cut_off():
    raise ConnectionResetError(104, TEXT)


async def _without_a_number():
    raise OSError(TEXT)


LOST = {
    _lost: "ValueError",
    _cut_off: "ConnectionResetError errno=104",
    _without_a_number: "OSError",
}


@pytest.mark.parametrize("job", list(LOST), ids=lambda job: job.__name__)
def test_h03_a_task_whose_error_nobody_read(job):
    """asyncio writes this line when the task is cleared away, outside every request."""

    async def run():
        asyncio.get_running_loop().create_task(job(), name="Zorvex Quillane")
        await asyncio.sleep(0.01)
        import gc

        gc.collect()

    with written() as output:
        asyncio.run(run())
    (line,) = [l for l in output.lines() if "never retrieved" in l["message"]]
    place = r"coro=%s at \S*test_log_red2_box\.py:\d+" % job.__name__
    assert re.fullmatch(
        "Task exception was never retrieved %s: %s" % (place, LOST[job]),
        line["message"],
    )
    assert "in " + job.__name__ in line["exception"]
    assert line["exception"].endswith("\n" + LOST[job].split()[0])
    assert left(output, *WORDS) == [] and output.err.getvalue() == ""


#: what asyncio says before the first bracket or quotation mark holds none of the objects it prints
ASYNCIO = {
    "Exception in callback say('Zorvex Quillane')": "Exception in callback say",
    "Task was destroyed but it is pending!\ntask: <Task name='Zorvex'>": (
        "Task was destroyed but it is pending!"
    ),
    "Unhandled exception in event loop\nfuture: Zorvex": "Unhandled exception in event loop",
    "Executing <Handle say('Zorvex Quillane')> took 0.2 seconds": "Executing",
    "Executing <Task finished name='Zorvex' coro=<Shop.read() done, defined at /app/x.py:7> "
    "result='Quillane'> took 0.2 seconds": "Executing coro=Shop.read at /app/x.py:7",
    "Task {'Zorvex'}": "Task",
    'Address "Zorvex" is taken': "Address",
    "Address ['Zorvex'] is taken": "Address",
    "<Server Zorvex> is serving": "asyncio message",
    "task: coro=<Zorvex Quillane() running at /app/x.py:7>": "task: coro=",
}


@pytest.mark.parametrize("said", list(ASYNCIO))
def test_h04_how_an_asyncio_line_begins(said):
    with written() as output:
        logging.getLogger("asyncio").error(said)
    assert output.line()["message"] == ASYNCIO[said] and left(output, *WORDS) == []


# ---------------------------------------------------------------------------
# the cost
# ---------------------------------------------------------------------------
@functools.lru_cache(maxsize=1)
def _long_lines():
    noise = "tier=1 shop=alpha.example.test amount=12.5 reason=size_mismatch "
    return {
        "many lines": [
            noise + (LONG * 4 if i % 10 == 0 else str(i)) for i in range(1000)
        ],
        "one long line": [noise * 2_000 + LONG],
        "the first word again and again": [
            "Zorvex Quillane Mirathe Oldunby Zorvex " * 4_000
        ],
        "one word": ["z" * 200_000],
        "escapes": ["%d8%b9\\u0639" * 15_000],
    }


@pytest.mark.parametrize("name", list(_long_lines()))
def test_t01_a_line_costs_little(name):
    formatter = logging_config.StructuredFormatter()
    lines = [
        log.makeRecord(log.name, logging.INFO, "x.py", 7, "%s", (text,), None)
        for text in _long_lines()[name]
    ]

    def request():
        typed_text.note("q", LONG)
        typed_text.note("a", "Zorvex Quillane")
        typed_text.note("b", "Mirathe Oldunby")
        start = time.perf_counter()
        for record in lines:
            assert "message withheld" not in formatter.format(record)
        return time.perf_counter() - start

    assert in_a_request(request) < 5


TOO_LONG = {
    "one word": "z" * 64_000,
    "address signs": "z@" * 32_000,
    "one address sign": "z" * 60_000 + "@" + "z" * 3_999,
    "one letter at a time": "z " * 32_000,
    "digits": "1 " * 32_000,
    "one character more": "z" * 2_001,
}


@pytest.mark.parametrize("name", list(TOO_LONG))
def test_t03_a_text_beyond_the_limit_is_not_read(name):
    """Its request runs on, and its lines are withheld."""

    def request():
        start = time.perf_counter()
        typed_text.note("a", TOO_LONG[name])
        typed_text.note("b", "Mirathe Oldunby")
        log.info("price of %s", "Mirathe Oldunby")
        return time.perf_counter() - start

    with written() as output:
        assert in_a_request(request) < 0.5
    line = output.line()
    assert (line["message"], line["reason"]) == ("message withheld", "text too long")


LONGEST = {
    "one word": "z" * 2_000,
    "address signs": "z@" * 1_000,
    "one address sign": "z" * 1_990 + "@" + "z" * 9,
    "one letter at a time": "z " * 1_000,
    "digits": "1 2 3 4 5 6 7 8 9 1 2 3 x " * 76,
    "words": "Zorvex Quillane " * 125,
}


@pytest.mark.parametrize("name", list(LONGEST))
def test_t04_the_longest_text_that_is_read(name):
    def request():
        start = time.perf_counter()
        typed_text.note("q", LONGEST[name])
        typed_text.note("a", LONGEST[name], LONGEST[name][2:])
        for shown in (LONGEST[name], "nothing of it", LONGEST[name][:500]):
            log.info("price of <%s>", shown)
        return time.perf_counter() - start

    with written() as output:
        assert in_a_request(request) < 2
    messages = [line["message"] for line in output.lines()]
    assert messages[1] == "price of <nothing of it>"
    code = typed_text._code(LONGEST[name])
    for message in (messages[0], messages[2]):
        assert re.fullmatch("price of <typed_a:%s[@ ]*>" % code, message)


def test_t05_a_very_long_name_through_the_real_route():
    """The quick route sets no limit of its own: the answer comes, and no line holds a word."""
    typed = {"product1": "Zorvex" * 10_000, "product2": "Mirathe Oldunby"}
    start = time.perf_counter()
    answers, output = _drive(
        lambda c: {"one": c.post("/api/v1/text/quick", json=typed)},
        CannedWeb({"zorvex": PAIRS["zorvex"]}),
    )
    assert time.perf_counter() - start < 30
    assert answers["one"].status_code == 200
    assert left(output, *WORDS) == []
    withheld = [l for l in output.lines() if l["message"] == "message withheld"]
    assert withheld and {l["reason"] for l in withheld} == {"text too long"}


def test_t02_threads_of_one_request_share_the_box():
    def request():
        context = [contextvars.copy_context() for _ in range(4)]
        typed_text.note("a", "Zorvex Quillane")  # after the threads took their context
        seen = []
        threads = [
            threading.Thread(
                target=c.run,
                args=(lambda: seen.append(typed_text.hide("zorvex quillane")),),
            )
            for c in context
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        return seen

    assert set(in_a_request(request)) == {
        "typed_a:" + typed_text._code("Zorvex Quillane")
    }
