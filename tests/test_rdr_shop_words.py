"""RDR-TEXT, the shops' own words: for a drawn sample the nightly reader logs what the feed said about it.

The walk rows run the walker over invented shops (the rig of test_rdr_text_read). Without the setting the walk is
today's; with it no request, no row, no count of a host and no report entry changes, and the log gains lines.
All shops, houses and names are invented.
"""

import hashlib
import random
import re
import sys

import pytest

from scripts import feed_shop_words as fsw
from tests import test_rdr_text_read as rig
from tests import test_s81_d09_feed_walker as d09

SETTING = "FEED_WALKER_SHOP_WORDS"
MODULE = "scripts.feed_shop_words"
WOO = rig.WOO


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    import app.main  # noqa: F401  (first: it may load a dotenv file)

    names = (
        SETTING,
        rig.FLAG,
        "ENABLE_FEED_WALKER",
        "FEED_WALKER_MAX_PAGES",
        "FEED_WALKER_CURRENCY_PROBES",
    )
    for name in names:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("SUPABASE_URL", "https://" + "shop-words-test" + ".invalid")
    monkeypatch.setenv("SUPABASE_SERVICE_KEY", "svc" + "-" + "y" * 10)


def _page(n, name, size="100ml", **more):
    return rig._woo(
        n, name, [rig._attribute("Size", size)], "<p>A calm sea.</p>", **more
    )


def _walk(monkeypatch, tmp_path, caplog, setting, pages=None, mode="apply"):
    """One run of the walker over the rig's shops, or over one WooCommerce shop with ``pages``."""
    d09._set(monkeypatch, SETTING, setting)
    world = None
    if pages is not None:
        world = [d09._merchant(WOO, mechanism="woo_store_json", rank=1)], {
            "https://%s/wp-json" % WOO: pages
        }
    return rig._walk(monkeypatch, tmp_path, caplog, None, mode, world)


def _split(run):
    """(the unit's lines without the prefix, the run without them)."""
    own = [
        m.split(" ", 1)[1]
        for _, m in run["log"]
        if m.split(" ", 1)[1].startswith("shop_words")
    ]
    return own, dict(
        run,
        log=[(level, m) for level, m in run["log"] if m.split(" ", 1)[1] not in own],
    )


# ---------------------------------------------------------------------------------------------------------- the walk


@pytest.mark.parametrize("mode", ["true", "apply"])
def test_unset_is_the_walk_of_today_and_set_adds_only_its_lines(
    monkeypatch, tmp_path, caplog, mode
):
    monkeypatch.setitem(
        sys.modules, MODULE, None
    )  # unset never asks for the module: an import would fail
    off = _walk(monkeypatch, tmp_path, caplog, None, mode=mode)
    for blank in ("", "  "):
        assert _walk(monkeypatch, tmp_path, caplog, blank, mode=mode) == off
    assert len(off["log"]) >= 4 and _split(off)[0] == []
    monkeypatch.setitem(sys.modules, MODULE, fsw)
    own, rest = _split(_walk(monkeypatch, tmp_path, caplog, "7@" + WOO, mode=mode))
    assert rest == off
    assert len(own) > 3 and {
        re.match(r"shop_words host=(\S+) ", line).group(1) for line in own
    } == {WOO}


def test_a_line_shows_the_shops_own_words(monkeypatch, tmp_path, caplog):
    page = _page(
        1,
        "Orvelle &#8211; Harbour <b>EDP</b>",
        size="100ml",
        type="simple",
        price_html="<del>15.000 BD</del> <ins>12.500 BD</ins>",
        categories=[{"id": 3, "name": "Women"}, {"id": 4, "name": "Gift Sets"}],
        tags=[{"id": 5, "name": "Fresh"}],
        short_description="<p>For women.</p>",
        is_in_stock=True,
    )
    page["prices"] = dict(
        page["prices"],
        price="12500",
        regular_price="15000",
        sale_price="12500",
        currency_code="BHD",
    )
    page["prices"]["currency_minor_unit"] = 3
    own, _ = _split(
        _walk(monkeypatch, tmp_path, caplog, "7@" + WOO, d09._woo_page([page]))
    )
    head, line = own
    assert (
        head
        == "shop_words host=%s end=ok pages=1 products=1 landed=1 shown=1 error=0 last=-"
        % WOO
    )
    said = dict(re.findall(r"(\w+)=(.*?)(?= \w+=|$)", line))
    assert said.pop("pid").startswith("fragrances|orvelle|") and said.pop("host") == WOO
    assert said == {
        "rank": "1",
        "name": "Orvelle \u2013 Harbour EDP",
        "brand": "Orvelle",
        "shown": "15.000 BD 12.500 BD",
        "price": "12500",
        "regular": "15000",
        "sale": "12500",
        "from": "-",
        "to": "-",
        "unit": "3",
        "cur": "BHD",
        "stock": "yes",
        "type": "simple",
        "kinds": "Women / Gift Sets",
        "tags": "Fresh",
        "list": "Size: 100ml",
        "text": "A calm sea.",
        "short": "For women.",
        "at": "https://%s/product/piece-1/" % WOO,
    }


