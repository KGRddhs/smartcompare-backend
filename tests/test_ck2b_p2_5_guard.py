"""CK2b-P2-5 beside RDR-COPY: the house of a title comes before the copy mark.

A shop of the list names the house behind the last "by" of its titles. Where the brand
field holds another name, the filing rule (app/services/kb_key_join.py) takes the house
first; the copy mark (scripts/copy_marks.py), the product id and the stored row then all
get that house. Before it takes a house the rule asks the copy mark: a listing that is
marked by anything but another maker's name stays as the shop wrote it, and so does every
listing while the copy mark is off.

Hermetic, on the bench of the rule's hook (tests/test_ck2b_p2_5_hook.py) with the copy
mark's own rules. Every shop, house and perfume is invented.
"""

import dataclasses
import functools
import importlib
import json
import sys
from types import SimpleNamespace

import pytest

from tests import test_ck2b_p2_5_hook as hook
from tests import test_rdr_perf_perfume_test as perf
from tests import test_rdr_retry as rty
from tests import test_rdr_zid_reader as zid
from tests import test_s81_d09_feed_walker as d09

MARKS = "scripts.copy_marks"
ONE, TWO, FAR, TH = hook.ONE, hook.TWO, hook.FAR, hook.TH  # TWO stands in the list
VELMORA = "Velmora"  # like Testhouse a house that FAR sells and the copy mark knows
MAKER = "Zedmark"  # a maker that no list knows
TITLE = "Cedar Hill EDP 100ml by Testhouse"
CEDAR = hook.CEDAR  # the title's perfume under the title's house
READERS = ["feed_reader_salla", "feed_reader_zid"]


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    """Every switch absent, TWO alone in the list, both houses known to the copy mark."""
    perf._belt(monkeypatch)
    monkeypatch.delenv(hook.OWN_BRANDS, raising=False)
    monkeypatch.setenv("FEED_WALKER_CURRENCY_PROBES", "0")
    _common, fw = d09._mods()
    if hasattr(fw, "TITLE_HOUSES_FILE"):
        listed = tmp_path / "title_houses.json"
        listed.write_text(json.dumps({"hosts": [TWO]}), encoding="utf-8")
        monkeypatch.setattr(fw, "TITLE_HOUSES_FILE", str(listed))
    marks = importlib.import_module(MARKS)
    real = marks.rules

    def rules():
        made = real()
        houses = made.houses | {("testhouse",), ("velmora",)}
        return dataclasses.replace(made, houses=houses)

    monkeypatch.setattr(marks, "rules", rules)
    yield


@pytest.fixture
def night(monkeypatch, tmp_path, caplog):
    """One run of the reader on the hook's bench."""
    return functools.partial(hook._run, monkeypatch, tmp_path, caplog)


def _sold(brand, host=FAR):
    """A stored product of this brand that one shop sells: FAR stands outside the list."""
    pid = "fragrances|%s|night-pine|EDP" % brand.lower().replace(" ", "-")
    return hook._stored(pid, brand, "Night Pine EDP", host)


def _marked(where):
    """The listing of g01, with a mark beside its title or its maker in front of it."""
    made = hook._listing(0, TITLE, VELMORA)
    if where == "title":
        made.update(title="%s %s" % (MAKER, TITLE), vendor=MAKER)
    elif where == "tag":
        made["tags"] = ["fragrance", "Clone"]
    elif where.endswith("option"):
        house = VELMORA if where.startswith(VELMORA) else TH
        made["variants"][0]["title"] = house + " Inspiration / 100ml"
    elif where == "field":
        made["vendor"] = "Velmora Dupes"
    return made


def _filed(rig):
    return [(row["id"], row["brand"]) for row in rig.client.rows("kb_products")]


def _brands(rig):
    """The brand of every stored row; its id names the same one."""
    filed = _filed(rig)
    assert [pid.split("|")[1] for pid, _brand in filed] == [
        brand.lower() for _pid, brand in filed
    ]
    return [brand for _pid, brand in filed]


def _refused(rig):
    """How many products the copy mark refused, shop by shop."""
    return [shop["counts"].get("copy", 0) for shop in rig.report["hosts"]]


