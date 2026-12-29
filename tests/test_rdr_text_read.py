"""RDR-TEXT, step 1: the nightly reader counts what a shop's own texts say about strength and size.

The walk rows run the walker over invented shops (the rig of test_s81_d09_feed_walker). Off is the walk of
today; on changes no request, no row, no count of a host and no report entry, and adds its own lines to the log.
The other rows ask the module itself. All shops, houses and names are invented, but for the last row: it reads the
shop answers that the repository holds already.
"""

import json
import logging
import re
import sys
import time
from collections import Counter
from urllib.parse import quote

import pytest

from scripts import feed_text_read as ftr
from tests import test_s81_d09_feed_walker as d09

FLAG = "ENABLE_FEED_WALKER_TEXT_READ"
MODULE = "scripts.feed_text_read"
SHOP = "text-shop.example.com"
WOO = "text-woo.example.com"
NO_READER = "text-other.example.com"
HOUSE = "Orvelle"
ROOT = d09.ROOT


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    import app.main  # noqa: F401  (first: it may load a dotenv file)

    monkeypatch.delenv(FLAG, raising=False)
    for name in (
        "ENABLE_FEED_WALKER",
        "FEED_WALKER_MAX_PAGES",
        "FEED_WALKER_CURRENCY_PROBES",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("SUPABASE_URL", "https://" + "text-read-test" + ".invalid")
    monkeypatch.setenv("SUPABASE_SERVICE_KEY", "svc" + "-" + "y" * 10)


def _shopify(n, title, body, options=("Default Title",), stock=True, vendor=HOUSE):
    variant = d09._fx()["shopify_product"]["variants"][0]
    left = stock if isinstance(stock, tuple) else (stock,) * len(options)
    variants = [
        dict(
            variant,
            id=10 * n + k,
            title=option,
            sku="T-%d-%d" % (n, k),
            price="%d.000" % (20 + k),
            available=left[k],
        )
        for k, option in enumerate(options)
    ]
    return d09._shop_product(
        n,
        handle="piece-%d" % n,
        title=title,
        body_html=body,
        vendor=vendor,
        variants=variants,
    )


def _attribute(name, *terms):
    return {
        "id": 0,
        "name": name,
        "taxonomy": None,
        "terms": [{"id": 1, "name": t, "slug": "t"} for t in terms],
    }


def _woo(n, name, attributes, description="", **more):
    return d09._woo_product(
        id=100 + n,
        name=name,
        sku="W-%d" % n,
        brands=[{"name": HOUSE}],
        permalink="https://%s/product/piece-%d/" % (WOO, n),
        attributes=attributes,
        description=description,
        **more,
    )


SHOPIFY_WORLD = [
    _shopify(
        1,
        "Orvelle Harbour 100ml",
        "<p>A calm sea.</p><p>Concentration: <b>Eau de Parfum</b></p>",
    ),
    _shopify(
        2,
        "Orvelle Minuit Eau de Parfum 100ml",
        "<p>Our eau de toilette for the night.</p>",
    ),
    _shopify(3, "Orvelle Dune EDT 50ml", "<ul><li>EDT</li><li>50 ml</li></ul>"),
    _shopify(4, "Orvelle Harbour Gift Set", "<p>Eau de Parfum 100ml and 10ml</p>"),
    _shopify(5, "Orvelle Rose Oil", "<p>12 ml</p>"),
    _shopify(6, "Orvelle Slate", None, options=("50ml", "100ml"), stock=(False, True)),
    _shopify(
        7, "Orvelle Ember", "<p>Eau de parfum or eau de toilette, 50 ml or 100 ml.</p>"
    ),
    _shopify(
        8, "Orvelle Frost", "<p>Eau de parfum, 30 ml</p>", vendor=""
    ),  # no brand: the walk does not keep it
    _shopify(9, "Orvelle Reef 100ml", "<p></p>"),
    _shopify(
        10,
        "Orvelle Linden Eau de Parfum 100ml",
        "<p>Orvelle Linden Eau de Parfum 100ml is a rich scent.</p>",
    ),
    _shopify(11, "Orvelle Vesper 30ml", "<p>A parfum for the evening.</p>"),
    # the reader files it as a Parfum
    _shopify(
        12, "Orvelle Quay Le Parfum 100ml", "<p>An eau de parfum for the day.</p>"
    ),
]
WOO_WORLD = [
    _woo(
        1,
        "Orvelle Tide",
        [_attribute("Product type", "EDP"), _attribute("Size", "100ml")],
    ),
    _woo(
        2,
        "Orvelle Coral 75ml EDP",
        [_attribute("Concentration", "EDT"), _attribute("Size", "75ml")],
    ),
    _woo(
        3,
        "Orvelle Pine",
        [_attribute("Gender", "Unisex")],
        "<p>Extrait de parfum, 30 ml.</p>",
    ),
    _woo(
        4,
        "Orvelle Moss",
        [_attribute("Size", "50ml", "100ml")],
        variations=[{"id": 1}, {"id": 2}],
    ),
    # kept, then left without a price
    _woo(
        5,
        "Orvelle Reed 30ml",
        [_attribute("Size", "30ml")],
        prices=dict.fromkeys(("price", "regular_price"), ""),
    ),
    _woo(
        6,
        "Orvelle Fern",
        [_attribute("Concentration", "EDP"), _attribute("Size", "100ml")],
        short_description="<p>Eau de toilette, 100 ml</p>",
        variations=[{"id": 3}],
        is_in_stock=False,
    ),
    _woo(
        7,
        "Orvelle Vale Le Parfum 100ml",
        [],
        "<p>A calm garden.</p>",
        short_description="<p>Concentration: EDT</p>",
    ),
]


def _world():
    merchants = [
        d09._merchant(SHOP, rank=1),
        d09._merchant(WOO, mechanism="woo_store_json", rank=2, country="SA"),
        d09._merchant(
            NO_READER, mechanism="algolia", rank=3
        ),  # none of the two readers: no line of the unit
    ]
    probe = 200, {}, json.dumps({"product": {"variants": [{"price_currency": "BHD"}]}})
    routes = {
        "https://%s/products.json" % SHOP: d09._shop_page(SHOPIFY_WORLD),
        "https://%s/products/" % SHOP: probe,
        "https://%s/wp-json" % WOO: d09._woo_page(WOO_WORLD),
    }
    return merchants, routes


def _walk(monkeypatch, tmp_path, caplog, switch, mode="apply", world=None):
    """One run of the walker, recorded whole."""
    common, fw = d09._mods()
    d09._set(monkeypatch, FLAG, switch)
    merchants, routes = world or _world()
    rig = d09.Rig(monkeypatch, common, merchants=merchants, routes=routes)
    path = tmp_path / ("%s-%s.json" % (switch, mode))
    start = len(caplog.records)
    with caplog.at_level(logging.INFO):
        assert d09._run(fw, mode, monkeypatch, ["--report", str(path)]) == 0
    log = [
        (r.levelname, r.getMessage())
        for r in caplog.records[start:]
        if r.name in d09.G2_LOGGERS
    ]
    return {
        "fetches": [dict(f) for f in rig.fetches],
        "sleeps": list(rig.sleeps),
        "events": [list(e) for e in rig.events],
        "calls": [
            [q.table, [[n, list(a), k] for n, a, k in q.ops]]
            for q in rig.client.executed
        ],
        "report": d09._report(path),
        "log": log,
    }


def _own(run):
    """The unit's lines of a run, without the prefix."""
    return [m.split(" ", 1)[1] for _, m in run["log"] if re.match(r"\S+ text\w* ", m)]


def _counts(lines, head, axis):
    """The counts above zero of the one line that starts so."""
    (line,) = [
        m
        for m in lines
        if m.startswith("text " + head + " ") and " axis=%s " % axis in m
    ]
    return {
        k: int(v)
        for k, v in re.findall(r"(\w+)=(\d+)", line.split(" axis=")[1])
        if v != "0"
    }


# ---------------------------------------------------------------------------------------------------------- the walk


@pytest.mark.parametrize("mode", ["true", "apply"])
def test_off_is_the_walk_of_today_and_on_adds_only_its_lines(
    monkeypatch, tmp_path, caplog, mode
):
    monkeypatch.setitem(
        sys.modules, MODULE, None
    )  # off never asks for the module: an import would fail
    off = _walk(monkeypatch, tmp_path, caplog, None, mode)
    for word in ("", "0", "false", "off", "garbage"):
        assert _walk(monkeypatch, tmp_path, caplog, word, mode) == off, word
    assert len(off["log"]) >= 4 and _own(off) == []
    monkeypatch.setitem(sys.modules, MODULE, ftr)
    for word in ("1", "apply"):
        on = _walk(monkeypatch, tmp_path, caplog, word, mode)
        own = _own(on)
        assert (
            len([line for line in own if line.startswith("text host=")]) == 10
        )  # 2 shops, all, 2 countries; 2 axes
        assert any(line.startswith("text_sample ") for line in own) is (word == "1")
        rest = [(level, m) for level, m in on["log"] if m.split(" ", 1)[1] not in own]
        assert dict(on, log=rest) == off, word


def test_the_counts_of_two_shops(monkeypatch, tmp_path, caplog):
    own = _own(_walk(monkeypatch, tmp_path, caplog, "1"))
    shop, woo = (
        "host=%s country=BH end=ok pages=1" % SHOP,
        "host=%s country=SA end=ok pages=1" % WOO,
    )
    states = dict(
        kept=11,
        known=3,
        set=1,
        other_kind=1,
        silent=5,
        held=1,
        held_other=1,
        stock_held_other=1,
    )
    texts = dict(
        field_absent=5, text_absent=2, text_one=1, text_many=1, text_bare=1, fill_text=1
    )
    stock = dict(stock_silent=5, stock_fill_text=1, stock_bare=1, stock_many=1)
    assert _counts(own, shop, "strength") == {
        **states,
        **texts,
        **stock,
        **dict(other_text=1, same_text=1, same_title=1),
    }
    states = dict(
        kept=11,
        known=7,
        several_options=1,
        set=1,
        other_kind=1,
        silent=1,
        stock_silent=1,
        stock_many=1,
    )
    assert _counts(own, shop, "size") == {
        **states,
        **dict(field_absent=1, text_many=1, same_text=1, same_title=1),
    }
    sources = dict(
        field_none=3,
        field_one=2,
        text_absent=3,
        text_one=2,
        both_other=1,
        fill_field=1,
        fill_text=1,
    )
    stock = dict(stock_silent=4, stock_fill_field=1, stock_fill_text=1)
    states = dict(
        kept=7,
        known=1,
        silent=5,
        other_field=1,
        held=1,
        held_other=1,
        stock_held_other=1,
    )
    assert _counts(own, woo, "strength") == {**states, **sources, **stock}
    states = dict(kept=7, known=3, several_options=1, silent=3, same_field=2)
    sources = dict(
        field_none=1,
        field_one=2,
        text_absent=1,
        text_one=2,
        both_same=1,
        fill_field=2,
        fill_text=1,
    )
    stock = dict(stock_silent=2, stock_fill_field=1, stock_fill_text=1)
    assert _counts(own, woo, "size") == {**states, **sources, **stock}


def test_the_sums_hold_and_the_last_lines_add_the_shops_up(
    monkeypatch, tmp_path, caplog
):
    own = _own(_walk(monkeypatch, tmp_path, caplog, "apply"))
    for axis in ftr.AXES:
        shops = [_counts(own, "host=" + host, axis) for host in (SHOP, WOO)]
        total = _counts(own, "host=all country=all shops=2 ended_ok=2", axis)
        assert total == {
            k: sum(s.get(k, 0) for s in shops) for k in set().union(*shops)
        }
        for place, counts in zip(("BH", "SA"), shops):
            assert (
                _counts(own, "host=all country=%s shops=1 ended_ok=1" % place, axis)
                == counts
            )
        for counts in [*shops, total]:
            assert counts["kept"] == sum(counts.get(k, 0) for k in ftr.STATES)
            for group in ("field_", "text_"):
                assert counts["silent"] == sum(
                    v for k, v in counts.items() if k.startswith(group)
                )
    assert own[-1] == "text_samples written=0 left_out=0"


def test_a_line_says_how_the_walk_of_its_shop_ended(monkeypatch, tmp_path, caplog):
    merchants, routes = _world()
    page = d09._shop_page(
        [dict(SHOPIFY_WORLD[0], id=900 + n, handle="many-%d" % n) for n in range(250)]
    )
    pages = [page]
    routes["https://%s/products.json" % SHOP] = lambda *_: (
        pages.pop(0) if pages else (429, {}, "")
    )
    own = _own(_walk(monkeypatch, tmp_path, caplog, "apply", world=(merchants, routes)))
    heads = [line.split(" axis=")[0] for line in own if " axis=size " in line]
    assert re.fullmatch(
        r"text host=%s country=BH end=(?!ok )\S+ pages=\d+" % re.escape(SHOP), heads[0]
    )
    assert heads[1:] == [
        "text host=%s country=SA end=ok pages=1" % WOO,
        "text host=all country=all shops=2 ended_ok=1",
        "text host=all country=BH shops=1 ended_ok=0",
        "text host=all country=SA shops=1 ended_ok=1",
    ]


def test_a_sample_shows_where_the_value_stands(monkeypatch, tmp_path, caplog):
    samples = [
        m
        for m in _own(_walk(monkeypatch, tmp_path, caplog, "1"))
        if m.startswith("text_sample ")
    ]
    said = {}
    for line in samples:
        head, facts = re.fullmatch(
            r"text_sample host=\S+ (axis=\S+ group=\S+) title=Orvelle (.+)", line
        ).groups()
        said[facts.split(" ", 1)[0], head] = facts.split(" stock=")[1]
    assert said["Harbour", "axis=strength group=text"] == (
        "1 title_says=silent list_says=absent list=- text_says=one:EDP near=a calm sea. / concentration: eau de parfum"
    )
    assert said["Tide", "axis=strength group=field"] == (
        "1 title_says=silent list_says=one:EDP list=product type: edp text_says=absent near=-"
    )
    assert said["Tide", "axis=size group=field"].startswith(
        "1 title_says=silent list_says=one:100 list=size: 100ml "
    )
    assert said["Minuit", "axis=strength group=other_text"] == (
        "1 title_says=known:EDP list_says=absent list=- text_says=one:EDT near=our eau de toilette for the night."
    )
    ember = (
        "text_says=many:50/100 near=eau de parfum or eau de toilette, 50 ml or 100 ml."
    )
    assert said["Ember", "axis=size group=unclear"].endswith(ember)
    assert said["Fern", "axis=strength group=clash"].startswith(
        "0 title_says=silent list_says=one:EDP "
    )
    assert said["Quay", "axis=strength group=held_other"] == (
        "1 title_says=held:Parfum list_says=absent list=- text_says=one:EDP near=an eau de parfum for the day."
    )
    assert said["Vesper", "axis=strength group=unclear"].endswith(
        "text_says=bare:Parfum near=a parfum for the evening."
    )


def test_a_fault_is_counted_and_the_walk_goes_on(monkeypatch, tmp_path, caplog):
    off = _walk(monkeypatch, tmp_path, caplog, None)

    def broken(*_):
        raise ValueError("broken")

    monkeypatch.setattr(ftr, "read_text", broken)
    on = _walk(monkeypatch, tmp_path, caplog, "1")
    assert _counts(_own(on), "host=all country=all", "size") == {
        "kept": 18,
        "error": 18,
    }
    assert on["calls"] == off["calls"] and on["report"] == off["report"]


def test_lines_that_fail_are_one_warning_for_each_shop(monkeypatch, tmp_path, caplog):
    off = _walk(monkeypatch, tmp_path, caplog, None)

    def broken(self, *_):
        raise ValueError("broken")

    monkeypatch.setattr(ftr.RunTexts, "take", broken)
    monkeypatch.setattr(ftr.RunTexts, "end", broken)
    on = _walk(monkeypatch, tmp_path, caplog, "1")
    warned = [m.split(" ", 1)[1] for level, m in on["log"] if level == "WARNING"]
    shops = ["text_skipped host=%s (ValueError)" % host for host in (SHOP, WOO)]
    assert warned == [*shops, "text_lines_skipped (ValueError)"]
    assert on["calls"] == off["calls"] and on["report"] == off["report"]


def test_a_module_that_does_not_load_runs_the_walk_as_off(
    monkeypatch, tmp_path, caplog
):
    off = _walk(monkeypatch, tmp_path, caplog, None)
    monkeypatch.setitem(sys.modules, MODULE, None)
    on = _walk(monkeypatch, tmp_path, caplog, "1")
    warned = [m for level, m in on["log"] if level == "WARNING"]
    assert len(warned) == 1 and " text_module_skipped (" in warned[0]
    assert dict(on, log=[e for e in on["log"] if e[1] not in warned]) == off


def test_the_deploy_file_watches_the_module():
    data = json.loads((ROOT / "railway.feedwalker.json").read_text(encoding="utf-8"))
    assert {"scripts/feed_text_read.py", "scripts/feed_row_rules.py"} <= {
        pattern.lstrip("/") for pattern in data["build"]["watchPatterns"]
    }


# -------------------------------------------------------------------------------------------------- the attribute list


ABSENT, NONE, LOOSE = ("absent", None), ("none", None), ("loose", None)
MANY, DOUBT = ("many", None), ("doubt", None)
EDP, HUNDRED = ("one", "EDP"), ("one", 100)


def _a(*pairs):
    return [_attribute(name, *terms) for name, *terms in pairs]


FIELDS = [
    (None, ABSENT, ABSENT),
    ([], ABSENT, ABSENT),
    ("Size: 100ml", ABSENT, ABSENT),
    (_a(("Gender", "Men")), NONE, NONE),
    (_a(("Concentration", "Eau de Parfum (EDP)")), EDP, NONE),
    (_a(("Concentration", "Women's Eau de Parfum")), EDP, NONE),
    (_a(("Concentration", "Eau&nbsp;de&amp;nbsp;Parfum")), EDP, NONE),
    (_a(("Concentration", "E%sDP" % chr(0x200B))), EDP, NONE),
    (_a(("Concentration", "Parfum")), ("one", "Parfum"), NONE),
    (_a(("Concentration", "Strong")), NONE, NONE),
    (_a(("Concentration", "EDP", "Strong")), DOUBT, NONE),
    (_a(("Concentration", "EDP Tester")), LOOSE, NONE),
    (_a(("Concentration", "EDP", "EDT")), MANY, NONE),
    (_a(("Concentration", "EDP / EDT")), MANY, NONE),
    (_a(("Concentration", "EDP"), ("Type", "EDT")), MANY, NONE),
    (_a(("Concentration", "EDP"), ("Fragrance Type", "Woody")), EDP, NONE),
    (_a(("Product type", "EDP", "Men")), EDP, NONE),
    (_a(("Product type", "EDP"), ("Type", "Perfume oil")), DOUBT, DOUBT),
    (_a(("Product type", "Perfume oil")), DOUBT, DOUBT),
    (_a(("Type", "Floral")), NONE, NONE),
    (_a(("Type", "Gift Set"), ("Size", "100ml")), DOUBT, DOUBT),
    (
        _a(
            (
                "\u0627\u0644\u062a\u0631\u0643\u064a\u0632",
                "\u0623\u0648 \u062f\u064a \u0628\u0627\u0631\u0641\u064a\u0648\u0645",
            )
        ),
        EDP,
        NONE,
    ),
    (
        _a(
            (
                "\u0627\u0644\u062a\u0631\u0643\u064a\u0632",
                "\u0628\u0631\u0641\u064a\u0648\u0645",
            )
        ),
        DOUBT,
        NONE,
    ),
    (_a(("Notes", "Eau de Parfum 50 ml")), LOOSE, LOOSE),
    (_a(("Size", "100ml")), NONE, HUNDRED),
    (_a(("Size", "1 x 100ml")), NONE, HUNDRED),
    (_a(("Size", "100 millilitres")), NONE, HUNDRED),
    (_a(("Size", "100ml"), ("Volume", "3.4 oz")), NONE, HUNDRED),
    (_a(("Size", "100ml"), ("Volume", "1.7 oz")), NONE, DOUBT),
    (_a(("Size", "100ml", "Large")), NONE, DOUBT),
    (_a(("Size", "Large")), NONE, NONE),
    (_a(("Size", "100")), NONE, LOOSE),
    (_a(("Size", "3.4 oz")), NONE, LOOSE),
    (_a(("Size", "100ml Tester")), NONE, LOOSE),
    (_a(("Size", "50ml", "100ml")), NONE, MANY),
    (_a(("Size", "2 x 50ml")), NONE, MANY),
    (_a(("Size", "100ml + Body Lotion")), NONE, MANY),
    (_a(("Size", "100ml"), ("Pieces", "2")), NONE, MANY),
    (_a(("Quantity", "100 ml")), NONE, HUNDRED),
    (_a(("Quantity", "2 x 50 ml")), NONE, MANY),
    (_a(("Size", "7.5ml")), NONE, DOUBT),
    (_a(("Size", "2ml")), NONE, DOUBT),
    (_a(("Size", "100ml" + " " * 100)), NONE, NONE),
    (_a(("Size", *["100ml"] * 41)), MANY, MANY),
    (_a(("Size", *["100ml"] * 21), ("Volume", *["100ml"] * 20)), MANY, MANY),
    (_a(("Notes", *["Oud"] * 60), ("Size", "100ml")), NONE, HUNDRED),
    (_a(("Notes", *["Oud"] * 40, "50 ml of EDP")), NONE, NONE),
    (_a(*[("Colour", "Blue")] * 41), MANY, MANY),
    (
        [
            None,
            3,
            "x",
            {"name": None, "terms": None},
            {"name": "Size"},
            {"name": "Size", "terms": [None, {"name": 5}]},
        ],
        NONE,
        NONE,
    ),
]


@pytest.mark.parametrize("attributes, strength, size", FIELDS)
def test_what_an_attribute_list_states(attributes, strength, size):
    fields = ftr.read_fields(attributes)
    assert [(fields[axis].word, fields[axis].value) for axis in ftr.AXES] == [
        strength,
        size,
    ]


NAMES = {
    "strength": "Concentration|Fragrance Concentration|Perfume concentration|Strength|\u0627\u0644\u062a\u0631\u0643\u064a\u0632|\u062a\u0631\u0643\u064a\u0632|\u062a\u0631\u0643\u064a\u0632 \u0627\u0644\u0639\u0637\u0631|\u0646\u0648\u0639 \u0627\u0644\u062a\u0631\u0643\u064a\u0632"
    "|Type|Types|Product Type|Fragrance type|Perfume Type|\u0627\u0644\u0646\u0648\u0639|\u0646\u0648\u0639 \u0627\u0644\u0639\u0637\u0631",
    "size": "Size|SIZES|Volume|Capacity|Bottle size|ML|Size (ml)|Volume (ml)|Quantity|\u0627\u0644\u062d\u062c\u0645|\u062d\u062c\u0645|\u062d\u062c\u0645 \u0627\u0644\u0639\u0628\u0648\u0629|\u062d\u062c\u0645 \u0627\u0644\u0639\u0637\u0631|\u0627\u0644\u0633\u0639\u0629"
    "|\u0627\u0644\u0645\u0642\u0627\u0633|\u0627\u0644\u0643\u0645\u064a\u0629",
}


@pytest.mark.parametrize("axis", ["strength", "size"])
def test_every_name_that_is_read(axis):
    term, value = {"strength": ("Eau de Parfum", "EDP"), "size": ("100 ml", 100)}[axis]
    for name in NAMES[axis].split("|"):
        assert ftr.read_fields(_a((name, term)))[axis][:2] == ("one", value), name
    for name in ("ML", "Size (ml)", "Volume (ml)"):
        assert ftr.read_fields(_a((name, "100")))["size"][:2] == ("one", 100), name
    for (
        name
    ) in "Pieces|Number of pieces|Pcs|Quantity|Pack|Pack size|Set|\u0639\u062f\u062f \u0627\u0644\u0642\u0637\u0639|\u0639\u062f\u062f|\u0627\u0644\u0639\u062f\u062f|\u0627\u0644\u0643\u0645\u064a\u0629".split(
        "|"
    ):
        assert (
            ftr.read_fields(_a((name, "2"), ("Size", "100ml")))["size"].word == "many"
        ), name


def test_the_words_shown_are_the_name_and_the_term_that_say_it():
    fields = ftr.read_fields(
        _a(("Notes", "50 ml of EDP"), ("Type", "Eau de Parfum"), ("Size", "100ML"))
    )
    assert [fields[axis].shown for axis in ftr.AXES] == [
        "type: eau de parfum",
        "size: 100ml",
    ]
    fields = ftr.read_fields(_a(("Notes", "50 ml of EDP")))
    assert [fields[axis] for axis in ftr.AXES] == [
        ("loose", None, "notes: 50 ml of edp")
    ] * 2
    fields = ftr.read_fields(
        _a(("Concentration", "EDP", "EDT"), ("Type", "Perfume oil"))
    )
    assert (
        fields["strength"].shown
        == "concentration: edp; concentration: edt; type: perfume oil"
    )


# ------------------------------------------------------------------------------------------------------ the description


NO = ("none", set())
TEXTS = [
    ("<p>Lovely.</p>", NO, NO),
    ("<p>Eau&nbsp;de&nbsp;Parfum, 100&nbsp;ml</p>", ("one", {"EDP"}), ("one", {100.0})),
    (
        "<p>eau de toilette</p><p>extrait de parfum</p>",
        ("many", {"EDT", "Extrait"}),
        NO,
    ),
    ("<p>eau de</p><p>parfum</p>", ("one", {"EDP"}), NO),
    ("<p>Harbour Eau<br>de Parfum</p>", ("one", {"EDP"}), NO),
    ("<p>Harbour Eau<br>de<br>Toilette</p>", ("one", {"EDT"}), NO),
    (
        "<p>\u0623\u0648 \u062f\u064a<br>\u0628\u0627\u0631\u0641\u064a\u0648\u0645</p>",
        ("one", {"EDP"}),
        NO,
    ),
    ("<p>A fresh eau</p><p>100 ml</p>", NO, ("one", {100.0})),
    ("<p>Eau de <br>Toilette, 100 ml</p>", ("one", {"EDT"}), ("one", {100.0})),
    ("<p>The Eau de\r\n  Parfum</p>", ("one", {"EDP"}), NO),
    ("<p>A true Parfum.</p><p>Le Parfum</p>", ("bare", {"Parfum"}), NO),
    ("<p>Eau de parfum: a parfum for the night.</p>", ("one", {"EDP"}), NO),
    ("<p>Ingredients: alcohol, parfum</p>", NO, NO),
    ("<p>Ingredient: parfum</p>", NO, NO),
    ("<p>Parfum limonene</p>", NO, NO),
    ("<p>Parfum linalool</p>", NO, NO),
    ("<p>Parfum coumarin</p>", NO, NO),
    ("<p>\u0627\u0644\u0645\u0643\u0648\u0646\u0627\u062a parfum</p>", NO, NO),
    ("<p>Alcohol denat, parfum</p>", NO, NO),
    ("<p>Parfum, aqua</p>", NO, NO),
    ("<p>Aqua and parfum (scent), citral</p>", NO, NO),
    (
        "<ul><li>Alcohol Denat.</li><li>Parfum (Fragrance)</li><li>Aqua (Water)</li></ul>",
        NO,
        NO,
    ),
    ("<p>Parfum / Fragrance</p>", NO, NO),
    ("<ul><li>Fragrance (Parfum)</li></ul>", NO, NO),
    (
        "<p>Alcohol Denat., Water (Aqua), Fragrance (Parfum), Ethylhexyl Salicylate</p>",
        NO,
        NO,
    ),
    ("<p>Alcohol, perfume (Parfum), water</p>", NO, NO),
    ("<p>SD Alcohol 40-B, Parfum</p>", NO, NO),
    ("<p>SD Alcohol 39-C, Parfum</p>", NO, NO),
    ("<p>Alcohol Denat. Parfum. Aqua. Citral.</p>", NO, NO),
    ("<p>Alcohol and parfum and citral</p>", NO, NO),
    *[
        ("<p>Citral%sAlcohol%sParfum%sWater</p>" % ((sign,) * 3), NO, NO)
        for sign in (", ", "; ", " / ", " - ", " | ", " \u2022 ", " \u00b7 ")
    ],
    ("<p>Concentration: Parfum (Perfume)</p>", ("bare", {"Parfum"}), NO),
    (
        "<p>Concentration: Parfum, 100 ml, alcohol based.</p>",
        ("bare", {"Parfum"}),
        ("one", {100.0}),
    ),
    (
        "<p>A long lasting parfum, alcohol free and gentle.</p>",
        ("bare", {"Parfum"}),
        NO,
    ),
    ("<p>Orvelle Aqua Parfum, 100 ml</p>", ("bare", {"Parfum"}), ("one", {100.0})),
    ("<p>Orvelle Aqua, Parfum, 100 ml</p>", ("bare", {"Parfum"}), ("one", {100.0})),
    (
        "<p>Aqua, salt and wood: a true parfum for the night.</p>",
        ("bare", {"Parfum"}),
        NO,
    ),
    ("<p>Type: Parfum, Gender: Women, Alcohol: Yes</p>", ("bare", {"Parfum"}), NO),
    (
        "<p>Concentration: Parfum. Alcohol based, 100 ml.</p>",
        ("bare", {"Parfum"}),
        ("one", {100.0}),
    ),
    ("<p>A long lasting, alcohol free Parfum.</p>", ("bare", {"Parfum"}), NO),
    ("<p>Parfum, warm and rich</p>", ("bare", {"Parfum"}), NO),
    ("<p>Orvelle le parfum, maison de parfum</p>", NO, NO),
    ("<p>The house of parfum</p>", NO, NO),
    ("<p>L'art du parfum</p>", NO, NO),
    (
        "<p>\u0627\u0648 \u062f\u064a \u0628\u0627\u0631\u0641\u064a\u0648\u0645 \u0661\u0660\u0660 \u0645\u0644</p>",
        ("one", {"EDP"}),
        ("one", {100.0}),
    ),
    ("<script>'100 ml EDP'</script><style>.edt{}</style><p>Soft.</p>", NO, NO),
    ("<!-- 100 ml --><p>50 ml</p>", NO, ("one", {50.0})),
    ("<p>50 ml</p><!-- 100 ml", NO, ("one", {50.0})),
    ("<p>3.4 oz</p>", NO, NO),
    ("<p>7.5 ml or 30ML</p>", NO, ("many", {7.5, 30.0})),
    ("5 ml, " * 60, NO, ("one", {5.0})),
]


@pytest.mark.parametrize("raw, strength, size", TEXTS)
def test_what_a_description_names(raw, strength, size):
    texts = ftr.read_text(raw)
    assert [(texts[axis].word, texts[axis].values) for axis in ftr.AXES] == [
        strength,
        size,
    ]


@pytest.mark.parametrize(
    "raw", [None, 5, "", " \n ", "<br>", "<p> </p>\n<p>&nbsp;</p>", "<!-- EDP -->"]
)
def test_a_description_without_a_word_is_absent(raw):
    assert [text.word for text in ftr.read_text(raw).values()] == ["absent", "absent"]


@pytest.mark.parametrize(
    "raw", ["x" * 40001, "5 ml, " * 61, "edp 5 ml " * 31], ids=range(3)
)
def test_a_long_description_is_not_read(raw):
    assert [(text.word, text.values) for text in ftr.read_text(raw).values()] == [
        ("long", set())
    ] * 2


STRENGTHS = {
    "EDP": "EDP|e.d.p.|Eau de Parfum|EAU DE PERFUME|eue de parfum|eau du parfum|Oudeau de parfum|\u0623\u0648 \u062f\u064a \u0628\u0627\u0631\u0641\u064a\u0648\u0645|\u0623\u0648 \u062f\u0649 \u0628\u0631\u0641\u064a\u0648\u0645"
    "|\u0627\u0648 \u062f\u0648 \u0628\u0627\u0631\u0641\u0627\u0646|\u0645\u0627\u0621 \u0639\u0637\u0631|\u0645\u0627\u0621 \u0627\u0644\u0639\u0637\u0631",
    "EDT": "EDT|E.D.T|eau de toilette|Roseeau de toilette|\u0623\u0648 \u062f\u064a \u062a\u0648\u0627\u0644\u064a\u062a|\u0627\u0648 \u062f\u064a \u062a\u0648\u0627\u0644\u062a|\u062a\u0648\u0627\u0644\u064a\u062a|\u062a\u0648\u0644\u064a\u062a",
    "EDC": "EDC|eau de cologne|\u0623\u0648 \u062f\u064a \u0643\u0648\u0644\u0648\u0646\u064a\u0627|\u0627\u0648 \u062f\u064a \u0643\u0648\u0644\u0648\u0646",
    "Extrait": "Extrait|extrait de parfum|\u0627\u0643\u0633\u062a\u0631\u064a\u062a \u062f\u064a \u0628\u0627\u0631\u0641\u064a\u0648\u0645",
}


@pytest.mark.parametrize("strength", list(STRENGTHS))
def test_every_word_for_a_strength(strength):
    for word in STRENGTHS[strength].split("|"):
        assert ftr.title_strengths(["Orvelle Tide %s 100ml" % word]) == {strength}, word
        assert ftr.read_text("<p>A fine %s.</p>" % word)["strength"].values == {
            strength
        }, word


@pytest.mark.parametrize(
    "word",
    [
        "Essential Parfum",
        "Parfum de Marin",
        "Parfum d'Orvelle",
        "cologne",
        "toilette bag",
        "edpm",
        "edtx",
        "parfumerie",
        "\u0645\u0627\u0621 \u0639\u0637\u0631\u064a",
        "\u0628\u0627\u0631\u0641\u064a\u0648\u0645",
    ],
)
def test_a_word_that_is_no_strength(word):
    assert ftr.title_strengths(["Orvelle Tide " + word]) == set()


def test_every_word_for_millilitres():
    for (
        word
    ) in "ml|ML|m.l.|milliliter|millilitres|\u0645\u0644|\u0645\u0644\u064a|\u0645\u0644\u0644\u064a|\u0645\u0644\u0644\u0649|\u0645\u0644\u064a\u0644\u062a\u0631|\u0645\u0644\u0644\u064a\u0644\u062a\u0631|\u0645.\u0644".split(
        "|"
    ):
        assert ftr.read_text("<p>A bottle of 75 %s.</p>" % word)["size"].values == {
            75.0
        }, word


def test_the_words_shown_are_those_around_the_value():
    texts = ftr.read_text("<p>Size: 100 ml</p><p>Concentration: Eau de Parfum</p>")
    assert [texts[axis].near for axis in ftr.AXES] == [
        "size: 100 ml / concentration: eau de parfum",
        "size: 100 ml",
    ]
    near = ftr.read_text("%s 50 ml %s" % ("a " * 90, "b " * 90))["size"].near
    assert near == ".." + "a " * 50 + "50 ml " + "b " * 27 + ".."
    near = ftr.read_text("<p>Before.</p><p>%s EDP</p>" % ("a " * 90))["strength"].near
    assert near == "before. / .." + "a " * 50 + "edp"
    text = "<p>Concentration: Eau de Parfum</p><p>You may also like</p><p>Orvelle Coast EDT, EDC</p>"
    near = ftr.read_text(text)["strength"].near
    assert (
        near
        == "concentration: eau de parfum | you may also like / orvelle coast edt, edc"
    )
    near = ftr.read_text("<p>%s</p><p>EDP</p>" % ("c " * 30))["strength"].near
    assert near == ".. " + "c " * 19 + "c / edp"


def test_the_place_with_a_label_is_the_one_shown():
    first = "<p>Inspired by the sea, an eau de parfum.</p><p>Cedar.</p>"
    for body, near in (
        (
            first + "<p>Concentration: Eau de Parfum</p>",
            "cedar. / concentration: eau de parfum",
        ),
        (
            first + "<table><td>Strength</td><td>Eau de Parfum</td></table>",
            "strength / eau de parfum",
        ),
        (
            first + "<p>Type: EDP</p><p>Rose.</p><p>Concentration: EDP</p>",
            "cedar. / type: edp",
        ),
        (
            first + "<p>\u0627\u0644\u062a\u0631\u0643\u064a\u0632 EDP</p>",
            "cedar. / \u0627\u0644\u062a\u0631\u0643\u064a\u0632 edp",
        ),
        (
            first + "<p>\u0627\u0644\u0646\u0648\u0639 EDP</p>",
            "cedar. / \u0627\u0644\u0646\u0648\u0639 edp",
        ),
        (
            first + "<p>An eau de parfum again.</p>",
            "inspired by the sea, an eau de parfum.",
        ),
        (
            first + "<p>Concentration: EDT</p>",
            "inspired by the sea, an eau de parfum. | cedar. / concentration: edt",
        ),
        ("<p>A parfum.</p><p>Cedar.</p><p>Type: Parfum</p>", "cedar. / type: parfum"),
        (
            first + "<p>The concentration is that of an EDP.</p>",
            "inspired by the sea, an eau de parfum.",
        ),
        (
            first + "<p>Its concentration is an EDP.</p>",
            "cedar. / its concentration is an edp.",
        ),
        (
            first
            + "<p>\u062a\u0631\u0643\u064a\u0632 \u0627\u0644\u0639\u0637\u0631: EDP</p>",
            "cedar. / \u062a\u0631\u0643\u064a\u0632 \u0627\u0644\u0639\u0637\u0631: edp",
        ),
        # a word for the strength that stands elsewhere is no label
        (
            first + "<p>EDP: concentration 15%</p><p>EDT: 5%</p>",
            "inspired by the sea, an eau de parfum. | edp: concentration 15% / edt: 5%",
        ),
        (
            first + "<p>Type: Floral</p><p>Also try Coast EDP.</p>",
            "inspired by the sea, an eau de parfum.",
        ),
        (
            first + "<p>For every skin type; try Coast EDP.</p>",
            "inspired by the sea, an eau de parfum.",
        ),
        (
            "<p>Of great strength, like Coast EDP.</p><p>Type: EDP</p>",
            "of great strength, like coast edp. / type: edp",
        ),
        # two values are shown; one with a label takes the place of one without
        ("<p>EDP or EDC.</p><p>Type: EDT</p>", "edp or edc. | edp or edc. / type: edt"),
        (
            "<p>Type: EDP</p><p>Type: EDC</p><p>Type: EDT</p>",
            "type: edp | type: edp / type: edc",
        ),
        (
            "<p>EDP.</p><p>Type: EDC</p><p>Type: EDT</p>",
            "edp. / type: edc | type: edc / type: edt",
        ),
        ("<p>EDP.</p><p>EDC.</p><p>EDT.</p>", "edp. | edp. / edc."),
        ("<p>EDP.</p><p>EDC.</p><p>Type: EDT</p>", "edp. | edc. / type: edt"),
        ("<p>EDP.</p><p>EDC.</p><p>A parfum.</p>", "edp. | edp. / edc."),
    ):
        assert ftr.read_text(body)["strength"].near == near, body
    assert (
        ftr.read_text("<p>30 ml</p><p>Rose.</p><p>Type: 30 ml</p>")["size"].near
        == "30 ml"
    )


@pytest.mark.parametrize(
    "word",
    [
        "Extract de Parfum",
        "Eau de Senteur",
        "\u0623\u0648 \u062f\u0648 \u0628\u0627\u0631\u0641\u0648\u0627\u0645",
        "\u0628\u0631\u0641\u0648\u0645",
    ],
)
def test_a_word_that_may_be_a_strength_is_shown(word):
    text = ftr.read_text("<p>A calm sea.</p><p>Concentration: %s</p>" % word)[
        "strength"
    ]
    assert text.word == "none" and text.near.startswith("a calm sea. / concentration: ")
    assert ftr.read_text("<p>A fine perfume.</p>")["strength"].near == ""


# ---------------------------------------------------------------------------------------------------------- the counts


def _one(title, body="", held=None, **more):
    """The counts above zero of one product, for each axis."""
    texts = ftr.HostTexts(False)
    texts.shopify(
        {
            "handle": "a",
            "variants": [{"title": "Default Title"}],
            "body_html": body,
            **more,
        },
        title,
        held,
    )
    return [
        {k for k, v in texts.counts[axis].items() if v} - {"kept"} for axis in ftr.AXES
    ]


TITLES = [
    ("Orvelle Harbour EDP 100ml", "known", "known"),
    ("Orvelle Harbour Parfum", "known", "silent"),
    ("Orvelle Harbour EDP Parfum 100ml", "known", "known"),
    ("Orvelle Le Parfum", "silent", "silent"),
    ("Orvelle Harbour EDP / EDT", "title_many", "silent"),
    ("Orvelle Harbour 50/100ml", "silent", "title_many"),
    ("Orvelle Harbour 7.5ml", "silent", "title_odd"),
    ("Orvelle Harbour EDP 100ml + 10ml", "known", "set"),
    ("Orvelle Gift Set", "set", "set"),
    ("Orvelle Harbour with Body Lotion 200ml", "set", "set"),
    ("Orvelle Attar 12ml", "other_kind", "known"),
    ("Parfum de Orvelle Harbour 75ml", "silent", "known"),
]


@pytest.mark.parametrize("title, strength, size", TITLES)
def test_which_products_are_asked(title, strength, size):
    assert [states & set(ftr.STATES) for states in _one(title)] == [{strength}, {size}]


def test_every_word_for_other_goods():
    goods = (
        "Oil|Attar|Dehn Al Oud|CPO|Roll-On|Mukhallat|Body Mist|Hair Perfume|Room Spray|Pillow Spray|Deodorant|Lotion|Cream"
        "|Shower Gel|Shampoo|Soap|Balm|Candle|Diffuser|Burner|Incense|Bukhoor|Bakhoor|Muattar|Mubakhar|Dukhoon|Maamoul"
        "|Agarwood|Oud Chips|Charcoal|Air Freshener|Body Splash|Powder|50 grams|3 Tola|Sample|Decant|Vial|Empty Bottle"
        "|After Shave|Hand Sanitizer|Car Perfume|Atomizer|Refill|Tahara|50g|\u062f\u0647\u0646 \u0639\u0648\u062f|\u0632\u064a\u062a|\u0628\u062e\u0648\u0631|\u062f\u062e\u0648\u0646|\u0645\u0639\u0645\u0648\u0644|\u0645\u0639\u0637\u0631|\u0644\u0648\u0634\u0646|\u0643\u0631\u064a\u0645"
        "|\u0639\u0637\u0631 \u0627\u0644\u0634\u0639\u0631|\u0639\u0637\u0631 \u0634\u0639\u0631|\u0639\u0637\u0631 \u0627\u0644\u062c\u0633\u0645|\u0639\u0637\u0631 \u062c\u0633\u0645|\u0645\u062e\u0645\u0631\u064a\u0629|\u0635\u0627\u0628\u0648\u0646|\u062e\u0634\u0628 \u0627\u0644\u0639\u0648\u062f|\u062e\u0634\u0628 \u0639\u0648\u062f|\u062a\u0648\u0644\u0647|50 \u062c\u0631\u0627\u0645|\u0662\u0665\u063a\u0631\u0627\u0645|\u0641\u062d\u0645|\u0639\u064a\u0646\u0629|\u062a\u0642\u0633\u064a\u0645|\u0641\u0648\u0627\u062d\u0629|\u0645\u0632\u064a\u0644 \u0639\u0631\u0642"
    )
    goods += "|12grams|(1tola)|200 Grm|30gms|0.5 Kg|Conc.D Perf 20ml|Concentrated Perfume 12ml|Discovery Box|Discovery Collection"
    for word in goods.split("|"):
        assert "other_kind" in _one("Orvelle Tide " + word)[0], word
        assert (
            "silent"
            not in _one(
                "Orvelle Tide", handle="orvelle-tide-" + word.replace(" ", "-")
            )[0]
        ), word
    for (
        word
    ) in "Concentree|Discovery|12 Grammar|Perfume Spray|Fragrance Spray|Attar Collection|Oud Wood|Creamy|Oily|for Men|\u0639\u0637\u0631 \u0627\u0644\u0634\u0627\u0639\u0631|\u063a\u0631\u0627\u0645|\u0643\u0631\u064a\u0645\u0633\u0648\u0646".split(
        "|"
    ):
        assert "silent" in _one("Orvelle Tide " + word)[0], word


def test_the_address_names_a_set_or_other_goods_but_its_shelf_does_not():
    for address, state in (
        ("orvelle-harbour-100ml-gift-set", "set"),
        ("https://shop.example.com/product/orvelle-harbour-set-of-3/", "set"),
        (
            "https://shop.example.com/product/orvelle-harbour-body-mist/ar/",
            "other_kind",
        ),
        ("https://shop.example.com/oils/212/", "silent"),
        ("https://shop.example.com/gift-sets/joy/", "silent"),
    ):
        assert [
            states & set(ftr.STATES)
            for states in _one("Orvelle Harbour", handle=address)
        ] == [{state}] * 2, address


def test_the_options_say_it_too():
    def options(*titles):
        return {"variants": [{"title": title} for title in titles]}

    for option in ("100ml / Men", "No 5 / 100ml"):
        assert [
            s & set(ftr.STATES) for s in _one("Orvelle Harbour EDP", **options(option))
        ] == [{"known"}, {"known"}], option
    several = _one("Orvelle Tide", **options("50ml EDP", "100ml EDT"))
    assert [s & set(ftr.STATES) for s in several] == [
        {"title_many"},
        {"several_options"},
    ]
    # read are the first 500 characters of a title and the first 250 options
    for blanks, state in ((200, "known"), (250, "silent")):
        assert _one("Orvelle Harbour" + " x" * blanks + " EDP")[0] & set(
            ftr.STATES
        ) == {state}, blanks
    for last, state in (("EDP", "known"), ("EDT", "title_many")):
        assert _one("Orvelle Tide", **options(*["EDP"] * 249, last, "Extrait"))[
            0
        ] & set(ftr.STATES) == {state}, last


ECHOES = [
    ("Orvelle Linden Eau de Parfum 100ml is rich.", "same_title", "same_title"),
    (
        "Orvelle Linden Eau de Parfum is rich.</p><p>Size: 100 ml",
        "same_title",
        "same_text",
    ),
    (
        "Orvelle Linden Eau de Parfum 100ml</p><p>Concentration: EDP",
        "same_text",
        "same_title",
    ),
    ("An eau de parfum of 100 ml.", "same_text", "same_text"),
    ("An eau de toilette of 50 ml.", "other_text", "other_text"),
    ("As EDP and EDT, 50 ml and 100 ml.", "many_text", "many_text"),
    ("A parfum for the night.", "other_bare", None),
]


@pytest.mark.parametrize("body, strength, size", ECHOES)
def test_a_text_against_a_title_that_says_it(body, strength, size):
    counts = _one("Orvelle Linden Eau de Parfum 100ml", "<p>%s</p>" % body)
    assert [states - {"known"} for states in counts] == [{strength}, {size} - {None}]


def test_a_text_against_a_title_that_says_only_parfum():
    for body, word in (
        ("Orvelle Linden Parfum is rich.", "same_title"),
        ("A parfum for the night.", "same_bare"),
        ("An eau de parfum.", "other_text"),
    ):
        assert _one("Orvelle Linden Parfum", body)[0] == {"known", word}, body


STOCK = {"variants": [{"title": "Default Title", "available": True}]}


def test_a_strength_beside_the_word_parfum_is_counted():
    body = "<p>Ten years after the eau de toilette, a new chapter.</p><p>Cedar.</p><p>Concentration: Parfum</p>"
    beside = {"text_one_bare", "stock_one_bare"}
    assert beside & _one("Orvelle Harbour", body, **STOCK)[0] == beside
    assert beside & _one("Orvelle Harbour", body)[0] == {
        "text_one_bare"
    }  # not in stock
    assert (
        beside
        & _one("Orvelle Harbour", "An eau de parfum, le parfum of the house.", **STOCK)[
            0
        ]
        == set()
    )
    assert (
        beside & _one("Orvelle Harbour", "A parfum, EDP or EDT.", **STOCK)[0] == set()
    )
    (line,) = _samples([("a", "Orvelle Harbour 100ml", body)])
    assert line.endswith(
        " text_says=one:EDT+parfum near=ten years after the eau de toilette, a new chapter. | cedar. / concentration: parfum"
    )
    assert not ftr.read_text("<p>Extrait de<br>Parfum</p>")["strength"].bare
    (line,) = _samples([("a", "Orvelle Harbour 100ml", "<p>A parfum.</p>")])
    assert " text_says=bare:Parfum near=" in line


def test_a_text_with_a_part_of_a_word_for_a_strength_is_counted():
    for body, counted in (
        ("Extract de parfum.", True),
        ("A calm sea.", False),
        ("Extract de parfum, EDP.", False),
    ):
        assert ("text_hint" in _one("Orvelle Harbour", body)[0]) is counted, body


def test_a_product_whose_id_holds_a_strength_is_not_asked():
    for body, words in (
        ("An eau de parfum for the night.", {"held", "held_other", "stock_held_other"}),
        ("Concentration: Parfum", {"held"}),
        ("As EDP and EDT.", {"held"}),
        ("A calm sea.", {"held"}),
        ("", {"held"}),
    ):
        assert (
            _one("Orvelle Le Parfum", "<p>%s</p>" % body, "Parfum", **STOCK)[0] == words
        ), body
    assert {"silent", "stock_fill_text"} <= _one(
        "Orvelle Le Parfum", "An eau de parfum.", **STOCK
    )[0]
    assert _one("Orvelle Harbour", "A parfum for the night.", "EDP")[0] == {
        "held",
        "held_other",
    }
    # a bracket with the English word is a title's own way of saying it, and only in a text a list of ingredients
    for word in ("Perfume", "Fragrance"):
        assert (
            "known"
            in _one(
                "Orvelle Harbour Parfum (%s) 100ml" % word, "A calm sea.", "Parfum"
            )[0]
        ), word
    # the title says it itself, or it is no bottle of perfume: as without the id
    for title in (
        "Orvelle Harbour EDT",
        "Orvelle Harbour EDP / EDT",
        "Orvelle Rose Oil",
        "Orvelle Gift Set",
    ):
        assert _one(title, "An eau de parfum.", "Parfum", **STOCK) == _one(
            title, "An eau de parfum.", **STOCK
        ), title
    for term, words in (
        ("EDP", {"held", "held_other"}),
        ("Parfum", {"held"}),
        ("Woody", {"held"}),
    ):
        texts = ftr.HostTexts(False)
        texts.woo(
            {"permalink": "a", "attributes": _a(("Type", term))},
            "Orvelle Le Parfum",
            "Parfum",
        )
        assert {k for k, v in texts.counts["strength"].items() if v} == {
            "kept",
            *words,
        }, term


def test_a_value_that_the_address_names_too_is_counted():
    for address, strength, size in (
        ("orvelle-harbour-eau-de-parfum-100ml", True, True),
        ("orvelle-harbour-50-ml", False, True),
        (
            quote(
                "\u0639\u0637\u0631-\u0623\u0648-\u062f\u064a-\u0628\u0627\u0631\u0641\u064a\u0648\u0645"
            ),
            True,
            False,
        ),
        ("https://parfum-100ml.example.com/product/orvelle-harbour/", False, False),
        ("https://parfum-100ml.example.com/product/orvelle-harbour-edt/", True, False),
        (
            "https://parfum-100ml.example.com/product/orvelle-harbour-edt/en/",
            True,
            False,
        ),
        (
            "https://parfum-100ml.example.com/product/orvelle-harbour-edt/ar-BH/",
            True,
            False,
        ),
        (
            "https://parfum-100ml.example.com/product/orvelle-harbour-edt/Arabic",
            True,
            False,
        ),
        (
            "https://parfum-100ml.example.com/english/product/orvelle-harbour-edt/english/",
            True,
            False,
        ),
        (
            "https://parfum-100ml.example.com/eau-de-parfum-100ml/212/",
            False,
            False,
        ),  # the shelf says it, not the product
        (
            "https://parfum-100ml.example.com/product/orvelle-harbour/?at=edp-100ml",
            False,
            False,
        ),
        ("orvelle-harbour#edp-100ml", False, False),
        ("https://parfum-100ml.example.com/", False, False),
        ("edp-100ml-" + "x" * 2000, False, False),  # only its end is read
    ):
        for body in (
            "An eau de parfum of 100 ml.",
            "A parfum, 50 ml or 100 ml.",
            "As EDP or EDT, 100 ml.",
        ):
            counts = _one("Orvelle Harbour", body, handle=address, **STOCK)
            assert ["stock_address" in states for states in counts] == [
                strength,
                size,
            ], (address, body)
    assert (
        "stock_address"
        not in _one("Orvelle Harbour", "A calm sea.", handle="harbour-edp", **STOCK)[0]
    )
    assert (
        "stock_address"
        not in _one("Orvelle Harbour", "An eau de parfum.", handle="harbour-edp")[0]
    )


def test_a_value_that_only_an_option_names_is_counted():
    for title, strength, size in (
        ("Orvelle Tide", True, True),
        ("Orvelle Tide EDP", False, True),
        ("Orvelle Tide EDP 100ml", False, False),
    ):
        counts = _one(title, variants=[{"title": "EDP / 100ml"}])
        assert [("by_option" in states, "known" in states) for states in counts] == [
            (strength, True),
            (size, True),
        ], title
    assert (
        "silent" in _one("Orvelle Tide", variants=[{"title": "x" * 500 + " EDP"}])[0]
    )  # only its beginning is read


def test_a_title_with_ounces_only_is_not_held_against_millilitres():
    body = "<p>An eau de parfum of 60 ml.</p>"
    assert _one("Orvelle Harbour EDP 2 oz", body) == [{"known", "same_text"}, {"known"}]
    assert _one("Orvelle Harbour EDP 2 oz 60ml", body) == [
        {"known", "same_text"},
        {"known", "same_text"},
    ]


def test_a_product_that_the_list_calls_other_goods_is_not_filled_from_its_text():
    texts = ftr.HostTexts(False)
    page = {
        "permalink": "a",
        "attributes": _a(("Product type", "Perfume oil")),
        "is_in_stock": True,
    }
    texts.woo(
        dict(page, description="Layer it with an eau de parfum of 100 ml."),
        "Orvelle Harbour",
    )
    for counts in texts.counts.values():
        assert (
            counts["field_doubt"],
            counts["text_one"],
            counts["fill_text"],
            counts["stock_fill_text"],
        ) == (1, 1, 0, 0)


def test_a_text_fills_beside_a_list_that_names_a_value_only_in_passing():
    texts = ftr.HostTexts(False)
    page = {
        "permalink": "a",
        "attributes": _a(("Notes", "50 ml of EDP")),
        "is_in_stock": True,
    }
    texts.woo(dict(page, description="An eau de parfum of 100 ml."), "Orvelle Harbour")
    for counts in texts.counts.values():
        assert [
            counts[word] for word in ("field_loose", "fill_text", "stock_fill_text")
        ] == [1, 1, 1]


def test_a_page_that_comes_twice_counts_once():
    texts = ftr.HostTexts(True)
    for _ in range(2):
        texts.shopify({"handle": "a", "body_html": "EDP"}, "Orvelle Harbour")
        texts.shopify(
            {"body_html": "EDP"}, "Orvelle Harbour"
        )  # without an address: each counts
    counts = texts.counts["strength"]
    assert (counts["kept"], counts["again"], counts["silent"]) == (3, 1, 3)


@pytest.mark.parametrize(
    "product",
    [{}, {"variants": 5}, {"body_html": 5, "handle": 5}, {"variants": [{"title": 5}]}],
)
def test_wrong_types_in_a_product(product):
    texts = ftr.HostTexts(True)
    texts.woo(product, "Orvelle Harbour")
    assert texts.counts["strength"]["error"] == 0
    texts.shopify(
        product, "Orvelle Harbour"
    )  # options that are no list are a fault: counted, never raised
    assert texts.counts["strength"]["error"] == (product.get("variants") == 5)
    assert texts.counts["strength"]["kept"] == 2


# --------------------------------------------------------------------------------------------------------- the samples


def _samples(products):
    texts = ftr.HostTexts(True)
    for handle, title, body in products:
        texts.shopify({"handle": handle, "variants": [{}], "body_html": body}, title)
    return texts.sample_lines("h")


def test_the_samples_are_few_and_do_not_depend_on_the_order():
    text = [
        ("s-%d" % n, "Orvelle Piece %d 100ml" % n, "Eau de Parfum") for n in range(220)
    ]
    unclear = [
        ("u-%d" % n, "Orvelle Piece %d 100ml" % n, "EDP or EDT") for n in range(40)
    ]
    other = [
        ("o-%d" % n, "Orvelle Piece %d EDT 100ml" % n, "Eau de Parfum")
        for n in range(70)
    ]
    lines = _samples(text + unclear + other)
    assert lines == _samples((text + unclear + other)[::-1])
    assert [
        sum("group=%s " % group in line for line in lines)
        for group in ("text", "unclear", "other_text")
    ] == [24, 12, 8]
    texts = ftr.HostTexts(True)
    for handle, title, body in text:
        texts.shopify({"handle": handle, "body_html": body}, title)
        assert all(
            len(kept) <= 4 * ftr.SAMPLES[group]
            for (_, group), kept in texts.found.items()
        )


GROUPS = {
    "field": ("Orvelle Tide", "EDP", "A calm sea."),
    "text": ("Orvelle Tide", "Woody", "An eau de parfum."),
    "clash": ("Orvelle Tide", "EDP", "An eau de toilette."),
    "unclear": ("Orvelle Tide", "Woody", "As EDP and EDT."),
    "unread": ("Orvelle Tide", "Woody", "Extract de parfum."),
    "other_field": ("Orvelle Tide EDT", "EDP", "An eau de cologne."),
    "other_text": ("Orvelle Tide EDT", "EDT", "An eau de parfum."),
    "held_other": ("Orvelle Tide", "EDP", "A calm sea.", "EDT"),
}


@pytest.mark.parametrize("group", list(ftr.SAMPLES))
def test_every_group_of_samples_has_its_own_places(group):
    title, term, text, *held = GROUPS[group]
    texts = ftr.HostTexts(True)
    most = {"field": 250}.get(group, ftr.SAMPLES[group])
    for n in range(most + 6):
        texts.woo(
            {
                "permalink": "p%d" % n,
                "attributes": _a(("Type", term)),
                "description": text,
            },
            title,
            *held,
        )
    lines = texts.sample_lines("h")
    assert {line.split(" title=")[0] for line in lines} == {
        "text_sample host=h axis=strength group=" + group
    }
    assert len(lines) == most


def _full_host(count):
    """A host with more products than places in every group of both axes."""
    texts = ftr.HostTexts(True)
    silent = [("EDP", "A calm sea."), ("Woody", "An eau de parfum, 90 ml.")]
    silent += [("EDP", "An eau de toilette."), ("Woody", "As EDP and EDT.")]
    silent += [("Woody", "Extract de parfum.")]
    known = [("EDP", "A calm sea."), ("EDT", "An eau de parfum.")]
    kinds = [("Orvelle Tide", *pair, None) for pair in silent]
    kinds += [("Orvelle Tide EDT", *pair, None) for pair in known]
    kinds += [("Orvelle Tide", "EDP", "A calm sea.", "EDT")]
    for kind, (title, term, text, held) in enumerate(kinds):
        for n in range(count):
            texts.woo(
                {
                    "permalink": "p%d-%d" % (kind, n),
                    "attributes": _a(("Type", term), ("Size", "100 ml")),
                    "description": text,
                },
                title,
                *([held] if held else []),
            )
    return texts


def test_the_strengths_of_a_list_are_written_whole_and_a_host_fits_in_the_log():
    """What only a shop's list could name is looked at one by one, not drawn. The log takes 500 lines in a second and
    the lines of a host are written in one go, so all its groups together stay under that.
    """
    texts = _full_host(260)
    lines = texts.sample_lines("h")
    count = Counter(tuple(line.split()[2:4]) for line in lines)
    assert count["axis=strength", "group=field"] == 250
    assert count["axis=size", "group=field"] == 24
    others = [n for key, n in count.items() if key != ("axis=strength", "group=field")]
    assert max(others) == 24
    assert {key[1] for key in count if key[0] == "axis=strength"} == {
        "group=" + group for group in ftr.SAMPLES
    }
    # every group full on both axes, the one written whole in place of its small number
    assert 250 + 2 * sum(ftr.SAMPLES.values()) - ftr.SAMPLES["field"] < 480
    assert len(ftr.RunTexts().take(texts, "h", "BH", "ok", 1)) < 480


def test_a_list_of_the_usual_length_is_written_whole():
    texts = _full_host(240)
    lines = [m for m in texts.sample_lines("h") if "axis=strength group=field" in m]
    assert len({m.split(" at=")[1] for m in lines}) == 240


def test_a_run_writes_no_more_samples_than_its_cap(monkeypatch):
    monkeypatch.setattr(ftr, "RUN_SAMPLES", 5)
    total, written = ftr.RunTexts(), []
    for host, country, end in (
        ("a", "BH", "ok"),
        ("b", None, "throttled"),
        ("c", "BH", "ok"),
    ):
        texts = ftr.HostTexts(True)
        for n in range(4):
            texts.shopify(
                {"handle": "p%d" % n, "body_html": "Eau de Parfum"}, "Orvelle Tide"
            )
        written.append(
            [line.split()[0] for line in total.take(texts, host, country, end, 1)]
        )
    heads = ["text", "text"]
    assert written == [heads + ["text_sample"] * 4, heads + ["text_sample"], heads]
    lines = total.end()
    assert lines[-1] == "text_samples written=5 left_out=7"
    assert (
        _counts(lines, "host=all country=all shops=3 ended_ok=2", "strength")[
            "fill_text"
        ]
        == 12
    )
    assert (
        _counts(lines, "host=all country=BH shops=2 ended_ok=2", "strength")[
            "fill_text"
        ]
        == 8
    )
    assert (
        _counts(lines, "host=all country=- shops=1 ended_ok=0", "strength")["fill_text"]
        == 4
    )


def test_a_sample_is_one_short_line_whose_fields_are_ours():
    title = "Orvelle\nPiece%s at=x stock=5\t" % chr(7) + "x" * 300
    body = "<p>%s eau de parfum%s%s%s</p>" % (
        "y " * 200,
        chr(0x2028),
        chr(0x200E),
        "z= " * 200,
    )
    (line,) = _samples([("p" * 300 + "\nstock=5", title, body)])
    assert line.isprintable() and "  " not in line and len(line) < 600
    ours = [
        "host",
        "axis",
        "group",
        "title",
        "at",
        "stock",
        "title_says",
        "list_says",
        "list",
        "text_says",
        "near",
    ]
    assert re.findall(r"(\w+)=", line) == ours


def test_a_sample_shows_both_values_and_not_every_size():
    long = "<p>%s</p><p>%s eau de parfum %s</p><p>%s</p><p>%s eau de toilette %s</p>"
    (line,) = _samples(
        [("a", "Orvelle Tide 100ml", long % (("w" * 50, "x" * 130, "y" * 90) * 2))]
    )
    near = line.split(" near=")[1]
    assert (
        near.count("..") == 6
        and near.count("w" * 40 + " / ..x") == 2
        and "eau de parfum y" in near
        and near.endswith("eau de toilette %s.." % ("y" * 44))
    )
    sizes = " ".join("%d.5 ml" % n for n in range(1000, 1060))
    (line,) = _samples([("a", "Orvelle Tide EDP", sizes)])
    assert len(re.search(r" text_says=(\S+)", line).group(1)) == 80


def test_an_address_with_half_a_letter_is_no_fault():
    texts = ftr.HostTexts(True)
    texts.shopify(
        {"handle": "a" + chr(0xD83D), "body_html": "Eau de Parfum"}, "Orvelle Harbour"
    )
    assert (
        texts.counts["strength"]["text_one"] == 1 and len(texts.sample_lines("h")) == 1
    )


# ------------------------------------------------------------------------------------------------ time, and real answers


LONG = [
    "<" * 40000,
    "<!--" * 10000,
    "<script" * 5700,
    "<p " * 13000,
    "1, " * 13000,
    "1, " * 13000 + "ml",
    "eau de " * 5700,
    "eau" * 13000,
    "extra" * 8000,
    "&amp;" * 8000,
    (chr(0x130) + "<") * 20000,
    "\u0627\u0648 \u062f\u064a " * 6600,
    "<p>Orvelle Tide EDP 5 ml</p>" * 1400,
]


# numbers for names: the text itself would be the test's name
@pytest.mark.parametrize("raw", LONG, ids=range(len(LONG)))
def test_no_text_takes_long(raw):
    start = time.perf_counter()
    ftr.read_text(raw, "Orvelle Tide EDP 5 ml")
    ftr.title_strengths([raw])
    assert (
        time.perf_counter() - start < 8
    )  # half a second at most on the PC it was written on


@pytest.mark.parametrize(
    "term",
    [chr(0xFDFA) * 100, chr(0xFDFA) * 4000, "1" * 100, "1 " * 50, "eau de " * 14],
    ids=range(5),
)
def test_no_attribute_list_takes_long(term):
    start = time.perf_counter()
    for name in ("Size", "Type", "Notes"):
        ftr.read_fields(_a(*[(name, *[term] * 40)] * 40))
        ftr.read_fields(_a((name, *[term] * 40)))
    assert (
        time.perf_counter() - start < 8
    )  # half a second at most on the PC it was written on


def _saved():
    """Every product of the shop answers that the repository holds: (is it a WooCommerce one, the product)."""
    for path in sorted((ROOT / "tests" / "fixtures" / "bh_gcc").glob("*.json")):
        stack = [json.loads(path.read_text(encoding="utf-8"))]
        while stack:
            item = stack.pop()
            if isinstance(item, dict) and "permalink" in item and "prices" in item:
                yield True, item
            elif isinstance(item, dict) and "variants" in item and "body_html" in item:
                yield False, item
            else:
                stack += (
                    item.values()
                    if isinstance(item, dict)
                    else item if isinstance(item, list) else []
                )


def test_the_saved_shop_answers_are_read():
    texts = ftr.HostTexts(True)
    products = list(_saved())
    for woo, product in products:
        (texts.woo if woo else texts.shopify)(
            product, product["name" if woo else "title"]
        )
    strength, size = (texts.counts[axis] for axis in ftr.AXES)
    assert len(products) > 80 and strength["kept"] + strength["again"] == len(products)
    assert strength["error"] == size["error"] == 0
    # where the title says it too, the shops' attribute lists agree with it
    assert (strength["same_field"], strength["other_field"]) == (7, 0)
    assert (size["same_field"], size["other_field"]) == (8, 0)