def test_two_pages_of_one_product_stand_side_by_side(monkeypatch, tmp_path, caplog):
    pages = [
        _page(1, "Orvelle Harbour EDP 100ml"),
        _page(2, "Orvelle Harbour EDP Gift Set 100ml"),
    ]
    own, _ = _split(
        _walk(monkeypatch, tmp_path, caplog, "7@" + WOO, d09._woo_page(pages))
    )
    assert "products=1 landed=2 shown=2" in own[0]
    assert [re.search(r" name=(.*?) brand=", line).group(1) for line in own[1:]] == [
        p["name"] for p in pages
    ]


def test_a_shop_of_the_other_reader_has_only_its_head(monkeypatch, tmp_path, caplog):
    own, _ = _split(_walk(monkeypatch, tmp_path, caplog, "7@%s,%s" % (rig.SHOP, WOO)))
    heads = [line for line in own if " end=" in line]
    assert len(heads) == 2 and "products=0 landed=0 shown=0 error=0" in heads[0]


def test_a_line_says_how_the_walk_ended(monkeypatch, tmp_path, caplog):
    own, _ = _split(_walk(monkeypatch, tmp_path, caplog, "7@" + WOO, (403, {}, "no")))
    (head,) = own
    assert "end=ok" not in head and "pages=0 products=0" in head


@pytest.mark.parametrize(
    "name", ["www." + WOO, "https://" + WOO, WOO + ".", WOO + ";a", "b " + WOO]
)
def test_a_host_that_no_walk_takes_is_one_warning(monkeypatch, tmp_path, caplog, name):
    off = _walk(monkeypatch, tmp_path, caplog, None)
    own, rest = _split(_walk(monkeypatch, tmp_path, caplog, "7@" + name))
    assert own == ["shop_words_no_walk hosts=" + name] and rest == off


SETTINGS = [
    "7",
    "@",
    "@" + WOO,
    "7@",
    "7@,",
    "x@" + WOO,
    "-7@" + WOO,
    "7.0@" + WOO,
    "2147483648@" + WOO,
    "9" * 5000 + "@" + WOO,
]
SETTINGS += [
    "\u0667@" + WOO,
    "7@" + ",".join("shop-%d.example.com" % n for n in range(11)),
]


@pytest.mark.parametrize("setting", SETTINGS, ids=range(len(SETTINGS)))
def test_a_setting_that_cannot_be_read_is_one_warning(
    monkeypatch, tmp_path, caplog, setting
):
    off = _walk(monkeypatch, tmp_path, caplog, None)
    own, rest = _split(_walk(monkeypatch, tmp_path, caplog, setting))
    assert own == ["shop_words_setting_skipped (ValueError)"] and rest == off


def test_a_module_that_does_not_load_runs_the_walk_as_unset(
    monkeypatch, tmp_path, caplog
):
    off = _walk(monkeypatch, tmp_path, caplog, None)
    monkeypatch.setitem(sys.modules, MODULE, None)
    own, rest = _split(_walk(monkeypatch, tmp_path, caplog, "7@" + WOO))
    assert own == ["shop_words_setting_skipped (ModuleNotFoundError)"] and rest == off


def test_a_fault_is_counted_and_the_walk_goes_on(monkeypatch, tmp_path, caplog):
    off = _walk(monkeypatch, tmp_path, caplog, None)

    def broken(product):
        raise RuntimeError("no")

    monkeypatch.setattr(fsw, "page_words", broken)
    own, rest = _split(_walk(monkeypatch, tmp_path, caplog, "7@" + WOO))
    assert (
        len(own) == 1
        and "shown=0" in own[0]
        and "error=0" not in own[0]
        and rest == off
    )