def _houses(rig):
    return hook._total(rig, "own_house", "own_house_unsure")


def _moves(rig):
    """The two brands of every listing that the rule moves, from the run's lines."""
    lines = [line for line in rig.lines if " key_move " in line]
    moves = [json.loads(line[line.index("{") :]) for line in lines]
    return [(m["from_name"], m["to_name"]) for m in moves if m["word"] == "own_house"]


def _not_the_rules(rig):
    return [line for line in rig.lines if " key_" not in line]


WRONG = hook._listing(0, TITLE, VELMORA)


# --------------------------------------------------------------------- the two orders
def test_ck2b_p2_5_g01_the_house_of_the_title_comes_first(night):
    """The copy mark alone sees another house behind "by" than in the brand field and
    refuses. With the rule before it the listing is filed under the title's house, at a
    shop of the list only."""
    shops = {ONE: [WRONG], TWO: [WRONG]}
    alone = night(shops, copy="apply")
    assert (_filed(alone), _refused(alone)) == ([], [1, 1])
    both = night(shops, copy="apply", split="apply")
    assert (_filed(both), _refused(both)) == ([(CEDAR, TH)], [1, 0])
    assert _houses(both) == [1, 0]


@pytest.mark.parametrize(
    "word", ["Perfumes", "Parfums", "Fragrances", "Perfumery", "Parfumerie", "Attars"]
)
def test_ck2b_p2_5_g02_a_makers_word_is_no_house(night, word):
    """Behind "by", although another shop sells the name, and in the brand field: the
    rule leaves the listing alone and the copy mark refuses it."""
    maker = "%s %s" % (MAKER, word)
    behind = hook._listing(0, "Cedar Hill EDP 100ml by " + maker)
    shops = {TWO: [behind, hook._listing(1, TITLE, maker)]}
    stored = hook.STORE + [_sold(maker)]
    alone = night(shops, copy="apply", stored=stored)
    both = night(shops, copy="apply", split="apply", stored=stored)
    for rig in (alone, both):
        assert (_filed(rig), _refused(rig)) == ([], [2])
    assert _houses(both) == [0, 0]


def test_ck2b_p2_5_g03_a_maker_behind_by_that_no_list_knows(night):
    """Its name says nothing: the listing stays as the shop wrote it, also where a shop
    of the list sells that name. Where another shop sells it, the listing goes there."""
    shops = {TWO: [hook._listing(0, "Cedar Hill EDP 100ml by " + MAKER)]}
    alone = night(shops, copy="apply")
    assert _brands(alone) == [TH]
    for stored in (hook.STORE, hook.STORE + [_sold(MAKER, TWO)]):
        both = night(shops, copy="apply", split="apply", stored=stored)
        assert _filed(both) == _filed(alone) and _houses(both) == [0, 0]
    stored = hook.STORE + [_sold(MAKER)]
    sold = night(shops, copy="apply", split="apply", stored=stored)
    assert _brands(sold) == [MAKER] and _houses(sold) == [1, 0]


def test_ck2b_p2_5_g04_such_a_name_in_the_brand_field_alone(night):
    """STATED LIMIT: where the title does not name it too (g05), nothing tells it from
    any other wrong name in that field, so the title's house is taken. The run writes the
    move down with both brands, for a reader to judge."""
    shops = {TWO: [hook._listing(0, TITLE, MAKER)]}
    alone = night(shops, copy="apply")
    assert (_filed(alone), _refused(alone)) == ([], [1])
    both = night(shops, copy="apply", split="apply")
    assert _filed(both) == [(CEDAR, TH)]
    counted = night(shops, copy="apply", split="true")
    assert _filed(counted) == []
    assert _moves(both) == _moves(counted) == [(MAKER, TH)]