def test_lines_that_fail_are_one_warning(monkeypatch, tmp_path, caplog):
    off = _walk(monkeypatch, tmp_path, caplog, None)
    monkeypatch.setattr(fsw.ShopWords, "lines", lambda self, *a: 1 / 0)
    own, rest = _split(_walk(monkeypatch, tmp_path, caplog, "7@" + WOO))
    assert (
        own == ["shop_words_skipped host=%s (ZeroDivisionError)" % WOO] and rest == off
    )


def test_the_deploy_file_watches_the_module():
    assert '"scripts/feed_shop_words.py"' in (
        rig.ROOT / "railway.feedwalker.json"
    ).read_text(encoding="utf-8")


# ----------------------------------------------------------------------------------------------------------- the draw


def _drawn(seed, pids, number=fsw.HELD):
    """The first of the draw, worked out here by the formula of the sample tool."""
    place = {
        pid: hashlib.sha256(
            ("match-sample-1\n" + str(seed) + "\n" + pid).encode("utf-8")
        ).hexdigest()
        for pid in pids
    }
    return sorted(pids, key=lambda pid: (place[pid], pid))[:number]


def _held(words):
    """The product ids of the lines, each once."""
    return list(
        dict.fromkeys(
            re.search(r" pid=(.*?) name=", line).group(1)
            for line in words.lines("s", "ok", 1)[1:]
        )
    )


def test_the_products_are_the_first_of_the_draw_in_any_order():
    pids = ["fragrances|orvelle|piece-%d|EDP" % n for n in range(400)] + [
        "fragrances|orvelle|\u0646\u0648\u0631|-"
    ]
    for turn in range(3):
        random.Random(turn).shuffle(pids)
        words = fsw.ShopWords(20261224)
        for pid in pids + pids[:80]:
            words.take(pid, {"name": pid})
        assert _held(words) == _drawn(20261224, pids)
        last = hashlib.sha256(
            ("match-sample-1\n20261224\n" + _held(words)[-1]).encode("utf-8")
        ).hexdigest()
        assert words.lines("s", "ok", 1)[0].endswith(" last=" + last[:16])
    assert set(_drawn(7, pids)) != set(_drawn(20261224, pids))


def test_products_that_a_sheet_cannot_draw_push_none_of_it_out():
    """A sheet of 50 draws only products with a stored offer; the reader files the others too."""
    pids = ["fragrances|orvelle|piece-%d|EDP" % n for n in range(1000)]
    for seed in range(20):
        offered = random.Random(seed).sample(pids, 700)
        words = fsw.ShopWords(seed)
        for pid in pids:
            words.take(pid, {"name": pid})
        assert set(_drawn(seed, offered, 50)) <= set(_held(words))


def test_a_shop_with_few_products_has_no_last_rank():
    words = fsw.ShopWords(7)
    for n in range(fsw.HELD):
        words.take("fragrances|orvelle|piece-%d|-" % n, {})
    assert words.lines("s", "ok", 1)[0].endswith(" last=-")
    words.take("fragrances|orvelle|one-more|-", {})
    assert not words.lines("s", "ok", 1)[0].endswith(" last=-")


def test_the_rank_is_that_of_the_sample_tool():
    tool = pytest.importorskip("scripts.kb_match_sample")
    for seed in (0, 7, 20261224, fsw.SEED_MAX):
        for pid in (
            "fragrances|orvelle|harbour|-",
            "fragrances|orvelle|\u0646\u0648\u0631|EDP",
        ):
            assert fsw.rank(seed, pid) == tool._rank(seed, pid)
    assert tool.SEED_MAX == fsw.SEED_MAX


def test_of_more_pages_than_the_cap_the_last_are_shown():
    words = fsw.ShopWords(7)
    for n in range(11):
        words.take("fragrances|orvelle|harbour|-", {"name": "Orvelle Harbour %d" % n})
    head, *lines = words.lines("s", "ok", 1)
    assert "products=1 landed=11 shown=8 error=0" in head
    assert [re.search(r" name=(.*?) brand=", line).group(1) for line in lines] == [
        "Orvelle Harbour %d" % n for n in range(3, 11)
    ]


def test_the_hosts_of_the_setting_are_read_in_small_letters():
    assert list(fsw.start(" 7@ Shop.Example.com ,b.example.com ")) == [
        "shop.example.com",
        "b.example.com",
    ]


def test_a_product_id_stays_on_its_line():
    words = fsw.ShopWords(7)
    for pid in (
        "fragrances|orvelle|harbour|-",
        "fragrances|orv" + chr(27) + "[31melle|harbour|-",
    ):
        words.take(pid, {"name": "Orvelle Harbour"})
    _, *lines = words.lines("s", "ok", 1)
    said = {re.search(r" pid=(.*?) name=", line).group(1) for line in lines}
    assert all(line.isprintable() for line in lines)
    assert said == {
        "fragrances|orvelle|harbour|-",
        ascii("fragrances|orv" + chr(27) + "[31melle|harbour|-"),
    }


# ------------------------------------------------------------------------------------------------------------ a page

WRONG = [
    {},
    {
        "prices": [],
        "attributes": {"a": 1},
        "variations": "x",
        "brands": None,
        "categories": [None, 5, {"name": 7}],
    },
    {
        "prices": {"price": 12500, "currency_code": None},
        "attributes": [{"name": None, "terms": [{"name": None}, 3]}],
    },
    {
        "name": 5,
        "permalink": None,
        "description": b"x",
        "price_html": 7,
        "is_in_stock": "yes",
        "variations": [[], {}],
    },
    {"prices": "12.500", "is_in_stock": None},
    {"attributes": 5, "brands": True, "categories": 1.5, "tags": 7},
]


@pytest.mark.parametrize("page", WRONG)
def test_wrong_types_in_a_page(page):
    line = fsw.page_words(page)
    assert (
        line.startswith("name=- brand=- ")
        and " stock=- " in line
        and line.endswith(" at=-")
        and "\n" not in line
    )


def test_long_words_are_cut_and_a_line_stays_one_line():
    long = "a=b\n\u2028c " * 900
    many = [{"name": long, "terms": [{"name": long}] * 9}] * 9
    page = dict.fromkeys(
        ("name", "permalink", "description", "short_description", "price_html", "type"),
        long,
    )
    page.update(
        prices=dict.fromkeys(
            ("price", "regular_price", "sale_price", "currency_code"), long
        )
    )
    page.update(brands=many, categories=many, attributes=many, tags=many)
    line = fsw.page_words(page)
    before, address = line.split(" at=")
    assert (
        len(before) < 2100
        and len(address) == 1000
        and line.isprintable()
        and before.count("=") == 17
    )


def test_a_number_is_shown_as_it_was_sent():
    span = {"min_amount": "12500", "max_amount": "25000"}
    line = fsw.page_words(
        {
            "prices": {
                "price": "350",
                "sale_price": "",
                "currency_minor_unit": 0,
                "price_range": span,
            }
        }
    )
    assert " price=350 regular=- sale=- from=12500 to=25000 unit=0 cur=- " in line
    assert " unit=- " in fsw.page_words({"prices": {"price": "350"}})
    odd = {
        "price": ["350"] * 9,
        "regular_price": {"a": 1},
        "sale_price": 12.5,
    }  # no number: only its kind is shown
    assert " price=list regular=dict sale=12.5 " in fsw.page_words({"prices": odd})


def test_an_address_is_shown_whole():
    address = "https://shop.example.com/?product=" + "%D9%86" * 90 + "-100ml"
    assert fsw.page_words({"permalink": address}).endswith(" at=" + address)


SEA = "The sea is calm and the harbour sleeps. "  # 40 characters
TEXTS = [
    ("<p>&nbsp;</p>", "-"),
    (SEA * 9 + "All is still.", SEA * 7 + "The sea is calm and"),
    (
        SEA * 9 + "Concentration: Eau de Parfum.",
        "The sea is calm and .. calm and the harbour sleeps. Concentration: Eau de Parfum.",
    ),
    (
        SEA * 9 + "Size 50 ml. " + SEA * 3 + "Tester.",
        "calm and .. and the harbour sleeps. Size 50 ml. The sea is calm and the .. calm and the harbour sleeps. Tester.",
    ),
    (
        "An Eau de Parfum. " + SEA * 9 + "Concentration: Extrait.",
        ".. calm and the harbour sleeps. Concentration: Extrait.",
    ),
    (
        SEA * 9 + "For women, 50 ml.",
        "The sea is calm and .. m and the harbour sleeps. For women, 50 ml.",
    ),
]


@pytest.mark.parametrize("text,end", TEXTS)
def test_the_first_telling_words_after_the_beginning_are_shown(text, end):
    words = re.search(
        r" text=(.*) short=Tester, 100 ml\. at=-$",
        fsw.page_words({"description": text, "short_description": "Tester, 100 ml."}),
    )
    assert words.group(1).endswith(end)