@pytest.mark.parametrize("split", ["true", "apply"])
@pytest.mark.parametrize(
    "where",
    ["title", "tag", "option", "Velmora's option", "field", "a shop of own brands"],
)
def test_ck2b_p2_5_g05_a_marked_listing_stays_as_the_shop_wrote_it(night, where, split):
    """The copy mark meets it with the shop's own brand, as without the rule: a title that
    names the maker of the brand field too, a mark in a tag, in an option (it names either
    house) or in the brand field, and a shop that may sell its own brands alone. A night
    that counts says the same as one that files."""
    own = json.dumps({TWO: [TH]}) if where == "a shop of own brands" else None
    shops = {TWO: [_marked(where)]}
    alone = night(shops, copy="apply", own=own)
    both = night(shops, copy="apply", own=own, split=split)
    for rig in (alone, both):
        assert (_filed(rig), _refused(rig)) == ([], [1])
    assert _houses(both) == [0, 1]


# ------------------------------------------------------------------------ the switches
@pytest.mark.parametrize(
    "split, copy, asked, filed",
    [
        # the copy mark alone: once, for the brand to be stored
        (None, "apply", [VELMORA], []),
        # the rule counts: it asks for both names, the listing keeps the shop's brand
        ("true", "true", [VELMORA, TH, VELMORA], [VELMORA]),
        ("true", "apply", [VELMORA, TH, VELMORA], []),
        # the rule files, beside a copy mark that counts too
        ("apply", "true", [VELMORA, TH, TH], [TH]),
        ("apply", "apply", [VELMORA, TH, TH], [TH]),
        # the copy mark is off: nobody is asked and no house is taken
        ("true", None, [], [VELMORA]),
        ("apply", None, [], [VELMORA]),
        ("apply", "dry", [], [VELMORA]),
    ],
)
def test_ck2b_p2_5_g06_one_brand_for_the_copy_mark_the_id_and_the_row(
    monkeypatch, night, split, copy, asked, filed
):
    """The brands that the copy mark is asked about, in their order. The last one is the
    brand of the row."""
    marks = importlib.import_module(MARKS)
    verdict, seen = marks.verdict, []

    def spy(rules, title, kinds, address, brand, **more):
        seen.append(brand)
        return verdict(rules, title, kinds, address, brand, **more)

    monkeypatch.setattr(marks, "verdict", spy)
    rig = night({TWO: [WRONG]}, copy=copy, split=split)
    assert seen == asked and _brands(rig) == filed
    if split is not None:
        assert _houses(rig) == ([1, 0] if asked else [0, 1])


@pytest.mark.parametrize("copy", ["true", "apply"])
def test_ck2b_p2_5_g07_a_rule_that_counts_changes_nothing(night, copy):
    own = hook._listing(1, "Cedar Hill for Women EDP 100ml")
    shops = {ONE: [WRONG], TWO: [WRONG, own]}
    today = night(shops, copy=copy)
    rig = night(shops, copy=copy, split="true", join="true")
    assert hook._tables(rig) == hook._tables(today) and rig.report == today.report
    assert _not_the_rules(rig) == today.lines
    assert _houses(rig) == [1, 0]


@pytest.mark.parametrize(
    "copy, brands", [(None, [VELMORA] * 2), ("true", [VELMORA] * 2), ("apply", [])]
)
def test_ck2b_p2_5_g08_the_rule_off_is_the_reader_without_it(
    monkeypatch, night, copy, brands
):
    """CONTROL: beside a copy mark that is off, counts or acts. Nothing of the rule is
    imported, read or written."""
    monkeypatch.delitem(sys.modules, hook.MODULE, raising=False)
    shops = {ONE: [WRONG], TWO: [WRONG]}
    absent = night(shops, copy=copy)
    assert _brands(absent) == brands and absent.client.reads == 0
    assert _not_the_rules(absent) == absent.lines
    for word in ("", "false", "dry", "garbage"):
        mark = word if copy is None else copy
        rig = night(shops, copy=mark, split=word, join=word)
        assert hook._all_of(rig) == hook._all_of(absent), word
    assert hook.MODULE not in sys.modules


# ------------------------------------------------------------------- the other readers
@pytest.mark.parametrize(
    "tags, filed", [([], [(CEDAR, TH)]), ([{"name": "Clone"}], [])]
)
def test_ck2b_p2_5_g09_a_woocommerce_shop(night, tags, filed):
    link = "https://%s/product/page-a/" % TWO
    brands = [{"name": VELMORA}]
    made = d09._woo_product(name=TITLE, brands=brands, permalink=link, tags=tags)
    words = {"copy": "apply", "kinds": {TWO: rty.WOO}}
    alone = night({TWO: [made]}, **words)
    assert (_filed(alone), _refused(alone)) == ([], [1])
    both = night({TWO: [made]}, split="apply", **words)
    assert (_filed(both), _refused(both)) == (filed, [int(not filed)])


def _page_step(
    reader, copy, *, title=TITLE, brand=VELMORA, slug="page-a", rule=True, **node
):
    """One page of a shop of the list through the page step of a further reader."""
    common, fw = d09._mods()
    walk = fw.HostWalk({"host": TWO, "country": "BH"}, {})
    if copy != common.MODE_OFF:
        walk.copy_mode = copy
        walk.copy_rules = importlib.import_module(MARKS).rules()
    if rule:
        columns = ("id", "brand", "name")
        rows = [{c: row[c] for c in columns} | {"hosts": {FAR}} for row in hook.STORE]
        key_join = importlib.import_module(hook.MODULE).KeyJoin
        walk.key_rule = key_join(rows, len(rows), split="apply", by_hosts=(TWO,))
    names = {"name": title, "brand": {"@type": "Brand", "name": brand}}
    body = zid._page(node={**zid.CEDAR_NODE, **names, **node})
    url = "https://%s/products/%s" % (TWO, slug)
    page = SimpleNamespace(body=body, url=url)
    d09._mod(reader)._map_page(walk, url, page, "SAR", fw, d09.NOW)
    return walk


@pytest.mark.parametrize("reader", READERS)
def test_ck2b_p2_5_g10_a_page_of_a_further_reader(reader):
    """Its own page step ends in the same product step. The page's category and its
    address are read by the copy mark alone."""
    alone = _page_step(reader, "apply", rule=False)
    in_category = _page_step(reader, "apply", category="Clone")
    slug = "cedar-hill-inspiration-by-testhouse"
    in_address = _page_step(reader, "apply", slug=slug)
    for walk in (alone, in_category, in_address):
        assert (walk.product_rows, walk.counts.get("copy")) == ({}, 1)
    both = _page_step(reader, "apply")
    assert {pid: row["brand"] for pid, row in both.product_rows.items()} == {CEDAR: TH}
    assert "copy" not in both.counts


@pytest.mark.parametrize("reader", READERS)
@pytest.mark.parametrize("copy", ["off", "dry", "apply"])
def test_ck2b_p2_5_g11_the_copy_marks_address_is_not_the_rules(reader, copy):
    """These readers give the rule no page address. The one that the copy mark gets says
    "for women" and would keep the listing with the stored product: the copy mark's
    switch would change where a listing is filed."""
    slug = "ember-nine-for-women-edp"
    walk = _page_step(reader, copy, title=hook.MEN, brand=TH, slug=slug)
    assert list(walk.product_rows) == [hook.OWN_MEN]


# --------------------------------------------------------------------------- the words
def test_ck2b_p2_5_g12_the_rule_knows_the_words_of_the_copy_mark():
    """PIN: the rule does not import the copy mark, so a word that is new there has to be
    written here too."""
    marks = importlib.import_module(MARKS)
    rule = importlib.import_module(hook.MODULE)
    makers = [rule._said(word) for word in marks.MAKER_NAME_WORDS]
    for words in (rule._MAKER, rule._MAKERS):
        assert makers and [word for word in makers if not words.search(word)] == []
    forms = [form for _family, items in marks.MARK_FAMILIES for form, *_ in items]
    assert forms and [f for f in forms if not rule._COPY.search(rule._said(f))] == []


def test_ck2b_p2_5_g13_a_line_names_an_id_where_the_listing_never_stood(night):
    """STATED LIMIT: the copy mark refuses the listing under the shop's own brand, and
    the first id of its line is the one that this brand gives all the same."""
    rig = night({TWO: [WRONG]}, copy="apply", split="true")
    assert (_filed(rig), _refused(rig)) == ([], [1])
    (line,) = [line for line in rig.lines if " key_move " in line]
    move = json.loads(line[line.index("{") :])
    never = "fragrances|velmora|cedar-hill-testhouse|EDP"
    assert (move["from_id"], move["to_id"]) == (never, CEDAR)
